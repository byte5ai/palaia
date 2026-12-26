"""Runtime profile CRUD: ``/api/gateway/profiles`` (SPEC-301 deliverable #2).

Every route here does the same three things, in order: validate against the
gateway actually running, apply the change live to the
:class:`~.dynamic.DynamicGateway` (so an MCP client sees it with no
restart), then write the new shape back to ``config.yaml`` (so it survives
one) — the same "live now, persisted for next time" contract
:mod:`palaia_hub.modes.api` already established for mode changes, except a
profile edit here needs no ``restart_required`` escape hatch: unlike
mode/host/auth, a profile's shape is exactly the thing
:class:`~.dynamic.DynamicGateway` was built to rebuild without one.

The curator's own profile (``/mcp/curator``) is deliberately off-limits
here — it is not a ``gateway.profiles`` entry at all, but something
synthesized from ``curator.enabled`` (see
:mod:`palaia_hub.gateway.settings_bridge`), so editing it through this
generic surface would silently fight with that synthesis on the next
restart. An operator who wants to change what the curator sees edits
``curator:`` settings or adds a vault through the wizard instead.
"""

from __future__ import annotations

import errno
import logging
import time
from pathlib import Path

from fastapi import APIRouter, HTTPException
from fastmcp import FastMCP
from fastmcp.server.auth import AuthProvider
from fastmcp.server.providers.base import Provider
from fastmcp.server.transforms.visibility import is_enabled
from pydantic import BaseModel, ConfigDict, ValidationError

from ..auth.policy import AuthPolicyError
from ..auth.store import TokenStore
from ..config import (
    GatewayProfileSettings,
    GatewaySettings,
    GatewayVaultSettings,
    HubConfig,
    config_file_path,
)
from ..events import EventBus, publish_event
from ..i18n import define_messages
from ..oauth import AuthorizationServer
from ..oauth.verifier import build_profile_auth, oauth_client_connected_hook
from ..state import StateError, Transaction
from .build import GatewayConfigError
from .config import (
    DEFAULT_GATEWAY_PROFILE,
    MODEL_SESSION_PROFILE_PATHS,
    GatewayConfig,
    ProfileConfig,
    VaultMountConfig,
)
from .dynamic import DynamicGateway
from .generations import GenerationsLocked
from .naming import sanitize_tool_name
from .settings_bridge import persist_gateway_settings, stage_gateway_settings

# `MODEL_SESSION_PROFILE_PATHS` (the curator's and consolidation's profiles)
# is imported from `.config` (not from the curator or consolidation
# packages): this module has no other reason to pull them in, and the paths
# themselves are what matters here — protecting them from the generic CRUD
# below, see the module docstring.


class GatewayProfileOut(BaseModel):
    """One profile, as the editor sees it."""

    model_config = ConfigDict(extra="forbid")

    path: str
    label: str | None
    vaults: list[str]
    stash: bool
    #: Whether this profile also carries the session directory tool family
    #: (SPEC-402), same opt-in shape as ``stash`` above.
    directory: bool
    #: Whether this profile also carries the messenger tool family
    #: (SPEC-403), same opt-in shape again. Always ``false`` on the curator
    #: profile — that combination is refused by ``ProfileConfig`` itself.
    messenger: bool
    #: Whether this profile also carries the Telegram tool family (issue
    #: #411), same opt-in shape again and the same curator refusal. Reported
    #: and accepted here so an edit through this surface can no longer
    #: silently reset it to ``false`` (issue #439).
    telegram: bool
    #: Final (post-namespace) tool names hidden from this profile's own
    #: surface (SPEC-305 deliverable #3).
    hidden_tools: list[str]
    #: ``find_tool``/``invoke_tool`` instead of the full surface (SPEC-305
    #: deliverable #4). Experimental — off by default.
    semantic_routing: bool
    #: How many tools this profile's live ``FastMCP`` instance actually
    #: answers ``tools/list`` with right now (SPEC-305 deliverable #1's
    #: "live tool count") — 0 for a profile with no vaults/stash, and
    #: exactly 2 (``find_tool``/``invoke_tool``) once ``semantic_routing``
    #: is on, whatever the hidden full surface behind it contains.
    tool_count: int
    #: External MCP servers this profile mounts (SPEC-302), by key. The
    #: profile editor (SPEC-305) assigns them through this same surface
    #: rather than a second write path.
    upstreams: list[str]
    #: The curator's own profile is listed (so the editor can show it) but
    #: every write route below refuses to touch it — see the module
    #: docstring.
    managed: bool
    #: Which generation of this connection is current (SPEC-705): deleted
    #: and created again under the same path, it gets a new one. The
    #: credential grants form sends it back, so a form loaded before the
    #: deletion cannot grant the new connection.
    generation: str | None = None


