#!/usr/bin/env python3
"""Load the official add-on catalog the way one palaia version does (#1363).

``official_catalog.py published`` runs this file with the environment and the
source of a published palaia version, so it uses only what every version since
3.0.0 has. The catalog is signed here with a throwaway key and handed to that
version's own ``OfficialCatalogClient`` as if it had been downloaded.

It fails when that version refuses the catalog, or does not offer an add-on
the catalog lists for it. An add-on whose ``min_hub_version`` is newer than
the version is expected to stay at what the version shipped with.
"""

from __future__ import annotations

import asyncio
import base64
import json
import sys
import tempfile
from datetime import UTC, datetime
from pathlib import Path

import httpx
from cryptography.hazmat.primitives.asymmetric.ed25519 import Ed25519PrivateKey
from palaia_hub import __version__
from palaia_hub.market.curated import canonical_bytes
from palaia_hub.market.official import OfficialCatalogClient, _needs_newer_hub


async def main(path: Path) -> int:
    document = json.loads(path.read_text(encoding="utf-8"))
    document.pop("signature", None)
    document["generated_at"] = datetime.now(UTC).strftime("%Y-%m-%dT%H:%M:%SZ")
    key = Ed25519PrivateKey.generate()
    document["signature"] = base64.b64encode(key.sign(canonical_bytes(document))).decode()

    with tempfile.TemporaryDirectory() as home:
        async with httpx.AsyncClient(
            transport=httpx.MockTransport(lambda _request: httpx.Response(200, json=document))
        ) as http:
            client = OfficialCatalogClient(
                urls=("https://catalog.example.test/addons",),
                public_key_b64=base64.b64encode(key.public_key().public_bytes_raw()).decode(),
                client=http,
                last_good_path=Path(home) / "catalog.json",
            )
            result = await client.get(force=True)

    offered = {entry.id: entry for entry in result.entries}
    problems = [] if result.status.ok else [result.status.problem]
    if result.status.ok:
        for raw in document["entries"]:
            entry = offered.get(raw["id"])
            if _needs_newer_hub(raw, __version__):
                print(f"  {__version__}: {raw['id']} waits for {raw['min_hub_version']}", end="")
                print(f", stays at {entry.source.value}" if entry else ", not offered")
            elif entry is None or raw["id"] in result.status.held_back:
                problems.append(f"{raw['id']} is not offered as listed, no min_hub_version says so")
    for problem in problems:
        print(f"  {__version__}: FAIL: {problem}")
    for entry in offered.values():
        print(f"  {__version__}: offers {entry.source.value} {entry.container}")
    return 1 if problems else 0


if __name__ == "__main__":
    raise SystemExit(asyncio.run(main(Path(sys.argv[1]))))
