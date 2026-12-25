"""SPEC-705: ``palaia restore`` changes nothing in the target folder until
the whole archive is decrypted, checked and unpacked (security review
finding B10).

What each test guards against:

* a damaged or changed archive with ``--replace`` emptying the hub folder
  before the damage shows, leaving neither the old hub nor the backup;
* the same without ``--replace`` leaving a partial restore behind;
* a restore that cannot move its files in leaving the folder half old,
  half new;
* the restore's private folders staying behind after a good restore.
"""

from __future__ import annotations

import gzip
import io
import os
import tarfile
import zipfile
from pathlib import Path

import pytest

from palaia_hub import backup_crypto, restore
from palaia_hub.backup import ArchivePlan, write_archive_file
from palaia_hub.restore import RestoreError, restore_archive

PASSWORD = "first backup password"  # noqa: S105 - test fixture


def _source_home(tmp_path: Path) -> Path:
    home = tmp_path / "source"
    (home / "vaults" / "main").mkdir(parents=True)
    (home / "config.yaml").write_text("mode: locked\n", encoding="utf-8")
    for index in range(40):
        (home / "vaults" / "main" / f"note-{index}.md").write_text(
            f"# note {index}\n" + "text " * 2000, encoding="utf-8"
        )
    return home


def _archive(home: Path, folder: Path) -> Path:
    folder.mkdir(parents=True, exist_ok=True)
    plan = ArchivePlan(home)
    target = folder / ("backup.zip" if plan.encrypted else "backup.tar.gz")
    write_archive_file(home, target, mode=0o600, plan=plan)
    return target


def _live_hub(tmp_path: Path) -> Path:
    into = tmp_path / "data"
    (into / "vaults").mkdir(parents=True)
    (into / "config.yaml").write_text("mode: cloud\n", encoding="utf-8")
    (into / "vaults" / "current.md").write_text("the hub as it is now\n", encoding="utf-8")
    return into


def _tree(folder: Path) -> dict[str, bytes]:
    return {
        p.relative_to(folder).as_posix(): p.read_bytes()
        for p in sorted(folder.rglob("*"))
        if p.is_file()
    }


