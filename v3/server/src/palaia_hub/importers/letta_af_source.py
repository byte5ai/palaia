"""Import the memory blocks of Letta agent files (``.af``) (issue #742).

An agent file is Letta's JSON export of one or more agents
(https://github.com/letta-ai/agent-file, Apache-2.0; ``client.agents.
export_file(agent_id=…)`` or the ADE's Export). Current Letta keeps an
agent's memory as files (the ``letta`` source); ``.af`` is the legacy route
and the way agents are shared. Only memory blocks are imported: message
history, tools, the system prompt and model settings are not memory.

Two schemas, both read (agent-file commit ``78212eb``, 2026-03-24):

- ``AgentFileSchema`` (Letta 0.12 and later; every example since agent-file
  ``6b406bf``, 2025-10-31): ``{"agents": [{"id", "name", "block_ids",
  "messages", …}], "blocks": [{"id", "label", "value", "description",
  "limit", "read_only", "metadata", …}], "metadata", "created_at"}``. Block
  ids (``block-0``) are local to the file, and blocks carry no times: the
  file's ``created_at`` dates them;
- the older ``AgentSchema`` (Letta 0.6, agent-file ``11b649a``): one agent,
  ``{"name", "core_memory": [{"label", "value", "description", "limit",
  "metadata_", "created_at", "updated_at"}], "messages", …}``.

Some published files hold the JSON as a JSON string (serialized twice); it
is read through. The fixtures are real agent files from agent-file (see the
fixture's README).

Mapping: one note per block under ``<agent name>/``, titled ``<agent
name>: <label>``; ``human`` is a ``person`` note, ``persona`` a ``rule``
(as for ``letta``), everything else a ``note``; ``--as capture`` sends them
to the inbox instead. The identity is agent name and block label (block ids
change with every export), so a re-exported agent is found again.
"""

from __future__ import annotations

from collections.abc import Iterator, Mapping, Sequence
from typing import Any

from .api_export import as_list, file_stem, is_text, load_json, path_part, without_none
from .compose import build_item
from .items import SourceItem
from .models import ImportOptions, MappedNote, SkippedItem
from .timestamps import source_times

NAME = "letta-af"
LABEL = "Letta agent file"

NOT_AN_EXPORT_REASON = (
    "not a Letta agent file: expected the JSON of an .af export (agents and blocks, or the "
    'older core_memory; see docs/import-mappings.md, "Letta agent files")'
)
TYPES = {"human": "person", "persona": "rule"}


def _agents(document: Any) -> list[tuple[str, list[Mapping[str, Any]], int]] | None:
    """``(agent name, blocks, message count)`` per agent, or ``None``."""
    if not isinstance(document, dict):
        return None
    if isinstance(document.get("agents"), list) and isinstance(document.get("blocks"), list):
        blocks = {
            str(block["id"]): block
            for block in document["blocks"]
            if isinstance(block, dict) and is_text(block.get("id"))
        }
        agents: list[tuple[str, list[Mapping[str, Any]], int]] = []
        used: set[str] = set()
        for agent in document["agents"]:
            if not isinstance(agent, dict):
                continue
            ids = [str(i) for i in as_list(agent.get("block_ids")) if str(i) in blocks]
            used.update(ids)
            inline: list[Mapping[str, Any]] = [
                b for b in as_list(agent.get("memory_blocks")) if isinstance(b, dict)
            ]
            name = agent.get("name") if is_text(agent.get("name")) else agent.get("id")
            agents.append(
                (str(name), [blocks[i] for i in ids] + inline, len(as_list(agent.get("messages"))))
            )
        orphans: list[Mapping[str, Any]] = [
            block for key, block in blocks.items() if key not in used
        ]
        if orphans:
            agents.append(("shared blocks", orphans, 0))
        return agents
    if isinstance(document.get("core_memory"), list) and "name" in document:
        blocks_old: list[Mapping[str, Any]] = [
            b for b in document["core_memory"] if isinstance(b, dict)
        ]
        return [(str(document["name"]), blocks_old, len(as_list(document.get("messages"))))]
    return None


