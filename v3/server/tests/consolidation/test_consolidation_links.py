"""Links that follow a move do not make tidying up or its undo fail (#1423)."""

from __future__ import annotations

import json
from pathlib import Path
from typing import Any

import pytest

from palaia_hub.consolidation.apply import PlanApplier, UndoRefused
from palaia_hub.consolidation.models import ChangeRecord, ConsolidationPlan
from palaia_hub.consolidation.store import ConsolidationStore
from palaia_hub.curator.apply import ProposalApplier
from palaia_hub.vault import ENGINE, Attribution, VaultEngine

pytestmark = pytest.mark.anyio

PERSON = Attribution(human=True)
#: "alt/a" is only a part of the path, which no alias of a moved note covers.
FILES = {
    "kunden/alt/a.md": "---\n# kept\ntitle: House\npermalink: a\ntype: note\n---\n\nThe house.\n",
    "b.md": "---\n# kept\ntitle: List\npermalink: b\ntype: note\n---\n\nSee [[alt/a|the house]].\n",
}
MOVE_A = {"op": "move", "target": "a", "folder": "neu", "reason": "r"}
APPEND_B = {"op": "append", "target": "b", "text": "- [fact] more", "reason": "r"}


@pytest.fixture
async def notes(engine: VaultEngine) -> VaultEngine:
    for path, text in FILES.items():
        (engine.root / path).parent.mkdir(parents=True, exist_ok=True)
        (engine.root / path).write_text(text, encoding="utf-8")
    await engine.commit_external_changes()
    return engine


def _text(engine: VaultEngine, path: str) -> str:
    return (engine.root / path).read_text(encoding="utf-8")


async def _apply(applier: PlanApplier, run: str, *operations: Any) -> list[ChangeRecord]:
    engine = applier._engine
    expected = {
        entry.permalink or "": (entry.path, entry.checksum)
        for entry in engine.catalog.values()
        if entry.permalink in ("a", "b")
    }
    plan = ConsolidationPlan.model_validate({"operations": list(operations)})
    return await applier.apply(run, plan, expected=expected, first_index=0)


@pytest.mark.parametrize("operations", [(MOVE_A, APPEND_B), (APPEND_B, MOVE_A)])
async def test_a_group_moves_a_note_and_changes_one_that_links_it(
    notes: VaultEngine, store: ConsolidationStore, operations: tuple[Any, ...]
) -> None:
    applier = PlanApplier(notes, store)
    changes = await _apply(applier, "run-1", *operations)
    assert "See [[neu/a|the house]]." in _text(notes, "b.md")
    assert "- [fact] more" in _text(notes, "b.md")

    await applier.undo(list(reversed(changes)))
    assert _text(notes, "kunden/alt/a.md") == FILES["kunden/alt/a.md"]
    assert "- [fact] more" not in _text(notes, "b.md")
    [link] = [line for line in _text(notes, "b.md").splitlines() if line.startswith("See ")]
    assert notes.resolve(link.split("[[")[1].split("|")[0]).permalink == "a"


async def test_undo_after_the_owner_moved_a_note_it_links_to(
    notes: VaultEngine, store: ConsolidationStore
) -> None:
    applier = PlanApplier(notes, store)
    first = await _apply(applier, "run-1", APPEND_B)
    await notes.move_note("a", "privat/a.md", attribution=PERSON)
    second = await _apply(applier, "run-2", {**APPEND_B, "text": "- [fact] again"})
    await notes.move_note("a", "archiv/haus.md", attribution=PERSON)

    await applier.undo(second)
    assert "- [fact] more" in _text(notes, "b.md")
    assert "- [fact] again" not in _text(notes, "b.md")
    await applier.undo(first)

    # As it was before both runs, with the link leading to where the note is.
    assert _text(notes, "b.md") == FILES["b.md"].replace("alt/a", "archiv/haus")
    assert notes.git.dirty_paths() == []
    # What the owner did stays done.
    assert notes.resolve("a").path == "archiv/haus.md"


@pytest.mark.parametrize("change", ["text", "link"])
async def test_undo_still_stops_at_what_a_person_wrote(
    notes: VaultEngine, store: ConsolidationStore, change: str
) -> None:
    applier = PlanApplier(notes, store)
    changes = await _apply(applier, "run-1", APPEND_B)
    await notes.move_note("a", "privat/a.md", attribution=PERSON)
    edited = _text(notes, "b.md")
    edited = (
        edited + "- [fact] mine\n" if change == "text" else edited.replace("privat/a", "privat/x")
    )
    (notes.root / "b.md").write_text(edited, encoding="utf-8")
    await notes.commit_external_changes()
    await notes.move_note("a", "archiv/a.md", attribution=PERSON)
    now = _text(notes, "b.md")

    with pytest.raises(UndoRefused):
        await applier.undo(changes)
    assert _text(notes, "b.md") == now


