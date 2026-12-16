"""Rate limiting for public auth endpoints (SPEC-205 deliverable #4).

Mounted by :func:`palaia_hub.app.create_app` only when ``config.mode`` is
``cloud`` or ``open`` — the modes where these endpoints are reachable off
the operator's own network at all; ``locked`` mode has no public attack
surface to throttle and stays exactly as before this module existed.

**Throttles failures, not volume.** A fixed-window counter per
``(client IP, bucket)`` that only counts a request *against* the limit when
the response itself was a failure (status >= 400) — a login rejected, an
invalid/expired token, a malformed registration. A legitimate burst of
*successful* traffic against these same paths is never throttled, which
matters concretely here: MASTERPLAN §5.5's own hard-won lesson is that a
single connector fans refresh calls out over web, phone and desktop at
once (the mcp-hub "daily re-login" incident this SPEC's sibling, SPEC-203,
exists to prevent) — a volume-based limiter would reproduce exactly that
incident for every legitimate multi-device user, which defeats the whole
point. Repeated *failures* from one caller, on the other hand, is exactly
credential stuffing / registration spam / brute-force login, and gets
throttled regardless of how "successful" surrounding traffic looks.

In memory only — no store, no persistence across a restart. That is a
deliberate, stated trade-off: this is a first line of defense against
casual abuse against a *single* hub process, not a distributed rate
limiter, and every endpoint it covers already has its own cryptographic
defense underneath (argon2id-hashed secrets, PKCE, one-time codes) — this
middleware exists to blunt volume of *failures*, not to be the only
defense.

**SPEC-502 closed two gaps in the above.**

1. *The admin surface was not covered.* SPEC-401 added an owner session in
   front of ``/api/*`` and noted that rate limiting was "SPEC-205's
   problem" — but SPEC-205's path list predates that gate and names none of
   it, and the gate itself was mounted *outside* this middleware, so its
   refusals never even passed through here to be counted. Guessing a
   session cookie was therefore unlimited. The admin surface is now one
   shared bucket per caller (:data:`ADMIN_BUCKET`) fed by every ``401``/
   ``403`` under ``/api/``, and ``create_app`` mounts this middleware
   *outside* the gate so it sees them. One bucket for the whole surface, not
   one per path: otherwise an attacker gets a fresh allowance for every
   route they walk.
2. *Every caller behind the container's nginx shared one bucket.* The peer
   address of a proxied request is loopback, so on the packaged image the
   per-IP key collapsed to ``127.0.0.1`` — no per-attacker limit, and one
   attacker locking out every other user. :func:`palaia_hub.security.
   client_ip.client_ip_for_scope` resolves the real caller where a local
   reverse proxy is in front, and only there.

The sign-in-free paths (``/api/health``, ``/api/info``) are never
throttled: the sign-in page itself reads them, and a locked-out operator
must still be able to see that their hub is alive.

**Issue #439 adds one more shared bucket: the Telegram webhook.**
``POST /telegram/webhook/<bot>`` is reachable from the internet with no
prior credential — its credential *is* the secret-token header it checks —
so a caller guessing that header is the same pattern as one guessing a
session cookie, on a route this middleware did not look at. Its ``401``
responses now count per caller in one bucket for every bot
(:data:`PREFIX_BUCKETS`), so walking bot keys buys no extra tries either.
Telegram's own deliveries succeed and are never counted, so a real bot is
never throttled by somebody else's guessing — the bucket key is the caller.

**Issue #593: the admin bucket counts guesses, not refusals.** Guessing a
session means presenting a session cookie the hub does not know, so only
those refusals count, and each distinct cookie once per window. A request
with no session cookie guesses nothing; the dashboard's own first page load
sends a dozen of them at once and, counted, locked the owner out for the
rest of the window right after they signed in. A stale cookie (signed out
elsewhere, a new password, a restored backup) is one value sent many times,
so it costs one attempt, not one per request. Walking through different
values is throttled exactly as before.

**SPEC-705 adds the device gateway's bucket.** Everything under
``/gateway/`` is the credential gateway the user's devices call with their
device key (``X-Palaia-Device``), reachable through the cloud entry in
Cloud and Open mode. A device key the hub does not accept counts once per
caller in one bucket for the whole prefix (:data:`GATEWAY_DEVICE_BUCKET`),
sign-in and forwarding alike. Only the hub's own refusals count there, each
marked with :data:`FAILED_ATTEMPT_HEADER`: the gateway passes a provider's
answers through, ``401`` included, and a provider's ``401`` is no failed
device key (issue #936) — counted, it locked out every device at the same
address. The sign-in endpoint ``/gateway/v1/device/token`` marks its
``400 expired_token`` for a device code it does not know the same way
(RFC 8628 has no ``401`` for it). A marked response counts as a failure in
whatever bucket its path belongs to, and the marker is removed before the
response leaves. A device that is waiting for the owner
(``authorization_pending``, ``slow_down``) is never counted.
"""

