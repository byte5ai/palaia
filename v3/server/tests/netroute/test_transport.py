"""The hub's routed transport (SPEC-709 "How the route is applied", hub row).

A fake route gateway on loopback records every ``CONNECT`` and every
absolute-form request with its credential; origins on loopback show what
reached them. A public destination is an address no test reaches: only the
gateway answers for it.
"""

from __future__ import annotations

import asyncio
import os
import subprocess
from collections.abc import Iterator
from pathlib import Path

import httpx
import pytest

from palaia_hub.netroute import transport
from palaia_hub.netroute.provider import HubRoute
from palaia_hub.netroute.transport import (
    GatewayTransport,
    LocalNames,
    RoutedTransport,
    RouteUnavailable,
    git_route_env,
    hub_route,
    mcp_client_factory,
    routed_client,
    set_route_provider,
)

from .routefakes import (
    PUBLIC,
    FakeGateway,
    FakeRoutes,
    Origin,
    basic,
    fake_gateway,
    make_tls,
    origin_server,
)

pytestmark = pytest.mark.anyio


@pytest.fixture
def gateway() -> Iterator[FakeGateway]:
    with fake_gateway() as made:
        yield made


@pytest.fixture
def origin() -> Iterator[Origin]:
    with origin_server() as made:
        yield made


@pytest.fixture
def routes() -> Iterator[FakeRoutes]:
    provider = FakeRoutes(HubRoute(kind="direct"))
    set_route_provider(provider)
    try:
        yield provider
    finally:
        set_route_provider(None)


@pytest.fixture(autouse=True)
def _no_environment_proxy(monkeypatch: pytest.MonkeyPatch) -> None:
    for name in (
        "HTTPS_PROXY",
        "https_proxy",
        "HTTP_PROXY",
        "http_proxy",
        "ALL_PROXY",
        "all_proxy",
        "NO_PROXY",
        "no_proxy",
    ):
        monkeypatch.delenv(name, raising=False)


class Recording(httpx.AsyncBaseTransport):
    """A transport that answers every request itself and remembers it."""

    def __init__(self, name: str = "direct") -> None:
        self.name = name
        self.urls: list[str] = []
        self.closed = False

    async def handle_async_request(self, request: httpx.Request) -> httpx.Response:
        self.urls.append(str(request.url))
        return httpx.Response(200, text=self.name)

    async def aclose(self) -> None:
        self.closed = True


def _resolver(answers: dict[str, list[str]]) -> transport.Resolve:
    async def resolve(host: str, port: int) -> list[tuple[str, int]]:
        if host not in answers:
            raise OSError(f"{host} does not resolve")
        return [(a, port) for a in answers[host]]

    return resolve


# ------------------------------------------------------------------ holder


def test_the_route_is_direct_until_a_provider_is_set() -> None:
    assert hub_route() == HubRoute(kind="direct")


def test_the_holder_asks_the_provider(routes: FakeRoutes) -> None:
    routes.route = HubRoute(kind="proxy", proxy_url="http://hub:x@10.9.0.2:3128")
    assert hub_route().proxy_url == "http://hub:x@10.9.0.2:3128"


# ------------------------------------------------------------ direct route


async def test_direct_route_uses_the_clients_own_transport_for_public_hosts() -> None:
    direct = Recording()
    routed = RoutedTransport(direct, proxied=_no_proxy, route=lambda: HubRoute(kind="direct"))
    async with httpx.AsyncClient(transport=routed) as client:
        response = await client.get(f"https://{PUBLIC}/x")
    assert response.text == "direct"
    assert direct.urls == [f"https://{PUBLIC}/x"]


def _no_proxy(url: str) -> httpx.AsyncBaseTransport:
    raise AssertionError(f"the route was used ({url})")