async def test_an_edit_that_slipped_into_a_move_stays_a_persons(
    notes: VaultEngine, store: ConsolidationStore, monkeypatch: pytest.MonkeyPatch
) -> None:
    """The file changes between the sweep and the link update of one move."""
    applier = PlanApplier(notes, store)
    changes = await _apply(applier, "run-1", APPEND_B)
    real = notes._path_links

    def edited_meanwhile(sources: Any) -> Any:
        links = real(sources)
        path: Path = notes.root / "b.md"
        path.write_text(path.read_text(encoding="utf-8") + "- [fact] mine\n", encoding="utf-8")
        return links

    monkeypatch.setattr(notes, "_path_links", edited_meanwhile)
    await notes.move_note("a", "privat/a.md", attribution=PERSON)
    with pytest.raises(UndoRefused):
        await applier.undo(changes)
    assert "- [fact] mine" in _text(notes, "b.md")


async def test_a_stop_after_a_move_is_rolled_back(
    notes: VaultEngine, store: ConsolidationStore
) -> None:
    applier = PlanApplier(notes, store)
    changes = await _apply(applier, "run-1", APPEND_B, MOVE_A)
    for change in changes:
        change.pending = True
        store.update_change(notes.name, change)

    for change in reversed(changes):
        await applier.recover(change)

    assert _text(notes, "kunden/alt/a.md") == FILES["kunden/alt/a.md"]
    assert _text(notes, "b.md") == FILES["b.md"]


async def test_a_failing_undo_puts_all_notes_back(
    notes: VaultEngine, store: ConsolidationStore, monkeypatch: pytest.MonkeyPatch
) -> None:
    applier = PlanApplier(notes, store)
    changes = await _apply(applier, "run-1", MOVE_A, APPEND_B)
    before = {path: _text(notes, path) for path in ("neu/a.md", "b.md")}
    real = notes.restore_text

    async def fails_for_a(reference: str, *args: Any, **kwargs: Any) -> Any:
        if reference == "a" and _text(notes, "b.md") != before["b.md"]:
            monkeypatch.setattr(notes, "restore_text", real)
            raise UndoRefused("stopped")
        return await real(reference, *args, **kwargs)

    monkeypatch.setattr(notes, "restore_text", fails_for_a)
    with pytest.raises(UndoRefused, match="stopped"):
        await applier.undo(list(reversed(changes)))

    assert {path: _text(notes, path) for path in before} == before
    # Whole again, so it can be undone after all.
    await applier.undo(list(reversed(changes)))
    assert _text(notes, "kunden/alt/a.md") == FILES["kunden/alt/a.md"]


async def test_an_approved_suggestion_moves_a_note_and_changes_one_that_links_it(
    notes: VaultEngine,
) -> None:
    plan = {
        "operations": [
            {"op": "move", "target": "a", "folder": "neu"},
            {"op": "append", "target": "b", "text": "- [fact] more"},
        ],
        "expected": {name: notes.resolve(name).checksum for name in ("a", "b")},
    }
    await notes.write_note(
        "review/tidy.md",
        title="Tidy",
        body=f"Tidy up.\n\n```json plan\n{json.dumps(plan)}\n```\n",
        frontmatter={"type": "proposal", "status": "approved"},
        attribution=ENGINE,
    )

    [result] = (await ProposalApplier(notes).run_once()).results

    assert (result.status, result.reason) == ("applied", "")
    assert "See [[neu/a|the house]]." in _text(notes, "b.md")
    assert "- [fact] more" in _text(notes, "b.md")


REWRITE_B = {"op": "replace_body", "target": "b", "body": "Nothing to see.", "reason": "r"}


async def test_undo_brings_back_a_link_the_change_had_removed(
    notes: VaultEngine, store: ConsolidationStore
) -> None:
    """The owner moved the note it leads to while no note linked it."""
    applier = PlanApplier(notes, store)
    changes = await _apply(applier, "run-1", REWRITE_B)
    await notes.move_note("a", "archiv/haus.md", attribution=PERSON)

    await applier.undo(changes)

    assert _text(notes, "b.md") == FILES["b.md"].replace("alt/a", "archiv/haus")


class _Stop(BaseException):
    """The hub stops here."""


@pytest.mark.parametrize("finish", ["recover", "undo"])
@pytest.mark.parametrize("written", [False, True], ids=["before-links", "after-links"])
async def test_a_stop_before_the_links_are_done_leaves_no_dead_link(
    notes: VaultEngine,
    store: ConsolidationStore,
    monkeypatch: pytest.MonkeyPatch,
    written: bool,
    finish: str,
) -> None:
    applier = PlanApplier(notes, store)
    changes = await _apply(applier, "run-1", APPEND_B)
    await notes.move_note("a", "archiv/haus.md", attribution=PERSON)
    real = notes.follow_links

    async def stops(*args: Any, **kwargs: Any) -> Any:
        if written:
            await real(*args, **kwargs)
        raise _Stop

    monkeypatch.setattr(notes, "follow_links", stops)
    with pytest.raises(_Stop):
        await applier.undo(changes)
    monkeypatch.setattr(notes, "follow_links", real)

    [change] = store.changes("run-1")
    assert change.pending
    await (applier.recover(change) if finish == "recover" else applier.undo([change]))

    assert _text(notes, "b.md") == FILES["b.md"].replace("alt/a", "archiv/haus")
    [change] = store.changes("run-1")
    assert change.undone and not change.pending
