"""REST for signing in to outside MCP servers (SPEC-706).

Every route under ``/api/gateway/upstreams/{key}/sign-in`` is the owner's,
in the dashboard: the dashboard's sign-in and the cross-site guard protect
them like every other ``/api/`` route, and every one that starts, completes,
changes or ends a sign-in needs a signed-in owner in every mode, like the
credential routes (SPEC-705 "Safety"): in the ``locked`` posture everyone on
the network may use the dashboard, and must not be able to sign the owner
out or connect a server to an account of their own. None of their answers has a field a
token, a refresh token, a code verifier or a client secret could be put in
(:class:`SignInStateOut`, :class:`SignInOptionsOut`, :class:`SignInStartOut`);
the one place such a value travels inbound is the client secret in
``PUT …/sign-in/client``, which goes straight into the secret store.

``GET /api/gateway/upstream-oauth/callback`` is where an authorization server
sends the owner's browser back to a dashboard the owner opened over HTTPS.
It completes only a sign-in this hub started (its ``state``), once, and only
in a browser the owner is signed in on (the session cookie is ``SameSite=Lax``,
so it comes along on this top-level return from another site); without one it
leaves the ``state`` untouched and answers with a page that asks the owner to
sign in to the dashboard. The dashboard's session gate lets this one path
through without a session for that reason
(:data:`~palaia_hub.admin_session.SESSION_OPTIONAL_PATHS`): its page, not the
gate's JSON, is what the browser shows. It then sends the browser to the
fixed address ``/add-ons`` — never to an address taken from the request, so
it cannot be used to redirect anywhere else.

``GET /oauth/upstream/callback`` is the return on the hub's public address,
where nobody is signed in. It keeps the answer with the pending sign-in its
``state`` names and says to go back to palaia, whatever the answer holds; it
completes nothing, and tells a caller without such a ``state`` nothing. The
dashboard that started the sign-in asks ``POST …/sign-in/finish`` until the
answer is there; that owner-only route checks it and completes the sign-in.

Saving a client and starting a sign-in carry the issuer and resource the
owner saw (:class:`~palaia_hub.upstream.oauth.Confirmed`); when discovery now
finds others, the answer is ``409`` and nothing was stored or sent.
"""

from __future__ import annotations

import asyncio
import base64
import hashlib
import html
import logging
from collections.abc import Awaitable, Callable
from typing import Literal

from fastapi import APIRouter, HTTPException, Request
from fastapi.responses import HTMLResponse, Response
from pydantic import BaseModel, ConfigDict, Field

from ..admin_session import (
    owner_only_route,
    refuse_without_owner,
    require_owner_session,
    session_owner,
)
from ..i18n import define_messages
from ..security.headers import API_CSP
from .models import UpstreamConfig, UpstreamOAuthConfig
from .oauth import (
    CALLBACK_PATH,
    LOOPBACK_REDIRECT_URI,
    PUBLIC_RETURN_PATH,
    Confirmed,
    ReturnVia,
    SignInChangedError,
    SignInState,
    UnknownSignInError,
    UpstreamOAuth,
)
from .oauth_protocol import OAuthError
from .secrets import SecretStoreError
from .service import UpstreamNotConfiguredError, UpstreamService

logger = logging.getLogger("palaia_hub.upstream.oauth_api")

#: Where the browser goes after the HTTPS callback: the dashboard's add-ons
#: page, fixed. Only the server's key (``[a-z0-9_-]``) is added.
AFTER_SIGN_IN_PATH = "/add-ons"

_NO_STORE = {"Cache-Control": "no-store"}

