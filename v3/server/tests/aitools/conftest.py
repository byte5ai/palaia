"""Fixtures for the SPEC-701 host helper tests.

The helper runs as a real subprocess (``python helper.py serve --socket``)
under a temporary ``HOME``, finds only the fake tools in ``fake_tools/``
(through its ``PALAIA_TOOLS_SEARCH_DIRS`` test seam) and installs from local
scripts (``PALAIA_TOOLS_INSTALLER_DIR``). Nothing here is autouse: other
tests in this folder are not affected.
"""

from __future__ import annotations

import base64
import json
import os
import socket
import subprocess
import sys
import time
from collections.abc import Callable, Iterator
from pathlib import Path
from typing import Any

import pytest

from palaia_hub.aitools import helper as helper_module

FAKE_DIR = Path(__file__).parent / "fake_tools"
HELPER_PATH = Path(helper_module.__file__)
#: The interpreter the helper runs on. The host may have only Python 3.9;
#: ``PALAIA_TOOLS_TEST_PYTHON=/path/to/python3.9`` runs this suite's helper
#: processes on it.
HELPER_PYTHON = os.environ.get("PALAIA_TOOLS_TEST_PYTHON") or sys.executable
TOOLS = ("claude", "codex", "agy", "grok")
TOKEN = "tok_ABCdef0123456789.session-xyz"
MCP_URL = "http://127.0.0.1:8420/mcp/curator"


class HelperEnv:
    """The temporary world one helper process lives in."""

    fake_dir = FAKE_DIR
    token = TOKEN
    mcp_url = MCP_URL

    def __init__(self, root: Path) -> None:
        self.root = root
        self.home = root / "home"
        self.bin = root / "bin"
        self.tmp = root / "tmp"
        self.installers = root / "installers"
        for path in (self.home, self.bin, self.tmp, self.installers):
            path.mkdir(parents=True)
        self.state = self.home / ".local" / "state" / "palaia-tools"
        self.grok_home = self.state / "grok-home"
        self.grok_home.mkdir(parents=True, mode=0o700)
        self.log = root / "helper.log"

    def tool_state(self, tool: str) -> Path:
        return self.grok_home if tool == "grok" else self.home

    def add_tool(self, tool: str, *, signed_in: bool = False, **cfg: Any) -> None:
        (self.bin / tool).symlink_to(FAKE_DIR / tool)
        self.configure(tool, **cfg)
        if signed_in:
            self.sign_in(tool)

    def configure(self, tool: str, **cfg: Any) -> None:
        path = self.tool_state(tool) / f"fake-{tool}.json"
        current = json.loads(path.read_text()) if path.exists() else {}
        current.update(cfg)
        path.write_text(json.dumps(current))

    def sign_in(self, tool: str) -> None:
        (self.tool_state(tool) / f"fake-{tool}-auth").write_text("signed in\n")

    @staticmethod
    def pid_alive(pid: int) -> bool:
        return pid_alive(pid)

    @staticmethod
    def wait_dead(pid: int, timeout: float = 10.0) -> bool:
        return wait_dead(pid, timeout)

    def calls(self, tool: str) -> list[dict[str, Any]]:
        path = self.tool_state(tool) / f"fake-{tool}-calls.jsonl"
        if not path.exists():
            return []
        return [json.loads(line) for line in path.read_text().splitlines()]

    def run_calls(self, tool: str) -> list[dict[str, Any]]:
        """Calls that were runs (they carry a prompt)."""
        return [c for c in self.calls(tool) if c.get("prompt") is not None]

    def helper_env(self) -> dict[str, str]:
        return {
            "HOME": str(self.home),
            "PATH": "/usr/bin:/bin",
            "LANG": "C.UTF-8",
            "TMPDIR": str(self.tmp),
            "PALAIA_TOOLS_HUB_UID": str(os.getuid()),
            "PALAIA_TOOLS_SEARCH_DIRS": str(self.bin),
            "PALAIA_TOOLS_INSTALLER_DIR": str(self.installers),
            "PALAIA_TOOLS_KILL_GRACE_SECONDS": "2",
        }


