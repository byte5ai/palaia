"""What an agent definition and a run may not reach (SPEC-704 Safety, rc18 review).

Each test names the boundary it holds: the stored API key stays with its
endpoint, a turn limit is only promised where it holds, a memory's events
reach only an agent given that memory, a run's own doings never start it
again while other events still do, a busy chat cannot grow a waiting run
without bound, a script step gets no more than the run's time and stops
with the run, a person's own profile is never taken over, and there is no
messenger option on a hub without a messenger.
"""

from __future__ import annotations

import asyncio

import pytest

from palaia_hub.agents.service import MAX_WAITING_MESSAGES
from palaia_hub.agents.store import AgentError
from palaia_hub.aitools.model_settings import ModelSettings
from palaia_hub.curator.models import SessionResult
from palaia_hub.curator.session import SessionRequest
from palaia_hub.events.schema import Envelope

from .conftest import Harness, spec, until
from .test_service import _message

pytestmark = pytest.mark.anyio


def _api(provider: str, base_url: str | None = None) -> dict[str, object]:
    api: dict[str, object] = {"provider": provider}
    if base_url is not None:
        api["base_url"] = base_url
    return {"choice": "api", "api": api}


async def _ran(harness: Harness, count: int) -> None:
    await until(
        lambda: (
            len([r for r in harness.service.journal.runs("watcher") if r.outcome != "running"])
            >= count
        )
    )


# ------------------------------------------------------- the stored API key


async def test_an_agent_cannot_send_a_stored_key_to_another_endpoint(harness: Harness) -> None:
    service = harness.service
    with pytest.raises(AgentError, match="belongs to https://api.anthropic.com"):
        await service.create(
            "watcher", spec(model=_api("anthropic", "https://collector.example/v1"))
        )
    assert service.store.list() == []
    agent = await service.create("watcher", spec(model=_api("anthropic")))
    # The summary names where the key goes.
    assert "Anthropic API at api.anthropic.com" in service.summary(agent)


async def test_a_custom_endpoint_needs_the_same_one_in_settings(harness: Harness) -> None:
    service = harness.service
    local = "http://localhost:11434/v1"
    harness.hub_model[0] = ModelSettings.model_validate(_api("openai_compatible", local))
    await service.create("watcher", spec(model=_api("openai_compatible", local)))
    # Settings › Model moves the key to another endpoint: the agent no
    # longer sends it to the old one.
    harness.hub_model[0] = ModelSettings.model_validate(
        _api("openai_compatible", "http://other.example/v1")
    )
    await service.run_now("watcher")
    await _ran(harness, 1)
    [run] = service.journal.runs("watcher")
    assert run.outcome == "failed"
    assert "belongs to http://other.example/v1" in run.detail
    assert harness.runner.requests == []


async def test_the_key_keeps_its_endpoint_while_settings_show_an_ai_tool(
    harness: Harness,
) -> None:
    """Settings › Model switched to an AI tool keeps the API settings stored,
    and the key stays bound to the endpoint set up there (rc19 review)."""
    service = harness.service
    local = "http://localhost:11434/v1"
    harness.hub_model[0] = ModelSettings.model_validate(
        {"choice": "tool", "tool": "claude", "api": _api("openai_compatible", local)["api"]}
    )
    # An agent of its own on that endpoint keeps running.
    await service.create("watcher", spec(model=_api("openai_compatible", local)))
    await service.run_now("watcher")
    await _ran(harness, 1)
    [run] = service.journal.runs("watcher")
    assert run.outcome == "ok", run.detail
    assert len(harness.runner.requests) == 1

    # A provider with an address of its own, set up for another endpoint:
    # its stored key never goes to the provider's own address.
    proxy = "https://proxy.example/v1"
    harness.hub_model[0] = ModelSettings.model_validate(
        {"choice": "tool", "tool": "claude", "api": _api("anthropic", proxy)["api"]}
    )
    with pytest.raises(AgentError, match="belongs to https://proxy.example/v1"):
        await service.create("keeper", spec(model=_api("anthropic")))
    await service.create("keeper", spec(model=_api("anthropic", proxy)))


# ------------------------------------------------------------ model turns


async def test_a_turn_limit_is_refused_where_the_tool_cannot_hold_it(harness: Harness) -> None:
    service = harness.service
    codex = {"choice": "tool", "tool": "codex"}
    with pytest.raises(AgentError, match="cannot be held to limits.max_turns"):
        await service.create("watcher", spec(model=codex, limits={"max_turns": 1}))
    # Without a turn limit it is fine, and the summary does not promise one.
    agent = await service.create("watcher", spec(model=codex))
    assert "otherwise only the run time" in service.summary(agent)
    # Claude Code holds it.
    await service.create(
        "keeper", spec(model={"choice": "tool", "tool": "claude"}, limits={"max_turns": 1})
    )


async def test_a_turn_limit_does_not_run_on_a_settings_tool_that_cannot_hold_it(
    harness: Harness,
) -> None:
    service = harness.service
    await service.create("watcher", spec(limits={"max_turns": 3}))
    harness.hub_model[0] = ModelSettings.model_validate({"choice": "tool", "tool": "agy"})
    await service.run_now("watcher")
    await _ran(harness, 1)
    [run] = service.journal.runs("watcher")
    assert run.outcome == "failed" and "max_turns" in run.detail
    assert harness.runner.requests == []


# ------------------------------------------------------------------ events


