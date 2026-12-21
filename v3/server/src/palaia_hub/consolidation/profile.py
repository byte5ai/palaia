"""The consolidation profile: read-only tools for the judging session.

SPEC-702 step 2: the model "gets one group, read-only MCP tools (search,
read, list, build_context) on a dedicated consolidation profile … It holds
no write tool". The profile is an ordinary gateway profile over the same
vaults (like the curator's, SPEC-206), with this middleware attached: it
lists only those four actions and refuses every other call, so a session
on it cannot change a note however it is prompted.

It is also a door for one run at a time, never for a client. A run judges
notes of one memory, and its short-lived token carries the read scope of
that memory only (:mod:`palaia_hub.consolidation.wiring`). The middleware
reads that token from the request itself and serves only the tools of the
memories it may read, so a session cannot carry another memory's notes
into its plan. A request without a live run token issued for this profile
sees no tool and gets an error for every call: no token, a client's
persisted token, a revoked or expired run token, another profile's token.
That holds whether the hub checks MCP tokens or not, and with no token
store bound the profile serves nothing at all.

The guard covers every MCP request, not only the tool calls (issue #1095):
without a live run token ``initialize`` itself is refused, and so is every
later request. The hub's entry for the profile already turns such a request
away with a 401 (:func:`palaia_hub.oauth.verifier.build_run_token_auth`);
this is the same check inside MCP, for a profile mounted without it. And a
run sees nothing of the other memories the profile mounts: it lists no
resource, resource template or prompt (the memories' guides name them and
their purposes) and may read or get none, and the profile's server
instructions name no memory (:mod:`palaia_hub.gateway.build`). The run's
prompt says which memory it consolidates.
"""

from __future__ import annotations

import logging
from collections.abc import Collection, Mapping, Sequence
from typing import Any

import mcp.types as mt
from fastmcp.prompts.base import Prompt, PromptResult
from fastmcp.resources.base import Resource, ResourceResult
from fastmcp.resources.template import ResourceTemplate
from fastmcp.server.dependencies import get_http_request
from fastmcp.server.middleware import CallNext, Middleware, MiddlewareContext
from fastmcp.tools.base import Tool, ToolResult
from mcp import McpError

from ..auth.scopes import vault_scope
from ..auth.store import TokenStore
from ..gateway.config import CONSOLIDATION_PROFILE_PATH, ProfileConfig

logger = logging.getLogger("palaia_hub.consolidation.profile")

#: The only actions a consolidation session may see or call.
CONSOLIDATION_TOOL_ACTIONS: tuple[str, ...] = ("search", "read", "list", "build_context")

#: What a request without a live run token gets for a call.
NO_RUN_TOKEN = (
    "rejected: this tool set serves only a consolidation run of this hub, with the "
    "short-lived token the hub issued for that run."
)


#: What a consolidation session gets for a resource or a prompt.
NOT_SERVED = (
    "rejected: a consolidation session gets no resources or prompts. It may only "
    f"use {', '.join(CONSOLIDATION_TOOL_ACTIONS)} on the memory it consolidates."
)


def _refusal(message: str) -> McpError:
    return McpError(mt.ErrorData(code=mt.INVALID_REQUEST, message=message))


def consolidation_profile(vault_keys: Sequence[str]) -> ProfileConfig:
    """The consolidation profile over ``vault_keys``."""
    return ProfileConfig(path=CONSOLIDATION_PROFILE_PATH, vaults=list(vault_keys))


def bearer_token() -> str | None:
    """The bearer token of the current MCP request, if it carries one."""
    try:
        request = get_http_request()
    except RuntimeError:
        return None
    scheme, _, value = request.headers.get("authorization", "").partition(" ")
    if scheme.lower() != "bearer" or not value.strip():
        return None
    return value.strip()


