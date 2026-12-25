"""SPEC-709: the network route service — gateway config, provider, status."""

from __future__ import annotations

import asyncio
import json
import logging
from dataclasses import dataclass, field
from pathlib import Path
from types import SimpleNamespace
from typing import Any
from urllib.parse import urlsplit

import httpx
import pytest

from palaia_hub.netroute.common import (
    AI_TOOLS,
    GATEWAY_ALIAS,
    NO_PROXY,
    PROXY_PASSWORD_SECRET,
    TAILSCALE_AUTH_KEY_SECRET,
    gateway_password,
    route_binding,
    status_token,
)
from palaia_hub.netroute.gateway import parse_config
from palaia_hub.netroute.provider import ProcessRoute, RouteUnavailable
from palaia_hub.netroute.service import (
    CONTAINER_NO_PROXY,
    KEY_FILENAME,
    NetworkRouteRuntime,
    NetworkRouteService,
    migrate_addon_routes,
    parse_address,
)
from palaia_hub.netroute.settings import NetworkSettings
from palaia_hub.supervisor.policy import gateway_config_hash, gateway_config_json
from palaia_hub.upstream.secrets import SecretStore

pytestmark = pytest.mark.anyio

PROXY_PW = "proxy-pw-must-not-leak"
AUTH_KEY = "tskey-auth-must-not-leak"


@dataclass
class FakeRuntime:
    """The supervisor's gateway calls: the gateway runs the last
    configuration a put got through, and reports its hash as the real
    supervisor does (its label)."""

    address: str | None = "172.30.0.2"
    configs: list[dict[str, Any] | None] = field(default_factory=list)
    fail: bool = False
    running: dict[str, Any] | None = None

    async def put_route(self, config: dict[str, Any] | None) -> Any:
        if self.fail:
            raise RuntimeError("supervisor down")
        self.configs.append(config)
        self.running = config
        return self._status()

    async def route_status(self) -> Any:
        if self.fail:
            raise RuntimeError("supervisor down")
        return self._status()

    def _status(self) -> Any:
        if self.running is None:
            return SimpleNamespace(state="missing", address=None, port=3128, config=None)
        config = gateway_config_hash(gateway_config_json(self.running))
        return SimpleNamespace(state="running", address=self.address, port=3128, config=config)


@dataclass
class FakeAddons:
    components: list[Any] = field(default_factory=list)
    applied: int = 0
    rechecked: int = 0
    #: Add-ons apply_routes could not put on their route, with the reason.
    failures: dict[str, str] = field(default_factory=dict)
    #: The provider whose routes apply_routes puts the add-ons on.
    provider: Any = None
    #: The route each add-on's container was confirmed on (its fingerprint).
    routes: dict[str, str | None] = field(default_factory=dict)

    def route_components(self) -> list[Any]:
        return self.components

    async def recheck_routes(self) -> None:
        self.rechecked += 1

    async def apply_routes(self) -> None:
        from palaia_hub.supervisor.policy import AddonRoute

        self.applied += 1
        for component in self.components:
            key = component.addon_key
            if key in self.failures:
                self.routes.pop(key, None)
                continue
            if self.provider is not None:
                env = await self.provider.addon_route_env(key, component.mode)
                self.routes[key] = None if env is None else AddonRoute(env=env).fingerprint()
        if self.failures:
            raise RuntimeError("palaia could not put these add-ons on the network route")

    def route_failures(self) -> dict[str, str]:
        return dict(self.failures)

    def applied_routes(self) -> dict[str, str | None]:
        return dict(self.routes)


def _store(home: Path, secrets: dict[str, str]) -> SecretStore:
    store = SecretStore(home)
    for name, value in secrets.items():
        store.put(name, value)
    return store


def _password(service: NetworkRouteService, user: str, kind: str) -> str:
    """The credential a gateway running the service's configuration expects."""
    config = service.gateway_config()
    assert config is not None
    return gateway_password(service.key, user, route_binding(config, kind))


def _addon(key: str, mode: str = "env") -> Any:
    return SimpleNamespace(addon_key=key, upstream_key=key, name=key.title(), mode=mode)


