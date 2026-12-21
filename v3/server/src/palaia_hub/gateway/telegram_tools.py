"""The Telegram tool family as a mountable FastMCP server (issue #411).

Five tools — ``telegram_list_chats``, ``telegram_send``, ``telegram_reply``,
``telegram_edit``, ``telegram_delete`` — following the patterns the stash and
messenger families established (consistency beats invention, as
:mod:`palaia_hub.gateway.stash_tools` puts it), plus the channel tools
the palaia-channel plugin for Claude Code calls (issue #494):
``telegram_channel_open``, ``telegram_channel_wait``,
``telegram_channel_close``, ``telegram_channel_info`` and
``telegram_channel_prompt`` (issue #1083) — see
:mod:`palaia_hub.telegram.channels`.

- **Behavior annotations** on every tool, so a client can tell a read from a
  send without reading prose.
- **Alias absorption**: ``bot`` also accepts ``bot_key``; ``chat`` also
  accepts ``chat_id``/``channel``; ``text`` also accepts ``message``/``body``.
  The published schema still shows only the canonical name.
- **Dual text/json output**: a human-readable ``content`` string alongside
  the structured payload.
- **Its own IDENTITY line**, opening every description: this family talks to
  *people*, on their phones, and a model should know that before it composes
  anything.

**Built per profile, and the profile is an argument, not a lookup.** Every
tool here closes over the ``profile`` path this server was built for and
passes it into the service, which refuses anything the profile's
:class:`~palaia_hub.telegram.models.TelegramGrant` does not cover. There is
no ambient "who is calling" — a mis-mounted server can only ever send as the
profile it was built for.

**No tool reads inbound traffic.** Deliberate, and recorded as an ADR
(``v3/decisions/006-telegram-reading-surface.md``): inbound messages reach
agents through the routing table's destinations — a messenger envelope, a
vault ``inbox/`` note, a hub event, or a Claude Code session's channel — not
through a polling tool. ``telegram_channel_wait`` is that last destination's
delivery, not a reading tool: it hands over only what a ``kind: session``
route sent to the calling session, while it is listening, and nothing a
chat said before (ADR-006's addendum). See the ADR for why an MCP App
channel view was considered and deferred rather than quietly skipped
(MASTERPLAN §4 rule 8).
"""

from __future__ import annotations

from collections.abc import Callable
from dataclasses import dataclass
from typing import Annotated, Any

from fastmcp import FastMCP
from fastmcp.server.auth import AuthProvider
from fastmcp.tools.base import ToolResult
from mcp.types import ToolAnnotations
from pydantic import AliasChoices, Field
from starlette.types import ASGIApp

from ..auth.enforcement import missing_messenger_scope_error, missing_telegram_scope_error
from ..telegram.channels import (
    DEFAULT_WAIT_SECONDS,
    MAX_OPEN_ENVELOPES,
    MAX_PROMPT_PARTS,
    MAX_WAIT_SECONDS,
    ChannelBusyError,
    ChannelSessionError,
    ChannelSupersededError,
)
from ..telegram.models import ChatInfo, TelegramError
from ..telegram.service import TelegramService

TELEGRAM_TOOL_ACTIONS: tuple[str, ...] = (
    "telegram_list_chats",
    "telegram_send",
    "telegram_reply",
    "telegram_edit",
    "telegram_delete",
    "telegram_channel_open",
    "telegram_channel_wait",
    "telegram_channel_close",
    "telegram_channel_info",
    "telegram_channel_prompt",
)

#: How many envelope ids one wait call names as already pushed: the most
#: unacknowledged envelopes a channel session holds (issue #1168).
MAX_PUSHED = MAX_OPEN_ENVELOPES

PushedParam = Annotated[
    list[str] | None,
    Field(
        max_length=MAX_PUSHED,
        description=(
            "Messenger envelope ids an earlier wait handed over that the plugin "
            "already pushed into the session and Claude has not acknowledged "
            "yet: left out of the batch."
        ),
    ),
]


#: Opens every channel tool's description: these are the plugin's,
#: not a model's, and a model reading the tool list should know that first.
CHANNEL_TOOL_NOTE = (
    "For the palaia-channel plugin, the local helper that connects a Claude "
    "Code session to Telegram through this hub (claude --channels). A model "
    "never needs to call this: in a session started with that plugin, "
    "Telegram messages arrive on their own and replies go through "
    "telegram_reply."
)

