"""The resource side: one JWT verifier per profile, beside the SPEC-108 tokens.

This module is the whole of SPEC-203 deliverable #4, and it is deliberately
almost empty of logic. Two rules produce that emptiness:

**1. The JWT validation is fastmcp's, not ours.** ``JWTVerifier`` already
checks the signature against the published public key, the ``exp``, the
``iss``, the ``aud`` and the required scopes, and it is the same class every
other fastmcp deployment exercises. Writing a second implementation of those
five checks in this repository would add a place for an ``aud``-confusion or
``alg``-confusion bug to hide, and it would not be reviewed by anyone outside
this project. So :func:`build_jwt_verifier` only *configures* it — with the
public key (not a JWKS URI: the key is in this process, so fetching it over
HTTP from ourselves would add a network dependency and a cache to reason
about for nothing), the issuer, and — the load-bearing argument — the one
canonical audience for that profile.

**2. Audience isolation is a constructor argument, not a runtime check.**
Each profile gets its own verifier pinned to its own ``aud``, so a token for
profile ``alpha`` presented to profile ``beta`` fails inside fastmcp's
audience comparison and comes back as the same 401 an expired or forged token
would. There is no code path here that could accidentally accept a token for
another resource, because there is no comparison here to get wrong.

**Both credentials keep working.** ``fastmcp.server.auth.MultiAuth`` tries
each verifier in order and takes the first that accepts, so a profile serves
OAuth access tokens *and* the SPEC-108 ``plt_`` tokens at the same time — an
existing setup does not break when the operator enables the OAuth server, and
a machine job can keep a simple bearer token if that is what suits it. The
:class:`palaia_hub.auth.verifier.PalaiaTokenVerifier` goes second: an OAuth
JWT is structurally distinguishable and far more common on a hub that has
OAuth on, so trying it first avoids paying an argon2 verify on the hot path.
"""

from __future__ import annotations

import logging
from collections.abc import Awaitable, Callable, Mapping, Sequence
from typing import Any

from fastmcp.server.auth import AccessToken, AuthProvider, MultiAuth, TokenVerifier
from fastmcp.server.auth.providers.jwt import JWTVerifier
from pydantic import AnyHttpUrl

from ..auth.scopes import HUB_ADMIN_SCOPE
from ..auth.store import TokenStore
from ..auth.verifier import HubTokenVerifier, PalaiaTokenVerifier, RunTokenVerifier
from ..events import EventBus, publish_event
from ..profile_generations import GENERATION_CLAIM, Generation
from .keys import ALGORITHM, SigningKey
from .resources import ResourceRegistry

logger = logging.getLogger("palaia_hub.oauth.verifier")

#: A profile's first successful OAuth verify this process, handed the
#: profile path and the ``AccessToken`` fastmcp's own ``JWTVerifier``
#: produced. See :class:`_ConnectedJWTVerifier` and
#: :func:`oauth_client_connected_hook`.
OnOAuthVerified = Callable[[str, AccessToken], None]

#: Every request whose credential a profile or the hub-wide mounts admitted,
#: handed its ``AccessToken``: how the hub learns when a signed-in app last
#: made a request (issue #589,
#: :class:`palaia_hub.oauth.usage.ClientUseRecorder`, which skips access
#: keys: they carry no audience). Must not raise.
OnOAuthUsed = Callable[[AccessToken], Awaitable[None]]


async def _report_use(on_used: OnOAuthUsed | None, access: AccessToken | None) -> None:
    if access is not None and on_used is not None:
        await on_used(access)


