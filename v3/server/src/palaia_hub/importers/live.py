"""Importing directly from a running service, without an export file (issue #1301).

Two kinds of services can be read: an MCP server palaia is connected to
(this module, :func:`readers`) and a service's own HTTP API, reached with an
access key (:mod:`.api_live`, :func:`api_readers`).

A live import differs from a file import only in how its files arrive: a
:class:`LiveReader` lists everything a connected server holds and reads it
item by item, and the import job stages what it reads as the files the
source's export would have had. Preview, apply, resume and report are the
ones of every import job (:mod:`.jobs`).

Three rules every reader keeps:

- **Read-only.** A reader names the tools it calls (:attr:`LiveReader.tool_sets`)
  and :class:`LiveServer` refuses any other one, so an import can never
  write to the source.
- **Complete or not at all.** A reader lists through a tool that names every
  item, never through a search, and checks the listing against the count the
  service gives. A listing it cannot read, or that does not add up, raises
  :class:`LiveImportError` and the job stages nothing: a part never passes
  for the whole.
- **One bad item is reported, not fatal.** An item the service lists but does
  not hand over becomes a skipped item with its reason.

The answers are untrusted input: paths and contents pass the same checks as
a file from a zip (:func:`~.items.make_item`), done by the job.
"""

from __future__ import annotations

import asyncio
import json
import logging
from collections.abc import AsyncIterator, Awaitable, Callable, Iterable, Mapping
from contextlib import AbstractAsyncContextManager
from dataclasses import dataclass, field
from datetime import datetime
from typing import TYPE_CHECKING, Any, Protocol

if TYPE_CHECKING:
    from .api_live import ApiReader

logger = logging.getLogger("palaia_hub.importers.live")

#: How often one call is tried when the connection fails (not when the
#: service answers with an error: that answer is final).
CALL_ATTEMPTS = 3
#: Seconds before the second and the third attempt.
RETRY_DELAYS = (1.0, 4.0)
#: Items read at the same time.
READ_CONCURRENCY = 4
#: How often a listing is read again when entries came or went meanwhile.
MAX_ROUNDS = 5


class LiveImportError(ValueError):
    """A live import that cannot go on, with what to do, for the user."""


class ToolAnswerError(LiveImportError):
    """The service answered a call with an error (asking again is no use)."""


@dataclass(frozen=True, slots=True)
class LiveItem:
    """One item read: its content under the path the export would use, or
    why it could not be read."""

    path: str
    content: bytes | None = None
    mtime: datetime | None = None
    reason: str = ""
    #: A file that holds many entries: one the import cannot take ends the
    #: reading, instead of being left out with a line in the report.
    required: bool = False


#: Calls one tool: ``(name, arguments)`` -> its result as plain data. Raises
#: :class:`ToolAnswerError` when the service answers with an error, anything
#: else when the connection failed.
CallTool = Callable[[str, dict[str, Any]], Awaitable[Any]]


@dataclass
class LiveServer:
    """A connected server as a reader sees it: named, read-only."""

    name: str
    call_tool: CallTool
    #: Every tool the server offers, with the names of its arguments.
    offered: Mapping[str, frozenset[str]]
    #: The tools the reader may call; set by :func:`open_reader`.
    allowed: frozenset[str] = field(default_factory=frozenset)

    def accepts(self, tool: str, argument: str) -> bool:
        return argument in self.offered.get(tool, frozenset())

    async def call(self, tool: str, arguments: dict[str, Any]) -> Any:
        """The tool's answer; a failed connection is tried again."""
        if tool not in self.allowed:
            raise AssertionError(f"{tool!r} is not one of this reader's tools")
        for attempt in range(CALL_ATTEMPTS):
            try:
                return await self.call_tool(tool, arguments)
            except LiveImportError:
                raise
            except Exception as exc:  # noqa: BLE001 - any transport failure
                if attempt + 1 == CALL_ATTEMPTS:
                    raise LiveImportError(
                        f"The connection to {self.name} failed while palaia was reading from "
                        f"it ({type(exc).__name__}). Nothing was imported. Check that it is "
                        f"running, then check again."
                    ) from exc
                logger.warning("live import: %s failed (%s), trying again", tool, type(exc))
                await asyncio.sleep(RETRY_DELAYS[attempt])
        raise AssertionError("unreachable")


#: Tells the job how far the reading is: items read, items in all.
Progress = Callable[[int, int], Awaitable[None]]


class LiveReader(Protocol):
    """Reads one kind of service completely."""

    #: The import source that maps what this reader delivers.
    source: str
    #: The tools it calls, all of them read-only: one set per generation of
    #: the service. A server that offers a whole set is taken for this kind
    #: of service, the first one that fits is used.
    tool_sets: tuple[frozenset[str], ...]
    #: An address to show as an example.
    example_url: str

    def read(self, server: LiveServer, progress: Progress) -> AsyncIterator[LiveItem]: ...


#: Opens a connection to the outside server with this key.
Connect = Callable[[str], AbstractAsyncContextManager[LiveServer]]


def readers() -> dict[str, LiveReader]:
    """Every reader of an MCP server by the name of its import source."""
    from .basic_memory_live import BasicMemoryReader
    from .mempalace_live import MemPalaceReader

    return {reader.source: reader for reader in (BasicMemoryReader(), MemPalaceReader())}


