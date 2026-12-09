"""palaia administered over MCP (SPEC-703).

Admin tools let an AI app with the ``hub:admin`` scope do what the dashboard
does: change settings, run backups, install add-ons, manage connections.
Who may call them is decided in exactly one place,
:meth:`palaia_hub.admin.guard.AdminGuard.denial`; every call is written to
the admin journal (:mod:`palaia_hub.admin.journal`).
"""

from __future__ import annotations

from .catalog import ROUTE_EXCEPTIONS, build_catalog
from .guard import AdminCaller, AdminGuard
from .journal import AdminJournal, JournalEntry
from .tools import AdminToolkit, AdminToolSpec

__all__ = [
    "ROUTE_EXCEPTIONS",
    "AdminCaller",
    "AdminGuard",
    "AdminJournal",
    "AdminToolSpec",
    "AdminToolkit",
    "JournalEntry",
    "build_catalog",
]
