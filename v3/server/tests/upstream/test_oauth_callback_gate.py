"""SPEC-706 behind the dashboard's real session gate (issue #1044).

The HTTPS callback is a top-level navigation back from the authorization
server's site. Where the gate is mounted (``open`` always, ``cloud`` and a
``locked`` hub with sign-in), a browser whose dashboard session ran out on
the way must still see the callback's own page, which says to sign in and
keeps the sign-in pending, not the gate's JSON ``401``. Here with a real
owner, a real session cookie and an expired one, not an owner put into the
ASGI scope.
"""

from __future__ import annotations

import time
from collections.abc import AsyncIterator
from pathlib import Path

import httpx
import pytest

from palaia_hub.admin_session import SESSION_OPTIONAL_PATHS
from palaia_hub.config import DashboardSettings, HubConfig, OAuthSettings
from palaia_hub.oauth import AuthorizationServer, set_owner_password
from palaia_hub.oauth.login import CSRF_COOKIE, CSRF_HEADER, SESSION_COOKIE
from palaia_hub.serve import build_production_app
from palaia_hub.upstream.oauth import CALLBACK_PATH
from palaia_hub.vault import VaultRegistry

from .oauth_fixture import READ_SCOPE, OAuthFixture, query_of, serve_oauth_fixture

pytestmark = pytest.mark.anyio

OWNER = "owner"
PASSWORD = "a-long-enough-passphrase"  # noqa: S105 - test fixture
CSRF = "csrf-value"


@pytest.fixture
async def fixture() -> AsyncIterator[OAuthFixture]:
    async with serve_oauth_fixture() as running:
        yield running


def test_the_gate_lets_exactly_the_callback_through_without_a_session() -> None:
    assert SESSION_OPTIONAL_PATHS == {CALLBACK_PATH}


async def test_an_expired_dashboard_session_sees_the_callback_page_and_the_sign_in_waits(
    tmp_path: Path, fixture: OAuthFixture
) -> None:
    registry = VaultRegistry(tmp_path)
    await registry.create("work", tmp_path / "vaults" / "work", purpose="Work vault.")
    config = HubConfig(
        mode="locked",
        host="127.0.0.1",
        oauth=OAuthSettings(enabled=True, issuer="https://hub.example"),
        dashboard=DashboardSettings(require_sign_in=True),
    )
    server = AuthorizationServer.build(config, {"default": ["vault:work:read"]}, home=tmp_path)
    now = int(time.time())
    set_owner_password(server.store, OWNER, PASSWORD, now=now)
    ttl = server.settings.session_ttl
    live, _ = server.store.create_login_session(OWNER, now=now, ttl=ttl)
    expired, _ = server.store.create_login_session(OWNER, now=now - 2 * ttl, ttl=ttl)
    production = await build_production_app(config, home=tmp_path, oauth_server=server)
    oauth = production.upstream_service.oauth
    assert oauth is not None
    oauth._https_base = lambda: "https://hub.example"  # type: ignore[method-assign]  # noqa: SLF001

    def browser(session: str | None) -> httpx.AsyncClient:
        client = httpx.AsyncClient(
            transport=httpx.ASGITransport(app=production.app), base_url="https://hub.example"
        )
        if session is not None:
            client.cookies.set(SESSION_COOKIE, session)
        client.cookies.set(CSRF_COOKIE, CSRF)
        return client

    try:
        async with (
            production.app.router.lifespan_context(production.app),
            browser(live) as owner,
            browser(expired) as stale,
            browser(None) as nobody,
        ):
            headers = {CSRF_HEADER: CSRF}
            connected = await owner.post(
                "/api/gateway/upstreams",
                headers=headers,
                json={
                    "upstream": {
                        "key": "notes",
                        "kind": "http",
                        "display_name": "Notes",
                        "url": fixture.mcp_url,
                        "oauth": {},
                    },
                    "profiles": ["default"],
                },
            )
            assert connected.status_code == 200, connected.text
            started = await owner.post(
                "/api/gateway/upstreams/notes/sign-in/start",
                headers=headers,
                json={
                    "scopes": [READ_SCOPE],
                    "issuer": fixture.issuer,
                    "resource": fixture.mcp_url,
                },
            )
            assert started.status_code == 200, started.text
            params = query_of(await fixture.browser(started.json()["authorization_url"]))

            for someone in (stale, nobody):
                page = await someone.get(CALLBACK_PATH, params=params)
                assert page.status_code == 403
                assert page.headers["content-type"].startswith("text/html")
                assert "signed in to its dashboard" in page.text
                # The gate still guards everything else.
                assert (await someone.get("/api/gateway/upstreams")).status_code == 401
            assert fixture.token_requests == []
            assert oauth.state("notes").state == "sign_in_needed"

            # Signed in again, the same answer completes the sign-in.
            done = await owner.get(CALLBACK_PATH, params=params)
            assert done.status_code == 303, done.text
            assert oauth.state("notes").state == "signed_in"
    finally:
        await production.dynamic_gateway.aclose()
        if production.stash_store is not None:
            production.stash_store.close()
        for index in production.indexes.values():
            await index.close()
        server.store.close()
