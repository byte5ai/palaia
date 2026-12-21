"""Assembles the gateway: per-vault tool servers, mounted into per-profile
FastMCP instances, served under one Starlette-mountable ASGI surface.

Binding findings this module follows exactly (SPEC-002,
``v3/spikes/gateway/FINDINGS.md``):

- **Profiles are one ``FastMCP()`` instance per profile**, each vault's tool
  server mounted into every profile that includes it (Q2) — FastMCP's own
  ``Visibility`` transform is session-scoped, not path-scoped, so it cannot
  implement per-path tool subsets; only separate instances can.
- **Lifespans are combined explicitly** with
  ``fastmcp.utilities.lifespan.combine_lifespans`` (Q2's "surprise, with a
  fix"): a bare Starlette/FastAPI parent does not propagate its lifespan
  into a mounted sub-app's ``.http_app()``, and a mounted FastMCP app whose
  lifespan never starts hangs on its first request rather than erroring
  loudly.
- **``tool_names`` renames are pre-namespace** (Q4) — handled once, in
  :mod:`palaia_hub.gateway.naming`, not re-derived here.
- Vault tool servers are mounted in-process (no network hop). **External**
  MCP servers (SPEC-302) arrive here as already-built client-backed proxies
  in :class:`UpstreamMount` — created by
  :meth:`palaia_hub.upstream.service.UpstreamService.proxy_for` with
  ``fastmcp.server.create_proxy()``, never the deprecated
  ``FastMCP.as_proxy()`` (Q1). Building them is the async caller's job so
  that this function stays synchronous and, more importantly, so that no
  network round-trip can ever happen inside a profile build.
- **A profile build creates no tool function** (issue #850). FastMCP keeps
  two wrappers and a pydantic ``TypeAdapter`` per tool *function*, in
  module-level caches of 5000 entries, and ``DynamicGateway`` rebuilds
  profiles at runtime. So every tool a profile mounts comes from a server
  built once (the vault servers, :class:`ToolServers`, the admin server) or
  is a module-level function that reads its profile from the server it runs
  on (``memory_status``, ``find_tool``/``invoke_tool``, the MCP App pages).
"""

from __future__ import annotations

from collections.abc import Callable, Mapping, Sequence
from dataclasses import dataclass
from typing import Any

from fastmcp import FastMCP
from fastmcp.server.auth import TokenVerifier
from fastmcp.server.middleware import Middleware
from fastmcp.utilities.lifespan import combine_lifespans
from starlette.types import ASGIApp

from ..agent_rules.service import AgentRulesService
from ..auth.usage import ClientUsageStore, UsageMiddleware, memory_tool_actions
from ..credentials.service import CredentialService
from ..credentials.tools import build_credentials_server
from ..directory.service import DirectoryService
from ..i18n import Text
from ..messenger.service import MessengerService
from ..stash.service import StashService
from ..telegram.service import TelegramService
from ..upstream.models import UpstreamConfig
from .apps.recall_app import RESOURCE_URI as RECALL_EXPLORER_URI
from .apps.recall_app import render_recall_explorer_html
from .apps.review_app import RESOURCE_URI as REVIEW_QUEUE_URI
from .apps.review_app import render_review_queue_html
from .config import (
    CONSOLIDATION_PROFILE_PATH,
    MODEL_SESSION_PROFILE_PATHS,
    GatewayConfig,
    ProfileConfig,
    VaultMountConfig,
)
from .directory_tools import build_directory_server
from .help_tool import TOOL_NAME as HELP_TOOL
from .help_tool import register_about_palaia
from .memory_tools import (
    build_vault_server,
    memory_habits_block,
    migration_pointer,
    vault_identity_block,
)
from .messenger_tools import build_messenger_server
from .naming import resolve_tool_names
from .rules_tools import build_rules_server
from .semantic_routing import (
    ROUTER_INSTRUCTIONS,
    ROUTER_NAMED_TOOLS,
    build_semantic_routing_server,
)
from .skill_prompt import register_usage_skill
from .stash_tools import build_stash_server
from .status_tool import TOOL_NAME as STATUS_TOOL
from .status_tool import ProfileServer, register_memory_status
from .telegram_tools import build_telegram_server
from .vault_protocol import VaultService

