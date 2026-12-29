"""Signing in to outside MCP servers on the owner's behalf (SPEC-706).

The owner clicks *Sign in* once in the dashboard, signs in at the server's
authorization server in the browser, and palaia keeps and refreshes the
tokens. :class:`UpstreamOAuth` holds that state; the protocol steps it runs
are in :mod:`palaia_hub.upstream.oauth_protocol`.

**No central service.** Every installation registers itself at each
authorization server: a client ID the owner entered (pre-registered), else
Dynamic Client Registration (RFC 7591) as a public client with PKCE. There
is no relay on a palaia domain and no Client ID Metadata Document, both of
which would need a service palaia runs for every installation.

**The redirect address** (:class:`ReturnAddress`) is the first of these the
hub has and the authorization server registers:

1. ``dashboard``: the owner opened the dashboard over HTTPS, so the browser
   returns to :data:`CALLBACK_PATH` there. Only that browser has to reach the
   address, so one of a private network (a tailnet's HTTPS name) works too.
2. ``public``: the hub has a public HTTPS address (Cloud and Open mode), so
   the browser returns to :data:`PUBLIC_RETURN_PATH` there. Nobody is signed
   in at that address, so it only keeps the answer with the sign-in it
   belongs to (:meth:`UpstreamOAuth.hold_answer`); the owner's dashboard,
   which waits for it, completes the sign-in
   (:meth:`UpstreamOAuth.complete_returned`).
3. ``paste``: the loopback address :data:`LOOPBACK_REDIRECT_URI` (RFC 8252
   section 7.3), where nothing listens: the browser shows that it cannot
   connect, and the owner pastes the address it shows into the dashboard
   (:meth:`UpstreamOAuth.complete_pasted`).

A client the owner registered by hand keeps the address it was registered
with as long as that one works: the authorization server accepts no other.

**What the owner confirmed.** The dashboard shows the issuer and the
resource discovery found, and sends them back with the client it saves and
with the sign-in it starts (:class:`Confirmed`). Both steps run discovery
again; when the server now names another issuer or resource, nothing is
stored or sent and the owner is asked again (:class:`SignInChangedError`).

**Pending sign-ins** are kept in memory, keyed by their ``state`` (32 random
bytes): the PKCE verifier, the issuer and its checked metadata, the
``resource``, the redirect address and an expiry. A ``state`` is used once:
every ``state`` of an answer that is a pending sign-in of this hub is taken
out of the table before anything else of the answer is checked, whatever
the outcome. An answer whose ``state`` is not one is refused before
anything else is looked at. Signing out, changing or removing the client,
a changed address and removing the server end the pending sign-ins of that
server, also one whose code exchange is under way.

**Tokens** live in the secret store's own table, per server and issuer
(:meth:`~palaia_hub.upstream.secrets.SecretStore.put_oauth_record`), never
in ``config.yaml``, a log line, an event or any REST response.

**Fail fast.** :class:`UpstreamOAuthAuth` puts the access token on every
request to the server, refreshes it shortly before it expires, and when no
usable token exists raises :class:`SignInNeededError` at once instead of
waiting for a browser: the tool call fails with "sign-in needed", and the
add-on shows it. One renewal runs per sign-in at a time; every request that
needs it waits for that one, with its own deadline of
:data:`RENEWAL_DEADLINE` counted from when it began to wait, and shares its
outcome. A token without a way to renew it is used until it expires.

**Step-up.** A ``403`` with ``insufficient_scope`` is recorded with the
scopes the server asked for; the dashboard asks the owner whether to sign
in again with them. palaia never widens a sign-in on its own.

**Known limit.** Tokens belong to the server entry, not to a client: every
AI app that may use the server's tools through palaia acts as the owner
there.
"""

from __future__ import annotations

import asyncio
import contextlib
import functools
import json
import logging
import secrets
import time
from collections import Counter
from collections.abc import AsyncGenerator, Callable, Mapping, Sequence
from dataclasses import dataclass, field, replace
from typing import Any, Literal
from urllib.parse import parse_qsl, urlsplit

import httpx

from ..credentials.addresses import Resolver, system_resolve
from ..i18n import Text, define_messages
from .oauth_protocol import (
    TOKEN_TIMEOUT,
    AuthorizationResponseError,
    ClientRegistration,
    Discovery,
    NeedsClientError,
    OAuthError,
    RefreshRejectedError,
    RegistrationRefusedError,
    ServerMetadata,
    TokenSet,
    authorization_url,
    check_authorization_response,
    discover,
    encode,
    exchange_code,
    host_header_matches,
    is_loopback_host,
    is_unambiguous_path,
    parse_challenge,
    pkce_pair,
    refresh,
    register_client,
    resource_matches,
    secret_auth_method,
    server_from_json,
    server_to_json,
    sign_in_client,
)
from .secrets import SecretStore, SecretStoreError

logger = logging.getLogger("palaia_hub.upstream.oauth")

#: Where the authorization server sends the browser back on a hub whose
#: dashboard has an HTTPS address. Under ``/api/`` so the dashboard's own
#: sign-in protects it; a ``GET``, which the cross-site guard lets through
#: (the browser arrives from the authorization server's site).
CALLBACK_PATH = "/api/gateway/upstream-oauth/callback"

#: Where the browser returns to on the hub's public address. Under
#: ``/oauth``, which the cloud entry lets through (SPEC-205), and without a
#: session: it keeps the answer, and completes nothing.
PUBLIC_RETURN_PATH = "/oauth/upstream/callback"

#: The loopback redirect for a hub without an HTTPS address (RFC 8252
#: section 7.3). Nothing listens there: the owner pastes the address the
#: browser lands on into the dashboard.
LOOPBACK_HOST = "127.0.0.1"
LOOPBACK_PORT = 47863
LOOPBACK_PATH = "/palaia/oauth/callback"
LOOPBACK_REDIRECT_URI = f"http://{LOOPBACK_HOST}:{LOOPBACK_PORT}{LOOPBACK_PATH}"

#: How long a started sign-in waits for its answer.
FLOW_TTL_SECONDS = 600.0
#: How long a client registered for a sign-in nobody finished is used again.
UNUSED_CLIENT_SECONDS = 6 * FLOW_TTL_SECONDS
#: The most sign-ins pending at once on one hub (one per server is kept).
MAX_PENDING_FLOWS = 32
#: An access token this close to its expiry is refreshed before it is used.
EXPIRY_MARGIN_SECONDS = 60.0
#: The longest a request waits for a renewed token, counted from when it
#: began to wait (also for a renewal another request started).
RENEWAL_DEADLINE = TOKEN_TIMEOUT + 1

