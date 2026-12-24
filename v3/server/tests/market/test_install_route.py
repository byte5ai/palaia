"""Container add-ons on palaia's network route (SPEC-709).

The supervisor is the fake of ``test_install_container``; the route
provider is a fake that hands out an environment per add-on. Everything
on the hub's side is real: install, update, approval, reconcile, the
migration of an add-on's own route settings.
"""

from __future__ import annotations

from pathlib import Path
from typing import Any

import httpx
import pytest

from palaia_hub.market.install import ROUTE_FIELDS, MarketInstallError
from palaia_hub.netroute.provider import AddonRouteMode, DirectRoutes
from palaia_hub.serve import ProductionApp
from palaia_hub.state import faults

from .conftest import HttpUpstream
from .test_install_container import (
    DIGEST_2,
    SECRET,
    FakeSupervisor,
    _consent,
    _entry,
    _fake,
    _follow,
    _hub,
    _running,
    _update,
)
from .test_install_crash_safe import _cut_off_at, _reconciled, _restart

pytestmark = [pytest.mark.anyio, pytest.mark.integration]

KEY = "acme-tool"
PROXY_PASSWORD = "proxy-pw-7731"
AUTH_KEY = "tskey-auth-5519"


class Routes(DirectRoutes):
    """Every add-on on a proxy route, with an environment naming it."""

    def __init__(self, *, direct: bool = False, tag: str = "1") -> None:
        self.direct = direct
        self.tag = tag
        self.asked: list[tuple[str, AddonRouteMode]] = []

    async def addon_route_env(self, addon_key: str, mode: AddonRouteMode) -> dict[str, str] | None:
        self.asked.append((addon_key, mode))
        if self.direct:
            return None
        proxy = f"http://addon-{addon_key}:pw{self.tag}@palaia-route:3128"
        if mode == "settings":
            return {"ROUTE": "proxy", "PROXY_URL": proxy}
        return {"HTTPS_PROXY": proxy, "NO_PROXY": "localhost"}


def _settings_entry(upstream: HttpUpstream, entry_id: str = "acme.tool") -> dict[str, Any]:
    """An entry that takes the route through its own settings, with the six
    route fields its form had before SPEC-709."""
    body = _entry(entry_id, upstream)
    body["network_route"] = "settings"
    body["config_schema"] = {
        "type": "object",
        "properties": {
            "region": {"type": "string"},
            "route": {"type": "string", "enum": ["direct", "proxy", "tailscale"]},
            "proxy_url": {"type": "string"},
            "proxy_username": {"type": "string"},
            "proxy_password": {"type": "secret"},
            "tailscale_auth_key": {"type": "secret"},
            "tailscale_exit_node": {"type": "string"},
        },
    }
    return body


async def _install_listed(
    http: httpx.AsyncClient, production: ProductionApp, body: dict[str, Any], config: dict[str, Any]
) -> None:
    _follow(production, body)
    consent = await _consent(http, body["id"])
    response = await http.post(
        f"/api/market/entry/{body['id']}/install",
        json={"consent_token": consent["token"], "profiles": ["default"], "config": config},
    )
    assert response.status_code == 200, response.text


def _service(production: ProductionApp) -> Any:
    assert production.install_service is not None
    return production.install_service


async def test_an_install_runs_on_the_route_and_its_approval_ignores_the_route(
    tmp_path: Path, http_upstream: HttpUpstream
) -> None:
    fake = _fake(http_upstream)
    production = await _hub(tmp_path, fake)
    routes = Routes()
    _service(production).route_provider = routes
    async with _running(production) as http:
        await _install_listed(
            http,
            production,
            _entry("acme.tool", http_upstream),
            {"region": "eu", "api_key": SECRET},
        )
        _key, spec = fake.applied[-1]
        assert routes.asked == [(KEY, "env")]
        assert spec.route is not None
        assert spec.route.env["HTTPS_PROXY"].startswith("http://addon-acme-tool:")
        # The add-on's own settings are untouched; the route is beside them.
        assert spec.env == {"REGION": "eu", "API_KEY": SECRET}
        record = _service(production).installed_store.get(KEY)
        assert record.network_route == "env"
        assert record.spec == spec.fingerprint()

        # A new route: the record's approval still matches what runs.
        routes.tag = "2"
        moved = await _service(production).reconcile_containers()
        assert moved == 0
        assert not production.upstream_service.is_held(KEY)
        assert [c.addon_key for c in _service(production).route_components()] == [KEY]
        assert _service(production).route_components()[0].mode == "env"


