"""Curation sessions over a provider API with the user's key (SPEC-701 "API keys").

:class:`ApiSessionRunner` implements the curator's
:class:`~palaia_hub.curator.session.SessionRunner` without any CLI: it is the
agent loop itself. Per run it connects to palaia's MCP endpoint for the
session (``request.endpoint``, ``Authorization: Bearer <request.token>``),
lists the profile's tools, hands them to the model in the provider's tool
format, executes the calls the model makes through MCP and feeds the results
back, until the model answers with text, a turn cap is hit or the run's time
is up.

Two wire formats (:mod:`palaia_hub.aitools.providers`): Anthropic's Messages
API and OpenAI-style chat completions. Raw ``httpx``, no provider SDKs.

Money: before every model call the :class:`~palaia_hub.aitools.spending.
SpendingLedger` is asked whether the monthly limit is reached; every call's
token counts are recorded as soon as the response arrives. A run stopped by
the limit, or by the provider's own 429, reports ``limit_hit`` so the
curator ends its pass without blaming the capture.

Privacy: the key goes into one request header and nowhere else. Nothing here
logs a prompt, a response, a tool result, a key or a header, and every error
message is scrubbed of the key and the session token before it leaves.
"""

from __future__ import annotations

import asyncio
import hashlib
import json
import logging
import re
import time
from collections.abc import Callable, Mapping, Sequence
from dataclasses import dataclass, field
from typing import Any, Protocol

import httpx
import mcp.types
from fastmcp import Client
from fastmcp.client.client import CallToolResult
from fastmcp.client.transports import StreamableHttpTransport

from ..curator.models import SessionResult
from ..curator.session import MCP_SERVER_NAME, SessionRequest
from ..netroute.transport import routed_client
from .model_settings import ApiModelSettings, api_key_secret_name
from .providers import ProviderInfo, provider_info, resolve_base_url, resolve_model
from .spending import SpendingLedger, SpendingLedgerError

logger = logging.getLogger("palaia_hub.aitools.api_runner")

#: Model calls per session before the run gives up.
DEFAULT_MAX_TURNS = 40
#: Seconds per session, MCP connection included.
DEFAULT_TIMEOUT = 300.0
#: The ``anthropic-version`` header (the current API version).
ANTHROPIC_VERSION = "2026-10-21"
#: ``max_tokens`` for one Messages API response (required there).
ANTHROPIC_MAX_TOKENS = 16000
#: How much of a provider's own error message a stderr line carries.
_ERROR_DETAIL_CHARS = 300

#: The tool-name charset and length both wire formats accept (OpenAI's 64
#: is the tighter limit).
_WIRE_NAME_RE = re.compile(r"^[A-Za-z0-9_-]{1,64}$")

SettingsProvider = Callable[[], ApiModelSettings | None]
#: Why ``settings`` may not get the stored key right now, if it may not.
EndpointCheck = Callable[[ApiModelSettings], str | None]
KeyProvider = Callable[[str], str | None]
HttpClientFactory = Callable[[], httpx.AsyncClient]
McpClientFactory = Callable[[SessionRequest], Client[Any]]


def default_mcp_client(request: SessionRequest) -> Client[Any]:
    """A fastmcp client over streamable HTTP to the session's endpoint."""
    headers = {"Authorization": f"Bearer {request.token}"} if request.token else None
    return Client(StreamableHttpTransport(request.endpoint, headers=headers))


# --- what one model turn produced --------------------------------------------


@dataclass(frozen=True, slots=True)
class _ToolCall:
    id: str
    wire_name: str
    arguments: dict[str, Any] | None
    #: Why ``arguments`` is ``None`` (unparseable JSON), sent back as the
    #: tool's error.
    argument_error: str = ""


@dataclass(slots=True)
class _Turn:
    text: str
    tool_calls: list[_ToolCall]
    input_tokens: int
    output_tokens: int
    #: The assistant message to append to the conversation, as the wire
    #: format wants it back.
    assistant_message: dict[str, Any]
    #: Set when the model declined: the run fails with this reason.
    refusal: str = ""


