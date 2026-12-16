"""Dashboard REST surface for the wizard and the memory explorer (SPEC-110).

SPEC-109 built the shell and the always-on ``/api/health``/``/api/info``/
``/api/events`` routes; SPEC-107/108 added the opt-in inbox-status and
token-management surfaces. This module is the last opt-in piece: the two
screens that need an API SPEC-109 never built — the onboarding wizard's
"first vault" step, and the memory explorer's folder tree / note view /
local graph. Mounted by :func:`palaia_hub.app.create_app` only when it is
given a ``vault_registry`` (a :class:`~palaia_hub.vault.VaultRegistry`),
same opt-in pattern as ``gateway``/``token_store`` — a caller that only
needs the MCP surface, or only the inbox-status endpoint, does not gain an
unused router.

SPEC-208 adds the review queue's REST mirror here too (``GET .../review``,
``POST .../review/{permalink}/decision``): the future dashboard
review-queue screen and the review-queue MCP App both end up calling the
same :meth:`~palaia_hub.gateway.vault_protocol.VaultService.review_decide`
underneath, so "approve from the app" and "approve from the dashboard" are
one code path, not two that could drift.

Every route talks to the real vault engine through
:class:`~palaia_hub.gateway.wiring.EngineVaultService` (SPEC-113's
adapter) for the actions that protocol already covers (list/read/search);
history and the local link graph reach past that protocol into the engine
directly, because :class:`~palaia_hub.gateway.vault_protocol.VaultService`
has no method for either (by design — see that module's docstring: it is
the narrow surface the *memory tools* need, not the dashboard's).

**Local graph, not a global hairball** (SPEC-110's deliverable #2): outbound
links come from scanning the note's own body with
:func:`palaia_hub.vault.links.iter_links`; inbound links come from a linear
scan of every other note's body for a link that resolves back to this note
— the same trade-off :class:`EngineVaultService.search` already makes (no
SPEC-104 index exists yet). A link that resolves to nothing yet (format
spec: "linked before it exists") is silently skipped rather than treated as
an error — it is not a graph edge until the target note exists.
"""

from __future__ import annotations

import dataclasses
import errno
import logging
from collections.abc import Awaitable, Callable
from datetime import UTC, datetime, timedelta
from pathlib import Path
from typing import Literal

from fastapi import APIRouter, HTTPException, Query
from pydantic import BaseModel, ConfigDict, Field

from .auth.attribution import AttributionSource
from .backup import archive_holds
from .consolidation.service import ConsolidationService
from .curator.profile import CURATOR_PROFILE_PATH
from .curator.wiring import CuratorWiring
from .events.bus import EventBus, publish_event
from .gateway.config import CONSOLIDATION_PROFILE_PATH, DEFAULT_GATEWAY_PROFILE, VaultMountConfig
from .gateway.dynamic import DynamicGateway
from .gateway.vault_protocol import (
    NoteRecord,
    NoteSummary,
    ReviewDecideResult,
    ReviewQueueResult,
    SearchHit,
    VaultServiceError,
)
from .gateway.wiring import EngineVaultService
from .index import IndexStatus, VaultIndex, embed_progress
from .state import Transaction
from .vault import (
    AmbiguousReferenceError,
    CommitInfo,
    InvalidPathError,
    Note,
    NoteNotFoundError,
    VaultConfigError,
    VaultEngine,
    VaultError,
    VaultInfo,
    VaultNotFoundError,
    VaultRegistry,
)
from .vault import permalink as pl
from .vault.links import iter_links
from .vault.registry import UNDO_CREATE, creation_intent, mark_creation
from .vault.watcher import VaultWatcher

# Two starter notes offered by the wizard's "start from a template" switch
# (deliverable #1). Deliberately small and deletable — a template is a
# learning aid, never a dependency (onboarding.html: "Deletable, no
# lock-in."). The welcome note's wikilink to itself would be silly, so the
# example note links to it instead, demonstrating that a link works before
# its target note is read again.
logger = logging.getLogger("palaia_hub.dashboard_api")


async def _async(action: Callable[..., object], *args: object) -> None:
    action(*args)


async def _drop_index(indexes: dict[str, VaultIndex], key: str, index: VaultIndex) -> None:
    if indexes.get(key) is index:
        del indexes[key]
    await index.close()


async def _drop_watcher(watchers: dict[str, VaultWatcher], key: str, watcher: VaultWatcher) -> None:
    if watchers.get(key) is watcher:
        del watchers[key]
    await watcher.stop()


