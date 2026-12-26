"""Read a palaia v2 ``.palaia/`` store and map its entries to v3 notes.

**Clean-room, format-only.** This module never imports ``palaia`` (the v2
package at the repository root) — the hard track-separation rule
(``CONTRIBUTING.md``) forbids it regardless of license. It re-implements just
enough of the v2 on-disk entry format (``palaia/entry.py``,
``palaia/frontmatter.py``, ``palaia/store.py`` in the v2 tree, read only as
a format reference) to read entries back: a ``---``-fenced frontmatter block
of simple ``key: value`` pairs followed by a body, one file per entry under
``hot/``, ``warm/`` or ``cold/``.

v2 stores may use either backend (``StorageBackend`` in v2's
``palaia/backends/protocol.py``) for its metadata index/embedding cache —
but entry *content* always lives in these per-tier files regardless of
backend, so reading the tier directories covers both cases; nothing here
touches the v2 SQLite/Postgres backend files at all.

Mapping (format spec §11, "palaia v2 import"):

- v2 ``type: memory`` → v3 ``type: note``
- v2 ``type: process`` → v3 ``type: process``
- v2 ``type: task`` → dropped into ``inbox/`` as a v3 ``capture`` for the
  curator to file (v2 tasks have no v3 equivalent type; the inbox contract
  is the closest fit and keeps them out of ordinary recall until curated);
  the runner gives it the ``capture_id`` the curator needs
- any other/unknown ``type`` → v3 ``type: note`` (warn-first: an unexpected
  legacy type is imported, not rejected)
- v2 ``tier`` (``hot``/``warm``/``cold``) → an ``import.decay_seed`` frontmatter
  value (``hot`` → 1.0, ``warm`` → 0.5, ``cold`` → 0.1) plus the tier itself,
  both under the ``import`` provenance key (§2: unknown keys are preserved
  verbatim and indexed as searchable metadata) — SPEC-104's real decay model
  is not merged yet, so this is a documented *seed*, not a live score.
- the entry's ``id`` is its identity: an entry imported before is recognised
  by it, whatever its title or type is now, and one whose text (or task
  status) changed is reported with the note to update (issue #1285).
- v2 ``scope`` (``team``/``private``/``public``) → v3 ``scope``
  (``project``/``private``/``shared``) — the closest v3 equivalents per
  MASTERPLAN §5.1's three-scope model.
"""

from __future__ import annotations

import uuid
from collections.abc import Iterator, Sequence
from dataclasses import dataclass
from pathlib import Path
from typing import Any

from palaia_hub.vault import frontmatter as fm
from palaia_hub.vault import permalink as pl

from .compose import content_digest
from .items import SourceItem
from .models import ImportOptions, MappedNote, SkippedItem

#: v2 tier directories, in the order the store creates them (palaia/store.py TIERS).
V2_TIERS: tuple[str, ...] = ("hot", "warm", "cold")

#: v2 type → v3 type (format spec §11); "task" is handled separately (inbox).
_TYPE_MAP: dict[str, str] = {"memory": "note", "process": "process"}

#: v3 type → the folder it lands in under IMPORT_FOLDER (not just "<type>s" —
#: "process" would otherwise mint "processs").
_TYPE_FOLDER: dict[str, str] = {"note": "notes", "process": "processes"}

#: v2 tier → seed decay score (documented, not SPEC-104's live model).
TIER_DECAY_SEED: dict[str, float] = {"hot": 1.0, "warm": 0.5, "cold": 0.1}

#: v2 scope → v3 scope (MASTERPLAN §5.1's three-scope model).
_SCOPE_MAP: dict[str, str] = {"team": "project", "private": "private", "public": "shared"}

IMPORT_FOLDER = "imported/v2"

#: ``import.source`` of every note and capture this source wrote.
PROVENANCE = "palaia-v2"


@dataclass(frozen=True, slots=True)
class V2SourceEntry:
    """One raw v2 entry file, before mapping."""

    source_path: str
    tier: str
    frontmatter: dict[str, Any]
    body: str


