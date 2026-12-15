"""Import the knowledge graph of a MemPalace palace (issue #742).

MemPalace (https://github.com/MemPalace/mempalace, MIT) keeps its temporal
knowledge graph in SQLite (``knowledge_graph.sqlite3``); its Markdown export
(``mempalace export``, covered by the Markdown importer) leaves the graph
out. The official way out of the graph is MemPalace's own MCP tool
``mempalace_kg_timeline``: called without ``entity`` it pages through every
fact, ``limit`` at most 100 per page. This source reads what that tool
returns, so it never depends on MemPalace's internal table layout.

Accepted input, every file a ``.json`` or ``.jsonl``:

- the text of one ``mempalace_kg_timeline`` result, as an agent connected
  to MemPalace receives it — ``{"entity", "timeline": [...], "count",
  "total", "offset", "limit"}`` (plus ``"notice"`` when the palace has a
  stray legacy graph);
- the JSON-RPC lines of a stdio session with ``python -m
  mempalace.mcp_server`` (the shell route in ``docs/import-mappings.md``):
  every ``tools/call`` response whose text is such a page.

Format taken from MemPalace v3.12.0 (tag ``v3.12.0``, commit ``4df7b83``):
``mempalace/mcp_server/tools_kg.py`` (``tool_kg_timeline``),
``mempalace/knowledge_graph.py`` (``KnowledgeGraph.timeline``: ``subject``,
``predicate``, ``object``, ``valid_from``, ``valid_to``, ``current``;
order ``valid_from ASC NULLS LAST, id ASC``), ``mempalace/mcp_server/
schemas.py`` (``limit`` 1..100) and ``mempalace/mcp_server/protocol.py``
(``_tool_call_response``: ``json.dumps(result, indent=2,
ensure_ascii=False)`` as MCP text content). The golden fixture was produced
by that release itself (``server/tests/fixtures/import-mempalace/README.md``).

Mapping (``docs/import-mappings.md`` "MemPalace knowledge graph"):

- default: one inbox capture per fact (machine-extracted facts are
  unreviewed claims, issue #742); ``[entity]`` is the fact's subject, the
  ``[raw]`` the fact with its validity window. A fact with ``valid_to`` set
  is no longer true: it is still imported, worded as history, never as a
  current fact;
- ``--as note``: one note per subject entity under ``imported/mempalace/``,
  current facts as relation lines (``- works_on [[Vega]] (since …)``),
  ended facts as ``- [history]`` lines.

A fact's identity is its subject, predicate, object and validity window —
the same rule MemPalace's own ``kg import-legacy`` uses to recognise a fact
already present — with entity names in MemPalace's canonical form, so a
re-run finds every fact again and an ended or re-opened fact is a new one.
"""

from __future__ import annotations

import json
import re
import unicodedata
from collections.abc import Callable, Iterator, Sequence
from dataclasses import dataclass
from typing import Any

from palaia_hub.vault import permalink as pl

from .compose import build_item
from .items import SourceItem, parse_json
from .models import ImportOptions, MappedNote, SkippedItem
from .timestamps import SourceTimes, source_times

NAME = "mempalace"
LABEL = "MemPalace knowledge graph"

#: The tool whose result this source reads, named in every hint.
TIMELINE_TOOL = "mempalace_kg_timeline"
#: Keys every timeline page carries (``tool_kg_timeline``).
_PAGE_KEYS = frozenset({"entity", "timeline", "count", "total", "offset", "limit"})
_SUFFIXES = (".json", ".jsonl")

NOT_AN_EXPORT_REASON = (
    f"not a MemPalace knowledge-graph export: expected the text of a {TIMELINE_TOOL} "
    f"result (see docs/import-mappings.md, 'MemPalace knowledge graph')"
)

#: A relation type palaia's grammar takes bare (format spec §5.2).
_BARE_TYPE_RE = re.compile(r"^[a-z]+(?:_[a-z]+)*$")
#: Characters a wikilink target cannot hold (format spec §5.2).
_NO_LINK_CHARS = frozenset("[]|#\n")


@dataclass(frozen=True, slots=True)
class Fact:
    """One fact of the graph, as ``tool_kg_timeline`` reports it."""

    subject: str
    predicate: str
    object: str
    valid_from: str | None
    valid_to: str | None
    #: The export file that held it (first one when it appears twice).
    path: str

    @property
    def current(self) -> bool:
        return self.valid_to is None

    @property
    def key(self) -> str:
        """The fact's identity: canonical names, predicate, validity window."""
        return json.dumps(
            [
                canonical_name(self.subject),
                self.predicate,
                canonical_name(self.object),
                self.valid_from,
                self.valid_to,
            ],
            ensure_ascii=False,
        )


