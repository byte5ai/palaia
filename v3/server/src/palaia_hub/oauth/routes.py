"""The authorization server's HTTP surface.

Thin by design: each handler parses its request, calls one
:class:`~palaia_hub.oauth.service.AuthorizationServer` method, and serializes
the answer. No protocol decision is taken in this module, so a reviewer can
read :mod:`palaia_hub.oauth.service` for "what the rules are" and this file
only for "how they reach the wire".

Wire-level obligations handled here and nowhere else:

* ``Cache-Control: no-store`` on every response that carries or produces a
  credential (RFC 6749 §5.1) — token, authorize, login, register.
* RFC 6749 §5.2 JSON error bodies, with ``WWW-Authenticate`` on a failed
  client authentication.
* ``application/x-www-form-urlencoded`` request parsing for the token,
  revocation and login endpoints; JSON for registration.
* Cookies: ``HttpOnly``, ``SameSite=Lax``, ``Secure`` when the issuer is
  https, ``Path=/``.
* **Every store-touching call runs on a worker thread** through
  ``asyncio.to_thread``. SQLite statements and argon2 verifies are blocking;
  running them inline would serialize the whole event loop behind one token
  request, and would make the concurrency fan-out test a fiction.
* **Nothing here logs a request line, query string or form body.** An
  authorization redirect carries a code and a token request carries a
  verifier and a refresh token; the only safe policy is not to log them, which
  is why the handlers below log nothing and the service logs identifiers only.
"""

from __future__ import annotations

import asyncio
import base64
import binascii
import html
import logging
import math
from secrets import compare_digest
from typing import Any
from urllib.parse import unquote_plus, urlsplit

from fastapi import APIRouter, Request
from fastapi.responses import HTMLResponse, JSONResponse, RedirectResponse, Response

from ..i18n import current_locale, define_messages
from ..security.cookie_names import is_https
from ..security.headers import OAUTH_PAGE_CSP, oauth_page_csp
from .errors import OAuthError
from .login import (
    CSRF_COOKIE,
    CSRF_FIELD,
    CSRF_HEADER,
    IDP_NONCE_COOKIE,
    KNOWN_BROWSER_COOKIE,
    KNOWN_BROWSER_TTL_SECONDS,
    LOGIN_CSRF_COOKIE,
    LOGIN_CSRF_TTL_SECONDS,
    SESSION_COOKIE,
    known_browser_cookie,
    login_csrf_token,
    new_csrf_token,
)
from .models import ClientInfo
from .service import (
    AUTHORIZE_PATH,
    IDP_CALLBACK_PATH,
    IDP_START_PATH,
    IDP_STATE_TTL_SECONDS,
    JWKS_PATH,
    LOGIN_PATH,
    MANAGE_PALAIA_FIELD,
    REGISTER_PATH,
    REVOKE_PATH,
    TOKEN_PATH,
    AuthorizationServer,
    AuthorizeOutcome,
    AuthorizeRedirect,
    ConsentRequired,
    LoginRequired,
)

logger = logging.getLogger("palaia_hub.oauth.routes")

