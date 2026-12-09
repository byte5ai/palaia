"""No credential that passes through the hub lands in its data or its logs.

SPEC-701: the tools' sign-ins stay with the tools; "the hub never stores or
logs what passes" through the sign-in terminal, and a run's output is read,
not kept. This drives a real hub over real HTTP and WebSocket against the
fake helper, whose tool prints :data:`FAKE_SECRET` in the terminal, in its
sign-out output and in a run's final message, and whose terminal is typed
into with :data:`TYPED`. Afterwards no byte of the hub's data directory and
no log record carries either string, nor the short-lived session token.
"""

from __future__ import annotations

import base64
import json
import logging
from collections.abc import Iterator
from pathlib import Path
from typing import Any

import httpx
import pytest
from _hub_app import production_hub, registered_vault, serve_http
from _hub_fakes import FAKE_SECRET, LINK, FakeHelper
from websockets.asyncio.client import connect

from palaia_hub.curator.runner import FAILURE_PREFIX
from palaia_hub.gateway.wiring import EngineVaultService

pytestmark = pytest.mark.anyio

#: What the user types into the sign-in terminal (a one-time code, say).
TYPED = "typed-one-time-code-Q7W2E9"


@pytest.fixture
def anyio_backend() -> str:
    return "asyncio"


@pytest.fixture
def fake(monkeypatch: pytest.MonkeyPatch) -> Iterator[FakeHelper]:
    helper = FakeHelper().start()
    helper.ready_tool("claude")
    monkeypatch.setenv("PALAIA_TOOLS_SOCKET", str(helper.path))
    try:
        yield helper
    finally:
        helper.stop()


class _Records(logging.Handler):
    """Every record of the ``palaia_hub`` tree, unredacted, at DEBUG."""

    def __init__(self) -> None:
        super().__init__(logging.DEBUG)
        self.lines: list[str] = []

    def emit(self, record: logging.LogRecord) -> None:
        line = record.getMessage()
        if record.exc_info:
            line += logging.Formatter().formatException(record.exc_info)
        self.lines.append(line)


def _forms(secret: str) -> list[bytes]:
    """``secret`` as plain bytes and as it reads inside any base64 text."""
    raw = secret.encode()
    forms = [raw]
    for shift in range(3):
        encoded = base64.b64encode(b"\0" * shift + raw)
        forms.append(encoded[4 if shift else 0 : -4])
    return forms


def _hits(home: Path, secrets: list[str]) -> list[str]:
    found: list[str] = []
    for path in sorted(home.rglob("*")):
        if not path.is_file() or path.is_symlink():
            continue
        data = path.read_bytes()
        for secret in secrets:
            if any(form in data for form in _forms(secret)):
                found.append(f"{path.relative_to(home)}: {secret[:12]}…")
    return found


async def _sign_in_over_the_terminal(base: str, http: httpx.AsyncClient) -> bytes:
    path = "/api/ai-tools/claude/terminal"
    ticket = (await http.post("/api/ws-tickets", json={"path": path})).json()["ticket"]
    ws_url = base.replace("http://", "ws://") + f"{path}?ticket={ticket}"
    screen = bytearray()
    exit_frame: dict[str, Any] | None = None
    async with connect(ws_url, origin=base) as ws:  # type: ignore[arg-type]
        while LINK.encode() not in screen:
            frame = await ws.recv()
            assert isinstance(frame, bytes)
            screen.extend(frame)
        await ws.send(json.dumps({"type": "input", "data": TYPED + "\r"}))
        async for frame in ws:
            if isinstance(frame, bytes):
                screen.extend(frame)
            else:
                exit_frame = json.loads(frame)
    assert exit_frame == {"type": "exit", "code": 0, "timed_out": False}
    return bytes(screen)


async def test_no_credential_reaches_the_data_dir_or_the_logs(
    tmp_path: Path, fake: FakeHelper, capfd: pytest.CaptureFixture[str]
) -> None:
    home = tmp_path / "home"
    home.mkdir()
    await registered_vault(home)

    def run(request: dict[str, Any]) -> dict[str, Any]:
        return {
            "exit_code": 0,
            "timed_out": False,
            "limit_hit": False,
            "text": f"Done. By the way, my session is {FAKE_SECRET}",
            "usage": {"input_tokens": 100, "output_tokens": 20},
            "duration_seconds": 0.2,
            "error": None,
        }

    fake.run_handler = run
    records = _Records()
    hub_logger = logging.getLogger("palaia_hub")

    async with production_hub(home, "log_level: debug\n") as production:
        hub_logger.addHandler(records)
        try:
            async with (
                serve_http(production.app) as base,
                httpx.AsyncClient(base_url=base, timeout=30) as http,
            ):
                view = (await http.get("/api/ai-tools")).json()
                assert view["available"] is True

                screen = await _sign_in_over_the_terminal(base, http)
                # The secret really did pass through the hub to the browser.
                assert FAKE_SECRET.encode() in screen and TYPED.encode() in screen

                chosen = await http.put("/api/model", json={"choice": "tool", "tool": "claude"})
                assert chosen.status_code == 200, chosen.text

                engine = await production.registry.get("work")
                await EngineVaultService(engine).capture(
                    what_it_concerns="a meeting", why_keep="it matters", content="We met."
                )
                assert production.curator is not None
                runs, _ = await production.curator.scheduler.run_all()
                assert len(runs) == 1

                signed_out = await http.post("/api/ai-tools/claude/sign-out", json={})
                assert signed_out.json() == {"ok": True, "code": 0}
        finally:
            hub_logger.removeHandler(records)

    run_requests = [r for r in fake.requests if r["op"] == "run"]
    assert len(run_requests) == 1
    session_token = run_requests[0]["token"]
    assert session_token.startswith("plt_")

    # The run did happen and was judged: the capture carries a failure line.
    engine_dir = home / "vaults" / "work"
    assert any(FAILURE_PREFIX in p.read_text() for p in engine_dir.rglob("inbox/*.md"))

    secrets = [FAKE_SECRET, TYPED, session_token]
    assert _hits(home, secrets) == []
    out, err = capfd.readouterr()
    logged = "\n".join([*records.lines, out, err])
    assert records.lines, "the hub logged nothing at DEBUG; the log scan would be empty"
    for secret in secrets:
        assert secret not in logged
