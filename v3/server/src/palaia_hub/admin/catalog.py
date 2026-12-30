"""The admin tool families of SPEC-703, and the routes no tool stands for.

Each family is a function returning :class:`~palaia_hub.admin.tools.
AdminToolSpec` objects. Most tools stand for exactly one dashboard route
(:func:`~palaia_hub.admin.tools.route_tool`): their arguments are that
route's own request model, so a field added to the route reaches the tool
too. A few combine routes the dashboard also uses together — an add-on is
installed with a consent token and the install call; an import is previewed,
then applied — and a few summarize (status, connections, settings).

:data:`ROUTE_EXCEPTIONS` is SPEC-703 principle 1's "short, justified
exception list": every mutating route of the hub has a tool here or a line
there, and ``tests/admin/test_parity.py`` turns red for a route with
neither.
"""

from __future__ import annotations

import asyncio
import base64
import binascii
import dataclasses
import hashlib
import json
from collections.abc import Mapping, Sequence
from datetime import UTC, datetime
from typing import TYPE_CHECKING, Any, get_args

from ..agent_rules.routes import (
    HookBody as AgentHookBody,
)
from ..agent_rules.routes import (
    ImportBody as AgentRulesImportBody,
)
from ..agent_rules.routes import (
    NewProjectBody as AgentProjectCreateBody,
)
from ..agent_rules.routes import (
    PreviewBody as AgentRulesPreviewBody,
)
from ..agent_rules.routes import (
    ProjectBody as AgentProjectBody,
)
from ..agent_rules.routes import (
    RestoreBody as AgentRestoreBody,
)
from ..agent_rules.routes import (
    RuleBody as AgentRuleBody,
)
from ..agent_rules.routes import (
    SettingsBody as AgentRulesSettingsBody,
)
from ..agent_rules.routes import (
    TextBody as AgentTextBody,
)
from ..agents.api import CreateAgentRequest, TestAgentRequest, UpdateAgentRequest
from ..agents.api import SetEnabledRequest as AgentEnabledRequest
from ..aitools.agent_sign_in import screen_text
from ..aitools.api import ModelUpdate, SignInCodeIn
from ..aitools.model_settings import api_key_secret_name
from ..auth.routes import CreateTokenRequest, HubAdminRequest
from ..auth.scopes import HUB_ADMIN_SCOPE
from ..automations.routes import (
    CreateAutomationRequest,
    TestFireRequest,
    UpdateAutomationRequest,
)
from ..automations.routes import SetEnabledRequest as AutomationEnabledRequest
from ..consolidation.models import ConsolidationSettings
from ..credentials.api import CreateCredentialRequest
from ..dashboard_api import CreateVaultRequest, PromoteRequest, ReviewDecisionRequest
from ..gateway.api import (
    CreateGatewayProfileRequest,
    UpdateGatewayProfileRequest,
    UpdateGatewayVaultRequest,
)
from ..hooks.routes import CreateHookRequest
from ..hooks.routes import SetEnabledRequest as HookEnabledRequest
from ..import_api import ImportJobIn
from ..importers.jobs import MAX_CHUNK_BYTES
from ..importers.registry import NoSourceDetectedError, source_names
from ..market.api import SOURCES as MARKET_SOURCES
from ..market.install import InstallRequest, SettingsRequest
from ..market.models import ManualEntryCreate
from ..messenger_api import SendAsOwnerRequest
from ..modes.api import SelfTestRequest, TunnelRequest
from ..netroute.common import PROXY_PASSWORD_SECRET, ROUTE_SECRETS
from ..oauth.sign_ins_api import SignInAdminRequest, SignOutRequest
from ..stash_api import SetBody
from ..targets.models import NAME_RE as TARGET_NAME_RE
from ..targets.models import TargetKind
from ..targets.routes import SetEnabledRequest as TargetEnabledRequest
from ..targets.routes import TargetRequest
from ..targets.routes import TestRequest as TargetTestRequest
from ..telegram.dashboard_api import BotCreate, BotUpdate, GrantUpdate
from ..telegram.models import TelegramRoute
from ..update import UPDATE_DOCS_URL
from ..update_api import UpdateInstallIn
from ..upstream.api import ConnectUpstreamRequest, SecretPutRequest, UpdateUpstreamRequest
from ..vault_remote_api import LegacySecretIn, VaultRemoteIn
from .guard import AdminCaller
from .settings import (
    NETWORK_ADDON_PREFIX,
    Setting,
    mode_settings,
    network_addon_setting,
    network_addon_settings,
    network_read,
    network_settings,
    settings_by_key,
    timezone_settings,
    update_settings,
)
from .tools import (
    CONFIRM_ARG,
    CONFIRM_SCHEMA,
    AdminToolError,
    AdminToolSpec,
    CallContext,
    RouteRef,
    body_schema,
    object_schema,
    route_tool,
    string_param,
)

if TYPE_CHECKING:  # pragma: no cover - typing only
    from .tools import AdminToolkit

#: Mutating routes no admin tool stands for, each with the reason. SPEC-703:
#: "browser-only flows such as OAuth callbacks, setup-page-only steps".
ROUTE_EXCEPTIONS: dict[tuple[str, str], str] = {
    # SPEC-710: the palaia program on a signed-in computer reads what it serves
    # and reports what it did, with its device key; no person's tool stands in.
    ("POST", "/gateway/v1/agents/briefing"): (
        "SPEC-710: the device protocol, read by the palaia program with its device key."
    ),
    ("POST", "/gateway/v1/agents/sync"): (
        "SPEC-710: the device protocol, read by the palaia program with its device key."
    ),
    ("POST", "/gateway/v1/agents/report"): (
        "SPEC-710: the device protocol, a computer's own report of its files and hooks."
    ),
    ("POST", "/api/vaults/{vault_key}/reset"): (
        "Deletes everything in a memory for good; only a person does that, in the dashboard."
    ),
    ("POST", "/api/vaults/{vault_key}/notes/delete"): (
        "Many notes at once, picked by a person in the dashboard; an app has the memory's "
        "own delete tool, one note per call."
    ),
    ("POST", "/api/vaults/{vault_key}/notes/move"): (
        "Many notes at once, picked by a person in the dashboard; an app has the memory's "
        "own move tool, one note per call."
    ),
    # SPEC-705: the backup password is never accepted or returned by any MCP
    # tool; MCP only reports whether one is set (palaia_status).
    ("PUT", "/api/backup/password"): (
        "Sets the backup password; SPEC-705 keeps every backup password out of MCP, "
        "so only the owner types it, in the dashboard or on the server."
    ),
    ("POST", "/api/backup/password/change"): (
        "Changes the backup password; SPEC-705 keeps every backup password out of MCP, "
        "so only the owner types it, in the dashboard or on the server."
    ),
    ("POST", "/api/backup/password/replace"): (
        "Replaces a lost backup password with a new key; SPEC-705 keeps every backup "
        "password out of MCP, so only the owner types it."
    ),
    ("POST", "/api/vaults/{vault_key}/import/live"): (
        "Prepares an import that reads a connected server (issue #1301); the owner connects "
        "and signs in to it in the browser, and reading it can outlast a tool call. The "
        "migration guide sends the user to Memories > Import for it."
    ),
    ("PUT", "/api/import/jobs/{job_id}/access-key"): (
        "Replaces the access key of an import that reads a service (issue #1340): a secret, "
        "which stays out of MCP, so only the owner types it."
    ),
    ("DELETE", "/api/import/jobs/{job_id}"): (
        "Cancels an import job the dashboard prepared but did not start; "
        "palaia_memory_import starts the job its own preview prepared, and one the user "
        "does not confirm is cleaned up after 14 days."
    ),
    ("POST", "/api/auth/owner"): (
        "Creates the owner account during first-run setup and signs that browser in; "
        "only the setup page, in the owner's browser, does that."
    ),
    ("PUT", "/api/setup"): (
        "Remembers the first-run setup page's own progress (goal, finished, skipped "
        "steps); it changes nothing in how palaia runs."
    ),
    ("PUT", "/api/notices/{key}"): (
        "Remembers that a one-time Overview notice was dismissed (issue #1201); "
        "it changes nothing in how palaia runs, and only the dashboard shows those notices."
    ),
    ("POST", "/api/agents/_preview"): (
        "Summarizes an agent without changing anything; palaia_agent_create and "
        "palaia_agent_update show that summary before their confirm."
    ),
    ("POST", "/oauth/authorize"): (
        "The owner's answer on the browser consent page; an app must never answer it for itself."
    ),
    ("POST", "/oauth/login"): "The browser sign-in form of the owner.",
    ("POST", "/oauth/logout"): "Signs the owner's browser out of the dashboard.",
    ("POST", "/oauth/register"): (
        "OAuth protocol: an app registers itself while connecting; not a dashboard action."
    ),
    ("POST", "/oauth/token"): ("OAuth protocol: an app exchanges its sign-in for access tokens."),
    ("POST", "/oauth/revoke"): (
        "OAuth protocol: an app gives back its own sign-in. The owner's way is "
        "palaia_sign_in_revoke."
    ),
    ("POST", "/api/ws-tickets"): (
        "Hands the dashboard a one-time ticket for opening one of its own WebSockets "
        "(an add-on's screen, an AI tool's sign-in terminal); it changes nothing, and an "
        "app has no screen to open. An app signs an AI tool in with "
        "palaia_ai_tool_sign_in, which answers with the link and the code."
    ),
    ("PUT", "/api/credentials/{name}/value"): (
        "SPEC-705: a credential's value is typed only into the dashboard's form; no MCP tool "
        "accepts or returns one. palaia_credential_prepare answers with the link to that form."
    ),
    ("PATCH", "/api/credentials/{name}"): (
        "SPEC-705: a credential's value, where it may be sent, who may use it, its rules "
        "and pausing are set only in the dashboard, so no AI app, even one with admin "
        "rights, can widen what it may use. palaia_credential_prepare creates the shape."
    ),
    ("PUT", "/api/credentials/{name}/grants"): (
        "SPEC-705: a credential's value, where it may be sent, who may use it, its rules "
        "and pausing are set only in the dashboard, so no AI app, even one with admin "
        "rights, can widen what it may use. palaia_credential_prepare creates the shape."
    ),
    ("PUT", "/api/credentials/{name}/rules"): (
        "SPEC-705: a credential's value, where it may be sent, who may use it, its rules "
        "and pausing are set only in the dashboard, so no AI app, even one with admin "
        "rights, can widen what it may use. palaia_credential_prepare creates the shape."
    ),
    ("PUT", "/api/credentials/{name}/paused"): (
        "SPEC-705: a credential's value, where it may be sent, who may use it, its rules "
        "and pausing are set only in the dashboard, so no AI app, even one with admin "
        "rights, can widen what it may use. palaia_credential_prepare creates the shape."
    ),
    ("DELETE", "/api/credentials/{name}"): (
        "SPEC-705: a credential's value, where it may be sent, who may use it, its rules "
        "and pausing are set only in the dashboard, so no AI app, even one with admin "
        "rights, can widen what it may use. palaia_credential_prepare creates the shape."
    ),
    ("POST", "/gateway/v1/forward"): (
        "SPEC-705: the device protocol (a signed-in device's key, not an admin session); "
        "an AI app calls an API with palaia_api_request."
    ),
    ("PUT", "/gateway/v1/forward"): "SPEC-705: the device protocol, as POST /gateway/v1/forward.",
    ("PATCH", "/gateway/v1/forward"): (
        "SPEC-705: the device protocol, as POST /gateway/v1/forward."
    ),
    ("DELETE", "/gateway/v1/forward"): (
        "SPEC-705: the device protocol, as POST /gateway/v1/forward."
    ),
    ("POST", "/api/devices/sign-ins/{user_code}/approve"): (
        "The owner's answer when a computer asks to use the saved credentials; like the "
        "browser consent page, an app must never let a device in."
    ),
    ("POST", "/api/devices/sign-ins/{user_code}/deny"): (
        "The owner's answer when a computer asks to use the saved credentials, on the same "
        "page as approving it."
    ),
    ("DELETE", "/api/devices/{device_id}"): (
        "Signs a computer out of the saved credentials. Device access is managed only on the "
        "dashboard's Devices screen (SPEC-705), where devices are also approved."
    ),
    ("POST", "/gateway/v1/device/authorize"): (
        "The palaia command on a computer starts its own sign-in; not a dashboard action."
    ),
    ("POST", "/gateway/v1/device/token"): (
        "The palaia command on a computer collects its sign-in once the owner approved it; "
        "not a dashboard action."
    ),
    ("POST", "/gateway/v1/device/signout"): (
        "The palaia command on a computer signs itself out; not a dashboard action."
    ),
    # SPEC-706: signing in to an outside server happens in the owner's browser.
    ("POST", "/api/gateway/upstreams/{key}/sign-in/options"): (
        "Prepares the owner's sign-in to an outside server in the dashboard; the sign-in "
        "itself happens in the owner's browser, which no app can do for them."
    ),
    ("POST", "/api/gateway/upstreams/{key}/sign-in/start"): (
        "Starts the owner's sign-in to an outside server, with the access the owner "
        "chose; an app must never sign the owner in somewhere, or choose that access."
    ),
    ("POST", "/api/gateway/upstreams/{key}/sign-in/complete"): (
        "Finishes the owner's sign-in from the address their browser landed on, which "
        "only the owner has."
    ),
    ("POST", "/api/gateway/upstreams/{key}/sign-in/finish"): (
        "Finishes the owner's sign-in once their browser came back from the outside server; "
        "the dashboard that started it asks for it."
    ),
    ("PUT", "/api/gateway/upstreams/{key}/sign-in/client"): (
        "Takes the client ID and secret the owner registered at an outside server; "
        "like other sign-in secrets it is typed only into the dashboard."
    ),
    ("DELETE", "/api/gateway/upstreams/{key}/sign-in/client"): (
        "Forgets the client the owner entered for an outside server; part of the "
        "owner's sign-in, managed on the Add-ons page."
    ),
    ("DELETE", "/api/gateway/upstreams/{key}/sign-in"): (
        "Signs palaia out of an outside server; part of the owner's sign-in, managed on "
        "the Add-ons page."
    ),
    ("POST", "/telegram/webhook/{bot}"): (
        "Telegram's own delivery address for incoming messages, checked by Telegram's "
        "secret header; not a dashboard action."
    ),
}


