"""The HTTP side of devices (SPEC-705, "Devices").

Two routers:

**For devices** (:func:`build_device_gateway_router`), under
``/gateway/v1/`` — the credential gateway's prefix, reachable wherever
``/mcp`` is: on the private network, and through the cloud entry in Cloud
and Open mode. No dashboard session; these are the device program's calls.

* ``POST /gateway/v1/device/authorize`` ``{"name", "platform"}`` starts a
  sign-in in the shape of RFC 8628 §3.2: ``device_code``, ``user_code``
  (``ABCD-EFGH``), ``verification_uri`` (the dashboard's confirm page),
  ``verification_uri_complete`` (the same with the code filled in),
  ``expires_in`` (600) and ``interval`` (5).
* ``POST /gateway/v1/device/token`` ``{"device_code"}`` answers RFC 8628
  §3.5's errors with 400 (``authorization_pending``, ``slow_down`` when
  polled faster than ``interval``, ``expired_token``, ``access_denied``),
  or 200 ``{"device_key", "device"}`` exactly once, after the owner
  approved. This answer is the only place a device key ever appears.
* ``POST /gateway/v1/device/signout`` with ``X-Palaia-Device`` revokes that
  key (204), or answers 401.
* ``GET /gateway/v1/install.sh`` and ``GET /gateway/v1/install.ps1``: the
  installers the dashboard's "Add a device" lines fetch, with this hub's
  address and version filled in (:mod:`palaia_hub.devices.install`).

A device code the hub does not know (never issued, used, expired and gone)
is answered ``expired_token``, and a refused device key ``401``; both are
marked for the SPEC-205 failure limit
(:data:`palaia_hub.modes.rate_limit.FAILED_ATTEMPT_HEADER`), which counts
only marked answers under ``/gateway/`` (issue #936).

**For the dashboard** (:func:`build_devices_dashboard_router`), under
``/api/devices`` — only for a signed-in owner, in every mode (SPEC-705
"Safety"): the router requires the owner session the admin session gate
resolved (:func:`palaia_hub.admin_session.require_owner_session`), so in
Locked mode without dashboard sign-in, and during the first-start window,
nobody on the private network can approve a device or sign one out. Without
sign-in the routes answer 403 and the dashboard offers to turn it on. The
cross-site check still covers every change:

* ``GET /api/devices`` — signed-in devices (name, platform, signed in,
  last use), sign-ins waiting for the owner, and the two "Add a device"
  lines.
* ``DELETE /api/devices/{id}`` — revoke, effective with the next request.
* ``GET /api/devices/sign-ins/{user_code}`` and ``POST …/approve`` /
  ``POST …/deny`` — the confirm page behind ``verification_uri``.

A device signed out — by the owner or by itself — loses its credential grants
(``on_revoked``), so the dashboard never lists a grant it cannot show.

Events: ``device.signed_in`` when a device picks up its key,
``device.revoked`` when the owner or the device itself signs it out. Their
data is ``{device, name, platform}`` (plus ``by`` on a revocation); never a
key or a device code.
"""

from __future__ import annotations

import json
import re
from collections.abc import Callable
from pathlib import Path
from typing import Any, cast
from urllib.parse import urlencode

from fastapi import APIRouter, HTTPException, Request, Response
from fastapi.responses import JSONResponse, PlainTextResponse
from starlette.concurrency import run_in_threadpool

from .. import __version__
from ..admin_session import owner_only_route, require_owner_session
from ..config import HubConfig
from ..events import EventBus, publish_event
from ..modes.cloud_entry import is_cloud_entry
from ..modes.rate_limit import FAILED_ATTEMPT_HEADER
from ..security.quiet_validation import QuietValidationRoute
from .install import render_install_ps1, render_install_sh, unix_line, windows_line
from .keys import format_user_code, normalize_user_code
from .registry import DeviceRegistry, SignInRequest, TooManySignIns

DEVICE_HEADER = "x-palaia-device"
EVENT_ORIGIN = "devices"

#: Where ``verification_uri`` points, under the dashboard's address.
CONFIRM_PATH = "/devices/confirm"

