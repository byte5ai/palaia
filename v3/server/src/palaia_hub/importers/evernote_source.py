"""Import Evernote notebooks from their ENEX export (``*.enex``).

Format sources:

- the ENEX 4.0 DTD, http://xml.evernote.com/pub/evernote-export4.dtd (and
  its 3.0 predecessor, which Evernote 7 and older still write): one file
  per notebook, ``<en-export>`` of ``<note>`` s, each with ``title``,
  ``content`` (an ENML document in a CDATA block), ``created`` /
  ``updated`` as ``yyyymmddThhmmssZ`` (UTC), ``tag`` s, ``note-attributes``
  (``author``, ``source``, ``source-url``, ``latitude``, ``reminder-time``,
  …), ``task`` s (Evernote 10) and ``resource`` s (``data`` in base64,
  ``mime``, ``resource-attributes/file-name``);
- real exports in github.com/marph91/jimmy-test-data
  (``test_data/evernote/``, collected from the yarle, Joplin and Obsidian
  importer test suites): an ``en-media`` element names its resource by the
  MD5 of the resource's bytes (``hash``); Evernote 10 writes a placeholder
  ``div`` with ``--en-task-group:true; --en-id:<id>`` where a group of tasks
  sits, and the tasks as ``<task>`` elements with ``taskGroupNoteLevelID``;
- an ENEX export carries no note ids, so a link to another note
  (``evernote:///view/…``) can only be matched by the title it shows
  (Obsidian importer, locale string ``importer.evernote.msg-unresolved-links``).

The ENML body is converted by :mod:`.enml`. Attachments are not imported
(the vault has no attachment store yet): each becomes a line in the note
that names it, where it sat, and a skipped item in the report that says
where it still is.

**Safe XML.** The file is parsed with the standard library's expat bound to
the rules of ``defusedxml``: a document type declaration with an internal
subset, any entity declaration and any external entity reference are
refused before they take effect, and parameter entities (an external DTD)
are never read, so neither an entity-expansion bomb nor an external entity
can reach the import. An Evernote export never contains any of those —
its ``<!DOCTYPE en-export SYSTEM "…">`` names the DTD without an internal
subset.
"""

from __future__ import annotations

import base64
import binascii
import hashlib
import html
import re
import xml.parsers.expat as expat
from collections import Counter
from collections.abc import Iterator, Sequence
from dataclasses import dataclass, field, replace
from typing import Any

from .compose import build_item, import_permalink
from .enml import Hooks, enml_to_markdown
from .items import SourceItem
from .models import ImportOptions, MappedNote, SkippedItem
from .timestamps import source_times

NAME = "evernote"
LABEL = "Evernote (ENEX export)"

#: The root element every ENEX file has (DTD: ``<!ELEMENT en-export (note)+>``).
_ROOT = "en-export"
#: How far into a file detection looks for the root element.
_SNIFF_CHARS = 4096

#: ``note-attributes`` children kept under the note's ``evernote`` key
#: (ENEX 4.0 DTD, ``<!ELEMENT note-attributes …>``).
NOTE_ATTRIBUTES: tuple[str, ...] = (
    "subject-date",
    "latitude",
    "longitude",
    "altitude",
    "author",
    "source",
    "source-url",
    "source-application",
    "reminder-order",
    "reminder-time",
    "reminder-done-time",
    "place-name",
    "content-class",
)
#: ``task`` children read (ENEX 4.0 DTD, ``<!ELEMENT task …>``).
TASK_FIELDS: tuple[str, ...] = (
    "title",
    "taskStatus",
    "taskGroupNoteLevelID",
    "dueDate",
    "sortWeight",
)

ATTACHMENT_SKIP_REASON = (
    "attachment of the note {title!r} ({what}); palaia does not import attachments yet. "
    "The imported note marks where it was; the file stays in the ENEX export and in Evernote"
)


class UnsafeXmlError(ValueError):
    """The XML declares entities or a DTD subset; refused before parsing on."""


@dataclass
class EnexResource:
    mime: str = ""
    file_name: str = ""
    source_url: str = ""
    md5: str = ""
    size: int = 0


@dataclass
class EnexTask:
    fields: dict[str, str] = field(default_factory=dict)


@dataclass
class EnexNote:
    title: str = ""
    content: str = ""
    created: str = ""
    updated: str = ""
    tags: list[str] = field(default_factory=list)
    attributes: dict[str, str] = field(default_factory=dict)
    resources: list[EnexResource] = field(default_factory=list)
    tasks: list[EnexTask] = field(default_factory=list)


@dataclass
class EnexExport:
    export_date: str = ""
    application: str = ""
    version: str = ""
    notes: list[EnexNote] = field(default_factory=list)


