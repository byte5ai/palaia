"""Letta memory filesystem (MemFS) (#740).

Format rules, from https://docs.letta.com/concepts/memfs (read 2026-12-08)
and letta-ai/letta-code (9a60a23): src/agent/memory-filesystem.ts,
memory-format.ts, src/memory-frontmatter.ts:

- the memory repo of an agent is ``~/.letta/agents/<agent-id>/memory/``,
  a git repository;
- current format (a root ``MEMORY.md`` exists): root ``MEMORY.md`` is a
  frontmatter-free index; every other root ``.md`` is in-context memory
  named by its label (``persona.md``) with exactly ``name`` and
  ``description`` frontmatter; a subfolder is memory only when it — and
  every folder above it — has its own ``MEMORY.md`` index
  (``isProjectedMemoryPath``); ``skills/`` is never memory;
- older format (no root ``MEMORY.md``): files below ``system/`` are in
  context, every other file is memory too; frontmatter ``description``
  (required), ``read_only``, ``limit``;
- no timestamps in the files; dates live only in the git history.

Mapping: one note per memory file, titled by ``name`` (else the label);
``human`` is a ``person`` note, ``persona`` (the agent's own instructions)
a ``rule``, everything else a ``note``; ``description``/``limit``/
``read_only`` kept as keys. Index files become notes whose links point at
the imported files. Times: the file's mtime (git history is not part of
the import).
"""

from __future__ import annotations

from collections.abc import Iterator, Sequence

from .items import SourceItem
from .markdown import (
    Doc,
    MarkdownSource,
    folder,
    in_hidden_folder,
    is_markdown,
    markdown_doc,
    read_note,
    stem,
)
from .models import ImportOptions, SkippedItem

INDEX = "MEMORY.md"
SYSTEM = "system"
TYPES = {"human": "person", "persona": "rule"}
#: Letta's exact frontmatter (name + description) with a bare index.
SCORE = 86

NOT_PROJECTED_REASON = "not memory for Letta: a folder on its path has no MEMORY.md index"


def _memory_root(path: str) -> str:
    """The memory root a path sits in: ``agents/<id>/memory`` or the import root."""
    parts = path.split("/")
    for i in range(len(parts) - 3):
        if parts[i] == "agents" and parts[i + 2] == "memory":
            return "/".join(parts[: i + 3])
    return ""


def _relative(path: str, root: str) -> str:
    return path[len(root) + 1 :] if root else path


class LettaSource(MarkdownSource):
    name = "letta"
    label = "Letta memory (MemFS)"

    def wants(self, path: str) -> bool:
        if not is_markdown(path) or in_hidden_folder(path):
            return False
        relative = _relative(path, _memory_root(path))
        return "skills" not in relative.split("/")[:-1]

    def detect(self, items: Sequence[SourceItem]) -> int:
        wanted = [item for item in items if self.wants(item.path)]
        roots = {_memory_root(item.path) for item in wanted}
        for root in roots:
            in_root = [item for item in wanted if _memory_root(item.path) == root]
            index = next((i for i in in_root if _relative(i.path, root) == INDEX), None)
            for item in in_root:
                relative = _relative(item.path, root)
                front = read_note(item).frontmatter
                if index is not None and "/" not in relative and relative != INDEX:
                    if set(front) == {"name", "description"} and not read_note(index).frontmatter:
                        return SCORE
                if index is None and relative.startswith(f"{SYSTEM}/") and "description" in front:
                    return SCORE
        return 0

    def collect(
        self, items: Sequence[SourceItem], options: ImportOptions
    ) -> Iterator[Doc | SkippedItem]:
        indexes = {item.path for item in items if item.name == INDEX}
        for item in items:
            root = _memory_root(item.path)
            relative = _relative(item.path, root)
            current = f"{root}/{INDEX}".lstrip("/") in indexes
            if current and not _projected(relative, root, indexes):
                yield SkippedItem(item.path, NOT_PROJECTED_REASON)
                continue
            if item.name == INDEX:
                where = folder(relative)
                title = f"Letta memory index ({where})" if where else "Letta memory index"
                yield markdown_doc(item, default_title=title)
                continue
            label = stem(relative.removeprefix(f"{SYSTEM}/"))
            parsed = read_note(item)
            front = dict(parsed.frontmatter)
            name = front.pop("name", None)
            if isinstance(name, str) and name.strip():
                front["title"] = name.strip()
            yield (
                markdown_doc(
                    item,
                    default_title=label,
                    note_type=TYPES.get(label, "note"),
                    front=front,
                    body=parsed.body,
                )
                if not parsed.malformed
                else markdown_doc(item)
            )


def _projected(relative: str, root: str, indexes: set[str]) -> bool:
    folders = relative.split("/")[:-1]
    for depth in range(1, len(folders) + 1):
        index = "/".join([*([root] if root else []), *folders[:depth], INDEX])
        if index not in indexes:
            return False
    return True


SOURCE = LettaSource()
