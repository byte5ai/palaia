"""The route gateway (SPEC-709 "Route gateway"): ``palaia route-gateway``.

An HTTP proxy on TCP 3128 in its own container (``palaia-route``). Every
component on a ``proxy`` or ``tailscale`` route sends its traffic here with
its own credential; the gateway hands it on to the owner's upstream proxy or
to the exit node of the owner's tailnet, and nowhere else:

- ``CONNECT host:port`` and absolute-form plain-HTTP requests, each with
  ``Proxy-Authorization: Basic``. The user name names the component
  (``hub``, ``addon-<key>``, ``aitool-<tool>``, optionally ``.<tag>``), the
  password is derived from the configuration's key and bound to the route
  this configuration gives the component
  (:func:`~palaia_hub.netroute.common.gateway_password`,
  :func:`~palaia_hub.netroute.common.route_binding`): a credential minted
  for another route of that component, earlier or later, is refused. The
  component's route comes from ``routes`` or ``default``; a component on
  ``direct`` is refused, the gateway never carries direct traffic.
- Upstreams: an HTTP proxy (CONNECT; plain HTTP in absolute form), a SOCKS5
  proxy (RFC 1928 with the domain-name address type, so the proxy resolves
  names; RFC 1929 user name and password when set), or tailscaled's SOCKS5
  server for an exit node (:mod:`.tailscale_node`). The owner's proxy
  password never leaves this process. If the route is down, the request fails
  with 502 and a plain reason; nothing falls back to direct.
- Local and tailnet destinations (SPEC-709 "Local and tailnet") are never
  sent through the route. An add-on, whose only way out is this gateway,
  reaches them directly from here; the hub and the AI tools reach them on
  their own, so for them the gateway refuses (otherwise a name that resolves
  differently here would get around the hub's own checks). Loopback, the
  unspecified and multicast addresses and every network the gateway itself
  is attached to are refused for everyone, so no component reaches another
  add-on or the hub through it.
- ``GET /status`` and ``POST /probe`` (origin-form, ``Authorization: Bearer
  <status token>``): the state of each route, the egress address an address
  service sees through it, and per user name the connection count and the
  last error. Probes run at start, every 5 minutes and on ``POST /probe``.

No text the gateway logs or reports holds a credential, and the logs name a
destination only as host and port. Header size, the number of connections
and idle time are bounded, so one client cannot exhaust it.

Python standard library only: it runs from the supervisor's image without
anything the hub needs.
"""

from __future__ import annotations

import asyncio
import base64
import binascii
import contextlib
import hmac
import ipaddress
import json
import logging
import os
import re
import signal
import socket
import ssl
import struct
import sys
import tempfile
import time
from collections import OrderedDict
from collections.abc import Awaitable, Callable, Mapping
from dataclasses import dataclass, field
from datetime import UTC, datetime
from pathlib import Path
from typing import Any, Literal
from urllib.parse import urlsplit

from .common import (
    ADDRESS_SERVICE_URL,
    GATEWAY_CONFIG_ENV,
    GATEWAY_CONFIG_VERSION,
    GATEWAY_CONTAINER,
    GATEWAY_PORT,
    ROUTE_KINDS,
    RouteKind,
    component_of_user,
    gateway_password,
    is_local_address,
    is_local_name,
    route_binding,
    status_token,
)
from .tailscale_node import (
    TAILSCALE_SOCKS_HOST,
    TAILSCALE_SOCKS_PORT,
    TailscaleError,
    TailscaleNode,
    TailscaleSettings,
)

log = logging.getLogger("palaia.route")

#: Limits that keep one client from exhausting the gateway.
MAX_HEADER_BYTES = 16 * 1024
MAX_HEADER_LINES = 100
MAX_CONNECTIONS = 512
HEADER_TIMEOUT = 15.0
IDLE_TIMEOUT = 300.0
#: Connecting to an upstream or a destination, and each handshake step.
CONNECT_TIMEOUT = 15.0
#: Looking up a destination name here (only to tell local from public).
RESOLVE_TIMEOUT = 2.0
#: The address-service request of a probe, as a whole.
PROBE_TIMEOUT = 20.0
PROBE_INTERVAL = 300.0
#: How often the exit node's health is checked (it decides whether anything
#: passes to tailscaled).
TAILSCALE_CHECK_UP = 30.0
TAILSCALE_CHECK_DOWN = 5.0
#: The per-user-name counters keep the most recently used names.
MAX_USERS = 500

_HOSTNAME = re.compile(r"^[a-z0-9]([a-z0-9-]{0,61}[a-z0-9])?$", re.IGNORECASE)
_EXIT_NODE = re.compile(r"^[A-Za-z0-9][A-Za-z0-9._:-]{0,252}$")
_DEST_NAME = re.compile(r"^[A-Za-z0-9_]([A-Za-z0-9_.-]{0,252})$")
_TOKEN = re.compile(r"^[!#$%&'*+.^_`|~0-9A-Za-z-]+$")
_KEY = re.compile(r"^[0-9a-f]{64}$")
_HOP_BY_HOP = frozenset(
    {
        "connection",
        "keep-alive",
        "proxy-connection",
        "proxy-authorization",
        "proxy-authenticate",
        "te",
        "trailer",
        "upgrade",
        "host",
    }
)
_THIS_NETWORK = ipaddress.ip_network("0.0.0.0/8")
_BROADCAST = ipaddress.ip_address("255.255.255.255")

IPAddress = ipaddress.IPv4Address | ipaddress.IPv6Address
IPNetwork = ipaddress.IPv4Network | ipaddress.IPv6Network


# ------------------------------------------------------------ configuration


class ConfigError(ValueError):
    """``PALAIA_ROUTE_CONFIG`` is unusable; the message names what (never a
    secret)."""


@dataclass(frozen=True)
class ProxySettings:
    """The owner's upstream proxy."""

    scheme: Literal["http", "socks5"]
    host: str
    port: int
    username: str | None = None
    password: str | None = field(default=None, repr=False)

    @property
    def label(self) -> str:
        shown = f"[{self.host}]" if ":" in self.host else self.host
        return f"proxy {self.scheme}://{shown}:{self.port}"


@dataclass(frozen=True)
class GatewayConfig:
    key: str = field(repr=False)
    proxy: ProxySettings | None
    tailscale: TailscaleSettings | None
    default: RouteKind
    routes: Mapping[str, RouteKind]
    #: Per route kind, what a component's credential on it is bound to
    #: (:func:`~palaia_hub.netroute.common.route_binding`).
    bindings: Mapping[str, str] = field(default_factory=dict, repr=False)

    def route_of(self, component: str) -> RouteKind:
        return self.routes.get(component, self.default)

    def password_for(self, username: str) -> str | None:
        """The password ``username`` needs here: bound to the route this
        configuration gives its component. ``None`` for an unknown name."""
        component = component_of_user(username)
        if component is None:
            return None
        binding = self.bindings.get(self.route_of(component))
        if binding is None:
            return None
        return gateway_password(self.key, username, binding)

    @property
    def kinds_in_use(self) -> list[RouteKind]:
        used = {self.default, *self.routes.values()}
        return [k for k in ("proxy", "tailscale") if k in used]