async def test_an_add_on_without_the_network_permission_gets_no_route(
    tmp_path: Path, http_upstream: HttpUpstream
) -> None:
    fake = _fake(http_upstream)
    production = await _hub(tmp_path, fake)
    routes = Routes()
    _service(production).route_provider = routes
    async with _running(production) as http:
        body = _entry("acme.tool", http_upstream, permissions=[])
        await _install_listed(http, production, body, {"region": "eu", "api_key": SECRET})
        assert fake.applied[-1][1].route is None
        assert routes.asked == []


async def test_a_settings_entry_gets_the_route_in_its_own_words(
    tmp_path: Path, http_upstream: HttpUpstream
) -> None:
    fake = _fake(http_upstream)
    production = await _hub(tmp_path, fake)
    routes = Routes()
    _service(production).route_provider = routes
    async with _running(production) as http:
        await _install_listed(http, production, _settings_entry(http_upstream), {"region": "eu"})
        spec = fake.applied[-1][1]
        assert routes.asked == [(KEY, "settings")]
        assert spec.route is not None and spec.route.env["ROUTE"] == "proxy"
        assert _service(production).installed_store.get(KEY).network_route == "settings"
        assert _service(production).route_components()[0].mode == "settings"


async def test_apply_routes_puts_running_add_ons_on_a_changed_route(
    tmp_path: Path, http_upstream: HttpUpstream
) -> None:
    fake = _fake(http_upstream)
    production = await _hub(tmp_path, fake)
    async with _running(production) as http:
        await _install_listed(
            http,
            production,
            _entry("acme.tool", http_upstream),
            {"region": "eu", "api_key": SECRET},
        )
        assert fake.applied[-1][1].route is None
        record = _service(production).installed_store.get(KEY)

        # The same (direct) route again: the container stays as it is.
        applied = len(fake.applied)
        await _service(production).apply_routes()
        assert len(fake.applied) == applied

        _service(production).route_provider = Routes()
        await _service(production).apply_routes()
        _key, spec = fake.applied[-1]
        assert spec.route is not None
        applied = len(fake.applied)
        await _service(production).apply_routes()
        assert len(fake.applied) == applied
        assert spec.env == {"REGION": "eu", "API_KEY": SECRET}
        # Nothing about the approval changed: the record is the same.
        assert _service(production).installed_store.get(KEY) == record
        assert not production.upstream_service.is_held(KEY)

        # Back to direct.
        _service(production).route_provider = Routes(direct=True)
        await _service(production).apply_routes()
        assert fake.applied[-1][1].route is None


async def test_apply_routes_leaves_a_stopped_add_on_stopped(
    tmp_path: Path, http_upstream: HttpUpstream, monkeypatch: pytest.MonkeyPatch
) -> None:
    """A route change, or the hub's start, never starts an add-on the owner
    stopped: its next start puts it on the route."""
    fake = _fake(http_upstream)
    production = await _hub(tmp_path, fake)
    async with _running(production) as http:
        await _install_listed(
            http,
            production,
            _entry("acme.tool", http_upstream),
            {"region": "eu", "api_key": SECRET},
        )
        running = fake._status

        def stopped(key: str) -> Any:
            # As the supervisor reports a stopped container: its labels stay.
            return running(key).model_copy(update={"state": "exited", "address": None})

        monkeypatch.setattr(fake, "_status", stopped)
        applied = len(fake.applied)
        # Unchanged (direct) route, as at every hub start.
        await _service(production).apply_routes()
        # A changed route.
        _service(production).route_provider = Routes()
        await _service(production).apply_routes()
        assert len(fake.applied) == applied


async def test_apply_routes_leaves_an_add_on_palaia_did_not_approve_alone(
    tmp_path: Path, http_upstream: HttpUpstream
) -> None:
    fake = _fake(http_upstream)
    production = await _hub(tmp_path, fake)
    async with _running(production) as http:
        await _install_listed(
            http,
            production,
            _entry("acme.tool", http_upstream),
            {"region": "eu", "api_key": SECRET},
        )
        # Something else runs under its name now.
        running = fake.running[KEY]
        fake.running[KEY] = running.model_copy(update={"env": {"REGION": "us"}})
        applied = len(fake.applied)
        _service(production).route_provider = Routes()
        await _service(production).apply_routes()
        assert len(fake.applied) == applied


