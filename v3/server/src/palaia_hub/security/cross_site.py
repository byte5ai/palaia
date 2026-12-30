"""Refuse changes another site's page could make through a browser (issue #587).

Every state-changing call under ``/api/*`` (``POST``, ``PUT``, ``PATCH``,
``DELETE``) passes one rule, in every mode — also where no admin session gate
runs, as in ``locked`` mode without dashboard sign-in, where a page on any
website, opened in a browser on the owner's network, could otherwise reach
those routes with a plain form post.

**What another site's page can send without asking.** A browser sends a
cross-site request without a CORS preflight only for ``GET``/``HEAD``/``POST``
with a ``Content-Type`` that is absent or one of
``application/x-www-form-urlencoded``, ``multipart/form-data`` and
``text/plain`` — a ``<form>``, or ``fetch`` in ``no-cors`` mode. Anything else
(``PUT``/``PATCH``/``DELETE``, or a JSON body) needs a preflight, and this hub
never grants one: it sends no CORS headers at all. So:

* ``POST``, ``PUT`` and ``PATCH`` must say ``Content-Type: application/json``
  (415 otherwise), with or without a body. That is what the dashboard sends
  (``web/src/lib/api/client.ts``: every write is a JSON ``fetch``, and a write
  that takes no input sends ``{}``) and what an API client sends anyway. The
  exceptions are ``application/zip`` and ``application/octet-stream``, the
  bodies of the dashboard's import upload (issue #739, sent in chunks since
  #782, :mod:`palaia_hub.import_api`): neither is a type a browser sends
  across sites without a preflight either.
  ``DELETE`` is exempt: the dashboard sends it with no body, and no browser
  sends a cross-site ``DELETE`` without the preflight.
* A ``Sec-Fetch-Site`` other than ``same-origin`` or ``none`` (typed or
  bookmarked) is refused (403) for every method. Browsers send this header
  only over https, so on a plain-http hub on the owner's network the
  content-type rule is what holds; over https both do. ``same-site`` is
  refused too: another app on a neighbouring host is still another site.

A client that is not a browser sends no ``Sec-Fetch-Site`` and is unaffected
as long as it sends JSON. ``/oauth`` (the sign-in pages post forms to
themselves) and ``/telegram/webhook`` (Telegram's secret header) are outside
``/api/`` and never looked at. For ``/mcp`` (AI apps, with their own tokens)
only the address in ``Origin`` is checked.

``Origin`` and ``Host`` are not compared with each other: a reverse proxy that
rewrites ``Host`` would break the dashboard's own requests (the reasoning of
issue #586's restart check, which this rule replaces). Where no sign-in is
asked for, each must name an address of palaia's own, for reading too
(:mod:`palaia_hub.security.own_address`, issue #1447).

A WebSocket under ``/api/`` opens only with a one-time ticket for its path
(:mod:`palaia_hub.security.ws_tickets`), also in every mode: a page on
another site could open one and read what comes back.

The admin session gate (:mod:`palaia_hub.admin_session`), where it runs,
adds its double-submit CSRF token on top; this rule does not depend on it.
"""

from __future__ import annotations

import json
from collections.abc import Awaitable, Callable
from typing import Any
from urllib.parse import parse_qs, urlsplit

from ..i18n import define_messages
from .own_address import is_own_address
from .ws_tickets import TICKET_PARAM, WebSocketTickets

Scope = dict[str, Any]
Receive = Callable[[], Awaitable[dict[str, Any]]]
Send = Callable[[dict[str, Any]], Awaitable[None]]
ASGIApp = Callable[[Scope, Receive, Send], Awaitable[None]]

#: The prefix this rule covers: the dashboard's admin API.
GUARDED_PREFIX = "/api/"

#: The AI apps' surface, held to the ``Origin`` rule only.
MCP_PREFIX = "/mcp"

#: Set by the sign-in gate on a request with a live owner session. The same
#: value as :data:`palaia_hub.admin_session.OWNER_SCOPE_KEY`, which a test
#: compares; importing it here would be a cycle.
_OWNER_SCOPE_KEY = "palaia.owner"

#: Answers that hold nothing of the owner's and must work at any address: the
#: liveness probe, and how to sign in here.
ANY_ADDRESS_PATHS = frozenset({"/api/health", "/api/info"})

#: Methods that change something.
STATE_CHANGING_METHODS = frozenset({"POST", "PUT", "PATCH", "DELETE"})

#: Methods whose request must say it is JSON. ``DELETE`` is not one: see the
#: module docstring.
JSON_METHODS = frozenset({"POST", "PUT", "PATCH"})

