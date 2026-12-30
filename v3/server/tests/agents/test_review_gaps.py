"""The gaps the rc18 reviews left in palaia agents (#1090).

Each test names the gap it closes: a daily cap two sends cannot both pass,
an agent switched off runs nothing that waited, dry runs count, the hub's
API limit holds whatever Settings › Model shows, a damaged spending
journal never leaves an agent running, step data goes with the agent,
script-only agents, a key that never reaches an endpoint it left, events
of one memory or of an agent's own notes, a runner built for the checked
model, a step stopped while its image downloads, and who owns a profile
path when a person and an agent want it at once.
"""

from __future__ import annotations

import asyncio
from pathlib import Path
from typing import Any, cast

import httpx
import pytest
from telegram.conftest import FakeBotApi

from palaia_hub.agents.model import build_runner_factory
from palaia_hub.agents.models import AgentDefinition, AgentSpec
from palaia_hub.agents.store import AgentError, AgentStore
from palaia_hub.aitools.client import HelperClient
from palaia_hub.aitools.model_settings import ModelSettings, api_key_secret_name
from palaia_hub.aitools.runner import ModelSelection, ModelSessionRunner
from palaia_hub.aitools.spending import USAGE_FILE, SpendingLedger
from palaia_hub.curator.models import SessionResult
from palaia_hub.curator.session import SessionRequest
from palaia_hub.events.schema import Envelope
from palaia_hub.supervisor.policy import JobResult, JobSpec
from palaia_hub.telegram.api import TelegramApiError
from palaia_hub.telegram.models import NotPermittedError

from .conftest import Harness, spec, until
from .test_e2e import BASE, REPORT_CHAT, _running_hub, _Scripted, _service

pytestmark = pytest.mark.anyio

PROFILE = "palaia-agent-watcher"


async def _settled(harness: Harness, count: int, name: str = "watcher") -> None:
    service = harness.service
    await until(
        lambda: (
            len([r for r in service.journal.runs(name) if r.outcome != "running"]) >= count
            and not service.view(service.store.require(name))["running"]
        )
    )


# ------------------------------------------------- 1. the daily message cap


async def test_two_sends_at_once_cannot_both_take_the_last_message(tmp_path: Path) -> None:
    async with _running_hub(tmp_path) as (production, api):
        service = _service(production)
        telegram = production.telegram
        assert telegram is not None
        gate = asyncio.Event()
        reached = asyncio.Event()
        plain_send = FakeBotApi.send_message

        async def slow_send(self: FakeBotApi, token: str, **kwargs: Any) -> dict[str, Any]:
            # Telegram takes a while: both sends are "in the air" at once.
            reached.set()
            await gate.wait()
            return await plain_send(self, token, **kwargs)

        api.send_message = slow_send.__get__(api)  # type: ignore[method-assign]
        outcomes: list[str] = []

        async def send() -> None:
            try:
                await telegram.service.send(profile=PROFILE, bot="ops", chat=REPORT_CHAT, text="x")
                outcomes.append("sent")
            except NotPermittedError:
                outcomes.append("refused")

        async def model(request: SessionRequest) -> SessionResult:
            first = asyncio.create_task(send())
            await reached.wait()
            second = asyncio.create_task(send())
            await asyncio.sleep(0.05)
            gate.set()
            await asyncio.gather(first, second)
            return SessionResult(exit_code=0, stdout="done")

        service._runner_factory = lambda agent, model_: _Scripted(model)  # noqa: SLF001
        await service.create(
            "watcher",
            AgentSpec.model_validate(
                {
                    "purpose": "p",
                    "instructions": "i",
                    "tools": {"memory": "watch", "telegram": True},
                    "reports_to": {"telegram": [{"bot": "ops", "chat": REPORT_CHAT}]},
                    "limits": {"max_proactive_messages_per_day": 1},
                }
            ),
        )
        await service.run_now("watcher")
        await until(lambda: len(outcomes) == 2, seconds=20)
        assert sorted(outcomes) == ["refused", "sent"]
        assert len(api.sent) == 1


