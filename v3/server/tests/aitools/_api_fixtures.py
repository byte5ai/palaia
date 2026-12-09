"""Fakes for the API-key runner tests: a real in-memory MCP server, scripted
provider APIs behind ``httpx.MockTransport``, and a runner wired to them.

Imported by ``test_api_runner*.py`` and ``test_spending*.py`` (this folder's
``conftest.py`` belongs to another suite).
"""

from __future__ import annotations

import json
from collections.abc import Awaitable, Callable
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

import httpx
from fastmcp import Client, FastMCP
from fastmcp.exceptions import ToolError
from pydantic import BaseModel

from palaia_hub.aitools.api_runner import ApiSessionRunner
from palaia_hub.aitools.model_settings import ApiModelSettings, api_key_secret_name
from palaia_hub.aitools.spending import SpendingLedger
from palaia_hub.curator.session import SessionRequest

#: A key that must never show up in a result, an error or a log line.
SECRET_KEY = "sk-test-NEVER-LEAK-4f9c2a7e1b"
#: The session's MCP bearer token, equally private.
SESSION_TOKEN = "curator-token-NEVER-LEAK-0123456789"

#: The guard's refusal text the model has to see.
GUARD_MESSAGE = "refused by the curator guard: writes must carry the capture id"

PROMPT = "Curate capture cap-1.\nEnd with one line of JSON."
FINAL_TEXT = 'Done.\n{"action":"ingested","targets":["work/acme"],"summary":"s","reason":"r"}'


class Change(BaseModel):
    """A nested model: the tool schema must reach the model intact."""

    target: str
    text: str


@dataclass
class McpFake:
    server: FastMCP
    calls: list[tuple[str, dict[str, Any]]] = field(default_factory=list)


def build_mcp() -> McpFake:
    """Four tools: a search that answers, a write the guard refuses, an edit
    with a nested schema, and a delete the session is not allowed."""
    server = FastMCP("palaia-test")
    fake = McpFake(server=server)

    @server.tool
    def work_memory_search(query: str) -> str:
        """Search the vault."""
        fake.calls.append(("work_memory_search", {"query": query}))
        return f"found: {query}"

    @server.tool
    def work_memory_write(title: str, body: str) -> str:
        """Write a note."""
        fake.calls.append(("work_memory_write", {"title": title, "body": body}))
        raise ToolError(GUARD_MESSAGE)

    @server.tool
    def work_memory_edit(change: Change) -> str:
        """Edit a note."""
        fake.calls.append(("work_memory_edit", change.model_dump()))
        return "edited"

    @server.tool
    def work_memory_delete(target: str) -> str:
        """Delete a note."""
        fake.calls.append(("work_memory_delete", {"target": target}))
        return "deleted"

    return fake


ALLOWED_TOOLS = (
    "mcp__palaia__work_memory_edit",
    "mcp__palaia__work_memory_search",
    "mcp__palaia__work_memory_write",
)


def make_request(allowed: tuple[str, ...] = ALLOWED_TOOLS) -> SessionRequest:
    return SessionRequest(
        vault="work",
        capture_id="cap-1",
        prompt=PROMPT,
        endpoint="http://127.0.0.1:8420/mcp/curator",
        allowed_tools=allowed,
        token=SESSION_TOKEN,
    )


Reply = Callable[[dict[str, Any]], httpx.Response | Awaitable[httpx.Response]]


@dataclass
class FakeApi:
    """A scripted provider API: one reply per request, in order; the last
    reply repeats. Records every request's URL, headers and JSON body."""

    replies: list[Reply]
    requests: list[httpx.Request] = field(default_factory=list)
    bodies: list[dict[str, Any]] = field(default_factory=list)

    async def handler(self, request: httpx.Request) -> httpx.Response:
        body = json.loads(request.content)
        self.requests.append(request)
        self.bodies.append(body)
        reply = self.replies[min(len(self.bodies) - 1, len(self.replies) - 1)]
        result = reply(body)
        if isinstance(result, httpx.Response):
            return result
        return await result

    def client(self) -> httpx.AsyncClient:
        return httpx.AsyncClient(transport=httpx.MockTransport(self.handler))


def json_reply(payload: dict[str, Any], status: int = 200) -> Reply:
    return lambda _body: httpx.Response(status, json=payload)


# --- Anthropic Messages API replies ------------------------------------------


def anthropic_message(
    content: list[dict[str, Any]],
    *,
    stop_reason: str = "end_turn",
    input_tokens: int = 1000,
    output_tokens: int = 100,
) -> Reply:
    return json_reply(
        {
            "id": "msg_1",
            "type": "message",
            "role": "assistant",
            "model": "claude-sonnet-5-5",
            "content": content,
            "stop_reason": stop_reason,
            "usage": {"input_tokens": input_tokens, "output_tokens": output_tokens},
        }
    )


def anthropic_tool_use(tool_id: str, name: str, arguments: dict[str, Any]) -> dict[str, Any]:
    return {"type": "tool_use", "id": tool_id, "name": name, "input": arguments}


# --- OpenAI chat completions replies -----------------------------------------


def openai_completion(
    *,
    content: str | None = None,
    tool_calls: list[dict[str, Any]] | None = None,
    prompt_tokens: int = 1000,
    completion_tokens: int = 100,
) -> Reply:
    message: dict[str, Any] = {"role": "assistant", "content": content, "refusal": None}
    if tool_calls:
        message["tool_calls"] = tool_calls
    return json_reply(
        {
            "id": "chatcmpl-1",
            "object": "chat.completion",
            "choices": [
                {
                    "index": 0,
                    "message": message,
                    "finish_reason": "tool_calls" if tool_calls else "stop",
                }
            ],
            "usage": {
                "prompt_tokens": prompt_tokens,
                "completion_tokens": completion_tokens,
                "total_tokens": prompt_tokens + completion_tokens,
            },
        }
    )


def openai_tool_call(call_id: str, name: str, arguments: str) -> dict[str, Any]:
    return {
        "id": call_id,
        "type": "function",
        "function": {"name": name, "arguments": arguments},
        # What Gemini's compatibility layer adds; it must travel back as is.
        "extra_content": {"google": {"thought_signature": f"sig-{call_id}"}},
    }


# --- the runner ----------------------------------------------------------------


@dataclass
class Rig:
    runner: ApiSessionRunner
    api: FakeApi
    mcp: McpFake
    ledger: SpendingLedger
    key_lookups: list[str]


def build_rig(
    tmp_path: Path,
    settings: ApiModelSettings | None,
    replies: list[Reply],
    *,
    key: str | None = SECRET_KEY,
    timeout: float = 30.0,
    max_turns: int = 40,
    ledger: SpendingLedger | None = None,
) -> Rig:
    api = FakeApi(replies=replies)
    mcp = build_mcp()
    ledger = ledger or SpendingLedger(tmp_path / "data")
    lookups: list[str] = []

    def key_provider(name: str) -> str | None:
        lookups.append(name)
        if settings is not None and name == api_key_secret_name(settings.provider):
            return key
        return None

    runner = ApiSessionRunner(
        lambda: settings,
        key_provider,
        ledger,
        http_client_factory=api.client,
        mcp_client_factory=lambda _request: Client(mcp.server),
        timeout=timeout,
        max_turns=max_turns,
    )
    return Rig(runner=runner, api=api, mcp=mcp, ledger=ledger, key_lookups=lookups)
