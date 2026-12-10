"""Drive mapped items through the vault engine — dry-run or apply.

Every source reduces to the same shape: an iterable of
:class:`~.models.MappedNote` / :class:`~.models.SkippedItem`.
:class:`ImportRunner` is the one place that talks to
:class:`~palaia_hub.vault.engine.VaultEngine`, so idempotence, dry-run and
both destinations are implemented once:

- a ``note`` lands at its permalink under ``imported/<source>/``;
- a ``capture`` lands in ``inbox/`` with the §7 frontmatter
  (``type: capture``, ``status: uncurated``, ``tags`` with ``inbox``, a
  ``capture_id`` derived from the permalink), so the curator picks it up;
- both get the item's original times as ``created`` / ``modified``
  (git records the import time) and one attributed commit each.

Idempotence: an item is already imported when a note of the same source
item is in the vault — its permalink resolves (also after the note was
moved), or a note of the same source carries the same identity digest, the
one at the end of every import permalink, which comes from the item's
stable key in its source (its Notion id, Mem0 id or path), never from its
name or title. So an item renamed or moved in the source is recognised
too, and links to it point at the note it already has (issue #769). A
capture is already imported as well when its path, or a capture path with
its identity, is in the vault's git history: the curator deletes a capture
once it has filed it, and a re-run must not bring it back (format spec §7
uses a capture path once per vault).

An item imported before is never written again: when what it says
changed since (``import.content_digest`` differs), it is reported as not
written, with the note it was imported as, instead of passing as already
imported; that also tells a different file under a known path from the
same file again.

Dry-run goes through exactly the same checks and stops short of the write,
so its outcomes are the ones an apply would report.

Every written note reaches the SPEC-104 embed backlog through the engine's
own change events (a :class:`~palaia_hub.index.VaultIndex` on the same bus
inserts its chunks as pending); the importer keeps no bookkeeping of its
own (issue #398).
"""

from __future__ import annotations

import asyncio
import dataclasses
from collections.abc import Awaitable, Callable, Iterable, Mapping, Sequence
from typing import Any

from palaia_hub.gateway import inbox as inbox_shape
from palaia_hub.vault import permalink as pl
from palaia_hub.vault.engine import VaultEngine
from palaia_hub.vault.errors import NoteExistsError, PermalinkConflictError, VolatileNameError
from palaia_hub.vault.links import rewrite_targets
from palaia_hub.vault.models import Attribution

from .compose import IMPORTED_ROOT, INBOX_ROOT, permalink_identity
from .models import Destination, ImportedItem, ImportOutcome, ImportReport, MappedNote, SkippedItem

#: The attribution every import commit carries (vault-format.md §2.1 origin).
IMPORT_ATTRIBUTION = Attribution(client="palaia-import")

#: Told ``(done, total)`` after each mapped item, so a transport can show
#: how far a long apply is (the dashboard streams it, issue #739).
ProgressHook = Callable[[int, int], Awaitable[None]]


class ImportContractError(ValueError):
    """A source mapped an item against the import contract (a code bug):
    a note outside ``imported/<source>/``, a capture outside ``inbox/``."""


#: An item's identity within its source's imports: destination and digest.
_Identity = tuple[Destination, str]


@dataclasses.dataclass(frozen=True, slots=True)
class _EarlierImports:
    """What one source imported into the vault before this run."""

    #: Notes and captures in the vault now, by identity -> permalink.
    in_vault: Mapping[_Identity, str]
    #: Captures that were in the inbox once (curated or removed since).
    in_history: frozenset[_Identity]


