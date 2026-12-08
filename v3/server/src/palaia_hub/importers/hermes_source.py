"""Hermes Agent memory (#740).

Format rules, from NousResearch/hermes-agent (bb817f4):

- the files are ``<HERMES_HOME>/memories/MEMORY.md`` (the agent's notes)
  and ``USER.md`` (the user profile); ``HERMES_HOME`` is ``~/.hermes``, a
  profile's is ``~/.hermes/profiles/<name>`` (tools/memory_tool.py
  ``get_memory_dir``, tools/memory_tool_store.py, hermes_constants.py);
- entries are joined with ``ENTRY_DELIMITER = "\\n§\\n"``, no header, no
  frontmatter, no dates or tags; Hermes reads them back by splitting on the
  delimiter, stripping each entry, dropping empty ones and keeping the first
  of duplicates (memory_tool_store.py); hand edits may put blank lines
  around ``§``;
- ``*.lock``, ``*.bak.<ts>`` and ``.mem_*`` files are locks, backups and
  temporary files.

Mapping: one note per entry (issue #740), titled by its first line; the
identity is the file plus a hash of the entry text, so a re-run after
Hermes added or removed entries imports only the new ones. Times: the
file's mtime (entries carry none).
"""

from __future__ import annotations

import re
from collections.abc import Iterator, Sequence

from .items import SourceItem
from .markdown import Doc, MarkdownSource, first_line, folder, normalized_text, short_hash
from .models import ImportOptions, SkippedItem
from .timestamps import source_times

FILES = {"MEMORY.md": "memory", "USER.md": "user"}
MEMORY_FOLDER = "memories"
#: The delimiter is Hermes's own; no other tool writes it.
SCORE = 91
#: Only MEMORY.md/USER.md in a ``memories/`` folder (one entry, no delimiter).
FOLDER_SCORE = 61

# The delimiter line, tolerating blank lines around it (hand edits).
_DELIMITER_RE = re.compile(r"\n\s*\n?§\s*\n")
_DELIMITER_LINE_RE = re.compile(r"^§\s*$", re.MULTILINE)


def split_entries(text: str) -> list[str]:
    """The entries of a Hermes memory file, as Hermes reads them."""
    entries: list[str] = []
    for raw in _DELIMITER_RE.split("\n" + text + "\n"):
        entry = raw.strip()
        if entry and entry not in entries:
            entries.append(entry)
    return entries


class HermesSource(MarkdownSource):
    name = "hermes"
    label = "Hermes Agent memory"

    def wants(self, path: str) -> bool:
        parts = path.split("/")
        return parts[-1] in FILES and (len(parts) == 1 or parts[-2] == MEMORY_FOLDER)

    def detect(self, items: Sequence[SourceItem]) -> int:
        files = [item for item in items if self.wants(item.path)]
        if any(_DELIMITER_LINE_RE.search(item.text) for item in files):
            return SCORE
        others = [item for item in items if item.suffix == ".md" and not self.wants(item.path)]
        in_folder = any(item.parts[-2:-1] == (MEMORY_FOLDER,) for item in files)
        return FOLDER_SCORE if in_folder and not others else 0

    def collect(
        self, items: Sequence[SourceItem], options: ImportOptions
    ) -> Iterator[Doc | SkippedItem]:
        for item in items:
            entries = split_entries(normalized_text(item))
            if not entries:
                yield SkippedItem(item.path, "no entries; nothing to import")
                continue
            kind = FILES[item.name]
            base = folder(item.path)
            for number, entry in enumerate(entries, start=1):
                yield Doc(
                    item=item,
                    key=f"{item.path}#entry-{short_hash(entry)}",
                    display_path=f"{base}/{kind}.md".lstrip("/"),
                    title=first_line(entry, limit=70) or f"Hermes {kind} entry {number}",
                    body=entry + "\n",
                    times=source_times(item),
                    provenance={"entry": number, "file": item.name},
                    linkable=False,
                )


SOURCE = HermesSource()