class _EnexReader:
    """Streams one ENEX document through expat into :class:`EnexExport`."""

    def __init__(self) -> None:
        self.export = EnexExport()
        self.seen_root = False
        self._path: list[str] = []
        self._text: list[str] = []
        self._note: EnexNote | None = None
        self._resource: EnexResource | None = None
        self._task: EnexTask | None = None
        self._data: list[str] = []

    # -- expat wiring -------------------------------------------------------

    def parse(self, data: bytes) -> EnexExport:
        parser = expat.ParserCreate()
        # Never read an external DTD or parameter entity (defusedxml's rule).
        parser.SetParamEntityParsing(expat.XML_PARAM_ENTITY_PARSING_NEVER)
        parser.StartDoctypeDeclHandler = self._doctype
        parser.EntityDeclHandler = self._entity_declared
        parser.UnparsedEntityDeclHandler = self._unparsed_entity_declared
        parser.ExternalEntityRefHandler = self._external_entity
        # An entity reference expat cannot resolve (an XHTML name such as
        # ``&nbsp;`` outside the CDATA content): its HTML meaning, never a fetch.
        parser.SkippedEntityHandler = self._skipped_entity
        parser.StartElementHandler = self._start
        parser.EndElementHandler = self._end
        parser.CharacterDataHandler = self._chars
        parser.buffer_text = True
        parser.Parse(data, True)
        return self.export

    @staticmethod
    def _doctype(name: str, system_id: Any, public_id: Any, has_internal_subset: int) -> None:
        if has_internal_subset:
            raise UnsafeXmlError("the document type declaration has an internal subset")

    @staticmethod
    def _entity_declared(name: str, *args: Any) -> None:
        raise UnsafeXmlError(f"the document declares the entity {name!r}")

    @staticmethod
    def _unparsed_entity_declared(name: str, *args: Any) -> None:
        raise UnsafeXmlError(f"the document declares the unparsed entity {name!r}")

    @staticmethod
    def _external_entity(context: Any, base: Any, system_id: Any, public_id: Any) -> int:
        raise UnsafeXmlError(f"the document references the external entity {system_id!r}")

    def _skipped_entity(self, name: str, is_parameter_entity: int) -> None:
        if not is_parameter_entity:
            self._text.append(html.unescape(f"&{name};"))

    # -- element handling ---------------------------------------------------

    def _start(self, name: str, attrs: dict[str, str]) -> None:
        parent = self._path[-1] if self._path else None
        self._path.append(name)
        self._text = []
        if parent is None:
            if name == _ROOT:
                self.seen_root = True
                self.export.export_date = attrs.get("export-date", "")
                self.export.application = attrs.get("application", "")
                self.export.version = attrs.get("version", "")
            return
        if name == "note" and parent == _ROOT:
            self._note = EnexNote()
        elif name == "resource" and parent == "note" and self._note is not None:
            self._resource = EnexResource()
            self._data = []
        elif name == "task" and parent == "note" and self._note is not None:
            self._task = EnexTask()

    def _chars(self, data: str) -> None:
        if self._path and self._path[-1] == "data" and self._resource is not None:
            self._data.append(data)
        else:
            self._text.append(data)

    def _end(self, name: str) -> None:
        text = "".join(self._text)
        self._text = []
        self._path.pop()
        parent = self._path[-1] if self._path else None
        note, resource, task = self._note, self._resource, self._task
        if name == "note" and parent == _ROOT and note is not None:
            self.export.notes.append(note)
            self._note = None
        elif note is None:
            return
        elif name == "resource" and parent == "note" and resource is not None:
            note.resources.append(resource)
            self._resource = None
        elif name == "task" and parent == "note" and task is not None:
            note.tasks.append(task)
            self._task = None
        elif resource is not None:
            self._resource_field(resource, name, parent, text)
        elif task is not None:
            if parent == "task" and name in TASK_FIELDS:
                task.fields[name] = text.strip()
        elif parent == "note":
            self._note_field(note, name, text)
        elif parent == "note-attributes" and name in NOTE_ATTRIBUTES and text.strip():
            note.attributes[name] = text.strip()

    @staticmethod
    def _note_field(note: EnexNote, name: str, text: str) -> None:
        if name == "title":
            note.title = " ".join(text.split())
        elif name == "content":
            note.content = text
        elif name == "created":
            note.created = text.strip()
        elif name == "updated":
            note.updated = text.strip()
        elif name == "tag" and text.strip():
            note.tags.append(" ".join(text.split()))

    def _resource_field(
        self, resource: EnexResource, name: str, parent: str | None, text: str
    ) -> None:
        if name == "data" and parent == "resource":
            raw = "".join(self._data)
            self._data = []
            try:
                payload = base64.b64decode(raw, validate=False)
            except (binascii.Error, ValueError):
                return
            # en-media hash = MD5 of the resource bytes (ENML DTD, en-media).
            resource.md5 = hashlib.md5(payload, usedforsecurity=False).hexdigest()
            resource.size = len(payload)
        elif name == "mime" and parent == "resource":
            resource.mime = text.strip()
        elif name == "file-name" and parent == "resource-attributes":
            resource.file_name = " ".join(text.split())
        elif name == "source-url" and parent == "resource-attributes":
            resource.source_url = text.strip()


