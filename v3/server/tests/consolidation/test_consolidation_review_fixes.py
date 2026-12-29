"""Consolidation against concurrent edits, ambiguous names, lossy rewrites,
interrupted writes, broken links and runaway runs (SPEC-702, the review of
PR #1089).

Each test drives the real service and vault engine with a scripted model,
so a plain-code check or write that regresses turns it red."""

from __future__ import annotations

import asyncio
import subprocess
from typing import Any

import pytest
from consolidation_support import make_service, permalink_of

from palaia_hub.consolidation.apply import PlanApplier, UndoRefused
from palaia_hub.consolidation.checks import SimNote, check_plan
from palaia_hub.consolidation.models import (
    ConsolidationPlan,
    ConsolidationSettings,
    ReplaceBodyOp,
)
from palaia_hub.consolidation.ops import PlanRejected
from palaia_hub.consolidation.store import ConsolidationStore
from palaia_hub.curator.apply import ProposalApplier
from palaia_hub.curator.session import SessionRequest
from palaia_hub.vault import VaultEngine, VaultError

pytestmark = pytest.mark.anyio


def _pairs(table: dict[str, Any]) -> Any:
    async def similar(title: str, body: str, exclude: Any) -> list[tuple[str, float]]:
        found = table.get(title, [])
        return [(permalink, 0.97) for permalink in ([found] if isinstance(found, str) else found)]

    return similar


def _make(
    engine: VaultEngine, store: ConsolidationStore, decide: Any, pairs: dict[str, Any]
) -> Any:
    return make_service(engine, store, decide, similar_for=lambda _v: _pairs(pairs))


def _texts(engine: VaultEngine) -> dict[str, str]:
    return {path: (engine.root / path).read_text() for path in sorted(engine.catalog)}


def _plan(*operations: dict[str, Any]) -> dict[str, Any]:
    return {"action": "plan", "operations": list(operations)}


async def _approve(engine: VaultEngine, path: str) -> None:
    proposal = await engine.read_note(path)
    await engine.edit_note(
        path, frontmatter={"status": "approved"}, expected_checksum=proposal.checksum
    )


NOTE_A = "Alpha service.\n\n- [fact] runs on port 8080\n"
NOTE_B = "Alpha service, imported.\n\n- [fact] runs on port 8080\n- [fact] team blue\n"
PAIR = {"Alpha": "imported/alpha-copy", "Alpha copy": "notes/alpha"}


async def _seed_pair(engine: VaultEngine) -> None:
    await engine.write_note("notes/Alpha.md", body=NOTE_A)
    await engine.write_note("imported/Alpha copy.md", body=NOTE_B)


# ------------------------------------------------- a stale plan never wins


async def test_an_edit_made_while_the_model_judges_is_not_overwritten(
    engine: VaultEngine, store: ConsolidationStore
) -> None:
    await _seed_pair(engine)
    edited: list[str] = []

    def decide(request: SessionRequest) -> dict[str, Any]:
        target = permalink_of(request, "Alpha")
        # Another client adds a fact while the model is still judging.
        engine_text = (engine.root / "notes/Alpha.md").read_text()
        (engine.root / "notes/Alpha.md").write_text(engine_text + "- [fact] added meanwhile\n")
        edited.append(target)
        return _plan(
            {
                "op": "replace_body",
                "target": target,
                "body": NOTE_A + "- [fact] team blue\n",
                "reason": "tidier",
            }
        )

    harness = _make(engine, store, decide, PAIR)
    harness.service.update_settings("work", ConsolidationSettings(mode="auto"))
    run = await harness.service.run("work", "manual")

    assert edited
    assert "added meanwhile" in (await engine.read_note("notes/alpha")).body
    assert run.changes == []


async def test_an_approved_proposal_never_overwrites_a_later_edit(
    engine: VaultEngine, store: ConsolidationStore
) -> None:
    await _seed_pair(engine)

    def decide(request: SessionRequest) -> dict[str, Any]:
        return _plan(
            {
                "op": "replace_body",
                "target": permalink_of(request, "Alpha"),
                "body": "Alpha.\n\n- [fact] runs on port 8080\n",
                "reason": "shorter",
            }
        )

    harness = _make(engine, store, decide, PAIR)
    harness.service.update_settings("work", ConsolidationSettings(mode="suggest"))
    run = await harness.service.run("work", "manual")
    assert run.counts.proposals == 1, run
    proposal_path = next(path for path in engine.catalog if path.startswith("review/"))

    note = await engine.read_note("notes/alpha")
    await engine.edit_note(
        "notes/alpha",
        body=note.body + "- [fact] written after the proposal\n",
        expected_checksum=note.checksum,
    )
    await _approve(engine, proposal_path)
    result = await ProposalApplier(engine).apply(await engine.read_note(proposal_path))

    assert result.status == "apply-failed", result
    assert "written after the proposal" in (await engine.read_note("notes/alpha")).body


