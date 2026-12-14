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
import os
import stat
from pathlib import Path

from . import faults
from .errors import StateDamaged, StateUnreadable

#: Suffix of a new version written aside. Shared with
#: :data:`palaia_hub.vault.atomic.TEMP_SUFFIX`, so the vault's sweeper and
#: the watcher's ignore rules treat it the same way.
NEW_SUFFIX = ".palaia-tmp"
#: Suffix of the link that keeps the last published version until commit.
OLD_SUFFIX = ".palaia-old"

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


def verify(path: Path, data: bytes, what: str) -> None:
    """Read ``path`` back and compare it with what was written."""
    faults.point("verify", path)
    back = read_bytes(path, what)
    if back != data:
        raise OSError(errno.EIO, f"the new version of {what} did not read back as written")


def link_old(target: Path, old: Path) -> None:
    """Keep the published version of ``target`` under ``old`` until commit."""
    faults.point("keep-old", old)
    try:
        os.link(target, old, follow_symlinks=False)
    except OSError as exc:
        if exc.errno not in (errno.EPERM, errno.EOPNOTSUPP, errno.EXDEV, errno.EMLINK):
            raise
        # A file system without hard links: a synced copy does the same.
        data = read_bytes(target, str(target))
        if data is None:
            raise
        mode = stat.S_IMODE(os.lstat(target).st_mode)
        write_new(old, data, mode=mode)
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


def fsync_dir(path: Path) -> None:
    """Make the entries of the folder ``path`` durable.

    Platforms that cannot open a folder (Windows) keep the rename atomic,
    only its durability across a power cut is weaker there.
    """
    faults.point("fsync-dir", path)
    try:
        fd = os.open(path, os.O_RDONLY | _CLOEXEC)
    except OSError:  # pragma: no cover - platform dependent
        return
    try:
        os.fsync(fd)
    except OSError as exc:  # pragma: no cover - platform dependent
        if exc.errno not in (errno.EINVAL, errno.ENOTSUP):
            raise
    finally:
        os.close(fd)
    faults.note("dir-synced", path)


def write_file(target: Path, data: bytes, *, mode: int = 0o600, what: str | None = None) -> None:
    """Replace one stand-alone file atomically and durably.

    For a file that changes on its own, with no other file that has to
    change with it. Written aside, synced, read back, renamed into place,
    and the folder synced. A link or special file at ``target`` is refused.
    The rename is the commit point: an error before it leaves the old
    version, an error in the final folder sync leaves the new one in place
    (its durability across a power cut is then unknown, so it is raised).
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
    fsync_dir(target.parent)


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
    "publish",
    "read_bytes",
    "remove",
    "require_file_or_missing",
    "staged_name",
    "sweep_staged",
    "verify",
    "write_file",
    "write_new",
]
