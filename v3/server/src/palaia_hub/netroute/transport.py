"""The hub's own outbound HTTP along its network route (SPEC-709).

Every outbound HTTP client of the hub is built on :class:`RoutedTransport`.
It decides per request, so a redirect, a renewed token or a change of the
route is decided again for each request:

* The hub's route is ``direct``, or the destination is local (a local IP
  literal, ``localhost``, a single-label name, a local suffix, or a name
  whose lookup shows only local addresses): the request goes to the
  client's own transport, exactly as it did before routes existed. That
  includes an outbound proxy named in the hub's environment
  (``HTTPS_PROXY``, issue #1045): ``direct`` means this server's own way
  out, whatever that is.
* Otherwise the request goes through the route gateway, authenticated with
  the hub's credential (:class:`GatewayTransport`): ``https`` through a
  ``CONNECT`` tunnel with TLS end to end inside it, with the name the client
  asked for (its ``sni_hostname`` too); plain ``http`` in absolute form.
  The environment's proxy settings are not used then: only the route
  decides.
* The route is not ``direct`` but cannot be used now (``HubRoute.error``):
  the request fails with :class:`httpx.ConnectError` saying why. Nothing
  falls back to a direct connection.

A name whose lookup fails or takes too long is sent through the route: the
gateway resolves it, and it refuses local destinations for the hub.

Clients that check and pin the addresses they connect to (the credential
gateway, agent targets, upstream sign-in) keep doing so: they hand
:func:`wrap` their own transport for the route as well, one that tunnels to
the address they checked (:class:`palaia_hub.credentials.addresses.CheckedBackend`).

``git`` against a remote URL takes the route through its own configuration
(:func:`git_route_env`).
"""

from __future__ import annotations

import asyncio
import base64
import ipaddress
import socket
import ssl
import time
from collections import OrderedDict
from collections.abc import Awaitable, Callable, Iterable, Mapping
from typing import Any

import httpcore
import httpx

from .common import is_local_address, is_local_name, proxy_env
from .provider import HubRoute, RouteProvider

# --------------------------------------------------------------- the holder

_provider: RouteProvider | None = None


def set_route_provider(provider: RouteProvider | None) -> None:
    """Make ``provider`` decide the hub's route from now on (``None``: direct).

    Clients built before the call follow it too: the route is asked for on
    every request.
    """
    global _provider
    _provider = provider


def hub_route() -> HubRoute:
    """The hub's own route right now (``direct`` until a provider is set)."""
    provider = _provider
    if provider is None:
        return HubRoute(kind="direct")
    return provider.hub_route()


class RouteUnavailable(Exception):
    """The hub's route is not ``direct`` but cannot be used now; nothing was sent."""


def _unavailable_reason(route: HubRoute) -> str:
    return route.error or (
        f"the hub's network route ({route.kind}) cannot be used right now, "
        "and palaia does not send the request directly instead"
    )


def process_route_env() -> dict[str, str]:
    """The proxy variables for a program the hub starts itself, on the hub's
    route: empty for ``direct``. Raises :class:`RouteUnavailable` when the
    route cannot be used now, so the caller starts nothing."""
    route = hub_route()
    if route.kind == "direct":
        return {}
    if route.proxy_url is None:
        raise RouteUnavailable(_unavailable_reason(route))
    return proxy_env(route.proxy_url)


# --------------------------------------------------------- local destinations

#: A name's addresses, as ``(address, port)``.
Resolve = Callable[[str, int], Awaitable[list[tuple[str, int]]]]

#: How long a lookup for the local-or-not decision may take.
LOOKUP_TIMEOUT_SECONDS = 2.0
#: How long a decision is reused.
LOOKUP_TTL_SECONDS = 60.0
_LOOKUP_CACHE_ENTRIES = 512


async def _system_resolve(host: str, port: int) -> list[tuple[str, int]]:
    infos = await asyncio.get_running_loop().getaddrinfo(host, port, type=socket.SOCK_STREAM)
    return [(str(info[4][0]), int(info[4][1])) for info in infos]


