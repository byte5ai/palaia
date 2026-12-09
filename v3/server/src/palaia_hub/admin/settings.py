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

from .guard import AdminCaller
from .tools import AdminToolError, CallContext, RouteRef

Kind = Literal["choice", "boolean", "text"]

MODE_ROUTE = RouteRef("POST", "/api/mode")
MODE_READ = RouteRef("GET", "/api/mode")
UPDATE_CHANNEL_ROUTE = RouteRef("PUT", "/api/update/channel")
UPDATE_STATUS_READ = RouteRef("GET", "/api/update/status")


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
    """Settings › About & updates: what ``PUT /api/update/channel`` changes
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
            where="Settings › About & updates",
            read=read,
            write=write,
            route=UPDATE_CHANNEL_ROUTE,
            choices=("stable", "beta"),
            applies="at the next update check, no restart",
        )
    ]


def settings_by_key(settings: Sequence[Setting]) -> dict[str, Setting]:
    by_key: dict[str, Setting] = {}
    for setting in settings:
        if setting.key in by_key:
            raise ValueError(f"setting {setting.key!r} is defined twice")
        by_key[setting.key] = setting
    return by_key


__all__ = ["MODE_ROUTE", "Setting", "mode_settings", "settings_by_key"]
