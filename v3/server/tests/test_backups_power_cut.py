"""Issue #840: a new backup is on disk before older ones are deleted, and the
compose file ``palaia update --channel`` rewrites is never left cut off.

A power cut is modelled at its worst, as POSIX allows it and as ext4 with
delayed allocation showed it for ``secrets.key`` (#829):

* a file comes back with the content it had when it was last ``fsync``ed; a
  file changed after that (or never synced) comes back empty;
* a rename (``os.replace``) is undone unless its directory was ``fsync``ed
  afterwards; a file it replaced comes back;
* a deletion has reached the disk at once.

Before the fix, neither the archive nor its folder was ever synced, and
retention deleted the older archives right after the rename: a cut right
after a scheduled backup could leave no usable archive at all.
"""

from __future__ import annotations

import dataclasses
import errno
import io
import os
import stat
import tarfile
from collections.abc import Iterator
from pathlib import Path

import pytest

from palaia_hub.backup import iter_archive_bytes
from palaia_hub.backup_targets import ARCHIVE_GLOB, LocalDirectoryTarget
from palaia_hub.cli import main
from palaia_hub.vault.atomic import replace_file_bytes


@dataclasses.dataclass(frozen=True)
class _Rename:
    src: Path
    dst: Path
    #: What ``dst`` held before, as a cut would have left it; None if new.
    replaced: bytes | None


class Disk:
    """Watches what reaches stable storage, and says what a power cut leaves."""

    def __init__(self, monkeypatch: pytest.MonkeyPatch) -> None:
        #: inode -> (size, mtime) at its last fsync: the content on disk.
        self._synced: dict[int, tuple[int, int]] = {}
        self._unsynced_renames: list[_Rename] = []
        #: What a cut right after each deletion in a watched folder leaves.
        self.after_each_deletion: list[dict[str, bytes]] = []
        self._watched: Path | None = None
        real_fsync, real_replace, real_unlink = os.fsync, os.replace, os.unlink

        def fsync(fd: int) -> None:
            real_fsync(fd)
            info = os.fstat(fd)
            if stat.S_ISDIR(info.st_mode):
                self._unsynced_renames = [
                    rename
                    for rename in self._unsynced_renames
                    if not _is_dir(rename.dst.parent, info)
                ]
            else:
                self._synced[info.st_ino] = (info.st_size, info.st_mtime_ns)

        def replace(src: str | Path, dst: str | Path, **kwargs: object) -> None:
            dst_path = Path(dst)
            replaced = self._as_cut_leaves(dst_path) if dst_path.exists() else None
            real_replace(src, dst, **kwargs)  # type: ignore[arg-type]
            self._unsynced_renames.append(_Rename(Path(src), dst_path, replaced))

        def unlink(path: str | Path, **kwargs: object) -> None:
            real_unlink(path, **kwargs)  # type: ignore[arg-type]
            # The deletion of an archive (retention), not of the partial file
            # a finished one was published from (#984).
            if (
                self._watched is not None
                and Path(path).parent == self._watched
                and Path(path).match(ARCHIVE_GLOB)
            ):
                self.after_each_deletion.append(self.after_cut(self._watched))

        monkeypatch.setattr(os, "fsync", fsync)
        monkeypatch.setattr(os, "replace", replace)
        monkeypatch.setattr(os, "unlink", unlink)

    def settle(self, folder: Path) -> None:
        """Everything in ``folder`` is on disk already (written long ago)."""
        for path in folder.iterdir():
            info = path.stat()
            self._synced[info.st_ino] = (info.st_size, info.st_mtime_ns)

    def watch(self, folder: Path) -> None:
        """Take a cut right after every deletion in ``folder``."""
        self._watched = folder

    def after_cut(self, folder: Path) -> dict[str, bytes]:
        """The files in ``folder`` as a power cut now would leave them."""
        view: dict[str, Path | bytes] = {
            path.name: path for path in folder.iterdir() if path.is_file()
        }
        for rename in reversed(self._unsynced_renames):
            if rename.dst.parent != folder or rename.dst.name not in view:
                continue
            moved = view.pop(rename.dst.name)
            view[rename.src.name] = moved
            if rename.replaced is not None:
                view[rename.dst.name] = rename.replaced
        return {
            name: entry if isinstance(entry, bytes) else self._as_cut_leaves(entry)
            for name, entry in view.items()
        }

    def _as_cut_leaves(self, path: Path) -> bytes:
        info = path.stat()
        if self._synced.get(info.st_ino) == (info.st_size, info.st_mtime_ns):
            return path.read_bytes()
        return b""


def _is_dir(path: Path, info: os.stat_result) -> bool:
    here = path.stat()
    return (here.st_dev, here.st_ino) == (info.st_dev, info.st_ino)


@pytest.fixture
def disk(monkeypatch: pytest.MonkeyPatch) -> Iterator[Disk]:
    yield Disk(monkeypatch)


@pytest.fixture
def home(tmp_path: Path) -> Path:
    home = tmp_path / "home"
    (home / "vaults" / "work").mkdir(parents=True)
    (home / "vaults" / "work" / "note.md").write_text("# Hi\n", encoding="utf-8")
    (home / "config.yaml").write_text("mode: locked\n", encoding="utf-8")
    return home


def _restorable(data: bytes) -> bool:
    try:
        with tarfile.open(fileobj=io.BytesIO(data), mode="r:gz") as tar:
            return "config.yaml" in tar.getnames()
    except (tarfile.TarError, EOFError, OSError):
        return False