#: The pages' and refusals' words (issue 718): in the browser's language.
_T = define_messages(
    "oauth.routes",
    {
        "en": {
            "error_title": "Can't continue",
            "error_code": "Error code:",
            "error_detail_lead": (
                "palaia can't accept this sign-in request. Here is what went wrong, in English:"
            ),
            "consent_title": "Allow this AI app?",
            "consent_wants": "{app} wants to use your palaia. If you allow it, it may:",
            "consent_nothing": "Nothing in particular: the app asked for no permissions.",
            "consent_back": (
                "Afterwards your browser goes back to {where}. "
                "If you didn't just start connecting an AI app, choose Deny."
            ),
            "allow": "Allow",
            "deny": "Deny",
            "manage_label": "Let this app manage palaia: updates, settings, backups, connections",
            "manage_warning": (
                "Only tick this for an app you trust like yourself. It could change every "
                "setting and start every action the dashboard has. You can take it back "
                "under AI apps."
            ),
            "manage_asked": "The app asked for this. It is up to you.",
            "scope_vault_read": "Read the “{name}” memory",
            "scope_vault_write": "Save into the “{name}” memory",
            "scope_hub_admin": "Manage palaia: updates, settings, backups, connections",
            "scope_stash_read": "Read the shared scratch space",
            "scope_stash_write": "Change the shared scratch space",
            "scope_directory_read": "Read the session directory",
            "scope_directory_write": "Change the session directory",
            "scope_messenger_read": "Read the messenger",
            "scope_messenger_send": "Send through the messenger",
            "scope_telegram_read": "Read your Telegram bots",
            "scope_telegram_send": "Send through your Telegram bots",
            "login_title": "Sign in to palaia",
            "username": "Username",
            "password": "Password",
            "sign_in": "Sign in",
            "forgot": "Forgot your password?",
            "forgot_server": "Set a new one on the server palaia runs on:",
            "forgot_docker": "With Docker:",
            "login_expired": "This sign-in form expired. Please try again.",
            "login_failed": "Sign-in failed. Check the username and password.",
            "login_locked_one": "Too many attempts. Try again in 1 minute.",
            "login_locked": "Too many attempts. Try again in {minutes} minutes.",
            "consent_unconfirmed": (
                "This answer could not be confirmed as coming from the consent page in your "
                "own browser session. Fix: reopen the connect link from your AI tool and "
                "answer again."
            ),
            "idp_link_invalid": "this sign-in link is invalid. Fix: start from the sign-in page.",
            "sign_out_unconfirmed": (
                "This sign-out request could not be confirmed as coming from the dashboard. "
                "Please reload the page and try again."
            ),
        },
        "de": {
            "error_title": "Es geht nicht weiter",
            "error_code": "Fehlercode:",
            "error_detail_lead": (
                "palaia kann diese Anmeldeanfrage nicht annehmen. Das ist schiefgegangen "
                "(auf Englisch):"
            ),
            "consent_title": "Diese KI-App zulassen?",
            "consent_wants": (
                "{app} möchte dein palaia nutzen. Wenn du es erlaubst, darf die App:"
            ),
            "consent_nothing": "Nichts Bestimmtes: Die App hat um keine Rechte gebeten.",
            "consent_back": (
                "Danach geht dein Browser zurück zu {where}. Wenn du nicht gerade selbst "
                "eine KI-App verbindest, wähle Ablehnen."
            ),
            "allow": "Erlauben",
            "deny": "Ablehnen",
            "manage_label": (
                "Diese App darf palaia verwalten: Updates, Einstellungen, Backups, Verbindungen"
            ),
            "manage_warning": (
                "Setz den Haken nur bei einer App, der du wie dir selbst vertraust. Sie könnte "
                "jede Einstellung ändern und alles starten, was das Dashboard kann. Unter "
                "„KI-Apps“ kannst du es jederzeit zurücknehmen."
            ),
            "manage_asked": "Die App hat darum gebeten. Du entscheidest.",
            "scope_vault_read": "Das Gedächtnis „{name}“ lesen",
            "scope_vault_write": "In das Gedächtnis „{name}“ speichern",
            "scope_hub_admin": "palaia verwalten: Updates, Einstellungen, Backups, Verbindungen",
            "scope_stash_read": "Den gemeinsamen Zwischenspeicher lesen",
            "scope_stash_write": "Den gemeinsamen Zwischenspeicher ändern",
            "scope_directory_read": "Das Sitzungsverzeichnis lesen",
            "scope_directory_write": "Das Sitzungsverzeichnis ändern",
            "scope_messenger_read": "Den Messenger lesen",
            "scope_messenger_send": "Über den Messenger senden",
            "scope_telegram_read": "Deine Telegram-Bots lesen",
            "scope_telegram_send": "Über deine Telegram-Bots senden",
            "login_title": "Bei palaia anmelden",
            "username": "Benutzername",
            "password": "Passwort",
            "sign_in": "Anmelden",
            "forgot": "Passwort vergessen?",
            "forgot_server": "Setz auf dem Server, auf dem palaia läuft, ein neues:",
            "forgot_docker": "Mit Docker:",
            "login_expired": "Dieses Anmeldeformular ist abgelaufen. Versuch es noch einmal.",
            "login_failed": ("Die Anmeldung hat nicht geklappt. Prüf Benutzername und Passwort."),
            "login_locked_one": "Zu viele Versuche. Versuch es in 1 Minute noch einmal.",
            "login_locked": "Zu viele Versuche. Versuch es in {minutes} Minuten noch einmal.",
            "consent_unconfirmed": (
                "Es ließ sich nicht bestätigen, dass diese Antwort von der Freigabeseite in "
                "deiner eigenen Browsersitzung kommt. Lösung: öffne den Verbindungslink "
                "aus deinem KI-Werkzeug noch einmal und antworte erneut."
            ),
            "idp_link_invalid": (
                "Dieser Anmeldelink ist ungültig. Lösung: fang auf der Anmeldeseite an."
            ),
            "sign_out_unconfirmed": (
                "Es ließ sich nicht bestätigen, dass diese Abmeldung vom Dashboard kommt. "
                "Lade die Seite neu und versuch es noch einmal."
            ),
        },
        "es": {
            "error_title": "No se puede continuar",
            "error_code": "Código de error:",
            "error_detail_lead": (
                "palaia no puede aceptar esta solicitud de inicio de sesión. Esto es lo que "
                "falló (en inglés):"
            ),
            "consent_title": "¿Permitir esta app de IA?",
            "consent_wants": "{app} quiere usar tu palaia. Si lo permites, podrá:",
            "consent_nothing": "Nada en particular: la app no pidió ningún permiso.",
            "consent_back": (
                "Después tu navegador vuelve a {where}. Si no acabas de empezar a conectar "
                "una app de IA, elige Denegar."
            ),
            "allow": "Permitir",
            "deny": "Denegar",
            "manage_label": (
                "Dejar que esta app gestione palaia: actualizaciones, ajustes, copias de "
                "seguridad, conexiones"
            ),
            "manage_warning": (
                "Marca esto solo para una app en la que confíes como en ti mismo. Podría "
                "cambiar cualquier ajuste y empezar cualquier acción del panel. Puedes "
                "retirarlo en Apps de IA."
            ),
            "manage_asked": "La app lo pidió. Tú decides.",
            "scope_vault_read": "Leer la memoria “{name}”",
            "scope_vault_write": "Guardar en la memoria “{name}”",
            "scope_hub_admin": (
                "Administrar palaia: actualizaciones, ajustes, copias de seguridad, conexiones"
            ),
            "scope_stash_read": "Leer el bloc de notas compartido",
            "scope_stash_write": "Cambiar el bloc de notas compartido",
            "scope_directory_read": "Leer el directorio de sesiones",
            "scope_directory_write": "Cambiar el directorio de sesiones",
            "scope_messenger_read": "Leer el mensajero",
            "scope_messenger_send": "Enviar a través del mensajero",
            "scope_telegram_read": "Leer tus bots de Telegram",
            "scope_telegram_send": "Enviar a través de tus bots de Telegram",
            "login_title": "Iniciar sesión en palaia",
            "username": "Nombre de usuario",
            "password": "Contraseña",
            "sign_in": "Iniciar sesión",
            "forgot": "¿Olvidaste tu contraseña?",
            "forgot_server": "Pon una nueva en el servidor donde se ejecuta palaia:",
            "forgot_docker": "Con Docker:",
            "login_expired": "Este formulario de inicio de sesión caducó. Vuelve a intentarlo.",
            "login_failed": (
                "No se pudo iniciar sesión. Comprueba el nombre de usuario y la contraseña."
            ),
            "login_locked_one": "Demasiados intentos. Vuelve a intentarlo en 1 minuto.",
            "login_locked": "Demasiados intentos. Vuelve a intentarlo en {minutes} minutos.",
            "consent_unconfirmed": (
                "No se pudo confirmar que esta respuesta venga de la página de permiso en tu "
                "propia sesión del navegador. Solución: vuelve a abrir el enlace de conexión "
                "desde tu herramienta de IA y responde otra vez."
            ),
            "idp_link_invalid": (
                "Este enlace de inicio de sesión no es válido. Solución: empieza desde la "
                "página de inicio de sesión."
            ),
            "sign_out_unconfirmed": (
                "No se pudo confirmar que esta solicitud de cierre de sesión venga del panel. "
                "Recarga la página y vuelve a intentarlo."
            ),
        },
        "fr": {
            "error_title": "Impossible de continuer",
            "error_code": "Code d'erreur :",
            "error_detail_lead": (
                "palaia ne peut pas accepter cette demande de connexion. Voici ce qui n'a "
                "pas marché (en anglais) :"
            ),
            "consent_title": "Autoriser cette app d'IA ?",
            "consent_wants": "{app} veut utiliser ton palaia. Si tu l'autorises, elle pourra :",
            "consent_nothing": "Rien de particulier : l'app n'a demandé aucune autorisation.",
            "consent_back": (
                "Ensuite, ton navigateur revient à {where}. Si tu n'es pas en train de "
                "connecter une app d'IA, choisis Refuser."
            ),
            "allow": "Autoriser",
            "deny": "Refuser",
            "manage_label": (
                "Laisser cette app gérer palaia : mises à jour, réglages, sauvegardes, connexions"
            ),
            "manage_warning": (
                "Coche cette case seulement pour une app en qui tu as autant confiance qu'en "
                "toi-même. Elle pourrait changer chaque réglage et lancer chaque action du "
                "tableau de bord. Tu peux revenir dessus sous Apps d'IA."
            ),
            "manage_asked": "L'app l'a demandé. C'est à toi de décider.",
            "scope_vault_read": "Lire la mémoire « {name} »",
            "scope_vault_write": "Enregistrer dans la mémoire « {name} »",
            "scope_hub_admin": "Gérer palaia : mises à jour, réglages, sauvegardes, connexions",
            "scope_stash_read": "Lire l'espace de travail partagé",
            "scope_stash_write": "Modifier l'espace de travail partagé",
            "scope_directory_read": "Lire l'annuaire des sessions",
            "scope_directory_write": "Modifier l'annuaire des sessions",
            "scope_messenger_read": "Lire la messagerie",
            "scope_messenger_send": "Envoyer via la messagerie",
            "scope_telegram_read": "Lire tes bots Telegram",
            "scope_telegram_send": "Envoyer via tes bots Telegram",
            "login_title": "Se connecter à palaia",
            "username": "Nom d'utilisateur",
            "password": "Mot de passe",
            "sign_in": "Se connecter",
            "forgot": "Mot de passe oublié ?",
            "forgot_server": "Définis-en un nouveau sur le serveur où tourne palaia :",
            "forgot_docker": "Avec Docker :",
            "login_expired": "Ce formulaire de connexion a expiré. Réessaie.",
            "login_failed": (
                "La connexion a échoué. Vérifie le nom d'utilisateur et le mot de passe."
            ),
            "login_locked_one": "Trop de tentatives. Réessaie dans 1 minute.",
            "login_locked": "Trop de tentatives. Réessaie dans {minutes} minutes.",
            "consent_unconfirmed": (
                "Impossible de confirmer que cette réponse vient de la page d'autorisation "
                "dans ta propre session de navigateur. Solution : rouvre le lien de "
                "connexion depuis ton outil d'IA et réponds à nouveau."
            ),
            "idp_link_invalid": (
                "Ce lien de connexion n'est pas valide. Solution : commence depuis la page "
                "de connexion."
            ),
            "sign_out_unconfirmed": (
                "Impossible de confirmer que cette déconnexion vient du tableau de bord. "
                "Recharge la page et réessaie."
            ),
        },
        "it": {
            "error_title": "Impossibile continuare",
            "error_code": "Codice di errore:",
            "error_detail_lead": (
                "palaia non può accettare questa richiesta di accesso. Ecco cosa non ha "
                "funzionato (in inglese):"
            ),
            "consent_title": "Consentire questa app di AI?",
            "consent_wants": "{app} vuole usare il tuo palaia. Se lo consenti, potrà:",
            "consent_nothing": "Niente di particolare: l'app non ha chiesto alcun permesso.",
            "consent_back": (
                "Poi il tuo browser torna a {where}. Se non hai appena iniziato a collegare "
                "un'app di AI, scegli Nega."
            ),
            "allow": "Consenti",
            "deny": "Nega",
            "manage_label": (
                "Lascia che questa app gestisca palaia: aggiornamenti, impostazioni, backup, "
                "connessioni"
            ),
            "manage_warning": (
                "Spunta questa casella solo per un'app di cui ti fidi come di te stesso. "
                "Potrebbe cambiare ogni impostazione e avviare ogni azione della dashboard. "
                "Puoi revocarlo in App di AI."
            ),
            "manage_asked": "L'app l'ha chiesto. Decidi tu.",
            "scope_vault_read": "Leggere la memoria «{name}»",
            "scope_vault_write": "Salvare nella memoria «{name}»",
            "scope_hub_admin": ("Gestire palaia: aggiornamenti, impostazioni, backup, connessioni"),
            "scope_stash_read": "Leggere lo spazio di lavoro condiviso",
            "scope_stash_write": "Modificare lo spazio di lavoro condiviso",
            "scope_directory_read": "Leggere l'elenco delle sessioni",
            "scope_directory_write": "Modificare l'elenco delle sessioni",
            "scope_messenger_read": "Leggere il messenger",
            "scope_messenger_send": "Inviare tramite il messenger",
            "scope_telegram_read": "Leggere i tuoi bot Telegram",
            "scope_telegram_send": "Inviare tramite i tuoi bot Telegram",
            "login_title": "Accedi a palaia",
            "username": "Nome utente",
            "password": "Password",
            "sign_in": "Accedi",
            "forgot": "Password dimenticata?",
            "forgot_server": "Impostane una nuova sul server su cui gira palaia:",
            "forgot_docker": "Con Docker:",
            "login_expired": "Questo modulo di accesso è scaduto. Riprova.",
            "login_failed": "Accesso non riuscito. Controlla nome utente e password.",
            "login_locked_one": "Troppi tentativi. Riprova tra 1 minuto.",
            "login_locked": "Troppi tentativi. Riprova tra {minutes} minuti.",
            "consent_unconfirmed": (
                "Non è stato possibile confermare che questa risposta venga dalla pagina di "
                "consenso nella tua sessione del browser. Soluzione: riapri il link di "
                "collegamento dal tuo strumento di AI e rispondi di nuovo."
            ),
            "idp_link_invalid": (
                "Questo link di accesso non è valido. Soluzione: parti dalla pagina di accesso."
            ),
            "sign_out_unconfirmed": (
                "Non è stato possibile confermare che questa richiesta di uscita venga dalla "
                "dashboard. Ricarica la pagina e riprova."
            ),
        },
    },
)


