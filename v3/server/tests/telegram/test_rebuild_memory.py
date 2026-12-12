"""Issue #850: rebuilding a Telegram profile hands FastMCP no new tool function.

The Telegram tools are built per profile path (the path is the identity the
outbound grant is keyed by), so they are the one tool family the gateway
builds per path rather than once. ``tests/gateway/test_rebuild_memory.py``
explains why a rebuild must not build them again.
"""

from __future__ import annotations

import pytest
from fastmcp import Client
from fastmcp.server.dependencies import without_injected_parameters
from fastmcp.utilities.types import get_cached_typeadapter

from palaia_hub.gateway.config import GatewayConfig, ProfileConfig, VaultMountConfig
from palaia_hub.gateway.dynamic import DynamicGateway
from palaia_hub.gateway.fake_vault import FakeVaultService
from palaia_hub.telegram.service import TelegramService

pytestmark = pytest.mark.anyio

VAULT = VaultMountConfig(key="work", name="work", purpose="Work vault.")


async def _names(gateway: DynamicGateway) -> set[str]:
    async with Client(gateway.profile_servers["default"]) as client:
        return {tool.name for tool in await client.list_tools()}


def _cached_functions() -> tuple[int, int]:
    return (
        get_cached_typeadapter.cache_info().currsize,
        without_injected_parameters.cache_info().currsize,
    )


async def test_a_telegram_profile_rebuild_hands_fastmcp_no_new_tool_function(
    service: TelegramService,
) -> None:
    gateway = DynamicGateway(
        GatewayConfig(
            vaults=[VAULT],
            profiles=[ProfileConfig(path="default", vaults=["work"], telegram=True)],
        ),
        {"work": FakeVaultService()},
        telegram_service=service,
    )
    await gateway.start()
    try:
        assert "telegram_send" in await _names(gateway)
        cached = _cached_functions()

        for _ in range(4):
            await gateway.upsert_profile("default", ["work"], telegram=True)
            assert "telegram_send" in await _names(gateway)

        assert _cached_functions() == cached
    finally:
        await gateway.aclose()
