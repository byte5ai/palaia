"""SPEC-705 "Safety": who may change credentials and grants, and what errors say.

The Blockers of the cross-provider security review this file proves fixed:

* **B1** — without a real owner session (Locked mode without dashboard
  sign-in, and the first-start window in which the admin session gate lets
  everyone through) nobody changes a credential, its value or its grants.
* **B4** — a device that signed out loses its grants, and a dashboard that
  still sends such a grant back can save the other changes.
* **B8** — a request that does not fit the model is refused without quoting
  what was sent (a value in the wrong type, a made-up field name).
* **B18** — a service that takes its key only as a query parameter can be set
  up through the dashboard's REST surface, and the gateway uses it there.
"""

from __future__ import annotations

import time
from collections.abc import AsyncIterator
from typing import Any

import httpx
import pytest
from signed_in_owner import SignedInOwner

from palaia_hub.app import create_app
from palaia_hub.config import DashboardSettings, HubConfig, OAuthSettings
from palaia_hub.credentials.api import OWNER_ONLY_DETAIL
from palaia_hub.credentials.models import Grant
from palaia_hub.devices.registry import close_registries, registry_for
from palaia_hub.oauth import AuthorizationServer, set_owner_password
from palaia_hub.oauth.login import CSRF_COOKIE, CSRF_HEADER, SESSION_COOKIE
from palaia_hub.upstream.secrets import SecretStore
from palaia_hub.vault.registry import VaultRegistry

from .conftest import (
    API_HOST,
    CANARY_ID,
    CANARY_SECRET,
    DEVICE_KEY,
    Hub,
    assert_no_canary,
)

pytestmark = pytest.mark.anyio

ISSUER = "https://hub.example.test"
OWNER = "owner"
PASSWORD = "a-long-enough-passphrase"  # noqa: S105 - test fixture


def _changes(name: str) -> list[tuple[str, str, dict[str, Any] | None]]:
    """Every change the credentials surface offers, as (method, path, body)."""
    return [
        ("POST", "/api/credentials", {"name": "new", "preset": "bearer", "hosts": [API_HOST]}),
        ("PUT", f"/api/credentials/{name}/value", {"values": {"key_id": "a", "secret": "b"}}),
        ("PATCH", f"/api/credentials/{name}", {"hosts": ["evil.example"]}),
        ("PUT", f"/api/credentials/{name}/grants", {"grants": [{"kind": "device", "id": "x"}]}),
        ("PUT", f"/api/credentials/{name}/rules", {"rules": []}),
        ("PUT", f"/api/credentials/{name}/paused", {"paused": True}),
        ("DELETE", f"/api/credentials/{name}", None),
        ("GET", "/api/credentials", None),
        ("GET", "/api/credentials/journal", None),
    ]


@pytest.fixture
async def ungated(hub: Hub, request: pytest.FixtureRequest) -> AsyncIterator[httpx.AsyncClient]:
    """The real app over ``hub``'s service, in a state with no owner session."""
    server = None
    if request.param == "locked without sign-in":
        config = HubConfig(mode="locked", host="127.0.0.1")
    else:  # the first-start window: sign-in on, no owner account yet
        config = HubConfig(
            mode="locked",
            host="127.0.0.1",
            oauth=OAuthSettings(enabled=True, issuer=ISSUER),
            dashboard=DashboardSettings(require_sign_in=True),
        )
        server = AuthorizationServer.build(
            config, {"default": ["vault:work:read"]}, home=hub.service.home
        )
        assert server.store.get_owner() is None
    home = hub.service.home
    secrets = SecretStore(home)
    vaults = VaultRegistry(home / "vaults")
    app = create_app(
        config,
        credential_service=hub.service,
        home=home,
        oauth_server=server,
        vault_registry=vaults,
        secret_store=secrets,
    )
    transport = httpx.ASGITransport(app=app)
    try:
        async with httpx.AsyncClient(transport=transport, base_url="http://hub.test") as client:
            yield client
    finally:
        if server is not None:
            server.store.close()
        secrets.close()
        close_registries()


