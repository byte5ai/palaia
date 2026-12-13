"""SPEC-705 last round B3: a deleted AI-app connection takes everything with it.

A profile's path is only a name. Deleted and created again under the same
path, it is a new connection, and nothing given to the old one may reach it:

* the deleted path neither verifies callers nor has a generation any more;
* an old grants form cannot save the deleted path again, before or after a
  new connection takes the path;
* a grant to the earlier connection does not count for the new one;
* access keys and OAuth tokens issued for the earlier one stop working — by
  revocation when it is deleted, and by its generation in any case.

The class: everything the hub keys by profile path and keeps beyond the
profile's life — the token verifier, the credential grants, the ``plt_``
access keys (short-lived ones included), the OAuth sign-ins for its audience.
"""

from __future__ import annotations

import stat
import time
from collections.abc import AsyncIterator
from pathlib import Path
from typing import Any

import httpx
import pytest
from auth._asgi_mcp_client import mcp_client_transport
from fastmcp import Client
from fastmcp.server.auth import AccessToken, TokenVerifier
from signed_in_owner import SignedInOwner

import palaia_hub.auth.store as token_store_module
import palaia_hub.credentials.service as service_module
from palaia_hub.config import load_config
from palaia_hub.credentials import engine as gateway_engine
from palaia_hub.credentials.models import Grant
from palaia_hub.gateway.generations import (
    FILE_NAME,
    GENERATION_CLAIM,
    MIGRATED_FILE_NAME,
    Generation,
    ProfileGenerations,
)
from palaia_hub.oauth.verifier import ProfileAuth
from palaia_hub.serve import ProductionApp, build_production_app
from palaia_hub.vault import VaultRegistry

from .conftest import API_HOST, CANARY_ID, CANARY_SECRET, FakeApi, TlsFiles

pytestmark = pytest.mark.anyio

BASE_URL = "https://testserver"
SCOPES = ["vault:work:read", "vault:work:write"]
CREDENTIAL_TOOLS = {"palaia_api_request", "palaia_credentials_list"}


@pytest.fixture
async def production(
    tmp_path: Path, fake_api: FakeApi, test_ca: TlsFiles, monkeypatch: pytest.MonkeyPatch
) -> AsyncIterator[ProductionApp]:
    monkeypatch.setattr(service_module, "_hub_password_is_set", lambda home: lambda: True)
    registry = VaultRegistry(tmp_path)
    await registry.create("work", tmp_path / "vaults" / "work", purpose="Work notes.")
    (tmp_path / "config.yaml").write_text(
        "mode: locked\n"
        "gateway:\n  profiles:\n    - path: default\n      vaults: [work]\n"
        "    - path: other\n      vaults: [work]\n",
        encoding="utf-8",
    )
    config = load_config(home=tmp_path, create_if_missing=False)
    seam = gateway_engine.TestSeam(
        host_overrides={API_HOST: f"127.0.0.1:{fake_api.port}"}, extra_ca_file=test_ca.ca_file
    )
    built = await build_production_app(config, home=tmp_path, credential_test_seam=seam)
    try:
        async with built.app.router.lifespan_context(built.app):
            yield built
    finally:
        await built.dynamic_gateway.aclose()
        if built.stash_store is not None:
            built.stash_store.close()


def _rest(production: ProductionApp) -> httpx.AsyncClient:
    """The dashboard's REST surface, as the signed-in owner uses it."""
    transport = httpx.ASGITransport(app=SignedInOwner(production.app))
    return httpx.AsyncClient(transport=transport, base_url="http://hub.test")


async def _credential(production: ProductionApp) -> None:
    service = production.credential_service
    assert service is not None
    service.create(name="hf", preset="higgsfield", purpose="Video jobs.", hosts=[API_HOST])
    service.set_values("hf", {"key_id": CANARY_ID, "secret": CANARY_SECRET})


async def _tools(production: ProductionApp, path: str, token: str) -> set[str] | None:
    """The tool names ``token`` sees on ``path``; ``None`` when it is refused."""
    transport = mcp_client_transport(production.app, f"{BASE_URL}/mcp/{path}/", token=token)
    try:
        async with Client(transport) as client:
            return {t.name for t in await client.list_tools()}
    except Exception as exc:  # noqa: BLE001 - a refused token surfaces as a client error
        if "401" in str(exc) or "nauthorized" in str(exc):
            return None
        raise


async def _recreate(rest: httpx.AsyncClient, path: str) -> None:
    created = await rest.post("/api/gateway/profiles", json={"path": path, "vaults": ["work"]})
    assert created.status_code in (200, 201), created.text


