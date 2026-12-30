"""Gateway assembly: profiles, vault disambiguation, renames, config errors.

Covers the SPEC-105 acceptance criteria that don't need a live HTTP
connection: distinguishable tool families for two vaults, a profile
subset hiding the rest, and a rename changing the exposed name after a
config reload (rebuild).
"""

from __future__ import annotations

import logging

import pytest
from fastmcp import Client
from mcp.types import TextContent

from palaia_hub.gateway.build import GatewayConfigError, build_gateway
from palaia_hub.gateway.config import GatewayConfig, ProfileConfig, VaultMountConfig
from palaia_hub.gateway.fake_vault import FakeVaultService


def _two_vault_config(**overrides: object) -> GatewayConfig:
    work = VaultMountConfig(key="work", name="work", purpose="Work knowledge.", **overrides)
    personal = VaultMountConfig(key="personal", name="personal", purpose="Personal notes.")
    return GatewayConfig(
        vaults=[work, personal],
        profiles=[
            ProfileConfig(path="full", vaults=["work", "personal"]),
            ProfileConfig(path="work-only", vaults=["work"]),
        ],
    )


async def _tool_names(server: object) -> set[str]:  # noqa: ANN001
    async with Client(server) as client:
        tools = await client.list_tools()
    return {t.name for t in tools}


@pytest.mark.anyio
async def test_two_vaults_produce_distinguishable_tool_families() -> None:
    config = _two_vault_config()
    services = {"work": FakeVaultService(), "personal": FakeVaultService()}
    gateway = build_gateway(config, services)

    names = await _tool_names(gateway.profile_servers["full"])
    assert "work_memory_search" in names
    assert "personal_memory_search" in names
    assert "work_memory_write" in names
    assert "personal_memory_write" in names


@pytest.mark.anyio
async def test_profile_subset_hides_the_rest() -> None:
    config = _two_vault_config()
    services = {"work": FakeVaultService(), "personal": FakeVaultService()}
    gateway = build_gateway(config, services)

    full_names = await _tool_names(gateway.profile_servers["full"])
    work_only_names = await _tool_names(gateway.profile_servers["work-only"])

    assert "personal_memory_search" in full_names
    assert "personal_memory_search" not in work_only_names
    assert "work_memory_search" in work_only_names


@pytest.mark.anyio
async def test_rename_changes_the_exposed_name_after_reload() -> None:
    services = {"work": FakeVaultService(), "personal": FakeVaultService()}

    before = build_gateway(_two_vault_config(), services)
    before_names = await _tool_names(before.profile_servers["full"])
    assert "work_memory_search" in before_names

    # Simulate a config edit + reload: rebuild with a rename in place.
    after_config = _two_vault_config(tool_renames={"search": "quicksearch"})
    after = build_gateway(after_config, services)
    after_names = await _tool_names(after.profile_servers["full"])

    assert "work_memory_quicksearch" in after_names
    assert "work_memory_search" not in after_names
    # Untouched vault/action is unaffected.
    assert "personal_memory_search" in after_names


@pytest.mark.anyio
async def test_invalid_rename_chars_are_sanitized_with_a_warning(
    caplog: logging.LogCaptureFixture,
) -> None:
    caplog.set_level(logging.WARNING, logger="palaia_hub.gateway.naming")
    services = {"work": FakeVaultService(), "personal": FakeVaultService()}
    config = _two_vault_config(tool_renames={"search": "quick search!"})

    gateway = build_gateway(config, services)

    names = await _tool_names(gateway.profile_servers["full"])
    assert "work_memory_quick_search" in names
    assert any("sanitized to" in record.message for record in caplog.records)


def test_build_gateway_raises_clear_error_for_missing_vault_service() -> None:
    config = _two_vault_config()
    with pytest.raises(GatewayConfigError, match="personal"):
        build_gateway(config, {"work": FakeVaultService()})


