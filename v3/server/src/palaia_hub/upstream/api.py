"""REST for external servers and the secret store (SPEC-302 #2/#4).

Two surfaces, one rule between them.

``/api/gateway/upstreams`` — connect, edit, disconnect and health-check an
external MCP server. Every write does the same three things in the same
order as SPEC-301's profile editor: validate against the gateway actually
running, apply it live to the :class:`~palaia_hub.gateway.dynamic.
DynamicGateway` (no restart), then write the new shape back to
``config.yaml`` (so it survives one).

``/api/secrets`` — **write-only, names-only.** There is no route that returns
a secret value, and no response model in this module has a field one could be
placed in: :class:`SecretOut` carries a name and two timestamps. That is the
SPEC's fixed design, implemented structurally rather than by remembering not
to fill a field in. The value goes in through ``PUT`` and comes out only
inside the hub, when :mod:`palaia_hub.upstream.service` builds a header or a
child process's environment.

Error messages here name secrets and servers by *name*, never by value, and
never echo a request body back (a 422 from pydantic on a ``PUT`` body would
otherwise quote the value it rejected — which is why
:class:`SecretPutRequest` accepts any non-empty string and does its own
checking in the handler).
"""

from __future__ import annotations

import logging
import time
from collections.abc import Awaitable, Callable, Collection
from pathlib import Path
from typing import Protocol

from fastapi import APIRouter, HTTPException, Request
from pydantic import BaseModel, ConfigDict, Field, ValidationError

from ..config import HubConfig, config_file_path
from ..events import EventBus, publish_event
from ..gateway.build import GatewayConfigError
from ..gateway.config import MODEL_SESSION_PROFILE_PATHS
from ..gateway.dynamic import DynamicGateway
from ..gateway.settings_bridge import persist_gateway_settings, snapshot_gateway_settings
from ..i18n import define_messages
from .models import UpstreamConfig, UpstreamConflictError
from .oauth_api import SignInStateOut, refuse_unless_owner_for_sign_in, state_out
from .oauth_protocol import same_address
from .secrets import (
    RouteCredentialConflict,
    SecretInfo,
    SecretStore,
    SecretStoreError,
    validate_secret_name,
)
from .service import UpstreamNotConfiguredError, UpstreamService

logger = logging.getLogger("palaia_hub.upstream.api")

