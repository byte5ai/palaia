"""Import Apple Notes through palaia's export script (#743).

Apple Notes has no export of a whole library: macOS 26 / iOS 26 export one
note at a time as Markdown or PDF (Apple's iPhone User Guide, "Export or
print notes on iPhone", read 2026-12-11), without its folder or dates. The
route is a script the user (or their agent) runs on the Mac: it reads every
note through Notes' scripting interface (JavaScript for Automation,
``osascript -l JavaScript``), changes nothing in Notes, and writes one JSON
file per note plus the pictures of each note as files. The script is
``v3/clients/apple-notes/apple-notes-export.js``; the migration guide's
source table and ``docs/import-mappings.md`` fetch it from this repository's
``main``. The hub imports the folder it writes.

The export format is palaia's own (``format: palaia-apple-notes``,
``version: 1``), so this source reads exactly what the script writes:

- ``palaia-apple-notes.json`` at the top: the export's summary (date,
  counts);
- ``notes/<account>/<folder>/…/<title> <key>.json``, one per note:
  ``id`` (Notes' ``x-coredata://…/ICNote/p<n>``), ``title``, ``account``,
  ``folder`` (the folder names below the account), ``created`` /
  ``modified`` (ISO 8601 UTC), ``locked``, ``shared``, ``html`` (the
  note's body as Notes hands it out) and ``attachments`` (their names); a
  locked note carries no ``html``: Notes does not hand out a locked note's
  text;
- ``attachments/<key>/image-<n>.<ext>``: the pictures the body held as
  ``data:`` URLs, which the body then names by that path.

The Notes scripting terms the script uses (``notes``, ``id``, ``name``,
``body``, ``creationDate``, ``modificationDate``, ``passwordProtected``,
``shared``, ``container``, ``attachments``) are Notes' scripting
dictionary; they were checked against published JXA readers of Notes, not
on a Mac (UNVERIFIED there, see ``docs/import-mappings.md``).

Mapping: one note per Apple note in ``imported/apple-notes/<account>/
<folders>/``, identified by its Notes id; the body converted from HTML to
Markdown with the ENML converter's HTML rules; pictures and other
attachments named in the note, not imported (the vault has no attachment
store yet).
"""

from __future__ import annotations

import json
import re
from collections.abc import Iterator, Sequence
from dataclasses import replace
from typing import Any

from .compose import build_item
from .enml import Hooks, enml_to_markdown
from .items import SourceItem
from .markdown import in_hidden_folder
from .models import ImportOptions, MappedNote, SkippedItem
from .timestamps import source_times

NAME = "apple-notes"
LABEL = "Apple Notes (palaia export script)"
#: The ``format`` value the export script writes into every file.
FORMAT = "palaia-apple-notes"
#: The export format versions this source reads.
VERSIONS = frozenset({1})
SUMMARY = "palaia-apple-notes.json"
#: A marker only palaia's export script writes.
SCORE = 100

#: A picture the export script saved (``attachments/<key>/image-<n>.<ext>``,
#: no ``[`` in it): a path that never closes ends where the next picture
#: starts, instead of every later one scanning on to the end of the text,
#: which is quadratic in it (rc16 review).
_ATTACHMENT_IMAGE_RE = re.compile(r"!\[(?P<alt>[^\[\]\n]*)\]\((?P<src>attachments/[^)\s\[]+)\)")

LOCKED_REASON = (
    "a locked Apple note; Notes does not hand out a locked note's text. Unlock it in "
    "Notes (Remove Lock), export again and import again to bring it"
)
SUMMARY_REASON = "the export's summary (date and counts); read, not imported"
NOT_A_NOTE_REASON = (
    "not a note of palaia's Apple Notes export (no 'format: palaia-apple-notes'); not imported"
)
VERSION_REASON = (
    "written by a newer palaia Apple Notes export (version {version}); update palaia "
    "or export with the script from this palaia's migration guide"
)
NO_BODY_REASON = "the note's file holds no 'html' body; export again"