# ------------------------------------------- one name, one note everywhere


async def test_a_title_that_is_another_notes_permalink_cannot_redirect_a_write(
    engine: VaultEngine, store: ConsolidationStore
) -> None:
    # A's title is B's permalink, and A is locked.
    await engine.write_note(
        "notes/A.md",
        title="notes/b",
        body="A note.\n\n- [fact] one\n",
        frontmatter={"consolidation": "locked"},
    )
    await engine.write_note("notes/B.md", body="B note.\n\n- [fact] two\n")
    pairs = {"notes/b": "notes/b", "B": "notes/a"}

    def decide(request: SessionRequest) -> dict[str, Any]:
        return _plan({"op": "retitle", "target": "notes/b", "title": "B renamed", "reason": "x"})

    harness = _make(engine, store, decide, pairs)
    harness.service.update_settings("work", ConsolidationSettings(mode="auto"))
    locked_before = (engine.root / "notes/A.md").read_text()
    await harness.service.run("work", "manual")

    assert (engine.root / "notes/A.md").read_text() == locked_before
    assert (await engine.read_note("notes/b")).title == "B renamed"


# ----------------------------------------------- rewrites that lose text


def _sim(body: str, path: str = "imported/plain.md") -> dict[str, SimNote]:
    return {
        "imported/plain": SimNote(
            permalink="imported/plain",
            path=path,
            title="Plain",
            aliases=[],
            frontmatter={},
            body=body,
        )
    }


def _rewrite(body: str) -> ConsolidationPlan:
    return ConsolidationPlan(
        action="plan",
        operations=[
            ReplaceBodyOp(op="replace_body", target="imported/plain", body=body, reason="")
        ],
    )


def test_an_automatic_rewrite_cannot_empty_a_note_of_plain_text() -> None:
    notes = _sim("We moved the build server to the basement in May.\nAsk Kim for the key.\n")
    with pytest.raises(PlanRejected, match="drop"):
        check_plan(_rewrite(""), notes, protected={}, other_names=(), budget=5)
    with pytest.raises(PlanRejected, match="drop"):
        check_plan(
            _rewrite("We moved the build server.\n"), notes, protected={}, other_names=(), budget=5
        )
    # Reordering and adding is fine.
    check_plan(
        _rewrite("Ask Kim for the key.\nWe moved the build server to the basement in May.\n"),
        notes,
        protected={},
        other_names=(),
        budget=5,
    )


def test_a_rewrite_cannot_drop_the_context_of_a_fact() -> None:
    notes = _sim("- [fact] the API is open (only in the test setup)\n")
    with pytest.raises(PlanRejected, match="lost"):
        check_plan(
            _rewrite("- [fact] the API is open\n"),
            notes,
            protected={},
            other_names=(),
            budget=5,
            keep_every_line=False,
        )


# ------------------------------------------------ interrupted and racing


class _Stop(BaseException):
    """A stop in the middle of a write (the hub killed, the power gone)."""


async def test_a_merge_stopped_half_way_is_rolled_back_at_the_next_start(
    engine: VaultEngine, store: ConsolidationStore, monkeypatch: pytest.MonkeyPatch
) -> None:
    await _seed_pair(engine)
    before = _texts(engine)

    def decide(request: SessionRequest) -> dict[str, Any]:
        return _plan(
            {
                "op": "merge",
                "source": permalink_of(request, "Alpha copy"),
                "target": permalink_of(request, "Alpha"),
                "reason": "same service",
            }
        )

    harness = _make(engine, store, decide, PAIR)
    harness.service.update_settings("work", ConsolidationSettings(mode="auto"))
    real_move = engine.move_note

    async def stop_on_move(*args: Any, **kwargs: Any) -> Any:
        raise _Stop()

    monkeypatch.setattr(engine, "move_note", stop_on_move)
    with pytest.raises(_Stop):
        await harness.service.run("work", "manual")
    monkeypatch.setattr(engine, "move_note", real_move)
    assert _texts(engine) != before  # the target grew, the source was marked

    problems = await harness.service.recover_interrupted()

    assert problems == []
    assert _texts(engine) == before


