"""Issue #971: the sign-in server's resource registry follows the profiles.

The class: **every path that adds or removes a profile while the hub runs
(the dashboard, the MCP admin tools, the first memory through ``add_vault``,
and config.yaml read at a start) keeps the sign-in server's list of profiles
and their grantable scopes in step with the gateway, in both directions —
and an operation that fails or is interrupted at any step leaves that list
exactly as it was before.**

Before the fix, a profile created in the dashboard with sign-in on answered
HTTP 500 (the verifier was built against the list read at start), a profile
the first memory created could not be signed in to until a restart, and the
hub-wide mounts only accepted the audiences known at start.

Steps mapped, each with a failure injected below:

* create (dashboard and admin tool): write the new generation → serve the
  path to the sign-in server → build its verifier → mount → write
  config.yaml (ENOSPC on the generation file and on config.yaml, a failed
  mount, a cancelled mount);
* delete: end the generation → withdraw the path → unmount → write
  config.yaml → revoke (ENOSPC on the generation file and on config.yaml);
* first memory (``add_vault``): write the generation → serve the paths →
  build the verifiers → mount each path (ENOSPC on the generation file, a
  failed and a cancelled mount of the second path);
* edit: a profile that gains a memory can be granted its scopes;
* start: what a later start reads from config.yaml (created at runtime,
  deleted at runtime).
"""

from __future__ import annotations

import asyncio
import contextlib
import errno
import os
import time
from collections.abc import AsyncIterator, Callable
from pathlib import Path
from typing import Any

import httpx
import pytest
from auth._asgi_mcp_client import mcp_client_transport
from fastmcp import Client
from signed_in_owner import SignedInOwner

from palaia_hub.config import load_config
from palaia_hub.gateway.config import CONSOLIDATION_PROFILE_PATH
from palaia_hub.gateway.dynamic import DynamicGateway
from palaia_hub.gateway.generations import FILE_NAME, ProfileGenerations
from palaia_hub.oauth import AuthorizationServer, pkce
from palaia_hub.oauth.errors import OAuthError
from palaia_hub.oauth.models import ClientRow
from palaia_hub.oauth.resources import ResourceRegistry
from palaia_hub.oauth.verifier import build_hub_auth
from palaia_hub.serve import ProductionApp, build_production_app
from palaia_hub.vault import VaultRegistry

pytestmark = pytest.mark.anyio

ISSUER = "https://testserver"
CLIENT_ID = "https://client.test/app.json"
REDIRECT = "https://client.test/callback"
VERIFIER = "v" * 64


@pytest.fixture
def anyio_backend() -> str:
    return "asyncio"


def _write_config(home: Path, profiles: list[str] | None) -> None:
    gateway = ""
    if profiles is not None:
        lines = "".join(f"    - path: {p}\n      vaults: [work]\n" for p in profiles)
        gateway = f"gateway:\n  profiles:\n{lines}"
    (home / "config.yaml").write_text(
        f"mode: locked\noauth:\n  enabled: true\n  issuer: {ISSUER}\n{gateway}",
        encoding="utf-8",
    )


@contextlib.asynccontextmanager
async def _hub(
    home: Path, profiles: list[str] | None, *, vault: bool = True
) -> AsyncIterator[tuple[ProductionApp, AuthorizationServer]]:
    """One start of a hub with sign-in on, assembled the way ``palaia serve`` does.

    The sign-in server gets exactly what ``_maybe_oauth_server`` gives it at
    a real start: no profile the config does not name is pre-seeded.
    """
    if vault and not (home / "vaults" / "work").exists():
        await VaultRegistry(home).create("work", home / "vaults" / "work", purpose="Work.")
    if not (home / "config.yaml").exists() or profiles is not None:
        _write_config(home, profiles)
    config = load_config(home=home, create_if_missing=False)
    from palaia_hub.cli import _gateway_profiles_for_oauth, _profile_scopes

    keys = sorted(VaultRegistry(home).names())
    server = AuthorizationServer.build(
        config, _profile_scopes(_gateway_profiles_for_oauth(config, keys)), home=home
    )
    server.store.put_client(
        ClientRow(
            client_id=CLIENT_ID,
            source="cimd",
            client_name="App",
            redirect_uris=(REDIRECT,),
            grant_types=("authorization_code", "refresh_token"),
            scopes=("vault:work:read", "vault:work:write", "vault:more:read"),
            created_at=int(time.time()),
            last_seen_at=int(time.time()),
        )
    )
    built = await build_production_app(config, home=home, oauth_server=server)
    try:
        async with built.app.router.lifespan_context(built.app):
            yield built, server
    finally:
        await built.dynamic_gateway.aclose()
        if built.stash_store is not None:
            built.stash_store.close()
        server.store.close()


