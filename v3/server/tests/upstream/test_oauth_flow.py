"""SPEC-706 against a fixture authorization server and the MCP server it
protects (``oauth_fixture.py``): discovery, registration, PKCE, ``resource``,
``iss``, refresh, a revoked sign-in, step-up and the pasted address.

The fixture is strict where the MCP authorization spec is: it refuses an
authorization request without ``S256`` or without the right ``resource`` and
a token request whose verifier, redirect address or ``resource`` does not
match. A sign-in that succeeds against it therefore proves palaia sent them.
"""

from __future__ import annotations

import time
from collections.abc import AsyncIterator, Callable
from dataclasses import replace
from pathlib import Path
from typing import Any

import httpx
import pytest
from fastmcp import Client

from palaia_hub.upstream import oauth as oauth_module
from palaia_hub.upstream.models import UpstreamConfig, UpstreamOAuthConfig
from palaia_hub.upstream.oauth import (
    ADDRESS_CHANGED_DETAIL,
    LOOPBACK_REDIRECT_URI,
    SignInNeededError,
    UnknownSignInError,
    UpstreamOAuth,
)
from palaia_hub.upstream.oauth_protocol import (
    AuthorizationResponseError,
    NeedsClientError,
    OAuthError,
)
from palaia_hub.upstream.secrets import SecretStore
from palaia_hub.upstream.service import SIGN_IN_NEEDED_DETAIL, UpstreamService

from .oauth_fixture import READ_SCOPE, WRITE_SCOPE, OAuthFixture, query_of, serve_oauth_fixture

pytestmark = pytest.mark.anyio

KEY = "notes"


class Clock:
    def __init__(self) -> None:
        self.offset = 0.0

    def __call__(self) -> float:
        return time.time() + self.offset


@pytest.fixture
async def fixture() -> AsyncIterator[OAuthFixture]:
    async with serve_oauth_fixture() as running:
        yield running


@pytest.fixture
def clock() -> Clock:
    return Clock()


@pytest.fixture
def oauth(secret_store: SecretStore, clock: Clock) -> UpstreamOAuth:
    return UpstreamOAuth(secret_store, clock=clock)


def _config(fixture: OAuthFixture, scopes: list[str] | None = None) -> UpstreamConfig:
    return UpstreamConfig(
        key=KEY,
        kind="http",
        display_name="Notes",
        url=fixture.mcp_url,
        oauth=UpstreamOAuthConfig(scopes=scopes),
    )


async def _sign_in(
    oauth: UpstreamOAuth,
    fixture: OAuthFixture,
    scopes: list[str] | None = None,
    *,
    edit: Callable[[str], str] | None = None,
) -> str:
    started = await oauth.start(KEY, fixture.mcp_url, scopes=scopes or [READ_SCOPE])
    landing = await fixture.browser(started.authorization_url)
    if edit is not None:
        landing = edit(landing)
    return await oauth.complete_pasted(KEY, landing)


async def _call(service: UpstreamService, tool: str, args: dict[str, str]) -> str:
    async with Client(await service.proxy_for(KEY)) as client:
        result = await client.call_tool(tool, args)
    text = result.content[0]
    return str(getattr(text, "text", text))


async def test_options_follow_the_challenge_and_the_metadata(
    oauth: UpstreamOAuth, fixture: OAuthFixture
) -> None:
    options = await oauth.options(KEY, fixture.mcp_url)
    assert options.issuer == fixture.issuer
    assert options.resource == fixture.mcp_url
    # MCP scope selection: the challenge's scope first (the fixture names
    # notes:read), every named scope offered.
    assert options.default_scopes == (READ_SCOPE,)
    assert set(options.offered_scopes) == {READ_SCOPE, WRITE_SCOPE}
    assert options.registration == "dynamic"
    assert options.loopback is True
    assert options.redirect_uri == LOOPBACK_REDIRECT_URI