def _service(
    tmp_path: Path,
    settings: NetworkSettings,
    *,
    runtime: FakeRuntime | None = None,
    addons: FakeAddons | None = None,
    store: SecretStore | None = None,
    gateway: dict[str, Any] | None = None,
    helper: Any = None,
    address: str = "198.51.100.7",
) -> NetworkRouteService:
    if store is None:
        store = _store(
            tmp_path, {PROXY_PASSWORD_SECRET: PROXY_PW, TAILSCALE_AUTH_KEY_SECRET: AUTH_KEY}
        )
    seen: dict[str, Any] = {"requests": []}

    def handler(request: httpx.Request) -> httpx.Response:
        seen["requests"].append(request)
        if request.url.host == "www.cloudflare.com":
            return httpx.Response(200, text=f"fl=1\nip={address}\nts=1\n")
        if request.url.path in ("/status", "/probe"):
            assert request.headers["authorization"] == f"Bearer {status_token(service.key)}"
            return httpx.Response(200, json=gateway or {"routes": {}, "users": {}})
        return httpx.Response(404)

    service = NetworkRouteService(
        settings=settings,
        config_path=None,
        home=tmp_path,
        secret_store=store,
        runtime=runtime if runtime is not None else FakeRuntime(),
        helper=helper,
        http_factory=lambda: httpx.AsyncClient(transport=httpx.MockTransport(handler)),
        routed_http_factory=lambda: httpx.AsyncClient(transport=httpx.MockTransport(handler)),
    )
    service.set_addon_routes(addons)
    if addons is not None:
        addons.provider = service
    service._seen = seen  # type: ignore[attr-defined]
    # As at the hub's start: what the store holds is taken for the address.
    assert service._credentials is not None
    service._settled = service._credentials.settle(settings, service.key)
    return service


async def test_direct_everywhere_runs_no_gateway(tmp_path: Path) -> None:
    runtime = FakeRuntime()
    addons = FakeAddons([_addon("browser")])
    service = _service(tmp_path, NetworkSettings(), runtime=runtime, addons=addons)
    await service.apply()
    assert runtime.configs == [None]
    assert addons.applied == 1
    assert service.hub_route().kind == "direct"
    assert service.hub_route().proxy_url is None
    assert await service.helper_route("claude") is None
    assert await service.addon_route_env("browser", "env") is None
    assert await service.job_route_env() is None


async def test_the_route_key_is_kept_private_and_stable(tmp_path: Path) -> None:
    first = _service(tmp_path, NetworkSettings())
    second = _service(tmp_path, NetworkSettings())
    assert first.key == second.key
    path = tmp_path / KEY_FILENAME
    assert path.stat().st_mode & 0o077 == 0


async def test_gateway_config_lists_routes_and_secrets_only_for_routes_in_use(
    tmp_path: Path,
) -> None:
    settings = NetworkSettings(
        route="proxy",
        proxy_url="socks5://proxy.example.net:1080",
        proxy_username="alice",
        tailscale_exit_node="home-router",
        overrides={"aitool:agy": "tailscale", "hub": "direct"},
    )
    service = _service(tmp_path, settings, addons=FakeAddons([_addon("browser")]))
    config = service.gateway_config()
    assert config is not None
    assert config["default"] == "proxy"
    assert config["routes"] == {"aitool-agy": "tailscale", "hub": "direct"}
    assert config["proxy"] == {
        "url": "socks5://proxy.example.net:1080",
        "username": "alice",
        "password": PROXY_PW,
    }
    assert config["tailscale"]["exit_node"] == "home-router"
    assert config["tailscale"]["auth_key"] == AUTH_KEY
    # Only proxy in use: no Tailscale section, no auth key handed out.
    only_proxy = _service(
        tmp_path,
        settings.model_copy(update={"overrides": {}}),
    ).gateway_config()
    assert only_proxy is not None and only_proxy["tailscale"] is None
    assert AUTH_KEY not in json.dumps(only_proxy)


async def test_hub_route_points_at_the_gateway_with_its_credential(tmp_path: Path) -> None:
    service = _service(
        tmp_path, NetworkSettings(route="proxy", proxy_url="http://proxy.example.net:3128")
    )
    await service.apply()
    route = service.hub_route()
    assert route.kind == "proxy"
    assert route.proxy_url == (f"http://hub:{_password(service, 'hub', 'proxy')}@172.30.0.2:3128")
    assert PROXY_PW not in route.proxy_url


async def test_no_gateway_means_fail_closed_never_direct(tmp_path: Path) -> None:
    runtime = FakeRuntime(fail=True)
    service = _service(
        tmp_path,
        NetworkSettings(route="proxy", proxy_url="http://proxy.example.net:3128"),
        runtime=runtime,
    )
    await service.apply()
    hub = service.hub_route()
    assert hub.kind == "proxy" and hub.proxy_url is None and hub.error
    with pytest.raises(RouteUnavailable):
        await service.helper_route("codex")
    # Containers point at the gateway's alias: nothing else answers it.
    env = await service.addon_route_env("x", "env")
    assert env is not None and f"@{GATEWAY_ALIAS}:3128" in env["HTTPS_PROXY"]


