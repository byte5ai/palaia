"""SPEC-706 over REST, through the real production app: the sign-in routes,
the HTTPS callback, and the security half — no token, refresh token, code
verifier or client secret in any answer, log line, ``config.yaml`` or the
ordinary secret listing.
"""

from __future__ import annotations

import logging
from collections.abc import AsyncIterator
from contextlib import asynccontextmanager
from pathlib import Path
from typing import Any

import httpx
import pytest
from signed_in_owner import SignedInOwner

from palaia_hub.config import config_file_path, load_config
from palaia_hub.serve import ProductionApp, build_production_app
from palaia_hub.upstream.oauth import ADDRESS_CHANGED_DETAIL, CALLBACK_PATH
from palaia_hub.upstream.oauth_api import CALLBACK_OWNER_ONLY_DETAIL, OWNER_ONLY_SIGN_IN_DETAIL
from palaia_hub.vault import VaultRegistry

from .oauth_fixture import READ_SCOPE, OAuthFixture, query_of, serve_oauth_fixture

pytestmark = pytest.mark.anyio

BASE_URL = "https://testserver"
OWNER_SECRET = "owner-client-secret-never-echo-4711"  # noqa: S105 - test value


async def _hub(tmp_path: Path) -> ProductionApp:
    registry = VaultRegistry(tmp_path)
    await registry.create("work", tmp_path / "vaults" / "work", purpose="Work vault.")
    config = load_config(home=tmp_path)
    return await build_production_app(config, home=tmp_path)


@asynccontextmanager
async def _running(production: ProductionApp) -> AsyncIterator[httpx.AsyncClient]:
    """The hub, reached as the signed-in owner (the sign-in routes need one)."""
    try:
        async with production.app.router.lifespan_context(production.app):
            async with httpx.AsyncClient(
                transport=httpx.ASGITransport(app=SignedInOwner(production.app)),
                base_url=BASE_URL,
            ) as http:
                yield http
    finally:
        await production.dynamic_gateway.aclose()
        if production.stash_store is not None:
            production.stash_store.close()
        for index in production.indexes.values():
            await index.close()


def _connect_body(url: str) -> dict[str, object]:
    return {
        "upstream": {
            "key": "notes",
            "kind": "http",
            "display_name": "Notes",
            "url": url,
            "oauth": {},
        },
        "profiles": ["default"],
    }


@pytest.fixture
async def fixture() -> AsyncIterator[OAuthFixture]:
    async with serve_oauth_fixture() as running:
        yield running


async def test_sign_in_through_the_dashboard_and_nothing_secret_comes_back(
    tmp_path: Path, fixture: OAuthFixture, caplog: pytest.LogCaptureFixture
) -> None:
    caplog.set_level(logging.DEBUG)
    answers: list[str] = []

    def keep(response: httpx.Response) -> Any:
        answers.append(response.text)
        assert response.status_code < 300, response.text
        return response.json() if response.content else None

    production = await _hub(tmp_path)
    async with _running(production) as http:
        connected = keep(
            await http.post("/api/gateway/upstreams", json=_connect_body(fixture.mcp_url))
        )
        assert connected["up"] is False
        assert connected["sign_in"]["state"] == "sign_in_needed"
        assert connected["sign_in"]["acts_as_owner"] is True

        options = keep(await http.post("/api/gateway/upstreams/notes/sign-in/options", json={}))
        assert options["default_scopes"] == [READ_SCOPE]
        assert options["paste_address"] is True

        # The owner enters a client of their own (confidential), so a client
        # secret is in play too.
        redirect = options["redirect_uri"]
        fixture.clients["owner-client"] = [redirect]
        fixture.confidential["owner-client"] = OWNER_SECRET
        keep(
            await http.put(
                "/api/gateway/upstreams/notes/sign-in/client",
                json={"client_id": "owner-client", "client_secret": OWNER_SECRET},
            )
        )
        started = keep(
            await http.post(
                "/api/gateway/upstreams/notes/sign-in/start", json={"scopes": [READ_SCOPE]}
            )
        )
        landing = await fixture.browser(started["authorization_url"])
        done = keep(
            await http.post(
                "/api/gateway/upstreams/notes/sign-in/complete", json={"address": landing}
            )
        )
        assert done["state"] == "signed_in"
        assert done["scopes"] == [READ_SCOPE]

        listed = keep(await http.get("/api/gateway/upstreams"))
        notes = next(u for u in listed if u["key"] == "notes")
        assert notes["up"] is True, notes["status"]
        assert "read_note" in notes["tools"]
        keep(await http.get("/api/gateway/upstreams/notes/sign-in"))
        secrets_listed = keep(await http.get("/api/secrets"))
        assert secrets_listed == []

        keep(await http.delete("/api/gateway/upstreams/notes/sign-in"))
        after = keep(await http.get("/api/gateway/upstreams/notes/sign-in"))
        assert after["state"] == "sign_in_needed"

    verifiers = {r.get("code_verifier", "") for r in fixture.token_requests} - {""}
    forbidden = {*fixture.issued, OWNER_SECRET, *verifiers}
    assert fixture.issued and verifiers
    config_text = config_file_path(tmp_path).read_text(encoding="utf-8")
    assert '"notes"' in config_text or "notes" in config_text
    logged = "\n".join(record.getMessage() for record in caplog.records)
    for value in forbidden:
        assert value not in config_text
        assert value not in logged
        for answer in answers:
            assert value not in answer


