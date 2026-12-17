"""Messenger envelopes for a Claude Code channel session (issue #1084).

A channel session is a SPEC-402 session, so other agents can send it
SPEC-403 envelopes. Its wait call hands them over next to the Telegram
messages, the way ``messenger_check`` would, and acknowledges the ones the
plugin pushed. The directory and the messenger are the real ones over
in-memory SQLite; the Bot API is faked (``conftest.py`` says why).
"""

from __future__ import annotations

import asyncio
from dataclasses import dataclass, field
from typing import Any

import pytest
from fastmcp import Client

from palaia_hub.auth import enforcement
from palaia_hub.directory.service import DirectoryService
from palaia_hub.directory.store import DirectoryStore
from palaia_hub.gateway.telegram_tools import build_telegram_server
from palaia_hub.messenger.service import MessengerService
from palaia_hub.messenger.store import MessengerStore
from palaia_hub.telegram.channels import ChannelSupersededError, SessionChannels
from palaia_hub.telegram.models import TelegramSettings
from palaia_hub.telegram.service import TelegramService

from .conftest import FakeBotApi, FakeSecrets, message_update

pytestmark = pytest.mark.anyio

SETTINGS: dict[str, Any] = {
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


@dataclass
class _Token:
    scopes: list[str] = field(default_factory=list)


@pytest.fixture
def directory() -> DirectoryService:
    return DirectoryService(DirectoryStore(":memory:"))


@pytest.fixture
def store() -> MessengerStore:
    return MessengerStore(":memory:")


@pytest.fixture
def messenger(store: MessengerStore, directory: DirectoryService) -> MessengerService:
    return MessengerService(store, directory)


@pytest.fixture
def service(
    directory: DirectoryService, messenger: MessengerService, api: FakeBotApi
) -> TelegramService:
    return TelegramService(
        TelegramSettings.model_validate(SETTINGS),
        api,
        FakeSecrets({"telegram_personal": "1:AAH-test"}),
        directory=directory,
        inbox=messenger,
    )


def _channels(service: TelegramService) -> SessionChannels:
    channels = service.channels
    assert channels is not None
    return channels


async def _open(service: TelegramService, *, takeover: bool = False) -> Any:
    return await _channels(service).open(
        profile="default", name="laptop", scope="repo x", takeover=takeover
    )


async def _wait(service: TelegramService, opened: Any, **kwargs: Any) -> Any:
    kwargs.setdefault("wait_seconds", 0)
    kwargs.setdefault("envelopes", True)
    return await _channels(service).wait(
        profile="default",
        handle=opened.handle,
        session_secret=opened.session_secret,
        **kwargs,
    )


async def _agent(directory: DirectoryService) -> Any:
    """Another agent session, the sender."""
    return await directory.register(scope="build agent", ttl_seconds=600)


async def _send(messenger: MessengerService, sender: Any, to: str, body: str, **kwargs: Any) -> Any:
    result = await messenger.send(
        sender=sender.session.handle,
        session_secret=sender.session_secret,
        message_type=kwargs.pop("message_type", "question"),
        to=to,
        subject=kwargs.pop("subject", "build status"),
        body=body,
        **kwargs,
    )
    return result.envelopes[0]


def _state(store: MessengerStore, envelope_id: str) -> str:
    item, _ = store.item(envelope_id)
    assert item is not None
    return item.state


async def test_an_envelope_comes_with_the_wait_and_behaves_as_a_polled_one(
    service: TelegramService,
    messenger: MessengerService,
    directory: DirectoryService,
    store: MessengerStore,
) -> None:
    opened = await _open(service)
    sender = await _agent(directory)
    sent = await _send(messenger, sender, opened.handle, "is main green?", expects_reply=True)
    assert _state(store, sent.id) == "pending"

    # Handed over by the wait, marked delivered — as messenger_check does.
    first = await _wait(service, opened)
    [item] = first.envelopes
    assert item.kind == "messenger"
    assert (item.envelope.id, item.envelope.from_, item.envelope.body) == (
        sent.id,
        sender.session.handle,
        "is main green?",
    )
    assert item.envelope.type == "question"
    assert item.thread == sent.id
    assert not item.redelivered
    assert first.messages == []
    assert _state(store, sent.id) == "delivered"

    # Not acked: handed over again, flagged as a repeat.
    again = await _wait(service, opened)
    assert [(e.envelope.id, e.redelivered) for e in again.envelopes] == [(sent.id, True)]

    # Acked by the next call, through the messenger: gone from the inbox.
    acked = await _wait(service, opened, acks=[sent.id])
    assert acked.acked == [sent.id]
    assert acked.envelopes == []
    assert _state(store, sent.id) == "acked"


async def test_a_wait_in_progress_returns_when_an_envelope_lands(
    service: TelegramService, messenger: MessengerService, directory: DirectoryService
) -> None:
    opened = await _open(service)
    sender = await _agent(directory)
    waiting = asyncio.create_task(_wait(service, opened, wait_seconds=30))
    await asyncio.sleep(0.05)
    assert not waiting.done()
    sent = await _send(messenger, sender, opened.handle, "ping")
    batch = await asyncio.wait_for(waiting, 5)
    assert [e.envelope.id for e in batch.envelopes] == [sent.id]


async def test_an_answer_names_the_envelope_its_conversation_started_with(
    service: TelegramService, messenger: MessengerService, directory: DirectoryService
) -> None:
    opened = await _open(service)
    sender = await _agent(directory)
    first = await _send(messenger, sender, opened.handle, "deploy?")
    await _wait(service, opened, acks=[])
    answer = await messenger.send(
        sender=opened.handle,
        session_secret=opened.session_secret,
        message_type="question",
        to=sender.session.handle,
        subject="Re: build status",
        body="which branch?",
        reply_to=first.id,
    )
    back = await _send(messenger, sender, opened.handle, "main", reply_to=answer.envelopes[0].id)
    batch = await _wait(service, opened, acks=[first.id])
    [item] = batch.envelopes
    assert item.envelope.id == back.id
    assert item.thread == first.id


async def test_telegram_messages_and_envelopes_arrive_side_by_side(
    service: TelegramService, messenger: MessengerService, directory: DirectoryService
) -> None:
    opened = await _open(service)
    await _wait(service, opened)
    sender = await _agent(directory)
    await _send(messenger, sender, opened.handle, "from an agent")
    await service.handle_update(
        "personal",
        message_update(1, chat_id=4242, text="from a person", chat_type="private", chat_title=None),
    )
    batch = await _wait(service, opened)
    assert [(m.kind, m.text) for m in batch.messages] == [("telegram", "from a person")]
    assert [(e.kind, e.envelope.body) for e in batch.envelopes] == [("messenger", "from an agent")]


async def test_without_envelopes_asked_for_the_inbox_is_left_alone(
    service: TelegramService,
    messenger: MessengerService,
    directory: DirectoryService,
    store: MessengerStore,
) -> None:
    opened = await _open(service)
    sender = await _agent(directory)
    sent = await _send(messenger, sender, opened.handle, "hello")
    batch = await _wait(service, opened, envelopes=False)
    assert batch.envelopes == []
    assert _state(store, sent.id) == "pending"


async def test_an_ack_for_someone_elses_envelope_is_left_out(
    service: TelegramService,
    messenger: MessengerService,
    directory: DirectoryService,
    store: MessengerStore,
) -> None:
    opened = await _open(service)
    sender = await _agent(directory)
    bystander = await _agent(directory)
    theirs = await _send(messenger, sender, bystander.session.handle, "not for the channel")
    batch = await _wait(service, opened, acks=[theirs.id, "no-such-envelope"])
    assert batch.acked == []
    assert _state(store, theirs.id) == "pending"


async def test_closing_acknowledges_what_was_pushed_since_the_last_wait(
    service: TelegramService,
    messenger: MessengerService,
    directory: DirectoryService,
    store: MessengerStore,
) -> None:
    opened = await _open(service)
    sender = await _agent(directory)
    sent = await _send(messenger, sender, opened.handle, "last words")
    await _wait(service, opened)
    assert _state(store, sent.id) == "delivered"
    await _channels(service).close(
        profile="default",
        handle=opened.handle,
        session_secret=opened.session_secret,
        acks=[sent.id],
    )
    assert _state(store, sent.id) == "acked"


async def test_a_superseded_session_hands_over_its_mail_before_it_stops(
    service: TelegramService,
    messenger: MessengerService,
    directory: DirectoryService,
    store: MessengerStore,
) -> None:
    old = await _open(service)
    sender = await _agent(directory)
    await _open(service, takeover=True)
    sent = await _send(messenger, sender, old.handle, "for the old session")
    batch = await _wait(service, old)
    assert [e.envelope.id for e in batch.envelopes] == [sent.id]
    with pytest.raises(ChannelSupersededError):
        await _wait(service, old, acks=[sent.id])
    assert _state(store, sent.id) == "acked"


async def test_the_wait_tool_hands_envelopes_over_under_the_messenger_scopes(
    service: TelegramService,
    messenger: MessengerService,
    directory: DirectoryService,
    store: MessengerStore,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    server = build_telegram_server(service, profile="default")
    sender = await _agent(directory)
    async with Client(server) as client:
        opened = await client.call_tool("telegram_channel_open", {"name": "laptop"})
        handle = opened.structured_content["handle"]
        secret = opened.structured_content["session_secret"]
        sent = await _send(messenger, sender, handle, "status?")
        args = {"handle": handle, "session_secret": secret, "wait_seconds": 0}

        # A token for a profile without the messenger: Telegram only, and the
        # envelope is not marked delivered.
        monkeypatch.setattr(
            enforcement, "get_access_token", lambda: _Token(["telegram:read", "telegram:send"])
        )
        plain = await client.call_tool("telegram_channel_wait", args)
        assert plain.structured_content["envelopes"] == []
        assert _state(store, sent.id) == "pending"
        refused = await client.call_tool(
            "telegram_channel_wait", {**args, "acks": [sent.id]}, raise_on_error=False
        )
        assert refused.is_error
        assert "messenger:send" in refused.content[0].text  # type: ignore[union-attr]

        # With the messenger's scopes the envelope comes along, with the
        # same field names messenger_check uses.
        monkeypatch.setattr(
            enforcement,
            "get_access_token",
            lambda: _Token(["telegram:read", "messenger:read", "messenger:send"]),
        )
        waited = await client.call_tool("telegram_channel_wait", args)
        [item] = waited.structured_content["envelopes"]
        assert item["kind"] == "messenger"
        assert item["envelope"]["from"] == sender.session.handle
        assert item["envelope"]["body"] == "status?"
        assert item["thread"] == sent.id
        done = await client.call_tool("telegram_channel_wait", {**args, "acks": [sent.id]})
        assert done.structured_content["acked"] == [sent.id]
    assert _state(store, sent.id) == "acked"


async def test_a_watcher_that_fails_does_not_fail_the_send(
    messenger: MessengerService, directory: DirectoryService, store: MessengerStore
) -> None:
    told: list[str] = []

    def broken(handle: str) -> None:
        raise RuntimeError("boom")

    messenger.watch(broken)
    messenger.watch(told.append)
    sender = await _agent(directory)
    recipient = await _agent(directory)
    sent = await _send(messenger, sender, recipient.session.handle, "hi")
    assert told == [recipient.session.handle]
    assert _state(store, sent.id) == "pending"
