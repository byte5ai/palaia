"""The disk steps a state change is made of (SPEC-707).

Each function is one step, announced to :mod:`.faults` before it runs and
reported to it once it reached the disk (``faults.note``), so a test can
fail any step and model what a power cut right after it leaves.

Nothing here follows a symbolic link: a state file is opened with
``O_NOFOLLOW``, and a link, a pipe or a device where a state file belongs
is reported as damage, never written through (issue #977: a named pipe
blocked the backup; issue #993: a link target's mode was changed).
"""

from __future__ import annotations

import errno
import logging
import os
import shutil
import stat
from pathlib import Path
from typing import BinaryIO

from . import faults
from .errors import StateDamaged, StateUnreadable

#: Suffix of a new version written aside. Shared with
#: :data:`palaia_hub.vault.atomic.TEMP_SUFFIX`, so the vault's sweeper and
#: the watcher's ignore rules treat it the same way.
NEW_SUFFIX = ".palaia-tmp"
#: Suffix of the link that keeps the last published version until commit.
OLD_SUFFIX = ".palaia-old"

logger = logging.getLogger(__name__)

_NOFOLLOW = getattr(os, "O_NOFOLLOW", 0)
_CLOEXEC = getattr(os, "O_CLOEXEC", 0)
_NONBLOCK = getattr(os, "O_NONBLOCK", 0)
_CHUNK = 1 << 16


def staged_name(target: Path, txid: str) -> Path:
    """Where the new version of ``target`` is written aside."""
    return target.with_name(f".{target.name}.{txid}{NEW_SUFFIX}")


def old_name(target: Path, txid: str) -> Path:
    """Where the last published version of ``target`` is kept until commit."""
    return target.with_name(f".{target.name}.{txid}{OLD_SUFFIX}")


def kind_of(path: Path) -> str | None:
    """``"file"``, ``"missing"``, or what else is there (never follows a link)."""
    try:
        info = os.lstat(path)
    except FileNotFoundError:
        return "missing"
    if stat.S_ISREG(info.st_mode):
        return "file"
    if stat.S_ISLNK(info.st_mode):
        return "a link"
    if stat.S_ISDIR(info.st_mode):
        return "a folder"
    if stat.S_ISFIFO(info.st_mode):
        return "a named pipe"
    return "a special file"


def require_file_or_missing(path: Path, what: str) -> bool:
    """Whether ``path`` is a regular file; ``False`` if missing.

    Raises :class:`StateDamaged` for anything else at that name.
    """
    kind = kind_of(path)
    if kind == "missing":
        return False
    if kind != "file":
        raise StateDamaged(path, what, f"it is {kind}, not a file")
    return True


def read_bytes(path: Path, what: str) -> bytes | None:
    """The bytes of the regular file ``path``; ``None`` only if it is missing.

    Never follows a link and never blocks on a pipe: anything but a regular
    file is :class:`StateDamaged`. Any read error is :class:`StateUnreadable`
    — never "missing", never "empty" (issue #995).
    """
    try:
        fd = os.open(path, os.O_RDONLY | _NOFOLLOW | _NONBLOCK | _CLOEXEC)
    except FileNotFoundError:
        return None
    except OSError as exc:
        if exc.errno == errno.ELOOP:
            raise StateDamaged(path, what, "it is a link, not a file") from exc
        raise StateUnreadable(path, what, exc) from exc
    try:
        info = os.fstat(fd)
        if not stat.S_ISREG(info.st_mode):
            raise StateDamaged(path, what, f"it is {kind_of(path) or 'not a file'}, not a file")
        chunks: list[bytes] = []
        while chunk := os.read(fd, _CHUNK):
            chunks.append(chunk)
        return b"".join(chunks)
    except OSError as exc:
        raise StateUnreadable(path, what, exc) from exc
    finally:
        os.close(fd)


def ensure_dir(path: Path) -> None:
    """Create ``path`` (owner-only) and make its entry durable."""
    if path.is_dir():
        return
    missing: list[Path] = []
    cursor = path
    while not cursor.exists():
        missing.append(cursor)
        cursor = cursor.parent
    for folder in reversed(missing):
        faults.point("mkdir", folder)
        try:
            folder.mkdir(mode=0o700)
        except FileExistsError:
            continue
        faults.note("created", folder)
        fsync_dir(folder.parent)


