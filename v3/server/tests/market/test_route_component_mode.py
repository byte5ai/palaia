"""SPEC-709, rc24 review 2, M1: the network route's list of components names
the way each add-on takes the route exactly as the enforcement does, so an
add-on on its route is never shown as failing."""

from __future__ import annotations

from pathlib import Path

import pytest

from palaia_hub.netroute.service import NetworkRouteRuntime
from palaia_hub.supervisor.policy import AddonRoute

from .conftest import HttpUpstream
from .test_install_container import _fake
from .test_route_enforcement import _catalog_down, _direct_hub

pytestmark = [pytest.mark.anyio, pytest.mark.integration]

BROWSER = "palaia-browser"


@pytest.fixture(autouse=True)
def _no_background(monkeypatch: pytest.MonkeyPatch) -> None:
    async def start(self: NetworkRouteRuntime) -> None:
        return None

    monkeypatch.setattr(NetworkRouteRuntime, "start", start)


async def test_the_browser_on_its_route_without_the_catalog_has_the_route_the_page_expects(
    tmp_path: Path, http_upstream: HttpUpstream
) -> None:
    fake = _fake(http_upstream)
    async with _direct_hub(tmp_path, http_upstream, fake, "palaia.browser", "acme.tool") as hub:
        # A record from before SPEC-709, and no catalog to complete it.
        hub.change(BROWSER, network_route=None)
        hub.service.market_service.curated_client.fetch = _catalog_down
        hub.routes.direct = False
        await hub.service.apply_routes()
        for shown in hub.service.route_components():
            env = await hub.routes.addon_route_env(shown.addon_key, shown.mode)
            assert env is not None
            running = fake.running[shown.addon_key].route
            assert running is not None, shown.addon_key
            assert AddonRoute(env=env).fingerprint() == running.fingerprint(), shown.addon_key
        assert {s.addon_key: s.mode for s in hub.service.route_components()}[BROWSER] == "settings"
