"""End to end with a scripted model (SPEC-702 acceptance criteria).

Import-shaped duplicates → an ``auto`` run → merged notes with every fact
present and every link resolving, a journal listing the changes → undo →
the original state. The same fixtures in ``suggest`` mode write proposals
instead, and a run over an unchanged memory makes no model call.
"""

from __future__ import annotations

from typing import Any

import pytest
from consolidation_support import make_service, permalink_of

from palaia_hub.consolidation.candidates import find_candidates
from palaia_hub.consolidation.models import ConsolidationSettings
from palaia_hub.consolidation.service import ConsolidationRefused
from palaia_hub.consolidation.store import ConsolidationStore
from palaia_hub.curator.apply import ProposalApplier
from palaia_hub.curator.session import SessionRequest
from palaia_hub.vault import VaultEngine

pytestmark = pytest.mark.anyio

RATE = (
    "Rate limits of the public API.\n\n"
    "- [limit] 100 requests per minute per key\n"
    "- [source] imported from the old wiki\n"
    "- relates_to [[API Gateway]]\n"
)
RATE_COPY = (
    "Rate limits of the public API.\n\n"
    "- [limit] 100 requests per minute per key\n"
    "- [limit] bursts of 20 are allowed\n"
    "- [source] imported from Notion\n"
)


async def _seed(engine: VaultEngine) -> None:
    await engine.write_note(
        "projects/API Gateway.md", body="The gateway.\n\n- uses [[Rate limits]]\n"
    )
    await engine.write_note("projects/Rate limits.md", body=RATE)
    await engine.write_note(
        "imported/notion/Rate limits (Notion).md",
        body=RATE_COPY,
        frontmatter={"aliases": ["Rate limits notion"]},
    )
    await engine.write_note("notes/Lunch.md", body="- [preference] pizza on Fridays\n")


async def _similar(title: str, body: str, exclude: Any) -> list[tuple[str, float]]:
    """The embedding index, scripted: the two rate-limit notes are near twins."""
    pairs = {
        "Rate limits": "imported/notion/rate-limits-notion",
        "Rate limits (Notion)": "projects/rate-limits",
    }
    return [(pairs[title], 0.95)] if title in pairs else []


def _make(engine: VaultEngine, store: ConsolidationStore, decide: Any) -> Any:
    return make_service(engine, store, decide, similar_for=lambda _vault: _similar)


def _merge_plan(request: SessionRequest) -> dict[str, Any]:
    if "Rate limits (Notion)" not in request.prompt:
        return {"action": "leave", "reason": "nothing to do"}
    return {
        "action": "plan",
        "operations": [
            {
                "op": "merge",
                "source": permalink_of(request, "Rate limits (Notion)"),
                "target": permalink_of(request, "Rate limits"),
                "reason": "the same note, imported twice",
            }
        ],
    }


async def _state(engine: VaultEngine) -> dict[str, tuple[str, str, tuple[str, ...]]]:
    await engine.refresh()
    state: dict[str, tuple[str, str, tuple[str, ...]]] = {}
    for path in sorted(engine.catalog):
        note = await engine.read_note(path)
        if note.path.startswith("meta/"):
            continue
        fm = {k: v for k, v in note.frontmatter.items() if k not in ("modified", "origin")}
        state[note.permalink or path] = (note.path, note.body, tuple(sorted(map(str, fm.items()))))
    return state


async def test_auto_run_merges_journals_and_undo_restores(
    engine: VaultEngine, store: ConsolidationStore
) -> None:
    await _seed(engine)
    before = await _state(engine)
    harness = _make(engine, store, _merge_plan)
    harness.service.update_settings("work", ConsolidationSettings(mode="auto"))

    run = await harness.service.run("work", "manual")

    assert run.state == "finished", run.error
    assert run.counts.merged == 1
    assert "1 merged" in run.summary
    target = await engine.read_note("projects/rate-limits")
    assert "bursts of 20 are allowed" in target.body
    assert "imported from Notion" in target.body
    assert target.body.count("100 requests per minute per key") == 1
    # The duplicate is archived, superseded, never deleted.
    source = await engine.read_note("Rate limits (Notion)")
    assert source.path == "archive/imported/notion/Rate limits (Notion).md"
    assert source.frontmatter["status"] == "superseded"
    assert source.frontmatter["superseded_by"] == target.permalink
    # Links still resolve: by title, by alias, and by the old path.
    assert (await engine.read_note("Rate limits notion")).path == source.path
    assert (await engine.read_note("imported/notion/Rate limits (Notion)")).path == source.path
    assert (await engine.read_note("Rate limits")).path == target.path
    # The journal lists the change with its reason, in the store and the vault.
    stored = store.run(run.id)
    assert stored is not None and [c.op for c in stored.changes] == ["merge"]
    assert stored.changes[0].reason == "the same note, imported twice"
    journal = await engine.read_note(f"meta/consolidation/{run.id}")
    assert "Merged “Rate limits (Notion)” into “Rate limits”" in journal.body
    assert [e for e, _ in harness.events][:1] == ["consolidation.run.started"]
    assert ("consolidation.run.finished") in [e for e, _ in harness.events]

    undone = await harness.service.undo_run(run.id)

    assert all(change.undone for change in undone.changes)
    assert await _state(engine) == before