async def test_apply_routes_names_the_add_ons_it_could_not_put_on_the_route(
    tmp_path: Path, http_upstream: HttpUpstream
) -> None:
    fake = _fake(http_upstream)
    production = await _hub(tmp_path, fake)
    async with _running(production) as http:
        await _install_listed(
            http,
            production,
            _entry("acme.tool", http_upstream),
            {"region": "eu", "api_key": SECRET},
        )

        class Broken(DirectRoutes):
            async def addon_route_env(
                self, addon_key: str, mode: AddonRouteMode
            ) -> dict[str, str] | None:
                raise RuntimeError("the proxy route needs a proxy address")

        _service(production).route_provider = Broken()
        with pytest.raises(MarketInstallError, match="Addon Tool"):
            await _service(production).apply_routes()
        # The network status names it until it is on its route.
        failures = _service(production).route_failures()
        assert "needs a proxy address" in failures[KEY]
        _service(production).route_provider = Routes()
        await _service(production).apply_routes()
        assert _service(production).route_failures() == {}


async def test_an_add_on_that_cannot_be_rebuilt_is_not_left_on_its_direct_way_out(
    tmp_path: Path, http_upstream: HttpUpstream
) -> None:
    """#1269 item 5: a direct add-on runs with a secret deleted since. On a
    switch to the proxy palaia cannot rebuild how it was started: that is a
    failure to put it on its route, never a success, and the container,
    which still has its direct way out, is stopped until it can be put on
    its route."""
    fake = _fake(http_upstream)
    production = await _hub(tmp_path, fake)
    service = _service(production)
    async with _running(production) as http:
        await _install_listed(
            http,
            production,
            _entry("acme.tool", http_upstream),
            {"region": "eu", "api_key": SECRET},
        )
        record = service.installed_store.get(KEY)
        assert fake.applied[-1][1].route is None
        for name in record.secret_env.values():
            assert service.secret_store.delete(name)
        applied = len(fake.applied)
        service.route_provider = Routes()
        with pytest.raises(MarketInstallError, match="Addon Tool"):
            await service.apply_routes()
        assert KEY in service.route_failures()
        assert len(fake.applied) == applied
        assert KEY in fake.stopped
        # Not even `docker start` gives it back.
        assert KEY in fake.without_egress


async def _installed(
    http: httpx.AsyncClient, production: ProductionApp, upstream: HttpUpstream
) -> None:
    await _install_listed(
        http, production, _entry("acme.tool", upstream), {"region": "eu", "api_key": SECRET}
    )


async def test_an_add_on_started_outside_palaia_never_has_a_direct_way_out_on_a_route(
    tmp_path: Path, http_upstream: HttpUpstream
) -> None:
    """#1259: the route changed while the add-on was stopped, and somebody
    starts its container with Docker. It has no direct way out from the
    moment of the change, and palaia then puts it on its route."""
    fake = _fake(http_upstream)
    production = await _hub(tmp_path, fake)
    service = _service(production)
    async with _running(production) as http:
        await _installed(http, production, http_upstream)
        assert fake._status(KEY).network is True
        fake.stopped.add(KEY)
        applied = len(fake.applied)
        service.route_provider = Routes()
        await service.apply_routes()
        assert len(fake.applied) == applied  # the owner's stop stands
        assert fake._status(KEY).network is False

        await service.recheck_routes()
        assert len(fake.applied) == applied and KEY not in service.applied_routes()

        fake.stopped.discard(KEY)  # docker start
        assert fake._status(KEY).network is False
        await service.recheck_routes()
        assert fake.applied[-1][1].route is not None
        assert service.applied_routes()[KEY] == fake.applied[-1][1].route_fingerprint()

        # All confirmed: the next look asks the supervisor about none.
        fake.available = False
        await service.recheck_routes()
        assert service.route_failures() == {}


async def test_back_on_direct_a_cut_off_add_on_gets_its_way_out_again(
    tmp_path: Path, http_upstream: HttpUpstream
) -> None:
    fake = _fake(http_upstream)
    production = await _hub(tmp_path, fake)
    service = _service(production)
    async with _running(production) as http:
        await _installed(http, production, http_upstream)
        fake.stopped.add(KEY)
        routes = Routes()
        service.route_provider = routes
        await service.apply_routes()
        routes.direct = True
        await service.apply_routes()
        fake.stopped.discard(KEY)
        # It runs with the labels of the direct route, but was cut off.
        assert fake._status(KEY).network is False
        await service.recheck_routes()
        assert fake._status(KEY).network is True


