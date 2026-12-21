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

The matching in :func:`find_tool` is a plain keyword-overlap score (see
:func:`_score`), not an embedding search — good enough to point at the right tool by name/
description overlap, and it needs no extra dependency, network call, or
index to keep in sync with the profile's actual tools (which can change at
runtime, see ``gateway/dynamic.py``). A future SPEC can swap the scoring
function for something smarter without touching the two tools' contract.
"""

from __future__ import annotations

import re
from typing import Annotated, Any

from fastmcp import FastMCP
from fastmcp.exceptions import NotFoundError, ToolError, ValidationError
from fastmcp.server.dependencies import get_server
from fastmcp.tools.base import Tool, ToolResult
from pydantic import Field

from .config import ProfileConfig

DEFAULT_FIND_LIMIT = 5


#: A word: a run of letters and digits in any script (#1092: "über",
#: "搜索笔记"), never an underscore, so a tool name splits into its parts.
_WORD = re.compile(r"[^\W_]+")
#: Scripts written without spaces between words (Chinese, Japanese, Thai,
#: Lao, Tibetan, Myanmar, Khmer): there a run of letters is a phrase, so a
#: query word is found anywhere inside a word of the text, as written.
_UNSPACED = re.compile(
    "[\u0e00-\u0eff\u0f00-\u0fff\u1000-\u109f\u1780-\u17ff\u3040-\u30ff"
    "\u3400-\u4dbf\u4e00-\u9fff\uf900-\ufaff\U00020000-\U0002fa1f]"
)

#: A query word naming a part of the tool's name counts for more than one
#: its description merely mentions.
NAME_WORD_SCORE = 3
DESCRIPTION_WORD_SCORE = 1
#: The query spells out the tool's whole name, with spaces or as written.
FULL_NAME_SCORE = 10
#: Shorter words match only whole words ("to" never finds "tool").
MIN_PREFIX = 4


def _words(text: str) -> list[str]:
    return _WORD.findall(text.casefold())


def _matches(word: str, words: set[str]) -> bool:
    """``word`` is one of ``words``, or the start of one ("setting" finds
    "settings"). In a script without spaces it may stand anywhere inside
    one ("搜索" finds "搜索笔记" and "笔记" finds it too)."""
    if word in words:
        return True
    if _UNSPACED.search(word):
        return any(word in w for w in words)
    return len(word) >= MIN_PREFIX and any(w.startswith(word) for w in words)


def _score(query: str, tool: Tool) -> int:
    """Keyword overlap between ``query`` and a tool's name and description.

    Each distinct query word counts once: more for naming a part of the
    tool's name than for appearing in its description. How often a
    description repeats a word does not count, so a long description that
    mentions "palaia" four times never outranks the tool whose name the
    query spells out (#1071: ``palaia_status`` fell behind
    ``work_memory_import_session_apply`` for "palaia status ..."). A query
    that spells out the whole name (``palaia status``, ``palaia_status``) or
    a part of it as written (``memory_search``) is boosted heavily, so a
    client that half-remembers the tool it wants gets it first.
    """
    query_words = list(dict.fromkeys(_words(query)))
    if not query_words:
        return 0
    name_words = _words(tool.name)
    name_set = set(name_words)
    description_set = set(_words(tool.description or ""))
    score = 0
    for word in query_words:
        if _matches(word, name_set):
            score += NAME_WORD_SCORE
        elif _matches(word, description_set):
            score += DESCRIPTION_WORD_SCORE
    run = len(name_words)
    spelled_out = any(
        query_words[i : i + run] == name_words for i in range(len(query_words) - run + 1)
    )
    # Or the query is a part of the name as written ("memory_search").
    if spelled_out or "_".join(query_words) in "_".join(name_words):
        score += FULL_NAME_SCORE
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


#: What the router says about itself at ``initialize``.
ROUTER_INSTRUCTIONS = (
    "IDENTITY: this is a tool router, not a memory vault directly. "
    "It stands in for a large tool collection: call find_tool with "
    "what you are trying to do, in your own words, to see which "
    "real tools match; then call invoke_tool with the exact name "
    "one of those matches returned, and its arguments, to run it. "
    "The full tool surface is intentionally not listed here."
)

#: Issue #1091: the profile's own instructions follow the router's and name
#: tools (recall, capture, about_palaia, …) that only the search reaches.
ROUTER_NAMED_TOOLS = (
    "Every tool the lines below name is one of those real tools: find it "
    "with find_tool (its name or what it does) and run it with invoke_tool."
)


def build_semantic_routing_server(
    profile: ProfileConfig, full_server: FastMCP, *, instructions: str | None = None
) -> FastMCP:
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

    ``instructions`` replaces the router's own explanation
    (:data:`ROUTER_INSTRUCTIONS`); the profile builder passes that
    explanation followed by the profile's memory rules (issue #1091).
    """
    router = SemanticRouter(
        full_server,
        name=f"palaia-gateway-{profile.path}-router",
        auth=full_server.auth,
        instructions=instructions or ROUTER_INSTRUCTIONS,
    )
    router.tool(
        name="find_tool",
        description=(
            "Search this tool set's real tools by plain-language description of what "
            "you want to do. Returns the closest matches — each with its exact name "
            "and input schema, ready to pass to invoke_tool."
        ),
    )(find_tool)
    router.tool(
        name="invoke_tool",
        description=(
            "Call one of this tool set's real tools, by the exact name find_tool "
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
        text = f"No tool matched {query!r}. This tool set exposes {len(tools)} tool(s) in total."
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


__all__ = [
    "ROUTER_INSTRUCTIONS",
    "ROUTER_NAMED_TOOLS",
    "SemanticRouter",
    "build_semantic_routing_server",
]
