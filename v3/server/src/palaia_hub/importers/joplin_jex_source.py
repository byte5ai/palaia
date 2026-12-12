"""Import a Joplin JEX export, unpacked, or Joplin's RAW export directory (#743).

A JEX file is a tar archive of Joplin's own item files; the RAW export
("RAW - Joplin Export Directory", ``joplin export --format raw <dir>``)
writes the same files into a folder. The import reads the folder: a JEX
is unpacked first (``tar -xf notes.jex -C notes``), because archives other
than zip are not opened by the import core.

Format rules, from laurent22/joplin (``dev``, read at 90c2641, 2026-12-11),
``packages/lib/``:

- one file ``<id>.md`` per item, ``id`` 32 hex digits; resource files as
  ``resources/<id>.<ext>`` (services/interop/InteropService_Exporter_Raw.ts;
  InteropService_Exporter_Jex.ts tars that folder);
- an item file is ``title``, a blank line, the body, a blank line, then
  one ``key: value`` line per property, ``type_`` last; reading starts at
  the end and stops at the first blank line, the first line of what is
  left is the title and the body starts two lines further
  (models/BaseItem.ts ``serialize`` / ``unserialize``); in property
  values ``\\n`` stands for a line break, the body is verbatim;
- ``type_`` 1 is a note, 2 a notebook, 4 a resource (attachment), 5 a tag,
  6 a note–tag link (BaseModel.ts ``TYPE_*``); times are
  ``YYYY-MM-DDTHH:mm:ss.SSSZ`` in UTC; ``user_created_time`` /
  ``user_updated_time`` are the times the user sees, ``created_time`` /
  ``updated_time`` the sync times;
- a note links another item as ``:/<id>`` inside a Markdown link or image
  (``[text](:/id)``, ``![name](:/id)``, also ``:/id#anchor``);
- ``markup_language`` 2 is an HTML note (the web clipper's), 1 Markdown;
  ``encryption_applied`` 1 means the title and body sit encrypted in
  ``encryption_cipher_text``; ``deleted_time`` other than 0 is a note in
  the trash; ``is_conflict`` 1 a conflict copy.

The fixture is a real export of the Joplin terminal app 3.7.1
(``tests/fixtures/import-joplin-jex/README.md``).

Mapping: one note per Joplin note in ``imported/joplin-jex/<notebook
path>/``, identified by its Joplin id (a note moved or renamed in Joplin
keeps its palaia note); tags from the note–tag links; the user-visible
created/updated times; a link to another exported note becomes
``[[permalink|text]]``; an attachment link becomes a line naming the
attachment (attachments are not imported); an HTML note is converted to
Markdown with the ENML converter's HTML rules.
"""

from __future__ import annotations

import re
from collections.abc import Iterator, Sequence
from dataclasses import dataclass, field, replace
from typing import Any

from .compose import build_item, import_permalink
from .enml import Hooks, enml_to_markdown
from .items import SourceItem
from .markdown import clean_tags, in_hidden_folder
from .markup import outside_code
from .models import ImportOptions, MappedNote, SkippedItem
from .timestamps import normalize_time, source_times

NAME = "joplin-jex"
LABEL = "Joplin JEX or RAW export"

TYPE_NOTE = 1
TYPE_FOLDER = 2
TYPE_RESOURCE = 4
TYPE_TAG = 5
TYPE_NOTE_TAG = 6
#: Item types that carry structure, not a note of their own: read into the
#: notes they belong to.
_STRUCTURE = frozenset({TYPE_FOLDER, TYPE_RESOURCE, TYPE_TAG, TYPE_NOTE_TAG})

#: A marker only Joplin writes: an item file named by its 32-hex id.
SCORE = 100

