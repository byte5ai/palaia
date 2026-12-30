"""Every setting the dashboard can change, for ``palaia_settings_*`` (SPEC-703).

A :class:`Setting` names one value, says what it may be and where the
dashboard shows it, and reads and writes it through the same route the
dashboard uses — there is no second place a setting is stored or checked.
:func:`mode_settings` covers Settings › Access & sign-in (``POST
/api/mode``); further families add their own (the update channel, from the
update service).
"""

from __future__ import annotations

from collections.abc import Awaitable, Callable, Sequence
from dataclasses import dataclass
from typing import Any, Literal

from ..netroute.common import PROXY_PASSWORD_SECRET, TAILSCALE_AUTH_KEY_SECRET
from .guard import AdminCaller
from .tools import AdminToolError, CallContext, RouteRef

Kind = Literal["choice", "boolean", "text"]

MODE_ROUTE = RouteRef("POST", "/api/mode")
MODE_READ = RouteRef("GET", "/api/mode")
UPDATE_CHANNEL_ROUTE = RouteRef("PUT", "/api/update/channel")
UPDATE_STATUS_READ = RouteRef("GET", "/api/update/status")
TIMEZONE_ROUTE = RouteRef("PUT", "/api/timezone")
TIMEZONE_READ = RouteRef("GET", "/api/timezone")
NETWORK_ROUTE = RouteRef("PUT", "/api/network")
NETWORK_READ = RouteRef("GET", "/api/network")


@dataclass(frozen=True)
class Setting:
    """One setting: its rules, where it lives, and how to read and change it."""

    key: str
    kind: Kind
    description: str
    #: Where the dashboard shows it, e.g. "Settings › Access & sign-in".
    where: str
    read: Callable[[CallContext], Awaitable[Any]]
    write: Callable[[CallContext, Any], Awaitable[Any]]
    #: The route a change goes through (the parity test reads it).
    route: RouteRef
    choices: tuple[str, ...] = ()
    #: ``None`` is a valid value (it means "the default").
    nullable: bool = False
    #: A change needs ``confirm: true`` (it changes who can reach palaia).
    risky: bool = False
    #: When the change takes effect, in plain words.
    applies: str = "right away"
    #: What to send along with a change that belongs to this setting's
    #: current value: current value and revision, from one read.
    read_revision: Callable[[CallContext], Awaitable[tuple[Any, str]]] | None = None
    #: A warning when setting ``value`` would cut the caller's own access.
    lockout: Callable[[AdminCaller, Any], str | None] | None = None

    def check(self, value: Any) -> Any:
        """``value``, when it is one this setting accepts; else :class:`AdminToolError`."""
        if value is None:
            if self.nullable:
                return None
            raise AdminToolError(f"{self.key} needs a value.")
        if self.kind == "boolean":
            if not isinstance(value, bool):
                raise AdminToolError(f"{self.key} is true or false.")
            return value
        if not isinstance(value, str) or not value.strip():
            raise AdminToolError(f"{self.key} is a text value.")
        if self.kind == "choice" and value not in self.choices:
            raise AdminToolError(f"{self.key} is one of: {', '.join(self.choices)}.")
        return value

    async def state(self, context: CallContext) -> dict[str, Any]:
        """:meth:`describe` with the value as it is now, and its revision."""
        if self.read_revision is None:
            return self.describe(await self.read(context))
        current, revision = await self.read_revision(context)
        return {**self.describe(current), "revision": revision}

    def describe(self, current: Any) -> dict[str, Any]:
        return {
            "key": self.key,
            "type": self.kind,
            "allowed": list(self.choices) if self.kind == "choice" else None,
            "can_be_default": self.nullable,
            "current": current,
            "where": self.where,
            "description": self.description,
            "needs_confirm": self.risky,
            "takes_effect": self.applies,
        }


def _mode_field(
    key: str, status_key: str | None = None
) -> tuple[
    Callable[[CallContext], Awaitable[Any]],
    Callable[[CallContext, Any], Awaitable[Any]],
]:
    read_key = status_key or key

    async def read(context: CallContext) -> Any:
        status = await context.route(MODE_READ.method, MODE_READ.path)
        return status.get(read_key) if isinstance(status, dict) else None

    async def write(context: CallContext, value: Any) -> Any:
        return await context.route(MODE_ROUTE.method, MODE_ROUTE.path, json_body={key: value})

    return read, write


_RESTART = "after palaia restarts (palaia_restart, or the dashboard's restart button)"
_ACCESS = "Settings › Access & sign-in"


def _mode_lockout(caller: AdminCaller, value: Any) -> str | None:
    if value == "locked" and caller.via_cloud_entry:
        return (
            "This connection reaches palaia over the internet. In Private mode palaia "
            "accepts no connection from the internet, so after the restart this app can "
            "no longer reach it. Switch back in the dashboard on your own network."
        )
    return None