@pytest.mark.parametrize("ungated", ["locked without sign-in", "first start"], indirect=True)
async def test_without_an_owner_session_nobody_changes_a_credential(
    hub: Hub, ungated: httpx.AsyncClient
) -> None:
    await hub.higgsfield(grant_device=None)
    before = hub.service.store.require("hf")
    for method, path, body in _changes("hf"):
        response = await ungated.request(method, path, json=body)
        assert response.status_code == 403, (method, path, response.text)
        assert response.json()["detail"] == OWNER_ONLY_DETAIL
    after = hub.service.store.require("hf")
    assert after == before
    assert [c.name for c in hub.service.store.all()] == ["hf"]
    assert hub.service.store.values(after) == {"key_id": CANARY_ID, "secret": CANARY_SECRET}


#: The hub's owner-only surfaces (SPEC-705 "Safety", issue #317, #438): what
#: decides who may act as the owner's hub elsewhere — credentials, devices,
#: the backup archive, its password, its destinations and the git pushes of
#: the vaults with their write tokens. Every route under these prefixes must
#: refuse a caller without an owner session, whatever the hub started with.
OWNER_ONLY_PREFIXES = ("/api/credentials", "/api/devices", "/api/backup")


def _owner_only_requests(app: Any) -> list[tuple[str, str]]:
    """Every (method, path) the app serves under :data:`OWNER_ONLY_PREFIXES`.

    Taken from the app itself, so a route added later is covered without
    touching this test. Path parameters get a plausible value.
    """
    from palaia_hub.admin.invoker import walk_routes

    found: list[tuple[str, str]] = []
    for route in walk_routes(app.routes):
        if not route.path.startswith(OWNER_ONLY_PREFIXES):
            continue
        path = (
            route.path.replace("{name}", "hf")
            .replace("{vault}", "work")
            .replace("{device_id}", "dev_laptop")
            .replace("{user_code}", "ABCD-EFGH")
            .replace("{target}", "nightly")
        )
        assert "{" not in path, f"give {route.path} a sample value"
        for method in sorted(route.methods or ()):
            if method != "HEAD":
                found.append((method, path))
    return found


@pytest.mark.parametrize("ungated", ["locked without sign-in", "first start"], indirect=True)
async def test_without_an_owner_session_every_owner_only_route_refuses(
    hub: Hub, ungated: httpx.AsyncClient, request: pytest.FixtureRequest
) -> None:
    """B1 as a class: no owner-only route trusts how the hub started.

    In the first-start window the admin session gate is mounted and lets
    everyone through; a route that asked "is the gate mounted?" instead of
    "did it admit an owner?" was open there (the vault git pushes were).
    """
    requests = _owner_only_requests(ungated._transport.app)  # type: ignore[attr-defined]
    prefixes = {path for _, path in requests}
    # The app under test mounts all of them, or this test proves nothing.
    for expected in (
        "/api/credentials",
        "/api/devices",
        "/api/backup/password",
        "/api/backup/vault-remotes",
        "/api/backup/vault-remotes/work",
    ):
        assert expected in prefixes, expected
    bodies: dict[str, Any] = {
        "PUT": {"url": "https://git.example/you/notes.git", "token": "t", "password": "x" * 16},
        "POST": {"password": "x" * 16, "current": "y" * 16},
        "PATCH": {"purpose": "x"},
    }
    for method, path in requests:
        response = await ungated.request(method, path, json=bodies.get(method))
        assert response.status_code == 403, (method, path, response.status_code, response.text)


