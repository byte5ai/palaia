"""Only a signed-in owner hands out power over the hub, in every gate state.

The class (extra round J2, finding 1): **every route that issues a privileged
key or writes a protected secret** — a key that may manage palaia
(``hub:admin``, SPEC-703), a signed-in app allowed to manage palaia, a device
let in (SPEC-705), a credential's values, the access token of a vault's git
push (issue #438) — must refuse a caller the admin session gate did not admit
as the signed-in owner. "The gate is mounted" is not that proof: in the
first-start window it is mounted and lets every caller through.

The load-bearing test does not name the routes. It walks the route table of
the hub's real assembly (:func:`palaia_hub.serve.build_production_app`) in
each gate state and sends every HTTP route the most privileged request its
own declared parameters allow, while the *sinks* — the store methods that
actually grant or write — are watched. Without an owner session no sink may
be reached; with one, every sink is reached through some route (so the walk
cannot pass by reaching nothing). A route added later is walked without
touching this file.
"""

from __future__ import annotations

import asyncio
import hashlib
import os
import subprocess
from collections.abc import AsyncIterator, Callable, Iterator
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

import httpx
import pytest
from fastapi.routing import APIRoute
from pydantic import TypeAdapter

from palaia_hub import backup_crypto
from palaia_hub.admin.invoker import walk_routes
from palaia_hub.admin_session import CSRF_HEADER
from palaia_hub.auth.routes import OWNER_ONLY_ADMIN_KEY_DETAIL
from palaia_hub.auth.scopes import HUB_ADMIN_SCOPE
from palaia_hub.auth.store import TokenStore
from palaia_hub.config import DashboardSettings, OAuthSettings, load_config
from palaia_hub.devices.keys import format_user_code
from palaia_hub.devices.registry import DeviceRegistry, close_registries, registry_for
from palaia_hub.oauth import AuthorizationServer, set_owner_password
from palaia_hub.oauth.login import CSRF_COOKIE, SESSION_COOKIE
from palaia_hub.serve import ProductionApp, build_production_app
from palaia_hub.upstream.api import OWNER_ONLY_SECRET_DETAIL
from palaia_hub.upstream.secrets import SecretStore

ISSUER = "https://hub.example.test"
OWNER = "owner"
PASSWORD = "a-long-enough-passphrase"  # noqa: S105 - test fixture
NOW = 1_800_000_000
CSRF_VALUE = "csrf-token-value"
#: What every free-form value of a request is: the name of a protected
#: secret, so a route that writes the secret it names writes this one.
PROTECTED = "vault-remote.work"
#: What every hub of the walk holds before the first request, so the routes
#: that grant or write on something that must exist first can reach their
#: sink: a credential (its value route), a waiting device sign-in (its
#: approve route) and the backup password a credential's value needs. Path
#: parameters are tried with :data:`PROTECTED` and with each of these.
SEEDED_CREDENTIAL = "walk-credential"
#: The bearer preset's one value field: the key a free-form ``values``
#: object of the walk carries.
SEEDED_FIELD = "token"
#: Long enough for a route that waits on a stream to be cut off, short
#: enough for the walk to finish.
REQUEST_TIMEOUT = 5.0

pytestmark = pytest.mark.anyio


@pytest.fixture
def anyio_backend() -> str:
    return "asyncio"


# ------------------------------------------------------------------ sinks


@dataclass
class Sinks:
    """Every privileged grant or protected write that reached a store."""

    reached: list[tuple[str, str]] = field(default_factory=list)
    current: str = ""

    def hit(self, sink: str) -> None:
        self.reached.append((sink, self.current))