def _auth_lockout(caller: AdminCaller, value: Any) -> str | None:
    if value is False and caller.kind == "token":
        return (
            "This connection uses an access key. With access keys switched off, palaia no "
            "longer checks them and offers no management tools to any connection without "
            "one, so after the restart this app cannot manage palaia any more. Switch it "
            "back on in the dashboard."
        )
    return None


def _oauth_lockout(caller: AdminCaller, value: Any) -> str | None:
    if value is False and caller.kind == "oauth":
        return (
            "This app signed in with your palaia account. With sign-in for AI apps "
            "switched off, its sign-in stops working after the restart. Switch it back on "
            "in the dashboard."
        )
    return None


def _issuer_lockout(caller: AdminCaller, value: Any) -> str | None:
    if caller.kind == "oauth":
        return (
            "This app signed in under palaia's current sign-in address. After the restart "
            "that sign-in is no longer valid and the app has to sign in again."
        )
    return None


def _address_lockout(caller: AdminCaller, value: Any) -> str | None:
    if caller.via_cloud_entry:
        return (
            "This connection reaches palaia over the internet. If its address changes, the "
            "app has to be connected again under the new one."
        )
    return None


def _host_lockout(caller: AdminCaller, value: Any) -> str | None:
    return (
        "This changes the network address palaia listens on. A connection that reaches "
        "palaia under the old address, this one included, may lose it after the restart."
    )


def mode_settings() -> list[Setting]:
    """Settings › Access & sign-in: everything ``POST /api/mode`` changes."""
    settings: list[Setting] = []

    def add(key: str, kind: Kind, description: str, **extra: Any) -> None:
        read, write = _mode_field(key, extra.pop("status_key", None))
        settings.append(
            Setting(
                key=key,
                kind=kind,
                description=description,
                where=_ACCESS,
                read=read,
                write=write,
                route=MODE_ROUTE,
                risky=True,
                applies=_RESTART,
                **extra,
            )
        )

    add(
        "mode",
        "choice",
        "Who can reach palaia: locked (Private: your own network only), cloud (Cloud: AI "
        "apps from the internet, dashboard private), open (Public: everything public, needs "
        "sign-in).",
        choices=("locked", "cloud", "open"),
        status_key="configured_mode",
        lockout=_mode_lockout,
    )
    add(
        "host",
        "text",
        "The network address palaia listens on, e.g. 0.0.0.0 or 127.0.0.1.",
        lockout=_host_lockout,
    )
    add(
        "auth_enabled",
        "boolean",
        "Whether AI apps need an access key (always on in cloud and open).",
        lockout=_auth_lockout,
    )
    add(
        "oauth_enabled",
        "boolean",
        "Whether AI apps can sign in with your palaia account.",
        lockout=_oauth_lockout,
    )
    add(
        "oauth_issuer",
        "text",
        "The public https address AI apps sign in through.",
        lockout=_issuer_lockout,
    )
    add(
        "dashboard_require_sign_in",
        "boolean",
        "Whether opening the dashboard needs your palaia password. Until it is set, the "
        "mode decides (on in cloud and open once an account exists, off in locked).",
    )
    add(
        "public_url",
        "text",
        "The public address palaia is reached at from the internet.",
        lockout=_address_lockout,
    )
    add(
        "tunnel",
        "choice",
        "How palaia is reachable from the internet.",
        choices=("tailscale", "cloudflared", "reverse_proxy"),
    )
    return settings


def update_settings() -> list[Setting]:
    """Settings › Updates: what ``PUT /api/update/channel`` changes
    (SPEC-501 amendment), through the same :class:`~palaia_hub.update_service.
    UpdateService` the dashboard uses."""

    async def read(context: CallContext) -> Any:
        status = await context.route(UPDATE_STATUS_READ.method, UPDATE_STATUS_READ.path)
        return status.get("update_channel") if isinstance(status, dict) else None

    async def write(context: CallContext, value: Any) -> Any:
        return await context.route(
            UPDATE_CHANNEL_ROUTE.method,
            UPDATE_CHANNEL_ROUTE.path,
            json_body={"update_channel": value},
        )

    return [
        Setting(
            key="update_channel",
            kind="choice",
            description=(
                "Which updates palaia offers: stable (releases only) or beta (test versions "
                "too). It only changes what the next check looks for; nothing is installed."
            ),
            where="Settings › Updates",
            read=read,
            write=write,
            route=UPDATE_CHANNEL_ROUTE,
            choices=("stable", "beta"),
            applies="at the next update check, no restart",
        )
    ]


