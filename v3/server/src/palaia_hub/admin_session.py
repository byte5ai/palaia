"""The admin session gate for the dashboard's own surface (SPEC-401).

The masterplan's mode table (§5.5) makes sign-in mandatory before the admin
dashboard may be reachable from anywhere but the operator's own network. This
module is that gate: one ASGI middleware in front of ``/api/*``.

**One door, reused.** There is no dashboard account: the session this
middleware looks for is the *same* ``palaia_oauth_session`` cookie SPEC-203's
password login and SPEC-204's identity-provider login already mint — password
or provider, whichever the hub is configured for. A second cookie for the
same identity would be a second door, and MASTERPLAN §5.5 is explicit that
two doors into the same room mean the weaker one decides how strong the room
is.

**What is gated, and what deliberately is not.**

* ``/api/*`` — everything except :data:`SIGN_IN_FREE_PATHS`. That includes
  the live event stream: ``/api/events`` carries vault activity, note titles
  and mode changes, which is exactly the material a session is supposed to
  protect. It excludes ``/api/health`` and ``/api/info`` (a liveness probe
  and the non-secret "how do I sign in here" answer the sign-in page itself
  needs), and nothing else. The return from an outside server's sign-in
  (:data:`SESSION_OPTIONAL_PATHS`) is gated by its route instead: without a
  session the gate lets its ``GET`` through without an owner, and the route
  answers with a page that asks the owner to sign in, completing nothing.
* ``/oauth/*`` — the authorization server's own surface, including the
  sign-in page and the provider callback. Gating the door on already being
  through the door is a lock-out, not a defense.
* ``/mcp/*`` — MCP clients authenticate with their own bearer/OAuth access
  tokens (SPEC-108/203), verified inside the gateway. A browser session has
  no business there and this middleware never looks at it.
* The dashboard's static build. The HTML shell is not a secret; every byte
  of *data* it renders comes from ``/api/*``, which is gated. Serving the
  shell to an unauthenticated browser is what lets it show a sign-in prompt
  instead of a blank page.

**CSRF.** The session cookie is ``SameSite=Lax``, which already stops a
cross-site *form* POST from carrying it — but not every browser in every
version, and not a same-site-but-untrusted page. So state-changing methods
under ``/api/*`` additionally require the double-submit token the login flow
sets (:data:`~palaia_hub.oauth.login.CSRF_COOKIE`), echoed in the
``X-Palaia-CSRF`` header. A header cannot be set by a plain cross-origin form
post at all, and the value cannot be read cross-origin, so the pair is
unforgeable from another site. ``GET``/``HEAD``/``OPTIONS`` stay
CSRF-free — they change nothing, and ``EventSource`` cannot send headers.
A WebSocket needs the session too; in place of the header, which a browser's
WebSocket cannot send, it presents a one-time ticket
(:mod:`palaia_hub.security.ws_tickets`) fetched with a CSRF-checked POST.

**When it is on** (:func:`sign_in_required`, MASTERPLAN §5.5's mode table):

* ``open`` — mandatory. The dashboard is on the public internet in this mode;
  there is no configuration that turns the gate off.
* ``cloud`` — on by default. The dashboard is VPN/tailnet-only there
  (enforced by :class:`~palaia_hub.config.HubConfig`'s private-bind rule), so
  this is defense in depth against whatever else reaches that network; an
  operator can turn it off with ``dashboard.require_sign_in: false``.
* ``locked`` — off by default, opt-in via ``dashboard.require_sign_in: true``.
  A LAN hub must keep its zero-config first run: the wizard has to be
  reachable before any account exists, or the hub is a brick out of the box.

And, in every mode, **only once a way in exists** — an owner account or a
configured identity provider (:func:`sign_in_configured`). Enforcing before
that would lock the operator out of the very wizard that creates the account,
which is why the check is made per request against the live store rather than
once at startup: the wizard's first step creates the owner, and the gate
closes behind it on the next call.
"""