# --------------------------------------------------------------------- helpers


def _same_token(caller: AdminCaller, token_id: Any) -> bool:
    return caller.kind == "token" and caller.id == token_id


def _same_sign_in(caller: AdminCaller, client_id: Any, profile: Any) -> bool:
    return caller.kind == "oauth" and caller.id == client_id and caller.profile == profile


def _quoted(value: Any) -> str:
    return f"“{value}”"


async def _remove_preview(context: CallContext, arguments: dict[str, Any]) -> str:
    """What removing an add-on does, with or without its data (2026-12-23)."""
    key = _quoted(arguments.get("upstream_key"))
    if arguments.get("delete_data"):
        installed = await context.route("GET", "/api/market/installed") or []
        now = next(
            (a for a in installed if a.get("upstream_key") == arguments.get("upstream_key")), None
        )
        if now is None:
            raise AdminToolError(f"No add-on is installed under {key}.")
        return (
            f"remove the add-on {key} and delete its data: its tools leave every tool set, a "
            "container it runs is stopped and removed with what it keeps on the server, and "
            f"its settings and keys are forgotten. Pass installed_at {now.get('installed_at')} "
            "with confirm: it names this installation, and palaia removes no other."
        )
    return (
        f"remove the add-on {key}: its tools leave every tool set, a container it runs is "
        "stopped and removed, and its settings and keys are forgotten. Its data stays on the "
        "server; installing it again uses it again."
    )


async def _delete_kept_preview(context: CallContext, arguments: dict[str, Any]) -> str:
    """Which kept data would go: the one ``removal_id`` names, or the way to
    name it (rc24 review M5)."""
    key = arguments.get("addon_key")
    kept = await context.route("GET", "/api/market/kept-data") or []
    now = next((item for item in kept if item.get("addon_key") == key), None)
    if now is None:
        raise AdminToolError(f"palaia keeps no data of a removed add-on under {_quoted(key)}.")
    removed = datetime.fromtimestamp(float(now["removed_at"]), UTC).strftime("%Y-%m-%d %H:%M UTC")
    if arguments.get("removal_id") not in (None, now.get("removal_id")):
        raise AdminToolError(
            f"The data kept under {_quoted(key)} is not the one removal_id names: other data, "
            f"kept since {removed}, is in its place by now. Nothing was deleted. Read "
            "palaia_addon_kept_data again and ask the user again."
        )
    return (
        f"delete the data the removed add-on {_quoted(now.get('name'))} left on this server when "
        f"it was removed on {removed}; it cannot be brought back. Pass removal_id "
        f"{now.get('removal_id')} with confirm."
    )


def _static(text: str) -> Any:
    async def preview(context: CallContext, arguments: dict[str, Any]) -> str:
        return text.format(**{k: _quoted(v) for k, v in arguments.items()})

    return preview


# ---------------------------------------------------------------------- status


def status_family(toolkit: AdminToolkit) -> list[AdminToolSpec]:
    async def status(context: CallContext, arguments: dict[str, Any]) -> Any:
        info = await context.maybe("GET", "/api/info") or {}
        update = await context.maybe("GET", "/api/update/check")
        update_status = await context.maybe("GET", "/api/update/status") or {}
        vaults = await context.maybe("GET", "/api/vaults") or []
        tokens = await context.maybe("GET", "/api/auth/tokens") or []
        sign_ins = await context.maybe("GET", "/api/auth/sign-ins") or []
        addons = await context.maybe("GET", "/api/market/installed")
        backups = await context.maybe("GET", "/api/backup/targets")
        setup = await context.maybe("GET", "/api/setup") or {}
        memory_use = await context.maybe("GET", "/api/memory-use") or {}
        live = [t for t in tokens if not t.get("revoked_at")]
        return {
            "version": info.get("version"),
            "mode": info.get("mode"),
            "image_channel": info.get("channel"),
            "uptime_seconds": info.get("uptime_seconds"),
            "update": update,
            "update_channel": update_status.get("update_channel"),
            "update_running": update_status.get("pending"),
            "last_update": update_status.get("last_run"),
            "memories": [
                {
                    "key": v.get("key"),
                    "notes": v.get("note_count"),
                    "ephemeral": v.get("ephemeral"),
                }
                for v in vaults
            ],
            "connections": {
                "access_keys": len(live),
                "signed_in_apps": len(sign_ins),
                "may_manage_palaia": sum("hub:admin" in t.get("scopes", []) for t in live)
                + sum(bool(s.get("manages_palaia")) for s in sign_ins),
            },
            "add_ons": None
            if addons is None
            else [
                {
                    "key": a.get("upstream_key"),
                    "name": a.get("name"),
                    "up": a.get("up"),
                    "starting": a.get("starting"),
                    "update_available": a.get("update_available"),
                    "memory_use": a.get("memory"),
                }
                for a in addons
            ],
            # Bytes; `low` when the server has hardly any free memory left.
            "server_memory": memory_use.get("server"),
            # Likewise, of the fullest disk palaia writes to.
            "server_disk": memory_use.get("disk"),
            "backups": None
            if backups is None
            else [
                {"target": t.get("name"), "last_run": t.get("last_run")}
                for t in backups.get("targets", [])
            ],
            # SPEC-705: whether archives are encrypted; the password itself
            # never passes through any MCP tool.
            "backup_password_set": None if backups is None else backups.get("password_set"),
            "restart_required": setup.get("restart_required"),
            "problems": setup.get("problems", []),
        }

    return [
        AdminToolSpec(
            name="palaia_status",
            family="status",
            description=(
                "How this palaia is doing, in one answer: version, update, operating mode, "
                "memories, connections, add-ons, last backups, whether a restart is due, and "
                "problems found at start. Also the server's free memory and what each add-on uses."
            ),
            parameters=object_schema({}),
            handler=status,
            read_only=True,
        )
    ]


# -------------------------------------------------------------------- settings


def settings_family(toolkit: AdminToolkit, settings: Sequence[Setting]) -> list[AdminToolSpec]:
    by_key = settings_by_key(settings)
    keys = sorted(by_key)
    key_param = {
        "anyOf": [
            {"type": "string", "enum": keys},
            {"type": "string", "pattern": rf"^{NETWORK_ADDON_PREFIX}[a-z0-9][a-z0-9-]{{0,47}}$"},
        ],
        "description": (
            "The setting's key. Besides the listed keys, each installed add-on has "
            f"{NETWORK_ADDON_PREFIX}<add-on key> (see palaia_settings_list)."
        ),
    }

    def lookup(key: Any) -> Setting | None:
        if not isinstance(key, str):
            return None
        return by_key.get(key) or network_addon_setting(key)

    def setting_for(arguments: dict[str, Any]) -> Setting:
        key = arguments.get("key")
        setting = lookup(key)
        if setting is None:
            raise AdminToolError(f"There is no setting {key!r}. Settings: {', '.join(keys)}.")
        return setting

    async def list_settings(context: CallContext, arguments: dict[str, Any]) -> Any:
        try:
            dynamic = await network_addon_settings(context)
        except AdminToolError:
            dynamic = []
        out = []
        for setting in [*by_key.values(), *dynamic]:
            try:
                current = await setting.read(context)
            except AdminToolError:
                current = None
            out.append(setting.describe(current))
        return out

    async def get_setting(context: CallContext, arguments: dict[str, Any]) -> Any:
        setting = setting_for(arguments)
        return await setting.state(context)

    async def set_setting(context: CallContext, arguments: dict[str, Any]) -> Any:
        setting = setting_for(arguments)
        value = setting.check(arguments.get("value"))
        await setting.write(context, value)
        return {
            **await setting.state(context),
            "changed_to": value,
        }

    async def preview_set(context: CallContext, arguments: dict[str, Any]) -> str:
        setting = setting_for(arguments)
        value = setting.check(arguments.get("value"))
        try:
            current = await setting.read(context)
        except AdminToolError:
            current = None
        return (
            f"change {setting.key} ({setting.where}) from {_quoted(current)} to "
            f"{_quoted(value)}. It takes effect {setting.applies}."
        )

    def lockout(caller: AdminCaller, arguments: dict[str, Any]) -> str | None:
        setting = lookup(arguments.get("key", ""))
        if setting is None or setting.lockout is None:
            return None
        return setting.lockout(caller, arguments.get("value"))

    return [
        AdminToolSpec(
            name="palaia_settings_list",
            family="settings",
            description=(
                "Every palaia setting with its type, allowed values, current value, where "
                "the dashboard shows it, and whether changing it needs confirm."
            ),
            parameters=object_schema({}),
            handler=list_settings,
            read_only=True,
        ),
        AdminToolSpec(
            name="palaia_settings_get",
            family="settings",
            description="One palaia setting: its current value and rules.",
            parameters=object_schema({"key": key_param}, ["key"]),
            handler=get_setting,
            read_only=True,
        ),
        AdminToolSpec(
            name="palaia_settings_set",
            family="settings",
            description=(
                "Change one palaia setting, exactly as the dashboard does. Settings that "
                "change who can reach palaia need confirm: true; without it you get what "
                "would happen."
            ),
            parameters=object_schema(
                {
                    "key": key_param,
                    "value": {
                        "type": ["string", "boolean"],
                        "description": "The new value (see palaia_settings_list).",
                    },
                    CONFIRM_ARG: CONFIRM_SCHEMA,
                },
                ["key", "value"],
            ),
            handler=set_setting,
            routes=tuple(dict.fromkeys(s.route for s in settings)),
            confirm="when",
            needs_confirm=lambda arguments: bool(
                (found := lookup(arguments.get("key", ""))) is not None and found.risky
            ),
            preview=preview_set,
            lockout=lockout,
        ),
    ]


# --------------------------------------------------------------------- updates

UPDATE_INSTALL = RouteRef("POST", "/api/update/install")


def no_updater_message(check: dict[str, Any]) -> str:
    """What an app hears when this palaia cannot update itself (issue #822):
    the same plain words and command Settings › Updates shows, never the
    words alone."""
    raw = check.get("guidance")
    guidance = raw if isinstance(raw, dict) else {}
    commands = [c for c in guidance.get("commands") or [] if isinstance(c, str)]
    windows = [c for c in guidance.get("windows_commands") or [] if isinstance(c, str)]
    parts = [
        "palaia can't install this update by itself here.",
        str(guidance.get("message") or ""),
        "\n".join(commands),
        "Command for Windows (PowerShell):\n" + "\n".join(windows) if windows else "",
        f"Update guide: {guidance.get('docs_url') or UPDATE_DOCS_URL}",
    ]
    return "\n\n".join(part for part in parts if part)


def updates_family(toolkit: AdminToolkit) -> list[AdminToolSpec]:
    """SPEC-501 amendment: check, install and follow updates, through the
    dashboard's own ``/api/update/*`` routes (one ``UpdateService``)."""

    async def version_to_install(
        context: CallContext, arguments: dict[str, Any]
    ) -> tuple[str, dict[str, Any]]:
        check = await context.route("GET", "/api/update/check") or {}
        wanted = arguments.get("version") or check.get("latest_version")
        if check.get("state") != "update_available" or not wanted:
            raise AdminToolError(
                f"There is no update to install: palaia {check.get('current_version')} on "
                f"the {check.get('channel')} channel is {check.get('state')}"
                + (f" ({check['reason']})" if check.get("reason") else "")
                + "."
            )
        if not check.get("updater_present"):
            raise AdminToolError(no_updater_message(check))
        return str(wanted), check

    async def preview_install(context: CallContext, arguments: dict[str, Any]) -> str:
        version, check = await version_to_install(context, arguments)
        return (
            f"install palaia {version} in place of {check.get('current_version')} "
            f"({check.get('channel')} channel). palaia restarts while it updates: every AI "
            "app, this one included, loses its connection for a minute or two and "
            "reconnects. palaia_update_status shows how it went."
        )

    async def install(context: CallContext, arguments: dict[str, Any]) -> Any:
        version, _check = await version_to_install(context, arguments)
        return await context.route(
            UPDATE_INSTALL.method, UPDATE_INSTALL.path, json_body={"version": version}
        )

    return [
        AdminToolSpec(
            name="palaia_update_check",
            family="updates",
            description=(
                "Check now whether a newer palaia is available on this palaia's update "
                "channel, and whether it can install it itself."
            ),
            parameters=object_schema({}),
            handler=_get("/api/update/check"),
            read_only=True,
        ),
        AdminToolSpec(
            name="palaia_update_status",
            family="updates",
            description=(
                "The update channel, whether this server has an updater, an update waiting "
                "to be installed, and how the last update went."
            ),
            parameters=object_schema({}),
            handler=_get("/api/update/status"),
            read_only=True,
        ),
        AdminToolSpec(
            name="palaia_update_install",
            family="updates",
            description=(
                "Install the available palaia update, as the dashboard's Update now does. "
                "palaia restarts while it updates. Without confirm it says which version "
                "would be installed."
            ),
            parameters=object_schema(
                {
                    "version": string_param(
                        "The version to install; leave out for the one palaia_update_check "
                        "offers. Only that one is accepted."
                    ),
                    CONFIRM_ARG: CONFIRM_SCHEMA,
                }
            ),
            handler=install,
            routes=(UPDATE_INSTALL,),
            body_models=((UPDATE_INSTALL, UpdateInstallIn),),
            confirm="always",
            preview=preview_install,
        ),
    ]


# ------------------------------------------------------------------- lifecycle


def lifecycle_family(toolkit: AdminToolkit) -> list[AdminToolSpec]:
    return [
        route_tool(
            "palaia_restart",
            "lifecycle",
            "Restart palaia, to apply settings that need a restart. Every connection, this "
            "one included, drops for a few seconds.",
            "POST",
            "/api/hub/restart",
            confirm="always",
            preview=_static(
                "stop palaia and start it again. Every AI app, this one included, loses "
                "its connection for a few seconds and reconnects; settings waiting for a "
                "restart take effect."
            ),
        )
    ]


# --------------------------------------------------------------------- backups