async def test_the_https_callback_completes_and_redirects_only_to_the_add_ons_page(
    tmp_path: Path, fixture: OAuthFixture
) -> None:
    production = await _hub(tmp_path)
    oauth = production.upstream_service.oauth
    assert oauth is not None
    # A dashboard with an HTTPS address (Open mode behind a tunnel).
    oauth._https_base = lambda: "https://hub.example"  # type: ignore[method-assign]  # noqa: SLF001
    async with _running(production) as http:
        await http.post("/api/gateway/upstreams", json=_connect_body(fixture.mcp_url))
        started = (
            await http.post(
                "/api/gateway/upstreams/notes/sign-in/start", json={"scopes": [READ_SCOPE]}
            )
        ).json()
        assert started["paste_address"] is False
        landing = await fixture.browser(started["authorization_url"])
        assert landing.startswith("https://hub.example" + CALLBACK_PATH)
        params = query_of(landing)
        # Whatever else the request carries, the browser goes to /add-ons.
        answer = await http.get(
            CALLBACK_PATH,
            params={**params, "next": "https://evil.example", "redirect_uri": "//evil.example"},
        )
        assert answer.status_code == 303
        assert answer.headers["location"] == "/add-ons?signed_in=notes"
        assert oauth.state("notes").state == "signed_in"

        # The same answer again finds no pending sign-in: a plain page, no redirect.
        again = await http.get(CALLBACK_PATH, params=params)
        assert again.status_code == 400
        assert "location" not in again.headers
        assert "<script" not in again.text

        # An unknown state with markup in it is never reflected unescaped.
        unknown = await http.get(CALLBACK_PATH, params={"state": "<script>x</script>", "code": "c"})
        assert unknown.status_code == 400
        assert "<script>" not in unknown.text


async def test_sign_in_routes_refuse_a_server_without_sign_in(
    tmp_path: Path, fixture: OAuthFixture
) -> None:
    production = await _hub(tmp_path)
    body = _connect_body(fixture.mcp_url)
    del body["upstream"]["oauth"]  # type: ignore[attr-defined]
    async with _running(production) as http:
        await http.post("/api/gateway/upstreams", json=body)
        answer = await http.post("/api/gateway/upstreams/notes/sign-in/options", json={})
        assert answer.status_code == 400
        assert (await http.get("/api/gateway/upstreams/missing/sign-in")).status_code == 404


async def test_a_remote_add_on_that_asks_for_a_sign_in_installs_with_one(
    tmp_path: Path, fixture: OAuthFixture
) -> None:
    """The marketplace: an address answering with an OAuth challenge is
    installable, the consent screen says a sign-in follows, and the add-on
    shows "sign-in needed" until the owner signs in."""
    production = await _hub(tmp_path)
    entry = {
        "id": "acme.notes",
        "name": "Notes",
        "one_liner": "A server that wants a sign-in.",
        "kind": "remote",
        "source": {"type": "url", "value": fixture.mcp_url},
        "maintainer": "tests",
    }
    async with _running(production) as http:
        assert (await http.post("/api/market/manual", json=entry)).status_code == 201
        plan = (await http.get("/api/market/entry/acme.notes/plan")).json()
        assert plan["sign_in"] is True
        consent = (await http.post("/api/market/entry/acme.notes/consent", json={})).json()
        assert consent["preview"]["plan_hash"] == plan["plan_hash"]
        installed = await http.post(
            "/api/market/entry/acme.notes/install",
            json={"consent_token": consent["token"], "profiles": ["default"]},
        )
        assert installed.status_code == 200, installed.text
        body = installed.json()
        assert body["sign_in"]["state"] == "sign_in_needed"
        assert body["up"] is False
        config = production.upstream_service.config(body["upstream_key"])
        assert config.oauth is not None
        assert config.auth is None

        # The owner signs in on the installed add-on; it comes up.
        key = body["upstream_key"]
        started = (
            await http.post(f"/api/gateway/upstreams/{key}/sign-in/start", json={"scopes": []})
        ).json()
        landing = await fixture.browser(started["authorization_url"])
        done = await http.post(
            f"/api/gateway/upstreams/{key}/sign-in/complete", json={"address": landing}
        )
        assert done.status_code == 200, done.text
        listed = (await http.get("/api/market/installed")).json()
        mine = next(a for a in listed if a["upstream_key"] == key)
        assert mine["sign_in"]["state"] == "signed_in"
        assert mine["up"] is True, mine["status"]


def _anonymous(production: ProductionApp) -> httpx.AsyncClient:
    """Someone on the network, with no owner session: the ``locked`` posture,
    where the dashboard's sign-in gate is not mounted."""
    return httpx.AsyncClient(transport=httpx.ASGITransport(app=production.app), base_url=BASE_URL)


