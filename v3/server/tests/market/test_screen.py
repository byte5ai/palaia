"""The dashboard sees a container add-on's screen through the hub (issue #493).

The add-on's websockify is a real WebSocket server in its own thread that
echoes what it receives at ``/websockify``; the supervisor is the fake from
``test_install_container``. Everything on the hub's side is real: install,
the one-time ticket, the cross-site guard, the relay.
"""

from __future__ import annotations

import threading
from collections.abc import Iterator
from pathlib import Path

import httpx
import pytest
from starlette.testclient import TestClient
from starlette.websockets import WebSocketDisconnect
from websockets.sync.server import Server, ServerConnection, serve

from palaia_hub.market.screen import (
    ADD_ON_ENDED,
    CLOSE_ENDED,
    CLOSE_NO_SCREEN,
    CLOSE_UNREACHABLE,
    MAX_MESSAGE_BYTES,
    TOO_BIG,
)
from palaia_hub.modes.cloud_entry import ENTRY_HEADER
from palaia_hub.security.cross_site import WEBSOCKET_REFUSED_CODE

from .conftest import HttpUpstream
from .test_install_container import _consent, _entry, _fake, _hub, _install, _running

pytestmark = [pytest.mark.anyio, pytest.mark.integration]

SCREEN = "/api/market/installed/acme-tool/screen"


@pytest.fixture
def websockify() -> Iterator[int]:
    """An echoing stand-in for the add-on's websockify; yields its port."""

    def handler(connection: ServerConnection) -> None:
        if connection.request is None or connection.request.path != "/websockify":
            connection.close(code=1008)
            return
        for message in connection:
            if message == b"hang up":
                connection.close()
                return
            if message == b"flood":
                connection.send(b"x" * (MAX_MESSAGE_BYTES + 1))
                continue
            connection.send(message)

    server: Server = serve(handler, "127.0.0.1", 0)
    thread = threading.Thread(target=server.serve_forever, daemon=True)
    thread.start()
    try:
        yield int(server.socket.getsockname()[1])
    finally:
        server.shutdown()
        thread.join(timeout=10)


async def _installed(http: httpx.AsyncClient, upstream: HttpUpstream, **container: object) -> None:
    entry = _entry("acme.tool", upstream)
    entry["container"] = {**entry["container"], **container}
    assert (await http.post("/api/market/manual", json=entry)).status_code == 201
    consent = await _consent(http, "acme.tool")
    install = await _install(http, "acme.tool", consent["token"])
    assert install.status_code == 200, install.text


async def _ticket(http: httpx.AsyncClient, path: str = SCREEN) -> str:
    response = await http.post("/api/ws-tickets", json={"path": path})
    assert response.status_code == 200, response.text
    ticket: str = response.json()["ticket"]
    return ticket


def _refusal(client: TestClient, url: str, headers: dict[str, str] | None = None) -> int:
    """The close code the hub refuses ``url`` with before any message."""
    with pytest.raises(WebSocketDisconnect) as refused:
        with client.websocket_connect(url, headers=dict(headers or {})) as ws:
            ws.receive_bytes()
    return refused.value.code


async def test_the_screen_relays_both_ways_with_a_ticket(
    tmp_path: Path, http_upstream: HttpUpstream, websockify: int
) -> None:
    production = await _hub(tmp_path, _fake(http_upstream))
    async with _running(production) as http:
        await _installed(http, http_upstream, web_port=websockify)
        listed = (await http.get("/api/market/installed")).json()
        assert listed[0]["screen"] is True

        ticket = await _ticket(http)
        client = TestClient(production.app, base_url="http://testserver")
        with client.websocket_connect(f"{SCREEN}?ticket={ticket}") as ws:
            ws.send_bytes(b"RFB 003.008\n")
            assert ws.receive_bytes() == b"RFB 003.008\n"
            ws.send_bytes(bytes(range(256)) * 64)
            assert ws.receive_bytes() == bytes(range(256)) * 64
            # Phone's controls speak in text (issue #1316): text stays text.
            ws.send_text("palaia.phone/v1")
            assert ws.receive_text() == "palaia.phone/v1"

        # The ticket opened the screen once.
        assert _refusal(client, f"{SCREEN}?ticket={ticket}") == WEBSOCKET_REFUSED_CODE