async def test_sign_in_sends_pkce_s256_and_resource_and_tools_work(
    oauth: UpstreamOAuth, fixture: OAuthFixture, secret_store: SecretStore
) -> None:
    assert await _sign_in(oauth, fixture) == KEY

    registration = fixture.registrations[0]
    assert registration["redirect_uris"] == [LOOPBACK_REDIRECT_URI]
    assert registration["token_endpoint_auth_method"] == "none"
    assert registration["application_type"] == "native"
    authorize = fixture.authorize_requests[0]
    assert authorize["code_challenge_method"] == "S256"
    assert authorize["resource"] == fixture.mcp_url
    assert authorize["scope"] == READ_SCOPE
    token = fixture.token_requests[0]
    assert token["grant_type"] == "authorization_code"
    assert token["resource"] == fixture.mcp_url
    assert token["code_verifier"]

    state = oauth.state(KEY)
    assert state.state == "signed_in"
    assert state.scopes == (READ_SCOPE,)
    assert state.client == "dynamic"

    service = UpstreamService([_config(fixture)], secret_store=secret_store, oauth=oauth)
    status = await service.probe(KEY)
    assert status.up, status.detail
    assert "read_note" in status.tools
    assert await _call(service, "read_note", {}) == "fixture note"
    await service.aclose()


async def test_an_authorization_server_without_s256_is_refused(
    oauth: UpstreamOAuth, fixture: OAuthFixture
) -> None:
    fixture.metadata_overrides["code_challenge_methods_supported"] = None
    with pytest.raises(OAuthError, match="PKCE"):
        await oauth.start(KEY, fixture.mcp_url, scopes=[READ_SCOPE])
    fixture.metadata_overrides["code_challenge_methods_supported"] = ["plain"]
    with pytest.raises(OAuthError, match="PKCE"):
        await oauth.options(KEY, fixture.mcp_url)
    assert fixture.registrations == []
    assert fixture.authorize_requests == []


async def test_metadata_naming_another_issuer_is_not_used(
    oauth: UpstreamOAuth, fixture: OAuthFixture
) -> None:
    fixture.metadata_overrides["issuer"] = "https://honest.example"
    with pytest.raises(OAuthError, match="another issuer"):
        await oauth.start(KEY, fixture.mcp_url, scopes=[READ_SCOPE])
    assert fixture.registrations == []


async def test_an_answer_from_another_issuer_is_refused_before_the_code_is_used(
    oauth: UpstreamOAuth, fixture: OAuthFixture
) -> None:
    def forge(landing: str) -> str:
        return landing.replace("iss=http%3A%2F%2F127.0.0.1", "iss=https%3A%2F%2Fevil.example")

    with pytest.raises(AuthorizationResponseError, match="another authorization server"):
        await _sign_in(oauth, fixture, edit=forge)
    assert fixture.token_requests == []
    assert oauth.state(KEY).state == "sign_in_needed"


async def test_a_missing_iss_is_refused_when_the_server_advertises_it(
    oauth: UpstreamOAuth, fixture: OAuthFixture
) -> None:
    def strip_iss(landing: str) -> str:
        params = query_of(landing)
        return f"{LOOPBACK_REDIRECT_URI}?code={params['code']}&state={params['state']}"

    with pytest.raises(AuthorizationResponseError):
        await _sign_in(oauth, fixture, edit=strip_iss)
    assert fixture.token_requests == []


async def test_a_state_is_used_once_and_an_unknown_one_is_refused(
    oauth: UpstreamOAuth, fixture: OAuthFixture
) -> None:
    started = await oauth.start(KEY, fixture.mcp_url, scopes=[READ_SCOPE])
    landing = await fixture.browser(started.authorization_url)
    await oauth.complete_pasted(KEY, landing)
    with pytest.raises(UnknownSignInError):
        await oauth.complete_pasted(KEY, landing)
    with pytest.raises(UnknownSignInError):
        await oauth.complete_callback({"state": "made-up", "code": "x"})
    assert len(fixture.token_requests) == 1


async def test_a_failed_answer_uses_its_state_up(
    oauth: UpstreamOAuth, fixture: OAuthFixture
) -> None:
    started = await oauth.start(KEY, fixture.mcp_url, scopes=[READ_SCOPE])
    landing = await fixture.browser(started.authorization_url)
    params = query_of(landing)
    forged = f"{LOOPBACK_REDIRECT_URI}?code={params['code']}&state={params['state']}&iss=x"
    with pytest.raises(AuthorizationResponseError):
        await oauth.complete_pasted(KEY, forged)
    # The genuine answer after a refused one finds no pending sign-in.
    with pytest.raises(UnknownSignInError):
        await oauth.complete_pasted(KEY, landing)


