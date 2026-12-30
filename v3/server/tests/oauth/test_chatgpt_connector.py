"""ChatGPT's connector, end to end with its published identity (issue #726).

What ChatGPT does when the owner adds palaia as an app with the default
settings: the hub advertises ``client_id_metadata_document_supported``, so
ChatGPT presents ``https://chatgpt.com/oauth/client.json`` as its
``client_id``. That document lists ``token_endpoint_auth_methods_supported:
["none", "private_key_jwt"]`` with ``private_key_jwt`` as the singular
preference. OpenAI's Apps SDK docs ("Client registration") say ChatGPT picks
a method from the intersection of that list with the server's
``token_endpoint_auth_methods_supported`` and that a server must accept any
method in the intersection; draft-ietf-oauth-client-id-metadata-document-03
§5 says the same. palaia advertises no ``private_key_jwt``, so the
intersection is ``none``: ChatGPT runs the code flow with PKCE and sends no
client authentication. The hub refused the document because its singular
preference was not ``none``.

The document is ChatGPT's own, served from memory (:mod:`.cloud_hub`). Being
registered makes ChatGPT a public client and nothing more: a token request
that authenticates it (a client assertion, a secret, HTTP Basic) is refused,
and a document that offers no method palaia supports is refused at sign-in.
"""

from __future__ import annotations

import base64
import logging
from collections.abc import AsyncIterator
from pathlib import Path
from typing import Any
from urllib.parse import parse_qs, quote_plus, urlsplit

import httpx
import pytest
from fastmcp import Client

from palaia_hub.oauth.login import CSRF_FIELD
from palaia_hub.oauth.pkce import challenge_for

from .cloud_hub import (
    CHATGPT_CLIENT_ID,
    CHATGPT_DOCUMENT,
    CHATGPT_REDIRECT_URI,
    CLOUD_ENTRY_HEADERS,
    ISSUER,
    MCP_ADDRESS,
    CloudHub,
    cloud_hub,
)
from .harness import OWNER_PASSWORD, OWNER_USERNAME, approve_consent, is_consent_page

VERIFIER = "chatgpt-connector-code-verifier-with-plenty-of-entropy-0123"
CLIENT_ASSERTION_TYPE = "urn:ietf:params:oauth:client-assertion-type:jwt-bearer"
#: Shaped like ChatGPT's signed assertion; the hub must refuse it unread.
CLIENT_ASSERTION = "eyJhbGciOiJSUzI1NiIsImtpZCI6ImsxIn0.eyJpc3MiOiJjaGF0Z3B0In0.c2lnbmF0dXJl"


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
    http: httpx.AsyncClient, *, client_id: str = CHATGPT_CLIENT_ID
) -> httpx.Response:
    page = await http.get(
        "/oauth/authorize",
        params={
            "response_type": "code",
            "client_id": client_id,
            "redirect_uri": CHATGPT_REDIRECT_URI,
            "code_challenge": challenge_for(VERIFIER),
            "code_challenge_method": "S256",
            "state": "chatgpt-state",
            "resource": MCP_ADDRESS,
        },
    )
    if not is_consent_page(page):
        return page
    assert "ChatGPT" in page.text
    return await approve_consent(http, page)


async def _code(http: httpx.AsyncClient) -> str:
    answer = await _authorize(http)
    assert answer.status_code == 303, answer.text
    location = answer.headers["location"]
    assert location.startswith(f"{CHATGPT_REDIRECT_URI}?"), location
    query = parse_qs(urlsplit(location).query)
    assert "error" not in query, query
    assert query["state"] == ["chatgpt-state"]
    # RFC 9207: ChatGPT checks `iss` before it exchanges the code.
    assert query["iss"] == [ISSUER]
    return query["code"][0]


def _code_exchange(code: str) -> dict[str, str]:
    """The token request of a public client: no client authentication."""
    return {
        "grant_type": "authorization_code",
        "code": code,
        "client_id": CHATGPT_CLIENT_ID,
        "redirect_uri": CHATGPT_REDIRECT_URI,
        "code_verifier": VERIFIER,
        "resource": MCP_ADDRESS,
    }


