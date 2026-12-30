"""Issue #1444: one browser opens palaia over https and over http by one name."""

from __future__ import annotations

from http.cookies import SimpleCookie

import httpx
import pytest

from palaia_hub.oauth.login import CSRF_HEADER, MAX_FAILED_ATTEMPTS, set_owner_password
from palaia_hub.security.cookie_names import _outgoing

from .conftest import NOW, OWNER, PASSWORD, Hub

HOST = "palaia.tail1234.ts.net"


class Browser:
    """One cookie jar with the browsers' rules for ``Secure`` cookies: http
    neither gets them nor replaces or deletes them."""

    def __init__(self, app: object, address: str = "192.0.2.1") -> None:
        self.app = app
        self.address = address
        self.jar: dict[str, tuple[str, bool]] = {}

    async def send(self, scheme: str, method: str, path: str, **kwargs: object) -> httpx.Response:
        https = scheme == "https"
        headers = dict(kwargs.pop("headers", {}))  # type: ignore[call-overload]
        headers["cookie"] = "; ".join(
            f"{name}={value}" for name, (value, secure) in self.jar.items() if https or not secure
        )
        async with httpx.AsyncClient(
            transport=httpx.ASGITransport(app=self.app, client=(self.address, 1)),  # type: ignore[arg-type]
            base_url=f"{scheme}://{HOST}",
        ) as client:
            response = await client.request(method, path, headers=headers, **kwargs)  # type: ignore[arg-type]
        for header in response.headers.get_list("set-cookie"):
            for name, morsel in SimpleCookie(header).items():
                secure = bool(morsel["secure"])
                if not https and (secure or self.jar.get(name, ("", False))[1]):
                    continue
                if morsel["max-age"] == "0":
                    self.jar.pop(name, None)
                else:
                    self.jar[name] = (morsel.value, secure)
        return response

    async def sign_in(self, scheme: str, password: str = PASSWORD) -> httpx.Response:
        form = await self.send(scheme, "GET", "/oauth/login")
        token = form.text.split('name="csrf_token" value="')[1].split('"')[0]
        return await self.send(
            scheme,
            "POST",
            "/oauth/login",
            data={
                "username": OWNER,
                "password": password,
                "csrf_token": token,
                "next": "/",
            },
        )


@pytest.mark.anyio
async def test_signing_in_over_http_works_after_signing_in_over_https(hub: Hub) -> None:
    browser = Browser(hub.app)
    assert (await browser.sign_in("https")).status_code == 303
    assert (await browser.send("http", "GET", "/api/vaults")).status_code == 401

    assert (await browser.sign_in("http")).status_code == 303

    assert (await browser.send("http", "GET", "/api/vaults")).status_code == 200
    assert (await browser.send("https", "GET", "/api/vaults")).status_code == 200


@pytest.mark.anyio
async def test_signing_out_over_http_leaves_the_https_session_alone(hub: Hub) -> None:
    browser = Browser(hub.app)
    await browser.sign_in("https")
    await browser.sign_in("http")

    token = browser.jar["palaia_http_csrf"][0]
    out = await browser.send("http", "POST", "/oauth/logout", headers={CSRF_HEADER: token})

    assert out.status_code == 204
    assert (await browser.send("http", "GET", "/api/vaults")).status_code == 401
    assert (await browser.send("https", "GET", "/api/vaults")).status_code == 200


@pytest.mark.anyio
async def test_a_session_from_before_the_names_were_split_lasts_until_it_is_ended(
    hub: Hub,
) -> None:
    browser = Browser(hub.app)
    browser.jar["palaia_oauth_session"] = (hub.session_cookie(), False)
    browser.jar["palaia_oauth_csrf"] = ("token", False)
    assert (await browser.send("http", "GET", "/api/vaults")).status_code == 200

    await browser.sign_in("http")
    token = browser.jar["palaia_http_csrf"][0]
    await browser.send("http", "POST", "/oauth/logout", headers={CSRF_HEADER: token})

    assert (await browser.send("http", "GET", "/api/vaults")).status_code == 401


@pytest.mark.anyio
async def test_wrong_passwords_elsewhere_do_not_lock_out_a_browser_that_signed_in_before(
    hub: Hub,
) -> None:
    known = Browser(hub.app)
    stranger, forger = Browser(hub.app, "192.0.2.2"), Browser(hub.app, "192.0.2.3")
    await known.sign_in("https")
    forger.jar["palaia_oauth_browser"] = ("nonce.mark", True)
    for _ in range(MAX_FAILED_ATTEMPTS):
        await stranger.sign_in("https", password="a wrong password")

    assert (await stranger.sign_in("https")).status_code != 303
    assert (await forger.sign_in("https")).status_code != 303
    assert (await known.sign_in("https")).status_code == 303

    # It is held to the same number of tries.
    for _ in range(MAX_FAILED_ATTEMPTS):
        await known.sign_in("https", password="a wrong password")
    assert (await known.sign_in("https")).status_code != 303


@pytest.mark.anyio
async def test_a_new_password_ends_what_a_browser_was_known_by(hub: Hub) -> None:
    known, stranger = Browser(hub.app), Browser(hub.app, "192.0.2.2")
    await known.sign_in("https")
    set_owner_password(hub.server.store, OWNER, "another-long-passphrase", now=NOW)
    for _ in range(MAX_FAILED_ATTEMPTS):
        await stranger.sign_in("https", password="a wrong password")

    again = await known.sign_in("https", password="another-long-passphrase")

    assert again.status_code != 303


@pytest.mark.anyio
async def test_changes_work_behind_an_https_proxy_that_does_not_say_so(hub: Hub) -> None:
    """The browser is on https, the hub believes http, and the browser may
    still hold a token from before the names were split."""
    browser = Browser(hub.app)
    browser.jar["palaia_oauth_csrf"] = ("left-over", False)
    await browser.sign_in("http")
    tokens = f"{browser.jar['palaia_http_csrf'][0]},left-over"

    async def sign_out(token: str) -> int:
        answer = await browser.send("http", "POST", "/oauth/logout", headers={CSRF_HEADER: token})
        return answer.status_code

    async def save(token: str) -> int:
        answer = await browser.send(
            "http", "POST", "/api/vaults", headers={CSRF_HEADER: token}, json={"key": "work"}
        )
        return answer.status_code

    assert await save("left-over") == 403
    assert await save(tokens) == 200
    assert await sign_out("left-over") == 403
    assert await sign_out(tokens) == 204


def test_a_sign_in_with_a_provider_may_start_over_http_and_end_over_https() -> None:
    cookie = b"palaia_oauth_idp=nonce; Path=/"
    assert _outgoing(cookie) == [cookie]
