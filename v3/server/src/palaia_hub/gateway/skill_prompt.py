"""The usage skill, served on every memory connection (issue #1074).

``palaia-memory`` teaches an agent to look things up before it answers and
to save what it learns; the SPEC-207 runs showed an agent with palaia's
tools and no skill does neither. Until now an agent had it only when its
user installed the file by hand. So every memory profile serves it, with
nothing to install, in the two shapes MCP has for this:

- the prompt ``palaia-memory``: an app that lists MCP prompts offers it to
  the person (Claude Code: ``/mcp__<server>__palaia-memory``), and choosing it
  hands the model the skill's text;
- the resource ``skill://palaia-memory/SKILL.md`` (``text/markdown``): the
  whole file as a skill loader reads it, for an app or agent that reads
  resources.

The text is :mod:`palaia_hub.client_skills`' copy of
``v3/clients/skills/palaia-memory/SKILL.md``, read once per process, so it
always matches the hub that runs. Not on the curator's profile: its session
curates, it never answers a person. A hub built without the skills (which
the image never is) serves neither and says so in its log once.

Like ``memory_status`` and ``about_palaia``, the two are module-level
functions registered on each profile (issue #850: no closure per build).
"""

from __future__ import annotations

import logging
from functools import cache

from fastmcp import FastMCP

from ..client_skills import USAGE_SKILL, ClientSkill, SkillNotFoundError, load_skill

logger = logging.getLogger("palaia_hub.gateway.skill_prompt")

#: Where the usage skill's file is served as an MCP resource.
SKILL_RESOURCE_URI = f"skill://{USAGE_SKILL}/SKILL.md"


@cache
def usage_skill() -> ClientSkill | None:
    """The usage skill this hub ships, ``None`` if it ships none."""
    try:
        return load_skill(USAGE_SKILL)
    except SkillNotFoundError:
        logger.warning(
            "this hub carries no copy of the %s skill; connected apps get no skill prompt",
            USAGE_SKILL,
        )
        return None


def register_usage_skill(server: FastMCP) -> None:
    """Serve the usage skill on one profile's server, as a prompt and a resource."""
    skill = usage_skill()
    if skill is None:
        return
    server.prompt(
        name=USAGE_SKILL,
        title="How to use palaia's memory",
        description=skill.description,
    )(_usage_skill_prompt)
    server.resource(
        SKILL_RESOURCE_URI,
        name=USAGE_SKILL,
        title="palaia-memory skill (SKILL.md)",
        description=skill.description,
        mime_type="text/markdown",
    )(_usage_skill_file)


def _usage_skill_prompt() -> str:
    skill = usage_skill()
    return skill.body if skill is not None else ""


def _usage_skill_file() -> str:
    skill = usage_skill()
    return skill.source if skill is not None else ""


__all__ = ["SKILL_RESOURCE_URI", "register_usage_skill", "usage_skill"]