from __future__ import annotations

import json
import time
from collections.abc import Awaitable, Callable, Iterable
from dataclasses import dataclass
from hashlib import sha256
from typing import Any

from ..i18n import define_messages
from ..security.client_ip import client_ip_for_scope
from ..security.cookies import request_cookies

Scope = dict[str, Any]
Receive = Callable[[], Awaitable[dict[str, Any]]]
Send = Callable[[dict[str, Any]], Awaitable[None]]
ASGIApp = Callable[[Scope, Receive, Send], Awaitable[None]]

#: The refusal, in the language the request asks for (issue 718).
_T = define_messages(
    "modes.rate_limit",
    {
        "en": {"too_many": "Too many failed attempts on this endpoint. Please wait and try again."},
        "de": {
            "too_many": "Zu viele fehlgeschlagene Versuche. Warte kurz und versuch es noch einmal."
        },
        "es": {"too_many": "Demasiados intentos fallidos. Espera un poco y vuelve a intentarlo."},
        "fr": {"too_many": "Trop de tentatives échouées. Attends un peu et réessaie."},
        "it": {"too_many": "Troppi tentativi non riusciti. Aspetta un po' e riprova."},
    },
)

#: The endpoints this SPEC's acceptance criterion means by "auth
#: endpoints": every one is reachable with no prior credential (a token
#: request, a login attempt, a client self-registration) and so is the
#: only line one otherwise-anonymous caller can hammer.
DEFAULT_RATE_LIMITED_PATHS: frozenset[str] = frozenset(
    {
        "/oauth/token",
        "/oauth/login",
        "/oauth/register",
        "/oauth/revoke",
        "/oauth/logout",
        "/api/auth/tokens",
    }
)

#: The prefix whose refusals share one bucket per caller (SPEC-502).
ADMIN_PREFIX = "/api/"

#: The bucket name those refusals are counted under. Not a path: the whole
#: admin surface shares it, so walking routes does not multiply the
#: allowance.
ADMIN_BUCKET = "admin-session"

#: Statuses that count as "this caller was refused by the admin gate".
#: A ``404`` or a ``422`` from a route the caller legitimately reached is
#: not an authentication failure and must not fill the bucket.
ADMIN_FAILURE_STATUSES: frozenset[int] = frozenset({401, 403})

#: Admin paths that are never throttled — see the module docstring. Kept
#: as a literal rather than imported from :mod:`palaia_hub.admin_session`
#: because importing that module here would make the gate and its limiter
#: mutually dependent; ``tests/modes/test_rate_limit.py`` asserts the two
#: sets agree.
ADMIN_FREE_PATHS: frozenset[str] = frozenset({"/api/health", "/api/info"})

#: The cookie a guess at the admin surface presents (issue #593). A literal
#: for the same reason as :data:`ADMIN_FREE_PATHS`;
#: ``tests/security/test_admin_rate_limit.py`` asserts it matches
#: :data:`palaia_hub.oauth.login.SESSION_COOKIE`.
ADMIN_SESSION_COOKIE = "palaia_oauth_session"


@dataclass(frozen=True, slots=True)
class PrefixBucket:
    """A path prefix whose refusals share one bucket per caller.

    The admin surface's shape (one bucket for a whole subtree, only some
    statuses count), for a subtree that is not under :data:`ADMIN_PREFIX`.
    """

    prefix: str
    bucket: str
    statuses: frozenset[int]


#: The Telegram webhook route's prefix (issue #439). A literal for the same
#: reason :data:`ADMIN_FREE_PATHS` is one — importing
#: :mod:`palaia_hub.telegram.webhook` here would pull FastAPI routing into a
#: plain ASGI middleware — and ``tests/modes/test_rate_limit.py`` asserts it
#: matches that module's ``WEBHOOK_PREFIX``. The trailing slash is deliberate:
#: only paths *under* the prefix, one per bot, are the route.
TELEGRAM_WEBHOOK_PREFIX = "/telegram/webhook/"

