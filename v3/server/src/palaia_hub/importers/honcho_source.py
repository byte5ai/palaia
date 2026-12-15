"""Import Honcho conclusions and peer cards, from the JSON of its v3 API (issue #742).

Honcho (https://github.com/plastic-labs/honcho, AGPL-3.0; hosted at
api.honcho.dev or self-hosted) is a Hermes Agent memory provider. What it
knows about a peer is its *conclusions* (``Conclusion``: ``id``,
``content``, ``observer_id``, ``observed_id``, ``session_id``, ``level`` —
``explicit``, ``deductive``, ``inductive``, ``contradiction`` —,
``source_ids``, ``source_message_ids``, ``times_derived``, ``created_at``)
and a *peer card* (``{"peer_card": [line, …]}``). Read routes: ``POST
/v3/workspaces/{workspace_id}/conclusions/list?page=&size=`` (``Page``:
``items``, ``total``, ``page``, ``size``, ``pages``; ``size`` at most 100)
and ``GET /v3/workspaces/{workspace_id}/peers/{peer_id}/card?target=``.
Format from Honcho's OpenAPI ``docs/v3/openapi.json`` (API 3.8.0) at commit
``c67c1eb`` (2026-12-11). The ``honcho conclusion list --json`` command of
honcho-cli 0.7.0 reads one page only, so the export is a short script.

The export script (``docs/import-mappings.md`` "Honcho") runs where the key
(or the self-hosted server) is, writes each conclusions page unchanged plus
the ``workspace`` it asked for, and each peer card with ``workspace``,
``observer`` and ``target``. The fixture is built from the OpenAPI schema
(synthetic: a real Honcho needs Postgres and a model to derive conclusions).

Mapping: each conclusion and each peer card is a capture (``--as note``: a
note under ``<workspace>/<observed peer>/``). Honcho deletes conclusions
it drops, so nothing is skipped as superseded.
"""

from __future__ import annotations

from collections.abc import Iterator, Mapping, Sequence
from typing import Any

from .api_export import (
    Record,
    is_text,
    load_json,
    map_records,
    option_problems,
    path_part,
    without_none,
)
from .items import SourceItem
from .models import ImportOptions, MappedNote, SkippedItem

NAME = "honcho"
LABEL = "Honcho"

NOT_AN_EXPORT_REASON = (
    "not a Honcho export: expected a page of conclusions/list or a peer card written by the "
    'Honcho export script (see docs/import-mappings.md, "Honcho")'
)

_LEVELS = frozenset({"explicit", "deductive", "inductive", "contradiction"})


def _is_conclusion(entry: Any) -> bool:
    return (
        isinstance(entry, dict)
        and is_text(entry.get("id"))
        and isinstance(entry.get("content"), str)
        and "observer_id" in entry
        and "observed_id" in entry
    )


def _kind(document: Any) -> str | None:
    if not isinstance(document, dict):
        return None
    if isinstance(document.get("items"), list) and any(
        _is_conclusion(entry) for entry in document["items"]
    ):
        return "conclusions"
    if "peer_card" in document and is_text(document.get("observer")):
        return "card"
    return None


class HonchoSource:
    """Honcho conclusions and peer cards, from the export script's files."""

    name = NAME
    label = LABEL

    def wants(self, path: str) -> bool:
        return path.lower().endswith(".json")

    def detect(self, items: Sequence[SourceItem]) -> int:
        # observer_id/observed_id with a reasoning level are Honcho's own.
        for item in items:
            if not self.wants(item.path):
                continue
            document = load_json(item)
            kind = _kind(document)
            if kind == "card":
                return 100
            if kind == "conclusions":
                assert isinstance(document, dict)
                # Only a conclusion's level counts: an entry may be anything
                # (null, a number) and is skipped when mapped (issue #929).
                if any(
                    entry.get("level") in _LEVELS
                    for entry in document["items"]
                    if _is_conclusion(entry)
                ):
                    return 100
                return 50
        return 0

    def map(
        self, items: Sequence[SourceItem], options: ImportOptions
    ) -> Iterator[MappedNote | SkippedItem]:
        yield from option_problems(options)
        seen: set[str] = set()
        for item in items:
            if not self.wants(item.path):
                continue
            document = load_json(item)
            kind = _kind(document)
            if kind is None:
                yield SkippedItem(item.path, NOT_AN_EXPORT_REASON)
                continue
            assert isinstance(document, dict)
            workspace = str(document["workspace"]) if is_text(document.get("workspace")) else ""
            if kind == "card":
                records = _card(document, workspace)
                if not records:
                    yield SkippedItem(item.path, "the Honcho peer card is empty; nothing to import")
                    continue
            else:
                records = []
                for index, entry in enumerate(document["items"]):
                    if _is_conclusion(entry):
                        records.append(_conclusion(entry, workspace))
                    else:
                        yield SkippedItem(
                            f"{item.path}#{index}",
                            "not a Honcho conclusion (no 'id' or 'content'); not imported",
                        )
            yield from map_records(
                NAME, label=LABEL, item=item, records=records, options=options, seen=seen
            )


def _place(workspace: str, observed: str) -> str:
    return "/".join(path_part(part) for part in (workspace, observed) if part)


def _conclusion(entry: Mapping[str, Any], workspace: str) -> Record:
    observer, observed = str(entry.get("observer_id")), str(entry.get("observed_id"))
    level = entry.get("level") if is_text(entry.get("level")) else "explicit"
    owner = f"{observer} about {observed}" if observer != observed else f"peer {observed}"
    return Record(
        key=str(entry["id"]),
        text=str(entry["content"]),
        owner=owner + (f", workspace {workspace}" if workspace else ""),
        folder=_place(workspace, observed),
        kind="conclusion",
        verb="drew",
        created=entry.get("created_at"),
        tags=[str(level)],
        provenance=without_none(
            {
                "workspace": workspace or None,
                "observer_id": observer,
                "observed_id": observed,
                "session_id": entry.get("session_id"),
                "level": level,
                "source_ids": entry.get("source_ids"),
                "source_message_ids": entry.get("source_message_ids"),
                "times_derived": entry.get("times_derived"),
            }
        ),
    )


def _card(document: Mapping[str, Any], workspace: str) -> list[Record]:
    lines = document.get("peer_card")
    if not isinstance(lines, list) or not any(is_text(line) for line in lines):
        return []
    observer = str(document["observer"])
    target = str(document["target"]) if is_text(document.get("target")) else observer
    owner = f"{observer} about {target}" if observer != target else f"peer {target}"
    return [
        Record(
            key=f"peer-card/{workspace}/{observer}/{target}",
            text="\n".join(str(line).strip() for line in lines if is_text(line)),
            title=f"Peer card: {target}"
            + (f" (as {observer} sees them)" if observer != target else ""),
            owner=owner + (f", workspace {workspace}" if workspace else ""),
            folder=_place(workspace, target),
            kind="peer card",
            verb="keeps",
            tags=["peer-card"],
            provenance=without_none(
                {"workspace": workspace or None, "observer_id": observer, "observed_id": target}
            ),
        )
    ]


SOURCE = HonchoSource()

__all__ = ["LABEL", "NAME", "NOT_AN_EXPORT_REASON", "SOURCE"]