class ImportRunner:
    """Runs a mapped-item iterable against one open :class:`VaultEngine`."""

    def __init__(self, engine: VaultEngine) -> None:
        self.engine = engine

    async def run(
        self,
        source_name: str,
        source_path: str,
        mapped: Iterable[MappedNote | SkippedItem],
        *,
        dry_run: bool,
        vault: str | None = None,
        progress: ProgressHook | None = None,
    ) -> ImportReport:
        report = ImportReport(
            source=source_name, source_path=source_path, dry_run=dry_run, vault=vault
        )
        # Mapping parses every file (YAML, XML, JSON): run it in a worker
        # thread, so a large or slow import never stalls the hub's event
        # loop (#777). Sources keep no state between calls.
        entries = await asyncio.to_thread(list, mapped)
        notes = [entry for entry in entries if isinstance(entry, MappedNote)]
        total = len(notes)
        earlier = await asyncio.to_thread(self._earlier_imports, source_name, notes)
        # An item renamed or moved in the source keeps the note it has; links
        # to its new permalink point there instead (issue #769).
        moved = {
            note.permalink: existing
            for note in notes
            if note.identity is not None
            and (existing := earlier.in_vault.get((note.destination, note.identity)))
            and existing != note.permalink
        }
        seen: dict[str, str] = {}
        for item in entries:
            if isinstance(item, SkippedItem):
                report.skipped.append(item)
                continue
            _check_contract(item, source_name)
            if moved:
                item = _link_to_existing(item, moved)
            report.items.append(await self._one(item, seen, earlier, dry_run=dry_run))
            if progress is not None:
                await progress(len(report.items), total)
        return report

    def _earlier_imports(self, source: str, notes: Sequence[MappedNote]) -> _EarlierImports:
        """Index the notes and captures ``source`` imported before by identity.

        One pass over the engine's catalog (an immutable snapshot), and,
        when this run holds captures, one git call for the inbox's history.
        The identity digest comes from the source and the item's key, so
        items of different sources never match.
        """
        prefixes: tuple[tuple[Destination, str], ...] = (
            ("note", f"{IMPORTED_ROOT}/{source}/"),
            ("capture", f"{INBOX_ROOT}/{source}-"),
        )
        in_vault: dict[_Identity, str] = {}
        for entry in self.engine.catalog.values():
            permalink = entry.permalink
            identity = permalink_identity(permalink) if permalink else None
            if permalink is None or identity is None:
                continue
            for destination, prefix in prefixes:
                if permalink.startswith(prefix):
                    in_vault.setdefault((destination, identity), permalink)
        in_history: set[_Identity] = set()
        if any(note.destination == "capture" and note.identity for note in notes):
            capture_prefix = f"{INBOX_ROOT}/{source}-"
            for path in self.engine.git.paths_in_history(f"{INBOX_ROOT}/"):
                stem = path.removesuffix(".md")
                identity = permalink_identity(stem)
                if stem.startswith(capture_prefix) and identity is not None:
                    in_history.add(("capture", identity))
        return _EarlierImports(in_vault=in_vault, in_history=frozenset(in_history))

    async def _one(
        self,
        note: MappedNote,
        seen: dict[str, str],
        earlier: _EarlierImports,
        *,
        dry_run: bool,
    ) -> ImportedItem:
        def outcome(kind: Any, detail: str, commit: str | None = None) -> ImportedItem:
            return ImportedItem(
                source_path=note.source_path,
                permalink=note.permalink,
                outcome=kind,
                detail=detail,
                commit=commit,
                destination=note.destination,
            )

        first = seen.get(note.permalink)
        if first is not None:
            return outcome(
                "skipped",
                f"maps to the same permalink as {first!r} in this import; only the first is kept",
            )
        identity_mark = f"{note.destination}#{note.identity}" if note.identity else None
        first = seen.get(identity_mark) if identity_mark else None
        if first is not None:
            return outcome(
                "skipped",
                f"is the same source item as {first!r} in this import; only the first is kept",
            )
        seen[note.permalink] = note.source_path
        if identity_mark:
            seen[identity_mark] = note.source_path

        problem = _name_problem(note)
        if problem is not None:
            return outcome("skipped", problem)
        already = await self._already_imported(note, earlier)
        if already is not None:
            return outcome(*already)
        if dry_run:
            return outcome("created", f"would create: {note.describe}")
        try:
            result = await self.engine.write_note(
                note.permalink,
                body=note.body,
                title=note.title,
                frontmatter=_frontmatter(note),
                permalink=note.permalink,
                attribution=IMPORT_ATTRIBUTION,
                summary=f"import: {note.describe}",
                must_create=True,
            )
        except (NoteExistsError, PermalinkConflictError, VolatileNameError) as exc:
            # A concurrent write between the idempotence check and this call
            # — surface it as skipped rather than failing the whole run.
            return outcome("skipped", str(exc))
        return outcome("created", note.describe, result.commit)

    async def _already_imported(
        self, note: MappedNote, earlier: _EarlierImports
    ) -> tuple[ImportOutcome, str] | None:
        """The outcome for an item imported before, ``None`` for a new one."""
        # Exact permalink or identity only (issue #398): the full resolver's
        # title/alias tiers made a pre-existing note titled like an import
        # permalink silently skip the source item.
        identity = (note.destination, note.identity) if note.identity else None
        existing: str | None = None
        if self.engine.path_for_permalink(note.permalink) is not None:
            existing = note.permalink
        elif identity is not None:
            existing = earlier.in_vault.get(identity)
        if existing is not None:
            if await self._changed_since(note, existing):
                return "skipped", (
                    f"imported before as {existing!r}, and what it says has changed since "
                    f"(edited in the source, or another file under the same path). Not "
                    f"imported again; to keep this version, update {existing!r} in palaia"
                )
            if existing == note.permalink:
                return "already-imported", "permalink already exists in the vault (idempotent skip)"
            return "already-imported", (
                f"imported before as {existing!r}; renamed or moved in the source since "
                f"(idempotent skip)"
            )
        if note.destination == "capture":
            if identity is not None:
                curated = identity in earlier.in_history
            else:
                path = f"{note.permalink}.md"
                curated = await asyncio.to_thread(self.engine.git.path_in_history, path)
            if curated:
                return "already-imported", (
                    "imported before; the capture was curated or removed since "
                    "(idempotent skip, the inbox never reuses a capture path)"
                )
        return None

    async def _changed_since(self, note: MappedNote, existing: str) -> bool:
        """True when ``existing`` was imported from a version of the item that
        said something else; ``False`` when either digest is unknown (a note
        imported before digests were kept, or not by the import at all)."""
        new = _content_digest(note.frontmatter)
        path = self.engine.path_for_permalink(existing)
        if new is None or path is None:
            return False
        try:
            current = await asyncio.to_thread(self.engine.read_note_at, path)
        except (OSError, ValueError):
            return False
        old = _content_digest(current.frontmatter)
        return old is not None and old != new