async def test_a_direct_add_on_that_is_stopped_keeps_its_way_out(
    tmp_path: Path, http_upstream: HttpUpstream
) -> None:
    fake = _fake(http_upstream)
    production = await _hub(tmp_path, fake)
    async with _running(production) as http:
        await _installed(http, production, http_upstream)
        fake.stopped.add(KEY)
        await _service(production).apply_routes()
        assert fake._status(KEY).network is True


async def test_an_update_cut_off_by_a_process_end_keeps_the_new_version_s_route_mode(
    tmp_path: Path, http_upstream: HttpUpstream, monkeypatch: pytest.MonkeyPatch
) -> None:
    """#1259: the new version takes the route through its settings, the one
    before through the environment. The next start completes the update with
    the new version's way and records it."""
    fake = _fake(http_upstream)
    production = await _hub(tmp_path, fake)
    _service(production).route_provider = Routes()
    async with _running(production) as http:
        await _installed(http, production, http_upstream)
        assert _service(production).installed_store.get(KEY).network_route == "env"
        body = _entry("acme.tool", http_upstream)
        body["network_route"] = "settings"
        _follow(production, body)
        fake.digest = DIGEST_2
        _cut_off_at(monkeypatch, "_point_upstream_at")
        with pytest.raises(faults.Crash):
            await _update(http)
        assert fake.applied[-1][1].route.env["ROUTE"] == "proxy"
    monkeypatch.undo()

    restarted = await _restart(tmp_path, fake)
    _service(restarted).route_provider = Routes()
    async with _running(restarted):
        await _reconciled(restarted)
        record = _service(restarted).installed_store.get(KEY)
        assert record.pending is None and record.image.endswith(DIGEST_2)
        assert record.network_route == "settings"
        assert "ROUTE" in fake.applied[-1][1].route.env


async def test_an_unreachable_supervisor_leaves_every_add_on_listed_as_not_on_its_route(
    tmp_path: Path, http_upstream: HttpUpstream
) -> None:
    fake = _fake(http_upstream)
    production = await _hub(tmp_path, fake)
    async with _running(production) as http:
        await _install_listed(
            http,
            production,
            _entry("acme.tool", http_upstream),
            {"region": "eu", "api_key": SECRET},
        )
        _service(production).route_provider = Routes()
        fake.available = False
        with pytest.raises(MarketInstallError):
            await _service(production).apply_routes()
        assert "not running" in _service(production).route_failures()[KEY]
        fake.available = True
        await _service(production).apply_routes()
        assert _service(production).route_failures() == {}
        assert fake.applied[-1][1].route is not None


# --------------------------------------------------------------- migration


def _secret(production: ProductionApp, name: str | None) -> str | None:
    assert name is not None
    value: str | None = _service(production).secret_store.get(name)
    return value


@pytest.mark.parametrize("delete_secrets", [True, False])
async def test_an_add_on_s_own_proxy_route_is_taken_over_and_dropped(
    tmp_path: Path, http_upstream: HttpUpstream, delete_secrets: bool
) -> None:
    fake = _fake(http_upstream)
    production = await _hub(tmp_path, fake)
    service = _service(production)
    async with _running(production) as http:
        await _install_listed(
            http,
            production,
            _settings_entry(http_upstream),
            {
                "region": "eu",
                "route": "proxy",
                "proxy_url": "socks5://proxy.example.net:1080",
                "proxy_username": "u",
                "proxy_password": PROXY_PASSWORD,
            },
        )
        (found,) = await service.take_route_settings()
        assert found.addon_key == KEY and found.upstream_key == KEY
        assert found.route == "proxy"
        assert found.proxy_url == "socks5://proxy.example.net:1080"
        assert found.proxy_username == "u"
        assert found.tailscale_exit_node is None
        assert found.tailscale_auth_key_secret is None
        assert _secret(production, found.proxy_password_secret) == PROXY_PASSWORD
        # Taking changes nothing.
        assert service.installed_store.get(KEY).plain_env["ROUTE"] == "proxy"

        service.route_provider = Routes()
        await service.drop_route_settings(KEY, delete_secrets=delete_secrets)
        record = service.installed_store.get(KEY)
        assert record.plain_env == {"REGION": "eu"}
        assert record.secret_env == {}
        assert record.pending is None
        assert set(record.config_schema["properties"]) == {"region"}
        _key, spec = fake.applied[-1]
        assert spec.env == {"REGION": "eu"}
        assert spec.route is not None and spec.route.env["ROUTE"] == "proxy"
        # The record approves exactly what runs.
        assert record.spec == spec.fingerprint()
        await service.reconcile_containers()
        assert not production.upstream_service.is_held(KEY)
        stored = _secret(production, found.proxy_password_secret)
        assert stored == (None if delete_secrets else PROXY_PASSWORD)
        # The settings form no longer offers the route fields.
        listed = (await http.get("/api/market/installed")).json()[0]
        assert not set(ROUTE_FIELDS) & set(listed["config_schema"]["properties"])

        # Idempotent: nothing to take or drop again.
        applied = len(fake.applied)
        assert await service.take_route_settings() == []
        await service.drop_route_settings(KEY, delete_secrets=True)
        assert len(fake.applied) == applied