def read_enex(data: bytes) -> EnexExport:
    """Parse one ENEX file. Raises :class:`UnsafeXmlError` for entity or DTD
    declarations and :class:`ValueError` for anything that is no ENEX."""
    reader = _EnexReader()
    try:
        export = reader.parse(data)
    except expat.ExpatError as exc:
        raise ValueError(
            f"not well-formed XML ({expat.ErrorString(exc.code)}, line {exc.lineno})"
        ) from exc
    if not reader.seen_root:
        raise ValueError(f"no <{_ROOT}> root element")
    return export


def _looks_like_enex(item: SourceItem) -> bool:
    return item.suffix == ".enex" and f"<{_ROOT}" in item.text[:_SNIFF_CHARS]


@dataclass(frozen=True, slots=True)
class _Planned:
    """One note of an export, with the identity and place it will get."""

    item: SourceItem
    note: EnexNote
    key: str
    display_path: str
    permalink: str


class EvernoteSource:
    """Evernote ENEX exports as an :class:`~.registry.ImportSource`."""

    name = NAME
    label = LABEL

    def wants(self, path: str) -> bool:
        return path.lower().endswith(".enex")

    def detect(self, items: Sequence[SourceItem]) -> int:
        # The <en-export> root is a marker only an ENEX file carries.
        return 100 if any(_looks_like_enex(item) for item in items) else 0

    def map(
        self, items: Sequence[SourceItem], options: ImportOptions
    ) -> Iterator[MappedNote | SkippedItem]:
        planned: list[_Planned] = []
        failures: dict[str, SkippedItem] = {}
        order: list[str] = []
        for item in items:
            order.append(item.path)
            try:
                export = read_enex(item.content)
            except UnsafeXmlError as exc:
                failures[item.path] = SkippedItem(
                    item.path,
                    f"refused: {exc}. An ENEX file from Evernote never does that; "
                    f"export the notebook from Evernote again",
                )
                continue
            except ValueError as exc:
                failures[item.path] = SkippedItem(
                    item.path,
                    f"not a readable ENEX export: {exc}. Export the notebook from Evernote again",
                )
                continue
            if not export.notes:
                failures[item.path] = SkippedItem(item.path, "the ENEX file holds no notes")
                continue
            planned.extend(_plan(item, export))
        titles = _unique_titles(planned)
        by_file: dict[str, list[_Planned]] = {}
        for plan in planned:
            by_file.setdefault(plan.item.path, []).append(plan)
        for path in order:
            if path in failures:
                yield failures[path]
                continue
            for plan in by_file.get(path, []):
                yield from _map_note(plan, titles, options)


def _plan(item: SourceItem, export: EnexExport) -> list[_Planned]:
    """Identity and place of every note in one export file.

    The identity is the file plus the note's creation time and title (an
    ENEX note has no id; both survive a re-export, unlike its position);
    a repeat of the same pair gets a running number. The notebook (the file
    name, which Evernote derives from the notebook) becomes a folder.
    """
    notebook = item.path[: -len(item.suffix)] if item.suffix else item.path
    seen: Counter[tuple[str, str]] = Counter()
    planned = []
    for note in export.notes:
        title = note.title or "Untitled"
        seen[(note.created, title)] += 1
        count = seen[(note.created, title)]
        key = f"{item.path}#{note.created}#{title}" + (f"#{count}" if count > 1 else "")
        display = f"{notebook}/{title.replace('/', '-')}.md"
        planned.append(
            _Planned(
                item=item,
                note=note,
                key=key,
                display_path=display,
                permalink=import_permalink(NAME, display, key=key),
            )
        )
    return planned


def _unique_titles(planned: Sequence[_Planned]) -> dict[str, str]:
    """Title (case-folded) -> permalink for titles only one note carries."""
    counts = Counter((plan.note.title or "Untitled").casefold() for plan in planned)
    return {
        (plan.note.title or "Untitled").casefold(): plan.permalink
        for plan in planned
        if counts[(plan.note.title or "Untitled").casefold()] == 1
    }