async def test_direct_route_real_client_reaches_the_origin(
    routes: FakeRoutes, origin: Origin, gateway: FakeGateway
) -> None:
    async with routed_client(timeout=5) as client:
        response = await client.get(f"http://127.0.0.1:{origin.port}/hello")
    assert response.text == "origin"
    assert origin.seen == [("/hello", f"127.0.0.1:{origin.port}")]
    assert gateway.asked == []


async def test_direct_route_keeps_the_environments_proxy(
    routes: FakeRoutes, gateway: FakeGateway, monkeypatch: pytest.MonkeyPatch
) -> None:
    """Issue #1045 stays as it was: ``direct`` is this server's own way out."""
    monkeypatch.setenv("HTTP_PROXY", gateway.url("envuser", "envpass"))
    async with routed_client(timeout=5) as client:
        response = await client.get(f"http://{PUBLIC}/env")
    assert response.text == f"via gateway http://{PUBLIC}/env"
    assert gateway.auth == [basic("envuser", "envpass")]


# ------------------------------------------------------------- proxied route


async def test_https_goes_through_a_connect_tunnel_with_the_credential(
    routes: FakeRoutes, gateway: FakeGateway, tmp_path: Path
) -> None:
    """TLS runs inside the tunnel, with the request's ``sni_hostname``: a
    client that pins an address keeps its name check through the route."""
    tls = make_tls(tmp_path, "pinned.example")
    with origin_server(tls.server) as secure:
        gateway.routes[f"{PUBLIC}:443"] = secure.port
        routes.route = HubRoute(kind="proxy", proxy_url=gateway.url())
        async with routed_client(timeout=5, verify=tls.client()) as client:
            response = await client.get(
                f"https://{PUBLIC}/doc",
                headers={"Host": "pinned.example"},
                extensions={"sni_hostname": "pinned.example"},
            )
    assert response.text == "origin"
    assert gateway.asked == [f"{PUBLIC}:443"]
    assert gateway.auth == [basic()]
    assert secure.seen == [("/doc", "pinned.example")]


async def test_https_by_name_checks_the_certificate_for_that_name(
    routes: FakeRoutes, gateway: FakeGateway, tmp_path: Path
) -> None:
    tls = make_tls(tmp_path, "other.example")
    with origin_server(tls.server) as secure:
        gateway.routes["service.example.com:443"] = secure.port
        routes.route = HubRoute(kind="tailscale", proxy_url=gateway.url())
        async with routed_client(timeout=5, verify=tls.client()) as client:
            with pytest.raises(httpx.ConnectError):
                await client.get("https://service.example.com/")
    assert gateway.asked == ["service.example.com:443"]


async def test_plain_http_goes_to_the_gateway_in_absolute_form(
    routes: FakeRoutes, gateway: FakeGateway
) -> None:
    routes.route = HubRoute(kind="proxy", proxy_url=gateway.url())
    async with routed_client(timeout=5) as client:
        response = await client.get(f"http://{PUBLIC}/plain?q=1")
    assert response.text == f"via gateway http://{PUBLIC}/plain?q=1"
    assert gateway.auth == [basic()]


async def test_the_route_ignores_the_environments_proxy(
    routes: FakeRoutes, gateway: FakeGateway, monkeypatch: pytest.MonkeyPatch
) -> None:
    with fake_gateway() as environment:
        monkeypatch.setenv("HTTP_PROXY", environment.url("envuser", "envpass"))
        monkeypatch.setenv("NO_PROXY", PUBLIC)
        routes.route = HubRoute(kind="proxy", proxy_url=gateway.url())
        async with routed_client(timeout=5) as client:
            await client.get(f"http://{PUBLIC}/x")
        assert environment.asked == []
    assert gateway.asked == [f"GET http://{PUBLIC}/x"]


async def test_a_gateway_refusal_is_an_error_not_a_direct_attempt(
    routes: FakeRoutes, gateway: FakeGateway
) -> None:
    routes.route = HubRoute(kind="proxy", proxy_url=gateway.url())
    async with routed_client(timeout=5) as client:
        with pytest.raises(httpx.ProxyError, match="502"):
            await client.get(f"https://{PUBLIC}/")
    assert gateway.asked == [f"{PUBLIC}:443"]