def _not_saved(exc: OSError) -> HTTPException:
    """A change palaia could not write; every step taken was undone."""
    if exc.errno in (errno.ENOSPC, errno.EDQUOT):
        return HTTPException(
            status_code=507,
            detail="palaia could not save the change: the disk is full. Nothing was "
            "changed. Fix: free disk space, then try again.",
        )
    return HTTPException(
        status_code=500,
        detail=f"palaia could not save the change ({exc.strerror or exc}). Nothing was "
        "changed. Fix: check that palaia's data folder is writable, then try again.",
    )


_TEMPLATE_NOTES: tuple[tuple[str, str], ...] = (
    (
        "Welcome to this memory",
        "This is a starter note so the memory is not empty on day one.\n\n"
        "Delete it whenever you like; nothing depends on it. Connect an AI app "
        "and ask it to remember something, or write your first real note "
        "yourself under Memories.\n",
    ),
    (
        "Example project",
        "An example of what a note can look like: a title, a folder, and "
        "whatever you want to say. Link to another note with two square "
        "brackets around its title, like [[Welcome to this memory]] — the "
        "link resolves even if you write the target note later.\n",
    ),
)


class VaultOut(BaseModel):
    """One registered vault (registry name + manifest-declared identity)."""

    model_config = ConfigDict(extra="forbid")

    key: str
    purpose: str | None = None
    path: str
    writable: bool
    note_count: int
    #: A task-bound vault (issue #168): promote what is worth keeping, then
    #: close it (``POST .../promote``, ``POST .../close``).
    ephemeral: bool = False
    #: When an ephemeral vault is due to be closed (ISO 8601 UTC), if set.
    expires: str | None = None
    #: Whether a backup holds this vault: false for one kept in a folder
    #: outside the hub's data folder (:func:`palaia_hub.backup.archive_holds`).
    in_backup: bool = True


class RecentChangeOut(BaseModel):
    """One recently changed note, for Home's activity feed on first load."""

    vault: str
    permalink: str
    title: str
    #: The note's ``modified`` frontmatter (ISO 8601), or empty when the note
    #: carries none (a file written outside the engine).
    modified: str
    #: Who made the note's last change, as its last commit names them: an AI
    #: app ("Claude Code CLI"), ``"human"`` for an edit outside palaia, or
    #: empty for palaia's own writes and when the history cannot say.
    actor: str = ""


class CreateVaultRequest(BaseModel):
    """The wizard's "first vault" step, and any later "add a vault" call."""

    model_config = ConfigDict(extra="forbid")

    key: str
    purpose: str | None = None
    #: Absolute directory for the vault's files. Omitted (the common case,
    #: the wizard never asks for a path unless the owner clicks "Change…")
    #: defaults to ``<hub home>/vaults/<key>``.
    path: str | None = None
    #: Seed the two starter notes above (onboarding.html's "Start from a
    #: template" switch).
    template: bool = False
    #: Create a task-bound vault (issue #168): gather the sources for one
    #: task in it, promote what is worth keeping into a long-lived vault,
    #: then close it. Written to the manifest as ``lifecycle: ephemeral``.
    ephemeral: bool = False
    #: Days until the ephemeral vault is due to be closed; the doctor warns
    #: once it is overdue. Nothing is closed or deleted automatically.
    ttl_days: int | None = Field(default=None, ge=1, le=3650)


class PromoteRequest(BaseModel):
    """Copy chosen notes out of a vault into another one (issue #168)."""

    model_config = ConfigDict(extra="forbid")

    #: The vault the notes are copied into — usually a long-lived one.
    target: str
    #: The notes to copy, by permalink (or anything the vault resolves: a
    #: path or a title). Order is kept; duplicates are refused.
    notes: list[str] = Field(min_length=1, max_length=500)


class PromotedNoteOut(BaseModel):
    """One note :class:`PromoteRequest` copied."""

    model_config = ConfigDict(extra="forbid")

    source: str
    permalink: str
    path: str


class PromoteOut(BaseModel):
    """What ``POST .../promote`` copied, and where to."""

    model_config = ConfigDict(extra="forbid")

    source: str
    target: str
    promoted: list[PromotedNoteOut]