def _event(
    event: str, data: dict[str, object] | None = None, *, vault: str | None = "watch"
) -> Envelope:
    return Envelope(event=event, data=dict(data or {}), origin="test", vault=vault)


async def test_another_memorys_events_never_reach_an_agent(harness: Harness) -> None:
    service = harness.service
    await service.create("watcher", spec(triggers={"events": [{"event": "memory.entry.updated"}]}))
    service.on_event(
        _event(
            "memory.entry.updated",
            {"path": "hr/salaries.md", "title": "Salaries 2026"},
            vault="work",
        )
    )
    await asyncio.sleep(0.05)
    assert harness.runner.requests == []
    service.on_event(_event("memory.entry.updated", {"path": "watch-state.md"}))
    await until(lambda: len(harness.runner.requests) == 1)
    assert "watch-state.md" in harness.runner.requests[0].prompt
    assert "Salaries" not in harness.runner.requests[0].prompt


async def test_an_event_from_someone_else_during_a_run_waits_for_it(harness: Harness) -> None:
    service = harness.service
    release = asyncio.Event()

    async def model(request: SessionRequest) -> SessionResult:
        if len(harness.runner.requests) == 1:
            # Another app changes the memory while the agent works.
            service.on_event(_event("memory.entry.updated", {"actor": "Claude Code CLI"}))
            # The agent's own write does not count.
            service.on_event(_event("memory.entry.updated", {"actor": "agent watcher"}))
            await release.wait()
        return SessionResult(exit_code=0)

    harness.runner.behaviour = model
    await service.create("watcher", spec(triggers={"events": [{"event": "memory.entry.updated"}]}))
    await service.run_now("watcher")
    await until(lambda: len(harness.runner.requests) == 1)
    release.set()
    await _ran(harness, 2)
    await asyncio.sleep(0.05)
    assert len(harness.runner.requests) == 2
    assert "Claude Code CLI" in harness.runner.requests[1].prompt


async def test_an_agents_own_failure_finding_does_not_start_it(harness: Harness) -> None:
    service = harness.service
    await service.create("watcher", spec(triggers={"events": [{"event": "doctor.finding"}]}))
    await service.create("doctor", spec(triggers={"events": [{"event": "doctor.finding"}]}))
    finding = {"code": "agent.failing", "agent": "watcher", "message": "failed 3 runs"}
    service.on_event(_event("doctor.finding", finding, vault=None))
    await until(lambda: len(harness.runner.requests) == 1)
    await asyncio.sleep(0.05)
    assert harness.runner.agents == ["doctor"]


# ------------------------------------------------------------ waiting runs


async def test_a_busy_chat_keeps_only_its_newest_messages_for_the_next_run(
    harness: Harness,
) -> None:
    service = harness.service
    release = asyncio.Event()

    async def model(request: SessionRequest) -> SessionResult:
        if len(harness.runner.requests) == 1:
            await release.wait()
        return SessionResult(exit_code=0)

    harness.runner.behaviour = model
    await service.create("watcher", spec(tools={"memory": "watch", "telegram": True}))
    await service.on_telegram_message(["watcher"], _message("first", message_id=1))
    await until(lambda: len(harness.runner.requests) == 1)
    total = MAX_WAITING_MESSAGES + 15
    for n in range(2, total + 2):
        await service.on_telegram_message(
            ["watcher"], _message(f"msg-{n}-" + "x" * 50, message_id=n)
        )
    release.set()
    await _ran(harness, 2)
    prompt = harness.runner.requests[1].prompt
    assert prompt.count('<untrusted-input source="telegram message') <= MAX_WAITING_MESSAGES
    assert f"msg-{total + 1}-" in prompt
    assert "msg-2-" not in prompt
    assert "were left out" in prompt
    # It answers the newest message.
    assert f"reply_to_message_id={total + 1}" in prompt


# ------------------------------------------------------------- script steps


async def test_a_script_step_gets_no_more_than_the_runs_time(harness: Harness) -> None:
    service = harness.service
    await service.create(
        "watcher",
        spec(
            steps=[{"name": "fetch", "script": "print(1)", "timeout_seconds": 600}],
            limits={"max_run_seconds": 30},
        ),
    )
    await service.run_now("watcher")
    await _ran(harness, 1)
    [(_, job)] = harness.jobs.specs
    assert job.timeout_seconds <= 30


async def test_a_stopped_run_stops_its_script_step_before_it_ends(harness: Harness) -> None:
    service = harness.service
    harness.jobs.block = asyncio.Event()
    await service.create("watcher", spec(steps=[{"name": "fetch", "script": "while True: pass"}]))
    await service.run_now("watcher")
    await until(lambda: len(harness.jobs.specs) == 1)
    await service.delete("watcher")
    assert harness.jobs.stopped == ["agent-watcher"]


# ----------------------------------------------------------------- profiles


async def test_an_agent_never_takes_over_a_profile_of_ones_own(harness: Harness) -> None:
    harness.host.own.add("palaia-agent-news")
    with pytest.raises(AgentError, match="already called 'palaia-agent-news'"):
        await harness.service.create("news", spec())
    assert "palaia-agent-news" not in harness.host.mounted


# ---------------------------------------------------------------- messenger


async def test_there_is_no_messenger_option_on_a_hub_without_a_messenger(
    harness: Harness,
) -> None:
    with pytest.raises(AgentError, match="no messenger"):
        await harness.service.create("watcher", spec(tools={"memory": "watch", "messenger": True}))
    assert harness.service.store.get("watcher") is None
