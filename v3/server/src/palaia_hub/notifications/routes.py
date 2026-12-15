"""REST surface for the notification center (SPEC-307 deliverable #1).

Mounted at ``/api/notifications`` by :func:`palaia_hub.app.create_app` when
given a ``notification_store`` — same opt-in posture as ``/api/hooks``: no
per-request auth of its own, protected by the operating mode's network
topology.
"""

from __future__ import annotations

from fastapi import APIRouter, HTTPException

from ..i18n import define_messages
from .models import NotificationRecord
from .store import NotificationStore

_T = define_messages(
    "notifications.routes",
    {
        "en": {
            "no_notification": "no notification with id {notification_id!r}",
        },
        "de": {
            "no_notification": "Es gibt keine Benachrichtigung mit der ID {notification_id!r}.",
        },
        "es": {
            "no_notification": "No hay ninguna notificación con el id {notification_id!r}.",
        },
        "fr": {
            "no_notification": "Aucune notification n'a l'identifiant {notification_id!r}.",
        },
        "it": {
            "no_notification": "Nessuna notifica ha l'id {notification_id!r}.",
        },
    },
)


def build_notifications_router(store: NotificationStore) -> APIRouter:
    router = APIRouter(prefix="/api/notifications", tags=["notifications"])

    @router.get("", response_model=list[NotificationRecord])
    async def list_notifications(unread_only: bool = False) -> list[NotificationRecord]:
        return store.list(unread_only=unread_only)

    @router.get("/unread_count")
    async def unread_count() -> dict[str, int]:
        return {"count": store.unread_count()}

    @router.post("/{notification_id}/read", response_model=NotificationRecord)
    async def mark_read(notification_id: int) -> NotificationRecord:
        record = store.mark_read(notification_id)
        if record is None:
            raise HTTPException(
                status_code=404, detail=_T("no_notification", notification_id=notification_id)
            )
        return record

    @router.post("/read_all")
    async def mark_all_read() -> dict[str, str]:
        store.mark_all_read()
        return {"status": "ok"}

    return router


__all__ = ["build_notifications_router"]
