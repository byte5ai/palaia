"""Does a registry listing's address answer palaia without a sign-in? (issue #735)

About half of the registry's remote servers answer an MCP ``initialize``
with ``401``: they want an OAuth sign-in, which palaia cannot do for an
upstream (SPEC-302 non-goal). Nothing in the listing says so, so the
marketplace asks the server itself, the way palaia's own upstream client
would, and hides it when it does not answer.

Every check is bounded and safe to run from a dashboard request:

- **Public addresses only.** Registry content is unverified, so an address
  that is or resolves to loopback, a private network, link-local (cloud
  metadata) or any other non-global address is never contacted. A redirect
  is followed only to another public address.
- **Bounded.** Each request has a timeout, the body is never read, and a
  batch stops at a deadline: whatever has not answered by then is hidden
  this time and checked again next time.
- **Cached.** A result is kept on disk (a day when the server answered, a
  few hours when it did not), so browsing does not contact the same
  servers again and again.
"""

from __future__ import annotations

import asyncio
import ipaddress
import logging
import socket
import time
from collections.abc import Awaitable, Callable, Iterable
from dataclasses import dataclass
from pathlib import Path
from urllib.parse import urljoin, urlsplit

import httpx

from ..registry.cache import DiskCache

logger = logging.getLogger("palaia_hub.market.reachability")

OK_TTL_SECONDS = 24 * 3600.0
FAIL_TTL_SECONDS = 6 * 3600.0
DEFAULT_TIMEOUT_SECONDS = 5.0
DEFAULT_CONCURRENCY = 32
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


class RemoteReachability:
    """Checks, with a cache, whether remote MCP servers answer palaia."""

    def __init__(
        self,
        *,
        cache_dir: Path,
        client: httpx.AsyncClient | None = None,
        timeout_seconds: float = DEFAULT_TIMEOUT_SECONDS,
        concurrency: int = DEFAULT_CONCURRENCY,
        resolver: Resolver | None = None,
    ) -> None:
        self._cache = DiskCache(cache_dir)
        self._owns_client = client is None
        self._client = client or httpx.AsyncClient(timeout=timeout_seconds, follow_redirects=False)
        self._timeout = timeout_seconds
        self._semaphore = asyncio.Semaphore(concurrency)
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
        async with self._semaphore:
            try:
                result = await asyncio.wait_for(self._probe(url), timeout=self._timeout * 2)
            except TimeoutError:
                result = ReachResult(False, "it did not answer in time.")
        self._cache.set(f"reach:{url}", {"usable": result.usable, "reason": result.reason})
        return result

    async def check_many(self, urls: Iterable[str], *, deadline: float) -> dict[str, ReachResult]:
        """Check every address; those not done by ``deadline`` (a
        ``time.monotonic()`` value) are left out of the result, unchecked
        and uncached, so the caller hides them this time only."""
        unique = list(dict.fromkeys(urls))
        results: dict[str, ReachResult] = {}
        pending: dict[asyncio.Task[ReachResult], str] = {}
        for url in unique:
            hit = self.cached(url)
            if hit is not None:
                results[url] = hit
            else:
                pending[asyncio.ensure_future(self.check(url))] = url
        if pending:
            remaining = max(0.0, deadline - time.monotonic())
            done, not_done = await asyncio.wait(pending, timeout=remaining)
            for task in not_done:
                task.cancel()
            for task in done:
                if not task.cancelled() and task.exception() is None:
                    results[pending[task]] = task.result()
        return results

    async def _public(self, url: str) -> str | None:
        """``None`` when ``url`` may be contacted, else the reason not."""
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
        return None

    async def _probe(self, url: str) -> ReachResult:
        current = url
        for _ in range(MAX_REDIRECTS + 1):
            refusal = await self._public(current)
            if refusal:
                return ReachResult(False, refusal)
            try:
                async with self._client.stream(
                    "POST", current, json=_INITIALIZE, headers=_HEADERS, timeout=self._timeout
                ) as response:
                    status = response.status_code
                    location = response.headers.get("location")
                    session = response.headers.get("mcp-session-id")
            except httpx.HTTPError as exc:
                return ReachResult(False, f"it could not be reached ({type(exc).__name__}).")
            if status in (307, 308) and location:
                current = urljoin(current, location)
                continue
            if 200 <= status < 300:
                if session:
                    await self._end_session(current, session)
                return ReachResult(True)
            if status in (401, 403):
                return ReachResult(False, "it needs a sign-in palaia cannot do yet.")
            return ReachResult(False, f"it answered HTTP {status}.")
        return ReachResult(False, "it redirects too often.")

    async def _end_session(self, url: str, session: str) -> None:
        """Close the session the check opened, as a polite client would."""
        try:
            await self._client.delete(
                url, headers={"mcp-session-id": session}, timeout=self._timeout
            )
        except httpx.HTTPError:
            pass


__all__ = ["ReachResult", "RemoteReachability"]
