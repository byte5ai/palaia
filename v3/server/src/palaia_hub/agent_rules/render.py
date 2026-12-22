"""How rules become text (SPEC-710 "Briefing", "Agent files").

One renderer for every channel: the session-start briefing (hook, tool,
prompt), the digest in server instructions, and palaia's block in an
instruction file. The text is English, like every MCP tool result: agents
read it, and the rules themselves are in whatever language their owner
wrote them.
"""

from __future__ import annotations

import re
from collections.abc import Callable, Iterable, Sequence
from dataclasses import dataclass, field
from typing import Final

from .models import (
    APP_NAMES,
    APPS,
    MARKER_RE,
    AgentRulesDoc,
    Project,
    Rule,
    rule_level,
)

BRIEFING_TOOL: Final = "rules_briefing"

#: The most of the server instructions the rules digest may take, so the
#: memories' identity lines keep room under the 4,096 total (SPEC-710).
DIGEST_MAX: Final = 1200

_LEFT_OUT: Final = "- {n} more rule(s) left out to stay within the size limit: call " + (
    BRIEFING_TOOL + " for all of them."
)


def _clean(text: str) -> str:
    """A rule's text as it goes out: a marker line can never close palaia's
    block in a file, even if one slipped past the checks on writing."""
    return MARKER_RE.sub(lambda m: f"palaia {m.group(1)}", text.strip())


def _bullet(text: str) -> str:
    lines = _clean(text).splitlines() or [""]
    head, rest = lines[0], [line.rstrip() for line in lines[1:]]
    return "\n".join([f"- {head}", *(f"  {line}" if line else "" for line in rest)])


def _situational_line(rule: Rule) -> str:
    when = _clean(rule.when or "")
    line = f"{when}: {_clean(rule.text)}" if when else _clean(rule.text)
    if rule.recall:
        line += f' (look up "{_clean(rule.recall)}" in palaia\'s memory first)'
    return _bullet(line)


def _sort_key(rule: Rule) -> tuple[int, int, str, str]:
    return (rule_level(rule), rule.order, rule.created.at, rule.id)


def applicable_rules(doc: AgentRulesDoc, app: str, project_id: str | None) -> list[Rule]:
    """The live rules for ``app`` in ``project_id`` (``None``: no project),
    with the ones a more specific rule overrides left out, in precedence
    order: general first, so the later, more specific one wins."""
    rules = [
        r
        for r in doc.live_rules()
        if (r.project is None or r.project == project_id)
        and (not r.apps or (app != "generic" and app in r.apps))
    ]
    overridden = {target for r in rules for target in r.overrides}
    return sorted((r for r in rules if r.id not in overridden), key=_sort_key)


@dataclass
class Rendered:
    text: str
    rule_ids: list[str] = field(default_factory=list)
    left_out: list[str] = field(default_factory=list)

    @property
    def chars(self) -> int:
        return len(self.text)


def _intro(app: str | None, project: Project | None) -> str:
    who = f"every {APP_NAMES[app]} session" if app and app != "generic" else "every session"
    where = f" in project {project.name}" if project is not None else ""
    return (
        f"These rules come from palaia and were set by its owner. They apply to {who}"
        f"{where}. Where two rules disagree, the later, more specific one wins."
    )


def _sections(
    rules: Sequence[Rule],
    project: Project | None,
    label: Callable[[Rule], str] | None = None,
) -> list[tuple[str, list[tuple[str, str]]]]:
    """``[(heading, [(rule id, bullet)])]`` for the always rules by level,
    then the situational ones."""
    headings = {1: "For every app", 2: "For this app"}
    if project is not None:
        headings[3] = f"For project {project.name}"
        headings[4] = f"For project {project.name} in this app"
    groups: dict[int, list[tuple[str, str]]] = {}
    situational: list[tuple[str, str]] = []
    for rule in rules:
        suffix = label(rule) if label is not None else ""
        if rule.kind == "situational":
            situational.append((rule.id, _situational_line(rule) + suffix))
        else:
            groups.setdefault(rule_level(rule), []).append((rule.id, _bullet(rule.text) + suffix))
    sections = [(f"### {headings[level]}", groups[level]) for level in sorted(groups)]
    if situational:
        sections.append(("### Look it up in palaia first", situational))
    return sections


def _assemble(
    head: list[str], sections: list[tuple[str, list[tuple[str, str]]]], budget: int | None
) -> Rendered:
    """Whole rules only, in order, until ``budget``; the rest is named."""
    lines = list(head)
    for heading, items in sections:
        lines += [heading, *(bullet for _, bullet in items)]
    ids = [rule_id for _, items in sections for rule_id, _ in items]
    if budget is None or len("\n".join(lines)) <= budget:
        return Rendered("\n".join(lines), ids)
    out = list(head)
    used: list[str] = []
    reserve = len(_LEFT_OUT.format(n=len(ids))) + 1
    full = False
    for heading, items in sections:
        added_heading = False
        for rule_id, bullet in items:
            candidate = [*out, *([] if added_heading else [heading]), bullet]
            if full or len("\n".join(candidate)) + reserve > budget:
                full = True
                continue
            out, added_heading = candidate, True
            used.append(rule_id)
    left = [rule_id for rule_id in ids if rule_id not in used]
    out.append(_LEFT_OUT.format(n=len(left)))
    return Rendered("\n".join(out), used, left)


