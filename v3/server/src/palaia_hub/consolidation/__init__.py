"""Memory consolidation (SPEC-702): keep a memory tidy, optionally automatically.

A run finds candidate groups in the hub without a model
(:mod:`~palaia_hub.consolidation.candidates`), asks the chosen model for a
typed plan per group through a read-only profile
(:mod:`~palaia_hub.consolidation.profile`, :mod:`~palaia_hub.consolidation.prompt`),
checks every plan in plain code (:mod:`~palaia_hub.consolidation.checks`)
and applies it with a journal that undo works from
(:mod:`~palaia_hub.consolidation.apply`) — or, in ``suggest`` mode, writes
a ``review/`` proposal instead. Whether and when that happens is each
memory's setting, and a memory nobody answered for (``unset``) is never
touched (:mod:`~palaia_hub.consolidation.service`).
"""

from __future__ import annotations

from .models import (
    IMPORT_ANSWERS,
    ConsolidationPlan,
    ConsolidationSettings,
    ImportAnswer,
    Mode,
    RunRecord,
)
from .store import ConsolidationStore

__all__ = [
    "IMPORT_ANSWERS",
    "ConsolidationPlan",
    "ConsolidationSettings",
    "ConsolidationStore",
    "ImportAnswer",
    "Mode",
    "RunRecord",
]
