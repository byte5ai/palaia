"""Refresh tokens only for a client registered for them (issue #717).

RFC 6749 §5.1 makes the refresh token optional, and §5.2 answers a grant
the client is not authorized to use with ``unauthorized_client``. The token
endpoint used to issue a refresh token on every code exchange and to accept
one from any client; it now reads the client's stored ``grant_types``:

* a client registered with ``refresh_token`` — every client that lists it,
  and every client that lists no grant types at all (the hub's default,
  which is what the Claude Desktop extension's proxy relies on) — gets one
  and can use it, as before;
* a client registered with ``authorization_code`` only gets an access token
  and no refresh token, and a refresh token it still holds from an older
  hub is refused before anything is spent.
"""

from __future__ import annotations

from dataclasses import replace
from typing import Any

import httpx
import pytest

from palaia_hub.oauth.pkce import challenge_for

from .harness import (
    CIMD_CLIENT_ID,
    CIMD_DOCUMENT,
    CIMD_REDIRECT_URI,
    OWNER_PASSWORD,
    OWNER_USERNAME,
    Harness,
    authorize_with_consent,
)

BASE_URL = "https://testserver"
VERIFIER = "refresh-grant-code-verifier-with-plenty-of-entropy-0123"
DCR_REDIRECT_URI = "http://127.0.0.1/callback"
CODE_ONLY_CIMD_ID = "https://client.test/code-only.json"

BOTH = ["authorization_code", "refresh_token"]
CODE_ONLY = ["authorization_code"]


def _http(harness: Harness) -> httpx.AsyncClient:
    return httpx.AsyncClient(
        transport=httpx.ASGITransport(app=harness.app),
        base_url=BASE_URL,
        follow_redirects=False,
    )


async def _sign_in(http: httpx.AsyncClient) -> None:
    await http.get("/oauth/login")
    response = await http.post(
        "/oauth/login",
        data={
            "username": OWNER_USERNAME,
            "password": OWNER_PASSWORD,
            "csrf_token": http.cookies["palaia_oauth_login_csrf"],
            "next": "",
        },
    )
    assert response.status_code == 303, response.text


async def _register(http: httpx.AsyncClient, grant_types: list[str] | None) -> str:
    body: dict[str, Any] = {"client_name": "Test app", "redirect_uris": [DCR_REDIRECT_URI]}
    if grant_types is not None:
        body["grant_types"] = grant_types
    response = await http.post("/oauth/register", json=body)
    assert response.status_code == 201, response.text
    return str(response.json()["client_id"])


async def _client(
    harness: Harness, http: httpx.AsyncClient, how: str, grant_types: list[str] | None
) -> tuple[str, str]:
    """Register a client the way ``how`` says; return its id and redirect URI."""
    if how == "dcr":
        return await _register(http, grant_types), DCR_REDIRECT_URI
    if grant_types == BOTH:
        return CIMD_CLIENT_ID, CIMD_REDIRECT_URI
    harness.cimd.documents[CODE_ONLY_CIMD_ID] = {
        **CIMD_DOCUMENT,
        "client_id": CODE_ONLY_CIMD_ID,
        "grant_types": grant_types,
    }
    return CODE_ONLY_CIMD_ID, CIMD_REDIRECT_URI


async def _exchange(
    harness: Harness, http: httpx.AsyncClient, client_id: str, redirect_uri: str
) -> httpx.Response:
    authorize = await authorize_with_consent(
        http,
        "/oauth/authorize",
        params={
            "response_type": "code",
            "client_id": client_id,
            "redirect_uri": redirect_uri,
            "code_challenge": challenge_for(VERIFIER),
            "code_challenge_method": "S256",
            "state": "s",
            "resource": harness.resource_url("alpha"),
        },
    )
    assert authorize.status_code == 303, authorize.text
    code = httpx.URL(authorize.headers["location"]).params["code"]
    return await http.post(
        "/oauth/token",
        data={
            "grant_type": "authorization_code",
            "code": code,
            "client_id": client_id,
            "redirect_uri": redirect_uri,
            "code_verifier": VERIFIER,
        },
    )


async def _refresh(http: httpx.AsyncClient, refresh_token: str, client_id: str) -> httpx.Response:
    return await http.post(
        "/oauth/token",
        data={
            "grant_type": "refresh_token",
            "refresh_token": refresh_token,
            "client_id": client_id,
        },
    )


