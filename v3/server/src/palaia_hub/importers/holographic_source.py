"""Import Holographic facts, from the JSON of its memory map (issue #742).

Holographic (https://github.com/itpartypattaya/hermes-plugin-holographic,
MIT) is a Hermes Agent memory provider: a local SQLite fact store,
``$HERMES_HOME/memory_store.db`` for a profile (a chat scope has its own
``.db``), with versions, trust scores and the names a fact links. Its
official read-only way out is the memory map: ``python <plugin
dir>/memory_map.py --store <db> --json`` prints one JSON snapshot of one
store (``docs/memory-map.md`` and ``memory_map.py`` at commit ``0516b88``,
2026-12-11, plugin 0.50.2; the doc marks the map experimental, its
``schema_version`` 1). Top-level keys: ``schema_version``, ``SNAP``
(``store``, ``counts``, ``limits``), ``ENT`` (names: ``id``, ``name``,
``type``, ``aliases``), ``FACTS`` (current and ended facts: ``id``,
``text``, ``ents``, ``cat``, ``origin``, ``trust``, ``trust_level``,
``status``, ``from``, ``to``, ``rec``, ``first``, ``via``, ``chat``,
``by``, ``versions``, ``mergedFrom``, ``weak``, ...), ``CONFLICTS``,
``PENDING``, ``TOMBS`` (forgotten: id and day only), ``MERGES``,
``HIDDEN`` (kept out of answers by its screen: no text), ``FEED``,
``ATTEMPTS``. By default the map keeps 1000 facts and 300 names;
``--max-facts 0 --max-entities 0`` lift that, and the export step passes
both. The fixture ``import-holographic`` is the map of a store the plugin
itself wrote (see its README).

The snapshot names the store only by its file name, the same
``memory_store.db`` for every profile, so the export step names each file
after its profile (``holographic-export/<profile>.json``) and the file's
name is the owner: a fact's identity is ``<file name>/<fact id>``.

Mapping: each fact's current text is a capture (``--as note``: a note
under ``<file name>/``), its days and the names it links under ``[raw]``.
A fact that ended (``status`` ``ended``, ``to`` before the export day) is
skipped as expired, an earlier text of a fact (a ``changed`` version) as
superseded, each unless asked for. A corrected version never held and has
no text; forgotten and screened facts have none in the map either: they
are counted in the report, not imported. Merged copies are part of the
fact they were merged into.
"""

from __future__ import annotations

from collections.abc import Iterator, Mapping, Sequence
from typing import Any

