"""REST surface of palaia agents (SPEC-704): the dashboard's Agents screen and,
through SPEC-703's admin tools (``palaia_agent_*``), MCP.

Mounted at ``/api/agents`` behind the dashboard's sign-in like every other
``/api`` route. Paths that start with ``_`` can never be an agent's name.
"""

from __future__ import annotations

from collections.abc import Callable
from typing import Any

from fastapi import APIRouter, HTTPException, Query
from pydantic import BaseModel, ConfigDict, Field, ValidationError

from ..aitools.model_settings import ModelSettings
from .models import (
    AgentLimits,
    AgentMode,
    AgentSpec,
    AgentTools,
    AgentTriggers,
    ReportsTo,
    RunRecord,
    ScriptStep,
)
from .service import AgentService
from .store import AgentError, AgentNotFound
from .texts import T


class CreateAgentRequest(AgentSpec):
    """A new agent: its name and everything :class:`AgentSpec` holds."""

    name: str = Field(
        description="1-32 lowercase letters, digits or '-' (e.g. 'tender-watch').",
    )


class UpdateAgentRequest(BaseModel):
    """Changes to an agent; a field left out keeps its value."""

    model_config = ConfigDict(extra="forbid")

    purpose: str | None = None
    instructions: str | None = None
    mode: AgentMode | None = None
    model: ModelSettings | None = None
    tools: AgentTools | None = None
    triggers: AgentTriggers | None = None
    steps: list[ScriptStep] | None = None
    reports_to: ReportsTo | None = None
    limits: AgentLimits | None = None
    timezone: str | None = None
    enabled: bool | None = None


class PreviewAgentRequest(BaseModel):
    """What a create (``update: false``) or an update would make of an agent."""

    model_config = ConfigDict(extra="forbid")

    name: str
    update: bool = False
    changes: dict[str, Any] = Field(default_factory=dict)


class SetEnabledRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    enabled: bool


class TestAgentRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    #: A message to hand the dry run, as if someone had written it.
    message: str | None = Field(default=None, max_length=4000)


class RunStarted(BaseModel):
    state: str


class TestResult(BaseModel):
    run: RunRecord
    #: The Telegram messages the run would have sent.
    messages: list[dict[str, Any]]


def _spec_after(
    service: AgentService, name: str, changes: dict[str, Any], *, update: bool
) -> AgentSpec:
    try:
        if not update:
            return AgentSpec.model_validate(changes)
        current = service.store.require(name)
        merged = {
            **current.model_dump(exclude={"name", "created_at", "updated_at"}),
            **changes,
        }
        return AgentSpec.model_validate(merged)
    except ValidationError as exc:
        problems = "; ".join(
            f"{'.'.join(str(p) for p in error['loc']) or 'agent'}: {error['msg']}"
            for error in exc.errors()
        )
        raise HTTPException(status_code=400, detail=problems) from exc


def _http(exc: AgentError) -> HTTPException:
    return HTTPException(
        status_code=404 if isinstance(exc, AgentNotFound) else 400, detail=str(exc)
    )


def build_agents_router(
    service: AgentService, *, users_of: Callable[[str], list[str]] | None = None
) -> APIRouter:
    """``users_of`` names what still hands work to an agent; such an agent is
    not deleted (issue #1392), because its messages would then go nowhere."""

    router = APIRouter(prefix="/api/agents", tags=["agents"])

    @router.get("")
    async def list_agents() -> list[dict[str, Any]]:
        return [service.view(agent) for agent in service.store.list()]

    @router.get("/_tools")
    async def tools_available() -> dict[str, Any]:
        """Which palaia tools, memories and add-ons an agent can be given."""
        return service.tools_available()

    @router.post("/_preview")
    async def preview(body: PreviewAgentRequest) -> dict[str, Any]:
        """The plain summary of an agent as a create or an update would leave
        it. Changes nothing."""
        spec = _spec_after(service, body.name, body.changes, update=body.update)
        try:
            agent = await service.prepare(body.name, spec, create=not body.update)
        except AgentError as exc:
            raise _http(exc) from exc
        return {"summary": service.summary(agent)}

    @router.post("")
    async def create_agent(body: CreateAgentRequest) -> dict[str, Any]:
        spec = AgentSpec.model_validate(body.model_dump(exclude={"name"}))
        try:
            agent = await service.create(body.name, spec)
        except AgentError as exc:
            raise _http(exc) from exc
        return service.view(agent)

    @router.get("/{name}")
    async def get_agent(name: str) -> dict[str, Any]:
        try:
            return service.view(service.store.require(name))
        except AgentError as exc:
            raise _http(exc) from exc

    @router.put("/{name}")
    async def update_agent(name: str, body: UpdateAgentRequest) -> dict[str, Any]:
        if service.store.get(name) is None:
            raise HTTPException(status_code=404, detail=T("no_agent", name=name))
        changes = body.model_dump(exclude_unset=True)
        spec = _spec_after(service, name, changes, update=True)
        try:
            agent = await service.update(name, spec)
        except AgentError as exc:
            raise _http(exc) from exc
        return service.view(agent)

    @router.patch("/{name}")
    async def set_enabled(name: str, body: SetEnabledRequest) -> dict[str, Any]:
        try:
            return service.view(await service.set_enabled(name, body.enabled))
        except AgentError as exc:
            raise _http(exc) from exc

    @router.delete("/{name}", status_code=204)
    async def delete_agent(name: str) -> None:
        users = users_of(name) if users_of is not None else []
        if users and service.exists(name):
            raise HTTPException(
                status_code=409, detail=T("in_use", name=name, users="; ".join(users))
            )
        try:
            await service.delete(name)
        except AgentError as exc:
            raise _http(exc) from exc

    @router.post("/{name}/run")
    async def run_agent(name: str) -> RunStarted:
        try:
            return RunStarted(state=await service.run_now(name))
        except AgentError as exc:
            raise _http(exc) from exc

    @router.post("/{name}/test")
    async def test_agent(name: str, body: TestAgentRequest) -> TestResult:
        try:
            outcome = await service.test(name, body.message)
        except AgentError as exc:
            raise _http(exc) from exc
        except TimeoutError as exc:
            raise HTTPException(
                status_code=504,
                detail=T("dry_run_timeout"),
            ) from exc
        return TestResult(run=outcome.run, messages=outcome.messages)

    @router.get("/{name}/runs")
    async def agent_runs(
        name: str,
        limit: int = Query(50, ge=1, le=200),
        before: int | None = Query(None, ge=1, description="page cursor: the last run id seen"),
    ) -> list[RunRecord]:
        try:
            return service.runs_of(name, limit=limit, before=before)
        except AgentError as exc:
            raise _http(exc) from exc

    return router


__all__ = [
    "CreateAgentRequest",
    "PreviewAgentRequest",
    "SetEnabledRequest",
    "TestAgentRequest",
    "UpdateAgentRequest",
    "build_agents_router",
]
