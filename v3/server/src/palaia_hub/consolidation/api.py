"""The dashboard's consolidation routes (SPEC-702 deliverable 5).

* ``GET``/``PUT /api/vaults/{vault}/consolidation`` — a memory's settings
  and status (whether a run is going, which model judges, why runs pause,
  the last run).
* ``POST /api/vaults/{vault}/consolidation/run`` — run now (202); refused
  with 409 while the memory's mode is ``off`` or not set, or a run is going.
* ``GET /api/vaults/{vault}/consolidation/runs`` — the journal, newest first.
* ``GET /api/consolidation/runs/{run}`` — one run with its changes.
* ``POST /api/consolidation/runs/{run}/undo`` and
  ``…/changes/{index}/undo`` — undo; 409 when a later edit is in the way,
  and then nothing was changed.
"""

from __future__ import annotations

from typing import Any

from fastapi import APIRouter, HTTPException

from .apply import UndoRefused
from .models import ConsolidationSettings, RunRecord
from .service import ConsolidationRefused, ConsolidationService, UnknownRun
from .texts import TEXTS


def build_consolidation_router(service: ConsolidationService) -> APIRouter:
    router = APIRouter()

    def _known(vault: str) -> None:
        if vault not in set(service.vault_names()):
            raise HTTPException(status_code=404, detail=TEXTS("no_memory", vault=vault))

    @router.get("/api/vaults/{vault}/consolidation")
    async def get_status(vault: str) -> dict[str, Any]:
        _known(vault)
        return service.status(vault)

    @router.put("/api/vaults/{vault}/consolidation")
    async def put_settings(vault: str, settings: ConsolidationSettings) -> dict[str, Any]:
        _known(vault)
        try:
            service.update_settings(vault, settings)
        except ValueError as exc:
            raise HTTPException(status_code=400, detail=str(exc)) from exc
        return service.status(vault)

    @router.post("/api/vaults/{vault}/consolidation/run", status_code=202)
    async def run_now(vault: str) -> dict[str, Any]:
        _known(vault)
        try:
            run = await service.start(vault, "manual")
        except ConsolidationRefused as exc:
            raise HTTPException(status_code=409, detail=str(exc)) from exc
        return run.model_dump()

    @router.get("/api/vaults/{vault}/consolidation/runs")
    async def list_runs(vault: str, limit: int = 20) -> list[dict[str, Any]]:
        _known(vault)
        return [run.model_dump() for run in service.runs(vault, limit=max(1, min(limit, 200)))]

    def _run(run_id: str) -> RunRecord:
        try:
            return service.run_record(run_id)
        except UnknownRun as exc:
            raise HTTPException(status_code=404, detail=str(exc)) from exc

    @router.get("/api/consolidation/runs/{run_id}")
    async def get_run(run_id: str) -> dict[str, Any]:
        return _run(run_id).model_dump()

    @router.post("/api/consolidation/runs/{run_id}/undo")
    async def undo_run(run_id: str) -> dict[str, Any]:
        _run(run_id)
        try:
            return (await service.undo_run(run_id)).model_dump()
        except UndoRefused as exc:
            raise HTTPException(status_code=409, detail=str(exc)) from exc

    @router.post("/api/consolidation/runs/{run_id}/changes/{index}/undo")
    async def undo_change(run_id: str, index: int) -> dict[str, Any]:
        _run(run_id)
        try:
            return (await service.undo_change(run_id, index)).model_dump()
        except UnknownRun as exc:
            raise HTTPException(status_code=404, detail=str(exc)) from exc
        except UndoRefused as exc:
            raise HTTPException(status_code=409, detail=str(exc)) from exc

    return router


__all__ = ["build_consolidation_router"]
