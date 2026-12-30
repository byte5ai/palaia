"""The per-vault index as one object: :class:`VaultIndex`.

Everything the rest of the hub touches goes through here — the gateway's
search tool, the dashboard's status panel, the doctor's reindex/verify.
Three responsibilities:

1. **Lifecycle.** Open the SQLite file, do the initial build, subscribe to the
   vault's change events, and stop cleanly. The subscription is what makes the
   index incremental: SPEC-102's :class:`~palaia_hub.vault.EventBus` already
   emits exactly the vocabulary needed (created/modified/moved/deleted/renamed).
2. **The embed backlog.** A background task drains pending chunks in batches.
   It is deliberately the *only* thing that ever calls an embedder for
   indexing, so no write path can accidentally take the 437 ms/note hit the
   SPEC-003 spike measured.
3. **Degrading honestly.** Every query reports the mode it actually ran in.
   With no embedder, no sqlite-vec, or an undrained backlog, a hybrid query is
   an FTS query that says so.

An :class:`EntityRenamed` event rewrites *inbound wikilinks across the
whole vault* in one commit (format spec §4.2) and emits one event for all of
it. The event names every file that changed (``rewritten_paths``, issue
#403), so the index updates exactly those notes plus the renamed one — it
used to re-walk and re-hash the whole vault per rename. A full
:meth:`VaultIndex.reindex` remains the doctor's repair path.
"""

from __future__ import annotations

import asyncio
import contextlib
import logging
import threading
import time
from collections.abc import Callable, Collection, Iterator, Sequence
from dataclasses import dataclass
from pathlib import Path

from palaia_hub.events.schema import HubEventHook
from palaia_hub.vault import (
    ChangeEvent,
    EntityRenamed,
    Finding,
    IndexEntry,
    NoteCreated,
    NoteDeleted,
    NoteModified,
    NoteMoved,
    NoteNotFoundError,
    VaultDoctor,
    VaultEngine,
)

from .db import INDEX_RELATIVE_PATH, IndexDatabase
from .embeddings import (
    Embedder,
    EmbedderUnavailableError,
    EmbeddingConfig,
    build_embedder,
    chunk_text,
    embeddable_text,
    pieces_for,
)
from .graph import GraphReader
from .models import (
    EmbedStatus,
    IndexStatus,
    NoteSimilarity,
    SearchFilters,
    SearchMode,
    SearchResults,
)
from .schema import META_EMBED_DIM, META_EMBED_MODEL, SCHEMA_VERSION
from .search import IndexSearch
from .writer import IndexWriter

logger = logging.getLogger("palaia_hub.index.service")

#: How long the embed worker waits for new work before re-checking. Only a
#: safety net — every indexing write wakes it immediately.
_WORKER_POLL_SECONDS = 2.0

#: A chunk that fails this many times is parked as ``failed`` instead of
#: spinning the worker forever on the same input.
_MAX_EMBED_ATTEMPTS = 3

#: Issue #362: a failed model probe (a first download that hit a network
#: blip, a model server not up yet) is retried with capped exponential
#: backoff instead of disabling vectors for the rest of the process.
_EMBEDDER_RETRY_INITIAL_SECONDS = 1.0
_EMBEDDER_RETRY_MAX_SECONDS = 60.0

#: Issue #440: the cached doctor findings another note can make untrue, so
#: :meth:`VaultIndex.current_note_findings` re-checks them before a read
#: reports them.
_RECHECKED_CODES = frozenset({"permalink-duplicate", "partial-rename"})


@dataclass(frozen=True, slots=True)
class _Claim:
    """One pending chunk as the embed worker claimed it — id, text, and the
    fingerprint of that text, which is what lets the worker tell afterwards
    whether the chunk it is about to mark ``ready`` is still the one it
    embedded (issue #336)."""

    chunk_id: int
    text: str
    fingerprint: str


