"""Does a registry listing's address answer palaia without a sign-in? (issue #735)

About half of the registry's remote servers answer an MCP ``initialize``
with ``401``: they want an OAuth sign-in, which palaia cannot do for an
upstream (SPEC-302 non-goal). Nothing in the listing says so, so when the
owner opens such an entry, palaia asks that one server, the way its own
upstream client would, and refuses the install when it wants a sign-in.
Browsing never contacts a listed server.

Every check is bounded and safe to run from a dashboard request:

- **Public addresses only.** Registry content is unverified, so an address
  that is or resolves to loopback, a private network, link-local (cloud
  metadata) or any other non-global address is never contacted. Every
  request goes to an address checked that way, never to the name: the name
  travels in the ``Host`` header and in TLS (SNI and the certificate
  check), so a name that resolves elsewhere a moment later (DNS rebinding)
  cannot point a request at the hub's own network. A redirect is followed
  only to another public address, checked again.
- **Bounded.** Each request has a timeout and no answer's body is read,
  the one that ends the session included.
- **Cached.** A result is kept on disk (a day when the server answered,
  five minutes when it did not, so a passing outage can be retried), so
  opening an entry again does not contact its server again.
"""

from __future__ import annotations

import asyncio
import ipaddress
import logging
import os
import socket
from collections.abc import Awaitable, Callable
from dataclasses import dataclass
from http.cookiejar import CookieJar, DefaultCookiePolicy
from pathlib import Path
from typing import Any
from urllib.parse import urljoin, urlsplit

import fastmcp
import httpx

from ..registry.cache import DiskCache

logger = logging.getLogger("palaia_hub.market.reachability")

OK_TTL_SECONDS = 24 * 3600.0
FAIL_TTL_SECONDS = 300.0
DEFAULT_TIMEOUT_SECONDS = 5.0
MAX_REDIRECTS = 3

_INITIALIZE = {
    "jsonrpc": "2.0",
    "id": 1,
    "method": "initialize",
    "params": {
        "protocolVersion": "2025-06-18",
        "capabilities": {},
        "clientInfo": {"name": "palaia", "version": "marketplace-check"},
    },
}
_HEADERS = {
    "Content-Type": "application/json",
    "Accept": "application/json, text/event-stream",
}

Resolver = Callable[[str, int], Awaitable[list[str]]]


@dataclass(frozen=True, slots=True)
class ReachResult:
    usable: bool
    #: Why not, in plain words ("" when usable).
    reason: str = ""


async def _system_resolver(host: str, port: int) -> list[str]:
    infos = await asyncio.get_running_loop().getaddrinfo(
        host, port, type=socket.SOCK_STREAM, proto=socket.IPPROTO_TCP
    )
    return [str(info[4][0]) for info in infos]


def _is_public(address: str) -> bool:
    try:
        ip = ipaddress.ip_address(address.split("%", 1)[0])
    except ValueError:
        return False
    if isinstance(ip, ipaddress.IPv6Address) and ip.ipv4_mapped is not None:
        ip = ip.ipv4_mapped
    return ip.is_global and not ip.is_multicast


def _configured_proxy_url() -> str | None:
    """The proxy the hub's environment names, read as fastmcp's own fetcher
    reads it: ``HTTPS_PROXY``, else ``ALL_PROXY``, no ``NO_PROXY`` matching."""
    for name in ("HTTPS_PROXY", "https_proxy", "ALL_PROXY", "all_proxy"):
        value = os.environ.get(name)
        if value:
            return value
    return None


