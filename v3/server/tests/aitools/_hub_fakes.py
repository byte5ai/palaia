"""A fake host helper for the hub-side SPEC-701 tests.

:class:`FakeHelper` listens on a real Unix socket (in its own thread and
event loop, so the hub under test talks to it exactly as it talks to the
real helper) and speaks the contract's protocol: one request per
connection, newline-delimited JSON. Its "tools" are plain dictionaries the
test sets up; its sign-in prints a link, a device code and
:data:`FAKE_SECRET`, a credential-looking string that must never land in
palaia's data or logs.
"""

from __future__ import annotations

import asyncio
import base64
import json
import shutil
import tempfile
import threading
from collections.abc import Callable
from pathlib import Path
from typing import Any

TOOLS = ("claude", "codex", "agy", "grok")

#: Looks like a credential; the scan tests assert it never reaches palaia.
FAKE_SECRET = "sk-ant-oat01-FAKEsecretTOKEN0123456789abcdefXYZ"
LINK = "https://example.test/device"
CODE = "FAKE-1234"

#: Install output, with "ü" split across two frames on purpose.
INSTALL_FRAMES = (b"Installing fake tool \xc3", b"\xbc ...\n", b"done\n")


def short_socket_dir() -> Path:
    """A short directory for a Unix socket (paths are capped at ~107 bytes)."""
    return Path(tempfile.mkdtemp(prefix="plt-"))


def _row(tool: str) -> dict[str, Any]:
    return {
        "tool": tool,
        "found": False,
        "path": None,
        "version": None,
        "signed_in": None,
        "plan": None,
        "confinement": "pending",
        "confinement_reason": None,
        "can_sign_out": False,
        "sign_in_hint": None,
    }


