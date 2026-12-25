"""Consolidation defects from the rc19 pre-release review (issues #1175,
#1176, #1179).

Each test drives the real service, applier and vault engine with a scripted
model and fails on the code before its fix."""

from __future__ import annotations

import contextlib
import shutil
import sqlite3
from pathlib import Path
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


# ------------------------- #1176: a group's apply and undo as a whole


class _Stop(BaseException):
    """A stop in the middle of a run (the hub killed, the power gone)."""


def _texts(engine: VaultEngine) -> dict[str, str]:
    return {
        path: (engine.root / path).read_text()
        for path in sorted(engine.catalog)
        if not path.startswith(("meta/", "review/"))
    }


def _append_and_retitle(request: SessionRequest) -> dict[str, Any]:
    return _plan(
        {
            "op": "append",
            "target": permalink_of(request, "Alpha"),
            "text": "- [fact] team blue",
            "reason": "from the copy",
        },
        {
            "op": "retitle",
            "target": permalink_of(request, "Alpha"),
            "title": "Alpha service",
            "reason": "clearer",
        },
    )


async def test_a_stop_while_the_group_is_closed_rolls_back_the_whole_group(
    engine: VaultEngine,
    store: ConsolidationStore,
    monkeypatch: pytest.MonkeyPatch,
    tmp_path: Path,
) -> None:
    """Each operation was closed with its own commit: a stop between two
    left the first closed, and the next start rolled back only the second."""
    await _seed_pair(engine)
    before = _texts(engine)
    real_insert = ConsolidationStore._insert_touched
    closing: list[int] = []

    def stop_at_the_second_close(self: ConsolidationStore, vault: str, change: Any) -> None:
        if not change.pending:
            closing.append(change.index)
            if len(closing) == 2:
                raise _Stop()
        real_insert(self, vault, change)

    monkeypatch.setattr(ConsolidationStore, "_insert_touched", stop_at_the_second_close)
    harness = _make(engine, store, _append_and_retitle)
    harness.service.update_settings(
        "work", ConsolidationSettings(mode="auto", include_human_notes=True)
    )
    with pytest.raises(_Stop):
        await harness.service.run("work", "manual")
    monkeypatch.undo()
    store.close()  # the process is gone: what it did not commit is lost

    restarted = ConsolidationStore(store.path)
    try:
        problems = await _make(engine, restarted, _append_and_retitle).service.recover_interrupted()
    finally:
        restarted.close()

    assert problems == []
    assert _texts(engine) == before


async def test_a_second_stop_during_the_start_recovery_is_finished_at_the_next_start(
    engine: VaultEngine, store: ConsolidationStore, monkeypatch: pytest.MonkeyPatch
) -> None:
    """The start recovery cleared ``pending`` before its first write: a stop
    during it ended every automatic attempt."""
    await _seed_pair(engine)
    before = _texts(engine)
    real_edit = engine.edit_note
    writes: list[bool] = []

    async def stop_at_the_second_step(*args: Any, **kwargs: Any) -> Any:
        if _is_consolidation(kwargs):
            writes.append(True)
            if len(writes) == 2:
                raise _Stop()
        return await real_edit(*args, **kwargs)

    monkeypatch.setattr(engine, "edit_note", stop_at_the_second_step)
    harness = _make(engine, store, _append_and_retitle)
    harness.service.update_settings(
        "work", ConsolidationSettings(mode="auto", include_human_notes=True)
    )
    with pytest.raises(_Stop):
        await harness.service.run("work", "manual")
    monkeypatch.setattr(engine, "edit_note", real_edit)
    assert _texts(engine) != before

    real_restore = engine.restore_text

    async def stop_before_the_restore(*args: Any, **kwargs: Any) -> Any:
        raise _Stop()

    monkeypatch.setattr(engine, "restore_text", stop_before_the_restore)
    with pytest.raises(_Stop):
        await harness.service.recover_interrupted()
    monkeypatch.setattr(engine, "restore_text", real_restore)

    problems = await harness.service.recover_interrupted()

    assert problems == []
    assert _texts(engine) == before


async def _merge_then_stop_its_undo_half_way(
    engine: VaultEngine, store: ConsolidationStore, monkeypatch: pytest.MonkeyPatch
) -> tuple[Any, Any, dict[str, str]]:
    await _seed_pair(engine)
    before = _texts(engine)
    harness = _make(engine, store, _merge)
    harness.service.update_settings("work", ConsolidationSettings(mode="auto"))
    run = await harness.service.run("work", "manual")
    assert run.counts.merged == 1, run

    real_restore = engine.restore_text
    restores: list[bool] = []

    async def stop_at_the_second_note(*args: Any, **kwargs: Any) -> Any:
        restores.append(True)
        if len(restores) == 2:
            raise _Stop()
        return await real_restore(*args, **kwargs)

    monkeypatch.setattr(engine, "restore_text", stop_at_the_second_note)
    with pytest.raises(_Stop):
        await harness.service.undo_run(run.id)
    monkeypatch.setattr(engine, "restore_text", real_restore)
    assert _texts(engine) != before
    return harness, run, before