_T = define_messages(
    "upstream_oauth",
    {
        "en": {
            "none_waiting": (
                "no sign-in is waiting here any more (it expired, was ended, or palaia "
                "restarted). Start the sign-in again."
            ),
            "not_signed_in": "Not signed in yet.",
            "signed_out": "Signed out.",
            "expired_no_renewal": "The sign-in expired and the server gave no way to renew it.",
            "no_longer_accepted": "The server no longer accepts palaia's sign-in. Sign in again.",
            "address_changed": (
                "The address of this add-on changed, so palaia removed its sign-in. Sign in again."
            ),
            "step_up": "The server asks for more access than you granted.",
            "signed_in_at": "Signed in at {issuer}.",
            "empty_client_id": "a client ID cannot be empty.",
            "unknown_answer": (
                "this sign-in answer belongs to no sign-in palaia started (or it was used "
                "already); palaia ignored it. Start the sign-in again."
            ),
            "unknown_pasted": (
                "this address belongs to no sign-in palaia started for this add-on (or it "
                "was used already). Start the sign-in again and paste the new address."
            ),
            "no_state": "the sign-in answer carries no state; palaia ignored it.",
            "twice": "the sign-in answer carries {name!r} twice; palaia ignored it.",
            "twice_again": (
                "the sign-in answer carries {name!r} twice; palaia ignored it. "
                "Start the sign-in again."
            ),
            "expired": "this sign-in took too long and has expired. Start the sign-in again.",
            "for_pasted_address": (
                "this sign-in was started for the address you paste in; palaia ignored "
                "this answer. Start the sign-in again."
            ),
            "ended_meanwhile": (
                "this sign-in was ended while it finished (signed out, or the client or "
                "the address changed); palaia did not keep it. Start the sign-in again."
            ),
            "ended_while_starting": (
                "this sign-in was ended while it started (signed out, or the client or "
                "the address changed); palaia did not keep it. Start the sign-in again."
            ),
            "needs_client": (
                "{issuer} does not let palaia register itself. Register palaia "
                "there yourself with the redirect address {redirect}, then enter the "
                "client ID it gives you."
            ),
            "sign_in_changed": (
                "{server_url} now signs in at {issuer} (for "
                "{resource}), not where you confirmed ({confirmed}). palaia "
                "stored and sent nothing; check the sign-in again."
            ),
        },
        "de": {
            "none_waiting": (
                "Hier wartet keine Anmeldung mehr (sie ist abgelaufen, wurde beendet, oder "
                "palaia wurde neu gestartet). Starte die Anmeldung neu."
            ),
            "not_signed_in": "Noch nicht angemeldet.",
            "signed_out": "Abgemeldet.",
            "expired_no_renewal": (
                "Die Anmeldung ist abgelaufen, und der Server bietet keine Möglichkeit, sie "
                "zu erneuern."
            ),
            "no_longer_accepted": (
                "Der Server akzeptiert die Anmeldung von palaia nicht mehr. Melde dich neu an."
            ),
            "address_changed": (
                "Die Adresse dieses Add-ons hat sich geändert, deshalb hat palaia die "
                "Anmeldung entfernt. Melde dich neu an."
            ),
            "step_up": "Der Server verlangt mehr Zugriff, als du erteilt hast.",
            "signed_in_at": "Angemeldet bei {issuer}.",
            "empty_client_id": "Die Client-ID darf nicht leer sein.",
            "unknown_answer": (
                "Diese Anmeldeantwort gehört zu keiner Anmeldung, die palaia gestartet hat "
                "(oder sie wurde schon benutzt); palaia hat sie ignoriert. Starte die "
                "Anmeldung neu."
            ),
            "unknown_pasted": (
                "Diese Adresse gehört zu keiner Anmeldung, die palaia für dieses Add-on "
                "gestartet hat (oder sie wurde schon benutzt). Starte die Anmeldung neu und "
                "füge die neue Adresse ein."
            ),
            "no_state": "Die Anmeldeantwort enthält keinen state; palaia hat sie ignoriert.",
            "twice": "Die Anmeldeantwort enthält {name!r} doppelt; palaia hat sie ignoriert.",
            "twice_again": (
                "Die Anmeldeantwort enthält {name!r} doppelt; palaia hat sie ignoriert. "
                "Starte die Anmeldung neu."
            ),
            "expired": "Diese Anmeldung hat zu lange gedauert und ist abgelaufen. Starte sie neu.",
            "for_pasted_address": (
                "Diese Anmeldung wurde für die Adresse gestartet, die du einfügst; palaia hat "
                "diese Antwort ignoriert. Starte die Anmeldung neu."
            ),
            "ended_meanwhile": (
                "Diese Anmeldung wurde beendet, während sie abgeschlossen wurde (abgemeldet "
                "oder Client bzw. Adresse geändert); palaia hat sie nicht behalten. Starte "
                "die Anmeldung neu."
            ),
            "ended_while_starting": (
                "Diese Anmeldung wurde beendet, während sie begann (abgemeldet oder Client "
                "bzw. Adresse geändert); palaia hat sie nicht behalten. Starte die Anmeldung "
                "neu."
            ),
            "needs_client": (
                "{issuer} lässt nicht zu, dass palaia sich selbst registriert. Registriere "
                "palaia dort selbst mit der Weiterleitungsadresse {redirect} und gib dann die "
                "Client-ID ein, die du bekommst."
            ),
            "sign_in_changed": (
                "{server_url} meldet jetzt bei {issuer} an (für {resource}), nicht dort, wo du "
                "bestätigt hast ({confirmed}). palaia hat nichts gespeichert oder gesendet; "
                "prüf die Anmeldung noch einmal."
            ),
        },
        "es": {
            "none_waiting": (
                "Aquí ya no espera ningún inicio de sesión (caducó, se terminó o palaia se "
                "reinició). Empieza el inicio de sesión de nuevo."
            ),
            "not_signed_in": "Aún no se ha iniciado sesión.",
            "signed_out": "Sesión cerrada.",
            "expired_no_renewal": (
                "El inicio de sesión caducó y el servidor no ofrece forma de renovarlo."
            ),
            "no_longer_accepted": (
                "El servidor ya no acepta el inicio de sesión de palaia. Inicia sesión de nuevo."
            ),
            "address_changed": (
                "La dirección de este complemento cambió, así que palaia quitó su inicio de "
                "sesión. Vuelve a iniciar sesión."
            ),
            "step_up": "El servidor pide más acceso del que concediste.",
            "signed_in_at": "Sesión iniciada en {issuer}.",
            "empty_client_id": "El ID de cliente no puede estar vacío.",
            "unknown_answer": (
                "Esta respuesta de inicio de sesión no pertenece a ningún inicio de sesión "
                "que palaia haya empezado (o ya se usó); palaia la ignoró. Empieza de nuevo."
            ),
            "unknown_pasted": (
                "Esta dirección no pertenece a ningún inicio de sesión que palaia haya "
                "empezado para este complemento (o ya se usó). Empieza de nuevo y pega la "
                "nueva dirección."
            ),
            "no_state": "La respuesta de inicio de sesión no trae state; palaia la ignoró.",
            "twice": "La respuesta de inicio de sesión trae {name!r} dos veces; palaia la ignoró.",
            "twice_again": (
                "La respuesta de inicio de sesión trae {name!r} dos veces; palaia la ignoró. "
                "Empieza de nuevo."
            ),
            "expired": "Este inicio de sesión tardó demasiado y caducó. Empieza de nuevo.",
            "for_pasted_address": (
                "Este inicio de sesión se empezó para la dirección que pegas; palaia ignoró "
                "esta respuesta. Empieza de nuevo."
            ),
            "ended_meanwhile": (
                "Este inicio de sesión terminó mientras se completaba (se cerró la sesión o "
                "cambió el cliente o la dirección); palaia no lo guardó. Empieza de nuevo."
            ),
            "ended_while_starting": (
                "Este inicio de sesión terminó mientras empezaba (se cerró la sesión o "
                "cambió el cliente o la dirección); palaia no lo guardó. Empieza de nuevo."
            ),
            "needs_client": (
                "{issuer} no deja que palaia se registre sola. Registra palaia allí tú mismo "
                "con la dirección de redirección {redirect} y luego introduce el ID de "
                "cliente que te den."
            ),
            "sign_in_changed": (
                "{server_url} ahora inicia sesión en {issuer} (para {resource}), no donde "
                "confirmaste ({confirmed}). palaia no guardó ni envió nada; comprueba el "
                "inicio de sesión de nuevo."
            ),
        },
        "fr": {
            "none_waiting": (
                "Plus aucune connexion n'attend ici (elle a expiré, a été arrêtée, ou palaia a "
                "redémarré). Relance la connexion."
            ),
            "not_signed_in": "Pas encore connecté.",
            "signed_out": "Déconnecté.",
            "expired_no_renewal": (
                "La connexion a expiré et le serveur ne donne aucun moyen de la renouveler."
            ),
            "no_longer_accepted": (
                "Le serveur n'accepte plus la connexion de palaia. Reconnecte-toi."
            ),
            "address_changed": (
                "L'adresse de ce module a changé, donc palaia a supprimé sa connexion. "
                "Reconnecte-toi."
            ),
            "step_up": "Le serveur demande plus d'accès que tu n'en as accordé.",
            "signed_in_at": "Connecté chez {issuer}.",
            "empty_client_id": "L'identifiant client ne peut pas être vide.",
            "unknown_answer": (
                "Cette réponse de connexion n'appartient à aucune connexion que palaia a "
                "lancée (ou elle a déjà servi) ; palaia l'a ignorée. Relance la connexion."
            ),
            "unknown_pasted": (
                "Cette adresse n'appartient à aucune connexion que palaia a lancée pour ce "
                "module (ou elle a déjà servi). Relance la connexion et colle la nouvelle "
                "adresse."
            ),
            "no_state": "La réponse de connexion ne contient pas de state ; palaia l'a ignorée.",
            "twice": ("La réponse de connexion contient {name!r} deux fois ; palaia l'a ignorée."),
            "twice_again": (
                "La réponse de connexion contient {name!r} deux fois ; palaia l'a ignorée. "
                "Relance la connexion."
            ),
            "expired": "Cette connexion a pris trop de temps et a expiré. Relance la connexion.",
            "for_pasted_address": (
                "Cette connexion a été lancée pour l'adresse que tu colles ; palaia a ignoré "
                "cette réponse. Relance la connexion."
            ),
            "ended_meanwhile": (
                "Cette connexion s'est terminée pendant qu'elle aboutissait (déconnexion, ou "
                "client ou adresse modifiés) ; palaia ne l'a pas conservée. Relance la "
                "connexion."
            ),
            "ended_while_starting": (
                "Cette connexion s'est terminée pendant qu'elle démarrait (déconnexion, ou "
                "client ou adresse modifiés) ; palaia ne l'a pas conservée. Relance la "
                "connexion."
            ),
            "needs_client": (
                "{issuer} ne permet pas à palaia de s'enregistrer lui-même. Enregistre palaia "
                "toi-même là-bas avec l'adresse de redirection {redirect}, puis saisis "
                "l'identifiant client que tu obtiens."
            ),
            "sign_in_changed": (
                "{server_url} se connecte maintenant chez {issuer} (pour {resource}), et non "
                "là où tu as confirmé ({confirmed}). palaia n'a rien enregistré ni envoyé ; "
                "vérifie de nouveau la connexion."
            ),
        },
        "it": {
            "none_waiting": (
                "Qui non c'è più nessun accesso in attesa (è scaduto, è stato terminato o "
                "palaia è stata riavviata). Riavvia l'accesso."
            ),
            "not_signed_in": "Non ancora acceduto.",
            "signed_out": "Disconnesso.",
            "expired_no_renewal": (
                "L'accesso è scaduto e il server non offre un modo per rinnovarlo."
            ),
            "no_longer_accepted": (
                "Il server non accetta più l'accesso di palaia. Accedi di nuovo."
            ),
            "address_changed": (
                "L'indirizzo di questo componente è cambiato, quindi palaia ne ha rimosso "
                "l'accesso. Accedi di nuovo."
            ),
            "step_up": "Il server chiede più accesso di quello che hai concesso.",
            "signed_in_at": "Accesso effettuato su {issuer}.",
            "empty_client_id": "L'ID client non può essere vuoto.",
            "unknown_answer": (
                "Questa risposta di accesso non appartiene a nessun accesso avviato da palaia "
                "(oppure è già stata usata); palaia l'ha ignorata. Riavvia l'accesso."
            ),
            "unknown_pasted": (
                "Questo indirizzo non appartiene a nessun accesso avviato da palaia per questo "
                "componente (oppure è già stato usato). Riavvia l'accesso e incolla il nuovo "
                "indirizzo."
            ),
            "no_state": "La risposta di accesso non contiene state; palaia l'ha ignorata.",
            "twice": "La risposta di accesso contiene {name!r} due volte; palaia l'ha ignorata.",
            "twice_again": (
                "La risposta di accesso contiene {name!r} due volte; palaia l'ha ignorata. "
                "Riavvia l'accesso."
            ),
            "expired": "Questo accesso ha impiegato troppo tempo ed è scaduto. Riavvialo.",
            "for_pasted_address": (
                "Questo accesso è stato avviato per l'indirizzo che incolli; palaia ha "
                "ignorato questa risposta. Riavvia l'accesso."
            ),
            "ended_meanwhile": (
                "Questo accesso è terminato mentre si completava (disconnessione, oppure "
                "client o indirizzo cambiati); palaia non l'ha conservato. Riavvia l'accesso."
            ),
            "ended_while_starting": (
                "Questo accesso è terminato mentre iniziava (disconnessione, oppure client "
                "o indirizzo cambiati); palaia non l'ha conservato. Riavvia l'accesso."
            ),
            "needs_client": (
                "{issuer} non permette a palaia di registrarsi da solo. Registra palaia lì "
                "tu stesso con l'indirizzo di reindirizzamento {redirect}, poi inserisci l'ID "
                "client che ti viene dato."
            ),
            "sign_in_changed": (
                "{server_url} ora accede su {issuer} (per {resource}), non dove hai confermato "
                "({confirmed}). palaia non ha salvato né inviato nulla; controlla di nuovo "
                "l'accesso."
            ),
        },
    },
)