# `combine_lifespans`'s return type is generic over the ASGI app it will be
# called with (FastAPI here, a bare FastMCP app in the spike); typed as
# `Any` at this dataclass boundary rather than re-declaring the precise
# `AbstractAsyncContextManager[...]` shape FastAPI's own overloads expect —
# that shape is exactly what `combine_lifespans` already produces (verified
# against `FastAPI(lifespan=...)` directly; see the module docstring).
Lifespan = Any


@dataclass(frozen=True)
class UpstreamMount:
    """One external MCP server, ready to mount (SPEC-302 deliverable #1).

    ``server`` is the client-backed proxy
    (:func:`fastmcp.server.create_proxy`) whose every tool call is forwarded
    over its own MCP connection to the real upstream. Constructing it costs
    no I/O, and a proxy whose upstream is unreachable mounts perfectly well
    — fastmcp 3.4.7's tool aggregator logs and skips a provider whose
    ``list_tools`` fails, so the profile serves everything else. That is
    exactly the degradation SPEC-302 deliverable #4 asks for.
    """

    config: UpstreamConfig
    server: FastMCP


def upstream_identity_block(config: UpstreamConfig) -> str:
    """The IDENTITY line marking an upstream's tools as somebody else's.

    SPEC-302 deliverable #6: an upstream's own tool descriptions pass
    through untouched, so the profile's instructions are where provenance
    gets stated — in plain language, naming who connected it, so a model
    reading the surface can tell palaia's own memory tools apart from a
    third party's.
    """
    return (
        f"IDENTITY: tools named {config.mount_namespace}_* come from "
        f"{config.display_name} — an outside service, connected by you. palaia "
        "passes their descriptions through unchanged and does not vouch for them."
    )


def help_pointer() -> str:
    """The server-instructions line that sends "what can palaia do?" to
    ``about_palaia`` (issue #746), once per profile."""
    return (
        f"HELP: when the person asks what palaia can do or how one of its features "
        f"works, call {HELP_TOOL} (with a topic for that feature's page)."
    )


#: The most of a server's instructions a client keeps: Claude Code cuts at
#: 4,096 characters and drops the rest without a word (issues #521, #1091;
#: ``tests/gateway/test_server_instructions.py`` names the source).
INSTRUCTIONS_LIMIT = 4096

#: Ends a memory's purpose that had to be shortened in the instructions;
#: ``memory_status`` still returns it whole.
_CUT_PURPOSE = f" … ({STATUS_TOOL} has the rest)"


def _cut(text: str, room: int) -> str:
    """``text`` in at most ``room`` characters, marked where it was cut."""
    if len(text) <= room:
        return text
    if room <= 0:
        return ""
    if room > 2 * len(_CUT_PURPOSE):
        return text[: room - len(_CUT_PURPOSE)].rstrip() + _CUT_PURPOSE
    return text[: room - 1].rstrip() + "…"


def _fit_purposes(purposes: Sequence[str], room: int) -> list[str]:
    """The purposes in ``room`` characters together: a short one stays
    whole, and what it leaves goes to the longer ones in equal shares."""
    fitted = list(purposes)
    left = max(0, room)
    order = sorted(range(len(purposes)), key=lambda i: len(purposes[i]))
    for done, index in enumerate(order):
        share = left // (len(order) - done)
        fitted[index] = _cut(purposes[index], share)
        left -= len(fitted[index])
    return fitted


def profile_instructions(
    vaults: Sequence[VaultMountConfig],
    upstreams: Sequence[UpstreamConfig],
    *,
    agent_facing: bool,
    lead: str | None = None,
    rules_block: str | None = None,
) -> str | None:
    """What a client connecting to a profile is told at ``initialize``.

    One IDENTITY line per memory, then (for a profile an agent talks to)
    how to use a memory (#1061), where to look up what palaia can do (#746)
    and the migration guide (#744), then one IDENTITY line per outside
    service. ``lead`` comes first: the semantic router's own explanation.
    ``rules_block`` (SPEC-710) is the owner's general rules for agents,
    after the memory habits; only for a profile an agent talks to.

    A client may keep only the first :data:`INSTRUCTIONS_LIMIT` characters
    (issue #1091): the memories' purposes, which their owners write and
    which have no length limit, get the room the rest leaves, so a long
    purpose can never push the rules out.
    """
    fixed: list[str] = [lead] if lead else []
    if vaults and agent_facing:
        fixed.append(memory_habits_block())
    # SPEC-710: the owner's general rules for agents, early (a client that
    # cuts keeps the start) and never squeezed: the purposes give way.
    if rules_block and agent_facing:
        fixed.append(rules_block)
    if vaults and agent_facing:
        fixed += [help_pointer(), migration_pointer(vaults)]
    tail = [upstream_identity_block(u) for u in upstreams]
    if not vaults and not fixed and not tail:
        return None
    blocks = [*fixed, *(vault_identity_block(v, "") for v in vaults), *tail]
    # Each memory's purpose sits after its "IDENTITY: … vault." plus a space.
    room = INSTRUCTIONS_LIMIT - len("\n\n".join(blocks)) - len(vaults)
    purposes = _fit_purposes([v.purpose for v in vaults], room)
    identity = [vault_identity_block(v, p) for v, p in zip(vaults, purposes, strict=True)]
    head = [lead] if lead else []
    return "\n\n".join([*head, *identity, *fixed[len(head) :], *tail])


