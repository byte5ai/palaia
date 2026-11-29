"""The production hub in Cloud mode, the way claude.ai reaches it (issue #705).

:func:`cloud_hub` assembles what ``palaia serve`` runs —
:func:`palaia_hub.serve.build_production_app`, so the real
:class:`~palaia_hub.gateway.dynamic.DynamicGateway` and every hub-wide MCP
mount — in Cloud mode with the authorization server on, one memory, the owner
account, and a dashboard build present (so the SPA catch-all mount sits at the
end of the route table, as in the image). The ``oauth/harness.py`` hub uses
the static gateway instead, which is not what production serves.

The client-id metadata documents below are Claude's own, exactly as
``https://claude.ai/oauth/mcp-oauth-client-metadata`` and
``https://claude.ai/oauth/claude-code-client-metadata`` served them on
2026-11-29, and ChatGPT's, exactly as ``https://chatgpt.com/oauth/client.json``
served it the same day (issue #726). The CIMD fetcher hands them out from
memory — no test reaches the network — and validates them exactly like the
real fetcher does.

:data:`CLOUD_ENTRY_HEADERS` is what nginx's cloud entry adds to every request
it forwards (``deploy/nginx.conf.template``); sending it makes a request look,
to the hub, like one that came through the tunnel.
"""

from __future__ import annotations

from collections.abc import AsyncIterator
from contextlib import asynccontextmanager
from dataclasses import dataclass
from pathlib import Path
from typing import Any

import httpx
import pytest
from fastmcp.client.transports import StreamableHttpTransport

from palaia_hub.cli import _gateway_profiles_for_oauth, _profile_scopes
from palaia_hub.config import load_config
from palaia_hub.oauth import AuthorizationServer, StaticCimdFetcher, set_owner_password
from palaia_hub.serve import ProductionApp, build_production_app
from palaia_hub.static import WEB_DIST_ENV
from palaia_hub.vault import VaultRegistry

from .harness import OWNER_PASSWORD, OWNER_USERNAME

ISSUER = "https://hub.example.test"
PROFILE = "default"
VAULT_KEY = "work"
#: The address the dashboard and the "Add to Claude" button hand out.
MCP_ADDRESS = f"{ISSUER}/mcp/{PROFILE}"

CLAUDE_CLIENT_ID = "https://claude.ai/oauth/mcp-oauth-client-metadata"
CLAUDE_REDIRECT_URI = "https://claude.ai/api/mcp/auth_callback"
#: claude.ai, the Claude desktop and mobile apps ("custom connector").
CLAUDE_DOCUMENT: dict[str, Any] = {
    "client_id": CLAUDE_CLIENT_ID,
    "client_name": "Claude",
    "client_uri": "https://claude.ai",
    "redirect_uris": [CLAUDE_REDIRECT_URI],
    "grant_types": [
        "authorization_code",
        "refresh_token",
        "urn:ietf:params:oauth:grant-type:jwt-bearer",
    ],
    "response_types": ["code"],
    "token_endpoint_auth_method": "none",
}

CLAUDE_CODE_CLIENT_ID = "https://claude.ai/oauth/claude-code-client-metadata"
#: Claude Code's document: only the two grants palaia gives, loopback redirects.
CLAUDE_CODE_DOCUMENT: dict[str, Any] = {
    "client_id": CLAUDE_CODE_CLIENT_ID,
    "client_name": "Claude Code",
    "client_uri": "https://claude.ai",
    "redirect_uris": ["http://localhost/callback", "http://127.0.0.1/callback"],
    "grant_types": ["authorization_code", "refresh_token"],
    "response_types": ["code"],
    "token_endpoint_auth_method": "none",
}

CHATGPT_CLIENT_ID = "https://chatgpt.com/oauth/client.json"
#: The stable redirect URI ChatGPT uses with an authorization server that
#: returns ``iss`` in every authorization response, as this hub does.
CHATGPT_REDIRECT_URI = "https://chatgpt.com/connector_platform_oauth_redirect"
#: ChatGPT's custom connector ("app"): it can use ``none`` or
#: ``private_key_jwt`` and prefers the second (issue #726).
CHATGPT_DOCUMENT: dict[str, Any] = {
    "client_id": CHATGPT_CLIENT_ID,
    "client_uri": "https://chatgpt.com/",
    "redirect_uris": [CHATGPT_REDIRECT_URI],
    "token_endpoint_auth_method": "private_key_jwt",
    "token_endpoint_auth_methods_supported": ["none", "private_key_jwt"],
    "grant_types": [
        "authorization_code",
        "refresh_token",
        "urn:ietf:params:oauth:grant-type:jwt-bearer",
    ],
    "response_types": ["code"],
    "client_name": "ChatGPT",
    "logo_uri": "https://persistent.oaistatic.com/sonic/misc/openai-logo.png",
    "token_endpoint_auth_signing_alg": "RS256",
    "jwks_uri": "https://chatgpt.com/oauth/jwks.json",
}