def write_new(path: Path, data: bytes, *, mode: int = 0o600) -> None:
    """Create ``path`` (it must not exist), write ``data`` and sync it."""
    faults.point("stage", path)
    fd = os.open(path, os.O_WRONLY | os.O_CREAT | os.O_EXCL | _NOFOLLOW | _CLOEXEC, mode)
    faults.note("created", path)
    try:
        os.fchmod(fd, mode)
        faults.point("write", path)
        view = memoryview(data)
        while view:
            written = os.write(fd, view)
            view = view[written:]
        faults.point("fsync", path)
        os.fsync(fd)
        faults.note("synced", path)
    finally:
        os.close(fd)


def write_new_from(
    path: Path, source: BinaryIO, *, mode: int = 0o600, mtime: float | None = None
) -> int:
    """Create ``path`` from the stream ``source``, set its time, sync it.

    For a large file (an imported note, an attachment) that is copied, not
    held in memory. Returns the bytes written.
    """
    faults.point("stage", path)
    fd = os.open(path, os.O_WRONLY | os.O_CREAT | os.O_EXCL | _NOFOLLOW | _CLOEXEC, mode)
    faults.note("created", path)
    size = 0
    try:
        os.fchmod(fd, mode)
        faults.point("write", path)
        while chunk := source.read(_CHUNK):
            view = memoryview(chunk)
            while view:
                written = os.write(fd, view)
                view = view[written:]
                size += written
        if mtime is not None:
            os.utime(fd, (mtime, mtime))
        faults.point("fsync", path)
        os.fsync(fd)
        faults.note("synced", path)
    finally:
        os.close(fd)
    return size


def sync_tree(root: Path) -> None:
    """Sync every file and folder under ``root``, deepest first, and ``root``.

    For files another step wrote (an unpacked archive) before something is
    stored that relies on them being there after a power cut.
    """
    for folder, dirs, names in os.walk(root, topdown=False):
        base = Path(folder)
        for name in names:
            path = base / name
            faults.point("fsync", path)
            fd = os.open(path, os.O_RDONLY | _NOFOLLOW | _NONBLOCK | _CLOEXEC)
            try:
                if stat.S_ISREG(os.fstat(fd).st_mode):
                    os.fsync(fd)
                    faults.note("synced", path)
            finally:
                os.close(fd)
        del dirs
        fsync_dir(base)


def verify(path: Path, data: bytes, what: str) -> None:
    """Read ``path`` back and compare it with what was written."""
    faults.point("verify", path)
    back = read_bytes(path, what)
    if back != data:
        raise OSError(errno.EIO, f"the new version of {what} did not read back as written")


def old_staged_name(old: Path) -> Path:
    """Where a copy of the published version is written before it is ``old``.

    Ends in :data:`NEW_SUFFIX`: a half-written copy is a temp file, never a
    kept version a rollback would put back.
    """
    return old.with_name(f"{old.name}{NEW_SUFFIX}")


def link_old(target: Path, old: Path) -> None:
    """Keep the published version of ``target`` under ``old`` until commit.

    ``old`` only ever holds the complete published version: a rollback puts
    whatever is there back over ``target``.
    """
    faults.point("keep-old", old)
    try:
        os.link(target, old, follow_symlinks=False)
    except OSError as exc:
        if exc.errno not in (errno.EPERM, errno.EOPNOTSUPP, errno.EXDEV, errno.EMLINK):
            raise
        # A file system without hard links: a synced copy does the same. It
        # is written aside, read back, and only then named ``old``, so an
        # abort or a full disk during the copy never leaves a short version
        # under the name a rollback restores (issue #1046).
        data = read_bytes(target, str(target))
        if data is None:
            raise
        mode = stat.S_IMODE(os.lstat(target).st_mode)
        staged = old_staged_name(old)
        try:
            write_new(staged, data, mode=mode)
            verify(staged, data, str(target))
            publish(staged, old)
        except BaseException:
            faults.quietly(remove, staged)
            raise
        return
    faults.note("created", old)