_T = define_messages(
    "upstream_api",
    {
        "en": {
            "owner_only_target_secret": (
                "Only a signed-in owner can change this secret: an agent target uses it, and "
                "a new value could send that target's keys somewhere else. Sign in to the "
                "dashboard, or turn on sign-in in Settings › Access & sign-in."
            ),
            "owner_only_relay_secret": (
                "Only a signed-in owner can change this secret: it belongs to a Telegram bot "
                "through which people may approve a Claude Code session's tool use, and "
                "whoever holds it could write in their name. Fix: sign in to the dashboard, "
                "or turn on sign-in in Settings › Access & sign-in."
            ),
            "owner_only_secret": (
                "Only a signed-in owner can change this secret: it may be the access token of a "
                "vault's git push. Fix: sign in to the dashboard, or turn on sign-in in "
                "Settings › Access & sign-in."
            ),
            "no_secret": "no secret stored under {name!r}",
            "secret_in_use": ("The secret {name!r} stays: it is still used by {users}."),
            "secret_users_unknown": (
                "The secret {name!r} stays: this hub cannot tell whether something still uses it."
            ),
            "curator_profile": (
                "the curator's tool set never mounts an external server: it "
                "runs a model over your own notes, and an outside tool in "
                "that session could exfiltrate them."
            ),
            "no_profile": "there is no tool set at path {path!r}",
            "already_connected": (
                "an external server is already connected under {key!r}. "
                "Fix: PATCH it, or pick a different key."
            ),
        },
        "de": {
            "owner_only_target_secret": (
                "Nur ein angemeldeter Inhaber kann dieses Geheimnis ändern: Ein Agenten-Ziel "
                "nutzt es, und ein neuer Wert könnte die Schlüssel dieses Ziels woanders "
                "hinschicken. Melde dich im Dashboard an oder schalte die Anmeldung unter "
                "Einstellungen › Zugang & Anmeldung ein."
            ),
            "owner_only_relay_secret": (
                "Dieses Geheimnis kann nur ein angemeldeter Inhaber ändern: Es gehört zu "
                "einem Telegram-Bot, über den Personen die Tool-Nutzung einer "
                "Claude-Code-Sitzung freigeben dürfen, und wer es kennt, könnte in ihrem "
                "Namen schreiben. Melde dich im Dashboard an oder schalte die Anmeldung unter "
                "Einstellungen › Zugang & Anmeldung ein."
            ),
            "owner_only_secret": (
                "Dieses Geheimnis kann nur ein angemeldeter Inhaber ändern: Es könnte das "
                "Zugriffstoken für den Git-Push eines Gedächtnisses sein. Melde dich im "
                "Dashboard an oder schalte die Anmeldung unter Einstellungen › Zugang & "
                "Anmeldung ein."
            ),
            "no_secret": "Unter {name!r} ist kein Geheimnis gespeichert.",
            "secret_in_use": "Das Geheimnis {name!r} bleibt: {users} verwendet es noch.",
            "secret_users_unknown": (
                "Das Geheimnis {name!r} bleibt: Dieser Hub kann nicht prüfen, ob es noch "
                "verwendet wird."
            ),
            "curator_profile": (
                "Das Tool-Set des Kurators bindet nie einen externen Server ein: Es lässt ein "
                "Modell über deine eigenen Notizen laufen, und ein externes Tool in dieser Sitzung "
                "könnte sie abgreifen."
            ),
            "no_profile": "Es gibt kein Tool-Set mit dem Pfad {path!r}.",
            "already_connected": (
                "Unter {key!r} ist schon ein externer Server verbunden. Ändere ihn mit PATCH "
                "oder wähl einen anderen Schlüssel."
            ),
        },
        "es": {
            "owner_only_target_secret": (
                "Solo un propietario con la sesión iniciada puede cambiar este secreto: lo usa "
                "un destino de agente, y un valor nuevo podría enviar las claves de ese "
                "destino a otro sitio. Inicia sesión en el panel o activa el inicio de sesión "
                "en Ajustes › Acceso e inicio de sesión."
            ),
            "owner_only_relay_secret": (
                "Solo un propietario con sesión iniciada puede cambiar este secreto: es de un "
                "bot de Telegram a través del cual hay personas que pueden aprobar el uso de "
                "herramientas de una sesión de Claude Code, y quien lo tenga podría escribir "
                "en su nombre. Inicia sesión en el panel o activa el inicio de sesión en "
                "Ajustes › Acceso e inicio de sesión."
            ),
            "owner_only_secret": (
                "Solo un propietario con la sesión iniciada puede cambiar este secreto: podría "
                "ser el token de acceso del push de git de una memoria. Inicia sesión en el "
                "panel o activa el inicio de sesión en Ajustes › Acceso e inicio de sesión."
            ),
            "no_secret": "No hay ningún secreto guardado bajo {name!r}.",
            "secret_in_use": "El secreto {name!r} se mantiene: todavía lo usa {users}.",
            "secret_users_unknown": (
                "El secreto {name!r} se mantiene: este hub no puede comprobar si algo todavía "
                "lo usa."
            ),
            "curator_profile": (
                "El conjunto de herramientas del curador nunca monta un servidor externo: "
                "ejecuta un modelo sobre tus propias notas, y una herramienta externa en esa "
                "sesión podría exfiltrarlas."
            ),
            "no_profile": "No hay ningún conjunto de herramientas en la ruta {path!r}.",
            "already_connected": (
                "Ya hay un servidor externo conectado bajo {key!r}. Cámbialo con PATCH o elige "
                "otra clave."
            ),
        },
        "fr": {
            "owner_only_target_secret": (
                "Seul un propriétaire connecté peut modifier ce secret : une cible d'agent "
                "l'utilise, et une nouvelle valeur pourrait envoyer les clés de cette cible "
                "ailleurs. Connecte-toi au tableau de bord ou active la connexion dans "
                "Réglages › Accès et connexion."
            ),
            "owner_only_relay_secret": (
                "Seul un propriétaire connecté peut changer ce secret : il appartient à un bot "
                "Telegram par lequel des personnes peuvent approuver l'utilisation d'outils "
                "d'une session Claude Code, et qui le détient pourrait écrire en leur nom. "
                "Connecte-toi au tableau de bord, ou active la connexion dans Réglages › "
                "Accès et connexion."
            ),
            "owner_only_secret": (
                "Seul un propriétaire connecté peut modifier ce secret : ce pourrait être le "
                "jeton d'accès du push git d'une mémoire. Connecte-toi au tableau de bord ou "
                "active la connexion dans Réglages › Accès et connexion."
            ),
            "no_secret": "Aucun secret n'est enregistré sous {name!r}.",
            "secret_in_use": "Le secret {name!r} est conservé : {users} l'utilise encore.",
            "secret_users_unknown": (
                "Le secret {name!r} est conservé : ce hub ne peut pas vérifier si quelque chose "
                "l'utilise encore."
            ),
            "curator_profile": (
                "Le jeu d'outils du curateur ne monte jamais de serveur externe : il fait "
                "tourner un modèle sur tes propres notes, et un outil externe dans cette "
                "session pourrait les exfiltrer."
            ),
            "no_profile": "Aucun jeu d'outils au chemin {path!r}.",
            "already_connected": (
                "Un serveur externe est déjà connecté sous {key!r}. Modifie-le avec PATCH ou "
                "choisis une autre clé."
            ),
        },
        "it": {
            "owner_only_target_secret": (
                "Solo un proprietario che ha effettuato l'accesso può cambiare questo segreto: "
                "lo usa una destinazione agente, e un nuovo valore potrebbe inviare le "
                "chiavi di quella destinazione altrove. Accedi alla dashboard oppure attiva "
                "l'accesso in Impostazioni › Accesso e login."
            ),
            "owner_only_relay_secret": (
                "Solo un proprietario che ha effettuato l'accesso può cambiare questo "
                "segreto: appartiene a un bot Telegram tramite cui alcune persone possono "
                "approvare l'uso degli strumenti di una sessione di Claude Code, e chi lo "
                "conosce potrebbe scrivere a nome loro. Accedi alla dashboard oppure attiva "
                "l'accesso in Impostazioni › Accesso e login."
            ),
            "owner_only_secret": (
                "Solo un proprietario che ha effettuato l'accesso può cambiare questo segreto: "
                "potrebbe essere il token di accesso del push git di una memoria. Accedi alla "
                "dashboard oppure attiva l'accesso in Impostazioni › Accesso e login."
            ),
            "no_secret": "Nessun segreto salvato con {name!r}.",
            "secret_in_use": "Il segreto {name!r} resta: lo usa ancora {users}.",
            "secret_users_unknown": (
                "Il segreto {name!r} resta: questo hub non può verificare se qualcosa lo usa "
                "ancora."
            ),
            "curator_profile": (
                "Il set di strumenti del curatore non monta mai un server esterno: esegue un "
                "modello sulle tue note, e uno strumento esterno in quella sessione potrebbe "
                "esfiltrarle."
            ),
            "no_profile": "Nessun set di strumenti al percorso {path!r}.",
            "already_connected": (
                "Un server esterno è già collegato con {key!r}. Modificalo con PATCH oppure "
                "scegli un'altra chiave."
            ),
        },
    },
)


