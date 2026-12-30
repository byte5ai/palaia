"""Deterministic apply: approved proposals, executed by plain code (rule 4).

**No model is in this path.** A human flips a ``review/`` proposal's
``status`` to ``approved`` (in Obsidian, in the dashboard, or in the future
review-queue app — all three edit the same frontmatter field, format spec
§8), and this module executes the typed plan the proposal carries:

- the plan is a fenced ```json block (info string ``json plan``; a lone
  ```json block in the proposal is accepted too) parsed into
  :class:`~palaia_hub.curator.models.Plan`;
- every note the plan touches gets its **pre-image appended to the
  proposal** before anything is written, so the state before the change is
  recorded in the vault itself, not only in git;
- operations run in order through the vault engine — every one of them an
  attributed git commit, like any other engine write;
- **every exit path stamps a terminal status**: ``applied`` when the whole
  plan ran, ``apply-failed`` when an operation failed (with the reason
  appended to the proposal), ``manual`` when there is no machine-executable
  plan to run at all.

A proposal is never left in ``approved`` by a run that touched it: that is
what would make an apply pass silently repeat itself forever.
"""

from __future__ import annotations

import json
import logging
import re
from collections.abc import Awaitable, Callable, Mapping, Sequence
from datetime import UTC, datetime
from typing import Any

from pydantic import ValidationError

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
from .audit import CuratorAudit
from .models import (
    AppendOp,
    ApplyReport,
    MergeOp,
    MoveOp,
    Plan,
    PlanOperation,
    ProposalResult,
    ProposalStatus,
    ReplaceBodyOp,
    RetireOp,
    RetitleOp,
    SupersedeOp,
)

logger = logging.getLogger("palaia_hub.curator.apply")

#: The status a human sets to queue a proposal for this pass (format spec §8).
APPROVED_STATUS = "approved"

#: Appended to a proposal when its apply run fails — additive, like every
#: other failure record in the vault.
APPLY_FAILED_PREFIX = "- [apply-failed] "

_PLAN_FENCE_RE = re.compile(
    r"^```[ \t]*json[ \t]*(?P<label>[A-Za-z0-9_-]*)[ \t]*\n(?P<body>.*?)^```",
    re.DOTALL | re.MULTILINE,
)


class PlanError(ValueError):
    """The proposal carries a plan block, but not one that can be executed."""


def _now_iso() -> str:
    return datetime.now(UTC).replace(microsecond=0).isoformat().replace("+00:00", "Z")


def parse_plan(body: str) -> Plan | None:
    """The proposal's typed plan, or ``None`` when it carries none.

    Raises:
        PlanError: a plan block is present but is not valid JSON, or names an
            operation this apply pass does not implement. That is a
            ``manual`` outcome, never a silent skip — the human who wrote
            the plan needs to hear about it.
    """
    blocks = [
        (match.group("label"), match.group("body")) for match in _PLAN_FENCE_RE.finditer(body or "")
    ]
    labelled = [text for label, text in blocks if label == "plan"]
    candidates = labelled or [text for label, text in blocks if not label]
    if not candidates:
        return None
    if len(candidates) > 1:
        raise PlanError(
            f"the proposal carries {len(candidates)} plan blocks; exactly one is "
            "executable. Fix: keep one ```json plan block."
        )
    try:
        payload = json.loads(candidates[0])
    except json.JSONDecodeError as exc:
        raise PlanError(f"the plan block is not valid JSON ({exc})") from exc
    if not isinstance(payload, dict):
        raise PlanError("the plan block must be a JSON object with an 'operations' list")
    try:
        return Plan.model_validate(payload)
    except ValidationError as exc:
        raise PlanError(
            f"the plan's operations are not valid ({exc.error_count()} problem(s))"
        ) from exc


def render_pre_images(notes: Mapping[str, Note]) -> str:
    """The pre-image section appended to a proposal before it is applied."""
    lines = [f"## Pre-images ({_now_iso()})", ""]
    for reference, note in notes.items():
        lines.append(f"### `{reference}` — {note.path}")
        lines.append("")
        lines.append("````markdown")
        lines.append(note.text.rstrip("\n"))
        lines.append("````")
        lines.append("")
    return "\n".join(lines)


#: Where superseded notes go (SPEC-702: retiring never deletes).
ARCHIVE_PREFIX = "archive/"


def _path_alias(path: str) -> str:
    return path[:-3] if path.endswith(".md") else path


