"""What a run tells the person: how far it got, what it left and why, in
their language, and what a later version of the instructions looks at again."""

from __future__ import annotations

import sqlite3
from typing import Any

import pytest
from consolidation_support import Harness, make_service, permalink_of
from fastapi import FastAPI
from fastapi.testclient import TestClient

from palaia_hub.consolidation import service as service_module
from palaia_hub.consolidation.api import build_consolidation_router
from palaia_hub.consolidation.models import ConsolidationSettings
from palaia_hub.consolidation.store import ConsolidationStore
from palaia_hub.curator.session import SessionRequest
from palaia_hub.i18n import use_locale
from palaia_hub.vault import VaultEngine

pytestmark = pytest.mark.anyio

LEAVE = {"action": "leave", "reason": "Zwei verschiedene Kunden."}


async def _imported(engine: VaultEngine, count: int) -> None:
    for number in range(count):
        await engine.write_note(f"imported/N{number}.md", body=f"- [fact] n{number}\n")


def _harness(
    engine: VaultEngine, store: ConsolidationStore, decide: Any, **settings: Any
) -> Harness:
    harness = make_service(engine, store, decide)
    harness.service.update_settings(
        "work", ConsolidationSettings(**{"mode": "suggest", **settings})
    )
    return harness


async def test_leaving_groups_does_not_use_up_the_changes_of_a_run(
    engine: VaultEngine, store: ConsolidationStore
) -> None:
    await _imported(engine, 4)
    harness = _harness(engine, store, lambda _r: LEAVE, max_changes_per_run=1)

    run = await harness.service.run("work", "manual")

    assert (run.found, run.judged, run.counts.left) == (4, 4, 4)


