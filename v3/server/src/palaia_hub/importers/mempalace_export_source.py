"""MemPalace exports — the drawers of ``mempalace export`` (#740).

Format rules, from MemPalace/mempalace (f7f2854), mempalace/exporter.py:

- layout ``index.md`` plus ``<wing>/<room>.md`` (wing and room names made
  path-safe by ``_safe_path_component``); people and projects are wings,
  topics rooms, verbatim content lives in drawers (README);
- a room file starts with ``# {wing} / {room}`` (the real names); each
  drawer is ``## {drawer id}``, a blank line, the drawer text with every
  line quoted as ``> `` (``_quote_content``), a blank line, a table
  ``| Field | Value |`` with the rows ``Source`` (``source_file``),
  ``Filed`` (``filed_at``, ISO 8601 UTC with ``+00:00``) and ``Added by``
  (``unknown`` when empty), and ``---``;
- ``index.md`` (``# Palace Export — <date>`` and a wing table) holds no
  drawer content. The knowledge graph is not part of the export (#742).

Mapping: one item per drawer. Drawers are verbatim conversation and file
chunks, not curated notes, so they land in the inbox as captures (format
spec §7) — ``[entity]`` the wing and room, ``[raw]`` the drawer text,
``[source]`` the source file and filing time — for the curator to distil;
``--as note`` files them as notes under ``imported/mempalace-export/<wing>/<room>``
instead. ``filed_at`` is the created time.
"""

from __future__ import annotations

import re
from collections.abc import Iterator, Sequence

from .items import SourceItem
from .markdown import (
    Doc,
    MarkdownSource,
    first_line,
    in_hidden_folder,
    is_markdown,
    normalized_text,
)
from .models import Destination, ImportOptions, SkippedItem
from .timestamps import source_times

INDEX = "index.md"
#: Only MemPalace writes room files of drawer sections with this table.
SCORE = 93

INDEX_REASON = "MemPalace export index (wing and room counts), no drawer content"

_TITLE_RE = re.compile(r"^# (?P<wing>.+?) / (?P<room>.+?)\s*$")
_DRAWER_RE = re.compile(r"^## (?P<id>\S.*?)\s*$", re.MULTILINE)
_FIELD_RE = re.compile(r"^\| (?P<field>Source|Filed|Added by) \| (?P<value>.*) \|\s*$")
_TABLE_HEAD = "| Field | Value |"


def parse_room(text: str) -> tuple[str, str, list[dict[str, str]]] | None:
    """``(wing, room, drawers)`` of a room file, or ``None`` when it is none."""
    lines = text.split("\n")
    title = _TITLE_RE.match(lines[0]) if lines else None
    if title is None or _TABLE_HEAD not in text:
        return None
    drawers: list[dict[str, str]] = []
    matches = list(_DRAWER_RE.finditer(text))
    for number, match in enumerate(matches):
        end = matches[number + 1].start() if number + 1 < len(matches) else len(text)
        quoted: list[str] = []
        fields: dict[str, str] = {}
        for line in text[match.end() : end].split("\n"):
            if line.startswith(">"):
                quoted.append(line[2:] if line.startswith("> ") else line[1:])
                continue
            field = _FIELD_RE.match(line)
            if field:
                fields[field.group("field")] = field.group("value").strip()
        drawers.append(
            {
                "id": match.group("id"),
                "text": "\n".join(quoted).rstrip(),
                "source": fields.get("Source", ""),
                "filed": fields.get("Filed", ""),
                "added_by": fields.get("Added by", ""),
            }
        )
    return title.group("wing"), title.group("room"), drawers


def _known(value: str) -> str | None:
    return value if value and value != "unknown" else None


class MemPalaceSource(MarkdownSource):
    name = "mempalace-export"
    label = "MemPalace export"
    default_destination: Destination = "capture"

    def wants(self, path: str) -> bool:
        return is_markdown(path) and not in_hidden_folder(path)

    def detect(self, items: Sequence[SourceItem]) -> int:
        for item in items:
            if self.wants(item.path) and item.name != INDEX:
                room = parse_room(normalized_text(item))
                if room is not None and room[2]:
                    return SCORE
        return 0

    def collect(
        self, items: Sequence[SourceItem], options: ImportOptions
    ) -> Iterator[Doc | SkippedItem]:
        destination = options.destination or self.default_destination
        for item in items:
            if item.name == INDEX:
                yield SkippedItem(item.path, INDEX_REASON)
                continue
            room = parse_room(normalized_text(item))
            if room is None:
                yield SkippedItem(
                    item.path, "not a MemPalace room file (# wing / room with drawers)"
                )
                continue
            wing, room_name, drawers = room
            if not drawers:
                yield SkippedItem(item.path, "room without drawers; nothing to import")
                continue
            for drawer in drawers:
                if not drawer["text"].strip():
                    yield SkippedItem(
                        f"{item.path}#{drawer['id']}", "empty drawer; nothing to import"
                    )
                    continue
                source_file, filed = _known(drawer["source"]), _known(drawer["filed"])
                origin = ", ".join(
                    part
                    for part in (
                        f"MemPalace drawer {drawer['id']}",
                        f"from {source_file}" if source_file else "",
                        f"filed {filed}" if filed else "",
                    )
                    if part
                )
                provenance = {"drawer": drawer["id"], "wing": wing, "room": room_name}
                if source_file:
                    provenance["source_file"] = source_file
                if _known(drawer["added_by"]):
                    provenance["added_by"] = drawer["added_by"]
                yield Doc(
                    item=item,
                    key=f"{item.path}#{drawer['id']}",
                    title=(
                        f"{wing} / {room_name}"
                        if destination == "capture"
                        else first_line(drawer["text"], limit=70) or f"{room_name} drawer"
                    ),
                    body=drawer["text"] + "\n",
                    times=source_times(item, tool_created=("filed_at", filed), use_filename=False),
                    provenance=provenance,
                    linkable=False,
                    source_line=origin,
                )


SOURCE = MemPalaceSource()