class _ConnectedJWTVerifier(JWTVerifier):
    """A ``JWTVerifier`` that also fires ``on_verified`` once per client.

    Closes issue #272: ``client.connected`` (and so the funnel's
    ``client_connected_at``, see :mod:`palaia_hub.funnel`) previously only
    fired from :class:`~palaia_hub.auth.store.TokenStore`'s ``on_verified``
    hook on a SPEC-108 ``plt_`` token's first ``verify()`` — the real OAuth
    2.1 JWT path never touched it, because fastmcp's own ``JWTVerifier``
    does all the validation with no hook point of its own. Subclassing (as
    opposed to wrapping in a plain :class:`~fastmcp.server.auth.TokenVerifier`)
    keeps this an actual ``JWTVerifier`` instance, so
    :func:`summarize_profile_auth`'s ``isinstance`` check and everything
    else that inspects the verifier chain keeps working unchanged.

    Dedup is "first successful verify this *verifier instance*'s
    lifetime", keyed by ``client_id`` (falling back to ``subject`` — a
    resource-owner ``sub`` claim without a ``client_id`` is still one
    client worth counting once) — the JWT-side equivalent of the ``plt_``
    side's per-token-id dedup, since an OAuth access token is short-lived
    and re-issued per session, so keying on the token itself would fire on
    every refresh. A verifier is rebuilt (and so this dedup resets) only
    when its profile itself is rebuilt (a runtime profile edit, or the
    wizard's first vault); harmless either way, since
    :meth:`~palaia_hub.funnel.FunnelStore.record_client_connected` is
    itself first-write-wins.
    """

    def __init__(
        self, *args: object, on_verified: OnOAuthVerified | None, profile: str, **kwargs: object
    ) -> None:
        super().__init__(*args, **kwargs)  # type: ignore[arg-type]
        self._on_verified = on_verified
        self._profile = profile
        self._seen_clients: set[str] = set()

    async def verify_token(self, token: str) -> AccessToken | None:
        access = await super().verify_token(token)
        if access is not None and self._on_verified is not None:
            client_key = access.client_id or access.subject or "unknown"
            if client_key not in self._seen_clients:
                self._seen_clients.add(client_key)
                try:
                    self._on_verified(self._profile, access)
                except Exception:  # noqa: BLE001 - a hook must not break verification
                    logger.exception(
                        "client.connected hook failed", extra={"profile": self._profile}
                    )
        return access


def oauth_client_connected_hook(
    event_bus: EventBus, client_name: Callable[[str], str]
) -> OnOAuthVerified:
    """Build the ``on_oauth_verified`` callback that fires ``client.connected``.

    The OAuth-side counterpart to how :func:`palaia_hub.app.create_app`
    wires :class:`~palaia_hub.auth.store.TokenStore`'s own
    ``on_verified`` hook onto the same event — deliberately never leaks
    the bearer token or client secret: only the OAuth ``client_id`` (public
    by design — RFC 6749 §2.2), the name it signed up with and the profile
    path reach the bus, and from there the dashboard's event feed and any
    configured webhook.

    ``client_name`` looks that name up
    (:meth:`~palaia_hub.oauth.service.AuthorizationServer.client_name`):
    the event names the app under ``client_name`` however it signed in, as
    an access key's does (issue #1287).
    """

    def _hook(profile: str, access: AccessToken) -> None:
        publish_event(
            event_bus,
            "client.connected",
            origin="auth",
            data={
                "client_id": access.client_id,
                "client_name": client_name(access.client_id),
                "profile": profile,
                "auth_method": "oauth",
            },
        )

    return _hook


class ProfileAuth(MultiAuth):
    """``MultiAuth`` pinned to a profile's canonical resource URL.

    fastmcp derives the resource URL it advertises (in the 401's
    ``WWW-Authenticate: ... resource_metadata="..."`` pointer) by appending the
    mounted MCP path to ``resource_base_url``. Each profile's FastMCP app is
    mounted at ``"/"`` inside its own mount point (see
    :func:`palaia_hub.gateway.build.build_gateway`), so that derivation yields
    ``<audience>/`` — one trailing slash more than the ``resource`` value the
    protected-resource metadata document states, and therefore a pointer that
    does not round-trip cleanly.

    The canonical audience is this hub's to define
    (:class:`palaia_hub.oauth.resources.ResourceRegistry`), so this override
    stops the derivation from happening at all: whatever path the profile is
    mounted at, the advertised resource is exactly the audience its tokens
    carry. Nothing else about ``MultiAuth`` changes.
    """

    _generation: Callable[[], Generation | None] | None = None
    _on_used: OnOAuthUsed | None = None

    def report_use(self, on_used: OnOAuthUsed | None) -> None:
        """Hand every admitted request's token to ``on_used`` (issue #589)."""
        self._on_used = on_used

    def _get_resource_url(self, path: str | None = None) -> AnyHttpUrl | None:
        """Ignore ``path``; the resource URL is the configured audience.

        Overrides ``AuthProvider._get_resource_url``, which is what fastmcp's
        HTTP app calls to build the ``resource_metadata`` pointer.
        """
        return super()._get_resource_url(None)

    def bind_generation(self, current: Callable[[], Generation | None]) -> None:
        """Accept only tokens issued to the profile as it is now (SPEC-705).

        ``current`` answers the generation the profile at this path is in,
        ``None`` once it is deleted or while the record is damaged
        (:mod:`palaia_hub.gateway.generations`). A path is only a name:
        deleted and created again it is a new connection, and a token issued
        before that — an access key, an OAuth access token — carries the id
        of the old one. The gateway binds every profile it mounts.
        """
        self._generation = current

    async def verify_token(self, token: str) -> AccessToken | None:
        access = await super().verify_token(token)
        if access is not None and self._generation is not None:
            access = access if admitted(access, self._generation()) else None
        await _report_use(self._on_used, access)
        return access