async def test_an_undo_stopped_half_way_can_be_run_again(
    engine: VaultEngine, store: ConsolidationStore, monkeypatch: pytest.MonkeyPatch
) -> None:
    """One of the merge's two notes was restored already; the retry failed
    on its expected checksum."""
    harness, run, before = await _merge_then_stop_its_undo_half_way(engine, store, monkeypatch)

    await harness.service.undo_run(run.id)

    assert _texts(engine) == before
    assert all(change.undone for change in store.changes(run.id))


async def test_an_undo_stopped_half_way_is_finished_at_the_next_start(
    engine: VaultEngine, store: ConsolidationStore, monkeypatch: pytest.MonkeyPatch
) -> None:
    """The undo was not marked before its first write: the next start did
    not know a merge was left half undone."""
    harness, run, before = await _merge_then_stop_its_undo_half_way(engine, store, monkeypatch)

    problems = await harness.service.recover_interrupted()

    assert problems == []
    assert _texts(engine) == before
    assert all(change.undone for change in store.changes(run.id))


# -------------------- #1258: an undo stopped between its two writes


async def _stop_the_undo_of(
    engine: VaultEngine,
    store: ConsolidationStore,
    monkeypatch: pytest.MonkeyPatch,
    decide: Any,
    *,
    at_restore: int,
) -> tuple[Any, Any, dict[str, str]]:
    """Run ``decide``'s plan, then stop its undo right before the
    ``at_restore``-th text is written back."""
    await _seed_pair(engine)
    before = _texts(engine)
    harness = _make(engine, store, decide)
    harness.service.update_settings(
        "work", ConsolidationSettings(mode="auto", include_human_notes=True)
    )
    run = await harness.service.run("work", "manual")
    assert store.changes(run.id), run
    real_restore = engine.restore_text
    restores: list[bool] = []

    async def stop(*args: Any, **kwargs: Any) -> Any:
        restores.append(True)
        if len(restores) == at_restore:
            raise _Stop()
        return await real_restore(*args, **kwargs)

    monkeypatch.setattr(engine, "restore_text", stop)
    with pytest.raises(_Stop):
        await harness.service.undo_run(run.id)
    monkeypatch.setattr(engine, "restore_text", real_restore)
    assert _texts(engine) != before
    return harness, run, before


def _retitle_then_move(request: SessionRequest) -> dict[str, Any]:
    target = permalink_of(request, "Alpha copy")
    return _plan(
        {"op": "retitle", "target": target, "title": "Alpha imported", "reason": "clearer"},
        {"op": "move", "target": target, "folder": "services", "reason": "file it"},
        {"op": "append", "target": target, "text": "- [fact] filed", "reason": "say so"},
    )


@pytest.mark.parametrize("how", ["restart", "retry"])
@pytest.mark.parametrize(
    ("decide", "at_restore"),
    # The merge archives its source (a move). In the chain one note is
    # changed three times: stopped in the undo of the move, with the later
    # change undone, and in that of the retitle, with both undone.
    [(_merge, 1), (_move, 1), (_retitle_then_move, 2), (_retitle_then_move, 3)],
    ids=["merge", "move", "chain-move", "chain-retitle"],
)
async def test_an_undo_stopped_after_a_note_was_moved_back_is_finished(
    engine: VaultEngine,
    store: ConsolidationStore,
    monkeypatch: pytest.MonkeyPatch,
    decide: Any,
    at_restore: int,
    how: str,
) -> None:
    """The note was at its old path with the change's text, a state neither
    the start nor a second undo knew: it stayed half undone for good."""
    harness, run, before = await _stop_the_undo_of(
        engine, store, monkeypatch, decide, at_restore=at_restore
    )

    if how == "restart":
        assert await harness.service.recover_interrupted() == []
    else:
        await harness.service.undo_run(run.id)

    assert _texts(engine) == before
    assert all(change.undone for change in store.changes(run.id))
    assert store.pending_changes() == []


async def test_an_edit_after_an_undo_stopped_half_way_is_not_overwritten(
    engine: VaultEngine, store: ConsolidationStore, monkeypatch: pytest.MonkeyPatch
) -> None:
    """Only exactly the journaled path and text count as the undo's own."""
    harness, run, _ = await _stop_the_undo_of(engine, store, monkeypatch, _move, at_restore=1)
    note = await engine.read_note("imported/alpha-copy")
    await engine.edit_note(
        "imported/alpha-copy", body=note.body + EDIT, expected_checksum=note.checksum
    )
    edited = _texts(engine)

    problems = await harness.service.recover_interrupted()

    assert len(problems) == 1 and "could not be rolled back" in problems[0]
    with pytest.raises(UndoRefused):
        await harness.service.undo_run(run.id)
    assert _texts(engine) == edited


