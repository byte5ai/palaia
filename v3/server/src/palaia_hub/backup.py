"""The backup archive: everything a restore needs, streamed as one ``tar.gz``
(SPEC-604 deliverable #1).

**What is in the archive.** The whole hub home, byte for byte: ``config.yaml``,
``vaults.yaml``, every vault (notes, git history, manifest), the OAuth store
and its signing key, the upstream secret store *and* its encryption key
(``upstream/secrets.py`` — a backup that cannot restore secrets is not a
backup), tokens, hooks, automations, notifications, the marketplace caches,
the funnel stats, the mode-change audit log. Two things are left out on
purpose:

**What is excluded, and why that is safe.** Each vault's search index
(``<vault>/.palaia/index.sqlite3`` — see :data:`palaia_hub.index.db.
INDEX_RELATIVE_PATH`) is rebuildable state, not a system of record — the
notes on disk are. It is excluded to keep the archive small. This is safe
*because* :meth:`palaia_hub.index.service.VaultIndex.open` already rebuilds
it from the vault's notes on every hub start (``build=True`` by default,
called from ``serve.py`` and ``cli.py`` for every vault) — restoring an
archive with no index file is exactly the state a hub is in the first time
it ever opens a vault, and that path is exercised on every boot already, not
invented for this feature. ``server/tests/backup/test_archive.py`` and the
SPEC-604 e2e round trip both prove the rebuild happens.

The downloaded embedding models (``<home>/models/fastembed`` and
``<home>/models/huggingface``, see :func:`palaia_hub.index.embeddings.
model_cache_dir`) are a copy of files on Hugging Face, about 90 MB for the
default model, and the cache links its files to each other with symlinks,
which this archive never stores. A hub without them downloads the model
again on first use, as a fresh hub does (issue #698).

**The consistency claim, stated honestly.** There is no cross-store quiesce
lock in this hub — building one would be new machinery invented for this
feature alone, which the SPEC explicitly asks not to do ("use what each
store already supports, don't invent"). What each store already supports:

* Every SQLite database (found by content — the on-disk magic header, not by
  filename convention, since stores use both ``.sqlite3`` and ``.db``) is
  captured through SQLite's own online backup API
  (:meth:`sqlite3.Connection.backup`) into an in-memory database, then
  serialized with :meth:`sqlite3.Connection.serialize`. That is a
  transactionally consistent snapshot as of one moment, taken *through* the
  database engine rather than by copying bytes off disk — it is correct even
  while another connection holds the file open in WAL mode with committed
  pages still sitting in ``-wal``, unlike a raw file copy. Those ``-wal``/
  ``-shm``/``-journal`` siblings are therefore never added to the archive
  themselves; the snapshot already contains everything they hold.
* Everything else this hub persists (``config.yaml``, ``vaults.yaml``, vault
  notes, the YAML stores) is written via
  :func:`palaia_hub.vault.atomic.atomic_write_bytes` — a temp file plus
  ``os.replace`` — so a plain read mid-write can only ever see the complete
  old content or the complete new content, never a torn mix.
* A vault's ``.git`` is one repository whose files must agree with each
  other: every commit a ref names has to be in the archived object store
  (issue #605 — a commit landing between "objects archived" and "refs
  archived" used to restore as ``invalid sha1 pointer``). Two things git
  itself guarantees make that hold here. Objects are written before the
  ref that names them moves, and are never changed afterwards; so the
  repository's refs, ``HEAD`` and the rest of its metadata are archived
  *first* and its ``objects/`` *last* (:func:`_git_dir_walk`) — every
  object an archived ref can reach already existed when the ref was read.
  Objects only ever disappear through git's maintenance (``gc``: repack,
  prune), and git serializes that through its own ``gc.pid`` lock; the
  backup holds that lock for the time it reads one repository
  (:func:`_git_maintenance_paused`), so a ``git gc`` started meanwhile —
  the vault's automatic one or the doctor's — skips instead of deleting
  objects out from under the archive. A commit made during the backup is
  simply not in it, or its objects are present without a ref naming them,
  which git treats as harmless.

So every *individual* file and every vault repository in the archive is
internally consistent. What is **not** claimed: that the archive is one
atomic snapshot *across* stores — two different stores written to in the
same second could land a heartbeat apart in the archive, and a vault's notes
can be a write ahead of or behind its history (the next write commits the
difference). For a personal single-hub deployment with no distributed
transaction spanning multiple stores, that gap is not a real risk; it is
written down here, not glossed over, exactly as the SPEC asks.

One pair of stores is read together by a hub: ``config.yaml`` holds the
network route's address, and up to 3.0.0-rc23 the secret store's
``network-proxy-password`` and ``network-tailscale-auth-key`` were sent to
whatever address that was. A route changed between the two copies would make
an archive in which such a hub sends one proxy the password of another. Since
then the store keeps each credential with its address, and those two secrets
are only copies of it, so no archive holds them
(:func:`_without_route_copies`): a hub of this version writes them again from
the row at its next start, an older one finds no password and asks for it.

**Where it never touches disk.** The archive is built entirely in memory and
on the wire: SQLite snapshots live in a Python ``bytes`` object just long
enough to become one tar member, and the tar/gzip stream itself is written
straight to the queue :func:`iter_archive_bytes` drains — this module never
creates a temp file, so there is no window where a full copy of the hub's
secrets sits in a world-readable temp directory. See
:mod:`palaia_hub.backup_api` for the ``GET /api/backup`` route this backs,
which is reachable only behind the admin session gate
(:mod:`palaia_hub.admin_session`) — see that module's docstring for why
every ``/api/*`` route is gated by construction.
"""

from __future__ import annotations

import contextlib
import errno
import itertools
import logging
import os
import queue
import socket
import sqlite3
import stat
import tarfile
import tempfile
import threading
import time
from collections.abc import Generator, Iterator
from pathlib import Path
from typing import BinaryIO

from . import backup_check, backup_crypto, restore
from .index.db import INDEX_RELATIVE_PATH
from .index.embeddings import FASTEMBED_CACHE_RELATIVE_PATH, HF_HOME_RELATIVE_PATH
from .netroute.common import ROUTE_SECRETS
from .state import faults
from .state import fs as state_fs
from .upstream.secrets import ROUTE_CHANGE_OPEN, ROUTE_CHANGES_TABLE, ROUTE_CREDENTIALS_TABLE

