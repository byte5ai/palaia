"""Production app assembly (SPEC-210).

Before this module, ``palaia serve`` never wired an MCP gateway at all
— ``cli.py``'s own prior docstring said so explicitly: the wizard's
``POST /api/vaults`` created a vault the dashboard could see, but no MCP
client could ever reach it, restart or not, because there was no gateway
mounted in the first place. That is the gap SPEC-210's "dynamic mounting"
deliverable actually closes: not just *rebuildable* profiles, but the first
*real* profile assembly a running hub uses.

:func:`build_production_app` is the one place that does this wiring, used
by both ``palaia serve`` (:mod:`palaia_hub.cli`) and this SPEC's own
e2e test — so the test exercises the exact code path production runs, not
a parallel stand-in of it.

Every vault the registry already knows about gets a real
:class:`~palaia_hub.index.VaultIndex` opened (SPEC-104's background embed
worker included) and is mounted under whichever profile(s)
``config.yaml``'s ``gateway:`` section names — or the single
:data:`~palaia_hub.gateway.config.DEFAULT_GATEWAY_PROFILE` profile over
every vault, when that section is absent (SPEC-301) — on a
:class:`~palaia_hub.gateway.dynamic.DynamicGateway`. A vault created later,
through the wizard, is added to that same running gateway by
:func:`palaia_hub.dashboard_api.build_dashboard_router`'s ``create_vault``
handler — no restart, per that module's ``dynamic_gateway`` parameter.
"""

from __future__ import annotations

from collections.abc import Callable
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

from fastapi import FastAPI

from .admin import AdminToolkit
from .agent_rules.service import STORE_RELATIVE_PATH, AgentRulesService
from .agents import AgentJournal, AgentService, AgentStore
from .agents.messenger import AgentHandles
from .agents.model import build_runner_factory
from .agents.service import routes_to_agents
from .agents.store import JOURNAL_RELATIVE_PATH as AGENT_JOURNAL_RELATIVE_PATH
from .agents.wiring import GatewayProfileHost, agents_home
from .aitools.api import build_ai_tools_router
from .aitools.client import HelperClient
from .aitools.runner import (
    ModelSelection,
    ModelSessionRunner,
    build_curator_model_runner,
    helper_hub_url,
    runner_override,
)
from .aitools.spending import SpendingLedger
from .app import (
    build_secret_write_guard,
    connect_address_base,
    create_app,
    dashboard_link_base,
)
from .auth import TokenStore
from .auth.attribution import client_attribution
from .auth.scopes import vault_scope
from .auth.usage import ClientUsageStore
from .automations import AutomationOutbox, AutomationStore
from .automations.outbox import OUTBOX_RELATIVE_PATH as AUTOMATIONS_OUTBOX_RELATIVE_PATH
from .config import HubConfig, config_file_path, palaia_home
from .consolidation.service import ConsolidationService
from .consolidation.wiring import build_consolidation
from .credentials import CredentialService, HubDevices
from .credentials.engine import TestSeam
from .curator.wiring import STASH_FILENAME, CuratorWiring, build_curator
from .devices.registry import close_registries
from .directory.service import DirectoryService
from .directory.store import DirectoryStore
from .events import EventBus, publish_from_hook
from .events.schema import HubEventHook
from .gateway import DynamicGateway, VaultService
from .gateway.api import revoke_ended_connection
from .gateway.config import (
    CONSOLIDATION_PROFILE_PATH,
    DEFAULT_GATEWAY_PROFILE,
    GatewayConfig,
    VaultMountConfig,
)
from .gateway.generations import ProfileGenerations
from .gateway.settings_bridge import (
    apply_vault_overrides,
    resolve_full_gateway_profiles,
    resolve_upstreams,
)
from .gateway.wiring import EngineVaultService
from .hooks import OUTBOX_RELATIVE_PATH as HOOKS_OUTBOX_RELATIVE_PATH
from .hooks import HookOutbox, HookStore
from .hub_time import HubTime, build_timezone_router
from .importers.connect import upstream_connector
from .importers.jobs import IMPORT_JOBS_RELATIVE_PATH, ImportJobManager
from .index import VaultIndex
from .market import (
    CuratedIndexClient,
    InstallService,
    ManualEntryStore,
    MarketService,
)
from .market.official import OfficialCatalogClient
from .market.supervisor_client import SupervisorClient
from .memory_services import MemoryServices
from .memory_use import MemoryWatch
from .messenger.refs import build_vault_ref_validator
from .messenger.service import MessengerService
from .messenger.store import MessengerStore
from .netroute.api import build_network_router
from .netroute.service import NetworkRouteRuntime, NetworkRouteService, migrate_addon_routes
from .netroute.transport import routed_client, set_route_provider
from .notifications import NotificationStore
from .notifications.store import NOTIFICATIONS_RELATIVE_PATH
from .oauth import AuthorizationServer
from .oauth.verifier import (
    HubAuth,
    build_hub_auth,
    build_profile_auth,
    build_run_token_auth,
    oauth_client_connected_hook,
)
from .setup_api import clear_skipped
from .stash.service import StashService
from .stash.store import StashStore
from .targets import LEDGER_RELATIVE_PATH as TARGETS_LEDGER_RELATIVE_PATH
from .targets import TargetLedger, TargetService, TargetStore
from .telegram.api import BotApi, HttpBotApi
from .telegram.models import TelegramSettings
from .telegram.runtime import TelegramRuntime
from .telegram.service import TelegramService
from .update_service import UpdateService
from .upstream.monitor import UpstreamHealthMonitor
from .upstream.oauth import UpstreamOAuth
from .upstream.oauth_protocol import asks_for_sign_in
from .upstream.secrets import SecretStore
from .upstream.service import UpstreamService
from .vault import EventBus as VaultEventBus
from .vault import VaultEngine, VaultRegistry, VaultWatcher

