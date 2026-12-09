"""The dashboard's AI tools and model routes (SPEC-701 contract section 2)."""

from __future__ import annotations

import asyncio
import json
from collections.abc import Iterator
from dataclasses import dataclass, field
from pathlib import Path

import pytest
import yaml
from _hub_fakes import CODE, FAKE_SECRET, LINK, FakeHelper
from fastapi import FastAPI
from fastapi.testclient import TestClient
from starlette.websockets import WebSocketDisconnect

from palaia_hub.admin_session import AdminSessionMiddleware
from palaia_hub.aitools.api import build_ai_tools_router
from palaia_hub.aitools.client import HelperClient
from palaia_hub.aitools.model_settings import ModelSettings, api_key_secret_name
from palaia_hub.aitools.runner import HelperSessionRunner, ModelSelection, ModelSessionRunner
from palaia_hub.aitools.spending import SpendingLedger
from palaia_hub.aitools.tickets import TicketBook
from palaia_hub.app import create_app
from palaia_hub.config import HubConfig
from palaia_hub.curator.models import SessionResult
from palaia_hub.curator.session import SessionRequest
from palaia_hub.oauth.login import CSRF_COOKIE, SESSION_COOKIE
from palaia_hub.upstream.secrets import SecretStore

ORIGIN = {"origin": "http://testserver"}
CONFIG_TEXT = "# my own comment, keep it\nmode: locked\nport: 8420\n"


class Clock:
    def __init__(self) -> None:
        self.now = 1000.0

    def __call__(self) -> float:
        return self.now


@dataclass
class Hub:
    client: TestClient
    fake: FakeHelper
    selection: ModelSelection
    secrets: SecretStore
    config_path: Path
    clock: Clock
    home: Path
    extra: dict[str, object] = field(default_factory=dict)


def _router(home: Path, fake_path: Path | None, selection: ModelSelection, clock: Clock):  # type: ignore[no-untyped-def]
    secrets = SecretStore(home)
    router = build_ai_tools_router(
        client=HelperClient(fake_path),
        selection=selection,
        config_path=home / "config.yaml",
        secret_store=secrets,
        ledger=SpendingLedger(home),
        tickets=TicketBook(clock=clock),
        curator_active=lambda: selection.current.choice != "none",
    )
    return router, secrets


@pytest.fixture
def fake() -> Iterator[FakeHelper]:
    helper = FakeHelper().start()
    try:
        yield helper
    finally:
        helper.stop()


@pytest.fixture
def hub(tmp_path: Path, fake: FakeHelper) -> Iterator[Hub]:
    home = tmp_path / "home"
    home.mkdir()
    (home / "config.yaml").write_text(CONFIG_TEXT)
    selection = ModelSelection(ModelSettings())
    clock = Clock()
    router, secrets = _router(home, fake.path, selection, clock)
    app = create_app(HubConfig(), home=home, extra_routers=[router])
    with TestClient(app) as client:
        yield Hub(client, fake, selection, secrets, home / "config.yaml", clock, home)
    secrets.close()


# ------------------------------------------------------------------ detect


def test_detect_maps_every_row_to_its_state(hub: Hub) -> None:
    hub.fake.set_tool("claude", found=False)
    hub.fake.set_tool("codex", found=True, signed_in=False)
    hub.fake.set_tool("agy", found=True, signed_in=True, confinement="failed",
                      confinement_reason="it wrote a file")  # fmt: skip
    hub.fake.set_tool("grok", found=True, signed_in=True, confinement="pending")
    view = hub.client.get("/api/ai-tools").json()

    assert view["available"] is True and view["reason"] is None
    states = {row["tool"]: row["state"] for row in view["tools"]}
    assert states == {
        "claude": "not_installed",
        "codex": "signed_out",
        "agy": "cannot_confine",
        "grok": "checking",
    }
    hub.fake.ready_tool("grok")
    rows = {
        row["tool"]: row
        for row in hub.client.post("/api/ai-tools/refresh", json={}).json()["tools"]
    }
    assert rows["grok"]["state"] == "signed_in"
    assert rows["claude"]["label"] == "Claude Code"
    assert hub.fake.requests[-1] == {"op": "detect", "refresh": True}


def test_claude_gets_a_ram_warning_on_a_small_machine(hub: Hub) -> None:
    hub.fake.helper["mem_mb"] = 2048
    rows = {row["tool"]: row for row in hub.client.get("/api/ai-tools").json()["tools"]}
    assert rows["claude"]["ram_warning"] is True
    assert rows["codex"]["ram_warning"] is False


