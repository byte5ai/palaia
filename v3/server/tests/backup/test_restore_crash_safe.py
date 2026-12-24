"""``palaia restore`` under the SPEC-707 harness (#981).

Every step of a restore with ``--replace`` — unpacking aside, syncing it,
writing its journal (the commit), each move of an old or a restored entry,
removing what was set aside — fails once with an error, or the process ends
there. Then palaia starts again (:func:`finish_interrupted`, which ``palaia
serve`` and ``palaia restore`` run first), and the folder must hold exactly
what it held before or exactly what the backup held: never a mix, never a
private folder or journal left behind.

The power-cut mode is not run here: the harness models files, not the
moves of whole folders a restore makes. What protects those is the order
this test checks with a process end: everything unpacked is synced, and
the journal is on disk (synced with its folder) before the first move.
"""

from __future__ import annotations

import errno
import fcntl
import json
import os
import subprocess
import sys
import tarfile
import threading
from pathlib import Path
from typing import Any

import pytest

from palaia_hub import backup_crypto, restore
from palaia_hub.backup import ArchivePlan, BackupError, write_archive_file
from palaia_hub.restore import JOURNAL_NAME, RestoreError, finish_interrupted, restore_archive
from palaia_hub.state.harness import Scenario, run_matrix


def _tree(root: Path) -> dict[str, bytes]:
    return {
        p.relative_to(root).as_posix(): p.read_bytes()
        for p in sorted(root.rglob("*"))
        if p.is_file()
    }


def _home(root: Path, version: str) -> None:
    (root / "vaults" / "work").mkdir(parents=True)
    (root / "vaults" / "work" / "note.md").write_text(f"# {version}\n", encoding="utf-8")
    (root / "config.yaml").write_text(f"version: {version}\n", encoding="utf-8")
    (root / f"only-{version}.txt").write_text(version, encoding="utf-8")


def test_a_restore_is_all_or_nothing_at_every_step(tmp_path: Path) -> None:
    source = tmp_path / "source"
    _home(source, "backup")
    out = tmp_path / "out"
    out.mkdir()
    archive, _ = write_archive_file(source, out / "palaia-backup.tar.gz", mode=0o600)

    def setup(into: Path) -> None:
        _home(into, "old")

    def operation(into: Path) -> None:
        try:
            restore_archive(archive, into, password=lambda: "", replace=True)
        except RestoreError as exc:
            # The restore reported it: for the harness, an error.
            raise OSError(errno.ENOSPC, str(exc)) from exc

    def observe(into: Path) -> dict[str, bytes]:
        finish_interrupted(into)
        return _tree(into)

    matrix = run_matrix(
        tmp_path / "runs",
        Scenario(setup=setup, operation=operation, observe=observe),
        modes=("error", "crash"),
    )
    assert matrix.before["only-old.txt"] == b"old"
    assert matrix.after["config.yaml"] == b"version: backup\n"
    assert "only-old.txt" not in matrix.after
    names = {step.name for step in matrix.steps}
    assert {"write", "commit", "move", "remove"} <= names


def _rescue_copy(into: Path) -> Path:
    """What rc16 left after a failed restore it could not undo: the original
    files, set aside, with no journal naming them."""
    rescue = into / ".palaia-restore-old-abc123"
    (rescue / "vaults" / "work").mkdir(parents=True)
    (rescue / "vaults" / "work" / "note.md").write_text("# the only copy\n", encoding="utf-8")
    unpacked = into / ".palaia-restore-def456"
    unpacked.mkdir()
    (unpacked / "config.yaml").write_text("version: half\n", encoding="utf-8")
    return rescue


def test_the_start_keeps_folders_no_restore_journal_names(tmp_path: Path) -> None:
    """#1046: rc16's rescue copy of the original files survives the start."""
    into = tmp_path / "home"
    _home(into, "old")
    rescue = _rescue_copy(into)

    finish_interrupted(into)

    assert (rescue / "vaults" / "work" / "note.md").read_text() == "# the only copy\n"
    assert (into / ".palaia-restore-def456" / "config.yaml").exists()


