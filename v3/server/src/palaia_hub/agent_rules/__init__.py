"""Agent rules (SPEC-710): rules as data, a session-start briefing, and
agent files and hooks kept in sync on the owner's computers."""

from .models import APP_NAMES, APPS, HOOK_APPS, AgentRulesDoc
from .render import BRIEFING_TOOL, render_briefing, render_digest, render_file_block
from .service import STORE_RELATIVE_PATH, AgentRulesError, AgentRulesService

__all__ = [
    "APPS",
    "APP_NAMES",
    "BRIEFING_TOOL",
    "HOOK_APPS",
    "STORE_RELATIVE_PATH",
    "AgentRulesDoc",
    "AgentRulesError",
    "AgentRulesService",
    "render_briefing",
    "render_digest",
    "render_file_block",
]
