"""SPEC-704 runs: queueing, limits, schedules, events, the Telegram fence.

The model is a scripted coroutine (``ScriptedRunner``); everything else in
the run (journal, token, fence, prompt, steps through a fake supervisor)
is the service's own.
"""

from __future__ import annotations

import asyncio
import sqlite3
from datetime import UTC, datetime, timedelta
from pathlib import Path
from zoneinfo import ZoneInfo

import httpx
import pytest
from fastapi import FastAPI

from palaia_hub.agents.api import build_agents_router
from palaia_hub.agents.models import AgentSpec
from palaia_hub.agents.runtime import AskingChat
from palaia_hub.agents.service import MAX_WAITING_RUNS, AgentService
from palaia_hub.agents.store import AgentError, AgentJournal, AgentStore
from palaia_hub.automations.dispatcher import AutomationDispatcher
from palaia_hub.automations.models import AgentAction
from palaia_hub.automations.outbox import AutomationOutbox
from palaia_hub.automations.store import AutomationStore
from palaia_hub.curator.models import SessionResult
from palaia_hub.curator.session import SessionRequest
from palaia_hub.events.schema import Envelope
from palaia_hub.supervisor.policy import JobResult
from palaia_hub.telegram.models import InboundMessage, MessageRefusedError, NotPermittedError

from .conftest import DIGEST, Harness, ScriptedRunner, spec, until

pytestmark = pytest.mark.anyio

TELEGRAM = {
    "tools": {"memory": "watch", "telegram": True},
    "reports_to": {"telegram": [{"bot": "ops", "chat": "-100"}]},
}


# -------------------------------------------------------------- definitions


async def test_create_mounts_a_profile_and_checks_references(harness: Harness) -> None:
    service = harness.service
    with pytest.raises(AgentError, match="no memory 'nope'"):
        await service.create("watcher", spec(tools={"memory": "nope"}))
    with pytest.raises(AgentError, match="not an installed add-on"):
        await service.create("watcher", spec(tools={"memory": "watch", "addons": ["browser"]}))
    assert service.store.list() == []

    await service.create("watcher", spec())
    assert "palaia-agent-watcher" in harness.host.mounted
    with pytest.raises(AgentError, match="already exists"):
        await service.create("watcher", spec())
    assert ("agent.saved", {"agent": "watcher"}) in harness.events


async def test_script_step_images_are_pinned_when_saved(harness: Harness) -> None:
    agent = await harness.service.create(
        "watcher", spec(steps=[{"name": "fetch", "script": "print(1)", "network": True}])
    )
    assert harness.jobs.resolved == ["python:3.13-alpine"]
    assert agent.steps[0].image == f"python:3.13-alpine@{DIGEST}"


async def test_delete_removes_profile_journal_and_step_data(harness: Harness) -> None:
    service = harness.service
    await service.create("watcher", spec(steps=[{"name": "fetch", "script": "print(1)"}]))
    await service.run_now("watcher")
    await until(
        lambda: (
            bool(service.journal.runs("watcher"))
            and not service.view(service.store.require("watcher"))["running"]
        )
    )
    await service.delete("watcher")
    assert harness.host.removed == ["palaia-agent-watcher"]
    assert harness.jobs.removed == ["agent-watcher"]
    assert service.journal.runs("watcher") == []
    assert service.store.get("watcher") is None


# --------------------------------------------------------------------- runs


async def test_a_run_uses_a_short_lived_narrow_token_and_journals(harness: Harness) -> None:
    seen: list[str] = []

    async def model(request: SessionRequest) -> SessionResult:
        assert request.token is not None
        verified = harness.tokens.verify(request.token)
        assert verified is not None
        assert verified.profile == "palaia-agent-watcher"
        assert "hub:admin" not in verified.scopes
        seen.append(request.endpoint)
        return SessionResult(exit_code=0, stdout="nothing new")

    harness.runner.behaviour = model
    service = harness.service
    await service.create("watcher", spec())
    assert await service.run_now("watcher") == "started"
    await until(lambda: [r.outcome for r in service.journal.runs("watcher")] == ["ok"])
    assert seen == ["http://127.0.0.1:8765/mcp/palaia-agent-watcher"]
    # The token is gone after the run.
    token = harness.runner.requests[0].token
    assert token is not None and harness.tokens.verify(token) is None
    run = service.journal.runs("watcher")[0]
    assert run.trigger == "manual" and run.detail == "nothing new"
    events = [e for e, _ in harness.events]
    assert "agent.run.started" in events and "agent.run.finished" in events


async def test_runs_never_overlap_and_later_triggers_collapse(harness: Harness) -> None:
    gate = asyncio.Event()
    running = 0
    most = 0

    async def model(request: SessionRequest) -> SessionResult:
        nonlocal running, most
        running += 1
        most = max(most, running)
        await gate.wait()
        running -= 1
        return SessionResult(exit_code=0)

    harness.runner.behaviour = model
    service = harness.service
    await service.create("watcher", spec())
    assert await service.run_now("watcher") == "started"
    await until(lambda: running == 1)
    assert await service.run_now("watcher") == "queued"
    assert await service.run_now("watcher") == "collapsed"
    assert await service.run_now("watcher") == "collapsed"
    with pytest.raises(AgentError, match="running right now"):
        await service.test("watcher")
    gate.set()
    await until(lambda: len(service.journal.runs("watcher")) == 2)
    await until(lambda: not service.view(service.store.require("watcher"))["running"])
    assert most == 1
    assert len(harness.runner.requests) == 2


