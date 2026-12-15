"""The plan checks: plain code between the model's plan and the vault.

SPEC-702 step 3. Before anything changes, the plan is played through on
copies of the group's notes (:func:`simulate`) with the very operations the
apply step uses (:mod:`palaia_hub.consolidation.ops`), and the result is
held against hard rules (:func:`check_plan`). A plan that fails any of them
is dropped whole — all or nothing per group:

- every observation, relation and ``[source]`` line of the notes it touches
  is still present afterwards (a retired note keeps its own content in
  ``archive/``, marked superseded with a link to its replacement, so what
  it carried is still there);
- every name a note could be linked by (permalink, title, alias, path)
  still resolves to the same note, and to that one only — a move keeps the
  old path as an alias, a retitle keeps the old title as one;
- nothing is deleted: there is no delete operation, and ``retire`` archives;
- it touches only notes of its group, none in ``inbox/``, ``review/``,
  ``meta/`` or ``archive/``, none marked ``consolidation: locked``, and —
  unless the memory allows it — none a person changed last;
- it stays within the run's cap.
"""

from __future__ import annotations

import dataclasses
from collections.abc import Collection, Iterable, Mapping
from dataclasses import dataclass, field

from ..vault.parse import parse_note
from .models import (
    AppendOp,
    ConsolidationPlan,
    MergeOp,
    MoveOp,
    PlanOperation,
    ReplaceBodyOp,
    RetireOp,
    RetitleOp,
)
from .ops import (
    RESERVED_PREFIXES,
    PlanRejected,
    appended_body,
    merged_body,
    moved_path,
    path_alias,
    retired_body,
    retired_path,
    retitled_aliases,
)

#: Frontmatter that takes a note out of consolidation entirely.
LOCK_KEY = "consolidation"
LOCK_VALUE = "locked"


@dataclass(slots=True)
class SimNote:
    """A note as the plan would leave it."""

    permalink: str
    path: str
    title: str
    aliases: list[str]
    frontmatter: dict[str, object]
    body: str
    retired_by: str | None = None
    touched: bool = False

    def names(self) -> set[str]:
        stem = self.path[:-3] if self.path.endswith(".md") else self.path
        return {
            self.permalink.lower(),
            self.title.lower(),
            stem.lower(),
            *(alias.lower() for alias in self.aliases),
        }


@dataclass(frozen=True, slots=True)
class Protection:
    """Why a group note may not be changed by this plan (empty: it may)."""

    reasons: Mapping[str, str] = field(default_factory=dict)


def is_reserved(path: str) -> bool:
    lowered = path.lstrip("/").lower()
    return any(lowered == p.rstrip("/") or lowered.startswith(p) for p in RESERVED_PREFIXES)


def is_locked(frontmatter: Mapping[str, object]) -> bool:
    return str(frontmatter.get(LOCK_KEY) or "").strip().lower() == LOCK_VALUE


def _resolver(notes: Mapping[str, SimNote]) -> dict[str, str]:
    """Plan references the model may use → permalink: permalink, path, title."""
    refs: dict[str, str] = {}
    for permalink, note in notes.items():
        refs[permalink] = permalink
        refs[permalink.lower()] = permalink
        refs[note.path] = permalink
        stem = note.path[:-3] if note.path.endswith(".md") else note.path
        refs[stem] = permalink
        refs.setdefault(note.title, permalink)
    return refs


def _resolve(refs: Mapping[str, str], reference: str) -> str:
    cleaned = reference.strip()
    if cleaned.startswith("memory://"):
        cleaned = cleaned[len("memory://") :]
    cleaned = cleaned.strip("[]").strip()
    found = refs.get(cleaned) or refs.get(cleaned.lower())
    if found is None:
        raise PlanRejected(
            f"the plan names {reference!r}, which is not one of this group's notes; a "
            "consolidation plan may only touch the notes it was given"
        )
    return found


def simulate(notes: Mapping[str, SimNote], plan: ConsolidationPlan) -> dict[str, SimNote]:
    """Play ``plan`` through on copies of ``notes`` (keyed by permalink)."""
    state = {
        key: dataclasses.replace(
            note, aliases=list(note.aliases), frontmatter=dict(note.frontmatter)
        )
        for key, note in notes.items()
    }
    refs = _resolver(notes)
    for number, operation in enumerate(plan.operations, start=1):
        try:
            _apply_sim(state, refs, operation)
        except PlanRejected as exc:
            raise PlanRejected(f"operation {number} ({operation.op}): {exc}") from exc
    return state


def _live(state: Mapping[str, SimNote], permalink: str) -> SimNote:
    note = state[permalink]
    if note.retired_by is not None:
        raise PlanRejected(f"{permalink!r} is already retired earlier in this plan")
    return note


def _apply_sim(state: dict[str, SimNote], refs: Mapping[str, str], op: PlanOperation) -> None:
    if isinstance(op, MergeOp):
        source = _live(state, _resolve(refs, op.source))
        target = _live(state, _resolve(refs, op.target))
        if source.permalink == target.permalink:
            raise PlanRejected("a note cannot be merged into itself")
        target.body = merged_body(target.body, source.body, source.title)
        target.touched = True
        _retire(source, target.permalink)
    elif isinstance(op, RetireOp):
        note = _live(state, _resolve(refs, op.target))
        replacement = _live(state, _resolve(refs, op.replaced_by))
        if replacement.permalink == note.permalink:
            raise PlanRejected("a note cannot replace itself")
        _retire(note, replacement.permalink)
    elif isinstance(op, MoveOp):
        note = _live(state, _resolve(refs, op.target))
        new_path = moved_path(note.path, op.folder)
        if is_reserved(new_path):
            raise PlanRejected(
                f"moving into {new_path.split('/', 1)[0]}/ is not allowed; inbox/, review/, "
                "meta/ and archive/ are not consolidation's to fill"
            )
        if new_path != note.path:
            alias = path_alias(note.path)
            if alias not in note.aliases:
                note.aliases.append(alias)
            note.path = new_path
            note.touched = True
    elif isinstance(op, RetitleOp):
        note = _live(state, _resolve(refs, op.target))
        title = op.title.strip()
        if not title or len(title) > 200 or "\n" in title:
            raise PlanRejected("a new title must be one line of 1 to 200 characters")
        note.aliases = retitled_aliases(note.aliases, note.title, title)
        note.title = title
        note.touched = True
    elif isinstance(op, AppendOp):
        note = _live(state, _resolve(refs, op.target))
        if not op.text.strip():
            raise PlanRejected("append needs text")
        note.body = appended_body(note.body, op.text)
        note.touched = True
    elif isinstance(op, ReplaceBodyOp):
        note = _live(state, _resolve(refs, op.target))
        note.body = op.body
        note.touched = True