def backups_family(toolkit: AdminToolkit) -> list[AdminToolSpec]:
    async def list_backups(context: CallContext, arguments: dict[str, Any]) -> Any:
        return {
            "targets": await context.route("GET", "/api/backup/targets"),
            "pushed_memories": await context.maybe("GET", "/api/backup/vault-remotes"),
        }

    return [
        AdminToolSpec(
            name="palaia_backup_list",
            family="backups",
            description=(
                "The backup destinations, when each last ran, the schedule, and which "
                "memories are pushed to a git repository."
            ),
            parameters=object_schema({}),
            handler=list_backups,
            read_only=True,
        ),
        route_tool(
            "palaia_backup_run",
            "backups",
            "Write a backup to one configured destination now.",
            "POST",
            "/api/backup/targets/{name}/run",
            params={"name": "The destination's name, from palaia_backup_list."},
        ),
        route_tool(
            "palaia_memory_push_setup",
            "backups",
            "Push a memory to a git repository on every backup run (or change where). "
            "The access token is stored as a secret and never shown again.",
            "PUT",
            "/api/backup/vault-remotes/{vault}",
            body=VaultRemoteIn,
            params={"vault": "The memory's key."},
            secret_args=("token",),
        ),
        route_tool(
            "palaia_memory_push_remove",
            "backups",
            "Stop pushing a memory to its git repository. The repository is not touched.",
            "DELETE",
            "/api/backup/vault-remotes/{vault}",
            params={"vault": "The memory's key."},
            confirm="always",
            preview=_static(
                "stop pushing memory {vault} to its git repository and forget the "
                "repository's address and token. What was pushed stays there."
            ),
        ),
        route_tool(
            "palaia_memory_push_now",
            "backups",
            "Push a memory to its git repository now.",
            "POST",
            "/api/backup/vault-remotes/{vault}/push",
            params={"vault": "The memory's key."},
        ),
        route_tool(
            "palaia_memory_push_decide_secret",
            "backups",
            "Say whose an older stored key is that both a memory's git push and a connected "
            "server or bot named: 'push' makes it the push's token, 'connector' "
            "leaves it to the server or bot.",
            "POST",
            "/api/backup/vault-remotes/{vault}/legacy-secret",
            body=LegacySecretIn,
            params={"vault": "The memory's key."},
            confirm="always",
            preview=_static(
                "decide whose the older key of memory {vault}'s git push is: {use_for}."
            ),
        ),
    ]


# -------------------------------------------------------------------- memories


# Issue #782: an import is a job of the hub (``import_api.py``).
IMPORT_CREATE = RouteRef("POST", "/api/vaults/{vault_key}/import/jobs")
IMPORT_UPLOAD = RouteRef("PUT", "/api/import/jobs/{job_id}/upload")
IMPORT_PREVIEW = RouteRef("POST", "/api/import/jobs/{job_id}/preview")
IMPORT_START = RouteRef("POST", "/api/import/jobs/{job_id}/start")
CONSOLIDATION_STATUS = RouteRef("GET", "/api/vaults/{vault}/consolidation")
IMPORT_JOB = RouteRef("GET", "/api/import/jobs/{job_id}")
#: How long the tool waits for a preview or an import before it answers
#: with the job as it stands (the import itself goes on in the hub).
IMPORT_WAIT_SECONDS = 50.0


def memories_family(toolkit: AdminToolkit) -> list[AdminToolSpec]:
    close_ref = RouteRef("POST", "/api/vaults/{vault_key}/close")

    async def list_memories(context: CallContext, arguments: dict[str, Any]) -> Any:
        return await context.route("GET", "/api/vaults")

    async def close(context: CallContext, arguments: dict[str, Any]) -> Any:
        key = arguments["vault_key"]
        return await context.route(
            close_ref.method,
            close_ref.path,
            path_params={"vault_key": key},
            json_body={"confirm": key},
        )

    def zip_bytes(arguments: dict[str, Any]) -> bytes:
        try:
            return base64.b64decode(str(arguments["zip_base64"]), validate=True)
        except (binascii.Error, ValueError) as exc:
            raise AdminToolError("zip_base64 is not valid base64.") from exc

    async def uploaded_job(context: CallContext, arguments: dict[str, Any]) -> str:
        """Create the import job and upload the zip into it; its id."""
        data = zip_bytes(arguments)
        job = await context.route(
            IMPORT_CREATE.method,
            IMPORT_CREATE.path,
            path_params={"vault_key": arguments["vault_key"]},
            json_body=ImportJobIn(
                source=arguments.get("source") or "auto",
                exported_at=arguments.get("exported_at") or "",
                destination=arguments.get("destination"),
                filename=arguments.get("filename") or "import.zip",
                size=len(data),
            ).model_dump(),
        )
        job_id = str(job["id"])
        for offset in range(0, len(data), MAX_CHUNK_BYTES):
            await context.route(
                IMPORT_UPLOAD.method,
                IMPORT_UPLOAD.path,
                path_params={"job_id": job_id},
                query={"offset": offset},
                raw_body=data[offset : offset + MAX_CHUNK_BYTES],
                content_type="application/octet-stream",
            )
        return job_id

    #: The job each preview prepared, by what it was asked for: the confirmed
    #: call starts that one instead of uploading the zip again.
    prepared: dict[str, str] = {}

    def request_key(arguments: dict[str, Any]) -> str:
        asked = {
            name: arguments.get(name)
            for name in ("vault_key", "exported_at", "destination", "filename")
        }
        digest = hashlib.sha256(json.dumps(asked, sort_keys=True).encode())
        digest.update(str(arguments["zip_base64"]).encode())
        return digest.hexdigest()

    async def prepared_job(context: CallContext, arguments: dict[str, Any]) -> str:
        """The job a preview of the same zip made, else a new one."""
        job_id = prepared.get(request_key(arguments))
        if job_id is not None:
            job = await context.maybe(
                IMPORT_JOB.method, IMPORT_JOB.path, path_params={"job_id": job_id}
            )
            if isinstance(job, dict) and job["vault"] == arguments["vault_key"]:
                if job["state"] == "previewing":
                    job = await settled(context, job_id)
                if job["state"] == "previewing":
                    raise AdminToolError(
                        "palaia is still checking this zip. Call the tool again in a minute."
                    )
                if job["state"] in ("open", "failed"):
                    return job_id
        return await uploaded_job(context, arguments)

    def import_error(job: Mapping[str, Any]) -> str:
        """Why the job stopped, with the names ``source`` takes when that is
        what is missing."""
        text = str(job.get("error") or "the import stopped")
        if job.get("candidates"):
            names = [str(candidate["name"]) for candidate in job["candidates"]]
        elif text == NoSourceDetectedError.text.render("en"):
            names = source_names()
        else:
            return text
        return f"{text} Pass it as source, one of: {', '.join(names)}."

    async def settled(context: CallContext, job_id: str) -> dict[str, Any]:
        """The job once its preview or import rests, or as it stands after
        :data:`IMPORT_WAIT_SECONDS`."""
        loop = asyncio.get_running_loop()
        deadline = loop.time() + IMPORT_WAIT_SECONDS
        while True:
            job: dict[str, Any] = await context.route(
                IMPORT_JOB.method, IMPORT_JOB.path, path_params={"job_id": job_id}
            )
            if job["state"] not in ("previewing", "queued", "running"):
                return job
            if loop.time() >= deadline:
                return job
            await asyncio.sleep(0.25)

    async def import_apply(context: CallContext, arguments: dict[str, Any]) -> Any:
        job_id = await prepared_job(context, arguments)
        answer = arguments.get("consolidation")
        await context.route(
            IMPORT_START.method,
            IMPORT_START.path,
            path_params={"job_id": job_id},
            query={"source": arguments.get("source") or "", "consolidation": answer or ""},
            json_body={},
        )
        job = await settled(context, job_id)
        if job["state"] == "failed":
            # Kept: the same call again continues where it stopped.
            raise AdminToolError(import_error(job))
        prepared.pop(request_key(arguments), None)
        return job

    async def import_preview(context: CallContext, arguments: dict[str, Any]) -> str:
        job_id = await prepared_job(context, arguments)
        prepared[request_key(arguments)] = job_id
        await context.route(
            IMPORT_PREVIEW.method,
            IMPORT_PREVIEW.path,
            path_params={"job_id": job_id},
            query={"source": arguments.get("source") or ""},
            json_body={},
        )
        job = await settled(context, job_id)
        if job.get("error"):
            raise AdminToolError(import_error(job))
        text = (
            f"import into memory {_quoted(arguments['vault_key'])} what this zip holds. "
            f"The dry run found: {job.get('preview_counts')}"
        )
        # SPEC-702: the import asks whether palaia tidies the memory up after it.
        status = await context.maybe(
            CONSOLIDATION_STATUS.method,
            CONSOLIDATION_STATUS.path,
            path_params={"vault": arguments["vault_key"]},
        )
        if isinstance(status, dict) and not arguments.get("consolidation"):
            need = (
                "it is required: this memory has no setting yet"
                if not status.get("answered")
                else f"without one the memory's setting ({status['settings']['mode']}) applies"
            )
            text += (
                ". Also ask the user, in their language, whether palaia should tidy the "
                "memory up after the import (merge duplicates, file the imported notes, mark "
                "outdated ones as superseded; nothing is deleted, every change can be undone) "
                "and pass the answer as consolidation: off, suggest or auto ("
                f"{need}). Never answer for the user"
            )
        return text

    import_parameters = object_schema(
        {
            "vault_key": string_param("The memory to import into."),
            "zip_base64": string_param(
                "The zip to import, base64-encoded (the same zip the dashboard's "
                "Memories › Import takes)."
            ),
            "source": string_param(
                "Where the files come from (see the import guide), or 'auto' to detect it."
            ),
            "exported_at": string_param("When the export was made, if the files do not say."),
            "destination": {
                "type": "string",
                "enum": ["note", "capture"],
                "description": "Import as notes (default) or into the memory's inbox.",
            },
            "filename": string_param("The zip's file name, for the report."),
            "consolidation": {
                "type": "string",
                "enum": ["off", "suggest", "auto"],
                "description": (
                    "The user's answer whether palaia tidies the memory up after the "
                    "import (SPEC-702). Ask the user; never answer for them. Required "
                    "while the memory has no consolidation setting yet."
                ),
            },
            CONFIRM_ARG: CONFIRM_SCHEMA,
        },
        ["vault_key", "zip_base64"],
    )

    return [
        AdminToolSpec(
            name="palaia_memories_list",
            family="memories",
            description="Every memory: key, purpose, notes, whether it is temporary.",
            parameters=object_schema({}),
            handler=list_memories,
            read_only=True,
        ),
        route_tool(
            "palaia_memory_create",
            "memories",
            "Create a memory (a vault), as the dashboard's 'New memory' does. "
            "Apps connected to an affected tool set reconnect afterwards.",
            "POST",
            "/api/vaults",
            body=CreateVaultRequest,
        ),
        AdminToolSpec(
            name="palaia_memory_close",
            family="memories",
            description=(
                "Close a temporary memory: its tools leave every tool set and its files move "
                "to palaia's archive. Nothing is deleted."
            ),
            parameters=object_schema(
                {
                    "vault_key": string_param("The temporary memory to close."),
                    CONFIRM_ARG: CONFIRM_SCHEMA,
                },
                ["vault_key"],
            ),
            handler=close,
            routes=(close_ref,),
            confirm="always",
            preview=_static(
                "close the temporary memory {vault_key}: AI apps can no longer read or save "
                "into it, and its files move to palaia's archive (nothing is deleted)."
            ),
        ),
        route_tool(
            "palaia_memory_promote",
            "memories",
            "Copy notes from a temporary memory into a lasting one.",
            "POST",
            "/api/vaults/{vault_key}/promote",
            body=PromoteRequest,
            params={"vault_key": "The temporary memory the notes come from."},
        ),
        route_tool(
            "palaia_memory_review_decide",
            "memories",
            "Approve or reject one proposal in a memory's review queue.",
            "POST",
            "/api/vaults/{vault_key}/review/{permalink:path}/decision",
            body=ReviewDecisionRequest,
            params={
                "vault_key": "The memory.",
                "permalink": "The proposal's permalink, from the review queue.",
            },
        ),
        AdminToolSpec(
            name="palaia_memory_import",
            family="memories",
            description=(
                "Import a zip of notes or another tool's memory export into a memory. "
                "Without confirm it runs a dry run and says what would be imported."
            ),
            parameters=import_parameters,
            handler=import_apply,
            routes=(IMPORT_CREATE, IMPORT_UPLOAD, IMPORT_PREVIEW, IMPORT_START, IMPORT_JOB),
            confirm="always",
            preview=import_preview,
            secret_args=frozenset({"zip_base64"}),
        ),
        # SPEC-702: consolidation, the same as Memories › Tidying up.
        route_tool(
            "palaia_memory_consolidation_status",
            "memories",
            "A memory's consolidation: its setting (whether, when and with which model "
            "palaia tidies it up), whether a run is going, and the last run.",
            CONSOLIDATION_STATUS.method,
            CONSOLIDATION_STATUS.path,
            params={"vault": "The memory."},
            read_only=True,
        ),
        route_tool(
            "palaia_memory_consolidation_set",
            "memories",
            "Set whether, when and with which model palaia tidies a memory up: mode "
            "off, suggest (proposals in the review queue) or auto; after_import; a daily "
            "or weekly schedule. Replaces the whole setting; only with the user's go.",
            "PUT",
            CONSOLIDATION_STATUS.path,
            body=ConsolidationSettings,
            params={"vault": "The memory."},
        ),
        route_tool(
            "palaia_memory_consolidation_run",
            "memories",
            "Tidy a memory up now, in its consolidation mode. Runs in the background; "
            "refused while its consolidation is off or not set.",
            "POST",
            "/api/vaults/{vault}/consolidation/run",
            params={"vault": "The memory."},
        ),
        route_tool(
            "palaia_memory_consolidation_runs",
            "memories",
            "A memory's consolidation runs, newest first, each with its changes.",
            "GET",
            "/api/vaults/{vault}/consolidation/runs",
            params={"vault": "The memory."},
            read_only=True,
        ),
        route_tool(
            "palaia_memory_consolidation_undo",
            "memories",
            "Undo every change of one consolidation run. Refused, changing nothing, when a "
            "note it changed was edited since.",
            "POST",
            "/api/consolidation/runs/{run_id}/undo",
            params={"run_id": "The run's id, from palaia_memory_consolidation_runs."},
        ),
        route_tool(
            "palaia_memory_consolidation_undo_change",
            "memories",
            "Undo one change of a consolidation run. Refused, changing nothing, when its "
            "note was edited since.",
            "POST",
            "/api/consolidation/runs/{run_id}/changes/{index}/undo",
            params={
                "run_id": "The run's id, from palaia_memory_consolidation_runs.",
                "index": "The change's index in the run (from 0).",
            },
        ),
    ]


