"""SPEC-703 over OAuth: an app signed in with the owner's account manages
palaia only when the owner ticked "manage palaia" on the consent page, and
loses it the moment the owner takes it back.

* the box is there, unticked, and never a hidden field the app could fill;
* allowing without ticking it grants no ``hub:admin`` — even when the app
  asks for that scope, or smuggles the form field into the authorize URL;
* ticking it grants it: the app lists and calls the admin tools, and keeps
  the permission across a refresh;
* the owner takes it back in the dashboard (``POST /api/auth/sign-ins/admin``)
  and the very next call with the *same* access token is refused, although
  that token still names the scope.
"""

from __future__ import annotations

from collections.abc import Iterator
from pathlib import Path
from typing import Any

import httpx
import pytest
from auth._asgi_mcp_client import mcp_client_transport
from fastmcp import Client
from fastmcp.exceptions import ToolError
from oauth.harness import (
    CIMD_CLIENT_ID,
    CIMD_REDIRECT_URI,
    Harness,
    approve_consent,
    build_harness,
    is_consent_page,
)
from oauth.test_flow_e2e import BASE_URL, VERIFIER, ScriptedClient, _client

from palaia_hub.admin_session import CSRF_HEADER
from palaia_hub.oauth.login import CSRF_COOKIE
from palaia_hub.oauth.pkce import challenge_for

pytestmark = pytest.mark.anyio

PROFILE = "alpha"


@pytest.fixture
def harness(tmp_path: Path) -> Iterator[Harness]:
    built = build_harness(tmp_path, with_admin=True)
    try:
        yield built
    finally:
        built.store.close()
        if built.admin_toolkit is not None:
            built.admin_toolkit.close()


async def _consent_page(scripted: ScriptedClient, **extra: str) -> httpx.Response:
    metadata = await scripted.authorization_server_metadata(scripted.harness.server.issuer)
    params = {
        "response_type": "code",
        "client_id": CIMD_CLIENT_ID,
        "redirect_uri": CIMD_REDIRECT_URI,
        "code_challenge": challenge_for(VERIFIER),
        "code_challenge_method": "S256",
        "state": "opaque-state",
        "resource": scripted.harness.resource_url(PROFILE),
        **extra,
    }
    page = await scripted.authorize_page(metadata, params)
    assert is_consent_page(page), page.text[:300]
    return page


async def _sign_in_app(
    scripted: ScriptedClient, *, tick: bool, **extra: str
) -> tuple[httpx.Response, dict[str, Any]]:
    page = await _consent_page(scripted, **extra)
    answer = await approve_consent(
        scripted.http, page, ticked={"manage_palaia": "yes"} if tick else None
    )
    metadata = await scripted.authorization_server_metadata(scripted.harness.server.issuer)
    code = await scripted.code_from(answer)
    tokens = await scripted.exchange(
        metadata, code=code, client_id=CIMD_CLIENT_ID, redirect_uri=CIMD_REDIRECT_URI
    )
    return page, tokens


def _scopes(tokens: dict[str, Any]) -> list[str]:
    """The scopes the token endpoint says it signed into the access token."""
    return str(tokens.get("scope", "")).split()


async def _admin_tools(harness: Harness, access_token: str) -> set[str]:
    transport = mcp_client_transport(harness.app, f"{BASE_URL}/mcp/{PROFILE}/", token=access_token)
    async with Client(transport) as client:
        return {t.name for t in await client.list_tools() if t.name.startswith("palaia_")}


async def _status(harness: Harness, access_token: str) -> Any:
    transport = mcp_client_transport(harness.app, f"{BASE_URL}/mcp/{PROFILE}/", token=access_token)
    async with Client(transport) as client:
        return await client.call_tool("palaia_status", {})


async def test_the_consent_page_offers_the_box_unticked_and_never_hidden(
    harness: Harness,
) -> None:
    async with harness.app.router.lifespan_context(harness.app):
        scripted = await _client(harness)
        async with scripted.http:
            await scripted.sign_in()
            page = await _consent_page(scripted)
            german = await scripted.http.get(
                page.request.url, headers={"Accept-Language": "de-DE,de;q=0.9"}
            )
    assert 'type="checkbox" name="manage_palaia" value="yes"' in page.text
    assert "checked" not in page.text.split('name="manage_palaia"', 1)[1].split(">", 1)[0]
    assert 'type="hidden" name="manage_palaia"' not in page.text
    assert "Let this app manage palaia" in page.text
    assert "The app asked for this" not in page.text
    assert "palaia verwalten" in german.text.lower()


async def test_allowing_without_the_tick_grants_no_admin(harness: Harness) -> None:
    async with harness.app.router.lifespan_context(harness.app):
        scripted = await _client(harness)
        async with scripted.http:
            await scripted.sign_in()
            _page, tokens = await _sign_in_app(scripted, tick=False)
            access = str(tokens["access_token"])
            tools = await _admin_tools(harness, access)
            with pytest.raises(ToolError):
                await _status(harness, access)
    assert "hub:admin" not in _scopes(tokens)
    assert tools == set()