def admitted(access: AccessToken, generation: Generation | None) -> bool:
    """Whether ``access`` was issued to ``generation`` (``None``: to nothing now)."""
    if generation is None:
        return False
    issued = access.claims.get(GENERATION_CLAIM) if access.claims else None
    if issued is not None and not isinstance(issued, str):
        return False
    return generation.admits(issued)


class HubAuth(MultiAuth):
    """The hub-wide mounts' ``MultiAuth``, refusing tokens of ended connections.

    An OAuth access token is accepted here for any profile's audience; one
    issued to a generation of that profile that is over (deleted, or created
    anew) belongs to no current connection and is refused like on the
    profile itself. (An
    access key is checked by :class:`~palaia_hub.auth.verifier.HubTokenVerifier`.)
    """

    _generation_of: Callable[[str], Generation | None] | None = None
    _resources: ResourceRegistry | None = None
    _ceiling: Callable[[str], Sequence[str]] | None = None
    _on_used: OnOAuthUsed | None = None

    def report_use(self, on_used: OnOAuthUsed | None) -> None:
        """Hand every admitted request's token to ``on_used`` (issue #589)."""
        self._on_used = on_used

    def bind_generations(
        self,
        generation_of: Callable[[str], Generation | None],
        resources: ResourceRegistry,
        ceiling: Callable[[str], Sequence[str]] | None = None,
    ) -> None:
        """Check every OAuth token against its profile's current generation,
        and narrow its scopes to what the profile can be granted now
        (``ceiling``, by audience)."""
        self._generation_of = generation_of
        self._resources = resources
        self._ceiling = ceiling

    async def verify_token(self, token: str) -> AccessToken | None:
        access = await self._admit(token)
        await _report_use(self._on_used, access)
        return access

    async def _admit(self, token: str) -> AccessToken | None:
        access = await super().verify_token(token)
        if access is None or self._generation_of is None or self._resources is None:
            return access
        claims = access.claims or {}
        audience = claims.get("aud")
        if audience is None:
            # An access key: its own verifier checked it (issue #313).
            return access
        if not isinstance(audience, str):
            return None
        profile = self._resources.profile_for_audience(audience)
        if profile is None:
            return None
        # #988: a token from before generations (no id) counts only while
        # the profile's legacy generation is current, as on the profile.
        if not admitted(access, self._generation_of(profile)):
            return None
        if self._ceiling is None:
            return access
        # #1001: a right the profile no longer carries (the stash switched
        # off) is not honoured here either, until the token expires.
        # ``hub:admin`` is checked against the live grant where it is used
        # (SPEC-703), not part of the profile's ceiling.
        allowed = {*self._ceiling(audience), HUB_ADMIN_SCOPE}
        return access.model_copy(update={"scopes": [s for s in access.scopes if s in allowed]})


def build_jwt_verifier(
    key: SigningKey,
    resources: ResourceRegistry,
    profile: str,
    *,
    on_verified: OnOAuthVerified | None = None,
) -> JWTVerifier:
    """A ``JWTVerifier`` accepting only *this* profile's access tokens.

    Args:
        key: the signing key whose public half verifies tokens.
        resources: the registry that owns the canonical audience strings.
        profile: which profile's audience to pin to.
        on_verified: given, the returned verifier is a
            :class:`_ConnectedJWTVerifier` instead of a plain
            ``JWTVerifier`` — see that class's docstring (issue #272).
            Omitted (the default), behavior is identical to before this
            parameter existed.
    """
    if on_verified is None:
        return JWTVerifier(
            public_key=key.public_pem(),
            algorithm=ALGORITHM,
            issuer=resources.issuer,
            audience=resources.canonical_audience(profile),
        )
    return _ConnectedJWTVerifier(
        public_key=key.public_pem(),
        algorithm=ALGORITHM,
        issuer=resources.issuer,
        audience=resources.canonical_audience(profile),
        on_verified=on_verified,
        profile=profile,
    )