NO_STORE = {"Cache-Control": "no-store", "Pragma": "no-cache"}

METADATA_PATH = "/.well-known/oauth-authorization-server"
OIDC_METADATA_PATH = "/.well-known/openid-configuration"
PROTECTED_RESOURCE_PATH = "/.well-known/oauth-protected-resource/{profile}"
#: The same document at the address RFC 9728 §3.1 derives from the resource
#: it names: ``resource`` is ``<issuer>/mcp/<profile>``
#: (:meth:`palaia_hub.oauth.resources.ResourceRegistry.resource_url`), and the
#: well-known segment goes between the origin and that path (issue #717).
MCP_PROTECTED_RESOURCE_PATH = "/.well-known/oauth-protected-resource/mcp/{profile}"
LOGOUT_PATH = "/oauth/logout"


def _error_response(exc: OAuthError) -> JSONResponse:
    return JSONResponse(
        exc.body(),
        status_code=exc.status_code,
        headers={**NO_STORE, **exc.headers},
    )


def _basic_auth(request: Request) -> tuple[str, str] | None:
    """Parse an HTTP Basic ``Authorization`` header, or ``None``.

    RFC 6749 §2.3.1: the client id and the secret are each
    ``application/x-www-form-urlencoded`` before they become the Basic
    user and password, so both are decoded here. An encoded part holds no
    raw ``:``, so the separator is the last one. Splitting there also reads
    a client that sends an https ``client_id`` unencoded, as many HTTP
    libraries do, instead of cutting it after ``https`` and taking the rest
    for a secret (issue #726). No secret this hub issues contains ``:``,
    ``%`` or ``+`` (:func:`palaia_hub.oauth.secrets_util.new_secret` is
    URL-safe base64), so decoding leaves every one unchanged.

    A malformed header is treated as absent rather than as an error: the
    caller then falls through to ``client_secret_post``, and an unauthenticated
    request ends in the same ``invalid_client`` either way.
    """
    header = request.headers.get("authorization", "")
    scheme, _, value = header.partition(" ")
    if scheme.lower() != "basic" or not value:
        return None
    try:
        decoded = base64.b64decode(value, validate=True).decode("utf-8")
        client_id, sep, client_secret = decoded.rpartition(":")
        if not sep:
            return None
        return (
            unquote_plus(client_id, errors="strict"),
            unquote_plus(client_secret, errors="strict"),
        )
    except (binascii.Error, UnicodeDecodeError, ValueError):
        return None


