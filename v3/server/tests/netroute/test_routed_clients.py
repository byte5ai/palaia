"""Every outbound client of the hub is built on the routed transport (SPEC-709).

One test per client family: with the hub's route set to the fake gateway,
the client's request arrives there (a ``CONNECT`` for https, absolute form
for plain http), with the hub's credential. Clients that check and pin
addresses keep their check: a local or mixed answer never reaches the
gateway, and the tunnel goes to the checked address, not the name.

The last test is a guard: a new ``httpx.AsyncClient(`` (or an MCP transport
without the routed factory) in ``palaia_hub`` turns it red unless it is
routed or listed as local-only.
"""

from __future__ import annotations

import ast
import subprocess
from collections.abc import Iterator
from pathlib import Path
from typing import Any

import httpx
import pytest

import palaia_hub
from palaia_hub.netroute.provider import HubRoute
from palaia_hub.netroute.transport import RoutedTransport, mcp_client_factory, set_route_provider

from .routefakes import PASSWORD, PUBLIC, FakeGateway, FakeRoutes, basic, fake_gateway

pytestmark = pytest.mark.anyio


@pytest.fixture
def gateway() -> Iterator[FakeGateway]:
    with fake_gateway() as made:
        yield made


@pytest.fixture
def routed(gateway: FakeGateway, monkeypatch: pytest.MonkeyPatch) -> Iterator[FakeRoutes]:
    """The hub's route goes through ``gateway``; the environment names no proxy."""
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
    provider = FakeRoutes(HubRoute(kind="proxy", proxy_url=gateway.url()))
    set_route_provider(provider)
    try:
        yield provider
    finally:
        set_route_provider(None)


def _reached(gateway: FakeGateway, entry: str) -> None:
    assert entry in gateway.asked, gateway.asked
    assert gateway.auth[gateway.asked.index(entry)] == basic()


# ------------------------------------------------------------- plain clients


async def test_update_check(routed: FakeRoutes, gateway: FakeGateway) -> None:
    from palaia_hub.update import check_for_update

    result = await check_for_update(
        channel="stable", current_version="3.0.0", registry=f"http://{PUBLIC}"
    )
    assert result.state == "cannot_check"
    assert gateway.asked[0].startswith(f"GET http://{PUBLIC}/token")
    assert gateway.auth[0] == basic()


async def test_telegram(routed: FakeRoutes, gateway: FakeGateway) -> None:
    from palaia_hub.telegram.api import HttpBotApi

    api = HttpBotApi(base_url=f"http://{PUBLIC}")
    try:
        with pytest.raises(Exception):  # noqa: B017 - the gateway's answer is no bot API reply
            await api.get_me("123:abc")
    finally:
        await api.aclose()
    assert gateway.asked[0].split(" ", 1)[1] == f"http://{PUBLIC}/bot123:abc/getMe"
    assert gateway.auth[0] == basic()


async def test_curated_index(routed: FakeRoutes, gateway: FakeGateway, tmp_path: Path) -> None:
    from palaia_hub.market.curated import CuratedIndexClient

    client = CuratedIndexClient(
        index_url=f"http://{PUBLIC}/index.json",
        public_key_b64="AAAA",
        last_good_path=tmp_path / "last-good.json",
        cache_dir=tmp_path / "cache",
    )
    await client._client.get(f"http://{PUBLIC}/index.json")  # noqa: SLF001
    _reached(gateway, f"GET http://{PUBLIC}/index.json")
    await client._client.aclose()  # noqa: SLF001


async def test_webhook_delivery(routed: FakeRoutes, gateway: FakeGateway) -> None:
    from palaia_hub.hooks.delivery import HookDispatcher

    delivery = HookDispatcher(store=None, outbox=None)  # type: ignore[arg-type]
    await delivery._client.post(f"http://{PUBLIC}/hook", content=b"{}")  # noqa: SLF001
    _reached(gateway, f"POST http://{PUBLIC}/hook")
    await delivery._client.aclose()  # noqa: SLF001


