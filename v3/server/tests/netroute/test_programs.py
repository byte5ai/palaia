"""Programs the hub starts itself follow the hub's route (SPEC-709).

An external server's process (a ``stdio`` upstream) gets the proxy
variables of the hub's route; a route that cannot be used starts nothing;
a new route restarts those processes.
"""

from __future__ import annotations

from collections.abc import Iterator
from types import SimpleNamespace
from typing import Any

import pytest

from palaia_hub.netroute.common import NO_PROXY
from palaia_hub.netroute.provider import HubRoute
from palaia_hub.netroute.service import NetworkRouteService
from palaia_hub.netroute.settings import NetworkSettings
from palaia_hub.netroute.transport import (
    RouteUnavailable,
    process_route_env,
    set_route_provider,
)
from palaia_hub.supervisor.policy import gateway_config_hash, gateway_config_json
from palaia_hub.upstream.models import UpstreamConfig
from palaia_hub.upstream.service import UpstreamService

from .routefakes import FakeRoutes

pytestmark = pytest.mark.anyio

GATEWAY = "http://hub:secret@172.30.0.2:3128"


@pytest.fixture
def anyio_backend() -> str:
    return "asyncio"


@pytest.fixture
def routes() -> Iterator[FakeRoutes]:
    fake = FakeRoutes(HubRoute(kind="direct"))
    set_route_provider(fake)
    try:
        yield fake
    finally:
        set_route_provider(None)


def _stdio() -> UpstreamConfig:
    return UpstreamConfig(
        key="localbox",
        kind="stdio",
        display_name="Local box",
        command="/bin/true",
        env={"OWN": "1"},
    )


def test_a_program_gets_the_hubs_route_or_nothing(routes: FakeRoutes) -> None:
    assert process_route_env() == {}
    routes.route = HubRoute(kind="proxy", proxy_url=GATEWAY)
    env = process_route_env()
    for name in ("HTTPS_PROXY", "HTTP_PROXY", "https_proxy", "http_proxy"):
        assert env[name] == GATEWAY
    assert env["NO_PROXY"] == env["no_proxy"] == NO_PROXY
    routes.route = HubRoute(kind="tailscale", error="the exit node is offline")
    with pytest.raises(RouteUnavailable, match="the exit node is offline"):
        process_route_env()


async def test_an_external_servers_process_starts_on_the_route(routes: FakeRoutes) -> None:
    routes.route = HubRoute(kind="proxy", proxy_url=GATEWAY)
    service = UpstreamService([_stdio()])
    try:
        client = await service._client_for(service.config("localbox"))
        env: Any = client.transport.env  # type: ignore[attr-defined]
        assert env["OWN"] == "1" and env["HTTPS_PROXY"] == GATEWAY
        assert env["no_proxy"] == NO_PROXY
    finally:
        await service.aclose()


async def test_an_unusable_route_starts_no_process(routes: FakeRoutes) -> None:
    routes.route = HubRoute(kind="proxy", error="the route gateway is not running")
    service = UpstreamService([_stdio()])
    try:
        status = await service.probe("localbox")
        assert status.up is False
        assert "network route cannot be used" in status.detail
        assert "own connection instead" in status.detail
    finally:
        await service.aclose()


async def test_a_new_hub_route_restarts_the_programs(tmp_path: Any) -> None:
    class Runtime:
        address: str | None = "172.30.0.2"
        config: str | None = None

        async def put_route(self, config: Any) -> Any:
            self.config = gateway_config_hash(gateway_config_json(config)) if config else None
            return await self.route_status()

        async def route_status(self) -> Any:
            return SimpleNamespace(state="running", address=self.address, config=self.config)

    runtime = Runtime()
    service = NetworkRouteService(
        settings=NetworkSettings(),
        config_path=None,
        home=tmp_path,
        secrets_get=lambda _name: None,
        runtime=runtime,
    )
    restarts: list[str] = []

    async def restart() -> None:
        restarts.append(service.hub_route().kind)

    service.on_hub_route_change(restart)
    await service.apply()
    assert restarts == []  # still direct: nothing to restart

    await service.update(
        NetworkSettings.model_validate(
            {"route": "proxy", "proxy_url": "http://proxy.example.net:3128"}
        )
    )
    assert restarts == ["proxy"]
    await service.refresh_gateway()
    assert restarts == ["proxy"]  # same address: no restart

    runtime.address = "172.30.0.9"  # Docker gave the gateway a new address
    await service.refresh_gateway()
    assert restarts == ["proxy", "proxy"]