def _with_alias(note: Note, alias: str, *, drop: str = "") -> dict[str, Any]:
    """``note``'s aliases plus ``alias`` (minus ``drop``), as a frontmatter edit."""
    aliases = [a for a in note.aliases if not drop or a.lower() != drop.lower()]
    if (
        alias
        and alias.lower() != drop.lower()
        and alias.lower() not in {a.lower() for a in aliases}
    ):
        aliases.append(alias)
    return {"aliases": aliases or None}


#: ``(path, checksum)`` a write left the note at — from the write's own
#: result, never from reading the note again (a read could return an edit
#: someone made right after the write).
Written = tuple[str, str]


async def written(write: Awaitable[WriteResult]) -> Written:
    """Run one engine write and return what it wrote.

    A write whose commit failed is on disk all the same
    (:class:`~palaia_hub.vault.UncommittedWriteError`); what it wrote is
    taken from its change event and travels on the exception as
    ``written`` (see :func:`written_by`), so a journal still records it.
    """
    try:
        result = await write
    except UncommittedWriteError as exc:
        outcome = _event_outcome(exc.events)
        if outcome is not None:
            exc.written = outcome  # type: ignore[attr-defined]
        raise
    if result.note is None:  # pragma: no cover - every note write returns its note
        raise VaultError("the write returned no note")
    return result.note.path, result.note.checksum


def written_by(exc: BaseException) -> Written | None:
    """What a failed write still wrote (its commit failed), else ``None``."""
    outcome = getattr(exc, "written", None)
    return outcome if isinstance(outcome, tuple) else None


def _event_outcome(events: Sequence[object]) -> Written | None:
    for event in reversed(events):
        path = getattr(event, "path", "")
        checksum = getattr(event, "checksum", "")
        if path and checksum:
            return str(path), str(checksum)
    return None


async def supersede_note(
    engine: VaultEngine,
    reference: str,
    replacement: str,
    *,
    attribution: Attribution = ENGINE,
    expected_checksum: str | None = None,
    on_step: Callable[[Written], Awaitable[object]] | None = None,
) -> Written:
    """Archive ``reference`` as superseded by ``replacement`` (never a delete).

    The note keeps its permalink and content, moves to ``archive/`` with its
    old path as an alias, and gets ``status: superseded``,
    ``superseded_by`` and a ``- superseded_by [[replacement]]`` line — so a
    link to it still resolves, and leads on to what replaced it.

    ``expected_checksum`` (when given) is the text the caller decided on:
    a note changed since is not superseded (:class:`ChecksumConflictError`).
    ``on_step`` gets each write's own outcome (path and checksum) as soon
    as it is on disk — also when its commit failed — so a caller can
    journal progress. Returns the last write's outcome.
    """
    note = await engine.read_note(reference)
    if expected_checksum is not None and note.checksum != expected_checksum:
        raise ChecksumConflictError(
            f"{reference!r} changed since it was checked; it is not superseded."
        )
    line = f"- superseded_by [[{replacement}]]"
    body = note.body if line in note.body.splitlines() else f"{note.body.rstrip()}\n\n{line}\n"
    frontmatter: dict[str, Any] = {
        "status": "superseded",
        "superseded_by": replacement,
        **_with_alias(note, _path_alias(note.path)),
    }
    outcome = await _step(
        engine.edit_note(
            reference,
            body=body,
            frontmatter=frontmatter,
            expected_checksum=note.checksum,
            attribution=attribution,
            summary=f"supersede {note.permalink or note.path} by {replacement}",
        ),
        on_step,
    )
    if not note.path.startswith(ARCHIVE_PREFIX):
        # Issue #1175: only the text the edit above wrote is archived; an
        # edit someone made in between keeps its place.
        edited_path, edited_checksum = outcome
        outcome = await _step(
            engine.move_note(
                reference,
                f"{ARCHIVE_PREFIX}{note.path}",
                expected_checksum=edited_checksum,
                expected_path=edited_path,
                attribution=attribution,
                summary=f"archive {note.permalink or note.path}",
            ),
            on_step,
        )
    return outcome


async def _step(
    write: Awaitable[WriteResult], on_step: Callable[[Written], Awaitable[object]] | None
) -> Written:
    try:
        outcome = await written(write)
    except UncommittedWriteError as exc:
        partial = written_by(exc)
        if partial is not None and on_step is not None:
            await on_step(partial)
        raise
    if on_step is not None:
        await on_step(outcome)
    return outcome