_T = define_messages(
    "upstream_oauth_api",
    {
        "en": {
            "owner_only_sign_in": (
                "Only a signed-in owner can sign palaia in to an outside server, and nobody is "
                "signed in to this dashboard: without sign-in, anyone on your network could sign "
                "you out or connect the server to their own account. Fix: turn on sign-in in "
                "Settings › Access & sign-in, then sign in."
            ),
            "callback_owner_only": (
                "palaia finishes a sign-in to an outside server only in a browser that is "
                "signed in to its dashboard. Sign in to the dashboard in this browser, then "
                "reload this page, or start the sign-in again on the Add-ons page."
            ),
            "owner_only_signed_in_server": (
                "Only a signed-in owner can change the address of, remove or uninstall an add-on "
                "you signed in to: that ends your sign-in there, and nobody is signed in to this "
                "dashboard. Fix: sign in to the dashboard, or turn on sign-in in "
                "Settings › Access & sign-in."
            ),
            "no_sign_in": "{name} does not use a sign-in.",
            "bad_scope": "a scope is printable characters without spaces, quotes or backslashes.",
            "page_lang": "en",
            "returned_title": "palaia: sign-in received",
            "returned_heading": "Back to palaia",
            "returned": (
                "You can close this tab. palaia continues in the window where you started the "
                "sign-in."
            ),
            "not_waiting": (
                "This sign-in is no longer waiting for an answer: it expired, was already used, "
                "or was not started by palaia. Close this tab and start the sign-in again in "
                "palaia."
            ),
            "page_title": "palaia: sign-in not completed",
            "page_heading": "Sign-in not completed",
            "page_back": "Back to Add-ons",
        },
        "de": {
            "owner_only_sign_in": (
                "Nur ein angemeldeter Inhaber kann palaia bei einem externen Server "
                "anmelden, und am Dashboard ist niemand angemeldet: Ohne Anmeldung könnte "
                "jeder in deinem Netzwerk dich abmelden oder den Server mit seinem eigenen "
                "Konto verbinden. Schalte unter Einstellungen › Zugang & Anmeldung die "
                "Anmeldung ein und melde dich dann an."
            ),
            "callback_owner_only": (
                "palaia schließt die Anmeldung bei einem externen Server nur in einem Browser "
                "ab, der am Dashboard angemeldet ist. Melde dich in diesem Browser am "
                "Dashboard an und lade diese Seite neu, oder starte die Anmeldung auf der "
                "Seite Add-ons noch einmal."
            ),
            "owner_only_signed_in_server": (
                "Nur ein angemeldeter Inhaber kann die Adresse eines Add-ons ändern, es "
                "entfernen oder deinstallieren, bei dem du angemeldet bist: Das beendet deine "
                "Anmeldung dort, und am Dashboard ist niemand angemeldet. Melde dich am "
                "Dashboard an oder schalte unter Einstellungen › Zugang & Anmeldung die "
                "Anmeldung ein."
            ),
            "no_sign_in": "{name} verwendet keine Anmeldung.",
            "bad_scope": (
                "Ein Scope besteht aus druckbaren Zeichen ohne Leerzeichen, Anführungszeichen "
                "oder Backslashes."
            ),
            "page_lang": "de",
            "returned_title": "palaia: Anmeldung angekommen",
            "returned_heading": "Zurück zu palaia",
            "returned": (
                "Du kannst diesen Tab schließen. palaia macht in dem Fenster weiter, in dem du "
                "die Anmeldung gestartet hast."
            ),
            "not_waiting": (
                "Diese Anmeldung wartet auf keine Antwort mehr: Sie ist abgelaufen, wurde schon "
                "benutzt oder nicht von palaia gestartet. Schließ diesen Tab und starte die "
                "Anmeldung in palaia neu."
            ),
            "page_title": "palaia: Anmeldung nicht abgeschlossen",
            "page_heading": "Anmeldung nicht abgeschlossen",
            "page_back": "Zurück zu Add-ons",
        },
        "es": {
            "owner_only_sign_in": (
                "Solo un propietario con la sesión iniciada puede iniciar sesión de palaia en "
                "un servidor externo, y nadie ha iniciado sesión en este panel: sin inicio de "
                "sesión, cualquiera de tu red podría cerrarte la sesión o conectar el servidor "
                "a su propia cuenta. Activa el inicio de sesión en Ajustes › Acceso e inicio "
                "de sesión y luego inicia sesión."
            ),
            "callback_owner_only": (
                "palaia solo termina un inicio de sesión en un servidor externo en un "
                "navegador que haya iniciado sesión en su panel. Inicia sesión en el panel en "
                "este navegador y recarga esta página, o empieza el inicio de sesión de nuevo "
                "en la página Complementos."
            ),
            "owner_only_signed_in_server": (
                "Solo un propietario con la sesión iniciada puede cambiar la dirección de un "
                "complemento en el que iniciaste sesión, quitarlo o desinstalarlo: eso termina "
                "tu inicio de sesión allí, y nadie ha iniciado sesión en este panel. Inicia "
                "sesión en el panel o activa el inicio de sesión en Ajustes › Acceso e inicio "
                "de sesión."
            ),
            "no_sign_in": "{name} no usa inicio de sesión.",
            "bad_scope": (
                "Un scope son caracteres imprimibles sin espacios, comillas ni barras invertidas."
            ),
            "page_lang": "es",
            "returned_title": "palaia: inicio de sesión recibido",
            "returned_heading": "Vuelve a palaia",
            "returned": (
                "Puedes cerrar esta pestaña. palaia continúa en la ventana donde empezaste el "
                "inicio de sesión."
            ),
            "not_waiting": (
                "Este inicio de sesión ya no espera respuesta: caducó, ya se usó o no lo empezó "
                "palaia. Cierra esta pestaña y empieza de nuevo el inicio de sesión en palaia."
            ),
            "page_title": "palaia: inicio de sesión sin completar",
            "page_heading": "Inicio de sesión sin completar",
            "page_back": "Volver a Complementos",
        },
        "fr": {
            "owner_only_sign_in": (
                "Seul un propriétaire connecté peut connecter palaia à un serveur externe, et "
                "personne n'est connecté à ce tableau de bord : sans connexion, n'importe qui "
                "sur ton réseau pourrait te déconnecter ou relier le serveur à son propre "
                "compte. Active la connexion dans Réglages › Accès et connexion, puis "
                "connecte-toi."
            ),
            "callback_owner_only": (
                "palaia ne termine une connexion à un serveur externe que dans un navigateur "
                "connecté à son tableau de bord. Connecte-toi au tableau de bord dans ce "
                "navigateur, puis recharge cette page, ou relance la connexion sur la page "
                "Modules."
            ),
            "owner_only_signed_in_server": (
                "Seul un propriétaire connecté peut changer l'adresse d'un module auquel tu "
                "t'es connecté, le retirer ou le désinstaller : cela met fin à ta connexion "
                "là-bas, et personne n'est connecté à ce tableau de bord. Connecte-toi au "
                "tableau de bord ou active la connexion dans Réglages › Accès et connexion."
            ),
            "no_sign_in": "{name} n'utilise pas de connexion.",
            "bad_scope": (
                "Un scope est composé de caractères imprimables, sans espaces, guillemets ni "
                "barres obliques inverses."
            ),
            "page_lang": "fr",
            "returned_title": "palaia : connexion reçue",
            "returned_heading": "Retourne à palaia",
            "returned": (
                "Tu peux fermer cet onglet. palaia continue dans la fenêtre où tu as lancé la "
                "connexion."
            ),
            "not_waiting": (
                "Cette connexion n'attend plus de réponse : elle a expiré, a déjà été utilisée "
                "ou n'a pas été lancée par palaia. Ferme cet onglet et relance la connexion "
                "dans palaia."
            ),
            "page_title": "palaia : connexion non terminée",
            "page_heading": "Connexion non terminée",
            "page_back": "Retour aux modules",
        },
        "it": {
            "owner_only_sign_in": (
                "Solo un proprietario che ha effettuato l'accesso può far accedere palaia a un "
                "server esterno, e nessuno ha effettuato l'accesso a questa dashboard: senza "
                "accesso, chiunque nella tua rete potrebbe disconnetterti o collegare il "
                "server al proprio account. Attiva l'accesso in Impostazioni › Accesso e "
                "login, poi accedi."
            ),
            "callback_owner_only": (
                "palaia completa un accesso a un server esterno solo in un browser che ha "
                "effettuato l'accesso alla sua dashboard. Accedi alla dashboard in questo browser "
                "e ricarica questa pagina, oppure riavvia l'accesso nella pagina Componenti "
                "aggiuntivi."
            ),
            "owner_only_signed_in_server": (
                "Solo un proprietario che ha effettuato l'accesso può cambiare l'indirizzo di "
                "un componente aggiuntivo a cui hai effettuato l'accesso, rimuoverlo o "
                "disinstallarlo: ciò termina il tuo accesso lì, e nessuno ha effettuato "
                "l'accesso a questa dashboard. Accedi alla dashboard oppure attiva l'accesso in "
                "Impostazioni › Accesso e login."
            ),
            "no_sign_in": "{name} non usa un accesso.",
            "bad_scope": (
                "Uno scope è composto da caratteri stampabili, senza spazi, virgolette o "
                "barre rovesciate."
            ),
            "page_lang": "it",
            "returned_title": "palaia: accesso ricevuto",
            "returned_heading": "Torna a palaia",
            "returned": (
                "Puoi chiudere questa scheda. palaia continua nella finestra in cui hai avviato "
                "l'accesso."
            ),
            "not_waiting": (
                "Questo accesso non attende più una risposta: è scaduto, è già stato usato o "
                "non è stato avviato da palaia. Chiudi questa scheda e riavvia l'accesso in "
                "palaia."
            ),
            "page_title": "palaia: accesso non completato",
            "page_heading": "Accesso non completato",
            "page_back": "Torna ai componenti aggiuntivi",
        },
    },
)