@dataclass(frozen=True, slots=True)
class _ToolOutcome:
    text: str
    is_error: bool


class _ApiError(Exception):
    """An API call failed; ``message`` is plain, scrubbed text for stderr."""

    def __init__(
        self, message: str, *, limit_hit: bool = False, key_rejected: bool = False
    ) -> None:
        super().__init__(message)
        self.message = message
        self.limit_hit = limit_hit
        self.key_rejected = key_rejected


class _Wire(Protocol):
    def tool_definitions(self, tools: Sequence[_WireTool]) -> list[dict[str, Any]]: ...

    def first_messages(self, prompt: str) -> list[dict[str, Any]]: ...

    async def call(
        self,
        http: httpx.AsyncClient,
        messages: list[dict[str, Any]],
        tools: list[dict[str, Any]],
    ) -> _Turn: ...

    def result_messages(
        self, calls: Sequence[_ToolCall], outcomes: Sequence[_ToolOutcome]
    ) -> list[dict[str, Any]]: ...


@dataclass(frozen=True, slots=True)
class _WireTool:
    wire_name: str
    description: str
    schema: dict[str, Any]


# --- shared helpers ----------------------------------------------------------


def _scrub(text: str, secrets: Sequence[str]) -> str:
    for secret in secrets:
        if secret:
            text = text.replace(secret, "***")
    return text


def _wire_name(name: str, taken: set[str]) -> str:
    """``name`` if both wire formats accept it, else a safe, unique alias."""
    if _WIRE_NAME_RE.match(name) and name not in taken:
        return name
    base = re.sub(r"[^A-Za-z0-9_-]+", "_", name).strip("_") or "tool"
    digest = hashlib.sha256(name.encode("utf-8")).hexdigest()[:8]
    return f"{base[:55]}_{digest}"


def _input_schema(raw: Mapping[str, Any] | None) -> dict[str, Any]:
    """An MCP tool's ``inputSchema`` as the object schema both wire formats
    want. (FastMCP servers, palaia's gateway included, already resolve
    ``$ref``s before listing a tool.)"""
    schema = dict(raw or {})
    schema["type"] = "object"
    schema.setdefault("properties", {})
    return schema


def _tool_result_text(result: CallToolResult) -> str:
    parts: list[str] = []
    for block in result.content:
        if isinstance(block, mcp.types.TextContent):
            parts.append(block.text)
        else:
            parts.append(json.dumps(block.model_dump(mode="json", exclude_none=True)))
    if not parts and result.structured_content is not None:
        parts.append(json.dumps(result.structured_content))
    return "\n".join(parts)


def _provider_error_detail(response: httpx.Response) -> str:
    """The provider's own error message from a JSON error body, if any."""
    try:
        payload = response.json()
    except ValueError:
        return ""
    error = payload.get("error") if isinstance(payload, dict) else None
    if isinstance(error, dict):
        message = error.get("message")
        if isinstance(message, str):
            return message[:_ERROR_DETAIL_CHARS]
    if isinstance(error, str):
        return error[:_ERROR_DETAIL_CHARS]
    if isinstance(payload, list) and payload and isinstance(payload[0], dict):
        # Google's error envelope can arrive as a one-element list.
        inner = payload[0].get("error")
        if isinstance(inner, dict) and isinstance(inner.get("message"), str):
            return str(inner["message"])[:_ERROR_DETAIL_CHARS]
    return ""