#: The refusal of a change to a held secret (one that may be a vault push's
#: access token, #986) without a signed-in owner — in every mode, the
#: first-start window included (English; the route answers in the request's
#: language).
OWNER_ONLY_SECRET_DETAIL = _T.later("owner_only_secret").render("en")


def _owner_only(
    request: Request, name: str, store: SecretStore, guarded: Collection[str] = ()
) -> bool:
    """``True`` for a held secret once the owner's session is proven.

    403 for such a name without one; ``False`` for every other name, which
    this surface keeps open as before. A vault push's own token is not in
    this store's ``secrets`` at all (#986).

    A name in ``guarded`` (a secret an agent target names, issue #1103)
    needs the owner's session too: only the owner may create or change a
    target, and replacing its address secret would send the target's
    other secrets to a new address on its next call.
    """
    # Deferred: `palaia_hub.admin_session` imports the OAuth package, which
    # imports the auth package this module's callers load first.
    from ..admin_session import refuse_without_owner

    if name in guarded:
        refuse_without_owner(request, _T("owner_only_target_secret"))
    if not store.is_held(name):
        return False
    refuse_without_owner(request, _T("owner_only_secret"))
    return True


class SecretWriteGuard:
    """Who may write or delete a stored secret: one check for every way a
    secret is written (``/api/secrets`` and ``/api/network``, #1269).

    A held secret, a secret an agent target names (issue #1103) and the
    token or webhook secret of a Telegram bot that relays approvals need the
    owner's session; every other name stays open as before.
    """

    def __init__(
        self,
        store: SecretStore,
        *,
        owner_names: Callable[[], Collection[str]] | None = None,
        approval_secret: Callable[[str], bool] | None = None,
    ) -> None:
        self._store = store
        self._owner_names = owner_names
        self._approval_secret = approval_secret

    def owner_only(self, request: Request, name: str) -> bool:
        """``True`` for a held secret once the owner's session is proven;
        403 for a name that needs it without one."""
        guarded = self._owner_names() if self._owner_names is not None else ()
        held = _owner_only(request, name, self._store, guarded)
        if self._approval_secret is not None and self._approval_secret(name):
            from ..admin_session import refuse_without_owner

            refuse_without_owner(request, _T("owner_only_relay_secret"))
        return held


