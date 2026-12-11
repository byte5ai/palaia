## Graphiti

Graphiti has no export command. The user runs this where the app runs,
connecting to the graph database as the app does (same environment); it
writes one file per `group_id` into `graphiti-export/`.

```python
import asyncio
import json
from pathlib import Path

from graphiti_core import Graphiti


async def main() -> None:
    graphiti = Graphiti("bolt://localhost:7687", "neo4j", "password")  # connect as your app does
    Path("graphiti-export").mkdir(exist_ok=True)
    for group in ["alice"]:  # every group_id to bring
        export = {"graphiti_export": 1, "group_id": group}
        for kind, namespace in {
            "entity_edges": graphiti.edges.entity,
            "entity_nodes": graphiti.nodes.entity,
            "episodes": graphiti.nodes.episode,
            "communities": graphiti.nodes.community,
        }.items():
            records, cursor = [], None
            while True:
                page = await namespace.get_by_group_ids([group], limit=100, uuid_cursor=cursor)
                records += page
                if len(page) < 100:
                    break
                cursor = page[-1].uuid
            export[kind] = [
                record.model_dump(mode="json", exclude={"name_embedding", "fact_embedding"})
                for record in records
            ]
        with open(f"graphiti-export/{group}.json", "w", encoding="utf-8") as f:
            json.dump(export, f, ensure_ascii=False, indent=2)
    await graphiti.close()


asyncio.run(main())
```
