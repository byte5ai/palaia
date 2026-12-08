"""Dendron vaults (#740).

Format rules, from dendronhq/dendron (4420715) and its wiki
(dendronhq/dendron-site fbc0776, wiki.dendron.so):

- a workspace has ``dendron.yml`` (and ``dendron.code-workspace``); a vault
  folder holds ``root.md``, ``root.schema.yml`` and the notes
  (dendron.topic.workspace.md; nextjs-template fixture);
- the hierarchy is in the file name: ``a.b.c.md`` is ``c`` below ``a.b``
  (fixture file names such as ``features.collection.one.md``);
- frontmatter ``id``, ``title``, ``desc``, ``updated``, ``created`` — the
  times as unix timestamps in milliseconds (dendron.topic.frontmatter.md;
  13-digit values in the fixtures); custom keys are left alone;
- a wikilink alias goes on the LEFT: ``[[alias|note.name]]``
  (dendron.topic.links.wiki-link.md), the reverse of Obsidian; a cross-vault
  link is ``[[dendron://vault/note]]``;
- tags are ``#foo`` (must start with a letter) or a frontmatter ``tags``
  list, shorthand for a link to ``tags.foo`` (dendron.topic.tags.md).

Mapping: the dotted hierarchy becomes folders of the permalink
(``imported/dendron/vault/a/b/c-…``); ``id``/``desc`` stay as keys;
``*.schema.yml`` files are schemas, not notes.
"""

from __future__ import annotations

import re
from collections.abc import Iterator, Sequence

from .items import SourceItem
from .markdown import (
    NOT_A_NOTE_REASON,
    Doc,
    LinkIndex,
    MarkdownSource,
    folder,
    in_hidden_folder,
    is_markdown,
    markdown_doc,
    read_note,
    rewrite_links,
    stem,
)
from .models import ImportOptions, SkippedItem

WORKSPACE_FILES = frozenset({"dendron.yml", "dendron.code-workspace"})
#: ``dendron.yml`` or a schema file: only Dendron writes these.
SCORE = 94
#: Dendron's frontmatter on most notes without the workspace file.
FRONTMATTER_SCORE = 54

SCHEMA_REASON = "Dendron schema (a hierarchy template), not a note"
#: Dendron tags start with a letter and may carry dots (``#example.my-tag``).
TAG_RE = re.compile(r"(?<![^\s(])#(?P<tag>[A-Za-z][\w.-]*)")
_CROSS_VAULT_RE = re.compile(r"^dendron://[^/]+/")


def hierarchy_path(path: str) -> str:
    """``vault/a.b.c.md`` → ``vault/a/b/c.md`` (the permalink's readable path)."""
    parts = [part for part in stem(path).split(".") if part]
    base = folder(path)
    joined = "/".join(parts) if parts else stem(path)
    return f"{base}/{joined}.md" if base else f"{joined}.md"


class DendronSource(MarkdownSource):
    name = "dendron"
    label = "Dendron vault"

    def wants(self, path: str) -> bool:
        return not in_hidden_folder(path) and path.rsplit("/", 1)[-1] not in WORKSPACE_FILES

    def detect(self, items: Sequence[SourceItem]) -> int:
        names = {item.name for item in items}
        if names & {"dendron.yml"} or any(name.endswith(".schema.yml") for name in names):
            return SCORE
        notes = [item for item in items if is_markdown(item.path)]
        if not notes:
            return 0
        dendron_like = 0
        for item in notes:
            front = read_note(item).frontmatter
            if "id" in front and isinstance(front.get("updated"), int):
                dendron_like += 1
        return FRONTMATTER_SCORE if dendron_like * 2 > len(notes) else 0

    def collect(
        self, items: Sequence[SourceItem], options: ImportOptions
    ) -> Iterator[Doc | SkippedItem]:
        for item in items:
            if item.name.endswith(".schema.yml"):
                yield SkippedItem(item.path, SCHEMA_REASON)
                continue
            if not is_markdown(item.path):
                yield SkippedItem(item.path, NOT_A_NOTE_REASON)
                continue
            leaf = stem(item.path).rsplit(".", 1)[-1]
            yield markdown_doc(
                item,
                default_title=leaf,
                with_inline_tags=True,
                tag_pattern=TAG_RE,
                display_path=hierarchy_path(item.path),
            )

    def link_body(self, doc: Doc, body: str, index: LinkIndex) -> str:
        return rewrite_links(
            body,
            wiki=lambda target: index.wiki(_CROSS_VAULT_RE.sub("", target), doc.path),
            markdown=lambda href: index.markdown(href, doc.path),
            alias_left=True,
        )


SOURCE = DendronSource()