# ----------------------------------------------------------------- connections


def connections_family(toolkit: AdminToolkit) -> list[AdminToolSpec]:
    async def list_connections(context: CallContext, arguments: dict[str, Any]) -> Any:
        tokens = await context.maybe("GET", "/api/auth/tokens") or []
        sign_ins = await context.maybe("GET", "/api/auth/sign-ins") or []
        caller = context.caller
        return {
            "access_keys": [
                {
                    **{k: t.get(k) for k in ("id", "name", "profile", "created_at")},
                    "revoked": bool(t.get("revoked_at")),
                    "last_used_at": t.get("last_used_at"),
                    "manages_palaia": "hub:admin" in t.get("scopes", []),
                    "this_connection": _same_token(caller, t.get("id")),
                }
                for t in tokens
            ],
            "signed_in_apps": [
                {
                    **s,
                    "this_connection": _same_sign_in(caller, s.get("client_id"), s.get("profile")),
                }
                for s in sign_ins
            ],
        }

    create_ref = RouteRef("POST", "/api/auth/tokens")
    fields, required, defs = body_schema(CreateTokenRequest)

    def creates_admin_key(arguments: dict[str, Any]) -> bool:
        """Would the new key manage palaia? The route grants ``hub:admin`` for
        ``manage_palaia`` and for the scope named outright (issue #806): both
        need the confirm."""
        scopes = arguments.get("scopes")
        return bool(arguments.get("manage_palaia")) or (
            isinstance(scopes, list) and HUB_ADMIN_SCOPE in scopes
        )

    async def create_token(context: CallContext, arguments: dict[str, Any]) -> Any:
        created = await context.route(create_ref.method, create_ref.path, json_body=arguments)
        return {
            **(created or {}),
            "note": "The token is shown this once; palaia keeps only its hash.",
        }

    async def preview_create(context: CallContext, arguments: dict[str, Any]) -> str:
        return (
            f"create an access key {_quoted(arguments.get('name'))} for tool set "
            f"{_quoted(arguments.get('profile'))} that may also manage palaia: change every "
            "setting and start every action the dashboard has."
        )

    def token_lockout(caller: AdminCaller, arguments: dict[str, Any]) -> str | None:
        if _same_token(caller, arguments.get("token_id")):
            return (
                "This is the access key this connection uses. Revoking it ends this "
                "connection right away; connect the app again from the dashboard."
            )
        return None

    def token_admin_lockout(caller: AdminCaller, arguments: dict[str, Any]) -> str | None:
        if arguments.get("allowed") is False and _same_token(caller, arguments.get("token_id")):
            return (
                "This is the access key this connection uses. Afterwards it can no longer "
                "manage palaia; allow it again in the dashboard under AI apps."
            )
        return None

    def sign_in_lockout(caller: AdminCaller, arguments: dict[str, Any]) -> str | None:
        if _same_sign_in(caller, arguments.get("client_id"), arguments.get("profile")):
            return (
                "This is the sign-in this connection uses. The app can no longer renew it "
                "and stops working within 15 minutes; sign it in again to continue."
            )
        return None

    def sign_in_admin_lockout(caller: AdminCaller, arguments: dict[str, Any]) -> str | None:
        if arguments.get("allowed") is False and _same_sign_in(
            caller, arguments.get("client_id"), arguments.get("profile")
        ):
            return (
                "This is the sign-in this connection uses. Afterwards it can no longer "
                "manage palaia; allow it again in the dashboard under AI apps."
            )
        return None

    async def preview_admin(context: CallContext, arguments: dict[str, Any]) -> str:
        target = (
            f"access key {_quoted(arguments['token_id'])}"
            if "token_id" in arguments
            else f"the app {_quoted(arguments.get('client_id'))} on tool set "
            f"{_quoted(arguments.get('profile'))}"
        )
        if arguments.get("allowed"):
            return (
                f"let {target} manage palaia: change every setting and start every action "
                "the dashboard has."
            )
        return f"take back from {target} the permission to manage palaia."

    return [
        AdminToolSpec(
            name="palaia_connections_list",
            family="connections",
            description=(
                "Every connection: access keys and apps signed in with the palaia account, "
                "their tool sets, last use, and whether they may manage palaia."
            ),
            parameters=object_schema({}),
            handler=list_connections,
            read_only=True,
        ),
        AdminToolSpec(
            name="palaia_token_create",
            family="connections",
            description=(
                "Create an access key for an AI app. The key is returned once. "
                "manage_palaia: true lets that app manage palaia too; that, or hub:admin "
                "among the scopes, needs confirm."
            ),
            parameters=object_schema({**fields, CONFIRM_ARG: CONFIRM_SCHEMA}, required, defs),
            handler=create_token,
            routes=(create_ref,),
            body_models=((create_ref, CreateTokenRequest),),
            confirm="when",
            needs_confirm=creates_admin_key,
            preview=preview_create,
        ),
        route_tool(
            "palaia_token_revoke",
            "connections",
            "Revoke an access key; the app using it can no longer reach palaia.",
            "DELETE",
            "/api/auth/tokens/{token_id}",
            params={"token_id": "The access key's id, from palaia_connections_list."},
            confirm="always",
            preview=_static(
                "revoke access key {token_id}: the app using it can no longer reach palaia."
            ),
            lockout=token_lockout,
        ),
        route_tool(
            "palaia_token_manage_palaia",
            "connections",
            "Let the app behind an access key manage palaia, or take that back.",
            "POST",
            "/api/auth/tokens/{token_id}/admin",
            body=HubAdminRequest,
            params={"token_id": "The access key's id, from palaia_connections_list."},
            confirm="always",
            preview=preview_admin,
            lockout=token_admin_lockout,
        ),
        route_tool(
            "palaia_sign_in_revoke",
            "connections",
            "Sign an app out of one tool set (an app that signed in with the palaia account).",
            "POST",
            "/api/auth/sign-ins/revoke",
            body=SignOutRequest,
            confirm="always",
            preview=_static(
                "sign the app {client_id} out of tool set {profile}: it can no longer renew "
                "its sign-in and stops working within 15 minutes."
            ),
            lockout=sign_in_lockout,
        ),
        route_tool(
            "palaia_sign_in_manage_palaia",
            "connections",
            "Let an app signed in with the palaia account manage palaia through one tool "
            "set, or take that back. Allowing reaches the app within 15 minutes.",
            "POST",
            "/api/auth/sign-ins/admin",
            body=SignInAdminRequest,
            confirm="always",
            preview=preview_admin,
            lockout=sign_in_admin_lockout,
        ),
    ]


# --------------------------------------------------------------------- add-ons

CONSENT = RouteRef("POST", "/api/market/entry/{entry_id:path}/consent")
INSTALL = RouteRef("POST", "/api/market/entry/{entry_id:path}/install")
ADDON_UPDATE = RouteRef("POST", "/api/market/installed/{upstream_key}/update")
ADDON_SETTINGS = RouteRef("POST", "/api/market/installed/{upstream_key}/settings")


def _describe_settings_request(addon: dict[str, Any], arguments: dict[str, Any]) -> str:
    """What a settings change does (#844) — field names only, never a value."""
    schema = addon.get("config_schema") or {}
    properties = schema.get("properties") or {}
    secret = {
        name
        for name, prop in properties.items()
        if isinstance(prop, dict) and prop.get("type") == "secret"
    }
    config = arguments.get("config") or {}
    new = sorted(n for n, v in config.items() if v not in (None, "") and n not in secret)
    keys = sorted(n for n, v in config.items() if v not in (None, "") and n in secret)
    gone = sorted(
        {
            *arguments.get("clear", []),
            *(n for n, v in config.items() if v in (None, "") and n not in secret),
        }
    )
    parts = []
    if new:
        parts.append(f"set {', '.join(new)}")
    if keys:
        parts.append(f"store a new value for the secret {', '.join(keys)}")
    if gone:
        parts.append(f"remove {', '.join(gone)}")
    what = "; ".join(parts) or "change nothing"
    restart = (
        " It restarts with them; its stored data stays." if addon.get("kind") == "container" else ""
    )
    return f"change the settings of the add-on {_quoted(addon.get('name'))}: {what}.{restart}"


def _describe_source(entry: Any) -> str:
    """Who stands behind the listing a plan was made from (rc24 review B11)."""
    listed = entry if isinstance(entry, dict) else {}
    name = _quoted(listed.get("name") or "it")
    if listed.get("verified") and listed.get("provenance") == "official":
        return f"{name} is one of palaia's official add-ons, reviewed by palaia"
    if listed.get("provenance") == "manual":
        return f"{name} was added by hand; palaia has not reviewed it"
    return (
        f"{name} comes from the add-on list this server follows, by "
        f"{_quoted(listed.get('maintainer') or 'unknown')}; palaia has not reviewed it"
    )


def _describe_plan(plan: dict[str, Any]) -> str:
    if plan.get("kind") == "container":
        what = f"run the container image {plan.get('image')} on this server"
    else:
        what = f"connect to {plan.get('url')}"
    permissions = plan.get("permissions") or []
    if permissions:
        what += f", with access to: {', '.join(str(p) for p in permissions)}"
    secrets = sorted(
        name
        for name, prop in ((plan.get("config_schema") or {}).get("properties") or {}).items()
        if isinstance(prop, dict) and prop.get("type") == "secret"
    )
    if secrets:
        what += f", keeping {', '.join(secrets)} as a secret"
    return f"{what} ({_describe_source(plan.get('entry'))}; plan_hash {plan.get('plan_hash')})"


def _setting_kinds(schema: Any) -> dict[str, str]:
    """``{SETTING: how the hub keeps it}`` for every field of a form."""
    kinds: dict[str, str] = {}
    properties = (schema if isinstance(schema, dict) else {}).get("properties") or {}
    for name, prop in properties.items():
        kind = "plain"
        if isinstance(prop, dict) and prop.get("type") == "secret":
            kind = "secret"
        elif isinstance(prop, dict) and prop.get("format") == "path":
            kind = "path"
        kinds[str(name).upper()] = kind
    return kinds


def _describe_settings_change(
    installed: Any, plan: dict[str, Any], installed_schema: Any = None
) -> str:
    """What an update does with the add-on's settings (rc16 review H4.2).

    The hub carries over only a setting the new version declares and keeps
    the same way; it deletes one the new version no longer declares and
    refuses the update when one is kept differently, or when one the
    installed version has too is required now and has no value (#1314). The
    dashboard's update dialog says the same.
    """
    declared = _setting_kinds(plan.get("config_schema"))
    settings = installed if isinstance(installed, dict) else {}
    kept = sorted(n for n, k in settings.items() if declared.get(n) == k)
    dropped = sorted(n for n in settings if n not in declared)
    added = sorted(n for n in declared if n not in settings)
    properties = (plan.get("config_schema") or {}).get("properties") or {}
    must = {
        str(name).upper()
        for name in (plan.get("config_schema") or {}).get("required") or []
        if (properties.get(name) or {}).get("default") is None
    }
    had = _setting_kinds(installed_schema)
    first = [n for n in added if n in must and had.get(n) == declared[n]]
    turned = [n for n in added if n in must and n in had and n not in first]
    changed = sorted(
        [n for n, k in settings.items() if n in declared and declared[n] != k] + turned
    )
    later = [n for n in added if n not in first and n not in turned]
    parts = []
    if kept:
        parts.append(f"It keeps the settings {', '.join(kept)}.")
    if dropped:
        parts.append(f"The new version no longer uses {', '.join(dropped)}; palaia deletes them.")
    if later:
        parts.append(f"It asks for new settings that stay empty: {', '.join(later)}.")
    if first:
        parts.append(
            f"It does not run without {', '.join(first)}, so palaia refuses this update: "
            "the user enters them in the add-on's settings first."
        )
    if changed:
        parts.append(
            f"It keeps {', '.join(changed)} differently, so palaia refuses this update: "
            "remove the add-on and install it again to enter them."
        )
    return " ".join(parts)


async def _consent_matching(context: CallContext, entry_id: str, plan_hash: Any) -> str:
    """A consent token for ``entry_id``, when its plan is still the previewed one."""
    if not plan_hash:
        raise AdminToolError(
            "Call this tool without confirm first: it shows what would run and its "
            "plan_hash. Then pass that plan_hash with confirm: true."
        )
    consent = await context.route(CONSENT.method, CONSENT.path, path_params={"entry_id": entry_id})
    preview = (consent or {}).get("preview", {})
    if preview.get("plan_hash") != plan_hash:
        raise AdminToolError(
            "What this add-on runs changed since the preview. Nothing was installed. "
            f"Now it would {_describe_plan(preview)}; ask the user again."
        )
    return str(consent["token"])


def _without_route(value: Any) -> Any:
    """An installed add-on's REST shape (or a list of them) without its route.

    #1209: the route's target and detail are text the add-on writes inside
    its own container. The AI reads an admin tool's result as palaia's own
    words, not labelled as untrusted content the way an add-on's tool
    results are (:mod:`palaia_hub.upstream.untrusted`), so it is left out.
    """
    if isinstance(value, list):
        return [_without_route(item) for item in value]
    if isinstance(value, dict) and "upstream_key" in value and "route" in value:
        return {key: item for key, item in value.items() if key != "route"}
    return value


def _routes_left_out(spec: AdminToolSpec) -> AdminToolSpec:
    """``spec`` with :func:`_without_route` applied to its result (#1209)."""
    inner = spec.handler

    async def handler(context: CallContext, arguments: dict[str, Any]) -> Any:
        return _without_route(await inner(context, arguments))

    return dataclasses.replace(spec, handler=handler)


