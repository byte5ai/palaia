"""A secret no header can carry never shows up in a message or the log.

The HTTP client refuses such a header with an error that quotes it, key
included; that text would reach the status, the event and, with its
traceback, the log (issue #1310: also through the text around the key, a
static header or a sign-in's access token).
"""

from __future__ import annotations

import logging
import traceback
from pathlib import Path
from types import SimpleNamespace
from typing import Any

import httpx
import pytest

from palaia_hub.importers.connect import upstream_connector
from palaia_hub.importers.jobs import ImportJobManager
from palaia_hub.upstream.models import UpstreamAuthConfig, UpstreamConfig
from palaia_hub.upstream.oauth import SignInNeededError, UpstreamOAuth
from palaia_hub.upstream.oauth_protocol import (
    ClientRegistration,
    OAuthError,
    ServerMetadata,
    refresh,
)
from palaia_hub.upstream.secrets import SecretStore
from palaia_hub.upstream.service import (
    UpstreamCredentialError,
    UpstreamService,
    is_header_text,
    one_line,
)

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


def test_a_refused_header_is_never_quoted() -> None:
    refused = httpx.LocalProtocolError(f"Illegal header value b'Bearer {KEY} '")
    assert KEY not in one_line(refused)
    assert KEY not in one_line(RuntimeError(f"Client failed to connect: {refused}"))


def test_only_a_refused_header_is_replaced() -> None:
    said = "the header value of cell B2 is missing"
    assert one_line(RuntimeError(said)) == said


BAD_HEADERS: list[dict[str, Any]] = [
    {"auth": {"secret_name": "k", "value_template": "Bearer {secret} "}},
    {"auth": {"secret_name": "k", "value_template": "Bearer {secret}\n"}},
    {"auth": {"secret_name": "k", "value_template": "Bearer\n{secret}"}},
    {"auth": {"secret_name": "k", "value_template": "Bearer {secret} {other}"}},
    {"headers": {"X-Api-Key": f"{KEY} "}},
    {"headers": {"X-Api-Key": f"{KEY}\nsecond"}},
    {"headers": {"X-Api-Key": f"{KEY}ü"}},
    {"headers": {f"X-Api-Key: {KEY}": "x"}},
    {"headers": {"X-Bad": "x\n"}, "auth": {"secret_name": "k"}},
]


@pytest.mark.parametrize("extra", BAD_HEADERS, ids=str)
async def test_a_header_that_cannot_be_sent_is_refused_before_a_request(
    tmp_path: Path, caplog: pytest.LogCaptureFixture, extra: dict[str, Any]
) -> None:
    caplog.set_level(logging.DEBUG)
    store = SecretStore(tmp_path / "home")
    store.put("k", KEY)
    config = UpstreamConfig(
        key="notes",
        kind="http",
        display_name="Notes",
        url="http://127.0.0.1:9/mcp",
        connect_timeout=2.0,
        **extra,
    )
    service = UpstreamService([config], secret_store=store)

    async def no_identity() -> None:
        return None

    async def no_memory(_name: str) -> Any:
        return SimpleNamespace(identity=no_identity)

    try:
        with pytest.raises(UpstreamCredentialError) as caught:
            await service.open_client("notes", timeout=2.0)
        assert "config.yaml" in str(caught.value)
        assert KEY not in "".join(traceback.format_exception(caught.value))
        assert KEY not in str((await service.probe("notes")).detail)

        # The way it came to light: a live import logs the whole traceback.
        jobs = ImportJobManager(tmp_path / "jobs", no_memory, free_bytes=lambda _path: 1 << 40)
        jobs.connect = upstream_connector(service)
        job = await jobs.create(
            vault="work", source="basic-memory", transport="live", origin="Notes", server="notes"
        )
        await jobs.preview(job.id)
        job = await jobs.wait(job.id, 30)
        assert job.error is not None and "config.yaml" in job.error
        assert "Traceback" in caplog.text and KEY not in caplog.text + job.error
    finally:
        await service.aclose()
        store.close()


def test_a_header_may_hold_what_the_http_client_takes() -> None:
    assert is_header_text("Bearer a b") and not is_header_text(" a") and not is_header_text("")


SERVER = ServerMetadata(
    issuer="https://login.example.com",
    authorization_endpoint="https://login.example.com/authorize",
    token_endpoint="https://login.example.com/token",
    registration_endpoint=None,
    scopes_supported=(),
    iss_supported=False,
    token_auth_methods=None,
)


@pytest.mark.parametrize("token", [f"{KEY} ", f" {KEY}", f"{KEY}\n", f"{KEY}ü", f"Bearer {KEY}"])
async def test_an_access_token_no_header_can_carry_is_not_taken(
    tmp_path: Path, caplog: pytest.LogCaptureFixture, token: str
) -> None:
    caplog.set_level(logging.DEBUG)

    def answer(_request: httpx.Request) -> httpx.Response:
        return httpx.Response(200, json={"access_token": token, "token_type": "Bearer"})

    async with httpx.AsyncClient(transport=httpx.MockTransport(answer)) as client:
        with pytest.raises(OAuthError) as caught:
            await refresh(
                client,
                SERVER,
                ClientRegistration(
                    client_id="palaia",
                    client_secret=None,
                    auth_method="none",
                    redirect_uri="https://hub.example.com/cb",
                    source="dynamic",
                ),
                refresh_token="r",
                resource="https://notes.example.com/mcp",
                scopes=(),
                now=0.0,
            )
    assert "cannot send" in caught.value.english()
    assert KEY not in "".join(traceback.format_exception(caught.value)) + caplog.text


async def test_such_a_token_stored_by_an_earlier_palaia_needs_a_new_sign_in(
    tmp_path: Path, caplog: pytest.LogCaptureFixture
) -> None:
    caplog.set_level(logging.DEBUG)
    store = SecretStore(tmp_path / "home")
    record = (
        f'{{"tokens": {{"access_token": "{KEY} "}}, "resource": "https://notes.example.com/mcp",'
        f' "server": {{"issuer": "{SERVER.issuer}",'
        f' "authorization_endpoint": "{SERVER.authorization_endpoint}",'
        f' "token_endpoint": "{SERVER.token_endpoint}"}}}}'
    )
    try:
        store.put_oauth_record("notes", SERVER.issuer, "tokens", record.replace(f"{KEY} ", KEY))
        assert await UpstreamOAuth(store).access_token("notes") == KEY
        store.put_oauth_record("notes", SERVER.issuer, "tokens", record)
        with pytest.raises(SignInNeededError) as caught:
            await UpstreamOAuth(store).access_token("notes")
    finally:
        store.close()
    assert "unreadable" in caplog.text  # it got as far as the token
    assert KEY not in "".join(traceback.format_exception(caught.value)) + caplog.text
