"""OpenClaw: agent workspaces, memory-wiki vaults and Knowledge vaults (#740, #742).

Format rules from https://docs.openclaw.ai (concepts/agent-workspace,
concepts/memory, concepts/multi-agent, concepts/user-model,
concepts/memory-provenance, plugins/memory-wiki, plugins/knowledge) and
openclaw/openclaw at ``87c4681`` (2026-12-11; release 2026.12.8), checked
against OpenClaw 2026.12.8 installed from npm:

- an agent workspace (default ``~/.openclaw/workspace``; other agents
  ``~/.openclaw/workspace-<agentId>`` — ``resolveAgentWorkspaceDir`` in
  ``src/agents/agent-scope-config.ts``; a configured
  ``agents.defaults.workspace`` root gives ``<root>/<agentId>``; ``openclaw
  agents list --json`` names every agent's ``workspace``) holds
  ``MEMORY.md`` (curated long-term memory), ``memory/YYYY-MM-DD.md`` or
  ``memory/YYYY-MM-DD-<slug>.md`` (daily notes; the session-memory hook
  writes ``YYYY-MM-DD-<slug>.md``, its slug a model's or the local
  ``HHMM``, ``-2`` … on a clash — ``src/hooks/bundled/session-memory``),
  ``USER.md`` (the user model) and, per Gateway profile,
  ``users/<profile-id>/USER.md``;
- ``AGENTS.md``, ``SOUL.md``, ``IDENTITY.md``, ``BOOT.md``, ``BOOTSTRAP.md``
  are instructions and persona; ``HEARTBEAT.md`` and ``TOOLS.md`` are
  retired; ``DREAMS.md`` is the generated Dream Diary, ``memory/dreaming/``
  generated phase reports, ``memory/.dreams/`` and ``memory/.session-memory/``
  tool state, ``memory/imports/<tool>/`` copies OpenClaw made of other tools'
  memory; ``skills/`` are skills. ``openclaw agents add`` seeds ``USER.md``
  from a template that asks to be filled in; unfilled, it holds no memory;
- a memory-wiki vault (``~/.openclaw/wiki/main``; per agent
  ``~/.openclaw/wiki/<agentId>`` with ``vault.scope: agent``;
  ``extensions/memory-wiki/src/vault.ts``) holds ``WIKI.md``, ``AGENTS.md``,
  ``index.md`` (generated), ``inbox.md`` (the user's), pages in
  ``entities/``, ``concepts/``, ``syntheses/``, ``sources/`` (each folder
  with a generated ``index.md``), generated dashboards in ``reports/`` and
  ``_views/``. A ``sources/`` page whose ``sourceType`` is
  ``memory-bridge``, ``memory-bridge-events`` or ``memory-unsafe-local`` is
  a copy of memory files (``extensions/memory-wiki/src/bridge.ts``);
- a Knowledge vault (``~/.openclaw/knowledge/stores/<vaultId>/vault/``)
  holds one Markdown record per page, claim or relationship, each starting
  with ``format: knowledge-record-v1``, an ``id`` (the identity, never the
  file name), ``kind``, ``title``, ``recorded_at``/``updated_at`` and
  ``lifecycle`` (``active``, ``superseded``, ``withdrawn``, ``merged``).

Mapping (``docs/import-mappings.md`` "OpenClaw"): ``MEMORY.md``, each daily
note, every wiki page and every active Knowledge record is a note; ``USER.md``
and personal ``users/<id>/USER.md`` are ``person`` notes. A note from
``workspace-<agentId>`` carries ``import.agent``, every workspace note its
``import.workspace`` folder and every wiki note its ``import.wiki_vault``, so
one import of ``~/.openclaw`` keeps agents apart. Persona, instruction,
generated, copied and unfilled template files are reported with the reason.
"""

from __future__ import annotations

