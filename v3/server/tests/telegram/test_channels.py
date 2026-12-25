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
    ChannelBusyError,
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
            "destination": {"kind": "session", "session": "laptop", "profile": "default"},
        },
        {
            "bot": "personal",
            "chat": "@opsroom",
            "destination": {"kind": "session", "session": "laptop", "profile": "default"},
        },
    ],
    "grants": [
        {"profile": "default", "bots": ["personal"], "chats": ["4242", "@opsroom"]},
        # A second tool set that may answer in the same chat: it must still
        # never reach the default profile's channel.
        {"profile": "other", "bots": ["personal"], "chats": ["4242"]},
    ],
}


def _allow_default(profile: str, message: Any) -> bool:
    return profile == "default"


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


async def _open(
    service: TelegramService,
    profile: str = "default",
    name: str = "laptop",
    *,
    takeover: bool = False,
) -> Any:
    channels = service.channels
    assert channels is not None
    return await channels.open(
        profile=profile, name=name, scope="repo x", host="mac", takeover=takeover
    )


async def _listen(
    service: TelegramService,
    profile: str = "default",
    name: str = "laptop",
    *,
    takeover: bool = False,
) -> Any:
    """Open a channel and make its first (empty) wait, as the plugin does:
    only a session that asked for its messages is listening."""
    opened = await _open(service, profile, name, takeover=takeover)
    channels = service.channels
    assert channels is not None
    await channels.wait(
        profile=profile,
        handle=opened.handle,
        session_secret=opened.session_secret,
        wait_seconds=0,
    )
    return opened


async def _until_waiting(channels: SessionChannels) -> None:
    """Yield until a wait call is in flight (it first checks the directory)."""
    for _ in range(200):
        if any(row.listening for row in channels.sessions()):
            return
        await asyncio.sleep(0.01)
    raise AssertionError("no wait call reached the channel")


# -- the destination's schema -------------------------------------------------


def test_a_session_destination_needs_a_channel_name() -> None:
    with pytest.raises(ValidationError, match="needs `session`"):
        TelegramDestination.model_validate({"kind": "session", "profile": "default"})


def test_a_session_destination_needs_the_profile_that_receives() -> None:
    with pytest.raises(ValidationError, match="needs `profile`"):
        TelegramDestination.model_validate({"kind": "session", "session": "laptop"})
    with pytest.raises(ValidationError, match=r"`profile` \(the tool set\) is only meaningful"):
        TelegramDestination.model_validate({"kind": "event", "profile": "default"})


def test_a_channel_name_follows_the_bot_key_rule() -> None:
    with pytest.raises(ValidationError, match="lowercase letters"):
        TelegramDestination.model_validate(
            {"kind": "session", "session": "My Laptop", "profile": "default"}
        )


def test_session_is_refused_on_another_kind() -> None:
    with pytest.raises(ValidationError, match="only meaningful for kind: session"):
        TelegramDestination.model_validate({"kind": "event", "session": "laptop"})


def test_describe_names_the_profile_and_the_channel() -> None:
    destination = TelegramDestination.model_validate(
        {"kind": "session", "session": "laptop", "profile": "default"}
    )
    assert destination.describe() == "session:default/laptop"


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
    await _until_waiting(channels)
    outcome = await channel_service.handle_update("personal", _dm(1))
    batch = await asyncio.wait_for(waiting, 2)

    assert outcome.delivered is True
    assert outcome.destination == "session:default/laptop"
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
    assert "of tool set 'default' is listening on channel 'laptop'" in outcome.detail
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
    await _listen(service)
    outcome = await service.handle_update("personal", _dm(1))
    assert outcome.delivered is False
    assert "grant does not cover" in outcome.detail


@pytest.mark.anyio
async def test_a_grant_by_public_name_covers_a_group_reached_by_id(
    channel_service: TelegramService,
) -> None:
    opened = await _listen(channel_service)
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
async def test_a_session_asked_to_take_over_takes_the_name(
    channel_service: TelegramService, clock: Clock
) -> None:
    first = await _listen(channel_service)
    clock.now += 1
    second = await _listen(channel_service, takeover=True)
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
    await _until_waiting(channels)
    await _open(channel_service, takeover=True)
    with pytest.raises(ChannelSupersededError):
        await asyncio.wait_for(waiting, 2)