from __future__ import annotations

import asyncio
import json
import sqlite3
from collections.abc import Awaitable, Callable, Coroutine, Mapping
from pathlib import Path
from secrets import compare_digest
from typing import TYPE_CHECKING, Any

from fastapi import Depends, HTTPException, Request
from fastapi.routing import APIRoute
from starlette.responses import Response

from .i18n import Text, define_messages
from .oauth.keys import OAUTH_DIR_NAME
from .oauth.login import CSRF_COOKIE, CSRF_HEADER, SESSION_COOKIE
from .oauth.store import DATABASE_FILE
from .security.cookies import request_cookies

if TYPE_CHECKING:  # pragma: no cover - typing only
    from .config import HubConfig
    from .oauth import AuthorizationServer
    from .security.quiet_validation import QuietValidationRoute

Scope = dict[str, Any]
Receive = Callable[[], Awaitable[dict[str, Any]]]
Send = Callable[[dict[str, Any]], Awaitable[None]]
ASGIApp = Callable[[Scope, Receive, Send], Awaitable[None]]

#: The gate's refusals, in the dashboard's language (issue 718).
_T = define_messages(
    "admin_session",
    {
        "en": {
            "sign_in_needed": (
                "Please sign in to continue. This page needs the owner to be signed in on "
                "this device."
            ),
            "not_from_dashboard": (
                "This request could not be confirmed as coming from the dashboard. Please "
                "reload the page and try again."
            ),
        },
        "de": {
            "sign_in_needed": (
                "Bitte melde dich an, um weiterzumachen. Für diese Seite muss das "
                "Inhaber-Konto auf diesem Gerät angemeldet sein."
            ),
            "not_from_dashboard": (
                "Es ließ sich nicht bestätigen, dass diese Anfrage vom Dashboard kommt. Lade "
                "die Seite neu und versuch es noch einmal."
            ),
        },
        "es": {
            "sign_in_needed": (
                "Inicia sesión para continuar. Esta página necesita que el propietario haya "
                "iniciado sesión en este dispositivo."
            ),
            "not_from_dashboard": (
                "No se pudo confirmar que esta solicitud venga del panel. Recarga la página y "
                "vuelve a intentarlo."
            ),
        },
        "fr": {
            "sign_in_needed": (
                "Connecte-toi pour continuer. Cette page demande que le propriétaire soit "
                "connecté sur cet appareil."
            ),
            "not_from_dashboard": (
                "Impossible de confirmer que cette requête vient du tableau de bord. Recharge "
                "la page et réessaie."
            ),
        },
        "it": {
            "sign_in_needed": (
                "Accedi per continuare. Questa pagina richiede che il proprietario abbia "
                "effettuato l'accesso su questo dispositivo."
            ),
            "not_from_dashboard": (
                "Non è stato possibile confermare che questa richiesta venga dalla dashboard. "
                "Ricarica la pagina e riprova."
            ),
        },
    },
)

#: The header the dashboard echoes its CSRF cookie in, re-exported from
#: :mod:`palaia_hub.oauth.login` — which owns the whole double-submit
#: contract (cookie, form field, header) since SPEC-502 put a token on
#: ``/oauth/logout`` too. Named, not guessed: ``web/src/lib/api/client.ts``
#: sends this header, and both sides read the name from their own side of
#: the contract.

#: HTTP methods that change nothing and therefore need no CSRF token.
SAFE_METHODS = frozenset({"GET", "HEAD", "OPTIONS"})

#: The prefix this gate covers. ``/mcp`` and ``/oauth`` are deliberately
#: absent — see the module docstring.
GUARDED_PREFIX = "/api/"

#: Paths under :data:`GUARDED_PREFIX` that must work with no session at all:
#: a liveness probe, and the non-secret "how does the owner sign in here"
#: answer the sign-in page itself reads. Nothing else — in particular not
#: ``/api/events``, which streams vault activity.
SIGN_IN_FREE_PATHS: frozenset[str] = frozenset({"/api/health", "/api/info"})

