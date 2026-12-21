"""Script steps follow the hub's network route (SPEC-709)."""

from __future__ import annotations

from typing import Any

import pytest

from palaia_hub.agents.models import AgentDefinition
from palaia_hub.agents.steps import StepError, run_steps
from palaia_hub.netroute.provider import DirectRoutes

from .conftest import DIGEST, FakeJobs, spec

pytestmark = pytest.mark.anyio

IMAGE = f"python:3.13-alpine@{DIGEST}"
ROUTE_ENV = {"HTTPS_PROXY": "http://hub.r1:pw@palaia-route:3128", "NO_PROXY": "localhost"}


class Routes(DirectRoutes):
    def __init__(self, env: dict[str, str] | None, *, fails: bool = False) -> None:
        self.env = env
        self.fails = fails
        self.asked = 0

    async def job_route_env(self) -> dict[str, str] | None:
        self.asked += 1
        if self.fails:
            raise RuntimeError("the route needs a proxy address")
        return self.env


def _agent(**step: Any) -> AgentDefinition:
    return AgentDefinition.model_validate(
        {
            **spec(
                steps=[{"name": "fetch", "script": "print(1)", "image": IMAGE, **step}]
            ).model_dump(),
            "name": "watcher",
            "created_at": "2026-12-21T00:00:00Z",
            "updated_at": "2026-12-21T00:00:00Z",
        }
    )


async def test_a_step_with_internet_access_gets_the_route() -> None:
    jobs, routes = FakeJobs(), Routes(ROUTE_ENV)
    await run_steps(_agent(network=True), jobs, routes=routes)
    ((_key, job),) = jobs.specs
    assert job.network is True
    assert job.route is not None and job.route.env == ROUTE_ENV


async def test_a_step_without_internet_access_or_on_direct_gets_none() -> None:
    jobs, routes = FakeJobs(), Routes(ROUTE_ENV)
    await run_steps(_agent(network=False), jobs, routes=routes)
    assert routes.asked == 0
    assert jobs.specs[-1][1].route is None
    await run_steps(_agent(network=True), jobs, routes=Routes(None))
    assert jobs.specs[-1][1].route is None
    # Without a provider every step is direct.
    await run_steps(_agent(network=True), jobs)
    assert jobs.specs[-1][1].route is None


async def test_a_route_that_cannot_be_given_stops_the_step_instead_of_going_direct() -> None:
    jobs = FakeJobs()
    with pytest.raises(StepError, match="proxy address"):
        await run_steps(_agent(network=True), jobs, routes=Routes(None, fails=True))
    assert jobs.specs == []
