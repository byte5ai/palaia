"""Import a Roam Research graph from its JSON export.

Roam's "Export All" → JSON downloads a zip holding one ``<graph>.json``
(help.roam.garden, "How to export your Roam Graph"); the importer takes the
zip or the JSON file. Format sources:

- the Roam JSON shape as the Obsidian importer models and records it
  (github.com/obsidianmd/obsidian-importer, MIT —
  ``src/formats/roam/models/roam-json.d.ts`` and the real, anonymised
  export ``tests/roam/help-graph-excerpt.json`` cut from Roam's public Help
  graph): a list of pages with ``title``, ``uid``, ``create-time`` /
  ``edit-time`` (Unix milliseconds) and ``children``; blocks with
  ``string``, ``uid``, ``create-time`` / ``edit-time``, ``children``,
  ``heading`` (1–3), ``refs``; daily-note pages carry ``:log/id``;
- Roam's markup as that importer converts it
  (``src/formats/roam/convert.ts``, ``block-refs.ts``): ``[[page]]``,
  ``#tag`` / ``#[[page]]``, ``[alias]([[page]])``, ``((uid))`` block
  references, ``[alias](((uid)))``, ``{{embed: ((uid))}}`` /
  ``{{[[embed]]: [[page]]}}``, ``{{[[TODO]]}}`` / ``{{[[DONE]]}}``,
  ``__italic__``, ``^^highlight^^``, ``attribute:: value``.

No code was taken from that importer; it is read as a format reference.

A graph may be larger than one file may be in memory (issue #1308). A large
export is read page by page (:func:`~.items.iter_json_array`), and a graph
read directly from Roam comes in parts, ``<graph>.json`` and
``<graph>.part-002.json`` and so on (:func:`part_name`), which are one graph
again here: a reference finds its page in any of them.

Mapping: one note per page with blocks, the block tree as a nested list;
page references become links to the imported note (``[[permalink|title]]``);
a referenced block gets a block anchor (``^id``, format spec §5.4) and the
reference an embed of it (``![[permalink#^id]]``), which palaia resolves at
read time the way Roam shows a reference in place; ``attribute:: value``
becomes an observation ``- [attribute] value`` (§5.1). Pages without any
block are reported, not imported (Roam keeps one for every reference and
daily note).
"""

from __future__ import annotations

import hashlib
import json
import re
from collections.abc import Iterator, Mapping, Sequence
from dataclasses import dataclass, replace
from itertools import islice
from typing import Any

from .compose import build_item, import_permalink
from .items import SourceItem, iter_json_array
from .markup import outside_code
from .models import ImportOptions, MappedNote, SkippedItem
from .timestamps import source_times

NAME = "roam"
LABEL = "Roam Research (JSON export)"

#: Pages listed by title in the "empty pages" report line before "… and N more".
_EMPTY_LISTED = 10
#: Pages looked at to recognise the export shape.
_SNIFF_PAGES = 50
_PART_RE = re.compile(r"^(?P<graph>.+)\.part-\d{3,}\.json$", re.IGNORECASE | re.DOTALL)
_NOT_JSON_REASON = "not valid JSON; export the graph from Roam again"

