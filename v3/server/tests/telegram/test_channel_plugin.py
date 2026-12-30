"""The palaia-channel plugin (issue #494), the real script, end to end.

``v3/clients/channel/palaia-channel.mjs`` runs as a Node subprocess and is
driven over stdio the way Claude Code drives a channel server: ``initialize``,
``notifications/initialized``, then tool calls, with the channel events read
off its stdout. On the other side is the hub's real Telegram tool server
over real streamable HTTP on a loopback port (uvicorn in a thread of this
process, so the test can hand the connector a Telegram update directly), a
real SPEC-402 directory, and a fake Bot API — ``conftest.py`` says why
Telegram itself is faked.

What this cannot show is Claude Code itself accepting the channel: custom
channels need ``--dangerously-load-development-channels``, which Claude
Code only honours in an interactive session after a confirmation prompt.
The wire contract checked here is the one the channels reference documents
(code.claude.com/docs/en/channels-reference) and the official Telegram
plugin implements.

Skipped, not failed, when ``node`` is not on PATH (CI's Python job has it).
"""

from __future__ import annotations

import asyncio
import json
import os
import queue
import re
import shutil
import socket
import subprocess
import sys
import threading
import time
from collections.abc import Coroutine, Iterator
from pathlib import Path
from typing import IO, Any

import pytest
import uvicorn
from fastmcp import FastMCP

from palaia_hub.directory.service import DirectoryService
from palaia_hub.directory.store import DirectoryStore
from palaia_hub.gateway.config import ProfileConfig
from palaia_hub.gateway.messenger_tools import build_messenger_server
from palaia_hub.gateway.semantic_routing import build_semantic_routing_server
from palaia_hub.gateway.telegram_tools import build_telegram_gateway, build_telegram_server
from palaia_hub.messenger.service import MessengerService
from palaia_hub.messenger.store import MessengerStore
from palaia_hub.telegram.channels import CHANNEL_CAPABILITY_PREFIX
from palaia_hub.telegram.models import MAX_MESSAGE_CHARS, TelegramSettings
from palaia_hub.telegram.service import TelegramService

from .conftest import FakeBotApi, FakeSecrets, message_update

_NODE = shutil.which("node")
pytestmark = pytest.mark.skipif(_NODE is None, reason="node is not on PATH")

_PLUGIN = Path(__file__).resolve().parents[3] / "clients" / "channel" / "palaia-channel.mjs"
_TIMEOUT = 20.0

#: Claude Code starts a channel server itself; the plugin reads the flag that
#: made it one from the command line of the process that started it. This
#: stand-in for Claude Code is a Python process carrying that flag.
_LAUNCHER = "import subprocess, sys; sys.exit(subprocess.call(sys.argv[1:3]))"
_CHANNEL_FLAG = ["--dangerously-load-development-channels", "plugin:palaia-channel@palaia"]


def _command(*, as_channel: bool = True) -> list[str]:
    assert _NODE is not None
    if not as_channel:
        return [sys.executable, "-c", _LAUNCHER, _NODE, str(_PLUGIN)]
    return [sys.executable, "-c", _LAUNCHER, _NODE, str(_PLUGIN), *_CHANNEL_FLAG]


_SETTINGS: dict[str, Any] = {
    "bots": [{"key": "personal", "token_secret": "telegram_personal"}],
    "routes": [
        {
            "bot": "personal",
            "chat": "4242",
            "destination": {"kind": "session", "session": "laptop", "profile": "default"},
        }
    ],
    "grants": [{"profile": "default", "bots": ["personal"], "chats": ["4242"]}],
}


def _free_port() -> int:
    with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as sock:
        sock.bind(("127.0.0.1", 0))
        return int(sock.getsockname()[1])


class _Hub:
    """The Telegram tool server on a real socket, in a thread with its own
    event loop — the loop the connector's state lives in."""

    def __init__(
        self,
        service: TelegramService,
        *,
        semantic_routing: bool = False,
        messenger: MessengerService | None = None,
    ) -> None:
        self.service = service
        self.port = _free_port()
        if messenger is not None:
            # A profile with the messenger on (issue #1084): its tools next to
            # the Telegram ones, as the gateway mounts both.
            both = FastMCP(name="profile")
            both.mount(build_telegram_server(service, profile="default", messenger=True))
            both.mount(build_messenger_server(messenger))
            app = both.http_app(path="/")
        elif semantic_routing:
            # A profile with semantic tool routing offers find_tool and
            # invoke_tool only (SPEC-305), wrapped around the real tools.
            router = build_semantic_routing_server(
                ProfileConfig(path="default"), build_telegram_server(service, profile="default")
            )
            app = router.http_app(path="/")
        else:
            app = build_telegram_gateway(service, profile="default").app
        self._server = uvicorn.Server(
            uvicorn.Config(app, host="127.0.0.1", port=self.port, log_level="warning")
        )
        self.loop = asyncio.new_event_loop()
        self._thread = threading.Thread(target=self._serve, daemon=True)

    def _serve(self) -> None:
        asyncio.set_event_loop(self.loop)
        try:
            self.loop.run_until_complete(self._server.serve())
        finally:
            # Streams the server left open (an SSE watcher per request)
            # end with the loop, not as "Task was destroyed" noise.
            pending = asyncio.all_tasks(self.loop)
            for task in pending:
                task.cancel()
            self.loop.run_until_complete(asyncio.gather(*pending, return_exceptions=True))
            self.loop.close()

    def __enter__(self) -> _Hub:
        self._thread.start()
        deadline = time.monotonic() + _TIMEOUT
        while not self._server.started:
            assert time.monotonic() < deadline, "the hub did not start"
            time.sleep(0.05)
        return self

    def __exit__(self, *exc: object) -> None:
        self._server.should_exit = True
        self._thread.join(timeout=10)

    @property
    def url(self) -> str:
        return f"http://127.0.0.1:{self.port}/"

    def run(self, coro: Coroutine[Any, Any, Any]) -> Any:
        return asyncio.run_coroutine_threadsafe(coro, self.loop).result(_TIMEOUT)


class _Plugin:
    """The plugin as Claude Code runs it: JSON-RPC lines on stdin/stdout."""

    def __init__(self, hub_url: str, home: Path, *, as_channel: bool = True) -> None:
        env = dict(os.environ)
        env.update(
            {
                "HOME": str(home),
                "PALAIA_HUB_URL": hub_url,
                "PALAIA_TOKEN": "plt_test",
                "PALAIA_CHANNEL": "laptop",
                "PALAIA_LOG_LEVEL": "debug",
            }
        )
        self.stderr_path = home / "plugin.log"
        self._stderr: IO[bytes] = self.stderr_path.open("wb")
        assert _NODE is not None
        self.process = subprocess.Popen(  # noqa: S603 - fixed argv, no shell
            _command(as_channel=as_channel),
            stdin=subprocess.PIPE,
            stdout=subprocess.PIPE,
            stderr=self._stderr,
            env=env,
        )
        self._lines: queue.Queue[dict[str, Any]] = queue.Queue()
        threading.Thread(target=self._read, daemon=True).start()
        self._next = 0

    def _read(self) -> None:
        assert self.process.stdout is not None
        for raw in self.process.stdout:
            self._lines.put(json.loads(raw))

    def send(self, message: dict[str, Any]) -> None:
        assert self.process.stdin is not None
        self.process.stdin.write((json.dumps(message) + "\n").encode())
        self.process.stdin.flush()

    def next_where(self, predicate: Any) -> dict[str, Any]:
        deadline = time.monotonic() + _TIMEOUT
        while True:
            left = deadline - time.monotonic()
            assert left > 0, f"no matching message; plugin log:\n{self.log()}"
            try:
                message = self._lines.get(timeout=left)
            except queue.Empty:
                continue
            if predicate(message):
                return message

    def request(self, method: str, params: dict[str, Any]) -> dict[str, Any]:
        self._next += 1
        ident = self._next
        self.send({"jsonrpc": "2.0", "id": ident, "method": method, "params": params})
        return self.next_where(lambda m: m.get("id") == ident)

    def log(self) -> str:
        self._stderr.flush()
        return self.stderr_path.read_text(errors="replace")

    def close(self) -> int:
        if self.process.stdin is not None and not self.process.stdin.closed:
            self.process.stdin.close()
        try:
            return self.process.wait(timeout=_TIMEOUT)
        finally:
            self._stderr.close()


