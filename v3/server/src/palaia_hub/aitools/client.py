"""The hub's side of the host helper's socket (SPEC-701 "The host helper").

The helper (:mod:`palaia_hub.aitools.helper`, running on the host as the
user whose AI tools it starts) listens on a Unix socket that the installer
mounts into the hub container; ``PALAIA_TOOLS_SOCKET`` names it. One request
per connection, newline-delimited JSON both ways:

* ``detect`` and ``run`` answer with one ``result`` (or ``error``) frame;
* ``install`` and ``login`` stream ``output`` frames (base64 bytes) and end
  with one ``exit`` frame; ``login`` also reads ``input``/``resize``/``close``
  frames from the hub while it runs.

Every frame is checked here before anything else in the hub sees it: a frame
that is not a JSON object of a known ``type`` with the expected field types
ends the exchange with :class:`HelperProtocolError`. Fields the hub does not
know are dropped, so nothing the helper might add in a later version is
passed on or stored unread.

Nothing that passes through ``install`` or ``login`` is logged or parsed
here; the callers relay the bytes and forget them.

No socket (compose and store installs have no helper) is not an error the
caller has to decode: :meth:`HelperClient.unavailable_reason` says so in
plain words, naming the API-key alternative.
"""

from __future__ import annotations

import asyncio
import base64
import binascii
import contextlib
import json
import os
import stat
from collections.abc import AsyncGenerator, AsyncIterator
from dataclasses import dataclass
from pathlib import Path
from typing import Any, Literal

from pydantic import BaseModel, ConfigDict, Field, ValidationError

from .model_settings import TOOL_NAMES, ToolName

#: The environment variable naming the helper's socket inside the container.
SOCKET_ENV = "PALAIA_TOOLS_SOCKET"

#: What the dashboard shows when this hub has no helper to talk to.
NO_HELPER_REASON = (
    "No AI tools helper is installed for this palaia server, so palaia cannot use "
    "AI tools on it. The helper comes with the palaia installer (get-palaia.sh) and "
    "the Raspberry Pi image; Docker Compose and app-store installs have none. Use an "
    "API key instead, or reinstall palaia with its installer to use your AI tools."
)

#: Seconds to wait for the socket to accept a connection.
CONNECT_TIMEOUT = 5.0

#: Seconds a ``detect`` may take (a probe run for a tool without a status
#: command can take a while on a cold cache).
DETECT_TIMEOUT = 120.0

#: Extra seconds on top of a run's own time limit before the hub gives up
#: waiting for the helper's answer. The helper enforces the limit itself;
#: this only stops a wedged helper from wedging the hub.
RUN_GRACE_SECONDS = 60.0

#: Seconds an install may run before the hub stops waiting for it.
INSTALL_TIMEOUT = 1800.0

#: Hard cap on one login session (SPEC-701: "closes after 15 minutes at the
#: latest"). The helper enforces the same cap on its side.
LOGIN_MAX_SECONDS = 15 * 60

#: Longest line the hub accepts from the helper. A run's final text can be
#: long; a single frame beyond this is a protocol error, not a memory sink.
MAX_FRAME_BYTES = 16 * 1024 * 1024

#: Longest chunk the hub forwards in one ``input`` frame.
MAX_INPUT_BYTES = 64 * 1024

LoginAction = Literal["sign_in", "sign_out"]


class HelperUnavailable(RuntimeError):
    """There is no helper to ask: no socket configured, none there, or it
    refused the connection. The message is plain and names the way out."""


class HelperError(RuntimeError):
    """The helper answered with ``{"type": "error"}``."""

    def __init__(self, code: str, message: str) -> None:
        super().__init__(message)
        self.code = code
        self.message = message


class HelperProtocolError(RuntimeError):
    """The helper sent something that is not a valid frame of this protocol."""


# ----------------------------------------------------------- plain messages