async def test_an_automations_order_waits_as_its_own_run_and_is_never_dropped(
    harness: Harness,
) -> None:
    """rc19 review: a second automation order behind a busy run used to be
    "collapsed" into the waiting one, and its text was lost while the
    automation's delivery was marked done."""
    gate = asyncio.Event()

    async def model(request: SessionRequest) -> SessionResult:
        await gate.wait()
        return SessionResult(exit_code=0)

    harness.runner.behaviour = model
    service = harness.service
    await service.create("watcher", spec())
    await service.run_now("watcher")
    await until(lambda: bool(harness.runner.requests))
    assert await service.on_automation("watcher", "first rule", "text one") == "queued"
    assert await service.on_automation("watcher", "second rule", "text two") == "queued"
    gate.set()
    await until(lambda: len(harness.runner.requests) == 3)
    prompts = [r.prompt for r in harness.runner.requests[1:]]
    assert any("text one" in p for p in prompts)
    assert any("text two" in p for p in prompts)


async def test_an_automations_order_waiting_for_its_run_survives_a_restart(
    harness: Harness, tmp_path: Path
) -> None:
    """#1189: the agent queued an automation's order behind a running run
    and the hub restarted before it started; the order runs after the
    restart, and only once."""
    gate = asyncio.Event()

    async def model(request: SessionRequest) -> SessionResult:
        await gate.wait()
        return SessionResult(exit_code=0)

    harness.runner.behaviour = model
    service = harness.service
    await service.create("watcher", spec())
    await service.run_now("watcher")
    await until(lambda: bool(harness.runner.requests))
    assert await service.on_automation("watcher", "nightly rule", "order text") == "queued"
    await service.aclose()  # the hub stops

    runner = ScriptedRunner()
    journal = AgentJournal(tmp_path / "agents" / "journal.sqlite3")
    restarted = AgentService(
        AgentStore(tmp_path / "agents"),
        journal,
        profiles=harness.host,
        runner_factory=runner.factory,
        tokens=harness.tokens,
        local_base_url="http://127.0.0.1:8765",
        agents_home=tmp_path / "agents",
        jobs=harness.jobs,
        hub_model=lambda: harness.hub_model[0],
        clock=harness.clock,
    )
    try:
        await restarted.start()
        await until(lambda: len(runner.requests) == 1)
        assert "order text" in runner.requests[0].prompt
        await until(lambda: not restarted.view(restarted.store.require("watcher"))["running"])
        assert journal.orders() == []
    finally:
        await restarted.aclose()
        journal.close()
    # Started once more, it does not run the order again.
    journal = AgentJournal(tmp_path / "agents" / "journal.sqlite3")
    try:
        assert journal.orders() == []
    finally:
        journal.close()


async def test_an_order_the_agent_did_not_take_is_not_kept(harness: Harness) -> None:
    service = harness.service
    await service.create("watcher", spec(enabled=False))
    assert await service.on_automation("watcher", "rule", "text") == "disabled"
    assert service.journal.orders() == []


async def test_a_switched_off_agent_refuses_an_automations_order(harness: Harness) -> None:
    service = harness.service
    await service.create("watcher", spec(enabled=False))
    assert await service.on_automation("watcher", "rule", "text") == "disabled"


async def test_messages_from_one_chat_merge_into_the_queued_run(harness: Harness) -> None:
    gate = asyncio.Event()

    async def model(request: SessionRequest) -> SessionResult:
        await gate.wait()
        return SessionResult(exit_code=0)

    harness.runner.behaviour = model
    service = harness.service
    await service.create("watcher", spec(**TELEGRAM))
    await service.run_now("watcher")
    await until(lambda: bool(harness.runner.requests))
    first = _message("first question", message_id=1)
    second = _message("second question", message_id=2)
    assert "queued" in await service.on_telegram_message(["watcher"], first)
    assert "collapsed" in await service.on_telegram_message(["watcher"], second)
    gate.set()
    await until(lambda: len(harness.runner.requests) == 2)
    prompt = harness.runner.requests[1].prompt
    assert "first question" in prompt and "second question" in prompt
    assert "reply_to_message_id=2" in prompt


async def test_every_message_of_a_waiting_run_is_refused_when_it_is_dropped(
    harness: Harness,
) -> None:
    """Issue #1437: only the last one stopped saying "Delivered"."""
    gate, service = _blocked(harness), harness.service
    refused = _refusals(service)
    await service.create("watcher", spec(**TELEGRAM))
    await service.run_now("watcher")
    await until(lambda: bool(harness.runner.requests))
    for number in (1, 2, 3):
        await service.on_telegram_message(["watcher"], _message("hi", message_id=number))
    await service.set_enabled("watcher", False)
    gate.set()
    await until(lambda: _idle(service))
    assert refused == [(n, "msg_off", "chat_off") for n in (1, 2, 3)]


@pytest.mark.parametrize("answered", [False, True])
async def test_deleting_an_agent_answers_every_message_it_leaves(
    harness: Harness, answered: bool
) -> None:
    """The one it worked on too, unless the agent answered that already."""
    _blocked(harness)
    service = harness.service
    refused = _refusals(service)
    await service.create("watcher", spec(**TELEGRAM))
    for number in (1, 2, 3):
        await service.on_telegram_message(["watcher"], _message("hi", message_id=number))
        await until(lambda: bool(harness.runner.requests))
    if answered:
        service.fence.sent("palaia-agent-watcher", "ops", "-555")
    await service.delete("watcher")
    left = (2, 3) if answered else (1, 2, 3)
    assert refused == [(n, "msg_no_agent", "chat_off") for n in left]


