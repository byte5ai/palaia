"""REST surface for token management (SPEC-108 deliverable #1).

Mounted at ``/api/auth/tokens`` by :func:`palaia_hub.app.create_app` when it
is given a ``token_store`` (see that function's docstring for why the
parameter is opt-in). Like ``/api/health``/``/api/info`` today, these
routes carry no auth of their own — the admin/dashboard surface as a whole
is protected by network topology (the operating mode's VPN/tailnet-only
posture), not by a per-request credential check; SPEC-108's token/profile
auth is for MCP *clients*, not the dashboard. A dashboard login is
tracked separately (MASTERPLAN §5.5's "local account" / IdP sign-in,
Phase 2) and out of this SPEC's scope.

**SPEC-504 first-run funnel audit fix**: before this SPEC, an empty
``scopes`` list (what every dashboard caller — ``ConnectPanel.tsx``'s
"Issue token", which the onboarding wizard's own step 4 is a thin wrapper
around — has only ever sent; there is no scope picker in the UI) meant a
token that authenticates but then fails ``missing_scope_error``'s
per-action check on literally every memory-tool call, on any hub whose
mounted profile actually enforces scopes (``auth_enabled: true``, the
default in every mode, not only cloud/open). That made the wizard's own
target shape — "connect first client -> write first memory from the
client" — impossible to complete on a hub with auth on, which is the
common case. Fixed here, not by adding a scope picker (real, but a bigger
UI change than this instrumentation SPEC): an empty ``scopes`` list now
means "grant read+write on every vault the named profile mounts, right
now" — the same trust an unscoped ``plt_`` token already implied everywhere
*else* auth is optional (see :func:`palaia_hub.auth.enforcement.
missing_scope_error`'s own docstring on the locked-mode-with-no-verifier
case) — rather than silently meaning "nothing". An explicit, non-empty
``scopes`` list (a future scope picker's real use case) is still honored
exactly as given.
"""

from __future__ import annotations

from typing import TYPE_CHECKING

from fastapi import APIRouter, HTTPException, Query, Request
from pydantic import BaseModel, ConfigDict, Field

from ..i18n import define_messages
from .models import CreatedToken, TokenInfo
from .scopes import (
    HUB_ADMIN_SCOPE,
    directory_scope,
    messenger_scope,
    stash_scope,
    telegram_scope,
    vault_scope,
)
from .store import TokenError, TokenRevokedError, TokenStore
from .usage import ClientUsageStore

if TYPE_CHECKING:
    # Deferred: only needed for the type hint below, and importing it at
    # module load time would reach back into `palaia_hub.gateway`, which
    # itself imports from this package (`palaia_hub.auth.policy`) — safe in
    # practice (that submodule is already fully loaded by the time either
    # side needs it) but fragile to depend on import order for. `TYPE_
    # CHECKING` sidesteps the question entirely: this name never actually
    # executes at runtime.
    from ..gateway.dynamic import DynamicGateway