#: The content types those methods may carry. Neither is one a browser sends
#: across sites without a CORS preflight (only form encodings and
#: ``text/plain`` are), and this hub grants none. ``application/zip`` and
#: ``application/octet-stream`` are the bodies of the dashboard's import
#: upload, a chunk of the file itself (issue #782).
ACCEPTED_CONTENT_TYPES = frozenset(
    {"application/json", "application/zip", "application/octet-stream"}
)

#: ``Sec-Fetch-Site`` values a browser sends for this hub's own pages
#: (``same-origin``) or for an address typed or bookmarked (``none``).
OWN_FETCH_SITES = frozenset({"same-origin", "none"})

#: The guard's answers, in the language of the request it refuses (issue 718).
_T = define_messages(
    "security.cross_site",
    {
        "en": {
            "cross_site": (
                "This change came from another website. palaia accepts changes only from its "
                "own dashboard."
            ),
            "not_json": (
                "This change must be sent as JSON, as palaia's dashboard sends it. Fix: send "
                "it with the header Content-Type: application/json."
            ),
            "unknown_address": (
                "palaia does not know the address {host}. Open palaia by its IP address or "
                "its name in your network and turn on sign-in under Settings › Access & "
                "sign-in. After that, this address works too."
            ),
        },
        "de": {
            "cross_site": (
                "Diese Änderung kam von einer anderen Website. palaia nimmt Änderungen nur von "
                "seinem eigenen Dashboard an."
            ),
            "not_json": (
                "Diese Änderung muss als JSON kommen, so wie das Dashboard von palaia sie "
                "schickt. Lösung: schick sie mit dem Header Content-Type: application/json."
            ),
            "unknown_address": (
                "palaia kennt die Adresse {host} nicht. Öffne palaia über die IP-Adresse oder "
                "den Namen in deinem Netzwerk und schalte unter Einstellungen › Zugang & "
                "Anmeldung die Anmeldung ein. Danach funktioniert auch diese Adresse."
            ),
        },
        "es": {
            "cross_site": (
                "Este cambio vino de otro sitio web. palaia solo acepta cambios desde su "
                "propio panel."
            ),
            "not_json": (
                "Este cambio debe enviarse como JSON, igual que lo envía el panel de palaia. "
                "Solución: envíalo con la cabecera Content-Type: application/json."
            ),
            "unknown_address": (
                "palaia no conoce la dirección {host}. Abre palaia con su dirección IP o su "
                "nombre en tu red y activa el inicio de sesión en Ajustes › Acceso e inicio "
                "de sesión. Después también funcionará esta dirección."
            ),
        },
        "fr": {
            "cross_site": (
                "Cette modification vient d'un autre site web. palaia n'accepte les "
                "modifications que depuis son propre tableau de bord."
            ),
            "not_json": (
                "Cette modification doit être envoyée en JSON, comme le fait le tableau de "
                "bord de palaia. Solution : envoie-la avec l'en-tête Content-Type: "
                "application/json."
            ),
            "unknown_address": (
                "palaia ne connaît pas l'adresse {host}. Ouvre palaia avec son adresse IP ou "
                "son nom dans ton réseau et active la connexion dans Réglages › Accès et "
                "connexion. Ensuite, cette adresse fonctionnera aussi."
            ),
        },
        "it": {
            "cross_site": (
                "Questa modifica è arrivata da un altro sito web. palaia accetta modifiche "
                "solo dalla propria dashboard."
            ),
            "not_json": (
                "Questa modifica deve essere inviata come JSON, come fa la dashboard di "
                "palaia. Soluzione: inviala con l'intestazione Content-Type: application/json."
            ),
            "unknown_address": (
                "palaia non conosce l'indirizzo {host}. Apri palaia con il suo indirizzo IP o "
                "il suo nome nella tua rete e attiva l'accesso in Impostazioni › Accesso e "
                "login. Dopo funzionerà anche questo indirizzo."
            ),
        },
    },
)

#: The answer to a request a browser marked as coming from another site (in English).
CROSS_SITE_DETAIL = _T.text("cross_site", locale="en")

#: The answer to a write that is not JSON (in English).
NOT_JSON_DETAIL = _T.text("not_json", locale="en")


def _header(scope: Scope, name: bytes) -> str | None:
    for key, value in scope.get("headers") or ():
        if key == name:
            return str(value.decode("latin-1"))
    return None


