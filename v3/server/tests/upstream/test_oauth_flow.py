"""SPEC-706 against a fixture authorization server and the MCP server it
protects (``oauth_fixture.py``): discovery, registration, PKCE, ``resource``,
``iss``, refresh, a revoked sign-in, step-up and the pasted address.

The fixture is strict where the MCP authorization spec is: it refuses an
authorization request without ``S256`` or without the right ``resource`` and
a token request whose verifier, redirect address or ``resource`` does not
match. A sign-in that succeeds against it therefore proves palaia sent them.
"""

from __future__ import annotations

import asyncio
import base64
import logging
import sqlite3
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
    CALLBACK_PATH,
    FLOW_TTL_SECONDS,
    LOOPBACK_REDIRECT_URI,
    PUBLIC_RETURN_PATH,
    UNUSED_CLIENT_SECONDS,
    Confirmed,
    SignInChangedError,
    SignInNeededError,
    SignInUnavailableError,
    UnknownSignInError,
    UpstreamOAuth,
    https_origin,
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
#: Where the owner has the dashboard open, and the hub's public address.
DASHBOARD = "https://hub.example"
PUBLIC = "https://public.example"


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
    assert options.return_via == "paste"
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
        await oauth.complete_callback([("state", "made-up"), ("code", "x")])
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
        await oauth.complete_callback(list(query_of(landing).items()))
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
    oauth: UpstreamOAuth, fixture: OAuthFixture
) -> None:
    started = await oauth.start(KEY, fixture.mcp_url, scopes=[READ_SCOPE], dashboard=DASHBOARD)
    redirect = "https://hub.example/api/gateway/upstream-oauth/callback"
    assert started.redirect_uri == redirect
    assert started.return_via == "dashboard"
    assert fixture.registrations[0]["redirect_uris"] == [redirect]
    assert fixture.registrations[0]["application_type"] == "web"
    landing = await fixture.browser(started.authorization_url)
    assert await oauth.complete_callback(list(query_of(landing).items())) == KEY


@pytest.mark.parametrize(
    ("address", "origin"),
    [
        ("https://hub.tail1234.ts.net", "https://hub.tail1234.ts.net"),
        ("https://Hub.example:8443/", "https://hub.example:8443"),
        ("https://hub.example:443", "https://hub.example"),
        ("https://[fd00::1]:8443", "https://[fd00::1]:8443"),
        ("http://hub", None),
        ("null", None),
        ("https://hub.example/palaia", None),
        ("https://user@hub.example", None),
        ("https://hub.example:port", None),
        ("", None),
        (None, None),
    ],
)
def test_only_a_plain_https_address_takes_the_return(
    address: str | None, origin: str | None
) -> None:
    assert https_origin(address) == origin


def _public(store: SecretStore, clock: Clock) -> UpstreamOAuth:
    return UpstreamOAuth(store, public_base=lambda: PUBLIC, clock=clock)


async def test_the_dashboards_address_goes_before_the_public_one(
    secret_store: SecretStore, fixture: OAuthFixture, clock: Clock
) -> None:
    oauth = _public(secret_store, clock)
    over_https = await oauth.options(KEY, fixture.mcp_url, dashboard=DASHBOARD)
    assert (over_https.return_via, over_https.redirect_uri) == (
        "dashboard",
        DASHBOARD + CALLBACK_PATH,
    )
    over_http = await oauth.options(KEY, fixture.mcp_url, dashboard="http://hub")
    assert (over_http.return_via, over_http.redirect_uri) == ("public", PUBLIC + PUBLIC_RETURN_PATH)


async def test_a_service_that_registers_nothing_right_now_does_not_mean_pasting(
    secret_store: SecretStore, fixture: OAuthFixture, clock: Clock
) -> None:
    fixture.loopback_only = True
    fixture.refuses_with = 503
    with pytest.raises(OAuthError):
        await _public(secret_store, clock).start(KEY, fixture.mcp_url, scopes=[READ_SCOPE])
    assert len(fixture.registrations) == 1