class ProposalApplier:
    """Applies a vault's approved proposals, one deterministic pass."""

    def __init__(self, engine: VaultEngine, *, audit: CuratorAudit | None = None) -> None:
        self._engine = engine
        self._audit = audit or CuratorAudit()
        #: ``{reference: checksum}`` the current proposal may still write
        #: over (its ``expected``, then what its own steps wrote).
        self._known: dict[str, str] = {}

    async def approved_proposals(self) -> list[Note]:
        """``review/`` notes with ``type: proposal`` and ``status: approved``."""
        await self._engine.refresh()
        found: list[Note] = []
        for entry in sorted(self._engine.catalog.values(), key=lambda e: e.path):
            if not entry.path.startswith("review/"):
                continue
            try:
                note = await self._engine.read_note(entry.path)
            except VaultError:  # pragma: no cover - unreadable note, skip it
                logger.warning("curator apply: could not read %s", entry.path)
                continue
            frontmatter = note.frontmatter
            if str(frontmatter.get("type", "note")) != "proposal":
                continue
            if str(frontmatter.get("status") or "") != APPROVED_STATUS:
                continue
            found.append(note)
        return found

    async def run_once(self) -> ApplyReport:
        proposals = await self.approved_proposals()
        report = ApplyReport(vault=self._engine.name, approved=len(proposals))
        for proposal in proposals:
            result = await self.apply(proposal)
            report.results.append(result)
            await self._audit.proposal(result)
        await self._audit.apply_pass(report)
        return report

    async def apply(self, proposal: Note) -> ProposalResult:
        """Apply one proposal; always leaves it in a terminal status."""
        permalink = proposal.permalink or proposal.path
        try:
            plan = parse_plan(proposal.body)
        except PlanError as exc:
            return await self._finish(proposal, "manual", reason=str(exc))
        if plan is None or not plan.operations:
            return await self._finish(
                proposal,
                "manual",
                reason=(
                    "no executable plan block — this proposal has to be applied by "
                    "hand, then marked applied"
                ),
            )

        self._known = {}
        for reference, checksum in plan.expected.items():
            try:
                current = await self._engine.read_note(reference)
            except VaultError:
                current = None
            moved = reference in plan.expected_paths and (
                current is None or current.path != plan.expected_paths[reference]
            )
            if current is None or current.checksum != checksum or moved:
                return await self._finish(
                    proposal,
                    "apply-failed",
                    reason=(
                        f"{reference} changed after this proposal was made, so nothing was "
                        "applied: the proposal was written for its older text"
                    ),
                    operations=len(plan.operations),
                )
            self._known[current.permalink or reference] = checksum
            self._known[reference] = checksum
        try:
            await self._append_pre_images(proposal, plan)
        except VaultError as exc:
            return await self._finish(
                proposal,
                "apply-failed",
                reason=f"could not record pre-images, so nothing was applied ({exc})",
                operations=len(plan.operations),
            )

        applied = 0
        for operation in plan.operations:
            try:
                self._remember(await self._execute(operation))
            except (VaultError, ValueError) as exc:
                logger.warning("curator apply: %s failed on %s: %s", permalink, operation.op, exc)
                return await self._finish(
                    proposal,
                    "apply-failed",
                    reason=(
                        f"operation {applied + 1} of {len(plan.operations)} "
                        f"({operation.op}) failed: {exc}"
                    ),
                    operations=len(plan.operations),
                    applied=applied,
                )
            applied += 1
        return await self._finish(
            proposal, "applied", operations=len(plan.operations), applied=applied
        )

    # ------------------------------------------------------------- internals

    async def _append_pre_images(self, proposal: Note, plan: Plan) -> None:
        pre_images: dict[str, Note] = {}
        for reference in plan.targets():
            try:
                pre_images[reference] = await self._engine.read_note(reference)
            except VaultError:
                # A plan may legitimately name a note that does not exist yet
                # (an op that creates one); there is no pre-image to record.
                continue
        if not pre_images:
            return
        current = await self._engine.read_note(proposal.path)
        body = f"{current.body.rstrip(chr(10))}\n\n{render_pre_images(pre_images)}"
        await self._engine.edit_note(proposal.path, body=body, expected_checksum=current.checksum)

    async def _execute(self, operation: PlanOperation) -> dict[str, Written]:
        """Run one operation; returns ``{permalink: what it wrote}`` from the
        writes' own results."""
        wrote: dict[str, Written] = {}

        async def write(reference: str, call: Awaitable[WriteResult]) -> None:
            wrote[self._permalink(reference)] = await written(call)

        if isinstance(operation, AppendOp):
            await self._append(operation.target, operation.text, write)
        elif isinstance(operation, ReplaceBodyOp):
            note = await self._read(operation.target)
            await write(
                operation.target,
                self._engine.edit_note(
                    operation.target, body=operation.body, expected_checksum=note.checksum
                ),
            )
        elif isinstance(operation, RetitleOp):
            note = await self._read(operation.target)
            await write(
                operation.target,
                self._engine.edit_note(
                    operation.target,
                    title=operation.title,
                    frontmatter=_with_alias(note, note.title, drop=operation.title),
                    expected_checksum=note.checksum,
                ),
            )
        elif isinstance(operation, MoveOp):
            note = await self._read(operation.target)
            filename = note.path.rsplit("/", 1)[-1]
            folder = operation.folder.strip("/")
            new_path = f"{folder}/{filename}" if folder else filename
            expected = (note.path, note.checksum)
            if new_path != note.path:
                await write(
                    operation.target,
                    self._engine.edit_note(
                        operation.target,
                        frontmatter=_with_alias(note, _path_alias(note.path)),
                        expected_checksum=note.checksum,
                    ),
                )
                expected = wrote[self._permalink(operation.target)]
            # Issue #1175: what was read or written just now, checked under
            # the lock of the move.
            await write(
                operation.target,
                self._engine.move_note(
                    operation.target,
                    new_path,
                    expected_checksum=expected[1],
                    expected_path=expected[0],
                ),
            )
        elif isinstance(operation, SupersedeOp):
            note = await self._read(operation.target)
            wrote[self._permalink(operation.target)] = await supersede_note(
                self._engine, operation.target, operation.by, expected_checksum=note.checksum
            )
        elif isinstance(operation, RetireOp):
            await self._engine.delete_note(operation.target)
        elif isinstance(operation, MergeOp):
            source = await self._read(operation.source)
            await self._append(
                operation.target,
                f"\n## Merged from {source.title}\n\n{source.body.strip()}",
                write,
            )
            await self._engine.delete_note(operation.source)
        return wrote

    def _permalink(self, reference: str) -> str:
        """The permalink ``reference`` names now (catalog only, no read)."""
        try:
            return self._engine.resolve(reference).permalink or reference
        except VaultError:
            return reference

    async def _read(self, reference: str) -> Note:
        """Read a note the plan writes; refuse one changed behind its back."""
        note = await self._engine.read_note(reference)
        expected = self._known.get(reference) or self._known.get(note.permalink or "")
        if (
            expected is not None
            and note.checksum != expected
            # An earlier step's move updates the links in this one (#1423).
            and await self._engine.text_before_link_updates(note.path, expected) is None
        ):
            raise ChecksumConflictError(
                f"{reference} changed after this proposal was made; it is not written"
            )
        return note

    def _remember(self, wrote: Mapping[str, Written]) -> None:
        """After a step: what *it* wrote — its writes' own results, never a
        read afterwards that could return someone's edit — is what the next
        step may write over."""
        if not self._known:
            return
        for permalink, (_path, checksum) in wrote.items():
            for reference in [key for key in self._known if self._permalink(key) == permalink]:
                self._known[reference] = checksum
            self._known[permalink] = checksum

    async def _append(
        self,
        reference: str,
        text: str,
        write: Callable[[str, Awaitable[WriteResult]], Awaitable[None]],
    ) -> None:
        note = await self._read(reference)
        body = f"{note.body.rstrip(chr(10))}\n{text}\n"
        await write(
            reference, self._engine.edit_note(reference, body=body, expected_checksum=note.checksum)
        )

    async def _finish(
        self,
        proposal: Note,
        status: ProposalStatus,
        *,
        reason: str = "",
        operations: int = 0,
        applied: int = 0,
    ) -> ProposalResult:
        """Stamp the terminal status on ``proposal`` and build the result.

        Runs even when the vault refuses the stamp: the caller still learns
        what happened, and a failed stamp is logged rather than swallowed —
        but it never turns a successful apply into a reported failure.
        """
        permalink = proposal.permalink or proposal.path
        frontmatter: dict[str, Any] = {"status": status}
        try:
            current = await self._engine.read_note(proposal.path)
            body = current.body
            if status == "apply-failed" and reason:
                body = f"{body.rstrip(chr(10))}\n{APPLY_FAILED_PREFIX}{_now_iso()}: {reason}\n"
            await self._engine.edit_note(
                proposal.path,
                body=body,
                frontmatter=frontmatter,
                expected_checksum=current.checksum,
            )
        except VaultError:
            logger.exception("curator apply: could not stamp status %r on %s", status, permalink)
        return ProposalResult(
            vault=self._engine.name,
            permalink=permalink,
            status=status,
            operations=operations,
            applied=applied,
            reason=reason,
        )


__all__ = [
    "APPLY_FAILED_PREFIX",
    "APPROVED_STATUS",
    "PlanError",
    "ProposalApplier",
    "parse_plan",
    "render_pre_images",
    "supersede_note",
]
