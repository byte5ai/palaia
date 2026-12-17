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
from collections import Counter
from collections.abc import Callable, Collection, Iterable, Mapping
from dataclasses import dataclass, field

from ..vault import AmbiguousReferenceError, CatalogEntry, resolve_among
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


class OverBudget(PlanRejected):
    """The plan passes every check but has more operations than the run may
    still make: it is not wrong, it waits for a run with room for it."""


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


def plan_resolver(notes: Mapping[str, SimNote]) -> Callable[[str], str]:
    """The one way a plan reference becomes a group note's permalink.

    The engine's order (format spec §3.2): exact permalink, then the note's
    path (with or without ``.md``), then its title — a title only when
    exactly one note of the group has it. Check, proposal and apply all use
    the plan this resolves (:func:`resolve_plan`), so a name can never mean
    one note to the check and another to the write.
    """
    by_permalink: dict[str, str] = {}
    by_path: dict[str, str] = {}
    by_title: dict[str, set[str]] = {}
    for permalink, note in notes.items():
        by_permalink[permalink] = permalink
        by_permalink.setdefault(permalink.lower(), permalink)
        stem = note.path[:-3] if note.path.endswith(".md") else note.path
        by_path[note.path] = permalink
        by_path[stem] = permalink
        by_path.setdefault(note.path.lower(), permalink)
        by_path.setdefault(stem.lower(), permalink)
        by_title.setdefault(note.title.strip().lower(), set()).add(permalink)

    def resolve(reference: str) -> str:
        cleaned = reference.strip()
        if cleaned.startswith("memory://"):
            cleaned = cleaned[len("memory://") :]
        cleaned = cleaned.strip("[]").strip()
        for table in (by_permalink, by_path):
            found = table.get(cleaned) or table.get(cleaned.lower())
            if found is not None:
                return found
        titled = by_title.get(cleaned.lower(), set())
        if len(titled) == 1:
            return next(iter(titled))
        if len(titled) > 1:
            raise PlanRejected(
                f"the plan names {reference!r}, a title {len(titled)} notes of this group share; "
                "a plan has to name such notes by permalink"
            )
        raise PlanRejected(
            f"the plan names {reference!r}, which is not one of this group's notes; a "
            "consolidation plan may only touch the notes it was given"
        )

    return resolve


_REF_FIELDS = ("source", "target", "replaced_by")


def resolve_plan(plan: ConsolidationPlan, notes: Mapping[str, SimNote]) -> ConsolidationPlan:
    """``plan`` with every note reference replaced by its permalink."""
    resolve = plan_resolver(notes)
    operations: list[PlanOperation] = []
    for number, operation in enumerate(plan.operations, start=1):
        update: dict[str, str] = {}
        try:
            for name in _REF_FIELDS:
                value = getattr(operation, name, None)
                if isinstance(value, str):
                    update[name] = resolve(value)
        except PlanRejected as exc:
            raise PlanRejected(f"operation {number} ({operation.op}): {exc}") from exc
        operations.append(operation.model_copy(update=update))
    return plan.model_copy(update={"operations": operations})


def simulate(notes: Mapping[str, SimNote], plan: ConsolidationPlan) -> dict[str, SimNote]:
    """Play ``plan`` through on copies of ``notes`` (keyed by permalink)."""
    state = {
        key: dataclasses.replace(
            note, aliases=list(note.aliases), frontmatter=dict(note.frontmatter)
        )
        for key, note in notes.items()
    }
    resolve = plan_resolver(notes)
    for number, operation in enumerate(plan.operations, start=1):
        try:
            apply_sim(state, resolve, operation)
        except PlanRejected as exc:
            raise PlanRejected(f"operation {number} ({operation.op}): {exc}") from exc
    return state


def _live(state: Mapping[str, SimNote], permalink: str) -> SimNote:
    note = state[permalink]
    if note.retired_by is not None:
        raise PlanRejected(f"{permalink!r} is already retired earlier in this plan")
    return note