async def test_a_send_telegram_refused_gives_its_message_back(harness: Harness) -> None:
    service = harness.service
    fence = service.fence
    outcomes: list[str] = []

    async def model(request: SessionRequest) -> SessionResult:
        # What TelegramService.send does around a refused call.
        fence.reserve(PROFILE, "ops", "-100")
        fence.release(PROFILE, "ops", "-100")
        fence.reserve(PROFILE, "ops", "-100")
        fence.sent(PROFILE, "ops", "-100")
        outcomes.append("sent once")
        try:
            fence.reserve(PROFILE, "ops", "-100")
        except NotPermittedError:
            outcomes.append("then capped")
        return SessionResult(exit_code=0)

    harness.runner.behaviour = model
    await service.create(
        "watcher",
        spec(
            tools={"memory": "watch", "telegram": True},
            reports_to={"telegram": [{"bot": "ops", "chat": "-100"}]},
            limits={"max_proactive_messages_per_day": 1},
        ),
    )
    await service.run_now("watcher")
    await _settled(harness, 1)
    assert outcomes == ["sent once", "then capped"]


async def test_the_telegram_service_releases_a_refused_send(tmp_path: Path) -> None:
    async with _running_hub(tmp_path) as (production, api):
        service = _service(production)
        telegram = production.telegram
        assert telegram is not None
        results: list[str] = []

        async def model(request: SessionRequest) -> SessionResult:
            api.fail_with = TelegramApiError("sendMessage", "chat not found", status=400)
            try:
                await telegram.service.send(profile=PROFILE, bot="ops", chat=REPORT_CHAT, text="x")
            except TelegramApiError:
                results.append("refused by Telegram")
            api.fail_with = None
            await telegram.service.send(profile=PROFILE, bot="ops", chat=REPORT_CHAT, text="y")
            results.append("sent")
            return SessionResult(exit_code=0)

        service._runner_factory = lambda agent, model_: _Scripted(model)  # noqa: SLF001
        await service.create(
            "watcher",
            AgentSpec.model_validate(
                {
                    "purpose": "p",
                    "instructions": "i",
                    "tools": {"memory": "watch", "telegram": True},
                    "reports_to": {"telegram": [{"bot": "ops", "chat": REPORT_CHAT}]},
                    "limits": {"max_proactive_messages_per_day": 1},
                }
            ),
        )
        await service.run_now("watcher")
        await until(lambda: len(results) == 2 or bool(service.journal.runs("watcher")), seconds=20)
        await until(lambda: service.journal.runs("watcher")[0].outcome != "running", seconds=20)
        # The refused send did not use up the one message of the day.
        assert results == ["refused by Telegram", "sent"]
        assert [m["text"] for m in api.sent] == ["y"]


# ------------------------------------------- 2. switched off while it waited


async def test_switching_off_drops_waiting_automatic_runs(harness: Harness) -> None:
    gate = asyncio.Event()

    async def model(request: SessionRequest) -> SessionResult:
        await gate.wait()
        return SessionResult(exit_code=0)

    harness.runner.behaviour = model
    service = harness.service
    await service.create("watcher", spec(triggers={"events": [{"event": "memory.note_created"}]}))
    await service.run_now("watcher")
    await until(lambda: len(harness.runner.requests) == 1)
    service.on_event(Envelope(event="memory.note_created", data={}, origin="t", vault="watch"))
    await until(lambda: service.view(service.store.require("watcher"))["queued"] == 1)
    await service.set_enabled("watcher", False)
    assert service.view(service.store.require("watcher"))["queued"] == 0
    gate.set()
    await _settled(harness, 1)
    assert len(harness.runner.requests) == 1
    assert [r.trigger for r in service.journal.runs("watcher")] == ["manual"]


async def test_the_state_is_checked_again_right_before_a_waiting_run(harness: Harness) -> None:
    gate = asyncio.Event()

    async def model(request: SessionRequest) -> SessionResult:
        await gate.wait()
        return SessionResult(exit_code=0)

    harness.runner.behaviour = model
    service = harness.service
    agent = await service.create(
        "watcher", spec(triggers={"events": [{"event": "memory.note_created"}]})
    )
    await service.run_now("watcher")
    await until(lambda: len(harness.runner.requests) == 1)
    service.on_event(Envelope(event="memory.note_created", data={}, origin="t", vault="watch"))
    await until(lambda: service.view(service.store.require("watcher"))["queued"] == 1)
    # Switched off by another way than set_enabled (the store as the
    # dashboard's next save leaves it): the waiting run still never starts.
    service.store.put(agent.model_copy(update={"enabled": False}))
    gate.set()
    await _settled(harness, 1)
    assert len(harness.runner.requests) == 1


# ---------------------------------------------------------- 3. dry runs count


