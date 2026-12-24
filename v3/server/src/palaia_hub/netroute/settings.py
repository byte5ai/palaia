"""The ``network:`` section of ``config.yaml`` (SPEC-709 "Settings").

The route credentials never live here: the proxy password and the Tailscale
auth key are secrets (:data:`~palaia_hub.netroute.common.ROUTE_SECRETS`).
"""

from __future__ import annotations

import ipaddress
import re
from urllib.parse import urlsplit

import yaml
from pydantic import BaseModel, ConfigDict, Field, field_validator, model_validator

from .common import RouteKind, component_id_ok

_HOST_NAME = re.compile(
    r"^(?=.{1,253}$)[A-Za-z0-9](?:[A-Za-z0-9-]{0,61}[A-Za-z0-9])?"
    r"(?:\.[A-Za-z0-9](?:[A-Za-z0-9-]{0,61}[A-Za-z0-9])?)*\.?$"
)
#: A proxy user name: printable, no colon (HTTP Basic and SOCKS5 both use it
#: as the separator or length-prefix it), at most 255 bytes (RFC 1929).
_USERNAME = re.compile(r"^[!-9;-~]{1,255}$")
#: An exit node: a Tailscale device name (MagicDNS label or full name) or a
#: Tailscale IPv4 address; an IPv6 address is checked by :func:`_exit_node_ip`.
_EXIT_NODE = re.compile(r"^[A-Za-z0-9][A-Za-z0-9.-]{0,252}$")
#: Which stored value of a route credential belongs to these settings: a
#: keyed hash of it, or :data:`NO_CREDENTIAL` and the hash of the one removed.
_CREDENTIAL_ID = re.compile(r"^-?[0-9a-f]{32}$")
#: Starts a credential id that means "none on purpose"; the removed value's
#: hash follows (alone in settings an rc24 test build wrote), so a value
#: stored later by an earlier version is not taken for the removed one.
NO_CREDENTIAL = "-"
#: The settings fields holding the ids (:mod:`.credential_ids` keeps them).
CREDENTIAL_ID_NAMES = ("proxy_password_id", "tailscale_auth_key_id")


def _exit_node_ip(value: str) -> str | None:
    """``value`` as an IPv6 address written by :mod:`ipaddress`, or ``None``
    when it is none (a scoped one is none: Tailscale addresses have no zone)."""
    try:
        ip = ipaddress.IPv6Address(value)
    except ValueError:
        return None
    return None if ip.scope_id else str(ip)


def normalize_proxy_url(value: str) -> str:
    """``value`` as stored: ``http://host:port`` or ``socks5://host:port``.

    Raises :class:`ValueError` with a plain reason (never the value: a user
    may have pasted a password into it).
    """
    text = value.strip()
    try:
        parts = urlsplit(text)
        port = parts.port
    except ValueError as exc:
        raise ValueError(
            "The proxy address is not valid. Enter it as socks5://host:port or http://host:port."
        ) from exc
    scheme = parts.scheme.lower()
    if scheme == "socks5h":
        scheme = "socks5"
    if scheme not in ("http", "socks5"):
        raise ValueError(
            "The proxy address must start with socks5:// or http://, for example "
            "socks5://proxy.example.net:1080."
        )
    if parts.username is not None or parts.password is not None or "@" in parts.netloc:
        raise ValueError(
            "The proxy address must not contain a user name or password; enter them in the "
            "proxy's user name and password fields instead."
        )
    if parts.path not in ("", "/") or parts.query or parts.fragment:
        raise ValueError("The proxy address is only socks5://host:port or http://host:port.")
    host = parts.hostname or ""
    if not host:
        raise ValueError("The proxy address needs a host name or IP address.")
    if port is None:
        raise ValueError("The proxy address needs a port, for example socks5://host:1080.")
    try:
        ip = ipaddress.ip_address(host)
    except ValueError:
        if not _HOST_NAME.match(host):
            raise ValueError("The proxy's host is not a valid name or IP address.") from None
        shown = host.lower().rstrip(".")
    else:
        shown = f"[{ip}]" if ip.version == 6 else str(ip)
    return f"{scheme}://{shown}:{port}"


def unusable_proxy_port(settings: NetworkSettings) -> str | None:
    """Why the proxy's port cannot work, or ``None``. ``urlsplit`` refuses a
    port above 65535 but takes 0, which the gateway does not (#1259).

    Checked when settings are saved, not when they are read: up to rc23
    port 0 could be saved, and a hub must still start with it (the route
    then stays down and says so).
    """
    if settings.proxy_url and urlsplit(settings.proxy_url).port == 0:
        return "The proxy's port must be between 1 and 65535."
    return None


