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
"""

from __future__ import annotations

import contextlib
import gzip
import shutil
import tarfile
import tempfile
from collections.abc import Callable, Iterator
from dataclasses import dataclass
from pathlib import Path
from typing import IO

from . import backup_check, backup_crypto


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
_STAGING_PREFIX = ".palaia-restore-"
_OLD_PREFIX = ".palaia-restore-old-"


def _remove(path: Path) -> None:
    if path.is_dir() and not path.is_symlink():
        shutil.rmtree(path)
    else:
        path.unlink()


def _unpack(source: IO[bytes], staging: Path, *, encrypted: bool) -> int:
    """Unpack the ``tar.gz`` stream ``source`` into ``staging``; how many
    members it held.

    Damage anywhere in the archive fails here, before the target is touched.
    Every byte tarfile reads passes through
    :class:`~palaia_hub.backup_check.TarCheck`, the check the installer runs
    on a backup before it deletes palaia's data: tarfile on its own ends an
    archive without an error at the first damaged, cut-off or empty header
    after the first member, and would restore only the members before it.
    The stream is then read to its very end, past the tar's end marker,
    through the same check: gzip checks its CRC and length there, and age
    (``encrypted``) authenticates its last chunk.
    """
    members = 0
    check = backup_check.TarCheck()
    with gzip.GzipFile(fileobj=source, mode="rb") as unzipped:
        checked = backup_check.CheckedReader(unzipped, check)
        with tarfile.open(fileobj=checked, mode="r|") as tar:  # type: ignore[call-overload]
            for member in tar:
                # "data": no absolute paths, nothing outside `staging`, no
                # device files, no set-uid bits; files belong to whoever
                # runs the restore.
                tar.extract(member, staging, filter="data")
                members += 1
        while checked.read(1 << 16):
            pass
    if encrypted:
        while source.read(1 << 16):
            pass
    held = check.finish()
    if held != members:
        raise backup_check.ArchiveDamaged(
            f"the archive holds {held} members, but only {members} could be read"
        )
    return members


def _swap_in(into: Path, staging: Path) -> None:
    """Move ``into``'s old contents aside and ``staging``'s in, then delete
    the old ones. A move that fails is undone, so ``into`` holds either
    everything it held before or everything the archive held."""
    old = Path(tempfile.mkdtemp(prefix=_OLD_PREFIX, dir=into))
    moved_out: list[str] = []
    moved_in: list[str] = []
    try:
        for child in sorted(into.iterdir()):
            if child in (staging, old):
                continue
            child.rename(old / child.name)
            moved_out.append(child.name)
        for child in sorted(staging.iterdir()):
            child.rename(into / child.name)
            moved_in.append(child.name)
    except OSError as exc:
        try:
            for name in reversed(moved_in):
                (into / name).rename(staging / name)
            for name in reversed(moved_out):
                (old / name).rename(into / name)
        except OSError as undo:
            raise _StrandedError(
                f"The restored files could not be moved into {into} ({exc}), and moving "
                f"the old ones back failed too ({undo}). The old files are in {old}, the "
                f"restored ones in {staging}: move them back by hand before you start palaia."
            ) from exc
        old.rmdir()
        raise RestoreError(
            f"The restored files could not be moved into {into} ({exc}). Nothing was changed there."
        ) from exc
    try:
        shutil.rmtree(old)
    except OSError as exc:
        raise RestoreError(
            f"The backup was restored into {into}, but the old files set aside in {old} "
            f"could not be deleted ({exc}). Delete that folder before you start palaia."
        ) from exc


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
    if not archive.is_file():
        raise RestoreError(f"There is no file {archive}.")
    encrypted = backup_crypto.is_sealed_archive(archive)
    if not encrypted and not _is_plain_archive(archive):
        raise RestoreError(
            f"{archive.name} is not a palaia backup (neither an encrypted .zip nor a .tar.gz)."
        )
    if into.exists() and not into.is_dir():
        raise RestoreError(f"{into} is not a folder.")
    if into.is_dir() and any(into.iterdir()) and not replace:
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
        created = not into.exists()
        into.mkdir(parents=True, exist_ok=True)
        # 0700, and a new name on every run: nobody else reads the restored
        # keys while they are unpacked, and nothing from an earlier run is
        # written into again.
        staging = Path(tempfile.mkdtemp(prefix=_STAGING_PREFIX, dir=into))
        try:
            try:
                members = _unpack(source, staging, encrypted=encrypted)
            except _UNPACK_ERRORS as exc:
                raise RestoreError(
                    f"The backup could not be unpacked completely ({exc}). Nothing in {into} "
                    "was changed."
                ) from exc
            _swap_in(into, staging)
            staging.rmdir()
        except _StrandedError:
            raise
        except BaseException:
            with contextlib.suppress(OSError):
                if staging.exists():
                    shutil.rmtree(staging)
                if created:
                    into.rmdir()
            raise
    return RestoreReport(into=into, members=members, encrypted=encrypted)


__all__ = ["RestoreError", "RestoreReport", "restore_archive"]
