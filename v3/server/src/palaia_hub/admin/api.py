"""``GET /api/admin/journal``: what AI apps did as palaia's admin (SPEC-703).

The dashboard's Settings › Activity reads it. Behind the admin session gate
like every other ``/api/`` route; nothing in the journal is a secret
(:mod:`palaia_hub.admin.journal` hides them before writing).
"""

from __future__ import annotations

from fastapi import APIRouter, Query
from pydantic import BaseModel, ConfigDict

from .journal import AdminJournal, JournalEntry

JOURNAL_PATH = "/api/admin/journal"


class JournalPage(BaseModel):
    model_config = ConfigDict(extra="forbid")

    entries: list[JournalEntry]
    #: The id to pass as ``before`` for the next older page; ``None`` at the end.
    next_before: int | None


def build_admin_journal_router(journal: AdminJournal) -> APIRouter:
    router = APIRouter(tags=["admin"])

    @router.get(JOURNAL_PATH, response_model=JournalPage)
    async def admin_journal(
        limit: int = Query(default=50, ge=1, le=500),
        before: int | None = Query(default=None, ge=1),
    ) -> JournalPage:
        entries = journal.entries(limit=limit, before=before)
        next_before = entries[-1].id if len(entries) == limit else None
        return JournalPage(entries=entries, next_before=next_before)

    return router


__all__ = ["JOURNAL_PATH", "JournalPage", "build_admin_journal_router"]