TELEGRAM_IDENTITY = (
    "IDENTITY: this is the Telegram connector — a channel to actual people, "
    "on their phones, through bots this hub's owner configured. A message "
    "sent here is read by a human and cannot be unsent once they have seen "
    "it; write accordingly, and do not use it to talk to other agents (the "
    "messenger tools are for that). You can only address the bots and chats "
    "the owner granted this tool set; everything else is refused by name. "
    "Incoming messages are NOT read through these tools — they are routed by "
    "the owner's routing table to your messenger inbox, a vault inbox/ note, "
    "a hub event, or a Claude Code session started with the palaia-channel "
    "plugin."
)

BotParam = Annotated[
    str,
    Field(
        validation_alias=AliasChoices("bot", "bot_key"),
        description="The hub's own name for the bot to speak through (not its Telegram username).",
    ),
]
ChatParam = Annotated[
    str,
    Field(
        validation_alias=AliasChoices("chat", "chat_id", "channel"),
        description="The numeric chat id, or a public @name.",
    ),
]
TextParam = Annotated[
    str,
    Field(
        validation_alias=AliasChoices("text", "message", "body"),
        description="The message text. Plain text; at most 4096 characters.",
    ),
]
MessageIdParam = Annotated[
    int,
    Field(
        validation_alias=AliasChoices("message_id", "id"),
        description="The Telegram message id, as returned by telegram_send.",
    ),
]

HandleParam = Annotated[
    str,
    Field(
        validation_alias=AliasChoices("handle", "session_handle"),
        description="The handle telegram_channel_open returned.",
    ),
]
SecretParam = Annotated[
    str,
    Field(
        validation_alias=AliasChoices("session_secret", "secret"),
        description="The session secret telegram_channel_open returned.",
    ),
]


def _error_result(exc: TelegramError) -> ToolResult:
    return ToolResult(content=str(exc), is_error=True)


#: What a channel tool's refusal means, for the plugin to act on without
#: reading the sentence (issue #1094): ``busy`` — another session listens on
#: the name; ``superseded`` — a newer session took it; ``closed`` — the
#: session is gone, open the channel again.
_CHANNEL_REASONS: tuple[tuple[type[TelegramError], str], ...] = (
    (ChannelBusyError, "busy"),
    (ChannelSupersededError, "superseded"),
    (ChannelSessionError, "closed"),
)


def _channel_error_result(exc: TelegramError) -> ToolResult:
    for kind, reason in _CHANNEL_REASONS:
        if isinstance(exc, kind):
            return ToolResult(
                content=str(exc), structured_content={"reason": reason}, is_error=True
            )
    return _error_result(exc)


def _chats_summary(rows: list[ChatInfo]) -> str:
    if not rows:
        return (
            "no Telegram chats are reachable from this tool set — the owner has "
            "granted it none, or no bot is configured"
        )
    lines = [
        f"{row.bot}/{row.chat}"
        + (f" → {row.destination}" if row.destination else "")
        + ("" if row.can_send else " (read-only: sending not granted)")
        for row in rows
    ]
    return f"{len(rows)} Telegram chat(s):\n" + "\n".join(lines)