async def test_a_sign_in_expires(oauth: UpstreamOAuth, fixture: OAuthFixture, clock: Clock) -> None:
    started = await oauth.start(KEY, fixture.mcp_url, scopes=[READ_SCOPE])
    landing = await fixture.browser(started.authorization_url)
    clock.offset = 601
    with pytest.raises(UnknownSignInError, match="expired"):
        await oauth.complete_pasted(KEY, landing)


async def test_a_pasted_address_of_another_servers_sign_in_is_refused_and_kept(
    oauth: UpstreamOAuth, fixture: OAuthFixture
) -> None:
    started = await oauth.start(KEY, fixture.mcp_url, scopes=[READ_SCOPE])
    landing = await fixture.browser(started.authorization_url)
    with pytest.raises(UnknownSignInError):
        await oauth.complete_pasted("other", landing)
    assert await oauth.complete_pasted(KEY, landing) == KEY


async def test_a_loopback_sign_in_cannot_end_on_the_https_callback(
    oauth: UpstreamOAuth, fixture: OAuthFixture
) -> None:
    started = await oauth.start(KEY, fixture.mcp_url, scopes=[READ_SCOPE])
    landing = await fixture.browser(started.authorization_url)
    with pytest.raises(UnknownSignInError):
        await oauth.complete_callback(query_of(landing))
    assert fixture.token_requests == []


async def test_an_expired_token_is_renewed_without_a_browser(
    oauth: UpstreamOAuth, fixture: OAuthFixture, secret_store: SecretStore, clock: Clock
) -> None:
    await _sign_in(oauth, fixture)
    service = UpstreamService([_config(fixture)], secret_store=secret_store, oauth=oauth)
    assert await _call(service, "read_note", {}) == "fixture note"
    first_refresh = [r for r in fixture.token_requests if r["grant_type"] == "refresh_token"]
    assert first_refresh == []

    # The access token expires: at the server, and by the hub's clock.
    fixture.expire_access_tokens()
    clock.offset = 7200
    assert await _call(service, "read_note", {}) == "fixture note"
    refreshes = [r for r in fixture.token_requests if r["grant_type"] == "refresh_token"]
    assert len(refreshes) == 1
    assert refreshes[0]["resource"] == fixture.mcp_url
    assert len(fixture.authorize_requests) == 1  # no new browser step

    # The server revoked the token early, the hub's clock says it is fine:
    # the 401 is answered with one refresh and the call still works.
    fixture.expire_access_tokens()
    assert await _call(service, "read_note", {}) == "fixture note"
    refreshes = [r for r in fixture.token_requests if r["grant_type"] == "refresh_token"]
    assert len(refreshes) == 2
    await service.aclose()


async def test_a_revoked_sign_in_says_sign_in_needed_without_hanging(
    oauth: UpstreamOAuth, fixture: OAuthFixture, secret_store: SecretStore, clock: Clock
) -> None:
    await _sign_in(oauth, fixture)
    service = UpstreamService([_config(fixture)], secret_store=secret_store, oauth=oauth)
    assert (await service.probe(KEY)).up
    fixture.expire_access_tokens()
    fixture.revoke_refresh_tokens()
    clock.offset = 7200

    started = time.monotonic()
    with pytest.raises(Exception):  # noqa: B017, PT011 - the call fails, whatever its wrapper
        await _call(service, "read_note", {})
    assert time.monotonic() - started < 5
    assert oauth.state(KEY).state == "sign_in_needed"
    with pytest.raises(SignInNeededError):
        await oauth.access_token(KEY)

    status = await service.probe(KEY)
    assert not status.up
    assert status.detail == SIGN_IN_NEEDED_DETAIL
    # No further request reaches the server once the sign-in is gone.
    seen = len(fixture.mcp_authorizations)
    with pytest.raises(Exception):  # noqa: B017, PT011
        await _call(service, "read_note", {})
    assert len(fixture.mcp_authorizations) == seen
    await service.aclose()


