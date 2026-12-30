"""Import a Notion workspace or page from its "Markdown & CSV" export.

Format sources:

- Notion Help, "Export your content" (notion.com/help/export-your-content):
  "Markdown & CSV" exports every non-database page as a Markdown file and a
  full-page database as a CSV file with a Markdown file per row (a
  sub-page); "Create folders for subpages" nests sub-pages in folders;
  callout blocks come out as HTML; a database exports its current or its
  default view;
- real exports published as converter test data:
  github.com/marph91/jimmy-test-data ``test_data/notion/`` (exports from
  2024-01 and 2026-10) and github.com/AppFlowy-IO/AppFlowy-Collab
  ``collab/tests/importer/asset/multi_part_zip.zip`` (2024-10), read as
  format evidence only. They show:

  - every page file is ``<title> <32 hex id>.md``; a database is
    ``<name> <id>.csv`` (the exported view) plus ``<name> <id>_all.csv``
    (every row), UTF-8 with a byte-order mark; its rows are
    ``<name> <id>/<row> <id>.md`` (2024) or ``<name>/<row> <id>.md``
    (2026, folders without ids); a 2026 export also writes
    ``<name> <id>.md`` for the database itself, linking its CSV;
  - a page starts with ``# <title>``; a database row continues with one
    ``Property: value`` line per non-empty property, then a blank line,
    then the page body;
  - links between pages are relative, URL-encoded Markdown links
    (``[Sub page](Root%20Page%20<id>/Sub%20page%20<id>.md)``); a relation
    property reads ``Title (relative/path.md), Title (…)``; a page left out
    of the export is linked as ``https://www.notion.so/…-<id>?pvs=21``;
  - dates read ``September 17, 2024 1:52 PM`` / ``November 7, 2022``, a
    range ``April 23, 2024 → May 22, 2024``, without a time zone;
  - zip entries all carry the export time, so a file's mtime is no page
    time; a 2024 export is a zip holding ``Export-<uuid>-Part-<n>.zip``
    (the loader reads the parts as one export);
  - every file of an export sits in one folder ``Export-<uuid>/`` (2024 and
    2026), the table of contents ``index.html`` too (2024). A zip's single
    top folder is dropped by the loader, but unpacking the zip into a folder
    of its name (the usual "Extract all") or zipping that folder again puts
    it one level further in.

The Obsidian importer's rules for the id suffix (strip ``[ -]?[a-z0-9]{32}``)
and for the export folder (``stripSyntheticNotionExportRoot``: drop an
``Export-<uuid>`` folder every file sits in; github.com/obsidianmd/
obsidian-importer, MIT) were read as a cross-check.

Identity is the Notion id (``key="notion:<id>"``), and the permalink comes
from the path with every id and the ``Export-<uuid>/`` folder stripped, so
the same page keeps its permalink across exports, export layouts and the
ways an export is unpacked.
"""

from __future__ import annotations

import csv
import io
import posixpath
import re
from collections.abc import Iterable, Iterator, Mapping, Sequence
from dataclasses import dataclass, field, replace
from typing import Any
from urllib.parse import unquote, urlsplit

from .compose import build_item, import_permalink, nfc
from .items import ATTACHMENT_REASON, SourceItem, path_sort_key
from .markup import outside_code
from .models import ImportOptions, MappedNote, SkippedItem
from .timestamps import SourceTimes, source_times

NAME = "notion"
LABEL = "Notion (Markdown & CSV export)"

