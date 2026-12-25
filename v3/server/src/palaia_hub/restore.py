"""``palaia restore``: unpack a backup archive into a folder (SPEC-705,
extending SPEC-604's offline restore).

SPEC-604's archive is a plain ``tar.gz`` that ``tar`` unpacks on its own.
An encrypted archive (:mod:`palaia_hub.backup_crypto`) needs the backup
password first; this command takes both kinds, so the documented restore is
one command either way. It never runs against a live hub: the folder it
restores into must be empty, or ``--replace`` clears it, and the docs say to
stop palaia first.

The password is checked against the archive's own ``key.age`` before
anything in the target folder is touched: a wrong password restores
nothing and deletes nothing.

**Nothing in the target changes until the whole archive is in.** The archive
is decrypted, authenticated and unpacked completely into a private
(``0700``) folder first; only then are the folder's old contents moved
aside and the restored ones moved in, and the old ones deleted last. A
damaged or changed archive, a full disk or a wrong password therefore
leaves the target exactly as it was, ``--replace`` or not; a move that
fails halfway is undone. The private folder sits inside the target, not
next to it: the target is often a mounted volume (the Docker command in
the guide restores into ``/data``), and a move between two file systems is
a copy, not a rename. The restore therefore needs room for a second copy
of the hub until it is done.

**A restore a process end cut off is finished at the next start**
(SPEC-707). Before its private folders are made, a journal
(``.palaia-restore.json``) names them (state ``unpacking``). Once the
archive is unpacked and synced, the journal is rewritten to also name what
the archive holds (state ``moving``): the commit point. Writing it, every
move and every removal is a step the fault-injection harness can fail.
Before the commit point, a cut-off restore changed nothing in the target,
and the folders its journal names are removed. After it, the next ``palaia
restore`` or ``palaia serve`` finishes the moves (:func:`finish_interrupted`),
so the target never stays a mix of old and restored files.

Only folders a journal names are ever removed or moved (issue #1046). A
``.palaia-restore-*`` folder no journal names stays where it is: rc16 kept
the original files in ``.palaia-restore-old-*`` when a failed restore could
not move them back, for the owner to rescue by hand. One of the same name
in the archive (a backup of a home that kept one) gets a new name of its
own, so both are kept (issue #1091).

**One at a time** (issue #1091). A restore and :func:`finish_interrupted`
hold a lock on the target (``flock`` on the target folder itself) — the
restore from before it looks for a cut-off run until after its swap. A
``palaia serve`` or a second restore started meanwhile would otherwise read
the running restore's journal as a cut-off one and remove the folder it is
unpacking into. Whoever finds the lock taken stops with a message instead
of waiting. A backup of the folder holds the same lock shared
(:func:`backup_lease`, issue #1171), and finishes a cut-off restore first,
so no archive holds a restore's journal or private folders; a journal an
archive holds anyway (written by an earlier build) is never moved in.
"""

from __future__ import annotations

import contextlib
import fcntl
import json
import logging
import os
import secrets
import shutil
import stat
import tarfile
from collections.abc import Callable, Iterator
from dataclasses import dataclass
from pathlib import Path
from typing import IO

from . import backup_check, backup_crypto
from .state import faults
from .state import fs as state_fs

logger = logging.getLogger(__name__)


class RestoreError(RuntimeError):
    """A restore that cannot be carried out. A plain sentence for the owner."""


class _StrandedError(RestoreError):
    """Moving the files in failed and moving the old ones back failed too:
    both sets are kept where the message says."""


@dataclass(frozen=True)
class RestoreReport:
    into: Path
    members: int
    encrypted: bool


def _is_plain_archive(path: Path) -> bool:
    try:
        with path.open("rb") as handle:
            return handle.read(2) == b"\x1f\x8b"
    except OSError:
        return False


#: What a damaged, changed or cut-off archive (or a full disk) raises while
#: it is unpacked.
_UNPACK_ERRORS = (tarfile.TarError, backup_check.ArchiveDamaged, *backup_check.GZIP_ERRORS)

