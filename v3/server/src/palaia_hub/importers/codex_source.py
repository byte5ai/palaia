"""OpenAI Codex memories (#740).

Format rules, from openai/codex (main 375ea5c, codex-rs/) and the memories
page (learn.chatgpt.com/docs/customization/memories, read 2026-12-08: "Treat
these files as generated state"):

- the store is ``$CODEX_HOME/memories/`` (v1) or ``memories_v2/`` (v2),
  ``CODEX_HOME`` defaulting to ``~/.codex`` (protocol/src/memory_version.rs,
  utils/home-dir);
- ``raw_memories.md`` (v1): ``# Raw Memories`` and one section per thread —
  ``## Thread `<id>```, then ``updated_at:`` (RFC 3339), ``cwd:``,
  ``rollout_path:``, ``rollout_summary_file:`` lines, a blank line and the
  model-written memory, itself usually starting with a ``---`` YAML block
  (``description``, ``task``, ``task_group``, ``task_outcome``, ``cwd``,
  ``keywords``) (memories/write/src/storage.rs ``rebuild_raw_memories_file``;
  stage_one_system.md);
- ``rollout_summaries/<YYYY-MM-DDTHH-MM-SS>-<hash>[-<slug>].md``: header
  lines ``thread_id:``, ``updated_at:``, ``rollout_path:``, ``cwd:`` and an
  optional ``git_branch:``, a blank line, then the model-written summary
  starting with ``# <one-sentence summary>`` (storage.rs
  ``write_rollout_summary_for_thread``);
- ``MEMORY.md``: model-written blocks starting ``# Task Group: <name>``
  (consolidation.md); ``memory_summary.md``: model-written, first line
  ``v1`` (consolidation.md, workspace.rs);
- ``skills/`` (procedures the memory agent wrote), ``.git/``,
  ``phase2_workspace_diff.md`` (transient) and ``extensions/`` are not
  memory content.

Mapping: one note per task group of ``MEMORY.md``, one per thread of
``raw_memories.md``, one per rollout summary, one for
``memory_summary.md``; the header lines become ``codex_*`` keys
(``thread_id``, ``cwd``, …) and ``updated_at`` the note's time. These are
model-generated; ``--as capture`` sends them through the curator instead.
"""

from __future__ import annotations

import re
from collections.abc import Iterator, Sequence
from typing import Any

from palaia_hub.vault import frontmatter as fm

from .claude_code_source import repaired_frontmatter
from .items import SourceItem
from .markdown import (
    Doc,
    MarkdownSource,
    absorb_frontmatter,
    first_heading,
    first_line,
    folder,
    is_markdown,
    normalized_text,
    stem,
)
from .models import ImportOptions, SkippedItem
from .timestamps import source_times

STORES = ("memories", "memories_v2")
MEMORY = "MEMORY.md"
SUMMARY = "memory_summary.md"
RAW = "raw_memories.md"
ROLLOUTS = "rollout_summaries"
TRANSIENT = frozenset({"phase2_workspace_diff.md"})
#: Files only Codex's memory pipeline writes.
SCORE = 92

SKILL_REASON = "Codex memory skill (a procedure the memory agent wrote), not a memory"
NOT_MEMORY_REASON = "not a Codex memory file"

_THREAD_RE = re.compile(r"^## Thread `(?P<id>[^`]+)`\s*$", re.MULTILINE)
_TASK_GROUP_RE = re.compile(r"^# Task Group:\s*(?P<name>.+?)\s*$", re.MULTILINE)
_HEADER_RE = re.compile(r"^(?P<key>[a-z_]+):\s?(?P<value>.*)$")
#: The timestamp prefix of a rollout summary's file name; the permalink
#: drops it (the time is in the frontmatter, and a date would make the
#: permalink volatile).
_ROLLOUT_TIME_RE = re.compile(r"^\d{4}-\d{2}-\d{2}T\d{2}-\d{2}-\d{2}-")
ROLLOUT_KEYS = ("thread_id", "updated_at", "rollout_path", "cwd", "git_branch")
RAW_KEYS = ("updated_at", "cwd", "rollout_path", "rollout_summary_file")


def _store_parts(path: str) -> tuple[str, ...]:
    """The path below the memories store (the store may be the import root)."""
    parts = tuple(path.split("/"))
    for i, part in enumerate(parts[:-1]):
        if part in STORES:
            return parts[i + 1 :]
    return parts


def header_lines(text: str, keys: Sequence[str]) -> tuple[dict[str, str], str]:
    """Leading ``key: value`` lines (only ``keys``) and the text after them."""
    lines = text.split("\n")
    header: dict[str, str] = {}
    index = 0
    while index < len(lines):
        match = _HEADER_RE.match(lines[index])
        if match is None or match.group("key") not in keys:
            break
        header[match.group("key")] = match.group("value").strip()
        index += 1
    return header, "\n".join(lines[index:]).strip("\n")


def split_sections(text: str, pattern: re.Pattern[str]) -> list[tuple[str, str]]:
    """``(heading group, section text incl. heading)`` for each match."""
    matches = list(pattern.finditer(text))
    sections: list[tuple[str, str]] = []
    for number, match in enumerate(matches):
        end = matches[number + 1].start() if number + 1 < len(matches) else len(text)
        sections.append((match.group(1).strip(), text[match.start() : end].strip("\n")))
    return sections