async def test_an_agent_deleted_before_its_run_began_leaves_nobody_waiting(
    harness: Harness,
) -> None:
    service = harness.service
    refused = _refusals(service)
    await service.create("watcher", spec(**TELEGRAM))
    await service.on_telegram_message(["watcher"], _message("hi", message_id=1))
    await service.delete("watcher")
    assert refused == [(1, "msg_no_agent", "chat_off")]

    await service.create("watcher", spec())
    dry_run = asyncio.create_task(service.test("watcher"))
    await asyncio.sleep(0)  # its run is queued, and has not taken its first step
    await service.delete("watcher")
    with pytest.raises(AgentError):
        await asyncio.wait_for(dry_run, 2)


async def test_a_message_that_arrives_during_the_delete_is_refused(
    harness: Harness, monkeypatch: pytest.MonkeyPatch
) -> None:
    """Also when the agent then stays, because its step data could not go."""
    service = harness.service
    _blocked(harness)
    refused = _refusals(service)
    await service.create("watcher", spec(**TELEGRAM))
    await service.on_telegram_message(["watcher"], _message("hi", message_id=1))
    await until(lambda: bool(harness.runner.requests))

    async def remove(agent: object) -> None:
        with pytest.raises(MessageRefusedError) as told:
            await service.on_telegram_message(["watcher"], _message("hi", message_id=2))
        assert told.value.answer is not None and told.value.answer.key == "chat_off"
        with pytest.raises(AgentError):
            await service.run_now("watcher")
        raise AgentError("the data is in use")

    monkeypatch.setattr(service, "_delete_stopped", remove)
    with pytest.raises(AgentError, match="in use"):
        await service.delete("watcher")
    assert refused == [(1, "msg_stopped", "chat_stopped")]
    await service.on_telegram_message(["watcher"], _message("hi", message_id=3))
    await until(lambda: len(harness.runner.requests) == 2)


async def test_the_runs_per_day_limit_skips_and_says_why(harness: Harness) -> None:
    service = harness.service
    await service.create("watcher", spec(limits={"max_runs_per_day": 1}))
    await service.run_now("watcher")
    await until(
        lambda: (
            len(service.journal.runs("watcher")) == 1
            and service.journal.runs("watcher")[0].outcome == "ok"
        )
    )
    await service.run_now("watcher")
    await until(lambda: len(service.journal.runs("watcher")) == 2)
    skipped = service.journal.runs("watcher")[0]
    assert skipped.outcome == "skipped"
    assert "max_runs_per_day" in skipped.detail
    assert len(harness.runner.requests) == 1
    # The next day it runs again.
    harness.clock.now += timedelta(days=1)
    await until(lambda: not service.view(service.store.require("watcher"))["running"])
    await service.run_now("watcher")
    await until(lambda: len(harness.runner.requests) == 2)


async def test_a_run_past_its_time_is_stopped(
    harness: Harness, monkeypatch: pytest.MonkeyPatch
) -> None:
    import palaia_hub.agents.service as service_module

    monkeypatch.setattr(service_module, "GRACE_SECONDS", -29.8)  # 30s limit → 0.2s

    async def model(request: SessionRequest) -> SessionResult:
        await asyncio.sleep(60)
        return SessionResult(exit_code=0)

    harness.runner.behaviour = model
    service = harness.service
    await service.create("watcher", spec(limits={"max_run_seconds": 30}))
    await service.run_now("watcher")
    await until(
        lambda: (
            bool(service.journal.runs("watcher"))
            and service.journal.runs("watcher")[0].outcome == "timeout"
        )
    )
    token = harness.runner.requests[0].token
    assert token is not None and harness.tokens.verify(token) is None


async def test_a_model_limit_is_journaled_as_limit(harness: Harness) -> None:
    async def model(request: SessionRequest) -> SessionResult:
        return SessionResult(exit_code=1, stderr="the monthly budget is used up", limit_hit=True)

    harness.runner.behaviour = model
    service = harness.service
    await service.create("watcher", spec())
    await service.run_now("watcher")
    await until(
        lambda: (
            bool(service.journal.runs("watcher"))
            and service.journal.runs("watcher")[0].outcome == "limit"
        )
    )


async def test_failures_notify_and_three_in_a_row_make_a_finding(harness: Harness) -> None:
    async def model(request: SessionRequest) -> SessionResult:
        return SessionResult(exit_code=2, stderr="the page could not be read")

    harness.runner.behaviour = model
    service = harness.service
    await service.create("watcher", spec())
    for count in (1, 2, 3):
        await service.run_now("watcher")
        await until(
            lambda c=count: (
                len(service.journal.runs("watcher")) == c  # type: ignore[misc]
                and service.journal.runs("watcher")[0].outcome == "failed"
            )
        )
        await until(lambda: not service.view(service.store.require("watcher"))["running"])
    assert len(harness.notes) == 3
    assert "the page could not be read" in harness.notes[0][1]
    findings = [d for e, d in harness.events if e == "doctor.finding"]
    assert len(findings) == 1
    assert findings[0]["code"] == "agent.failing"
    assert "the page could not be read" in findings[0]["detail"]