#: Why an add-on whose address was changed needs a new sign-in (English; the
#: sign-in state keeps a :class:`~palaia_hub.i18n.Text` for the dashboard).
ADDRESS_CHANGED_DETAIL = _T.later("address_changed").render("en")

#: Record kinds in the secret store's sign-in table.
CLIENT_RECORD = "client"
TOKENS_RECORD = "tokens"

SignInStateName = Literal["signed_in", "sign_in_needed", "step_up_needed"]


def _english(text: str | Text) -> str:
    """``text`` in English, for logs and the agent-facing errors."""
    return text.render("en") if isinstance(text, Text) else text


class SignInNeededError(RuntimeError):
    """No usable sign-in for this server: the owner signs in again in the
    dashboard. Raised before any request is sent, so nothing waits."""


class SignInUnavailableError(RuntimeError):
    """The sign-in could not be refreshed just now (the authorization
    server is unreachable); the stored sign-in is kept."""


class UnknownSignInError(OAuthError):
    """An answer whose ``state`` is no pending sign-in of this hub."""


class SignInChangedError(OAuthError):
    """Discovery now finds another issuer or resource than the owner
    confirmed: nothing was stored or sent, the owner looks again."""


@dataclass(frozen=True, slots=True)
class Confirmed:
    """The issuer and resource the dashboard showed the owner
    (:class:`SignInOptions`), sent back with the step they confirmed."""

    issuer: str
    resource: str


@dataclass(frozen=True, slots=True)
class SignInState:
    """One server's sign-in as the dashboard shows it — no token in it."""

    state: SignInStateName
    issuer: str | None
    scopes: tuple[str, ...]
    step_up_scopes: tuple[str, ...]
    expires_at: float | None
    client: str | None
    detail: str
    #: ``detail`` in the dashboard's language, where palaia wrote it.
    detail_text: Text | None = None

    @property
    def localized_detail(self) -> str:
        """``detail`` in the language of the request being served."""
        return str(self.detail_text) if self.detail_text is not None else self.detail


#: How the browser's return completes a sign-in; see the module docstring.
ReturnVia = Literal["dashboard", "public", "paste"]


@dataclass(frozen=True, slots=True)
class ReturnAddress:
    """A redirect address, and how a sign-in that ends there completes."""

    uri: str
    via: ReturnVia


PASTE_RETURN = ReturnAddress(LOOPBACK_REDIRECT_URI, "paste")


def https_origin(address: str | None) -> str | None:
    """``address`` as ``https://host[:port]``, or ``None`` when it is not a
    plain HTTPS address (user info, query and fragment included)."""
    if not address:
        return None
    try:
        parts = urlsplit(address.strip())
        port = parts.port
    except ValueError:
        return None
    if parts.scheme != "https" or not parts.hostname or "@" in parts.netloc:
        return None
    if parts.path not in ("", "/") or parts.query or parts.fragment:
        return None
    host = f"[{parts.hostname}]" if ":" in parts.hostname else parts.hostname
    return f"https://{host}" + (f":{port}" if port not in (None, 443) else "")