def test_a_replace_restore_moves_and_deletes_only_its_own_folders(tmp_path: Path) -> None:
    source = tmp_path / "source"
    _home(source, "backup")
    archive, _ = write_archive_file(source, tmp_path / "palaia-backup.tar.gz", mode=0o600)
    into = tmp_path / "home"
    _home(into, "old")
    rescue = _rescue_copy(into)

    restore_archive(archive, into, password=lambda: "", replace=True)

    assert (into / "config.yaml").read_text() == "version: backup\n"
    assert (rescue / "vaults" / "work" / "note.md").read_text() == "# the only copy\n"
    assert sorted(c.name for c in into.iterdir() if c.name.startswith(".palaia-restore")) == [
        ".palaia-restore-def456",
        ".palaia-restore-old-abc123",
    ]


def test_a_rescue_folder_in_the_backup_and_in_the_target_are_both_kept(tmp_path: Path) -> None:
    """#1091: the backup holds a folder an earlier restore left, and the
    target keeps one of the same name: --replace keeps both."""
    source = tmp_path / "source"
    _home(source, "backup")
    in_backup = source / ".palaia-restore-old-abc123"
    in_backup.mkdir()
    (in_backup / "note.md").write_text("# from the backup\n", encoding="utf-8")
    archive, _ = write_archive_file(source, tmp_path / "palaia-backup.tar.gz", mode=0o600)
    into = tmp_path / "home"
    _home(into, "old")
    rescue = _rescue_copy(into)

    restore_archive(archive, into, password=lambda: "", replace=True)

    assert (into / "config.yaml").read_text() == "version: backup\n"
    assert (rescue / "vaults" / "work" / "note.md").read_text() == "# the only copy\n"
    renamed = [c for c in into.iterdir() if c.name.startswith(f"{rescue.name}-")]
    assert len(renamed) == 1
    assert (renamed[0] / "note.md").read_text() == "# from the backup\n"
    assert not (into / JOURNAL_NAME).exists()


class _Paused:
    """A restore held right after it unpacked, before its swap."""

    def __init__(self, monkeypatch: pytest.MonkeyPatch) -> None:
        self.unpacked = threading.Event()
        self.go_on = threading.Event()
        real = restore._unpack

        def held(*args: Any, **kwargs: Any) -> int:
            members = real(*args, **kwargs)
            self.unpacked.set()
            assert self.go_on.wait(30)
            return members

        monkeypatch.setattr(restore, "_unpack", held)


def _start_restore(archive: Path, into: Path) -> tuple[threading.Thread, list[object]]:
    outcome: list[object] = []

    def run() -> None:
        try:
            outcome.append(restore_archive(archive, into, password=lambda: "", replace=True))
        except BaseException as exc:  # noqa: BLE001 - handed to the test
            outcome.append(exc)

    thread = threading.Thread(target=run)
    thread.start()
    return thread, outcome


def _staging(into: Path) -> list[Path]:
    return [
        c
        for c in into.iterdir()
        if c.name.startswith(".palaia-restore-")
        and not c.name.startswith(".palaia-restore-old-")
        and c.is_dir()
    ]