#: The 403 of every route that starts, completes, changes or ends a sign-in
#: without an owner session (English; the routes answer in the request's language).
OWNER_ONLY_SIGN_IN_DETAIL = _T.later("owner_only_sign_in").render("en")

#: The page of the HTTPS callback when the browser it arrives in is not
#: signed in to the dashboard. The sign-in it answers stays pending.
CALLBACK_OWNER_ONLY_DETAIL = _T.later("callback_owner_only").render("en")

#: The 403 of changing the address of, removing or uninstalling a server
#: palaia keeps a sign-in (or a client) for, without an owner session.
OWNER_ONLY_SIGNED_IN_SERVER_DETAIL = _T.later("owner_only_signed_in_server").render("en")


def refuse_unless_owner_for_sign_in(
    request: Request, oauth: UpstreamOAuth | None, key: str
) -> None:
    """403 without an owner session when palaia keeps a sign-in or a client
    for ``key``: changing its address or removing it ends that sign-in,
    which only the owner may do (like signing out). A server without one
    stays as open as before."""
    if oauth is not None and oauth.holds_sign_in(key):
        refuse_without_owner(request, _T("owner_only_signed_in_server"))


class SignInStateOut(BaseModel):
    """One server's sign-in, as the dashboard shows it. No token field, by design."""

    model_config = ConfigDict(extra="forbid")

    key: str
    state: Literal["signed_in", "sign_in_needed", "step_up_needed"]
    issuer: str | None
    #: The scopes granted.
    scopes: list[str]
    #: The scopes a ``403 insufficient_scope`` asked for, not granted yet.
    step_up_scopes: list[str]
    expires_at: float | None
    #: ``pre-registered`` (a client ID the owner entered) or ``dynamic``.
    client: str | None
    detail: str
    #: Everyone who uses this server's tools through palaia acts as the
    #: owner there — said plainly wherever the sign-in is shown.
    acts_as_owner: bool = True