#: ``<name> <32 hex id>`` with an optional ``_all`` (the every-row CSV).
_ID_STEM_RE = re.compile(r"^(?P<name>.*?) (?P<id>[0-9a-f]{32})(?P<all>_all)?$")
_ID_ANYWHERE_RE = re.compile(r"(?<![0-9a-f])([0-9a-f]{32})(?![0-9a-f])")
#: The folder Notion puts a whole export in: ``Export-<uuid>``.
_EXPORT_ROOT_RE = re.compile(r"^Export-[0-9a-f]{8}(?:-[0-9a-f]{4}){3}-[0-9a-f]{12}$", re.IGNORECASE)
#: A Markdown link or image; the destination may hold one level of parentheses.
_LINK_RE = re.compile(r"(?P<bang>!?)\[(?P<text>[^\[\]\n]*)\]\((?P<url>(?:[^()\s]|\([^()\s]*\))+)\)")
_PROPERTY_LINE_RE = re.compile(r"^(?P<key>[^:\n]{1,100}):(?: (?P<value>.*))?$")
#: One relation value: ``Title (relative/path.md)``.
_RELATION_RE = re.compile(r"^(?P<title>[^()]*?) \((?P<url>[^()\s]+\.(?:md|csv))\)$")
_RELATION_SPLIT_RE = re.compile(r"(?<=\.md\)), |(?<=\.csv\)), ")
#: Relation types (format spec §5.2): ``lc-word { "_" lc-word }``.
_BARE_TYPE_RE = re.compile(r"^[a-z]+(?:_[a-z]+)*$")
#: ``September 17, 2024 1:52 PM`` / ``November 7, 2022`` (US English, as
#: exported; read without the locale, which ``strptime`` would consult).
_DATE_RE = re.compile(
    r"^(?P<month>[A-Z][a-z]+) (?P<day>\d{1,2}), (?P<year>\d{4})"
    r"(?: (?P<hour>\d{1,2}):(?P<minute>\d{2}) (?P<ampm>AM|PM))?$"
)
_MONTHS = {
    name: number
    for number, name in enumerate(
        (
            "January",
            "February",
            "March",
            "April",
            "May",
            "June",
            "July",
            "August",
            "September",
            "October",
            "November",
            "December",
        ),
        start=1,
    )
}

#: Property names read as the page's creation / last-edit time (Notion's
#: own names for those property types, and names templates use). The user
#: can name others with ``--option created_property=…`` /
#: ``--option updated_property=…``.
CREATED_PROPERTIES = frozenset(
    {"created", "created time", "created at", "created on", "date created", "creation date"}
)
UPDATED_PROPERTIES = frozenset(
    {
        "last edited time",
        "last edited",
        "last edited on",
        "edited",
        "updated",
        "updated at",
        "last updated",
        "modified",
        "last modified",
    }
)
#: A property whose comma-separated values become the note's tags.
TAG_PROPERTIES = frozenset({"tags", "tag"})


def split_id(stem: str) -> tuple[str, str | None, bool]:
    """``("Name", "<id>", is_all)`` for ``Name <id>`` / ``Name <id>_all``."""
    match = _ID_STEM_RE.match(stem)
    if match is None:
        return stem, None, False
    return match.group("name"), match.group("id"), bool(match.group("all"))


def _stem(name: str) -> tuple[str, str]:
    base, dot, suffix = name.rpartition(".")
    return (base, f".{suffix.lower()}") if dot and base else (name, "")


def _has_notion_id(item: SourceItem) -> bool:
    stem, suffix = _stem(item.name)
    return suffix in (".md", ".csv") and split_id(stem)[1] is not None


@dataclass
class _Database:
    folder: str
    name: str
    notion_id: str | None
    csvs: list[SourceItem] = field(default_factory=list)
    chosen: SourceItem | None = None
    #: The CSV's header; its rows are read again when the database's note is
    #: written (:func:`_rows`), so no export sits in memory whole.
    header: list[str] = field(default_factory=list)
    unreadable: str | None = None
    #: Its CSVs the loader could not read (over the size cap, say): path,
    #: reason and whether it is the one with every row (``_all``).
    unread: list[tuple[str, str, bool]] = field(default_factory=list)
    page: _Page | None = None
    row_pages: list[_Page] = field(default_factory=list)
    key: str = ""
    display_path: str = ""
    permalink: str = ""

    @property
    def csv_name(self) -> str:
        """The file name of the CSV that holds its rows."""
        if self.chosen is not None:
            return self.chosen.name
        return posixpath.basename(self.unread[0][0]) if self.unread else self.csvs[0].name

    @property
    def row_folders(self) -> set[str]:
        """Where its row pages sit: ``<name> <id>/`` (2024) or ``<name>/`` (2026)."""
        names = {self.name}
        if self.notion_id:
            names.add(f"{self.name} {self.notion_id}")
        return {posixpath.join(self.folder, name) if self.folder else name for name in names}