async def test_dry_runs_count_against_the_daily_run_cap(harness: Harness) -> None:
    service = harness.service
    await service.create("watcher", spec(limits={"max_runs_per_day": 1}))
    first = await service.test("watcher")
    assert first.run.outcome == "ok"
    second = await service.test("watcher")
    assert second.run.outcome == "skipped" and second.run.test is True
    assert "max_runs_per_day" in second.run.detail
    assert len(harness.runner.requests) == 1
    # And a real run after a dry run used the day up is skipped too.
    await service.run_now("watcher")
    await until(lambda: len(service.journal.runs("watcher")) == 3)
    assert service.journal.runs("watcher")[0].outcome == "skipped"
    assert len(harness.runner.requests) == 1


# ------------------------------------- 4./a/e. the production runner factory


def _factory_parts(
    tmp_path: Path, hub: dict[str, Any], key_names: list[str]
) -> tuple[ModelSelection, Any]:
    selection = ModelSelection(ModelSettings.model_validate(hub))

    def key_provider(name: str) -> str | None:
        key_names.append(name)
        return None

    factory = build_runner_factory(
        selection=selection,
        client=cast(HelperClient, object()),
        key_provider=key_provider,
        hub_ledger=SpendingLedger(tmp_path / "hub"),
        agents_home=tmp_path / "agents",
        local_base_url="http://127.0.0.1:8765",
        helper_base_url="http://127.0.0.1:8766",
    )
    return selection, factory


def _agent(**fields: Any) -> AgentDefinition:
    return AgentStore(Path("/nonexistent")).build("watcher", spec(**fields), existing=None)


REQUEST = SessionRequest(
    vault="watch",
    capture_id="c",
    prompt="p",
    endpoint="http://127.0.0.1:8765/mcp/x",
    token="plt_run_token_for_the_test",
)


async def test_the_hub_api_limit_holds_while_settings_show_an_ai_tool(tmp_path: Path) -> None:
    asked: list[str] = []
    hub = {
        "choice": "tool",
        "tool": "claude",
        # Stored API settings whose monthly limit is used up (0 allowed).
        "api": {"provider": "anthropic", "monthly_limit_usd": 0.0},
    }
    _selection, factory = _factory_parts(tmp_path, hub, asked)
    agent = _agent(model={"choice": "api", "api": {"provider": "anthropic"}})
    assert agent.model is not None
    result = await factory(agent, agent.model).run(REQUEST)
    assert result.exit_code != 0 and result.limit_hit
    assert "monthly spending limit" in result.stderr
    assert asked == []


async def test_a_custom_endpoint_runs_while_settings_show_an_ai_tool(tmp_path: Path) -> None:
    """The stored API settings stay the key's binding while Settings › Model
    shows an AI tool: the run's call reads the key for its own endpoint."""
    asked: list[str] = []
    api = {"provider": "openai_compatible", "base_url": "http://a/v1", "model": "m"}
    _selection, factory = _factory_parts(
        tmp_path, {"choice": "tool", "tool": "claude", "api": api}, asked
    )
    agent = _agent(model={"choice": "api", "api": api})
    assert agent.model is not None
    result = await factory(agent, agent.model).run(REQUEST)
    assert "belongs to" not in result.stderr
    assert asked == [api_key_secret_name("openai_compatible")]


async def test_a_key_never_goes_to_an_endpoint_it_left_during_the_run(tmp_path: Path) -> None:
    asked: list[str] = []
    old = {
        "choice": "api",
        "api": {"provider": "openai_compatible", "base_url": "http://a/v1", "model": "m"},
    }
    selection, factory = _factory_parts(tmp_path, old, asked)
    agent = _agent(model=old)
    assert agent.model is not None
    runner = factory(agent, agent.model)
    # During a script step the operator moves the stored key to another
    # endpoint; the run's model call still carries the old address.
    selection.update(
        ModelSettings.model_validate(
            {
                "choice": "api",
                "api": {"provider": "openai_compatible", "base_url": "http://b/v1", "model": "m"},
            }
        )
    )
    result = await runner.run(REQUEST)
    assert not result.launched
    assert "belongs to http://b/v1" in result.stderr
    # The key was never even read.
    assert asked == []


async def test_the_runner_is_built_for_the_model_the_run_checked(tmp_path: Path) -> None:
    claude = ModelSettings.model_validate({"choice": "tool", "tool": "claude"})
    selection, factory = _factory_parts(tmp_path, {"choice": "tool", "tool": "codex"}, [])
    runner = factory(_agent(limits={"max_turns": 4}), claude)
    assert isinstance(runner, ModelSessionRunner)
    assert runner.selection.current == claude
    assert selection.current.tool == "codex"