#: Path prefixes a ``next`` may never point at. These are backend surfaces,
#: not pages: sending a freshly signed-in browser to one of them would at
#: best show it JSON and at worst replay a state-changing call, so the only
#: paths worth continuing to are the authorization endpoint and the
#: dashboard's own client-side routes.
_NEVER_NEXT_PREFIXES = ("/api/", "/oauth/", "/mcp/")


def _is_safe_next(next_url: str) -> bool:
    """Is ``next_url`` a local URL we may redirect a signed-in browser to?

    Two kinds are allowed, and nothing else: the authorization endpoint (the
    SPEC-203 flow's own continuation) and a dashboard page — a path on this
    server that is not one of this hub's backend surfaces (SPEC-401: the
    dashboard's sign-in redirect has to be able to come back to the screen
    the operator was on). An absolute URL, a scheme-relative
    ``//evil.example``, or anything not starting with a single ``/`` is
    refused, because ``next`` comes from the query string and an unchecked
    one is an open redirect with the operator's freshly minted session cookie
    attached.
    """
    # Browsers read "\\" as "/" and drop control characters, so the raw value
    # must be a plain path before urlsplit's reading of it counts.
    if not next_url.startswith("/") or next_url.startswith("//"):
        return False
    if "\\" in next_url or any(ord(char) < 0x20 for char in next_url):
        return False
    parts = urlsplit(next_url)
    if parts.scheme or parts.netloc:
        return False
    path = parts.path
    if path == AUTHORIZE_PATH:
        return True
    return not any(
        path == prefix.rstrip("/") or path.startswith(prefix) for prefix in _NEVER_NEXT_PREFIXES
    )


def request_is_https(request: Request) -> bool:
    """Did this request reach the hub over HTTPS?

    Decides the cookies' ``Secure`` flag per request, not from the issuer: in
    Cloud mode the issuer is the public https address, while the owner signs
    in to the dashboard over the private network's plain http — and a browser
    drops a ``Secure`` cookie set over http, which turned every dashboard
    sign-in into a loop. Behind the packaged nginx (and any TLS-terminating
    tunnel or proxy) the scheme arrives as ``X-Forwarded-Proto``.
    """
    return is_https(request.scope)


def _set_cookie(
    response: Response, name: str, value: str, *, secure: bool, max_age: int, http_only: bool = True
) -> None:
    response.set_cookie(
        name,
        value,
        max_age=max_age,
        path="/",
        httponly=http_only,
        secure=secure,
        samesite="lax",
    )


def _start_session(target: str, *, session: str, max_age: int, secure: bool) -> RedirectResponse:
    """Redirect to ``target`` carrying a fresh session and its CSRF token.

    Both doors (password, provider) end here, so the pair is always set
    together. The session cookie is ``HttpOnly``; the CSRF cookie
    deliberately is **not** — the dashboard has to read it to echo it in the
    ``X-Palaia-CSRF`` header that :class:`palaia_hub.admin_session.
    AdminSessionMiddleware` requires on every state-changing REST call
    (SPEC-401 deliverable #3, the same double-submit pattern the sign-in form
    itself uses). A readable CSRF token is not a weakness: what a
    double-submit token proves is that the caller can both *read* a value
    from this origin and *set a header*, neither of which another site can
    do. Its lifetime matches the session's, so an expired session never
    leaves a stale token behind that outlives it.
    """
    response = RedirectResponse(target, status_code=303, headers=NO_STORE)
    _set_cookie(response, SESSION_COOKIE, session, secure=secure, max_age=max_age)
    _set_cookie(
        response,
        CSRF_COOKIE,
        new_csrf_token(),
        secure=secure,
        max_age=max_age,
        http_only=False,
    )
    return response


