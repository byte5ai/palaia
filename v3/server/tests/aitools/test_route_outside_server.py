"""A palaia command outside the running server and the network route (SPEC-709).

Only the running server has the route gateway, so ``palaia doctor`` and
``palaia curator`` cannot use a proxy or exit-node route. A component on one
must be refused there, never started or sent directly.
"""

from __future__ import annotations

from collections.abc import Iterator
from pathlib import Path

import httpx
import pytest
from _hub_fakes import FakeHelper

from palaia_hub.aitools.client import HelperClient
from palaia_hub.aitools.doctor_check import ModelAccessCheck
from palaia_hub.config import HubConfig
from palaia_hub.doctor.context import DoctorContext
from palaia_hub.netroute.provider import ConfiguredRoutes, RouteUnavailable
from palaia_hub.netroute.settings import NetworkSettings
from palaia_hub.netroute.transport import routed_client, set_route_provider

pytestmark = pytest.mark.anyio

PROXY = {"route": "direct", "proxy_url": "http://proxy.example.net:3128"}


@pytest.fixture
def anyio_backend() -> str:
    return "asyncio"


@pytest.fixture
def fake() -> Iterator[FakeHelper]:
    helper = FakeHelper().start()
    helper.ready_tool("claude")
    try:
        yield helper
    finally:
        helper.stop()


async def test_configured_routes_refuse_every_component_not_on_direct() -> None:
    routes = ConfiguredRoutes(
        NetworkSettings.model_validate(
            {**PROXY, "overrides": {"aitool:claude": "proxy", "addon:browser": "proxy"}}
        )
    )
    assert await routes.helper_route("codex") is None
    with pytest.raises(RouteUnavailable, match="only palaia's running server"):
        await routes.helper_route("claude")
    with pytest.raises(RouteUnavailable):
        await routes.addon_route_env("browser", "settings")
    assert routes.hub_route().kind == "direct" and routes.hub_route().error is None

    hub_on_proxy = ConfiguredRoutes(NetworkSettings.model_validate({**PROXY, "route": "proxy"}))
    route = hub_on_proxy.hub_route()
    assert route.kind == "proxy" and route.proxy_url is None and route.error
    with pytest.raises(RouteUnavailable):
        await hub_on_proxy.job_route_env()


async def test_the_hubs_requests_are_refused_not_sent_directly() -> None:
    set_route_provider(
        ConfiguredRoutes(NetworkSettings.model_validate({**PROXY, "route": "proxy"}))
    )
    try:
        async with routed_client() as client:
            # A public literal address: refused before any connection is made.
            with pytest.raises(httpx.ConnectError, match="only palaia's running server"):
                await client.get("https://192.0.2.1/")
    finally:
        set_route_provider(None)


async def test_the_doctor_does_not_start_a_tool_on_a_route(
    tmp_path: Path, fake: FakeHelper
) -> None:
    config = HubConfig(
        model={"choice": "tool", "tool": "claude"},
        network={**PROXY, "overrides": {"aitool:claude": "proxy"}},
    )
    check = ModelAccessCheck(
        lambda: HelperClient(fake.path, routes=ConfiguredRoutes(config.network))
    )
    (finding,) = await check.run(DoctorContext(config=config, home=tmp_path))
    assert finding.code == "ai-tool-on-network-route" and finding.severity == "info"
    detects = [r for r in fake.requests if r["op"] == "detect"]
    assert detects and all(r["route"]["claude"] is False for r in detects)


async def test_the_doctor_checks_a_tool_on_direct_as_before(
    tmp_path: Path, fake: FakeHelper
) -> None:
    config = HubConfig(model={"choice": "tool", "tool": "claude"}, network=PROXY)
    check = ModelAccessCheck(
        lambda: HelperClient(fake.path, routes=ConfiguredRoutes(config.network))
    )
    assert await check.run(DoctorContext(config=config, home=tmp_path)) == []
