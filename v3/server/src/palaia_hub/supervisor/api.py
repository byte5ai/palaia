"""The supervisor's control API (ADR-008 Decision 2/3).

Served only on a unix socket in the volume the hub and the supervisor
share, and only to a caller presenting the token from that volume. The
API knows add-ons, not containers: its bodies are
:class:`~palaia_hub.supervisor.policy.AddonSpec` and nothing else, so it
cannot express privileged mode, host paths, devices, host namespaces or
published ports. The one other container it runs, the route gateway
(SPEC-709), takes only a configuration it passes on unread.
"""

from __future__ import annotations

import hmac
from typing import Annotated, Any

from fastapi import Depends, FastAPI, Header, HTTPException, Query, Request
from fastapi.responses import JSONResponse
from pydantic import BaseModel, ConfigDict, Field, field_validator

from .docker_api import DockerAPIError
from .policy import (
    IMAGE_PATTERN,
    PINNED_IMAGE_PATTERN,
    VOLUME_ID_PATTERN,
    VOLUME_OWNER_MAX,
    AddonSpec,
    JobResult,
    JobSpec,
    PolicyError,
    gateway_config_json,
)
from .service import (
    IMAGE_PULL_FAILED,
    AddonStatus,
    AddonSupervisor,
    ContainerIdentity,
    DataVolume,
    ImagePullError,
    MemoryReport,
    RouteGatewayStatus,
    SupervisorInfo,
)


class ResolveRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    image: str

    @field_validator("image")
    @classmethod
    def _image(cls, value: str) -> str:
        if not IMAGE_PATTERN.match(value):
            raise ValueError("not an image reference")
        return value


class ResolveResponse(BaseModel):
    model_config = ConfigDict(extra="forbid")

    image: str


class LogsResponse(BaseModel):
    model_config = ConfigDict(extra="forbid")

    logs: str


class HealthOutputOut(BaseModel):
    model_config = ConfigDict(extra="forbid")

    output: str | None


class RouteRequest(BaseModel):
    """``PUT /v1/route``: the route gateway's configuration (SPEC-709), or
    ``null`` to remove it. The supervisor checks only that it is a JSON
    object below the size cap; it hands it to the gateway unread."""

    model_config = ConfigDict(extra="forbid")

    config: dict[str, Any] | None

    @field_validator("config")
    @classmethod
    def _bounded(cls, value: dict[str, Any] | None) -> dict[str, Any] | None:
        if value is not None:
            try:
                gateway_config_json(value)
            except PolicyError as exc:
                raise ValueError(str(exc)) from None
        return value


class OldImagesRequest(BaseModel):
    """``POST /v1/addons/{key}/remove-old-images``: the image that ran before
    the update, which stays."""

    model_config = ConfigDict(extra="forbid")

    previous: str = Field(max_length=512, pattern=PINNED_IMAGE_PATTERN)


class ReconnectRequest(BaseModel):
    """``POST /v1/addons/{key}/reconnect``: the container that was cut off."""

    model_config = ConfigDict(extra="forbid")

    container: str = Field(min_length=1, max_length=128)


#: The id of an add-on's data volume in the hub's record; left out when the
#: hub does not know it. An older supervisor ignores both parameters.
VolumeId = Annotated[str | None, Query(pattern=VOLUME_ID_PATTERN)]
VolumeOwner = Annotated[str, Query(max_length=VOLUME_OWNER_MAX)]


