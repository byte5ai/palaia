"""REST surface for the automations editor (SPEC-307 deliverable #4).

Mounted at ``/api/automations`` by ``palaia_hub.app.create_app`` when given
an ``automation_store`` — same opt-in posture as ``/api/hooks``.
"""

from __future__ import annotations

from fastapi import APIRouter, HTTPException, Query
from pydantic import BaseModel, ConfigDict

from ..i18n import define_messages
from .dispatcher import ActionError, AutomationDispatcher
from .models import Action, AutomationInfo, ConditionClause, DeliveryLogEntry
from .outbox import MAX_PAGE, AutomationOutbox, DeliveryRow
from .store import AutomationError, AutomationNotFoundError, AutomationStore


class CreateAutomationRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    name: str
    trigger_event: str
    action: Action
    condition: list[ConditionClause] = []


class UpdateAutomationRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    name: str | None = None
    trigger_event: str | None = None
    action: Action | None = None
    condition: list[ConditionClause] | None = None


class SetEnabledRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    enabled: bool


class TestFireRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    data: dict[str, object] = {}


def _to_log_entry(row: DeliveryRow) -> DeliveryLogEntry:
    return DeliveryLogEntry(
        id=row.id,
        automation_id=row.automation_id,
        event_id=row.event_id,
        event_name=row.event_name,
        status=row.status,  # type: ignore[arg-type]
        attempts=row.attempts,
        last_error=row.last_error,
        created_at=row.created_at,
        test=row.test,
    )


_T = define_messages(
    "automations_routes",
    {
        "en": {
            "not_found": "no automation with id {automation_id!r}",
            "not_found_fix": (
                "no automation with id {automation_id!r}. Fix: check the id with list_info()."
            ),
        },
        "de": {
            "not_found": "Es gibt keine Automation mit der ID {automation_id!r}.",
            "not_found_fix": (
                "Es gibt keine Automation mit der ID {automation_id!r}. Prüf die ID mit "
                "list_info()."
            ),
        },
        "es": {
            "not_found": "No hay ninguna automatización con el id {automation_id!r}.",
            "not_found_fix": (
                "No hay ninguna automatización con el id {automation_id!r}. Comprueba el id "
                "con list_info()."
            ),
        },
        "fr": {
            "not_found": "Aucune automatisation avec l'identifiant {automation_id!r}.",
            "not_found_fix": (
                "Aucune automatisation avec l'identifiant {automation_id!r}. Vérifie "
                "l'identifiant avec list_info()."
            ),
        },
        "it": {
            "not_found": "Nessuna automazione con l'id {automation_id!r}.",
            "not_found_fix": (
                "Nessuna automazione con l'id {automation_id!r}. Controlla l'id con list_info()."
            ),
        },
    },
)


def build_automations_router(
    store: AutomationStore, outbox: AutomationOutbox, dispatcher: AutomationDispatcher
) -> APIRouter:
    router = APIRouter(prefix="/api/automations", tags=["automations"])

    @router.post("", response_model=AutomationInfo)
    async def create_automation(body: CreateAutomationRequest) -> AutomationInfo:
        try:
            return store.create(
                name=body.name,
                trigger_event=body.trigger_event,
                action=body.action,
                condition=body.condition,
            )
        except AutomationError as exc:
            raise HTTPException(status_code=400, detail=str(exc)) from exc

    @router.get("", response_model=list[AutomationInfo])
    async def list_automations() -> list[AutomationInfo]:
        return [
            info.model_copy(update={"failure": outbox.failure_of(info.id)})
            for info in store.list_info()
        ]

    @router.get("/{automation_id}", response_model=AutomationInfo)
    async def get_automation(automation_id: str) -> AutomationInfo:
        record = store.get(automation_id)
        if record is None:
            raise HTTPException(
                status_code=404, detail=_T("not_found", automation_id=automation_id)
            )
        return AutomationInfo.from_record(record)

    @router.put("/{automation_id}", response_model=AutomationInfo)
    async def update_automation(
        automation_id: str, body: UpdateAutomationRequest
    ) -> AutomationInfo:
        try:
            return store.update(
                automation_id,
                name=body.name,
                trigger_event=body.trigger_event,
                action=body.action,
                condition=body.condition,
            )
        except AutomationError as exc:
            if isinstance(exc, AutomationNotFoundError):
                raise HTTPException(
                    status_code=404, detail=_T("not_found_fix", automation_id=automation_id)
                ) from exc
            raise HTTPException(status_code=400, detail=str(exc)) from exc

    @router.patch("/{automation_id}", response_model=AutomationInfo)
    async def set_enabled(automation_id: str, body: SetEnabledRequest) -> AutomationInfo:
        try:
            return store.set_enabled(automation_id, body.enabled)
        except AutomationError as exc:
            raise HTTPException(
                status_code=404, detail=_T("not_found_fix", automation_id=automation_id)
            ) from exc

    @router.delete("/{automation_id}", status_code=204)
    async def delete_automation(automation_id: str) -> None:
        try:
            store.delete(automation_id)
        except AutomationError as exc:
            raise HTTPException(
                status_code=404, detail=_T("not_found_fix", automation_id=automation_id)
            ) from exc

    @router.get("/{automation_id}/deliveries", response_model=list[DeliveryLogEntry])
    async def deliveries(
        automation_id: str,
        limit: int = Query(100, ge=1, le=MAX_PAGE),
        before: int | None = Query(None, ge=1, description="page cursor: the last id seen"),
    ) -> list[DeliveryLogEntry]:
        """One page of the automation's delivery log, newest first (issue
        #339): ``limit`` rows, older than ``before`` when given."""
        if store.get(automation_id) is None:
            raise HTTPException(
                status_code=404, detail=_T("not_found", automation_id=automation_id)
            )
        rows = outbox.list_for_automation(automation_id, limit=limit, before_id=before)
        return [_to_log_entry(row) for row in rows]

    @router.post("/{automation_id}/test_fire", response_model=DeliveryLogEntry)
    async def test_fire(automation_id: str, body: TestFireRequest) -> DeliveryLogEntry:
        try:
            row = await dispatcher.test_fire(automation_id, body.data)
        except ActionError as exc:
            raise HTTPException(status_code=404, detail=str(exc)) from exc
        return _to_log_entry(row)

    return router


__all__ = ["build_automations_router"]
