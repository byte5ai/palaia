"""Golden ``tools/list`` snapshot for the agent rules tool (SPEC-710) —
same drift protection as ``test_stash_tool_schema_drift.py``.

Regenerate the snapshot after an intentional change with::

    uv run python -c "
    import asyncio, json, sys, tempfile
    from pathlib import Path
    from fastmcp import Client
    sys.path.insert(0, 'server/tests/e2e')
    from simulator import tool_schema_snapshot
    from palaia_hub.agent_rules.service import AgentRulesService
    from palaia_hub.gateway.rules_tools import build_rules_server

    async def main():
        with tempfile.TemporaryDirectory() as home:
            server = build_rules_server(AgentRulesService(Path(home) / 'agent_rules.json'))
            async with Client(server) as client:
                tools = await client.list_tools()
        print(json.dumps(tool_schema_snapshot(tools), indent=2, sort_keys=True))

    asyncio.run(main())
    " > server/tests/e2e/golden_rules_tools_snapshot.json
"""

from __future__ import annotations

import json
from pathlib import Path

import pytest
from fastmcp import Client
from simulator import tool_schema_snapshot

from palaia_hub.agent_rules.service import AgentRulesService
from palaia_hub.gateway.rules_tools import build_rules_server

SNAPSHOT_PATH = Path(__file__).parent / "golden_rules_tools_snapshot.json"


@pytest.mark.anyio
async def test_rules_tool_matches_golden_schema_snapshot(tmp_path: Path) -> None:
    server = build_rules_server(AgentRulesService(tmp_path / "agent_rules.json"))
    async with Client(server) as client:
        tools = await client.list_tools()

    live = tool_schema_snapshot(tools)
    golden = json.loads(SNAPSHOT_PATH.read_text(encoding="utf-8"))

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
