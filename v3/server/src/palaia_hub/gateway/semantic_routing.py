"""Semantic tool routing (SPEC-305 deliverable #4, MASTERPLAN §5.2): a
profile can expose ``find_tool``/``invoke_tool`` instead of its full tool
surface, for a tool collection too large for a client's own picker.

Off by default (:class:`~.config.ProfileConfig.semantic_routing`), and
marked experimental everywhere the dashboard shows it — this is a real
change in what a connecting client sees, never a hub-wide default.

:func:`build_semantic_routing_server` is handed the profile's already-fully
-built ``FastMCP`` instance (every vault mounted, every rename applied,
every ``hidden_tools`` entry disabled — see ``gateway/build.py``) and wraps
it: the returned server is what actually gets served under the profile's
path; the server it wraps is never itself exposed over ASGI, so "the full
surface is absent" (SPEC-305's acceptance criterion) holds — a client sees
exactly two tools, backed by the profile's *real* tool list rather than a
second, hand-maintained copy of it.

The matching in :func:`find_tool` is a plain keyword-overlap score, not an
embedding search — good enough to point at the right tool by name/
description overlap, and it needs no extra dependency, network call, or
index to keep in sync with the profile's actual tools (which can change at
runtime, see ``gateway/dynamic.py``). A future SPEC can swap the scoring
function for something smarter without touching the two tools' contract.
"""

from __future__ import annotations

from typing import Annotated, Any

from fastmcp import FastMCP
from fastmcp.exceptions import NotFoundError, ToolError, ValidationError
from fastmcp.server.dependencies import get_server
from fastmcp.tools.base import Tool, ToolResult
from pydantic import Field

from .config import ProfileConfig

DEFAULT_FIND_LIMIT = 5


def _score(query: str, tool: Tool) -> int:
    """Plain keyword overlap between ``query`` and a tool's name/description.

    Every query word contributes once per occurrence in the haystack; a
    query that appears verbatim in the tool's name is boosted heavily, so
    an exact/near-exact name match (the common case: a client that already
    half-remembers the tool it wants) always sorts first.
    """
    words = [w for w in query.lower().split() if w]
    if not words:
        return 0
    haystack = f"{tool.name} {tool.description or ''}".lower()
    score = sum(haystack.count(word) for word in words)
    if query.strip().lower() in tool.name.lower():
        score += 10
    return score


class SemanticRouter(FastMCP):
    """The router a semantic-routing profile serves; holds the profile's full server.

    Issue #850: ``find_tool`` and ``invoke_tool`` are module-level functions
    that find the full server through the router they run on. Closures over
    the full server, built anew on every profile rebuild, landed in FastMCP's
    per-function caches and kept every earlier generation of the profile
    alive with them.
    """

    def __init__(self, full_server: FastMCP, **kwargs: Any) -> None:
        super().__init__(**kwargs)
        self.full_server = full_server


def _full_server() -> FastMCP:
    router = get_server()
    if not isinstance(router, SemanticRouter):
        raise RuntimeError("find_tool and invoke_tool run only on a semantic-routing router")
    return router.full_server


def build_semantic_routing_server(profile: ProfileConfig, full_server: FastMCP) -> FastMCP:
    """The ``find_tool``/``invoke_tool`` router served in place of ``full_server``.

    Args:
        profile: the profile this router is built for (only its ``path``
            is used, for naming/instructions).
        full_server: the profile's fully-built ``FastMCP`` instance — every
            vault/stash tool it would otherwise expose directly. Kept
            alive by the router; never mounted or served on its own.

    The router carries ``full_server``'s own ``auth`` (issue #315): it is
    the surface actually served, so the profile's token verifier has to sit
    on *it* or the profile silently goes unauthenticated the moment
    ``semantic_routing`` is switched on. Middleware is deliberately not
    copied — ``full_server.call_tool`` (what ``invoke_tool`` delegates to)
    already runs the profile's middleware chain, so copying it onto the
    router would apply every policy twice per call.
    """
    router = SemanticRouter(
        full_server,
        name=f"palaia-gateway-{profile.path}-router",
        auth=full_server.auth,
        instructions=(
            "IDENTITY: this is a tool router, not a memory vault directly. "
            "It stands in for a large tool collection: call find_tool with "
            "what you are trying to do, in your own words, to see which "
            "real tools match; then call invoke_tool with the exact name "
            "one of those matches returned, and its arguments, to run it. "
            "The full tool surface is intentionally not listed here."
        ),
    )
    router.tool(
        name="find_tool",
        description=(
            "Search this profile's real tools by plain-language description of what "
            "you want to do. Returns the closest matches — each with its exact name "
            "and input schema, ready to pass to invoke_tool."
        ),
    )(find_tool)
    router.tool(
        name="invoke_tool",
        description=(
            "Call one of this profile's real tools, by the exact name find_tool "
            "returned, with that tool's arguments. An unknown name or invalid "
            "arguments come back as an error result."
        ),
    )(invoke_tool)
    return router


async def find_tool(
    query: Annotated[str, Field(description="What you want to do, in plain language.")],
    limit: Annotated[int, Field(description="Maximum matches to return.")] = DEFAULT_FIND_LIMIT,
) -> ToolResult:
    tools = await _full_server().list_tools()
    ranked = sorted(tools, key=lambda t: _score(query, t), reverse=True)
    matches = [t for t in ranked if _score(query, t) > 0][: max(1, limit)]
    payload = [
        {
            "name": t.name,
            "description": t.description,
            "input_schema": t.parameters,
        }
        for t in matches
    ]
    if not payload:
        text = f"No tool matched {query!r}. This profile exposes {len(tools)} tool(s) in total."
    else:
        text = "\n".join(f"- {m['name']}: {m['description']}" for m in payload)
    return ToolResult(content=text, structured_content={"matches": payload})


async def invoke_tool(
    name: Annotated[str, Field(description="Exact tool name as returned by find_tool.")],
    arguments: Annotated[
        dict[str, Any] | None,
        Field(
            description=("Arguments matching the input_schema find_tool returned; omit for none.")
        ),
    ] = None,
) -> ToolResult:
    # Every way the wrapped call can be refused comes back as an error
    # result from this tool itself: an unknown or hidden name
    # (NotFoundError), arguments that do not match the real tool's schema
    # (ValidationError — re-raised by `call_tool`, and otherwise logged
    # by the router as an invalid call to `invoke_tool`), or the real
    # tool's own ToolError.
    try:
        return await _full_server().call_tool(name, arguments or {})
    except (ToolError, NotFoundError, ValidationError) as exc:
        return ToolResult(content=str(exc), is_error=True)


__all__ = ["SemanticRouter", "build_semantic_routing_server"]