#: Paths under :data:`GUARDED_PREFIX` a browser reaches by a top-level
#: navigation from another site, where the gate's JSON ``401`` would be all
#: it shows. The gate resolves the session as everywhere and sets the owner
#: when there is one, but a ``GET`` without one goes through without it, and
#: the route answers with its own page: today the return from an outside
#: server's sign-in (SPEC-706, ``palaia_hub.upstream.oauth.CALLBACK_PATH``),
#: which completes nothing without the owner and says how to sign in.
SESSION_OPTIONAL_PATHS: frozenset[str] = frozenset({"/api/gateway/upstream-oauth/callback"})

#: The ASGI scope key this gate sets to the signed-in owner's name, once it
#: has resolved a live session (and, for a change, checked the CSRF token).
#: Set by server code only — a client cannot put a key into the scope — and
#: absent whenever the gate let a request through *without* a session: when
#: it is not mounted at all (``locked`` without ``dashboard.require_sign_in``)
#: and while the first-start window is open (no owner account and no
#: provider yet). Routes that must never run in either case read it through
#: :func:`require_owner_session` (SPEC-705 "Safety").
OWNER_SCOPE_KEY = "palaia.owner"

#: What an in-process admin tool call (:class:`palaia_hub.admin.invoker.
#: RouteInvoker`) carries under :data:`OWNER_SCOPE_KEY`: the connection was
#: already admitted by :class:`palaia_hub.admin.guard.AdminGuard` — a
#: verified access token the owner granted ``hub:admin`` — which is the MCP
#: side's equivalent of an owner session. Routes no admin tool may reach are
#: kept out by the catalog (``ROUTE_EXCEPTIONS``), not by this value.
ADMIN_TOOL_OWNER = "admin-tool"

#: Where the "sign in first" answer points a browser when the hub has no
#: identity provider configured (the local password form, SPEC-203).
PASSWORD_SIGN_IN_PATH = "/oauth/login"
#: ...and when it has one (SPEC-204's one-door rule: there is no password
#: form to offer in that case).
IDP_SIGN_IN_PATH = "/oauth/idp/start"


def owner_account_exists(home: Path) -> bool:
    """Does a local owner account exist under ``home``?

    A read-only probe of the authorization server's own SQLite file, opened
    ``mode=ro`` so this can never create the database, the directory, or a
    journal as a side effect. Every failure mode — no file yet, no table yet,
    an unreadable file — answers ``False``: "we cannot prove a way in
    exists", which is the safe answer for both callers (a refusal to start in
    ``open`` mode, and a gate that stays open so the wizard is reachable).
    """
    database = Path(home) / OAUTH_DIR_NAME / DATABASE_FILE
    if not database.is_file():
        return False
    try:
        connection = sqlite3.connect(f"file:{database}?mode=ro", uri=True)
    except sqlite3.Error:
        return False
    try:
        row = connection.execute("SELECT 1 FROM owner_account LIMIT 1").fetchone()
    except sqlite3.Error:
        return False
    finally:
        connection.close()
    return row is not None


def sign_in_configured(config: HubConfig, home: Path) -> bool:
    """Is there a working way for the owner to sign in to this hub?

    Three things have to be true together, and each of them is a real
    lock-out if it is missing:

    * the authorization server is enabled (``oauth.enabled``) — it is what
      serves the sign-in page, the provider callback and the session cookie.
      An owner password with no server to present it to is not a door;
    * an ``oauth.issuer`` is set, since every URL that flow redirects
      through is derived from it;
    * and either an identity provider is configured (SPEC-204) or an owner
      account exists (SPEC-203).
    """
    if not config.oauth.enabled or not config.oauth.issuer:
        return False
    if config.oauth.idp is not None:
        return True
    return owner_account_exists(home)