_TODO_RE = re.compile(r"\{\{(?:\[\[)?TODO(?:\]\])?\}\}")
_DONE_RE = re.compile(r"\{\{(?:\[\[)?DONE(?:\]\])?\}\}")
_BLOCK_EMBED_RE = re.compile(r"\{\{\[{0,2}embed(?:-path)?\]{0,2}:\s*\(\(([^()\s]+)\)\)\s*\}\}")
_PAGE_EMBED_RE = re.compile(r"\{\{\[{0,2}embed\]{0,2}:\s*\[\[([^\[\]]+)\]\]\s*\}\}")
_ALIASED_BLOCK_RE = re.compile(r"\[([^\[\]]+)\]\(\(\(([^()\s]+)\)\)\)")
_ALIASED_PAGE_RE = re.compile(r"\[([^\[\]]+)\]\(\[\[([^\[\]]+)\]\]\)")
_BLOCK_REF_RE = re.compile(r"\(\(([^()\s]+)\)\)")
#: ``#[[Page]]``, ``[[Page]]`` or a bare ``#Page``: Roam's page references.
#: A bare tag follows a space or starts the text and runs to the next space
#: or punctuation (the Obsidian importer's ``bareTagRe``; ``#123`` is no tag
#: and ``#.rm-hide`` a CSS class, not a page).
_PAGE_LINK_RE = re.compile(
    r"#\[\[(?P<tagged>[^\[\]]+)\]\]"
    r"|\[\[(?P<page>[^\[\]]+)\]\]"
    r"|(?<!\S)#(?P<bare>[^\u2000-\u206F\u2E00-\u2E7F'!\"#$%&()*+,.:;<=>?@^`{|}~\[\]\\\s]+)"
)
_ITALIC_RE = re.compile(r"(?<![A-Za-z0-9_/:])__(\S(?:.*?\S)?)__(?![A-Za-z0-9_/])")
_HIGHLIGHT_RE = re.compile(r"\^\^(\S(?:.*?\S)?)\^\^")
_ATTRIBUTE_RE = re.compile(r"^(?P<name>[^:\n`\[\]]{1,64})::[ \t]*(?P<value>.*)$")
#: Observation categories (format spec §5.1): letters, digits, ``-``, ``_``, space.
_CATEGORY_RE = re.compile(r"^[A-Za-z0-9_ -]{1,64}$")
_NOT_A_CATEGORY_RE = re.compile(r"^(?:\d+|\d{4}-\d{2}-\d{2}|\d{2}:\d{2}(?::\d{2})?)$")
#: Block anchor ids (format spec §5.4).
_ANCHOR_RE = re.compile(r"^[A-Za-z0-9-]{1,32}$")
_CLOSING_FENCE_RE = re.compile(r"([^\n`])```[ \t]*$")


def part_name(graph: str, number: int) -> str:
    """The file of part ``number`` (from 1) of a graph in several files."""
    return f"{graph}.json" if number == 1 else f"{graph}.part-{number:03d}.json"


def _is_roam_export(pages: list[Any]) -> bool:
    """The first pages are page objects, most with a title, carrying Roam's
    own keys.

    A stray entry without a title does not disqualify the graph; the mapper
    reports it.
    """
    if not pages:
        return False
    if not all(isinstance(page, dict) for page in pages):
        return False
    titled = sum(1 for page in pages if isinstance(page.get("title"), str))
    if titled * 2 < len(pages):
        return False
    roam_keys = ("children", "create-time", "edit-time", ":create/user", ":edit/user")
    if not any(key in page for page in pages for key in roam_keys):
        return False
    for page in pages:
        children = page.get("children")
        if children is not None:
            if not isinstance(children, list):
                return False
            if any(not isinstance(block, dict) or "string" not in block for block in children):
                return False
    return True


def _entries(item: SourceItem) -> Iterator[Any]:
    """The entries of an export, none when it is no list; ``ValueError``
    when it is not valid JSON."""
    if item.streamed:
        if item.head(_HEAD_BYTES).lstrip("\ufeff \t\r\n")[:1] == "[":
            with item.open() as handle:
                yield from iter_json_array(handle)
        return
    try:
        data = json.loads(item.text)
    except RecursionError as exc:
        raise ValueError("nested too deeply") from exc
    if isinstance(data, list):
        yield from data


_HEAD_BYTES = 1024


@dataclass(frozen=True, slots=True)
class _Page:
    title: str
    key: str
    display_path: str
    permalink: str


@dataclass(frozen=True, slots=True)
class _BlockTarget:
    permalink: str
    title: str
    anchor: str
    single_line: bool


class RoamSource:
    """Roam Research JSON exports as an :class:`~.registry.ImportSource`."""

    name = NAME
    label = LABEL
    streams = frozenset({".json"})

    def wants(self, path: str) -> bool:
        return path.lower().endswith(".json")

    def detect(self, items: Sequence[SourceItem]) -> int:
        # Roam's hyphenated page keys (create-time, :create/user) and
        # blocks with a "string" are a shape only Roam writes.
        for item in items:
            if item.suffix == ".json" and item.head(_HEAD_BYTES).lstrip()[:1] == "[":
                try:
                    if _is_roam_export(list(islice(_entries(item), _SNIFF_PAGES))):
                        return 100
                except ValueError:
                    continue
        return 0

    def map(
        self, items: Sequence[SourceItem], options: ImportOptions
    ) -> Iterator[MappedNote | SkippedItem]:
        graphs: dict[str, list[SourceItem]] = {}
        for item in items:
            part = _PART_RE.match(item.path)
            whole = item.path[: -len(item.suffix)] if item.suffix else item.path
            graphs.setdefault(part["graph"] if part else whole, []).append(item)
        for folder, parts in graphs.items():
            usable: list[SourceItem] = []
            for item in parts:
                try:
                    known = _is_roam_export(list(islice(_entries(item), _SNIFF_PAGES)))
                except ValueError:
                    yield SkippedItem(item.path, _NOT_JSON_REASON)
                    continue
                if known:
                    usable.append(item)
                    continue
                yield SkippedItem(
                    item.path,
                    "not a Roam Research JSON export (expected a list of pages with a title "
                    "and blocks); in Roam use Export All → JSON",
                )
            if not usable:
                continue
            try:
                graph = _GraphMapper(folder, usable, options)
            except ValueError:
                # Damaged further on: a part never passes for the graph.
                yield SkippedItem(usable[0].path, _NOT_JSON_REASON)
                continue
            yield from graph.run()


