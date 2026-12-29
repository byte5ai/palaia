"""Import OpenClaw's LanceDB memory, from ``openclaw ltm list`` (issue #742).

The ``memory-lancedb`` plugin (npm ``@openclaw/memory-lancedb``, source in
https://github.com/openclaw/openclaw ``extensions/memory-lancedb`` at commit
``87c4681``, 2026-12-11, release 2026.12.8) keeps memories in one LanceDB
table ``memories`` under ``<state dir>/memory/lancedb`` (default
``~/.openclaw/memory/lancedb``, or the plugin's ``dbPath``, which may be
object storage). Each row holds ``id`` (a UUID), ``text``, ``vector``,
``importance`` (0–1), ``category`` (``preference``, ``fact``,
``decision``, ``entity``, ``other``), ``createdAt`` (epoch milliseconds)
and ``agentId``, the owning agent (``lancedb-store.ts``,
``memory-policy-data.ts``).

The export step runs on the user's machine, where the table and the
embedding key are: ``openclaw ltm list --agent <agentId> >
openclaw-ltm/<agentId>.json`` for every agent (``memory-cli.ts``: ``list``
without ``--limit`` returns every row of that agent, printed as a JSON array
of ``{id, text, importance, category, createdAt}`` on stdout; logs go to
stderr). The listing omits the owner, so the file name names the agent; the
output of ``openclaw ltm query --agent <id> --cols …`` is read the same way
when it carries ``id`` and ``text``. No key or vector reaches the hub.

Mapping (``docs/import-mappings.md`` "OpenClaw LanceDB memory"): each
memory was captured automatically or stored by the agent, so it lands as an
inbox capture unless the user chooses ``--as note`` (then under
``imported/openclaw-lancedb/agents/<agentId>/``). Its LanceDB ``id`` is its
identity; ``importance``, ``category`` and the agent are kept, the category
also as a tag; ``createdAt`` is its creation time.
"""

from __future__ import annotations

import math
import re
from collections.abc import Iterator, Mapping, Sequence
from typing import Any

from palaia_hub.vault import permalink as pl

from .compose import build_item
from .items import SourceItem, parse_json
from .markdown import stem
from .models import ImportOptions, MappedNote, SkippedItem
from .timestamps import source_times

NAME = "openclaw-lancedb"
LABEL = "OpenClaw LanceDB memory"

NOT_AN_EXPORT_REASON = (
    "not an OpenClaw LanceDB export: expected the JSON array 'openclaw ltm list --agent <id>' "
    "prints (see docs/import-mappings.md, 'OpenClaw LanceDB memory')"
)
CLI_ERROR_REASON = "openclaw ltm list reported an error instead of memories"
EMPTY_REASON = (
    "holds no memories: the agent has none in LanceDB, or the file was written with an agent "
    "id OpenClaw does not know (it then lists nothing)"
)
#: The keys ``openclaw ltm list`` prints for each memory (``MEMORY_QUERY_COLUMNS``).
LIST_KEYS = frozenset({"id", "text", "importance", "category", "createdAt"})
#: Option naming the agent when a file name does not.
OPTION_AGENT = "agent"

_TITLE_LIMIT = 80
_AGENT_RE = re.compile(r"[^A-Za-z0-9._-]")


def _records(item: SourceItem) -> list[Any] | str:
    """The rows of one listing, or why the file is none."""
    try:
        document = parse_json(item.text)
    except ValueError:
        return NOT_AN_EXPORT_REASON
    if isinstance(document, list):
        return document
    error = document.get("error") if isinstance(document, dict) else None
    if isinstance(document, dict) and document.get("ok") is False and isinstance(error, dict):
        # What the CLI prints on stdout when the listing fails (no --agent
        # while several agents are configured, a store it cannot open).
        message = error.get("message")
        return f"{CLI_ERROR_REASON}: {message}" if message else CLI_ERROR_REASON
    return NOT_AN_EXPORT_REASON


def _is_record(record: Any) -> bool:
    return (
        isinstance(record, dict)
        and isinstance(record.get("id"), str)
        and bool(record["id"].strip())
        and isinstance(record.get("text"), str)
    )


def _is_listing(record: Any) -> bool:
    """A row exactly as ``ltm list`` prints it."""
    return _is_record(record) and set(record) == LIST_KEYS


def _agent(item: SourceItem, options: ImportOptions) -> str:
    """The owning agent: ``--option agent=<id>``, else the file name."""
    chosen = options.extra.get(OPTION_AGENT)
    name = chosen.strip() if isinstance(chosen, str) and chosen.strip() else stem(item.path)
    return _AGENT_RE.sub("-", name)