async def test_a_run_says_how_many_groups_still_wait(
    engine: VaultEngine, store: ConsolidationStore, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr(service_module, "GROUPS_PER_RUN", 2)
    await _imported(engine, 5)
    harness = _harness(engine, store, lambda _r: LEAVE, max_changes_per_run=1)

    first = await harness.service.run("work", "manual")
    second = await harness.service.run("work", "manual")

    assert (first.found, first.judged) == (5, 2)
    assert (second.found, second.judged) == (3, 2)


async def test_a_run_going_on_says_how_far_it_is(
    engine: VaultEngine, store: ConsolidationStore
) -> None:
    await _imported(engine, 3)
    seen: list[tuple[int, int]] = []

    def decide(_request: SessionRequest) -> dict[str, Any]:
        run = store.runs("work", limit=1)[0]
        seen.append((run.judged, run.found))
        return LEAVE

    await _harness(engine, store, decide).service.run("work", "manual")

    assert seen == [(0, 3), (1, 3), (2, 3)]


async def test_what_a_run_left_is_listed_with_its_reason(
    engine: VaultEngine, store: ConsolidationStore
) -> None:
    await _imported(engine, 2)
    answers: list[Any] = [LEAVE, "no plan at all"]
    harness = _harness(engine, store, lambda _r: answers.pop(0))

    run = await harness.service.run("work", "manual")

    assert [(item.notes[0].title, item.reason, item.rejected) for item in run.left] == [
        ("N0", "Zwei verschiedene Kunden.", False),
        ("N1", "", True),
    ]
    assert (run.counts.left, run.counts.rejected) == (1, 1)


async def test_new_instructions_judge_what_was_left_once_more(
    engine: VaultEngine, store: ConsolidationStore, monkeypatch: pytest.MonkeyPatch
) -> None:
    await _imported(engine, 2)

    def decide(request: SessionRequest) -> dict[str, Any]:
        if "title: N0\n" not in request.prompt:
            return LEAVE
        move = {"op": "move", "target": permalink_of(request, "N0"), "folder": "people"}
        return {"action": "plan", "operations": [{**move, "reason": "a person"}]}

    harness = _harness(engine, store, decide)
    await harness.service.run("work", "manual")
    assert (await harness.service.run("work", "manual")).found == 0

    monkeypatch.setattr(service_module, "PROMPT_VERSION", "next")
    again = await harness.service.run("work", "manual")

    # Only the one it left: the other has its suggestion already.
    assert [item.notes[0].title for item in again.left] == ["N1"]
    assert again.found == 1
    assert (await harness.service.run("work", "manual")).found == 0


async def test_new_instructions_never_suggest_the_same_change_twice(
    engine: VaultEngine, store: ConsolidationStore, monkeypatch: pytest.MonkeyPatch
) -> None:
    """A note can be in a group with a suggestion and in one that was left."""
    await engine.write_note("notes/a.md", body="- [fact] a\n", title="X")
    await engine.write_note(
        "notes/b.md", body="- [fact] b\n", title="X", frontmatter={"aliases": ["Y"]}
    )
    await engine.write_note("notes/c.md", body="- [fact] c\n", title="Y")

    def decide(request: SessionRequest) -> dict[str, Any]:
        if "path=notes/c.md" in request.prompt:
            return LEAVE
        merge = {"op": "merge", "source": "notes/a", "target": "notes/b", "reason": "same"}
        return {"action": "plan", "operations": [merge]}

    harness = _harness(engine, store, decide)
    first = await harness.service.run("work", "manual")
    assert first.counts.proposals == 1 and first.counts.left >= 1

    monkeypatch.setattr(service_module, "PROMPT_VERSION", "next")
    again = await harness.service.run("work", "manual")

    assert again.counts.proposals == 0 and again.counts.left >= 1


async def test_the_dashboard_reads_a_run_in_its_language(
    engine: VaultEngine, store: ConsolidationStore
) -> None:
    await _imported(engine, 1)

    def decide(request: SessionRequest) -> dict[str, Any]:
        harness.service.update_settings("work", ConsolidationSettings(mode="off"))
        move = {"op": "move", "target": permalink_of(request, "N0"), "folder": "people"}
        return {"action": "plan", "operations": [{**move, "reason": "a person"}]}

    await engine.write_note("imported/N9.md", body="- [fact] n9\n")
    harness = _harness(engine, store, decide, mode="auto")
    run = await harness.service.run("work", "manual")
    app = FastAPI()
    app.include_router(build_consolidation_router(harness.service))
    client = TestClient(app)

    def shown() -> dict[str, Any]:
        result: dict[str, Any] = client.get(f"/api/consolidation/runs/{run.id}").json()
        return result

    with use_locale("de"):
        german = shown()
    english = shown()

    assert german["changes"][0]["summary"] == "„N0“ nach people verschoben"
    assert german["error"].startswith("Die Einstellung wurde währenddessen")
    assert english["changes"][0]["summary"] == "Moved “N0” to people"
    assert "switched to off" in english["error"]
    assert "summary_text" not in english["changes"][0] and "error_text" not in english


async def test_the_model_gives_its_reasons_in_the_language_of_the_person(
    engine: VaultEngine, store: ConsolidationStore
) -> None:
    await _imported(engine, 1)
    harness = _harness(engine, store, lambda _r: LEAVE)
    harness.service.speak("work", "de")

    await harness.service.run("work", "manual")

    assert "Write every reason in German." in harness.runner.requests[0].prompt


@pytest.mark.parametrize("undone", [False, True])
async def test_an_earlier_palaia_still_reads_the_journal(
    engine: VaultEngine, store: ConsolidationStore, undone: bool
) -> None:
    """Its records refuse fields they do not know: what is new stays out of
    the JSON it reads."""
    await _imported(engine, 1)

    def decide(request: SessionRequest) -> dict[str, Any]:
        move = {"op": "move", "target": permalink_of(request, "N0"), "folder": "people"}
        return {"action": "plan", "operations": [{**move, "reason": "a person"}]}

    harness = _harness(engine, store, decide, mode="auto")
    run = await harness.service.run("work", "manual")
    if undone:
        await harness.service.undo_run(run.id)

    with sqlite3.connect(store.path) as db:
        (data,) = db.execute("SELECT data FROM changes").fetchone()
        (counts,) = db.execute("SELECT counts FROM runs").fetchone()
    assert "summary_text" not in data
    assert store.changes(run.id)[0].summary_text is not None
    assert "judged" not in counts and "found" not in counts