class GatewayToolOut(BaseModel):
    """One tool a profile's mounted surface would offer, for the editor's
    per-tool visibility checkboxes (SPEC-305 deliverable #3) — ``hidden``
    ones included, unlike ``tools/list`` itself, which never shows them."""

    model_config = ConfigDict(extra="forbid")

    name: str
    description: str | None
    hidden: bool


class CreateGatewayProfileRequest(BaseModel):
    """``POST /api/gateway/profiles`` — ``path`` is set here, once, and
    never appears in :class:`UpdateGatewayProfileRequest` below: there is
    no "rename the URL" operation (see ``ProfileConfig``'s docstring)."""

    model_config = ConfigDict(extra="forbid")

    path: str
    label: str | None = None
    vaults: list[str] = []
    stash: bool = False
    directory: bool = False
    messenger: bool = False
    telegram: bool = False
    hidden_tools: list[str] = []
    semantic_routing: bool = False
    upstreams: list[str] = []


class UpdateGatewayProfileRequest(BaseModel):
    """``PATCH /api/gateway/profiles/{path}`` — every field optional; an
    omitted one keeps its current value. ``vaults``/``hidden_tools``, when
    given, *replace* the whole list (there is no separate add/remove verb).
    An explicit ``"label": null`` clears the label (issue #397) — the same
    "None clears" contract ``upsert_profile`` has; only an *omitted* label
    keeps the current one."""

    model_config = ConfigDict(extra="forbid")

    label: str | None = None
    vaults: list[str] | None = None
    stash: bool | None = None
    directory: bool | None = None
    messenger: bool | None = None
    telegram: bool | None = None
    hidden_tools: list[str] | None = None
    semantic_routing: bool | None = None
    #: Same whole-list contract as ``vaults`` (SPEC-302): given, it replaces
    #: the profile's external-server list entirely.
    upstreams: list[str] | None = None


class RenameSanitizationOut(BaseModel):
    """One ``tool_renames`` entry whose requested value fell outside the
    MCP tool-name charset and was sanitized (SPEC-305 acceptance criterion:
    "invalid names are sanitized with the warning shown")."""

    model_config = ConfigDict(extra="forbid")

    action: str
    requested: str
    applied: str


class GatewayVaultOut(BaseModel):
    """One vault's gateway identity, as the editor sees it."""

    model_config = ConfigDict(extra="forbid")

    key: str
    name: str
    purpose: str
    #: Base action name -> desired pre-namespace tool name, exactly as
    #: stored (not yet sanitized — see ``sanitized``).
    tool_renames: dict[str, str]
    #: This vault's mount namespace (``"<name>_memory"``), so the editor
    #: can show the composed tool name (``f"{namespace}_{action}"``)
    #: without re-deriving the composition rule itself.
    namespace: str
    #: Which ``tool_renames`` entries, if any, will be sanitized once the
    #: gateway actually builds this vault's tools — computed fresh on
    #: every read, so it is never stale relative to ``tool_renames``.
    sanitized: list[RenameSanitizationOut]