#: Bodies of the anonymous sign-in calls are tiny; anything larger is refused
#: before it is read whole.
MAX_BODY_BYTES = 4096
NAME_MAX = 64
_PLATFORM_RE = re.compile(r"^[a-z0-9]{1,16}-[a-z0-9_]{1,16}$")
_CONTROL_RE = re.compile(r"[\x00-\x1f\x7f]")

#: The 403 the dashboard's device routes answer without an owner session.
OWNER_ONLY_DETAIL = (
    "Only a signed-in owner can approve devices or sign them out, and nobody is signed "
    "in to this dashboard: without sign-in, anyone on your network could let a computer "
    "use your saved keys. Fix: turn on sign-in in Settings › Access & sign-in, then "
    "sign in."
)

#: Called with a device's id once it is signed out (its grants go with it).
OnRevoked = Callable[[str], object]


def request_base(request: Request) -> str:
    """The address this request was sent to: scheme and host, no path.

    Behind the packaged nginx and any TLS-terminating tunnel the scheme
    arrives as ``X-Forwarded-Proto`` (as for the sign-in cookies).
    """
    forwarded = request.headers.get("x-forwarded-proto", "").split(",")[0].strip().lower()
    scheme = "https" if forwarded == "https" or request.url.scheme == "https" else "http"
    host = request.headers.get("host") or request.url.netloc
    return f"{scheme}://{host}"


def hub_url(config: HubConfig, request: Request) -> str:
    """The hub address a device is given: public in Cloud/Open mode, else this one."""
    if config.mode != "locked" and config.exposure.public_url:
        return config.exposure.public_url.rstrip("/")
    return request_base(request)


def _error(status: int, error: str, message: str, *, failed_attempt: bool = False) -> JSONResponse:
    headers = {"cache-control": "no-store"}
    if failed_attempt:
        headers[FAILED_ATTEMPT_HEADER.decode("ascii")] = "1"
    return JSONResponse({"error": error, "message": message}, status_code=status, headers=headers)


async def _read_json(request: Request) -> dict[str, Any] | None:
    size = 0
    chunks: list[bytes] = []
    async for chunk in request.stream():
        size += len(chunk)
        if size > MAX_BODY_BYTES:
            return None
        chunks.append(chunk)
    try:
        body = json.loads(b"".join(chunks) or b"null")
    except (ValueError, UnicodeDecodeError):
        return None
    return body if isinstance(body, dict) else None


def _clean_name(value: object) -> str | None:
    if not isinstance(value, str):
        return None
    name = " ".join(value.split())
    if not name or len(name) > NAME_MAX or _CONTROL_RE.search(name):
        return None
    return name


def _sign_in_out(sign_in: SignInRequest) -> dict[str, Any]:
    return {
        "user_code": format_user_code(sign_in.user_code),
        "name": sign_in.name,
        "platform": sign_in.platform,
        "requested_at": sign_in.requested_at,
        "expires_at": sign_in.expires_at,
        "state": sign_in.state,
    }