logger = logging.getLogger("palaia_hub.backup")

#: The filename the download offers, timestamped so successive backups from
#: the same hub never collide in a browser's downloads folder.
ARCHIVE_MEDIA_TYPE = "application/gzip"

#: The encrypted archive (SPEC-705, :mod:`palaia_hub.backup_crypto`) is a zip.
SEALED_ARCHIVE_MEDIA_TYPE = "application/zip"

#: The two suffixes an archive's name ends in: SPEC-604's plain ``tar.gz``,
#: and the encrypted zip of a hub with a backup password.
PLAIN_SUFFIX = ".tar.gz"
SEALED_SUFFIX = ".zip"

#: Ends the name of an archive's file while it is still being written
#: (:func:`write_archive_file`). A half-written file never ends in
#: ``.tar.gz``, so it never looks like a restorable archive.
PARTIAL_SUFFIX = ".part"

#: SQLite's own on-disk magic header (see the file format doc, §1.3) — used
#: to find databases *by content*, since this repository's stores use both
#: ``.sqlite3`` and ``.db`` for the same thing (``upstream/secrets.py`` vs.
#: ``curator/wiring.py``'s ``STASH_FILENAME``) and a name-based rule would
#: silently miss one the day a new store picks yet another convention.
_SQLITE_MAGIC = b"SQLite format 3\x00"

#: The write-ahead/rollback siblings SQLite creates next to a database
#: (:data:`palaia_hub.security.files.SQLITE_SIBLING_SUFFIXES` minus the
#: empty string — that one *is* the database). Never added to the archive
#: on their own: the online-backup snapshot of the base file already
#: contains every page they hold.
_SQLITE_SIBLING_SUFFIXES = ("-wal", "-shm", "-journal")

#: The downloaded embedding models' default folders, relative to the home
#: (see this module's docstring for why they are left out).
_MODEL_CACHE_PATHS = (FASTEMBED_CACHE_RELATIVE_PATH, HF_HOME_RELATIVE_PATH)

#: How large a chunk :func:`iter_archive_bytes` yields at a time. Large
#: enough that gzip's own framing overhead is negligible, small enough that
#: the archive streams rather than buffering minutes of output before the
#: first byte reaches the client.
_CHUNK_SIZE = 256 * 1024

#: Backpressure: the builder thread blocks once this many chunks are queued
#: and not yet sent, so a slow client cannot make this module buffer an
#: unbounded amount of a hub's data in memory.
_QUEUE_DEPTH = 4

#: How long a backup waits for a ``git gc`` already running in a vault before
#: it gives up with a message (issue #605). A vault's gc takes seconds; this
#: only bounds a pathological one.
_GIT_GC_WAIT_SECONDS = 120.0
_GIT_GC_POLL_SECONDS = 0.5

#: git's own staleness rule for ``gc.pid`` (``builtin/gc.c``): a lock file
#: older than this is ignored by every ``git gc``, so it is ignored here too.
_GIT_GC_PID_STALE_SECONDS = 12 * 3600

#: ``gc.pid.lock`` exists only for the instant git takes or hands over the gc
#: lock. One this old is crash residue — and while it exists no ``git gc`` can
#: start at all (git dies on it), so the backup needs no lock of its own.
_GIT_GC_LOCKFILE_STALE_SECONDS = 10.0


class BackupError(RuntimeError):
    """Building the archive failed. The message names the offending path,
    never file contents."""


def archive_filename(*, now: float | None = None, encrypted: bool = False) -> str:
    """The download's suggested filename, timestamped to the second (UTC).

    ``.tar.gz`` for SPEC-604's plain archive, ``.zip`` for the encrypted one
    (SPEC-705).
    """
    stamp = time.strftime("%Y%m%dT%H%M%SZ", time.gmtime(now))
    suffix = SEALED_SUFFIX if encrypted else PLAIN_SUFFIX
    return f"palaia-backup-{stamp}{suffix}"


class ArchivePlan:
    """Which archive one backup run writes, decided once at its start.

    SPEC-705: from the moment a backup password is set, every archive is
    encrypted — the dashboard download, every backup target, ``palaia
    backup`` and ``palaia_backup_run`` all build theirs through this class.
    Without a password it is SPEC-604's plain ``tar.gz``, unchanged. A key
    file that exists but cannot be read raises
    :class:`~palaia_hub.backup_crypto.BackupKeyFileError` (a
    :class:`BackupError` here): an archive is then refused, never written
    unencrypted. So does a missing key file on a hub that stores
    credentials (:func:`~palaia_hub.backup_crypto.credentials_stored`).

    A plain archive checks the decision again when it starts reading the
    home, under :func:`~palaia_hub.backup_crypto.plain_archive_lease`, and
    holds that lease until the last file is read: a password set in between
    refuses the archive, and one set while it is written waits for it. An
    encrypted archive checks its key again too, under the restore lock it
    reads the home with: one restored or changed in between refuses the
    archive (:func:`~palaia_hub.backup_crypto.require_same_key`).
    """

    def __init__(self, home: Path) -> None:
        self.home = home
        try:
            # Under the restore lock, which first finishes a restore a
            # process end cut off (issue #1258): that restore can bring
            # another key file, and the archive must be encrypted with it.
            with restore.backup_lease(home):
                self.sealing = backup_crypto.load_sealing(home)
                if self.sealing is None and backup_crypto.credentials_stored(home):
                    raise BackupError(str(backup_crypto.plain_archive_refusal(home)))
        except (backup_crypto.BackupKeyFileError, restore.RestoreError) as exc:
            raise BackupError(str(exc)) from exc

    @property
    def encrypted(self) -> bool:
        return self.sealing is not None

    @property
    def media_type(self) -> str:
        return SEALED_ARCHIVE_MEDIA_TYPE if self.encrypted else ARCHIVE_MEDIA_TYPE

    def filename(self, *, now: float | None = None) -> str:
        return archive_filename(now=now, encrypted=self.encrypted)

    def iter_bytes(self) -> Iterator[bytes]:
        if self.sealing is None:
            return _iter_plain_archive_bytes(self.home, leased=True)
        return _iter_sealed_archive_bytes(self.home, self.sealing)


