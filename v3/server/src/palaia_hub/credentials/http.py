"""The devices' gateway endpoints (``docs/credential-gateway.md``).

* ``GET /gateway/v1/config`` — which credentials this device may use: their
  names, purposes, hosts and placeholders, and the hosts the device program
  intercepts (every bound host of every credential granted to the device;
  it tunnels everything else untouched).
* ``<ANY> /gateway/v1/forward`` — one request, with ``X-Palaia-Target:
  https://<host>[:port]/<path>?<query>``; the hub inserts the credential and
  answers with the upstream response, both bodies streamed.

Every request carries the device key in ``X-Palaia-Device`` (not
``Authorization``, which belongs to the forwarded request). A request without
a valid key is refused with ``401 unauthenticated`` before any credential is
looked at; on the cloud entry those refusals count against the SPEC-205
failure limit (bucket ``gateway-device``). Only these count, marked with
:data:`~palaia_hub.modes.rate_limit.FAILED_ATTEMPT_HEADER`: a ``401`` a
provider answers through the gateway is the provider's, not a failed device
key, and must not lock out the devices at the same address (issue #936).

Outside ``/api`` on purpose: a device has no dashboard session, and the
cloud entry admits ``/gateway`` (``modes/cloud_entry.py``) where it admits
no ``/api`` route.
"""

from __future__ import annotations

import json
import logging
from collections.abc import AsyncIterator

from fastapi import APIRouter, Request
from fastapi.responses import Response, StreamingResponse

from ..modes.rate_limit import FAILED_ATTEMPT_HEADER
from .devices import DeviceRef
from .engine import FORWARD_METHODS, Caller, Refusal
from .service import CredentialService

logger = logging.getLogger("palaia_hub.credentials.http")

DEVICE_HEADER = "x-palaia-device"
TARGET_HEADER = "x-palaia-target"
GATEWAY_HEADER = "X-Palaia-Gateway"
PREFIX = "/gateway/v1"


def refusal_response(refusal: Refusal, *, failed_attempt: bool = False) -> Response:
    """A refusal or gateway failure, as the device protocol answers it."""
    body = json.dumps(refusal.as_json()).encode()
    headers = {
        GATEWAY_HEADER: "error" if refusal.is_error else "refused",
        "Cache-Control": "no-store",
    }
    if failed_attempt:
        headers[FAILED_ATTEMPT_HEADER.decode("ascii")] = "1"
    return Response(
        content=body,
        status_code=refusal.status,
        media_type="application/json",
        headers=headers,
    )


def _unauthenticated(mark: bool) -> Response:
    return refusal_response(
        Refusal(
            "unauthenticated",
            "This device is not signed in to palaia, or its key was revoked. Sign in again "
            "with: palaia signin",
        ),
        failed_attempt=mark,
    )


async def _device(service: CredentialService, request: Request) -> DeviceRef | None:
    presented = request.headers.get(DEVICE_HEADER, "").strip()
    if not presented:
        return None
    return await service.devices.verify(presented)


def build_gateway_router(service: CredentialService, *, mark_failures: bool = True) -> APIRouter:
    """The devices' gateway routes.

    Args:
        mark_failures: mark a refused device key for the SPEC-205 limiter.
            ``create_app`` turns it off where no limiter is mounted (Locked
            mode), so the marker never reaches a client.
    """
    router = APIRouter(tags=["credential-gateway"])

    @router.get(f"{PREFIX}/config")
    async def device_config(request: Request) -> Response:
        device = await _device(service, request)
        if device is None:
            service.engine.record_unauthenticated("GET", "")
            return _unauthenticated(mark_failures)
        await service.devices.touch(device.id)
        return Response(
            content=json.dumps(service.device_config(device)).encode(),
            media_type="application/json",
            headers={"Cache-Control": "no-store"},
        )

    @router.api_route(f"{PREFIX}/forward", methods=list(FORWARD_METHODS))
    async def forward(request: Request) -> Response:
        target = request.headers.get(TARGET_HEADER, "")
        device = await _device(service, request)
        if device is None:
            service.engine.record_unauthenticated(request.method, target)
            return _unauthenticated(mark_failures)
        await service.devices.touch(device.id)
        caller = Caller(kind="device", id=device.id, name=device.name, via="device")
        length_header = request.headers.get("content-length")
        content_length = int(length_header) if length_header and length_header.isdigit() else None
        chunked = "chunked" in request.headers.get("transfer-encoding", "").lower()
        body: AsyncIterator[bytes] | bytes = (
            request.stream() if (content_length or chunked) else b""
        )
        try:
            answer = await service.engine.forward(
                caller,
                request.method,
                target,
                request.headers.items(),
                body,
                content_length=content_length,
            )
        except Refusal as refusal:
            return refusal_response(refusal)
        response = StreamingResponse(answer.body, status_code=answer.status)
        response.raw_headers = [
            (name.lower().encode("latin-1"), value.encode("latin-1"))
            for name, value in answer.headers
        ]
        return response

    return router


__all__ = ["DEVICE_HEADER", "GATEWAY_HEADER", "TARGET_HEADER", "build_gateway_router"]
