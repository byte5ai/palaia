"""The dashboard's consolidation routes (SPEC-702 deliverable 5).

* ``GET``/``PUT /api/vaults/{vault}/consolidation`` — a memory's settings
  and status (whether a run is going, which model judges, why runs pause,
  the last run).
* ``POST /api/vaults/{vault}/consolidation/run`` — run now (202); refused
  with 409 while the memory's mode is ``off`` or not set, or a run is going.
* ``GET /api/vaults/{vault}/consolidation/runs`` — the journal, newest first.
* ``GET /api/consolidation/runs/{run}`` — one run with its changes and the
  groups it left as they were, with the reason.
* ``POST /api/consolidation/runs/{run}/undo`` and
  ``…/changes/{index}/undo`` — undo; 409 when a later edit is in the way,
  and then nothing was changed.
"""

from __future__ import annotations

from typing import Any

from fastapi import APIRouter, HTTPException, Request

from ..i18n import current_locale, text_from_json
from .apply import UndoRefused
from .models import ConsolidationSettings, RunRecord
from .service import ConsolidationRefused, ConsolidationService, UnknownRun
from .texts import TEXTS, said_model


def _say(out: dict[str, Any], field: str) -> None:
    """Put ``field`` into the language of the request, when its key is known."""
    text = text_from_json(out.pop(f"{field}_text", None))
    if text is not None:
        out[field] = str(text)


def _run_out(run: RunRecord) -> dict[str, Any]:
    out = run.model_dump()
    _say(out, "error")
    for change in out["changes"]:
        _say(change, "summary")
    if out.get("model"):
        out["model"] = said_model(out["model"])
    return out


def _status_out(status: dict[str, Any]) -> dict[str, Any]:
    """The status with the models named in the language of the request."""
    last = status["last_run"]
    if last:
        _say(last, "error")
    return {
        **status,
        "model_label": said_model(status["model_label"]),
        "runner_options": [
            {**option, "label": said_model(option["label"])} for option in status["runner_options"]
        ],
        "last_run": {**last, "model": said_model(last["model"])}
        if last and last.get("model")
        else last,
    }


def build_consolidation_router(service: ConsolidationService) -> APIRouter:
    router = APIRouter()

    def _known(vault: str) -> None:
        if vault not in set(service.vault_names()):
            raise HTTPException(status_code=404, detail=TEXTS("no_memory", vault=vault))

    def _remember_language(vault: str, request: Request) -> None:
        # Only a browser says one; an AI app's call leaves it as it is.
        if request.headers.get("accept-language"):
            service.speak(vault, current_locale())

    @router.get("/api/vaults/{vault}/consolidation")
    async def get_status(vault: str) -> dict[str, Any]:
        _known(vault)
        return _status_out(service.status(vault))

    @router.put("/api/vaults/{vault}/consolidation")
    async def put_settings(
        vault: str, settings: ConsolidationSettings, request: Request
    ) -> dict[str, Any]:
        _known(vault)
        _remember_language(vault, request)
        try:
            service.update_settings(vault, settings)
        except ValueError as exc:
            raise HTTPException(status_code=400, detail=str(exc)) from exc
        return _status_out(service.status(vault))

    @router.post("/api/vaults/{vault}/consolidation/run", status_code=202)
    async def run_now(vault: str, request: Request) -> dict[str, Any]:
        _known(vault)
        _remember_language(vault, request)
        try:
            run = await service.start(vault, "manual")
        except ConsolidationRefused as exc:
            raise HTTPException(status_code=409, detail=str(exc)) from exc
        return _run_out(run)

    @router.get("/api/vaults/{vault}/consolidation/runs")
    async def list_runs(vault: str, limit: int = 20) -> list[dict[str, Any]]:
        _known(vault)
        return [_run_out(run) for run in service.runs(vault, limit=max(1, min(limit, 200)))]

    def _run(run_id: str) -> RunRecord:
        try:
            return service.run_record(run_id)
        except UnknownRun as exc:
            raise HTTPException(status_code=404, detail=str(exc)) from exc

    @router.get("/api/consolidation/runs/{run_id}")
    async def get_run(run_id: str) -> dict[str, Any]:
        return _run_out(_run(run_id))

    @router.post("/api/consolidation/runs/{run_id}/undo")
    async def undo_run(run_id: str) -> dict[str, Any]:
        _run(run_id)
        try:
            return _run_out(await service.undo_run(run_id))
        except UndoRefused as exc:
            raise HTTPException(status_code=409, detail=str(exc)) from exc

    @router.post("/api/consolidation/runs/{run_id}/changes/{index}/undo")
    async def undo_change(run_id: str, index: int) -> dict[str, Any]:
        _run(run_id)
        try:
            return _run_out(await service.undo_change(run_id, index))
        except UnknownRun as exc:
            raise HTTPException(status_code=404, detail=str(exc)) from exc
        except UndoRefused as exc:
            raise HTTPException(status_code=409, detail=str(exc)) from exc

    return router


__all__ = ["build_consolidation_router"]