async def _post(
    http: httpx.AsyncClient,
    info: ProviderInfo,
    url: str,
    headers: dict[str, str],
    body: dict[str, Any],
    key: str,
) -> dict[str, Any]:
    """POST ``body`` and return the JSON reply, or raise :class:`_ApiError`."""
    try:
        response = await http.post(url, headers=headers, json=body)
    except httpx.TimeoutException as exc:
        raise _ApiError(
            f"the {info.label} API did not answer in time ({type(exc).__name__})."
        ) from None
    except httpx.HTTPError as exc:
        detail = _scrub(str(exc), [key])[:_ERROR_DETAIL_CHARS]
        raise _ApiError(
            f"could not reach the {info.label} API at {url}: {type(exc).__name__}: {detail}"
        ) from None
    status = response.status_code
    if status in (401, 403):
        # Never the body: some providers echo part of the rejected key.
        raise _ApiError(
            f"the {info.label} API rejected the API key (HTTP {status}). "
            "Fix: store a valid key for this provider in Settings › Model.",
            key_rejected=True,
        )
    if status == 429:
        detail = _scrub(_provider_error_detail(response), [key])
        raise _ApiError(
            f"the {info.label} API answered HTTP 429 (rate or quota limit)"
            + (f": {detail}" if detail else "")
            + ". The next scheduled run tries again.",
            limit_hit=True,
        )
    if status >= 400:
        detail = _scrub(_provider_error_detail(response), [key])
        raise _ApiError(
            f"the {info.label} API answered HTTP {status}" + (f": {detail}" if detail else ".")
        )
    try:
        payload = response.json()
    except ValueError:
        raise _ApiError(f"the {info.label} API answered with something that is not JSON.") from None
    if not isinstance(payload, dict):
        raise _ApiError(f"the {info.label} API answered with an unexpected JSON shape.")
    return payload


def _int(value: Any) -> int:
    return value if isinstance(value, int) and value > 0 else 0


def _dict(value: Any) -> dict[str, Any]:
    return value if isinstance(value, dict) else {}


# --- Anthropic Messages API --------------------------------------------------


@dataclass(slots=True)
class _AnthropicWire:
    info: ProviderInfo
    base_url: str
    model: str
    key: str

    def tool_definitions(self, tools: Sequence[_WireTool]) -> list[dict[str, Any]]:
        return [
            {"name": t.wire_name, "description": t.description, "input_schema": t.schema}
            for t in tools
        ]

    def first_messages(self, prompt: str) -> list[dict[str, Any]]:
        return [{"role": "user", "content": prompt}]

    async def call(
        self,
        http: httpx.AsyncClient,
        messages: list[dict[str, Any]],
        tools: list[dict[str, Any]],
    ) -> _Turn:
        body: dict[str, Any] = {
            "model": self.model,
            "max_tokens": ANTHROPIC_MAX_TOKENS,
            "messages": messages,
        }
        if tools:
            body["tools"] = tools
        headers = {
            "x-api-key": self.key,
            "anthropic-version": ANTHROPIC_VERSION,
            "content-type": "application/json",
        }
        payload = await _post(
            http, self.info, f"{self.base_url}/v1/messages", headers, body, self.key
        )
        content = payload.get("content")
        blocks: list[dict[str, Any]] = (
            [b for b in content if isinstance(b, dict)] if isinstance(content, list) else []
        )
        usage = _dict(payload.get("usage"))
        # Cache writes and reads are billed differently; counting them at the
        # full input price errs on the side of stopping early.
        input_tokens = (
            _int(usage.get("input_tokens"))
            + _int(usage.get("cache_creation_input_tokens"))
            + _int(usage.get("cache_read_input_tokens"))
        )
        calls = [
            _ToolCall(
                id=str(b.get("id", "")),
                wire_name=str(b.get("name", "")),
                arguments=b["input"] if isinstance(b.get("input"), dict) else {},
            )
            for b in blocks
            if b.get("type") == "tool_use"
        ]
        text = "".join(str(b.get("text", "")) for b in blocks if b.get("type") == "text")
        refusal = ""
        if payload.get("stop_reason") == "refusal":
            refusal = f"the {self.info.label} model declined to continue (stop reason: refusal)."
        return _Turn(
            text=text,
            tool_calls=calls,
            input_tokens=input_tokens,
            output_tokens=_int(usage.get("output_tokens")),
            # The whole content goes back unchanged: thinking blocks included.
            assistant_message={"role": "assistant", "content": blocks},
            refusal=refusal,
        )

    def result_messages(
        self, calls: Sequence[_ToolCall], outcomes: Sequence[_ToolOutcome]
    ) -> list[dict[str, Any]]:
        # Every result of one assistant turn in one user message.
        return [
            {
                "role": "user",
                "content": [
                    {
                        "type": "tool_result",
                        "tool_use_id": call.id,
                        "content": outcome.text,
                        **({"is_error": True} if outcome.is_error else {}),
                    }
                    for call, outcome in zip(calls, outcomes, strict=True)
                ],
            }
        ]