class CloseVaultRequest(BaseModel):
    """Close an ephemeral vault — the explicit, typed confirmation."""

    model_config = ConfigDict(extra="forbid")

    #: Must repeat the vault's key exactly, so a stray or replayed call on
    #: the wrong vault is refused instead of acted on.
    confirm: str


class CloseVaultOut(BaseModel):
    """What ``POST .../close`` did."""

    model_config = ConfigDict(extra="forbid")

    key: str
    #: Where the vault's files — notes, git history, index — now live.
    archived_to: str


class ReviewDecisionRequest(BaseModel):
    """The review-queue screen's approve/reject action (SPEC-208, format
    spec §8) — the identical decision the review-queue MCP App's
    ``review_decide`` tool makes, through the same
    :meth:`~palaia_hub.gateway.vault_protocol.VaultService.review_decide`
    call, so both paths flip a proposal's status the exact same way."""

    model_config = ConfigDict(extra="forbid")

    decision: Literal["approved", "rejected"]


class CommitOut(BaseModel):
    """One git commit from a note's history (explorer's "History" panel)."""

    model_config = ConfigDict(extra="forbid")

    sha: str
    subject: str
    author_name: str
    committed_at: str

    @classmethod
    def from_commit(cls, commit: CommitInfo) -> CommitOut:
        return cls(
            sha=commit.sha,
            subject=commit.subject,
            author_name=commit.author_name,
            committed_at=commit.committed_at.isoformat(),
        )


class GraphNodeOut(BaseModel):
    """One node in a note's local graph — enough to link to it."""

    model_config = ConfigDict(extra="forbid")

    permalink: str
    title: str


class ResolvedLinkOut(BaseModel):
    """One link target as the author wrote it, and the note it leads to."""

    model_config = ConfigDict(extra="forbid")

    target: str
    permalink: str
    title: str


class LocalGraphOut(BaseModel):
    """A note's one-hop neighborhood: what it links to, what links to it."""

    model_config = ConfigDict(extra="forbid")

    outbound: list[GraphNodeOut]
    inbound: list[GraphNodeOut]
    #: Every link target as written in the body (``[[target]]``) that resolves
    #: to another note, so the reader can turn exactly those into links.
    resolved: list[ResolvedLinkOut]


class EmbedStatusOut(BaseModel):
    """Embedding backlog — SPEC-210 deliverable #3's status surface."""

    model_config = ConfigDict(extra="forbid")

    enabled: bool
    available: bool
    model: str
    dim: int
    total: int
    ready: int
    pending: int
    failed: int
    reason: str


class IndexStatusOut(BaseModel):
    """One vault's index status: the dashboard's "index status" tile.

    ``embed_progress_percent`` and ``embed_summary`` are pre-computed here
    rather than left for the dashboard to derive, so the wording (SPEC-210's
    "searchable now, semantic search catching up — N%") comes from one
    place instead of being re-implemented in TypeScript.
    """

    model_config = ConfigDict(extra="forbid")

    vault: str
    schema_version: int
    notes: int
    observations: int
    relations: int
    unresolved_relations: int
    embeds: EmbedStatusOut
    embed_progress_percent: int
    embed_summary: str

    @classmethod
    def from_status(cls, status: IndexStatus) -> IndexStatusOut:
        embeds = status.embeds
        percent, summary = embed_progress(embeds)
        return cls(
            vault=status.vault,
            schema_version=status.schema_version,
            notes=status.notes,
            observations=status.observations,
            relations=status.relations,
            unresolved_relations=status.unresolved_relations,
            embeds=EmbedStatusOut(**dataclasses.asdict(embeds)),
            embed_progress_percent=percent,
            embed_summary=summary,
        )


async def _last_author(engine: VaultEngine, permalink: str) -> str:
    """The author of a note's last commit, or "" when it is palaia itself or
    the history cannot say (a note deleted since, a vault without history)."""
    try:
        commits = await engine.history(permalink, limit=1)
    except (VaultError, OSError):
        return ""
    author = commits[0].author_name.strip() if commits else ""
    return "" if author == "palaia" else author


def _vault_out(key: str, info: VaultInfo, *, home: Path) -> VaultOut:
    return VaultOut(
        key=key,
        purpose=info.purpose,
        path=info.path,
        writable=info.writable,
        note_count=info.note_count,
        ephemeral=info.ephemeral,
        expires=info.expires,
        in_backup=archive_holds(home, Path(info.path)),
    )