@pytest.mark.parametrize("ungated", ["locked without sign-in", "first start"], indirect=True)
@pytest.mark.parametrize(
    "body",
    [b"{not json", b"[1, 2", b'{"values": 5}', b'{"unknown": true}'],
    ids=["broken", "cut-off", "wrong-type", "unknown-field"],
)
async def test_whatever_body_an_anonymous_caller_sends_the_answer_is_403(
    hub: Hub, ungated: httpx.AsyncClient, body: bytes
) -> None:
    """Issue #954: the owner check comes before the body is read.

    FastAPI parses JSON before it solves a route's dependencies, so broken
    JSON got ``422`` there: an anonymous caller could tell which routes
    exist and what they take. Every owner-only route now answers ``403``,
    whatever the body.
    """
    await hub.higgsfield(grant_device=None)
    for method, path in _owner_only_requests(ungated._transport.app):  # type: ignore[attr-defined]
        if method in ("GET", "DELETE"):
            continue
        response = await ungated.request(
            method, path, content=body, headers={"content-type": "application/json"}
        )
        assert response.status_code == 403, (method, path, response.status_code, response.text)


async def test_a_signed_in_owner_changes_grants_on_a_hub_with_sign_in(hub: Hub) -> None:
    config = HubConfig(
        mode="locked",
        host="127.0.0.1",
        oauth=OAuthSettings(enabled=True, issuer=ISSUER),
        dashboard=DashboardSettings(require_sign_in=True),
    )
    server = AuthorizationServer.build(
        config, {"default": ["vault:work:read"]}, home=hub.service.home
    )
    now = int(time.time())
    set_owner_password(server.store, OWNER, PASSWORD, now=now)
    app = create_app(
        config, credential_service=hub.service, home=hub.service.home, oauth_server=server
    )
    await hub.higgsfield(grant_device=None)
    session, _ = server.store.create_login_session(OWNER, now=now, ttl=server.settings.session_ttl)
    try:
        transport = httpx.ASGITransport(app=app)
        async with httpx.AsyncClient(transport=transport, base_url="http://hub.test") as client:
            grants = {"grants": [{"kind": "device", "id": "dev_laptop"}]}
            anonymous = await client.put("/api/credentials/hf/grants", json=grants)
            client.cookies.set(SESSION_COOKIE, session)
            client.cookies.set(CSRF_COOKIE, "csrf-value")
            signed_in = await client.put(
                "/api/credentials/hf/grants", json=grants, headers={CSRF_HEADER: "csrf-value"}
            )
    finally:
        server.store.close()
        close_registries()
    assert anonymous.status_code == 401
    assert signed_in.status_code == 200, signed_in.text
    assert hub.service.store.require("hf").grants == [Grant(kind="device", id="dev_laptop")]


async def test_the_admin_tool_still_prepares_a_credential_in_process(hub: Hub) -> None:
    """``palaia_credential_prepare`` runs ``POST /api/credentials`` in-process;
    the admin guard admitted its connection, which stands for the session."""
    from palaia_hub.admin.invoker import RouteInvoker

    app = create_app(
        HubConfig(mode="locked"), credential_service=hub.service, home=hub.service.home
    )
    invoker = RouteInvoker()
    invoker.bind(app)
    try:
        answer = await invoker.call(
            "POST",
            "/api/credentials",
            json_body={"name": "github", "preset": "bearer", "hosts": ["api.github.com"]},
        )
    finally:
        close_registries()
    assert answer.status == 201, answer.body
    assert hub.service.store.require("github").grants == []


# ------------------------------------------------------------------ B4


async def test_a_signed_out_device_in_the_grants_does_not_block_other_changes(hub: Hub) -> None:
    await hub.higgsfield(grant_device="dev_laptop")
    # The device signs out, and its grants go with it at once, as on a real
    # hub (``on_revoked``) — while a grants form loaded before still lists
    # it (issue #953).
    hub.devices.revoke(DEVICE_KEY)
    assert hub.service.forget_device("dev_laptop") == ["hf"]
    assert hub.service.store.require("hf").grants == []
    response = await hub.client.put(
        "/api/credentials/hf/grants",
        json={
            "grants": [
                {"kind": "device", "id": "dev_laptop"},
                {"kind": "profile", "id": "default", "generation": "gen-default"},
            ]
        },
    )
    assert response.status_code == 200, response.text
    assert hub.service.store.require("hf").grants == [
        Grant(kind="profile", id="default", generation="gen-default")
    ]
    # A device that was never granted and is not signed in is still refused.
    never = await hub.client.put(
        "/api/credentials/hf/grants", json={"grants": [{"kind": "device", "id": "dev_ghost"}]}
    )
    assert never.status_code == 422