async def test_undo_does_not_overwrite_an_edit_made_while_it_runs(
    engine: VaultEngine, store: ConsolidationStore, monkeypatch: pytest.MonkeyPatch
) -> None:
    await _seed_pair(engine)

    def decide(request: SessionRequest) -> dict[str, Any]:
        return _plan(
            {
                "op": "merge",
                "source": permalink_of(request, "Alpha copy"),
                "target": permalink_of(request, "Alpha"),
                "reason": "same service",
            }
        )

    harness = _make(engine, store, decide, PAIR)
    harness.service.update_settings("work", ConsolidationSettings(mode="auto"))
    run = await harness.service.run("work", "manual")
    assert run.counts.merged == 1, run

    real_restore = PlanApplier._restore
    calls: list[str] = []

    async def edit_then_restore(self: PlanApplier, touched: Any, change: Any, *rest: Any) -> Any:
        if not calls:
            # Between undo's check and its writes, a client edits the target.
            note = await engine.read_note("notes/alpha")
            await engine.edit_note(
                "notes/alpha",
                body=note.body + "- [fact] edited during undo\n",
                expected_checksum=note.checksum,
            )
        calls.append(touched.permalink)
        return await real_restore(self, touched, change, *rest)

    monkeypatch.setattr(PlanApplier, "_restore", edit_then_restore)
    with pytest.raises(UndoRefused):
        await harness.service.undo_run(run.id)

    assert "edited during undo" in (await engine.read_note("notes/alpha")).body


# ------------------------------------------------------- modes and imports


async def test_switching_off_while_a_run_waits_for_an_import_stops_it(
    engine: VaultEngine, store: ConsolidationStore
) -> None:
    await _seed_pair(engine)
    before = _texts(engine)

    def decide(request: SessionRequest) -> dict[str, Any]:
        return _plan(
            {
                "op": "merge",
                "source": permalink_of(request, "Alpha copy"),
                "target": permalink_of(request, "Alpha"),
                "reason": "same service",
            }
        )

    harness = _make(engine, store, decide, PAIR)
    harness.service.update_settings("work", ConsolidationSettings(mode="auto"))
    harness.busy["work"] = True
    run = await harness.service.start("work", "schedule")
    harness.service.update_settings("work", ConsolidationSettings(mode="off"))
    harness.busy["work"] = False
    done = await harness.service.wait("work")

    assert done is not None and done.id == run.id
    assert done.state == "stopped", done
    assert _texts(engine) == before
    assert harness.runner.requests == []


async def test_an_import_answer_given_while_a_run_waits_decides_before_it(
    engine: VaultEngine, store: ConsolidationStore
) -> None:
    # Issue #1095: an `auto` run waits for an import whose answer is
    # `suggest`. The answer decides what happens to the imported notes: the
    # waiting run goes on as `suggest`, so nothing is changed on its own.
    await _seed_pair(engine)
    before = _texts(engine)
    harness = _make(engine, store, _append_from_copy, PAIR)
    harness.service.update_settings("work", ConsolidationSettings(mode="auto"))
    harness.busy["work"] = True
    run = await harness.service.start("work", "schedule")

    assert await harness.service.after_import("work", "suggest") is None
    harness.busy["work"] = False
    done = await harness.service.wait("work")

    assert done is not None and done.id == run.id
    assert (done.mode, done.trigger) == ("suggest", "import"), done
    assert done.counts.proposals == 1 and done.counts.appended == 0, done
    assert {p: t for p, t in _texts(engine).items() if not p.startswith(("review/", "meta/"))} == {
        p: t for p, t in before.items() if not p.startswith(("review/", "meta/"))
    }
    # Answered once: no second run follows.
    assert await harness.service.tick() == []


async def test_an_import_answer_no_stops_the_run_that_waited_for_it(
    engine: VaultEngine, store: ConsolidationStore
) -> None:
    await _seed_pair(engine)
    before = _texts(engine)
    harness = _make(engine, store, _append_from_copy, PAIR)
    harness.service.update_settings("work", ConsolidationSettings(mode="auto"))
    harness.busy["work"] = True
    await harness.service.start("work", "schedule")

    assert await harness.service.after_import("work", "off") is None
    harness.busy["work"] = False
    done = await harness.service.wait("work")

    assert done is not None and done.state == "stopped", done
    assert harness.runner.requests == []
    assert _texts(engine) == before


