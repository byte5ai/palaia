"""Shared mapping for memory systems that are read through their own API (issue #742).

Zep, Graphiti, Supermemory, Honcho and Hindsight keep memory in a database
or behind an API. Each source's export step runs on the user's machine,
where the key or the database is, and writes JSON files; the source module
parses those files into :class:`Record` s and hands them to
:func:`map_records`, which applies the rules every such source shares:

- a record is a machine-extracted claim, so it lands as an inbox capture
  unless the user chooses ``--as note`` (then a note under
  ``imported/<source>/<folder>``);
- its id in the source system is its identity (a re-run finds it again
  whatever file or position it comes from);
- a record the system replaced or marked as no longer current is skipped
  unless the user asks for it (``--option superseded=include``), and so is
  one whose validity ended before the export day (``--option
  expired=include``), as the Mem0 source does.
"""

from __future__ import annotations

import re
from collections.abc import Iterator, Mapping, Sequence
from dataclasses import dataclass, field
from datetime import date
from pathlib import PurePosixPath
from typing import Any, TypeGuard

from palaia_hub.vault import permalink as pl

from .compose import build_item
from .items import SourceItem, parse_json
from .models import ImportOptions, MappedNote, SkippedItem
from .timestamps import normalize_time, source_times

#: The ``--option`` keys :func:`map_records` reads, and their values.
OPTION_EXPIRED = "expired"
OPTION_SUPERSEDED = "superseded"
MODES = ("skip", "include")

TITLE_LIMIT = 80


@dataclass(frozen=True, slots=True)
class Record:
    """One memory of an API export, ready to map."""

    #: The record's id in its system: the identity of the imported item.
    key: str
    #: The memory's text, all of it (a capture keeps every line under ``[raw]``).
    text: str
    #: Who or what the record belongs to, in prose ("graph alex").
    owner: str
    #: The folder under ``imported/<source>/`` for ``--as note`` (``alex/facts``).
    folder: str
    #: What the record is, in prose: "fact", "memory", "entity summary".
    kind: str
    #: Title; the text's first line when ``None``.
    title: str | None = None
    created: Any = None
    updated: Any = None
    #: The tool's own field names for ``created``/``updated`` (provenance of the times).
    created_field: str = "created_at"
    updated_field: str = "updated_at"
    tags: Sequence[str] = ()
    provenance: Mapping[str, Any] = field(default_factory=dict)
    #: Lines added under the text (a validity window, a replacement).
    notes: Sequence[str] = ()
    #: Why the system no longer counts this record, when it does not.
    superseded: str | None = None
    #: The last day the record holds, when the system says so.
    valid_until: date | None = None
    note_type: str = "note"
    #: How the system came by the record, for the capture's ``[why]``.
    verb: str = "extracted"


def load_json(item: SourceItem) -> Any:
    """The JSON document in ``item``, or ``None`` when it is not JSON.

    A document that is a JSON string holding JSON (a value serialized twice,
    as some tools write their exports) is read through.
    """
    try:
        document = parse_json(item.text)
    except ValueError:
        return None
    if isinstance(document, str):
        try:
            return parse_json(document)
        except ValueError:
            return None
    return document


def as_list(value: Any) -> list[Any]:
    """``value`` when it is a list, else an empty one: a field of the wrong
    type in a damaged export is read as absent, never iterated (#905)."""
    return value if isinstance(value, list) else []


def file_stem(item: SourceItem) -> str:
    """The item's file name without its suffix."""
    return PurePosixPath(item.name).stem


def is_text(value: Any) -> TypeGuard[str]:
    return isinstance(value, str) and bool(value.strip())


def mode(options: ImportOptions, key: str) -> tuple[str, SkippedItem | None]:
    """``skip`` or ``include`` for ``key``; an unknown value is reported."""
    value = options.extra.get(key, "skip")
    if value in MODES:
        return value, None
    return "skip", SkippedItem(
        f"--option {key}",
        f"unknown value {value!r} for option {key!r}; use 'skip' or 'include'. "
        f"Items of that kind were skipped.",
    )


def reference_day(options: ImportOptions, item: SourceItem, *, made: Any = None) -> date | None:
    """The day the export was made: ``--exported-at``, else the time the
    export itself records (``made``, as a Holographic snapshot's ``SNAP.made``),
    else the file's time; ``None`` when none is known."""
    for raw in (options.exported_at, made):
        if raw:
            value, _ = normalize_time(raw)
            if value is not None:
                return date.fromisoformat(value[:10])
    return item.mtime.date() if item.mtime is not None else None


def day(raw: Any) -> date | None:
    """The calendar day of an ISO 8601 time (UTC), or ``None``."""
    value, _ = normalize_time(raw)
    return date.fromisoformat(value[:10]) if value is not None else None


def title_of(text: str) -> str:
    """The text's first line, shortened at a word boundary."""
    first = next((line for line in text.splitlines() if line.strip()), "")
    line = " ".join(first.split()).rstrip(" :;,")
    if len(line) <= TITLE_LIMIT:
        return line
    cut = line[:TITLE_LIMIT].rsplit(" ", 1)[0]
    return f"{cut}…"


def path_part(text: str) -> str:
    """``text`` as one path segment: a "/" in a name is no folder of the source."""
    return re.sub(r"[/\\]", " ", text).strip() or "unnamed"


def slug_tags(values: Any) -> list[str]:
    """Slugified, de-duplicated tags from a list of strings."""
    if not isinstance(values, list):
        return []
    tags: list[str] = []
    for value in values:
        slug = pl.slugify(value) if isinstance(value, str) else ""
        if slug and slug not in tags:
            tags.append(slug)
    return tags