_ID_FILE_RE = re.compile(r"(?:^|/)(?P<id>[0-9a-fA-F]{32})\.md$")
_ID_RE = re.compile(r"^[0-9a-fA-F]{32}$")
_PROPERTY_RE = re.compile(r"^(?P<key>[A-Za-z_][A-Za-z0-9_]*):(?P<value>.*)$")
_TYPE_LINE_RE = re.compile(r"(?:^|\n)type_: ?\d+\s*$")
#: ``[text](:/id)`` / ``![alt](:/id)``, optionally ``:/id#anchor``. An
#: anchor (a heading's slug) holds no ``[``: one that never closes ends where
#: the next link starts, instead of every later link scanning on to the end
#: of the text, which is quadratic in it (rc16 review).
_ITEM_LINK_RE = re.compile(
    r"(?P<bang>!?)\[(?P<text>[^\[\]\n]*)\]\(:/(?P<id>[0-9a-fA-F]{32})(?P<anchor>#[^)\s\[]*)?\)"
)
#: An HTML image tag, and the item it shows (``src=":/id"``).
_IMG_TAG_RE = re.compile(r"<img\b[^>]*>", re.IGNORECASE)
_IMG_ITEM_RE = re.compile(r"\bsrc=[\"']:/([0-9a-fA-F]{32})[\"']", re.IGNORECASE)

ENCRYPTED_REASON = (
    "encrypted with Joplin's end-to-end encryption; export again from a Joplin app "
    "that has the master password, so the export holds the decrypted note"
)
TRASH_REASON = "in Joplin's trash; restore it in Joplin and export again to import it"
CONFLICT_REASON = (
    "a conflict copy Joplin kept during sync; resolve the conflict in Joplin and export again"
)
NOT_AN_ITEM_REASON = "not a Joplin item file (no 'type_' property line at its end); not imported"
UNKNOWN_TYPE_REASON = "Joplin item of type {type} (not a note); not imported"


@dataclass(slots=True)
class JoplinItem:
    """One item file, split as Joplin's ``BaseItem.unserialize`` does."""

    path: str
    title: str
    body: str
    props: dict[str, str]

    @property
    def id(self) -> str:
        return self.props.get("id", "").lower()

    @property
    def type(self) -> int:
        try:
            return int(self.props.get("type_", ""))
        except ValueError:
            return 0

    def prop(self, key: str) -> str:
        """A property value with Joplin's ``\\n`` escapes undone."""
        value = self.props.get(key, "")
        return value.replace("\\r", "\r").replace("\\n", "\n").replace("\\\n", "\\n")

    def flag(self, key: str) -> bool:
        return self.props.get(key, "0").strip() not in {"", "0"}


def parse_item(path: str, text: str) -> JoplinItem | None:
    """Split an item file into title, body and properties, or ``None``.

    Follows ``BaseItem.unserialize``: from the last line up, every line is
    a ``key: value`` property until the first blank line; what precedes it
    is the title (first line) and the body (from the third line).
    """
    lines = text.replace("\r\n", "\n").split("\n")
    while lines and not lines[-1].strip():
        lines.pop()
    props: dict[str, str] = {}
    head: list[str] = []
    for index in range(len(lines) - 1, -1, -1):
        line = lines[index].strip()
        if not line:
            head = lines[:index]
            break
        match = _PROPERTY_RE.match(line)
        if match is None:
            return None
        props.setdefault(match.group("key"), match.group("value").strip())
    if "type_" not in props:
        return None
    title = head[0] if head else ""
    body = "\n".join(head[2:]) if len(head) > 2 else ""
    return JoplinItem(path=path, title=title, body=body, props=props)


@dataclass(slots=True)
class _Export:
    notes: list[JoplinItem] = field(default_factory=list)
    folders: dict[str, JoplinItem] = field(default_factory=dict)
    resources: dict[str, JoplinItem] = field(default_factory=dict)
    tags: dict[str, JoplinItem] = field(default_factory=dict)
    note_tags: dict[str, list[str]] = field(default_factory=dict)
    #: path -> the item, or the reason it is not imported (in path order).
    order: list[tuple[str, JoplinItem | SkippedItem]] = field(default_factory=list)


@dataclass(frozen=True, slots=True)
class _Planned:
    note: JoplinItem
    item: SourceItem
    title: str
    notebook: str
    key: str
    display_path: str
    permalink: str


