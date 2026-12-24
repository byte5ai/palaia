"""Messenger envelopes for a Claude Code channel session (issue #1084).

A channel session is a SPEC-402 session, so other agents can send it
SPEC-403 envelopes. Its wait call hands them over next to the Telegram
messages, the way ``messenger_check`` would, and acknowledges none of them:
Claude Code does not confirm a channel event, so only Claude's own action
(``messenger_ack`` through the plugin) does (issue #1125). The directory and
the messenger are the real ones over in-memory SQLite; the Bot API is faked
(``conftest.py`` says why).
"""

from __future__ import annotations

import asyncio
import contextlib
from dataclasses import dataclass, field
from typing import Any

import pytest
from fastmcp import Client

from palaia_hub.auth import enforcement
from palaia_hub.directory.service import DirectoryService
from palaia_hub.directory.store import DirectoryStore
from palaia_hub.gateway.config import GatewayConfig, ProfileConfig, VaultMountConfig
from palaia_hub.gateway.dynamic import DynamicGateway
from palaia_hub.gateway.fake_vault import FakeVaultService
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


VAULT = VaultMountConfig(key="work", name="work", purpose="Work vault.")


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

    # Issue #1125: named as pushed, it is left out — and still not acked:
    # only Claude's acknowledgement, through the messenger, closes it.
    held = await _wait(service, opened, pushed=[sent.id])
    assert held.envelopes == []
    assert _state(store, sent.id) == "delivered"
    await messenger.ack(opened.handle, opened.session_secret, sent.id)
    assert (await _wait(service, opened)).envelopes == []
    assert _state(store, sent.id) == "acked"


async def test_only_news_ends_a_wait_early(
    service: TelegramService, messenger: MessengerService, directory: DirectoryService
) -> None:
    """Issue #1125: an envelope the plugin pushed stays unacked until Claude
    acts on it, so the messenger hands it over on every call. It must not
    end each wait at once — the plugin would ask in a tight loop."""
    opened = await _open(service)
    sender = await _agent(directory)
    old = await _send(messenger, sender, opened.handle, "read me")
    await _wait(service, opened)

    for pushed in ([old.id], []):
        waiting = asyncio.create_task(_wait(service, opened, wait_seconds=30, pushed=pushed))
        await asyncio.sleep(0.2)
        assert not waiting.done(), f"a handed-over envelope ended the wait (pushed={pushed})"
        waiting.cancel()
        with contextlib.suppress(asyncio.CancelledError):
            await waiting

    # A new one does end it; the old one comes along only when the plugin
    # did not say it already pushed it (an answer that got lost).
    waiting = asyncio.create_task(_wait(service, opened, wait_seconds=30, pushed=[old.id]))
    await asyncio.sleep(0.05)
    new = await _send(messenger, sender, opened.handle, "and me")
    batch = await asyncio.wait_for(waiting, 5)
    assert [(e.envelope.id, e.redelivered) for e in batch.envelopes] == [(new.id, False)]
    again = await _wait(service, opened)
    assert [(e.envelope.id, e.redelivered) for e in again.envelopes] == [
        (old.id, True),
        (new.id, True),
    ]


