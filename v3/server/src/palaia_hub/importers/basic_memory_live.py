"""Read a running basic-memory server completely, over MCP (issue #1301).

**Clean-room** (ADR-002): written from the answers a running server gives
(basic-memory's public MCP tools, observed 2026-12-27), not from its code.

basic-memory 1.1 names its tools ``bm_...``; the versions before it use the
older names. As observed:

- ``bm_project_list``, ``bm_list`` and ``bm_read`` answer in JSON.
  ``bm_list`` names one folder's entries page by page with their ``total``,
  which each listing is checked against; a note is read by the id listed.

- ``list_memory_projects`` (``output_format: json``) names every project.
- ``list_directory`` of 0.24 takes ``page`` and ``output_format: json`` and
  answers like ``bm_list``. (Its text answer names the total of the page, not
  of the folder, so it is never used there.)
- ``list_directory`` before that has no pages and lists one folder
  (``depth: 1``) as text: a line per
  folder (``📁 name   /path``) and per file (``📄 name path | title | date``),
  then ``Total: N items (...)``, which each listing is checked against. A
  folder without anything answers ``No files found in directory``.
- ``read_note`` (``output_format: json``, ``include_frontmatter``) returns
  the file as it is on disk, with its ``file_path``. For a path it does not
  know it answers with ``file_path: null`` and suggests others in
  ``related_results``. A name with characters its permalink drops (``a | b``)
  is found only by that permalink, so the suggestion for exactly the listed
  file is read, and checked again. ``read_content`` is not used: for
  an unknown path it returns the note that fits best, which would import one
  note under another one's name.

The files keep the paths they have in the project folder, so an import from
the server and one from a zip of that folder are the same import: each finds
the other's notes again. With several projects, each project's name is the
top folder.
"""

from __future__ import annotations

import re
from collections.abc import AsyncIterator
from dataclasses import dataclass
from typing import Any

from ..i18n import Text
from .items import is_ignored
from .live import (
    MAX_ROUNDS,
    READ_CONCURRENCY,
    LiveImportError,
    LiveItem,
    LiveServer,
    LiveServiceError,
    Progress,
    ToolAnswerError,
    read_all,
)
from .live_messages import LIVE_MESSAGES as _T

_BM_PROJECTS = "bm_project_list"
_BM_LIST = "bm_list"
_BM_READ = "bm_read"
#: The most entries a listing gives per page.
_BM_PAGE = 100

_PROJECTS = "list_memory_projects"
_LIST = "list_directory"
_READ = "read_note"

_FOLDER_MARK = "📁 "
_FILE_MARK = "📄 "
_TOTAL_RE = re.compile(r"^Total: (\d+) items?\b", re.MULTILINE)
_EMPTY = "No files found in directory"

NOT_MARKDOWN_REASON = "not a Markdown note; basic-memory lists it, palaia imports notes only"
NOT_RETURNED_REASON = (
    "basic-memory listed this note but did not return it (moved or deleted meanwhile, or its "
    "index is out of date)"
)
#: How the reason of a note begins that is there, but whose reading failed.
FAILED_REASON = "could not be read: basic-memory answered with an error each time"
#: So many notes failing in a row are the service failing, not the notes. More
#: than are read at once, so that one short outage does not end the reading.
MAX_FAILED_IN_A_ROW = READ_CONCURRENCY + 1


@dataclass(frozen=True, slots=True)
class _Project:
    #: The arguments that address it ({} for a server without projects).
    arguments: dict[str, str]
    #: The top folder its files get ("" when it is the only one).
    prefix: str


@dataclass(frozen=True, slots=True)
class _Note:
    project: _Project
    path: str
    #: What the read tool is asked for.
    identifier: str

    @property
    def full_path(self) -> str:
        return self.project.prefix + self.path


class _NoteFailed(Exception):
    """One note could not be read, though it was not said to be missing."""

    def __init__(self, said: str, error: LiveImportError) -> None:
        super().__init__(said)
        #: What ends the reading when it is not the note's fault.
        self.error = error


