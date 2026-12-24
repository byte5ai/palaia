"""Claude Code channel sessions (issue #494): a ``kind: session`` route hands
a Telegram message to a live Claude Code session instead of a mailbox.

**What a channel is on the Claude Code side.** Claude Code's channels
(``claude --channels``, a research preview) are MCP servers that declare the
``claude/channel`` capability and push ``notifications/claude/channel`` into
an open session. Claude Code only registers a channel it spawned itself as a
local stdio process (code.claude.com/docs/en/channels-reference, "Overview"
and "What you need"), so the hub cannot be one over HTTP. The palaia-channel
plugin (``v3/clients/channel/``) is the local half: Claude Code starts it,
it opens a channel here over the profile's ordinary MCP endpoint, waits for
messages with :meth:`SessionChannels.wait`, and pushes each one into the
session. Replies go back through ``telegram_reply`` — the same tool, and so
the same per-profile grant, as every other send.

**A profile and a name, not a handle, are what a route points at.** Opening
a channel registers the session in the SPEC-402 directory (platform
``claude-code``, capability ``telegram-channel:<name>``), so it shows up
wherever sessions do and its handle and session secret authenticate every
later call. A handle is minted anew on every registration, though, and a
Claude Code session is restarted all the time; ``config.yaml`` can only hold
something stable. So a route names the MCP *profile* and the *channel*, and
the session of that profile holding that name receives: a restarted session
takes its route back by opening the same name once the old one stopped
listening, and the old one is told it was superseded. While a session is
listening, another opening of the name is refused unless it asks to take
over (issue #1094). A session of another profile opening the same name
neither displaces it nor receives its messages — each profile has its own
names.

The directory stores which profile opened a channel session and under
which name, in the same transaction as the registration and out of reach
of any MCP tool (:meth:`~palaia_hub.directory.store.DirectoryStore.
channel_binding`). That record, not the caller, decides after a hub restart
which profile and name a session belongs to, and whether a handle is a
channel session at all.

**Live only, and no store.** A message is handed over only while its session
is listening — a wait call in flight, or one that ended a few seconds ago
(:data:`LISTEN_GRACE_SECONDS`, the gap between two waits). With nobody
listening, delivery fails and the dashboard's recent list says so; nothing
is kept for later. The per-session queue only bridges that gap and is
bounded (:data:`QUEUE_LIMIT`). ADR-006's "no message store" holds: the text
lives in memory for the seconds between a route matching and the session
taking it, the same as a messenger delivery in flight.

**Receiving needs the send grant.** A channel is two-way — Claude reads the
message and answers in the same chat — so the session's profile must hold a
``telegram.grants`` entry covering the chat before the message is handed
over. A chat it could not answer is refused at delivery, by name, instead of
reaching a session that will fail on the reply. The grant is checked again
when the session takes the message, so one revoked in between is not
handed over.

**Messenger envelopes ride along (issue #1084).** A channel session is a
SPEC-402 session like any other, so other agents can send SPEC-403
envelopes to its handle. With a messenger (:class:`ChannelInbox`) wired in,
a wait call also collects the session's envelopes — exactly what
``messenger_check`` would hand it, marked delivered the same way and handed
again until acked. The messenger tells the channels when an envelope lands
(:meth:`~palaia_hub.messenger.service.MessengerService.watch`), so a wait in
progress returns at once. The envelopes stay in the messenger's own store:
the channel keeps none of them.

**A wait acknowledges nothing (issue #1125).** Claude Code does not confirm a
channel event, and drops it silently where it did not register the plugin
as a channel, so having pushed an envelope says nothing about Claude having
it. The plugin acknowledges an envelope through ``messenger_ack`` only when
Claude acts on it (answers it, or marks it read); until then it stays
``delivered``. Such an envelope is still unacked, so the messenger would hand
it over on every call: a wait ends early only for something new (a Telegram
message, an envelope not handed over before), and leaves out the envelopes
the plugin names as already pushed (``pushed``).

**Tool prompts go only where an approver may still answer (issue #1083).**
The plugin relays Claude Code's tool approvals through
``telegram_channel_prompt``: the session remembers, here, the chats people a
rule names as senders wrote from (at most :data:`MAX_RELAY_CHATS`), and a
prompt goes only to those of them whose rule *still* points at this channel
and names that person, and only from the session that holds the channel. A
takeover starts with an empty list; the old session sends nothing.

Import-light like the rest of the package: pydantic and the directory's and
messenger's pure-pydantic models, nothing that pulls fastmcp or httpx in.
"""