@pytest.fixture
def directory() -> DirectoryService:
    return DirectoryService(DirectoryStore(":memory:"))


@pytest.fixture
def fake_api() -> FakeBotApi:
    return FakeBotApi()


#: Issue #1083: Ada (user 7) is named on the rule for her chat; the group
#: 5555 reaches the same channel through a rule open to everyone.
_RELAY_SETTINGS: dict[str, Any] = {
    **_SETTINGS,
    "routes": [
        {**_SETTINGS["routes"][0], "senders": [7]},
        {**_SETTINGS["routes"][0], "chat": "5555"},
    ],
    "grants": [{"profile": "default", "bots": ["personal"], "chats": ["4242", "5555"]}],
}


def _service(
    directory: DirectoryService,
    fake_api: FakeBotApi,
    settings: dict[str, Any] = _SETTINGS,
    messenger: MessengerService | None = None,
) -> TelegramService:
    return TelegramService(
        TelegramSettings.model_validate(settings),
        fake_api,
        FakeSecrets({"telegram_personal": "1:AAH-test"}),
        directory=directory,
        inbox=messenger,
    )


@pytest.fixture
def hub(directory: DirectoryService, fake_api: FakeBotApi) -> Iterator[_Hub]:
    with _Hub(_service(directory, fake_api)) as running:
        yield running


@pytest.fixture
def relay_hub(directory: DirectoryService, fake_api: FakeBotApi) -> Iterator[_Hub]:
    with _Hub(_service(directory, fake_api, _RELAY_SETTINGS)) as running:
        yield running


@pytest.fixture
def messenger_store() -> MessengerStore:
    return MessengerStore(":memory:")


@pytest.fixture
def messenger(messenger_store: MessengerStore, directory: DirectoryService) -> MessengerService:
    return MessengerService(messenger_store, directory)


@pytest.fixture
def messenger_hub(
    directory: DirectoryService, fake_api: FakeBotApi, messenger: MessengerService
) -> Iterator[_Hub]:
    service = _service(directory, fake_api, messenger=messenger)
    with _Hub(service, messenger=messenger) as running:
        yield running


@pytest.fixture
def routed_hub(directory: DirectoryService, fake_api: FakeBotApi) -> Iterator[_Hub]:
    with _Hub(_service(directory, fake_api), semantic_routing=True) as running:
        yield running


@pytest.fixture
def plugin(hub: _Hub, tmp_path: Path) -> Iterator[_Plugin]:
    started = _Plugin(hub.url, tmp_path)
    try:
        yield started
    finally:
        _stop(started.process)


def _stop(process: subprocess.Popen[bytes]) -> None:
    """End the stand-in and the plugin under it: closing stdin is what makes
    the plugin exit, as when Claude Code quits."""
    if process.stdin is not None and not process.stdin.closed:
        process.stdin.close()
    try:
        process.wait(timeout=10)
    except subprocess.TimeoutExpired:
        process.kill()
        process.wait(timeout=5)


def _listening(hub: _Hub) -> list[Any]:
    async def read() -> list[Any]:
        channels = hub.service.channels
        assert channels is not None
        return [s for s in channels.sessions() if s.listening]

    deadline = time.monotonic() + _TIMEOUT
    while True:
        rows: list[Any] = hub.run(read())
        if rows:
            return rows
        assert time.monotonic() < deadline, "the plugin never started listening"
        time.sleep(0.1)


def test_a_routed_telegram_message_reaches_the_session_and_the_answer_goes_back(
    hub: _Hub, plugin: _Plugin, directory: DirectoryService, fake_api: FakeBotApi
) -> None:
    # 1. The handshake declares a channel, on a revision that can carry one.
    hello = plugin.request(
        "initialize",
        {"protocolVersion": "2025-11-25", "capabilities": {}, "clientInfo": {"name": "t"}},
    )["result"]
    assert hello["capabilities"]["experimental"] == {"claude/channel": {}}
    assert "claude/channel/permission" not in hello["capabilities"]["experimental"]
    assert hello["capabilities"]["tools"] == {}
    assert hello["protocolVersion"] == "2025-11-25"
    assert "reply tool" in hello["instructions"]
    newest = plugin.request(
        "initialize",
        {"protocolVersion": "2026-07-28", "capabilities": {}, "clientInfo": {"name": "t"}},
    )["result"]
    assert newest["protocolVersion"] != "2026-07-28"

    # 2. Once initialized it opens the channel: a listening session on the
    #    hub, registered in the SPEC-402 directory.
    plugin.send({"jsonrpc": "2.0", "method": "notifications/initialized"})
    [session] = _listening(hub)
    assert session.name == "laptop"
    registered = hub.run(directory.list(capability=f"{CHANNEL_CAPABILITY_PREFIX}laptop"))
    assert [s.handle for s in registered.sessions] == [session.handle]

    # 3. A message the route sends to "laptop" arrives as a channel event.
    update = message_update(
        1, chat_id=4242, text="is the build green?", message_id=7, chat_type="private"
    )
    outcome = hub.run(hub.service.handle_update("personal", update))
    assert outcome.delivered, outcome.detail
    event = plugin.next_where(lambda m: m.get("method") == "notifications/claude/channel")
    assert event["params"]["content"] == "is the build green?"
    meta = event["params"]["meta"]
    assert (meta["bot"], meta["chat_id"], meta["message_id"], meta["user"]) == (
        "personal",
        "4242",
        "7",
        "ada",
    )
    assert all(key.replace("_", "").isalnum() for key in meta), meta

    # 4. Claude answers with `reply`; a long answer goes out in parts, the
    #    first threaded under the question, all through the hub's grant.
    tools = plugin.request("tools/list", {})["result"]["tools"]
    assert {tool["name"] for tool in tools} == {
        "reply",
        "edit_message",
        "take_over_channel",
        "answer_message",
        "acknowledge_message",
    }
    answer = "y" * (MAX_MESSAGE_CHARS + 10)
    replied = plugin.request(
        "tools/call",
        {
            "name": "reply",
            "arguments": {"bot": "personal", "chat_id": "4242", "text": answer, "reply_to": "7"},
        },
    )["result"]
    assert not replied.get("isError"), replied
    assert [(s["chat_id"], s["reply_to_message_id"]) for s in fake_api.sent] == [
        ("4242", 7),
        ("4242", None),
    ]
    assert "".join(s["text"] for s in fake_api.sent) == answer

    # 5. A chat the profile may not send to is refused by the hub, by name.
    refused = plugin.request(
        "tools/call",
        {"name": "reply", "arguments": {"bot": "personal", "chat_id": "999", "text": "hi"}},
    )["result"]
    assert refused["isError"] is True
    assert "may not send" in refused["content"][0]["text"]
    assert len(fake_api.sent) == 2

    # 6. Claude Code closing stdin closes the channel and the session.
    assert plugin.close() == 0
    left = hub.run(directory.list(capability=f"{CHANNEL_CAPABILITY_PREFIX}laptop"))
    assert left.sessions == []


def test_without_a_hub_address_it_says_what_to_set(tmp_path: Path) -> None:
    assert _NODE is not None
    env = {k: v for k, v in os.environ.items() if not k.startswith("PALAIA_")}
    env["HOME"] = str(tmp_path)
    result = subprocess.run(  # noqa: S603 - fixed argv, no shell
        [_NODE, str(_PLUGIN)],
        input=b"",
        capture_output=True,
        env=env,
        timeout=_TIMEOUT,
        check=False,
    )
    assert result.returncode == 1
    assert b"PALAIA_HUB_URL is not set" in result.stderr
    assert result.stdout == b""