@dataclass(frozen=True, slots=True)
class SignInOptions:
    """What the owner chooses from before a sign-in starts."""

    issuer: str
    resource: str
    offered_scopes: tuple[str, ...]
    default_scopes: tuple[str, ...]
    #: ``pre-registered``, ``dynamic`` or ``needs-client``.
    registration: str
    redirect_uri: str
    return_via: ReturnVia


@dataclass(frozen=True, slots=True)
class SignInStart:
    authorization_url: str
    redirect_uri: str
    return_via: ReturnVia
    expires_at: float


@dataclass(slots=True)
class _PendingFlow:
    key: str
    server: ServerMetadata
    registration: ClientRegistration
    redirect_uri: str
    return_via: ReturnVia
    code_verifier: str
    resource: str
    scopes: tuple[str, ...]
    expires_at: float
    #: The server's pending-sign-in epoch at start; see :attr:`UpstreamOAuth._flow_epochs`.
    epoch: int = 0
    #: The answer that arrived at the hub's public address, until the
    #: owner's dashboard completes the sign-in from it.
    answer: tuple[tuple[str, str], ...] | None = None


@dataclass(slots=True)
class _Stored:
    issuer: str
    tokens: TokenSet
    resource: str
    server: ServerMetadata
    requested: tuple[str, ...]
    extra: dict[str, Any] = field(default_factory=dict)