from __future__ import annotations

import asyncio
import contextlib
import logging
import time
from collections import deque
from collections.abc import Callable, Collection, Sequence
from dataclasses import dataclass, field
from typing import Any, Literal, Protocol

from pydantic import BaseModel, ConfigDict, Field

from ..directory.models import DirectoryError, SessionRecord
from ..messenger.models import CheckResult, Envelope, MessengerError, ThreadResult
from .models import (
    SESSION_NAME_RE,
    Attachment,
    InboundMessage,
    NotPermittedError,
    TelegramError,
)

logger = logging.getLogger("palaia_hub.telegram.channels")

#: The directory capability a channel session registers with. The suffix is
#: the channel name, so ``directory_query(capability=...)`` finds it too.
CHANNEL_CAPABILITY_PREFIX = "telegram-channel:"

#: What a channel session reports as its platform and agent kind in the
#: directory (SPEC-402's open enum).
CHANNEL_PLATFORM = "claude-code"
CHANNEL_AGENT_KIND = "telegram-channel"

#: How long one wait call holds the request open when nothing arrives, by
#: default and at most. Under the 60-second read timeouts most proxies and
#: tunnels in front of a hub use, so a quiet chat never looks like a hang.
DEFAULT_WAIT_SECONDS = 25.0
MAX_WAIT_SECONDS = 50.0

#: How long after a wait call ends its session still counts as listening:
#: the gap between one wait returning and the plugin sending the next.
LISTEN_GRACE_SECONDS = 20.0

#: A session not heard from for this long is forgotten, with whatever was
#: still queued for it (logged). Its directory entry ages out on its own.
LISTENER_EXPIRY_SECONDS = 300.0

#: Messages one session may have waiting before delivery to it is refused.
QUEUE_LIMIT = 100

#: How many chats a session's tool prompts go to: the ones people the rule
#: names wrote from most recently (issue #1083).
MAX_RELAY_CHATS = 5

#: How many parts one tool prompt may have (each at most Telegram's 4096
#: characters): the plugin splits a long one.
MAX_PROMPT_PARTS = 8

#: How many messenger envelopes a channel session holds handed over but not
#: acknowledged at most (issue #1168): a wait hands over new ones only while
#: the ones the plugin names as pushed leave room, so the plugin never needs
#: to name more than this many — the most one wait call accepts.
MAX_OPEN_ENVELOPES = 500


class ChannelError(TelegramError):
    """A channel call the hub cannot serve. Every message names the fix and
    never quotes a Telegram message's text, so the dispatch path may show it
    on the dashboard as it is."""


class NoListenerError(ChannelError):
    """No live session holds the channel name a route points at."""


class ChannelSupersededError(ChannelError):
    """A newer session opened the same channel name; this one no longer
    receives anything."""


class ChannelSessionError(ChannelError):
    """The handle or session secret is wrong, or the session was not opened
    as a channel."""


class ChannelBusyError(ChannelError):
    """Another session of the same profile is listening on the name, and the
    opening did not ask to take it over (issue #1094)."""


class ChannelMessage(BaseModel):
    """One routed Telegram message, as the session receives it: the ids a
    reply needs, who wrote it, and what they wrote."""

    model_config = ConfigDict(extra="forbid")

    #: What a wait call hands over, next to :class:`ChannelEnvelope`.
    kind: Literal["telegram"] = "telegram"
    bot: str
    chat_id: int
    chat_type: str
    chat_title: str | None = None
    chat_username: str | None = None
    message_id: int
    sender_id: int | None = None
    sender_username: str | None = None
    sender_name: str | None = None
    text: str = ""
    attachments: list[Attachment] = Field(default_factory=list)
    date: float = 0.0
    reply_to_message_id: int | None = None
    edited: bool = False
    #: Issue #1083: the rule that delivered it names its senders, and this
    #: sender is one of them — so their answer may approve or deny the
    #: session's tool use. ``False`` for a rule open to everyone in the chat.
    approver: bool = False

    @classmethod
    def from_inbound(cls, message: InboundMessage) -> ChannelMessage:
        return cls(
            bot=message.bot,
            chat_id=message.chat_id,
            chat_type=message.chat_type,
            chat_title=message.chat_title,
            chat_username=message.chat_username,
            message_id=message.message_id,
            sender_id=message.sender_id,
            sender_username=message.sender_username,
            sender_name=message.sender_name,
            text=message.text,
            attachments=list(message.attachments),
            date=message.date,
            reply_to_message_id=message.reply_to_message_id,
            edited=message.edited,
        )