#: Every error code the helper sends (``helper.py``, ``_send_error``), as the
#: dashboard and the curator show it: plain words, what to do. The helper's
#: own message is for its journal; it names internals and is not shown.
HELPER_ERROR_MESSAGES: dict[str, str] = {
    "bad_request": (
        "palaia and its helper on the server do not understand each other. Update "
        "palaia with its installer so both are the same version."
    ),
    "not_confined": (
        "palaia cannot keep this tool confined on this server, so it does not use it. "
        "Settings > AI tools shows why."
    ),
    "busy": (
        "palaia is already installing, signing in to or running this tool. Wait until "
        "that finishes, then try again."
    ),
    "not_found": "This tool is not installed on the server.",
    "unsupported": "This tool has no sign-out command; sign out inside the tool itself.",
    "start_failed": "The tool could not be started on the server.",
    "output_limit": (
        "The sign-in printed far more than a sign-in does, so palaia stopped it. "
        "Start the sign-in again."
    ),
    "internal": "The helper on the server ran into an error. Check again in a moment.",
}

#: For a code this hub does not know (a newer helper, say).
UNKNOWN_HELPER_ERROR = (
    "The helper on the server refused this request. Check again in a moment; if it "
    "keeps happening, update palaia with its installer."
)

#: For a frame that is not this protocol.
PROTOCOL_ERROR_MESSAGE = (
    "palaia's helper on the server answered something palaia does not understand. "
    "Update palaia with its installer so both are the same version."
)

#: The HTTP status each helper code maps to: 409 for "not now / not in this
#: state", 502 for a helper that failed or speaks another version.
_HELPER_ERROR_STATUS: dict[str, int] = {
    "bad_request": 502,
    "not_confined": 409,
    "busy": 409,
    "not_found": 409,
    "unsupported": 409,
    "start_failed": 502,
    "output_limit": 502,
    "internal": 502,
}


@dataclass(frozen=True)
class HelperFailure:
    """A failed helper exchange as the hub reports it.

    ``code`` is stable for the dashboard to switch on: the helper's own code
    when this hub knows it, else ``helper_error``; ``helper_unavailable`` when
    there is no helper to ask; ``helper_protocol`` for a garbled answer.
    """

    status: int
    code: str
    detail: str


def describe_failure(exc: BaseException) -> HelperFailure:
    """The plain, user-facing form of a helper exception (never raises)."""
    if isinstance(exc, HelperUnavailable):
        return HelperFailure(503, "helper_unavailable", str(exc) or NO_HELPER_REASON)
    if isinstance(exc, HelperError):
        if exc.code in HELPER_ERROR_MESSAGES:
            return HelperFailure(
                _HELPER_ERROR_STATUS[exc.code], exc.code, HELPER_ERROR_MESSAGES[exc.code]
            )
        return HelperFailure(502, "helper_error", UNKNOWN_HELPER_ERROR)
    return HelperFailure(502, "helper_protocol", PROTOCOL_ERROR_MESSAGE)


# --------------------------------------------------------------------- frames


class _Frame(BaseModel):
    # Strict on what the hub uses, deaf to anything else: a field the helper
    # adds later is dropped here, never forwarded or stored.
    model_config = ConfigDict(extra="ignore", strict=True)


class HelperInfo(_Frame):
    """Who and where the helper is (``detect``'s ``helper`` object)."""

    version: str
    user: str
    arch: str
    glibc: str | None = None
    mem_mb: int


Confinement = Literal["passed", "failed", "pending"]


class ToolStatus(_Frame):
    """One tool, as the helper's ``detect`` reports it."""

    tool: ToolName
    found: bool
    path: str | None = None
    version: str | None = None
    signed_in: bool | None = None
    plan: str | None = None
    confinement: Confinement
    confinement_reason: str | None = None
    can_sign_out: bool = False
    sign_in_hint: str | None = None


class DetectResult(_Frame):
    """``detect``'s answer."""

    helper: HelperInfo
    tools: list[ToolStatus]

    def tool(self, name: str) -> ToolStatus | None:
        return next((row for row in self.tools if row.tool == name), None)


class RunUsage(_Frame):
    input_tokens: int = Field(default=0, ge=0)
    output_tokens: int = Field(default=0, ge=0)


