"""The dashboard's AI tools and model routes (SPEC-701 contract section 2)."""

from __future__ import annotations

import asyncio
import json
from collections.abc import Iterator
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

import pytest
import yaml
from _hub_fakes import CODE, FAKE_SECRET, LINK, FakeHelper
from fastapi import FastAPI
from fastapi.testclient import TestClient
from starlette.websockets import WebSocketDisconnect
from test_hub_route import ROUTE, FakeRoutes

from palaia_hub.admin_session import AdminSessionMiddleware
from palaia_hub.aitools.api import build_ai_tools_router
from palaia_hub.aitools.client import HelperClient
from palaia_hub.aitools.model_settings import ModelSettings, api_key_secret_name
from palaia_hub.aitools.runner import HelperSessionRunner, ModelSelection, ModelSessionRunner
from palaia_hub.aitools.spending import SpendingLedger
from palaia_hub.app import create_app
from palaia_hub.config import HubConfig
from palaia_hub.curator.models import SessionResult
from palaia_hub.curator.session import SessionRequest
from palaia_hub.oauth.login import SESSION_COOKIE
from palaia_hub.setup_api import SETUP_FILE, clear_skipped
from palaia_hub.upstream.secrets import SecretStore

CONFIG_TEXT = "# my own comment, keep it\nmode: locked\nport: 8420\n"


@dataclass
class Hub:
    client: TestClient
    fake: FakeHelper
    selection: ModelSelection
    secrets: SecretStore
    config_path: Path
    home: Path
    extra: dict[str, object] = field(default_factory=dict)