class RouteCredentialWriter(Protocol):
    """Where the network route's two credentials are written (SPEC-709):
    together with the settings they belong to, never on their own."""

    def check_revision(self, revision: str | None) -> None:
        """Raise :class:`~palaia_hub.upstream.secrets.RouteCredentialConflict`
        unless ``revision`` names the settings as they are now."""
        ...

    async def set_credential(
        self, name: str, value: str | None, *, owner_only: bool, revision: str | None
    ) -> None: ...

    def credential(self, name: str) -> str | None: ...


class UpstreamOut(BaseModel):
    """One external server as the dashboard sees it — credential-free.

    ``secret_names`` lists which stored secrets this server *uses*, so a UI
    can show "needs a token you have not entered yet". It never carries a
    value, and neither does anything else here.
    """

    model_config = ConfigDict(extra="forbid")

    key: str
    kind: str
    display_name: str
    namespace: str
    enabled: bool
    #: Where it points: the URL, or the command line. Credential-free by
    #: construction — a token lives in the secret store, never in either.
    target: str
    #: Profiles that mount this server (SPEC-301 profile shapes).
    profiles: list[str]
    up: bool
    #: One plain-language line: connected and how many tools, or why not.
    status: str
    checked_at: float | None
    tools: list[str]
    secret_names: list[str]
    tool_renames: dict[str, str]
    #: For a server that uses a sign-in (SPEC-706): its state — never a token.
    sign_in: SignInStateOut | None = None
    #: It answered the last check with a refusal (401 or 403).
    sign_in_refused: bool = False


class ConnectUpstreamRequest(BaseModel):
    """``POST /api/gateway/upstreams`` — the config, plus where to mount it.

    ``profiles`` is a convenience: naming them here mounts the server on
    them in the same call instead of requiring a follow-up PATCH per
    profile. The curator profile is refused (SPEC-302 deliverable #6).
    """

    model_config = ConfigDict(extra="forbid")

    upstream: UpstreamConfig
    profiles: list[str] = Field(default_factory=list)


class UpdateUpstreamRequest(BaseModel):
    """``PATCH /api/gateway/upstreams/{key}`` — every field optional.

    ``key``, ``kind`` and ``namespace`` are absent on purpose: the first two
    are identity, and changing the third renames every tool a connected
    client already approved. Disconnect and reconnect for those.
    """

    model_config = ConfigDict(extra="forbid")

    display_name: str | None = None
    enabled: bool | None = None
    url: str | None = None
    command: str | None = None
    args: list[str] | None = None
    tool_renames: dict[str, str] | None = None
    profiles: list[str] | None = None


class SecretOut(BaseModel):
    """A stored secret's *metadata*. There is no value field, by design."""

    model_config = ConfigDict(extra="forbid")

    name: str
    created_at: float
    updated_at: float


class SecretPutRequest(BaseModel):
    """``PUT /api/secrets/{name}`` — the one place a value travels inbound."""

    model_config = ConfigDict(extra="forbid")

    value: str
    revision: str | None = Field(
        default=None,
        description=(
            "Only for network-proxy-password and network-tailscale-auth-key, and needed "
            "there: the revision of the network route settings the value is meant for."
        ),
    )