def addons_family(toolkit: AdminToolkit) -> list[AdminToolSpec]:
    install_fields, _install_required, install_defs = body_schema(InstallRequest)
    install_fields.pop("consent_token", None)
    plan_hash_param = string_param("The plan_hash the preview (the call without confirm) gave.")

    async def plan_of(context: CallContext, entry_id: str) -> dict[str, Any]:
        plan = await context.route(
            "GET", "/api/market/entry/{entry_id:path}/plan", path_params={"entry_id": entry_id}
        )
        return plan if isinstance(plan, dict) else {}

    async def preview_install(context: CallContext, arguments: dict[str, Any]) -> str:
        plan = await plan_of(context, arguments["entry_id"])
        return (
            f"install the add-on {_quoted(arguments['entry_id'])}: palaia would "
            f"{_describe_plan(plan)}. Pass plan_hash {plan.get('plan_hash')} with confirm."
        )

    async def install(context: CallContext, arguments: dict[str, Any]) -> Any:
        entry_id = arguments["entry_id"]
        token = await _consent_matching(context, entry_id, arguments.get("plan_hash"))
        body = {k: v for k, v in arguments.items() if k in InstallRequest.model_fields}
        body["consent_token"] = token
        return await context.route(
            INSTALL.method, INSTALL.path, path_params={"entry_id": entry_id}, json_body=body
        )

    async def installed_entry(context: CallContext, upstream_key: str) -> dict[str, Any]:
        for addon in await context.route("GET", "/api/market/installed") or []:
            if addon.get("upstream_key") == upstream_key:
                return dict(addon)
        raise AdminToolError(f"No add-on is installed under {upstream_key!r}.")

    async def preview_update(context: CallContext, arguments: dict[str, Any]) -> str:
        addon = await installed_entry(context, arguments["upstream_key"])
        plan = await plan_of(context, str(addon.get("entry_id")))
        return (
            f"update the add-on {_quoted(addon.get('name'))} from {addon.get('installed_ref')} "
            f"to what the marketplace lists now: palaia would {_describe_plan(plan)}. It "
            "restarts. "
            f"{_describe_settings_change(addon.get('settings'), plan, addon.get('config_schema'))} "
            f"Pass plan_hash {plan.get('plan_hash')} with confirm."
        )

    async def update(context: CallContext, arguments: dict[str, Any]) -> Any:
        addon = await installed_entry(context, arguments["upstream_key"])
        token = await _consent_matching(
            context, str(addon.get("entry_id")), arguments.get("plan_hash")
        )
        return await context.route(
            ADDON_UPDATE.method,
            ADDON_UPDATE.path,
            path_params={"upstream_key": arguments["upstream_key"]},
            json_body={"consent_token": token},
        )

    async def preview_settings(context: CallContext, arguments: dict[str, Any]) -> str:
        addon = await installed_entry(context, arguments["upstream_key"])
        return _describe_settings_request(addon, arguments)

    async def list_addons(context: CallContext, arguments: dict[str, Any]) -> Any:
        return {
            "installed": _without_route(await context.route("GET", "/api/market/installed")),
            "container_support": await context.maybe("GET", "/api/market/supervisor"),
        }

    async def search(context: CallContext, arguments: dict[str, Any]) -> Any:
        return await context.route(
            "GET",
            "/api/market/search",
            query={"q": arguments.get("query", ""), "source": arguments.get("source")},
        )

    # #1209: no result of these carries an add-on's route.
    specs = [
        AdminToolSpec(
            name="palaia_addons_list",
            family="add-ons",
            description=(
                "The installed add-ons (MCP servers palaia runs or connects to): running or "
                "not, update available, tool sets, memory use."
            ),
            parameters=object_schema({}),
            handler=list_addons,
            read_only=True,
        ),
        AdminToolSpec(
            name="palaia_addon_search",
            family="add-ons",
            description=(
                "Search palaia's marketplace for add-ons: palaia's official add-ons, the "
                "reviewed list this server follows if it has one, and servers added by hand. "
                "It does not list servers from the public MCP registry; add one of those by "
                "hand with palaia_marketplace_add_entry. catalog in the answer says whether "
                "the official add-ons' catalog is current (catalog.summary). hidden lists "
                "entries added by hand that are not offered, because a listed add-on uses "
                "their id. Every entry added by hand, offered or hidden, has the revision that "
                "palaia_marketplace_remove_entry takes."
            ),
            parameters=object_schema(
                {
                    "query": string_param("What to look for."),
                    "source": {
                        "type": "string",
                        "enum": list(MARKET_SOURCES),
                        "description": (
                            "Optional: only this source — official (palaia's own "
                            "add-ons), curated (the list of add-ons this server follows) "
                            "or manual (added by hand)."
                        ),
                    },
                }
            ),
            handler=search,
            read_only=True,
        ),
        AdminToolSpec(
            name="palaia_addon_install",
            family="add-ons",
            description=(
                "Install an add-on from the marketplace. Without confirm it says exactly "
                "what would run and gives a plan_hash; with confirm and that plan_hash it "
                "installs."
            ),
            parameters=object_schema(
                {
                    "entry_id": string_param("The marketplace entry's id."),
                    **install_fields,
                    "plan_hash": plan_hash_param,
                    CONFIRM_ARG: CONFIRM_SCHEMA,
                },
                ["entry_id"],
                install_defs,
            ),
            handler=install,
            routes=(CONSENT, INSTALL),
            body_models=((INSTALL, InstallRequest),),
            confirm="always",
            preview=preview_install,
            secret_args=frozenset({"config"}),
        ),
        AdminToolSpec(
            name="palaia_addon_update",
            family="add-ons",
            description=(
                "Update an installed container add-on to the image the marketplace lists "
                "now. Without confirm it says what would run and gives a plan_hash."
            ),
            parameters=object_schema(
                {
                    "upstream_key": string_param("The installed add-on's key."),
                    "plan_hash": plan_hash_param,
                    CONFIRM_ARG: CONFIRM_SCHEMA,
                },
                ["upstream_key"],
            ),
            handler=update,
            routes=(CONSENT, ADDON_UPDATE),
            confirm="always",
            preview=preview_update,
        ),
        route_tool(
            "palaia_addon_settings",
            "add-ons",
            "Change an installed add-on's settings without reinstalling it, such as a new API "
            "key: the fields of its settings form (config_schema in palaia_addons_list). A "
            "secret left empty keeps its value. A container add-on restarts with them and "
            "keeps its data.",
            ADDON_SETTINGS.method,
            ADDON_SETTINGS.path,
            body=SettingsRequest,
            params={"upstream_key": "The installed add-on's key."},
            confirm="always",
            preview=preview_settings,
            secret_args=("config",),
        ),
        route_tool(
            "palaia_addon_remove",
            "add-ons",
            "Remove an installed add-on: its tools leave every tool set and its container stops. "
            "Its data stays on the server, unless delete_data is true, and the same add-on "
            "from the same source uses it when it is installed again.",
            "DELETE",
            "/api/market/installed/{upstream_key}",
            params={"upstream_key": "The installed add-on's key."},
            query={
                "delete_data": {
                    "type": "boolean",
                    "default": False,
                    "description": "Also delete what the add-on keeps on the server.",
                },
                "installed_at": {
                    "type": "number",
                    "description": (
                        "installed_at of the add-on in palaia_addons_list: names the "
                        "installation the user agreed to remove. Needed with delete_data."
                    ),
                },
            },
            confirm="always",
            preview=_remove_preview,
        ),
        route_tool(
            "palaia_addon_kept_data",
            "add-ons",
            "The data removed add-ons left on this server (kept when they were removed): "
            "addon_key, entry_id, name, removed_at and removal_id of each. Only the add-on "
            "that left the data gets it again. An empty entry_id means palaia does not know "
            "whose data it is. An install refused because of such data goes through once it "
            "is deleted with palaia_addon_delete_kept_data.",
            "GET",
            "/api/market/kept-data",
            read_only=True,
        ),
        route_tool(
            "palaia_addon_delete_kept_data",
            "add-ons",
            "Delete the data a removed add-on left on this server. removal_id names the removal "
            "whose data goes; if the add-on was installed and removed again since, nothing is "
            "deleted. Not possible while the add-on is installed again and uses it.",
            "DELETE",
            "/api/market/kept-data/{addon_key}",
            params={"addon_key": "The key palaia_addon_kept_data names."},
            query={
                "removal_id": string_param(
                    "The removal_id palaia_addon_kept_data gives for it. Needed with confirm."
                )
            },
            confirm="always",
            preview=_delete_kept_preview,
        ),
        route_tool(
            "palaia_addons_check_updates",
            "add-ons",
            "Check every installed add-on for a newer version now.",
            "POST",
            "/api/market/installed/check_updates",
        ),
        route_tool(
            "palaia_marketplace_refresh",
            "add-ons",
            "Load the catalog of palaia's official add-ons (and the reviewed list this server "
            "follows, if any) again now. catalog in the answer says where the official add-ons "
            "come from: loaded online with a checked signature, or, when that failed, the last "
            "copy loaded online or the one that came with this palaia version, and why.",
            "POST",
            "/api/market/curated/refresh",
        ),
        route_tool(
            "palaia_marketplace_add_entry",
            "add-ons",
            "Add an MCP server by hand, one the marketplace does not list (such as a "
            "server from the public MCP registry): kind remote with its address as a url "
            "source, or kind container with its image. Then install it with "
            "palaia_addon_install.",
            "POST",
            "/api/market/manual",
            body=ManualEntryCreate,
        ),
        route_tool(
            "palaia_marketplace_remove_entry",
            "add-ons",
            "Remove an MCP server added by hand from the marketplace, whether it is still offered "
            "or a listed add-on uses its id by now: palaia_addon_search gives its revision, in "
            "entries or in hidden. An add-on installed from it stays installed.",
            "DELETE",
            "/api/market/manual/{entry_id:path}",
            params={"entry_id": "The id of the entry added by hand."},
            query={"revision": string_param("The revision palaia_addon_search gives for it.")},
            confirm="always",
            preview=_static(
                "remove the entry {entry_id} that was added by hand from the marketplace; an "
                "add-on installed from it stays installed."
            ),
        ),
    ]
    return [_routes_left_out(spec) for spec in specs]


# --------------------------------------------------------------------- gateway


def gateway_family(toolkit: AdminToolkit) -> list[AdminToolSpec]:
    def profile_delete_lockout(caller: AdminCaller, arguments: dict[str, Any]) -> str | None:
        if caller.profile is not None and arguments.get("profile_path") == caller.profile:
            return (
                "This connection uses this tool set. Deleting it ends this connection; "
                "connect the app again to another tool set."
            )
        return None

    def profile_update_lockout(caller: AdminCaller, arguments: dict[str, Any]) -> str | None:
        if caller.profile is None or arguments.get("profile_path") != caller.profile:
            return None
        hidden = set(arguments.get("hidden_tools") or ()) & set(toolkit.specs)
        if hidden:
            return (
                "This connection uses this tool set, and the change hides "
                f"{', '.join(sorted(hidden))} from it. Afterwards it cannot use those to "
                "manage palaia; undo it in the dashboard under Settings › Advanced."
            )
        return None

    async def list_profiles(context: CallContext, arguments: dict[str, Any]) -> Any:
        return {
            "tool_sets": await context.route("GET", "/api/gateway/profiles"),
            "memories": await context.maybe("GET", "/api/gateway/vaults"),
        }

    return [
        AdminToolSpec(
            name="palaia_tool_sets_list",
            family="gateway",
            description=(
                "The tool sets AI apps connect to (`gateway.profiles` in config.yaml): which "
                "memories, built-in tools and outside servers each carries, and each memory's "
                "tool names."
            ),
            parameters=object_schema({}),
            handler=list_profiles,
            read_only=True,
        ),
        route_tool(
            "palaia_tool_set_create",
            "gateway",
            (
                "Create a tool set (a `gateway.profiles` entry in config.yaml) AI apps can "
                "connect to at /mcp/<path>."
            ),
            "POST",
            "/api/gateway/profiles",
            body=CreateGatewayProfileRequest,
        ),
        route_tool(
            "palaia_tool_set_update",
            "gateway",
            "Change a tool set: its memories, built-in tools, outside servers, hidden tools. "
            "Apps connected to an affected tool set reconnect afterwards.",
            "PATCH",
            "/api/gateway/profiles/{profile_path}",
            body=UpdateGatewayProfileRequest,
            params={"profile_path": "The tool set's path."},
            preview=_static("change tool set {profile_path} as given."),
            lockout=profile_update_lockout,
        ),
        route_tool(
            "palaia_tool_set_delete",
            "gateway",
            "Delete a tool set; apps connected to it lose their connection.",
            "DELETE",
            "/api/gateway/profiles/{profile_path}",
            params={"profile_path": "The tool set's path."},
            confirm="always",
            preview=_static(
                "delete tool set {profile_path}: every app connected to it loses its tools."
            ),
            lockout=profile_delete_lockout,
        ),
        route_tool(
            "palaia_memory_identity_update",
            "gateway",
            "Change how a memory introduces itself to AI apps: name, purpose, tool names. "
            "Apps connected to an affected tool set reconnect afterwards.",
            "PATCH",
            "/api/gateway/vaults/{vault_key}",
            body=UpdateGatewayVaultRequest,
            params={"vault_key": "The memory's key."},
        ),
        AdminToolSpec(
            name="palaia_servers_list",
            family="gateway",
            description=(
                "The outside MCP servers palaia connects AI apps to, with their state and "
                "tool sets."
            ),
            parameters=object_schema({}),
            handler=_get("/api/gateway/upstreams"),
            read_only=True,
        ),
        route_tool(
            "palaia_server_connect",
            "gateway",
            "Connect an outside MCP server and offer its tools in tool sets. "
            "Apps connected to an affected tool set reconnect afterwards. "
            "A token or API key never goes into headers or env: store it with "
            "palaia_secret_set, then name that secret in upstream.auth (a server palaia "
            "reaches by address) or upstream.env_secrets (a program palaia starts). "
            "A server that asks for a sign-in gets upstream.oauth {} instead; the owner "
            "then signs in to it on the dashboard's Add-ons page. "
            "Header and environment values are kept out of the activity log.",
            "POST",
            "/api/gateway/upstreams",
            body=ConnectUpstreamRequest,
            # Issue #806: plain headers and environment values are meant to be
            # non-secret, but nothing stops a caller from putting a credential
            # there; the journal and the admin.action event never carry them.
            secret_args=("headers", "env"),
        ),
        route_tool(
            "palaia_server_update",
            "gateway",
            "Change an outside server: name, address, command, tool names, tool sets; "
            "enabled false stops it, true starts it again.",
            "PATCH",
            "/api/gateway/upstreams/{key}",
            body=UpdateUpstreamRequest,
            params={"key": "The server's key."},
        ),
        route_tool(
            "palaia_server_disconnect",
            "gateway",
            "Disconnect an outside server; its tools leave every tool set.",
            "DELETE",
            "/api/gateway/upstreams/{key}",
            params={"key": "The server's key."},
            confirm="always",
            preview=_static(
                "disconnect the outside server {key}: its tools leave every tool set and "
                "its settings are forgotten."
            ),
        ),
        route_tool(
            "palaia_server_check",
            "gateway",
            "Check now whether an outside server answers.",
            "POST",
            "/api/gateway/upstreams/{key}/probe",
            params={"key": "The server's key."},
        ),
        AdminToolSpec(
            name="palaia_secrets_list",
            family="gateway",
            description=(
                "The names of the secrets palaia stores (API keys, tokens). Never their values."
            ),
            parameters=object_schema({}),
            handler=_get("/api/secrets"),
            read_only=True,
        ),
        route_tool(
            "palaia_secret_set",
            "gateway",
            "Store a secret (an API key or token) under a name. It can be used by outside "
            "servers and bots, and is never shown again. network-proxy-password and "
            "network-tailscale-auth-key belong to the proxy address and user name, or the exit "
            "node, set now: read these with palaia_settings_get and pass its revision.",
            "PUT",
            "/api/secrets/{name}",
            body=SecretPutRequest,
            params={"name": "The secret's name."},
            secret_args=("value",),
        ),
        route_tool(
            "palaia_secret_delete",
            "gateway",
            "Delete a stored secret.",
            "DELETE",
            "/api/secrets/{name}",
            params={"name": "The secret's name."},
            query={
                "revision": string_param(
                    "Only for network-proxy-password and network-tailscale-auth-key, and needed "
                    "there: the revision of the network route settings it belongs to, as "
                    "palaia_settings_get and this tool's preview show it."
                )
            },
            confirm="always",
            preview=_secret_delete_preview,
        ),
    ]