#: The hub's one session-directory database (SPEC-402), named after
#: ``STASH_FILENAME``'s own convention — one file per hub-level store,
#: living next to it under the hub's home directory.
DIRECTORY_FILENAME = "directory.db"

#: The hub's one messenger database (SPEC-403), same convention again.
MESSENGER_FILENAME = "messenger.db"


@dataclass
class ProductionApp:
    """Everything :func:`build_production_app` assembled, for the caller to
    hand to uvicorn and to close in reverse order at shutdown."""

    app: FastAPI
    registry: VaultRegistry
    dynamic_gateway: DynamicGateway
    indexes: dict[str, VaultIndex]
    event_bus: EventBus
    token_store: TokenStore
    #: The wired-up curator (SPEC-206). Built on every hub since SPEC-701:
    #: whether it runs is the model choice (:attr:`model_runner`), read live
    #: before every pass. Its scheduler is started and stopped by the app's
    #: own lifespan; its stash handle is closed here.
    curator: CuratorWiring | None = None
    #: The live ``model:`` choice ``PUT /api/model`` updates (SPEC-701).
    model_selection: ModelSelection | None = None
    #: The curator's session runner: resolves the model per session.
    model_runner: ModelSessionRunner | None = None
    #: The host helper client (no socket configured: reports "no helper").
    helper_client: HelperClient | None = None
    #: The hub's one stash store (SPEC-202/301), backing both the
    #: ``/mcp/stash`` tool family and, when the curator is on, its audit
    #: trail. Closed at shutdown, same as ``registry``/``indexes``.
    stash_store: StashStore | None = None
    #: The hub's one session-directory database (SPEC-402), backing the
    #: ``/mcp/directory`` tool family and the ``/api/directory`` REST
    #: mirror. Closed at shutdown, same as ``stash_store``.
    directory_store: DirectoryStore | None = None
    #: The hub's one messenger database (SPEC-403), backing the
    #: ``/mcp/messenger`` tool family, any profile with ``messenger: true``,
    #: and the read-only ``/api/messenger`` mirror. Closed at shutdown, same
    #: as ``directory_store``.
    messenger_store: MessengerStore | None = None
    #: The external-server registry (SPEC-302). Its connections — including
    #: any ``stdio`` child process — are closed by the app's own lifespan;
    #: the handle is here so a caller can inspect health.
    upstream_service: UpstreamService | None = None
    #: The encrypted credential store backing those servers. Closed here,
    #: same as ``stash_store``.
    secret_store: SecretStore | None = None
    #: Marketplace install/lifecycle flows (SPEC-304). Holds no resources
    #: of its own to close — everything it touches (``upstream_service``,
    #: ``secret_store``, ``dynamic_gateway``) is already listed above.
    install_service: InstallService | None = None
    #: One filesystem watcher per opened vault (issue #316): what makes an
    #: edit made outside the hub — Obsidian, `palaia import` against a
    #: running hub, a `git pull` into the vault — reach the index without a
    #: restart. Started and stopped by the app's own lifespan; a vault the
    #: wizard creates later gets its watcher from the dashboard router.
    watchers: dict[str, VaultWatcher] = field(default_factory=dict)
    #: The Telegram connector (issue #411/#439). Always built since issue
    #: #463 — over an empty ``telegram:`` section when ``config.yaml`` has
    #: none, so the dashboard can add the first bot without a restart. Its
    #: poll tasks are started and stopped by the app's own lifespan, and it
    #: closes the Bot API client it created; the handle is here so a caller
    #: can read the pollers' state.
    telegram: TelegramRuntime | None = None
    #: The admin tools (SPEC-703): mounted into every profile, bound to
    #: ``app``; its journal is closed by the app's own lifespan.
    admin_toolkit: AdminToolkit | None = None
    #: SPEC-704: palaia agents; started and stopped by the app's own lifespan.
    agent_service: AgentService | None = None
    #: The update channel, check and update button (SPEC-501 amendment
    #: 2026-12-09) — the one instance the dashboard routes use, also on
    #: ``app.state.update_service`` for the admin tools over MCP (SPEC-703).
    update_service: UpdateService | None = None
    #: Credentials and the credential gateway (SPEC-705). Closed by the
    #: app's own lifespan, before the secret store it reads values from.
    credential_service: CredentialService | None = None
    #: Memory consolidation (SPEC-702): its schedule is started and stopped
    #: by the app's own lifespan; its store is closed by the caller.
    consolidation: ConsolidationService | None = None
    #: The notifications and the two delivery queues; closed by
    #: :meth:`close_stores`.
    notification_store: NotificationStore | None = None
    automation_outbox: AutomationOutbox | None = None
    hook_outbox: HookOutbox | None = None
    #: The sign-in server, whose store is closed by :meth:`close_stores`.
    oauth_server: AuthorizationServer | None = None

    def close_stores(self) -> None:
        """Close the databases the app's own lifespan leaves open, after the
        server ended. The last connection to close writes the database's
        ``-wal`` file back and deletes it with its ``-shm``: a stopped hub
        leaves neither behind (issue #1378)."""
        stores = (
            self.stash_store,
            self.directory_store,
            self.messenger_store,
            self.consolidation.store if self.consolidation is not None else None,
            self.notification_store,
            self.automation_outbox,
            self.hook_outbox,
            self.oauth_server.store if self.oauth_server is not None else None,
        )
        for store in stores:
            if store is not None:
                store.close()
        close_registries()


