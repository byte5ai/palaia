"""Shared mapping of temporal knowledge graphs: Zep and Graphiti (issue #742).

Graphiti (https://github.com/getzep/graphiti) is the open-source graph engine
Zep builds on; both keep memory as a graph of entity nodes and fact edges
with a validity window (``valid_at``/``invalid_at``) and a transaction time
(``expired_at``, set when a newer fact replaced the edge), plus the raw
episodes the graph was built from. The two export files differ only in
their keys; :mod:`zep_source` and :mod:`graphiti_source` parse their file
into :class:`GraphExport` and share the mapping here:

- a fact edge becomes one capture (``--as note``: a note under
  ``<graph>/facts/``), its text the fact, its validity window and the two
  entities it connects listed under it;
- an edge the system expired (``expired_at``) is skipped as superseded, one
  whose ``invalid_at`` lies before the export day as expired; the options
  ``superseded=include`` and ``expired=include`` bring them;
- an entity node, observation, community or thread summary with a summary
  becomes a capture of that summary (``--as note``: ``<graph>/entities/``,
  ``<graph>/summaries/``); a node without one is counted, not imported,
  since its facts carry it;
- episodes (the conversations and documents the graph was built from) are
  not memory: they are counted and left out unless ``episodes=include``,
  which imports each as a note under ``<graph>/episodes/``.
"""

from __future__ import annotations

from collections.abc import Iterator, Mapping, Sequence
from dataclasses import dataclass, field
from typing import Any

from .api_export import (
    Record,
    as_list,
    day,
    is_text,
    map_records,
    mode,
    option_problems,
    path_part,
    slug_tags,
    without_none,
)
from .compose import build_item
from .items import SourceItem
from .models import ImportOptions, MappedNote, SkippedItem
from .timestamps import source_times

OPTION_EPISODES = "episodes"

#: Labels every node carries; they say nothing about it.
_GENERIC_LABELS = frozenset({"entity", "episodic", "community"})


@dataclass(frozen=True, slots=True)
class GraphExport:
    """The parts of one export file, in the source's own records."""

    #: The graph's name in prose and as a folder: a user id, a group id.
    graph: str
    edges: list[Mapping[str, Any]] = field(default_factory=list)
    #: ``(kind, record)``: kind is "entity summary", "observation",
    #: "community summary" or "thread summary".
    summaries: list[tuple[str, Mapping[str, Any]]] = field(default_factory=list)
    episodes: list[Mapping[str, Any]] = field(default_factory=list)
    #: ``uuid -> name`` of the nodes, to name an edge's two ends.
    node_names: Mapping[str, str] = field(default_factory=dict)
    #: Provenance every record of the file carries (graph and user ids).
    common: Mapping[str, Any] = field(default_factory=dict)
    #: Where the file holds something that is no record (``edges/3``, or a
    #: whole part that is no list): reported, never dropped unseen.
    rejected: list[str] = field(default_factory=list)


def records_of(
    value: Any, part: str = "", rejected: list[str] | None = None
) -> list[Mapping[str, Any]]:
    """The objects of a list that carry a ``uuid``. With ``rejected``, the
    place of every other entry (``<part>/<index>``), and ``part`` itself when
    it is there but no list, is added to it (rc16 review, issue #905)."""
    if not isinstance(value, list):
        if value is not None and rejected is not None:
            rejected.append(part)
        return []
    records: list[Mapping[str, Any]] = []
    for index, entry in enumerate(value):
        if isinstance(entry, dict) and is_text(entry.get("uuid")):
            records.append(entry)
        elif rejected is not None:
            rejected.append(f"{part}/{index}")
    return records


def map_graph(
    source: str,
    *,
    label: str,
    items: Sequence[SourceItem],
    options: ImportOptions,
    parse: Any,
) -> Iterator[MappedNote | SkippedItem]:
    """Map every export file of one import. ``parse(item)`` returns a
    :class:`GraphExport` or the reason the file is none."""
    yield from option_problems(options)
    episodes_mode, bad = mode(options, OPTION_EPISODES)
    if bad is not None:
        yield bad
    seen: set[str] = set()
    for item in items:
        export = parse(item)
        if isinstance(export, str):
            yield SkippedItem(item.path, export)
            continue
        for where in export.rejected:
            yield SkippedItem(
                f"{item.path}#{where}",
                f"not a {label} record (an object with a 'uuid'); not imported",
            )
        records = [*_fact_records(label, export), *_summary_records(label, export)]
        yield from map_records(
            source, label=label, item=item, records=records, options=options, seen=seen
        )
        bare = [
            node
            for kind, node in export.summaries
            if kind == "entity summary" and not is_text(node.get("summary"))
        ]
        if bare:
            yield SkippedItem(
                f"{item.path}#entities",
                f"{_count(len(bare), 'entity', 'entities')} of {label} without a summary "
                f"(named in the facts that connect them); not imported on their own",
            )
        if not export.episodes:
            continue
        if episodes_mode != "include":
            yield SkippedItem(
                f"{item.path}#episodes",
                f"{_count(len(export.episodes), 'episode', 'episodes')} of {label}: the "
                f"conversations and documents {label} built its graph from, not memory; not "
                f"imported. Fix: import them as "
                f"notes with the option {OPTION_EPISODES}=include (--option "
                f"{OPTION_EPISODES}=include on the command line).",
            )
            continue
        for episode in export.episodes:
            key = str(episode["uuid"])
            if key in seen:
                continue
            seen.add(key)
            yield _episode_note(source, label, item, export, episode, options)


def _count(number: int, one: str, many: str) -> str:
    return f"{number} {one if number == 1 else many}"