async def _secret_delete_preview(context: CallContext, arguments: dict[str, Any]) -> str:
    """What goes, and for the network route's credentials whose they are:
    the revision named is the one a confirmed call has to carry."""
    name = str(arguments.get("name"))
    if name not in ROUTE_SECRETS:
        return (
            f"delete the secret {_quoted(name)}: whatever uses it (an outside server, a bot) "
            "stops working until it is stored again."
        )
    current = await network_read(context)
    if name == PROXY_PASSWORD_SECRET:
        owner = f"the proxy {_quoted(current.get('proxy_url'))}"
        if current.get("proxy_username"):
            owner += f" with the user name {_quoted(current.get('proxy_username'))}"
    else:
        owner = f"the exit node {_quoted(current.get('tailscale_exit_node'))}"
    return (
        f"delete the secret {_quoted(name)}, which belongs to {owner}. If that is the one you "
        f"mean, pass revision {_quoted(current.get('revision'))} with it."
    )


def _get(path: str) -> Any:
    async def handler(context: CallContext, arguments: dict[str, Any]) -> Any:
        return await context.route("GET", path)

    return handler


# -------------------------------------------------------------------- exposure


def exposure_family(toolkit: AdminToolkit) -> list[AdminToolSpec]:
    return [
        AdminToolSpec(
            name="palaia_exposure_status",
            family="exposure",
            description=(
                "How palaia is reachable: mode, addresses, tunnel, which tunnel tools are "
                "installed, and the safety checklist."
            ),
            parameters=object_schema({}),
            handler=_get("/api/exposure"),
            read_only=True,
        ),
        route_tool(
            "palaia_tunnel_guidance",
            "exposure",
            "The commands to set up a tunnel (Tailscale or Cloudflare) for cloud access. "
            "Changes nothing.",
            "POST",
            "/api/exposure/tunnel",
            body=TunnelRequest,
            read_only=True,
        ),
        route_tool(
            "palaia_exposure_selftest",
            "exposure",
            "Test from this server whether palaia's public address works, as the dashboard's "
            "self-test does.",
            "POST",
            "/api/exposure/selftest",
            body=SelfTestRequest,
        ),
    ]


# -------------------------------------------------------------- network route


def network_family(toolkit: AdminToolkit) -> list[AdminToolSpec]:
    """SPEC-709: whether the network route works, per component. The route
    itself is changed with palaia_settings_set (network_route and friends)."""
    return [
        AdminToolSpec(
            name="palaia_network_status",
            family="network",
            description=(
                "The network route per component (palaia itself, each AI tool on this server, "
                "each add-on): the route in effect, whether it works, the address it leaves "
                "through, and whether a component ignores the route. Shows the last check; "
                "palaia_network_check runs a new one."
            ),
            parameters=object_schema({}),
            handler=_get("/api/network/status"),
            read_only=True,
        ),
        route_tool(
            "palaia_network_check",
            "network",
            "Check the network route now, as the dashboard's Check now button does: asks each "
            "route and each component which address it leaves through. Changes nothing.",
            "POST",
            "/api/network/check",
        ),
    ]


# ------------------------------------------------------------------- messaging


def messaging_family(toolkit: AdminToolkit) -> list[AdminToolSpec]:
    async def list_messages(context: CallContext, arguments: dict[str, Any]) -> Any:
        return {
            "flows": await context.route(
                "GET",
                "/api/messenger/",
                query={k: arguments.get(k) for k in ("handle", "type", "state", "limit")},
            ),
            "owner_inbox": await context.maybe("GET", "/api/messenger/inbox"),
        }

    async def read_notifications(context: CallContext, arguments: dict[str, Any]) -> Any:
        notification = arguments.get("notification_id")
        if notification is None:
            return await context.route("POST", "/api/notifications/read_all")
        return await context.route(
            "POST",
            "/api/notifications/{notification_id}/read",
            path_params={"notification_id": notification},
        )

    return [
        AdminToolSpec(
            name="palaia_messages_list",
            family="messaging",
            description="Messages between AI sessions, and the owner's inbox.",
            parameters=object_schema(
                {
                    "handle": string_param("Optional: only this session's messages."),
                    "type": string_param("Optional: only this message type."),
                    "state": string_param("Optional: only this delivery state."),
                    "limit": {"type": "integer", "minimum": 1, "maximum": 500},
                }
            ),
            handler=list_messages,
            read_only=True,
        ),
        route_tool(
            "palaia_message_send",
            "messaging",
            "Send a message to an AI session as the owner.",
            "POST",
            "/api/messenger/send",
            body=SendAsOwnerRequest,
        ),
        route_tool(
            "palaia_message_ack",
            "messaging",
            "Mark a message in the owner's inbox as handled.",
            "POST",
            "/api/messenger/inbox/{envelope_id}/ack",
            params={"envelope_id": "The message's id."},
        ),
        route_tool(
            "palaia_conversation_end",
            "messaging",
            "End a conversation between AI sessions.",
            "POST",
            "/api/messenger/threads/{envelope_id}/end",
            params={"envelope_id": "The id of a message in the conversation."},
        ),
        AdminToolSpec(
            name="palaia_sessions_list",
            family="messaging",
            description="The AI sessions registered in palaia's session directory.",
            parameters=object_schema({}),
            handler=_get("/api/directory/"),
            read_only=True,
        ),
        route_tool(
            "palaia_session_remove",
            "messaging",
            "Remove a session from the session directory.",
            "POST",
            "/api/directory/{handle}/deregister",
            params={"handle": "The session's handle."},
        ),
        AdminToolSpec(
            name="palaia_stash_list",
            family="messaging",
            description="The shared scratch space: namespaces and how full it is.",
            parameters=object_schema({}),
            handler=_get("/api/stash/"),
            read_only=True,
        ),
        route_tool(
            "palaia_stash_set",
            "messaging",
            "Put a value into the shared scratch space.",
            "PUT",
            "/api/stash/{namespace}/{key}",
            body=SetBody,
            params={"namespace": "The namespace.", "key": "The key."},
        ),
        route_tool(
            "palaia_stash_delete",
            "messaging",
            "Delete a value from the shared scratch space.",
            "DELETE",
            "/api/stash/{namespace}/{key}",
            params={"namespace": "The namespace.", "key": "The key."},
        ),
        AdminToolSpec(
            name="palaia_notifications_list",
            family="messaging",
            description="The dashboard's notifications.",
            parameters=object_schema(
                {"unread_only": {"type": "boolean", "description": "Only unread ones."}}
            ),
            handler=lambda context, arguments: context.route(
                "GET",
                "/api/notifications",
                query={"unread_only": arguments.get("unread_only")},
            ),
            read_only=True,
        ),
        AdminToolSpec(
            name="palaia_notifications_read",
            family="messaging",
            description="Mark one notification as read, or all of them without an id.",
            parameters=object_schema(
                {"notification_id": {"type": "integer", "description": "Optional: just this one."}}
            ),
            handler=read_notifications,
            routes=(
                RouteRef("POST", "/api/notifications/{notification_id}/read"),
                RouteRef("POST", "/api/notifications/read_all"),
            ),
        ),
    ]


# -------------------------------------------------------------------- telegram


def telegram_family(toolkit: AdminToolkit) -> list[AdminToolSpec]:
    return [
        AdminToolSpec(
            name="palaia_telegram_status",
            family="telegram",
            description="The Telegram bots, routes and grants, and whether each bot works.",
            parameters=object_schema({}),
            handler=_get("/api/telegram/status"),
            read_only=True,
        ),
        route_tool(
            "palaia_telegram_bot_add",
            "telegram",
            "Add a Telegram bot. Store its token first with palaia_secret_set.",
            "POST",
            "/api/telegram/bots",
            body=BotCreate,
        ),
        route_tool(
            "palaia_telegram_bot_update",
            "telegram",
            "Change a Telegram bot: label, transport, on or off, secret names.",
            "PATCH",
            "/api/telegram/bots/{key}",
            body=BotUpdate,
            params={"key": "The bot's key."},
        ),
        route_tool(
            "palaia_telegram_bot_remove",
            "telegram",
            "Remove a Telegram bot and its routes.",
            "DELETE",
            "/api/telegram/bots/{key}",
            params={"key": "The bot's key."},
            confirm="always",
            preview=_static("remove the Telegram bot {key} and every route through it."),
        ),
        route_tool(
            "palaia_telegram_bot_check",
            "telegram",
            "Check now whether a Telegram bot's token works.",
            "POST",
            "/api/telegram/bots/{key}/check",
            params={"key": "The bot's key."},
        ),
        route_tool(
            "palaia_telegram_route_add",
            "telegram",
            "Route a Telegram chat's messages somewhere in palaia.",
            "POST",
            "/api/telegram/routes",
            body=TelegramRoute,
        ),
        route_tool(
            "palaia_telegram_route_replace",
            "telegram",
            "Change a Telegram rule: where its chat's messages go, and its bot or chat too. "
            "old_bot and old_chat name the rule as it is now; bot, chat and destination are "
            "the rule afterwards.",
            "PUT",
            "/api/telegram/routes/{bot}/{chat}",
            body=TelegramRoute,
            params={
                "bot": "The bot of the rule to change, as it is now (palaia_telegram_status).",
                "chat": "The chat of the rule to change, as it is now (palaia_telegram_status).",
            },
            path_args={"bot": "old_bot", "chat": "old_chat"},
        ),
        route_tool(
            "palaia_telegram_route_remove",
            "telegram",
            "Stop routing a Telegram chat's messages.",
            "DELETE",
            "/api/telegram/routes/{bot}/{chat}",
            params={"bot": "The bot's key.", "chat": "The chat's id."},
            confirm="always",
            preview=_static("stop routing chat {chat} of bot {bot}."),
        ),
        route_tool(
            "palaia_telegram_grant_set",
            "telegram",
            "Set which bots and chats a tool set may send to.",
            "PUT",
            "/api/telegram/grants/{profile}",
            body=GrantUpdate,
            params={"profile": "The tool set's path."},
        ),
        route_tool(
            "palaia_telegram_grant_remove",
            "telegram",
            "Take away a tool set's permission to send through Telegram.",
            "DELETE",
            "/api/telegram/grants/{profile}",
            params={"profile": "The tool set's path."},
            confirm="always",
            preview=_static("stop tool set {profile} from sending anything through Telegram."),
        ),
    ]


# ------------------------------------------------------ automations and hooks


def automations_family(toolkit: AdminToolkit) -> list[AdminToolSpec]:
    automation = {"automation_id": "The automation's id."}
    hook = {"hook_id": "The webhook's id."}
    return [
        AdminToolSpec(
            name="palaia_automations_list",
            family="automations",
            description="The automations (when something happens, do something).",
            parameters=object_schema({}),
            handler=_get("/api/automations"),
            read_only=True,
        ),
        route_tool(
            "palaia_automation_create",
            "automations",
            "Create an automation: a trigger event, optional conditions, one action.",
            "POST",
            "/api/automations",
            body=CreateAutomationRequest,
        ),
        route_tool(
            "palaia_automation_update",
            "automations",
            "Change an automation.",
            "PUT",
            "/api/automations/{automation_id}",
            body=UpdateAutomationRequest,
            params=automation,
        ),
        route_tool(
            "palaia_automation_enable",
            "automations",
            "Switch an automation on or off.",
            "PATCH",
            "/api/automations/{automation_id}",
            body=AutomationEnabledRequest,
            params=automation,
        ),
        route_tool(
            "palaia_automation_delete",
            "automations",
            "Delete an automation.",
            "DELETE",
            "/api/automations/{automation_id}",
            params=automation,
            confirm="always",
            preview=_static("delete automation {automation_id} and its delivery log."),
        ),
        route_tool(
            "palaia_automation_test",
            "automations",
            "Run an automation once with sample event data, to try it.",
            "POST",
            "/api/automations/{automation_id}/test_fire",
            body=TestFireRequest,
            params=automation,
        ),
        AdminToolSpec(
            name="palaia_webhooks_list",
            family="automations",
            description="The webhooks palaia sends its events to.",
            parameters=object_schema({}),
            handler=_get("/api/hooks"),
            read_only=True,
        ),
        route_tool(
            "palaia_webhook_create",
            "automations",
            "Send palaia's events to a web address. Returns the signing secret once.",
            "POST",
            "/api/hooks",
            body=CreateHookRequest,
        ),
        route_tool(
            "palaia_webhook_enable",
            "automations",
            "Switch a webhook on or off.",
            "PATCH",
            "/api/hooks/{hook_id}",
            body=HookEnabledRequest,
            params=hook,
        ),
        route_tool(
            "palaia_webhook_delete",
            "automations",
            "Delete a webhook.",
            "DELETE",
            "/api/hooks/{hook_id}",
            params=hook,
            confirm="always",
            preview=_static("delete webhook {hook_id}: palaia stops sending events there."),
        ),
    ]


