"""Import the memories of Mem0, from the JSON its own listing calls return (issue #742).

Mem0 (https://github.com/mem0ai/mem0, Apache-2.0) keeps memories in a vector
store (open source) or behind its platform API. The export step runs on the
user's machine, where the API key or the store lives, and writes what Mem0's
own listing returns into JSON files; this source reads those files, so no
key ever reaches the hub. Mem0's platform "memory export" (``/v1/exports/``)
reshapes memories through a model and is deliberately not a format here.

Accepted input, every file a ``.json`` (format rules from mem0ai 2.2.1, tag
``v2.2.1``, and mem0-cli 0.2.13 at commit ``50d6f44`` of ``main``):

- open source ``Memory.get_all(filters=…, top_k=…)`` dumped with
  ``json.dump``: ``{"results": [record, …]}`` — ``mem0/memory/main.py``
  (``get_all``, ``_get_all_from_vector_store``): ``id``, ``memory``,
  ``hash``, ``metadata``, ``created_at``, ``updated_at`` plus, when set,
  ``user_id``, ``agent_id``, ``run_id``, ``actor_id``, ``role``,
  ``attributed_to``, ``expiration_date``;
- platform ``MemoryClient.get_all(filters=…, page=…, page_size=…)``: one
  page ``{"count", "next", "previous", "results": [record, …]}`` —
  ``mem0/client/main.py`` and ``docs/openapi.json`` (``POST /v3/memories/``):
  ``id``, ``memory``, ``user_id``, ``agent_id``, ``app_id``,
  ``session_id``, ``metadata``, ``categories``, ``structured_attributes``,
  ``replaced_by``, ``synthesized``, ``expiration_date``, ``created_at``,
  ``updated_at``;
- the Mem0 CLI, ``mem0 list … --output json``: ``{"status": "success",
  "command": "list", "scope": {…}, "count", "data": [record, …]}`` with
  ``id``, ``memory``, ``created_at``, ``categories``, ``expiration_date`` —
  ``cli/python/src/mem0_cli/commands/memory.py`` (``cmd_list``) and
  ``cli/python/src/mem0_cli/output.py`` (``format_agent_envelope``,
  ``sanitize_agent_data``);
- a bare list of such records.

Mapping (``docs/import-mappings.md`` "Mem0"): each memory is a
machine-extracted claim, so it lands as an inbox capture unless the user
chooses ``--as note``. Its Mem0 ``id`` is its identity (a re-run finds it
again). A memory Mem0 replaced (``replaced_by``) or one whose
``expiration_date`` lies before the export date is skipped unless the user
asks for it (``--option superseded=include``, ``--option expired=include``).
"""

from __future__ import annotations

import re
from collections.abc import Iterator, Mapping, Sequence
from dataclasses import dataclass, field
from datetime import date
from typing import Any

from palaia_hub.vault import permalink as pl

from .compose import build_item
from .items import SourceItem, parse_json
from .models import ImportOptions, MappedNote, SkippedItem
from .timestamps import normalize_time, source_times

NAME = "mem0"
LABEL = "Mem0"

NOT_AN_EXPORT_REASON = (
    "not a Mem0 export: expected the JSON of Memory.get_all, MemoryClient.get_all or "
    "'mem0 list --output json' (see docs/import-mappings.md, 'Mem0')"
)

#: The ``--option`` keys this source reads, and their values.
OPTION_EXPIRED = "expired"
OPTION_SUPERSEDED = "superseded"
_MODES = ("skip", "include")

#: Record keys that are not copied into ``import`` provenance: the identity
#: and text (mapped elsewhere), times (``created``/``modified``), and values
#: Mem0 derives itself (content hash, search lemmas, a breakdown of the time).
_NOT_PROVENANCE = frozenset(
    {
        "id",
        "memory",
        "created_at",
        "updated_at",
        "hash",
        "text_lemmatized",
        "structured_attributes",
        "score",
        "event",
    }
)

#: Who a memory belongs to, in the order a record names its owner:
#: ``(record key, word in prose, folder under imported/mem0/)``.
_SCOPES: tuple[tuple[str, str, str], ...] = (
    ("user_id", "user", "users"),
    ("agent_id", "agent", "agents"),
    ("app_id", "app", "apps"),
    ("run_id", "run", "runs"),
    ("session_id", "session", "runs"),
)

_TITLE_LIMIT = 80


@dataclass(frozen=True, slots=True)
class _Export:
    """The memory records of one export file."""

    records: list[Any]
    #: A Mem0 envelope (CLI or ``get_all``), not a bare list.
    enveloped: bool
    #: The CLI's ``scope`` (records of ``mem0 list`` do not repeat it).
    scope: Mapping[str, Any] = field(default_factory=dict)


