"""SPEC-701 host helper: the closed request set, the peer check, the socket.

Acceptance: "the helper rejects any request that is not detect, run, install
or login with a known tool; the hub cannot pass flags or commands".
"""

from __future__ import annotations

import contextlib
import json
import os
import stat
from typing import TYPE_CHECKING, Any

import pytest
from _helper_harness import NO_ROUTES

from palaia_hub.aitools import helper as h

if TYPE_CHECKING:
    from _helper_harness import HelperClient, HelperEnv

TOKEN = "tok_ABCdef0123456789.session-xyz"
GOOD_RUN: dict[str, Any] = {
    "op": "run",
    "tool": "claude",
    "prompt": "Tidy up.",
    "mcp_url": "http://127.0.0.1:8420/mcp/curator",
    "token": TOKEN,
    "timeout": 300,
    "max_turns": 20,
    "route": None,
}
GOOD_LOGIN: dict[str, Any] = {
    "op": "login",
    "tool": "codex",
    "action": "sign_in",
    "cols": 80,
    "rows": 24,
    "route": None,
}


def _with(base: dict[str, Any], **changes: Any) -> dict[str, Any]:
    result = dict(base)
    for key, value in changes.items():
        if value is _DROP:
            result.pop(key)
        else:
            result[key] = value
    return result


_DROP = object()


@pytest.mark.parametrize(
    "request_",
    [
        {
            "op": "detect",
            "refresh": False,
            "route": NO_ROUTES,
        },
        {
            "op": "detect",
            "refresh": True,
            "route": NO_ROUTES,
        },
        GOOD_RUN,
        _with(GOOD_RUN, tool="grok", timeout=30, max_turns=1),
        _with(GOOD_RUN, timeout=3600, max_turns=200, mcp_url="https://hub.example:8443/mcp"),
        {"op": "install", "tool": "agy", "route": None},
        GOOD_LOGIN,
        _with(GOOD_LOGIN, action="sign_out", cols=500, rows=200),
        _with(GOOD_LOGIN, cols=20, rows=5),
    ],
)
def test_valid_requests_pass(request_: dict[str, Any]) -> None:
    parsed, problem = h.parse_request(json.dumps(request_).encode())
    assert problem is None
    assert parsed == request_