class BasicMemoryReader:
    source = "basic-memory"
    tool_sets: tuple[frozenset[str], ...] = (
        frozenset({_BM_PROJECTS, _BM_LIST, _BM_READ}),
        frozenset({_PROJECTS, _LIST, _READ}),
    )
    example_url = "https://example.com/basic-memory/mcp"

    async def read(self, server: LiveServer, progress: Progress) -> AsyncIterator[LiveItem]:
        current = _BM_READ in server.allowed
        read_tool = _BM_READ if current else _READ
        if not current and not (
            server.accepts(_READ, "output_format") and server.accepts(_READ, "include_frontmatter")
        ):
            raise LiveImportError(_T.later("bm_too_old", name=server.name))
        projects = await _projects(server)
        seen: set[tuple[str, str]] = set()
        returned = 0
        #: Notes whose reading failed, by path: read once more at the end.
        failed: dict[str, tuple[_Note, _NoteFailed]] = {}
        in_a_row = 0
        good: _Note | None = None

        async def read(note: _Note) -> LiveItem:
            nonlocal good
            try:
                item = await _read(server, read_tool, note)
            except _NoteFailed as exc:
                failed[note.full_path] = (note, exc)
                return LiveItem(note.full_path, reason=f"{FAILED_REASON} ({exc})")
            failed.pop(note.full_path, None)
            if item.content is not None:
                good = note
            return item

        for _round in range(MAX_ROUNDS):
            # Listed again after reading, until nothing new turns up: a
            # service that is still indexing, or in use, is read to its end.
            notes: list[_Note] = []
            for project in projects:
                for path, identifier in await _files(server, project):
                    if is_ignored(path) or (project.prefix, path) in seen:
                        continue
                    seen.add((project.prefix, path))
                    if path.lower().endswith(".md"):
                        notes.append(_Note(project, path, identifier))
                    else:
                        yield LiveItem(project.prefix + path, reason=NOT_MARKDOWN_REASON)
            if not notes:
                break
            async for item in read_all(notes, read, progress):
                if item.path in failed:
                    in_a_row += 1
                    if in_a_row >= MAX_FAILED_IN_A_ROW:
                        raise failed[item.path][1].error
                    continue
                in_a_row = 0
                returned += item.content is not None
                yield item
        else:
            raise LiveImportError(_T.later("bm_kept_adding", name=server.name))
        if not seen:
            raise LiveImportError(_T.later("no_notes", name=server.name))
        if failed:
            again = [note for note, _error in failed.values()]
            items = [item async for item in read_all(again, read, _no_progress)]
            if failed:
                await _still_answers(server, read_tool, good, next(iter(failed.values()))[1])
            for item in items:
                returned += item.content is not None
                yield item
        if not returned:
            raise LiveImportError(_T.later("bm_none_returned", name=server.name))


async def _no_progress(_done: int, _total: int) -> None:
    """The notes read again were counted already."""


async def _still_answers(
    server: LiveServer, tool: str, good: _Note | None, failure: _NoteFailed
) -> None:
    """Raises unless a note read before can still be read: otherwise the last
    notes failed because the service did (a sign-in that ran out)."""
    if good is None:
        raise failure.error
    try:
        await _read(server, tool, good)
    except _NoteFailed as exc:
        raise exc.error from exc