async def test_a_failed_route_change_never_leaves_through_the_old_route(
    tmp_path: Path,
) -> None:
    """Proxy A to proxy B while the supervisor does not answer: the gateway
    still runs A, so nothing uses it (fail closed), the status says so, and
    the change is applied again until it is through."""
    runtime = FakeRuntime()
    addons = FakeAddons([_addon("browser")])
    gateway = {"routes": {"proxy": {"state": "reachable", "address": "203.0.113.1"}}, "users": {}}
    service = _service(
        tmp_path,
        NetworkSettings(route="proxy", proxy_url="http://a.example.net:3128"),
        runtime=runtime,
        addons=addons,
        gateway=gateway,
    )
    await service.apply()
    assert service.hub_route().proxy_url is not None
    assert not service.needs_reapply

    runtime.fail = True
    await service.change(
        NetworkSettings(route="proxy", proxy_url="http://b.example.net:3128"),
        {PROXY_PASSWORD_SECRET: "b-password"},
    )
    runtime.fail = False  # it answers again, but nothing applied B yet
    assert runtime.running is not None
    assert runtime.running["proxy"]["url"] == "http://a.example.net:3128"
    for _ in range(2):  # also once the status asked the supervisor again
        hub = service.hub_route()
        assert hub.proxy_url is None and hub.error
        with pytest.raises(RouteUnavailable):
            await service.helper_route("claude")
        status = await service.status()
        assert status["gateway"]["state"] == "unavailable"
        assert status["routes"]["proxy"]["state"] == "unreachable"
        assert status["routes"]["proxy"]["address"] is None
        rows = {row["id"]: row for row in status["components"]}
        assert rows["hub"]["state"] == "failing"
        assert rows["addon:browser"]["state"] == "failing"
    assert service.needs_reapply

    await service.reapply_if_needed()
    assert runtime.running["proxy"]["url"] == "http://b.example.net:3128"
    assert service.hub_route().proxy_url is not None
    assert not service.needs_reapply
    assert (await service.status())["gateway"]["state"] == "running"


async def test_an_add_on_not_yet_on_its_route_is_shown_failing_and_not_enforced(
    tmp_path: Path,
) -> None:
    """A direct add-on whose switch to the proxy failed may still go out
    directly: the status never calls it enforced."""
    addons = FakeAddons([_addon("busy"), _addon("calm")])
    service = _service(tmp_path, NetworkSettings(), addons=addons)
    await service.apply()
    addons.failures = {"busy": "the add-on supervisor is not running on this server"}
    await service.change(
        NetworkSettings(route="proxy", proxy_url="http://b.example.net:3128"),
        {PROXY_PASSWORD_SECRET: "b-password"},
    )
    rows = {row["id"]: row for row in (await service.status())["components"]}
    assert rows["addon:busy"]["state"] == "failing"
    assert rows["addon:busy"]["enforced"] is False
    assert "supervisor is not running" in rows["addon:busy"]["detail"]
    assert rows["addon:calm"]["enforced"] is True
    assert service.needs_reapply

    addons.failures = {}
    await service.reapply_if_needed()
    assert not service.needs_reapply
    rows = {row["id"]: row for row in (await service.status())["components"]}
    assert rows["addon:busy"]["enforced"] is True
    assert rows["addon:busy"]["state"] != "failing"


async def test_helper_route_has_tag_and_no_proxy(tmp_path: Path) -> None:
    service = _service(
        tmp_path,
        NetworkSettings(overrides={"aitool:agy": "tailscale"}, tailscale_exit_node="home"),
    )
    await service.apply()
    assert await service.helper_route("claude") is None
    route = await service.helper_route("agy", tag="r1a2b3c4")
    assert route is not None
    user = "aitool-agy.r1a2b3c4"
    assert route.proxy == (f"http://{user}:{_password(service, user, 'tailscale')}@172.30.0.2:3128")
    assert route.no_proxy == NO_PROXY
    for local in ("127.0.0.0/8", "10.0.0.0/8", "100.64.0.0/10", "fd7a:115c:a1e0::/48", ".ts.net"):
        assert local in route.no_proxy


async def test_addon_env_per_mode(tmp_path: Path) -> None:
    service = _service(
        tmp_path, NetworkSettings(route="proxy", proxy_url="http://proxy.example.net:3128")
    )
    env = await service.addon_route_env("finance", "env")
    assert env is not None
    assert env["HTTPS_PROXY"] == env["https_proxy"] == env["HTTP_PROXY"]
    assert env["HTTPS_PROXY"].startswith("http://addon-finance:")
    assert env["NO_PROXY"] == env["no_proxy"] == CONTAINER_NO_PROXY
    assert env["NODE_USE_ENV_PROXY"] == "1"
    settings_env = await service.addon_route_env("browser", "settings")
    assert settings_env == {
        "ROUTE": "proxy",
        "PROXY_URL": f"http://{GATEWAY_ALIAS}:3128",
        "PROXY_USERNAME": "addon-browser",
        "PROXY_PASSWORD": _password(service, "addon-browser", "proxy"),
    }
    assert PROXY_PW not in json.dumps([env, settings_env])
    # A script step gets the route only once the gateway runs it (#1269).
    with pytest.raises(RouteUnavailable):
        await service.job_route_env()
    await service.apply()
    job = await service.job_route_env()
    assert job is not None and job["HTTPS_PROXY"].startswith("http://hub.job:")