async def test_insufficient_scope_asks_the_owner_and_never_widens_alone(
    oauth: UpstreamOAuth, fixture: OAuthFixture, secret_store: SecretStore
) -> None:
    await _sign_in(oauth, fixture, scopes=[READ_SCOPE])
    service = UpstreamService([_config(fixture)], secret_store=secret_store, oauth=oauth)
    with pytest.raises(Exception):  # noqa: B017, PT011 - the 403 fails the call
        await _call(service, "write_note", {"text": "hi"})
    state = oauth.state(KEY)
    assert state.state == "step_up_needed"
    assert state.step_up_scopes == (WRITE_SCOPE,)
    assert state.scopes == (READ_SCOPE,)
    assert len(fixture.authorize_requests) == 1  # nothing started by itself

    options = await oauth.options(KEY, fixture.mcp_url)
    assert options.default_scopes == (READ_SCOPE, WRITE_SCOPE)

    await _sign_in(oauth, fixture, scopes=list(options.default_scopes))
    assert oauth.state(KEY).state == "signed_in"
    assert await _call(service, "write_note", {"text": "hi"}) == "written: hi"
    await service.aclose()


async def test_a_pre_registered_confidential_client_is_used_instead_of_registering(
    oauth: UpstreamOAuth, fixture: OAuthFixture
) -> None:
    fixture.clients["owner-client"] = [LOOPBACK_REDIRECT_URI]
    fixture.confidential["owner-client"] = "owner-secret"
    issuer = await oauth.set_client(
        KEY, fixture.mcp_url, client_id="owner-client", client_secret="owner-secret"
    )
    assert issuer == fixture.issuer
    assert (await oauth.options(KEY, fixture.mcp_url)).registration == "pre-registered"
    await _sign_in(oauth, fixture)
    assert fixture.registrations == []
    assert fixture.authorize_requests[0]["client_id"] == "owner-client"
    # client_secret_basic: the secret travels in the header, not the form.
    assert fixture.token_auth_headers[0] is not None
    assert "client_secret" not in fixture.token_requests[0]
    assert oauth.state(KEY).client == "pre-registered"


async def test_without_registration_the_owner_is_told_what_to_register(
    oauth: UpstreamOAuth, fixture: OAuthFixture
) -> None:
    fixture.dcr = False
    assert (await oauth.options(KEY, fixture.mcp_url)).registration == "needs-client"
    with pytest.raises(NeedsClientError, match=LOOPBACK_REDIRECT_URI):
        await oauth.start(KEY, fixture.mcp_url, scopes=[READ_SCOPE])


async def test_the_dashboards_https_address_is_the_redirect_when_it_has_one(
    secret_store: SecretStore, fixture: OAuthFixture
) -> None:
    oauth = UpstreamOAuth(secret_store, https_base=lambda: "https://hub.example")
    started = await oauth.start(KEY, fixture.mcp_url, scopes=[READ_SCOPE])
    redirect = "https://hub.example/api/gateway/upstream-oauth/callback"
    assert started.redirect_uri == redirect
    assert started.loopback is False
    assert fixture.registrations[0]["redirect_uris"] == [redirect]
    assert fixture.registrations[0]["application_type"] == "web"
    landing = await fixture.browser(started.authorization_url)
    assert await oauth.complete_callback(query_of(landing)) == KEY


async def test_removing_the_server_forgets_its_sign_in(
    oauth: UpstreamOAuth, fixture: OAuthFixture, secret_store: SecretStore
) -> None:
    await _sign_in(oauth, fixture)
    service = UpstreamService([_config(fixture)], secret_store=secret_store, oauth=oauth)
    await service.unregister(KEY)
    assert secret_store.oauth_issuers(KEY, "tokens") == []
    assert secret_store.oauth_issuers(KEY, "client") == []


async def test_tokens_are_encrypted_and_outside_the_ordinary_secrets(
    oauth: UpstreamOAuth, fixture: OAuthFixture, secret_store: SecretStore, tmp_path: Path
) -> None:
    await _sign_in(oauth, fixture)
    assert secret_store.names() == []
    raw = (tmp_path / "home" / "secrets.sqlite3").read_bytes()
    for wal in (tmp_path / "home").glob("secrets.sqlite3-*"):
        raw += wal.read_bytes()
    assert fixture.issued
    for token in fixture.issued:
        assert token.encode() not in raw