@pytest.mark.parametrize("delete_secrets", [True, False])
async def test_a_drop_cut_off_by_a_process_end_keeps_secrets_it_was_not_told_to_delete(
    tmp_path: Path,
    http_upstream: HttpUpstream,
    monkeypatch: pytest.MonkeyPatch,
    delete_secrets: bool,
) -> None:
    """#1242: the next start completes the cut-off drop and deletes the
    add-on's own proxy password only when the drop was told its copy is
    stored; otherwise it stays."""
    fake = _fake(http_upstream)
    production = await _hub(tmp_path, fake)
    service = _service(production)
    async with _running(production) as http:
        await _install_listed(
            http,
            production,
            _settings_entry(http_upstream),
            {
                "region": "eu",
                "route": "proxy",
                "proxy_url": "http://proxy.example.net:3128",
                "proxy_password": PROXY_PASSWORD,
            },
        )
        (found,) = await service.take_route_settings()
        service.route_provider = Routes()
        _cut_off_at(monkeypatch, "_point_upstream_at")
        with pytest.raises(faults.Crash):
            await service.drop_route_settings(KEY, delete_secrets=delete_secrets)
        assert _secret(production, found.proxy_password_secret) == PROXY_PASSWORD
    monkeypatch.undo()

    restarted = await _restart(tmp_path, fake)
    async with _running(restarted):
        await _reconciled(restarted)
        record = _service(restarted).installed_store.get(KEY)
        assert record.pending is None
        assert record.plain_env == {"REGION": "eu"} and record.secret_env == {}
        stored = _secret(restarted, found.proxy_password_secret)
        assert stored == (None if delete_secrets else PROXY_PASSWORD)


@pytest.mark.parametrize("own_route", ["proxy", "direct"])
async def test_the_migration_leaves_a_stopped_add_on_stopped(
    tmp_path: Path,
    http_upstream: HttpUpstream,
    monkeypatch: pytest.MonkeyPatch,
    own_route: str,
) -> None:
    """#1269 item 4: an add-on the owner stopped is not started to move its
    route settings; the move waits until it runs again."""
    fake = _fake(http_upstream)
    production = await _hub(tmp_path, fake)
    service = _service(production)
    async with _running(production) as http:
        config = {"region": "eu", "route": own_route, "proxy_url": "http://proxy.example.net:3128"}
        if own_route == "proxy":
            config["proxy_password"] = PROXY_PASSWORD
        await _install_listed(http, production, _settings_entry(http_upstream), config)
        running = fake._status

        def stopped(key: str) -> Any:
            return running(key).model_copy(update={"state": "exited", "address": None})

        monkeypatch.setattr(fake, "_status", stopped)
        service.route_provider = Routes()
        applied = len(fake.applied)
        found = await service.take_route_settings()
        for item in found:
            await service.drop_route_settings(item.addon_key, delete_secrets=True)
        assert len(fake.applied) == applied
        record = service.installed_store.get(KEY)
        assert record.plain_env["ROUTE"] == own_route
        if own_route == "proxy":
            assert _secret(production, record.secret_env["PROXY_PASSWORD"]) == PROXY_PASSWORD

        # Running again: the next start moves them.
        monkeypatch.undo()
        found = await service.take_route_settings()
        for item in found:
            await service.drop_route_settings(item.addon_key, delete_secrets=True)
        record = service.installed_store.get(KEY)
        assert "ROUTE" not in record.plain_env
        assert len(fake.applied) == applied + 1