def _strip_sqlite_sibling_suffix(name: str) -> str:
    for suffix in _SQLITE_SIBLING_SUFFIXES:
        if name.endswith(suffix):
            return name[: -len(suffix)]
    return name


def _is_excluded_index_path(rel_posix: str) -> bool:
    """Is ``rel_posix`` a vault's search index, or one of its siblings?

    Matches at any depth, because a vault's path under the hub home is
    whatever the operator (or the wizard) chose — only the *tail* is fixed
    by the index's own layout.
    """
    return _strip_sqlite_sibling_suffix(rel_posix).endswith(INDEX_RELATIVE_PATH)


def _is_model_cache_path(rel_posix: str) -> bool:
    """Is ``rel_posix`` one of the hub home's model caches, or inside one?

    Only the two folders :func:`palaia_hub.index.embeddings.model_cache_dir`
    and :func:`~palaia_hub.index.embeddings.huggingface_home` use by default,
    so a memory kept in a folder that happens to be called ``models`` is
    never left out.
    """
    return any(
        rel_posix == cache or rel_posix.startswith(f"{cache}/") for cache in _MODEL_CACHE_PATHS
    )


def _is_left_out(rel_posix: str) -> bool:
    """Whether the archive leaves ``rel_posix`` out: a search index or a
    downloaded model (rebuilt or fetched again after a restore)."""
    return _is_excluded_index_path(rel_posix) or _is_model_cache_path(rel_posix)


def _open_regular(path: Path) -> BinaryIO | None:
    """``path`` opened for reading if it is a regular file, else ``None``.

    #977: opened without following a link and without blocking, and its
    type taken from the open file itself: a named pipe, socket or device
    holds no data to back up and must never be read (a pipe blocks the
    backup forever). A file that cannot be read raises, and fails the
    archive (:func:`_add_tree`).
    """
    flags = os.O_RDONLY | os.O_NONBLOCK | getattr(os, "O_NOFOLLOW", 0)
    fd = os.open(path, flags)
    try:
        if not stat.S_ISREG(os.fstat(fd).st_mode):
            os.close(fd)
            return None
        os.set_blocking(fd, True)
        return open(fd, "rb")  # noqa: SIM115 - the caller closes it
    except BaseException:
        os.close(fd)
        raise


def _looks_like_sqlite(handle: BinaryIO) -> bool:
    """Whether the open file starts with SQLite's magic header (it is read
    from the start again afterwards)."""
    header = handle.read(len(_SQLITE_MAGIC))
    handle.seek(0)
    return header == _SQLITE_MAGIC


def _snapshot_sqlite(path: Path) -> bytes:
    """A consistent point-in-time copy of the SQLite database at ``path``.

    Goes through SQLite's own online-backup API rather than reading the
    file's bytes directly — see this module's docstring for why that
    matters with a WAL-mode writer possibly still attached. The destination
    is an in-memory database, serialized to ``bytes``
    (:meth:`sqlite3.Connection.serialize`, Python 3.11+): nothing here ever
    touches disk.
    """
    try:
        # Not opened with ``mode=ro`` URI: that would need the path
        # percent-encoded (hub homes can contain spaces), and ``.backup()``
        # never issues a write against the source regardless of how it was
        # opened.
        source = sqlite3.connect(str(path))
    except sqlite3.Error as exc:
        raise BackupError(f"could not open {path.name} for backup: {exc}") from exc
    try:
        destination = sqlite3.connect(":memory:")
        try:
            source.backup(destination)
            return destination.serialize()
        finally:
            destination.close()
    except sqlite3.Error as exc:
        raise BackupError(f"could not snapshot {path.name}: {exc}") from exc
    finally:
        source.close()


def _walk_failed(error: OSError) -> None:
    """A folder of the home that cannot be listed fails the archive.

    ``os.walk`` skips such a folder without a word by default, and the
    archive would then lack everything in it while it looks complete: the
    installer's fresh start deletes the data once the backup succeeded.
    """
    raise BackupError(
        f"could not read the folder {error.filename} ({error.strerror}), so a backup "
        "would leave out what is in it"
    ) from error


def _sorted_walk(home: Path) -> Generator[Path, None, None]:
    """Every directory and file under ``home``, deterministically ordered.

    ``followlinks=False``: a hub home never legitimately contains a symlink
    to outside itself, and following one could walk arbitrarily far off the
    home this archive is supposed to be scoped to.

    A git repository (a vault's ``.git``) is not walked in plain order but by
    :func:`_git_dir_walk` — metadata first, objects last, under git's gc
    lock — see this module's docstring for why (issue #605).
    """
    for dirpath, dirnames, filenames in os.walk(home, onerror=_walk_failed, followlinks=False):
        current = Path(dirpath)
        # #963: a folder the archive leaves out (a model cache) is never
        # entered, so one that cannot be read fails nothing.
        dirnames[:] = sorted(
            d for d in dirnames if not _is_left_out((current / d).relative_to(home).as_posix())
        )
        if current != home:
            yield current
        for name in sorted(filenames):
            yield current / name
        for name in [d for d in dirnames if _is_git_dir(current / d)]:
            dirnames.remove(name)
            yield from _git_dir_walk(current / name)


def _plain_walk(top: Path, *, skip: Path | None = None) -> Iterator[Path]:
    """Directories and files under ``top`` (not ``top`` itself), sorted, never
    following a symlink and never entering ``skip``."""
    for dirpath, dirnames, filenames in os.walk(top, onerror=_walk_failed, followlinks=False):
        current = Path(dirpath)
        dirnames[:] = sorted(d for d in dirnames if current / d != skip)
        if current != top:
            yield current
        for name in sorted(filenames):
            yield current / name


def _is_git_dir(path: Path) -> bool:
    """A real (not symlinked) git directory: ``.git`` with an object store."""
    return (
        path.name == ".git"
        and not path.is_symlink()
        and (path / "objects").is_dir()
        and (path / "HEAD").is_file()
    )