async def test_an_agent_keeps_failing_until_a_run_succeeds(
    harness: Harness, tmp_path: Path
) -> None:
    """Issue 1288: read from the journal, so it is still known after a restart."""
    outcome = [2]

    async def model(request: SessionRequest) -> SessionResult:
        return SessionResult(exit_code=outcome[0], stderr="the page could not be read")

    harness.runner.behaviour = model
    service = harness.service
    await service.create("watcher", spec())

    def failing(of: AgentService = service) -> bool:
        return bool(of.view(of.store.require("watcher"))["failing"])

    async def run() -> None:
        before = len(service.journal.runs("watcher"))
        await service.run_now("watcher")
        await until(lambda: len(service.journal.runs("watcher")) > before)
        await until(lambda: not service.view(service.store.require("watcher"))["running"])

    await run()
    await run()
    assert not failing()
    await run()
    assert failing()

    journal = AgentJournal(tmp_path / "agents" / "journal.sqlite3")
    try:
        restarted = AgentService(
            AgentStore(tmp_path / "agents"),
            journal,
            profiles=harness.host,
            runner_factory=harness.runner.factory,
            tokens=harness.tokens,
            local_base_url="http://127.0.0.1:8765",
            agents_home=tmp_path / "agents",
        )
        assert failing(restarted)
    finally:
        journal.close()

    # Switched off, nothing runs, so nothing keeps failing.
    await service.set_enabled("watcher", False)
    assert not failing()
    await service.set_enabled("watcher", True)
    assert failing()

    # A dry run that works is no run that worked.
    outcome[0] = 0
    await service.test("watcher")
    assert failing()
    await run()
    assert not failing()


async def test_script_steps_feed_the_model_as_untrusted_input(harness: Harness) -> None:
    harness.jobs.results = [JobResult(exit_code=0, output="PRICE: 42 EUR")]
    service = harness.service
    await service.create(
        "watcher", spec(steps=[{"name": "fetch", "script": "print('x')", "network": True}])
    )
    await service.run_now("watcher")
    await until(lambda: bool(harness.runner.requests))
    key, job = harness.jobs.specs[0]
    assert key == "agent-watcher"
    assert job.network is True and job.image.endswith(DIGEST)
    prompt = harness.runner.requests[0].prompt
    assert '<untrusted-input source="script step fetch">\nPRICE: 42 EUR' in prompt


async def test_a_failing_step_fails_the_run_without_the_model(harness: Harness) -> None:
    harness.jobs.results = [JobResult(exit_code=1, errors="Traceback: no route to host")]
    service = harness.service
    await service.create("watcher", spec(steps=[{"name": "fetch", "script": "x"}]))
    await service.run_now("watcher")
    await until(
        lambda: (
            bool(service.journal.runs("watcher"))
            and service.journal.runs("watcher")[0].outcome == "failed"
        )
    )
    assert "no route to host" in service.journal.runs("watcher")[0].detail
    assert harness.runner.requests == []


# ---------------------------------------------------------------- schedules


async def test_a_schedule_fires_once_and_missed_slots_only_once(harness: Harness) -> None:
    service = harness.service
    clock = harness.clock
    clock.now = datetime(2026, 3, 2, 6, 0, tzinfo=UTC)
    await service.create("watcher", spec(triggers={"schedule": ["0 * * * *"]}, timezone="UTC"))
    assert await service.tick() == []
    clock.now = datetime(2026, 3, 2, 7, 0, 30, tzinfo=UTC)
    assert await service.tick() == ["watcher"]
    assert await service.tick() == []
    await until(lambda: len(harness.runner.requests) == 1)
    await until(lambda: not service.view(service.store.require("watcher"))["running"])
    # The hub was down for five hours: one catch-up run, not five.
    clock.now = datetime(2026, 3, 2, 12, 10, tzinfo=UTC)
    assert await service.tick() == ["watcher"]
    assert await service.tick() == []
    await until(lambda: len(harness.runner.requests) == 2)
    assert service.next_run(service.store.require("watcher")) == datetime(
        2026, 3, 2, 13, 0, tzinfo=UTC
    )


async def test_switching_on_or_a_new_time_makes_up_for_nothing(harness: Harness) -> None:
    """Issue #1388: it ran at once although the next run was said to be
    tomorrow."""
    service, clock = harness.service, harness.clock
    clock.now = datetime(2026, 3, 2, 1, 0, tzinfo=UTC)
    daily = spec(triggers={"schedule": ["16 2 * * *"]}, timezone="UTC")
    await service.create("watcher", daily)
    await service.set_enabled("watcher", False)
    clock.now = datetime(2026, 3, 2, 2, 17, tzinfo=UTC)
    await service.set_enabled("watcher", True)
    assert await service.tick() == []
    clock.now = datetime(2026, 3, 2, 2, 19, tzinfo=UTC)
    await service.update("watcher", spec(triggers={"schedule": ["18 2 * * *"]}, timezone="UTC"))
    assert await service.tick() == []
    # Another change of the agent does not swallow a run that is due.
    clock.now = datetime(2026, 3, 3, 2, 18, 5, tzinfo=UTC)
    changed = spec(purpose="Other", triggers={"schedule": ["18 2 * * *"]}, timezone="UTC")
    await service.update("watcher", changed)
    assert await service.tick() == ["watcher"]


