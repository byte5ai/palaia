"""Any folder of Markdown files — the fallback profile (#740).

No tool marker, so no tool dialect beyond what most Markdown note tools
share: YAML frontmatter, ``[[wikilinks]]`` by file name, relative Markdown
links, inline ``#tags``. Title from frontmatter ``title``, else the first
``# heading``, else the file name (issue #740, "Plain Markdown folder");
dates from frontmatter, a date in the file name, else the file's mtime.
Hidden folders (``.git``, ``.obsidian``, ``.trash``, …) are tool state.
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

#: A generic fallback: any profile with real evidence outranks it.
SCORE = 10


class MarkdownFolderSource(MarkdownSource):
    name = "markdown"
    label = "Markdown folder"

    def wants(self, path: str) -> bool:
        return not in_hidden_folder(path) and not path.rsplit("/", 1)[-1].startswith(".")

    def detect(self, items: Sequence[SourceItem]) -> int:
        return (
            SCORE if any(is_markdown(item.path) and self.wants(item.path) for item in items) else 0
        )

    def collect(
        self, items: Sequence[SourceItem], options: ImportOptions
    ) -> Iterator[Doc | SkippedItem]:
        for item in items:
            if not is_markdown(item.path):
                yield SkippedItem(item.path, NOT_A_NOTE_REASON)
                continue
            yield markdown_doc(
                item, title_from_heading=True, with_inline_tags=True, keep_unreadable=True
            )


SOURCE = MarkdownFolderSource()
