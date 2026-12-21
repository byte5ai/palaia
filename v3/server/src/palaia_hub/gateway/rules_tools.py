"""The agent-facing rules tool and prompt (SPEC-710 "MCP").

``rules_briefing`` returns the session-start briefing for an app and a
project: the pull fallback for an app that got no briefing pushed (no hook,
no file). The prompt ``palaia-rules`` returns the general briefing for an
app that offers prompts to its user. Read-only; writing rules is the admin
family's (``palaia_agent_rule_*``), never this one's.

Built once per hub and mounted into every agent-facing tool set, like the
stash family (issue #850: no closures per build). The owner hides it per
tool set with the tool set's hidden tools.
"""

from __future__ import annotations

from typing import Annotated, Any, Final

from fastmcp import Context, FastMCP
from fastmcp.tools.base import ToolResult
from mcp.types import ToolAnnotations
from pydantic import Field

from ..agent_rules.matching import match_project
from ..agent_rules.models import APP_NAMES, APPS, normalize_remote
from ..agent_rules.render import BRIEFING_TOOL, render_briefing
from ..agent_rules.service import AgentRulesService

PROMPT_NAME: Final = "palaia-rules"

#: ``clientInfo.name`` substrings → app id, checked in order. Best effort:
#: the names apps send are not all documented (SPEC-710 "Research basis");
#: an unknown one gets the rules for every app.
_CLIENT_NAMES: Final[tuple[tuple[str, str], ...]] = (
    ("claude-code", "claude-code-cli"),
    ("codex", "codex"),
    ("gemini", "gemini-cli"),
    ("antigravity", "antigravity"),
    ("claude-ai", "claude-ai"),
    ("claude", "claude-desktop"),
    ("chatgpt", "chatgpt"),
    ("openai", "chatgpt"),
    ("lm-studio", "lm-studio"),
    ("lmstudio", "lm-studio"),
    ("grok", "grok"),
)


def app_from_client_name(name: str | None) -> str:
    """The app id for an MCP ``clientInfo.name``; ``generic`` when unknown."""
    lowered = (name or "").lower().replace(" ", "-")
    for needle, app in _CLIENT_NAMES:
        if needle in lowered:
            return app
    return "generic"


def _client_name(ctx: Context | None) -> str | None:
    try:
        params = ctx.session.client_params if ctx is not None else None
    except Exception:  # noqa: BLE001 - no session (a stateless call): unknown app
        return None
    info = getattr(params, "clientInfo", None)
    name = getattr(info, "name", None)
    return name if isinstance(name, str) else None


def build_rules_server(service: AgentRulesService) -> FastMCP:
    server: FastMCP = FastMCP(name="palaia-rules")

    @server.tool(
        name=BRIEFING_TOOL,
        description=(
            "Get palaia's rules for this session: the instructions the owner set for "
            "agents, for your app and the project you work in. Call it at the start of a "
            "session unless a 'palaia rules' block already reached you, and follow the "
            "rules it returns. Give the project as its id, or the working folder (cwd) "
            "or the git remote, and palaia finds it."
        ),
        annotations=ToolAnnotations(readOnlyHint=True, idempotentHint=True),
    )
    async def rules_briefing(
        project: Annotated[
            str | None, Field(description="The project's id in palaia, if you know it.")
        ] = None,
        cwd: Annotated[str | None, Field(description="Your working folder.")] = None,
        git_remote: Annotated[
            str | None, Field(description="The git remote of the repository you work in.")
        ] = None,
        app: Annotated[
            str | None,
            Field(description=f"Your app: one of {', '.join(APPS)}. Found out when left out."),
        ] = None,
        ctx: Context | None = None,
    ) -> ToolResult:
        doc = service.load()
        chosen_app = app if app in APPS else app_from_client_name(_client_name(ctx))
        project_id: str | None = None
        if project and doc.project(project) is not None:
            project_id = project
        else:
            remotes = [r for r in [normalize_remote(git_remote or "")] if r]
            found = match_project(doc, cwd=cwd, remotes=remotes)
            project_id = found.id if found is not None else None
        rendered = render_briefing(doc, chosen_app, project_id, doc.settings.briefing_max_chars)
        text = rendered.text or (
            "palaia has no rules for this session. Nothing to follow beyond the task."
        )
        payload: dict[str, Any] = {
            "app": chosen_app,
            "app_name": APP_NAMES[chosen_app],
            "project": project_id,
            "rules": len(rendered.rule_ids),
            "left_out": len(rendered.left_out),
            "revision": doc.revision,
        }
        return ToolResult(content=text, structured_content=payload)

    @server.prompt(
        name=PROMPT_NAME,
        title="palaia rules",
        description="The rules palaia's owner set for every agent session.",
    )
    def rules_prompt() -> str:
        doc = service.load()
        rendered = render_briefing(doc, "generic", None, doc.settings.briefing_max_chars)
        return rendered.text or "palaia has no rules for agents yet."

    return server


__all__ = ["PROMPT_NAME", "app_from_client_name", "build_rules_server"]