def test_the_settings_file_is_read_when_the_environment_has_none(hub: _Hub, tmp_path: Path) -> None:
    """The official channels keep their settings in ~/.claude/channels/<name>/.env;
    this one reads the same place, so nothing has to go into a shell profile."""
    settings = tmp_path / ".claude" / "channels" / "palaia" / ".env"
    settings.parent.mkdir(parents=True)
    settings.write_text(
        f"# palaia\nPALAIA_HUB_URL={hub.url}\nPALAIA_TOKEN=plt_test\nPALAIA_CHANNEL=laptop\n"
    )
    env = {k: v for k, v in os.environ.items() if not k.startswith("PALAIA_")}
    env["HOME"] = str(tmp_path)
    assert _NODE is not None
    process = subprocess.Popen(  # noqa: S603 - fixed argv, no shell
        _command(),
        stdin=subprocess.PIPE,
        stdout=subprocess.PIPE,
        stderr=subprocess.PIPE,
        env=env,
    )
    try:
        assert process.stdin is not None
        process.stdin.write(b'{"jsonrpc":"2.0","method":"notifications/initialized"}\n')
        process.stdin.flush()
        [session] = _listening(hub)
        assert session.name == "laptop"
    finally:
        _stop(process)


def test_a_session_not_started_as_a_channel_does_not_listen(hub: _Hub, tmp_path: Path) -> None:
    """Review of #1078: an installed plugin also starts as a plain MCP server
    in sessions without the channel flag. Opening the channel there took the
    name from the session that listens, and fetched messages Claude Code
    then dropped."""
    plain = _Plugin(hub.url, tmp_path, as_channel=False)
    try:
        plain.request(
            "initialize",
            {"protocolVersion": "2025-11-25", "capabilities": {}, "clientInfo": {"name": "t"}},
        )
        plain.send({"jsonrpc": "2.0", "method": "notifications/initialized"})
        tools = plain.request("tools/list", {})["result"]["tools"]
        assert {tool["name"] for tool in tools} == {
            "reply",
            "edit_message",
            "take_over_channel",
            "answer_message",
            "acknowledge_message",
        }
        deadline = time.monotonic() + 3
        while "does not listen" not in plain.log():
            assert time.monotonic() < deadline, plain.log()
            time.sleep(0.1)
        channels = hub.service.channels
        assert channels is not None
        assert channels.sessions() == []
    finally:
        _stop(plain.process)


def _config(env: dict[str, str]) -> Any:
    """What the plugin's readChannelConfig makes of ``env``, or its error."""
    assert _NODE is not None
    script = (
        "import(process.argv[1]).then((m) => {"
        "  try { console.log(JSON.stringify(m.readChannelConfig(process.env))); }"
        "  catch (e) { console.log(JSON.stringify({ error: e.message })); }"
        "});"
    )
    result = subprocess.run(  # noqa: S603 - fixed argv, no shell
        [_NODE, "-e", script, _PLUGIN.as_uri()],
        capture_output=True,
        env=env,
        timeout=_TIMEOUT,
        check=True,
    )
    return json.loads(result.stdout)


def test_a_hub_address_from_the_environment_never_takes_the_files_key(tmp_path: Path) -> None:
    """Review of #1078: with hub A's address and key in the settings file and
    only hub B's address in the environment, B was sent A's key."""
    settings = tmp_path / "palaia.env"
    settings.write_text(
        "PALAIA_HUB_URL=https://hub-a.example/mcp/default/\nPALAIA_TOKEN=plt_for_a\n"
        "PALAIA_CHANNEL=laptop\n"
    )
    base = {k: v for k, v in os.environ.items() if not k.startswith("PALAIA_")}
    base["PALAIA_CHANNEL_ENV_FILE"] = str(settings)

    from_file = _config(base)
    assert (from_file["hubUrl"], from_file["token"]) == (
        "https://hub-a.example/mcp/default/",
        "plt_for_a",
    )

    to_b = _config({**base, "PALAIA_HUB_URL": "https://hub-b.example/mcp/default/"})
    assert to_b["hubUrl"] == "https://hub-b.example/mcp/default/"
    assert to_b["token"] is None
    assert to_b["channel"] == "laptop"

    stray = _config({**base, "PALAIA_TOKEN": "plt_other"})
    assert "PALAIA_TOKEN is set in the environment, but PALAIA_HUB_URL is not" in stray["error"]


def _initialize(plugin: _Plugin) -> None:
    plugin.request(
        "initialize",
        {"protocolVersion": "2025-11-25", "capabilities": {}, "clientInfo": {"name": "t"}},
    )
    plugin.send({"jsonrpc": "2.0", "method": "notifications/initialized"})


def test_a_profile_with_semantic_tool_routing_still_listens_and_replies(
    routed_hub: _Hub, tmp_path: Path, fake_api: FakeBotApi
) -> None:
    """Issue #1094: a profile with semantic tool routing offers only find_tool
    and invoke_tool, and the plugin kept calling telegram_channel_open by
    name, retrying a connection that could never succeed."""
    plugin = _Plugin(routed_hub.url, tmp_path)
    try:
        _initialize(plugin)
        [session] = _listening(routed_hub)
        assert session.name == "laptop"
        update = message_update(1, chat_id=4242, text="ping", message_id=7, chat_type="private")
        outcome = routed_hub.run(routed_hub.service.handle_update("personal", update))
        assert outcome.delivered, outcome.detail
        event = plugin.next_where(lambda m: m.get("method") == "notifications/claude/channel")
        assert event["params"]["content"] == "ping"
        replied = plugin.request(
            "tools/call",
            {"name": "reply", "arguments": {"bot": "personal", "chat_id": "4242", "text": "pong"}},
        )["result"]
        assert not replied.get("isError"), replied
        assert [s["text"] for s in fake_api.sent] == ["pong"]
    finally:
        _stop(plugin.process)


def test_a_second_session_waits_and_takes_over_only_when_asked(hub: _Hub, tmp_path: Path) -> None:
    """Issue #1094: a session whose Claude Code did not register the plugin
    as a channel cannot tell, so a second session on the same name must not
    displace the one that listens; it waits, and takes over on request."""
    (tmp_path / "a").mkdir()
    (tmp_path / "b").mkdir()
    first = _Plugin(hub.url, tmp_path / "a")
    second = _Plugin(hub.url, tmp_path / "b")
    try:
        _initialize(first)
        [holder] = _listening(hub)
        _initialize(second)
        status = second.next_where(lambda m: m.get("method") == "notifications/claude/channel")
        assert status["params"]["meta"] == {"kind": "status", "channel": "laptop"}
        assert "take_over_channel" in status["params"]["content"]
        channels = hub.service.channels
        assert channels is not None
        assert [row.handle for row in channels.sessions()] == [holder.handle]

        update = message_update(1, chat_id=4242, text="first", message_id=7, chat_type="private")
        assert hub.run(hub.service.handle_update("personal", update)).delivered
        event = first.next_where(lambda m: m.get("method") == "notifications/claude/channel")
        assert event["params"]["content"] == "first"

        taken = second.request("tools/call", {"name": "take_over_channel", "arguments": {}})
        assert not taken["result"].get("isError"), taken
        deadline = time.monotonic() + _TIMEOUT
        while [row.handle for row in channels.sessions() if row.listening] in ([holder.handle], []):
            assert time.monotonic() < deadline, second.log()
            time.sleep(0.1)
        update = message_update(2, chat_id=4242, text="second", message_id=8, chat_type="private")
        outcome = hub.run(hub.service.handle_update("personal", update))
        assert outcome.delivered and holder.handle not in outcome.detail, outcome.detail
        event = second.next_where(
            lambda m: (
                m.get("method") == "notifications/claude/channel"
                and m["params"]["meta"].get("kind") != "status"
            )
        )
        assert event["params"]["content"] == "second"
    finally:
        _stop(first.process)
        _stop(second.process)