def test_a_start_while_a_restore_unpacks_stops_and_leaves_it_alone(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """#1091: `palaia serve` (another process) started while a restore
    unpacks must not take its journal for a cut-off run and remove the
    folder it unpacks into; it stops, and the restore completes."""
    source = tmp_path / "source"
    _home(source, "backup")
    archive, _ = write_archive_file(source, tmp_path / "palaia-backup.tar.gz", mode=0o600)
    into = tmp_path / "home"
    _home(into, "old")
    paused = _Paused(monkeypatch)
    thread, outcome = _start_restore(archive, into)
    try:
        assert paused.unpacked.wait(30)
        staging = _staging(into)
        assert len(staging) == 1
        start = subprocess.run(
            [
                sys.executable,
                "-c",
                "import sys; from pathlib import Path; "
                "from palaia_hub.restore import RestoreError, finish_interrupted\n"
                "try:\n    finish_interrupted(Path(sys.argv[1]))\n"
                "except RestoreError as exc:\n    print(exc); sys.exit(3)\n",
                str(into),
            ],
            capture_output=True,
            text=True,
            timeout=60,
            check=False,
        )
        assert start.returncode == 3, start.stdout + start.stderr
        assert "is running right now" in start.stdout
        assert staging[0].is_dir() and (staging[0] / "config.yaml").is_file()
    finally:
        paused.go_on.set()
        thread.join(30)
    assert not isinstance(outcome[0], BaseException), outcome
    assert (into / "config.yaml").read_text() == "version: backup\n"
    assert not (into / "only-old.txt").exists()
    assert not (into / restore.LOCK_NAME).exists()


def test_a_second_restore_while_one_unpacks_stops_and_changes_nothing(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    source = tmp_path / "source"
    _home(source, "backup")
    archive, _ = write_archive_file(source, tmp_path / "palaia-backup.tar.gz", mode=0o600)
    into = tmp_path / "home"
    _home(into, "old")
    paused = _Paused(monkeypatch)
    thread, outcome = _start_restore(archive, into)
    try:
        assert paused.unpacked.wait(30)
        staging = _staging(into)
        with pytest.raises(RestoreError, match="is running right now"):
            restore_archive(archive, into, password=lambda: "", replace=True)
        assert _staging(into) == staging
        assert (into / JOURNAL_NAME).exists()
    finally:
        paused.go_on.set()
        thread.join(30)
    assert not isinstance(outcome[0], BaseException), outcome
    assert (into / "config.yaml").read_text() == "version: backup\n"


@pytest.mark.parametrize("left", ["root-owned file", "folder"])
def test_a_lock_file_an_ended_restore_left_never_blocks_the_start(
    tmp_path: Path, left: str
) -> None:
    """A restore run as root and cut off right after it took its lock left
    `.palaia-restore.lock` behind, mode 0600 and owned by root: the hub's
    own account cannot open it. Nothing holds a lock any more and the home
    is unchanged, so the start (and a later restore) must go ahead. Here
    the file cannot be opened by this process either: mode 000 (for a
    process that is not root), or a folder at that path (for any process).
    """
    source = tmp_path / "source"
    _home(source, "backup")
    archive, _ = write_archive_file(source, tmp_path / "palaia-backup.tar.gz", mode=0o600)
    into = tmp_path / "home"
    _home(into, "old")
    lock = into / restore.LOCK_NAME
    if left == "folder":
        lock.mkdir()
    else:
        lock.write_bytes(b"")
        lock.chmod(0)
    try:
        assert finish_interrupted(into) is False
        assert (into / "config.yaml").read_text() == "version: old\n"

        restore_archive(archive, into, password=lambda: "", replace=True)
        assert (into / "config.yaml").read_text() == "version: backup\n"
        assert not (into / "only-old.txt").exists()
        assert not (into / JOURNAL_NAME).exists()
    finally:
        if lock.is_dir():
            lock.rmdir()
        elif lock.exists():
            lock.chmod(0o600)


# ------------------- #1171: a backup and a restore of the same home


class _Gone(BaseException):
    """The process ended here (a kill, a power cut)."""


def _members(archive: Path) -> set[str]:
    with tarfile.open(archive) as tar:
        return set(tar.getnames())


def _cut_off_while_moving(archive: Path, into: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    """A restore into ``into`` whose process ends after its second move."""
    real = restore._move
    moves: list[Path] = []

    def gone_after_two(src: Path, dst: Path) -> None:
        if len(moves) == 2:
            raise _Gone()
        moves.append(dst)
        real(src, dst)

    monkeypatch.setattr(restore, "_move", gone_after_two)
    with pytest.raises(_Gone):
        restore_archive(archive, into, password=lambda: "", replace=True)
    monkeypatch.setattr(restore, "_move", real)
    assert (into / JOURNAL_NAME).exists()


def test_a_backup_finishes_a_cut_off_restore_before_it_reads_the_home(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """The backup archived the open journal and the restore's private
    folders as ordinary files."""
    source = tmp_path / "source"
    _home(source, "backup")
    archive, _ = write_archive_file(source, tmp_path / "palaia-backup.tar.gz", mode=0o600)
    into = tmp_path / "home"
    _home(into, "old")
    _cut_off_while_moving(archive, into, monkeypatch)
    (tmp_path / "out").mkdir()

    taken, _ = write_archive_file(into, tmp_path / "out" / "taken.tar.gz", mode=0o600)

    members = _members(taken)
    assert JOURNAL_NAME not in members
    assert not [name for name in members if name.startswith(".palaia-restore-")]
    assert "only-old.txt" not in members
    assert not (into / JOURNAL_NAME).exists()
    assert (into / "config.yaml").read_text() == "version: backup\n"


def test_a_backup_while_a_restore_runs_stops_and_changes_nothing(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    source = tmp_path / "source"
    _home(source, "backup")
    archive, _ = write_archive_file(source, tmp_path / "palaia-backup.tar.gz", mode=0o600)
    into = tmp_path / "home"
    _home(into, "old")
    out = tmp_path / "out"
    out.mkdir()
    paused = _Paused(monkeypatch)
    thread, outcome = _start_restore(archive, into)
    try:
        assert paused.unpacked.wait(30)
        with pytest.raises(BackupError, match="is running right now"):
            write_archive_file(into, out / "taken.tar.gz", mode=0o600)
        assert list(out.iterdir()) == []
    finally:
        paused.go_on.set()
        thread.join(30)
    assert not isinstance(outcome[0], BaseException), outcome
    assert (into / "config.yaml").read_text() == "version: backup\n"


def test_a_restore_while_a_backup_is_written_stops_and_changes_nothing(tmp_path: Path) -> None:
    source = tmp_path / "source"
    _home(source, "backup")
    archive, _ = write_archive_file(source, tmp_path / "palaia-backup.tar.gz", mode=0o600)
    into = tmp_path / "home"
    _home(into, "old")
    with restore.backup_lease(into):
        with pytest.raises(RestoreError, match="writing a backup"):
            restore_archive(archive, into, password=lambda: "", replace=True)
        # A start of palaia meanwhile goes ahead: nothing is to be finished.
        assert finish_interrupted(into) is False
    assert (into / "config.yaml").read_text() == "version: old\n"


def _old_shaped_archive(tmp_path: Path) -> Path:
    """An archive an earlier build wrote while a restore was cut off: the
    restore's journal and its private folder are members like any file."""
    source = tmp_path / "old-shaped"
    _home(source, "backup")
    staging = source / ".palaia-restore-aaaaaaaaaaaa"
    (staging / "vaults" / "more").mkdir(parents=True)
    (staging / "vaults" / "more" / "note.md").write_text("# more\n", encoding="utf-8")
    (source / JOURNAL_NAME).write_text(
        json.dumps(
            {
                "staging": staging.name,
                "old": ".palaia-restore-old-aaaaaaaaaaaa",
                "state": "moving",
                "restored": ["config.yaml", "only-backup.txt", "vaults"],
            }
        ),
        encoding="utf-8",
    )
    archive = tmp_path / "old-shaped.tar.gz"
    with tarfile.open(archive, "w:gz") as tar:
        for path in sorted(source.rglob("*")):
            tar.add(path, arcname=path.relative_to(source).as_posix(), recursive=False)
    return archive


def test_a_journal_in_the_archive_never_replaces_the_running_restores(tmp_path: Path) -> None:
    """Moved in with the other members, the archived journal replaced the
    journal of the restore that was running: cut off after that, the next
    start finished the archived restore instead and lost files."""
    archive = _old_shaped_archive(tmp_path)

    def setup(into: Path) -> None:
        _home(into, "old")

    def operation(into: Path) -> None:
        try:
            restore_archive(archive, into, password=lambda: "", replace=True)
        except RestoreError as exc:
            raise OSError(errno.ENOSPC, str(exc)) from exc

    def observe(into: Path) -> dict[str, bytes]:
        finish_interrupted(into)
        return _tree(into)

    matrix = run_matrix(
        tmp_path / "runs",
        Scenario(setup=setup, operation=operation, observe=observe),
        modes=("error", "crash"),
    )
    assert matrix.after["config.yaml"] == b"version: backup\n"
    assert JOURNAL_NAME not in matrix.after


# ---------------- #1200: a restore an earlier build runs, during an upgrade


def _earlier_builds_restore_running(into: Path) -> tuple[int, Path]:
    """What a restore of an earlier build holds while it unpacks: its lock
    file, locked exclusively, and its journal with the folder it names."""
    fd = os.open(into / restore.LOCK_NAME, os.O_RDWR | os.O_CREAT, 0o600)
    fcntl.flock(fd, fcntl.LOCK_EX)
    staging = into / ".palaia-restore-bbbbbbbbbbbb"
    staging.mkdir(mode=0o700)
    (staging / "config.yaml").write_text("version: backup\n", encoding="utf-8")
    (into / JOURNAL_NAME).write_text(
        json.dumps(
            {
                "staging": staging.name,
                "old": ".palaia-restore-old-bbbbbbbbbbbb",
                "state": "unpacking",
            }
        ),
        encoding="utf-8",
    )
    return fd, staging


@pytest.mark.parametrize(
    "readable",
    [
        pytest.param(True, id="readable"),
        pytest.param(
            False,
            id="root-owned",
            marks=pytest.mark.skipif(
                not Path("/proc/locks").exists(), reason="the kernel's lock list is Linux's"
            ),
        ),
    ],
)
def test_a_start_leaves_a_restore_an_earlier_build_runs_alone(
    tmp_path: Path, readable: bool
) -> None:
    """The new start took the folder's lock, which the earlier build does
    not hold, and removed the folder that restore was unpacking into."""
    into = tmp_path / "home"
    _home(into, "old")
    fd, staging = _earlier_builds_restore_running(into)
    if not readable:
        (into / restore.LOCK_NAME).chmod(0)
    try:
        with pytest.raises(RestoreError, match="earlier version"):
            finish_interrupted(into)
        with pytest.raises(BackupError, match="earlier version"):
            write_archive_file(into, tmp_path / "taken.tar.gz", mode=0o600)
        assert (staging / "config.yaml").is_file()
        assert (into / JOURNAL_NAME).is_file()
    finally:
        (into / restore.LOCK_NAME).chmod(0o600)
        os.close(fd)  # the earlier build's restore ends
    # Once it has ended, its lock file left behind stops nothing.
    finish_interrupted(into)
    assert not (into / JOURNAL_NAME).exists()
    assert not staging.exists()


# ------------------- #1258: a backup's key and a cut-off restore


OLD_PASSWORD = "the old backup password"
NEW_PASSWORD = "the restored backup password"


def _cut_off_before_the_first_move(
    archive: Path, into: Path, password: str, monkeypatch: pytest.MonkeyPatch
) -> None:
    """A restore whose process ends once its journal says ``moving``."""

    def gone(src: Path, dst: Path) -> None:
        raise _Gone()

    real = restore._move
    monkeypatch.setattr(restore, "_move", gone)
    with pytest.raises(_Gone):
        restore_archive(archive, into, password=lambda: password, replace=True)
    monkeypatch.setattr(restore, "_move", real)
    assert json.loads((into / JOURNAL_NAME).read_bytes())["state"] == "moving"


def _hub_with_an_unfinished_restore(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> Path:
    source = tmp_path / "source"
    _home(source, "backup")
    backup_crypto.set_password(source, NEW_PASSWORD)
    archive, _ = write_archive_file(source, tmp_path / "palaia-backup.zip", mode=0o600)
    into = tmp_path / "home"
    _home(into, "old")
    backup_crypto.set_password(into, OLD_PASSWORD)
    _cut_off_before_the_first_move(archive, into, NEW_PASSWORD, monkeypatch)
    return into


def test_a_backup_after_a_cut_off_restore_uses_the_restored_key(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """The backup read the key first and finished the restore after: the
    restored data was encrypted with the password from before it."""
    into = _hub_with_an_unfinished_restore(tmp_path, monkeypatch)

    taken, _ = write_archive_file(into, tmp_path / "taken.zip", mode=0o600)

    again = tmp_path / "again"
    restore_archive(taken, again, password=lambda: NEW_PASSWORD)
    assert (again / "config.yaml").read_text() == "version: backup\n"


def test_a_backup_whose_key_changed_before_it_reads_the_home_is_refused(tmp_path: Path) -> None:
    """The key is checked again under the lock the home is read with."""
    home = tmp_path / "home"
    _home(home, "one")
    backup_crypto.set_password(home, OLD_PASSWORD)
    plan = ArchivePlan(home)
    backup_crypto.replace_password(home, NEW_PASSWORD)
    target = tmp_path / "taken.zip"

    with pytest.raises(BackupError, match="password changed"):
        write_archive_file(home, target, mode=0o600, plan=plan)

    assert not target.exists() and not list(tmp_path.glob("*.part"))
