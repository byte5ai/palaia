"""The hub's helper client (SPEC-701): frames in, plain errors out."""

from __future__ import annotations

import asyncio
import socket
from collections.abc import Iterator
from pathlib import Path

import pytest
from _hub_fakes import FAKE_SECRET, INSTALL_FRAMES, FakeHelper, short_socket_dir

from palaia_hub.aitools.client import (
    NO_HELPER_REASON,
    SOCKET_ENV,
    ExitFrame,
    HelperClient,
    HelperError,
    HelperProtocolError,
    HelperUnavailable,
    OutputFrame,
)

pytestmark = pytest.mark.anyio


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


async def test_no_socket_configured_is_no_helper_with_the_api_key_way_out() -> None:
    client = HelperClient.from_env({})
    assert client.unavailable_reason() == NO_HELPER_REASON
    assert "API key" in NO_HELPER_REASON and "Compose" in NO_HELPER_REASON
    with pytest.raises(HelperUnavailable, match="API key"):
        await client.detect()


async def test_a_socket_path_that_is_not_there_is_no_helper(tmp_path: Path) -> None:
    client = HelperClient.from_env({SOCKET_ENV: str(tmp_path / "missing.sock")})
    assert client.unavailable_reason() == NO_HELPER_REASON
    # A regular file where the socket should be is no helper either.
    plain = tmp_path / "plain"
    plain.write_text("")
    assert HelperClient(plain).unavailable_reason() == NO_HELPER_REASON


async def test_detect_validates_and_drops_unknown_fields(fake: FakeHelper) -> None:
    fake.ready_tool("codex")
    result = await HelperClient(fake.path).detect(refresh=True)

    no_routes = {"claude": None, "codex": None, "agy": None, "grok": None}
    assert fake.requests == [{"op": "detect", "refresh": True, "route": no_routes}]
    assert result.helper.mem_mb == 8192
    assert "unknown_future_field" not in result.helper.model_dump()
    codex = result.tool("codex")
    assert codex is not None and codex.signed_in and codex.confinement == "passed"


async def test_a_malformed_detect_result_is_a_protocol_error(fake: FakeHelper) -> None:
    fake.set_tool("claude", confinement="maybe")  # not a confinement state
    with pytest.raises(HelperProtocolError):
        await HelperClient(fake.path).detect()


async def test_an_error_frame_becomes_helper_error_with_its_code(fake: FakeHelper) -> None:
    fake.errors["run"] = ("not_confined", "claude did not pass its restriction check")
    with pytest.raises(HelperError) as caught:
        await HelperClient(fake.path).run(
            tool="claude",
            prompt="p",
            mcp_url="http://127.0.0.1:8420/mcp/curator",
            token="plt_abcdefgh.0123456789abcdef",
            timeout=60,
            max_turns=5,
        )
    assert caught.value.code == "not_confined"


async def test_run_sends_exactly_the_contract_fields(fake: FakeHelper) -> None:
    result = await HelperClient(fake.path).run(
        tool="codex",
        prompt="curate this",
        mcp_url="http://127.0.0.1:8420/mcp/curator",
        token="plt_abcdefgh.0123456789abcdef",
        timeout=120,
        max_turns=7,
    )
    assert fake.requests == [
        {
            "op": "run",
            "tool": "codex",
            "prompt": "curate this",
            "mcp_url": "http://127.0.0.1:8420/mcp/curator",
            "token": "plt_abcdefgh.0123456789abcdef",
            "timeout": 120,
            "max_turns": 7,
            "route": None,
        }
    ]
    assert result.exit_code == 0 and result.text == "nothing to do"


async def test_an_unknown_tool_never_reaches_the_helper(fake: FakeHelper) -> None:
    with pytest.raises(ValueError):
        await HelperClient(fake.path).login("bash", "sign_in", 80, 24)
    assert fake.requests == []


async def test_install_streams_raw_bytes_then_the_exit(fake: FakeHelper) -> None:
    frames = [frame async for frame in HelperClient(fake.path).install("grok")]

    assert [f.data for f in frames if isinstance(f, OutputFrame)] == list(INSTALL_FRAMES)
    assert frames[-1] == ExitFrame(code=0, timed_out=False)


async def test_login_is_a_duplex_stream(fake: FakeHelper) -> None:
    session = await HelperClient(fake.path).login("claude", "sign_in", 300, 40)
    seen = b""
    async with session:
        frames = session.frames()
        first = await anext(frames)
        assert isinstance(first, OutputFrame)
        seen += first.data
        await session.resize(120, 33)
        await session.send_input(b"FAKE-1234\r")
        async for frame in frames:
            if isinstance(frame, ExitFrame):
                assert frame.code == 0
                break
            seen += frame.data
    assert fake.requests[0] == {
        "op": "login",
        "tool": "claude",
        "action": "sign_in",
        "cols": 300,
        "rows": 40,
        "route": None,
    }
    assert bytes(fake.login_input) == b"FAKE-1234\r"
    assert fake.resizes == [(120, 33)]
    assert FAKE_SECRET.encode() in seen  # relayed, untouched


async def test_a_garbage_line_from_the_helper_is_a_protocol_error() -> None:
    directory = short_socket_dir()
    path = directory / "bad.sock"

    async def handle(reader: asyncio.StreamReader, writer: asyncio.StreamWriter) -> None:
        await reader.readline()
        writer.write(b"this is not json\n")
        await writer.drain()
        writer.close()

    server = await asyncio.start_unix_server(handle, path=str(path))
    try:
        with pytest.raises(HelperProtocolError):
            await HelperClient(path).detect()
    finally:
        server.close()
        await server.wait_closed()
        # Python 3.13 removes the socket file when the server closes, 3.12 leaves it.
        path.unlink(missing_ok=True)
        directory.rmdir()


async def test_a_socket_nobody_listens_on_is_unavailable_not_a_crash() -> None:
    directory = short_socket_dir()
    path = directory / "dead.sock"
    # A socket file nobody listens on: bound and closed without listen(). Plain sockets
    # leave the file behind on every Python (asyncio's server removes it on 3.13).
    dead = socket.socket(socket.AF_UNIX, socket.SOCK_STREAM)
    dead.bind(str(path))
    dead.close()
    try:
        assert path.exists()
        with pytest.raises(HelperUnavailable, match="not answering"):
            await HelperClient(path).detect()
    finally:
        if path.exists():
            path.unlink()
        directory.rmdir()