def _git_dir_walk(git_dir: Path) -> Generator[Path, None, None]:
    """One repository's paths in the order that keeps it restorable.

    Everything but ``objects/`` first — refs, ``HEAD``, ``packed-refs``,
    config, logs — then ``objects/``, with git's maintenance held off for the
    whole repository (:func:`_git_maintenance_paused`). Lock files (git's
    in-flight ``*.lock``, the backup's own ``gc.pid``) and git's temporary
    object files (``tmp_*``) are left out: they are not repository content,
    and restoring one would only get in git's way.
    """
    objects = git_dir / "objects"
    with _git_maintenance_paused(git_dir):
        yield git_dir
        for path in _plain_walk(git_dir, skip=objects):
            if path.name.endswith(".lock") or path == git_dir / "gc.pid":
                continue
            yield path
        yield objects
        for path in _plain_walk(objects):
            if path.name.startswith("tmp_"):
                continue
            yield path


def _gc_holder(pidfile: Path, host: str) -> str | None:
    """Who holds git's gc lock (``gc.pid``) right now, or ``None``.

    Mirrors ``lock_repo_for_gc`` in git's ``builtin/gc.c``: a ``gc.pid``
    counts while it is younger than 12 hours, names a process, and that
    process is alive on this host — or the host is another machine, which
    git gives the benefit of the doubt.
    """
    try:
        age = time.time() - pidfile.stat().st_mtime
        raw = pidfile.read_text(encoding="utf-8", errors="replace").strip()
    except FileNotFoundError:
        return None
    if age > _GIT_GC_PID_STALE_SECONDS:
        return None
    pid_text, _, locking_host = raw.partition(" ")
    if not pid_text.isdigit() or not locking_host:
        return None
    if locking_host != host:
        return raw
    try:
        os.kill(int(pid_text), 0)
    except ProcessLookupError:
        return None
    except PermissionError:
        return raw
    return raw


def _take_gc_lock(git_dir: Path, mine: str, host: str) -> bool | None:
    """Try once to take git's gc lock the way ``git gc`` does.

    Returns ``True`` when the backup now holds ``gc.pid``, ``None`` when no
    lock is needed because a stale ``gc.pid.lock`` already stops every
    ``git gc`` from starting, and ``False`` when a gc is running or taking
    the lock right now.
    """
    pidfile = git_dir / "gc.pid"
    lockfile = git_dir / "gc.pid.lock"
    try:
        fd = os.open(lockfile, os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o644)
    except FileExistsError:
        try:
            age = time.time() - lockfile.stat().st_mtime
        except FileNotFoundError:
            return False
        if age >= _GIT_GC_LOCKFILE_STALE_SECONDS and _gc_holder(pidfile, host) is None:
            return None
        return False
    committed = False
    try:
        if _gc_holder(pidfile, host) is not None:
            return False
        os.write(fd, mine.encode("utf-8"))
        os.close(fd)
        fd = -1
        os.replace(lockfile, pidfile)
        committed = True
        return True
    finally:
        if fd >= 0:
            os.close(fd)
        if not committed:
            with contextlib.suppress(FileNotFoundError):
                lockfile.unlink()


@contextlib.contextmanager
def _git_maintenance_paused(git_dir: Path) -> Iterator[None]:
    """Hold git's own gc lock for the time the backup reads ``git_dir``.

    Every ``git gc`` — the vault's automatic ``gc --auto`` and the doctor's
    scheduled one — checks ``gc.pid`` first and skips (``--auto``) or refuses
    while it names a live process. That is the only path by which objects
    leave a vault's store, so holding it keeps every object the archived
    refs reach on disk until the archive has read it (issue #605). A gc that
    is already running is waited for, up to :data:`_GIT_GC_WAIT_SECONDS`.
    """
    host = socket.gethostname()
    mine = f"{os.getpid()} {host}"
    deadline = time.monotonic() + _GIT_GC_WAIT_SECONDS
    while (held := _take_gc_lock(git_dir, mine, host)) is False:
        if time.monotonic() >= deadline:
            raise BackupError(
                f"git maintenance is still running in {git_dir.parent.name}; "
                "try the backup again in a few minutes"
            )
        time.sleep(_GIT_GC_POLL_SECONDS)
    try:
        yield
    finally:
        if held:
            pidfile = git_dir / "gc.pid"
            with contextlib.suppress(OSError):
                if pidfile.read_text(encoding="utf-8") == mine:
                    pidfile.unlink()


def _add_tree(tar: tarfile.TarFile, home: Path, *, plain: bool = False) -> None:
    """Add the whole of ``home`` to ``tar``.

    ``plain``: ``tar`` is the archive itself, unencrypted. Then the
    snapshot of each store that keeps credentials or sign-ins is checked
    before it goes in (:func:`_refuse_plain_snapshot`).
    """
    sqlite_bases: set[Path] = set()
    with contextlib.closing(_sorted_walk(home)) as walk:
        for path in walk:
            try:
                _add_member(tar, home, path, sqlite_bases, plain=plain)
            except OSError as exc:
                # Any file or folder that cannot be read fails the archive,
                # never leaves it out: the archive must hold the whole home.
                raise BackupError(
                    f"could not read {path} ({exc.strerror}), so a backup would leave it out"
                ) from exc


def _add_member(
    tar: tarfile.TarFile, home: Path, path: Path, sqlite_bases: set[Path], *, plain: bool = False
) -> None:
    """Add ``path`` as a folder or a regular file, never as anything else.

    A file with a second name (a hard link) is stored whole under each
    name: tarfile would store the second name as a link, and a SQLite
    snapshot under such a name as a link that carries data, which no reader
    can unpack (extra round J1.2).
    """
    rel_posix = path.relative_to(home).as_posix()
    if _is_left_out(rel_posix):
        return
    if rel_posix in (backup_crypto.LOCK_FILE_NAME, backup_check.RESTORE_LOCK_NAME):
        # The empty lock file of the archive running right now, or of a
        # restore (palaia_hub.restore) a process end cut off.
        return
    if plain:
        _refuse_plain_kept_secret(rel_posix)
    if path.is_dir():
        info = tar.gettarinfo(str(path), arcname=rel_posix)
        tar.addfile(info)
        return
    if path.is_symlink():
        # No legitimate use in a hub home; never followed, never stored.
        return
    base_name = _strip_sqlite_sibling_suffix(path.name)
    if base_name != path.name and path.parent / base_name in sqlite_bases:
        # Represented by the snapshot of its database, which holds exactly
        # what this write-ahead/journal file does. Decided before it is
        # opened: closing the snapshot's connection makes SQLite delete these
        # files when no hub has the database open (issue #1378).
        return
    handle = _open_regular(path)
    if handle is None:
        logger.warning("left %s out of the backup: it is not a regular file", rel_posix)
        return
    with handle:
        _add_file(tar, home, path, rel_posix, handle, sqlite_bases, plain=plain)


