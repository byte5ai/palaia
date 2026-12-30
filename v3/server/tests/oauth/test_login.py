"""The local owner account: password rules, CSRF, throttling, open redirects.

This is the only door into the authorization server in this SPEC (IdPs are
SPEC-204), so each of its defenses gets a test rather than a comment.
"""

from __future__ import annotations

import asyncio
import re
from pathlib import Path

import httpx
import pytest

from palaia_hub.oauth import LoginThrottle, OAuthError, OAuthStore, set_owner_password
from palaia_hub.oauth.login import (
    MAX_FAILED_ATTEMPTS,
    verify_owner_password,
)
from palaia_hub.oauth.pkce import challenge_for

from .harness import (
    CIMD_CLIENT_ID,
    CIMD_REDIRECT_URI,
    ISSUER,
    OWNER_PASSWORD,
    OWNER_USERNAME,
    Harness,
    build_harness,
)

BASE_URL = "https://testserver"
NOW = 1_800_000_000


def _http(harness: Harness) -> httpx.AsyncClient:
    return httpx.AsyncClient(
        transport=httpx.ASGITransport(app=harness.app),
        base_url=BASE_URL,
        follow_redirects=False,
    )


# ---------------------------------------------------------------- unit level


def test_the_password_has_a_length_floor(store: OAuthStore) -> None:
    with pytest.raises(OAuthError, match="12 characters"):
        set_owner_password(store, "owner", "short", now=NOW)


def test_setting_a_password_clears_existing_sessions(store: OAuthStore) -> None:
    set_owner_password(store, "owner", "a-long-enough-passphrase", now=NOW)
    session, _expiry = store.create_login_session("owner", now=NOW, ttl=3600)
    assert store.get_login_session(session, NOW) == "owner"

    set_owner_password(store, "owner", "a-different-long-passphrase", now=NOW + 1)

    assert store.get_login_session(session, NOW + 1) is None


def test_only_one_owner_account_can_exist(store: OAuthStore) -> None:
    set_owner_password(store, "first", "a-long-enough-passphrase", now=NOW)
    set_owner_password(store, "second", "another-long-passphrase", now=NOW + 1)

    owner = store.get_owner()
    assert owner is not None and owner[0] == "second"


def test_an_expired_session_is_not_accepted(store: OAuthStore) -> None:
    set_owner_password(store, "owner", "a-long-enough-passphrase", now=NOW)
    session, expiry = store.create_login_session("owner", now=NOW, ttl=60)

    assert store.get_login_session(session, expiry - 1) == "owner"
    assert store.get_login_session(session, expiry) is None


def test_a_wrong_username_and_a_wrong_password_fail_identically(
    store: OAuthStore,
) -> None:
    set_owner_password(store, "owner", "a-long-enough-passphrase", now=NOW)
    throttle = LoginThrottle()

    messages = []
    for username, password in (("nobody", "whatever"), ("owner", "wrong-password")):
        with pytest.raises(OAuthError) as excinfo:
            verify_owner_password(store, username, password, throttle=throttle)
        messages.append((excinfo.value.error, excinfo.value.description))

    assert messages[0] == messages[1]


def test_a_hub_with_no_owner_account_fails_the_same_way(store: OAuthStore) -> None:
    with pytest.raises(OAuthError) as excinfo:
        verify_owner_password(store, "owner", "anything", throttle=LoginThrottle())

    assert excinfo.value.error == "access_denied"


def test_repeated_failures_lock_the_account_then_release_it(store: OAuthStore) -> None:
    set_owner_password(store, "owner", "a-long-enough-passphrase", now=NOW)
    fake_time = [1000.0]
    throttle = LoginThrottle(max_failures=3, lockout_seconds=60, clock=lambda: fake_time[0])

    for _ in range(3):
        with pytest.raises(OAuthError):
            verify_owner_password(store, "owner", "wrong", throttle=throttle)

    # Locked: even the correct password is refused, with 429 rather than 401.
    with pytest.raises(OAuthError) as excinfo:
        verify_owner_password(store, "owner", OWNER_PASSWORD, throttle=throttle)
    assert excinfo.value.status_code == 429

    fake_time[0] += 61
    assert (
        verify_owner_password(store, "owner", "a-long-enough-passphrase", throttle=throttle)
        == "owner"
    )


