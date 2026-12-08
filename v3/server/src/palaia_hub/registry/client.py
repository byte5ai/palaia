"""Client for the official MCP registry (SPEC-303 deliverable #1).

Talks to ``registry.modelcontextprotocol.io``'s API v0.1 — **frozen**, per
``v3/research/mcp-landscape-2026.md`` §4 ("no breaking changes" since
2025-10-24) — using its ``GET /v0/servers`` (search/list) and
``GET /v0/servers/{name}/versions/latest`` (detail) endpoints.

Three properties this SPEC requires, all here:

1. **Never hangs.** Every request carries both a connect and a total
   timeout (``timeout_seconds``); a slow/dead registry fails fast, never
   leaves a dashboard request hanging.
2. **Size-capped.** A response body over ``max_bytes`` is rejected as if
   the fetch had failed — a misbehaving or compromised registry cannot
   make the hub buffer an unbounded body.
3. **Cached with honest staleness.** Every successful fetch is written to
   an on-disk :class:`~palaia_hub.registry.cache.DiskCache` keyed by the
   exact request URL. A fresh within-TTL cache hit is served without a
   network round-trip; a fetch that fails outright (offline, timeout,
   5xx) falls back to whatever is cached, however old, marked ``stale``
   and ``offline`` with the reason named — never a hang, never a silent
   empty result when a cache exists.
"""

from __future__ import annotations

import dataclasses
import logging
import time
from pathlib import Path
from typing import Any
from urllib.parse import quote

import httpx

from ..config import palaia_home
from ..security.bounded_fetch import ResponseTooLargeError, get_bounded
from .cache import DiskCache
from .models import RegistrySearchResult, RegistryServer

logger = logging.getLogger("palaia_hub.registry.client")

DEFAULT_BASE_URL = "https://registry.modelcontextprotocol.io"
DEFAULT_TTL_SECONDS = 3600.0
DEFAULT_TIMEOUT_SECONDS = 8.0
DEFAULT_MAX_BYTES = 5 * 1024 * 1024
CACHE_RELATIVE_PATH = "registry_cache"


class RegistryOfflineError(RuntimeError):
    """Raised only when there is truly nothing to serve: the fetch failed
    and no cached copy — fresh or stale — exists for this request."""


def _server_from_raw(raw: dict[str, Any]) -> RegistryServer:
    server = raw.get("server", raw)
    meta = raw.get("_meta", {})
    official = meta.get("io.modelcontextprotocol.registry/official", {})
    server_id = str(official.get("id") or server.get("id") or server.get("name") or "")
    return RegistryServer(
        id=server_id,
        name=str(server.get("name", server_id)),
        description=str(server.get("description", "")),
        version=server.get("version"),
        raw=raw,
    )


def _payload_items(payload: Any) -> tuple[list[Any], str | None]:
    """A cached payload: the item list plus the next-page cursor. Caches
    written before issue #735 hold the bare list."""
    if isinstance(payload, dict):
        items = payload.get("servers")
        cursor = payload.get("next_cursor")
        return (items if isinstance(items, list) else []), (str(cursor) if cursor else None)
    return (payload if isinstance(payload, list) else []), None


def _is_latest(server: RegistryServer) -> bool:
    meta = server.raw.get("_meta", {}) if isinstance(server.raw, dict) else {}
    official = meta.get("io.modelcontextprotocol.registry/official", {})
    return bool(isinstance(official, dict) and official.get("isLatest"))


def _one_per_server(servers: tuple[RegistryServer, ...]) -> tuple[RegistryServer, ...]:
    """Keep one entry per server id: the one the registry marks latest, else
    the first seen. The registry lists every published version of a server
    as its own item, and the marketplace showed each of them as a separate
    add-on with the same name."""
    chosen: dict[str, RegistryServer] = {}
    for server in servers:
        current = chosen.get(server.id)
        if current is None or (_is_latest(server) and not _is_latest(current)):
            chosen[server.id] = server
    return tuple(chosen.values())


