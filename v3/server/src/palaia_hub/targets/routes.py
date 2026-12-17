"""REST surface for agent targets (issue #1103), mounted at ``/api/targets``.

Every response carries secret *names* only. A target in use by an
automation or a Telegram rule cannot be deleted; the refusal names who uses
it.
"""

from __future__ import annotations

from collections.abc import Callable
from typing import Any

from fastapi import APIRouter, HTTPException
from pydantic import BaseModel, ConfigDict, Field

from ..i18n import define_messages
from .models import KindInfo, TargetConfig, TargetInfo
from .service import TargetService
from .store import TargetError, TargetNotFoundError

#: Who uses a target: one plain-language line per automation or rule.
UsersOf = Callable[[str], list[str]]


class TargetRequest(BaseModel):
    """A target to create, or what one becomes."""

    model_config = ConfigDict(extra="forbid")

    target: TargetConfig


class SetEnabledRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    enabled: bool


class TestRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    #: What to send. Empty sends palaia's own short test message.
    text: str = Field("", max_length=4000)


_T = define_messages(
    "targets_routes",
    {
        "en": {
            "in_use": (
                "target {name!r} is still used by: {users}. Fix: point those at another "
                "target, or remove them, first."
            ),
        },
        "de": {
            "in_use": (
                "Das Ziel {name!r} wird noch genutzt von: {users}. Lösung: Richte diese zuerst "
                "auf ein anderes Ziel oder entferne sie."
            ),
        },
        "es": {
            "in_use": (
                "El destino {name!r} aún lo usan: {users}. Solución: apúntalos antes a otro "
                "destino o quítalos."
            ),
        },
        "fr": {
            "in_use": (
                "La cible {name!r} est encore utilisée par : {users}. Solution : dirige-les "
                "d'abord vers une autre cible, ou retire-les."
            ),
        },
        "it": {
            "in_use": (
                "La destinazione {name!r} è ancora usata da: {users}. Soluzione: prima "
                "indirizzali verso un'altra destinazione o rimuovili."
            ),
        },
    },
)


def build_targets_router(service: TargetService, *, users_of: UsersOf | None = None) -> APIRouter:
    router = APIRouter(prefix="/api/targets", tags=["targets"])
    store = service.store

    def not_found(exc: TargetError) -> HTTPException:
        return HTTPException(status_code=404, detail=str(exc))

    @router.get("", response_model=list[TargetInfo])
    async def list_targets() -> list[TargetInfo]:
        return [service.info(t) for t in store.records()]

    @router.get("/kinds", response_model=list[KindInfo])
    async def kinds() -> list[KindInfo]:
        return service.kinds()

    @router.get("/{name}", response_model=TargetInfo)
    async def get_target(name: str) -> TargetInfo:
        try:
            return service.info(store.require(name))
        except TargetNotFoundError as exc:
            raise not_found(exc) from exc

    @router.post("", response_model=TargetInfo)
    async def create_target(body: TargetRequest) -> TargetInfo:
        try:
            return service.info(store.create(body.target))
        except TargetError as exc:
            raise HTTPException(status_code=400, detail=str(exc)) from exc

    @router.put("/{name}", response_model=TargetInfo)
    async def replace_target(name: str, body: TargetRequest) -> TargetInfo:
        try:
            record = store.replace(name, body.target)
        except TargetNotFoundError as exc:
            raise not_found(exc) from exc
        except TargetError as exc:
            raise HTTPException(status_code=400, detail=str(exc)) from exc
        # A target pointed somewhere else must not continue the sessions it
        # kept for the old agent.
        service.ledger.forget_target(name)
        return service.info(record)

    @router.patch("/{name}", response_model=TargetInfo)
    async def set_enabled(name: str, body: SetEnabledRequest) -> TargetInfo:
        try:
            return service.info(store.set_enabled(name, body.enabled))
        except TargetNotFoundError as exc:
            raise not_found(exc) from exc

    @router.delete("/{name}", status_code=204)
    async def delete_target(name: str) -> None:
        try:
            store.require(name)
        except TargetNotFoundError as exc:
            raise not_found(exc) from exc
        users = users_of(name) if users_of is not None else []
        if users:
            raise HTTPException(
                status_code=409, detail=_T("in_use", name=name, users="; ".join(users))
            )
        store.delete(name)
        service.ledger.forget_target(name)

    @router.post("/{name}/test")
    async def test_target(name: str, body: TestRequest) -> dict[str, Any]:
        try:
            store.require(name)
        except TargetNotFoundError as exc:
            raise not_found(exc) from exc
        result = await service.test(name, body.text)
        return result.as_json()

    return router


__all__ = [
    "SetEnabledRequest",
    "TargetRequest",
    "TestRequest",
    "UsersOf",
    "build_targets_router",
]
