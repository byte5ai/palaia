"""Signing in to an AI tool on behalf of an AI app (SPEC-701 with SPEC-703).

The agent gets the link and the device code to hand to the user, passes back
the code the browser shows, and learns whether the tool is signed in. What
the tool printed otherwise never reaches the agent, and the code is not kept
in the admin journal.
"""

from __future__ import annotations

import json
from collections.abc import AsyncIterator, Iterator
from pathlib import Path

import pytest
from _hub_fakes import CODE, FAKE_SECRET, LINK, FakeHelper
from fastapi.testclient import TestClient
from fastmcp.server.auth import AccessToken
from mcp.server.auth.middleware.auth_context import auth_context_var
from mcp.server.auth.middleware.bearer_auth import AuthenticatedUser

from palaia_hub.aitools.api import build_ai_tools_router
from palaia_hub.aitools.client import HelperClient
from palaia_hub.aitools.model_settings import ModelSettings
from palaia_hub.aitools.runner import ModelSelection
from palaia_hub.app import create_app
from palaia_hub.config import HubConfig, load_config
from palaia_hub.serve import ProductionApp, build_production_app
from palaia_hub.vault import VaultRegistry

#: What the user reads off the browser and the agent passes back.
BROWSER_CODE = "abcDEF123#state-xyz"


@pytest.fixture
def anyio_backend() -> str:
    return "asyncio"


@pytest.fixture
def fake() -> Iterator[FakeHelper]:
    helper = FakeHelper().start()
    try:
        yield helper
    finally:
        helper.stop()


@pytest.fixture
def client(tmp_path: Path, fake: FakeHelper) -> Iterator[TestClient]:
    router = build_ai_tools_router(
        client=HelperClient(fake.path),
        selection=ModelSelection(ModelSettings()),
        config_path=tmp_path / "config.yaml",
        secret_store=None,
        ledger=None,
    )
    app = create_app(HubConfig(), home=tmp_path, extra_routers=[router])
    with TestClient(app) as test_client:
        yield test_client


def test_the_agent_gets_link_and_code_and_the_code_reaches_the_tool(
    client: TestClient, fake: FakeHelper
) -> None:
    started = client.post("/api/ai-tools/claude/agent-sign-in", json={})
    assert started.status_code == 200, started.text
    view = started.json()
    assert view["link"] == LINK
    assert view["device_code"] == CODE
    assert view["running"] is True and view["asks_for_code"] is True
    assert 0 < view["expires_in"] <= 15 * 60
    login = next(r for r in fake.requests if r["op"] == "login")
    assert (login["tool"], login["action"]) == ("claude", "sign_in")

    polled = client.get(f"/api/ai-tools/sign-ins/{view['sign_in_id']}").json()
    assert polled["running"] is True and polled["link"] == LINK

    done = client.post(
        f"/api/ai-tools/sign-ins/{view['sign_in_id']}/code", json={"code": BROWSER_CODE}
    )
    assert done.status_code == 200, done.text
    assert bytes(fake.login_input) == BROWSER_CODE.encode() + b"\r"
    ended = done.json()
    assert ended["running"] is False and ended["exit_code"] == 0
    assert ended["signed_in"] is True
    assert ended["asks_for_code"] is False

    # Only link and code ever leave: not the tool's other output.
    for answer in (started.text, json.dumps(polled), done.text):
        assert FAKE_SECRET not in answer
        assert "Login successful" not in answer


def test_a_tool_with_a_device_code_does_not_ask_for_one(
    client: TestClient, fake: FakeHelper
) -> None:
    view = client.post("/api/ai-tools/codex/agent-sign-in", json={}).json()
    assert view["link"] == LINK and view["device_code"] == CODE
    assert view["asks_for_code"] is False