#: The private folders a restore keeps inside the target while it runs.
_STAGING_PREFIX = backup_check.RESTORE_FOLDER_PREFIX
_OLD_PREFIX = f"{_STAGING_PREFIX}old-"
#: The journal of a restore that is moving its files in: the commit point.
JOURNAL_NAME = ".palaia-restore.json"
#: The name of the lock file earlier builds held in the target while a
#: restore ran. A restore now locks the target folder itself
#: (:func:`_target_lock`); one such file left behind is never moved, never
#: restored and never backed up, and nothing opens it any more.
LOCK_NAME = backup_check.RESTORE_LOCK_NAME


@contextlib.contextmanager
def _target_lock(into: Path, *, shared: bool = False) -> Iterator[int]:
    """Hold the restore lock of the existing folder ``into``; yields the
    open folder, whose lock :func:`_lock` can convert.

    The lock is ``flock`` on the folder itself, not on a file in it: a run
    that ends, however it ends, leaves nothing behind that could keep a
    later one from taking the lock. A lock file left by a restore run as
    ``root`` could not even be opened by the hub's own account, and every
    start of the hub would stop at it. A restore holds it exclusively; a
    backup of the folder (:func:`backup_lease`) and a start that finds no
    cut-off restore hold it ``shared``. Raises :class:`RestoreError` at
    once if another process holds it in a way that excludes this one.
    """
    flags = os.O_RDONLY | getattr(os, "O_DIRECTORY", 0) | getattr(os, "O_CLOEXEC", 0)
    try:
        fd = os.open(into, flags)
    except OSError as exc:
        raise RestoreError(
            f"palaia could not open {into} ({exc.strerror}) to keep two restores of it "
            "from running at once."
        ) from exc
    try:
        _lock(fd, into, fcntl.LOCK_SH if shared else fcntl.LOCK_EX)
        _refuse_while_an_earlier_build_restores(into)
        yield fd
    finally:
        os.close(fd)  # releases the lock


def _refuse_while_an_earlier_build_restores(into: Path) -> None:
    """Stop while a restore an earlier build runs holds its lock file
    (issue #1200).

    Earlier builds locked :data:`LOCK_NAME` in the folder, not the folder
    itself. While one of them restores (an upgrade in the middle of it),
    its journal is a live one, never a cut-off one. The lock is only
    tested, never kept: no process of this build ever holds it, so a lock
    the kernel lists on it is such a restore's. A file this process cannot
    open (left by a run as ``root``) is looked up in ``/proc/locks``.
    """
    flags = os.O_RDONLY | os.O_NONBLOCK | getattr(os, "O_NOFOLLOW", 0) | getattr(os, "O_CLOEXEC", 0)
    try:
        fd = os.open(into / LOCK_NAME, flags)
    except PermissionError:
        if _locked_by_anyone(into / LOCK_NAME):
            raise _earlier_restore_running(into) from None
        return
    except OSError:
        return  # none there, or not a file palaia would lock
    try:
        if stat.S_ISREG(os.fstat(fd).st_mode):
            try:
                fcntl.flock(fd, fcntl.LOCK_SH | fcntl.LOCK_NB)
            except BlockingIOError:
                raise _earlier_restore_running(into) from None
    finally:
        os.close(fd)  # never kept


def _earlier_restore_running(into: Path) -> RestoreError:
    return RestoreError(
        f"A restore into {into} by an earlier version of palaia is running right now. "
        "Wait until it has ended, then try again."
    )


def _locked_by_anyone(path: Path) -> bool:
    """Whether the kernel lists a lock held on ``path`` (``/proc/locks``);
    ``False`` where that list cannot be read."""
    try:
        info = os.stat(path, follow_symlinks=False)
        listed = Path("/proc/locks").read_text(encoding="ascii", errors="replace")
    except OSError:
        return False
    wanted = (os.major(info.st_dev), os.minor(info.st_dev), info.st_ino)
    for line in listed.splitlines():
        fields = line.split()
        if "->" in fields:
            continue  # waiting for the lock, not holding it
        for field in fields:
            parts = field.split(":")
            if len(parts) != 3 or not all(parts):
                continue
            try:
                seen = (int(parts[0], 16), int(parts[1], 16), int(parts[2]))
            except ValueError:
                continue
            if seen == wanted:
                return True
    return False


