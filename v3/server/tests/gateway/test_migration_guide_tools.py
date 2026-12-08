"""Issue #744: how a connected agent finds the migration guide.

Three ways, all serving :func:`palaia_hub.importers.guide.migration_guide`:
the ``migration_guide`` resource next to ``ai_assistant_guide``, the
read-only ``import_guide`` tool (a model reaches tools in every client,
resources only where the app hands them over), and a MIGRATION paragraph in
the server instructions that names both, in the words a user says it in
English and German.
"""

from __future__ import annotations

from pathlib import Path

import pytest
from fastmcp import Client, FastMCP
from mcp.types import TextResourceContents

from palaia_hub.gateway.build import build_gateway
from palaia_hub.gateway.config import GatewayConfig, ProfileConfig, VaultMountConfig
from palaia_hub.gateway.fake_vault import FakeVaultService
from palaia_hub.gateway.memory_tools import build_vault_server
from palaia_hub.importers.guide import migration_guide

pytestmark = pytest.mark.anyio

#: The sentences the setup skill and the dashboard tell people to say (#745).
TRIGGERS = ("bring my old memory into palaia", "Hol mein altes Gedächtnis nach palaia")
SKILLS = Path(__file__).resolve().parents[3] / "clients" / "skills"


def _work() -> VaultMountConfig:
    return VaultMountConfig(key="work", name="work", purpose="A palaia memory vault.")


def _vault_server() -> FastMCP:
    return build_vault_server(_work(), FakeVaultService())


def _gateway_config() -> GatewayConfig:
    personal = VaultMountConfig(key="personal", name="personal", purpose="Personal notes.")
    return GatewayConfig(
        vaults=[_work(), personal],
        profiles=[
            ProfileConfig(path="full", vaults=["work", "personal"]),
            ProfileConfig(path="curator", vaults=["work"]),
        ],
    )


def _gateway_services() -> dict[str, FakeVaultService]:
    return {"work": FakeVaultService(), "personal": FakeVaultService()}


async def test_the_resource_serves_the_guide_under_its_name() -> None:
    async with Client(_vault_server()) as client:
        listed = {str(r.uri): r for r in await client.list_resources()}
        contents = await client.read_resource("guide://work/migration_guide")

    resource = listed["guide://work/migration_guide"]
    assert resource.name == "migration_guide"
    assert resource.mimeType == "text/markdown"
    assert "guide://work/ai_assistant_guide" in listed
    [content] = contents
    assert isinstance(content, TextResourceContents)
    assert content.text.endswith(migration_guide())
    assert "`work_memory_import_preview` and `work_memory_import_apply`" in content.text


async def test_the_tool_serves_the_same_guide_and_writes_nothing() -> None:
    async with Client(_vault_server()) as client:
        tools = {t.name: t for t in await client.list_tools()}
        result = await client.call_tool_mcp("import_guide", {})

    tool = tools["import_guide"]
    assert tool.annotations is not None
    assert tool.annotations.readOnlyHint is True
    assert tool.annotations.destructiveHint is False
    assert not result.isError
    text = "".join(getattr(block, "text", "") for block in result.content)
    assert migration_guide() in text
    assert result.structuredContent is not None
    assert result.structuredContent["memory"] == "work"
    assert result.structuredContent["preview_tool"] == "work_memory_import_preview"
    assert result.structuredContent["apply_tool"] == "work_memory_import_apply"


async def test_the_import_preview_points_at_the_guide() -> None:
    async with Client(_vault_server()) as client:
        tools = {t.name: t for t in await client.list_tools()}
    assert "work_memory_import_guide" in (tools["import_preview"].description or "")


async def test_the_vault_servers_instructions_send_a_migration_to_the_guide() -> None:
    async with Client(_vault_server()) as client:
        init = client.initialize_result

    assert init is not None and init.instructions is not None
    for trigger in TRIGGERS:
        assert trigger in init.instructions
    assert "work_memory_import_guide" in init.instructions
    assert "migration_guide resource" in init.instructions


async def test_a_profile_names_the_guide_once_and_its_tools_exist() -> None:
    gateway = build_gateway(_gateway_config(), _gateway_services())

    async with Client(gateway.profile_servers["full"]) as client:
        init = client.initialize_result
        tools = {t.name for t in await client.list_tools()}
        resources = {str(r.uri) for r in await client.list_resources()}

    assert init is not None and init.instructions is not None
    assert init.instructions.count("MIGRATION:") == 1
    for trigger in TRIGGERS:
        assert trigger in init.instructions
    assert "work_memory_import_guide" in init.instructions
    assert {"work_memory_import_guide", "personal_memory_import_guide"} <= tools
    # The stable name the setup skill points at (#745), as a profile mounts it.
    assert "guide://work_memory/work/migration_guide" in resources
    assert "guide://personal_memory/personal/migration_guide" in resources


async def test_the_curator_profile_gets_no_migration_pointer() -> None:
    """The curator files the inbox; it never imports, and its profile refuses
    the import tools."""
    gateway = build_gateway(_gateway_config(), _gateway_services())

    async with Client(gateway.profile_servers["curator"]) as client:
        init = client.initialize_result

    assert init is not None and init.instructions is not None
    assert "MIGRATION:" not in init.instructions


def test_the_memory_skill_points_at_the_guide() -> None:
    text = (SKILLS / "palaia-memory" / "SKILL.md").read_text(encoding="utf-8")
    assert "`import_guide`" in text
    assert "`migration_guide`" in text
    assert "`palaia-migrate`" in text
