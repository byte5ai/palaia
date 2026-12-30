"""Claude's connector, end to end against the hub it failed on (issue #705).

What claude.ai and the Claude apps do when the owner adds a custom connector
with the address palaia hands out, ``<hub>/mcp/<profile>``, and keeps the
default OAuth client ("Claude's published identity", CIMD): call the address,
follow the 401's RFC 9728 pointer, present
``https://claude.ai/oauth/mcp-oauth-client-metadata`` as ``client_id``, run
the code flow with PKCE, call MCP, refresh. Every request goes through the
cloud entry and no redirect is followed — the two things that broke:

1. the address answered 307 instead of 401;
2. registration refused Claude's document, because it lists
   ``urn:ietf:params:oauth:grant-type:jwt-bearer`` besides the two grants
   palaia gives a self-registering client.

The document is Claude's own, served from memory (:mod:`.cloud_hub`). Being
registered must not give Claude anything more than the two grants: the token
endpoint refuses it the jwt-bearer and client-credentials grants.
"""

from __future__ import annotations

import logging
from collections.abc import AsyncIterator
from pathlib import Path
from typing import Any
from urllib.parse import parse_qs, urlsplit

import httpx
import pytest
from fastmcp import Client

from palaia_hub.oauth import ClientRow
from palaia_hub.oauth.login import CSRF_FIELD
from palaia_hub.oauth.pkce import challenge_for

from .cloud_hub import (
    CLAUDE_CLIENT_ID,
    CLAUDE_REDIRECT_URI,
    CLOUD_ENTRY_HEADERS,
    ISSUER,
    MCP_ADDRESS,
    CloudHub,
    cloud_hub,
)
from .harness import OWNER_PASSWORD, OWNER_USERNAME, approve_consent, is_consent_page

VERIFIER = "claude-connector-code-verifier-with-plenty-of-entropy-0123"
JWT_BEARER = "urn:ietf:params:oauth:grant-type:jwt-bearer"


@pytest.fixture
async def hub(tmp_path: Path) -> AsyncIterator[CloudHub]:
    async with cloud_hub(tmp_path) as running:
        yield running


async def _sign_in(http: httpx.AsyncClient) -> None:
    form = await http.get("/oauth/login")
    assert form.status_code == 200, form.text
    response = await http.post(
        "/oauth/login",
        data={
            "username": OWNER_USERNAME,
            "password": OWNER_PASSWORD,
            CSRF_FIELD: http.cookies["palaia_oauth_login_csrf"],
            "next": "",
        },
    )
    assert response.status_code == 303, response.text


async def _authorize(
    http: httpx.AsyncClient, *, client_id: str, redirect_uri: str, resource: str
) -> httpx.Response:
    page = await http.get(
        "/oauth/authorize",
        params={
            "response_type": "code",
            "client_id": client_id,
            "redirect_uri": redirect_uri,
            "code_challenge": challenge_for(VERIFIER),
            "code_challenge_method": "S256",
            "state": "claude-state",
            "resource": resource,
        },
    )
    if not is_consent_page(page):
        return page
    assert "Claude" in page.text
    return await approve_consent(http, page)


async def _list_tools(hub: CloudHub, access_token: str) -> list[Any]:
    seen: list[httpx.Response] = []
    transport = hub.mcp_transport(
        MCP_ADDRESS, token=access_token, headers=CLOUD_ENTRY_HEADERS, seen=seen
    )
    async with Client(transport) as client:
        tools = await client.list_tools()
        search = await client.call_tool_mcp("work_memory_search", {"query": "anything"})
    assert search.isError is not True
    assert [r.status_code for r in seen if r.is_redirect] == []
    return list(tools)