class Conn:
    """One connection to the helper: newline-delimited JSON both ways."""

    def __init__(self, path: Path) -> None:
        self.sock = socket.socket(socket.AF_UNIX, socket.SOCK_STREAM)
        self.sock.connect(str(path))
        self.buffer = b""
        self.raw = b""

    def send(self, message: dict[str, Any]) -> None:
        self.send_raw((json.dumps(message) + "\n").encode())

    def send_raw(self, data: bytes) -> None:
        self.sock.sendall(data)

    def frame(self, timeout: float = 30.0) -> dict[str, Any] | None:
        """The next frame, or ``None`` when the helper closed the connection."""
        deadline = time.monotonic() + timeout
        while b"\n" not in self.buffer:
            remaining = deadline - time.monotonic()
            if remaining <= 0:
                raise TimeoutError("no frame from the helper")
            self.sock.settimeout(remaining)
            try:
                chunk = self.sock.recv(65536)
            except ConnectionResetError:  # closed with our request unread
                chunk = b""
            if not chunk:
                return None
            self.raw += chunk
            self.buffer += chunk
        line, self.buffer = self.buffer.split(b"\n", 1)
        frame: dict[str, Any] = json.loads(line)
        return frame

    def frames(self, timeout: float = 30.0) -> list[dict[str, Any]]:
        result = []
        while (frame := self.frame(timeout)) is not None:
            result.append(frame)
        return result

    def output_until(self, needle: bytes, timeout: float = 15.0) -> bytes:
        """Collect output frames until ``needle`` appeared."""
        seen = b""
        deadline = time.monotonic() + timeout
        while needle not in seen:
            frame = self.frame(max(deadline - time.monotonic(), 0.01))
            assert frame is not None, f"connection closed; output so far: {seen!r}"
            assert frame["type"] == "output", frame
            seen += base64.b64decode(frame["data"])
        return seen

    def close(self) -> None:
        self.sock.close()


class HelperClient:
    def __init__(self, env: HelperEnv, path: Path, proc: subprocess.Popen[bytes]) -> None:
        self.env = env
        self.path = path
        self.proc = proc

    def connect(self) -> Conn:
        return Conn(self.path)

    def request(self, message: dict[str, Any], timeout: float = 30.0) -> list[dict[str, Any]]:
        conn = self.connect()
        try:
            conn.send(message)
            return conn.frames(timeout)
        finally:
            conn.close()

    def detect(self, refresh: bool = False) -> dict[str, dict[str, Any]]:
        (reply,) = self.request({"op": "detect", "refresh": refresh})
        assert reply["type"] == "result", reply
        return {row["tool"]: row for row in reply["tools"]}

    def wait_confinement(self, tool: str, timeout: float = 30.0) -> dict[str, Any]:
        """Poll detect until ``tool``'s restriction check has a verdict."""
        deadline = time.monotonic() + timeout
        while True:
            row = self.detect()[tool]
            if row["confinement"] != "pending" or time.monotonic() > deadline:
                return row
            time.sleep(0.2)

    def run(
        self, tool: str, prompt: str = "Tidy up the inbox.", **overrides: Any
    ) -> dict[str, Any]:
        message = {
            "op": "run",
            "tool": tool,
            "prompt": prompt,
            "mcp_url": MCP_URL,
            "token": TOKEN,
            "timeout": 60,
            "max_turns": 7,
        }
        message.update(overrides)
        (reply,) = self.request(message, timeout=90)
        return reply

    def log(self) -> str:
        return self.env.log.read_text(errors="replace")


@pytest.fixture
def henv(tmp_path: Path) -> HelperEnv:
    return HelperEnv(tmp_path)


@pytest.fixture
def start_helper(henv: HelperEnv) -> Iterator[Callable[..., HelperClient]]:
    """Start a helper subprocess; keyword arguments override its environment."""
    procs: list[subprocess.Popen[bytes]] = []

    def start(**overrides: str) -> HelperClient:
        path = henv.root / f"h{len(procs)}.sock"
        env = henv.helper_env()
        env.update(overrides)
        with open(henv.log, "ab") as log:
            proc = subprocess.Popen(
                [HELPER_PYTHON, "-I", str(HELPER_PATH), "serve", "--socket", str(path)],
                env=env,
                stdin=subprocess.DEVNULL,
                stdout=log,
                stderr=log,
            )
        procs.append(proc)
        deadline = time.monotonic() + 10
        while not path.exists():
            if proc.poll() is not None or time.monotonic() > deadline:
                pytest.fail(f"helper did not start:\n{henv.log.read_text()}")
            time.sleep(0.02)
        return HelperClient(henv, path, proc)

    yield start
    for proc in procs:
        proc.terminate()
        try:
            proc.wait(timeout=10)
        except subprocess.TimeoutExpired:
            proc.kill()
            proc.wait()


@pytest.fixture
def helper(start_helper: Callable[..., HelperClient]) -> HelperClient:
    return start_helper()


def pid_alive(pid: int) -> bool:
    try:
        os.kill(pid, 0)
    except ProcessLookupError:
        return False
    # A zombie still answers kill(0); it has stopped running.
    try:
        with open(f"/proc/{pid}/stat") as handle:
            return handle.read().split(") ", 1)[1][0] != "Z"
    except OSError:
        return False


def wait_dead(pid: int, timeout: float = 10.0) -> bool:
    deadline = time.monotonic() + timeout
    while pid_alive(pid):
        if time.monotonic() > deadline:
            return False
        time.sleep(0.05)
    return True
