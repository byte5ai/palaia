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

from dataclasses import dataclass, field
from typing import Any

import pytest
from fastmcp import Client
from pydantic import ValidationError

from palaia_hub.auth import enforcement
from palaia_hub.directory.service import DirectoryService
from palaia_hub.directory.store import DirectoryStore
from palaia_hub.gateway.telegram_tools import build_telegram_server
from palaia_hub.telegram.channels import ChannelSupersededError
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


@dataclass
class _Token:
    scopes: list[str] = field(default_factory=list)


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
def service(directory: DirectoryService, vault: FakeVault, api: FakeBotApi) -> TelegramService:
    return TelegramService(
        TelegramSettings.model_validate(SETTINGS),
        api,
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
    assert "Telegram user 99 is not among the people" in refused.detail
    assert "secret plans" not in refused.detail
    recent = service.recent_messages()[0]
    assert recent.delivered is False and "Telegram user 99" in recent.detail

    post = message_update(2, chat_id=6666, text="news", sender=None)
    del post["message"]["from"]
    no_sender = await service.handle_update("personal", post)
    assert no_sender.delivered is False
    assert "names no sender" in no_sender.detail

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
async def test_a_queued_message_gains_no_approval_right_from_the_chats_new_rule(
    service: TelegramService,
) -> None:
    """Issue #1166: a message queued for the session keeps at hand-over at
    most the approval right it had when it was queued, and only while the
    rule routing its chat still points at this channel. A sender named only
    on a rule that now delivers elsewhere approves nothing here."""
    opened = await _listen(service)
    # Eve writes in the open group (no approver), then Ada in her own chat.
    assert (
        await service.handle_update(
            "personal", message_update(1, chat_id=5555, text="yes abcde", sender=EVE)
        )
    ).delivered
    assert (
        await service.handle_update("personal", message_update(2, chat_id=4242, text="yes abcde"))
    ).delivered
    # Before the session takes them, the owner points both chats at another
    # session (Eve now named there) — Ada's rule keeps her name.
    elsewhere = {"kind": "session", "session": "desk", "profile": "default"}
    service.apply_settings(
        TelegramSettings.model_validate(
            {
                **SETTINGS,
                "routes": [
                    SETTINGS["routes"][0] | {"destination": elsewhere},
                    SETTINGS["routes"][1] | {"destination": elsewhere, "senders": [EVE["id"]]},
                    SETTINGS["routes"][2],
                ],
            }
        )
    )
    taken = await _take(service, opened)
    assert [(m.chat_id, m.approver) for m in taken] == [(5555, False), (4242, False)]

    # The same while the rule still points here: naming Eve after her
    # message was queued gives that message no approval right.
    service.apply_settings(TelegramSettings.model_validate(SETTINGS))
    assert (
        await service.handle_update(
            "personal", message_update(4, chat_id=5555, text="yes abcde", sender=EVE)
        )
    ).delivered
    named = SETTINGS["routes"][1] | {"senders": [EVE["id"]]}
    service.apply_settings(
        TelegramSettings.model_validate(
            {**SETTINGS, "routes": [SETTINGS["routes"][0], named, SETTINGS["routes"][2]]}
        )
    )
    assert [(m.chat_id, m.approver) for m in await _take(service, opened)] == [(5555, False)]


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


async def _prompt(service: TelegramService, opened: Any) -> Any:
    return await service.relay_prompt(
        profile="default",
        handle=opened.handle,
        session_secret=opened.session_secret,
        parts=["Claude wants to use Bash", 'Reply "yes abcde"'],
    )


def _sent_to(api: FakeBotApi) -> list[str]:
    return [sent["chat_id"] for sent in api.sent]


@pytest.mark.anyio
async def test_a_tool_prompt_goes_only_where_an_approver_may_still_answer(
    service: TelegramService, api: FakeBotApi
) -> None:
    """Review rc19 ("Tool-Prompts nach Entzug weiter sichtbar"): the hub,
    not the plugin, decides where a tool prompt goes — the chats a named
    sender wrote from in this session, as long as their rule still points
    at the channel and still names them."""
    opened = await _listen(service)
    # Nobody the rule names has written yet; Eve in the open group is no one.
    assert (
        await service.handle_update("personal", message_update(1, chat_id=5555, sender=EVE))
    ).delivered
    await _take(service, opened)
    nobody = await _prompt(service, opened)
    assert nobody.sent == [] and _sent_to(api) == []

    assert (await service.handle_update("personal", message_update(2, chat_id=4242))).delivered
    await _take(service, opened)
    reached = await _prompt(service, opened)
    assert [(d.bot, d.chat_id) for d in reached.sent] == [("personal", 4242)]
    # Both parts went out; the answer must come after the last one.
    assert _sent_to(api) == ["4242", "4242"]
    assert reached.sent[0].message_id == api.sent[-1]["message_id"]

    # The owner takes Ada off the rule: no more prompts to her chat.
    narrowed = SETTINGS["routes"][0] | {"senders": [12345]}
    service.apply_settings(
        TelegramSettings.model_validate({**SETTINGS, "routes": [narrowed, *SETTINGS["routes"][1:]]})
    )
    gone = await _prompt(service, opened)
    assert gone.sent == [] and gone.skipped == 1
    # ...nor once the rule points at another channel.
    moved = SETTINGS["routes"][0] | {
        "destination": {"kind": "session", "session": "desk", "profile": "default"}
    }
    service.apply_settings(
        TelegramSettings.model_validate({**SETTINGS, "routes": [moved, *SETTINGS["routes"][1:]]})
    )
    assert (await _prompt(service, opened)).sent == []
    assert _sent_to(api) == ["4242", "4242"]


def _after_first_part(api: FakeBotApi, then: Any) -> None:
    """Run ``then`` once the first part of a prompt went out."""
    send = api.send_message

    async def sending(*args: Any, **kwargs: Any) -> dict[str, Any]:
        sent = await send(*args, **kwargs)
        if len(api.sent) == 1:
            await then()
        return sent

    api.send_message = sending  # type: ignore[method-assign]


@pytest.mark.anyio
async def test_the_rest_of_a_prompt_does_not_go_out_once_the_right_is_gone(
    service: TelegramService, api: FakeBotApi
) -> None:
    """Issue #1192: the owner takes the approver off the rule, or another
    session takes the channel over, while a long tool prompt goes out part
    by part. The remaining parts do not go out with the old rights, and the
    chat does not count as reached."""
    opened = await _listen(service)
    assert (await service.handle_update("personal", message_update(1, chat_id=4242))).delivered
    await _take(service, opened)

    async def narrow() -> None:
        narrowed = SETTINGS["routes"][0] | {"senders": [12345]}
        service.apply_settings(
            TelegramSettings.model_validate(
                {**SETTINGS, "routes": [narrowed, *SETTINGS["routes"][1:]]}
            )
        )

    _after_first_part(api, narrow)
    revoked = await _prompt(service, opened)
    assert (revoked.sent, revoked.skipped) == ([], 1)
    assert _sent_to(api) == ["4242"]


@pytest.mark.anyio
async def test_the_rest_of_a_prompt_does_not_go_out_after_a_takeover(
    service: TelegramService, api: FakeBotApi
) -> None:
    channels = service.channels
    assert channels is not None
    opened = await _listen(service)
    assert (await service.handle_update("personal", message_update(1, chat_id=4242))).delivered
    await _take(service, opened)

    async def take_over() -> None:
        await channels.open(profile="default", name="laptop", takeover=True)

    _after_first_part(api, take_over)
    taken = await _prompt(service, opened)
    assert (taken.sent, taken.skipped) == ([], 1)
    assert _sent_to(api) == ["4242"]


@pytest.mark.anyio
async def test_a_prompt_by_public_name_goes_only_where_the_name_still_is(
    service: TelegramService, api: FakeBotApi
) -> None:
    """Issue #1192: a rule that names a group by its public @name covers the
    group only while it has that name. The name the approver wrote under is
    checked with Telegram before every part, not taken from memory."""
    by_name = {
        "bot": "personal",
        "chat": "@opsroom",
        "destination": {"kind": "session", "session": "laptop", "profile": "default"},
        "senders": [ADA],
    }
    service.apply_settings(
        TelegramSettings.model_validate(
            {
                **SETTINGS,
                "routes": [*SETTINGS["routes"], by_name],
                "grants": [
                    {"profile": "default", "bots": ["personal"], "chats": ["4242", "5555", "-77"]}
                ],
            }
        )
    )
    opened = await _listen(service)
    api.chat_usernames["-77"] = "opsroom"
    assert (
        await service.handle_update(
            "personal", message_update(1, chat_id=-77, chat_username="opsroom")
        )
    ).delivered
    await _take(service, opened)
    reached = await _prompt(service, opened)
    assert [d.chat_id for d in reached.sent] == [-77]
    assert _sent_to(api) == ["-77", "-77"]

    # The group gives the name up between two parts: the rest stays back.
    async def rename() -> None:
        api.chat_usernames["-77"] = "elsewhere"

    api.sent.clear()
    _after_first_part(api, rename)
    moved = await _prompt(service, opened)
    assert (moved.sent, moved.skipped) == ([], 1)
    assert _sent_to(api) == ["-77"]


@pytest.mark.anyio
async def test_a_session_taken_over_sends_no_tool_prompt(
    service: TelegramService, api: FakeBotApi
) -> None:
    """Review rc19, same finding: after a takeover the old session's
    approver chats are not the new session's, and the old one sends none."""
    channels = service.channels
    assert channels is not None
    old = await _listen(service)
    assert (await service.handle_update("personal", message_update(1, chat_id=4242))).delivered
    await _take(service, old)
    new = await channels.open(profile="default", name="laptop", takeover=True)
    with pytest.raises(ChannelSupersededError):
        await _prompt(service, old)
    assert (await _prompt(service, new)).sent == []
    assert _sent_to(api) == []


@pytest.mark.anyio
async def test_the_prompt_tool_sends_under_the_send_scope_through_the_profile(
    service: TelegramService, api: FakeBotApi, monkeypatch: pytest.MonkeyPatch
) -> None:
    opened = await _listen(service)
    assert (await service.handle_update("personal", message_update(1, chat_id=4242))).delivered
    await _take(service, opened)
    args = {
        "handle": opened.handle,
        "session_secret": opened.session_secret,
        "parts": ["Claude wants to use Bash"],
    }
    other = build_telegram_server(service, profile="other")
    async with Client(other) as client:
        theirs = await client.call_tool("telegram_channel_prompt", args, raise_on_error=False)
        assert theirs.is_error
    monkeypatch.setattr(enforcement, "get_access_token", lambda: _Token(["telegram:read"]))
    server = build_telegram_server(service, profile="default")
    async with Client(server) as client:
        refused = await client.call_tool("telegram_channel_prompt", args, raise_on_error=False)
        assert refused.is_error and "telegram:send" in str(refused.content)
        monkeypatch.setattr(
            enforcement, "get_access_token", lambda: _Token(["telegram:read", "telegram:send"])
        )
        sent = await client.call_tool("telegram_channel_prompt", args)
        assert sent.structured_content["sent"][0]["chat_id"] == 4242
    assert _sent_to(api) == ["4242"]