def _refresh(refresh_token: str) -> dict[str, str]:
    return {
        "grant_type": "refresh_token",
        "refresh_token": refresh_token,
        "client_id": CHATGPT_CLIENT_ID,
        "resource": MCP_ADDRESS,
    }


async def _list_tools(hub: CloudHub, access_token: str) -> list[Any]:
    transport = hub.mcp_transport(MCP_ADDRESS, token=access_token, headers=CLOUD_ENTRY_HEADERS)
    async with Client(transport) as client:
        tools = await client.list_tools()
        search = await client.call_tool_mcp("work_memory_search", {"query": "anything"})
    assert search.isError is not True
    return list(tools)


@pytest.mark.anyio
async def test_chatgpt_signs_in_with_its_published_identity_as_a_public_client(
    hub: CloudHub, caplog: pytest.LogCaptureFixture
) -> None:
    caplog.set_level(logging.INFO)
    async with hub.http(headers=CLOUD_ENTRY_HEADERS) as http:
        probe = await http.post(MCP_ADDRESS, json={})
        assert probe.status_code == 401
        challenge = probe.headers["www-authenticate"]
        metadata_url = challenge.split('resource_metadata="', 1)[1].split('"', 1)[0]
        resource_metadata = (await http.get(metadata_url)).json()
        assert resource_metadata["authorization_servers"] == [ISSUER]

        as_metadata = (await http.get("/.well-known/oauth-authorization-server")).json()
        assert as_metadata["client_id_metadata_document_supported"] is True
        # What gives ChatGPT the stable client_id and redirect URI above.
        assert as_metadata["authorization_response_iss_parameter_supported"] is True
        assert as_metadata["issuer"] == ISSUER
        # ChatGPT's choice: its list intersected with the hub's.
        offered = CHATGPT_DOCUMENT["token_endpoint_auth_methods_supported"]
        accepted = as_metadata["token_endpoint_auth_methods_supported"]
        assert [method for method in offered if method in accepted] == ["none"]

        await _sign_in(http)
        code = await _code(http)

        exchanged = await http.post("/oauth/token", data=_code_exchange(code))
        assert exchanged.status_code == 200, exchanged.text
        tokens = exchanged.json()
        assert "refresh_token" in tokens
        assert await _list_tools(hub, str(tokens["access_token"]))

        refreshed = await http.post("/oauth/token", data=_refresh(str(tokens["refresh_token"])))
        assert refreshed.status_code == 200, refreshed.text
        renewed = refreshed.json()
        assert renewed["refresh_token"] != tokens["refresh_token"]
        assert await _list_tools(hub, str(renewed["access_token"]))

    stored = hub.server.store.get_client(CHATGPT_CLIENT_ID)
    assert stored is not None
    assert stored.source == "cimd"
    assert stored.client_name == "ChatGPT"
    assert stored.redirect_uris == (CHATGPT_REDIRECT_URI,)
    # #705: the jwt-bearer grant ChatGPT lists is left out.
    assert stored.grant_types == ("authorization_code", "refresh_token")
    assert stored.is_machine is False
    assert stored.client_secret_hash is None
    for secret in (
        code,
        VERIFIER,
        str(tokens["access_token"]),
        str(tokens["refresh_token"]),
        str(renewed["access_token"]),
    ):
        assert secret not in caplog.text


