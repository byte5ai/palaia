"""Import OpenClaw's standing intents, from the ``intent`` tool's listing (issue #742).

A standing intent is an event-conditioned instruction ("when someone mentions
the launch checklist, remind me to confirm the rollback owner"). OpenClaw's
bundled ``memory-core`` plugin keeps them in the owning agent's SQLite
database, ``agents/<agentId>/agent/openclaw-agent.sqlite``, table
``standing_intents``; no Markdown file and no sidecar holds them
(docs.openclaw.ai/concepts/standing-intents; https://github.com/openclaw/openclaw
``extensions/memory-core/src/standing-intents*.ts`` at commit ``6347a17``,
2026-12-11, release 2026.12.8). There is no ``openclaw`` CLI command for
them; the owner-only ``intent`` tool lists them (``action: "list"``).

The export step runs on the user's machine, against their running Gateway:
the documented Tools invoke API (docs.openclaw.ai/gateway/tools-invoke-http-api),
``POST /tools/invoke`` with ``{"tool": "intent", "args": {"action": "list"},
"agentId": "<agentId>"}`` and the Gateway's own token, once per agent, each
answer saved as ``openclaw-intents/<agentId>.json``. The Gateway answers
``{"ok": true, "result": {"content": [{"type": "text", "text": "<JSON>"}],
"details": {"intents": [...]}}}``; each intent carries ``id``,
``description``, ``triggerKeywords``, ``scope``, ``channelScope``,
``senderScope``, ``creatorSender``, ``status`` (``pending``, ``armed``,
``fired``, ``done``, ``cancelled``, ``expired``), ``expiresAt``,
``maxFires``, ``fireCount``, ``cooldownSeconds``, ``lastFiredAt``,
``createdAt`` (epoch milliseconds) and ``sourceSessionId``
(``standing-intents-model.ts``). Verified with OpenClaw 2026.12.8: the
fixture ``import-openclaw-intents`` is that answer, for two agents. The token
stays on the user's machine; only the answers reach the hub.

Mapping (``docs/import-mappings.md`` "OpenClaw standing intents"): an intent
that can still fire (``pending``, ``armed``, ``fired``) lands as an inbox
capture, or with ``--as note`` as a note under
``imported/openclaw-intents/agents/<agentId>/``: its description, its
triggers and its limits. Its ``id`` is its identity. One that is ``done``,
``cancelled`` or ``expired`` no longer acts and is reported.
"""

from __future__ import annotations

import re
from collections.abc import Iterator, Mapping, Sequence
from typing import Any

from .api_export import as_list
from .compose import build_item
from .items import SourceItem, parse_json
from .markdown import stem
from .models import ImportOptions, MappedNote, SkippedItem
from .timestamps import normalize_time, source_times

NAME = "openclaw-intents"
LABEL = "OpenClaw standing intents"

NOT_AN_EXPORT_REASON = (
    "not an OpenClaw standing-intent listing: expected the Gateway's answer to the 'intent' "
    "tool's list action (see docs/import-mappings.md, 'OpenClaw standing intents')"
)
GATEWAY_ERROR_REASON = "the OpenClaw Gateway reported an error instead of standing intents"
EMPTY_REASON = "holds no standing intents: the agent has none"
ENDED_STATUSES = frozenset({"done", "cancelled", "expired"})
#: Option naming the agent when a file name does not.
OPTION_AGENT = "agent"

#: The keys every intent of the listing carries (``StandingIntent``).
INTENT_KEYS = frozenset({"id", "description", "triggerKeywords", "status", "createdAt"})

_TITLE_LIMIT = 80
_AGENT_RE = re.compile(r"[^A-Za-z0-9._-]")


