"""Each agent's own gateway profile (SPEC-704 "tools").

An agent's tools are a gateway profile (SPEC-301) named
``palaia-agent-<name>``: its memory, and the stash, Telegram, messenger and add-ons
it was given — nothing else, and never the admin tools (Safety 1;
:func:`palaia_hub.gateway.build._build_profile_server` refuses to mount
them on such a path). The agent service keeps these profiles in step with
``agents.yaml``; they are never written to ``config.yaml``.

A run's token carries exactly :func:`agent_scopes`: the profile's own
scopes (:func:`palaia_hub.gateway.config.profile_scopes`), which never
include ``hub:admin``.
"""

from __future__ import annotations

from ..auth.scopes import HUB_ADMIN_SCOPE
from ..gateway.config import AGENT_PROFILE_PREFIX, ProfileConfig, profile_scopes
from .models import AgentDefinition


def agent_profile_path(name: str) -> str:
    return f"{AGENT_PROFILE_PREFIX}{name}"


def agent_name_for(profile: str) -> str | None:
    """The agent a profile path would belong to, by its name, or ``None``.

    Only a name: whether an agent owns the profile is what the agent service
    mounted (a person's own profile may carry the prefix too)."""
    return (
        profile[len(AGENT_PROFILE_PREFIX) :] if profile.startswith(AGENT_PROFILE_PREFIX) else None
    )


def agent_profile_config(agent: AgentDefinition) -> ProfileConfig:
    tools = agent.tools
    return ProfileConfig(
        path=agent_profile_path(agent.name),
        label=f"Agent {agent.name}",
        vaults=[tools.memory] if tools.memory else [],
        stash=tools.stash,
        telegram=tools.telegram,
        messenger=tools.messenger,
        upstreams=list(tools.addons),
    )


def agent_scopes(agent: AgentDefinition) -> list[str]:
    """The scopes of a run's token. Never ``hub:admin``."""
    scopes = [s for s in profile_scopes(agent_profile_config(agent)) if s != HUB_ADMIN_SCOPE]
    return scopes


__all__ = ["agent_name_for", "agent_profile_config", "agent_profile_path", "agent_scopes"]
