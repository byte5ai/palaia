"""Consolidation defects from the rc19 pre-release review (issues #1175,
#1176, #1179).

Each test drives the real service, applier and vault engine with a scripted
model and fails on the code before its fix."""

from __future__ import annotations

import contextlib
from typing import Any

import pytest
from consolidation_support import make_service, permalink_of

from palaia_hub.consolidation.apply import UndoRefused
from palaia_hub.consolidation.models import ConsolidationSettings
from palaia_hub.consolidation.store import ConsolidationStore
from palaia_hub.curator.session import SessionRequest
from palaia_hub.vault import VaultEngine

pytestmark = pytest.mark.anyio


NOTE_A = "Alpha service.\n\n- [fact] runs on port 8080\n"
NOTE_B = "Alpha service, imported.\n\n- [fact] runs on port 8080\n- [fact] team blue\n"
PAIR = {"Alpha": "imported/alpha-copy", "Alpha copy": "notes/alpha"}
EDIT = "- [fact] typed by a person during the move\n"


def _pairs(table: dict[str, Any]) -> Any:
    async def similar(title: str, body: str, exclude: Any) -> list[tuple[str, float]]:
        found = table.get(title, [])
        return [(permalink, 0.97) for permalink in ([found] if isinstance(found, str) else found)]

    return similar


def _make(engine: VaultEngine, store: ConsolidationStore, decide: Any, **kwargs: Any) -> Any:
    return make_service(engine, store, decide, similar_for=lambda _v: _pairs(PAIR), **kwargs)


async def _seed_pair(engine: VaultEngine) -> None:
    await engine.write_note("notes/Alpha.md", body=NOTE_A)
    await engine.write_note("imported/Alpha copy.md", body=NOTE_B)


def _plan(*operations: dict[str, Any]) -> dict[str, Any]:
    return {"action": "plan", "operations": list(operations)}


def _merge(request: SessionRequest) -> dict[str, Any]:
    return _plan(
        {
            "op": "merge",
            "source": permalink_of(request, "Alpha copy"),
            "target": permalink_of(request, "Alpha"),
            "reason": "same service",
        }
    )


def _move(request: SessionRequest) -> dict[str, Any]:
    return _plan(
        {
            "op": "move",
            "target": permalink_of(request, "Alpha copy"),
            "folder": "services",
            "reason": "file it",
        }
    )


def _is_consolidation(kwargs: dict[str, Any]) -> bool:
    who = kwargs.get("attribution")
    return who is not None and getattr(who, "agent", "") == "palaia-consolidation"


# ------------------------------- #1175: an edit right before the move


@pytest.mark.parametrize("decide", [_merge, _move], ids=["merge-archives", "move"])
async def test_an_edit_made_just_before_the_move_is_never_lost(
    engine: VaultEngine,
    store: ConsolidationStore,
    monkeypatch: pytest.MonkeyPatch,
    decide: Any,
) -> None:
    """The engine moved the edited note, its checksum went into the journal
    as consolidation's own, and the undo wrote the older text back."""
    await _seed_pair(engine)
    real_move = engine.move_note
    edited: list[bool] = []

    async def a_person_edits_first(reference: str, new_path: str, **kwargs: Any) -> Any:
        if _is_consolidation(kwargs) and not edited:
            edited.append(True)
            note = await engine.read_note(reference)
            await engine.edit_note(
                reference, body=note.body + EDIT, expected_checksum=note.checksum
            )
        return await real_move(reference, new_path, **kwargs)

    monkeypatch.setattr(engine, "move_note", a_person_edits_first)
    harness = _make(engine, store, decide)
    harness.service.update_settings(
        "work", ConsolidationSettings(mode="auto", include_human_notes=True)
    )
    run = await harness.service.run("work", "manual")
    monkeypatch.setattr(engine, "move_note", real_move)
    assert edited

    # The group is not applied: the move would have taken the person's text.
    assert run.counts.merged == run.counts.moved == 0, run
    # An undo either restores what the group wrote or refuses; never the edit.
    with contextlib.suppress(UndoRefused):
        await harness.service.undo_run(run.id)

    assert EDIT in (await engine.read_note("imported/alpha-copy")).body
