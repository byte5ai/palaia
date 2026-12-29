"""Data shapes of memory consolidation (SPEC-702).

Three kinds of thing live here:

- :class:`ConsolidationSettings` — the user's answer per memory (mode,
  when it runs, the hard cap). A memory nobody answered for is
  ``mode: unset``, which behaves exactly like ``off``.
- The **typed plan** the model returns for one candidate group
  (:class:`ConsolidationPlan`): the SPEC-206 maintenance operations, each
  with a reason, or ``{"action": "leave"}``. The model's free text is never
  read; only this plan is.
- The **journal** records (:class:`RunRecord`, :class:`ChangeRecord`) the
  dashboard, the CLI and the ``meta/consolidation/`` note show, and that
  undo works from.
"""

from __future__ import annotations

import json
import re
from dataclasses import dataclass, field
from typing import Annotated, Any, Literal

from pydantic import (
    BaseModel,
    ConfigDict,
    Field,
    ValidationError,
    field_validator,
    model_validator,
)

from ..i18n import Text

#: ``unset`` is "nobody answered yet" and acts as ``off`` (SPEC-702 "No
#: silent default").
Mode = Literal["unset", "off", "suggest", "auto"]
MODES: tuple[Mode, ...] = ("unset", "off", "suggest", "auto")

#: The answer given for one import (and, while the memory is unset, for
#: the memory itself).
ImportAnswer = Literal["off", "suggest", "auto"]
IMPORT_ANSWERS: tuple[ImportAnswer, ...] = ("off", "suggest", "auto")

Trigger = Literal["manual", "schedule", "import"]
RunState = Literal["running", "finished", "failed", "stopped"]

#: The SPEC's default hard cap of changes per run.
DEFAULT_MAX_CHANGES = 50
#: The SPEC's bound on a candidate group.
MAX_GROUP_NOTES = 8

_TIME_RE = re.compile(r"^(?:[01]\d|2[0-3]):[0-5]\d$")


class Schedule(BaseModel):
    """A standing interval, in the hub's own time zone."""

    model_config = ConfigDict(extra="forbid")

    kind: Literal["off", "daily", "weekly"] = "off"
    #: ``HH:MM``, 24 hours.
    time: str = "03:00"
    #: 0 = Monday … 6 = Sunday; only for ``weekly``.
    weekday: int | None = Field(default=None, ge=0, le=6)

    @field_validator("time")
    @classmethod
    def _valid_time(cls, value: str) -> str:
        if not _TIME_RE.match(value):
            raise ValueError("time must be HH:MM in 24 hours, e.g. 03:00")
        return value

    @model_validator(mode="after")
    def _weekly_has_a_day(self) -> Schedule:
        if self.kind == "weekly" and self.weekday is None:
            self.weekday = 0
        return self


class ConsolidationSettings(BaseModel):
    """One memory's consolidation settings (SPEC-702 "Settings")."""

    model_config = ConfigDict(extra="forbid")

    mode: Mode = "unset"
    after_import: bool = False
    schedule: Schedule = Field(default_factory=Schedule)
    include_human_notes: bool = False
    max_changes_per_run: int = Field(default=DEFAULT_MAX_CHANGES, ge=1, le=500)
    #: ``None``: the model chosen in Settings > Model. Otherwise an AI tool
    #: name (``claude``, ``codex``, ``agy``, ``grok``) or ``api`` (the API
    #: provider configured in Settings > Model).
    runner: str | None = None

    @property
    def answered(self) -> bool:
        return self.mode != "unset"

    @property
    def runs(self) -> bool:
        """Does this memory's mode let a run change or propose anything?"""
        return self.mode in ("suggest", "auto")


# --- the plan the model returns --------------------------------------------


class _Op(BaseModel):
    model_config = ConfigDict(extra="forbid")

    #: Why — shown in the journal as given.
    reason: str = Field(default="", max_length=2000)


class MergeOp(_Op):
    """Carry ``source``'s content into ``target``; ``source`` is retired
    (archived, superseded by ``target``) — never deleted."""

    op: Literal["merge"]
    source: str
    target: str


class MoveOp(_Op):
    """Move ``target`` into ``folder``; its permalink stays."""

    op: Literal["move"]
    target: str
    folder: str


class RetitleOp(_Op):
    """Give ``target`` a new title; the old one stays an alias."""

    op: Literal["retitle"]
    target: str
    title: str


class AppendOp(_Op):
    """Append ``text`` to ``target``."""

    op: Literal["append"]
    target: str
    text: str