def test_a_long_reply_is_never_split_inside_a_character() -> None:
    """Issue #1094: a hard cut at the length limit could fall between the two
    UTF-16 halves of an emoji, sending a broken character in each part."""
    assert _NODE is not None
    script = (
        "import(process.argv[1]).then((m) => {"
        "  const text = 'a'.repeat(4095) + '\\u{1F99C}' + 'b'.repeat(10);"
        "  const parts = m.chunkText(text);"
        "  const whole = parts.every((p) => p.length <= 4096 && p.isWellFormed());"
        "  const joined = parts.join('') === text;"
        "  console.log(JSON.stringify({ whole, joined, n: parts.length }));"
        "});"
    )
    result = subprocess.run(  # noqa: S603 - fixed argv, no shell
        [_NODE, "-e", script, _PLUGIN.as_uri()],
        capture_output=True,
        timeout=_TIMEOUT,
        check=True,
    )
    assert json.loads(result.stdout) == {"whole": True, "joined": True, "n": 2}


def test_a_pushed_envelope_is_acknowledged_only_when_claude_acts_on_it() -> None:
    """Issue #1125: Claude Code does not confirm a channel event, and drops it
    silently where it did not register the plugin as a channel, so pushing
    an envelope acknowledges nothing. The plugin pushes it once, names it to
    the hub as pushed (so it is not handed over on every wait), and
    acknowledges it through messenger_ack only on acknowledge_message — in
    the inbox of the session it reached, and once more when that failed."""
    assert _NODE is not None
    script = (
        "import(process.argv[1]).then(async (m) => {"
        "  const item = { envelope: { id: 'e1', from: 'peer', type: 'inform',"
        "    subject: 's', body: 'b', urgency: 'normal', created_at: 1 }, thread: 'e1' };"
        "  const calls = [];"
        "  const answers = ["
        "    () => ({ structuredContent: { messages: [], envelopes: [item] } }),"
        "    () => { throw new Error('connection reset'); },"
        "    () => ({ structuredContent: { messages: [],"
        "      envelopes: [{ ...item, redelivered: true }] } }),"
        "  ];"
        "  let waits = 0; let ackFails = 1;"
        "  const pushed = [];"
        "  let channel;"
        "  const hub = { callTool: async (name, args) => {"
        "    calls.push([name, args]);"
        "    if (name === 'telegram_channel_open')"
        "      return { structuredContent: { handle: 'h', session_secret: 's' } };"
        "    if (name === 'messenger_ack') {"
        "      if (ackFails-- > 0) return { isError: true,"
        "        content: [{ type: 'text', text: 'try later' }] };"
        "      return { structuredContent: { id: args.envelope_id, acked: true } };"
        "    }"
        "    if (++waits === answers.length) channel.stopped = true;"
        "    return answers[waits - 1]();"
        "  } };"
        "  channel = new m.Channel(hub, { name: 'laptop', emit: (x) => pushed.push(x) });"
        "  await channel.run();"
        "  const waited = calls.filter(([n]) => n === 'telegram_channel_wait')"
        "    .map(([, a]) => ({ pushed: a.pushed || [], acks: a.acks }));"
        "  const before = calls.filter(([n]) => n === 'messenger_ack').length;"
        "  channel.handle = 'h2'; channel.secret = 's2';"
        "  const failed = await m.callTool(hub, 'acknowledge_message',"
        "    { envelope_id: 'e1' }, channel);"
        "  const done = await m.callTool(hub, 'acknowledge_message',"
        "    { envelope_id: 'e1' }, channel);"
        "  channel.handle = 'h';"
        "  console.log(JSON.stringify({ waited, pushed: pushed.length, before,"
        "    failed: !!failed.isError, done: !!done.isError,"
        "    acks: calls.filter(([n]) => n === 'messenger_ack').map(([, a]) => a),"
        "    left: channel.pushedIds() }));"
        "});"
    )
    result = subprocess.run(  # noqa: S603 - fixed argv, no shell
        [_NODE, "-e", script, _PLUGIN.as_uri()],
        capture_output=True,
        timeout=_TIMEOUT,
        check=True,
    )
    out = json.loads(result.stdout)
    # Pushed once; named as pushed on every later wait; never acked by one.
    assert out["waited"] == [{"pushed": []}, {"pushed": ["e1"]}, {"pushed": ["e1"]}]
    assert out["pushed"] == 1
    assert out["before"] == 0
    # Acknowledged on Claude's word, from the session it reached, retried
    # after a refusal; then no longer named as pushed.
    assert (out["failed"], out["done"]) == (True, False)
    assert out["acks"] == [{"handle": "h", "session_secret": "s", "envelope_id": "e1"}] * 2
    assert out["left"] == []


def test_an_unacknowledged_envelope_is_never_forgotten_nor_pushed_twice() -> None:
    """Issue #1168: with more envelopes open than the plugin remembers, it
    forgot the oldest one although Claude had not acknowledged it; the hub
    then handed it over again and the plugin pushed it a second time, and
    answer_message no longer knew whom to answer. Only acknowledged ones
    make room, and a wait never names more than the hub accepts."""
    assert _NODE is not None
    script = (
        "import(process.argv[1]).then(async (m) => {"
        "  const n = m.REMEMBERED_ENVELOPES + 1;"
        "  const item = (i) => ({ envelope: { id: `e${i}`, from: 'peer', type: 'inform',"
        "    subject: `s${i}`, body: 'b', created_at: i }, thread: `e${i}` });"
        "  const calls = [];"
        "  const hub = { callTool: async (name, args) => {"
        "    calls.push([name, args]);"
        "    return { structuredContent: { envelopes: [{ id: 'r1' }] } }; } };"
        "  let pushed = 0;"
        "  const channel = new m.Channel(hub, { name: 'laptop', emit: () => { pushed++; } });"
        "  channel.handle = 'h'; channel.secret = 's';"
        "  for (let i = 0; i < n; i++) channel._deliverEnvelope(item(i));"
        "  channel._deliverEnvelope(item(0));"
        "  const named = channel.pushedIds();"
        "  const remembered = channel.envelopes.size;"
        "  const answered = await m.callTool(hub, 'answer_message',"
        "    { envelope_id: 'e0', text: 'ok' }, channel);"
        "  for (let i = 1; i <= 3; i++) await channel.acknowledge(`e${i}`);"
        "  console.log(JSON.stringify({ pushed, remembered,"
        "    named: named.length, first: named[0], answered: !answered.isError,"
        "    after: channel.envelopes.size, keeps: channel.envelopes.has('e4'),"
        "    limit: m.REMEMBERED_ENVELOPES }));"
        "});"
    )
    result = subprocess.run(  # noqa: S603 - fixed argv, no shell
        [_NODE, "-e", script, _PLUGIN.as_uri()],
        capture_output=True,
        timeout=_TIMEOUT,
        check=True,
    )
    out = json.loads(result.stdout)
    limit = out["limit"]
    # Every open one kept; the oldest, handed over again, not pushed again.
    assert out["pushed"] == limit + 1
    assert out["remembered"] == limit + 1
    # A wait names no more than the hub accepts.
    assert (out["named"], out["first"]) == (limit, "e0")
    assert out["answered"] is True
    # Acknowledged ones make room; open ones stay.
    assert out["after"] == limit
    assert out["keeps"] is True