class UpdateGatewayVaultRequest(BaseModel):
    """``PATCH /api/gateway/vaults/{vault_key}`` — every field optional; an
    omitted one keeps its current value. ``tool_renames``, when given,
    *replaces* the whole mapping."""

    model_config = ConfigDict(extra="forbid")

    name: str | None = None
    purpose: str | None = None
    tool_renames: dict[str, str] | None = None


async def _introspect_tools(server: FastMCP) -> list[GatewayToolOut]:
    """Every tool ``server`` would mount, hidden ones included, with their
    live enabled state.

    Deliberately calls the base :meth:`~fastmcp.server.providers.base.
    Provider.list_tools` rather than ``server.list_tools()`` (this
    server's own override): the override already filters out anything a
    ``Visibility`` transform marked disabled — see
    ``fastmcp.server.transforms.visibility`` — which is exactly the
    information a per-tool visibility checkbox needs to *show*, not hide.
    The base method still applies the same provider-level transforms
    (namespacing, a profile's ``hidden_tools`` marks); it just skips the
    final "drop anything disabled" step.
    """
    tools = await Provider.list_tools(server)
    return [
        GatewayToolOut(name=t.name, description=t.description, hidden=not is_enabled(t))
        for t in tools
    ]


def _sanitize_renames(tool_renames: dict[str, str]) -> list[RenameSanitizationOut]:
    warnings: list[RenameSanitizationOut] = []
    for action, desired in tool_renames.items():
        result = sanitize_tool_name(desired)
        if result.changed:
            warnings.append(
                RenameSanitizationOut(action=action, requested=desired, applied=result.value)
            )
    return warnings


def _vault_out(vault: VaultMountConfig) -> GatewayVaultOut:
    return GatewayVaultOut(
        key=vault.key,
        name=vault.name,
        purpose=vault.purpose,
        tool_renames=dict(vault.tool_renames),
        namespace=vault.namespace,
        sanitized=_sanitize_renames(vault.tool_renames),
    )


async def _out(profile: ProfileConfig, dynamic_gateway: DynamicGateway) -> GatewayProfileOut:
    server = dynamic_gateway.profile_servers.get(profile.path)
    tool_count = 0
    if server is not None:
        tool_count = sum(1 for t in await _introspect_tools(server) if not t.hidden)
    return GatewayProfileOut(
        path=profile.path,
        label=profile.label,
        vaults=list(profile.vaults),
        stash=profile.stash,
        directory=profile.directory,
        messenger=profile.messenger,
        telegram=profile.telegram,
        hidden_tools=list(profile.hidden_tools),
        semantic_routing=profile.semantic_routing,
        tool_count=tool_count,
        upstreams=list(profile.upstreams),
        managed=profile.path in MODEL_SESSION_PROFILE_PATHS
        or dynamic_gateway.is_agent_profile(profile.path),
        generation=dynamic_gateway.generation_id(profile.path),
    )


logger = logging.getLogger(__name__)


def revoke_ended_connection(
    path: str,
    *,
    token_store: TokenStore | None,
    oauth_server: AuthorizationServer | None,
) -> None:
    """Revoke what was issued to the deleted connection at ``path`` (SPEC-705).

    Its access keys, its OAuth sign-ins and the codes not yet exchanged for
    one. Everything issued to it already counts for its generation only,
    which ended before this runs; revoking also stops an app from renewing
    a sign-in, and the key list stops showing keys nobody can use. A failure
    is logged, not raised: the hub runs this again for every ended
    connection at its next start.
    """
    if token_store is not None:
        try:
            token_store.revoke_profile(path)
        except OSError as exc:
            logger.warning("could not revoke the access keys of %r yet: %s", path, exc)
    if oauth_server is not None:
        try:
            audience = f"{oauth_server.resources.issuer}/{path}"
            oauth_server.store.revoke_audience(audience, now=int(time.time()))
            oauth_server.client_use.forget(audience=audience)
        except Exception as exc:  # noqa: BLE001 - sqlite3 errors are not OSErrors
            logger.warning("could not revoke the sign-ins of %r yet: %s", path, exc)


