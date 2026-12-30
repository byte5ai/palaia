"""ASGI app factory for the hub daemon.

One FastAPI app hosting the REST/dashboard API, the MCP gateway mount
point (SPEC-105, opt-in via the ``gateway`` parameter), the
``/api/auth/tokens`` token-management surface (SPEC-108, opt-in via the
``token_store`` parameter), and the ``/api/hooks`` webhook surface
(SPEC-201, opt-in via the ``hook_store`` parameter).
"""

from __future__ import annotations

import asyncio
import logging
import os
import time
from collections.abc import AsyncIterator, Awaitable, Callable, Mapping, Sequence
from contextlib import AsyncExitStack, asynccontextmanager
from pathlib import Path
from typing import Any, Literal

from fastapi import APIRouter, FastAPI, HTTPException, Request, Response
from fastmcp import FastMCP
from fastmcp.server.auth import AuthProvider

from . import __version__
from .admin import AdminToolkit
from .admin.api import build_admin_journal_router
from .admin_session import (
    AdminSessionMiddleware,
    build_admin_session_middleware_kwargs,
    sign_in_configured,
    sign_in_required,
    sign_in_url_for,
)
from .agent_rules.routes import build_agent_rules_device_router, build_agent_rules_router
from .agent_rules.service import AgentRulesService
from .agents import AgentService, build_agents_router
from .auth import TokenRecord, TokenStore, build_auth_router, check_gateway_auth_policy
from .auth.attribution import client_attribution
from .auth.policy import check_hub_mount_auth_policy
from .auth.usage import ClientUsageStore
from .automations import (
    AutomationDispatcher,
    AutomationOutbox,
    AutomationStore,
    build_automations_router,
)
from .automations.outbox import OUTBOX_RELATIVE_PATH as AUTOMATIONS_OUTBOX_RELATIVE_PATH
from .backup_api import build_backup_router
from .backup_schedule import BackupLedger, BackupScheduler
from .backup_targets import EVENT_ORIGIN as BACKUP_EVENT_ORIGIN
from .backup_targets import build_targets as build_backup_targets
from .client_skills_api import build_client_skills_router
from .config import HubConfig, config_file_path, load_config, palaia_home
from .consolidation.api import build_consolidation_router
from .consolidation.service import ConsolidationService
from .credentials.api import build_credentials_router
from .credentials.devices import DeviceDirectory, DeviceRef, HubDevices
from .credentials.engine import Refusal
from .credentials.http import DEVICE_HEADER, build_gateway_router, refusal_response
from .credentials.service import CredentialService
from .curator import CuratorScheduler
from .curator.wiring import CuratorWiring
from .dashboard_api import build_dashboard_router
from .devices.api import build_devices_routers
from .directory.service import DirectoryService
from .directory_api import build_directory_router
from .events import (
    EventBus,
    bridge_vault_events,
    build_events_router,
    publish_event,
    publish_from_hook,
    start_background_tasks,
    stop_background_tasks,
)
from .funnel import FunnelStore, wire_funnel_tracking
from .funnel_api import build_funnel_router
from .gateway import DynamicGateway, GatewayASGI, VaultService
from .gateway.api import build_gateway_profiles_router
from .gateway.apps.hub_status_app import HubStatusDeps, build_hub_status_server
from .gateway.apps.market_app import MarketAppDeps, build_market_server
from .gateway.apps.team_app import TeamAppDeps, build_team_server
from .gateway.directory_tools import build_directory_gateway
from .gateway.messenger_tools import build_messenger_gateway
from .gateway.mounts import mount_mcp
from .gateway.stash_tools import build_stash_gateway
from .gateway.wiring import EngineVaultService
from .hooks import OUTBOX_RELATIVE_PATH, HookDispatcher, HookOutbox, HookStore, build_hooks_router
from .i18n import LocaleMiddleware, Text, define_messages
from .import_api import build_import_router
from .importers.jobs import IMPORT_JOBS_RELATIVE_PATH, ImportJobManager
from .index import VaultIndex
from .logging import setup_logging
from .market import (
    InstallService,
    MarketService,
    build_market_install_router,
    build_market_router,
    wire_market_index_updates,
)
from .market.supervisor_client import control_dir_from_env
from .mcpb import build_mcpb_router
from .memory_services import MemoryServices, inbox_event_hook
from .memory_use import MemoryWatch, build_memory_use_router
from .messenger.service import MessengerService
from .messenger_api import build_messenger_router
from .modes import ADMIN_PREFIX, AuthRateLimitMiddleware, ModeAuditLog, build_modes_router
from .modes.cloud_entry import CloudEntryMiddleware
from .netroute.common import ROUTE_SECRETS
from .netroute.service import NetworkRouteRuntime
from .notices_api import build_notices_router
from .notifications import NotificationStore, build_notifications_router
from .oauth import (
    AuthorizationServer,
    build_oauth_router,
    build_owner_router,
    build_sign_ins_router,
)
from .oauth.login import SESSION_COOKIE
from .oauth.verifier import build_hub_auth
from .security import (
    NETWORKS_NAME,
    AddonNetworks,
    AddonOriginMiddleware,
    CookieNamesMiddleware,
    CrossSiteRequestGuard,
    SecurityHeadersMiddleware,
    WebSocketTickets,
    build_ws_ticket_router,
    configured_names,
)
from .setup_api import build_setup_router
from .startup import PROBLEM_PAGES as STARTUP_PROBLEM_PAGES
from .startup import PROBLEMS as STARTUP_PROBLEMS
from .stash.service import StashService
from .stash_api import build_stash_router
from .static import mount_dashboard
from .targets import TargetService, build_targets_router
from .telegram.dashboard_api import build_telegram_dashboard_router, relay_secret_names
from .telegram.runtime import TelegramRuntime
from .telegram.webhook import build_telegram_webhook_router
from .update_api import build_update_router
from .update_service import UpdateService
from .upstream.api import (
    SecretWriteGuard,
    build_secret_change_hook,
    build_secrets_router,
    build_upstreams_router,
)
from .upstream.models import UpstreamConfig
from .upstream.monitor import UpstreamHealthMonitor
from .upstream.oauth_api import build_upstream_oauth_router
from .upstream.references import server_secret_users
from .upstream.secrets import SecretStore
from .upstream.service import UpstreamService
from .vault import VaultNotFoundError, VaultRegistry, VaultWatcher
from .vault_remote import VaultRemotes
from .vault_remote_api import build_vault_remote_router

# Name of the env var that, when set to a positive number of seconds, adds a
# `/api/_test/slow` route that sleeps that long before responding. This
# exists solely so tests can exercise graceful-shutdown behavior (a slow
# request in flight when SIGTERM arrives) against a real server process; it
# never activates unless a test explicitly sets the env var.
_TEST_SLOW_ENDPOINT_ENV = "PALAIA_TEST_SLOW_ENDPOINT_SECONDS"
# Optional companion: a file path the slow route creates the moment its handler
# starts, so a test can wait for "request is in flight" instead of sleeping.
_TEST_SLOW_STARTED_FILE_ENV = "PALAIA_TEST_SLOW_ENDPOINT_STARTED_FILE"


def _secret_references(config: HubConfig) -> set[str]:
    """Every secret name an external server or a Telegram bot is configured
    with — what a vault push's old token must not be taken from (#986)."""
    names: set[str] = set()
    if config.gateway is not None:
        for upstream in config.gateway.upstreams:
            if upstream.auth is not None:
                names.add(upstream.auth.secret_name)
            names.update(upstream.env_secrets.values())
    if config.telegram is not None:
        for bot in config.telegram.bots:
            names.add(bot.token_secret)
            if bot.webhook_secret is not None:
                names.add(bot.webhook_secret)
    return names


_SECRET_USERS = define_messages(
    "secret_users",
    {
        "en": {
            "target": "agent target {name!r}",
            "server": "external server {name!r}",
            "bot": "Telegram bot {name!r}",
            "route": "the network route",
            "model": "the model's API key",
        },
        "de": {
            "target": "Agenten-Ziel {name!r}",
            "server": "externer Server {name!r}",
            "bot": "Telegram-Bot {name!r}",
            "route": "die Netzwerkroute",
            "model": "der API-Schlüssel des Modells",
        },
        "es": {
            "target": "destino de agente {name!r}",
            "server": "servidor externo {name!r}",
            "bot": "bot de Telegram {name!r}",
            "route": "la ruta de red",
            "model": "la clave de API del modelo",
        },
        "fr": {
            "target": "cible d'agent {name!r}",
            "server": "serveur externe {name!r}",
            "bot": "bot Telegram {name!r}",
            "route": "la route réseau",
            "model": "la clé d'API du modèle",
        },
        "it": {
            "target": "destinazione dell'agente {name!r}",
            "server": "server esterno {name!r}",
            "bot": "bot Telegram {name!r}",
            "route": "il percorso di rete",
            "model": "la chiave API del modello",
        },
    },
)


