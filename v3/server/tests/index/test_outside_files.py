"""A file added outside palaia is found, also when palaia notices it before
the watcher does (issue #1425)."""

from __future__ import annotations

import asyncio
from collections.abc import Awaitable, Callable
from pathlib import Path
from typing import Any

import pytest
from watchfiles import Change

from palaia_hub.vault import ChangeEvent, NoteMoved, VaultEngine, VaultWatcher

pytestmark = pytest.mark.anyio


def _note(title: str, body: str) -> str:
    return f"---\ntitle: {title}\npermalink: {title.lower()}\ntype: note\n---\n\n{body}\n"


async def _found(index: Any, text: str) -> list[str]:
    return [hit.path for hit in (await index.search(text, mode="fts", limit=5)).hits]


async def _write(engine: VaultEngine) -> object:
    return await engine.write_note("mine.md", body="Mine.\n")


async def _refused_write(engine: VaultEngine) -> None:
    """An operation that sweeps the outside edits and then does nothing."""
    assert await engine.delete_notes(["not/there"]) == ([], [])


@pytest.mark.parametrize(
    "notice",
    [_write, _refused_write, VaultEngine.commit_external_changes, VaultEngine.refresh],
    ids=["write", "nothing-to-do", "commit", "refresh"],
)
async def test_what_palaia_notices_before_the_watcher_is_searchable(
    tmp_path: Path, open_index: Any, notice: Callable[[VaultEngine], Awaitable[object]]
) -> None:
    root = tmp_path / "work"
    root.mkdir()
    for title in ("Edited", "Moved", "Removed"):
        (root / f"{title}.md").write_text(_note(title, f"{title} walnut."), encoding="utf-8")
    engine, index = await open_index(root)
    await engine.commit_external_changes()
    events: list[Any] = []
    engine.bus.subscribe(events.append)

    (root / "Added.md").write_text(_note("Added", "Added chestnut."), encoding="utf-8")
    (root / "Edited.md").write_text(_note("Edited", "Edited hazelnut."), encoding="utf-8")
    (root / "sub").mkdir()
    (root / "Moved.md").rename(root / "sub" / "Moved.md")
    (root / "Removed.md").rename(tmp_path / "Removed.md")
    await notice(engine)

    assert await _found(index, "chestnut") == ["Added.md"]
    assert await _found(index, "hazelnut") == ["Edited.md"]
    assert await _found(index, "walnut") == ["sub/Moved.md"]
    outside = [event for event in events if event.external]
    assert sorted(event.path for event in outside) == [
        "Added.md",
        "Edited.md",
        "Removed.md",
        "sub/Moved.md",
    ]
    assert [e.previous_path for e in outside if isinstance(e, NoteMoved)] == ["Moved.md"]

    # The watcher's own report of the same files says nothing twice.
    watcher = VaultWatcher(engine)
    assert watcher.process_batch({(Change.added, str(root / "Added.md"))}) == []


async def test_a_note_moved_outside_and_then_deleted_leaves_the_index(
    tmp_path: Path, open_index: Any
) -> None:
    root = tmp_path / "work"
    root.mkdir()
    (root / "Old.md").write_text(_note("Old", "An old walnut."), encoding="utf-8")
    engine, index = await open_index(root)
    await engine.commit_external_changes()

    (root / "Old.md").rename(root / "New.md")
    removed, failed = await engine.delete_notes(["New.md"])

    assert (removed, failed) == (["New.md"], [])
    assert await _found(index, "walnut") == []


async def test_a_write_does_not_wait_for_a_large_copy_to_be_indexed(
    tmp_path: Path, open_index: Any
) -> None:
    root = tmp_path / "work"
    root.mkdir()
    (root / "Again.md").write_text(_note("Again", "The first walnut."), encoding="utf-8")
    engine, index = await open_index(root)
    await engine.commit_external_changes()
    go_on = asyncio.Event()

    async def slow(event: ChangeEvent) -> None:
        if event.external:
            await go_on.wait()

    index_first = engine.bus._subscribers[:]
    engine.bus._subscribers[:] = [slow, *index_first]
    for number in range(30):
        (root / f"Copy{number}.md").write_text(
            _note(f"Copy{number}", f"Copied chestnut {number}."), encoding="utf-8"
        )
    (root / "Again.md").rename(tmp_path / "Again.md")

    # The note deleted outside is written anew before its deletion is heard.
    await asyncio.wait_for(engine.write_note("Again.md", body="The second walnut.\n"), 10)
    assert await _found(index, "chestnut") == []
    go_on.set()
    async with asyncio.timeout(20):
        while engine._publishing:
            await asyncio.sleep(0.01)

    assert index.status().notes == len(engine.catalog)
    assert await _found(index, "walnut") == ["Again.md"]
    assert len(await _found(index, "chestnut")) == 5


type _Operation = Callable[[VaultEngine], Awaitable[object]]


def _move(source: str, destination: str) -> _Operation:
    return lambda engine: engine.move_note(source, destination)


def _put(body: str) -> _Operation:
    return lambda engine: engine.write_note("plan.md", title="Plan", body=body)


@pytest.mark.parametrize(
    ("first", "second", "walnut"),
    [
        (
            lambda engine: engine.delete_notes(["plan.md"]),
            _put("New walnut.\n"),
            ["other.md", "plan.md"],
        ),
        (_move("plan.md", "old/plan.md"), _move("other.md", "plan.md"), ["plan.md"]),
        (_move("other.md", "b/other.md"), _move("other", "c/other.md"), ["c/other.md"]),
        (_put("An old walnut.\n"), _put("No nut.\n"), ["other.md"]),
        # Exactly this path is meant, not b/N.md, which ends the same.
        (VaultEngine.commit_external_changes, _move("N.md", "c/N.md"), ["other.md"]),
    ],
    ids=["delete-write", "move-away-move-in", "move-twice", "write-twice", "same-file-name"],
)
async def test_an_operation_heard_late_leaves_the_index_as_the_files_are(
    tmp_path: Path, open_index: Any, first: _Operation, second: _Operation, walnut: list[str]
) -> None:
    root = tmp_path / "work"
    for path, title, body in (
        ("plan.md", "Plan", "The first plan."),
        ("other.md", "Other", "Another walnut."),
        ("a/N.md", "One", "One."),
        ("b/N.md", "Two", "Two."),
        ("links.md", "Links", "See [[other]]."),
    ):
        (root / path).parent.mkdir(parents=True, exist_ok=True)
        (root / path).write_text(_note(title, body), encoding="utf-8")
    engine, index = await open_index(root)
    await engine.commit_external_changes()
    waiting, go_on = asyncio.Event(), asyncio.Event()

    async def busy(event: ChangeEvent) -> None:
        if event.external:
            waiting.set()
            await go_on.wait()

    engine.bus._subscribers.insert(0, busy)
    (root / "a" / "N.md").rename(root / "N.md")
    late = asyncio.create_task(first(engine))
    await asyncio.wait_for(waiting.wait(), 10)
    await second(engine)
    go_on.set()
    await late

    assert sorted(await _found(index, "walnut")) == walnut
    rows = index.db.conn.execute("SELECT path, checksum FROM notes").fetchall()
    assert {row["path"]: row["checksum"] for row in rows} == {
        path: entry.checksum for path, entry in engine.catalog.items()
    }
    [link] = index.db.conn.execute(
        "SELECT target_permalink FROM relations WHERE target_raw = 'other'"
    ).fetchall()
    assert link["target_permalink"] == "other"