def sign_in_available(oauth_server: AuthorizationServer, config: HubConfig) -> bool:
    """The same question as :func:`sign_in_configured`, asked of a live server.

    Preferred wherever an :class:`~palaia_hub.oauth.service.
    AuthorizationServer` is at hand (the middleware): it answers from the
    store the running hub actually signs people in against, rather than from
    a path that a caller could have resolved differently.
    :func:`sign_in_configured` exists for the one caller that has no server —
    :func:`palaia_hub.config.load_config`, which runs before anything is
    built.
    """
    if not config.oauth.enabled or not config.oauth.issuer:
        return False
    if oauth_server.idp_configured:
        return True
    return oauth_server.store.get_owner() is not None


def sign_in_required(config: HubConfig) -> bool:
    """Is the admin session gate active for ``config``'s mode?

    MASTERPLAN §5.5's mode table, plus the ``dashboard.require_sign_in``
    override — see this module's docstring for why each mode defaults the way
    it does. ``open`` ignores the override entirely (and
    :class:`~palaia_hub.config.HubConfig` refuses a config that tries to set
    it to ``false`` there, so this is belt and braces rather than a silent
    ignore).
    """
    if config.mode == "open":
        return True
    override = config.dashboard.require_sign_in
    if override is not None:
        return override
    return config.mode == "cloud"


class AdminSessionMiddleware:
    """Require an owner session (and a CSRF token) on the admin surface."""

    def __init__(
        self,
        app: ASGIApp,
        *,
        current_user: Callable[[str | None], str | None],
        sign_in_configured: Callable[[], bool],
        sign_in_url: str = PASSWORD_SIGN_IN_PATH,
        free_paths: frozenset[str] = SIGN_IN_FREE_PATHS,
        optional_paths: frozenset[str] = SESSION_OPTIONAL_PATHS,
    ) -> None:
        """Wire the gate.

        Args:
            current_user: resolves a session cookie value to the owner's
                username, or ``None``. In production this is
                :meth:`palaia_hub.oauth.service.AuthorizationServer.
                current_user`; injectable so this middleware can be tested
                without a store.
            sign_in_configured: whether a way in exists *right now* — called
                per gated request, because the first-run wizard creates the
                owner account mid-process and the gate must close behind it
                without a restart. Latched once it answers ``True``: the one
                call that can remove the owner account
                (:meth:`~palaia_hub.oauth.store.OAuthStore.set_owner`)
                replaces it in the same statement, so "configured" is a
                one-way transition and re-asking would only cost a query per
                request forever.
            sign_in_url: where a browser is sent to sign in — the password
                form, or the provider start when one is configured.
        """
        self._app = app
        self._current_user = current_user
        self._sign_in_configured = sign_in_configured
        self._configured_latch = False
        self._sign_in_url = sign_in_url
        self._free_paths = free_paths
        self._optional_paths = optional_paths

    def _configured(self) -> bool:
        if self._configured_latch:
            return True
        self._configured_latch = bool(self._sign_in_configured())
        return self._configured_latch

    def _resolve(self, session: str | None) -> tuple[bool, str | None]:
        """``(gate_open, username)`` — both store reads, on one worker thread.

        ``gate_open`` means "this hub has no way in yet, let the request
        through"; it is never combined with a username, since the session
        lookup is skipped entirely in that case.
        """
        if not self._configured():
            return True, None
        return False, self._current_user(session)

    async def __call__(self, scope: Scope, receive: Receive, send: Send) -> None:
        scope_type = scope.get("type")
        path = str(scope.get("path", ""))
        guarded = path.startswith(GUARDED_PREFIX) and path not in self._free_paths
        if scope_type == "websocket" and guarded:
            # A WebSocket needs the session like any other request. Its
            # CSRF answer is the one-time ticket the cross-site guard spends
            # for every WebSocket under /api/* (a browser's WebSocket cannot
            # send the CSRF header). Any other scope type under /api/* is
            # refused below, so a new one fails closed.
            gate_open, username = await asyncio.to_thread(
                self._resolve, request_cookies(scope).get(SESSION_COOKIE)
            )
            if not gate_open and username is None:
                # 4401: the application range's "sign-in required", sent
                # before the handshake completes.
                await send({"type": "websocket.close", "code": 4401})
                return
            if username is not None:
                scope[OWNER_SCOPE_KEY] = username
            await self._app(scope, receive, send)
            return
        if scope_type != "http" or not guarded:
            await self._app(scope, receive, send)
            return
        cookies = request_cookies(scope)
        # One worker-thread hop for both store reads (is there a way in, and
        # is this session live). SQLite statements are blocking and the
        # store's lock is shared with the token endpoint, so running them
        # inline would serialize the event loop behind them — the same
        # discipline `palaia_hub.oauth.routes` states for its own handlers.
        gate_open, username = await asyncio.to_thread(self._resolve, cookies.get(SESSION_COOKIE))
        if gate_open:
            # No account and no provider yet: the first-run wizard has to be
            # reachable or the hub is a brick out of the box.
            await self._app(scope, receive, send)
            return
        method = str(scope.get("method", "GET")).upper()
        if username is None and path in self._optional_paths and method in SAFE_METHODS:
            # The route refuses without the owner itself, with a page.
            await self._app(scope, receive, send)
            return
        if username is None:
            await self._deny(
                send,
                status=401,
                detail=_T("sign_in_needed"),
            )
            return

        if method not in SAFE_METHODS and not _csrf_ok(scope, cookies):
            await self._deny(
                send,
                status=403,
                detail=_T("not_from_dashboard"),
            )
            return

        scope[OWNER_SCOPE_KEY] = username
        await self._app(scope, receive, send)

    async def _deny(self, send: Send, *, status: int, detail: str) -> None:
        body = json.dumps({"detail": detail, "sign_in_url": self._sign_in_url}).encode("utf-8")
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


