"""SPEC-709 "Consistency": what the owner wants, what the gateway runs and
what each component uses stay in line in every path (issue #1269).

A component never uses a route the owner no longer wants, the status never
claims more than is applied, and a route credential always belongs to the
address it is stored with: a failed or late gateway answer, concurrent
saves and a save cut off by a process end included.
"""

from __future__ import annotations

import asyncio
import base64
import json
import threading
from pathlib import Path
from typing import Any
from urllib.parse import urlsplit

import httpx
import pytest
import yaml
from fastapi import FastAPI

from palaia_hub.netroute.api import build_network_router
from palaia_hub.netroute.common import PROXY_PASSWORD_SECRET
from palaia_hub.netroute.gateway import RouteGateway, parse_config
from palaia_hub.netroute.provider import RouteUnavailable
from palaia_hub.netroute.service import NetworkRouteService
from palaia_hub.netroute.settings import NetworkSettings
from palaia_hub.upstream.secrets import SecretStore

from .test_service import FakeAddons, FakeRuntime, _addon, _service

pytestmark = pytest.mark.anyio

A_URL = "http://a.example.net:3128"
B_URL = "http://b.example.net:3128"


class RefusingRuntime(FakeRuntime):
    """A supervisor that cannot apply a new configuration (the old gateway
    keeps running) but can still remove the gateway."""

    refuse: bool = False

    async def put_route(self, config: dict[str, Any] | None) -> Any:
        if self.refuse and config is not None:
            raise RuntimeError("the supervisor could not recreate the gateway")
        return await super().put_route(config)


async def _gateway_answer(config: dict[str, Any], proxy_url: str) -> int:
    """The status a gateway running ``config`` answers a ``CONNECT`` made
    with the credential in ``proxy_url`` (407: the credential is refused).
    Nothing is dialed: names do not resolve and every dial fails."""

    async def no_name(host: str) -> list[str]:
        raise OSError(f"no such name {host}")

    async def no_dial(host: str, port: int) -> Any:
        raise OSError("no dial in this test")

    gateway = RouteGateway(
        parse_config(json.dumps(config)),
        host="127.0.0.1",
        port=0,
        address_service_url="http://address.example/cdn-cgi/trace",
        resolver=no_name,
        direct_dialer=no_dial,
        upstream_dialer=no_dial,
        own_networks=lambda: [],
        probe_interval=3600,
    )
    await gateway.start()
    try:
        parts = urlsplit(proxy_url)
        token = base64.b64encode(f"{parts.username}:{parts.password}".encode()).decode()
        reader, writer = await asyncio.open_connection("127.0.0.1", gateway.port)
        try:
            writer.write(
                b"CONNECT example.com:443 HTTP/1.1\r\nHost: example.com:443\r\n"
                b"Proxy-Authorization: Basic " + token.encode() + b"\r\n\r\n"
            )
            await writer.drain()
            reply = await asyncio.wait_for(reader.readuntil(b"\r\n\r\n"), 10)
        finally:
            writer.close()
        return int(reply.split(b" ")[1])
    finally:
        await gateway.close()


async def test_containers_cannot_keep_the_old_route_when_a_switch_does_not_get_through(
    tmp_path: Path,
) -> None:
    """#1269 item 1: proxy A to proxy B, and the supervisor cannot apply B.
    The add-on and script steps keep the gateway's alias, so their access
    must be bound to the route itself: the old gateway refuses what they
    are handed for B, it is removed so nothing still holding A's credential
    goes out through A, and no new script step gets a route."""
    runtime = RefusingRuntime()
    service = _service(
        tmp_path,
        NetworkSettings(route="proxy", proxy_url=A_URL, proxy_username="alice"),
        runtime=runtime,
        addons=FakeAddons([_addon("browser")]),
    )
    await service.apply()
    config_a = runtime.running
    assert config_a is not None
    env_a = await service.addon_route_env("browser", "env")
    assert env_a is not None
    assert await _gateway_answer(config_a, env_a["HTTPS_PROXY"]) != 407

    runtime.refuse = True
    await service.change(
        NetworkSettings(route="proxy", proxy_url=B_URL, proxy_username="alice"),
        {PROXY_PASSWORD_SECRET: "b-password"},
    )
    env_b = await service.addon_route_env("browser", "env")
    assert env_b is not None
    # A gateway still running A refuses what the add-on gets for B.
    assert await _gateway_answer(config_a, env_b["HTTPS_PROXY"]) == 407
    # The gateway that still ran A is gone: nothing goes out through A.
    assert runtime.running is None
    with pytest.raises(RouteUnavailable):
        await service.job_route_env()

    runtime.refuse = False
    await service.reapply_if_needed()
    config_b = runtime.running
    assert config_b is not None and config_b["proxy"]["url"] == B_URL
    assert await _gateway_answer(config_b, env_b["HTTPS_PROXY"]) != 407
    # Credentials handed out for A do not open B either.
    assert await _gateway_answer(config_b, env_a["HTTPS_PROXY"]) == 407
    assert await service.job_route_env() is not None