def _retire(note: SimNote, replacement: str) -> None:
    alias = path_alias(note.path)
    if alias not in note.aliases:
        note.aliases.append(alias)
    note.path = retired_path(note.path)
    note.body = retired_body(note.body, replacement)
    note.frontmatter["status"] = "superseded"
    note.frontmatter["superseded_by"] = replacement
    note.retired_by = replacement
    note.touched = True


# --------------------------------------------------------------------- checks


def _facts(path: str, body: str) -> set[str]:
    """Observations (``[source]`` lines included) and relations of ``body``."""
    parsed = parse_note(body, path)
    facts: set[str] = set()
    for observation in parsed.observations:
        facts.add(f"[{observation.category.strip().lower()}] {' '.join(observation.text.split())}")
    for relation in parsed.relations:
        facts.add(f"{relation.type.strip().lower()} -> {relation.target.strip().lower()}")
    return facts


def check_plan(
    plan: ConsolidationPlan,
    notes: Mapping[str, SimNote],
    *,
    protected: Mapping[str, str],
    other_names: Iterable[tuple[str, str]],
    budget: int,
) -> dict[str, SimNote]:
    """Every check of SPEC-702 step 3; returns the post-state, or raises.

    Args:
        plan: the model's plan (``leave`` plans never get here).
        notes: the group's notes as they are now, by permalink.
        protected: ``{permalink: why}`` for group notes this plan may not
            change (reserved folder, locked, last changed by a person).
        other_names: ``(name, permalink)`` for every *other* note of the
            memory — what links outside the group resolve by.
        budget: how many more changes this run may make.

    Raises:
        PlanRejected: with the first reason found.
    """
    if not plan.operations:
        raise PlanRejected("the plan has no operations")
    if len(plan.operations) > budget:
        raise PlanRejected(
            f"the plan has {len(plan.operations)} operations, more than the {budget} this "
            "run may still make (max_changes_per_run)"
        )
    after = simulate(notes, plan)
    for permalink, note in after.items():
        if note.touched and permalink in protected:
            raise PlanRejected(f"it would change {permalink!r}, which {protected[permalink]}")
        if note.touched and note.retired_by is None and is_reserved(notes[permalink].path):
            raise PlanRejected(f"it would change {permalink!r} in a reserved folder")

    before_facts: set[str] = set()
    for permalink, note in notes.items():
        if after[permalink].touched:
            before_facts |= _facts(note.path, note.body)
    after_facts: set[str] = set()
    for note in after.values():
        after_facts |= _facts(note.path, note.body)
    lost = sorted(before_facts - after_facts)
    if lost:
        raise PlanRejected(
            f"{len(lost)} observation(s), relation(s) or source line(s) would be lost, e.g. "
            f"{lost[0]!r}"
        )

    _check_names(notes, after, other_names)
    return after


def _lookup(group: Iterable[SimNote], others: Iterable[tuple[str, str]]) -> dict[str, set[str]]:
    table: dict[str, set[str]] = {}
    for note in group:
        for name in note.names():
            table.setdefault(name, set()).add(note.permalink)
    for name, permalink in others:
        table.setdefault(name.lower(), set()).add(permalink)
    return table


def _check_names(
    before: Mapping[str, SimNote],
    after: Mapping[str, SimNote],
    others: Iterable[tuple[str, str]],
) -> None:
    other_list = list(others)
    old = _lookup(before.values(), other_list)
    new = _lookup(after.values(), other_list)
    for name, owners in old.items():
        if len(owners) != 1:
            continue  # already ambiguous before: not this plan's doing
        if new.get(name) != owners:
            (owner,) = owners
            found = sorted(new.get(name, set()))
            if not found:
                raise PlanRejected(f"links to {name!r} ({owner}) would no longer resolve")
            raise PlanRejected(
                f"links to {name!r} would no longer lead to {owner} alone "
                f"(they would match {', '.join(found)})"
            )


def protections(
    notes: Mapping[str, SimNote],
    *,
    human_last: Collection[str],
    include_human_notes: bool,
) -> dict[str, str]:
    """``{permalink: why it is protected}`` for a group's notes."""
    reasons: dict[str, str] = {}
    for permalink, note in notes.items():
        if is_reserved(note.path):
            reasons[permalink] = f"lies in {note.path.split('/', 1)[0]}/"
        elif is_locked(note.frontmatter):
            reasons[permalink] = "is marked consolidation: locked"
        elif not include_human_notes and permalink in human_last:
            reasons[permalink] = "a person changed last (include_human_notes is off)"
    return reasons


__all__ = [
    "LOCK_KEY",
    "LOCK_VALUE",
    "PlanRejected",
    "SimNote",
    "check_plan",
    "is_locked",
    "is_reserved",
    "protections",
    "simulate",
]