@dataclass
class _Page:
    """What the mapping keeps of a page until it is written: its place and
    title, never its text (read again by :func:`_split_page`)."""

    item: SourceItem
    title: str
    notion_id: str | None
    key: str
    display_path: str
    permalink: str
    database: _Database | None = None


class NotionSource:
    """Notion "Markdown & CSV" exports as an :class:`~.registry.ImportSource`."""

    name = NAME
    label = LABEL
    #: A note app: the whole folder is its notes (registry: ``note_vault``).
    note_vault = True

    def wants(self, path: str) -> bool:
        # The export's table of contents, not a page: index.html at the top
        # or in the Export-<uuid> folder the export sits in.
        folder, _, name = path.rpartition("/")
        return name != "index.html" or bool(folder and not _EXPORT_ROOT_RE.match(folder))

    def detect(self, items: Sequence[SourceItem]) -> int:
        # "<title> <32 hex id>.md|.csv" is a naming only Notion writes.
        named = [item for item in items if item.suffix in (".md", ".csv")]
        with_id = sum(1 for item in named if _has_notion_id(item))
        if not with_id:
            return 0
        return 100 if with_id * 2 >= len(named) else 30

    def map(
        self, items: Sequence[SourceItem], options: ImportOptions
    ) -> Iterator[MappedNote | SkippedItem]:
        return _ExportMapper(items, options).run()