def _secret_users(
    name: str,
    *,
    target_service: TargetService | None,
    upstream_service: UpstreamService | None,
    dynamic_gateway: DynamicGateway | None,
    install_service: InstallService | None,
    telegram_runtime: TelegramRuntime | None,
    config_path: Path,
) -> list[str] | None:
    """Everything configured to read the secret ``name``, one line each,
    in the reader's language.

    What ``DELETE /api/secrets/<name>?only_unused=true`` checks, so a
    dashboard that tidies up an old key never removes one something else
    still sends: an agent target, an external server or add-on, a Telegram
    bot, the network route or a model provider's API key.

    External servers are looked up where the running hub has them and in
    the saved ``config.yaml`` (issue #1269): a change whose save failed
    leaves the file naming a secret the memory no longer does. ``None``
    while that file cannot be read: then nothing can show a secret unused.
    """
    from .aitools.model_settings import PROVIDER_NAMES, api_key_secret_name
    from .netroute.common import ROUTE_SECRETS

    users: list[str] = []
    if target_service is not None:
        for target in target_service.store.records():
            if name in target.secret_names():
                users.append(_SECRET_USERS("target", name=target.name))
    live: list[UpstreamConfig] = []
    if dynamic_gateway is not None:
        live.extend(dynamic_gateway.config.upstreams)
    if upstream_service is not None:
        live.extend(upstream_service.configs.values())
    referenced = server_secret_users(config_path, live)
    if referenced is None:
        return None
    servers: set[str] = set(referenced.get(name, ()))
    if install_service is not None:
        for record in install_service.installed_store.list():
            if name in record.secret_env.values():
                servers.add(record.upstream_key)
    users.extend(_SECRET_USERS("server", name=key) for key in sorted(servers))
    if telegram_runtime is not None:
        for bot in telegram_runtime.service.settings.bots:
            if name in (bot.token_secret, bot.webhook_secret):
                users.append(_SECRET_USERS("bot", name=bot.key))
    if name in ROUTE_SECRETS:
        users.append(_SECRET_USERS("route"))
    if name in {api_key_secret_name(provider) for provider in PROVIDER_NAMES}:
        users.append(_SECRET_USERS("model"))
    return users


_USERS = define_messages(
    "hands_work_to",
    {
        "en": {"automation": "automation {name}", "rule": "Telegram rule {bot}/{chat}"},
        "de": {"automation": "Automation {name}", "rule": "Telegram-Regel {bot}/{chat}"},
        "es": {"automation": "automatización {name}", "rule": "regla de Telegram {bot}/{chat}"},
        "fr": {"automation": "automatisation {name}", "rule": "règle Telegram {bot}/{chat}"},
        "it": {"automation": "automazione {name}", "rule": "regola di Telegram {bot}/{chat}"},
    },
)


def _hands_work_to(
    kind: Literal["target", "agent"],
    name: str,
    automation_store: AutomationStore | None,
    telegram_runtime: TelegramRuntime | None,
) -> list[str]:
    """Who hands work to the agent target (issue #1103) or the palaia agent
    (issue #1392) ``name``, one line each, in the reader's language."""
    users: list[str] = []
    if automation_store is not None:
        for automation in automation_store.list_info():
            action = automation.action
            used = (
                action.target
                if action.kind == "target"
                else action.agent
                if action.kind == "agent"
                else None
            )
            if action.kind == kind and used == name:
                users.append(_USERS("automation", name=automation.name))
    if telegram_runtime is not None:
        for route in telegram_runtime.service.routes.routes:
            destination = route.destination
            used_here = [destination.target] if kind == "target" else destination.agents or []
            if destination.kind == kind and name in used_here:
                users.append(_USERS("rule", bot=route.bot, chat=route.chat))
    return users