async def test_a_deleted_profile_neither_verifies_nor_has_a_generation(
    production: ProductionApp,
) -> None:
    """The reported probe: after the delete it said configured=false, verified=true."""
    gateway = production.dynamic_gateway
    assert gateway.verifies("other")
    async with _rest(production) as rest:
        assert (await rest.delete("/api/gateway/profiles/other")).status_code == 204
    assert not gateway.verifies("other")
    assert gateway.generation_id("other") is None


async def test_an_old_grants_form_cannot_grant_a_deleted_or_recreated_connection(
    production: ProductionApp,
) -> None:
    await _credential(production)
    gateway = production.dynamic_gateway
    first = gateway.generation_id("other")
    old_form = {"grants": [{"kind": "profile", "id": "other", "generation": first}]}
    async with _rest(production) as rest:
        granted = await rest.put("/api/credentials/hf/grants", json=old_form)
        assert granted.status_code == 200, granted.text
        assert (await rest.delete("/api/gateway/profiles/other")).status_code == 204
        assert production.credential_service is not None
        assert production.credential_service.store.require("hf").grants == []
        # The form loaded before the delete saves again: the path is gone.
        again = await rest.put("/api/credentials/hf/grants", json=old_form)
        assert again.status_code == 422, again.text
        await _recreate(rest, "other")
        second = gateway.generation_id("other")
        assert second is not None and second != first
        # A new connection under the old path: the old form still cannot
        # grant it, with its generation or without one.
        for grant in (
            {"kind": "profile", "id": "other", "generation": first},
            {"kind": "profile", "id": "other"},
        ):
            stale = await rest.put("/api/credentials/hf/grants", json={"grants": [grant]})
            assert stale.status_code == 422, stale.text
        assert production.credential_service.store.require("hf").grants == []
        fresh = {"grants": [{"kind": "profile", "id": "other", "generation": second}]}
        assert (await rest.put("/api/credentials/hf/grants", json=fresh)).status_code == 200
        listed = (await rest.get("/api/gateway/profiles")).json()
    assert {p["path"]: p["generation"] for p in listed}["other"] == second


async def test_a_grant_to_an_earlier_connection_does_not_reach_a_new_one(
    production: ProductionApp,
) -> None:
    """Even a grant that survived the delete (written straight to the store,
    as a crash between the two steps would leave it) counts only for the
    connection it was given to."""
    await _credential(production)
    service = production.credential_service
    assert service is not None
    gateway = production.dynamic_gateway
    first = gateway.generation_id("other")
    async with _rest(production) as rest:
        assert (await rest.delete("/api/gateway/profiles/other")).status_code == 204
        await _recreate(rest, "other")
    stored = service.store.require("hf")
    service.store.save(
        stored.model_copy(update={"grants": [Grant(kind="profile", id="other", generation=first)]})
    )
    await gateway.rebuild_profiles({"other"})
    assert "other" not in service.profiles_with_grants()
    token = production.token_store.create("app", "other", SCOPES).token
    tools = await _tools(production, "other", token)
    assert tools is not None and not CREDENTIAL_TOOLS & tools
    # The same grant given to the connection as it is now does reach it.
    await service.set_grants(
        "hf", [Grant(kind="profile", id="other", generation=gateway.generation_id("other"))]
    )
    tools = await _tools(production, "other", token)
    assert tools is not None and CREDENTIAL_TOOLS <= tools


async def test_access_keys_of_a_deleted_connection_are_revoked(
    production: ProductionApp,
) -> None:
    old = production.token_store.create("app", "other", SCOPES)
    short_id, _ = production.token_store.issue_ephemeral(
        "session", "other", SCOPES, ttl_seconds=600
    )
    kept = production.token_store.create("app", "default", SCOPES)
    async with _rest(production) as rest:
        assert (await rest.delete("/api/gateway/profiles/other")).status_code == 204
        await _recreate(rest, "other")
    assert production.token_store.get(old.info.id).revoked_at is not None
    assert not production.token_store.is_ephemeral(short_id)
    assert production.token_store.get(kept.info.id).revoked_at is None
    assert await _tools(production, "other", old.token) is None