_T = define_messages(
    "gateway_api",
    {
        "en": {
            "disk_full": (
                "palaia could not save the change: the disk is full. Nothing was "
                "changed. Fix: free disk space, then try again."
            ),
            "not_saved": (
                "palaia could not save the change ({reason}). Nothing was "
                "changed. Fix: check that palaia's data folder is writable, then try again."
            ),
            "curator_managed": (
                "the curator's tool set is managed automatically from "
                "`curator:` settings, not through this API. Fix: edit "
                "config.yaml's `curator:` section, or add a vault through "
                "the wizard (it joins the curator's tool set on its own)."
            ),
            "no_profile": "there is no tool set at path {path!r}",
            "default_profile": (
                "the default tool set cannot be deleted — it is where "
                "clients connect when nothing else is configured. Fix: "
                "create another tool set and point clients at it instead."
            ),
        },
        "de": {
            "disk_full": (
                "palaia konnte die Änderung nicht speichern: Die Festplatte ist voll. Es "
                "wurde nichts geändert. Schaffe Platz auf der Festplatte und versuch es noch "
                "einmal."
            ),
            "not_saved": (
                "palaia konnte die Änderung nicht speichern ({reason}). Es wurde nichts "
                "geändert. Prüf, ob der Datenordner von palaia beschreibbar ist, und versuch "
                "es noch einmal."
            ),
            "curator_managed": (
                "Das Tool-Set des Kurators wird automatisch aus den Einstellungen unter `curator:` "
                "verwaltet, nicht über diese API. Ändere den Abschnitt `curator:` in der "
                "config.yaml oder füge ein Gedächtnis über den Assistenten hinzu (es kommt von "
                "selbst ins Tool-Set des Kurators)."
            ),
            "no_profile": "Es gibt kein Tool-Set mit dem Pfad {path!r}.",
            "default_profile": (
                "Das Standard-Tool-Set lässt sich nicht löschen — dort verbinden sich KI-Apps, "
                "wenn nichts anderes eingerichtet ist. Lege ein anderes Tool-Set an und richte "
                "die KI-Apps stattdessen darauf aus."
            ),
        },
        "es": {
            "disk_full": (
                "palaia no pudo guardar el cambio: el disco está lleno. No se cambió nada. "
                "Libera espacio en el disco y vuelve a intentarlo."
            ),
            "not_saved": (
                "palaia no pudo guardar el cambio ({reason}). No se cambió nada. Comprueba "
                "que la carpeta de datos de palaia tenga permiso de escritura y vuelve a "
                "intentarlo."
            ),
            "curator_managed": (
                "El conjunto de herramientas del curador se gestiona automáticamente desde "
                "los ajustes de `curator:`, no a través de esta API. Edita la sección "
                "`curator:` de config.yaml o añade una memoria con el asistente (se une sola "
                "al conjunto de herramientas del curador)."
            ),
            "no_profile": "No hay ningún conjunto de herramientas en la ruta {path!r}.",
            "default_profile": (
                "El conjunto de herramientas predeterminado no se puede eliminar: es donde "
                "se conectan las apps de IA cuando no hay nada más configurado. Crea otro "
                "conjunto de herramientas y apunta las apps de IA a él."
            ),
        },
        "fr": {
            "disk_full": (
                "palaia n'a pas pu enregistrer la modification : le disque est plein. Rien "
                "n'a été modifié. Libère de l'espace disque, puis réessaie."
            ),
            "not_saved": (
                "palaia n'a pas pu enregistrer la modification ({reason}). Rien n'a été "
                "modifié. Vérifie que le dossier de données de palaia est accessible en "
                "écriture, puis réessaie."
            ),
            "curator_managed": (
                "Le jeu d'outils du curateur est géré automatiquement à partir des réglages "
                "`curator:`, pas via cette API. Modifie la section `curator:` de config.yaml "
                "ou ajoute une mémoire avec l'assistant (elle rejoint toute seule le jeu "
                "d'outils du curateur)."
            ),
            "no_profile": "Aucun jeu d'outils au chemin {path!r}.",
            "default_profile": (
                "Le jeu d'outils par défaut ne peut pas être supprimé : c'est là que se "
                "connectent les apps d'IA quand rien d'autre n'est configuré. Crée un autre "
                "jeu d'outils et pointe les apps d'IA dessus."
            ),
        },
        "it": {
            "disk_full": (
                "palaia non è riuscito a salvare la modifica: il disco è pieno. Non è stato "
                "cambiato nulla. Libera spazio su disco, poi riprova."
            ),
            "not_saved": (
                "palaia non è riuscito a salvare la modifica ({reason}). Non è stato cambiato "
                "nulla. Controlla che la cartella dei dati di palaia sia scrivibile, poi "
                "riprova."
            ),
            "curator_managed": (
                "Il set di strumenti del curatore è gestito automaticamente dalle impostazioni "
                "`curator:`, non tramite questa API. Modifica la sezione `curator:` di "
                "config.yaml oppure aggiungi una memoria con la procedura guidata (si unisce "
                "da sola al set di strumenti del curatore)."
            ),
            "no_profile": "Nessun set di strumenti al percorso {path!r}.",
            "default_profile": (
                "Il set di strumenti predefinito non può essere eliminato: è dove si collegano "
                "le app di AI quando non è configurato altro. Crea un altro set di strumenti "
                "e punta le app di AI su quello."
            ),
        },
    },
)


