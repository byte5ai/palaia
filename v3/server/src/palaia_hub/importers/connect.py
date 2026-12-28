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
from .live import Connect, LiveImportError, LiveServer, ToolAnswerError, plain_result

#: Seconds one call may take (a large note, a busy server).
READ_TIMEOUT = 60.0
#: Seconds the end of a connection may take.
CLOSE_TIMEOUT = 10.0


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
            raise LiveImportError(
                f"palaia is no longer connected to {key!r}. Connect it again, then check again."
            ) from exc
        name = config.display_name
        if not config.enabled or upstreams.is_held(key):
            raise LiveImportError(
                f"{name} is switched off. Switch it on under Add-ons, then check again."
            )
        sign_in = LiveImportError(
            f"{name} needs you to sign in (again). Sign in on this page, then check again."
        )
        if upstreams.needs_sign_in(key):
            raise sign_in
        try:
            client = await upstreams.open_client(key, timeout=READ_TIMEOUT)
        except (SecretStoreError, UpstreamCredentialError) as exc:
            raise LiveImportError(str(exc)) from exc
        except Exception as exc:
            if refuses_sign_in(exc):
                raise sign_in from exc
            raise LiveImportError(
                f"palaia could not reach {name}: {one_line(exc)}. Check that it is running and "
                f"that its address is right, then check again."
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
            # A server that no longer answers must not hold up a cancel.
            with contextlib.suppress(Exception):
                await asyncio.wait_for(client.close(), CLOSE_TIMEOUT)  # type: ignore[no-untyped-call]

    return connect


__all__ = ["READ_TIMEOUT", "upstream_connector"]