def build_oauth_router(server: AuthorizationServer) -> APIRouter:
    """Build the authorization server's router, backed by ``server``."""
    router = APIRouter(tags=["oauth"])

    # ------------------------------------------------------------- discovery

    @router.get(METADATA_PATH)
    async def authorization_server_metadata() -> Response:
        """RFC 8414 authorization-server metadata."""
        return JSONResponse(server.metadata())

    @router.get(OIDC_METADATA_PATH)
    async def openid_configuration() -> Response:
        """The same document at the OIDC discovery path.

        MCP 2025-11-25 added OIDC Discovery as a way to find the
        authorization server, and several clients probe this path first. It is
        the identical metadata document — palaia is not an OpenID Provider and
        does not claim to be one (no ``id_token`` is ever issued); this exists
        purely so a client's first probe succeeds instead of 404ing.
        """
        return JSONResponse(server.metadata())

    @router.get(JWKS_PATH)
    async def jwks() -> Response:
        """The public signing key (RFC 7517)."""
        return JSONResponse(server.jwks())

    def _protected_resource(profile: str) -> Response:
        try:
            return JSONResponse(server.protected_resource_metadata(profile))
        except OAuthError as exc:
            return JSONResponse(exc.body(), status_code=404)

    @router.get(PROTECTED_RESOURCE_PATH)
    async def protected_resource_metadata(profile: str) -> Response:
        """RFC 9728 protected-resource metadata for one MCP profile.

        The address every 401's ``resource_metadata`` pointer names.
        """
        return _protected_resource(profile)

    @router.get(MCP_PROTECTED_RESOURCE_PATH)
    async def mcp_protected_resource_metadata(profile: str) -> Response:
        """The same document at the RFC 9728 path-inserted address (issue #717).

        A client that has no 401 pointer at hand looks here first: the MCP
        TypeScript SDK's ``auth()`` does whenever it runs without a
        ``resourceMetadataUrl`` and without stored discovery state, and
        Claude Code starts a sign-in from ``/mcp`` that way when it has no
        pointer stored from an earlier connection. Without this route the
        SDK took the hub's origin for the authorization server and asked for
        a code without a ``resource``, which a hub serving several profiles
        refuses (``invalid_target``).
        """
        return _protected_resource(profile)

    # ------------------------------------------------------------- authorize

    def _login_hop(outcome: LoginRequired) -> Response:
        # One door only (MASTERPLAN §5.5): with an IdP configured, there
        # is exactly one way in, so this goes straight to it rather than
        # through an interstitial page offering a password door that
        # does not exist.
        start = IDP_START_PATH if server.idp_configured else LOGIN_PATH
        location = f"{start}?next={_quote(outcome.next_url)}"
        return RedirectResponse(location, status_code=303, headers=NO_STORE)

    def _authorize_outcome(outcome: AuthorizeOutcome, request: Request) -> Response:
        if isinstance(outcome, LoginRequired):
            return _login_hop(outcome)
        if isinstance(outcome, ConsentRequired):
            # Issue #328: nothing is minted on a GET. The page's form echoes
            # the reviewed request and the session's CSRF token; only the
            # POST below issues a code.
            #
            # Issue #613: the POST's answer is a 303 to the client's
            # redirect_uri (a code on Allow, access_denied on Deny), and
            # browsers check that hop against this page's form-action. The
            # URI was validated against the registration a moment ago.
            return HTMLResponse(
                _consent_page(outcome, csrf=request.cookies.get(CSRF_COOKIE, "")),
                headers={
                    **NO_STORE,
                    **_language_headers(),
                    "Content-Security-Policy": oauth_page_csp(outcome.redirect_uri),
                },
            )
        assert isinstance(outcome, AuthorizeRedirect)  # noqa: S101 - exhaustive union
        return RedirectResponse(outcome.location, status_code=303, headers=NO_STORE)

    @router.get(AUTHORIZE_PATH)
    async def authorize(request: Request) -> Response:
        """The authorization endpoint (code flow, PKCE mandatory): validate,
        then ask the signed-in owner (issue #328)."""
        params = dict(request.query_params)
        session = request.cookies.get(SESSION_COOKIE)
        try:
            outcome = await server.authorize(params, session=session)
        except OAuthError as exc:
            # Pre-redirect-validation failure: RFC 6749 §4.1.2.1 says show the
            # user an error rather than redirecting to an unvalidated URI.
            return _authorize_error_page(exc)
        return _authorize_outcome(outcome, request)

    @router.post(AUTHORIZE_PATH)
    async def authorize_decide(request: Request) -> Response:
        """The owner's answer to the consent page (issue #328).

        Double-submit CSRF: the ``csrf_token`` field must equal the session's
        CSRF cookie, which only a page served from this origin can read — a
        cross-site form post cannot supply it, so a crafted link can still
        only *show* the page, never answer it.
        """
        form = dict(await request.form())
        submitted = str(form.get(CSRF_FIELD, "") or "")
        cookie_csrf = request.cookies.get(CSRF_COOKIE, "")
        if not cookie_csrf or not submitted or not compare_digest(submitted, cookie_csrf):
            return _authorize_error_page(
                OAuthError("invalid_request", _T.later("consent_unconfirmed"), status_code=403)
            )
        decision = str(form.get("decision", "") or "")
        # SPEC-703: the separate, unticked "manage palaia" box. A browser
        # sends a checkbox only when it is ticked; the page never echoes
        # this name as a hidden field (the service strips it from the
        # request it hands back), so only the owner's own tick sends it.
        manage_palaia = str(form.get(MANAGE_PALAIA_FIELD, "") or "") == "yes"
        params = {
            k: v
            for k, v in form.items()
            if isinstance(v, str) and k not in (CSRF_FIELD, "decision", MANAGE_PALAIA_FIELD)
        }
        session = request.cookies.get(SESSION_COOKIE)
        try:
            outcome = await server.authorize(
                params, session=session, decision=decision, manage_palaia=manage_palaia
            )
        except OAuthError as exc:
            return _authorize_error_page(exc)
        return _authorize_outcome(outcome, request)

    # ----------------------------------------------------------------- token

    @router.post(TOKEN_PATH)
    async def token(request: Request) -> Response:
        """The token endpoint: authorization_code, refresh_token, client_credentials."""
        form = dict(await request.form())
        basic = _basic_auth(request)
        try:
            issued = await asyncio.to_thread(
                server.token,
                {k: v for k, v in form.items() if isinstance(v, str)},
                basic_auth=basic,
            )
        except OAuthError as exc:
            return _error_response(exc)
        body: dict[str, Any] = {
            "access_token": issued.access_token,
            "token_type": "Bearer",
            "expires_in": issued.expires_in,
            "scope": " ".join(issued.scopes),
        }
        if issued.refresh_token is not None:
            body["refresh_token"] = issued.refresh_token
        return JSONResponse(body, headers=NO_STORE)

    @router.post(REVOKE_PATH)
    async def revoke(request: Request) -> Response:
        """RFC 7009 revocation: 200 whether or not the token existed."""
        form = dict(await request.form())
        try:
            await asyncio.to_thread(
                server.revoke, {k: v for k, v in form.items() if isinstance(v, str)}
            )
        except OAuthError as exc:
            return _error_response(exc)
        return Response(status_code=200, headers=NO_STORE)

    @router.post(REGISTER_PATH)
    async def register(request: Request) -> Response:
        """RFC 7591 dynamic client registration (deprecated; CIMD is preferred)."""
        try:
            body = await request.json()
        except (ValueError, UnicodeDecodeError):
            return _error_response(
                OAuthError("invalid_client_metadata", "the request body must be JSON.")
            )
        try:
            client = await asyncio.to_thread(server.register, body)
        except OAuthError as exc:
            return _error_response(exc)
        info = ClientInfo.from_row(client)
        return JSONResponse(
            {
                "client_id": info.client_id,
                "client_id_issued_at": info.created_at,
                "client_name": info.client_name,
                "redirect_uris": info.redirect_uris,
                "grant_types": info.grant_types,
                "token_endpoint_auth_method": "none",
                "scope": " ".join(info.scopes),
            },
            status_code=201,
            headers=NO_STORE,
        )

    # ----------------------------------------------------------------- login
    #
    # One door only (MASTERPLAN §5.5, SPEC-204 deliverable #3): neither of
    # these routes is registered when an IdP is configured. `authorize()`
    # above sends an unauthenticated browser straight to the IdP flow in
    # that case, so there is no interstitial page offering a password door
    # that does not exist — and a request to either verb here 404s exactly
    # like any other path this server never served, rather than 403ing
    # (which would still confirm the door exists, just locked).

    if not server.idp_configured:

        def _sign_in_csp(next_url: str) -> str:
            # Issue #613: the form's 303 goes to `next`; an authorization
            # request that then fails is redirected on to the client, and
            # that hop is still checked against this page's form-action.
            if not _is_safe_next(next_url):
                return OAUTH_PAGE_CSP
            target = server.stored_redirect_uri(next_url)
            return OAUTH_PAGE_CSP if target is None else oauth_page_csp(target)

        @router.get(LOGIN_PATH)
        async def login_form(request: Request) -> Response:
            """The owner sign-in form."""
            next_url = request.query_params.get("next", "")
            csrf = login_csrf_token(request.cookies.get(LOGIN_CSRF_COOKIE, ""))
            response = HTMLResponse(
                _login_page(
                    next_url=next_url if _is_safe_next(next_url) else "", csrf=csrf, error=""
                ),
                headers={
                    **NO_STORE,
                    **_language_headers(),
                    "Content-Security-Policy": _sign_in_csp(next_url),
                },
            )
            _set_login_csrf(response, csrf, request)
            return response

        @router.post(LOGIN_PATH)
        async def login_submit(request: Request) -> Response:
            """Verify the owner's password, open a session, continue to ``next``."""
            form = dict(await request.form())
            next_url = str(form.get("next", "") or "")
            submitted_csrf = str(form.get(CSRF_FIELD, "") or "")
            cookie_csrf = request.cookies.get(LOGIN_CSRF_COOKIE, "")
            if not cookie_csrf or not compare_digest(submitted_csrf.encode(), cookie_csrf.encode()):
                # Double-submit mismatch: a cross-site POST, or a browser that
                # dropped the cookie since it loaded the form.
                return _login_failure(
                    next_url,
                    _T("login_expired"),
                    request=request,
                    csp=_sign_in_csp(next_url),
                )
            username = str(form.get("username", "") or "")
            password = str(form.get("password", "") or "")
            try:
                browser = request.cookies.get(KNOWN_BROWSER_COOKIE, "")
                session, expires_at = await asyncio.to_thread(
                    server.sign_in, username, password, browser=browser
                )
                known = await asyncio.to_thread(known_browser_cookie, server.store, browser)
            except OAuthError as exc:
                return _login_failure(
                    next_url,
                    _sign_in_refusal(exc),
                    request=request,
                    csp=_sign_in_csp(next_url),
                )
            target = next_url if _is_safe_next(next_url) else "/"
            # The form's own cookie stays, so a sign-in form still open in
            # another tab keeps working (issue #1444).
            secure = request_is_https(request)
            response = _start_session(
                target,
                session=session,
                max_age=max(0, expires_at - server.now()),
                secure=secure,
            )
            if known is not None:
                _set_cookie(
                    response,
                    KNOWN_BROWSER_COOKIE,
                    known,
                    secure=secure,
                    max_age=KNOWN_BROWSER_TTL_SECONDS,
                )
            return response

    # ------------------------------------------------------------- idp (204)

    if server.idp_configured:

        @router.get(IDP_START_PATH)
        async def idp_start(request: Request) -> Response:
            """Redirect the browser to the configured provider."""
            # Issue #381: a start with no `next` (the dashboard's sign-out
            # lands here, and so does a bookmark) means "sign in, then Home".
            next_url = request.query_params.get("next") or "/"
            if not _is_safe_next(next_url):
                return _authorize_error_page(
                    OAuthError("invalid_request", _T.later("idp_link_invalid"))
                )
            # Issue #345: the browser that starts the sign-in is the only one
            # that may finish it — a nonce cookie here, its hash on the ticket.
            nonce = new_csrf_token()
            location = await server.start_idp_signin(next_url, browser_nonce=nonce)
            response = RedirectResponse(location, status_code=303, headers=NO_STORE)
            _set_cookie(
                response,
                IDP_NONCE_COOKIE,
                nonce,
                secure=request_is_https(request),
                max_age=IDP_STATE_TTL_SECONDS,
            )
            return response

        @router.get(IDP_CALLBACK_PATH)
        async def idp_callback(request: Request) -> Response:
            """The provider sends the browser back here with ``code``/``state``."""
            params = dict(request.query_params)
            nonce = request.cookies.get(IDP_NONCE_COOKIE, "")
            try:
                session, expires_at, next_url = await server.finish_idp_signin(
                    params, browser_nonce=nonce
                )
            except OAuthError as exc:
                failure = _authorize_error_page(exc)
                failure.delete_cookie(IDP_NONCE_COOKIE, path="/")
                return failure
            target = next_url if _is_safe_next(next_url) else "/"
            response = _start_session(
                target,
                session=session,
                max_age=max(0, expires_at - server.now()),
                secure=request_is_https(request),
            )
            response.delete_cookie(IDP_NONCE_COOKIE, path="/")
            return response

    @router.post(LOGOUT_PATH)
    async def logout(request: Request) -> Response:
        """Drop the browser session (the sign-in half of a revocation UI).

        Double-submit protected like every other state-changing call
        (SPEC-502): signing out lives at ``/oauth/logout``, outside the
        ``/api/*`` prefix :class:`palaia_hub.admin_session.
        AdminSessionMiddleware` covers, so before this SPEC any page on the
        internet could sign the operator out of their own hub with a form
        post. That is a nuisance rather than a breach — but it is a
        state-changing surface with no token on it, and the SPEC's rule is
        that there are none of those.

        The token is accepted from the ``X-Palaia-CSRF`` header (what the
        dashboard's API client sends) or from a ``csrf_token`` form field
        (what a plain HTML sign-out button would send), and must equal the
        cookie the sign-in flow set.
        """
        cookie_csrf = request.cookies.get(CSRF_COOKIE, "")
        submitted = request.headers.get(CSRF_HEADER, "")
        if not submitted and "form" in request.headers.get("content-type", ""):
            submitted = str(dict(await request.form()).get(CSRF_FIELD, "") or "")
        if not cookie_csrf or not submitted or not compare_digest(submitted, cookie_csrf):
            return JSONResponse(
                {"detail": _T("sign_out_unconfirmed")},
                status_code=403,
                headers=NO_STORE,
            )
        await asyncio.to_thread(server.sign_out, request.cookies.get(SESSION_COOKIE))
        response = Response(status_code=204, headers=NO_STORE)
        response.delete_cookie(SESSION_COOKIE, path="/")
        # The CSRF token is part of the session (see _start_session), so it
        # goes with it — leaving it behind would hand the next visitor on
        # this browser a token for a session that no longer exists.
        response.delete_cookie(CSRF_COOKIE, path="/")
        return response

    return router