def create_app(
    config: HubConfig | None = None,
    *,
    gateway: GatewayASGI | None = None,
    dynamic_gateway: DynamicGateway | None = None,
    token_store: TokenStore | None = None,
    vault_services: Mapping[str, VaultService] | None = None,
    vault_registry: VaultRegistry | None = None,
    indexes: dict[str, VaultIndex] | None = None,
    vault_watchers: dict[str, VaultWatcher] | None = None,
    event_bus: EventBus | None = None,
    oauth_server: AuthorizationServer | None = None,
    hub_auth: AuthProvider | None = None,
    stash_service: StashService | None = None,
    directory_service: DirectoryService | None = None,
    messenger_service: MessengerService | None = None,
    market_service: MarketService | None = None,
    install_service: InstallService | None = None,
    hook_store: HookStore | None = None,
    hook_outbox: HookOutbox | None = None,
    curator: CuratorScheduler | None = None,
    automation_store: AutomationStore | None = None,
    automation_outbox: AutomationOutbox | None = None,
    notification_store: NotificationStore | None = None,
    import_jobs: ImportJobManager | None = None,
    client_usage: ClientUsageStore | None = None,
    curator_wiring: CuratorWiring | None = None,
    upstream_service: UpstreamService | None = None,
    upstream_monitor: UpstreamHealthMonitor | None = None,
    secret_store: SecretStore | None = None,
    telegram_runtime: TelegramRuntime | None = None,
    extra_routers: Sequence[APIRouter] = (),
    home: Path | None = None,
    admin_toolkit: AdminToolkit | None = None,
    update_service: UpdateService | None = None,
    credential_service: CredentialService | None = None,
    agent_rules_service: AgentRulesService | None = None,
    consolidation: ConsolidationService | None = None,
    memory_services: MemoryServices | None = None,
    agent_service: AgentService | None = None,
    target_service: TargetService | None = None,
    network_route: NetworkRouteRuntime | None = None,
    memory_watch: MemoryWatch | None = None,
) -> FastAPI:
    """Build the hub's ASGI app.

    Args:
        config: hub configuration; loaded via :func:`load_config` if omitted.
        home: the hub's home directory (``PALAIA_HOME``/platform data dir if
            omitted) — where ``config.yaml`` and the SPEC-205 mode-change
            audit log live. Passed through to
            :func:`palaia_hub.modes.build_modes_router`, which is always
            mounted (see below) since every hub has an operating mode.
        update_service: the update channel, check and update button
            (SPEC-501 amendment 2026-12-09), shared with the admin tools over
            MCP and exposed as ``app.state.update_service``. Omitted, one is
            built for ``home`` — without creating anything on disk; the
            production assembly (:func:`palaia_hub.serve.build_production_app`)
            builds it and creates the ``host/`` folder the host updater uses.
        credential_service: credentials and the credential gateway
            (SPEC-705, :class:`palaia_hub.credentials.CredentialService`).
            Given, mounts ``/api/credentials`` and ``/gateway/v1/config`` and
            ``/gateway/v1/forward``, and a grant change rebuilds the affected
            profiles of ``dynamic_gateway``. Omitted, the hub has neither.
        gateway: the MCP gateway (SPEC-105, ``palaia_hub.gateway.build_gateway``),
            mounted at its configured profile paths when given. Real wiring
            of vault services into a gateway happens in a later SPEC
            (SPEC-113); omitted, the hub runs with no MCP endpoint, same as
            before this parameter existed. Its lifespan MUST be attached to
            this app's lifespan (done below) or its mounted profile(s) hang
            on their first request — see ``gateway/build.py``'s docstring.
        token_store: the client-token store (SPEC-108); given, mounts the
            ``/api/auth/tokens`` REST surface (:func:`palaia_hub.auth.
            build_auth_router`). Omitted (the default), the hub runs with
            no token-management API at all, same as before this parameter
            existed — a caller that only needs the gateway's *enforcement*
            of tokens already-issued via the CLI does not need to pass one.

    Raises:
        palaia_hub.auth.AuthPolicyError: ``gateway`` is given, ``config.mode``
            is ``cloud``/``open``, and one or more of the gateway's mounted
            profiles has no auth attached (see ``auth/policy.py`` — this is
            the "hub refuses to start MCP endpoints without auth enabled"
            enforcement, checked against the gateway actually built rather
            than against config alone; :mod:`palaia_hub.config` already
            refuses the config-level version of this mistake earlier, at
            ``load_config()`` time).
        vault_services: the same ``{vault_key: VaultService}`` mapping passed
            to ``build_gateway`` (SPEC-107), used to back the
            ``/api/vaults/{vault_key}/inbox_status`` REST endpoint below.
            Independent of ``gateway`` on purpose: a caller can expose the
            REST endpoint without an MCP gateway mounted, and vice versa.
        vault_registry: the hub's vault registry (SPEC-102/SPEC-110). Given,
            mounts the wizard's "create a vault" endpoint and the memory
            explorer's list/read/search/history/graph endpoints
            (:mod:`palaia_hub.dashboard_api`), and backs ``inbox_status``
            above for any vault key known to the registry but absent from
            ``vault_services`` — so a vault created through the wizard at
            runtime is inbox-visible without also needing an entry in the
            (gateway-mounted-at-startup) ``vault_services`` mapping. Omitted
            (the default), the hub runs with no wizard/explorer REST surface
            at all, same as before this parameter existed. Also mounts
            ``/api/connect/mcpb`` (SPEC-306, :mod:`palaia_hub.mcpb`) — the
            Claude Desktop connect-page download, which needs it to know
            what scopes a minted token may carry.
        dynamic_gateway: the SPEC-210 dynamic gateway
            (:class:`palaia_hub.gateway.dynamic.DynamicGateway`), mounted
            once at ``/mcp`` when given — the production alternative to
            ``gateway`` for a caller (the CLI's ``serve`` command) that
            needs profiles rebuildable after startup, e.g. a vault the
            wizard creates at runtime. Its own ``start()``/``aclose()`` are
            driven from this app's lifespan below. Independent of
            ``gateway`` — a caller passes one or the other; nothing here
            stops both, but no production caller does.
        indexes: the SPEC-104 :class:`~palaia_hub.index.VaultIndex` open for
            each vault this hub serves, keyed the same as
            ``vault_services``. Backs ``GET
            /api/vaults/{vault_key}/index_status`` (mounted alongside the
            wizard/explorer router, so it also needs ``vault_registry``)
            and is closed, alongside ``dynamic_gateway``, from this app's
            lifespan. Omitted, the hub runs with no index-status endpoint,
            same as before this parameter existed.
        event_bus: the dashboard's live-state bus (SPEC-109). A caller that
            also wires SPEC-210's index-status live updates (a
            :class:`~palaia_hub.index.VaultIndex` built with
            ``on_backlog_drained=...`` publishing onto this same bus) must
            build the bus first and pass it in here, since a
            ``VaultIndex`` has to exist before ``create_app`` is called.
            Omitted (the default), this app builds its own — identical to
            this parameter never having existed.
        oauth_server: the OAuth 2.1 authorization server (SPEC-203). Given,
            mounts its discovery, ``/oauth/*`` and sign-in routes at the app
            root (:func:`palaia_hub.oauth.build_oauth_router`). Omitted (the
            default), the hub serves no OAuth endpoints at all, same as
            before this parameter existed — the resource *side* is
            independent of it (a profile's JWT verifier is wired into the
            gateway, not here), so a split deployment can verify tokens
            without hosting the endpoints that issue them.
        vault_watchers: one :class:`~palaia_hub.vault.VaultWatcher` per opened
            vault (issue #316), started once the gateway is up and stopped
            before the indexes close, both from this app's lifespan. The
            same (mutable) mapping is handed to the dashboard router, which
            adds a watcher for every vault the wizard creates at runtime.
            Omitted, edits made outside the hub reach the index only on the
            next restart — the pre-#316 behavior, kept for embedders that
            drive the index themselves.
        hub_auth: the one token verifier every hub-wide MCP mount shares
            (``/mcp/stash``, ``/mcp/directory``, ``/mcp/messenger``,
            ``/mcp/hub``, ``/mcp/market``, ``/mcp/team`` — issue #313), built
            by :func:`palaia_hub.oauth.verifier.build_hub_auth` from the
            same credentials the profiles accept. Omitted, it is derived
            here from ``oauth_server``/``token_store`` (minus the
            ``client.connected`` hook ``palaia_hub.serve`` wires in); only a
            hub with neither serves those mounts with no token check, which
            :func:`palaia_hub.auth.policy.check_hub_mount_auth_policy`
            refuses in ``cloud``/``open`` — the same rule the profiles are
            held to.
        stash_service: the hub's stash cache (SPEC-202). Given, mounts the
            stash tool family at ``/mcp/stash`` and the ``/api/stash`` REST
            mirror, and wires its ``stash.*`` events onto ``event_bus``.
            Omitted (the default), the hub runs with no stash surface at
            all, same as before this parameter existed.
        directory_service: the hub's session directory (SPEC-402). Given,
            mounts the ``directory_*`` tool family at ``/mcp/directory``
            and the ``/api/directory`` read-only REST mirror, and wires its
            ``session.*`` events onto ``event_bus``. Omitted (the
            default), the hub runs with no session directory surface at
            all, same as before this parameter existed.
        messenger_service: the hub's messenger (SPEC-403). Given, mounts
            the ``messenger_*`` tool family at ``/mcp/messenger`` and the
            ``/api/messenger`` REST mirror (read-only plus the two SPEC-405
            owner controls — sending as the owner, ending a conversation),
            and wires its ``message.*`` events onto this app's bus. Omitted
            (the default), the hub runs with no messenger surface at all —
            every ``messenger: true`` profile flag then mounts nothing,
            exactly like ``stash``/``directory`` ahead of their services.
            Given together with ``directory_service``, also mounts the
            session-monitor MCP App (SPEC-405 deliverable #3) at
            ``/mcp/team``.
        market_service: the marketplace read model (SPEC-303 — official
            registry + curated index + manual entries, merged). Given,
            mounts ``/api/market/*`` and wires its
            ``market.index.updated`` event onto ``event_bus``. Omitted
            (the default), the hub runs with no marketplace surface at
            all, same as before this parameter existed. Also mounts the
            marketplace MCP App at ``/mcp/market`` (SPEC-304 deliverable
            #5) — independent of ``install_service``: browsing needs only
            this.
        install_service: marketplace install/lifecycle flows (SPEC-304
            deliverables #1/#3/#4 —
            :class:`~palaia_hub.market.install.InstallService`). Given
            together with ``market_service`` and ``event_bus``, mounts the
            consent/install/installed-add-on REST surface under
            ``/api/market/*`` (alongside ``market_service``'s own read-only
            routes) and subscribes its update check onto
            ``market.index.updated``. Omitted (the default), the hub
            serves marketplace *browsing* (when ``market_service`` is
            given) but no install flow at all — the dashboard's install
            button then has nothing to call.
        hook_store: outbound-webhook configuration (SPEC-201). Given, mounts
            the ``/api/hooks`` REST surface and starts the delivery worker
            that turns every published event into a signed webhook POST for
            every matching, enabled hook. Omitted (the default), the hub
            publishes events on its bus same as always, just with no
            webhook consumer attached.
        curator: the SPEC-206 curator scheduler. Given, it is started with
            this app and stopped with it — the curator is a hook-driven
            automation living inside the hub, not a second daemon (MASTERPLAN
            §5.1). Omitted (the default), no curation ever runs from this
            process; ``palaia curator run`` still works on demand.
        curator_wiring: the same curator, as its whole
            :class:`~palaia_hub.curator.wiring.CuratorWiring` rather than
            just its scheduler (SPEC-301). Given, a vault created through
            the wizard also joins this curator's vault set live (see
            :meth:`~palaia_hub.curator.wiring.CuratorWiring.add_vault`,
            wired into :mod:`palaia_hub.dashboard_api`'s ``create_vault``).
            Omitted, a wizard-created vault stays off the curator until a
            restart, exactly as before this parameter existed.
        upstream_service: the external-server registry (SPEC-302). Given
            together with ``dynamic_gateway``, mounts
            ``/api/gateway/upstreams`` and every connection it holds
            (including a ``stdio`` upstream's child process) is closed by
            this app's own lifespan. Omitted, the hub serves no external
            servers at all, same as before this parameter existed.
        upstream_monitor: the periodic reachability probe for those servers
            (:class:`~palaia_hub.upstream.monitor.UpstreamHealthMonitor`).
            Started at the *end* of startup — deliberately after the gateway
            has mounted its profiles, so a hub whose external server is
            unreachable still starts instantly (SPEC-302 deliverable #4) —
            and stopped before the connections are reaped.
        secret_store: the encrypted credential store (SPEC-302). Given,
            mounts the write-only ``/api/secrets`` surface — independent of
            ``dynamic_gateway`` on purpose, so a credential can be entered
            before anything is connected — and is closed at shutdown.
        admin_toolkit: the admin tools (SPEC-703,
            :class:`palaia_hub.admin.AdminToolkit`). Given, its journal is
            served at ``GET /api/admin/journal``, its tools run against this
            app's routes and report each call as ``admin.action`` on the
            bus, and its journal is closed at shutdown.
        telegram_runtime: the Telegram connector (issue #411, wired by
            #439 — :class:`~palaia_hub.telegram.runtime.TelegramRuntime`).
            Given, its events go onto this app's bus (origin ``telegram``),
            ``POST /telegram/webhook/{bot}`` is mounted — outside ``/api/``,
            so not behind the admin session: Telegram's secret-token header
            is that route's credential — and its long-poll tasks run for
            this app's lifespan, started next to ``upstream_monitor`` and
            stopped *before* ``secret_store`` closes, so no poll reads a
            closed store. The ``telegram_*`` tools are not mounted here:
            they belong to profiles with ``telegram: true``, through
            ``dynamic_gateway``'s own ``telegram_service``. Given together
            with ``secret_store`` (as production always does), the
            dashboard's panel is mounted too: ``/api/telegram``, behind the
            admin session like the rest of ``/api/`` (see
            :mod:`palaia_hub.telegram.dashboard_api`), with its editor
            (issue #463) writing to ``config.yaml`` under ``home`` and a
            stored token waking the bot's poller through the
            ``/api/secrets`` change hook. Omitted (the default), the hub has
            no Telegram surface at all.
        memory_services: how the hub builds a memory's index and MCP service
            (issue #1284), shared with the memories opened before this app
            was built. Omitted, built here from the parameters above.
        consolidation: memory consolidation (SPEC-702): its schedule starts
            and stops with this app, its routes are mounted, the setup
            status reports memories nobody answered for, and the import's
            start asks for an answer. Omitted, none of that exists.
        extra_routers: further ``/api`` routers the caller built itself —
            SPEC-701's AI tools and model surface
            (:func:`palaia_hub.aitools.api.build_ai_tools_router`), which
            :mod:`palaia_hub.serve` assembles next to the curator it steers.
            Included before the dashboard mount, behind the same gate.
        hook_outbox: the durable delivery queue backing ``hook_store``.
            Defaults to :class:`~palaia_hub.hooks.HookOutbox` at its
            standard path under the hub's data directory when ``hook_store``
            is given and this is omitted; pass one explicitly in tests that
            need an isolated path.
        automation_store: the trigger -> condition -> action editor's
            configuration (SPEC-307). Given, mounts the ``/api/automations``
            REST surface and starts the delivery worker that turns every
            matching, enabled automation into a ``memory_write``/
            ``stash_set``/``notification`` action. The ``memory_write``
            action kind needs ``vault_registry`` and the ``stash_set`` kind
            needs ``stash_service`` — a delivery whose action kind has no
            backing service configured fails with a plain-language error
            rather than crashing the worker. Omitted (the default), the hub
            runs with no automations surface at all.
        automation_outbox: the durable delivery queue backing
            ``automation_store``. Defaults to
            :class:`~palaia_hub.automations.AutomationOutbox` at its
            standard path when ``automation_store`` is given and this is
            omitted.
        client_usage: per-client counts of memory lookups and saves (issue
            #524). Given, ``GET /api/auth/tokens/usage`` reports them and the
            store is closed with the app; the counting itself happens in the
            gateway the caller built with the same store.
        notification_store: the dashboard notification center (SPEC-307).
            Given, mounts ``/api/notifications`` and is what the
            ``notification`` automation action kind writes to. Independent
            of ``automation_store`` on purpose, same as ``stash_service``
            vs. ``hook_store`` — a caller can expose the bell without
            automations, though nothing else writes to it today.
        target_service: the agent targets (issue #1103): outside agents and
            services automations and Telegram rules hand work to. Given,
            mounts ``/api/targets``, backs the automations' ``target``
            action, and its ``target.*`` events go onto this app's bus.
        network_route: the network route (SPEC-709). Given, its background
            work (adopting add-ons' own route settings, applying the route,
            following the gateway's address) runs in this app's lifespan and
            a change of a route secret re-applies it. Its ``/api/network``
            router is passed in ``extra_routers``.
        memory_watch: the memory use of the server and the add-ons (issue
            #1350). Given, mounts ``/api/memory-use`` and reads it regularly
            in this app's lifespan.
        import_jobs: the hub's import jobs (issue #782). Omitted while a
            ``vault_registry`` is given, one is built under ``home``'s
            ``import-jobs/`` folder; it resumes interrupted imports from
            this app's lifespan and reports a finished one to
            ``notification_store``.
    """
    config = config or load_config()
    vault_services = vault_services or {}
    setup_logging(config)
    if gateway is not None:
        check_gateway_auth_policy(config.mode, gateway.profile_servers)

    start_time = time.monotonic()
    event_bus = event_bus or EventBus()

    def health_snapshot() -> dict[str, Any]:
        return {"status": "ok", "components": {"config": "ok"}}

    stash_gateway = None
    if stash_service is not None:

        def _publish_stash(action: str, data: dict[str, Any]) -> None:
            publish_event(event_bus, action, origin="stash", data=data)

        stash_service.publish = _publish_stash
        stash_gateway = build_stash_gateway(stash_service, auth=hub_auth)

    directory_gateway = None
    if directory_service is not None:

        def _publish_directory(action: str, data: dict[str, Any]) -> None:
            publish_event(event_bus, action, origin="directory", data=data)

        directory_service.publish = _publish_directory
        directory_gateway = build_directory_gateway(directory_service, auth=hub_auth)

    messenger_gateway = None
    if messenger_service is not None:

        def _publish_messenger(action: str, data: dict[str, Any]) -> None:
            publish_event(event_bus, action, origin="messenger", data=data)

        messenger_service.publish = _publish_messenger
        messenger_gateway = build_messenger_gateway(messenger_service, auth=hub_auth)

    if telegram_runtime is not None:

        def _publish_telegram(action: str, data: dict[str, Any]) -> None:
            publish_event(event_bus, action, origin="telegram", data=data)

        telegram_runtime.service.publish = _publish_telegram
        if target_service is not None:
            telegram_runtime.service.targets = target_service

    if market_service is not None:

        def _publish_market(action: str, data: dict[str, Any]) -> None:
            publish_event(event_bus, action, origin="market", data=data)

        market_service.publish = _publish_market

    # SPEC-208 deliverable #2: the hub_status MCP App, mounted at
    # `/mcp/hub` — hub-level (not per-vault, unlike the memory tool
    # family), same opt-in-on-vault_registry gating as the dashboard router
    # below, since there is nothing to report without one. Independent of
    # `gateway`/`dynamic_gateway`: this is its own standalone FastMCP
    # instance, not a profile of either.
    # Issue #313: see the `hub_auth` parameter — a caller that did not
    # build one gets the same recipe `palaia_hub.serve` uses, so a test or
    # embedding that passes only `token_store`/`oauth_server` still mounts
    # the hub-wide surfaces behind a verifier.
    if hub_auth is None:
        hub_auth = build_hub_auth(
            key=oauth_server.key if oauth_server is not None else None,
            resources=oauth_server.resources if oauth_server is not None else None,
            token_store=token_store if config.auth_enabled else None,
            on_oauth_used=oauth_server.client_use.note if oauth_server is not None else None,
        )

    hub_status_asgi_app = None
    if vault_registry is not None:
        hub_status_deps = HubStatusDeps(
            vault_registry=vault_registry,
            indexes=indexes,
            token_store=token_store,
            mode=config.mode,
            start_time=start_time,
        )
        hub_status_server = build_hub_status_server(hub_status_deps, auth=hub_auth)
        hub_status_asgi_app = hub_status_server.http_app(path="/")

    # SPEC-304 deliverable #5: the marketplace MCP App, mounted at
    # `/mcp/market` — hub-level, same standalone-FastMCP-instance shape as
    # hub_status above. Gated on `market_service` alone (not
    # `install_service`): browsing needs no install machinery at all.
    market_asgi_app = None
    if market_service is not None:
        market_app_deps = MarketAppDeps(
            market_service=market_service, dashboard_url=dashboard_link_base(config)
        )
        market_server = build_market_server(market_app_deps, auth=hub_auth)
        market_asgi_app = market_server.http_app(path="/")

    # SPEC-405 deliverable #3: the session-monitor MCP App, mounted at
    # `/mcp/team` — hub-level, same standalone-FastMCP-instance shape as
    # hub_status/market above. Gated on *both* directory_service and
    # messenger_service: there is nothing to monitor with only one of the
    # two (a directory with no messenger has no flows to show; a messenger
    # with no directory has no peers to address).
    team_asgi_app = None
    if directory_service is not None and messenger_service is not None:
        team_app_deps = TeamAppDeps(
            directory_service=directory_service,
            messenger_service=messenger_service,
            dashboard_url=dashboard_link_base(config),
        )
        team_server = build_team_server(team_app_deps, auth=hub_auth)
        team_asgi_app = team_server.http_app(path="/")

    # Issue #313: the hub-wide mounts are held to the same operating-mode
    # rule as the profiles (`check_gateway_auth_policy` above) — a hub in
    # cloud/open never serves one of them without a token verifier.
    hub_mount_servers: dict[str, FastMCP] = {}
    if stash_gateway is not None:
        hub_mount_servers["/mcp/stash"] = stash_gateway.server
    if directory_gateway is not None:
        hub_mount_servers["/mcp/directory"] = directory_gateway.server
    if messenger_gateway is not None:
        hub_mount_servers["/mcp/messenger"] = messenger_gateway.server
    if hub_status_asgi_app is not None:
        hub_mount_servers["/mcp/hub"] = hub_status_server
    if market_asgi_app is not None:
        hub_mount_servers["/mcp/market"] = market_server
    if team_asgi_app is not None:
        hub_mount_servers["/mcp/team"] = team_server
    check_hub_mount_auth_policy(config.mode, hub_mount_servers)

    # One lifespan runs BOTH concerns: the events background tasks (SPEC-109)
    # and, when a gateway is mounted, its session-manager lifespan (SPEC-105 —
    # skipping it hangs the mounted profiles on their first request). The
    # stash server's own lifespan (SPEC-202) is combined in the same way.
    # SPEC-201: unify the vault registry's internal change events onto the
    # public bus — one bus, three consumers (in-process, SSE, webhooks; see
    # palaia_hub.events.bridge's module docstring). Only possible when the
    # registry was itself built with a vault.events.EventBus (cli.serve()
    # does this; a caller that omits it — most tests — gets no bridge,
    # same as before this SPEC existed).
    unbridge_vault: Callable[[], None] | None = None
    if vault_registry is not None and vault_registry.bus is not None:
        unbridge_vault = bridge_vault_events(vault_registry.bus, event_bus)

    # SPEC-201: "client.connected" fires on a token's first successful
    # verify() this process. Wired regardless of whether a real MCP gateway
    # is mounted here (see PalaiaTokenVerifier — it calls store.verify()
    # from inside fastmcp's auth path), so it is ready the moment one is.
    if token_store is not None:

        def _on_verified(record: TokenRecord, is_first_use: bool) -> None:
            if not is_first_use:
                return
            publish_event(
                event_bus,
                "client.connected",
                origin="auth",
                data={
                    "token_id": record.id,
                    "client_name": record.name,
                    "profile": record.profile,
                },
            )

        token_store.on_verified = _on_verified

    # SPEC-201: outbound webhooks. The dispatcher subscribes to the bus as
    # an ordinary in-process consumer (deliverable #4's own API) — nothing
    # about the bus knows webhooks exist.
    dispatcher: HookDispatcher | None = None
    outbox: HookOutbox | None = None
    if hook_store is not None:
        outbox = hook_outbox or HookOutbox(_default_outbox_path())
        hook_notify = None
        if notification_store is not None:
            posted_to = notification_store

            def hook_notify(title: Text, body: Text) -> object:
                return posted_to.create(
                    title=title, body=body, source="automations", link="/automations?view=webhooks"
                )

        dispatcher = HookDispatcher(hook_store, outbox, notify=hook_notify)
        event_bus.on(dispatcher.on_event)

    # SPEC-307: the automations dispatcher, same "in-process bus consumer"
    # posture as the hooks dispatcher above — nothing about the bus knows
    # automations exist either.
    automation_dispatcher: AutomationDispatcher | None = None
    automation_outbox_: AutomationOutbox | None = None
    if automation_store is not None:
        automation_outbox_ = automation_outbox or AutomationOutbox(
            _default_automations_outbox_path()
        )

        def _emit_automation_event(event_name: str, data: dict[str, Any]) -> None:
            publish_event(event_bus, event_name, origin="automations", data=data)

        automation_dispatcher = AutomationDispatcher(
            automation_store,
            automation_outbox_,
            vault_registry=vault_registry,
            stash_service=stash_service,
            notification_store=notification_store,
            # Issue #1103: the automations' agent connections.
            targets=target_service,
            agents=agent_service,
            messenger=messenger_service,
            emit=_emit_automation_event,
            on_captured=inbox_event_hook(event_bus),
        )
        event_bus.on(automation_dispatcher.on_event)

    # Issue #1103: calls to agent targets report on the bus, never with the
    # content they carried.
    if target_service is not None:

        def _publish_target(action: str, data: dict[str, Any]) -> None:
            publish_event(event_bus, action, origin="targets", data=data)

        target_service.publish = _publish_target

    hub_home = home or palaia_home()
    if import_jobs is None and vault_registry is not None:
        import_registry = vault_registry

        def _import_notify(title: Text, body: Text, link: str) -> None:
            if notification_store is not None:
                notification_store.create(title=title, body=body, source="import", link=link)

        import_jobs = ImportJobManager(
            hub_home / IMPORT_JOBS_RELATIVE_PATH,
            import_registry.get,
            notify=_import_notify,
        )
    if update_service is None:
        update_service = UpdateService(config, home=hub_home)

    # Issue #297: the configured backup targets, and issue #438: the one
    # ledger every run from this hub goes through (the dashboard's run action
    # and the schedule alike — which is what keeps the two from writing the
    # same archive at once). Building either has no filesystem side effect:
    # a target creates nothing until it is run, and the ledger only reads
    # its status file. The scheduler exists only when
    # `backup.interval_hours` is set — off by default.
    def _publish_backup(action: str, data: dict[str, Any]) -> None:
        # A memory's push names that memory in the envelope too, so what
        # follows one memory never reaches a palaia agent of another (#1090).
        publish_from_hook(event_bus, action, data, origin=BACKUP_EVENT_ORIGIN)

    backup_ledger = BackupLedger(
        hub_home, build_backup_targets(config.backup), publish=_publish_backup
    )
    # Issue #438: vaults pushed to a git repository the owner names in the
    # dashboard. Needs the registry (what to push) and the secret store
    # (where the token lives); the schedule below pushes them on every pass.
    vault_remotes: VaultRemotes | None = None
    if vault_registry is not None and secret_store is not None:
        registry_for_remotes = vault_registry
        vault_remotes = VaultRemotes(
            hub_home,
            secret_store,
            lambda: {
                record.name: record.path.expanduser() for record in registry_for_remotes.records()
            },
            publish=_publish_backup,
            references=lambda: (
                _secret_references(config)
                | (target_service.store.secret_names() if target_service is not None else set())
            ),
        )
    backup_scheduler = (
        BackupScheduler(
            backup_ledger,
            interval_seconds=config.backup.interval_hours * 3600,
            vault_remotes=vault_remotes,
        )
        if config.backup.interval_hours is not None
        else None
    )

    # One lifespan runs every background concern: the events ticker
    # (SPEC-109), the webhook delivery worker (SPEC-201), and, when a
    # gateway is mounted, its session-manager lifespan (SPEC-105 —
    # skipping it hangs the mounted profiles on their first request).
    @asynccontextmanager
    async def lifespan(app_: FastAPI) -> AsyncIterator[None]:
        tasks = start_background_tasks(event_bus, health_snapshot=health_snapshot)
        if dynamic_gateway is not None:
            await dynamic_gateway.start()
        # Issue #316: external edits reach the index only while these run.
        if vault_watchers is not None:
            for watcher in list(vault_watchers.values()):
                await watcher.start()
        if dispatcher is not None:
            tasks.append(asyncio.create_task(dispatcher.run_forever()))
        if automation_dispatcher is not None:
            tasks.append(asyncio.create_task(automation_dispatcher.run_forever()))
        if curator is not None:
            await curator.start()
        if consolidation is not None:
            consolidation.start_schedule()
        # ADR-008: reconnect container add-ons where the supervisor says
        # they are now (a replaced hub is joined to their networks again).
        # Before the first probe pass (#1091): each container add-on is held
        # until its container was checked, so the monitor never asks one
        # that runs another version or other settings for its tools.
        if install_service is not None:
            install_service.start_reconcile()
        # SPEC-709: in the background, like the reconcile above; it applies
        # the network route and takes over add-ons' own former route
        # settings, each add-on under its key's lock.
        if network_route is not None:
            await network_route.start()
        # SPEC-302: the first external-server probe pass runs here, in the
        # background — after the gateway has already mounted every profile,
        # so a hub whose upstream is unreachable still starts instantly and
        # the profile picks the server up on the pass that finds it.
        if upstream_monitor is not None:
            await upstream_monitor.start()
        # Issue #439: the Telegram long-poll tasks, same "in the background,
        # after the gateway has mounted" posture as the probe above — a hub
        # whose Telegram is unreachable still starts instantly.
        if telegram_runtime is not None:
            await telegram_runtime.start()
        # SPEC-704: after the gateway, which mounts each agent's profile.
        if agent_service is not None:
            await agent_service.start()
        # Issue #438: last, so the first pass (itself delayed past start-up)
        # never competes with anything above for the event loop.
        if backup_scheduler is not None:
            await backup_scheduler.start()
        # Issue #782: imports the hub stopped in continue where they were.
        if import_jobs is not None:
            await import_jobs.start()
        # Issue #1350: the memory of the server and the add-ons.
        if memory_watch is not None:
            await memory_watch.start()
        publish_event(
            event_bus,
            "hub.started",
            origin="hub",
            data={"version": __version__, "mode": config.mode},
        )
        try:
            async with AsyncExitStack() as stack:
                if gateway is not None:
                    await stack.enter_async_context(gateway.lifespan(app_))
                if stash_gateway is not None:
                    await stack.enter_async_context(stash_gateway.lifespan(app_))
                if directory_gateway is not None:
                    await stack.enter_async_context(directory_gateway.lifespan(app_))
                if messenger_gateway is not None:
                    await stack.enter_async_context(messenger_gateway.lifespan(app_))
                if hub_status_asgi_app is not None:
                    await stack.enter_async_context(hub_status_asgi_app.lifespan(app_))
                if market_asgi_app is not None:
                    await stack.enter_async_context(market_asgi_app.lifespan(app_))
                if team_asgi_app is not None:
                    await stack.enter_async_context(team_asgi_app.lifespan(app_))
                yield
        finally:
            # First: a backup pass that begins while the hub shuts down is
            # pure waste. A run already in its worker thread finishes (or is
            # cut short by the exit) on its own — see backup_schedule's
            # module docstring for why that is safe.
            if backup_scheduler is not None:
                await backup_scheduler.aclose()
            # A running import stops between batches and resumes at the next start.
            if import_jobs is not None:
                await import_jobs.aclose()
            if memory_watch is not None:
                await memory_watch.aclose()
            await stop_background_tasks(tasks)
            # SPEC-704: no run outlives the gateway, the token store or the
            # Telegram connector it uses.
            if agent_service is not None:
                await agent_service.aclose()
                agent_service.journal.close()
            if curator is not None:
                await curator.aclose()
            if consolidation is not None:
                await consolidation.aclose()
            # Stop probing before the gateway goes away, then reap every
            # upstream connection — for a `stdio` upstream that is what
            # kills its child process (SPEC-302 acceptance: "process reaped
            # on hub shutdown").
            if network_route is not None:
                await network_route.aclose()
            if install_service is not None:
                await install_service.aclose()
            if upstream_monitor is not None:
                await upstream_monitor.aclose()
            # Before the secret store closes: every poll reads its bot's
            # token from it, and a poll still running past that point would
            # only turn shutdown into a burst of errors.
            if telegram_runtime is not None:
                await telegram_runtime.aclose()
            if upstream_service is not None:
                await upstream_service.aclose()
            # Before the secret store closes too: the gateway reads a
            # credential's value from it for each request.
            if credential_service is not None:
                await credential_service.aclose()
            # Issue #1103: calls in flight read their secrets per call.
            if target_service is not None:
                await target_service.aclose()
                target_service.ledger.close()
            if secret_store is not None:
                secret_store.close()
            if client_usage is not None:
                client_usage.close()
            if admin_toolkit is not None:
                admin_toolkit.close()
            if dynamic_gateway is not None:
                await dynamic_gateway.aclose()
            # Watchers before indexes: a batch landing during shutdown must
            # find its index still open, not a closed connection.
            if vault_watchers is not None:
                for watcher in list(vault_watchers.values()):
                    await watcher.stop()
            if indexes is not None:
                for index in indexes.values():
                    await index.close()
            if dispatcher is not None:
                await dispatcher.aclose()
            if unbridge_vault is not None:
                unbridge_vault()

    app = FastAPI(title="palaia", version=__version__, lifespan=lifespan)
    app.state.config = config
    app.state.start_time = start_time
    app.state.event_bus = event_bus
    app.state.backup_scheduler = backup_scheduler
    app.state.backup_ledger = backup_ledger

    # SPEC-504: local-only first-run funnel instrumentation (MASTERPLAN
    # §13's time-to-first-memory metric, §10's "no data leaves the host"
    # principle — see palaia_hub.funnel's module docstring for the privacy
    # contract). Always wired, the same "every hub has one" posture as
    # ModeAuditLog below: a plain in-process bus consumer, nothing about
    # the bus or the events it reacts to knows the funnel exists.
    funnel_store = FunnelStore(hub_home)
    wire_funnel_tracking(event_bus, funnel_store)
    # Middleware order matters here and is the whole point of this block.
    # Starlette builds the stack so that the LAST `add_middleware` call is
    # the OUTERMOST layer, so these are added innermost-first:
    #
    #   security headers  <- outermost, sees every response including 401s
    #     add-on origin
    #       cloud entry
    #         failed-attempt limiter
    #           admin session gate
    #             cross-site guard
    #               the app's own routes          <- innermost
    #
    # Issue #587: the cross-site guard refuses every change under `/api/*`
    # that another site's page could send through the owner's browser, in
    # every mode — it is the one protection where no gate runs (`locked`
    # without dashboard sign-in). Inside the gate, so a caller with no
    # session still gets the gate's 401 and its sign-in link first.
    #
    # SPEC-401 originally had the gate outermost, reasoning that an
    # unauthenticated caller should be turned away before any other
    # middleware does work for it. SPEC-502 reverses that pair on purpose:
    # with the gate outside, its 401/403s never reached the limiter and
    # session-cookie guessing was unthrottled (SPEC-401's own note, and
    # `modes.rate_limit`'s docstring). The work the limiter does first is a
    # dictionary lookup and a list trim.
    #
    # SPEC-401: the admin session gate (see `admin_session.sign_in_required`
    # for the per-mode policy, and the middleware itself for the "only once
    # an account exists" half). Without an authorization server it is
    # mounted only if a way in is configured all the same — the owner
    # cannot sign in then, so it refuses every admin call instead of
    # leaving them open. With no way in configured at all, enforcing would
    # lock the operator out with nothing to unlock it.
    admin_session_enforced = sign_in_required(config) and (
        oauth_server is not None or sign_in_configured(config, hub_home)
    )
    # Issue #493: every WebSocket under `/api/*` opens only with a one-time
    # ticket from `POST /api/ws-tickets`, spent by the cross-site guard.
    ws_tickets = WebSocketTickets()
    app.add_middleware(CrossSiteRequestGuard, tickets=ws_tickets, names=configured_names(config))
    if admin_session_enforced:
        app.add_middleware(
            AdminSessionMiddleware,
            **build_admin_session_middleware_kwargs(oauth_server, config),
        )
    if config.mode in ("cloud", "open"):
        # SPEC-205 deliverable #4: these endpoints become reachable off the
        # operator's own network in these two modes — 'locked' has no such
        # surface to throttle, so this middleware never exists there.
        # SPEC-502: `admin_prefix` is passed only when the gate above is
        # actually mounted — with no gate there are no 401s from it to
        # count, and throttling on a route's own 403 would be a different
        # (unasked-for) policy.
        app.add_middleware(
            AuthRateLimitMiddleware,
            admin_prefix=ADMIN_PREFIX if admin_session_enforced else None,
        )
    # Issues #566/#567: requests through the cloud entry (the tunnel's door)
    # reach only the AI-connection routes, and nothing at all until cloud
    # access is on. Outside the limiter and the gate: a refused cloud request
    # needs neither.
    app.add_middleware(CloudEntryMiddleware, mode=config.mode)
    # Issue #1450: nothing that runs on an add-on network opens the hub, on
    # either door and in every mode.
    app.add_middleware(
        AddonOriginMiddleware, networks=AddonNetworks(control_dir_from_env() / NETWORKS_NAME)
    )
    # SPEC-502 deliverable #2: the browser-hardening headers, outermost so
    # they are on every response — including the ones the two middlewares
    # above generate themselves, which are exactly the responses an attacker
    # sees most of.
    app.add_middleware(SecurityHeadersMiddleware)
    # Issue 718: every request is served in the language it asks for, so
    # the texts the middlewares above write follow it too. Outermost.
    app.add_middleware(LocaleMiddleware)
    # Outermost: every middleware and route knows one name per cookie.
    app.add_middleware(CookieNamesMiddleware)
    # Every MCP surface is an `McpMount` (issue #705): `/mcp/<name>` answers
    # exactly like `/mcp/<name>/`, with no redirect a client might not follow.
    if gateway is not None:
        for path, mounted_app in gateway.mounts.items():
            mount_mcp(app, path, mounted_app)
    # The stash and hub_status mounts are registered before the
    # DynamicGateway's "/mcp" catch-all: Starlette matches mounts in
    # registration order, so the more specific paths must come first or the
    # gateway would shadow them.
    if stash_gateway is not None:
        mount_mcp(app, "/mcp/stash", stash_gateway.app)
    if directory_gateway is not None:
        mount_mcp(app, "/mcp/directory", directory_gateway.app)
    if messenger_gateway is not None:
        mount_mcp(app, "/mcp/messenger", messenger_gateway.app)
    if hub_status_asgi_app is not None:
        mount_mcp(app, "/mcp/hub", hub_status_asgi_app)
    if market_asgi_app is not None:
        mount_mcp(app, "/mcp/market", market_asgi_app)
    if team_asgi_app is not None:
        mount_mcp(app, "/mcp/team", team_asgi_app)
    if dynamic_gateway is not None:
        # One mount, forever: DynamicGateway owns everything below "/mcp"
        # and rebuilds its own internal routing as profiles come and go
        # (see that class's docstring) — Starlette's own route list here
        # never changes after this line.
        mount_mcp(app, "/mcp", dynamic_gateway.asgi_app)

    @app.get("/api/health")
    async def health() -> dict[str, Any]:
        """Liveness + component readiness. No dependencies in this SPEC."""
        return health_snapshot()

    @app.get("/api/info")
    async def info() -> dict[str, Any]:
        """Version, operating mode, uptime, and how the owner signs in.

        ``sign_in`` is non-secret (no client id, no allow-list) and is what
        the dashboard's settings section (SPEC-204 deliverable #4) reads to
        show "Sign in with GitHub" / a configured provider's name / the
        local password, in plain language. SPEC-401 adds two equally
        non-secret fields to it: whether signing in is *required* on this
        hub, and where the one door is — which is what lets the dashboard
        show a sign-in prompt (and a sign-out button) without first making a
        call that fails.
        """
        sign_in: dict[str, str | bool | None]
        if oauth_server is not None and oauth_server.idp_configured:
            sign_in = {"method": "idp", "provider_name": oauth_server.idp_display_name}
        elif oauth_server is not None:
            sign_in = {"method": "password", "provider_name": None}
        else:
            sign_in = {"method": "none", "provider_name": None}
        sign_in["required"] = admin_session_enforced
        sign_in["sign_in_url"] = sign_in_url_for(oauth_server) if oauth_server is not None else None
        return {
            "version": __version__,
            "mode": config.mode,
            "channel": config.channel,
            "uptime_seconds": round(time.monotonic() - start_time, 3),
            "sign_in": sign_in,
        }

    # SPEC-501 deliverable #3/#5 and the amendment of 2026-12-09: mounted
    # unconditionally, like /api/health and /api/info above — every hub has
    # an update channel and a deployment, even a fresh checkout that has
    # never touched config.yaml.
    app.state.update_service = update_service
    app.include_router(build_update_router(update_service))

    # SPEC-107: inbox visibility outside the MCP surface (deliverable #3).
    @app.get("/api/vaults/{vault_key}/inbox_status")
    async def inbox_status(vault_key: str) -> dict[str, Any]:
        service = vault_services.get(vault_key)
        if service is None and vault_registry is not None:
            try:
                service = EngineVaultService(await vault_registry.get(vault_key))
            except VaultNotFoundError:
                service = None
        if service is None:
            raise HTTPException(
                status_code=404,
                detail=f"no vault {vault_key!r} configured with a backing service",
            )
        status = await service.inbox_status()
        return status.model_dump()

    # SPEC-109: the dashboard's live-state layer (health + vault-change
    # events) and, once `npm run build` has produced one, the static
    # dashboard build itself. The dashboard mount goes last so it never
    # shadows an /api/* route (see static.mount_dashboard).
    app.include_router(build_events_router(event_bus, health_snapshot=health_snapshot))
    app.include_router(build_ws_ticket_router(ws_tickets))

    # SPEC-205: always mounted, like /api/health and /api/info — every hub
    # has an operating mode, so this needs no opt-in parameter. `hub_home`
    # is only ever used lazily, inside request handlers (config.yaml is
    # read/patched per-request, never at app-build time) — mounting this
    # router has no filesystem side effect by itself.
    app.include_router(
        build_modes_router(
            config,
            home=hub_home,
            event_bus=event_bus,
            audit_log=ModeAuditLog(hub_home),
            oauth_store=oauth_server.store if oauth_server is not None else None,
        )
    )

    # SPEC-504: always mounted, same posture as the modes router above — a
    # hub has a funnel store from its first boot, whether or not a vault
    # exists yet.
    app.include_router(build_funnel_router(funnel_store))

    # Issue #1201: the Overview's one-time notices stay dismissed on this
    # hub, whichever browser signs in.
    app.include_router(build_notices_router(hub_home))

    # Issues #559/#561: where first-run setup stands, from the hub's real
    # state, and the restart the browser can trigger to apply a change.
    def _vault_keys() -> list[str]:
        registry = vault_registry if vault_registry is not None else VaultRegistry(hub_home)
        return sorted(registry.names())

    app.include_router(
        build_setup_router(
            config,
            home=hub_home,
            vault_keys=_vault_keys,
            oauth_server=oauth_server,
            funnel_store=funnel_store,
            event_bus=event_bus,
            problems=STARTUP_PROBLEMS,
            problem_pages=STARTUP_PROBLEM_PAGES,
            consolidation_unanswered=(
                consolidation.unanswered if consolidation is not None else None
            ),
        )
    )

    # SPEC-604: always mounted, same posture as the two routers just above —
    # every hub has a home directory to archive from its first boot. Issue
    # #317: each route asks per request whether the admin session gate
    # (added above) admitted a signed-in owner, and refuses outright
    # otherwise, because the archive is key material, not "the vault" the
    # locked-mode LAN posture was written for (SPEC-705: that includes the
    # first-start window, in which the gate lets every caller through).
    # Issue #297: the same router carries the configured backup targets —
    # run through the ledger built above, next to the lifespan that starts
    # the schedule (issue #438).
    app.include_router(
        build_backup_router(
            home=hub_home,
            publish=_publish_backup,
            ledger=backup_ledger,
            scheduler=backup_scheduler,
        )
    )
    if vault_remotes is not None:
        # Issue #438, SPEC-705 B1: a signed-in owner per request, like the
        # backup router above — never the start-time `admin_session_enforced`,
        # which is true in the first-start window too.
        app.include_router(build_vault_remote_router(vault_remotes))

    if token_store is not None:
        app.include_router(
            build_auth_router(token_store, dynamic_gateway=dynamic_gateway, usage=client_usage)
        )

    # SPEC-203: the OAuth surface goes at the app root (RFC 8414/9728 fix the
    # `.well-known` paths there) and before the dashboard mount, which claims
    # "/" last.
    if oauth_server is None:
        # Issue #561: the account can be created before the sign-in server
        # runs, straight into the store it reads once it is switched on.
        app.include_router(
            build_owner_router(None, home=hub_home, session_ttl=config.oauth.session_ttl)
        )
    if oauth_server is not None:
        app.include_router(build_oauth_router(oauth_server))
        # Issue #342: the wizard's owner-account step. Creates the one owner
        # while none exists (then 409), signs that browser in.
        app.include_router(build_owner_router(oauth_server))
        # Issue #703: which apps are signed in, for the connect panel's
        # "Waiting for … → Connected" on the browser sign-in path.
        app.include_router(build_sign_ins_router(oauth_server))

        @app.get("/api/session")
        async def session(request: Request) -> dict[str, Any]:
            """Who is signed in on this browser (SPEC-401 deliverable #6).

            Deliberately *not* on the sign-in-free allowlist: with the gate
            active this route answers 401 like every other admin route, and
            the dashboard's own API client turns that one 401 into the
            redirect to the sign-in page. With the gate off it answers
            ``signed_in: false`` instead of failing, so a private LAN hub's
            shell simply shows no sign-out button.
            """
            assert oauth_server is not None  # narrowing for mypy inside the closure
            username = await asyncio.to_thread(
                oauth_server.current_user, request.cookies.get(SESSION_COOKIE)
            )
            return {
                "signed_in": username is not None,
                "username": username,
                "required": admin_session_enforced,
                "sign_in_url": sign_in_url_for(oauth_server),
                "session_ttl_seconds": config.oauth.session_ttl,
            }

    if vault_registry is not None:
        app.include_router(
            build_dashboard_router(
                vault_registry,
                indexes=indexes,
                watchers=vault_watchers,
                dynamic_gateway=dynamic_gateway,
                curator=curator_wiring,
                event_bus=event_bus,
                memories=memory_services
                or MemoryServices(
                    event_bus=event_bus,
                    attribution=client_attribution(token_store),
                    similar_note_threshold=config.nudges.effective_similar_note_threshold,
                    import_jobs=import_jobs,
                    consolidation=consolidation,
                ),
                consolidation=consolidation,
                vault_remotes=vault_remotes,
            )
        )
        # Issue #739, #782: the dashboard's import, as resumable jobs.
        if import_jobs is not None:
            app.include_router(
                build_import_router(
                    import_jobs, consolidation=consolidation, upstreams=upstream_service
                )
            )

    # SPEC-702: memory consolidation — settings, run now, journal, undo.
    if consolidation is not None:
        app.include_router(build_consolidation_router(consolidation))

    # SPEC-301 deliverable #2: the runtime profile-editor REST surface.
    # Needs a live gateway to apply an edit to and `home` to persist it to
    # `config.yaml` — the same opt-in-on-`dynamic_gateway` gate the
    # dashboard router above uses, since there is nothing to edit without
    # one.
    if dynamic_gateway is not None:
        app.include_router(
            build_gateway_profiles_router(
                dynamic_gateway,
                home=hub_home,
                config=config,
                event_bus=event_bus,
                oauth_server=oauth_server,
                token_store=token_store,
            )
        )
    # SPEC-302: external MCP servers, and the write-only secret store their
    # credentials live in. The upstream surface needs a live gateway to
    # mount onto (same gate as the profile editor above); the secret surface
    # only needs the store, so a credential can be entered before anything
    # is connected.
    if secret_store is not None:
        app.include_router(
            build_secrets_router(
                secret_store,
                on_secret_changed=_secret_change_hook(
                    build_secret_change_hook(upstream_service, dynamic_gateway)
                    if upstream_service is not None and dynamic_gateway is not None
                    else None,
                    telegram_runtime,
                    network_route,
                ),
                # Issue #1103: only the owner creates or changes an agent
                # target, so only the owner changes a secret one names; the
                # network settings make the same check (#1269).
                guard=build_secret_write_guard(
                    secret_store, telegram_runtime=telegram_runtime, target_service=target_service
                ),
                # SPEC-709: the route credentials are stored together with
                # the route settings they belong to.
                route_credentials=network_route.service if network_route is not None else None,
                route_credential_names=ROUTE_SECRETS,
                secret_users=lambda name: _secret_users(
                    name,
                    target_service=target_service,
                    upstream_service=upstream_service,
                    dynamic_gateway=dynamic_gateway,
                    install_service=install_service,
                    telegram_runtime=telegram_runtime,
                    config_path=config_file_path(hub_home),
                ),
            )
        )
    if dynamic_gateway is not None and upstream_service is not None:
        app.include_router(
            build_upstreams_router(
                dynamic_gateway,
                upstream_service,
                home=hub_home,
                config=config,
                event_bus=event_bus,
            )
        )
        # SPEC-706: signing in to outside servers that ask for it.
        if upstream_service.oauth is not None:
            app.include_router(
                build_upstream_oauth_router(
                    upstream_service.oauth,
                    upstream_service,
                    refresh=dynamic_gateway.refresh_upstreams,
                )
            )
    # Issue #1074: each client skill as the ZIP Claude's skill upload takes.
    app.include_router(build_client_skills_router())
    # SPEC-306: the Claude Desktop connect-page "Download bundle" button.
    # Mounted whenever there is a vault registry to compute scopes from,
    # same gating as the dashboard router above — the route itself answers
    # 501 if neither auth path (token_store, oauth_server) is configured,
    # rather than 404ing as if the feature did not exist.
    if vault_registry is not None:
        app.include_router(
            build_mcpb_router(
                vault_registry=vault_registry,
                token_store=token_store,
                oauth_server=oauth_server,
                home=hub_home,
                public_url=connect_address_base(config),
                known_profiles=(
                    (lambda: [p.path for p in dynamic_gateway.config.profiles])
                    if dynamic_gateway is not None
                    else None
                ),
            )
        )

    if stash_service is not None:
        app.include_router(build_stash_router(stash_service))
    if directory_service is not None:
        app.include_router(build_directory_router(directory_service))
    if messenger_service is not None:
        app.include_router(build_messenger_router(messenger_service))
    # Issue #735: registry ids contain `/` (`ac.compare/air-conditioners`),
    # so the entry routes take the id as a path. The install router's
    # `/entry/{id}/plan|consent|install` must therefore be matched before
    # the read router's catch-all `/entry/{id}`.
    if memory_watch is not None:
        app.include_router(build_memory_use_router(memory_watch))
    if install_service is not None:
        app.include_router(build_market_install_router(install_service))
        # SPEC-304 deliverable #4: recompute every installed container's
        # update status whenever the curated index refreshes, and publish
        # `addon.update_available` for whichever just turned stale.
        wire_market_index_updates(event_bus, install_service)
    if market_service is not None:
        app.include_router(build_market_router(market_service))
    if hook_store is not None:
        assert outbox is not None  # built above, together with hook_store's dispatcher
        app.include_router(build_hooks_router(hook_store, outbox))
    if notification_store is not None:
        app.include_router(build_notifications_router(notification_store))
    if automation_store is not None:
        assert automation_outbox_ is not None  # built above, with automation_store's dispatcher
        assert automation_dispatcher is not None
        app.include_router(
            build_automations_router(automation_store, automation_outbox_, automation_dispatcher)
        )
    if target_service is not None:
        app.include_router(
            build_targets_router(
                target_service,
                users_of=lambda name: _hands_work_to(
                    "target", name, automation_store, telegram_runtime
                ),
            )
        )

    # Issue #439: Telegram's webhook deliveries. Outside `/api/` on purpose —
    # Telegram carries no browser session; the secret-token header checked
    # inside the route is this surface's credential (see
    # `palaia_hub.telegram.webhook`). Before the dashboard mount, like every
    # backend route, and `telegram` is one of the prefixes the SPA fallback
    # never answers for (`palaia_hub.static`).
    if telegram_runtime is not None:
        app.include_router(build_telegram_webhook_router(telegram_runtime.service))
        # The panel's `/api/telegram` (issue #439). It needs the store only
        # to say whether a token is there; without one it could only guess.
        # Its editor (issue #463) writes to this hub's config.yaml and
        # applies each change to the running connector.
        if secret_store is not None:

            def _publish_telegram_config(action: str, data: dict[str, Any]) -> None:
                publish_event(event_bus, action, origin="telegram", data=data)

            app.include_router(
                build_telegram_dashboard_router(
                    telegram_runtime,
                    secret_store,
                    config_path=config_file_path(hub_home),
                    publish=_publish_telegram_config,
                )
            )

    # SPEC-705: credentials — the dashboard's write-only surface under
    # `/api/credentials` (only for a signed-in owner, in every mode: its
    # router requires the session the admin gate resolved)
    # and the devices' gateway under `/gateway/v1` (authenticated by the
    # device key, admitted by the cloud entry). A grant change rebuilds the
    # profiles whose credential tools come or go.
    if credential_service is not None:
        app.include_router(build_credentials_router(credential_service))
        app.include_router(
            build_gateway_router(credential_service, mark_failures=config.mode in ("cloud", "open"))
        )
        if dynamic_gateway is not None:
            credential_service.on_profiles_changed = dynamic_gateway.rebuild_profiles
            credential_service.profile_verified = dynamic_gateway.verifies
            credential_service.profile_generation = dynamic_gateway.generation_id
            try:
                credential_service.adopt_legacy_grants(dynamic_gateway.generation)
            except Exception:  # noqa: BLE001 - grants stay as they are; logged
                logging.getLogger(__name__).exception(
                    "could not take over credential grants from before generations"
                )

    # SPEC-705: device sign-in, the installers and the Devices screen.
    # Always mounted, like the modes router: the registry file is opened
    # only on the first request that needs it. The sign-in's failure marker
    # is set only where the SPEC-205 limiter is mounted to remove it.
    # A signed-out device's grants go with it (SPEC-705).
    for router in build_devices_routers(
        config,
        hub_home,
        event_bus=event_bus,
        mark_failures=config.mode in ("cloud", "open"),
        on_revoked=_forget_device(credential_service, agent_rules_service),
    ):
        app.include_router(router)

    # SPEC-710: agent rules — the dashboard's routes, and the routes the
    # `palaia` program on a signed-in computer reads and reports through.
    if agent_rules_service is not None:
        _mount_agent_rules(
            app,
            agent_rules_service,
            devices=credential_service.devices
            if credential_service is not None
            else HubDevices(hub_home),
            event_bus=event_bus,
            dynamic_gateway=dynamic_gateway,
            mark_failures=config.mode in ("cloud", "open"),
        )

    # Routers the caller assembled itself (SPEC-701's AI tools and model
    # surface, built in `palaia_hub.serve` next to the curator it steers).
    # Before the dashboard mount, like every backend route.
    for router in extra_routers:
        app.include_router(router)

    # SPEC-704: palaia agents.
    if agent_service is not None:
        app.include_router(
            build_agents_router(
                agent_service,
                users_of=lambda name: _hands_work_to(
                    "agent", name, automation_store, telegram_runtime
                ),
            )
        )

    # SPEC-703: the admin journal for Settings › Activity, and the admin
    # tools bound to this app's own routes — last, so they see every route
    # above (the dashboard's SPA fallback below is no route of theirs).
    if admin_toolkit is not None:
        app.include_router(build_admin_journal_router(admin_toolkit.journal))

        def _publish_admin(name: str, data: dict[str, Any]) -> None:
            publish_event(event_bus, name, origin="admin", data=data)

        admin_toolkit.bind(app, publish=_publish_admin)

    _maybe_add_test_slow_route(app)

    mount_dashboard(app)

    return app