def find_store_root(path: Path) -> Path:
    """Resolve ``path`` to the actual ``.palaia/`` store directory.

    Accepts either the store directory itself (it has ``hot``/``warm``/
    ``cold`` subdirectories) or its parent project directory (it has a
    ``.palaia`` child) — v2's own resolution order (``palaia/config.py``)
    supports both shapes of "point me at a v2 store".
    """
    if path.name == ".palaia" or any((path / tier).is_dir() for tier in V2_TIERS):
        return path
    candidate = path / ".palaia"
    if candidate.is_dir():
        return candidate
    return path


def tier_of(path: str) -> str | None:
    """The v2 tier of an item path, or ``None`` when it is no v2 entry file.

    Entry files sit directly in a tier folder: ``hot/<id>.md``, or
    ``.palaia/hot/<id>.md`` when the project folder around the store was
    given (v2's own resolution order, ``palaia/config.py``).
    """
    parts = path.split("/")
    if parts[0] == ".palaia":
        parts = parts[1:]
    if len(parts) != 2 or parts[0] not in V2_TIERS or not parts[1].endswith(".md"):
        return None
    return parts[0]


def entries_from_items(items: Sequence[SourceItem]) -> Iterator[V2SourceEntry]:
    """Every entry file among ``items``, in v2's tier order (hot, warm, cold),
    read one at a time (a store of any size never sits in memory whole)."""
    tiered = [(tier_of(item.path), item) for item in items]
    ordered = sorted(
        ((tier, item) for tier, item in tiered if tier is not None),
        key=lambda pair: (V2_TIERS.index(pair[0]), pair[1].name, pair[1].path),
    )
    for tier, item in ordered:
        try:
            text = item.text
        except UnicodeDecodeError:
            yield V2SourceEntry(
                source_path=item.path,
                tier=tier,
                frontmatter={"__undecodable__": True},
                body="",
            )
            continue
        parsed = fm.parse(text)
        yield V2SourceEntry(
            source_path=item.path, tier=tier, frontmatter=parsed.frontmatter, body=parsed.body
        )


def map_v2_entry(entry: V2SourceEntry) -> MappedNote | SkippedItem:
    """Map one v2 entry to a v3 :class:`MappedNote`, or explain why it can't be."""
    if entry.frontmatter.get("__undecodable__"):
        return SkippedItem(entry.source_path, "cannot decode file as UTF-8 text")

    source_id = entry.frontmatter.get("id")
    if not source_id or not isinstance(source_id, str):
        return SkippedItem(
            entry.source_path,
            "missing or non-string 'id' field in frontmatter; cannot derive a stable identity",
        )

    if not entry.body.strip():
        return SkippedItem(entry.source_path, "entry body is empty; nothing to import")

    v2_type_raw = entry.frontmatter.get("type")
    v2_type = str(v2_type_raw) if v2_type_raw else "memory"

    raw_title = entry.frontmatter.get("title")
    source_title = str(raw_title) if raw_title else _first_line_title(entry.body)
    safe_title, sanitize_note = _sanitize_title(source_title, fallback=source_id)

    hash8 = pl.slugify(source_id)[:12] or source_id[:12]
    slug = pl.slugify(safe_title) or "entry"

    tier_seed = TIER_DECAY_SEED.get(entry.tier, 0.5)
    raw_scope = entry.frontmatter.get("scope")
    v3_scope = _SCOPE_MAP.get(str(raw_scope), "project") if raw_scope else None

    import_meta: dict[str, Any] = {
        "source": PROVENANCE,
        "source_id": source_id,
        "tier": entry.tier,
        "decay_seed": tier_seed,
    }
    for key in ("decay_score", "access_count", "created", "project", "agent"):
        if key in entry.frontmatter:
            import_meta[f"source_{key}"] = entry.frontmatter[key]
    # A task's status is part of what its capture says; the decay numbers and
    # the tier change by themselves and are not.
    task_status = entry.frontmatter.get("status") if v2_type == "task" else None
    import_meta["content_digest"] = content_digest(
        f"status: {task_status}\n{entry.body}" if task_status else entry.body
    )

    body = entry.body.rstrip("\n") + "\n"
    if sanitize_note:
        body += f"\n- [imported-title] {source_title}\n"
    if v2_type_raw and str(v2_type_raw) not in _TYPE_MAP and str(v2_type_raw) != "task":
        body += f"\n- [import-note] unrecognized v2 type {v2_type_raw!r}, imported as note\n"

    if v2_type == "task":
        permalink = f"inbox/{slug}-{hash8}"
        frontmatter: dict[str, Any] = {
            "type": "capture",
            "tags": ["inbox", *_string_list(entry.frontmatter.get("tags"))],
            "status": "uncurated",
            "import": import_meta,
        }
        body = (
            "Imported v2 task"
            + (f" (status: {task_status})" if task_status else "")
            + ".\n\n"
            + f"- [entity] {safe_title}\n"
            + "- [why] Imported from palaia v2 as a task; a curator should file "
            "this properly or discard it.\n" + f"- [raw] {entry.body.strip()}\n"
        )
        if sanitize_note:
            body += f"- [imported-title] {source_title}\n"
    else:
        v3_type = _TYPE_MAP.get(v2_type, "note")
        folder = _TYPE_FOLDER[v3_type]
        permalink = f"{IMPORT_FOLDER}/{folder}/{slug}-{hash8}"
        frontmatter = {"type": v3_type, "import": import_meta}
        if v3_scope:
            frontmatter["scope"] = v3_scope
        tags = _string_list(entry.frontmatter.get("tags"))
        if tags:
            frontmatter["tags"] = tags

    describe = f"v2 {v2_type} ({entry.tier}) -> {permalink}"
    return MappedNote(
        source_path=entry.source_path,
        permalink=permalink,
        title=safe_title,
        body=body,
        frontmatter=frontmatter,
        describe=describe,
        destination="capture" if v2_type == "task" else "note",
        recognised_by=((("source", PROVENANCE), ("source_id", source_id)),),
        address_key=hash8 if _is_uuid(source_id) else None,
        link_names=(source_title,),
    )


