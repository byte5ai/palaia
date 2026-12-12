# Graphiti fixtures

`import-graphiti/source/alex.json` (and the same file in `import-graphiti-notes/`)
was written on 2026-12-11 by **graphiti-core 0.32.1** itself (PyPI
`graphiti-core[falkordblite]==0.32.1`, tag `v0.32.1`, commit `b22ae9e`), in a
throwaway virtualenv under a temporary HOME, with Graphiti's embedded FalkorDB
(`redislite.async_falkordb_client.AsyncFalkorDB`, falkordblite 0.13.1). Every
record is invented for the test.

No model was involved: the nodes and edges were saved directly through
`graphiti.nodes.entity.save`, `graphiti.nodes.episode.save` and
`graphiti.edges.entity.save`, with an embedder that returns a fixed vector, so
no extraction ran. The seed:

```python
"""Seed a tiny Graphiti graph without an LLM (fixture for palaia's importer)."""

import asyncio, sys
from datetime import datetime, timezone
from graphiti_core import Graphiti
from graphiti_core.driver.falkordb_driver import FalkorDriver
from graphiti_core.nodes import EntityNode, EpisodicNode, EpisodeType
from graphiti_core.edges import EntityEdge, EpisodicEdge
from redislite.async_falkordb_client import AsyncFalkorDB
from graphiti_core.embedder.client import EmbedderClient


class FixedEmbedder(EmbedderClient):
    async def create(self, input_data):
        return [0.1] * 8

    async def create_batch(self, input_data_list):
        return [[0.1] * 8 for _ in input_data_list]


def t(s):
    return datetime.fromisoformat(s).replace(tzinfo=timezone.utc)


VEC = [0.1] * 8


async def main(db):
    driver = FalkorDriver(falkor_db=AsyncFalkorDB(dbfilename=db), database="alex")
    g = Graphiti(graph_driver=driver, embedder=FixedEmbedder())
    await driver.build_indices_and_constraints()
    G = "alex"
    ep = EpisodicNode(
        uuid="5f0d3c1e-0000-4000-8000-000000000e01",
        name="onboarding chat",
        group_id=G,
        source=EpisodeType.message,
        source_description="support chat",
        content="user: I moved from Porto to Lisbon in March and now work at Acme.",
        valid_at=t("2026-03-02T09:00:00"),
        created_at=t("2026-03-02T09:00:05"),
    )
    await g.nodes.episode.save(ep)
    alex = EntityNode(
        uuid="5f0d3c1e-0000-4000-8000-0000000000a1",
        name="Alex",
        group_id=G,
        labels=["Entity", "Person"],
        summary="Alex works at Acme as a data engineer and lives in Lisbon.",
        created_at=t("2026-03-02T09:00:10"),
        name_embedding=VEC,
    )
    acme = EntityNode(
        uuid="5f0d3c1e-0000-4000-8000-0000000000a2",
        name="Acme",
        group_id=G,
        labels=["Entity", "Organization"],
        summary="Acme is a logistics company.",
        created_at=t("2026-03-02T09:00:10"),
        name_embedding=VEC,
    )
    lisbon = EntityNode(
        uuid="5f0d3c1e-0000-4000-8000-0000000000a3",
        name="Lisbon",
        group_id=G,
        labels=["Entity", "Location"],
        summary="",
        created_at=t("2026-03-02T09:00:10"),
        name_embedding=VEC,
    )
    porto = EntityNode(
        uuid="5f0d3c1e-0000-4000-8000-0000000000a4",
        name="Porto",
        group_id=G,
        labels=["Entity", "Location"],
        summary="",
        created_at=t("2026-03-02T09:00:10"),
        name_embedding=VEC,
    )
    for n in (alex, acme, lisbon, porto):
        await g.nodes.entity.save(n)
    edges = [
        EntityEdge(
            uuid="5f0d3c1e-0000-4000-8000-0000000000e1",
            group_id=G,
            source_node_uuid=alex.uuid,
            target_node_uuid=acme.uuid,
            name="WORKS_AT",
            fact="Alex works at Acme as a data engineer.",
            fact_embedding=VEC,
            episodes=[ep.uuid],
            created_at=t("2026-03-02T09:00:12"),
            valid_at=t("2026-03-01T00:00:00"),
            reference_time=t("2026-03-02T09:00:00"),
        ),
        EntityEdge(
            uuid="5f0d3c1e-0000-4000-8000-0000000000e2",
            group_id=G,
            source_node_uuid=alex.uuid,
            target_node_uuid=lisbon.uuid,
            name="LIVES_IN",
            fact="Alex lives in Lisbon.",
            fact_embedding=VEC,
            episodes=[ep.uuid],
            created_at=t("2026-03-02T09:00:12"),
            valid_at=t("2026-03-15T00:00:00"),
            reference_time=t("2026-03-02T09:00:00"),
        ),
        EntityEdge(
            uuid="5f0d3c1e-0000-4000-8000-0000000000e3",
            group_id=G,
            source_node_uuid=alex.uuid,
            target_node_uuid=porto.uuid,
            name="LIVES_IN",
            fact="Alex lives in Porto.",
            fact_embedding=VEC,
            episodes=[ep.uuid],
            created_at=t("2025-06-01T10:00:00"),
            valid_at=t("2024-01-01T00:00:00"),
            invalid_at=t("2026-03-15T00:00:00"),
            expired_at=t("2026-03-02T09:00:12"),
            reference_time=t("2025-06-01T10:00:00"),
        ),
        EntityEdge(
            uuid="5f0d3c1e-0000-4000-8000-0000000000e4",
            group_id=G,
            source_node_uuid=alex.uuid,
            target_node_uuid=acme.uuid,
            name="HAS_TRIAL_ACCESS",
            fact="Alex has trial access to Acme's analytics workspace.",
            fact_embedding=VEC,
            episodes=[ep.uuid],
            created_at=t("2026-03-02T09:00:12"),
            valid_at=t("2026-03-02T00:00:00"),
            invalid_at=t("2026-04-01T00:00:00"),
            reference_time=t("2026-03-02T09:00:00"),
            attributes={"plan": "trial"},
        ),
    ]
    for e in edges:
        await g.edges.entity.save(e)
    await g.close()


asyncio.run(main(sys.argv[1]))
```

Then the export script documented in `docs/import-mappings.md` ("Graphiti"):
the same loop over `edges.entity`, `nodes.entity`, `nodes.episode` and
`nodes.community` with `get_by_group_ids([group], limit=100, uuid_cursor=…)`
and `model_dump(mode="json", exclude={"name_embedding", "fact_embedding"})`,
connected to the same FalkorDB file. Two things in the output come from
Graphiti, not from the seed: the FalkorDB driver echoes `source_uuid` and
`target_uuid` into every edge's `attributes`, and `reference_time` reads back
as `null`.

`fixture.json` dates the export 2026-12-11, so the Porto edge (replaced,
`expired_at` set) is skipped as superseded and the trial-access edge
(`invalid_at` 2026-04-01) as expired; `import-graphiti-notes/` imports the same
file with `--as note` and `superseded`, `expired` and `episodes` set to
`include`.