class ReplaceBodyOp(_Op):
    """Replace ``target``'s body — checked so that no fact is lost."""

    op: Literal["replace_body"]
    target: str
    body: str


class RetireOp(_Op):
    """Archive ``target`` as superseded by ``replaced_by``."""

    op: Literal["retire"]
    target: str
    replaced_by: str


PlanOperation = Annotated[
    MergeOp | MoveOp | RetitleOp | AppendOp | ReplaceBodyOp | RetireOp,
    Field(discriminator="op"),
]


class ConsolidationPlan(BaseModel):
    """What the model decided for one group: a plan, or leave it."""

    model_config = ConfigDict(extra="forbid")

    action: Literal["plan", "leave"] = "plan"
    reason: str = Field(default="", max_length=2000)
    operations: list[PlanOperation] = Field(default_factory=list)

    @property
    def leaves(self) -> bool:
        return self.action == "leave" or not self.operations


class PlanParseError(ValueError):
    """The session's output carries no usable plan."""


def parse_plan_output(stdout: str) -> ConsolidationPlan:
    """The last JSON object in ``stdout`` that is a valid plan.

    Scanned from the end (the prompt asks for the plan as the last thing
    printed); a fenced block and a bare object are both accepted. The
    model's free text around it is ignored.

    Raises:
        PlanParseError: no valid plan anywhere in the output.
    """
    text = stdout or ""
    candidates: list[str] = []
    for match in re.finditer(r"```(?:json)?[^\n]*\n(.*?)```", text, re.DOTALL):
        candidates.append(match.group(1))
    candidates.extend(_bare_objects(text))
    last_error = "the session printed no plan"
    for candidate in reversed(candidates):
        try:
            payload = json.loads(candidate)
        except json.JSONDecodeError:
            continue
        if not isinstance(payload, dict) or "action" not in payload:
            continue
        try:
            return ConsolidationPlan.model_validate(payload)
        except ValidationError as exc:
            last_error = f"the plan is not valid ({exc.error_count()} problem(s))"
            continue
    raise PlanParseError(last_error)


def _bare_objects(text: str) -> list[str]:
    """Top-level ``{...}`` spans in ``text``, in order (string-aware)."""
    spans: list[str] = []
    depth = 0
    start = -1
    in_string = False
    escaped = False
    for index, char in enumerate(text):
        if in_string:
            if escaped:
                escaped = False
            elif char == "\\":
                escaped = True
            elif char == '"':
                in_string = False
            continue
        if char == '"' and depth > 0:
            in_string = True
        elif char == "{":
            if depth == 0:
                start = index
            depth += 1
        elif char == "}" and depth > 0:
            depth -= 1
            if depth == 0 and start >= 0:
                spans.append(text[start : index + 1])
    return spans


# --- candidate groups --------------------------------------------------------


@dataclass(frozen=True, slots=True)
class GroupNote:
    """One note of a candidate group, as the hub read it."""

    path: str
    permalink: str
    title: str
    checksum: str


@dataclass(frozen=True, slots=True)
class CandidateGroup:
    """Notes the hub thinks belong looked at together, and why."""

    notes: tuple[GroupNote, ...]
    #: Why the hub grouped them (``exact duplicate``, ``same title``, …).
    kinds: tuple[str, ...]

    @property
    def signature(self) -> str:
        """Identity of this group *in this state*: changes when a note does."""
        return "|".join(sorted(f"{note.path}@{note.checksum}" for note in self.notes))

    @property
    def permalinks(self) -> tuple[str, ...]:
        return tuple(note.permalink for note in self.notes)


# --- the journal --------------------------------------------------------------

ChangeOp = Literal["merge", "move", "retitle", "append", "replace_body", "retire", "proposal"]


class TouchedNote(BaseModel):
    """One note a change touched: its pre-image and what it became."""

    model_config = ConfigDict(extra="forbid")

    permalink: str
    path_before: str
    text_before: str
    path_after: str
    checksum_after: str


