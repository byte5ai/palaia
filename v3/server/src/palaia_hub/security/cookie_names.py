"""One set of cookies for http and one for https (issue #1444).

palaia is often opened both ways under one name: an AI app signs in at the
https address, the owner opens the dashboard over http in their own network. A
browser keeps one cookie jar for both. A cookie set over https is ``Secure``:
over http it is neither sent nor can it be replaced, so a sign-in over http
failed for as long as the https one lived.

Over http palaia's cookies therefore carry a name of their own in the browser.
Only this middleware knows it: everything behind it reads and sets the names in
:mod:`palaia_hub.oauth.login`. The dashboard sends the CSRF token of both
(``web/src/lib/api/client.ts``). A cookie from before this rule still
counts over http until palaia sets the new one.
"""

from __future__ import annotations

from collections.abc import Awaitable, Callable, Mapping
from typing import Any

Scope = dict[str, Any]
Receive = Callable[[], Awaitable[dict[str, Any]]]
Send = Callable[[dict[str, Any]], Awaitable[None]]
ASGIApp = Callable[[Scope, Receive, Send], Awaitable[None]]

#: How every cookie palaia sets begins, and how it is called over http.
PREFIX = "palaia_oauth_"
HTTP_PREFIX = "palaia_http_"

#: Keeps its name: a sign-in with a provider may start over http and come back
#: over https, and lives for minutes only.
_SHARED = b"palaia_oauth_idp="


def is_https(scope: Mapping[str, Any]) -> bool:
    """The rule of :func:`palaia_hub.oauth.routes.request_is_https`."""
    for name, value in scope.get("headers") or ():
        if name == b"x-forwarded-proto":
            if value.decode("latin-1").split(",")[0].strip().lower() == "https":
                return True
            break
    return scope.get("scheme") in ("https", "wss")


def _incoming(header: bytes) -> bytes:
    """A ``Cookie`` header of an http request, with the names the hub knows."""
    pairs = [part.strip() for part in header.decode("latin-1").split(";")]
    own = {
        PREFIX + pair[len(HTTP_PREFIX) :].partition("=")[0]
        for pair in pairs
        if pair.startswith(HTTP_PREFIX)
    }
    kept = [
        PREFIX + pair[len(HTTP_PREFIX) :] if pair.startswith(HTTP_PREFIX) else pair
        for pair in pairs
        if pair.partition("=")[0] not in own
    ]
    return "; ".join(kept).encode("latin-1")


def _outgoing(cookie: bytes) -> list[bytes]:
    """A ``Set-Cookie`` value of an http answer, under its name over http.

    One that ends a cookie ends the one from before this rule too, or signing
    out would leave the browser with it.
    """
    before = PREFIX.encode()
    if not cookie.startswith(before) or cookie.startswith(_SHARED):
        return [cookie]
    renamed = HTTP_PREFIX.encode() + cookie[len(before) :]
    return [renamed, cookie] if b"max-age=0" in cookie.lower() else [renamed]


class CookieNamesMiddleware:
    """Rename palaia's cookies on their way in and out of an http request."""

    def __init__(self, app: ASGIApp) -> None:
        self.app = app

    async def __call__(self, scope: Scope, receive: Receive, send: Send) -> None:
        if scope["type"] not in ("http", "websocket") or is_https(scope):
            await self.app(scope, receive, send)
            return

        async def renamed(message: dict[str, Any]) -> None:
            if message["type"] == "http.response.start":
                message["headers"] = [
                    (name, value)
                    for name, sent in message.get("headers") or ()
                    for value in (_outgoing(sent) if name.lower() == b"set-cookie" else [sent])
                ]
            await send(message)

        headers = [
            (name, _incoming(value) if name == b"cookie" else value)
            for name, value in scope.get("headers") or ()
        ]
        await self.app({**scope, "headers": headers}, receive, renamed)


__all__ = ["HTTP_PREFIX", "PREFIX", "CookieNamesMiddleware", "is_https"]