class UpstreamOAuth:
    """Sign-ins to outside servers: options, start, answer, tokens.

    Args:
        store: the encrypted secret store.
        public_base: the hub's public address now, or ``None`` — read at
            every sign-in; used only when it is an HTTPS one.
        http_client: makes the client for one sign-in step of the server
            at the address it is given; by default
            :func:`~palaia_hub.upstream.oauth_protocol.sign_in_client`.
        resolve: how the default client resolves host names; a test
            passes its own.
        clock: the time, for expiry.
    """

    def __init__(
        self,
        store: SecretStore,
        *,
        public_base: Callable[[], str | None] = lambda: None,
        http_client: Callable[[str], httpx.AsyncClient] | None = None,
        resolve: Resolver = system_resolve,
        clock: Callable[[], float] = time.time,
    ) -> None:
        self._store = store
        self._public_base = public_base
        self._http_client: Callable[[str], httpx.AsyncClient] = http_client or (
            lambda server_url: sign_in_client(server_url, resolve=resolve)
        )
        self._clock = clock
        self._flows: dict[str, _PendingFlow] = {}
        #: Per server, the renewal running now and the sign-in it renews;
        #: every request that needs a renewal of that sign-in waits for it.
        self._renewals: dict[str, tuple[int, asyncio.Task[str]]] = {}
        #: Per server, which of its pending sign-ins may still finish. A
        #: sign-out, a client changed or removed, a changed address and a
        #: removed server move it on: a sign-in started before, even one
        #: whose code exchange is under way, keeps nothing.
        self._flow_epochs: dict[str, int] = {}
        #: Per server, how many answers are being checked right now: such a
        #: sign-in has left :attr:`_flows` but is neither done nor refused.
        self._finishing: Counter[str] = Counter()
        #: Per server, the sign-in completed last and the one refused last
        #: (with why), each by its ``expires_at``: what a dashboard that asks
        #: after the event is told (:meth:`complete_returned`).
        self._completed: dict[str, float] = {}
        self._refused: dict[str, tuple[float, str | Text]] = {}
        #: Clients registered for a sign-in that is not complete, by server,
        #: issuer and return address: a start after it uses them again
        #: instead of registering one more. Each with when it was made: the
        #: service may drop a client nobody uses.
        self._unused_clients: dict[tuple[str, str, str], tuple[ClientRegistration, float]] = {}
        self._step_up: dict[str, tuple[str, ...]] = {}
        self._reasons: dict[str, str | Text] = {}
        #: Per server, which sign-in is current. A new sign-in, a sign-out,
        #: a changed address, a lost sign-in and a removed server each move
        #: it on; a request or renewal begun under an earlier one neither
        #: sends nor stores a token (:meth:`access_token`).
        self._generations: dict[str, int] = {}
        #: Called with a server's key when its sign-in changed during a
        #: request (lost, or more access asked for), so its status and
        #: mounts can follow. The owner's own steps (sign in, sign out) are
        #: followed by the routes that run them.
        self.on_change: Callable[[str], None] | None = None

    # ------------------------------------------------------------ redirect

    def return_addresses(self, dashboard: str | None) -> list[ReturnAddress]:
        """The redirect addresses a sign-in started now can use, the one that
        asks least of the owner first. ``dashboard`` is the origin the owner
        has the dashboard open at."""
        found = []
        if (origin := https_origin(dashboard)) is not None:
            found.append(ReturnAddress(origin + CALLBACK_PATH, "dashboard"))
        if (public := self._public_return()) is not None:
            found.append(public)
        return [*found, PASTE_RETURN]

    def _public_return(self) -> ReturnAddress | None:
        origin = https_origin(self._public_base())
        return ReturnAddress(origin + PUBLIC_RETURN_PATH, "public") if origin else None

    def _registered_return(self, registration: ClientRegistration | None) -> ReturnAddress | None:
        """The address a client the owner registered by hand returns to, if
        that still leads to this hub."""
        if registration is None or registration.source != "pre-registered":
            return None
        uri = registration.redirect_uri
        if uri == PASTE_RETURN.uri:
            return PASTE_RETURN
        if uri.startswith("https://") and uri.endswith(CALLBACK_PATH):
            return ReturnAddress(uri, "dashboard")
        public = self._public_return()
        return public if public is not None and public.uri == uri else None

    # ------------------------------------------------------------ state

    def state(self, key: str) -> SignInState:
        stored = self._load(key)
        if stored is None:
            reason = self._reasons.get(key, _T.later("not_signed_in"))
            return SignInState(
                state="sign_in_needed",
                issuer=None,
                scopes=(),
                step_up_scopes=(),
                expires_at=None,
                client=None,
                detail=_english(reason),
                detail_text=reason if isinstance(reason, Text) else None,
            )
        registration = self._registration(key, stored.issuer)
        step_up = self._step_up.get(key, ())
        detail_text = (
            _T.later("step_up") if step_up else _T.later("signed_in_at", issuer=stored.issuer)
        )
        return SignInState(
            state="step_up_needed" if step_up else "signed_in",
            issuer=stored.issuer,
            scopes=stored.tokens.scopes,
            step_up_scopes=step_up,
            expires_at=stored.tokens.expires_at,
            client=registration.source if registration is not None else None,
            detail=_english(detail_text),
            detail_text=detail_text,
        )

    def is_signed_in(self, key: str) -> bool:
        return self._load(key) is not None

    def generation(self, key: str) -> int:
        """Which sign-in of ``key`` is current; see :attr:`_generations`."""
        return self._generations.get(key, 0)

    def _next_generation(self, key: str) -> None:
        self._generations[key] = self.generation(key) + 1

    def check_target(self, key: str, url: str, *, host: str | None = None) -> None:
        """Refuse to send the sign-in of ``key`` to ``url`` unless ``url`` is
        the server it was made for.

        The token is bound to the resource it was asked for (RFC 8707): the
        same origin, and a path the resource covers on a segment boundary
        (:func:`~palaia_hub.upstream.oauth_protocol.resource_matches`). It
        travels over HTTPS only, plain HTTP only to a server on this machine.
        An address changed after the sign-in therefore never receives it.
        A path a server on the way could read differently (a dot segment,
        an encoded slash or dot, a backslash) is refused before that
        comparison, and so is a ``host`` header (the request's ``Host``)
        that names another host than ``url``: a reverse proxy would route
        by it.

        Raises:
            SignInNeededError: ``url`` is not that server, or not HTTPS.
        """
        stored = self._load(key)
        if stored is None:
            return
        parts = urlsplit(url)
        if host is not None and not host_header_matches(url, host):
            logger.warning(
                "did not send the sign-in of %r: its Host header %r is not the host of %s",
                key,
                host,
                f"{parts.scheme}://{parts.netloc}",
            )
            raise SignInNeededError(
                f"this add-on sets a Host header ({host}) that is not the host of its "
                "address, so palaia does not send the sign-in. Remove the Host header "
                "from the add-on's settings."
            )
        secure = parts.scheme == "https" or (
            parts.scheme == "http" and is_loopback_host((parts.hostname or "").lower())
        )
        if not secure or not is_unambiguous_path(url) or not resource_matches(stored.resource, url):
            logger.warning(
                "did not send the sign-in of %r to %s: it was made for %s",
                key,
                f"{parts.scheme}://{parts.netloc}{parts.path}",
                stored.resource,
            )
            raise SignInNeededError(
                f"the sign-in was made for {stored.resource}, not for this address; "
                "sign in again on the Add-ons page."
            )

    # ------------------------------------------------------------ storage

    def _load(self, key: str) -> _Stored | None:
        issuers = self._store.oauth_issuers(key, TOKENS_RECORD)
        if not issuers:
            return None
        issuer = issuers[0][0]
        raw = self._store.oauth_record(key, issuer, TOKENS_RECORD)
        if raw is None:
            return None
        try:
            data = json.loads(raw)
            return _Stored(
                issuer=issuer,
                tokens=TokenSet.from_json(data["tokens"]),
                resource=str(data["resource"]),
                server=server_from_json(data["server"]),
                requested=tuple(data.get("requested") or ()),
            )
        except (KeyError, TypeError, ValueError):
            logger.warning("the stored sign-in of %r is unreadable; it needs a new sign-in", key)
            return None

    @staticmethod
    def _encode(stored: _Stored) -> str:
        return encode(
            {
                "tokens": stored.tokens.to_json(),
                "resource": stored.resource,
                "server": server_to_json(stored.server),
                "requested": list(stored.requested),
            }
        )

    def _save(self, key: str, stored: _Stored) -> None:
        self._store.put_oauth_record(key, stored.issuer, TOKENS_RECORD, self._encode(stored))

    def _registration(self, key: str, issuer: str) -> ClientRegistration | None:
        raw = self._store.oauth_record(key, issuer, CLIENT_RECORD)
        if raw is None:
            return None
        try:
            return ClientRegistration.from_json(json.loads(raw))
        except (KeyError, TypeError, ValueError):
            return None

    def _last_scopes(self, key: str, issuer: str) -> tuple[str, ...] | None:
        raw = self._store.oauth_record(key, issuer, CLIENT_RECORD)
        if raw is None:
            return None
        try:
            scopes = json.loads(raw).get("last_scopes")
        except ValueError:
            return None
        return tuple(scopes) if isinstance(scopes, list) else None

    def _save_registration(
        self, key: str, issuer: str, registration: ClientRegistration, scopes: Sequence[str] | None
    ) -> None:
        data = registration.to_json()
        if scopes is None:
            scopes = self._last_scopes(key, issuer)
        if scopes is not None:
            data["last_scopes"] = list(scopes)
        self._store.put_oauth_record(key, issuer, CLIENT_RECORD, encode(data))

    def _lost(self, key: str, reason: str | Text) -> None:
        """The sign-in of ``key`` no longer works: drop its tokens."""
        self._store.delete_oauth_records(key, record=TOKENS_RECORD)
        self._next_generation(key)
        self._reasons[key] = reason
        self._step_up.pop(key, None)
        logger.warning("the sign-in to %r needs renewing: %s", key, _english(reason))
        self._changed(key)

    def _changed(self, key: str) -> None:
        if self.on_change is not None:
            try:
                self.on_change(key)
            except Exception:  # noqa: BLE001 - a status hook must not break a request
                logger.exception("reacting to the sign-in change of %r failed", key)

    # ------------------------------------------------------------ owner steps

    async def options(
        self,
        key: str,
        server_url: str,
        *,
        preset: Sequence[str] | None = None,
        dashboard: str | None = None,
    ) -> SignInOptions:
        """Discover how to sign in to ``server_url`` and what to offer."""
        async with self._http_client(server_url) as client:
            discovery = await discover(client, server_url)
        issuer = discovery.server.issuer
        registration = self._registration(key, issuer)
        back = self._registered_return(registration) or self.return_addresses(dashboard)[0]
        if registration is not None and registration.source == "pre-registered":
            how = "pre-registered"
        elif discovery.server.registration_endpoint is not None:
            how = "dynamic"
        else:
            how = "needs-client"
        return SignInOptions(
            issuer=issuer,
            resource=discovery.resource,
            offered_scopes=tuple(
                dict.fromkeys([*discovery.offered_scopes, *self._step_up.get(key, ())])
            ),
            default_scopes=self._default_scopes(key, discovery, preset),
            registration=how,
            redirect_uri=back.uri,
            return_via=back.via,
        )

    def _default_scopes(
        self, key: str, discovery: Discovery, preset: Sequence[str] | None
    ) -> tuple[str, ...]:
        last = self._last_scopes(key, discovery.server.issuer)
        if last is not None:
            base: tuple[str, ...] = last
        elif preset is not None:
            base = tuple(preset)
        else:
            base = discovery.default_scopes
        step_up = self._step_up.get(key, ())
        # MCP step-up: the union of what was requested and what the server
        # now asks for — offered to the owner, never applied without them.
        return tuple(dict.fromkeys([*base, *step_up]))

    async def set_client(
        self,
        key: str,
        server_url: str,
        *,
        client_id: str,
        client_secret: str | None,
        confirmed: Confirmed | None = None,
        dashboard: str | None = None,
        paste: bool = False,
    ) -> str:
        """Keep a client the owner registered at the server's authorization
        server, for the issuer discovered now — which must be the one the
        owner ``confirmed``. With ``paste`` it is registered there with the
        address the owner pastes. Returns that issuer. Pending sign-ins of
        ``key`` end: they were started with the client this replaces."""
        if not client_id.strip():
            raise OAuthError(_T("empty_client_id"))
        async with self._http_client(server_url) as client:
            discovery = await discover(client, server_url)
        _check_confirmed(server_url, discovery, confirmed)
        server = discovery.server
        registration = ClientRegistration(
            client_id=client_id.strip(),
            client_secret=client_secret or None,
            auth_method=secret_auth_method(server) if client_secret else "none",
            redirect_uri=(PASTE_RETURN if paste else self.return_addresses(dashboard)[0]).uri,
            source="pre-registered",
        )
        self._save_registration(key, server.issuer, registration, None)
        self._end_flows(key)
        self._next_generation(key)
        logger.info("stored the client palaia uses for %r at %s", key, server.issuer)
        return server.issuer

    def remove_clients(self, key: str) -> int:
        """Forget every client of ``key`` (and with it, its sign-in)."""
        self._end_flows(key)
        self._next_generation(key)
        return self._store.delete_oauth_records(key)

    def _end_flows(self, key: str) -> None:
        """End every pending sign-in of ``key``, one finishing now too."""
        for state, flow in list(self._flows.items()):
            if flow.key == key:
                del self._flows[state]
        self._completed.pop(key, None)
        self._refused.pop(key, None)
        for client in [c for c in self._unused_clients if c[0] == key]:
            del self._unused_clients[client]
        self._flow_epochs[key] = self._flow_epochs.get(key, 0) + 1

    def holds_sign_in(self, key: str) -> bool:
        """Whether anything of a sign-in is kept for ``key``: its tokens or a
        client (one the owner entered may carry a client secret)."""
        return bool(
            self._store.oauth_issuers(key, TOKENS_RECORD)
            or self._store.oauth_issuers(key, CLIENT_RECORD)
        )

    async def start(
        self,
        key: str,
        server_url: str,
        *,
        scopes: Sequence[str],
        confirmed: Confirmed | None = None,
        dashboard: str | None = None,
        paste: bool = False,
    ) -> SignInStart:
        """Prepare a sign-in: discovery, registration, PKCE, ``state``. The
        issuer and resource found must be the ones the owner ``confirmed``.
        With ``paste`` it returns to the address the owner pastes, for a
        server that refuses the other ones only on its own page."""
        scopes = tuple(dict.fromkeys(scopes))
        # #1091: taken before the first await. A sign-out, new client or
        # changed address while discovery or registration runs ends this
        # sign-in: nothing of it is kept, and it can not finish later.
        generation = self.generation(key)
        epoch = self._flow_epochs.get(key, 0)
        async with self._http_client(server_url) as client:
            discovery = await discover(client, server_url)
            _check_confirmed(server_url, discovery, confirmed)
            registration, via = await self._registration_for(
                key, discovery.server, dashboard=dashboard, paste=paste, client=client
            )
        if generation != self.generation(key) or epoch != self._flow_epochs.get(key, 0):
            logger.info("did not start a sign-in to %r: it was ended while it started", key)
            raise UnknownSignInError(_T("ended_while_starting"))
        # A sign-in in use is renewed with the client it was made with: a new
        # client replaces that one only once its own sign-in is complete.
        current = self._load(key)
        known = self._registration(key, discovery.server.issuer)
        in_use = current is not None and current.issuer == discovery.server.issuer
        if in_use and registration != known:
            unused = (key, discovery.server.issuer, registration.redirect_uri)
            if self._unused_clients.get(unused, (None, 0.0))[0] != registration:
                self._unused_clients[unused] = (registration, self._clock())
        self._save_registration(
            key,
            discovery.server.issuer,
            known if in_use and known is not None else registration,
            scopes,
        )
        verifier, challenge = pkce_pair()
        state = secrets.token_urlsafe(32)
        now = self._clock()
        self._prune(now)
        for other_state, flow in list(self._flows.items()):
            if flow.key == key:
                del self._flows[other_state]
        while len(self._flows) >= MAX_PENDING_FLOWS:
            oldest = min(self._flows, key=lambda s: self._flows[s].expires_at)
            del self._flows[oldest]
        expires_at = now + FLOW_TTL_SECONDS
        self._flows[state] = _PendingFlow(
            key=key,
            server=discovery.server,
            registration=registration,
            redirect_uri=registration.redirect_uri,
            return_via=via,
            code_verifier=verifier,
            resource=discovery.resource,
            scopes=scopes,
            expires_at=expires_at,
            epoch=epoch,
        )
        logger.info("started a sign-in to %r at %s", key, discovery.server.issuer)
        return SignInStart(
            authorization_url=authorization_url(
                discovery.server,
                client_id=registration.client_id,
                redirect_uri=registration.redirect_uri,
                state=state,
                code_challenge=challenge,
                resource=discovery.resource,
                scopes=scopes,
            ),
            redirect_uri=registration.redirect_uri,
            return_via=via,
            expires_at=expires_at,
        )

    async def _registration_for(
        self,
        key: str,
        server: ServerMetadata,
        *,
        dashboard: str | None,
        paste: bool,
        client: httpx.AsyncClient,
    ) -> tuple[ClientRegistration, ReturnVia]:
        """The client for a sign-in started now, and how it returns. A server
        that refuses to register one return address is asked for the next."""
        known = self._registration(key, server.issuer)
        addresses = [PASTE_RETURN] if paste else self.return_addresses(dashboard)
        if known is not None and known.source == "pre-registered":
            back = self._registered_return(known) or addresses[0]
            return replace(known, redirect_uri=back.uri), back.via
        for back in addresses:
            if known is not None and known.redirect_uri == back.uri:
                return known, back.via
            unused = self._unused_clients.get((key, server.issuer, back.uri))
            if unused is not None and unused[1] + UNUSED_CLIENT_SECONDS > self._clock():
                return unused[0], back.via
            host = urlsplit(back.uri).hostname
            try:
                registration = await register_client(
                    client,
                    server,
                    redirect_uri=back.uri,
                    client_name="palaia" if back.via == "paste" else f"palaia ({host})",
                    loopback=back.via == "paste",
                )
            except NeedsClientError as exc:
                raise NeedsClientError(
                    _T("needs_client", issuer=server.issuer, redirect=back.uri)
                ) from exc
            except RegistrationRefusedError as exc:
                if back is addresses[-1]:
                    raise
                logger.info("trying another return address for %r: %s", key, exc.english())
                continue
            return registration, back.via
        raise AssertionError("the last return address registers or raises")  # pragma: no cover

    def _prune(self, now: float) -> None:
        for state, flow in list(self._flows.items()):
            if flow.expires_at <= now:
                del self._flows[state]

    def _claim(
        self,
        pairs: Sequence[tuple[str, str]],
        *,
        mine: Callable[[_PendingFlow], bool],
        unknown: str | None = None,
    ) -> tuple[_PendingFlow, dict[str, str]]:
        """The pending sign-in an answer belongs to, and the answer's values.

        Every ``state`` of the answer that is a pending sign-in ``mine``
        accepts is taken out of the table first: it is used once, whatever
        the rest of the answer holds (a repeated value refuses the answer
        after that). A ``state`` that is not one is left alone.
        """
        states = list(dict.fromkeys(value for name, value in pairs if name == "state"))
        claimed = [
            self._flows.pop(state)
            for state in states
            if state in self._flows and mine(self._flows[state])
        ]
        params: dict[str, str] = {}
        for name, value in pairs:
            if name in params:
                refusal = AuthorizationResponseError(
                    _T.later("twice_again" if claimed else "twice", name=name)
                )
                for flow in claimed:
                    self._note_refusal(flow, refusal)
                raise refusal
            params[name] = value
        if not states or not states[0]:
            raise UnknownSignInError(_T("no_state"))
        if not claimed:
            raise UnknownSignInError(unknown or _T("unknown_answer"))
        flow = claimed[0]
        if flow.expires_at <= self._clock():
            raise UnknownSignInError(_T("expired"))
        return flow, params

    async def complete_callback(self, pairs: Sequence[tuple[str, str]]) -> str:
        """Finish a sign-in from the query of the dashboard's callback (its
        name/value pairs, as they came). Returns the server's key."""
        flow, params = self._claim(pairs, mine=lambda flow: flow.return_via != "public")
        if flow.return_via == "paste":
            raise UnknownSignInError(_T("for_pasted_address"))
        return await self._finish(flow, params)

    async def complete_pasted(self, key: str, pasted: str) -> str:
        """Finish a loopback sign-in from the address the owner pasted.
        A ``state`` of another server, or of an HTTPS sign-in, is left
        alone: it stays usable there."""
        flow, params = self._claim(
            parse_pasted_address(pasted),
            mine=lambda flow: flow.key == key and flow.return_via == "paste",
            unknown=_T("unknown_pasted"),
        )
        return await self._finish(flow, params)

    def hold_answer(self, pairs: Sequence[tuple[str, str]]) -> None:
        """Keep an answer that arrived at the hub's public address with the
        pending sign-in its ``state`` names, for the owner's dashboard to
        complete. The first answer counts; a later one (the page reloaded, or
        the service's page opened again) changes nothing: the sign-in still
        waits for the dashboard, and the page says to go back there."""
        now = self._clock()
        for name, value in pairs:
            flow = self._flows.get(value) if name == "state" else None
            if flow is None or flow.return_via != "public" or flow.expires_at <= now:
                continue
            if flow.answer is None:
                flow.answer = tuple(pairs)
            return
        raise UnknownSignInError(_T("unknown_answer"))

    async def complete_returned(self, key: str, expires_at: float | None = None) -> bool:
        """Whether the sign-in of ``key`` a dashboard waits for is complete:
        finishes it from the answer that arrived at the hub's public address;
        ``False`` while none has.

        ``expires_at`` says which sign-in it waits for (:class:`SignInStart`).
        With it, one that is complete already stays complete for whoever asks
        again or only now — another dashboard, or this one after a lost
        answer — as does one a later sign-in replaced that is complete; and
        one that was refused says why. Raises when it can no longer finish."""
        if expires_at is not None:
            if expires_at <= self._completed.get(key, 0.0) and self.is_signed_in(key):
                return True
            refused = self._refused.get(key)
            if refused is not None and refused[0] == expires_at:
                raise OAuthError(refused[1])
        self._prune(self._clock())
        waiting = next(
            (f for f in self._flows.values() if f.key == key and f.return_via != "paste"), None
        )
        if waiting is None:
            if self._finishing[key]:
                return False
            raise UnknownSignInError(_T("none_waiting"))
        if waiting.answer is None:
            return False
        flow, params = self._claim(waiting.answer, mine=lambda flow: flow is waiting)
        await self._finish(flow, params)
        return True

    async def _finish(self, flow: _PendingFlow, params: Mapping[str, str]) -> str:
        """Check the answer and keep the tokens; what comes of it is told to
        every dashboard waiting for it (:meth:`complete_returned`)."""
        self._finishing[flow.key] += 1
        try:
            key = await self._exchange(flow, params)
        except (OAuthError, SecretStoreError) as exc:
            self._note_refusal(flow, exc)
            raise
        finally:
            self._finishing[flow.key] -= 1
        self._completed[key] = max(flow.expires_at, self._completed.get(key, 0.0))
        return key

    def _note_refusal(self, flow: _PendingFlow, exc: OAuthError | SecretStoreError) -> None:
        """Keep why ``flow`` failed for the dashboard waiting for it, and do
        not use its client again: it may be the reason."""
        self._unused_clients.pop((flow.key, flow.server.issuer, flow.redirect_uri), None)
        if flow.epoch == self._flow_epochs.get(flow.key, 0):
            self._refused[flow.key] = (flow.expires_at, exc.message)

    async def _exchange(self, flow: _PendingFlow, params: Mapping[str, str]) -> str:
        code = check_authorization_response(
            params, issuer=flow.server.issuer, iss_supported=flow.server.iss_supported
        )
        async with self._http_client(flow.resource) as client:
            tokens = await exchange_code(
                client,
                flow.server,
                flow.registration,
                code=code,
                code_verifier=flow.code_verifier,
                redirect_uri=flow.redirect_uri,
                resource=flow.resource,
                requested=flow.scopes,
                now=self._clock(),
            )
        if flow.epoch != self._flow_epochs.get(flow.key, 0):
            logger.info("did not keep a sign-in to %r: it was ended while it finished", flow.key)
            raise UnknownSignInError(_T("ended_meanwhile"))
        # One sign-in per server: one from an earlier issuer is replaced in
        # the same transaction, so a failed write keeps the one that worked.
        self._store.replace_oauth_record(
            flow.key,
            flow.server.issuer,
            TOKENS_RECORD,
            self._encode(
                _Stored(
                    issuer=flow.server.issuer,
                    tokens=tokens,
                    resource=flow.resource,
                    server=flow.server,
                    requested=flow.scopes,
                )
            ),
        )
        if self._registration(flow.key, flow.server.issuer) != flow.registration:
            self._save_registration(flow.key, flow.server.issuer, flow.registration, flow.scopes)
        self._next_generation(flow.key)
        self._step_up.pop(flow.key, None)
        self._reasons.pop(flow.key, None)
        logger.info("signed in to %r at %s", flow.key, flow.server.issuer)
        return flow.key

    def sign_out(self, key: str) -> bool:
        """Drop the tokens of ``key`` and end its pending sign-ins; its
        client registration is kept."""
        removed = self._store.delete_oauth_records(key, record=TOKENS_RECORD) > 0
        self._end_flows(key)
        self._next_generation(key)
        self._step_up.pop(key, None)
        self._reasons[key] = _T.later("signed_out")
        return removed

    def address_changed(self, key: str) -> bool:
        """The address of ``key`` changed: drop its sign-in, its pending
        sign-ins and the clients palaia registered there itself, so nothing
        made for the old address is used for the new one. A client the
        owner entered is kept: it is bound to its authorization server, not
        to the address. Whether a sign-in was dropped."""
        signed_in = self._store.delete_oauth_records(key, record=TOKENS_RECORD) > 0
        self._next_generation(key)
        for issuer, _when in self._store.oauth_issuers(key, CLIENT_RECORD):
            registration = self._registration(key, issuer)
            if registration is None or registration.source != "pre-registered":
                self._store.delete_oauth_records(key, issuer=issuer, record=CLIENT_RECORD)
        self._end_flows(key)
        self._step_up.pop(key, None)
        self._reasons[key] = _T.later("address_changed")
        if signed_in:
            logger.info("dropped the sign-in to %r: its address changed", key)
        return signed_in

    def forget(self, key: str) -> None:
        """The server is gone: drop everything kept for it."""
        self._store.delete_oauth_records(key)
        self._next_generation(key)
        self._end_flows(key)
        self._step_up.pop(key, None)
        self._reasons.pop(key, None)

    # ------------------------------------------------------------ tokens

    def _fresh(self, tokens: TokenSet) -> bool:
        return (
            tokens.expires_at is None or tokens.expires_at - EXPIRY_MARGIN_SECONDS > self._clock()
        )

    def _renewable(self, key: str, stored: _Stored) -> bool:
        return (
            stored.tokens.refresh_token is not None
            and self._registration(key, stored.issuer) is not None
        )

    def _same_sign_in(self, key: str, generation: int | None) -> None:
        """Raise unless ``generation`` (``None``: any) is the current one."""
        if generation is not None and generation != self.generation(key):
            raise SignInNeededError(
                "the sign-in of this add-on changed while the request was under way; "
                "palaia did not send it."
            )

    async def access_token(self, key: str, *, generation: int | None = None) -> str:
        """A usable access token for ``key``, renewed if it is about to expire.

        ``generation``: the sign-in the caller checked its address against
        (:meth:`generation`); a token of any other is never returned. A
        token the server gave no way to renew is used until it expires.

        Raises:
            SignInNeededError: nothing usable is stored, the renewal was
                refused, or the sign-in is no longer ``generation``.
            SignInUnavailableError: the renewal could not reach the server,
                or did not finish within :data:`RENEWAL_DEADLINE`.
        """
        self._same_sign_in(key, generation)
        current = self.generation(key)
        stored = self._load(key)
        if stored is None:
            raise SignInNeededError(_english(self._reasons.get(key, "not signed in")))
        tokens = stored.tokens
        if self._fresh(tokens):
            return tokens.access_token
        if not self._renewable(key, stored) and (
            tokens.expires_at is not None and tokens.expires_at > self._clock()
        ):
            return tokens.access_token
        return await self._renewed(key, stored, current)

    async def after_unauthorized(
        self, key: str, used: str, *, generation: int | None = None
    ) -> str:
        """The server refused ``used`` with ``401``: a renewed token, or raise.

        ``generation`` as in :meth:`access_token`: a sign-in made since
        ``used`` was sent is never sent to the address ``used`` went to."""
        self._same_sign_in(key, generation)
        current = self.generation(key)
        stored = self._load(key)
        if stored is None:
            raise SignInNeededError(_english(self._reasons.get(key, "not signed in")))
        if stored.tokens.access_token != used:
            return stored.tokens.access_token
        return await self._renewed(key, stored, current)

    async def _renewed(self, key: str, stored: _Stored, generation: int) -> str:
        """The token of the renewal of ``stored``, read in sign-in
        ``generation`` — one that is running for this sign-in, else a new
        one — within :data:`RENEWAL_DEADLINE` from now. Its outcome, a
        refusal too, is every waiter's."""
        running = self._renewals.get(key)
        if running is None or running[0] != generation:
            task = asyncio.get_running_loop().create_task(self._refresh(key, stored, generation))
            running = (generation, task)
            self._renewals[key] = running
            task.add_done_callback(functools.partial(self._renewal_done, key, running))
        try:
            async with asyncio.timeout(RENEWAL_DEADLINE):
                return await asyncio.shield(running[1])
        except TimeoutError as exc:
            logger.warning("renewing the sign-in to %r took too long", key)
            raise SignInUnavailableError("the token address did not answer in time") from exc

    def _renewal_done(
        self, key: str, entry: tuple[int, asyncio.Task[str]], task: asyncio.Task[str]
    ) -> None:
        if self._renewals.get(key) is entry:
            del self._renewals[key]
        if not task.cancelled():
            # Seen by its waiters, or by nobody when every one gave up.
            task.exception()

    async def _refresh(self, key: str, stored: _Stored, generation: int) -> str:
        """Renew ``stored``, read in sign-in ``generation``; run once per
        sign-in at a time (:meth:`_renewed`). It is renewed, and the renewed
        tokens are kept and returned, only while the sign-in is still that
        one: a sign-out, new sign-in or changed address before the task runs
        (#1091) or during the request to the token address must not bring
        the old sign-in back."""
        if generation != self.generation(key):
            logger.info("did not renew the sign-in of %r: it changed meanwhile", key)
            raise SignInNeededError(
                "the sign-in of this add-on changed before it was renewed; palaia did not renew it."
            )
        registration = self._registration(key, stored.issuer)
        if stored.tokens.refresh_token is None or registration is None:
            self._lost(key, _T.later("expired_no_renewal"))
            raise SignInNeededError("the sign-in expired")
        try:
            async with (
                asyncio.timeout(RENEWAL_DEADLINE),
                self._http_client(stored.resource) as client,
            ):
                tokens = await refresh(
                    client,
                    stored.server,
                    registration,
                    refresh_token=stored.tokens.refresh_token,
                    resource=stored.resource,
                    scopes=stored.tokens.scopes,
                    now=self._clock(),
                )
        except RefreshRejectedError as exc:
            if generation == self.generation(key):
                self._lost(key, exc.message)
            raise SignInNeededError(exc.english()) from exc
        except (OAuthError, TimeoutError) as exc:
            detail = (
                exc.english() if isinstance(exc, OAuthError) else str(exc)
            ) or "the token address did not answer in time"
            logger.warning("refreshing the sign-in to %r failed for now: %s", key, detail)
            raise SignInUnavailableError(detail) from exc
        if generation != self.generation(key):
            logger.info("dropped a renewed sign-in of %r: the sign-in changed meanwhile", key)
            raise SignInNeededError(
                "the sign-in of this add-on changed while it was renewed; palaia neither "
                "kept nor sent the renewed one."
            )
        stored.tokens = tokens
        try:
            self._save(key, stored)
        except (SecretStoreError, OSError) as exc:  # pragma: no cover - disk full
            logger.warning("could not keep the renewed sign-in of %r: %s", key, exc)
        logger.info("renewed the sign-in to %r", key)
        return tokens.access_token

    def rejected(self, key: str, *, generation: int | None = None) -> None:
        """The server refused even a renewed token (of ``generation``: a
        sign-in made since is left alone)."""
        if generation is not None and generation != self.generation(key):
            return
        self._lost(key, _T.later("no_longer_accepted"))

    def note_step_up(
        self, key: str, scopes: Sequence[str], *, generation: int | None = None
    ) -> None:
        """A ``403 insufficient_scope`` named ``scopes``: ask the owner."""
        if generation is not None and generation != self.generation(key):
            return
        stored = self._load(key)
        granted = set(stored.tokens.scopes) if stored is not None else set()
        missing = tuple(scope for scope in scopes if scope not in granted)
        if not missing or self._step_up.get(key) == missing:
            return
        self._step_up[key] = missing
        logger.info("%r asks for more access: %s", key, " ".join(missing))
        self._changed(key)

    def auth(self, key: str) -> UpstreamOAuthAuth:
        """The :class:`httpx.Auth` for the transport of ``key``."""
        return UpstreamOAuthAuth(self, key)