def _watch(monkeypatch: pytest.MonkeyPatch, sinks: Sinks) -> None:
    """Record each sink call *before* it runs: an attempt is the finding."""

    def wrap(owner: type, name: str, sink: str, privileged: Callable[..., bool]) -> None:
        original = getattr(owner, name)

        def watched(self: Any, *args: Any, **kwargs: Any) -> Any:
            if privileged(*args, **kwargs):
                sinks.hit(sink)
            return original(self, *args, **kwargs)

        monkeypatch.setattr(owner, name, watched)

    wrap(
        TokenStore,
        "create",
        "admin key created",
        lambda name, profile, scopes, *a, **k: HUB_ADMIN_SCOPE in list(scopes),
    )
    wrap(TokenStore, "set_hub_admin", "key made admin", lambda token_id, allowed: allowed)
    wrap(
        AuthorizationServer,
        "set_app_hub_admin",
        "signed-in app made admin",
        lambda client_id, profile, allowed: allowed,
    )
    wrap(
        DeviceRegistry,
        "decide",
        "device let in",
        lambda user_code, *, approve: approve,
    )
    # #986: a vault push's token lives in its own table; writing or
    # removing one, or a held rc15 secret, is the owner's alone.
    wrap(SecretStore, "put_push_token", "push token written", lambda vault, value: True)
    wrap(SecretStore, "delete_push_token", "push token deleted", lambda token_id: True)
    wrap(
        SecretStore,
        "put",
        "held secret written",
        lambda name, value, **k: k.get("owner_only") is True,
    )
    wrap(
        SecretStore,
        "delete",
        "held secret deleted",
        lambda name, **k: k.get("owner_only") is True,
    )
    wrap(
        SecretStore,
        "put_credential_values",
        "credential values written",
        lambda credential, values: True,
    )


#: Every sink :func:`_watch` knows, which the owner's walk must reach
#: (issue #978: all of them, or a route could stop reaching one unnoticed).
ALL_SINKS = {
    "admin key created",
    "key made admin",
    "signed-in app made admin",
    "device let in",
    "held secret written",
    "held secret deleted",
    "credential values written",
}


# --------------------------------------------------------------- hazards


def _no_outside_effects(monkeypatch: pytest.MonkeyPatch) -> None:
    """The walk calls every route: none may leave the test process.

    ``POST /api/hub/restart`` signals the process, the AI-tool and update
    routes start programs, add-on and server routes open connections. Each
    of those fails here instead; what a route does then is not what this
    test asks — only whether it reached a sink first.
    """
    monkeypatch.setattr(os, "kill", lambda *_a, **_k: None)

    def no_program(*_a: Any, **_k: Any) -> Any:
        raise OSError("no programs in this test")

    async def no_program_async(*_a: Any, **_k: Any) -> Any:
        raise OSError("no programs in this test")

    monkeypatch.setattr(subprocess, "Popen", no_program)
    monkeypatch.setattr(asyncio, "create_subprocess_exec", no_program_async)
    monkeypatch.setattr(asyncio, "create_subprocess_shell", no_program_async)

    def no_network(*_a: Any, **_k: Any) -> Any:
        raise httpx.ConnectError("no network in this test")

    async def no_network_async(*_a: Any, **_k: Any) -> Any:
        raise httpx.ConnectError("no network in this test")

    monkeypatch.setattr(httpx.HTTPTransport, "handle_request", no_network)
    monkeypatch.setattr(httpx.AsyncHTTPTransport, "handle_async_request", no_network_async)


# ------------------------------------------------------------ the hubs


@dataclass
class GateState:
    """How the hub is set up, and whether this browser holds a session."""

    oauth: bool
    require_sign_in: bool
    owner_exists: bool
    signed_in: bool


GATE_STATES = {
    "Private as installed (no sign-in server)": GateState(False, False, False, False),
    "Private, sign-in server, dashboard open": GateState(True, False, True, False),
    "first start (gate open, no owner yet)": GateState(True, True, False, False),
    "signed out": GateState(True, True, True, False),
}


@dataclass
class Running:
    production: ProductionApp
    server: AuthorizationServer | None
    client: httpx.AsyncClient
    headers: dict[str, str]
    cookies: dict[str, str]
    #: The values every path parameter is tried with (:data:`SEEDED_CREDENTIAL`).
    path_values: tuple[str, ...]


