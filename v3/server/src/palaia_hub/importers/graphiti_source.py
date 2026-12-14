"""Import a Graphiti knowledge graph, from the JSON of its own read API (issue #742).

Graphiti (https://github.com/getzep/graphiti, Apache-2.0) is a library: the
graph lives in the user's own graph database (Neo4j, FalkorDB, Neptune) and
Graphiti offers no export command. Its read route is the ``graphiti.nodes``
and ``graphiti.edges`` namespaces, whose ``get_by_group_ids(group_ids,
limit=, uuid_cursor=)`` page a group's records by uuid. The export script
(``docs/import-mappings.md`` "Graphiti") runs on the user's machine with the
app's own connection, pages every group through ``edges.entity``,
``nodes.entity``, ``nodes.episode`` and ``nodes.community`` and writes the
records' ``model_dump(mode="json")`` (embeddings left out) into one file per
group.

Format from **graphiti-core 0.32.1** (tag ``v0.32.1``, commit ``b22ae9e``):
``graphiti_core/edges.py`` (``EntityEdge``: ``uuid``, ``group_id``,
``source_node_uuid``, ``target_node_uuid``, ``created_at``, ``name``,
``fact``, ``episodes``, ``expired_at`` — when Graphiti marked the edge as
invalidated —, ``valid_at``, ``invalid_at``, ``reference_time``,
``attributes``), ``graphiti_core/nodes.py`` (``EntityNode``,
``EpisodicNode``, ``CommunityNode``), ``graphiti_core/namespaces/``. The
fixture ``import-graphiti`` was written by graphiti-core 0.32.1 itself
(embedded FalkorDB, see its README).

Accepted input: ``{"graphiti_export": 1, "group_id", "entity_edges": [...],
"entity_nodes": [...], "episodes": [...], "communities": [...]}``. Mapping:
:mod:`graph_export`.
"""

from __future__ import annotations

from collections.abc import Iterator, Sequence

from .api_export import file_stem, is_text, load_json
from .graph_export import GraphExport, map_graph, records_of
from .items import SourceItem
from .models import ImportOptions, MappedNote, SkippedItem

NAME = "graphiti"
LABEL = "Graphiti"
MARKER = "graphiti_export"

NOT_AN_EXPORT_REASON = (
    "not a Graphiti export: expected the file of the Graphiti export script "
    '({"graphiti_export": 1, "entity_edges": [...], ...}; see docs/import-mappings.md, '
    '"Graphiti")'
)


def _parse(item: SourceItem) -> GraphExport | str:
    document = load_json(item)
    if not isinstance(document, dict) or MARKER not in document:
        return NOT_AN_EXPORT_REASON
    group = document.get("group_id")
    rejected: list[str] = []
    nodes = records_of(document.get("entity_nodes"), "entity_nodes", rejected)
    communities = records_of(document.get("communities"), "communities", rejected)
    return GraphExport(
        graph=str(group) if is_text(group) else file_stem(item),
        edges=records_of(document.get("entity_edges"), "entity_edges", rejected),
        summaries=[
            *(("entity summary", node) for node in nodes),
            *(("community summary", node) for node in communities),
        ],
        episodes=records_of(document.get("episodes"), "episodes", rejected),
        rejected=rejected,
        node_names={
            str(node["uuid"]): str(node["name"]) for node in nodes if is_text(node.get("name"))
        },
        common={"group_id": group} if is_text(group) else {},
    )


class GraphitiSource:
    """A Graphiti graph, from the export script's JSON."""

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


SOURCE = GraphitiSource()

__all__ = ["LABEL", "NAME", "NOT_AN_EXPORT_REASON", "SOURCE"]
