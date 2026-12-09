"""The one check that decides who may manage palaia (``AdminGuard.denial``).

Fail-closed in every direction: no token, a token without ``hub:admin``, a
``plt_`` token whose record no longer grants it (revoked, taken back,
unknown), an OAuth token whose grant no longer holds it, a hub with the
relevant store missing, and any exception while looking — all refused.
"""

from __future__ import annotations

from pathlib import Path

import pytest
from fastmcp.server.auth import AccessToken

from palaia_hub.admin.guard import REFUSED, AdminGuard
from palaia_hub.auth.store import TokenStore

from .conftest import VAULT_SCOPES, access_token

AUDIENCE = "https://hub.example.test/mcp/default"


class FakeOAuth:
    """Answers ``grant_allows_hub_admin`` from a fixed set of live grants."""

    def __init__(self, live: set[tuple[str, str]] | None = None, *, broken: bool = False) -> None:
        self.live = live or set()
        self.broken = broken
        self.asked: list[tuple[str, str]] = []

    def grant_allows_hub_admin(self, client_id: str, audience: str) -> bool:
        self.asked.append((client_id, audience))
        if self.broken:
            raise RuntimeError("store is gone")
        return (client_id, audience) in self.live


def _jwt(client_id: str = "https://app.test/client.json", *, scopes: list[str]) -> AccessToken:
    return AccessToken(
        token="eyJ.header.payload",
        client_id=client_id,
        scopes=scopes,
        claims={"aud": AUDIENCE, "client_id": client_id},
    )


@pytest.fixture
def store(tmp_path: Path) -> TokenStore:
    return TokenStore(home=tmp_path)


def test_no_token_is_refused(store: TokenStore) -> None:
    assert AdminGuard(token_store=store, oauth_server=None).denial(None) == REFUSED


def test_a_token_without_the_scope_is_refused(store: TokenStore) -> None:
    created = store.create("plain", "default", VAULT_SCOPES)
    guard = AdminGuard(token_store=store, oauth_server=None)
    assert guard.denial(access_token(created)) == REFUSED


def test_a_token_with_the_scope_is_admitted(store: TokenStore) -> None:
    created = store.create("ops", "default", [*VAULT_SCOPES, "hub:admin"])
    guard = AdminGuard(token_store=store, oauth_server=None)
    assert guard.denial(access_token(created)) is None


def test_a_revoked_token_is_refused_although_it_named_the_scope(store: TokenStore) -> None:
    created = store.create("ops", "default", ["hub:admin"])
    token = access_token(created)
    store.revoke(created.info.id)
    assert AdminGuard(token_store=store, oauth_server=None).denial(token) == REFUSED


def test_taking_the_scope_back_refuses_the_next_call(store: TokenStore) -> None:
    created = store.create("ops", "default", ["hub:admin"])
    token = access_token(created)  # verified before the change: still names it
    guard = AdminGuard(token_store=store, oauth_server=None)
    assert guard.denial(token) is None
    store.set_hub_admin(created.info.id, False)
    assert guard.denial(token) == REFUSED


def test_a_token_claiming_the_scope_its_record_lacks_is_refused(store: TokenStore) -> None:
    created = store.create("plain", "default", VAULT_SCOPES)
    forged = AccessToken(
        token=created.token, client_id=created.info.id, scopes=[*VAULT_SCOPES, "hub:admin"]
    )
    assert AdminGuard(token_store=store, oauth_server=None).denial(forged) == REFUSED


def test_an_unknown_token_id_is_refused(store: TokenStore) -> None:
    ghost = AccessToken(token="plt_ghost", client_id="no-such-id", scopes=["hub:admin"])
    assert AdminGuard(token_store=store, oauth_server=None).denial(ghost) == REFUSED


def test_without_a_token_store_no_access_key_is_admitted(store: TokenStore) -> None:
    created = store.create("ops", "default", ["hub:admin"])
    guard = AdminGuard(token_store=None, oauth_server=FakeOAuth())
    assert guard.denial(access_token(created)) == REFUSED


def test_an_oauth_token_needs_a_live_grant_that_holds_the_scope() -> None:
    oauth = FakeOAuth()
    guard = AdminGuard(token_store=None, oauth_server=oauth)  # type: ignore[arg-type]
    token = _jwt(scopes=["vault:work:read", "hub:admin"])
    assert guard.denial(token) == REFUSED
    oauth.live.add((token.client_id, AUDIENCE))
    assert guard.denial(token) is None
    assert oauth.asked[-1] == (token.client_id, AUDIENCE)


def test_an_oauth_token_without_the_scope_is_refused_before_the_grant_is_asked() -> None:
    token = _jwt(scopes=["vault:work:read"])
    oauth = FakeOAuth({(token.client_id, AUDIENCE)})
    guard = AdminGuard(token_store=None, oauth_server=oauth)  # type: ignore[arg-type]
    assert guard.denial(token) == REFUSED
    assert oauth.asked == []


def test_an_oauth_token_without_an_audience_is_refused() -> None:
    token = AccessToken(token="eyJ.x.y", client_id="app", scopes=["hub:admin"], claims={})
    oauth = FakeOAuth({("app", AUDIENCE)})
    guard = AdminGuard(token_store=None, oauth_server=oauth)  # type: ignore[arg-type]
    assert guard.denial(token) == REFUSED


def test_without_a_sign_in_server_no_oauth_token_is_admitted() -> None:
    guard = AdminGuard(token_store=None, oauth_server=None)
    assert guard.denial(_jwt(scopes=["hub:admin"])) == REFUSED


def test_an_error_while_checking_refuses() -> None:
    token = _jwt(scopes=["hub:admin"])
    oauth = FakeOAuth({(token.client_id, AUDIENCE)}, broken=True)
    guard = AdminGuard(token_store=None, oauth_server=oauth)  # type: ignore[arg-type]
    assert guard.denial(token) == REFUSED