class RunResult(_Frame):
    """``run``'s answer."""

    exit_code: int
    timed_out: bool
    limit_hit: bool
    #: The run failed and the tool's own status, checked again right after,
    #: says it is not signed in (an expired or revoked sign-in). A helper
    #: older than this field never sends it.
    signed_out: bool = False
    text: str
    usage: RunUsage = Field(default_factory=RunUsage)
    # A float on the wire; JSON has no int/float distinction worth failing on.
    duration_seconds: float = Field(default=0.0, strict=False)
    error: str | None = None


@dataclass(frozen=True, slots=True)
class OutputFrame:
    """Raw bytes a tool wrote to its terminal. Relayed, never read."""

    data: bytes


@dataclass(frozen=True, slots=True)
class ExitFrame:
    """The command ended."""

    code: int
    timed_out: bool = False


StreamFrame = OutputFrame | ExitFrame


def _decode_line(line: bytes) -> dict[str, Any]:
    try:
        payload = json.loads(line)
    except (ValueError, UnicodeDecodeError) as exc:
        raise HelperProtocolError("the AI tools helper sent a line that is not JSON") from exc
    if not isinstance(payload, dict) or not isinstance(payload.get("type"), str):
        raise HelperProtocolError("the AI tools helper sent a frame without a type")
    return payload


def _raise_if_error(payload: dict[str, Any]) -> None:
    if payload["type"] != "error":
        return
    code = payload.get("code")
    message = payload.get("message")
    if not isinstance(code, str) or not isinstance(message, str):
        raise HelperProtocolError("the AI tools helper sent a malformed error frame")
    raise HelperError(code, message)


def _stream_frame(payload: dict[str, Any]) -> StreamFrame:
    _raise_if_error(payload)
    kind = payload["type"]
    if kind == "output":
        data = payload.get("data")
        if not isinstance(data, str):
            raise HelperProtocolError("the AI tools helper sent an output frame without data")
        try:
            return OutputFrame(base64.b64decode(data, validate=True))
        except (binascii.Error, ValueError) as exc:
            raise HelperProtocolError("the AI tools helper sent output that is not base64") from exc
    if kind == "exit":
        code = payload.get("code")
        timed_out = payload.get("timed_out", False)
        if type(code) is not int or not isinstance(timed_out, bool):
            raise HelperProtocolError("the AI tools helper sent a malformed exit frame")
        return ExitFrame(code=code, timed_out=timed_out)
    raise HelperProtocolError(f"the AI tools helper sent an unexpected {kind!r} frame")


def _check_tool(tool: str) -> ToolName:
    if tool not in TOOL_NAMES:
        raise ValueError(f"unknown AI tool {tool!r}; palaia knows {', '.join(TOOL_NAMES)}")
    return tool


# -------------------------------------------------------------- connections


class _Connection:
    """One request/response exchange over the helper's socket."""

    def __init__(self, reader: asyncio.StreamReader, writer: asyncio.StreamWriter) -> None:
        self.reader = reader
        self.writer = writer

    async def send(self, frame: dict[str, Any]) -> None:
        self.writer.write(json.dumps(frame, separators=(",", ":")).encode("utf-8") + b"\n")
        await self.writer.drain()

    async def receive(self) -> dict[str, Any] | None:
        """The next frame, or ``None`` at a clean end of stream."""
        try:
            line = await self.reader.readline()
        except ValueError as exc:  # LimitOverrunError surfaces as ValueError
            raise HelperProtocolError("the AI tools helper sent an oversized frame") from exc
        if not line:
            return None
        if not line.endswith(b"\n"):
            raise HelperProtocolError("the AI tools helper closed the connection mid-frame")
        return _decode_line(line)

    async def close(self) -> None:
        self.writer.close()
        with contextlib.suppress(OSError, ConnectionError):
            await self.writer.wait_closed()


