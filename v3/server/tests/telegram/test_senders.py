"""A rule's senders (issue #1083): who may write through a Telegram rule,
and what that lets a Claude Code session relay.

A rule that names Telegram user ids delivers only their messages, whatever
its destination; the recent list says why the others were not delivered. On
a ``kind: session`` rule it is also what vouches for the sender, so the
session's tool-approval prompts may go to them — the hub marks each message
from a named sender as an approver's and tells the plugin, through
``telegram_channel_info``, that a rule names its senders.
"""

from __future__ import annotations

from typing import Any

import pytest
from fastmcp import Client
from pydantic import ValidationError

from palaia_hub.directory.service import DirectoryService
from palaia_hub.directory.store import DirectoryStore
from palaia_hub.gateway.telegram_tools import build_telegram_server
from palaia_hub.telegram.models import TelegramRoute, TelegramSettings
from palaia_hub.telegram.service import TelegramService

from .conftest import FakeBotApi, FakeSecrets, FakeVault, message_update

ADA = 7
EVE = {"id": 99, "first_name": "Eve"}

SETTINGS: dict[str, Any] = {
    "bots": [{"key": "personal", "token_secret": "telegram_personal"}],
    "routes": [
        {
            "bot": "personal",
            "chat": "4242",
            "destination": {"kind": "session", "session": "laptop", "profile": "default"},
            "senders": [ADA],
        },
        {
            "bot": "personal",
            "chat": "5555",
            "destination": {"kind": "session", "session": "laptop", "profile": "default"},
        },
        {
            "bot": "personal",
            "chat": "6666",
            "destination": {"kind": "inbox", "vault": "work"},
            "senders": [ADA],
        },
    ],
    "grants": [{"profile": "default", "bots": ["personal"], "chats": ["4242", "5555"]}],
}


def _rule(**extra: Any) -> TelegramRoute:
    return TelegramRoute.model_validate(
        {"bot": "personal", "chat": "4242", "destination": {"kind": "event"}, **extra}
    )


def test_senders_are_user_ids() -> None:
    assert _rule().senders == []
    assert _rule(senders=[7, "42"]).senders == [7, 42]
    for bad in (["@ada"], [0], [-5], [True], "7", ["7a"]):
        with pytest.raises(ValidationError, match="Telegram user ids"):
            _rule(senders=bad)
    with pytest.raises(ValidationError, match="twice"):
        _rule(senders=[7, "7"])


def test_a_rule_without_senders_admits_everyone() -> None:
    assert _rule().admits(None) is True
    assert _rule(senders=[7]).admits(7) is True
    assert _rule(senders=[7]).admits(8) is False
    # A channel post has no sender: never on a list.
    assert _rule(senders=[7]).admits(None) is False


@pytest.fixture
def directory() -> DirectoryService:
    return DirectoryService(DirectoryStore(":memory:"))


@pytest.fixture
def vault() -> FakeVault:
    return FakeVault()


@pytest.fixture
def service(directory: DirectoryService, vault: FakeVault) -> TelegramService:
    return TelegramService(
        TelegramSettings.model_validate(SETTINGS),
        FakeBotApi(),
        FakeSecrets({"telegram_personal": "1:AAH-test"}),
        vaults={"work": vault},
        directory=directory,
    )


async def _listen(service: TelegramService) -> Any:
    channels = service.channels
    assert channels is not None
    opened = await channels.open(profile="default", name="laptop")
    await channels.wait(
        profile="default",
        handle=opened.handle,
        session_secret=opened.session_secret,
        wait_seconds=0,
    )
    return opened


async def _take(service: TelegramService, opened: Any) -> list[Any]:
    channels = service.channels
    assert channels is not None
    batch = await channels.wait(
        profile="default",
        handle=opened.handle,
        session_secret=opened.session_secret,
        wait_seconds=0,
    )
    return list(batch.messages)


@pytest.mark.anyio
async def test_any_destination_delivers_only_the_named_senders(
    service: TelegramService, vault: FakeVault
) -> None:
    refused = await service.handle_update(
        "personal", message_update(1, chat_id=6666, text="secret plans", sender=EVE)
    )
    assert (refused.routed, refused.delivered) == (True, False)
    assert "Telegram user 99 is not among the senders" in refused.detail
    assert "secret plans" not in refused.detail
    recent = service.recent_messages()[0]
    assert recent.delivered is False and "Telegram user 99" in recent.detail

    post = message_update(2, chat_id=6666, text="news", sender=None)
    del post["message"]["from"]
    no_sender = await service.handle_update("personal", post)
    assert no_sender.delivered is False
    assert "no sender" in no_sender.detail

    delivered = await service.handle_update("personal", message_update(3, chat_id=6666))
    assert delivered.delivered is True
    assert len(vault.captures) == 1


@pytest.mark.anyio
async def test_a_session_rule_with_senders_marks_their_messages_as_an_approvers(
    service: TelegramService,
) -> None:
    opened = await _listen(service)
    eve = await service.handle_update(
        "personal", message_update(1, chat_id=4242, text="yes abcde", sender=EVE)
    )
    assert eve.delivered is False
    assert (await service.handle_update("personal", message_update(2, chat_id=4242))).delivered
    # The open rule for 5555 delivers anyone, and no one there approves.
    assert (
        await service.handle_update(
            "personal", message_update(3, chat_id=5555, text="no abcde", sender=EVE)
        )
    ).delivered
    taken = await _take(service, opened)
    assert [(m.chat_id, m.sender_id, m.approver) for m in taken] == [
        (4242, ADA, True),
        (5555, 99, False),
    ]


@pytest.mark.anyio
async def test_a_sender_dropped_from_the_rule_is_not_handed_over(
    service: TelegramService,
) -> None:
    opened = await _listen(service)
    assert (await service.handle_update("personal", message_update(1, chat_id=4242))).delivered
    narrowed = SETTINGS["routes"][0] | {"senders": [12345]}
    service.apply_settings(
        TelegramSettings.model_validate({**SETTINGS, "routes": [narrowed, *SETTINGS["routes"][1:]]})
    )
    assert await _take(service, opened) == []


@pytest.mark.anyio
async def test_channel_info_says_when_a_rule_names_its_senders(
    service: TelegramService,
) -> None:
    server = build_telegram_server(service, profile="default")
    async with Client(server) as client:
        relayed = await client.call_tool("telegram_channel_info", {"name": "laptop"})
        assert relayed.structured_content == {
            "name": "laptop",
            "routes": 2,
            "permission_relay": True,
        }
        nothing = await client.call_tool("telegram_channel_info", {"name": "desk"})
        assert nothing.structured_content["permission_relay"] is False
        bad = await client.call_tool(
            "telegram_channel_info", {"name": "Not A Name"}, raise_on_error=False
        )
        assert bad.is_error
    other = build_telegram_server(service, profile="other")
    async with Client(other) as client:
        theirs = await client.call_tool("telegram_channel_info", {"name": "laptop"})
        assert theirs.structured_content["routes"] == 0