def apply_sim(state: dict[str, SimNote], resolve: Callable[[str], str], op: PlanOperation) -> None:
    """Play one operation on ``state`` (the same helpers apply uses)."""
    if isinstance(op, MergeOp):
        source = _live(state, resolve(op.source))
        target = _live(state, resolve(op.target))
        if source.permalink == target.permalink:
            raise PlanRejected("a note cannot be merged into itself")
        target.body = merged_body(target.body, source.body, source.title)
        target.touched = True
        _retire(source, target.permalink)
    elif isinstance(op, RetireOp):
        note = _live(state, resolve(op.target))
        replacement = _live(state, resolve(op.replaced_by))
        if replacement.permalink == note.permalink:
            raise PlanRejected("a note cannot replace itself")
        _retire(note, replacement.permalink)
    elif isinstance(op, MoveOp):
        note = _live(state, resolve(op.target))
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
        note = _live(state, resolve(op.target))
        title = op.title.strip()
        if not title or len(title) > 200 or "\n" in title:
            raise PlanRejected("a new title must be one line of 1 to 200 characters")
        note.aliases = retitled_aliases(note.aliases, note.title, title)
        note.title = title
        note.touched = True
    elif isinstance(op, AppendOp):
        note = _live(state, resolve(op.target))
        if not op.text.strip():
            raise PlanRejected("append needs text")
        note.body = appended_body(note.body, op.text)
        note.touched = True
    elif isinstance(op, ReplaceBodyOp):
        note = _live(state, resolve(op.target))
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


def _norm(text: str | None) -> str:
    return " ".join((text or "").split()).lower()


def _facts(path: str, body: str) -> set[str]:
    """Observations (``[source]`` lines included) and relations of ``body``,
    each with everything that qualifies it: scope, tags and the
    parenthesized context — "(only in tests)" is part of the fact."""
    parsed = parse_note(body, path)
    facts: set[str] = set()
    for observation in parsed.observations:
        facts.add(
            f"[{_norm(observation.category)}]"
            f"{'@' + _norm(observation.scope) if observation.scope else ''} "
            f"{_norm(observation.text)} #{' #'.join(sorted(map(_norm, observation.tags)))} "
            f"({_norm(observation.context)})"
        )
    for relation in parsed.relations:
        facts.add(f"{_norm(relation.type)} -> {_norm(relation.target)} ({_norm(relation.context)})")
    return facts


def _lines(body: str) -> Counter[str]:
    """Every non-empty line of ``body`` with how often it occurs, its case
    kept: a path, a name or a command differs by case, and a line written
    twice (a step repeated) is two lines. Only the whitespace inside a
    line is normalised, so reindenting or regrouping keeps it."""
    return Counter(" ".join(line.split()) for line in body.splitlines() if line.strip())