class ChangeRecord(BaseModel):
    """One applied operation (or one proposal written) — the undo unit."""

    model_config = ConfigDict(extra="forbid")

    run_id: str
    index: int
    op: ChangeOp
    targets: list[str] = Field(default_factory=list)
    reason: str = ""
    summary: str = ""
    touched: list[TouchedNote] = Field(default_factory=list)
    created_at: str = ""
    undone_at: str | None = None
    #: Written before the operation's first write, with every pre-image;
    #: cleared once the operation finished. A change still pending after a
    #: stop is rolled back at the next start (SPEC-702 "Journal and undo").
    pending: bool = False
    #: ``summary`` by its key (:meth:`~palaia_hub.i18n.Text.to_json`), so the
    #: dashboard says it in its language. Kept beside the record in the
    #: store: an earlier palaia, which does not know it, still reads it.
    summary_text: dict[str, Any] | None = None

    @property
    def undone(self) -> bool:
        return self.undone_at is not None

    @property
    def undoable(self) -> bool:
        return self.op != "proposal" and bool(self.touched)


class RunCounts(BaseModel):
    model_config = ConfigDict(extra="forbid")

    merged: int = 0
    moved: int = 0
    retitled: int = 0
    superseded: int = 0
    appended: int = 0
    rewritten: int = 0
    proposals: int = 0
    left: int = 0
    rejected: int = 0

    def add(self, op: str) -> None:
        key = {
            "merge": "merged",
            "move": "moved",
            "retitle": "retitled",
            "retire": "superseded",
            "append": "appended",
            "replace_body": "rewritten",
            "proposal": "proposals",
        }[op]
        setattr(self, key, getattr(self, key) + 1)

    def summary(self) -> str:
        parts = [
            (self.merged, "merged"),
            (self.moved, "moved"),
            (self.retitled, "retitled"),
            (self.superseded, "marked superseded"),
            (self.appended, "extended"),
            (self.rewritten, "rewritten"),
            (self.proposals, "proposed for review"),
            (self.left, "left as they were"),
            (self.rejected, "plans rejected by the checks"),
        ]
        rendered = [f"{count} {label}" for count, label in parts if count]
        return ", ".join(rendered) if rendered else "nothing to do"


class LeftGroup(BaseModel):
    """A group a run looked at and left as it was."""

    model_config = ConfigDict(extra="forbid")

    notes: list[GroupNote]
    #: The model's own words; empty when it gave none, or when its plan
    #: failed the checks.
    reason: str = ""
    #: The model had a plan, but it did not pass the checks.
    rejected: bool = False


class RunRecord(BaseModel):
    """One consolidation run of one memory."""

    model_config = ConfigDict(extra="forbid")

    id: str
    vault: str
    trigger: Trigger
    mode: Literal["suggest", "auto"]
    state: RunState = "running"
    started_at: str
    finished_at: str | None = None
    model: str = ""
    summary: str = ""
    counts: RunCounts = Field(default_factory=RunCounts)
    error: str | None = None
    #: The memory's durable identity when the run started
    #: (:attr:`palaia_hub.vault.VaultEngine.identity`): a later memory of
    #: the same name is another memory, which this run never changes and
    #: whose notes its undo never touches.
    memory_id: str | None = None
    changes: list[ChangeRecord] = Field(default_factory=list)
    #: ``error`` by its key, as :attr:`ChangeRecord.summary_text`.
    error_text: dict[str, Any] | None = None
    #: How many groups the run found, and how many of them it judged; the
    #: others wait for the next run. Both 0 for a run of an earlier palaia.
    found: int = 0
    judged: int = 0
    left: list[LeftGroup] = Field(default_factory=list)

    def stop(self, state: RunState, error: Text) -> None:
        self.state = state
        self.error = error.render("en")
        self.error_text = error.to_json()


@dataclass(slots=True)
class GroupOutcome:
    """What happened to one group in a run (internal bookkeeping)."""

    group: CandidateGroup
    outcome: Literal["applied", "proposed", "left", "rejected", "failed"]
    reason: str = ""
    changes: list[ChangeRecord] = field(default_factory=list)


__all__ = [
    "DEFAULT_MAX_CHANGES",
    "IMPORT_ANSWERS",
    "MAX_GROUP_NOTES",
    "MODES",
    "AppendOp",
    "CandidateGroup",
    "ChangeOp",
    "ChangeRecord",
    "ConsolidationPlan",
    "ConsolidationSettings",
    "GroupNote",
    "GroupOutcome",
    "ImportAnswer",
    "LeftGroup",
    "MergeOp",
    "Mode",
    "MoveOp",
    "PlanOperation",
    "PlanParseError",
    "ReplaceBodyOp",
    "RetireOp",
    "RetitleOp",
    "RunCounts",
    "RunRecord",
    "RunState",
    "Schedule",
    "TouchedNote",
    "Trigger",
    "parse_plan_output",
]
