## Mem0

The export runs on the user's computer, where the key or the store is, into
a folder `mem0-export/`. Open source (`from mem0 import Memory`), with the
app's config, for every `user_id` (or `agent_id`, `run_id`) to bring;
`show_expired=True` only if expired memories should come too:

```python
import json
from mem0 import Memory

m = Memory.from_config(config)  # the config your app uses
for user in ["alice"]:  # every user_id (or agent_id / run_id) to bring
    result = m.get_all(filters={"user_id": user}, top_k=100000)
    with open(f"mem0-export/{user}.json", "w", encoding="utf-8") as f:
        json.dump(result, f, ensure_ascii=False, indent=2)
```

Platform, Python SDK (key from `MEM0_API_KEY` there), one file per page:

```python
import json
from mem0 import MemoryClient

client = MemoryClient()
page = 1
while True:
    result = client.get_all(filters={"user_id": "alice"}, page=page, page_size=100)
    with open(f"mem0-export/alice-{page:03d}.json", "w", encoding="utf-8") as f:
        json.dump(result, f, ensure_ascii=False, indent=2)
    if not result.get("next"):
        break
    page += 1
```

Platform, Mem0 CLI (keeps less of each memory than the SDK): `mem0 list
--user-id alice --page 1 --page-size 100 --output json >
mem0-export/alice-001.json`, then page 2 and on until one has fewer than 100.
