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
            both.mount(build_telegram_server(service, profile="default"))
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


def test_an_envelope_handed_over_again_is_pushed_once_and_acked_until_it_sticks() -> None:
    """Issue #1084: when the wait call that carried an acknowledgement is
    lost, the hub hands the envelope over again; the plugin keeps asking to
    acknowledge it and does not push it into the session a second time."""
    assert _NODE is not None
    script = (
        "import(process.argv[1]).then(async (m) => {"
        "  const item = { envelope: { id: 'e1', from: 'peer', type: 'inform',"
        "    subject: 's', body: 'b', urgency: 'normal', created_at: 1 }, thread: 'e1' };"
        "  const waits = [];"
        "  const answers = ["
        "    () => ({ structuredContent: { messages: [], envelopes: [item] } }),"
        "    () => { throw new Error('connection reset'); },"
        "    () => ({ structuredContent: { messages: [],"
        "      envelopes: [{ ...item, redelivered: true }] } }),"
        "    () => ({ structuredContent: { messages: [], envelopes: [], acked: ['e1'] } }),"
        "  ];"
        "  const pushed = [];"
        "  let channel;"
        "  const hub = { callTool: async (name, args) => {"
        "    if (name === 'telegram_channel_open')"
        "      return { structuredContent: { handle: 'h', session_secret: 's' } };"
        "    waits.push(args.acks || []);"
        "    if (waits.length === answers.length) channel.stopped = true;"
        "    return answers[waits.length - 1]();"
        "  } };"
        "  channel = new m.Channel(hub, { name: 'laptop', emit: (x) => pushed.push(x) });"
        "  await channel.run();"
        "  console.log(JSON.stringify({ waits, pushed: pushed.length,"
        "    pending: channel.pendingAcks }));"
        "});"
    )
    result = subprocess.run(  # noqa: S603 - fixed argv, no shell
        [_NODE, "-e", script, _PLUGIN.as_uri()],
        capture_output=True,
        timeout=_TIMEOUT,
        check=True,
    )
    assert json.loads(result.stdout) == {
        "waits": [[], ["e1"], ["e1"], ["e1"]],
        "pushed": 1,
        "pending": [],
    }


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
    [[name, args]] = out["calls"]
    assert name == "messenger_send"
    assert (args["handle"], args["session_secret"], args["to"], args["reply_to"]) == (
        "old",
        "old-secret",
        "peer",
        "e1",
    )
    assert args["subject"] == "Re: status"
    assert out["text"] == "sent (envelope e9) to peer"


def test_closing_the_session_acknowledges_what_it_pushed_last() -> None:
    """Issue #1084: an envelope pushed after the last wait is acknowledged
    when Claude Code closes the plugin, not left unread for its sender."""
    assert _NODE is not None
    script = (
        "import(process.argv[1]).then(async (m) => {"
        "  const calls = [];"
        "  const hub = { callTool: async (name, args) => {"
        "    calls.push([name, args]); return {}; } };"
        "  const channel = new m.Channel(hub, { name: 'laptop', emit: () => {} });"
        "  channel.handle = 'h'; channel.secret = 's'; channel.pendingAcks = ['e2'];"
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
        ["telegram_channel_close", {"handle": "h", "session_secret": "s", "acks": ["e2"]}]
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

        def deliver(update_id: int, chat: int, text: str, sender: Any = None) -> None:
            update = message_update(
                update_id, chat_id=chat, text=text, chat_type="private", sender=sender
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
        assert 'Reply "yes abcde"' in prompt["text"]

        # Eve writes in the open group: her answer is no verdict and no
        # message for Claude either.
        deliver(2, 5555, "yes abcde", sender={"id": 99, "first_name": "Eve"})
        deliver(3, 4242, "YES abcde")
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


def test_a_messenger_envelope_reaches_the_session_and_the_answer_goes_back(
    messenger_hub: _Hub,
    tmp_path: Path,
    directory: DirectoryService,
    messenger: MessengerService,
    messenger_store: MessengerStore,
) -> None:
    """Issue #1084: an envelope another agent sends to the channel session's
    handle is pushed into the session as a channel event, acknowledged once
    pushed, and answer_message answers it in the same thread."""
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

        # Pushed, so acknowledged through the messenger by the next wait.
        def state() -> str:
            item, _ = messenger_store.item(sent.id)
            assert item is not None
            return item.state

        deadline = time.monotonic() + _TIMEOUT
        while state() != "acked":
            assert time.monotonic() < deadline, f"never acked ({state()}); {plugin.log()}"
            time.sleep(0.05)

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

        unknown = plugin.request(
            "tools/call",
            {"name": "answer_message", "arguments": {"envelope_id": "nope", "text": "x"}},
        )["result"]
        assert unknown["isError"]

        # A Telegram message on the same channel is marked as one.
        update = message_update(1, chat_id=4242, text="ping", chat_type="private")
        outcome = messenger_hub.run(messenger_hub.service.handle_update("personal", update))
        assert outcome.delivered, outcome.detail
        telegram = plugin.next_where(lambda m: m.get("method") == "notifications/claude/channel")
        assert telegram["params"]["meta"]["kind"] == "telegram"
    finally:
        _stop(plugin.process)
