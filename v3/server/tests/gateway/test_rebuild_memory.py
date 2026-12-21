"""Issue #850: a profile rebuild hands FastMCP no new tool function and lets
the previous generation go.

FastMCP keeps two wrappers and a pydantic ``TypeAdapter`` per tool
*function*, in module-level caches of 5000 entries that hold the function.
``DynamicGateway`` rebuilds profiles at runtime: every profile edit, every
marketplace install, and every time an external server goes up or down
(``upstream/monitor.py`` probes once a minute). Each rebuild used to build
new tool closures, so each one stayed in those caches, and a semantic-routing
profile's ``find_tool``/``invoke_tool`` closures held the whole previous
profile server with them: a long-running hub grew with every rebuild.

Nothing here clears a cache: these tests measure what the hub itself keeps.
"""

from __future__ import annotations

import asyncio
import gc

import pytest
from fastmcp import Client, FastMCP
from fastmcp.server.dependencies import without_injected_parameters
from fastmcp.utilities.types import get_cached_typeadapter

from palaia_hub.directory.service import DirectoryService
from palaia_hub.directory.store import DirectoryStore
from palaia_hub.gateway.config import GatewayConfig, ProfileConfig, VaultMountConfig
from palaia_hub.gateway.dynamic import DynamicGateway
from palaia_hub.gateway.fake_vault import FakeVaultService
from palaia_hub.messenger.service import MessengerService
from palaia_hub.messenger.store import MessengerStore
from palaia_hub.stash.service import StashService
from palaia_hub.stash.store import StashStore

pytestmark = pytest.mark.anyio

ROUNDS = 6
#: A path no other test uses, so the servers counted below are this file's.
PATH = "rebuild-850"


def _shape(semantic_routing: bool) -> dict[str, bool]:
    return {
        "stash": True,
        "directory": True,
        "messenger": True,
        "semantic_routing": semantic_routing,
    }


def _gateway(semantic_routing: bool) -> DynamicGateway:
    directory = DirectoryService(DirectoryStore(":memory:"))
    return DynamicGateway(
        GatewayConfig(
            vaults=[VaultMountConfig(key="work", name="work", purpose="Work vault.")],
            profiles=[ProfileConfig(path=PATH, vaults=["work"], **_shape(semantic_routing))],
        ),
        {"work": FakeVaultService()},
        stash_service=StashService(StashStore(":memory:")),
        directory_service=directory,
        messenger_service=MessengerService(MessengerStore(":memory:"), directory),
    )


async def _rebuild(gateway: DynamicGateway, semantic_routing: bool) -> None:
    await gateway.upsert_profile(PATH, ["work"], **_shape(semantic_routing))


async def _use(gateway: DynamicGateway) -> None:
    """List and call through the served surface, as a client would."""
    async with Client(gateway.profile_servers[PATH]) as client:
        names = {tool.name for tool in await client.list_tools()}
        if names == {"find_tool", "invoke_tool"}:
            await client.call_tool("find_tool", {"query": "memory status"})
            result = await client.call_tool("invoke_tool", {"name": "memory_status"})
        else:
            assert {"memory_status", "stash_set", "messenger_send"} <= names
            result = await client.call_tool("memory_status", {})
        assert f"tool set {PATH!r}" in str(result.content[0])


def _cached_functions() -> tuple[int, int]:
    return (
        get_cached_typeadapter.cache_info().currsize,
        without_injected_parameters.cache_info().currsize,
    )


@pytest.mark.parametrize("semantic_routing", [False, True])
async def test_a_profile_rebuild_hands_fastmcp_no_new_tool_function(
    semantic_routing: bool,
) -> None:
    gateway = _gateway(semantic_routing)
    await gateway.start()
    try:
        await _use(gateway)
        cached = _cached_functions()

        for _ in range(ROUNDS):
            await _rebuild(gateway, semantic_routing)
            await _use(gateway)

        assert _cached_functions() == cached
    finally:
        await gateway.aclose()


def _alive(name: str) -> int:
    gc.collect()
    return sum(1 for o in gc.get_objects() if isinstance(o, FastMCP) and o.name == name)


async def test_a_rebuilt_semantic_routing_profile_lets_its_earlier_servers_go() -> None:
    gateway = _gateway(semantic_routing=True)
    await gateway.start()
    try:
        for _ in range(ROUNDS):
            await _use(gateway)
            generation = gateway._generations[PATH]
            await _rebuild(gateway, semantic_routing=True)
            await asyncio.wait_for(generation.closed.wait(), timeout=5)
        del generation

        # The live generation, and the one retired last: the gateway keeps it
        # in its retired set until the next rebuild prunes it.
        assert _alive(f"palaia-gateway-{PATH}") <= 2
        assert _alive(f"palaia-gateway-{PATH}-router") <= 2
    finally:
        await gateway.aclose()
