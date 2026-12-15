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
from collections.abc import Callable, Sequence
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
        resolve: Callable[[str], str],
        *,
        first_index: int,
    ) -> list[ChangeRecord]:
        """Apply ``plan``; ``resolve`` maps a plan reference to a permalink.

        Raises:
            ApplyFailed: an operation failed; the group's earlier operations
                were undone again.
        """
        applied: list[ChangeRecord] = []
        for offset, operation in enumerate(plan.operations):
            try:
                change = await self._apply_one(run_id, first_index + offset, operation, resolve)
            except (VaultError, ValueError) as exc:
                logger.warning(
                    "consolidation %s: %s failed on %s: %s", run_id, operation.op, self.vault, exc
                )
                if applied:
                    try:
                        await self.undo(list(reversed(applied)))
                    except (UndoRefused, VaultError):
                        logger.exception("consolidation %s: rollback incomplete", run_id)
                raise ApplyFailed(f"{operation.op} failed: {exc}") from exc
            self._store.add_change(self.vault, change)
            applied.append(change)
        return applied

    async def _apply_one(
        self, run_id: str, index: int, op: PlanOperation, resolve: Callable[[str], str]
    ) -> ChangeRecord:
        who = attribution(run_id)
        pre: dict[str, Note] = {}

        async def read(permalink: str) -> Note:
            note = await self._engine.read_note(permalink)
            pre.setdefault(permalink, note)
            return note

        targets: list[str]
        summary: str
        if isinstance(op, MergeOp):
            source_ref, target_ref = resolve(op.source), resolve(op.target)
            targets = [source_ref, target_ref]
            source = await read(source_ref)
            target = await read(target_ref)
            body = merged_body(target.body, source.body, source.title)
            if body != target.body:
                await self._engine.edit_note(
                    target_ref,
                    body=body,
                    expected_checksum=target.checksum,
                    attribution=who,
                    summary=f"consolidation: merge {source_ref} into {target_ref}",
                )
            await self._retire(source_ref, target_ref, who)
            summary = f"Merged “{source.title}” into “{target.title}”"
        elif isinstance(op, RetireOp):
            target_ref, replacement = resolve(op.target), resolve(op.replaced_by)
            targets = [target_ref]
            note = await read(target_ref)
            await self._retire(target_ref, replacement, who)
            summary = f"Marked “{note.title}” superseded by {replacement}"
        elif isinstance(op, MoveOp):
            target_ref = resolve(op.target)
            targets = [target_ref]
            note = await read(target_ref)
            new_path = moved_path(note.path, op.folder)
            if new_path != note.path:
                await self._add_alias(note, path_alias(note.path), who)
                await self._engine.move_note(
                    target_ref,
                    new_path,
                    attribution=who,
                    summary=f"consolidation: move {target_ref}",
                )
            where = new_path.rsplit("/", 1)[0] if "/" in new_path else "the top folder"
            summary = f"Moved “{note.title}” to {where}"
        elif isinstance(op, RetitleOp):
            target_ref = resolve(op.target)
            targets = [target_ref]
            note = await read(target_ref)
            await self._engine.edit_note(
                target_ref,
                title=op.title.strip(),
                frontmatter={
                    "aliases": retitled_aliases(list(note.aliases), note.title, op.title.strip())
                    or None
                },
                expected_checksum=note.checksum,
                attribution=who,
                summary=f"consolidation: retitle {target_ref}",
            )
            summary = f"Retitled “{note.title}” to “{op.title.strip()}”"
        elif isinstance(op, AppendOp):
            target_ref = resolve(op.target)
            targets = [target_ref]
            note = await read(target_ref)
            await self._engine.edit_note(
                target_ref,
                body=appended_body(note.body, op.text),
                expected_checksum=note.checksum,
                attribution=who,
                summary=f"consolidation: append to {target_ref}",
            )
            summary = f"Added to “{note.title}”"
        elif isinstance(op, ReplaceBodyOp):
            target_ref = resolve(op.target)
            targets = [target_ref]
            note = await read(target_ref)
            await self._engine.edit_note(
                target_ref,
                body=op.body,
                expected_checksum=note.checksum,
                attribution=who,
                summary=f"consolidation: rewrite {target_ref}",
            )
            summary = f"Rewrote “{note.title}”"
        else:  # pragma: no cover - the plan model admits nothing else
            raise ValueError(f"unknown operation {op!r}")

        touched: list[TouchedNote] = []
        for permalink, before in pre.items():
            after = await self._engine.read_note(permalink)
            if after.checksum == before.checksum and after.path == before.path:
                continue
            touched.append(
                TouchedNote(
                    permalink=permalink,
                    path_before=before.path,
                    text_before=before.text,
                    path_after=after.path,
                    checksum_after=after.checksum,
                )
            )
        return ChangeRecord(
            run_id=run_id,
            index=index,
            op=op.op,
            targets=targets,
            reason=op.reason.strip(),
            summary=summary,
            touched=touched,
            created_at=self._clock(),
        )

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

    async def _retire(self, permalink: str, replacement: str, who: Attribution) -> None:
        # The curator's own deterministic supersede (SPEC-206 rule 4):
        # archive, alias the old path, link the replacement. Never a delete.
        await supersede_note(self._engine, permalink, replacement, attribution=who)

    # ------------------------------------------------------------------- undo

    async def undo(self, changes: Sequence[ChangeRecord]) -> None:
        """Undo ``changes``, newest first (the caller's order).

        Raises:
            UndoRefused: a touched note changed after the change it would
                restore; nothing was changed.
        """
        pending = [change for change in changes if change.undoable and not change.undone]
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
        for change in pending:
            for touched in change.touched:
                await self._restore(touched, change)
            self._store.mark_undone(change.run_id, change.index, when)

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

    async def _restore(self, touched: TouchedNote, change: ChangeRecord) -> None:
        current = await self._engine.read_note(touched.permalink)
        summary = f"consolidation undo: run {change.run_id} change {change.index + 1}"
        if current.path != touched.path_before:
            await self._engine.move_note(
                touched.permalink, touched.path_before, attribution=ENGINE, summary=summary
            )
            current = await self._engine.read_note(touched.permalink)
        parsed = fm.parse(touched.text_before)
        restored: dict[str, object] = dict(parsed.frontmatter)
        for key in current.frontmatter:
            if key not in restored:
                restored[key] = None
        title = restored.get("title")
        await self._engine.write_note(
            touched.path_before,
            body=parsed.body,
            title=str(title) if isinstance(title, str) and title else None,
            frontmatter=restored,
            expected_checksum=current.checksum,
            attribution=ENGINE,
            summary=summary,
        )


def _change_name(change: ChangeRecord) -> str:
    return f"change {change.index + 1} of consolidation run {change.run_id}"


__all__ = [
    "AGENT",
    "ApplyFailed",
    "PlanApplier",
    "UndoRefused",
    "attribution",
    "checksum_of",
    "now_iso",
]