@pytest.mark.parametrize("status", [400, 401, 500])
async def test_a_server_that_refuses_https_addresses_gets_the_pasted_one(
    secret_store: SecretStore, fixture: OAuthFixture, clock: Clock, status: int
) -> None:
    fixture.loopback_only = True
    fixture.refuses_with = status
    oauth = _public(secret_store, clock)
    started = await oauth.start(KEY, fixture.mcp_url, scopes=[READ_SCOPE], dashboard=DASHBOARD)
    assert started.return_via == "paste"
    assert started.redirect_uri == LOOPBACK_REDIRECT_URI
    landing = await fixture.browser(started.authorization_url)
    assert await oauth.complete_pasted(KEY, landing) == KEY


async def test_the_owner_can_ask_for_the_pasted_address(
    secret_store: SecretStore, fixture: OAuthFixture, clock: Clock
) -> None:
    oauth = _public(secret_store, clock)
    await oauth.start(KEY, fixture.mcp_url, scopes=[READ_SCOPE], dashboard=DASHBOARD)
    started = await oauth.start(
        KEY, fixture.mcp_url, scopes=[READ_SCOPE], dashboard=DASHBOARD, paste=True
    )
    assert started.return_via == "paste"
    landing = await fixture.browser(started.authorization_url)
    assert await oauth.complete_pasted(KEY, landing) == KEY


async def test_a_client_registered_by_hand_keeps_its_return_address(
    secret_store: SecretStore, fixture: OAuthFixture, clock: Clock
) -> None:
    """Registered for the pasted address before the hub had a better one:
    the authorization server accepts no other."""
    fixture.clients["owner-client"] = [LOOPBACK_REDIRECT_URI]
    await UpstreamOAuth(secret_store, clock=clock).set_client(
        KEY, fixture.mcp_url, client_id="owner-client", client_secret=None
    )
    oauth = _public(secret_store, clock)
    options = await oauth.options(KEY, fixture.mcp_url, dashboard=DASHBOARD)
    assert options.redirect_uri == LOOPBACK_REDIRECT_URI
    started = await oauth.start(KEY, fixture.mcp_url, scopes=[READ_SCOPE], dashboard=DASHBOARD)
    assert started.return_via == "paste"
    landing = await fixture.browser(started.authorization_url)
    assert await oauth.complete_pasted(KEY, landing) == KEY


async def test_an_unfinished_new_sign_in_leaves_the_current_one_renewable(
    secret_store: SecretStore, fixture: OAuthFixture, clock: Clock
) -> None:
    """The new sign-in returns elsewhere, so it has a client of its own; the
    refresh token still belongs to the earlier client."""
    await _sign_in(UpstreamOAuth(secret_store, clock=clock), fixture)
    oauth = _public(secret_store, clock)
    started = await oauth.start(KEY, fixture.mcp_url, scopes=[READ_SCOPE])
    assert started.return_via == "public"
    assert len(fixture.registrations) == 2
    # Starting again uses the client the unfinished one registered, but not
    # for ever: the service may have dropped it.
    await oauth.start(KEY, fixture.mcp_url, scopes=[READ_SCOPE])
    assert len(fixture.registrations) == 2
    clock.offset = UNUSED_CLIENT_SECONDS
    await oauth.start(KEY, fixture.mcp_url, scopes=[READ_SCOPE])
    assert len(fixture.registrations) == 3
    clock.offset = 7200
    assert await oauth.access_token(KEY) in fixture.access
    # Once finished, renewals use the new client.
    again = await oauth.start(KEY, fixture.mcp_url, scopes=[READ_SCOPE])
    oauth.hold_answer(list(query_of(await fixture.browser(again.authorization_url)).items()))
    assert await oauth.complete_returned(KEY) is True
    clock.offset = 14400
    assert await oauth.access_token(KEY) in fixture.access