async def test_a_tailscale_route_names_its_auth_key(
    tmp_path: Path, http_upstream: HttpUpstream
) -> None:
    fake = _fake(http_upstream)
    production = await _hub(tmp_path, fake)
    service = _service(production)
    async with _running(production) as http:
        await _install_listed(
            http,
            production,
            _settings_entry(http_upstream),
            {
                "route": "tailscale",
                "tailscale_exit_node": "home-router",
                "tailscale_auth_key": AUTH_KEY,
            },
        )
        (found,) = await service.take_route_settings()
        assert found.route == "tailscale"
        assert found.tailscale_exit_node == "home-router"
        assert _secret(production, found.tailscale_auth_key_secret) == AUTH_KEY
        assert found.proxy_password_secret is None


async def test_an_add_on_on_its_own_direct_route_just_loses_the_fields(
    tmp_path: Path, http_upstream: HttpUpstream
) -> None:
    fake = _fake(http_upstream)
    production = await _hub(tmp_path, fake)
    service = _service(production)
    async with _running(production) as http:
        await _install_listed(
            http,
            production,
            _settings_entry(http_upstream),
            {"region": "eu", "route": "direct", "proxy_url": "http://proxy.example.net:3128"},
        )
        assert await service.take_route_settings() == []
        record = service.installed_store.get(KEY)
        assert record.plain_env == {"REGION": "eu"} and record.secret_env == {}
        assert record.spec == fake.applied[-1][1].fingerprint()


async def test_a_direct_add_on_s_stored_credentials_wait_for_their_copy(
    tmp_path: Path, http_upstream: HttpUpstream
) -> None:
    """An add-on on its own direct route that still has a proxy password or
    auth key stored is handed to the migration like a routed one: its
    credentials are deleted only once their copy is stored."""
    fake = _fake(http_upstream)
    production = await _hub(tmp_path, fake)
    service = _service(production)
    async with _running(production) as http:
        await _install_listed(
            http,
            production,
            _settings_entry(http_upstream),
            {
                "region": "eu",
                "route": "direct",
                "proxy_url": "http://proxy.example.net:3128",
                "proxy_password": PROXY_PASSWORD,
                "tailscale_auth_key": AUTH_KEY,
            },
        )
        (found,) = await service.take_route_settings()
        assert found.route == "direct"
        assert found.proxy_url == "http://proxy.example.net:3128"
        assert _secret(production, found.proxy_password_secret) == PROXY_PASSWORD
        assert _secret(production, found.tailscale_auth_key_secret) == AUTH_KEY
        # Nothing was dropped yet.
        assert service.installed_store.get(KEY).plain_env["ROUTE"] == "direct"


async def test_only_add_ons_that_take_the_route_through_settings_are_migrated(
    tmp_path: Path, http_upstream: HttpUpstream
) -> None:
    fake = _fake(http_upstream)
    production = await _hub(tmp_path, fake)
    service = _service(production)
    async with _running(production) as http:
        body = _settings_entry(http_upstream)
        body["network_route"] = "env"
        await _install_listed(http, production, body, {"route": "proxy", "proxy_url": "http://p:1"})
        assert await service.take_route_settings() == []
        assert service.installed_store.get(KEY).plain_env["ROUTE"] == "proxy"


async def test_a_record_from_before_the_route_gets_its_mode_at_migration(
    tmp_path: Path, http_upstream: HttpUpstream
) -> None:
    fake = _fake(http_upstream)
    production = await _hub(tmp_path, fake)
    service = _service(production)
    async with _running(production) as http:
        await _install_listed(http, production, _settings_entry(http_upstream), {"region": "eu"})
        from dataclasses import replace

        record = service.installed_store.get(KEY)
        service.installed_store.put(replace(record, network_route=None))
        assert service.route_components()[0].mode == "env"
        await service.take_route_settings()
        assert service.installed_store.get(KEY).network_route == "settings"
        assert service.route_components()[0].mode == "settings"


async def test_drop_refuses_an_add_on_palaia_did_not_approve(
    tmp_path: Path, http_upstream: HttpUpstream
) -> None:
    fake: FakeSupervisor = _fake(http_upstream)
    production = await _hub(tmp_path, fake)
    service = _service(production)
    async with _running(production) as http:
        await _install_listed(
            http,
            production,
            _settings_entry(http_upstream),
            {"route": "proxy", "proxy_url": "http://p:1"},
        )
        before = service.installed_store.get(KEY)
        fake.running[KEY] = fake.running[KEY].model_copy(update={"env": {"OTHER": "1"}})
        with pytest.raises(MarketInstallError):
            await service.drop_route_settings(KEY)
        assert service.installed_store.get(KEY) == before
