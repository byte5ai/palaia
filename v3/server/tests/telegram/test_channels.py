"""``kind: session`` routes and the channel tools (issue #494).

A Telegram message routed to a channel name reaches the Claude Code session
that opened that name, while it listens, and only if its profile may answer
in that chat. The Bot API is faked (``conftest.py`` says why); the session
directory is the real SPEC-402 one over an in-memory SQLite database, because
the channel's identity — handle, secret, re-attaching after a restart — is
that directory's.
"""

from __future__ import annotations

import asyncio
from typing import Any

import pytest
from fastmcp import Client
from pydantic import ValidationError

from palaia_hub.directory.service import DirectoryService
from palaia_hub.directory.store import DirectoryStore
from palaia_hub.gateway.telegram_tools import build_telegram_server
from palaia_hub.telegram.channels import (
    CHANNEL_CAPABILITY_PREFIX,
    ChannelSessionError,
    ChannelSupersededError,
    SessionChannels,
)
from palaia_hub.telegram.models import (
    NotPermittedError,
    TelegramDestination,
    TelegramSettings,
)
from palaia_hub.telegram.runtime import TelegramRuntime
from palaia_hub.telegram.service import TelegramService

from .conftest import FakeBotApi, FakeSecrets, RecordingBus, message_update

SETTINGS: dict[str, Any] = {
    "bots": [{"key": "personal", "token_secret": "telegram_personal"}],
    "routes": [
        {
            "bot": "personal",
            "chat": "4242",
            "destination": {"kind": "session", "session": "laptop"},
        },
        {
            "bot": "personal",
            "chat": "@opsroom",
            "destination": {"kind": "session", "session": "laptop"},
        },
    ],
    "grants": [{"profile": "default", "bots": ["personal"], "chats": ["4242", "@opsroom"]}],
}


class Clock:
    def __init__(self, start: float = 1_000_000.0) -> None:
        self.now = start

    def __call__(self) -> float:
        return self.now


@pytest.fixture
def directory() -> DirectoryService:
    return DirectoryService(DirectoryStore(":memory:"))


@pytest.fixture
def clock() -> Clock:
    return Clock()


@pytest.fixture
def channel_service(
    directory: DirectoryService, api: FakeBotApi, bus: RecordingBus, clock: Clock
) -> TelegramService:
    return TelegramService(
        TelegramSettings.model_validate(SETTINGS),
        api,
        FakeSecrets({"telegram_personal": "1:AAH-test"}),
        directory=directory,
        publish=bus,
        now=clock,
    )


def _dm(update_id: int, text: str = "deploy please", message_id: int = 7) -> dict[str, Any]:
    return message_update(
        update_id,
        chat_id=4242,
        text=text,
        message_id=message_id,
        chat_type="private",
        chat_title=None,
    )


async def _open(service: TelegramService, profile: str = "default", name: str = "laptop") -> Any:
    channels = service.channels
    assert channels is not None
    return await channels.open(profile=profile, name=name, scope="repo x", host="mac")


# -- the destination's schema -------------------------------------------------


def test_a_session_destination_needs_a_channel_name() -> None:
    with pytest.raises(ValidationError, match="needs `session`"):
        TelegramDestination.model_validate({"kind": "session"})


def test_a_channel_name_follows_the_bot_key_rule() -> None:
    with pytest.raises(ValidationError, match="lowercase letters"):
        TelegramDestination.model_validate({"kind": "session", "session": "My Laptop"})


def test_session_is_refused_on_another_kind() -> None:
    with pytest.raises(ValidationError, match="only meaningful for kind: session"):
        TelegramDestination.model_validate({"kind": "event", "session": "laptop"})


def test_describe_names_the_channel() -> None:
    destination = TelegramDestination.model_validate({"kind": "session", "session": "laptop"})
    assert destination.describe() == "session:laptop"


# -- delivery -----------------------------------------------------------------


@pytest.mark.anyio
async def test_a_routed_message_reaches_the_listening_session(
    channel_service: TelegramService, directory: DirectoryService
) -> None:
    opened = await _open(channel_service)
    channels = channel_service.channels
    assert channels is not None
    waiting = asyncio.create_task(
        channels.wait(
            profile="default",
            handle=opened.handle,
            session_secret=opened.session_secret,
            wait_seconds=5,
        )
    )
    await asyncio.sleep(0)
    outcome = await channel_service.handle_update("personal", _dm(1))
    batch = await asyncio.wait_for(waiting, 2)

    assert outcome.delivered is True
    assert outcome.destination == "session:laptop"
    assert [m.text for m in batch.messages] == ["deploy please"]
    received = batch.messages[0]
    assert (received.bot, received.chat_id, received.message_id) == ("personal", 4242, 7)
    assert received.sender_username == "ada"
    # The session is a SPEC-402 session like any other.
    listed = await directory.list(capability=f"{CHANNEL_CAPABILITY_PREFIX}laptop")
    assert [s.handle for s in listed.sessions] == [opened.handle]
    assert listed.sessions[0].platform == "claude-code"