async def test_settings_of_the_client_are_kept(routes: FakeRoutes, gateway: FakeGateway) -> None:
    seen: list[str] = []

    async def hook(request: httpx.Request) -> None:
        seen.append(request.url.path)

    routes.route = HubRoute(kind="proxy", proxy_url=gateway.url())
    client = routed_client(
        timeout=httpx.Timeout(3.0, connect=1.0),
        follow_redirects=False,
        event_hooks={"request": [hook]},
    )
    async with client:
        await client.get(f"http://{PUBLIC}/hooked")
    assert seen == ["/hooked"]
    assert client.timeout.connect == 1.0
    assert client.follow_redirects is False


def test_routed_client_refuses_a_transport_or_a_proxy() -> None:
    for refused in ("transport", "mounts", "proxy"):
        with pytest.raises(TypeError, match=refused):
            routed_client(**{refused: None})


# --------------------------------------------------------- local and tailnet


@pytest.mark.parametrize(
    "url",
    [
        "http://127.0.0.1:9/",
        "http://localhost/",
        "http://[::1]/",
        "http://10.1.2.3/",
        "http://172.20.0.4/",
        "http://192.168.1.10/",
        "http://169.254.169.254/",
        "http://100.101.102.103/",
        "http://[fd7a:115c:a1e0::5]/",
        "http://[fe80::1]/",
        "http://nas/",
        "http://printer.local/",
        "http://box.lan/",
        "http://box.internal/",
        "http://router.home.arpa/",
        "http://laptop.tail1234.ts.net/",
        "http://lan.example.com/",
    ],
)
async def test_local_destinations_stay_direct(url: str) -> None:
    direct = Recording()
    routed = RoutedTransport(
        direct,
        proxied=_no_proxy,
        local=LocalNames(_resolver({"lan.example.com": ["192.168.1.5", "10.0.0.5"]})),
        route=lambda: HubRoute(kind="proxy", proxy_url="http://hub:x@10.9.0.2:3128"),
    )
    async with httpx.AsyncClient(transport=routed) as client:
        await client.get(url)
    assert direct.urls == [url]


async def test_local_destinations_stay_direct_even_when_the_route_is_down() -> None:
    direct = Recording()
    routed = RoutedTransport(
        direct,
        proxied=_no_proxy,
        route=lambda: HubRoute(kind="proxy", error="the route gateway is not running"),
    )
    async with httpx.AsyncClient(transport=routed) as client:
        await client.get("http://10.0.0.7/")
    assert direct.urls == ["http://10.0.0.7/"]


@pytest.mark.parametrize(
    ("answers", "why"),
    [
        ({"mixed.example.com": ["192.168.1.5", PUBLIC]}, "one public address"),
        ({}, "the lookup fails"),
        ({"mixed.example.com": []}, "no address"),
    ],
)
async def test_a_name_that_is_not_only_local_goes_through_the_route(
    answers: dict[str, list[str]], why: str
) -> None:
    direct, proxied = Recording(), Recording("gateway")
    routed = RoutedTransport(
        direct,
        proxied=lambda url: proxied,
        local=LocalNames(_resolver(answers)),
        route=lambda: HubRoute(kind="proxy", proxy_url="http://hub:x@10.9.0.2:3128"),
    )
    async with httpx.AsyncClient(transport=routed) as client:
        response = await client.get("http://mixed.example.com/")
    assert response.text == "gateway", why
    assert direct.urls == []


async def test_a_slow_lookup_goes_through_the_route() -> None:
    async def slow(host: str, port: int) -> list[tuple[str, int]]:
        await asyncio.sleep(5)
        return [("10.0.0.1", port)]

    direct, proxied = Recording(), Recording("gateway")
    routed = RoutedTransport(
        direct,
        proxied=lambda url: proxied,
        local=LocalNames(slow, timeout=0.05),
        route=lambda: HubRoute(kind="proxy", proxy_url="http://hub:x@10.9.0.2:3128"),
    )
    async with httpx.AsyncClient(transport=routed) as client:
        response = await client.get("http://slow.example.com/")
    assert response.text == "gateway"