def _shown(value: object) -> str:
    """A config value for an error message: short, printable."""
    text = repr(value)
    return text if len(text) <= 60 else text[:57] + "…"


def _plain_text(value: object, what: str, *, required: bool = False) -> str | None:
    if value is None or value == "":
        if required:
            raise ConfigError(f"{what} is missing")
        return None
    if not isinstance(value, str):
        raise ConfigError(f"{what} must be a string")
    if any(ord(c) < 0x20 or ord(c) == 0x7F for c in value):
        raise ConfigError(f"{what} contains a control character")
    return value


def _only_keys(data: Mapping[str, Any], allowed: set[str], where: str) -> None:
    extra = sorted(set(data) - allowed)
    if extra:
        raise ConfigError(f"{where} has unknown fields: {', '.join(map(_shown, extra))}")


def parse_proxy_url(url: str) -> tuple[Literal["http", "socks5"], str, int]:
    """``http://host:port`` or ``socks5://host:port`` (``socks5h`` accepted)."""
    try:
        parts = urlsplit(url.strip())
        port = parts.port
    except ValueError:
        raise ConfigError("proxy url is not an address such as socks5://host:1080") from None
    scheme = parts.scheme.lower()
    if scheme not in ("http", "socks5", "socks5h"):
        raise ConfigError("proxy url must start with http:// or socks5://")
    if "@" in parts.netloc:
        # Never echo the address: it would hold the credentials.
        raise ConfigError(
            "proxy url contains a user name or password; they belong in username and password"
        )
    if parts.path not in ("", "/") or parts.query or parts.fragment:
        raise ConfigError("proxy url must be only scheme, host and port")
    host = parts.hostname or ""
    if not host:
        raise ConfigError("proxy url names no host")
    if port is None or port == 0:
        raise ConfigError("proxy url names no port")
    return ("http" if scheme == "http" else "socks5"), host, port


def _parse_proxy(data: object) -> ProxySettings | None:
    if data is None:
        return None
    if not isinstance(data, dict):
        raise ConfigError("proxy must be an object or null")
    _only_keys(data, {"url", "username", "password"}, "proxy")
    url = _plain_text(data.get("url"), "proxy url", required=True)
    assert url is not None
    scheme, host, port = parse_proxy_url(url)
    username = _plain_text(data.get("username"), "proxy username")
    password = _plain_text(data.get("password"), "proxy password")
    if password and not username:
        raise ConfigError("proxy password is set but username is empty; set both, or neither")
    if scheme == "socks5" and (
        len((username or "").encode()) > 255 or len((password or "").encode()) > 255
    ):
        raise ConfigError("a SOCKS5 user name and password are at most 255 bytes each")
    if scheme == "http" and username and ":" in username:
        raise ConfigError('an HTTP proxy user name cannot contain ":"')
    return ProxySettings(scheme, host, port, username, password)


def _parse_tailscale(data: object) -> TailscaleSettings | None:
    if data is None:
        return None
    if not isinstance(data, dict):
        raise ConfigError("tailscale must be an object or null")
    _only_keys(data, {"exit_node", "auth_key", "hostname"}, "tailscale")
    exit_node = _plain_text(data.get("exit_node"), "tailscale exit_node", required=True)
    assert exit_node is not None
    exit_node = exit_node.strip()
    if not _EXIT_NODE.match(exit_node):
        raise ConfigError(
            "tailscale exit_node must be the exit node's name or Tailscale IP address"
        )
    auth_key = _plain_text(data.get("auth_key"), "tailscale auth_key")
    if auth_key is not None and (auth_key != auth_key.strip() or " " in auth_key):
        raise ConfigError("tailscale auth_key contains spaces")
    hostname = _plain_text(data.get("hostname"), "tailscale hostname") or GATEWAY_CONTAINER
    if not _HOSTNAME.match(hostname):
        raise ConfigError("tailscale hostname must be letters, digits and dashes (at most 63)")
    return TailscaleSettings(exit_node=exit_node, auth_key=auth_key, hostname=hostname)


def parse_config(text: str) -> GatewayConfig:
    """Read and check ``PALAIA_ROUTE_CONFIG`` (SPEC-709). Raises
    :class:`ConfigError` with a plain message that never holds a secret."""
    try:
        data = json.loads(text)
    except ValueError:
        raise ConfigError(f"{GATEWAY_CONFIG_ENV} is not valid JSON") from None
    if not isinstance(data, dict):
        raise ConfigError(f"{GATEWAY_CONFIG_ENV} is not a JSON object")
    _only_keys(data, {"version", "key", "proxy", "tailscale", "default", "routes"}, "the config")
    if data.get("version") != GATEWAY_CONFIG_VERSION:
        raise ConfigError(f"version must be {GATEWAY_CONFIG_VERSION}")
    key = data.get("key")
    if not isinstance(key, str) or not _KEY.match(key):
        raise ConfigError("key must be 64 lowercase hexadecimal characters")
    default = data.get("default", "direct")
    if default not in ROUTE_KINDS:
        raise ConfigError("default must be 'direct', 'proxy' or 'tailscale'")
    raw_routes = data.get("routes", {})
    if not isinstance(raw_routes, dict):
        raise ConfigError("routes must be an object")
    routes: dict[str, RouteKind] = {}
    for component, kind in raw_routes.items():
        if not isinstance(component, str) or component_of_user(component) != component:
            raise ConfigError(
                f"routes: {_shown(component)} is not a component "
                "(hub, addon-<key> or aitool-<tool>)"
            )
        if kind not in ROUTE_KINDS:
            raise ConfigError(f"routes: {component} must be 'direct', 'proxy' or 'tailscale'")
        routes[component] = kind
    config = GatewayConfig(
        key=key,
        proxy=_parse_proxy(data.get("proxy")),
        tailscale=_parse_tailscale(data.get("tailscale")),
        default=default,
        routes=routes,
        bindings={kind: route_binding(data, kind) for kind in ROUTE_KINDS},
    )
    if not config.kinds_in_use:
        raise ConfigError("no component is on the proxy or tailscale route")
    if "proxy" in config.kinds_in_use and config.proxy is None:
        raise ConfigError("a component uses the proxy route, but proxy is null")
    if "tailscale" in config.kinds_in_use and config.tailscale is None:
        raise ConfigError("a component uses the tailscale route, but tailscale is null")
    return config


# ------------------------------------------------------- the gateway's networks