def _ends(edge: Mapping[str, Any]) -> tuple[str, str]:
    """The names of an edge's source and target entity."""

    def name(side: str) -> str:
        own = edge.get(f"{side}_node_name")
        return own if is_text(own) else ""

    return name("source"), name("target")


def _fact_records(label: str, export: GraphExport) -> Iterator[Record]:
    for edge in export.edges:
        # A fact without text is reported by map_records ("has no text").
        raw = edge.get("fact")
        fact = raw if isinstance(raw, str) else ""
        source_name, target_name = _ends(edge)
        source_name = source_name or export.node_names.get(str(edge.get("source_node_uuid")), "")
        target_name = target_name or export.node_names.get(str(edge.get("target_node_uuid")), "")
        relation = edge.get("name") if is_text(edge.get("name")) else ""
        notes: list[str] = []
        if source_name and target_name:
            notes.append(f"{source_name} → {relation or 'related to'} → {target_name}")
        valid_from, valid_to = edge.get("valid_at"), edge.get("invalid_at")
        if is_text(valid_from) or is_text(valid_to):
            window = f"from {valid_from}" if is_text(valid_from) else "from an unknown time"
            notes.append(
                f"Holds {window}" + (f" until {valid_to}." if is_text(valid_to) else " on.")
            )
        expired_at = edge.get("expired_at")
        superseded = (
            f"{label} marked this fact as replaced on {expired_at}" if is_text(expired_at) else None
        )
        provenance = without_none(
            {
                **export.common,
                "relation": relation or None,
                "source_node_uuid": edge.get("source_node_uuid"),
                "source_node_name": source_name or None,
                "target_node_uuid": edge.get("target_node_uuid"),
                "target_node_name": target_name or None,
                "valid_at": valid_from,
                "invalid_at": valid_to,
                "expired_at": expired_at,
                "episodes": edge.get("episodes") or edge.get("episode_uuids"),
                "attributes": edge.get("attributes"),
                "scope": edge.get("scope"),
            }
        )
        yield Record(
            key=str(edge["uuid"]),
            text=fact,
            owner=f"graph {export.graph}",
            folder=f"{path_part(export.graph)}/facts",
            kind="fact",
            created=edge.get("created_at"),
            updated=expired_at if is_text(expired_at) else edge.get("created_at"),
            updated_field="expired_at" if is_text(expired_at) else "created_at",
            tags=slug_tags([relation.replace("_", " ").lower()] if relation else []),
            provenance=provenance,
            notes=notes,
            superseded=superseded,
            valid_until=day(valid_to) if is_text(valid_to) else None,
        )


def _summary_records(label: str, export: GraphExport) -> Iterator[Record]:
    for kind, node in export.summaries:
        summary = node.get("summary")
        if not is_text(summary):
            continue
        name = node.get("name") if is_text(node.get("name")) else None
        title: str | None
        if kind == "thread summary":
            thread = node.get("thread_uuid")
            title = f"Summary of thread {thread}" if is_text(thread) else "Thread summary"
        else:
            title = name
        labels = [
            value
            for value in as_list(node.get("labels"))
            if isinstance(value, str) and value.lower() not in _GENERIC_LABELS
        ]
        provenance = without_none(
            {
                **export.common,
                "kind": kind,
                "name": name,
                "labels": node.get("labels"),
                "attributes": node.get("attributes"),
                "thread_uuid": node.get("thread_uuid"),
                "episodes": node.get("episode_uuids"),
                "last_summarized_at": node.get("last_summarized_at"),
            }
        )
        folder = "summaries" if kind == "thread summary" else "entities"
        yield Record(
            key=str(node["uuid"]),
            text=str(summary),
            title=title,
            owner=f"graph {export.graph}",
            folder=f"{path_part(export.graph)}/{folder}",
            kind=kind,
            verb="generated",
            created=node.get("created_at"),
            updated=node.get("last_summarized_at") or node.get("created_at"),
            updated_field="last_summarized_at" if node.get("last_summarized_at") else "created_at",
            tags=slug_tags(labels),
            provenance=provenance,
        )


def _episode_note(
    source: str,
    label: str,
    item: SourceItem,
    export: GraphExport,
    episode: Mapping[str, Any],
    options: ImportOptions,
) -> MappedNote | SkippedItem:
    key = str(episode["uuid"])
    content = episode.get("content")
    if not is_text(content):
        return SkippedItem(f"{item.path}#{key}", f"{label} episode {key} has no content")
    name = episode.get("name")
    title = name if is_text(name) else f"Episode {key}"
    reference = episode.get("reference_time") or episode.get("valid_at")
    provenance = without_none(
        {
            **export.common,
            "kind": "episode",
            "episode_source": episode.get("source"),
            "source_description": episode.get("source_description"),
            "role": episode.get("role"),
            "role_name": episode.get("role_name"),
            "thread_uuid": episode.get("thread_uuid"),
            "reference_time": reference,
            "metadata": episode.get("metadata") or episode.get("episode_metadata"),
        }
    )
    return build_item(
        source,
        label=label,
        path=item.path,
        key=key,
        display_path=f"{path_part(export.graph)}/episodes/{path_part(title)}.md",
        title=title,
        body=str(content).strip(),
        options=options,
        destination="note",
        times=source_times(
            item,
            tool_created=("created_at", episode.get("created_at")),
            tool_updated=("created_at", episode.get("created_at")),
            use_filename=False,
        ),
        provenance=provenance,
    )


__all__ = ["OPTION_EPISODES", "GraphExport", "map_graph", "records_of"]