def test_no_helper_is_a_plain_view_not_an_error(tmp_path: Path) -> None:
    selection = ModelSelection(ModelSettings())
    router, secrets = _router(tmp_path, None, selection, Clock())
    app = create_app(HubConfig(), home=tmp_path, extra_routers=[router])
    with TestClient(app) as client:
        view = client.get("/api/ai-tools").json()
        assert view["available"] is False
        assert "API key" in view["reason"]
        assert view["tools"] == [] and view["helper"] is None
        assert client.post("/api/ai-tools/claude/sign-in", json={}).status_code == 503
    secrets.close()


# ----------------------------------------------------------------- install


def test_install_streams_ndjson_text_then_the_exit(hub: Hub) -> None:
    response = hub.client.post("/api/ai-tools/grok/install", json={})
    assert response.status_code == 200
    assert response.headers["content-type"].startswith("application/x-ndjson")
    lines = [json.loads(line) for line in response.text.splitlines()]

    text = "".join(line["text"] for line in lines if line["type"] == "output")
    # "ü" arrived split across two frames and is decoded whole.
    assert text == "Installing fake tool ü ...\ndone\n"
    assert lines[-1] == {"type": "exit", "code": 0}
    assert hub.fake.requests == [{"op": "install", "tool": "grok"}]


def test_an_unknown_tool_is_404_and_never_reaches_the_helper(hub: Hub) -> None:
    assert hub.client.post("/api/ai-tools/sh/install", json={}).status_code == 404
    assert hub.client.post("/api/ai-tools/sh/sign-in", json={}).status_code == 404
    assert hub.fake.requests == []


# ----------------------------------------------------------- sign in / out


def _ticket(hub: Hub, tool: str = "claude") -> str:
    response = hub.client.post(f"/api/ai-tools/{tool}/sign-in", json={})
    assert response.status_code == 200
    body = response.json()
    assert body["expires_in"] == 60
    return str(body["ticket"])


def _read_until_exit(ws) -> tuple[bytes, dict]:  # type: ignore[no-untyped-def]
    screen = b""
    while True:
        message = ws.receive()
        if message.get("bytes") is not None:
            screen += message["bytes"]
            continue
        payload = json.loads(message["text"])
        if payload["type"] == "exit":
            return screen, payload


def test_sign_in_bridges_the_terminal_both_ways(hub: Hub) -> None:
    hub.fake.set_tool("claude", found=True, signed_in=False)
    ticket = _ticket(hub)
    with hub.client.websocket_connect(
        f"/api/ai-tools/terminal?ticket={ticket}", headers=ORIGIN
    ) as ws:
        first = ws.receive_bytes()
        assert LINK.encode() in first and CODE.encode() in first
        ws.send_text(json.dumps({"type": "resize", "cols": 132, "rows": 41}))
        ws.send_text(json.dumps({"type": "input", "data": "FAKE-1234\r"}))
        screen, exit_frame = _read_until_exit(ws)
        assert exit_frame == {"type": "exit", "code": 0, "timed_out": False}
        assert b"Login successful" in screen
        # The server closes the socket after the exit.
        with pytest.raises(WebSocketDisconnect):
            ws.receive_text()
    assert bytes(hub.fake.login_input) == b"FAKE-1234\r"
    assert hub.fake.resizes == [(132, 41)]
    login = next(r for r in hub.fake.requests if r["op"] == "login")
    assert login["tool"] == "claude" and login["action"] == "sign_in"
    rows = {row["tool"]: row for row in hub.client.get("/api/ai-tools").json()["tools"]}
    assert rows["claude"]["state"] == "signed_in"


def test_a_ticket_works_once(hub: Hub) -> None:
    ticket = _ticket(hub)
    with hub.client.websocket_connect(
        f"/api/ai-tools/terminal?ticket={ticket}", headers=ORIGIN
    ) as ws:
        ws.receive_bytes()
        ws.send_text(json.dumps({"type": "input", "data": "x\r"}))
        _read_until_exit(ws)
    with pytest.raises(WebSocketDisconnect) as refused:
        with hub.client.websocket_connect(
            f"/api/ai-tools/terminal?ticket={ticket}", headers=ORIGIN
        ):
            pass
    assert refused.value.code == 4401
    assert [r["op"] for r in hub.fake.requests].count("login") == 1


def test_a_ticket_expires_after_60_seconds(hub: Hub) -> None:
    ticket = _ticket(hub)
    hub.clock.now += 61
    with pytest.raises(WebSocketDisconnect) as refused:
        with hub.client.websocket_connect(
            f"/api/ai-tools/terminal?ticket={ticket}", headers=ORIGIN
        ):
            pass
    assert refused.value.code == 4401
    assert "login" not in hub.fake.ops()


def test_the_terminal_refuses_no_ticket_and_a_foreign_origin(hub: Hub) -> None:
    for url, headers in (
        ("/api/ai-tools/terminal", ORIGIN),
        ("/api/ai-tools/terminal?ticket=made-up", ORIGIN),
        (f"/api/ai-tools/terminal?ticket={_ticket(hub)}", {"origin": "http://evil.test"}),
        (f"/api/ai-tools/terminal?ticket={_ticket(hub)}", {}),
    ):
        with pytest.raises(WebSocketDisconnect):
            with hub.client.websocket_connect(url, headers=headers):
                pass
    assert "login" not in hub.fake.ops()