def _title(text: str) -> str:
    """The memory's first line, shortened at a word boundary."""
    first = next((line for line in text.splitlines() if line.strip()), "")
    line = " ".join(first.split()).rstrip(" :;,")
    if len(line) <= _TITLE_LIMIT:
        return line
    cut = line[:_TITLE_LIMIT].rsplit(" ", 1)[0]
    return f"{cut}…"


def _path_part(text: str) -> str:
    """``text`` as one path segment: a "/" in a title is no folder of the source."""
    return re.sub(r"[/\\]", " ", text)


def _importance(record: Mapping[str, Any]) -> float | None:
    value = record.get("importance")
    if isinstance(value, bool) or not isinstance(value, int | float):
        return None
    return float(value) if math.isfinite(value) else None


def _created(record: Mapping[str, Any]) -> tuple[str, Any] | None:
    value = record.get("createdAt")
    if isinstance(value, bool) or not isinstance(value, int | float) or not math.isfinite(value):
        return None
    return ("createdAt", value)


class OpenClawLanceDbSource:
    """OpenClaw ``memory-lancedb`` memories, from ``openclaw ltm list`` JSON."""

    name = NAME
    label = LABEL

    def wants(self, path: str) -> bool:
        return path.lower().endswith(".json")

    def detect(self, items: Sequence[SourceItem]) -> int:
        # A JSON array whose rows carry exactly the five keys ``ltm list``
        # prints: no other tool writes that shape.
        for item in items:
            if not self.wants(item.path):
                continue
            records = _records(item)
            if isinstance(records, list) and records and all(map(_is_listing, records)):
                return 90
        return 0

    def map(
        self, items: Sequence[SourceItem], options: ImportOptions
    ) -> Iterator[MappedNote | SkippedItem]:
        seen: set[str] = set()
        for item in items:
            if not self.wants(item.path):
                continue
            records = _records(item)
            if isinstance(records, str):
                yield SkippedItem(item.path, records)
                continue
            if not records:
                yield SkippedItem(item.path, EMPTY_REASON)
                continue
            agent = _agent(item, options)
            for index, record in enumerate(records):
                if not _is_record(record):
                    yield SkippedItem(
                        f"{item.path}#{index}",
                        "not an OpenClaw LanceDB memory (no 'id' or 'text'); not imported",
                    )
                    continue
                memory_id = record["id"].strip()
                if memory_id in seen:
                    continue
                seen.add(memory_id)
                yield self._map_record(item, record, agent, options)

    def _map_record(
        self,
        item: SourceItem,
        record: Mapping[str, Any],
        agent: str,
        options: ImportOptions,
    ) -> MappedNote | SkippedItem:
        memory_id = str(record["id"]).strip()
        text = str(record["text"]).strip()
        if not text:
            return SkippedItem(
                f"{item.path}#{memory_id}",
                f"OpenClaw LanceDB memory {memory_id} has no text; not imported",
            )
        category = record.get("category")
        importance = _importance(record)
        provenance: dict[str, Any] = {"agent": agent}
        if importance is not None:
            provenance["importance"] = importance
        if isinstance(category, str) and category.strip():
            provenance["category"] = category.strip()
        tag = pl.slugify(category) if isinstance(category, str) else ""
        tags = [tag] if tag else []
        title = _title(text)
        times = source_times(item, tool_created=_created(record), use_filename=False)
        what = f"agent {agent}" + (f", {category}" if isinstance(category, str) else "")
        destination = options.destination or "capture"
        if destination == "capture":
            return build_item(
                NAME,
                label=LABEL,
                path=item.path,
                key=memory_id,
                title=title,
                body=text,
                options=options,
                destination="capture",
                tags=tags,
                times=times,
                provenance=provenance,
                why=(
                    f"A memory OpenClaw stored in LanceDB ({what}); unreviewed. File it where "
                    f"it belongs, merge it with what the memory already knows, or discard it."
                ),
                source_line=(
                    f"OpenClaw LanceDB memory {memory_id} ({what}), {item.path}"
                    + (f", exported {options.exported_at}" if options.exported_at else "")
                ),
            )
        return build_item(
            NAME,
            label=LABEL,
            path=item.path,
            key=memory_id,
            display_path=f"agents/{agent}/{_path_part(title)}.md",
            title=title,
            body=text,
            options=options,
            destination="note",
            sentence=True,  # a title made from the text
            tags=tags,
            times=times,
            provenance=provenance,
        )


SOURCE = OpenClawLanceDbSource()

__all__ = [
    "CLI_ERROR_REASON",
    "EMPTY_REASON",
    "LABEL",
    "LIST_KEYS",
    "NAME",
    "NOT_AN_EXPORT_REASON",
    "OPTION_AGENT",
    "SOURCE",
]