def test_the_default_lockout_threshold_is_what_the_module_documents() -> None:
    assert LoginThrottle().max_failures == MAX_FAILED_ATTEMPTS


def test_a_successful_sign_in_clears_the_failure_counter(store: OAuthStore) -> None:
    set_owner_password(store, "owner", "a-long-enough-passphrase", now=NOW)
    throttle = LoginThrottle(max_failures=3, lockout_seconds=60)

    for _ in range(2):
        with pytest.raises(OAuthError):
            verify_owner_password(store, "owner", "wrong", throttle=throttle)
    verify_owner_password(store, "owner", "a-long-enough-passphrase", throttle=throttle)

    # Two more failures must not trip the (reset) counter.
    for _ in range(2):
        with pytest.raises(OAuthError) as excinfo:
            verify_owner_password(store, "owner", "wrong", throttle=throttle)
        assert excinfo.value.status_code == 401


# ---------------------------------------------------------------- HTTP level


@pytest.mark.anyio
async def test_a_post_without_the_csrf_token_is_refused(harness: Harness) -> None:
    async with harness.app.router.lifespan_context(harness.app):
        async with _http(harness) as http:
            await http.get("/oauth/login")
            response = await http.post(
                "/oauth/login",
                data={"username": OWNER_USERNAME, "password": OWNER_PASSWORD, "next": ""},
            )

    assert response.status_code == 401
    assert "expired" in response.text


@pytest.mark.anyio
async def test_a_post_with_a_forged_csrf_token_is_refused(harness: Harness) -> None:
    async with harness.app.router.lifespan_context(harness.app):
        async with _http(harness) as http:
            await http.get("/oauth/login")
            response = await http.post(
                "/oauth/login",
                data={
                    "username": OWNER_USERNAME,
                    "password": OWNER_PASSWORD,
                    "csrf_token": "attacker-chosen-value",
                    "next": "",
                },
            )

    assert response.status_code == 401
    assert "palaia_oauth_session" not in response.cookies


@pytest.mark.anyio
async def test_the_session_cookie_is_httponly_samesite_lax_and_secure(
    harness: Harness,
) -> None:
    async with harness.app.router.lifespan_context(harness.app):
        async with _http(harness) as http:
            await http.get("/oauth/login")
            response = await http.post(
                "/oauth/login",
                data={
                    "username": OWNER_USERNAME,
                    "password": OWNER_PASSWORD,
                    "csrf_token": http.cookies["palaia_oauth_login_csrf"],
                    "next": "",
                },
            )

    header = response.headers["set-cookie"]
    assert "palaia_oauth_session=" in header
    assert "HttpOnly" in header
    assert "SameSite=lax" in header.replace("samesite", "SameSite")
    assert "Secure" in header
    assert "Path=/" in header


@pytest.mark.anyio
async def test_the_cookie_is_not_marked_secure_on_a_plain_http_issuer(
    tmp_path: Path,
) -> None:
    """A localhost-only deployment would otherwise never receive its cookie."""
    from palaia_hub.config import OAuthSettings

    plain = build_harness(
        tmp_path,
        mode="locked",
        settings=OAuthSettings(
            enabled=True, issuer="http://127.0.0.1:8420", profiles=["alpha", "beta"]
        ),
    )
    try:
        async with plain.app.router.lifespan_context(plain.app):
            async with httpx.AsyncClient(
                transport=httpx.ASGITransport(app=plain.app),
                base_url="http://127.0.0.1:8420",
                follow_redirects=False,
            ) as http:
                await http.get("/oauth/login")
                response = await http.post(
                    "/oauth/login",
                    data={
                        "username": OWNER_USERNAME,
                        "password": OWNER_PASSWORD,
                        "csrf_token": http.cookies["palaia_oauth_login_csrf"],
                        "next": "",
                    },
                )
    finally:
        plain.store.close()

    assert response.status_code == 303
    assert "Secure" not in response.headers["set-cookie"]