class GatewayConfigError(ValueError):
    """Raised when ``build_gateway`` is given a config it cannot satisfy.

    Distinct from :class:`pydantic.ValidationError` (which
    :class:`~palaia_hub.gateway.config.GatewayConfig` itself already raises
    for structurally invalid config): this is raised for a config that is
    structurally valid but references a vault key with no corresponding
    entry in the ``vault_services`` mapping passed to ``build_gateway``.

    The message is a ``str`` or a :class:`~palaia_hub.i18n.Text`; ``str(error)``
    puts it into the language current at that moment (English outside a
    request), :attr:`message` is what to keep to show later.
    """

    def __init__(self, message: str | Text) -> None:
        super().__init__(message)
        self.message = message


@dataclass
class GatewayASGI:
    """The gateway's mountable surface: one ASGI app per profile path, plus
    their combined lifespan.

    ``mounts`` keys are full paths (``/mcp/<profile.path>``) ready to hand
    to ``Starlette``'s or FastAPI's ``Mount``/``app.mount()``. ``lifespan``
    MUST be passed into whatever ASGI application these are mounted under —
    see the module docstring's second bullet — or the mounted apps hang on
    their first request rather than erroring.
    """

    mounts: dict[str, ASGIApp]
    lifespan: Lifespan
    profile_servers: dict[str, FastMCP]
    vault_servers: dict[str, FastMCP]