async def test_suggest_mode_writes_a_proposal_the_curator_can_apply(
    engine: VaultEngine, store: ConsolidationStore
) -> None:
    await _seed(engine)
    before = await _state(engine)
    harness = _make(engine, store, _merge_plan)
    harness.service.update_settings("work", ConsolidationSettings(mode="suggest"))

    run = await harness.service.run("work", "manual")

    assert run.counts.proposals == 1 and run.counts.merged == 0
    after = await _state(engine)
    assert {k: v for k, v in after.items() if not v[0].startswith("review/")} == before
    proposals = [v for v in after.values() if v[0].startswith("review/")]
    assert len(proposals) == 1
    # A person approves it; the curator's deterministic apply carries it out.
    path = proposals[0][0]
    note = await engine.read_note(path)
    await engine.edit_note(
        path, frontmatter={"status": "approved"}, expected_checksum=note.checksum
    )
    report = await ProposalApplier(engine).run_once()
    assert [r.status for r in report.results] == ["applied"], report.results
    source = await engine.read_note("Rate limits (Notion)")
    assert source.path.startswith("archive/")
    assert "bursts of 20" in (await engine.read_note("projects/rate-limits")).body


async def test_unchanged_memory_makes_no_model_call(
    engine: VaultEngine, store: ConsolidationStore
) -> None:
    await _seed(engine)
    harness = _make(engine, store, lambda _r: {"action": "leave", "reason": "fine"})
    harness.service.update_settings("work", ConsolidationSettings(mode="auto"))
    await harness.service.run("work", "schedule")
    calls = len(harness.runner.requests)
    assert calls >= 1

    second = await harness.service.run("work", "schedule")

    assert len(harness.runner.requests) == calls
    assert second.summary == "nothing to do"


async def test_a_left_group_is_asked_again_only_after_a_change(
    engine: VaultEngine, store: ConsolidationStore
) -> None:
    await _seed(engine)
    harness = _make(engine, store, lambda _r: {"action": "leave", "reason": "unsure"})
    harness.service.update_settings("work", ConsolidationSettings(mode="auto"))
    await harness.service.run("work", "manual")
    asked = len(harness.runner.requests)
    note = await engine.read_note("projects/rate-limits")
    await engine.edit_note(
        "projects/rate-limits", body=note.body + "- [limit] new\n", expected_checksum=note.checksum
    )

    await harness.service.run("work", "manual")

    assert len(harness.runner.requests) == asked + 1


@pytest.mark.parametrize("mode", ["unset", "off"])
async def test_unset_and_off_refuse_every_trigger(
    engine: VaultEngine, store: ConsolidationStore, mode: str
) -> None:
    await _seed(engine)
    before = await _state(engine)
    harness = _make(engine, store, _merge_plan)
    if mode == "off":
        harness.service.update_settings(
            "work", ConsolidationSettings(mode="off", after_import=True)
        )
    for trigger in ("manual", "schedule", "import"):
        with pytest.raises(ConsolidationRefused):
            await harness.service.start("work", trigger)  # type: ignore[arg-type]
    assert await harness.service.after_import("work", None) is None
    assert await harness.service.tick() == []
    assert harness.runner.requests == []
    assert await _state(engine) == before


async def test_candidates_find_duplicates_and_imported_notes(
    engine: VaultEngine,
) -> None:
    await _seed(engine)
    scan = await find_candidates(engine, {})
    kinds = {frozenset(n.title for n in g.notes): set(g.kinds) for g in scan.groups}
    assert any("Rate limits (Notion)" in titles for titles in kinds)