def check_plan(
    plan: ConsolidationPlan,
    notes: Mapping[str, SimNote],
    *,
    protected: Mapping[str, str],
    other_names: Iterable[tuple[str, str]],
    budget: int,
    keep_every_line: bool = True,
    links: Iterable[str] = (),
    catalog: Iterable[CatalogName] = (),
    vault: str | None = None,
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
        keep_every_line: a rewrite must keep every line of the text it
            replaces (reordered, regrouped and added to is fine). ``True``
            for changes palaia applies on its own: a note that is prose, not
            observations, has no facts to compare, so "every fact stays"
            would let a rewrite empty it. ``False`` for proposals a person
            approves, where the facts (with their context) must stay.
        links: every link target written in the memory (``[[...]]``), so a
            link that leads to a group note now still leads to it after.
        catalog: every note of the memory, for resolving those links the
            way the vault does.
        vault: the memory's name (a link may start with it).

    Raises:
        OverBudget: the plan is fine but larger than ``budget``.
        PlanRejected: with the first reason found.
    """
    if not plan.operations:
        raise PlanRejected("the plan has no operations")
    plan = resolve_plan(plan, notes)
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
    if keep_every_line:
        rewritten = {op.target for op in plan.operations if isinstance(op, ReplaceBodyOp)}
        for permalink in sorted(rewritten):
            if permalink not in notes:
                continue
            dropped = _lines(notes[permalink].body) - _lines(after[permalink].body)
            missing = sorted(dropped.elements())
            if missing:
                raise PlanRejected(
                    f"rewriting {permalink!r} would drop {len(missing)} line(s), e.g. "
                    f"{missing[0]!r}; palaia rewrites a note on its own only when every line "
                    "stays (a rewrite that drops text needs a person's approval: suggest mode)"
                )

    _check_names(notes, after, other_names)
    _check_links(notes, after, links, catalog, vault=vault)
    # Last: a plan that is wrong is rejected whatever the budget; one that
    # only does not fit what is left of this run waits for the next run.
    if len(plan.operations) > budget:
        raise OverBudget(
            f"the plan has {len(plan.operations)} operations, more than the {budget} this "
            "run may still make (max_changes_per_run)"
        )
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


@dataclass(frozen=True, slots=True)
class CatalogName:
    """What a note can be linked by: one catalog entry of the memory."""

    path: str
    permalink: str
    title: str
    aliases: tuple[str, ...] = ()


_AMBIGUOUS = "\x00ambiguous"


def resolve_link(
    target: str, entries: Iterable[CatalogName], *, vault: str | None = None
) -> str | None:
    """The permalink ``target`` leads to, the way the vault resolves it.

    The vault's own resolver (:func:`palaia_hub.vault.resolve_among`, the
    order of :meth:`palaia_hub.vault.engine.VaultEngine.resolve`): exact
    permalink, alias, unique title, then the exact path before a unique
    path suffix. ``None`` when nothing matches; a marker when it is
    ambiguous.
    """
    by_path: dict[str, CatalogName] = {}
    catalog: list[CatalogEntry] = []
    for entry in entries:
        by_path[entry.path] = entry
        catalog.append(
            CatalogEntry(
                path=entry.path,
                permalink=entry.permalink,
                title=entry.title,
                aliases=tuple(entry.aliases),
                checksum="",
                size=0,
                mtime_ns=0,
            )
        )
    try:
        path = resolve_among(target, catalog, vault=vault)
    except AmbiguousReferenceError:
        return _AMBIGUOUS
    return None if path is None else by_path[path].permalink


def _link_keys(note: SimNote) -> set[str]:
    filename = note.path.rsplit("/", 1)[-1]
    return {
        note.permalink.lower(),
        note.title.lower(),
        (filename[:-3] if filename.endswith(".md") else filename).lower(),
        *(alias.lower() for alias in note.aliases),
    }


def _check_links(
    before: Mapping[str, SimNote],
    after: Mapping[str, SimNote],
    links: Iterable[str],
    catalog: Iterable[CatalogName],
    *,
    vault: str | None = None,
) -> None:
    """Every link that leads to a group note today still leads to it."""
    keys: set[str] = set()
    for note in before.values():
        keys |= _link_keys(note)
    relevant = set()
    for link in links:
        lowered = link.strip().lower()
        last = lowered.rsplit("/", 1)[-1]
        if lowered in keys or (last[:-3] if last.endswith(".md") else last) in keys:
            relevant.add(link)
    if not relevant:
        return
    others = [entry for entry in catalog if entry.permalink not in before]

    def names(notes: Mapping[str, SimNote]) -> list[CatalogName]:
        return [
            *others,
            *(CatalogName(n.path, n.permalink, n.title, tuple(n.aliases)) for n in notes.values()),
        ]

    old_names, new_names = names(before), names(after)
    for link in sorted(relevant):
        owner = resolve_link(link, old_names, vault=vault)
        if owner is None or owner not in before:
            continue
        now = resolve_link(link, new_names, vault=vault)
        if now != owner:
            where = "nowhere" if now is None else ("several notes" if now == _AMBIGUOUS else now)
            raise PlanRejected(
                f"the link [[{link}]] leads to {owner} today and would lead to {where}"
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
    "CatalogName",
    "LOCK_KEY",
    "LOCK_VALUE",
    "OverBudget",
    "PlanRejected",
    "SimNote",
    "apply_sim",
    "check_plan",
    "is_locked",
    "is_reserved",
    "plan_resolver",
    "protections",
    "resolve_link",
    "resolve_plan",
    "simulate",
]