def test_gateway_asgi_mounts_are_keyed_by_profile_path() -> None:
    config = _two_vault_config()
    services = {"work": FakeVaultService(), "personal": FakeVaultService()}
    gateway = build_gateway(config, services)
    assert set(gateway.mounts) == {"/mcp/full", "/mcp/work-only"}


@pytest.mark.anyio
async def test_profile_instructions_carry_every_mounted_vaults_identity() -> None:
    """`mount()` does not propagate a mounted server's `instructions`, so the
    profile server itself must carry an IDENTITY line per vault it exposes
    (deliverable #4) — otherwise a real client connecting to `/mcp/<profile>`
    would see no IDENTITY line at all, only the vault's own (unmounted,
    client-invisible) server ever having one.
    """
    config = _two_vault_config()
    services = {"work": FakeVaultService(), "personal": FakeVaultService()}
    gateway = build_gateway(config, services)

    async with Client(gateway.profile_servers["full"]) as client:
        init = client.initialize_result

    assert init is not None
    assert init.instructions is not None
    assert "IDENTITY: this is the 'work' memory vault" in init.instructions
    assert "IDENTITY: this is the 'personal' memory vault" in init.instructions


def test_zero_profiles_builds_an_empty_but_valid_gateway() -> None:
    config = GatewayConfig(vaults=[VaultMountConfig(key="work", name="work")], profiles=[])
    gateway = build_gateway(config, {"work": FakeVaultService()})
    assert gateway.mounts == {}


# --- SPEC-305 deliverable #3: per-tool visibility within a mounted family --


@pytest.mark.anyio
async def test_hidden_tool_is_absent_from_tools_list() -> None:
    config = GatewayConfig(
        vaults=[VaultMountConfig(key="work", name="work")],
        profiles=[
            ProfileConfig(path="default", vaults=["work"], hidden_tools=["work_memory_delete"])
        ],
    )
    gateway = build_gateway(config, {"work": FakeVaultService()})

    names = await _tool_names(gateway.profile_servers["default"])

    assert "work_memory_delete" not in names
    assert "work_memory_search" in names  # every other tool is unaffected


@pytest.mark.anyio
async def test_hidden_tool_is_refused_on_call_not_merely_unlisted() -> None:
    config = GatewayConfig(
        vaults=[VaultMountConfig(key="work", name="work")],
        profiles=[
            ProfileConfig(path="default", vaults=["work"], hidden_tools=["work_memory_delete"])
        ],
    )
    gateway = build_gateway(config, {"work": FakeVaultService()})

    async with Client(gateway.profile_servers["default"]) as client:
        with pytest.raises(Exception, match="[Uu]nknown tool"):
            await client.call_tool("work_memory_delete", {"ref": "anything"})


@pytest.mark.anyio
async def test_hidden_tools_do_not_affect_a_sibling_profile_sharing_the_vault() -> None:
    """Hiding is per-profile (a global transform on *that profile's own*
    FastMCP instance), never a mutation of the shared vault tool server —
    see ``gateway/build.py``'s comment. A second profile mounting the same
    vault, with no ``hidden_tools`` of its own, still sees everything."""
    config = GatewayConfig(
        vaults=[VaultMountConfig(key="work", name="work")],
        profiles=[
            ProfileConfig(path="locked", vaults=["work"], hidden_tools=["work_memory_delete"]),
            ProfileConfig(path="open", vaults=["work"]),
        ],
    )
    gateway = build_gateway(config, {"work": FakeVaultService()})

    open_names = await _tool_names(gateway.profile_servers["open"])
    assert "work_memory_delete" in open_names


# --- SPEC-305 deliverable #4: semantic tool routing -------------------------


@pytest.mark.anyio
async def test_semantic_routing_profile_exposes_only_find_and_invoke_tool() -> None:
    config = GatewayConfig(
        vaults=[VaultMountConfig(key="work", name="work")],
        profiles=[ProfileConfig(path="default", vaults=["work"], semantic_routing=True)],
    )
    gateway = build_gateway(config, {"work": FakeVaultService()})

    names = await _tool_names(gateway.profile_servers["default"])

    assert names == {"find_tool", "invoke_tool"}


