"""Agent targets: hand work to outside agents and services (issue #1103).

See :mod:`palaia_hub.targets.models` for the target kinds,
:mod:`palaia_hub.targets.service` for how a call is made, and
``v3/docs/targets.md`` for the owner's view.
"""

from __future__ import annotations

from .framing import Forward, frame
from .ledger import LEDGER_RELATIVE_PATH, TargetLedger
from .models import KindInfo, TargetConfig, TargetInfo
from .routes import build_targets_router
from .service import CallResult, TargetService
from .store import TargetError, TargetNotFoundError, TargetStore

__all__ = [
    "LEDGER_RELATIVE_PATH",
    "CallResult",
    "Forward",
    "KindInfo",
    "TargetConfig",
    "TargetError",
    "TargetInfo",
    "TargetLedger",
    "TargetNotFoundError",
    "TargetService",
    "TargetStore",
    "build_targets_router",
    "frame",
]