async def test_an_import_answer_given_while_a_run_judges_runs_after_it(
    engine: VaultEngine, store: ConsolidationStore
) -> None:
    await _seed_pair(engine)
    harness = _make(engine, store, lambda _r: {"action": "leave", "reason": "fine"}, PAIR)
    entered, gate = asyncio.Event(), asyncio.Event()
    scripted = harness.runner.run

    async def judging(request: SessionRequest) -> Any:
        entered.set()
        await gate.wait()
        return await scripted(request)

    harness.runner.run = judging
    harness.service.update_settings("work", ConsolidationSettings(mode="auto"))
    await harness.service.start("work", "schedule")
    await entered.wait()

    assert await harness.service.after_import("work", "suggest") is None
    gate.set()
    await harness.service.wait("work")
    started = await harness.service.tick()

    assert [(run.trigger, run.mode) for run in started] == [("import", "suggest")]
    await harness.service.wait("work")


# ------------------------------------------------ notes a person changed


async def test_a_note_edited_outside_palaia_counts_as_a_persons(
    engine: VaultEngine, store: ConsolidationStore
) -> None:
    await _seed_pair(engine)
    # Edited in an editor: not yet committed when the run starts.
    path = engine.root / "notes/Alpha.md"
    path.write_text(path.read_text() + "- [fact] typed in an editor\n")

    def decide(request: SessionRequest) -> dict[str, Any]:
        return _plan(
            {
                "op": "append",
                "target": permalink_of(request, "Alpha"),
                "text": "- [fact] team blue",
                "reason": "from the copy",
            }
        )

    harness = _make(engine, store, decide, PAIR)
    harness.service.update_settings(
        "work", ConsolidationSettings(mode="auto", include_human_notes=False)
    )
    run = await harness.service.run("work", "manual")

    assert run.changes == [], run
    assert "team blue" not in (await engine.read_note("notes/alpha")).body


# ------------------------------------------- proposals with several steps


async def test_a_two_step_merge_proposal_carries_everything_to_the_last_note(
    engine: VaultEngine, store: ConsolidationStore
) -> None:
    await engine.write_note("notes/A.md", body="- [fact] only in a\n")
    await engine.write_note("notes/B.md", body="- [fact] only in b\n")
    await engine.write_note("notes/C.md", body="- [fact] only in c\n")
    pairs = {"A": ["notes/b", "notes/c"]}

    def decide(request: SessionRequest) -> dict[str, Any]:
        return _plan(
            {"op": "merge", "source": "notes/a", "target": "notes/b", "reason": "same"},
            {"op": "merge", "source": "notes/b", "target": "notes/c", "reason": "same"},
        )

    harness = _make(engine, store, decide, pairs)
    harness.service.update_settings("work", ConsolidationSettings(mode="suggest"))
    run = await harness.service.run("work", "manual")
    assert run.counts.proposals == 1, run
    proposal_path = next(path for path in engine.catalog if path.startswith("review/"))
    await _approve(engine, proposal_path)

    result = await ProposalApplier(engine).apply(await engine.read_note(proposal_path))

    assert result.status == "applied", result
    final = (await engine.read_note("notes/c")).body
    assert "only in a" in final and "only in b" in final and "only in c" in final


# -------------------------------------------------------------- run size