class NetworkSettings(BaseModel):
    """The owner's route choice (SPEC-709)."""

    model_config = ConfigDict(extra="forbid")

    #: The server-wide route.
    route: RouteKind = "direct"
    proxy_url: str | None = None
    proxy_username: str | None = None
    tailscale_exit_node: str | None = None
    #: Per-component overrides; a component not listed uses :attr:`route`.
    overrides: dict[str, RouteKind] = Field(default_factory=dict)
    #: Which stored proxy password and auth key belong to these settings
    #: (SPEC-709 "Consistency", #1269): a keyed hash of the value, never the
    #: value. ``None``: none known, pinned to what is stored at start;
    #: :data:`NO_CREDENTIAL`: none on purpose. Set only by the network
    #: service, never by a request, and never written to ``config.yaml``
    #: (an earlier version would not start, #1271): :mod:`.credential_ids`
    #: keeps them. Accepted there only because rc24 test builds wrote them.
    proxy_password_id: str | None = None
    tailscale_auth_key_id: str | None = None

    @field_validator("proxy_url")
    @classmethod
    def _proxy_url(cls, value: str | None) -> str | None:
        if value is None or not value.strip():
            return None
        return normalize_proxy_url(value)

    @field_validator("proxy_username")
    @classmethod
    def _username(cls, value: str | None) -> str | None:
        if value is None or not value.strip():
            return None
        value = value.strip()
        if not _USERNAME.match(value) or len(value.encode("utf-8")) > 255:
            raise ValueError(
                "The proxy user name may not contain a colon, spaces or control characters "
                "and is at most 255 characters."
            )
        return value

    @field_validator("tailscale_exit_node")
    @classmethod
    def _exit_node(cls, value: str | None) -> str | None:
        if value is None or not value.strip():
            return None
        value = "".join(value.split())
        if ":" in value:
            ip = _exit_node_ip(value)
            if ip is not None:
                return ip
        elif _EXIT_NODE.match(value):
            return value
        raise ValueError(
            "The exit node is the device's name in your tailnet (such as home-router) or "
            "its Tailscale IP address."
        )

    @field_validator("proxy_password_id", "tailscale_auth_key_id")
    @classmethod
    def _credential_id(cls, value: str | None) -> str | None:
        if value is None or value == NO_CREDENTIAL or _CREDENTIAL_ID.match(value):
            return value
        raise ValueError("A route credential id is 32 hexadecimal characters.")

    @field_validator("overrides")
    @classmethod
    def _overrides(cls, value: dict[str, RouteKind]) -> dict[str, RouteKind]:
        for component in value:
            if not component_id_ok(component):
                raise ValueError(
                    f"{component!r} is not a component: use hub, addon:<key> or aitool:<tool>."
                )
        return dict(sorted(value.items()))

    @model_validator(mode="after")
    def _fields_for_routes_in_use(self) -> NetworkSettings:
        used = self.kinds_in_use()
        if "proxy" in used and not self.proxy_url:
            raise ValueError(
                "The proxy route is chosen, but the proxy address is empty. Enter it as "
                "socks5://host:port or http://host:port."
            )
        if "tailscale" in used and not self.tailscale_exit_node:
            raise ValueError(
                "The Tailscale route is chosen, but no exit node is set. Enter the exit node's "
                "name or Tailscale IP address."
            )
        return self

    def kind_for(self, component: str) -> RouteKind:
        return self.overrides.get(component, self.route)

    def kinds_in_use(self) -> set[RouteKind]:
        """Every route the server-wide choice or an override uses."""
        return {self.route, *self.overrides.values()}


def render_network_section(settings: NetworkSettings) -> str:
    """The ``network:`` section's body as ``config.yaml`` expects it (header
    excluded; :func:`~palaia_hub.modes.patch.replace_config_section` adds it)."""
    payload = settings.model_dump(mode="json", exclude_none=True, exclude=set(CREDENTIAL_ID_NAMES))
    if not payload.get("overrides"):
        payload.pop("overrides", None)
    dumped = yaml.safe_dump({"network": payload}, default_flow_style=False, sort_keys=False)
    _, _, body = dumped.partition("\n")
    if body and not body.endswith("\n"):
        body += "\n"
    return body or "  route: direct\n"


__all__ = [
    "CREDENTIAL_ID_NAMES",
    "NO_CREDENTIAL",
    "NetworkSettings",
    "normalize_proxy_url",
    "render_network_section",
    "unusable_proxy_port",
]