def read_own_networks(
    route_path: str = "/proc/net/route", inet6_path: str = "/proc/net/if_inet6"
) -> list[IPNetwork] | None:
    """The networks this container is attached to, or ``None`` if unknown.

    IPv4: the directly connected routes of ``/proc/net/route`` (no gateway
    flag, not the default route). IPv6: each address of ``/proc/net/if_inet6``
    with its prefix length. Loopback is left out (refused on its own).
    """
    nets: list[IPNetwork] = []
    try:
        with open(route_path, encoding="ascii") as handle:
            lines = handle.read().splitlines()[1:]
    except OSError:
        return None
    for line in lines:
        cols = line.split()
        if len(cols) < 8 or cols[0] == "lo":
            continue
        try:
            dest, flags, mask = int(cols[1], 16), int(cols[3], 16), int(cols[7], 16)
        except ValueError:
            continue
        if not flags & 0x1 or flags & 0x2 or mask == 0:
            continue
        address = socket.inet_ntoa(struct.pack("<I", dest))
        netmask = socket.inet_ntoa(struct.pack("<I", mask))
        nets.append(ipaddress.ip_network(f"{address}/{netmask}", strict=False))
    try:
        with open(inet6_path, encoding="ascii") as handle:
            lines6 = handle.read().splitlines()
    except FileNotFoundError:
        lines6 = []  # a kernel without IPv6
    except OSError:
        return None
    for line in lines6:
        cols = line.split()
        if len(cols) < 6 or cols[5] == "lo":
            continue
        try:
            raw = bytes.fromhex(cols[0])
            plen = int(cols[2], 16)
            address6 = ipaddress.IPv6Address(raw)
        except ValueError:
            continue
        nets.append(ipaddress.ip_network(f"{address6}/{plen}", strict=False))
    return nets


# ----------------------------------------------------------------- errors


class Refused(Exception):
    """The request is not allowed (403); the message says why."""


class RouteError(Exception):
    """The route itself failed (502); marks the route unreachable."""


class RouteNotReady(Exception):
    """The route is known to be down; nothing was tried (502)."""


class TargetError(Exception):
    """The route works, but the destination cannot be reached through it (502)."""


def _os_reason(exc: BaseException) -> str:
    if isinstance(exc, TimeoutError):
        return "no answer in time"
    if isinstance(exc, OSError) and exc.errno:
        return os.strerror(exc.errno).lower()
    if isinstance(exc, asyncio.IncompleteReadError):
        return "the connection was closed"
    return type(exc).__name__


def _now() -> str:
    return datetime.now(UTC).isoformat(timespec="seconds")


# ------------------------------------------------------------- route state


@dataclass
class RouteState:
    target: str
    state: Literal["starting", "reachable", "unreachable"] = "starting"
    detail: str = "checking the route"
    address: str | None = None
    checked_at: str | None = None
    last_ok_at: str | None = None
    last_error_at: str | None = None

    def as_json(self) -> dict[str, Any]:
        return {
            "state": self.state,
            "target": self.target,
            "detail": self.detail,
            "address": self.address,
            "checked_at": self.checked_at,
            "last_ok_at": self.last_ok_at,
            "last_error_at": self.last_error_at,
        }


@dataclass
class _UserStats:
    connections: int = 0
    last_at: str | None = None
    last_error: str | None = None


# --------------------------------------------------------------- requests


@dataclass
class _Request:
    method: str
    target: str
    version: str
    headers: list[tuple[str, str]]

    def header(self, name: str) -> str | None:
        values = [v for n, v in self.headers if n == name]
        return values[0] if values else None

    def all(self, name: str) -> list[str]:
        return [v for n, v in self.headers if n == name]


class _BadRequest(Exception):
    def __init__(self, status: int, reason: str) -> None:
        super().__init__(reason)
        self.status = status


_REASONS = {
    200: "OK",
    400: "Bad Request",
    401: "Unauthorized",
    403: "Forbidden",
    404: "Not Found",
    405: "Method Not Allowed",
    407: "Proxy Authentication Required",
    408: "Request Timeout",
    413: "Content Too Large",
    431: "Request Header Fields Too Large",
    501: "Not Implemented",
    502: "Bad Gateway",
    503: "Service Unavailable",
}


def _parse_head(raw: bytes) -> _Request:
    try:
        text = raw.decode("latin-1")
    except UnicodeDecodeError:  # pragma: no cover - latin-1 decodes everything
        raise _BadRequest(400, "the request is not readable") from None
    lines = text[:-4].split("\r\n") if text.endswith("\r\n\r\n") else text.split("\r\n")
    if len(lines) > MAX_HEADER_LINES + 1:
        raise _BadRequest(431, "too many header lines")
    if any(ch in line for line in lines for ch in "\r\n\x00"):
        # A bare line feed, carriage return or NUL inside a line could be
        # read differently by the upstream (request smuggling).
        raise _BadRequest(400, "a header line contains a control character")
    parts = lines[0].split(" ")
    if len(parts) != 3 or not parts[2].startswith("HTTP/1."):
        raise _BadRequest(400, "this is an HTTP proxy; the request line is not HTTP/1.x")
    method, target, version = parts
    if not _TOKEN.match(method) or not target:
        raise _BadRequest(400, "the request line is malformed")
    headers: list[tuple[str, str]] = []
    for line in lines[1:]:
        if not line or line[0] in " \t":
            raise _BadRequest(400, "folded or empty header lines are not accepted")
        name, sep, value = line.partition(":")
        if not sep or not _TOKEN.match(name):
            raise _BadRequest(400, "a header line is malformed")
        headers.append((name.lower(), value.strip(" \t")))
    return _Request(method, target, version, headers)


def _parse_authority(authority: str) -> tuple[str, int]:
    """``host:port`` or ``[v6]:port`` → (host, port); raises :class:`_BadRequest`."""
    if authority.startswith("["):
        end = authority.find("]")
        host, rest = authority[1:end], authority[end + 1 :]
        if end < 0 or not rest.startswith(":"):
            raise _BadRequest(400, "the destination is not host:port")
        port_text = rest[1:]
    else:
        host, sep, port_text = authority.rpartition(":")
        if not sep:
            raise _BadRequest(400, "the destination is not host:port")
    if not port_text.isdigit() or not 0 < int(port_text) < 65536:
        raise _BadRequest(400, "the destination's port is not a port number")
    _check_host(host)
    return host, int(port_text)


def _check_host(host: str) -> None:
    if _ip_literal(host) is None and not _DEST_NAME.match(host):
        raise _BadRequest(400, "the destination is not a host name or IP address")


def _ip_literal(host: str) -> IPAddress | None:
    try:
        ip = ipaddress.ip_address(host.strip("[]").split("%", 1)[0])
    except ValueError:
        return None
    if isinstance(ip, ipaddress.IPv6Address) and ip.ipv4_mapped is not None:
        return ip.ipv4_mapped
    return ip


def _authority(host: str, port: int) -> str:
    return f"[{host}]:{port}" if ":" in host else f"{host}:{port}"


@dataclass(frozen=True)
class _Direct:
    """Connect to these addresses directly (a local destination of an add-on)."""

    addresses: list[str]


Resolver = Callable[[str], Awaitable[list[str]]]
Dialer = Callable[[str, int], Awaitable[tuple[asyncio.StreamReader, asyncio.StreamWriter]]]


async def resolve_name(host: str) -> list[str]:
    """The default :data:`Resolver`: the addresses ``host`` resolves to here."""
    loop = asyncio.get_running_loop()
    infos = await asyncio.wait_for(
        loop.getaddrinfo(host, None, type=socket.SOCK_STREAM), RESOLVE_TIMEOUT
    )
    seen: list[str] = []
    for info in infos:
        address = str(info[4][0])
        if address not in seen:
            seen.append(address)
    return seen


async def dial(host: str, port: int) -> tuple[asyncio.StreamReader, asyncio.StreamWriter]:
    """The default :data:`Dialer` (also used for the upstreams)."""
    return await asyncio.wait_for(
        asyncio.open_connection(host, port, limit=MAX_HEADER_BYTES * 4), CONNECT_TIMEOUT
    )