async def _sent_with_sign_in(
    oauth: UpstreamOAuth, url: str, *, headers: dict[str, str] | None = None
) -> list[httpx.Request]:
    """What reaches ``url`` through the sign-in's auth: every request a mock
    server saw, or ``SignInNeededError`` when nothing was sent."""
    seen: list[httpx.Request] = []

    def answer(request: httpx.Request) -> httpx.Response:
        seen.append(request)
        return httpx.Response(200, json={})

    async with httpx.AsyncClient(
        transport=httpx.MockTransport(answer), auth=oauth.auth(KEY)
    ) as client:
        await client.post(url, json={}, headers=headers)
    return seen


def _bind_to(oauth: UpstreamOAuth, resource: str) -> None:
    """Rewrite the stored sign-in as if it had been made for ``resource``."""
    stored = oauth._load(KEY)  # noqa: SLF001 - the stored resource is what is tested
    assert stored is not None
    stored.resource = resource
    oauth._save(KEY, stored)  # noqa: SLF001


async def test_the_token_goes_only_to_the_address_it_was_made_for(
    oauth: UpstreamOAuth, fixture: OAuthFixture
) -> None:
    """RFC 8707: the sign-in is bound to its resource. Another port, host or
    path never receives the owner's token, whatever the config now says."""
    await _sign_in(oauth, fixture)
    [sent] = await _sent_with_sign_in(oauth, fixture.mcp_url)
    assert sent.headers["authorization"].startswith("Bearer ")

    origin = fixture.mcp_url.rsplit("/", 1)[0]
    port = int(origin.rsplit(":", 1)[1])
    for elsewhere in (
        f"http://127.0.0.1:{port + 1}/mcp",
        "https://attacker.example/mcp",
        f"{origin}/other",
        f"{origin}/mcpx",
    ):
        with pytest.raises(SignInNeededError, match="sign in again"):
            await _sent_with_sign_in(oauth, elsewhere)
    assert oauth.is_signed_in(KEY)


async def test_the_token_travels_over_https_only_but_on_this_machine(
    oauth: UpstreamOAuth, fixture: OAuthFixture
) -> None:
    await _sign_in(oauth, fixture)

    _bind_to(oauth, "https://notes.example/mcp")
    for same in ("https://notes.example/mcp", "https://notes.example/mcp/session?x=1"):
        [sent] = await _sent_with_sign_in(oauth, same)
        assert sent.headers["authorization"].startswith("Bearer ")
    for other in (
        "https://notes.example:8443/mcp",
        "https://notes.example/",
        "http://notes.example/mcp",
    ):
        with pytest.raises(SignInNeededError):
            await _sent_with_sign_in(oauth, other)

    # A sign-in made for a plain-HTTP address elsewhere is never sent in clear text.
    _bind_to(oauth, "http://notes.example/mcp")
    with pytest.raises(SignInNeededError):
        await _sent_with_sign_in(oauth, "http://notes.example/mcp")


async def test_a_new_address_drops_the_sign_in_and_palaias_own_client(
    oauth: UpstreamOAuth, fixture: OAuthFixture, secret_store: SecretStore
) -> None:
    """The owner's own client stays: it belongs to its authorization server."""
    await _sign_in(oauth, fixture)
    await oauth.start(KEY, fixture.mcp_url, scopes=[READ_SCOPE])
    assert secret_store.oauth_issuers(KEY, "client")

    assert oauth.address_changed(KEY) is True

    assert not oauth.is_signed_in(KEY)
    assert secret_store.oauth_issuers(KEY, "client") == []
    assert oauth.state(KEY).detail == ADDRESS_CHANGED_DETAIL
    assert oauth.address_changed(KEY) is False

    await oauth.set_client(KEY, fixture.mcp_url, client_id="owner-client", client_secret=None)
    oauth.address_changed(KEY)
    assert [issuer for issuer, _ in secret_store.oauth_issuers(KEY, "client")] == [fixture.issuer]


