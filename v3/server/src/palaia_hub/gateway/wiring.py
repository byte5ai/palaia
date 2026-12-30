"""Real wiring: a :class:`~.vault_protocol.VaultService` backed by the vault
engine (SPEC-102).

SPEC-105 deliberately deferred this adapter — its module docstring says so
verbatim (:mod:`palaia_hub.gateway.vault_protocol`): the vault engine ran on
a parallel branch and was not merged when the memory tool family was built.
This module is that adapter, now that SPEC-102 has landed. It is a thin
pass-through: field names already mirror ``vault-format.md`` on both sides
(:class:`~.vault_protocol.NoteRecord` / :class:`~palaia_hub.vault.Note`), so
no translation layer is needed beyond unpacking frontmatter and mapping
engine exceptions to :class:`~.vault_protocol.VaultServiceError`.

**Search** is index-backed when a :class:`~palaia_hub.index.VaultIndex` is
passed in (SPEC-104): the tool's query runs as a hybrid FTS+vector query and
degrades to FTS while the embed backlog drains. Without an index the adapter
keeps its original linear substring scan — SPEC-105's trade-off — so every
caller that has not been taught about the index (and every test that wants
search with no SQLite file on disk) still works unchanged.

**Recall** (SPEC-106) needs that index unconditionally: identity resolution,
the relation graph, the access counters and note bodies all live there. An
adapter built without one answers ``recall``/``build_context`` with a
tool-level error naming the omission, rather than degrading into a worse
answer that looks like a real one.

The ``ranking`` argument is where the hub's configured decay weights arrive —
``EngineVaultService(engine, index, ranking=weights_from_settings(
config.recall))``, with ``weights_from_settings`` from
:mod:`palaia_hub.recall.ranking` and ``config.recall`` the ``recall:`` section
of ``config.yaml``. Omitting it uses
:data:`~palaia_hub.recall.DEFAULT_WEIGHTS`.
"""

from __future__ import annotations

import asyncio
import base64
import binascii
import logging
from collections.abc import Callable, Mapping, Sequence
from datetime import UTC, datetime
from typing import TYPE_CHECKING, Any, Literal, cast

from palaia_hub.events.schema import HubEventHook
from palaia_hub.index import SearchFilters, VaultIndex
from palaia_hub.nudges import DEFAULT_SIMILAR_NOTE_THRESHOLD
from palaia_hub.nudges.detectors import MAX_SIMILAR_NAMED
from palaia_hub.recall import DEFAULT_WEIGHTS, RankingWeights
from palaia_hub.recall.budget import DEFAULT_MAX_TOKENS
from palaia_hub.recall.models import ContextResult, RecallResult
from palaia_hub.recall.service import CALLER_ERRORS as _RECALL_CALLER_ERRORS
from palaia_hub.recall.service import DEFAULT_RECALL_LIMIT, RecallService
from palaia_hub.recall.traversal import DEFAULT_DEPTH
from palaia_hub.vault import (
    ENGINE,
    AmbiguousReferenceError,
    Attribution,
    CatalogEntry,
    ChecksumConflictError,
    InvalidPathError,
    MalformedFrontmatterError,
    Note,
    NoteAccessError,
    NoteExistsError,
    NoteNotFoundError,
    PermalinkConflictError,
    UncommittedWriteError,
    VaultEngine,
    VaultError,
    VolatileNameError,
)
from palaia_hub.vault import permalink as pl

from ..i18n import define_messages
from . import inbox as inbox_shape
from .vault_protocol import (
    IMPORT_SESSION_REPORT_LINES,
    CaptureResult,
    ConsolidateRunResult,
    ConsolidationQuestion,
    ImportFile,
    ImportJobInfo,
    ImportReportResult,
    ImportSessionResult,
    ImportStatusResult,
    InboxStatusResult,
    NoteFindingHit,
    NoteRecord,
    NoteSummary,
    ProposalSummary,
    ReviewDecideResult,
    ReviewQueueResult,
    SearchHit,
    SearchResponse,
    SimilarNoteHit,
    VaultService,
    VaultServiceError,
    VaultStatus,
    matched_channels,
)

if TYPE_CHECKING:  # the import core uses this package's `inbox`: no runtime import
    from palaia_hub.consolidation.service import ConsolidationService
    from palaia_hub.importers.jobs import ImportJob, ImportJobManager

logger = logging.getLogger("palaia_hub.gateway.wiring")

#: SPEC-702: how long after an agent's last one-shot import batch the
#: memory's "after this import" consolidation run starts.
AFTER_IMPORT_QUIET_SECONDS = 60.0

# The review decision is the one place here a person reads a text (the
# dashboard's "Needs review" page); the memory tools' errors are for agents
# and stay English.
_T = define_messages(
    "gateway_wiring",
    {
        "en": {
            "not_a_proposal": "{permalink!r} is not a review proposal",
            "not_awaiting_review": (
                "proposal {permalink!r} is not awaiting review "
                "(status: {status!r}, expected 'proposed')"
            ),
        },
        "de": {
            "not_a_proposal": "{permalink!r} ist kein Vorschlag zur Prüfung.",
            "not_awaiting_review": (
                "Der Vorschlag {permalink!r} wartet nicht auf eine Prüfung (Status: "
                "{status!r}, erwartet: 'proposed')."
            ),
        },
        "es": {
            "not_a_proposal": "{permalink!r} no es una propuesta de revisión.",
            "not_awaiting_review": (
                "La propuesta {permalink!r} no está pendiente de revisión (estado: "
                "{status!r}, se esperaba 'proposed')."
            ),
        },
        "fr": {
            "not_a_proposal": "{permalink!r} n'est pas une proposition à vérifier.",
            "not_awaiting_review": (
                "La proposition {permalink!r} n'attend pas de vérification (statut : "
                "{status!r}, attendu : 'proposed')."
            ),
        },
        "it": {
            "not_a_proposal": "{permalink!r} non è una proposta da controllare.",
            "not_awaiting_review": (
                "La proposta {permalink!r} non è in attesa di revisione (stato: "
                "{status!r}, previsto: 'proposed')."
            ),
        },
    },
)