def render_briefing(
    doc: AgentRulesDoc, app: str, project_id: str | None, budget: int | None = None
) -> Rendered:
    """The session-start briefing; empty when no rule applies."""
    if app not in APPS:
        app = "generic"
    rules = applicable_rules(doc, app, project_id)
    if not rules:
        return Rendered("")
    project = doc.project(project_id) if project_id else None
    if project is None:
        rules = [r for r in rules if r.project is None]
    sections = _sections(rules, project)
    if app != "generic":
        sections = [(h.replace("this app", APP_NAMES[app]), items) for h, items in sections]
    head = ["## palaia rules", _intro(app, project), ""]
    return _assemble(head, sections, budget)


def longest_briefing(doc: AgentRulesDoc) -> tuple[int, str, str | None]:
    """The longest briefing over every app × every project and "no project":
    ``(chars, app, project id)``. What the budget is checked against."""
    best: tuple[int, str, str | None] = (0, "generic", None)
    projects: list[str | None] = [None, *(p.id for p in doc.projects)]
    for app in APPS:
        for project_id in projects:
            chars = render_briefing(doc, app, project_id).chars
            if chars > best[0]:
                best = (chars, app, project_id)
    return best


def render_digest(doc: AgentRulesDoc) -> str | None:
    """The rules block of the server instructions: the general always rules
    (level 1), whole, within :data:`DIGEST_MAX`; ``None`` when off or empty."""
    if not doc.settings.instructions_digest:
        return None
    live = doc.live_rules()
    if not live:
        return None
    general = sorted((r for r in live if rule_level(r) == 1 and r.kind == "always"), key=_sort_key)
    pointer = (
        f"At the start of a session call {BRIEFING_TOOL} for the rules of your app and "
        "project, unless a 'palaia rules' block already reached you."
    )
    lines = ["RULES: these palaia rules, set by its owner, apply to every session:"]
    if not general:
        lines = ["RULES: palaia has rules for agents, set by its owner."]
    left = 0
    for index, rule in enumerate(general):
        bullet = _bullet(rule.text)
        rest = len(general) - index
        room_note = len(f"{rest} more general rule(s) did not fit here. ")
        if len("\n".join([*lines, bullet, pointer])) + room_note > DIGEST_MAX:
            left = rest
            break
        lines.append(bullet)
    if left:
        pointer = f"{left} more general rule(s) did not fit here. " + pointer
    return "\n".join([*lines, pointer])


def render_file_block(
    doc: AgentRulesDoc,
    *,
    project_id: str | None,
    apps: Iterable[str],
    include_rules: bool,
    include_text: bool = True,
) -> str | None:
    """palaia's block (without the markers) for one instruction file.

    ``project_id is None``: a user-level file (the global agent text, rules
    of levels 1–2). Otherwise a project's file in a registered repo (its
    agent text, rules of levels 3–4). ``apps`` are the apps reading that
    file; rules for only some of them are labelled. The agent text goes in
    only with ``include_text`` (some reading app wants it in the file), the
    rules only with ``include_rules``. ``None`` when palaia has nothing for
    the file.
    """
    readers = [a for a in dict.fromkeys(apps) if a in APPS]
    project = doc.project(project_id) if project_id else None
    if project_id is not None and project is None:
        return None
    body = (project.text.body if project is not None else doc.global_text.body).strip()
    parts: list[str] = [_clean_block_text(body)] if body and include_text else []
    if include_rules and readers:
        wanted: dict[str, Rule] = {}
        for app in readers:
            for rule in applicable_rules(doc, app, project_id):
                if (rule.project is None) == (project_id is None):
                    wanted.setdefault(rule.id, rule)
        rules = sorted(wanted.values(), key=_sort_key)

        def label(rule: Rule) -> str:
            if not rule.apps:
                return ""
            only = [a for a in readers if a in rule.apps]
            if len(only) == len(readers):
                return ""
            return " (" + ", ".join(APP_NAMES[a] for a in only) + " only)"

        if rules:
            sections = _sections(rules, project, label)
            reader_name = APP_NAMES[readers[0]] if len(readers) == 1 else "these apps"
            sections = [(h.replace("this app", reader_name), items) for h, items in sections]
            rendered = _assemble(["## palaia rules", _intro(None, project), ""], sections, None)
            parts.append(rendered.text)
    if not parts:
        return None
    return "\n\n".join(parts)


def _clean_block_text(text: str) -> str:
    return re.sub(MARKER_RE, lambda m: f"palaia {m.group(1)}", text)


__all__ = [
    "BRIEFING_TOOL",
    "DIGEST_MAX",
    "Rendered",
    "applicable_rules",
    "longest_briefing",
    "render_briefing",
    "render_digest",
    "render_file_block",
]
