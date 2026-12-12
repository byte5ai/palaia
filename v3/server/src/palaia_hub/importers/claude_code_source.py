"""Claude Code memory: CLAUDE.md files, rules and auto memory (#740).

Format rules, from https://code.claude.com/docs/en/memory (read
2026-12-08) unless noted:

- instruction files: ``~/.claude/CLAUDE.md`` (user), ``./CLAUDE.md`` or
  ``./.claude/CLAUDE.md`` (project), ``./CLAUDE.local.md`` (local), and
  ``CLAUDE.md``/``CLAUDE.local.md`` in subdirectories; ``@path`` imports
  pull other files in (resolved relative to the importing file);
- rules: every ``.md`` below ``.claude/rules/`` (or ``~/.claude/rules/``),
  recursively; ``paths`` is the only frontmatter key Claude Code reads;
- auto memory: ``~/.claude/projects/<project>/memory/`` with ``MEMORY.md``
  as the index ("one line per memory") and one file per memory; Claude
  records the kind as frontmatter ``type`` (``user``, ``feedback``,
  ``project``, ``reference``) and the write time as ``modified`` (ISO
  8601). Files written by Claude Code on the dev host (2026-12-08) carry
  ``name`` and ``description`` and nest ``type``/``modified`` under a
  ``metadata`` map; both shapes are read.

Mapping: instruction files and rules are standing instructions for agents
— palaia type ``rule`` (format spec §6), not facts; ``@path`` imports stay
as written (the files they name are project files, not memory, and are
not pulled in). Each auto-memory file is one note titled by its ``name``;
``feedback`` memories (how to work) become ``rule``, the other kinds
``note``, with the kind kept as ``memory_type``. ``MEMORY.md`` is imported
too (older versions kept memories in it directly); its links to memory
files point at the imported notes.
"""

from __future__ import annotations

from collections.abc import Iterator, Mapping, Sequence
from typing import Any

from .items import SourceItem
from .markdown import (
    Doc,
    MarkdownSource,
    folder,
    is_markdown,
    markdown_doc,
    read_note,
    shown_folder,
)
from .models import ImportOptions, SkippedItem

INSTRUCTION_FILES = frozenset({"CLAUDE.md", "CLAUDE.local.md"})
MEMORY_INDEX = "MEMORY.md"
MEMORY_TYPES = frozenset({"user", "feedback", "project", "reference"})

#: Auto memory: only Claude Code writes typed memory files next to a
#: ``MEMORY.md`` index below ``projects/<project>/memory/``. A typed note
#: without that index is no evidence: note apps use ``type: project`` too.
MEMORY_SCORE = 88
#: Instruction files only: the same level as the other tools' project
#: files, so a project holding several tools' files is a question to ask;
#: below the note apps' own markers (Obsidian 45, basic-memory 50), since a
#: notes vault often holds a ``CLAUDE.md`` and is still the vault.
INSTRUCTIONS_SCORE = 40

NOT_MEMORY_REASON = (
    "not a Claude Code memory file (only CLAUDE.md, CLAUDE.local.md, .claude/rules/ "
    "and auto-memory files are imported)"
)


def _kind(path: str) -> str | None:
    """``instructions``, ``rule``, ``memory`` or ``root`` for a wanted path."""
    parts = path.split("/")
    name = parts[-1]
    if not is_markdown(path):
        return None
    if name in INSTRUCTION_FILES:
        return "instructions"
    folders = parts[:-1]
    if folders[:1] == ["rules"] or any(
        folders[i] == ".claude" and folders[i + 1] == "rules" for i in range(len(folders) - 1)
    ):
        return "rule"
    if folders[:1] == ["memory"] or folders[:1] == ["agent-memory"]:
        return "memory"
    if any(
        folders[i] == "projects" and folders[i + 2] == "memory" for i in range(len(folders) - 2)
    ):
        return "memory"
    if any(folders[i] == "agent-memory" and len(folders) > i + 1 for i in range(len(folders))):
        return "memory"
    if len(parts) == 1:
        return "root"
    return None


