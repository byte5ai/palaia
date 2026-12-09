"""A profile served through ``find_tool``/``invoke_tool`` (semantic routing)
hides the admin tools from a connection without ``hub:admin`` just like a
plain profile: ``find_tool`` never names them and ``invoke_tool`` refuses."""

from __future__ import annotations

from collections.abc import AsyncIterator
from dataclasses import dataclass
from pathlib import Path

import pytest
from auth._asgi_mcp_client import mcp_client_transport
from fastapi import FastAPI
from fastmcp import Client

from palaia_hub.admin import AdminToolkit
from palaia_hub.app import create_app
from palaia_hub.auth.store import TokenStore
from palaia_hub.auth.wiring import build_profile_verifiers
from palaia_hub.config import HubConfig
from palaia_hub.gateway.build import build_gateway
from palaia_hub.gateway.config import GatewayConfig, ProfileConfig, VaultMountConfig
from palaia_hub.gateway.fake_vault import FakeVaultService

from .conftest import VAULT_SCOPES

pytestmark = pytest.mark.anyio

URL = "https://testserver/mcp/default/"


@dataclass
class Routed:
    app: FastAPI
    store: TokenStore


@pytest.fixture
async def routed(tmp_path: Path) -> AsyncIterator[Routed]:
    store = TokenStore(home=tmp_path)
    toolkit = AdminToolkit(home=tmp_path, token_store=store)
    config = GatewayConfig(
        vaults=[VaultMountConfig(key="work", name="work")],
        profiles=[ProfileConfig(path="default", vaults=["work"], semantic_routing=True)],
    )
    gateway = build_gateway(
        config,
        {"work": FakeVaultService()},
        token_verifiers=build_profile_verifiers(["default"], store),  # type: ignore[arg-type]
        admin_server=toolkit.server,
    )
    app = create_app(HubConfig(), gateway=gateway, token_store=store, admin_toolkit=toolkit)
    async with app.router.lifespan_context(app):
        yield Routed(app=app, store=store)


async def _find_and_invoke(routed: Routed, scopes: list[str]) -> tuple[set[str], bool]:
    created = routed.store.create("app", "default", scopes)
    transport = mcp_client_transport(routed.app, URL, token=created.token)
    async with Client(transport) as client:
        assert {t.name for t in await client.list_tools()} == {"find_tool", "invoke_tool"}
        found = await client.call_tool("find_tool", {"query": "palaia status restart settings"})
        names = {m["name"] for m in (found.structured_content or {}).get("matches", [])}
        invoked = await client.call_tool_mcp(
            "invoke_tool", {"name": "palaia_status", "arguments": {}}
        )
    return names, not invoked.isError


async def test_without_the_scope_find_tool_hides_and_invoke_tool_refuses(routed: Routed) -> None:
    names, invoked = await _find_and_invoke(routed, VAULT_SCOPES)
    assert not {n for n in names if n.startswith("palaia_")}
    assert invoked is False


async def test_with_the_scope_both_reach_the_admin_tools(routed: Routed) -> None:
    names, invoked = await _find_and_invoke(routed, [*VAULT_SCOPES, "hub:admin"])
    assert "palaia_status" in names
    assert invoked is True
