"""ApiSessionRunner end to end: scripted provider APIs (both wire formats)
against a real in-memory MCP server (SPEC-701 "API keys")."""

from __future__ import annotations

import asyncio
import json
import logging
import time
from pathlib import Path
from typing import Any

import httpx
import pytest
from _api_fixtures import (
    FINAL_TEXT,
    GUARD_MESSAGE,
    PROMPT,
    SECRET_KEY,
    SESSION_TOKEN,
    anthropic_message,
    anthropic_tool_use,
    build_rig,
    json_reply,
    make_request,
    openai_completion,
    openai_tool_call,
)

from palaia_hub.aitools.api_runner import default_mcp_client
from palaia_hub.aitools.model_settings import (
    ApiModelSettings,
    ProviderName,
    api_key_secret_name,
)
from palaia_hub.aitools.spending import SpendingLedger

pytestmark = pytest.mark.anyio


@pytest.fixture
def anyio_backend() -> str:
    return "asyncio"


THINKING = {"type": "thinking", "thinking": "", "signature": "sig-abc"}


# --- Anthropic Messages API --------------------------------------------------


async def test_anthropic_loop_runs_tools_and_returns_final_text(tmp_path: Path) -> None:
    settings = ApiModelSettings(provider="anthropic")
    first = [
        THINKING,
        {"type": "text", "text": "Searching first."},
        anthropic_tool_use("toolu_1", "work_memory_search", {"query": "acme"}),
        anthropic_tool_use("toolu_2", "work_memory_write", {"title": "Acme", "body": "x"}),
    ]
    rig = build_rig(
        tmp_path,
        settings,
        [
            anthropic_message(first, stop_reason="tool_use", input_tokens=1000, output_tokens=200),
            anthropic_message(
                [{"type": "text", "text": FINAL_TEXT}], input_tokens=3000, output_tokens=300
            ),
        ],
    )

    result = await rig.runner.run(make_request())

    assert result.exit_code == 0, result.stderr
    assert result.stdout == FINAL_TEXT
    assert not result.limit_hit and not result.timed_out

    assert len(rig.api.requests) == 2
    request = rig.api.requests[0]
    assert str(request.url) == "https://api.anthropic.com/v1/messages"
    assert request.headers["x-api-key"] == SECRET_KEY
    assert request.headers["anthropic-version"] == "2026-10-21"
    assert "authorization" not in request.headers
    body = rig.api.bodies[0]
    assert body["model"] == "claude-sonnet-5-5"
    assert body["messages"] == [{"role": "user", "content": PROMPT}]
    assert sorted(t["name"] for t in body["tools"]) == [
        "work_memory_edit",
        "work_memory_search",
        "work_memory_write",
    ]
    for tool in body["tools"]:
        assert tool["input_schema"]["type"] == "object"

    # Second request: the assistant turn verbatim (thinking included), then
    # every tool result in ONE user message, the guard's refusal flagged.
    second = rig.api.bodies[1]["messages"]
    assert second[1] == {"role": "assistant", "content": first}
    assert second[2]["role"] == "user"
    results = second[2]["content"]
    assert [r["tool_use_id"] for r in results] == ["toolu_1", "toolu_2"]
    assert results[0]["type"] == "tool_result"
    assert results[0]["content"] == "found: acme"
    assert "is_error" not in results[0]
    assert results[1]["is_error"] is True
    assert GUARD_MESSAGE in results[1]["content"]

    assert rig.mcp.calls == [
        ("work_memory_search", {"query": "acme"}),
        ("work_memory_write", {"title": "Acme", "body": "x"}),
    ]
    usage = rig.ledger.usage()
    assert (usage.input_tokens, usage.output_tokens, usage.runs) == (4000, 500, 1)
    # Sonnet 5.5 default: $2 / $10 per million tokens.
    assert usage.cost_usd == pytest.approx((4000 * 2 + 500 * 10) / 1_000_000)
    assert rig.key_lookups == [api_key_secret_name("anthropic")]


async def test_anthropic_refusal_fails_the_run(tmp_path: Path) -> None:
    rig = build_rig(
        tmp_path,
        ApiModelSettings(provider="anthropic"),
        [anthropic_message([], stop_reason="refusal")],
    )
    result = await rig.runner.run(make_request())
    assert result.exit_code != 0
    assert "declined" in result.stderr
    assert not result.limit_hit


