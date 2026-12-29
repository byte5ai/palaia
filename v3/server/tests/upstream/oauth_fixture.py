"""A fixture authorization server and the MCP server it protects (SPEC-706).

One ASGI app, served by a real uvicorn on a loopback port in the test's own
event loop:

- ``/mcp`` — a FastMCP server behind a bearer-token check. Without a valid
  access token it answers ``401`` with a ``WWW-Authenticate`` challenge
  naming its resource metadata and scope; the tool ``write_note`` needs the
  scope ``notes:write`` and answers ``403 insufficient_scope`` without it.
- ``/.well-known/oauth-protected-resource/mcp`` — RFC 9728 metadata.
- ``/.well-known/oauth-authorization-server`` — RFC 8414 metadata, whose
  checks a test can break on purpose (:attr:`OAuthFixture.metadata_overrides`).
- ``/register``, ``/authorize``, ``/token`` — a strict authorization server:
  it refuses an authorization request without ``S256`` PKCE or without the
  expected ``resource``, a token request whose verifier, redirect address or
  ``resource`` does not match, and a revoked refresh token. It records every
  request it saw, so a test can check what palaia sent.

The browser step is a plain ``GET /authorize`` without following the
redirect: the ``Location`` it answers with is the address the owner's
browser would land on.
"""

from __future__ import annotations

import asyncio
import base64
import hashlib
import json
import secrets
import socket
from collections.abc import AsyncIterator, Awaitable, Callable
from contextlib import asynccontextmanager
from dataclasses import dataclass, field
from typing import Any
from urllib.parse import parse_qs, unquote_plus, urlencode, urlsplit

import httpx
import uvicorn
from fastmcp import FastMCP
from starlette.applications import Starlette
from starlette.requests import Request
from starlette.responses import JSONResponse, RedirectResponse, Response
from starlette.routing import Route

Scope = dict[str, Any]
Receive = Callable[[], Awaitable[dict[str, Any]]]
Send = Callable[[dict[str, Any]], Awaitable[None]]

READ_SCOPE = "notes:read"
WRITE_SCOPE = "notes:write"


@dataclass
class _Code:
    client_id: str
    redirect_uri: str
    challenge: str
    resource: str
    scopes: list[str]


