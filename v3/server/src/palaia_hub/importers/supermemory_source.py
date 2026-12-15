"""Import Supermemory memories, from the pages of its v5 list API (issue #742).

Supermemory (https://supermemory.ai, https://github.com/supermemoryai/supermemory)
keeps memories behind its API. Its v3/v4 API is deprecated and shuts down on
2026-12-31 (``apps/docs/api-reference/memories.mdx`` at commit ``a5026ae``,
2026-12-11), so only the v5 API is read: ``POST /ns/{namespace}/list/memories``
(OpenAPI ``https://api.supermemory.ai/v5/openapi``, version 5.0.0, fetched
2026-12-11; ``apps/docs/v5/api-reference/content-management.mdx``). It
answers ``{"documents": [], "chunks": [], "memories": [memory, …],
"pagination": {…, "nextCursor"}}``; a memory is ``id``, ``memory``,
``metadata``, ``isStatic``, ``isInference``, ``isLatest``, ``isForgotten``,
``version`` and ``system`` (``createdAt``, ``updatedAt``). Forgotten and
expired memories appear only with ``{"include": {"forgotten": true}}``.

The export script (``docs/import-mappings.md`` "Supermemory") runs on the
user's machine, where ``SUPERMEMORY_API_KEY`` is, follows ``nextCursor`` and
writes each page unchanged plus the ``namespace`` it asked for. Only those
files reach the hub. The fixture is built from the OpenAPI schema
(synthetic: producing a real page needs a Supermemory account).

Mapping (``docs/import-mappings.md``): each memory is a capture (``--as
note``: a note under ``<namespace>/``); an older version of a memory chain
(``isLatest: false``) is skipped as superseded, a forgotten or expired one
(``isForgotten: true``) as expired, unless the options ask for them.
"""

from __future__ import annotations

from collections.abc import Iterator, Mapping, Sequence
from typing import Any, TypeGuard

from .api_export import (
    OPTION_EXPIRED,
    Record,
    file_stem,
    is_text,
    load_json,
    map_records,
    mode,
    option_problems,
    path_part,
    without_none,
)
from .items import SourceItem
from .models import ImportOptions, MappedNote, SkippedItem

NAME = "supermemory"
LABEL = "Supermemory"

NOT_AN_EXPORT_REASON = (
    "not a Supermemory export: expected a page of POST /ns/{namespace}/list/memories "
    '(v5 API; see docs/import-mappings.md, "Supermemory")'
)
FORGOTTEN_REASON = (
    "Supermemory forgot this memory or it expired; skipped. Fix: import it anyway with the "
    f"option {OPTION_EXPIRED}=include (--option {OPTION_EXPIRED}=include on the command line)."
)


def _memories(document: Any) -> list[Any] | None:
    """The page's memories as it lists them: an entry that is no memory
    keeps its place, to be reported by its index (rc16 review, #905)."""
    if not isinstance(document, dict) or not isinstance(document.get("pagination"), dict):
        return None
    memories = document.get("memories")
    if not isinstance(memories, list):
        return None
    return memories


def _is_memory(entry: Any) -> TypeGuard[Mapping[str, Any]]:
    return (
        isinstance(entry, dict)
        and is_text(entry.get("id"))
        and isinstance(entry.get("memory"), str)
    )


class SupermemorySource:
    """Supermemory memories, from pages of its v5 list API."""

    name = NAME
    label = LABEL

    def wants(self, path: str) -> bool:
        return path.lower().endswith(".json")

    def detect(self, items: Sequence[SourceItem]) -> int:
        # The page shape (documents/chunks/memories arrays next to
        # pagination) and the memory keys are Supermemory's own.
        for item in items:
            if not self.wants(item.path):
                continue
            memories = _memories(load_json(item))
            if memories and any(_is_memory(m) and "isLatest" in m for m in memories):
                return 100
        return 0

    def map(
        self, items: Sequence[SourceItem], options: ImportOptions
    ) -> Iterator[MappedNote | SkippedItem]:
        yield from option_problems(options)
        expired_mode, _ = mode(options, OPTION_EXPIRED)
        seen: set[str] = set()
        for item in items:
            if not self.wants(item.path):
                continue
            document = load_json(item)
            memories = _memories(document)
            if memories is None:
                yield SkippedItem(item.path, NOT_AN_EXPORT_REASON)
                continue
            assert isinstance(document, dict)
            namespace = document.get("namespace")
            owner = str(namespace) if is_text(namespace) else file_stem(item)
            records: list[Record] = []
            for index, entry in enumerate(memories):
                if not _is_memory(entry):
                    yield SkippedItem(
                        f"{item.path}#{index}",
                        "not a Supermemory memory (no 'id' or 'memory'); not imported",
                    )
                    continue
                if entry.get("isForgotten") is True and expired_mode != "include":
                    seen.add(str(entry["id"]))
                    yield SkippedItem(f"{item.path}#{entry['id']}", FORGOTTEN_REASON)
                    continue
                records.append(_record(entry, owner))
            yield from map_records(
                NAME, label=LABEL, item=item, records=records, options=options, seen=seen
            )


def _record(entry: Mapping[str, Any], namespace: str) -> Record:
    system = entry.get("system") if isinstance(entry.get("system"), dict) else {}
    assert isinstance(system, dict)
    notes: list[str] = []
    if entry.get("isForgotten") is True:
        notes.append("Supermemory forgot this memory or it expired.")
    if entry.get("isInference") is True:
        notes.append("Supermemory inferred this memory; it was not stated.")
    superseded = (
        f"Supermemory keeps a newer version of this memory (this is version {entry.get('version')})"
        if entry.get("isLatest") is False
        else None
    )
    tags = ["profile"] if entry.get("isStatic") is True else []
    return Record(
        key=str(entry["id"]),
        text=str(entry["memory"]),
        owner=f"namespace {namespace}",
        folder=path_part(namespace),
        kind="memory",
        created=system.get("createdAt"),
        updated=system.get("updatedAt"),
        created_field="createdAt",
        updated_field="updatedAt",
        tags=tags,
        provenance=without_none(
            {
                "namespace": namespace,
                "metadata": entry.get("metadata"),
                "is_static": entry.get("isStatic"),
                "is_inference": entry.get("isInference"),
                "is_latest": entry.get("isLatest"),
                "is_forgotten": entry.get("isForgotten") or None,
                "version": entry.get("version"),
            }
        ),
        notes=notes,
        superseded=superseded,
    )


SOURCE = SupermemorySource()

__all__ = ["LABEL", "NAME", "NOT_AN_EXPORT_REASON", "SOURCE"]
