"""Where the gateway may connect: checked and pinned addresses (issue #933).

A credential is bound to host *names*. Whoever controls a bound name's DNS
decides which address it resolves to, and a name may resolve to an address
on the hub's own network (``127.0.0.1``, ``10.0.0.5``, a tailnet address):
the hub would send the credential, and the agent's request, to a service
inside its own network and hand the answer back. So the gateway resolves the
name itself, checks every address it got, and connects to exactly the
address it checked — never a second lookup an attacker could answer
differently.

* An address counts as **public** only when it is globally routable
  (:attr:`ipaddress.IPv4Address.is_global`): private ranges, loopback,
  link-local, shared address space (``100.64.0.0/10``, where tailnets live),
  multicast, reserved and unspecified addresses are not. An IPv6 address
  that carries an IPv4 one (mapped, 6to4, Teredo, the NAT64 prefix) counts
  as that IPv4 address.
* A name with **any** address that is not public is refused, unless the
  owner said the service is on their own network (``Binding.private_network``).
  A name with one public and one private address is refused too: the hub
  would otherwise connect to whichever answer came first.
* The check runs on every new connection (the HTTP client keeps
  connections open between requests, each to the address it was checked
  for), and the two kinds of credential use separate clients, so a
  connection opened for a credential allowed on the private network is
  never reused for one that is not.

Behind an outbound proxy named in the hub's environment (``HTTPS_PROXY``,
issue #1045) the same boundary holds: the hub resolves and checks the name
itself, and asks the proxy to open its tunnel (``CONNECT``) to exactly the
checked address, never to the name, which the proxy would resolve on its
own and could find on a private network. TLS still runs end to end with the
name. A credential the owner allowed on the private network has no boundary
to hold, so its tunnel is asked for by name, as any client would. A proxy
that opens tunnels only to names it knows refuses the address; the request
then fails, and the credential is not sent anywhere else.
"""

from __future__ import annotations

import asyncio
import base64
import ipaddress
import socket
import ssl
import typing
from collections.abc import Callable, Iterable, Mapping

import httpcore
import httpx

#: A name's addresses, as ``(address, port)``; the port is the one to use.
Resolved = list[tuple[str, int]]
Resolver = Callable[[str, int], typing.Awaitable[Resolved]]

#: IPv6 prefixes that carry an IPv4 address in their last 32 bits (NAT64,
#: RFC 6052 well-known and local-use prefixes).
_NAT64 = (ipaddress.ip_network("64:ff9b::/96"), ipaddress.ip_network("64:ff9b:1::/48"))


class PrivateAddress(Exception):
    """The host resolved to an address on a private network; no connection was made."""

    def __init__(self, host: str) -> None:
        super().__init__(host)
        self.host = host


class UnresolvedHost(Exception):
    """The host name has no address."""


#: The most a proxy's answer to ``CONNECT`` may take before the tunnel is open.
_MAX_PROXY_ANSWER = 64 * 1024


def _embedded_ipv4(address: ipaddress.IPv6Address) -> ipaddress.IPv4Address | None:
    if address.ipv4_mapped is not None:
        return address.ipv4_mapped
    if address.sixtofour is not None:
        return address.sixtofour
    if address.teredo is not None:
        return address.teredo[1]
    if any(address in net for net in _NAT64):
        return ipaddress.IPv4Address(int(address) & 0xFFFFFFFF)
    return None


def is_public(address: str) -> bool:
    """Whether ``address`` (an IP literal) is a globally routable unicast address."""
    try:
        ip = ipaddress.ip_address(address.split("%", 1)[0])
    except ValueError:
        return False
    if isinstance(ip, ipaddress.IPv6Address):
        inner = _embedded_ipv4(ip)
        if inner is not None and not is_public(str(inner)):
            return False
    return bool(ip.is_global and not ip.is_multicast)


def is_address_literal(host: str) -> bool:
    """Whether ``host`` is an IP address in any spelling a resolver accepts.

    ``inet_aton`` reads the old numeric forms too: ``0x7f.1``, ``2130706433``,
    ``017700000001`` — all ``127.0.0.1`` to the resolver, none of them an
    address to a plain parser.
    """
    name = host.strip("[]")
    try:
        ipaddress.ip_address(name)
        return True
    except ValueError:
        pass
    try:
        socket.inet_aton(name)
    except (OSError, ValueError):
        return False
    return True