async def test_the_public_address_keeps_only_the_first_answer_of_its_own_sign_ins(
    secret_store: SecretStore, fixture: OAuthFixture, clock: Clock
) -> None:
    oauth = _public(secret_store, clock)
    started = await oauth.start(KEY, fixture.mcp_url, scopes=[READ_SCOPE])
    pairs = list(query_of(await fixture.browser(started.authorization_url)).items())
    state = dict(pairs)["state"]
    assert await oauth.complete_returned(KEY) is False
    oauth.hold_answer(pairs)
    oauth.hold_answer(pairs)  # the page was reloaded
    # The service's page opened a second time: still "go back to palaia".
    oauth.hold_answer([("state", state), ("code", "another")])
    # The dashboard's callback leaves it alone.
    with pytest.raises(UnknownSignInError):
        await oauth.complete_callback(pairs)
    assert await oauth.complete_returned(KEY) is True

    # A sign-in that returns to the dashboard takes no answer there.
    other = await oauth.start(KEY, fixture.mcp_url, scopes=[READ_SCOPE], dashboard=DASHBOARD)
    answer = list(query_of(await fixture.browser(other.authorization_url)).items())
    with pytest.raises(UnknownSignInError):
        oauth.hold_answer(answer)
    assert await oauth.complete_callback(answer) == KEY


async def test_every_dashboard_waiting_hears_that_the_sign_in_is_complete(
    secret_store: SecretStore, fixture: OAuthFixture, clock: Clock
) -> None:
    oauth = _public(secret_store, clock)
    first = await oauth.start(KEY, fixture.mcp_url, scopes=[READ_SCOPE])
    second = await oauth.start(KEY, fixture.mcp_url, scopes=[READ_SCOPE])
    oauth.hold_answer(list(query_of(await fixture.browser(second.authorization_url)).items()))
    assert await oauth.complete_returned(KEY, second.expires_at) is True
    # Its answer got lost, and another dashboard waited for the one before.
    assert await oauth.complete_returned(KEY, second.expires_at) is True
    assert await oauth.complete_returned(KEY, first.expires_at) is True

    # One started later (more access, say) is not complete because of it.
    later = await oauth.start(KEY, fixture.mcp_url, scopes=[READ_SCOPE])
    assert await oauth.complete_returned(KEY, later.expires_at) is False
    # Nothing is complete any more once the owner signed out.
    oauth.sign_out(KEY)
    with pytest.raises(UnknownSignInError):
        await oauth.complete_returned(KEY, second.expires_at)


async def test_a_dashboard_hears_that_the_owner_declined_or_time_ran_out(
    secret_store: SecretStore, fixture: OAuthFixture, clock: Clock
) -> None:
    oauth = _public(secret_store, clock)

    async def start() -> tuple[float, dict[str, str]]:
        started = await oauth.start(KEY, fixture.mcp_url, scopes=[READ_SCOPE], dashboard=DASHBOARD)
        assert started.return_via == "dashboard"
        return started.expires_at, query_of(started.authorization_url)

    expires_at, asked = await start()
    assert await oauth.complete_returned(KEY, expires_at) is False
    declined = {"error": "access_denied", "state": asked["state"], "iss": fixture.issuer}
    with pytest.raises(OAuthError) as refused:
        await oauth.complete_callback(list(declined.items()))
    for _dashboard in range(2):
        with pytest.raises(OAuthError) as heard:
            await oauth.complete_returned(KEY, expires_at)
        assert str(heard.value) == str(refused.value)

    expires_at, _asked = await start()
    clock.offset = FLOW_TTL_SECONDS + 1
    with pytest.raises(UnknownSignInError):
        await oauth.complete_returned(KEY, expires_at)


async def test_a_dashboard_keeps_waiting_while_the_answer_is_checked(
    secret_store: SecretStore, fixture: OAuthFixture, clock: Clock
) -> None:
    oauth = _public(secret_store, clock)
    started = await oauth.start(KEY, fixture.mcp_url, scopes=[READ_SCOPE], dashboard=DASHBOARD)
    answer = list(query_of(await fixture.browser(started.authorization_url)).items())
    fixture.token_delay = 0.3
    checking = asyncio.create_task(oauth.complete_callback(answer))
    await asyncio.sleep(0.05)
    assert await oauth.complete_returned(KEY, started.expires_at) is False
    await checking
    assert await oauth.complete_returned(KEY, started.expires_at) is True


