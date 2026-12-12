## Zep

The user runs this on the computer that holds `ZEP_API_KEY`, after
`pip install zep-cloud`; it writes one file per user into `zep-export/`.
For a graph that belongs to no user, set `graph` to its UUID and `user_id`
to a name for it.

```python
import json
from pathlib import Path

from zep_cloud import Zep

client = Zep()  # reads ZEP_API_KEY
Path("zep-export").mkdir(exist_ok=True)
for user_id in ["alice"]:  # every Zep user to bring
    graph = client.user.lookup(user_id=user_id).graph_uuid
    export = {"zep_export": 1, "user_id": user_id, "graph_uuid": graph}
    for kind, lister in {
        "edges": client.graph.edge.list,
        "nodes": client.graph.node.list,
        "observations": client.graph.observation.list,
        "thread_summaries": client.graph.thread_summary.list,
        "episodes": client.graph.episode.list,
    }.items():
        export[kind] = [item.dict() for item in lister(graph, page_size=100)]
    with open(f"zep-export/{user_id}.json", "w", encoding="utf-8") as f:
        json.dump(export, f, ensure_ascii=False, indent=2)
```