async def system_resolve(host: str, port: int) -> Resolved:
    """The system resolver's addresses for ``host``, in its order."""
    try:
        infos = await asyncio.get_running_loop().getaddrinfo(
            host, port, type=socket.SOCK_STREAM, proto=socket.IPPROTO_TCP
        )
    except socket.gaierror as exc:
        raise UnresolvedHost(host) from exc
    seen: Resolved = []
    for _family, _type, _proto, _name, sockaddr in infos:
        entry = (str(sockaddr[0]), int(sockaddr[1]))
        if entry not in seen:
            seen.append(entry)
    return seen


class CheckedBackend(httpcore.AsyncNetworkBackend):
    """A network backend that connects only to checked, pinned addresses.

    ``connect_tcp`` resolves the name once, refuses it when an address is not
    public (unless ``allow_private``), and connects to the checked address
    itself; TLS still uses the name (SNI and certificate check), which the
    HTTP client passes on separately.

    ``trusted`` maps a host to the ``address:port`` it reaches, unchecked:
    the test seam's stand-in for a provider, never read from configuration.

    With a ``proxy`` every connection is a tunnel through it (module
    docstring): to the checked address, or by name where private addresses
    are allowed. ``proxy_ssl_context`` is used when the proxy itself is
    reached over HTTPS. Any other kind of proxy fails each connection.
    """

    def __init__(
        self,
        *,
        allow_private: bool,
        resolve: Resolver = system_resolve,
        trusted: Mapping[str, str] | None = None,
        proxy: httpx.Proxy | None = None,
        proxy_ssl_context: ssl.SSLContext | None = None,
    ) -> None:
        self._allow_private = allow_private
        self._resolve = resolve
        self._trusted = dict(trusted or {})
        self._inner = httpcore.AnyIOBackend()
        self._proxy = proxy
        self._proxy_ssl_context = proxy_ssl_context

    async def addresses(self, host: str, port: int) -> Resolved:
        """The checked addresses to try for ``host``, or :class:`PrivateAddress`."""
        if host in self._trusted:
            address, _, trusted_port = self._trusted[host].rpartition(":")
            return [(address.strip("[]"), int(trusted_port))]
        if is_address_literal(host):
            found: Resolved = [(host.strip("[]"), port)]
        else:
            found = await self._resolve(host, port)
        if not found:
            raise UnresolvedHost(host)
        if not self._allow_private and not all(is_public(a) for a, _ in found):
            raise PrivateAddress(host)
        return found

    async def connect_tcp(
        self,
        host: str,
        port: int,
        timeout: float | None = None,
        local_address: str | None = None,
        socket_options: Iterable[httpcore.SOCKET_OPTION] | None = None,
    ) -> httpcore.AsyncNetworkStream:
        if self._proxy is not None and self._allow_private and host not in self._trusted:
            # Nothing to hold the proxy to: it resolves the name itself.
            targets: Resolved = [(host, port)]
        else:
            targets = await self.addresses(host, port)
        last: Exception | None = None
        for address, use_port in targets:
            try:
                if self._proxy is not None:
                    return await self._tunnel(
                        self._proxy, address, use_port, timeout, local_address, socket_options
                    )
                return await self._inner.connect_tcp(
                    address,
                    use_port,
                    timeout=timeout,
                    local_address=local_address,
                    socket_options=socket_options,
                )
            except (httpcore.ConnectError, httpcore.ConnectTimeout, httpcore.ProxyError) as exc:
                last = exc
        assert last is not None
        raise last

    async def _tunnel(
        self,
        proxy: httpx.Proxy,
        host: str,
        port: int,
        timeout: float | None,
        local_address: str | None,
        socket_options: Iterable[httpcore.SOCKET_OPTION] | None,
    ) -> httpcore.AsyncNetworkStream:
        """A stream to ``host:port`` through ``proxy``'s ``CONNECT`` tunnel.

        The stream is the tunnel itself, as a direct connection would be:
        the connection pool starts TLS on it with the bound name.
        """
        if proxy.url.scheme not in ("http", "https"):
            # A SOCKS proxy, say: no tunnel this backend can hold to an address.
            raise httpcore.ProxyError(
                f"the credential gateway cannot use a {proxy.url.scheme} proxy, "
                "only an http:// or https:// one"
            )
        secure = proxy.url.scheme == "https"
        proxy_host = proxy.url.host
        proxy_port = proxy.url.port or (443 if secure else 80)
        stream = await self._inner.connect_tcp(
            proxy_host,
            proxy_port,
            timeout=timeout,
            local_address=local_address,
            socket_options=socket_options,
        )
        try:
            if secure:
                context = self._proxy_ssl_context or ssl.create_default_context()
                stream = await stream.start_tls(
                    context, server_hostname=proxy_host, timeout=timeout
                )
            authority = f"[{host}]:{port}" if ":" in host else f"{host}:{port}"
            lines = [f"CONNECT {authority} HTTP/1.1", f"Host: {authority}"]
            if proxy.raw_auth is not None:
                user, password = proxy.raw_auth
                token = base64.b64encode(user + b":" + password).decode("ascii")
                lines.append(f"Proxy-Authorization: Basic {token}")
            lines.extend(f"{name}: {value}" for name, value in proxy.headers.items())
            await stream.write(("\r\n".join(lines) + "\r\n\r\n").encode("latin-1"), timeout)
            answer = b""
            while b"\r\n\r\n" not in answer:
                piece = await stream.read(_MAX_PROXY_ANSWER, timeout)
                if not piece:
                    raise httpcore.ProxyError("the proxy closed the connection")
                answer += piece
                if len(answer) > _MAX_PROXY_ANSWER:
                    raise httpcore.ProxyError("the proxy's answer is too long")
            head, _, rest = answer.partition(b"\r\n\r\n")
            status = head.split(b"\r\n", 1)[0].split(b" ", 2)
            if (
                len(status) < 2
                or not status[0].startswith(b"HTTP/1.")
                or not status[1].isdigit()
                or not 200 <= int(status[1]) < 300
            ):
                raise httpcore.ProxyError(
                    "the proxy refused the tunnel: "
                    + head.split(b"\r\n", 1)[0][:200].decode("latin-1")
                )
            if rest:
                # The client speaks first in TLS; anything here is not the service's.
                raise httpcore.ProxyError("the proxy sent data into the tunnel before it was used")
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
        raise httpcore.ConnectError("the credential gateway connects only over TCP")

    async def sleep(self, seconds: float) -> None:
        await self._inner.sleep(seconds)