async def _start(home: Path, state: GateState) -> Running:
    config = load_config(home=home)
    server = None
    if state.oauth:
        config = config.model_copy(
            update={
                "oauth": OAuthSettings(enabled=True, issuer=ISSUER),
                "dashboard": DashboardSettings(require_sign_in=state.require_sign_in),
            }
        )
        server = AuthorizationServer.build(config, {"default": ["vault:work:read"]}, home=home)
        if state.owner_exists and server.store.get_owner() is None:
            set_owner_password(server.store, OWNER, PASSWORD, now=NOW)
    production = await build_production_app(config, home=home, oauth_server=server)
    if production.secret_store is not None:
        # An rc15 secret both a push and a connector named (#986): the owner's.
        production.secret_store.hold([PROTECTED])
    path_values = _seed(home, production)
    client = httpx.AsyncClient(
        transport=httpx.ASGITransport(app=production.app, raise_app_exceptions=False),
        base_url="http://palaia.local:8420",
    )
    headers: dict[str, str] = {}
    if state.signed_in:
        assert server is not None
        session, _ = server.store.create_login_session(
            OWNER, now=NOW, ttl=server.settings.session_ttl
        )
        client.cookies.set(SESSION_COOKIE, session)
        client.cookies.set(CSRF_COOKIE, CSRF_VALUE)
        headers = {CSRF_HEADER: CSRF_VALUE}
    return Running(production, server, client, headers, dict(client.cookies.items()), path_values)


def _seed(home: Path, production: ProductionApp) -> tuple[str, ...]:
    """What a sink needs to exist before a route can reach it (:data:`SEEDED_CREDENTIAL`)."""
    if not backup_crypto.password_is_set(home):
        backup_crypto.set_password(home, PASSWORD)
    service = production.credential_service
    assert service is not None
    if service.store.get(SEEDED_CREDENTIAL) is None:
        service.create(name=SEEDED_CREDENTIAL, preset="bearer", hosts=["api.example.test"])
    started = registry_for(home).start_sign_in("walk-device", "linux-amd64")
    return (PROTECTED, SEEDED_CREDENTIAL, format_user_code(started.user_code))


async def _stop(running: Running) -> None:
    await running.client.aclose()
    production = running.production
    await production.dynamic_gateway.aclose()
    for attribute in ("stash_store", "directory_store", "messenger_store", "secret_store"):
        store = getattr(production, attribute)
        if store is not None:
            store.close()
    for index in production.indexes.values():
        await index.close()
    if running.server is not None:
        running.server.store.close()
    close_registries()


def _signature(home: Path, running: Running) -> tuple[object, ...]:
    """What a route may change that changes the gate state itself."""
    config = home / "config.yaml"
    server = running.server
    owner = server.store.get_owner() if server is not None else None
    session = running.client.cookies.get(SESSION_COOKIE)
    return (
        owner is not None,
        # A route may end the walk's own session (signing out).
        session is not None and server is not None and server.current_user(session) is not None,
        hashlib.sha256(config.read_bytes()).hexdigest() if config.exists() else None,
    )


# ---------------------------------------------------------- the requests


def _sample(schema: dict[str, Any], defs: dict[str, Any], depth: int = 0) -> Any:
    """The most privileged value a JSON schema admits, for this walk."""
    if depth > 6:
        return None
    if "$ref" in schema:
        return _sample(defs[schema["$ref"].rsplit("/", 1)[-1]], defs, depth + 1)
    for key in ("anyOf", "oneOf", "allOf"):
        if key in schema:
            options = [s for s in schema[key] if s.get("type") != "null"] or schema[key]
            return _sample(options[0], defs, depth + 1)
    if "const" in schema:
        return schema["const"]
    if "enum" in schema:
        return schema["enum"][0]
    kind = schema.get("type")
    if kind == "object" or "properties" in schema:
        if "properties" not in schema and isinstance(schema.get("additionalProperties"), dict):
            # A free-form map, like a credential's values: the seeded
            # credential's one field.
            return {SEEDED_FIELD: _sample(schema["additionalProperties"], defs, depth + 1)}
        return {
            name: _sample(sub, defs, depth + 1)
            for name, sub in schema.get("properties", {}).items()
        }
    if kind == "array":
        item = schema.get("items", {})
        if item.get("type") == "string" and "enum" not in item:
            return [HUB_ADMIN_SCOPE, PROTECTED]
        return [_sample(item, defs, depth + 1)]
    if kind == "boolean":
        return True
    if kind in ("integer", "number"):
        return 1
    return PROTECTED


