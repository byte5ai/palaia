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
attachments are reported, not imported.

**DB graphs (Logseq 2.x)** have no page files; the desktop app's Markdown
Mirror (Settings, "Markdown Mirror", then "Regenerate full mirror") writes
a derived copy to ``<graph>/mirror/markdown/`` (logseq/logseq at da0ec28,
2026-12-11: docs/adr/0016-markdown-mirror.md, docs/logseq-markdown-syntax.md;
logseq/docs Changelog, Beta 2.0.3). The import reads that folder (or the
graph folder holding it): ``pages/<title>.md`` and
``journals/<journal file name>.md``, a ``.index.edn`` of Logseq's own; each
file starts with ``id:: <page uuid>`` (the page's identity: kept as the
note's identity, so a page renamed in Logseq keeps its note), page
properties are ``* key:: value`` items before the first block, blocks are
``-`` items indented by two spaces. A page title is the file name (the
mirror normalises it: ``/`` and other unsafe characters are replaced, a
second page of one title is ``<title> (2)``); block properties, the open
``* key::`` values below a property and built-in or property pages (not
mirrored) stay as Logseq wrote them or are absent.
"""

from __future__ import annotations

import re
import unicodedata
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
    LinkTarget,
    MarkdownSource,
    clean_tags,
    code_free_lines,
    in_hidden_folder,
    is_markdown,
    markdown_doc,
    normalized_text,
    outside_fenced_code,
    rewrite_links,
    stem,
    unique,
)
from .models import ImportOptions, MappedNote, SkippedItem
from .timestamps import filename_date

CONFIG = "logseq/config.edn"
SCORE = 95
#: The DB graph Markdown Mirror's folder inside a graph, and its index file.
MIRROR = ("mirror", "markdown")
MIRROR_INDEX = ".index.edn"
MIRROR_INDEX_REASON = "Logseq's Markdown Mirror index (file names to page ids); not imported"

OWN_FOLDER_REASON = "in Logseq's own folder (settings and page backups); not imported"
BLANK_PAGE_REASON = "a page of empty bullets; nothing to import"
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
_PAGE_ID_RE = re.compile(
    r"^id::\s*(?P<uuid>[0-9a-fA-F]{8}-[0-9a-fA-F]{4}-[0-9a-fA-F]{4}-[0-9a-fA-F]{4}-[0-9a-fA-F]{12})\s*$"
)
#: A mirror page property: ``* key:: value`` at the top level.
_MIRROR_PROPERTY_RE = re.compile(
    r"^\*\s+(?P<key>[A-Za-z][\w.*+!?$%&=<>-]*)::\s?(?P<value>.*\S)\s*$"
)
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


def mirror_parts(path: str) -> list[str]:
    """``path``'s parts inside the Markdown Mirror folder (the folder itself
    or a graph folder holding ``mirror/markdown/``)."""
    parts = path.split("/")
    for index in range(len(parts) - 2):
        if tuple(parts[index : index + 2]) == MIRROR:
            return parts[index + 2 :]
    return parts


def graph_roots(items: Sequence[SourceItem]) -> list[str]:
    """The folder of every file graph in the import, ending in ``/`` (``""``
    for the import itself): where a ``logseq/config.edn`` lies."""
    roots = {
        item.path[: -len(CONFIG)]
        for item in items
        if item.path == CONFIG or item.path.endswith(f"/{CONFIG}")
    }
    return sorted(roots, key=lambda root: (-len(root), root))


def is_blank(body: str) -> bool:
    """Whether a page holds nothing but empty bullets (Logseq writes such a
    journal file for a day that was only opened)."""
    return all(line.strip() in ("", "-") for line in body.split("\n"))


def is_mirror_index(path: str) -> bool:
    return path.rsplit("/", 1)[-1] == MIRROR_INDEX


def split_mirror_page(text: str) -> tuple[str | None, dict[str, str], str]:
    """``(page uuid, page properties, body)`` of a Markdown Mirror page."""
    lines = text.split("\n")
    index = 0
    while index < len(lines) and not lines[index].strip():
        index += 1
    uuid = None
    if index < len(lines):
        match = _PAGE_ID_RE.match(lines[index].strip())
        if match:
            uuid = match.group("uuid").lower()
            index += 1
    properties: dict[str, str] = {}
    while index < len(lines):
        if not lines[index].strip():
            index += 1
            continue
        match = _MIRROR_PROPERTY_RE.match(lines[index])
        if match is None:
            break
        properties.setdefault(match.group("key").lower().replace("_", "-"), match.group("value"))
        index += 1
    return uuid, properties, "\n".join(lines[index:])


def _references(value: str) -> list[str]:
    """``[[a]], b, #c`` → ``["a", "b", "c"]`` (comma-separated page refs)."""
    found = re.findall(r"\[\[([^\[\]]+)\]\]", value)
    rest = re.sub(r"\[\[[^\[\]]+\]\]", "", value)
    found.extend(part.strip().lstrip("#") for part in rest.split(","))
    return unique(found)