# --- OpenAI-style chat completions -------------------------------------------


@dataclass(slots=True)
class _OpenAIChatWire:
    info: ProviderInfo
    base_url: str
    model: str
    key: str

    def tool_definitions(self, tools: Sequence[_WireTool]) -> list[dict[str, Any]]:
        return [
            {
                "type": "function",
                "function": {
                    "name": t.wire_name,
                    "description": t.description,
                    "parameters": t.schema,
                },
            }
            for t in tools
        ]

    def first_messages(self, prompt: str) -> list[dict[str, Any]]:
        return [{"role": "user", "content": prompt}]

    async def call(
        self,
        http: httpx.AsyncClient,
        messages: list[dict[str, Any]],
        tools: list[dict[str, Any]],
    ) -> _Turn:
        body: dict[str, Any] = {"model": self.model, "messages": messages}
        if tools:
            body["tools"] = tools
        headers = {"Authorization": f"Bearer {self.key}", "content-type": "application/json"}
        payload = await _post(
            http, self.info, f"{self.base_url}/chat/completions", headers, body, self.key
        )
        choices = payload.get("choices")
        choice = choices[0] if isinstance(choices, list) and choices else {}
        message = choice.get("message") if isinstance(choice, dict) else None
        if not isinstance(message, dict):
            raise _ApiError(f"the {self.info.label} API answered without a message.")
        usage = _dict(payload.get("usage"))
        raw_calls = message.get("tool_calls")
        tool_calls: list[dict[str, Any]] = (
            [c for c in raw_calls if isinstance(c, dict)] if isinstance(raw_calls, list) else []
        )
        calls: list[_ToolCall] = []
        for raw in tool_calls:
            function = _dict(raw.get("function"))
            arguments_text = function.get("arguments") or "{}"
            arguments: dict[str, Any] | None
            error = ""
            try:
                parsed = (
                    json.loads(arguments_text)
                    if isinstance(arguments_text, str)
                    else arguments_text
                )
            except ValueError:
                parsed = None
            if isinstance(parsed, dict):
                arguments = parsed
            else:
                arguments = None
                error = "the tool arguments were not a valid JSON object; call the tool again."
            calls.append(
                _ToolCall(
                    id=str(raw.get("id", "")),
                    wire_name=str(function.get("name", "")),
                    arguments=arguments,
                    argument_error=error,
                )
            )
        content = message.get("content")
        text = content if isinstance(content, str) else ""
        assistant: dict[str, Any] = {"role": "assistant", "content": text or None}
        if tool_calls:
            # Verbatim: Gemini carries thought signatures inside each call.
            assistant["tool_calls"] = tool_calls
        refusal_text = message.get("refusal")
        refusal = ""
        if isinstance(refusal_text, str) and refusal_text and not calls:
            refusal = f"the {self.info.label} model declined to continue."
        return _Turn(
            text=text,
            tool_calls=calls,
            input_tokens=_int(usage.get("prompt_tokens")),
            output_tokens=_int(usage.get("completion_tokens")),
            assistant_message=assistant,
            refusal=refusal,
        )

    def result_messages(
        self, calls: Sequence[_ToolCall], outcomes: Sequence[_ToolOutcome]
    ) -> list[dict[str, Any]]:
        return [
            {
                "role": "tool",
                "tool_call_id": call.id,
                "content": f"Error: {outcome.text}" if outcome.is_error else outcome.text,
            }
            for call, outcome in zip(calls, outcomes, strict=True)
        ]