@dataclass
class OAuthFixture:
    """The running fixture: its address and what it saw."""

    base: str = ""
    #: Keys of the AS metadata to replace (``None`` removes the key).
    metadata_overrides: dict[str, Any] = field(default_factory=dict)
    #: Whether ``/register`` exists (and is named in the metadata).
    dcr: bool = True
    #: Whether ``/register`` takes only loopback redirect addresses.
    loopback_only: bool = False
    #: The status it refuses another one with.
    refuses_with: int = 400
    #: Whether authorization responses carry ``iss``.
    send_iss: bool = True
    #: ``expires_in`` of every access token issued.
    expires_in: int = 3600
    #: Pre-registered confidential clients: ``{client_id: secret}``.
    confidential: dict[str, str] = field(default_factory=dict)
    #: Whether token answers carry a refresh token.
    issue_refresh: bool = True
    #: When set, every refresh is answered with this ``(status, JSON)``.
    refresh_answer: tuple[int, dict[str, Any]] | None = None
    #: Seconds the token endpoint waits before it answers.
    token_delay: float = 0.0

    registrations: list[dict[str, Any]] = field(default_factory=list)
    authorize_requests: list[dict[str, str]] = field(default_factory=list)
    token_requests: list[dict[str, str]] = field(default_factory=list)
    token_auth_headers: list[str | None] = field(default_factory=list)
    mcp_authorizations: list[str | None] = field(default_factory=list)

    clients: dict[str, list[str]] = field(default_factory=dict)
    codes: dict[str, _Code] = field(default_factory=dict)
    access: dict[str, list[str]] = field(default_factory=dict)
    refresh_tokens: dict[str, tuple[str, list[str]]] = field(default_factory=dict)
    #: Every access and refresh token handed out, past and present.
    issued: set[str] = field(default_factory=set)

    @property
    def issuer(self) -> str:
        return self.base

    @property
    def mcp_url(self) -> str:
        return f"{self.base}/mcp"

    # ------------------------------------------------------- test controls

    def expire_access_tokens(self) -> None:
        """Every access token issued so far stops working."""
        self.access.clear()

    def revoke_refresh_tokens(self) -> None:
        self.refresh_tokens.clear()

    async def browser(self, authorization_url: str) -> str:
        """What the owner's browser does: open the address and return where
        the authorization server sends it (the ``Location``)."""
        async with httpx.AsyncClient() as client:
            response = await client.get(authorization_url, follow_redirects=False)
        assert response.status_code == 302, response.text
        return response.headers["location"]

    # ------------------------------------------------------- AS endpoints

    def _metadata(self) -> dict[str, Any]:
        document: dict[str, Any] = {
            "issuer": self.issuer,
            "authorization_endpoint": f"{self.base}/authorize",
            "token_endpoint": f"{self.base}/token",
            "response_types_supported": ["code"],
            "grant_types_supported": ["authorization_code", "refresh_token"],
            "code_challenge_methods_supported": ["S256"],
            "token_endpoint_auth_methods_supported": ["none", "client_secret_basic"],
            "scopes_supported": [READ_SCOPE, WRITE_SCOPE],
            "authorization_response_iss_parameter_supported": self.send_iss,
        }
        if self.dcr:
            document["registration_endpoint"] = f"{self.base}/register"
        for key, value in self.metadata_overrides.items():
            if value is None:
                document.pop(key, None)
            else:
                document[key] = value
        return document

    async def _as_metadata(self, request: Request) -> Response:
        return JSONResponse(self._metadata())

    async def _resource_metadata(self, request: Request) -> Response:
        return JSONResponse(
            {
                "resource": self.mcp_url,
                "authorization_servers": [self.issuer],
                "scopes_supported": [READ_SCOPE, WRITE_SCOPE],
            }
        )

    async def _register(self, request: Request) -> Response:
        if not self.dcr:
            return JSONResponse({"error": "not_found"}, status_code=404)
        body = await request.json()
        self.registrations.append(body)
        if self.loopback_only and not body["redirect_uris"][0].startswith("http://127.0.0.1"):
            return JSONResponse({"error": "invalid_redirect_uri"}, status_code=self.refuses_with)
        client_id = f"client-{secrets.token_hex(4)}"
        self.clients[client_id] = list(body["redirect_uris"])
        return JSONResponse(
            {"client_id": client_id, "token_endpoint_auth_method": "none", **body},
            status_code=201,
        )

    def _redirect_error(self, redirect: str, state: str, error: str) -> Response:
        params = {"error": error, "state": state}
        if self.send_iss:
            params["iss"] = self.issuer
        return RedirectResponse(f"{redirect}?{urlencode(params)}", status_code=302)

    async def _authorize(self, request: Request) -> Response:
        params = dict(request.query_params)
        self.authorize_requests.append(params)
        client_id = params.get("client_id", "")
        redirect = params.get("redirect_uri", "")
        registered = self.clients.get(client_id)
        if registered is None or redirect not in registered:
            return JSONResponse({"error": "invalid_client"}, status_code=400)
        state = params.get("state", "")
        if params.get("code_challenge_method") != "S256" or not params.get("code_challenge"):
            return self._redirect_error(redirect, state, "invalid_request")
        if params.get("resource") != self.mcp_url:
            return self._redirect_error(redirect, state, "invalid_target")
        code = secrets.token_urlsafe(16)
        self.codes[code] = _Code(
            client_id=client_id,
            redirect_uri=redirect,
            challenge=params["code_challenge"],
            resource=params["resource"],
            scopes=params.get("scope", "").split(),
        )
        answer = {"code": code, "state": state}
        if self.send_iss:
            answer["iss"] = self.issuer
        return RedirectResponse(f"{redirect}?{urlencode(answer)}", status_code=302)

    def _client_of(self, request: Request, form: dict[str, str]) -> str | None:
        header = request.headers.get("authorization")
        self.token_auth_headers.append(header)
        if header and header.lower().startswith("basic "):
            raw = base64.b64decode(header[6:]).decode()
            # RFC 6749 section 2.3.1: both parts are form-encoded.
            encoded_id, _, encoded_secret = raw.partition(":")
            client_id, secret = unquote_plus(encoded_id), unquote_plus(encoded_secret)
            if self.confidential.get(client_id) != secret:
                return None
            return client_id
        client_id = form.get("client_id", "")
        if client_id in self.confidential:
            return None  # a confidential client must authenticate
        return client_id if client_id in self.clients else None

    def _issue(self, client_id: str, scopes: list[str], resource: str) -> dict[str, Any]:
        access = secrets.token_urlsafe(24)
        refresh = secrets.token_urlsafe(24)
        self.access[access] = scopes
        self.refresh_tokens[refresh] = (client_id, scopes)
        self.issued.update({access, refresh})
        answer: dict[str, Any] = {
            "access_token": access,
            "token_type": "Bearer",
            "expires_in": self.expires_in,
            "refresh_token": refresh,
            "scope": " ".join(scopes),
        }
        if not self.issue_refresh:
            del answer["refresh_token"]
            self.refresh_tokens.pop(refresh, None)
        return answer

    async def _token(self, request: Request) -> Response:
        form = {k: v for k, v in (await request.form()).items() if isinstance(v, str)}
        self.token_requests.append(form)
        if self.token_delay:
            await asyncio.sleep(self.token_delay)
        if self.refresh_answer is not None and form.get("grant_type") == "refresh_token":
            status, document = self.refresh_answer
            return JSONResponse(document, status_code=status)
        client_id = self._client_of(request, form)
        if client_id is None:
            return JSONResponse({"error": "invalid_client"}, status_code=401)
        if form.get("resource") != self.mcp_url:
            return JSONResponse({"error": "invalid_target"}, status_code=400)
        if form.get("grant_type") == "authorization_code":
            code = self.codes.pop(form.get("code", ""), None)
            if code is None or code.client_id != client_id:
                return JSONResponse({"error": "invalid_grant"}, status_code=400)
            verifier = form.get("code_verifier", "")
            digest = hashlib.sha256(verifier.encode()).digest()
            expected = base64.urlsafe_b64encode(digest).rstrip(b"=").decode()
            if expected != code.challenge or form.get("redirect_uri") != code.redirect_uri:
                return JSONResponse({"error": "invalid_grant"}, status_code=400)
            return JSONResponse(self._issue(client_id, code.scopes, code.resource))
        if form.get("grant_type") == "refresh_token":
            held = self.refresh_tokens.pop(form.get("refresh_token", ""), None)
            if held is None or held[0] != client_id:
                return JSONResponse({"error": "invalid_grant"}, status_code=400)
            return JSONResponse(self._issue(client_id, held[1], self.mcp_url))
        return JSONResponse({"error": "unsupported_grant_type"}, status_code=400)

    # ------------------------------------------------------- the resource

    def _challenge(self, status: int, error: str | None, scope: str) -> Response:
        params = [f'resource_metadata="{self.base}/.well-known/oauth-protected-resource/mcp"']
        if error:
            params.insert(0, f'error="{error}"')
        params.append(f'scope="{scope}"')
        return Response(
            status_code=status,
            headers={"WWW-Authenticate": "Bearer " + ", ".join(params)},
        )

    def build(self) -> Callable[[Scope, Receive, Send], Awaitable[None]]:
        server: FastMCP = FastMCP(name="fixture-oauth-upstream")

        @server.tool
        def read_note() -> str:
            """Read the note."""
            return "fixture note"

        @server.tool
        def write_note(text: str) -> str:
            """Write the note (needs notes:write)."""
            return f"written: {text}"

        mcp_app = server.http_app(path="/mcp")
        routes = Starlette(
            routes=[
                Route(
                    "/.well-known/oauth-protected-resource/mcp",
                    self._resource_metadata,
                    methods=["GET"],
                ),
                Route(
                    "/.well-known/oauth-authorization-server",
                    self._as_metadata,
                    methods=["GET"],
                ),
                Route("/register", self._register, methods=["POST"]),
                Route("/authorize", self._authorize, methods=["GET"]),
                Route("/token", self._token, methods=["POST"]),
            ]
        )
        fixture = self

        async def app(scope: Scope, receive: Receive, send: Send) -> None:
            if scope["type"] == "lifespan":
                await mcp_app(scope, receive, send)
                return
            if scope["type"] != "http" or scope["path"] != "/mcp":
                await routes(scope, receive, send)
                return
            headers = {k.decode().lower(): v.decode() for k, v in scope["headers"]}
            authorization = headers.get("authorization")
            fixture.mcp_authorizations.append(authorization)
            token = (
                authorization[7:]
                if authorization and authorization.lower().startswith("bearer ")
                else None
            )
            if token is None or token not in fixture.access:
                await fixture._challenge(401, None, READ_SCOPE)(scope, receive, send)
                return
            body = b""
            more = True
            while more:
                message = await receive()
                body += message.get("body", b"")
                more = message.get("more_body", False)
            try:
                payload = json.loads(body) if body else {}
            except ValueError:
                payload = {}
            if (
                isinstance(payload, dict)
                and payload.get("method") == "tools/call"
                and payload.get("params", {}).get("name") == "write_note"
                and WRITE_SCOPE not in fixture.access[token]
            ):
                await fixture._challenge(403, "insufficient_scope", WRITE_SCOPE)(
                    scope, receive, send
                )
                return
            replayed = False

            async def replay() -> dict[str, Any]:
                nonlocal replayed
                if not replayed:
                    replayed = True
                    return {"type": "http.request", "body": body, "more_body": False}
                return await receive()

            await mcp_app(scope, replay, send)

        return app


@asynccontextmanager
async def serve_oauth_fixture(fixture: OAuthFixture | None = None) -> AsyncIterator[OAuthFixture]:
    """Run ``fixture`` on a loopback port for the duration of the block."""
    fixture = fixture or OAuthFixture()
    sock = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
    sock.bind(("127.0.0.1", 0))
    port = sock.getsockname()[1]
    fixture.base = f"http://127.0.0.1:{port}"
    server = uvicorn.Server(
        uvicorn.Config(fixture.build(), lifespan="on", log_config=None, log_level="warning")
    )
    task = asyncio.create_task(server.serve(sockets=[sock]))
    try:
        for _ in range(500):
            if server.started:
                break
            await asyncio.sleep(0.01)
        assert server.started, "the OAuth fixture did not start"
        yield fixture
    finally:
        server.should_exit = True
        await task
        sock.close()


def query_of(address: str) -> dict[str, str]:
    """The query parameters of ``address``, one value each."""
    return {k: v[0] for k, v in parse_qs(urlsplit(address).query).items()}