async def test_signing_a_device_out_removes_its_grants(hub: Hub) -> None:
    app = SignedInOwner(
        create_app(HubConfig(mode="locked"), credential_service=hub.service, home=hub.service.home)
    )
    transport = httpx.ASGITransport(app=app)
    await hub.higgsfield(grant_device=None)
    clock = [1_800_000_000.0]
    registry_for(hub.service.home).clock = lambda: clock[0]
    try:
        async with httpx.AsyncClient(transport=transport, base_url="http://hub.test") as client:
            device_ids = []
            for name in ("laptop", "desktop"):
                started = (
                    await client.post(
                        "/gateway/v1/device/authorize",
                        json={"name": name, "platform": "linux-amd64"},
                    )
                ).json()
                approved = await client.post(
                    f"/api/devices/sign-ins/{started['user_code']}/approve", json={}
                )
                assert approved.status_code == 200, approved.text
                clock[0] += 10  # past the polling interval
                answer = await client.post(
                    "/gateway/v1/device/token", json={"device_code": started["device_code"]}
                )
                assert answer.status_code == 200, answer.text
                issued = answer.json()
                device_ids.append((issued["device"]["id"], issued["device_key"]))
            (laptop, _), (desktop, desktop_key) = device_ids
            credential = hub.service.store.require("hf")
            hub.service.store.save(
                credential.model_copy(
                    update={
                        "grants": [
                            Grant(kind="device", id=laptop),
                            Grant(kind="device", id=desktop),
                            Grant(kind="profile", id="default"),
                        ]
                    }
                )
            )
            # The owner signs the laptop out on the Devices screen …
            assert (await client.delete(f"/api/devices/{laptop}")).status_code == 204
            assert hub.service.store.require("hf").grants == [
                Grant(kind="device", id=desktop),
                Grant(kind="profile", id="default"),
            ]
            # … and the desktop signs itself out.
            signed_out = await client.post(
                "/gateway/v1/device/signout", headers={"X-Palaia-Device": desktop_key}
            )
            assert signed_out.status_code == 204
    finally:
        close_registries()
    assert hub.service.store.require("hf").grants == [Grant(kind="profile", id="default")]


# ------------------------------------------------------------------ B8


@pytest.mark.parametrize(
    ("method", "path", "body"),
    [
        # A value of the wrong type: FastAPI's 422 would quote it.
        ("PUT", "/api/credentials/hf/value", {"values": {"key_id": [CANARY_ID], "secret": 1}}),
        ("PUT", "/api/credentials/hf/value", {"values": [CANARY_ID, CANARY_SECRET]}),
        # A value pasted where a field name goes.
        ("PUT", "/api/credentials/hf/value", {"values": {"key_id": "a"}, CANARY_SECRET: "x"}),
        (
            "PUT",
            "/api/credentials/hf/value",
            {"values": {"key_id": "a", "secret": "b", CANARY_SECRET: "c"}},
        ),
        ("POST", "/api/credentials", {"name": [CANARY_SECRET], "hosts": [API_HOST]}),
        ("POST", "/api/credentials", {"name": "x", "hosts": [API_HOST], CANARY_ID: 1}),
        ("PATCH", "/api/credentials/hf", {"purpose": {"k": CANARY_SECRET}}),
        ("PUT", "/api/credentials/hf/grants", {"grants": [{"kind": CANARY_SECRET, "id": "x"}]}),
        ("PUT", "/api/credentials/hf/rules", {"rules": [{"method": [CANARY_SECRET]}]}),
        ("PUT", "/api/credentials/hf/paused", {"paused": CANARY_SECRET}),
    ],
)
async def test_a_refused_request_never_quotes_what_was_sent(
    hub: Hub, method: str, path: str, body: dict[str, Any]
) -> None:
    await hub.higgsfield(grant_device=None)
    response = await hub.client.request(method, path, json=body)
    assert response.status_code == 422, response.text
    assert_no_canary(response.text, f"the answer to {method} {path}")
    assert isinstance(response.json()["detail"], str)