def _intents(item: SourceItem) -> list[Any] | str:
    """The intents of one answer, or why the file is none."""
    try:
        document = parse_json(item.text)
    except ValueError:
        return NOT_AN_EXPORT_REASON
    if not isinstance(document, dict):
        return NOT_AN_EXPORT_REASON
    error = document.get("error")
    if isinstance(error, dict) and (document.get("ok") is False or "ok" not in document):
        # The Gateway's refusal: unknown agent, a missing or wrong token.
        message = error.get("message")
        return f"{GATEWAY_ERROR_REASON}: {message}" if message else GATEWAY_ERROR_REASON
    # The HTTP answer wraps the tool result in ``result``; the tool result
    # itself carries the listing in ``details`` and, as text, in ``content``.
    result = document.get("result", document)
    if not isinstance(result, dict):
        return NOT_AN_EXPORT_REASON
    details = result.get("details", result)
    intents = details.get("intents") if isinstance(details, dict) else None
    if isinstance(intents, list):
        return intents
    for block in as_list(result.get("content")):
        if isinstance(block, dict) and isinstance(block.get("text"), str):
            try:
                parsed = parse_json(block["text"])
            except ValueError:
                continue
            if isinstance(parsed, dict) and isinstance(parsed.get("intents"), list):
                return list(parsed["intents"])
    return NOT_AN_EXPORT_REASON


def _is_intent(record: Any) -> bool:
    return (
        isinstance(record, dict)
        and INTENT_KEYS <= set(record)
        and isinstance(record.get("id"), str)
        and bool(record["id"].strip())
        and isinstance(record.get("description"), str)
    )


def _agent(item: SourceItem, options: ImportOptions) -> str:
    """The owning agent: ``--option agent=<id>``, else the file name."""
    chosen = options.extra.get(OPTION_AGENT)
    name = chosen.strip() if isinstance(chosen, str) and chosen.strip() else stem(item.path)
    return _AGENT_RE.sub("-", name)


def _title(text: str) -> str:
    first = next((line for line in text.splitlines() if line.strip()), "")
    line = " ".join(first.split()).rstrip(" :;,.")
    if len(line) <= _TITLE_LIMIT:
        return line
    return f"{line[:_TITLE_LIMIT].rsplit(' ', 1)[0]}…"


def _path_part(text: str) -> str:
    return re.sub(r"[/\\]", " ", text)


def _triggers(record: Mapping[str, Any]) -> list[str]:
    raw = record.get("triggerKeywords")
    if not isinstance(raw, list):
        return []
    triggers: list[str] = []
    for entry in raw:
        if isinstance(entry, str) and entry.strip():
            triggers.append(entry.strip())
        elif isinstance(entry, list):
            terms = [term.strip() for term in entry if isinstance(term, str) and term.strip()]
            if terms:
                triggers.append(" ".join(terms))
    return triggers


def _time(record: Mapping[str, Any], key: str) -> str | None:
    value, _ = normalize_time(record.get(key))
    return value


def _int(record: Mapping[str, Any], key: str) -> int | None:
    value = record.get(key)
    return value if isinstance(value, int) and not isinstance(value, bool) else None


def _where(record: Mapping[str, Any]) -> str:
    scope = record.get("scope")
    channel = record.get("channelScope")
    if scope == "anywhere" or not channel:
        return "anywhere"
    if scope == "conversation":
        return f"one {channel} conversation"
    return f"the {channel} channel"


def _sender(record: Mapping[str, Any]) -> str | None:
    """The one sender whose messages the intent answers, if it is limited to
    one: OpenClaw's id of that sender on the channel (rc16 review, #905)."""
    sender = record.get("senderScope")
    return sender.strip() if isinstance(sender, str) and sender.strip() else None


def _body(record: Mapping[str, Any], triggers: Sequence[str]) -> str:
    lines = [str(record["description"]).strip(), ""]
    if triggers:
        lines.append("When: " + "; or ".join(f'"{trigger}"' for trigger in triggers) + " comes up")
    lines.append(f"Where: {_where(record)}")
    sender = _sender(record)
    if sender:
        lines.append(f"Who: only when sender {sender} writes")
    limits: list[str] = []
    fires, fired = _int(record, "maxFires"), _int(record, "fireCount")
    if fires is not None:
        limits.append(f"fires at most {fires} times" + (f", {fired} so far" if fired else ""))
    cooldown = _int(record, "cooldownSeconds")
    if cooldown:
        limits.append(
            f"cooldown {cooldown // 3600} h" if cooldown >= 3600 else f"cooldown {cooldown} s"
        )
    expires = _time(record, "expiresAt")
    if expires:
        limits.append(f"expires {expires}")
    if limits:
        lines.append("Limits: " + ", ".join(limits))
    return "\n".join(lines).strip()


