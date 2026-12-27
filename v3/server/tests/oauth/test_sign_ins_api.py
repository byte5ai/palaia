"""``/api/auth/sign-ins`` — which apps are signed in through the browser (#703).

The dashboard's connect panel says "Waiting for Claude Code …" until Claude
Code has signed in with the owner's account, then "Connected". An app that
signs in has no access key whose ``last_used_at`` could say so, so the panel
reads this list. What it must get right:

* an app appears only once it finished signing in — a consent clicked but a
  code never exchanged is not a connection;
* it names the app, the tool set it signed in for, and when;
* it disappears again once the sign-in is revoked or has run out, so the
  panel goes back to waiting instead of showing a stale "Connected";
* it is a dashboard route: without the owner's session it answers 401;
* the owner can sign an app out of one tool set (``POST …/revoke``), since
  the hub cannot see an app drop its sign-in.
"""

from __future__ import annotations

from datetime import UTC, datetime
from urllib.parse import urlsplit

import httpx
import pytest

from palaia_hub.admin_session import CSRF_HEADER
from palaia_hub.oauth.login import CSRF_COOKIE

from .harness import CIMD_CLIENT_ID, CIMD_REDIRECT_URI, Harness
from .test_flow_e2e import ScriptedClient, _client

SIGN_INS = "/api/auth/sign-ins"


async def _sign_in_app(scripted: ScriptedClient, profile: str) -> dict[str, object]:
    """The app's whole sign-in: consent clicked, code exchanged. Returns its tokens."""
    as_metadata = await scripted.authorization_server_metadata(scripted.harness.server.issuer)
    response = await scripted.authorize(
        as_metadata,
        client_id=CIMD_CLIENT_ID,
        redirect_uri=CIMD_REDIRECT_URI,
        resource=scripted.harness.resource_url(profile),
    )
    code = await scripted.code_from(response)
    return await scripted.exchange(
        as_metadata, code=code, client_id=CIMD_CLIENT_ID, redirect_uri=CIMD_REDIRECT_URI
    )


def _iso(epoch: int) -> str:
    return datetime.fromtimestamp(epoch, UTC).isoformat(timespec="seconds").replace("+00:00", "Z")


@pytest.mark.anyio
async def test_an_app_is_listed_once_it_finished_signing_in(harness: Harness) -> None:
    async with harness.app.router.lifespan_context(harness.app):
        scripted = await _client(harness)
        async with scripted.http:
            await scripted.sign_in()
            assert (await scripted.http.get(SIGN_INS)).json() == []

            # Allow clicked, but the app never exchanged its code: not signed in.
            as_metadata = await scripted.authorization_server_metadata(harness.server.issuer)
            clicked = await scripted.authorize(
                as_metadata,
                client_id=CIMD_CLIENT_ID,
                redirect_uri=CIMD_REDIRECT_URI,
                resource=harness.resource_url("alpha"),
            )
            await scripted.code_from(clicked)
            assert (await scripted.http.get(SIGN_INS)).json() == []

            harness.clock.advance(5)
            await _sign_in_app(scripted, "alpha")
            listed = await scripted.http.get(SIGN_INS)

    assert listed.status_code == 200
    assert listed.json() == [
        {
            "client_id": CIMD_CLIENT_ID,
            "client_name": "Test connector",
            "profile": "alpha",
            "signed_in_at": _iso(harness.clock()),
            # Issue #589: no request yet since it signed in.
            "last_used_at": None,
            "manages_palaia": False,
            "redirect_hosts": [urlsplit(CIMD_REDIRECT_URI).hostname],
        }
    ]


@pytest.mark.anyio
async def test_each_tool_set_an_app_signed_in_for_is_its_own_entry(harness: Harness) -> None:
    async with harness.app.router.lifespan_context(harness.app):
        scripted = await _client(harness)
        async with scripted.http:
            await scripted.sign_in()
            await _sign_in_app(scripted, "alpha")
            harness.clock.advance(60)
            await _sign_in_app(scripted, "beta")
            listed = (await scripted.http.get(SIGN_INS)).json()

    assert [(entry["profile"], entry["signed_in_at"]) for entry in listed] == [
        ("beta", _iso(harness.clock())),
        ("alpha", _iso(harness.clock() - 60)),
    ]


@pytest.mark.anyio
async def test_an_app_that_renewed_its_sign_in_stays_listed_from_when_it_signed_in(
    harness: Harness,
) -> None:
    # Claude Code renews its sign-in every few minutes; the panel must keep
    # saying "Connected", and "Signed in …" means the sign-in, not the renewal.
    async with harness.app.router.lifespan_context(harness.app):
        scripted = await _client(harness)
        async with scripted.http:
            await scripted.sign_in()
            tokens = await _sign_in_app(scripted, "alpha")
            signed_in_at = harness.clock()
            harness.clock.advance(600)
            renewed = await scripted.http.post(
                "/oauth/token",
                data={"grant_type": "refresh_token", "refresh_token": str(tokens["refresh_token"])},
            )
            assert renewed.status_code == 200, renewed.text
            listed = (await scripted.http.get(SIGN_INS)).json()

    assert [(entry["profile"], entry["signed_in_at"]) for entry in listed] == [
        ("alpha", _iso(signed_in_at))
    ]


