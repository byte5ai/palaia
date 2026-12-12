"""Gemini CLI memory: GEMINI.md files and the private project memory (#740).

Format rules, from google-gemini/gemini-cli (main 47337ee; v0.20.0 for the
retired memory tool):

- context files are ``GEMINI.md``: global ``~/.gemini/GEMINI.md``, in the
  workspace, its parents and subdirectories (docs/cli/gemini-md.md); the
  name is configurable (``context.fileName``, e.g. ``AGENTS.md``) — this
  profile reads the default name; ``@file.md`` imports pull other files in
  (docs/reference/memport.md);
- the old ``save_memory`` tool appended facts to the global file under
  ``## Gemini Added Memories``, one ``- <fact>`` item each
  (packages/core/src/tools/memoryTool.ts at v0.20.0: ``MEMORY_SECTION_HEADER``,
  ``- ${processedText}``; a fact keeps its own line breaks, and a user may
  wrap one by hand); the section ends at the next ``## `` heading;
- the private per-project memory is ``~/.gemini/tmp/<project>/memory/``
  with a ``MEMORY.md`` index (config/storage.ts ``getProjectMemoryDir``,
  memoryTool.ts ``PROJECT_MEMORY_INDEX_FILENAME``); the format of other
  files there is not documented.

Mapping: a GEMINI.md is a standing instruction — type ``rule``; its "Gemini
Added Memories" section is facts, not instructions, and becomes a note of
its own with each fact as a ``- [memory] …`` observation (format spec §5.1
reads only explicit categories; a fact over several lines becomes one line,
as Markdown reads a list item's continuation lines). Other text in the
section stays in the instructions note. ``@file`` imports stay as written.
The private project memory files become notes.
"""

from __future__ import annotations

import re
from collections.abc import Iterator, Sequence

from .items import SourceItem
from .markdown import (
    MALFORMED_REASON,
    Doc,
    MarkdownSource,
    folder,
    is_markdown,
    markdown_doc,
    read_note,
    shown_folder,
)
from .models import ImportOptions, SkippedItem
from .timestamps import source_times

CONTEXT_FILE = "GEMINI.md"
MEMORY_SECTION_HEADER = "## Gemini Added Memories"

#: Saved memories or the private memory folder: only Gemini CLI writes them.
MEMORY_SCORE = 87
#: Context files only: the shared level of the tools' project files, below
#: the note apps' own markers (see ``claude_code_source.INSTRUCTIONS_SCORE``).
INSTRUCTIONS_SCORE = 40

_ITEM_RE = re.compile(r"^\s*[-*]\s+(?P<text>.+?)\s*$")


def _in_memory_folder(path: str) -> bool:
    parts = path.split("/")[:-1]
    return any(
        parts[i] == "tmp" and parts[i + 2] == "memory" for i in range(len(parts) - 2)
    ) or parts[:1] == ["memory"]


def split_added_memories(body: str) -> tuple[str, list[str]]:
    """``(body without the saved facts, the saved facts)``.

    A fact is a list item of the section with the lines that continue it:
    indented ones, and (lazy continuation) unindented ones right below it.
    Any other text of the section stays in the body, where the header stood.
    """
    lines = body.split("\n")
    try:
        start = next(i for i, line in enumerate(lines) if line.strip() == MEMORY_SECTION_HEADER)
    except StopIteration:
        return body, []
    end = next((i for i in range(start + 1, len(lines)) if lines[i].startswith("## ")), len(lines))
    facts: list[str] = []
    other: list[str] = []
    open_fact = False
    after_blank = False
    for line in lines[start + 1 : end]:
        match = _ITEM_RE.match(line)
        if match:
            facts.append(match.group("text"))
            open_fact, after_blank = True, False
        elif not line.strip():
            after_blank = True
        elif open_fact and (line[:1] in (" ", "\t") or not after_blank) and line[:1] != "#":
            facts[-1] = f"{facts[-1]} {line.strip()}"
            after_blank = False
        else:
            other.append(line)
            open_fact, after_blank = False, False
    rest = [*lines[:start], *other, *lines[end:]]
    return "\n".join(rest).strip("\n") + "\n", facts


def _where(path: str) -> str:
    where = shown_folder(path)
    # ``.gemini/GEMINI.md``, sent with its path from the home folder, is the
    # global file: titled like a bare ``GEMINI.md`` imported from ``~/.gemini``.
    if where == ".gemini" or where.endswith("/.gemini"):
        where = where.removesuffix(".gemini").rstrip("/")
    return f" for {where}" if where else ""


class GeminiCliSource(MarkdownSource):
    name = "gemini-cli"
    label = "Gemini CLI memory"

    def wants(self, path: str) -> bool:
        if not is_markdown(path):
            return False
        name = path.rsplit("/", 1)[-1]
        if name == CONTEXT_FILE:
            return True
        if _in_memory_folder(path):
            return "skills" not in path.split("/")[:-1]
        return path == "MEMORY.md"

    def detect(self, items: Sequence[SourceItem]) -> int:
        wanted = [item for item in items if self.wants(item.path)]
        for item in wanted:
            if item.name == "MEMORY.md" and item.parts[-4::2] == ("tmp", "memory"):
                return MEMORY_SCORE  # ~/.gemini/tmp/<project>/memory/MEMORY.md
            if item.name == CONTEXT_FILE and MEMORY_SECTION_HEADER in item.text:
                return MEMORY_SCORE
        # A bare ``memory/MEMORY.md`` may as well be Claude Code's auto memory
        # (``projects/<project>/memory/``): the shared level, so the user is asked.
        bare_index = any(
            item.name == "MEMORY.md" and _in_memory_folder(item.path) for item in wanted
        )
        if bare_index or any(item.name == CONTEXT_FILE for item in wanted):
            return INSTRUCTIONS_SCORE
        return 0

    def collect(
        self, items: Sequence[SourceItem], options: ImportOptions
    ) -> Iterator[Doc | SkippedItem]:
        for item in items:
            if item.name != CONTEXT_FILE:
                title = "Gemini CLI project memory" if item.name == "MEMORY.md" else None
                yield markdown_doc(item, default_title=title, title_from_heading=title is None)
                continue
            parsed = read_note(item)
            if parsed.malformed:
                yield SkippedItem(item.path, MALFORMED_REASON)
                continue
            rest, facts = split_added_memories(parsed.body)
            if rest.strip() or parsed.frontmatter:
                yield markdown_doc(
                    item,
                    default_title=f"Gemini CLI instructions{_where(item.path)}",
                    note_type="rule",
                    front=parsed.frontmatter,
                    body=rest,
                )
            if facts:
                yield Doc(
                    item=item,
                    key=f"{item.path}#gemini-added-memories",
                    display_path=f"{folder(item.path)}/gemini-added-memories.md".lstrip("/"),
                    title=f"Gemini added memories{_where(item.path)}",
                    body="\n".join(f"- [memory] {fact}" for fact in facts) + "\n",
                    times=source_times(item),
                    provenance={"section": MEMORY_SECTION_HEADER.removeprefix("## ")},
                    linkable=False,
                )


SOURCE = GeminiCliSource()
