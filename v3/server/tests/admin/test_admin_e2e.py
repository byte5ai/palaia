"""SPEC-703 end to end: an AI app with ``hub:admin`` manages palaia over the
real MCP endpoint of a fully built hub (``build_production_app``).

Acceptance: list the admin tools, change a setting and read it back, run an
action, and find all three calls in the admin journal (the dashboard's
Settings › Activity) and on the event bus as ``admin.action``. A token
without the scope sees none of the tools and cannot call them.
"""

from __future__ import annotations

from typing import Any

import httpx
import pytest
from auth._asgi_mcp_client import mcp_client_transport
from fastmcp import Client
from fastmcp.exceptions import ToolError

from palaia_hub.serve import ProductionApp

from .conftest import VAULT_SCOPES

BASE_URL = "https://testserver"
PROFILE_URL = f"{BASE_URL}/mcp/default/"

pytestmark = pytest.mark.anyio


def _payload(result: Any) -> Any:
    assert result.structured_content is not None, result
    return result.structured_content


async def test_without_hub_admin_no_admin_tool_is_listed_or_callable(
    production: ProductionApp,
) -> None:
    token = production.token_store.create("plain", "default", VAULT_SCOPES)
    transport = mcp_client_transport(production.app, PROFILE_URL, token=token.token)
    async with Client(transport) as client:
        names = {t.name for t in await client.list_tools()}
        assert names, "the profile's memory tools should be listed"
        assert not {n for n in names if n.startswith("palaia_")}
        with pytest.raises(ToolError):
            await client.call_tool("palaia_status", {})
        with pytest.raises(ToolError):
            await client.call_tool("palaia_restart", {"confirm": True})
    assert production.admin_toolkit is not None
    assert production.admin_toolkit.journal.entries() == []


async def test_admin_lists_changes_a_setting_runs_an_action_and_is_journaled(
    production: ProductionApp,
) -> None:
    toolkit = production.admin_toolkit
    assert toolkit is not None
    events = production.event_bus.subscribe()
    token = production.token_store.create("ops", "default", [*VAULT_SCOPES, "hub:admin"])
    transport = mcp_client_transport(production.app, PROFILE_URL, token=token.token)
    async with Client(transport) as client:
        names = {t.name for t in await client.list_tools()}
        assert {"palaia_status", "palaia_settings_set", "palaia_memory_create"} <= names
        # Memory tools are still there next to them.
        assert any(not n.startswith("palaia_") for n in names)

        # A risky setting without confirm: a preview, nothing changed.
        preview = await client.call_tool(
            "palaia_settings_set", {"key": "public_url", "value": "https://palaia.example.org"}
        )
        assert _payload(preview)["done"] is False
        before = await client.call_tool("palaia_settings_get", {"key": "public_url"})
        assert _payload(before)["result"]["current"] != "https://palaia.example.org"

        changed = await client.call_tool(
            "palaia_settings_set",
            {"key": "public_url", "value": "https://palaia.example.org", "confirm": True},
        )
        assert _payload(changed)["result"]["changed_to"] == "https://palaia.example.org"
        read_back = await client.call_tool("palaia_settings_get", {"key": "public_url"})
        assert _payload(read_back)["result"]["current"] == "https://palaia.example.org"

        # An action: create a memory. It joins this tool set, which is
        # rebuilt, so this session ends after the answer (as it does when the
        # dashboard creates one) and the app reconnects.
        await client.call_tool("palaia_memory_create", {"key": "ops", "purpose": "Ops notes."})
    transport = mcp_client_transport(production.app, PROFILE_URL, token=token.token)
    async with Client(transport) as client:
        memories = _payload(await client.call_tool("palaia_memories_list", {}))["result"]
        assert "ops" in {m["key"] for m in memories}

    journal = toolkit.journal.entries()
    calls = [(e.tool, e.outcome) for e in reversed(journal)]
    assert calls == [
        ("palaia_settings_set", "preview"),
        ("palaia_settings_get", "done"),
        ("palaia_settings_set", "done"),
        ("palaia_settings_get", "done"),
        ("palaia_memory_create", "done"),
        ("palaia_memories_list", "done"),
    ]
    assert all(e.connection["id"] == token.info.id for e in journal)

    # The dashboard's Settings › Activity reads the same journal.
    async with httpx.AsyncClient(
        transport=httpx.ASGITransport(app=production.app), base_url=BASE_URL
    ) as http:
        page = (await http.get("/api/admin/journal")).json()
    assert [e["tool"] for e in page["entries"]] == [e.tool for e in journal]

    published = []
    while not events.empty():
        envelope = events.get_nowait()
        if envelope.event == "admin.action":
            published.append(envelope.data["tool"])
    assert published == [tool for tool, _ in calls]