@pytest.mark.anyio
async def test_a_revoked_sign_in_is_no_longer_listed(harness: Harness) -> None:
    async with harness.app.router.lifespan_context(harness.app):
        scripted = await _client(harness)
        async with scripted.http:
            await scripted.sign_in()
            tokens = await _sign_in_app(scripted, "alpha")
            assert len((await scripted.http.get(SIGN_INS)).json()) == 1

            revoked = await scripted.http.post(
                "/oauth/revoke",
                data={"token": str(tokens["refresh_token"]), "client_id": CIMD_CLIENT_ID},
            )
            assert revoked.status_code == 200, revoked.text
            listed = (await scripted.http.get(SIGN_INS)).json()

    assert listed == []


@pytest.mark.anyio
async def test_a_sign_in_that_ran_out_is_no_longer_listed(harness: Harness) -> None:
    async with harness.app.router.lifespan_context(harness.app):
        scripted = await _client(harness)
        async with scripted.http:
            await scripted.sign_in()
            await _sign_in_app(scripted, "alpha")
            harness.clock.advance(harness.server.settings.refresh_token_ttl + 1)
            # The owner's dashboard session is older than that too: sign in again.
            await scripted.sign_in()
            listed = (await scripted.http.get(SIGN_INS)).json()

    assert listed == []


@pytest.mark.anyio
async def test_it_is_a_dashboard_route_behind_the_owners_session(harness: Harness) -> None:
    async with harness.app.router.lifespan_context(harness.app):
        async with httpx.AsyncClient(
            transport=httpx.ASGITransport(app=harness.app), base_url="https://testserver"
        ) as anonymous:
            response = await anonymous.get(SIGN_INS)

    assert response.status_code == 401


SIGN_OUT = "/api/auth/sign-ins/revoke"


def _csrf(scripted: ScriptedClient) -> dict[str, str]:
    """The dashboard's double-submit header for a change (admin_session)."""
    return {CSRF_HEADER: scripted.http.cookies[CSRF_COOKIE]}


@pytest.mark.anyio
async def test_signing_an_app_out_of_a_tool_set_ends_only_that_sign_in(harness: Harness) -> None:
    # The connect panel's "Sign out": the hub cannot see Claude Code drop its
    # sign-in, so the owner takes it back here. Only that app's sign-in for
    # that tool set goes; it can no longer renew it.
    async with harness.app.router.lifespan_context(harness.app):
        scripted = await _client(harness)
        async with scripted.http:
            await scripted.sign_in()
            alpha = await _sign_in_app(scripted, "alpha")
            await _sign_in_app(scripted, "beta")

            response = await scripted.http.post(
                SIGN_OUT,
                json={"client_id": CIMD_CLIENT_ID, "profile": "alpha"},
                headers=_csrf(scripted),
            )
            listed = (await scripted.http.get(SIGN_INS)).json()
            renewed = await scripted.http.post(
                "/oauth/token",
                data={"grant_type": "refresh_token", "refresh_token": str(alpha["refresh_token"])},
            )

    assert response.status_code == 200, response.text
    assert response.json() == {"revoked": 1}
    assert [entry["profile"] for entry in listed] == ["beta"]
    assert renewed.status_code == 400
    assert renewed.json()["error"] == "invalid_grant"


@pytest.mark.anyio
async def test_signing_out_another_app_or_an_unknown_tool_set_changes_nothing(
    harness: Harness,
) -> None:
    async with harness.app.router.lifespan_context(harness.app):
        scripted = await _client(harness)
        async with scripted.http:
            await scripted.sign_in()
            await _sign_in_app(scripted, "alpha")
            other_app = await scripted.http.post(
                SIGN_OUT,
                json={"client_id": "https://example.com/other-app", "profile": "alpha"},
                headers=_csrf(scripted),
            )
            unknown_set = await scripted.http.post(
                SIGN_OUT,
                json={"client_id": CIMD_CLIENT_ID, "profile": "no-such-set"},
                headers=_csrf(scripted),
            )
            listed = (await scripted.http.get(SIGN_INS)).json()

    assert other_app.json() == {"revoked": 0}
    assert unknown_set.json() == {"revoked": 0}
    assert [entry["profile"] for entry in listed] == ["alpha"]


@pytest.mark.anyio
async def test_signing_out_needs_the_owners_session_and_its_csrf_token(harness: Harness) -> None:
    async with harness.app.router.lifespan_context(harness.app):
        async with httpx.AsyncClient(
            transport=httpx.ASGITransport(app=harness.app), base_url="https://testserver"
        ) as anonymous:
            no_session = await anonymous.post(
                SIGN_OUT, json={"client_id": CIMD_CLIENT_ID, "profile": "alpha"}
            )
        scripted = await _client(harness)
        async with scripted.http:
            await scripted.sign_in()
            await _sign_in_app(scripted, "alpha")
            no_csrf = await scripted.http.post(
                SIGN_OUT, json={"client_id": CIMD_CLIENT_ID, "profile": "alpha"}
            )
            listed = (await scripted.http.get(SIGN_INS)).json()

    assert no_session.status_code == 401
    assert no_csrf.status_code == 403
    assert [entry["profile"] for entry in listed] == ["alpha"]