class SignInOptionsOut(BaseModel):
    model_config = ConfigDict(extra="forbid")

    key: str
    issuer: str
    resource: str
    offered_scopes: list[str]
    default_scopes: list[str]
    registration: Literal["pre-registered", "dynamic", "needs-client"]
    redirect_uri: str
    #: The address a client can be registered with instead, for a service that
    #: does not take ``redirect_uri``: the owner pastes the address the
    #: browser lands on.
    paste_redirect_uri: str = LOOPBACK_REDIRECT_URI
    #: How the browser comes back. ``dashboard``: to this dashboard, which
    #: completes the sign-in. ``public``: to the hub's public address; ask
    #: ``POST …/sign-in/finish``. ``paste``: nothing listens there; the owner
    #: pastes the address the browser lands on (``POST …/sign-in/complete``).
    return_via: ReturnVia


class SignInStartRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    scopes: list[str] = Field(default_factory=list)
    #: Return to the address the owner pastes, also when the hub has a better
    #: one: some services refuse that only on their sign-in page.
    paste: bool = False
    #: The issuer and resource the owner saw (:class:`SignInOptionsOut`).
    issuer: str
    resource: str


class SignInStartOut(BaseModel):
    model_config = ConfigDict(extra="forbid")

    authorization_url: str
    redirect_uri: str
    return_via: ReturnVia
    expires_at: float


class SignInFinishRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    #: Which sign-in the dashboard waits for: ``expires_at`` of its
    #: :class:`SignInStartOut`.
    expires_at: float | None = None