async def test_a_model_switched_during_the_steps_does_not_reach_the_run(harness: Harness) -> None:
    service = harness.service
    jobs = harness.jobs
    gate = asyncio.Event()
    plain_run_job = jobs.run_job

    async def slow_step(key: str, job: JobSpec) -> JobResult:
        await gate.wait()
        return await plain_run_job(key, job)

    jobs.run_job = slow_step  # type: ignore[method-assign]
    await service.create("watcher", spec(steps=[{"name": "fetch", "script": "print(1)"}]))
    await service.run_now("watcher")
    await asyncio.sleep(0.05)
    # Settings › Model switches to Codex while the step runs.
    harness.hub_model[0] = ModelSettings.model_validate({"choice": "tool", "tool": "codex"})
    gate.set()
    await _settled(harness, 1)
    assert [m.tool for m in harness.runner.models] == ["claude"]


# ------------------------------------------------ 5. a damaged spending journal


async def test_a_damaged_spending_journal_never_leaves_the_agent_running(
    harness: Harness, tmp_path: Path
) -> None:
    service = harness.service
    await service.create("watcher", spec())
    ledger = tmp_path / "agents" / "watcher" / USAGE_FILE
    ledger.parent.mkdir(parents=True, exist_ok=True)
    ledger.write_text("{ not json", encoding="utf-8")
    await service.run_now("watcher")
    await _settled(harness, 1)
    assert service.runs.get(PROFILE) is None
    assert service.journal.runs("watcher")[0].outcome == "ok"
    # The next run starts like any other.
    assert await service.run_now("watcher") == "started"
    await _settled(harness, 2)
    assert len(harness.runner.requests) == 2


# ------------------------------------------------------------ 6. step data


async def test_step_data_goes_even_when_the_steps_were_removed_first(harness: Harness) -> None:
    service = harness.service
    await service.create("watcher", spec(steps=[{"name": "fetch", "script": "print(1)"}]))
    await service.run_now("watcher")
    await _settled(harness, 1)
    await service.update("watcher", spec())
    await service.delete("watcher")
    assert harness.jobs.removed == ["agent-watcher"]


async def test_an_agent_without_steps_is_deleted_without_a_supervisor(harness: Harness) -> None:
    service = harness.service

    async def unavailable(key: str) -> None:
        raise RuntimeError("the add-on supervisor is not running")

    harness.jobs.remove_job_data = unavailable  # type: ignore[method-assign]
    await service.create("watcher", spec())
    await service.delete("watcher")
    assert service.store.get("watcher") is None


# --------------------------------------------------------- 7. script-only runs


async def test_a_script_only_agent_runs_its_steps_and_no_model(harness: Harness) -> None:
    service = harness.service
    harness.hub_model[0] = ModelSettings()  # no model chosen at all
    agent = await service.create(
        "watcher",
        spec(mode="script_only", steps=[{"name": "fetch", "script": "print('3 new')"}]),
    )
    assert "Model: none" in service.summary(agent)
    harness.jobs.results = []
    await service.run_now("watcher")
    await _settled(harness, 1)
    [run] = service.journal.runs("watcher")
    assert run.outcome == "ok" and run.detail == "step output"
    assert harness.runner.requests == []


async def test_without_a_chosen_model_starting_an_agent_says_so(harness: Harness) -> None:
    """Issue #1377: "running" was the answer, and the summary named a choice
    nobody had made."""
    service = harness.service
    harness.hub_model[0] = ModelSettings()
    agent = await service.create("watcher", spec())
    assert "none is chosen yet" in service.summary(agent)
    with pytest.raises(AgentError, match="no model is chosen"):
        await service.run_now("watcher")
    with pytest.raises(AgentError, match="no model is chosen"):
        await service.test("watcher")
    assert service.journal.runs("watcher") == []
    harness.hub_model[0] = ModelSettings.model_validate({"choice": "tool", "tool": "claude"})
    assert await service.run_now("watcher") == "started"
    await _settled(harness, 1)


def test_a_script_only_agent_needs_steps_and_takes_no_model() -> None:
    with pytest.raises(ValueError, match="at least one script step"):
        spec(mode="script_only")
    with pytest.raises(ValueError, match="runs no model"):
        spec(
            mode="script_only",
            steps=[{"name": "s", "script": "print(1)"}],
            model={"choice": "tool", "tool": "claude"},
        )


# ------------------------------------------------------------------ events