class _GraphMapper:
    """One graph, its files read twice: what references need, then page by
    page, so memory never holds the graph."""

    def __init__(self, folder: str, parts: Sequence[SourceItem], options: ImportOptions) -> None:
        self.parts = parts
        self.item = parts[0]
        self.options = options
        self.folder = folder
        self.pages: dict[str, _Page] = {}
        self.empty: list[str] = []
        self.invalid = 0
        self.by_title: dict[str, _Page] = {}
        self.blocks: dict[str, _BlockTarget] = {}
        self.referenced: set[str] = set()
        self._index()

    # -- indexes ------------------------------------------------------------

    def _raw_pages(self) -> Iterator[Any]:
        for part in self.parts:
            yield from _entries(part)

    def _key(self, raw: Mapping[str, Any]) -> str:
        uid = raw.get("uid")
        if isinstance(uid, str) and uid:
            return f"{self.folder}#{uid}"
        return f"{self.folder}#title:{raw['title']}"

    def _index(self) -> None:
        seen: set[str] = set()
        #: Each block's page and whether it is one line; only the ones a
        #: reference names are kept.
        held: dict[str, tuple[_Page, bool]] = {}
        for raw in self._raw_pages():
            if not isinstance(raw, dict) or not isinstance(raw.get("title"), str):
                self.invalid += 1
                continue
            title = raw["title"]
            key = self._key(raw)
            if key in seen:
                self.invalid += 1
                continue
            seen.add(key)
            if not _has_text(raw):
                self.empty.append(title)
                continue
            display = f"{self.folder}/{_title_path(title)}.md"
            page = _Page(
                title=title,
                key=key,
                display_path=display,
                permalink=import_permalink(NAME, display, key=key),
            )
            self.pages[key] = self.by_title[title] = page
            for block in _walk(raw):
                text = block.get("string")
                if not isinstance(text, str):
                    continue
                uid = block.get("uid")
                if isinstance(uid, str) and uid:
                    held[uid] = (page, "\n" not in text.strip())
                if "((" in text:
                    outside_code(_close_fences(text), self._collect_refs)
        self.referenced &= held.keys()
        for uid in self.referenced:
            page, single_line = held[uid]
            self.blocks[uid] = _BlockTarget(
                permalink=page.permalink,
                title=page.title,
                anchor=_anchor(uid),
                single_line=single_line,
            )

    def _collect_refs(self, text: str) -> str:
        self.referenced.update(match.group(1) for match in _BLOCK_REF_RE.finditer(text))
        return text

    # -- mapping --------------------------------------------------------------

    def run(self) -> Iterator[MappedNote | SkippedItem]:
        waiting = dict(self.pages)
        for raw in self._raw_pages():
            if isinstance(raw, dict) and isinstance(raw.get("title"), str):
                page = waiting.pop(self._key(raw), None)  # the first of its key
                if page is not None:
                    yield self._note(page, raw)
        if self.empty:
            listed = ", ".join(repr(title) for title in self.empty[:_EMPTY_LISTED])
            more = len(self.empty) - _EMPTY_LISTED
            yield SkippedItem(
                self.item.path,
                f"{len(self.empty)} page(s) without any text were not imported ({listed}"
                f"{f', and {more} more' if more > 0 else ''}); Roam keeps a page for every "
                f"reference and daily note. Links to them stay plain [[links]]",
            )
        if self.invalid:
            yield SkippedItem(
                self.item.path,
                f"{self.invalid} entr{'y' if self.invalid == 1 else 'ies'} without a page "
                f"title, or repeating the uid of an earlier page, were not imported",
            )

    def _note(self, page: _Page, raw: Mapping[str, Any]) -> MappedNote:
        body = "\n".join(self._render(raw.get("children") or []))
        body = re.sub(r"\n{3,}", "\n\n", body).strip("\n")
        created = raw.get("create-time")
        updated = _latest_edit(raw)
        times = source_times(
            # The file's mtime is the export time, never a page's time.
            replace(self.item, mtime=None),
            tool_created=("create-time", created if isinstance(created, int | float) else None),
            tool_updated=("edit-time", updated),
            use_filename=False,
        )
        return build_item(
            NAME,
            label=LABEL,
            path=self.item.path,
            key=page.key,
            display_path=page.display_path,
            title=page.title,
            body=body,
            options=self.options,
            times=times,
        )

    def _render(self, blocks: list[Any]) -> list[str]:
        """The block tree as Markdown lines (iterative: no recursion limit)."""
        lines: list[str] = []
        stack: list[tuple[Iterator[Any], int]] = [(iter(blocks), 0)]
        while stack:
            iterator, depth = stack[-1]
            block = next(iterator, None)
            if block is None:
                stack.pop()
                continue
            if not isinstance(block, dict):
                continue
            children = block.get("children")
            child_list = children if isinstance(children, list) else []
            raw = block.get("string")
            text = self._convert(raw) if isinstance(raw, str) and raw.strip() else ""
            if not text.strip():
                # An empty block keeps its children, a level up (obsidian
                # convert.ts: "a source-empty block omits its own line").
                stack.append((iter(child_list), depth))
                continue
            first, *rest = text.split("\n")
            uid = block.get("uid")
            anchor = ""
            if isinstance(uid, str) and uid in self.referenced and not rest:
                # The anchor ends the line (format spec §5.4), after any markup.
                anchor = f" ^{_anchor(uid)}"
            heading = block.get("heading")
            if depth == 0 and heading in (1, 2, 3):
                lines.extend(["", f"{'#' * int(heading)} {first}{anchor}", *rest, ""])
                stack.append((iter(child_list), 0))
                continue
            if heading in (1, 2, 3) and not first.startswith("**"):
                first = f"**{first}**"
            indent = "  " * depth
            lines.append(f"{indent}- {first}{anchor}")
            lines.extend(f"{indent}  {line}" if line else "" for line in rest)
            stack.append((iter(child_list), depth + 1))
        return lines

    # -- markup ---------------------------------------------------------------

    def _convert(self, text: str) -> str:
        text = outside_code(_close_fences(text), self._convert_segment)
        return _attribute(text)

    def _convert_segment(self, text: str) -> str:
        text = _TODO_RE.sub("[ ]", text)
        text = _DONE_RE.sub("[x]", text)
        text = _BLOCK_EMBED_RE.sub(self._block_embed, text)
        text = _PAGE_EMBED_RE.sub(self._page_embed, text)
        # Any other {{component}} (query, table, video, …) has no palaia
        # form and stays as Roam wrote it.
        return _outside_components(text, self._convert_plain)

    def _convert_plain(self, text: str) -> str:
        text = _ALIASED_BLOCK_RE.sub(self._aliased_block, text)
        text = _ALIASED_PAGE_RE.sub(self._aliased_page, text)
        text = _BLOCK_REF_RE.sub(self._block_ref, text)
        text = _PAGE_LINK_RE.sub(self._page_reference, text)
        text = _ITALIC_RE.sub(r"*\1*", text)
        return _HIGHLIGHT_RE.sub(r"==\1==", text)

    def _page_reference(self, match: re.Match[str]) -> str:
        bare = match.group("bare")
        if bare is not None and bare.isdigit():
            return match.group(0)
        return self._page_link(match.group("tagged") or match.group("page") or bare)

    def _page_link(self, title: str, alias: str | None = None) -> str:
        page = self.by_title.get(title)
        shown = alias if alias is not None else title
        if page is None:
            return f"[[{title}]]" if alias is None else f"[[{title}|{alias}]]"
        return f"[[{page.permalink}|{shown}]]"

    def _block_embed(self, match: re.Match[str]) -> str:
        target = self.blocks.get(match.group(1))
        if target is None:
            return match.group(0)
        if not target.single_line:
            return f"![[{target.permalink}]]"
        return f"![[{target.permalink}#^{target.anchor}]]"

    def _page_embed(self, match: re.Match[str]) -> str:
        page = self.by_title.get(match.group(1))
        return f"![[{page.permalink}]]" if page else f"![[{match.group(1)}]]"

    def _aliased_block(self, match: re.Match[str]) -> str:
        target = self.blocks.get(match.group(2))
        if target is None:
            return match.group(0)
        if not target.single_line:
            return f"[[{target.permalink}|{match.group(1)}]]"
        return f"[[{target.permalink}#^{target.anchor}|{match.group(1)}]]"

    def _aliased_page(self, match: re.Match[str]) -> str:
        return self._page_link(match.group(2), alias=match.group(1))

    def _block_ref(self, match: re.Match[str]) -> str:
        # Roam shows a referenced block in place: an embed of its anchor.
        # A "((text))" that is nobody's uid stays as it was.
        target = self.blocks.get(match.group(1))
        if target is None:
            return match.group(0)
        if not target.single_line:
            return f"[[{target.permalink}|{target.title}]]"
        return f"![[{target.permalink}#^{target.anchor}]]"