from .api_export import (
    Record,
    day,
    file_stem,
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

NAME = "holographic"
LABEL = "Holographic"

NOT_AN_EXPORT_REASON = (
    "not a Holographic memory map: expected the JSON of 'memory_map.py --store <db> --json' "
    '(see docs/import-mappings.md, "Holographic")'
)
#: The map's keys every snapshot carries (docs/memory-map.md, "The JSON").
_MAP_KEYS = frozenset({"schema_version", "SNAP", "FACTS", "TOMBS", "HIDDEN"})
_HIDDEN_WHY = {
    "credential": "a credential",
    "instruction": "an instruction to the assistant",
    "markup": "hidden markup",
}


def _snapshot(document: Any) -> Mapping[str, Any] | None:
    if not isinstance(document, dict) or not _MAP_KEYS <= document.keys():
        return None
    return document if isinstance(document.get("FACTS"), list) else None


#: The parts of a map the import reads, and the JSON shape each must have.
_SHAPES: tuple[tuple[str, type, bool], ...] = (
    ("SNAP", dict, True),
    ("TOMBS", list, True),
    ("HIDDEN", list, True),
    ("ENT", list, False),
    ("CONFLICTS", list, False),
)


def _malformed(snapshot: Mapping[str, Any]) -> str | None:
    """Why the map cannot be read, when one of its parts has the wrong shape
    (rc16 review, issue #906): reported, never a crash of the import."""
    for key, shape, required in _SHAPES:
        value = snapshot.get(key)
        if value is None and not required:
            continue
        if not isinstance(value, shape):
            kind = "an object" if shape is dict else "a list"
            return (
                f"a Holographic memory map whose {key!r} is not {kind}; the file is damaged "
                f"or no map of 'memory_map.py --json'; not imported. Fix: export the map again."
            )
    return None


def _list(value: Any) -> list[Any]:
    """``value`` when it is a list, else nothing (a damaged field)."""
    return value if isinstance(value, list) else []


def _is_fact(entry: Any) -> bool:
    return isinstance(entry, dict) and isinstance(entry.get("id"), int)


class HolographicSource:
    """Holographic facts, from its memory map's JSON."""

    name = NAME
    label = LABEL

    def wants(self, path: str) -> bool:
        return path.lower().endswith(".json")

    def detect(self, items: Sequence[SourceItem]) -> int:
        # SNAP/FACTS/TOMBS/HIDDEN in capitals is the memory map's own shape.
        for item in items:
            if self.wants(item.path) and _snapshot(load_json(item)) is not None:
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
            snapshot = _snapshot(load_json(item))
            if snapshot is None:
                yield SkippedItem(item.path, NOT_AN_EXPORT_REASON)
                continue
            problem = _malformed(snapshot)
            if problem is not None:
                yield SkippedItem(item.path, problem)
                continue
            store = file_stem(item)
            yield from _snapshot_skips(item, snapshot)
            names = _names(snapshot.get("ENT"))
            conflicts = _conflicts(snapshot.get("CONFLICTS"))
            records: list[Record] = []
            for index, entry in enumerate(snapshot["FACTS"]):
                if not _is_fact(entry):
                    yield SkippedItem(
                        f"{item.path}#{index}", "not a Holographic fact (no numeric 'id'); skipped"
                    )
                    continue
                records.extend(_records(entry, store, snapshot, names, conflicts))
            # The map says when it was made: the day expired facts are
            # judged by, when no export date was given (issue #906).
            yield from map_records(
                NAME,
                label=LABEL,
                item=item,
                records=records,
                options=options,
                seen=seen,
                made=snapshot["SNAP"].get("made"),
            )


def _snapshot_skips(item: SourceItem, snapshot: Mapping[str, Any]) -> Iterator[SkippedItem]:
    """What the map says is in the store but carries no text to import."""
    limits = snapshot["SNAP"].get("limits") or {}
    facts = limits.get("facts") if isinstance(limits, dict) else None
    if isinstance(facts, dict) and isinstance(facts.get("total"), int):
        shown, total = facts.get("shown"), facts["total"]
        if isinstance(shown, int) and shown < total:
            yield SkippedItem(
                f"{item.path}#limits",
                f"the map holds {shown} of the store's {total} facts; the others are not in "
                f"the file. Fix: export again with --max-facts 0 --max-entities 0.",
            )
    tombs = [t for t in snapshot["TOMBS"] if isinstance(t, dict)]
    if tombs:
        yield SkippedItem(
            f"{item.path}#forgotten",
            f"{len(tombs)} forgotten fact{'' if len(tombs) == 1 else 's'}: Holographic keeps "
            f"only the number and the day, no text; not imported",
        )
    for hidden in snapshot["HIDDEN"]:
        if not isinstance(hidden, dict):
            continue
        why = _HIDDEN_WHY.get(str(hidden.get("why")), "something its screen refuses")
        yield SkippedItem(
            f"{item.path}#{hidden.get('id')}",
            f"Holographic keeps this fact out of answers ({why}) and the map leaves out its "
            f"text; not imported",
        )


def _names(entities: Any) -> dict[int, str]:
    return {
        e["id"]: str(e["name"])
        for e in _list(entities)
        if isinstance(e, dict) and isinstance(e.get("id"), int) and is_text(e.get("name"))
    }


def _conflicts(conflicts: Any) -> dict[int, list[int]]:
    """Fact id → the ids of the facts Holographic sees it contradict."""
    pairs: dict[int, list[int]] = {}
    for conflict in _list(conflicts):
        if not isinstance(conflict, dict):
            continue
        a, b = conflict.get("a"), conflict.get("b")
        if isinstance(a, int) and isinstance(b, int):
            pairs.setdefault(a, []).append(b)
            pairs.setdefault(b, []).append(a)
    return pairs


def _records(
    fact: Mapping[str, Any],
    store: str,
    snapshot: Mapping[str, Any],
    names: Mapping[int, str],
    conflicts: Mapping[int, list[int]],
) -> Iterator[Record]:
    fact_id = int(fact["id"])
    linked = [names[i] for i in _list(fact.get("ents")) if isinstance(i, int) and i in names]
    category = fact.get("cat") if is_text(fact.get("cat")) else None
    owner = f"store {store}"
    common = without_none(
        {
            "store": store,
            "store_file": snapshot["SNAP"].get("store"),
            "fact_id": fact_id,
            "category": category,
            "entities": linked or None,
        }
    )
    notes: list[str] = []
    window = _window(fact.get("from"), fact.get("to"))
    if window:
        notes.append(window)
    if linked:
        notes.append("About: " + ", ".join(linked) + ".")
    if fact.get("origin") == "inferred":
        notes.append("Holographic inferred this fact; nobody stated it.")
    contradicts = sorted(conflicts.get(fact_id, []))
    if contradicts:
        notes.append(
            "Holographic sees a contradiction with fact "
            + ", ".join(f"#{other}" for other in contradicts)
            + "."
        )
    ended = fact.get("status") == "ended"
    yield Record(
        key=f"{store}/{fact_id}",
        text=str(fact.get("text") or ""),
        owner=owner,
        folder=path_part(store),
        kind="fact",
        verb="stored",
        created=fact.get("first"),
        created_field="first",
        updated=fact.get("rec"),
        updated_field="rec",
        tags=slug_tags([category] if category else []),
        provenance={
            **common,
            **without_none(
                {
                    "status": fact.get("status"),
                    "origin": fact.get("origin"),
                    "trust": fact.get("trust"),
                    "trust_level": fact.get("trust_level"),
                    "valid_from": fact.get("from"),
                    "valid_to": fact.get("to"),
                    "via": fact.get("via"),
                    "chat": fact.get("chat"),
                    "by": fact.get("by"),
                    "confirmations": fact.get("conf") or None,
                    "recalls": fact.get("recalls"),
                    "helpful": fact.get("helpful"),
                    "weak": fact.get("weak") or None,
                    "contradicts": contradicts or None,
                    "merged_from": [
                        m.get("id") for m in _list(fact.get("mergedFrom")) if isinstance(m, dict)
                    ]
                    or None,
                }
            ),
        },
        notes=notes,
        valid_until=day(fact.get("to")) if ended else None,
    )
    current = fact.get("text")
    for version in _list(fact.get("versions")):
        if not isinstance(version, dict) or version.get("status") != "changed":
            continue
        text = version.get("text")
        if not is_text(text) or text == current:
            continue
        seq = version.get("seq")
        window = _window(version.get("from"), version.get("to"))
        yield Record(
            key=f"{store}/{fact_id}/v{seq}",
            text=str(text),
            owner=owner,
            folder=path_part(store),
            kind="earlier text of a fact",
            verb="stored",
            created=version.get("rec"),
            created_field="rec",
            updated=version.get("closed"),
            updated_field="closed",
            tags=slug_tags([category] if category else []),
            provenance={
                **common,
                **without_none(
                    {
                        "version": seq,
                        "status": "changed",
                        "valid_from": version.get("from"),
                        "valid_to": version.get("to"),
                        "via": version.get("via"),
                    }
                ),
            },
            notes=[window] if window else [],
            superseded=(
                f"Holographic replaced this text of fact {fact_id}"
                + (f"; it held until {version.get('to')}" if is_text(version.get("to")) else "")
            ),
        )


def _window(start: Any, end: Any) -> str | None:
    if is_text(start) and is_text(end):
        return f"Holds from {start} until {end}."
    if is_text(start):
        return f"Holds from {start} on."
    if is_text(end):
        return f"Holds until {end}."
    return None


SOURCE = HolographicSource()

__all__ = ["LABEL", "NAME", "NOT_AN_EXPORT_REASON", "SOURCE"]