class ToolServers:
    """The hub-wide tool families a gateway mounts, each server built once.

    Stash (SPEC-301), session directory (SPEC-402), messenger (SPEC-403) and
    Telegram (issue #411) tools are closures over their service. FastMCP
    caches a wrapper and a pydantic ``TypeAdapter`` per tool function (5000
    entries per cache), so building these servers anew in every profile
    build handed it a fresh set of closures on every runtime rebuild — every
    profile edit, marketplace install, and every time an external server went
    up or down — and a long-running hub grew with each one (issue #850).
    Built here once, they are mounted into every profile that asks for them,
    exactly as the vault servers already are.

    A family whose service is ``None`` has no server: a profile with the flag
    set mounts nothing ("flag ahead of the service", see
    :func:`build_gateway`). The Telegram tools are one server per profile
    path, because the path is the identity the connector's outbound grant is
    keyed by — and per messenger flag, because only a profile with the
    messenger on gets its channel session's envelopes (issue #1084): at most
    two per path.
    """

    def __init__(
        self,
        *,
        stash_service: StashService | None = None,
        directory_service: DirectoryService | None = None,
        messenger_service: MessengerService | None = None,
        telegram_service: TelegramService | None = None,
        credential_service: CredentialService | None = None,
        agent_rules_service: AgentRulesService | None = None,
    ) -> None:
        self._stash_service = stash_service
        self._agent_rules_service = agent_rules_service
        self._rules: FastMCP | None = None
        self._credential_service = credential_service
        self._credentials: dict[str, FastMCP] = {}
        self._directory_service = directory_service
        self._messenger_service = messenger_service
        self._telegram_service = telegram_service
        self._stash: FastMCP | None = None
        self._directory: FastMCP | None = None
        self._messenger: FastMCP | None = None
        self._telegram: dict[tuple[str, bool], FastMCP] = {}
        #: Profile path → whether its latest build has the messenger on. A
        #: Telegram server built for the messenger asks this before each
        #: inbox read, so a wait in flight stops reading mail once the owner
        #: switched the messenger off (issue #1193).
        self._messenger_on: dict[str, bool] = {}

    def rules(self) -> FastMCP | None:
        """SPEC-710: the agent-facing ``rules_briefing`` tool and prompt."""
        if self._rules is None and self._agent_rules_service is not None:
            self._rules = build_rules_server(self._agent_rules_service)
        return self._rules

    def rules_digest(self) -> str | None:
        """SPEC-710: the general rules for the server instructions, as of now
        (a change of them rebuilds every profile, see ``palaia_hub.app``)."""
        if self._agent_rules_service is None:
            return None
        return self._agent_rules_service.digest()

    def stash(self) -> FastMCP | None:
        if self._stash is None and self._stash_service is not None:
            self._stash = build_stash_server(self._stash_service)
        return self._stash

    def directory(self) -> FastMCP | None:
        if self._directory is None and self._directory_service is not None:
            self._directory = build_directory_server(self._directory_service)
        return self._directory

    def messenger(self) -> FastMCP | None:
        if self._messenger is None and self._messenger_service is not None:
            self._messenger = build_messenger_server(self._messenger_service)
        return self._messenger

    def note_profile(self, profile_path: str, *, messenger: bool) -> None:
        """Record what the profile being built now has on (issue #1193)."""
        self._messenger_on[profile_path] = messenger

    def messenger_on(self, profile_path: str) -> Callable[[], bool]:
        """Whether ``profile_path``'s latest build has the messenger on,
        asked when called."""
        return lambda: self._messenger_on.get(profile_path, False)

    def telegram(self, profile_path: str, *, messenger: bool = False) -> FastMCP | None:
        if self._telegram_service is None:
            return None
        key = (profile_path, messenger)
        server = self._telegram.get(key)
        if server is None:
            server = build_telegram_server(
                self._telegram_service,
                profile=profile_path,
                messenger=messenger,
                messenger_now=self.messenger_on(profile_path),
            )
            self._telegram[key] = server
        return server

    def credentials(self, profile_path: str) -> FastMCP | None:
        """The credential tools (SPEC-705) for a profile granted a credential.

        ``None`` while no credential is granted to the profile: the owner
        chooses which AI-app connections get the tools by granting them a
        credential, and a grant change rebuilds the profile.
        """
        service = self._credential_service
        if service is None or profile_path not in service.profiles_with_grants():
            return None
        server = self._credentials.get(profile_path)
        if server is None:
            server = build_credentials_server(service, profile=profile_path)
            self._credentials[profile_path] = server
        return server

    def forget_profile(self, profile_path: str) -> None:
        """Drop what was built for a profile path that no longer exists.

        Its credential grants go too (SPEC-705): they are kept by path, and a
        connection created later under the same path is a new one, which
        must not inherit what the owner granted the deleted one.
        """
        for messenger in (False, True):
            self._telegram.pop((profile_path, messenger), None)
        self._messenger_on.pop(profile_path, None)
        self._credentials.pop(profile_path, None)
        if self._credential_service is not None:
            self._credential_service.forget_profile(profile_path)


def _build_vault_servers(
    config: GatewayConfig, vault_services: Mapping[str, VaultService]
) -> dict[str, FastMCP]:
    missing = [v.key for v in config.vaults if v.key not in vault_services]
    if missing:
        raise GatewayConfigError(
            f"gateway config references vault key(s) {missing} with no matching "
            "entry in vault_services; every configured vault needs a backing "
            "VaultService (a FakeVaultService for tests, a real adapter once "
            "SPEC-102/113 land)"
        )
    return {
        vault.key: build_vault_server(vault, vault_services[vault.key]) for vault in config.vaults
    }


