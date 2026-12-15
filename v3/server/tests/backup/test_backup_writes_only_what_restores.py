"""A backup is finished only if ``palaia restore`` would unpack it (extra
round J1.2).

The class: an archive the backup writes that the restore refuses. A SQLite
file with a second name (a hard link) was stored, under that name, as a
link that carries data: the plain check refused it, but an encrypted archive
cannot be checked without its password, so the installer released the data
for deletion and the right password then restored nothing.

The fix has two parts. The backup stores only folders and regular files,
every name of a file whole. And it reads every archive while writing it,
before encryption, with the very reader the restore and the installer use
(:func:`palaia_hub.backup_check.read_archive`); an archive that reader
refuses is never finished.

The steps of writing an archive, each failed in a test here: reading the
home (an unreadable file), writing the compressed stream (the download
cancelled), the reader's verdict at the end (refused, or the reader itself
failing), and writing the file (a full disk). After each, no file is left
under the archive's name and no thread of the backup lives on.
"""

from __future__ import annotations

import os
import sqlite3
import tarfile
import threading
import time
from collections.abc import Iterator
from pathlib import Path

import pytest

from palaia_hub import backup, backup_check, backup_crypto
from palaia_hub.backup import ArchivePlan, BackupError, iter_archive_bytes, write_archive_file
from palaia_hub.backup_check import check_plain_archive, check_sealed_archive
from palaia_hub.restore import restore_archive

PASSWORD = "the backup password"  # noqa: S105 - test fixture
KINDS = ["plain", "sealed"]
THREADS = ("palaia-backup-build", "palaia-backup-readback", "palaia-backup-seal")


def _home(tmp_path: Path, kind: str) -> Path:
    home = tmp_path / "hub"
    (home / "vaults" / "main").mkdir(parents=True)
    (home / "config.yaml").write_text("mode: locked\n", encoding="utf-8")
    (home / "vaults" / "main" / "control.md").write_text("# control\n", encoding="utf-8")
    with sqlite3.connect(home / "secrets.sqlite3") as db:
        db.execute("create table secrets (value text)")
        db.execute("insert into secrets values ('kept')")
    if kind == "sealed":
        backup_crypto.set_password(home, PASSWORD)
    return home


def _write(home: Path, tmp_path: Path, kind: str) -> Path:
    target = tmp_path / "out" / ("archive.zip" if kind == "sealed" else "archive.tar.gz")
    target.parent.mkdir(exist_ok=True)
    write_archive_file(home, target, mode=0o600, plan=ArchivePlan(home))
    if kind == "sealed":
        check_sealed_archive(target)
    else:
        check_plain_archive(target)
    return target


def _restore(archive: Path, into: Path) -> None:
    restore_archive(archive, into, password=lambda: PASSWORD)


def _ours() -> set[threading.Thread]:
    return {t for t in threading.enumerate() if t.name in THREADS}


def _none_left(before: set[threading.Thread]) -> None:
    deadline = time.monotonic() + 5.0
    while time.monotonic() < deadline and _ours() - before:
        time.sleep(0.05)
    assert not (_ours() - before), "a thread of the backup outlived it"


@pytest.mark.parametrize("kind", KINDS)
def test_two_names_for_one_database_restore(tmp_path: Path, kind: str) -> None:
    """The reported case: a hard link to a SQLite file. Both names come
    back, each with the snapshot's rows."""
    home = _home(tmp_path, kind)
    os.link(home / "secrets.sqlite3", home / "secrets-link.sqlite3")
    archive = _write(home, tmp_path, kind)
    _restore(archive, tmp_path / "restored")
    for name in ("secrets.sqlite3", "secrets-link.sqlite3"):
        with sqlite3.connect(tmp_path / "restored" / name) as db:
            assert db.execute("select value from secrets").fetchall() == [("kept",)]