class SignInFinishOut(BaseModel):
    model_config = ConfigDict(extra="forbid")

    #: ``True``: the browser has not come back yet; ask again.
    waiting: bool
    sign_in: SignInStateOut


class SignInCompleteRequest(BaseModel):
    """The address the browser landed on, pasted by the owner."""

    model_config = ConfigDict(extra="forbid")

    address: str


class SignInClientRequest(BaseModel):
    """A client the owner registered at the authorization server."""

    model_config = ConfigDict(extra="forbid")

    client_id: str
    client_secret: str | None = None
    #: Registered there with ``paste_redirect_uri`` instead of ``redirect_uri``.
    paste: bool = False
    #: The issuer and resource the owner saw (:class:`SignInOptionsOut`):
    #: the client is kept for that issuer only.
    issuer: str
    resource: str


def state_out(key: str, state: SignInState) -> SignInStateOut:
    return SignInStateOut(
        key=key,
        state=state.state,
        issuer=state.issuer,
        scopes=list(state.scopes),
        step_up_scopes=list(state.step_up_scopes),
        expires_at=state.expires_at,
        client=state.client,
        detail=state.localized_detail,
    )


def build_upstream_oauth_router(
    oauth: UpstreamOAuth,
    upstream_service: UpstreamService,
    *,
    refresh: Callable[[list[str]], Awaitable[object]] | None = None,
) -> APIRouter:
    """The sign-in routes, and the hook that follows a sign-in change.

    Args:
        oauth: the hub's sign-ins.
        upstream_service: where a server's address and status come from.
        refresh: how a change of a server's reachability reaches the
            profiles mounting it — normally
            :meth:`~palaia_hub.gateway.dynamic.DynamicGateway.refresh_upstreams`.
    """
    router = APIRouter(tags=["gateway"])
    owner = APIRouter(
        tags=["gateway"],
        dependencies=[require_owner_session(_T.later("owner_only_sign_in"))],
        route_class=owner_only_route(_T.later("owner_only_sign_in")),
    )
    background: set[asyncio.Task[None]] = set()

    async def _follow(key: str) -> None:
        """Probe ``key`` again and let its profiles follow a change."""
        try:
            before = upstream_service.status(key).up
            await upstream_service.probe(key)
            if refresh is not None and upstream_service.status(key).up != before:
                await refresh([key])
        except UpstreamNotConfiguredError:
            return

    async def _follow_quietly(key: str) -> None:
        try:
            await _follow(key)
        except Exception:  # noqa: BLE001 - a background follow-up must not break anything
            logger.exception("following the sign-in change of %r failed", key)

    def _on_change(key: str) -> None:
        try:
            loop = asyncio.get_running_loop()
        except RuntimeError:  # pragma: no cover - no loop, nothing to follow
            return
        task = loop.create_task(_follow_quietly(key))
        background.add(task)
        task.add_done_callback(background.discard)

    oauth.on_change = _on_change

    def _oauth_config(key: str) -> UpstreamConfig:
        try:
            config = upstream_service.config(key)
        except UpstreamNotConfiguredError as exc:
            raise HTTPException(status_code=404, detail=str(exc)) from exc
        if config.oauth is None or config.url is None:
            raise HTTPException(
                status_code=400,
                detail=_T("no_sign_in", name=config.display_name),
            )
        return config

    def _refused(exc: Exception) -> HTTPException:
        # Every message of these errors names servers and steps, never a
        # value (see palaia_hub.upstream.oauth_protocol).
        status = 409 if isinstance(exc, SignInChangedError) else 400
        return HTTPException(status_code=status, detail=str(exc))

    @router.get("/api/gateway/upstreams/{key}/sign-in", response_model=SignInStateOut)
    async def sign_in_state(key: str) -> SignInStateOut:
        _oauth_config(key)
        return state_out(key, oauth.state(key))

    @owner.post("/api/gateway/upstreams/{key}/sign-in/options", response_model=SignInOptionsOut)
    async def sign_in_options(key: str, request: Request) -> SignInOptionsOut:
        """Ask the server how to sign in, and what to offer the owner."""
        config = _oauth_config(key)
        assert config.url is not None and config.oauth is not None
        try:
            options = await oauth.options(
                key,
                config.url,
                preset=config.oauth.scopes,
                dashboard=request.headers.get("origin"),
            )
        except OAuthError as exc:
            raise _refused(exc) from exc
        return SignInOptionsOut(
            key=key,
            issuer=options.issuer,
            resource=options.resource,
            offered_scopes=list(options.offered_scopes),
            default_scopes=list(options.default_scopes),
            registration=options.registration,  # type: ignore[arg-type]
            redirect_uri=options.redirect_uri,
            return_via=options.return_via,
        )

    @owner.post("/api/gateway/upstreams/{key}/sign-in/start", response_model=SignInStartOut)
    async def sign_in_start(key: str, body: SignInStartRequest, request: Request) -> SignInStartOut:
        """Prepare a sign-in with the scopes the owner chose."""
        config = _oauth_config(key)
        assert config.url is not None
        try:
            started = await oauth.start(
                key,
                config.url,
                scopes=_checked_scopes(body.scopes),
                confirmed=Confirmed(issuer=body.issuer, resource=body.resource),
                dashboard=request.headers.get("origin"),
                paste=body.paste,
            )
        except (OAuthError, SecretStoreError) as exc:
            raise _refused(exc) from exc
        return SignInStartOut(
            authorization_url=started.authorization_url,
            redirect_uri=started.redirect_uri,
            return_via=started.return_via,
            expires_at=started.expires_at,
        )

    @owner.post("/api/gateway/upstreams/{key}/sign-in/complete", response_model=SignInStateOut)
    async def sign_in_complete(key: str, body: SignInCompleteRequest) -> SignInStateOut:
        """Finish a sign-in from the address the owner pasted."""
        _oauth_config(key)
        try:
            await oauth.complete_pasted(key, body.address)
        except (OAuthError, SecretStoreError) as exc:
            raise _refused(exc) from exc
        await _follow(key)
        return state_out(key, oauth.state(key))

    @owner.post("/api/gateway/upstreams/{key}/sign-in/finish", response_model=SignInFinishOut)
    async def sign_in_finish(key: str, body: SignInFinishRequest | None = None) -> SignInFinishOut:
        """Whether the sign-in a dashboard waits for is complete; finishes one
        whose answer arrived at the hub's public address."""
        _oauth_config(key)
        try:
            finished = await oauth.complete_returned(key, body.expires_at if body else None)
        except (OAuthError, SecretStoreError) as exc:
            raise _refused(exc) from exc
        if finished:
            await _follow(key)
        return SignInFinishOut(waiting=not finished, sign_in=state_out(key, oauth.state(key)))

    @owner.put("/api/gateway/upstreams/{key}/sign-in/client", response_model=SignInStateOut)
    async def sign_in_client(
        key: str, body: SignInClientRequest, request: Request
    ) -> SignInStateOut:
        """Keep a client ID (and secret) the owner registered there."""
        config = _oauth_config(key)
        assert config.url is not None
        try:
            await oauth.set_client(
                key,
                config.url,
                client_id=body.client_id,
                client_secret=body.client_secret,
                confirmed=Confirmed(issuer=body.issuer, resource=body.resource),
                dashboard=request.headers.get("origin"),
                paste=body.paste,
            )
        except (OAuthError, SecretStoreError) as exc:
            raise _refused(exc) from exc
        return state_out(key, oauth.state(key))

    @owner.delete("/api/gateway/upstreams/{key}/sign-in/client", status_code=204)
    async def sign_in_client_remove(key: str) -> Response:
        """Forget the clients palaia uses there, and with them the sign-in."""
        _oauth_config(key)
        oauth.remove_clients(key)
        await _follow(key)
        return Response(status_code=204)

    @owner.delete("/api/gateway/upstreams/{key}/sign-in", status_code=204)
    async def sign_out(key: str) -> Response:
        """Drop the tokens; the next tool call says sign-in needed."""
        _oauth_config(key)
        oauth.sign_out(key)
        await _follow(key)
        return Response(status_code=204)

    @router.get(CALLBACK_PATH, response_model=None)
    async def callback(request: Request) -> Response:
        """The authorization server's answer, on a dashboard opened over HTTPS."""
        if session_owner(request.scope) is None:
            # Before the state is looked at: it stays pending.
            return _page(403, _T("callback_owner_only"))
        try:
            key = await oauth.complete_callback(request.query_params.multi_items())
        except (OAuthError, SecretStoreError) as exc:
            return _page(400, str(exc))
        await _follow(key)
        return _returned_page(f"{AFTER_SIGN_IN_PATH}?signed_in={key}")

    @router.get(PUBLIC_RETURN_PATH, response_model=None)
    async def public_return(request: Request) -> Response:
        """The authorization server's answer, on the hub's public address."""
        try:
            oauth.hold_answer(request.query_params.multi_items())
        except UnknownSignInError:
            return _public_page(400, _T("page_title"), _T("page_heading"), _T("not_waiting"))
        return _returned_page()

    router.include_router(owner)
    return router