class LocalNames:
    """Whether a destination stays direct (SPEC-709 "Local and tailnet").

    Without a lookup: :func:`is_local_name`. A name with dots is looked up
    (bounded by ``timeout``); it stays direct only when it has addresses and
    every one of them is local. A failed or slow lookup counts as not
    local, so the request goes through the route. Answers are kept for
    ``ttl`` seconds.
    """

    def __init__(
        self,
        resolve: Resolve | None = None,
        *,
        timeout: float = LOOKUP_TIMEOUT_SECONDS,
        ttl: float = LOOKUP_TTL_SECONDS,
        clock: Callable[[], float] = time.monotonic,
    ) -> None:
        self._resolve = resolve or _system_resolve
        self._timeout = timeout
        self._ttl = ttl
        self._clock = clock
        self._cache: OrderedDict[str, tuple[float, bool]] = OrderedDict()

    def _cached(self, name: str) -> bool | None:
        entry = self._cache.get(name)
        if entry is None:
            return None
        if entry[0] <= self._clock():
            del self._cache[name]
            return None
        return entry[1]

    def _remember(self, name: str, local: bool) -> bool:
        self._cache[name] = (self._clock() + self._ttl, local)
        self._cache.move_to_end(name)
        while len(self._cache) > _LOOKUP_CACHE_ENTRIES:
            self._cache.popitem(last=False)
        return local

    @staticmethod
    def _decided(addresses: Iterable[str]) -> bool:
        found = list(addresses)
        return bool(found) and all(is_local_address(a) for a in found)

    async def is_local(self, host: str, port: int) -> bool:
        """Whether ``host`` stays direct (looks it up when it must)."""
        if is_local_name(host):
            return True
        name = host.strip("[]").rstrip(".").lower()
        if _is_ip_literal(name):
            return False
        cached = self._cached(name)
        if cached is not None:
            return cached
        try:
            found = await asyncio.wait_for(self._resolve(name, port), self._timeout)
        except (OSError, TimeoutError, UnicodeError):
            return self._remember(name, False)
        return self._remember(name, self._decided(a for a, _ in found))

    def is_local_blocking(self, host: str, port: int) -> bool:
        """:meth:`is_local` for code that runs in a worker thread (the system
        resolver, its own timeout)."""
        if is_local_name(host):
            return True
        name = host.strip("[]").rstrip(".").lower()
        if _is_ip_literal(name):
            return False
        cached = self._cached(name)
        if cached is not None:
            return cached
        try:
            infos = socket.getaddrinfo(name, port, type=socket.SOCK_STREAM)
        except (OSError, UnicodeError):
            return self._remember(name, False)
        return self._remember(name, self._decided(str(info[4][0]) for info in infos))


def _is_ip_literal(name: str) -> bool:
    try:
        ipaddress.ip_address(name.split("%", 1)[0])
    except ValueError:
        return False
    return True


#: The decision every client shares unless it brings its own resolver.
_default_local_names = LocalNames()


# ---------------------------------------------------------- tunnel transport

#: The most the gateway's answer to ``CONNECT`` may take.
_MAX_PROXY_ANSWER = 64 * 1024


class TunnelBackend(httpcore.AsyncNetworkBackend):
    """A network backend whose every TCP connection is a ``CONNECT`` tunnel
    through ``proxy`` (an ``http://`` proxy; its user name and password go
    in ``Proxy-Authorization``).

    The tunnel is handed back as the connection itself, so the connection
    pool starts TLS on it exactly as on a direct connection: with the URL's
    host, or the request's ``sni_hostname``.
    """

    def __init__(self, proxy: httpx.Proxy) -> None:
        if proxy.url.scheme != "http":
            raise ValueError("the route gateway is reached over http://")
        self._proxy = proxy
        self._inner = httpcore.AnyIOBackend()

    async def connect_tcp(
        self,
        host: str,
        port: int,
        timeout: float | None = None,
        local_address: str | None = None,
        socket_options: Iterable[httpcore.SOCKET_OPTION] | None = None,
    ) -> httpcore.AsyncNetworkStream:
        proxy_url = self._proxy.url
        stream = await self._inner.connect_tcp(
            proxy_url.host,
            proxy_url.port or 80,
            timeout=timeout,
            local_address=local_address,
            socket_options=socket_options,
        )
        try:
            authority = f"[{host}]:{port}" if ":" in host else f"{host}:{port}"
            lines = [f"CONNECT {authority} HTTP/1.1", f"Host: {authority}"]
            if self._proxy.raw_auth is not None:
                user, password = self._proxy.raw_auth
                token = base64.b64encode(user + b":" + password).decode("ascii")
                lines.append(f"Proxy-Authorization: Basic {token}")
            await stream.write(("\r\n".join(lines) + "\r\n\r\n").encode("latin-1"), timeout)
            answer = b""
            while b"\r\n\r\n" not in answer:
                piece = await stream.read(_MAX_PROXY_ANSWER, timeout)
                if not piece:
                    raise httpcore.ProxyError("the route gateway closed the connection")
                answer += piece
                if len(answer) > _MAX_PROXY_ANSWER:
                    raise httpcore.ProxyError("the route gateway's answer is too long")
            head, _, rest = answer.partition(b"\r\n\r\n")
            status_line = head.split(b"\r\n", 1)[0]
            status = status_line.split(b" ", 2)
            if (
                len(status) < 2
                or not status[0].startswith(b"HTTP/1.")
                or not status[1].isdigit()
                or not 200 <= int(status[1]) < 300
            ):
                raise httpcore.ProxyError(
                    f"the route gateway did not connect to {authority}: "
                    + status_line[:200].decode("latin-1")
                )
            if rest:
                # The client speaks first; anything here is not the destination's.
                raise httpcore.ProxyError(
                    "the route gateway sent data into the tunnel before it was used"
                )
        except BaseException:
            await stream.aclose()
            raise
        return stream

    async def connect_unix_socket(
        self,
        path: str,
        timeout: float | None = None,
        socket_options: Iterable[httpcore.SOCKET_OPTION] | None = None,
    ) -> httpcore.AsyncNetworkStream:
        raise httpcore.ConnectError("a routed connection is a TCP connection")

    async def sleep(self, seconds: float) -> None:
        await self._inner.sleep(seconds)