def build_device_gateway_router(
    registry: Callable[[], DeviceRegistry],
    config: HubConfig,
    *,
    event_bus: EventBus | None = None,
    mark_failures: bool = True,
    on_revoked: OnRevoked | None = None,
) -> APIRouter:
    """The device program's routes (module docstring).

    Args:
        registry: returns the hub's device registry (opened on first use).
        mark_failures: tag a refused unknown device code for the SPEC-205
            limiter. ``create_app`` turns it off where no limiter is mounted
            (Locked mode), so the marker never reaches a client.
        on_revoked: called with a device's id after it signed itself out.
    """
    router = APIRouter(route_class=QuietValidationRoute)

    def _publish(event: str, data: dict[str, Any]) -> None:
        if event_bus is not None:
            publish_event(event_bus, event, origin=EVENT_ORIGIN, data=data)

    def _dashboard_base(request: Request) -> str:
        if config.mode == "open" and config.exposure.public_url:
            return config.exposure.public_url.rstrip("/")
        remembered = registry().dashboard_base()
        if remembered:
            return remembered
        return request_base(request)

    @router.post("/gateway/v1/device/authorize")
    async def authorize(request: Request) -> Response:
        body = await _read_json(request)
        name = _clean_name(body.get("name")) if body else None
        platform = body.get("platform") if body else None
        if name is None or not isinstance(platform, str) or not _PLATFORM_RE.match(platform):
            return _error(
                400,
                "invalid_request",
                'Send {"name": "<computer name>", "platform": "<os>-<arch>"}.',
            )
        try:
            started = registry().start_sign_in(name, platform)
        except TooManySignIns:
            return _error(
                429,
                "too_many_sign_ins",
                "Too many devices are waiting to be confirmed. Confirm or deny them in the "
                "dashboard, or wait ten minutes, and try again.",
            )
        shown = format_user_code(started.user_code)
        verification_uri = _dashboard_base(request) + CONFIRM_PATH
        return JSONResponse(
            {
                "device_code": started.device_code,
                "user_code": shown,
                "verification_uri": verification_uri,
                "verification_uri_complete": f"{verification_uri}?{urlencode({'code': shown})}",
                "expires_in": started.expires_in,
                "interval": started.interval,
            },
            headers={"cache-control": "no-store"},
        )

    @router.post("/gateway/v1/device/token")
    async def token(request: Request) -> Response:
        body = await _read_json(request)
        device_code = body.get("device_code") if body else None
        if not isinstance(device_code, str) or not device_code or len(device_code) > 256:
            return _error(
                400,
                "invalid_request",
                'Send {"device_code": "<the code from /device/authorize>"}.',
                failed_attempt=mark_failures,
            )
        # The approved case runs argon2 once; keep it off the event loop.
        outcome = await run_in_threadpool(registry().poll, device_code)
        if outcome.error is not None:
            return _error(
                400,
                outcome.error,
                _POLL_MESSAGES[outcome.error],
                failed_attempt=mark_failures and outcome.failed_attempt,
            )
        assert outcome.device is not None and outcome.device_key is not None
        device = outcome.device
        _publish(
            "device.signed_in",
            {"device": device.id, "name": device.name, "platform": device.platform},
        )
        return JSONResponse(
            {
                "device_key": outcome.device_key,
                "device": {"id": device.id, "name": device.name, "platform": device.platform},
            },
            headers={"cache-control": "no-store", "pragma": "no-cache"},
        )

    @router.post("/gateway/v1/device/signout")
    async def signout(request: Request) -> Response:
        presented = request.headers.get(DEVICE_HEADER, "")
        identity = await registry().averify(presented)
        if identity is None or registry().revoke(identity.id) is None:
            return _error(
                401,
                "unauthenticated",
                "This device is not signed in to this palaia hub.",
                failed_attempt=mark_failures,
            )
        if on_revoked is not None:
            on_revoked(identity.id)
        _publish(
            "device.revoked",
            {
                "device": identity.id,
                "name": identity.name,
                "platform": identity.platform,
                "by": "device",
            },
        )
        return Response(status_code=204)

    @router.get("/gateway/v1/install.sh")
    async def install_sh(request: Request) -> Response:
        return PlainTextResponse(
            render_install_sh(hub_url(config, request), __version__),
            media_type="text/x-shellscript",
            headers={"cache-control": "no-store"},
        )

    @router.get("/gateway/v1/install.ps1")
    async def install_ps1(request: Request) -> Response:
        return PlainTextResponse(
            render_install_ps1(hub_url(config, request), __version__),
            headers={"cache-control": "no-store"},
        )

    return router


_POLL_MESSAGES: dict[str, str] = {
    "authorization_pending": "Waiting for the owner to confirm this device in the dashboard.",
    "slow_down": "Asking too often; wait the interval between requests.",
    "expired_token": "This sign-in has expired or was already used. Start the sign-in again.",
    "access_denied": "The owner denied this sign-in in the dashboard.",
}