@pytest.mark.anyio
async def test_a_session_that_never_waited_is_not_listening(
    channel_service: TelegramService,
) -> None:
    """Issue #1094: a client that opened the channel and exited before its
    first wait counted as listening for the grace period, so messages were
    recorded as delivered and then dropped."""
    await _open(channel_service)
    channels = channel_service.channels
    assert channels is not None
    assert [row.listening for row in channels.sessions()] == [False]
    outcome = await channel_service.handle_update("personal", _dm(1))
    assert outcome.delivered is False
    assert "is listening on channel 'laptop'" in outcome.detail


@pytest.mark.anyio
async def test_a_second_session_does_not_take_a_listening_name_unasked(
    channel_service: TelegramService, directory: DirectoryService, clock: Clock
) -> None:
    """Issue #1094: a Claude Code session that started the plugin without
    registering it as a channel (its organisation's allowlist lacks it)
    still opened the hub channel and displaced the session that listens."""
    first = await _listen(channel_service)
    clock.now += 1
    with pytest.raises(ChannelBusyError, match="takeover"):
        await _open(channel_service)
    # Nothing was registered for the refused opening, and the first keeps it.
    listed = await directory.list(capability=f"{CHANNEL_CAPABILITY_PREFIX}laptop")
    assert [s.handle for s in listed.sessions] == [first.handle]
    outcome = await channel_service.handle_update("personal", _dm(1))
    assert first.handle in outcome.detail

    # Once the first stops listening, the next opening takes the name back
    # without asking: a restarted session needs no confirmation.
    clock.now += 60
    second = await _listen(channel_service)
    assert second.superseded == [first.handle]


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
    with pytest.raises(NotPermittedError, match="opened through tool set 'default'"):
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
    before = SessionChannels(directory, may_receive=_allow_default, now=clock)
    opened = await before.open(profile="default", name="laptop")
    after = SessionChannels(directory, may_receive=_allow_default, now=clock)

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


@pytest.mark.anyio
async def test_another_profile_opening_the_same_name_neither_displaces_nor_receives(
    channel_service: TelegramService, clock: Clock
) -> None:
    """Review of #1078: a token for another tool set, even one that may
    answer in the same chat, used to take a channel name over and receive
    what the route meant for the default profile's session."""
    channels = channel_service.channels
    assert channels is not None
    mine = await _listen(channel_service)
    clock.now += 1
    theirs = await _listen(channel_service, profile="other")
    assert theirs.superseded == []

    outcome = await channel_service.handle_update("personal", _dm(1))
    assert outcome.delivered is True
    assert mine.handle in outcome.detail
    batch = await channels.wait(
        profile="default", handle=mine.handle, session_secret=mine.session_secret, wait_seconds=0
    )
    assert [m.text for m in batch.messages] == ["deploy please"]
    stolen = await channels.wait(
        profile="other", handle=theirs.handle, session_secret=theirs.session_secret, wait_seconds=0
    )
    assert stolen.messages == []


@pytest.mark.anyio
async def test_after_a_restart_another_profile_cannot_claim_the_session(
    directory: DirectoryService, clock: Clock
) -> None:
    """Review of #1078: the first wait after a restart used to decide the
    session's profile. The directory's record decides it now."""
    before = SessionChannels(directory, may_receive=_allow_default, now=clock)
    opened = await before.open(profile="default", name="laptop")
    after = SessionChannels(directory, may_receive=_allow_default, now=clock)
    with pytest.raises(NotPermittedError, match="opened through tool set 'default'"):
        await after.wait(
            profile="other",
            handle=opened.handle,
            session_secret=opened.session_secret,
            wait_seconds=0,
        )
    with pytest.raises(NotPermittedError):
        await after.close(
            profile="other", handle=opened.handle, session_secret=opened.session_secret
        )
    await after.wait(
        profile="default",
        handle=opened.handle,
        session_secret=opened.session_secret,
        wait_seconds=0,
    )
    [info] = after.sessions()
    assert info.profile == "default"