async def test_a_scheduler_pass_during_a_save_sees_the_new_time_as_new(
    harness: Harness, monkeypatch: pytest.MonkeyPatch
) -> None:
    """Issue #1438: the schedule counted from now only once the profile was
    mounted; a pass before that ran the agent."""
    service, clock = harness.service, harness.clock
    clock.now = datetime(2026, 3, 2, 1, 0, tzinfo=UTC)

    def at(schedule: str) -> AgentSpec:
        return spec(triggers={"schedule": [schedule]}, timezone="UTC")

    await service.create("watcher", at("16 2 * * *"))
    clock.now = datetime(2026, 3, 2, 2, 0, tzinfo=UTC)
    passes: list[list[str]] = []

    async def slow(profile: object, guard: object) -> None:
        passes.append(await service.tick())

    monkeypatch.setattr(harness.host, "upsert", slow)
    await service.update("watcher", at("30 1 * * *"))
    assert passes == [[]]

    async def broken(profile: object, guard: object) -> None:
        raise RuntimeError("no room")

    # A change that is taken back does not swallow what was due before it.
    clock.now = datetime(2026, 3, 3, 1, 31, tzinfo=UTC)
    monkeypatch.setattr(harness.host, "upsert", broken)
    with pytest.raises(AgentError):
        await service.update("watcher", at("0 1 * * *"))
    assert await service.tick() == ["watcher"]


async def test_the_hubs_time_zone_is_read_unless_the_agent_has_its_own(harness: Harness) -> None:
    """Issue #1365: 7:00 on a hub in a container was 7:00 UTC."""
    service, clock = harness.service, harness.clock
    clock.now = datetime(2026, 7, 1, 5, 30, tzinfo=UTC)
    seven = {"schedule": ["0 7 * * *"]}
    await service.create("watcher", spec(triggers=seven))
    await service.create("own", spec(triggers=seven, timezone="UTC"))
    service._hub_zone = lambda: ZoneInfo("Europe/Berlin")
    service.zone_changed()
    # 7:00 in Berlin passed half an hour ago: nothing runs at once for it.
    assert await service.tick() == []
    assert service.next_run(service.store.require("watcher")) == datetime(2026, 7, 2, 5, tzinfo=UTC)
    assert service.next_run(service.store.require("own")) == datetime(2026, 7, 1, 7, tzinfo=UTC)
    clock.now = datetime(2026, 7, 1, 7, 0, 5, tzinfo=UTC)
    assert await service.tick() == ["own"]
    clock.now = datetime(2026, 7, 2, 5, 0, 5, tzinfo=UTC)
    assert await service.tick() == ["watcher"]


async def test_a_disabled_agent_does_not_run_on_its_own(harness: Harness) -> None:
    service = harness.service
    await service.create("watcher", spec(triggers={"schedule": ["* * * * *"]}, enabled=False))
    harness.clock.now += timedelta(minutes=5)
    await service.tick()
    assert service.next_run(service.store.require("watcher")) is None
    await asyncio.sleep(0.05)
    assert harness.runner.requests == []
    # By hand it still runs.
    assert await service.run_now("watcher") == "started"


# ------------------------------------------------------------------- events


def _envelope(
    event: str, data: dict[str, object] | None = None, *, vault: str | None = "watch"
) -> Envelope:
    return Envelope(event=event, data=dict(data or {}), origin="test", vault=vault)


async def test_event_triggers_match_conditions_and_never_loop(harness: Harness) -> None:
    service = harness.service
    await service.create(
        "watcher",
        spec(
            triggers={
                "events": [
                    {
                        "event": "memory.written",
                        "condition": [{"field": "data.folder", "op": "equals", "value": "leads"}],
                    }
                ]
            }
        ),
    )
    service.on_event(_envelope("memory.written", {"folder": "notes"}))
    service.on_event(_envelope("agent.run.finished", {"folder": "leads"}))
    await asyncio.sleep(0.05)
    assert harness.runner.requests == []
    service.on_event(_envelope("memory.written", {"folder": "leads"}))
    await until(lambda: len(harness.runner.requests) == 1)
    assert '<untrusted-input source="event memory.written">' in harness.runner.requests[0].prompt


async def test_a_runs_own_memory_writes_do_not_start_it_again(harness: Harness) -> None:
    service = harness.service

    async def model(request: SessionRequest) -> SessionResult:
        # What the event bridge publishes for the run's write: the run's
        # token named the writer (palaia_hub.auth.attribution).
        service.on_event(_envelope("memory.written", {"folder": "leads", "actor": "agent watcher"}))
        return SessionResult(exit_code=0)

    harness.runner.behaviour = model
    await service.create("watcher", spec(triggers={"events": [{"event": "memory.written"}]}))
    await service.run_now("watcher")
    await until(
        lambda: (
            bool(service.journal.runs("watcher"))
            and service.journal.runs("watcher")[0].outcome == "ok"
        )
    )
    await asyncio.sleep(0.05)
    assert len(harness.runner.requests) == 1


# ----------------------------------------------------------------- telegram


def _message(text: str, *, chat_id: int = -555, message_id: int = 1) -> InboundMessage:
    return InboundMessage.model_validate(
        {
            "bot": "ops",
            "update_id": message_id,
            "message_id": message_id,
            "chat_id": chat_id,
            "chat_type": "supergroup",
            "chat_title": "Team",
            "sender_id": 7,
            "sender_name": "Ada",
            "text": text,
            "date": 1_700_000_000,
        }
    )