async def test_a_finished_undo_is_no_longer_pending(
    engine: VaultEngine, store: ConsolidationStore
) -> None:
    """The answer showed when the change was undone and ``pending`` at once;
    so does a journal an rc23 hub left, until it is opened."""
    await _seed_pair(engine)
    harness = _make(engine, store, _merge)
    harness.service.update_settings("work", ConsolidationSettings(mode="auto"))
    run = await harness.service.run("work", "manual")

    undone = await harness.service.undo_run(run.id)

    assert [(c.undone, c.pending) for c in undone.changes] == [(True, False)]
    with sqlite3.connect(store.path) as raw:
        assert raw.execute("SELECT pending FROM changes").fetchall() == [(0,)]
        raw.execute(
            "UPDATE changes SET pending = 1, data = json_set(data, '$.pending', json('true'))"
        )
    raw.close()
    reopened = ConsolidationStore(store.path)
    try:
        assert [(c.undone, c.pending) for c in reopened.changes(run.id)] == [(True, False)]
    finally:
        reopened.close()


# -------------------- #1179: an rc18 journal and a memory of the same name


async def _reborn(old: VaultEngine, root: Path) -> VaultEngine:
    """``old``'s notes, copied into a new memory of the same name."""
    shutil.copytree(old.root, root, ignore=shutil.ignore_patterns(".git", ".palaia"))
    engine = VaultEngine(root, name=old.name)
    await engine.open(create=True)
    await engine.commit_external_changes()
    await engine.refresh()
    return engine


def _swappable(engine: VaultEngine, store: ConsolidationStore, decide: Any) -> Any:
    harness = _make(engine, store, decide)
    current = {"work": engine}

    async def engine_for(name: str) -> VaultEngine:
        if name not in current:
            raise LookupError(name)
        return current[name]

    harness.service._engine_for = engine_for
    return harness, current


def _as_rc18(store: ConsolidationStore, run_id: str) -> None:
    """The run as the migration left it: no memory identity recorded."""
    with sqlite3.connect(store.path) as conn:
        conn.execute("UPDATE runs SET memory_id = NULL WHERE id = ?", (run_id,))


def _append(request: SessionRequest) -> dict[str, Any]:
    return _plan(
        {
            "op": "append",
            "target": permalink_of(request, "Alpha"),
            "text": "- [fact] team blue",
            "reason": "from the copy",
        }
    )


async def test_an_rc18_undo_never_touches_a_new_memory_of_the_same_name(
    engine: VaultEngine, store: ConsolidationStore, tmp_path: Path
) -> None:
    await _seed_pair(engine)
    harness, current = _swappable(engine, store, _append)
    harness.service.update_settings("work", ConsolidationSettings(mode="auto"))
    run = await harness.service.run("work", "manual")
    assert run.counts.appended == 1, run
    _as_rc18(store, run.id)
    reborn = await _reborn(engine, tmp_path / "reborn")
    before = _texts(reborn)
    try:
        current["work"] = reborn
        with pytest.raises(UndoRefused):
            await harness.service.undo_run(run.id)
        assert _texts(reborn) == before
    finally:
        await reborn.close()


async def test_an_rc18_undo_of_the_same_memory_still_works(
    engine: VaultEngine, store: ConsolidationStore
) -> None:
    await _seed_pair(engine)
    before = _texts(engine)
    harness = _make(engine, store, _append)
    harness.service.update_settings("work", ConsolidationSettings(mode="auto"))
    run = await harness.service.run("work", "manual")
    assert run.counts.appended == 1, run
    _as_rc18(store, run.id)

    await harness.service.undo_run(run.id)

    assert _texts(engine) == before


# ------------- pre-rc23 review: a note the person restored after the run


async def test_undoing_a_run_never_overwrites_a_note_restored_after_it(
    engine: VaultEngine, store: ConsolidationStore
) -> None:
    """The run changed one note A→B→C; the person put B back (as with git).
    The undo took step 2 for one an interrupted undo had finished and
    wrote A over the person's B."""
    await _seed_pair(engine)
    harness = _make(engine, store, _append_and_retitle)
    harness.service.update_settings(
        "work", ConsolidationSettings(mode="auto", include_human_notes=True)
    )
    run = await harness.service.run("work", "manual")
    changes = store.changes(run.id)
    assert [len(change.touched) for change in changes] == [1, 1], changes
    second = changes[1].touched[0]
    assert second.permalink == changes[0].touched[0].permalink
    # The person restores B, the state between the run's two steps.
    current = await engine.read_note(second.permalink)
    if current.path != second.path_before:
        await engine.move_note(
            second.permalink,
            second.path_before,
            expected_checksum=current.checksum,
            expected_path=current.path,
        )
        current = await engine.read_note(second.permalink)
    await engine.restore_text(
        second.permalink, second.text_before, expected_checksum=current.checksum
    )
    restored = _texts(engine)

    with pytest.raises(UndoRefused):
        await harness.service.undo_run(run.id)

    assert _texts(engine) == restored
    assert not any(change.undone for change in store.changes(run.id))