def _curator_event_hook(event_bus: EventBus) -> HubEventHook:
    """Promote the curator's ``curator.*``/``doctor.finding`` reports onto the bus."""

    def _hook(event: str, data: dict[str, Any]) -> None:
        publish_from_hook(event_bus, event, data, origin="curator")

    return _hook


def _publish_consolidation(event_bus: EventBus, event: str, data: dict[str, Any]) -> None:
    """Put a consolidation run's events (SPEC-702) on the bus."""
    publish_from_hook(event_bus, event, data, origin="consolidation")


def _upstream_event_hook(event_bus: EventBus) -> Callable[[str, dict[str, Any]], None]:
    """Promote ``gateway.upstream.up``/``down`` onto the public bus (SPEC-302).

    :class:`~palaia_hub.upstream.service.UpstreamService` publishes only on a
    *change* of reachability, so this is quiet for a healthy hub.
    """

    def _publish(event: str, data: dict[str, Any]) -> None:
        publish_from_hook(event_bus, event, data, origin="gateway")

    return _publish


def _telegram_secret_names(runtime: Any) -> set[str]:
    """The secret names the configured Telegram bots use."""
    service = getattr(runtime, "service", None)
    if service is None:
        return set()
    names: set[str] = set()
    for bot in service.settings.bots:
        names.add(bot.token_secret)
        if bot.webhook_secret:
            names.add(bot.webhook_secret)
    return names


