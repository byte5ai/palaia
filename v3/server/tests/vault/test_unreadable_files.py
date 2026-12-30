"""A file palaia has no access to does not stop the memory (issue #1426)."""

from __future__ import annotations

import asyncio
import os
from collections.abc import Iterator
from pathlib import Path

import pytest

from palaia_hub.vault import ChangeEvent, EventBus, NoteDeleted, VaultDoctor, VaultEngine
from palaia_hub.vault.watcher import VaultWatcher

pytestmark = [
    pytest.mark.anyio,
    pytest.mark.skipif(os.geteuid() == 0, reason="access rights do not stop root"),
]

NOTE = "---\ntitle: {0}\npermalink: {0}\ntype: note\n---\n\nSee [[alt/a]].\n"


@pytest.fixture
def locked() -> Iterator[list[Path]]:
    """Paths whose access rights come back after the test."""
    paths: list[Path] = []
    yield paths
    for path in paths:
        path.chmod(0o700)


async def _vault(root: Path) -> tuple[VaultEngine, list[ChangeEvent]]:
    for path in ("alt/a.md", "alt/b.md", "known.md", "closed/inside.md"):
        (root / path).parent.mkdir(parents=True, exist_ok=True)
        (root / path).write_text(NOTE.format(Path(path).stem), encoding="utf-8")
    events: list[ChangeEvent] = []
    bus = EventBus()
    bus.subscribe(events.append)
    engine = VaultEngine(root, "work", bus=bus)
    await engine.open(purpose="access", create=True)
    await engine.commit_external_changes()
    events.clear()
    return engine, events


def _lock_out(root: Path, locked: list[Path]) -> None:
    """A new note, a changed one, a folder and a file that is no note."""
    (root / "new.md").write_text(NOTE.format("new"), encoding="utf-8")
    (root / "known.md").write_text(NOTE.format("known") + "More.\n", encoding="utf-8")
    (root / "photo.png").write_bytes(b"x")
    for name in ("new.md", "known.md", "photo.png", "closed"):
        (root / name).chmod(0)
        locked.append(root / name)


async def test_the_memory_goes_on_and_nothing_counts_as_deleted(
    tmp_path: Path, locked: list[Path]
) -> None:
    root = tmp_path / "v"
    engine, events = await _vault(root)
    before = {path: engine.git.path_at_head(path) for path in ("known.md", "closed/inside.md")}
    _lock_out(root, locked)

    await engine.write_note("mine.md", body="Mine.\n")
    await engine.move_note("a", "neu/a.md")
    await engine.rename_entity("b", "Bravo")
    await engine.delete_note("mine")
    await engine.refresh()

    assert "[[neu/a]]" in (root / "alt/b.md").read_text(encoding="utf-8")
    assert before == {"known.md": True, "closed/inside.md": True}
    for path in before:
        assert engine.git.path_at_head(path)
    assert not engine.git.path_in_history("new.md")
    gone = [event.path for event in events if isinstance(event, NoteDeleted)]
    assert gone == ["mine.md"]

    # Readable again: the next write records it, and the others hear of it.
    events.clear()
    for path in locked:
        path.chmod(0o700)
    await engine.write_note("later.md", body="Later.\n")
    assert engine.git.path_at_head("new.md")
    assert engine.git.dirty_paths() == []
    assert {"new.md", "known.md"} <= {event.path for event in events if event.external}
    await engine.close()


async def test_a_memory_with_such_files_opens(tmp_path: Path, locked: list[Path]) -> None:
    root = tmp_path / "v"
    root.mkdir()
    (root / "new.md").write_text(NOTE.format("new"), encoding="utf-8")
    (root / "listed").mkdir()
    (root / "listed" / "inside.md").write_text(NOTE.format("inside"), encoding="utf-8")
    (root / "new.md").chmod(0)
    (root / "listed").chmod(0o400)
    locked += [root / "new.md", root / "listed"]
    engine = VaultEngine(root, "work")
    await engine.open(create=True)
    await engine.write_note("mine.md", body="Mine.\n")
    assert engine.unreadable_paths() == ["listed/inside.md", "new.md"]
    await engine.close()


async def test_the_doctor_names_them(tmp_path: Path, locked: list[Path]) -> None:
    root = tmp_path / "v"
    engine, _ = await _vault(root)
    assert "unreadable-file" not in {f.code for f in await VaultDoctor(engine).verify()}
    _lock_out(root, locked)

    findings = await VaultDoctor(engine).verify()

    [finding] = [f for f in findings if f.code == "unreadable-file"]
    assert finding.severity == "error"
    assert "4 file(s) or folder(s): closed, known.md, new.md, photo.png." in finding.detail
    # They are not announced as recorded with the next write.
    assert "uncommitted-changes" not in {f.code for f in findings}
    await engine.close()


async def test_the_watcher_goes_on_beside_a_closed_folder(
    tmp_path: Path, locked: list[Path]
) -> None:
    root = tmp_path / "v"
    engine, events = await _vault(root)
    _lock_out(root, locked)
    async with VaultWatcher(engine, debounce_ms=50, step_ms=20) as watcher:
        await asyncio.sleep(0.3)
        (root / "seen.md").write_text(NOTE.format("seen"), encoding="utf-8")
        (root / "known.md").chmod(0o600)
        async with asyncio.timeout(10):
            while not {"seen.md", "known.md"} <= {event.path for event in events}:
                await asyncio.sleep(0.05)
        assert watcher.running
    await engine.close()


async def test_new_files_in_a_folder_that_was_closed_are_noticed(
    tmp_path: Path, locked: list[Path]
) -> None:
    root = tmp_path / "v"
    engine, events = await _vault(root)
    (root / "closed" / "deep").mkdir()
    for path in (root / "closed" / "deep", root / "closed"):
        path.chmod(0)
        locked.insert(0, path)

    async def heard(path: str) -> None:
        async with asyncio.timeout(10):
            while path not in {event.path for event in events}:
                await asyncio.sleep(0.05)

    async with VaultWatcher(engine, debounce_ms=50, step_ms=20):
        await asyncio.sleep(0.3)
        for folder in ("closed", "closed/deep"):
            (root / folder).chmod(0o700)
            await asyncio.sleep(0.5)
            (root / folder / "added.md").write_text(NOTE.format("added"), encoding="utf-8")
            await heard(f"{folder}/added.md")
    await engine.close()