def parse_pasted_address(pasted: str) -> list[tuple[str, str]]:
    """The query (name/value pairs, as they came) of an address the owner
    pasted, if it is exactly palaia's loopback redirect address and a query:
    no user info, no other spelling of host or port, no fragment."""
    text = pasted.strip()
    parts = urlsplit(text)
    if (
        parts.scheme != "http"
        or parts.netloc != f"{LOOPBACK_HOST}:{LOOPBACK_PORT}"
        or parts.path != LOOPBACK_PATH
        or "#" in text
        or any(char.isspace() for char in text)
    ):
        raise AuthorizationResponseError(
            f"that is not the address the sign-in ended on. Paste the whole address from "
            f"the browser's address bar; it starts with {LOOPBACK_REDIRECT_URI}."
        )
    return parse_qsl(parts.query, keep_blank_values=True)


def _check_confirmed(server_url: str, discovery: Discovery, confirmed: Confirmed | None) -> None:
    """Refuse unless discovery found what the owner ``confirmed``."""
    if confirmed is None:
        return
    if discovery.server.issuer != confirmed.issuer or discovery.resource != confirmed.resource:
        logger.warning(
            "the sign-in of %s changed since it was shown: now %s for %s",
            server_url,
            discovery.server.issuer,
            discovery.resource,
        )
        raise SignInChangedError(
            _T(
                "sign_in_changed",
                server_url=server_url,
                issuer=discovery.server.issuer,
                resource=discovery.resource,
                confirmed=confirmed.issuer,
            )
        )