async def build_production_app(
    config: HubConfig,
    *,
    home: Path | None = None,
    oauth_server: AuthorizationServer | None = None,
    telegram_api: BotApi | None = None,
    credential_test_seam: TestSeam | None = None,
) -> ProductionApp:
    """Assemble the hub's real ``FastAPI`` app: registry, indexes, gateway.

    Args:
        config: the loaded ``HubConfig``.
        home: overrides the registry's/token store's data directory
            (``PALAIA_HOME`` otherwise) — mainly for tests that want an
            isolated, disposable hub home.
        oauth_server: the SPEC-203 authorization server, mounted when given.
            Built by the caller (``palaia_hub.cli``) because deciding whether
            one should exist — and failing loudly on a half-configured one —
            is CLI-surface behavior, not assembly.
        telegram_api: the Telegram Bot API client — the seam a test hands a
            fake through, since there is no sandbox Telegram. Omitted, the
            connector builds (and at shutdown closes) its own
            :class:`~palaia_hub.telegram.api.HttpBotApi`, which opens no
            connection until a bot first needs one; one passed in is the
            caller's to close.
        credential_test_seam: **tests only** — redirects the credential
            gateway's bound hosts to a local fake API (SPEC-705). Passed
            only by the test entry point ``tests/credentials/seam_hub.py``;
            ``palaia serve`` never passes it, and no configuration can.
    """
    # SPEC-201: the registry's own vault.events.EventBus is what create_app()
    # bridges onto the public event bus — every vault this registry opens
    # shares it, so a write to any vault produces exactly one public
    # memory.entry.* event, no matter which vault it hit.
    registry = VaultRegistry(home, bus=VaultEventBus())
    token_store = TokenStore(home)
    hook_store = HookStore(home)
    # SPEC-307: automations + the notification center it can write to.
    # Wired unconditionally, same posture as hook_store above — a hub
    # always has an (initially empty) automations surface once this SPEC
    # lands, no config.yaml flag gates it. Note: this hub does not wire a
    # StashService (that gap predates this SPEC — see the module docstring
    # of palaia_hub.stash.service, which stash_api/tools already fill in
    # for tests but which this production assembly has never built), so a
    # ``stash_set`` automation action fails with a plain-language error
    # rather than crashing until that gap is closed.
    automation_store = AutomationStore(home)
    automation_outbox = AutomationOutbox((home or palaia_home()) / AUTOMATIONS_OUTBOX_RELATIVE_PATH)
    hook_outbox = HookOutbox((home or palaia_home()) / HOOKS_OUTBOX_RELATIVE_PATH)
    notification_store = NotificationStore((home or palaia_home()) / NOTIFICATIONS_RELATIVE_PATH)
    # Issue #524: memory lookups/saves per client, counted by the gateway and
    # reported on the dashboard's Clients page.
    client_usage = ClientUsageStore(home or palaia_home())
    event_bus = EventBus()

    # SPEC-303: the marketplace — curated index (the bundled official
    # add-ons unless an operator configured one) + manual entries. Always
    # assembled (like `hook_store` above); it costs nothing until a client
    # actually calls `/api/market/*`, unlike the curator, which runs a model.
    # Both None by default (issue #409): no curated index, bundled entries.
    market_kwargs: dict[str, Any] = {
        "index_url": config.market.index_url,
        "public_key_b64": config.market.public_key,
    }
    market_service = MarketService(
        curated_client=CuratedIndexClient(
            last_good_path=home / "market_curated_index.json" if home else None,
            # Issue #409: palaia's official add-ons come from the signed
            # catalog loaded online; the bundled one is its fallback.
            official=OfficialCatalogClient(
                last_good_path=home / "market_official_catalog.json" if home else None
            ),
            **market_kwargs,
        ),
        manual_store=ManualEntryStore(home / "market_manual.sqlite3" if home else None),
    )
    # Issue #782: imports run as the hub's own jobs, shared by the dashboard
    # and every memory's MCP import-session tools; `create_app` resumes them.
    import_jobs = ImportJobManager(
        (home or palaia_home()) / IMPORT_JOBS_RELATIVE_PATH,
        registry.get,
        notify=lambda title, body, link: notification_store.create(
            title=title, body=body, source="import", link=link
        ),
    )
    indexes: dict[str, VaultIndex] = {}
    watchers: dict[str, VaultWatcher] = {}
    vault_services: dict[str, VaultService] = {}
    # SPEC-702: the services built here, so consolidation can be attached
    # once it exists (it needs the indexes these services are built over).
    engine_services: list[EngineVaultService] = []
    # Issue #1284: the dashboard builds the memories it creates later with
    # these too, so they behave like the ones opened here.
    memory_services = MemoryServices(
        event_bus=event_bus,
        attribution=client_attribution(token_store),
        similar_note_threshold=config.nudges.effective_similar_note_threshold,
        import_jobs=import_jobs,
    )
    mounts: list[VaultMountConfig] = []
    engines: dict[str, VaultEngine] = {}

    for record in registry.records():
        engine = await registry.get(record.name)
        index = memory_services.index(engine)
        # `registry.get` just opened the engine, which walked the vault; the
        # initial build reads from that catalog instead of walking it again
        # (issue #403).
        await index.open(refresh_catalog=False)
        # Issue #440: one background doctor pass, so `read` can tell an agent
        # about a note's known problems without scanning anything per call.
        index.start_findings_scan()
        indexes[record.name] = index
        # Issue #316: the watcher publishes on the engine's own bus, which the
        # index just subscribed to in `open()` — so an external edit becomes
        # a NoteCreated/NoteModified/NoteMoved event the index applies, and
        # (via `create_app`'s vault-event bridge) a `memory.entry.*` event on
        # the public bus. Constructed here, started by the app lifespan.
        watchers[record.name] = VaultWatcher(engine)
        engines[record.name] = engine
        engine_service = memory_services.service(engine, index)
        vault_services[record.name] = engine_service
        engine_services.append(engine_service)
        mounts.append(
            VaultMountConfig(
                key=record.name,
                name=record.name,
                purpose=engine.info().purpose or "A palaia memory vault.",
            )
        )

    # SPEC-301: `gateway.vaults` identity overrides, then `gateway.profiles`
    # (or the zero-config default: one `default` profile over every vault)
    # plus the curator's own profile when it runs — the *same* resolution
    # `palaia_hub.cli._maybe_oauth_server` uses to decide which resources
    # the OAuth server issues tokens for, so the two never disagree about
    # what this hub serves (deliverable #3's "one source of truth").
    mounts = apply_vault_overrides(mounts, config.gateway)
    profiles = resolve_full_gateway_profiles(
        config, [m.key for m in mounts], default_profile=DEFAULT_GATEWAY_PROFILE
    )

    # One stash for the whole hub (SPEC-202/301): backs the hub-wide
    # `/mcp/stash` mount, any profile with `stash: true`, and — when the
    # curator is on — its own audit trail, all through the one store so a
    # client's `stash_list` and the curator's audit entries never race two
    # SQLite connections on the same file.
    # `palaia_home()` (not `Path.cwd()`): the same "PALAIA_HOME env, else
    # the platform data dir" resolution every other store in this function
    # already gets from its own constructor (`VaultRegistry`, `TokenStore`,
    # `HookStore`) — `cli.py`'s `serve()` never passes `home` explicitly, so
    # falling back to the process's current directory here would put
    # `stash.db` wherever the daemon happened to be launched from.
    stash_home = Path(home) if home is not None else palaia_home()
    stash_store = StashStore(stash_home / STASH_FILENAME)
    stash_service = StashService(stash_store)

    # One session directory for the whole hub (SPEC-402): backs the
    # hub-wide `/mcp/directory` mount and any profile with `directory:
    # true`, same "one home, one file" reasoning as the stash store above.
    directory_store = DirectoryStore(stash_home / DIRECTORY_FILENAME)
    directory_service = DirectoryService(directory_store)

    # One messenger for the whole hub (SPEC-403): the same "one home, one
    # file" reasoning again. Its inbox authorization reuses `directory_
    # service`'s session secret rather than minting a second credential, so
    # the two are wired together here and nowhere else. `ref_validator` is
    # built over the vault indexes opened above — that is what makes an
    # envelope's `memory://` refs checkable at send time (SPEC-403
    # deliverable #1); a hub with no vaults yet gets a validator that
    # resolves nothing, so a send carrying refs is refused with the reason
    # instead of accepted unchecked.
    messenger_store = MessengerStore(stash_home / MESSENGER_FILENAME)
    messenger_service = MessengerService(
        messenger_store,
        directory_service,
        ref_validator=build_vault_ref_validator(indexes),
        notifications=notification_store,
    )

    # SPEC-302: external MCP servers. The secret store is opened
    # unconditionally (it creates its own key/db, 0600, on first use — and
    # the dashboard can store a credential before any server is connected);
    # the service starts with whatever `gateway.upstreams` names. Nothing
    # here touches the network: the first reachability probe happens in the
    # background, from the health monitor started by the app's lifespan, so
    # a hub whose upstream is down still starts instantly. Opened before the
    # curator, whose API-key sessions read their key from it (SPEC-701).
    secret_store = SecretStore(stash_home)

    # SPEC-701: which model the curator uses — an AI tool on the palaia
    # server through the host helper, an API key, the expert override or
    # the old default command — resolved per session from the live choice
    # `PUT /api/model` updates. Each session gets a short-lived curator
    # token with the scopes `palaia curator token` would give.
    model_selection = ModelSelection(config.model)
    helper_client = HelperClient.from_env()

    # SPEC-709: how everything palaia runs reaches the internet. Built
    # before every component that goes online, so each asks it for its
    # route; the route gateway itself is started by the add-on supervisor.
    network_route_service = NetworkRouteService(
        settings=config.network,
        config_path=config_file_path(stash_home),
        home=stash_home,
        secret_store=secret_store,
        runtime=SupervisorClient(),
        helper=helper_client,
        routed_http_factory=routed_client,
    )
    # Every outbound HTTP client of the hub and every AI tool process the
    # helper starts ask this service for their route from here on.
    set_route_provider(network_route_service)
    helper_client.routes = network_route_service
    model_ledger = SpendingLedger(stash_home)

    def _curator_scopes() -> list[str]:
        return [
            scope
            for key in sorted(registry.names())
            for scope in (vault_scope(key, "read"), vault_scope(key, "write"))
        ]

    model_runner = build_curator_model_runner(
        config,
        selection=model_selection,
        client=helper_client,
        key_provider=secret_store.get,
        ledger=model_ledger,
        tokens=token_store,
        scopes=_curator_scopes,
    )

    # SPEC-206: the curator gets its own profile over the same vaults —
    # narrowed to seven actions and guarded by its own middleware (see
    # palaia_hub.curator.profile). Built before the gateway so the middleware
    # is attached while each profile's server is constructed, which is what
    # makes it survive a later profile rebuild. SPEC-701: built on every hub,
    # also with no vault yet (a vault the wizard creates joins it live), and
    # idle until a model is chosen — the scheduler asks before every pass.
    curator: CuratorWiring = build_curator(
        config,
        engines,
        mounts,
        home=home,
        publish=_curator_event_hook(event_bus),
        stash_service=stash_service,
        subscribe=event_bus.on,
        session_runner=model_runner,
        active=model_runner.active,
        # SPEC-702: the consolidation profile's guard admits only a live run
        # token minted here, whether or not the hub checks MCP tokens.
        token_store=token_store,
    )
    # SPEC-702: consolidation — the model judges groups of notes over the
    # read-only `consolidation` profile, plain code checks and writes. Idle
    # per memory until the user answered (setup, import, settings).
    # Issue #1365: one time zone for every schedule.
    hub_time = HubTime(config_file_path(stash_home), config.timezone)
    consolidation = build_consolidation(
        config,
        home=stash_home,
        engine_for=registry.get,
        vault_names=registry.names,
        indexes=indexes,
        import_jobs=import_jobs,
        selection=model_selection,
        client=helper_client,
        key_provider=secret_store.get,
        ledger=model_ledger,
        tokens=token_store,
        publish=lambda event, data: _publish_consolidation(event_bus, event, data),
        timezone=hub_time.zone,
    )
    hub_time.on_change.append(consolidation.zone_changed)
    memory_services.consolidation = consolidation
    for engine_service in engine_services:
        engine_service.consolidation = consolidation
    upstream_service = UpstreamService(
        resolve_upstreams(config.gateway),
        secret_store=secret_store,
        publish=_upstream_event_hook(event_bus),
        # SPEC-706: sign-ins to outside servers. Where the dashboard is not
        # open over HTTPS, the browser returns to the hub's public address.
        oauth=UpstreamOAuth(secret_store, public_base=lambda: connect_address_base(config)),
    )
    # Issue #1301: an import can read a connected service directly.
    import_jobs.connect = upstream_connector(upstream_service)
    import_jobs.access_keys = secret_store

    # Issue #439: the Telegram connector. Built here because it needs the
    # secret store (every call reads its bot's token for that call only) and
    # the messenger and vault services its routes deliver into, and before
    # the gateway, whose `telegram: true` profiles mount tools over it.
    # Issue #463: built on every hub — over an empty section when
    # config.yaml has none — because the dashboard's editor adds the first
    # bot to *this* running connector rather than asking for a restart. An
    # empty connector is inert: no bot, so no poll task; every webhook key
    # answers 404; and a `telegram: true` profile's tools list no chat and
    # can send nowhere, since outbound is default-deny. The vault map is the
    # one opened above, until the gateway below, which knows every vault
    # created or deleted later, takes its place (issue #1392).
    # Its event hook is wired by `create_app`, like every other service's.
    bot_api: BotApi = telegram_api if telegram_api is not None else HttpBotApi()
    telegram_runtime = TelegramRuntime(
        TelegramService(
            config.telegram if config.telegram is not None else TelegramSettings.model_validate({}),
            bot_api,
            secret_store,
            messenger=messenger_service,
            vaults=vault_services,
            # Issue #494: `kind: session` routes and the channel tools
            # register Claude Code sessions here.
            directory=directory_service,
            # Issue #1084: and hand those sessions their messenger envelopes.
            inbox=messenger_service,
        ),
        bot_api,
        owns_api=telegram_api is None,
        mode=config.mode,
    )

    gateway_config = GatewayConfig(
        vaults=mounts, profiles=profiles, upstreams=resolve_upstreams(config.gateway)
    )
    # `auth_enabled` (config.py): mandatory in cloud/open (already enforced
    # at config-load time), on by default in locked mode too — see that
    # field's docstring. SPEC-301: combine it with the OAuth server's own
    # JWT verifier (when one is running) via `build_profile_auth` — a
    # profile accepts OAuth access tokens *and* SPEC-108 `plt_` tokens at
    # once, instead of only ever the latter (the gap this closes: before
    # this SPEC, a hub with `oauth.enabled: true` and `auth_enabled: false`
    # mounted its gateway with no verifier at all).
    # Issue #272: an OAuth JWT never touches TokenStore.on_verified (that
    # hook only fires from a SPEC-108 `plt_` token's verify()), so
    # `client.connected` — and the funnel's `client_connected_at` — never
    # fired for an OAuth-only client. `on_oauth_verified` closes that gap
    # the same way `token_store.on_verified` is wired in `app.create_app`:
    # one hook, called on a JWT's first successful verify this process.
    on_oauth_verified = (
        oauth_client_connected_hook(event_bus, oauth_server.client_name)
        if oauth_server is not None
        else None
    )
    # Issue #589: every admitted request of a signed-in app, for the AI apps
    # page's "last request" (written at most once a minute per app).
    on_oauth_used = oauth_server.client_use.note if oauth_server is not None else None
    token_verifiers = build_profile_auth(
        [p.path for p in profiles if p.path != CONSOLIDATION_PROFILE_PATH],
        key=oauth_server.key if oauth_server is not None else None,
        resources=oauth_server.resources if oauth_server is not None else None,
        token_store=token_store if config.auth_enabled else None,
        on_oauth_verified=on_oauth_verified,
        on_oauth_used=on_oauth_used,
    )
    # SPEC-702: the consolidation profile is no OAuth resource and serves only
    # the short-lived token of a run, so its entry admits a live run token
    # issued for it and nothing else, in every mode — also with
    # `auth_enabled: false` — for every MCP request, `initialize` included
    # (issue #1095). Its own guard (`ReadOnlyProfileMiddleware`) checks the
    # same again and narrows the tools to the memory the token reads.
    consolidation_auth = build_run_token_auth(CONSOLIDATION_PROFILE_PATH, token_store)
    if any(p.path == CONSOLIDATION_PROFILE_PATH for p in profiles):
        token_verifiers[CONSOLIDATION_PROFILE_PATH] = consolidation_auth

    # Issue #313: the six hub-wide mounts (`/mcp/stash|directory|messenger|
    # hub|market|team`) get one shared verifier built from the same
    # credentials — any live `plt_` token of this hub, or an OAuth JWT for
    # any of its profiles. `None` only when there is nothing to verify
    # against at all (no OAuth server and `auth_enabled: false`), which
    # `create_app` refuses in cloud/open like it does for a profile.
    hub_auth = build_hub_auth(
        key=oauth_server.key if oauth_server is not None else None,
        resources=oauth_server.resources if oauth_server is not None else None,
        token_store=token_store if config.auth_enabled else None,
        on_oauth_verified=on_oauth_verified,
        on_oauth_used=on_oauth_used,
    )

    def _auth_provider_for(path: str) -> Any | None:
        """SPEC-504 first-run funnel audit fix: the same recipe
        `token_verifiers` above was built with, for exactly one profile
        path — called by `DynamicGateway.add_vault` the first time it
        mounts a path `token_verifiers` never covered (no vaults existed
        yet at hub-startup, so no profile — and no verifier — did either).
        Without this, the wizard's very first vault would mount its
        `default` profile with no auth check at all, on every fresh
        install, regardless of `auth_enabled`.

        Issue #971: the gateway also has the sign-in server serve the new
        path (`oauth_profiles` below), so an AI app can sign in to it
        without a restart; the check is pinned to the path's audience
        whether or not it is served yet."""
        if path == CONSOLIDATION_PROFILE_PATH:
            return consolidation_auth
        return build_profile_auth(
            [path],
            key=oauth_server.key if oauth_server is not None else None,
            resources=oauth_server.resources if oauth_server is not None else None,
            token_store=token_store if config.auth_enabled else None,
            on_oauth_verified=on_oauth_verified,
            on_oauth_used=on_oauth_used,
        ).get(path)

    # SPEC-703: the admin tools, mounted into every profile (each tool checks
    # `hub:admin` itself) and bound to the app's routes by `create_app`.
    admin_toolkit = AdminToolkit(
        home=stash_home,
        token_store=token_store,
        oauth_server=oauth_server,
        secret_store=secret_store,
    )

    # SPEC-705: credentials and the gateway, on the same secret store. The
    # values live there under names no other reader can use. The test-only
    # seam comes only from the test entry point, never from configuration.
    def _publish_credential_event(event: str, data: dict[str, Any]) -> None:
        publish_from_hook(event_bus, event, data, origin="credentials")

    credential_service = CredentialService(
        stash_home,
        secret_store,
        devices=HubDevices(stash_home),
        publish=_publish_credential_event,
        dashboard_base=dashboard_link_base(config),
        test_seam=credential_test_seam,
    )
    # SPEC-710: agent rules, their briefing and the agent files on computers.
    agent_rules_service = AgentRulesService(stash_home / STORE_RELATIVE_PATH)
    dynamic_gateway = DynamicGateway(
        gateway_config,
        vault_services,
        mode=config.mode,
        token_verifiers=token_verifiers,  # type: ignore[arg-type]
        auth_provider_factory=_auth_provider_for,
        profile_middleware=curator.profile_middleware,
        stash_service=stash_service,
        upstream_service=upstream_service,
        directory_service=directory_service,
        messenger_service=messenger_service,
        telegram_service=telegram_runtime.service,
        client_usage=client_usage,
        admin_server=admin_toolkit.server,
        credential_service=credential_service,
        agent_rules_service=agent_rules_service,
        profile_generations=ProfileGenerations(stash_home),
        # SPEC-707: where a profile change keeps its journal.
        state_root=stash_home,
        # Issue #971: a profile added or removed while the hub runs is
        # served or withdrawn by the sign-in server in the same step.
        oauth_profiles=oauth_server,
    )
    # SPEC-705: everything issued for a profile carries the generation it
    # was issued to — access keys, OAuth codes, grants and access tokens —
    # and counts only while that generation is current, on the profile and
    # on the hub-wide mounts alike. A connection whose generation ended
    # (deleted, or gone from config.yaml) loses what was issued to it; run
    # at every start, this also finishes a revocation an earlier run could
    # not complete.
    token_store.generation_of = dynamic_gateway.generation
    token_store.history_of = dynamic_gateway.history_of
    if oauth_server is not None:
        oauth_server.profile_generation = dynamic_gateway.generation
        if isinstance(hub_auth, HubAuth):
            hub_auth.bind_generations(
                dynamic_gateway.generation, oauth_server.resources, oauth_server.scopes_for
            )
    for ended_path in dynamic_gateway.ended_generations():
        revoke_ended_connection(ended_path, token_store=token_store, oauth_server=oauth_server)
    upstream_monitor = UpstreamHealthMonitor(
        upstream_service, on_change=dynamic_gateway.refresh_upstreams
    )

    # SPEC-704: palaia agents. Each runs on a profile of its own on this
    # gateway, through the same model runners as the curator, with a
    # short-lived token per run; Telegram messages routed to an agent, and
    # messages to its messenger handle, start a run, and its sends go
    # through the agent's own fence.
    def _publish_agent_event(event: str, data: dict[str, Any]) -> None:
        publish_from_hook(event_bus, event, data, origin="agents")

    agent_service = AgentService(
        AgentStore(stash_home),
        AgentJournal(stash_home / AGENT_JOURNAL_RELATIVE_PATH),
        profiles=GatewayProfileHost(dynamic_gateway, token_store),
        runner_factory=build_runner_factory(
            selection=model_selection,
            client=helper_client,
            key_provider=secret_store.get,
            hub_ledger=model_ledger,
            agents_home=agents_home(stash_home),
            local_base_url=config.curator_endpoint(),
            helper_base_url=helper_hub_url(),
        ),
        tokens=token_store,
        local_base_url=config.curator_endpoint(),
        agents_home=agents_home(stash_home),
        jobs=SupervisorClient(),
        publish=_publish_agent_event,
        notify=lambda title, body: notification_store.create(
            title=title, body=body, source="agents", link="/agents"
        ),
        hub_model=lambda: model_selection.current,
        telegram_routes=lambda: routes_to_agents(telegram_runtime.service.settings),
        handles=AgentHandles(directory_service, messenger_service),
        # SPEC-709: script steps with network access follow the hub's route.
        route_provider=network_route_service,
        hub_zone=hub_time.zone,
    )
    hub_time.on_change.append(agent_service.zone_changed)
    telegram_runtime.service.agents = agent_service
    telegram_runtime.service.vaults = lambda: dynamic_gateway.vault_services
    telegram_runtime.service.notify = lambda title, body: notification_store.create(
        title=title, body=body, source="telegram", link="/settings/telegram"
    )
    agent_service.message_refused = telegram_runtime.service.refuse_later
    telegram_runtime.service.fence = agent_service.fence
    event_bus.on(agent_service.on_event)

    # SPEC-304: marketplace install/lifecycle flows, on top of the same
    # dynamic_gateway/upstream_service/secret_store the SPEC-302 upstream
    # surface above already built — see palaia_hub.market.install for why
    # this is a thin layer over that machinery rather than a parallel one.
    def _publish_addon_event(event: str, data: dict[str, Any]) -> None:
        publish_from_hook(event_bus, event, data, origin="market")

    # Issue #1103: agent targets, the outside agents and services automations
    # and Telegram rules hand work to. Their secrets are read from the secret
    # store for each call; `targets.yaml` names them only.
    targets_home = home or palaia_home()
    target_service = TargetService(
        TargetStore(targets_home),
        secret_store,
        TargetLedger(targets_home / TARGETS_LEDGER_RELATIVE_PATH),
    )

    install_service = InstallService(
        route_provider=network_route_service,
        market_service=market_service,
        dynamic_gateway=dynamic_gateway,
        upstream_service=upstream_service,
        secret_store=secret_store,
        home=stash_home,
        config=config,
        publish=_publish_addon_event,
        # SPEC-706: a remote that asks for a sign-in installs with one.
        sign_in_check=asks_for_sign_in,
        # #997: a Telegram bot's secrets are never an add-on's to take, and
        # #1103: nor are an agent target's.
        secret_references=lambda: (
            _telegram_secret_names(telegram_runtime) | target_service.store.secret_names()
        ),
    )

    # Issue #1350: what the server and the add-ons use of their memory. #1397:
    # and how full the disks with palaia's own folder and the memories are.
    memory_watch = MemoryWatch(
        runtime=SupervisorClient(),
        installed=install_service.installed_store,
        notifications=notification_store,
        disks=lambda: [stash_home, *(record.path for record in registry.records())],
    )
    install_service.memory_of = memory_watch.of

    network_route_service.set_addon_routes(install_service)

    async def _restart_programs_on_the_hub_route() -> None:
        # SPEC-709: an external server's process got the hub's route in its
        # environment when it started; a new route means a new process.
        keys = [c.key for c in upstream_service.configs.values() if c.kind == "stdio"]
        for key in keys:
            await upstream_service.register(upstream_service.config(key))
        if keys:
            await dynamic_gateway.refresh_upstreams(keys)

    network_route_service.on_hub_route_change(_restart_programs_on_the_hub_route)

    async def _adopt_addon_routes() -> int:
        return await migrate_addon_routes(
            network_route_service,
            install_service.take_route_settings,
            lambda addon_key, copied: install_service.drop_route_settings(
                addon_key, delete_secrets=copied
            ),
            secret_store.get,
        )

    network_route = NetworkRouteRuntime(network_route_service, migrate=_adopt_addon_routes)
    network_router = build_network_router(
        network_route_service,
        secret_store,
        # One check with /api/secrets for who may write a route credential
        # (#1269): a secret an agent target names stays owner-only here too.
        guard=build_secret_write_guard(
            secret_store, telegram_runtime=telegram_runtime, target_service=target_service
        ),
    )

    ai_tools_router = build_ai_tools_router(
        client=helper_client,
        selection=model_selection,
        config_path=config_file_path(stash_home),
        secret_store=secret_store,
        ledger=model_ledger,
        runner_override=runner_override(config),
        curator_active=model_runner.active,
        model_chosen=lambda: clear_skipped(stash_home, "model"),
    )
    # SPEC-501 amendment 2026-12-09: the update button's file contract with
    # the host updater lives in `<home>/host/`, created here at start.
    update_service = UpdateService(config, home=home or palaia_home())
    update_service.ensure_host_dir()

    app = create_app(
        config,
        dynamic_gateway=dynamic_gateway,
        token_store=token_store,
        vault_services=vault_services,
        vault_registry=registry,
        indexes=indexes,
        vault_watchers=watchers,
        event_bus=event_bus,
        oauth_server=oauth_server,
        hub_auth=hub_auth,
        stash_service=stash_service,
        directory_service=directory_service,
        messenger_service=messenger_service,
        hook_store=hook_store,
        hook_outbox=hook_outbox,
        market_service=market_service,
        install_service=install_service,
        curator=curator.scheduler,
        automation_store=automation_store,
        automation_outbox=automation_outbox,
        notification_store=notification_store,
        import_jobs=import_jobs,
        client_usage=client_usage,
        curator_wiring=curator,
        consolidation=consolidation,
        memory_services=memory_services,
        upstream_service=upstream_service,
        upstream_monitor=upstream_monitor,
        secret_store=secret_store,
        telegram_runtime=telegram_runtime,
        extra_routers=[ai_tools_router, network_router, build_timezone_router(hub_time)],
        home=home,
        admin_toolkit=admin_toolkit,
        update_service=update_service,
        credential_service=credential_service,
        agent_rules_service=agent_rules_service,
        agent_service=agent_service,
        target_service=target_service,
        network_route=network_route,
        memory_watch=memory_watch,
    )
    return ProductionApp(
        app=app,
        registry=registry,
        dynamic_gateway=dynamic_gateway,
        indexes=indexes,
        event_bus=event_bus,
        token_store=token_store,
        curator=curator,
        stash_store=stash_store,
        directory_store=directory_store,
        messenger_store=messenger_store,
        upstream_service=upstream_service,
        secret_store=secret_store,
        install_service=install_service,
        watchers=watchers,
        telegram=telegram_runtime,
        model_selection=model_selection,
        model_runner=model_runner,
        helper_client=helper_client,
        admin_toolkit=admin_toolkit,
        update_service=update_service,
        credential_service=credential_service,
        consolidation=consolidation,
        agent_service=agent_service,
        notification_store=notification_store,
        automation_outbox=automation_outbox,
        hook_outbox=hook_outbox,
        oauth_server=oauth_server,
    )


__all__ = ["ProductionApp", "build_production_app"]