async def test_unlisted_tools_are_hidden_and_schemas_pass_through(tmp_path: Path) -> None:
    rig = build_rig(
        tmp_path,
        ApiModelSettings(provider="anthropic"),
        [anthropic_message([{"type": "text", "text": "ok"}])],
    )
    await rig.runner.run(make_request())
    tools = {t["name"]: t for t in rig.api.bodies[0]["tools"]}
    assert "work_memory_delete" not in tools
    assert tools["work_memory_search"]["description"] == "Search the vault."
    edit_schema = tools["work_memory_edit"]["input_schema"]
    assert edit_schema["required"] == ["change"]
    assert set(edit_schema["properties"]["change"]["properties"]) == {"target", "text"}


async def test_without_allowed_list_every_tool_is_offered(tmp_path: Path) -> None:
    rig = build_rig(
        tmp_path,
        ApiModelSettings(provider="anthropic"),
        [anthropic_message([{"type": "text", "text": "ok"}])],
    )
    await rig.runner.run(make_request(allowed=()))
    assert "work_memory_delete" in {t["name"] for t in rig.api.bodies[0]["tools"]}


# --- OpenAI-style chat completions -------------------------------------------


@pytest.mark.parametrize(
    ("settings", "url", "model"),
    [
        (
            ApiModelSettings(provider="openai"),
            "https://api.openai.com/v1/chat/completions",
            "gpt-6.2-sol",
        ),
        (
            ApiModelSettings(provider="gemini"),
            "https://generativelanguage.googleapis.com/v1beta/openai/chat/completions",
            "gemini-4-hydrogen",
        ),
        (
            ApiModelSettings(provider="xai"),
            "https://api.x.ai/v1/chat/completions",
            "grok-4.7",
        ),
        (
            ApiModelSettings(
                provider="openai_compatible",
                base_url="http://localhost:11434/v1/",
                model="local-model",
            ),
            "http://localhost:11434/v1/chat/completions",
            "local-model",
        ),
    ],
    ids=["openai", "gemini", "xai", "openai_compatible"],
)
async def test_openai_chat_loop_runs_tools_and_returns_final_text(
    tmp_path: Path, settings: ApiModelSettings, url: str, model: str
) -> None:
    calls = [
        openai_tool_call("call_1", "work_memory_search", json.dumps({"query": "acme"})),
        openai_tool_call("call_2", "work_memory_write", json.dumps({"title": "A", "body": "b"})),
    ]
    rig = build_rig(
        tmp_path,
        settings,
        [
            openai_completion(tool_calls=calls, prompt_tokens=500, completion_tokens=50),
            openai_completion(content=FINAL_TEXT, prompt_tokens=900, completion_tokens=90),
        ],
    )

    result = await rig.runner.run(make_request())

    assert result.exit_code == 0, result.stderr
    assert result.stdout == FINAL_TEXT
    assert len(rig.api.requests) == 2
    request = rig.api.requests[0]
    assert str(request.url) == url
    assert request.headers["authorization"] == f"Bearer {SECRET_KEY}"
    body = rig.api.bodies[0]
    assert body["model"] == model
    assert body["messages"] == [{"role": "user", "content": PROMPT}]
    for tool in body["tools"]:
        assert tool["type"] == "function"
        assert tool["function"]["parameters"]["type"] == "object"

    second = rig.api.bodies[1]["messages"]
    # The assistant turn with its tool calls verbatim (thought signatures too).
    assert second[1] == {"role": "assistant", "content": None, "tool_calls": calls}
    assert second[2] == {"role": "tool", "tool_call_id": "call_1", "content": "found: acme"}
    assert second[3]["role"] == "tool"
    assert second[3]["tool_call_id"] == "call_2"
    assert second[3]["content"].startswith("Error: ")
    assert GUARD_MESSAGE in second[3]["content"]

    usage = rig.ledger.usage()
    assert (usage.input_tokens, usage.output_tokens) == (1400, 140)


async def test_unparseable_arguments_go_back_as_a_tool_error(tmp_path: Path) -> None:
    rig = build_rig(
        tmp_path,
        ApiModelSettings(provider="openai"),
        [
            openai_completion(
                tool_calls=[openai_tool_call("call_1", "work_memory_search", "{not json")]
            ),
            openai_completion(content="gave up"),
        ],
    )
    result = await rig.runner.run(make_request())
    assert result.exit_code == 0
    tool_message = rig.api.bodies[1]["messages"][2]
    assert tool_message["tool_call_id"] == "call_1"
    assert tool_message["content"].startswith("Error: ")
    assert "JSON" in tool_message["content"]
    assert rig.mcp.calls == []