def _router(  # type: ignore[no-untyped-def]
    home: Path, fake_path: Path | None, selection: ModelSelection, *, routes: Any = None
):
    secrets = SecretStore(home)
    router = build_ai_tools_router(
        client=HelperClient(fake_path, routes=routes),
        selection=selection,
        config_path=home / "config.yaml",
        secret_store=secrets,
        ledger=SpendingLedger(home),
        curator_active=lambda: selection.current.choice != "none",
        model_chosen=lambda: clear_skipped(home, "model"),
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
    router, secrets = _router(home, fake.path, selection)
    app = create_app(HubConfig(), home=home, extra_routers=[router])
    with TestClient(app) as client:
        yield Hub(client, fake, selection, secrets, home / "config.yaml", home)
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
    # A check that ended without a verdict is not one that still runs.
    hub.fake.set_tool(
        "grok",
        found=True,
        signed_in=True,
        confinement="pending",
        confinement_reason="the restriction check timed out; it is tried again later",
    )
    states = {row["tool"]: row["state"] for row in hub.client.get("/api/ai-tools").json()["tools"]}
    assert states["grok"] == "check_incomplete"
    hub.fake.ready_tool("grok")
    rows = {
        row["tool"]: row
        for row in hub.client.post("/api/ai-tools/refresh", json={}).json()["tools"]
    }
    assert rows["grok"]["state"] == "signed_in"
    assert rows["claude"]["label"] == "Claude Code"
    assert hub.fake.requests[-1] == {
        "op": "detect",
        "refresh": True,
        "route": {"claude": None, "codex": None, "agy": None, "grok": None},
    }


def test_an_unknown_sign_in_is_not_reported_as_signed_out(hub: Hub) -> None:
    hub.fake.set_tool("codex", found=True, signed_in=None)
    hub.fake.set_tool("agy", found=True, signed_in=False)
    rows = {row["tool"]: row for row in hub.client.get("/api/ai-tools").json()["tools"]}
    assert rows["codex"]["state"] == "sign_in_unknown"
    assert rows["codex"]["signed_in"] is None
    assert rows["agy"]["state"] == "signed_out"


def test_claude_gets_a_ram_warning_on_a_small_machine(hub: Hub) -> None:
    hub.fake.helper["mem_mb"] = 2048
    rows = {row["tool"]: row for row in hub.client.get("/api/ai-tools").json()["tools"]}
    assert rows["claude"]["ram_warning"] is True
    assert rows["codex"]["ram_warning"] is False


@pytest.mark.parametrize(
    ("enforcement", "reason"), [("landlock", None), (None, "this kernel has no Landlock")]
)
def test_each_row_shows_its_network_route(
    tmp_path: Path, fake: FakeHelper, enforcement: str | None, reason: str | None
) -> None:
    """SPEC-709 on the AI tools page: a tool's route error, and for a tool
    on a route whether the helper enforces it."""
    fake.helper["route_enforcement"] = enforcement
    fake.helper["route_enforcement_reason"] = reason
    router, secrets = _router(
        tmp_path,
        fake.path,
        ModelSelection(ModelSettings()),
        routes=FakeRoutes({"codex": ROUTE}, down={"agy"}),
    )
    app = create_app(HubConfig(), home=tmp_path, extra_routers=[router])
    with TestClient(app) as client:
        rows = {row["tool"]: row for row in client.get("/api/ai-tools").json()["tools"]}
    secrets.close()
    # Direct: nothing to enforce.
    assert rows["claude"]["route_enforced"] is None
    assert rows["claude"]["route_error"] is None
    assert rows["codex"]["route_error"] is None
    assert rows["codex"]["route_enforced"] is (enforcement == "landlock")
    assert rows["codex"]["route_enforcement_reason"] == reason
    assert rows["agy"]["route_error"] == "The route gateway is not running."
    assert rows["agy"]["route_enforced"] is None


def test_a_helper_too_old_for_the_route_shows_why_its_tool_does_not_start(
    tmp_path: Path, fake: FakeHelper
) -> None:
    fake.helper["version"] = "1.0.3"
    router, secrets = _router(
        tmp_path, fake.path, ModelSelection(ModelSettings()), routes=FakeRoutes({"codex": ROUTE})
    )
    app = create_app(HubConfig(), home=tmp_path, extra_routers=[router])
    with TestClient(app) as client:
        rows = {row["tool"]: row for row in client.get("/api/ai-tools").json()["tools"]}
    secrets.close()
    assert "too old to use the network route" in rows["codex"]["route_error"]
    assert rows["codex"]["route_enforced"] is None
    assert rows["claude"]["route_error"] is None


@pytest.mark.parametrize("install", ["pi", "installer", None])
def test_the_view_says_how_palaia_was_installed(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, install: str | None
) -> None:
    # The dashboard picks its "not available" hint by this (#1237).
    if install is None:
        monkeypatch.delenv("PALAIA_INSTALL", raising=False)
    else:
        monkeypatch.setenv("PALAIA_INSTALL", install)
    selection = ModelSelection(ModelSettings())
    router, _secrets = _router(tmp_path, None, selection)
    app = create_app(HubConfig(), home=tmp_path, extra_routers=[router])
    with TestClient(app) as client:
        view = client.get("/api/ai-tools").json()
    assert view["available"] is False
    assert view["install"] == install


def test_an_available_view_says_how_palaia_was_installed(
    hub: Hub, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setenv("PALAIA_INSTALL", "pi")
    view = hub.client.get("/api/ai-tools").json()
    assert view["available"] is True and view["install"] == "pi"


def test_no_helper_is_a_plain_view_not_an_error(tmp_path: Path) -> None:
    selection = ModelSelection(ModelSettings())
    router, secrets = _router(tmp_path, None, selection)
    app = create_app(HubConfig(), home=tmp_path, extra_routers=[router])
    with TestClient(app) as client:
        view = client.get("/api/ai-tools").json()
        assert view["available"] is False
        assert "API key" in view["reason"]
        assert view["tools"] == [] and view["helper"] is None
        path = "/api/ai-tools/claude/terminal"
        ticket = client.post("/api/ws-tickets", json={"path": path}).json()["ticket"]
        with client.websocket_connect(f"{path}?ticket={ticket}") as ws:
            frame = json.loads(ws.receive_text())
        assert frame["type"] == "error" and frame["code"] == "helper_unavailable"
        assert "API key" in frame["message"]
    secrets.close()


# ------------------------------------------- a move of the helper (#826)
# Securing the server moved the helper to its own user; the installer left a
# note next to the socket naming the account it ran as and that account's
# tools, whose sign-ins stayed in that account's home.


def _note(hub: Hub, text: str) -> None:
    (hub.fake.dir / "moved").write_text(text)


def test_a_move_names_the_tools_still_to_install_or_sign_in_to(hub: Hub) -> None:
    _note(hub, "from=ubuntu\ntools=claude codex grok\n")
    hub.fake.ready_tool("codex")  # signed in again since
    hub.fake.set_tool("claude", found=True, signed_in=False)  # installed again
    # grok: could not be installed again
    view = hub.client.get("/api/ai-tools").json()
    assert view["moved"] == {"from_user": "ubuntu", "tools": ["claude", "grok"]}
    hub.fake.ready_tool("claude")
    hub.fake.ready_tool("grok")
    assert hub.client.post("/api/ai-tools/refresh", json={}).json()["moved"] is None


def test_a_tool_whose_sign_in_could_not_be_checked_stays_named(hub: Hub) -> None:
    # The move left no sign-in for palaia's user; a check that could not tell
    # does not show one, so the tool stays named until palaia sees it signed in.
    _note(hub, "from=ubuntu\ntools=codex\n")
    hub.fake.set_tool("codex", found=True, signed_in=None)
    view = hub.client.get("/api/ai-tools").json()
    assert {row["tool"]: row["state"] for row in view["tools"]}["codex"] == "sign_in_unknown"
    assert view["moved"] == {"from_user": "ubuntu", "tools": ["codex"]}


def test_without_a_note_nothing_moved(hub: Hub) -> None:
    assert hub.client.get("/api/ai-tools").json()["moved"] is None
    assert hub.client.get("/api/ai-tools/moved").json() is None


@pytest.mark.parametrize(
    "text",
    [
        "from=ubuntu\ntools=\n",
        "from=\ntools=claude\n",
        "tools=claude\n",
        "from=../root\ntools=claude\n",
        "from=ubuntu\ntools=vim emacs\n",
    ],
)
def test_a_note_without_an_account_or_a_known_tool_is_no_move(hub: Hub, text: str) -> None:
    _note(hub, text)
    assert hub.client.get("/api/ai-tools").json()["moved"] is None
    assert hub.client.get("/api/ai-tools/moved").json() is None


def test_a_note_about_the_user_the_helper_runs_as_is_no_move(hub: Hub) -> None:
    _note(hub, "from=palaia-tools\ntools=claude\n")
    assert hub.client.get("/api/ai-tools").json()["moved"] is None


def test_the_overview_reads_the_note_without_asking_the_helper(hub: Hub) -> None:
    _note(hub, "from=ubuntu\ntools=claude codex claude\n")
    assert hub.client.get("/api/ai-tools/moved").json() == {
        "from_user": "ubuntu",
        "tools": ["claude", "codex"],
    }
    assert hub.fake.requests == []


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
    assert hub.fake.requests == [{"op": "install", "tool": "grok", "route": None}]


def test_an_unknown_tool_is_404_and_never_reaches_the_helper(hub: Hub) -> None:
    assert hub.client.post("/api/ai-tools/sh/install", json={}).status_code == 404
    with hub.client.websocket_connect(_terminal(hub, "sh")) as ws:
        frame = json.loads(ws.receive_text())
    assert frame["type"] == "error" and frame["code"] == "unknown_tool"
    assert hub.fake.requests == []


# ----------------------------------------------------------- sign in / out


def _terminal_path(tool: str) -> str:
    return f"/api/ai-tools/{tool}/terminal"


def _terminal(hub: Hub, tool: str = "claude") -> str:
    """The terminal's address with a fresh one-time ticket (issue #493)."""
    path = _terminal_path(tool)
    response = hub.client.post("/api/ws-tickets", json={"path": path})
    assert response.status_code == 200, response.text
    return f"{path}?ticket={response.json()['ticket']}"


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
    with hub.client.websocket_connect(_terminal(hub)) as ws:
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


def test_the_terminal_signs_in_the_tool_its_path_names(hub: Hub) -> None:
    with hub.client.websocket_connect(_terminal(hub, "grok")) as ws:
        ws.receive_bytes()
    login = next(r for r in hub.fake.requests if r["op"] == "login")
    assert (login["tool"], login["action"]) == ("grok", "sign_in")


def test_the_terminal_needs_a_ticket_for_its_own_path(hub: Hub) -> None:
    codex_ticket = _terminal(hub, "codex").split("?", 1)[1]
    for url in (
        _terminal_path("claude"),
        f"{_terminal_path('claude')}?ticket=made-up",
        # A ticket for another tool's terminal does not open this one.
        f"{_terminal_path('claude')}?{codex_ticket}",
    ):
        with pytest.raises(WebSocketDisconnect) as refused:
            with hub.client.websocket_connect(url):
                pass
        assert refused.value.code == 4403
    assert "login" not in hub.fake.ops()


def test_the_terminal_refuses_the_cloud_entry(hub: Hub) -> None:
    with pytest.raises(WebSocketDisconnect):
        with hub.client.websocket_connect(_terminal(hub), headers={"x-palaia-entry": "cloud"}):
            pass
    assert "login" not in hub.fake.ops()


def test_closing_the_browser_ends_the_sign_in_command(hub: Hub) -> None:
    with hub.client.websocket_connect(_terminal(hub)) as ws:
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
    router, secrets = _router(home, fake.path, selection)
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
        with pytest.raises(WebSocketDisconnect) as refused:
            with client.websocket_connect(_terminal_path("claude")):
                pass
        assert refused.value.code == 4401
        assert "login" not in fake.ops()

        # The same handshake with the session is let through.
        client.cookies.set(SESSION_COOKIE, "live-session")
        with client.websocket_connect(_terminal_path("claude")) as ws:
            assert LINK.encode() in ws.receive_bytes()
    secrets.close()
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
        ({"found": True, "signed_in": None}, "couldn't check whether"),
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
    router, secrets = _router(tmp_path, None, selection)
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


def test_choosing_a_model_forgets_an_earlier_dont_tidy_up(hub: Hub) -> None:
    # Issue #1225: "Don't tidy up" stays only until a model is chosen, so a
    # later return to no model asks on the Overview again.
    setup = hub.home / SETUP_FILE
    setup.write_text(json.dumps({"completed": True, "skipped": ["cloud", "model"]}))
    assert hub.client.put("/api/model", json={"choice": "none"}).status_code == 200
    assert json.loads(setup.read_text())["skipped"] == ["cloud", "model"]

    hub.fake.ready_tool("codex")
    assert hub.client.put("/api/model", json={"choice": "tool", "tool": "codex"}).status_code == 200
    assert json.loads(setup.read_text()) == {"completed": True, "skipped": ["cloud"]}
    assert hub.client.get("/api/setup").json()["skipped"] == ["cloud"]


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


def test_another_api_provider_keeps_the_stored_keys_endpoint(hub: Hub) -> None:
    """#1194: Settings › Model switched from one API provider to another
    keeps the first provider's key bound to the endpoint it was set up for,
    also across a restart (config.yaml)."""
    from palaia_hub.agents.model import bound_endpoint, endpoint_problem
    from palaia_hub.config import load_config

    local = "http://localhost:11434/v1"
    proxy = "https://proxy.example/v1"
    hub.secrets.put(api_key_secret_name("openai_compatible"), "sk-test-local")
    hub.secrets.put(api_key_secret_name("anthropic"), "sk-test-proxy")
    hub.secrets.put(api_key_secret_name("openai"), "sk-test-openai")
    local_api = {"provider": "openai_compatible", "base_url": local, "model": "llama3"}
    assert hub.client.put("/api/model", json={"choice": "api", "api": local_api}).status_code == 200
    proxied = {"provider": "anthropic", "base_url": proxy}
    assert hub.client.put("/api/model", json={"choice": "api", "api": proxied}).status_code == 200
    plain = {"provider": "openai"}
    assert hub.client.put("/api/model", json={"choice": "api", "api": plain}).status_code == 200

    for current in (
        hub.selection.current,
        load_config(hub.home, create_if_missing=False).model,
    ):
        assert bound_endpoint("openai_compatible", current) == local
        assert bound_endpoint("anthropic", current) == proxy
        own = ModelSettings.model_validate({"choice": "api", "api": local_api})
        assert endpoint_problem(own, current) is None
        # The anthropic key never goes to Anthropic's own address.
        assert endpoint_problem(
            ModelSettings.model_validate({"choice": "api", "api": {"provider": "anthropic"}}),
            current,
        )
    # Nothing a client sends sets the record.
    body = {"choice": "api", "api": plain, "key_endpoints": {"anthropic": "https://x.example"}}
    assert hub.client.put("/api/model", json=body).status_code == 422