def timezone_settings() -> list[Setting]:
    """The hub's time zone (issue #1365): what ``PUT /api/timezone`` changes."""

    async def read(context: CallContext) -> Any:
        status = await context.route(TIMEZONE_READ.method, TIMEZONE_READ.path)
        return status.get("timezone") if isinstance(status, dict) else None

    async def write(context: CallContext, value: Any) -> Any:
        return await context.route(
            TIMEZONE_ROUTE.method, TIMEZONE_ROUTE.path, json_body={"timezone": value}
        )

    return [
        Setting(
            key="timezone",
            kind="text",
            description=(
                "The time zone every schedule is read in, as a name such as Europe/Berlin: the "
                "palaia agents' (unless one has its own) and the time memories are tidied up. "
                "Without a value, the server's own time zone applies."
            ),
            where="Agents, next to a schedule",
            read=read,
            write=write,
            route=TIMEZONE_ROUTE,
            nullable=True,
        )
    ]


_NETWORK = "Settings › Network route"
_NETWORK_APPLIES = (
    "right away: palaia restarts the route gateway and the add-ons whose route changes"
)
#: Override keys for the hub and the AI tools; add-ons follow the pattern
#: ``network_route_addon_<key>`` (:func:`network_addon_setting`).
NETWORK_COMPONENT_KEYS: dict[str, str] = {
    "network_route_hub": "hub",
    "network_route_claude": "aitool:claude",
    "network_route_codex": "aitool:codex",
    "network_route_agy": "aitool:agy",
    "network_route_grok": "aitool:grok",
}
NETWORK_ADDON_PREFIX = "network_route_addon_"


async def network_read(context: CallContext) -> dict[str, Any]:
    current = await context.route(NETWORK_READ.method, NETWORK_READ.path)
    if not isinstance(current, dict):
        raise AdminToolError("palaia did not return its network route settings.")
    return current


def _network_body(current: dict[str, Any]) -> dict[str, Any]:
    overrides = {
        c["id"]: c["override"]
        for c in current.get("components") or []
        if isinstance(c, dict) and c.get("override") not in (None, "default")
    }
    return {
        "route": current.get("route", "direct"),
        "proxy_url": current.get("proxy_url"),
        "proxy_username": current.get("proxy_username"),
        "tailscale_exit_node": current.get("tailscale_exit_node"),
        "overrides": overrides,
        "revision": current.get("revision"),
    }


#: What each address field's stored credential is, for :func:`_network_field`.
_NETWORK_CREDENTIALS: dict[str, tuple[str, str]] = {
    "proxy_url": ("proxy_password_set", PROXY_PASSWORD_SECRET),
    "proxy_username": ("proxy_password_set", PROXY_PASSWORD_SECRET),
    "tailscale_exit_node": ("tailscale_auth_key_set", TAILSCALE_AUTH_KEY_SECRET),
}


def _network_revision(field: str) -> Callable[[CallContext], Awaitable[tuple[Any, str]]]:
    async def read(context: CallContext) -> tuple[Any, str]:
        current = await network_read(context)
        return current.get(field), str(current.get("revision"))

    return read


def _network_field(
    field: str,
) -> tuple[
    Callable[[CallContext], Awaitable[Any]],
    Callable[[CallContext, Any], Awaitable[Any]],
]:
    async def read(context: CallContext) -> Any:
        return (await network_read(context)).get(field)

    async def write(context: CallContext, value: Any) -> Any:
        current = await network_read(context)
        body = _network_body(current)
        body[field] = value
        try:
            return await context.route(NETWORK_ROUTE.method, NETWORK_ROUTE.path, json_body=body)
        except AdminToolError as exc:
            flag, secret = _NETWORK_CREDENTIALS.get(field, ("", ""))
            if not current.get(flag) or value == current.get(field):
                raise
            # A tool call holds one setting, so the decision is made with
            # the secret: a credential belongs to exactly one address.
            raise AdminToolError(
                f"{exc} With these tools: delete the secret {secret} (palaia_secret_delete), "
                f"set this again, then store the new one's under the same name "
                "(palaia_secret_set) if it needs one. Both take the revision "
                "palaia_settings_get and palaia_settings_set answer with."
            ) from exc

    return read, write


def _network_override(
    component: str,
) -> tuple[
    Callable[[CallContext], Awaitable[Any]],
    Callable[[CallContext, Any], Awaitable[Any]],
]:
    async def read(context: CallContext) -> Any:
        for row in (await network_read(context)).get("components") or []:
            if isinstance(row, dict) and row.get("id") == component:
                return row.get("override")
        raise AdminToolError(f"{component} is not a component on this palaia server.")

    async def write(context: CallContext, value: Any) -> Any:
        body = _network_body(await network_read(context))
        if value == "default":
            body["overrides"].pop(component, None)
        else:
            body["overrides"][component] = value
        return await context.route(NETWORK_ROUTE.method, NETWORK_ROUTE.path, json_body=body)

    return read, write