def publish(src: Path, dst: Path) -> None:
    """Rename ``src`` over ``dst`` in one step."""
    faults.point("publish", dst)
    os.replace(src, dst)
    faults.note("renamed", src, dst)


def remove(path: Path) -> None:
    """Remove the entry ``path`` if it is there (never a link's target)."""
    faults.point("remove", path)
    try:
        os.unlink(path)
    except FileNotFoundError:
        return
    faults.note("removed", path)


def remove_tree(path: Path) -> None:
    """Remove the folder ``path`` and everything in it, if it is there.

    Links inside are removed, never followed. A clean-up step like
    :func:`remove`: announced, so a modelled process end stops it too.
    """
    faults.point("remove", path)
    if kind_of(path) == "missing":
        return
    files = [Path(f) / n for f, _d, names in os.walk(path) for n in names]
    shutil.rmtree(path)
    for name in files:
        faults.note("removed", name)


def fsync_dir(path: Path) -> None:
    """Make the entries of the folder ``path`` durable.

    Platforms that cannot open a folder (Windows) keep the rename atomic,
    only its durability across a power cut is weaker there.
    """
    faults.point("fsync-dir", path)
    try:
        fd = os.open(path, os.O_RDONLY | _CLOEXEC)
    except PermissionError:  # pragma: no cover - platform dependent
        # Only Windows refuses to open a folder; anywhere else this is a
        # real failure (no file descriptors left, a vanished folder) and the
        # change must not report itself durable (issue #1046).
        if os.name == "nt":
            return
        raise
    try:
        os.fsync(fd)
    except OSError as exc:  # pragma: no cover - platform dependent
        if exc.errno not in (errno.EINVAL, errno.ENOTSUP):
            raise
    finally:
        os.close(fd)
    faults.note("dir-synced", path)


def write_file(
    target: Path, data: bytes, *, mode: int = 0o600, what: str | None = None, strict: bool = False
) -> None:
    """Replace one stand-alone file atomically and durably.

    For a file that changes on its own, with no other file that has to
    change with it. Written aside, synced, read back, renamed into place,
    and the folder synced. A link or special file at ``target`` is refused.

    The rename is the commit point: an error before it leaves the old
    version and is raised. An error in the final folder sync comes after
    it — the new version is in place and is what every reader sees — so it
    is logged, not raised: a caller must never undo in memory a change that
    stands on disk. ``strict`` raises it all the same, for a write whose
    durability later steps rely on (a transaction's journal).

    Several files that must change together go through a
    :class:`~palaia_hub.state.txn.Transaction` instead.
    """
    label = what or str(target)
    ensure_dir(target.parent)
    require_file_or_missing(target, label)
    staged = target.with_name(f".{target.name}.{os.urandom(6).hex()}{NEW_SUFFIX}")
    try:
        write_new(staged, data, mode=mode)
        verify(staged, data, label)
        faults.point("commit", target)
        publish(staged, target)
    except BaseException:
        faults.quietly(remove, staged)
        raise
    try:
        fsync_dir(target.parent)
    except OSError as exc:
        if strict:
            raise
        logger.error(
            "%s was saved, but its folder could not be synced (%s); a power cut now could "
            "bring back the version before",
            label,
            exc,
        )


def sweep_staged(target: Path) -> None:
    """Remove new versions of ``target`` an interrupted write left aside.

    Only names :func:`write_file` and transactions use for ``target``, so it
    must run under the lock of the object ``target`` belongs to.
    """
    prefix = f".{target.name}."
    try:
        entries = list(os.scandir(target.parent))
    except OSError:
        return
    for entry in entries:
        if entry.name.startswith(prefix) and entry.name.endswith(NEW_SUFFIX):
            faults.quietly(remove, target.with_name(entry.name))


__all__ = [
    "NEW_SUFFIX",
    "OLD_SUFFIX",
    "ensure_dir",
    "fsync_dir",
    "kind_of",
    "link_old",
    "old_name",
    "old_staged_name",
    "publish",
    "read_bytes",
    "remove",
    "remove_tree",
    "require_file_or_missing",
    "staged_name",
    "sweep_staged",
    "sync_tree",
    "verify",
    "write_file",
    "write_new",
    "write_new_from",
]
