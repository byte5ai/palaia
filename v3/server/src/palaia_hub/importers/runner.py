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
  (git records the import time); the notes are written in batches of
  :data:`BATCH_SIZE`, one attributed commit per batch (issue #782: three
  git processes per note made a large import slow).

Memory stays bounded for any size of import: with a ``workdir`` the mapped
notes are spilled to a file there as the source yields them, and only
their keys (permalink, identity, destination) stay in memory to plan the
run; the notes are read back one batch at a time, a batch being at most
:data:`BATCH_SIZE` notes and :data:`BATCH_BYTES` of their text.

Resume (issue #782): an :class:`ImportJournal` records each batch before
and after its write. A run given a journal that already holds batches
skips the items it recorded (the mapping is deterministic, so positions
are stable) and counts the notes of a batch that was being written when
the hub stopped as created by this run, so the final report equals one of
a run that never stopped.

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

Within one run, the first of several items of the same source item (two
copies of one Notion page) is the one written; the others are reported as
skipped, and links to them point at that first copy. Where each item lands
is decided before anything is written.

palaia v2 and basic-memory put the item's title into the permalink, so their
items are recognised by the provenance their notes recorded instead
(:mod:`~.recognise`, issue #1285).

An item without an id of its own goes by its path or file name. When that
is new, a note of the same source with the same title and text that no other
item of the run is recognised as is its note (:func:`~.recognise.moved`,
issue #1339).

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
import pickle
from collections.abc import Awaitable, Callable, Iterable, Iterator, Mapping, Sequence
from pathlib import Path
from typing import Any, BinaryIO, Literal, Protocol

from palaia_hub.gateway import inbox as inbox_shape
from palaia_hub.vault import permalink as pl
from palaia_hub.vault.engine import NewNote, VaultEngine
from palaia_hub.vault.errors import VaultError
from palaia_hub.vault.links import rewrite_targets
from palaia_hub.vault.models import Attribution

from .compose import IMPORTED_ROOT, INBOX_ROOT, content_digest, permalink_identity
from .markdown import LinkTarget, rewrite_links
from .models import (
    Destination,
    ImportedItem,
    ImportOutcome,
    ImportReport,
    MappedNote,
    Recognition,
    SkippedItem,
)
from .recognise import earlier_notes, filed_since, moved, recognise, renamed_links, tag_set
from .timestamps import WEAK_ORIGINS

#: The attribution every import commit carries (vault-format.md §2.1 origin).
IMPORT_ATTRIBUTION = Attribution(client="palaia-import")

#: Told ``(done, total)`` after each batch of mapped items, so a transport
#: can show how far a long apply is (issue #739, #782).
ProgressHook = Callable[[int, int], Awaitable[None]]

#: Notes written per commit (issue #782: "one commit per batch of about 200
#: notes instead of one per note").
BATCH_SIZE = 200
#: Most note text one batch holds: a batch of large notes is cut short, so
#: what a run holds in memory does not grow with the notes' size either
#: (rc16 review; a note may be as large as the per-file cap).
BATCH_BYTES = 16 * 1024 * 1024

#: Outcomes recorded at once at most when no note needs writing (a re-run
#: of an import that is already in the vault).
_WINDOW_LIMIT = 1000

#: A run given a disk guard calls it before it writes each further this many
#: bytes to its spill file; also about what one batch writes at most (its
#: notes and their git objects), so an import job checks the free space
#: for that much between two batches.
DISK_CHECK_BYTES = 2 * BATCH_BYTES

#: Called with the bytes a run has spilled so far, before it spills up to
#: :data:`DISK_CHECK_BYTES` more; raises to stop the run when the disk has
#: too little room left.
DiskGuard = Callable[[int], None]


class ImportJournal(Protocol):
    """Where a resumable run records its progress (an import job, #782).

    ``recorded()`` are the outcomes of the first notes of the run, in
    order, from an earlier attempt; ``pending()`` the permalinks of the
    batch that attempt was writing when it stopped. ``begin`` is awaited
    before a batch is written, ``commit`` after it with that batch's
    outcomes (and every outcome decided since the last batch).
    """

    def recorded(self) -> list[ImportedItem]: ...

    def pending(self) -> frozenset[str]: ...

    async def begin(self, permalinks: Sequence[str]) -> None: ...

    async def commit(self, items: Sequence[ImportedItem]) -> None: ...


class ImportContractError(ValueError):
    """A source mapped an item against the import contract (a code bug):
    a note outside ``imported/<source>/``, a capture outside ``inbox/``."""


#: How an item imported before differs from its note: it says something else
#: than when it was imported, or something else than the note says now while
#: nothing recorded which of the two changed.
_Change = Literal["changed", "unrecorded"]

#: An item's identity within its source's imports: destination and digest.
_Identity = tuple[Destination, str]


@dataclasses.dataclass(frozen=True, slots=True)
class _EarlierImports:
    """What one source imported into the vault before this run."""

    #: Notes and captures in the vault now, by identity -> permalink.
    in_vault: Mapping[_Identity, str]
    #: Captures that were in the inbox once (curated or removed since).
    in_history: frozenset[_Identity]
    #: Items recognised by provenance, or by title and text after a move:
    #: position in this run -> permalink.
    known: Mapping[int, str]
    #: Those of ``known`` that may be another note with the same title and text.
    unsure: frozenset[int]
    #: Of the others, the positions whose capture was in the inbox once.
    filed: frozenset[int]
    #: Name an item is linked by in its source (lower case) -> the note it
    #: was imported as, where that note does not go by the name.
    names: Mapping[str, str]

    def of(self, index: int, note: _Key) -> str | None:
        """The note in the vault the item at ``index`` was imported as."""
        if index in self.known:
            return self.known[index]
        return self.in_vault.get((note.destination, note.identity)) if note.identity else None


@dataclasses.dataclass(frozen=True, slots=True)
class _Plan:
    """Where the items of one run land, decided before anything is written."""

    #: Position of an item among this run's mapped notes -> why it is not
    #: written: an earlier item of this run maps to the same permalink or is
    #: the same source item (two copies of one Notion page, one memory in
    #: two export files). Only the first of them is kept.
    duplicates: Mapping[int, str]
    #: Permalink of an item of this run -> the permalink its source item
    #: lands at, where the two differ: the note an earlier run imported it
    #: as (renamed or moved in the source since, issue #769), else the copy
    #: this run keeps. Links to the item are pointed there, so none is left
    #: pointing at a note that is never written.
    lands_at: Mapping[str, str]


@dataclasses.dataclass(frozen=True, slots=True)
class _Key:
    """What planning needs of a mapped note: everything but its content."""

    source_path: str
    permalink: str
    title: str
    destination: Destination
    identity: str | None
    recognised_by: tuple[Recognition, ...]
    address_keys: tuple[str, ...]
    link_names: tuple[str, ...]
    content_digest: str | None
    properties_digest: str | None
    #: The digest without the items it links to; ``None`` when it links none.
    unlinked_digest: str | None
    created: str | None
    #: The source states that time, it is not guessed from the file.
    created_stated: bool
    tags: frozenset[str]

    @classmethod
    def of(cls, note: MappedNote) -> _Key:
        return cls(
            source_path=note.source_path,
            permalink=note.permalink,
            title=note.title,
            destination=note.destination,
            identity=note.identity,
            recognised_by=note.recognised_by,
            address_keys=note.address_keys,
            link_names=note.link_names,
            content_digest=_digest(note.frontmatter, "content_digest"),
            properties_digest=_digest(note.frontmatter, "properties_digest"),
            unlinked_digest=content_digest(note.body, linked=False)
            if f"[[{IMPORTED_ROOT}/" in note.body
            else None,
            created=note.created.value if note.created is not None else None,
            created_stated=note.created is not None and note.created.origin not in WEAK_ORIGINS,
            tags=tag_set(note.frontmatter),
        )

    @property
    def same_item(self) -> _Identity | Recognition | None:
        """What two copies of one source item have in common, if known."""
        if self.identity:
            return (self.destination, self.identity)
        return self.recognised_by[0] if self.recognised_by else None


def _plan(notes: Sequence[_Key], earlier: _EarlierImports) -> _Plan:
    """One destination per source item: the note imported before, else the
    first of this run's items with its identity (or, without an identity,
    its permalink)."""
    first_at: dict[str, _Key] = {}
    first_of: dict[_Identity | Recognition, tuple[int, _Key]] = {}
    duplicates: dict[int, str] = {}
    lands_at: dict[str, str] = {}
    for index, note in enumerate(notes):
        same = note.same_item
        if index in earlier.known and same not in first_of:
            # Imported before under its own note, whatever its address is now.
            assert same is not None
            first_of[same] = (index, note)
        elif (first := first_at.get(note.permalink)) is not None:
            duplicates[index] = (
                f"maps to the same permalink as {first.source_path!r} in this import; "
                f"only the first is kept"
            )
        elif same is not None and same in first_of:
            duplicates[index] = (
                f"is the same source item as {first_of[same][1].source_path!r} in this import; "
                f"only the first is kept"
            )
        else:
            first_at[note.permalink] = note
            if same is not None:
                first_of[same] = (index, note)
        if same is None:
            continue
        kept_index, kept = first_of.get(same, (index, note))
        destination = earlier.of(kept_index, kept) or kept.permalink
        if destination != note.permalink:
            lands_at[note.permalink] = destination
    return _Plan(duplicates=duplicates, lands_at=lands_at)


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
        batch_size: int = BATCH_SIZE,
        workdir: Path | None = None,
        journal: ImportJournal | None = None,
        disk_guard: DiskGuard | None = None,
    ) -> ImportReport:
        report = ImportReport(
            source=source_name, source_path=source_path, dry_run=dry_run, vault=vault
        )
        # Mapping parses every file (YAML, XML, JSON): run it in a worker
        # thread, so a large or slow import never stalls the hub's event
        # loop (#777). Sources keep no state between calls.
        spill = _Spill(workdir / "mapped.pickle" if workdir is not None else None, disk_guard)
        try:
            keys, skipped = await asyncio.to_thread(spill.fill, mapped)
            for key in keys:
                _check_contract(key, source_name)
            total = len(keys)
            earlier = await asyncio.to_thread(self._earlier_imports, source_name, keys)
            plan = _plan(keys, earlier)
            report.skipped.extend(skipped)
            recorded = journal.recorded() if journal is not None else []
            pending = journal.pending() if journal is not None else frozenset()
            report.items.extend(recorded[:total])
            start = len(report.items)
            if pending and not dry_run:
                await self.engine.commit_paths_if_dirty(
                    sorted(pending), attribution=IMPORT_ATTRIBUTION, summary="import: resumed batch"
                )
            window: list[ImportedItem | None] = []
            batch: list[tuple[int, MappedNote]] = []
            batch_bytes = 0
            reader = spill.read(skip=start)
            try:
                position = start
                while chunk := await asyncio.to_thread(_take, reader, batch_size):
                    for note in chunk:
                        decided = await self._decide(
                            position,
                            note,
                            plan.duplicates.get(position),
                            earlier,
                            pending,
                            plan.lands_at,
                            dry_run=dry_run,
                        )
                        position += 1
                        if decided is None:
                            note = _link_to_existing(note, plan.lands_at, earlier.names)
                            batch.append((len(window), note))
                            batch_bytes += len(note.body)
                        window.append(decided)
                        # A batch is full, or many items in a row needed no
                        # write (a re-run): record them and report progress.
                        if (
                            len(batch) >= batch_size
                            or batch_bytes >= BATCH_BYTES
                            or len(window) >= _WINDOW_LIMIT
                        ):
                            await self._flush(window, batch, report, journal, source_name)
                            window, batch, batch_bytes = [], [], 0
                            if progress is not None:
                                await progress(len(report.items), total)
                if window:
                    await self._flush(window, batch, report, journal, source_name)
                    if progress is not None:
                        await progress(len(report.items), total)
            finally:
                reader.close()
        finally:
            spill.close()
        if progress is not None and (not total or start >= total):
            # Nothing left to write or record: still say where the run is.
            await progress(len(report.items), total)
        return report

    async def _flush(
        self,
        window: list[ImportedItem | None],
        batch: list[tuple[int, MappedNote]],
        report: ImportReport,
        journal: ImportJournal | None,
        source_name: str,
    ) -> None:
        """Write ``batch`` as one commit and record ``window`` (every outcome
        since the last flush, in order; ``None`` where a batch note goes)."""
        if batch:
            if journal is not None:
                await journal.begin([note.permalink for _, note in batch])
            results = await self.engine.create_notes(
                [
                    NewNote(
                        path=note.permalink,
                        body=note.body,
                        title=note.title,
                        frontmatter=_frontmatter(note),
                        permalink=note.permalink,
                    )
                    for _, note in batch
                ],
                attribution=IMPORT_ATTRIBUTION,
                summary=f"import: {len(batch)} item(s) from {source_name}",
            )
            for (slot, note), result in zip(batch, results, strict=True):
                if isinstance(result, VaultError):
                    # A concurrent write between the idempotence check and
                    # the batch — reported as skipped; the rest is written.
                    window[slot] = _item(note, "skipped", str(result))
                else:
                    window[slot] = _item(note, "created", note.describe, result.commit)
        items = [item for item in window if item is not None]
        assert len(items) == len(window)
        report.items.extend(items)
        if journal is not None:
            await journal.commit(items)

    async def _decide(
        self,
        index: int,
        note: MappedNote,
        duplicate: str | None,
        earlier: _EarlierImports,
        pending: frozenset[str],
        lands_at: Mapping[str, str],
        *,
        dry_run: bool,
    ) -> ImportedItem | None:
        """The outcome of an item that is not written; ``None`` for one to write."""
        if duplicate is not None:
            return _item(note, "skipped", duplicate)
        problem = _name_problem(note)
        if problem is not None:
            return _item(note, "skipped", problem)
        if note.permalink in pending and self.engine.path_for_permalink(note.permalink):
            # Written by the batch an earlier attempt of this run was in.
            return _item(note, "created", note.describe)
        already = await self._already_imported(index, note, earlier, lands_at)
        if already is not None:
            return _item(note, *already)
        if dry_run:
            return _item(note, "created", f"would create: {note.describe}")
        return None

    def _earlier_imports(self, source: str, keys: Sequence[_Key]) -> _EarlierImports:
        """Index the notes and captures ``source`` imported before by identity.

        One pass over the engine's catalog (an immutable snapshot), and,
        when this run holds captures, one git call for the inbox's history.
        The identity digest comes from the source and the item's key, so
        items of different sources never match. The items of a source
        without such a digest are recognised by their notes' provenance.
        """
        has_captures = any(key.destination == "capture" and key.identity for key in keys)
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
        if has_captures:
            capture_prefix = f"{INBOX_ROOT}/{source}-"
            for path in self.engine.git.paths_in_history(f"{INBOX_ROOT}/"):
                stem = path.removesuffix(".md")
                identity = permalink_identity(stem)
                if stem.startswith(capture_prefix) and identity is not None:
                    in_history.add(("capture", identity))
        known = recognise(keys, earlier_notes(self.engine, source, keys))
        taken = set(known.values())
        unknown: dict[int, _Key] = {}
        for index, key in enumerate(keys):
            if key.recognised_by:
                continue  # its source says what recognises it
            if self.engine.path_for_permalink(key.permalink) is not None:
                taken.add(key.permalink)
            elif key.identity and (key.destination, key.identity) in in_vault:
                taken.add(in_vault[(key.destination, key.identity)])
            elif (key.destination, key.identity) not in in_history:
                unknown[index] = key
        elsewhere = moved(self.engine, source, unknown, taken)
        return _EarlierImports(
            in_vault=in_vault,
            in_history=frozenset(in_history),
            known={**known, **elsewhere.known},
            unsure=elsewhere.unsure,
            filed=filed_since(self.engine, keys, known),
            names=renamed_links(self.engine, keys, known),
        )

    async def _already_imported(
        self,
        index: int,
        note: MappedNote,
        earlier: _EarlierImports,
        lands_at: Mapping[str, str],
    ) -> tuple[ImportOutcome, str] | None:
        """The outcome for an item imported before, ``None`` for a new one."""
        # Exact permalink or identity only (issue #398): the full resolver's
        # title/alias tiers made a pre-existing note titled like an import
        # permalink silently skip the source item.
        identity = (note.destination, note.identity) if note.identity else None
        existing = earlier.known.get(index)
        if existing is not None:
            pass
        elif self.engine.path_for_permalink(note.permalink) is not None:
            existing = note.permalink
        elif identity is not None:
            existing = earlier.in_vault.get(identity)
        if existing is not None:
            change = await self._change_since(note, existing, lands_at)
            if change == "unrecorded":
                return "skipped", (
                    f"imported before as {existing!r} with an earlier palaia, and the two say "
                    f"different things now (edited in the source, or in palaia since). Not "
                    f"imported again; compare them, and update {existing!r} in palaia if the "
                    f"source is right"
                )
            if change == "changed":
                return "skipped", (
                    f"imported before as {existing!r}, and what it says has changed since "
                    f"(edited in the source, or another file under the same path). Not "
                    f"imported again; to keep this version, update {existing!r} in palaia"
                )
            if index in earlier.unsure:
                return "skipped", (
                    f"possible duplicate: {existing!r} has the same title and text, and no "
                    f"date or tags tell whether it is this note, moved or exported again. Not "
                    f"imported again; if this is another note, give it a title of its own in "
                    f"the source and import it again"
                )
            if existing == note.permalink:
                return "already-imported", "permalink already exists in the vault (idempotent skip)"
            return "already-imported", (
                f"imported before as {existing!r}; renamed or moved since (idempotent skip)"
            )
        if note.destination == "capture" or index in earlier.filed:
            if index in earlier.filed:
                curated = True
            elif identity is not None:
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

    async def _change_since(
        self, note: MappedNote, existing: str, lands_at: Mapping[str, str]
    ) -> _Change | None:
        """How the item differs from the version ``existing`` was imported
        from; ``None`` when it does not, or when that cannot be told (a note
        imported before digests were kept, or not by the import at all)."""
        path = self.engine.path_for_permalink(existing)
        if path is None or all(_digest(note.frontmatter, key) is None for key in _DIGESTS):
            return None
        try:
            current = await asyncio.to_thread(self.engine.read_note_at, path)
        except (OSError, ValueError):
            return None
        # Each digest counts when both versions carry it: a note imported
        # before properties were digested (rc16) is judged by its text only.
        for key in _DIGESTS:
            new, old = _digest(note.frontmatter, key), _digest(current.frontmatter, key)
            if new is None or old is None or new == old:
                continue
            if key == "content_digest" and lands_at:
                # An item it links to has moved: that is no change of this one.
                linked, _ = rewrite_targets(note.body, lands_at.get)
                # The digest may be of the source's own words for the links, so
                # what the note says now counts too.
                if linked != note.body and content_digest(linked) in (
                    old,
                    content_digest(current.body),
                ):
                    continue
            return "changed"
        if (
            note.recognised_by
            and _digest(current.frontmatter, "content_digest") is None
            and content_digest(current.body) != content_digest(note.body)
        ):
            # Notes from palaia v2 and basic-memory carried no digest before
            # 3.0.0: what is left to compare is the note as it is now.
            return "unrecorded"
        return None


#: What an import note's provenance keeps of what the item said: its text,
#: and its property values (rc16 review, issue #880).
_DIGESTS = ("content_digest", "properties_digest")


def _digest(frontmatter: Mapping[str, Any], key: str) -> str | None:
    meta = frontmatter.get("import")
    value = meta.get(key) if isinstance(meta, Mapping) else None
    return value if isinstance(value, str) and value else None


def _link_to_existing(
    note: MappedNote, lands_at: Mapping[str, str], names: Mapping[str, str]
) -> MappedNote:
    """``note`` with its links to renamed, moved or duplicate items pointed
    at the notes those items land at: by permalink (``lands_at``), or by the
    name the source links them by (``names``), which stays the text shown."""
    body = note.body
    if lands_at:
        body, _ = rewrite_targets(body, lands_at.get)
    if names:

        def named(target: str) -> LinkTarget | None:
            existing = names.get(target.lower())
            return LinkTarget(path="", permalink=existing) if existing is not None else None

        body = rewrite_links(body, wiki=named, markdown=None)
    return dataclasses.replace(note, body=body) if body != note.body else note


def _item(
    note: MappedNote, outcome: ImportOutcome, detail: str, commit: str | None = None
) -> ImportedItem:
    return ImportedItem(
        source_path=note.source_path,
        permalink=note.permalink,
        outcome=outcome,
        detail=detail,
        commit=commit,
        destination=note.destination,
    )


def _take(reader: Iterator[MappedNote], count: int) -> list[MappedNote]:
    """The next notes: at most ``count``, and at most :data:`BATCH_BYTES` of
    text (at least one note)."""
    chunk: list[MappedNote] = []
    size = 0
    for note in reader:
        chunk.append(note)
        size += len(note.body)
        if len(chunk) >= count or size >= BATCH_BYTES:
            break
    return chunk


class _Spill:
    """The mapped notes of one run, in order: in a file under the run's
    workdir (memory stays bounded whatever the import's size), or in a list
    without one. The file holds pickles this process wrote itself."""

    def __init__(self, path: Path | None, guard: DiskGuard | None = None) -> None:
        self._path = path
        self._guard = guard
        self._notes: list[MappedNote] = []
        self._readers: list[BinaryIO] = []

    def fill(
        self, mapped: Iterable[MappedNote | SkippedItem]
    ) -> tuple[list[_Key], list[SkippedItem]]:
        keys: list[_Key] = []
        skipped: list[SkippedItem] = []
        handle = None
        if self._path is not None:
            self._path.parent.mkdir(parents=True, exist_ok=True)
            handle = self._path.open("wb")
        writer = _GuardedWriter(handle, self._guard) if handle is not None else None
        try:
            for entry in mapped:
                if isinstance(entry, SkippedItem):
                    skipped.append(entry)
                    continue
                keys.append(_Key.of(entry))
                if writer is None:
                    self._notes.append(entry)
                    continue
                pickle.dump(entry, writer, protocol=pickle.HIGHEST_PROTOCOL)
        finally:
            if handle is not None:
                handle.close()
        return keys, skipped

    def read(self, *, skip: int) -> _Reader:
        if self._path is None:
            return _Reader(iter(self._notes[skip:]), None)
        handle = self._path.open("rb")
        self._readers.append(handle)
        reader = _Reader(_unpickle(handle), handle)
        for _ in range(skip):
            next(reader, None)
        return reader

    def close(self) -> None:
        for handle in self._readers:
            handle.close()
        if self._path is not None:
            self._path.unlink(missing_ok=True)


class _GuardedWriter:
    """The spill file as pickle writes it: in pieces of at most
    :data:`DISK_CHECK_BYTES`, the disk guard asked before the bytes written
    since its last answer would pass that much.

    Pickle writes a large string in one call, so a check before each note
    covered only the first piece of a note larger than the checked amount
    (a 300 MiB ENEX note could fill the volume; rc16 review, #913).
    """

    def __init__(self, handle: BinaryIO, guard: DiskGuard | None) -> None:
        self._handle = handle
        self._guard = guard
        self._written = 0
        self._checked: int | None = None

    def write(self, data: bytes | bytearray | memoryview) -> int:
        view = memoryview(data).cast("B")
        for start in range(0, len(view), DISK_CHECK_BYTES):
            piece = view[start : start + DISK_CHECK_BYTES]
            if self._guard is not None and (
                self._checked is None
                or self._written + len(piece) - self._checked > DISK_CHECK_BYTES
            ):
                self._checked = self._written
                self._guard(self._written)
            self._handle.write(piece)
            self._written += len(piece)
        return len(view)


class _Reader(Iterator[MappedNote]):
    def __init__(self, notes: Iterator[MappedNote], handle: BinaryIO | None) -> None:
        self._notes = notes
        self._handle = handle

    def __next__(self) -> MappedNote:
        return next(self._notes)

    def close(self) -> None:
        if self._handle is not None:
            self._handle.close()


def _unpickle(handle: BinaryIO) -> Iterator[MappedNote]:
    while True:
        try:
            note = pickle.load(handle)  # noqa: S301 - this run's own spill file
        except EOFError:
            return
        yield note


def _check_contract(note: MappedNote | _Key, source_name: str) -> None:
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
    violations = pl.volatility_violations(note.permalink)
    if violations:
        return pl.describe_violations("permalink", note.permalink, violations)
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


__all__ = [
    "BATCH_BYTES",
    "BATCH_SIZE",
    "DISK_CHECK_BYTES",
    "DiskGuard",
    "IMPORT_ATTRIBUTION",
    "ImportContractError",
    "ImportJournal",
    "ImportRunner",
    "ProgressHook",
]