class JoplinJexSource:
    """Joplin JEX (unpacked) and RAW exports as an :class:`~.registry.ImportSource`."""

    name = NAME
    label = LABEL
    #: A note app: the whole folder is its notes (registry: ``note_vault``).
    note_vault = True

    def wants(self, path: str) -> bool:
        return not in_hidden_folder(path)

    def detect(self, items: Sequence[SourceItem]) -> int:
        for item in items:
            if _ID_FILE_RE.search(item.path) and _TYPE_LINE_RE.search(item.text[-400:]):
                return SCORE
        return 0

    def map(
        self, items: Sequence[SourceItem], options: ImportOptions
    ) -> Iterator[MappedNote | SkippedItem]:
        export = _read(items)
        by_path = {item.path: item for item in items}
        plans = {plan.note.id: plan for plan in _plan(export, by_path)}
        for _path, entry in export.order:
            if isinstance(entry, SkippedItem):
                yield entry
                continue
            plan = plans[entry.id]
            yield from _map_note(plan, export, plans, options)


def _read(items: Sequence[SourceItem]) -> _Export:
    export = _Export()
    for item in sorted(items, key=lambda it: it.path):
        if not item.path.lower().endswith(".md"):
            export.order.append((item.path, SkippedItem(item.path, NOT_AN_ITEM_REASON)))
            continue
        parsed = parse_item(item.path, item.text)
        if parsed is None or not _ID_RE.match(parsed.id):
            export.order.append((item.path, SkippedItem(item.path, NOT_AN_ITEM_REASON)))
            continue
        kind = parsed.type
        if kind == TYPE_FOLDER:
            export.folders[parsed.id] = parsed
        elif kind == TYPE_RESOURCE:
            export.resources[parsed.id] = parsed
        elif kind == TYPE_TAG:
            export.tags[parsed.id] = parsed
        elif kind == TYPE_NOTE_TAG:
            note_id = parsed.props.get("note_id", "").lower()
            export.note_tags.setdefault(note_id, []).append(parsed.props.get("tag_id", "").lower())
        elif kind == TYPE_NOTE:
            reason = _not_imported(parsed)
            if reason is not None:
                export.order.append((item.path, SkippedItem(item.path, reason)))
                continue
            # A note's text is read again when it is mapped (_map_note): an
            # export of any size never sits in memory whole.
            parsed.body = ""
            export.notes.append(parsed)
            export.order.append((item.path, parsed))
        else:
            export.order.append(
                (item.path, SkippedItem(item.path, UNKNOWN_TYPE_REASON.format(type=kind)))
            )
    return export


def _not_imported(note: JoplinItem) -> str | None:
    if note.flag("encryption_applied"):
        return ENCRYPTED_REASON
    if note.flag("deleted_time"):
        return TRASH_REASON
    if note.flag("is_conflict"):
        return CONFLICT_REASON
    return None


def _notebook_path(folder_id: str, folders: dict[str, JoplinItem]) -> list[str]:
    """The notebook titles from the top down to ``folder_id`` (cycles cut)."""
    names: list[str] = []
    seen: set[str] = set()
    current = folder_id.lower()
    while current and current in folders and current not in seen:
        seen.add(current)
        folder = folders[current]
        names.append(_segment(folder.title) or "Untitled notebook")
        current = folder.props.get("parent_id", "").lower()
    return list(reversed(names))


def _segment(text: str) -> str:
    return " ".join(text.replace("/", "-").split())


def _plan(export: _Export, by_path: dict[str, SourceItem]) -> Iterator[_Planned]:
    for note in export.notes:
        title = " ".join(note.title.split()) or "Untitled"
        notebooks = _notebook_path(note.props.get("parent_id", ""), export.folders)
        display = "/".join([*notebooks, f"{_segment(title)}.md"])
        key = f"joplin:{note.id}"
        yield _Planned(
            note=note,
            item=by_path[note.path],
            title=title,
            notebook="/".join(notebooks),
            key=key,
            display_path=display,
            permalink=import_permalink(NAME, display, key=key),
        )


def _attachment(resource: JoplinItem) -> str:
    name = " ".join(resource.title.split()) or resource.prop("filename") or resource.id
    details = [name]
    mime = resource.props.get("mime", "").strip()
    if mime:
        details.append(mime)
    size = resource.props.get("size", "").strip()
    if size.isdigit():
        details.append(f"{size} bytes")
    return f"(attachment not imported: {', '.join(details)})"


def _link_text(text: str) -> str:
    return " ".join(text.replace("|", "-").split())