# ------------------------------------------------------------------- rendering


def _quote(value: str) -> str:
    from urllib.parse import quote

    return quote(value, safe="")


def _sign_in_refusal(exc: OAuthError) -> str:
    """What the sign-in page says to a refused password.

    A locked name gets how long to wait (issue #1370): the lock also refuses
    the right password, and "check the password" would make the owner doubt
    it. Any name is locked alike, so this says nothing about the account.
    """
    if exc.status_code != 429:
        return _T("login_failed")
    minutes = max(1, math.ceil(int(exc.headers.get("Retry-After", "0")) / 60))
    return _T("login_locked_one") if minutes == 1 else _T("login_locked", minutes=minutes)


def _set_login_csrf(response: Response, csrf: str, request: Request) -> None:
    """Give the browser the sign-in form's token, renewed on every rendering."""
    _set_cookie(
        response,
        LOGIN_CSRF_COOKIE,
        csrf,
        secure=request_is_https(request),
        max_age=LOGIN_CSRF_TTL_SECONDS,
    )


def _login_failure(next_url: str, message: str, *, request: Request, csp: str) -> Response:
    """Re-render the form with a message and a token that will be accepted.

    The message never says whether the username exists — see
    :func:`_sign_in_refusal`. ``csp`` is the same
    policy the first rendering carried (issue #613), since the next attempt
    posts from this page.
    """
    csrf = login_csrf_token(request.cookies.get(LOGIN_CSRF_COOKIE, ""))
    response = HTMLResponse(
        _login_page(next_url=next_url if _is_safe_next(next_url) else "", csrf=csrf, error=message),
        status_code=401,
        headers={**NO_STORE, **_language_headers(), "Content-Security-Policy": csp},
    )
    _set_login_csrf(response, csrf, request)
    return response