@pytest.mark.parametrize("code", ["", "two words", "x" * 401, "line\nbreak"])
def test_a_code_that_cannot_be_one_is_refused_and_not_typed(
    client: TestClient, fake: FakeHelper, code: str
) -> None:
    view = client.post("/api/ai-tools/claude/agent-sign-in", json={}).json()
    answer = client.post(f"/api/ai-tools/sign-ins/{view['sign_in_id']}/code", json={"code": code})
    assert answer.status_code in (400, 422), answer.text
    assert bytes(fake.login_input) == b""


def test_an_unknown_sign_in_is_a_plain_404(client: TestClient) -> None:
    answer = client.get("/api/ai-tools/sign-ins/nope")
    assert answer.status_code == 404
    assert answer.json()["detail"]
    answer = client.post("/api/ai-tools/sign-ins/nope/code", json={"code": "abc"})
    assert answer.status_code == 404


def test_grok_build_signs_in_from_the_dashboard_only(client: TestClient, fake: FakeHelper) -> None:
    # Grok Build asks in a menu which account to use; no one could answer it.
    answer = client.post("/api/ai-tools/grok/agent-sign-in", json={})
    assert answer.status_code == 409
    assert answer.json()["code"] == "unsupported"
    assert "Settings > AI tools" in answer.json()["detail"]
    assert "login" not in fake.ops()


def test_an_unknown_tool_is_refused_before_the_helper(client: TestClient, fake: FakeHelper) -> None:
    assert client.post("/api/ai-tools/sh/agent-sign-in", json={}).status_code == 404
    assert "login" not in fake.ops()


# ------------------------------------------------------------- admin tools


@pytest.fixture
async def production(
    tmp_path: Path, fake: FakeHelper, monkeypatch: pytest.MonkeyPatch
) -> AsyncIterator[ProductionApp]:
    monkeypatch.setenv("PALAIA_TOOLS_SOCKET", str(fake.path))
    registry = VaultRegistry(tmp_path)
    engine = await registry.create("work", tmp_path / "vaults" / "work", purpose="Work.")
    await engine.close()
    await registry.aclose()
    (tmp_path / "config.yaml").write_text(
        "mode: locked\ngateway:\n  profiles:\n    - path: default\n      vaults: [work]\n",
        encoding="utf-8",
    )
    built = await build_production_app(load_config(home=tmp_path), home=tmp_path)
    try:
        async with built.app.router.lifespan_context(built.app):
            yield built
    finally:
        auth_context_var.set(None)
        await built.dynamic_gateway.aclose()
        if built.stash_store is not None:
            built.stash_store.close()
        await built.registry.aclose()


@pytest.mark.anyio
async def test_an_ai_app_signs_a_tool_in_through_the_admin_tools(
    production: ProductionApp, fake: FakeHelper
) -> None:
    toolkit = production.admin_toolkit
    assert toolkit is not None
    created = production.token_store.create(
        "ops", "default", ["vault:work:read", "vault:work:write", "hub:admin"]
    )
    token = AccessToken(
        token=created.token, client_id=created.info.id, scopes=list(created.info.scopes)
    )
    auth_context_var.set(AuthenticatedUser(token))

    started = await toolkit.run_tool(toolkit.specs["palaia_ai_tool_sign_in"], {"tool": "claude"})
    assert not started.is_error, started.content
    view = (started.structured_content or {}).get("result", {})
    assert view.get("link") == LINK and view.get("device_code") == CODE, view

    done = await toolkit.run_tool(
        toolkit.specs["palaia_ai_tool_sign_in_code"],
        {"sign_in_id": view["sign_in_id"], "code": BROWSER_CODE},
    )
    assert not done.is_error, done.content
    assert (done.structured_content or {}).get("result", {}).get("signed_in") is True
    assert bytes(fake.login_input) == BROWSER_CODE.encode() + b"\r"

    journal = json.dumps([e.model_dump() for e in toolkit.journal.entries(limit=10)])
    assert BROWSER_CODE not in journal
    assert FAKE_SECRET not in journal
    assert FAKE_SECRET not in str(started.content) + str(done.content)