class SlowStatus(FakeRuntime):
    """``route_status`` answers only once the test lets it."""

    def __init__(self) -> None:
        super().__init__()
        self.asked = asyncio.Event()
        self.answer = asyncio.Event()

    async def route_status(self) -> Any:
        self.asked.set()
        await self.answer.wait()
        return await super().route_status()


async def test_a_late_status_answer_does_not_release_the_old_route(tmp_path: Path) -> None:
    """#1269 item 2: a status request starts under A, the switch to B fails
    meanwhile, and the late answer (the gateway still runs A) must not hand
    A's address out again."""
    runtime = SlowStatus()
    service = _service(tmp_path, NetworkSettings(route="proxy", proxy_url=A_URL), runtime=runtime)
    await service.apply()
    assert service.hub_route().proxy_url is not None
    service._gateway.address = None  # type: ignore[attr-defined] - as after a Docker restart

    refresh = asyncio.create_task(service.refresh_gateway())
    await runtime.asked.wait()
    runtime.fail = True
    await service.change(
        NetworkSettings(route="proxy", proxy_url=B_URL), {PROXY_PASSWORD_SECRET: "b-password"}
    )
    runtime.fail = False
    runtime.answer.set()
    await refresh

    assert runtime.running is not None and runtime.running["proxy"]["url"] == A_URL
    hub = service.hub_route()
    assert hub.proxy_url is None and hub.error
    with pytest.raises(RouteUnavailable):
        await service.helper_route("claude")
    assert service.needs_reapply


def _router_app(service: NetworkRouteService, store: SecretStore) -> FastAPI:
    app = FastAPI()
    app.include_router(build_network_router(service, store))
    return app


def _network_service(tmp_path: Path, store: SecretStore, runtime: FakeRuntime) -> Any:
    config = tmp_path / "config.yaml"
    if not config.exists():
        config.write_text("mode: open\n", encoding="utf-8")
    raw = yaml.safe_load(config.read_text(encoding="utf-8")) or {}
    service = NetworkRouteService(
        settings=NetworkSettings.model_validate(raw.get("network") or {}),
        config_path=config,
        home=tmp_path,
        secret_store=store,
        runtime=runtime,
    )
    return service


def _body(service: NetworkRouteService, url: str, password: str) -> dict[str, Any]:
    return {
        "route": "proxy",
        "proxy_url": url,
        "proxy_password": password,
        "revision": service.revision,
    }