#: The token routes' refusals, in the dashboard's language (issue 718).
_T = define_messages(
    "auth.routes",
    {
        "en": {
            "owner_only_admin_key": (
                "Only a signed-in owner can let an app manage palaia: such a key can change "
                "every setting. Fix: sign in to the dashboard, or turn on sign-in in "
                "Settings \u203a Access & sign-in."
            ),
            "no_usage": "This hub does not count memory use.",
            "token_not_found": "no token with id {id!r}. Fix: check the id with list_tokens().",
            "token_revoked": "token {id!r} is revoked. Fix: create a new token for that app.",
        },
        "de": {
            "owner_only_admin_key": (
                "Nur ein angemeldetes Inhaber-Konto kann einer App erlauben, palaia zu "
                "verwalten: Ein solcher Schlüssel kann jede Einstellung ändern. Lösung: melde "
                "dich im Dashboard an oder schalte die Anmeldung unter Einstellungen \u203a "
                "Zugang & Anmeldung ein."
            ),
            "no_usage": "Dieser hub zählt nicht, wie Gedächtnisse genutzt werden.",
            "token_not_found": (
                "Es gibt keinen Schlüssel mit der ID {id!r}. Lösung: lade die Liste der "
                "Schlüssel neu."
            ),
            "token_revoked": (
                "Der Schlüssel {id!r} ist widerrufen und lässt sich nicht mehr ändern. Lösung: "
                "erstell einen neuen Schlüssel für diese App."
            ),
        },
        "es": {
            "owner_only_admin_key": (
                "Solo un propietario con sesión iniciada puede dejar que una app gestione "
                "palaia: una clave así puede cambiar cualquier ajuste. Solución: inicia "
                "sesión en el panel o activa el inicio de sesión en Ajustes \u203a Acceso e "
                "inicio de sesión."
            ),
            "no_usage": "Este hub no cuenta el uso de la memoria.",
            "token_not_found": (
                "No hay ninguna clave con el id {id!r}. Solución: vuelve a cargar la lista de "
                "claves."
            ),
            "token_revoked": (
                "La clave {id!r} está revocada, así que no se puede cambiar. Solución: crea una "
                "clave nueva para esa app."
            ),
        },
        "fr": {
            "owner_only_admin_key": (
                "Seul un propriétaire connecté peut laisser une app gérer palaia : une telle "
                "clé peut changer chaque réglage. Solution : connecte-toi au tableau de bord, "
                "ou active la connexion dans Réglages \u203a Accès et connexion."
            ),
            "no_usage": "Ce hub ne compte pas l'utilisation de la mémoire.",
            "token_not_found": (
                "Il n'y a pas de clé avec l'id {id!r}. Solution : recharge la liste des clés."
            ),
            "token_revoked": (
                "La clé {id!r} est révoquée, elle ne peut donc plus être modifiée. Solution : "
                "crée une nouvelle clé pour cette app."
            ),
        },
        "it": {
            "owner_only_admin_key": (
                "Solo un proprietario che ha effettuato l'accesso può lasciare che un'app "
                "gestisca palaia: una chiave così può cambiare ogni impostazione. Soluzione: "
                "accedi alla dashboard, oppure attiva l'accesso in Impostazioni \u203a "
                "Accesso e login."
            ),
            "no_usage": "Questo hub non conta l'uso della memoria.",
            "token_not_found": (
                "Non c'è nessuna chiave con l'id {id!r}. Soluzione: ricarica l'elenco delle chiavi."
            ),
            "token_revoked": (
                "La chiave {id!r} è revocata, quindi non si può più cambiare. Soluzione: crea "
                "una nuova chiave per quell'app."
            ),
        },
    },
)

#: The refusal of a key that may manage palaia without a signed-in owner.
#: Such a key changes every setting and starts every action the dashboard has
#: (SPEC-703), so handing one out is the owner's decision in every mode: the
#: ``locked`` posture "everyone on the private network may use the dashboard"
#: stops short of it, and so does the first-start window, in which the admin
#: session gate lets every caller through because no owner account exists.
#: In English here; the refusal itself is in the request's language.
OWNER_ONLY_ADMIN_KEY_DETAIL = _T.text("owner_only_admin_key", locale="en")


def refuse_admin_key_without_owner(request: Request) -> None:
    """403 unless the admin session gate admitted a signed-in owner."""
    # Deferred: `palaia_hub.admin_session` imports the OAuth package, which
    # imports this one.
    from ..admin_session import refuse_without_owner

    refuse_without_owner(request, _T.later("owner_only_admin_key"))


class CreateTokenRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    name: str
    profile: str
    scopes: list[str] = Field(default_factory=list)
    #: SPEC-703: the token form's own box, "Let this app manage palaia".
    #: Off unless the owner ticks it; the default scopes never include it.
    manage_palaia: bool = False


class HubAdminRequest(BaseModel):
    """Allow a connection to manage palaia, or take that back (SPEC-703)."""

    model_config = ConfigDict(extra="forbid")

    allowed: bool


def _default_scopes_for_profile(dynamic_gateway: DynamicGateway, profile: str) -> list[str]:
    """Read+write on every vault ``profile`` mounts right now, or ``[]``
    when the profile does not exist yet (a token can be pre-provisioned for
    a profile the wizard has not created — that stays today's "no scopes
    yet" behavior, not this default)."""
    for candidate in dynamic_gateway.config.profiles:
        if candidate.path == profile:
            scopes = [
                vault_scope(key, permission)
                for key in candidate.vaults
                for permission in ("read", "write")
            ]
            # Issue #313: the hub-wide mounts now require a token, so a
            # default token for a profile that carries a built-in family
            # (`stash`/`directory`/`messenger`/`telegram: true`) also gets
            # that family's scope pair — the same rule the OAuth server's
            # grantable ceiling already applies (`palaia_hub.cli.
            # _profile_scopes`). Telegram joined with issue #439, the change
            # that first mounts its tools on a live profile — without it, a
            # dashboard-issued token could call none of them. The scope is
            # only the first fence: what the profile may actually address is
            # its `telegram.grants` entry, default-deny.
            if candidate.stash:
                scopes += [stash_scope("read"), stash_scope("write")]
            if candidate.directory:
                scopes += [directory_scope("read"), directory_scope("write")]
            if candidate.messenger:
                scopes += [messenger_scope("read"), messenger_scope("send")]
            if candidate.telegram:
                scopes += [telegram_scope("read"), telegram_scope("send")]
            return scopes
    return []


