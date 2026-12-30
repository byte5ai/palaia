"""The authorization server itself: discovery, authorize, token, revoke, register.

One class, :class:`AuthorizationServer`, holds every protocol decision; the
HTTP layer (:mod:`palaia_hub.oauth.routes`) only parses requests, calls a
method here, and serializes the result. That split is deliberate — it keeps
the security-relevant logic testable without a transport and keeps the route
handlers too thin to hide a decision in.

Grants supported, and their fences:

* **Authorization code + PKCE (S256)** for interactive clients. PKCE is
  mandatory for *every* client, no exceptions and no ``plain``. Interactive
  clients are public clients: a code or refresh request that authenticates
  the client (a secret, a client assertion) is refused with
  ``invalid_client`` (issue #726).
* **Refresh token**, with the grace-windowed rotation of
  :meth:`palaia_hub.oauth.store.OAuthStore.rotate_refresh_token` — issued and
  accepted only for a client whose stored registration includes the
  ``refresh_token`` grant (issue #717). A client that omits ``grant_types``
  is registered with it (:func:`palaia_hub.oauth.cimd.narrow_grant_types`).
* **Client credentials** for machine identities only — and a machine identity
  can only exist because an operator provisioned it
  (:func:`palaia_hub.oauth.clients.provision_machine_client`). It is pinned to
  one audience, gets no refresh token, and its scope set cannot be widened by
  the request.

Two invariants worth stating once, because everything below depends on them:

1. **The ``aud`` claim is always composed by
   :class:`palaia_hub.oauth.resources.ResourceRegistry`**, never copied from
   the client's ``resource`` parameter (MASTERPLAN §5.5's resolved-audience
   lesson).
2. **Nothing here logs a credential.** Log lines name a ``client_id``, a
   profile, a grant id and an outcome; never a code, token, verifier, secret
   or password. The redaction filter is the net, not the plan.

**Consent is a separate step (issue #328).** SPEC-203 shipped ``/authorize``
issuing a code as soon as the owner had a live session — silent
authorization, which meant a signed-in owner lured onto a crafted
``/authorize`` URL naming an attacker-controlled client and redirect URI
handed that client a code it could exchange (the attacker chose the PKCE
challenge). :meth:`AuthorizationServer.authorize` now validates the request
and returns :class:`ConsentRequired` for a plain ``GET``; the route renders
who is asking (client name, redirect target, scopes) and a form whose
``POST`` carries the session's double-submit CSRF token — the same token the
sign-in form and the dashboard use. Only ``decision="allow"`` on that POST
mints a code; ``"deny"`` sends the client ``access_denied``. A link alone can
therefore never authorize anything: it takes the owner's click, on this
origin, in a session that also holds the CSRF cookie.
"""

from __future__ import annotations

import hmac
import logging
from collections.abc import Callable, Mapping, Sequence
from dataclasses import dataclass
from datetime import UTC, datetime
from pathlib import Path
from urllib.parse import parse_qsl, urlencode, urlsplit, urlunsplit

from ..auth.hashing import spend_constant_time_miss, verify_secret
from ..auth.scopes import HUB_ADMIN_SCOPE
from ..config import HubConfig, OAuthSettings, palaia_home
from ..i18n import define_messages
from ..profile_generations import GENERATION_CLAIM, Generation
from . import pkce
from .cimd import CimdFetcher, match_redirect_uri
from .clients import register_dcr_client, resolve_client
from .errors import OAuthError
from .idp import HttpxIdpHttp, IdpHttp, IdpProvider, build_idp_provider, is_allowed_user
from .keys import ALGORITHM, SigningKey, now_seconds
from .login import LoginThrottle, verify_owner_password
from .models import ClientRow, GrantRow, IssuedTokens, SignedInApp
from .resources import ResourceRegistry
from .secrets_util import hash_secret, new_secret
from .store import OAuthStore
from .usage import ClientUseRecorder

logger = logging.getLogger("palaia_hub.oauth.service")

#: What a person reads on the authorization error page (issue 718).
_T = define_messages(
    "oauth.service",
    {
        "en": {
            "client_id_required": "client_id is required.",
            "redirect_uri_required": (
                "redirect_uri is required because this client registered more than one."
            ),
            "idp_not_configured": "no sign-in provider is configured.",
            "idp_not_bound": "the sign-in could not be bound to this browser.",
            "idp_denied": (
                "sign-in failed or expired. Fix: start the sign-in again from the beginning."
            ),
        },
        "de": {
            "client_id_required": "Der Anfrage fehlt die client_id.",
            "redirect_uri_required": (
                "Die Anfrage braucht eine redirect_uri, weil dieser Client mehr als eine "
                "registriert hat."
            ),
            "idp_not_configured": "Es ist kein Anmeldedienst eingerichtet.",
            "idp_not_bound": "Die Anmeldung ließ sich nicht an diesen Browser binden.",
            "idp_denied": (
                "Die Anmeldung ist fehlgeschlagen oder abgelaufen. Lösung: fang die Anmeldung "
                "noch einmal von vorn an."
            ),
        },
        "es": {
            "client_id_required": "A la solicitud le falta el client_id.",
            "redirect_uri_required": (
                "La solicitud necesita un redirect_uri, porque este cliente registró más de uno."
            ),
            "idp_not_configured": "No hay ningún proveedor de inicio de sesión configurado.",
            "idp_not_bound": "No se pudo vincular el inicio de sesión a este navegador.",
            "idp_denied": (
                "El inicio de sesión falló o caducó. Solución: vuelve a empezar el inicio de "
                "sesión desde el principio."
            ),
        },
        "fr": {
            "client_id_required": "Il manque le client_id dans la demande.",
            "redirect_uri_required": (
                "La demande doit indiquer un redirect_uri, car ce client en a enregistré plusieurs."
            ),
            "idp_not_configured": "Aucun fournisseur de connexion n'est configuré.",
            "idp_not_bound": "La connexion n'a pas pu être liée à ce navigateur.",
            "idp_denied": (
                "La connexion a échoué ou a expiré. Solution : recommence la connexion depuis "
                "le début."
            ),
        },
        "it": {
            "client_id_required": "Nella richiesta manca il client_id.",
            "redirect_uri_required": (
                "La richiesta deve indicare un redirect_uri, perché questo client ne ha "
                "registrati più di uno."
            ),
            "idp_not_configured": "Non è configurato alcun provider di accesso.",
            "idp_not_bound": "Non è stato possibile legare l'accesso a questo browser.",
            "idp_denied": (
                "L'accesso non è riuscito o è scaduto. Soluzione: ricomincia l'accesso dall'inizio."
            ),
        },
    },
)

GRANT_AUTHORIZATION_CODE = "authorization_code"
GRANT_REFRESH_TOKEN = "refresh_token"
GRANT_CLIENT_CREDENTIALS = "client_credentials"

SUPPORTED_GRANT_TYPES = (
    GRANT_AUTHORIZATION_CODE,
    GRANT_REFRESH_TOKEN,
    GRANT_CLIENT_CREDENTIALS,
)