# --- the runner --------------------------------------------------------------


@dataclass
class _RunState:
    turns: int = 0
    input_tokens: int = 0
    output_tokens: int = 0
    tool_calls: int = 0
    outcome: str = "error"
    secrets: list[str] = field(default_factory=list)


class _Stop(Exception):
    def __init__(self, result: SessionResult) -> None:
        super().__init__(result.stderr)
        self.result = result


class ApiSessionRunner:
    """Runs one curation session as an agent loop over a provider API.

    Args:
        api_settings_provider: returns the current ``model.api`` settings, or
            ``None`` when none are configured. Called once per run, so a
            change in the dashboard takes effect with the next session.
        key_provider: looks a secret up by name (the hub's ``SecretStore.get``);
            asked for :func:`~palaia_hub.aitools.model_settings.api_key_secret_name`.
        ledger: the monthly spending ledger.
        http_client_factory: builds the ``httpx.AsyncClient`` for one run
            (tests pass one with a ``MockTransport``).
        mcp_client_factory: builds the (not yet entered) MCP client for one
            run; default :func:`default_mcp_client`.
        timeout: seconds for the whole session.
        max_turns: model calls per session before the run gives up.
        endpoint_check: asked right before the key is read, with the
            settings the run will use: a reason means the key does not go
            to that endpoint and the run stops (a palaia agent's own model,
            SPEC-704: its key and its endpoint are checked as a pair).
    """

    def __init__(
        self,
        api_settings_provider: SettingsProvider,
        key_provider: KeyProvider,
        ledger: SpendingLedger,
        *,
        http_client_factory: HttpClientFactory | None = None,
        mcp_client_factory: McpClientFactory | None = None,
        timeout: float = DEFAULT_TIMEOUT,
        max_turns: int = DEFAULT_MAX_TURNS,
        endpoint_check: EndpointCheck | None = None,
    ) -> None:
        self._settings_provider = api_settings_provider
        self._endpoint_check = endpoint_check
        self._key_provider = key_provider
        self._ledger = ledger
        self._http_client_factory = http_client_factory or self._default_http_client
        self._mcp_client_factory = mcp_client_factory or default_mcp_client
        self.timeout = timeout
        self.max_turns = max_turns

    def _default_http_client(self) -> httpx.AsyncClient:
        return routed_client(timeout=httpx.Timeout(self.timeout, connect=15.0))

    async def run(self, request: SessionRequest) -> SessionResult:
        started = time.monotonic()
        state = _RunState(secrets=[request.token or ""])

        def finish(result: SessionResult) -> SessionResult:
            duration = time.monotonic() - started
            logger.info(
                "api session: outcome=%s turns=%d tool_calls=%d input_tokens=%d "
                "output_tokens=%d duration=%.1fs",
                state.outcome,
                state.turns,
                state.tool_calls,
                state.input_tokens,
                state.output_tokens,
                duration,
            )
            return SessionResult(
                exit_code=result.exit_code,
                stdout=result.stdout,
                stderr=_scrub(result.stderr, state.secrets),
                timed_out=result.timed_out,
                duration_seconds=duration,
                launched=result.launched,
                limit_hit=result.limit_hit,
                not_signed_in=result.not_signed_in,
            )

        try:
            settings, wire = self._prepare(state)
            async with asyncio.timeout(self.timeout):
                return finish(await self._loop(request, settings, wire, state))
        except _Stop as stop:
            return finish(stop.result)
        except TimeoutError:
            state.outcome = "timeout"
            return finish(
                SessionResult(
                    exit_code=-1,
                    stderr=f"curation session exceeded {self.timeout:.0f}s and was stopped",
                    timed_out=True,
                )
            )

    # -- before the first call --------------------------------------------

    def _prepare(self, state: _RunState) -> tuple[ApiModelSettings, _Wire]:
        settings = self._settings_provider()
        if settings is None:
            state.outcome = "not_configured"
            raise _Stop(
                SessionResult(
                    exit_code=1,
                    stderr="no API provider is configured. Fix: choose one in Settings › Model.",
                    launched=False,
                )
            )
        info = provider_info(settings.provider)
        model = resolve_model(settings)
        base_url = resolve_base_url(settings)
        if not model or not base_url:
            state.outcome = "not_configured"
            raise _Stop(
                SessionResult(
                    exit_code=1,
                    stderr=(
                        f"the {info.label} provider needs a model and a base URL. "
                        "Fix: set both in Settings › Model."
                    ),
                    launched=False,
                )
            )
        self._check_limit(settings, state)
        # The endpoint and the key are read together, with nothing awaited
        # in between: the key never goes to an endpoint it no longer
        # belongs to.
        problem = self._endpoint_check(settings) if self._endpoint_check is not None else None
        if problem:
            state.outcome = "endpoint_refused"
            raise _Stop(SessionResult(exit_code=1, stderr=problem, launched=False))
        key = self._key_provider(api_key_secret_name(settings.provider)) or ""
        if not key:
            state.outcome = "no_key"
            raise _Stop(
                SessionResult(
                    exit_code=1,
                    stderr=(
                        f"no API key is stored for {info.label}. Fix: enter it in Settings › Model."
                    ),
                    launched=False,
                )
            )
        state.secrets.append(key)
        try:
            self._ledger.record_run()
        except SpendingLedgerError as exc:
            state.outcome = "ledger_error"
            raise _Stop(SessionResult(exit_code=1, stderr=str(exc), launched=False)) from exc
        wire: _Wire
        if info.wire == "anthropic":
            wire = _AnthropicWire(info=info, base_url=base_url, model=model, key=key)
        else:
            wire = _OpenAIChatWire(info=info, base_url=base_url, model=model, key=key)
        return settings, wire

    def _check_limit(self, settings: ApiModelSettings, state: _RunState) -> None:
        try:
            reached = self._ledger.limit_reached(settings)
            usage = self._ledger.usage() if reached else None
        except SpendingLedgerError as exc:
            state.outcome = "ledger_error"
            raise _Stop(SessionResult(exit_code=1, stderr=str(exc))) from exc
        if usage is not None:
            state.outcome = "spending_limit"
            raise _Stop(
                SessionResult(
                    exit_code=1,
                    stderr=(
                        f"the monthly spending limit of ${settings.monthly_limit_usd:.2f} is "
                        f"reached (${usage.cost_usd:.2f} spent in {usage.month}, UTC). Runs "
                        "resume next month, or after raising the limit in Settings › Model."
                    ),
                    limit_hit=True,
                )
            )

    # -- the loop -----------------------------------------------------------

    async def _loop(
        self,
        request: SessionRequest,
        settings: ApiModelSettings,
        wire: _Wire,
        state: _RunState,
    ) -> SessionResult:
        try:
            mcp_client = self._mcp_client_factory(request)
            async with mcp_client, self._http_client_factory() as http:
                tools, names = await self._session_tools(mcp_client, request)
                definitions = wire.tool_definitions(tools)
                messages = wire.first_messages(request.prompt)
                while True:
                    if state.turns >= self.max_turns:
                        state.outcome = "turn_cap"
                        return SessionResult(
                            exit_code=1,
                            stderr=(
                                f"the model made {self.max_turns} calls without a final "
                                "answer; the session was stopped."
                            ),
                        )
                    self._check_limit(settings, state)
                    try:
                        turn = await wire.call(http, messages, definitions)
                    except _ApiError as exc:
                        state.outcome = (
                            "rate_limited"
                            if exc.limit_hit
                            else "key_rejected"
                            if exc.key_rejected
                            else "api_error"
                        )
                        return SessionResult(
                            exit_code=1,
                            stderr=exc.message,
                            limit_hit=exc.limit_hit,
                            not_signed_in=exc.key_rejected,
                        )
                    state.turns += 1
                    state.input_tokens += turn.input_tokens
                    state.output_tokens += turn.output_tokens
                    try:
                        self._ledger.record_call(settings, turn.input_tokens, turn.output_tokens)
                    except SpendingLedgerError as exc:
                        state.outcome = "ledger_error"
                        return SessionResult(exit_code=1, stderr=str(exc))
                    if turn.refusal:
                        state.outcome = "refusal"
                        return SessionResult(exit_code=1, stdout=turn.text, stderr=turn.refusal)
                    if not turn.tool_calls:
                        state.outcome = "ok"
                        return SessionResult(exit_code=0, stdout=turn.text)
                    messages.append(turn.assistant_message)
                    outcomes = [
                        await self._execute(mcp_client, call, names, state)
                        for call in turn.tool_calls
                    ]
                    messages.extend(wire.result_messages(turn.tool_calls, outcomes))
        except (TimeoutError, _Stop):
            raise
        except Exception as exc:  # the MCP connection, mostly
            state.outcome = "mcp_error"
            detail = _scrub(f"{type(exc).__name__}: {exc}", state.secrets)
            return SessionResult(
                exit_code=1,
                stderr=(
                    f"the session could not use palaia's MCP endpoint {request.endpoint}: "
                    f"{detail[:_ERROR_DETAIL_CHARS]}"
                ),
            )

    async def _session_tools(
        self, client: Client[Any], request: SessionRequest
    ) -> tuple[list[_WireTool], dict[str, str]]:
        """The session's MCP tools in wire form, and ``{wire name: MCP name}``.

        With ``request.allowed_tools`` set (``mcp__palaia__<tool>``), only
        those are offered; the gateway refuses the rest anyway.
        """
        allowed = set(request.allowed_tools)
        prefix = f"mcp__{MCP_SERVER_NAME}__"
        wire_tools: list[_WireTool] = []
        names: dict[str, str] = {}
        for tool in await client.list_tools():
            if allowed and f"{prefix}{tool.name}" not in allowed:
                continue
            wire_name = _wire_name(tool.name, set(names))
            names[wire_name] = tool.name
            wire_tools.append(
                _WireTool(
                    wire_name=wire_name,
                    description=tool.description or tool.title or tool.name,
                    schema=_input_schema(tool.inputSchema),
                )
            )
        return wire_tools, names

    async def _execute(
        self,
        client: Client[Any],
        call: _ToolCall,
        names: Mapping[str, str],
        state: _RunState,
    ) -> _ToolOutcome:
        """Run one tool call through MCP. Failures go back to the model as
        tool errors: the curator guard refuses calls on purpose, and the
        model has to read why."""
        state.tool_calls += 1
        if call.arguments is None:
            return _ToolOutcome(call.argument_error, is_error=True)
        name = names.get(call.wire_name)
        if name is None:
            return _ToolOutcome(
                f"unknown tool {call.wire_name!r}; use one of the tools offered.", is_error=True
            )
        try:
            result = await client.call_tool(name, call.arguments, raise_on_error=False)
        except Exception as exc:  # a protocol-level refusal
            return _ToolOutcome(_scrub(str(exc), state.secrets) or type(exc).__name__, True)
        if not isinstance(result, CallToolResult):  # a task handle; never requested
            return _ToolOutcome("the tool returned no result.", is_error=True)
        return _ToolOutcome(_tool_result_text(result), is_error=bool(result.is_error))


__all__ = [
    "ANTHROPIC_VERSION",
    "DEFAULT_MAX_TURNS",
    "DEFAULT_TIMEOUT",
    "ApiSessionRunner",
    "HttpClientFactory",
    "KeyProvider",
    "McpClientFactory",
    "SettingsProvider",
    "default_mcp_client",
]