async def test_import_from_a_service(
    routed: FakeRoutes, gateway: FakeGateway, monkeypatch: pytest.MonkeyPatch
) -> None:
    from palaia_hub.importers import live
    from palaia_hub.importers.api_live import open_service

    monkeypatch.setattr(live, "RETRY_DELAYS", (0.0, 0.0))
    reader = live.api_readers()["hindsight"]
    async with open_service(reader, f"https://{PUBLIC}", "key", name="x") as service:
        with pytest.raises(live.LiveImportError):
            await service.ask("GET", "/v1/default/banks")
    _reached(gateway, f"{PUBLIC}:443")


async def test_sign_in_provider(routed: FakeRoutes, gateway: FakeGateway) -> None:
    from palaia_hub.oauth.errors import OAuthError
    from palaia_hub.oauth.idp import HttpxIdpHttp

    with pytest.raises(OAuthError):
        await HttpxIdpHttp(timeout=5).get_json(f"https://{PUBLIC}/user")
    _reached(gateway, f"{PUBLIC}:443")


async def test_model_api_client(routed: FakeRoutes, gateway: FakeGateway) -> None:
    from palaia_hub.aitools.api_runner import ApiSessionRunner

    runner = ApiSessionRunner(lambda: None, lambda name: None, ledger=None)  # type: ignore[arg-type]
    async with runner._default_http_client() as client:  # noqa: SLF001
        await client.post(f"http://{PUBLIC}/v1/messages", json={})
    _reached(gateway, f"POST http://{PUBLIC}/v1/messages")


async def test_exposure_self_test_keeps_its_pinned_address(
    routed: FakeRoutes, gateway: FakeGateway
) -> None:
    from palaia_hub.modes.selftest import check_public_url

    async def resolve(host: str, port: int) -> list[str]:
        return [PUBLIC]

    result = await check_public_url("https://palaia.example.com", resolve=resolve, timeout=5)
    assert not result.reachable
    _reached(gateway, f"{PUBLIC}:443")


async def test_upstream_mcp_servers_get_the_routed_factory() -> None:
    from palaia_hub.upstream.models import UpstreamConfig
    from palaia_hub.upstream.service import UpstreamService

    config = UpstreamConfig(
        key="remote", kind="http", display_name="Remote", url=f"https://{PUBLIC}/mcp"
    )
    service = UpstreamService([config])
    connection = await service._build_connection(config)  # noqa: SLF001
    assert connection.transport.httpx_client_factory is mcp_client_factory  # type: ignore[attr-defined]


async def test_upstream_mcp_traffic_reaches_the_gateway(
    routed: FakeRoutes, gateway: FakeGateway
) -> None:
    from fastmcp import Client
    from fastmcp.client.transports import StreamableHttpTransport

    transport = StreamableHttpTransport(
        f"http://{PUBLIC}/mcp", httpx_client_factory=mcp_client_factory
    )
    with pytest.raises(Exception):  # noqa: B017 - the gateway is no MCP server
        async with Client(transport, timeout=1, init_timeout=1):
            pass
    _reached(gateway, f"POST http://{PUBLIC}/mcp")


# ---------------------------------------------------- clients with a guard


async def test_agent_targets_tunnel_to_the_checked_address(
    routed: FakeRoutes, gateway: FakeGateway
) -> None:
    from palaia_hub.targets.service import default_client_factory

    factory = default_client_factory()
    client = factory(False)
    with pytest.raises(httpx.ProxyError):
        await client.post(f"https://{PUBLIC}/hook", content=b"{}")
    assert gateway.asked == [f"{PUBLIC}:443"]
    assert gateway.auth == [basic()]
    assert isinstance(client._transport, RoutedTransport)  # noqa: SLF001
    await client.aclose()


async def test_agent_targets_still_refuse_the_local_network(
    routed: FakeRoutes, gateway: FakeGateway
) -> None:
    from palaia_hub.credentials.addresses import PrivateAddress
    from palaia_hub.targets.service import default_client_factory

    client = default_client_factory()(False)
    with pytest.raises((httpx.ConnectError, PrivateAddress)):
        await client.post("https://127.0.0.1:9/hook", content=b"{}")
    assert gateway.asked == []
    await client.aclose()


def _credential_client(answers: dict[str, list[tuple[str, int]]]) -> httpx.AsyncClient:
    from palaia_hub.credentials import TestSeam
    from palaia_hub.credentials.engine import GatewayEngine

    return GatewayEngine._new_client(True, False, TestSeam(resolve=answers), 5.0)  # noqa: SLF001