#: Promotion never copies the vault manifest or a curator proposal: the
#: first is the source vault's identity, the second only means anything
#: inside the vault whose notes it proposes to change.
_UNPROMOTABLE_DIRS = ("meta/", "review/")


async def _get_engine(registry: VaultRegistry, vault_key: str) -> VaultEngine:
    try:
        return await registry.get(vault_key)
    except VaultNotFoundError as exc:
        raise HTTPException(status_code=404, detail=str(exc)) from exc


def build_dashboard_router(
    registry: VaultRegistry,
    *,
    indexes: dict[str, VaultIndex] | None = None,
    watchers: dict[str, VaultWatcher] | None = None,
    dynamic_gateway: DynamicGateway | None = None,
    curator: CuratorWiring | None = None,
    event_bus: EventBus | None = None,
    attribution: AttributionSource | None = None,
    consolidation: ConsolidationService | None = None,
) -> APIRouter:
    """Build the wizard + explorer router, bound to ``registry``.

    Args:
        registry: as before this SPEC.
        event_bus: given, a successful ``POST /api/vaults`` also publishes
            ``memory.vault.created`` (SPEC-504) — the wizard-step timestamp
            the local-only funnel store (:mod:`palaia_hub.funnel`) keys its
            "time to first vault" off of. Omitted, vault creation behaves
            exactly as before this parameter existed.
        indexes: the hub's ``{vault_key: VaultIndex}`` mapping (SPEC-210).
            Given, a vault created here also gets a real
            :class:`~palaia_hub.index.VaultIndex` opened and added to this
            same dict (so ``GET .../index_status`` and the hub's own
            shutdown-time ``index.close()`` loop see it too), and
            ``search_notes`` below runs through it instead of the linear
            engine scan. Omitted, vault creation behaves exactly as before
            this parameter existed — no index, no ``index_status`` route.
        dynamic_gateway: the SPEC-210
            :class:`~palaia_hub.gateway.dynamic.DynamicGateway`. Given, a
            vault created here is also mounted into
            :data:`DEFAULT_GATEWAY_PROFILE` on the running gateway — no hub
            restart needed before an MCP client can reach it. Omitted
            (unchanged default), a wizard-created vault stays
            dashboard/REST-visible only, exactly as documented in this
            module's docstring before this parameter existed.
        curator: the hub's wired-up curator (SPEC-206/301), when
            ``curator.enabled``. Given, a vault created here also joins the
            curator profile's vault set and its guard's tool-action map —
            closing SPEC-206's documented "curator starts curating that
            vault's inbox after the next hub restart" gap (SPEC-301
            deliverable #4). Omitted, behavior is unchanged: the vault is
            still mounted on :data:`DEFAULT_GATEWAY_PROFILE` alone.
        consolidation: memory consolidation (SPEC-702); a vault created
            here asks its import question over MCP like the others.
    """
    router = APIRouter(tags=["dashboard"])

    @router.post("/api/vaults", response_model=VaultOut)
    async def create_vault(body: CreateVaultRequest) -> VaultOut:
        if body.ttl_days is not None and not body.ephemeral:
            raise HTTPException(
                status_code=400,
                detail=(
                    "only an ephemeral vault has a time limit. Fix: set ephemeral to "
                    "true, or leave ttl_days out."
                ),
            )
        path = Path(body.path) if body.path else registry.home / "vaults" / body.key
        expires = (
            datetime.now(tz=UTC) + timedelta(days=body.ttl_days)
            if body.ttl_days is not None
            else None
        )
        # SPEC-707 (#1003): registering the memory, its index and watcher,
        # the curator and the mounts are one change. Recorded first, so a
        # process end anywhere in between is undone at the next start; a
        # failure or cancellation here undoes every step taken.
        # Issue #1046: what would refuse the creation is checked before the
        # journal names it, so an undo never acts on another vault; the
        # journal and the folder's mark carry this creation's own id.
        try:
            registry.check_new(body.key, path)
        except VaultConfigError as exc:
            raise HTTPException(status_code=400, detail=str(exc)) from exc
        tx = Transaction(registry.home, f"create the memory {body.key!r}")
        intent = creation_intent(registry.home, body.key, path, tx.id)
        try:
            tx.intent(UNDO_CREATE, intent)
        except OSError as exc:
            tx.rollback()
            raise _not_saved(exc) from exc
        undo: list[Callable[[], Awaitable[object]]] = []
        try:
            made_dir = False
            try:
                mark_creation(registry.home, intent)
                made_dir = intent["created"] is True
                # Before the registration: a failure inside it (vaults.yaml
                # not saved) is undone like any later step.
                undo.append(lambda: registry.discard_creation(intent, made_dir=made_dir))
                engine = await registry.create(
                    body.key,
                    path,
                    purpose=body.purpose,
                    ephemeral=body.ephemeral,
                    expires=expires,
                )
            except VaultConfigError as exc:
                raise HTTPException(status_code=400, detail=str(exc)) from exc
            if body.template:
                for title, note_body in _TEMPLATE_NOTES:
                    await engine.write_note(f"{pl.slugify(title)}.md", body=note_body, title=title)

            index: VaultIndex | None = None
            if indexes is not None:
                index = VaultIndex(engine)
                await index.open()
                undo.append(lambda: _drop_index(indexes, body.key, index))
                # Issue #440: the same background doctor pass a vault that
                # existed at startup gets (`palaia_hub.serve`).
                index.start_findings_scan()
                indexes[body.key] = index
            # Issue #316: a vault created through the wizard gets its
            # external-edit watcher right away, same as a vault that existed
            # at startup (`palaia_hub.serve`); the app lifespan stops it.
            if watchers is not None:
                watcher = VaultWatcher(engine)
                await watcher.start()
                undo.append(lambda: _drop_watcher(watchers, body.key, watcher))
                watchers[body.key] = watcher

            if consolidation is not None:
                # SPEC-702: a new memory starts unanswered, also when an
                # earlier memory of the same name had its own answer.
                consolidation.forget(body.key)
            if dynamic_gateway is not None:
                # The same caller lookup the vaults mounted at startup got,
                # so a memory created later attributes its writes too.
                service = EngineVaultService(
                    engine, index, attribution=attribution, consolidation=consolidation
                )
                mount = VaultMountConfig(
                    key=body.key,
                    name=body.key,
                    purpose=body.purpose or "A palaia memory vault.",
                )
                # Curator wiring first: by the time the curator profile
                # becomes reachable with this vault mounted (next), its guard
                # already recognizes the vault's tools — fail-closed in
                # between rather than briefly wide open.
                if curator is not None:
                    await curator.add_vault(engine, mount)
                    undo.append(lambda: _async(curator.remove_vault, body.key))
                profile_paths = [DEFAULT_GATEWAY_PROFILE]
                if curator is not None:
                    profile_paths.append(CURATOR_PROFILE_PATH)
                    # SPEC-702: consolidation's read-only profile, whose
                    # guard the curator wiring just taught this vault's tools.
                    profile_paths.append(CONSOLIDATION_PROFILE_PATH)
                await dynamic_gateway.add_vault(mount, service, profile_paths=profile_paths)
            tx.commit()
        except BaseException as exc:
            for step in reversed(undo):
                try:
                    await step()
                except Exception:
                    logger.exception("could not undo a step of creating the memory %r", body.key)
            tx.rollback()
            if isinstance(exc, OSError):
                raise _not_saved(exc) from exc
            raise

        if event_bus is not None:
            publish_event(
                event_bus,
                "memory.vault.created",
                origin="dashboard",
                vault=body.key,
                data={"key": body.key, "purpose": body.purpose},
            )

        return _vault_out(body.key, engine.info(), home=registry.home)

    @router.post("/api/vaults/{vault_key}/promote", response_model=PromoteOut)
    async def promote_notes(vault_key: str, body: PromoteRequest) -> PromoteOut:
        """Copy chosen notes into another vault (issue #168).

        All-or-nothing up front: every note is resolved and every target
        slot checked before the first write, so a refused request leaves
        the target vault exactly as it was. Each note keeps its path, its
        permalink (so wikilinks between promoted notes still resolve) and
        its frontmatter, including who originally wrote it; the target
        vault's commit names the source vault. The source is left alone —
        closing it is a separate, explicit step.
        """
        if body.target == vault_key:
            raise HTTPException(
                status_code=400,
                detail="a vault cannot promote notes into itself. Fix: name another target.",
            )
        source = await _get_engine(registry, vault_key)
        target = await _get_engine(registry, body.target)
        if not target.writable:
            raise HTTPException(
                status_code=409,
                detail=f"vault {body.target!r} is read-only (unknown vault format version).",
            )
        plan: list[tuple[str, Note]] = []
        seen: set[str] = set()
        for reference in body.notes:
            try:
                entry = source.resolve(reference)
                note = await source.read_note(entry.path)
            except (NoteNotFoundError, AmbiguousReferenceError, InvalidPathError) as exc:
                raise HTTPException(status_code=404, detail=str(exc)) from exc
            if entry.path in seen:
                raise HTTPException(
                    status_code=400, detail=f"note {reference!r} is listed more than once."
                )
            seen.add(entry.path)
            if entry.path.startswith(_UNPROMOTABLE_DIRS):
                raise HTTPException(
                    status_code=400,
                    detail=(
                        f"{entry.path!r} is vault housekeeping (the manifest or a curator "
                        f"proposal), not knowledge to keep. Fix: leave it out."
                    ),
                )
            if note.undecodable or note.malformed_frontmatter:
                raise HTTPException(
                    status_code=409,
                    detail=(
                        f"{entry.path!r} cannot be copied safely (broken frontmatter or "
                        f"not UTF-8). Fix: repair it in the source vault first."
                    ),
                )
            if (target.root / entry.path).exists() or target.known_entry(entry.path):
                raise HTTPException(
                    status_code=409,
                    detail=(
                        f"vault {body.target!r} already has a note at {entry.path!r}. "
                        f"Nothing was copied. Fix: move or rename one of the two first."
                    ),
                )
            if note.permalink and target.path_for_permalink(note.permalink) is not None:
                raise HTTPException(
                    status_code=409,
                    detail=(
                        f"vault {body.target!r} already has a note with the permalink "
                        f"{note.permalink!r}. Nothing was copied. Fix: rename one of the "
                        f"two first."
                    ),
                )
            plan.append((reference, note))

        promoted: list[PromotedNoteOut] = []
        for reference, note in plan:
            try:
                result = await target.write_note(
                    note.path,
                    body=note.body,
                    title=note.title,
                    frontmatter=dict(note.frontmatter),
                    permalink=note.permalink,
                    summary=f"promote {note.permalink or note.path} from vault {vault_key}",
                    must_create=True,
                )
            except VaultError as exc:
                raise HTTPException(
                    status_code=409,
                    detail=(
                        f"stopped at {note.path!r}: {exc} — {len(promoted)} note(s) before "
                        f"it were already copied into {body.target!r}."
                    ),
                ) from exc
            written = result.note
            promoted.append(
                PromotedNoteOut(
                    source=reference,
                    permalink=(written.permalink if written else None) or note.path,
                    path=written.path if written else note.path,
                )
            )
        return PromoteOut(source=vault_key, target=body.target, promoted=promoted)

    @router.post("/api/vaults/{vault_key}/close", response_model=CloseVaultOut)
    async def close_vault(vault_key: str, body: CloseVaultRequest) -> CloseVaultOut:
        """Close an ephemeral vault: unmount it and archive its files (issue #168).

        Only an ephemeral vault can be closed — a long-lived vault is never
        taken off a running hub. The vault's tools leave every profile, the
        curator stops curating it, its watcher and index are released, and
        its directory moves to the hub's archive. Nothing is deleted.
        """
        engine = await _get_engine(registry, vault_key)
        if body.confirm != vault_key:
            raise HTTPException(
                status_code=400,
                detail=(
                    f"confirmation does not match. Fix: send confirm={vault_key!r} to "
                    f"close this vault."
                ),
            )
        if not engine.info().ephemeral:
            raise HTTPException(
                status_code=409,
                detail=(
                    f"vault {vault_key!r} is not ephemeral, and only an ephemeral vault "
                    f"can be closed here. A long-lived vault stays until you remove it "
                    f"by hand."
                ),
            )
        mount = (
            next((v for v in dynamic_gateway.config.vaults if v.key == vault_key), None)
            if dynamic_gateway is not None
            else None
        )
        profile_paths: list[str] = []
        if dynamic_gateway is not None and mount is not None:
            profile_paths = await dynamic_gateway.remove_vault(vault_key)
        curated = curator is not None and vault_key in curator.runners
        if curator is not None:
            curator.remove_vault(vault_key)
        watcher = watchers.pop(vault_key, None) if watchers is not None else None
        if watcher is not None:
            await watcher.stop()
        index = indexes.pop(vault_key, None) if indexes is not None else None
        if index is not None:
            await index.close()
        try:
            archived = await registry.archive(vault_key)
        except OSError as exc:
            # Issue #609: the registry kept the vault; put back everything
            # released above so it works exactly as before the attempt.
            await _reattach(
                vault_key,
                mount,
                profile_paths,
                index=index is not None,
                watcher=watcher is not None,
                curated=curated,
            )
            raise HTTPException(
                status_code=500,
                detail=(
                    f"could not move vault {vault_key!r} into the archive: {exc}. Nothing "
                    f"was lost: the vault is still open and reachable, as before. Fix: "
                    f"check the free space and permissions of {registry.archive_dir}, then "
                    f"close it again."
                ),
            ) from exc
        return CloseVaultOut(key=vault_key, archived_to=str(archived))

    async def _reattach(
        vault_key: str,
        mount: VaultMountConfig | None,
        profile_paths: list[str],
        *,
        index: bool,
        watcher: bool,
        curated: bool,
    ) -> None:
        """Give a vault back the services :func:`close_vault` released, in the
        order :func:`create_vault` attaches them. Each step is logged and
        skipped on failure, so one broken service never keeps the others
        from coming back."""
        engine = await registry.get(vault_key)
        reopened: VaultIndex | None = None
        try:
            if index and indexes is not None:
                reopened = VaultIndex(engine)
                await reopened.open()
                reopened.start_findings_scan()
                indexes[vault_key] = reopened
            if watcher and watchers is not None:
                restarted = VaultWatcher(engine)
                await restarted.start()
                watchers[vault_key] = restarted
            if mount is not None and dynamic_gateway is not None:
                if curated and curator is not None:
                    await curator.add_vault(engine, mount)
                await dynamic_gateway.add_vault(
                    mount,
                    EngineVaultService(engine, reopened),
                    profile_paths=profile_paths or [DEFAULT_GATEWAY_PROFILE],
                )
        except Exception:
            logger.exception("could not fully restore vault %s after a failed close", vault_key)

    @router.get("/api/vaults", response_model=list[VaultOut])
    async def list_vaults() -> list[VaultOut]:
        out: list[VaultOut] = []
        for record in registry.records():
            engine = await registry.get(record.name)
            out.append(_vault_out(record.name, engine.info(), home=registry.home))
        return out

    @router.get("/api/vaults/recent-activity", response_model=list[RecentChangeOut])
    async def recent_activity(
        limit: int = Query(default=20, ge=1, le=100),
    ) -> list[RecentChangeOut]:
        """The most recently changed notes across every vault, newest first.

        Home's activity feed is live (the event stream), so a fresh page load
        started empty however much had just happened. This fills it on load
        with what the ``recent_activity`` memory tool already returns per
        vault; live events keep arriving on top.
        """
        changes: list[RecentChangeOut] = []
        for record in registry.records():
            engine = await registry.get(record.name)
            for summary in await EngineVaultService(engine).recent_activity(limit=limit):
                changes.append(
                    RecentChangeOut(
                        vault=record.name,
                        permalink=summary.permalink,
                        title=summary.title,
                        modified=summary.modified,
                    )
                )
        changes.sort(key=lambda change: change.modified, reverse=True)
        newest = changes[:limit]
        # Who saved it: the author of each note's last commit. Asked only for
        # the lines the feed shows, so a page load costs at most `limit`
        # history lookups.
        for change in newest:
            change.actor = await _last_author(await registry.get(change.vault), change.permalink)
        return newest

    @router.get("/api/vaults/{vault_key}/notes", response_model=list[NoteSummary])
    async def list_notes(vault_key: str, folder: str = "") -> list[NoteSummary]:
        engine = await _get_engine(registry, vault_key)
        return await EngineVaultService(engine).list_notes(folder=folder)

    @router.get("/api/vaults/{vault_key}/search", response_model=list[SearchHit])
    async def search_notes(vault_key: str, q: str = "", limit: int = 10) -> list[SearchHit]:
        engine = await _get_engine(registry, vault_key)
        if not q.strip():
            return []
        index = indexes.get(vault_key) if indexes is not None else None
        # The dashboard's REST shape stays a plain list of hits; the hits
        # themselves now carry their per-hit provenance (issue #294).
        response = await EngineVaultService(engine, index).search(q, limit=limit)
        return response.hits

    @router.get("/api/vaults/{vault_key}/index_status", response_model=IndexStatusOut)
    async def index_status(vault_key: str) -> IndexStatusOut:
        index = indexes.get(vault_key) if indexes is not None else None
        if index is None:
            raise HTTPException(
                status_code=404,
                detail=f"no index open for vault {vault_key!r}",
            )
        return IndexStatusOut.from_status(index.status())

    @router.get("/api/vaults/{vault_key}/review", response_model=ReviewQueueResult)
    async def list_review_queue(vault_key: str) -> ReviewQueueResult:
        engine = await _get_engine(registry, vault_key)
        return await EngineVaultService(engine).review_queue()

    @router.post(
        "/api/vaults/{vault_key}/review/{permalink:path}/decision",
        response_model=ReviewDecideResult,
    )
    async def decide_review(
        vault_key: str, permalink: str, body: ReviewDecisionRequest
    ) -> ReviewDecideResult:
        engine = await _get_engine(registry, vault_key)
        try:
            return await EngineVaultService(engine).review_decide(permalink, body.decision)
        except VaultServiceError as exc:
            raise HTTPException(status_code=400, detail=str(exc)) from exc

    @router.get(
        "/api/vaults/{vault_key}/notes/{permalink:path}/history",
        response_model=list[CommitOut],
    )
    async def note_history(vault_key: str, permalink: str, limit: int = 50) -> list[CommitOut]:
        engine = await _get_engine(registry, vault_key)
        try:
            entry = engine.resolve(permalink)
        except (NoteNotFoundError, AmbiguousReferenceError) as exc:
            raise HTTPException(status_code=404, detail=str(exc)) from exc
        commits = await engine.history(entry.path, limit=limit)
        return [CommitOut.from_commit(commit) for commit in commits]

    @router.get(
        "/api/vaults/{vault_key}/notes/{permalink:path}/graph",
        response_model=LocalGraphOut,
    )
    async def note_graph(vault_key: str, permalink: str) -> LocalGraphOut:
        engine = await _get_engine(registry, vault_key)
        return await _local_graph(engine, permalink)

    @router.get("/api/vaults/{vault_key}/notes/{permalink:path}", response_model=NoteRecord)
    async def read_note(vault_key: str, permalink: str) -> NoteRecord:
        engine = await _get_engine(registry, vault_key)
        try:
            return await EngineVaultService(engine).read(permalink)
        except VaultServiceError as exc:
            raise HTTPException(status_code=404, detail=str(exc)) from exc

    return router