@pytest.mark.parametrize("kind", KINDS)
def test_two_names_for_one_file_are_two_whole_files(tmp_path: Path, kind: str) -> None:
    home = _home(tmp_path, kind)
    os.link(home / "vaults" / "main" / "control.md", home / "vaults" / "copy.md")
    archive = _write(home, tmp_path, kind)
    if kind == "plain":
        with tarfile.open(archive) as tar:
            assert all(m.isdir() or m.isreg() for m in tar), "only folders and regular files"
    _restore(archive, tmp_path / "restored")
    assert (tmp_path / "restored" / "vaults" / "copy.md").read_text() == "# control\n"
    assert (tmp_path / "restored" / "vaults" / "main" / "control.md").read_text() == "# control\n"


@pytest.mark.parametrize("kind", KINDS)
def test_a_memory_linked_in_from_outside_is_left_out(tmp_path: Path, kind: str) -> None:
    """A guard: a link in the home, to a folder outside or inside it, is
    never stored. The walk does not hand it on today; were it stored, it
    would be a link to an absolute path, which restore refuses."""
    outside = tmp_path / "elsewhere"
    outside.mkdir()
    (outside / "note.md").write_text("outside\n", encoding="utf-8")
    home = _home(tmp_path, kind)
    (home / "vaults" / "linked").symlink_to(outside, target_is_directory=True)
    (home / "relative").symlink_to("vaults", target_is_directory=True)
    archive = _write(home, tmp_path, kind)
    _restore(archive, tmp_path / "restored")
    assert not (tmp_path / "restored" / "vaults" / "linked").exists()
    assert not (tmp_path / "restored" / "relative").exists()
    assert (tmp_path / "restored" / "vaults" / "main" / "control.md").exists()


def _also_a_link_with_data(monkeypatch: pytest.MonkeyPatch) -> None:
    """The archive gets one member restore refuses: the shape palaia wrote
    for a SQLite file's second name before this fix."""
    original = backup._add_tree

    def add_tree(tar: tarfile.TarFile, home: Path, *, plain: bool = False) -> None:
        original(tar, home, plain=plain)
        info = tarfile.TarInfo("secrets-link.sqlite3")
        info.type = tarfile.LNKTYPE
        info.linkname = "secrets.sqlite3"
        info.size = 4
        tar.addfile(info, backup._BytesReader(b"data"))

    monkeypatch.setattr(backup, "_add_tree", add_tree)


@pytest.mark.parametrize("kind", KINDS)
def test_an_archive_restore_would_refuse_is_never_finished(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, kind: str
) -> None:
    home = _home(tmp_path, kind)
    _also_a_link_with_data(monkeypatch)
    before = _ours()
    target = tmp_path / "out" / "archive"
    target.parent.mkdir()
    with pytest.raises(BackupError, match="would not restore"):
        write_archive_file(home, target, mode=0o600, plan=ArchivePlan(home))
    assert list(target.parent.iterdir()) == []
    _none_left(before)


@pytest.mark.parametrize("kind", KINDS)
def test_a_refused_download_ends_in_an_error(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, kind: str
) -> None:
    """The dashboard's download: the stream breaks off with the error, so
    the browser never saves it as a finished backup."""
    home = _home(tmp_path, kind)
    _also_a_link_with_data(monkeypatch)
    before = _ours()
    with pytest.raises(BackupError, match="would not restore"):
        for _chunk in iter_archive_bytes(home):
            pass
    _none_left(before)


@pytest.mark.parametrize("kind", KINDS)
def test_the_reader_failing_fails_the_backup(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, kind: str
) -> None:
    home = _home(tmp_path, kind)

    def broken(raw: object, extract: object = None) -> int:
        raise RuntimeError("the reader broke")

    monkeypatch.setattr(backup_check, "read_archive", broken)
    before = _ours()
    target = tmp_path / "out" / "archive"
    target.parent.mkdir()
    with pytest.raises(BackupError, match="the reader broke"):
        write_archive_file(home, target, mode=0o600, plan=ArchivePlan(home))
    assert list(target.parent.iterdir()) == []
    _none_left(before)