async def test_a_client_can_be_registered_with_the_pasted_address(
    secret_store: SecretStore, fixture: OAuthFixture, clock: Clock
) -> None:
    fixture.clients["owner-client"] = [LOOPBACK_REDIRECT_URI]
    oauth = _public(secret_store, clock)
    await oauth.set_client(
        KEY,
        fixture.mcp_url,
        client_id="owner-client",
        client_secret=None,
        dashboard=DASHBOARD,
        paste=True,
    )
    started = await oauth.start(KEY, fixture.mcp_url, scopes=[READ_SCOPE], dashboard=DASHBOARD)
    landing = await fixture.browser(started.authorization_url)
    assert await oauth.complete_pasted(KEY, landing) == KEY


async def test_an_answer_at_the_public_address_expires_with_its_sign_in(
    secret_store: SecretStore, fixture: OAuthFixture, clock: Clock
) -> None:
    oauth = _public(secret_store, clock)
    started = await oauth.start(KEY, fixture.mcp_url, scopes=[READ_SCOPE])
    pairs = list(query_of(await fixture.browser(started.authorization_url)).items())
    oauth.hold_answer(pairs)
    clock.offset = FLOW_TTL_SECONDS + 1
    with pytest.raises(UnknownSignInError):
        oauth.hold_answer(pairs)
    with pytest.raises(UnknownSignInError):
        await oauth.complete_returned(KEY)
    assert fixture.token_requests == []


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


# ------------------------------------------------- issue #1044 (rc17 review)


async def test_a_client_or_sign_in_for_another_issuer_than_confirmed_keeps_and_sends_nothing(
    oauth: UpstreamOAuth, fixture: OAuthFixture, secret_store: SecretStore
) -> None:
    """The dashboard showed one issuer; discovery at save or start now names
    another. Its client secret must not be kept for, or sent to, that one."""
    fixture.clients["owner-client"] = [LOOPBACK_REDIRECT_URI]
    fixture.confidential["owner-client"] = "owner-secret"
    elsewhere = Confirmed(issuer="https://shown.example", resource=fixture.mcp_url)
    with pytest.raises(SignInChangedError, match="check the sign-in again"):
        await oauth.set_client(
            KEY,
            fixture.mcp_url,
            client_id="owner-client",
            client_secret="owner-secret",
            confirmed=elsewhere,
        )
    assert secret_store.oauth_issuers(KEY, "client") == []

    other_resource = Confirmed(issuer=fixture.issuer, resource=fixture.mcp_url + "/other")
    with pytest.raises(SignInChangedError):
        await oauth.start(KEY, fixture.mcp_url, scopes=[READ_SCOPE], confirmed=other_resource)
    assert fixture.registrations == []
    assert fixture.authorize_requests == []
    assert secret_store.oauth_issuers(KEY, "client") == []

    # What the owner saw is what is used.
    seen = Confirmed(issuer=fixture.issuer, resource=fixture.mcp_url)
    await oauth.set_client(
        KEY, fixture.mcp_url, client_id="owner-client", client_secret="owner-secret", confirmed=seen
    )
    started = await oauth.start(KEY, fixture.mcp_url, scopes=[READ_SCOPE], confirmed=seen)
    landing = await fixture.browser(started.authorization_url)
    assert await oauth.complete_pasted(KEY, landing) == KEY


def _ends_sign_ins(oauth: UpstreamOAuth, how: str, fixture: OAuthFixture) -> Any:
    if how == "sign_out":
        return oauth.sign_out(KEY)
    if how == "remove_clients":
        return oauth.remove_clients(KEY)
    return oauth.address_changed(KEY)


