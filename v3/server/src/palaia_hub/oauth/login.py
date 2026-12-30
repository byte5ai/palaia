"""The single local owner account, its login form, and its session cookie.

Scope, precisely: this SPEC gives the authorization server exactly **one**
door — a local account whose password the operator sets from the CLI.
GitHub/Google/OIDC sign-in is SPEC-204, and MASTERPLAN §5.5's "one door only"
rule is why they arrive as a *replacement* for this password rather than
alongside it ("two doors into the same room mean the weaker one decides how
strong the room is"). :meth:`palaia_hub.oauth.store.OAuthStore.set_owner`
enforces the "one account" half structurally by clearing the table first.

Defenses, and why each is here:

* **argon2id** for the password, via :mod:`palaia_hub.auth.hashing` — the one
  module in this codebase that talks to argon2, reused rather than
  reconfigured. A password is the only low-entropy secret in the system, so it
  is the only one that needs a KDF.
* **A constant-time miss** on "no account exists yet" and on an unknown
  username, so the form cannot be used to discover whether the hub has been
  set up.
* **Per-account throttling** of failed attempts. In-memory on purpose: it must
  not become a write amplifier on the store, and losing the counter on restart
  is an acceptable trade for a single-owner hub (an attacker who can restart
  the hub already owns the box). A browser the owner signed in with before
  counts on its own (:data:`KNOWN_BROWSER_COOKIE`), so wrong passwords from
  elsewhere do not keep the owner out.
* **A double-submit CSRF token.** The login form is a state-changing POST that
  an attacker's page could otherwise submit with *their* credentials, logging
  the victim's browser into the attacker's session — login CSRF, which in an
  OAuth authorization server means the victim authorizing a client under the
  attacker's identity. The token lives in a cookie and a hidden field and must
  match.
* **Cookies** are ``HttpOnly`` (no script can read a session id),
  ``SameSite=Lax`` (a cross-site POST carries no session cookie, while the
  ordinary top-level redirect back from ``/authorize`` still does), ``Path=/``,
  and ``Secure`` whenever the issuer is https.
"""

from __future__ import annotations

import hashlib
import hmac
import logging
import math
import re
import threading
import time
from collections.abc import Callable
from dataclasses import dataclass, field

from ..auth.hashing import hash_secret as hash_password
from ..auth.hashing import spend_constant_time_miss, verify_secret
from ..i18n import define_messages
from .errors import OAuthError
from .secrets_util import new_secret
from .store import OAuthStore

logger = logging.getLogger("palaia_hub.oauth.login")

#: The owner-account rules, as the dashboard's first-run setup shows them (issue 718).
_T = define_messages(
    "oauth.login",
    {
        "en": {
            "username_missing": "the owner account needs a username.",
            "password_short": (
                "the owner password must be at least 12 characters. Fix: use a passphrase, "
                "or generate one with your password manager."
            ),
        },
        "de": {
            "username_missing": "Das Inhaber-Konto braucht einen Benutzernamen.",
            "password_short": (
                "Das Passwort muss mindestens 12 Zeichen lang sein. Lösung: nimm einen ganzen "
                "Satz als Passwort oder lass deinen Passwort-Manager eines erzeugen."
            ),
        },
        "es": {
            "username_missing": "La cuenta de propietario necesita un nombre de usuario.",
            "password_short": (
                "La contraseña debe tener al menos 12 caracteres. Solución: usa una frase "
                "como contraseña o genera una con tu gestor de contraseñas."
            ),
        },
        "fr": {
            "username_missing": "Le compte propriétaire a besoin d'un nom d'utilisateur.",
            "password_short": (
                "Le mot de passe doit faire au moins 12 caractères. Solution : utilise une "
                "phrase de passe, ou génère-en un avec ton gestionnaire de mots de passe."
            ),
        },
        "it": {
            "username_missing": "L'account del proprietario ha bisogno di un nome utente.",
            "password_short": (
                "La password deve avere almeno 12 caratteri. Soluzione: usa una frase come "
                "password, oppure generane una con il tuo gestore di password."
            ),
        },
    },
)

