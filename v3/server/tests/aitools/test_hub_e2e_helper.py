"""End to end: the hub, the real host helper and a tool, one curation pass.

The hub is built as ``palaia serve`` builds it and served over real HTTP;
the helper is the real ``helper.py`` as a subprocess (``conftest.py``); the
tool is the fake ``claude`` from ``hub_fake_tools/``, which, like a model,
opens the MCP server the helper hands it and writes the curated note. So the
whole path runs: dashboard model choice -> curator gate -> ModelSessionRunner
-> short-lived token -> helper ``run`` -> tool -> hub ``/mcp/curator`` ->
verified ingest, and the token is dead afterwards.
"""

from __future__ import annotations

import asyncio
import json
from collections.abc import Callable
from pathlib import Path
from typing import Any

import httpx
import pytest
from _helper_harness import HelperClient, HelperEnv
from _hub_app import loopback_socket, production_hub, registered_vault, serve_http

from palaia_hub.gateway.wiring import EngineVaultService

pytestmark = pytest.mark.anyio

FAKE_CLAUDE = Path(__file__).parent / "hub_fake_tools" / "claude"
SELF_REPORT = '{"action":"ingested","targets":[],"summary":"noted the meeting","reason":""}'


@pytest.fixture
def anyio_backend() -> str:
    return "asyncio"


def _sessions(henv: HelperEnv) -> list[dict[str, Any]]:
    path = henv.home / "hub-e2e-mcp.jsonl"
    if not path.exists():
        return []
    return [json.loads(line) for line in path.read_text().splitlines()]


async def test_a_capture_is_curated_through_the_real_helper(
    tmp_path: Path,
    henv: HelperEnv,
    start_helper: Callable[..., HelperClient],
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    (henv.bin / "claude").symlink_to(FAKE_CLAUDE)
    henv.sign_in("claude")
    henv.configure("claude", text=SELF_REPORT)
    helper = start_helper()
    row = await asyncio.to_thread(helper.wait_confinement, "claude")
    assert row["confinement"] == "passed", row

    sock = loopback_socket()
    port = sock.getsockname()[1]
    monkeypatch.setenv("PALAIA_TOOLS_SOCKET", str(helper.path))
    monkeypatch.setenv("PALAIA_TOOLS_HUB_URL", f"http://127.0.0.1:{port}")
    home = tmp_path / "hub"
    home.mkdir()
    await registered_vault(home)

    async with (
        production_hub(home) as production,
        serve_http(production.app, sock) as base,
        httpx.AsyncClient(base_url=base, timeout=60) as http,
    ):
        tools = {row["tool"]: row for row in (await http.get("/api/ai-tools")).json()["tools"]}
        assert tools["claude"]["state"] == "signed_in", tools["claude"]

        chosen = await http.put("/api/model", json={"choice": "tool", "tool": "claude"})
        assert chosen.status_code == 200, chosen.text
        assert chosen.json()["curator_active"] is True

        engine = await production.registry.get("work")
        capture = await EngineVaultService(engine).capture(
            what_it_concerns="a meeting", why_keep="it matters", content="We met."
        )
        assert production.curator is not None
        runs, _ = await production.curator.scheduler.run_all()

        (session,) = _sessions(henv)
        assert "error" not in session, session
        assert session["url"] == f"{base}/mcp/curator"
        assert session["capture_id"] == capture.capture_id
        assert [call["is_error"] for call in session["calls"]] == [False, False, False]

        (report,) = runs
        (record,) = report.records
        assert record.outcome == "ingested", record
        assert record.self_reported == "ingested"

        # The first run was the helper's restriction check; the last is ours.
        run = henv.run_calls("claude")[-1]
        assert "capture_id: " + capture.capture_id in run["prompt"]
        token = json.loads(run["mcp_config"])["mcpServers"]["palaia"]["headers"]["Authorization"]
        token = token.removeprefix("Bearer ")
        assert token.startswith("plt_")
        # The token died with the run: the hub no longer accepts it.
        assert production.token_store.verify(token) is None
        after = await http.post(
            "/mcp/curator/",
            headers={"Authorization": f"Bearer {token}", "Accept": "application/json"},
            json={"jsonrpc": "2.0", "id": 1, "method": "tools/list"},
        )
        assert after.status_code == 401
