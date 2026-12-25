"""An add-on on palaia's network route is shown with the route it is on
(SPEC-709), not with its connection to palaia's route gateway."""

from __future__ import annotations

import asyncio
from pathlib import Path

from palaia_hub.market.addon_route import on_network_route, parse_route
from palaia_hub.netroute.common import ROUTE_SECRETS
from palaia_hub.netroute.service import NetworkRouteService
from palaia_hub.netroute.settings import NetworkSettings
from palaia_hub.upstream.secrets import SecretStore

REPORT = (
    '{"mcp":"ok","route":{"route":"proxy","target":"proxy http://palaia-route:3128",'
    '"state":"unreachable","detail":"the proxy refused the connection"}}'
)


def test_the_route_it_is_on_replaces_the_gateway_it_reports() -> None:
    shown = on_network_route(parse_route(REPORT), "tailscale", "exit node home-router")
    assert shown is not None
    assert (shown.route, shown.target) == ("tailscale", "exit node home-router")
    assert (shown.state, shown.detail) == ("unreachable", "the proxy refused the connection")


def test_a_direct_add_on_or_one_not_yet_moved_is_shown_as_it_reports() -> None:
    reported = parse_route(REPORT)
    assert on_network_route(reported, "direct", None) == reported
    still_direct = parse_route('{"route":{"route":"direct"}}')
    assert on_network_route(still_direct, "proxy", "proxy http://p:1") == still_direct
    assert on_network_route(None, "proxy", "proxy http://p:1") is None


def test_the_target_names_the_route_without_a_credential(tmp_path: Path) -> None:
    store = SecretStore(tmp_path)
    for name in ROUTE_SECRETS:
        store.put(name, "s3cret")
    service = NetworkRouteService(
        settings=NetworkSettings.model_validate(
            {
                "route": "proxy",
                "proxy_url": "socks5://proxy.example.net:1080",
                "proxy_username": "owner",
                "tailscale_exit_node": "home-router",
            }
        ),
        config_path=None,
        home=tmp_path,
        secret_store=store,
    )
    asyncio.run(service.start())
    assert {service.credential(name) for name in ROUTE_SECRETS} == {"s3cret"}
    assert service.route_target("proxy") == "proxy socks5://proxy.example.net:1080"
    assert service.route_target("tailscale") == "exit node home-router"
    assert service.route_target("direct") is None