async def test_a_route_secret_change_reapplies(tmp_path: Path) -> None:
    runtime = FakeRuntime()
    service = _service(
        tmp_path,
        NetworkSettings(route="proxy", proxy_url="http://proxy.example.net:3128"),
        runtime=runtime,
    )
    await service.secret_changed("unrelated-secret")
    assert runtime.configs == []
    await service.secret_changed(PROXY_PASSWORD_SECRET)
    assert len(runtime.configs) == 1


async def test_update_prunes_overrides_of_removed_addons(tmp_path: Path) -> None:
    service = _service(tmp_path, NetworkSettings(), addons=FakeAddons([_addon("browser")]))
    await service.update(
        NetworkSettings(overrides={"addon:browser": "direct", "addon:gone": "direct"})
    )
    assert service.settings.overrides == {"addon:browser": "direct"}


async def test_tool_run_without_gateway_traffic_is_shown_as_ignoring_the_route(
    tmp_path: Path, caplog: pytest.LogCaptureFixture
) -> None:
    settings = NetworkSettings(route="proxy", proxy_url="http://proxy.example.net:3128")
    used = {"routes": {}, "users": {"aitool-claude.aa11": {"connections": 3, "last_at": "t1"}}}
    service = _service(tmp_path, settings, gateway=used, helper=_helper(["claude", "codex"]))
    await service.apply()
    await service.tool_used("claude", "aa11", network_expected=True)
    with caplog.at_level(logging.WARNING):
        await service.tool_used("codex", "bb22", network_expected=True)
    status = await service.status()
    rows = {row["id"]: row for row in status["components"]}
    assert rows["aitool:claude"]["state"] != "ignores"
    assert rows["aitool:claude"]["last_used_at"] == "t1"
    assert rows["aitool:codex"]["state"] == "ignores"
    assert "does not use the proxy settings" in rows["aitool:codex"]["detail"]
    # A detect-only operation is no evidence either way.
    await service.tool_used("claude", "cc33", network_expected=False)
    assert (await service.status())["components"][1]["state"] != "ignores"


async def test_old_helper_and_missing_landlock_are_shown(tmp_path: Path) -> None:
    settings = NetworkSettings(route="proxy", proxy_url="http://proxy.example.net:3128")
    old = _helper(["claude"], version="1.0.0")
    service = _service(tmp_path, settings, helper=old)
    await service.apply()
    row = next(r for r in (await service.status())["components"] if r["id"] == "aitool:claude")
    assert row["state"] == "ignores" and "too old" in row["detail"]
    weak = _helper(["claude"], enforcement=None, reason="kernel 6.1 has no Landlock rules")
    service = _service(tmp_path, settings, helper=weak)
    await service.apply()
    row = next(r for r in (await service.status())["components"] if r["id"] == "aitool:claude")
    assert row["state"] == "not_enforced" and row["enforced"] is False
    assert "kernel 6.1" in row["detail"]


async def test_addon_states(tmp_path: Path) -> None:
    settings = NetworkSettings(
        route="proxy",
        proxy_url="http://proxy.example.net:3128",
        overrides={"addon:plain": "direct"},
    )
    gateway = {
        "routes": {
            "proxy": {
                "state": "reachable",
                "target": "ignored-from-gateway",
                "address": "203.0.113.9",
                "detail": "proxy answers",
            }
        },
        "users": {"addon-busy": {"connections": 2, "last_at": "2026-12-21T10:00:00+00:00"}},
    }
    addons = FakeAddons(
        [_addon("busy"), _addon("quiet"), _addon("deaf", "ignored"), _addon("plain")]
    )
    service = _service(tmp_path, settings, addons=addons, gateway=gateway)
    await service.apply()
    status = await service.status()
    rows = {row["id"]: row for row in status["components"]}
    assert rows["addon:busy"]["state"] == "ok"
    assert rows["addon:busy"]["address"] == "203.0.113.9"
    assert rows["addon:quiet"]["state"] == "no_traffic"
    assert rows["addon:deaf"]["state"] == "ignores"
    assert rows["addon:plain"]["effective"] == "direct"
    # The target shown is palaia's own wording, never the gateway's text.
    assert status["routes"]["proxy"]["target"] == "proxy http://proxy.example.net:3128"