@dataclass(frozen=True, slots=True)
class _Page:
    path: str
    entity: str
    offset: int
    count: int
    total: int
    facts: tuple[Fact, ...]
    #: The subjects (canonical) of the entries that could not be read;
    #: ``None`` for one whose subject cannot be read either.
    unreadable: tuple[str | None, ...] = ()


def canonical_name(name: str) -> str:
    """MemPalace's canonical entity name: NFC, lower case, whitespace collapsed.

    Mirrors ``canonical_entity_name`` in ``mempalace/knowledge_graph.py``
    (v3.12.0), so a later change of a name's spelling is the same entity.
    """
    text = unicodedata.normalize("NFC", name or "").lower().strip()
    return re.sub(r"\s+", " ", text)


def _documents(text: str) -> list[Any]:
    """The JSON values in ``text``: one document, or one per line (JSON-RPC)."""
    try:
        return [parse_json(text)]
    except ValueError:
        pass
    documents: list[Any] = []
    for line in text.splitlines():
        if not line.strip():
            continue
        try:
            documents.append(parse_json(line))
        except ValueError:
            return []
    return documents


def _payloads(document: Any, errors: list[str]) -> Iterator[dict[str, Any]]:
    """Every timeline page inside ``document``, unwrapping MCP and JSON-RPC.

    A tool or protocol error met on the way is appended to ``errors``.
    """
    if not isinstance(document, dict):
        return
    if isinstance(document.get("timeline"), list) and _PAGE_KEYS <= document.keys():
        yield document
        return
    if "jsonrpc" in document:
        error = document.get("error")
        if isinstance(error, dict):
            errors.append(f"the MemPalace server answered with an error: {error.get('message')}")
            return
        yield from _payloads(document.get("result"), errors)
        return
    content = document.get("content")
    if isinstance(content, list):
        for part in content:
            if isinstance(part, dict) and part.get("type") == "text":
                try:
                    inner = parse_json(str(part.get("text", "")))
                except ValueError:
                    continue
                if isinstance(inner, dict) and isinstance(inner.get("error"), str):
                    errors.append(f"{TIMELINE_TOOL} returned an error: {inner['error']}")
                    continue
                yield from _payloads(inner, errors)
        return
    if isinstance(document.get("error"), str) and len(document) <= 2:
        errors.append(f"{TIMELINE_TOOL} returned an error: {document['error']}")


def _int(value: Any) -> int | None:
    return value if isinstance(value, int) and not isinstance(value, bool) else None


def _optional_text(value: Any) -> str | None:
    """A non-empty string value, stripped; ``None`` for anything else."""
    if not isinstance(value, str):
        return None
    return value.strip() or None


def _read_pages(item: SourceItem) -> tuple[list[_Page], list[SkippedItem]]:
    """The timeline pages in one export file, and what could not be read."""
    errors: list[str] = []
    payloads = [
        payload for document in _documents(item.text) for payload in _payloads(document, errors)
    ]
    skipped = [SkippedItem(item.path, error) for error in errors]
    if not payloads:
        if not errors:
            skipped.append(SkippedItem(item.path, NOT_AN_EXPORT_REASON))
        return [], skipped
    pages: list[_Page] = []
    for payload in payloads:
        facts: list[Fact] = []
        unreadable: list[str | None] = []
        for index, entry in enumerate(payload["timeline"]):
            fact = _fact(entry, item.path)
            if fact is None:
                subject = _optional_text(entry.get("subject")) if isinstance(entry, dict) else None
                unreadable.append(canonical_name(subject) if subject else None)
                skipped.append(
                    SkippedItem(
                        f"{item.path}#{(_int(payload.get('offset')) or 0) + index}",
                        "a timeline entry without subject, predicate or object; not imported",
                    )
                )
                continue
            facts.append(fact)
        pages.append(
            _Page(
                path=item.path,
                entity=str(payload.get("entity") or "all"),
                offset=_int(payload.get("offset")) or 0,
                count=_int(payload.get("count")) or len(payload["timeline"]),
                total=_int(payload.get("total")) or 0,
                facts=tuple(facts),
                unreadable=tuple(unreadable),
            )
        )
    return pages, skipped


def _fact(entry: Any, path: str) -> Fact | None:
    if not isinstance(entry, dict):
        return None
    subject, predicate, obj = (
        _optional_text(entry.get(key)) for key in ("subject", "predicate", "object")
    )
    if subject is None or predicate is None or obj is None:
        return None
    return Fact(
        subject=subject,
        predicate=predicate,
        object=obj,
        valid_from=_optional_text(entry.get("valid_from")),
        valid_to=_optional_text(entry.get("valid_to")),
        path=path,
    )