def test_the_terminal_refuses_the_cloud_entry(hub: Hub) -> None:
    ticket = _ticket(hub)
    with pytest.raises(WebSocketDisconnect):
        with hub.client.websocket_connect(
            f"/api/ai-tools/terminal?ticket={ticket}",
            headers={**ORIGIN, "x-palaia-entry": "cloud"},
        ):
            pass
    assert "login" not in hub.fake.ops()


def test_closing_the_browser_ends_the_sign_in_command(hub: Hub) -> None:
    ticket = _ticket(hub)
    with hub.client.websocket_connect(
        f"/api/ai-tools/terminal?ticket={ticket}", headers=ORIGIN
    ) as ws:
        ws.receive_bytes()
    assert hub.fake.login_closed.wait(10)


def test_sign_out_returns_only_the_exit_code(hub: Hub) -> None:
    hub.fake.ready_tool("codex")
    response = hub.client.post("/api/ai-tools/codex/sign-out", json={})
    assert response.json() == {"ok": True, "code": 0}
    assert FAKE_SECRET not in response.text
    login = next(r for r in hub.fake.requests if r["op"] == "login")
    assert login["action"] == "sign_out" and login["tool"] == "codex"


# --------------------------------------------------- the gate in front of it


def _gated_client(fake: FakeHelper, home: Path) -> tuple[TestClient, SecretStore]:
    selection = ModelSelection(ModelSettings())
    router, secrets = _router(home, fake.path, selection, Clock())
    app = FastAPI()
    app.include_router(router)
    app.add_middleware(
        AdminSessionMiddleware,
        current_user=lambda session: "owner" if session == "live-session" else None,
        sign_in_configured=lambda: True,
    )
    return TestClient(app), secrets


def test_with_the_gate_on_the_terminal_needs_a_session(fake: FakeHelper, tmp_path: Path) -> None:
    client, secrets = _gated_client(fake, tmp_path)
    with client:
        client.cookies.set(SESSION_COOKIE, "live-session")
        client.cookies.set(CSRF_COOKIE, "c")
        ticket = client.post(
            "/api/ai-tools/claude/sign-in", json={}, headers={"x-palaia-csrf": "c"}
        ).json()["ticket"]
        client.cookies.delete(SESSION_COOKIE)
        with pytest.raises(WebSocketDisconnect) as refused:
            with client.websocket_connect(
                f"/api/ai-tools/terminal?ticket={ticket}", headers=ORIGIN
            ):
                pass
        assert refused.value.code == 4401
        assert "login" not in fake.ops()

        # The same handshake with the session is let through.
        client.cookies.set(SESSION_COOKIE, "live-session")
        with client.websocket_connect(
            f"/api/ai-tools/terminal?ticket={ticket}", headers=ORIGIN
        ) as ws:
            assert LINK.encode() in ws.receive_bytes()
    secrets.close()


def test_with_the_gate_on_a_foreign_origin_is_refused_before_the_route(
    fake: FakeHelper, tmp_path: Path
) -> None:
    client, secrets = _gated_client(fake, tmp_path)
    with client:
        client.cookies.set(SESSION_COOKIE, "live-session")
        with pytest.raises(WebSocketDisconnect) as refused:
            with client.websocket_connect(
                "/api/ai-tools/terminal?ticket=x", headers={"origin": "https://evil.test"}
            ):
                pass
        assert refused.value.code == 4403
        # Every other WebSocket under /api stays closed.
        with pytest.raises(WebSocketDisconnect) as other:
            with client.websocket_connect("/api/events", headers=ORIGIN):
                pass
        assert other.value.code == 4401
    secrets.close()


# ------------------------------------------------------------------- model


def test_get_model_lists_providers_and_usage(hub: Hub) -> None:
    view = hub.client.get("/api/model").json()
    assert view["choice"] == "none" and view["api"] is None
    providers = {p["id"]: p for p in view["providers"]}
    assert set(providers) == {"anthropic", "openai", "gemini", "xai", "openai_compatible"}
    assert providers["openai_compatible"]["needs_base_url"] is True
    assert providers["anthropic"]["key_secret"] == api_key_secret_name("anthropic")
    assert view["usage"]["runs"] == 0 and view["usage"]["limit_reached"] is False
    assert view["curator_active"] is False and view["runner_override"] is False


