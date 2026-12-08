"""Cline: the Memory Bank and Cline rules (#740).

Format rules, from Cline's docs (read 2026-12-08):

- the Memory Bank is ``memory-bank/`` in the project, plain Markdown, with
  six core files — ``projectbrief.md``, ``productContext.md``,
  ``activeContext.md``, ``systemPatterns.md``, ``techContext.md``,
  ``progress.md`` — and any additional files or folders the user adds
  (https://docs.cline.bot/best-practices/memory-bank);
- rules are ``.md`` files in ``.clinerules/`` or ``.cline/rules/``, with an
  optional ``paths`` frontmatter (https://docs.cline.bot/customization/
  cline-rules); a single ``.clinerules`` file is the older form (not on the
  current page; read as a rules file).

Mapping: memory-bank files are notes, the core files titled by their role
("Project brief", …); rules are standing instructions — type ``rule``.
No file carries dates: created/modified come from the file's mtime.
"""

from __future__ import annotations

from collections.abc import Iterator, Sequence

from .items import SourceItem
from .markdown import Doc, MarkdownSource, is_markdown, markdown_doc
from .models import ImportOptions, SkippedItem

MEMORY_BANK = "memory-bank"
#: The six core files and what the docs say each holds.
CORE_FILES: dict[str, str] = {
    "projectbrief.md": "Project brief",
    "productContext.md": "Product context",
    "activeContext.md": "Active context",
    "systemPatterns.md": "System patterns",
    "techContext.md": "Tech context",
    "progress.md": "Progress",
}
RULE_FOLDERS = ((".clinerules",), (".cline", "rules"))
LEGACY_RULES_FILE = ".clinerules"

#: The shared level of the tools' project files: a project with several
#: tools' files is a question to ask; below the note apps' own markers (see
#: ``claude_code_source.INSTRUCTIONS_SCORE``).
SCORE = 40

NOT_MEMORY_REASON = "not part of a Cline Memory Bank or Cline rules"


def _kind(path: str) -> str | None:
    parts = path.split("/")
    folders = parts[:-1]
    if parts[-1] == LEGACY_RULES_FILE:
        return "rule"
    if not is_markdown(path):
        return None
    for rule_folder in RULE_FOLDERS:
        width = len(rule_folder)
        if any(tuple(folders[i : i + width]) == rule_folder for i in range(len(folders))):
            return "rule"
    if MEMORY_BANK in folders:
        return "memory"
    if len(parts) == 1:
        return "root"
    return None


class ClineSource(MarkdownSource):
    name = "cline"
    label = "Cline Memory Bank"

    def wants(self, path: str) -> bool:
        return _kind(path) is not None

    def detect(self, items: Sequence[SourceItem]) -> int:
        for item in items:
            kind = _kind(item.path)
            if kind == "rule" or (kind in ("memory", "root") and item.name in CORE_FILES):
                return SCORE
        return 0

    def collect(
        self, items: Sequence[SourceItem], options: ImportOptions
    ) -> Iterator[Doc | SkippedItem]:
        root_is_bank = any(item.path in CORE_FILES for item in items)
        for item in items:
            kind = _kind(item.path)
            if kind == "rule":
                title = "Cline rules" if item.name == LEGACY_RULES_FILE else None
                yield markdown_doc(
                    item, default_title=title, title_from_heading=title is None, note_type="rule"
                )
            elif kind == "root" and not root_is_bank:
                yield SkippedItem(item.path, NOT_MEMORY_REASON)
            else:
                yield markdown_doc(
                    item,
                    default_title=CORE_FILES.get(item.name),
                    title_from_heading=item.name not in CORE_FILES,
                )


SOURCE = ClineSource()