class FakeHelper:
    """The helper's protocol over a Unix socket, scripted by the test."""

    def __init__(self) -> None:
        self.dir = short_socket_dir()
        self.path = self.dir / "helper.sock"
        self.tools: dict[str, dict[str, Any]] = {tool: _row(tool) for tool in TOOLS}
        self.helper = {
            "version": "1.1.0",
            "route_enforcement": "landlock",
            "route_enforcement_reason": None,
            "user": "palaia-tools",
            "arch": "x86_64",
            "glibc": "2.39",
            "mem_mb": 8192,
            "unknown_future_field": "dropped by the hub",
        }
        self.requests: list[dict[str, Any]] = []
        self.login_input = bytearray()
        self.resizes: list[tuple[int, int]] = []
        self.login_closed = threading.Event()
        #: ``op -> (code, message)``: answer that op with an error frame.
        self.errors: dict[str, tuple[str, str]] = {}
        #: Called (in a worker thread) for every ``run``; returns the result.
        self.run_handler: Callable[[dict[str, Any]], dict[str, Any]] | None = None
        #: Answer as a 1.0 helper does (no ``route`` key, no ``route_check``).
        self.legacy = False
        #: ``route_check``'s answer (without its ``type``).
        self.route_check_result: dict[str, Any] = {
            "enforced": True,
            "via_route": {"ok": True, "address": "203.0.113.7", "error": None},
            "direct_blocked": True,
        }
        self._loop: asyncio.AbstractEventLoop | None = None
        self._server: asyncio.AbstractServer | None = None
        self._thread: threading.Thread | None = None
        self._ready = threading.Event()

    # ----------------------------------------------------------- set-up

    def set_tool(self, tool: str, **fields: Any) -> None:
        self.tools[tool].update(fields)

    def ready_tool(self, tool: str) -> None:
        """Found, signed in, confinement passed: usable."""
        self.set_tool(
            tool,
            found=True,
            path=f"/home/user/.local/bin/{tool}",
            version="1.2.3",
            signed_in=True,
            plan="max",
            confinement="passed",
            can_sign_out=True,
        )

    def ops(self) -> list[str]:
        return [request["op"] for request in self.requests]

    # ------------------------------------------------------------ server

    def start(self) -> FakeHelper:
        self._thread = threading.Thread(target=self._run, daemon=True)
        self._thread.start()
        assert self._ready.wait(10), "fake helper did not start"
        return self

    def _run(self) -> None:
        loop = asyncio.new_event_loop()
        self._loop = loop

        async def main() -> None:
            self._server = await asyncio.start_unix_server(
                self._handle, path=str(self.path), limit=16 * 1024 * 1024
            )
            self._ready.set()
            async with self._server:
                await self._server.serve_forever()

        try:
            loop.run_until_complete(main())
        except asyncio.CancelledError:
            pass
        finally:
            loop.close()

    def stop(self) -> None:
        if self._loop is not None and self._server is not None:

            def _close() -> None:
                assert self._server is not None
                self._server.close()
                for task in asyncio.all_tasks(self._loop):
                    task.cancel()

            self._loop.call_soon_threadsafe(_close)
        if self._thread is not None:
            self._thread.join(10)
        shutil.rmtree(self.dir, ignore_errors=True)

    async def _handle(self, reader: asyncio.StreamReader, writer: asyncio.StreamWriter) -> None:
        async def send(frame: dict[str, Any]) -> None:
            writer.write(json.dumps(frame).encode() + b"\n")
            await writer.drain()

        async def output(data: bytes) -> None:
            await send({"type": "output", "data": base64.b64encode(data).decode()})

        try:
            line = await reader.readline()
            request = json.loads(line)
            self.requests.append(request)
            op = request.get("op")
            if self.legacy and op == "route_check":
                await send(
                    {
                        "type": "error",
                        "code": "bad_request",
                        "message": "unknown op; known: detect, install, login, run",
                    }
                )
            elif self.legacy and "route" in request:
                keys = ", ".join(sorted(k for k in request if k != "route"))
                await send(
                    {
                        "type": "error",
                        "code": "bad_request",
                        "message": f"op {op} takes exactly the keys: {keys}",
                    }
                )
            elif op in self.errors:
                code, message = self.errors[op]
                await send({"type": "error", "code": code, "message": message})
            elif op == "detect":
                await send(
                    {
                        "type": "result",
                        "helper": dict(self.helper),
                        "tools": [dict(row) for row in self.tools.values()],
                    }
                )
            elif op == "run":
                handler = self.run_handler
                if handler is None:
                    result: dict[str, Any] = {
                        "exit_code": 0,
                        "timed_out": False,
                        "limit_hit": False,
                        "text": "nothing to do",
                        "usage": {"input_tokens": 10, "output_tokens": 2},
                        "duration_seconds": 0.1,
                        "error": None,
                    }
                else:
                    result = await asyncio.to_thread(handler, request)
                await send({"type": "result", **result})
            elif op == "route_check":
                await send({"type": "route_check", **self.route_check_result})
            elif op == "install":
                for chunk in INSTALL_FRAMES:
                    await output(chunk)
                self.set_tool(request["tool"], found=True, signed_in=False)
                await send({"type": "exit", "code": 0, "timed_out": False})
            elif op == "login" and request.get("action") == "sign_out":
                await output(b"Successfully logged out " + FAKE_SECRET.encode() + b"\n")
                self.set_tool(request["tool"], signed_in=False, confinement="pending")
                await send({"type": "exit", "code": 0, "timed_out": False})
            elif op == "login":
                await self._login(request, reader, send, output)
            else:
                await send({"type": "error", "code": "bad_request", "message": "unknown op"})
        except (ConnectionError, json.JSONDecodeError):
            pass
        finally:
            writer.close()
            try:
                await writer.wait_closed()
            except (ConnectionError, OSError):
                pass

    async def _login(
        self,
        request: dict[str, Any],
        reader: asyncio.StreamReader,
        send: Callable[[dict[str, Any]], Any],
        output: Callable[[bytes], Any],
    ) -> None:
        await output(
            f"Open this link in your browser and sign in:\r\n   {LINK}\r\n"
            f"Enter this one-time code:\r\n   {CODE}\r\n"
            f"session {FAKE_SECRET}\r\n".encode()
        )
        while True:
            line = await reader.readline()
            if not line:
                self.login_closed.set()
                return
            frame = json.loads(line)
            if frame["type"] == "close":
                self.login_closed.set()
                return
            if frame["type"] == "resize":
                self.resizes.append((frame["cols"], frame["rows"]))
                continue
            if frame["type"] == "input":
                data = base64.b64decode(frame["data"])
                self.login_input.extend(data)
                await output(data)  # a terminal echoes what is typed
                if b"\r" in data or b"\n" in data:
                    await output(b"\r\nLogin successful " + FAKE_SECRET.encode() + b"\r\n")
                    self.set_tool(request["tool"], signed_in=True, confinement="passed")
                    await send({"type": "exit", "code": 0, "timed_out": False})
                    return


__all__ = [
    "CODE",
    "FAKE_SECRET",
    "INSTALL_FRAMES",
    "LINK",
    "TOOLS",
    "FakeHelper",
    "short_socket_dir",
]