#: Its bucket. Not a path, like :data:`ADMIN_BUCKET`: every bot key shares it.
TELEGRAM_WEBHOOK_BUCKET = "telegram-webhook"

#: Only a bad or missing secret header counts (the route's ``401``). An
#: unknown bot key's ``404`` does not: a bot key is not a secret (it is in
#: ``config.yaml``, the logs and the webhook URL itself), so there is nothing
#: to guess — and a ``503`` is the hub's own misconfiguration, not the
#: caller's.
TELEGRAM_WEBHOOK_FAILURE_STATUSES: frozenset[int] = frozenset({401})

#: The credential gateway's prefix (SPEC-705). Every route under it needs a
#: device key, except the sign-in and install routes, which are counted by
#: their own marked failures (module docstring).
GATEWAY_PREFIX = "/gateway/"

#: Its bucket: device sign-in and every other gateway route share it, so
#: walking routes buys no extra tries.
GATEWAY_DEVICE_BUCKET = "gateway-device"

#: No status counts there by itself: only the hub's own refusals, which are
#: marked (module docstring, issue #936).
GATEWAY_DEVICE_FAILURE_STATUSES: frozenset[int] = frozenset()

#: A route that refuses with a status its bucket does not count (the device
#: sign-in's ``400 expired_token``) sets this response header to say "count
#: this one". The middleware removes it before the response leaves.
FAILED_ATTEMPT_HEADER = b"x-palaia-failed-attempt"

#: Every prefix bucket the middleware applies by default.
PREFIX_BUCKETS: tuple[PrefixBucket, ...] = (
    PrefixBucket(
        prefix=TELEGRAM_WEBHOOK_PREFIX,
        bucket=TELEGRAM_WEBHOOK_BUCKET,
        statuses=TELEGRAM_WEBHOOK_FAILURE_STATUSES,
    ),
    PrefixBucket(
        prefix=GATEWAY_PREFIX,
        bucket=GATEWAY_DEVICE_BUCKET,
        statuses=GATEWAY_DEVICE_FAILURE_STATUSES,
    ),
)

#: Failed attempts allowed per ``(client IP, bucket)`` per window before a
#: 429 is returned *without* even reaching the real endpoint.
DEFAULT_LIMIT = 10
DEFAULT_WINDOW_SECONDS = 60.0


