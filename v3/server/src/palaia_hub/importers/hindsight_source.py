"""Import Hindsight memories, from the JSON of ``hindsight memory list`` (issue #742).

Hindsight (https://github.com/vectorize-io/hindsight, MIT; cloud, or a local
server, also the one Hermes Agent embeds) is a Hermes Agent memory provider
that keeps memory units in a bank. Read route: ``GET
/v1/default/banks/{bank_id}/memories/list?limit=&offset=`` answering
``ListMemoryUnitsResponse`` (``items``, ``total``, ``limit``, ``offset``;
``limit`` trimmed to 1000), each item a ``MemoryUnitListItem``: ``id``,
``text``, ``context``, ``date``, ``fact_type`` (``world``, ``experience``,
``observation``), ``document_id``, ``mentioned_at``, ``occurred_start``,
``occurred_end``, ``entities`` (comma-separated), ``proof_count``,
``tags``, ``metadata``, ``state`` (``valid`` or ``invalidated``),
``invalidation_reason``, ``invalidated_at``, ``updated_at``,
``source_memory_ids``. The CLI prints that response with ``hindsight memory
list <bank> -o json -l <limit> -s <offset>`` (hindsight-cli 1.3.2:
``hindsight-cli/src/main.rs`` ``MemoryCommands::List``,
``src/commands/memory.rs`` ``list``, ``src/output.rs`` ``print_output``).
Format from ``hindsight-clients/go/api/openapi.yaml`` (API 1.3.2) at commit
``fe2a6dd`` (2026-12-11). The fixture is built from that schema
(synthetic: retaining memories needs a model key).

The export loop (``docs/import-mappings.md`` "Hindsight") runs where the
CLI reaches the bank and writes each page into ``<bank>/``; the response
does not name the bank, so the folder does.

Mapping: each memory unit is a capture (``--as note``: a note under
``<bank>/``); an ``invalidated`` unit is skipped as superseded unless
``superseded=include``.
"""

from __future__ import annotations

from collections.abc import Iterator, Mapping, Sequence
from typing import Any

from .api_export import (
    Record,
    as_list,
    is_text,
    load_json,
    map_records,
    option_problems,
    path_part,
    slug_tags,
    without_none,
)
from .items import SourceItem
from .models import ImportOptions, MappedNote, SkippedItem

NAME = "hindsight"
LABEL = "Hindsight"

NOT_AN_EXPORT_REASON = (
    "not a Hindsight export: expected the JSON of 'hindsight memory list <bank> -o json' "
    '(see docs/import-mappings.md, "Hindsight")'
)


def _units(document: Any) -> list[Any] | None:
    if not isinstance(document, dict):
        return None
    if not {"items", "total", "limit", "offset"} <= document.keys():
        return None
    units = document["items"]
    return units if isinstance(units, list) else None


def _is_unit(entry: Any) -> bool:
    return (
        isinstance(entry, dict) and is_text(entry.get("id")) and isinstance(entry.get("text"), str)
    )


class HindsightSource:
    """Hindsight memory units, from the CLI's JSON listing."""

    name = NAME
    label = LABEL

    def wants(self, path: str) -> bool:
        return path.lower().endswith(".json")

    def detect(self, items: Sequence[SourceItem]) -> int:
        # The list envelope with fact_type/state on its units is Hindsight's.
        for item in items:
            if not self.wants(item.path):
                continue
            units = _units(load_json(item))
            if units and any(_is_unit(u) and ("fact_type" in u or "state" in u) for u in units):
                return 100
        return 0

    def map(
        self, items: Sequence[SourceItem], options: ImportOptions
    ) -> Iterator[MappedNote | SkippedItem]:
        yield from option_problems(options)
        seen: set[str] = set()
        for item in items:
            if not self.wants(item.path):
                continue
            units = _units(load_json(item))
            if units is None:
                yield SkippedItem(item.path, NOT_AN_EXPORT_REASON)
                continue
            bank = item.parts[-2] if len(item.parts) > 1 else ""
            records = []
            for index, entry in enumerate(units):
                if _is_unit(entry):
                    records.append(_record(entry, bank))
                else:
                    yield SkippedItem(
                        f"{item.path}#{index}",
                        "not a Hindsight memory unit (no 'id' or 'text'); not imported",
                    )
            yield from map_records(
                NAME, label=LABEL, item=item, records=records, options=options, seen=seen
            )


def _record(entry: Mapping[str, Any], bank: str) -> Record:
    notes: list[str] = []
    context = entry.get("context")
    if is_text(context):
        notes.append(f"Context: {str(context).strip()}")
    start, end = entry.get("occurred_start"), entry.get("occurred_end")
    if is_text(start) or is_text(end):
        notes.append(
            "Happened "
            + (f"from {start}" if is_text(start) else "")
            + (" " if is_text(start) and is_text(end) else "")
            + (f"until {end}" if is_text(end) else "")
            + "."
        )
    superseded = None
    if entry.get("state") == "invalidated":
        reason = entry.get("invalidation_reason")
        superseded = "Hindsight invalidated this memory" + (
            f" ({str(reason).strip()})" if is_text(reason) else ""
        )
    fact_type = entry.get("fact_type") if is_text(entry.get("fact_type")) else None
    entities = entry.get("entities")
    created = next(
        (entry.get(key) for key in ("mentioned_at", "date") if is_text(entry.get(key))), None
    )
    return Record(
        key=str(entry["id"]),
        text=str(entry["text"]),
        owner=f"bank {bank}" if bank else "bank not named in the export",
        folder=path_part(bank) if bank else "",
        kind="memory",
        verb="retained",
        created=created,
        created_field="mentioned_at" if is_text(entry.get("mentioned_at")) else "date",
        updated=entry.get("updated_at") or created,
        tags=slug_tags([*([fact_type] if fact_type else []), *as_list(entry.get("tags"))]),
        provenance=without_none(
            {
                "bank_id": bank or None,
                "fact_type": fact_type,
                "entities": entities,
                "context": context,
                "date": entry.get("date"),
                "occurred_start": start,
                "occurred_end": end,
                "document_id": entry.get("document_id"),
                "chunk_id": entry.get("chunk_id"),
                "proof_count": entry.get("proof_count"),
                "metadata": entry.get("metadata"),
                "state": entry.get("state"),
                "invalidation_reason": entry.get("invalidation_reason"),
                "invalidated_at": entry.get("invalidated_at"),
                "source_memory_ids": entry.get("source_memory_ids"),
            }
        ),
        notes=notes,
        superseded=superseded,
    )


SOURCE = HindsightSource()

__all__ = ["LABEL", "NAME", "NOT_AN_EXPORT_REASON", "SOURCE"]