class LettaAgentFileSource:
    """Memory blocks of Letta ``.af`` agent files."""

    name = NAME
    label = LABEL

    def wants(self, path: str) -> bool:
        return path.lower().endswith((".af", ".json"))

    def detect(self, items: Sequence[SourceItem]) -> int:
        best = 0
        for item in items:
            if not self.wants(item.path):
                continue
            agents = _agents(load_json(item))
            if agents is None:
                continue
            # The .af suffix is Letta's own; the JSON shape alone is strong.
            best = max(best, 100 if item.suffix == ".af" else 60)
        return best

    def map(
        self, items: Sequence[SourceItem], options: ImportOptions
    ) -> Iterator[MappedNote | SkippedItem]:
        seen: set[str] = set()
        for item in items:
            if not self.wants(item.path):
                continue
            document = load_json(item)
            agents = _agents(document)
            if agents is None:
                yield SkippedItem(item.path, NOT_AN_EXPORT_REASON)
                continue
            assert isinstance(document, dict)
            for agent, blocks, messages in agents:
                if messages:
                    yield SkippedItem(
                        f"{item.path}#{agent}/messages",
                        f"{messages} message{'' if messages == 1 else 's'} of agent {agent}: "
                        f"chat history is not memory; not imported",
                    )
                for block in blocks:
                    label = block.get("label")
                    if not is_text(label):
                        yield SkippedItem(
                            f"{item.path}#{agent}", "a memory block without a label; not imported"
                        )
                        continue
                    key = f"{agent}/{label}"
                    if key in seen:
                        continue
                    seen.add(key)
                    yield _block(item, document, agent, str(label), block, options)


def _block(
    item: SourceItem,
    document: Mapping[str, Any],
    agent: str,
    label: str,
    block: Mapping[str, Any],
    options: ImportOptions,
) -> MappedNote | SkippedItem:
    key = f"{agent}/{label}"
    value = block.get("value")
    if not is_text(value):
        return SkippedItem(f"{item.path}#{key}", f"memory block {label} of {agent} is empty")
    text = str(value).strip()
    title = f"{agent}: {label}"
    file_time = document.get("created_at")
    times = source_times(
        item,
        tool_created=(
            ("created_at", block.get("created_at"))
            if block.get("created_at")
            else ("file created_at", file_time)
        ),
        tool_updated=(
            ("updated_at", block.get("updated_at"))
            if block.get("updated_at")
            else ("file created_at", file_time)
        ),
        use_filename=False,
    )
    metadata = block.get("metadata") or block.get("metadata_")
    provenance = without_none(
        {
            "agent": agent,
            "label": label,
            "description": block.get("description"),
            "limit": block.get("limit"),
            "read_only": block.get("read_only") or None,
            "metadata": metadata,
            "file": file_stem(item),
        }
    )
    destination = options.destination or "note"
    if destination == "capture":
        return build_item(
            NAME,
            label=LABEL,
            path=item.path,
            key=key,
            title=title,
            body=text,
            options=options,
            destination="capture",
            times=times,
            provenance=provenance,
            why=(
                f"Memory block {label} of the Letta agent {agent}; unreviewed. File it where it "
                f"belongs, merge it with what the memory already knows, or discard it."
            ),
            source_line=f"Letta agent file {item.path}, agent {agent}, block {label}",
        )
    return build_item(
        NAME,
        label=LABEL,
        path=item.path,
        key=key,
        display_path=f"{path_part(agent)}/{path_part(label)}.md",
        title=title,
        body=text,
        options=options,
        destination="note",
        note_type=TYPES.get(label, "note"),
        times=times,
        provenance=provenance,
    )


SOURCE = LettaAgentFileSource()

__all__ = ["LABEL", "NAME", "NOT_AN_EXPORT_REASON", "SOURCE"]