class AuthRateLimitMiddleware:
    """ASGI middleware: fixed-window limit on *failed* requests per bucket."""

    def __init__(
        self,
        app: ASGIApp,
        *,
        paths: Iterable[str] = DEFAULT_RATE_LIMITED_PATHS,
        limit: int = DEFAULT_LIMIT,
        window_seconds: float = DEFAULT_WINDOW_SECONDS,
        clock: Callable[[], float] = time.monotonic,
        admin_prefix: str | None = ADMIN_PREFIX,
        prefix_buckets: Iterable[PrefixBucket] = PREFIX_BUCKETS,
    ) -> None:
        """Args:
        app: the wrapped ASGI application.
        paths: exact paths whose ``>= 400`` responses are counted, each in
            its own bucket.
        limit: failures allowed per bucket per window.
        window_seconds: the fixed window's width.
        clock: monotonic time source, injectable for tests.
        admin_prefix: the prefix whose ``401``/``403`` responses share one
            bucket per caller. ``None`` disables that half entirely (what
            a hub with no admin gate wants).
        prefix_buckets: further subtrees counted the same way, each in its
            own shared bucket with its own counted statuses (issue #439:
            the Telegram webhook). Unlike the admin half, not tied to the
            admin gate being mounted — the route checks its own credential.
        """
        self._app = app
        self._paths = frozenset(paths)
        self._limit = limit
        self._window = window_seconds
        self._clock = clock
        self._admin_prefix = admin_prefix
        self._prefix_buckets = tuple(prefix_buckets)
        self._statuses_by_bucket = {pb.bucket: pb.statuses for pb in self._prefix_buckets}
        #: ``(time, guess)`` per failure. ``guess`` is ``None`` where every
        #: failure counts, and the presented session's digest in the admin
        #: bucket, where each one counts once.
        self._failures: dict[tuple[str, str], list[tuple[float, str | None]]] = {}

    def _bucket_for(self, path: str) -> str | None:
        """Which bucket ``path`` counts into, or ``None`` if it is untracked.

        The admin surface is checked *first*, so a path that is both under
        ``/api/`` and in the explicit list (``/api/auth/tokens``) joins the
        shared admin bucket rather than getting a second allowance of its
        own. With the admin half switched off, that same path falls through
        to its own bucket exactly as it did before SPEC-502.
        """
        if (
            self._admin_prefix is not None
            and path.startswith(self._admin_prefix)
            and path not in ADMIN_FREE_PATHS
        ):
            return ADMIN_BUCKET
        for prefix_bucket in self._prefix_buckets:
            if path.startswith(prefix_bucket.prefix):
                return prefix_bucket.bucket
        if path in self._paths:
            return path
        return None

    def _counts(self, bucket: str, status: int) -> bool:
        """Does a response with ``status`` count against ``bucket``?"""
        if bucket == ADMIN_BUCKET:
            return status in ADMIN_FAILURE_STATUSES
        if bucket in self._statuses_by_bucket:
            return status in self._statuses_by_bucket[bucket]
        return status >= 400

    @staticmethod
    def _guess(bucket: str, scope: Scope) -> tuple[bool, str | None]:
        """``(is a guess, which one)`` for a failure in ``bucket``.

        In the admin bucket only a presented session cookie is a guess, keyed
        by its digest so the limiter holds no session values. Everywhere else
        every failure is one, with no key.
        """
        if bucket != ADMIN_BUCKET:
            return True, None
        session = request_cookies(scope).get(ADMIN_SESSION_COOKIE)
        if not session:
            return False, None
        return True, sha256(session.encode("latin-1")).hexdigest()

    async def __call__(self, scope: Scope, receive: Receive, send: Send) -> None:
        if scope.get("type") != "http":
            await self._app(scope, receive, send)
            return
        bucket = self._bucket_for(str(scope.get("path", "")))
        if bucket is None:
            await self._app(scope, receive, send)
            return

        client_ip = client_ip_for_scope(scope)
        now = self._clock()
        attempts = self._failures.setdefault((client_ip, bucket), [])
        cutoff = now - self._window
        while attempts and attempts[0][0] < cutoff:
            attempts.pop(0)

        if len(attempts) >= self._limit:
            retry_after = max(1, int(attempts[0][0] + self._window - now) + 1)
            await self._reject(send, retry_after)
            return

        status_holder: dict[str, int] = {}
        marked: list[bool] = []

        async def observing_send(message: dict[str, Any]) -> None:
            if message["type"] == "http.response.start":
                status_holder["status"] = message["status"]
                headers = list(message.get("headers") or ())
                kept = [(k, v) for k, v in headers if k.lower() != FAILED_ATTEMPT_HEADER]
                if len(kept) != len(headers):
                    marked.append(True)
                    message = {**message, "headers": kept}
            await send(message)

        await self._app(scope, receive, observing_send)
        if not marked and not self._counts(bucket, status_holder.get("status", 200)):
            return
        is_guess, guess = self._guess(bucket, scope)
        if not is_guess:
            return
        if guess is not None and any(seen == guess for _, seen in attempts):
            return
        attempts.append((now, guess))

    @staticmethod
    async def _reject(send: Send, retry_after: int) -> None:
        body = json.dumps(
            {
                "error": "rate_limited",
                "detail": _T("too_many"),
            }
        ).encode("utf-8")
        await send(
            {
                "type": "http.response.start",
                "status": 429,
                "headers": [
                    (b"content-type", b"application/json"),
                    (b"retry-after", str(retry_after).encode("ascii")),
                    (b"cache-control", b"no-store"),
                ],
            }
        )
        await send({"type": "http.response.body", "body": body})


__all__ = [
    "ADMIN_BUCKET",
    "ADMIN_FAILURE_STATUSES",
    "ADMIN_FREE_PATHS",
    "ADMIN_PREFIX",
    "ADMIN_SESSION_COOKIE",
    "DEFAULT_LIMIT",
    "DEFAULT_RATE_LIMITED_PATHS",
    "DEFAULT_WINDOW_SECONDS",
    "FAILED_ATTEMPT_HEADER",
    "GATEWAY_DEVICE_BUCKET",
    "GATEWAY_DEVICE_FAILURE_STATUSES",
    "GATEWAY_PREFIX",
    "PREFIX_BUCKETS",
    "TELEGRAM_WEBHOOK_BUCKET",
    "TELEGRAM_WEBHOOK_FAILURE_STATUSES",
    "TELEGRAM_WEBHOOK_PREFIX",
    "AuthRateLimitMiddleware",
    "PrefixBucket",
]