class _TunnelPool(httpx.AsyncHTTPTransport):
    """``httpx``'s own transport, connecting through :class:`TunnelBackend`.
    Only the connection pool is built here (``httpx``'s constructor would
    build one that is never used)."""

    def __init__(
        self,
        proxy: httpx.Proxy,
        *,
        ssl_context: ssl.SSLContext,
        http1: bool,
        http2: bool,
        limits: httpx.Limits,
    ) -> None:
        self._pool = httpcore.AsyncConnectionPool(
            ssl_context=ssl_context,
            max_connections=limits.max_connections,
            max_keepalive_connections=limits.max_keepalive_connections,
            keepalive_expiry=limits.keepalive_expiry,
            http1=http1,
            http2=http2,
            network_backend=TunnelBackend(proxy),
        )


class GatewayTransport(httpx.AsyncBaseTransport):
    """A client's requests through the route gateway at ``proxy_url``, with
    the client's own TLS and pool settings.

    ``https`` goes through a ``CONNECT`` tunnel (:class:`TunnelBackend`),
    TLS end to end with the URL's host or the request's ``sni_hostname``.
    Plain ``http`` goes in absolute form, the way the gateway forwards it
    (an upstream HTTP proxy often refuses ``CONNECT`` to port 80).
    """

    def __init__(
        self,
        proxy_url: str,
        *,
        verify: ssl.SSLContext | str | bool = True,
        cert: Any = None,
        trust_env: bool = True,
        http1: bool = True,
        http2: bool = False,
        limits: httpx.Limits = httpx._config.DEFAULT_LIMITS,  # noqa: SLF001
    ) -> None:
        proxy = httpx.Proxy(proxy_url)
        if proxy.url.scheme != "http":
            raise ValueError("the route gateway is reached over http://")
        self._tunnel = _TunnelPool(
            proxy,
            ssl_context=httpx.create_ssl_context(verify=verify, cert=cert, trust_env=trust_env),
            http1=http1,
            http2=http2,
            limits=limits,
        )
        self._forward = httpx.AsyncHTTPTransport(
            proxy=proxy,
            verify=verify,
            cert=cert,
            trust_env=trust_env,
            http1=http1,
            http2=http2,
            limits=limits,
        )

    async def handle_async_request(self, request: httpx.Request) -> httpx.Response:
        if request.url.scheme == "http":
            return await self._forward.handle_async_request(request)
        return await self._tunnel.handle_async_request(request)

    async def aclose(self) -> None:
        await self._tunnel.aclose()
        await self._forward.aclose()


# ---------------------------------------------------------- routed transport

#: Builds the transport that reaches destinations through the gateway at
#: the given proxy URL.
ProxiedFactory = Callable[[str], httpx.AsyncBaseTransport]