def _parse(item: SourceItem) -> _Export | str:
    """The export in ``item``, or why it is none."""
    try:
        document = parse_json(item.text)
    except ValueError:
        return NOT_AN_EXPORT_REASON
    if isinstance(document, list):
        return _Export(records=document, enveloped=False)
    if not isinstance(document, dict):
        return NOT_AN_EXPORT_REASON
    if document.get("command") == "list" and "status" in document:
        if document.get("status") != "success":
            return f"the Mem0 CLI reported an error instead of memories: {document.get('error')}"
        data = document.get("data")
        if not isinstance(data, list):
            return NOT_AN_EXPORT_REASON
        scope = document.get("scope")
        return _Export(records=data, enveloped=True, scope=scope if isinstance(scope, dict) else {})
    results = document.get("results")
    if isinstance(results, list):
        return _Export(records=results, enveloped=True)
    return NOT_AN_EXPORT_REASON


def _is_record(record: Any) -> bool:
    return (
        isinstance(record, dict)
        and isinstance(record.get("id"), str)
        and bool(record["id"].strip())
        and isinstance(record.get("memory"), str)
    )


def _looks_like_mem0(export: _Export) -> bool:
    """At least one record with Mem0's own keys beside ``id`` and ``memory``."""
    return any(
        _is_record(record) and ({"created_at", "updated_at", "hash"} & record.keys())
        for record in export.records
    )


def _mode(options: ImportOptions, key: str) -> tuple[str, SkippedItem | None]:
    value = options.extra.get(key, "skip")
    if value in _MODES:
        return value, None
    return "skip", SkippedItem(
        f"--option {key}",
        f"unknown value {value!r} for option {key!r}; use 'skip' or 'include'. "
        f"Memories of that kind were skipped.",
    )


def _reference_day(options: ImportOptions, item: SourceItem) -> date | None:
    """The day the export was made: ``--exported-at``, else the file's time."""
    if options.exported_at:
        value, _ = normalize_time(options.exported_at)
        if value is not None:
            return date.fromisoformat(value[:10])
    return item.mtime.date() if item.mtime is not None else None


def _day(raw: Any) -> date | None:
    if not isinstance(raw, str):
        return None
    try:
        return date.fromisoformat(raw.strip()[:10])
    except ValueError:
        return None


def _scope(record: Mapping[str, Any], envelope: Mapping[str, Any]) -> list[tuple[str, str, str]]:
    """``(word, value, folder)`` for each owner id the memory carries."""
    found = []
    for key, word, folder in _SCOPES:
        value = record.get(key, envelope.get(key))
        if isinstance(value, str) and value.strip():
            found.append((word, value.strip(), folder))
    return found


def _title(memory: str) -> str:
    """The memory's first line, shortened at a word boundary."""
    first = next((line for line in memory.splitlines() if line.strip()), "")
    # "Release checklist:" introduces the lines below; as a title it ends there.
    text = " ".join(first.split()).rstrip(" :;,")
    if len(text) <= _TITLE_LIMIT:
        return text
    cut = text[:_TITLE_LIMIT].rsplit(" ", 1)[0]
    return f"{cut}…"


def _path_part(text: str) -> str:
    """``text`` as one path segment: a "/" in a name is no folder of the source."""
    return re.sub(r"[/\\]", " ", text)


def _tags(record: Mapping[str, Any]) -> list[str]:
    categories = record.get("categories")
    if not isinstance(categories, list):
        return []
    tags: list[str] = []
    for category in categories:
        slug = pl.slugify(category) if isinstance(category, str) else ""
        if slug and slug not in tags:
            tags.append(slug)
    return tags