@pytest.mark.anyio
async def test_cloud_mode_sign_in_on_the_private_dashboard_gets_a_cookie_it_can_keep(
    harness: Harness,
) -> None:
    """Issue #561: in Cloud mode the issuer is the public https address, but
    the owner signs in to the dashboard over the private network's plain
    http. A ``Secure`` cookie set over http is dropped by the browser, which
    made every dashboard sign-in loop back to the form. The flag now follows
    the request: plain http here, https (directly or as the proxy's
    ``X-Forwarded-Proto``) on the public side."""

    async def sign_in(base_url: str, headers: dict[str, str]) -> httpx.Response:
        async with httpx.AsyncClient(
            transport=httpx.ASGITransport(app=harness.app),
            base_url=base_url,
            headers=headers,
            follow_redirects=False,
        ) as http:
            await http.get("/oauth/login")
            return await http.post(
                "/oauth/login",
                data={
                    "username": OWNER_USERNAME,
                    "password": OWNER_PASSWORD,
                    "csrf_token": http.cookies["palaia_oauth_login_csrf"],
                    "next": "",
                },
            )

    async with harness.app.router.lifespan_context(harness.app):
        private = await sign_in("http://100.64.0.1:8420", {"x-forwarded-proto": "http"})
        # Behind the cloud entry the request reaches the hub over http with
        # `X-Forwarded-Proto: https`; the form's cookie is marked Secure.
        async with httpx.AsyncClient(
            transport=httpx.ASGITransport(app=harness.app), base_url="http://testserver"
        ) as http:
            public = await http.get("/oauth/login", headers={"x-forwarded-proto": "https"})

    assert ISSUER.startswith("https://")
    assert private.status_code == 303
    assert "palaia_oauth_session=" in private.headers["set-cookie"]
    assert "Secure" not in private.headers["set-cookie"]
    assert "palaia_oauth_login_csrf=" in public.headers["set-cookie"]
    assert "Secure" in public.headers["set-cookie"]


@pytest.mark.anyio
@pytest.mark.parametrize(
    "next_url",
    [
        "https://evil.test/steal",
        "//evil.test/steal",
        "///evil.test/steal",
        "/\\evil.test/steal",
        "/\t/evil.test/steal",
        "/api/health",
        "/oauth/logout",
    ],
)
async def test_an_unsafe_next_url_is_ignored(harness: Harness, next_url: str) -> None:
    """``next`` is attacker-controllable, so only /oauth/authorize is honored."""
    async with harness.app.router.lifespan_context(harness.app):
        async with _http(harness) as http:
            await http.get("/oauth/login")
            response = await http.post(
                "/oauth/login",
                data={
                    "username": OWNER_USERNAME,
                    "password": OWNER_PASSWORD,
                    "csrf_token": http.cookies["palaia_oauth_login_csrf"],
                    "next": next_url,
                },
            )

    assert response.status_code == 303
    assert response.headers["location"] == "/"


@pytest.mark.anyio
async def test_a_safe_next_url_carries_the_operator_back_to_authorize(
    harness: Harness,
) -> None:
    async with harness.app.router.lifespan_context(harness.app):
        async with _http(harness) as http:
            first = await http.get(
                "/oauth/authorize",
                params={
                    "response_type": "code",
                    "client_id": CIMD_CLIENT_ID,
                    "redirect_uri": CIMD_REDIRECT_URI,
                    "code_challenge": challenge_for("a" * 43),
                    "code_challenge_method": "S256",
                    "resource": harness.audience("alpha"),
                },
            )
            login_url = first.headers["location"]
            form = await http.get(login_url)
            assert form.status_code == 200
            next_value = httpx.URL(login_url).params["next"]
            response = await http.post(
                "/oauth/login",
                data={
                    "username": OWNER_USERNAME,
                    "password": OWNER_PASSWORD,
                    "csrf_token": http.cookies["palaia_oauth_login_csrf"],
                    "next": next_value,
                },
            )

    assert response.status_code == 303
    assert response.headers["location"].startswith("/oauth/authorize?")


