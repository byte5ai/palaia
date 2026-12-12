"""SPEC-705 gateway hardening: the engine findings of the cross-provider review.

* Equivalent paths written differently are one path for binding, rules,
  daily limits and the request upstream (RFC 3986 §2.3, §6.2.2).
* The hub's HTTP client keeps no provider cookie between requests.
* Echoes are masked for every accepted value and every percent-escape of
  it; a header whose name carries a value is dropped; an encoding the hub
  cannot undo is refused.
* A response over the size limit is refused before its headers when its
  length is known; a late failure breaks the downstream stream instead of
  ending it cleanly.
"""

from __future__ import annotations

import asyncio
import socket
import urllib.parse
from collections.abc import AsyncIterator

import httpx
import pytest
import uvicorn

from palaia_hub.credentials.models import Binding, Credential, Grant, HeaderForm, Rule, ValueField

from .conftest import (
    API_HOST,
    CANARY_ID,
    CANARY_SECRET,
    DEVICE_KEY,
    OTHER_DEVICE_KEY,
    Hub,
    assert_no_canary,
)

pytestmark = pytest.mark.anyio

URL = f"https://{API_HOST}"


def _refused(response: httpx.Response, code: str) -> None:
    assert response.status_code >= 400, response.text
    assert response.headers.get("x-palaia-gateway") in ("refused", "error"), response.headers
    assert response.json()["error"] == code, response.text


# ------------------------------------------------------------ B5: one path, one meaning


async def test_an_escaped_path_cannot_pass_a_block_rule(hub: Hub) -> None:
    await hub.higgsfield(rules=[Rule(id="r1", method="*", path_prefix="/v1/admin", action="block")])
    # %61 is "a": the provider reads /v1/admin.
    _refused(await hub.forward(f"{URL}/v1/%61dmin/keys"), "rule_blocked")
    _refused(await hub.forward(f"{URL}/v1/%61%64%6D%69%6e"), "rule_blocked")
    assert hub.api.seen == []


async def test_an_escaped_path_counts_against_the_same_daily_limit(hub: Hub) -> None:
    await hub.higgsfield(
        rules=[Rule(id="r1", method="POST", path_prefix="/v1/jobs", action="limit", per_day=1)]
    )
    assert (await hub.forward(f"{URL}/v1/jobs", method="POST")).status_code == 200
    _refused(await hub.forward(f"{URL}/v1/%6Aobs", method="POST"), "daily_limit")
    _refused(await hub.forward(f"{URL}/v1/%6a%6f%62%73", method="POST"), "daily_limit")
    assert len(hub.api.seen) == 1


async def test_the_provider_receives_the_path_that_was_checked(hub: Hub) -> None:
    await hub.higgsfield(path_prefixes=["/v1/"])
    response = await hub.forward(f"{URL}/v1/%6Aobs/%7euser/a%2bb?q=%6A")
    assert response.status_code == 200, response.text
    # Unreserved characters decoded, every other escape in upper-case hex;
    # the query is left as it came.
    assert hub.api.last().path == "/v1/jobs/~user/a%2Bb?q=%6A"
    entry = hub.service.store.journal()[0]
    assert entry.path == "/v1/jobs/~user/a%2Bb"


async def test_an_escaped_binding_prefix_is_matched_by_its_meaning(hub: Hub) -> None:
    await hub.higgsfield(path_prefixes=["/v1/%7Euser/"])
    assert (await hub.forward(f"{URL}/v1/~user/x")).status_code == 200
    _refused(await hub.forward(f"{URL}/v1/other/x"), "no_binding")


# ------------------------------------------------------------ B6: no shared cookies


async def test_a_providers_cookie_never_reaches_another_caller(hub: Hub) -> None:
    await hub.higgsfield()
    await hub.service.set_grants(
        "hf", [Grant(kind="device", id="dev_laptop"), Grant(kind="device", id="dev_server")]
    )
    first = await hub.forward(f"{URL}/set-cookie", key=DEVICE_KEY)
    assert first.status_code == 200
    # The first caller gets its own Set-Cookie back, as the provider sent it.
    assert "first-callers-session" in first.headers.get("set-cookie", "")
    # The callers' side keeps nothing (one test client stands in for both).
    hub.client.cookies.clear()
    await hub.forward(f"{URL}/v1/status", key=OTHER_DEVICE_KEY)
    assert "cookie" not in hub.api.last().headers
    # Not to the same caller either: its own cookies are its program's to send.
    await hub.forward(f"{URL}/v1/status", key=DEVICE_KEY)
    assert "cookie" not in hub.api.last().headers


# ------------------------------------------------------------ B7: masking


def _no_value_in_any_escape(text: str, where: str) -> None:
    decoded = urllib.parse.unquote(text)
    for value in (CANARY_ID, CANARY_SECRET):
        assert value not in decoded, f"{where} carries the value in an escaped form"
    assert_no_canary(text, where)


async def test_url_echoes_in_any_escape_are_masked(hub: Hub) -> None:
    await hub.higgsfield()
    response = await hub.forward(f"{URL}/echo-escapes")
    assert response.status_code == 200
    _no_value_in_any_escape(response.text, "the body")
    _no_value_in_any_escape(response.headers["x-echo-url"], "a header")
    assert int(response.headers["content-length"]) == len(response.content)