async def test_fence_allows_reports_to_and_the_asking_chat_only(harness: Harness) -> None:
    service = harness.service
    fence = service.fence
    profile = "palaia-agent-watcher"
    checks: dict[str, object] = {}

    async def model(request: SessionRequest) -> SessionResult:
        for name, chat in (("reports_to", "-100"), ("asking", "-555"), ("other", "-999")):
            try:
                fence.check(profile, "ops", chat)
                checks[name] = "allowed"
            except NotPermittedError as exc:
                checks[name] = str(exc)
        try:
            fence.check(profile, "otherbot", "-100")
            checks["other bot"] = "allowed"
        except NotPermittedError as exc:
            checks["other bot"] = str(exc)
        return SessionResult(exit_code=0)

    harness.runner.behaviour = model
    await service.create("watcher", spec(**TELEGRAM))
    # Outside a run: nothing at all.
    with pytest.raises(NotPermittedError, match="not running"):
        fence.check(profile, "ops", "-100")
    await service.on_telegram_message(["watcher"], _message("hi"))
    await until(lambda: len(checks) == 4)
    assert checks["reports_to"] == "allowed"
    assert checks["asking"] == "allowed"
    assert "may send only to its reports_to chats" in str(checks["other"])
    assert "may send only" in str(checks["other bot"])
    # Not an agent profile: the fence does not decide for it.
    assert fence.covers(profile) and not fence.covers("default")


async def test_the_daily_cap_stops_proactive_messages_not_answers(harness: Harness) -> None:
    service = harness.service
    fence = service.fence
    profile = "palaia-agent-watcher"
    outcomes: list[str] = []

    async def model(request: SessionRequest) -> SessionResult:
        for chat in ("-100", "-100", "-100", "-555"):
            try:
                fence.reserve(profile, "ops", chat)
                fence.sent(profile, "ops", chat)
                outcomes.append(f"sent {chat}")
            except NotPermittedError as exc:
                outcomes.append(f"refused {chat}: {exc}")
        return SessionResult(exit_code=0)

    harness.runner.behaviour = model
    await service.create("watcher", spec(**TELEGRAM, limits={"max_proactive_messages_per_day": 2}))
    await service.on_telegram_message(["watcher"], _message("status?"))
    await until(lambda: len(outcomes) == 4)
    assert outcomes[:2] == ["sent -100", "sent -100"]
    assert outcomes[2].startswith("refused -100") and "max_proactive" in outcomes[2]
    # Answering the chat that asked is not proactive and not capped.
    assert outcomes[3] == "sent -555"
    await until(
        lambda: (
            bool(service.journal.runs("watcher"))
            and service.journal.runs("watcher")[0].outcome == "ok"
        )
    )
    run = service.journal.runs("watcher")[0]
    assert run.messages_sent == 3 and run.proactive_messages == 2


async def test_several_agents_in_one_chat_are_addressed_by_name(harness: Harness) -> None:
    service = harness.service
    await service.create("watcher", spec(**TELEGRAM))
    await service.create("digest", spec(**TELEGRAM))
    with pytest.raises(MessageRefusedError, match="@watcher, @digest"):
        await service.on_telegram_message(["watcher", "digest"], _message("hello all"))
    assert harness.runner.requests == []
    await service.on_telegram_message(["watcher", "digest"], _message("@Digest what's new?"))
    await until(lambda: len(harness.runner.requests) == 1)
    assert harness.runner.agents == ["digest"]


async def test_a_message_no_run_will_answer_is_refused_with_its_reason(harness: Harness) -> None:
    """Issue #1387: off, deleted or out of runs used to look delivered."""
    service = harness.service
    with pytest.raises(MessageRefusedError, match="does not exist any more"):
        await service.on_telegram_message(["watcher"], _message("hi"))
    await service.create("watcher", spec(**TELEGRAM, limits={"max_runs_per_day": 1}))
    await service.on_telegram_message(["watcher"], _message("hi"))
    await until(lambda: len(harness.runner.requests) == 1)
    for _ in range(2):
        with pytest.raises(MessageRefusedError, match="limit of 1 runs") as refused:
            await service.on_telegram_message(["watcher"], _message("hi again"))
        assert "tomorrow" in str(refused.value.answer)
    # Told once a day, not at every message.
    assert [str(title) for title, _ in harness.notes] == ["Agent watcher skipped a run"]
    await service.set_enabled("watcher", False)
    with pytest.raises(MessageRefusedError, match="is off"):
        await service.on_telegram_message(["watcher"], _message("hi"))


async def test_an_agent_something_still_uses_is_not_deleted(harness: Harness) -> None:
    """Issue #1392: a deleted agent left rules behind that lead nowhere."""
    users = ["Telegram rule ops/-100"]
    app = FastAPI()
    app.include_router(build_agents_router(harness.service, users_of=lambda name: users))
    await harness.service.create("watcher", spec())
    async with httpx.AsyncClient(
        transport=httpx.ASGITransport(app=app), base_url="http://hub"
    ) as client:
        refused = await client.delete("/api/agents/watcher")
        assert refused.status_code == 409 and users[0] in refused.json()["detail"]
        assert harness.service.exists("watcher")
        users.clear()
        assert (await client.delete("/api/agents/watcher")).status_code == 204
    assert not harness.service.exists("watcher")