def build_supervisor_app(supervisor: AddonSupervisor, *, token: str) -> FastAPI:
    app = FastAPI(title="palaia add-on supervisor", docs_url=None, redoc_url=None, openapi_url=None)

    def _authorized(authorization: str | None = Header(default=None)) -> None:
        presented = (authorization or "").removeprefix("Bearer ").strip()
        if not presented or not hmac.compare_digest(presented, token):
            raise HTTPException(status_code=401, detail="unauthorized")

    @app.exception_handler(PolicyError)
    async def _policy(_request: Request, exc: PolicyError) -> JSONResponse:
        return JSONResponse(status_code=400, content={"detail": str(exc)})

    @app.exception_handler(DockerAPIError)
    async def _docker(_request: Request, exc: DockerAPIError) -> JSONResponse:
        return JSONResponse(status_code=502, content={"detail": str(exc)})

    @app.exception_handler(ImagePullError)
    async def _image(_request: Request, exc: ImagePullError) -> JSONResponse:
        return JSONResponse(
            status_code=502, content={"detail": str(exc), "code": IMAGE_PULL_FAILED}
        )

    guard = [Depends(_authorized)]

    @app.get("/v1/info", dependencies=guard)
    async def info() -> SupervisorInfo:
        return await supervisor.info()

    @app.post("/v1/resolve", dependencies=guard)
    async def resolve(body: ResolveRequest) -> ResolveResponse:
        return ResolveResponse(image=await supervisor.resolve(body.image))

    @app.get("/v1/addons", dependencies=guard)
    async def list_addons() -> list[AddonStatus]:
        return await supervisor.list()

    @app.get("/v1/memory", dependencies=guard)
    async def memory(since: int | None = Query(default=None, ge=0)) -> MemoryReport:
        """Issue #1350: what each running add-on uses of its memory limit."""
        return await supervisor.memory(since=since)

    @app.get("/v1/addons/{key}", dependencies=guard)
    async def addon_status(key: str) -> AddonStatus:
        return await supervisor.status(key)

    @app.put("/v1/addons/{key}", dependencies=guard)
    async def apply(
        key: str, spec: AddonSpec, volume: VolumeId = None, owner: VolumeOwner = ""
    ) -> AddonStatus:
        return await supervisor.apply(key, spec, volume=volume, owner=owner)

    @app.post("/v1/addons/{key}/start", dependencies=guard)
    async def start(key: str) -> AddonStatus:
        return await supervisor.start_addon(key)

    @app.post("/v1/addons/{key}/stop", dependencies=guard)
    async def stop(key: str) -> AddonStatus:
        return await supervisor.stop_addon(key)

    @app.post("/v1/addons/{key}/cut-off", dependencies=guard)
    async def cut_off(key: str) -> AddonStatus:
        """SPEC-709: take the add-on off the egress network, running or not."""
        return await supervisor.cut_off(key)

    @app.post("/v1/addons/{key}/reconnect", dependencies=guard)
    async def reconnect(key: str, body: ReconnectRequest) -> AddonStatus:
        """SPEC-709: give exactly the container that was cut off its way out back."""
        return await supervisor.reconnect(key, body.container)

    @app.post("/v1/addons/{key}/remove-old-images", dependencies=guard, status_code=204)
    async def remove_old_images(key: str, body: OldImagesRequest) -> None:
        """Issue #1397: after an update that worked, the images before the previous one go."""
        await supervisor.remove_old_images(key, body.previous)

    @app.get("/v1/addons/{key}/container", dependencies=guard)
    async def container(key: str) -> ContainerIdentity | None:
        return await supervisor.container(key)

    @app.delete("/v1/addons/{key}", dependencies=guard, status_code=204)
    async def remove(
        key: str, keep_data: bool = Query(default=False), volume: VolumeId = None
    ) -> None:
        await supervisor.remove(key, keep_data=keep_data, volume=volume)

    @app.get("/v1/addons/{key}/volume", dependencies=guard)
    async def volume(key: str) -> DataVolume:
        return await supervisor.volume(key)

    @app.get("/v1/addons/{key}/health", dependencies=guard)
    async def health(key: str) -> HealthOutputOut:
        """The image health check's last output (issue #1204), unread."""
        return HealthOutputOut(output=await supervisor.health_output(key))

    @app.get("/v1/addons/{key}/logs", dependencies=guard)
    async def logs(key: str, tail: int = Query(default=200, ge=1, le=1000)) -> LogsResponse:
        return LogsResponse(logs=await supervisor.logs(key, tail=tail))

    @app.post("/v1/jobs/{key}", dependencies=guard)
    async def run_job(key: str, spec: JobSpec) -> JobResult:
        """SPEC-704: one agent script step, run to its end in a one-shot container."""
        return await supervisor.run_job(key, spec)

    @app.post("/v1/jobs/{key}/stop", dependencies=guard, status_code=204)
    async def stop_job(
        key: str, run: str = Query(default="", max_length=80, pattern=r"^[A-Za-z0-9._-]*$")
    ) -> None:
        """SPEC-704: the agent run ended; its running script step stops now,
        and one of that run not started yet never starts."""
        await supervisor.stop_job(key, run)

    @app.delete("/v1/jobs/{key}", dependencies=guard, status_code=204)
    async def remove_job_data(key: str) -> None:
        """SPEC-704: an agent was deleted; its script steps' volume goes too."""
        await supervisor.remove_job_data(key)

    @app.get("/v1/route", dependencies=guard)
    async def route_status() -> RouteGatewayStatus:
        """SPEC-709: the route gateway's state and address."""
        return await supervisor.route_status()

    @app.put("/v1/route", dependencies=guard)
    async def put_route(body: RouteRequest) -> RouteGatewayStatus:
        """SPEC-709: run the route gateway with this configuration, or remove it."""
        return await supervisor.put_route(body.config)

    @app.post("/v1/hub/attach", dependencies=guard, status_code=204)
    async def attach_hub() -> None:
        await supervisor.attach_hub()

    return app


__all__ = ["build_supervisor_app"]