async def _projects(server: LiveServer) -> list[_Project]:
    current = _BM_PROJECTS in server.allowed
    if not current and not server.accepts(_PROJECTS, "output_format"):
        return [_Project({}, "")]
    answer = await server.call(_BM_PROJECTS if current else _PROJECTS, {"output_format": "json"})
    listed = answer.get("projects") if isinstance(answer, dict) else None
    if not isinstance(listed, list) or not all(
        isinstance(entry, dict) and isinstance(entry.get("name"), str) and entry["name"]
        for entry in listed
    ):
        raise _unreadable(server, _T.later("bm_its_projects"))
    constrained = answer.get("constrained_project")
    if constrained:
        # This connection reaches one project only, whatever else exists.
        listed = [entry for entry in listed if entry["name"] == constrained] or [
            {"name": constrained}
        ]
    if not listed:
        raise LiveImportError(_T.later("no_projects", name=server.name))
    by_id = server.accepts(_LIST, "project_id") and server.accepts(_READ, "project_id")
    projects: list[_Project] = []
    taken: set[str] = set()
    for entry in listed:
        ident = entry.get("external_id")
        has_id = isinstance(ident, str) and bool(ident)
        if by_id and has_id:
            arguments = {"project_id": ident}
        else:
            # The new tools take the id as ``project`` as well.
            arguments = {"project": ident if current and has_id else entry["name"]}
        folder = re.sub(r"[/\\]+", "-", entry["name"]).strip(". ") or "project"
        if folder.casefold() in taken:
            # Two workspaces of basic-memory Cloud may hold the same name.
            workspace = entry.get("workspace_slug") or ident
            folder = f"{folder}-{workspace}"
        taken.add(folder.casefold())
        projects.append(_Project(arguments, f"{folder}/" if len(listed) > 1 else ""))
    return projects


#: One folder's sub-folders, and its files as (path, identifier to read).
_Listing = tuple[list[str], list[tuple[str, str]]]


async def _files(server: LiveServer, project: _Project) -> list[tuple[str, str]]:
    """Every file of ``project``, folder by folder."""
    tool = _BM_LIST if _BM_LIST in server.allowed else _LIST
    list_folder = _list_folder if server.accepts(tool, "page") else _list_folder_text
    files: list[tuple[str, str]] = []
    seen = {""}
    waiting = [""]
    while waiting:
        folders, found = await list_folder(server, project, waiting.pop())
        files.extend(found)
        for name in folders:
            if name not in seen:
                seen.add(name)
                waiting.append(name)
    return sorted(files)


async def _list_folder(server: LiveServer, project: _Project, folder: str) -> _Listing:
    current = _BM_LIST in server.allowed
    folders: set[str] = set()
    files: dict[str, str] = {}
    page = 1
    while True:
        where = {"path": f"/{folder}"} if current else {"dir_name": f"/{folder}", "depth": 1}
        answer = await server.call(
            _BM_LIST if current else _LIST,
            {
                **project.arguments,
                **where,
                "page": page,
                "page_size": _BM_PAGE,
                "output_format": "json",
            },
        )
        nodes = answer.get("nodes") if isinstance(answer, dict) else None
        if not isinstance(nodes, list):
            raise _unreadable(server, _T.later("bm_its_folder", folder=folder))
        known = len(folders) + len(files)
        for node in nodes:
            path = node.get("file_path") or node.get("directory_path")
            if not isinstance(path, str):
                raise _unreadable(server, _T.later("bm_its_folder", folder=folder))
            if node.get("type") == "directory":
                folders.add(path.strip("/"))
            else:
                files[path] = node.get("external_id") or path
        if not answer.get("has_more"):
            break
        if len(folders) + len(files) == known:
            # Nothing on it, or the same as before: it would go on for ever.
            raise _unreadable(server, _T.later("bm_its_folder", folder=folder))
        page += 1
    if answer.get("total") != len(folders) + len(files):
        raise _unreadable(server, _T.later("bm_its_folder", folder=folder))
    return sorted(folders), list(files.items())


async def _list_folder_text(server: LiveServer, project: _Project, folder: str) -> _Listing:
    answer = await server.call(_LIST, {**project.arguments, "dir_name": f"/{folder}", "depth": 1})
    if not isinstance(answer, str):
        raise _unreadable(server, _T.later("bm_its_folder", folder=folder))
    folders, files = parse_listing(answer, folder, server)
    return folders, [(path, path) for path in files]