class RemoteReachability:
    """Checks, with a cache, whether remote MCP servers answer palaia."""

    def __init__(
        self,
        *,
        cache_dir: Path,
        client: httpx.AsyncClient | None = None,
        timeout_seconds: float = DEFAULT_TIMEOUT_SECONDS,
        resolver: Resolver | None = None,
    ) -> None:
        self._cache = DiskCache(cache_dir)
        self._owns_client = client is None
        # Behind an egress proxy the hub is told to trust (the setting the
        # README names for proxied hubs, the one fastmcp's own fetcher
        # follows): the proxy resolves names and decides what may be reached,
        # so a request names the server, not an address checked here, and
        # goes through the configured proxy or fails.
        self._trust_proxy = bool(fastmcp.settings.ssrf_trust_proxy)
        self._proxy = _configured_proxy_url() if self._trust_proxy else None
        # No cookie jar: a request names the checked address, which many hosts
        # can share, so a jar would hand one server's cookies to another.
        self._client = client or httpx.AsyncClient(
            timeout=timeout_seconds,
            follow_redirects=False,
            cookies=CookieJar(policy=DefaultCookiePolicy(allowed_domains=[])),
            proxy=self._proxy,
        )
        self._timeout = timeout_seconds
        self._resolve = resolver or _system_resolver

    async def aclose(self) -> None:
        if self._owns_client:
            await self._client.aclose()

    def cached(self, url: str) -> ReachResult | None:
        entry = self._cache.get(f"reach:{url}")
        if entry is None or not isinstance(entry.payload, dict):
            return None
        usable = bool(entry.payload.get("usable"))
        ttl = OK_TTL_SECONDS if usable else FAIL_TTL_SECONDS
        if entry.age_seconds >= ttl:
            return None
        return ReachResult(usable=usable, reason=str(entry.payload.get("reason", "")))

    async def check(self, url: str) -> ReachResult:
        cached = self.cached(url)
        if cached is not None:
            return cached
        try:
            result = await asyncio.wait_for(self._probe(url), timeout=self._timeout * 2)
        except TimeoutError:
            result = ReachResult(False, "it did not answer in time.")
        self._cache.set(f"reach:{url}", {"usable": result.usable, "reason": result.reason})
        return result

    async def _public(self, url: str) -> list[str] | str:
        """The addresses ``url`` may be contacted at, else the reason not."""
        parts = urlsplit(url)
        if parts.scheme not in ("https", "http") or not parts.hostname:
            return "its address is not a web address."
        port = parts.port or (443 if parts.scheme == "https" else 80)
        try:
            addresses = await self._resolve(parts.hostname, port)
        except (OSError, UnicodeError):
            return "its address does not resolve."
        if not addresses or not all(_is_public(a) for a in addresses):
            return "its address is not on the public internet."
        return list(dict.fromkeys(addresses))

    async def _targets(self, url: str) -> list[str] | None | str:
        """What to connect to: checked addresses, ``None`` for the name
        itself through the trusted proxy, or the reason not."""
        if not self._trust_proxy:
            return await self._public(url)
        parts = urlsplit(url)
        if parts.scheme not in ("https", "http") or not parts.hostname:
            return "its address is not a web address."
        return None

    async def _probe(self, url: str) -> ReachResult:
        current = url
        if self._trust_proxy and self._proxy is None:
            return ReachResult(
                False,
                "this palaia is set to use a proxy for outgoing connections, "
                "but no proxy address is configured.",
            )
        for _ in range(MAX_REDIRECTS + 1):
            addresses = await self._targets(current)
            if isinstance(addresses, str):
                return ReachResult(False, addresses)
            try:
                address, status, headers = await self._send(
                    "POST", current, addresses, json=_INITIALIZE, headers=_HEADERS
                )
            except httpx.HTTPError as exc:
                return ReachResult(False, f"it could not be reached ({type(exc).__name__}).")
            location = headers.get("location")
            if status in (307, 308) and location:
                current = urljoin(current, location)
                continue
            if 200 <= status < 300:
                session = headers.get("mcp-session-id")
                if session:
                    await self._end_session(current, address, session)
                return ReachResult(True)
            if status in (401, 403):
                return ReachResult(False, "it needs a sign-in palaia cannot do yet.")
            return ReachResult(False, f"it answered HTTP {status}.")
        return ReachResult(False, "it redirects too often.")

    async def _send(
        self,
        method: str,
        url: str,
        addresses: list[str] | None,
        *,
        headers: dict[str, str],
        json: Any = None,
    ) -> tuple[str, int, httpx.Headers]:
        """Send one request to the first of ``addresses`` that connects.

        The connection goes to the checked address itself, never to the
        name in ``url``; the name travels in the ``Host`` header and in TLS,
        where it is what the certificate is checked against. Only a failed
        connection moves on to the next address: nothing was sent there.
        No redirect is followed and the answer's body is not read: leaving
        the stream closes it unread. Returns the address that answered, the
        status and the headers.
        """
        target = httpx.URL(url)
        if addresses is None:
            # Through the trusted proxy, by name.
            async with self._client.stream(
                method,
                target,
                json=json,
                headers=headers,
                timeout=self._timeout,
                follow_redirects=False,
            ) as response:
                return target.host, response.status_code, response.headers
        name = {"Host": target.netloc.decode("ascii")}
        tls = {"sni_hostname": target.raw_host.decode("ascii")}

        async def at(address: str, timeout: httpx.Timeout) -> tuple[str, int, httpx.Headers]:
            async with self._client.stream(
                method,
                target.copy_with(host=address),
                json=json,
                headers={**headers, **name},
                extensions=tls,
                timeout=timeout,
                follow_redirects=False,
            ) as response:
                return address, response.status_code, response.headers

        # Addresses that do not answer must not use up the whole time: each but
        # the last waits only its share of one timeout to connect (a name with
        # several unreachable IPv6 addresses still reaches its IPv4 one).
        *others, last = addresses
        short = httpx.Timeout(self._timeout, connect=self._timeout / len(addresses))
        for address in others:
            try:
                return await at(address, short)
            except (httpx.ConnectError, httpx.ConnectTimeout):
                continue
        return await at(last, httpx.Timeout(self._timeout))

    async def _end_session(self, url: str, address: str, session: str) -> None:
        """Close the session the check opened, as a polite client would,
        at the address that opened it."""
        try:
            await self._send(
                "DELETE",
                url,
                None if self._trust_proxy else [address],
                headers={"mcp-session-id": session},
            )
        except httpx.HTTPError:
            pass


__all__ = ["ReachResult", "RemoteReachability"]