def _language_headers() -> dict[str, str]:
    """The headers of a page drawn in the request's language (issue 718)."""
    return {"Content-Language": current_locale(), "Vary": "Accept-Language"}


def _words(key: str, /, **markup: str) -> str:
    """Catalog text ``key`` as HTML, in the request's language: the text is
    escaped, ``markup`` (already safe HTML) is filled in as it is."""
    return html.escape(_T.by_locale[current_locale()][key], quote=False).format(**markup)


def _authorize_error_page(exc: OAuthError) -> Response:
    """Render a pre-redirect authorization error for the person in the browser.

    The explanation is in the browser's language; one that has no
    translation (a client's broken metadata, say) is introduced in that
    language and shown in English. The OAuth error code stays as it is.
    """
    if exc.translated or current_locale() == "en":
        explanation = f"<p>{html.escape(exc.human())}</p>"
    else:
        explanation = (
            f"<p>{_words('error_detail_lead')}</p>"
            f"<p class='hint'>{html.escape(exc.description)}</p>"
        )
    title = _words("error_title")
    return HTMLResponse(
        _PAGE_TEMPLATE.format(
            lang=current_locale(),
            title=title,
            body=(
                f"<h1>{title}</h1>"
                f"{explanation}"
                f"<p class='hint'>{_words('error_code')} <code>{html.escape(exc.error)}</code></p>"
            ),
        ),
        status_code=exc.status_code,
        headers={**NO_STORE, **_language_headers()},
    )


#: The consent page's line for each hub-level scope (issue #328).
_SCOPE_KEYS = {
    "hub:admin": "scope_hub_admin",
    "stash:read": "scope_stash_read",
    "stash:write": "scope_stash_write",
    "directory:read": "scope_directory_read",
    "directory:write": "scope_directory_write",
    "messenger:read": "scope_messenger_read",
    "messenger:send": "scope_messenger_send",
    "telegram:read": "scope_telegram_read",
    "telegram:send": "scope_telegram_send",
}


def _describe_scope(scope: str) -> str:
    """One plain-language line per scope, for the consent page (issue #328).

    In the request's language; a scope this page does not know is shown as
    it is.
    """
    parts = scope.split(":")
    if len(parts) == 3 and parts[0] == "vault" and parts[2] in ("read", "write"):
        return _T(f"scope_vault_{parts[2]}", name=parts[1])
    key = _SCOPE_KEYS.get(scope)
    return _T(key) if key is not None else scope


def _consent_page(outcome: ConsentRequired, *, csrf: str) -> str:
    hidden = "".join(
        f'<input type="hidden" name="{html.escape(name)}" value="{html.escape(value)}">'
        for name, value in outcome.params.items()
        if name != MANAGE_PALAIA_FIELD
    )
    # SPEC-703: the separate, unticked "manage palaia" box.
    asked = " " + _words("manage_asked") if outcome.admin_requested else ""
    manage_box = (
        '<label class="check">'
        f'<input type="checkbox" name="{MANAGE_PALAIA_FIELD}" value="yes">'
        f"<span>{_words('manage_label')}"
        f"<span class='hint'>{_words('manage_warning')}{asked}</span></span>"
        "</label>"
    )
    scope_items = "".join(
        f'<li title="{html.escape(scope)}">{html.escape(_describe_scope(scope))}</li>'
        for scope in outcome.scopes
    ) or (f"<li>{_words('consent_nothing')}</li>")
    target = urlsplit(outcome.redirect_uri)
    # Never the user part: a client registered before it was refused may have one.
    where = html.escape(f"{target.scheme}://{target.netloc.rpartition('@')[2]}")
    title = _words("consent_title")
    app = f"<strong>{html.escape(outcome.client_name)}</strong>"
    return _PAGE_TEMPLATE.format(
        lang=current_locale(),
        title=title,
        body=(
            f"<h1>{title}</h1>"
            f"<p>{_words('consent_wants', app=app)}</p>"
            f"<ul>{scope_items}</ul>"
            f"<p class='hint'>{_words('consent_back', where=f'<code>{where}</code>')}</p>"
            f'<form method="post" action="{html.escape(AUTHORIZE_PATH)}">'
            f"{hidden}"
            f"{manage_box}"
            f'<input type="hidden" name="{CSRF_FIELD}" value="{html.escape(csrf)}">'
            '<div class="actions">'
            f'<button type="submit" name="decision" value="allow" autofocus>'
            f"{_words('allow')}</button>"
            f'<button type="submit" name="decision" value="deny" class="secondary">'
            f"{_words('deny')}</button>"
            "</div>"
            "</form>"
        ),
    )


def _login_page(*, next_url: str, csrf: str, error: str) -> str:
    error_block = f"<p class='err' role='alert'>{html.escape(error)}</p>" if error else ""
    title = _words("login_title")
    return _PAGE_TEMPLATE.format(
        lang=current_locale(),
        title=title,
        body=(
            f"<h1>{title}</h1>"
            f"{error_block}"
            f'<form method="post" action="{html.escape(LOGIN_PATH)}">'
            f'<label>{_words("username")}<input name="username" autocomplete="username" '
            "autofocus required></label>"
            f'<label>{_words("password")}<input name="password" type="password" '
            'autocomplete="current-password" required></label>'
            f'<input type="hidden" name="{CSRF_FIELD}" value="{html.escape(csrf)}">'
            f'<input type="hidden" name="next" value="{html.escape(next_url)}">'
            f'<div class="actions"><button type="submit">{_words("sign_in")}</button></div>'
            "</form>"
            f"<details><summary>{_words('forgot')}</summary>"
            f"<p class='hint'>{_words('forgot_server')}</p>"
            "<p class='cmd'><code>palaia oauth set-password --username &lt;name&gt;</code></p>"
            f"<p class='hint'>{_words('forgot_docker')}</p>"
            "<p class='cmd'><code>docker exec -it palaia palaia oauth set-password "
            "--username &lt;name&gt;</code></p>"
            "</details>"
        ),
    )


#: The design tokens these pages use, as (light, dark) — the values of
#: v3/design/tokens.json, which a test compares them with. The pages cannot
#: load the dashboard's stylesheet or fonts: they are served before any
#: session exists, possibly without a dashboard build, under
#: OAUTH_PAGE_CSP (inline styles only, nothing fetched).
_PAGE_COLORS: dict[str, tuple[str, str]] = {
    "canvas": ("#F4F6FA", "#060A12"),
    "surface": ("#FFFFFF", "#0D1320"),
    "surface-muted": ("#EEF1F6", "#141B2B"),
    "border": ("#E2E6EE", "#222A3A"),
    "border-control": ("#808B9B", "#6F7B8C"),
    "text": ("#1D232C", "#EEF2F8"),
    "text-2": ("#4B5563", "#BEC9DC"),
    "text-3": ("#5A6373", "#8E9AB0"),
    "brand": ("#009FE3", "#48E3FF"),
    "brand-from": ("#4F6BEA", "#92ACFF"),
    "brand-via": ("#0A9FD0", "#48E3FF"),
    "brand-to": ("#8B5CF6", "#AD80FF"),
    "glow-1": ("rgba(96,150,255,.12)", "rgba(18,36,85,.53)"),
    "glow-2": ("rgba(160,110,255,.08)", "rgba(54,22,90,.33)"),
    "action": ("#0369A1", "#88EAFF"),
    "action-hover": ("#04618F", "#CBF8FF"),
    "on-action": ("#FFFFFF", "#060A12"),
    "focus": ("#0369A1", "#48E3FF"),
    "error": ("#B91C1C", "#F87171"),
    "error-bg": ("#F8E8E8", "#2E1722"),
}


