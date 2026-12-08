"""OpenClaw agent workspaces (#740).

Format rules, from https://docs.openclaw.ai/concepts/agent-workspace and
/concepts/memory (read 2026-12-08) and openclaw/openclaw (4e061ce):

- the workspace (default ``~/.openclaw/workspace``; per agent
  ``workspace-<agentId>``) holds ``MEMORY.md`` (curated long-term memory),
  ``memory/YYYY-MM-DD.md`` or ``memory/YYYY-MM-DD-<slug>.md`` (daily notes;
  the session-memory hook writes ``YYYY-MM-DD-HHMM.md``), ``USER.md``
  (the user model: current directives, no dates);
- ``AGENTS.md`` (operating instructions), ``SOUL.md`` (persona),
  ``IDENTITY.md`` (name, vibe), ``BOOT.md``, ``BOOTSTRAP.md`` are persona
  and instructions; ``HEARTBEAT.md`` and ``TOOLS.md`` are retired
  (docs/reference/templates); ``DREAMS.md`` is the generated Dream Diary
  for human review; ``memory/dreaming/`` holds generated phase reports,
  ``memory/.dreams/`` the session corpus, ``memory/imports/<tool>/`` copies
  OpenClaw imported from other tools; ``skills/`` are skills.

Mapping: ``MEMORY.md`` and each daily note are notes (a daily note's date
is its created time); ``USER.md`` is a ``person`` note. Persona,
instruction, generated and copied files are reported with the reason.
"""

from __future__ import annotations

import re
from collections.abc import Iterator, Sequence

from palaia_hub.vault import permalink as pl

from .items import SourceItem
from .markdown import (
    Doc,
    MarkdownSource,
    first_heading,
    folder,
    in_hidden_folder,
    is_markdown,
    markdown_doc,
    read_note,
    stem,
)
from .models import ImportOptions, SkippedItem
from .timestamps import filename_date

MEMORY_FILE = "MEMORY.md"
USER_FILE = "USER.md"
PERSONA_FILES = frozenset({"SOUL.md", "IDENTITY.md"})
#: Files only an OpenClaw workspace has, next to its memory.
SCORE = 89

SKIP_REASONS: dict[str, str] = {
    "AGENTS.md": "OpenClaw operating instructions, not memory",
    "SOUL.md": "OpenClaw persona, not memory",
    "IDENTITY.md": "OpenClaw agent identity (name, vibe), not memory",
    "BOOT.md": "OpenClaw startup checklist, not memory",
    "BOOTSTRAP.md": "OpenClaw first-run ritual, not memory",
    "HEARTBEAT.md": "retired OpenClaw file that OpenClaw no longer reads",
    "TOOLS.md": "retired OpenClaw file that OpenClaw no longer reads",
    "DREAMS.md": "OpenClaw Dream Diary (generated review output), not memory",
    "dreams.md": "OpenClaw Dream Diary (generated review output), not memory",
}
_DATE_PREFIX_RE = re.compile(r"^\d{4}-\d{2}-\d{2}-?")
_WORD_RE = re.compile(r"[^\W\d_]")
DREAMING_REASON = "OpenClaw dreaming phase report (generated), not memory"
IMPORTS_REASON = (
    "copy of another tool's memory that OpenClaw imported; import that tool's own files instead"
)


def _memory_folder_index(parts: Sequence[str]) -> int | None:
    folders = list(parts[:-1])
    return len(folders) - 1 - folders[::-1].index("memory") if "memory" in folders else None


class OpenClawSource(MarkdownSource):
    name = "openclaw"
    label = "OpenClaw workspace"

    def wants(self, path: str) -> bool:
        parts = path.split("/")
        if in_hidden_folder(path) or "skills" in parts[:-1] or not is_markdown(path):
            return False
        return (
            parts[-1] in (MEMORY_FILE, USER_FILE)
            or parts[-1] in SKIP_REASONS
            or _memory_folder_index(parts) is not None
        )

    def detect(self, items: Sequence[SourceItem]) -> int:
        roots = {folder(item.path) for item in items if item.name in PERSONA_FILES}
        for item in items:
            parts = item.parts
            if item.name in (MEMORY_FILE, USER_FILE) and folder(item.path) in roots:
                return SCORE
            index = _memory_folder_index(parts)
            if index is not None and "/".join(parts[:index]) in roots:
                return SCORE
        return 0

    def collect(
        self, items: Sequence[SourceItem], options: ImportOptions
    ) -> Iterator[Doc | SkippedItem]:
        for item in items:
            parts = item.parts
            index = _memory_folder_index(parts)
            if index is not None:
                below = parts[index + 1 : -1]
                if below[:1] == ("dreaming",):
                    yield SkippedItem(item.path, DREAMING_REASON)
                elif below[:1] == ("imports",):
                    yield SkippedItem(item.path, IMPORTS_REASON)
                else:
                    yield self._daily(item)
            elif item.name in SKIP_REASONS:
                yield SkippedItem(item.path, SKIP_REASONS[item.name])
            elif item.name == USER_FILE:
                yield markdown_doc(
                    item, default_title=_titled("OpenClaw user profile", item), note_type="person"
                )
            else:
                yield markdown_doc(item, default_title=_titled("OpenClaw long-term memory", item))

    def _daily(self, item: SourceItem) -> Doc | SkippedItem:
        # A daily note is named by its date (its created time). Its title is
        # the first heading when that holds no date or version, else the
        # name's slug (``2026-11-21-vendor-pitch``), else the date alone,
        # which the import replaces by its fallback title (the hook's
        # ``YYYY-MM-DD-HHMM`` has no words to name the note by).
        day = filename_date(item.path)
        if day is None:
            return markdown_doc(item, title_from_heading=True)
        heading = first_heading(read_note(item).body)
        slug = _DATE_PREFIX_RE.sub("", stem(item.path))
        if heading and not pl.volatility_violations(heading):
            title = heading
        elif _WORD_RE.search(slug):
            title = slug
        else:
            title = day
        return markdown_doc(item, default_title=title)


def _titled(base: str, item: SourceItem) -> str:
    where = folder(item.path)
    return f"{base} ({where})" if where else base


SOURCE = OpenClawSource()