#: The stores whose rows oblige every archive to be encrypted, and their
#: tables: :func:`palaia_hub.backup_check.credentials_stored` reads the same.
_CREDENTIAL_TABLES: dict[str, tuple[str, ...]] = {
    backup_check.SECRETS_DB_NAME: (
        backup_check.CREDENTIAL_VALUES_TABLE,
        backup_check.UPSTREAM_OAUTH_TABLE,
    ),
    backup_check.CREDENTIALS_DB_NAME: (backup_check.CREDENTIALS_TABLE,),
}


def _snapshot_holds_credentials(data: bytes, tables: tuple[str, ...]) -> bool:
    """Whether the serialized database ``data`` holds a row in one of
    ``tables``. A table that does not exist holds none; a snapshot that
    cannot be read counts as holding one."""
    conn = sqlite3.connect(":memory:")
    try:
        conn.deserialize(_as_rollback_journal(data))
        for table in tables:
            try:
                row = conn.execute(f"SELECT 1 FROM {table} LIMIT 1").fetchone()  # noqa: S608 - fixed names
            except sqlite3.OperationalError as exc:
                if "no such table" in str(exc):
                    continue
                return True
            if row is not None:
                return True
        return False
    except sqlite3.Error:
        return True
    finally:
        conn.close()


def _without_route_copies(rel_posix: str, data: bytes) -> bytes:
    """The snapshot ``data`` of a secret store without the public copies of
    the network route's credentials (module docstring), their pages
    overwritten; any other snapshot unchanged.

    A store without the route credentials' tables has no copies: there the
    two secrets are the only place the credentials are in, written by the
    earlier version this home still belongs to, and they stay.
    """
    if _credential_store_name(rel_posix) != backup_check.SECRETS_DB_NAME:
        return data
    conn = sqlite3.connect(":memory:")
    try:
        conn.deserialize(_as_rollback_journal(data))
        tables = {row[0] for row in conn.execute("SELECT name FROM sqlite_master")}
        if not {"secrets", ROUTE_CREDENTIALS_TABLE, ROUTE_CHANGES_TABLE} <= tables:
            return data
        conn.execute("PRAGMA secure_delete = ON")
        copies = []
        for name in ROUTE_SECRETS:
            if conn.execute("DELETE FROM secrets WHERE name = ?", (name,)).rowcount:
                copies.append(name)
        if not copies:
            return data
        # Away on purpose: the next start writes them from the rows.
        conn.executemany(
            f"INSERT INTO {ROUTE_CHANGES_TABLE} (name, change_open) VALUES (?, ?) "  # noqa: S608 - fixed name
            "ON CONFLICT(name) DO UPDATE SET change_open = excluded.change_open",
            [(name, ROUTE_CHANGE_OPEN) for name in copies],
        )
        conn.commit()
        return conn.serialize()
    except sqlite3.Error as exc:
        raise BackupError(
            f"could not take the network route's credentials out of the copy of {rel_posix}: {exc}"
        ) from exc
    finally:
        conn.close()


def _as_rollback_journal(data: bytes) -> bytes:
    """A WAL database's header (file format bytes 18-19) cannot be opened in
    memory; read as rollback-journal, its pages are the same."""
    if len(data) >= 20 and data[18:20] == b"\x02\x02":
        return data[:18] + b"\x01\x01" + data[20:]
    return data


def _credential_store_name(rel_posix: str) -> str:
    """The name of the credential store at ``rel_posix`` in the home, or
    ``""``: the hub's own, or one in a folder an earlier restore kept
    (:func:`palaia_hub.backup_check.credential_holders` reads the same)."""
    *folders, name = rel_posix.split("/")
    if all(folder.startswith(backup_check.RESTORE_FOLDER_PREFIX) for folder in folders):
        return name
    return ""


def _refuse_plain_kept_secret(rel_posix: str) -> None:
    """Refuse a plain archive that reaches a secret store, its key or a
    backup key in a folder an earlier restore kept
    (:data:`~palaia_hub.backup_check.KEPT_SECRET_FILES`).

    The plan refuses such a folder already
    (:func:`palaia_hub.backup_check.credential_holders`); one that appears
    while the archive is written is caught here, before it goes in.
    """
    *folders, name = rel_posix.split("/")
    if (
        folders
        and name in backup_check.KEPT_SECRET_FILES
        and all(folder.startswith(backup_check.RESTORE_FOLDER_PREFIX) for folder in folders)
    ):
        raise BackupError(
            f"{'/'.join(folders)} holds the secrets of this hub from before an earlier "
            "restore, so palaia stopped this backup without a password: it would carry "
            "them unencrypted. Fix: set a backup password in the dashboard (Settings › "
            "Backups), then start the backup again."
        )


def _refuse_plain_snapshot(rel_posix: str, data: bytes) -> None:
    """Refuse a plain archive whose snapshot of a credential store holds a
    credential or a sign-in.

    The plan and :func:`~palaia_hub.backup_crypto.plain_archive_lease`
    decide on the stores as they were when the archive started; a sign-in
    to an outside server (SPEC-706) can be stored after that and before its
    store is read here. The snapshot is what goes into the archive, so it
    decides last.
    """
    tables = _CREDENTIAL_TABLES.get(_credential_store_name(rel_posix))
    if tables is None or not _snapshot_holds_credentials(data, tables):
        return
    raise BackupError(
        "a credential or a sign-in to an outside server was stored while this backup "
        "without a password was being written, so palaia stopped it: it would carry "
        "that unencrypted. Fix: set a backup password in the dashboard (Settings › "
        "Backups), then start the backup again."
    )


def _add_file(
    tar: tarfile.TarFile,
    home: Path,
    path: Path,
    rel_posix: str,
    handle: BinaryIO,
    sqlite_bases: set[Path],
    *,
    plain: bool = False,
) -> None:
    if _looks_like_sqlite(handle):
        data = _without_route_copies(rel_posix, _snapshot_sqlite(path))
        if plain:
            _refuse_plain_snapshot(rel_posix, data)
        # The live file's owner, like every other member: a restore that
        # keeps ownership (tar run as root, the documented way) must hand
        # the database back to the user palaia runs as, not to root.
        info = _regular(tar.gettarinfo(str(path), arcname=rel_posix), len(data))
        info.mode = 0o600
        tar.addfile(info, _BytesReader(data))
        sqlite_bases.add(path)
        return
    # The size of the file that is read, not of the name a moment ago.
    info = _regular(
        tar.gettarinfo(arcname=rel_posix, fileobj=handle), os.fstat(handle.fileno()).st_size
    )
    tar.addfile(info, handle)