def _close_fences(text: str) -> str:
    """A closing code fence on a line of its own, as Markdown wants it."""
    return _CLOSING_FENCE_RE.sub(lambda match: f"{match.group(1)}\n```", text)


def _outside_components(text: str, transform: Any) -> str:
    """Apply ``transform`` outside balanced ``{{…}}`` components."""
    out: list[str] = []
    start = 0
    position = 0
    while True:
        opening = text.find("{{", position)
        if opening < 0:
            break
        depth = 0
        index = opening
        end = -1
        while index < len(text) - 1:
            pair = text[index : index + 2]
            if pair == "{{":
                depth += 1
                index += 2
                continue
            if pair == "}}":
                depth -= 1
                index += 2
                if depth == 0:
                    end = index
                    break
                continue
            index += 1
        if end < 0:
            break
        # A third closing brace belongs to the component ({{query: {…}}}).
        while end < len(text) and text[end] == "}":
            end += 1
        out.append(transform(text[start:opening]))
        out.append(text[opening:end])
        start = position = end
    out.append(transform(text[start:]))
    return "".join(out)


def _attribute(text: str) -> str:
    """``name:: value`` → ``[name] value`` (an observation) when the name is
    a valid category (format spec §5.1) and the value is not empty."""
    if "\n" in text:
        return text
    match = _ATTRIBUTE_RE.match(text)
    if match is None:
        return text
    name, value = match.group("name").strip(), match.group("value").strip()
    if not value or not _CATEGORY_RE.match(name) or _NOT_A_CATEGORY_RE.match(name):
        return text
    return f"[{name.lower()}] {value}"