def dashboard_link_base(config: HubConfig) -> str | None:
    """The address the MCP apps link the dashboard under, if one is known.

    The public address leads to the dashboard only in ``open`` mode. In
    ``cloud`` it is the cloud entry, which refuses the dashboard (issues
    #566/#567), and the hub does not know the private address the owner
    opens it at — so there is no link, and the apps say where to find the
    dashboard instead of linking to a page that answers 404.
    """
    if config.mode != "open" or not config.exposure.public_url:
        return None
    return config.exposure.public_url.rstrip("/")


def connect_address_base(config: HubConfig) -> str | None:
    """The address a downloaded Claude Desktop extension connects to, if fixed.

    The public address serves MCP only in ``cloud`` and ``open`` mode. A hub
    switched back to ``locked`` keeps ``exposure.public_url`` for the next
    switch to Cloud, but its cloud entry then refuses every request, so the
    extension uses the address the dashboard was opened at instead.
    """
    if config.mode == "locked":
        return None
    return config.exposure.public_url


def _default_outbox_path() -> Path:
    """Where the hooks outbox lives when ``create_app`` is not given one explicitly."""
    return palaia_home() / OUTBOX_RELATIVE_PATH


def _default_automations_outbox_path() -> Path:
    """Where the automations outbox lives when ``create_app`` is not given one explicitly."""
    return palaia_home() / AUTOMATIONS_OUTBOX_RELATIVE_PATH