@pytest.mark.parametrize(
    ("line", "field"),
    [
        (b"not json", "JSON"),
        (b"[1, 2]", "JSON"),
        (b'"detect"', "JSON"),
        (b"\xff\xfe", "JSON"),
        (b'{"op": "detect", "refresh": false, "refresh": true}', "JSON"),
        (b'{"op": "run", "timeout": NaN}', "JSON"),
        (json.dumps({"op": "shell", "command": "id"}).encode(), "op"),
        (json.dumps({"op": "DETECT", "refresh": False}).encode(), "op"),
        (json.dumps({"op": 1}).encode(), "op"),
        (json.dumps({"refresh": False}).encode(), "op"),
        # extra key / missing key
        (json.dumps({"op": "detect", "refresh": False, "argv": ["--yolo"]}).encode(), "keys"),
        (json.dumps({"op": "detect"}).encode(), "keys"),
        (json.dumps(_with(GOOD_RUN, flags=["--dangerously-skip-permissions"])).encode(), "keys"),
        (json.dumps(_with(GOOD_RUN, token=_DROP)).encode(), "keys"),
        (json.dumps({"op": "install", "tool": "codex", "url": "https://evil"}).encode(), "keys"),
        (json.dumps(_with(GOOD_LOGIN, command="bash")).encode(), "keys"),
        # wrong type
        (json.dumps({"op": "detect", "refresh": 1}).encode(), "refresh"),
        (json.dumps({"op": "detect", "refresh": "true"}).encode(), "refresh"),
        (json.dumps(_with(GOOD_RUN, timeout=True)).encode(), "timeout"),
        (json.dumps(_with(GOOD_RUN, timeout=300.0)).encode(), "timeout"),
        (json.dumps(_with(GOOD_RUN, max_turns="5")).encode(), "max_turns"),
        (json.dumps(_with(GOOD_RUN, prompt=["a"])).encode(), "prompt"),
        (json.dumps(_with(GOOD_LOGIN, cols=None)).encode(), "cols"),
        # unknown tool, or a flag smuggled into the tool name
        (json.dumps({"op": "install", "tool": "bash"}).encode(), "tool"),
        (json.dumps({"op": "install", "tool": "Claude"}).encode(), "tool"),
        (json.dumps({"op": "install", "tool": "claude --yolo"}).encode(), "tool"),
        (json.dumps({"op": "install", "tool": "claude; rm -rf ~"}).encode(), "tool"),
        (json.dumps(_with(GOOD_RUN, tool="../claude")).encode(), "tool"),
        (json.dumps(_with(GOOD_LOGIN, tool="codex login --api-key x")).encode(), "tool"),
        # out of range
        (json.dumps(_with(GOOD_RUN, timeout=29)).encode(), "timeout"),
        (json.dumps(_with(GOOD_RUN, timeout=3601)).encode(), "timeout"),
        (json.dumps(_with(GOOD_RUN, max_turns=0)).encode(), "max_turns"),
        (json.dumps(_with(GOOD_RUN, max_turns=201)).encode(), "max_turns"),
        (json.dumps(_with(GOOD_RUN, prompt="")).encode(), "prompt"),
        (json.dumps(_with(GOOD_RUN, prompt="x" * 400_001)).encode(), "prompt"),
        (json.dumps(_with(GOOD_LOGIN, cols=19)).encode(), "cols"),
        (json.dumps(_with(GOOD_LOGIN, rows=201)).encode(), "rows"),
        (json.dumps(_with(GOOD_LOGIN, action="shell")).encode(), "action"),
        # token: shape only, never a flag or whitespace
        (json.dumps(_with(GOOD_RUN, token="short")).encode(), "token"),
        (json.dumps(_with(GOOD_RUN, token="--mcp-config=/etc/x" + "a" * 10)).encode(), "token"),
        (json.dumps(_with(GOOD_RUN, token="abcdefghijklmnop qrs")).encode(), "token"),
        (json.dumps(_with(GOOD_RUN, token="a" * 513)).encode(), "token"),
        # MCP URL: http(s) only, no characters that could break a config
        (json.dumps(_with(GOOD_RUN, mcp_url="file:///etc/passwd")).encode(), "mcp_url"),
        (json.dumps(_with(GOOD_RUN, mcp_url="--strict-mcp-config")).encode(), "mcp_url"),
        (json.dumps(_with(GOOD_RUN, mcp_url='http://h/"x"')).encode(), "mcp_url"),
        (json.dumps(_with(GOOD_RUN, mcp_url="http://h/ x")).encode(), "mcp_url"),
        (json.dumps(_with(GOOD_RUN, mcp_url="http://u:p@h/mcp")).encode(), "mcp_url"),
        (json.dumps(_with(GOOD_RUN, mcp_url="http:///mcp")).encode(), "mcp_url"),
    ],
)
def test_invalid_requests_are_rejected(line: bytes, field: str) -> None:
    parsed, problem = h.parse_request(line)
    assert parsed is None
    assert problem is not None and field in problem


def test_rejection_never_echoes_the_value() -> None:
    secret_prompt = "PROMPT-SECRET-" + "x" * 400_001
    _, problem = h.parse_request(json.dumps(_with(GOOD_RUN, prompt=secret_prompt)).encode())
    assert problem is not None and "PROMPT-SECRET" not in problem
    _, problem = h.parse_request(json.dumps(_with(GOOD_RUN, token="sec ret-token-value")).encode())
    assert problem is not None and "sec ret" not in problem


@pytest.mark.parametrize(
    "message",
    [
        {"op": "exec", "argv": ["id"]},
        {"op": "install", "tool": "claude --yolo"},
        {"op": "detect", "refresh": False, "extra": 1},
        {"op": "run", "tool": "claude"},
    ],
)
def test_socket_replies_bad_request_then_closes(helper: HelperClient, message: Any) -> None:
    frames = helper.request(message)
    assert len(frames) == 1
    assert frames[0]["type"] == "error"
    assert frames[0]["code"] == "bad_request"


def test_socket_rejects_garbage_line(helper: HelperClient) -> None:
    conn = helper.connect()
    conn.send_raw(b"\x00\x01 not json\n")
    assert [f["code"] for f in conn.frames()] == ["bad_request"]


def test_socket_is_private(helper: HelperClient) -> None:
    assert stat.S_IMODE(os.stat(helper.path).st_mode) == 0o600