def _truncated_plain(archive: Path, tmp_path: Path) -> Path:
    data = archive.read_bytes()
    damaged = tmp_path / "damaged.tar.gz"
    damaged.write_bytes(data[: len(data) * 2 // 3])
    return damaged


def _corrupted_plain(archive: Path, tmp_path: Path) -> Path:
    """Intact gzip framing until its end, but the payload changed: the
    damage shows only in the final checksum."""
    raw = gzip.decompress(archive.read_bytes())
    data = bytearray(gzip.compress(raw))
    data[-8] ^= 0xFF  # the CRC-32 of the gzip trailer
    damaged = tmp_path / "corrupted.tar.gz"
    damaged.write_bytes(bytes(data))
    return damaged


def _damaged_sealed(archive: Path, tmp_path: Path) -> Path:
    """The encrypted archive with one byte of its last payload chunk
    changed: age refuses that chunk, after every earlier one was unpacked."""
    damaged = tmp_path / "damaged.zip"
    with zipfile.ZipFile(archive) as source, zipfile.ZipFile(damaged, "w") as out:
        for info in source.infolist():
            data = source.read(info)
            if info.filename == backup_crypto.PAYLOAD_MEMBER:
                changed = bytearray(data)
                changed[-20] ^= 0x01
                data = bytes(changed)
            out.writestr(info, data)
    return damaged


@pytest.mark.parametrize("damage", [_truncated_plain, _corrupted_plain])
def test_a_damaged_plain_archive_with_replace_leaves_the_hub_as_it_was(
    tmp_path: Path, damage: object
) -> None:
    archive = _archive(_source_home(tmp_path), tmp_path / "backups")
    damaged = damage(archive, tmp_path)  # type: ignore[operator]
    into = _live_hub(tmp_path)
    before = _tree(into)

    with pytest.raises(RestoreError, match="Nothing in"):
        restore_archive(damaged, into, password=lambda: "", replace=True)

    assert sorted(p.name for p in into.iterdir()) == ["config.yaml", "vaults"]
    assert _tree(into) == before


def test_a_damaged_encrypted_archive_with_replace_leaves_the_hub_as_it_was(
    tmp_path: Path,
) -> None:
    home = _source_home(tmp_path)
    backup_crypto.set_password(home, PASSWORD)
    archive = _archive(home, tmp_path / "backups")
    damaged = _damaged_sealed(archive, tmp_path)
    into = _live_hub(tmp_path)
    before = _tree(into)

    with pytest.raises(RestoreError, match="Nothing in"):
        restore_archive(damaged, into, password=lambda: PASSWORD, replace=True)

    assert sorted(p.name for p in into.iterdir()) == ["config.yaml", "vaults"]
    assert _tree(into) == before


def test_a_damaged_archive_into_a_new_folder_leaves_no_folder(tmp_path: Path) -> None:
    archive = _archive(_source_home(tmp_path), tmp_path / "backups")
    damaged = _truncated_plain(archive, tmp_path)
    into = tmp_path / "new"

    with pytest.raises(RestoreError):
        restore_archive(damaged, into, password=lambda: "")

    assert not into.exists()


@pytest.mark.skipif(os.geteuid() == 0, reason="root reads every file")
@pytest.mark.parametrize("locked", ["file", "folder"])
def test_an_archive_that_may_not_be_read_is_named(tmp_path: Path, locked: str) -> None:
    archive = _archive(_source_home(tmp_path), tmp_path / "backups")
    closed = archive if locked == "file" else archive.parent
    mode = closed.stat().st_mode
    closed.chmod(0)
    try:
        with pytest.raises(RestoreError, match="may not read"):
            restore_archive(archive, tmp_path / "new", password=lambda: "")
    finally:
        closed.chmod(mode)
    assert not (tmp_path / "new").exists()


def test_a_good_archive_with_replace_replaces_everything_and_leaves_nothing_behind(
    tmp_path: Path,
) -> None:
    home = _source_home(tmp_path)
    backup_crypto.set_password(home, PASSWORD)
    archive = _archive(home, tmp_path / "backups")
    into = _live_hub(tmp_path)

    report = restore_archive(archive, into, password=lambda: PASSWORD, replace=True)

    assert report.encrypted
    restored = _tree(into)
    assert restored["config.yaml"] == b"mode: locked\n"
    assert "vaults/current.md" not in restored
    assert len([k for k in restored if k.startswith("vaults/main/")]) == 40
    assert not [p for p in into.iterdir() if p.name.startswith(".palaia-restore-")]


def test_a_move_that_fails_halfway_is_undone(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    archive = _archive(_source_home(tmp_path), tmp_path / "backups")
    into = _live_hub(tmp_path)
    before = _tree(into)
    real_rename = Path.rename

    def rename(self: Path, target: Path) -> Path:
        # Moving the restored "vaults" folder in fails (a full disk, a file
        # held open); everything moved before it must go back.
        moving_in = self.parent.name.startswith(".palaia-restore-") and not (
            self.parent.name.startswith(".palaia-restore-old-")
        )
        if moving_in and self.name == "vaults":
            raise OSError("No space left on device")
        return real_rename(self, target)

    monkeypatch.setattr(Path, "rename", rename)
    with pytest.raises(RestoreError, match="Nothing was changed"):
        restore_archive(archive, into, password=lambda: "", replace=True)
    monkeypatch.setattr(Path, "rename", real_rename)

    assert _tree(into) == before
    assert sorted(p.name for p in into.iterdir()) == ["config.yaml", "vaults"]


def test_the_staging_folder_is_private(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    archive = _archive(_source_home(tmp_path), tmp_path / "backups")
    into = tmp_path / "data"
    modes: list[int] = []
    real_unpack = restore._unpack

    def unpack(source: io.BufferedIOBase, staging: Path, *, encrypted: bool) -> int:
        modes.append(staging.stat().st_mode & 0o777)
        return real_unpack(source, staging, encrypted=encrypted)

    monkeypatch.setattr(restore, "_unpack", unpack)
    restore_archive(archive, into, password=lambda: "")
    assert modes == [0o700]
    with tarfile.open(archive, "r:gz") as tar:
        assert len(tar.getnames()) > 40