def _missing_ranges(pages: Sequence[_Page]) -> tuple[int, list[tuple[int, int]]]:
    """``(total, gaps)`` of one paged listing: the offsets no page covered."""
    total = max(page.total for page in pages)
    covered = sorted((page.offset, page.offset + page.count) for page in pages if page.count)
    gaps: list[tuple[int, int]] = []
    position = 0
    for start, end in covered:
        if start > position:
            gaps.append((position, start))
        position = max(position, end)
    if position < total:
        gaps.append((position, total))
    return total, gaps


def _gap_skip(pages: Sequence[_Page]) -> SkippedItem | None:
    total, gaps = _missing_ranges(pages)
    if not gaps:
        return None
    missing = sum(end - start for start, end in gaps)
    spans = ", ".join(
        f"{start}-{end - 1}" if end - start > 1 else str(start) for start, end in gaps
    )
    scope = "" if pages[0].entity == "all" else f" for entity {pages[0].entity!r}"
    return SkippedItem(
        pages[0].path,
        f"the export misses {missing} of the {total} facts MemPalace reported{scope} "
        f"(positions {spans}). Fix: call {TIMELINE_TOOL} with those offsets, add the "
        f"results to the export folder and import again; facts already imported are "
        f"recognised and not written twice.",
    )


def _covered(complete: Sequence[tuple[str, frozenset[str]]]) -> Callable[[str], bool]:
    """Whether the export holds every fact of a subject (by canonical name):
    a complete listing of the whole graph, or of that entity's own facts,
    with no unreadable entry about that subject.

    ``complete`` holds each listing without a gap, as ``(entity, the
    subjects of its unreadable entries)``; a listing with an unreadable
    entry of unknown subject is complete for no subject and left out.
    """

    def covered(canonical: str) -> bool:
        return any(
            (entity == "all" or canonical_name(entity) == canonical) and canonical not in broken
            for entity, broken in complete
        )

    return covered


def _incomplete_note_reason(subject: str) -> str:
    return (
        f"no note about {subject}: the export lacks part of its facts (no complete "
        f"{TIMELINE_TOOL} listing of the whole graph or of {subject}, or an entry "
        f"about it that cannot be read), and a note imported once is not completed "
        f"by a later import. Fix: export the whole "
        f"timeline as docs/import-mappings.md ('MemPalace knowledge graph') shows and "
        f"import again, or import the facts as captures (the default) instead of notes."
    )


def _validity(fact: Fact) -> str:
    """One plain sentence on when the fact holds."""
    start, end = fact.valid_from, fact.valid_to
    if end is None:
        since = f"since {start}" if start else "since a date MemPalace did not record"
        return f"Valid {since}; current in MemPalace when exported."
    span = f"from {start} until {end}" if start else f"until {end} (start not recorded)"
    return f"Valid {span}; no longer true. History, not a current fact."


def _plain(text: str) -> str:
    return " ".join(text.split())


def _linkable(name: str) -> bool:
    return (
        bool(name) and not _NO_LINK_CHARS.intersection(name) and not pl.volatility_violations(name)
    )


def _relation_line(fact: Fact) -> str:
    """A current fact as a note line: a relation where the grammar allows."""
    predicate, obj = _plain(fact.predicate), _plain(fact.object)
    since = f" (since {fact.valid_from})" if fact.valid_from else ""
    if _linkable(obj):
        if _BARE_TYPE_RE.match(predicate):
            return f"- {predicate} [[{obj}]]{since}"
        if '"' not in predicate:
            return f'- "{predicate}" [[{obj}]]{since}'
    context = f"since {fact.valid_from}" if fact.valid_from else "current"
    return f"- [fact] {predicate} {obj} ({context})"


def _history_line(fact: Fact) -> str:
    start = f"{fact.valid_from} to " if fact.valid_from else "until "
    return f"- [history] {_plain(fact.predicate)} {_plain(fact.object)} ({start}{fact.valid_to})"