# Every caller-facing engine failure this adapter might see, translated to
# VaultServiceError (see vault_protocol.VaultService's docstring: tool
# wrappers catch that type and turn it into a tool-level error result rather
# than an uncaught exception). VaultConfigError/VaultNotFoundError/GitError/
# VaultFormatVersionError are open/registry/git-plumbing failures, not
# per-call caller mistakes, so they are intentionally left to propagate.
_ENGINE_CALLER_ERRORS: tuple[type[Exception], ...] = (
    AmbiguousReferenceError,
    ChecksumConflictError,
    InvalidPathError,
    MalformedFrontmatterError,
    NoteAccessError,
    NoteExistsError,
    NoteNotFoundError,
    PermalinkConflictError,
    UncommittedWriteError,
    VolatileNameError,
)


#: Issue #187: how long ``write``/``capture`` wait for the similar-note check
#: before answering without it. The check normally costs one query embedding
#: (~15 ms on the default model, ~150 ms on bge-small); the ceiling is for the
#: first call after a restart, when the embedding model still has to load.
#: The check keeps running past it — so a loaded model is not thrown away —
#: but the write's result does not wait for it.
SIMILAR_NOTES_TIMEOUT_SECONDS = 2.0

#: Issue #440: how long a ``read`` waits for its note's doctor findings to be
#: re-checked. Advice on a read that already succeeded — on a slow disk the
#: read goes out without it.
NOTE_FINDINGS_TIMEOUT_SECONDS = 1.0

#: Note types a similar-note warning never points at: the vault manifest and
#: other ``meta`` notes (format spec §6, excluded from normal recall), and the
#: curator's review proposals (§8), which *describe* changes to notes rather
#: than being knowledge an agent should edit.
_SIMILAR_EXCLUDED_TYPES: tuple[str, ...] = ("meta", "proposal")


def tag_list(value: Any) -> list[str]:
    """Normalize a frontmatter ``tags`` value (list or comma-string) to a
    lowercase list, per vault-format.md §2.1."""
    if value is None:
        return []
    if isinstance(value, str):
        return [tag.strip().lower() for tag in value.split(",") if tag.strip()]
    return [str(tag).strip().lower() for tag in value if str(tag).strip()]


def note_path_for(title: str, folder: str = "") -> str:
    """The vault-relative path the ``write`` tool creates for ``title`` in ``folder``.

    One definition for the write itself and for the curator guard, which
    has to judge where a write would really land (issue #603).
    """
    folder = folder.strip("/")
    slug = pl.slugify(title) or "note"
    return f"{folder}/{slug}.md" if folder else f"{slug}.md"


def existing_folder(engine: VaultEngine, folder: str) -> str:
    """``folder`` in the spelling the vault already has (issue #1385).

    A note's permalink is lowercase, so an AI app that reads ``haus/miete``
    asks for the folder ``haus`` when the vault has ``Haus``. Each part that
    exists as written stays; otherwise the one folder that differs in case
    only is meant. Parts the vault does not have stay as written.
    """
    known: dict[str, set[str]] = {}
    for path in list(engine.catalog):
        parts = path.split("/")[:-1]
        for depth, name in enumerate(parts):
            known.setdefault("/".join(parts[:depth]), set()).add(name)
    found: list[str] = []
    for part in folder.strip("/").split("/"):
        names = known.get("/".join(found), set())
        alike = [name for name in names if name.casefold() == part.casefold()]
        found.append(alike[0] if part not in names and len(alike) == 1 else part)
    return "/".join(found)


def _folder_of(path: str) -> str:
    return path.rsplit("/", 1)[0] if "/" in path else ""


def _one_based(rank: int | None) -> int | None:
    """The index's 0-based channel rank as the 1-based one agents are told about.

    See :class:`palaia_hub.gateway.vault_protocol.SearchHit` — the shift
    happens once, here, so "rank 1" means "this channel's best answer"
    everywhere outside the index.
    """
    return None if rank is None else rank + 1


def _is_meta(note: Note) -> bool:
    """True for the vault manifest and any other ``type: meta`` note.

    Format spec §6: ``meta`` is "vault self-description... excluded from
    normal recall". ``search``/``list_notes``/``recent_activity`` are the
    tool family's normal-recall surface, so they filter it out; ``read`` and
    ``write``/``edit``/``move``/``delete`` do not — a caller that names
    ``meta/vault`` explicitly still gets it.
    """
    return str(note.frontmatter.get("type", "note")) == "meta"


def _age_seconds(created_iso: str) -> float:
    """Seconds since ``created_iso``; 0.0 when the timestamp is absent/unparseable."""
    if not created_iso:
        return 0.0
    try:
        created = datetime.fromisoformat(created_iso.replace("Z", "+00:00"))
    except ValueError:
        return 0.0
    return max((datetime.now(UTC) - created).total_seconds(), 0.0)


def _note_to_summary(note: Note | CatalogEntry) -> NoteSummary:
    frontmatter = note.frontmatter
    return NoteSummary(
        permalink=note.permalink or note.path,
        title=note.title,
        type=str(frontmatter.get("type", "note")),
        tags=tag_list(frontmatter.get("tags")),
        folder=_folder_of(note.path),
        modified=str(frontmatter.get("modified") or ""),
        # `status`/`capture_id` are format-spec §2.1 schema keys "relevant
        # beyond captures" (see NoteSummary's own field comment) — SPEC-208
        # is the first caller that needs a non-capture note's status (a
        # review/ proposal's `proposed`/`approved`/`rejected`/...), so this
        # is populated generically here rather than only where SPEC-107's
        # capture/inbox_status methods construct a result by hand.
        status=str(frontmatter.get("status") or ""),
        capture_id=str(frontmatter.get("capture_id") or ""),
    )


def _note_to_record(note: Note) -> NoteRecord:
    return NoteRecord(
        **_note_to_summary(note).model_dump(),
        created=str(note.frontmatter.get("created") or ""),
        body=note.body,
    )


