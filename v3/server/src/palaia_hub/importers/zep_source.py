"""Import a Zep knowledge graph, from the JSON its own SDK's listings return (issue #742).

Zep (https://www.getzep.com, SDK https://github.com/getzep/zep-python,
Apache-2.0) keeps each user's memory as a temporal knowledge graph behind
its API. The export step runs on the user's machine, where ``ZEP_API_KEY``
is, and writes what the SDK's graph listings return into one JSON file per
user; only that file reaches the hub, never the key.

Format from **zep-cloud 4.2.0** (getzep/zep-python commit ``eb82880``,
2026-11-24): ``src/zep_cloud/types/edge.py`` (``Edge``: ``uuid``, ``fact``,
``name``, ``valid_at``, ``invalid_at``, ``expired_at``, ``created_at``,
``source_node_uuid``/``_name``, ``target_node_uuid``/``_name``,
``episode_uuids``, ``attributes``), ``node.py`` (``Node``: ``uuid``,
``name``, ``labels``, ``summary``, ``attributes``, ``created_at``),
``observation.py``, ``thread_summary.py`` and ``episode.py``; the listings
``client.graph.{edge,node,observation,thread_summary,episode}.list`` page
with an opaque cursor (``next_cursor``), and iterating the pager reads
every page (``graph/edge/client.py``). ``Model.dict()`` writes the fields
by their API names (``core/pydantic_utilities.py``).

Accepted input: the export script's file, ``{"zep_export": 1, "user_id",
"graph_uuid", "edges": [...], "nodes": [...], "observations": [...],
"thread_summaries": [...], "episodes": [...]}`` (``docs/import-mappings.md``
"Zep"). Mapping: :mod:`graph_export`.
"""

from __future__ import annotations

from collections.abc import Iterator, Sequence

from .api_export import file_stem, is_text, load_json
from .graph_export import GraphExport, map_graph, records_of
from .items import SourceItem
from .models import ImportOptions, MappedNote, SkippedItem

NAME = "zep"
LABEL = "Zep"
MARKER = "zep_export"

NOT_AN_EXPORT_REASON = (
    "not a Zep export: expected the file of the Zep export script "
    '({"zep_export": 1, "edges": [...], ...}; see docs/import-mappings.md, "Zep")'
)

_SUMMARY_KINDS = (
    ("nodes", "entity summary"),
    ("observations", "observation"),
    ("thread_summaries", "thread summary"),
)


def _parse(item: SourceItem) -> GraphExport | str:
    document = load_json(item)
    if not isinstance(document, dict) or MARKER not in document:
        return NOT_AN_EXPORT_REASON
    user = document.get("user_id")
    graph_uuid = document.get("graph_uuid")
    graph = user if is_text(user) else graph_uuid if is_text(graph_uuid) else file_stem(item)
    rejected: list[str] = []
    nodes = records_of(document.get("nodes"), "nodes", rejected)
    return GraphExport(
        graph=str(graph),
        edges=records_of(document.get("edges"), "edges", rejected),
        summaries=[
            (kind, record)
            for key, kind in _SUMMARY_KINDS
            for record in (
                nodes if key == "nodes" else records_of(document.get(key), key, rejected)
            )
        ],
        episodes=records_of(document.get("episodes"), "episodes", rejected),
        rejected=rejected,
        node_names={
            str(node["uuid"]): str(node["name"]) for node in nodes if is_text(node.get("name"))
        },
        common={
            key: document[key] for key in ("user_id", "graph_uuid") if is_text(document.get(key))
        },
    )


class ZepSource:
    """A Zep user graph, from the export script's JSON."""

    name = NAME
    label = LABEL

    def wants(self, path: str) -> bool:
        return path.lower().endswith(".json")

    def detect(self, items: Sequence[SourceItem]) -> int:
        # The marker key is the export script's own.
        for item in items:
            if self.wants(item.path) and not isinstance(_parse(item), str):
                return 100
        return 0

    def map(
        self, items: Sequence[SourceItem], options: ImportOptions
    ) -> Iterator[MappedNote | SkippedItem]:
        wanted = [item for item in items if self.wants(item.path)]
        yield from map_graph(NAME, label=LABEL, items=wanted, options=options, parse=_parse)


SOURCE = ZepSource()

__all__ = ["LABEL", "NAME", "NOT_AN_EXPORT_REASON", "SOURCE"]
