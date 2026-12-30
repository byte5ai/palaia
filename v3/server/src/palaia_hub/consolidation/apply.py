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
  restored it), except that its links may have followed a note palaia moved
  or renamed since (issue #1423); otherwise nothing is changed and the refusal names the
  later change in the way.

A plan whose application fails half-way (a note changed under it) is rolled
back with the same undo, so a group is applied whole or not at all.
"""

from __future__ import annotations

import hashlib
import logging
from collections.abc import Awaitable, Callable, Mapping, Sequence
from dataclasses import dataclass, replace
from datetime import UTC, datetime

from ..curator.apply import Written, supersede_note, written_by
from ..curator.apply import written as written_of
from ..i18n import Text
from ..vault import (
    ENGINE,
    Attribution,
    ChecksumConflictError,
    Note,
    UncommittedWriteError,
    VaultEngine,
    VaultError,
    WriteResult,
)
from ..vault.links import link_changes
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
from .store import ConsolidationStore, UndoStep
from .texts import TEXTS as _T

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
        expected: Mapping[str, tuple[str, str]],
        first_index: int,
    ) -> list[ChangeRecord]:
        """Apply a resolved, checked ``plan`` (references are permalinks).

        ``expected`` is ``{permalink: (path, checksum)}`` of the group's notes
        as the model judged them and the checks saw them. Every note must
        still be exactly that — same text *and* same place: a note moved
        since was checked at another path — before the first write, and
        every write states the checksum it expects. After each write, the
        next step expects what that write itself returned, never what a
        read afterwards finds (that could be someone's edit).

        The group's changes stay *pending* in the journal until the whole
        group is applied: a stop anywhere in between rolls back every step
        of the group at the next start, not only the one it interrupted.

        Raises:
            GroupChanged: a note of the group changed since it was judged;
                nothing of the group stays applied.
            ApplyFailed: an operation failed; the group's earlier operations
                were undone again.
        """
        known: dict[str, str] = {}
        for permalink, (path, checksum) in expected.items():
            try:
                note = await self._engine.read_note(permalink)
            except VaultError as exc:
                raise GroupChanged(f"{permalink!r} is gone: {exc}") from exc
            if note.checksum != checksum:
                raise GroupChanged(f"{permalink!r} changed since it was judged")
            if note.path != path:
                raise GroupChanged(f"{permalink!r} moved since it was judged")
            known[permalink] = checksum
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
                        # Left pending in the journal: the next start tries
                        # again (and raises a finding if it cannot).
                        logger.exception("consolidation %s: rollback incomplete", run_id)
                if isinstance(exc, GroupChanged):
                    raise
                raise ApplyFailed(f"{operation.op} failed: {exc}") from exc
            applied.append(change)
        # Issue #1176: the whole group is closed in one SQLite transaction;
        # a stop before it leaves every operation pending, so the next
        # start rolls back the group whole.
        for change in applied:
            change.pending = False
        self._store.update_changes(self.vault, applied)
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
                # An earlier move of this group updates the links in its notes.
                if not await self._only_links_since(permalink, known[permalink]):
                    raise GroupChanged(f"{permalink!r} changed while the group was applied")
                known[permalink] = note.checksum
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
        self._store.add_change(
            self.vault,
            change,
            links={
                permalink: await self._engine.links_by_path(note.text)
                for permalink, note in pre.items()
            },
        )

        def record(permalink: str, outcome: Written) -> None:
            for item in change.touched:
                if item.permalink == permalink:
                    item.path_after, item.checksum_after = outcome
            known[permalink] = outcome[1]
            self._store.update_change(self.vault, change)

        async def step(permalink: str, write: Awaitable[WriteResult]) -> Written:
            """One write; journaled from its own result — also when only
            its commit failed and the text is on disk all the same."""
            try:
                outcome = await written_of(write)
            except UncommittedWriteError as exc:
                partial = written_by(exc)
                if partial is not None:
                    record(permalink, partial)
                raise
            record(permalink, outcome)
            return outcome

        if isinstance(op, MergeOp):
            source, target = pre[op.source], pre[op.target]
            body = merged_body(target.body, source.body, source.title)
            if body != target.body:
                await step(
                    op.target,
                    self._engine.edit_note(
                        op.target,
                        body=body,
                        expected_checksum=known[op.target],
                        attribution=who,
                        summary=f"consolidation: merge {op.source} into {op.target}",
                    ),
                )
            await self._retire(source, op.target, who, record)
            summary = _T.later("did_merge", source=source.title, target=target.title)
        elif isinstance(op, RetireOp):
            note = pre[op.target]
            await self._retire(note, op.replaced_by, who, record)
            summary = _T.later("did_retire", note=note.title, by=op.replaced_by)
        elif isinstance(op, MoveOp):
            note = pre[op.target]
            new_path = moved_path(note.path, op.folder)
            if new_path != note.path:
                alias = path_alias(note.path)
                if alias.lower() not in {a.lower() for a in note.aliases}:
                    await step(
                        op.target,
                        self._engine.edit_note(
                            op.target,
                            frontmatter={"aliases": [*note.aliases, alias]},
                            expected_checksum=known[op.target],
                            attribution=who,
                            summary=(
                                f"consolidation: keep the old path of {op.target} as an alias"
                            ),
                        ),
                    )
                await self._move(op.target, new_path, who, known, step)
            where = new_path.rsplit("/", 1)[0] if "/" in new_path else _T.later("top_folder")
            summary = _T.later("did_move", note=note.title, folder=where)
        elif isinstance(op, RetitleOp):
            note = pre[op.target]
            await step(
                op.target,
                self._engine.edit_note(
                    op.target,
                    title=op.title.strip(),
                    frontmatter={
                        "aliases": retitled_aliases(
                            list(note.aliases), note.title, op.title.strip()
                        )
                        or None
                    },
                    expected_checksum=known[op.target],
                    attribution=who,
                    summary=f"consolidation: retitle {op.target}",
                ),
            )
            summary = _T.later("did_retitle", note=note.title, title=op.title.strip())
        elif isinstance(op, AppendOp):
            note = pre[op.target]
            await step(
                op.target,
                self._engine.edit_note(
                    op.target,
                    body=appended_body(note.body, op.text),
                    expected_checksum=known[op.target],
                    attribution=who,
                    summary=f"consolidation: append to {op.target}",
                ),
            )
            summary = _T.later("did_append", note=note.title)
        elif isinstance(op, ReplaceBodyOp):
            note = pre[op.target]
            await step(
                op.target,
                self._engine.edit_note(
                    op.target,
                    body=op.body,
                    expected_checksum=known[op.target],
                    attribution=who,
                    summary=f"consolidation: rewrite {op.target}",
                ),
            )
            summary = _T.later("did_rewrite", note=note.title)
        else:  # pragma: no cover - the plan model admits nothing else
            raise ValueError(f"unknown operation {op!r}")

        change.touched = [
            item
            for item in change.touched
            if (item.path_after, item.checksum_after)
            != (item.path_before, checksum_of(item.text_before))
        ]
        change.summary = summary.render("en")
        change.summary_text = summary.to_json()
        # Still pending: the group as a whole is done only when its last
        # operation is (see :meth:`apply`).
        self._store.update_change(self.vault, change)
        return change

    async def _move(
        self,
        permalink: str,
        new_path: str,
        who: Attribution,
        known: Mapping[str, str],
        step: Callable[[str, Awaitable[WriteResult]], Awaitable[Written]],
    ) -> None:
        # The note must still be exactly what the step before it wrote; the
        # engine checks that again under the lock of the move (issue #1175),
        # so an edit made in between is not moved and journaled as ours.
        current = await self._engine.read_note(permalink)
        if current.checksum != known[permalink]:
            raise GroupChanged(f"{permalink!r} changed while the group was applied")
        try:
            await step(
                permalink,
                self._engine.move_note(
                    permalink,
                    new_path,
                    expected_checksum=known[permalink],
                    expected_path=current.path,
                    attribution=who,
                    summary=f"consolidation: move {permalink}",
                ),
            )
        except ChecksumConflictError as exc:
            raise GroupChanged(f"{permalink!r} changed while the group was applied") from exc

    async def recover(self, change: ChangeRecord) -> None:
        """Roll back an operation a stop interrupted (``change.pending``).

        A note still as the journal last recorded it, or as its pre-image,
        is restored or left. A note the journal did not catch up with is
        restored only when it is byte for byte what this run's own last
        commit wrote for it (the step's own post-state) — an edit made
        while the hub was stopped, also one not committed yet, is never
        adopted and never overwritten. When the stop interrupted an undo of
        the change, its journaled steps say where that undo left each note
        (issue #1258): a note moved back but still with the change's text is
        finished from there, and one it was finished with is left alone.

        Raises:
            UndoRefused: a note was edited after the interruption.
        """
        fixed: list[TouchedNote] = []
        steps = self._store.undo_steps(change.run_id, change.index)
        for item in change.touched:
            step = steps.get(item.permalink)
            if step is not None and step.done:
                continue  # restored; an earlier change's undo may have gone on
            current = self._current(item.permalink)
            if current is None:
                raise UndoRefused(_T.later("gone", note=item.permalink))
            if await self._text_is_back(item, step, current):
                await self._bring_links(item, change, current[1])
                continue
            if current == (item.path_before, checksum_of(item.text_before)):
                continue  # never reached
            if (
                current != (item.path_after, item.checksum_after)
                and not _between_undo_writes(step, current)
                and not await self._own_post_state(item.permalink, change.run_id)
            ):
                if current[0] == item.path_after and await self._only_links_since(
                    item.permalink, item.checksum_after
                ):
                    fixed.append(item)  # the undo brings its links along
                    continue
                raise UndoRefused(
                    _T.later(
                        "edited_after_interruption",
                        note=item.permalink,
                        change=_change_name(change),
                    )
                )
            fixed.append(
                item.model_copy(update={"path_after": current[0], "checksum_after": current[1]})
            )
        # Still pending until the undo is closed (issue #1176): a second
        # stop during it is finished at the start after that.
        repaired = change.model_copy(update={"touched": fixed, "pending": True})
        self._store.update_change(self.vault, repaired)
        if fixed:
            await self.undo([repaired])
        else:
            self._store.mark_undone(change.run_id, change.index, self._clock())

    async def _only_links_since(
        self, permalink: str, checksum: str, *, version: str | None = None
    ) -> bool:
        """Whether the note is still the one of ``checksum``, but for links
        that followed the notes they lead to."""
        try:
            before = await self._engine.text_before_link_updates(
                permalink, checksum, version=version
            )
        except VaultError:
            return False
        return before is not None

    async def _own_post_state(self, permalink: str, run_id: str) -> bool:
        """The note is exactly what this run's last commit of it wrote."""
        try:
            history = await self._engine.history(permalink, limit=1)
        except VaultError:
            return False
        # Trailer names come lowercased without their ``Palaia-`` prefix.
        if not history or history[0].trailers.get("session") != run_id:
            return False
        try:
            return await self._engine.file_matches_commit(permalink, history[0].sha)
        except VaultError:
            return False

    async def _retire(
        self,
        note: Note,
        replacement: str,
        who: Attribution,
        record: Callable[[str, Written], None],
    ) -> None:
        # The curator's own deterministic supersede (SPEC-206 rule 4):
        # archive, alias the old path, link the replacement. Never a delete.
        permalink = note.permalink or note.path

        async def journal(outcome: Written) -> None:
            record(permalink, outcome)

        await supersede_note(
            self._engine,
            permalink,
            replacement,
            attribution=who,
            expected_checksum=note.checksum,
            on_step=journal,
        )

    # ------------------------------------------------------------------- undo

    async def undo(self, changes: Sequence[ChangeRecord]) -> None:
        """Undo ``changes``, newest first (the caller's order) — all of them
        or none.

        Every touched note is checked first; then each is restored to its
        pre-image text, byte for byte (frontmatter comments and formatting
        included), with the checksum the journal recorded. When a write
        fails half-way — a note edited between the check and its write —
        the notes this undo already restored are put back as they were, so
        a merge is never left half undone (its source active again while
        the target still carries it).

        The changes are marked pending in the journal before the first
        write and closed together after the last one (issue #1176): a stop
        in between is finished at the next start (:meth:`recover`), and a
        note an earlier, interrupted undo already restored to its pre-image
        counts as restored, so a retry does not fail on it. That holds only
        for a change still pending in the journal: a closed change needs
        every note exactly as it left it. The same goes for a note such an
        undo had moved back but not yet given its text: before the move the
        state between the two writes is journaled (issue #1258).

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
        restored: set[tuple[str, int, str]] = set()
        links_missing: dict[tuple[str, int, str], str] = {}
        for change in pending:
            steps = self._store.undo_steps(change.run_id, change.index) if change.pending else {}
            for touched in change.touched:
                step = steps.get(touched.permalink)
                if step is not None and step.done:
                    # An earlier attempt finished with this note; what it is
                    # now is for the older changes of this undo to check.
                    restored.add((change.run_id, change.index, touched.permalink))
                    continue
                if touched.permalink in expected:
                    path, checksum = expected[touched.permalink]
                else:
                    current = self._current(touched.permalink)
                    if current is None:
                        raise UndoRefused(
                            _T.later(
                                "gone_before_undo",
                                note=touched.permalink,
                                change=_change_name(change),
                            )
                        )
                    path, checksum = current
                before = (touched.path_before, checksum_of(touched.text_before))
                if await self._text_is_back(touched, step, (path, checksum)):
                    links_missing[(change.run_id, change.index, touched.permalink)] = checksum
                    expected[touched.permalink] = before
                    continue
                # Only a change the journal marks pending can have been
                # half undone already. A closed one at its pre-image was put
                # there by someone else (a person restoring that state from
                # the history): an undo would write its earlier steps over
                # it, so it needs the full after-state like any other.
                if (
                    change.pending
                    and (path, checksum) == before
                    and (path, checksum) != (touched.path_after, touched.checksum_after)
                ):
                    restored.add((change.run_id, change.index, touched.permalink))
                elif (path, checksum) != (
                    touched.path_after,
                    touched.checksum_after,
                ) and not (
                    _between_undo_writes(step, (path, checksum))
                    or path == touched.path_after
                    and await self._only_links_since(
                        touched.permalink, touched.checksum_after, version=checksum
                    )
                ):
                    raise UndoRefused(self._blocker(change, touched.permalink, undo_set))
                expected[touched.permalink] = before
        if not pending:
            return
        self._store.set_pending({key: True for key in undo_set})
        when = self._clock()
        written: dict[str, str] = {}
        done: list[_Restored] = []
        try:
            for change in pending:
                for touched in change.touched:
                    key = (change.run_id, change.index, touched.permalink)
                    if key in links_missing:
                        written[touched.permalink] = await self._bring_links(
                            touched, change, links_missing[key]
                        )
                        continue
                    if key in restored:
                        written[touched.permalink] = checksum_of(touched.text_before)
                        continue
                    written[touched.permalink] = await self._restore(
                        touched,
                        change,
                        written.get(touched.permalink, touched.checksum_after),
                        done,
                    )
        except (UndoRefused, VaultError):
            if await self._put_back(done):
                # Every note is as before this undo: the changes stand as
                # they did (a group still being applied stays pending).
                self._store.set_pending({(c.run_id, c.index): c.pending for c in pending})
            raise
        self._store.mark_all_undone(sorted(undo_set), when)

    # ``_restore`` writes with the checksum the journal recorded for the
    # note, never with one read just now: a note edited between the check
    # above and the write keeps that edit (the write fails instead).

    def _current(self, permalink: str) -> tuple[str, str] | None:
        path = self._engine.path_for_permalink(permalink)
        if path is None:
            return None
        entry = self._engine.catalog.get(path)
        return None if entry is None else (entry.path, entry.checksum)

    def _blocker(
        self, change: ChangeRecord, permalink: str, undo_set: set[tuple[str, int]]
    ) -> Text:
        later = [
            key
            for key in self._store.later_changes(
                self.vault, permalink, change.created_at, exclude=(change.run_id, change.index)
            )
            if key not in undo_set
        ]
        if later:
            run_id, index = later[-1]
            return _T.later("changed_again", note=permalink, number=index + 1, run=run_id)
        return _T.later("edited_outside", note=permalink, change=_change_name(change))

    async def _restore(
        self,
        touched: TouchedNote,
        change: ChangeRecord,
        expected: str,
        done: list[_Restored],
    ) -> str:
        """Restore one note; returns its new checksum. ``done`` learns about
        the note before its first write, so a failure can put it back."""
        current = await self._engine.read_note(touched.permalink)
        if current.checksum != expected:
            if not await self._only_links_since(touched.permalink, expected):
                raise UndoRefused(self._blocker(change, touched.permalink, set()))
            expected = current.checksum
        links: dict[str, str] = {}
        if (
            expected != touched.checksum_after
            and self._store.links_before(change.run_id, change.index, touched.permalink) is None
        ):
            # Its links followed notes that were moved since: the text put
            # back has the links of before, which would lead nowhere.
            left = await self._engine.text_before_link_updates(
                touched.permalink, touched.checksum_after
            )
            links = (link_changes(left, current.text) if left is not None else None) or {}
        step = UndoStep(path=touched.path_before, checksum=expected, done=False)
        undone = _Restored(
            touched.permalink,
            current.path,
            current.text,
            expected,
            change=(change.run_id, change.index),
            step=step,
        )
        done.append(undone)
        # Before the first write: a stop between the two writes is finished
        # from this record (:meth:`recover`).
        self._store.note_undo_step(change.run_id, change.index, touched.permalink, step)
        summary = f"consolidation undo: run {change.run_id} change {change.index + 1}"
        try:
            if current.path != touched.path_before:
                moved = await self._engine.move_note(
                    touched.permalink,
                    touched.path_before,
                    expected_checksum=expected,
                    expected_path=current.path,
                    attribution=ENGINE,
                    summary=summary,
                )
                if moved.note is not None and moved.note.checksum != expected:
                    # A link to itself by its path went along.
                    expected = undone.checksum = moved.note.checksum
                    step = replace(step, checksum=expected)
                    undone.step = step
                    self._store.note_undo_step(change.run_id, change.index, touched.permalink, step)
            # The pre-image as it was, byte for byte: parsing and rendering
            # it again would lose the frontmatter's comments and formatting.
            result = await self._engine.restore_text(
                touched.permalink,
                touched.text_before,
                expected_checksum=expected,
                attribution=ENGINE,
                summary=summary,
            )
        except ChecksumConflictError as exc:
            raise UndoRefused(self._blocker(change, touched.permalink, set())) from exc
        if result.note is not None:
            undone.checksum = result.note.checksum
        else:  # pragma: no cover - a restore always returns its note
            undone.checksum = (await self._engine.read_note(touched.permalink)).checksum
        undone.checksum = await self._bring_links(touched, change, undone.checksum, links)
        return undone.checksum

    async def _text_is_back(
        self, touched: TouchedNote, step: UndoStep | None, current: tuple[str, str]
    ) -> bool:
        """Whether an undo was stopped after it put the note's text back, but
        before its links were known to lead to where their notes are."""
        if step is None or step.done or current[0] != touched.path_before:
            return False
        before = checksum_of(touched.text_before)
        return current[1] == before or await self._only_links_since(
            touched.permalink, before, version=current[1]
        )

    async def _bring_links(
        self,
        touched: TouchedNote,
        change: ChangeRecord,
        checksum: str,
        followed: Mapping[str, str] | None = None,
    ) -> str:
        """Point the links of a text just put back to where their notes are
        now, which finishes the undo of this note. Returns its checksum.

        A commit of its own, so that the text put back stays the one the
        journal knows, with only its links updated since. ``followed`` are
        the links known from the note's history, for a change an earlier
        palaia journaled.
        """
        before = self._store.links_before(change.run_id, change.index, touched.permalink)
        links = self._engine.path_targets(before) if before is not None else followed
        if links:
            try:
                result = await self._engine.follow_links(
                    touched.permalink,
                    links,
                    expected_checksum=checksum,
                    attribution=ENGINE,
                    summary=(f"consolidation undo: run {change.run_id} change {change.index + 1}"),
                )
            except ChecksumConflictError as exc:
                raise UndoRefused(self._blocker(change, touched.permalink, set())) from exc
            if result.note is not None:
                checksum = result.note.checksum
        self._store.note_undo_step(
            change.run_id,
            change.index,
            touched.permalink,
            UndoStep(path=touched.path_before, checksum=checksum, done=True),
        )
        return checksum

    async def _put_back(self, done: Sequence[_Restored]) -> bool:
        """Return notes this undo restored to what they were before it;
        ``False`` if one could not be (the undo stays pending, issue #1176)."""
        whole = True
        for item in reversed(done):
            try:
                current = await self._engine.read_note(item.permalink)
                if current.checksum != item.checksum and not await self._only_links_since(
                    item.permalink, item.checksum
                ):
                    logger.warning(
                        "consolidation undo: %s changed again; not put back", item.permalink
                    )
                    whole = False
                    continue
                self._store.note_undo_step(*item.change, item.permalink, item.step)
                checksum = current.checksum
                if current.text != item.text_before_undo:
                    result = await self._engine.restore_text(
                        item.permalink,
                        item.text_before_undo,
                        expected_checksum=checksum,
                        attribution=ENGINE,
                        summary=f"consolidation undo stopped: {item.permalink} put back",
                    )
                    if result.note is not None:
                        checksum = result.note.checksum
                if current.path != item.path_before_undo:
                    await self._engine.move_note(
                        item.permalink,
                        item.path_before_undo,
                        expected_checksum=checksum,
                        attribution=ENGINE,
                        summary=f"consolidation undo stopped: {item.permalink} put back",
                    )
            except VaultError:
                logger.exception("consolidation undo: could not put %s back", item.permalink)
                whole = False
        return whole


@dataclass(slots=True)
class _Restored:
    """One note an undo restored, and what it was just before."""

    permalink: str
    path_before_undo: str
    text_before_undo: str
    #: Its checksum now (the restored text's once written).
    checksum: str
    #: The change undone (run id, index), and the note's journaled step.
    change: tuple[str, int]
    step: UndoStep


def _between_undo_writes(step: UndoStep | None, current: tuple[str, str]) -> bool:
    """Whether a note is as an interrupted undo left it between its move
    back and its text: exactly the path and checksum journaled for that."""
    return step is not None and not step.done and current == (step.path, step.checksum)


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


def _change_name(change: ChangeRecord) -> Text:
    return _T.later("change_name", number=change.index + 1, run=change.run_id)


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