def _restorable_archives(files: dict[str, bytes]) -> list[str]:
    return sorted(
        name for name, data in files.items() if Path(name).match(ARCHIVE_GLOB) and _restorable(data)
    )


# --- backups: the new archive is on disk before an old one goes --------------


def test_a_power_cut_while_retention_deletes_leaves_a_usable_archive(
    home: Path, tmp_path: Path, disk: Disk
) -> None:
    destination = tmp_path / "backups"
    destination.mkdir()
    yesterday = destination / "palaia-backup-20260101T000000Z.tar.gz"
    yesterday.write_bytes(b"".join(iter_archive_bytes(home)))
    disk.settle(destination)
    disk.watch(destination)

    run = LocalDirectoryTarget(name="nas", directory=destination, keep_last=1).run(home)

    assert run.pruned == (yesterday.name,)
    assert disk.after_each_deletion, "retention deleted nothing"
    for after_cut in disk.after_each_deletion:
        assert _restorable_archives(after_cut) == [run.artifact]


def test_a_backup_into_a_folder_is_on_disk_when_the_run_ends(
    home: Path, tmp_path: Path, disk: Disk
) -> None:
    destination = tmp_path / "backups"

    run = LocalDirectoryTarget(name="nas", directory=destination, keep_last=None).run(home)

    assert _restorable_archives(disk.after_cut(destination)) == [run.artifact]


def test_palaia_backup_is_on_disk_when_it_says_it_wrote_the_file(
    home: Path, tmp_path: Path, disk: Disk, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setenv("PALAIA_HOME", str(home))
    out = tmp_path / "out" / "palaia-backup-20260102T000000Z.tar.gz"

    main(["backup", "--out", str(out)])

    assert _restorable_archives(disk.after_cut(out.parent)) == [out.name]
    assert stat.S_IMODE(out.stat().st_mode) == 0o600


# --- palaia update --channel: the compose file is never cut off -------------

STABLE = b"services:\n  palaia:\n    image: ghcr.io/byte5ai/palaia:stable\n"
BETA = b"services:\n  palaia:\n    image: ghcr.io/byte5ai/palaia:beta\n"


def test_a_power_cut_after_palaia_update_leaves_a_whole_compose_file(
    tmp_path: Path, disk: Disk
) -> None:
    compose = tmp_path / "docker-compose.yml"
    compose.write_bytes(STABLE)
    disk.settle(tmp_path)

    main(["update", "--channel", "beta", "--file", str(compose)])

    assert compose.read_bytes() == BETA
    assert disk.after_cut(tmp_path)[compose.name] == BETA


def test_the_compose_file_keeps_its_mode_and_stays_behind_its_link(tmp_path: Path) -> None:
    real = tmp_path / "deploy" / "docker-compose.yml"
    real.parent.mkdir()
    real.write_bytes(STABLE)
    real.chmod(0o640)
    link = tmp_path / "docker-compose.yml"
    link.symlink_to(real)

    replace_file_bytes(link, BETA)

    assert link.is_symlink()
    assert real.read_bytes() == BETA
    assert stat.S_IMODE(real.stat().st_mode) == 0o640
    assert not [path for path in real.parent.iterdir() if path != real]


@pytest.mark.parametrize("refusal", [errno.EBUSY, errno.EXDEV, errno.EPERM])
def test_a_file_that_cannot_be_replaced_is_written_in_place_and_synced(
    tmp_path: Path, disk: Disk, monkeypatch: pytest.MonkeyPatch, refusal: int
) -> None:
    """A compose file mounted into a container on its own refuses a rename
    (EBUSY); writing into it still works, and is synced."""
    compose = tmp_path / "docker-compose.yml"
    compose.write_bytes(STABLE)
    inode = compose.stat().st_ino
    disk.settle(tmp_path)

    def refuse(src: str | Path, dst: str | Path, **kwargs: object) -> None:
        raise OSError(refusal, os.strerror(refusal))

    monkeypatch.setattr(os, "replace", refuse)

    replace_file_bytes(compose, BETA)

    assert compose.stat().st_ino == inode
    assert compose.read_bytes() == BETA
    assert disk.after_cut(tmp_path) == {compose.name: BETA}


@pytest.mark.skipif(os.geteuid() == 0, reason="root may create files in any folder")
def test_a_file_in_a_folder_closed_for_new_files_is_written_in_place(
    tmp_path: Path, disk: Disk
) -> None:
    folder = tmp_path / "deploy"
    folder.mkdir()
    compose = folder / "docker-compose.yml"
    compose.write_bytes(STABLE)
    disk.settle(folder)
    folder.chmod(0o500)
    try:
        replace_file_bytes(compose, BETA)
        after_cut = disk.after_cut(folder)
    finally:
        folder.chmod(0o700)

    assert compose.read_bytes() == BETA
    assert after_cut == {compose.name: BETA}


def test_a_full_disk_leaves_the_compose_file_as_it_was(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    compose = tmp_path / "docker-compose.yml"
    compose.write_bytes(STABLE)

    def full(fd: int) -> None:
        raise OSError(errno.ENOSPC, os.strerror(errno.ENOSPC))

    monkeypatch.setattr(os, "fsync", full)

    with pytest.raises(OSError) as excinfo:
        replace_file_bytes(compose, BETA)

    assert excinfo.value.errno == errno.ENOSPC
    assert compose.read_bytes() == STABLE
    assert [path.name for path in tmp_path.iterdir()] == [compose.name]