def address_refusal(scope: Scope, names: frozenset[str]) -> tuple[int, str] | None:
    """Refuse a request sent to an address that is not palaia's own.

    ``names`` are the ones the owner configured. See
    :mod:`palaia_hub.security.own_address` for what else passes and why.
    """
    if scope.get("type") != "http" or scope.get(_OWNER_SCOPE_KEY):
        return None
    path = str(scope.get("path", ""))
    api = path.startswith(GUARDED_PREFIX) and path not in ANY_ADDRESS_PATHS
    mcp = path == MCP_PREFIX or path.startswith(f"{MCP_PREFIX}/")
    if not (api or mcp) or _header(scope, b"sec-fetch-site") is not None:
        return None
    asked = [_header(scope, b"host") or ""] if api else []
    origin = _header(scope, b"origin")
    # "null" is what a browser sends when it will not say, never a name.
    if origin is not None and origin.strip().lower() != "null":
        asked.append(urlsplit(origin.strip()).netloc)
    for host in asked:
        if not is_own_address(host, names):
            return 421, _T("unknown_address", host=host[:255] or "?")
    return None


def refusal(scope: Scope) -> tuple[int, str] | None:
    """Why this request must be refused, as ``(status, detail)``, or ``None``."""
    if scope.get("type") != "http":
        return None
    if not str(scope.get("path", "")).startswith(GUARDED_PREFIX):
        return None
    method = str(scope.get("method", "GET")).upper()
    if method not in STATE_CHANGING_METHODS:
        return None
    fetch_site = _header(scope, b"sec-fetch-site")
    if fetch_site is not None and fetch_site.strip().lower() not in OWN_FETCH_SITES:
        return 403, _T("cross_site")
    if method in JSON_METHODS:
        content_type = (_header(scope, b"content-type") or "").split(";")[0].strip().lower()
        if content_type not in ACCEPTED_CONTENT_TYPES:
            return 415, _T("not_json")
    return None


def websocket_refused(scope: Scope, tickets: WebSocketTickets | None) -> bool:
    """Must this WebSocket under ``/api/*`` be refused?

    Every one needs a one-time ticket for its path
    (:mod:`palaia_hub.security.ws_tickets`); a browser that marks the
    handshake as coming from another site is refused before the ticket is
    looked at, so another site cannot use up the owner's ticket. Without a
    ticket store every such WebSocket is refused.
    """
    path = str(scope.get("path", ""))
    if not path.startswith(GUARDED_PREFIX):
        return False
    fetch_site = _header(scope, b"sec-fetch-site")
    if fetch_site is not None and fetch_site.strip().lower() not in OWN_FETCH_SITES:
        return True
    if tickets is None:
        return True
    query = parse_qs(bytes(scope.get("query_string") or b"").decode("latin-1"))
    presented = query.get(TICKET_PARAM, [""])
    return len(presented) != 1 or not tickets.spend(path, presented[0])


#: The close code for a WebSocket refused here: 4403, the application range's
#: "forbidden". Sent before the handshake completes, so the browser sees the
#: connection fail.
WEBSOCKET_REFUSED_CODE = 4403


class CrossSiteRequestGuard:
    """Apply :func:`refusal` and :func:`address_refusal` to every request and
    :func:`websocket_refused` to every WebSocket; pass everything else through."""

    def __init__(
        self,
        app: ASGIApp,
        *,
        tickets: WebSocketTickets | None = None,
        names: frozenset[str] = frozenset(),
    ) -> None:
        self.app = app
        self.tickets = tickets
        self.names = names

    async def __call__(self, scope: Scope, receive: Receive, send: Send) -> None:
        if scope.get("type") == "websocket":
            if websocket_refused(scope, self.tickets):
                await send({"type": "websocket.close", "code": WEBSOCKET_REFUSED_CODE})
                return
            await self.app(scope, receive, send)
            return
        refused = refusal(scope) or address_refusal(scope, self.names)
        if refused is None:
            await self.app(scope, receive, send)
            return
        status, detail = refused
        body = json.dumps({"detail": detail}).encode("utf-8")
        await send(
            {
                "type": "http.response.start",
                "status": status,
                "headers": [
                    (b"content-type", b"application/json"),
                    (b"content-length", str(len(body)).encode("ascii")),
                    (b"cache-control", b"no-store"),
                ],
            }
        )
        await send({"type": "http.response.body", "body": body})


__all__ = [
    "ACCEPTED_CONTENT_TYPES",
    "CROSS_SITE_DETAIL",
    "GUARDED_PREFIX",
    "JSON_METHODS",
    "NOT_JSON_DETAIL",
    "OWN_FETCH_SITES",
    "STATE_CHANGING_METHODS",
    "CrossSiteRequestGuard",
    "address_refusal",
    "refusal",
]