def build_secret_change_hook(
    upstream_service: UpstreamService, dynamic_gateway: DynamicGateway
) -> Callable[[str], Awaitable[None]]:
    """The "a secret's value changed" reaction (SPEC-302 deliverable #3).

    An external server's credential is baked into its transport when the
    connection is built — a ``stdio`` child's environment at spawn time, an
    HTTP transport's headers at construction time — so replacing a stored
    value has no effect on a server that is already connected until that
    connection is thrown away. This hook does exactly that, for the servers
    that actually reference the changed name, and then lets the profiles
    mounting them be rebuilt around the fresh connection. A name nothing
    references costs one dictionary scan and nothing else.
    """

    async def _on_change(name: str) -> None:
        affected = [
            config.key
            for config in upstream_service.configs.values()
            if name in _secret_names(config)
        ]
        if not affected:
            return
        for key in affected:
            await upstream_service.register(upstream_service.config(key))
        await dynamic_gateway.refresh_upstreams(affected)

    return _on_change


def build_secrets_router(
    secret_store: SecretStore,
    *,
    on_secret_changed: Callable[[str], Awaitable[None]] | None = None,
    approval_secret: Callable[[str], bool] | None = None,
    owner_names: Callable[[], Collection[str]] | None = None,
    secret_users: Callable[[str], list[str] | None] | None = None,
    guard: SecretWriteGuard | None = None,
    route_credentials: RouteCredentialWriter | None = None,
    route_credential_names: Collection[str] = (),
) -> APIRouter:
    """The write-only secret surface (SPEC-302 deliverable #2).

    Args:
        secret_store: the encrypted store.
        on_secret_changed: awaited with a secret's name after its value is
            replaced or removed — normally
            :func:`build_secret_change_hook`, so a connected server picks up
            a rotated credential without a restart. Omitted, writes still
            work; a server already connected keeps using the old value until
            it is edited or the hub restarts.
        approval_secret: whether a name is the token or webhook secret of a
            Telegram bot through which people may approve a Claude Code
            session's tool use (:func:`palaia_hub.telegram.dashboard_api.
            relay_secret_names`). Whoever holds such a secret could write in
            their name, so replacing or removing it needs the signed-in
            owner, as changing the rule does.
        owner_names: the names only a signed-in owner may write or delete,
            asked on each request: the secrets agent targets name (issue
            #1103). An admin tool's connection counts as the owner's.
        secret_users: what is configured to read a name, one line each —
            what ``DELETE ?only_unused=true`` checks before it removes
            anything. Omitted, or answering ``None`` (the saved
            configuration cannot be read), such a delete is refused: then
            nothing can show a secret unused.
        guard: who may write which name; built from ``owner_names`` and
            ``approval_secret`` when omitted. The network settings use the
            same guard for the route credentials (#1269).
        route_credentials: writes and deletes the names in
            ``route_credential_names`` (the network route's credentials)
            together with the settings they belong to (SPEC-709): only for
            the ``revision`` of these settings the caller saw, else 409.
    """
    if guard is None:
        guard = SecretWriteGuard(
            secret_store, owner_names=owner_names, approval_secret=approval_secret
        )
    route_names = (
        frozenset(route_credential_names) if route_credentials is not None else frozenset()
    )

    router = APIRouter(tags=["secrets"])

    def owner_only_for(request: Request, name: str) -> bool:
        return guard.owner_only(request, name)

    @router.get("/api/secrets", response_model=list[SecretOut])
    async def list_secrets() -> list[SecretOut]:
        """Names and timestamps only — never values."""
        return [
            SecretOut(name=info.name, created_at=info.created_at, updated_at=info.updated_at)
            for info in secret_store.names()
        ]

    @router.put("/api/secrets/{name}", response_model=SecretOut)
    async def put_secret(name: str, body: SecretPutRequest, request: Request) -> SecretOut:
        """Store a value under ``name``, replacing any previous one.

        The response confirms *that* it was stored, never *what* was
        stored — there is nowhere in :class:`SecretOut` to put it. A secret
        of an owner-only feature needs a signed-in owner.
        """
        owner_only = owner_only_for(request, name)
        try:
            validate_secret_name(name)
            if name in route_names:
                # Stored with the route settings it belongs to (SPEC-709).
                assert route_credentials is not None
                await route_credentials.set_credential(
                    name, body.value, owner_only=owner_only, revision=body.revision
                )
                now = time.time()
                # The copy may follow later (SPEC-709); the credential is stored.
                info = secret_store.info(name) or SecretInfo(name, now, now)
            else:
                info = secret_store.put(name, body.value, owner_only=owner_only)
        except RouteCredentialConflict as exc:
            raise HTTPException(status_code=409, detail=str(exc)) from exc
        except SecretStoreError as exc:
            # `str(exc)` is safe: every SecretStoreError message names the
            # secret and the fix, and none of them interpolates a value.
            raise HTTPException(status_code=400, detail=str(exc)) from exc
        if on_secret_changed is not None:
            await on_secret_changed(name)
        return SecretOut(name=info.name, created_at=info.created_at, updated_at=info.updated_at)

    @router.delete("/api/secrets/{name}", status_code=204)
    async def delete_secret(
        name: str, request: Request, only_unused: bool = False, revision: str | None = None
    ) -> None:
        """Remove the secret ``name``.

        ``only_unused``: remove it only when nothing on this hub is
        configured to read it — 409 naming the users otherwise. For a caller
        tidying up a key it replaced, which cannot see every user itself
        (an external server may share a target's secret).

        ``revision``: for the network route's two credentials, the revision
        of the settings the caller saw; without it, or with an older one, 409.
        """
        owner_only = owner_only_for(request, name)
        if name in route_names:
            assert route_credentials is not None
            try:
                route_credentials.check_revision(revision)
            except RouteCredentialConflict as exc:
                raise HTTPException(status_code=409, detail=str(exc)) from exc
        if only_unused:
            users = secret_users(name) if secret_users is not None else None
            if users is None:
                raise HTTPException(status_code=409, detail=_T("secret_users_unknown", name=name))
            if users:
                raise HTTPException(
                    status_code=409,
                    detail=_T("secret_in_use", name=name, users="; ".join(users)),
                )
        if name in route_names:
            assert route_credentials is not None
            if not secret_store.has(name) and route_credentials.credential(name) is None:
                raise HTTPException(status_code=404, detail=_T("no_secret", name=name))
            try:
                await route_credentials.set_credential(
                    name, None, owner_only=owner_only, revision=revision
                )
            except RouteCredentialConflict as exc:
                raise HTTPException(status_code=409, detail=str(exc)) from exc
            except SecretStoreError as exc:
                raise HTTPException(status_code=400, detail=str(exc)) from exc
            if on_secret_changed is not None:
                await on_secret_changed(name)
            return
        try:
            deleted = secret_store.delete(name, owner_only=owner_only)
        except SecretStoreError as exc:
            raise HTTPException(status_code=400, detail=str(exc)) from exc
        if not deleted:
            raise HTTPException(status_code=404, detail=_T("no_secret", name=name))
        if on_secret_changed is not None:
            await on_secret_changed(name)

    return router


