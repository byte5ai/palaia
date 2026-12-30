"""Device sign-in over HTTP, the Devices screen's REST, revocation (SPEC-705).

The whole RFC 8628 flow as the device program and the dashboard drive it:
authorize → pending → slow_down → the owner approves (or denies) on the
confirm page → the key, once → reuse refused; expiry; sign-out; a revoked
key refused at once; the events; the SPEC-205 failure limit; and the
owner session the confirm page needs where sign-in is on.
"""

from __future__ import annotations

import itertools
from pathlib import Path
from typing import Any

import pytest
from fastapi.testclient import TestClient

from palaia_hub.app import create_app
from palaia_hub.config import DashboardSettings, HubConfig, OAuthSettings
from palaia_hub.devices import verify_device_key
from palaia_hub.devices.api import OWNER_ONLY_DETAIL
from palaia_hub.devices.registry import (
    MAX_PENDING_PER_SOURCE,
    MAX_PENDING_SIGN_INS,
    registry_for,
)
from palaia_hub.modes.rate_limit import DEFAULT_LIMIT, FAILED_ATTEMPT_HEADER
from palaia_hub.oauth import AuthorizationServer
from palaia_hub.oauth.login import CSRF_COOKIE, CSRF_HEADER, LOGIN_CSRF_COOKIE

from .conftest import (
    ISSUER,
    OWNER,
    PASSWORD,
    PUBLIC_URL,
    Clock,
    DeviceHub,
    build_device_hub,
)

AUTHORIZE = "/gateway/v1/device/authorize"
TOKEN = "/gateway/v1/device/token"
SIGNOUT = "/gateway/v1/device/signout"


def authorize(client: TestClient, name: str = "work laptop", platform: str = "linux-amd64") -> Any:
    response = client.post(AUTHORIZE, json={"name": name, "platform": platform})
    assert response.status_code == 200, response.text
    return response.json()


def poll(client: TestClient, device_code: str) -> Any:
    return client.post(TOKEN, json={"device_code": device_code})


def code_path(user_code: str) -> str:
    return f"/api/devices/sign-ins/{user_code}"


def sign_in_device(hub: DeviceHub, client: TestClient, name: str = "work laptop") -> Any:
    started = authorize(client, name)
    assert client.post(code_path(started["user_code"]) + "/approve", json={}).status_code == 200
    hub.clock.now += 5
    response = poll(client, started["device_code"])
    assert response.status_code == 200, response.text
    return response.json()


# ----------------------------------------------------------------- authorize


def test_authorize_answers_in_the_rfc_8628_shape(hub: DeviceHub) -> None:
    with TestClient(hub.app, base_url="http://palaia.local:8080") as client:
        assert client.get("/api/devices").status_code == 200  # the owner's Devices screen
        started = authorize(client)
    assert set(started) == {
        "device_code",
        "user_code",
        "verification_uri",
        "verification_uri_complete",
        "expires_in",
        "interval",
    }
    assert started["expires_in"] == 600 and started["interval"] == 5
    assert len(started["user_code"]) == 9 and started["user_code"][4] == "-"
    assert started["verification_uri"] == "http://palaia.local:8080/devices/confirm"
    assert started["verification_uri_complete"] == (
        f"http://palaia.local:8080/devices/confirm?code={started['user_code']}"
    )


def test_the_confirm_link_points_where_the_owner_opened_the_dashboard(hub: DeviceHub) -> None:
    with TestClient(hub.app, base_url="http://192.168.1.20") as owner:
        assert owner.get("/api/devices").status_code == 200
    with TestClient(hub.app, base_url="http://100.64.0.7") as device:
        started = authorize(device)
    assert started["verification_uri"].startswith("http://192.168.1.20/")


@pytest.mark.parametrize(
    "body",
    [
        {},
        {"name": "", "platform": "linux-amd64"},
        {"name": "x" * 65, "platform": "linux-amd64"},
        {"name": "bad\x00name", "platform": "linux-amd64"},
        {"name": "laptop", "platform": "Linux AMD64"},
        {"name": "laptop"},
        ["not", "an", "object"],
    ],
)
def test_authorize_refuses_malformed_requests(hub: DeviceHub, body: Any) -> None:
    with TestClient(hub.app) as client:
        response = client.post(AUTHORIZE, json=body)
    assert response.status_code == 400
    assert response.json()["error"] == "invalid_request"