class UsageDayOut(BaseModel):
    """One day of one client's memory use."""

    model_config = ConfigDict(extra="forbid")

    day: str
    lookups: int
    saves: int


class ClientUsageOut(BaseModel):
    """One client's memory use over the requested window (issue #524)."""

    model_config = ConfigDict(extra="forbid")

    client_id: str
    #: The token's name, when the id is one of this hub's tokens; ``None``
    #: for a connection signed in some other way (OAuth) or with no token.
    name: str | None
    profile: str | None
    revoked: bool
    lookups: int
    saves: int
    sessions: int
    #: Sessions whose first counted call was a save — the agent wrote before
    #: looking anything up.
    sessions_saved_first: int
    days: list[UsageDayOut]


def build_auth_router(
    store: TokenStore,
    *,
    dynamic_gateway: DynamicGateway | None = None,
    usage: ClientUsageStore | None = None,
) -> APIRouter:
    """Build the ``/api/auth/tokens`` router, backed by ``store``.

    Args:
        store: as before this SPEC.
        dynamic_gateway: given, an empty ``scopes`` list in a create-token
            request is defaulted to read+write on every vault the named
            profile currently mounts (see the module docstring's SPEC-504
            note). Omitted, behavior is unchanged from before this SPEC — an
            empty list is created exactly as sent.
    """
    router = APIRouter(prefix="/api/auth/tokens", tags=["auth"])

    @router.post("", response_model=CreatedToken)
    async def create_token(body: CreateTokenRequest, request: Request) -> CreatedToken:
        scopes = list(body.scopes)
        if not scopes and dynamic_gateway is not None:
            scopes = _default_scopes_for_profile(dynamic_gateway, body.profile)
        if body.manage_palaia and HUB_ADMIN_SCOPE not in scopes:
            scopes.append(HUB_ADMIN_SCOPE)
        if HUB_ADMIN_SCOPE in scopes:
            # Asked of the scopes the key would get, not of the box: the
            # scope named outright grants the same (issue #806).
            refuse_admin_key_without_owner(request)
        try:
            return store.create(body.name, body.profile, scopes)
        except TokenError as exc:
            raise HTTPException(status_code=400, detail=str(exc)) from exc

    @router.get("", response_model=list[TokenInfo])
    async def list_tokens() -> list[TokenInfo]:
        return store.list_tokens()

    @router.get("/usage", response_model=list[ClientUsageOut])
    async def token_usage(days: int = Query(default=7, ge=1, le=90)) -> list[ClientUsageOut]:
        """How much each client looked up and saved in its memory (issue
        #524). 404 on a hub that does not count."""
        if usage is None:
            raise HTTPException(status_code=404, detail=_T("no_usage"))
        tokens = {info.id: info for info in store.list_tokens()}
        out: list[ClientUsageOut] = []
        for entry in usage.summary(days=days):
            token = tokens.get(entry.client_id)
            out.append(
                ClientUsageOut(
                    client_id=entry.client_id,
                    name=None if token is None else token.name,
                    profile=None if token is None else token.profile,
                    revoked=bool(token is not None and token.revoked_at),
                    lookups=entry.lookups,
                    saves=entry.saves,
                    sessions=entry.sessions,
                    sessions_saved_first=entry.sessions_saved_first,
                    days=[
                        UsageDayOut(day=d.day, lookups=d.lookups, saves=d.saves) for d in entry.days
                    ],
                )
            )
        return out

    @router.post("/{token_id}/admin", response_model=TokenInfo)
    async def set_token_admin(token_id: str, body: HubAdminRequest, request: Request) -> TokenInfo:
        """SPEC-703: let this token's app manage palaia, or take it back.

        Granting needs a signed-in owner; taking it back does not — it only
        ever narrows what a key may do.
        """
        if body.allowed:
            refuse_admin_key_without_owner(request)
        try:
            return store.set_hub_admin(token_id, body.allowed)
        except TokenRevokedError as exc:
            raise HTTPException(status_code=409, detail=_T("token_revoked", id=token_id)) from exc
        except TokenError as exc:
            raise HTTPException(status_code=404, detail=_T("token_not_found", id=token_id)) from exc

    @router.delete("/{token_id}", response_model=TokenInfo)
    async def revoke_token(token_id: str) -> TokenInfo:
        try:
            return store.revoke(token_id)
        except TokenError as exc:
            raise HTTPException(status_code=404, detail=_T("token_not_found", id=token_id)) from exc

    return router


__all__ = [
    "OWNER_ONLY_ADMIN_KEY_DETAIL",
    "build_auth_router",
    "refuse_admin_key_without_owner",
]