def test_socket_path_appears_only_once_it_listens(
    tmp_path: Any, monkeypatch: pytest.MonkeyPatch
) -> None:
    """#1040: ``bind`` creates the socket file, so a client that waits for the
    path and connects at once must not see it before ``listen`` ran."""
    target = tmp_path / "h.sock"
    seen: dict[str, bool] = {}
    real_socket = h.socket.socket

    class Probe(real_socket):  # type: ignore[misc, valid-type]
        def listen(self, backlog: int = 0, /) -> None:
            seen["path_visible_at_listen"] = target.exists()
            super().listen(backlog)

    monkeypatch.setattr(h.socket, "socket", Probe)
    sock, _made = h._bind_socket(str(target))
    try:
        assert seen == {"path_visible_at_listen": False}
        assert stat.S_IMODE(os.stat(target).st_mode) == 0o600
        client = real_socket(h.socket.AF_UNIX, h.socket.SOCK_STREAM)
        with client:
            client.connect(str(target))
        assert [p.name for p in tmp_path.iterdir()] == ["h.sock"]
    finally:
        sock.close()


def test_a_foreign_file_at_the_socket_path_is_left_alone(tmp_path: Any) -> None:
    """#1091: a regular file at ``--socket`` is neither replaced nor removed."""
    target = tmp_path / "h.sock"
    target.write_text("someone else's", encoding="utf-8")
    with pytest.raises(OSError, match="not a socket"):
        h._bind_socket(str(target))
    assert target.read_text(encoding="utf-8") == "someone else's"
    assert [p.name for p in tmp_path.iterdir()] == ["h.sock"]


def test_a_foreign_file_at_the_old_private_name_is_left_alone(tmp_path: Any) -> None:
    """#1091: the private name the socket is bound under is the helper's own;
    a file at the old fixed name ``<socket>.l`` neither stops nor loses."""
    target = tmp_path / "h.sock"
    foreign = tmp_path / "h.sock.l"
    foreign.write_text("someone else's", encoding="utf-8")
    sock, _made = h._bind_socket(str(target))
    try:
        assert stat.S_ISSOCK(os.lstat(target).st_mode)
        assert foreign.read_text(encoding="utf-8") == "someone else's"
        assert sorted(p.name for p in tmp_path.iterdir()) == ["h.sock", "h.sock.l"]
    finally:
        sock.close()


def test_the_end_removes_only_the_socket_the_helper_made(tmp_path: Any) -> None:
    """#1091: a file that took the socket's path meanwhile stays."""
    target = tmp_path / "h.sock"
    sock, made = h._bind_socket(str(target))
    sock.close()
    os.unlink(target)
    target.write_text("someone else's", encoding="utf-8")
    h._remove_own_socket(str(target), made)
    assert target.read_text(encoding="utf-8") == "someone else's"

    os.unlink(target)
    sock, made = h._bind_socket(str(target))
    sock.close()
    h._remove_own_socket(str(target), made)
    assert not target.exists()


def test_foreign_peer_uid_is_closed_without_reply(start_helper: Any, henv: HelperEnv) -> None:
    henv.add_tool("claude", signed_in=True)
    client = start_helper(PALAIA_TOOLS_HUB_UID=str(os.getuid() + 1))
    conn = client.connect()
    # The helper may close the connection before the request is written.
    with contextlib.suppress(BrokenPipeError, ConnectionResetError):
        conn.send(
            {
                "op": "detect",
                "refresh": False,
                "route": NO_ROUTES,
            }
        )
    assert conn.frame(timeout=10) is None
    assert conn.raw == b""
    # Nothing was run for the stranger.
    assert henv.calls("claude") == []
    assert "outcome=peer_rejected" in client.log_once_it_has("outcome=peer_rejected")


def test_journal_lines_carry_no_content(helper: HelperClient, henv: HelperEnv) -> None:
    henv.add_tool("claude", signed_in=True)
    assert helper.wait_confinement("claude")["confinement"] == "passed"
    reply = helper.run("claude", prompt="PROMPT-MARKER-4711 tidy up")
    assert reply["type"] == "result" and reply["text"]
    log = helper.log_once_it_has("op=run tool=claude")
    assert "op=run tool=claude" in log and "outcome=ok" in log
    assert "op=canary tool=claude" in log and "outcome=passed" in log
    assert "PROMPT-MARKER-4711" not in log
    assert henv.token not in log
    assert reply["text"] not in log


def test_installer_table_is_exposed_for_the_ci_probe() -> None:
    assert h.INSTALLER_URLS == {
        "claude": "https://claude.ai/install.sh",
        "codex": "https://chatgpt.com/codex/install.sh",
        "agy": "https://antigravity.google/cli/install.sh",
        "grok": "https://x.ai/cli/unified/install.sh",
    }
    assert set(h.TOOLS) == set(h.TOOL_NAMES) == {"claude", "codex", "agy", "grok"}