def test_authorize_refuses_an_oversized_body(hub: DeviceHub) -> None:
    with TestClient(hub.app) as client:
        response = client.post(
            AUTHORIZE,
            content=b'{"name": "' + b"x" * 10_000 + b'"}',
            headers={"content-type": "application/json"},
        )
    assert response.status_code == 400


def test_too_many_waiting_sign_ins_are_refused(hub: DeviceHub) -> None:
    for i in range(MAX_PENDING_SIGN_INS):
        with TestClient(hub.app, client=(f"203.0.113.{i + 1}", 50000)) as client:
            authorize(client, f"device {i}")
    with TestClient(hub.app, client=("198.51.100.1", 50000)) as client:
        response = client.post(AUTHORIZE, json={"name": "one more", "platform": "linux-amd64"})
    assert response.status_code == 429
    assert response.json()["error"] == "too_many_sign_ins"


@pytest.mark.parametrize(
    ("attacker", "same_network"),
    [
        (["203.0.113.9"] * 4, "203.0.113.9"),
        # One IPv6 host owns a /64 and can use a new address each time.
        ([f"2001:db8:1:2::{i:x}" for i in range(1, 5)], "2001:db8:1:2:ffff::1"),
        # IPv4 as an IPv4-mapped IPv6 address is the same source.
        (["::ffff:203.0.113.9"] * 2 + ["203.0.113.9"] * 2, "203.0.113.9"),
    ],
)
def test_one_network_cannot_take_every_sign_in_slot(
    hub: DeviceHub, attacker: list[str], same_network: str
) -> None:
    """Issue #935: a per-network share besides the total, so others still get in."""
    for address in attacker[:MAX_PENDING_PER_SOURCE]:
        with TestClient(hub.app, client=(address, 50000)) as client:
            authorize(client)
    for address in (attacker[MAX_PENDING_PER_SOURCE], same_network):
        with TestClient(hub.app, client=(address, 50000)) as client:
            refused = client.post(AUTHORIZE, json={"name": "more", "platform": "linux-amd64"})
        assert refused.status_code == 429
        assert "from this network" in refused.json()["message"]
    # The owner's own computer, elsewhere, still signs in.
    with TestClient(hub.app, client=("192.0.2.50", 50000)) as owner_device:
        authorize(owner_device)
    # The share frees up as the attacker's sign-ins expire.
    hub.clock.now += 601
    with TestClient(hub.app, client=(same_network, 50000)) as client:
        authorize(client)


# ------------------------------------------------------- the confirm link (#940)


_PEERS = itertools.count(1)


def _link(hub: DeviceHub, host: str) -> dict[str, Any]:
    """A device's sign-in, sent with ``Host: host``, each from its own network."""
    peer = f"192.0.2.{next(_PEERS) % 250 + 1}"
    with TestClient(hub.app, base_url=f"http://{host}", client=(peer, 50000)) as device:
        return authorize(device)


def test_a_forged_host_never_ends_up_in_a_confirm_link(hub: DeviceHub) -> None:
    # No dashboard address known yet: no link at all, and a plain instruction.
    started = _link(hub, "evil.example")
    assert started["verification_uri"] == "" and started["verification_uri_complete"] == ""
    assert "Settings › Devices" in started["message"]
    assert started["user_code"] in started["message"]
    # The owner opened the Devices screen; a device naming another host
    # still gets the owner's address, never its own.
    with TestClient(hub.app, base_url="http://palaia.lan:8420") as owner:
        assert owner.get("/api/devices").status_code == 200
    for forged in ("evil.example", "palaia.lan.evil.example:8420", "localhost:8420"):
        started = _link(hub, forged)
        assert started["verification_uri"] == "http://palaia.lan:8420/devices/confirm", forged
        assert "evil" not in started["verification_uri_complete"]
        assert "message" not in started