@pytest.mark.parametrize("how", ["sign_out", "remove_clients", "address_changed"])
async def test_ending_a_sign_in_ends_the_one_pending_and_the_one_finishing(
    oauth: UpstreamOAuth,
    fixture: OAuthFixture,
    monkeypatch: pytest.MonkeyPatch,
    how: str,
) -> None:
    started = await oauth.start(KEY, fixture.mcp_url, scopes=[READ_SCOPE])
    landing = await fixture.browser(started.authorization_url)
    _ends_sign_ins(oauth, how, fixture)
    with pytest.raises(UnknownSignInError):
        await oauth.complete_pasted(KEY, landing)
    assert not oauth.is_signed_in(KEY)

    # The same while its code exchange is under way.
    started = await oauth.start(KEY, fixture.mcp_url, scopes=[READ_SCOPE])
    landing = await fixture.browser(started.authorization_url)
    real_exchange = oauth_module.exchange_code

    async def ended_meanwhile(*args: Any, **kwargs: Any) -> Any:
        tokens = await real_exchange(*args, **kwargs)
        _ends_sign_ins(oauth, how, fixture)
        return tokens

    monkeypatch.setattr(oauth_module, "exchange_code", ended_meanwhile)
    with pytest.raises(UnknownSignInError, match="ended while it finished"):
        await oauth.complete_pasted(KEY, landing)
    assert not oauth.is_signed_in(KEY)


async def test_a_new_client_ends_the_sign_ins_started_with_the_old_one(
    oauth: UpstreamOAuth, fixture: OAuthFixture
) -> None:
    started = await oauth.start(KEY, fixture.mcp_url, scopes=[READ_SCOPE])
    landing = await fixture.browser(started.authorization_url)
    fixture.clients["owner-client"] = [LOOPBACK_REDIRECT_URI]
    await oauth.set_client(KEY, fixture.mcp_url, client_id="owner-client", client_secret=None)
    with pytest.raises(UnknownSignInError):
        await oauth.complete_pasted(KEY, landing)
    assert fixture.token_requests == []


async def test_requests_waiting_for_a_renewal_share_it_and_its_failure(
    oauth: UpstreamOAuth, fixture: OAuthFixture, clock: Clock
) -> None:
    await _sign_in(oauth, fixture)
    clock.offset = 7200
    fixture.refresh_answer = (503, {"error": "temporarily_unavailable"})
    results = await asyncio.gather(
        *(oauth.access_token(KEY) for _ in range(5)), return_exceptions=True
    )
    assert all(isinstance(r, SignInUnavailableError) for r in results), results
    refreshes = [r for r in fixture.token_requests if r["grant_type"] == "refresh_token"]
    assert len(refreshes) == 1
    assert oauth.is_signed_in(KEY)  # an unreachable server keeps the sign-in

    fixture.refresh_answer = None
    tokens = await asyncio.gather(*(oauth.access_token(KEY) for _ in range(5)))
    assert len(set(tokens)) == 1
    refreshes = [r for r in fixture.token_requests if r["grant_type"] == "refresh_token"]
    assert len(refreshes) == 2