def _csrf_ok(scope: Scope, cookies: dict[str, str]) -> bool:
    """Double-submit check: the header must equal the cookie, both non-empty."""
    header = ""
    for name, value in scope.get("headers", []):
        if name.decode("latin-1").lower() == CSRF_HEADER:
            header = value.decode("latin-1")
            break
    cookie = cookies.get(CSRF_COOKIE, "")
    if not header or not cookie:
        return False
    return compare_digest(header, cookie)


def session_owner(scope: Mapping[str, Any]) -> str | None:
    """The owner this request was admitted for, or ``None`` (:data:`OWNER_SCOPE_KEY`)."""
    owner = scope.get(OWNER_SCOPE_KEY)
    return owner if isinstance(owner, str) and owner else None


def require_owner_session(detail: str | Text) -> Any:
    """A route dependency: refuse with 403 and ``detail`` unless an owner is signed in.

    For the routes that hand out or change what decides who may act as the
    owner's hub elsewhere — approving a device, a credential's value, where
    it may go, who may use it, its rules and pausing, the backup password
    (SPEC-705 "Safety"). Those need a real owner session in every mode: the
    ``locked`` posture "everyone on the private network may use the
    dashboard" stops short of them, and so does the first-start window, in
    which the gate lets every caller through because no account exists yet.

    ``detail`` says why, in the dashboard's words, and how to turn sign-in on:
    a :class:`~palaia_hub.i18n.Text` is put into words in the language of
    the request it refuses (issue 718).

    A dependency alone answers too late for a body that is not JSON at all:
    FastAPI parses the body before it solves any dependency, so an anonymous
    caller got ``422`` for broken JSON instead of ``403`` (issue #954). A
    router with this dependency therefore also uses :func:`owner_only_route`,
    which refuses before the body is read.
    """

    def _owner(request: Request) -> str:
        return refuse_without_owner(request, detail)

    return Depends(_owner)