async def test_no_ticket_another_paths_ticket_or_another_site_is_refused(
    tmp_path: Path, http_upstream: HttpUpstream, websockify: int
) -> None:
    production = await _hub(tmp_path, _fake(http_upstream))
    async with _running(production) as http:
        await _installed(http, http_upstream, web_port=websockify)
        client = TestClient(production.app, base_url="http://testserver")

        assert _refusal(client, SCREEN) == WEBSOCKET_REFUSED_CODE
        assert _refusal(client, f"{SCREEN}?ticket=guessed") == WEBSOCKET_REFUSED_CODE

        other = await _ticket(http, "/api/market/installed/other/screen")
        assert _refusal(client, f"{SCREEN}?ticket={other}") == WEBSOCKET_REFUSED_CODE

        # A browser that marks the handshake as another site's is refused, and
        # the owner's ticket is not used up by it.
        ticket = await _ticket(http)
        cross_site = {"sec-fetch-site": "cross-site"}
        assert _refusal(client, f"{SCREEN}?ticket={ticket}", cross_site) == WEBSOCKET_REFUSED_CODE
        with client.websocket_connect(f"{SCREEN}?ticket={ticket}") as ws:
            ws.send_bytes(b"x")
            assert ws.receive_bytes() == b"x"

        # Through the cloud entry, never — ticket or not.
        ticket = await _ticket(http)
        cloud = {ENTRY_HEADER.decode(): "cloud"}
        assert _refusal(client, f"{SCREEN}?ticket={ticket}", cloud) == 4404


async def test_tickets_open_only_paths_under_api(
    tmp_path: Path, http_upstream: HttpUpstream
) -> None:
    production = await _hub(tmp_path, _fake(http_upstream))
    async with _running(production) as http:
        response = await http.post("/api/ws-tickets", json={"path": "/mcp/default/x"})
        assert response.status_code == 400
        # Like every change, only as JSON.
        form = await http.post("/api/ws-tickets", data={"path": SCREEN})
        assert form.status_code == 415


async def test_an_add_on_without_a_screen_or_not_running_says_so(
    tmp_path: Path, http_upstream: HttpUpstream
) -> None:
    production = await _hub(tmp_path, _fake(http_upstream))
    async with _running(production) as http:
        await _installed(http, http_upstream, web_port=None)
        assert (await http.get("/api/market/installed")).json()[0]["screen"] is False
        client = TestClient(production.app, base_url="http://testserver")

        with client.websocket_connect(f"{SCREEN}?ticket={await _ticket(http)}") as ws:
            closed = ws.receive()
        assert closed["type"] == "websocket.close"
        assert closed["code"] == CLOSE_NO_SCREEN
        assert "has no screen" in closed["reason"]

        missing = "/api/market/installed/nothing/screen"
        with client.websocket_connect(f"{missing}?ticket={await _ticket(http, missing)}") as ws:
            assert ws.receive()["code"] == CLOSE_NO_SCREEN


async def test_a_screen_that_does_not_answer_or_is_stopped_is_reported(
    tmp_path: Path, http_upstream: HttpUpstream
) -> None:
    fake = _fake(http_upstream)
    production = await _hub(tmp_path, fake)
    async with _running(production) as http:
        # Nothing listens on port 1.
        await _installed(http, http_upstream, web_port=1)
        client = TestClient(production.app, base_url="http://testserver")

        with client.websocket_connect(f"{SCREEN}?ticket={await _ticket(http)}") as ws:
            closed = ws.receive()
        assert closed["code"] == CLOSE_UNREACHABLE
        assert "does not answer" in closed["reason"]

        fake.exits = True
        with client.websocket_connect(f"{SCREEN}?ticket={await _ticket(http)}") as ws:
            closed = ws.receive()
        assert closed["code"] == CLOSE_UNREACHABLE
        assert "not running" in closed["reason"]


async def test_the_add_on_ending_the_screen_is_told_apart_from_a_normal_close(
    tmp_path: Path, http_upstream: HttpUpstream, websockify: int
) -> None:
    production = await _hub(tmp_path, _fake(http_upstream))
    async with _running(production) as http:
        await _installed(http, http_upstream, web_port=websockify)
        client = TestClient(production.app, base_url="http://testserver")

        with client.websocket_connect(f"{SCREEN}?ticket={await _ticket(http)}") as ws:
            ws.send_bytes(b"hang up")
            closed = ws.receive()
        assert closed["type"] == "websocket.close"
        assert closed["code"] == CLOSE_ENDED
        assert closed["reason"] == ADD_ON_ENDED


async def test_a_message_over_the_limit_closes_the_screen_with_its_own_reason(
    tmp_path: Path, http_upstream: HttpUpstream, websockify: int
) -> None:
    # #807: the hub assembles each message from the add-on in memory, so
    # one over the limit ends the screen instead of being taken in.
    production = await _hub(tmp_path, _fake(http_upstream))
    async with _running(production) as http:
        await _installed(http, http_upstream, web_port=websockify)
        client = TestClient(production.app, base_url="http://testserver")

        with client.websocket_connect(f"{SCREEN}?ticket={await _ticket(http)}") as ws:
            ws.send_bytes(b"small")
            assert ws.receive_bytes() == b"small"
            ws.send_bytes(b"flood")
            closed = ws.receive()
        assert closed["type"] == "websocket.close"
        assert closed["code"] == CLOSE_UNREACHABLE
        assert closed["reason"] == TOO_BIG