import re
from collections.abc import Iterator, Mapping, Sequence
from typing import Any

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
    normalized_text,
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
_AGENT_WORKSPACE_RE = re.compile(r"^workspace-(.+)$")
DREAMING_REASON = "OpenClaw dreaming phase report (generated), not memory"
IMPORTS_REASON = (
    "copy of another tool's memory that OpenClaw imported; import that tool's own files instead"
)
USER_TEMPLATE_REASON = "OpenClaw's USER.md template, never filled in; no memory in it"
NOT_MEMORY_REASON = (
    "not OpenClaw memory: only MEMORY.md, USER.md, memory/, memory-wiki and Knowledge "
    "vaults are imported"
)
#: ``USER.md`` as ``openclaw agents add`` seeds it (docs/reference/templates/USER.md,
#: OpenClaw 2026.12.8): only this whole file, unchanged, is the unfilled template.
_USER_TEMPLATE = (
    "# USER.md - User Model\n"
    "\n"
    "Store stable user preferences and profile facts as directives that can guide future "
    "sessions.\n"
    "\n"
    "Use one directive per entry:\n"
    "\n"
    "```md\n"
    "- Prefer concise progress updates during implementation work.\n"
    "```\n"
    "\n"
    "- Begin each directive with an imperative such as `Always`, `Never`, or `Prefer`.\n"
    "- Keep only current directives; no date or status metadata is required.\n"
    "- When a preference changes, replace the old directive in place. If history matters, "
    "record it with its observation date in `memory/YYYY-MM-DD.md`, not here.\n"
    "- Keep stable communication style, relationships, and active-project context here. Put "
    "durable non-profile facts and decisions in `MEMORY.md`.\n"
    "- Save this file at the workspace root as `USER.md`. It loads every session with a "
    "separate 4,000-character budget. All text counts, including comments and history; the "
    "loader does not filter them.\n"
    "\n"
    "## Directives\n"
    "\n"
    "Replace the example below with a real directive before you save this file. Never leave a "
    "placeholder directive.\n"
    "\n"
    "- Prefer ...\n"
    "\n"
    "## Related\n"
    "\n"
    "- [Agent workspace](/concepts/agent-workspace)\n"
)

# ------------------------------------------------------------- memory-wiki

WIKI_MARKER = "WIKI.md"
#: The text ``openclaw wiki init`` writes into ``WIKI.md``.
WIKI_MARKER_TEXT = "maintained by the OpenClaw memory-wiki plugin"
_WIKI_FOLDERS = frozenset({"entities", "concepts", "syntheses", "sources", "reports", "_views"})
_WIKI_ROOT_FILES = frozenset({WIKI_MARKER, "index.md", "inbox.md", "log.md"})
WIKI_SKIP_REASONS: dict[str, str] = {
    WIKI_MARKER: "memory-wiki vault overview (generated), not memory",
    "AGENTS.md": "memory-wiki instructions for agents (generated), not memory",
    "log.md": "memory-wiki log (generated), not memory",
}
WIKI_INDEX_REASON = "memory-wiki page index (generated), not memory"
WIKI_REPORT_REASON = "memory-wiki dashboard (generated), not memory"
WIKI_BRIDGE_REASON = (
    "memory-wiki copy of OpenClaw memory files (bridge); the files themselves are imported "
    "from the workspace"
)
WIKI_EMPTY_INBOX_REASON = "memory-wiki inbox as created, nothing written in it"
#: ``inbox.md`` as ``openclaw wiki init`` creates it.
WIKI_INBOX_SCAFFOLD = "# Inbox\n\nDrop raw ideas, questions, and source links here.\n"
_WIKI_BRIDGE_TYPES = frozenset({"memory-bridge", "memory-bridge-events", "memory-unsafe-local"})
_WIKI_GENERATED_FOLDERS = frozenset({"reports", "_views"})

# --------------------------------------------------------------- Knowledge

KNOWLEDGE_FORMAT = "knowledge-record-v1"
_KNOWLEDGE_MARKER = KNOWLEDGE_FORMAT.encode()
_KNOWLEDGE_FOLDERS = frozenset({"knowledge", "vault"})
#: Claim kinds that are a palaia note type of the same name.
_KNOWLEDGE_CLAIM_TYPES = frozenset({"decision"})