#: Path of the sign-in form ``/authorize`` sends an unauthenticated operator to.
LOGIN_PATH = "/oauth/login"
AUTHORIZE_PATH = "/oauth/authorize"
TOKEN_PATH = "/oauth/token"
REVOKE_PATH = "/oauth/revoke"
REGISTER_PATH = "/oauth/register"
JWKS_PATH = "/.well-known/jwks.json"
#: The IdP sign-in hop (SPEC-204): started from the login page, comes back
#: here with the provider's ``code``/``state``.
IDP_START_PATH = "/oauth/idp/start"
IDP_CALLBACK_PATH = "/oauth/idp/callback"

#: How long a sign-in ticket (the opaque ``state``) lives before it expires
#: unused. Generous enough for a real browser hop through a provider's
#: consent screen, short enough that an abandoned ticket does not linger.
IDP_STATE_TTL_SECONDS = 600


@dataclass(frozen=True, slots=True)
class AuthorizeRedirect:
    """Send the browser to ``location`` (a success *or* an error redirect)."""

    location: str


@dataclass(frozen=True, slots=True)
class LoginRequired:
    """No live session: show the sign-in form, then return to ``next_url``."""

    next_url: str


@dataclass(frozen=True, slots=True)
class ConsentRequired:
    """The request is valid; ask the signed-in owner before minting a code.

    Everything the consent page shows, plus ``params`` — the validated
    authorization request, echoed back as hidden form fields so the
    confirming ``POST`` carries exactly what was reviewed (issue #328).
    """

    client_id: str
    client_name: str
    redirect_uri: str
    audience: str
    scopes: tuple[str, ...]
    params: dict[str, str]
    #: SPEC-703: the app's own request named ``hub:admin``. Only shown on the
    #: page; the box that grants it starts unticked either way.
    admin_requested: bool = False


#: SPEC-703: the consent form's own box, "Let this app manage palaia". Never
#: part of the authorization request it echoes back: a crafted ``/authorize``
#: link that carries this name must not tick the box for the owner.
MANAGE_PALAIA_FIELD = "manage_palaia"


AuthorizeOutcome = AuthorizeRedirect | LoginRequired | ConsentRequired


@dataclass(frozen=True)
class ServedProfiles:
    """The profiles an :class:`AuthorizationServer` serves, and their scopes."""

    profiles: tuple[str, ...]
    scopes: dict[str, tuple[str, ...]]


def _iso_utc(epoch_seconds: int) -> str:
    """``2026-12-15T22:41:07Z``: how the sign-in list states a time."""
    return (
        datetime.fromtimestamp(epoch_seconds, UTC)
        .isoformat(timespec="seconds")
        .replace("+00:00", "Z")
    )