async def test_credential_gateway_tunnels_to_the_checked_address(
    routed: FakeRoutes, gateway: FakeGateway
) -> None:
    client = _credential_client({"api.example.com": [(PUBLIC, 443)]})
    with pytest.raises(httpx.ProxyError):
        await client.get("https://api.example.com/v1")
    assert gateway.asked == [f"{PUBLIC}:443"], "the gateway was asked for the name"
    assert gateway.auth == [basic()]
    await client.aclose()


@pytest.mark.parametrize(
    "answers",
    [
        [("10.0.0.5", 443)],
        [(PUBLIC, 443), ("10.0.0.5", 443)],
    ],
    ids=["local", "mixed"],
)
async def test_credential_gateway_refuses_a_name_in_the_network(
    routed: FakeRoutes, gateway: FakeGateway, answers: list[tuple[str, int]]
) -> None:
    from palaia_hub.credentials.addresses import PrivateAddress

    client = _credential_client({"inside.example.com": answers})
    with pytest.raises(PrivateAddress):
        await client.get("https://inside.example.com/v1")
    assert gateway.asked == []
    await client.aclose()


async def test_upstream_sign_in_tunnels_to_the_checked_address(
    routed: FakeRoutes, gateway: FakeGateway
) -> None:
    from palaia_hub.upstream.oauth_protocol import sign_in_client

    async def resolve(host: str, port: int) -> list[tuple[str, int]]:
        return {"auth.example.com": [(PUBLIC, port)]}.get(host, [("10.0.0.5", port)])

    async with sign_in_client("https://mcp.example.com/mcp", resolve=resolve) as client:
        with pytest.raises(httpx.ProxyError):
            await client.get("https://auth.example.com/.well-known/oauth-authorization-server")
        assert gateway.asked == [f"{PUBLIC}:443"]
        with pytest.raises(httpx.ConnectError):
            await client.get("https://evil.example.com/token")
    assert gateway.asked == [f"{PUBLIC}:443"], "a name in the network reached the gateway"


async def test_client_metadata_documents_are_fetched_pinned_through_the_route(
    routed: FakeRoutes, gateway: FakeGateway, monkeypatch: pytest.MonkeyPatch
) -> None:
    import fastmcp.server.auth.ssrf as ssrf
    from fastmcp.server.auth.ssrf import SSRFFetchError

    from palaia_hub.oauth.cimd import fetch_document

    async def resolve(hostname: str, port: int = 443) -> list[str]:
        return [PUBLIC]

    monkeypatch.setattr(ssrf, "resolve_hostname", resolve)
    with pytest.raises(SSRFFetchError):
        await fetch_document("https://client.example.com/meta.json")
    assert gateway.asked == [f"{PUBLIC}:443"]


async def test_client_metadata_documents_refuse_the_network_before_the_route(
    routed: FakeRoutes, gateway: FakeGateway, monkeypatch: pytest.MonkeyPatch
) -> None:
    import fastmcp.server.auth.ssrf as ssrf
    from fastmcp.server.auth.ssrf import SSRFError

    from palaia_hub.oauth.cimd import fetch_document

    async def resolve(hostname: str, port: int = 443) -> list[str]:
        return ["10.0.0.5"]

    monkeypatch.setattr(ssrf, "resolve_hostname", resolve)
    with pytest.raises(SSRFError):
        await fetch_document("https://client.example.com/meta.json")
    assert gateway.asked == []