# ---------------------------------------------------------------- agent targets


#: What a target's arguments may carry a credential in, though they should
#: not: a token typed into a plain header ``value`` (refused, but after the
#: call is journalled), and an ``url`` that is itself the credential (a
#: Zapier or n8n hook that belongs in ``url_secret``). Neither is a stored
#: secret yet, so the journal's value scan cannot know it; these keys are
#: hidden wherever they appear in the arguments.
_TARGET_SECRET_ARGS = ("value", "url")


def _target_refused_args(arguments: Mapping[str, Any]) -> dict[str, Any]:
    """What a refused target create or update journals (issue #1188): the
    target's name and kind, and only where they have the shape of one.
    Whatever made the hub refuse it may be a token pasted into a field that
    is not a secret (a routine id, a label), which neither the secret store
    nor :data:`_TARGET_SECRET_ARGS` knows."""

    def a_name(value: object) -> bool:
        return isinstance(value, str) and TARGET_NAME_RE.fullmatch(value) is not None

    safe: dict[str, Any] = {}
    if a_name(arguments.get("name")):
        safe["name"] = arguments["name"]
    target = arguments.get("target")
    if isinstance(target, Mapping):
        kept: dict[str, Any] = {}
        if target.get("kind") in get_args(TargetKind):
            kept["kind"] = target["kind"]
        if a_name(target.get("name")):
            kept["name"] = target["name"]
        safe["target"] = kept
    return safe


def targets_family(toolkit: AdminToolkit) -> list[AdminToolSpec]:
    """Issue #1103: the outside agents and services automations and Telegram
    rules hand work to. Secrets are named here, never passed: store a token
    with palaia_secret_set first."""
    target = {"name": "The target's name."}
    return [
        AdminToolSpec(
            name="palaia_targets_list",
            family="automations",
            description=(
                "The agent targets: Claude Code routines, Managed Agents, ChatGPT workspace "
                "agents and HTTP services that automations and Telegram rules can hand work to."
            ),
            parameters=object_schema({}),
            handler=_get("/api/targets"),
            read_only=True,
        ),
        route_tool(
            "palaia_target_create",
            "automations",
            "Add an agent target. Name its token's secret (store it with palaia_secret_set).",
            "POST",
            "/api/targets",
            body=TargetRequest,
            secret_args=_TARGET_SECRET_ARGS,
            refused_args=_target_refused_args,
        ),
        route_tool(
            "palaia_target_update",
            "automations",
            "Change an agent target (its name and kind stay).",
            "PUT",
            "/api/targets/{name}",
            body=TargetRequest,
            params=target,
            secret_args=_TARGET_SECRET_ARGS,
            refused_args=_target_refused_args,
        ),
        route_tool(
            "palaia_target_enable",
            "automations",
            "Switch an agent target on or off.",
            "PATCH",
            "/api/targets/{name}",
            body=TargetEnabledRequest,
            params=target,
        ),
        route_tool(
            "palaia_target_delete",
            "automations",
            "Delete an agent target that no automation or Telegram rule uses.",
            "DELETE",
            "/api/targets/{name}",
            params=target,
            confirm="always",
            preview=_static("delete agent target {name}."),
        ),
        route_tool(
            "palaia_target_test",
            "automations",
            "Send a test message to an agent target. It is a real call and counts against "
            "the target's hourly limit.",
            "POST",
            "/api/targets/{name}/test",
            body=TargetTestRequest,
            params=target,
            confirm="always",
            preview=_static(
                "send a test message to agent target {name}; it starts a real run there."
            ),
        ),
    ]


# ---------------------------------------------------------------------- agents

_AGENT_PARAM = {"name": "The agent's name."}


async def _agent_summary(
    context: CallContext, name: str, changes: dict[str, Any], *, update: bool
) -> str:
    body = await context.route(
        "POST",
        "/api/agents/_preview",
        json_body={"name": name, "update": update, "changes": changes},
    )
    return str(body.get("summary", "")) if isinstance(body, dict) else ""


def agents_family(toolkit: AdminToolkit) -> list[AdminToolSpec]:
    """SPEC-704: palaia agents, set up by a person's connection only."""

    async def create_preview(context: CallContext, arguments: dict[str, Any]) -> str:
        changes = {k: v for k, v in arguments.items() if k != "name"}
        summary = await _agent_summary(
            context, str(arguments.get("name", "")), changes, update=False
        )
        return "create this agent.\n\n" + summary

    async def update_preview(context: CallContext, arguments: dict[str, Any]) -> str:
        changes = {k: v for k, v in arguments.items() if k != "name"}
        summary = await _agent_summary(
            context, str(arguments.get("name", "")), changes, update=True
        )
        return "change this agent; afterwards it reads:\n\n" + summary

    async def tools_available(context: CallContext, arguments: dict[str, Any]) -> Any:
        return await context.route("GET", "/api/agents/_tools")

    return [
        AdminToolSpec(
            name="palaia_agents_list",
            family="agents",
            description=(
                "The palaia agents on this server: what each does, when it runs, its last run "
                "and its next one."
            ),
            parameters=object_schema({}),
            handler=_get("/api/agents"),
            read_only=True,
        ),
        route_tool(
            "palaia_agent_get",
            "agents",
            "One palaia agent: its definition, a plain summary, its last and next run.",
            "GET",
            "/api/agents/{name}",
            params=_AGENT_PARAM,
            read_only=True,
        ),
        AdminToolSpec(
            name="palaia_tools_available",
            family="agents",
            description=(
                "What an agent can be given: the memories, installed add-ons and connected "
                "servers, the built-in tools and the Telegram chats routed to agents. Call it "
                "before palaia_agent_create."
            ),
            parameters=object_schema({}),
            handler=tools_available,
            routes=(RouteRef("GET", "/api/agents/_tools"),),
            read_only=True,
        ),
        route_tool(
            "palaia_agent_create",
            "agents",
            (
                "Set up a palaia agent: instructions and a model, the palaia tools it may use "
                "(its own memory; stash, Telegram, the messenger and add-ons such as the "
                "browser only when named), triggers (cron-style schedules, events), optional "
                "Python script steps run in a sandbox, the Telegram chats it may report to, and "
                "its limits. Without confirm it changes nothing and answers with a plain summary: "
                "show it to the user and ask before calling again with confirm: true. To let "
                "people talk to it on Telegram, route a chat to it with "
                "palaia_telegram_route_add (destination kind 'agent'). With the messenger it "
                "gets the handle agent-<name>: a message there starts a run, and it answers "
                "only who wrote to it."
            ),
            "POST",
            "/api/agents",
            body=CreateAgentRequest,
            confirm="always",
            preview=create_preview,
        ),
        route_tool(
            "palaia_agent_update",
            "agents",
            (
                "Change a palaia agent; fields left out keep their value. Without confirm it "
                "answers with the summary of the changed agent and changes nothing."
            ),
            "PUT",
            "/api/agents/{name}",
            body=UpdateAgentRequest,
            params=_AGENT_PARAM,
            confirm="always",
            preview=update_preview,
        ),
        route_tool(
            "palaia_agent_enable",
            "agents",
            "Switch a palaia agent on or off (off: no trigger starts it).",
            "PATCH",
            "/api/agents/{name}",
            body=AgentEnabledRequest,
            params=_AGENT_PARAM,
        ),
        route_tool(
            "palaia_agent_delete",
            "agents",
            "Delete a palaia agent and its run journal. Its memory stays.",
            "DELETE",
            "/api/agents/{name}",
            params=_AGENT_PARAM,
            confirm="always",
            preview=_static(
                "delete the agent {name} and its run journal; its memory and notes stay."
            ),
        ),
        route_tool(
            "palaia_agent_run",
            "agents",
            "Start a palaia agent now (it queues when a run is going on).",
            "POST",
            "/api/agents/{name}/run",
            params=_AGENT_PARAM,
        ),
        route_tool(
            "palaia_agent_test",
            "agents",
            (
                "One dry run of a palaia agent, optionally with a message as if someone had "
                "written it. It uses its tools for real (its memory included), but the Telegram "
                "messages it would send come back to you instead of going out."
            ),
            "POST",
            "/api/agents/{name}/test",
            body=TestAgentRequest,
            params=_AGENT_PARAM,
        ),
        route_tool(
            "palaia_agent_runs",
            "agents",
            (
                "A palaia agent's run journal, newest first: trigger, duration, tools called, "
                "messages sent, outcome, cost for API-key models."
            ),
            "GET",
            "/api/agents/{name}/runs",
            params=_AGENT_PARAM,
            query={
                "limit": {"type": "integer", "minimum": 1, "maximum": 200, "default": 20},
                "before": {"type": "integer", "minimum": 1, "description": "the last run id seen"},
            },
            read_only=True,
        ),
    ]


# ---------------------------------------------------------------------- build


# -------------------------------------------------------------------- AI tools

_TOOL_PARAM = {"tool": "claude, codex, agy (Antigravity) or grok (Grok Build)."}
#: Output lines of an install the tool answers with (the end, where errors are).
_INSTALL_TAIL_LINES = 25


def ai_tools_family(toolkit: AdminToolkit) -> list[AdminToolSpec]:
    """SPEC-701's AI tools on the palaia server, and the model choice."""

    async def install(context: CallContext, arguments: dict[str, Any]) -> Any:
        frames = await context.route(
            "POST", "/api/ai-tools/{tool}/install", path_params={"tool": arguments["tool"]}
        )
        text: list[str] = []
        exit_code: int | None = None
        for frame in frames if isinstance(frames, list) else []:
            if not isinstance(frame, dict):
                continue
            if frame.get("type") == "output":
                text.append(str(frame.get("text", "")))
            elif frame.get("type") == "exit":
                exit_code = frame.get("code")
            elif frame.get("type") == "error":
                raise AdminToolError(str(frame.get("message") or "The install failed."))
        return {
            "installed": exit_code == 0,
            "exit_code": exit_code,
            "output_tail": screen_text("".join(text).encode()).splitlines()[-_INSTALL_TAIL_LINES:],
            "next": "Check the tool's row with palaia_ai_tools_status, then sign in.",
        }

    async def install_preview(context: CallContext, arguments: dict[str, Any]) -> str:
        return (
            f"download and run the official installer of {arguments.get('tool')} on the "
            "palaia server, as the user palaia's helper runs as."
        )

    async def model_preview(context: CallContext, arguments: dict[str, Any]) -> str:
        api = arguments.get("api") or {}
        provider = api.get("provider", "the chosen provider")
        return (
            f"use an API key for {provider} for palaia's background work: every run is "
            "billed by the provider, up to the monthly spending limit. The key must be "
            f"stored first (palaia_secret_set, name {api_key_secret_name(provider)!r})."
            if provider in ("anthropic", "openai", "gemini", "xai", "openai_compatible")
            else "use an API key for palaia's background work, billed per use."
        )

    return [
        AdminToolSpec(
            name="palaia_ai_tools_status",
            family="ai_tools",
            description=(
                "The AI tools on this server (Claude Code, Codex, Antigravity, Grok "
                "Build): installed or not, version, signed in, plan, and whether the tool "
                "is confirmed to stay limited to the memories."
            ),
            parameters=object_schema({}),
            handler=_get("/api/ai-tools"),
            read_only=True,
        ),
        route_tool(
            "palaia_ai_tools_check",
            "ai_tools",
            "Look again which AI tools are installed on this server and signed in (after "
            "the user changed one by hand).",
            "POST",
            "/api/ai-tools/refresh",
        ),
        AdminToolSpec(
            name="palaia_ai_tool_install",
            family="ai_tools",
            description=(
                "Install an AI tool on this server with its vendor's official "
                "installer. Answers when the installer has finished."
            ),
            parameters=object_schema(
                {"tool": string_param(_TOOL_PARAM["tool"]), CONFIRM_ARG: CONFIRM_SCHEMA},
                ["tool"],
            ),
            handler=install,
            routes=(RouteRef("POST", "/api/ai-tools/{tool}/install"),),
            confirm="always",
            preview=install_preview,
        ),
        route_tool(
            "palaia_ai_tool_sign_in",
            "ai_tools",
            "Start signing in to an AI tool on this server with the user's own "
            "account. Answers with `link` (the user opens it) and, for most tools, "
            "`device_code` (the user enters it there): hand both to the user. When "
            "`asks_for_code` is true, the browser shows the user a code afterwards: ask "
            "for it and pass it to palaia_ai_tool_sign_in_code. Otherwise ask for the "
            "state with palaia_ai_tool_sign_in_status once the user is done. Open 15 minutes. "
            "Grok Build signs in from the dashboard only.",
            "POST",
            "/api/ai-tools/{tool}/agent-sign-in",
            params=_TOOL_PARAM,
        ),
        route_tool(
            "palaia_ai_tool_sign_in_code",
            "ai_tools",
            "Pass the code the browser showed the user into a running sign-in "
            "(one that answered asks_for_code). Answers whether the tool is "
            "now signed in.",
            "POST",
            "/api/ai-tools/sign-ins/{sign_in_id}/code",
            body=SignInCodeIn,
            params={"sign_in_id": "The sign_in_id sign-in answered with."},
            secret_args=("code",),
        ),
        route_tool(
            "palaia_ai_tool_sign_in_status",
            "ai_tools",
            "Whether a sign-in started with the sign-in tool is still waiting, and "
            "once it ended, whether the tool is signed in.",
            "GET",
            "/api/ai-tools/sign-ins/{sign_in_id}",
            params={"sign_in_id": "The sign_in_id sign-in answered with."},
            read_only=True,
        ),
        route_tool(
            "palaia_ai_tool_sign_out",
            "ai_tools",
            "Sign an AI tool on this server out of the user's account (not "
            "Antigravity, which signs out only inside itself).",
            "POST",
            "/api/ai-tools/{tool}/sign-out",
            params=_TOOL_PARAM,
            confirm="always",
            preview=_static(
                "sign {tool} on the palaia server out of the user's account; palaia can "
                "no longer use it until someone signs in again."
            ),
        ),
        AdminToolSpec(
            name="palaia_model_status",
            family="ai_tools",
            description=(
                "Which model files and tidies up memories (an AI tool on "
                "the server, an API key, or none), the API providers, and this month's "
                "API spending against its limit."
            ),
            parameters=object_schema({}),
            handler=_get("/api/model"),
            read_only=True,
        ),
        route_tool(
            "palaia_model_set",
            "ai_tools",
            "Choose the model for filing and tidying up memories: choice 'tool' with a "
            "signed-in tool from the AI tools list, 'api' with provider settings (the "
            "key stored first with palaia_secret_set), or 'none'. Takes effect with the "
            "next run.",
            "PUT",
            "/api/model",
            body=ModelUpdate,
            confirm="when",
            needs_confirm=lambda arguments: arguments.get("choice") == "api",
            preview=model_preview,
        ),
    ]