class VaultIndex:
    """One vault's searchable projection.

    ``on_event`` is SPEC-201's ``index.reindexed``/
    ``index.embed_backlog_drained``/``doctor.finding`` hook point — see
    :data:`~palaia_hub.events.schema.HubEventHook`. Omitted (the default),
    this class behaves exactly as before this parameter existed.
    """

    def __init__(
        self,
        engine: VaultEngine,
        *,
        path: Path | None = None,
        embedding: EmbeddingConfig | None = None,
        embedder: Embedder | None = None,
        on_backlog_drained: Callable[[IndexStatus], None] | None = None,
        on_event: HubEventHook | None = None,
    ) -> None:
        self._engine = engine
        self._embedding = embedding or EmbeddingConfig()
        # SPEC-210 deliverable #2: called at most once per worker wake, the
        # moment the embed backlog transitions from "something pending" to
        # "fully drained" — the "done-event on the bus" acceptance
        # criterion. Deliberately generic (a status callback, not a bus
        # dependency): this module stays independent of any particular
        # event bus; the hub-level wiring that has one (see
        # ``palaia_hub.app.create_app``'s ``event_bus`` parameter) supplies
        # a closure that publishes onto it.
        self._on_backlog_drained = on_backlog_drained
        self.db = IndexDatabase(path or engine.root / INDEX_RELATIVE_PATH, engine.name)
        self.writer = IndexWriter(self.db, self._embedding)
        self.searcher = IndexSearch(self.db)
        #: Identity/graph/access reads the recall layer (SPEC-106) needs on
        #: top of :attr:`searcher`. Same database, different question shape.
        self.graph = GraphReader(self.db)
        self._doctor = VaultDoctor(engine)
        self._embedder: Embedder | None = embedder
        self._embedder_failed = ""
        # Issue #362: probes are serialised (a query and the worker must not
        # both load the model) and a failure schedules a retry, never a
        # permanent "unavailable".
        self._embedder_lock = asyncio.Lock()
        self._embedder_probe_attempts = 0
        self._embedder_retry_at = 0.0
        self._unsubscribe: Callable[[], None] | None = None
        self._worker: asyncio.Task[None] | None = None
        #: Issue #440: the doctor findings about single notes, by path, from
        #: the last :meth:`refresh_note_findings`. They are *candidates*:
        #: :meth:`current_note_findings` re-checks the ones another note can
        #: make untrue (a link, a shared permalink) before they are reported,
        #: and an event that touches a note drops its entries.
        self._note_findings: dict[str, tuple[Finding, ...]] = {}
        self._findings_task: asyncio.Task[None] | None = None
        #: Set by :meth:`close` so a running scan's file walk stops — cancelling
        #: the task cannot stop the thread it waits on.
        self._findings_stop = threading.Event()
        #: Paths an event touched while a scan ran: the scan read them before
        #: or after the change, so its findings about them are not trusted.
        self._findings_touched: set[str] | None = None
        self._wake = asyncio.Event()
        self._closing = False
        self._last_indexed_at = 0.0
        # Issue #332: a rebuild is one transaction over the shared connection,
        # so change events arriving while it runs are held here and replayed
        # once it has committed (or rolled back) — never applied into it.
        self._rebuild_lock = asyncio.Lock()
        self._rebuilding = False
        self._deferred: list[ChangeEvent] = []
        #: Who made the changes waiting to be embedded: the drained event
        #: names them, so a palaia agent is not started again by the
        #: indexing of its own notes (#1090).
        self._backlog_actors: set[str] = set()
        # Issue #356: one event is applied at a time. The engine publishes
        # after it has released its own lock, so two writers' events can
        # reach the index in either order and, worse, interleave here: a
        # modify's read-then-write around a delete's write put the deleted
        # note back into the index. Serialising the apply closes that.
        self._apply_lock = asyncio.Lock()
        #: Issue #404: the chunk-state aggregate ran on every hybrid query;
        #: it is recomputed only after a commit changed the database.
        self._embed_counts: tuple[int, dict[str, int]] | None = None
        #: SPEC-201's ``index.reindexed``/``index.embed_backlog_drained``/
        #: ``doctor.finding`` hook point — see :data:`HubEventHook`. ``None``
        #: (the default) keeps this class's behavior identical to before
        #: this hook existed. Named distinctly from :meth:`_on_event` below
        #: (the vault change-event subscriber) to avoid shadowing it.
        self._hub_event_hook = on_event

    def _emit(self, name: str, data: dict[str, object]) -> None:
        if self._hub_event_hook is None:
            return
        try:
            self._hub_event_hook(name, {**data, "vault": self._engine.name})
        except Exception:  # noqa: BLE001 - a hook must not break indexing
            logger.exception("hub event hook failed", extra={"event": name})

    # ------------------------------------------------------------- lifecycle

    async def open(
        self, *, build: bool = True, start_worker: bool = True, refresh_catalog: bool = True
    ) -> int:
        """Open the index, optionally build it, and subscribe to change events.

        Returns the number of notes indexed by the initial build (0 when
        ``build=False``). ``refresh_catalog=False`` builds from the catalog
        the engine already holds — the hub's startup opens each engine (one
        walk) and then its index, which used to walk the same files again
        (issue #403).
        """
        await asyncio.to_thread(self.db.open)
        indexed = await self.reindex(refresh_catalog=refresh_catalog) if build else 0
        if self._engine.bus is not None:
            self._unsubscribe = self._engine.bus.subscribe(self._on_event)
        if start_worker and self._embedding.enabled:
            self.start_worker()
        return indexed

    def start_worker(self) -> None:
        """Start the background embed worker (idempotent)."""
        if self._worker is None or self._worker.done():
            self._worker = asyncio.create_task(self._worker_loop())

    async def close(self) -> None:
        """Unsubscribe, stop the worker, close the database."""
        self._closing = True
        if self._unsubscribe is not None:
            self._unsubscribe()
        self._unsubscribe = None
        if self._worker is not None:
            self._wake.set()
            self._worker.cancel()
            with contextlib.suppress(asyncio.CancelledError):
                await self._worker
            self._worker = None
        if self._findings_task is not None:
            self._findings_stop.set()
            self._findings_task.cancel()
            with contextlib.suppress(asyncio.CancelledError):
                await self._findings_task
            self._findings_task = None
        await asyncio.to_thread(self.db.close)

    # -------------------------------------------------------- doctor plumbing

    def index_entries(self) -> Iterator[IndexEntry]:
        """:class:`~palaia_hub.vault.IndexView` implementation (drift check)."""
        return self.writer.index_entries()

    async def reindex(self, *, refresh_catalog: bool = True) -> int:
        """Full rebuild from files via the doctor's reindex hook.

        The whole walk is one transaction (see :class:`~.writer.IndexWriter`),
        and notes whose checksum already matches the index are skipped, so a
        no-op reindex is cheap enough to use as the response to any event the
        index cannot interpret precisely.
        """
        async with self._rebuild_lock:
            async with self._apply_lock:
                # Nothing is mid-apply once this is set (issue #356): an
                # update that had already passed the check below cannot
                # land its write inside the rebuild's transaction.
                self._rebuilding = True
            try:
                count = await self._engine.reindex(self.writer, refresh=refresh_catalog)
            finally:
                self._rebuilding = False
                deferred, self._deferred = self._deferred, []
            # Whatever changed while the rebuild ran is applied on top of it
            # now — a note written mid-rebuild is indexed, not dropped as
            # "stale" by finish(), because finish() never saw it (#332).
            for event in deferred:
                try:
                    await self.apply_event(event)
                except Exception:  # noqa: BLE001 - one bad replay must not lose the rest
                    logger.exception(
                        "deferred index update failed", extra={"event": type(event).__name__}
                    )
        self._last_indexed_at = time.monotonic()
        self._wake.set()
        logger.debug("reindexed %d note(s) of vault %s", count, self._engine.name)
        self._emit("index.reindexed", {"count": count})
        return count

    async def verify(self) -> list[Finding]:
        """Doctor verification *including* file↔index drift for this index."""
        findings = await self._doctor.verify(self)
        for finding in findings:
            self._emit(
                "doctor.finding",
                {"code": finding.code, "severity": finding.severity, "detail": finding.detail},
            )
        return findings

    def start_findings_scan(self) -> None:
        """Run :meth:`refresh_note_findings` once in the background (issue #440).

        Opt-in like :meth:`start_worker`: the hub calls it after opening the
        index, so a doctor, CLI or test that opens one walks the vault no
        more often than before. Idempotent while a scan is running.
        """
        if self._findings_task is None or self._findings_task.done():
            self._findings_task = asyncio.create_task(self._scan_findings())

    async def _scan_findings(self) -> None:
        try:
            await self.refresh_note_findings()
        except Exception:  # noqa: BLE001 - advice must never take the index down
            logger.warning("note findings scan failed", exc_info=True)

    async def refresh_note_findings(self) -> int:
        """Re-run the doctor's per-note checks and keep what they found.

        Only identity, encoding and links (:meth:`VaultDoctor.verify_notes`)
        — no git, manifest or index checks. Raises no ``doctor.finding``
        events: this is a cache for the nudge layer, not a doctor run the
        owner asked for. Returns how many notes have findings.
        """
        self._findings_touched = set()
        try:
            findings = await self._doctor.verify_notes(self._findings_stop)
            touched = self._findings_touched
        finally:
            self._findings_touched = None
        by_path: dict[str, list[Finding]] = {}
        for finding in findings:
            if finding.path is None:
                continue
            paths: tuple[str, ...] = (finding.path,)
            if finding.code == "permalink-duplicate":
                # The doctor files a duplicate under one claimant; a read can
                # land on any of them, so each gets it.
                paths = self._doctor.permalink_claimants(finding.path) or paths
            for path in paths:
                if path not in touched:
                    by_path.setdefault(path, []).append(finding)
        self._note_findings = {path: tuple(found) for path, found in by_path.items()}
        return len(self._note_findings)

    def note_findings(self, path: str) -> tuple[Finding, ...]:
        """The cached candidates for the note at ``path``, unchecked."""
        return self._note_findings.get(path, ())

    async def current_note_findings(self, path: str) -> tuple[Finding, ...]:
        """What is still true of the note at ``path`` among its cached findings.

        Nothing is checked for a note with no cached finding, which is almost
        every note. For one that has some, the findings another note can make
        untrue are checked against the vault as it is now, in a thread: a
        duplicate permalink against the engine's live catalog, a link to a
        renamed note by re-reading this one note's links. The cache keeps the
        candidates either way — a problem repaired on another note can come
        back the same way — and an event that touches this note during the
        check makes the answer ``()``.
        """
        cached = self._note_findings.get(path)
        if not cached:
            return ()
        if not any(f.code in _RECHECKED_CODES for f in cached):
            return cached
        current = await asyncio.to_thread(self._recheck_findings, path, cached)
        if self._note_findings.get(path) is not cached:
            return ()
        return current

    def _recheck_findings(self, path: str, cached: tuple[Finding, ...]) -> tuple[Finding, ...]:
        kept = [f for f in cached if f.code not in _RECHECKED_CODES]
        duplicates = [f for f in cached if f.code == "permalink-duplicate"]
        if duplicates and len(self._doctor.permalink_claimants(path)) > 1:
            kept.append(duplicates[0])
        if any(f.code == "partial-rename" for f in cached):
            relinked = self._doctor.note_link_findings(path)
            kept.extend(f for f in relinked if f.code == "partial-rename")
        return tuple(kept)

    def _forget_findings(self, event: ChangeEvent) -> None:
        """Drop the findings of every note an event touched.

        What another note can make untrue is not tracked here —
        :meth:`current_note_findings` re-checks it when the note is read.
        """
        paths = {event.path}
        if isinstance(event, NoteMoved | EntityRenamed) and event.previous_path:
            paths.add(event.previous_path)
        if isinstance(event, EntityRenamed):
            paths.update(event.rewritten_paths)
        if self._findings_touched is not None:
            self._findings_touched.update(paths)
        for path in paths:
            self._note_findings.pop(path, None)

    # ------------------------------------------------------------ event intake

    async def _on_event(self, event: ChangeEvent) -> None:
        """Apply one vault change event to the index."""
        try:
            await self.apply_event(event)
        except Exception:  # noqa: BLE001 - an index update must not break a write
            logger.exception("index update failed", extra={"event": type(event).__name__})

    async def apply_event(self, event: ChangeEvent) -> None:
        """Apply one change event (public so tests can drive it directly)."""
        # Before the lock: a finding about a note that just changed must not
        # be reported while the index is still catching up with the change.
        self._forget_findings(event)
        async with self._apply_lock:
            if self._rebuilding:
                self._deferred.append(event)
                return
            if isinstance(event, EntityRenamed):
                await self._apply_rename(event)
            elif isinstance(event, NoteDeleted):
                await self._forget_path(event.path, external=event.external)
            elif isinstance(event, NoteMoved):
                try:
                    note = await self._engine.read_note(event.path)
                except NoteNotFoundError:
                    # Moved again or deleted since: its next event says where
                    # it is, and its old path is gone either way.
                    await self._forget_path(event.previous_path, external=event.external)
                else:
                    if event.external and event.previous_path in self._engine.catalog:
                        await self._forget_path(event.previous_path, external=True)
                        await asyncio.to_thread(self.writer.upsert_note, note)
                    else:
                        await asyncio.to_thread(self.writer.move_note, event.previous_path, note)
            elif isinstance(event, (NoteCreated, NoteModified)):
                try:
                    note = await self._engine.read_note(event.path)
                except NoteNotFoundError:
                    # The note is gone already: a later delete overtook this
                    # event (issue #356). The index must agree with the disk,
                    # not with the event's age.
                    await asyncio.to_thread(self.writer.delete_note, event.path)
                else:
                    await asyncio.to_thread(self.writer.upsert_note, note)
            else:  # pragma: no cover - the union is closed today
                logger.debug("ignoring unknown event %s", type(event).__name__)
                return
            if event.actor:
                self._backlog_actors.add(event.actor)
            self._last_indexed_at = time.monotonic()
            self._wake.set()

    async def _forget_path(self, path: str, *, external: bool) -> None:
        """Remove the note that was at ``path``. After a change made outside
        palaia another one can be there by now, whose own event came first
        (issue #1425): that one is indexed."""
        if external and path in self._engine.catalog:
            try:
                note = await self._engine.read_note(path)
            except NoteNotFoundError:
                pass
            else:
                await asyncio.to_thread(self.writer.upsert_note, note)
                return
        await asyncio.to_thread(self.writer.delete_note, path)

    async def _apply_rename(self, event: EntityRenamed) -> None:
        """Re-index the renamed note and every note whose links were rewritten.

        The renamed note's new identity is indexed first, so the rewritten
        notes' relations resolve against it as they are re-read; anything
        that referenced the old permalink and was *not* rewritten (a
        ``memory://`` URL in prose, say) is unresolved by the identity
        change and re-linked through the old title, which the rename keeps
        as an alias (§4.2).
        """
        if event.previous_path and event.previous_path != event.path:
            await asyncio.to_thread(self.writer.delete_note, event.previous_path)
        for path in (event.path, *event.rewritten_paths):
            try:
                note = await self._engine.read_note(path)
            except NoteNotFoundError:
                await asyncio.to_thread(self.writer.delete_note, path)
            else:
                await asyncio.to_thread(self.writer.upsert_note, note)

    # ----------------------------------------------------------------- search

    async def search(
        self,
        query: str,
        *,
        mode: SearchMode = "hybrid",
        limit: int = 10,
        filters: SearchFilters | None = None,
        close_only: bool = False,
    ) -> SearchResults:
        """Search this vault. Never raises on odd query text.

        ``close_only`` leaves out notes that contain none of the words and are
        not close in meaning either (:attr:`EmbeddingConfig.min_similarity`,
        issue #1367): what a person or an AI app sees as search results. The
        recall layer does without it. It ranks its candidates again and shows
        few of them, and a limit costs some right answers.
        """
        embedding: Sequence[float] | None = None
        reason = ""
        if mode in ("vector", "hybrid"):
            embedding, reason = await self._embed_query(query)
        return await asyncio.to_thread(
            lambda: self.searcher.search(
                query,
                mode=mode,
                limit=limit,
                filters=filters,
                query_embedding=embedding,
                vectors_reason=reason,
                min_similarity=self._embedding.min_similarity if close_only else None,
            )
        )

    async def similar_notes(
        self,
        title: str,
        body: str,
        *,
        limit: int = 3,
        filters: SearchFilters | None = None,
        exclude: Collection[str] = (),
    ) -> list[NoteSimilarity]:
        """Indexed notes closest in meaning to a note-shaped ``title``/``body``.

        Issue #187: the signal behind the "this resembles an existing note"
        nudge on ``write``/``capture``. Each result carries a true cosine
        similarity (see :meth:`IndexSearch.similar`), best first; callers
        apply their own threshold.

        The text is embedded the way the index embeds a note's first chunk
        (:func:`~.embeddings.embeddable_text`, then
        :func:`~.embeddings.chunk_text`), so like is compared with like. This
        costs one *query* embedding — the same price a hybrid search pays —
        and never touches the backlog: the note's own vectors still come from
        the background worker. Returns ``[]`` whenever a vector query could
        not run (embeddings disabled, no backend, nothing embedded yet) —
        there is no text-only fallback, because a lexical score is not a
        similarity.
        """
        chunks = chunk_text(
            embeddable_text(title, body, ()),
            max_chars=self._embedding.max_chars,
            overlap_chars=self._embedding.overlap_chars,
        )
        if not chunks or limit <= 0:
            return []
        embedding, _reason = await self._embed_query(chunks[0].text, first_piece=True)
        if embedding is None:
            return []
        return await asyncio.to_thread(
            lambda: self.searcher.similar(embedding, limit=limit, filters=filters, exclude=exclude)
        )

    async def _embed_query(
        self, query: str, *, first_piece: bool = False
    ) -> tuple[Sequence[float] | None, str]:
        """Embed the query, or explain why the vector half cannot run.

        Deliberately checks the backlog *before* paying for a query embedding
        (~108 ms in the spike): with nothing ready to match against, the
        embedding would be wasted work on the answer path.

        ``first_piece`` cuts the text the way the worker cuts a note's.
        """
        status = self.embed_status()
        if not status.enabled:
            return None, "embeddings are disabled for this vault"
        if not status.available:
            return None, status.reason or "no embedding backend is available"
        if status.ready == 0:
            return None, (
                f"no vectors are ready yet ({status.pending} chunk(s) pending) — "
                f"answering from full-text search"
            )
        embedder = await self._ensure_embedder()
        if embedder is None:
            return None, self._embedder_failed or "no embedding backend is available"
        try:
            if first_piece:
                query = (await asyncio.to_thread(pieces_for, embedder, query))[0]
            vectors = await asyncio.to_thread(embedder.embed, [query])
        except Exception as exc:  # noqa: BLE001 - backend-specific failures
            logger.warning("query embedding failed, degrading to FTS: %s", exc)
            return None, f"query embedding failed ({exc})"
        return vectors[0], ""

    # ------------------------------------------------------------- embeddings

    async def _ensure_embedder(self) -> Embedder | None:
        """The embedder, loading it on first use; ``None`` while unavailable.

        A failed load is remembered only until its backoff expires (issue
        #362): the next caller after that retries, and a success clears the
        degraded status the search path reports meanwhile.
        """
        if self._embedder is not None:
            return self._embedder
        if time.monotonic() < self._embedder_retry_at:
            return None
        async with self._embedder_lock:
            if self._embedder is not None:
                return self._embedder
            if time.monotonic() < self._embedder_retry_at:
                return None
            try:
                embedder = await asyncio.to_thread(build_embedder, self._embedding)
            except EmbedderUnavailableError as exc:
                self._embedder_probe_attempts += 1
                delay = min(
                    _EMBEDDER_RETRY_INITIAL_SECONDS * 2 ** (self._embedder_probe_attempts - 1),
                    _EMBEDDER_RETRY_MAX_SECONDS,
                )
                self._embedder_retry_at = time.monotonic() + delay
                self._embedder_failed = str(exc)
                logger.warning("embeddings unavailable (retry in %.0fs): %s", delay, exc)
                return None
            self._embedder = embedder
            self._embedder_failed = ""
            self._embedder_probe_attempts = 0
            self._embedder_retry_at = 0.0
            self.db.meta_set(META_EMBED_MODEL, embedder.name)
            self.db.meta_set(META_EMBED_DIM, str(embedder.dim))
            return embedder

    def _worker_wait_seconds(self) -> float:
        """How long the worker may sleep: shorter while a probe retry is due."""
        if self._embedder is not None:
            return _WORKER_POLL_SECONDS
        return min(_WORKER_POLL_SECONDS, max(0.0, self._embedder_retry_at - time.monotonic()))

    async def _worker_loop(self) -> None:
        """Drain the embed backlog in batches, forever.

        The worker also *warms* the embedder (issue #362): a restarted hub
        whose index is fully embedded has nothing pending, so without this
        the model would load on the first hybrid query instead — minutes,
        on a cold download, on the answer path.
        """
        while not self._closing:
            try:
                await self._ensure_embedder()
            except asyncio.CancelledError:  # pragma: no cover - shutdown
                raise
            except Exception:  # noqa: BLE001 - the worker must survive anything
                logger.exception("embedder warm-up failed")
            try:
                await asyncio.wait_for(self._wake.wait(), timeout=self._worker_wait_seconds())
            except TimeoutError:
                pass
            self._wake.clear()
            embedded_this_wake = 0
            try:
                while batch := await self.embed_next_batch():
                    embedded_this_wake += batch
                if embedded_this_wake and self._on_backlog_drained is not None:
                    status = self.status()
                    if status.embeds.pending == 0:
                        self._on_backlog_drained(status)
            except asyncio.CancelledError:  # pragma: no cover - shutdown
                raise
            except Exception:  # noqa: BLE001 - the worker must survive anything
                logger.exception("embed worker batch failed")
                await asyncio.sleep(_WORKER_POLL_SECONDS)
                continue
            self._emit_backlog_drained_if_empty(embedded_this_wake)

    def _emit_backlog_drained_if_empty(self, embedded: int) -> None:
        """``index.embed_backlog_drained``: fires once the backlog actually
        reaches zero, not on every batch — a hook is a "caught up" signal,
        not a per-batch progress bar."""
        if embedded > 0 and self.embed_status().pending == 0:
            actors, self._backlog_actors = sorted(self._backlog_actors), set()
            self._emit("index.embed_backlog_drained", {"embedded": embedded, "actors": actors})

    async def embed_next_batch(self) -> int:
        """Embed one batch of pending chunks; returns how many were embedded.

        Public because it is also how tests (and a future CLI ``palaia
        index embed``) drain the backlog deterministically instead of racing
        the worker.
        """
        if not self._embedding.enabled:
            return 0
        if not await asyncio.to_thread(self._claim_batch):
            return 0
        embedder = await self._ensure_embedder()
        if embedder is None:
            return 0
        if not await asyncio.to_thread(self.db.ensure_vec_table, embedder.dim):
            logger.info(
                "vector table unavailable (%s); backlog left pending", self.db.vectors.reason
            )
            return 0
        rows = await self._claim_fitting_batch(embedder)
        if not rows:
            return 0
        texts = [claim.text for claim in rows]
        try:
            vectors = await asyncio.to_thread(embedder.embed, texts)
        except Exception as exc:  # noqa: BLE001 - backend-specific failures
            logger.warning("embedding batch failed: %s", exc)
            await asyncio.to_thread(self._record_failures, rows)
            return 0
        return await asyncio.to_thread(self._store_vectors, rows, vectors)

    async def drain_embeddings(self, *, timeout: float = 120.0) -> int:
        """Embed everything pending (test/CLI helper); returns chunks embedded."""
        deadline = time.monotonic() + timeout
        total = 0
        while time.monotonic() < deadline:
            done = await self.embed_next_batch()
            if done == 0:
                break
            total += done
        self._emit_backlog_drained_if_empty(total)
        return total

    async def _claim_fitting_batch(self, embedder: Embedder) -> list[_Claim]:
        """The next batch, with every text short enough for the model.

        A chunk that exceeds the model's window is split first (issue #1384);
        its further pieces are pending rows like any other.
        """
        while claims := await asyncio.to_thread(self._claim_batch):
            too_long = await asyncio.to_thread(self._pieces_of_too_long, embedder, claims)
            if not too_long:
                break
            await asyncio.to_thread(self._split_chunks, too_long)
        return claims

    @staticmethod
    def _pieces_of_too_long(
        embedder: Embedder, claims: Sequence[_Claim]
    ) -> list[tuple[_Claim, list[str]]]:
        split = [(claim, pieces_for(embedder, claim.text)) for claim in claims]
        return [(claim, pieces) for claim, pieces in split if len(pieces) > 1]

    def _split_chunks(self, split: Sequence[tuple[_Claim, list[str]]]) -> None:
        """Replace each chunk by its pieces, unless it changed meanwhile."""
        with self.db.lock:
            conn = self.db.conn
            for claim, pieces in split:
                cursor = conn.execute(
                    "UPDATE chunks SET text = ? WHERE id = ? AND fingerprint = ? "
                    "AND text = ? AND state = 'pending'",
                    (pieces[0], claim.chunk_id, claim.fingerprint, claim.text),
                )
                if cursor.rowcount != 1:
                    continue
                conn.executemany(
                    "INSERT INTO chunks(note_id, seq, piece, ref, fingerprint, text, state) "
                    "SELECT c.note_id, c.seq, (SELECT MAX(p.piece) + 1 FROM chunks p "
                    "WHERE p.note_id = c.note_id AND p.seq = c.seq), "
                    "c.ref, c.fingerprint, ?, 'pending' FROM chunks c WHERE c.id = ?",
                    [(piece, claim.chunk_id) for piece in pieces[1:]],
                )
            self.db.commit()

    def _claim_batch(self) -> list[_Claim]:
        with self.db.lock:
            rows = self.db.conn.execute(
                "SELECT id, text, fingerprint FROM chunks WHERE state = 'pending' "
                "ORDER BY id LIMIT ?",
                (self._embedding.batch_size,),
            ).fetchall()
        return [_Claim(int(row["id"]), str(row["text"]), str(row["fingerprint"])) for row in rows]

    def _store_vectors(self, claims: Sequence[_Claim], vectors: Sequence[Sequence[float]]) -> int:
        """Store each vector for the chunk it was computed from; return the count.

        Embedding takes seconds, and the chunk can change underneath (issue
        #336): an edit rewrites its text and fingerprint and resets it to
        ``pending``; a delete removes the row. The ``UPDATE`` therefore names
        the fingerprint the text was claimed with, and only a chunk that
        still matches gets the vector — a changed one stays ``pending`` for
        the next batch, a vanished one gets no orphan vector.
        """
        import sqlite_vec

        stored = 0
        with self.db.lock:
            conn = self.db.conn
            for claim, vector in zip(claims, vectors, strict=True):
                cursor = conn.execute(
                    "UPDATE chunks SET state = 'ready', attempts = 0 "
                    "WHERE id = ? AND fingerprint = ? AND state = 'pending'",
                    (claim.chunk_id, claim.fingerprint),
                )
                if cursor.rowcount != 1:
                    logger.debug(
                        "chunk %s changed or vanished while embedding; vector dropped",
                        claim.chunk_id,
                    )
                    continue
                conn.execute("DELETE FROM vec_chunks WHERE rowid = ?", (claim.chunk_id,))
                conn.execute(
                    "INSERT INTO vec_chunks(rowid, embedding) VALUES (?, ?)",
                    (claim.chunk_id, sqlite_vec.serialize_float32(list(vector))),
                )
                stored += 1
            self.db.commit()
        return stored

    def _record_failures(self, claims: Sequence[_Claim]) -> None:
        with self.db.lock:
            conn = self.db.conn
            for claim in claims:
                conn.execute(
                    "UPDATE chunks SET attempts = attempts + 1, "
                    "state = CASE WHEN attempts + 1 >= ? THEN 'failed' ELSE 'pending' END "
                    "WHERE id = ? AND fingerprint = ? AND state = 'pending'",
                    (_MAX_EMBED_ATTEMPTS, claim.chunk_id, claim.fingerprint),
                )
            self.db.commit()

    # ----------------------------------------------------------------- status

    def _chunk_counts(self) -> dict[str, int]:
        """Chunks per state, re-aggregated only when a commit changed them."""
        if not self.db.opened:
            return {"pending": 0, "ready": 0, "failed": 0}
        with self.db.lock:
            generation = self.db.generation
            cached = self._embed_counts
            if cached is not None and cached[0] == generation and not self.db.rebuilding:
                return dict(cached[1])
            counts = {"pending": 0, "ready": 0, "failed": 0}
            for row in self.db.conn.execute(
                "SELECT state, COUNT(*) AS n FROM chunks GROUP BY state"
            ).fetchall():
                counts[str(row["state"])] = int(row["n"])
            if not self.db.rebuilding:
                self._embed_counts = (generation, dict(counts))
        return counts

    def embed_status(self) -> EmbedStatus:
        """The embed backlog, as the status API reports it."""
        counts = self._chunk_counts()
        available = self.db.vectors.available
        reason = "" if available else self.db.vectors.reason
        if available and self._embedder_failed:
            available = False
            reason = self._embedder_failed
        model = self.db.meta_get(META_EMBED_MODEL) or self._embedding.model
        dim = self.db.meta_get(META_EMBED_DIM)
        return EmbedStatus(
            enabled=self._embedding.enabled,
            available=available,
            model=model,
            dim=int(dim) if dim else 0,
            total=sum(counts.values()),
            ready=counts["ready"],
            pending=counts["pending"],
            failed=counts["failed"],
            reason=reason,
        )

    def status(self) -> IndexStatus:
        """Everything the dashboard/CLI needs about this vault's index."""
        with self.db.lock:
            conn = self.db.conn
            notes = int(conn.execute("SELECT COUNT(*) AS n FROM notes").fetchone()["n"])
            observations = int(
                conn.execute("SELECT COUNT(*) AS n FROM observations").fetchone()["n"]
            )
            relations = int(conn.execute("SELECT COUNT(*) AS n FROM relations").fetchone()["n"])
            unresolved = int(
                conn.execute(
                    "SELECT COUNT(*) AS n FROM relations WHERE target_permalink IS NULL"
                ).fetchone()["n"]
            )
            by_type = {
                str(row["type"]): int(row["n"])
                for row in conn.execute(
                    "SELECT type, COUNT(*) AS n FROM notes GROUP BY type ORDER BY type"
                ).fetchall()
            }
        return IndexStatus(
            vault=self._engine.name,
            path=str(self.db.path),
            schema_version=SCHEMA_VERSION,
            notes=notes,
            observations=observations,
            relations=relations,
            unresolved_relations=unresolved,
            embeds=self.embed_status(),
            counts_by_type=by_type,
        )


__all__ = ["VaultIndex"]