async def test_a_dry_run_keeps_its_messages_for_the_caller(harness: Harness) -> None:
    service = harness.service

    async def model(request: SessionRequest) -> SessionResult:
        run = service.runs.get("palaia-agent-watcher")
        assert run is not None and run.test
        run.kept_messages.append({"bot": "ops", "chat": "-100", "text": "would say this"})
        return SessionResult(exit_code=0, stdout="tested")

    harness.runner.behaviour = model
    await service.create("watcher", spec(**TELEGRAM))
    outcome = await service.test("watcher", "pretend the page changed")
    assert outcome.run.test is True and outcome.run.outcome == "ok"
    assert outcome.messages == [{"bot": "ops", "chat": "-100", "text": "would say this"}]
    assert "pretend the page changed" in harness.runner.requests[0].prompt
    assert "dry run" in harness.runner.requests[0].prompt.lower()
    # A dry run costs what a run costs: it uses up one of the day's runs.
    assert service.journal.runs_on("watcher", "2026-03-02") == 1


async def test_asking_chat_is_part_of_the_run_context(harness: Harness) -> None:
    service = harness.service
    contexts: list[AskingChat | None] = []

    async def model(request: SessionRequest) -> SessionResult:
        run = service.runs.get("palaia-agent-watcher")
        contexts.append(run.asking if run else None)
        return SessionResult(exit_code=0)

    harness.runner.behaviour = model
    await service.create("watcher", spec(**TELEGRAM))
    await service.on_telegram_message(["watcher"], _message("hi", message_id=9))
    await until(lambda: bool(contexts))
    assert contexts == [AskingChat(bot="ops", chat="-555", message_id=9)]


# ------------------------------------------- automations' orders (#1260)


def _reopened(harness: Harness, tmp_path: Path) -> tuple[AgentService, ScriptedRunner]:
    """The hub's agents after a restart, on the same files."""
    runner = ScriptedRunner()
    return (
        AgentService(
            AgentStore(tmp_path / "agents"),
            AgentJournal(tmp_path / "agents" / "journal.sqlite3"),
            profiles=harness.host,
            runner_factory=runner.factory,
            tokens=harness.tokens,
            local_base_url="http://127.0.0.1:8765",
            agents_home=tmp_path / "agents",
            jobs=harness.jobs,
            hub_model=lambda: harness.hub_model[0],
            clock=harness.clock,
        ),
        runner,
    )


def _blocked(harness: Harness) -> asyncio.Event:
    gate = asyncio.Event()

    async def model(request: SessionRequest) -> SessionResult:
        await gate.wait()
        return SessionResult(exit_code=0)

    harness.runner.behaviour = model
    return gate


def _refusals(service: AgentService) -> list[tuple[int, str, str]]:
    """Which message is refused, what the owner reads, what its sender is told."""
    refused: list[tuple[int, str, str]] = []
    service.message_refused = lambda message, reason, answer: refused.append(
        (message.message_id, reason.key, answer.key)
    )
    return refused


def _idle(service: AgentService) -> bool:
    return not service.view(service.store.require("watcher"))["running"]


async def test_an_order_delivered_again_after_a_crash_runs_once(
    harness: Harness, tmp_path: Path
) -> None:
    """#1260 item 1: the hub stopped after the order was kept and before the
    automations' outbox noted it as delivered. The journal restores the order
    and the outbox delivers it again: one run, also when the redelivery comes
    after that run ended."""
    outbox = AutomationOutbox(tmp_path / "outbox.sqlite3")
    rules = AutomationStore(tmp_path / "automations")
    service = harness.service
    _blocked(harness)
    await service.create("watcher", spec())
    await service.run_now("watcher")
    await until(lambda: bool(harness.runner.requests))
    rules.create(
        name="nightly", trigger_event="inbox.captured", action=AgentAction(agent="watcher")
    )
    crashed = AutomationDispatcher(rules, outbox, agents=service)

    def stop(row_id: int) -> None:
        raise asyncio.CancelledError

    outbox.mark_delivered = stop  # type: ignore[method-assign]
    crashed.on_event(Envelope(event="inbox.captured", data={"title": "Hi"}, origin="test"))
    with pytest.raises(asyncio.CancelledError):
        await crashed.deliver_due()
    await service.aclose()
    outbox.close()

    restarted, runner = _reopened(harness, tmp_path)
    outbox = AutomationOutbox(tmp_path / "outbox.sqlite3")
    try:
        await restarted.start()
        await until(lambda: len(runner.requests) == 1)
        await until(lambda: _idle(restarted))
        outbox.recover_interrupted()
        await AutomationDispatcher(rules, outbox, agents=restarted).deliver_due()
        assert [row.status for row in outbox.all_rows()] == ["delivered"]
        await until(lambda: _idle(restarted))
        assert len(runner.requests) == 1
    finally:
        await restarted.aclose()
        restarted.journal.close()
        outbox.close()


@pytest.mark.parametrize("since", ["31 days", "agent recreated", "agent deleted"])
async def test_an_order_taken_long_ago_is_not_taken_again(harness: Harness, since: str) -> None:
    """rc24 review, M10: the outbox still holds the delivery, because the hub
    was off for more than 30 days or the agent changed meanwhile. The receipt
    went after 30 days and with the agent, and the order ran a second time."""
    service = harness.service
    await service.create("watcher", spec())
    assert await service.on_automation("watcher", "rule", "text", delivery="d1") == "started"
    await until(lambda: len(harness.runner.requests) == 1 and _idle(service))
    if since == "31 days":
        service.journal._conn.execute(
            "UPDATE taken_deliveries SET at = ?",
            ((datetime.now(UTC) - timedelta(days=31)).isoformat(),),
        )
        service.journal._conn.commit()
    else:
        await service.delete("watcher")
        if since == "agent recreated":
            await service.create("watcher", spec())
    assert await service.on_automation("watcher", "rule", "text", delivery="d1") == "queued"
    if since != "agent deleted":
        await until(lambda: _idle(service))
    assert len(harness.runner.requests) == 1


