"""Finish interrupted changes before the hub reads any state (SPEC-707).

``palaia serve`` calls :func:`recover_home` first, before ``config.yaml``
is loaded: a change that a process end interrupted is undone — every part
together — or, if it had reached its commit point, completed.

A part that is not a file (a database row, a running container) is undone
by the handler its area registers with :func:`register_undo`; the area
module is imported by :func:`recover_home` so its handlers are there.
"""

from __future__ import annotations

import importlib
from collections.abc import Callable, Mapping
from pathlib import Path
from typing import Any

from .txn import UndoHandler, recover

#: Undo handlers by part kind: receive the hub home and the recorded data.
#: Handlers must be idempotent: a power cut during the undo runs it again.
_UNDO: dict[str, Callable[[Path, Mapping[str, Any]], None]] = {}

#: Modules that register undo handlers, imported before recovery.
_AREAS: tuple[str, ...] = ("palaia_hub.vault.registry",)


def register_undo(kind: str, handler: Callable[[Path, Mapping[str, Any]], None]) -> None:
    """Register how a recorded part of ``kind`` is undone at the start."""
    _UNDO[kind] = handler


def handlers_for(home: Path) -> dict[str, UndoHandler]:
    """The registered undo handlers, bound to ``home``."""
    for module in _AREAS:
        importlib.import_module(module)

    def bind(handler: Callable[[Path, Mapping[str, Any]], None]) -> UndoHandler:
        return lambda data: handler(home, data)

    return {kind: bind(handler) for kind, handler in _UNDO.items()}


def recover_home(home: Path) -> list[str]:
    """Finish or undo every interrupted change under ``home``."""
    return recover(home, handlers_for(home))


__all__ = ["handlers_for", "recover_home", "register_undo"]