SESSION_COOKIE = "palaia_oauth_session"
CSRF_COOKIE = "palaia_oauth_csrf"
#: Issue #1444: the sign-in form's own double-submit cookie. Not
#: :data:`CSRF_COOKIE`, which belongs to a live session: loading the form in
#: one tab must not replace the token a signed-in dashboard in another tab uses.
LOGIN_CSRF_COOKIE = "palaia_oauth_login_csrf"
#: The dashboard opens the form by itself when a session ends, and it then
#: waits until someone comes back, so the cookie must outlast days. It carries
#: no authority: it only proves that the form came from this server.
LOGIN_CSRF_TTL_SECONDS = 365 * 24 * 60 * 60
#: Issue #345: binds an identity-provider sign-in to the browser that
#: started it. Set on ``/oauth/idp/start``, required back on the callback.
IDP_NONCE_COOKIE = "palaia_oauth_idp"
#: Marks a browser the owner signed in with. It opens nothing: the password is
#: still asked for, and wrong ones are counted for this browser alone. A new
#: password ends it.
KNOWN_BROWSER_COOKIE = "palaia_oauth_browser"
KNOWN_BROWSER_TTL_SECONDS = 365 * 24 * 60 * 60
CSRF_FIELD = "csrf_token"
#: The request header the double-submit token is echoed in by anything that
#: is not an HTML form — the dashboard's API client, and the sign-out call.
#: Lives here, with the cookie and the form field it is paired against, so
#: the whole double-submit contract reads in one place;
#: :mod:`palaia_hub.admin_session` re-exports it under the same name for the
#: middleware that enforces it.
CSRF_HEADER = "x-palaia-csrf"

#: How long a browser login session lives. Short by web-app standards
#: because its only job is to carry the operator from ``/login`` back to
#: ``/authorize`` and to spare them a password on the next client they
#: connect the same afternoon.
DEFAULT_SESSION_TTL_SECONDS = 12 * 3600

#: Failed-attempt throttle: after this many failures for one username, the
#: account stops accepting attempts for :data:`LOCKOUT_SECONDS`.
MAX_FAILED_ATTEMPTS = 8
LOCKOUT_SECONDS = 300


@dataclass
class _AttemptState:
    failures: int = 0
    locked_until: float = 0.0


@dataclass
class LoginThrottle:
    """In-memory failed-attempt counter, keyed by username.

    Thread-safe because login verification runs on a worker thread (argon2 is
    CPU-bound and must not block the event loop).
    """

    max_failures: int = MAX_FAILED_ATTEMPTS
    lockout_seconds: int = LOCKOUT_SECONDS
    #: Monotonic time source. Injectable so a test can cross a lockout window
    #: without sleeping through it; a lockout is deliberately measured on the
    #: monotonic clock so a wall-clock change cannot shorten one.
    clock: Callable[[], float] = time.monotonic
    _states: dict[str, _AttemptState] = field(default_factory=dict)
    _lock: threading.Lock = field(default_factory=threading.Lock)

    def check(self, username: str, *, now: float | None = None) -> None:
        """Raise if ``username`` is currently locked out."""
        moment = self.clock() if now is None else now
        with self._lock:
            state = self._states.get(username)
            if state is not None and state.locked_until > moment:
                remaining = math.ceil(state.locked_until - moment)
                raise OAuthError(
                    "access_denied",
                    f"too many failed sign-in attempts; try again in {remaining}s.",
                    status_code=429,
                    headers={"Retry-After": str(remaining)},
                )

    def record_failure(self, username: str, *, now: float | None = None) -> None:
        moment = self.clock() if now is None else now
        with self._lock:
            state = self._states.setdefault(username, _AttemptState())
            state.failures += 1
            if state.failures >= self.max_failures:
                state.locked_until = moment + self.lockout_seconds
                state.failures = 0
                logger.warning(
                    "locking sign-in for %r for %ds after repeated failures",
                    username,
                    self.lockout_seconds,
                )

    def record_success(self, username: str) -> None:
        with self._lock:
            self._states.pop(username, None)


class OwnerExistsError(Exception):
    """:func:`create_owner_password` found an owner account already there."""


def _check_owner_credentials(username: str, password: str) -> None:
    """The rules every owner account follows, however it is created.

    Raises:
        OAuthError: ``invalid_request`` for an empty username or a password
            below the minimum length. The minimum is deliberately modest and
            unopinionated beyond length: this account is reachable only where
            the operating mode says the hub is reachable, and a length floor
            is the one rule that is never wrong.
    """
    if not username.strip():
        raise OAuthError("invalid_request", _T.later("username_missing"))
    if len(password) < 12:
        raise OAuthError("invalid_request", _T.later("password_short"))


def set_owner_password(store: OAuthStore, username: str, password: str, *, now: int) -> None:
    """Create or replace the owner account — the terminal command's path.

    Raises:
        OAuthError: see :func:`_check_owner_credentials`.
    """
    _check_owner_credentials(username, password)
    store.set_owner(username.strip(), hash_password(password), now)
    logger.info("owner account set for %r (every existing login session was cleared)", username)


def create_owner_password(store: OAuthStore, username: str, password: str, *, now: int) -> None:
    """Create the owner account if the hub has none — the first-run path.

    Never replaces an existing account (issue #607): the existence check and
    the insert are one store transaction, so a concurrent first-run request
    that passed an earlier check still loses here.

    Raises:
        OAuthError: see :func:`_check_owner_credentials`.
        OwnerExistsError: an owner account exists already.
    """
    _check_owner_credentials(username, password)
    if not store.create_owner(username.strip(), hash_password(password), now):
        raise OwnerExistsError("this hub already has an owner account")
    logger.info("owner account created for %r", username)


