"""Read the knowledge graph of a running MemPalace over MCP (issue #1301).

MemPalace's ``mempalace_kg_timeline`` without ``entity`` pages through every
fact with its ``total`` (see :mod:`.mempalace_source`). Each page is staged
as the file the guide asks for, so the import reads both alike.
"""

from __future__ import annotations

import json
from collections.abc import AsyncIterator
from typing import Any

from .api_live import json_item
from .live import LiveImportError, LiveItem, LiveServer, Page, Progress, whole_listing
from .mempalace_source import NAME, TIMELINE_TOOL

#: The most facts a page holds.
_PAGE = 100


class MemPalaceReader:
    source = NAME
    tool_sets: tuple[frozenset[str], ...] = (frozenset({TIMELINE_TOOL}),)
    example_url = "https://example.com/mempalace/mcp"

    async def _pages(self, server: LiveServer) -> AsyncIterator[Page]:
        offset = 0
        while True:
            page = await server.call(TIMELINE_TOOL, {"limit": _PAGE, "offset": offset})
            facts = page.get("timeline") if isinstance(page, dict) else None
            total = page.get("total") if isinstance(page, dict) else None
            if (
                not isinstance(facts, list)
                or not isinstance(total, int)
                or (not facts and offset < total)
            ):
                raise LiveImportError(
                    f"palaia could not read the facts of {server.name} completely, so it "
                    f"imported nothing rather than a part. Update MemPalace, or let your AI app "
                    f"bring the facts over."
                )
            # Checked right here: the same fact may be listed twice.
            yield Page(facts, None, page)
            offset += len(facts)
            if offset >= total:
                return

    async def read(self, server: LiveServer, progress: Progress) -> AsyncIterator[LiveItem]:
        read = 0
        async for page in whole_listing(server.name, lambda: self._pages(server), _fact):
            facts = page.records
            if facts:
                # Counted by palaia: the positions of a listing that changed
                # while it was read would name gaps that are none.
                document = {
                    **page.answer,
                    "timeline": facts,
                    "offset": read,
                    "count": len(facts),
                    "total": read + len(facts),
                }
                yield json_item(f"kg-timeline-{read:06d}.json", document)
            read += len(facts)
            await progress(read, max(read, page.answer["total"]))
        if not read:
            raise LiveImportError(f"There are no facts in {server.name}.")


def _fact(fact: Any) -> str:
    """What tells one fact from another: they come without an id."""
    return json.dumps(fact, sort_keys=True, ensure_ascii=False)


__all__ = ["MemPalaceReader"]
