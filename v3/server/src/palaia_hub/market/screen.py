"""The screen of a container add-on, relayed to the dashboard (issue #493).

An add-on that declares ``web_port`` (the managed browser) runs websockify
there: VNC over a WebSocket at ``/websockify``. The dashboard brings its own
VNC client (noVNC, bundled into the dashboard build) and opens
``/api/market/installed/{key}/screen``; this module connects that
WebSocket to the add-on's and copies messages both ways, untouched.
palaia's Phone also speaks a small JSON protocol there, in text messages
(issue #1316); the dashboard draws its controls for it itself.

**Nothing of the add-on is rendered on the hub's origin.** Only messages
pass: the VNC byte stream, which the dashboard's client draws onto a canvas,
and Phone's state, which the dashboard checks and shows as text. An
add-on's own web pages, served under the hub's address, would run with the
dashboard's rights; that is why the hub never proxies HTTP to ``web_port``.

**Who may open it.** The path is under ``/api/``, so the admin session gate
asks for the owner's session where it runs, and the cross-site guard asks
for a one-time ticket in every mode
(:mod:`palaia_hub.security.ws_tickets`). The cloud entry refuses every
WebSocket (:mod:`palaia_hub.modes.cloud_entry`). The add-on's port itself
is published nowhere: only the hub, on the add-on's own network, reaches it.
"""

from __future__ import annotations

import asyncio
import contextlib
import logging
from typing import Protocol

from fastapi import WebSocket
from starlette.websockets import WebSocketDisconnect
from websockets.asyncio.client import ClientConnection, connect
from websockets.exceptions import (
    ConnectionClosed,
    InvalidHandshake,
    InvalidURI,
)

logger = logging.getLogger(__name__)

#: Where websockify answers on the add-on's ``web_port``.
WEBSOCKIFY_PATH = "/websockify"

#: How long connecting to the add-on may take.
CONNECT_TIMEOUT_SECONDS = 10.0

#: The largest message the hub takes from an add-on's screen (#807). The
#: hub assembles each message in memory before passing it on, so a broken
#: or hostile add-on must not be able to send one of any size. websockify
#: sends what it read from VNC in one go, at most 64 KiB; 4 MiB leaves
#: ample room.
MAX_MESSAGE_BYTES = 4 * 1024 * 1024

#: The close code websockets uses when a message exceeds ``max_size``.
_MESSAGE_TOO_BIG = 1009

#: Close codes the dashboard can tell apart (application range 4000-4999).
CLOSE_NO_SCREEN = 4404  # no such add-on, or it has no screen
CLOSE_UNREACHABLE = 4502  # the add-on is not running or does not answer
CLOSE_ENDED = 4503  # the add-on answered, then ended the connection

#: Normal closure, when the dashboard ends the session.
CLOSE_NORMAL = 1000

#: Sent with CLOSE_ENDED when the add-on's side closes first.
ADD_ON_ENDED = "The add-on ended the screen, for example by restarting. Connect again in a moment."

#: Sent with CLOSE_UNREACHABLE when the add-on sent more than palaia relays.
TOO_BIG = "The add-on sent more at once than palaia passes on, so the screen was closed."


class ScreenUnavailable(RuntimeError):
    """The add-on has no screen to show now; the message says why."""

    def __init__(self, message: str, *, code: int) -> None:
        super().__init__(message)
        self.code = code


class ScreenSource(Protocol):
    async def screen_url(self, upstream_key: str) -> str: ...


def websockify_url(address: str, port: int) -> str:
    """The add-on's VNC WebSocket address."""
    host = f"[{address}]" if ":" in address else address
    return f"ws://{host}:{port}{WEBSOCKIFY_PATH}"


async def relay_screen(websocket: WebSocket, source: ScreenSource, upstream_key: str) -> None:
    """Connect ``websocket`` to the add-on's screen and copy until either side closes.

    The dashboard's handshake is accepted first, so a refusal reaches it as a
    close code and a reason it can show, not as a bare failed connection.
    """
    await websocket.accept()
    try:
        url = await source.screen_url(upstream_key)
    except ScreenUnavailable as exc:
        await websocket.close(code=exc.code, reason=_reason(str(exc)))
        return
    try:
        upstream = await connect(
            url,
            open_timeout=CONNECT_TIMEOUT_SECONDS,
            max_size=MAX_MESSAGE_BYTES,
            compression=None,
            # The dashboard side keeps the connection alive; websockify
            # answers pings, but VNC itself needs none.
            ping_interval=None,
        )
    except (OSError, TimeoutError, InvalidHandshake, InvalidURI) as exc:
        logger.info("screen of %s unreachable: %s", upstream_key, exc)
        await websocket.close(
            code=CLOSE_UNREACHABLE,
            reason="The add-on's screen does not answer. Check that the add-on is running.",
        )
        return
    add_on_ended = False
    try:
        add_on_ended = await _copy_both_ways(websocket, upstream)
    finally:
        await upstream.close()
        with contextlib.suppress(RuntimeError):
            if _closed_for_size(upstream):
                logger.warning(
                    "screen of %s closed: a message over %d bytes", upstream_key, MAX_MESSAGE_BYTES
                )
                await websocket.close(code=CLOSE_UNREACHABLE, reason=TOO_BIG)
            elif add_on_ended:
                await websocket.close(code=CLOSE_ENDED, reason=ADD_ON_ENDED)
            else:
                await websocket.close(code=CLOSE_NORMAL)


def _closed_for_size(upstream: ClientConnection) -> bool:
    """True if the hub closed the add-on's side for a message too big."""
    sent = upstream.protocol.close_sent
    return sent is not None and sent.code == _MESSAGE_TOO_BIG


async def _copy_both_ways(websocket: WebSocket, upstream: ClientConnection) -> bool:
    """Copy until one side ends; True if the add-on's side ended first."""

    async def to_upstream() -> None:
        while True:
            message = await websocket.receive()
            if message["type"] == "websocket.disconnect":
                return
            data = message.get("bytes")
            if data is None:
                data = message.get("text")
            if data is not None:
                await upstream.send(data)

    async def to_dashboard() -> None:
        async for data in upstream:
            if isinstance(data, bytes):
                await websocket.send_bytes(data)
            else:
                await websocket.send_text(data)

    from_dashboard = asyncio.ensure_future(to_upstream())
    from_add_on = asyncio.ensure_future(to_dashboard())
    tasks = [from_dashboard, from_add_on]
    try:
        done, _pending = await asyncio.wait(tasks, return_when=asyncio.FIRST_COMPLETED)
    finally:
        for task in tasks:
            task.cancel()
        results = await asyncio.gather(*tasks, return_exceptions=True)
    for result in results:
        expected = (asyncio.CancelledError, ConnectionClosed, WebSocketDisconnect, RuntimeError)
        if isinstance(result, BaseException) and not isinstance(result, expected):
            raise result
    return from_add_on in done and from_dashboard not in done


def _reason(text: str) -> str:
    """A close reason fits in 123 bytes of UTF-8."""
    encoded = text.encode("utf-8")
    if len(encoded) <= 123:
        return text
    return encoded[:120].decode("utf-8", errors="ignore") + "..."


__all__ = [
    "ADD_ON_ENDED",
    "MAX_MESSAGE_BYTES",
    "TOO_BIG",
    "CLOSE_ENDED",
    "CLOSE_NO_SCREEN",
    "CLOSE_UNREACHABLE",
    "ScreenSource",
    "ScreenUnavailable",
    "relay_screen",
    "websockify_url",
]