@pytest.mark.anyio
async def test_nobody_listening_is_a_failed_delivery_that_says_so(
    channel_service: TelegramService,
) -> None:
    outcome = await channel_service.handle_update("personal", _dm(1))
    assert outcome.routed is True
    assert outcome.delivered is False
    assert "no Claude Code session is listening on channel 'laptop'" in outcome.detail
    # The detail is the hub's own words, never the message text.
    assert "deploy please" not in outcome.detail
    recent = channel_service.recent_messages()[0]
    assert recent.delivered is False
    assert "listening" in recent.detail


@pytest.mark.anyio
async def test_the_gap_between_two_waits_still_counts_as_listening(
    channel_service: TelegramService, clock: Clock
) -> None:
    opened = await _open(channel_service)
    channels = channel_service.channels
    assert channels is not None
    await channels.wait(
        profile="default",
        handle=opened.handle,
        session_secret=opened.session_secret,
        wait_seconds=0,
    )
    clock.now += 5
    queued = await channel_service.handle_update("personal", _dm(1, "first"))
    assert queued.delivered is True
    batch = await channels.wait(
        profile="default",
        handle=opened.handle,
        session_secret=opened.session_secret,
        wait_seconds=0,
    )
    assert [m.text for m in batch.messages] == ["first"]

    clock.now += 120  # the plugin went away
    gone = await channel_service.handle_update("personal", _dm(2, "second"))
    assert gone.delivered is False


@pytest.mark.anyio
async def test_a_session_whose_profile_may_not_answer_receives_nothing(
    directory: DirectoryService, api: FakeBotApi, clock: Clock
) -> None:
    settings = {**SETTINGS, "grants": [{"profile": "default", "bots": ["personal"], "chats": []}]}
    service = TelegramService(
        TelegramSettings.model_validate(settings),
        api,
        FakeSecrets({"telegram_personal": "1:AAH-test"}),
        directory=directory,
        now=clock,
    )
    await _open(service)
    outcome = await service.handle_update("personal", _dm(1))
    assert outcome.delivered is False
    assert "grant does not cover" in outcome.detail


@pytest.mark.anyio
async def test_a_grant_by_public_name_covers_a_group_reached_by_id(
    channel_service: TelegramService,
) -> None:
    opened = await _open(channel_service)
    update = message_update(
        3, chat_id=-1005, chat_username="opsroom", chat_title="Ops", text="status?"
    )
    outcome = await channel_service.handle_update("personal", update)
    assert outcome.delivered is True
    channels = channel_service.channels
    assert channels is not None
    batch = await channels.wait(
        profile="default",
        handle=opened.handle,
        session_secret=opened.session_secret,
        wait_seconds=0,
    )
    assert [(m.chat_id, m.text) for m in batch.messages] == [(-1005, "status?")]


@pytest.mark.anyio
async def test_the_newest_session_on_a_name_takes_it_over(
    channel_service: TelegramService, clock: Clock
) -> None:
    first = await _open(channel_service)
    clock.now += 1
    second = await _open(channel_service)
    assert second.superseded == [first.handle]
    channels = channel_service.channels
    assert channels is not None

    outcome = await channel_service.handle_update("personal", _dm(1))
    assert second.handle in outcome.detail
    with pytest.raises(ChannelSupersededError):
        await channels.wait(
            profile="default",
            handle=first.handle,
            session_secret=first.session_secret,
            wait_seconds=0,
        )
    batch = await channels.wait(
        profile="default",
        handle=second.handle,
        session_secret=second.session_secret,
        wait_seconds=0,
    )
    assert len(batch.messages) == 1


@pytest.mark.anyio
async def test_a_superseded_wait_in_flight_is_woken(channel_service: TelegramService) -> None:
    first = await _open(channel_service)
    channels = channel_service.channels
    assert channels is not None
    waiting = asyncio.create_task(
        channels.wait(
            profile="default",
            handle=first.handle,
            session_secret=first.session_secret,
            wait_seconds=30,
        )
    )
    await asyncio.sleep(0)
    await _open(channel_service)
    with pytest.raises(ChannelSupersededError):
        await asyncio.wait_for(waiting, 2)


