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
from pathlib import Path

from palaia_hub.backup import write_archive_file
from palaia_hub.restore import RestoreError, finish_interrupted, restore_archive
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
