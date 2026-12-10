"""Logseq file graphs (#740).

Format rules, from logseq/logseq at tag 0.10.15 (03bcefb, the last file-
graph line; file graphs now live in logseq/og) and logseq/docs (90ca0d2):

- a graph has ``logseq/config.edn``, pages in ``pages/``, journals in
  ``journals/``, attachments in ``assets/``, whiteboards in
  ``whiteboards/`` (src/main/frontend/config.cljs);
- a journal file is named ``yyyy_MM_dd`` (``:journal/file-name-format``)
  and titled ``MMM do, yyyy`` ("Dec 8th, 2026",
  ``:journal/page-title-format``) by default (src/resources/templates/
  config.edn);
- a page file name encodes the page name: with ``:file/name-format
  :triple-lowbar`` (the template's value) ``___`` is ``/`` (a namespace)
  and other characters are percent-encoded; without it, the legacy rule
  reads ``.`` as ``/`` and URI-decodes (deps/graph-parser/src/logseq/
  graph_parser/util.cljs ``title-parsing``);
- page properties are ``key:: value`` lines in the first block; ``title``
  overrides the file name, ``alias`` and ``tags`` take comma-separated
  page references; names are lower-cased and ``_`` becomes ``-``
  (docs pages/Properties.md, Built-in Properties.md);
- a block ``id:: <uuid>`` property makes it addressable as
  ``((<uuid>))``; ``[[Page]]``, ``#tag`` and ``#[[multi word]]`` reference
  pages; blocks are ``- `` bullets indented with tabs.

Mapping: one note per Markdown page or journal; page properties become
frontmatter (title, aliases, tags, other keys verbatim); a referenced
block gets a palaia block anchor (``^`` + the uuid's 32 hex digits, format
spec §5.4) in place of its ``id::`` line, and ``((uuid))`` outside code
becomes a link to that anchor; page references to imported pages become permalink
links; ``#tags`` become note tags. Org-mode pages, whiteboards and
attachments are reported, not imported. A Logseq DB-version graph is no
file graph: it needs its Markdown mirror.
"""

from __future__ import annotations

import re
from collections.abc import Iterator, Sequence
from dataclasses import dataclass
from datetime import date
from typing import Any
from urllib.parse import unquote

from .items import SourceItem
from .markdown import (
    NOT_A_NOTE_REASON,
    Doc,
    LinkIndex,
    MarkdownSource,
    clean_tags,
    code_free_lines,
    in_hidden_folder,
    is_markdown,
    markdown_doc,
    normalized_text,
    rewrite_links,
    stem,
    unique,
)
from .markup import outside_code
from .models import ImportOptions, SkippedItem
from .timestamps import filename_date

CONFIG = "logseq/config.edn"
SCORE = 95

CONFIG_REASON = "Logseq settings; read for the page file name format, not imported"
ORG_REASON = "Org-mode page; this import takes Markdown pages only"
WHITEBOARD_REASON = "Logseq whiteboard, not a page"

_PROPERTY_RE = re.compile(
    r"^(?P<indent>\s*)(?:-\s+)?(?P<key>[A-Za-z][\w.*+!?$%&=<>-]*)::\s?(?P<value>.*)$"
)
_BLOCK_ID_RE = re.compile(
    r"^\s*id::\s*(?P<uuid>[0-9a-fA-F]{8}-[0-9a-fA-F]{4}-[0-9a-fA-F]{4}-[0-9a-fA-F]{4}-[0-9a-fA-F]{12})\s*$"
)
_BULLET_RE = re.compile(r"^(?P<indent>\s*)-\s(?P<text>.*)$")
_BLOCK_REF_RE = re.compile(r"\(\((?P<uuid>[0-9a-fA-F-]{36})\)\)")
_TAG_RE = re.compile(
    r"(?<![^\s(])#(?:\[\[(?P<long>[^\[\]\n]+)\]\]|(?P<tag>[^\s#\[\],.!?;:\"'()]+))"
)
_TRIPLE_LOWBAR_RE = re.compile(r"^\s*:file/name-format\s+:triple-lowbar", re.MULTILINE)
_MONTHS = ("Jan", "Feb", "Mar", "Apr", "May", "Jun", "Jul", "Aug", "Sep", "Oct", "Nov", "Dec")


def _ordinal(day: int) -> str:
    suffix = "th" if 11 <= day % 100 <= 13 else {1: "st", 2: "nd", 3: "rd"}.get(day % 10, "th")
    return f"{day}{suffix}"


def journal_title(iso: str) -> str:
    """``2026-12-08`` → ``Dec 8th, 2026`` (Logseq's default page title)."""
    moment = date.fromisoformat(iso)
    return f"{_MONTHS[moment.month - 1]} {_ordinal(moment.day)}, {moment.year}"


def page_name(file_stem: str, *, triple_lowbar: bool) -> str:
    """The page name a file name encodes (graph-parser ``title-parsing``)."""
    if triple_lowbar:
        return unquote(file_stem.replace("___", "/"))
    return unquote(file_stem.replace(".", "/"))


@dataclass(slots=True)
class _Page:
    properties: dict[str, str]
    body: str