class Mem0Source:
    """Mem0 memories, from the JSON of its own listing calls."""

    name = NAME
    label = LABEL

    def wants(self, path: str) -> bool:
        return path.lower().endswith(".json")

    def detect(self, items: Sequence[SourceItem]) -> int:
        # The CLI envelope ("command": "list") and a get_all result whose
        # records carry Mem0's id/memory/created_at are written by Mem0
        # only; a bare list of such records is weaker evidence.
        best = 0
        for item in items:
            if not self.wants(item.path):
                continue
            export = _parse(item)
            if isinstance(export, str) or not _looks_like_mem0(export):
                continue
            best = max(best, 100 if export.enveloped else 50)
        return best

    def map(
        self, items: Sequence[SourceItem], options: ImportOptions
    ) -> Iterator[MappedNote | SkippedItem]:
        expired_mode, bad_expired = _mode(options, OPTION_EXPIRED)
        superseded_mode, bad_superseded = _mode(options, OPTION_SUPERSEDED)
        yield from (skip for skip in (bad_expired, bad_superseded) if skip is not None)
        seen: set[str] = set()
        for item in items:
            if not self.wants(item.path):
                continue
            export = _parse(item)
            if isinstance(export, str):
                yield SkippedItem(item.path, export)
                continue
            reference = _reference_day(options, item)
            for index, record in enumerate(export.records):
                if not _is_record(record):
                    yield SkippedItem(
                        f"{item.path}#{index}",
                        "not a Mem0 memory record (no 'id' or 'memory'); not imported",
                    )
                    continue
                memory_id = record["id"].strip()
                if memory_id in seen:
                    continue
                seen.add(memory_id)
                yield self._map_record(
                    item,
                    record,
                    export,
                    options,
                    reference=reference,
                    include_expired=expired_mode == "include",
                    include_superseded=superseded_mode == "include",
                )

    def _map_record(
        self,
        item: SourceItem,
        record: Mapping[str, Any],
        export: _Export,
        options: ImportOptions,
        *,
        reference: date | None,
        include_expired: bool,
        include_superseded: bool,
    ) -> MappedNote | SkippedItem:
        memory_id = str(record["id"]).strip()
        where = f"{item.path}#{memory_id}"
        text = str(record["memory"]).strip()
        if not text:
            return SkippedItem(where, f"Mem0 memory {memory_id} has no text; not imported")
        replaced_by = record.get("replaced_by")
        if isinstance(replaced_by, str) and replaced_by.strip() and not include_superseded:
            return SkippedItem(
                where,
                f"Mem0 replaced memory {memory_id} with {replaced_by.strip()}; skipped as "
                f"superseded. Fix: import it anyway with the option "
                f"{OPTION_SUPERSEDED}=include (--option {OPTION_SUPERSEDED}=include on the "
                f"command line).",
            )
        expires = _day(record.get("expiration_date"))
        # Mem0's own rule (_payload_is_expired): hidden once the day is past.
        expired = expires is not None and reference is not None and expires < reference
        if expires is not None and expired and not include_expired:
            return SkippedItem(
                where,
                f"Mem0 memory {memory_id} expired on {expires.isoformat()}, before the export "
                f"({reference}); skipped. Fix: import it anyway with the option "
                f"{OPTION_EXPIRED}=include (--option {OPTION_EXPIRED}=include on the command "
                f"line).",
            )

        owners = _scope(record, export.scope)
        owner_text = (
            ", ".join(f"{word} {value}" for word, value, _ in owners)
            or "owner not named in the export"
        )
        provenance: dict[str, Any] = {
            key: value
            for key, value in record.items()
            if key not in _NOT_PROVENANCE and value is not None
        }
        for key, _word, _folder in _SCOPES:
            envelope_value = export.scope.get(key)
            if key not in provenance and isinstance(envelope_value, str):
                provenance[key] = envelope_value

        notes: list[str] = []
        if expires is not None:
            verb = "expired" if expired else "expires"
            notes.append(f"Mem0 {verb} this memory on {expires.isoformat()}.")
        if isinstance(replaced_by, str) and replaced_by.strip():
            notes.append(f"Mem0 replaced this memory with {replaced_by.strip()}.")

        title = _title(text)
        times = source_times(
            item,
            tool_created=("created_at", record.get("created_at")),
            tool_updated=("updated_at", record.get("updated_at")),
            use_filename=False,
        )
        destination = options.destination or "capture"
        if destination == "capture":
            return build_item(
                NAME,
                label=LABEL,
                path=item.path,
                key=memory_id,
                title=title,
                body="\n".join([text, *notes]),
                options=options,
                destination="capture",
                tags=_tags(record),
                times=times,
                provenance=provenance,
                why=(
                    f"A memory Mem0 extracted ({owner_text}); unreviewed. File it where it "
                    f"belongs, merge it with what the memory already knows, or discard it."
                ),
                source_line=(
                    f"Mem0 memory {memory_id} ({owner_text}), {item.path}"
                    + (f", exported {options.exported_at}" if options.exported_at else "")
                ),
            )
        folder = f"{owners[0][2]}/{_path_part(owners[0][1])}/" if owners else ""
        body = "\n".join([text, "", *[f"- [mem0] {line}" for line in notes]]) if notes else text
        return build_item(
            NAME,
            label=LABEL,
            path=item.path,
            key=memory_id,
            display_path=f"{folder}{_path_part(title)}.md",
            title=title,
            body=body,
            options=options,
            destination="note",
            sentence=True,  # a title made from the text
            tags=_tags(record),
            times=times,
            provenance=provenance,
        )


SOURCE = Mem0Source()

__all__ = ["LABEL", "NAME", "NOT_AN_EXPORT_REASON", "OPTION_EXPIRED", "OPTION_SUPERSEDED", "SOURCE"]
