"""``/api/market`` — the merged marketplace REST surface (SPEC-303
deliverable #4): the one place the dashboard (SPEC-304) reads add-ons
from, regardless of which source produced them.
"""

from __future__ import annotations

from typing import Any, cast, get_args

from fastapi import APIRouter, HTTPException
from pydantic import BaseModel

from .manual import ManualEntryError
from .models import ManualEntryCreate, MarketEntry, Provenance
from .service import MarketService, unknown_entry_message

#: The sources ``?source=`` may name.
SOURCES: tuple[str, ...] = get_args(Provenance)


class SearchResponse(BaseModel):
    entries: list[MarketEntry]
    stale: bool
    notes: dict[str, str]


def build_market_router(service: MarketService) -> APIRouter:
    router = APIRouter(prefix="/api/market", tags=["market"])

    @router.get("/search", response_model=SearchResponse)
    async def search(q: str = "", source: str | None = None) -> SearchResponse:
        if source is not None and source not in SOURCES:
            # A plain refusal instead of a schema error: `registry` was a
            # source until rc16 (owner decision 2026-12-12, SPEC-303).
            raise HTTPException(
                status_code=400,
                detail=f"palaia's marketplace has no source {source!r}. It lists "
                "palaia's official add-ons and the reviewed list this server follows "
                "(source 'curated') and servers added here by hand (source 'manual'); "
                "it does not offer servers from the public MCP registry.",
            )
        result = await service.search(q, source=cast(Provenance | None, source))
        return SearchResponse(entries=list(result.entries), stale=result.stale, notes=result.notes)

    @router.get("/entry/{entry_id:path}", response_model=MarketEntry)
    async def get_entry(entry_id: str) -> MarketEntry:
        entry = await service.get_entry(entry_id)
        if entry is None:
            raise HTTPException(status_code=404, detail=unknown_entry_message(entry_id))
        return entry

    @router.post("/manual", response_model=MarketEntry, status_code=201)
    async def create_manual_entry(payload: ManualEntryCreate) -> MarketEntry:
        try:
            return service.add_manual_entry(payload)
        except ManualEntryError as exc:
            raise HTTPException(status_code=409, detail=str(exc)) from exc

    @router.post("/curated/refresh", status_code=202)
    async def refresh_curated_index() -> dict[str, Any]:
        await service.refresh_curated_index()
        return {"status": "refreshed"}

    return router


__all__ = ["SOURCES", "SearchResponse", "build_market_router"]