def _build_profile_server(
    profile: ProfileConfig,
    config: GatewayConfig,
    vault_servers: Mapping[str, FastMCP],
    auth: TokenVerifier | None,
    middleware: Sequence[Middleware] = (),
    *,
    tool_servers: ToolServers | None = None,
    upstream_mounts: Mapping[str, UpstreamMount] | None = None,
    vault_services: Mapping[str, VaultService] | None = None,
    client_usage: ClientUsageStore | None = None,
    admin_server: FastMCP | None = None,
) -> FastMCP:
    tools = tool_servers if tool_servers is not None else ToolServers()
    tools.note_profile(profile.path, messenger=profile.messenger)
    # SPEC-302 deliverable #6, second half of the fence: `ProfileConfig`
    # already refuses to *hold* upstreams on the curator path, so reaching
    # this line means a caller built the profile some other way. Fail
    # closed and loudly rather than mount anything.
    if profile.path in MODEL_SESSION_PROFILE_PATHS and profile.upstreams:
        raise GatewayConfigError(
            "refusing to mount an external server on the curator's tool set: the "
            "curator runs a model over your own notes, and an outside tool in "
            f"that session could exfiltrate them (asked for: {sorted(profile.upstreams)})"
        )
    # SPEC-403 deliverable #4, the same fence for the messenger: no message
    # channel — in or out — inside the curator's unattended session. Also
    # refused by `ProfileConfig` itself; this is the half that holds even if
    # a future caller constructs the profile some other way.
    # Issue #411, the same fence for the Telegram connector: the curator
    # never gets a channel to a person outside this hub. `ProfileConfig`
    # already refuses to hold the flag on that path; this is the second half.
    if profile.path in MODEL_SESSION_PROFILE_PATHS and profile.telegram:
        raise GatewayConfigError(
            "refusing to mount Telegram tools on the curator's tool set: it runs a "
            "model over the operator's own notes unattended, and a channel that "
            "reaches people outside this hub is an exfiltration path"
        )
    if profile.path in MODEL_SESSION_PROFILE_PATHS and profile.messenger:
        raise GatewayConfigError(
            "refusing to mount messenger tools on the curator's tool set: the curator "
            "runs a model over your own notes unattended, and a message channel "
            "there is both a way out for their content and a way in for somebody "
            "else's instructions."
        )
    # `mount()` does not propagate a mounted server's `instructions` to its
    # parent, so a real client connecting to this profile would otherwise
    # see none at all (SPEC-105 deliverable #4: "server instructions with
    # an IDENTITY line per vault"). Compose one IDENTITY block per mounted
    # vault into *this* server's own instructions instead.
    vault_configs = [config.vault(key) for key in profile.vaults]
    # Only upstreams the caller actually built a proxy for are mounted: a
    # disabled or unreachable one is simply absent from `upstream_mounts`,
    # which is how a down external server degrades to absent tools instead
    # of a broken profile (SPEC-302 deliverable #4).
    mounted_upstreams = [
        (upstream_mounts or {})[key] for key in profile.upstreams if key in (upstream_mounts or {})
    ]
    # Issue #1061: how to use a memory, once per profile, right after the
    # IDENTITY lines (a client that cuts long instructions keeps the start);
    # then where to look up what palaia can do (#746), and the migration
    # guide (#744). Not on a model session's path (the curator, SPEC-702's
    # consolidation): it curates, never answers a person, saves what it
    # learned or imports.
    agent_facing = profile.path not in MODEL_SESSION_PROFILE_PATHS
    upstream_configs = [m.config for m in mounted_upstreams]
    # Issue #1095: one consolidation profile serves every run, but a run reads
    # one memory (SPEC-702), so its instructions name none: every session
    # would otherwise learn the names and purposes of all memories mounted.
    # The run's own prompt says which memory it consolidates.
    named_vaults = vault_configs if profile.path != CONSOLIDATION_PROFILE_PATH else []
    rules_block = tools.rules_digest() if agent_facing else None
    instructions = profile_instructions(
        named_vaults, upstream_configs, agent_facing=agent_facing, rules_block=rules_block
    )
    # `auth` (SPEC-108): a TokenVerifier here makes FastMCP wrap this
    # profile's HTTP endpoint in its own RequireAuthMiddleware/
    # BearerAuthBackend — every request needs a bearer token this verifier
    # accepts, with a missing/invalid one getting FastMCP's own RFC
    # 6750-compliant 401 + WWW-Authenticate. `None` (the default) preserves
    # this SPEC's exact prior behavior: no auth at all, same as before this
    # parameter existed.
    server = ProfileServer(
        profile=profile.path,
        vaults=vault_configs,
        vault_services=vault_services,
        name=f"palaia-gateway-{profile.path}",
        instructions=instructions,
        auth=auth,
    )
    # `middleware` (SPEC-206): per-profile request middleware, applied here
    # rather than after the fact, so a profile *rebuilt* at runtime
    # (DynamicGateway) never comes back without the policy it was mounted
    # with. Empty (the default) leaves the server exactly as before.
    for item in middleware:
        server.add_middleware(item)
    # Issue #524: count this profile's memory lookups and saves per client,
    # so the owner can see whether agents use their memory at all.
    if (
        client_usage is not None
        and vault_configs
        and profile.path not in MODEL_SESSION_PROFILE_PATHS
    ):
        server.add_middleware(
            UsageMiddleware(
                client_usage,
                memory_tool_actions([(v.namespace, v.tool_renames) for v in vault_configs]),
            )
        )
    for vault_config in vault_configs:
        tool_names = resolve_tool_names(vault_config.namespace, vault_config.tool_renames)
        server.mount(
            vault_servers[vault_config.key],
            namespace=vault_config.namespace,
            tool_names=tool_names or None,
        )
    # Issue #524: one un-namespaced `memory_status` per profile, so an agent
    # can check which memories it may use instead of guessing. Not on the
    # curator profile, whose middleware would refuse it anyway.
    if vault_configs and profile.path not in MODEL_SESSION_PROFILE_PATHS:
        register_memory_status(server)
        # Issue #746: palaia's own docs, for "what can palaia do?".
        register_about_palaia(server)
        # Issue #1074: the palaia-memory skill as an MCP prompt and resource,
        # so a connected app has it without a manual install.
        register_usage_skill(server)
    # `profile.stash` (SPEC-301): mount the stash tool family's five tools
    # (unnamespaced — see gateway/stash_tools.py's module docstring) into
    # *this* profile too, alongside its vaults, so one MCP connection
    # carries both. No hub-wide stash configured at all silently mounts
    # nothing, same as a profile with `stash: false` — a profile never fails
    # to build just because the flag is set ahead of the service existing.
    if profile.stash and (stash_server := tools.stash()) is not None:
        server.mount(stash_server)
    # SPEC-710: the rules briefing, on every profile an agent talks to — the
    # pull fallback for an app no briefing was pushed to. Never on a model
    # session's path: the curator and consolidation answer no person.
    if agent_facing and (rules_server := tools.rules()) is not None:
        server.mount(rules_server)
    # `profile.directory` (SPEC-402): same opt-in shape as stash above — no
    # hub-wide directory configured at all silently mounts nothing, so a
    # profile with `directory: true` ahead of the service existing never
    # fails to build.
    if profile.directory and (directory_server := tools.directory()) is not None:
        server.mount(directory_server)
    # `profile.messenger` (SPEC-403): same opt-in shape again. The curator
    # path is already fenced off above, so reaching here means this is an
    # ordinary profile a client connects to.
    if profile.messenger and (messenger_server := tools.messenger()) is not None:
        server.mount(messenger_server)
    # `profile.telegram` (issue #411): same opt-in shape again, with one
    # difference that matters — the tools are built *for this profile path*,
    # because the path is the identity the connector's outbound grant is
    # keyed by. There is no ambient caller here; a profile can only ever
    # send as itself.
    # Its channel wait carries messenger envelopes only where the messenger
    # is on too (issue #1084): built per flag, not decided by the token.
    if (
        profile.telegram
        and (telegram_server := tools.telegram(profile.path, messenger=profile.messenger))
        is not None
    ):
        server.mount(telegram_server)
    # SPEC-705: the credential tools, on every profile the owner granted a
    # credential to — never on the curator's, whose unattended session must
    # not reach the outside world, and never on a profile that checks no
    # access token: the tools call as the profile, so the profile must know
    # who is calling. Its verifier is what pins a token to this one path
    # (`oauth.verifier`'s audience, `auth.verifier`'s token record), and
    # each tool checks a verified token is present on every call as well.
    if (
        profile.path not in MODEL_SESSION_PROFILE_PATHS
        and auth is not None
        and (credentials_server := tools.credentials(profile.path)) is not None
    ):
        server.mount(credentials_server)
    # SPEC-302: external servers, namespaced and renamable exactly like a
    # vault's tool family. `tool_names` values are pre-namespace (FINDINGS
    # Q4) — the one composition rule `gateway.naming` owns, applied here
    # through the same helper the vault mounts use.
    for mount in mounted_upstreams:
        renames = resolve_tool_names(mount.config.mount_namespace, mount.config.tool_renames)
        server.mount(
            mount.server,
            namespace=mount.config.mount_namespace,
            tool_names=renames or None,
        )

    # `profile.hidden_tools` (SPEC-305 deliverable #3): a global (not
    # session-scoped) `Provider.disable()` transform on *this profile's own*
    # `FastMCP` instance — every profile already gets its own instance (the
    # SPEC-002 finding this module's docstring opens with), so this hides a
    # tool from exactly this profile's `tools/list` and refuses it on call,
    # without touching the shared vault tool server another profile might
    # also mount. `disable()` only ever marks a `model_copy` of the
    # component (see fastmcp.server.transforms.visibility) — the mounted
    # vault/stash servers' own tool objects are never mutated. Applied
    # after every mount (vaults, stash, upstreams), since the names it
    # hides are final post-namespace names.
    # SPEC-703: the admin tools, on every profile but the curator's. Each
    # one carries its own auth check (`palaia_hub.admin.guard`), so a
    # connection without `hub:admin` neither lists nor calls them; mounted
    # before `hidden_tools`, so the owner can still hide some per profile.
    # SPEC-704: nor on a palaia agent's: the dynamic gateway passes no
    # admin server for a profile an agent owns (`DynamicGateway.is_agent_profile`).
    if admin_server is not None and profile.path not in MODEL_SESSION_PROFILE_PATHS:
        server.mount(admin_server)
    if profile.hidden_tools:
        server.disable(names=set(profile.hidden_tools))
    _attach_app_resources(server)
    # `profile.semantic_routing` (SPEC-305 deliverable #4): swap the profile
    # actually served for a slim `find_tool`/`invoke_tool` router backed by
    # this full server. Built last, so the router always reflects every
    # vault/stash/hidden-tool decision already applied above.
    if profile.semantic_routing:
        # Issue #1091: the router stands in for every tool named in the
        # profile's instructions, so it carries those instructions too,
        # after saying how to reach a tool through its search.
        router = build_semantic_routing_server(
            profile,
            server,
            instructions=profile_instructions(
                named_vaults,
                upstream_configs,
                agent_facing=agent_facing,
                rules_block=rules_block,
                lead=(
                    f"{ROUTER_INSTRUCTIONS} {ROUTER_NAMED_TOOLS}"
                    if vault_configs or upstream_configs
                    else ROUTER_INSTRUCTIONS
                ),
            ),
        )
        # The router is what such a profile serves; it lists no tools of its
        # own, but the skill (#1074) is served on it all the same.
        if vault_configs and profile.path not in MODEL_SESSION_PROFILE_PATHS:
            register_usage_skill(router)
        return router
    return server


