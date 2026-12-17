"""Shared fakes for the SPEC-704 agent tests.

The service is tested with the parts it talks to replaced by recorders: the
gateway (:class:`FakeProfileHost`), the model (:class:`ScriptedRunner`, a
coroutine standing in for a model session), the add-on supervisor
(:class:`FakeJobs`) and the clock. The token store is the real one. The
end-to-end test (``test_e2e.py``) replaces only the model and Telegram's
Bot API.
"""

from __future__ import annotations

import asyncio
from collections.abc import AsyncIterator, Awaitable, Callable
from dataclasses import dataclass, field
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

import pytest

from palaia_hub.agents.models import AgentDefinition, AgentSpec
from palaia_hub.agents.runtime import RunGuardMiddleware
from palaia_hub.agents.service import AgentService
from palaia_hub.agents.store import AgentJournal, AgentStore
from palaia_hub.aitools.model_settings import ModelSettings
from palaia_hub.auth.store import TokenStore
from palaia_hub.curator.models import SessionResult
from palaia_hub.curator.session import SessionRequest
from palaia_hub.gateway.config import ProfileConfig
from palaia_hub.supervisor.policy import JobResult, JobSpec

DIGEST = "sha256:" + "d" * 64


@pytest.fixture
def anyio_backend() -> str:
    return "asyncio"


@dataclass
class FakeProfileHost:
    vaults: set[str] = field(default_factory=lambda: {"work", "watch"})
    addons: set[str] = field(default_factory=set)
    mounted: dict[str, ProfileConfig] = field(default_factory=dict)
    guards: dict[str, RunGuardMiddleware] = field(default_factory=dict)
    removed: list[str] = field(default_factory=list)
    #: Profiles of the person's own (config.yaml).
    own: set[str] = field(default_factory=set)

    def user_profile_exists(self, path: str) -> bool:
        return path in self.own

    def owns(self, path: str) -> bool:
        return path in self.mounted

    def vault_keys(self) -> set[str]:
        return set(self.vaults)

    def addon_keys(self) -> set[str]:
        return set(self.addons)

    async def upsert(self, profile: ProfileConfig, guard: RunGuardMiddleware) -> None:
        self.mounted[profile.path] = profile
        self.guards[profile.path] = guard

    async def remove(self, path: str) -> None:
        self.mounted.pop(path)
        self.removed.append(path)


#: What a scripted "model" does in one run: given the request, return a result.
Behaviour = Callable[[SessionRequest], Awaitable[SessionResult]]


async def _ok(request: SessionRequest) -> SessionResult:
    return SessionResult(exit_code=0, stdout="done")


@dataclass
class ScriptedRunner:
    """The model seam: every run calls :attr:`behaviour`."""

    behaviour: Behaviour = _ok
    requests: list[SessionRequest] = field(default_factory=list)
    agents: list[str] = field(default_factory=list)

    models: list[ModelSettings] = field(default_factory=list)

    def factory(self, agent: AgentDefinition, model: ModelSettings) -> ScriptedRunner:
        self.agents.append(agent.name)
        self.models.append(model)
        return self

    async def run(self, request: SessionRequest) -> SessionResult:
        self.requests.append(request)
        return await self.behaviour(request)


@dataclass
class FakeJobs:
    """The supervisor's job API: records specs, answers with :attr:`results`."""

    results: list[JobResult] = field(default_factory=list)
    specs: list[tuple[str, JobSpec]] = field(default_factory=list)
    resolved: list[str] = field(default_factory=list)
    removed: list[str] = field(default_factory=list)
    stopped: list[str] = field(default_factory=list)
    #: When set, a step runs until :meth:`stop_job` (a container that would
    #: otherwise keep going).
    block: asyncio.Event | None = None

    async def resolve(self, image: str) -> str:
        self.resolved.append(image)
        return f"{image}@{DIGEST}"

    async def run_job(self, key: str, spec: JobSpec) -> JobResult:
        self.specs.append((key, spec))
        if self.block is not None:
            await self.block.wait()
            return JobResult(exit_code=137, output="", timed_out=False)
        if self.results:
            return self.results.pop(0)
        return JobResult(exit_code=0, output="step output")

    async def remove_job_data(self, key: str) -> None:
        self.removed.append(key)

    async def stop_job(self, key: str, run: str = "") -> None:
        self.stopped.append(key)
        if self.block is not None:
            self.block.set()


class Clock:
    def __init__(self, now: datetime | None = None) -> None:
        self.now = now or datetime(2026, 3, 2, 6, 0, tzinfo=UTC)

    def __call__(self) -> datetime:
        return self.now


@dataclass
class Harness:
    service: AgentService
    host: FakeProfileHost
    runner: ScriptedRunner
    jobs: FakeJobs
    clock: Clock
    tokens: TokenStore
    events: list[tuple[str, dict[str, Any]]]
    notes: list[tuple[str, str]]
    #: What Settings › Model says; tests change ``hub_model[0]``.
    hub_model: list[ModelSettings]


@pytest.fixture
async def harness(tmp_path: Path) -> AsyncIterator[Harness]:
    host = FakeProfileHost()
    runner = ScriptedRunner()
    jobs = FakeJobs()
    clock = Clock()
    tokens = TokenStore(home=tmp_path)
    events: list[tuple[str, dict[str, Any]]] = []
    notes: list[tuple[str, str]] = []
    hub_model = [ModelSettings.model_validate({"choice": "tool", "tool": "claude"})]
    journal = AgentJournal(tmp_path / "agents" / "journal.sqlite3")
    service = AgentService(
        AgentStore(tmp_path / "agents"),
        journal,
        profiles=host,
        runner_factory=runner.factory,
        tokens=tokens,
        local_base_url="http://127.0.0.1:8765",
        agents_home=tmp_path / "agents",
        jobs=jobs,
        publish=lambda event, data: events.append((event, data)),
        notify=lambda title, body: notes.append((title, body)),
        hub_model=lambda: hub_model[0],
        clock=clock,
    )
    try:
        yield Harness(service, host, runner, jobs, clock, tokens, events, notes, hub_model)
    finally:
        await service.aclose()
        journal.close()


def spec(**overrides: Any) -> AgentSpec:
    fields: dict[str, Any] = {
        "purpose": "Watch a page.",
        "instructions": "Look at the page and say what changed.",
        "tools": {"memory": "watch"},
    }
    fields.update(overrides)
    return AgentSpec.model_validate(fields)


async def until(predicate: Callable[[], bool], *, seconds: float = 5.0) -> None:
    deadline = asyncio.get_running_loop().time() + seconds
    while not predicate():
        if asyncio.get_running_loop().time() > deadline:
            raise AssertionError("condition never became true")
        await asyncio.sleep(0.005)
