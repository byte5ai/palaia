"""Read the knowledge graph of a running MemPalace over MCP (issue #1301).

MemPalace's ``mempalace_kg_timeline`` without ``entity`` pages through every
fact with its ``total`` (see :mod:`.mempalace_source`). Each page is staged
as the file the guide asks for, so the import reads both alike.
"""

from __future__ import annotations

import json
from collections.abc import AsyncIterator

from .live import LiveImportError, LiveItem, LiveServer, Progress
from .mempalace_source import NAME, TIMELINE_TOOL

#: The most facts a page holds.
_PAGE = 100


class MemPalaceReader:
    source = NAME
    tool_sets: tuple[frozenset[str], ...] = (frozenset({TIMELINE_TOOL}),)
    example_url = "https://example.com/mempalace/mcp"

    async def read(self, server: LiveServer, progress: Progress) -> AsyncIterator[LiveItem]:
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
            if not total:
                raise LiveImportError(f"There are no facts in {server.name}.")
            if facts:
                yield LiveItem(
                    f"kg-timeline-{offset:06d}.json",
                    content=json.dumps(page, ensure_ascii=False, indent=2).encode(),
                    required=True,
                )
            offset += len(facts)
            await progress(min(offset, total), total)
            if offset >= total:
                return


__all__ = ["MemPalaceReader"]
