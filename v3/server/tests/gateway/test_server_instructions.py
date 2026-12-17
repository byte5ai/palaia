"""What every connected agent is told at ``initialize`` (issues #1061, #521).

A freshly connected agent gets the server instructions before anything else,
and a client may cut them: Claude Code keeps the first 4,096 characters of a
server's instructions (2,048 before v2.1.296; code.claude.com/docs/en/mcp,
"Tool search for MCP server authors", checked 2026-12-15) and drops the rest
without a word, which is how #521 found them truncated. So:

- the memory habits the ``palaia-memory`` skill teaches come once per
  profile, right after the IDENTITY lines, and say what the skill's "In
  short" section says, line for line;
- palaia's own text stays within the older, smaller limit, and a profile
  with several memories and outside tools within the current one.
"""

from __future__ import annotations

import re
from pathlib import Path

import pytest
from fastmcp import Client

from palaia_hub.gateway.build import (
    build_gateway,
    help_pointer,
    profile_instructions,
    upstream_identity_block,
)
from palaia_hub.gateway.config import (
    CURATOR_PROFILE_PATH,
    GatewayConfig,
    ProfileConfig,
    VaultMountConfig,
)
from palaia_hub.gateway.fake_vault import FakeVaultService
from palaia_hub.gateway.memory_tools import MEMORY_HABITS, memory_habits_block
from palaia_hub.upstream.models import UpstreamConfig

MEMORY_SKILL = Path(__file__).resolve().parents[3] / "clients" / "skills" / "palaia-memory"

pytestmark = pytest.mark.anyio

#: Claude Code's limit on a server's instructions today, and before v2.1.296.
INSTRUCTIONS_LIMIT = 4096
OLDER_INSTRUCTIONS_LIMIT = 2048


async def _instructions(vaults: list[VaultMountConfig], path: str = "default") -> str:
    config = GatewayConfig(
        vaults=vaults, profiles=[ProfileConfig(path=path, vaults=[v.key for v in vaults])]
    )
    server = build_gateway(config, {v.key: FakeVaultService() for v in vaults}).profile_servers[
        path
    ]
    async with Client(server) as client:
        init = client.initialize_result
    assert init is not None
    return init.instructions or ""


def _skill_in_short() -> list[str]:
    body = (MEMORY_SKILL / "SKILL.md").read_text(encoding="utf-8")
    section = body[body.index("## In short") :]
    section = section[: section.index("\n## ", 1)]
    bullets = re.split(r"\n- ", "\n" + section.split("\n- ", 1)[1])
    return [" ".join(b.replace("`", "").split()) for b in bullets if b.strip()]


def test_the_habits_are_the_memory_skills_in_short_line_for_line() -> None:
    """#1061: the habits live in the palaia-memory skill, which needs a
    manual install per client. The server gives every agent the same lines;
    rewording one side turns this red until the other follows."""
    assert _skill_in_short() == list(MEMORY_HABITS)
    # What the issue asks the block to cover.
    text = " ".join(MEMORY_HABITS)
    for habit in (
        "recall what memory knows",  # search before answering from memory
        "goes in with capture in the same turn",  # what to save
        "save to exactly one",  # and where
        "edit the note that matches instead of writing a second one",  # update, not duplicate
        "ask the person rather than guess",
    ):
        assert habit in text, habit
    assert len(MEMORY_HABITS) == 6


async def test_the_habits_come_once_per_profile_right_after_the_identity_lines() -> None:
    vaults = [
        VaultMountConfig(key=key, name=key, purpose=f"{key.title()} notes.")
        for key in ("work", "personal", "team")
    ]
    text = await _instructions(vaults)
    assert text.count(memory_habits_block()) == 1
    assert text.count("IDENTITY: this is the") == 3
    order = [
        text.index("IDENTITY: this is the 'work' memory vault"),
        text.index("IDENTITY: this is the 'team' memory vault"),
        text.index("HABITS:"),
        text.index(help_pointer()),
        text.index("MIGRATION:"),
    ]
    assert order == sorted(order), order


async def test_the_curator_is_told_no_habits() -> None:
    """The curator files what others saved; it answers nobody and saves
    nothing it learned, so the habits and the help pointer are not its."""
    text = await _instructions([VaultMountConfig(key="work", name="work")], CURATOR_PROFILE_PATH)
    assert "IDENTITY: this is the 'work' memory vault" in text
    assert "HABITS:" not in text and "HELP:" not in text and "MIGRATION:" not in text


