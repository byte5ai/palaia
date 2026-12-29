"""Obsidian vaults (#740).

Format rules, from Obsidian's own help (obsidianmd/obsidian-help, read at
dfcde45, the source of help.obsidian.md):

- the vault's settings live in ``.obsidian/`` ("Configuration folder");
  any folder starting with ``.`` (``.obsidian``, ``.trash``) is tool state;
- a note is a ``.md`` file and its name is the file name; ``.canvas``
  (JSON Canvas) and ``.base`` (YAML) are other file types, not notes
  ("Accepted file formats");
- properties are YAML; ``tags``, ``aliases``, ``cssclasses`` are default
  properties, ``tag``/``alias``/``cssclass`` their deprecated names
  ("Properties"); inline ``#tags`` may nest (``#inbox/to-read``) and need a
  non-digit ("Tags");
- links: ``[[Note]]``, ``[[Note|Alias]]``, ``[[Note#Heading]]``,
  ``[[Note#^block]]``, ``[[Folder/Note]]``, embeds ``![[…]]``, and Markdown
  links with a URL-encoded destination ("Internal links", "Embed files").

Callouts, ``%%comments%%`` and block ids are kept as written: they are
Markdown palaia stores unchanged (callouts are blockquotes, format spec E3).
"""

from __future__ import annotations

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

#: The configuration folder's default name (help.obsidian.md "Configuration
#: folder"); a user may rename it, so detection only scores what it sees.
CONFIG_FOLDER = ".obsidian"

#: Obsidian file types that are not notes ("Accepted file formats").
OTHER_TYPES = {
    ".canvas": "Obsidian canvas (JSON Canvas), not a note; this import takes notes only",
    ".base": "Obsidian base (a saved view, YAML), not a note; this import takes notes only",
}

#: Below basic-memory's 50: a basic-memory vault opened in Obsidian carries
#: ``.obsidian/`` and a ``permalink`` on most notes, and is basic-memory's.
SCORE = 45


class ObsidianSource(MarkdownSource):
    name = "obsidian"
    label = "Obsidian vault"
    #: A note app: the whole folder is its notes (registry: ``note_vault``).
    note_vault = True

    def wants(self, path: str) -> bool:
        return not in_hidden_folder(path)

    def detect(self, items: Sequence[SourceItem]) -> int:
        has_config = any(CONFIG_FOLDER in item.parts[:-1] for item in items)
        has_notes = any(
            is_markdown(item.path) and not in_hidden_folder(item.path) for item in items
        )
        return SCORE if has_config and has_notes else 0

    def collect(
        self, items: Sequence[SourceItem], options: ImportOptions
    ) -> Iterator[Doc | SkippedItem]:
        for item in items:
            if not is_markdown(item.path):
                yield SkippedItem(item.path, OTHER_TYPES.get(item.suffix, NOT_A_NOTE_REASON))
                continue
            yield markdown_doc(item, with_inline_tags=True, keep_unreadable=True)


SOURCE = ObsidianSource()