class AuthorizationServer:
    """palaia as an OAuth 2.1 authorization server.

    Args:
        settings: the validated ``oauth:`` config block.
        profile_scopes: ``{gateway profile path: scopes grantable there}``.
            The keys define which resources exist; the values are the scope
            ceiling for a token minted for that resource.
        store: the state store, already opened.
        key: the signing key.
        cimd_fetcher: how client-id metadata documents are fetched. The
            default is the real SSRF-safe fetcher.
        throttle: failed-sign-in throttle (shared with the login routes).
        clock: seconds-resolution time source; injectable so the grace-window
            tests do not have to sleep.
        idp_http: how the SPEC-204 sign-in flow talks to the configured
            identity provider. The default is the real (https-only, no
            redirects, size-capped) transport; tests substitute
            :class:`palaia_hub.oauth.idp.StaticIdpHttp`. Unused when
            ``settings.idp`` is ``None``.
    """

    def __init__(
        self,
        *,
        settings: OAuthSettings,
        profile_scopes: Mapping[str, Sequence[str]],
        store: OAuthStore,
        key: SigningKey,
        cimd_fetcher: CimdFetcher | None = None,
        throttle: LoginThrottle | None = None,
        clock: Callable[[], int] = now_seconds,
        idp_http: IdpHttp | None = None,
    ) -> None:
        if not settings.issuer:
            raise ValueError(
                "the OAuth server needs an issuer. Fix: set `oauth.issuer` in "
                "config.yaml to the public https URL clients reach this hub at."
            )
        self.settings = settings
        self.resources = ResourceRegistry(settings.issuer, list(profile_scopes))
        self._profile_scopes = {
            profile: tuple(dict.fromkeys(scopes)) for profile, scopes in profile_scopes.items()
        }
        self.store = store
        self.key = key
        self.cimd = cimd_fetcher or CimdFetcher()
        self.throttle = throttle or LoginThrottle()
        self._clock = clock
        #: Issue #589: when each signed-in app last made a request; every
        #: profile's JWT verifier reports to it (``palaia_hub.oauth.verifier``).
        self.client_use = ClientUseRecorder(store, clock=self.now)
        #: SPEC-705: the current generation of a profile path, set by the hub
        #: to its gateway's (:mod:`palaia_hub.profile_generations`). A code,
        #: its grant and every access token minted from it carry the
        #: generation they were issued to, and count only while it is
        #: current. Unset (a server without a gateway), nothing is checked.
        self.profile_generation: Callable[[str], Generation | None] | None = None
        # Built once, for the process's lifetime: an OIDC provider caches its
        # discovery document on this instance, so it is fetched at most once
        # per restart rather than once per sign-in.
        self._idp: IdpProvider | None = (
            build_idp_provider(settings.idp, http=idp_http or HttpxIdpHttp())
            if settings.idp is not None
            else None
        )

    # ------------------------------------------------------------ construction

    @classmethod
    def build(
        cls,
        config: HubConfig,
        profile_scopes: Mapping[str, Sequence[str]],
        *,
        home: Path | None = None,
        cimd_fetcher: CimdFetcher | None = None,
        clock: Callable[[], int] = now_seconds,
        idp_http: IdpHttp | None = None,
    ) -> AuthorizationServer:
        """Assemble a server from hub config: load/create the key, open the store."""
        resolved_home = Path(home) if home is not None else palaia_home()
        store = OAuthStore(resolved_home)
        store.open()
        key = SigningKey.load_or_create(resolved_home)
        return cls(
            settings=config.oauth,
            profile_scopes=profile_scopes,
            store=store,
            key=key,
            cimd_fetcher=cimd_fetcher,
            clock=clock,
            idp_http=idp_http,
        )

    @property
    def issuer(self) -> str:
        return self.resources.issuer

    def now(self) -> int:
        return self._clock()

    def grantable_scopes(self) -> dict[str, tuple[str, ...]]:
        """``{profile: scopes}`` this server can grant now.

        Read from config.yaml at construction, then kept in step with the
        gateway's profiles while the hub runs (issue #971):
        :meth:`serve_profile` and :meth:`withdraw_profile`.
        """
        return dict(self._profile_scopes)

    # ------------------------------------------------- profiles while running

    def served_profiles(self) -> ServedProfiles:
        """What this server serves now, for :meth:`restore_served_profiles`."""
        return ServedProfiles(profiles=self.resources.profiles, scopes=dict(self._profile_scopes))

    def restore_served_profiles(self, served: ServedProfiles) -> None:
        """Serve exactly what :meth:`served_profiles` returned (a rollback)."""
        self.resources.replace_profiles(served.profiles)
        self._profile_scopes = dict(served.scopes)

    def serve_profile(self, profile: str, scopes: Sequence[str]) -> None:
        """Issue tokens for ``profile`` from now on, granting up to ``scopes``.

        Issue #971: the gateway calls this for a profile created while the
        hub runs (the dashboard, an admin tool, the first memory) and for
        one whose memories or tools changed. ``scopes`` is the whole new
        ceiling — what the profile carries now plus what config.yaml
        reserved for memories not created yet (#273): a right taken away
        (the stash switched off) can no longer be granted (#1001). In
        memory only, so nothing here can fail half-way.

        The consolidation profile (SPEC-702) is never served: it is a door
        for the hub's own runs, with short-lived tokens the hub mints
        itself, and no AI app may be granted a token for it.
        """
        # Deferred: the gateway package imports half the hub, this module
        # only needs the one path.
        from ..gateway.config import CONSOLIDATION_PROFILE_PATH

        if profile == CONSOLIDATION_PROFILE_PATH:
            return
        self.resources.replace_profiles(list(dict.fromkeys([*self.resources.profiles, profile])))
        self._profile_scopes = {**self._profile_scopes, profile: tuple(dict.fromkeys(scopes))}

    def withdraw_profile(self, profile: str) -> None:
        """Issue nothing more for ``profile``: it was deleted (issue #971).

        Its audience stops resolving, so no code, refresh or token is issued
        for it, its metadata document is gone, and the hub-wide mounts stop
        accepting its access tokens.
        """
        self.resources.replace_profiles([p for p in self.resources.profiles if p != profile])
        self._profile_scopes = {k: v for k, v in self._profile_scopes.items() if k != profile}

    def scopes_for(self, audience: str) -> tuple[str, ...]:
        """The scope ceiling for ``audience`` (a canonical resource string)."""
        profile = self.resources.profile_for_audience(audience)
        if profile is None:  # pragma: no cover - audiences come from the registry
            return ()
        return self._profile_scopes.get(profile, ())

    # --------------------------------------------------------------- discovery

    def metadata(self) -> dict[str, object]:
        """RFC 8414 authorization-server metadata.

        ``client_id_metadata_document_supported`` is what tells an MCP
        2026-07-28 client it may skip registration entirely and present a CIMD
        URL as its ``client_id``; ``registration_endpoint`` stays advertised so
        older clients still have the (deprecated) DCR path.
        """
        issuer = self.issuer
        return {
            "issuer": issuer,
            "authorization_endpoint": f"{issuer}{AUTHORIZE_PATH}",
            "token_endpoint": f"{issuer}{TOKEN_PATH}",
            "revocation_endpoint": f"{issuer}{REVOKE_PATH}",
            "registration_endpoint": f"{issuer}{REGISTER_PATH}",
            "jwks_uri": f"{issuer}{JWKS_PATH}",
            "response_types_supported": ["code"],
            "response_modes_supported": ["query"],
            "grant_types_supported": list(SUPPORTED_GRANT_TYPES),
            "code_challenge_methods_supported": [pkce.S256],
            "token_endpoint_auth_methods_supported": [
                "none",
                "client_secret_basic",
                "client_secret_post",
            ],
            "revocation_endpoint_auth_methods_supported": ["none", "client_secret_basic"],
            "id_token_signing_alg_values_supported": [ALGORITHM],
            "scopes_supported": sorted({s for v in self._profile_scopes.values() for s in v}),
            "client_id_metadata_document_supported": True,
            "authorization_response_iss_parameter_supported": True,
            "resource_indicators_supported": True,
        }

    def protected_resource_metadata(self, profile: str) -> dict[str, object]:
        """RFC 9728 protected-resource metadata for one MCP profile.

        ``resource`` is the profile's literal mount URL, not its canonical
        ``aud`` audience — clients validate it against the endpoint they
        connected to (see :meth:`ResourceRegistry.resource_url` and issue
        #232). ``resolve()`` accepts it back unchanged, so a client that
        echoes it as its RFC 8707 ``resource`` parameter still gets a token
        scoped to the canonical audience.
        """
        try:
            resource = self.resources.resource_url(profile)
        except KeyError as exc:
            raise OAuthError(
                "invalid_target", f"this hub serves no tool set named {profile!r}."
            ) from exc
        return {
            "resource": resource,
            "authorization_servers": [self.issuer],
            "scopes_supported": list(self._profile_scopes.get(profile, ())),
            "bearer_methods_supported": ["header"],
            "resource_name": f"palaia memory ({profile})",
        }

    def jwks(self) -> dict[str, object]:
        """The public signing key, as a JWKS document."""
        return dict(self.key.jwks())

    # --------------------------------------------------------------- authorize

    async def authorize(
        self,
        params: Mapping[str, str],
        *,
        session: str | None,
        decision: str | None = None,
        manage_palaia: bool = False,
    ) -> AuthorizeOutcome:
        """Handle an authorization request.

        Error handling follows RFC 6749 §4.1.2.1 exactly, and the distinction
        matters: until the ``client_id`` **and** the ``redirect_uri`` are both
        validated, an error must be shown to the user (raised as
        :class:`~palaia_hub.oauth.errors.OAuthError` and rendered as a page) —
        redirecting to an unvalidated URI would turn this endpoint into an open
        redirector. Once both are known good, every further error is delivered
        *to the client* as a redirect carrying ``error`` and ``state``.

        ``decision`` (issue #328): ``None`` is the browser's plain ``GET`` —
        the request is validated in full and :class:`ConsentRequired` comes
        back for the route to render. ``"allow"`` is the owner's confirming
        ``POST`` (the route has already checked its CSRF token) and mints the
        code; ``"deny"`` sends the client ``access_denied``. Anything else is
        an ``invalid_request`` delivered to the client.

        ``manage_palaia`` (SPEC-703) is the consent page's separate, unticked
        box: only with ``decision="allow"`` *and* this set does the grant
        carry ``hub:admin``. Nothing else adds it — not the app's own
        ``scope`` (stripped below and shown as a request on the page), not
        the resource's default scope set, which never contains it.
        """
        now = self.now()
        params = {k: v for k, v in params.items() if k != MANAGE_PALAIA_FIELD}

        # Authenticate the resource owner FIRST, before touching anything a
        # request parameter controls. This ordering is a security choice, not a
        # convenience: resolving a CIMD client_id makes an outbound HTTPS
        # request to a URL the caller chose, and doing that for an
        # unauthenticated caller would hand the internet an outbound-fetch
        # primitive on this host. The fetch is SSRF-hardened either way
        # (:mod:`palaia_hub.oauth.cimd`); not offering it to strangers is the
        # cheaper half of the defense. Every real client's user is signed in by
        # this point anyway, so nothing legitimate changes: an unauthenticated
        # authorization request lands on the sign-in form and re-runs
        # afterwards, which is what every authorization server does.
        username = self.current_user(session)
        if username is None:
            return LoginRequired(next_url=self._authorize_url(params))

        client_id = params.get("client_id", "").strip()
        if not client_id:
            raise OAuthError("invalid_request", _T.later("client_id_required"))
        client = await resolve_client(
            self.store,
            self.cimd,
            client_id,
            now=now,
            allowed_scopes=sorted({s for v in self._profile_scopes.values() for s in v}),
        )
        redirect_uri = self._resolve_redirect_uri(client, params.get("redirect_uri"))

        # From here on, errors go back to the client (RFC 6749 §4.1.2.1).
        state = params.get("state")
        try:
            if params.get("response_type") != "code":
                raise OAuthError(
                    "unsupported_response_type",
                    "response_type must be 'code'; this server implements the "
                    "authorization code flow only (OAuth 2.1 removed the implicit "
                    "and password grants).",
                )
            if client.is_machine:
                raise OAuthError(
                    "unauthorized_client",
                    "a machine client cannot use the authorization code flow; it "
                    "uses grant_type=client_credentials.",
                )
            # The stored registration decides, not whatever the client lists
            # now (issue #705): registration keeps only the grants a
            # self-registering client may use, and a row stored before that
            # rule — which `resolve_client` still falls back to when a fresh
            # document fails validation — must not start a code flow either.
            if GRANT_AUTHORIZATION_CODE not in client.grant_types:
                raise OAuthError(
                    "unauthorized_client",
                    "this client is not registered for the authorization code flow.",
                )
            challenge = pkce.validate_challenge(
                params.get("code_challenge"), params.get("code_challenge_method")
            )
            audience = self.resources.resolve(params.get("resource"))
            generation = self._generation_of(audience)
            requested_scope, admin_requested = _split_hub_admin(params.get("scope"))
            scopes = self._resolve_scopes(requested_scope, audience)

            if decision is None:
                return ConsentRequired(
                    client_id=client.client_id,
                    client_name=client.client_name,
                    redirect_uri=redirect_uri,
                    audience=audience,
                    scopes=scopes,
                    params={k: v for k, v in params.items() if isinstance(v, str)},
                    admin_requested=admin_requested,
                )
            if decision == "deny":
                logger.info(
                    "the owner declined an authorization request from client %s",
                    client.client_id,
                )
                raise OAuthError("access_denied", "The owner declined this request.")
            if decision != "allow":
                raise OAuthError("invalid_request", "decision must be 'allow' or 'deny'.")
            if manage_palaia:
                scopes = (*scopes, HUB_ADMIN_SCOPE)
                logger.info(
                    "the owner let client %s manage palaia (consent box ticked)",
                    client.client_id,
                )

            code = self.store.create_code(
                client_id=client.client_id,
                redirect_uri=redirect_uri,
                code_challenge=challenge,
                audience=audience,
                subject=username,
                scopes=scopes,
                now=now,
                ttl=self.settings.authorization_code_ttl,
                generation=generation.id if generation is not None else None,
            )
            logger.info(
                "issued an authorization code to client %s for %s",
                client.client_id,
                audience,
            )
            return AuthorizeRedirect(
                _with_query(
                    redirect_uri,
                    {"code": code, "state": state, "iss": self.issuer},
                )
            )
        except OAuthError as exc:
            logger.info(
                "authorization request from client %s failed: %s", client.client_id, exc.error
            )
            return AuthorizeRedirect(
                _with_query(
                    redirect_uri,
                    {
                        "error": exc.error,
                        "error_description": exc.description,
                        "state": state,
                        "iss": self.issuer,
                    },
                )
            )

    def _resolve_redirect_uri(self, client: ClientRow, presented: str | None) -> str:
        """Pick and validate the redirect URI, exact-matching a registered one."""
        if presented:
            return match_redirect_uri(client.redirect_uris, presented)
        if len(client.redirect_uris) == 1:
            return client.redirect_uris[0]
        raise OAuthError("invalid_request", _T.later("redirect_uri_required"))

    def stored_redirect_uri(self, next_url: str) -> str | None:
        """Where a sign-in that continues to ``next_url`` may end, if anywhere.

        Issue #613: the sign-in form's 303 goes to ``next_url``, and when that
        is an authorization request that fails after redirect validation (a
        wrong ``response_type``, scope or PKCE parameter), the next hop is the
        client's ``redirect_uri`` — still within the redirect chain of the
        sign-in form, so the form's ``form-action`` must allow it.

        Answered from **stored** registrations only: a DCR client, or a CIMD
        client resolved before. A first-time CIMD client is not fetched here —
        the sign-in page is shown before anyone is signed in, and fetching a
        caller-chosen URL for a stranger is exactly what :meth:`authorize`
        refuses to do (see its comment). For that client this returns
        ``None``; its normal path is unaffected, because a valid request
        always stops at the consent page, which carries its own policy.

        Returns the validated redirect URI, or ``None``.
        """
        parts = urlsplit(next_url)
        if parts.scheme or parts.netloc or parts.path != AUTHORIZE_PATH:
            return None
        query = dict(parse_qsl(parts.query))
        client_id = query.get("client_id", "").strip()
        if not client_id:
            return None
        client = self.store.get_client(client_id)
        if client is None or client.is_machine:
            return None
        try:
            return self._resolve_redirect_uri(client, query.get("redirect_uri"))
        except OAuthError:
            return None

    def _authorize_url(self, params: Mapping[str, str]) -> str:
        """Rebuild this authorization request as a relative URL, for the login hop."""
        return _with_query(AUTHORIZE_PATH, dict(params))

    def _resolve_scopes(self, requested: str | None, audience: str) -> tuple[str, ...]:
        """Intersect the requested scopes with what ``audience`` may grant.

        RFC 6749 §3.3 lets the server apply a default when the client sends no
        ``scope``, and the default here is the resource's full set. That is a
        conscious choice for a single-owner hub with no consent screen: the
        operator connected this client deliberately, there is no UI in this
        SPEC to refine the grant, and issuing a read-only token to a client
        that then cannot write is a worse failure than the alternative. A
        client that *does* send ``scope`` gets exactly what it asked for, and
        asking for something outside the ceiling is a loud ``invalid_scope``
        rather than a silent downgrade.
        """
        allowed = self.scopes_for(audience)
        if requested is None or not requested.strip():
            return allowed
        asked = tuple(dict.fromkeys(requested.split()))
        unknown = [scope for scope in asked if scope not in allowed]
        if unknown:
            raise OAuthError(
                "invalid_scope",
                "the requested scope is not available for this resource "
                f"(it grants: {' '.join(allowed) or '<none>'}).",
            )
        return asked

    # ------------------------------------------------------------------- login

    def sign_in(self, username: str, password: str, *, browser: str = "") -> tuple[str, int]:
        """Verify the owner's password and open a session. Returns (id, expiry).

        ``browser``: see :func:`~palaia_hub.oauth.login.verify_owner_password`.
        """
        now = self.now()
        verified = verify_owner_password(
            self.store, username, password, throttle=self.throttle, browser=browser
        )
        session, expires_at = self.store.create_login_session(
            verified, now=now, ttl=self.settings.session_ttl
        )
        logger.info("owner %r signed in", verified)
        return session, expires_at

    def sign_out(self, session: str | None) -> None:
        if session:
            self.store.delete_login_session(session)

    def current_user(self, session: str | None) -> str | None:
        if not session:
            return None
        return self.store.get_login_session(session, self.now())

    # --------------------------------------------------------------- idp (204)

    @property
    def idp_configured(self) -> bool:
        """Is an identity provider configured?

        The one-door rule (MASTERPLAN §5.5, SPEC-204 deliverable #3) reads
        this everywhere it decides whether the local password route exists
        at all.
        """
        return self._idp is not None

    @property
    def idp_display_name(self) -> str:
        """The provider's plain-language name for the sign-in button.

        ``"GitHub"`` for that provider (it needs no operator-supplied name);
        the configured ``display_name`` for a generic OIDC provider (the
        jargon rule means this hub cannot invent a label on the operator's
        behalf — see :class:`palaia_hub.config.OidcIdpSettings`). Empty when
        no IdP is configured.
        """
        idp = self.settings.idp
        if idp is None:
            return ""
        if idp.provider == "github":
            return "GitHub"
        assert idp.oidc is not None  # noqa: S101 - IdpSettings validated this
        return idp.oidc.display_name

    async def start_idp_signin(self, next_url: str, *, browser_nonce: str) -> str:
        """Begin the SPEC-204 flow: mint a ticket, return the provider's URL.

        ``browser_nonce`` is the random value the route just set as a cookie
        on the starting browser (issue #345); its hash travels with the
        ticket so :meth:`finish_idp_signin` can require the same browser.

        Raises:
            OAuthError: ``server_error`` if no IdP is configured (a routing
                bug, not something a caller can trigger through normal use —
                the route is not registered without one).
        """
        idp_settings = self.settings.idp
        if self._idp is None or idp_settings is None:
            raise OAuthError("server_error", _T.later("idp_not_configured"))
        if not browser_nonce:
            raise OAuthError("server_error", _T.later("idp_not_bound"))
        now = self.now()
        state = self.store.create_idp_state(
            provider=idp_settings.provider,
            next_url=next_url,
            nonce_hash=hash_secret(browser_nonce),
            now=now,
            ttl=IDP_STATE_TTL_SECONDS,
        )
        return await self._idp.authorize_url(state=state, redirect_uri=self._idp_redirect_uri())

    async def finish_idp_signin(
        self, params: Mapping[str, str], *, browser_nonce: str
    ) -> tuple[str, int, str]:
        """Complete the SPEC-204 callback. Returns ``(session, expires_at, next_url)``.

        ``browser_nonce`` is the cookie the callback arrived with; it must
        be the one the ticket was minted for (issue #345), otherwise a
        ``state`` an attacker completed at the provider could sign a victim's
        browser into the attacker's identity — the identity-provider door
        gets the same login-CSRF protection the password form's
        double-submit token gives.

        Raises:
            OAuthError: ``access_denied`` for an expired/replayed/mismatched
                ticket, a callback in a browser that did not start the
                sign-in, a provider-reported error, a failed exchange, or a
                username outside the allow-list — one code for all of them,
                the same "reveal nothing about which part failed" discipline
                :func:`palaia_hub.oauth.login.verify_owner_password` follows.
        """
        idp_settings = self.settings.idp
        if self._idp is None or idp_settings is None:
            raise OAuthError("server_error", _T.later("idp_not_configured"))
        now = self.now()
        state = params.get("state") or ""
        ticket = self.store.consume_idp_state(state, now=now) if state else None
        denied = OAuthError("access_denied", _T.later("idp_denied"))
        if ticket is None or ticket.provider != idp_settings.provider:
            raise denied
        if (
            not browser_nonce
            or ticket.nonce_hash is None
            or not hmac.compare_digest(ticket.nonce_hash, hash_secret(browser_nonce))
        ):
            logger.info(
                "sign-in via %s finished in a browser that did not start it; rejected",
                idp_settings.provider,
            )
            raise denied
        if params.get("error"):
            logger.info(
                "sign-in via %s was cancelled or failed at the provider", idp_settings.provider
            )
            raise denied
        code = params.get("code")
        if not code:
            raise denied
        try:
            username = await self._idp.resolve_username(
                code=code, redirect_uri=self._idp_redirect_uri()
            )
        except OAuthError as exc:
            logger.info("sign-in via %s failed: %s", idp_settings.provider, exc.error)
            raise denied from exc
        allowed_users = (
            idp_settings.github.allowed_users
            if idp_settings.provider == "github" and idp_settings.github is not None
            else idp_settings.oidc.allowed_users
            if idp_settings.oidc is not None
            else []
        )
        if not is_allowed_user(username, allowed_users):
            logger.warning(
                "sign-in via %s rejected: the account is not on the allow-list",
                idp_settings.provider,
            )
            raise denied
        session, expires_at = self.store.create_login_session(
            username, now=now, ttl=self.settings.session_ttl
        )
        logger.info("owner signed in via %s", idp_settings.provider)
        return session, expires_at, ticket.next_url

    def _idp_redirect_uri(self) -> str:
        return f"{self.issuer}{IDP_CALLBACK_PATH}"

    # ------------------------------------------------------------------- token

    def token(
        self,
        form: Mapping[str, str],
        *,
        basic_auth: tuple[str, str] | None = None,
    ) -> IssuedTokens:
        """Handle a token request for any supported grant type.

        Synchronous on purpose: every step is a SQLite statement or an argon2
        verify, both blocking and both fast. :mod:`palaia_hub.oauth.routes`
        calls it through ``asyncio.to_thread``, which means the six
        simultaneous refreshes of a fanned-out connector really do run on six
        threads and really do contend for
        :class:`~palaia_hub.oauth.store.OAuthStore`'s lock — the property the
        concurrency test needs in order to prove anything.
        """
        grant_type = form.get("grant_type", "")
        if grant_type not in SUPPORTED_GRANT_TYPES:
            raise OAuthError(
                "unsupported_grant_type",
                f"grant_type must be one of {list(SUPPORTED_GRANT_TYPES)}.",
            )
        # Opportunistic, throttled registered-client GC. Here rather than in a
        # background task because the token endpoint is the one place that is
        # guaranteed to be exercised on a live hub, and a GC that only runs
        # when someone remembers to trigger it is the disease, not the cure.
        self._maybe_prune_clients()

        if grant_type in (GRANT_AUTHORIZATION_CODE, GRANT_REFRESH_TOKEN):
            _refuse_client_authentication(form, basic_auth)
        if grant_type == GRANT_AUTHORIZATION_CODE:
            return self._authorization_code(form)
        if grant_type == GRANT_REFRESH_TOKEN:
            return self._refresh(form)
        return self._client_credentials(form, basic_auth)

    def _authorization_code(self, form: Mapping[str, str]) -> IssuedTokens:
        now = self.now()
        code = form.get("code")
        if not code:
            raise OAuthError("invalid_request", "code is required.")
        client_id = form.get("client_id", "").strip()
        if not client_id:
            raise OAuthError("invalid_request", "client_id is required.")

        code_row, grant = self.store.exchange_code(code, now)
        # SPEC-705: the code was issued for one generation of the profile;
        # deleted (or created anew) since, it opens nothing.
        self._require_current(grant, now)
        # Bind the code to the client and redirect_uri it was issued for. Both
        # checks are OAuth 2.1 §4.1.3 requirements; without the first, one
        # client could redeem another's code.
        if code_row.client_id != client_id:
            self.store.revoke_grant(grant.grant_id, now)
            logger.warning(
                "client %s tried to redeem a code issued to %s; revoked the grant",
                client_id,
                code_row.client_id,
            )
            raise OAuthError("invalid_grant", "the authorization code is not valid.")
        presented_redirect = form.get("redirect_uri")
        if presented_redirect is not None and presented_redirect != code_row.redirect_uri:
            self.store.revoke_grant(grant.grant_id, now)
            raise OAuthError("invalid_grant", "the authorization code is not valid.")

        try:
            pkce.verify_verifier(form.get("code_verifier"), code_row.code_challenge)
        except OAuthError:
            # A failed PKCE check on a code that was just spent means the code
            # leaked to someone without the verifier — the grant it created is
            # worthless to the legitimate client anyway.
            self.store.revoke_grant(grant.grant_id, now)
            raise

        # A refresh token only for a client registered for that grant (issue
        # #717, RFC 6749 §5.1: the refresh token is OPTIONAL). Without one,
        # the client signs in again when its access token runs out — what a
        # client that did not list `refresh_token` said it would do.
        refresh_token: str | None = None
        if self._registered_for_refresh(grant.client_id):
            refresh_token, _expiry = self.store.issue_refresh_token(
                grant=grant, now=now, ttl=self.settings.refresh_token_ttl
            )
        access_token = self._mint_access_token(
            subject=grant.subject,
            client_id=grant.client_id,
            audience=grant.audience,
            scopes=grant.scopes,
            now=now,
            generation=grant.generation,
        )
        logger.info(
            "issued tokens to client %s for %s (grant %s)",
            grant.client_id,
            grant.audience,
            grant.grant_id[:8],
        )
        return IssuedTokens(
            access_token=access_token,
            expires_in=self.settings.access_token_ttl,
            scopes=grant.scopes,
            audience=grant.audience,
            refresh_token=refresh_token,
        )

    def _refresh(self, form: Mapping[str, str]) -> IssuedTokens:
        now = self.now()
        presented = form.get("refresh_token")
        if not presented:
            raise OAuthError("invalid_request", "refresh_token is required.")
        # The stored registration decides (issue #717, RFC 6749 §5.2): a
        # client not registered for the refresh grant gets
        # `unauthorized_client`, whatever token it holds — one an older hub
        # issued before this rule included. Checked before the rotation, so
        # the refusal spends nothing. A token the hub does not know is left
        # to the rotation, which answers `invalid_grant` as before; an
        # expired or revoked one of a client without the grant is refused
        # here like any other, since the client has to sign in again either way.
        known = self.store.get_refresh_token(presented)
        if known is not None and not self._registered_for_refresh(known.client_id):
            logger.info(
                "refused a refresh for client %s: it is not registered for the refresh_token grant",
                known.client_id,
            )
            raise OAuthError(
                "unauthorized_client",
                "this client is not registered for the refresh_token grant. Fix: sign in "
                "again, or register the client with 'refresh_token' in its grant_types.",
            )
        outcome = self.store.rotate_refresh_token(
            presented,
            now=now,
            ttl=self.settings.refresh_token_ttl,
            grace_window=self.settings.refresh_grace_window,
        )
        grant = outcome.grant
        self._require_current(grant, now)
        client_id = form.get("client_id")
        if client_id and client_id != grant.client_id:
            raise OAuthError("invalid_grant", "the refresh token is not valid.")
        # A refresh may narrow the grant (RFC 6749 §6) but never widen it,
        # and never beyond what the profile can be granted now (#1001).
        # ``hub:admin`` is the owner's own grant on top of the ceiling
        # (SPEC-703), held in the grant itself.
        ceiling = {*self.scopes_for(grant.audience), HUB_ADMIN_SCOPE}
        scopes = self._narrow_scopes(form.get("scope"), [s for s in grant.scopes if s in ceiling])
        access_token = self._mint_access_token(
            subject=grant.subject,
            client_id=grant.client_id,
            audience=grant.audience,
            scopes=scopes,
            now=now,
            generation=grant.generation,
        )
        logger.info(
            "refreshed tokens for client %s (grant %s%s)",
            grant.client_id,
            grant.grant_id[:8],
            ", replay inside grace window" if outcome.replayed else "",
        )
        return IssuedTokens(
            access_token=access_token,
            expires_in=self.settings.access_token_ttl,
            scopes=scopes,
            audience=grant.audience,
            refresh_token=outcome.refresh_token,
        )

    def _registered_for_refresh(self, client_id: str) -> bool:
        """Does ``client_id``'s stored registration include ``refresh_token``?

        The stored row is what counts, the same rule ``/authorize`` applies
        to ``authorization_code``: registration (:mod:`palaia_hub.oauth.cimd`,
        :mod:`palaia_hub.oauth.clients`) already decided which grants the
        client holds. A client whose row is gone holds none.
        """
        client = self.store.get_client(client_id)
        return client is not None and GRANT_REFRESH_TOKEN in client.grant_types

    def _client_credentials(
        self, form: Mapping[str, str], basic_auth: tuple[str, str] | None
    ) -> IssuedTokens:
        """The machine-identity grant: pinned audience, no refresh token."""
        now = self.now()
        if basic_auth is not None:
            client_id, client_secret = basic_auth
        else:
            client_id = form.get("client_id", "").strip()
            client_secret = form.get("client_secret", "")
        unauthorized = OAuthError(
            "invalid_client",
            "client authentication failed.",
            headers={"WWW-Authenticate": 'Basic realm="palaia"'},
        )
        if not client_id or not client_secret:
            raise unauthorized
        client = self.store.get_client(client_id)
        if client is None or not client.is_machine or client.client_secret_hash is None:
            # Same cost and same answer whether the client is unknown, public,
            # or a machine client with a wrong secret.
            spend_constant_time_miss()
            raise unauthorized
        if not verify_secret(client_secret, client.client_secret_hash):
            logger.warning("client_credentials authentication failed for %s", client_id)
            raise unauthorized
        if GRANT_CLIENT_CREDENTIALS not in client.grant_types:
            raise OAuthError(
                "unauthorized_client",
                "this client is not allowed to use the client_credentials grant.",
            )
        if client.pinned_audience is None:  # pragma: no cover - set at provisioning
            raise OAuthError("invalid_target", "this machine client has no audience pinned to it.")
        # The audience is the pinned one, full stop. A `resource` parameter is
        # honored only insofar as it must *agree* with the pin — a machine
        # identity can never be talked into a token for another resource.
        requested = form.get("resource")
        if requested:
            resolved = self.resources.resolve(requested)
            if resolved != client.pinned_audience:
                raise OAuthError(
                    "invalid_target",
                    "this machine client is pinned to a different resource.",
                )
        scopes = self._narrow_scopes(form.get("scope"), client.scopes)
        generation = self._generation_of(client.pinned_audience)
        # #989/#970: a machine client belongs to the connection it was set up
        # for; one from before generations, to the legacy one only.
        if generation is not None and not generation.admits(client.pinned_generation):
            logger.warning(
                "refused machine client %s: its tool set was deleted and created again",
                client.client_id,
            )
            raise OAuthError(
                "invalid_client",
                "this machine client was set up for a tool set that was deleted since. "
                "Fix: set up a new machine client for the tool set as it is now.",
            )
        self.store.touch_client(client.client_id, now)
        access_token = self._mint_access_token(
            subject=f"machine:{client.client_id}",
            client_id=client.client_id,
            audience=client.pinned_audience,
            scopes=scopes,
            now=now,
            generation=generation.id if generation is not None else None,
        )
        logger.info(
            "issued a machine access token to %s for %s",
            client.client_id,
            client.pinned_audience,
        )
        # No refresh token, by design (MASTERPLAN §5.5): a job re-authenticates
        # with its secret whenever it needs a token, so there is no long-lived
        # bearer credential to steal beyond the secret the operator can rotate.
        return IssuedTokens(
            access_token=access_token,
            expires_in=self.settings.access_token_ttl,
            scopes=scopes,
            audience=client.pinned_audience,
        )

    def _narrow_scopes(self, requested: str | None, granted: Sequence[str]) -> tuple[str, ...]:
        if requested is None or not requested.strip():
            return tuple(granted)
        asked = tuple(dict.fromkeys(requested.split()))
        extra = [scope for scope in asked if scope not in granted]
        if extra:
            raise OAuthError(
                "invalid_scope",
                "a token request may narrow the granted scope but never widen it.",
            )
        return asked

    def _mint_access_token(
        self,
        *,
        subject: str,
        client_id: str,
        audience: str,
        scopes: Sequence[str],
        now: int,
        generation: str | None = None,
    ) -> str:
        """Sign one short-lived access token.

        The claim set is deliberately minimal: ``iss``/``aud``/``exp`` are what
        the resource side checks, ``scope`` is what the per-tool enforcement
        reads (:func:`palaia_hub.auth.enforcement.missing_scope_error`),
        ``client_id`` and ``sub`` are for attribution, and ``jti`` gives an
        operator something to correlate in logs. No vault content, no user
        data, nothing that would matter if a token were read: a JWT is
        base64, not encryption.
        """
        claims: dict[str, object] = {
            "iss": self.issuer,
            "sub": subject,
            "aud": audience,
            "client_id": client_id,
            "scope": " ".join(scopes),
            "iat": now,
            "nbf": now,
            "exp": now + self.settings.access_token_ttl,
            "jti": new_secret(),
        }
        if generation is not None:
            # SPEC-705: the profile generation it was issued to; the
            # resource side refuses it once that generation is over.
            claims[GENERATION_CLAIM] = generation
        return self.key.sign(claims)

    def _generation_of(self, audience: str) -> Generation | None:
        """The current generation of ``audience``'s profile.

        Raises ``invalid_target`` when there is none (the profile is gone,
        or the generation record is damaged). ``None`` when nothing is
        checked (no gateway).
        """
        lookup = self.profile_generation
        if lookup is None:
            return None
        profile = self.resources.profile_for_audience(audience)
        generation = lookup(profile) if profile is not None else None
        if generation is None:
            raise OAuthError(
                "invalid_target",
                "this tool set does not exist on this hub any more. Fix: connect the "
                "app to a tool set that does.",
            )
        return generation

    def _require_current(self, grant: GrantRow, now: int) -> None:
        """Refuse a grant given to a generation that is not current (SPEC-705).

        The grant is revoked with its refresh tokens: the connection it was
        given to is gone, and a profile at the same path now is another one.
        """
        if self.profile_generation is None:
            return
        try:
            current = self._generation_of(grant.audience)
        except OAuthError:
            current = None
        if current is not None and current.admits(grant.generation):
            return
        self.store.revoke_grant(grant.grant_id, now)
        logger.info(
            "refused grant %s of client %s: its tool set was deleted or created anew",
            grant.grant_id[:8],
            grant.client_id,
        )
        raise OAuthError("invalid_grant", "the grant is not valid any more.")

    # ------------------------------------------------------------------ revoke

    def revoke(self, form: Mapping[str, str]) -> None:
        """RFC 7009 revocation. Always succeeds from the client's point of view.

        RFC 7009 §2.2 requires a 200 even for an unknown token: telling a
        caller "that token did not exist" is a lookup oracle, and a client
        cleaning up cannot act on the difference anyway.
        """
        token = form.get("token")
        if not token:
            raise OAuthError("invalid_request", "token is required.")
        if self.store.revoke_refresh_token(token, self.now()):
            logger.info("revoked a refresh token and its grant")

    def sign_ins(self) -> list[SignedInApp]:
        """The apps signed in to this hub right now, newest first (issue #703).

        See :meth:`palaia_hub.oauth.store.OAuthStore.live_sign_ins` for what
        counts as signed in; the audience is turned back into the tool set
        it names.
        """
        now = self.now()
        apps: list[SignedInApp] = []
        for client_id, client_name, audience, signed_in_at, stored_use in self.store.live_sign_ins(
            now
        ):
            # Issue #589: the stored time is at most a minute old; this
            # process may know a newer one.
            client = self.store.get_client(client_id)
            redirects = client.redirect_uris if client is not None else ()
            uses = [t for t in (stored_use, self.client_use.latest(client_id, audience)) if t]
            apps.append(
                SignedInApp(
                    client_id=client_id,
                    client_name=client_name,
                    profile=self.resources.profile_for_audience(audience),
                    signed_in_at=_iso_utc(signed_in_at),
                    last_used_at=_iso_utc(max(uses)) if uses else None,
                    manages_palaia=self.store.grants_hold_scope(
                        client_id, audience, HUB_ADMIN_SCOPE
                    ),
                    redirect_hosts=sorted(
                        {host for uri in redirects if (host := urlsplit(uri).hostname)}
                    ),
                )
            )
        return apps

    def client_name(self, client_id: str) -> str:
        """The name the app signed up with; its id where none is known."""
        client = self.store.get_client(client_id)
        return client.client_name if client is not None else client_id

    def revoke_app_sign_ins(self, client_id: str, profile: str) -> int:
        """Sign ``client_id`` out of tool set ``profile`` (issue #703).

        Revokes every grant it holds for that tool set (see
        :meth:`palaia_hub.oauth.store.OAuthStore.revoke_sign_ins`); a tool
        set this hub does not serve has none. Returns how many were revoked.
        """
        try:
            audience = self.resources.audience(profile)
        except KeyError:
            return 0
        revoked = self.store.revoke_sign_ins(client_id, audience, self.now())
        if revoked:
            logger.info("signed an app out of a tool set (%d sign-ins revoked)", revoked)
        return revoked

    def set_app_hub_admin(self, client_id: str, profile: str, allowed: bool) -> int:
        """Let ``client_id`` manage palaia through tool set ``profile``, or stop it.

        SPEC-703, the Clients screen's choice for an app that signed in with
        the owner's account: ``hub:admin`` is added to (or removed from) every
        live grant the app holds for that tool set. Taking it back works at
        once — :meth:`grant_allows_hub_admin` is asked on every admin call.
        Allowing it reaches the app with its next access token, at the latest
        when the current one runs out (``access_token_ttl``): an access token
        already issued is signed and cannot change. Returns how many live
        sign-ins the app holds for that tool set; ``0`` when it holds none
        (or the tool set is not one this hub serves).
        """
        try:
            audience = self.resources.audience(profile)
        except KeyError:
            return 0
        held = self.store.set_grants_scope(client_id, audience, HUB_ADMIN_SCOPE, allowed)
        if held:
            logger.info(
                "%s managing palaia for client %s (%d sign-ins)",
                "allowed" if allowed else "took back",
                client_id,
                held,
            )
        return held

    def grant_allows_hub_admin(self, client_id: str, audience: str) -> bool:
        """Does a live grant of ``client_id`` for ``audience`` still hold ``hub:admin``?

        The server-side half of the admin check for an OAuth access token
        (:class:`palaia_hub.admin.guard.AdminGuard`): the token's own
        ``scope`` claim is fixed when it is signed, so the grant behind it is
        asked as well, which makes a revoked sign-in or a taken-back
        permission count on the very next call.
        """
        return self.store.grants_hold_scope(client_id, audience, HUB_ADMIN_SCOPE)

    # ---------------------------------------------------------------- register

    def register(self, body: object) -> ClientRow:
        """RFC 7591 dynamic client registration (the deprecated fallback)."""
        self._maybe_prune_clients()
        return register_dcr_client(
            self.store,
            body,
            now=self.now(),
            allowed_scopes=sorted({s for v in self._profile_scopes.values() for s in v}),
        )

    # ---------------------------------------------------------------------- gc

    def _maybe_prune_clients(self) -> None:
        self.store.prune_clients(
            now=self.now(),
            ttl_seconds=self.settings.client_gc_ttl,
            throttle_seconds=self.settings.client_gc_interval,
        )