def _checked_scopes(scopes: list[str]) -> list[str]:
    try:
        return UpstreamOAuthConfig(scopes=scopes).scopes or []
    except ValueError as exc:
        raise HTTPException(
            status_code=400,
            detail=_T("bad_scope"),
        ) from exc


#: The page the service returns to ends its own tab: the sign-in goes on in the
#: dashboard. The dashboard cannot close the tab, because it gives up its link
#: to a tab that shows an outside service's page. Where the browser does not
#: let the page close itself, it goes on to the dashboard if that is at this
#: address, and otherwise says what to do.
_CLOSE_TAB_SCRIPT = (
    "window.close();"
    "const next=document.querySelector('a');"
    "if(next)setTimeout(()=>location.replace(next.href),500);"
)
_CLOSE_TAB_CSP = (
    f"{API_CSP}; script-src 'sha256-"
    f"{base64.b64encode(hashlib.sha256(_CLOSE_TAB_SCRIPT.encode()).digest()).decode()}'"
)


def _returned_page(dashboard: str | None = None) -> HTMLResponse:
    """The service's answer arrived; ``dashboard`` is where it can be seen
    from here, ``None`` on the public address."""
    heading = html.escape(_T("returned_heading"))
    link = f"<p><a href='{html.escape(dashboard)}'>{heading}</a></p>" if dashboard else ""
    body = (
        f"<!doctype html><html lang={_T('page_lang')}><meta charset=utf-8>"
        "<meta name=viewport content='width=device-width, initial-scale=1'>"
        f"<title>{html.escape(_T('returned_title'))}</title>"
        f"<body><h1>{heading}</h1><p>{html.escape(_T('returned'))}</p>{link}"
        f"<script>{_CLOSE_TAB_SCRIPT}</script></body></html>"
    )
    return HTMLResponse(body, headers={**_NO_STORE, "Content-Security-Policy": _CLOSE_TAB_CSP})