@pytest.mark.anyio
async def test_signing_out_drops_the_session(harness: Harness) -> None:
    async with harness.app.router.lifespan_context(harness.app):
        async with _http(harness) as http:
            await http.get("/oauth/login")
            await http.post(
                "/oauth/login",
                data={
                    "username": OWNER_USERNAME,
                    "password": OWNER_PASSWORD,
                    "csrf_token": http.cookies["palaia_oauth_login_csrf"],
                    "next": "",
                },
            )
            session = http.cookies["palaia_oauth_session"]
            response = await http.post(
                "/oauth/logout",
                headers={"X-Palaia-CSRF": http.cookies["palaia_oauth_csrf"]},
            )

    assert response.status_code == 204
    assert harness.store.get_login_session(session, harness.clock()) is None


@pytest.mark.anyio
async def test_the_login_page_escapes_the_error_it_renders(harness: Harness) -> None:
    """The form re-renders operator-visible text; nothing may be injected."""
    async with harness.app.router.lifespan_context(harness.app):
        async with _http(harness) as http:
            response = await http.get("/oauth/login", params={"next": "<script>x</script>"})

    assert response.status_code == 200
    assert "<script>x</script>" not in response.text


@pytest.mark.anyio
async def test_signing_in_leaves_the_dashboard_a_readable_csrf_token(
    harness: Harness,
) -> None:
    """SPEC-401 deliverable #3: the session-lifetime half of the double-submit
    pair. Readable by script on purpose — the dashboard has to echo it in a
    header the hub then checks — and the session cookie next to it is not."""
    async with harness.app.router.lifespan_context(harness.app):
        async with _http(harness) as http:
            await http.get("/oauth/login")
            response = await http.post(
                "/oauth/login",
                data={
                    "username": OWNER_USERNAME,
                    "password": OWNER_PASSWORD,
                    "csrf_token": http.cookies["palaia_oauth_login_csrf"],
                    "next": "",
                },
            )

            assert response.status_code == 303
            csrf_header = next(
                value
                for _name, value in response.headers.multi_items()
                if _name.lower() == "set-cookie" and value.startswith("palaia_oauth_csrf=")
            )
            assert "HttpOnly" not in csrf_header
            assert "SameSite=lax" in csrf_header.replace("samesite", "SameSite")
            # And the token survives into the browser's jar, so the next
            # dashboard call can send it.
            assert http.cookies["palaia_oauth_csrf"]


@pytest.mark.anyio
async def test_signing_out_drops_both_cookies(harness: Harness) -> None:
    async with harness.app.router.lifespan_context(harness.app):
        async with _http(harness) as http:
            await http.get("/oauth/login")
            await http.post(
                "/oauth/login",
                data={
                    "username": OWNER_USERNAME,
                    "password": OWNER_PASSWORD,
                    "csrf_token": http.cookies["palaia_oauth_login_csrf"],
                    "next": "",
                },
            )
            response = await http.post(
                "/oauth/logout",
                headers={"X-Palaia-CSRF": http.cookies["palaia_oauth_csrf"]},
            )

    assert response.status_code == 204
    cleared = [
        value for name, value in response.headers.multi_items() if name.lower() == "set-cookie"
    ]
    assert any(value.startswith("palaia_oauth_session=") for value in cleared)
    assert any(value.startswith("palaia_oauth_csrf=") for value in cleared)


