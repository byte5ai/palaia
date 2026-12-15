## Honcho

The user runs this where the key is (Honcho Cloud), or with `HONCHO_URL`
set to a self-hosted Honcho. For Hermes, `workspace`, the AI peer
(`aiPeer`) and the user peer (`peerName`) are in `honcho.json`
(`$HERMES_HOME/honcho.json` or `~/.honcho/config.json`).

```python
import json
import os
import sys
import urllib.error
import urllib.request

base = os.environ.get("HONCHO_URL", "https://api.honcho.dev")  # self-hosted: its URL
key = os.environ.get("HONCHO_API_KEY")  # not needed by a self-hosted Honcho without auth
workspace = "hermes"
cards = [("hermes", "alex")]  # (observer peer, observed peer) for each peer card to bring


def call(method, path, body=None):
    request = urllib.request.Request(
        base + path,
        method=method,
        data=None if body is None else json.dumps(body).encode(),
        headers={
            "Content-Type": "application/json",
            **({"Authorization": f"Bearer {key}"} if key else {}),
        },
    )
    try:
        with urllib.request.urlopen(request, timeout=60) as response:
            return json.load(response)
    except (urllib.error.URLError, TimeoutError) as error:
        sys.exit(f"Honcho did not answer {path} ({error}); run this script again.")


os.makedirs(f"honcho-export/{workspace}", exist_ok=True)
page = 1
while True:
    result = call("POST", f"/v3/workspaces/{workspace}/conclusions/list?page={page}&size=100", {})
    with open(f"honcho-export/{workspace}/conclusions-{page:03d}.json", "w", encoding="utf-8") as f:
        json.dump({"workspace": workspace, **result}, f, ensure_ascii=False, indent=2)
    if page >= result.get("pages", 1):
        break
    page += 1
for observer, target in cards:
    card = call("GET", f"/v3/workspaces/{workspace}/peers/{observer}/card?target={target}")
    with open(
        f"honcho-export/{workspace}/card-{observer}-{target}.json", "w", encoding="utf-8"
    ) as f:
        json.dump(
            {"workspace": workspace, "observer": observer, "target": target, **card},
            f,
            ensure_ascii=False,
            indent=2,
        )
```