class LoginSession:
    """A running sign-in or sign-out command, as a duplex byte stream.

    ``frames()`` yields what the tool prints and finally its exit;
    ``send_input``/``resize`` reach the tool's terminal. Closing the session
    (or leaving its ``async with``) ends the command: the helper kills it on
    the hub's ``close`` frame or end of stream.
    """

    def __init__(self, connection: _Connection) -> None:
        self._connection = connection
        self._closed = False
        self._write_lock = asyncio.Lock()

    async def send_input(self, data: bytes) -> None:
        if self._closed or not data:
            return
        for start in range(0, len(data), MAX_INPUT_BYTES):
            chunk = data[start : start + MAX_INPUT_BYTES]
            await self._send({"type": "input", "data": base64.b64encode(chunk).decode("ascii")})

    async def resize(self, cols: int, rows: int) -> None:
        if self._closed:
            return
        await self._send({"type": "resize", "cols": int(cols), "rows": int(rows)})

    async def _send(self, frame: dict[str, Any]) -> None:
        async with self._write_lock:
            try:
                await self._connection.send(frame)
            except (OSError, ConnectionError):
                # The command already ended; its exit frame (or the end of
                # stream) tells the reader side.
                self._closed = True

    async def frames(self) -> AsyncIterator[StreamFrame]:
        while True:
            payload = await self._connection.receive()
            if payload is None:
                raise HelperProtocolError("the AI tools helper ended the session without an exit")
            frame = _stream_frame(payload)
            yield frame
            if isinstance(frame, ExitFrame):
                return

    async def aclose(self) -> None:
        if self._closed:
            await self._connection.close()
            return
        self._closed = True
        with contextlib.suppress(OSError, ConnectionError):
            await self._connection.send({"type": "close"})
        await self._connection.close()

    async def __aenter__(self) -> LoginSession:
        return self

    async def __aexit__(self, *exc: object) -> None:
        await self.aclose()