async def test_concurrent_saves_never_pair_one_proxy_with_the_others_password(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """#1269 item 3: two dashboard tabs save different proxies at once. The
    first one's address write is slow; the second must not swap its
    password in underneath, and as it starts from settings that are no
    longer the current ones, it is refused. Two changes that do not say
    where they start from (the service's own) keep their pairs as well."""
    store = SecretStore(tmp_path)
    runtime = FakeRuntime()
    service = _network_service(tmp_path, store, runtime)
    from palaia_hub.modes import patch

    real = patch.replace_config_section
    second = threading.Event()
    calls = {"n": 0}

    def slow_first(path: Path, section: str, body: str) -> Any:
        calls["n"] += 1
        if calls["n"] == 1:
            # The first save waits until the second one wrote (or gives up
            # after a second when the second one waits for it).
            second.wait(1.0)
        else:
            second.set()
        return real(path, section, body)

    monkeypatch.setattr(patch, "replace_config_section", slow_first)
    async with httpx.AsyncClient(
        transport=httpx.ASGITransport(app=_router_app(service, store)), base_url="http://hub"
    ) as http:
        first, other = await asyncio.gather(
            http.put("/api/network", json=_body(service, A_URL, "password-a")),
            http.put("/api/network", json=_body(service, B_URL, "password-b")),
        )
    assert sorted([first.status_code, other.status_code]) == [200, 409]
    await asyncio.gather(
        *(
            service.change(
                NetworkSettings(route="proxy", proxy_url=url), {PROXY_PASSWORD_SECRET: password}
            )
            for url, password in ((B_URL, "password-b"), (A_URL, "password-a"))
        )
    )
    pairs = {A_URL: "password-a", B_URL: "password-b"}
    for config in runtime.configs:
        assert config is not None
        assert config["proxy"]["password"] == pairs[config["proxy"]["url"]]
    saved = NetworkSettings.model_validate(
        yaml.safe_load((tmp_path / "config.yaml").read_text(encoding="utf-8"))["network"]
    )
    assert saved.proxy_url is not None
    assert service.gateway_config()["proxy"]["password"] == pairs[saved.proxy_url]


class ProcessEnd(BaseException):
    """The hub's process ending in the middle of a save."""


async def test_a_proxy_with_port_0_is_not_saved(tmp_path: Path) -> None:
    """#1259: the gateway refuses port 0, so it is not stored either."""
    store = SecretStore(tmp_path)
    service = _network_service(tmp_path, store, FakeRuntime())
    async with httpx.AsyncClient(
        transport=httpx.ASGITransport(app=_router_app(service, store)), base_url="http://hub"
    ) as http:
        refused = await http.put(
            "/api/network", json=_body(service, "http://192.0.2.1:0", "password-a")
        )
    assert refused.status_code == 422
    assert "between 1 and 65535" in refused.json()["detail"]
    assert service.settings.proxy_url is None
    assert service.credential("network-proxy-password") is None


async def test_a_save_cut_off_between_its_writes_keeps_address_and_password_together(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """#1269 item 3: the process ends after the new password but before the
    new address reached ``config.yaml``. After the restart the route still
    pairs the old address with the old password."""
    store = SecretStore(tmp_path)
    service = _network_service(tmp_path, store, FakeRuntime())
    async with httpx.AsyncClient(
        transport=httpx.ASGITransport(app=_router_app(service, store)), base_url="http://hub"
    ) as http:
        saved = await http.put("/api/network", json=_body(service, A_URL, "password-a"))
        assert saved.status_code == 200, saved.text
        from palaia_hub.modes import patch

        def process_end(path: Path, section: str, body: str) -> Any:
            raise ProcessEnd

        monkeypatch.setattr(patch, "replace_config_section", process_end)
        with pytest.raises(ProcessEnd):
            await http.put("/api/network", json=_body(service, B_URL, "password-b"))

    restarted = _network_service(tmp_path, SecretStore(tmp_path), FakeRuntime())
    await restarted.start()
    config = restarted.gateway_config()
    assert config["proxy"] == {"url": A_URL, "username": None, "password": "password-a"}
    assert restarted.gateway_config()["proxy"]["password"] != "password-b"
    assert PROXY_PASSWORD_SECRET  # the owner-facing name stays the same


async def test_an_add_on_counts_as_on_its_route_only_once_its_container_is(
    tmp_path: Path,
) -> None:
    """#1269 item 5: a switch from direct to the proxy that leaves the
    container as it was (palaia could not rebuild how it was started) is
    no success. The status calls an add-on enforced only once the
    supervisor confirmed its container has the route the owner wants and
    the gateway runs it."""
    addons = FakeAddons([_addon("busy"), _addon("calm")])
    runtime = FakeRuntime()
    service = _service(tmp_path, NetworkSettings(), addons=addons, runtime=runtime)
    await service.apply()
    stuck = addons.routes["busy"]

    await service.change(
        NetworkSettings(route="proxy", proxy_url=B_URL), {PROXY_PASSWORD_SECRET: "b-password"}
    )
    addons.routes["busy"] = stuck  # its container did not change
    rows = {row["id"]: row for row in (await service.status())["components"]}
    assert rows["addon:busy"]["enforced"] is not True
    assert rows["addon:busy"]["state"] == "failing"
    assert rows["addon:calm"]["enforced"] is True

    # The gateway stops running the route: nothing is enforced any more.
    runtime.running = None
    rows = {row["id"]: row for row in (await service.status())["components"]}
    assert rows["addon:calm"]["enforced"] is not True