async def test_unreachable_route_marks_its_components_failing(tmp_path: Path) -> None:
    settings = NetworkSettings(route="tailscale", tailscale_exit_node="home-router")
    gateway = {
        "routes": {
            "tailscale": {
                "state": "unreachable",
                "detail": "the exit node home-router is offline\x1b[31m",
            }
        },
        "users": {},
    }
    service = _service(tmp_path, settings, gateway=gateway, addons=FakeAddons([_addon("x")]))
    await service.apply()
    rows = {row["id"]: row for row in (await service.status())["components"]}
    assert rows["hub"]["state"] == "failing"
    assert rows["addon:x"]["state"] == "failing"
    assert rows["hub"]["detail"] == "the exit node home-router is offline [31m"


async def test_check_measures_hub_and_tools_and_never_leaks_secrets(tmp_path: Path) -> None:
    settings = NetworkSettings(
        route="proxy",
        proxy_url="http://proxy.example.net:3128",
        proxy_username="alice",
        overrides={"aitool:codex": "direct"},
    )
    helper = _helper(["claude", "codex"])
    service = _service(tmp_path, settings, helper=helper, address="203.0.113.50")
    await service.apply()
    status = await service.status(check=True)
    rows = {row["id"]: row for row in status["components"]}
    assert rows["hub"]["state"] == "ok"
    assert rows["hub"]["address"] == "203.0.113.50"
    assert rows["aitool:claude"]["state"] == "ok"
    assert rows["aitool:claude"]["address"] == "192.0.2.10"
    assert helper.checks[0][0] == "claude" and isinstance(helper.checks[0][1], ProcessRoute)
    assert ("codex", None) in helper.checks
    assert status["routes"]["direct"]["address"] == "203.0.113.50"
    text = json.dumps(status)
    assert PROXY_PW not in text and AUTH_KEY not in text
    assert _password(service, "hub", "proxy") not in text


async def test_check_reports_a_direct_connection_that_was_not_blocked(tmp_path: Path) -> None:
    settings = NetworkSettings(route="proxy", proxy_url="http://proxy.example.net:3128")
    helper = _helper(["claude"], direct_blocked=False)
    service = _service(tmp_path, settings, helper=helper)
    await service.apply()
    rows = {row["id"]: row for row in (await service.status(check=True))["components"]}
    assert rows["aitool:claude"]["state"] == "failing"
    assert "not enforced" in rows["aitool:claude"]["detail"]


def test_parse_address() -> None:
    assert parse_address("fl=1\nip=2001:db8::5\nts=2\n") == "2001:db8::5"
    assert parse_address("nothing here") is None
    assert parse_address("ip=<script>") is None


async def test_migration_adopts_the_browser_route_once(tmp_path: Path) -> None:
    store = _store(tmp_path, {"old-proxy-pw": "browser-pw", "old-ts-key": "tskey-browser"})
    service = _service(
        tmp_path,
        NetworkSettings(),
        store=store,
        addons=FakeAddons([_addon("browser", "settings")]),
    )
    dropped: list[tuple[str, bool]] = []
    found = [
        SimpleNamespace(
            addon_key="browser",
            route="proxy",
            proxy_url="socks5://proxy.example.net:1080",
            proxy_username="bob",
            tailscale_exit_node=None,
            proxy_password_secret="old-proxy-pw",
            tailscale_auth_key_secret=None,
        )
    ]

    async def take() -> list[Any]:
        return list(found)

    async def drop(key: str, copied: bool) -> None:
        dropped.append((key, copied))
        found.clear()

    assert await migrate_addon_routes(service, take, drop, store.get) == 1
    assert service.settings.overrides == {"addon:browser": "proxy"}
    assert service.settings.route == "direct"
    assert service.settings.proxy_url == "socks5://proxy.example.net:1080"
    assert service.settings.proxy_username == "bob"
    assert store.get(PROXY_PASSWORD_SECRET) == "browser-pw"
    assert dropped == [("browser", True)]
    # Idempotent: nothing left to adopt.
    assert await migrate_addon_routes(service, take, drop, store.get) == 0