def _secret_change_hook(
    upstreams: Callable[[str], Awaitable[None]] | None,
    telegram_runtime: TelegramRuntime | None,
    network_route: NetworkRouteRuntime | None = None,
) -> Callable[[str], Awaitable[None]] | None:
    """Everything that reacts to a stored secret changing, as one hook.

    The external servers' reconnect (SPEC-302) and, since issue #463, the
    Telegram connector: a bot token stored from the dashboard wakes that
    bot's poller out of its backoff instead of leaving it to find the token
    up to a minute later, and forgets a connection check that described the
    old token. Since SPEC-709 the network route: a new proxy password or
    Tailscale auth key re-applies the route. ``None`` when nothing listens.
    """
    hooks = [hook for hook in (upstreams,) if hook is not None]
    if telegram_runtime is not None:
        hooks.append(telegram_runtime.secret_changed)
    if network_route is not None:
        hooks.append(network_route.secret_changed)
    if not hooks:
        return None

    async def _on_change(name: str) -> None:
        for hook in hooks:
            await hook(name)

    return _on_change


def build_secret_write_guard(
    secret_store: SecretStore,
    *,
    telegram_runtime: TelegramRuntime | None,
    target_service: TargetService | None,
) -> SecretWriteGuard:
    """Who may write which stored secret: one check for ``/api/secrets``
    and ``/api/network`` (#1269). A secret an agent target names (#1103) and
    a Telegram bot's approval secret need the owner's session."""
    return SecretWriteGuard(
        secret_store,
        owner_names=target_service.store.secret_names if target_service is not None else None,
        approval_secret=_approval_secret(telegram_runtime),
    )