class MemPalaceSource:
    """The MemPalace knowledge graph, read from ``mempalace_kg_timeline`` pages."""

    name = NAME
    label = LABEL

    def wants(self, path: str) -> bool:
        return path.lower().endswith(_SUFFIXES)

    def detect(self, items: Sequence[SourceItem]) -> int:
        # A page of mempalace_kg_timeline carries a key set only that tool
        # writes: a marker, not shareable evidence.
        for item in items:
            if not self.wants(item.path):
                continue
            pages, _ = _read_pages(item)
            if pages:
                return 100
        return 0

    def map(
        self, items: Sequence[SourceItem], options: ImportOptions
    ) -> Iterator[MappedNote | SkippedItem]:
        pages: list[_Page] = []
        by_path = {item.path: item for item in items}
        for item in items:
            if not self.wants(item.path):
                continue
            found, skipped = _read_pages(item)
            pages.extend(found)
            yield from skipped
        listings: dict[str, list[_Page]] = {}
        for page in pages:
            listings.setdefault(page.entity, []).append(page)
        facts: dict[str, Fact] = {}
        complete: list[tuple[str, frozenset[str]]] = []
        for entity in sorted(listings):
            listing = sorted(listings[entity], key=lambda page: (page.offset, page.path))
            gap = _gap_skip(listing)
            # An unreadable entry is a fact the export lacks, like a gap; it
            # is reported where it was read.
            broken = {subject for page in listing for subject in page.unreadable}
            if gap is not None:
                yield gap
            elif None not in broken:
                complete.append((entity, frozenset(s for s in broken if s is not None)))
            for page in listing:
                for fact in page.facts:
                    facts.setdefault(fact.key, fact)
        if not facts:
            return
        destination = options.destination or "capture"
        if destination == "capture":
            for fact in facts.values():
                yield self._capture(fact, by_path[fact.path], options)
        else:
            yield from self._entity_notes(
                list(facts.values()), by_path, options, _covered(complete)
            )

    def _capture(self, fact: Fact, item: SourceItem, options: ImportOptions) -> MappedNote:
        subject = _plain(fact.subject)
        if fact.current:
            why = (
                f"A fact MemPalace extracted about {subject}; unreviewed. File it on the "
                f"note about {subject}, merge it with what the memory already knows, or "
                f"discard it."
            )
        else:
            why = (
                f"A fact MemPalace records as no longer true about {subject}. Keep it only "
                f"as history on the note about {subject}, never as a current fact."
            )
        provenance: dict[str, Any] = {
            "subject": fact.subject,
            "predicate": fact.predicate,
            "object": fact.object,
            "current": fact.current,
        }
        if fact.valid_from is not None:
            provenance["valid_from"] = fact.valid_from
        if fact.valid_to is not None:
            provenance["valid_to"] = fact.valid_to
        return build_item(
            NAME,
            label=LABEL,
            path=fact.path,
            key=fact.key,
            content=fact.key,  # the normalised fact is the identity
            title=subject,
            body=f"{subject} {_plain(fact.predicate)} {_plain(fact.object)}\n{_validity(fact)}",
            options=options,
            destination="capture",
            times=_times(item),
            provenance=provenance,
            why=why,
        )

    def _entity_notes(
        self,
        facts: Sequence[Fact],
        by_path: dict[str, SourceItem],
        options: ImportOptions,
        covered: Callable[[str], bool],
    ) -> Iterator[MappedNote | SkippedItem]:
        entities: dict[str, list[Fact]] = {}
        for fact in facts:
            entities.setdefault(canonical_name(fact.subject), []).append(fact)
        for canonical, group in entities.items():
            subject = _plain(group[0].subject)
            if not covered(canonical):
                # A note imported once is never completed by a later import,
                # so a note that may lack facts is not written at all.
                yield SkippedItem(group[0].path, _incomplete_note_reason(subject))
                continue
            current = [fact for fact in group if fact.current]
            ended = [fact for fact in group if not fact.current]
            lines = [f"What the MemPalace knowledge graph records about {subject}.", ""]
            lines += [_relation_line(fact) for fact in current]
            lines += [_history_line(fact) for fact in ended]
            yield build_item(
                NAME,
                label=LABEL,
                path=group[0].path,
                key=f"entity:{canonical}",
                # A "/" in a name is no folder of the source.
                display_path=re.sub(r"[/\\]", " ", subject) + ".md",
                title=subject,
                body="\n".join(lines),
                options=options,
                destination="note",
                times=_times(by_path[group[0].path]),
                provenance={
                    "entity": group[0].subject,
                    "facts": len(current),
                    "history": len(ended),
                },
            )


def _times(item: SourceItem) -> SourceTimes:
    # The timeline carries no record time of its own (valid_from is when a
    # fact became true, not when it was written down); the export date in
    # the file name or the file's time is the best the source offers.
    return source_times(item)


SOURCE = MemPalaceSource()

__all__ = ["LABEL", "NAME", "NOT_AN_EXPORT_REASON", "SOURCE", "Fact", "MemPalaceSource"]
