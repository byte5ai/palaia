"""An access key no header can carry never shows up in a message.

The HTTP client refuses such a header with an error that quotes it, key
included; that text would reach the status, the event and the log.
"""

from __future__ import annotations

import logging
import traceback
from pathlib import Path
from typing import Any

import httpx
import pytest

from palaia_hub.upstream.models import UpstreamAuthConfig, UpstreamConfig
from palaia_hub.upstream.secrets import SecretStore
from palaia_hub.upstream.service import UpstreamCredentialError, UpstreamService, one_line

pytestmark = pytest.mark.anyio

KEY = "canary-key-31337"


async def _status(tmp_path: Path, value: str) -> str:
    store = SecretStore(tmp_path / "home")
    store.put("k", value)
    config = UpstreamConfig(
        key="notes",
        kind="http",
        display_name="Notes",
        url="http://127.0.0.1:9/mcp",
        auth=UpstreamAuthConfig(secret_name="k"),
        connect_timeout=2.0,
    )
    service = UpstreamService([config], secret_store=store)
    try:
        status = await service.probe("notes")
        assert status.up is False
        return str(status.detail)
    finally:
        await service.aclose()
        store.close()


@pytest.mark.parametrize("value", [f"{KEY}\nsecond", f"{KEY}\x00", f"{KEY}ü"])
async def test_a_key_no_header_can_carry_is_named_not_quoted(
    tmp_path: Path, caplog: pytest.LogCaptureFixture, value: str
) -> None:
    caplog.set_level(logging.DEBUG)
    detail = await _status(tmp_path, value)
    assert "characters no key has" in detail
    assert KEY not in detail and KEY not in caplog.text


@pytest.mark.parametrize("value", [f"{KEY} ", f"\t{KEY}\n"])
async def test_space_around_a_pasted_key_does_no_harm(
    tmp_path: Path, caplog: pytest.LogCaptureFixture, value: str
) -> None:
    caplog.set_level(logging.DEBUG)
    detail = await _status(tmp_path, value)  # nothing listens at the address
    assert "characters" not in detail and "header" not in detail
    assert KEY not in detail and KEY not in caplog.text


def _config(**changes: Any) -> UpstreamConfig:
    named = {"key": "notes", "kind": "http", "display_name": "Notes", "connect_timeout": 2.0}
    return UpstreamConfig(**{**named, "url": "http://127.0.0.1:9/mcp", **changes})


@pytest.mark.parametrize(
    "changes",
    [
        {"auth": UpstreamAuthConfig(secret_name="k", value_template="Bearer {secret} ")},
        {"auth": UpstreamAuthConfig(secret_name="k", value_template="Bearer {secret}\n")},
        {"headers": {"X-Key": f"{KEY}\r\nX-Other: 1"}},
        {"headers": {"X-Key": f" {KEY}"}},
        {"headers": {"X-Key": f"{KEY}ü"}},
    ],
)
async def test_a_header_no_request_can_carry_is_named_not_quoted(
    tmp_path: Path, caplog: pytest.LogCaptureFixture, changes: dict[str, Any]
) -> None:
    caplog.set_level(logging.DEBUG)
    store = SecretStore(tmp_path / "home")
    store.put("k", KEY)
    service = UpstreamService([_config(**changes)], secret_store=store)
    try:
        status = await service.probe("notes")
        assert status.up is False and "no request can carry" in str(status.detail)
        with pytest.raises(UpstreamCredentialError) as refused:
            await service.open_client("notes", timeout=2.0)
        trace = "".join(traceback.format_exception(refused.value))
        for text in (str(status.detail), trace, caplog.text):
            assert KEY not in text
    finally:
        await service.aclose()
        store.close()


def test_a_refused_header_is_never_quoted() -> None:
    refused = httpx.LocalProtocolError(f"Illegal header value b'Bearer {KEY} '")
    assert KEY not in one_line(refused)
    assert KEY not in one_line(RuntimeError(f"Client failed to connect: {refused}"))
    other = "the tool wants another header value"
    assert other in one_line(RuntimeError(other))
