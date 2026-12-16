"""The dashboard's update routes (SPEC-501 deliverables #3/#4 and the
amendment of 2026-12-09): check, channel, update button, progress.

All of them sit under ``/api/*`` and so behind the admin session gate
(:mod:`palaia_hub.admin_session`) like every other settings route,
including its CSRF check on ``PUT``/``POST``. The work is done by
:class:`palaia_hub.update_service.UpdateService`, which the admin tools over
MCP (SPEC-703) share.
"""

from __future__ import annotations

from typing import Literal

from fastapi import APIRouter, HTTPException
from pydantic import BaseModel, ConfigDict

from .update import Channel, ChannelTag, UpdateCheckResult, UpdateState
from .update_service import (
    UpdateChannel,
    UpdateInstallError,
    UpdaterKind,
    UpdateRunState,
    UpdateService,
)


class UpdateGuidanceOut(BaseModel):
    """How to install the update where palaia has no update button (issue
    #822): ``command`` — run ``commands`` (one block, copied as one);
    ``store`` — the app store updates it; ``link`` — read ``docs_url``."""

    kind: Literal["store", "command", "link"]
    message: str
    commands: list[str]
    #: The docs section on updating, for every kind.
    docs_url: str
    #: What to run in Windows PowerShell instead of ``commands``, where
    #: those need a Unix shell; empty where ``commands`` run there too.
    windows_commands: list[str] = []


class UpdateCheckOut(BaseModel):
    """``GET /api/update/check``: "up to date", "update available" or
    "could not check" — never an error page (this hub might be offline)."""

    state: UpdateState
    #: The channel compared against: the update channel, or ``edge`` for
    #: an edge image (never version-checked).
    channel: Channel
    #: The channel baked into this image.
    image_channel: Channel
    current_version: str
    latest_version: str | None
    #: Which published tag ``latest_version`` came from.
    latest_tag: ChannelTag | None
    checked_at: float
    deployment: str
    #: Why there is no answer (``cannot_check``) or no release yet.
    reason: str | None
    guidance: UpdateGuidanceOut
    #: Whether *Update now* can work on this install (a host updater).
    updater_present: bool


class UpdaterOut(BaseModel):
    kind: UpdaterKind
    updater_version: int | None


class PendingRequestOut(BaseModel):
    request_id: str | None
    version: str | None
    requested_at: str | None
    #: ``True`` once the updater has picked the request up.
    taken: bool


class UpdateRunOut(BaseModel):
    """The host updater's ``update-status.json``, as the contract shapes it."""

    request_id: str | None
    state: UpdateRunState
    version: str | None
    from_version: str | None
    message: str | None
    log_tail: list[str]
    started_at: str | None
    finished_at: str | None


class UpdateStatusOut(BaseModel):
    """``GET /api/update/status``: everything Settings › Updates shows
    besides the check itself."""

    current_version: str
    update_channel: UpdateChannel
    image_channel: Channel
    deployment: str
    #: ``None`` when this install has no host updater.
    updater: UpdaterOut | None
    #: A request the updater has not finished yet.
    pending: PendingRequestOut | None
    #: The last update run the updater reported, if any.
    last_run: UpdateRunOut | None


class UpdateChannelIn(BaseModel):
    model_config = ConfigDict(extra="forbid")

    update_channel: UpdateChannel


class UpdateInstallIn(BaseModel):
    model_config = ConfigDict(extra="forbid")

    version: str


class UpdateInstallOut(BaseModel):
    request_id: str
    version: str


def _check_out(result: UpdateCheckResult, service: UpdateService) -> UpdateCheckOut:
    return UpdateCheckOut(
        state=result.state,
        channel=result.channel,
        image_channel=service.image_channel,
        current_version=result.current_version,
        latest_version=result.latest_version,
        latest_tag=result.latest_tag,
        checked_at=result.checked_at,
        deployment=result.deployment,
        reason=result.reason,
        guidance=UpdateGuidanceOut(
            kind=result.guidance.kind,
            message=result.guidance.message,
            commands=list(result.guidance.commands),
            docs_url=result.guidance.docs_url,
            windows_commands=list(result.guidance.windows_commands),
        ),
        updater_present=service.updater_present(),
    )


def _status_out(service: UpdateService) -> UpdateStatusOut:
    updater = service.updater_info()
    pending = service.pending_request()
    last_run = service.status()
    return UpdateStatusOut(
        current_version=service.current_version,
        update_channel=service.get_channel(),
        image_channel=service.image_channel,
        deployment=service.deployment,
        updater=UpdaterOut(**updater) if updater is not None else None,
        pending=PendingRequestOut(**pending) if pending is not None else None,
        last_run=UpdateRunOut(**last_run) if last_run is not None else None,
    )


def build_update_router(service: UpdateService) -> APIRouter:
    router = APIRouter()

    @router.get("/api/update/check")
    async def update_check() -> UpdateCheckOut:
        """Check the registry now, on this hub's update channel. See
        :func:`palaia_hub.update.check_for_update` for what each state
        means and how the remote version is read."""
        return _check_out(await service.check(), service)

    @router.get("/api/update/status")
    async def update_status() -> UpdateStatusOut:
        """The update channel, the host updater (if any), a request it has
        not finished, and how the last update went — which survives the
        hub's own restart."""
        return _status_out(service)

    @router.put("/api/update/channel")
    async def update_channel(body: UpdateChannelIn) -> UpdateStatusOut:
        """Switch between "Releases only" (``stable``) and "Test versions
        too" (``beta``); the next check uses it, no restart needed."""
        service.set_channel(body.update_channel)
        return _status_out(service)

    @router.post("/api/update/install")
    async def update_install(body: UpdateInstallIn) -> UpdateInstallOut:
        """Ask the host updater to install ``version``. Checks the registry
        first, so only the update this hub offers right now is accepted.
        ``409`` with ``{"code", "message"}`` when it is refused."""
        await service.check()
        try:
            request_id = service.request_install(body.version)
        except UpdateInstallError as exc:
            raise HTTPException(
                status_code=409, detail={"code": exc.code, "message": str(exc)}
            ) from exc
        return UpdateInstallOut(request_id=request_id, version=body.version)

    return router


__all__ = [
    "UpdateChannelIn",
    "UpdateCheckOut",
    "UpdateInstallIn",
    "UpdateInstallOut",
    "UpdateStatusOut",
    "build_update_router",
]