def _map_note(
    plan: _Planned, titles: dict[str, str], options: ImportOptions
) -> Iterator[MappedNote | SkippedItem]:
    note, item = plan.note, plan.item
    title = note.title or "Untitled"
    # Two attachments with the same bytes share a hash; each reference
    # takes the next one, so neither is lost from the note.
    by_hash: dict[str, list[EnexResource]] = {}
    for resource in note.resources:
        if resource.md5:
            by_hash.setdefault(resource.md5, []).append(resource)
    shown: set[int] = set()

    def media(attrs: dict[str, str]) -> str:
        candidates = by_hash.get(attrs.get("hash", "").strip().lower(), [])
        resource = next((r for r in candidates if id(r) not in shown), None)
        if resource is None and candidates:
            resource = candidates[-1]  # shown again: the note repeats it
        if resource is not None:
            shown.add(id(resource))
            return _attachment_line(resource)
        return f"(attachment not imported: {attrs.get('type', 'unknown type')}, not in the export)"

    def note_link(text: str, href: str) -> str | None:
        target = titles.get(" ".join(text.split()).casefold())
        if target is None or not text.strip() or "]" in text:
            return None
        return f"[[{target}|{' '.join(text.split())}]]"

    tasks = sorted(note.tasks, key=lambda task: task.fields.get("sortWeight", ""))
    placed: set[str] = set()

    def task_group(group_id: str) -> str:
        if group_id in placed:
            return ""
        placed.add(group_id)
        return "\n".join(
            _task_line(task)
            for task in tasks
            if task.fields.get("taskGroupNoteLevelID", "") == group_id
        )

    body = enml_to_markdown(
        note.content, Hooks(media=media, note_link=note_link, task_group=task_group)
    )
    extra: list[str] = []
    orphans = [task for task in tasks if task.fields.get("taskGroupNoteLevelID", "") not in placed]
    if orphans:
        extra.append("\n".join(_task_line(task) for task in orphans))
    unshown = [resource for resource in note.resources if id(resource) not in shown]
    if unshown:
        extra.append("\n".join(f"- {_attachment_line(resource)}" for resource in unshown))
    body = "\n\n".join(part for part in [body, *extra] if part.strip())

    evernote: dict[str, Any] = {"notebook": item.name[: -len(item.suffix)] or item.name}
    evernote.update(note.attributes)
    times = source_times(
        # The file's mtime is the export time, never a note's time.
        replace(item, mtime=None),
        tool_created=("created", note.created or None),
        tool_updated=("updated", note.updated or None),
        use_filename=False,
    )
    yield build_item(
        NAME,
        label=LABEL,
        path=item.path,
        key=plan.key,
        display_path=plan.display_path,
        title=title,
        body=body,
        options=options,
        tags=note.tags,
        frontmatter={"evernote": evernote},
        times=times,
    )
    for resource in note.resources:
        yield SkippedItem(
            f"{item.path}#{title}/{resource.file_name or resource.md5 or 'attachment'}",
            ATTACHMENT_SKIP_REASON.format(title=title, what=_describe(resource)),
        )


def _attachment_line(resource: EnexResource) -> str:
    return f"(attachment not imported: {_describe(resource)})"


def _describe(resource: EnexResource) -> str:
    name = resource.file_name or "unnamed"
    details = [part for part in (resource.mime, _size(resource.size)) if part]
    return f"{name}, {', '.join(details)}" if details else name


def _size(count: int) -> str:
    if count <= 0:
        return ""
    if count >= 1024 * 1024:
        return f"{count / (1024 * 1024):.1f} MB"
    if count >= 1024:
        return f"{count // 1024} KB"
    return f"{count} bytes"


def _task_line(task: EnexTask) -> str:
    """ENEX 4.0 DTD: taskStatus is "open" or "completed"; dueDate a time."""
    done = task.fields.get("taskStatus", "").lower() == "completed"
    title = " ".join(task.fields.get("title", "").split()) or "(untitled task)"
    due = task.fields.get("dueDate", "")
    due_text = f" (due {_due(due)})" if due else ""
    return f"- [{'x' if done else ' '}] {title}{due_text}"


def _due(raw: str) -> str:
    match = re.fullmatch(r"(\d{4})(\d{2})(\d{2})T(\d{2})(\d{2})(\d{2})Z", raw)
    if match is None:
        return raw
    year, month, day, hour, minute, _ = match.groups()
    return f"{year}-{month}-{day} {hour}:{minute} UTC"


SOURCE = EvernoteSource()


__all__ = [
    "ATTACHMENT_SKIP_REASON",
    "LABEL",
    "NAME",
    "SOURCE",
    "EnexExport",
    "EnexNote",
    "EnexResource",
    "EvernoteSource",
    "UnsafeXmlError",
    "read_enex",
]