def build_profile_auth(
    profiles: Mapping[str, object] | list[str] | tuple[str, ...],
    *,
    key: SigningKey | None = None,
    resources: ResourceRegistry | None = None,
    token_store: TokenStore | None = None,
    on_oauth_verified: OnOAuthVerified | None = None,
    on_oauth_used: OnOAuthUsed | None = None,
) -> dict[str, AuthProvider]:
    """One :class:`AuthProvider` per profile path, combining every credential.

    Args:
        profiles: the profile paths to build verifiers for (any iterable of
            names; a mapping's keys are used, so a ``{profile: scopes}`` dict
            can be passed straight through).
        key: the OAuth signing key. Omit to build no JWT verifier — the
            SPEC-108-only posture, unchanged from before this SPEC.
        resources: the resource registry; required together with ``key``.
        token_store: the MVP token store. Omit to serve OAuth only.
        on_oauth_verified: given (together with ``key``/``resources``),
            each profile's JWT verifier fires this on its first successful
            verify of a given client this process (issue #272) — see
            :func:`oauth_client_connected_hook` for the production wiring
            onto the hub's event bus. Omitted (the default), behavior is
            identical to before this parameter existed.
        on_oauth_used: given, each profile hands it the token of every
            request it admits (issue #589) — production passes the sign-in
            server's ``client_use.note``.

    Returns:
        ``{profile path: AuthProvider}`` ready for
        :func:`palaia_hub.gateway.build.build_gateway`'s ``token_verifiers``.
        A profile with no credential at all is absent from the mapping rather
        than present with a verifier that accepts nothing — the gateway then
        mounts it unauthenticated, which the operating-mode policy
        (:func:`palaia_hub.auth.policy.check_gateway_auth_policy`) refuses in
        ``cloud``/``open``.
    """
    if (key is None) != (resources is None):
        raise ValueError("build_profile_auth needs `key` and `resources` together, or neither")

    providers: dict[str, AuthProvider] = {}
    for profile in list(profiles):
        verifiers: list[TokenVerifier] = []
        if key is not None and resources is not None:
            verifiers.append(
                build_jwt_verifier(key, resources, profile, on_verified=on_oauth_verified)
            )
        if token_store is not None:
            verifiers.append(PalaiaTokenVerifier(token_store, profile))
        if not verifiers:
            continue
        # `resource_base_url` is what makes fastmcp's 401 carry
        # `WWW-Authenticate: Bearer resource_metadata="..."` — the pointer an
        # MCP client follows to discover this resource's authorization server
        # (RFC 9728 §5.1). Without it a client has nowhere to start.
        resource_base_url = (
            resources.canonical_audience(profile)
            if key is not None and resources is not None
            else None
        )
        provider = ProfileAuth(
            verifiers=verifiers,
            base_url=resources.issuer if resources is not None else None,
            resource_base_url=resource_base_url,
        )
        provider.report_use(on_oauth_used)
        providers[profile] = provider
    return providers


def build_run_token_auth(profile: str, token_store: TokenStore) -> ProfileAuth:
    """The check at the entry of a profile only a hub run may use.

    SPEC-702's consolidation profile is no OAuth resource and "serves only
    the live short-lived token the hub mints for the run". So it checks this
    hub's run tokens and nothing else, in every mode (also with
    ``auth_enabled: false``): every MCP request, ``initialize`` included,
    needs a live run token issued for ``profile`` (issue #1095).
    """
    return ProfileAuth(verifiers=[RunTokenVerifier(token_store, profile)])


#: The label the hub-wide verifier reports to ``on_oauth_verified`` in place
#: of a profile path — the hub-level mounts belong to no profile.
HUB_MOUNT_LABEL = "hub"


