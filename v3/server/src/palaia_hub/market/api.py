"""``/api/market`` — the merged marketplace REST surface (SPEC-303
deliverable #4): the one place the dashboard (SPEC-304) reads add-ons
from, regardless of which source produced them.
"""

from __future__ import annotations

from typing import cast, get_args

from fastapi import APIRouter, HTTPException
from pydantic import BaseModel

from ..i18n import define_messages
from .manual import ManualEntryError
from .models import ManualEntryCreate, MarketEntry, Provenance
from .official import OfficialCatalogStatus
from .service import MarketService, unknown_entry_message

#: The sources ``?source=`` may name.
SOURCES: tuple[str, ...] = get_args(Provenance)


class SearchResponse(BaseModel):
    entries: list[MarketEntry]
    stale: bool
    notes: dict[str, str]
    #: Where palaia's official add-ons come from (issue #409): loaded online,
    #: the last verified online copy, or the catalog bundled with the
    #: release, and why. ``null`` when the search left the curated source out.
    catalog: OfficialCatalogStatus | None = None


class RefreshResponse(BaseModel):
    status: str
    #: Where palaia's official add-ons come from after the refresh.
    catalog: OfficialCatalogStatus | None = None


_T = define_messages(
    "market_api",
    {
        "en": {
            "unknown_source": (
                "palaia's marketplace has no source {source!r}. It lists "
                "palaia's official add-ons and the reviewed list this server follows "
                "(source 'curated') and servers added here by hand (source 'manual'); "
                "it does not offer servers from the public MCP registry."
            ),
            "manual_exists": "a manual entry with id {entry_id!r} already exists",
        },
        "de": {
            "unknown_source": (
                "Der Marktplatz von palaia hat keine Quelle {source!r}. Er listet die "
                "offiziellen Add-ons von palaia und die geprüfte Liste, der dieser Server "
                "folgt (Quelle 'curated'), sowie von Hand hinzugefügte Server (Quelle "
                "'manual'); Server aus der öffentlichen MCP-Registry bietet er nicht an."
            ),
            "manual_exists": "Es gibt schon einen manuellen Eintrag mit der ID {entry_id!r}.",
        },
        "es": {
            "unknown_source": (
                "El mercado de palaia no tiene la fuente {source!r}. Lista los complementos "
                "oficiales de palaia y la lista revisada que sigue este servidor (fuente "
                "'curated'), además de los servidores añadidos a mano (fuente 'manual'); no "
                "ofrece servidores del registro público de MCP."
            ),
            "manual_exists": "Ya existe una entrada manual con el id {entry_id!r}.",
        },
        "fr": {
            "unknown_source": (
                "La place de marché de palaia n'a pas de source {source!r}. Elle liste les "
                "modules officiels de palaia et la liste vérifiée que suit ce serveur (source "
                "'curated'), ainsi que les serveurs ajoutés à la main (source 'manual') ; elle "
                "ne propose pas de serveurs du registre MCP public."
            ),
            "manual_exists": "Une entrée manuelle avec l'identifiant {entry_id!r} existe déjà.",
        },
        "it": {
            "unknown_source": (
                "Il marketplace di palaia non ha la fonte {source!r}. Elenca i componenti "
                "ufficiali di palaia e l'elenco verificato che questo server segue (fonte "
                "'curated'), oltre ai server aggiunti a mano (fonte 'manual'); non offre "
                "server del registro MCP pubblico."
            ),
            "manual_exists": "Esiste già una voce manuale con l'id {entry_id!r}.",
        },
    },
)


def build_market_router(service: MarketService) -> APIRouter:
    router = APIRouter(prefix="/api/market", tags=["market"])

    @router.get("/search", response_model=SearchResponse)
    async def search(q: str = "", source: str | None = None) -> SearchResponse:
        if source is not None and source not in SOURCES:
            # A plain refusal instead of a schema error: `registry` was a
            # source until rc16 (owner decision 2026-12-12, SPEC-303).
            raise HTTPException(status_code=400, detail=_T("unknown_source", source=source))
        result = await service.search(q, source=cast(Provenance | None, source))
        return SearchResponse(
            entries=list(result.entries),
            stale=result.stale,
            notes=result.notes,
            catalog=result.catalog,
        )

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
            raise HTTPException(
                status_code=409, detail=_T("manual_exists", entry_id=payload.id)
            ) from exc

    @router.post("/curated/refresh", status_code=202, response_model=RefreshResponse)
    async def refresh_curated_index() -> RefreshResponse:
        result = await service.refresh_curated_index()
        return RefreshResponse(status="refreshed", catalog=result.catalog)

    return router


__all__ = ["SOURCES", "RefreshResponse", "SearchResponse", "build_market_router"]