#: Token request fields that authenticate a client: a client secret in the
#: body (RFC 6749 §2.3.1) or a client assertion (RFC 7521 §4.2, the shape
#: of ``private_key_jwt``).
_CLIENT_AUTHENTICATION_FIELDS = ("client_secret", "client_assertion", "client_assertion_type")

#: How much of a caller-chosen ``client_id`` one log line repeats.
_LOGGED_CLIENT_ID_CHARS = 200


def _refuse_client_authentication(
    form: Mapping[str, str], basic_auth: tuple[str, str] | None
) -> None:
    """Refuse a code or refresh request that authenticates the client (issue #726).

    Only public clients hold these grants here: a self-registering client is
    registered as one (:func:`palaia_hub.oauth.cimd.select_token_endpoint_auth_method`,
    and DCR answers ``token_endpoint_auth_method: none``), and a machine
    client can neither start a code flow nor get a refresh token. A request
    that authenticates anyway uses a method the client is not registered
    for — a client assertion (``private_key_jwt``, which this hub does not
    implement) or a secret it never issued — and
    draft-ietf-oauth-client-id-metadata-document-03 §5 requires
    ``invalid_client`` for that instead of ignoring it. Checked before the
    code or refresh token is looked at, so the refusal spends neither and
    the client can retry without the credentials. An empty value carries no
    credential and counts as absent.

    Raises:
        OAuthError: ``invalid_client`` — 401 with ``WWW-Authenticate`` when
            the client authenticated with HTTP Basic (RFC 6749 §5.2), 400
            otherwise.
    """
    via_header = basic_auth is not None and bool(basic_auth[1])
    in_body = [field for field in _CLIENT_AUTHENTICATION_FIELDS if form.get(field)]
    if not via_header and not in_body:
        return
    logger.info(
        "refused a token request from client %r: it sent client authentication (%s), "
        "and this hub signs it in as a public client",
        form.get("client_id", "")[:_LOGGED_CLIENT_ID_CHARS],
        ", ".join(in_body + (["HTTP Basic"] if via_header else [])),
    )
    raise OAuthError(
        "invalid_client",
        "this client is registered as a public client: it signs in with PKCE and sends "
        "no client authentication. Fix: send the request without a client secret, "
        "client assertion or HTTP Basic credentials.",
        status_code=401 if via_header else 400,
        headers={"WWW-Authenticate": 'Basic realm="palaia"'} if via_header else None,
    )