class _HubJWTVerifier(_ConnectedJWTVerifier):
    """The hub-wide mounts' JWT check: any audience the registry serves *now*.

    Issue #971: the registry follows the profiles the hub adds and removes
    while it runs, so the accepted audiences are read from it at every
    check rather than fixed when the hub started. With no profile served,
    no access token passes: fastmcp would skip the audience check for an
    empty list, so this refuses before asking it.
    """

    def __init__(self, resources: ResourceRegistry, **kwargs: Any) -> None:
        self._resources = resources
        super().__init__(**kwargs)

    @property
    def audience(self) -> list[str]:
        return sorted(self._resources.audiences().values())

    @audience.setter
    def audience(self, _value: object) -> None:
        """Ignored: ``JWTVerifier.__init__`` assigns one; the registry decides."""

    async def verify_token(self, token: str) -> AccessToken | None:
        if not self._resources.profiles:
            return None
        return await super().verify_token(token)


def build_hub_auth(
    *,
    key: SigningKey | None = None,
    resources: ResourceRegistry | None = None,
    token_store: TokenStore | None = None,
    on_oauth_verified: OnOAuthVerified | None = None,
    on_oauth_used: OnOAuthUsed | None = None,
) -> AuthProvider | None:
    """The one :class:`AuthProvider` every hub-wide MCP mount shares (issue #313).

    Same credentials as :func:`build_profile_auth` — an OAuth access JWT or
    a SPEC-108 ``plt_`` token — but not pinned to one profile: the JWT
    verifier accepts every audience this hub's authorization server can
    issue at the moment of the check (``resources.audiences()``, which
    includes pre-declared profiles, #273, and follows the profiles added and
    removed while the hub runs, #971), and the token verifier accepts a live ``plt_`` token
    bound to any profile. What such a token may *do* on those mounts is
    still decided per tool by its hub-level scopes
    (:mod:`palaia_hub.auth.enforcement`) — this only closes the door on
    having no token at all.

    Returns ``None`` when the hub has no credential to check at all (no
    OAuth server and ``auth_enabled: false``); the mounts then stay open,
    which :func:`palaia_hub.auth.policy.check_hub_mount_auth_policy` refuses
    in ``cloud``/``open`` exactly as it does for profiles.

    No ``resource_base_url``: the hub-wide mounts have no RFC 9728
    protected-resource document of their own, so the 401 carries no
    ``resource_metadata`` pointer rather than one to a document that does
    not exist. OAuth clients connect to a profile, never to these mounts.
    """
    if (key is None) != (resources is None):
        raise ValueError("build_hub_auth needs `key` and `resources` together, or neither")
    verifiers: list[TokenVerifier] = []
    if key is not None and resources is not None:
        verifiers.append(
            _HubJWTVerifier(
                resources,
                public_key=key.public_pem(),
                algorithm=ALGORITHM,
                issuer=resources.issuer,
                on_verified=on_oauth_verified,
                profile=HUB_MOUNT_LABEL,
            )
        )
    if token_store is not None:
        verifiers.append(HubTokenVerifier(token_store))
    if not verifiers:
        return None
    hub_auth = HubAuth(verifiers=verifiers)
    hub_auth.report_use(on_oauth_used)
    return hub_auth


def summarize_profile_auth(providers: Mapping[str, AuthProvider]) -> list[str]:
    """One human-readable line per profile naming the credentials it accepts.

    SPEC-203 deliverable #6's "startup summary states which auth methods each
    profile serves". Returned rather than printed so a caller can log it, show
    it in the dashboard, or assert on it in a test.
    """
    lines: list[str] = []
    for profile in sorted(providers):
        provider = providers[profile]
        methods: list[str] = []
        sources = list(getattr(provider, "verifiers", [provider]))
        for source in sources:
            if isinstance(source, JWTVerifier):
                methods.append("oauth2 (access JWT)")
            elif isinstance(source, PalaiaTokenVerifier):
                methods.append("per-client token (plt_)")
            else:  # pragma: no cover - defensive: an auth type we did not wire
                methods.append(type(source).__name__)
        lines.append(f"tool set {profile!r} accepts: {', '.join(methods) or 'nothing'}")
    return lines


def log_profile_auth(providers: Mapping[str, AuthProvider]) -> None:
    """Log :func:`summarize_profile_auth` at INFO, one line per profile."""
    for line in summarize_profile_auth(providers):
        logger.info("%s", line)


__all__ = [
    "HUB_MOUNT_LABEL",
    "HubAuth",
    "OnOAuthUsed",
    "OnOAuthVerified",
    "ProfileAuth",
    "build_hub_auth",
    "build_jwt_verifier",
    "build_profile_auth",
    "build_run_token_auth",
    "log_profile_auth",
    "oauth_client_connected_hook",
    "summarize_profile_auth",
]
