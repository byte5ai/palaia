"""Issue #1444: one browser opens palaia over https and over http by one name."""

from __future__ import annotations

from http.cookies import SimpleCookie

import httpx
import pytest

from palaia_hub.oauth.login import CSRF_HEADER

from .conftest import OWNER, PASSWORD, Hub

HOST = "palaia.tail1234.ts.net"


class Browser:
    """One cookie jar with the browsers' rules for ``Secure`` cookies: http
    neither gets them nor replaces or deletes them."""

    def __init__(self, app: object) -> None:
        self.app = app
        self.jar: dict[str, tuple[str, bool]] = {}

    async def send(self, scheme: str, method: str, path: str, **kwargs: object) -> httpx.Response:
        https = scheme == "https"
        headers = dict(kwargs.pop("headers", {}))  # type: ignore[call-overload]
        headers["cookie"] = "; ".join(
            f"{name}={value}" for name, (value, secure) in self.jar.items() if https or not secure
        )
        async with httpx.AsyncClient(
            transport=httpx.ASGITransport(app=self.app),  # type: ignore[arg-type]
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

    async def sign_in(self, scheme: str) -> httpx.Response:
        form = await self.send(scheme, "GET", "/oauth/login")
        token = form.text.split('name="csrf_token" value="')[1].split('"')[0]
        return await self.send(
            scheme,
            "POST",
            "/oauth/login",
            data={
                "username": OWNER,
                "password": PASSWORD,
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