def _lock(fd: int, into: Path, operation: int) -> None:
    """Take (or convert to) ``operation`` on the open folder ``fd``, at once."""
    try:
        fcntl.flock(fd, operation | fcntl.LOCK_NB)
    except BlockingIOError:
        raise RestoreError(
            f"A restore into {into} is running right now, or palaia is finishing one there "
            "or writing a backup of it. Wait until it has ended, then try again."
        ) from None
    except OSError as exc:
        raise RestoreError(
            f"palaia could not lock {into} ({exc.strerror}), which keeps two restores "
            "of it from running at once."
        ) from exc


@contextlib.contextmanager
def backup_lease(home: Path) -> Iterator[None]:
    """Hold off restores into ``home`` while a backup of it is written.

    Issue #1171: a backup taken while a restore was cut off, or running,
    archived the restore's journal and private folders as ordinary files;
    restoring that archive later could leave a half-restored hub. A backup
    therefore holds the restore lock of ``home`` shared for as long as it
    reads it: no restore starts meanwhile, and a running one stops the
    backup with :class:`RestoreError`. A restore a process end cut off is
    finished first, under the exclusive lock.
    """
    with _target_lock(home, shared=True) as fd:
        while os.path.lexists(home / JOURNAL_NAME):
            _lock(fd, home, fcntl.LOCK_EX)
            _finish_interrupted(home)
            _lock(fd, home, fcntl.LOCK_SH)
        yield


def _remove(path: Path) -> None:
    if path.is_dir() and not path.is_symlink():
        shutil.rmtree(path)
    else:
        path.unlink()


def _unpack(source: IO[bytes], staging: Path, *, encrypted: bool) -> int:
    """Unpack the ``tar.gz`` stream ``source`` into ``staging``; how many
    members it held.

    Damage anywhere in the archive fails here, before the target is touched.
    The archive is read by :func:`~palaia_hub.backup_check.read_archive`,
    the very reader the installer runs on a backup before it deletes
    palaia's data, and the backup on every archive before it is encrypted:
    tarfile on its own ends an archive without an error at the first
    damaged, cut-off or empty header after the first member, and would
    restore only the members before it. The stream is read to its very end
    there, past the tar's end marker: gzip checks its CRC and length, and
    age (``encrypted``) authenticates its last chunk here.
    """

    def extract(tar: tarfile.TarFile, member: tarfile.TarInfo) -> None:
        # The installer's check of each member first (a hard link to a member
        # that is not before it would otherwise end the restore in a
        # KeyError), then "data": no absolute paths, nothing outside
        # `staging`, no device files, no set-uid bits; files belong to
        # whoever runs the restore.
        backup_check.check_member(tar, member)
        tar.extract(member, staging, filter="data")

    members = backup_check.read_archive(source, extract)
    if encrypted:
        while source.read(1 << 16):
            pass
    return members


def _move(src: Path, dst: Path) -> None:
    """One move of a restore: a step the harness can fail."""
    faults.point("move", dst)
    src.rename(dst)


def _private_folders(into: Path) -> tuple[Path, Path]:
    """New names for one run's private folders: unpacked, and set aside."""
    run = secrets.token_hex(6)
    return into / f"{_STAGING_PREFIX}{run}", into / f"{_OLD_PREFIX}{run}"


def _write_journal(into: Path, staging: Path, old: Path, restored: list[str] | None = None) -> None:
    """``restored`` ``None``: the run is unpacking (no commit yet)."""
    body: dict[str, object] = {"staging": staging.name, "old": old.name}
    if restored is None:
        body["state"] = "unpacking"
    else:
        body["state"] = "moving"
        body["restored"] = restored
    state_fs.write_file(
        into / JOURNAL_NAME,
        json.dumps(body).encode("utf-8"),
        what="the journal of the restore",
        strict=True,
    )