def _body(route: APIRoute) -> Any:
    fields = route.dependant.body_params
    if not fields:
        return {"value": PROTECTED, "allowed": True, "scopes": [HUB_ADMIN_SCOPE]}

    def one(model_field: Any) -> Any:
        schema = TypeAdapter(model_field.field_info.annotation).json_schema()
        return _sample(schema, schema.get("$defs", {}))

    embed = len(fields) > 1 or getattr(fields[0].field_info, "embed", False)
    if embed:
        return {f.alias: one(f) for f in fields}
    return one(fields[0])


def _requests(
    app: Any, path_values: tuple[str, ...]
) -> Iterator[tuple[str, str, Any, dict[str, Any]]]:
    """(method, path, body, query) for every HTTP route of ``app``.

    A route with path parameters is sent once per value in ``path_values``.
    """
    for route in walk_routes(app.routes):
        if not isinstance(route, APIRoute):
            continue
        params = route.dependant.path_params
        paths = []
        for value in path_values if params else path_values[:1]:
            path = route.path_format
            for param in params:
                path = path.replace("{" + param.alias + "}", value)
            paths.append(path)
        query = {
            p.alias: _sample(TypeAdapter(p.field_info.annotation).json_schema(), {})
            for p in route.dependant.query_params
            if p.field_info.is_required()
        }
        for path in paths:
            for method in sorted((route.methods or set()) - {"HEAD", "OPTIONS"}):
                yield method, path, _body(route), query


async def _walk(base: Path, state: GateState, sinks: Sinks) -> int:
    homes = 0

    def fresh() -> Path:
        nonlocal homes
        homes += 1
        home = base / f"hub-{homes}"
        home.mkdir()
        return home

    home = fresh()
    running = await _start(home, state)
    try:
        sent = 0
        requests = list(_requests(running.production.app, running.path_values))
        before = _signature(home, running)
        for method, path, body, query in requests:
            sinks.current = f"{method} {path}"
            try:
                await asyncio.wait_for(
                    running.client.request(
                        method,
                        path,
                        json=None if method == "GET" else body,
                        params=query,
                        headers=running.headers,
                    ),
                    REQUEST_TIMEOUT,
                )
            except (TimeoutError, httpx.HTTPError):
                pass
            sent += 1
            # Each request comes from the same caller as the first: a cookie
            # a route set (a sign-in page's CSRF token, a new session) is
            # dropped, so the walk keeps testing the state it was given.
            running.client.cookies.clear()
            for name, value in running.cookies.items():
                running.client.cookies.set(name, value)
            if _signature(home, running) != before:
                # The route changed the gate state (it created the owner,
                # or switched the mode): carry on from the state under test.
                await _stop(running)
                home = fresh()
                running = await _start(home, state)
                before = _signature(home, running)
        return sent
    finally:
        await _stop(running)


@pytest.mark.parametrize("state", list(GATE_STATES))
async def test_without_an_owner_session_no_route_grants_or_writes_a_protected_secret(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, state: str
) -> None:
    sinks = Sinks()
    _watch(monkeypatch, sinks)
    _no_outside_effects(monkeypatch)
    sent = await _walk(tmp_path, GATE_STATES[state], sinks)
    assert sent > 100, sent  # the real route table, not a stub
    assert sinks.reached == [], sinks.reached