async def test_migration_keeps_an_existing_route_secret(tmp_path: Path) -> None:
    store = _store(
        tmp_path, {"old-ts-key": "tskey-browser", TAILSCALE_AUTH_KEY_SECRET: "tskey-server"}
    )
    service = _service(
        tmp_path,
        NetworkSettings(tailscale_exit_node="server-node"),
        store=store,
        addons=FakeAddons([_addon("browser", "settings")]),
    )
    dropped: list[tuple[str, bool]] = []

    async def take() -> list[Any]:
        return [
            SimpleNamespace(
                addon_key="browser",
                route="tailscale",
                proxy_url=None,
                proxy_username=None,
                tailscale_exit_node="home",
                proxy_password_secret=None,
                tailscale_auth_key_secret="old-ts-key",
            )
        ]

    async def drop(key: str, copied: bool) -> None:
        dropped.append((key, copied))

    await migrate_addon_routes(service, take, drop, store.get)
    assert service.settings.tailscale_exit_node == "server-node"
    assert store.get(TAILSCALE_AUTH_KEY_SECRET) == "tskey-server"
    assert dropped == [("browser", False)]


async def test_migration_keeps_the_old_secret_when_its_copy_does_not_read_back(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """#1242: the add-on's own secret may go only once its copy is stored."""
    store = _store(tmp_path, {"old-proxy-pw": "browser-pw"})
    service = _service(
        tmp_path,
        NetworkSettings(),
        store=store,
        addons=FakeAddons([_addon("browser", "settings")]),
    )
    dropped: list[tuple[str, bool]] = []

    async def take() -> list[Any]:
        return [
            SimpleNamespace(
                addon_key="browser",
                route="proxy",
                proxy_url="http://proxy.example.net:3128",
                proxy_username=None,
                tailscale_exit_node=None,
                proxy_password_secret="old-proxy-pw",
                tailscale_auth_key_secret=None,
            )
        ]

    async def drop(key: str, copied: bool) -> None:
        dropped.append((key, copied))

    # A write that never reached the store.
    monkeypatch.setattr(store, "write_route_credentials", lambda _writes: None)
    await migrate_addon_routes(service, take, drop, store.get)
    assert dropped == [("browser", False)]


def _direct_browser(**fields: Any) -> Any:
    item = {
        "addon_key": "browser",
        "route": "direct",
        "proxy_url": "socks5://proxy.example.net:1080",
        "proxy_username": "bob",
        "tailscale_exit_node": None,
        "proxy_password_secret": "old-proxy-pw",
        "tailscale_auth_key_secret": "old-ts-key",
    }
    return SimpleNamespace(**{**item, **fields})


async def test_migration_copies_a_direct_add_on_s_credentials_before_they_go(
    tmp_path: Path,
) -> None:
    store = _store(tmp_path, {"old-proxy-pw": "browser-pw", "old-ts-key": "tskey-browser"})
    service = _service(
        tmp_path,
        NetworkSettings(),
        store=store,
        addons=FakeAddons([_addon("browser", "settings")]),
    )
    dropped: list[tuple[str, bool]] = []

    async def take() -> list[Any]:
        return [_direct_browser(tailscale_exit_node="home-router")]

    async def drop(key: str, copied: bool) -> None:
        dropped.append((key, copied))

    assert await migrate_addon_routes(service, take, drop, store.get) == 1
    # Direct it was, direct it stays: no override, no route chosen.
    assert service.settings.overrides == {}
    assert service.settings.route == "direct"
    assert service.settings.proxy_url == "socks5://proxy.example.net:1080"
    assert service.settings.proxy_username == "bob"
    assert service.settings.tailscale_exit_node == "home-router"
    assert store.get(PROXY_PASSWORD_SECRET) == "browser-pw"
    assert store.get(TAILSCALE_AUTH_KEY_SECRET) == "tskey-browser"
    assert dropped == [("browser", True)]


async def test_migration_leaves_an_auth_key_without_an_exit_node_with_the_add_on(
    tmp_path: Path,
) -> None:
    """A credential is stored for an address; this one names none, so it is
    not copied, and therefore not deleted."""
    store = _store(tmp_path, {"old-proxy-pw": "browser-pw", "old-ts-key": "tskey-browser"})
    addons = FakeAddons([_addon("browser", "settings")])
    service = _service(tmp_path, NetworkSettings(), store=store, addons=addons)
    dropped: list[tuple[str, bool]] = []

    async def take() -> list[Any]:
        return [_direct_browser()]

    async def drop(key: str, copied: bool) -> None:
        dropped.append((key, copied))

    assert await migrate_addon_routes(service, take, drop, store.get) == 1
    assert store.get(PROXY_PASSWORD_SECRET) == "browser-pw"
    assert store.get(TAILSCALE_AUTH_KEY_SECRET) is None
    assert store.get("old-ts-key") == "tskey-browser"
    assert dropped == [("browser", False)]


async def test_migration_keeps_a_password_of_another_user_name(tmp_path: Path) -> None:
    """The same proxy with another user name is another sign-in."""
    store = _store(tmp_path, {"old-proxy-pw": "browser-pw"})
    server = NetworkSettings(proxy_url="socks5://proxy.example.net:1080", proxy_username="alice")
    addons = FakeAddons([_addon("browser", "settings")])
    service = _service(tmp_path, server, store=store, addons=addons)
    dropped: list[tuple[str, bool]] = []

    async def take() -> list[Any]:
        return [_direct_browser(tailscale_auth_key_secret=None)]

    async def drop(key: str, copied: bool) -> None:
        dropped.append((key, copied))

    assert await migrate_addon_routes(service, take, drop, store.get) == 1
    assert service.credential(PROXY_PASSWORD_SECRET) is None
    assert store.get(PROXY_PASSWORD_SECRET) is None
    assert dropped == [("browser", False)]


async def test_migration_keeps_a_password_that_belongs_to_another_proxy(
    tmp_path: Path,
) -> None:
    """The server's route has its own proxy: the add-on's password is not
    its password, so it is not copied, and therefore not deleted."""
    store = _store(tmp_path, {"old-proxy-pw": "browser-pw"})
    service = _service(
        tmp_path,
        NetworkSettings(proxy_url="http://other.example.net:3128"),
        store=store,
        addons=FakeAddons([_addon("browser", "settings")]),
    )
    dropped: list[tuple[str, bool]] = []

    async def take() -> list[Any]:
        return [_direct_browser(tailscale_auth_key_secret=None)]

    async def drop(key: str, copied: bool) -> None:
        dropped.append((key, copied))

    assert await migrate_addon_routes(service, take, drop, store.get) == 1
    assert service.settings.proxy_url == "http://other.example.net:3128"
    assert store.get(PROXY_PASSWORD_SECRET) is None
    assert store.get("old-proxy-pw") == "browser-pw"
    assert dropped == [("browser", False)]


async def test_migration_adopts_an_exit_node_given_as_ipv6_address(tmp_path: Path) -> None:
    store = _store(tmp_path, {"old-ts-key": "tskey-browser"})
    service = _service(
        tmp_path,
        NetworkSettings(),
        store=store,
        addons=FakeAddons([_addon("browser", "settings")]),
    )
    dropped: list[tuple[str, bool]] = []

    async def take() -> list[Any]:
        return [
            SimpleNamespace(
                addon_key="browser",
                route="tailscale",
                proxy_url=None,
                proxy_username=None,
                tailscale_exit_node="fd7a:115c:a1e0::1234",
                proxy_password_secret=None,
                tailscale_auth_key_secret="old-ts-key",
            )
        ]

    async def drop(key: str, copied: bool) -> None:
        dropped.append((key, copied))

    assert await migrate_addon_routes(service, take, drop, store.get) == 1
    assert service.settings.overrides == {"addon:browser": "tailscale"}
    assert service.settings.tailscale_exit_node == "fd7a:115c:a1e0::1234"
    assert dropped == [("browser", True)]


async def test_a_route_palaia_cannot_adopt_stays_with_the_add_on(tmp_path: Path) -> None:
    """Its own route settings are not dropped: the add-on keeps going out
    through its own route, never directly, and the next start tries again."""
    store = _store(tmp_path, {"old-proxy-pw": "browser-pw"})
    service = _service(
        tmp_path,
        NetworkSettings(),
        store=store,
        addons=FakeAddons([_addon("browser", "settings")]),
    )
    dropped: list[tuple[str, bool]] = []

    async def take() -> list[Any]:
        return [
            SimpleNamespace(
                addon_key="browser",
                route="proxy",
                proxy_url="ftp://proxy.example.net:21",
                proxy_username=None,
                tailscale_exit_node=None,
                proxy_password_secret="old-proxy-pw",
                tailscale_auth_key_secret=None,
            )
        ]

    async def drop(key: str, copied: bool) -> None:
        dropped.append((key, copied))

    assert await migrate_addon_routes(service, take, drop, store.get) == 0
    assert dropped == []
    assert service.settings == NetworkSettings()
    assert [info.name for info in store.names()] == ["old-proxy-pw"]
    assert store.get("old-proxy-pw") == "browser-pw"


def _helper(
    tools: list[str],
    *,
    version: str = "1.1.0",
    enforcement: str | None = "landlock",
    reason: str | None = None,
    direct_blocked: bool | None = True,
) -> Any:
    class Helper:
        def __init__(self) -> None:
            self.checks: list[tuple[str, Any]] = []
            self.last_detect = SimpleNamespace(
                helper=SimpleNamespace(
                    version=version,
                    route_enforcement=enforcement,
                    route_enforcement_reason=reason,
                ),
                tools=[SimpleNamespace(tool=t, found=True) for t in tools],
            )

        async def route_check(self, tool: str, route: Any) -> Any:
            self.checks.append((tool, route))
            return SimpleNamespace(
                enforced=route is not None and enforcement == "landlock",
                direct_blocked=direct_blocked if route is not None else None,
                via_route=SimpleNamespace(ok=True, address="192.0.2.10", error=None),
            )

    return Helper()


async def test_one_add_on_that_cannot_be_moved_does_not_keep_the_others(tmp_path: Path) -> None:
    """rc24 review B5: the next start tries the one again."""
    service = _service(
        tmp_path,
        NetworkSettings(),
        addons=FakeAddons([_addon("first", "settings"), _addon("second", "settings")]),
    )
    dropped: list[str] = []

    async def take() -> list[Any]:
        return [
            SimpleNamespace(addon_key=key, route="proxy", proxy_url="http://proxy.example.net:3128")
            for key in ("first", "second")
        ]

    async def drop(key: str, copied: bool) -> None:
        if key == "first":
            raise RuntimeError("the add-on supervisor is not running")
        dropped.append(key)

    assert await migrate_addon_routes(service, take, drop, lambda name: None) == 1
    assert dropped == ["second"]


async def _until(condition: Any) -> None:
    for _ in range(500):
        if condition():
            return
        await asyncio.sleep(0.01)
    raise AssertionError("it did not happen in time")


async def test_a_supervisor_that_comes_up_after_the_hub_still_gets_the_gateway(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """#1259: the hub starts with a stored proxy route before the supervisor
    is ready; the background work applies it once the supervisor answers,
    and again when the gateway is gone later."""
    monkeypatch.setattr(NetworkRouteRuntime, "REFRESH_SECONDS", 0.02)
    runtime = FakeRuntime(fail=True)
    addons = FakeAddons([_addon("browser")])
    service = _service(
        tmp_path,
        NetworkSettings(route="proxy", proxy_url="http://a.example.net:3128"),
        runtime=runtime,
        addons=addons,
    )
    background = NetworkRouteRuntime(service)
    await background.start()
    try:
        await _until(lambda: addons.applied >= 2)
        assert runtime.running is None and service.hub_route().proxy_url is None
        runtime.fail = False
        await _until(lambda: service.hub_route().proxy_url is not None)
        assert runtime.running is not None
        runtime.running = None  # the gateway's container is gone
        await _until(lambda: runtime.running is not None)
        # Add-ons started outside palaia are looked for all the while.
        await _until(lambda: addons.rechecked > 0)
    finally:
        await background.aclose()


async def test_add_ons_are_checked_whatever_the_gateway_s_state_is(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """rc24 review B5: an error about the gateway, or a change that still
    waits, never keeps the minute check from the add-ons."""
    monkeypatch.setattr(NetworkRouteRuntime, "REFRESH_SECONDS", 0.02)
    addons = FakeAddons([_addon("browser")])
    service = _service(tmp_path, NetworkSettings(), addons=addons)

    async def fails() -> None:
        raise OSError("no space left on device")

    monkeypatch.setattr(service, "refresh_gateway", fails)
    monkeypatch.setattr(service, "reapply_if_needed", fails)
    background = NetworkRouteRuntime(service)
    await background.start()
    try:
        await _until(lambda: addons.rechecked > 0)
        service._reapply = True
        seen = addons.rechecked
        await _until(lambda: addons.rechecked > seen + 1)
    finally:
        await background.aclose()


@pytest.mark.parametrize("server_wide", ["proxy", "tailscale"])
async def test_overrides_for_every_component_still_make_a_configuration_the_gateway_takes(
    tmp_path: Path, server_wide: str
) -> None:
    """#1259: the server-wide route is the configuration's default also when
    no component uses it, so its section must be there."""
    other = "tailscale" if server_wide == "proxy" else "proxy"
    service = _service(
        tmp_path,
        NetworkSettings.model_validate(
            {
                "route": server_wide,
                "proxy_url": "http://a.example.net:3128",
                "proxy_username": "alice",
                "tailscale_exit_node": "home-router",
                "overrides": {"hub": other, **{f"aitool:{t}": "direct" for t in AI_TOOLS}},
            }
        ),
    )
    config = service.gateway_config()
    assert config is not None
    parsed = parse_config(json.dumps(config))
    assert parsed.route_of("hub") == other
    # A component added later is on the server-wide route, and its credential
    # is bound to the same section the gateway has.
    assert parsed.route_of("addon-new") == server_wide
    env = await service.addon_route_env("new", "env")
    assert env is not None
    password = urlsplit(env["HTTPS_PROXY"]).password
    assert password == gateway_password(
        service.key, "addon-new", parsed.bindings[parsed.route_of("addon-new")]
    )
