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
  service gives. What is deleted or added while a listing in pages is read
  moves the rest, so it is listed again until nothing new turns up
  (:func:`whole_listing`). A listing palaia cannot read, or that does not
  add up, raises :class:`LiveImportError` and the job stages nothing: a part
  never passes for the whole.
- **One bad item is reported, not fatal.** An item the service lists but does
  not hand over becomes a skipped item with its reason.

The answers are untrusted input: paths and contents pass the same checks as
a file from a zip (:func:`~.items.make_item`), done by the job.
"""

from __future__ import annotations

import asyncio
import json
import logging
import re
from collections import Counter
from collections.abc import AsyncIterator, Awaitable, Callable, Iterable, Mapping, Sequence
from contextlib import AbstractAsyncContextManager
from dataclasses import dataclass, field
from datetime import datetime
from typing import TYPE_CHECKING, Any, Protocol

from ..i18n import Text
from .live_messages import LIVE_MESSAGES as _T

if TYPE_CHECKING:
    from .api_live import ApiReader
    from .live_answers import KeptAnswers

logger = logging.getLogger("palaia_hub.importers.live")

#: How often one call is tried when the connection fails or the service
#: answers with an error (not when it says there is no such note).
CALL_ATTEMPTS = 3
#: Seconds before the second and the third attempt.
RETRY_DELAYS = (1.0, 4.0)
#: Items read at the same time.
READ_CONCURRENCY = 4
#: How often a listing is read again when something changed meanwhile (the
#: service is in use, or still indexing its files).
MAX_ROUNDS = 5


class LiveImportError(ValueError):
    """A live import that cannot go on, with what to do, for the user.

    palaia's own words are a :class:`~palaia_hub.i18n.Text`, put into the
    language current when it is shown (a job keeps it, :mod:`.jobs`); a
    ``str`` is what the service said.
    """

    def __init__(self, message: str | Text) -> None:
        super().__init__(message)


class LiveInterruptedError(LiveImportError):
    """The reading ended on the way: the access ran out or was refused, or
    the connection failed. What was read until then still holds."""


class LiveServiceError(LiveImportError):
    """The service answered with an error: it may be passing, or the
    question may be one it cannot answer any more."""


class ToolAnswerError(LiveServiceError):
    """The service answered a call with an error, in its own words."""

    @property
    def not_found(self) -> bool:
        """Whether it says the note asked for is not there: final. Any other
        error (too many requests, a sign-in that ran out) may be passing."""
        return _NOT_FOUND_RE.search(str(self)) is not None


#: "Entity not found: x", "Note 'a/b.md' does not exist"; not "Session not
#: found", nor "reading the note: token not found".
_NOT_FOUND_RE = re.compile(
    r"\b(?:note|entity|file)\b[^:]{0,300}?\b(?:not found|does(?: not|n't) exist)\b", re.IGNORECASE
)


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
    #: Where the answers are kept for a reading that has to go on later.
    answers: KeptAnswers | None = None

    def accepts(self, tool: str, argument: str) -> bool:
        return argument in self.offered.get(tool, frozenset())

    async def call(self, tool: str, arguments: dict[str, Any]) -> Any:
        """The tool's answer; a failed call is tried again."""
        if tool not in self.allowed:
            raise AssertionError(f"{tool!r} is not one of this reader's tools")
        if self.answers is None:
            return await self._call(tool, arguments)

        async def fetch() -> bytes:
            return json.dumps(await self._call(tool, arguments)).encode()

        return json.loads(await self.answers.ask([tool, arguments], fetch))

    async def _call(self, tool: str, arguments: dict[str, Any]) -> Any:
        for attempt in range(CALL_ATTEMPTS):
            try:
                return await self.call_tool(tool, arguments)
            except ToolAnswerError as exc:
                if exc.not_found or attempt + 1 == CALL_ATTEMPTS:
                    raise
                logger.warning("live import: %s answered with an error, trying again", tool)
                await asyncio.sleep(RETRY_DELAYS[attempt])
            except LiveImportError:
                raise
            except Exception as exc:  # noqa: BLE001 - any transport failure
                if attempt + 1 == CALL_ATTEMPTS:
                    raise LiveInterruptedError(
                        _T.later("connection_failed", name=self.name, reason=type(exc).__name__)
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
        raise LiveImportError(_T.later("no_reader", source=source))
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
            _T.later("tools_missing", name=server.name, missing=", ".join(missing))
        )
    server.allowed = tools
    return reader


def plain_result(structured: Any, text: str) -> Any:
    """A tool result as plain data: the structured answer, else its text.

    A text that holds JSON is read as JSON, and the ``{"result": ...}`` a
    server wraps a bare value in is taken off, in whichever order they come:
    a server in front of another one may pass the wrapped answer on as text
    only. It may also wrap it as ``{"data": ...}`` or hand on the whole MCP
    answer (``{"content": [{"type": "text", ...}]}``)."""
    answer = text if structured is None else structured
    for _ in range(5):  # wrapped, as text, wrapped: more than that is no wrapping
        if isinstance(answer, str):
            try:
                answer = json.loads(answer)
            except ValueError:
                return answer
        inner = _unwrapped(answer)
        if inner is None:
            return answer
        answer = inner
    return answer


