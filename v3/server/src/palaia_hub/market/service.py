"""The one merged marketplace read model (SPEC-303 deliverable #4).

:class:`MarketService` is the single place that knows about the sources —
the curated index (palaia's official add-ons bundled with the release, or
the signed index an operator configured) and manual entries — and the only
thing SPEC-304's UI/install flows talk to. Every result is a
:class:`~palaia_hub.market.models.MarketEntry`, whichever source it came
from.

The official MCP registry is not a source (owner decision 2026-12-12,
SPEC-303): too many listings to find anything in, most of them unusable,
and its listings could steer what the package runner loads.
"""

from __future__ import annotations

import logging
from collections.abc import Callable
from dataclasses import dataclass
from typing import Any

from .curated import CuratedIndexClient, CuratedIndexResult
from .manual import ManualEntryStore
from .models import ManualEntryCreate, MarketEntry, Provenance

logger = logging.getLogger("palaia_hub.market.service")

#: A hub subsystem that cannot depend on the event bus directly reports
#: through this narrow hook instead, same pattern as
#: ``palaia_hub.stash.service.StashService.publish`` — ``app.py`` wires it
#: onto the real :class:`~palaia_hub.events.bus.EventBus` when both a
#: ``market_service`` and an ``event_bus`` are given.
PublishHook = Callable[[str, dict[str, Any]], None]


def unknown_entry_message(entry_id: str) -> str:
    """What palaia says about an id no source lists — a typo, an entry that
    was removed, or a server from the public MCP registry, which palaia no
    longer offers."""
    return (
        f"palaia's marketplace has no add-on {entry_id!r}. It offers palaia's official "
        "add-ons, the reviewed list this server follows if it has one, and servers "
        "added here by hand; it does not offer servers from the public MCP registry. "
        "To use another MCP server, add it by hand with its address: an AI app you "
        "allowed to manage palaia (AI apps › Manage palaia) can do that for you."
    )


@dataclass(frozen=True, slots=True)
class MarketSearchResult:
    entries: tuple[MarketEntry, ...]
    stale: bool
    #: Per-source honest notes (empty string when that source had none),
    #: e.g. {"curated": "serving last verified copy"}.
    notes: dict[str, str]


class MarketService:
    """Merges the curated index and manual entries into one API."""

    def __init__(
        self,
        *,
        curated_client: CuratedIndexClient,
        manual_store: ManualEntryStore,
    ) -> None:
        self.curated_client = curated_client
        self.manual_store = manual_store
        #: Set by ``app.py`` to bridge ``market.index.updated`` onto the
        #: hub's real event bus; a no-op default keeps this service usable
        #: standalone (tests, scripts) with no bus at all.
        self.publish: PublishHook = lambda event, data: None

    async def search(
        self, query: str = "", *, source: Provenance | None = None
    ) -> MarketSearchResult:
        """Search across whichever sources ``source`` selects (all of them
        when omitted), merged into one list, one shape."""
        entries: list[MarketEntry] = []
        stale = False
        notes: dict[str, str] = {}

        if source in (None, "curated"):
            curated = await self.curated_client.fetch()
            entries.extend(curated.entries)
            if curated.warning and not curated.stale:
                # Issue #409: "no index configured" is a note, not staleness.
                notes["curated"] = curated.warning
            if curated.stale:
                stale = True
                notes["curated"] = curated.warning or "serving last verified copy"

        if source in (None, "manual"):
            entries.extend(self.manual_store.list())

        if query:
            needle = query.lower()
            entries = [
                e for e in entries if needle in e.name.lower() or needle in e.one_liner.lower()
            ]

        return MarketSearchResult(entries=tuple(entries), stale=stale, notes=notes)

    async def get_entry(
        self, entry_id: str, *, curated: CuratedIndexResult | None = None
    ) -> MarketEntry | None:
        """Look up one entry by id, checking manual, then curated (a
        REST-created override could in principle shadow a curated id;
        checking manual first makes that deterministic). ``None`` for an id
        no source lists — :func:`unknown_entry_message` says why.

        ``curated`` lets a caller resolving *many* ids in one request
        (``GET /api/market/installed``) hand over one already-fetched
        index instead of asking the client once per id (issue #321).
        """
        manual = self.manual_store.get(entry_id)
        if manual is not None:
            return manual

        if curated is None:
            curated = await self.curated_client.fetch()
        for entry in curated.entries:
            if entry.id == entry_id:
                return entry
        return None

    async def refresh_curated_index(self) -> None:
        """Force a curated-index fetch and emit ``market.index.updated``
        (SPEC-303 deliverable #5) with the outcome, whether fresh or a
        refused/offline fallback — the event names both cases honestly."""
        result = await self.curated_client.fetch(force=True)
        self.publish(
            "market.index.updated",
            {
                "generated_at": result.generated_at,
                "entry_count": len(result.entries),
                "stale": result.stale,
                "warning": result.warning,
            },
        )

    def add_manual_entry(self, payload: ManualEntryCreate) -> MarketEntry:
        return self.manual_store.add(payload)


__all__ = ["MarketSearchResult", "MarketService", "PublishHook", "unknown_entry_message"]