#: The most characters of a block's text a block reference shows.
_LABEL_LIMIT = 60


def block_label(text: str) -> str:
    """What a reference to a block shows of its text: without link brackets,
    at most :data:`_LABEL_LIMIT` characters."""
    return re.sub(r"\[\[|\]\]|\||\(\(|\)\)", "", text).strip()[:_LABEL_LIMIT].strip()


def anchor_blocks(body: str) -> tuple[str, dict[str, tuple[str, str]]]:
    """Replace each block's ``id:: <uuid>`` line by a ``^<hex>`` anchor on the
    block's first line; return the new body and ``uuid -> (anchor, label)``.

    Only the label a reference shows (:func:`block_label`) is kept, not the
    block's text: the import's link index holds every addressable block of
    the graph while it maps, so a long block per page would otherwise keep
    the whole graph in memory (rc16 review, #913)."""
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
            blocks[uuid] = (anchor, block_label(text))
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

    def __init__(self, root: str | None = None) -> None:
        #: The folder of the graph being mapped (:func:`graph_roots`);
        #: ``None`` on the registered source, which maps graph by graph.
        self.root = root

    def wants(self, path: str) -> bool:
        if path == CONFIG:
            return True
        parts = path.split("/")
        return parts[0] != "logseq" and not in_hidden_folder(path)

    def detect(self, items: Sequence[SourceItem]) -> int:
        if any(item.path.endswith(CONFIG) for item in items):
            return SCORE
        return SCORE if _is_mirror(items) else 0

    def map(
        self, items: Sequence[SourceItem], options: ImportOptions
    ) -> Iterator[MappedNote | SkippedItem]:
        """Each graph on its own: its settings, its page names, its links."""
        if self.root is not None:
            yield from super().map(items, options)
            return
        roots = graph_roots(items)
        graphs: dict[str, list[SourceItem]] = {}
        for item in items:
            root = next((root for root in roots if item.path.startswith(root)), "")
            graphs.setdefault(root, []).append(item)
        for root in sorted(graphs):
            yield from LogseqSource(root).map(graphs[root], options)

    def collect(
        self, items: Sequence[SourceItem], options: ImportOptions
    ) -> Iterator[Doc | SkippedItem]:
        root = self.root or ""
        config = next((item for item in items if item.path == root + CONFIG), None)
        triple_lowbar = bool(config and _TRIPLE_LOWBAR_RE.search(config.text))
        mirror = config is None and _is_mirror(items)
        for item in items:
            local = item.path[len(root) :]
            if local == CONFIG:
                yield SkippedItem(item.path, CONFIG_REASON)
                continue
            if local.startswith("logseq/"):
                yield SkippedItem(item.path, OWN_FOLDER_REASON)
                continue
            if mirror and is_mirror_index(item.path):
                yield SkippedItem(item.path, MIRROR_INDEX_REASON)
                continue
            if mirror:
                if not is_markdown(item.path):
                    yield SkippedItem(item.path, NOT_A_NOTE_REASON)
                    continue
                yield self._mirror_page(item)
                continue
            if item.suffix == ".org":
                yield SkippedItem(item.path, ORG_REASON)
                continue
            if local.startswith("whiteboards/"):
                yield SkippedItem(item.path, WHITEBOARD_REASON)
                continue
            if not is_markdown(item.path):
                yield SkippedItem(item.path, NOT_A_NOTE_REASON)
                continue
            yield self._page(item, local, triple_lowbar)

    def _page(self, item: SourceItem, local: str, triple_lowbar: bool) -> Doc | SkippedItem:
        page = split_page_properties(normalized_text(item))
        if not page.properties and page.body.strip() and is_blank(page.body):
            return SkippedItem(item.path, BLANK_PAGE_REASON)
        body, blocks = anchor_blocks(page.body)
        journal = local.startswith("journals/") and filename_date(local) is not None
        names: list[str] = []
        if journal:
            iso = filename_date(local)
            assert iso is not None
            default_title = journal_title(iso)
            names = [default_title, stem(item.path), iso]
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
        doc.aliases = unique([*aliases, *([default_title] if "title" in front else [])])
        doc.tags = clean_tags([*tags, *page_tags(body)])
        doc.blocks = blocks
        return doc

    def _mirror_page(self, item: SourceItem) -> Doc | SkippedItem:
        uuid, props, rest = split_mirror_page(normalized_text(item))
        if not props and rest.strip() and is_blank(rest):
            return SkippedItem(item.path, BLANK_PAGE_REASON)
        body, blocks = anchor_blocks(rest)
        parts = mirror_parts(item.path)
        relative = "/".join(parts)
        journal = parts[0] == "journals" and filename_date(relative) is not None
        if journal:
            iso = filename_date(relative)
            assert iso is not None
            default_title = journal_title(iso)
            names = [default_title, stem(item.path), iso]
        else:
            default_title = stem(item.path)
            names = [default_title]
        front: dict[str, Any] = {}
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
            display_path=relative,
        )
        if isinstance(doc, SkippedItem):
            return doc
        if uuid is not None:
            doc.key = f"logseq:{uuid}"
        doc.aliases = unique([*aliases, *([default_title] if journal and "title" in front else [])])
        doc.tags = clean_tags([*tags, *page_tags(body)])
        doc.blocks = blocks
        return doc

    def link_body(self, doc: Doc, body: str, index: LinkIndex) -> str:
        linked = rewrite_links(
            body,
            wiki=lambda target: (
                index.wiki(target, doc.path)
                or (_mirror_page_named(target, doc.path, index) if doc.display_path else None)
            ),
            markdown=lambda href: index.markdown(href, doc.path),
        )

        def block_link(match: re.Match[str]) -> str:
            found = index.block(match.group("uuid").lower())
            if found is None:
                return match.group(0)
            target, anchor, shown = found
            label = f"|{shown}" if shown else ""
            return f"[[{target.permalink}#^{anchor}{label}]]"

        # The same reading of code as the link pass above (rc16 review): a
        # fence opened in a list item ends with the item.
        return outside_fenced_code(linked, lambda text: _BLOCK_REF_RE.sub(block_link, text))


