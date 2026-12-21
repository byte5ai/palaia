"""Real-tool smoke tests for the host helper (SPEC-701 acceptance list).

The fakes mirror the real tools' output formats; these tests check the real
tools still speak them. They are off unless ``PALAIA_AI_TOOLS_REAL_BIN``
names a directory holding real ``claude``, ``codex``, ``agy`` or ``grok``
binaries (CI never sets it); a tool missing there is skipped. Run on a
machine where the tools are installed::

    PALAIA_AI_TOOLS_REAL_BIN=~/.local/bin uv run pytest \\
        server/tests/aitools/test_helper_real_tools.py

Each test uses an empty temporary home, never the real one, so the tools are
signed out: the helper must find each tool, read its version, report it
signed out, and its sign-in must print a real sign-in link. The sign-in is
closed before anything is entered.
"""

from __future__ import annotations

import base64
import os
import re
from pathlib import Path
from typing import Any

import pytest
from _helper_harness import HelperClient, HelperEnv

REAL_BIN = os.environ.get("PALAIA_AI_TOOLS_REAL_BIN", "").strip()
LINK = re.compile(rb"https://[^\s\"'<>\x1b]+")
#: Grok Build 2.x first asks which account to use; a user picks this entry
#: with the arrow keys (the dashboard's terminal passes them through).
MENU_ENTRY = b"Sign in with Grok"
#: Where each tool's sign-in sends the user.
LINK_HOSTS = {
    "claude": (b"claude.ai", b"anthropic.com"),
    "codex": (b"openai.com", b"chatgpt.com"),
    "agy": (b"google.com",),
    # Grok Build 2.x signs in through Cursor.
    "grok": (b"x.ai", b"grok.com", b"cursor.com"),
}

pytestmark = pytest.mark.skipif(
    not REAL_BIN, reason="real-tool smoke tests need PALAIA_AI_TOOLS_REAL_BIN"
)


def _real(henv: HelperEnv, tool: str) -> None:
    binary = Path(REAL_BIN).expanduser() / tool
    if not binary.is_file() or not os.access(binary, os.X_OK):
        pytest.skip(f"no real {tool} in {REAL_BIN}")
    (henv.bin / tool).symlink_to(binary.resolve())


@pytest.mark.parametrize("tool", ["claude", "codex", "agy", "grok"])
def test_a_real_tool_is_found_with_its_version_and_signed_out(
    helper: HelperClient, henv: HelperEnv, tool: str
) -> None:
    _real(henv, tool)
    row: dict[str, Any] = helper.detect(refresh=True)[tool]
    assert row["found"] is True, row
    assert re.match(r"\d+\.\d+", row["version"] or ""), row
    # An empty home has no sign-in: the status command's answer must read
    # as signed out, not as an error.
    assert row["signed_in"] is False, row


@pytest.mark.parametrize("tool", ["claude", "codex", "agy", "grok"])
def test_a_real_tool_sign_in_prints_a_link(
    helper: HelperClient, henv: HelperEnv, tool: str
) -> None:
    _real(henv, tool)
    conn = helper.connect()
    conn.send(
        {"op": "login", "tool": tool, "action": "sign_in", "cols": 200, "rows": 50, "route": None}
    )
    seen = b""
    picked = False
    try:
        while not LINK.search(seen):
            if not picked and MENU_ENTRY in seen:
                for key in (b"\x1b[B", b"\r"):
                    conn.send({"type": "input", "data": base64.b64encode(key).decode()})
                picked = True
            frame = conn.frame(timeout=60)
            assert frame is not None, f"sign-in ended without a link: {seen[-400:]!r}"
            assert frame["type"] == "output", (frame, seen[-400:])
            seen += base64.b64decode(frame["data"])
    finally:
        conn.send({"type": "close"})
        conn.close()
    hosts = LINK_HOSTS[tool]
    assert any(host in link for link in LINK.findall(seen) for host in hosts), seen[-400:]