def _override_setting(key: str, component: str, label: str) -> Setting:
    read, write = _network_override(component)
    return Setting(
        key=key,
        kind="choice",
        description=(
            f"How {label} reaches the internet: default (the server-wide network_route), "
            "direct (this server's own connection), proxy (the proxy in network_proxy_url) "
            "or tailscale (the exit node in network_tailscale_exit_node)."
        ),
        where=_NETWORK,
        read=read,
        write=write,
        route=NETWORK_ROUTE,
        choices=("default", "direct", "proxy", "tailscale"),
        applies=_NETWORK_APPLIES,
    )


def network_addon_setting(key: str) -> Setting | None:
    """The override setting ``network_route_addon_<addon key>``, or ``None``."""
    if not key.startswith(NETWORK_ADDON_PREFIX):
        return None
    addon_key = key[len(NETWORK_ADDON_PREFIX) :]
    if not addon_key or not all(c.isdigit() or ("a" <= c <= "z") or c == "-" for c in addon_key):
        return None
    return _override_setting(key, f"addon:{addon_key}", f"the add-on {addon_key}")


async def network_addon_settings(context: CallContext) -> list[Setting]:
    """One override setting per installed add-on, from ``GET /api/network``."""
    out: list[Setting] = []
    for row in (await network_read(context)).get("components") or []:
        if isinstance(row, dict) and str(row.get("id", "")).startswith("addon:"):
            setting = network_addon_setting(NETWORK_ADDON_PREFIX + row["id"].split(":", 1)[1])
            if setting is not None:
                out.append(setting)
    return out


def network_settings() -> list[Setting]:
    """Settings › Network route: what ``PUT /api/network`` changes (SPEC-709).

    The proxy password and the Tailscale auth key are secrets, stored with
    ``palaia_secret_set`` under ``network-proxy-password`` and
    ``network-tailscale-auth-key``; no setting holds or returns them.
    """
    settings: list[Setting] = []

    def add(key: str, field: str, kind: Kind, description: str, **extra: Any) -> None:
        read, write = _network_field(field)
        settings.append(
            Setting(
                key=key,
                kind=kind,
                description=description,
                where=_NETWORK,
                read=read,
                write=write,
                route=NETWORK_ROUTE,
                applies=_NETWORK_APPLIES,
                read_revision=_network_revision(field),
                **extra,
            )
        )

    add(
        "network_route",
        "route",
        "choice",
        "How everything palaia runs reaches the internet, unless a component has its own "
        "choice: direct (this server's own connection), proxy (through network_proxy_url) or "
        "tailscale (through the exit node network_tailscale_exit_node of your tailnet). Used "
        "for company networks that require a proxy, services that refuse datacenter "
        "addresses, or a fixed, known egress address.",
        choices=("direct", "proxy", "tailscale"),
    )
    add(
        "network_proxy_url",
        "proxy_url",
        "text",
        "The proxy, as socks5://host:port or http://host:port, without user name or password. "
        "Its password is the secret network-proxy-password (palaia_secret_set), stored for "
        "exactly this address and user name: set these first. While one is stored, the address "
        "changes only after palaia_secret_delete.",
        nullable=True,
    )
    add(
        "network_proxy_username",
        "proxy_username",
        "text",
        "The proxy's user name, if it wants a sign-in. Like the address, it changes only "
        "after palaia_secret_delete while a password is stored.",
        nullable=True,
    )
    add(
        "network_tailscale_exit_node",
        "tailscale_exit_node",
        "text",
        "The exit node's name in your tailnet or its Tailscale IP address. The first sign-in "
        "needs an auth key in the secret network-tailscale-auth-key (palaia_secret_set), stored "
        "for exactly this exit node: set the node first. While a key is stored, the exit node "
        "changes only after palaia_secret_delete.",
        nullable=True,
    )
    labels = {
        "hub": "palaia itself (updates, marketplace, messengers, webhooks, agent targets)",
        "aitool:claude": "Claude Code on this server",
        "aitool:codex": "Codex on this server",
        "aitool:agy": "Antigravity on this server",
        "aitool:grok": "Grok Build on this server",
    }
    for key, component in NETWORK_COMPONENT_KEYS.items():
        settings.append(_override_setting(key, component, labels[component]))
    return settings


def settings_by_key(settings: Sequence[Setting]) -> dict[str, Setting]:
    by_key: dict[str, Setting] = {}
    for setting in settings:
        if setting.key in by_key:
            raise ValueError(f"setting {setting.key!r} is defined twice")
        by_key[setting.key] = setting
    return by_key


__all__ = [
    "MODE_ROUTE",
    "NETWORK_ADDON_PREFIX",
    "Setting",
    "mode_settings",
    "network_addon_setting",
    "timezone_settings",
    "network_addon_settings",
    "network_read",
    "network_settings",
    "settings_by_key",
]