def _memory_fields(front: Mapping[str, Any]) -> tuple[str | None, tuple[str, Any] | None]:
    """``(type, (field, modified))`` from the top level or the ``metadata`` map."""
    raw = front.get("metadata")
    nested: Mapping[str, Any] = raw if isinstance(raw, Mapping) else {}
    kind = front.get("type", nested.get("type"))
    if "modified" in front:
        modified: tuple[str, Any] | None = ("modified", front["modified"])
    elif "modified" in nested:
        modified = ("metadata.modified", nested["modified"])
    else:
        modified = None
    return (str(kind) if kind is not None else None), modified


def _instruction_title(path: str) -> str:
    local = path.endswith("CLAUDE.local.md")
    where = shown_folder(path)
    if where == ".claude" or where.endswith("/.claude"):
        where = where.removesuffix(".claude").rstrip("/")
    base = "Claude Code local instructions" if local else "Claude Code instructions"
    return f"{base} for {where}" if where else base


class ClaudeCodeSource(MarkdownSource):
    name = "claude-code"
    label = "Claude Code memory"

    def wants(self, path: str) -> bool:
        return _kind(path) is not None

    def detect(self, items: Sequence[SourceItem]) -> int:
        kinds = {item.path: _kind(item.path) for item in items}
        indexed = {
            folder(item.path)
            for item in items
            if item.name == MEMORY_INDEX and kinds[item.path] in ("memory", "root")
        }
        for item in items:
            if kinds[item.path] not in ("memory", "root") or item.name == MEMORY_INDEX:
                continue
            if folder(item.path) not in indexed:
                continue
            kind, _ = _memory_fields(read_note(item).frontmatter)
            if kind in MEMORY_TYPES:
                return MEMORY_SCORE
        if any(kind in ("instructions", "rule") for kind in kinds.values()):
            return INSTRUCTIONS_SCORE
        # An index without typed memory files (older auto memory kept the
        # memories in MEMORY.md itself) is as likely another tool's.
        if any(kinds[item.path] == "memory" and item.name == MEMORY_INDEX for item in items):
            return INSTRUCTIONS_SCORE
        return 0

    def collect(
        self, items: Sequence[SourceItem], options: ImportOptions
    ) -> Iterator[Doc | SkippedItem]:
        root_is_memory = any(item.path == MEMORY_INDEX for item in items)
        for item in items:
            kind = _kind(item.path)
            if kind == "root" and not root_is_memory:
                yield SkippedItem(item.path, NOT_MEMORY_REASON)
            elif kind == "instructions":
                yield markdown_doc(
                    item, default_title=_instruction_title(item.path), note_type="rule"
                )
            elif kind == "rule":
                yield markdown_doc(item, title_from_heading=True, note_type="rule")
            elif item.name == MEMORY_INDEX:
                yield self._index(item)
            else:
                yield self._memory(item)

    def _index(self, item: SourceItem) -> Doc | SkippedItem:
        parts = item.parts
        project = parts[-3] if len(parts) >= 3 and parts[-2] == "memory" else ""
        title = "Claude Code memory index"
        if project.strip("-"):
            title = f"{title} for {project.strip('-')}"
        return markdown_doc(item, default_title=title)

    def _memory(self, item: SourceItem) -> Doc | SkippedItem:
        parsed = read_note(item)
        if parsed.malformed:
            return markdown_doc(item)  # reports the broken frontmatter
        front = parsed.frontmatter
        kind, modified = _memory_fields(front)
        name = front.get("name")
        mapped = {key: value for key, value in front.items() if key not in ("name", "type")}
        if isinstance(name, str) and name.strip():
            mapped["title"] = name.strip()
        doc = markdown_doc(
            item,
            title_from_heading=True,
            note_type="rule" if kind == "feedback" else "note",
            front=mapped,
            body=parsed.body,
            consumed=("modified",) if "modified" in front else (),
            tool_updated=modified,
        )
        if isinstance(doc, Doc) and kind is not None:
            doc.frontmatter["memory_type"] = kind
        return doc


SOURCE = ClaudeCodeSource()