def build_telegram_server(
    service: TelegramService,
    *,
    profile: str,
    auth: AuthProvider | None = None,
    messenger: bool = False,
    messenger_now: Callable[[], bool] | None = None,
) -> FastMCP:
    """Build the Telegram tool family for one gateway profile.

    Args:
        service: the hub-wide connector.
        profile: the gateway profile path these tools send as. Every call is
            authorised against this profile's grant — see the module
            docstring.
        auth: the profile's token verifier, when it has one.
        messenger: whether the profile has the messenger on (issue #1084).
            Only then does ``telegram_channel_wait`` carry the session's
            messenger envelopes: a profile without it has no
            ``messenger_ack`` or ``messenger_send`` to act on them, and on a
            profile that checks no access key the scope check alone passes
            every call.
        messenger_now: whether the profile has the messenger on *now*. A
            wait call holds its request open for up to a minute, and the
            owner may switch the messenger off meanwhile; it is asked again
            before every inbox read (issue #1193). ``None`` — the flag at
            build time stands.
    """
    server = FastMCP(name="palaia-telegram", instructions=TELEGRAM_IDENTITY, auth=auth)

    def desc(detail: str) -> str:
        return f"{TELEGRAM_IDENTITY}\n\n{detail}"

    def scope_error(action: str) -> ToolResult | None:
        message = missing_telegram_scope_error(action)
        return ToolResult(content=message, is_error=True) if message else None

    @server.tool(
        name="telegram_list_chats",
        description=desc(
            "List every Telegram chat this tool set can see: which bot reaches "
            "it, where inbound traffic from it is routed, and whether this "
            "tool set may send there. Built from the hub's configuration — "
            "Telegram itself has no 'list my chats' call. Start here rather "
            "than guessing a chat id."
        ),
        annotations=ToolAnnotations(readOnlyHint=True, destructiveHint=False, idempotentHint=True),
    )
    async def telegram_list_chats() -> ToolResult:
        if (err := scope_error("telegram_list_chats")) is not None:
            return err
        rows = service.list_chats(profile)
        return ToolResult(
            content=_chats_summary(rows),
            structured_content={"chats": [r.model_dump() for r in rows]},
        )

    @server.tool(
        name="telegram_send",
        description=desc(
            "Send a text message to a chat through one of the bots this "
            "tool set may use. Returns the Telegram message id, which is what "
            "telegram_edit and telegram_delete take. Not idempotent: calling "
            "it twice sends two messages to a real person."
        ),
        annotations=ToolAnnotations(
            readOnlyHint=False, destructiveHint=False, idempotentHint=False, openWorldHint=True
        ),
    )
    async def telegram_send(bot: BotParam, chat: ChatParam, text: TextParam) -> ToolResult:
        if (err := scope_error("telegram_send")) is not None:
            return err
        try:
            sent = await service.send(profile=profile, bot=bot, chat=chat, text=text)
        except TelegramError as exc:
            return _error_result(exc)
        return ToolResult(
            content=f"sent message {sent.message_id} to chat {sent.chat_id} via bot {bot!r}",
            structured_content=sent,
        )

    @server.tool(
        name="telegram_reply",
        description=desc(
            "Reply to a specific message, threaded under it in the chat — the "
            "right tool when answering something a person sent, because they "
            "see your answer quoted under their own words. Same permissions "
            "as telegram_send."
        ),
        annotations=ToolAnnotations(
            readOnlyHint=False, destructiveHint=False, idempotentHint=False, openWorldHint=True
        ),
    )
    async def telegram_reply(
        bot: BotParam,
        chat: ChatParam,
        text: TextParam,
        reply_to_message_id: Annotated[
            int,
            Field(
                validation_alias=AliasChoices("reply_to_message_id", "reply_to", "in_reply_to"),
                description="The message id to thread this reply under.",
            ),
        ],
    ) -> ToolResult:
        if (err := scope_error("telegram_reply")) is not None:
            return err
        try:
            sent = await service.send(
                profile=profile,
                bot=bot,
                chat=chat,
                text=text,
                reply_to_message_id=reply_to_message_id,
            )
        except TelegramError as exc:
            return _error_result(exc)
        return ToolResult(
            content=(
                f"replied to message {reply_to_message_id} in chat {sent.chat_id} "
                f"as message {sent.message_id}"
            ),
            structured_content=sent,
        )

    @server.tool(
        name="telegram_edit",
        description=desc(
            "Replace the text of a message THIS tool set sent earlier in this "
            "hub's current run. Someone else's message — including another "
            "tool set's — is refused: editing those is group moderation, which "
            "this connector does not do."
        ),
        annotations=ToolAnnotations(
            readOnlyHint=False, destructiveHint=True, idempotentHint=True, openWorldHint=True
        ),
    )
    async def telegram_edit(
        bot: BotParam, chat: ChatParam, message_id: MessageIdParam, text: TextParam
    ) -> ToolResult:
        if (err := scope_error("telegram_edit")) is not None:
            return err
        try:
            sent = await service.edit(
                profile=profile, bot=bot, chat=chat, message_id=message_id, text=text
            )
        except TelegramError as exc:
            return _error_result(exc)
        return ToolResult(
            content=f"edited message {message_id} in chat {sent.chat_id}",
            structured_content=sent,
        )

    @server.tool(
        name="telegram_delete",
        description=desc(
            "Delete a message THIS tool set sent. Irreversible, and the person "
            "may already have read it — Telegram does not un-notify. Same "
            "ownership fence as telegram_edit."
        ),
        annotations=ToolAnnotations(
            readOnlyHint=False, destructiveHint=True, idempotentHint=True, openWorldHint=True
        ),
    )
    async def telegram_delete(
        bot: BotParam, chat: ChatParam, message_id: MessageIdParam
    ) -> ToolResult:
        if (err := scope_error("telegram_delete")) is not None:
            return err
        try:
            result = await service.delete(
                profile=profile, bot=bot, chat=chat, message_id=message_id
            )
        except TelegramError as exc:
            return _error_result(exc)
        text = (
            f"deleted message {message_id} in chat {result.chat_id}"
            if result.deleted
            else f"Telegram did not delete message {message_id} in chat {result.chat_id}"
        )
        return ToolResult(content=text, structured_content=result)

    def no_directory() -> ToolResult:
        return ToolResult(
            content=(
                "this hub has no session directory, so no Claude Code channel can be opened here."
            ),
            is_error=True,
        )

    @server.tool(
        name="telegram_channel_open",
        description=desc(
            f"{CHANNEL_TOOL_NOTE}\n\nOpen a channel: registers this session in "
            "the session directory and makes it the receiver for every route "
            "whose destination is this channel name. A session that held the "
            "name before stops receiving. Returns the handle and session secret "
            "the other channel tools take."
        ),
        annotations=ToolAnnotations(
            readOnlyHint=False, destructiveHint=False, idempotentHint=False
        ),
    )
    async def telegram_channel_open(
        name: Annotated[
            str,
            Field(
                validation_alias=AliasChoices("name", "channel"),
                description="The channel name the routes point at (their `session` field).",
            ),
        ],
        scope: Annotated[
            str, Field(description="What this session is working on, for the directory.")
        ] = "",
        host: Annotated[str, Field(description="The computer it runs on, for the directory.")] = "",
        takeover: Annotated[
            bool,
            Field(
                description=(
                    "Take the name from a session that is listening on it now. Only "
                    "on the person's explicit request."
                )
            ),
        ] = False,
    ) -> ToolResult:
        if (err := scope_error("telegram_channel_open")) is not None:
            return err
        channels = service.channels
        if channels is None:
            return no_directory()
        try:
            opened = await channels.open(
                profile=profile, name=name, scope=scope, host=host, takeover=takeover
            )
        except TelegramError as exc:
            return _channel_error_result(exc)
        taken = f"; took it over from {', '.join(opened.superseded)}" if opened.superseded else ""
        return ToolResult(
            content=f"opened channel {opened.name!r} as session {opened.handle}{taken}",
            structured_content=opened,
        )

    @server.tool(
        name="telegram_channel_wait",
        description=desc(
            f"{CHANNEL_TOOL_NOTE}\n\nHand over the Telegram messages routed to "
            "this channel since the last call, waiting up to wait_seconds for "
            "one when there are none yet. Only what a route sent while this "
            "session was listening — no history. With the messenger:read scope "
            "it also hands over the messenger envelopes sent to this session's "
            "handle that are not acked yet, as messenger_check would, except the "
            "ones named in pushed. It acknowledges nothing: messenger_ack does, "
            "once Claude has acted on an envelope."
        ),
        annotations=ToolAnnotations(
            readOnlyHint=False, destructiveHint=False, idempotentHint=False
        ),
    )
    async def telegram_channel_wait(
        handle: HandleParam,
        session_secret: SecretParam,
        wait_seconds: Annotated[
            float,
            Field(
                ge=0,
                le=MAX_WAIT_SECONDS,
                description="How long to wait for a message when none is waiting.",
            ),
        ] = DEFAULT_WAIT_SECONDS,
        pushed: PushedParam = None,
    ) -> ToolResult:
        if (err := scope_error("telegram_channel_wait")) is not None:
            return err
        # Issue #1084: the session's own messenger mail comes along where the
        # profile has the messenger on, and under the messenger's own scope —
        # reading it is messenger_check. Whether the profile still has it on
        # is asked before every inbox read, not once (issue #1193).
        scoped = messenger and missing_messenger_scope_error("messenger_check") is None

        def envelopes() -> bool:
            return scoped and (messenger_now is None or messenger_now())

        channels = service.channels
        if channels is None:
            return no_directory()
        try:
            batch = await channels.wait(
                profile=profile,
                handle=handle,
                session_secret=session_secret,
                wait_seconds=wait_seconds,
                envelopes=envelopes,
                pushed=pushed or (),
            )
        except TelegramError as exc:
            return _channel_error_result(exc)
        text = f"{len(batch.messages)} Telegram message(s) on channel {batch.name!r}"
        if batch.envelopes:
            text += f", {len(batch.envelopes)} messenger envelope(s)"
        return ToolResult(content=text, structured_content=batch)

    @server.tool(
        name="telegram_channel_info",
        description=desc(
            f"{CHANNEL_TOOL_NOTE}\n\nWhat the rules pointing at a channel name "
            "say: how many there are, and whether one of them names the people "
            "who may write — which is when the plugin relays the session's tool "
            "approvals to them. Changes nothing."
        ),
        annotations=ToolAnnotations(readOnlyHint=True, destructiveHint=False, idempotentHint=True),
    )
    async def telegram_channel_info(
        name: Annotated[
            str,
            Field(
                validation_alias=AliasChoices("name", "channel"),
                description="The channel name the routes point at (their `session` field).",
            ),
        ],
    ) -> ToolResult:
        if (err := scope_error("telegram_channel_info")) is not None:
            return err
        try:
            info = service.channel_info(profile, name)
        except TelegramError as exc:
            return _error_result(exc)
        relay = (
            "; its tool approvals can be relayed to the people a rule names"
            if info.permission_relay
            else ""
        )
        return ToolResult(
            content=f"{info.routes} rule(s) point at channel {info.name!r}{relay}",
            structured_content=info,
        )

    @server.tool(
        name="telegram_channel_prompt",
        description=desc(
            f"{CHANNEL_TOOL_NOTE}\n\nSend one of the session's tool approval "
            "prompts to the chats people the rule names as senders wrote from in "
            "this session — only where their rule still points at this channel "
            "and still names them, and only while this session holds the "
            "channel. Returns each chat it reached with the message id of the "
            "last part; an answer counts only from those chats, written after it."
        ),
        annotations=ToolAnnotations(
            readOnlyHint=False, destructiveHint=False, idempotentHint=False, openWorldHint=True
        ),
    )
    async def telegram_channel_prompt(
        handle: HandleParam,
        session_secret: SecretParam,
        parts: Annotated[
            list[str],
            Field(
                min_length=1,
                max_length=MAX_PROMPT_PARTS,
                description="The prompt, in parts of at most 4096 characters, sent in order.",
            ),
        ],
    ) -> ToolResult:
        if (err := scope_error("telegram_channel_prompt")) is not None:
            return err
        try:
            prompted = await service.relay_prompt(
                profile=profile, handle=handle, session_secret=session_secret, parts=parts
            )
        except TelegramError as exc:
            return _channel_error_result(exc)
        return ToolResult(
            content=(
                f"the tool prompt reached {len(prompted.sent)} chat(s) on channel {prompted.name!r}"
            ),
            structured_content=prompted,
        )

    @server.tool(
        name="telegram_channel_close",
        description=desc(
            f"{CHANNEL_TOOL_NOTE}\n\nClose the channel and remove this session "
            "from the session directory. Routes to its name deliver nowhere "
            "until a session opens it again."
        ),
        annotations=ToolAnnotations(readOnlyHint=False, destructiveHint=False, idempotentHint=True),
    )
    async def telegram_channel_close(
        handle: HandleParam, session_secret: SecretParam
    ) -> ToolResult:
        if (err := scope_error("telegram_channel_close")) is not None:
            return err
        channels = service.channels
        if channels is None:
            return no_directory()
        try:
            closed = await channels.close(
                profile=profile, handle=handle, session_secret=session_secret
            )
        except TelegramError as exc:
            return _error_result(exc)
        return ToolResult(
            content=f"closed channel session {handle}",
            structured_content={"handle": handle, "closed": closed},
        )

    return server


@dataclass
class TelegramGatewayASGI:
    """The Telegram server's mountable surface, mirroring
    :class:`palaia_hub.gateway.stash_tools.StashGatewayASGI`. ``lifespan``
    MUST be combined into whatever ASGI app ``app`` is mounted under."""

    app: ASGIApp
    lifespan: Any
    server: FastMCP


def build_telegram_gateway(
    service: TelegramService,
    *,
    profile: str,
    auth: AuthProvider | None = None,
    messenger: bool = False,
) -> TelegramGatewayASGI:
    """Build the Telegram server and its mountable ASGI app + lifespan."""
    server = build_telegram_server(service, profile=profile, auth=auth, messenger=messenger)
    asgi_app = server.http_app(path="/")
    return TelegramGatewayASGI(app=asgi_app, lifespan=asgi_app.lifespan, server=server)


__all__ = [
    "TELEGRAM_IDENTITY",
    "TELEGRAM_TOOL_ACTIONS",
    "TelegramGatewayASGI",
    "build_telegram_gateway",
    "build_telegram_server",
]
