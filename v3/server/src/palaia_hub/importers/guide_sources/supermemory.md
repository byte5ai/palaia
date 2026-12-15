## Supermemory

Only the v5 API: v3/v4 shut down on 2026-12-31. The user runs this
(Python 3 only) where `SUPERMEMORY_API_KEY` is; it writes one file per page
into `supermemory-export/`. For forgotten and expired memories too, send
`data=b'{"include": {"forgotten": true}}'` and import with the option
`{"expired": "include"}`.

```python
import json
import os
import sys
import urllib.error
import urllib.parse
import urllib.request

key = os.environ["SUPERMEMORY_API_KEY"]
os.makedirs("supermemory-export", exist_ok=True)
for namespace in ["user_alex"]:  # every namespace (container tag) to bring
    cursor, page = None, 1
    while True:
        query = urllib.parse.urlencode({"limit": 100, **({"cursor": cursor} if cursor else {})})
        request = urllib.request.Request(
            f"https://api.supermemory.ai/ns/{namespace}/list/memories?{query}",
            data=b"{}",
            headers={"Authorization": f"Bearer {key}", "Content-Type": "application/json"},
        )
        try:
            with urllib.request.urlopen(request, timeout=60) as response:
                result = json.load(response)
        except (urllib.error.URLError, TimeoutError) as error:
            sys.exit(f"Supermemory did not answer page {page} ({error}); run this script again.")
        with open(f"supermemory-export/{namespace}-{page:03d}.json", "w", encoding="utf-8") as f:
            json.dump({"namespace": namespace, **result}, f, ensure_ascii=False, indent=2)
        cursor = result["pagination"].get("nextCursor")
        if not cursor:
            break
        page += 1
```