def _rewrite_links(body: str, export: _Export, plans: dict[str, _Planned]) -> str:
    """Point ``:/id`` links at the imported notes; name attachments."""

    def replace_link(match: re.Match[str]) -> str:
        target = match.group("id").lower()
        resource = export.resources.get(target)
        if resource is not None:
            return _attachment(resource)
        plan = plans.get(target)
        if plan is None or match.group("bang"):
            return match.group(0)
        text = _link_text(match.group("text")) or plan.title
        anchor = match.group("anchor") or ""
        return f"[[{plan.permalink}{anchor}|{text}]]"

    return outside_code(body, lambda text: _ITEM_LINK_RE.sub(replace_link, text))


def _html_body(note: JoplinItem, export: _Export, plans: dict[str, _Planned]) -> str:
    def media(_attrs: dict[str, str]) -> str:
        return ""

    def note_link(text: str, href: str) -> str | None:
        return None

    def task_group(_group: str) -> str:
        return ""

    # Joplin's HTML notes link items as src=":/id" / href=":/id": make them
    # Markdown links first, so the shared rewrite below resolves them.
    hooks = Hooks(media=media, note_link=note_link, task_group=task_group)
    return enml_to_markdown(_item_images(note.body), hooks)


def _item_images(html: str) -> str:
    """``html`` with each ``<img src=":/id">`` as ``[image](:/id)``.

    Only the text up to its last ``>`` is searched: there, every tag that
    starts runs to a ``>`` and closes, so no part of it is scanned again
    from a later ``<img`` (an unclosed tag scanned to the end of the text
    from each one is quadratic in it, rc16 review).
    """

    def image(match: re.Match[str]) -> str:
        item = _IMG_ITEM_RE.search(match.group(0))
        return f"[image](:/{item.group(1)})" if item else match.group(0)

    cut = html.rfind(">") + 1
    return _IMG_TAG_RE.sub(image, html[:cut]) + html[cut:]


def _map_note(
    plan: _Planned, export: _Export, plans: dict[str, _Planned], options: ImportOptions
) -> Iterator[MappedNote | SkippedItem]:
    note = parse_item(plan.item.path, plan.item.text)
    assert note is not None, "parsed the same way when the export was read"
    html = note.props.get("markup_language", "1").strip() == "2"
    body = _html_body(note, export, plans) if html else note.body
    body = _rewrite_links(body, export, plans)
    tags = clean_tags(
        sorted(
            export.tags[tag_id].title
            for tag_id in export.note_tags.get(note.id, [])
            if tag_id in export.tags
        )
    )
    joplin: dict[str, Any] = {"id": note.id}
    if plan.notebook:
        joplin["notebook"] = plan.notebook
    if html:
        joplin["markup"] = "html"
    for key in ("source_url", "author"):
        value = note.prop(key).strip()
        if value:
            joplin[key] = value
    if note.flag("is_todo"):
        joplin["todo"] = "done" if note.flag("todo_completed") else "open"
        for key, name in (("todo_due", "due"), ("todo_completed", "completed")):
            value = note.props.get(key, "0").strip()
            if value not in {"", "0"}:
                joplin[name] = _epoch_ms(value)
    location = {
        key: note.props[key].strip()
        for key in ("latitude", "longitude", "altitude")
        if key in note.props and _nonzero(note.props[key])
    }
    if location:
        joplin["location"] = location
    times = source_times(
        # The file's mtime is the export time, never a note's time.
        replace(plan.item, mtime=None),
        tool_created=_tool_time(note, "user_created_time", "created_time"),
        tool_updated=_tool_time(note, "user_updated_time", "updated_time"),
        use_filename=False,
    )
    yield build_item(
        NAME,
        label=LABEL,
        path=plan.item.path,
        key=plan.key,
        display_path=plan.display_path,
        title=plan.title,
        body=body,
        options=options,
        tags=tags,
        frontmatter={"joplin": joplin},
        times=times,
    )


def _tool_time(note: JoplinItem, user_key: str, sync_key: str) -> tuple[str, str | None]:
    for key in (user_key, sync_key):
        value = note.props.get(key, "").strip()
        if value:
            return key, value
    return user_key, None


def _epoch_ms(value: str) -> str:
    if not value.isdigit():
        return value
    normalized, _ = normalize_time(int(value) / 1000)
    return normalized or value


def _nonzero(value: str) -> bool:
    try:
        return float(value) != 0.0
    except ValueError:
        return False


SOURCE = JoplinJexSource()
