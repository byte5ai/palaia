"""Read the knowledge graph of a running MemPalace over MCP (issue #1301).

MemPalace's ``mempalace_kg_timeline`` without ``entity`` pages through every
fact with its ``total`` (see :mod:`.mempalace_source`). What it reads is
staged as the files the guide asks for, so the import reads both alike.
"""

from __future__ import annotations

from collections.abc import AsyncIterator

from .api_live import in_files, json_item
from .live import (
    LiveImportError,
    LiveItem,
    LiveServer,
    Page,
    Progress,
    total_of,
    whole_listing,
)
from .mempalace_source import NAME, TIMELINE_TOOL

#: The most facts a page holds.
_PAGE = 100


class MemPalaceReader:
    source = NAME
    tool_sets: tuple[frozenset[str], ...] = (frozenset({TIMELINE_TOOL}),)
    example_url = "https://example.com/mempalace/mcp"

    async def read(self, server: LiveServer, progress: Progress) -> AsyncIterator[LiveItem]:
        async def fetch(_number: int, offset: int) -> Page:
            page = await server.call(TIMELINE_TOOL, {"limit": _PAGE, "offset": offset})
            facts = page.get("timeline") if isinstance(page, dict) else None
            total = total_of(page.get("total")) if isinstance(page, dict) else None
            # A page from another place would pass for the one asked for: its
            # facts have no id that tells a repeated one apart. MemPalace
            # always names the place.
            if not isinstance(facts, list) or total is None or page.get("offset") != offset:
                raise LiveImportError(
                    f"palaia could not read the facts of {server.name} completely, so it "
                    f"imported nothing rather than a part. Update MemPalace, or let your AI app "
                    f"bring the facts over."
                )
            return Page(facts, total, last=not facts or offset + len(facts) >= total)

        done = 0
        async for facts, total in whole_listing(server.name, fetch, set()):
            for group in in_files(facts):
                # One listing without a gap, however often it was read.
                page = {
                    "entity": "all",
                    "timeline": group,
                    "count": len(group),
                    "total": done + len(group),
                    "offset": done,
                    "limit": _PAGE,
                }
                yield json_item(f"kg-timeline-{done:06d}.json", page, required=len(group) > 1)
                done += len(group)
            await progress(done, max(done, total))
        if not done:
            raise LiveImportError(f"There are no facts in {server.name}.")


__all__ = ["MemPalaceReader"]
