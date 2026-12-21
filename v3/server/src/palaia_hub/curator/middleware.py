"""The curator-scope middleware: policy enforcement at the gateway (SPEC-206).

One fastmcp :class:`~fastmcp.server.middleware.Middleware`, attached to the
curator profile's own :class:`~fastmcp.FastMCP` server (see
:mod:`palaia_hub.curator.profile`), doing two things and nothing else:

1. **Narrows the tool surface.** ``tools/list`` on a curator profile returns
   only the actions in :data:`~palaia_hub.curator.policy.CURATOR_TOOL_ACTIONS`,
   and a ``tools/call`` for anything else is refused — even though the vault
   tool server mounted underneath is the very same object the ordinary
   profile mounts. Sharing that object is what keeps one definition of each
   tool; the profile's own middleware is what makes the *profile* narrower.
2. **Applies the per-call guards** of :func:`~palaia_hub.curator.policy.
   rejection_for` — replacing operations, overwrite semantics, ``inbox/``
   writes, ``review/`` edits, and writes with no capture provenance.

A refusal comes back as ``ToolResult(is_error=True)``, the same shape the
memory tools already use for a missing scope (SPEC-108) — an MCP-level tool
error the model reads and reacts to, not a transport failure. The SPEC's own
prompt tells the session as much: "a rejected call is information, not an
obstacle".
"""

from __future__ import annotations

import logging
from collections.abc import Mapping, Sequence

import mcp.types as mt
from fastmcp.server.middleware import CallNext, Middleware, MiddlewareContext
from fastmcp.tools.base import Tool, ToolResult

from .policy import CURATOR_TOOL_ACTIONS, ActiveCaptures, MutationTarget, rejection_for
from .targets import MutationTargets

logger = logging.getLogger("palaia_hub.curator.middleware")

#: The curator actions that change a note, judged against their resolved target.
_MUTATING_ACTIONS: frozenset[str] = frozenset({"write", "edit"})


class CuratorScopeMiddleware(Middleware):
    """Enforces the curator's tool surface and write guards on one profile.

    Args:
        tool_actions: ``{tool name as the client sees it: base action}`` for
            every tool this profile exposes — built by
            :func:`palaia_hub.curator.profile.curator_tool_actions` from the
            profile's vault namespaces, so a renamed tool
            (``tool_renames``) is still mapped to the action it really is.
            A tool name absent from this mapping is refused: an unmapped
            name is one this middleware cannot classify, and the policy is
            fail-closed.
        active_captures: the in-process capture binding
            (:class:`~palaia_hub.curator.policy.ActiveCaptures`) the runner
            registers each session against. Omitted, provenance checking is
            shape-only — see that class's docstring.
        tool_vaults: ``{tool name: vault key}`` for the same tools.
        targets: ``{vault key: resolver}`` — how each vault resolves the
            note a write or edit names (issue #603). A write or edit on a
            vault without one is refused: the guard cannot tell where it
            would land, and the policy is fail-closed.
    """

    def __init__(
        self,
        tool_actions: Mapping[str, str],
        *,
        active_captures: ActiveCaptures | None = None,
        tool_vaults: Mapping[str, str] | None = None,
        targets: Mapping[str, MutationTargets] | None = None,
    ) -> None:
        self._tool_actions = dict(tool_actions)
        self._active_captures = active_captures or ActiveCaptures()
        self._tool_vaults = dict(tool_vaults or {})
        self._targets = dict(targets or {})

    @property
    def active_captures(self) -> ActiveCaptures:
        return self._active_captures

    def add_tool_actions(self, tool_actions: Mapping[str, str]) -> None:
        """Merge more ``{tool name: base action}`` entries in, live.

        SPEC-301 deliverable #4: a vault created at runtime joins the
        curator profile without a restart, and this profile is rebuilt
        (a new :class:`~fastmcp.FastMCP` server) each time — but this
        *middleware instance* is the same object every rebuild reuses (see
        :mod:`palaia_hub.curator.profile`'s docstring), so mutating its map
        here is what makes the new vault's tools recognized without also
        having to re-attach a fresh middleware instance anywhere. Never
        removes an entry: when an ephemeral vault is closed at runtime
        (issue #168) its tools leave the profile, and a leftover map entry
        for a tool that no longer exists grants nothing.
        """
        self._tool_actions.update(tool_actions)

    def add_vault(self, key: str, tool_vaults: Mapping[str, str], targets: MutationTargets) -> None:
        """Make a runtime vault's writes and edits resolvable, live.

        The counterpart of :meth:`add_tool_actions` for the target guard:
        without it, a vault created at runtime could be read but its
        writes and edits would be refused (fail-closed).
        """
        self._tool_vaults.update(tool_vaults)
        self._targets[key] = targets

    def action_for(self, tool_name: str) -> str | None:
        """The base action ``tool_name`` maps to, or ``None`` if unknown here."""
        return self._tool_actions.get(tool_name)

    def allowed_tool_names(self) -> frozenset[str]:
        return frozenset(
            name for name, action in self._tool_actions.items() if action in CURATOR_TOOL_ACTIONS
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
        arguments = context.message.arguments or {}
        action = self.action_for(name)
        if action is None:
            return _refusal(
                f"rejected: {name!r} is not a tool the curator's tool set serves. "
                f"The curator's surface is {', '.join(CURATOR_TOOL_ACTIONS)}, "
                "on this vault's own tools only."
            )
        target: MutationTarget | None = None
        resolved_arguments: dict[str, object] | None = None
        if action in _MUTATING_ACTIONS:
            resolver = self._targets.get(self._tool_vaults.get(name, ""))
            if resolver is None:
                return _refusal(
                    f"rejected: the curator's tool set cannot tell which note {name!r} "
                    "would change, so it refuses the change rather than guess. Read "
                    "and search still work; the hub needs a restart to curate this "
                    "vault."
                )
            resolved = await resolver.resolve(action, arguments)
            target, resolved_arguments = resolved.target, resolved.arguments
        message = rejection_for(
            action, arguments, expected_captures=self._active_captures.current(), target=target
        )
        if message is not None:
            logger.info("curator guard refused %s (%s)", name, message.split(".", 1)[0])
            return _refusal(message)
        if resolved_arguments is not None:
            # The call goes on addressed by the note that was checked, so no
            # other resolution of the same words can change a different note.
            context = context.copy(
                message=context.message.model_copy(update={"arguments": resolved_arguments})
            )
        return await call_next(context)


def _refusal(message: str) -> ToolResult:
    return ToolResult(content=message, is_error=True)


__all__ = ["CuratorScopeMiddleware"]
