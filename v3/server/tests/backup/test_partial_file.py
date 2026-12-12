"""Issue #862: an archive is never readable by another user, not even while
it is being written.

The archive holds every key the hub has. It streams into a ``.part`` file
first; before the fix that file was opened with ``open("wb")``, at the
umask's mode (usually ``0644``), and narrowed to ``0600`` only right before
the rename. Another user could open it meanwhile and keep reading it after
the ``chmod``. The tests set the umask that makes that visible and look at
the file while the archive is still being written, through both ways a hub
writes an archive into a folder: ``palaia backup`` and a backup target.
"""

from __future__ import annotations

import os
import stat
from collections.abc import Callable, Iterator
from pathlib import Path

import pytest

from palaia_hub import backup
from palaia_hub.backup import PARTIAL_SUFFIX, write_archive_file
from palaia_hub.backup_targets import BackupTargetError, LocalDirectoryTarget
from palaia_hub.cli import main


@pytest.fixture
def home(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> Path:
    home = tmp_path / "home"
    (home / "vaults" / "work").mkdir(parents=True)
    (home / "vaults" / "work" / "note.md").write_text("# Hi\n", encoding="utf-8")
    (home / "config.yaml").write_text("mode: locked\n", encoding="utf-8")
    monkeypatch.setenv("PALAIA_HOME", str(home))
    return home


@pytest.fixture
def open_umask() -> Iterator[None]:
    """The usual umask, under which a file is created readable by everyone."""
    before = os.umask(0o022)
    try:
        yield
    finally:
        os.umask(before)


def _watch_partial_files(
    monkeypatch: pytest.MonkeyPatch, folder: Path, *, fail: bool = False
) -> list[int]:
    """Record the mode of every partial file in ``folder`` at each step of
    the archive stream: before its first chunk, between chunks, after its
    last. With ``fail``, the stream breaks after its first chunk."""
    modes: list[int] = []
    real = backup._iter_plain_archive_bytes

    def look() -> None:
        modes.extend(stat.S_IMODE(p.stat().st_mode) for p in folder.glob(f"*{PARTIAL_SUFFIX}"))

    def watching(home: Path, *, leased: bool) -> Iterator[bytes]:
        look()
        for chunk in real(home, leased=leased):
            yield chunk
            look()
            if fail:
                raise OSError("No space left on device")

    monkeypatch.setattr(backup, "_iter_plain_archive_bytes", watching)
    return modes


def _palaia_backup(folder: Path) -> None:
    main(["backup", "--out", str(folder)])


def _backup_target(folder: Path) -> None:
    home = Path(os.environ["PALAIA_HOME"])
    LocalDirectoryTarget(name="nas", directory=folder, keep_last=None).run(home)


WAYS: dict[str, Callable[[Path], None]] = {
    "palaia backup": _palaia_backup,
    "backup target": _backup_target,
}


@pytest.mark.usefixtures("home", "open_umask")
@pytest.mark.parametrize("way", WAYS)
def test_the_archive_is_owner_only_while_it_is_written(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, way: str
) -> None:
    folder = tmp_path / "backups"
    folder.mkdir()
    modes = _watch_partial_files(monkeypatch, folder)

    WAYS[way](folder)

    assert modes, "the archive was never seen while it was being written"
    assert {oct(mode) for mode in modes} == {oct(0o600)}
    (written,) = folder.glob("palaia-backup-*.tar.gz")
    assert stat.S_IMODE(written.stat().st_mode) == 0o600
    assert list(folder.glob(f"*{PARTIAL_SUFFIX}")) == []


@pytest.mark.usefixtures("open_umask")
def test_a_partial_file_left_behind_is_never_written_into(home: Path, tmp_path: Path) -> None:
    """A run killed midway left its ``.part`` file, at the umask's mode, and
    another user opened it. The next run must not write a single byte of the
    new archive where that reader can see it."""
    target = tmp_path / "hub.tar.gz"
    left_behind = target.with_name(target.name + PARTIAL_SUFFIX)
    left_behind.write_bytes(b"")
    left_behind.chmod(0o644)

    with left_behind.open("rb") as reader:
        write_archive_file(home, target, mode=0o600)
        seen = reader.read()

    assert seen == b""
    assert target.stat().st_size > 0


@pytest.mark.usefixtures("home")
@pytest.mark.parametrize("way", WAYS)
def test_a_failed_run_leaves_no_partial_file(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, way: str
) -> None:
    folder = tmp_path / "backups"
    folder.mkdir()
    _watch_partial_files(monkeypatch, folder, fail=True)

    with pytest.raises((OSError, BackupTargetError)):
        WAYS[way](folder)

    assert list(folder.iterdir()) == []