@pytest.mark.skipif(os.geteuid() == 0, reason="root reads every file")
@pytest.mark.parametrize("kind", KINDS)
def test_a_file_that_cannot_be_read_ends_the_reader_too(tmp_path: Path, kind: str) -> None:
    home = _home(tmp_path, kind)
    closed = home / "vaults" / "main" / "closed.md"
    closed.write_text("x\n", encoding="utf-8")
    closed.chmod(0)
    before = _ours()
    target = tmp_path / "out" / "archive"
    target.parent.mkdir()
    try:
        with pytest.raises(BackupError, match="closed.md"):
            write_archive_file(home, target, mode=0o600, plan=ArchivePlan(home))
    finally:
        closed.chmod(0o600)
    assert list(target.parent.iterdir()) == []
    _none_left(before)


@pytest.mark.parametrize("kind", KINDS)
def test_a_cancelled_download_ends_the_reader_too(tmp_path: Path, kind: str) -> None:
    home = _home(tmp_path, kind)
    # Incompressible and far bigger than the queues hold: the writer is
    # blocked when the consumer walks away.
    (home / "vaults" / "blob.bin").write_bytes(os.urandom(6 * 1024 * 1024))
    before = _ours()
    stream: Iterator[bytes] = iter_archive_bytes(home)
    assert next(stream)
    time.sleep(0.3)
    stream.close()  # type: ignore[attr-defined]
    _none_left(before)


@pytest.mark.parametrize("kind", KINDS)
def test_a_full_disk_leaves_no_file_and_no_reader(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, kind: str
) -> None:
    home = _home(tmp_path, kind)
    (home / "vaults" / "blob.bin").write_bytes(os.urandom(2 * 1024 * 1024))
    real_fdopen = os.fdopen

    class FullDisk:
        def __init__(self, handle: object) -> None:
            self._handle = handle
            self._written = 0

        def __enter__(self) -> FullDisk:
            return self

        def __exit__(self, *exc: object) -> None:
            self._handle.close()  # type: ignore[attr-defined]

        def write(self, data: bytes) -> int:
            self._written += len(data)
            if self._written > 512 * 1024:
                raise OSError(28, "No space left on device")
            return self._handle.write(data)  # type: ignore[attr-defined,no-any-return]

    monkeypatch.setattr(backup.os, "fdopen", lambda fd, mode: FullDisk(real_fdopen(fd, mode)))
    before = _ours()
    target = tmp_path / "out" / "archive"
    target.parent.mkdir()
    with pytest.raises(OSError, match="No space left"):
        write_archive_file(home, target, mode=0o600, plan=ArchivePlan(home))
    assert list(target.parent.iterdir()) == []
    _none_left(before)


@pytest.mark.parametrize("kind", KINDS)
def test_a_good_backup_leaves_no_reader_behind(tmp_path: Path, kind: str) -> None:
    home = _home(tmp_path, kind)
    before = _ours()
    archive = _write(home, tmp_path, kind)
    _none_left(before)
    _restore(archive, tmp_path / "restored")
    assert (tmp_path / "restored" / "config.yaml").read_text() == "mode: locked\n"


def test_the_installer_lets_only_a_reading_writer_encrypt(monkeypatch: pytest.MonkeyPatch) -> None:
    """The installer's fresh start runs an image's encrypted backup only if
    that image reads the inside before encrypting it: an image without the
    read-back would encrypt the archives of J1.2 as they were."""
    assert backup_check.writer_encrypts()
    monkeypatch.setattr(backup, "ARCHIVE_READ_BACK", False)
    assert not backup_check.writer_encrypts()
    monkeypatch.delattr(backup, "ARCHIVE_READ_BACK")
    assert not backup_check.writer_encrypts()