def without_none(values: Mapping[str, Any]) -> dict[str, Any]:
    """``values`` without the keys whose value is ``None`` or empty."""
    return {key: value for key, value in values.items() if value not in (None, "", [], {})}


def map_records(
    source: str,
    *,
    label: str,
    item: SourceItem,
    records: Sequence[Record],
    options: ImportOptions,
    seen: set[str],
    made: Any = None,
) -> Iterator[MappedNote | SkippedItem]:
    """Map the records of one export file (see the module docstring).

    ``seen`` collects the keys mapped so far in this import: a record that
    several files carry is imported once. ``made`` is the time the export
    records itself, if it does (see :func:`reference_day`).
    """
    expired_mode = options.extra.get(OPTION_EXPIRED, "skip")
    superseded_mode = options.extra.get(OPTION_SUPERSEDED, "skip")
    reference = reference_day(options, item, made=made)
    for record in records:
        if record.key in seen:
            continue
        seen.add(record.key)
        yield _map_record(
            source,
            label=label,
            item=item,
            record=record,
            options=options,
            reference=reference,
            include_expired=expired_mode == "include",
            include_superseded=superseded_mode == "include",
        )


def option_problems(options: ImportOptions) -> Iterator[SkippedItem]:
    """One report line per unknown ``expired``/``superseded`` value."""
    for key in (OPTION_EXPIRED, OPTION_SUPERSEDED):
        _, problem = mode(options, key)
        if problem is not None:
            yield problem


def _article(noun: str) -> str:
    return "An" if noun[:1].lower() in "aeiou" else "A"


def _map_record(
    source: str,
    *,
    label: str,
    item: SourceItem,
    record: Record,
    options: ImportOptions,
    reference: date | None,
    include_expired: bool,
    include_superseded: bool,
) -> MappedNote | SkippedItem:
    where = f"{item.path}#{record.key}"
    text = record.text.strip()
    if not text:
        return SkippedItem(where, f"{label} {record.kind} {record.key} has no text; not imported")
    if record.superseded is not None and not include_superseded:
        return SkippedItem(
            where,
            f"{record.superseded}; skipped as superseded. Fix: import it anyway with the "
            f"option {OPTION_SUPERSEDED}=include (--option {OPTION_SUPERSEDED}=include on "
            f"the command line).",
        )
    if record.valid_until is not None and reference is None and not include_expired:
        # Without the export's day nobody can tell whether the record still
        # held: it is not imported as if it did (rc16 review, issue #905).
        return SkippedItem(
            where,
            f"{label} {record.kind} {record.key} holds until "
            f"{record.valid_until.isoformat()}, and the day of the export is unknown (the "
            f"file has no time); skipped. Fix: give the export's date (exported_at, "
            f"--exported-at on the command line), or import it anyway with the option "
            f"{OPTION_EXPIRED}=include (--option {OPTION_EXPIRED}=include on the command line).",
        )
    ended = (
        record.valid_until is not None and reference is not None and record.valid_until < reference
    )
    if ended and not include_expired:
        return SkippedItem(
            where,
            f"{label} {record.kind} {record.key} stopped holding on "
            f"{record.valid_until.isoformat() if record.valid_until else ''}, before the export "
            f"({reference}); skipped. Fix: import it anyway with the option "
            f"{OPTION_EXPIRED}=include (--option {OPTION_EXPIRED}=include on the command line).",
        )
    notes = list(record.notes)
    if record.superseded is not None:
        notes.append(f"{record.superseded}.")
    title = record.title or title_of(text)
    times = source_times(
        item,
        tool_created=(record.created_field, record.created),
        tool_updated=(record.updated_field, record.updated if record.updated else record.created),
        use_filename=False,
    )
    provenance = dict(record.provenance)
    destination = options.destination or "capture"
    if destination == "capture":
        return build_item(
            source,
            label=label,
            path=item.path,
            key=record.key,
            title=title,
            body="\n".join([text, *notes]),
            options=options,
            destination="capture",
            tags=record.tags,
            times=times,
            provenance=provenance,
            why=(
                f"{_article(record.kind)} {record.kind} {label} {record.verb} ({record.owner}); "
                f"unreviewed. File it where it belongs, merge it with what the memory already "
                f"knows, or discard it."
            ),
            source_line=(
                f"{label} {record.kind} {record.key} ({record.owner}), {item.path}"
                + (f", exported {options.exported_at}" if options.exported_at else "")
            ),
        )
    body = "\n".join([text, "", *[f"- [{source}] {line}" for line in notes]]) if notes else text
    folder = f"{record.folder.strip('/')}/" if record.folder.strip("/") else ""
    return build_item(
        source,
        label=label,
        path=item.path,
        key=record.key,
        display_path=f"{folder}{path_part(title)}.md",
        title=title,
        body=body,
        options=options,
        destination="note",
        sentence=True,  # a title made from the text
        note_type=record.note_type,
        tags=record.tags,
        times=times,
        provenance=provenance,
    )


__all__ = [
    "MODES",
    "OPTION_EXPIRED",
    "OPTION_SUPERSEDED",
    "Record",
    "as_list",
    "day",
    "file_stem",
    "is_text",
    "load_json",
    "map_records",
    "mode",
    "option_problems",
    "path_part",
    "reference_day",
    "slug_tags",
    "title_of",
    "without_none",
]
