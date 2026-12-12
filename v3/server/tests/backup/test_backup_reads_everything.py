"""A backup that cannot read part of the hub home fails, and says where
(last-round finding H1.3).

``os.walk`` skips a folder it cannot list without a word, so a vault folder
the hub's user could not read used to leave its notes out of an archive
that looked complete, and the installer's fresh start then deleted the
data. Every way the home can be unreadable is tried here, for the plain and
the encrypted archive, and for the installer's own check
(:func:`palaia_hub.backup_check.unreadable`), which runs before an older
image's backup that would still skip such a folder.

The tests change modes, so they need a user that modes apply to: CI runs
them as a normal user. Root reads everything, so there they cannot fail.
"""

from __future__ import annotations

import os
import subprocess
from collections.abc import Callable, Iterator
from pathlib import Path

import pytest

from palaia_hub import backup_crypto
from palaia_hub.backup import ArchivePlan, BackupError, write_archive_file
from palaia_hub.backup_check import unreadable
from palaia_hub.backup_targets import BackupTargetError, LocalDirectoryTarget

PASSWORD = "first backup password"  # noqa: S105 - test fixture

pytestmark = pytest.mark.skipif(
    os.geteuid() == 0, reason="root reads every file whatever its mode; CI runs as a normal user"
)


def _home(tmp_path: Path) -> Path:
    home = tmp_path / "home"
    vault = home / "vaults" / "main"
    (vault / "projects").mkdir(parents=True)
    (home / "config.yaml").write_text("mode: locked\n", encoding="utf-8")
    (vault / "top.md").write_text("# top\n", encoding="utf-8")
    (vault / "projects" / "control.md").write_text("# the control note\n", encoding="utf-8")
    subprocess.run(["git", "init", "-q", str(vault)], check=True)
    return home


def _git_objects(home: Path) -> Path:
    objects = home / "vaults" / "main" / ".git" / "objects"
    folder = objects / "ab"
    folder.mkdir(exist_ok=True)
    (folder / "cdef").write_bytes(b"x")
    return folder


#: The ways part of the home can be unreadable for the hub's user: each
#: returns the path it changed and its old mode.
def _folder_closed(home: Path) -> tuple[Path, int]:
    return home / "vaults" / "main" / "projects", 0o000


def _folder_not_searchable(home: Path) -> tuple[Path, int]:
    return home / "vaults" / "main" / "projects", 0o444


def _folder_not_listable(home: Path) -> tuple[Path, int]:
    return home / "vaults" / "main" / "projects", 0o333


def _file_closed(home: Path) -> tuple[Path, int]:
    return home / "vaults" / "main" / "projects" / "control.md", 0o000


def _git_folder_closed(home: Path) -> tuple[Path, int]:
    return _git_objects(home), 0o000


def _git_metadata_closed(home: Path) -> tuple[Path, int]:
    return home / "vaults" / "main" / ".git" / "refs", 0o000


UNREADABLE: list[Callable[[Path], tuple[Path, int]]] = [
    _folder_closed,
    _folder_not_searchable,
    _folder_not_listable,
    _file_closed,
    _git_folder_closed,
    _git_metadata_closed,
]


@pytest.fixture
def closed(request: pytest.FixtureRequest, tmp_path: Path) -> Iterator[tuple[Path, Path]]:
    home = _home(tmp_path)
    path, mode = request.param(home)
    old = path.stat().st_mode & 0o777
    path.chmod(mode)
    try:
        yield home, path
    finally:
        path.chmod(old)


@pytest.mark.parametrize("closed", UNREADABLE, indirect=True, ids=lambda f: f.__name__)
@pytest.mark.parametrize("encrypted", [False, True], ids=["plain", "encrypted"])
def test_a_backup_fails_when_part_of_the_home_cannot_be_read(
    closed: tuple[Path, Path], encrypted: bool, tmp_path: Path
) -> None:
    home, path = closed
    if encrypted:
        backup_crypto.set_password(home, PASSWORD)
    target = tmp_path / "out" / ("backup.zip" if encrypted else "backup.tar.gz")
    target.parent.mkdir()

    with pytest.raises(BackupError, match=path.name):
        write_archive_file(home, target, mode=0o600, plan=ArchivePlan(home))

    assert list(target.parent.iterdir()) == []


@pytest.mark.parametrize("closed", UNREADABLE, indirect=True, ids=lambda f: f.__name__)
def test_the_installers_check_names_what_cannot_be_read(closed: tuple[Path, Path]) -> None:
    home, path = closed
    problems = list(unreadable(home))
    assert problems
    assert any(str(path) in problem for problem in problems), problems


def test_a_readable_home_backs_up_and_has_no_problems(tmp_path: Path) -> None:
    home = _home(tmp_path)
    _git_objects(home)
    assert list(unreadable(home)) == []
    target = tmp_path / "backup.tar.gz"
    write_archive_file(home, target, mode=0o600, plan=ArchivePlan(home))
    assert target.stat().st_size > 0


def test_a_scheduled_backup_that_cannot_read_everything_keeps_the_older_ones(
    tmp_path: Path,
) -> None:
    """A backup target deletes older archives once a new one is written
    (retention). An archive that left a folder out must never count as
    written: the older, complete archives stay."""
    home = _home(tmp_path)
    destination = tmp_path / "backups"
    destination.mkdir()
    older = [destination / f"palaia-backup-2026010{i}T000000Z.tar.gz" for i in range(3)]
    for path in older:
        path.write_bytes(b"an older, complete archive")
    target = LocalDirectoryTarget(name="nas", directory=destination, keep_last=1)
    closed = home / "vaults" / "main" / "projects"
    closed.chmod(0)
    try:
        with pytest.raises(BackupTargetError, match="could not read the folder .*projects"):
            target.run(home)
    finally:
        closed.chmod(0o700)
    assert sorted(destination.iterdir()) == older