def test_a_device_at_a_trusted_address_gets_that_address(hub: DeviceHub) -> None:
    with TestClient(hub.app, base_url="http://192.168.1.20:8420") as owner:
        assert owner.get("/api/devices").status_code == 200
    started = _link(hub, "192.168.1.20:8420")
    assert started["verification_uri"] == "http://192.168.1.20:8420/devices/confirm"


@pytest.mark.parametrize(
    "host", ["localhost:8420", "127.0.0.1:8420", "127.8.9.10", "[::1]:8420", "app.localhost"]
)
def test_a_loopback_dashboard_address_is_never_stored(hub: DeviceHub, host: str) -> None:
    with TestClient(hub.app, base_url=f"http://{host}") as owner:
        assert owner.get("/api/devices").status_code == 200
    assert hub.registry.dashboard_base() is None
    assert _link(hub, host)["verification_uri"] == ""


def test_the_sign_in_issuer_is_a_trusted_address(tmp_path: Path) -> None:
    hub = build_device_hub(tmp_path, sign_in=True, as_owner=True)
    try:
        started = _link(hub, "evil.example")
        assert started["verification_uri"] == f"{ISSUER}/devices/confirm"
    finally:
        assert hub.server is not None
        hub.server.store.close()


def test_in_cloud_mode_the_cloud_entry_is_no_dashboard_address(tmp_path: Path) -> None:
    """The cloud entry serves no dashboard: an issuer on it is no link target."""
    from palaia_hub.config import ExposureSettings

    home = tmp_path / "hub"
    home.mkdir()
    config = HubConfig(
        mode="cloud",
        host="127.0.0.1",
        oauth=OAuthSettings(enabled=True, issuer=PUBLIC_URL),
        exposure=ExposureSettings(public_url=PUBLIC_URL),
    )
    from palaia_hub.devices.api import confirm_base

    class _Request:
        scope: dict[str, Any] = {"type": "http", "headers": [], "path": "/"}
        headers: dict[str, str] = {"host": "palaia.example.test"}

        class url:  # noqa: N801 - the shape of starlette's request.url
            scheme = "https"
            netloc = "palaia.example.test"

    assert confirm_base(config, _Request(), None) is None  # type: ignore[arg-type]
    assert confirm_base(config, _Request(), "http://palaia.lan:8420") == (  # type: ignore[arg-type]
        "http://palaia.lan:8420"
    )


# ------------------------------------------------------------- the whole flow


def test_the_whole_sign_in_flow(hub: DeviceHub) -> None:
    with TestClient(hub.app) as client:
        started = authorize(client, "work laptop", "darwin-arm64")
        code = started["device_code"]

        pending = poll(client, code)
        assert pending.status_code == 400
        assert pending.json()["error"] == "authorization_pending"

        hub.clock.now += 1
        assert poll(client, code).json()["error"] == "slow_down"

        shown = client.get(code_path(started["user_code"])).json()
        assert shown["name"] == "work laptop" and shown["platform"] == "darwin-arm64"
        assert shown["state"] == "pending" and shown["requested_at"] == hub.clock.now - 1
        listed = client.get("/api/devices").json()
        assert [p["user_code"] for p in listed["pending"]] == [started["user_code"]]

        approved = client.post(code_path(started["user_code"]) + "/approve", json={})
        assert approved.status_code == 200 and approved.json()["state"] == "approved"
        assert hub.events == []  # signed in only once the device has its key

        hub.clock.now += 5
        issued = poll(client, code)
        assert issued.status_code == 200
        assert issued.headers["cache-control"] == "no-store"
        body = issued.json()
        assert body["device_key"].startswith("pld_") and len(body["device_key"]) == 47
        device = body["device"]
        assert device["name"] == "work laptop" and device["platform"] == "darwin-arm64"
        assert device["id"].startswith("dev_")

        hub.clock.now += 5
        reused = poll(client, code)
        assert reused.status_code == 400 and reused.json()["error"] == "expired_token"

        listed = client.get("/api/devices").json()
    assert listed["pending"] == []
    assert [(d["id"], d["name"]) for d in listed["devices"]] == [(device["id"], "work laptop")]
    assert listed["devices"][0]["signed_in_at"] == hub.clock.now - 5
    assert listed["devices"][0]["last_used_at"] is None
    assert [e.event for e in hub.events] == ["device.signed_in"]
    assert hub.events[0].data == {
        "device": device["id"],
        "name": "work laptop",
        "platform": "darwin-arm64",
    }
    identity = verify_device_key(hub.home, body["device_key"])
    assert identity is not None and identity.id == device["id"]