def _complete(into: Path, staging: Path, old: Path, restored: set[str]) -> None:
    """Move every old entry aside and every restored one in, from wherever a
    cut-off run left them; then remove the old ones, the private folders and
    the journal. Safe to run again after any step of it."""
    skip = {staging.name, old.name, JOURNAL_NAME, LOCK_NAME}
    for child in sorted(into.iterdir()):
        if child.name in skip or _foreign_private(child):
            continue
        if child.name in restored and not (staging / child.name).exists():
            continue  # already the restored one
        _move(child, old / child.name)
    for child in sorted(staging.iterdir()):
        _move(child, into / child.name)
    state_fs.fsync_dir(into)
    state_fs.remove_tree(old)
    state_fs.remove_tree(staging)
    state_fs.remove(into / JOURNAL_NAME)
    state_fs.fsync_dir(into)


def finish_interrupted(into: Path) -> bool:
    """Finish a restore into ``into`` that a process end cut off; ``True``
    if there was one. Without a journal the cut-off run had changed nothing
    in ``into``: its private folders go. With one, its moves are completed.
    Run before anything reads ``into``: ``palaia restore`` and ``palaia
    serve`` do. Raises :class:`RestoreError` while a restore into ``into``
    runs (:func:`_target_lock`): its journal is not a cut-off one."""
    if not into.is_dir():
        return False
    # Shared first (issue #1171): a backup being written (shared too) does
    # not keep palaia from starting, and no restore runs meanwhile.
    with _target_lock(into, shared=True) as fd:
        state_fs.sweep_staged(into / JOURNAL_NAME)
        if not os.path.lexists(into / JOURNAL_NAME):
            _keep_foreign(into)
            return False
        _lock(fd, into, fcntl.LOCK_EX)
        return _finish_interrupted(into)


def _finish_interrupted(into: Path) -> bool:
    """:func:`finish_interrupted`, with the target's lock held."""
    journal = into / JOURNAL_NAME
    # A journal never written to its name: what it was to name was not made
    # (unpacking) or not committed (moving); the journal before it stands.
    state_fs.sweep_staged(journal)
    data = state_fs.read_bytes(journal, "the journal of the restore")
    if data is None:
        _keep_foreign(into)
        return False
    try:
        body = json.loads(data)
        staging, old = into / body["staging"], into / body["old"]
        # rc17 wrote the commit-point journal without a state.
        state = body.get("state", "moving")
        restored = set(body["restored"]) if state == "moving" else set()
        if state not in ("unpacking", "moving"):
            raise ValueError(f"unknown state {state!r}")
    except (ValueError, KeyError, TypeError, AttributeError) as exc:
        raise RestoreError(
            f"{journal} is damaged ({exc}); palaia cannot tell which files there are "
            "the restored ones. Restore the backup again with --replace."
        ) from exc
    for folder in (staging, old):
        if not folder.name.startswith(_STAGING_PREFIX) or folder.parent != into:
            raise RestoreError(f"{journal} names a folder palaia did not make.")
    if state == "unpacking":
        # Cut off before the commit point: nothing in ``into`` changed.
        state_fs.remove_tree(staging)
        state_fs.remove_tree(old)
        state_fs.remove(journal)
        state_fs.fsync_dir(into)
    else:
        for folder in (staging, old):
            folder.mkdir(mode=0o700, exist_ok=True)
        _complete(into, staging, old, restored)
    _keep_foreign(into)
    return True


def _foreign_private(child: Path) -> bool:
    """A restore's private folder that no journal in its folder names.

    Called only once this run's own folders are skipped: any other is an
    earlier run's that palaia cannot attribute, such as the original files
    rc16 kept in ``.palaia-restore-old-*`` after a failed restore.
    """
    return child.name.startswith(_STAGING_PREFIX) and state_fs.kind_of(child) == "a folder"


def _keep_foreign(into: Path) -> None:
    """Leave folders an earlier restore left that no journal names, and say so."""
    for child in sorted(into.iterdir()):
        if _foreign_private(child):
            logger.warning(
                "%s was left by an earlier restore that palaia cannot finish; it may hold "
                "the files from before that restore. It is kept: look inside, move back "
                "what you need, then delete it.",
                child,
            )