def test_an_answer_goes_out_from_the_session_the_envelope_reached() -> None:
    """Issue #1084: only an envelope's recipient may answer it, so after the
    plugin reopened its channel under a new handle, answer_message still
    sends from the handle the envelope was addressed to."""
    assert _NODE is not None
    script = (
        "import(process.argv[1]).then(async (m) => {"
        "  const calls = [];"
        "  const hub = { callTool: async (name, args) => {"
        "    calls.push([name, args]);"
        "    return { structuredContent: { envelopes: [{ id: 'e9' }] } }; } };"
        "  const channel = new m.Channel(hub, { name: 'laptop', emit: () => {} });"
        "  channel.handle = 'old'; channel.secret = 'old-secret';"
        "  channel._deliverEnvelope({ envelope: { id: 'e1', from: 'peer', type: 'question',"
        "    subject: 'status', body: 'green?', created_at: 1 }, thread: 'e1' });"
        "  channel.handle = 'new'; channel.secret = 'new-secret';"
        "  const result = await m.callTool(hub, 'answer_message',"
        "    { envelope_id: 'e1', text: 'yes' }, channel);"
        "  console.log(JSON.stringify({ calls, text: result.content[0].text }));"
        "});"
    )
    result = subprocess.run(  # noqa: S603 - fixed argv, no shell
        [_NODE, "-e", script, _PLUGIN.as_uri()],
        capture_output=True,
        timeout=_TIMEOUT,
        check=True,
    )
    out = json.loads(result.stdout)
    [[name, args], [ack, ack_args]] = out["calls"]
    assert name == "messenger_send"
    assert (args["handle"], args["session_secret"], args["to"], args["reply_to"]) == (
        "old",
        "old-secret",
        "peer",
        "e1",
    )
    assert args["subject"] == "Re: status"
    # Answered, so handled (issue #1125) — in the inbox it reached.
    assert (ack, ack_args) == (
        "messenger_ack",
        {"handle": "old", "session_secret": "old-secret", "envelope_id": "e1"},
    )
    assert out["text"] == "sent (envelope e9) to peer"


def test_closing_the_session_acknowledges_nothing() -> None:
    """Issue #1125: an envelope pushed but never acted on stays delivered when
    Claude Code closes the plugin — its sender must not see it handled."""
    assert _NODE is not None
    script = (
        "import(process.argv[1]).then(async (m) => {"
        "  const calls = [];"
        "  const hub = { callTool: async (name, args) => {"
        "    calls.push([name, args]); return {}; } };"
        "  const channel = new m.Channel(hub, { name: 'laptop', emit: () => {} });"
        "  channel.handle = 'h'; channel.secret = 's';"
        "  channel._deliverEnvelope({ envelope: { id: 'e2', from: 'peer', type: 'inform',"
        "    subject: 's', body: 'b', created_at: 1 }, thread: 'e2' });"
        "  await channel.close();"
        "  console.log(JSON.stringify(calls));"
        "});"
    )
    result = subprocess.run(  # noqa: S603 - fixed argv, no shell
        [_NODE, "-e", script, _PLUGIN.as_uri()],
        capture_output=True,
        timeout=_TIMEOUT,
        check=True,
    )
    assert json.loads(result.stdout) == [
        ["telegram_channel_close", {"handle": "h", "session_secret": "s"}]
    ]


def test_tool_approvals_are_relayed_to_the_named_senders_only(
    relay_hub: _Hub, tmp_path: Path, fake_api: FakeBotApi
) -> None:
    """Issue #1083: a rule that names its senders lets the session relay
    Claude Code's tool approvals: the prompt goes to the chat a named sender
    wrote from, their "yes <id>" becomes the verdict, and the same answer
    from anyone else is ignored."""
    (tmp_path / "plain").mkdir()
    plain = _Plugin(relay_hub.url, tmp_path / "plain", as_channel=False)
    try:
        hello = plain.request(
            "initialize",
            {"protocolVersion": "2025-11-25", "capabilities": {}, "clientInfo": {"name": "t"}},
        )["result"]
        # Not started as a channel: no relay, whatever the rules say.
        assert "claude/channel/permission" not in hello["capabilities"]["experimental"]
    finally:
        _stop(plain.process)

    plugin = _Plugin(relay_hub.url, tmp_path)
    try:
        hello = plugin.request(
            "initialize",
            {"protocolVersion": "2025-11-25", "capabilities": {}, "clientInfo": {"name": "t"}},
        )["result"]
        assert hello["capabilities"]["experimental"] == {
            "claude/channel": {},
            "claude/channel/permission": {},
        }
        plugin.send({"jsonrpc": "2.0", "method": "notifications/initialized"})
        _listening(relay_hub)

        def deliver(
            update_id: int, chat: int, text: str, sender: Any = None, message_id: int = 1
        ) -> None:
            update = message_update(
                update_id,
                chat_id=chat,
                text=text,
                chat_type="private",
                sender=sender,
                message_id=message_id,
            )
            outcome = relay_hub.run(relay_hub.service.handle_update("personal", update))
            assert outcome.delivered, outcome.detail

        deliver(1, 4242, "please deploy")
        event = plugin.next_where(lambda m: m.get("method") == "notifications/claude/channel")
        assert event["params"]["content"] == "please deploy"

        plugin.send(
            {
                "jsonrpc": "2.0",
                "method": "notifications/claude/channel/permission_request",
                "params": {
                    "request_id": "abcde",
                    "tool_name": "Bash",
                    "description": "Deploy the site",
                    "input_preview": '{"command": "make deploy"}',
                },
            }
        )
        deadline = time.monotonic() + _TIMEOUT
        while not fake_api.sent:
            assert time.monotonic() < deadline, plugin.log()
            time.sleep(0.05)
        [prompt] = fake_api.sent
        assert prompt["chat_id"] == "4242"
        assert "Bash" in prompt["text"] and "make deploy" in prompt["text"]
        # The code to answer with is the plugin's own for this prompt
        # (issue #1191); the verdict carries Claude Code's request id.
        code = _answer_code(prompt["text"])

        # Eve writes in the open group: her answer is no verdict and no
        # message for Claude either.
        # Ada answers after the prompt reached her chat.
        after = prompt["message_id"] + 1
        deliver(2, 5555, f"yes {code}", sender={"id": 99, "first_name": "Eve"}, message_id=after)
        deliver(3, 4242, f"YES {code}", message_id=after)
        seen: list[dict[str, Any]] = []
        verdict = plugin.next_where(
            lambda m: seen.append(m) or m.get("method") == "notifications/claude/channel/permission"
        )
        assert verdict["params"] == {"request_id": "abcde", "behavior": "allow"}
        assert [m for m in seen if m.get("method") == "notifications/claude/channel"] == []
        assert len([m for m in seen if "permission" in str(m.get("method"))]) == 1
        assert "ignored an answer" in plugin.log()
    finally:
        _stop(plugin.process)


def _answer_code(text: str) -> str:
    """The code a relayed prompt asks to answer with."""
    match = re.search(r'Reply "yes ([a-km-z]{5})" to allow it or "no \1" to deny it', text)
    assert match, text
    return match.group(1)


def _relay_plugin(hub: _Hub, home: Path) -> _Plugin:
    """A plugin started as a channel on the relay hub, listening, with the
    permission relay declared."""
    plugin = _Plugin(hub.url, home)
    hello = plugin.request(
        "initialize",
        {"protocolVersion": "2025-11-25", "capabilities": {}, "clientInfo": {"name": "t"}},
    )["result"]
    assert "claude/channel/permission" in hello["capabilities"]["experimental"]
    plugin.send({"jsonrpc": "2.0", "method": "notifications/initialized"})
    return plugin


def _write(hub: _Hub, update_id: int, text: str, *, message_id: int, chat: int = 4242) -> None:
    """Ada (user 7, named on the rule for 4242) writes ``text``."""
    update = message_update(
        update_id, chat_id=chat, text=text, chat_type="private", message_id=message_id
    )
    outcome = hub.run(hub.service.handle_update("personal", update))
    assert outcome.delivered, outcome.detail


def _ask(plugin: _Plugin, request_id: str) -> None:
    plugin.send(
        {
            "jsonrpc": "2.0",
            "method": "notifications/claude/channel/permission_request",
            "params": {
                "request_id": request_id,
                "tool_name": "Bash",
                "description": "Deploy the site",
                "input_preview": '{"command": "make deploy"}',
            },
        }
    )