async def test_lookups_are_kept_for_their_time() -> None:
    calls: list[str] = []
    now = [0.0]

    async def resolve(host: str, port: int) -> list[tuple[str, int]]:
        calls.append(host)
        return [("10.0.0.1", port)]

    names = LocalNames(resolve, ttl=10, clock=lambda: now[0])
    assert await names.is_local("svc.example.com", 80)
    assert await names.is_local("SVC.example.com.", 80)
    assert calls == ["svc.example.com"]
    now[0] = 11
    assert await names.is_local("svc.example.com", 80)
    assert calls == ["svc.example.com", "svc.example.com"]


# ------------------------------------------------------ route not available


async def test_an_unavailable_route_fails_and_nothing_goes_direct(
    routes: FakeRoutes, gateway: FakeGateway
) -> None:
    direct = Recording()
    routes.route = HubRoute(kind="tailscale", error="the exit node home-router is offline")
    routed = RoutedTransport(direct, proxied=_no_proxy)
    async with httpx.AsyncClient(transport=routed) as client:
        with pytest.raises(httpx.ConnectError, match="the exit node home-router is offline"):
            await client.get(f"https://{PUBLIC}/")
    assert direct.urls == []
    assert gateway.asked == []


async def test_an_unavailable_route_without_a_reason_still_says_so(routes: FakeRoutes) -> None:
    routes.route = HubRoute(kind="proxy")
    async with routed_client(timeout=5) as client:
        with pytest.raises(httpx.ConnectError, match="not send the request directly"):
            await client.get(f"https://{PUBLIC}/")


async def test_a_provider_that_fails_sends_nothing() -> None:
    def broken() -> HubRoute:
        raise RuntimeError("settings unreadable")

    direct = Recording()
    routed = RoutedTransport(direct, proxied=_no_proxy, route=broken)
    async with httpx.AsyncClient(transport=routed) as client:
        with pytest.raises(httpx.ConnectError, match="could not tell which network route"):
            await client.get(f"https://{PUBLIC}/")
    assert direct.urls == []


# ------------------------------------------------- gateway URL changes


async def test_a_new_gateway_url_rebuilds_and_closes_the_old_transport() -> None:
    built: list[tuple[str, Recording]] = []

    def factory(url: str) -> httpx.AsyncBaseTransport:
        made = Recording(url)
        built.append((url, made))
        return made

    current = [HubRoute(kind="proxy", proxy_url="http://hub:a@10.9.0.2:3128")]
    direct = Recording()
    routed = RoutedTransport(direct, proxied=factory, route=lambda: current[0])
    async with httpx.AsyncClient(transport=routed) as client:
        await client.get(f"https://{PUBLIC}/1")
        await client.get(f"https://{PUBLIC}/2")
        assert len(built) == 1
        current[0] = HubRoute(kind="proxy", proxy_url="http://hub:b@10.9.0.3:3128")
        response = await client.get(f"https://{PUBLIC}/3")
        assert response.text == "http://hub:b@10.9.0.3:3128"
        assert [url for url, _ in built] == [
            "http://hub:a@10.9.0.2:3128",
            "http://hub:b@10.9.0.3:3128",
        ]
        assert built[0][1].closed and not built[1][1].closed
        current[0] = HubRoute(kind="direct")
        await client.get(f"https://{PUBLIC}/4")
        assert built[1][1].closed
    assert direct.urls == [f"https://{PUBLIC}/4"]
    assert direct.closed