class ChannelOpened(BaseModel):
    """``telegram_channel_open``'s result. The secret is shown here once."""

    model_config = ConfigDict(extra="forbid")

    name: str
    handle: str
    session_secret: str
    #: Older sessions this open took the channel name from.
    superseded: list[str] = Field(default_factory=list)


class ChannelEnvelope(BaseModel):
    """One messenger envelope addressed to the channel session (issue
    #1084), as a wait call hands it over."""

    model_config = ConfigDict(extra="forbid")

    kind: Literal["messenger"] = "messenger"
    envelope: Envelope
    #: The id of the envelope the conversation started with — the envelope's
    #: own id when it answers nothing.
    thread: str
    #: An earlier wait call already handed it over, and it was not acked.
    redelivered: bool = False


class ChannelBatch(BaseModel):
    """``telegram_channel_wait``'s result: what arrived, oldest first —
    empty when the wait ran out with nothing to hand over."""

    model_config = ConfigDict(extra="forbid")

    name: str
    handle: str
    messages: list[ChannelMessage] = Field(default_factory=list)
    #: Messenger envelopes for this session not acked yet (issue #1084),
    #: without the ones the plugin said it already pushed (issue #1125).
    envelopes: list[ChannelEnvelope] = Field(default_factory=list)
    #: The ids the plugin named as pushed that are no longer open in the
    #: inbox (acknowledged or expired): it stops naming them (issue #1260).
    closed: list[str] = Field(default_factory=list)
    #: A newer session holds the channel; this one only still gets the
    #: envelopes left in its own inbox (issue #1260).
    superseded: bool = False


class ChannelInfo(BaseModel):
    """``telegram_channel_info``'s result (issue #1083): what the rules
    pointing at one channel name of the caller's profile say."""

    model_config = ConfigDict(extra="forbid")

    name: str
    #: How many ``kind: session`` rules point at this name.
    routes: int = 0
    #: Whether one of them names its senders — then only those people
    #: reach the session through it, and the plugin may relay Claude
    #: Code's tool approvals to them.
    permission_relay: bool = False


class RelayDelivery(BaseModel):
    """One chat a tool prompt reached: the last part's message id, so the
    plugin counts only an answer written after it."""

    model_config = ConfigDict(extra="forbid")

    bot: str
    chat_id: int
    message_id: int


class ChannelPrompted(BaseModel):
    """``telegram_channel_prompt``'s result (issue #1083): the chats the
    prompt reached. Empty when no approver may answer it now."""

    model_config = ConfigDict(extra="forbid")

    name: str
    sent: list[RelayDelivery] = Field(default_factory=list)
    #: Chats an approver wrote from that no longer qualify (their rule no
    #: longer points here or no longer names them) or could not be reached.
    skipped: int = 0


@dataclass(frozen=True)
class RelayChat:
    """A chat a sender the rule names wrote from, and who."""

    bot: str
    chat_id: int
    chat_username: str | None
    senders: frozenset[int]


@dataclass(frozen=True)
class RelayRecipients:
    """Where the session holding channel ``name`` of ``profile`` may relay
    a tool prompt, before the rules are checked again."""

    profile: str
    name: str
    chats: tuple[RelayChat, ...]


class ChannelSessionInfo(BaseModel):
    """One open channel, as the dashboard lists it. No secret, no text."""

    model_config = ConfigDict(extra="forbid")

    name: str
    handle: str
    profile: str
    host: str = ""
    scope: str = ""
    opened_at: float
    last_seen_at: float
    #: Whether a route naming this channel would deliver right now.
    listening: bool
    queued: int = 0


class SessionDirectory(Protocol):
    """What channels need of the SPEC-402 directory — the subset of
    :class:`palaia_hub.directory.service.DirectoryService` they call."""

    async def register(
        self,
        *,
        scope: str = "",
        host: str = "",
        platform: str = "",
        agent_kind: str = "",
        model: str = "",
        capabilities: Sequence[str] = (),
        ttl_seconds: float = ...,
        channel: tuple[str, str] | None = None,
    ) -> Any: ...

    async def heartbeat(self, handle: str, session_secret: str) -> Any: ...

    async def deregister(self, handle: str, session_secret: str) -> Any: ...

    async def channel_binding(self, handle: str) -> tuple[str, str] | None: ...