def _until_text(plugin: _Plugin, text: str) -> list[dict[str, Any]]:
    """Everything the plugin emits up to the chat event carrying ``text``."""
    seen: list[dict[str, Any]] = []
    plugin.next_where(
        lambda m: (
            seen.append(m) is None
            and m.get("method") == "notifications/claude/channel"
            and m["params"]["content"] == text
        )
    )
    return seen


def _verdicts(seen: list[dict[str, Any]]) -> list[dict[str, Any]]:
    return [
        m["params"] for m in seen if m.get("method") == "notifications/claude/channel/permission"
    ]


def test_a_verdict_counts_only_for_an_open_prompt_once_from_where_it_went(
    relay_hub: _Hub, tmp_path: Path, fake_api: FakeBotApi
) -> None:
    """Review rc19 ("Freigabe ohne zugehörige Anfrage"): a "yes <id>" is a
    verdict only for a prompt this session has open, from a chat the prompt
    reached, written after the prompt there, and only once. Anything else —
    no prompt, an old message carrying the same code, the second copy — is
    dropped, not passed to Claude Code as a verdict."""
    plugin = _relay_plugin(relay_hub, tmp_path)
    try:
        _listening(relay_hub)
        _write(relay_hub, 1, "please deploy", message_id=10)
        # No prompt is open: no verdict.
        _write(relay_hub, 2, "yes abcde", message_id=11)
        _write(relay_hub, 3, "marker one", message_id=12)
        assert _verdicts(_until_text(plugin, "marker one")) == []

        _ask(plugin, "abcde")
        deadline = time.monotonic() + _TIMEOUT
        while not fake_api.sent:
            assert time.monotonic() < deadline, plugin.log()
            time.sleep(0.05)
        [prompt] = fake_api.sent
        assert prompt["chat_id"] == "4242"
        code = _answer_code(prompt["text"])
        # A message written before the prompt reached the chat (a late copy
        # of an old answer with the same code) is no answer to it.
        _write(relay_hub, 4, f"yes {code}", message_id=prompt["message_id"] - 1)
        _write(relay_hub, 5, "marker two", message_id=prompt["message_id"] + 1)
        assert _verdicts(_until_text(plugin, "marker two")) == []

        # The first answer after it counts, once.
        _write(relay_hub, 6, f"no {code}", message_id=prompt["message_id"] + 2)
        _write(relay_hub, 7, f"yes {code}", message_id=prompt["message_id"] + 3)
        _write(relay_hub, 8, "marker three", message_id=prompt["message_id"] + 4)
        assert _verdicts(_until_text(plugin, "marker three")) == [
            {"request_id": "abcde", "behavior": "deny"}
        ]
    finally:
        _stop(plugin.process)


#: A plugin channel with the relay on and a stand-in hub whose
#: telegram_channel_prompt answers from ``prompted`` (a list of resolvers the
#: script fills): the prompt reaches chat 4242 as message ``100 * n``.
_RELAY_SCRIPT_HEAD = (
    "import(process.argv[1]).then(async (m) => {"
    "  const emitted = []; const prompts = []; const release = [];"
    "  const hub = { callTool: async (name, args) => {"
    "    prompts.push(args.parts.join('\\n'));"
    "    const n = prompts.length;"
    "    const answer = { structuredContent: { sent: ["
    "      { bot: 'personal', chat_id: 4242, message_id: 100 * n }] } };"
    "    if (!globalThis.HOLD) return answer;"
    "    return new Promise((resolve) => release.push(() => resolve(answer)));"
    "  } };"
    "  const channel = new m.Channel(hub, { name: 'laptop', emit: (x) => emitted.push(x) });"
    "  channel.handle = 'h'; channel.secret = 's'; channel.relay = true;"
    '  const code = (text) => /Reply "yes ([a-km-z]{5})"/.exec(text)[1];'
    "  const say = (text, message_id) => channel._deliver({ bot: 'personal',"
    "    chat_id: 4242, message_id, text, approver: true });"
    "  const ask = (id) => channel.relayPermission({ request_id: id, tool_name: 'Bash',"
    "    description: 'Deploy' });"
    "  const verdicts = () => emitted.filter((x) => x.method ==="
    "    'notifications/claude/channel/permission').map((x) => x.params);"
)


def _run_relay_script(body: str) -> Any:
    assert _NODE is not None
    result = subprocess.run(  # noqa: S603 - fixed argv, no shell
        [_NODE, "-e", _RELAY_SCRIPT_HEAD + body + "});", _PLUGIN.as_uri()],
        capture_output=True,
        timeout=_TIMEOUT,
        check=True,
    )
    return json.loads(result.stdout)


def test_an_answer_to_an_earlier_prompt_never_approves_one_with_the_same_id() -> None:
    """Issue #1191: Claude Code asked under request id "abcde" before, and
    asks again under the same id. Ordering alone accepted an answer to the
    first prompt, written after the second one went out, for the second.
    Each prompt carries an answer code of its own, so only an answer naming
    the second prompt's code decides it."""
    out = _run_relay_script(
        "  await ask('abcde');"
        "  await ask('abcde');"
        "  const [first, second] = prompts.map(code);"
        "  say(`yes ${first}`, 201);"
        "  const late = verdicts().length;"
        "  say(`no ${second}`, 202);"
        "  console.log(JSON.stringify({ distinct: first !== second, late,"
        "    verdicts: verdicts() }));"
    )
    assert out["distinct"] is True
    assert out["late"] == 0
    assert out["verdicts"] == [{"request_id": "abcde", "behavior": "deny"}]


def test_an_answer_that_comes_back_while_the_prompt_still_goes_out_counts() -> None:
    """Issue #1197: the hub sends a prompt to one chat after the other, and
    the person in the first chat may answer before the hub has said where
    the prompt went. That answer is held until it has, then checked against
    the prompt's message in that chat — not dropped, which left the request
    open after a denial."""
    out = _run_relay_script(
        "  globalThis.HOLD = true;"
        "  const asking = ask('abcde');"
        "  while (!release.length) await new Promise((r) => setTimeout(r, 5));"
        "  const c = code(prompts[0]);"
        "  say(`yes ${c}`, 99);"
        "  say(`no ${c}`, 101);"
        "  const before = verdicts().length;"
        "  release[0]();"
        "  await asking;"
        "  say(`yes ${c}`, 102);"
        "  console.log(JSON.stringify({ before, verdicts: verdicts(),"
        "    open: channel.pending.size }));"
    )
    assert out["before"] == 0
    # Written before the prompt there: no answer to it. The denial counts,
    # once; the prompt is closed.
    assert out["verdicts"] == [{"request_id": "abcde", "behavior": "deny"}]
    assert out["open"] == 0


def _prompt_outcome(plugin: _Plugin, fake_api: FakeBotApi, sent_before: int) -> None:
    """Wait until the plugin has dealt with a permission request: a prompt
    went out, or it logged that the prompt stays in the terminal."""
    deadline = time.monotonic() + _TIMEOUT
    while len(fake_api.sent) == sent_before and "stays in the terminal" not in plugin.log():
        assert time.monotonic() < deadline, plugin.log()
        time.sleep(0.05)


def test_no_prompt_goes_to_a_chat_whose_approval_right_was_taken_away(
    relay_hub: _Hub, tmp_path: Path, fake_api: FakeBotApi
) -> None:
    """Review rc19 ("Tool-Prompts nach Entzug weiter sichtbar"): once the
    owner takes the senders off the rule, the chat an approver wrote from
    gets no more tool prompts — tool name, description and input preview —
    even though the tool set may still send there."""
    plugin = _relay_plugin(relay_hub, tmp_path)
    try:
        _listening(relay_hub)
        _write(relay_hub, 1, "please deploy", message_id=10)
        _until_text(plugin, "please deploy")

        open_rule = {**_RELAY_SETTINGS, "routes": [{**_RELAY_SETTINGS["routes"][0], "senders": []}]}

        async def narrow() -> None:
            relay_hub.service.apply_settings(TelegramSettings.model_validate(open_rule))

        relay_hub.run(narrow())
        _ask(plugin, "abcde")
        _prompt_outcome(plugin, fake_api, 0)
        assert fake_api.sent == []
    finally:
        _stop(plugin.process)