@pytest.mark.anyio
async def test_semantic_routing_find_tool_finds_and_invoke_tool_invokes() -> None:
    config = GatewayConfig(
        vaults=[VaultMountConfig(key="work", name="work", purpose="Work knowledge.")],
        profiles=[ProfileConfig(path="default", vaults=["work"], semantic_routing=True)],
    )
    services = {"work": FakeVaultService()}
    gateway = build_gateway(config, services)

    async with Client(gateway.profile_servers["default"]) as client:
        found = await client.call_tool("find_tool", {"query": "work_memory_search"})
        matches = found.structured_content["matches"]
        assert any(m["name"] == "work_memory_search" for m in matches)

        result = await client.call_tool(
            "invoke_tool",
            {"name": "work_memory_write", "arguments": {"title": "Note", "body": "hello"}},
        )
        assert result.is_error is not True


@pytest.mark.anyio
async def test_semantic_routing_documents_every_parameter() -> None:
    config = GatewayConfig(
        vaults=[VaultMountConfig(key="work", name="work")],
        profiles=[ProfileConfig(path="default", vaults=["work"], semantic_routing=True)],
    )
    gateway = build_gateway(config, {"work": FakeVaultService()})

    async with Client(gateway.profile_servers["default"]) as client:
        tools = await client.list_tools()

    for tool in tools:
        for parameter, schema in tool.inputSchema["properties"].items():
            assert schema.get("description"), f"{tool.name}.{parameter} has no description"


@pytest.mark.anyio
@pytest.mark.parametrize(
    ("arguments", "said"),
    [
        ({"body": "hello"}, "The argument 'title' is missing."),
        ({"title": "Note", "body": "hello", "no_such_field": 1}, "no argument 'no_such_field'"),
        ({"title": ["not", "a", "string"], "body": "hello"}, "The argument 'title' does not fit"),
    ],
)
async def test_semantic_routing_invalid_arguments_come_back_as_an_error_result(
    arguments: dict[str, object], said: str
) -> None:
    # invoke_tool's description promises an error result, so the router
    # itself has to turn the real tool's argument validation into one —
    # called on the server directly, not through a client whose protocol
    # layer would paper over an escaping exception.
    config = GatewayConfig(
        vaults=[VaultMountConfig(key="work", name="work")],
        profiles=[ProfileConfig(path="default", vaults=["work"], semantic_routing=True)],
    )
    services = {"work": FakeVaultService()}
    gateway = build_gateway(config, services)

    result = await gateway.profile_servers["default"].call_tool(
        "invoke_tool", {"name": "work_memory_write", "arguments": arguments}
    )

    assert result.is_error is True
    [message] = result.content
    assert isinstance(message, TextContent)
    # Issue #1385: a sentence a model can act on, not pydantic's own report.
    assert said in message.text
    assert "This tool accepts: title, body, folder, type, tags." in message.text
    assert "pydantic" not in message.text
    assert await services["work"].list_notes() == []


@pytest.mark.anyio
async def test_semantic_routing_hidden_tools_still_apply_before_routing() -> None:
    config = GatewayConfig(
        vaults=[VaultMountConfig(key="work", name="work")],
        profiles=[
            ProfileConfig(
                path="default",
                vaults=["work"],
                hidden_tools=["work_memory_delete"],
                semantic_routing=True,
            )
        ],
    )
    gateway = build_gateway(config, {"work": FakeVaultService()})

    async with Client(gateway.profile_servers["default"]) as client:
        found = await client.call_tool("find_tool", {"query": "delete"})
        matches = found.structured_content["matches"]
        assert not any(m["name"] == "work_memory_delete" for m in matches)
        # Issue #397: unlisted is not enough — invoking it by name is refused too.
        result = await client.call_tool(
            "invoke_tool",
            {"name": "work_memory_delete", "arguments": {"permalink": "x"}},
            raise_on_error=False,
        )
        assert result.is_error is True