def _color_vars(index: int) -> str:
    return " ".join(f"--{name}: {values[index]};" for name, values in _PAGE_COLORS.items())


_PAGE_STYLE = f"""
  :root {{ color-scheme: light; {_color_vars(0)} }}
  @media (prefers-color-scheme: dark) {{ :root {{ color-scheme: dark; {_color_vars(1)} }} }}
  *, *::before, *::after {{ box-sizing: border-box; }}
  body {{ margin: 0; min-height: 100vh; display: grid; place-items: center;
          color: var(--text);
          background:
            radial-gradient(ellipse 42rem 36rem at 76% 21rem, var(--glow-1), transparent) fixed,
            radial-gradient(ellipse 35rem 30rem at 95% 35rem, var(--glow-2), transparent) fixed,
            var(--canvas);
          font: 14px/20px "Inter", system-ui, -apple-system, "Segoe UI", sans-serif;
          -webkit-font-smoothing: antialiased; }}
  main {{ width: min(420px, calc(100vw - 32px)); padding: 32px 0; }}
  .brand {{ display: flex; align-items: center; gap: 10px; margin: 0 0 24px 4px;
            font: 400 20px/28px "Days One", "Inter", system-ui, sans-serif; }}
  .card {{ background: var(--surface); border: 1px solid var(--border); border-radius: 10px;
           padding: 24px; box-shadow: 0 1px 2px rgba(15, 21, 32, .06); }}
  h1 {{ font-size: 24px; line-height: 30px; font-weight: 600; margin: 0 0 20px; }}
  p {{ margin: 0 0 12px; }}
  ul {{ margin: 0 0 16px; padding-left: 20px; }}
  li {{ margin: 4px 0; }}
  label {{ display: block; margin: 0 0 16px; font-weight: 600; }}
  input {{ display: block; width: 100%; height: 36px; margin-top: 8px; padding: 0 12px;
           border: 1px solid var(--border-control); border-radius: 8px; background: var(--surface);
           color: var(--text); font: inherit; font-weight: 400; }}
  .actions {{ display: flex; gap: 8px; flex-wrap: wrap; margin-top: 8px; }}
  button {{ height: 36px; padding: 0 16px; border-radius: 8px; border: 1px solid var(--action);
            background: var(--action); color: var(--on-action); font: inherit; font-weight: 600;
            cursor: pointer; }}
  button:hover {{ background: var(--action-hover); border-color: var(--action-hover); }}
  button.secondary {{ background: var(--surface); color: var(--text);
                      border-color: var(--border-control); }}
  button.secondary:hover {{ background: var(--surface-muted); }}
  :focus-visible {{ outline: 2px solid var(--focus); outline-offset: 2px; }}
  .err {{ padding: 12px 16px; border-radius: 10px; background: var(--error-bg); color: var(--error);
          font-size: 13px; line-height: 18px; font-weight: 600; }}
  .hint {{ font-size: 13px; line-height: 18px; color: var(--text-2); }}
  label.check {{ display: flex; gap: 10px; align-items: flex-start; margin: 4px 0 16px;
                 padding: 12px; border: 1px solid var(--border); border-radius: 8px; }}
  label.check input {{ flex: none; width: 16px; height: 16px; margin: 2px 0 0; }}
  label.check .hint {{ display: block; margin-top: 4px; font-weight: 400; }}
  @media (max-width: 767px) {{ input, button {{ height: 44px; }} }}
  details {{ margin-top: 20px; padding-top: 16px; border-top: 1px solid var(--border); }}
  summary {{ cursor: pointer; color: var(--action); font-size: 13px; font-weight: 600; }}
  details[open] summary {{ margin-bottom: 12px; }}
  code {{ font: 13px/20px ui-monospace, "SF Mono", "Cascadia Code", Menlo, Consolas, monospace;
          background: var(--surface-muted); padding: 1px 6px; border-radius: 6px;
          overflow-wrap: anywhere; }}
  .cmd code {{ display: block; padding: 8px 12px; border-radius: 8px; }}
"""

#: The palaia logo (three rings, the website header's HubMark), inline (no request).
_PAGE_MARK = (
    '<svg width="24" height="24" viewBox="0 0 40 40" fill="none" stroke-width="3"'
    ' aria-hidden="true">'
    '<defs><linearGradient id="palaia-mark" x2="1" y2="1">'
    '<stop style="stop-color:var(--brand-from)"/>'
    '<stop offset=".55" style="stop-color:var(--brand-via)"/>'
    '<stop offset="1" style="stop-color:var(--brand-to)"/></linearGradient></defs>'
    '<g stroke="url(#palaia-mark)"><ellipse cx="20" cy="16" rx="9" ry="14"/>'
    '<ellipse cx="20" cy="16" rx="9" ry="14" transform="rotate(120 20 20)"/>'
    '<ellipse cx="20" cy="16" rx="9" ry="14" transform="rotate(240 20 20)"/></g></svg>'
)


def _escape_braces(text: str) -> str:
    return text.replace("{", "{{").replace("}", "}}")


#: Deliberately one self-contained page with no external assets: this form is
#: served before any session exists, so it must not depend on the dashboard
#: build being present, and it must not load anything from a third party.
#: Styled with the design system's tokens (v3/docs/design/system.md); fonts
#: fall back to the system's own when Inter is not installed.
_PAGE_TEMPLATE = (
    "<!doctype html>\n"
    '<html lang="{lang}"><head><meta charset="utf-8">\n'
    '<meta name="viewport" content="width=device-width, initial-scale=1">\n'
    '<meta name="referrer" content="no-referrer">\n'
    '<meta name="color-scheme" content="light dark">\n'
    "<title>{title}</title>\n"
    f"<style>{_escape_braces(_PAGE_STYLE)}</style></head>\n"
    f'<body><main><div class="brand">{_escape_braces(_PAGE_MARK)}<span>palaia</span></div>'
    '<div class="card">{body}</div></main></body></html>\n'
)


__all__ = [
    "LOGOUT_PATH",
    "MCP_PROTECTED_RESOURCE_PATH",
    "METADATA_PATH",
    "OIDC_METADATA_PATH",
    "PROTECTED_RESOURCE_PATH",
    "build_oauth_router",
]