def _load(item: SourceItem) -> dict[str, Any] | None:
    try:
        data = json.loads(item.text)
    except ValueError:
        return None
    if not isinstance(data, dict) or data.get("format") != FORMAT:
        return None
    return data


def _text(value: Any) -> str:
    return " ".join(str(value).split()) if isinstance(value, str | int | float) else ""


def _segment(text: str) -> str:
    return " ".join(text.replace("/", "-").split())


class AppleNotesSource:
    """palaia's Apple Notes export as an :class:`~.registry.ImportSource`."""

    name = NAME
    label = LABEL
    #: A note app: the whole folder is its notes (registry: ``note_vault``).
    note_vault = True

    def wants(self, path: str) -> bool:
        return not in_hidden_folder(path)

    def detect(self, items: Sequence[SourceItem]) -> int:
        for item in items:
            if item.path.endswith(".json") and f'"format": "{FORMAT}"' in item.text[:300]:
                return SCORE
        return 0

    def map(
        self, items: Sequence[SourceItem], options: ImportOptions
    ) -> Iterator[MappedNote | SkippedItem]:
        for item in sorted(items, key=lambda it: it.path):
            data = _load(item) if item.path.endswith(".json") else None
            if data is None:
                yield SkippedItem(item.path, NOT_A_NOTE_REASON)
                continue
            if item.name == SUMMARY and "id" not in data:
                yield SkippedItem(item.path, SUMMARY_REASON)
                continue
            if data.get("version") not in VERSIONS:
                yield SkippedItem(item.path, VERSION_REASON.format(version=data.get("version")))
                continue
            yield _map_note(item, data, options)


def _map_note(
    item: SourceItem, data: dict[str, Any], options: ImportOptions
) -> MappedNote | SkippedItem:
    if data.get("locked") is True:
        return SkippedItem(item.path, LOCKED_REASON)
    html = data.get("html")
    if not isinstance(html, str):
        return SkippedItem(item.path, NO_BODY_REASON)
    note_id = _text(data.get("id"))
    title = _text(data.get("title")) or "Untitled"
    account = _text(data.get("account"))
    raw_folders = data.get("folder")
    folders = [_text(name) for name in raw_folders] if isinstance(raw_folders, list) else []
    folders = [name for name in folders if name]
    shown = [_segment(name) for name in ([account] if account else []) + folders]
    display = "/".join([*shown, f"{_segment(title)}.md"])
    key = f"apple-notes:{note_id}" if note_id else None

    def media(_attrs: dict[str, str]) -> str:
        return ""

    def note_link(_text: str, _href: str) -> str | None:
        return None

    def task_group(_group: str) -> str:
        return ""

    body = enml_to_markdown(html, Hooks(media=media, note_link=note_link, task_group=task_group))
    body = _ATTACHMENT_IMAGE_RE.sub(
        lambda match: f"(attachment not imported: {match.group('src').rsplit('/', 1)[-1]})",
        body,
    )
    names = data.get("attachments")
    listed = [
        _text(entry.get("name"))
        for entry in (names if isinstance(names, list) else [])
        if isinstance(entry, dict) and _text(entry.get("name"))
    ]
    if listed:
        body = (
            body.rstrip("\n")
            + "\n\n"
            + "\n".join(f"- (attachment not imported: {name})" for name in listed)
        )
    apple: dict[str, Any] = {}
    if note_id:
        apple["id"] = note_id
    if account:
        apple["account"] = account
    if folders:
        apple["folder"] = "/".join(folders)
    if data.get("shared") is True:
        apple["shared"] = True
    times = source_times(
        # The file's mtime is the export time, never the note's.
        replace(item, mtime=None),
        tool_created=("created", data.get("created")),
        tool_updated=("modified", data.get("modified")),
        use_filename=False,
    )
    return build_item(
        NAME,
        label=LABEL,
        path=item.path,
        key=key,
        display_path=display,
        title=title,
        body=body,
        options=options,
        frontmatter={"apple_notes": apple},
        times=times,
    )


SOURCE = AppleNotesSource()