class UpstreamOAuthAuth(httpx.Auth):
    """Puts the sign-in's access token on every request to one server."""

    requires_request_body = True

    def __init__(self, oauth: UpstreamOAuth, key: str) -> None:
        self._oauth = oauth
        self._key = key

    def sync_auth_flow(self, request: httpx.Request) -> Any:  # pragma: no cover
        raise RuntimeError("the sign-in to an outside server works on the async client only")

    async def async_auth_flow(
        self, request: httpx.Request
    ) -> AsyncGenerator[httpx.Request, httpx.Response]:
        # One sign-in for the whole exchange: the address is checked against
        # it, and the token, the retry and any renewal belong to it (SPEC-706).
        generation = self._oauth.generation(self._key)
        self._oauth.check_target(self._key, str(request.url), host=request.headers.get("host"))
        token = await self._oauth.access_token(self._key, generation=generation)
        request.headers["Authorization"] = f"Bearer {token}"
        response = yield request
        if response.status_code == 401:
            with contextlib.suppress(Exception):
                await response.aread()
            renewed = await self._oauth.after_unauthorized(self._key, token, generation=generation)
            request.headers["Authorization"] = f"Bearer {renewed}"
            response = yield request
            if response.status_code == 401:
                self._oauth.rejected(self._key, generation=generation)
        # The last answer decides, the retry's too: a renewed token can still
        # lack a scope.
        if response.status_code == 403:
            challenge = parse_challenge(response.headers.get_list("www-authenticate"))
            if challenge is not None and challenge.error == "insufficient_scope":
                self._oauth.note_step_up(self._key, challenge.scope or (), generation=generation)


__all__ = [
    "ADDRESS_CHANGED_DETAIL",
    "CALLBACK_PATH",
    "FLOW_TTL_SECONDS",
    "LOOPBACK_REDIRECT_URI",
    "PUBLIC_RETURN_PATH",
    "RENEWAL_DEADLINE",
    "Confirmed",
    "SignInChangedError",
    "SignInNeededError",
    "SignInOptions",
    "SignInStart",
    "SignInState",
    "SignInUnavailableError",
    "UnknownSignInError",
    "UpstreamOAuth",
    "UpstreamOAuthAuth",
    "parse_pasted_address",
]