_SOCKS_REPLIES = {
    1: "general failure",
    2: "not allowed by the proxy",
    3: "network unreachable",
    4: "host unreachable",
    5: "connection refused",
    6: "TTL expired",
    7: "command not supported",
    8: "address type not supported",
}


# ---------------------------------------------------------------- gateway


class RouteGateway:
    """The gateway's server, its routes' state and its probes."""

    def __init__(
        self,
        config: GatewayConfig,
        *,
        host: str = "0.0.0.0",
        port: int = GATEWAY_PORT,
        address_service_url: str = ADDRESS_SERVICE_URL,
        ssl_context: ssl.SSLContext | None = None,
        resolver: Resolver = resolve_name,
        direct_dialer: Dialer = dial,
        upstream_dialer: Dialer = dial,
        own_networks: Callable[[], list[IPNetwork] | None] = read_own_networks,
        tailscale: TailscaleNode | None = None,
        tailscale_socks: tuple[str, int] = (TAILSCALE_SOCKS_HOST, TAILSCALE_SOCKS_PORT),
        probe_interval: float = PROBE_INTERVAL,
        idle_timeout: float = IDLE_TIMEOUT,
        max_connections: int = MAX_CONNECTIONS,
    ) -> None:
        self.config = config
        self._host = host
        self._port = port
        self._address_url = address_service_url
        self._ssl = ssl_context
        self._resolve = resolver
        self._dial_direct = direct_dialer
        self._dial_upstream = upstream_dialer
        self._own_networks = own_networks
        self._tailscale = tailscale
        self._tailscale_socks = tailscale_socks
        self._probe_interval = probe_interval
        self._idle = idle_timeout
        self._max_connections = max_connections
        self._token = status_token(config.key)
        self._server: asyncio.Server | None = None
        self._tasks: list[asyncio.Task[None]] = []
        self._probe_lock = asyncio.Lock()
        self._check_now = asyncio.Event()
        self._probed_at: dict[RouteKind, float] = {}
        self._active = 0
        #: The tasks serving open connections (cancelled on close).
        self._handlers: set[asyncio.Task[Any]] = set()
        self.started_at = _now()
        self.routes: dict[RouteKind, RouteState] = {}
        if "proxy" in config.kinds_in_use and config.proxy is not None:
            self.routes["proxy"] = RouteState(target=config.proxy.label)
        if "tailscale" in config.kinds_in_use and config.tailscale is not None:
            self.routes["tailscale"] = RouteState(target=config.tailscale.label)
        self.users: OrderedDict[str, _UserStats] = OrderedDict()
        if config.proxy is not None and config.proxy.username:
            raw = f"{config.proxy.username}:{config.proxy.password or ''}".encode()
            self._proxy_auth: str | None = "Basic " + base64.b64encode(raw).decode("ascii")
        else:
            self._proxy_auth = None

    # ------------------------------------------------------------ lifecycle

    @property
    def port(self) -> int:
        """The bound port (useful with port 0 in tests)."""
        assert self._server is not None
        return int(self._server.sockets[0].getsockname()[1])

    async def start(self) -> None:
        """Listen, then start the probes (and the exit node's health checks)."""
        if self._tailscale is not None:
            self._tailscale.on_selected = self._check_now.set
        self._server = await asyncio.start_server(
            self._handle, self._host, self._port, limit=MAX_HEADER_BYTES
        )
        log.info(
            "route gateway listening on %s:%d (%s)",
            self._host,
            self.port,
            ", ".join(state.target for state in self.routes.values()),
        )
        self._tasks.append(asyncio.create_task(self._probe_loop(), name="route-probes"))
        if "tailscale" in self.routes and self._tailscale is not None:
            self._tasks.append(asyncio.create_task(self._tailscale_loop(), name="exit-node-check"))

    async def close(self) -> None:
        for task in self._tasks:
            task.cancel()
        await asyncio.gather(*self._tasks, return_exceptions=True)
        self._tasks.clear()
        if self._server is not None:
            self._server.close()
            # Open tunnels end now, not when their clients go idle.
            for handler in list(self._handlers):
                handler.cancel()
            await asyncio.gather(*self._handlers, return_exceptions=True)
            await self._server.wait_closed()

    # --------------------------------------------------------- route state

    def _set_route(self, kind: RouteKind, ok: bool, detail: str, *, checked: bool = True) -> None:
        state = self.routes.get(kind)
        if state is None:
            return
        now = _now()
        if checked:
            state.checked_at = now
        if ok:
            state.last_ok_at = now
        else:
            state.last_error_at = now
        new: Literal["reachable", "unreachable"] = "reachable" if ok else "unreachable"
        if state.state != new or state.detail != detail:
            if ok:
                log.info("route %s: reachable (%s)", kind, state.target)
            else:
                log.warning("route %s: unreachable: %s", kind, detail)
        state.state = new
        state.detail = detail

    def status(self) -> dict[str, Any]:
        return {
            "version": 1,
            "started_at": self.started_at,
            "routes": {kind: state.as_json() for kind, state in self.routes.items()},
            "users": {
                name: {
                    "connections": stats.connections,
                    "last_at": stats.last_at,
                    "last_error": stats.last_error,
                }
                for name, stats in self.users.items()
            },
        }

    def _count(self, username: str, error: str | None) -> None:
        stats = self.users.pop(username, None) or _UserStats()
        stats.connections += 1
        stats.last_at = _now()
        stats.last_error = error
        self.users[username] = stats
        while len(self.users) > MAX_USERS:
            self.users.popitem(last=False)

    # --------------------------------------------------------------- probes

    async def _probe_loop(self) -> None:
        while True:
            await self.probe()
            await asyncio.sleep(self._probe_interval)

    async def _tailscale_loop(self) -> None:
        assert self._tailscale is not None
        while True:
            was_ok = self.routes["tailscale"].state == "reachable"
            ok, detail = await self._tailscale.check()
            self._set_route("tailscale", ok, detail)
            if ok and not was_ok and time.monotonic() - self._probed_at.get("tailscale", -1e9) > 60:
                # Back (or up for the first time): learn the egress address,
                # at most once a minute should the address service fail.
                await self.probe(["tailscale"])
            self._check_now.clear()
            with contextlib.suppress(TimeoutError):
                await asyncio.wait_for(
                    self._check_now.wait(), TAILSCALE_CHECK_UP if ok else TAILSCALE_CHECK_DOWN
                )

    async def probe(self, kinds: list[RouteKind] | None = None) -> None:
        """Fetch the address service through each route (or ``kinds``)."""
        async with self._probe_lock:
            for kind in kinds or list(self.routes):
                await self._probe_one(kind)

    async def _probe_one(self, kind: RouteKind) -> None:
        self._probed_at[kind] = time.monotonic()
        if kind == "tailscale" and self._tailscale is not None:
            ok, detail = await self._tailscale.check()
            if not ok:
                self._set_route(kind, False, detail)
                return
            self._set_route(kind, True, detail)
        try:
            address = await asyncio.wait_for(self._fetch_address(kind), PROBE_TIMEOUT)
        except (RouteError, RouteNotReady) as exc:
            self._set_route(kind, False, str(exc))
            return
        except TargetError as exc:
            self._set_route(kind, False, f"the address service is not reachable: {exc}")
            return
        except TimeoutError:
            self._set_route(kind, False, "the address service did not answer in time")
            return
        except (OSError, ssl.SSLError, ValueError, asyncio.IncompleteReadError) as exc:
            self._set_route(kind, False, f"the address service failed ({_os_reason(exc)})")
            return
        self.routes[kind].address = address
        self._set_route(kind, True, "working")

    async def _fetch_address(self, kind: RouteKind) -> str:
        parts = urlsplit(self._address_url)
        host = parts.hostname or ""
        tls = parts.scheme == "https"
        port = parts.port or (443 if tls else 80)
        path = (parts.path or "/") + (f"?{parts.query}" if parts.query else "")
        reader, writer = await self._open_upstream(kind, host, port)
        try:
            if tls:
                await writer.start_tls(
                    self._ssl or ssl.create_default_context(), server_hostname=host
                )
            writer.write(
                f"GET {path} HTTP/1.1\r\nHost: {_authority(host, port) if parts.port else host}"
                "\r\nUser-Agent: palaia-route\r\nAccept: text/plain\r\nConnection: close"
                "\r\n\r\n".encode("ascii")
            )
            await writer.drain()
            raw = await reader.read(65536)
            while len(raw) < 65536:
                more = await reader.read(65536 - len(raw))
                if not more:
                    break
                raw += more
        finally:
            writer.close()
        head, _, body = raw.partition(b"\r\n\r\n")
        status = head.split(b"\r\n", 1)[0].split()
        if len(status) < 2 or status[1] != b"200":
            code = status[1].decode("ascii", "replace") if len(status) > 1 else "no answer"
            raise TargetError(f"the address service answered HTTP {code}")
        match = re.search(rb"^ip=([0-9A-Fa-f:.]+)\r?$", body, re.MULTILINE)
        if not match:
            raise TargetError("the address service named no address")
        return str(ipaddress.ip_address(match.group(1).decode("ascii")))

    # ------------------------------------------------------------- serving

    async def _handle(self, reader: asyncio.StreamReader, writer: asyncio.StreamWriter) -> None:
        if self._active >= self._max_connections:
            await self._reply(writer, 503, "the gateway has too many connections; try again")
            # Half-close and drop what the client still sends for a moment,
            # so it reads the answer instead of a connection reset.
            with contextlib.suppress(OSError, RuntimeError, TimeoutError):
                writer.write_eof()
                await asyncio.wait_for(reader.read(MAX_HEADER_BYTES), 1.0)
            writer.close()
            return
        self._active += 1
        task = asyncio.current_task()
        if task is not None:
            self._handlers.add(task)
        try:
            await self._serve(reader, writer)
        except (OSError, asyncio.IncompleteReadError):
            pass
        except Exception:  # pragma: no cover - a bug; keep serving others
            log.exception("a request failed unexpectedly")
        finally:
            self._active -= 1
            if task is not None:
                self._handlers.discard(task)
            writer.close()
            with contextlib.suppress(OSError):
                await writer.wait_closed()

    async def _serve(self, reader: asyncio.StreamReader, writer: asyncio.StreamWriter) -> None:
        try:
            raw = await asyncio.wait_for(reader.readuntil(b"\r\n\r\n"), HEADER_TIMEOUT)
            request = _parse_head(raw)
        except asyncio.IncompleteReadError:
            return
        except asyncio.LimitOverrunError:
            await self._reply(writer, 431, "the request header is too large")
            return
        except TimeoutError:
            await self._reply(writer, 408, "the request header did not arrive in time")
            return
        except _BadRequest as exc:
            await self._reply(writer, exc.status, str(exc))
            return
        if request.method == "CONNECT":
            await self._connect(request, reader, writer)
        elif request.target.startswith("/"):
            await self._local_api(request, reader, writer)
        elif request.target[:7].lower() == "http://":
            await self._forward(request, reader, writer)
        else:
            await self._reply(
                writer, 400, "send https through CONNECT and plain http in absolute form"
            )

    async def _reply(
        self,
        writer: asyncio.StreamWriter,
        status: int,
        text: str,
        *,
        extra: tuple[tuple[str, str], ...] = (),
        content_type: str = "text/plain; charset=utf-8",
    ) -> None:
        body = (text if text.endswith("\n") else text + "\n").encode("utf-8")
        head = [f"HTTP/1.1 {status} {_REASONS.get(status, 'Error')}"]
        head += [f"{name}: {value}" for name, value in extra]
        head += [
            f"Content-Type: {content_type}",
            f"Content-Length: {len(body)}",
            "Cache-Control: no-store",
            "Connection: close",
        ]
        writer.write(("\r\n".join(head) + "\r\n\r\n").encode("latin-1") + body)
        with contextlib.suppress(OSError):
            await writer.drain()

    # -------------------------------------------------------- authentication

    def _authenticate(self, request: _Request) -> str | None:
        """The user name of a valid ``Proxy-Authorization``, else ``None``."""
        value = request.header("proxy-authorization")
        if not value:
            return None
        scheme, _, encoded = value.partition(" ")
        if scheme.lower() != "basic":
            return None
        try:
            decoded = base64.b64decode(encoded.strip(), validate=True).decode("utf-8")
        except (binascii.Error, UnicodeDecodeError):
            return None
        username, sep, password = decoded.partition(":")
        if not sep or component_of_user(username) is None:
            log.info("refused a proxy request: unknown user name")
            return None
        expected = self.config.password_for(username)
        if expected is None or not hmac.compare_digest(password.encode(), expected.encode()):
            log.info("refused a proxy request from %s: wrong password", username)
            return None
        return username

    async def _refuse_auth(self, writer: asyncio.StreamWriter) -> None:
        await self._reply(
            writer,
            407,
            "the gateway wants this component's user name and password",
            extra=(("Proxy-Authenticate", 'Basic realm="palaia-route"'),),
        )

    # ---------------------------------------------------------- destinations

    def _check_allowed(self, addresses: list[IPAddress]) -> None:
        """Refuse loopback, unspecified, multicast and the gateway's own networks."""
        own: list[IPNetwork] | None = None
        own_read = False
        for ip in addresses:
            if ip.is_loopback:
                raise Refused("loopback addresses are refused")
            if ip.is_unspecified or ip in _THIS_NETWORK:
                raise Refused("the unspecified address is refused")
            if ip.is_multicast or ip == _BROADCAST:
                raise Refused("multicast and broadcast addresses are refused")
            if not own_read:
                own, own_read = self._own_networks(), True
            if own is None:
                if is_local_address(str(ip)):
                    raise Refused(
                        "the gateway cannot read its own networks, so local addresses are refused"
                    )
                continue
            if any(ip.version == net.version and ip in net for net in own):
                raise Refused("the gateway's own networks are refused")

    @staticmethod
    def _local_or_special(ip: IPAddress) -> bool:
        return (
            is_local_address(str(ip))
            or ip.is_loopback
            or ip.is_unspecified
            or ip.is_multicast
            or ip in _THIS_NETWORK
            or ip == _BROADCAST
        )

    def _local(self, component: str, addresses: list[IPAddress]) -> _Direct:
        self._check_allowed(addresses)
        if not component.startswith("addon-"):
            raise Refused("local addresses are reached directly, not through the route")
        return _Direct([str(ip) for ip in addresses])

    async def _resolve_ips(self, host: str) -> list[IPAddress]:
        found = await self._resolve(host)
        ips = [ip for ip in (_ip_literal(a) for a in found) if ip is not None]
        if not ips:
            raise OSError(f"{host} has no address")
        return ips

    async def _decide(self, component: str, host: str) -> _Direct | None:
        """``_Direct`` for a local destination, ``None`` to use the route."""
        literal = _ip_literal(host)
        if literal is not None:
            self._check_allowed([literal])
            if self._local_or_special(literal):
                return self._local(component, [literal])
            return None
        if is_local_name(host):
            if not component.startswith("addon-"):
                raise Refused("local addresses are reached directly, not through the route")
            try:
                ips = await self._resolve_ips(host)
            except (OSError, TimeoutError) as exc:
                raise TargetError(f"cannot resolve {host} ({_os_reason(exc)})") from exc
            if not all(self._local_or_special(ip) for ip in ips):
                # Connecting there directly would leave around the route.
                raise Refused(f"{host} is a local name but resolves to a public address")
            return self._local(component, ips)
        try:
            ips = await self._resolve_ips(host)
        except (OSError, TimeoutError):
            return None  # the upstream resolves it
        # A name that resolves here to a refused address is refused, even if
        # the upstream might resolve it differently.
        self._check_allowed(ips)
        if all(self._local_or_special(ip) for ip in ips):
            return self._local(component, ips)
        return None

    async def _open_direct(
        self, direct: _Direct, host: str, port: int
    ) -> tuple[asyncio.StreamReader, asyncio.StreamWriter]:
        last: BaseException | None = None
        for address in direct.addresses:
            try:
                return await self._dial_direct(address, port)
            except (OSError, TimeoutError) as exc:
                last = exc
        reason = _os_reason(last) if last else "no address"
        raise TargetError(f"cannot reach {_authority(host, port)} ({reason})")

    # ------------------------------------------------------------- upstreams

    def _route_label(self, kind: RouteKind) -> str:
        if kind == "tailscale" and self.config.tailscale is not None:
            return f"the exit node {self.config.tailscale.exit_node}"
        return "the proxy"

    async def _open_upstream(
        self, kind: RouteKind, host: str, port: int
    ) -> tuple[asyncio.StreamReader, asyncio.StreamWriter]:
        """A connection to ``host:port`` through the route ``kind``."""
        if kind == "tailscale":
            state = self.routes["tailscale"]
            if state.state != "reachable":
                raise RouteNotReady(
                    f"the route through {state.target} is not ready: {state.detail}"
                )
            try:
                reader, writer = await self._dial_upstream(*self._tailscale_socks)
            except (OSError, TimeoutError) as exc:
                raise RouteError(f"tailscaled does not answer ({_os_reason(exc)})") from exc
            try:
                await self._socks_connect(reader, writer, host, port, None, None, kind)
            except BaseException:
                writer.close()
                raise
            return reader, writer
        proxy = self.config.proxy
        assert proxy is not None
        try:
            reader, writer = await self._dial_upstream(proxy.host, proxy.port)
        except (OSError, TimeoutError) as exc:
            raise RouteError(f"cannot connect to the {proxy.label} ({_os_reason(exc)})") from exc
        try:
            if proxy.scheme == "socks5":
                await self._socks_connect(
                    reader, writer, host, port, proxy.username, proxy.password, kind
                )
            else:
                await self._http_connect(reader, writer, host, port)
        except BaseException:
            writer.close()
            raise
        return reader, writer

    async def _read(self, coro: Awaitable[bytes], kind: RouteKind, what: str) -> bytes:
        try:
            return await asyncio.wait_for(coro, CONNECT_TIMEOUT)
        except TimeoutError:
            raise RouteError(f"{self._route_label(kind)} did not answer the {what}") from None
        except asyncio.IncompleteReadError:
            raise RouteError(
                f"{self._route_label(kind)} closed the connection during the {what}"
            ) from None
        except asyncio.LimitOverrunError:
            raise RouteError(f"{self._route_label(kind)} sent an oversized reply") from None
        except OSError as exc:
            raise RouteError(
                f"{self._route_label(kind)} broke off the {what} ({_os_reason(exc)})"
            ) from exc

    async def _socks_connect(
        self,
        reader: asyncio.StreamReader,
        writer: asyncio.StreamWriter,
        host: str,
        port: int,
        username: str | None,
        password: str | None,
        kind: RouteKind,
    ) -> None:
        """SOCKS5 (RFC 1928) with user name and password (RFC 1929) when set."""
        label = self._route_label(kind)
        writer.write(bytes([5, 2, 0, 2]) if username else bytes([5, 1, 0]))
        greeting = await self._read(reader.readexactly(2), kind, "SOCKS5 greeting")
        if greeting[0] != 5:
            raise RouteError(f"{label} is not a SOCKS5 proxy")
        method = greeting[1]
        if method == 0xFF:
            raise RouteError(
                f"{label} accepts none of the offered sign-in methods"
                if username
                else f"{label} wants a user name and password"
            )
        if method == 2:
            if not username:
                raise RouteError(f"{label} wants a user name and password")
            user = username.encode()
            secret = (password or "").encode()
            writer.write(bytes([1, len(user)]) + user + bytes([len(secret)]) + secret)
            answer = await self._read(reader.readexactly(2), kind, "SOCKS5 sign-in")
            if answer[1] != 0:
                raise RouteError(f"{label} refused the user name or password")
        elif method != 0:
            raise RouteError(f"{label} chose an unsupported SOCKS5 method ({method})")
        literal = _ip_literal(host)
        if isinstance(literal, ipaddress.IPv4Address):
            address = b"\x01" + literal.packed
        elif isinstance(literal, ipaddress.IPv6Address):
            address = b"\x04" + literal.packed
        else:
            # The name goes to the proxy, which resolves it.
            name = host.encode("idna") if not host.isascii() else host.encode("ascii")
            address = b"\x03" + bytes([len(name)]) + name
        writer.write(b"\x05\x01\x00" + address + struct.pack(">H", port))
        head = await self._read(reader.readexactly(4), kind, "SOCKS5 connect")
        if head[0] != 5:
            raise RouteError(f"{label} sent a malformed SOCKS5 reply")
        if head[1] != 0:
            why = _SOCKS_REPLIES.get(head[1], f"code {head[1]}")
            raise TargetError(f"{label} could not reach {_authority(host, port)} ({why})")
        if head[3] == 1:
            rest = 4 + 2
        elif head[3] == 4:
            rest = 16 + 2
        elif head[3] == 3:
            size = await self._read(reader.readexactly(1), kind, "SOCKS5 connect")
            rest = size[0] + 2
        else:
            raise RouteError(f"{label} sent a malformed SOCKS5 reply")
        await self._read(reader.readexactly(rest), kind, "SOCKS5 connect")

    async def _http_connect(
        self, reader: asyncio.StreamReader, writer: asyncio.StreamWriter, host: str, port: int
    ) -> None:
        target = _authority(host, port)
        head = f"CONNECT {target} HTTP/1.1\r\nHost: {target}\r\n"
        if self._proxy_auth:
            head += f"Proxy-Authorization: {self._proxy_auth}\r\n"
        writer.write((head + "\r\n").encode("latin-1"))
        raw = await self._read(reader.readuntil(b"\r\n\r\n"), "proxy", "CONNECT")
        status = self._proxy_status(raw)
        if status != 200:
            raise TargetError(f"the proxy could not reach {target} (HTTP {status})")

    def _proxy_status(self, raw: bytes) -> int:
        match = re.match(rb"HTTP/1\.[01] (\d{3})", raw)
        if not match:
            raise RouteError("the proxy is not an HTTP proxy")
        status = int(match.group(1))
        if status == 407:
            raise RouteError(
                "the proxy refused the user name or password"
                if self._proxy_auth
                else "the proxy wants a user name and password"
            )
        return status

    # ------------------------------------------------------------- outcomes

    async def _open_for(
        self, username: str, host: str, port: int
    ) -> tuple[asyncio.StreamReader, asyncio.StreamWriter] | _Direct | RouteKind:
        """Check the destination; a direct connection, or the route to use."""
        component = component_of_user(username)
        assert component is not None
        kind = self.config.route_of(component)
        if kind == "direct":
            raise Refused("this component is not on a route")
        direct = await self._decide(component, host)
        if direct is not None:
            return await self._open_direct(direct, host, port)
        return kind

    async def _failed(
        self,
        writer: asyncio.StreamWriter,
        username: str,
        host: str,
        port: int,
        exc: Exception,
        kind: RouteKind | None,
    ) -> None:
        reason = str(exc)
        status = 403 if isinstance(exc, Refused) else 502
        if isinstance(exc, RouteError) and kind is not None:
            self._set_route(kind, False, reason, checked=False)
            self._check_now.set()
        elif isinstance(exc, TargetError) and kind == "tailscale":
            # tailscaled cannot tell a site that is down from an exit node
            # that is gone: check the exit node now.
            self._check_now.set()
        self._count(username, reason)
        log.info(
            "%s %s → %s: %s",
            "refused" if status == 403 else "failed",
            username,
            _authority(host, port),
            reason,
        )
        await self._reply(writer, status, reason)

    def _worked(self, username: str, kind: RouteKind | None) -> None:
        self._count(username, None)
        if kind == "proxy" and self.routes["proxy"].state != "reachable":
            self._set_route("proxy", True, "working", checked=False)

    # ------------------------------------------------------------- CONNECT

    async def _connect(
        self, request: _Request, reader: asyncio.StreamReader, writer: asyncio.StreamWriter
    ) -> None:
        username = self._authenticate(request)
        if username is None:
            await self._refuse_auth(writer)
            return
        try:
            host, port = _parse_authority(request.target)
        except _BadRequest as exc:
            await self._reply(writer, exc.status, str(exc))
            return
        kind: RouteKind | None = None
        try:
            opened = await self._open_for(username, host, port)
            if isinstance(opened, str):
                kind = opened
                opened = await self._open_upstream(kind, host, port)
            assert isinstance(opened, tuple)
        except (Refused, RouteError, RouteNotReady, TargetError) as exc:
            await self._failed(writer, username, host, port, exc, kind)
            return
        up_reader, up_writer = opened
        self._worked(username, kind)
        writer.write(b"HTTP/1.1 200 Connection Established\r\n\r\n")
        await writer.drain()
        await self._pipe(reader, writer, up_reader, up_writer)

    async def _pipe(
        self,
        a_reader: asyncio.StreamReader,
        a_writer: asyncio.StreamWriter,
        b_reader: asyncio.StreamReader,
        b_writer: asyncio.StreamWriter,
    ) -> None:
        """Copy both ways until both sides are done or the tunnel is idle."""
        last = [time.monotonic()]

        async def copy(src: asyncio.StreamReader, dst: asyncio.StreamWriter) -> None:
            try:
                while data := await src.read(65536):
                    last[0] = time.monotonic()
                    dst.write(data)
                    await dst.drain()
                if dst.can_write_eof():
                    dst.write_eof()
            except (OSError, RuntimeError):
                pass

        async def watchdog() -> None:
            while True:
                await asyncio.sleep(min(self._idle / 4, 5.0))
                if time.monotonic() - last[0] > self._idle:
                    return

        pipes = {
            asyncio.create_task(copy(a_reader, b_writer)),
            asyncio.create_task(copy(b_reader, a_writer)),
        }
        dog = asyncio.create_task(watchdog())
        try:
            while pipes:
                done, _ = await asyncio.wait(pipes | {dog}, return_when=asyncio.FIRST_COMPLETED)
                if dog in done:
                    break
                pipes -= done
        finally:
            for task in (*pipes, dog):
                task.cancel()
            await asyncio.gather(*pipes, dog, return_exceptions=True)
            b_writer.close()

    # --------------------------------------------------------- plain HTTP

    async def _forward(
        self, request: _Request, reader: asyncio.StreamReader, writer: asyncio.StreamWriter
    ) -> None:
        username = self._authenticate(request)
        if username is None:
            await self._refuse_auth(writer)
            return
        try:
            url = urlsplit(request.target)
            host = url.hostname or ""
            port = url.port or 80
            _check_host(host)
            if url.username is not None or url.password is not None:
                raise _BadRequest(400, "the address must not contain a user name or password")
            framing = self._body_framing(request)
        except ValueError:
            await self._reply(writer, 400, "the address is malformed")
            return
        except _BadRequest as exc:
            await self._reply(writer, exc.status, str(exc))
            return
        path = (url.path or "/") + (f"?{url.query}" if url.query else "")
        authority = _authority(host, port) if url.port else (f"[{host}]" if ":" in host else host)
        named = {
            token.strip().lower()
            for value in request.all("connection")
            for token in value.split(",")
            if token.strip()
        }
        headers = [(n, v) for n, v in request.headers if n not in _HOP_BY_HOP and n not in named]
        kind: RouteKind | None = None
        absolute = False
        try:
            opened = await self._open_for(username, host, port)
            if isinstance(opened, str):
                kind = opened
                proxy = self.config.proxy
                if kind == "proxy" and proxy is not None and proxy.scheme == "http":
                    # Plain http goes to an HTTP proxy in absolute form (many
                    # proxies refuse CONNECT to ports other than 443).
                    absolute = True
                    try:
                        opened = await self._dial_upstream(proxy.host, proxy.port)
                    except (OSError, TimeoutError) as exc:
                        raise RouteError(
                            f"cannot connect to the {proxy.label} ({_os_reason(exc)})"
                        ) from exc
                else:
                    opened = await self._open_upstream(kind, host, port)
            assert isinstance(opened, tuple)
        except (Refused, RouteError, RouteNotReady, TargetError) as exc:
            await self._failed(writer, username, host, port, exc, kind)
            return
        up_reader, up_writer = opened
        try:
            target = f"http://{authority}{path}" if absolute else path
            lines = [f"{request.method} {target} HTTP/1.1", f"Host: {authority}"]
            lines += [f"{n}: {v}" for n, v in headers]
            if absolute and self._proxy_auth:
                lines.append(f"Proxy-Authorization: {self._proxy_auth}")
            lines.append("Connection: close")
            up_writer.write(("\r\n".join(lines) + "\r\n\r\n").encode("latin-1"))
            await self._copy_body(framing, reader, up_writer)
            try:
                first = await asyncio.wait_for(up_reader.readline(), self._idle)
                if absolute:
                    self._proxy_status(first)
            except RouteError as exc:
                await self._failed(writer, username, host, port, exc, kind)
                return
            except (TimeoutError, ValueError, OSError) as exc:
                await self._failed(
                    writer,
                    username,
                    host,
                    port,
                    TargetError(f"{_authority(host, port)} did not answer ({_os_reason(exc)})"),
                    kind,
                )
                return
            if not first:
                await self._failed(
                    writer,
                    username,
                    host,
                    port,
                    TargetError(f"{_authority(host, port)} closed the connection"),
                    kind,
                )
                return
            self._worked(username, kind)
            writer.write(first)
            await self._pipe_response(up_reader, writer)
        finally:
            up_writer.close()

    def _body_framing(self, request: _Request) -> int | Literal["chunked"]:
        encodings = request.all("transfer-encoding")
        lengths = request.all("content-length")
        if encodings:
            if lengths:
                raise _BadRequest(400, "both Content-Length and Transfer-Encoding are set")
            if [e.strip().lower() for e in encodings] != ["chunked"]:
                raise _BadRequest(501, "only the chunked transfer encoding is supported")
            return "chunked"
        if not lengths:
            return 0
        if len(set(lengths)) != 1 or not lengths[0].isdigit():
            raise _BadRequest(400, "the Content-Length is malformed")
        return int(lengths[0])

    async def _copy_body(
        self,
        framing: int | Literal["chunked"],
        reader: asyncio.StreamReader,
        dst: asyncio.StreamWriter,
    ) -> None:
        """Exactly the request's body, so nothing after it reaches the upstream."""

        async def exactly(size: int) -> None:
            while size > 0:
                data = await asyncio.wait_for(reader.read(min(size, 65536)), self._idle)
                if not data:
                    raise asyncio.IncompleteReadError(b"", size)
                size -= len(data)
                dst.write(data)
                await dst.drain()

        if framing == "chunked":
            while True:
                line = await asyncio.wait_for(reader.readline(), self._idle)
                dst.write(line)
                size_text = line.split(b";", 1)[0].strip()
                try:
                    size = int(size_text, 16)
                except ValueError:
                    raise asyncio.IncompleteReadError(line, None) from None
                if size == 0:
                    while True:
                        trailer = await asyncio.wait_for(reader.readline(), self._idle)
                        dst.write(trailer)
                        if trailer in (b"\r\n", b"\n", b""):
                            break
                    await dst.drain()
                    return
                await exactly(size + 2)
        else:
            await exactly(framing)
        await dst.drain()

    async def _pipe_response(self, src: asyncio.StreamReader, dst: asyncio.StreamWriter) -> None:
        try:
            while True:
                data = await asyncio.wait_for(src.read(65536), self._idle)
                if not data:
                    break
                dst.write(data)
                await dst.drain()
        except (TimeoutError, OSError):
            pass

    # --------------------------------------------------------- status API

    async def _local_api(
        self, request: _Request, reader: asyncio.StreamReader, writer: asyncio.StreamWriter
    ) -> None:
        path = request.target.split("?", 1)[0]
        if path not in ("/status", "/probe"):
            await self._reply(writer, 404, "this is the route gateway; only /status and /probe")
            return
        auth = request.header("authorization") or ""
        scheme, _, token = auth.partition(" ")
        if scheme.lower() != "bearer" or not hmac.compare_digest(
            token.strip().encode(), self._token.encode()
        ):
            await self._reply(
                writer,
                401,
                "a valid status token is needed",
                extra=(("WWW-Authenticate", "Bearer"),),
            )
            return
        want = "GET" if path == "/status" else "POST"
        if request.method != want:
            await self._reply(writer, 405, f"use {want}", extra=(("Allow", want),))
            return
        try:
            framing = self._body_framing(request)
        except _BadRequest as exc:
            await self._reply(writer, exc.status, str(exc))
            return
        if framing == "chunked" or framing > 4096:
            await self._reply(writer, 413, "no request body is expected")
            return
        if framing:
            with contextlib.suppress(asyncio.IncompleteReadError, TimeoutError):
                await asyncio.wait_for(reader.readexactly(framing), HEADER_TIMEOUT)
        if path == "/probe":
            await self.probe()
        await self._reply(writer, 200, json.dumps(self.status()), content_type="application/json")


