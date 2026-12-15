"""The consolidation profile: read-only tools for the judging session.

SPEC-702 step 2: the model "gets one group, read-only MCP tools (search,
read, list, build_context) on a dedicated consolidation profile … It holds
no write tool". The profile is an ordinary gateway profile over the same
vaults (like the curator's, SPEC-206), with this middleware attached: it
lists only those four actions and refuses every other call, so a session
on it cannot change a note however it is prompted. Its session token
carries read scopes only, which the memory tools enforce as well.
"""

from __future__ import annotations

import logging
from collections.abc import Mapping, Sequence

import mcp.types as mt
from fastmcp.server.middleware import CallNext, Middleware, MiddlewareContext
from fastmcp.tools.base import Tool, ToolResult

from ..gateway.config import CONSOLIDATION_PROFILE_PATH, ProfileConfig

logger = logging.getLogger("palaia_hub.consolidation.profile")

#: The only actions a consolidation session may see or call.
CONSOLIDATION_TOOL_ACTIONS: tuple[str, ...] = ("search", "read", "list", "build_context")


def consolidation_profile(vault_keys: Sequence[str]) -> ProfileConfig:
    """The consolidation profile over ``vault_keys``."""
    return ProfileConfig(path=CONSOLIDATION_PROFILE_PATH, vaults=list(vault_keys))


class ReadOnlyProfileMiddleware(Middleware):
    """Narrows a profile to :data:`CONSOLIDATION_TOOL_ACTIONS`.

    Args:
        tool_actions: ``{tool name as a client sees it: base action}`` for
            the profile's vault tools (renames honoured). A name not in it
            is refused: the policy is fail-closed.
    """

    def __init__(self, tool_actions: Mapping[str, str]) -> None:
        self._tool_actions = dict(tool_actions)

    def add_tool_actions(self, tool_actions: Mapping[str, str]) -> None:
        """A vault created at runtime joins the profile (never removes)."""
        self._tool_actions.update(tool_actions)

    def allowed_tool_names(self) -> frozenset[str]:
        return frozenset(
            name
            for name, action in self._tool_actions.items()
            if action in CONSOLIDATION_TOOL_ACTIONS
        )

    async def on_list_tools(
        self,
        context: MiddlewareContext[mt.ListToolsRequest],
        call_next: CallNext[mt.ListToolsRequest, Sequence[Tool]],
    ) -> Sequence[Tool]:
        tools = await call_next(context)
        allowed = self.allowed_tool_names()
        return [tool for tool in tools if tool.name in allowed]

    async def on_call_tool(
        self,
        context: MiddlewareContext[mt.CallToolRequestParams],
        call_next: CallNext[mt.CallToolRequestParams, ToolResult],
    ) -> ToolResult:
        name = context.message.name
        if name not in self.allowed_tool_names():
            logger.info("consolidation profile refused %s", name)
            return ToolResult(
                content=(
                    f"rejected: {name!r} is not available to a consolidation session. It may "
                    f"only use {', '.join(CONSOLIDATION_TOOL_ACTIONS)} and must answer with a "
                    "plan; the hub applies the plan after checking it."
                ),
                is_error=True,
            )
        return await call_next(context)


def allowed_session_tools(tool_actions: Mapping[str, str], *, server_name: str) -> tuple[str, ...]:
    """The ``--allowed-tools`` values for a consolidation session."""
    return tuple(
        sorted(
            f"mcp__{server_name}__{name}"
            for name, action in tool_actions.items()
            if action in CONSOLIDATION_TOOL_ACTIONS
        )
    )


__all__ = [
    "CONSOLIDATION_PROFILE_PATH",
    "CONSOLIDATION_TOOL_ACTIONS",
    "ReadOnlyProfileMiddleware",
    "allowed_session_tools",
    "consolidation_profile",
]