async def _signed_in(http: httpx.AsyncClient, fixture: OAuthFixture) -> None:
    started = await http.post(
        "/api/gateway/upstreams/notes/sign-in/start", json={"scopes": [READ_SCOPE]}
    )
    assert started.status_code == 200, started.text
    landing = await fixture.browser(started.json()["authorization_url"])
    done = await http.post(
        "/api/gateway/upstreams/notes/sign-in/complete", json={"address": landing}
    )
    assert done.status_code == 200, done.text


async def test_without_an_owner_session_no_sign_in_route_changes_anything(
    tmp_path: Path, fixture: OAuthFixture
) -> None:
    """SPEC-705 "Safety" for sign-ins: in the locked posture anyone on the
    network reaches the dashboard, and must not sign the owner out, replace
    the client or connect the server to an account of their own."""
    production = await _hub(tmp_path)
    oauth = production.upstream_service.oauth
    store = production.secret_store
    assert oauth is not None and store is not None
    async with _running(production) as http, _anonymous(production) as anyone:
        await http.post("/api/gateway/upstreams", json=_connect_body(fixture.mcp_url))
        await _signed_in(http, fixture)
        before = store.oauth_issuers("notes", "client")
        tried = [
            ("POST", "/api/gateway/upstreams/notes/sign-in/options", {}),
            ("POST", "/api/gateway/upstreams/notes/sign-in/start", {"scopes": [READ_SCOPE]}),
            ("POST", "/api/gateway/upstreams/notes/sign-in/complete", {"address": "x"}),
            ("PUT", "/api/gateway/upstreams/notes/sign-in/client", {"client_id": "theirs"}),
            ("DELETE", "/api/gateway/upstreams/notes/sign-in/client", None),
            ("DELETE", "/api/gateway/upstreams/notes/sign-in", None),
        ]
        for method, path, body in tried:
            answer = await anyone.request(method, path, json=body)
            assert answer.status_code == 403, (path, answer.text)
            assert answer.json()["detail"] == OWNER_ONLY_SIGN_IN_DETAIL
        # Refused before the body is read, whatever it is.
        broken = await anyone.post(
            "/api/gateway/upstreams/notes/sign-in/start",
            content=b"{not json",
            headers={"content-type": "application/json"},
        )
        assert broken.status_code == 403
        assert oauth.state("notes").state == "signed_in"
        assert store.oauth_issuers("notes", "client") == before
        assert len(fixture.authorize_requests) == 1
        # What the add-ons list shows anyway stays readable.
        assert (await anyone.get("/api/gateway/upstreams/notes/sign-in")).status_code == 200


async def test_the_https_callback_needs_the_owner_and_keeps_the_sign_in_pending(
    tmp_path: Path, fixture: OAuthFixture
) -> None:
    production = await _hub(tmp_path)
    oauth = production.upstream_service.oauth
    assert oauth is not None
    oauth._https_base = lambda: "https://hub.example"  # type: ignore[method-assign]  # noqa: SLF001
    async with _running(production) as http, _anonymous(production) as anyone:
        await http.post("/api/gateway/upstreams", json=_connect_body(fixture.mcp_url))
        started = (
            await http.post(
                "/api/gateway/upstreams/notes/sign-in/start", json={"scopes": [READ_SCOPE]}
            )
        ).json()
        params = query_of(await fixture.browser(started["authorization_url"]))

        refused = await anyone.get(CALLBACK_PATH, params=params)
        assert refused.status_code == 403
        assert "location" not in refused.headers
        assert refused.headers["content-type"].startswith("text/html")
        assert "signed in to its dashboard" in refused.text
        assert oauth.state("notes").state == "sign_in_needed"
        assert fixture.token_requests == []

        # Signed in to the dashboard, the same answer still completes it.
        answer = await http.get(CALLBACK_PATH, params=params)
        assert answer.status_code == 303
        assert oauth.state("notes").state == "signed_in"
    assert CALLBACK_OWNER_ONLY_DETAIL.split(",")[0] in refused.text


async def test_a_changed_address_never_receives_the_sign_in(
    tmp_path: Path, fixture: OAuthFixture
) -> None:
    """Editing an add-on's address drops its sign-in before the new address
    is probed: the owner's token never reaches it."""
    production = await _hub(tmp_path)
    store = production.secret_store
    assert store is not None
    async with serve_oauth_fixture() as other, _running(production) as http:
        await http.post("/api/gateway/upstreams", json=_connect_body(fixture.mcp_url))
        await _signed_in(http, fixture)

        moved = await http.patch("/api/gateway/upstreams/notes", json={"url": other.mcp_url})

        assert moved.status_code == 200, moved.text
        body = moved.json()
        assert body["sign_in"]["state"] == "sign_in_needed"
        assert body["sign_in"]["detail"] == ADDRESS_CHANGED_DETAIL
        assert body["up"] is False
        assert not [a for a in other.mcp_authorizations if a]
        assert store.oauth_issuers("notes", "tokens") == []