class CodexSource(MarkdownSource):
    name = "codex"
    label = "Codex memories"

    def wants(self, path: str) -> bool:
        if not is_markdown(path):
            return False
        parts = _store_parts(path)
        if parts[0].startswith(".") or parts[0] in ("extensions",) or parts[-1] in TRANSIENT:
            return False
        in_store = any(part in STORES for part in path.split("/")[:-1])
        if parts[0] == "skills":
            return in_store
        if len(parts) == 1:
            return parts[0] in (MEMORY, SUMMARY, RAW)
        return parts[0] == ROLLOUTS and len(parts) == 2

    def detect(self, items: Sequence[SourceItem]) -> int:
        for item in items:
            if not self.wants(item.path):
                continue
            if item.name == RAW and item.text.startswith("# Raw Memories"):
                return SCORE
            if item.name == SUMMARY or _store_parts(item.path)[0] == ROLLOUTS:
                if item.name == SUMMARY or item.text.startswith("thread_id:"):
                    return SCORE
        return 0

    def collect(
        self, items: Sequence[SourceItem], options: ImportOptions
    ) -> Iterator[Doc | SkippedItem]:
        for item in items:
            parts = _store_parts(item.path)
            text = normalized_text(item)
            if parts[0] == "skills":
                yield SkippedItem(item.path, SKILL_REASON)
            elif parts[0] == ROLLOUTS:
                yield self._rollout(item, text)
            elif item.name == RAW:
                yield from self._raw(item, text)
            elif item.name == MEMORY:
                yield from self._memory(item, text)
            elif item.name == SUMMARY:
                yield Doc(
                    item=item,
                    title="Codex memory summary",
                    body=text,
                    times=source_times(item, use_filename=False),
                )
            else:
                yield SkippedItem(item.path, NOT_MEMORY_REASON)

    def _rollout(self, item: SourceItem, text: str) -> Doc | SkippedItem:
        header, body = header_lines(text, ROLLOUT_KEYS)
        if not body.strip():
            return SkippedItem(item.path, "rollout summary without text; nothing to import")
        updated = header.get("updated_at")
        title = first_heading(body) or stem(item.path)
        return Doc(
            item=item,
            title=title,
            body=body + "\n",
            display_path=f"{folder(item.path)}/{_ROLLOUT_TIME_RE.sub('', item.name)}",
            frontmatter={
                f"codex_{key}": value for key, value in header.items() if key != "updated_at"
            },
            times=source_times(
                item,
                tool_created=("updated_at", updated),
                tool_updated=("updated_at", updated),
                use_filename=False,
            ),
        )

    def _raw(self, item: SourceItem, text: str) -> Iterator[Doc | SkippedItem]:
        sections = split_sections(text, _THREAD_RE)
        if not sections:
            yield SkippedItem(item.path, "no thread sections (## Thread `<id>`); nothing to import")
            return
        for thread, section in sections:
            after_heading = section.split("\n", 1)[1] if "\n" in section else ""
            header, rest = header_lines(after_heading.lstrip("\n"), RAW_KEYS)
            if not rest.strip():
                yield SkippedItem(
                    f"{item.path}#{thread}", "thread without memory text; nothing to import"
                )
                continue
            parsed = fm.parse(rest)
            front: dict[str, Any] = parsed.frontmatter
            body = parsed.body
            if parsed.malformed:
                # The model wrote it: "description: Fix: the login" is no YAML.
                front, body = repaired_frontmatter(rest) or ({}, rest)
            absorbed = absorb_frontmatter(front)
            updated = header.get("updated_at")
            description = front.get("description")
            title = (
                (str(description).strip() if description else "")
                or first_line(body, limit=70)
                or f"Codex thread {thread}"
            )
            yield Doc(
                item=item,
                key=f"{item.path}#thread-{thread}",
                display_path=f"{folder(item.path)}/raw-memories.md".lstrip("/"),
                title=title,
                body=body.strip("\n") + "\n",
                tags=absorbed.tags,
                frontmatter={
                    **{k: v for k, v in absorbed.extra.items() if k != "description"},
                    **({"description": description} if description else {}),
                    "codex_thread_id": thread,
                    **{
                        f"codex_{key}": value
                        for key, value in header.items()
                        if key != "updated_at"
                    },
                },
                provenance=absorbed.provenance,
                times=source_times(
                    item,
                    tool_created=("updated_at", updated),
                    tool_updated=("updated_at", updated),
                    use_filename=False,
                ),
                linkable=False,
            )

    def _memory(self, item: SourceItem, text: str) -> Iterator[Doc | SkippedItem]:
        if not text.strip():
            yield SkippedItem(item.path, "empty file; nothing to import")
            return
        sections = split_sections(text, _TASK_GROUP_RE)
        times = source_times(item, use_filename=False)
        if not sections:
            yield Doc(item=item, title="Codex memory", body=text, times=times)
            return
        first = _TASK_GROUP_RE.search(text)
        preamble = text[: first.start()].strip() if first else ""
        if preamble:
            yield Doc(
                item=item,
                key=f"{item.path}#preamble",
                title="Codex memory",
                body=preamble + "\n",
                times=times,
                linkable=False,
            )
        for name, section in sections:
            yield Doc(
                item=item,
                key=f"{item.path}#task-group-{name}",
                display_path=f"{folder(item.path)}/task-groups.md".lstrip("/"),
                title=name,
                body=section + "\n",
                times=times,
                linkable=False,
            )


SOURCE = CodexSource()