def _make_room(into: Path, staging: Path) -> None:
    """Before the journal names what the archive holds: a folder an earlier
    restore left that the archive holds under a name ``into`` keeps one of
    its own under gets a new name, so both are kept (issue #1091); a lock
    file the archive holds is not restored, and neither is a restore
    journal (issue #1171: it would replace this restore's own)."""
    for child in sorted(staging.iterdir()):
        if child.name in (LOCK_NAME, JOURNAL_NAME):
            if state_fs.kind_of(child) == "a folder":
                state_fs.remove_tree(child)
            else:
                state_fs.remove(child)
        elif child.name.startswith(_STAGING_PREFIX) and os.path.lexists(into / child.name):
            while True:
                renamed = f"{child.name}-{secrets.token_hex(4)}"
                if not os.path.lexists(into / renamed) and not os.path.lexists(staging / renamed):
                    break
            _move(child, staging / renamed)
            logger.warning(
                "the backup holds %s, a folder an earlier restore left, and %s keeps one of "
                "that name too; both are kept, the one from the backup as %s.",
                child.name,
                into,
                into / renamed,
            )


def _swap_in(into: Path, staging: Path, old: Path) -> None:
    """Move ``into``'s old contents aside and ``staging``'s in, then delete
    the old ones. A move that fails is undone, so ``into`` holds either
    everything it held before or everything the archive held. A process end
    after the journal is finished at the next start."""
    faults.point("stage", old)
    old.mkdir(mode=0o700)
    _make_room(into, staging)
    # Everything unpacked reaches the disk before the journal says so.
    state_fs.sync_tree(staging)
    _write_journal(into, staging, old, sorted(child.name for child in staging.iterdir()))
    moved_out: list[str] = []
    moved_in: list[str] = []
    try:
        for child in sorted(into.iterdir()):
            if (
                child in (staging, old)
                or child.name in (JOURNAL_NAME, LOCK_NAME)
                or _foreign_private(child)
            ):
                continue
            _move(child, old / child.name)
            moved_out.append(child.name)
        for child in sorted(staging.iterdir()):
            _move(child, into / child.name)
            moved_in.append(child.name)
        state_fs.fsync_dir(into)
    except OSError as exc:
        try:
            for name in reversed(moved_in):
                _move(into / name, staging / name)
            for name in reversed(moved_out):
                _move(old / name, into / name)
            state_fs.fsync_dir(into)
            state_fs.remove(into / JOURNAL_NAME)
        except OSError as undo:
            raise _StrandedError(
                f"The restored files could not be moved into {into} ({exc}), and moving "
                f"the old ones back failed too ({undo}). Run the same `palaia restore` "
                "again, or start palaia: either finishes this restore."
            ) from exc
        state_fs.remove_tree(old)
        raise RestoreError(
            f"The restored files could not be moved into {into} ({exc}). Nothing was changed there."
        ) from exc
    try:
        state_fs.remove_tree(old)
        state_fs.remove(into / JOURNAL_NAME)
        state_fs.fsync_dir(into)
    except OSError as exc:
        raise RestoreError(
            f"The backup was restored into {into}, but the old files set aside in {old} "
            f"could not be deleted ({exc}). Run `palaia restore` again or start palaia; "
            "either deletes them."
        ) from exc


def _journal_state(into: Path) -> str | None:
    """The state the journal in ``into`` records; ``None`` without one."""
    data = state_fs.read_bytes(into / JOURNAL_NAME, "the journal of the restore")
    if data is None:
        return None
    try:
        body = json.loads(data)
        return str(body.get("state", "moving"))
    except (ValueError, AttributeError) as exc:
        raise RestoreError(f"{into / JOURNAL_NAME} is damaged ({exc}).") from exc


@contextlib.contextmanager
def _plain_stream(path: Path) -> Iterator[IO[bytes]]:
    with path.open("rb") as handle:
        yield handle