def _rest(built: ProductionApp) -> httpx.AsyncClient:
    transport = httpx.ASGITransport(app=SignedInOwner(built.app), raise_app_exceptions=False)
    return httpx.AsyncClient(transport=transport, base_url="http://hub.test")


def _sign_in(built: ProductionApp, server: AuthorizationServer, path: str) -> Any:
    """What an AI app gets signing in to ``path``: the authorize step's own
    resolution (resource indicator → audience → scope ceiling → generation),
    then the token exchange."""
    audience = server.resources.resolve(f"{ISSUER}/mcp/{path}")
    scopes = server._resolve_scopes(None, audience)
    generation = server._generation_of(audience)
    code = server.store.create_code(
        client_id=CLIENT_ID,
        redirect_uri=REDIRECT,
        code_challenge=pkce.challenge_for(VERIFIER),
        audience=audience,
        subject="owner",
        scopes=list(scopes),
        now=server.now(),
        ttl=120,
        generation=generation.id if generation is not None else None,
    )
    return server.token(
        {
            "grant_type": "authorization_code",
            "code": code,
            "client_id": CLIENT_ID,
            "redirect_uri": REDIRECT,
            "code_verifier": VERIFIER,
        }
    )


async def _tools(built: ProductionApp, mount: str, token: str) -> set[str] | None:
    """The tool names ``token`` sees at ``/mcp/<mount>``; ``None`` when refused."""
    transport = mcp_client_transport(built.app, f"{ISSUER}/mcp/{mount}/", token=token)
    try:
        async with Client(transport) as client:
            return {t.name for t in await client.list_tools()}
    except Exception as exc:  # noqa: BLE001 - a refused token surfaces as a client error
        if any(m in str(exc) for m in ("401", "nauthorized", "404", "Session terminated")):
            return None
        raise


def _served(server: AuthorizationServer) -> tuple[tuple[str, ...], dict[str, tuple[str, ...]]]:
    return server.resources.profiles, server.grantable_scopes()


def _assert_not_served(server: AuthorizationServer, path: str) -> None:
    assert path not in server.resources.profiles
    assert path not in server.grantable_scopes()
    with pytest.raises(OAuthError):
        server.resources.resolve(f"{ISSUER}/mcp/{path}")
    with pytest.raises(OAuthError):
        server.protected_resource_metadata(path)


def _fail_writes(
    monkeypatch: pytest.MonkeyPatch, name: str, *, err: int = errno.ENOSPC
) -> Callable[[], None]:
    """Every atomic write onto a file called ``name`` fails with ``err`` until freed."""
    real = os.replace
    failing = [True]

    def replace(src: Any, dst: Any, *args: Any, **kwargs: Any) -> None:
        if failing[0] and Path(dst).name == name:
            raise OSError(err, os.strerror(err), str(dst))
        real(src, dst, *args, **kwargs)

    monkeypatch.setattr(os, "replace", replace)

    def free() -> None:
        failing[0] = False

    return free


# ------------------------------------------------------- the reported scenario


async def test_creating_a_tool_set_with_sign_in_on_works(tmp_path: Path) -> None:
    """The reported repro: hub with sign-in on and ``default``; create
    ``third`` in the dashboard. It answered HTTP 500."""
    async with _hub(tmp_path, ["default"]) as (built, server):
        async with _rest(built) as rest:
            created = await rest.post(
                "/api/gateway/profiles", json={"path": "third", "vaults": ["work"]}
            )
            assert created.status_code == 200, created.text
        # The sign-in server serves it now, with the scopes of what it carries.
        assert "third" in server.resources.profiles
        assert {"vault:work:read", "vault:work:write"} <= set(server.grantable_scopes()["third"])
        assert server.protected_resource_metadata("third")["resource"] == f"{ISSUER}/mcp/third"
        issued = _sign_in(built, server, "third")
        assert await _tools(built, "third", issued.access_token)
        # The hub-wide mounts accept it like a token of a profile from the start.
        assert await _tools(built, "stash", issued.access_token) is not None
        # A token of another profile still does not open it.
        other = _sign_in(built, server, "default")
        assert await _tools(built, "third", other.access_token) is None