def test_a_denied_sign_in(hub: DeviceHub) -> None:
    with TestClient(hub.app) as client:
        started = authorize(client)
        denied = client.post(code_path(started["user_code"]) + "/deny", json={})
        assert denied.status_code == 200 and denied.json()["state"] == "denied"
        response = poll(client, started["device_code"])
        assert response.status_code == 400 and response.json()["error"] == "access_denied"
        again = client.post(code_path(started["user_code"]) + "/approve", json={})
        assert again.status_code == 409
        listed = client.get("/api/devices").json()
    assert listed["devices"] == [] and hub.events == []


def test_an_expired_sign_in(hub: DeviceHub) -> None:
    with TestClient(hub.app) as client:
        started = authorize(client)
        hub.clock.now += 600
        assert client.get(code_path(started["user_code"])).status_code == 404
        assert client.post(code_path(started["user_code"]) + "/approve", json={}).status_code == 404
        response = poll(client, started["device_code"])
    assert response.status_code == 400 and response.json()["error"] == "expired_token"


def test_the_confirm_page_accepts_the_code_as_people_type_it(hub: DeviceHub) -> None:
    with TestClient(hub.app) as client:
        started = authorize(client)
        typed = started["user_code"].replace("-", "").lower()
        assert client.get(code_path(typed)).status_code == 200
        assert client.get(code_path("not-a-code")).status_code == 404


def test_a_device_code_works_for_its_own_sign_in_only(hub: DeviceHub) -> None:
    with TestClient(hub.app) as client:
        first = authorize(client, "first")
        second = authorize(client, "second")
        client.post(code_path(first["user_code"]) + "/approve", json={})
        assert poll(client, second["device_code"]).json()["error"] == "authorization_pending"
        assert poll(client, first["device_code"]).json()["device"]["name"] == "first"


@pytest.mark.parametrize(
    "body", [{}, {"device_code": ""}, {"device_code": 5}, {"device_code": "x" * 300}]
)
def test_token_refuses_malformed_requests(hub: DeviceHub, body: Any) -> None:
    with TestClient(hub.app) as client:
        response = client.post(TOKEN, json=body)
    assert response.status_code == 400 and response.json()["error"] == "invalid_request"


# ------------------------------------------------------- sign-out, revocation


def test_a_device_signs_itself_out(hub: DeviceHub) -> None:
    with TestClient(hub.app) as client:
        key = sign_in_device(hub, client)["device_key"]
        hub.events.clear()
        response = client.post(SIGNOUT, headers={"X-Palaia-Device": key})
        assert response.status_code == 204
        assert client.post(SIGNOUT, headers={"X-Palaia-Device": key}).status_code == 401
        assert client.get("/api/devices").json()["devices"] == []
    assert verify_device_key(hub.home, key) is None
    assert [(e.event, e.data["by"]) for e in hub.events] == [("device.revoked", "device")]


@pytest.mark.parametrize("header", [None, "", "pld_" + "A" * 43, "Bearer something"])
def test_sign_out_without_a_valid_key_is_refused(hub: DeviceHub, header: str | None) -> None:
    headers = {} if header is None else {"X-Palaia-Device": header}
    with TestClient(hub.app) as client:
        response = client.post(SIGNOUT, headers=headers)
    assert response.status_code == 401 and response.json()["error"] == "unauthenticated"


