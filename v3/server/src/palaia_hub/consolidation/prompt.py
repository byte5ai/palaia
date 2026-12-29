"""The prompt of one consolidation session (SPEC-702 step 2).

The session gets one candidate group — the notes' full text is in the
prompt — and read-only tools on the consolidation profile to look around.
It must answer with one typed plan or ``{"action": "leave"}``; everything
else it prints is ignored, and the plan is checked by plain code before
anything happens (:mod:`palaia_hub.consolidation.checks`).
"""

from __future__ import annotations

from collections.abc import Sequence

from ..vault import Note
from .models import CandidateGroup

#: How much of one note's text the prompt carries.
NOTE_MAX_CHARS = 8000

#: Names these instructions. Change it when a change of them can change what
#: the model leaves alone: such groups are then judged once more.
PROMPT_VERSION = "2"

LANGUAGES: dict[str | None, str] = {
    "en": "English",
    "de": "German",
    "es": "Spanish",
    "fr": "French",
    "it": "Italian",
}

ROLE_BLOCK = """\
You tidy up one palaia memory. You are given a small group of notes the hub
suspects belong together: duplicates, notes about the same thing, an imported
note that was never filed, a note with a broken link. Decide what — if
anything — should change, and answer with a plan. You cannot change anything
yourself: you have only read-only tools (search, read, list, build_context),
and the hub applies your plan after checking it.

Rules:
- Never invent facts. Keep every observation line ("- [category] text"),
  every relation line ("- relation [[Target]]") and every "- [source] ..."
  line: a plan that loses one is rejected whole.
- Nothing is ever deleted. To get rid of a duplicate, merge it into the note
  that stays, or retire it with the note that replaces it.
- Change only the notes of this group, never anything in inbox/, review/,
  meta/ or archive/.
- Do not rewrite notes for style. Keep titles: retitle only a note whose
  title says nothing or something wrong.

What to do:
- Two notes state the same facts: merge the poorer into the fuller one.
- A newer note replaces what an older one says: retire the older one.
- A note still under imported/: move it to the folder it belongs in, one of
  the folders of this memory if one fits, else a new one with a short, plain
  name. This also holds when the notes of the group are not duplicates.
- A broken link: search for the note it means. If there is one, fix the link.
- Notes about the same subject that each say something of their own (another
  day, another part, another project) stay separate notes.
- Nothing of this applies: leave the group.

A person can undo each change, and the hub refuses a plan that would lose
something, so propose what makes the memory clearer. Give each reason in one
short, plain sentence that names what you saw in these notes, also when you
leave the group.

Operations (use the notes' permalinks):
- {"op": "merge", "source": P, "target": P, "reason": "..."} — carries the
  source's lines the target lacks into the target, then retires the source
- {"op": "retire", "target": P, "replaced_by": P, "reason": "..."}
- {"op": "move", "target": P, "folder": "people/clients", "reason": "..."}
- {"op": "retitle", "target": P, "title": "New title", "reason": "..."}
- {"op": "append", "target": P, "text": "- [fact] ...", "reason": "..."}
- {"op": "replace_body", "target": P, "body": "...", "reason": "..."} —
  only to fix a broken link or restructure; every fact line must survive

Answer with exactly one JSON object as the last thing you print, either
{"action": "plan", "operations": [...]} or
{"action": "leave", "reason": "why"}.
"""


def build_prompt(
    *,
    vault: str,
    purpose: str,
    group: CandidateGroup,
    notes: Sequence[Note],
    folders: Sequence[str],
    language: str | None = None,
) -> str:
    """The full prompt for one group."""
    parts = [
        ROLE_BLOCK,
        f"Memory: {vault} — {purpose}",
        "Why these notes were grouped: " + "; ".join(group.kinds),
    ]
    if folders:
        parts.append("Folders in this memory: " + ", ".join(folders))
    for note in notes:
        text = note.text
        if len(text) > NOTE_MAX_CHARS:
            text = text[:NOTE_MAX_CHARS] + "\n… (cut; read the note for the rest)"
        parts.append(
            f"--- note permalink={note.permalink or note.path} path={note.path} ---\n{text}"
        )
    parts.append(
        f"Write every reason in {LANGUAGES[language]}."
        if language in LANGUAGES
        else "Write every reason in the language of the notes."
    )
    parts.append("Now answer with the JSON plan.")
    return "\n\n".join(parts)


__all__ = ["LANGUAGES", "NOTE_MAX_CHARS", "PROMPT_VERSION", "ROLE_BLOCK", "build_prompt"]
