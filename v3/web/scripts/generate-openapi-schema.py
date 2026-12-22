#!/usr/bin/env python3
"""Dump the hub's OpenAPI schema for `npm run gen:api` (SPEC-109).

Run via ``uv run --project ../server python scripts/generate-openapi-schema.py``
from ``v3/web``. Writes ``openapi.json`` next to this script's caller (the
current working directory), which ``openapi-typescript`` then turns into
``src/lib/api/schema.gen.ts`` — see the ``gen:api`` script in package.json.
Not part of the build itself: the generated TypeScript file is committed,
so a normal `npm install && npm run build` never needs a Python
interpreter or a running hub.
"""

from __future__ import annotations

import json
import sys
import tempfile
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[2] / "server" / "src"))

from palaia_hub.aitools.api import build_ai_tools_router  # noqa: E402
from palaia_hub.aitools.client import HelperClient  # noqa: E402
from palaia_hub.aitools.runner import ModelSelection  # noqa: E402
from palaia_hub.app import create_app  # noqa: E402
from palaia_hub.config import HubConfig  # noqa: E402
from palaia_hub.netroute.api import build_network_router  # noqa: E402
from palaia_hub.netroute.service import NetworkRouteService  # noqa: E402
from palaia_hub.upstream.secrets import SecretStore  # noqa: E402


def main() -> None:
    config = HubConfig()
    # SPEC-701's routes are built by the production assembly
    # (palaia_hub.serve) and handed in as an extra router; built here the
    # same way, with no helper and no stores, only for their shapes.
    ai_tools = build_ai_tools_router(
        client=HelperClient(None),
        selection=ModelSelection(config.model),
        config_path=Path("config.yaml"),
        secret_store=None,
        ledger=None,
    )
    # SPEC-709's routes, built the same way: no gateway, no helper; the
    # route key and an empty secret store land in a throwaway directory.
    with tempfile.TemporaryDirectory() as home:
        secrets = SecretStore(Path(home))
        try:
            network = build_network_router(
                NetworkRouteService(
                    settings=config.network,
                    config_path=None,
                    home=Path(home),
                    secrets_get=lambda _name: None,
                ),
                secrets,
            )
            app = create_app(config, extra_routers=[ai_tools, network])
            schema = app.openapi()
        finally:
            secrets.close()
    out_path = Path("openapi.json")
    out_path.write_text(json.dumps(schema, indent=2) + "\n", encoding="utf-8")
    print(f"wrote {out_path.resolve()}")


if __name__ == "__main__":
    main()