async def _local_graph(engine: VaultEngine, permalink: str) -> LocalGraphOut:
    try:
        entry = engine.resolve(permalink)
        note = await engine.read_note(entry.path)
    except (NoteNotFoundError, AmbiguousReferenceError, InvalidPathError) as exc:
        raise HTTPException(status_code=404, detail=f"no note matching {permalink!r}") from exc

    outbound: list[GraphNodeOut] = []
    resolved: dict[str, ResolvedLinkOut] = {}
    seen: set[str] = {entry.path}
    for link in iter_links(note.body):
        target = link.target.strip()
        if not target or target in resolved:
            continue
        try:
            target_entry = engine.resolve(target)
        except (NoteNotFoundError, AmbiguousReferenceError):
            continue  # linked before it exists — not an edge yet
        if target_entry.path == entry.path:
            continue  # a note's link to itself leads nowhere
        target_note = await engine.read_note(target_entry.path)
        node_permalink = target_entry.permalink or target_entry.path
        # Two spellings of one note are one edge, and both are links.
        resolved[target] = ResolvedLinkOut(
            target=target, permalink=node_permalink, title=target_note.title
        )
        if target_entry.path in seen:
            continue
        seen.add(target_entry.path)
        outbound.append(GraphNodeOut(permalink=node_permalink, title=target_note.title))

    inbound: list[GraphNodeOut] = []
    seen_in: set[str] = {entry.path}
    for candidate in list(engine.catalog.values()):
        if candidate.path == entry.path:
            continue
        candidate_note = await engine.read_note(candidate.path)
        for link in iter_links(candidate_note.body):
            target = link.target.strip()
            if not target:
                continue
            try:
                target_entry = engine.resolve(target)
            except (NoteNotFoundError, AmbiguousReferenceError):
                continue
            if target_entry.path == entry.path and candidate.path not in seen_in:
                seen_in.add(candidate.path)
                inbound.append(
                    GraphNodeOut(
                        permalink=candidate.permalink or candidate.path,
                        title=candidate_note.title,
                    )
                )
                break

    return LocalGraphOut(outbound=outbound, inbound=inbound, resolved=list(resolved.values()))


__all__ = ["build_dashboard_router"]