class _ExportMapper:
    def __init__(self, items: Sequence[SourceItem], options: ImportOptions) -> None:
        self.options = options
        self.items = sorted(items, key=lambda item: path_sort_key(item.path))
        self.root = export_root(item.path for item in self.items)
        self.skipped: dict[str, SkippedItem] = {}
        self.databases: list[_Database] = []
        self.pages: list[_Page] = []
        self.by_path: dict[str, str] = {}
        self.page_ids: dict[str, str] = {}
        self.database_ids: dict[str, str] = {}
        self.titles: dict[str, str] = {}
        self.created_names = _names(options.extra.get("created_property"), CREATED_PROPERTIES)
        self.updated_names = _names(options.extra.get("updated_property"), UPDATED_PROPERTIES)
        self._collect()

    # -- structure ----------------------------------------------------------

    def _collect(self) -> None:
        groups: dict[tuple[str, str], _Database] = {}
        for item in self.items:
            stem, suffix = _stem(item.name)
            if suffix == ".csv":
                name, notion_id, _ = split_id(stem)
                folder = posixpath.dirname(item.path)
                group = groups.setdefault(
                    (folder, notion_id or name), _Database(folder, name, notion_id)
                )
                group.csvs.append(item)
            elif suffix == ".html":
                self.skipped[item.path] = SkippedItem(
                    item.path,
                    'an HTML page: this importer reads Notion\'s "Markdown & CSV" export; '
                    "export the workspace again in that format",
                )
            elif suffix != ".md":
                # A file attached to a page; text attachments reach the
                # source, binary ones were already reported by the loader.
                self.skipped[item.path] = SkippedItem(item.path, ATTACHMENT_REASON)
        # A CSV the loader left out (over the size cap) still names its
        # database: its page waits until the CSV can be read (rc16 review).
        for path, reason in self.options.unread.items():
            stem, suffix = _stem(posixpath.basename(path))
            if suffix != ".csv":
                continue
            name, notion_id, full = split_id(stem)
            folder = posixpath.dirname(path)
            group = groups.setdefault(
                (folder, notion_id or name), _Database(folder, name, notion_id)
            )
            group.unread.append((path, reason, full))
        for database in groups.values():
            self._read_database(database)
            self.databases.append(database)
        by_db_id = {db.notion_id: db for db in self.databases if db.notion_id}
        by_folder = {folder: db for db in self.databases if db.csvs for folder in db.row_folders}
        for item in self.items:
            if _stem(item.name)[1] != ".md":
                continue
            page = self._page(item)
            own = by_db_id.get(page.notion_id) if page.notion_id else None
            if own is not None and own.page is None:
                own.page = page
            parent = by_folder.get(posixpath.dirname(item.path))
            if parent is not None and parent is not own:
                page.database = parent
                parent.row_pages.append(page)
            self.pages.append(page)
        # A database none of whose CSVs was read, and without a page: no
        # note to write (the loader reported the CSV).
        self.databases = [db for db in self.databases if db.csvs or db.page is not None]
        for database in self.databases:
            if database.page is not None:
                database.key = database.page.key
                database.display_path = database.page.display_path
                database.permalink = database.page.permalink
            else:
                anchor = database.chosen or database.csvs[0]
                local = self._local(anchor.path)
                database.key = f"notion:{database.notion_id}" if database.notion_id else local
                database.display_path = _display_path(local)
                database.permalink = import_permalink(NAME, database.display_path, key=database.key)
            for item in database.csvs:
                self.by_path[nfc(item.path)] = database.permalink
            if database.notion_id:
                self.database_ids[database.notion_id] = database.permalink
            self.titles[database.permalink] = (
                database.page.title if database.page else database.name
            )
        for page in self.pages:
            self.by_path[nfc(page.item.path)] = page.permalink
            if page.notion_id:
                self.page_ids.setdefault(page.notion_id, page.permalink)
            self.titles[page.permalink] = page.title

    def _read_database(self, database: _Database) -> None:
        missing = [entry for entry in database.unread if entry[2]] or (
            database.unread if not database.csvs else []
        )
        if missing:
            # Its CSV with every row was not read: the rows are not complete.
            path, reason, _ = missing[0]
            database.unreadable = f"its CSV {posixpath.basename(path)!r} was not read ({reason})"
        if not database.csvs:
            return
        full = [item for item in database.csvs if split_id(_stem(item.name)[0])[2]]
        database.chosen = full[0] if full else database.csvs[0]
        for item in database.csvs:
            if item is not database.chosen:
                self.skipped[item.path] = SkippedItem(
                    item.path,
                    f"a filtered view of the Notion database {database.name!r}; its rows are "
                    f"imported from {database.chosen.name!r}, which holds every row",
                )
        if database.unreadable:
            return
        try:
            database.header = _header(database.chosen)
        except csv.Error as exc:
            database.unreadable = f"the CSV cannot be read ({exc})"

    def _page(self, item: SourceItem) -> _Page:
        stem = _stem(item.name)[0]
        name, notion_id, _ = split_id(stem)
        heading, _body = _split_page(item)
        local = self._local(item.path)
        key = f"notion:{notion_id}" if notion_id else local
        display = _display_path(local)
        return _Page(
            item=item,
            title=heading or name,
            notion_id=notion_id,
            key=key,
            display_path=display,
            permalink=import_permalink(NAME, display, key=key),
        )

    def _local(self, path: str) -> str:
        """``path`` inside the export: without its ``Export-<uuid>/`` folder."""
        return path[len(self.root) :] if self.root else path

    # -- mapping --------------------------------------------------------------

    def run(self) -> Iterator[MappedNote | SkippedItem]:
        own_databases = {db.page.item.path: db for db in self.databases if db.page is not None}
        pages = {page.item.path: page for page in self.pages}
        databases = {item.path: db for db in self.databases for item in db.csvs}
        for item in self.items:
            if item.path in self.skipped:
                yield self.skipped[item.path]
            elif item.path in pages:
                own = own_databases.get(item.path)
                if own is not None and own.unreadable:
                    # Without its rows the page would look complete, and a
                    # later import with a readable CSV would skip it.
                    yield SkippedItem(
                        item.path,
                        f"the page of the Notion database {own.name!r}, whose rows are in "
                        f"{own.csv_name!r}, which cannot be read; not imported without its "
                        f"rows",
                    )
                else:
                    yield self._page_note(pages[item.path], own)
            elif item.path in databases:
                database = databases[item.path]
                if item is not (database.chosen or database.csvs[0]):
                    continue  # reported as a filtered view
                if database.unreadable:
                    yield SkippedItem(item.path, database.unreadable)
                elif database.page is None:
                    yield self._database_note(database)
                # else: merged into its page

    def _page_note(self, page: _Page, own_database: _Database | None) -> MappedNote:
        _heading, body = _split_page(page.item)
        properties: dict[str, str] = {}
        #: What the row says in its properties, for the digest: neither its
        #: times (the export's bookkeeping) nor its relations (links in the
        #: body, which count by their target).
        said: dict[str, str] | None = None
        relations: list[str] = []
        raw_properties: dict[str, str] = {}
        if page.database is not None:
            raw_properties, body = _split_properties(body, page.database.header)
            said = {}
            times = self.created_names | self.updated_names
            for key, value in raw_properties.items():
                plain, links = self._relation_value(value, page.item.path)
                properties[key] = plain
                if not links and key.strip().lower() not in times:
                    said[key] = plain
                relations.extend(
                    f"- {_relation_type(key)} {_wikilink(target, title)}" for target, title in links
                )
            database = page.database.permalink
            relations.insert(0, f"- part_of {_wikilink(database, self.titles[database])}")
        body = self._rewrite_links(body, page.item.path)
        if own_database is not None:
            body = self._embed_database(body, page.permalink, own_database)
        if relations:
            body = "\n".join(relations) + ("\n\n" + body if body.strip() else "")
        frontmatter: dict[str, Any] = {}
        tags: list[str] = []
        if properties:
            frontmatter["properties"] = properties
            for key, value in properties.items():
                if key.strip().lower() in TAG_PROPERTIES and value.strip():
                    tags.extend(tag.strip() for tag in value.split(",") if tag.strip())
        return build_item(
            NAME,
            label=LABEL,
            path=page.item.path,
            key=page.key,
            display_path=page.display_path,
            title=page.title,
            body=outside_code(body, lambda segment: _LINK_RE.sub(_image, segment)),
            content=body,  # with its images: a new one is a change of the page
            options=self.options,
            tags=tags,
            frontmatter=frontmatter or None,
            times=self._times(page.item, raw_properties),
            properties=said,
        )

    def _database_note(self, database: _Database) -> MappedNote:
        anchor = database.chosen or database.csvs[0]
        return build_item(
            NAME,
            label=LABEL,
            path=anchor.path,
            key=database.key,
            display_path=database.display_path,
            title=database.name,
            body=self._database_block(database),
            options=self.options,
            times=self._times(anchor, {}),
        )

    def _embed_database(self, body: str, own: str, database: _Database) -> str:
        """A 2026 database page links its own CSV; the table takes that place."""
        block = self._database_block(database)
        self_link = re.compile(rf"^\[\[{re.escape(own)}(?:\|[^\]]*)?\]\]$")
        lines = body.split("\n")
        placed = False
        out: list[str] = []
        for line in lines:
            if self_link.match(line.strip()):
                if not placed:
                    out.append(block)
                    placed = True
                continue
            out.append(line)
        if not placed:
            out.extend(["", block] if any(line.strip() for line in out) else [block])
        return "\n".join(out).strip("\n")

    def _database_block(self, database: _Database) -> str:
        rows = _rows(database.chosen or database.csvs[0])
        count = len(rows)
        parts = [f"Notion database, {count} row{'' if count == 1 else 's'}."]
        if database.row_pages:
            pages = sorted(database.row_pages, key=lambda page: path_sort_key(page.item.path))
            parts.append("\n".join(f"- {_wikilink(page.permalink, page.title)}" for page in pages))
        if database.header:
            width = max([len(database.header), *(len(row) for row in rows)])
            header = database.header + [""] * (width - len(database.header))
            folder = posixpath.dirname((database.chosen or database.csvs[0]).path)
            table = [_table_row(header), _table_row(["---"] * width)]
            for row in rows:
                cells = [self._relation_value(cell, folder, base_is_folder=True)[0] for cell in row]
                table.append(_table_row(cells + [""] * (width - len(cells))))
            parts.append("\n".join(table))
        return "\n\n".join(parts)

    # -- values and links ------------------------------------------------------

    def _relation_value(
        self, value: str, base: str, *, base_is_folder: bool = False
    ) -> tuple[str, list[tuple[str, str]]]:
        """``Title (path.md), …`` → (``"Title, …"``, [(permalink, title)])."""
        parts = _RELATION_SPLIT_RE.split(value.strip())
        matches = [_RELATION_RE.match(part) for part in parts]
        if not value.strip() or not all(matches):
            return value, []
        folder = base if base_is_folder else posixpath.dirname(base)
        titles: list[str] = []
        links: list[tuple[str, str]] = []
        for match in matches:
            assert match is not None
            title = match.group("title").strip()
            titles.append(title)
            target = self._resolve(match.group("url"), folder)
            if target is not None:
                links.append((target, title or self.titles.get(target, "")))
        return ", ".join(titles), links

    def _rewrite_links(self, body: str, path: str) -> str:
        folder = posixpath.dirname(path)

        def link(match: re.Match[str]) -> str:
            if match.group("bang"):
                return match.group(0)  # an image: an attachment (:func:`_image`)
            text = match.group("text").strip()
            target = self._resolve(match.group("url"), folder)
            if target is None:
                return match.group(0)
            return _wikilink(target, text or self.titles.get(target, ""))

        return outside_code(body, lambda segment: _LINK_RE.sub(link, segment))

    def _resolve(self, url: str, folder: str) -> str | None:
        """The permalink a link points to, or ``None`` when it leaves the export."""
        parts = urlsplit(url)
        if parts.scheme or parts.netloc:
            if parts.netloc.endswith(("notion.so", "notion.site")):
                # A page outside the exported files, linked by its id.
                found = _ID_ANYWHERE_RE.findall(parts.path.replace("-", ""))
                if not found:
                    return None
                return self.page_ids.get(found[-1]) or self.database_ids.get(found[-1])
            return None
        target = unquote(parts.path)
        if not target:
            return None
        joined = nfc(posixpath.normpath(posixpath.join(folder, target)))
        if joined in self.by_path:
            return self.by_path[joined]
        # Notion encodes some characters and not others; the id decides. A
        # CSV link only reaches a database: a database page shares its CSV's
        # id, and a CSV missing from the export must not resolve to it.
        stem, suffix = _stem(posixpath.basename(target))
        notion_id = split_id(stem)[1]
        if notion_id is None:
            return None
        if suffix == ".csv":
            return self.database_ids.get(notion_id)
        return self.page_ids.get(notion_id) or self.database_ids.get(notion_id)

    def _times(self, item: SourceItem, properties: Mapping[str, str]) -> SourceTimes:
        created = _time_property(properties, self.created_names)
        updated = _time_property(properties, self.updated_names)
        times = source_times(
            # Every file in a Notion export carries the export time.
            replace(item, mtime=None),
            tool_created=(created[0], created[2]) if created else None,
            tool_updated=(updated[0], updated[2]) if updated else None,
        )
        # Keep Notion's own text as the original of a zone-less time.
        if created and times.created and times.created.origin == f"tool:{created[0]}":
            times = replace(times, created=replace(times.created, original=created[1]))
        if updated and times.updated and times.updated.origin == f"tool:{updated[0]}":
            times = replace(times, updated=replace(times.updated, original=updated[1]))
        return times