async def test_a_wait_hands_over_no_more_envelopes_than_the_plugin_may_name(
    service: TelegramService,
    messenger: MessengerService,
    directory: DirectoryService,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """Issue #1168: the plugin names every envelope it pushed and Claude has
    not acknowledged, and a wait accepts only so many names. So a wait hands
    over new envelopes only while the open ones leave room; the rest follow,
    oldest first and still as news, once Claude acknowledged some."""
    monkeypatch.setattr("palaia_hub.telegram.channels.MAX_OPEN_ENVELOPES", 3)
    opened = await _open(service)
    sender = await _agent(directory)
    sent = [await _send(messenger, sender, opened.handle, f"n{i}") for i in range(5)]
    first = await _wait(service, opened)
    assert [e.envelope.id for e in first.envelopes] == [e.id for e in sent[:3]]
    held = [e.id for e in sent[:3]]
    # Full: nothing new, and the wait does not end early for what is held back.
    waiting = asyncio.create_task(_wait(service, opened, wait_seconds=30, pushed=held))
    await asyncio.sleep(0.2)
    assert not waiting.done()
    waiting.cancel()
    with contextlib.suppress(asyncio.CancelledError):
        await waiting
    await messenger.ack(opened.handle, opened.session_secret, held[0])
    nxt = await asyncio.wait_for(_wait(service, opened, wait_seconds=30, pushed=held), 5)
    assert [(e.envelope.id, e.redelivered) for e in nxt.envelopes] == [(sent[3].id, False)]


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
    await _wait(service, opened)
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
    batch = await _wait(service, opened, pushed=[first.id])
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
    # Issue #1125: what the plugin pushed and Claude has not acted on does
    # not keep it going, and stays delivered, not acked.
    with pytest.raises(ChannelSupersededError):
        await _wait(service, old, pushed=[sent.id])
    assert _state(store, sent.id) == "delivered"


async def test_a_superseded_session_gets_mail_whose_answer_was_lost(
    service: TelegramService,
    messenger: MessengerService,
    directory: DirectoryService,
    store: MessengerStore,
) -> None:
    """Issue #1167: the wait that handed an envelope over never reached the
    plugin, so it does not name it as pushed; then another session takes
    the channel over. The old session's next wait hands it over again
    instead of ending as superseded — only once the plugin names it as
    pushed does the session hear it was superseded."""
    old = await _open(service)
    sender = await _agent(directory)
    sent = await _send(messenger, sender, old.handle, "for the old session")
    lost = await _wait(service, old)
    assert [e.envelope.id for e in lost.envelopes] == [sent.id]
    await _open(service, takeover=True)
    again = await _wait(service, old)
    assert [(e.envelope.id, e.redelivered) for e in again.envelopes] == [(sent.id, True)]
    with pytest.raises(ChannelSupersededError):
        await _wait(service, old, pushed=[sent.id])
    assert _state(store, sent.id) == "delivered"


async def test_the_wait_tool_hands_envelopes_over_under_the_messenger_scopes(
    service: TelegramService,
    messenger: MessengerService,
    directory: DirectoryService,
    store: MessengerStore,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    # A tool set with the messenger on: the scope decides the rest.
    server = build_telegram_server(service, profile="default", messenger=True)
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

        # With the messenger's scopes the envelope comes along, with the
        # same field names messenger_check uses.
        monkeypatch.setattr(
            enforcement, "get_access_token", lambda: _Token(["telegram:read", "messenger:read"])
        )
        waited = await client.call_tool("telegram_channel_wait", args)
        [item] = waited.structured_content["envelopes"]
        assert item["kind"] == "messenger"
        assert item["envelope"]["from"] == sender.session.handle
        assert item["envelope"]["body"] == "status?"
        assert item["thread"] == sent.id
        held = await client.call_tool("telegram_channel_wait", {**args, "pushed": [sent.id]})
        assert held.structured_content["envelopes"] == []
        assert "acked" not in held.structured_content
    assert _state(store, sent.id) == "delivered"


async def test_a_tool_set_without_the_messenger_gets_no_envelopes(
    service: TelegramService,
    messenger: MessengerService,
    directory: DirectoryService,
    store: MessengerStore,
) -> None:
    """Review rc19 ("Messenger trotz abgeschaltetem Profilmerkmal"): the
    wait carries envelopes only where the tool set has the messenger on. A
    tool set that checks no access key passes every scope check, so the
    scope alone cannot decide: such a tool set with ``messenger: false``
    gets Telegram messages only, and the messenger leaves the session's
    envelopes alone — it has no messenger_ack or messenger_send to act on
    them with. Through the real gateway assembly, which decides it."""
    gateway = DynamicGateway(
        GatewayConfig(
            vaults=[VAULT],
            profiles=[ProfileConfig(path="default", vaults=["work"], telegram=True)],
        ),
        {"work": FakeVaultService()},
        directory_service=directory,
        messenger_service=messenger,
        telegram_service=service,
    )
    await gateway.start()
    try:
        sender = await _agent(directory)

        async def wait_once() -> tuple[str, list[Any]]:
            async with Client(gateway.profile_servers["default"]) as client:
                opened = await client.call_tool(
                    "telegram_channel_open", {"name": "laptop", "takeover": True}
                )
                handle = opened.structured_content["handle"]
                sent = await _send(messenger, sender, handle, "status?")
                waited = await client.call_tool(
                    "telegram_channel_wait",
                    {
                        "handle": handle,
                        "session_secret": opened.structured_content["session_secret"],
                        "wait_seconds": 0,
                    },
                )
                return sent.id, waited.structured_content["envelopes"]

        plain_id, plain = await wait_once()
        assert plain == []
        assert _state(store, plain_id) == "pending"

        # The same tool set with the messenger on carries them.
        await gateway.upsert_profile("default", ["work"], telegram=True, messenger=True)
        mail_id, mail = await wait_once()
        assert [item["envelope"]["id"] for item in mail] == [mail_id]
        assert _state(store, mail_id) == "delivered"
    finally:
        await gateway.aclose()


async def test_a_wait_in_flight_stops_reading_mail_once_the_messenger_is_off(
    service: TelegramService,
    messenger: MessengerService,
    directory: DirectoryService,
    store: MessengerStore,
) -> None:
    """Issue #1193: a wait call holds its request open, and the owner
    switches the tool set's messenger off meanwhile. The wait already in
    progress must not read the session's mail after that: the profile is
    asked again before every inbox read. Through the real gateway assembly
    and a real rebuild of the profile."""
    gateway = DynamicGateway(
        GatewayConfig(
            vaults=[VAULT],
            profiles=[
                ProfileConfig(path="default", vaults=["work"], telegram=True, messenger=True)
            ],
        ),
        {"work": FakeVaultService()},
        directory_service=directory,
        messenger_service=messenger,
        telegram_service=service,
    )
    await gateway.start()
    try:
        sender = await _agent(directory)
        async with Client(gateway.profile_servers["default"]) as client:
            opened = await client.call_tool("telegram_channel_open", {"name": "laptop"})
            handle = opened.structured_content["handle"]
            args = {
                "handle": handle,
                "session_secret": opened.structured_content["session_secret"],
            }
            await client.call_tool("telegram_channel_wait", {**args, "wait_seconds": 0})
            waiting = asyncio.create_task(
                client.call_tool("telegram_channel_wait", {**args, "wait_seconds": 30})
            )
            listener = _channels(service)._listeners[handle]
            for _ in range(500):
                if listener.waiting:
                    break
                await asyncio.sleep(0.01)
            assert listener.waiting, "the wait call never started waiting"
            await gateway.upsert_profile("default", ["work"], telegram=True, messenger=False)
            sent = await _send(messenger, sender, handle, "status?")
            waited = await asyncio.wait_for(waiting, 5)
        assert waited.structured_content["envelopes"] == []
        assert _state(store, sent.id) == "pending"
    finally:
        await gateway.aclose()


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


async def test_a_superseded_session_waits_for_room_for_the_rest_of_its_mail(
    service: TelegramService,
    messenger: MessengerService,
    directory: DirectoryService,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """#1260 item 4: the session had as many open envelopes as it may and one
    more waited; taken over, it was told so at once and the last envelope
    stayed behind. It hears it only when the inbox is handed over."""
    monkeypatch.setattr("palaia_hub.telegram.channels.MAX_OPEN_ENVELOPES", 2)
    old = await _open(service)
    sender = await _agent(directory)
    sent = [await _send(messenger, sender, old.handle, f"n{i}") for i in range(3)]
    held = [e.envelope.id for e in (await _wait(service, old)).envelopes]
    assert held == [sent[0].id, sent[1].id]
    await _open(service, takeover=True)

    batch = await _wait(service, old, pushed=held)
    assert batch.envelopes == [] and batch.superseded
    # Nor does it end in a tight loop: the call is held open.
    waiting = asyncio.create_task(_wait(service, old, wait_seconds=30, pushed=held))
    await asyncio.sleep(0.2)
    assert not waiting.done()
    waiting.cancel()
    with contextlib.suppress(asyncio.CancelledError):
        await waiting

    await messenger.ack(old.handle, old.session_secret, held[0])
    batch = await _wait(service, old, pushed=held)
    assert [e.envelope.id for e in batch.envelopes] == [sent[2].id]
    with pytest.raises(ChannelSupersededError):
        await _wait(service, old, pushed=[held[1], sent[2].id])


async def test_a_wait_says_which_pushed_envelopes_are_no_longer_open(
    service: TelegramService,
    messenger: MessengerService,
    directory: DirectoryService,
    store: MessengerStore,
) -> None:
    """#1260 item 5: the plugin kept naming expired envelopes; the hub's own
    inbox says which are gone."""
    opened = await _open(service)
    sender = await _agent(directory)
    sent = [await _send(messenger, sender, opened.handle, f"n{i}") for i in range(3)]
    held = [e.id for e in sent]
    await _wait(service, opened)
    store._conn.execute("UPDATE messenger_envelopes SET expires_at = 1 WHERE id = ?", (held[0],))
    await messenger.ack(opened.handle, opened.session_secret, held[1])
    batch = await _wait(service, opened, pushed=held)
    # A set to the plugin: the order says nothing.
    assert sorted(batch.closed) == sorted(held[:2])
    assert batch.envelopes == [] and not batch.superseded