@pytest.mark.parametrize(
    ("row", "needle"),
    [
        ({"found": False}, "not installed"),
        ({"found": True, "signed_in": False}, "not signed in"),
        (
            {
                "found": True,
                "signed_in": True,
                "confinement": "failed",
                "confinement_reason": "it ran a shell command",
            },  # fmt: skip
            "it ran a shell command",
        ),
        ({"found": True, "signed_in": True, "confinement": "pending"}, "still checking"),
    ],
)
def test_a_tool_that_is_not_ready_is_refused(hub: Hub, row: dict, needle: str) -> None:
    hub.fake.set_tool("codex", **row)
    response = hub.client.put("/api/model", json={"choice": "tool", "tool": "codex"})
    assert response.status_code == 409
    assert needle in response.json()["detail"]
    assert hub.selection.current.choice == "none"
    assert hub.config_path.read_text() == CONFIG_TEXT


def test_a_tool_without_a_helper_is_refused(tmp_path: Path) -> None:
    selection = ModelSelection(ModelSettings())
    router, secrets = _router(tmp_path, None, selection, Clock())
    app = create_app(HubConfig(), home=tmp_path, extra_routers=[router])
    with TestClient(app) as client:
        response = client.put("/api/model", json={"choice": "tool", "tool": "claude"})
        assert response.status_code == 409 and "API key" in response.json()["detail"]
    secrets.close()


def test_an_api_choice_without_its_key_is_refused(hub: Hub) -> None:
    body = {"choice": "api", "api": {"provider": "openai", "monthly_limit_usd": 5}}
    response = hub.client.put("/api/model", json=body)
    assert response.status_code == 409 and "No API key" in response.json()["detail"]

    hub.secrets.put(api_key_secret_name("openai"), "sk-test-not-real")
    response = hub.client.put("/api/model", json=body)
    assert response.status_code == 200
    view = response.json()
    assert view["api"]["has_key"] is True and view["api"]["provider"] == "openai"
    assert "sk-test-not-real" not in response.text


def test_a_choice_is_persisted_to_config_yaml_keeping_the_rest(hub: Hub) -> None:
    hub.fake.ready_tool("codex")
    response = hub.client.put("/api/model", json={"choice": "tool", "tool": "codex"})
    assert response.status_code == 200
    assert response.json()["curator_active"] is True

    text = hub.config_path.read_text()
    assert text.startswith(CONFIG_TEXT)  # comments and other keys untouched
    assert yaml.safe_load(text)["model"] == {"choice": "tool", "tool": "codex"}
    # The config loader reads it back as the same choice.
    from palaia_hub.config import load_config

    assert load_config(hub.home, create_if_missing=False).model.tool == "codex"

    # Switching to none keeps the tool for next time, and stops the curator.
    response = hub.client.put("/api/model", json={"choice": "none"})
    assert response.json()["curator_active"] is False
    assert yaml.safe_load(hub.config_path.read_text())["model"] == {
        "choice": "none",
        "tool": "codex",
    }


@dataclass
class _ApiStub:
    requests: list[SessionRequest] = field(default_factory=list)

    async def run(self, request: SessionRequest) -> SessionResult:
        self.requests.append(request)
        return SessionResult(exit_code=0, stdout="api ran")


def test_a_new_choice_reaches_the_next_session_without_a_restart(hub: Hub) -> None:
    api = _ApiStub()
    runner = ModelSessionRunner(
        selection=hub.selection,
        profile="curator",
        local_base_url="http://127.0.0.1:8421",
        helper_base_url="http://127.0.0.1:8420",
        helper=HelperSessionRunner(
            HelperClient(hub.fake.path),
            lambda: hub.selection.current.tool if hub.selection.current.choice == "tool" else None,
            timeout=300,
        ),
        api=api,
        command=_ApiStub(),
        override=False,
        default_enabled=False,
        tokens=None,
        scopes=list,
        timeout=300,
    )
    request = SessionRequest(
        vault="work",
        capture_id="cap-1",
        prompt="curate",
        endpoint="http://ignored/mcp/curator",
        token="plt_staticid0.0123456789abcdefABCD",
    )
    assert runner.active() is False

    hub.fake.ready_tool("codex")
    assert hub.client.put("/api/model", json={"choice": "tool", "tool": "codex"}).status_code == 200
    asyncio.run(runner.run(request))
    run = next(r for r in hub.fake.requests if r["op"] == "run")
    assert run["tool"] == "codex"
    assert run["mcp_url"] == "http://127.0.0.1:8420/mcp/curator"

    hub.secrets.put(api_key_secret_name("anthropic"), "sk-test")
    assert (
        hub.client.put(
            "/api/model", json={"choice": "api", "api": {"provider": "anthropic"}}
        ).status_code
        == 200
    )
    result = asyncio.run(runner.run(request))
    assert result.stdout == "api ran"
    assert api.requests[0].endpoint == "http://127.0.0.1:8421/mcp/curator"
    assert [r["op"] for r in hub.fake.requests].count("run") == 1