def credentials_family(toolkit: AdminToolkit) -> list[AdminToolSpec]:
    """SPEC-705: create a credential's shape; the owner types its value."""
    prepare = route_tool(
        "palaia_credential_prepare",
        "credentials",
        "Prepare a credential (an API key or token) for the owner to enter: its name, purpose, "
        "preset (bearer, header, query, higgsfield), the hosts it may be sent to, optional "
        "paths, the header or query parameter name for the header and query presets, and "
        "environment variable names. Returns the dashboard link where the owner types the "
        "value; this tool never takes a value, and the new credential is granted to no one "
        "until the owner chooses.",
        "POST",
        "/api/credentials",
        body=CreateCredentialRequest,
    )
    route_handler = prepare.handler

    async def handler(context: CallContext, arguments: dict[str, Any]) -> Any:
        created = await route_handler(context, arguments)
        link = created.get("dashboard_url", "") if isinstance(created, dict) else ""
        return {
            "credential": created,
            "dashboard_url": link,
            "next_step": (
                "Ask the owner to open this link, type the value and choose which devices and "
                f"AI apps may use it: {link}"
            ),
        }

    return [dataclasses.replace(prepare, handler=handler)]


# ---------------------------------------------------------------- agent rules


def _rule_scope(arguments: Mapping[str, Any]) -> str:
    project = arguments.get("project")
    apps = arguments.get("apps") or []
    where = f"in project {_quoted(project)}" if project else "everywhere"
    who = "for " + ", ".join(str(a) for a in apps) if apps else "for every app"
    return f"{where}, {who}"


def agent_rules_family(toolkit: AdminToolkit) -> list[AdminToolSpec]:
    """SPEC-710: rules for every agent session, agent texts for instruction
    files, and hooks for the owner's computers. Every change is previewed
    with the exact text agents will get, and needs ``confirm``."""
    rule = {"rule_id": "The rule's id (r-…), from palaia_agent_rules_list."}
    project = {"project_id": "The project's id, from palaia_agent_rules_list."}
    hook = {"hook_id": "The hook's id (h-…), from palaia_agent_rules_list."}
    device = {"device_id": "The computer's id, from palaia_agent_sync_status."}
    text_key = {"key": "global, or project:<project id>."}

    async def rule_preview(context: CallContext, arguments: dict[str, Any]) -> str:
        kind = arguments.get("kind") or "always"
        text = _quoted(arguments.get("text", ""))
        if kind == "situational":
            return (
                f"set this rule {_rule_scope(arguments)}, for the moment "
                f"{_quoted(arguments.get('when', ''))}: {text}. Every matching agent session "
                "gets it as one line of its briefing."
            )
        return (
            f"set this rule {_rule_scope(arguments)}: {text}. Every matching agent session "
            "gets it at its start."
        )

    async def hook_preview(context: CallContext, arguments: dict[str, Any]) -> str:
        apps = ", ".join(str(a) for a in arguments.get("apps") or [])
        return (
            f"set the hook {_quoted(arguments.get('name', ''))} for {apps} at "
            f"{arguments.get('event', '')}, running {_quoted(arguments.get('command', ''))}. "
            "Each computer runs it only after a person there approved this version "
            "(palaia agents approve)."
        )

    async def text_preview(context: CallContext, arguments: dict[str, Any]) -> str:
        where = (
            "every app's user-level instruction file"
            if arguments.get("project_id") is None
            else (f"the instruction files of project {_quoted(arguments.get('project_id'))}")
        )
        body = str(arguments.get("body", ""))
        shown = body if len(body) <= 600 else body[:600] + " …"
        return f"write this agent text into palaia's block of {where}:\n\n{shown}"

    async def settings_preview(context: CallContext, arguments: dict[str, Any]) -> str:
        parts: list[str] = []
        if arguments.get("briefing_max_chars") is not None:
            parts.append(f"set the briefing limit to {arguments['briefing_max_chars']} characters")
        if arguments.get("instructions_digest") is not None:
            state = "on" if arguments["instructions_digest"] else "off"
            parts.append(f"switch the general rules in server instructions {state}")
        return " and ".join(parts) + "." if parts else "change nothing."

    return [
        AdminToolSpec(
            name="palaia_agent_rules_list",
            family="agent_rules",
            description=(
                "The rules palaia gives every agent session (with their scope, project and "
                "apps), the projects, the agent texts for instruction files, the hooks and "
                "the briefing size limit. Histories: palaia_agent_rule_history."
            ),
            parameters=object_schema({}),
            handler=_get("/api/agent-rules"),
            read_only=True,
        ),
        route_tool(
            "palaia_agent_rule_create",
            "agent_rules",
            "Add a rule for agents: always (part of every matching session's briefing) or "
            "situational (a moment plus what to look up in memory). No project and no apps "
            "means every session.",
            "POST",
            "/api/agent-rules/rules",
            body=AgentRuleBody,
            confirm="always",
            preview=rule_preview,
        ),
        route_tool(
            "palaia_agent_rule_update",
            "agent_rules",
            "Change a rule (all its fields, as it should read afterwards); also switches it "
            "on or off.",
            "PUT",
            "/api/agent-rules/rules/{rule_id}",
            body=AgentRuleBody,
            params=rule,
            confirm="always",
            preview=rule_preview,
        ),
        route_tool(
            "palaia_agent_rule_remove",
            "agent_rules",
            "Remove a rule. It stays in the history and can be restored.",
            "DELETE",
            "/api/agent-rules/rules/{rule_id}",
            params=rule,
            confirm="always",
            preview=_static("remove rule {rule_id}; agents stop getting it."),
        ),
        route_tool(
            "palaia_agent_rule_history",
            "agent_rules",
            "Every version of a rule, newest first: what it said, when and who changed it.",
            "GET",
            "/api/agent-rules/rules/{rule_id}/history",
            params=rule,
            read_only=True,
        ),
        route_tool(
            "palaia_agent_rule_restore",
            "agent_rules",
            "Bring back an earlier version of a rule (as a new version).",
            "POST",
            "/api/agent-rules/rules/{rule_id}/restore",
            body=AgentRestoreBody,
            params=rule,
            confirm="always",
            preview=_static("restore version {version} of rule {rule_id}."),
        ),
        route_tool(
            "palaia_agent_rules_import",
            "agent_rules",
            "Turn pasted text (one rule per bullet, or per paragraph) into rules. With "
            "apply false it only lists them; show that list to the person, then call again "
            "with apply true.",
            "POST",
            "/api/agent-rules/import",
            body=AgentRulesImportBody,
            confirm="when",
            needs_confirm=lambda arguments: bool(arguments.get("apply")),
            preview=_static("add every rule of the text as listed by the preview call."),
        ),
        route_tool(
            "palaia_agent_rules_preview",
            "agent_rules",
            "The briefing an app's session gets in a project, its length against the limit, "
            "and palaia's blocks for the instruction files.",
            "POST",
            "/api/agent-rules/preview",
            body=AgentRulesPreviewBody,
            read_only=True,
        ),
        route_tool(
            "palaia_agent_project_create",
            "agent_rules",
            "Add a project, recognised by its git remotes (github.com/owner/repo) or folders.",
            "POST",
            "/api/agent-rules/projects",
            body=AgentProjectCreateBody,
            confirm="always",
            preview=_static("add project {id} ({name})."),
        ),
        route_tool(
            "palaia_agent_project_update",
            "agent_rules",
            "Change a project's name, git remotes or folders.",
            "PUT",
            "/api/agent-rules/projects/{project_id}",
            body=AgentProjectBody,
            params=project,
            confirm="always",
            preview=_static("change project {project_id}."),
        ),
        route_tool(
            "palaia_agent_project_delete",
            "agent_rules",
            "Delete a project that no rule uses any more.",
            "DELETE",
            "/api/agent-rules/projects/{project_id}",
            params=project,
            confirm="always",
            preview=_static("delete project {project_id} and its agent text."),
        ),
        route_tool(
            "palaia_agent_text_set",
            "agent_rules",
            "Set the global agent text (palaia's block in every app's user-level instruction "
            "file, such as ~/.codex/AGENTS.md).",
            "PUT",
            "/api/agent-rules/texts/global",
            body=AgentTextBody,
            confirm="always",
            preview=text_preview,
        ),
        route_tool(
            "palaia_agent_project_text_set",
            "agent_rules",
            "Set a project's agent text (palaia's block in AGENTS.md and the like, in the "
            "project's repositories registered on each computer).",
            "PUT",
            "/api/agent-rules/texts/projects/{project_id}",
            body=AgentTextBody,
            params=project,
            confirm="always",
            preview=text_preview,
        ),
        route_tool(
            "palaia_agent_text_history",
            "agent_rules",
            "Every version of an agent text, newest first.",
            "GET",
            "/api/agent-rules/texts/{key}/history",
            params=text_key,
            read_only=True,
        ),
        route_tool(
            "palaia_agent_text_restore",
            "agent_rules",
            "Bring back an earlier version of an agent text (as a new version).",
            "POST",
            "/api/agent-rules/texts/{key}/restore",
            body=AgentRestoreBody,
            params=text_key,
            confirm="always",
            preview=_static("restore version {version} of agent text {key}."),
        ),
        route_tool(
            "palaia_agent_hook_create",
            "agent_rules",
            "Add a hook: a command the chosen apps run at an event (session_start, "
            "user_prompt, pre_tool_use, post_tool_use, stop, session_end). A computer runs a "
            "new or changed hook only after a person there approved it.",
            "POST",
            "/api/agent-rules/hooks",
            body=AgentHookBody,
            confirm="always",
            preview=hook_preview,
        ),
        route_tool(
            "palaia_agent_hook_update",
            "agent_rules",
            "Change a hook (as it should read afterwards). Computers keep running the version "
            "they approved until a person there approves the new one.",
            "PUT",
            "/api/agent-rules/hooks/{hook_id}",
            body=AgentHookBody,
            params=hook,
            confirm="always",
            preview=hook_preview,
        ),
        route_tool(
            "palaia_agent_hook_delete",
            "agent_rules",
            "Remove a hook from every computer at its next sync.",
            "DELETE",
            "/api/agent-rules/hooks/{hook_id}",
            params=hook,
            confirm="always",
            preview=_static("remove hook {hook_id} from every computer."),
        ),
        route_tool(
            "palaia_agent_rules_settings_set",
            "agent_rules",
            "Set the briefing size limit (characters) and whether the general rules also go "
            "into every connection's server instructions.",
            "PUT",
            "/api/agent-rules/settings",
            body=AgentRulesSettingsBody,
            confirm="always",
            preview=settings_preview,
        ),
        AdminToolSpec(
            name="palaia_agent_sync_status",
            family="agent_rules",
            description=(
                "The computers with the palaia program: which apps get rules there, the state "
                "of each instruction file and hook (in sync, changed there, waiting for "
                "approval …) and when each last synced."
            ),
            parameters=object_schema({}),
            handler=_get("/api/agent-rules/devices"),
            read_only=True,
        ),
        route_tool(
            "palaia_agent_sync_stop",
            "agent_rules",
            "Stop agent rules on one computer: at its next sync, palaia takes out everything "
            "it put there (its blocks, hook entries, files it created).",
            "POST",
            "/api/agent-rules/devices/{device_id}/stop",
            params=device,
            confirm="always",
            preview=_static(
                "remove palaia's rules, blocks and hooks from computer {device_id} at its "
                "next sync."
            ),
        ),
        route_tool(
            "palaia_agent_sync_resume",
            "agent_rules",
            "Resume agent rules on a computer stopped before; it picks them up again at its "
            "next palaia agents sync.",
            "POST",
            "/api/agent-rules/devices/{device_id}/resume",
            params=device,
            confirm="always",
            preview=_static("resume agent rules on computer {device_id}."),
        ),
    ]


def build_catalog(
    toolkit: AdminToolkit, extra_settings: Sequence[Setting] = ()
) -> list[AdminToolSpec]:
    """Every admin tool of this hub."""
    settings = [
        *mode_settings(),
        *update_settings(),
        *timezone_settings(),
        *network_settings(),
        *extra_settings,
    ]
    return [
        *status_family(toolkit),
        *settings_family(toolkit, settings),
        *updates_family(toolkit),
        *lifecycle_family(toolkit),
        *backups_family(toolkit),
        *memories_family(toolkit),
        *connections_family(toolkit),
        *addons_family(toolkit),
        *gateway_family(toolkit),
        *exposure_family(toolkit),
        *network_family(toolkit),
        *messaging_family(toolkit),
        *telegram_family(toolkit),
        *automations_family(toolkit),
        *targets_family(toolkit),
        *agent_rules_family(toolkit),
        *ai_tools_family(toolkit),
        *credentials_family(toolkit),
        *agents_family(toolkit),
    ]


__all__ = ["ROUTE_EXCEPTIONS", "build_catalog"]