#: The canary as a caller would paste it into the wrong field: a plain string
#: that fits every type check, so only a business check can refuse it.
_PASTED = CANARY_SECRET


def _business_mistakes() -> list[tuple[str, str, Any]]:
    """Every input of the credential, device, backup-password and vault-push
    routes, one at a time, holding the pasted value; the rest stays valid."""
    c = _PASTED
    create = {"name": "new", "preset": "bearer", "hosts": [API_HOST]}
    cases: list[tuple[str, str, Any]] = []
    for key, value in (
        ("name", c),
        ("preset", c),
        ("hosts", [c]),
        ("hosts", [f"https://{c}.example/x"]),
        ("path_prefixes", [c]),
        ("path_prefixes", [f"/{c}?x"]),
        ("header_name", c),
        ("query_param", c),
        ("env", [c]),
        ("env", ["PATH"]),
    ):
        cases.append(("POST", "/api/credentials", {**create, key: value}))
    cases.append(("POST", "/api/credentials", {**create, "name": "hf"}))  # exists
    for key, value in (
        ("hosts", [c]),
        ("path_prefixes", [c]),
        ("env", [c]),
        ("header_name", c),
        ("query_param", c),
    ):
        cases.append(("PATCH", "/api/credentials/hf", {key: value}))
    for grant in ({"kind": "device", "id": c}, {"kind": "profile", "id": c}):
        cases.append(("PUT", "/api/credentials/hf/grants", {"grants": [grant]}))
    for rule in ({"method": c}, {"path_prefix": c}, {"id": c}, {"action": "limit"}):
        cases.append(("PUT", "/api/credentials/hf/rules", {"rules": [rule]}))
    cases.append(("PUT", "/api/credentials/hf/value", {"values": {"key_id": c}}))
    cases.append(("PUT", "/api/credentials/hf/value", {"values": {"key_id": c, "secret": "a\nb"}}))
    for method, path in (
        ("GET", f"/api/credentials/{c}"),
        ("PATCH", f"/api/credentials/{c}"),
        ("DELETE", f"/api/credentials/{c}"),
        ("PUT", f"/api/credentials/{c}/value"),
        ("PUT", f"/api/credentials/{c}/grants"),
        ("PUT", f"/api/credentials/{c}/rules"),
        ("PUT", f"/api/credentials/{c}/paused"),
        ("DELETE", f"/api/devices/{c}"),
        ("GET", f"/api/devices/sign-ins/{c}"),
        ("POST", f"/api/devices/sign-ins/{c}/approve"),
        ("POST", f"/api/devices/sign-ins/{c}/deny"),
        ("POST", f"/api/backup/targets/{c}/run"),
        ("GET", f"/api/backup/vault-remotes/{c}"),
        ("PUT", f"/api/backup/vault-remotes/{c}"),
        ("DELETE", f"/api/backup/vault-remotes/{c}"),
        ("POST", f"/api/backup/vault-remotes/{c}/push"),
    ):
        body: Any = None
        if path.endswith("/value"):
            body = {"values": {"key_id": "a", "secret": "b"}}
        elif path.endswith("/grants"):
            body = {"grants": []}
        elif path.endswith("/rules"):
            body = {"rules": []}
        elif path.endswith("/paused"):
            body = {"paused": True}
        elif method == "PATCH":
            body = {"purpose": "x"}
        elif method == "PUT":
            body = {"url": "https://git.example/you/notes.git", "token": "t"}
        cases.append((method, path, body))
    for password in (c[:5], c * 400):
        cases.append(("PUT", "/api/backup/password", {"password": password}))
        cases.append(
            ("POST", "/api/backup/password/change", {"current": password, "password": password})
        )
    for body in (
        {"url": c, "token": "t"},
        {"url": f"https://{c}", "token": "t"},
        {"url": f"http://git.example/{c}", "token": "t"},
        {"url": f"https://git.example/x?{c}", "token": "t"},
        {"url": "https://git.example/you/notes.git", "branch": f"{c}..x", "token": "t"},
        {"url": "https://git.example/you/notes.git", "username": f"{c} x", "token": "t"},
    ):
        cases.append(("PUT", "/api/backup/vault-remotes/work", body))
    return cases