def _attach_app_resources(server: FastMCP) -> None:
    """Register the recall-explorer/review-queue MCP App pages once per
    profile (SPEC-208 deliverable #1).

    Every vault mounted into this profile shares the exact same two ``ui://``
    resources (their ``search``/``recall``/``review_queue`` tools all point
    at the same literal URI, set in :mod:`palaia_hub.gateway.memory_tools` —
    the per-call data, not the static page, is what varies per vault; see
    ``gateway/apps/recall_app.py``'s docstring). Registering them here,
    once per profile, rather than inside :func:`~.memory_tools.
    build_vault_server` (called once per *vault*), is what avoids mounting
    the identical resource URI twice when a profile includes more than one
    vault — ``server.mount()`` would otherwise aggregate two providers each
    claiming the same URI.

    The two functions are module-level, so a rebuilt profile registers the
    same two again (see the module docstring's last bullet).
    """
    server.resource(RECALL_EXPLORER_URI, name="recall_explorer_app")(_recall_explorer_resource)
    server.resource(REVIEW_QUEUE_URI, name="review_queue_app")(_review_queue_resource)


def _recall_explorer_resource() -> str:
    return render_recall_explorer_html()


def _review_queue_resource() -> str:
    return render_review_queue_html()


def build_gateway(
    config: GatewayConfig,
    vault_services: Mapping[str, VaultService],
    *,
    token_verifiers: Mapping[str, TokenVerifier] | None = None,
    profile_middleware: Mapping[str, Sequence[Middleware]] | None = None,
    stash_service: StashService | None = None,
    upstream_mounts: Mapping[str, UpstreamMount] | None = None,
    directory_service: DirectoryService | None = None,
    messenger_service: MessengerService | None = None,
    telegram_service: TelegramService | None = None,
    client_usage: ClientUsageStore | None = None,
    admin_server: FastMCP | None = None,
    agent_rules_service: AgentRulesService | None = None,
) -> GatewayASGI:
    """Build the full gateway from a validated config and its backing services.

    Args:
        config: the validated gateway shape.
        vault_services: backing service per configured vault key.
        token_verifiers: optional per-profile-path :class:`TokenVerifier`
            (SPEC-108 — see :func:`palaia_hub.auth.wiring.
            build_profile_verifiers`). A profile whose path has no entry
            here is mounted with no auth at all, exactly as before this
            parameter existed; a profile with an entry requires every
            request to present a bearer token that verifier accepts.
        profile_middleware: optional per-profile-path fastmcp middleware
            (SPEC-206 — see :func:`palaia_hub.curator.profile.
            curator_profile_middleware`). Attached while the profile's
            server is built, so a later rebuild of that profile carries the
            same middleware. A profile with no entry is built exactly as
            before this parameter existed.
        stash_service: the hub-wide stash (SPEC-202), mounted into any
            profile whose ``stash`` flag is set (SPEC-301). ``None`` (the
            default) leaves every profile exactly as before this parameter
            existed, even one with ``stash: true`` — the flag only takes
            effect once a service exists to back it.
        directory_service: the hub-wide session directory (SPEC-402),
            mounted into any profile whose ``directory`` flag is set — same
            "flag ahead of the service" contract as ``stash_service``.
        messenger_service: the hub-wide messenger (SPEC-403), mounted into
            any profile whose ``messenger`` flag is set — same contract
            again. Never onto the curator profile: that combination is
            refused, both here and by ``ProfileConfig`` itself.
        telegram_service: the hub-wide Telegram connector (issue #411),
            mounted into any profile whose ``telegram`` flag is set — same
            contract again, and never onto the curator. The tools are built
            per profile path, because that path is what the connector's
            outbound grant is keyed by.
        agent_rules_service: the agent rules (SPEC-710): the
            ``rules_briefing`` tool and the general rules in the server
            instructions of every profile an agent talks to. ``None`` (the
            default) adds neither.
        admin_server: the admin tools (SPEC-703, :class:`palaia_hub.admin.
            AdminToolkit`'s ``server``), mounted into every profile but the
            curator's. ``None`` (the default) mounts none.
        upstream_mounts: external MCP servers ready to mount (SPEC-302),
            keyed by upstream key — built by the async caller via
            :meth:`palaia_hub.upstream.service.UpstreamService.proxy_for`.
            A profile's ``upstreams`` entry with no key here contributes no
            tools, which is how a switched-off or unreachable server
            degrades. ``None`` (the default) leaves every profile exactly as
            before this parameter existed.

    Raises :class:`GatewayConfigError` if a configured vault has no entry in
    ``vault_services``. Structural config problems (duplicate keys, unknown
    references between profiles and vaults) are already rejected by
    :class:`GatewayConfig`'s own validators before this function is reached.
    """
    vault_servers = _build_vault_servers(config, vault_services)
    tool_servers = ToolServers(
        stash_service=stash_service,
        directory_service=directory_service,
        messenger_service=messenger_service,
        telegram_service=telegram_service,
        agent_rules_service=agent_rules_service,
    )

    mounts: dict[str, ASGIApp] = {}
    profile_servers: dict[str, FastMCP] = {}
    lifespans: list[Lifespan] = []
    for profile in config.profiles:
        auth = (token_verifiers or {}).get(profile.path)
        middleware = (profile_middleware or {}).get(profile.path, ())
        server = _build_profile_server(
            profile,
            config,
            vault_servers,
            auth,
            middleware,
            tool_servers=tool_servers,
            upstream_mounts=upstream_mounts,
            vault_services=vault_services,
            client_usage=client_usage,
            admin_server=admin_server,
        )
        profile_servers[profile.path] = server
        asgi_app = server.http_app(path="/")
        mounts[f"/mcp/{profile.path}"] = asgi_app
        lifespans.append(asgi_app.lifespan)

    # combine_lifespans() with zero lifespans (an empty profiles list) is a
    # valid no-op combined lifespan — no special-casing needed.
    combined_lifespan: Lifespan = combine_lifespans(*lifespans)

    return GatewayASGI(
        mounts=mounts,
        lifespan=combined_lifespan,
        profile_servers=profile_servers,
        vault_servers=vault_servers,
    )


__all__ = [
    "GatewayASGI",
    "GatewayConfigError",
    "ToolServers",
    "UpstreamMount",
    "build_gateway",
    "help_pointer",
    "upstream_identity_block",
]