def owner_only_route(
    detail: str | Text, base: type[QuietValidationRoute] | None = None
) -> type[APIRoute]:
    """A route class that refuses without an owner session before anything else.

    :class:`~palaia_hub.security.quiet_validation.QuietValidationRoute`
    (its ``422`` never repeats the input), or the subclass ``base``, whose
    handler first calls :func:`refuse_without_owner`: before FastAPI reads
    or parses the body, so whatever an anonymous caller sends — broken JSON,
    a wrong field, a body far too large — the answer is the same ``403``,
    and it learns nothing about what a valid request looks like (issue #954).
    """
    from .security.quiet_validation import QuietValidationRoute

    parent: type[QuietValidationRoute] = base or QuietValidationRoute

    class OwnerOnlyRoute(parent):  # type: ignore[valid-type,misc]
        def get_route_handler(self) -> Callable[[Request], Coroutine[Any, Any, Response]]:
            handler = super().get_route_handler()

            async def owner_first(request: Request) -> Response:
                refuse_without_owner(request, detail)
                response: Response = await handler(request)
                return response

            return owner_first

    return OwnerOnlyRoute


def refuse_without_owner(request: Request, detail: str | Text) -> str:
    """The signed-in owner of ``request``, or a 403 with ``detail`` (a
    :class:`~palaia_hub.i18n.Text` in the request's language).

    :func:`require_owner_session` for a route whose *input* decides whether it
    needs the owner: a key that may manage palaia (``hub:admin``, SPEC-703)
    or a secret an owner-only feature keeps (issue #438) — the same route
    with an ordinary key or secret stays open in the ``locked`` posture.
    Called before the store is touched, so nothing is granted or written.
    """
    owner = session_owner(request.scope)
    if owner is None:
        raise HTTPException(
            status_code=403, detail=str(detail), headers={"cache-control": "no-store"}
        )
    return owner


def sign_in_url_for(oauth_server: AuthorizationServer) -> str:
    """The one door into this hub: the provider start, or the password form.

    SPEC-204's one-door rule (MASTERPLAN §5.5) is why this is a choice and
    not a list: with a provider configured there is no password form to
    offer, and the password form's route is not even registered.
    """
    return IDP_SIGN_IN_PATH if oauth_server.idp_configured else PASSWORD_SIGN_IN_PATH


def build_admin_session_middleware_kwargs(
    oauth_server: AuthorizationServer | None, config: HubConfig
) -> dict[str, Any]:
    """The keyword arguments :func:`palaia_hub.app.create_app` passes in.

    Kept here rather than inline in ``app.py`` so the whole policy — which
    door to point at, and how "is there a way in" is answered — reads in one
    place next to the middleware that applies it.

    Without a server (sign-in required and configured, but its server not
    running) no session can be resolved, so the gate fails closed: every
    guarded call is refused.
    """
    if oauth_server is None:
        return {
            "current_user": lambda _session: None,
            "sign_in_configured": lambda: True,
            "sign_in_url": IDP_SIGN_IN_PATH
            if config.oauth.idp is not None
            else PASSWORD_SIGN_IN_PATH,
        }
    return {
        "current_user": oauth_server.current_user,
        "sign_in_configured": lambda: sign_in_available(oauth_server, config),
        "sign_in_url": sign_in_url_for(oauth_server),
    }


__all__ = [
    "ADMIN_TOOL_OWNER",
    "CSRF_HEADER",
    "GUARDED_PREFIX",
    "IDP_SIGN_IN_PATH",
    "OWNER_SCOPE_KEY",
    "PASSWORD_SIGN_IN_PATH",
    "SAFE_METHODS",
    "SESSION_OPTIONAL_PATHS",
    "SIGN_IN_FREE_PATHS",
    "AdminSessionMiddleware",
    "build_admin_session_middleware_kwargs",
    "owner_account_exists",
    "owner_only_route",
    "refuse_without_owner",
    "require_owner_session",
    "session_owner",
    "sign_in_available",
    "sign_in_configured",
    "sign_in_url_for",
    "sign_in_required",
]
