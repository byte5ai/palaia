"""Canary: a device key appears in exactly one response, nowhere else (SPEC-705).

The whole device life cycle runs with every log line captured, every event
on the bus collected and every response kept: sign-in, the Devices screen,
the confirm page, the installers, use, sign-out and an owner revocation of
a second device. The key the token endpoint hands out must appear in that
one answer and in no other response, header, log line or event, and the
hub's files must not hold it either.
"""

from __future__ import annotations

import logging
from pathlib import Path

import pytest
from fastapi.testclient import TestClient
from httpx import Response

from palaia_hub.devices import touch, verify_device_key
from palaia_hub.events.schema import Envelope

from .conftest import build_device_hub


def _text(response: Response) -> str:
    headers = "\n".join(f"{k}: {v}" for k, v in response.headers.items())
    return f"{response.status_code}\n{headers}\n{response.text}"


def test_a_device_key_leaves_the_hub_only_in_its_one_token_answer(
    tmp_path: Path, caplog: pytest.LogCaptureFixture
) -> None:
    caplog.set_level(logging.DEBUG)
    hub = build_device_hub(tmp_path / "home", as_owner=True)
    every_event: list[Envelope] = []
    hub.app.state.event_bus.on(every_event.append)

    responses: list[Response] = []
    token_answers: list[Response] = []

    with TestClient(hub.app) as client:

        def call(method: str, path: str, **kwargs: object) -> Response:
            response = client.request(method, path, **kwargs)  # type: ignore[arg-type]
            responses.append(response)
            return response

        keys = []
        for name in ("first", "second"):
            started = call(
                "POST",
                "/gateway/v1/device/authorize",
                json={"name": name, "platform": "linux-amd64"},
            ).json()
            call("POST", "/gateway/v1/device/token", json={"device_code": started["device_code"]})
            call("GET", f"/api/devices/sign-ins/{started['user_code']}")
            call("GET", "/api/devices")
            call("POST", f"/api/devices/sign-ins/{started['user_code']}/approve", json={})
            hub.clock.now += 5
            issued = client.post(
                "/gateway/v1/device/token", json={"device_code": started["device_code"]}
            )
            assert issued.status_code == 200
            token_answers.append(issued)
            keys.append(issued.json()["device_key"])
            hub.clock.now += 5
            call("POST", "/gateway/v1/device/token", json={"device_code": started["device_code"]})

        first_key, second_key = keys
        identity = verify_device_key(hub.home, first_key)
        assert identity is not None
        touch(hub.home, identity.id)
        call("GET", "/api/devices")
        call("GET", "/gateway/v1/install.sh")
        call("GET", "/gateway/v1/install.ps1")
        call("POST", "/gateway/v1/device/signout", headers={"X-Palaia-Device": first_key})
        call("POST", "/gateway/v1/device/signout", headers={"X-Palaia-Device": first_key})
        second = verify_device_key(hub.home, second_key)
        assert second is not None
        call("DELETE", f"/api/devices/{second.id}")
        call("POST", "/gateway/v1/device/signout", headers={"X-Palaia-Device": second_key})
        call("GET", "/api/devices")

    assert {e.event for e in every_event} >= {"device.signed_in", "device.revoked"}
    assert len(responses) >= 15 and caplog.records

    for key in keys:
        # The one place it belongs.
        assert sum(key in _text(r) for r in token_answers) == 1
        for response in responses:
            assert key not in _text(response), response.request.url
        for record in caplog.records:
            assert key not in record.getMessage()
            assert key not in str(record.args)
        assert key not in caplog.text
        for envelope in every_event:
            assert key not in str(envelope.to_json())
        for path in tmp_path.rglob("*"):
            if path.is_file():
                data = path.read_bytes()
                assert key.encode() not in data, path
                assert key[4:].encode() not in data, path