def _secret_names(config: UpstreamConfig) -> list[str]:
    names = sorted(config.env_secrets.values())
    if config.auth is not None:
        names = sorted({*names, config.auth.secret_name})
    return names


def build_upstreams_router(
    dynamic_gateway: DynamicGateway,
    upstream_service: UpstreamService,
    *,
    home: Path,
    config: HubConfig,
    event_bus: EventBus | None = None,
    refresh: Callable[[list[str]], Awaitable[object]] | None = None,
) -> APIRouter:
    """Build the external-server router (SPEC-302 deliverables #1/#3/#4).

    Args:
        dynamic_gateway: the live gateway every write applies to.
        upstream_service: the registry that owns connections and health.
        home: where ``config.yaml`` lives, for the write-back.
        config: the running config — only its ``gateway.vaults``/
            ``gateway.profiles`` identity overrides are read (never
            mutated); the authoritative profile/upstream shape is the
            gateway's own.
        event_bus: publishes ``gateway.upstream.up``/``down`` transitions
            triggered by a probe from here. Omitted, probes still work.
        refresh: how a mountability change is applied — normally
            :meth:`DynamicGateway.refresh_upstreams`. Injected rather than
            called directly so a test can observe it.
    """
    router = APIRouter(tags=["gateway"])
    config_path = config_file_path(home)
    apply_refresh = refresh or dynamic_gateway.refresh_upstreams

    def _profiles_mounting(key: str) -> list[str]:
        return sorted(
            profile.path for profile in dynamic_gateway.config.profiles if key in profile.upstreams
        )

    def _out(key: str) -> UpstreamOut:
        upstream = upstream_service.config(key)
        status = upstream_service.status(key)
        return UpstreamOut(
            key=upstream.key,
            kind=upstream.kind,
            display_name=upstream.display_name,
            namespace=upstream.mount_namespace,
            enabled=upstream.enabled,
            target=upstream.target,
            profiles=_profiles_mounting(key),
            up=status.up,
            status=status.localized_detail,
            checked_at=status.checked_at,
            tools=list(status.tools),
            secret_names=_secret_names(upstream),
            tool_renames=dict(upstream.tool_renames),
            sign_in_refused=status.sign_in_refused,
            sign_in=(
                state_out(key, upstream_service.oauth.state(key))
                if upstream.oauth is not None and upstream_service.oauth is not None
                else None
            ),
        )

    def _persist() -> None:
        """Write the gateway's current shape back to ``config.yaml``.

        Same contract as SPEC-301's profile editor: the curator profile is
        excluded (it is synthesized from ``curator:``, not stored here), and
        the per-vault identity overrides already in the file are carried
        through untouched.
        """
        # The shared live-then-persisted snapshot (settings_bridge): a
        # hand-built copy here once dropped hidden_tools/semantic_routing
        # from every profile on any upstream edit or secret rotation.
        persist_gateway_settings(config_path, snapshot_gateway_settings(dynamic_gateway, config))

    def _publish(event: str, data: dict[str, object]) -> None:
        if event_bus is not None:
            publish_event(event_bus, event, origin="gateway", data=data)

    async def _mount_on(key: str, profile_paths: list[str]) -> None:
        """Add ``key`` to each named profile's ``upstreams`` list, live."""
        for path in profile_paths:
            if dynamic_gateway.is_agent_profile(path):
                raise HTTPException(
                    status_code=400,
                    detail=(
                        "a palaia agent's tools are set on the agent itself. Fix: add the "
                        "server to the agent's tools (Agents, or palaia_agent_update)."
                    ),
                )
            if path in MODEL_SESSION_PROFILE_PATHS:
                raise HTTPException(
                    status_code=400,
                    detail=_T("curator_profile"),
                )
            current = next((p for p in dynamic_gateway.config.profiles if p.path == path), None)
            if current is None:
                raise HTTPException(status_code=404, detail=_T("no_profile", path=path))
            if key in current.upstreams:
                continue
            # Issue #324: only the upstream list changes; hidden_tools,
            # messenger, directory and semantic_routing stay as they are.
            await dynamic_gateway.set_profile_upstreams(path, [*current.upstreams, key])

    async def _unmount_from(key: str, keep: list[str]) -> None:
        """Make exactly ``keep`` mount ``key`` — remove it everywhere else."""
        for profile in list(dynamic_gateway.config.profiles):
            if key in profile.upstreams and profile.path not in keep:
                await dynamic_gateway.set_profile_upstreams(
                    profile.path, [k for k in profile.upstreams if k != key]
                )

    @router.get("/api/gateway/upstreams", response_model=list[UpstreamOut])
    async def list_upstreams() -> list[UpstreamOut]:
        """Every connected server with its last known health (deliverable #4)."""
        return [_out(status.key) for status in upstream_service.statuses()]

    @router.post("/api/gateway/upstreams", response_model=UpstreamOut)
    async def connect_upstream(body: ConnectUpstreamRequest) -> UpstreamOut:
        upstream = body.upstream
        if upstream.key in upstream_service.configs:
            raise HTTPException(
                status_code=400,
                detail=_T("already_connected", key=upstream.key),
            )
        try:
            await dynamic_gateway.register_upstream(upstream)
        except (UpstreamConflictError, ValidationError, ValueError) as exc:
            raise HTTPException(status_code=400, detail=str(exc)) from exc
        await upstream_service.register(upstream)
        try:
            await _mount_on(upstream.key, body.profiles)
        except GatewayConfigError as exc:
            raise HTTPException(status_code=400, detail=str(exc)) from exc
        await apply_refresh([upstream.key])
        _persist()
        _publish(
            "gateway.upstream.connected",
            {
                "upstream": upstream.key,
                "display_name": upstream.display_name,
                "kind": upstream.kind,
                "namespace": upstream.mount_namespace,
                "profiles": _profiles_mounting(upstream.key),
            },
        )
        return _out(upstream.key)

    @router.patch("/api/gateway/upstreams/{key}", response_model=UpstreamOut)
    async def update_upstream(
        key: str, body: UpdateUpstreamRequest, request: Request
    ) -> UpstreamOut:
        try:
            current = upstream_service.config(key)
        except UpstreamNotConfiguredError as exc:
            raise HTTPException(status_code=404, detail=str(exc)) from exc
        updates = body.model_dump(exclude_unset=True, exclude_none=True)
        updates.pop("profiles", None)
        try:
            updated = current.model_copy(update=updates)
            # `model_copy` skips validators; re-construct so a now-invalid
            # combination (an http upstream with its url blanked, say) is
            # refused rather than mounted.
            updated = UpstreamConfig.model_validate(updated.model_dump())
        except (ValidationError, ValueError) as exc:
            raise HTTPException(status_code=400, detail=str(exc)) from exc
        # SPEC-706: a sign-in belongs to the address it was made for. A new
        # address drops it before anything is sent there; the owner signs in
        # again, and the answer's `sign_in` says so. Only the owner may do
        # that. Another spelling of the same address (the host's case, the
        # default port written out) is no new address.
        sign_in_removed = False
        oauth = upstream_service.oauth
        address_changes = updated.url != current.url and not (
            updated.url is not None
            and current.url is not None
            and same_address(updated.url, current.url)
        )
        if address_changes:
            refuse_unless_owner_for_sign_in(request, oauth, key)
        if oauth is not None and current.oauth is not None and address_changes:
            sign_in_removed = oauth.address_changed(key)
        try:
            await dynamic_gateway.register_upstream(updated)
        except (UpstreamConflictError, ValueError) as exc:
            raise HTTPException(status_code=400, detail=str(exc)) from exc
        await upstream_service.register(updated)
        if body.profiles is not None:
            try:
                await _mount_on(key, body.profiles)
                await _unmount_from(key, body.profiles)
            except GatewayConfigError as exc:
                raise HTTPException(status_code=400, detail=str(exc)) from exc
        await apply_refresh([key])
        _persist()
        _publish(
            "gateway.upstream.updated",
            {
                "upstream": key,
                "display_name": updated.display_name,
                "enabled": updated.enabled,
                "profiles": _profiles_mounting(key),
                **({"sign_in_removed": True} if sign_in_removed else {}),
            },
        )
        return _out(key)

    @router.post("/api/gateway/upstreams/{key}/probe", response_model=UpstreamOut)
    async def probe_upstream(key: str) -> UpstreamOut:
        """Check reachability now (deliverable #4's on-demand half)."""
        try:
            before = upstream_service.status(key).up
            await upstream_service.probe(key)
        except UpstreamNotConfiguredError as exc:
            raise HTTPException(status_code=404, detail=str(exc)) from exc
        if upstream_service.status(key).up != before:
            await apply_refresh([key])
        return _out(key)

    @router.delete("/api/gateway/upstreams/{key}", status_code=204)
    async def disconnect_upstream(key: str, request: Request) -> None:
        try:
            upstream_service.config(key)
        except UpstreamNotConfiguredError as exc:
            raise HTTPException(status_code=404, detail=str(exc)) from exc
        # Removing it ends its sign-in: the owner's step, like signing out.
        refuse_unless_owner_for_sign_in(request, upstream_service.oauth, key)
        await dynamic_gateway.remove_upstream(key)
        await upstream_service.unregister(key)
        _persist()
        _publish("gateway.upstream.disconnected", {"upstream": key})

    return router


__all__ = [
    "OWNER_ONLY_SECRET_DETAIL",
    "ConnectUpstreamRequest",
    "RouteCredentialWriter",
    "SecretOut",
    "SecretPutRequest",
    "SecretWriteGuard",
    "UpdateUpstreamRequest",
    "UpstreamOut",
    "build_secret_change_hook",
    "build_secrets_router",
    "build_upstreams_router",
]
