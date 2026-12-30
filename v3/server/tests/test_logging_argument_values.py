"""Issue #1427: what a caller sent with a badly formed call reaches no log line."""

from __future__ import annotations

import io
import logging
from collections.abc import Iterator

import httpx
import pytest
from fastmcp import Client, FastMCP
from pydantic import BaseModel, field_validator

from palaia_hub.config import HubConfig
from palaia_hub.logging import ArgumentValueFilter, setup_logging

SECRET = "correct-horse-battery"


class _Settings(BaseModel):
    password: int


class _Quoting(BaseModel):
    password: str

    @field_validator("password")
    @classmethod
    def _check(cls, value: str) -> str:
        raise ValueError(f"{value} is too short")


@pytest.fixture
def log() -> Iterator[io.StringIO]:
    """Everything FastMCP and the MCP library write, tracebacks included."""
    setup_logging(HubConfig())
    out = io.StringIO()
    handler = logging.StreamHandler(out)
    loggers = [logging.getLogger("fastmcp"), logging.getLogger()]
    levels = [logger.level for logger in loggers]
    for logger in loggers:
        logger.addHandler(handler)
        logger.setLevel(logging.DEBUG)
    try:
        yield out
    finally:
        for logger, level in zip(loggers, levels, strict=True):
            logger.removeHandler(handler)
            logger.setLevel(level)


def _server() -> FastMCP:
    server = FastMCP("test")

    @server.tool
    def store_secret(name: str, value: int) -> str:
        return name

    @server.tool
    def store_quoting(entry: _Quoting) -> str:
        return "stored"

    @server.tool
    def checks_in_its_body(value: str) -> str:
        return str(_Settings.model_validate({"password": value}))

    @server.tool
    def wraps_the_check(value: str) -> str:
        try:
            _Settings.model_validate({"password": value})
        except ValueError as exc:
            raise RuntimeError("the settings are wrong") from exc
        return "stored"

    @server.tool
    def groups_the_check(value: str) -> str:
        try:
            _Settings.model_validate({"password": value})
        except ValueError as exc:
            raise ExceptionGroup("two checks", [exc]) from None
        return "stored"

    @server.prompt
    def ask(value: int) -> str:
        return str(value)

    return server


@pytest.mark.anyio
@pytest.mark.parametrize(
    ("tool", "arguments", "said"),
    [
        ("store_secret", {"name": "n", "value": SECRET}, "value: int_parsing"),
        ("store_secret", {"name": "n", "value": 1, "extra": SECRET}, "extra: unexpected_keyword"),
        ("store_quoting", {"entry": {"password": SECRET}}, "entry: value_error"),
        ("checks_in_its_body", {"value": SECRET}, "password: int_parsing"),
        ("wraps_the_check", {"value": SECRET}, "RuntimeError"),
        ("groups_the_check", {"value": SECRET}, "ExceptionGroup"),
    ],
)
async def test_a_bad_tool_call_is_logged_without_its_values(
    log: io.StringIO, tool: str, arguments: dict[str, object], said: str
) -> None:
    async with Client(_server()) as client:
        result = await client.call_tool(tool, arguments, raise_on_error=False)

    assert result.is_error
    assert tool in log.getvalue()
    assert said in log.getvalue()
    assert SECRET not in log.getvalue()


@pytest.mark.anyio
async def test_a_bad_prompt_argument_is_logged_without_its_value(log: io.StringIO) -> None:
    async with Client(_server()) as client:
        with pytest.raises(Exception, match="'value'"):
            await client.get_prompt("ask", {"value": SECRET})

    assert "Error rendering prompt 'ask'" in log.getvalue()
    assert SECRET not in log.getvalue()


@pytest.mark.anyio
async def test_a_message_that_is_no_valid_request_is_logged_without_its_content(
    log: io.StringIO,
) -> None:
    app = _server().http_app(stateless_http=True, json_response=True)
    message = {
        "jsonrpc": "2.0",
        "id": 1,
        "method": "tools/call",
        "params": {"name": "store_secret", "arguments": SECRET},
    }
    async with (
        app.lifespan(app),
        httpx.AsyncClient(
            transport=httpx.ASGITransport(app=app), base_url="http://127.0.0.1"
        ) as client,
    ):
        answer = await client.post(
            "/mcp", json=message, headers={"Accept": "application/json, text/event-stream"}
        )

    assert "Invalid request parameters" in answer.text
    assert "Failed to validate request" in log.getvalue()
    assert SECRET not in log.getvalue()


def test_a_line_whose_arguments_do_not_fit_it_does_not_raise() -> None:
    try:
        _Settings.model_validate({"password": SECRET})
    except ValueError as exc:
        record = logging.LogRecord(
            "fastmcp", logging.ERROR, "", 0, "%s and %s", ("one",), (type(exc), exc, None)
        )

    assert ArgumentValueFilter().filter(record)

    assert record.getMessage().startswith("%s and %s")
    assert SECRET not in record.getMessage()