async def test_a_key_issued_before_the_connection_was_created_is_refused(
    production: ProductionApp, monkeypatch: pytest.MonkeyPatch
) -> None:
    """Bound to the generation, not only revoked: a key minted for the earlier
    connection and somehow not revoked still does not open the new one."""
    real_now = token_store_module._now
    monkeypatch.setattr(
        token_store_module,
        "_now",
        lambda: time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime(time.time() - 30)),
    )
    old = production.token_store.create("app", "other", SCOPES)
    monkeypatch.setattr(token_store_module, "_now", real_now)
    gateway = production.dynamic_gateway
    # Deleted and created again on the gateway directly: no revocation runs.
    await gateway.remove_profile("other")
    await gateway.upsert_profile("other", ["work"], auth=_auth_for(production, "other"))
    assert production.token_store.get(old.info.id).revoked_at is None
    assert await _tools(production, "other", old.token) is None
    new = production.token_store.create("app", "other", SCOPES)
    assert await _tools(production, "other", new.token) is not None


def _auth_for(production: ProductionApp, path: str) -> Any:
    from palaia_hub.oauth.verifier import build_profile_auth

    return build_profile_auth([path], token_store=production.token_store)[path]


# ------------------------------------------------------------ units


class _Fixed(TokenVerifier):
    def __init__(self, generation: str | None) -> None:
        super().__init__()
        self._generation = generation

    async def verify_token(self, token: str) -> AccessToken | None:
        claims = {GENERATION_CLAIM: self._generation} if self._generation is not None else {}
        return AccessToken(token=token, client_id="c", scopes=[], claims=claims)


_NOW = Generation(id="g2", born=2_000.5)
_LEGACY = Generation(id="g1", born=0.0, legacy=True)


@pytest.mark.parametrize(
    ("current", "issued_to", "accepted"),
    [
        (None, "g2", False),  # the profile is gone, or the record is damaged
        (_NOW, "g2", True),  # issued to the connection as it is now
        (_NOW, "g1", False),  # issued to an earlier one, whatever the time
        (_NOW, None, False),  # from before generations: not this connection's
        (_LEGACY, None, True),  # from before generations, for the adopted one
        (_LEGACY, "g1", True),
        (_LEGACY, "g2", False),
    ],
)
async def test_profile_auth_accepts_only_tokens_of_the_current_generation(
    current: Generation | None, issued_to: str | None, accepted: bool
) -> None:
    auth = ProfileAuth(verifiers=[_Fixed(issued_to)])
    assert await auth.verify_token("t") is not None
    auth.bind_generation(lambda: current)
    assert (await auth.verify_token("t") is not None) is accepted


def test_generations_are_kept_owner_only_and_survive_a_restart(tmp_path: Path) -> None:
    clock = [100.0]
    generations = ProfileGenerations(tmp_path, clock=lambda: clock[0])
    assert generations.adopt(["default"]) == []
    legacy = generations.current("default")
    assert legacy is not None and legacy.legacy
    created = generations.begin("other")
    assert created.born == 100.0 and not created.legacy
    for name in (FILE_NAME, MIGRATED_FILE_NAME):
        assert stat.S_IMODE((tmp_path / name).stat().st_mode) == 0o600
    again = ProfileGenerations(tmp_path)
    again.adopt(["default", "other"])
    assert again.current("default") == legacy and again.current("other") == created
    again.end("other")
    reborn = ProfileGenerations(tmp_path, clock=lambda: clock[0])
    reborn.adopt(["default"])
    second = reborn.begin("other")
    assert second.id != created.id and not second.legacy
    # Gone from the config at a start, then back by hand: a new connection.
    gone = ProfileGenerations(tmp_path)
    assert gone.adopt(["default"]) == ["other"]
    back = ProfileGenerations(tmp_path)
    back.adopt(["default", "other"])
    third = back.current("other")
    assert third is not None and third.id != second.id and not third.legacy


def test_deleting_a_connection_revokes_its_oauth_sign_ins(tmp_path: Path) -> None:
    from palaia_hub.oauth.store import OAuthStore

    store = OAuthStore(tmp_path)
    store.open()
    try:
        audience = "https://hub.example.test/other"
        kept = "https://hub.example.test/default"
        with store._write() as conn:
            for aud in (audience, kept):
                conn.execute(
                    "INSERT INTO grants (grant_id, client_id, subject, audience, scopes, "
                    "created_at) VALUES (?, 'c', 'owner', ?, '[]', 1)",
                    (aud[-5:], aud),
                )
        assert store.revoke_audience(audience, now=5) == 1
        assert store.get_grant(audience[-5:]).revoked_at == 5  # type: ignore[union-attr]
        assert store.get_grant(kept[-5:]).revoked_at is None  # type: ignore[union-attr]
    finally:
        store.close()