async def test_the_admin_tool_creates_and_deletes_a_tool_set_with_sign_in_on(
    tmp_path: Path,
) -> None:
    """The MCP admin path (``palaia_tool_set_create``/``_delete``) runs the
    same route, so it keeps the sign-in server in step too."""
    async with _hub(tmp_path, ["default"]) as (built, server):
        admin = built.token_store.create(
            "ops", "default", ["vault:work:read", "vault:work:write", "hub:admin"]
        )
        transport = mcp_client_transport(built.app, f"{ISSUER}/mcp/default/", token=admin.token)
        async with Client(transport) as client:
            await client.call_tool("palaia_tool_set_create", {"path": "third", "vaults": ["work"]})
            assert "third" in server.resources.profiles
            issued = _sign_in(built, server, "third")
            assert await _tools(built, "third", issued.access_token)
            await client.call_tool(
                "palaia_tool_set_delete", {"profile_path": "third", "confirm": True}
            )
        _assert_not_served(server, "third")
        assert await _tools(built, "stash", issued.access_token) is None


# --------------------------------------------------- delete: the other direction


async def test_a_deleted_tool_set_leaves_the_sign_in_server_and_can_come_back(
    tmp_path: Path,
) -> None:
    async with _hub(tmp_path, ["default", "other"]) as (built, server):
        before = _sign_in(built, server, "other")
        async with _rest(built) as rest:
            assert (await rest.delete("/api/gateway/profiles/other")).status_code == 204
            _assert_not_served(server, "other")
            assert await _tools(built, "stash", before.access_token) is None
            created = await rest.post(
                "/api/gateway/profiles", json={"path": "other", "vaults": ["work"]}
            )
            assert created.status_code == 200, created.text
        assert "other" in server.resources.profiles
        # A new connection: the old token opens neither the profile nor the
        # hub-wide mounts; a fresh sign-in opens both.
        assert await _tools(built, "other", before.access_token) is None
        fresh = _sign_in(built, server, "other")
        assert await _tools(built, "other", fresh.access_token)
        assert await _tools(built, "stash", fresh.access_token) is not None


# ---------------------------------------------- create: a failure at every step


@pytest.mark.parametrize("target", [FILE_NAME, "config.yaml"])
async def test_a_create_that_cannot_be_saved_leaves_the_sign_in_server_as_it_was(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, target: str
) -> None:
    async with _hub(tmp_path, ["default"]) as (built, server):
        before = _served(server)
        async with _rest(built) as rest:
            free = _fail_writes(monkeypatch, target)
            refused = await rest.post(
                "/api/gateway/profiles", json={"path": "third", "vaults": ["work"]}
            )
            assert refused.status_code == 507, refused.text
            assert _served(server) == before
            _assert_not_served(server, "third")
            free()
            created = await rest.post(
                "/api/gateway/profiles", json={"path": "third", "vaults": ["work"]}
            )
            assert created.status_code == 200, created.text
        assert await _tools(built, "third", _sign_in(built, server, "third").access_token)