def parse_listing(text: str, folder: str, server: LiveServer) -> tuple[list[str], list[str]]:
    """The folders and files in one ``list_directory`` answer, as paths from
    the project's top. Raises unless every item of its total was read."""
    if text.lstrip().startswith(_EMPTY):
        return [], []
    folders: list[str] = []
    files: list[str] = []
    prefix = f"{folder}/" if folder else ""
    for line in text.splitlines():
        if line.startswith(_FOLDER_MARK):
            name = _named_twice(line[len(_FOLDER_MARK) :], f"/{prefix}")
            if name is not None:
                folders.append(prefix + name)
        elif line.startswith(_FILE_MARK):
            name = _named_twice(line[len(_FILE_MARK) :], prefix)
            if name is not None:
                files.append(prefix + name)
    total = _TOTAL_RE.search(text)
    if total is None or int(total.group(1)) != len(folders) + len(files):
        raise _unreadable(server, _T.later("bm_its_folder", folder=folder))
    return folders, files


def _named_twice(rest: str, prefix: str) -> str | None:
    """The name in ``<name><padding> <prefix><name>[ | ...]``. Names hold
    spaces, so the name is the text that stands on both sides."""
    at = rest.find(f" {prefix}")
    while at != -1:
        name = rest[:at].rstrip(" ")
        after = rest[at + 1 + len(prefix) :]
        if name and after.startswith(name):
            tail = after[len(name) :]
            if not tail.strip() or tail.startswith(" | "):
                return name
        at = rest.find(f" {prefix}", at + 1)
    return None


async def _read(server: LiveServer, tool: str, note: _Note) -> LiveItem:
    path = note.full_path
    arguments: dict[str, Any] = {
        **note.project.arguments,
        "identifier": note.identifier,
        "output_format": "json",
        "include_frontmatter": True,
    }
    try:
        answer = await server.call(tool, arguments)
    except ToolAnswerError as exc:
        return _not_there(server, path, exc)
    if not isinstance(answer, dict):
        raise _not_understood(server, note)
    if answer.get("file_path") != note.path:
        permalink = _suggested(answer, note.path)
        if permalink is not None:
            try:
                answer = await server.call(tool, {**arguments, "identifier": permalink})
            except ToolAnswerError as exc:
                return _not_there(server, path, exc)
            if not isinstance(answer, dict):
                raise _not_understood(server, note)
    content = answer.get("content")
    if answer.get("file_path") != note.path or not isinstance(content, str):
        return LiveItem(path, reason=NOT_RETURNED_REASON)
    return LiveItem(path, content=content.encode("utf-8"))


def _not_there(server: LiveServer, path: str, error: ToolAnswerError) -> LiveItem:
    """The note as not handed over; any other error does not mean that it is
    missing, so it raises."""
    if error.not_found:
        return LiveItem(path, reason=NOT_RETURNED_REASON)
    raise _NoteFailed(
        str(error),
        LiveServiceError(
            _T.later("bm_note_failed", name=server.name, path=path, reason=str(error))
        ),
    ) from error


def _not_understood(server: LiveServer, note: _Note) -> _NoteFailed:
    return _NoteFailed(
        "an answer palaia does not understand",
        _unreadable(server, _T.later("bm_its_note", path=note.path)),
    )


def _suggested(answer: dict[str, Any], path: str) -> str | None:
    """The permalink of the file at ``path`` among the notes an answer
    suggests instead."""
    related = answer.get("related_results")
    for entry in related if isinstance(related, list) else []:
        if isinstance(entry, dict) and entry.get("file_path") == path:
            permalink = entry.get("permalink")
            return permalink if isinstance(permalink, str) and permalink else None
    return None


def _unreadable(server: LiveServer, what: Text) -> LiveImportError:
    return LiveImportError(_T.later("bm_unreadable", what=what, name=server.name))


__all__ = [
    "FAILED_REASON",
    "MAX_FAILED_IN_A_ROW",
    "NOT_MARKDOWN_REASON",
    "NOT_RETURNED_REASON",
    "BasicMemoryReader",
    "parse_listing",
]
