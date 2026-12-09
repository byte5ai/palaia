"""``hub:admin`` is granted only by an explicit choice (SPEC-703 principle 2).

For access keys: not by default, not with write scopes, not by any profile's
default set — only ``manage_palaia: true`` at creation, or the owner's
"manage palaia" switch later (``POST /api/auth/tokens/{id}/admin``), which
also takes it back. (The OAuth side: ``test_oauth_admin.py``; the
``.mcpb`` download's minted key: ``tests/mcpb/test_routes.py`` pins its
scopes to the vault's own.)
"""

from __future__ import annotations

from pathlib import Path

import pytest
from fastapi.testclient import TestClient

from palaia_hub.app import create_app
from palaia_hub.auth.store import TokenError, TokenRevokedError, TokenStore
from palaia_hub.config import HubConfig

ADMIN = "hub:admin"


def _client(tmp_path: Path) -> tuple[TestClient, TokenStore]:
    store = TokenStore(home=tmp_path)
    return TestClient(create_app(HubConfig(), token_store=store)), store


@pytest.mark.parametrize(
    "body",
    [
        {"name": "a", "profile": "default"},
        {"name": "a", "profile": "default", "scopes": ["vault:work:read", "vault:work:write"]},
        {"name": "a", "profile": "default", "manage_palaia": False},
        {"name": "a", "profile": "stash"},
        {"name": "a", "profile": "messenger"},
    ],
)
def test_a_new_access_key_never_manages_palaia_unless_asked(
    tmp_path: Path, body: dict[str, object]
) -> None:
    client, _store = _client(tmp_path)
    response = client.post("/api/auth/tokens", json=body)
    assert response.status_code == 200, response.text
    assert ADMIN not in response.json()["info"]["scopes"]


def test_manage_palaia_at_creation_grants_it(tmp_path: Path) -> None:
    client, store = _client(tmp_path)
    response = client.post(
        "/api/auth/tokens",
        json={"name": "ops", "profile": "default", "manage_palaia": True},
    )
    assert response.status_code == 200, response.text
    info = response.json()["info"]
    assert ADMIN in info["scopes"]
    # The default vault scopes are still there next to it.
    assert len(info["scopes"]) >= 1
    assert ADMIN in store.get(info["id"]).scopes


def test_the_owner_grants_and_takes_back_later(tmp_path: Path) -> None:
    client, store = _client(tmp_path)
    created = client.post("/api/auth/tokens", json={"name": "a", "profile": "default"}).json()
    token_id = created["info"]["id"]
    before = set(created["info"]["scopes"])

    granted = client.post(f"/api/auth/tokens/{token_id}/admin", json={"allowed": True})
    again = client.post(f"/api/auth/tokens/{token_id}/admin", json={"allowed": True})
    taken = client.post(f"/api/auth/tokens/{token_id}/admin", json={"allowed": False})

    assert granted.status_code == 200, granted.text
    assert set(granted.json()["scopes"]) == before | {ADMIN}
    assert again.json()["scopes"].count(ADMIN) == 1
    assert set(taken.json()["scopes"]) == before
    assert set(store.get(token_id).scopes) == before


def test_unknown_and_revoked_keys_cannot_be_switched(tmp_path: Path) -> None:
    client, _store = _client(tmp_path)
    created = client.post("/api/auth/tokens", json={"name": "a", "profile": "default"}).json()
    token_id = created["info"]["id"]
    client.delete(f"/api/auth/tokens/{token_id}")

    unknown = client.post("/api/auth/tokens/no-such-id/admin", json={"allowed": True})
    revoked = client.post(f"/api/auth/tokens/{token_id}/admin", json={"allowed": True})

    assert unknown.status_code == 404
    assert revoked.status_code == 409
    assert ADMIN not in client.get("/api/auth/tokens").json()[0]["scopes"]


def test_the_store_refuses_to_switch_a_revoked_or_unknown_key(tmp_path: Path) -> None:
    store = TokenStore(home=tmp_path)
    created = store.create("a", "default", ["vault:work:read"])
    store.revoke(created.info.id)
    with pytest.raises(TokenRevokedError):
        store.set_hub_admin(created.info.id, True)
    with pytest.raises(TokenError):
        store.set_hub_admin("no-such-id", True)


def test_the_switch_survives_a_restart(tmp_path: Path) -> None:
    store = TokenStore(home=tmp_path)
    created = store.create("a", "default", ["vault:work:read"])
    store.set_hub_admin(created.info.id, True)
    reopened = TokenStore(home=tmp_path)
    assert ADMIN in reopened.get(created.info.id).scopes