def test_no_prompt_goes_out_from_a_session_that_was_taken_over(
    relay_hub: _Hub, tmp_path: Path, fake_api: FakeBotApi
) -> None:
    """Review rc19, same finding: a session another one took the channel
    from no longer relays its prompts to the chats approvers wrote from."""
    (tmp_path / "a").mkdir()
    (tmp_path / "b").mkdir()
    first = _relay_plugin(relay_hub, tmp_path / "a")
    second = _relay_plugin(relay_hub, tmp_path / "b")
    try:
        [holder] = _listening(relay_hub)
        _write(relay_hub, 1, "please deploy", message_id=10)
        _until_text(first, "please deploy")
        taken = second.request("tools/call", {"name": "take_over_channel", "arguments": {}})
        assert not taken["result"].get("isError"), taken
        channels = relay_hub.service.channels
        assert channels is not None
        deadline = time.monotonic() + _TIMEOUT
        while [r.handle for r in channels.sessions() if r.listening] in ([holder.handle], []):
            assert time.monotonic() < deadline, second.log()
            time.sleep(0.1)

        _ask(first, "abcde")
        _prompt_outcome(first, fake_api, 0)
        assert fake_api.sent == []
    finally:
        _stop(first.process)
        _stop(second.process)


def test_a_messenger_envelope_reaches_the_session_and_the_answer_goes_back(
    messenger_hub: _Hub,
    tmp_path: Path,
    directory: DirectoryService,
    messenger: MessengerService,
    messenger_store: MessengerStore,
) -> None:
    """Issue #1084: an envelope another agent sends to the channel session's
    handle is pushed into the session as a channel event, and answer_message
    answers it in the same thread. Issue #1125: pushing it acknowledges
    nothing — Claude Code does not confirm the event — so it stays delivered
    until Claude answers it or calls acknowledge_message."""
    plugin = _Plugin(messenger_hub.url, tmp_path)
    try:
        _initialize(plugin)
        [session] = _listening(messenger_hub)
        agent = messenger_hub.run(directory.register(scope="build agent", ttl_seconds=600))
        sent = messenger_hub.run(
            messenger.send(
                sender=agent.session.handle,
                session_secret=agent.session_secret,
                message_type="question",
                to=session.handle,
                subject="build status",
                body="is main green?",
                expects_reply=True,
            )
        ).envelopes[0]

        event = plugin.next_where(lambda m: m.get("method") == "notifications/claude/channel")
        assert event["params"]["content"] == "build status\n\nis main green?"
        assert event["params"]["meta"] == {
            "kind": "messenger",
            "envelope_id": sent.id,
            "from": agent.session.handle,
            "message_type": "question",
            "thread": sent.id,
            "urgency": "normal",
            "expects_reply": "true",
            "ts": event["params"]["meta"]["ts"],
        }

        def state(envelope_id: str) -> str:
            item, _ = messenger_store.item(envelope_id)
            assert item is not None
            return item.state

        # A Telegram message on the same channel is marked as one. It also
        # proves the plugin's wait after the push came back — the call that
        # used to acknowledge the envelope (issue #1125): it did not.
        update = message_update(1, chat_id=4242, text="ping", chat_type="private")
        outcome = messenger_hub.run(messenger_hub.service.handle_update("personal", update))
        assert outcome.delivered, outcome.detail
        telegram = plugin.next_where(lambda m: m.get("method") == "notifications/claude/channel")
        assert telegram["params"]["meta"]["kind"] == "telegram"
        assert state(sent.id) == "delivered"

        answered = plugin.request(
            "tools/call",
            {"name": "answer_message", "arguments": {"envelope_id": sent.id, "text": "yes"}},
        )["result"]
        assert not answered.get("isError"), answered
        inbox = messenger_hub.run(messenger.check(agent.session.handle, agent.session_secret))
        [reply] = inbox.envelopes
        assert (reply.from_, reply.reply_to, reply.subject, reply.body) == (
            session.handle,
            sent.id,
            "Re: build status",
            "yes",
        )
        # Answered, so handled.
        assert state(sent.id) == "acked"

        unknown = plugin.request(
            "tools/call",
            {"name": "answer_message", "arguments": {"envelope_id": "nope", "text": "x"}},
        )["result"]
        assert unknown["isError"]

        # One that needs no answer is marked handled with acknowledge_message.
        note = messenger_hub.run(
            messenger.send(
                sender=agent.session.handle,
                session_secret=agent.session_secret,
                message_type="inform",
                to=session.handle,
                subject="fyi",
                body="main is green",
            )
        ).envelopes[0]
        event = plugin.next_where(lambda m: m.get("method") == "notifications/claude/channel")
        assert event["params"]["meta"]["envelope_id"] == note.id
        assert state(note.id) == "delivered"
        marked = plugin.request(
            "tools/call",
            {"name": "acknowledge_message", "arguments": {"envelope_id": note.id}},
        )["result"]
        assert not marked.get("isError"), marked
        assert state(note.id) == "acked"
    finally:
        _stop(plugin.process)


def test_an_expired_envelope_does_not_crowd_out_a_new_one() -> None:
    """#1260 item 5: one of the 500 open envelopes expired and the hub handed
    over a new one. The plugin still named the first 500, so the new one came
    again with every wait. Expired ones come last, and what the hub reports
    closed is named no more."""
    assert _NODE is not None
    script = (
        "import(process.argv[1]).then(async (m) => {"
        "  const limit = m.REMEMBERED_ENVELOPES;"
        "  const now = Date.now() / 1000;"
        "  const item = (i, ttl) => ({ envelope: { id: `e${i}`, from: 'peer', type: 'inform',"
        "    subject: 's', body: 'b', created_at: now, expires_at: now + ttl }, thread: 't' });"
        "  const waits = [];"
        "  let channel;"
        "  const answers = ["
        "    { messages: [], envelopes: [item(limit, 600)] },"
        "    { messages: [], envelopes: [], closed: ['e0', 'e1'] },"
        "    { messages: [], envelopes: [] },"
        "  ];"
        "  const hub = { callTool: async (name, args) => {"
        "    if (name !== 'telegram_channel_wait') return { structuredContent: {} };"
        "    waits.push(args.pushed || []);"
        "    if (waits.length === answers.length) channel.stopped = true;"
        "    return { structuredContent: answers[waits.length - 1] };"
        "  } };"
        "  channel = new m.Channel(hub, { name: 'laptop', emit: () => {} });"
        "  channel.handle = 'h'; channel.secret = 's';"
        "  for (let i = 0; i < limit; i++) channel._deliverEnvelope(item(i, i ? 600 : -1));"
        "  await channel.run();"
        "  console.log(JSON.stringify({ limit, sizes: waits.map((w) => w.length),"
        "    named: waits.map((w) => ['e0', 'e1', `e${limit}`].filter((id) => w.includes(id))),"
        "    last: `e${limit}` }));"
        "});"
    )
    result = subprocess.run(  # noqa: S603 - fixed argv, no shell
        [_NODE, "-e", script, _PLUGIN.as_uri()],
        capture_output=True,
        timeout=_TIMEOUT,
        check=True,
    )
    out = json.loads(result.stdout)
    limit = out["limit"]
    assert out["sizes"] == [limit, limit, limit - 1]
    # With room, a locally expired one is still named: clocks may differ.
    assert out["named"] == [["e0", "e1"], ["e1", out["last"]], [out["last"]]]


