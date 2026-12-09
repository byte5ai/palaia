"""SPEC-703 end to end: an AI app with ``hub:admin`` manages palaia over the
real MCP endpoint of a fully built hub (``build_production_app``).

Acceptance: list the admin tools, change a setting and read it back, run an
action, and find all three calls in the admin journal (the dashboard's
Settings › Activity) and on the event bus as ``admin.action``. A token
without the scope sees none of the tools and cannot call them.
"""

from __future__ import annotations

import json
from collections.abc import AsyncIterator
from pathlib import Path
from typing import Any

import httpx
import pytest
from auth._asgi_mcp_client import mcp_client_transport
from fastmcp import Client
from fastmcp.exceptions import ToolError

import palaia_hub.update_service as service_module
from palaia_hub.config import load_config
from palaia_hub.serve import ProductionApp, build_production_app
from palaia_hub.update import UpdateCheckResult, update_guidance
from palaia_hub.update_service import REQUEST_FILE, UPDATER_FILE
from palaia_hub.vault import VaultRegistry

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


def _offer_update(seen: list[str]) -> Any:
    """Stands in for the registry: every check offers 9.9.9."""

    async def check(*, channel: str, current_version: str, deployment: str, **_: Any) -> Any:
        seen.append(channel)
        return UpdateCheckResult(
            state="update_available",
            channel=channel,  # type: ignore[arg-type]
            current_version=current_version,
            latest_version="9.9.9",
            latest_tag="beta" if channel == "beta" else "stable",
            checked_at=1.0,
            deployment=deployment,
            guidance=update_guidance(deployment),
        )

    return check


@pytest.fixture
async def release_hub(tmp_path: Path) -> AsyncIterator[ProductionApp]:
    """A release image (``channel: stable``) whose server has an updater."""
    registry = VaultRegistry(tmp_path)
    await registry.create("work", tmp_path / "vaults" / "work", purpose="Work notes.")
    (tmp_path / "config.yaml").write_text(
        "mode: locked\n"
        "channel: stable\n"
        "gateway:\n"
        "  profiles:\n"
        "    - path: default\n"
        "      vaults: [work]\n",
        encoding="utf-8",
    )
    (tmp_path / "host").mkdir()
    (tmp_path / "host" / UPDATER_FILE).write_text(
        '{"kind": "installer", "updater_version": 1}', encoding="utf-8"
    )
    config = load_config(home=tmp_path, create_if_missing=False)
    built = await build_production_app(config, home=tmp_path)
    try:
        async with built.app.router.lifespan_context(built.app):
            yield built
    finally:
        await built.dynamic_gateway.aclose()
        if built.stash_store is not None:
            built.stash_store.close()


async def test_admin_switches_to_beta_checks_and_installs_the_update(
    release_hub: ProductionApp, monkeypatch: pytest.MonkeyPatch, tmp_path: Path
) -> None:
    """SPEC-703 acceptance: switch ``update_channel`` to beta, run
    ``palaia_update_check``, and ``palaia_update_install`` with confirm writes
    the updater request; the journal shows all three calls."""
    seen: list[str] = []
    monkeypatch.setattr(service_module, "check_for_update", _offer_update(seen))
    toolkit = release_hub.admin_toolkit
    assert toolkit is not None
    token = release_hub.token_store.create("ops", "default", ["hub:admin"])
    request_file = tmp_path / "host" / REQUEST_FILE
    transport = mcp_client_transport(release_hub.app, PROFILE_URL, token=token.token)
    async with Client(transport) as client:
        switched = await client.call_tool(
            "palaia_settings_set", {"key": "update_channel", "value": "beta"}
        )
        checked = await client.call_tool("palaia_update_check", {})
        preview = await client.call_tool("palaia_update_install", {})
        assert not request_file.exists()
        installed = await client.call_tool("palaia_update_install", {"confirm": True})

    assert _payload(switched)["result"]["current"] == "beta"
    assert _payload(checked)["result"]["state"] == "update_available"
    assert seen[0] == "beta"
    assert _payload(preview)["done"] is False
    assert "9.9.9" in _payload(preview)["preview"]
    request = json.loads(request_file.read_text(encoding="utf-8"))
    assert request["version"] == "9.9.9"
    assert request["request_id"] == _payload(installed)["result"]["request_id"]
    calls = [(e.tool, e.outcome) for e in reversed(toolkit.journal.entries())]
    assert calls == [
        ("palaia_settings_set", "done"),
        ("palaia_update_check", "done"),
        ("palaia_update_install", "preview"),
        ("palaia_update_install", "done"),
    ]