def _approval_secret(
    telegram_runtime: TelegramRuntime | None,
) -> Callable[[str], bool] | None:
    """Whether a secret name belongs to a Telegram bot through which people
    may approve a Claude Code session's tool use — read from the running
    configuration on every call, so an edit takes effect at once."""
    if telegram_runtime is None:
        return None
    service = telegram_runtime.service

    def approval_secret(name: str) -> bool:
        return name in relay_secret_names(service.settings)

    return approval_secret


def _maybe_add_test_slow_route(app: FastAPI) -> None:
    raw_seconds = os.environ.get(_TEST_SLOW_ENDPOINT_ENV)
    if not raw_seconds:
        return
    seconds = float(raw_seconds)
    started_file = os.environ.get(_TEST_SLOW_STARTED_FILE_ENV)

    @app.get("/api/_test/slow")
    async def _slow() -> dict[str, Any]:
        if started_file:
            Path(started_file).write_text("started", encoding="utf-8")
        await asyncio.sleep(seconds)
        return {"status": "done"}


def _forget_device(
    credential_service: CredentialService | None,
    agent_rules_service: AgentRulesService | None,
) -> Callable[[str], None] | None:
    """What a signed-out device takes with it (SPEC-705, SPEC-710): its
    credential grants and its entry among the agent-rule computers."""
    if credential_service is None and agent_rules_service is None:
        return None

    def forget(device_id: str) -> None:
        if credential_service is not None:
            credential_service.forget_device(device_id)
        if agent_rules_service is not None:
            agent_rules_service.forget_device(device_id)

    return forget