async def test_a_path_a_proxy_could_resolve_elsewhere_never_gets_the_token(
    oauth: UpstreamOAuth, fixture: OAuthFixture
) -> None:
    """``/mcp/%2e%2e/admin`` starts with ``/mcp`` as text, but a reverse
    proxy that resolves it hands the request to ``/admin``."""
    await _sign_in(oauth, fixture)
    _bind_to(oauth, "https://notes.example/mcp")
    for ambiguous in (
        "https://notes.example/mcp/%2e%2e/admin",
        "https://notes.example/mcp/.%2E/admin",
        "https://notes.example/mcp/%2e/admin",
        "https://notes.example/mcp/..%2fadmin",
        "https://notes.example/mcp/a%5c..%5cadmin",
        "https://notes.example/mcp//admin",
    ):
        with pytest.raises(SignInNeededError):
            await _sent_with_sign_in(oauth, ambiguous)
    [sent] = await _sent_with_sign_in(oauth, "https://notes.example/mcp/session")
    assert sent.headers["authorization"].startswith("Bearer ")


async def test_a_host_header_naming_another_host_never_gets_the_token(
    oauth: UpstreamOAuth, fixture: OAuthFixture
) -> None:
    """A Host header configured on the add-on stays on the request; a shared
    reverse proxy routes by it, not by the address palaia checked."""
    await _sign_in(oauth, fixture)
    _bind_to(oauth, "https://notes.example/mcp")
    url = "https://notes.example/mcp"
    for other in ("other.example", "notes.example:8443"):
        with pytest.raises(SignInNeededError, match="Host header"):
            await _sent_with_sign_in(oauth, url, headers={"Host": other})
    for same in ("notes.example", "Notes.Example:443"):
        [sent] = await _sent_with_sign_in(oauth, url, headers={"Host": same})
        assert sent.headers["authorization"].startswith("Bearer ")


async def test_a_retry_after_a_new_sign_in_never_sends_the_new_token_to_the_old_address(
    oauth: UpstreamOAuth, fixture: OAuthFixture
) -> None:
    """The old server answers ``401`` only after its address was changed and
    the owner signed in at the new one: the retry must not carry the new
    sign-in's token to the old address."""
    await _sign_in(oauth, fixture)
    old = "https://old.example/mcp"
    _bind_to(oauth, old)
    seen: list[httpx.Request] = []

    def answer(request: httpx.Request) -> httpx.Response:
        seen.append(request)
        if len(seen) == 1:
            # Meanwhile: the address changes and the owner signs in anew.
            stored = oauth._load(KEY)  # noqa: SLF001
            assert stored is not None
            oauth.address_changed(KEY)
            stored.tokens = replace(stored.tokens, access_token="new-sign-in-token")
            stored.resource = "https://new.example/mcp"
            oauth._save(KEY, stored)  # noqa: SLF001
        return httpx.Response(401)

    async with httpx.AsyncClient(
        transport=httpx.MockTransport(answer), auth=oauth.auth(KEY)
    ) as client:
        with pytest.raises(SignInNeededError):
            await client.post(old, json={})
    assert len(seen) == 1
    assert all("new-sign-in-token" not in r.headers.get("authorization", "") for r in seen)
    # The new sign-in is not marked lost by the old server's answers.
    assert oauth.is_signed_in(KEY)


async def test_a_renewal_finishing_after_a_sign_out_does_not_bring_the_tokens_back(
    oauth: UpstreamOAuth,
    fixture: OAuthFixture,
    clock: Clock,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    await _sign_in(oauth, fixture)
    clock.offset = 7200  # the access token is due for renewal
    real_refresh = oauth_module.refresh

    async def signed_out_meanwhile(*args: Any, **kwargs: Any) -> Any:
        oauth.sign_out(KEY)
        return await real_refresh(*args, **kwargs)

    monkeypatch.setattr(oauth_module, "refresh", signed_out_meanwhile)
    with pytest.raises(SignInNeededError):
        await oauth.access_token(KEY)
    assert not oauth.is_signed_in(KEY)
    assert oauth.state(KEY).detail == "Signed out."