def _regular(info: tarfile.TarInfo, size: int) -> tarfile.TarInfo:
    """``info`` as a regular file of ``size`` bytes: tarfile describes the
    second name of a file as a hard link to the first (``TarFile.inodes``),
    with no data."""
    if info.islnk():
        info.type = tarfile.REGTYPE
        info.linkname = ""
    if not info.isreg():
        raise BackupError(f"{info.name} is neither a folder nor a regular file")
    info.size = size
    return info


class _BytesReader:
    """The minimal read-only file object :meth:`tarfile.TarFile.addfile`
    needs, over an in-memory snapshot. Avoids pulling in ``io.BytesIO`` just
    to note that this class exists solely to hand ``bytes`` through the same
    ``addfile(info, fileobj)`` path every other tar member uses."""

    __slots__ = ("_data", "_pos")

    def __init__(self, data: bytes) -> None:
        self._data = data
        self._pos = 0

    def read(self, size: int = -1) -> bytes:
        if size < 0:
            chunk = self._data[self._pos :]
            self._pos = len(self._data)
        else:
            chunk = self._data[self._pos : self._pos + size]
            self._pos += len(chunk)
        return chunk


#: How long a blocked ``put`` waits before re-checking whether the consumer
#: has gone away (issue #368) — the ceiling on how long an abandoned build
#: keeps its thread after the client disconnected.
_CANCEL_POLL_SECONDS = 0.25


class _BuildCancelled(Exception):
    """The consumer stopped reading; the builder unwinds quietly."""


class _QueueWriter:
    """A write-only file object that hands ``tarfile``'s output to a queue
    in fixed-size chunks, so :func:`iter_archive_bytes` can stream them out
    without the whole archive ever existing as one in-memory object.

    Every ``put`` watches ``cancelled`` (issue #368): a client that
    disconnects mid-download closes the consuming generator, and the builder
    — blocked on a full queue nobody drains any more — used to live on for
    the whole process lifetime with its buffered chunks, tar state and an
    open file handle. Now it notices within :data:`_CANCEL_POLL_SECONDS`
    and stops.
    """

    def __init__(
        self, sink: queue.Queue[bytes | BaseException | None], cancelled: threading.Event
    ) -> None:
        self._sink = sink
        self._cancelled = cancelled
        self._buffer = bytearray()

    def put(self, item: bytes | BaseException | None) -> None:
        while True:
            if self._cancelled.is_set():
                raise _BuildCancelled
            try:
                self._sink.put(item, timeout=_CANCEL_POLL_SECONDS)
                return
            except queue.Full:
                continue

    def write(self, data: bytes) -> int:
        self._buffer.extend(data)
        while len(self._buffer) >= _CHUNK_SIZE:
            self.put(bytes(self._buffer[:_CHUNK_SIZE]))
            del self._buffer[:_CHUNK_SIZE]
        return len(data)

    def flush(self) -> None:  # pragma: no cover - gzip calls this; no-op
        pass

    def close_out(self) -> None:
        if self._buffer:
            self.put(bytes(self._buffer))
            self._buffer.clear()


#: This palaia reads every archive it writes with restore's reader before
#: it is finished (:class:`_ReadBack`). The installer's fresh start lets an
#: image write an encrypted backup only when it says so
#: (:func:`palaia_hub.backup_check.writer_encrypts`).
ARCHIVE_READ_BACK = True

#: How many written pieces the read-back (:class:`_ReadBack`) may lag
#: behind the writer before the writer waits for it.
_READBACK_DEPTH = 64


class _ReadBack:
    """Reads the ``tar.gz`` while it is written, with
    :func:`~palaia_hub.backup_check.read_archive`: the reader ``palaia
    restore`` unpacks with and the installer checks with.

    An archive that reader would refuse is never handed on as finished: not
    encrypted to its end, not saved under its name, not reported as a
    backup. A plain archive is checked again later by whoever reads it; an
    encrypted one cannot be, without its password, so this is where its
    inside is checked: before encryption, on the same bytes.

    The reader runs on a thread of its own and is fed through a bounded
    queue, so nothing is held whole. Whatever happens, :meth:`close` ends
    that thread: a reader that already refused keeps draining, so the
    writer never waits on it.
    """

    def __init__(self) -> None:
        self._chunks: queue.Queue[bytes | None] = queue.Queue(maxsize=_READBACK_DEPTH)
        self._pending = b""
        self._ended = False
        self._closed = False
        self._verdict: BaseException | None = None
        self._thread = threading.Thread(
            target=self._run, daemon=True, name="palaia-backup-readback"
        )
        self._thread.start()

    # The reading side, on the read-back thread.
    def read(self, size: int = -1) -> bytes:
        while not self._pending:
            if self._ended:
                return b""
            chunk = self._chunks.get()
            if chunk is None:
                self._ended = True
                return b""
            self._pending = chunk
        if size < 0 or size >= len(self._pending):
            data, self._pending = self._pending, b""
        else:
            data, self._pending = self._pending[:size], self._pending[size:]
        return data

    def _run(self) -> None:
        try:
            backup_check.read_archive(self)
        except BaseException as exc:  # noqa: BLE001 - the verdict, raised by finish()
            self._verdict = exc
        while not self._ended:
            if self._chunks.get() is None:
                self._ended = True

    # The writing side, on the builder thread.
    def write(self, data: bytes) -> None:
        self._chunks.put(bytes(data))

    def close(self) -> None:
        if not self._closed:
            self._closed = True
            self._chunks.put(None)
        self._thread.join()

    def finish(self) -> None:
        """Wait for the reader's verdict on everything written."""
        self.close()
        if self._verdict is not None:
            raise BackupError(
                f"the archive just written would not restore ({self._verdict}), so it is not kept"
            ) from self._verdict