async def test_a_tool_outside_the_list_is_not_executed(tmp_path: Path) -> None:
    rig = build_rig(
        tmp_path,
        ApiModelSettings(provider="openai"),
        [
            openai_completion(
                tool_calls=[openai_tool_call("call_1", "work_memory_delete", '{"target": "x"}')]
            ),
            openai_completion(content="ok"),
        ],
    )
    await rig.runner.run(make_request())
    assert rig.mcp.calls == []
    assert rig.api.bodies[1]["messages"][2]["content"].startswith("Error: unknown tool")


# --- spending limit -------------------------------------------------------------


async def test_a_run_after_the_limit_calls_no_api(tmp_path: Path) -> None:
    settings = ApiModelSettings(provider="anthropic", monthly_limit_usd=1.0)
    ledger = SpendingLedger(tmp_path / "data")
    ledger.record_call(settings, 500_000, 0)  # $1.00 at $2/MTok
    rig = build_rig(
        tmp_path,
        settings,
        [anthropic_message([{"type": "text", "text": "never"}])],
        ledger=ledger,
    )

    result = await rig.runner.run(make_request())

    assert result.limit_hit is True
    assert result.exit_code != 0
    assert "spending limit" in result.stderr
    assert rig.api.requests == []
    assert rig.mcp.calls == []
    assert ledger.usage().runs == 0


async def test_a_run_crossing_the_limit_stops_before_the_next_call(tmp_path: Path) -> None:
    # $1000 per million input tokens: the first call's 1000 tokens cost $1.
    settings = ApiModelSettings(
        provider="anthropic",
        monthly_limit_usd=0.5,
        price_input_per_mtok=1000.0,
        price_output_per_mtok=0.0,
    )
    rig = build_rig(
        tmp_path,
        settings,
        [
            anthropic_message(
                [anthropic_tool_use("toolu_1", "work_memory_search", {"query": "a"})],
                stop_reason="tool_use",
                input_tokens=1000,
            ),
            anthropic_message([{"type": "text", "text": "never reached"}]),
        ],
    )

    result = await rig.runner.run(make_request())

    assert result.limit_hit is True
    assert result.exit_code != 0
    assert len(rig.api.requests) == 1
    assert rig.ledger.usage().cost_usd == pytest.approx(1.0)


# --- API errors -------------------------------------------------------------------


def _assert_no_secret(text: str) -> None:
    assert SECRET_KEY not in text
    assert SESSION_TOKEN not in text
    assert "Bearer" not in text
    assert "x-api-key" not in text.lower()


def _scan_logs(caplog: pytest.LogCaptureFixture) -> None:
    for record in caplog.records:
        _assert_no_secret(record.getMessage())


@pytest.mark.parametrize("provider", ["anthropic", "openai"])
async def test_401_reports_a_plain_error_without_the_key(
    tmp_path: Path, provider: ProviderName, caplog: pytest.LogCaptureFixture
) -> None:
    caplog.set_level(logging.DEBUG)
    # Providers echo part of a rejected key; none of it may come through.
    body = {"error": {"message": f"Incorrect API key provided: {SECRET_KEY}"}}
    rig = build_rig(tmp_path, ApiModelSettings(provider=provider), [json_reply(body, status=401)])

    result = await rig.runner.run(make_request())

    assert result.exit_code != 0
    assert not result.limit_hit
    # A rejected key is not the capture's fault: the curator stops the pass.
    assert result.not_signed_in is True
    assert "rejected the API key" in result.stderr
    assert "401" in result.stderr
    _assert_no_secret(result.stderr)
    _assert_no_secret(result.stdout)
    _scan_logs(caplog)


@pytest.mark.parametrize("provider", ["anthropic", "openai"])
async def test_429_is_a_limit_hit_and_scrubbed(
    tmp_path: Path, provider: ProviderName, caplog: pytest.LogCaptureFixture
) -> None:
    caplog.set_level(logging.DEBUG)
    body = {"error": {"message": f"You exceeded your current quota for key {SECRET_KEY}."}}
    rig = build_rig(tmp_path, ApiModelSettings(provider=provider), [json_reply(body, status=429)])

    result = await rig.runner.run(make_request())

    assert result.limit_hit is True
    assert result.exit_code != 0
    assert "429" in result.stderr
    assert "exceeded your current quota" in result.stderr
    _assert_no_secret(result.stderr)
    _scan_logs(caplog)