class RoutedTransport(httpx.AsyncBaseTransport):
    """Sends each request directly or through the hub's route (module docstring).

    Args:
        direct: the transport the client used before routes existed.
        direct_mounts: ``httpx`` mount patterns for the direct path (the
            environment's proxies; ``None`` values are its ``NO_PROXY``
            exceptions), chosen the way ``httpx`` chooses mounts.
        proxied: builds the transport for the route from the gateway URL;
            rebuilt when the URL changes, closed when it is replaced.
        local: decides which destinations stay direct.
        route: the hub's route (default: :func:`hub_route`, asked at each
            request).
    """

    def __init__(
        self,
        direct: httpx.AsyncBaseTransport,
        *,
        direct_mounts: Mapping[str, httpx.AsyncBaseTransport | None] | None = None,
        proxied: ProxiedFactory | None = None,
        local: LocalNames | None = None,
        route: Callable[[], HubRoute] | None = None,
    ) -> None:
        self._direct = direct
        patterns = {
            httpx._utils.URLPattern(key): value  # noqa: SLF001
            for key, value in (direct_mounts or {}).items()
        }
        self._mounts = dict(sorted(patterns.items()))
        self._proxied_factory: ProxiedFactory = proxied or GatewayTransport
        self._local = local or _default_local_names
        self._route = route
        self._proxied: tuple[str, httpx.AsyncBaseTransport] | None = None

    def _direct_for(self, url: httpx.URL) -> httpx.AsyncBaseTransport:
        for pattern, transport in self._mounts.items():
            if pattern.matches(url):
                return self._direct if transport is None else transport
        return self._direct

    async def _proxied_for(self, proxy_url: str) -> httpx.AsyncBaseTransport:
        current = self._proxied
        if current is not None and current[0] == proxy_url:
            return current[1]
        transport = self._proxied_factory(proxy_url)
        self._proxied = (proxy_url, transport)
        if current is not None:
            # The gateway moved or the credential changed: connections
            # through the old one are not used again.
            await current[1].aclose()
        return transport

    async def _retire_proxied(self) -> None:
        current, self._proxied = self._proxied, None
        if current is not None:
            await current[1].aclose()

    async def handle_async_request(self, request: httpx.Request) -> httpx.Response:
        try:
            route = (self._route or hub_route)()
        except Exception as exc:
            raise httpx.ConnectError(
                "palaia could not tell which network route this request takes, so it was not sent",
                request=request,
            ) from exc
        if route.kind == "direct":
            if self._proxied is not None:
                await self._retire_proxied()
            return await self._direct_for(request.url).handle_async_request(request)
        url = request.url
        port = url.port or (443 if url.scheme in ("https", "wss") else 80)
        if await self._local.is_local(url.host, port):
            return await self._direct_for(url).handle_async_request(request)
        if route.proxy_url is None:
            raise httpx.ConnectError(_unavailable_reason(route), request=request)
        transport = await self._proxied_for(route.proxy_url)
        return await transport.handle_async_request(request)

    async def aclose(self) -> None:
        seen: set[int] = set()
        for transport in (self._direct, *self._mounts.values()):
            if transport is not None and id(transport) not in seen:
                seen.add(id(transport))
                await transport.aclose()
        await self._retire_proxied()


# ------------------------------------------------------------------ helpers


def _environment_mounts(
    transport: Callable[[str], httpx.AsyncBaseTransport],
) -> dict[str, httpx.AsyncBaseTransport | None]:
    """The environment's proxies as ``httpx`` reads them with ``trust_env``."""
    proxies: Mapping[str, str | None] = httpx._utils.get_environment_proxies()  # noqa: SLF001
    return {key: None if url is None else transport(url) for key, url in proxies.items()}


def routed_transport(
    *,
    verify: ssl.SSLContext | str | bool = True,
    cert: Any = None,
    trust_env: bool = True,
    http1: bool = True,
    http2: bool = False,
    limits: httpx.Limits = httpx._config.DEFAULT_LIMITS,  # noqa: SLF001
) -> RoutedTransport:
    """The :class:`RoutedTransport` an ``httpx.AsyncClient`` with these
    settings would get: its default transport and, with ``trust_env``, the
    environment's proxies for the direct path; a tunnel with the same TLS
    and pool settings for the route."""
    options: dict[str, Any] = {
        "verify": verify,
        "cert": cert,
        "trust_env": trust_env,
        "http1": http1,
        "http2": http2,
        "limits": limits,
    }
    return RoutedTransport(
        httpx.AsyncHTTPTransport(**options),
        direct_mounts=(
            _environment_mounts(lambda url: httpx.AsyncHTTPTransport(proxy=url, **options))
            if trust_env
            else None
        ),
        proxied=lambda url: GatewayTransport(url, **options),
    )


_TRANSPORT_OPTIONS = ("verify", "cert", "trust_env", "http1", "http2", "limits")