@pytest.mark.anyio
@pytest.mark.parametrize(
    ("how", "grant_types"),
    [("dcr", None), ("dcr", BOTH), ("cimd", BOTH)],
    ids=["dcr-without-grant-types", "dcr-with-refresh", "cimd-with-refresh"],
)
async def test_a_client_registered_for_refresh_gets_and_uses_a_refresh_token(
    harness: Harness, how: str, grant_types: list[str] | None
) -> None:
    """``dcr-without-grant-types`` is the Claude Desktop extension's proxy
    (``tools/build-mcpb/proxy/palaia-proxy.mjs``), which lists no grant
    types and refreshes; the other two are the published Claude Code, Codex
    and ChatGPT documents, and the Python SDK's and Gemini CLI's DCR
    requests, which list both grants."""
    async with harness.app.router.lifespan_context(harness.app):
        async with _http(harness) as http:
            await _sign_in(http)
            client_id, redirect_uri = await _client(harness, http, how, grant_types)
            exchanged = await _exchange(harness, http, client_id, redirect_uri)
            assert exchanged.status_code == 200, exchanged.text
            tokens = exchanged.json()
            assert tokens["refresh_token"]

            refreshed = await _refresh(http, str(tokens["refresh_token"]), client_id)

    assert refreshed.status_code == 200, refreshed.text
    assert refreshed.json()["refresh_token"] != tokens["refresh_token"]
    stored = harness.store.get_client(client_id)
    assert stored is not None
    assert stored.grant_types == tuple(BOTH)


@pytest.mark.anyio
@pytest.mark.parametrize("how", ["dcr", "cimd"])
async def test_a_client_registered_without_refresh_gets_no_refresh_token(
    harness: Harness, how: str
) -> None:
    async with harness.app.router.lifespan_context(harness.app):
        async with _http(harness) as http:
            await _sign_in(http)
            client_id, redirect_uri = await _client(harness, http, how, CODE_ONLY)
            exchanged = await _exchange(harness, http, client_id, redirect_uri)

    assert exchanged.status_code == 200, exchanged.text
    tokens = exchanged.json()
    assert tokens["access_token"]
    assert "refresh_token" not in tokens
    stored = harness.store.get_client(client_id)
    assert stored is not None
    assert stored.grant_types == tuple(CODE_ONLY)
    # Nothing for the dashboard to list as a lasting sign-in, either.
    assert harness.store.live_sign_ins(harness.clock()) == []


@pytest.mark.anyio
async def test_a_refresh_token_is_refused_once_the_registration_lacks_the_grant(
    harness: Harness,
) -> None:
    """The row an older hub left behind: the client listed only
    ``authorization_code`` and still received a refresh token. Simulated by
    narrowing the stored row after the token was issued. The refusal comes
    before the rotation, so the token is not spent — the same token works
    again once the registration includes the grant."""
    async with harness.app.router.lifespan_context(harness.app):
        async with _http(harness) as http:
            await _sign_in(http)
            client_id = await _register(http, BOTH)
            exchanged = await _exchange(harness, http, client_id, DCR_REDIRECT_URI)
            assert exchanged.status_code == 200, exchanged.text
            held = str(exchanged.json()["refresh_token"])

            row = harness.store.get_client(client_id)
            assert row is not None
            harness.store.put_client(replace(row, grant_types=tuple(CODE_ONLY)))

            refused = await _refresh(http, held, client_id)
            without_client_id = await http.post(
                "/oauth/token", data={"grant_type": "refresh_token", "refresh_token": held}
            )
            token_row = harness.store.get_refresh_token(held)

            harness.store.put_client(row)
            again = await _refresh(http, held, client_id)

    for response in (refused, without_client_id):
        assert response.status_code == 400, response.text
        assert response.json()["error"] == "unauthorized_client"
        assert "access_token" not in response.json()
    assert token_row is not None
    assert token_row.rotated_at is None
    assert token_row.revoked_at is None
    assert again.status_code == 200, again.text


@pytest.mark.anyio
@pytest.mark.parametrize("grant_types", [BOTH, CODE_ONLY], ids=["with-refresh", "code-only"])
async def test_an_unknown_refresh_token_stays_invalid_grant(
    harness: Harness, grant_types: list[str]
) -> None:
    """A token the hub never issued is ``invalid_grant`` for every client,
    never ``unauthorized_client``: the MCP TypeScript SDK answers
    ``unauthorized_client`` by dropping its registration and registering
    again, so a stale token must not turn into a new client each time."""
    async with harness.app.router.lifespan_context(harness.app):
        async with _http(harness) as http:
            await _sign_in(http)
            client_id = await _register(http, grant_types)
            response = await _refresh(http, "never-issued-refresh-token", client_id)

    assert response.status_code == 400, response.text
    assert response.json()["error"] == "invalid_grant"