def _split_hub_admin(requested: str | None) -> tuple[str | None, bool]:
    """``requested`` without ``hub:admin``, and whether it was there.

    SPEC-703: an app may name ``hub:admin`` in its ``scope``; that alone
    grants nothing. It is taken out before the request is checked against
    the resource's scope set (which never contains it), and the consent
    page's own box decides.
    """
    if requested is None:
        return None, False
    asked = requested.split()
    kept = [scope for scope in asked if scope != HUB_ADMIN_SCOPE]
    if len(kept) == len(asked):
        return requested, False
    return (" ".join(kept) if kept else None), True


def _with_query(url: str, params: Mapping[str, str | None]) -> str:
    """Append ``params`` (skipping ``None`` values) to ``url``'s query string."""
    parts = urlsplit(url)
    existing = parts.query
    added = urlencode({k: v for k, v in params.items() if v is not None})
    query = f"{existing}&{added}" if existing and added else (existing or added)
    return urlunsplit((parts.scheme, parts.netloc, parts.path, query, ""))


__all__ = [
    "AUTHORIZE_PATH",
    "GRANT_AUTHORIZATION_CODE",
    "GRANT_CLIENT_CREDENTIALS",
    "GRANT_REFRESH_TOKEN",
    "IDP_CALLBACK_PATH",
    "IDP_START_PATH",
    "IDP_STATE_TTL_SECONDS",
    "JWKS_PATH",
    "LOGIN_PATH",
    "MANAGE_PALAIA_FIELD",
    "REGISTER_PATH",
    "REVOKE_PATH",
    "SUPPORTED_GRANT_TYPES",
    "TOKEN_PATH",
    "AuthorizationServer",
    "AuthorizeOutcome",
    "AuthorizeRedirect",
    "LoginRequired",
    "ServedProfiles",
]