class _Tee:
    """What tarfile writes the compressed archive to: the queue that streams
    it out, and the read-back."""

    def __init__(self, writer: _QueueWriter, readback: _ReadBack) -> None:
        self._writer = writer
        self._readback = readback

    def write(self, data: bytes) -> int:
        self._readback.write(data)
        return self._writer.write(data)

    def flush(self) -> None:  # pragma: no cover - gzip calls this; no-op
        pass


def archive_holds(home: Path, path: Path) -> bool:
    """Whether a backup of ``home`` holds the directory at ``path``.

    The archive is ``home``'s own tree, with symlinks never followed
    (:func:`_sorted_walk`). A memory created in a folder elsewhere — the
    setup's and the dashboard's "Folder" option — is therefore not in it,
    and neither is one linked into ``home`` from outside; the dashboard's
    Backups page names those instead of promising every memory.
    """
    try:
        inside = home.expanduser().resolve()
        target = path.expanduser().resolve()
    except (OSError, RuntimeError):
        return False
    return target.is_relative_to(inside)


def _build_in_thread(
    home: Path,
    sink: queue.Queue[bytes | BaseException | None],
    cancelled: threading.Event,
    leased: bool,
    sealing: backup_crypto.Sealing | None,
) -> None:
    writer = _QueueWriter(sink, cancelled)
    try:
        with contextlib.ExitStack() as stack:
            # Issue #1171: no restore into the home while it is read, and
            # one a process end cut off is finished before.
            try:
                stack.enter_context(restore.backup_lease(home))
            except restore.RestoreError as exc:
                raise BackupError(str(exc)) from exc
            if leased:
                try:
                    stack.enter_context(backup_crypto.plain_archive_lease(home))
                except backup_crypto.PlainArchiveRefusedError as exc:
                    raise BackupError(str(exc)) from exc
            if sealing is not None:
                try:
                    backup_crypto.require_same_key(home, sealing)
                except backup_crypto.BackupKeyFileError as exc:
                    raise BackupError(str(exc)) from exc
            readback = _ReadBack()
            stack.callback(readback.close)
            out = _Tee(writer, readback)
            with tarfile.open(fileobj=out, mode="w|gz") as tar:  # type: ignore[call-overload]
                _add_tree(tar, home, plain=leased)
            # Before the last piece goes out: an archive the reader refuses
            # never reaches its end, encrypted or not.
            readback.finish()
        writer.close_out()
    except _BuildCancelled:
        logger.debug("backup archive build abandoned: the download was cancelled")
        return
    except BaseException as exc:  # noqa: BLE001 - handed to the consumer, not swallowed
        logger.exception("backup archive build failed")
        with contextlib.suppress(_BuildCancelled):
            writer.put(exc)
        return
    with contextlib.suppress(_BuildCancelled):
        writer.put(None)


def iter_archive_bytes(home: Path) -> Iterator[bytes]:
    """Yield this hub's backup archive in chunks: the encrypted zip when a
    backup password is set (SPEC-705), else SPEC-604's ``tar.gz``.

    Callers that also name the file use :class:`ArchivePlan` directly, so
    the name and the bytes come from the same decision.
    """
    return ArchivePlan(home).iter_bytes()


def _iter_plain_archive_bytes(
    home: Path, *, leased: bool, sealing: backup_crypto.Sealing | None = None
) -> Iterator[bytes]:
    """Yield the ``tar.gz`` of ``home`` in chunks, building it on a worker
    thread as it goes.

    ``leased``: the ``tar.gz`` is the archive itself (no backup password),
    so the build holds :func:`~palaia_hub.backup_crypto.plain_archive_lease`
    while it reads the home. Inside an encrypted archive it needs none;
    ``sealing`` is then what that archive is encrypted with, checked to be
    still the home's before anything is read.

    A synchronous generator on purpose: FastAPI/Starlette hand a sync
    generator's ``content`` to
    :func:`starlette.concurrency.iterate_in_threadpool`, which runs each
    ``next()`` call — including this generator's blocking ``queue.get()`` —
    off the event loop. The archive is built by a second, dedicated thread
    so ``tarfile``'s own blocking writes never have to fit inside a single
    ``next()`` call either; the two threads only ever talk through the
    bounded queue, which is also what gives a slow client backpressure all
    the way back to the SQLite snapshot loop.
    """
    sink: queue.Queue[bytes | BaseException | None] = queue.Queue(maxsize=_QUEUE_DEPTH)
    cancelled = threading.Event()
    builder = threading.Thread(
        target=_build_in_thread,
        args=(home, sink, cancelled, leased, sealing),
        daemon=True,
        name="palaia-backup-build",
    )
    builder.start()
    try:
        while True:
            item = sink.get()
            if item is None:
                return
            if isinstance(item, BaseException):
                raise item
            yield item
    finally:
        # Whether the archive completed or the client went away (issue
        # #368): tell the builder to stop, free the slot it may be blocked
        # on, and wait for it — briefly, it polls the flag every quarter
        # second.
        cancelled.set()
        with contextlib.suppress(queue.Empty):
            sink.get_nowait()
        builder.join(timeout=5.0)


def _iter_sealed_archive_bytes(home: Path, sealing: backup_crypto.Sealing) -> Iterator[bytes]:
    """Yield the encrypted archive (:mod:`palaia_hub.backup_crypto`) of
    ``home`` in chunks.

    The plain ``tar.gz`` stream is encrypted as it is built, on one more
    worker thread, through the same bounded queue and cancellation as the
    plain archive: nothing is buffered whole and nothing touches disk.
    """
    sink: queue.Queue[bytes | BaseException | None] = queue.Queue(maxsize=_QUEUE_DEPTH)
    cancelled = threading.Event()

    def _seal() -> None:
        writer = _QueueWriter(sink, cancelled)
        plain = _iter_plain_archive_bytes(home, leased=False, sealing=sealing)
        try:
            backup_crypto.write_sealed_archive(plain, sealing, writer)  # type: ignore[arg-type]
            writer.close_out()
        except _BuildCancelled:
            logger.debug("encrypted backup abandoned: the download was cancelled")
            return
        except BaseException as exc:  # noqa: BLE001 - handed to the consumer
            if cancelled.is_set():
                return
            logger.exception("encrypted backup archive build failed")
            with contextlib.suppress(_BuildCancelled):
                writer.put(exc)
            return
        finally:
            closer = getattr(plain, "close", None)
            if closer is not None:
                closer()
        with contextlib.suppress(_BuildCancelled):
            writer.put(None)

    sealer = threading.Thread(target=_seal, daemon=True, name="palaia-backup-seal")
    sealer.start()
    try:
        while True:
            item = sink.get()
            if item is None:
                return
            if isinstance(item, BaseException):
                raise item
            yield item
    finally:
        cancelled.set()
        with contextlib.suppress(queue.Empty):
            sink.get_nowait()
        sealer.join(timeout=5.0)


