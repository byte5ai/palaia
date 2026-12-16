"""Applying a checked plan, journaling it, and undoing it (SPEC-702 step 4).

Plain code, no model: every operation goes through the vault engine and is
an attributed git commit carrying the run id (``Palaia-Session: <run>``).
Before an operation changes a note, the note's full text and path are
recorded; after it, its new path and checksum. That record
(:class:`~palaia_hub.consolidation.models.ChangeRecord`) is what undo works
from:

- **undo restores the pre-image** — content, frontmatter (aliases
  included) and path; permalinks never change in the first place;
- **undo never overwrites newer content**: every touched note must still be
  exactly as the change left it (or as an earlier step of the same undo
  restored it); otherwise nothing is changed and the refusal names the
  later change in the way.

A plan whose application fails half-way (a note changed under it) is rolled
back with the same undo, so a group is applied whole or not at all.
"""

from __future__ import annotations

import hashlib
import logging
from collections.abc import Awaitable, Callable, Mapping, Sequence
from datetime import UTC, datetime

from ..curator.apply import supersede_note
from ..vault import ENGINE, Attribution, Note, VaultEngine, VaultError
from ..vault import frontmatter as fm
from .models import (
    AppendOp,
    ChangeRecord,
    ConsolidationPlan,
    MergeOp,
    MoveOp,
    PlanOperation,
    ReplaceBodyOp,
    RetireOp,
    RetitleOp,
    TouchedNote,
)
from .ops import (
    appended_body,
    merged_body,
    moved_path,
    path_alias,
    retitled_aliases,
)
from .store import ConsolidationStore

logger = logging.getLogger("palaia_hub.consolidation.apply")

#: The agent name consolidation's commits and frontmatter carry.
AGENT = "palaia-consolidation"


class ApplyFailed(RuntimeError):
    """An operation failed; what the group had applied was rolled back."""


class UndoRefused(RuntimeError):
    """Undo would overwrite a later edit; nothing was changed."""


class GroupChanged(RuntimeError):
    """A note of the group changed after it was judged; it is judged again
    next run, and nothing of this plan is applied."""


def now_iso() -> str:
    return datetime.now(UTC).isoformat(timespec="microseconds").replace("+00:00", "Z")


def attribution(run_id: str) -> Attribution:
    return Attribution(agent=AGENT, session=run_id)


def checksum_of(text: str) -> str:
    return hashlib.sha256(text.encode("utf-8")).hexdigest()