async def test_a_run_judges_no_more_groups_than_its_cap(
    engine: VaultEngine, store: ConsolidationStore, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr("palaia_hub.consolidation.service.GROUPS_PER_RUN", 1)
    pairs: dict[str, str] = {}
    for number in range(3):
        await engine.write_note(f"notes/N{number}.md", body=f"- [fact] n{number}\n")
        await engine.write_note(f"imported/M{number}.md", body=f"- [fact] m{number}\n")
        pairs[f"N{number}"] = f"imported/m{number}"
        pairs[f"M{number}"] = f"notes/n{number}"
    harness = _make(engine, store, lambda _r: {"action": "leave", "reason": "fine"}, pairs)
    harness.service.update_settings(
        "work", ConsolidationSettings(mode="auto", max_changes_per_run=1)
    )

    await harness.service.run("work", "manual")

    assert len(harness.runner.requests) == 1
    # The rest waits for the next run, which judges the next group.
    await harness.service.run("work", "manual")
    assert len(harness.runner.requests) == 2


# ------------------------------------------------------------------ links


async def test_a_move_that_would_break_a_written_link_is_refused(
    engine: VaultEngine, store: ConsolidationStore
) -> None:
    await engine.write_note("imported/team/A.md", body="- [fact] a\n")
    await engine.write_note("notes/B.md", body="- [fact] a\n- [fact] b\n")
    await engine.write_note("notes/Index.md", body="See [[team/A]] for details.\n")
    pairs = {"A": "notes/b", "B": "imported/team/a"}

    def decide(request: SessionRequest) -> dict[str, Any]:
        return _plan(
            {"op": "move", "target": "imported/team/a", "folder": "people", "reason": "file it"}
        )

    harness = _make(engine, store, decide, pairs)
    harness.service.update_settings("work", ConsolidationSettings(mode="auto"))
    run = await harness.service.run("work", "manual")

    assert run.changes == [], run
    assert engine.resolve("team/A").permalink == "imported/team/a"


# ------------------------------------------------------- a memory reborn


async def test_a_new_memory_of_an_old_name_starts_unanswered(
    engine: VaultEngine, store: ConsolidationStore
) -> None:
    harness = _make(engine, store, lambda _r: {"action": "leave"}, {})
    harness.service.update_settings("work", ConsolidationSettings(mode="auto"))

    harness.service.forget("work")

    assert harness.service.settings("work").mode == "unset"


# ---------------------------- second review: origin and journal numbering


def _git(engine: VaultEngine, *args: str) -> None:
    subprocess.run(
        ["git", "-c", "user.name=Someone", "-c", "user.email=someone@example.org", *args],
        cwd=engine.root,
        check=True,
        capture_output=True,
    )


def _append_from_copy(request: SessionRequest) -> dict[str, Any]:
    return _plan(
        {
            "op": "append",
            "target": permalink_of(request, "Alpha"),
            "text": "- [fact] team blue",
            "reason": "from the copy",
        }
    )


async def test_a_note_a_person_committed_with_plain_git_counts_as_a_persons(
    engine: VaultEngine, store: ConsolidationStore
) -> None:
    await _seed_pair(engine)
    # A synced vault: the person edits and commits with git, no palaia trailer.
    path = engine.root / "notes/Alpha.md"
    path.write_text(path.read_text() + "- [fact] typed and committed by hand\n")
    _git(engine, "commit", "-qam", "my notes")
    await engine.refresh()

    harness = _make(engine, store, _append_from_copy, PAIR)
    harness.service.update_settings(
        "work", ConsolidationSettings(mode="auto", include_human_notes=False)
    )
    run = await harness.service.run("work", "manual")

    assert run.changes == [], run
    assert "team blue" not in (await engine.read_note("notes/alpha")).body


async def test_a_run_whose_outside_edits_cannot_be_recorded_changes_nothing(
    engine: VaultEngine, store: ConsolidationStore, monkeypatch: pytest.MonkeyPatch
) -> None:
    await _seed_pair(engine)
    path = engine.root / "notes/Alpha.md"
    path.write_text(path.read_text() + "- [fact] typed in an editor\n")

    async def broken() -> str | None:
        raise VaultError("git is locked")

    monkeypatch.setattr(engine, "commit_external_changes", broken)
    harness = _make(engine, store, _append_from_copy, PAIR)
    harness.service.update_settings(
        "work", ConsolidationSettings(mode="auto", include_human_notes=False)
    )
    run = await harness.service.run("work", "manual")

    assert run.changes == [], run
    assert "team blue" not in path.read_text()
    assert harness.runner.requests == []  # deferred: judged once it can be told apart
    assert run.error


async def test_a_group_rolled_back_after_its_journal_entry_does_not_end_the_run(
    engine: VaultEngine, store: ConsolidationStore, monkeypatch: pytest.MonkeyPatch
) -> None:
    pairs: dict[str, str] = {}
    for number in range(2):
        await engine.write_note(f"notes/N{number}.md", body=f"- [fact] n{number}\n")
        await engine.write_note(f"imported/M{number}.md", body=f"- [fact] m{number}\n")
        pairs[f"N{number}"] = f"imported/m{number}"
        pairs[f"M{number}"] = f"notes/n{number}"

    def decide(request: SessionRequest) -> dict[str, Any]:
        number = "0" if "notes/n0" in request.prompt else "1"
        return _plan(
            {
                "op": "append",
                "target": f"notes/n{number}",
                "text": f"- [fact] m{number}",
                "reason": "from the import",
            }
        )

    real_edit = engine.edit_note
    failed: list[bool] = []

    async def fail_once(*args: Any, **kwargs: Any) -> Any:
        if not failed:
            failed.append(True)
            raise VaultError("disk full")
        return await real_edit(*args, **kwargs)

    monkeypatch.setattr(engine, "edit_note", fail_once)
    harness = _make(engine, store, decide, pairs)
    harness.service.update_settings("work", ConsolidationSettings(mode="auto"))
    run = await harness.service.run("work", "manual")

    assert failed
    assert run.state == "finished", run.error
    applied = [c for c in run.changes if not c.undone]
    assert len(applied) == 1, run.changes
    assert len({c.index for c in run.changes}) == len(run.changes)