def _names(option: str | None, defaults: frozenset[str]) -> frozenset[str]:
    if option and option.strip():
        return frozenset({option.strip().lower()})
    return defaults


def _time_property(
    properties: Mapping[str, str], names: frozenset[str]
) -> tuple[str, str, str] | None:
    """``(property, raw text, ISO value or raw text)`` of the first match."""
    for key, value in properties.items():
        if key.strip().lower() in names and value.strip():
            raw = value.strip()
            return key, raw, _notion_date(raw) or raw
    return None


def _notion_date(raw: str) -> str | None:
    """``September 17, 2024 1:52 PM`` → ``2024-09-17T13:52:00`` (no zone:
    Notion exports none); the start of a range ``A → B``."""
    start = raw.split(" → ", 1)[0].strip()
    match = _DATE_RE.match(start)
    if match is None or match.group("month") not in _MONTHS:
        return None
    month = _MONTHS[match.group("month")]
    day, year = int(match.group("day")), int(match.group("year"))
    if match.group("hour") is None:
        return f"{year:04d}-{month:02d}-{day:02d}"
    hour = int(match.group("hour")) % 12 + (12 if match.group("ampm") == "PM" else 0)
    return f"{year:04d}-{month:02d}-{day:02d}T{hour:02d}:{match.group('minute')}:00"