async def test_the_real_gateway_transport_follows_a_url_change(
    routes: FakeRoutes, gateway: FakeGateway
) -> None:
    with fake_gateway() as second:
        routes.route = HubRoute(kind="proxy", proxy_url=gateway.url())
        async with routed_client(timeout=5) as client:
            await client.get(f"http://{PUBLIC}/a")
            routes.route = HubRoute(kind="proxy", proxy_url=second.url("hub", "b" * 40))
            await client.get(f"http://{PUBLIC}/b")
        assert second.asked == [f"GET http://{PUBLIC}/b"]
        assert second.auth == [basic("hub", "b" * 40)]
    assert gateway.asked == [f"GET http://{PUBLIC}/a"]


def test_the_gateway_is_reached_over_http_only() -> None:
    with pytest.raises(ValueError, match="http://"):
        GatewayTransport("socks5://127.0.0.1:1080")


# ------------------------------------------------------------- MCP clients


async def test_the_mcp_factory_builds_mcps_default_client_on_the_route() -> None:
    client = mcp_client_factory(headers={"X-A": "1"}, follow_redirects=True)
    async with client:
        assert isinstance(client._transport, RoutedTransport)  # noqa: SLF001
        assert client.follow_redirects is False
        assert client.timeout.read == 300.0
        assert client.timeout.connect == 30.0
        assert client.headers["X-A"] == "1"


# --------------------------------------------------------------------- git


def test_git_on_the_direct_route_keeps_its_environment(routes: FakeRoutes) -> None:
    env = {"HTTPS_PROXY": "http://corp:3128", "PATH": "/bin"}
    assert git_route_env(f"https://{PUBLIC}/r.git", env) == (env, [])


def test_git_to_a_local_host_keeps_its_environment(routes: FakeRoutes) -> None:
    routes.route = HubRoute(kind="proxy", proxy_url="http://hub:x@10.9.0.2:3128")
    env = {"PATH": "/bin"}
    assert git_route_env("https://git.lan/r.git", env) == (env, [])


def test_git_on_a_route_gets_the_gateway_and_none_of_the_environment(
    routes: FakeRoutes,
) -> None:
    routes.route = HubRoute(kind="proxy", proxy_url="http://hub:x@10.9.0.2:3128")
    env = {"HTTPS_PROXY": "http://corp:3128", "no_proxy": "*", "PATH": "/bin"}
    cleaned, config = git_route_env(f"https://{PUBLIC}/r.git", env)
    assert cleaned == {"PATH": "/bin"}
    assert config == [
        ("http.proxy", "http://hub:x@10.9.0.2:3128"),
        ("http.proxyAuthMethod", "basic"),
    ]


def test_git_on_an_unavailable_route_does_not_run(routes: FakeRoutes) -> None:
    routes.route = HubRoute(kind="proxy", error="the proxy is not set up")
    with pytest.raises(RouteUnavailable, match="the proxy is not set up"):
        git_route_env(f"https://{PUBLIC}/r.git", {})


def test_git_itself_takes_the_gateway_with_the_credential(
    routes: FakeRoutes, gateway: FakeGateway, tmp_path: Path
) -> None:
    """The entries really steer git: it asks the gateway for its tunnel."""
    routes.route = HubRoute(kind="proxy", proxy_url=gateway.url())
    base, config = git_route_env(f"https://{PUBLIC}/r.git", dict(os.environ))
    env = {**base, "HOME": str(tmp_path), "GIT_TERMINAL_PROMPT": "0"}
    env["GIT_CONFIG_COUNT"] = str(len(config))
    for index, (key, value) in enumerate(config):
        env[f"GIT_CONFIG_KEY_{index}"] = key
        env[f"GIT_CONFIG_VALUE_{index}"] = value
    result = subprocess.run(
        ["git", "ls-remote", f"https://{PUBLIC}/r.git"],
        env=env,
        capture_output=True,
        text=True,
        timeout=30,
        check=False,
    )
    assert result.returncode != 0
    assert gateway.asked[:1] == [f"{PUBLIC}:443"]
    assert gateway.auth[:1] == [basic()]