async def test_a_memory_event_without_its_memory_in_the_envelope_reaches_no_agent(
    harness: Harness,
) -> None:
    service = harness.service
    await service.create(
        "watcher", spec(triggers={"events": [{"event": "backup.vault_remote.pushed"}]})
    )
    # Memory "work"'s push, named only in the data: the agent of "watch"
    # must not learn its repository, branch and commit.
    service.on_event(
        Envelope(
            event="backup.vault_remote.pushed",
            data={"vault": "work", "url": "https://git.example/w", "commit": "abc"},
            origin="backup",
        )
    )
    await asyncio.sleep(0.05)
    assert harness.runner.requests == []
    # With the envelope naming its own memory it does start.
    service.on_event(
        Envelope(
            event="backup.vault_remote.pushed", data={"vault": "watch"}, origin="b", vault="watch"
        )
    )
    await until(lambda: len(harness.runner.requests) == 1)


async def test_the_indexing_of_its_own_notes_never_starts_an_agent(harness: Harness) -> None:
    service = harness.service
    await service.create(
        "watcher", spec(triggers={"events": [{"event": "index.embed_backlog_drained"}]})
    )
    service.on_event(
        Envelope(
            event="index.embed_backlog_drained",
            data={"embedded": 2, "actors": ["agent watcher"], "vault": "watch"},
            origin="index",
            vault="watch",
        )
    )
    await asyncio.sleep(0.05)
    assert harness.runner.requests == []
    # Someone else's notes catching up do start it.
    service.on_event(
        Envelope(
            event="index.embed_backlog_drained",
            data={"embedded": 1, "actors": ["owner"], "vault": "watch"},
            origin="index",
            vault="watch",
        )
    )
    await until(lambda: len(harness.runner.requests) == 1)


# ------------------------------------------------------ stored by a test build


def test_a_stored_messenger_field_of_an_earlier_build_still_loads(tmp_path: Path) -> None:
    (tmp_path / "agents.yaml").write_text(
        "agents:\n"
        "  - name: watcher\n"
        "    purpose: p\n"
        "    instructions: i\n"
        "    tools: {memory: watch, messenger: false}\n"
        "    created_at: '2026-12-01T00:00:00Z'\n"
        "    updated_at: '2026-12-01T00:00:00Z'\n",
        encoding="utf-8",
    )
    agent = AgentStore(tmp_path).require("watcher")
    assert agent.tools.memory == "watch"


# ------------------------------------------- who owns palaia-agent-<name>


async def test_a_person_and_an_agent_taking_one_path_at_once(tmp_path: Path) -> None:
    """The person's new profile waits for the gateway first, the agent's
    second: the person's wins, the agent is refused, and the person's
    profile is not marked as an agent's (no guard, saved to config.yaml)."""
    async with _running_hub(tmp_path) as (production, _api):
        service = _service(production)
        gateway = production.dynamic_gateway
        path = "palaia-agent-news"
        async with httpx.AsyncClient(
            transport=httpx.ASGITransport(app=production.app), base_url=BASE
        ) as http:
            await gateway._lock.acquire()  # noqa: SLF001 - order the two changes
            try:
                person = asyncio.create_task(
                    http.post("/api/gateway/profiles", json={"path": path, "vaults": ["work"]})
                )
                await asyncio.sleep(0.2)
                agent = asyncio.create_task(
                    service.create(
                        "news", AgentSpec.model_validate({"purpose": "p", "instructions": "i"})
                    )
                )
                await asyncio.sleep(0.2)
            finally:
                gateway._lock.release()  # noqa: SLF001
            response = await person
            with pytest.raises(AgentError, match="already called 'palaia-agent-news'"):
                await agent
        assert response.status_code == 200, response.text
        assert not gateway.is_agent_profile(path)
        assert service.store.get("news") is None
        assert path in (tmp_path / "config.yaml").read_text(encoding="utf-8")


async def test_a_new_profile_of_ones_own_cannot_take_an_agents_path(tmp_path: Path) -> None:
    async with _running_hub(tmp_path) as (production, _api):
        service = _service(production)
        await service.create(
            "news", AgentSpec.model_validate({"purpose": "p", "instructions": "i"})
        )
        async with httpx.AsyncClient(
            transport=httpx.ASGITransport(app=production.app), base_url=BASE
        ) as http:
            response = await http.post(
                "/api/gateway/profiles", json={"path": "palaia-agent-news", "vaults": ["work"]}
            )
        assert response.status_code == 400
        assert production.dynamic_gateway.is_agent_profile("palaia-agent-news")
