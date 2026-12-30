"""Connects a live import (:mod:`.live`) to an outside server of the hub.

The server is one palaia is connected to (``gateway.upstreams``), with the
credential or sign-in stored for it; the reader sees neither.
"""

from __future__ import annotations

import asyncio
import contextlib
import json
from collections.abc import AsyncIterator
from typing import Any

from mcp.types import TextContent

from ..upstream.secrets import SecretStoreError
from ..upstream.service import (
    UpstreamCredentialError,
    UpstreamNotConfiguredError,
    UpstreamService,
    one_line,
    refuses_sign_in,
)
from .live import (
    Connect,
    LiveImportError,
    LiveInterruptedError,
    LiveServer,
    ToolAnswerError,
    plain_result,
)
from .live_messages import LIVE_MESSAGES as _T

#: Seconds one call may take (a large note, a busy server).
READ_TIMEOUT = 60.0
#: Seconds a connection may take to close; then it is dropped.
CLOSE_TIMEOUT = 5.0


def _message(text: str) -> str:
    """What an error answer says: its ``message`` when it is JSON."""
    try:
        parsed = json.loads(text)
    except ValueError:
        return text
    message = parsed.get("message") if isinstance(parsed, dict) else None
    return message if isinstance(message, str) else text


def upstream_connector(upstreams: UpstreamService) -> Connect:
    """Opens the outside servers of ``upstreams`` for reading."""

    @contextlib.asynccontextmanager
    async def connect(key: str) -> AsyncIterator[LiveServer]:
        try:
            config = upstreams.config(key)
        except UpstreamNotConfiguredError as exc:
            raise LiveImportError(_T.later("not_connected", server=key)) from exc
        name = config.display_name
        if not config.enabled or upstreams.is_held(key):
            raise LiveImportError(_T.later("switched_off", name=name))
        sign_in = LiveInterruptedError(_T.later("sign_in", name=name))
        if upstreams.needs_sign_in(key):
            raise sign_in
        try:
            client = await upstreams.open_client(key, timeout=READ_TIMEOUT)
        except SecretStoreError as exc:
            raise LiveImportError(exc.message) from exc
        except UpstreamCredentialError as exc:
            raise LiveImportError(exc.text) from exc
        except Exception as exc:
            if refuses_sign_in(exc):
                raise sign_in from exc
            raise LiveImportError(
                _T.later("server_unreachable", name=name, reason=one_line(exc))
            ) from exc
        reconnecting = asyncio.Lock()

        async def call_tool(tool: str, arguments: dict[str, Any]) -> Any:
            nonlocal client
            async with reconnecting:
                if not client.is_connected():
                    client = await upstreams.open_client(key, timeout=READ_TIMEOUT)
                current = client
            try:
                result = await current.call_tool(tool, arguments, raise_on_error=False)
            except Exception as exc:
                if refuses_sign_in(exc):
                    raise sign_in from exc
                raise
            text = "\n".join(
                block.text for block in result.content if isinstance(block, TextContent)
            )
            if result.is_error:
                raise ToolAnswerError(one_line(RuntimeError(_message(text))))
            return plain_result(result.structured_content, text)

        try:
            tools = await client.list_tools()
            yield LiveServer(
                name=name,
                call_tool=call_tool,
                offered={
                    tool.name: frozenset((tool.inputSchema or {}).get("properties", {}))
                    for tool in tools
                },
            )
        finally:
            with contextlib.suppress(Exception):
                async with asyncio.timeout(CLOSE_TIMEOUT):
                    await client.close()  # type: ignore[no-untyped-call]

    return connect


__all__ = ["READ_TIMEOUT", "upstream_connector"]
