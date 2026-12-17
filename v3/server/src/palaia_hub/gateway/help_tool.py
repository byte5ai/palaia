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

Both in the language the agent asks for (``language``): the docs site has
every page in each of the dashboard's languages (``palaia_hub.i18n``), under
a folder per language (``de/telegram.md``, served at ``/docs/de/telegram/``).
A page with no translation (yet) answers in English, and so does a language
palaia does not speak. The hub keeps no language of its own and an MCP client
sends none, so the agent passes the person's.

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
from ..i18n import DEFAULT_LOCALE, LOCALES, Locale

TOOL_NAME = "about_palaia"

#: Where the docs site serves a page: ``site`` + ``base`` of
#: ``v3/site/docs/astro.config.mjs``, then the page's path.
DOCS_SITE = "https://palaia.byte5.ai/docs/"

#: The packaged copy (a built hub) and the repository's own (a checkout).
_PACKAGED_DOCS = Path(__file__).resolve().parent.parent / "help_docs"
_SOURCE_DOCS = Path(__file__).resolve().parents[4] / "site" / "docs" / "src" / "content" / "docs"

_FRONTMATTER_RE = re.compile(r"\A---\n(?P<yaml>.*?)\n---\n(?P<body>.*)\Z", re.DOTALL)

#: A translated heading keeps the English one's anchor as ``{#…}``
#: (``v3/site/docs/scripts/lib/markdown-plugins.mjs``); the site takes it off
#: the visible text, and so does the answer.
_HEADING_ANCHOR_RE = re.compile(r"^(#{1,6} .*?)[ \t]*\{#[a-z0-9][a-z0-9-]*\}[ \t]*$", re.MULTILINE)

#: The folders of the translated pages, one per language but English.
_LANGUAGE_DIRS = frozenset(LOCALES) - {DEFAULT_LOCALE}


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
    language: Locale


def _topic(relative: Path) -> str:
    """A page's topic is its path on the docs site: ``telegram``,
    ``connect/clients/codex``; a folder's index page is the folder's name,
    and the site's front page is ``start``."""
    parts = list(relative.with_suffix("").parts)
    if parts[-1] == "index":
        parts.pop()
    return "/".join(parts) or "start"


def _url(topic: str, language: Locale = DEFAULT_LOCALE) -> str:
    base = DOCS_SITE if language == DEFAULT_LOCALE else f"{DOCS_SITE}{language}/"
    return base if topic == "start" else f"{base}{topic}/"


def _read_page(path: Path, topic: str, language: Locale) -> _Page | None:
    match = _FRONTMATTER_RE.match(path.read_text(encoding="utf-8"))
    if match is None:
        return None
    meta = yaml.safe_load(match["yaml"]) or {}
    title = str(meta.get("title") or "").strip()
    if not title:
        return None
    return _Page(
        topic=topic,
        title=title,
        description=" ".join(str(meta.get("description") or "").split()),
        body=_HEADING_ANCHOR_RE.sub(r"\1", match["body"].strip()),
        language=language,
    )


@cache
def _pages(root: Path, language: Locale = DEFAULT_LOCALE) -> tuple[_Page, ...]:
    """Every English page's topic, each in ``language`` where the docs have
    it translated and in English where not."""
    pages: list[_Page] = []
    for path in sorted(root.rglob("*.md")):
        relative = path.relative_to(root)
        if relative.parts[0] in _LANGUAGE_DIRS:
            continue
        topic = _topic(relative)
        translated = root / language / relative
        page = None
        if language != DEFAULT_LOCALE and translated.is_file():
            page = _read_page(translated, topic, language)
        page = page or _read_page(path, topic, DEFAULT_LOCALE)
        if page is not None:
            pages.append(page)
    # The front page first, then the rest by topic.
    return tuple(sorted(pages, key=lambda page: (page.topic != "start", page.topic)))


def pick_language(language: str | None) -> Locale:
    """The docs language for what the agent passed (``de``, or a tag such as
    ``de-AT``); English for anything palaia's docs do not come in."""
    primary = (language or "").strip().lower().replace("_", "-").split("-", 1)[0]
    for locale in LOCALES:
        if primary == locale:
            return locale
    return DEFAULT_LOCALE