def _split_page(item: SourceItem) -> tuple[str | None, str]:
    """A page's ``# <title>`` (``None`` without one) and the text after it."""
    lines = item.text.lstrip("﻿").replace("\r\n", "\n").split("\n")
    heading: str | None = None
    start = 0
    for index, line in enumerate(lines):
        if not line.strip():
            continue
        if line.startswith("# "):
            heading = line[2:].strip() or None
            start = index + 1
        break
    return heading, "\n".join(lines[start:]).strip("\n")


def _csv(item: SourceItem) -> list[list[str]]:
    """Every line of a database CSV (raises :class:`csv.Error`)."""
    return list(csv.reader(io.StringIO(item.text.lstrip("﻿"))))


def _header(item: SourceItem) -> list[str]:
    rows = _csv(item)
    return rows[0] if rows else []


def _rows(item: SourceItem) -> list[list[str]]:
    """The non-empty rows below the header (the CSV was read once already)."""
    return [row for row in _csv(item)[1:] if row]


def _split_properties(body: str, header: Sequence[str]) -> tuple[dict[str, str], str]:
    """The ``Property: value`` block a database row starts with, and the rest.

    It is the first paragraph after the title, every line of it a property
    line, at least one of them naming a column of the database's CSV — so
    a row whose body begins with prose like "Note: …" keeps that prose.
    """
    lines = body.split("\n")
    block: list[str] = []
    for line in lines:
        if not line.strip():
            break
        block.append(line)
    matches = [_PROPERTY_LINE_RE.match(line) for line in block]
    columns = {column.strip() for column in header}
    if (
        not block
        or not all(matches)
        or not any(match.group("key").strip() in columns for match in matches if match)
    ):
        return {}, body
    properties = {
        match.group("key").strip(): (match.group("value") or "").strip()
        for match in matches
        if match is not None
    }
    return properties, "\n".join(lines[len(block) :]).strip("\n")


