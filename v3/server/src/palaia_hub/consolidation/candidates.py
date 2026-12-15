"""Finding candidate groups — in the hub, without a model (SPEC-702 step 1).

Only notes that changed since the last run are seeds; each seed is grouped
with the notes it looks like a duplicate of or shares a name with. A run
over an unchanged memory compares the catalog with the last run's view and
ends there: no note is read, no model is called.

What makes a group (at most :data:`~.models.MAX_GROUP_NOTES` notes):

- **exact duplicate** — the same body after normalising whitespace and case;
- **same title** — titles or aliases that match after normalising;
- **similar content** — embedding similarity above a threshold, when the
  memory's index has embeddings;
- **still in imported/** — an imported note that was never filed;
- **broken link** — a ``[[link]]`` in the note that resolves to nothing.

Notes in ``inbox/``, ``review/``, ``meta/`` and ``archive/`` and the
memory's own ``type: meta`` notes are never part of a group. A group the
model left alone, or whose plan failed a check, is skipped until one of its
notes changes (its signature carries every note's checksum).
"""

from __future__ import annotations

import hashlib
import logging
from collections.abc import Awaitable, Callable, Collection, Mapping
from dataclasses import dataclass, field

from ..vault import (
    AmbiguousReferenceError,
    CatalogEntry,
    NoteNotFoundError,
    VaultEngine,
    VaultError,
)
from ..vault.links import iter_links
from .checks import is_reserved
from .models import MAX_GROUP_NOTES, CandidateGroup, GroupNote

logger = logging.getLogger("palaia_hub.consolidation.candidates")

#: ``(title, body, exclude) -> [(permalink, similarity)]`` — the memory's
#: embedding index, when it has one.
Similar = Callable[[str, str, Collection[str]], Awaitable[list[tuple[str, float]]]]

#: Cosine similarity from which two notes count as near duplicates.
DEFAULT_SIMILARITY = 0.92

IMPORTED_PREFIX = "imported/"


def body_hash(body: str) -> str:
    normalized = " ".join(body.split()).lower()
    return hashlib.sha256(normalized.encode("utf-8")).hexdigest() if normalized else ""


def _norm_name(name: str) -> str:
    return " ".join(name.replace("-", " ").replace("_", " ").split()).lower()


@dataclass(slots=True)
class CandidateScan:
    """One scan's result."""

    groups: list[CandidateGroup] = field(default_factory=list)
    #: ``{path: (checksum, body_hash)}`` — every note as this scan saw it.
    seen: dict[str, tuple[str, str]] = field(default_factory=dict)
    #: Notes that changed since the last run.
    changed: int = 0


def _eligible(entry: CatalogEntry) -> bool:
    return not entry.meta and not is_reserved(entry.path) and entry.permalink is not None


async def find_candidates(
    engine: VaultEngine,
    last_seen: Mapping[str, tuple[str, str]],
    *,
    left: Collection[str] = (),
    similar: Similar | None = None,
    similarity: float = DEFAULT_SIMILARITY,
) -> CandidateScan:
    """Candidate groups among the notes changed since ``last_seen``."""
    await engine.refresh()
    entries = {path: entry for path, entry in engine.catalog.items() if _eligible(entry)}
    scan = CandidateScan()
    changed = [
        entry
        for path, entry in sorted(entries.items())
        if last_seen.get(path, ("", ""))[0] != entry.checksum
    ]
    scan.changed = len(changed)
    for path, entry in entries.items():
        previous = last_seen.get(path)
        if previous is not None and previous[0] == entry.checksum:
            scan.seen[path] = previous
    if not changed:
        return scan

    bodies: dict[str, str] = {}
    for entry in changed:
        try:
            note = await engine.read_note(entry.path)
        except VaultError:  # pragma: no cover - vanished between catalog and read
            continue
        bodies[entry.path] = note.body
        scan.seen[entry.path] = (entry.checksum, body_hash(note.body))

    by_hash: dict[str, list[str]] = {}
    by_name: dict[str, set[str]] = {}
    for path, entry in entries.items():
        digest = scan.seen.get(path, ("", ""))[1]
        if digest:
            by_hash.setdefault(digest, []).append(path)
        for name in (entry.title, *entry.aliases):
            if _norm_name(name):
                by_name.setdefault(_norm_name(name), set()).add(path)

    groups: dict[frozenset[str], set[str]] = {}
    for entry in changed:
        if entry.path not in bodies:
            continue
        body = bodies[entry.path]
        related: dict[str, str] = {}
        kinds: list[str] = []
        digest = scan.seen[entry.path][1]
        for other in by_hash.get(digest, []) if digest else []:
            if other != entry.path:
                related.setdefault(other, "exact duplicate")
        for name in (entry.title, *entry.aliases):
            for other in by_name.get(_norm_name(name), set()):
                if other != entry.path:
                    related.setdefault(other, "same title")
        if similar is not None:
            try:
                matches = await similar(entry.title, body, (entry.permalink or "",))
            except Exception:  # noqa: BLE001 - the index is an aid, never a blocker
                logger.exception("consolidation: similarity lookup failed")
                matches = []
            for permalink, score in matches:
                other_path = engine.path_for_permalink(permalink)
                if other_path and other_path in entries and other_path != entry.path:
                    if score >= similarity:
                        related.setdefault(other_path, "similar content")
        kinds.extend(sorted(set(related.values())))
        if entry.path.startswith(IMPORTED_PREFIX):
            kinds.append("still in imported/")
        broken = _broken_links(engine, body)
        if broken:
            kinds.append("broken link " + ", ".join(f"[[{t}]]" for t in broken[:3]))
        if not kinds:
            continue
        members = [entry.path, *sorted(related)][:MAX_GROUP_NOTES]
        key = frozenset(members)
        groups.setdefault(key, set()).update(kinds)

    for member_set, kind_set in groups.items():
        notes = tuple(
            GroupNote(
                path=path,
                permalink=entries[path].permalink or path,
                title=entries[path].title,
                checksum=entries[path].checksum,
            )
            for path in sorted(member_set)
        )
        group = CandidateGroup(notes=notes, kinds=tuple(sorted(kind_set)))
        if group.signature in left:
            continue
        scan.groups.append(group)
    scan.groups.sort(key=lambda g: (-len(g.notes), g.notes[0].path))
    return scan


def _broken_links(engine: VaultEngine, body: str) -> list[str]:
    broken: list[str] = []
    for link in iter_links(body):
        target = link.target.strip()
        if not target or "://" in target:
            continue
        try:
            engine.resolve(target)
        except AmbiguousReferenceError:
            continue
        except NoteNotFoundError:
            if target not in broken:
                broken.append(target)
        except VaultError:  # pragma: no cover - any other resolution problem
            continue
    return broken


__all__ = [
    "DEFAULT_SIMILARITY",
    "IMPORTED_PREFIX",
    "CandidateScan",
    "Similar",
    "body_hash",
    "find_candidates",
]