def test_a_superseded_session_waiting_for_room_can_take_the_channel_back() -> None:
    """#1260 item 4: the hub keeps a superseded session going while envelopes
    are held back. It says so, and take_over_channel then takes the name back
    instead of answering that the session already receives it."""
    assert _NODE is not None
    script = (
        "import(process.argv[1]).then(async (m) => {"
        "  const calls = [];"
        "  let waits = 0; let took; let channel;"
        "  const hub = { callTool: async (name, args) => {"
        "    calls.push([name, args.handle ?? null, args.takeover === true]);"
        "    if (name === 'telegram_channel_open')"
        "      return { structuredContent: { handle: 'h2', session_secret: 's2' } };"
        "    if (++waits === 2) took = channel.requestTakeover();"
        "    if (waits === 3) channel.stopped = true;"
        "    return { structuredContent: { messages: [], envelopes: [],"
        "      superseded: waits < 3 } };"
        "  } };"
        "  channel = new m.Channel(hub, { name: 'laptop', emit: () => {} });"
        "  channel.handle = 'h1'; channel.secret = 's1';"
        "  await channel.run();"
        "  console.log(JSON.stringify({ took, calls, superseded: channel.superseded }));"
        "});"
    )
    result = subprocess.run(  # noqa: S603 - fixed argv, no shell
        [_NODE, "-e", script, _PLUGIN.as_uri()],
        capture_output=True,
        timeout=_TIMEOUT,
        check=True,
    )
    assert json.loads(result.stdout) == {
        "took": True,
        "calls": [
            ["telegram_channel_wait", "h1", False],
            ["telegram_channel_wait", "h1", False],
            ["telegram_channel_open", None, True],
            ["telegram_channel_wait", "h2", False],
        ],
        "superseded": False,
    }


def test_listening_opens_one_sign_in_window_and_the_next_only_when_asked() -> None:
    """#1393: nobody signed in, and the listening loop tried again by itself:
    a new window every time the one before had ended."""
    assert _NODE is not None
    script = (
        "import(process.argv[1]).then(async (m) => {"
        "  const http = await import('node:http');"
        "  const server = http.createServer((req, res) => {"
        "    const origin = `http://127.0.0.1:${server.address().port}`;"
        "    res.writeHead(req.url === '/register' ? 201 : 200,"
        "      { 'content-type': 'application/json' });"
        "    res.end(JSON.stringify({ client_id: 'c', registration_endpoint: `${origin}/register`,"
        "      authorization_endpoint: `${origin}/authorize`,"
        "      token_endpoint: `${origin}/token` }));"
        "  });"
        "  await new Promise((done) => server.listen(0, '127.0.0.1', done));"
        "  const origin = `http://127.0.0.1:${server.address().port}`;"
        "  let windows = 0;"
        "  const hub = new m.Hub({ hubUrl: `${origin}/mcp/default`, token: null, oauth: true,"
        "    issuer: origin, profile: 'default', credentialsFile: process.argv[2],"
        "    signInTimeoutMs: 50, openUrl: () => { windows += 1; } });"
        "  const channel = new m.Channel(hub, { name: 'laptop', emit: () => {} });"
        "  const running = channel.run();"
        "  const later = (ms) => new Promise((done) => setTimeout(done, ms));"
        "  await later(2500);"
        "  const alone = windows;"
        "  channel.requestTakeover();"
        "  await later(1000);"
        "  console.log(JSON.stringify({ alone, asked: windows }));"
        "  await channel.close(); await running; process.exit(0);"
        "});"
    )
    result = subprocess.run(  # noqa: S603 - fixed argv, no shell
        [_NODE, "-e", script, _PLUGIN.as_uri(), str(Path(os.devnull) / "none.json")],
        capture_output=True,
        timeout=_TIMEOUT,
        check=True,
    )
    assert json.loads(result.stdout) == {"alone": 1, "asked": 2}


def _refused_sign_in(tmp_path: Path, *, renewable: bool, then: str) -> Any:
    """A hub that refuses the saved sign-in although its time is not up, and
    renews it or not. ``then`` uses ``hub``, ``windows`` and ``later``."""
    assert _NODE is not None
    script = (
        "import(process.argv[1]).then(async (m) => {"
        "  const fs = await import('node:fs');"
        "  const http = await import('node:http');"
        "  const renewable = process.argv[3] === 'true';"
        "  const refused = [];"
        "  const server = http.createServer(async (req, res) => {"
        "    let body = ''; for await (const chunk of req) body += chunk;"
        "    const origin = `http://127.0.0.1:${server.address().port}`;"
        "    const say = (status, value) => { res.writeHead(status,"
        "      { 'content-type': 'application/json' }); res.end(JSON.stringify(value)); };"
        "    if (req.url === '/token') return renewable"
        "      ? say(200, { access_token: 'new', refresh_token: 'r2', expires_in: 3600 })"
        "      : say(400, { error: 'invalid_grant' });"
        "    if (req.url === '/register') return say(201, { client_id: 'c' });"
        "    if (!req.url.startsWith('/mcp/')) return say(200, {"
        "      registration_endpoint: `${origin}/register`, token_endpoint: `${origin}/token`,"
        "      authorization_endpoint: `${origin}/authorize` });"
        "    const { id, method } = JSON.parse(body);"
        "    if (req.headers.authorization !== 'Bearer new') {"
        "      refused.push(method); return say(401, {}); }"
        "    if (id === undefined) { res.writeHead(202); return res.end(); }"
        "    say(200, { jsonrpc: '2.0', id, result: method === 'tools/list'"
        "      ? { tools: [{ name: 'telegram_channel_open' }] } : { method } });"
        "  });"
        "  await new Promise((done) => server.listen(0, '127.0.0.1', done));"
        "  const origin = `http://127.0.0.1:${server.address().port}`;"
        "  fs.writeFileSync(process.argv[2], JSON.stringify({ access_token: 'old',"
        "    refresh_token: 'r1', client_id: 'c', expires_in: 3600, obtained_at: Date.now() }));"
        "  let windows = 0;"
        "  const hub = new m.Hub({ hubUrl: `${origin}/mcp/default`, token: null, oauth: true,"
        "    issuer: origin, profile: 'default', credentialsFile: process.argv[2],"
        "    signInTimeoutMs: 50, openUrl: () => { windows += 1; } });"
        "  const later = (ms) => new Promise((done) => setTimeout(done, ms));"
        f"  {then}"
        "  process.exit(0);"
        "}).catch((err) => { console.error(err); process.exit(1); });"
    )
    result = subprocess.run(  # noqa: S603 - fixed argv, no shell
        [_NODE, "-e", script, _PLUGIN.as_uri(), str(tmp_path / "c.json"), str(renewable).lower()],
        capture_output=True,
        timeout=_TIMEOUT,
        check=False,
    )
    assert result.returncode == 0, result.stderr.decode()
    return json.loads(result.stdout)


def test_a_sign_in_the_hub_refuses_early_is_renewed_and_the_call_repeated(tmp_path: Path) -> None:
    """Issue #1429: every call failed until the refused token's time was up."""
    said = _refused_sign_in(
        tmp_path,
        renewable=True,
        then="const result = await hub.callTool('telegram_send', {});"
        "console.log(JSON.stringify({ result, refused, windows }));",
    )

    assert said == {"result": {"method": "tools/call"}, "refused": ["initialize"], "windows": 0}


def test_a_refused_sign_in_that_cannot_be_renewed_opens_one_window(tmp_path: Path) -> None:
    """Issue #1429: the refused token's time is not up, but it is no sign-in
    to listen with, so no window follows the first by itself."""
    said = _refused_sign_in(
        tmp_path,
        renewable=False,
        then="const channel = new m.Channel(hub, { name: 'laptop', emit: () => {} });"
        "channel.run(); await later(2000);"
        "console.log(JSON.stringify({ windows }));",
    )

    assert said == {"windows": 1}