CLOUD_ENTRY_HEADERS = {"x-palaia-entry": "cloud", "x-forwarded-proto": "https"}

#: The two doors of the packaged image: the private one (nginx clears the
#: entry mark) and the cloud entry (nginx sets it).
DOORS: dict[str, dict[str, str]] = {"private": {}, "cloud": CLOUD_ENTRY_HEADERS}


@dataclass
class CloudHub:
    production: ProductionApp
    server: AuthorizationServer
    cimd: StaticCimdFetcher

    @property
    def app(self) -> Any:
        return self.production.app

    def http(self, **kwargs: Any) -> httpx.AsyncClient:
        """A client for the hub that never follows a redirect."""
        return httpx.AsyncClient(
            transport=httpx.ASGITransport(app=self.app),
            base_url=ISSUER,
            follow_redirects=False,
            **kwargs,
        )

    def mcp_transport(
        self,
        url: str,
        *,
        token: str,
        headers: dict[str, str] | None = None,
        seen: list[httpx.Response] | None = None,
    ) -> StreamableHttpTransport:
        """A ``fastmcp.Client`` transport that dials ``url`` exactly.

        Redirects are not followed — a client that does not follow them is
        what issue #705 is about — and every response is appended to ``seen``
        so a test can prove none was one.
        """

        async def record(response: httpx.Response) -> None:
            if seen is not None:
                seen.append(response)

        def factory(
            *,
            headers: dict[str, str] | None = None,
            timeout: httpx.Timeout | None = None,
            auth: httpx.Auth | None = None,
            **_: Any,
        ) -> httpx.AsyncClient:
            kwargs: dict[str, Any] = {
                "transport": httpx.ASGITransport(app=self.app),
                "follow_redirects": False,
                "event_hooks": {"response": [record]},
            }
            if headers is not None:
                kwargs["headers"] = headers
            if timeout is not None:
                kwargs["timeout"] = timeout
            if auth is not None:
                kwargs["auth"] = auth
            return httpx.AsyncClient(**kwargs)

        return StreamableHttpTransport(
            url=url, auth=token, headers=dict(headers or {}), httpx_client_factory=factory
        )


@asynccontextmanager
async def cloud_hub(home: Path) -> AsyncIterator[CloudHub]:
    """The running production hub; closed again on exit."""
    with pytest.MonkeyPatch.context() as patch:
        patch.setenv("PALAIA_HOME", str(home))
        dist = home / "web-dist"
        dist.mkdir()
        (dist / "index.html").write_text(
            '<!doctype html><title>palaia</title><div id="root"></div>', encoding="utf-8"
        )
        patch.setenv(WEB_DIST_ENV, str(dist))

        registry = VaultRegistry(home)
        await registry.create(VAULT_KEY, home / "vaults" / VAULT_KEY, purpose="Work vault.")
        (home / "config.yaml").write_text(
            "mode: cloud\n"
            "host: 127.0.0.1\n"
            "auth_enabled: true\n"
            f"oauth:\n  enabled: true\n  issuer: {ISSUER}\n",
            encoding="utf-8",
        )
        config = load_config(home=home, create_if_missing=False)
        cimd = StaticCimdFetcher(
            {
                CLAUDE_CLIENT_ID: CLAUDE_DOCUMENT,
                CLAUDE_CODE_CLIENT_ID: CLAUDE_CODE_DOCUMENT,
                CHATGPT_CLIENT_ID: CHATGPT_DOCUMENT,
            }
        )
        server = AuthorizationServer.build(
            config,
            _profile_scopes(_gateway_profiles_for_oauth(config)),
            home=home,
            cimd_fetcher=cimd,
        )
        set_owner_password(server.store, OWNER_USERNAME, OWNER_PASSWORD, now=server.now())
        production = await build_production_app(config, home=home, oauth_server=server)
        try:
            async with production.app.router.lifespan_context(production.app):
                yield CloudHub(production=production, server=server, cimd=cimd)
        finally:
            await production.dynamic_gateway.aclose()
            for store in (
                production.stash_store,
                production.directory_store,
                production.messenger_store,
            ):
                if store is not None:
                    store.close()
            for index in production.indexes.values():
                await index.close()
            server.store.close()
