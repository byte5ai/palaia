"""The ``palaia`` commands' side of consolidation (SPEC-702).

``palaia import`` asks SPEC-702's question before it writes; ``palaia
consolidate <memory>`` starts a run, changes the setting, lists runs or
undoes one. A command does not run the model itself: the hub does. It
leaves its request in the consolidation store, and the hub's next schedule
tick (within a minute) starts the run, with the model from Settings > Model.
"""

from __future__ import annotations

import sys
from collections.abc import Callable
from pathlib import Path
from typing import TextIO

from ..vault.registry import VaultRegistry
from .models import IMPORT_ANSWERS, ConsolidationSettings, RunRecord
from .service import AFTER_IMPORT_STATE, RUN_REQUEST_STATE, unanswered_message
from .store import ConsolidationStore

QUESTION = (
    "Should palaia tidy this memory up after the import (merge duplicates, file "
    "imported notes where they belong, mark outdated notes as superseded)? Nothing "
    "is deleted and every change can be undone."
)
CHOICES = (
    ("off", "no, leave the imported notes as they are"),
    ("suggest", "suggest changes for me to approve"),
    ("auto", "tidy up automatically"),
)


class ConsolidationCliError(RuntimeError):
    """A command cannot go on; the message says what to do."""


def hub_memory_for(vault_root: str | Path, home: Path) -> str | None:
    """The hub memory whose folder is ``vault_root``, or ``None`` for a
    folder this hub does not serve (consolidation is the hub's)."""
    target = Path(vault_root).expanduser().resolve()
    try:
        records = VaultRegistry(home).records()
    except Exception:  # noqa: BLE001 - no registry: not a hub memory
        return None
    for record in records:
        if Path(record.path).expanduser().resolve() == target:
            return record.name
    return None


def ask_import_answer(
    store: ConsolidationStore,
    memory: str,
    answer: str | None,
    *,
    interactive: bool,
    prompt: Callable[[str], str] = input,
    out: TextIO = sys.stdout,
) -> str | None:
    """The import's answer: the flag, else asked on a terminal while the
    memory is unset; a non-interactive run refuses without it."""
    settings = store.settings(memory)
    if answer is not None:
        return answer
    if settings.answered:
        return None
    if not interactive:
        raise ConsolidationCliError(
            unanswered_message(memory)
            .render("en")
            .replace(
                "pass the answer as consolidation",
                "pass it as --consolidate off|suggest|auto",
            )
        )
    print(QUESTION, file=out)
    for number, (value, text) in enumerate(CHOICES, start=1):
        print(f"  {number}) {value}: {text}", file=out)
    while True:
        reply = prompt("Your choice [1-3]: ").strip().lower()
        for number, (value, _text) in enumerate(CHOICES, start=1):
            if reply in (str(number), value):
                return value
        print("Please answer 1, 2 or 3.", file=out)


def record_import(store: ConsolidationStore, memory: str, answer: str | None) -> bool:
    """After the import: an unset memory takes the answer as its setting,
    and the hub is asked to run. True when a run will follow."""
    settings = store.settings(memory)
    if answer is not None and not settings.answered:
        settings = settings.model_copy(update={"mode": answer, "after_import": answer != "off"})
        store.save_settings(memory, settings)
    runs = answer in ("suggest", "auto") or (
        answer is None and settings.runs and settings.after_import
    )
    if runs:
        store.set_state(memory, AFTER_IMPORT_STATE, answer or "")
    return runs


def request_run(store: ConsolidationStore, memory: str) -> None:
    """``palaia consolidate <memory>``: the hub runs it at its next tick."""
    settings = store.settings(memory)
    if not settings.runs:
        state = "not set" if settings.mode == "unset" else "off"
        raise ConsolidationCliError(
            f"consolidation of {memory!r} is {state}. Fix: choose it with "
            f"`palaia consolidate {memory} --mode suggest` (or auto), or in the "
            "dashboard under Memories > Consolidation."
        )
    store.set_state(memory, RUN_REQUEST_STATE, "")


def set_mode(store: ConsolidationStore, memory: str, mode: str) -> ConsolidationSettings:
    settings = store.settings(memory).model_copy(update={"mode": mode})
    store.save_settings(memory, settings)
    return settings


def run_line(run: RunRecord) -> str:
    """One run, as ``palaia consolidate --runs`` prints it."""
    when = run.started_at[:16].replace("T", " ")
    text = f"{run.id}  {when}  {run.trigger:<8} {run.mode:<7} {run.state:<9} {run.summary}"
    if run.error:
        text += f" ({run.error})"
    return text


__all__ = [
    "CHOICES",
    "IMPORT_ANSWERS",
    "QUESTION",
    "ConsolidationCliError",
    "ask_import_answer",
    "hub_memory_for",
    "record_import",
    "request_run",
    "run_line",
    "set_mode",
]