class HelpTopic(BaseModel):
    """One page of palaia's docs."""

    model_config = ConfigDict(extra="forbid")

    topic: str
    title: str
    description: str
    url: str
    #: The language this page is in: the one asked for, or English where
    #: the docs have no translation of it.
    language: str


class HelpResult(BaseModel):
    """What one ``about_palaia`` call answers."""

    model_config = ConfigDict(extra="forbid")

    hub_version: str
    #: The language asked for (``en`` for one palaia's docs do not come in).
    language: str
    #: The page asked for; ``None`` for the overview or a name no page has.
    topic: str | None
    #: The overview's pages, or the one page asked for.
    topics: list[HelpTopic]
    #: The whole page, as the docs site's source has it.
    page: str | None = None


def _entry(page: _Page) -> HelpTopic:
    return HelpTopic(
        topic=page.topic,
        title=page.title,
        description=page.description,
        url=_url(page.topic, page.language),
        language=page.language,
    )


def _normalise(topic: str) -> str:
    name = topic.strip().lower()
    for prefix in (DOCS_SITE, "/docs/"):
        name = name.removeprefix(prefix)
    name = name.strip("/").removesuffix(".md").removesuffix("/index")
    # A translated page's address (``de/telegram``) names the same topic.
    first, _, rest = name.partition("/")
    if first in _LANGUAGE_DIRS:
        name = rest
    return name or "start"


def _overview_text(entries: list[HelpTopic], lead: str) -> str:
    lines = [
        lead,
        f"Call {TOOL_NAME} with a topic for its whole page. Explain it to the person "
        "in their language and plain words.",
        "",
    ]
    lines += [f"- {e.topic}: {e.title} — {e.description}" for e in entries]
    return "\n".join(lines)


def help_answer(topic: str | None = None, language: str | None = None) -> HelpResult:
    """The overview, or the page ``topic`` names, in ``language`` (see the
    module docstring)."""
    locale = pick_language(language)
    root = docs_root()
    if root is None:
        return HelpResult(hub_version=__version__, language=locale, topic=None, topics=[])
    pages = _pages(root, locale)
    if topic is not None and topic.strip():
        wanted = _normalise(topic)
        for page in pages:
            if page.topic == wanted:
                return HelpResult(
                    hub_version=__version__,
                    language=locale,
                    topic=page.topic,
                    topics=[_entry(page)],
                    page=page.body,
                )
    return HelpResult(
        hub_version=__version__, language=locale, topic=None, topics=[_entry(p) for p in pages]
    )


def _text(result: HelpResult, asked: str | None) -> str:
    if not result.topics:
        return (
            f"palaia {result.hub_version} carries no copy of its docs here. They are at {DOCS_SITE}"
        )
    if result.page is not None:
        entry = result.topics[0]
        untranslated = (
            f". Not translated into {result.language!r} yet: this is the English page"
            if entry.language != result.language
            else ""
        )
        return (
            f"# {entry.title}\n\n{result.page}\n\n"
            f"(palaia {result.hub_version}'s docs page {entry.topic!r}, "
            f"also at {entry.url}{untranslated})"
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
            "automations, marketplace): that whole page. Pass the user's language "
            "(en, de, es, fr or it) to get the docs in it; others get English. Use "
            "it when the user asks what palaia can do or how to use part of it."
        ),
        annotations=ToolAnnotations(readOnlyHint=True, idempotentHint=True),
    )(about_palaia)


async def about_palaia(
    topic: Annotated[
        str | None,
        Field(description="A docs page's topic from the overview; leave it out for the overview."),
    ] = None,
    language: Annotated[
        str | None,
        Field(
            description=(
                "The user's language as a two-letter code (en, de, es, fr, it); "
                "English when left out or for any other."
            )
        ),
    ] = None,
) -> ToolResult:
    result = help_answer(topic, language)
    return ToolResult(content=_text(result, topic), structured_content=result.model_dump())


__all__ = [
    "DOCS_SITE",
    "TOOL_NAME",
    "HelpResult",
    "HelpTopic",
    "docs_root",
    "help_answer",
    "pick_language",
    "register_about_palaia",
]