async def test_the_renewal_deadline_counts_from_when_a_request_begins_to_wait(
    oauth: UpstreamOAuth,
    fixture: OAuthFixture,
    clock: Clock,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """A token address that hangs: every waiting request gives up within its
    own deadline, not one deadline after another."""
    await _sign_in(oauth, fixture)
    clock.offset = 7200
    monkeypatch.setattr(oauth_module, "RENEWAL_DEADLINE", 0.5)
    fixture.token_delay = 3.0
    began = time.monotonic()
    results = await asyncio.gather(
        *(oauth.access_token(KEY) for _ in range(4)), return_exceptions=True
    )
    assert time.monotonic() - began < 1.5
    assert all(isinstance(r, SignInUnavailableError) for r in results), results
    refreshes = [r for r in fixture.token_requests if r["grant_type"] == "refresh_token"]
    assert len(refreshes) == 1


async def test_a_short_lived_token_without_a_refresh_token_is_used_until_it_expires(
    oauth: UpstreamOAuth, fixture: OAuthFixture, clock: Clock
) -> None:
    fixture.issue_refresh = False
    fixture.expires_in = 30
    await _sign_in(oauth, fixture)
    [sent] = await _sent_with_sign_in(oauth, fixture.mcp_url)
    assert sent.headers["authorization"].startswith("Bearer ")
    assert oauth.is_signed_in(KEY)
    clock.offset = 31
    with pytest.raises(SignInNeededError):
        await oauth.access_token(KEY)
    assert oauth.state(KEY).state == "sign_in_needed"


async def test_a_failed_new_sign_in_keeps_the_one_that_worked(
    oauth: UpstreamOAuth, fixture: OAuthFixture, secret_store: SecretStore
) -> None:
    await _sign_in(oauth, fixture)
    before = oauth._load(KEY)  # noqa: SLF001
    assert before is not None
    # The disk refuses the next write of tokens, after the delete has run.
    secret_store._conn.execute(  # noqa: SLF001 - a write failure is what is tested
        "CREATE TRIGGER fail_tokens BEFORE INSERT ON upstream_oauth "
        "WHEN NEW.record = 'tokens' BEGIN SELECT RAISE(ABORT, 'disk full'); END"
    )
    with pytest.raises(sqlite3.Error):
        await _sign_in(oauth, fixture)
    after = oauth._load(KEY)  # noqa: SLF001
    assert after is not None
    assert after.tokens.access_token == before.tokens.access_token


@pytest.mark.parametrize("repeated", ["code", "iss", "state"])
async def test_an_answer_with_a_repeated_value_uses_its_state_up(
    oauth: UpstreamOAuth, fixture: OAuthFixture, repeated: str
) -> None:
    started = await oauth.start(KEY, fixture.mcp_url, scopes=[READ_SCOPE])
    landing = await fixture.browser(started.authorization_url)
    params = query_of(landing)
    with pytest.raises(AuthorizationResponseError, match="twice"):
        await oauth.complete_pasted(KEY, f"{landing}&{repeated}={params[repeated]}x")
    with pytest.raises(UnknownSignInError):
        await oauth.complete_pasted(KEY, landing)
    assert fixture.token_requests == []


async def test_a_callback_with_a_repeated_value_uses_its_state_up(
    oauth: UpstreamOAuth, fixture: OAuthFixture
) -> None:
    started = await oauth.start(KEY, fixture.mcp_url, scopes=[READ_SCOPE], dashboard=DASHBOARD)
    pairs = list(query_of(await fixture.browser(started.authorization_url)).items())
    with pytest.raises(AuthorizationResponseError, match="twice"):
        await oauth.complete_callback([*pairs, ("code", "another")])
    with pytest.raises(UnknownSignInError):
        await oauth.complete_callback(pairs)
    assert fixture.token_requests == []


async def test_a_refused_renewal_shows_and_logs_no_text_of_the_server(
    oauth: UpstreamOAuth,
    fixture: OAuthFixture,
    clock: Clock,
    caplog: pytest.LogCaptureFixture,
) -> None:
    """A provider may reflect what palaia sent in its ``error``: only a
    known OAuth error code is repeated, anything else becomes the status."""
    caplog.set_level(logging.DEBUG)
    await _sign_in(oauth, fixture)
    clock.offset = 7200
    reflected = "reflected-value-4711"
    fixture.refresh_answer = (400, {"error": reflected, "error_description": reflected})
    with pytest.raises(SignInNeededError) as caught:
        await oauth.access_token(KEY)
    state = oauth.state(KEY)
    assert state.state == "sign_in_needed"
    assert "(400)" in state.detail
    for text in (str(caught.value), state.detail, caplog.text):
        assert reflected not in text

    await _sign_in(oauth, fixture)
    clock.offset = 14400
    fixture.refresh_answer = (400, {"error": "invalid_grant"})
    with pytest.raises(SignInNeededError, match="invalid_grant"):
        await oauth.access_token(KEY)


async def test_client_secret_basic_form_encodes_the_client_id_and_secret(
    oauth: UpstreamOAuth, fixture: OAuthFixture
) -> None:
    """RFC 6749 section 2.3.1: a client ID with a colon stays one value."""
    client_id, secret = "palaia:hub one", "p@ss:word+&%"
    fixture.clients[client_id] = [LOOPBACK_REDIRECT_URI]
    fixture.confidential[client_id] = secret
    await oauth.set_client(KEY, fixture.mcp_url, client_id=client_id, client_secret=secret)
    await _sign_in(oauth, fixture)
    assert oauth.state(KEY).state == "signed_in"
    header = fixture.token_auth_headers[0]
    assert header is not None
    assert base64.b64decode(header[6:]).decode() == "palaia%3Ahub+one:p%40ss%3Aword%2B%26%25"


async def test_insufficient_scope_on_the_retry_after_a_renewal_asks_the_owner(
    oauth: UpstreamOAuth, fixture: OAuthFixture
) -> None:
    await _sign_in(oauth, fixture, scopes=[READ_SCOPE])
    fixture.expire_access_tokens()  # the server refuses the token: 401, renewal, retry
    call = {
        "jsonrpc": "2.0",
        "id": 2,
        "method": "tools/call",
        "params": {"name": "write_note", "arguments": {"text": "hi"}},
    }
    async with httpx.AsyncClient(auth=oauth.auth(KEY)) as client:
        answer = await client.post(fixture.mcp_url, json=call)
    assert answer.status_code == 403
    refreshes = [r for r in fixture.token_requests if r["grant_type"] == "refresh_token"]
    assert len(refreshes) == 1
    state = oauth.state(KEY)
    assert state.state == "step_up_needed"
    assert state.step_up_scopes == (WRITE_SCOPE,)


# ------------------------------------------------- issue #1091 (rc18 review)


async def test_a_renewal_scheduled_before_a_sign_out_renews_nothing(
    oauth: UpstreamOAuth, fixture: OAuthFixture, clock: Clock
) -> None:
    """The sign-out comes after the renewal was scheduled with the old
    tokens but before it runs: the old sign-in is neither renewed nor
    stored again."""
    await _sign_in(oauth, fixture)
    clock.offset = 7200  # the access token is due for renewal
    waiting = asyncio.create_task(oauth.access_token(KEY))
    await asyncio.sleep(0)  # the renewal is scheduled, not run yet
    oauth.sign_out(KEY)
    with pytest.raises(SignInNeededError):
        await waiting
    assert [r for r in fixture.token_requests if r["grant_type"] == "refresh_token"] == []
    assert not oauth.is_signed_in(KEY)
    assert oauth.state(KEY).detail == "Signed out."


@pytest.mark.parametrize("step", ["discover", "register_client"])
@pytest.mark.parametrize("how", ["sign_out", "remove_clients", "address_changed"])
async def test_ending_a_sign_in_while_it_starts_keeps_nothing_of_it(
    oauth: UpstreamOAuth,
    fixture: OAuthFixture,
    secret_store: SecretStore,
    monkeypatch: pytest.MonkeyPatch,
    step: str,
    how: str,
) -> None:
    """A sign-out (or new client, or changed address) during discovery or
    client registration: the sign-in that was starting keeps no client and
    can not finish afterwards."""
    real = getattr(oauth_module, step)

    async def ended_meanwhile(*args: Any, **kwargs: Any) -> Any:
        result = await real(*args, **kwargs)
        _ends_sign_ins(oauth, how, fixture)
        return result

    monkeypatch.setattr(oauth_module, step, ended_meanwhile)
    with pytest.raises(UnknownSignInError, match="ended while it started"):
        await oauth.start(KEY, fixture.mcp_url, scopes=[READ_SCOPE])
    assert secret_store.oauth_issuers(KEY, "client") == []
    assert fixture.authorize_requests == []
    assert not oauth.is_signed_in(KEY)