def _mount_agent_rules(
    app: FastAPI,
    service: AgentRulesService,
    *,
    devices: DeviceDirectory,
    event_bus: EventBus,
    dynamic_gateway: DynamicGateway | None,
    mark_failures: bool,
) -> None:
    """SPEC-710's routes, its events, and the profile rebuild that puts a
    changed rules digest into every connection's server instructions."""

    def changed(what: str, item_id: str, change: str, by: str, revision: int) -> None:
        publish_event(
            event_bus,
            "agent_rules.changed",
            origin="agent_rules",
            data={"what": what, "id": item_id, "change": change, "by": by, "revision": revision},
        )

    def conflict(device_id: str, file: dict[str, Any]) -> None:
        publish_event(
            event_bus,
            "agent_rules.device_conflict",
            origin="agent_rules",
            data={
                "device": device_id,
                "slot": str(file.get("slot", "")),
                "path": str(file.get("path", "")),
                "state": str(file.get("state", "")),
            },
        )

    service.on_change = changed
    if dynamic_gateway is not None:
        rebuilds: set[asyncio.Task[None]] = set()

        def rebuild() -> None:
            paths = [profile.path for profile in dynamic_gateway.config.profiles]
            task = asyncio.get_running_loop().create_task(dynamic_gateway.rebuild_profiles(paths))
            rebuilds.add(task)
            task.add_done_callback(rebuilds.discard)

        service.on_digest_change = rebuild

    async def authenticate(request: Request) -> DeviceRef | None:
        presented = request.headers.get(DEVICE_HEADER, "").strip()
        return await devices.verify(presented) if presented else None

    def unauthenticated() -> Response:
        return refusal_response(
            Refusal(
                "unauthenticated",
                "This device is not signed in to palaia, or its key was revoked. Sign in "
                "again with: palaia signin",
            ),
            failed_attempt=mark_failures,
        )

    app.include_router(build_agent_rules_router(service, list_devices=devices.list_devices))
    app.include_router(
        build_agent_rules_device_router(
            service,
            authenticate=authenticate,
            unauthenticated=unauthenticated,
            touch=devices.touch,
            on_conflict=conflict,
        )
    )
