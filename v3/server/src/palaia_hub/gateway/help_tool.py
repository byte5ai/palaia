"""``about_palaia`` — what palaia can do, from its own documentation.

Issue #746: a connected agent had no source to answer "what can palaia do
with Telegram?". The server instructions and tool descriptions say how to
use a memory, ``memory_status`` and ``hub_status`` report state, and the
public docs site was unknown to the agent. So every memory profile carries
one un-namespaced, read-only tool:

- without ``topic``: an overview, one line per page of palaia's docs (its
  title and the one-sentence description the docs site shows under it),
  each with the topic name that opens it;
- with ``topic``: that page, as the docs site renders it from, plus its
  address on the docs site.

The pages are ``v3/site/docs/src/content/docs``, the docs site's own source,
packaged into the hub (``pyproject.toml``'s ``force-include``; the image's
build stage copies them next to the server), so the answer always matches
the version that is running, never a newer or older site. A checkout (tests,
``uv run``) reads the same files from the repository.

MASTERPLAN §4 rule 8 (MCP App?): no. The answer is text the model reads to
explain something to the person; there is nothing to pick or explore that a
page would add.

Like ``memory_status``, it is one module-level function registered on every
profile (issue #850: no tool closure per profile build), and the curator's
profile never shows it.
"""

from __future__ import annotations

import re
from dataclasses import dataclass
from functools import cache
from pathlib import Path
from typing import Annotated

import yaml
from fastmcp import FastMCP
from fastmcp.tools.base import ToolResult
from mcp.types import ToolAnnotations
from pydantic import BaseModel, ConfigDict, Field

from .. import __version__

TOOL_NAME = "about_palaia"

#: Where the docs site serves a page: ``site`` + ``base`` of
#: ``v3/site/docs/astro.config.mjs``, then the page's path.
DOCS_SITE = "https://palaia.byte5.ai/docs/"

#: The packaged copy (a built hub) and the repository's own (a checkout).
_PACKAGED_DOCS = Path(__file__).resolve().parent.parent / "help_docs"
_SOURCE_DOCS = Path(__file__).resolve().parents[4] / "site" / "docs" / "src" / "content" / "docs"

_FRONTMATTER_RE = re.compile(r"\A---\n(?P<yaml>.*?)\n---\n(?P<body>.*)\Z", re.DOTALL)


def docs_root() -> Path | None:
    """The folder palaia's docs pages are read from, ``None`` if neither the
    packaged copy nor the repository's is there."""
    for root in (_PACKAGED_DOCS, _SOURCE_DOCS):
        if root.is_dir():
            return root
    return None


@dataclass(frozen=True)
class _Page:
    topic: str
    title: str
    description: str
    body: str


def _topic(relative: Path) -> str:
    """A page's topic is its path on the docs site: ``telegram``,
    ``connect/clients/codex``; a folder's index page is the folder's name,
    and the site's front page is ``start``."""
    parts = list(relative.with_suffix("").parts)
    if parts[-1] == "index":
        parts.pop()
    return "/".join(parts) or "start"


def _url(topic: str) -> str:
    return DOCS_SITE if topic == "start" else f"{DOCS_SITE}{topic}/"


@cache
def _pages(root: Path) -> tuple[_Page, ...]:
    pages: list[_Page] = []
    for path in sorted(root.rglob("*.md")):
        match = _FRONTMATTER_RE.match(path.read_text(encoding="utf-8"))
        if match is None:
            continue
        meta = yaml.safe_load(match["yaml"]) or {}
        title = str(meta.get("title") or "").strip()
        if not title:
            continue
        pages.append(
            _Page(
                topic=_topic(path.relative_to(root)),
                title=title,
                description=" ".join(str(meta.get("description") or "").split()),
                body=match["body"].strip(),
            )
        )
    # The front page first, then the rest by topic.
    return tuple(sorted(pages, key=lambda page: (page.topic != "start", page.topic)))


class HelpTopic(BaseModel):
    """One page of palaia's docs."""

    model_config = ConfigDict(extra="forbid")

    topic: str
    title: str
    description: str
    url: str


class HelpResult(BaseModel):
    """What one ``about_palaia`` call answers."""

    model_config = ConfigDict(extra="forbid")

    hub_version: str
    #: The page asked for; ``None`` for the overview or a name no page has.
    topic: str | None
    #: The overview's pages, or the one page asked for.
    topics: list[HelpTopic]
    #: The whole page, as the docs site's source has it.
    page: str | None = None


def _entry(page: _Page) -> HelpTopic:
    return HelpTopic(
        topic=page.topic, title=page.title, description=page.description, url=_url(page.topic)
    )


def _normalise(topic: str) -> str:
    name = topic.strip().lower()
    for prefix in (DOCS_SITE, "/docs/"):
        name = name.removeprefix(prefix)
    return name.strip("/").removesuffix(".md").removesuffix("/index") or "start"


def _overview_text(entries: list[HelpTopic], lead: str) -> str:
    lines = [
        lead,
        f"Call {TOOL_NAME} with a topic for its whole page. Explain it to the person "
        "in their language and plain words.",
        "",
    ]
    lines += [f"- {e.topic}: {e.title} — {e.description}" for e in entries]
    return "\n".join(lines)


def help_answer(topic: str | None = None) -> HelpResult:
    """The overview, or the page ``topic`` names (see the module docstring)."""
    root = docs_root()
    if root is None:
        return HelpResult(hub_version=__version__, topic=None, topics=[])
    pages = _pages(root)
    if topic is not None and topic.strip():
        wanted = _normalise(topic)
        for page in pages:
            if page.topic == wanted:
                return HelpResult(
                    hub_version=__version__, topic=page.topic, topics=[_entry(page)], page=page.body
                )
    return HelpResult(hub_version=__version__, topic=None, topics=[_entry(p) for p in pages])


def _text(result: HelpResult, asked: str | None) -> str:
    if not result.topics:
        return (
            f"palaia {result.hub_version} carries no copy of its docs here. They are at {DOCS_SITE}"
        )
    if result.page is not None:
        entry = result.topics[0]
        return (
            f"# {entry.title}\n\n{result.page}\n\n"
            f"(palaia {result.hub_version}'s docs page {entry.topic!r}, also at {entry.url})"
        )
    if asked is not None and asked.strip():
        lead = f"No docs page is called {asked.strip()!r}. These are palaia's pages:"
    else:
        lead = f"What palaia {result.hub_version} can do, one line per page of its docs:"
    return _overview_text(result.topics, lead)


def register_about_palaia(server: FastMCP) -> None:
    """Add ``about_palaia`` to one profile's server."""
    server.tool(
        name=TOOL_NAME,
        description=(
            "Explain what palaia can do and how one of its features works, from "
            "palaia's own docs for the running version. Without a topic: one line "
            "per docs page with its topic name. With a topic (e.g. telegram, "
            "automations, marketplace): that whole page. Use it when the user asks "
            "what palaia can do or how to use part of it."
        ),
        annotations=ToolAnnotations(readOnlyHint=True, idempotentHint=True),
    )(about_palaia)


async def about_palaia(
    topic: Annotated[
        str | None,
        Field(description="A docs page's topic from the overview; leave it out for the overview."),
    ] = None,
) -> ToolResult:
    result = help_answer(topic)
    return ToolResult(content=_text(result, topic), structured_content=result.model_dump())


__all__ = [
    "DOCS_SITE",
    "TOOL_NAME",
    "HelpResult",
    "HelpTopic",
    "docs_root",
    "help_answer",
    "register_about_palaia",
]