def _content_digest(frontmatter: Mapping[str, Any]) -> str | None:
    meta = frontmatter.get("import")
    value = meta.get("content_digest") if isinstance(meta, Mapping) else None
    return value if isinstance(value, str) and value else None


def _link_to_existing(note: MappedNote, moved: Mapping[str, str]) -> MappedNote:
    """``note`` with its links to renamed or moved items pointed at the notes
    those items were imported as."""
    body, count = rewrite_targets(note.body, moved.get)
    return dataclasses.replace(note, body=body) if count else note


def _check_contract(note: MappedNote, source_name: str) -> None:
    if note.destination == "capture":
        if not note.permalink.startswith(f"{INBOX_ROOT}/"):
            raise ImportContractError(
                f"capture {note.permalink!r} from {note.source_path!r} is not under inbox/"
            )
        return
    folder = f"{IMPORTED_ROOT}/{source_name}/"
    if not note.permalink.startswith(folder):
        raise ImportContractError(
            f"note {note.permalink!r} from {note.source_path!r} is not under {folder}"
        )


def _name_problem(note: MappedNote) -> str | None:
    """The writer's own name checks, run before the write so a dry run
    reports what the apply would refuse."""
    if not pl.is_canonical(note.permalink):
        return f"permalink {note.permalink!r} is not canonical; not imported"
    for kind, value in (("permalink", note.permalink), ("title", note.title)):
        violations = pl.volatility_violations(value)
        if violations:
            return pl.describe_violations(kind, value, violations)
    return None


def _frontmatter(note: MappedNote) -> dict[str, Any]:
    frontmatter = dict(note.frontmatter)
    if note.created is not None:
        frontmatter["created"] = note.created.value
    if note.updated is not None or note.created is not None:
        moment = note.updated or note.created
        assert moment is not None
        frontmatter["modified"] = moment.value
    if note.destination == "capture":
        frontmatter["type"] = "capture"
        frontmatter.setdefault("status", "uncurated")
        tags = frontmatter.get("tags")
        tag_list = list(tags) if isinstance(tags, list | tuple) else []
        if "inbox" not in tag_list:
            tag_list.insert(0, "inbox")
        frontmatter["tags"] = tag_list
        frontmatter.setdefault("capture_id", inbox_shape.capture_id_for(note.permalink))
    return frontmatter


__all__ = ["IMPORT_ATTRIBUTION", "ImportContractError", "ImportRunner", "ProgressHook"]