async def test_the_receipts_of_orders_nothing_can_send_again_are_cleaned_up(
    harness: Harness,
) -> None:
    service = harness.service
    await service.create("watcher", spec())
    for delivery in ("open", "settled"):
        await service.on_automation("watcher", "rule", "text", delivery=delivery)
    journal = service.journal
    journal._conn.execute("UPDATE taken_deliveries SET at = '2020-01-01T00:00:00Z'")
    journal._conn.commit()
    await service.on_automation("watcher", "rule", "text", delivery="recent")
    assert await service.forget_deliveries({"open"}) == 1
    assert [journal.is_taken(d) for d in ("open", "settled", "recent")] == [True, False, True]


async def test_an_order_refused_once_is_taken_when_it_comes_again(harness: Harness) -> None:
    """Only a taken order counts as taken: the automation offers a refused
    one again under the same id."""
    service = harness.service
    await service.create("watcher", spec(enabled=False))
    assert await service.on_automation("watcher", "rule", "text", delivery="d1") == "disabled"
    await service.set_enabled("watcher", True)
    assert await service.on_automation("watcher", "rule", "text", delivery="d1") == "started"
    await until(lambda: len(harness.runner.requests) == 1)


async def test_an_order_is_in_the_journal_until_its_run_is(
    harness: Harness, monkeypatch: pytest.MonkeyPatch
) -> None:
    """#1260 item 2: whatever moment the hub stops at, the journal holds the
    order or its run. Looked at from outside at every commit."""
    service = harness.service
    await service.create("watcher", spec())
    seen: list[tuple[int, int]] = []
    other = sqlite3.connect(service.journal.path)

    def look(statement: str) -> None:
        orders = other.execute("SELECT COUNT(*) FROM orders").fetchone()[0]
        runs = other.execute("SELECT COUNT(*) FROM runs").fetchone()[0]
        seen.append((orders, runs))

    try:
        assert await service.on_automation("watcher", "rule", "text") == "started"
        service.journal._conn.set_trace_callback(look)
        await until(lambda: _idle(service))
    finally:
        service.journal._conn.set_trace_callback(None)
        other.close()
    assert (1, 0) in seen and (0, 1) in seen
    assert (0, 0) not in seen


async def test_orders_that_find_the_queue_full_after_a_restart_still_run(
    harness: Harness, tmp_path: Path
) -> None:
    """#1260 item 3: eleven orders were taken; after the restart a message
    takes the running slot first, ten orders fill the queue and the eleventh
    was deleted."""
    service = harness.service
    _blocked(harness)
    await service.create("watcher", spec(limits={"max_runs_per_day": 50}))
    for n in range(MAX_WAITING_RUNS + 1):
        assert await service.on_automation("watcher", "rule", f"order-{n:02d}") in (
            "started",
            "queued",
        )
    await service.aclose()  # before the first one's run started

    restarted, runner = _reopened(harness, tmp_path)
    gate = asyncio.Event()

    async def model(request: SessionRequest) -> SessionResult:
        await gate.wait()
        return SessionResult(exit_code=0)

    runner.behaviour = model
    try:
        assert len(restarted.journal.orders()) == MAX_WAITING_RUNS + 1
        await restarted._mount(restarted.store.require("watcher"))
        await restarted.on_telegram_message(["watcher"], _message("hello", message_id=1))
        await restarted.start()
        assert len(restarted.journal.orders()) == MAX_WAITING_RUNS + 1
        gate.set()
        await until(lambda: len(runner.requests) == MAX_WAITING_RUNS + 2)
        await until(lambda: _idle(restarted))
        prompts = [r.prompt for r in runner.requests]
        for n in range(MAX_WAITING_RUNS + 1):
            assert sum(f"order-{n:02d}" in p for p in prompts) == 1
        assert restarted.journal.orders() == []
    finally:
        await restarted.aclose()
        restarted.journal.close()


async def test_switching_an_agent_off_drops_the_orders_without_room_too(
    harness: Harness,
) -> None:
    service = harness.service
    gate = _blocked(harness)
    await service.create("watcher", spec())
    await service.run_now("watcher")
    await until(lambda: bool(harness.runner.requests))
    assert await service.on_automation("watcher", "rule", "one") == "queued"
    service.journal.add_order("watcher", "rule", "two")  # kept, no room in the queue
    await service.set_enabled("watcher", False)
    assert service.journal.orders() == []
    gate.set()
    await until(lambda: _idle(service))
    assert len(harness.runner.requests) == 1


def test_a_journal_from_rc23_keeps_its_orders(tmp_path: Path) -> None:
    path = tmp_path / "journal.sqlite3"
    old = sqlite3.connect(path)
    old.execute(
        "CREATE TABLE orders (id INTEGER PRIMARY KEY AUTOINCREMENT, agent TEXT NOT NULL, "
        "automation TEXT NOT NULL, text TEXT NOT NULL, created_at TEXT NOT NULL)"
    )
    old.execute("INSERT INTO orders VALUES (1, 'watcher', 'rule', 'kept', '2026-12-24T10:00:00Z')")
    old.commit()
    old.close()
    journal = AgentJournal(path)
    try:
        assert [o.text for o in journal.orders()] == ["kept"]
        assert journal.add_order("watcher", "rule", "new", "d1") == 2
        assert journal.add_order("watcher", "rule", "new", "d1") is None
    finally:
        journal.close()