async def test_a_business_refusal_never_quotes_what_was_sent(hub: Hub) -> None:
    """B8 as a class: every refusal of these routes is built from declared
    field names and fixed sentences, so a value pasted into the wrong field
    never comes back — not only FastAPI's own 422, but every check the hub
    makes after it (an unknown preset, a host that is not one, a name that
    does not exist)."""
    await hub.higgsfield(grant_device=None)
    home = hub.service.home
    secrets = SecretStore(home)
    app = SignedInOwner(
        create_app(
            HubConfig(mode="locked"),
            credential_service=hub.service,
            home=home,
            vault_registry=VaultRegistry(home / "vaults"),
            secret_store=secrets,
        )
    )
    refused = 0
    try:
        transport = httpx.ASGITransport(app=app)
        async with httpx.AsyncClient(transport=transport, base_url="http://hub.test") as client:
            for method, path, body in _business_mistakes():
                response = await client.request(method, path, json=body)
                if response.status_code < 400:
                    continue
                refused += 1
                assert_no_canary(response.text, f"the answer to {method} {path} {body}")
    finally:
        secrets.close()
        close_registries()
    # Accepted on purpose: a header or query name the preset does not let
    # the owner change is ignored, as are its environment names.
    assert refused >= len(_business_mistakes()) - 4, "the mistakes must reach the checks"


async def test_a_refusal_still_names_the_declared_field(hub: Hub) -> None:
    await hub.higgsfield(grant_device=None)
    response = await hub.client.put("/api/credentials/hf/paused", json={"paused": "maybe"})
    assert response.status_code == 422
    assert response.json()["detail"] == "'paused' does not have the expected form."


# ------------------------------------------------------------------ B18


async def test_a_query_parameter_credential_is_set_up_and_used(hub: Hub) -> None:
    overview = (await hub.client.get("/api/credentials")).json()
    query = next(p for p in overview["presets"] if p["id"] == "query")
    assert query["query_param"] == "api_key" and query["editable_query_param"] is True
    assert query["header"] is None

    created = await hub.client.post(
        "/api/credentials",
        json={
            "name": "weather",
            "preset": "query",
            "hosts": [API_HOST],
            "query_param": "appid",
            "env": ["WEATHER_KEY"],
        },
    )
    assert created.status_code == 201, created.text
    assert created.json()["query_param"] == "appid"
    assert created.json()["headers"] == []
    stored = await hub.client.put(
        "/api/credentials/weather/value", json={"values": {"key": CANARY_SECRET}}
    )
    assert stored.status_code == 200, stored.text
    granted = await hub.client.put(
        "/api/credentials/weather/grants", json={"grants": [{"kind": "device", "id": "dev_laptop"}]}
    )
    assert granted.status_code == 200

    answer = await hub.forward(f"https://{API_HOST}/data?q=berlin&appid=palaia:weather")
    assert answer.status_code == 200, answer.text
    assert hub.api.last().path == f"/data?q=berlin&appid={CANARY_SECRET}"
    assert_no_canary(answer.text, "the gateway's answer")

    # The owner renames the parameter later, as the service's docs name it.
    edited = await hub.client.patch("/api/credentials/weather", json={"query_param": "key"})
    assert edited.status_code == 200, edited.text
    assert edited.json()["query_param"] == "key"
    answer = await hub.forward(f"https://{API_HOST}/data?key=palaia:weather")
    assert answer.status_code == 200, answer.text
    assert hub.api.last().path == f"/data?key={CANARY_SECRET}"