class RegistryClient:
    """Search/detail against the official registry, cached and capped."""

    def __init__(
        self,
        *,
        base_url: str = DEFAULT_BASE_URL,
        client: httpx.AsyncClient | None = None,
        cache_dir: Path | None = None,
        ttl_seconds: float = DEFAULT_TTL_SECONDS,
        timeout_seconds: float = DEFAULT_TIMEOUT_SECONDS,
        max_bytes: int = DEFAULT_MAX_BYTES,
    ) -> None:
        self.base_url = base_url.rstrip("/")
        self._owns_client = client is None
        self._client = client or httpx.AsyncClient(timeout=timeout_seconds)
        self._cache = DiskCache(cache_dir or (palaia_home() / CACHE_RELATIVE_PATH))
        self.ttl_seconds = ttl_seconds
        self.timeout_seconds = timeout_seconds
        self.max_bytes = max_bytes

    async def aclose(self) -> None:
        if self._owns_client:
            await self._client.aclose()

    async def _fetch(
        self, path: str, params: dict[str, Any], *, single: bool = False
    ) -> RegistrySearchResult:
        cache_key = f"{self.base_url}{path}?{sorted(params.items())}"
        cached = self._cache.get(cache_key)
        if cached is not None and cached.age_seconds < self.ttl_seconds:
            cached_items, cached_cursor = _payload_items(cached.payload)
            return RegistrySearchResult(
                servers=tuple(_server_from_raw(item) for item in cached_items),
                stale=False,
                offline=False,
                fetched_at=cached.fetched_at,
                next_cursor=cached_cursor,
            )

        try:
            response = await get_bounded(
                self._client,
                f"{self.base_url}{path}",
                params=params,
                timeout=self.timeout_seconds,
                max_bytes=self.max_bytes,
            )
        except ResponseTooLargeError as exc:
            return self._fallback(cached, cache_key, str(exc))
        except httpx.TimeoutException:
            return self._fallback(cached, cache_key, f"timed out after {self.timeout_seconds:.0f}s")
        except httpx.RequestError as exc:
            return self._fallback(cached, cache_key, f"network error: {exc}")

        if response.status_code == 404:
            # A definitive "no such server" — not an outage, so it is never
            # a fallback candidate; the caller (RegistryClient.detail) turns
            # this empty result into `None` rather than raising.
            return RegistrySearchResult(
                servers=(), stale=False, offline=False, fetched_at=time.time()
            )
        if response.status_code >= 400:
            return self._fallback(
                cached, cache_key, f"registry answered HTTP {response.status_code}"
            )

        try:
            body = response.json()
        except ValueError:
            return self._fallback(cached, cache_key, "registry returned invalid JSON")

        cursor: str | None = None
        if single:
            items = [] if not isinstance(body, dict) else [body]
        elif isinstance(body, dict):
            items = body.get("servers") or []
            metadata = body.get("metadata")
            if isinstance(metadata, dict) and metadata.get("nextCursor"):
                cursor = str(metadata["nextCursor"])
        else:
            items = body if isinstance(body, list) else []
        now = time.time()
        self._cache.set(cache_key, {"servers": items, "next_cursor": cursor}, fetched_at=now)
        servers = tuple(_server_from_raw(item) for item in items)
        return RegistrySearchResult(
            servers=servers, stale=False, offline=False, fetched_at=now, next_cursor=cursor
        )

    def _fallback(self, cached: Any, cache_key: str, reason: str) -> RegistrySearchResult:
        if cached is None:
            logger.warning("registry unreachable and no cache for %s: %s", cache_key, reason)
            raise RegistryOfflineError(reason)
        logger.warning(
            "registry unreachable, serving cached copy from %.0fs ago: %s",
            cached.age_seconds,
            reason,
        )
        items, cursor = _payload_items(cached.payload)
        return RegistrySearchResult(
            servers=tuple(_server_from_raw(item) for item in items),
            stale=True,
            offline=True,
            fetched_at=cached.fetched_at,
            note=reason,
            next_cursor=cursor,
        )

    async def search(
        self, query: str = "", *, limit: int = 30, cursor: str | None = None
    ) -> RegistrySearchResult:
        # `version=latest`: one item per server instead of one per published
        # version. Deduplicated again below, for a cache written before this
        # parameter or a registry that ignores it.
        params: dict[str, Any] = {"limit": limit, "version": "latest"}
        if query:
            params["search"] = query
        if cursor:
            params["cursor"] = cursor
        result = await self._fetch("/v0/servers", params)
        return dataclasses.replace(result, servers=_one_per_server(result.servers))

    async def detail(self, server_id: str) -> RegistryServer | None:
        # Issue #397: an id containing `/` or `?` must not rewrite the path.
        # Issue #735: the registry answers one server's latest listing at
        # `/v0/servers/{name}/versions/latest`; `/v0/servers/{name}` is 404.
        result = await self._fetch(
            f"/v0/servers/{quote(server_id, safe='')}/versions/latest", {}, single=True
        )
        if not result.servers:
            return None
        return result.servers[0]


__all__ = [
    "DEFAULT_BASE_URL",
    "DEFAULT_MAX_BYTES",
    "DEFAULT_TIMEOUT_SECONDS",
    "DEFAULT_TTL_SECONDS",
    "RegistryClient",
    "RegistryOfflineError",
]