def _browser_mark(nonce: str, password_hash: str) -> str:
    # The stored hash as the key: no secret of its own, and a new password
    # ends every mark.
    return hmac.new(password_hash.encode(), nonce.encode(), hashlib.sha256).hexdigest()


def _is_known_browser(cookie: str, password_hash: str) -> bool:
    nonce, _, mark = cookie.partition(".")
    return hmac.compare_digest(mark.encode(), _browser_mark(nonce, password_hash).encode())


def known_browser_cookie(store: OAuthStore, current: str) -> str | None:
    """The :data:`KNOWN_BROWSER_COOKIE` for a browser that just signed in:
    its ``current`` one while that counts, else a new one."""
    owner = store.get_owner()
    if owner is None:
        return None
    if _is_known_browser(current, owner[1]):
        return current
    nonce = new_secret()
    return f"{nonce}.{_browser_mark(nonce, owner[1])}"


def verify_owner_password(
    store: OAuthStore, username: str, password: str, *, throttle: LoginThrottle, browser: str = ""
) -> str:
    """Verify a sign-in attempt; return the account's username.

    ``browser`` is the request's :data:`KNOWN_BROWSER_COOKIE`. With a valid
    one, failed attempts are counted for that browser instead of the name.

    Raises:
        OAuthError: ``access_denied`` for a wrong username, a wrong password or
            a hub with no owner account yet — one message for all of them, so
            the form reveals nothing. A throttled name gets status 429 with a
            ``Retry-After`` header instead. Every name is counted and locked
            alike, whether or not it is an account, so that answer reveals
            nothing either (issue #1370).
    """
    owner = store.get_owner()
    counted = username
    # Looked at for every name, so that the time says nothing about the name.
    known = owner is not None and _is_known_browser(browser, owner[1])
    if owner is not None and known and username == owner[0]:
        counted = f"{username} in browser {browser[:8]}"
    throttle.check(counted)
    denied = OAuthError(
        "access_denied",
        "sign-in failed. Fix: check the username and password; the operator sets "
        "them with `palaia oauth set-password` (or the dashboard's first-run "
        "setup, while no account exists).",
        status_code=401,
    )
    if owner is None:
        # No account configured: cost the same as a real verify so the form
        # cannot be used to detect an un-provisioned hub.
        spend_constant_time_miss()
        throttle.record_failure(counted)
        raise denied
    stored_username, password_hash = owner
    if username != stored_username:
        spend_constant_time_miss()
        throttle.record_failure(counted)
        raise denied
    if not verify_secret(password, password_hash):
        throttle.record_failure(counted)
        raise denied
    throttle.record_success(counted)
    return stored_username


def new_csrf_token() -> str:
    """A fresh double-submit CSRF token."""
    return new_secret()


def csrf_matches(submitted: str, cookie: str) -> bool:
    """Is one of the tokens in :data:`CSRF_HEADER` the session's?

    The dashboard sends every one its browser holds, one from http and one from
    https (:mod:`palaia_hub.security.cookie_names`): behind a proxy that does
    not say it speaks https, the page cannot know which the hub reads. Another
    site can read neither.
    """
    if not cookie:
        return False
    return any(
        hmac.compare_digest(token.strip().encode(), cookie.encode())
        for token in submitted.split(",")
    )


_CSRF_TOKEN = re.compile(r"[A-Za-z0-9_-]{43}")


def login_csrf_token(cookie: str) -> str:
    """The token for a sign-in form: the browser's current one, else a fresh one.

    Every open form shares it, so loading the form again (a second tab, several
    redirects at once) leaves the forms already open valid.
    """
    return cookie if _CSRF_TOKEN.fullmatch(cookie) else new_csrf_token()


__all__ = [
    "CSRF_COOKIE",
    "CSRF_FIELD",
    "CSRF_HEADER",
    "DEFAULT_SESSION_TTL_SECONDS",
    "KNOWN_BROWSER_COOKIE",
    "KNOWN_BROWSER_TTL_SECONDS",
    "LOCKOUT_SECONDS",
    "LOGIN_CSRF_COOKIE",
    "LOGIN_CSRF_TTL_SECONDS",
    "MAX_FAILED_ATTEMPTS",
    "SESSION_COOKIE",
    "LoginThrottle",
    "OwnerExistsError",
    "create_owner_password",
    "csrf_matches",
    "known_browser_cookie",
    "login_csrf_token",
    "new_csrf_token",
    "set_owner_password",
    "verify_owner_password",
]