def _not_saved(exc: OSError) -> HTTPException:
    """The answer for a change palaia could not write; nothing was changed."""
    if exc.errno in (errno.ENOSPC, errno.EDQUOT):
        return HTTPException(
            status_code=507,
            detail=_T("disk_full"),
        )
    return HTTPException(
        status_code=500,
        detail=_T("not_saved", reason=exc.strerror or exc),
    )


def build_gateway_profiles_router(
    dynamic_gateway: DynamicGateway,
    *,
    home: Path,
    config: HubConfig,
    event_bus: EventBus | None = None,
    oauth_server: AuthorizationServer | None = None,
    token_store: TokenStore | None = None,
) -> APIRouter:
    """Build the profile-editor router, bound to ``dynamic_gateway``.

    Args:
        dynamic_gateway: the live gateway every route reads from and
            applies to.
        home: the hub's home directory — where ``config.yaml`` lives.
        config: the live, running configuration. Only its
            ``gateway.vaults`` (per-vault identity overrides, untouched by
            any route here) and ``auth_enabled`` flag are read; ``mode`` is
            not consulted directly — :meth:`DynamicGateway.upsert_profile`
            already refuses an unauthenticated profile in cloud/open via
            :func:`palaia_hub.auth.policy.check_gateway_auth_policy`.
        event_bus: publishes ``gateway.profile.created/updated/deleted``
            when given (SPEC-301 deliverable #6). Omitted, edits still
            apply and persist, just silently.
        oauth_server: given, a brand-new profile also gets a JWT verifier
            pinned to its (freshly registered) audience — same as every
            profile built at startup gets one (see
            ``palaia_hub.serve.build_production_app``).
        token_store: given (and ``config.auth_enabled``), a brand-new
            profile also accepts SPEC-108 ``plt_`` tokens, alongside OAuth.
    """
    router = APIRouter(tags=["gateway"])
    path = config_file_path(home)
    # SPEC-707: a profile change writes config.yaml here, with its journal.
    dynamic_gateway.use_state_root(home)

    def _new_profile_auth(profile_path: str) -> AuthProvider | None:
        """The verifier a genuinely new profile should get, mirroring
        exactly how ``build_production_app`` builds one at startup —
        including firing ``client.connected`` on its first OAuth verify
        (issue #272), when there is a bus to publish it on."""
        providers = build_profile_auth(
            [profile_path],
            key=oauth_server.key if oauth_server is not None else None,
            resources=oauth_server.resources if oauth_server is not None else None,
            token_store=token_store if config.auth_enabled else None,
            on_oauth_verified=(
                oauth_client_connected_hook(event_bus, oauth_server.client_name)
                if event_bus is not None and oauth_server is not None
                else None
            ),
            on_oauth_used=oauth_server.client_use.note if oauth_server is not None else None,
        )
        return providers.get(profile_path)

    def _settings_for(gateway_config: GatewayConfig) -> GatewaySettings:
        # Built from the gateway shape a change produces (the live one for a
        # vault rename), not from the `config.gateway` snapshot captured when
        # this router was built — that snapshot never changes, but vault
        # identities do (SPEC-305 deliverable #1). One write path keeps a
        # vault-identity edit and a profile edit from clobbering each other's
        # config.yaml section.
        profiles = [
            p
            for p in gateway_config.profiles
            if p.path not in MODEL_SESSION_PROFILE_PATHS
            and not dynamic_gateway.is_agent_profile(p.path)
        ]
        return GatewaySettings(
            vaults=[
                GatewayVaultSettings(
                    key=v.key, name=v.name, purpose=v.purpose, tool_renames=dict(v.tool_renames)
                )
                for v in gateway_config.vaults
            ],
            profiles=[
                GatewayProfileSettings(
                    path=p.path,
                    label=p.label,
                    vaults=list(p.vaults),
                    stash=p.stash,
                    directory=p.directory,
                    messenger=p.messenger,
                    telegram=p.telegram,
                    hidden_tools=list(p.hidden_tools),
                    semantic_routing=p.semantic_routing,
                    upstreams=list(p.upstreams),
                )
                for p in profiles
            ],
            # SPEC-302: carried through from the gateway, not from `config` —
            # a profile edit must never blank out the external servers
            # someone connected since this process started.
            upstreams=list(gateway_config.upstreams),
        )

    def _persist() -> None:
        persist_gateway_settings(path, _settings_for(dynamic_gateway.config))

    def _stage(tx: Transaction, gateway_config: GatewayConfig) -> None:
        """config.yaml as one part of a profile change (SPEC-707)."""
        stage_gateway_settings(tx, path, _settings_for(gateway_config))

    def _publish(event: str, data: dict[str, object]) -> None:
        if event_bus is not None:
            publish_event(event_bus, event, origin="gateway", data=data)

    def _require_editable(profile_path: str) -> None:
        if profile_path in MODEL_SESSION_PROFILE_PATHS:
            raise HTTPException(
                status_code=400,
                detail=_T("curator_managed"),
            )
        if dynamic_gateway.is_agent_profile(profile_path):
            raise HTTPException(
                status_code=400,
                detail=(
                    f"the tool set {profile_path!r} belongs to a palaia agent and is managed "
                    "from the agent's tools (Agents, or palaia_agent_update). Fix: change "
                    "the agent, or choose another path."
                ),
            )

    @router.get("/api/gateway/profiles", response_model=list[GatewayProfileOut])
    async def list_profiles() -> list[GatewayProfileOut]:
        return [await _out(p, dynamic_gateway) for p in dynamic_gateway.config.profiles]

    @router.get("/api/gateway/profiles/{profile_path}/tools", response_model=list[GatewayToolOut])
    async def list_profile_tools(profile_path: str) -> list[GatewayToolOut]:
        """Every tool this profile's live surface would mount, hidden ones
        included — the editor's per-tool visibility checkboxes (SPEC-305
        deliverable #3). A ``semantic_routing`` profile answers with
        exactly its two router tools: that *is* its live surface."""
        server = dynamic_gateway.profile_servers.get(profile_path)
        if server is None:
            raise HTTPException(status_code=404, detail=_T("no_profile", path=profile_path))
        return await _introspect_tools(server)

    @router.post("/api/gateway/profiles", response_model=GatewayProfileOut)
    async def create_profile(body: CreateGatewayProfileRequest) -> GatewayProfileOut:
        _require_editable(body.path)
        try:
            ProfileConfig(
                path=body.path,
                label=body.label,
                vaults=body.vaults,
                stash=body.stash,
                directory=body.directory,
                messenger=body.messenger,
                telegram=body.telegram,
                hidden_tools=body.hidden_tools,
                semantic_routing=body.semantic_routing,
                upstreams=body.upstreams,
            )
        except ValidationError as exc:
            raise HTTPException(status_code=400, detail=str(exc)) from exc

        # SPEC-705/707: the existence check, the new generation, config.yaml,
        # the mount and the sign-in server are one change under one lock:
        # if any part cannot be made, none of them stays (#991).
        try:
            await dynamic_gateway.upsert_profile(
                body.path,
                body.vaults,
                label=body.label,
                stash=body.stash,
                directory=body.directory,
                messenger=body.messenger,
                telegram=body.telegram,
                hidden_tools=body.hidden_tools,
                semantic_routing=body.semantic_routing,
                upstreams=body.upstreams,
                auth=_new_profile_auth(body.path),  # type: ignore[arg-type]
                persist=_stage,
                create=True,
            )
        except (GatewayConfigError, AuthPolicyError) as exc:
            raise HTTPException(status_code=400, detail=str(exc)) from exc
        except (GenerationsLocked, StateError) as exc:
            raise HTTPException(status_code=503, detail=str(exc)) from exc
        except OSError as exc:
            raise _not_saved(exc) from exc
        result = next(p for p in dynamic_gateway.config.profiles if p.path == body.path)
        _publish(
            "gateway.profile.created",
            {"path": result.path, "vaults": list(result.vaults), "stash": result.stash},
        )
        return await _out(result, dynamic_gateway)

    @router.patch("/api/gateway/profiles/{profile_path}", response_model=GatewayProfileOut)
    async def update_profile(
        profile_path: str, body: UpdateGatewayProfileRequest
    ) -> GatewayProfileOut:
        _require_editable(profile_path)
        current = next((p for p in dynamic_gateway.config.profiles if p.path == profile_path), None)
        if current is None:
            raise HTTPException(status_code=404, detail=_T("no_profile", path=profile_path))
        label = body.label if "label" in body.model_fields_set else current.label
        vaults = body.vaults if body.vaults is not None else list(current.vaults)
        stash = body.stash if body.stash is not None else current.stash
        directory = body.directory if body.directory is not None else current.directory
        messenger = body.messenger if body.messenger is not None else current.messenger
        telegram = body.telegram if body.telegram is not None else current.telegram
        hidden_tools = (
            body.hidden_tools if body.hidden_tools is not None else list(current.hidden_tools)
        )
        semantic_routing = (
            body.semantic_routing if body.semantic_routing is not None else current.semantic_routing
        )
        upstreams = body.upstreams if body.upstreams is not None else list(current.upstreams)
        try:
            ProfileConfig(
                path=profile_path,
                label=label,
                vaults=vaults,
                stash=stash,
                directory=directory,
                messenger=messenger,
                telegram=telegram,
                hidden_tools=hidden_tools,
                semantic_routing=semantic_routing,
                upstreams=upstreams,
            )
        except ValidationError as exc:
            raise HTTPException(status_code=400, detail=str(exc)) from exc

        try:
            # `auth=None`: this path already has a verifier from creation
            # (or none, in locked mode) — an edit never changes that.
            await dynamic_gateway.upsert_profile(
                profile_path,
                vaults,
                label=label,
                stash=stash,
                directory=directory,
                messenger=messenger,
                telegram=telegram,
                hidden_tools=hidden_tools,
                semantic_routing=semantic_routing,
                upstreams=upstreams,
                auth=None,
                # #1002: config.yaml, the mount and the sign-in server's
                # rights change together, or not at all.
                persist=_stage,
            )
        except (GatewayConfigError, AuthPolicyError) as exc:
            raise HTTPException(status_code=400, detail=str(exc)) from exc
        except (GenerationsLocked, StateError) as exc:
            raise HTTPException(status_code=503, detail=str(exc)) from exc
        except OSError as exc:
            raise _not_saved(exc) from exc
        result = next(p for p in dynamic_gateway.config.profiles if p.path == profile_path)
        _publish(
            "gateway.profile.updated",
            {"path": result.path, "vaults": list(result.vaults), "stash": result.stash},
        )
        return await _out(result, dynamic_gateway)

    @router.delete("/api/gateway/profiles/{profile_path}", status_code=204)
    async def delete_profile(profile_path: str) -> None:
        _require_editable(profile_path)
        # SPEC-305 deliverable #5's guardrail, server-side (the UI hides the
        # control, but an API caller must hit the same wall): the default
        # profile is what every zero-config client connects to.
        if profile_path == DEFAULT_GATEWAY_PROFILE:
            raise HTTPException(
                status_code=400,
                detail=_T("default_profile"),
            )
        # SPEC-705/707 (#992): the generation ends and config.yaml loses the
        # profile in one change; cut off before its commit (an error, a
        # process end), the profile stays exactly as it was.
        try:
            await dynamic_gateway.remove_profile(profile_path, persist=_stage)
        except KeyError as exc:
            raise HTTPException(status_code=404, detail=str(exc)) from exc
        except StateError as exc:
            raise HTTPException(status_code=503, detail=str(exc)) from exc
        except OSError as exc:
            raise _not_saved(exc) from exc
        # Saved: what was issued for this connection and granted to it goes.
        dynamic_gateway.forget_profile_grants(profile_path)
        revoke_ended_connection(profile_path, token_store=token_store, oauth_server=oauth_server)
        _publish("gateway.profile.deleted", {"path": profile_path})

    @router.get("/api/gateway/vaults", response_model=list[GatewayVaultOut])
    async def list_vault_identities() -> list[GatewayVaultOut]:
        """Every vault's gateway identity (name/purpose/tool_renames), for
        the profile editor's inline-rename UI (SPEC-305 deliverable #1)."""
        return [_vault_out(v) for v in dynamic_gateway.config.vaults]

    @router.patch("/api/gateway/vaults/{vault_key}", response_model=GatewayVaultOut)
    async def update_vault_identity(
        vault_key: str, body: UpdateGatewayVaultRequest
    ) -> GatewayVaultOut:
        """Rename a vault's tools / change its display name or purpose,
        live and round-tripped to ``config.yaml`` (SPEC-305 deliverable #1,
        acceptance criterion "rename via UI round-trips to config.yaml and
        the live gateway"). Every profile that mounts this vault is
        rebuilt so the new names are reachable with no restart."""
        try:
            current = dynamic_gateway.config.vault(vault_key)
        except KeyError as exc:
            raise HTTPException(status_code=404, detail=str(exc)) from exc

        name = body.name if body.name is not None else current.name
        purpose = body.purpose if body.purpose is not None else current.purpose
        tool_renames = (
            body.tool_renames if body.tool_renames is not None else dict(current.tool_renames)
        )
        try:
            new_vault = VaultMountConfig(
                key=vault_key, name=name, purpose=purpose, tool_renames=tool_renames
            )
        except ValidationError as exc:
            raise HTTPException(status_code=400, detail=str(exc)) from exc

        try:
            await dynamic_gateway.update_vault_identity(new_vault)
        except GatewayConfigError as exc:
            raise HTTPException(status_code=404, detail=str(exc)) from exc

        _persist()
        result = dynamic_gateway.config.vault(vault_key)
        _publish(
            "gateway.vault.updated",
            {"key": result.key, "name": result.name, "tool_renames": dict(result.tool_renames)},
        )
        return _vault_out(result)

    return router


__all__ = [
    "CreateGatewayProfileRequest",
    "revoke_ended_connection",
    "GatewayProfileOut",
    "GatewayToolOut",
    "GatewayVaultOut",
    "RenameSanitizationOut",
    "UpdateGatewayProfileRequest",
    "UpdateGatewayVaultRequest",
    "build_gateway_profiles_router",
]
