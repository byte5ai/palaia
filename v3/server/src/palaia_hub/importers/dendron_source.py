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
  link is ``[[dendron://vault/note]]``, ``vault`` being the vault's name:
  its ``seed`` or ``name`` in ``dendron.yml``, else the last folder of its
  ``fsPath`` (``VaultUtils.getName``, packages/common-all/src/vault.ts);
  ``dendron.yml`` lists the vaults under ``workspace.vaults`` (older
  versions: ``vaults``);
- tags are ``#foo`` (must start with a letter) or a frontmatter ``tags``
  list, shorthand for a link to ``tags.foo`` (dendron.topic.tags.md).

Mapping: the dotted hierarchy becomes folders of the permalink
(``imported/dendron/vault/a/b/c-…``); ``id``/``desc`` stay as keys;
``*.schema.yml`` files are schemas, not notes. A cross-vault link resolves
in the vault it names only; a vault the import does not hold leaves the
link as written.
"""

from __future__ import annotations

import posixpath
import re
from collections.abc import Iterator, Mapping, Sequence
from typing import Any

from palaia_hub.vault import frontmatter as fm

from .items import SourceItem
from .markdown import (
    NOT_A_NOTE_REASON,
    Doc,
    LinkIndex,
    LinkTarget,
    MarkdownSource,
    folder,
    in_hidden_folder,
    is_markdown,
    markdown_doc,
    read_note,
    rewrite_links,
    stem,
)
from .models import ImportOptions, MappedNote, SkippedItem

WORKSPACE_CONFIG = "dendron.yml"
WORKSPACE_FILES = frozenset({WORKSPACE_CONFIG, "dendron.code-workspace"})
#: ``dendron.yml`` or a schema file: only Dendron writes these.
SCORE = 94
#: Dendron's frontmatter on most notes without the workspace file.
FRONTMATTER_SCORE = 54

SCHEMA_REASON = "Dendron schema (a hierarchy template), not a note"
CONFIG_REASON = "Dendron workspace settings; read for the vault names, not imported"
#: Dendron tags start with a letter and may carry dots (``#example.my-tag``).
TAG_RE = re.compile(r"(?<![^\s(])#(?P<tag>[A-Za-z][\w.-]*)")
_CROSS_VAULT_RE = re.compile(r"^dendron://(?P<vault>[^/]+)/(?P<note>.+)$")


def hierarchy_path(path: str) -> str:
    """``vault/a.b.c.md`` → ``vault/a/b/c.md`` (the permalink's readable path)."""
    parts = [part for part in stem(path).split(".") if part]
    base = folder(path)
    joined = "/".join(parts) if parts else stem(path)
    return f"{base}/{joined}.md" if base else f"{joined}.md"


def _workspace_vaults(config: SourceItem) -> list[Mapping[str, Any]]:
    """The vault entries ``dendron.yml`` lists (none when it cannot be read)."""
    # The frontmatter reader's YAML loader refuses alias bombs.
    parsed = fm.parse(f"---\n{fm.normalize_newlines(config.text)}\n---\n")
    workspace = parsed.frontmatter.get("workspace")
    listed = workspace.get("vaults") if isinstance(workspace, Mapping) else None
    if listed is None:
        listed = parsed.frontmatter.get("vaults")
    if not isinstance(listed, list):
        return []
    return [vault for vault in listed if isinstance(vault, Mapping)]


def vault_folders(items: Sequence[SourceItem]) -> dict[str, str]:
    """``vault name -> its folder`` in the import (``""`` for the import root).

    The names ``dendron.yml`` gives (``seed``, ``name``, else the last folder
    of ``fsPath``); without a readable ``dendron.yml``, a folder's own name,
    if no other folder of the import has that name too.
    """
    found: dict[str, str] = {}
    for config in (item for item in items if item.name == WORKSPACE_CONFIG):
        base = folder(config.path)
        for vault in _workspace_vaults(config):
            fs_path = vault.get("fsPath")
            if not isinstance(fs_path, str) or not fs_path.strip():
                continue
            where = posixpath.normpath(posixpath.join(base, fs_path.strip()))
            if where == ".." or where.startswith("../") or where.startswith("/"):
                continue
            label = vault.get("seed") or vault.get("name") or posixpath.basename(where)
            found.setdefault(str(label), "" if where == "." else where)
    if found:
        return found
    by_name: dict[str, set[str]] = {}
    for item in items:
        parts = item.parts[:-1]
        for depth in range(1, len(parts) + 1):
            by_name.setdefault(parts[depth - 1], set()).add("/".join(parts[:depth]))
    return {name: next(iter(folders)) for name, folders in by_name.items() if len(folders) == 1}


class DendronSource(MarkdownSource):
    name = "dendron"
    label = "Dendron vault"
    #: A note app: the whole folder is its notes (registry: ``note_vault``).
    note_vault = True

    def __init__(self, vaults: Mapping[str, str] | None = None) -> None:
        #: The vault folders of the import being mapped; ``None`` on the
        #: registered source, which reads them afresh for every import.
        self.vaults = vaults

    def wants(self, path: str) -> bool:
        name = path.rsplit("/", 1)[-1]
        if in_hidden_folder(path):
            return False
        return name == WORKSPACE_CONFIG or name not in WORKSPACE_FILES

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
            if item.name == WORKSPACE_CONFIG:
                yield SkippedItem(item.path, CONFIG_REASON)
                continue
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
                keep_unreadable=True,
            )

    def map(
        self, items: Sequence[SourceItem], options: ImportOptions
    ) -> Iterator[MappedNote | SkippedItem]:
        if self.vaults is None:
            return DendronSource(vault_folders(items)).map(items, options)
        return super().map(items, options)

    def link_body(self, doc: Doc, body: str, index: LinkIndex) -> str:
        return rewrite_links(
            body,
            wiki=lambda target: self._wiki(target, doc.path, index),
            markdown=lambda href: index.markdown(href, doc.path),
            alias_left=True,
        )

    def _wiki(self, target: str, from_path: str, index: LinkIndex) -> LinkTarget | None:
        cross = _CROSS_VAULT_RE.match(target.strip())
        if cross is None:
            return index.wiki(target, from_path)
        where = (self.vaults or {}).get(cross.group("vault"))
        if where is None:
            return None  # a vault this import does not hold
        note = cross.group("note").strip()
        return index.note(f"{where}/{note}.md" if where else f"{note}.md")


SOURCE = DendronSource()