def write_archive_file(
    home: Path,
    target: Path,
    *,
    mode: int,
    plan: ArchivePlan | None = None,
    overwrite: bool = False,
) -> tuple[Path, int]:
    """Write the archive of ``home`` to the file ``target``; return where it
    is and its size.

    #984: an archive never replaces another one. Two backups started in the
    same second get the same timestamped name; the second is published
    under the next free name (``…-2.tar.gz``) in one step that fails rather
    than replace a file (a hard link). Only ``overwrite`` (a file the person
    named themselves) replaces ``target``.

    The archive streams into a new file next to ``target`` whose name ends in
    :data:`PARTIAL_SUFFIX`, so a run killed midway never leaves a cut-off file
    under a name that looks finished. Once the last byte is written the file
    gets ``mode`` and is synced to disk, then it is renamed to ``target`` and
    the directory is synced too. When this returns, the archive is on disk
    under its final name, and only then may a caller delete older archives
    (issue #840): without the two syncs, a power cut shortly after a backup
    could bring the new archive back empty or under its ``.part`` name, while
    the deletion of the older ones had already reached the disk.

    The archive holds every key this hub has, so no other user may ever open
    it, not even while it is being written (issue #862): the partial file is
    created ``0600`` in the same step that creates it (``mkstemp``), never at
    the umask's mode and narrowed later, since a reader who opened it before a
    ``chmod`` keeps reading. Its name is new on every run, so a ``.part`` file
    left by a killed run, which someone may still hold open, is never written
    into again, and a link put there in its place is never followed.

    The caller creates ``target``'s directory. If this raises, the partial
    file is removed.
    """
    # Each disk step is announced to the SPEC-707 fault points, so the
    # shared harness can fail or cut it off (tests only; a no-op otherwise).
    faults.point("stage", target.with_name(f"{target.name}{PARTIAL_SUFFIX}"))
    fd, name = tempfile.mkstemp(prefix=f"{target.name}.", suffix=PARTIAL_SUFFIX, dir=target.parent)
    partial = Path(name)
    faults.note("created", partial)
    written = 0
    try:
        with os.fdopen(fd, "wb") as handle:
            faults.point("write", partial)
            chunks = (plan if plan is not None else ArchivePlan(home)).iter_bytes()
            for chunk in chunks:
                handle.write(chunk)
                written += len(chunk)
            handle.flush()
            # The final mode before the rename, never after: between the two
            # there would be a window where a finished-looking archive sits at
            # a mode the caller did not ask for.
            partial.chmod(mode)
            faults.point("fsync", partial)
            os.fsync(handle.fileno())
        faults.note("synced", partial)
        # The commit point: from the next step on, the archive may be under
        # its final name.
        faults.point("commit", target)
        if overwrite:
            state_fs.publish(partial, target)
            final = target
        else:
            final = _publish_new(partial, target)
    except BaseException:
        # A partial file left behind would be dead weight in a directory
        # retention deliberately does not touch; but never replace the real
        # error with one from this cleanup. After a process end nothing more
        # happens (a modelled one in tests).
        try:
            state_fs.remove(partial)
        except faults.Crash:
            pass
        except OSError:  # pragma: no cover - the unlink of a file this call made
            logger.warning("could not remove the partial archive %s", partial)
        raise
    state_fs.fsync_dir(target.parent)
    return final, written


def _publish_new(partial: Path, target: Path) -> Path:
    """Give ``partial`` the first free name of ``target``, ``target-2``, …;
    never replace a file that is there."""
    suffix = next((s for s in (SEALED_SUFFIX, PLAIN_SUFFIX) if target.name.endswith(s)), "")
    stem = target.name[: len(target.name) - len(suffix)]
    for number in itertools.count(1):
        candidate = target if number == 1 else target.with_name(f"{stem}-{number}{suffix}")
        try:
            faults.point("publish", candidate)
            os.link(partial, candidate)
        except FileExistsError:
            continue
        except OSError as exc:
            if exc.errno not in (errno.EPERM, errno.EOPNOTSUPP, errno.EXDEV, errno.EMLINK):
                raise
            # No hard links here (a FAT drive). The finished name appears
            # only with the complete archive (issue #1046): the name is
            # reserved under a separate one that retention never counts, and
            # whoever holds the reservation is the only one to publish under
            # it. A reservation a process end leaves behind stays a ``.part``.
            reservation = candidate.with_name(f"{candidate.name}.claim{PARTIAL_SUFFIX}")
            try:
                faults.point("stage", reservation)
                os.close(os.open(reservation, os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o600))
            except FileExistsError:
                continue
            faults.note("created", reservation)
            try:
                taken = os.path.lexists(candidate)
                if not taken:
                    state_fs.publish(partial, candidate)
            finally:
                try:
                    state_fs.remove(reservation)
                except OSError as exc:
                    logger.warning("could not remove the reservation %s (%s)", reservation, exc)
            if taken:
                continue
            return candidate
        faults.note("created", candidate)
        # The new name is on the disk before the partial one goes: never a
        # moment where a power cut could leave neither.
        state_fs.fsync_dir(target.parent)
        try:
            state_fs.remove(partial)
        except OSError as exc:
            # The archive is complete and durable under its name; the second
            # name of the same file is only a leftover now.
            logger.warning("could not remove the partial archive %s (%s)", partial, exc)
        return candidate
    raise AssertionError("unreachable")  # pragma: no cover


__all__ = [
    "ARCHIVE_MEDIA_TYPE",
    "PARTIAL_SUFFIX",
    "PLAIN_SUFFIX",
    "SEALED_ARCHIVE_MEDIA_TYPE",
    "SEALED_SUFFIX",
    "ArchivePlan",
    "BackupError",
    "archive_filename",
    "archive_holds",
    "iter_archive_bytes",
    "write_archive_file",
]