def _public_page(status: int, title: str, heading: str, message: str) -> HTMLResponse:
    """A page of the public address: no link, the dashboard is not there."""
    body = (
        f"<!doctype html><html lang={_T('page_lang')}><meta charset=utf-8>"
        "<meta name=viewport content='width=device-width, initial-scale=1'>"
        f"<title>{html.escape(title)}</title>"
        f"<body><h1>{html.escape(heading)}</h1><p>{html.escape(message)}</p></body></html>"
    )
    return HTMLResponse(body, status_code=status, headers=_NO_STORE)


def _page(status: int, message: str) -> HTMLResponse:
    """A plain page for a refused answer; every word escaped."""
    body = (
        f"<!doctype html><html lang={_T('page_lang')}><meta charset=utf-8>"
        f"<title>{html.escape(_T('page_title'))}</title>"
        "<body>"
        f"<h1>{html.escape(_T('page_heading'))}</h1>"
        f"<p>{html.escape(message)}</p>"
        f"<p><a href='{AFTER_SIGN_IN_PATH}'>{html.escape(_T('page_back'))}</a></p></body></html>"
    )
    return HTMLResponse(body, status_code=status, headers=_NO_STORE)


__all__ = [
    "AFTER_SIGN_IN_PATH",
    "CALLBACK_OWNER_ONLY_DETAIL",
    "OWNER_ONLY_SIGNED_IN_SERVER_DETAIL",
    "OWNER_ONLY_SIGN_IN_DETAIL",
    "SignInClientRequest",
    "SignInCompleteRequest",
    "SignInFinishOut",
    "SignInOptionsOut",
    "SignInStartOut",
    "SignInStartRequest",
    "SignInStateOut",
    "build_upstream_oauth_router",
    "refuse_unless_owner_for_sign_in",
    "state_out",
]
