"""A Telegram rule is changed over MCP as on the dashboard, bot and chat
included (issue #806).

``PUT /api/telegram/routes/{bot}/{chat}`` names the rule as it is now in its
path and the rule afterwards in its body. ``palaia_telegram_route_replace``
takes both apart (``old_bot``/``old_chat`` and ``bot``/``chat``), so moving
rule ``support/-1001`` to ``other/-2002`` replaces that rule instead of
addressing a rule for the new identity, which does not exist yet.
"""

from __future__ import annotations

import asyncio
from collections.abc import AsyncIterator
from pathlib import Path
from typing import Any

import pytest
from auth._asgi_mcp_client import mcp_client_transport
from fastmcp import Client

from palaia_hub.config import load_config
from palaia_hub.serve import ProductionApp, build_production_app
from palaia_hub.vault import VaultRegistry

from .conftest import VAULT_SCOPES

pytestmark = pytest.mark.anyio

PROFILE_URL = "https://testserver/mcp/default/"
INBOX = {"kind": "inbox", "vault": "work"}


class _SilentBotApi:
    """Telegram that never answers: a poll waits until cancelled, nothing is sent."""

    async def get_updates(
        self, token: str, *, offset: int | None, timeout: float, allowed_updates: tuple[str, ...]
    ) -> list[dict[str, Any]]:
        await asyncio.Event().wait()
        return []

    async def send_message(self, token: str, **_: Any) -> dict[str, Any]:
        raise AssertionError("nothing is sent in this test")

    async def edit_message_text(self, token: str, **_: Any) -> dict[str, Any]:
        raise AssertionError("nothing is edited in this test")

    async def delete_message(self, token: str, **_: Any) -> bool:
        raise AssertionError("nothing is deleted in this test")

    async def get_me(self, token: str) -> dict[str, Any]:
        return {"id": 1, "is_bot": True, "username": "palaia_test_bot"}

    async def get_chat(self, token: str, **_: Any) -> dict[str, Any]:
        raise AssertionError("no chat is looked up in this test")


@pytest.fixture
async def telegram_hub(tmp_path: Path) -> AsyncIterator[ProductionApp]:
    registry = VaultRegistry(tmp_path)
    await registry.create("work", tmp_path / "vaults" / "work", purpose="Work notes.")
    (tmp_path / "config.yaml").write_text(
        "mode: locked\n"
        "gateway:\n"
        "  profiles:\n"
        "    - path: default\n"
        "      vaults: [work]\n"
        "telegram:\n"
        "  bots:\n"
        "    - key: support\n"
        "      token_secret: telegram_support\n"
        "    - key: other\n"
        "      token_secret: telegram_other\n"
        "  routes:\n"
        "    - bot: support\n"
        '      chat: "-1001"\n'
        "      destination:\n"
        "        kind: inbox\n"
        "        vault: work\n",
        encoding="utf-8",
    )
    config = load_config(home=tmp_path, create_if_missing=False)
    built = await build_production_app(config, home=tmp_path, telegram_api=_SilentBotApi())
    assert built.secret_store is not None
    built.secret_store.put("telegram_support", "123:support-test-token")
    built.secret_store.put("telegram_other", "456:other-test-token")
    try:
        async with built.app.router.lifespan_context(built.app):
            yield built
    finally:
        await built.dynamic_gateway.aclose()
        for attribute in ("stash_store", "directory_store", "messenger_store"):
            store = getattr(built, attribute)
            if store is not None:
                store.close()


def _rules(home: Path) -> set[tuple[str, str]]:
    """The rules the next start would run: config.yaml through the real loader."""
    config = load_config(home=home, create_if_missing=False)
    assert config.telegram is not None
    return {(r.bot, r.chat) for r in config.telegram.routes}


async def test_a_rule_moves_to_another_bot_and_chat_over_mcp(
    telegram_hub: ProductionApp, tmp_path: Path
) -> None:
    admin = telegram_hub.token_store.create("ops", "default", [*VAULT_SCOPES, "hub:admin"])
    transport = mcp_client_transport(telegram_hub.app, PROFILE_URL, token=admin.token)
    async with Client(transport) as client:
        tools = {t.name: t for t in await client.list_tools()}
        replace = tools["palaia_telegram_route_replace"].inputSchema
        assert {"old_bot", "old_chat", "bot", "chat", "destination"} <= set(replace["properties"])
        assert {"old_bot", "old_chat"} <= set(replace["required"])

        moved = await client.call_tool(
            "palaia_telegram_route_replace",
            {
                "old_bot": "support",
                "old_chat": "-1001",
                "bot": "other",
                "chat": "-2002",
                "destination": INBOX,
            },
        )
    assert moved.structured_content is not None, moved
    status = moved.structured_content["result"]
    assert {(r["bot"], r["chat"]) for r in status["routes"]} == {("other", "-2002")}
    assert _rules(tmp_path) == {("other", "-2002")}