#: ``httpx``'s own default pool limits.
httpx_limits = httpx.Limits(max_connections=100, max_keepalive_connections=20)


class CheckedTransport(httpx.AsyncHTTPTransport):
    """``httpx``'s own transport, connecting through a :class:`CheckedBackend`.

    Everything but the connection is ``httpx``'s: request and response
    mapping, error mapping, the connection pool. Only the pool is built
    here, with the backend that checks and pins each connection's address;
    ``httpx``'s constructor is skipped because it would build a pool of its
    own that is never used.
    """

    def __init__(
        self,
        *,
        verify: ssl.SSLContext | bool,
        backend: CheckedBackend,
        limits: httpx.Limits = httpx_limits,
    ) -> None:
        self._pool = httpcore.AsyncConnectionPool(
            # Exactly what ``httpx.AsyncClient(verify=..., trust_env=True)``
            # trusts: certifi's roots, or SSL_CERT_FILE / SSL_CERT_DIR.
            ssl_context=httpx.create_ssl_context(verify=verify, trust_env=True),
            max_connections=limits.max_connections,
            max_keepalive_connections=limits.max_keepalive_connections,
            keepalive_expiry=limits.keepalive_expiry,
            network_backend=backend,
        )


def environment_proxy_mounts(
    verify: ssl.SSLContext | bool,
    backend: Callable[[httpx.Proxy], CheckedBackend],
) -> dict[str, httpx.AsyncBaseTransport | None]:
    """The outbound proxies the hub's environment names, as ``httpx`` mounts.

    What ``httpx`` would set up itself with ``trust_env``, which it skips
    once a transport is given: a hub behind a mandatory egress proxy keeps
    reaching its providers through it. Each proxy gets a
    :class:`CheckedTransport` whose ``backend`` (built for that proxy)
    tunnels through it, so the address check holds there too (module
    docstring). A ``None`` mount is a ``NO_PROXY`` exception: those hosts
    are connected to directly, through the client's own checked transport.
    """
    mounts: dict[str, httpx.AsyncBaseTransport | None] = {}
    proxies: Mapping[str, str | None] = httpx._utils.get_environment_proxies()  # noqa: SLF001
    for pattern, url in proxies.items():
        mounts[pattern] = (
            None
            if url is None
            else CheckedTransport(verify=verify, backend=backend(httpx.Proxy(url)))
        )
    return mounts


__all__ = [
    "CheckedBackend",
    "CheckedTransport",
    "PrivateAddress",
    "UnresolvedHost",
    "environment_proxy_mounts",
    "is_address_literal",
    "is_public",
    "system_resolve",
]
