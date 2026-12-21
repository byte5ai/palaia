"""What a connected agent sees of the rules: the digest in the server
instructions and the ``rules_briefing`` tool (SPEC-710 "MCP")."""

from __future__ import annotations

from pathlib import Path

import pytest
from fastmcp import Client
from mcp.types import Implementation

from palaia_hub.agent_rules.render import BRIEFING_TOOL, DIGEST_MAX
from palaia_hub.agent_rules.service import AgentRulesService
from palaia_hub.gateway.build import build_gateway
from palaia_hub.gateway.config import (
    CURATOR_PROFILE_PATH,
    GatewayConfig,
    ProfileConfig,
    VaultMountConfig,
)
from palaia_hub.gateway.fake_vault import FakeVaultService
from palaia_hub.gateway.memory_tools import memory_habits_block
from palaia_hub.gateway.rules_tools import PROMPT_NAME, app_from_client_name

from .conftest import add_project, make_service, rule

pytestmark = pytest.mark.anyio

INSTRUCTIONS_LIMIT = 4096


def _gateway(
    svc: AgentRulesService | None,
    *,
    path: str = "default",
    purposes: tuple[str, ...] = ("Work notes.",),
) -> object:
    vaults = [
        VaultMountConfig(key=f"v{n}", name=f"v{n}", purpose=p) for n, p in enumerate(purposes)
    ]
    config = GatewayConfig(
        vaults=vaults, profiles=[ProfileConfig(path=path, vaults=[v.key for v in vaults])]
    )
    gateway = build_gateway(
        config, {v.key: FakeVaultService() for v in vaults}, agent_rules_service=svc
    )
    return gateway.profile_servers[path]


async def _connect(server: object, client_name: str = "test-client") -> tuple[str, set[str]]:
    async with Client(
        server,  # type: ignore[arg-type]
        client_info=Implementation(name=client_name, version="1.0"),
    ) as client:
        init = client.initialize_result
        tools = {t.name for t in await client.list_tools()}
    assert init is not None
    return init.instructions or "", tools


async def test_without_rules_the_instructions_stay_byte_for_byte(tmp_path: Path) -> None:
    before, tools_before = await _connect(_gateway(None))
    empty, tools_empty = await _connect(_gateway(make_service(tmp_path)))
    assert empty == before
    assert BRIEFING_TOOL not in tools_before and BRIEFING_TOOL in tools_empty


async def test_the_general_rules_arrive_with_the_instructions_after_the_habits(
    tmp_path: Path,
) -> None:
    svc = make_service(tmp_path)
    rule(svc, "Never push to main.")
    rule(svc, "Codex only rule.", apps=["codex"])
    text, _ = await _connect(_gateway(svc))
    assert "- Never push to main." in text and "Codex only rule." not in text
    assert text.index(memory_habits_block()) < text.index("RULES:") < text.index("HELP:")


async def test_a_full_digest_and_long_purposes_still_fit_and_keep_the_rules(
    tmp_path: Path,
) -> None:
    svc = make_service(tmp_path)
    for n in range(12):
        rule(svc, f"General rule {n} " + "z" * 150)
    digest = svc.digest()
    assert digest is not None and len(digest) > DIGEST_MAX - 300
    text, _ = await _connect(_gateway(svc, purposes=("P" * 3000, "Q" * 3000)))
    assert len(text) <= INSTRUCTIONS_LIMIT
    assert digest in text


async def test_the_curator_gets_neither_rules_nor_the_tool(tmp_path: Path) -> None:
    svc = make_service(tmp_path)
    rule(svc, "Never push to main.")
    text, tools = await _connect(_gateway(svc, path=CURATOR_PROFILE_PATH))
    assert "RULES:" not in text and BRIEFING_TOOL not in tools


async def test_the_tool_finds_the_app_and_the_project_by_itself(tmp_path: Path) -> None:
    svc = make_service(tmp_path)
    add_project(svc)
    rule(svc, "General rule.")
    rule(svc, "Codex in web.", project="web", apps=["codex"])
    server = _gateway(svc)
    async with Client(
        server,  # type: ignore[arg-type]
        client_info=Implementation(name="codex-mcp-client", version="0.9"),
    ) as client:
        found = await client.call_tool(BRIEFING_TOOL, {"git_remote": "git@github.com:acme/web.git"})
        plain = await client.call_tool(BRIEFING_TOOL, {"app": "claude-code-cli"})
        prompt = await client.get_prompt(PROMPT_NAME)
    assert found.structured_content is not None
    assert found.structured_content["app"] == "codex"
    assert found.structured_content["project"] == "web"
    assert "Codex in web." in found.content[0].text  # type: ignore[union-attr]
    assert plain.structured_content is not None and plain.structured_content["project"] is None
    assert "Codex in web." not in plain.content[0].text  # type: ignore[union-attr]
    assert "General rule." in prompt.messages[0].content.text  # type: ignore[union-attr]


def test_client_names_map_to_apps() -> None:
    assert app_from_client_name("claude-code") == "claude-code-cli"
    assert app_from_client_name("Claude Code") == "claude-code-cli"
    assert app_from_client_name("codex-mcp-client") == "codex"
    assert app_from_client_name("gemini-cli-mcp-client") == "gemini-cli"
    assert app_from_client_name("claude-ai") == "claude-ai"
    assert app_from_client_name("Something else") == "generic"
    assert app_from_client_name(None) == "generic"
