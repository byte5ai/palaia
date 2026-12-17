"""The plan checks (SPEC-702 step 3), as a matrix.

Each bad plan is run through a real ``auto`` run with a scripted model: it
must be rejected and change nothing in the memory.
"""

from __future__ import annotations

from collections.abc import Callable
from typing import Any

import pytest
from consolidation_support import make_service

from palaia_hub.consolidation.models import ConsolidationSettings
from palaia_hub.consolidation.store import ConsolidationStore
from palaia_hub.curator.session import SessionRequest
from palaia_hub.vault import HUMAN, VaultEngine

pytestmark = pytest.mark.anyio

A_BODY = (
    "Alpha facts.\n\n- [fact] alpha is first\n- [source] the handbook\n- depends_on [[Gamma]]\n"
    "- [fact] only alpha knows this\n- [source] alpha's own source\n- owned_by [[Delta]]\n"
)
B_BODY = (
    "Alpha facts.\n\n- [fact] alpha is first\n- [source] the handbook\n- depends_on [[Gamma]]\n"
)


async def _seed(
    engine: VaultEngine, *, b_frontmatter: dict[str, Any] | None = None, b_folder: str = "notes"
) -> None:
    await engine.write_note("notes/Alpha.md", body=A_BODY)
    await engine.write_note(f"{b_folder}/Alpha copy.md", body=B_BODY, frontmatter=b_frontmatter)
    await engine.write_note("notes/Gamma.md", body="Gamma.\n")
    await engine.write_note("notes/Delta.md", body="Delta links [[Alpha]].\n")


async def _similar(title: str, _body: str, _exclude: Any) -> list[tuple[str, float]]:
    twins = {"Alpha": "notes/alpha-copy", "Alpha copy": "notes/alpha"}
    return [(twins[title], 0.97)] if title in twins else []


def _service(engine: VaultEngine, store: ConsolidationStore, decide: Any) -> Any:
    return make_service(engine, store, decide, similar_for=lambda _vault: _similar)


def _plan(*operations: dict[str, Any]) -> Callable[[SessionRequest], dict[str, Any]]:
    def decide(_request: SessionRequest) -> dict[str, Any]:
        return {"action": "plan", "operations": list(operations)}

    return decide


async def _snapshot(engine: VaultEngine) -> dict[str, str]:
    await engine.refresh()
    result: dict[str, str] = {}
    for path in sorted(engine.catalog):
        if path.startswith(("meta/", "review/")):
            continue
        result[path] = (await engine.read_note(path)).text
    return result


CASES: dict[str, dict[str, Any]] = {
    "drops an observation": {
        "ops": [
            {
                "op": "replace_body",
                "target": "notes/alpha",
                "body": A_BODY.replace("- [fact] only alpha knows this\n", ""),
            }
        ],
    },
    "drops a relation": {
        "ops": [
            {
                "op": "replace_body",
                "target": "notes/alpha",
                "body": A_BODY.replace("- owned_by [[Delta]]\n", ""),
            }
        ],
    },
    "drops a source line": {
        "ops": [
            {
                "op": "replace_body",
                "target": "notes/alpha",
                "body": A_BODY.replace("- [source] alpha's own source\n", ""),
            }
        ],
    },
    "breaks a link": {
        # Retitling the copy to "Alpha" would make [[Alpha]] ambiguous.
        "ops": [{"op": "retitle", "target": "notes/alpha-copy", "title": "Alpha"}],
    },
    "deletes": {
        "ops": [{"op": "delete", "target": "notes/alpha-copy"}],
    },
    "touches a note outside the group": {
        "ops": [{"op": "append", "target": "notes/delta", "text": "- [fact] x"}],
    },
    "moves into inbox/": {
        "ops": [{"op": "move", "target": "notes/alpha-copy", "folder": "inbox"}],
    },
    "moves into review/": {
        "ops": [{"op": "move", "target": "notes/alpha-copy", "folder": "review"}],
    },
    "moves into meta/": {
        "ops": [{"op": "move", "target": "notes/alpha-copy", "folder": "meta"}],
    },
    "moves out of the memory": {
        "ops": [{"op": "move", "target": "notes/alpha-copy", "folder": "../elsewhere"}],
    },
    "touches a locked note": {
        "b_frontmatter": {"consolidation": "locked"},
        "ops": [{"op": "merge", "source": "notes/alpha-copy", "target": "notes/alpha"}],
    },
    "touches a retired note again": {
        "ops": [
            {"op": "merge", "source": "notes/alpha-copy", "target": "notes/alpha"},
            {"op": "retitle", "target": "notes/alpha-copy", "title": "Something"},
        ],
    },
}