@pytest.mark.anyio
async def test_codex_desktop_signs_in_and_reopens_a_saved_note(hub: CloudHub) -> None:
    """Codex uses a separate native identity and an ephemeral loopback port."""
    client_id = "https://chatgpt.com/oauth/codex/client.json"
    redirect = "http://127.0.0.1:49173/callback"
    # Registration fields as OpenAI publishes them (checked 2026-12-21).
    hub.cimd.documents[client_id] = {
        "client_id": client_id,
        "client_name": "Codex",
        "application_type": "native",
        "redirect_uris": ["http://127.0.0.1/callback", "http://localhost/callback"],
        "token_endpoint_auth_method": "none",
        "token_endpoint_auth_methods_supported": ["none"],
        "grant_types": ["authorization_code", "refresh_token"],
        "response_types": ["code"],
    }
    async with hub.http(headers=CLOUD_ENTRY_HEADERS) as http:
        metadata = (await http.get("/.well-known/oauth-authorization-server")).json()
        probe = await http.post(MCP_ADDRESS, json={})
        assert probe.status_code == 401
        resource_url = (
            probe.headers["www-authenticate"].split('resource_metadata="')[1].split('"')[0]
        )
        address = (await http.get(resource_url)).json()["resource"]
        assert address == MCP_ADDRESS
        assert metadata["authorization_response_iss_parameter_supported"]
        assert metadata["client_id_metadata_document_supported"]
        assert "none" in metadata["token_endpoint_auth_methods_supported"]
        await _sign_in(http)
        page = await http.get(
            metadata["authorization_endpoint"],
            params={
                "response_type": "code",
                "client_id": client_id,
                "redirect_uri": redirect,
                "code_challenge": challenge_for(VERIFIER),
                "code_challenge_method": "S256",
                "state": "desktop",
                "resource": address,
            },
        )
        assert is_consent_page(page) and "Codex" in page.text
        answer = await approve_consent(http, page)
        location = answer.headers["location"]
        assert location.startswith(f"{redirect}?")
        query = parse_qs(urlsplit(location).query)
        assert query["iss"] == [ISSUER] and query["state"] == ["desktop"]
        exchange = _code_exchange(query["code"][0])
        exchange.update(client_id=client_id, redirect_uri=redirect, resource=address)
        tokens = (await http.post(metadata["token_endpoint"], data=exchange)).json()
        [app] = hub.server.sign_ins()
        assert app.client_id == client_id and app.profile == "default"
        assert app.last_used_at is None
        transport = hub.mcp_transport(address, token=tokens["access_token"])
        async with Client(transport) as client:
            await client.call_tool(
                "work_memory_write", {"title": "Codex check", "body": "violet sailboat"}
            )
        assert hub.server.sign_ins()[0].last_used_at is not None
        engine = await hub.production.registry.get("work")
        assert "violet sailboat" in (await engine.read_note("codex-check")).body

        refresh = _refresh(tokens["refresh_token"])
        refresh.update(client_id=client_id, resource=address)
        renewed = (await http.post(metadata["token_endpoint"], data=refresh)).json()
        async with Client(hub.mcp_transport(address, token=renewed["access_token"])) as client:
            note = await client.call_tool("work_memory_read", {"permalink": "codex-check"})
            assert "violet sailboat" in str(note.content)
        assert hub.server.revoke_app_sign_ins(client_id, "default") == 1
        refresh.update(refresh_token=renewed["refresh_token"])
        refused = await http.post(metadata["token_endpoint"], data=refresh)
        assert refused.json()["error"] == "invalid_grant"


#: Ways a token request can authenticate the client: a client assertion
#: (``private_key_jwt``, ChatGPT's singular preference), a secret in the
#: body, HTTP Basic credentials.
CLIENT_AUTHENTICATION: dict[str, tuple[dict[str, str], tuple[str, str] | None]] = {
    "client-assertion": (
        {"client_assertion_type": CLIENT_ASSERTION_TYPE, "client_assertion": CLIENT_ASSERTION},
        None,
    ),
    "client-secret-post": ({"client_secret": "a-secret-palaia-never-issued"}, None),
    "client-secret-basic": ({}, (CHATGPT_CLIENT_ID, "a-secret-palaia-never-issued")),
}


@pytest.mark.anyio
@pytest.mark.parametrize("method", sorted(CLIENT_AUTHENTICATION))
async def test_chatgpt_cannot_authenticate_at_the_token_endpoint(
    hub: CloudHub, method: str
) -> None:
    """A public client sends no client authentication; a request that does is
    refused with ``invalid_client`` on both grants (draft-03 §5), and the
    refusal spends neither the code nor the refresh token."""
    extra, basic = CLIENT_AUTHENTICATION[method]
    async with hub.http(headers=CLOUD_ENTRY_HEADERS) as http:
        await _sign_in(http)
        code = await _code(http)

        refused = await http.post(
            "/oauth/token", data={**_code_exchange(code), **extra}, auth=basic
        )
        _assert_invalid_client(refused, via_header=basic is not None)

        exchanged = await http.post("/oauth/token", data=_code_exchange(code))
        assert exchanged.status_code == 200, exchanged.text
        refresh_token = str(exchanged.json()["refresh_token"])

        refused = await http.post(
            "/oauth/token", data={**_refresh(refresh_token), **extra}, auth=basic
        )
        _assert_invalid_client(refused, via_header=basic is not None)

        refreshed = await http.post("/oauth/token", data=_refresh(refresh_token))
        assert refreshed.status_code == 200, refreshed.text