def api_readers() -> dict[str, ApiReader]:
    """Every reader that uses a service's HTTP API (:mod:`.api_live`), by
    the name of its import source."""
    from .api_readers import READERS

    return {reader.source: reader for reader in READERS}


def get_reader(source: str) -> LiveReader:
    reader = readers().get(source)
    if reader is None:
        raise LiveImportError(
            f"palaia cannot read {source!r} directly from a running service. "
            f"Import its export file instead."
        )
    return reader


def tools_for(reader: LiveReader, offered: Iterable[str]) -> frozenset[str] | None:
    """The reader's tools for a server that offers these; ``None``: it is
    not the kind of service the reader reads."""
    names = set(offered)
    return next((tools for tools in reader.tool_sets if tools <= names), None)


def open_reader(source: str, server: LiveServer) -> LiveReader:
    """The reader for ``source``, with ``server`` limited to its tools."""
    reader = get_reader(source)
    tools = tools_for(reader, server.offered)
    if tools is None:
        missing = sorted(reader.tool_sets[0] - set(server.offered))
        raise LiveImportError(
            f"{server.name} does not offer what palaia needs to read it ({', '.join(missing)}). "
            f"Check that the address belongs to the tool you chose and that the tool is up to date."
        )
    server.allowed = tools
    return reader


def plain_result(structured: Any, text: str) -> Any:
    """A tool result as plain data: the structured answer (without the
    ``{"result": ...}`` a server wraps a bare value in), else its text.
    Either is read as JSON when it is a text that holds JSON."""
    answer = text if structured is None else structured
    if isinstance(answer, dict) and set(answer) == {"result"}:
        answer = answer["result"]
    if isinstance(answer, str):
        try:
            return json.loads(answer)
        except ValueError:
            return answer
    return answer


@dataclass(frozen=True, slots=True)
class Page:
    """One page of a listing, as the service answered it."""

    records: list[Any]
    #: How many entries the service counts; ``None`` when it does not say.
    total: Any = None
    answer: Mapping[str, Any] = field(default_factory=dict)


def _identity(record: Any) -> str:
    """What tells one record from another: its id, else all it says."""
    ident = record.get("id") if isinstance(record, dict) else None
    return str(ident) if ident else json.dumps(record, sort_keys=True, ensure_ascii=False)


async def whole_listing(
    name: str,
    pages: Callable[[], AsyncIterator[Page]],
    identity: Callable[[Any], str] = _identity,
) -> AsyncIterator[Page]:
    """Every page of a listing asked for by position, each with only the
    records no earlier one had.

    An entry deleted meanwhile moves the ones behind it up, over the place
    the next page starts at, so one is never seen, and the count still adds
    up. A listing of more than one page is therefore read again until
    nothing new turns up. ``pages`` reads it once from the start.
    """
    known: set[str] = set()
    for again in range(MAX_ROUNDS):
        seen: set[str] = set()
        filled = fresh = 0
        totals: list[Any] = []
        async for page in pages():
            totals.append(page.total)
            if not page.records:
                continue
            keys = [identity(record) for record in page.records]
            if seen.issuperset(keys):
                raise LiveImportError(
                    f"{name} answered with the same entries again when palaia asked for the "
                    f"next ones, so palaia imported nothing rather than a part. Update the "
                    f"tool, or import its export file instead."
                )
            seen.update(keys)
            filled += 1
            new: list[Any] = []
            for key, record in zip(keys, page.records, strict=True):
                if key not in known:
                    known.add(key)
                    new.append(record)
            fresh += len(new)
            yield Page(new, page.total, page.answer)
        total = totals[-1] if totals else None
        # One page then an empty one is a longer listing that shrank, unless
        # the count stayed the same.
        several = filled > 1 or (len(totals) > 1 and (total is None or total != totals[0]))
        if several and (fresh or not again):
            continue
        if isinstance(total, int) and not isinstance(total, bool) and len(seen) < total:
            raise LiveImportError(
                f"{name} counts {total} entries but gave palaia only {len(seen)}, so palaia "
                f"imported nothing rather than a part. If something was deleted there "
                f"meanwhile, check again."
            )
        return
    raise LiveImportError(
        f"{name} kept changing while palaia was reading it, so palaia imported nothing rather "
        f"than a part. Wait until nothing is written there, then check again."
    )


async def read_all[T](
    items: list[T],
    read: Callable[[T], Awaitable[LiveItem]],
    progress: Progress,
) -> AsyncIterator[LiveItem]:
    """``read`` every item, a few at a time, in order."""
    total = len(items)
    await progress(0, total)
    for start in range(0, total, READ_CONCURRENCY):
        group = items[start : start + READ_CONCURRENCY]
        tasks = [asyncio.ensure_future(read(entry)) for entry in group]
        try:
            found = await asyncio.gather(*tasks)
        finally:
            # One that failed ends the reading: the others must not go on
            # over a connection that is being closed.
            for task in tasks:
                task.cancel()
            await asyncio.gather(*tasks, return_exceptions=True)
        for item in found:
            yield item
        await progress(min(start + READ_CONCURRENCY, total), total)


__all__ = [
    "Connect",
    "LiveImportError",
    "LiveItem",
    "LiveReader",
    "LiveServer",
    "Page",
    "ToolAnswerError",
    "api_readers",
    "get_reader",
    "open_reader",
    "plain_result",
    "read_all",
    "readers",
    "tools_for",
    "whole_listing",
]