async def test_a_short_value_is_masked_too(hub: Hub) -> None:
    hub.service.store.create(
        Credential(
            name="pin",
            fields=[ValueField(key="pin", label="PIN")],
            binding=Binding(hosts=[API_HOST], headers=[HeaderForm(name="X-Pin", template="{pin}")]),
            grants=[Grant(kind="device", id="dev_laptop")],
        )
    )
    hub.service.set_values("pin", {"pin": "Zq9"})
    response = await hub.forward(f"{URL}/echo")
    assert response.status_code == 200
    assert hub.api.last().headers["x-pin"] == "Zq9"
    assert "Zq9" not in response.text
    assert response.json()["headers"]["x-pin"] == "***"


async def test_a_header_whose_name_carries_the_value_is_dropped(hub: Hub) -> None:
    await hub.higgsfield()
    response = await hub.forward(
        f"{URL}/echo-name", headers={"hf-api-key": "palaia-hf", "hf-secret": "palaia"}
    )
    assert response.status_code == 200
    names = " ".join(response.headers.keys()).lower()
    assert CANARY_SECRET.lower() not in names
    assert response.headers["x-kept"] == "yes"


async def test_an_encoding_the_hub_cannot_undo_is_refused(hub: Hub) -> None:
    await hub.higgsfield()
    response = await hub.forward(
        f"{URL}/unknown-encoding", headers={"hf-api-key": "palaia-hf", "hf-secret": "palaia"}
    )
    _refused(response, "upstream_encoding")
    assert response.headers["x-palaia-gateway"] == "error"
    entry = hub.service.store.journal()[0]
    assert entry.outcome == "failed" and entry.reason == "upstream_encoding"


# ------------------------------------------------------------ B17: size and breaks


async def test_a_response_known_to_be_too_large_is_refused_before_its_headers(hub: Hub) -> None:
    await hub.higgsfield(size_limit_mb=1)
    response = await hub.forward(f"{URL}/big/{1024 * 1024 + 1}")
    _refused(response, "too_large")
    assert response.status_code == 413
    entry = hub.service.store.journal()[0]
    assert entry.outcome == "refused" and entry.reason == "too_large"


async def test_a_response_at_the_limit_still_streams_through(hub: Hub) -> None:
    await hub.higgsfield(size_limit_mb=1)
    response = await hub.forward(f"{URL}/big/{1024 * 1024}")
    assert response.status_code == 200 and len(response.content) == 1024 * 1024


def _free_port() -> int:
    with socket.socket() as probe:
        probe.bind(("127.0.0.1", 0))
        return int(probe.getsockname()[1])


@pytest.fixture
async def served(hub: Hub) -> AsyncIterator[str]:
    """The gateway behind a real HTTP server, as a device reaches it.

    ASGI test transports collect the whole body; only a real server shows
    whether a broken stream arrives broken.
    """
    port = _free_port()
    server = uvicorn.Server(
        uvicorn.Config(hub.app, host="127.0.0.1", port=port, log_config=None, lifespan="off")
    )
    task = asyncio.create_task(server.serve())
    while not server.started:
        await asyncio.sleep(0.01)
    try:
        yield f"http://127.0.0.1:{port}"
    finally:
        server.should_exit = True
        await task


async def _read_through(base: str, target: str) -> tuple[int, int, BaseException | None]:
    headers = {"X-Palaia-Device": DEVICE_KEY, "X-Palaia-Target": target}
    received = 0
    async with httpx.AsyncClient(base_url=base, timeout=30) as client:
        async with client.stream("GET", "/gateway/v1/forward", headers=headers) as response:
            try:
                async for chunk in response.aiter_raw():
                    received += len(chunk)
            except httpx.HTTPError as exc:
                return response.status_code, received, exc
            return response.status_code, received, None


async def test_a_response_without_length_over_the_limit_arrives_broken(
    hub: Hub, served: str
) -> None:
    await hub.higgsfield(size_limit_mb=1)
    status, received, error = await _read_through(served, f"{URL}/chunked/{3 * 1024 * 1024}")
    assert status == 200
    assert isinstance(error, httpx.RemoteProtocolError), "the stream ended cleanly"
    assert received <= 1024 * 1024
    entry = hub.service.store.journal()[0]
    assert entry.outcome == "failed" and entry.reason == "too_large"


async def test_a_response_that_breaks_off_upstream_arrives_broken(hub: Hub, served: str) -> None:
    await hub.higgsfield()
    status, _received, error = await _read_through(served, f"{URL}/breaks-off")
    assert status == 200
    assert isinstance(error, httpx.RemoteProtocolError), "the stream ended cleanly"
    entry = hub.service.store.journal()[0]
    assert entry.outcome == "failed" and entry.reason == "upstream_unreachable"


async def test_a_complete_response_without_length_ends_cleanly(hub: Hub, served: str) -> None:
    await hub.higgsfield()
    status, received, error = await _read_through(served, f"{URL}/chunked/{200 * 1024}")
    assert (status, received, error) == (200, 200 * 1024, None)
