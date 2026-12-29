"""Shared value types of the import core (SPEC-111).

Every import source turns :class:`~.items.SourceItem` s into the same two
outcomes per item: a :class:`MappedNote` ready to write, or a
:class:`SkippedItem` naming a reason a human can act on. None of these
types does any I/O; :class:`~palaia_hub.importers.runner.ImportRunner` is
what actually talks to the vault engine.
"""

from __future__ import annotations

from collections.abc import Mapping
from dataclasses import dataclass, field
from typing import TYPE_CHECKING, Any, Literal

if TYPE_CHECKING:
    from .timestamps import SourceTime

#: Where a mapped item lands (vault-format §7 for ``capture``):
#:
#: - ``note`` — a finished note under ``imported/<source>/``, for content
#:   the user wrote or curated themselves (a note app, a memory folder);
#: - ``capture`` — an uncurated inbox capture under ``inbox/``, for
#:   unreviewed claims (chat-app memory exports, machine-extracted facts)
#:   that the curator files, merges or drops.
Destination = Literal["note", "capture"]
DESTINATIONS: tuple[Destination, ...] = ("note", "capture")

#: One way to recognise an item imported before: the values its note recorded
#: under ``import``, all of which must be equal (``None``: recorded without).
Recognition = tuple[tuple[str, str | None], ...]


@dataclass(frozen=True, slots=True)
class MappedNote:
    """One source item, fully mapped to a v3 note — ready to write.

    ``permalink`` is minted deterministically from the source's own stable
    identity (never from title/content), so re-running an import against an
    unchanged source always proposes the same permalink — the basis of
    idempotence (:class:`~palaia_hub.importers.runner.ImportRunner` skips a
    permalink that already exists in the vault).

    ``created`` / ``updated`` are the item's original times
    (:func:`~.timestamps.source_times`); the runner writes them as the
    note's ``created`` / ``modified``. ``None`` leaves both to the engine
    (import time), as the v2 and basic-memory mappings always have.

    ``identity`` is the digest of the item's stable key in its source (the
    one at the end of the permalink, :func:`~.compose.identity_digest`).
    The runner recognises an earlier import by it, so an item renamed or
    moved in the source is not imported twice (issue #769); ``None`` for a
    source whose permalinks are not built that way.

    Such a source (palaia v2, basic-memory) names the ways to recognise an
    earlier import of the item by its provenance instead, strongest first
    (``recognised_by``, :mod:`~.recognise`); the first of them is what makes
    two items of one run the same source item. ``address_keys`` are the ends
    of the permalink that come from the item's id, not its title: today's, then
    those earlier versions of palaia used; ``link_names``
    are the names other items of the source link to it by.
    """

    source_path: str
    permalink: str
    title: str
    body: str
    frontmatter: dict[str, Any]
    #: One-line human-readable description of what this item is, for reports.
    describe: str
    destination: Destination = "note"
    created: SourceTime | None = None
    updated: SourceTime | None = None
    identity: str | None = None
    recognised_by: tuple[Recognition, ...] = ()
    address_keys: tuple[str, ...] = ()
    link_names: tuple[str, ...] = ()


@dataclass(frozen=True, slots=True)
class SkippedItem:
    """A source item that could not be mapped, with an actionable reason."""

    source_path: str
    reason: str


@dataclass(frozen=True, slots=True)
class ImportOptions:
    """What the user chose for one import, beyond source and target memory.

    ``extra`` carries source-specific options; each source documents the
    keys it reads (``docs/import-mappings.md``) and ignores the rest.
    """

    #: When the user made the export (ISO 8601), recorded as ``import.exported``.
    exported_at: str | None = None
    #: The user's choice of destination, for sources that offer one (#742:
    #: machine-extracted facts land as captures "unless the user chooses
    #: otherwise"). ``None`` keeps the source's default.
    destination: Destination | None = None
    extra: Mapping[str, str] = field(default_factory=dict)
    #: The files of the import the loader could not read (over a cap, not
    #: text), path -> reason. Set by the import core, not by the user: a
    #: source whose note needs another file (a Notion database page needs
    #: its CSV) holds that note back instead of writing it incomplete (rc16
    #: review, issue #880).
    unread: Mapping[str, str] = field(default_factory=dict)


ImportOutcome = Literal["created", "already-imported", "skipped"]


@dataclass(frozen=True, slots=True)
class ImportedItem:
    """One item's outcome, for the report (apply mode carries a commit sha)."""

    source_path: str
    permalink: str
    outcome: ImportOutcome
    detail: str = ""
    commit: str | None = None
    destination: Destination = "note"


@dataclass(slots=True)
class ImportReport:
    """The result of one import run — dry-run or apply.

    Acceptance criterion: "dry-run report lists counts + every unmappable
    item with a reason". ``items`` is a fixed record of every source item
    considered, in source order, so the counts are always derivable from it
    (and are computed via the properties below rather than duplicated).
    """

    source: str
    source_path: str
    dry_run: bool
    items: list[ImportedItem] = field(default_factory=list)
    skipped: list[SkippedItem] = field(default_factory=list)
    #: The memory (vault) the import writes into, named in every report.
    vault: str | None = None
    #: True when the source was auto-detected rather than named.
    detected: bool = False

    @property
    def created_count(self) -> int:
        return sum(1 for item in self.items if item.outcome == "created")

    @property
    def already_imported_count(self) -> int:
        return sum(1 for item in self.items if item.outcome == "already-imported")

    @property
    def unmappable_count(self) -> int:
        return len(self.skipped)

    @property
    def total_count(self) -> int:
        return len(self.items) + len(self.skipped)

    def summary(self) -> str:
        mode = "would create" if self.dry_run else "created"
        target = f" into memory {self.vault!r}" if self.vault else ""
        lines = [
            f"import {self.source} from {self.source_path}{target} "
            f"({'dry-run' if self.dry_run else 'apply'}):",
            f"  {mode}: {self.created_count}",
            f"  already imported (skipped, idempotent): {self.already_imported_count}",
            f"  unmappable: {self.unmappable_count}",
            f"  total considered: {self.total_count}",
        ]
        not_written = [item for item in self.items if item.outcome == "skipped"]
        if self.skipped:
            lines.append("unmappable items:")
            for skipped in self.skipped:
                lines.append(f"  - {skipped.source_path}: {skipped.reason}")
        if not_written:
            lines.append("not written:")
            for item in not_written:
                lines.append(f"  - {item.source_path}: {item.detail}")
        return "\n".join(lines)

    def to_json(self) -> dict[str, Any]:
        return {
            "source": self.source,
            "source_path": self.source_path,
            "vault": self.vault,
            "detected": self.detected,
            "dry_run": self.dry_run,
            "created": self.created_count,
            "already_imported": self.already_imported_count,
            "unmappable": self.unmappable_count,
            "total": self.total_count,
            "items": [
                {
                    "source_path": item.source_path,
                    "permalink": item.permalink,
                    "destination": item.destination,
                    "outcome": item.outcome,
                    "detail": item.detail,
                    "commit": item.commit,
                }
                for item in self.items
            ],
            "skipped": [
                {"source_path": item.source_path, "reason": item.reason} for item in self.skipped
            ],
        }