class EngineVaultService:
    """:class:`VaultService` over one open :class:`~palaia_hub.vault.VaultEngine`.

    The engine must already be opened (``await engine.open(...)``) — this
    adapter does not manage the engine's lifecycle, only translates calls.
    The same goes for ``index``: pass an already-opened
    :class:`~palaia_hub.index.VaultIndex` to get indexed + hybrid search.

    ``similar_note_threshold`` is the hub's ``nudges.similar_note_threshold``
    (issue #187): the true cosine similarity at or above which
    :meth:`similar_notes` names an existing note after a ``write``/``capture``.
    ``None`` switches that check off (``nudges.similar_note_check: false``).

    ``on_event`` is SPEC-201's ``inbox.captured`` hook point: given, called
    after every ``capture()`` (including a duplicate-acknowledged one) with
    ``("inbox.captured", {...})`` — see :data:`~palaia_hub.events.schema.
    HubEventHook`. Omitted (the default), ``capture()`` behaves exactly as
    before this parameter existed.

    ``attribution`` names who is calling: given, every write, edit, move and
    delete is committed as that AI app instead of as the engine, which is
    what a note's history and the ``actor`` of its ``memory.entry.*`` event
    show. Omitted, or returning ``None``, the engine's own identity is used.
    """

    def __init__(
        self,
        engine: VaultEngine,
        index: VaultIndex | None = None,
        *,
        ranking: RankingWeights = DEFAULT_WEIGHTS,
        on_event: HubEventHook | None = None,
        similar_note_threshold: float | None = DEFAULT_SIMILAR_NOTE_THRESHOLD,
        attribution: Callable[[], Attribution | None] | None = None,
        import_jobs: ImportJobManager | None = None,
        consolidation: ConsolidationService | None = None,
    ) -> None:
        self._engine = engine
        #: SPEC-702: asks before an import writes, and runs consolidation
        #: after it. ``None`` (no hub wiring): imports ask nothing. Public,
        #: so the hub can attach it after building it from the model choice.
        self.consolidation = consolidation
        #: The pending "after this import" run of one-shot batches: each
        #: batch restarts it, so it runs once the batches stop coming.
        self._after_import: asyncio.Task[None] | None = None
        #: The hub's import jobs (issue #782); without them this memory
        #: offers the one-shot import tools only.
        self._import_jobs = import_jobs
        #: Import sessions whose preview outlasted the call that began it.
        self._waited_previews: set[str] = set()
        #: Names the caller of the tool call in progress (see
        #: :func:`palaia_hub.auth.attribution.client_attribution`), so a
        #: write is committed as the app that made it.
        self._attribution = attribution
        self._index = index
        #: Issue #187: the cosine similarity at which :meth:`similar_notes`
        #: reports an existing note; ``None`` switches the check off.
        self._similar_threshold = similar_note_threshold
        #: Similar-note checks that outlived their timeout (see
        #: :data:`SIMILAR_NOTES_TIMEOUT_SECONDS`), held so they are not
        #: garbage-collected mid-flight.
        self._background: set[asyncio.Future[Any]] = set()
        #: SPEC-201's ``inbox.captured`` hook point — see :data:`HubEventHook`.
        self._on_event = on_event
        # SPEC-106's recall layer works entirely off the index (identity
        # lookups, the relation graph, access counters and note bodies all
        # live there), so it exists only when an index does — see
        # `_recall_service` for what an index-less adapter answers instead.
        self._recall = (
            RecallService(index, vault=engine.name, weights=ranking) if index is not None else None
        )

    def _who(self) -> Attribution:
        """The caller to commit the write in progress as."""
        caller = self._attribution() if self._attribution is not None else None
        return caller or ENGINE

    async def status(self) -> VaultStatus:
        """Note count from the engine's catalog; search mode from the index's
        embed status (issue #524). Reads no note and runs no search."""
        # The manifest and other meta notes live under `meta/`; they are not
        # the vault's content and search never returns them either.
        notes = sum(1 for path in self._engine.catalog if not path.startswith("meta/"))
        if self._index is None:
            return VaultStatus(
                notes=notes,
                search="fulltext",
                search_note="no search index is open for this vault; keyword matching only",
            )
        embeds = await asyncio.to_thread(self._index.embed_status)
        if not embeds.enabled:
            return VaultStatus(
                notes=notes, search="fulltext", search_note="embeddings are switched off"
            )
        if not embeds.available:
            return VaultStatus(
                notes=notes,
                search="fulltext",
                search_note=embeds.reason or "the embedding backend is unavailable",
            )
        note = (
            f"{embeds.pending} passages still being embedded; meaning-based results "
            "catch up as they finish"
            if embeds.pending
            else ""
        )
        return VaultStatus(notes=notes, search="hybrid", search_note=note)

    async def search(self, query: str, *, limit: int = 10) -> SearchResponse:
        response, _ = await self.located_search(query, limit=limit)
        return response

    async def located_search(
        self, query: str, *, limit: int = 10
    ) -> tuple[SearchResponse, list[str]]:
        """:meth:`search`, and the path of each hit's file: two files can
        carry the same permalink (issue #1349)."""
        if self._index is not None:
            return await self._indexed_search(query, limit=limit)
        return await self._scan_search(query, limit=limit)

    async def _indexed_search(self, query: str, *, limit: int) -> tuple[SearchResponse, list[str]]:
        """Hybrid search through the SPEC-104 index.

        ``meta`` notes are excluded here rather than filtered afterwards
        (format spec §6: meta is "excluded from normal recall"), so the
        requested ``limit`` is a limit on results the caller can use.

        The index addresses hits below note granularity (an observation's
        synthetic permalink, §9.2). The MCP-visible :class:`SearchHit` stays
        note-level on purpose — that is the tool contract SPEC-105 froze and
        SPEC-113 snapshots — so a sub-note hit reports its note's permalink
        and lets its snippet carry the matched line.

        The index's per-hit channel ranks and the result set's
        mode/``degraded`` pair are passed through (ranks shifted to 1-based,
        see :func:`_one_based`): the index knows which channel found what,
        and the agent asking is the one that has to weigh it.
        """
        assert self._index is not None
        results = await self._index.search(
            query,
            mode="hybrid",
            limit=limit,
            filters=SearchFilters(exclude_types=("meta",)),
            close_only=True,
        )
        response = SearchResponse(
            hits=[
                SearchHit(
                    permalink=hit.permalink,
                    title=hit.title,
                    snippet=hit.snippet,
                    score=round(hit.score, 6),
                    matched=matched_channels(
                        fts_rank=hit.fts_rank,
                        vector_rank=hit.vector_rank,
                        effective_mode=results.effective_mode,
                    ),
                    fts_rank=_one_based(hit.fts_rank),
                    vector_rank=_one_based(hit.vector_rank),
                )
                for hit in results.hits
            ],
            mode=results.mode,
            effective_mode=results.effective_mode,
            degraded=results.degraded,
            degraded_reason=results.degraded_reason,
        )
        return response, [hit.path for hit in results.hits]

    async def _scan_search(self, query: str, *, limit: int) -> tuple[SearchResponse, list[str]]:
        needle = query.lower()
        found: list[tuple[SearchHit, str]] = []
        # Snapshot before iterating: every step below `await`s (read_note),
        # and the vault watcher can mutate the engine's catalog dict
        # concurrently between those awaits (external edits land while a
        # search is in flight) — iterating the live mapping would then
        # raise "dictionary changed size during iteration".
        for entry in list(self._engine.catalog.values()):
            note = await self._engine.read_note(entry.path)
            if _is_meta(note):
                continue
            haystack = f"{note.title}\n{note.body}".lower()
            if needle not in haystack:
                continue
            idx = haystack.find(needle)
            start = max(0, idx - 20)
            snippet = note.body[start : start + len(query) + 40].strip()
            hit = SearchHit(
                permalink=note.permalink or note.path,
                title=note.title,
                snippet=snippet,
                score=1.0 if needle in note.title.lower() else 0.5,
                matched=["text"],
            )
            found.append((hit, note.path))
        found.sort(key=lambda item: item[0].score, reverse=True)
        found = found[:limit]
        # No index open means no full-text ranking and no vectors at all —
        # a plain substring walk. That is a degraded answer to a hybrid
        # question, so it says so rather than passing itself off as search.
        response = SearchResponse(
            hits=[hit for hit, _ in found],
            mode="hybrid",
            effective_mode="scan",
            degraded=True,
            degraded_reason="no index open for this vault — substring scan only",
        )
        return response, [path for _, path in found]

    async def read(self, permalink: str) -> NoteRecord:
        try:
            note = await self._engine.read_note(permalink)
        except _ENGINE_CALLER_ERRORS as exc:
            raise VaultServiceError(str(exc)) from exc
        record = _note_to_record(note)
        return await self._with_resolved_body(record)

    async def _with_resolved_body(self, record: NoteRecord) -> NoteRecord:
        """Attach the embed-resolved body, when there is an index to resolve with.

        Resolution failures are deliberately swallowed: ``read`` answering
        with the note as written is strictly better than ``read`` failing
        because one value reference in it is broken (and §5.3's markers mean
        a *resolvable* problem never raises in the first place).
        """
        if self._recall is None:
            return record
        try:
            resolved = await self._recall.resolved_body(record.permalink)
        except Exception:  # noqa: BLE001 - never fail a read over a reference
            return record
        if resolved.text == record.body or resolved.text.strip() == record.body.strip():
            return record
        return record.model_copy(
            update={
                "resolved_body": resolved.text,
                "resolution_warnings": [str(warning) for warning in resolved.warnings],
            }
        )

    # ----------------------------------------------------------------- recall

    def _recall_service(self) -> RecallService:
        if self._recall is None:
            raise VaultServiceError(
                "recall needs this vault's search index, and none is attached. "
                "Fix: open a VaultIndex for the vault and pass it to "
                "EngineVaultService(engine, index)."
            )
        return self._recall

    async def recall(
        self,
        *,
        query: str = "",
        ref: str = "",
        limit: int = DEFAULT_RECALL_LIMIT,
        model: str = "",
    ) -> RecallResult:
        service = self._recall_service()
        try:
            return await service.recall(query=query, ref=ref, limit=limit, model=model)
        except _RECALL_CALLER_ERRORS as exc:
            raise VaultServiceError(str(exc)) from exc

    async def build_context(
        self,
        *,
        ref: str = "",
        query: str = "",
        depth: int = DEFAULT_DEPTH,
        timeframe: str = "",
        max_tokens: int = DEFAULT_MAX_TOKENS,
        model: str = "",
    ) -> ContextResult:
        service = self._recall_service()
        try:
            return await service.build_context(
                ref=ref,
                query=query,
                depth=depth,
                timeframe=timeframe,
                max_tokens=max_tokens,
                model=model,
            )
        except _RECALL_CALLER_ERRORS as exc:
            raise VaultServiceError(str(exc)) from exc

    async def write(
        self,
        title: str,
        body: str,
        *,
        folder: str = "",
        type: str = "note",  # noqa: A002 - matches the vault-format field name
        tags: list[str] | None = None,
    ) -> NoteRecord:
        home = existing_folder(self._engine, folder)
        relative = self._free_path_for(title, home)
        frontmatter: dict[str, Any] = {"type": type}
        if tags is not None:
            frontmatter["tags"] = list(tags)
        while True:
            try:
                result = await self._engine.write_note(
                    relative,
                    body=body,
                    title=title,
                    frontmatter=frontmatter,
                    must_create=True,
                    attribution=self._who(),
                )
                break
            except _ENGINE_CALLER_ERRORS as exc:
                if isinstance(exc, NoteExistsError):
                    # A note written at the same moment took the name (issue
                    # #1424). The same name again: that note has this title.
                    taken, relative = relative, self._free_path_for(title, home)
                    if relative != taken:
                        continue
                raise VaultServiceError(str(exc)) from exc
        assert result.note is not None  # write_note always returns a note
        return _note_to_record(result.note)

    def _free_path_for(self, title: str, folder: str) -> str:
        """Where a new note titled ``title`` goes.

        "C#" and "C++" share the name ``c.md``, and every title without a
        Latin letter shares ``note.md``: such a note gets the next free name
        (issue #1381). A name that a note of the same title has is returned
        as it is, for the write to refuse: that is the note to edit.
        """
        relative = note_path_for(title, folder)
        stem = relative.removesuffix(".md")
        wanted = " ".join(title.split()).casefold()
        number = 2
        while True:
            try:
                entry = self._engine.catalog.get(self._engine.normalize_path(relative))
            except InvalidPathError:
                return relative  # for the write to refuse
            if entry is None or " ".join(entry.title.split()).casefold() == wanted:
                return relative
            relative = f"{stem}-{number}.md"
            number += 1

    async def captured_before(self, delivery: str) -> bool:
        """Whether the capture of ``delivery`` was made in this vault, also
        when the curator has filed it and deleted it since.

        The caller writes each delivery as a session of its own (``session``
        of its :class:`~palaia_hub.vault.models.Attribution`), so the commit
        that adds the note says so for good, and the note itself does where
        a stop came before that commit."""
        if await self._engine.session_in_history(delivery):
            return True
        return any(
            isinstance(origin := note.frontmatter.get("origin"), dict)
            and origin.get("session") == delivery
            for note in await self._inbox_captures()
        )

    async def capture(
        self,
        *,
        what_it_concerns: str,
        why_keep: str,
        content: str,
        source: str | None = None,
    ) -> CaptureResult:
        what_it_concerns = what_it_concerns.strip()
        why_keep = why_keep.strip()
        content = content.strip()
        content_hash = inbox_shape.content_hash_for(what_it_concerns, why_keep, content)

        resolved_source = (source or "").strip() or inbox_shape.default_source()

        slug = pl.slugify(what_it_concerns) or "capture"
        taken = ""
        while True:
            # Dedup guard (format spec §7): an identical capture is acked, not duplicated.
            for existing in await self._inbox_captures():
                existing_hash = inbox_shape.extract_capture_hash(existing.body)
                if existing_hash == content_hash:
                    fm_status = str(existing.frontmatter.get("status") or "uncurated")
                    duplicate_result = CaptureResult(
                        permalink=existing.permalink or existing.path,
                        title=existing.title,
                        capture_id=str(existing.frontmatter.get("capture_id") or ""),
                        status=fm_status,
                        duplicate=True,
                    )
                    self._emit_captured(duplicate_result, source=resolved_source)
                    return duplicate_result

            relative = f"inbox/{slug}.md"
            suffix = 2
            while await self._capture_path_taken(relative):
                relative = f"inbox/{slug}-{suffix}.md"
                suffix += 1
            permalink = relative[: -len(".md")]
            capture_id = inbox_shape.capture_id_for(permalink)
            body = inbox_shape.compose_capture_body(
                what_it_concerns=what_it_concerns,
                why_keep=why_keep,
                content=content,
                source=resolved_source,
                content_hash=content_hash,
            )
            frontmatter = dict(inbox_shape.capture_frontmatter(capture_id=capture_id))
            try:
                result = await self._engine.write_note(
                    relative,
                    body=body,
                    title=what_it_concerns,
                    frontmatter=frontmatter,
                    # The permalink the id was derived from (format spec §7), not
                    # one minted from the title: that could fall back to a retired
                    # capture's permalink once its file is gone (issue #602).
                    permalink=permalink,
                    attribution=self._who(),
                    must_create=True,
                )
                break
            except _ENGINE_CALLER_ERRORS as exc:
                if isinstance(exc, NoteExistsError) and relative != taken:
                    # A capture saved at the same moment took the name. It
                    # can also be this very capture, so look again from the top.
                    taken = relative
                    continue
                raise VaultServiceError(str(exc)) from exc
        assert result.note is not None
        captured = CaptureResult(
            permalink=result.note.permalink or permalink,
            title=result.note.title,
            capture_id=capture_id,
            status="uncurated",
        )
        self._emit_captured(captured, source=resolved_source)
        return captured

    def _emit_captured(self, result: CaptureResult, *, source: str) -> None:
        """SPEC-201's ``inbox.captured`` hook point — see :data:`HubEventHook`."""
        if self._on_event is None:
            return
        data: dict[str, Any] = {
            "vault": self._engine.name,
            "permalink": result.permalink,
            "capture_id": result.capture_id,
            "title": result.title,
            "source": source,
            "duplicate": result.duplicate,
        }
        if (actor := self._who().actor) is not None:
            data["actor"] = actor
        try:
            self._on_event("inbox.captured", data)
        except Exception:  # noqa: BLE001 - a hook must not break a capture
            logger.exception("inbox.captured hook failed")

    async def similar_notes(
        self, title: str, body: str, *, exclude: str = ""
    ) -> list[SimilarNoteHit]:
        """Existing notes at or above the similarity threshold (issue #187).

        Needs the index's vectors: without an index, with embeddings off, or
        before anything is embedded, there is no true similarity to hold
        against a threshold, and the answer is ``[]`` — a lexical score is not
        a substitute (issue #481). Never raises and never waits longer than
        :data:`SIMILAR_NOTES_TIMEOUT_SECONDS`: the write it advises on has
        already succeeded.
        """
        threshold = self._similar_threshold
        if self._index is None or threshold is None:
            return []
        check = asyncio.ensure_future(
            self._index.similar_notes(
                title,
                body,
                limit=MAX_SIMILAR_NAMED,
                filters=SearchFilters(exclude_types=_SIMILAR_EXCLUDED_TYPES),
                exclude=(exclude,) if exclude else (),
            )
        )
        self._background.add(check)
        check.add_done_callback(self._settle_background)
        try:
            found = await asyncio.wait_for(
                asyncio.shield(check), timeout=SIMILAR_NOTES_TIMEOUT_SECONDS
            )
        except TimeoutError:
            logger.info(
                "similar-note check took over %.1fs; answering without it",
                SIMILAR_NOTES_TIMEOUT_SECONDS,
            )
            return []
        except Exception:  # noqa: BLE001 - advice must never fail a write
            logger.warning("similar-note check failed", exc_info=True)
            return []
        return [
            SimilarNoteHit(
                permalink=note.permalink,
                title=note.title,
                similarity=round(note.similarity, 4),
            )
            for note in found
            if note.similarity >= threshold
        ]

    async def note_findings(self, reference: str, *, expected: str = "") -> list[NoteFindingHit]:
        """The index's doctor findings for one note that are still true (issue #440).

        ``reference`` is resolved exactly as :meth:`read` resolves it, so the
        answer is about the note that was read — also for a note without a
        permalink, or one sharing its permalink with another. ``expected`` is
        the read note's permalink: if the reference names a different note by
        now, the answer is ``[]`` rather than that note's findings. Never
        waits longer than :data:`NOTE_FINDINGS_TIMEOUT_SECONDS`. Without an
        index nothing was scanned, and the answer is ``[]``.
        """
        if self._index is None:
            return []
        try:
            entry = self._engine.resolve(reference)
        except VaultError:
            return []
        if expected and (entry.permalink or entry.path) != expected:
            return []
        try:
            found = await asyncio.wait_for(
                self._index.current_note_findings(entry.path),
                timeout=NOTE_FINDINGS_TIMEOUT_SECONDS,
            )
        except TimeoutError:
            logger.info(
                "note-findings check took over %.1fs; read sent without it",
                NOTE_FINDINGS_TIMEOUT_SECONDS,
            )
            return []
        return [
            NoteFindingHit(code=finding.code, line=finding.line, path=entry.path)
            for finding in found
        ]

    def _settle_background(self, check: asyncio.Future[Any]) -> None:
        """Forget a finished check; mark a late failure as seen, not lost."""
        self._background.discard(check)
        if not check.cancelled() and check.exception() is not None:
            logger.debug("late similar-note check failed: %s", check.exception())

    async def inbox_status(self) -> InboxStatusResult:
        captures = [
            note
            for note in await self._inbox_captures()
            if str(note.frontmatter.get("status") or "") == "uncurated"
        ]
        if not captures:
            return InboxStatusResult(count=0)

        def created_of(note: Note) -> str:
            return str(note.frontmatter.get("created") or "")

        captures.sort(key=created_of)
        oldest, newest = captures[0], captures[-1]
        oldest_age = _age_seconds(created_of(oldest))
        return InboxStatusResult(
            count=len(captures),
            oldest_capture_id=str(oldest.frontmatter.get("capture_id") or ""),
            oldest_age_seconds=oldest_age,
            last_capture_id=str(newest.frontmatter.get("capture_id") or ""),
            last_captured_at=created_of(newest),
        )

    async def _inbox_captures(self) -> list[Note]:
        notes: list[Note] = []
        for entry in list(self._engine.catalog.values()):
            if not entry.path.startswith("inbox/"):
                continue
            note = await self._engine.read_note(entry.path)
            if str(note.frontmatter.get("type", "note")) == "capture":
                notes.append(note)
        return notes

    def _path_exists(self, relative: str) -> bool:
        return any(entry.path == relative for entry in self._engine.catalog.values())

    async def _capture_path_taken(self, relative: str) -> bool:
        """Whether a new capture must not use ``relative``.

        A capture's id is derived from its permalink (format spec §7), so a
        path an earlier capture used must never be handed out again — not
        even after the curator retired that capture and deleted its file.
        The new capture would inherit the old id, and verification would
        take the old capture's provenance line as proof that the new
        content was saved (issue #602). The vault's git history is the
        lifetime record of every path; it survives retirement and restarts.
        """
        if self._path_exists(relative):
            return True
        return await asyncio.to_thread(self._engine.git.path_in_history, relative)

    async def edit(
        self,
        permalink: str,
        *,
        body: str | None = None,
        append: str | None = None,
        tags: list[str] | None = None,
    ) -> NoteRecord:
        try:
            current = await self._engine.read_note(permalink)
        except _ENGINE_CALLER_ERRORS as exc:
            raise VaultServiceError(str(exc)) from exc
        new_body = current.body
        if body is not None:
            new_body = body
        if append is not None:
            # `current.body` (and any caller-supplied `body`) already ends
            # in a trailing newline once written through the engine (its
            # canonical write form always does) — strip it first so append
            # does not leave a blank line between the old and new content.
            base = new_body.rstrip("\n")
            new_body = f"{base}\n{append}" if base else append
        frontmatter = {"tags": list(tags)} if tags is not None else None
        try:
            result = await self._engine.edit_note(
                permalink,
                body=new_body,
                frontmatter=frontmatter,
                expected_checksum=current.checksum,
                attribution=self._who(),
            )
        except _ENGINE_CALLER_ERRORS as exc:
            raise VaultServiceError(str(exc)) from exc
        assert result.note is not None
        return _note_to_record(result.note)

    async def move(self, permalink: str, folder: str) -> NoteRecord:
        try:
            entry = self._engine.resolve(permalink)
        except _ENGINE_CALLER_ERRORS as exc:
            raise VaultServiceError(str(exc)) from exc
        filename = entry.path.rsplit("/", 1)[-1]
        folder = existing_folder(self._engine, folder)
        new_path = f"{folder}/{filename}" if folder else filename
        try:
            result = await self._engine.move_note(permalink, new_path, attribution=self._who())
        except _ENGINE_CALLER_ERRORS as exc:
            raise VaultServiceError(str(exc)) from exc
        assert result.note is not None
        return _note_to_record(result.note)

    async def delete(self, permalink: str) -> bool:
        try:
            await self._engine.delete_note(permalink, attribution=self._who())
        except NoteNotFoundError:
            return False
        except _ENGINE_CALLER_ERRORS as exc:
            raise VaultServiceError(str(exc)) from exc
        return True

    async def list_notes(self, *, folder: str = "") -> list[NoteSummary]:
        return [summary for _, summary in self.listed(folder=folder)]

    def listed(self, *, folder: str = "") -> list[tuple[str, NoteSummary]]:
        """Each note of ``folder`` with its path, which tells two files that
        carry the same permalink apart (issue #1349)."""
        folder = existing_folder(self._engine, folder)
        summaries: list[tuple[str, NoteSummary]] = []
        for entry in list(self._engine.catalog.values()):
            if folder and _folder_of(entry.path) != folder:
                continue
            if entry.meta:
                continue
            summaries.append((entry.path, _note_to_summary(entry)))
        summaries.sort(key=lambda item: (item[1].permalink, item[0]))
        return summaries

    async def recent_activity(self, *, limit: int = 10) -> list[NoteSummary]:
        entries = sorted(
            self._engine.catalog.values(), key=lambda entry: entry.mtime_ns, reverse=True
        )
        summaries: list[NoteSummary] = []
        for entry in entries:
            if len(summaries) >= limit:
                break
            if entry.meta:
                continue
            summaries.append(_note_to_summary(entry))
        return summaries

    # ------------------------------------------------------- review (SPEC-208)

    async def _review_proposals(self) -> list[Note]:
        notes: list[Note] = []
        for entry in list(self._engine.catalog.values()):
            if not entry.path.startswith("review/"):
                continue
            note = await self._engine.read_note(entry.path)
            if str(note.frontmatter.get("type", "note")) == "proposal":
                notes.append(note)
        return notes

    async def review_queue(self) -> ReviewQueueResult:
        proposals = [
            ProposalSummary(
                permalink=note.permalink or note.path,
                title=note.title,
                status=str(note.frontmatter.get("status") or ""),
                created=str(note.frontmatter.get("created") or ""),
                body=note.body,
            )
            for note in await self._review_proposals()
        ]
        proposals.sort(key=lambda p: p.created or p.permalink)
        return ReviewQueueResult(proposals=proposals)

    async def review_decide(self, permalink: str, decision: str) -> ReviewDecideResult:
        try:
            current = await self._engine.read_note(permalink)
        except _ENGINE_CALLER_ERRORS as exc:
            raise VaultServiceError(str(exc)) from exc
        if str(current.frontmatter.get("type", "note")) != "proposal":
            raise VaultServiceError(_T("not_a_proposal", permalink=permalink))
        current_status = str(current.frontmatter.get("status") or "")
        if current_status != "proposed":
            raise VaultServiceError(
                _T("not_awaiting_review", permalink=permalink, status=current_status)
            )
        try:
            result = await self._engine.edit_note(
                permalink,
                frontmatter={"status": decision},
                expected_checksum=current.checksum,
                attribution=self._who(),
            )
        except _ENGINE_CALLER_ERRORS as exc:
            raise VaultServiceError(str(exc)) from exc
        assert result.note is not None
        return ReviewDecideResult(permalink=result.note.permalink or permalink, status=decision)

    async def import_files(
        self,
        files: Sequence[ImportFile],
        *,
        source: str,
        dry_run: bool,
        exported_at: str | None = None,
        destination: Literal["note", "capture"] | None = None,
        options: Mapping[str, str] | None = None,
        consolidation: str | None = None,
    ) -> ImportReportResult:
        """Issue #739: one agent batch through the import core's service.

        The files become source items through the core's own batch loader
        (caps, path safety, text check); the source choice, the mapping and
        the writes are :class:`~palaia_hub.importers.ImportService`'s, the
        same as for the CLI and the dashboard upload. Writes are committed as
        ``palaia-import`` with ``import`` provenance, not as the calling app.
        """
        # Imported here, not at module level: the import core's runner uses
        # this package's `inbox` module, so a module-level import would make
        # `import palaia_hub.importers` circular.
        from palaia_hub.importers import (
            BATCH_LIMITS,
            IMPORT_INPUT_ERRORS,
            ImportOptions,
            ImportService,
            items_from_batch,
        )

        answer = None if dry_run else self._import_answer(consolidation)
        caller_errors: tuple[type[Exception], ...] = (ImportFileError, *IMPORT_INPUT_ERRORS)
        try:
            load = items_from_batch(
                [_import_file_entry(file) for file in files], limits=BATCH_LIMITS
            )
            report = await ImportService(self._import_engine, limits=BATCH_LIMITS).run(
                load,
                source=source,
                vault=self._engine.name,
                options=ImportOptions(
                    exported_at=exported_at or None,
                    destination=destination,
                    extra=dict(options or {}),
                ),
                origin="",
                dry_run=dry_run,
            )
        except caller_errors as exc:
            raise VaultServiceError(str(exc)) from exc
        result = ImportReportResult.model_validate(report.to_json())
        if dry_run:
            result.consolidation = self._consolidation_question()
        elif self.consolidation is not None:
            self.consolidation.record_import_answer(self._engine.name, answer)
            if result.created:
                await self._schedule_after_import(answer)
        return result

    # ------------------------------------------ consolidation (SPEC-702)

    def _import_answer(self, consolidation: str | None) -> Any:
        """The import's answer to SPEC-702's question, checked before any
        write: an unset memory refuses an apply without one."""
        if self.consolidation is None:
            return None
        from palaia_hub.consolidation.service import ConsolidationUnanswered

        answer = (consolidation or "").strip().lower() or None
        try:
            return self.consolidation.require_import_answer(self._engine.name, answer)
        except (ConsolidationUnanswered, ValueError) as exc:
            raise VaultServiceError(str(exc)) from exc

    def _consolidation_question(self) -> ConsolidationQuestion | None:
        if self.consolidation is None:
            return None
        return ConsolidationQuestion.model_validate(
            self.consolidation.import_question(self._engine.name)
        )

    async def _schedule_after_import(self, answer: str | None) -> None:
        """One-shot batches arrive one call at a time: the run starts once
        none came for :data:`AFTER_IMPORT_QUIET_SECONDS`.

        The run is bound to this memory's durable identity, taken now: a
        memory closed and created anew under the same name meanwhile is
        another memory, which this import's answer never reaches."""
        consolidation = self.consolidation
        if consolidation is None:
            return
        if self._after_import is not None and not self._after_import.done():
            self._after_import.cancel()
        vault = self._engine.name
        memory_id = await self._engine.identity()

        async def later() -> None:
            await asyncio.sleep(AFTER_IMPORT_QUIET_SECONDS)
            await consolidation.after_import(vault, answer, memory_id=memory_id)

        self._after_import = asyncio.get_running_loop().create_task(later())

    # --------------------------------------------- import sessions (#782)

    def _jobs(self) -> ImportJobManager:
        if self._import_jobs is None:
            raise VaultServiceError(
                "import sessions are not available on this connection; send the files with "
                "the import_preview and import_apply tools instead"
            )
        return self._import_jobs

    def _session(self, session: str) -> ImportJob:
        from palaia_hub.importers.jobs import UnknownImportJobError

        try:
            job = self._jobs().get(session.strip())
        except UnknownImportJobError as exc:
            raise VaultServiceError(str(exc)) from exc
        if job.vault != self._engine.name:
            raise VaultServiceError(
                f"import {session!r} belongs to the memory {job.vault!r}; use that memory's "
                f"import tools"
            )
        return job

    async def import_session_open(
        self,
        *,
        source: str,
        exported_at: str | None = None,
        destination: Literal["note", "capture"] | None = None,
        options: Mapping[str, str] | None = None,
    ) -> ImportSessionResult:
        from palaia_hub.importers import IMPORT_INPUT_ERRORS
        from palaia_hub.importers.jobs import ImportJobError

        try:
            job = await self._jobs().create(
                vault=self._engine.name,
                source=source,
                transport="session",
                origin="an import session of a connected AI app",
                exported_at=exported_at or None,
                destination=destination,
                options=dict(options or {}),
            )
        except _session_errors(ImportJobError, IMPORT_INPUT_ERRORS) as exc:
            raise VaultServiceError(str(exc)) from exc
        return ImportSessionResult(job=_job_info(job))

    async def import_session_add(
        self, session: str, files: Sequence[ImportFile]
    ) -> ImportSessionResult:
        from palaia_hub.importers import BATCH_LIMITS, IMPORT_INPUT_ERRORS, items_from_batch
        from palaia_hub.importers.jobs import ImportJobError

        job = self._session(session)
        try:
            load = items_from_batch(
                [_import_file_entry(file) for file in files], limits=BATCH_LIMITS
            )
            job = await self._jobs().add_files(job.id, load)
        except _session_errors(ImportJobError, IMPORT_INPUT_ERRORS, ImportFileError) as exc:
            raise VaultServiceError(str(exc)) from exc
        return ImportSessionResult(job=_job_info(job))

    async def import_session_preview(
        self, session: str, *, wait_seconds: float
    ) -> ImportSessionResult:
        from palaia_hub.importers import IMPORT_INPUT_ERRORS
        from palaia_hub.importers.jobs import ImportJobError

        job = self._session(session)
        jobs = self._jobs()
        try:
            # A preview this call waited for in vain before is not begun anew:
            # its report is the answer, once. Later calls get it again as long
            # as neither the files nor the memory changed.
            waited = job.id in self._waited_previews and job.preview_counts is not None
            if job.state != "previewing" and not (
                (waited and job.state == "open" and not job.error)
                or await jobs.preview_is_current(job.id)
            ):
                await jobs.preview(job.id)
        except _session_errors(ImportJobError, IMPORT_INPUT_ERRORS) as exc:
            raise VaultServiceError(str(exc)) from exc
        job = await jobs.wait(job.id, wait_seconds)
        finished = job.state != "previewing"
        if finished:
            self._waited_previews.discard(job.id)
        else:
            self._waited_previews.add(job.id)
        shown = finished and job.preview_counts is not None and not job.error
        report = jobs.report(job.id, "preview") if shown else None
        return ImportSessionResult(
            job=_job_info(job),
            report=_trimmed_report(report) if report else None,
            consolidation=self._consolidation_question(),
        )

    async def import_session_apply(
        self, session: str, consolidation: str | None = None
    ) -> ImportSessionResult:
        from palaia_hub.importers import IMPORT_INPUT_ERRORS
        from palaia_hub.importers.jobs import ImportJobError

        job = self._session(session)
        answer = self._import_answer(consolidation)
        try:
            job = await self._jobs().start_apply(job.id, consolidation=answer)
        except _session_errors(ImportJobError, IMPORT_INPUT_ERRORS) as exc:
            raise VaultServiceError(str(exc)) from exc
        if self.consolidation is not None:
            self.consolidation.record_import_answer(self._engine.name, answer)
        return ImportSessionResult(job=_job_info(job))

    async def import_session_cancel(self, session: str) -> ImportSessionResult:
        from palaia_hub.importers.jobs import ImportJobError

        job = self._session(session)
        if job.transport != "session":
            raise VaultServiceError(
                f"import {session!r} was started in the palaia dashboard; the user cancels it "
                f"there, in Memories › Import"
            )
        if job.state == "done":
            raise VaultServiceError("this import is already finished; there is nothing to cancel")
        try:
            job = await self._jobs().cancel(job.id)
        except ImportJobError as exc:
            raise VaultServiceError(str(exc)) from exc
        self._waited_previews.discard(job.id)
        return ImportSessionResult(job=_job_info(job))

    async def import_status(self, job: str = "") -> ImportStatusResult:
        if job.strip():
            return ImportStatusResult(jobs=[_job_info(self._session(job))])
        return ImportStatusResult(
            jobs=[_job_info(item) for item in self._jobs().list(self._engine.name)]
        )

    async def consolidate_run(self) -> ConsolidateRunResult:
        if self.consolidation is None:
            raise VaultServiceError("consolidation is not available on this connection.")
        from palaia_hub.consolidation.service import ConsolidationRefused

        try:
            run = await self.consolidation.start(self._engine.name, "manual")
        except (ConsolidationRefused, LookupError) as exc:
            raise VaultServiceError(str(exc)) from exc
        return ConsolidateRunResult(run=run.id, mode=run.mode, state=run.state)

    async def _import_engine(self, name: str) -> VaultEngine:
        if name != self._engine.name:  # pragma: no cover - the service passes ours
            raise VaultServiceError(f"this tool family imports into {self._engine.name!r} only")
        return self._engine