class ReadOnlyProfileMiddleware(Middleware):
    """Narrows a profile to :data:`CONSOLIDATION_TOOL_ACTIONS` for one run.

    Args:
        tool_actions: ``{tool name as a client sees it: base action}`` for
            the profile's vault tools (renames honoured). A name not in it
            is refused: the policy is fail-closed.
        tool_vaults: ``{tool name: vault key}`` for the same names; a tool
            is served only while the run token reads its vault.
        token_store: where run tokens are minted. ``None`` (not bound)
            serves nothing.
        profile: the profile a run token has to be issued for.
    """

    def __init__(
        self,
        tool_actions: Mapping[str, str],
        tool_vaults: Mapping[str, str],
        *,
        token_store: TokenStore | None = None,
        profile: str = CONSOLIDATION_PROFILE_PATH,
    ) -> None:
        self._tool_actions = dict(tool_actions)
        self._tool_vaults = dict(tool_vaults)
        self._token_store = token_store
        self._profile = profile

    def add_tool_actions(
        self, tool_actions: Mapping[str, str], tool_vaults: Mapping[str, str]
    ) -> None:
        """A vault created at runtime joins the profile (never removes)."""
        self._tool_actions.update(tool_actions)
        self._tool_vaults.update(tool_vaults)

    def allowed_tool_names(self, scopes: Collection[str]) -> frozenset[str]:
        """The read-only tools of the vaults ``scopes`` may read."""
        return frozenset(
            name
            for name, action in self._tool_actions.items()
            if action in CONSOLIDATION_TOOL_ACTIONS
            and name in self._tool_vaults
            and vault_scope(self._tool_vaults[name], "read") in scopes
        )

    def _run_scopes(self) -> list[str] | None:
        """The scopes of the live run token on this request, else ``None``."""
        if self._token_store is None:
            return None
        token = bearer_token()
        if token is None:
            return None
        record = self._token_store.verify_ephemeral(token)
        if record is None or record.profile != self._profile:
            return None
        return list(record.scopes)

    async def on_request(
        self,
        context: MiddlewareContext[mt.Request[Any, Any]],
        call_next: CallNext[mt.Request[Any, Any], Any],
    ) -> Any:
        # Every request, `initialize` first (issue #1095): a session without
        # a live run token gets nothing from this profile, not even its
        # server instructions.
        if self._run_scopes() is None:
            logger.warning("consolidation tool set refused %s: no live run token", context.method)
            raise _refusal(NO_RUN_TOKEN)
        return await call_next(context)

    async def on_list_resources(
        self,
        context: MiddlewareContext[mt.ListResourcesRequest],
        call_next: CallNext[mt.ListResourcesRequest, Sequence[Resource]],
    ) -> Sequence[Resource]:
        return []

    async def on_list_resource_templates(
        self,
        context: MiddlewareContext[mt.ListResourceTemplatesRequest],
        call_next: CallNext[mt.ListResourceTemplatesRequest, Sequence[ResourceTemplate]],
    ) -> Sequence[ResourceTemplate]:
        return []

    async def on_read_resource(
        self,
        context: MiddlewareContext[mt.ReadResourceRequestParams],
        call_next: CallNext[mt.ReadResourceRequestParams, ResourceResult],
    ) -> ResourceResult:
        logger.info("consolidation tool set refused resource %s", context.message.uri)
        raise _refusal(NOT_SERVED)

    async def on_list_prompts(
        self,
        context: MiddlewareContext[mt.ListPromptsRequest],
        call_next: CallNext[mt.ListPromptsRequest, Sequence[Prompt]],
    ) -> Sequence[Prompt]:
        return []

    async def on_get_prompt(
        self,
        context: MiddlewareContext[mt.GetPromptRequestParams],
        call_next: CallNext[mt.GetPromptRequestParams, PromptResult],
    ) -> PromptResult:
        logger.info("consolidation tool set refused prompt %s", context.message.name)
        raise _refusal(NOT_SERVED)

    async def on_list_tools(
        self,
        context: MiddlewareContext[mt.ListToolsRequest],
        call_next: CallNext[mt.ListToolsRequest, Sequence[Tool]],
    ) -> Sequence[Tool]:
        scopes = self._run_scopes()
        if scopes is None:
            return []
        tools = await call_next(context)
        allowed = self.allowed_tool_names(scopes)
        return [tool for tool in tools if tool.name in allowed]

    async def on_call_tool(
        self,
        context: MiddlewareContext[mt.CallToolRequestParams],
        call_next: CallNext[mt.CallToolRequestParams, ToolResult],
    ) -> ToolResult:
        name = context.message.name
        scopes = self._run_scopes()
        if scopes is None:
            logger.warning("consolidation tool set refused %s: no live run token", name)
            return ToolResult(content=NO_RUN_TOKEN, is_error=True)
        if name not in self.allowed_tool_names(scopes):
            logger.info("consolidation tool set refused %s", name)
            return ToolResult(
                content=(
                    f"rejected: {name!r} is not available to this consolidation session. "
                    f"It may only use {', '.join(CONSOLIDATION_TOOL_ACTIONS)} on the memory "
                    "it consolidates and must answer with a plan; the hub applies the plan "
                    "after checking it."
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
    "NOT_SERVED",
    "NO_RUN_TOKEN",
    "ReadOnlyProfileMiddleware",
    "bearer_token",
    "allowed_session_tools",
    "consolidation_profile",
]
