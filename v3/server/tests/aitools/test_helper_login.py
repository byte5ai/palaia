"""SPEC-701 host helper: ``login`` — the tool's own sign-in in a PTY.

Acceptance: "sign-in ... with a fake tool that prints a link and a device
code: ... typed input reaches the tool, the row turns to 'Signed in', and
nothing of the session lands in palaia's data, logs or database".
"""

from __future__ import annotations

import base64
import time
from typing import TYPE_CHECKING, Any

import pytest

if TYPE_CHECKING:
    from _helper_harness import Conn, HelperClient, HelperEnv

LINK = b"https://example.test/device"
CODE = b"FAKE-1234"


def _login(helper: HelperClient, tool: str, action: str = "sign_in") -> Conn:
    conn = helper.connect()
    conn.send(
        {"op": "login", "tool": tool, "action": action, "cols": 90, "rows": 25, "route": None}
    )
    return conn


def _input(conn: Conn, text: str) -> None:
    conn.send({"type": "input", "data": base64.b64encode(text.encode()).decode()})


def _rest(conn: Conn) -> tuple[bytes, list[dict[str, Any]]]:
    """Output until the end, and the non-output frames."""
    output = b""
    others = []
    for frame in conn.frames(timeout=20):
        if frame["type"] == "output":
            output += base64.b64decode(frame["data"])
        else:
            others.append(frame)
    return output, others


@pytest.mark.parametrize(("tool", "resize"), [("codex", True), ("grok", False), ("agy", True)])
def test_sign_in_round_trip(helper: HelperClient, henv: HelperEnv, tool: str, resize: bool) -> None:
    henv.add_tool(tool)
    # detect caches "signed out"; the sign-in must drop that cache.
    assert helper.detect()[tool]["signed_in"] is False
    conn = _login(helper, tool)
    shown = conn.output_until(CODE)
    assert LINK in shown
    if resize:
        conn.send({"type": "resize", "cols": 100, "rows": 30})
    _input(conn, "pasted-code-77\n")
    output, others = _rest(conn)
    shown += output
    assert others == [{"type": "exit", "code": 0, "timed_out": False}]
    # A real terminal: stdin is a tty and the PTY is the controlling terminal.
    assert b"tty=yes" in shown and b"ctty=yes" in shown
    assert (b"size=100x30" if resize else b"size=90x25") in shown
    assert b"Login successful" in shown
    received = henv.tool_state(tool) / f"fake-{tool}-login-input.txt"
    assert received.read_text() == "pasted-code-77"
    assert helper.detect()[tool]["signed_in"] is True
    # Never a shell: the tool's own fixed sign-in command.
    expected = {
        "codex": ["login", "--device-auth"],
        "grok": ["login", "--device-auth"],
        "agy": ["acp", "--login"],
    }[tool]
    assert [c["argv"] for c in henv.calls(tool) if c["argv"] == expected] == [expected]
    # Grok signs in to palaia's own Grok home.
    if tool == "grok":
        assert (henv.grok_home / "fake-grok-auth").exists()
    # Nothing of the session is logged.
    log = helper.log_once_it_has(f"op=login tool={tool}")
    assert "FAKE-1234" not in log and "pasted-code-77" not in log and "example.test" not in log
    assert f"op=login tool={tool}" in log


def test_sign_out(helper: HelperClient, henv: HelperEnv) -> None:
    henv.add_tool("claude", signed_in=True)
    assert helper.detect()["claude"]["signed_in"] is True
    # The restriction check started by detect holds the tool until it ends.
    assert helper.wait_confinement("claude")["confinement"] == "passed"
    output, others = _rest(_login(helper, "claude", "sign_out"))
    assert b"Successfully logged out" in output
    assert others == [{"type": "exit", "code": 0, "timed_out": False}]
    assert helper.detect()["claude"]["signed_in"] is False
    assert ["auth", "logout"] in [c["argv"] for c in henv.calls("claude")]


def test_agy_has_no_sign_out(helper: HelperClient, henv: HelperEnv) -> None:
    henv.add_tool("agy", signed_in=True)
    frames = _login(helper, "agy", "sign_out").frames()
    assert [f["code"] for f in frames] == ["unsupported"]


