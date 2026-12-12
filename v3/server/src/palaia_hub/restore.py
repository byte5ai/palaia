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
"""

from __future__ import annotations

import contextlib
import gzip
import shutil
import tarfile
from collections.abc import Callable, Iterator
from dataclasses import dataclass
from pathlib import Path
from typing import IO

from . import backup_crypto


class RestoreError(RuntimeError):
    """A restore that cannot be carried out. A plain sentence for the owner."""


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


def _clear(folder: Path) -> None:
    """Delete everything inside ``folder`` (not ``folder`` itself, which may
    be a mounted volume)."""
    for child in folder.iterdir():
        if child.is_dir() and not child.is_symlink():
            shutil.rmtree(child)
        else:
            child.unlink()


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

    members = 0
    with stream as source:
        into.mkdir(parents=True, exist_ok=True)
        if replace:
            _clear(into)
        try:
            with tarfile.open(fileobj=source, mode="r|gz") as tar:
                for member in tar:
                    # "data": no absolute paths, nothing outside `into`, no
                    # device files, no set-uid bits; files belong to whoever
                    # runs the restore.
                    tar.extract(member, into, filter="data")
                    members += 1
        except (tarfile.TarError, OSError, EOFError, gzip.BadGzipFile) as exc:
            raise RestoreError(
                f"The backup could not be unpacked completely ({exc}). The folder {into} "
                "now holds a partial restore: clear it before you start palaia on it."
            ) from exc
    return RestoreReport(into=into, members=members, encrypted=encrypted)


__all__ = ["RestoreError", "RestoreReport", "restore_archive"]
