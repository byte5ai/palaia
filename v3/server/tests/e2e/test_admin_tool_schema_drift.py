"""Golden ``tools/list`` snapshot for the admin tool family (SPEC-703) — the
same drift protection ``test_tool_schema_drift.py`` gives the memory family.

The tools are listed as a connection holding ``hub:admin`` sees them (they
are hidden from every other connection, an in-memory client included).

Regenerate the snapshot after an intentional change with::

    uv run python -c "
    import asyncio, json, sys
    sys.path.insert(0, 'server/tests/e2e')
    from test_admin_tool_schema_drift import admin_tool_snapshot
    print(json.dumps(asyncio.run(admin_tool_snapshot()), indent=2, sort_keys=True))
    " > server/tests/e2e/golden_admin_tools_snapshot.json
"""

from __future__ import annotations

import json
import tempfile
from pathlib import Path
from typing import Any

import pytest
from fastmcp import Client
from fastmcp.server.auth import AccessToken
from mcp.server.auth.middleware.auth_context import auth_context_var
from mcp.server.auth.middleware.bearer_auth import AuthenticatedUser
from simulator import tool_schema_snapshot

from palaia_hub.admin import AdminToolkit
from palaia_hub.auth.store import TokenStore

SNAPSHOT_PATH = Path(__file__).parent / "golden_admin_tools_snapshot.json"


async def admin_tool_snapshot() -> dict[str, Any]:
    with tempfile.TemporaryDirectory() as home:
        store = TokenStore(home=Path(home))
        created = store.create("snapshot", "default", ["hub:admin"])
        token = AccessToken(
            token=created.token, client_id=created.info.id, scopes=list(created.info.scopes)
        )
        toolkit = AdminToolkit(home=Path(home), token_store=store)
        reset = auth_context_var.set(AuthenticatedUser(token))
        try:
            async with Client(toolkit.server) as client:
                tools = await client.list_tools()
        finally:
            auth_context_var.reset(reset)
            toolkit.close()
    return tool_schema_snapshot(tools)


@pytest.mark.anyio
async def test_admin_tool_family_matches_golden_schema_snapshot() -> None:
    live = await admin_tool_snapshot()
    golden = json.loads(SNAPSHOT_PATH.read_text(encoding="utf-8"))

    assert len(live) > 50, "the admin tools were not listed for an admin connection"
    assert set(live) == set(golden), (
        f"tool surface drifted: added {set(live) - set(golden)}, "
        f"removed {set(golden) - set(live)}. If intentional, regenerate "
        f"{SNAPSHOT_PATH.name} (see this test module's docstring)."
    )
    for name in golden:
        assert live[name] == golden[name], (
            f"tool {name!r} schema/description/annotations drifted from the "
            f"golden snapshot. If intentional, regenerate {SNAPSHOT_PATH.name}."
        )