# ------------------------------------------------------------------ main


async def serve(config: GatewayConfig) -> int:
    """Run the gateway until SIGTERM (0) or until tailscaled exits (1)."""
    node: TailscaleNode | None = None
    runtime = Path(tempfile.mkdtemp(prefix="palaia-route-"))  # 0700
    if "tailscale" in config.kinds_in_use and config.tailscale is not None:
        node = TailscaleNode(config.tailscale, runtime_dir=runtime)
        try:
            await node.start()
        except TailscaleError as exc:
            log.error("cannot start the tailscale route: %s", exc)
            await node.stop()
            return 1
    gateway = RouteGateway(config, tailscale=node)
    await gateway.start()
    stop = asyncio.Event()
    loop = asyncio.get_running_loop()
    for signum in (signal.SIGTERM, signal.SIGINT):
        loop.add_signal_handler(signum, stop.set)
    waiters: set[asyncio.Task[Any]] = {asyncio.create_task(stop.wait())}
    if node is not None:
        waiters.add(asyncio.create_task(node.wait_daemon()))
    done, pending = await asyncio.wait(waiters, return_when=asyncio.FIRST_COMPLETED)
    for task in pending:
        task.cancel()
    code = 0 if stop.is_set() else 1
    if code:
        log.error("tailscaled exited; stopping the gateway")
    await gateway.close()
    if node is not None:
        await node.stop()
    return code


def run_gateway(environ: Mapping[str, str] | None = None) -> None:
    """``palaia route-gateway``: read the config once, then serve."""
    logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(name)s %(message)s")
    env = os.environ if environ is None else environ
    text = env.get(GATEWAY_CONFIG_ENV, "")
    # Nothing the gateway starts (tailscale, tailscaled) needs the secrets.
    os.environ.pop(GATEWAY_CONFIG_ENV, None)
    if not text:
        print(f"palaia route-gateway: {GATEWAY_CONFIG_ENV} is not set", file=sys.stderr)
        raise SystemExit(2)
    try:
        config = parse_config(text)
    except ConfigError as exc:
        print(f"palaia route-gateway: {exc}", file=sys.stderr)
        raise SystemExit(2) from None
    raise SystemExit(asyncio.run(serve(config)))


__all__ = [
    "ConfigError",
    "GatewayConfig",
    "ProxySettings",
    "RouteGateway",
    "RouteState",
    "parse_config",
    "parse_proxy_url",
    "read_own_networks",
    "run_gateway",
    "serve",
]
