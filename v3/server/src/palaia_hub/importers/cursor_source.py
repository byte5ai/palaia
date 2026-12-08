"""Cursor project rules (#740).

Format rules, from the Cursor rules documentation (cursor.com/docs/
context/rules, which served the page now hosted at docs.grok.com/build/
agents-window/rules on 2026-12-08) and Cursor's forum:

- project rules are ``.mdc`` files in ``.cursor/rules/``, nested folders
  allowed; a plain ``.md`` there is ignored by Cursor;
- frontmatter ``description`` (string), ``globs`` (comma-separated
  patterns, usually unquoted) and ``alwaysApply`` (``true``/``false``);
- ``.cursorrules`` in the project root is the legacy single file, "still
  supported but will be deprecated" (forum.cursor.com);
- Cursor's "Memories" were removed in 2.1 (forum.cursor.com, staff answer
  not verified): there is nothing else to import.

Mapping: every rule is a standing instruction — type ``rule``, titled by
its file name (the rule's name in Cursor), ``description``/``globs``/
``alwaysApply`` kept as keys. Unquoted ``globs`` such as ``*.tsx`` are no
valid YAML (``*`` starts an alias); Cursor reads them anyway, so a
frontmatter YAML rejects is read line by line as ``key: value`` text.
"""

from __future__ import annotations

import re
from collections.abc import Iterator, Sequence
from typing import Any

from palaia_hub.vault import frontmatter as fm

from .items import SourceItem
from .markdown import Doc, MarkdownSource, markdown_doc, normalized_text, stem
from .models import ImportOptions, SkippedItem

RULES_FOLDER = (".cursor", "rules")
LEGACY_FILE = ".cursorrules"
#: The shared level of the tools' project files, below the note apps' own
#: markers (see ``claude_code_source.INSTRUCTIONS_SCORE``).
SCORE = 40

IGNORED_MD_REASON = "Cursor ignores .md files in .cursor/rules (only .mdc rules apply)"

_LINE_RE = re.compile(r"^(?P<key>[A-Za-z_][\w-]*):\s*(?P<value>.*?)\s*$")


def _in_rules_folder(path: str) -> bool:
    folders = path.split("/")[:-1]
    return any(tuple(folders[i : i + 2]) == RULES_FOLDER for i in range(len(folders)))


def lenient_frontmatter(text: str) -> tuple[dict[str, Any], str] | None:
    """Frontmatter read as ``key: value`` lines when YAML refuses it."""
    if not text.startswith("---\n"):
        return None
    lines = text.split("\n")
    try:
        end = next(i for i in range(1, len(lines)) if lines[i].strip() == "---")
    except StopIteration:
        return None
    front: dict[str, Any] = {}
    for line in lines[1:end]:
        match = _LINE_RE.match(line)
        if match is None:
            return None
        value: Any = match.group("value")
        if value in ("true", "false"):
            value = value == "true"
        front[match.group("key")] = value
    body = "\n".join(lines[end + 1 :]).lstrip("\n")
    return front, body


class CursorSource(MarkdownSource):
    name = "cursor"
    label = "Cursor rules"

    def wants(self, path: str) -> bool:
        name = path.rsplit("/", 1)[-1]
        if name == LEGACY_FILE or name.endswith(".mdc"):
            return True
        return _in_rules_folder(path) and name.endswith(".md")

    def detect(self, items: Sequence[SourceItem]) -> int:
        return (
            SCORE if any(item.name == LEGACY_FILE or item.suffix == ".mdc" for item in items) else 0
        )

    def collect(
        self, items: Sequence[SourceItem], options: ImportOptions
    ) -> Iterator[Doc | SkippedItem]:
        for item in items:
            if item.name == LEGACY_FILE:
                yield markdown_doc(item, default_title="Cursor rules", note_type="rule")
                continue
            if item.suffix != ".mdc":
                yield SkippedItem(item.path, IGNORED_MD_REASON)
                continue
            text = normalized_text(item)
            parsed = fm.parse(text)
            front, body = parsed.frontmatter, parsed.body
            if parsed.malformed:
                lenient = lenient_frontmatter(text)
                if lenient is None:
                    yield markdown_doc(item)  # reports the broken frontmatter
                    continue
                front, body = lenient
            yield markdown_doc(
                item, default_title=stem(item.path), note_type="rule", front=front, body=body
            )


SOURCE = CursorSource()