@pytest.mark.anyio
async def test_close_cannot_log_out_an_ordinary_directory_session(
    directory: DirectoryService, clock: Clock
) -> None:
    """Review of #1078: with nothing in memory, close used to deregister any
    directory session whose handle and secret it was given."""
    channels = SessionChannels(directory, may_receive=_allow_default, now=clock)
    plain = await directory.register(scope="an agent", capabilities=["telegram-channel:laptop"])
    with pytest.raises(ChannelSessionError, match="not an open Telegram channel session"):
        await channels.close(
            profile="default", handle=plain.session.handle, session_secret=plain.session_secret
        )
    with pytest.raises(ChannelSessionError):
        await channels.wait(
            profile="default",
            handle=plain.session.handle,
            session_secret=plain.session_secret,
            wait_seconds=0,
        )
    listed = await directory.list()
    assert [s.handle for s in listed.sessions] == [plain.session.handle]


@pytest.mark.anyio
async def test_a_grant_narrowed_after_queueing_is_not_handed_over(
    channel_service: TelegramService,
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
    queued = await channel_service.handle_update("personal", _dm(1))
    assert queued.delivered is True
    channel_service.apply_settings(
        TelegramSettings.model_validate(
            {**SETTINGS, "grants": [{"profile": "default", "bots": ["personal"], "chats": []}]}
        )
    )
    batch = await channels.wait(
        profile="default",
        handle=opened.handle,
        session_secret=opened.session_secret,
        wait_seconds=0,
    )
    assert batch.messages == []


@pytest.mark.anyio
async def test_a_reply_by_id_reaches_a_group_granted_by_its_public_name(
    channel_service: TelegramService, api: FakeBotApi
) -> None:
    """Review of #1078: a group granted only as `@opsroom` reached the
    session, and the plugin's reply by numeric chat id was refused."""
    update = message_update(
        3, chat_id=-1005, chat_username="opsroom", chat_title="Ops", text="status?"
    )
    await channel_service.handle_update("personal", update)
    api.chat_usernames["-1005"] = "opsroom"
    await channel_service.send(profile="default", bot="personal", chat="-1005", text="all good")
    assert api.sent[-1]["chat_id"] == "-1005"
    # A chat Telegram never named stays refused.
    with pytest.raises(NotPermittedError):
        await channel_service.send(profile="default", bot="personal", chat="-1006", text="hi")


@pytest.mark.anyio
async def test_a_public_name_that_moved_no_longer_covers_the_old_group(
    channel_service: TelegramService, api: FakeBotApi
) -> None:
    """Issue #1094: `@opsroom` moved from group A to group B, and the grant
    on `@opsroom` still let a send by id reach A."""
    group_a = message_update(3, chat_id=-1005, chat_username="opsroom", text="old room")
    group_b = message_update(4, chat_id=-1007, chat_username="opsroom", text="new room")
    await channel_service.handle_update("personal", group_a)
    await channel_service.handle_update("personal", group_b)
    api.chat_usernames["-1007"] = "opsroom"

    with pytest.raises(NotPermittedError, match="-1005"):
        await channel_service.send(profile="default", bot="personal", chat="-1005", text="hi")
    await channel_service.send(profile="default", bot="personal", chat="-1007", text="hi")
    assert [sent["chat_id"] for sent in api.sent] == ["-1007"]


@pytest.mark.anyio
async def test_a_public_name_is_confirmed_before_a_send_by_id(
    channel_service: TelegramService, api: FakeBotApi
) -> None:
    """Issue #1094: the group that had `@opsroom` gave the name up and the
    group that took it has not written since — only Telegram knows now."""
    group_a = message_update(3, chat_id=-1005, chat_username="opsroom", text="old room")
    await channel_service.handle_update("personal", group_a)

    with pytest.raises(NotPermittedError, match="no longer @opsroom"):
        await channel_service.send(profile="default", bot="personal", chat="-1005", text="hi")
    assert api.sent == []
    assert api.get_chat_calls == ["-1005"]
    # The old mapping is gone: the next send is refused without asking again.
    with pytest.raises(NotPermittedError, match="may not send"):
        await channel_service.send(profile="default", bot="personal", chat="-1005", text="hi")
    assert api.get_chat_calls == ["-1005"]


def test_a_session_route_whose_profile_may_not_send_warns(api: FakeBotApi) -> None:
    settings = {**SETTINGS, "grants": [{"profile": "other", "bots": ["personal"]}]}
    service = TelegramService(
        TelegramSettings.model_validate(settings),
        api,
        FakeSecrets(),
        directory=DirectoryService(DirectoryStore(":memory:")),
    )
    warnings = TelegramRuntime(service, api).startup_warnings()
    assert any("of tool set 'default', which has no send permission" in w for w in warnings)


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
        first = await client.call_tool(
            "telegram_channel_wait",
            {"handle": handle, "session_secret": secret, "wait_seconds": 0},
        )
        assert first.structured_content["messages"] == []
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
async def test_a_busy_name_is_a_tool_error_with_a_reason(
    channel_service: TelegramService,
) -> None:
    """The plugin tells a busy name from a broken connection by the
    structured reason, not by the sentence."""
    await _listen(channel_service)
    server = build_telegram_server(channel_service, profile="default")
    async with Client(server) as client:
        refused = await client.call_tool(
            "telegram_channel_open", {"name": "laptop"}, raise_on_error=False
        )
        assert refused.is_error
        assert refused.structured_content == {"reason": "busy"}
        taken = await client.call_tool(
            "telegram_channel_open", {"name": "laptop", "takeover": True}
        )
        assert len(taken.structured_content["superseded"]) == 1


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


@pytest.mark.anyio
@pytest.mark.parametrize("looked_up_for", ["rule", "grant"])
async def test_no_prompt_goes_out_when_the_channel_moves_during_a_name_lookup(
    directory: DirectoryService, api: FakeBotApi, looked_up_for: str
) -> None:
    """#1260 item 6: palaia asks Telegram for the chat's public name before a
    tool prompt; another session took the channel over meanwhile, and the old
    session's prompt still went out. The lookup is the rule's (the rule does
    not name the chat by id) or the tool set's grant's."""
    by_rule = looked_up_for == "rule"
    service = TelegramService(
        TelegramSettings.model_validate(
            {
                "bots": [{"key": "personal", "token_secret": "telegram_personal"}],
                "routes": [
                    {
                        "bot": "personal",
                        "chat": "@opsroom" if by_rule else "-1005",
                        "senders": [7],
                        "destination": {
                            "kind": "session",
                            "session": "laptop",
                            "profile": "default",
                        },
                    }
                ],
                "grants": [
                    {
                        "profile": "default",
                        "bots": ["personal"],
                        "chats": ["-1005" if by_rule else "@opsroom"],
                    }
                ],
            }
        ),
        api,
        FakeSecrets({"telegram_personal": "1:AAH-test"}),
        directory=directory,
    )
    channels = service.channels
    assert channels is not None
    old = await channels.open(profile="default", name="laptop")

    async def wait() -> Any:
        return await channels.wait(
            profile="default",
            handle=old.handle,
            session_secret=old.session_secret,
            wait_seconds=0,
        )

    await wait()
    update = message_update(1, chat_id=-1005, chat_username="opsroom", text="hi")
    await service.handle_update("personal", update)
    [message] = (await wait()).messages
    assert message.approver
    api.chat_usernames["-1005"] = "opsroom"

    async def prompt() -> Any:
        return await service.relay_prompt(
            profile="default",
            handle=old.handle,
            session_secret=old.session_secret,
            parts=["Claude wants to use Bash"],
        )

    assert len((await prompt()).sent) == 1  # it does go out while it holds the channel
    ask = api.get_chat

    async def taken_over_meanwhile(token: str, *, chat_id: str) -> dict[str, Any]:
        answer = await ask(token, chat_id=chat_id)
        await channels.open(profile="default", name="laptop", takeover=True)
        return answer

    api.get_chat = taken_over_meanwhile  # type: ignore[method-assign]
    result = await prompt()
    assert (result.sent, result.skipped) == ([], 1)
    assert len(api.sent) == 1