async def test_palaias_own_text_fits_the_older_limit() -> None:
    """#521 item 3: one memory with the default purpose is palaia's own text
    alone, and it fits even a client that cuts at 2,048 characters."""
    text = await _instructions([VaultMountConfig(key="work", name="work")])
    assert len(text) <= OLDER_INSTRUCTIONS_LIMIT, len(text)


async def test_a_full_profile_fits_the_current_limit() -> None:
    """Four memories with a long purpose each and three outside tools, more
    than a household or a small team sets up, still fit 4,096 characters."""
    vaults = [
        VaultMountConfig(key=key, name=key, purpose="P" * 200)
        for key in ("work", "personal", "team", "archive")
    ]
    text = await _instructions(vaults)
    upstreams = [
        upstream_identity_block(
            UpstreamConfig(
                key=f"tool{n}", kind="http", display_name="T" * 40, url="http://127.0.0.1:9/mcp"
            )
        )
        for n in range(3)
    ]
    total = len("\n\n".join([text, *upstreams]))
    assert total <= INSTRUCTIONS_LIMIT, total


async def test_a_long_purpose_never_pushes_the_rules_out() -> None:
    """#1091: a purpose has no length limit. One of 4,096 characters used
    to fill the whole space a client keeps, so it cut every memory rule and
    the about_palaia hint. The purposes now get what the rules leave."""
    vaults = [
        VaultMountConfig(key="work", name="work", purpose="W" * 4096),
        VaultMountConfig(key="team", name="team", purpose="Team notes."),
    ]
    text = await _instructions(vaults)
    assert len(text) <= INSTRUCTIONS_LIMIT, len(text)
    kept = text[:INSTRUCTIONS_LIMIT]
    for rule in (memory_habits_block(), help_pointer(), "MIGRATION:"):
        assert rule in kept, rule
    # The short purpose stays whole; the long one says where the rest is.
    assert "IDENTITY: this is the 'team' memory vault. Team notes." in kept
    assert "W" * 1000 in kept and "(memory_status has the rest)" in kept


def test_long_purposes_share_the_room_with_outside_services() -> None:
    """Several long purposes next to outside services: the services'
    provenance lines (SPEC-302) and the rules still fit."""
    vaults = [
        VaultMountConfig(key=key, name=key, purpose=key[0].upper() * 3000)
        for key in ("work", "personal", "team")
    ]
    upstreams = [
        UpstreamConfig(
            key=f"tool{n}", kind="http", display_name="T" * 40, url="http://127.0.0.1:9/mcp"
        )
        for n in range(3)
    ]
    text = profile_instructions(vaults, upstreams, agent_facing=True)
    assert text is not None
    assert len(text) <= INSTRUCTIONS_LIMIT, len(text)
    for upstream in upstreams:
        assert upstream_identity_block(upstream) in text
    assert memory_habits_block() in text and help_pointer() in text
    # Equal shares: no memory loses its purpose to another.
    for letter in "WPT":
        assert letter * 300 in text, letter


async def test_semantic_routing_keeps_the_memory_rules() -> None:
    """#1091: with semantic tool search on, the client got only the router's
    generic text: no memory, no rules, no about_palaia hint. The router now
    carries the profile's instructions after saying how to reach a tool."""
    vault = VaultMountConfig(key="work", name="work", purpose="Work notes.")
    config = GatewayConfig(
        vaults=[vault],
        profiles=[ProfileConfig(path="default", vaults=["work"], semantic_routing=True)],
    )
    server = build_gateway(config, {"work": FakeVaultService()}).profile_servers["default"]
    async with Client(server) as client:
        init = client.initialize_result
        tools = {t.name for t in await client.list_tools()}
    assert init is not None
    text = init.instructions or ""
    assert tools >= {"find_tool", "invoke_tool"}
    assert text.startswith("IDENTITY: this is a tool router")
    assert "find it with find_tool" in text
    for part in (
        "IDENTITY: this is the 'work' memory vault. Work notes.",
        memory_habits_block(),
        help_pointer(),
        "MIGRATION:",
    ):
        assert part in text, part
    assert len(text) <= INSTRUCTIONS_LIMIT, len(text)