def routed_client(**kwargs: Any) -> httpx.AsyncClient:
    """``httpx.AsyncClient(**kwargs)`` on the hub's route.

    Every client setting is kept (timeouts, ``verify``, limits, HTTP/2,
    event hooks, ``follow_redirects``, ...). ``transport``, ``mounts`` and
    ``proxy`` are refused: a client with a transport of its own uses
    :func:`wrap`, and only the route chooses a proxy.
    """
    for refused in ("transport", "mounts", "proxy"):
        if refused in kwargs:
            raise TypeError(f"routed_client() does not take {refused!r}; use wrap()")
    options = {key: kwargs[key] for key in _TRANSPORT_OPTIONS if key in kwargs}
    return httpx.AsyncClient(transport=routed_transport(**options), **kwargs)


def wrap(
    transport: httpx.AsyncBaseTransport,
    *,
    direct_mounts: Mapping[str, httpx.AsyncBaseTransport | None] | None = None,
    proxied: ProxiedFactory | None = None,
    resolve: Resolve | None = None,
) -> RoutedTransport:
    """Put a client's own ``transport`` on the hub's route.

    ``direct_mounts`` are the mounts the client used next to it (they move
    into the routed transport: ``httpx`` would otherwise send those
    requests past it). ``proxied`` builds the client's transport for the
    route from the gateway URL; by default a :class:`GatewayTransport` with
    ``httpx``'s default settings. ``resolve`` is the client's own resolver,
    for the local-or-not decision too.
    """
    return RoutedTransport(
        transport,
        direct_mounts=direct_mounts,
        proxied=proxied,
        local=LocalNames(resolve) if resolve is not None else None,
    )


def mcp_client_factory(
    headers: dict[str, str] | None = None,
    timeout: httpx.Timeout | None = None,
    auth: httpx.Auth | None = None,
    **_: Any,
) -> httpx.AsyncClient:
    """An ``httpx_client_factory`` for fastmcp's HTTP transports: the
    client ``mcp``'s ``create_mcp_http_client`` builds, on the hub's route.

    fastmcp also passes ``follow_redirects=True`` to a factory; it is not
    used, as ``create_mcp_http_client`` does not: the MCP transports follow
    redirects within the endpoint's origin themselves.
    """
    from mcp.shared._httpx_utils import MCP_DEFAULT_SSE_READ_TIMEOUT, MCP_DEFAULT_TIMEOUT

    kwargs: dict[str, Any] = {
        "timeout": timeout or httpx.Timeout(MCP_DEFAULT_TIMEOUT, read=MCP_DEFAULT_SSE_READ_TIMEOUT)
    }
    if headers is not None:
        kwargs["headers"] = headers
    if auth is not None:
        kwargs["auth"] = auth
    return routed_client(**kwargs)


# ---------------------------------------------------------------------- git

#: The environment variables through which git (curl) would pick a proxy.
_PROXY_VARIABLES = (
    "HTTPS_PROXY",
    "https_proxy",
    "HTTP_PROXY",
    "http_proxy",
    "ALL_PROXY",
    "all_proxy",
    "NO_PROXY",
    "no_proxy",
)


def git_route_env(url: str, env: Mapping[str, str]) -> tuple[dict[str, str], list[tuple[str, str]]]:
    """The environment and extra ``git config`` entries for one git command
    against the remote ``url`` (run in a worker thread).

    ``direct`` route or a local destination: ``env`` unchanged, no entries.
    Otherwise the environment's proxy variables are removed (so neither a
    proxy nor a ``NO_PROXY`` exception of the environment applies) and the
    entries set ``http.proxy`` to the gateway, with Basic authentication
    sent at once. The gateway URL carries the hub's credential: pass the
    entries through ``GIT_CONFIG_KEY_n``/``GIT_CONFIG_VALUE_n``, never argv.

    Raises:
        RouteUnavailable: the route is not ``direct`` but cannot be used now.
    """
    route = hub_route()
    if route.kind == "direct":
        return dict(env), []
    parts = httpx.URL(url)
    port = parts.port or (443 if parts.scheme == "https" else 80)
    if _default_local_names.is_local_blocking(parts.host, port):
        return dict(env), []
    if route.proxy_url is None:
        raise RouteUnavailable(_unavailable_reason(route))
    cleaned = {k: v for k, v in env.items() if k not in _PROXY_VARIABLES}
    return cleaned, [("http.proxy", route.proxy_url), ("http.proxyAuthMethod", "basic")]


__all__ = [
    "LOOKUP_TIMEOUT_SECONDS",
    "LOOKUP_TTL_SECONDS",
    "LocalNames",
    "ProxiedFactory",
    "Resolve",
    "RouteUnavailable",
    "RoutedTransport",
    "TunnelBackend",
    "GatewayTransport",
    "git_route_env",
    "hub_route",
    "mcp_client_factory",
    "process_route_env",
    "routed_client",
    "routed_transport",
    "set_route_provider",
    "wrap",
]