def _memory_folder_index(parts: Sequence[str]) -> int | None:
    folders = list(parts[:-1])
    return len(folders) - 1 - folders[::-1].index("memory") if "memory" in folders else None


def _is_wiki_overview(item: SourceItem) -> bool:
    return item.name == WIKI_MARKER and WIKI_MARKER_TEXT in item.text


def _is_knowledge_record(item: SourceItem) -> bool:
    if _KNOWLEDGE_MARKER not in item.data:
        return False
    return read_note(item).frontmatter.get("format") == KNOWLEDGE_FORMAT


def _within(path: str, root: str) -> str | None:
    """``path`` relative to ``root``, or ``None`` when it lies outside."""
    if not root:
        return path
    return path[len(root) + 1 :] if path.startswith(f"{root}/") else None


def _workspace_provenance(root: Sequence[str]) -> dict[str, Any]:
    """Which workspace (and, from ``workspace-<id>``, which agent) a file is from."""
    if not root:
        return {}
    provenance: dict[str, Any] = {"workspace": "/".join(root)}
    match = _AGENT_WORKSPACE_RE.match(root[-1])
    if match:
        provenance["agent"] = match.group(1)
    return provenance


class OpenClawSource(MarkdownSource):
    name = "openclaw"
    label = "OpenClaw workspace"

    def wants(self, path: str) -> bool:
        parts = path.split("/")
        folders = set(parts[:-1])
        if (
            in_hidden_folder(path)
            or "skills" in folders
            or "node_modules" in folders
            or not is_markdown(path)
        ):
            return False
        return (
            parts[-1] in (MEMORY_FILE, USER_FILE)
            or parts[-1] in SKIP_REASONS
            or parts[-1] in _WIKI_ROOT_FILES
            or _memory_folder_index(parts) is not None
            or bool(folders & (_WIKI_FOLDERS | _KNOWLEDGE_FOLDERS))
        )

    def detect(self, items: Sequence[SourceItem]) -> int:
        roots = {folder(item.path) for item in items if item.name in PERSONA_FILES}
        for item in items:
            if _is_wiki_overview(item) or (is_markdown(item.path) and _is_knowledge_record(item)):
                return SCORE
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
        # The deepest vault first: a vault inside another is its own.
        wiki_roots = sorted(
            {folder(item.path) for item in items if _is_wiki_overview(item)},
            key=len,
            reverse=True,
        )
        for item in items:
            root = next((r for r in wiki_roots if _within(item.path, r) is not None), None)
            if root is not None:
                yield self._wiki(item, root)
            elif _is_knowledge_record(item):
                yield self._knowledge(item)
            else:
                yield self._workspace(item)

    # ---------------------------------------------------------- workspace

    def _workspace(self, item: SourceItem) -> Doc | SkippedItem:
        parts = item.parts
        index = _memory_folder_index(parts)
        if index is not None:
            below = parts[index + 1 : -1]
            if below[:1] == ("dreaming",):
                return SkippedItem(item.path, DREAMING_REASON)
            if below[:1] == ("imports",):
                return SkippedItem(item.path, IMPORTS_REASON)
            return _with(self._daily(item), _workspace_provenance(parts[:index]))
        if item.name in SKIP_REASONS:
            return SkippedItem(item.path, SKIP_REASONS[item.name])
        if item.name == USER_FILE:
            if normalized_text(item).strip() == _USER_TEMPLATE.strip():
                return SkippedItem(item.path, USER_TEMPLATE_REASON)
            if len(parts) >= 3 and parts[-3] == "users":
                profile = parts[-2]
                where = parts[:-3]
                doc = markdown_doc(
                    item,
                    default_title=_titled(f"OpenClaw personal user profile {profile}", where),
                    note_type="person",
                )
                return _with(doc, {**_workspace_provenance(where), "profile": profile})
            doc = markdown_doc(
                item,
                default_title=_titled("OpenClaw user profile", parts[:-1]),
                note_type="person",
            )
            return _with(doc, _workspace_provenance(parts[:-1]))
        if item.name == MEMORY_FILE:
            doc = markdown_doc(item, default_title=_titled("OpenClaw long-term memory", parts[:-1]))
            return _with(doc, _workspace_provenance(parts[:-1]))
        return SkippedItem(item.path, NOT_MEMORY_REASON)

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

    # -------------------------------------------------------- memory-wiki

    def _wiki(self, item: SourceItem, root: str) -> Doc | SkippedItem:
        relative = _within(item.path, root) or item.path
        inside = relative.split("/")
        if inside[0] in _WIKI_GENERATED_FOLDERS:
            return SkippedItem(item.path, WIKI_REPORT_REASON)
        if inside[-1] == "index.md":
            return SkippedItem(item.path, WIKI_INDEX_REASON)
        if relative in WIKI_SKIP_REASONS:
            return SkippedItem(item.path, WIKI_SKIP_REASONS[relative])
        provenance = {"wiki_vault": root} if root else {}
        if relative == "inbox.md":
            if normalized_text(item).strip() == WIKI_INBOX_SCAFFOLD.strip():
                return SkippedItem(item.path, WIKI_EMPTY_INBOX_REASON)
            doc = markdown_doc(item, default_title=_titled("OpenClaw wiki inbox", root.split("/")))
            return _with(doc, provenance)
        if len(inside) == 1 or inside[0] not in _WIKI_FOLDERS:
            return SkippedItem(item.path, NOT_MEMORY_REASON)
        front = read_note(item).frontmatter
        if front.get("sourceType") in _WIKI_BRIDGE_TYPES:
            return SkippedItem(item.path, WIKI_BRIDGE_REASON)
        doc = markdown_doc(
            item,
            title_from_heading=True,
            note_type="person" if front.get("entityType") == "person" else "note",
            tool_created=_tool_time(front, "ingestedAt"),
            tool_updated=_tool_time(front, "updatedAt"),
            consumed=("ingestedAt", "updatedAt"),
        )
        return _with(doc, provenance)

    # ---------------------------------------------------------- Knowledge

    def _knowledge(self, item: SourceItem) -> Doc | SkippedItem:
        front = read_note(item).frontmatter
        record_id = str(front.get("id") or "").strip()
        lifecycle = front.get("lifecycle")
        if lifecycle not in (None, "active"):
            return SkippedItem(
                item.path,
                f"OpenClaw Knowledge record {record_id or item.path} is {lifecycle}; only "
                f"active records are imported (its history stays in the Knowledge vault)",
            )
        claim_kind = front.get("claim_kind")
        doc = markdown_doc(
            item,
            title_from_heading=True,
            note_type=claim_kind if claim_kind in _KNOWLEDGE_CLAIM_TYPES else "note",
            tool_created=_tool_time(front, "recorded_at"),
            tool_updated=_tool_time(front, "updated_at"),
            consumed=("recorded_at", "updated_at"),
        )
        if isinstance(doc, Doc):
            doc.display_path = _knowledge_display_path(item.parts)
            if record_id:
                # Knowledge names a record by its id, never by its file name.
                doc.key = f"knowledge:{record_id}"
        return doc


def _knowledge_display_path(parts: Sequence[str]) -> str | None:
    """``knowledge/stores/<vaultId>/vault/…`` read as ``knowledge/<vaultId>/…``."""
    if "knowledge" not in parts:
        return None
    at = list(parts).index("knowledge")
    rest = list(parts[at + 1 :])
    if len(rest) > 3 and rest[0] == "stores" and rest[2] == "vault":
        return "/".join([*parts[: at + 1], rest[1], *rest[3:]])
    return None


def _tool_time(front: Mapping[str, Any], key: str) -> tuple[str, Any] | None:
    value = front.get(key)
    return (key, value) if value is not None else None


def _with(doc: Doc | SkippedItem, provenance: Mapping[str, Any]) -> Doc | SkippedItem:
    if isinstance(doc, Doc):
        doc.provenance.update(provenance)
    return doc


def _titled(base: str, where: Sequence[str]) -> str:
    place = "/".join(where)
    return f"{base} ({place})" if place else base


SOURCE = OpenClawSource()