def _walk(page: Mapping[str, Any]) -> Iterator[Mapping[str, Any]]:
    """Every block of a page, depth first (iterative)."""
    stack: list[Any] = list(reversed(page.get("children") or []))
    while stack:
        block = stack.pop()
        if not isinstance(block, dict):
            continue
        yield block
        children = block.get("children")
        if isinstance(children, list):
            stack.extend(reversed(children))


def _has_text(page: Mapping[str, Any]) -> bool:
    return any(
        isinstance(block.get("string"), str) and block["string"].strip() for block in _walk(page)
    )


def _latest_edit(page: Mapping[str, Any]) -> int | float | None:
    """The page's last change: the newest ``edit-time`` of the page or any block."""
    times = [page.get("edit-time"), *(block.get("edit-time") for block in _walk(page))]
    valid = [
        value for value in times if isinstance(value, int | float) and not isinstance(value, bool)
    ]
    return max(valid) if valid else None


def _title_path(title: str) -> str:
    """A Roam namespace (``roam/css``) becomes folders, like Roam shows it."""
    segments = [segment.strip() for segment in title.split("/") if segment.strip()]
    return "/".join(segments) or "untitled"


def _anchor(uid: str) -> str:
    """A block anchor id (§5.4: letters, digits, ``-``, at most 32) for a uid."""
    if _ANCHOR_RE.match(uid):
        return uid
    return "r" + hashlib.sha256(uid.encode()).hexdigest()[:12]


SOURCE = RoamSource()


__all__ = ["LABEL", "NAME", "SOURCE", "RoamSource"]