class PlanApplier:
    """Applies checked plans to one memory and undoes them."""

    def __init__(
        self,
        engine: VaultEngine,
        store: ConsolidationStore,
        *,
        clock: Callable[[], str] = now_iso,
    ) -> None:
        self._engine = engine
        self._store = store
        self._clock = clock

    @property
    def vault(self) -> str:
        return self._engine.name

    # ------------------------------------------------------------------ apply

    async def apply(
        self,
        run_id: str,
        plan: ConsolidationPlan,
        *,
        expected: Mapping[str, str],
        first_index: int,
    ) -> list[ChangeRecord]:
        """Apply a resolved, checked ``plan`` (references are permalinks).

        ``expected`` is ``{permalink: checksum}`` of the group's notes as the
        model judged them and the checks saw them. Every note must still be
        exactly that before the first write, and every write states the
        checksum it expects — a note someone changed meanwhile is never
        overwritten with a plan made for its older text.

        Raises:
            GroupChanged: a note of the group changed since it was judged;
                nothing of the group stays applied.
            ApplyFailed: an operation failed; the group's earlier operations
                were undone again.
        """
        known = dict(expected)
        for permalink, checksum in known.items():
            try:
                note = await self._engine.read_note(permalink)
            except VaultError as exc:
                raise GroupChanged(f"{permalink!r} is gone: {exc}") from exc
            if note.checksum != checksum:
                raise GroupChanged(f"{permalink!r} changed since it was judged")
        applied: list[ChangeRecord] = []
        for offset, operation in enumerate(plan.operations):
            index = first_index + offset
            try:
                change = await self._apply_one(run_id, index, operation, known)
            except (VaultError, ValueError, GroupChanged) as exc:
                logger.warning(
                    "consolidation %s: %s failed on %s: %s", run_id, operation.op, self.vault, exc
                )
                started = self._store.change(run_id, index)
                rollback = [*([started] if started is not None else []), *reversed(applied)]
                if rollback:
                    try:
                        await self.undo(rollback)
                    except (UndoRefused, VaultError):
                        logger.exception("consolidation %s: rollback incomplete", run_id)
                if isinstance(exc, GroupChanged):
                    raise
                raise ApplyFailed(f"{operation.op} failed: {exc}") from exc
            applied.append(change)
        return applied

    async def _apply_one(
        self, run_id: str, index: int, op: PlanOperation, known: dict[str, str]
    ) -> ChangeRecord:
        who = attribution(run_id)
        written = _written(op)
        pre: dict[str, Note] = {}
        for permalink in written:
            if permalink not in known:
                raise ValueError(f"{permalink!r} is not a note of this group")
            note = await self._engine.read_note(permalink)
            if note.checksum != known[permalink]:
                raise GroupChanged(f"{permalink!r} changed while the group was applied")
            pre[permalink] = note
        # The journal first: every pre-image is stored before anything is
        # written, so a failure or a stop half-way is rolled back from it.
        change = ChangeRecord(
            run_id=run_id,
            index=index,
            op=op.op,
            targets=[ref for ref in _refs(op)],
            reason=op.reason.strip(),
            touched=[
                TouchedNote(
                    permalink=permalink,
                    path_before=note.path,
                    text_before=note.text,
                    path_after=note.path,
                    checksum_after=note.checksum,
                )
                for permalink, note in pre.items()
            ],
            created_at=self._clock(),
            pending=True,
        )
        self._store.add_change(self.vault, change)

        async def progress(permalink: str) -> Note:
            note = await self._engine.read_note(permalink)
            for item in change.touched:
                if item.permalink == permalink:
                    item.path_after = note.path
                    item.checksum_after = note.checksum
            self._store.update_change(self.vault, change)
            return note

        if isinstance(op, MergeOp):
            source, target = pre[op.source], pre[op.target]
            body = merged_body(target.body, source.body, source.title)
            if body != target.body:
                await self._engine.edit_note(
                    op.target,
                    body=body,
                    expected_checksum=target.checksum,
                    attribution=who,
                    summary=f"consolidation: merge {op.source} into {op.target}",
                )
                await progress(op.target)
            await self._retire(source, op.target, who, progress)
            summary = f"Merged “{source.title}” into “{target.title}”"
        elif isinstance(op, RetireOp):
            note = pre[op.target]
            await self._retire(note, op.replaced_by, who, progress)
            summary = f"Marked “{note.title}” superseded by {op.replaced_by}"
        elif isinstance(op, MoveOp):
            note = pre[op.target]
            new_path = moved_path(note.path, op.folder)
            if new_path != note.path:
                note = await self._add_alias(note, path_alias(note.path), who)
                await progress(op.target)
                await self._engine.move_note(
                    op.target, new_path, attribution=who, summary=f"consolidation: move {op.target}"
                )
                await progress(op.target)
            where = new_path.rsplit("/", 1)[0] if "/" in new_path else "the top folder"
            summary = f"Moved “{note.title}” to {where}"
        elif isinstance(op, RetitleOp):
            note = pre[op.target]
            await self._engine.edit_note(
                op.target,
                title=op.title.strip(),
                frontmatter={
                    "aliases": retitled_aliases(list(note.aliases), note.title, op.title.strip())
                    or None
                },
                expected_checksum=note.checksum,
                attribution=who,
                summary=f"consolidation: retitle {op.target}",
            )
            summary = f"Retitled “{note.title}” to “{op.title.strip()}”"
        elif isinstance(op, AppendOp):
            note = pre[op.target]
            await self._engine.edit_note(
                op.target,
                body=appended_body(note.body, op.text),
                expected_checksum=note.checksum,
                attribution=who,
                summary=f"consolidation: append to {op.target}",
            )
            summary = f"Added to “{note.title}”"
        elif isinstance(op, ReplaceBodyOp):
            note = pre[op.target]
            await self._engine.edit_note(
                op.target,
                body=op.body,
                expected_checksum=note.checksum,
                attribution=who,
                summary=f"consolidation: rewrite {op.target}",
            )
            summary = f"Rewrote “{note.title}”"
        else:  # pragma: no cover - the plan model admits nothing else
            raise ValueError(f"unknown operation {op!r}")

        for permalink in pre:
            await progress(permalink)
        change.touched = [
            item
            for item in change.touched
            if (item.path_after, item.checksum_after)
            != (item.path_before, checksum_of(item.text_before))
        ]
        change.summary = summary
        change.pending = False
        self._store.update_change(self.vault, change)
        for item in change.touched:
            known[item.permalink] = item.checksum_after
        return change

    async def recover(self, change: ChangeRecord) -> None:
        """Roll back an operation a stop interrupted (``change.pending``).

        Notes still as the journal last recorded them, or as their
        pre-image, are restored or left; a note whose last commit is this
        run's own (written before the journal caught up) is restored too.
        Anything else was edited since and is left alone.

        Raises:
            UndoRefused: a note was edited after the interruption.
        """
        fixed: list[TouchedNote] = []
        for item in change.touched:
            current = self._current(item.permalink)
            if current is None:
                raise UndoRefused(f"“{item.permalink}” is no longer in this memory.")
            if current == (item.path_before, checksum_of(item.text_before)):
                continue  # never reached
            if current != (item.path_after, item.checksum_after) and not (
                await self._last_commit_is(item.permalink, change.run_id)
            ):
                raise UndoRefused(
                    f"“{item.permalink}” was edited after {_change_name(change)} was "
                    "interrupted, so it is left as it is."
                )
            fixed.append(
                item.model_copy(update={"path_after": current[0], "checksum_after": current[1]})
            )
        repaired = change.model_copy(update={"touched": fixed, "pending": False})
        self._store.update_change(self.vault, repaired)
        if fixed:
            await self.undo([repaired])
        else:
            self._store.mark_undone(change.run_id, change.index, self._clock())

    async def _last_commit_is(self, permalink: str, run_id: str) -> bool:
        try:
            history = await self._engine.history(permalink, limit=1)
        except VaultError:
            return False
        if not history:
            return False
        # Trailer names come lowercased without their ``Palaia-`` prefix.
        return history[0].trailers.get("session") == run_id

    async def _add_alias(self, note: Note, alias: str, who: Attribution) -> Note:
        if alias.lower() in {a.lower() for a in note.aliases}:
            return note
        result = await self._engine.edit_note(
            note.permalink or note.path,
            frontmatter={"aliases": [*note.aliases, alias]},
            expected_checksum=note.checksum,
            attribution=who,
            summary=f"consolidation: keep the old path of {note.permalink} as an alias",
        )
        return result.note or await self._engine.read_note(note.permalink or note.path)

    async def _retire(
        self,
        note: Note,
        replacement: str,
        who: Attribution,
        progress: Callable[[str], Awaitable[Note]],
    ) -> None:
        # The curator's own deterministic supersede (SPEC-206 rule 4):
        # archive, alias the old path, link the replacement. Never a delete.
        permalink = note.permalink or note.path
        await supersede_note(
            self._engine,
            permalink,
            replacement,
            attribution=who,
            expected_checksum=note.checksum,
            on_step=lambda: progress(permalink),
        )

    # ------------------------------------------------------------------- undo

    async def undo(self, changes: Sequence[ChangeRecord]) -> None:
        """Undo ``changes``, newest first (the caller's order).

        Raises:
            UndoRefused: a touched note changed after the change it would
                restore; nothing was changed.
        """
        pending = [
            change.model_copy(update={"touched": _moved_on(change.touched)})
            for change in changes
            if change.undoable and not change.undone
        ]
        undo_set = {(change.run_id, change.index) for change in pending}
        expected: dict[str, tuple[str, str]] = {}
        for change in pending:
            for touched in change.touched:
                if touched.permalink in expected:
                    path, checksum = expected[touched.permalink]
                else:
                    current = self._current(touched.permalink)
                    if current is None:
                        raise UndoRefused(
                            f"“{touched.permalink}” is no longer in this memory, so "
                            f"{_change_name(change)} cannot be undone. Nothing was changed."
                        )
                    path, checksum = current
                if (path, checksum) != (touched.path_after, touched.checksum_after):
                    raise UndoRefused(self._blocker(change, touched.permalink, undo_set))
                expected[touched.permalink] = (
                    touched.path_before,
                    checksum_of(touched.text_before),
                )
        when = self._clock()
        written: dict[str, str] = {}
        for change in pending:
            for touched in change.touched:
                written[touched.permalink] = await self._restore(
                    touched, change, written.get(touched.permalink, touched.checksum_after)
                )
            self._store.mark_undone(change.run_id, change.index, when)

    # ``_restore`` writes with the checksum the journal recorded for the
    # note, never with one read just now: a note edited between the check
    # above and the write keeps that edit (the write fails instead).

    def _current(self, permalink: str) -> tuple[str, str] | None:
        path = self._engine.path_for_permalink(permalink)
        if path is None:
            return None
        entry = self._engine.catalog.get(path)
        return None if entry is None else (entry.path, entry.checksum)

    def _blocker(self, change: ChangeRecord, permalink: str, undo_set: set[tuple[str, int]]) -> str:
        later = [
            key
            for key in self._store.later_changes(
                self.vault, permalink, change.created_at, exclude=(change.run_id, change.index)
            )
            if key not in undo_set
        ]
        if later:
            run_id, index = later[-1]
            return (
                f"“{permalink}” was changed again later by change {index + 1} of consolidation "
                f"run {run_id}. Undo that change first. Nothing was changed."
            )
        return (
            f"“{permalink}” was edited after {_change_name(change)} (outside consolidation). "
            "Undoing it would overwrite that edit, so nothing was changed."
        )

    async def _restore(self, touched: TouchedNote, change: ChangeRecord, expected: str) -> str:
        current = await self._engine.read_note(touched.permalink)
        if current.checksum != expected:
            raise UndoRefused(self._blocker(change, touched.permalink, set()))
        summary = f"consolidation undo: run {change.run_id} change {change.index + 1}"
        if current.path != touched.path_before:
            await self._engine.move_note(
                touched.permalink, touched.path_before, attribution=ENGINE, summary=summary
            )
            current = await self._engine.read_note(touched.permalink)
            if current.checksum != expected:
                raise UndoRefused(self._blocker(change, touched.permalink, set()))
        parsed = fm.parse(touched.text_before)
        restored: dict[str, object] = dict(parsed.frontmatter)
        for key in current.frontmatter:
            if key not in restored:
                restored[key] = None
        title = restored.get("title")
        result = await self._engine.write_note(
            touched.path_before,
            body=parsed.body,
            title=str(title) if isinstance(title, str) and title else None,
            frontmatter=restored,
            expected_checksum=expected,
            attribution=ENGINE,
            summary=summary,
        )
        if result.note is not None:
            return result.note.checksum
        return (await self._engine.read_note(touched.permalink)).checksum


def _moved_on(touched: Sequence[TouchedNote]) -> list[TouchedNote]:
    """The notes a change did change (a stop can leave some untouched)."""
    return [
        item
        for item in touched
        if (item.path_after, item.checksum_after)
        != (item.path_before, checksum_of(item.text_before))
    ]


def _written(op: PlanOperation) -> list[str]:
    """The notes an operation writes (a retire's replacement is only named)."""
    if isinstance(op, MergeOp):
        return [op.source, op.target]
    return [op.target]


def _refs(op: PlanOperation) -> list[str]:
    refs = [getattr(op, name, None) for name in ("source", "target", "replaced_by")]
    return [ref for ref in refs if isinstance(ref, str)]


def _change_name(change: ChangeRecord) -> str:
    return f"change {change.index + 1} of consolidation run {change.run_id}"


__all__ = [
    "AGENT",
    "ApplyFailed",
    "GroupChanged",
    "PlanApplier",
    "UndoRefused",
    "attribution",
    "checksum_of",
    "now_iso",
]