def test_sign_in_cap(start_helper: Any, henv: HelperEnv) -> None:
    helper = start_helper(PALAIA_TOOLS_LOGIN_LIMIT_SECONDS="2")
    henv.add_tool("codex", login_hang=True)
    started = time.monotonic()
    conn = _login(helper, "codex")
    conn.output_until(CODE)
    _output, others = _rest(conn)
    assert others[-1]["type"] == "exit" and others[-1]["timed_out"] is True
    assert time.monotonic() - started < 12
    pid = henv.calls("codex")[-1]["pid"]
    assert henv.wait_dead(pid, timeout=5)


def _flood_written(henv: HelperEnv, tool: str) -> int:
    progress = henv.tool_state(tool) / f"fake-{tool}-flood.txt"
    return int(progress.read_text()) if progress.exists() else 0


def test_a_slow_reader_holds_the_tool_back(helper: HelperClient, henv: HelperEnv) -> None:
    """While the hub takes no output, the helper reads only a bounded amount
    from the tool's terminal: the tool waits in its own write instead of the
    helper buffering everything it prints (issue #808)."""
    flood = 32 * 1024 * 1024
    henv.add_tool("codex", login_flood=flood, login_hang=True)
    conn = _login(helper, "codex")
    conn.output_until(CODE)
    # Read nothing more for a while: whatever the tool got written by then
    # sits in the PTY, the helper's buffer and the socket.
    time.sleep(3)
    first = _flood_written(henv, "codex")
    time.sleep(1)
    second = _flood_written(henv, "codex")
    assert first == second, "the tool kept writing while nobody read"
    assert second < 4 * 1024 * 1024, f"{second} bytes left the tool with nobody reading"
    pid = henv.calls("codex")[-1]["pid"]
    conn.close()
    assert henv.wait_dead(pid, timeout=10)


def test_a_sign_in_that_prints_too_much_is_stopped(start_helper: Any, henv: HelperEnv) -> None:
    limit = 1024 * 1024
    helper = start_helper(PALAIA_TOOLS_LOGIN_OUTPUT_LIMIT_BYTES=str(limit))
    henv.add_tool("codex", login_flood=4 * limit, login_hang=True)
    conn = _login(helper, "codex")
    output, others = _rest(conn)
    assert len(output) == limit and CODE in output
    assert others == [
        {
            "type": "error",
            "code": "output_limit",
            "message": f"the sign-in printed more than {limit} bytes and was stopped",
        }
    ]
    assert henv.wait_dead(henv.calls("codex")[-1]["pid"], timeout=10)
    assert "op=login tool=codex" in helper.log_once_it_has("outcome=error:output_limit")


def test_hub_closing_kills_the_sign_in(helper: HelperClient, henv: HelperEnv) -> None:
    henv.add_tool("claude", login_hang=True)
    conn = _login(helper, "claude")
    conn.output_until(CODE)
    pid = henv.calls("claude")[-1]["pid"]
    assert henv.pid_alive(pid)
    conn.close()
    assert henv.wait_dead(pid, timeout=10)


def test_close_frame_ends_the_sign_in(helper: HelperClient, henv: HelperEnv) -> None:
    henv.add_tool("claude", login_hang=True)
    conn = _login(helper, "claude")
    conn.output_until(CODE)
    conn.send({"type": "close"})
    _output, others = _rest(conn)
    assert others[-1]["type"] == "exit"
    assert henv.wait_dead(henv.calls("claude")[-1]["pid"], timeout=10)


@pytest.mark.parametrize(
    "frame",
    [
        {"type": "exec", "argv": ["sh"]},
        {"type": "input", "data": "not base64!"},
        {"type": "input", "data": "aGk=", "raw": True},
        {"type": "resize", "cols": 5, "rows": 24},
    ],
)
def test_invalid_terminal_frame_stops_it(
    helper: HelperClient, henv: HelperEnv, frame: dict[str, Any]
) -> None:
    henv.add_tool("claude", login_hang=True)
    conn = _login(helper, "claude")
    conn.output_until(CODE)
    conn.send(frame)
    _output, others = _rest(conn)
    assert others == [{"type": "error", "code": "bad_request", "message": "invalid terminal frame"}]
    assert henv.wait_dead(henv.calls("claude")[-1]["pid"], timeout=10)


def test_second_sign_in_while_busy(helper: HelperClient, henv: HelperEnv) -> None:
    henv.add_tool("codex", login_hang=True)
    first = _login(helper, "codex")
    first.output_until(CODE)
    frames = _login(helper, "codex").frames()
    assert [f["code"] for f in frames] == ["busy"]
    first.close()


def test_not_installed(helper: HelperClient) -> None:
    frames = _login(helper, "grok").frames()
    assert [f["code"] for f in frames] == ["not_found"]