class ChannelInbox(Protocol):
    """What channels need of the SPEC-403 messenger (issue #1084) — the
    subset of :class:`palaia_hub.messenger.service.MessengerService` they
    call, with the channel session's own handle and secret."""

    async def check(self, handle: str, session_secret: str) -> CheckResult: ...

    async def thread(self, handle: str, session_secret: str, envelope_id: str) -> ThreadResult: ...

    def watch(self, watcher: Callable[[str], None]) -> None: ...


def channel_name(name: str) -> str:
    """``name`` checked as a channel name — the same rule a route's
    ``session`` field follows, so a plugin can never open a name no route
    could ever point at."""
    text = (name or "").strip()
    if not SESSION_NAME_RE.match(text):
        raise ChannelError(
            f"{name!r} is not a usable channel name. Fix: use 1-64 lowercase "
            "letters, digits, '_' or '-', starting with a letter or digit — the "
            "same name the Telegram route's `session` field holds."
        )
    return text


#: Whether a profile's current Telegram grant lets it receive (and so
#: answer) a message — asked at delivery and again at hand-over.
MayReceive = Callable[[str, ChannelMessage], bool]

#: What the rule that routes a message says about its sender now (issue
#: #1083), for the session of a profile holding a channel name, asked as
#: ``approver_of(profile, name, message)``: ``None`` — the rule names its
#: senders and this one is not among them, so the message is not handed
#: over; ``True`` — it is, and the rule is a ``kind: session`` rule pointing
#: at that profile's channel, so they may answer the session's permission
#: prompts; ``False`` — the rule is open to everyone in the chat, or
#: delivers somewhere else (issue #1166). Asked at delivery and again at
#: hand-over.
ApproverOf = Callable[[str, str, ChannelMessage], bool | None]


def _open_to_all(profile: str, name: str, message: ChannelMessage) -> bool | None:
    return False


@dataclass
class _Listener:
    name: str
    handle: str
    profile: str
    host: str
    scope: str
    opened_at: float
    last_seen_at: float
    queue: deque[ChannelMessage] = field(default_factory=deque)
    arrived: asyncio.Event = field(default_factory=asyncio.Event)
    waiting: int = 0
    #: Whether the session ever asked for its messages. One that opened the
    #: channel and never waited is not listening (issue #1094).
    waited: bool = False
    superseded: bool = False
    #: ``(bot, chat_id)`` → the chat an approver wrote from, newest last
    #: (issue #1083). This session's own: a takeover starts empty.
    relay_chats: dict[tuple[str, int], RelayChat] = field(default_factory=dict)
    #: Ids of the envelopes a wait handed to this session that are not acked
    #: yet (issue #1168): only these count as redelivered. One the messenger
    #: marked delivered but a wait held back for lack of room is still news.
    handed: set[str] = field(default_factory=set)

    def remember_approver(self, message: ChannelMessage) -> None:
        if message.sender_id is None:
            return
        key = (message.bot, message.chat_id)
        known = self.relay_chats.pop(key, None)
        senders = (known.senders if known is not None else frozenset()) | {message.sender_id}
        self.relay_chats[key] = RelayChat(
            bot=message.bot,
            chat_id=message.chat_id,
            chat_username=message.chat_username,
            senders=senders,
        )
        while len(self.relay_chats) > MAX_RELAY_CHATS:
            del self.relay_chats[next(iter(self.relay_chats))]


@dataclass
class _Mail:
    """One look into a channel session's messenger inbox."""

    envelopes: list[ChannelEnvelope] = field(default_factory=list)
    #: Whether envelopes stay behind because the session has as many open
    #: ones as it may (:data:`MAX_OPEN_ENVELOPES`): nothing handed over then
    #: does not mean the inbox is empty (issue #1260).
    held_back: bool = False
    #: Ids named as pushed that are not open any more.
    closed: list[str] = field(default_factory=list)