async def test_a_create_whose_mount_fails_or_is_cancelled_leaves_the_sign_in_server_as_it_was(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    async with _hub(tmp_path, ["default"]) as (built, server):
        before = _served(server)
        real = DynamicGateway._prepare_mount
        for failure in (RuntimeError("no mount"), asyncio.CancelledError()):

            async def broken(
                self: DynamicGateway, profile: Any, plan: Any = None, exc: BaseException = failure
            ) -> Any:
                raise exc

            monkeypatch.setattr(DynamicGateway, "_prepare_mount", broken)
            async with _rest(built) as rest:
                with contextlib.suppress(BaseException):
                    await rest.post(
                        "/api/gateway/profiles", json={"path": "third", "vaults": ["work"]}
                    )
            monkeypatch.setattr(DynamicGateway, "_prepare_mount", real)
            assert _served(server) == before
            _assert_not_served(server, "third")


async def test_an_edit_keeps_what_config_yaml_reserved_and_a_failed_one_changes_nothing(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """A profile config.yaml declares over a memory not created yet (#273)
    keeps its reserved scopes when an edit widens it; an edit whose mount
    fails leaves the sign-in server exactly as it was."""
    await VaultRegistry(tmp_path).create("work", tmp_path / "vaults" / "work", purpose="Work.")
    (tmp_path / "config.yaml").write_text(
        f"mode: locked\noauth:\n  enabled: true\n  issuer: {ISSUER}\n"
        "gateway:\n  profiles:\n    - path: default\n      vaults: [work]\n"
        "    - path: later\n      vaults: [more]\n",
        encoding="utf-8",
    )
    async with _hub(tmp_path, None) as (built, server):
        assert "vault:more:read" in server.grantable_scopes()["later"]
        before = _served(server)

        async def broken(self: DynamicGateway, profile: Any, plan: Any = None) -> Any:
            raise RuntimeError("no mount")

        real = DynamicGateway._prepare_mount
        monkeypatch.setattr(DynamicGateway, "_prepare_mount", broken)
        async with _rest(built) as rest:
            with contextlib.suppress(Exception):
                await rest.patch("/api/gateway/profiles/later", json={"vaults": ["work"]})
        monkeypatch.setattr(DynamicGateway, "_prepare_mount", real)
        assert _served(server) == before
        async with _rest(built) as rest:
            patched = await rest.patch("/api/gateway/profiles/later", json={"vaults": ["work"]})
            assert patched.status_code == 200, patched.text
        assert {"vault:more:read", "vault:work:read"} <= set(server.grantable_scopes()["later"])


# ---------------------------------------------- delete: a failure at every step


@pytest.mark.parametrize("target", [FILE_NAME, "config.yaml"])
async def test_a_delete_that_cannot_be_saved_keeps_the_tool_set_signed_in(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, target: str
) -> None:
    async with _hub(tmp_path, ["default", "other"]) as (built, server):
        issued = _sign_in(built, server, "other")
        before = _served(server)
        async with _rest(built) as rest:
            free = _fail_writes(monkeypatch, target)
            refused = await rest.delete("/api/gateway/profiles/other")
            assert refused.status_code == 507, refused.text
            free()
        assert _served(server) == before
        assert await _tools(built, "other", issued.access_token)
        assert await _tools(built, "stash", issued.access_token) is not None
        assert _sign_in(built, server, "other").access_token


# ------------------------------------------------- the first memory (add_vault)


async def test_the_first_memory_can_be_signed_in_to_without_a_restart(tmp_path: Path) -> None:
    """A hub with sign-in on and no memory: its sign-in server starts with no
    profile. The setup's first memory mounts ``default`` (and the curator's
    profile) through ``add_vault``; an AI app can sign in to it right away,
    and its token opens the hub-wide mounts too."""
    async with _hub(tmp_path, None, vault=False) as (built, server):
        assert server.resources.profiles == ()
        async with _rest(built) as rest:
            created = await rest.post("/api/vaults", json={"key": "work", "purpose": "Work."})
            assert created.status_code in (200, 201), created.text
        assert "default" in server.resources.profiles
        assert {"vault:work:read", "vault:work:write"} <= set(server.grantable_scopes()["default"])
        # Every profile but consolidation's (SPEC-702), which serves only the
        # hub's own runs and is no resource of the sign-in server.
        assert set(server.resources.profiles) == {
            p.path
            for p in built.dynamic_gateway.config.profiles
            if p.path != CONSOLIDATION_PROFILE_PATH
        }
        issued = _sign_in(built, server, "default")
        assert await _tools(built, "default", issued.access_token)
        assert await _tools(built, "stash", issued.access_token) is not None


@pytest.mark.parametrize("failure", ["enospc", "mount", "cancel"])
async def test_a_first_memory_that_cannot_be_mounted_leaves_the_sign_in_server_as_it_was(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, failure: str
) -> None:
    from palaia_hub.gateway.config import GatewayConfig, VaultMountConfig
    from palaia_hub.gateway.fake_vault import FakeVaultService

    _write_config(tmp_path, None)
    server = AuthorizationServer.build(
        load_config(home=tmp_path, create_if_missing=False), {}, home=tmp_path
    )
    gateway = DynamicGateway(
        GatewayConfig(),
        {},
        oauth_profiles=server,
        profile_generations=ProfileGenerations(tmp_path),
    )
    vault = VaultMountConfig(key="work", name="work", purpose="Work.")
    real = DynamicGateway._prepare_mount
    calls: list[str] = []

    async def second_fails(self: DynamicGateway, profile: Any, plan: Any = None) -> Any:
        calls.append(profile.path)
        if len(calls) == 2:
            raise RuntimeError("no mount") if failure == "mount" else asyncio.CancelledError()
        return await real(self, profile, plan)

    try:
        if failure == "enospc":
            free = _fail_writes(monkeypatch, FILE_NAME)
        else:
            monkeypatch.setattr(DynamicGateway, "_prepare_mount", second_fails)
        with pytest.raises((OSError, RuntimeError, asyncio.CancelledError)):
            await gateway.add_vault(vault, FakeVaultService(), profile_paths=["default", "curator"])
        assert server.resources.profiles == ()
        assert server.grantable_scopes() == {}
        assert gateway.config.profiles == [] and gateway.config.vaults == []
        assert gateway.profile_servers == {}
        if failure == "enospc":
            free()
        else:
            monkeypatch.setattr(DynamicGateway, "_prepare_mount", real)
        await gateway.add_vault(vault, FakeVaultService(), profile_paths=["default", "curator"])
        assert set(server.resources.profiles) == {"default", "curator"}
    finally:
        await gateway.aclose()
        server.store.close()


# ------------------------------------------------------------------- edits


async def test_a_tool_set_that_gains_a_memory_can_be_granted_it(tmp_path: Path) -> None:
    async with _hub(tmp_path, ["default"]) as (built, server):
        async with _rest(built) as rest:
            made = await rest.post("/api/vaults", json={"key": "more", "purpose": "More."})
            assert made.status_code in (200, 201), made.text
            patched = await rest.patch(
                "/api/gateway/profiles/default", json={"vaults": ["work", "more"]}
            )
            assert patched.status_code == 200, patched.text
        assert "vault:more:read" in server.grantable_scopes()["default"]
        assert "vault:work:read" in server.grantable_scopes()["default"]


# ------------------------------------------------------------------- restarts


async def test_a_restart_reads_the_same_tool_sets_the_running_hub_served(tmp_path: Path) -> None:
    async with _hub(tmp_path, ["default", "other"]) as (built, server):
        async with _rest(built) as rest:
            assert (await rest.delete("/api/gateway/profiles/other")).status_code == 204
            created = await rest.post(
                "/api/gateway/profiles", json={"path": "third", "vaults": ["work"]}
            )
            assert created.status_code == 200, created.text
        running = set(server.resources.profiles)
    async with _hub(tmp_path, None) as (built, server):
        assert set(server.resources.profiles) == running
        assert {p.path for p in built.dynamic_gateway.config.profiles} == {
            *running,
            CONSOLIDATION_PROFILE_PATH,
        }
        assert await _tools(built, "third", _sign_in(built, server, "third").access_token)


# --------------------------------------------- the hub-wide verifier, by itself


async def test_the_hub_wide_verifier_with_no_profile_accepts_no_access_token(
    tmp_path: Path,
) -> None:
    """fastmcp skips the audience check for an empty audience list; with no
    profile served, no access token may pass — whatever its audience."""
    from palaia_hub.oauth.keys import SigningKey

    key = SigningKey.load_or_create(tmp_path)
    resources = ResourceRegistry(ISSUER, [])
    hub = build_hub_auth(key=key, resources=resources)
    assert hub is not None
    now = int(time.time())
    token = key.sign(
        {
            "iss": ISSUER,
            "aud": f"{ISSUER}/anything",
            "sub": "owner",
            "client_id": CLIENT_ID,
            "iat": now,
            "exp": now + 300,
            "scope": "stash:read",
        }
    )
    assert await hub.verify_token(token) is None