def split_page_properties(text: str) -> _Page:
    """Page properties from the first block; the rest of the page as body."""
    lines = text.split("\n")
    start = 0
    while start < len(lines) and not lines[start].strip():
        start += 1
    properties: dict[str, str] = {}
    index = start
    while index < len(lines):
        match = _PROPERTY_RE.match(lines[index])
        if match is None or (index > start and lines[index].lstrip().startswith("- ")):
            break
        if index == start and match.group("indent"):
            break
        key = match.group("key").lower().replace("_", "-")
        properties.setdefault(key, match.group("value").strip())
        index += 1
    if not properties:
        return _Page(properties={}, body=text)
    rest = lines[index:]
    while rest and not rest[0].strip():
        rest = rest[1:]
    return _Page(properties=properties, body="\n".join(rest))


def _references(value: str) -> list[str]:
    """``[[a]], b, #c`` → ``["a", "b", "c"]`` (comma-separated page refs)."""
    found = re.findall(r"\[\[([^\[\]]+)\]\]", value)
    rest = re.sub(r"\[\[[^\[\]]+\]\]", "", value)
    found.extend(part.strip().lstrip("#") for part in rest.split(","))
    return unique(found)


def anchor_blocks(body: str) -> tuple[str, dict[str, tuple[str, str]]]:
    """Replace each block's ``id:: <uuid>`` line by a ``^<hex>`` anchor on the
    block's first line; return the new body and ``uuid -> (anchor, text)``."""
    out: list[str] = []
    blocks: dict[str, tuple[str, str]] = {}
    last_bullet: int | None = None
    for line in body.split("\n"):
        match = _BLOCK_ID_RE.match(line)
        if match and last_bullet is not None:
            uuid = match.group("uuid").lower()
            anchor = uuid.replace("-", "")
            bullet = _BULLET_RE.match(out[last_bullet])
            text = bullet.group("text").strip() if bullet else out[last_bullet].strip()
            out[last_bullet] = f"{out[last_bullet].rstrip()} ^{anchor}"
            blocks[uuid] = (anchor, text)
            continue
        if _BULLET_RE.match(line):
            last_bullet = len(out)
        out.append(line)
    return "\n".join(out), blocks


def page_tags(body: str) -> list[str]:
    found: list[str] = []
    for line in code_free_lines(body):
        for match in _TAG_RE.finditer(re.sub(r"`[^`\n]*`", "", line)):
            found.append(match.group("long") or match.group("tag"))
    return clean_tags(found)


class LogseqSource(MarkdownSource):
    name = "logseq"
    label = "Logseq graph"
    #: A note app: the whole folder is its notes (registry: ``note_vault``).
    note_vault = True

    def wants(self, path: str) -> bool:
        if path == CONFIG:
            return True
        parts = path.split("/")
        return parts[0] != "logseq" and not in_hidden_folder(path)

    def detect(self, items: Sequence[SourceItem]) -> int:
        return SCORE if any(item.path.endswith(CONFIG) for item in items) else 0

    def collect(
        self, items: Sequence[SourceItem], options: ImportOptions
    ) -> Iterator[Doc | SkippedItem]:
        config = next((item for item in items if item.path == CONFIG), None)
        triple_lowbar = bool(config and _TRIPLE_LOWBAR_RE.search(config.text))
        for item in items:
            if item.path == CONFIG:
                yield SkippedItem(item.path, CONFIG_REASON)
                continue
            if item.suffix == ".org":
                yield SkippedItem(item.path, ORG_REASON)
                continue
            if item.parts[0] == "whiteboards":
                yield SkippedItem(item.path, WHITEBOARD_REASON)
                continue
            if not is_markdown(item.path):
                yield SkippedItem(item.path, NOT_A_NOTE_REASON)
                continue
            yield self._page(item, triple_lowbar)

    def _page(self, item: SourceItem, triple_lowbar: bool) -> Doc | SkippedItem:
        page = split_page_properties(normalized_text(item))
        body, blocks = anchor_blocks(page.body)
        journal = item.parts[0] == "journals" and filename_date(item.path) is not None
        names: list[str] = []
        if journal:
            iso = filename_date(item.path)
            assert iso is not None
            default_title = iso
            names = [journal_title(iso), stem(item.path)]
        else:
            default_title = page_name(stem(item.path), triple_lowbar=triple_lowbar)
            names = [default_title]
        front: dict[str, Any] = {}
        props = dict(page.properties)
        if "title" in props:
            front["title"] = props.pop("title")
            names.append(front["title"])
        aliases = _references(props.pop("alias", ""))
        tags = _references(props.pop("tags", ""))
        front.update(props)
        doc = markdown_doc(
            item,
            default_title=default_title,
            link_names=[*names, *aliases],
            front=front,
            body=body,
        )
        if isinstance(doc, SkippedItem):
            return doc
        if journal:
            doc.aliases = unique([journal_title(default_title), *aliases])
        else:
            doc.aliases = unique([*aliases, *([default_title] if "title" in front else [])])
        doc.tags = clean_tags([*tags, *page_tags(body)])
        doc.blocks = blocks
        return doc

    def link_body(self, doc: Doc, body: str, index: LinkIndex) -> str:
        linked = rewrite_links(
            body,
            wiki=lambda target: index.wiki(target, doc.path),
            markdown=lambda href: index.markdown(href, doc.path),
        )

        def block_link(match: re.Match[str]) -> str:
            found = index.block(match.group("uuid").lower())
            if found is None:
                return match.group(0)
            target, anchor, text = found
            shown = re.sub(r"\[\[|\]\]|\||\(\(|\)\)", "", text).strip()[:60].strip()
            label = f"|{shown}" if shown else ""
            return f"[[{target.permalink}#^{anchor}{label}]]"

        return outside_code(linked, lambda text: _BLOCK_REF_RE.sub(block_link, text))


SOURCE = LogseqSource()