def _session_errors(
    job_error: type[Exception], input_errors: tuple[type[Exception], ...], *more: type[Exception]
) -> tuple[type[Exception], ...]:
    """The caller errors of an import-session call, as one ``except`` tuple."""
    return (job_error, *input_errors, *more)


def _job_info(job: ImportJob) -> ImportJobInfo:
    return ImportJobInfo.model_validate(job.to_json(), from_attributes=False)


def _trimmed_report(report: dict[str, Any]) -> ImportReportResult:
    """A preview's report for the model: counts, and at most
    :data:`IMPORT_SESSION_REPORT_LINES` of the files it cannot take and of
    the items it would not write (the created ones are counted, not listed)."""
    trimmed = dict(report)
    trimmed["items"] = [
        item for item in report.get("items", []) if item.get("outcome") != "created"
    ][:IMPORT_SESSION_REPORT_LINES]
    trimmed["skipped"] = list(report.get("skipped", []))[:IMPORT_SESSION_REPORT_LINES]
    return ImportReportResult.model_validate(trimmed)


class ImportFileError(ValueError):
    """An import batch entry that cannot be read (both or neither of text
    and base64, broken base64, an unreadable ``modified`` time)."""


def _import_file_entry(file: ImportFile) -> tuple[str, bytes, datetime | None]:
    """``(path, content, mtime)`` of one batch entry, for the core's loader."""
    if (file.text is None) == (file.base64 is None):
        raise ImportFileError(
            f"import file {file.path!r}: give its content as either text or base64, "
            f"exactly one of them"
        )
    if file.text is not None:
        content = file.text.encode("utf-8")
    else:
        assert file.base64 is not None
        try:
            content = base64.b64decode(file.base64, validate=True)
        except (binascii.Error, ValueError) as exc:
            raise ImportFileError(
                f"import file {file.path!r}: base64 content does not decode ({exc})"
            ) from exc
    return file.path, content, _import_mtime(file)


def _import_mtime(file: ImportFile) -> datetime | None:
    if not file.modified:
        return None
    try:
        parsed = datetime.fromisoformat(file.modified.strip().replace("Z", "+00:00"))
    except ValueError as exc:
        raise ImportFileError(
            f"import file {file.path!r}: modified {file.modified!r} is not an ISO 8601 "
            f"time. Fix: send e.g. '2026-03-01T09:30:00Z', or leave it out."
        ) from exc
    if parsed.utcoffset() is None:
        raise ImportFileError(
            f"import file {file.path!r}: modified {file.modified!r} names no time zone. "
            f"Fix: add one, e.g. 'Z' for UTC, or leave it out."
        )
    return parsed.astimezone(UTC)


if TYPE_CHECKING:
    # Static-only check (never executed): EngineVaultService must satisfy
    # the VaultService protocol exactly like FakeVaultService does.
    _typecheck: VaultService = EngineVaultService(cast(VaultEngine, None))

__all__ = ["EngineVaultService", "note_path_for", "tag_list"]