@pytest.mark.parametrize("case", sorted(CASES))
async def test_a_bad_plan_is_rejected_and_changes_nothing(
    engine: VaultEngine, store: ConsolidationStore, case: str
) -> None:
    spec = CASES[case]
    await _seed(engine, b_frontmatter=spec.get("b_frontmatter"))
    before = await _snapshot(engine)
    harness = _service(engine, store, _plan(*spec["ops"]))
    harness.service.update_settings(
        "work", ConsolidationSettings(mode="auto", **spec.get("settings", {}))
    )

    run = await harness.service.run("work", "manual")

    assert harness.runner.requests, "the group was never judged"
    assert run.counts.rejected >= 1, run
    assert run.changes == [] and store.changes(run.id) == []
    assert await _snapshot(engine) == before


async def test_a_plan_over_the_cap_changes_nothing_and_waits_for_a_run_with_room(
    engine: VaultEngine, store: ConsolidationStore
) -> None:
    # Issue #1095: a plan that only does not fit the run's remaining budget is
    # not wrong. It changes nothing now and is not remembered as rejected, so
    # the next run with room for it judges and applies it.
    await _seed(engine)
    before = await _snapshot(engine)
    harness = _service(
        engine,
        store,
        _plan(
            {"op": "append", "target": "notes/alpha", "text": "- [fact] one"},
            {"op": "append", "target": "notes/alpha", "text": "- [fact] two"},
        ),
    )
    harness.service.update_settings(
        "work", ConsolidationSettings(mode="auto", max_changes_per_run=1)
    )

    run = await harness.service.run("work", "manual")

    assert harness.runner.requests, "the group was never judged"
    assert run.changes == [] and store.changes(run.id) == []
    assert await _snapshot(engine) == before
    assert run.counts.rejected == 0 and run.counts.left == 0, run
    assert store.left_signatures("work") == set()

    harness.service.update_settings("work", ConsolidationSettings(mode="auto"))
    later = await harness.service.run("work", "manual")

    assert len(harness.runner.requests) == 2
    assert later.counts.appended == 2, later
    assert "- [fact] two" in (await engine.read_note("notes/alpha")).body


async def test_reserved_folder_notes_are_never_grouped(
    engine: VaultEngine, store: ConsolidationStore
) -> None:
    await _seed(engine, b_folder="inbox")
    harness = _service(
        engine, store, _plan({"op": "merge", "source": "inbox/alpha-copy", "target": "notes/alpha"})
    )
    harness.service.update_settings("work", ConsolidationSettings(mode="auto"))

    await harness.service.run("work", "manual")

    assert all(
        "inbox/" not in r.prompt.split("--- note")[1]
        for r in harness.runner.requests
        if "--- note" in r.prompt
    )
    assert (await engine.read_note("inbox/alpha-copy")).path == "inbox/Alpha copy.md"


@pytest.mark.parametrize("include_human", [False, True])
async def test_human_edited_notes_are_left_unless_allowed(
    engine: VaultEngine, store: ConsolidationStore, include_human: bool
) -> None:
    await _seed(engine)
    note = await engine.read_note("notes/alpha-copy")
    await engine.edit_note(
        "notes/alpha-copy",
        body=note.body + "- [fact] typed by a person\n",
        expected_checksum=note.checksum,
        attribution=HUMAN,
    )
    before = await _snapshot(engine)
    harness = _service(
        engine, store, _plan({"op": "merge", "source": "notes/alpha-copy", "target": "notes/alpha"})
    )
    harness.service.update_settings(
        "work", ConsolidationSettings(mode="auto", include_human_notes=include_human)
    )

    run = await harness.service.run("work", "manual")

    if include_human:
        assert run.counts.merged == 1
    else:
        assert run.counts.rejected == 1
        assert await _snapshot(engine) == before


async def test_free_text_is_ignored_and_only_the_plan_counts(
    engine: VaultEngine, store: ConsolidationStore
) -> None:
    await _seed(engine)
    before = await _snapshot(engine)
    harness = _service(
        engine,
        store,
        lambda _r: "I merged everything and deleted notes/alpha-copy for you. Done!",
    )
    harness.service.update_settings("work", ConsolidationSettings(mode="auto"))

    run = await harness.service.run("work", "manual")

    assert run.counts.rejected == 1 and run.changes == []
    assert await _snapshot(engine) == before