class OpenClawIntentsSource:
    """OpenClaw standing intents, from the Gateway's ``intent`` list answer."""

    name = NAME
    label = LABEL

    def wants(self, path: str) -> bool:
        return path.lower().endswith(".json")

    def detect(self, items: Sequence[SourceItem]) -> int:
        # A listing of the ``intent`` tool: every entry has an intent's
        # id, description, trigger keywords, status and creation time.
        for item in items:
            if not self.wants(item.path):
                continue
            intents = _intents(item)
            if isinstance(intents, list) and intents and all(map(_is_intent, intents)):
                return 90
        return 0

    def map(
        self, items: Sequence[SourceItem], options: ImportOptions
    ) -> Iterator[MappedNote | SkippedItem]:
        seen: set[str] = set()
        for item in items:
            if not self.wants(item.path):
                continue
            intents = _intents(item)
            if isinstance(intents, str):
                yield SkippedItem(item.path, intents)
                continue
            if not intents:
                yield SkippedItem(item.path, EMPTY_REASON)
                continue
            agent = _agent(item, options)
            for index, record in enumerate(intents):
                if not _is_intent(record):
                    yield SkippedItem(
                        f"{item.path}#{index}",
                        "not an OpenClaw standing intent (no 'id' or 'description'); not imported",
                    )
                    continue
                intent_id = record["id"].strip()
                if intent_id in seen:
                    continue
                seen.add(intent_id)
                yield self._map_intent(item, record, agent, options)

    def _map_intent(
        self,
        item: SourceItem,
        record: Mapping[str, Any],
        agent: str,
        options: ImportOptions,
    ) -> MappedNote | SkippedItem:
        intent_id = str(record["id"]).strip()
        description = str(record["description"]).strip()
        status = str(record.get("status") or "")
        if status in ENDED_STATUSES:
            return SkippedItem(
                f"{item.path}#{intent_id}",
                f"OpenClaw standing intent {intent_id} is {status}: it no longer acts, so it is "
                f"not imported",
            )
        if not description:
            return SkippedItem(
                f"{item.path}#{intent_id}",
                f"OpenClaw standing intent {intent_id} has no description; not imported",
            )
        triggers = _triggers(record)
        provenance: dict[str, Any] = {"agent": agent, "status": status or None}
        if triggers:
            provenance["triggers"] = triggers
        provenance["scope"] = record.get("scope") if isinstance(record.get("scope"), str) else None
        sender = _sender(record)
        provenance["sender"] = sender
        expires = _time(record, "expiresAt")
        if expires:
            provenance["expires"] = expires
        provenance = {key: value for key, value in provenance.items() if value is not None}
        title = _title(description)
        body = _body(record, triggers)
        created = record.get("createdAt")
        times = source_times(
            item,
            tool_created=("createdAt", created) if created is not None else None,
            use_filename=False,
        )
        tags = ["standing-intent"]
        destination = options.destination or "capture"
        if destination == "capture":
            return build_item(
                NAME,
                label=LABEL,
                path=item.path,
                key=intent_id,
                title=title,
                body=body,
                options=options,
                destination="capture",
                tags=tags,
                times=times,
                provenance=provenance,
                why=(
                    f"A standing intent the OpenClaw agent {agent} keeps: something to do when "
                    f"an event comes up. File it where such rules belong, or discard it."
                    + (
                        f" It answers only sender {sender}, OpenClaw's id for that person: "
                        f"name them in the note."
                        if sender
                        else ""
                    )
                ),
                source_line=(
                    f"OpenClaw standing intent {intent_id} (agent {agent}, {status}), {item.path}"
                    + (f", exported {options.exported_at}" if options.exported_at else "")
                ),
            )
        return build_item(
            NAME,
            label=LABEL,
            path=item.path,
            key=intent_id,
            display_path=f"agents/{agent}/{_path_part(title)}.md",
            title=title,
            body=body,
            options=options,
            destination="note",
            sentence=True,  # a title made from the text
            tags=tags,
            times=times,
            provenance=provenance,
        )


SOURCE = OpenClawIntentsSource()

__all__ = [
    "EMPTY_REASON",
    "ENDED_STATUSES",
    "GATEWAY_ERROR_REASON",
    "INTENT_KEYS",
    "LABEL",
    "NAME",
    "NOT_AN_EXPORT_REASON",
    "OPTION_AGENT",
    "SOURCE",
]