@pytest.mark.anyio
@pytest.mark.parametrize("next_url", ["/explorer", "/clients?vault=work", "/"])
async def test_a_dashboard_page_is_an_allowed_continuation(harness: Harness, next_url: str) -> None:
    """SPEC-401 deliverable #2: the dashboard's sign-in redirect has to be
    able to come back to the screen the operator was on — which is a page on
    this server, and still never an off-site URL or a backend path."""
    async with harness.app.router.lifespan_context(harness.app):
        async with _http(harness) as http:
            await http.get("/oauth/login")
            response = await http.post(
                "/oauth/login",
                data={
                    "username": OWNER_USERNAME,
                    "password": OWNER_PASSWORD,
                    "csrf_token": http.cookies["palaia_oauth_login_csrf"],
                    "next": next_url,
                },
            )

    assert response.status_code == 303
    assert response.headers["location"] == next_url


@pytest.mark.anyio
@pytest.mark.parametrize("with_owner", [True, False])
async def test_a_locked_name_is_told_to_wait_and_every_name_alike(
    tmp_path: Path, with_owner: bool
) -> None:
    """Issue #1370: the lock also refuses the right password, so the page says
    how long to wait. It says the same about a name that has no account, and
    on a palaia without any account, so it never tells whether a name exists."""
    harness = build_harness(tmp_path, with_owner=with_owner)

    async def attempt(http: httpx.AsyncClient, username: str, password: str) -> httpx.Response:
        await http.get("/oauth/login")
        return await http.post(
            "/oauth/login",
            data={
                "username": username,
                "password": password,
                "csrf_token": http.cookies.get("palaia_oauth_login_csrf") or "",
            },
            headers={"Accept-Language": "de"},
        )

    answers = {}
    for username in (OWNER_USERNAME, "nobody-by-this-name"):
        harness.server.throttle = LoginThrottle(clock=lambda: 1000.0)
        async with _http(harness) as http:
            for _ in range(MAX_FAILED_ATTEMPTS):
                verdict = await asyncio.to_thread(_refusal, harness, username)
                assert verdict == 401
            answers[username] = await attempt(http, username, OWNER_PASSWORD)
    for answer in answers.values():
        assert "Zu viele Versuche. Versuch es in 5 Minuten noch einmal." in answer.text
        assert "Prüf Benutzername und Passwort" not in answer.text
    known, unknown = answers.values()
    assert known.status_code == unknown.status_code
    harness.store.close()


def _refusal(harness: Harness, username: str) -> int:
    with pytest.raises(OAuthError) as excinfo:
        harness.server.sign_in(username, "wrong")
    return excinfo.value.status_code


async def _sign_in_with(http: httpx.AsyncClient, csrf: str) -> httpx.Response:
    return await http.post(
        "/oauth/login",
        data={"username": OWNER_USERNAME, "password": OWNER_PASSWORD, "csrf_token": csrf},
    )


@pytest.mark.anyio
async def test_a_sign_in_form_left_open_still_works(harness: Harness) -> None:
    """Issue #1444: the dashboard opens the form by itself when a session
    ends. Whoever comes back hours later, with the form in several tabs, signs
    in at the first try, in each of them."""
    async with harness.app.router.lifespan_context(harness.app):
        async with _http(harness) as http:
            first_form = await http.get("/oauth/login")
            csrf = http.cookies["palaia_oauth_login_csrf"]
            assert f'value="{csrf}"' in first_form.text
            # Browsers drop a cookie after its Max-Age, however long the page stays.
            max_age = re.search(r"Max-Age=(\d+)", first_form.headers["set-cookie"])
            assert max_age is not None and int(max_age[1]) >= 30 * 24 * 60 * 60
            await http.get("/oauth/login")

            assert (await _sign_in_with(http, csrf)).status_code == 303
            assert (await _sign_in_with(http, csrf)).status_code == 303


@pytest.mark.anyio
async def test_opening_the_form_leaves_a_live_session_its_token(harness: Harness) -> None:
    """Issue #1444: the form in one tab must not lock out the dashboard in another."""
    async with harness.app.router.lifespan_context(harness.app):
        async with _http(harness) as http:
            await http.get("/oauth/login")
            await _sign_in_with(http, http.cookies["palaia_oauth_login_csrf"])
            token = http.cookies["palaia_oauth_csrf"]
            await http.get("/oauth/login")
            assert http.cookies["palaia_oauth_csrf"] == token