def build_devices_dashboard_router(
    registry: Callable[[], DeviceRegistry],
    config: HubConfig,
    *,
    event_bus: EventBus | None = None,
    on_revoked: OnRevoked | None = None,
) -> APIRouter:
    """The dashboard's Devices screen and confirm page (module docstring)."""
    router = APIRouter(
        dependencies=[require_owner_session(OWNER_ONLY_DETAIL)],
        route_class=owner_only_route(OWNER_ONLY_DETAIL),
    )

    def _publish(event: str, data: dict[str, Any]) -> None:
        if event_bus is not None:
            publish_event(event_bus, event, origin=EVENT_ORIGIN, data=data)

    def _code(raw: str) -> str:
        code = normalize_user_code(raw)
        if code is None:
            raise HTTPException(
                status_code=404,
                detail="There is no sign-in with this code. Check the code on the device.",
            )
        return code

    @router.get("/api/devices")
    async def devices(request: Request) -> dict[str, Any]:
        if not is_cloud_entry(cast(dict[str, Any], request.scope)):
            # The address the owner opens the dashboard at is where a
            # device's confirm link points (the hub cannot know it otherwise).
            base = request_base(request)
            if base != registry().dashboard_base():
                registry().remember_dashboard_base(base)
        url = hub_url(config, request)
        return {
            "devices": [
                {
                    "id": device.id,
                    "name": device.name,
                    "platform": device.platform,
                    "signed_in_at": device.signed_in_at,
                    "last_used_at": device.last_used_at,
                }
                for device in registry().list()
            ],
            "pending": [_sign_in_out(s) for s in registry().pending_sign_ins()],
            "add": {"hub_url": url, "unix": unix_line(url), "windows": windows_line(url)},
        }

    @router.delete("/api/devices/{device_id}", status_code=204)
    async def revoke(device_id: str) -> Response:
        identity = registry().revoke(device_id)
        if identity is None:
            raise HTTPException(status_code=404, detail="This device is not signed in.")
        if on_revoked is not None:
            on_revoked(identity.id)
        _publish(
            "device.revoked",
            {
                "device": identity.id,
                "name": identity.name,
                "platform": identity.platform,
                "by": "owner",
            },
        )
        return Response(status_code=204)

    @router.get("/api/devices/sign-ins/{user_code}")
    async def sign_in(user_code: str) -> dict[str, Any]:
        found = registry().find_sign_in(_code(user_code))
        if found is None:
            raise HTTPException(
                status_code=404,
                detail="This sign-in has expired or does not exist. Start it again on the device.",
            )
        return _sign_in_out(found)

    def _decide(user_code: str, *, approve: bool) -> dict[str, Any]:
        code = _code(user_code)
        decided = registry().decide(code, approve=approve)
        if decided is not None:
            return _sign_in_out(decided)
        found = registry().find_sign_in(code)
        if found is None:
            raise HTTPException(
                status_code=404,
                detail="This sign-in has expired or does not exist. Start it again on the device.",
            )
        raise HTTPException(status_code=409, detail="This sign-in was already decided.")

    @router.post("/api/devices/sign-ins/{user_code}/approve")
    async def approve(user_code: str) -> dict[str, Any]:
        return _decide(user_code, approve=True)

    @router.post("/api/devices/sign-ins/{user_code}/deny")
    async def deny(user_code: str) -> dict[str, Any]:
        return _decide(user_code, approve=False)

    return router


def build_devices_routers(
    config: HubConfig,
    home: Path,
    *,
    event_bus: EventBus | None = None,
    mark_failures: bool = True,
    registry_factory: Callable[[Path], DeviceRegistry] | None = None,
    on_revoked: OnRevoked | None = None,
) -> list[APIRouter]:
    """Both routers for the hub whose home is ``home``."""
    from .registry import registry_for

    factory = registry_factory or registry_for

    def registry() -> DeviceRegistry:
        # Opened on first use, so building an app touches no file.
        return factory(home)

    return [
        build_device_gateway_router(
            registry,
            config,
            event_bus=event_bus,
            mark_failures=mark_failures,
            on_revoked=on_revoked,
        ),
        build_devices_dashboard_router(
            registry, config, event_bus=event_bus, on_revoked=on_revoked
        ),
    ]


__all__ = [
    "CONFIRM_PATH",
    "DEVICE_HEADER",
    "OWNER_ONLY_DETAIL",
    "build_device_gateway_router",
    "build_devices_dashboard_router",
    "build_devices_routers",
    "hub_url",
    "request_base",
]