def _is_uuid(source_id: str) -> bool:
    """True for an id as v2 mints them. Only a part of the id is in the
    permalink; of a hand-made id, that part need not be unique."""
    try:
        return str(uuid.UUID(source_id)) == source_id.lower()
    except ValueError:
        return False


def _first_line_title(body: str) -> str:
    for line in body.splitlines():
        stripped = line.strip().lstrip("#").strip()
        if stripped:
            return stripped[:80]
    return "Imported v2 entry"


def _sanitize_title(title: str, *, fallback: str) -> tuple[str, bool]:
    """Return a volatility-free title (format spec §4.1), plus whether it changed.

    The writer rejects titles carrying version/date-shaped tokens (§4.1);
    v2 titles are often auto-extracted from free-text content and routinely
    contain exactly that. Rather than treat every such title as unmappable,
    fall back to a stable generic title and preserve the original as an
    ``- [imported-title]`` observation line in the body (volatility rules
    apply to titles/permalinks/link targets only, never to body content).
    """
    if not pl.volatility_violations(title):
        return title, False
    return f"Imported v2 entry {fallback[:8]}", True


def _string_list(value: Any) -> list[str]:
    if value is None:
        return []
    if isinstance(value, list):
        return [str(item) for item in value]
    if isinstance(value, str):
        return [part.strip() for part in value.split(",") if part.strip()]
    return [str(value)]


class V2Source:
    """palaia v2 as an :class:`~.registry.ImportSource` (registry name ``v2``)."""

    name = "v2"
    label = "palaia v2"

    def wants(self, path: str) -> bool:
        return tier_of(path) is not None

    def detect(self, items: Sequence[SourceItem]) -> int:
        # A tier folder of entry files carrying a v2 `id` is unmistakable.
        for item in items:
            if tier_of(item.path) is None:
                continue
            try:
                frontmatter = fm.parse(item.text).frontmatter
            except UnicodeDecodeError:
                continue
            if isinstance(frontmatter.get("id"), str):
                return 100
        return 0

    def map(
        self, items: Sequence[SourceItem], options: ImportOptions
    ) -> Iterator[MappedNote | SkippedItem]:
        for entry in entries_from_items(items):
            yield map_v2_entry(entry)


SOURCE = V2Source()


__all__ = [
    "IMPORT_FOLDER",
    "SOURCE",
    "TIER_DECAY_SEED",
    "V2SourceEntry",
    "V2Source",
    "V2_TIERS",
    "entries_from_items",
    "find_store_root",
    "map_v2_entry",
    "tier_of",
]