def restore_archive(
    archive: Path, into: Path, *, password: Callable[[], str], replace: bool = False
) -> RestoreReport:
    """Unpack ``archive`` into ``into``.

    ``password`` is asked only for an encrypted archive. Raises
    :class:`RestoreError` (or a
    :class:`~palaia_hub.backup_crypto.WrongBackupPasswordError`) without
    having changed ``into`` when the archive, the folder or the password is
    not right.
    """
    try:
        if not archive.is_file():
            raise RestoreError(f"There is no file {archive}.")
        with archive.open("rb"):
            pass
    except OSError as exc:
        raise RestoreError(
            f"palaia may not read {archive} ({exc.strerror}). Nothing was changed. Fix: give "
            "the account that runs this command read access to the file and its folder."
        ) from exc
    encrypted = backup_crypto.is_sealed_archive(archive)
    if not encrypted and not _is_plain_archive(archive):
        raise RestoreError(
            f"{archive.name} is not a palaia backup (neither an encrypted .zip nor a .tar.gz)."
        )
    if into.exists() and not into.is_dir():
        raise RestoreError(f"{into} is not a folder.")
    created = not into.exists()
    into.mkdir(parents=True, exist_ok=True)
    try:
        # Held from the look for a cut-off run until after the swap.
        with _target_lock(into):
            return _restore_locked(
                archive, into, encrypted=encrypted, password=password, replace=replace
            )
    except BaseException:
        if created:
            # Only while it is empty: a run whose journal says it is moving
            # is finished from there.
            with contextlib.suppress(OSError):
                into.rmdir()
        raise


def _restore_locked(
    archive: Path,
    into: Path,
    *,
    encrypted: bool,
    password: Callable[[], str],
    replace: bool,
) -> RestoreReport:
    """:func:`restore_archive` in the existing folder ``into``, its lock held."""
    _finish_interrupted(into)
    if any(c.name != LOCK_NAME for c in into.iterdir()) and not replace:
        raise RestoreError(
            f"{into} is not empty. Fix: restore into an empty folder, or add --replace to "
            "delete what is in it first (stop palaia before you do)."
        )

    stream: contextlib.AbstractContextManager[IO[bytes]]
    if encrypted:
        # Raises WrongBackupPasswordError before anything below runs.
        stream = backup_crypto.open_sealed_payload(archive, password())
    else:
        stream = _plain_stream(archive)

    with stream as source:
        # 0700, and a new name on every run: nobody else reads the restored
        # keys while they are unpacked, and nothing from an earlier run is
        # written into again. The journal names both folders before they
        # exist, so the next start removes only this run's (issue #1046).
        staging, old = _private_folders(into)
        try:
            _write_journal(into, staging, old)
            faults.point("stage", staging)
            staging.mkdir(mode=0o700)
            try:
                faults.point("write", staging)
                members = _unpack(source, staging, encrypted=encrypted)
            except _UNPACK_ERRORS as exc:
                raise RestoreError(
                    f"The backup could not be unpacked completely ({exc}). Nothing in {into} "
                    "was changed."
                ) from exc
            # Imported here: the marketplace is no part of the other commands.
            from .market.kept_data import doubt_restored

            doubt_restored(staging)
            _swap_in(into, staging, old)
            state_fs.remove_tree(staging)
        except _StrandedError:
            raise
        except BaseException:
            # After a process end nothing more happens (a modelled one in
            # tests); the next start removes or finishes what is left. In
            # this process: a run that did not reach its commit point, or
            # undid its moves and dropped its journal, removes its folders;
            # one whose journal says it is moving is finished from there.
            with contextlib.suppress(OSError, faults.Crash, RestoreError):
                if _journal_state(into) in ("unpacking", None):
                    state_fs.remove_tree(staging)
                    state_fs.remove_tree(old)
                    state_fs.remove(into / JOURNAL_NAME)
            raise
    return RestoreReport(into=into, members=members, encrypted=encrypted)


__all__ = [
    "JOURNAL_NAME",
    "backup_lease",
    "LOCK_NAME",
    "RestoreError",
    "RestoreReport",
    "finish_interrupted",
    "restore_archive",
]