async def test_an_app_cannot_ask_its_way_into_admin(harness: Harness) -> None:
    # The app requests the scope and puts the form field into the URL; the
    # owner clicks Allow without ticking anything.
    async with harness.app.router.lifespan_context(harness.app):
        scripted = await _client(harness)
        async with scripted.http:
            await scripted.sign_in()
            page, tokens = await _sign_in_app(
                scripted,
                tick=False,
                scope="vault:work:read hub:admin",
                manage_palaia="yes",
            )
            access = str(tokens["access_token"])
            tools = await _admin_tools(harness, access)
    assert "hub:admin" not in _scopes(tokens)
    assert tools == set()
    # The page says the app asked, and still leaves the box unticked.
    assert "The app asked for this" in page.text
    after_box = page.text.split('name="manage_palaia"', 1)[1].split(">", 1)[0]
    assert "checked" not in after_box


async def test_ticking_the_box_grants_admin_across_a_refresh(harness: Harness) -> None:
    async with harness.app.router.lifespan_context(harness.app):
        scripted = await _client(harness)
        async with scripted.http:
            await scripted.sign_in()
            _page, tokens = await _sign_in_app(scripted, tick=True)
            access = str(tokens["access_token"])
            tools = await _admin_tools(harness, access)
            status = await _status(harness, access)
            refreshed = await scripted.http.post(
                "/oauth/token",
                data={
                    "grant_type": "refresh_token",
                    "refresh_token": str(tokens["refresh_token"]),
                    "client_id": CIMD_CLIENT_ID,
                },
            )
            listed = (await scripted.http.get("/api/auth/sign-ins")).json()
    assert "hub:admin" in _scopes(tokens)
    assert {"palaia_status", "palaia_settings_set"} <= tools
    assert not status.is_error
    assert refreshed.status_code == 200, refreshed.text
    assert "hub:admin" in _scopes(refreshed.json())
    assert [(s["profile"], s["manages_palaia"]) for s in listed] == [(PROFILE, True)]


async def test_taking_it_back_refuses_the_same_access_token_at_once(harness: Harness) -> None:
    async with harness.app.router.lifespan_context(harness.app):
        scripted = await _client(harness)
        async with scripted.http:
            await scripted.sign_in()
            _page, tokens = await _sign_in_app(scripted, tick=True)
            access = str(tokens["access_token"])
            assert await _admin_tools(harness, access)
            taken = await scripted.http.post(
                "/api/auth/sign-ins/admin",
                json={"client_id": CIMD_CLIENT_ID, "profile": PROFILE, "allowed": False},
                headers={CSRF_HEADER: scripted.http.cookies[CSRF_COOKIE]},
            )
            tools_after = await _admin_tools(harness, access)
            with pytest.raises(ToolError):
                await _status(harness, access)
            refreshed = await scripted.http.post(
                "/oauth/token",
                data={
                    "grant_type": "refresh_token",
                    "refresh_token": str(tokens["refresh_token"]),
                    "client_id": CIMD_CLIENT_ID,
                },
            )
            listed = (await scripted.http.get("/api/auth/sign-ins")).json()
    assert taken.status_code == 200, taken.text
    assert taken.json() == {"sign_ins": 1, "allowed": False}
    # The old token still names the scope; the live grant says no.
    assert "hub:admin" in _scopes(tokens)
    assert tools_after == set()
    assert "hub:admin" not in _scopes(refreshed.json())
    assert [s["manages_palaia"] for s in listed] == [False]


async def test_granting_later_reaches_the_app_at_its_next_refresh(harness: Harness) -> None:
    async with harness.app.router.lifespan_context(harness.app):
        scripted = await _client(harness)
        async with scripted.http:
            await scripted.sign_in()
            _page, tokens = await _sign_in_app(scripted, tick=False)
            granted = await scripted.http.post(
                "/api/auth/sign-ins/admin",
                json={"client_id": CIMD_CLIENT_ID, "profile": PROFILE, "allowed": True},
                headers={CSRF_HEADER: scripted.http.cookies[CSRF_COOKIE]},
            )
            # The access token in hand was signed without the scope.
            before = await _admin_tools(harness, str(tokens["access_token"]))
            refreshed = await scripted.http.post(
                "/oauth/token",
                data={
                    "grant_type": "refresh_token",
                    "refresh_token": str(tokens["refresh_token"]),
                    "client_id": CIMD_CLIENT_ID,
                },
            )
            after = await _admin_tools(harness, str(refreshed.json()["access_token"]))
            unknown = await scripted.http.post(
                "/api/auth/sign-ins/admin",
                json={
                    "client_id": "https://other.test/app.json",
                    "profile": PROFILE,
                    "allowed": True,
                },
                headers={CSRF_HEADER: scripted.http.cookies[CSRF_COOKIE]},
            )
    assert granted.json() == {"sign_ins": 1, "allowed": True}
    assert before == set()
    assert "palaia_status" in after
    assert unknown.status_code == 404