def test_the_owner_revokes_a_device_and_its_key_is_refused_at_once(hub: DeviceHub) -> None:
    with TestClient(hub.app) as client:
        issued = sign_in_device(hub, client)
        key, device_id = issued["device_key"], issued["device"]["id"]
        assert verify_device_key(hub.home, key) is not None
        hub.events.clear()
        assert client.delete(f"/api/devices/{device_id}").status_code == 204
        assert verify_device_key(hub.home, key) is None
        assert client.post(SIGNOUT, headers={"X-Palaia-Device": key}).status_code == 401
        assert client.delete(f"/api/devices/{device_id}").status_code == 404
    assert [(e.event, e.data) for e in hub.events] == [
        (
            "device.revoked",
            {"device": device_id, "name": "work laptop", "platform": "linux-amd64", "by": "owner"},
        )
    ]


def test_last_use_shows_on_the_devices_screen(hub: DeviceHub) -> None:
    with TestClient(hub.app) as client:
        device_id = sign_in_device(hub, client)["device"]["id"]
        hub.clock.now += 100
        hub.registry.touch(device_id)
        listed = client.get("/api/devices").json()["devices"]
    assert listed[0]["last_used_at"] == hub.clock.now


# --------------------------------------------------------- "Add a device"


def test_add_a_device_shows_one_line_per_system_for_this_address(hub: DeviceHub) -> None:
    with TestClient(hub.app, base_url="http://palaia.local:8080") as client:
        add = client.get("/api/devices").json()["add"]
    assert add == {
        "hub_url": "http://palaia.local:8080",
        "unix": "curl -fsSL 'http://palaia.local:8080/gateway/v1/install.sh' | sh",
        "windows": "irm 'http://palaia.local:8080/gateway/v1/install.ps1' | iex",
    }


def test_in_cloud_mode_devices_get_the_public_address(tmp_path: Path) -> None:
    hub = build_device_hub(tmp_path, mode="cloud")
    try:
        with TestClient(hub.app, base_url="https://testserver") as client:
            _sign_in(client)
            add = client.get("/api/devices").json()["add"]
            script = client.get("/gateway/v1/install.sh").text
    finally:
        assert hub.server is not None
        hub.server.store.close()
    assert add["unix"] == f"curl -fsSL '{PUBLIC_URL}/gateway/v1/install.sh' | sh"
    assert f"PALAIA_HUB='{PUBLIC_URL}'" in script


# ------------------------------------------------- owner session, rate limit


def _sign_in(client: TestClient) -> None:
    client.get("/oauth/login")
    response = client.post(
        "/oauth/login",
        data={
            "username": OWNER,
            "password": PASSWORD,
            "csrf_token": client.cookies[LOGIN_CSRF_COOKIE],
            "next": "",
        },
        follow_redirects=False,
    )
    assert response.status_code in (302, 303), response.text


def test_the_confirm_page_needs_the_owner_session(tmp_path: Path) -> None:
    hub = build_device_hub(tmp_path, mode="cloud")
    try:
        with TestClient(hub.app, base_url="https://testserver") as client:
            started = authorize(client)
            path = code_path(started["user_code"])
            assert client.get(path).status_code == 401
            assert client.post(path + "/approve", json={}).status_code == 401
            assert client.get("/api/devices").status_code == 401
            _sign_in(client)
            assert client.post(path + "/approve", json={}).status_code == 403  # no CSRF header
            csrf = {CSRF_HEADER: client.cookies[CSRF_COOKIE]}
            assert client.post(path + "/approve", json={}, headers=csrf).status_code == 200
            hub.clock.now += 5
            assert poll(client, started["device_code"]).status_code == 200
    finally:
        assert hub.server is not None
        hub.server.store.close()


def _first_start_hub(home: Path) -> tuple[DeviceHub, AuthorizationServer]:
    """Locked, sign-in turned on, but no owner account yet: the gate lets everyone in."""
    config = HubConfig(
        mode="locked",
        host="127.0.0.1",
        oauth=OAuthSettings(enabled=True, issuer=ISSUER),
        dashboard=DashboardSettings(require_sign_in=True),
    )
    server = AuthorizationServer.build(config, {"default": ["vault:work:read"]}, home=home)
    app = create_app(config, home=home, oauth_server=server)
    registry = registry_for(home)
    clock = Clock()
    registry.clock = clock
    hub = DeviceHub(app=app, home=home, registry=registry, clock=clock, server=server)
    return hub, server