class SessionChannels:
    """Every open channel on this hub, in memory.

    Args:
        directory: the SPEC-402 session directory the channels register in.
        may_receive: whether a profile's current grant covers a message's
            bot and chat (:data:`MayReceive`).
        now: the hub clock, unix seconds (injectable for tests).
        grace_seconds: see :data:`LISTEN_GRACE_SECONDS`.
        approver_of: what the routing rule says about a message's sender
            (:data:`ApproverOf`).
        inbox: the messenger, so a wait call also hands over the session's
            envelopes (issue #1084). ``None`` — Telegram messages only.
    """

    def __init__(
        self,
        directory: SessionDirectory,
        *,
        may_receive: MayReceive,
        now: Callable[[], float] = time.time,
        grace_seconds: float = LISTEN_GRACE_SECONDS,
        approver_of: ApproverOf = _open_to_all,
        inbox: ChannelInbox | None = None,
    ) -> None:
        self._directory = directory
        self._inbox = inbox
        if inbox is not None:
            inbox.watch(self._envelope_arrived)
        self._may_receive = may_receive
        self._approver_of = approver_of
        self._now = now
        self._grace = grace_seconds
        self._listeners: dict[str, _Listener] = {}

    # ------------------------------------------------------------- lifecycle

    def _listening(self, listener: _Listener, now: float) -> bool:
        """A wait is in flight, or one ended less than the grace period ago.
        The grace starts with the first real wait, not with the opening: a
        client that opens and exits before it waits never listened, and
        messages must not be queued for it (issue #1094)."""
        if listener.superseded:
            return False
        if listener.waiting > 0:
            return True
        return listener.waited and now - listener.last_seen_at <= self._grace

    def _prune(self, now: float) -> None:
        for handle, listener in list(self._listeners.items()):
            if listener.waiting > 0 or now - listener.last_seen_at <= LISTENER_EXPIRY_SECONDS:
                continue
            if listener.queue:
                logger.warning(
                    "telegram channel %r: session %s stopped listening with %d "
                    "message(s) not yet taken; they are dropped",
                    listener.name,
                    handle,
                    len(listener.queue),
                )
            del self._listeners[handle]

    def _attach(self, listener: _Listener) -> list[str]:
        """Add ``listener``; the newest opening of a name *by the same
        profile* holds it. Another profile's session on the same name is
        left alone. Returns the handles this one superseded."""
        superseded: list[str] = []
        for other in self._listeners.values():
            if other.name != listener.name or other.profile != listener.profile or other.superseded:
                continue
            if other.opened_at <= listener.opened_at:
                other.superseded = True
                other.arrived.set()
                superseded.append(other.handle)
            else:
                listener.superseded = True
        self._listeners[listener.handle] = listener
        return superseded

    def _holder(self, profile: str, name: str, now: float) -> _Listener | None:
        """The session of ``profile`` listening on ``name`` right now, if any."""
        live = [
            listener
            for listener in self._listeners.values()
            if listener.name == name
            and listener.profile == profile
            and self._listening(listener, now)
        ]
        return max(live, key=lambda entry: entry.opened_at) if live else None

    async def open(
        self,
        *,
        profile: str,
        name: str,
        scope: str = "",
        host: str = "",
        takeover: bool = False,
    ) -> ChannelOpened:
        """Register a session in the directory and open ``name`` for it.

        While another session of ``profile`` is listening on ``name``, the
        opening is refused with :class:`ChannelBusyError` unless
        ``takeover`` is set (issue #1094): a Claude Code session that did not
        register the plugin as a channel cannot tell, and must not take the
        name from one that did. A holder that stopped listening (it exited,
        or never waited) is superseded without asking, so a restarted
        session gets its route back on its own.
        """
        name = channel_name(name)
        now = self._now()
        self._prune(now)
        holder = self._holder(profile, name, now)
        if holder is not None and not takeover:
            where = f" on {holder.host}" if holder.host else ""
            raise ChannelBusyError(
                f"another Claude Code session{where} ({holder.scope or holder.handle}) is "
                f"listening on channel {name!r} for tool set {profile!r}, so this one "
                "did not take it over. Fix: end that session, and this one can open the "
                "channel; or open it with takeover set to take it over now."
            )
        result = await self._directory.register(
            scope=scope.strip() or f"Claude Code channel {name!r}",
            host=host.strip(),
            platform=CHANNEL_PLATFORM,
            agent_kind=CHANNEL_AGENT_KIND,
            capabilities=[f"{CHANNEL_CAPABILITY_PREFIX}{name}"],
            channel=(profile, name),
        )
        session: SessionRecord = result.session
        now = self._now()
        superseded = self._attach(
            _Listener(
                name=name,
                handle=session.handle,
                profile=profile,
                host=session.host,
                scope=session.scope,
                opened_at=now,
                last_seen_at=now,
            )
        )
        for handle in superseded:
            logger.info(
                "telegram channel %r: session %s took it over from %s", name, session.handle, handle
            )
        return ChannelOpened(
            name=name,
            handle=session.handle,
            session_secret=str(result.session_secret),
            superseded=superseded,
        )

    async def _binding(self, profile: str, handle: str) -> tuple[str, str]:
        """The ``(profile, name)`` the directory recorded when ``handle``
        was opened as a channel — refused for any other session, and for a
        caller on another profile."""
        binding = await self._directory.channel_binding(handle)
        if binding is None:
            raise ChannelSessionError(
                f"session {handle!r} is not an open Telegram channel session. Fix: "
                "open one with telegram_channel_open."
            )
        if binding[0] != profile:
            raise NotPermittedError(
                f"channel session {handle!r} was opened through tool set "
                f"{binding[0]!r}, not {profile!r}; it can only be used "
                "through the tool set that opened it."
            )
        return binding

    async def _verified(self, profile: str, handle: str, secret: str) -> _Listener:
        try:
            heartbeat = await self._directory.heartbeat(handle, secret)
        except DirectoryError as exc:
            raise ChannelSessionError(
                f"session {handle!r} is not a registered channel session ({exc}). "
                "Fix: open the channel again with telegram_channel_open."
            ) from None
        owner, name = await self._binding(profile, handle)
        listener = self._listeners.get(handle)
        if listener is None:
            # The hub restarted (or forgot an idle session) while the
            # directory kept the registration: re-attach it under the
            # profile and name it was opened with, ordered by when it
            # registered.
            record: SessionRecord = heartbeat.session
            listener = _Listener(
                name=name,
                handle=handle,
                profile=owner,
                host=record.host,
                scope=record.scope,
                opened_at=record.registered_at,
                last_seen_at=self._now(),
            )
            self._attach(listener)
        return listener

    def _superseded(self, listener: _Listener) -> ChannelSupersededError:
        self._listeners.pop(listener.handle, None)
        return ChannelSupersededError(
            f"channel {listener.name!r} was opened by a newer session, which now "
            "receives its messages; this session no longer does. Fix: close this "
            "one, or give the sessions different channel names."
        )

    def _envelope_arrived(self, handle: str) -> None:
        """The messenger's word that an envelope landed in ``handle``'s
        inbox: end that session's wait, if it is a channel session."""
        listener = self._listeners.get(handle)
        if listener is not None:
            listener.arrived.set()

    async def _mail(self, listener: _Listener, secret: str, pushed: Collection[str]) -> _Mail:
        """The session's envelopes not acked yet, as ``messenger_check``
        hands them over — new ones marked delivered, the ones handed over
        before flagged redelivered — except the ones the plugin already
        pushed, and no more than leaves the session at most
        :data:`MAX_OPEN_ENVELOPES` open ones (issue #1168): the rest wait,
        oldest first, until Claude acknowledged some."""
        if self._inbox is None:
            return _Mail()
        handle = listener.handle
        try:
            result = await self._inbox.check(handle, secret)
        except MessengerError as exc:
            logger.warning(
                "channel session %s: could not read its messenger inbox: %s", handle, exc
            )
            return _Mail()
        unacked = {envelope.id for envelope in result.envelopes}
        listener.handed &= unacked
        held = frozenset(pushed)
        room = MAX_OPEN_ENVELOPES - len(unacked & held)
        mail = _Mail(closed=[id_ for id_ in pushed if id_ not in unacked])
        for envelope in result.envelopes:
            if envelope.id in held:
                continue
            if len(mail.envelopes) >= room:
                mail.held_back = True
                break
            thread = envelope.id
            if envelope.reply_to:
                try:
                    thread = (await self._inbox.thread(handle, secret, envelope.id)).root_id
                except MessengerError:
                    thread = envelope.reply_to
            mail.envelopes.append(
                ChannelEnvelope(
                    envelope=envelope, thread=thread, redelivered=envelope.id in listener.handed
                )
            )
        listener.handed.update(item.envelope.id for item in mail.envelopes)
        return mail

    async def wait(
        self,
        *,
        profile: str,
        handle: str,
        session_secret: str,
        wait_seconds: float = DEFAULT_WAIT_SECONDS,
        envelopes: bool | Callable[[], bool] = False,
        pushed: Collection[str] = (),
    ) -> ChannelBatch:
        """Hand over what arrived for this session, waiting up to
        ``wait_seconds`` for something new when nothing new has come yet.
        Also keeps the session's directory entry fresh.

        With ``envelopes`` set (the caller may read its own messenger mail),
        the session's messenger envelopes come along (issue #1084), except
        the ones named in ``pushed``: the plugin already pushed them into
        Claude Code and acknowledges them once Claude acts on them
        (issue #1125). Only news — a Telegram message, or an envelope no
        earlier call handed over — ends the wait early; an envelope handed
        over before but not named in ``pushed`` (its answer was lost) comes
        along with the batch. A superseded session is told so only once no
        envelope is left that the plugin did not name in ``pushed``
        (issue #1167); while some are held back for lack of room, it keeps
        waiting for Claude to make some (issue #1260). ``envelopes`` may be a
        callable: it is asked before every inbox read, so a wait in flight
        stops reading mail once the profile's messenger is switched off
        (issue #1193).
        """
        listener = await self._verified(profile, handle, session_secret)
        # In the order named: the answer lists the closed ones the same way.
        held = tuple(dict.fromkeys(pushed))

        async def collect() -> _Mail:
            allowed = envelopes() if callable(envelopes) else envelopes
            return await self._mail(listener, session_secret, held) if allowed else _Mail()

        def news(mail: _Mail) -> bool:
            return any(not item.redelivered for item in mail.envelopes)

        async def pause() -> None:
            listener.waiting += 1
            try:
                with contextlib.suppress(TimeoutError):
                    await asyncio.wait_for(listener.arrived.wait(), timeout)
            finally:
                listener.waiting -= 1
                listener.last_seen_at = self._now()

        timeout = min(max(float(wait_seconds), 0.0), MAX_WAIT_SECONDS)
        if listener.superseded and not listener.queue:
            # Envelopes addressed to this session's handle are still its own:
            # handed over first, then the session hears it was superseded.
            # Every one the plugin did not name as pushed counts, handed
            # over before or not: an earlier answer may have been lost on
            # the way, and nothing else would ever bring it (issue #1167).
            listener.arrived.clear()
            mail = await collect()
            if mail.held_back and not mail.envelopes and timeout > 0:
                await pause()
                mail = await collect()
            if not mail.envelopes and not mail.held_back:
                raise self._superseded(listener)
            listener.last_seen_at = self._now()
            return ChannelBatch(
                name=listener.name,
                handle=handle,
                envelopes=mail.envelopes,
                closed=mail.closed,
                superseded=True,
            )
        listener.waited = True
        # Cleared before the inbox is read, so an envelope that lands while
        # it is being read still ends the wait below.
        listener.arrived.clear()
        mail = await collect()
        if not listener.queue and not news(mail) and not listener.superseded and timeout > 0:
            await pause()
            # Also when superseded meanwhile: an envelope may have landed in
            # the same moment.
            mail = await collect()
        else:
            listener.last_seen_at = self._now()
        if listener.superseded and not listener.queue and not mail.envelopes and not mail.held_back:
            raise self._superseded(listener)
        queued = list(listener.queue)
        listener.queue.clear()
        # The grant, or the rule's senders, may have been narrowed since the
        # message was queued. A queued message never gains an approval right
        # it did not have when it was queued, nor keeps one the rule routing
        # its chat now does not give this channel (issue #1166).
        messages = []
        for message in queued:
            now_approver = self._approver_of(listener.profile, listener.name, message)
            if now_approver is None or not self._may_receive(listener.profile, message):
                continue
            approver = message.approver and now_approver
            if approver:
                listener.remember_approver(message)
            messages.append(message.model_copy(update={"approver": approver}))
        if len(messages) < len(queued):
            logger.warning(
                "telegram channel %r: %d queued message(s) not handed to session %s; "
                "its tool set %r may no longer answer in their chat, or their rule "
                "no longer lists the sender",
                listener.name,
                len(queued) - len(messages),
                handle,
                listener.profile,
            )
        return ChannelBatch(
            name=listener.name,
            handle=handle,
            messages=messages,
            envelopes=mail.envelopes,
            closed=mail.closed,
            superseded=listener.superseded,
        )

    async def relay_recipients(
        self, *, profile: str, handle: str, session_secret: str
    ) -> RelayRecipients:
        """The chats the session's tool prompts may go to (issue #1083):
        where people the rule names wrote from, newest last — only for the
        session that holds its channel name now.

        Raises:
            ChannelSupersededError: another session took the name over; its
                approvers answer that session's prompts, not this one's.
        """
        listener = await self._verified(profile, handle, session_secret)
        if listener.superseded:
            raise ChannelSupersededError(
                f"channel {listener.name!r} was opened by a newer session, so this "
                "session's tool approvals are not sent to Telegram. Fix: answer them "
                "in the terminal, or take the channel back with take_over_channel."
            )
        return RelayRecipients(
            profile=listener.profile,
            name=listener.name,
            chats=tuple(listener.relay_chats.values()),
        )

    def holds(self, *, profile: str, handle: str) -> bool:
        """Whether session ``handle`` of ``profile`` still holds its channel
        name right now — asked again before every part of a tool prompt
        (issue #1192), after :meth:`relay_recipients` authenticated it."""
        listener = self._listeners.get(handle)
        return listener is not None and listener.profile == profile and not listener.superseded

    async def close(self, *, profile: str, handle: str, session_secret: str) -> bool:
        """Close the channel and deregister the session — only a session
        opened as a channel, and only through the profile that opened it.
        Envelopes it was handed but Claude did not act on stay delivered,
        not acknowledged (issue #1125)."""
        await self._binding(profile, handle)
        try:
            result = await self._directory.deregister(handle, session_secret)
        except DirectoryError as exc:
            raise ChannelSessionError(f"session {handle!r} could not be closed ({exc}).") from None
        dropped = self._listeners.pop(handle, None)
        if dropped is not None:
            dropped.superseded = True
            dropped.arrived.set()
        return bool(getattr(result, "deregistered", True))

    # -------------------------------------------------------------- delivery

    def deliver(self, profile: str, name: str, message: InboundMessage) -> str:
        """Queue ``message`` for the session of ``profile`` holding ``name``.

        Raises:
            NoListenerError: no session of ``profile`` is listening on ``name``.
            NotPermittedError: the listening session's profile may not send to
                this chat, so it could not answer.
            ChannelError: the session has :data:`QUEUE_LIMIT` messages it has
                not taken yet.
        """
        now = self._now()
        self._prune(now)
        listener = self._holder(profile, name, now)
        if listener is None:
            raise NoListenerError(
                f"no Claude Code session of tool set {profile!r} is listening "
                f"on channel {name!r} right now. Fix: start Claude Code with the "
                f"palaia-channel plugin, an access key for that tool set and "
                f"PALAIA_CHANNEL={name}; messages that arrive while none is "
                "listening are not kept."
            )
        received = ChannelMessage.from_inbound(message)
        received.approver = self._approver_of(listener.profile, name, received) is True
        if not self._may_receive(listener.profile, received):
            raise NotPermittedError(
                f"the session listening on channel {name!r} uses tool set "
                f"{listener.profile!r}, whose Telegram grant does not cover bot "
                f"{message.bot!r} and chat {message.chat_ref}. A channel answers "
                "in the same chat, so its tool set needs that grant. Fix: add the "
                "chat to the tool set's grant under Who may send."
            )
        if len(listener.queue) >= QUEUE_LIMIT:
            raise ChannelError(
                f"the session on channel {name!r} has {QUEUE_LIMIT} messages it "
                "has not taken yet, so this one was refused. Fix: check that the "
                "Claude Code session is still running."
            )
        listener.queue.append(received)
        listener.arrived.set()
        return f"handed to Claude Code session {listener.handle} on channel {name!r}"

    # ------------------------------------------------------------- dashboard

    def sessions(self) -> list[ChannelSessionInfo]:
        """Every open channel, newest first — for the dashboard."""
        now = self._now()
        self._prune(now)
        rows = [
            ChannelSessionInfo(
                name=listener.name,
                handle=listener.handle,
                profile=listener.profile,
                host=listener.host,
                scope=listener.scope,
                opened_at=listener.opened_at,
                last_seen_at=listener.last_seen_at,
                listening=self._listening(listener, now),
                queued=len(listener.queue),
            )
            for listener in self._listeners.values()
            if not listener.superseded
        ]
        return sorted(rows, key=lambda row: row.opened_at, reverse=True)


__all__ = [
    "CHANNEL_AGENT_KIND",
    "CHANNEL_CAPABILITY_PREFIX",
    "CHANNEL_PLATFORM",
    "DEFAULT_WAIT_SECONDS",
    "LISTENER_EXPIRY_SECONDS",
    "LISTEN_GRACE_SECONDS",
    "MAX_OPEN_ENVELOPES",
    "MAX_PROMPT_PARTS",
    "MAX_RELAY_CHATS",
    "MAX_WAIT_SECONDS",
    "ApproverOf",
    "MayReceive",
    "QUEUE_LIMIT",
    "ChannelBatch",
    "ChannelBusyError",
    "ChannelEnvelope",
    "ChannelError",
    "ChannelInbox",
    "ChannelInfo",
    "ChannelMessage",
    "ChannelOpened",
    "ChannelPrompted",
    "ChannelSessionError",
    "ChannelSessionInfo",
    "ChannelSupersededError",
    "NoListenerError",
    "RelayChat",
    "RelayDelivery",
    "RelayRecipients",
    "SessionChannels",
    "SessionDirectory",
    "channel_name",
]