@pytest.mark.anyio
async def test_claude_connects_with_its_published_identity_through_the_cloud_entry(
    hub: CloudHub, caplog: pytest.LogCaptureFixture
) -> None:
    caplog.set_level(logging.INFO)
    async with hub.http(headers=CLOUD_ENTRY_HEADERS) as http:
        # Claude's connection check: the address itself, no token.
        probe = await http.post(MCP_ADDRESS, json={})
        assert probe.status_code == 401, (probe.status_code, probe.headers.get("location"))
        challenge = probe.headers["www-authenticate"]
        metadata_url = challenge.split('resource_metadata="', 1)[1].split('"', 1)[0]

        resource_metadata = (await http.get(metadata_url)).json()
        # RFC 9728 §3.3: identical to the URL the client called.
        assert resource_metadata["resource"] == MCP_ADDRESS
        assert resource_metadata["authorization_servers"] == [ISSUER]
        as_metadata = (await http.get("/.well-known/oauth-authorization-server")).json()
        assert as_metadata["client_id_metadata_document_supported"] is True

        await _sign_in(http)
        answer = await _authorize(
            http,
            client_id=CLAUDE_CLIENT_ID,
            redirect_uri=CLAUDE_REDIRECT_URI,
            resource=str(resource_metadata["resource"]),
        )
        assert answer.status_code == 303, answer.text
        location = answer.headers["location"]
        assert location.startswith(f"{CLAUDE_REDIRECT_URI}?"), location
        query = parse_qs(urlsplit(location).query)
        assert "error" not in query, query
        assert query["state"] == ["claude-state"]
        code = query["code"][0]

        exchanged = await http.post(
            "/oauth/token",
            data={
                "grant_type": "authorization_code",
                "code": code,
                "client_id": CLAUDE_CLIENT_ID,
                "redirect_uri": CLAUDE_REDIRECT_URI,
                "code_verifier": VERIFIER,
            },
        )
        assert exchanged.status_code == 200, exchanged.text
        tokens = exchanged.json()
        assert await _list_tools(hub, str(tokens["access_token"]))

        refreshed = await http.post(
            "/oauth/token",
            data={
                "grant_type": "refresh_token",
                "refresh_token": tokens["refresh_token"],
                "client_id": CLAUDE_CLIENT_ID,
            },
        )
        assert refreshed.status_code == 200, refreshed.text
        renewed = refreshed.json()
        assert renewed["refresh_token"] != tokens["refresh_token"]
        assert await _list_tools(hub, str(renewed["access_token"]))

    stored = hub.server.store.get_client(CLAUDE_CLIENT_ID)
    assert stored is not None
    assert stored.source == "cimd"
    assert stored.grant_types == ("authorization_code", "refresh_token")
    assert stored.is_machine is False
    assert stored.client_secret_hash is None

    narrowing = [
        r.getMessage()
        for r in caplog.records
        if r.name == "palaia_hub.oauth.cimd" and r.levelno == logging.INFO
    ]
    assert narrowing, "the hub did not say which grant it left out"
    assert all(CLAUDE_CLIENT_ID in line and repr(JWT_BEARER) in line for line in narrowing)
    for secret in (
        code,
        VERIFIER,
        str(tokens["access_token"]),
        str(tokens["refresh_token"]),
        str(renewed["access_token"]),
    ):
        assert secret not in caplog.text


@pytest.mark.anyio
@pytest.mark.parametrize(
    "form",
    [
        {
            "grant_type": JWT_BEARER,
            "assertion": "eyJhbGciOiJub25lIn0.eyJzdWIiOiJjbGF1ZGUifQ.",
            "client_id": CLAUDE_CLIENT_ID,
        },
        {"grant_type": "client_credentials", "client_id": CLAUDE_CLIENT_ID},
        {
            "grant_type": "client_credentials",
            "client_id": CLAUDE_CLIENT_ID,
            "client_secret": "anything",
        },
    ],
    ids=["jwt-bearer", "client-credentials", "client-credentials-with-a-secret"],
)
async def test_the_token_endpoint_gives_claude_no_grant_it_was_not_registered_for(
    hub: CloudHub, form: dict[str, str]
) -> None:
    """Claude's document lists jwt-bearer; registering it must not let it
    use that grant — or the machine grant — at the token endpoint."""
    async with hub.http(headers=CLOUD_ENTRY_HEADERS) as http:
        await _sign_in(http)
        # Registered first, the way the connector does it: by authorizing.
        answer = await _authorize(
            http, client_id=CLAUDE_CLIENT_ID, redirect_uri=CLAUDE_REDIRECT_URI, resource=MCP_ADDRESS
        )
        assert answer.status_code == 303, answer.text
        assert hub.server.store.get_client(CLAUDE_CLIENT_ID) is not None

        refused = await http.post("/oauth/token", data=form)

    body = refused.json()
    assert "access_token" not in body
    if form["grant_type"] == JWT_BEARER:
        assert (refused.status_code, body["error"]) == (400, "unsupported_grant_type")
    else:
        assert (refused.status_code, body["error"]) == (401, "invalid_client")


@pytest.mark.anyio
async def test_a_stored_client_without_the_code_grant_cannot_start_a_code_flow(
    hub: CloudHub,
) -> None:
    """A row stored before registration required ``authorization_code``.
    Its document no longer validates, so ``resolve_client`` falls back to the
    stored row — and the stored grant types decide."""
    client_id = "https://client.test/old-connector.json"
    redirect_uri = "https://client.test/callback"
    now = hub.server.now()
    hub.server.store.put_client(
        ClientRow(
            client_id=client_id,
            source="cimd",
            client_name="old connector",
            redirect_uris=(redirect_uri,),
            grant_types=("refresh_token",),
            scopes=("vault:work:read",),
            created_at=now,
            last_seen_at=now,
        )
    )
    async with hub.http() as http:
        await _sign_in(http)
        answer = await _authorize(
            http, client_id=client_id, redirect_uri=redirect_uri, resource=MCP_ADDRESS
        )

    assert answer.status_code == 303, answer.text
    location = answer.headers["location"]
    assert location.startswith(f"{redirect_uri}?"), location
    query = parse_qs(urlsplit(location).query)
    assert query["error"] == ["unauthorized_client"]
    assert "code" not in query