@pytest.mark.parametrize("state", ["locked without sign-in", "first start"])
def test_without_an_owner_session_nobody_approves_or_signs_out_a_device(
    tmp_path: Path, state: str
) -> None:
    """Codex review B1: in Locked mode without dashboard sign-in, and while the
    first-start gate is open, anyone on the network could confirm a device."""
    if state == "first start":
        hub, server = _first_start_hub(tmp_path)
    else:
        hub, server = build_device_hub(tmp_path), None
    try:
        with TestClient(hub.app) as client:
            started = authorize(client)
            path = code_path(started["user_code"])
            refused = [
                client.post(path + "/approve", json={}),
                client.post(path + "/deny", json={}),
                client.get(path),
                client.get("/api/devices"),
                client.delete("/api/devices/dev_anything"),
            ]
            hub.clock.now += 5
            still_waiting = poll(client, started["device_code"]).json()["error"]
    finally:
        if server is not None:
            server.store.close()
    for response in refused:
        assert response.status_code == 403, response.text
        assert response.json()["detail"] == OWNER_ONLY_DETAIL
    assert still_waiting == "authorization_pending"
    assert hub.registry.list() == []


def test_guessing_device_codes_is_throttled_in_its_own_bucket(tmp_path: Path) -> None:
    hub = build_device_hub(tmp_path, mode="cloud")
    try:
        with TestClient(hub.app, base_url="https://testserver") as client:
            guesses = [poll(client, f"guess-{i}") for i in range(DEFAULT_LIMIT + 2)]
            # The marker never leaves the hub.
            assert all(FAILED_ATTEMPT_HEADER.decode() not in g.headers for g in guesses)
            statuses = [g.status_code for g in guesses]
            # Same bucket for a refused key on any other gateway route.
            signout = client.post(SIGNOUT, headers={"X-Palaia-Device": "pld_" + "A" * 43})
            # The admin surface has its own bucket and is untouched.
            admin = client.get("/api/devices")
    finally:
        assert hub.server is not None
        hub.server.store.close()
    assert statuses[:DEFAULT_LIMIT] == [400] * DEFAULT_LIMIT
    assert set(statuses[DEFAULT_LIMIT:]) == {429}
    assert signout.status_code == 429
    assert admin.status_code == 401


def test_a_waiting_device_is_never_throttled(tmp_path: Path) -> None:
    hub = build_device_hub(tmp_path, mode="cloud")
    try:
        with TestClient(hub.app, base_url="https://testserver") as client:
            started = authorize(client)
            answers = []
            for _ in range(DEFAULT_LIMIT * 2):
                answers.append(poll(client, started["device_code"]).json()["error"])
                hub.clock.now += 0.5
    finally:
        assert hub.server is not None
        hub.server.store.close()
    assert set(answers) == {"authorization_pending", "slow_down"}


def test_refused_device_keys_are_throttled(tmp_path: Path) -> None:
    hub = build_device_hub(tmp_path, mode="cloud")
    try:
        with TestClient(hub.app, base_url="https://testserver") as client:
            statuses = [
                client.post(SIGNOUT, headers={"X-Palaia-Device": f"pld_{i:043d}"}).status_code
                for i in range(DEFAULT_LIMIT + 1)
            ]
    finally:
        assert hub.server is not None
        hub.server.store.close()
    assert statuses == [401] * DEFAULT_LIMIT + [429]


def test_locked_mode_sends_no_marker(hub: DeviceHub) -> None:
    with TestClient(hub.app) as client:
        response = poll(client, "never-issued")
    assert response.status_code == 400
    assert FAILED_ATTEMPT_HEADER.decode() not in response.headers


def test_the_cloud_entry_refuses_the_devices_screen(tmp_path: Path) -> None:
    hub = build_device_hub(tmp_path, mode="cloud")
    try:
        with TestClient(hub.app, base_url="https://testserver") as client:
            _sign_in(client)
            response = client.get("/api/devices", headers={"X-Palaia-Entry": "cloud"})
    finally:
        assert hub.server is not None
        hub.server.store.close()
    assert response.status_code == 404