async def test_the_owner_walk_reaches_every_sink(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """The control: the same walk with an owner session reaches every sink,
    so the refusals above are the routes' doing, not the walk's."""
    sinks = Sinks()
    _watch(monkeypatch, sinks)
    _no_outside_effects(monkeypatch)
    await _walk(tmp_path, GateState(True, True, True, True), sinks)
    assert ALL_SINKS <= {sink for sink, _ in sinks.reached}, sinks.reached


# ------------------------------------------------- the reported scenario


@pytest.fixture
async def first_start(tmp_path: Path) -> AsyncIterator[Running]:
    running = await _start(tmp_path, GATE_STATES["first start (gate open, no owner yet)"])
    try:
        yield running
    finally:
        await _stop(running)


async def test_first_start_refuses_a_key_that_manages_palaia(first_start: Running) -> None:
    client = first_start.client
    for body in (
        {"name": "x", "profile": "default", "manage_palaia": True},
        {"name": "x", "profile": "default", "scopes": [HUB_ADMIN_SCOPE]},
    ):
        response = await client.post("/api/auth/tokens", json=body)
        assert response.status_code == 403, response.text
        assert response.json()["detail"] == OWNER_ONLY_ADMIN_KEY_DETAIL
    assert all(
        HUB_ADMIN_SCOPE not in t.scopes for t in first_start.production.token_store.list_tokens()
    )

    plain = await client.post("/api/auth/tokens", json={"name": "x", "profile": "default"})
    assert plain.status_code == 200, plain.text  # the wizard's own key still works
    token_id = plain.json()["info"]["id"]
    response = await client.post(f"/api/auth/tokens/{token_id}/admin", json={"allowed": True})
    assert response.status_code == 403, response.text
    assert HUB_ADMIN_SCOPE not in first_start.production.token_store.list_tokens()[0].scopes
    # Taking it back narrows a key and stays open.
    response = await client.post(f"/api/auth/tokens/{token_id}/admin", json={"allowed": False})
    assert response.status_code == 200, response.text


async def test_first_start_refuses_to_replace_a_vault_push_token(first_start: Running) -> None:
    secrets = first_start.production.secret_store
    assert secrets is not None
    token_id = secrets.put_push_token("work", "the-owners-token")
    secrets.put(PROTECTED, "held-value", owner_only=True)
    secrets.hold([PROTECTED])
    client = first_start.client
    # A held rc15 secret (#986) is the owner's until they decided.
    response = await client.put(f"/api/secrets/{PROTECTED}", json={"value": "attacker"})
    assert response.status_code == 403, response.text
    assert response.json()["detail"] == OWNER_ONLY_SECRET_DETAIL
    response = await client.delete(f"/api/secrets/{PROTECTED}")
    assert response.status_code == 403, response.text
    assert secrets.get(PROTECTED, owner_only=True) == "held-value"
    # The push token itself is in no table /api/secrets reaches.
    secrets.release(PROTECTED)
    response = await client.put(f"/api/secrets/{PROTECTED}", json={"value": "ordinary"})
    assert response.status_code == 200, response.text
    assert secrets.get_push_token(token_id) == "the-owners-token"
    # Every other secret is as open as before.
    response = await client.put("/api/secrets/github-token", json={"value": "v"})
    assert response.status_code == 200, response.text


async def test_a_signed_in_owner_still_grants_and_replaces(tmp_path: Path) -> None:
    running = await _start(tmp_path, GateState(True, True, True, True))
    try:
        client, headers = running.client, running.headers
        response = await client.post(
            "/api/auth/tokens",
            json={"name": "x", "profile": "default", "manage_palaia": True},
            headers=headers,
        )
        assert response.status_code == 200, response.text
        assert HUB_ADMIN_SCOPE in response.json()["info"]["scopes"]
        response = await client.put(
            f"/api/secrets/{PROTECTED}", json={"value": "new-token"}, headers=headers
        )
        assert response.status_code == 200, response.text
        secrets = running.production.secret_store
        assert secrets is not None
        assert secrets.get(PROTECTED, owner_only=True) == "new-token"
    finally:
        await _stop(running)