def _unwrapped(answer: Any) -> Any:
    """What ``answer`` wraps, ``None`` when it is no wrapping (or wraps an
    error, which must not pass for data)."""
    if not isinstance(answer, dict):
        return None
    for key, beside in (
        ("result", set()),
        ("data", {"status", "success"}),
        ("content", {"isError", "_meta"}),
    ):
        if key not in answer or not answer.keys() - {key} <= beside:
            continue
        if (
            answer.get("status", "ok") not in ("ok", "success")
            or answer.get("success", True) is not True
            or answer.get("isError", False) is not False
        ):
            return None
        if key != "content":
            return answer[key]
        blocks = answer[key]
        if isinstance(blocks, list) and all(
            isinstance(block, dict)
            and block.get("type") == "text"
            and isinstance(block.get("text"), str)
            for block in blocks
        ):
            return "\n".join(block["text"] for block in blocks) if blocks else None
    return None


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


@dataclass(frozen=True, slots=True)
class Page:
    """One answer of a listing that comes in pages."""

    entries: Sequence[Any]
    #: How many entries the service says it holds; ``None``: it does not say.
    total: int | None
    #: Whether no page follows.
    last: bool


def total_of(value: Any) -> int | None:
    """``value`` as the count a service gives, ``None`` when it is none."""
    return value if isinstance(value, int) and not isinstance(value, bool) else None


def _entry_key(entry: Any) -> str:
    """What tells an entry apart: its id, or all it says."""
    ident = entry.get("id") if isinstance(entry, dict) else entry
    if isinstance(ident, (str, int)) and ident != "":
        return f"id:{ident}"
    return json.dumps(entry, ensure_ascii=False, sort_keys=True, default=str)


async def whole_listing(
    name: str, fetch: Callable[[int, int], Awaitable[Page]], seen: set[str]
) -> AsyncIterator[tuple[list[Any], int]]:
    """Every entry of a listing in pages, once, however it moves meanwhile.

    An entry deleted (or added) before the place palaia has reached moves the
    ones after it, and the next page then starts behind an entry palaia never
    got. So a listing of more than one page is read again until one pass
    brought nothing new and its total did not change.

    A service in use keeps adding, and that alone hides nothing. So a pass
    during which the listing only grew is enough too, when it read at least
    as many entries as there were at its start and found every entry of the
    pass before again: one deleted during that pass would be missing, and
    what was there before is then on one of the two.

    Args:
        name: The service, for messages.
        fetch: One page: by its number from 1, and by how many entries the
            pages before it held.
        seen: The keys of the entries already handed out; added to. Listings
            that share entries share it.

    Yields:
        The entries of a page not handed out before, and the total the
        service gives (0: none).

    Raises:
        LiveImportError: the listing repeats itself, never settles, or holds
            fewer entries than the service counts.
    """
    short: tuple[int, int] | None = None
    found_before: set[str] | None = None
    last_total = 0
    for number_of_pass in range(MAX_ROUNDS):
        listed: set[str] = set()
        found: set[str] = set()  # as listed, copies of an entry without id as one
        copies: Counter[str] = Counter()
        totals: list[int] = []
        before: list[str] = []
        number = offset = filled = repeats = 0
        steady, fresh, growing = True, False, True
        while True:
            number += 1
            page = await fetch(number, offset)
            moved = page.total is not None and bool(totals) and page.total != totals[-1]
            if page.total is not None:
                growing = growing and page.total >= (totals[-1] if totals else last_total)
                totals.append(page.total)
            steady = steady and not moved
            keys = [_entry_key(entry) for entry in page.entries]
            new: list[Any] = []
            known = len(listed)
            found.update(keys)
            for key, entry in zip(keys, page.entries, strict=True):
                if not key.startswith("id:"):
                    # Two entries without an id may say the same.
                    copies[key] += 1
                    key = f"{key}#{copies[key]}"
                listed.add(key)
                if key not in seen:
                    seen.add(key)
                    new.append(entry)
            if keys and number > 1 and (keys == before or len(listed) == known):
                repeats += 1
                steady = False
                if repeats > 1 or (not moved and (keys == before or not page.last)):
                    raise LiveImportError(_T.later("repeats", name=name))
            else:
                repeats = 0
            before = keys
            filled += bool(keys)
            offset += len(keys)
            if new:
                fresh = True
                yield new, page.total or 0
            if page.last:
                break
        if (
            growing
            and totals
            and len(listed) >= totals[0]
            and found_before is not None
            and found_before <= found
        ):
            return
        found_before = found
        last_total = totals[-1] if totals else 0
        if not steady:
            continue
        if totals and len(listed) < totals[-1]:
            if short == (len(listed), totals[-1]):
                raise too_few(name, *short)
            short = (len(listed), totals[-1])
        elif filled <= 1 or (number_of_pass and not fresh):
            return
    raise LiveImportError(_T.later("kept_changing", name=name))


def too_few(name: str, read: int, total: int) -> LiveImportError:
    """The service gave fewer entries than it counts."""
    return LiveImportError(_T.later("too_few", name=name, total=total, read=read))


__all__ = [
    "MAX_ROUNDS",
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
    "too_few",
    "tools_for",
    "total_of",
    "whole_listing",
]
