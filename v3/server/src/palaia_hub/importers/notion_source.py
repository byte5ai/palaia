"""Notion "Markdown & CSV" exports — the pages (#740).

Format rules, from Notion's help (notion.com/help/export-your-content) and
a real export in obsidianmd/obsidian-importer (tests/notion/
Notion.Test.Export.zip at fa9444a; the importer's ID regexes in
src/formats/notion/notion-utils.ts):

- every page is ``<Title> <32 hex>.md``; its subpages and a database's row
  pages sit in a folder ``<Title> <32 hex>/``; a database is
  ``<Title> <32 hex>.csv`` (plus ``_all.csv``); the export root may be a
  folder ``Export-<uuid>/``;
- a page starts with ``# <Title>`` (the file name may be cut short, so the
  heading is the better title); a database row page lists its properties
  as ``Key: Value`` lines after the heading;
- links between pages are URL-encoded relative paths
  (``[Sub](Page%20<id>/Sub%20<id>.md)``); callouts come as HTML.

Mapping: one note per page, titled by its heading, at a permalink built
from the path with every ID stripped (the identity stays the full path, so
two pages of the same name stay apart); links between imported pages
become wikilinks. Database tables (``.csv``) are not pages: the row pages
are imported, the table itself is reported. Row properties stay in the
body as Notion wrote them.
"""

from __future__ import annotations

import re
from collections.abc import Iterator, Sequence

from .items import SourceItem
from .markdown import (
    NOT_A_NOTE_REASON,
    Doc,
    MarkdownSource,
    first_heading,
    in_hidden_folder,
    is_markdown,
    markdown_doc,
    stem,
)
from .models import ImportOptions, SkippedItem

#: A name ending in Notion's page ID: a space (or dash) and 32 hex digits
#: (``stripNotionId`` in the Obsidian importer: ``/[ -]?[a-z0-9]{32}(\.|$)/``).
NOTION_ID_RE = re.compile(r"^(?P<name>.*?)[ -](?P<id>[0-9a-fA-F]{32})$")
#: The export's root folder (notion.ts in the Obsidian importer).
EXPORT_ROOT_RE = re.compile(r"^Export-[0-9a-f]{8}(?:-[0-9a-f]{4}){3}-[0-9a-f]{12}$", re.IGNORECASE)

SCORE = 90

CSV_REASON = (
    "Notion database table (CSV); its row pages are imported as notes, the table "
    "itself is not (databases are a separate importer, issue #743)"
)
HTML_REASON = "Notion export index page (HTML), not a page"


def strip_id(name: str) -> str:
    """``Page 2a88…0d93`` → ``Page``; a name without an ID is unchanged."""
    match = NOTION_ID_RE.match(name)
    return match.group("name").strip() if match and match.group("name").strip() else name


def display_path(path: str) -> str:
    """``path`` with the export root and every Notion ID removed."""
    parts = path.split("/")
    if len(parts) > 1 and EXPORT_ROOT_RE.match(parts[0]):
        parts = parts[1:]
    folders = [strip_id(part) for part in parts[:-1]]
    name = parts[-1]
    suffix = name[len(stem(name)) :]
    return "/".join([*folders, strip_id(stem(name)) + suffix])


def has_notion_id(path: str) -> bool:
    parts = path.split("/")
    return any(NOTION_ID_RE.match(part) for part in parts[:-1]) or bool(
        NOTION_ID_RE.match(stem(parts[-1]))
    )


class NotionSource(MarkdownSource):
    name = "notion"
    label = "Notion export"

    def wants(self, path: str) -> bool:
        return not in_hidden_folder(path)

    def detect(self, items: Sequence[SourceItem]) -> int:
        pages = [item for item in items if item.suffix in (".md", ".csv")]
        return SCORE if any(has_notion_id(item.path) for item in pages) else 0

    def collect(
        self, items: Sequence[SourceItem], options: ImportOptions
    ) -> Iterator[Doc | SkippedItem]:
        for item in items:
            if item.suffix == ".csv":
                yield SkippedItem(item.path, CSV_REASON)
                continue
            if item.suffix == ".html":
                yield SkippedItem(item.path, HTML_REASON)
                continue
            if not is_markdown(item.path):
                yield SkippedItem(item.path, NOT_A_NOTE_REASON)
                continue
            readable = display_path(item.path)
            yield markdown_doc(
                item,
                title_from_heading=True,
                default_title=stem(readable),
                display_path=readable,
                link_names=[stem(readable)],
            )


SOURCE = NotionSource()


__all__ = ["SOURCE", "NotionSource", "display_path", "first_heading", "strip_id"]