async def test_server_error_is_a_plain_failure(tmp_path: Path) -> None:
    body = {"type": "error", "error": {"type": "api_error", "message": "Internal server error"}}
    rig = build_rig(
        tmp_path, ApiModelSettings(provider="anthropic"), [json_reply(body, status=500)]
    )
    result = await rig.runner.run(make_request())
    assert result.exit_code != 0
    assert not result.limit_hit
    assert not result.not_signed_in
    assert "HTTP 500" in result.stderr and "Internal server error" in result.stderr


async def test_successful_run_logs_nothing_private(
    tmp_path: Path, caplog: pytest.LogCaptureFixture
) -> None:
    caplog.set_level(logging.DEBUG)
    rig = build_rig(
        tmp_path,
        ApiModelSettings(provider="openai"),
        [
            openai_completion(
                tool_calls=[openai_tool_call("c1", "work_memory_search", '{"query": "zebra"}')]
            ),
            openai_completion(content=FINAL_TEXT),
        ],
    )
    result = await rig.runner.run(make_request())
    assert result.exit_code == 0
    _scan_logs(caplog)
    for record in caplog.records:
        message = record.getMessage()
        assert PROMPT.splitlines()[0] not in message
        assert "found: zebra" not in message
        assert "ingested" not in message
    assert any(r.name == "palaia_hub.aitools.api_runner" for r in caplog.records)


# --- time and turn limits -----------------------------------------------------------


async def test_timeout_stops_a_hanging_call(tmp_path: Path) -> None:
    async def hang(_body: dict[str, Any]) -> httpx.Response:
        await asyncio.sleep(30)
        return httpx.Response(200, json={})

    rig = build_rig(tmp_path, ApiModelSettings(provider="anthropic"), [hang], timeout=0.5)
    started = time.monotonic()
    result = await rig.runner.run(make_request())
    assert result.timed_out is True
    assert result.exit_code != 0
    assert not result.limit_hit
    assert time.monotonic() - started < 10


async def test_turn_cap_stops_an_endless_tool_loop(tmp_path: Path) -> None:
    rig = build_rig(
        tmp_path,
        ApiModelSettings(provider="anthropic"),
        [
            anthropic_message(
                [anthropic_tool_use("toolu_x", "work_memory_search", {"query": "again"})],
                stop_reason="tool_use",
            )
        ],
        max_turns=3,
    )
    result = await rig.runner.run(make_request())
    assert result.exit_code != 0
    assert len(rig.api.requests) == 3
    assert "3 calls" in result.stderr


# --- preconditions ------------------------------------------------------------------


async def test_missing_key_starts_nothing(tmp_path: Path) -> None:
    rig = build_rig(
        tmp_path,
        ApiModelSettings(provider="xai"),
        [openai_completion(content="never")],
        key=None,
    )
    result = await rig.runner.run(make_request())
    assert result.exit_code != 0
    assert result.launched is False
    assert "no API key" in result.stderr
    assert rig.api.requests == []
    assert rig.ledger.usage().runs == 0


async def test_no_settings_starts_nothing(tmp_path: Path) -> None:
    rig = build_rig(tmp_path, None, [openai_completion(content="never")])
    result = await rig.runner.run(make_request())
    assert result.exit_code != 0
    assert result.launched is False
    assert rig.api.requests == []


async def test_unreadable_ledger_spends_nothing(tmp_path: Path) -> None:
    data = tmp_path / "data"
    data.mkdir()
    (data / "model_usage.json").write_text("{not json", encoding="utf-8")
    rig = build_rig(tmp_path, ApiModelSettings(provider="anthropic"), [anthropic_message([])])
    result = await rig.runner.run(make_request())
    assert result.exit_code != 0
    assert "spending ledger" in result.stderr
    assert rig.api.requests == []


def test_default_mcp_client_sends_the_session_token() -> None:
    client = default_mcp_client(make_request())
    transport = client.transport
    assert getattr(transport, "url", None) == "http://127.0.0.1:8420/mcp/curator"
    assert getattr(transport, "headers", {}) == {"Authorization": f"Bearer {SESSION_TOKEN}"}
