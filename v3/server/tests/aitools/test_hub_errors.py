"""Every helper error code reaches the owner as plain words (SPEC-701).

The helper refuses with a code and a message meant for its journal
(``helper.py``, ``_send_error``). The hub never shows that message: each
code maps to a plain sentence and a stable ``code`` in the REST answers of
``/api/ai-tools/*``, in the terminal's error frame, in a curation session's
reason and in the doctor's finding. An unknown code gets a generic sentence.
"""

from __future__ import annotations

import json
from collections.abc import Iterator
from pathlib import Path

import pytest
from _hub_fakes import FakeHelper
from fastapi.testclient import TestClient

from palaia_hub.aitools.api import build_ai_tools_router
from palaia_hub.aitools.client import (
    HelperClient,
    HelperError,
    HelperProtocolError,
    HelperUnavailable,
    describe_failure,
)
from palaia_hub.aitools.doctor_check import ModelAccessCheck
from palaia_hub.aitools.model_settings import ModelSettings
from palaia_hub.aitools.runner import HelperSessionRunner, ModelSelection
from palaia_hub.aitools.tickets import TicketBook
from palaia_hub.app import create_app
from palaia_hub.config import HubConfig
from palaia_hub.curator.session import SessionRequest
from palaia_hub.doctor.context import DoctorContext

#: What the helper says; journal text the owner must never see.
RAW = "internal detail for the journal: /home/palaia-tools/.local/x"

#: helper code -> (HTTP status, stable code, a phrase of the plain message).
TABLE = {
    "bad_request": (502, "bad_request", "do not understand each other"),
    "not_confined": (409, "not_confined", "cannot keep this tool confined"),
    "busy": (409, "busy", "already installing, signing in to or running this tool"),
    "not_found": (409, "not_found", "This tool is not installed on the server."),
    "unsupported": (409, "unsupported", "no sign-out command; sign out inside the tool"),
    "start_failed": (502, "start_failed", "The tool could not be started on the server."),
    "internal": (502, "internal", "The helper on the server ran into an error."),
    "from_a_newer_helper": (502, "helper_error", "The helper on the server refused this"),
}
CASES = pytest.mark.parametrize(("helper_code", "expected"), TABLE.items(), ids=list(TABLE))


@pytest.fixture
def fake() -> Iterator[FakeHelper]:
    helper = FakeHelper().start()
    helper.ready_tool("claude")
    try:
        yield helper
    finally:
        helper.stop()


@pytest.fixture
def client(tmp_path: Path, fake: FakeHelper) -> Iterator[TestClient]:
    (tmp_path / "config.yaml").write_text("mode: locked\n")
    router = build_ai_tools_router(
        client=HelperClient(fake.path),
        selection=ModelSelection(ModelSettings()),
        config_path=tmp_path / "config.yaml",
        secret_store=None,
        ledger=None,
        tickets=TicketBook(),
    )
    app = create_app(HubConfig(), home=tmp_path, extra_routers=[router])
    with TestClient(app) as test_client:
        yield test_client


@CASES
def test_describe_failure_maps_every_code(helper_code: str, expected: tuple[int, str, str]) -> None:
    failure = describe_failure(HelperError(helper_code, RAW))
    status, code, phrase = expected
    assert (failure.status, failure.code) == (status, code)
    assert phrase in failure.detail and RAW not in failure.detail


def test_no_helper_and_a_garbled_answer_have_their_own_codes() -> None:
    gone = describe_failure(HelperUnavailable("The AI tools helper closed the connection."))
    assert (gone.status, gone.code) == (503, "helper_unavailable")
    assert gone.detail == "The AI tools helper closed the connection."
    garbled = describe_failure(HelperProtocolError("the helper sent an unexpected 'x' frame"))
    assert (garbled.status, garbled.code) == (502, "helper_protocol")
    assert "unexpected" not in garbled.detail


@CASES
@pytest.mark.parametrize(
    ("op", "path"),
    [
        ("install", "/api/ai-tools/claude/install"),
        ("login", "/api/ai-tools/claude/sign-out"),
        ("detect", "/api/ai-tools/refresh"),
    ],
)
def test_the_rest_answer_carries_the_plain_detail_and_code(
    client: TestClient,
    fake: FakeHelper,
    op: str,
    path: str,
    helper_code: str,
    expected: tuple[int, str, str],
) -> None:
    fake.errors[op] = (helper_code, RAW)
    response = client.post(path, json={})
    status, code, phrase = expected
    assert response.status_code == status
    body = response.json()
    assert set(body) == {"detail", "code"}
    assert body["code"] == code and phrase in body["detail"]
    assert RAW not in response.text


def test_an_unknown_tool_is_a_404_with_its_code(client: TestClient) -> None:
    response = client.post("/api/ai-tools/vim/install", json={})
    assert response.status_code == 404
    assert response.json()["code"] == "unknown_tool"


@CASES
def test_the_terminal_error_frame_carries_the_plain_message_and_code(
    client: TestClient, fake: FakeHelper, helper_code: str, expected: tuple[int, str, str]
) -> None:
    fake.errors["login"] = (helper_code, RAW)
    ticket = client.post("/api/ai-tools/claude/sign-in", json={}).json()["ticket"]
    with client.websocket_connect(
        f"/api/ai-tools/terminal?ticket={ticket}", headers={"origin": "http://testserver"}
    ) as ws:
        frame = json.loads(ws.receive_text())
    _, code, phrase = expected
    assert frame["type"] == "error" and frame["code"] == code
    assert phrase in frame["message"] and RAW not in frame["message"]


@pytest.mark.anyio
@CASES
async def test_a_curation_session_reports_the_plain_reason(
    fake: FakeHelper, helper_code: str, expected: tuple[int, str, str]
) -> None:
    fake.errors["run"] = (helper_code, RAW)
    runner = HelperSessionRunner(HelperClient(fake.path), lambda: "claude", timeout=60)
    result = await runner.run(
        SessionRequest(vault="work", capture_id="c", prompt="p", endpoint="http://x", token="t")
    )
    assert result.launched is False and RAW not in result.stderr
    if helper_code == "not_confined":
        assert "cannot be confined on this server" in result.stderr
    else:
        assert expected[2] in result.stderr


@pytest.mark.anyio
@CASES
async def test_the_doctor_finding_reports_the_plain_reason(
    tmp_path: Path, fake: FakeHelper, helper_code: str, expected: tuple[int, str, str]
) -> None:
    fake.errors["detect"] = (helper_code, RAW)
    config = HubConfig(model={"choice": "tool", "tool": "claude"})
    check = ModelAccessCheck(lambda: HelperClient(fake.path))
    (finding,) = await check.run(DoctorContext(config=config, home=tmp_path))
    assert finding.code == "ai-tools-helper-error"
    assert expected[2] in finding.detail and RAW not in finding.detail


@pytest.fixture
def anyio_backend() -> str:
    return "asyncio"