def _basic(user: str, password: str) -> dict[str, str]:
    """An ``Authorization: Basic`` header with ``user`` and ``password`` as given."""
    return {"Authorization": "Basic " + base64.b64encode(f"{user}:{password}".encode()).decode()}


#: A client id without a secret: what an OAuth library sends for a public
#: client when it puts the client id in a Basic header, RFC 6749 §2.3.1
#: style (form-encoded) or not (many libraries send it as it is). Neither
#: carries a credential, so neither is client authentication.
NO_CLIENT_AUTHENTICATION: dict[str, tuple[dict[str, str], dict[str, str]]] = {
    "basic-encoded-id-empty-secret": ({}, _basic(quote_plus(CHATGPT_CLIENT_ID), "")),
    "basic-unencoded-id-empty-secret": ({}, _basic(CHATGPT_CLIENT_ID, "")),
    "empty-client-secret-field": ({"client_secret": ""}, {}),
}


@pytest.mark.anyio
@pytest.mark.parametrize("shape", sorted(NO_CLIENT_AUTHENTICATION))
async def test_an_empty_secret_is_no_client_authentication(hub: CloudHub, shape: str) -> None:
    """An empty value carries no credential: the code exchange and the
    refresh succeed as for any public client."""
    extra, headers = NO_CLIENT_AUTHENTICATION[shape]
    async with hub.http(headers=CLOUD_ENTRY_HEADERS) as http:
        await _sign_in(http)
        code = await _code(http)

        exchanged = await http.post(
            "/oauth/token", data={**_code_exchange(code), **extra}, headers=headers
        )
        assert exchanged.status_code == 200, exchanged.text
        refresh_token = str(exchanged.json()["refresh_token"])

        refreshed = await http.post(
            "/oauth/token", data={**_refresh(refresh_token), **extra}, headers=headers
        )
        assert refreshed.status_code == 200, refreshed.text


def _assert_invalid_client(response: httpx.Response, *, via_header: bool) -> None:
    body = response.json()
    assert body["error"] == "invalid_client", body
    assert "access_token" not in body
    if via_header:
        # RFC 6749 §5.2: a client that tried HTTP Basic gets 401 and the challenge.
        assert response.status_code == 401
        assert response.headers["www-authenticate"].startswith("Basic ")
    else:
        assert response.status_code == 400


@pytest.mark.anyio
@pytest.mark.parametrize(
    "auth_fields",
    [
        {"token_endpoint_auth_methods_supported": ["private_key_jwt"]},
        {
            "token_endpoint_auth_methods_supported": ["private_key_jwt"],
            "token_endpoint_auth_method": "none",
        },
        {"token_endpoint_auth_method": "private_key_jwt"},
        {"token_endpoint_auth_methods_supported": []},
    ],
    ids=["only-private-key-jwt", "list-wins-over-singular", "singular-only", "empty-list"],
)
async def test_a_document_offering_no_method_palaia_supports_is_refused(
    hub: CloudHub, auth_fields: dict[str, Any]
) -> None:
    """A client that can only authenticate with a key cannot sign in here:
    the sign-in ends on ``invalid_client`` (draft-03 §5) and nothing is stored."""
    client_id = "https://client.test/key-only.json"
    document = {
        key: value
        for key, value in CHATGPT_DOCUMENT.items()
        if key not in ("token_endpoint_auth_method", "token_endpoint_auth_methods_supported")
    }
    hub.cimd.documents[client_id] = {**document, "client_id": client_id, **auth_fields}
    async with hub.http(headers=CLOUD_ENTRY_HEADERS) as http:
        await _sign_in(http)
        answer = await _authorize(http, client_id=client_id)

    assert answer.status_code == 401, answer.text
    assert "invalid_client" in answer.text
    assert "location" not in answer.headers
    assert hub.server.store.get_client(client_id) is None
