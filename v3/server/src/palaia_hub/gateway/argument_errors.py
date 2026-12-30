"""A bad tool call answered in one plain sentence (issue #1385).

FastMCP answers arguments a tool cannot take with pydantic's own report: the
internal name of the check, the value that was sent and a link to
errors.pydantic.dev. The calling model needs less and other things: which
argument, what is wrong with it, and which ones the tool has.
:class:`PlainArgumentErrors` gives it that, on every profile and for every
tool the profile serves.
"""

from __future__ import annotations

import mcp.types
from fastmcp.exceptions import ValidationError
from fastmcp.server.middleware import CallNext, Middleware, MiddlewareContext
from fastmcp.tools.base import ToolResult
from pydantic import ValidationError as PydanticValidationError

#: pydantic's names for "you sent something this tool has no argument for".
_UNKNOWN = frozenset({"unexpected_keyword_argument", "extra_forbidden"})
_MISSING = frozenset({"missing", "missing_argument", "missing_keyword_only_argument"})


def argument_error_text(error: PydanticValidationError, accepted: list[str]) -> str:
    """One line per problem, then what the tool accepts."""
    lines: list[str] = []
    for problem in error.errors(include_url=False, include_input=False, include_context=False):
        name = ".".join(str(part) for part in problem["loc"])
        if problem["type"] in _MISSING:
            line = f"The argument {name!r} is missing."
        elif problem["type"] in _UNKNOWN:
            line = f"There is no argument {name!r}."
        else:
            line = f"The argument {name!r} does not fit: {problem['msg']}."
        if line not in lines:
            lines.append(line)
    if accepted:
        lines.append(f"This tool accepts: {', '.join(accepted)}.")
    return "\n".join(lines)


class PlainArgumentErrors(Middleware):
    """Turns an argument-validation failure into a tool error a model can act on."""

    async def on_call_tool(
        self,
        context: MiddlewareContext[mcp.types.CallToolRequestParams],
        call_next: CallNext[mcp.types.CallToolRequestParams, ToolResult],
    ) -> ToolResult:
        try:
            return await call_next(context)
        except ValidationError as exc:
            if not isinstance(exc.__cause__, PydanticValidationError):
                raise
            accepted = await self._accepted(context)
            text = argument_error_text(exc.__cause__, accepted)
            return ToolResult(content=text, is_error=True)

    @staticmethod
    async def _accepted(
        context: MiddlewareContext[mcp.types.CallToolRequestParams],
    ) -> list[str]:
        if context.fastmcp_context is None:
            return []
        tool = await context.fastmcp_context.fastmcp.get_tool(context.message.name)
        return list(tool.parameters.get("properties", {})) if tool is not None else []


__all__ = ["PlainArgumentErrors", "argument_error_text"]