def _relation_type(key: str) -> str:
    """A property name as a relation type: ``Is Blocking`` → ``is_blocking``;
    a name that cannot be one is quoted (format spec §5.2)."""
    bare = re.sub(r"[\s-]+", "_", key.strip().lower())
    if _BARE_TYPE_RE.match(bare):
        return bare
    return '"' + key.strip().replace('"', "'") + '"'


def _image(match: re.Match[str]) -> str:
    """An image the export holds beside the page, named instead of shown: it
    is not imported, so its link would lead nowhere. Its caption stays."""
    url = urlsplit(match.group("url"))
    if not match.group("bang") or url.scheme or url.netloc:
        return match.group(0)
    name = unquote(url.path).rsplit("/", 1)[-1]
    caption = match.group("text").strip()
    line = f"(attachment not imported: {name})"
    return line if caption in ("", name) else f"{caption} {line}"


def _wikilink(permalink: str, text: str) -> str:
    """``[[permalink|text]]``; without the display part when the text has
    none, or brackets or a pipe a wikilink cannot carry."""
    shown = " ".join(text.split())
    if not shown or any(char in shown for char in "[]|"):
        return f"[[{permalink}]]"
    return f"[[{permalink}|{shown}]]"


def export_root(paths: Iterable[str]) -> str:
    """``Export-<uuid>/`` when every path sits in that one folder, else ``""``.

    Only a folder named the way Notion names its export folder, and only
    when nothing lies beside it.
    """
    root: str | None = None
    for path in paths:
        top, slash, _ = path.partition("/")
        if not slash or not _EXPORT_ROOT_RE.match(top) or root not in (None, top):
            return ""
        root = top
    return f"{root}/" if root else ""


def _display_path(path: str) -> str:
    """The export path with every Notion id stripped: the readable place."""
    parts = path.split("/")
    folders = [split_id(part)[0] for part in parts[:-1]]
    stem, _ = _stem(parts[-1])
    return "/".join([*folders, f"{split_id(stem)[0]}.md"])


def _table_row(cells: Sequence[str]) -> str:
    cleaned = [" ".join(cell.split()).replace("|", "\\|") for cell in cells]
    return "| " + " | ".join(cleaned) + " |"


SOURCE = NotionSource()


__all__ = [
    "CREATED_PROPERTIES",
    "LABEL",
    "NAME",
    "SOURCE",
    "TAG_PROPERTIES",
    "UPDATED_PROPERTIES",
    "NotionSource",
    "export_root",
    "split_id",
]