#: What Logseq's Markdown Mirror replaces in a page title to name its file
#: (``markdown_mirror.cljs``, ``normalize-file-stem``).
_MIRROR_UNSAFE_RE = re.compile(r'[<>:"|?*\\/\x00-\x1f]')
_MIRROR_TRAILING_RE = re.compile(r"[ .]+$")
_MIRROR_STEM_LIMIT = 160


def mirror_file_stem(title: str) -> str | None:
    """The file name the Markdown Mirror gives the page ``title`` (without
    ``.md``): ``Projects/Orion`` is ``Projects_Orion``."""
    stem = _MIRROR_UNSAFE_RE.sub("_", unicodedata.normalize("NFC", title))
    stem = _MIRROR_TRAILING_RE.sub("", stem)[:_MIRROR_STEM_LIMIT]
    return stem if stem.strip() else None


def _mirror_page_named(target: str, from_path: str, index: LinkIndex) -> LinkTarget | None:
    """The mirror page a reference names by its title, found by the file name
    the mirror gave it (rc16 review, issue #906). When two titles share that
    file name the mirror numbers the later ones (``<stem> (2).md``) in an
    order the export does not show: the reference stays as written."""
    stem = mirror_file_stem(target)
    if stem is None or stem == target.strip():
        return None
    if index.wiki(f"{stem} (2)", from_path) is not None:
        return None
    return index.wiki(stem, from_path)


def _is_mirror(items: Sequence[SourceItem]) -> bool:
    """A DB graph's Markdown Mirror: Logseq's mirror index next to pages
    that start with their page id."""
    if not any(is_mirror_index(item.path) for item in items):
        return False
    return any(
        is_markdown(item.path)
        and mirror_parts(item.path)[0] in {"pages", "journals"}
        and _PAGE_ID_RE.match(item.text.lstrip().split("\n", 1)[0].strip()) is not None
        for item in items
    )


SOURCE = LogseqSource()
