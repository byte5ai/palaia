"""Issue #1442: an add-on is connected again as soon as its new container
answers, not only at the health monitor's next pass up to a minute later."""

from __future__ import annotations

import asyncio
from dataclasses import dataclass
from pathlib import Path
from typing import Any

import httpx
import pytest
from fastmcp import Client

from palaia_hub.market import install as install_module
from palaia_hub.serve import ProductionApp
from palaia_hub.supervisor.policy import AddonSpec
from palaia_hub.supervisor.service import AddonStatus
from palaia_hub.upstream.monitor import UpstreamHealthMonitor

from .conftest import HttpUpstream
from .test_install_container import (
    DIGEST_2,
    FakeSupervisor,
    _consent,
    _entry,
    _fake,
    _follow,
    _hub,
    _install,
    _running,
    _update,
)
from .test_install_route import Routes

pytestmark = pytest.mark.anyio

KEY = "acme-tool"


@dataclass
class _Swapped(FakeSupervisor):
    """The health monitor's pass while the container is replaced finds the
    add-on down, and so do the next ``silent`` checks of the new one."""

    hub: ProductionApp | None = None
    silent: int = 0

    async def apply(
        self, key: str, spec: AddonSpec, *, volume: str | None = None, owner: str = ""
    ) -> AddonStatus:
        if key in self.running and self.hub is not None:
            service = self.hub.upstream_service
            real = service.probe
            left = self.silent

            async def probe(name: str) -> Any:
                nonlocal left
                if left > 0:
                    left -= 1
                    return service._replace_status(name, up=False, detail="refused", tools=())
                return await real(name)

            service._replace_status(key, up=False, detail="refused", tools=())
            service.probe = probe  # type: ignore[method-assign]
        return await super().apply(key, spec, volume=volume, owner=owner)


async def _change(http: httpx.AsyncClient, fake: FakeSupervisor, change: str) -> httpx.Response:
    if change == "update":
        fake.digest = DIGEST_2
        return await _update(http)
    return await http.post(
        f"/api/market/installed/{KEY}/settings", json={"config": {"region": "us"}}
    )


async def _mounted(production: ProductionApp) -> bool:
    async with Client(production.dynamic_gateway.profile_servers["default"]) as client:
        return any(tool.name.startswith("acme_tool_") for tool in await client.list_tools())


async def _installed(tmp_path: Path, upstream: HttpUpstream, fake: _Swapped) -> ProductionApp:
    production = await _hub(tmp_path, fake)
    fake.hub = production
    _follow(production, _entry("acme.tool", upstream))
    return production


@pytest.mark.parametrize("change", ["update", "settings"])
async def test_a_changed_add_on_is_connected_when_the_answer_comes(
    tmp_path: Path, http_upstream: HttpUpstream, monkeypatch: pytest.MonkeyPatch, change: str
) -> None:
    monkeypatch.setattr(install_module, "READY_POLL_SECONDS", 0.01)
    fake = _Swapped(host=_fake(http_upstream).host, silent=2)
    production = await _installed(tmp_path, http_upstream, fake)
    async with _running(production) as http:
        consent = await _consent(http, "acme.tool")
        assert (await _install(http, "acme.tool", consent["token"])).status_code == 200
        done = await _change(http, fake, change)
        assert done.status_code == 200, done.text
        assert done.json()["up"] is True
        assert await _mounted(production)


async def test_a_changed_network_route_connects_the_add_on_again(
    tmp_path: Path, http_upstream: HttpUpstream, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr(install_module, "READY_POLL_SECONDS", 0.01)
    fake = _Swapped(host=_fake(http_upstream).host, silent=2)
    production = await _installed(tmp_path, http_upstream, fake)
    async with _running(production) as http:
        consent = await _consent(http, "acme.tool")
        assert (await _install(http, "acme.tool", consent["token"])).status_code == 200
        installs = production.install_service
        assert installs is not None
        installs.route_provider = Routes()
        await installs.apply_routes()
        assert not production.upstream_service.is_up(KEY)
        await asyncio.gather(*installs._route_tasks)
        assert production.upstream_service.is_up(KEY)
        assert await _mounted(production)


async def test_one_that_does_not_answer_yet_is_left_to_the_health_monitor(
    tmp_path: Path, http_upstream: HttpUpstream, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr(install_module, "CONNECT_WAIT_SECONDS", 0.0)
    fake = _Swapped(host=_fake(http_upstream).host, silent=1)
    production = await _installed(tmp_path, http_upstream, fake)
    async with _running(production) as http:
        consent = await _consent(http, "acme.tool")
        assert (await _install(http, "acme.tool", consent["token"])).status_code == 200
        done = await _change(http, fake, "update")
        assert done.status_code == 200, done.text
        assert done.json()["up"] is False
        monitor = UpstreamHealthMonitor(
            production.upstream_service, on_change=production.dynamic_gateway.refresh_upstreams
        )
        assert await monitor.probe_once() == [KEY]
        assert await _mounted(production)