async def test_client_metadata_documents_on_the_direct_route_use_fastmcps_fetch(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    from palaia_hub.oauth import cimd

    asked: list[str] = []

    async def fetch(url: str, **kwargs: Any) -> bytes:
        asked.append(url)
        return b"{}"

    monkeypatch.setattr(cimd, "ssrf_safe_fetch", fetch)
    assert await cimd.fetch_document("https://client.example.com/meta.json") == b"{}"
    assert asked == ["https://client.example.com/meta.json"]


# --------------------------------------------------------------- git push


def _vault_remotes(tmp_path: Path) -> Any:
    from palaia_hub.upstream.secrets import SecretStore
    from palaia_hub.vault_remote import VaultRemotes

    root = tmp_path / "vaults" / "work"
    root.mkdir(parents=True)
    for args in (
        ["init", "-q", "--initial-branch=main"],
        [
            "-c",
            "user.name=t",
            "-c",
            "user.email=t@example.invalid",
            "commit",
            "-q",
            "--allow-empty",
            "-m",
            "first",
        ],
    ):
        subprocess.run(["git", "-C", str(root), *args], check=True)  # noqa: S603, S607
    secrets = SecretStore(tmp_path / "home")
    remotes = VaultRemotes(tmp_path / "home", secrets, lambda: {"work": root})
    remotes.configure("work", url=f"https://{PUBLIC}/you/notes.git", token="ghp_testtoken")
    return remotes, secrets


def test_vault_push_goes_through_the_route(
    routed: FakeRoutes, gateway: FakeGateway, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    from palaia_hub.vault_remote import VaultRemoteError

    monkeypatch.setenv("HOME", str(tmp_path))
    monkeypatch.setenv("GIT_CONFIG_NOSYSTEM", "1")
    remotes, secrets = _vault_remotes(tmp_path)
    try:
        with pytest.raises(VaultRemoteError) as caught:
            remotes.push("work", trigger="test")
    finally:
        secrets.close()
    assert gateway.asked[:1] == [f"{PUBLIC}:443"]
    assert gateway.auth[:1] == [basic()]
    assert PASSWORD not in str(caught.value)


def test_vault_push_on_an_unavailable_route_does_not_run(
    routed: FakeRoutes, gateway: FakeGateway, tmp_path: Path
) -> None:
    from palaia_hub.vault_remote import VaultRemoteError

    routed.route = HubRoute(kind="tailscale", error="the exit node home-router is offline")
    remotes, secrets = _vault_remotes(tmp_path)
    try:
        with pytest.raises(VaultRemoteError, match="home-router is offline"):
            remotes.push("work", trigger="test")
    finally:
        secrets.close()
    assert gateway.asked == []


# ------------------------------------------------------------------- guard

#: Clients that only ever talk to local sockets or to the hub itself, and
#: so are not built on the routed transport: ``(file, what)``.
LOCAL_ONLY = {
    # The add-on supervisor's unix socket.
    ("supervisor/docker_api.py", "httpx.AsyncClient"),
    ("market/supervisor_client.py", "httpx.AsyncClient"),
    # An API-key session's MCP client to the hub's own loopback endpoint.
    ("aitools/api_runner.py", "StreamableHttpTransport"),
}

_ROUTED_TRANSPORTS = {"wrap", "routed_transport"}


def _call_name(node: ast.Call) -> str | None:
    func = node.func
    if isinstance(func, ast.Attribute) and isinstance(func.value, ast.Name):
        return f"{func.value.id}.{func.attr}"
    if isinstance(func, ast.Name):
        return func.id
    return None


def _routed(node: ast.Call) -> bool:
    for keyword in node.keywords:
        if keyword.arg == "transport" and isinstance(keyword.value, ast.Call):
            return _call_name(keyword.value) in _ROUTED_TRANSPORTS
        if keyword.arg == "httpx_client_factory":
            return True
    return False


def test_every_outbound_client_is_routed_or_known_to_be_local() -> None:
    root = Path(palaia_hub.__file__).parent
    found: set[tuple[str, str]] = set()
    unrouted: list[str] = []
    for path in sorted(root.rglob("*.py")):
        relative = path.relative_to(root).as_posix()
        if relative.startswith("netroute/"):
            continue
        tree = ast.parse(path.read_text(encoding="utf-8"))
        for node in ast.walk(tree):
            if not isinstance(node, ast.Call):
                continue
            name = _call_name(node)
            if name in ("httpx.AsyncClient", "httpx.Client"):
                kind = name
            elif name in ("StreamableHttpTransport", "SSETransport"):
                kind = name
            elif name == "ssrf_safe_fetch" and relative != "oauth/cimd.py":
                kind = name
            else:
                continue
            if _routed(node):
                continue
            found.add((relative, kind))
            if (relative, kind) not in LOCAL_ONLY:
                unrouted.append(f"{relative}:{node.lineno} {kind}")
    assert unrouted == [], (
        "outbound clients not on the hub's route (use routed_client(), wrap() or "
        "mcp_client_factory from palaia_hub.netroute.transport): " + ", ".join(unrouted)
    )
    assert found == LOCAL_ONLY, f"stale entries in LOCAL_ONLY: {LOCAL_ONLY - found}"