class HelperClient:
    """Talks to the host helper over its Unix socket.

    Args:
        socket_path: the helper's socket. ``None`` means this hub has no
            helper (no ``PALAIA_TOOLS_SOCKET``): every call raises
            :class:`HelperUnavailable` with :data:`NO_HELPER_REASON`.
        connect_timeout: seconds to wait for the socket to accept.
    """

    def __init__(
        self, socket_path: Path | str | None, *, connect_timeout: float = CONNECT_TIMEOUT
    ) -> None:
        self.socket_path = Path(socket_path) if socket_path else None
        self._connect_timeout = connect_timeout

    @classmethod
    def from_env(cls, environ: dict[str, str] | None = None) -> HelperClient:
        env = os.environ if environ is None else environ
        return cls(env.get(SOCKET_ENV, "").strip() or None)

    def unavailable_reason(self) -> str | None:
        """Why there is no helper to ask, or ``None`` when its socket is there.

        A socket that exists but does not answer is only found out by
        connecting; :meth:`detect` reports that case.
        """
        if self.socket_path is None:
            return NO_HELPER_REASON
        try:
            mode = self.socket_path.stat().st_mode
        except OSError:
            return NO_HELPER_REASON
        if not stat.S_ISSOCK(mode):
            return NO_HELPER_REASON
        return None

    async def _connect(self) -> _Connection:
        reason = self.unavailable_reason()
        if reason is not None or self.socket_path is None:
            raise HelperUnavailable(reason or NO_HELPER_REASON)
        try:
            reader, writer = await asyncio.wait_for(
                asyncio.open_unix_connection(str(self.socket_path), limit=MAX_FRAME_BYTES),
                timeout=self._connect_timeout,
            )
        except (TimeoutError, OSError) as exc:
            raise HelperUnavailable(
                "The AI tools helper on this palaia server is not answering. Fix: on the "
                "server, run `sudo systemctl restart palaia-tools.socket`, or reinstall "
                "palaia with its installer."
            ) from exc
        return _Connection(reader, writer)

    async def _single(self, request: dict[str, Any], *, timeout: float) -> dict[str, Any]:
        """Send one request and read its one ``result`` frame."""
        connection = await self._connect()
        try:
            await connection.send(request)
            try:
                payload = await asyncio.wait_for(connection.receive(), timeout=timeout)
            except TimeoutError as exc:
                raise HelperUnavailable(
                    "The AI tools helper did not answer in time. Fix: try again; if it keeps "
                    "happening, restart it on the server with `sudo systemctl restart "
                    "palaia-tools.service`."
                ) from exc
            except (OSError, ConnectionError) as exc:
                raise HelperUnavailable("The AI tools helper closed the connection.") from exc
        finally:
            await connection.close()
        if payload is None:
            raise HelperProtocolError("the AI tools helper closed the connection without answering")
        _raise_if_error(payload)
        if payload["type"] != "result":
            raise HelperProtocolError(
                f"the AI tools helper sent an unexpected {payload['type']!r} frame"
            )
        return payload

    async def detect(self, *, refresh: bool = False) -> DetectResult:
        """Which tools exist on the server, signed in or not, confined or not."""
        payload = await self._single(
            {"op": "detect", "refresh": bool(refresh)}, timeout=DETECT_TIMEOUT
        )
        try:
            return DetectResult.model_validate(payload)
        except ValidationError as exc:
            raise HelperProtocolError("the AI tools helper sent a malformed detect result") from exc

    async def run(
        self,
        *,
        tool: str,
        prompt: str,
        mcp_url: str,
        token: str,
        timeout: int,
        max_turns: int,
    ) -> RunResult:
        """One confined session of ``tool``; returns once it has ended."""
        request = {
            "op": "run",
            "tool": _check_tool(tool),
            "prompt": prompt,
            "mcp_url": mcp_url,
            "token": token,
            "timeout": int(timeout),
            "max_turns": int(max_turns),
        }
        payload = await self._single(request, timeout=float(timeout) + RUN_GRACE_SECONDS)
        try:
            return RunResult.model_validate(payload)
        except ValidationError as exc:
            raise HelperProtocolError("the AI tools helper sent a malformed run result") from exc

    async def install(self, tool: str) -> AsyncGenerator[StreamFrame, None]:
        """Run ``tool``'s official installer; yield its output, then its exit."""
        request = {"op": "install", "tool": _check_tool(tool)}
        connection = await self._connect()
        loop = asyncio.get_running_loop()
        deadline = loop.time() + INSTALL_TIMEOUT
        try:
            await connection.send(request)
            while True:
                # A deadline per read, not one timeout around the loop: this
                # is a generator, and a scope spanning its `yield` would
                # cancel whatever the consumer is doing at that moment.
                try:
                    payload = await asyncio.wait_for(
                        connection.receive(), timeout=max(0.0, deadline - loop.time())
                    )
                except TimeoutError as exc:
                    raise HelperUnavailable(
                        "The install did not finish within 30 minutes and was stopped."
                    ) from exc
                if payload is None:
                    raise HelperProtocolError(
                        "the AI tools helper ended the install without an exit"
                    )
                frame = _stream_frame(payload)
                yield frame
                if isinstance(frame, ExitFrame):
                    return
        finally:
            await connection.close()

    async def login(self, tool: str, action: LoginAction, cols: int, rows: int) -> LoginSession:
        """Start ``tool``'s sign-in (or sign-out) in a terminal on the server."""
        if action not in ("sign_in", "sign_out"):
            raise ValueError(f"unknown login action {action!r}")
        request = {
            "op": "login",
            "tool": _check_tool(tool),
            "action": action,
            "cols": max(20, min(500, int(cols))),
            "rows": max(5, min(200, int(rows))),
        }
        connection = await self._connect()
        try:
            await connection.send(request)
        except (OSError, ConnectionError) as exc:
            await connection.close()
            raise HelperUnavailable("The AI tools helper closed the connection.") from exc
        return LoginSession(connection)


__all__ = [
    "HELPER_ERROR_MESSAGES",
    "LOGIN_MAX_SECONDS",
    "NO_HELPER_REASON",
    "PROTOCOL_ERROR_MESSAGE",
    "SOCKET_ENV",
    "UNKNOWN_HELPER_ERROR",
    "DetectResult",
    "ExitFrame",
    "HelperClient",
    "HelperError",
    "HelperFailure",
    "HelperInfo",
    "HelperProtocolError",
    "HelperUnavailable",
    "LoginAction",
    "LoginSession",
    "OutputFrame",
    "RunResult",
    "RunUsage",
    "StreamFrame",
    "ToolStatus",
    "describe_failure",
]