@pytest.mark.anyio
async def test_a_wrong_secret_or_another_profile_is_refused(
    channel_service: TelegramService,
) -> None:
    opened = await _open(channel_service)
    channels = channel_service.channels
    assert channels is not None
    with pytest.raises(ChannelSessionError):
        await channels.wait(
            profile="default", handle=opened.handle, session_secret="wrong", wait_seconds=0
        )
    with pytest.raises(NotPermittedError, match="opened through MCP profile 'default'"):
        await channels.wait(
            profile="other",
            handle=opened.handle,
            session_secret=opened.session_secret,
            wait_seconds=0,
        )


@pytest.mark.anyio
async def test_a_session_reattaches_after_the_hub_restarts(
    directory: DirectoryService, clock: Clock
) -> None:
    """The directory is on disk and outlives the process; the channels are
    in memory and do not. The plugin keeps its handle and secret, so its
    next wait must bring the channel back under the name it registered."""
    before = SessionChannels(directory, now=clock)
    opened = await before.open(profile="default", name="laptop")
    after = SessionChannels(directory, now=clock)

    await after.wait(
        profile="default",
        handle=opened.handle,
        session_secret=opened.session_secret,
        wait_seconds=0,
    )
    [info] = after.sessions()
    assert (info.name, info.handle, info.listening) == ("laptop", opened.handle, True)


@pytest.mark.anyio
async def test_close_deregisters_the_session(
    channel_service: TelegramService, directory: DirectoryService
) -> None:
    opened = await _open(channel_service)
    channels = channel_service.channels
    assert channels is not None
    assert await channels.close(
        profile="default", handle=opened.handle, session_secret=opened.session_secret
    )
    assert channels.sessions() == []
    listed = await directory.list(capability=f"{CHANNEL_CAPABILITY_PREFIX}laptop")
    assert listed.sessions == []
    outcome = await channel_service.handle_update("personal", _dm(1))
    assert outcome.delivered is False


def test_a_hub_without_a_directory_warns_about_a_session_route(api: FakeBotApi) -> None:
    service = TelegramService(TelegramSettings.model_validate(SETTINGS), api, FakeSecrets())
    runtime = TelegramRuntime(service, api)
    assert service.channels is None
    assert any("Claude Code session" in line for line in runtime.startup_warnings())


# -- the tools ---------------------------------------------------------------


@pytest.mark.anyio
async def test_the_channel_tools_round_trip_through_a_real_client(
    channel_service: TelegramService, api: FakeBotApi
) -> None:
    server = build_telegram_server(channel_service, profile="default")
    async with Client(server) as client:
        opened = await client.call_tool(
            "telegram_channel_open", {"name": "laptop", "scope": "repo x", "host": "mac"}
        )
        handle = opened.structured_content["handle"]
        secret = opened.structured_content["session_secret"]
        await channel_service.handle_update("personal", _dm(1, "ship it", message_id=9))
        waited = await client.call_tool(
            "telegram_channel_wait",
            {"handle": handle, "session_secret": secret, "wait_seconds": 0},
        )
        [message] = waited.structured_content["messages"]
        assert (message["chat_id"], message["message_id"], message["text"]) == (4242, 9, "ship it")

        # The answer goes back through the ordinary reply tool and its grant.
        await client.call_tool(
            "telegram_reply",
            {"bot": "personal", "chat": "4242", "text": "on it", "reply_to_message_id": 9},
        )
        closed = await client.call_tool(
            "telegram_channel_close", {"handle": handle, "session_secret": secret}
        )
        assert closed.structured_content == {"handle": handle, "closed": True}
    assert api.sent[-1]["chat_id"] == "4242"
    assert api.sent[-1]["reply_to_message_id"] == 9


@pytest.mark.anyio
async def test_a_bad_secret_is_a_tool_error_not_a_crash(channel_service: TelegramService) -> None:
    server = build_telegram_server(channel_service, profile="default")
    async with Client(server) as client:
        result = await client.call_tool(
            "telegram_channel_wait",
            {"handle": "nope", "session_secret": "nope", "wait_seconds": 0},
            raise_on_error=False,
        )
    assert result.is_error
    assert "telegram_channel_open" in result.content[0].text
