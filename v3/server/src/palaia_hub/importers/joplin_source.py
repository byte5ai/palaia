"""Joplin "Markdown" and "Markdown + Front Matter" exports (#740).

Format rules, from laurent22/joplin (dev, read at c8145f4), packages/lib/:

- one folder per notebook, nested like the notebook tree; a note is
  ``<notebook>/<title>.md`` (``.html`` for an HTML-markup note), the file
  name made safe by ``friendlySafeFilename`` (unsafe characters → ``_``,
  50 characters) — services/interop/InteropService_Exporter_Md.ts,
  path-utils.ts;
- resources go to ``_resources/`` at the export root and are linked as
  ``../_resources/<name>`` (one ``../`` per notebook level); a link to
  another exported note becomes the relative path to its file, with only
  space, ``(`` and ``)`` URL-encoded (Md.ts, markdownUtils.ts
  ``escapeLinkUrl``); a link to a note outside the export stays ``:/<id>``;
- the body is the note body only — the title lives in the file name, or
  in the frontmatter (InteropService_Exporter_Md_frontmatter.ts);
- frontmatter keys, in this order: ``title``, ``updated``, ``created``,
  ``source``, ``author``, ``latitude``/``longitude``/``altitude``,
  ``completed?``, ``due``, ``tags``; dates as ``YYYY-MM-DD HH:mm:ssZ`` in
  UTC (utils/frontMatter.ts ``fieldOrder``, time.ts);
- a notebook icon is written to ``<notebook>/_folder.yml``.

Mapping: ``title``/``tags``/``created``/``updated`` onto the note; the
other keys kept verbatim; notebook folders stay folders.
"""

from __future__ import annotations

import re
from collections.abc import Iterator, Sequence

from .items import SourceItem
from .markdown import (
    NOT_A_NOTE_REASON,
    Doc,
    MarkdownSource,
    in_hidden_folder,
    is_markdown,
    markdown_doc,
)
from .models import ImportOptions, SkippedItem

RESOURCES = "_resources"
FOLDER_ICON = "_folder.yml"

#: Strong but shareable evidence (Joplin's own date format and resource
#: folder); a tool marker scores higher.
SCORE = 52

_JOPLIN_DATE_RE = re.compile(
    r"^(?:created|updated): \d{4}-\d{2}-\d{2} \d{2}:\d{2}:\d{2}Z$", re.MULTILINE
)
_RESOURCE_LINK_RE = re.compile(r"\]\((?:\.\./)+_resources/")
HTML_REASON = "Joplin note in HTML markup; this import takes Markdown notes only"


class JoplinSource(MarkdownSource):
    name = "joplin"
    label = "Joplin export"
    #: A note app: the whole folder is its notes (registry: ``note_vault``).
    note_vault = True

    def wants(self, path: str) -> bool:
        return not in_hidden_folder(path) and path.rsplit("/", 1)[-1] != FOLDER_ICON

    def detect(self, items: Sequence[SourceItem]) -> int:
        if any(".obsidian" in item.parts[:-1] for item in items):
            # An Obsidian vault that took over Joplin's notes: the vault's own
            # marker counts, not what is left of Joplin in a note.
            return 0
        for item in items:
            if not is_markdown(item.path):
                continue
            head = item.text[:2000]
            if head.startswith("---") and len(_JOPLIN_DATE_RE.findall(head)) >= 1:
                return SCORE
            if _RESOURCE_LINK_RE.search(item.text):
                return SCORE
        return 0

    def collect(
        self, items: Sequence[SourceItem], options: ImportOptions
    ) -> Iterator[Doc | SkippedItem]:
        for item in items:
            if item.suffix == ".html" and RESOURCES not in item.parts[:-1]:
                yield SkippedItem(item.path, HTML_REASON)
                continue
            if not is_markdown(item.path) or RESOURCES in item.parts[:-1]:
                yield SkippedItem(item.path, NOT_A_NOTE_REASON)
                continue
            yield markdown_doc(item, keep_unreadable=True)


SOURCE = JoplinSource()
