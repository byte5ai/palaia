"""What holds during one agent run: its guard and its Telegram fence (SPEC-704).

- :class:`ActiveRuns` knows which run, if any, each agent profile is in.
  Runs of one agent never overlap (:mod:`palaia_hub.agents.service`), so a
  profile has at most one.
- :class:`RunGuardMiddleware` sits on every agent profile: outside a run the
  profile answers no tool call at all, during one it answers only the run's
  own short-lived token (never a lasting key for the same profile), records
  which tools were called, and in a dry run it keeps Telegram messages for the caller
  instead of sending them.
- the guard also speaks for the agent in palaia's messenger (#1086): it
  fills in the agent's own handle and secret on ``messenger_send`` and
  ``messenger_thread`` (the model never sees or passes them), lets a send
  only answer a message this run took, to its writer, and hides the inbox
  tools, since the hub hands a run its messages (:mod:`.messenger`).
- :class:`AgentTelegramFence` is the Telegram connector's
  :class:`~palaia_hub.telegram.service.OutboundFence` for agent profiles:
  a run may send to the agent's ``reports_to`` chats and to the chat that
  wrote to it, nowhere else, and only so many proactive messages a day.
"""

from __future__ import annotations

from collections.abc import Callable, Sequence
from dataclasses import dataclass, field
from typing import Any

import mcp.types as mt
from fastmcp.server.dependencies import get_access_token
from fastmcp.server.middleware import CallNext, Middleware, MiddlewareContext
from fastmcp.tools.base import Tool, ToolResult

from ..telegram.models import ChatInfo, NotPermittedError, normalise_chat_ref
from .messenger import (
    HIDDEN_MESSENGER_TOOLS,
    IDENTITY_ARGUMENTS,
    RUN_MESSENGER_TOOLS,
    Identity,
)
from .models import AgentDefinition
from .store import AgentJournal

#: The Telegram tools a dry run keeps for the caller instead of sending.
SEND_TOOLS = frozenset({"telegram_send", "telegram_reply"})
#: The Telegram tools a dry run refuses: they would change real messages.
CHANGE_TOOLS = frozenset({"telegram_edit", "telegram_delete"})


@dataclass
class AskingChat:
    """The Telegram chat a message-triggered run answers."""

    bot: str
    chat: str
    message_id: int


@dataclass
class RunContext:
    agent: AgentDefinition
    run_id: int
    day: str
    test: bool = False
    asking: AskingChat | None = None
    #: The id of the run's own short-lived token, once issued: the only
    #: token the agent's profile answers during the run.
    token_id: str | None = None
    tools_called: list[str] = field(default_factory=list)
    messages_sent: int = 0
    proactive_messages: int = 0
    #: A dry run's messages, for the caller: ``{bot, chat, text}``.
    kept_messages: list[dict[str, Any]] = field(default_factory=list)
    #: The messenger messages this run took, envelope id → who wrote it:
    #: a run answers one of them, and only to its writer (#1086).
    messenger_messages: dict[str, str] = field(default_factory=dict)


class ActiveRuns:
    """Agent profile path → the run it is in right now."""

    def __init__(self) -> None:
        self._runs: dict[str, RunContext] = {}

    def get(self, profile: str) -> RunContext | None:
        return self._runs.get(profile)

    def begin(self, profile: str, context: RunContext) -> None:
        if profile in self._runs:
            raise RuntimeError(f"tool set {profile!r} is already in a run")
        self._runs[profile] = context

    def end(self, profile: str) -> None:
        self._runs.pop(profile, None)

    def running(self) -> list[str]:
        return list(self._runs)


def _refusal(message: str) -> ToolResult:
    return ToolResult(content=message, is_error=True)


#: The names one messenger argument goes by, in the order the tool reads them.
_TO = ("to", "recipient")
_TYPE = ("message_type", "type", "kind")


def _one_name(arguments: dict[str, Any], names: tuple[str, ...]) -> Any:
    """The value the tool would read for ``names``, left under its first name only."""
    value = next((arguments[n] for n in names if n in arguments), None)
    for name in names:
        arguments.pop(name, None)
    if value is not None:
        arguments[names[0]] = value
    return value


def _without_identity(tool: Tool) -> Tool:
    """``tool`` as an agent's model sees it: without the identity arguments."""
    schema = dict(tool.parameters or {})
    properties = schema.get("properties")
    if isinstance(properties, dict):
        schema["properties"] = {k: v for k, v in properties.items() if k not in IDENTITY_ARGUMENTS}
    required = schema.get("required")
    if isinstance(required, list):
        schema["required"] = [r for r in required if r not in IDENTITY_ARGUMENTS]
    note = (
        "As this palaia agent: palaia fills in your own handle and session secret, so "
        "leave them out. "
    )
    return tool.model_copy(
        update={"parameters": schema, "description": note + (tool.description or "")}
    )


class RunGuardMiddleware(Middleware):
    """The guard on one agent profile (module docstring)."""

    def __init__(
        self,
        profile: str,
        runs: ActiveRuns,
        fence: AgentTelegramFence,
        *,
        identity: Callable[[], Identity | None] | None = None,
    ) -> None:
        self._profile = profile
        self._runs = runs
        self._fence = fence
        #: The agent's messenger identity, if it has one (#1086).
        self._identity = identity

    def admits(self, token_id: str) -> bool:
        """Whether ``token_id`` is the token of the run the profile is in now.

        The profile's entry asks this for every request
        (:class:`~palaia_hub.agents.wiring.RunTokenVerifier`), so outside a
        run, or with any other key, nothing on the profile answers: no tool,
        no resource, no prompt.
        """
        run = self._runs.get(self._profile)
        return run is not None and run.token_id is not None and run.token_id == token_id

    async def on_call_tool(
        self,
        context: MiddlewareContext[mt.CallToolRequestParams],
        call_next: CallNext[mt.CallToolRequestParams, ToolResult],
    ) -> ToolResult:
        run = self._runs.get(self._profile)
        if run is None:
            return _refusal(
                "This agent is not running, so its tools answer nothing. Its runs use a "
                "short-lived token of their own."
            )
        caller = get_access_token()
        if run.token_id is None or caller is None or caller.client_id != run.token_id:
            return _refusal(
                "This agent's tools answer only the short-lived token of its current run."
            )
        name = context.message.name
        run.tools_called.append(name)
        if name in HIDDEN_MESSENGER_TOOLS or name in RUN_MESSENGER_TOOLS:
            return await self._messenger(run, context, call_next)
        if run.test and name in CHANGE_TOOLS:
            return _refusal(
                "Dry run: messages already in Telegram are not edited or deleted by a test."
            )
        if run.test and name in SEND_TOOLS:
            arguments = context.message.arguments or {}
            bot = str(arguments.get("bot", ""))
            chat = str(arguments.get("chat", ""))
            text = str(arguments.get("text", ""))
            try:
                self._fence.check(self._profile, bot, chat)
            except NotPermittedError as exc:
                return _refusal(str(exc))
            except Exception as exc:  # noqa: BLE001 - a bad chat reference, mostly
                return _refusal(str(exc))
            run.kept_messages.append({"bot": bot, "chat": chat, "text": text})
            return ToolResult(
                content=(
                    "Dry run: the message was kept for the person testing this agent and "
                    "was not sent to Telegram."
                ),
                structured_content={"dry_run": True, "bot": bot, "chat": chat},
            )
        return await call_next(context)

    async def on_list_tools(
        self,
        context: MiddlewareContext[mt.ListToolsRequest],
        call_next: CallNext[mt.ListToolsRequest, Sequence[Tool]],
    ) -> Sequence[Tool]:
        tools = await call_next(context)
        return [
            _without_identity(tool) if tool.name in RUN_MESSENGER_TOOLS else tool
            for tool in tools
            if tool.name not in HIDDEN_MESSENGER_TOOLS
        ]

    async def _messenger(
        self,
        run: RunContext,
        context: MiddlewareContext[mt.CallToolRequestParams],
        call_next: CallNext[mt.CallToolRequestParams, ToolResult],
    ) -> ToolResult:
        """A messenger call of the agent's, as the agent (module docstring)."""
        name = context.message.name
        if name in HIDDEN_MESSENGER_TOOLS:
            return _refusal(
                "palaia hands this run the messages written to it, at its start; there is "
                "no inbox to read or acknowledge here. Answer with messenger_send."
            )
        identity = self._identity() if self._identity is not None else None
        if identity is None:
            return _refusal(
                f"agent {run.agent.name!r} has no messenger handle right now, so it cannot "
                "use the messenger."
            )
        arguments = {
            k: v
            for k, v in (context.message.arguments or {}).items()
            if k not in IDENTITY_ARGUMENTS
        }
        if name == "messenger_send":
            recipient = str(_one_name(arguments, _TO) or "").strip()
            kind = _one_name(arguments, _TYPE)
            if kind == "broadcast":
                return _refusal(
                    f"agent {run.agent.name!r} sends no broadcast: it answers only the "
                    "sessions that wrote to it."
                )
            # The answer goes to who wrote the message it answers, never to
            # another writer of the same run.
            reply_to = str(arguments.get("reply_to") or "").strip()
            writer = run.messenger_messages.get(reply_to)
            if writer is None:
                taken = (
                    ", ".join(f"{i} from {w}" for i, w in run.messenger_messages.items()) or "none"
                )
                return _refusal(
                    f"agent {run.agent.name!r} only answers messages written to it in this "
                    "run: set reply_to to the id of the message you answer (messages of "
                    f"this run: {taken})."
                )
            if recipient and recipient != writer:
                return _refusal(
                    f"message {reply_to} was written by {writer}, so the answer to it goes "
                    f"to {writer}, not to {recipient!r}."
                )
            arguments[_TO[0]] = writer
            arguments["reply_to"] = reply_to
        arguments["handle"] = identity.handle
        arguments["session_secret"] = identity.secret
        context = context.copy(message=context.message.model_copy(update={"arguments": arguments}))
        result = await call_next(context)
        if name == "messenger_send" and not getattr(result, "is_error", False):
            run.messages_sent += 1
        return result


class AgentTelegramFence:
    """Telegram's outbound rule for agent profiles (module docstring)."""

    def __init__(
        self,
        runs: ActiveRuns,
        journal: AgentJournal,
        *,
        is_agent_profile: Callable[[str], bool],
    ) -> None:
        self._runs = runs
        self._journal = journal
        self._is_agent_profile = is_agent_profile

    def covers(self, profile: str) -> bool:
        return self._is_agent_profile(profile)

    def _proactive(self, run: RunContext, bot: str, chat: str) -> bool:
        asking = run.asking
        return not (asking is not None and asking.bot == bot and asking.chat == chat)

    def _allowed(self, profile: str, bot: str, chat: str) -> tuple[RunContext, bool]:
        """The run and whether a message there is proactive; refused when the
        chat is neither a ``reports_to`` chat nor the asking one."""
        run = self._runs.get(profile)
        if run is None:
            raise NotPermittedError("this agent is not running, so it sends nothing.")
        if not self._proactive(run, bot, chat):
            return run, False
        allowed = {(c.bot, c.chat) for c in run.agent.reports_to.telegram}
        if (bot, chat) not in allowed:
            where = ", ".join(f"{b}/{c}" for b, c in sorted(allowed)) or "none"
            asking = (
                f" and the chat that wrote to it ({run.asking.bot}/{run.asking.chat})"
                if (run.asking is not None)
                else ""
            )
            raise NotPermittedError(
                f"agent {run.agent.name!r} may not send to {chat} through bot {bot!r}. It may "
                f"send only to its reports_to chats ({where}){asking}."
            )
        return run, True

    @staticmethod
    def _cap_reached(run: RunContext) -> NotPermittedError:
        cap = run.agent.limits.max_proactive_messages_per_day
        return NotPermittedError(
            f"agent {run.agent.name!r} has sent its {cap} messages for today on its own "
            "(limits.max_proactive_messages_per_day). It may still answer a chat that "
            "writes to it."
        )

    def check(self, profile: str, bot: str, chat: str) -> None:
        """May ``profile`` address ``chat`` now? Counts nothing (an edit, a
        delete, a dry run's kept message)."""
        run, proactive = self._allowed(profile, bot, normalise_chat_ref(chat))
        cap = run.agent.limits.max_proactive_messages_per_day
        if proactive and self._journal.proactive_count(run.agent.name, run.day) >= cap:
            raise self._cap_reached(run)

    def reserve(self, profile: str, bot: str, chat: str) -> None:
        """Check a send and, when it is proactive, take one of today's
        messages for it before it goes out (two sends at once cannot both
        take the last one). :meth:`release` gives it back when the send
        clearly failed."""
        run, proactive = self._allowed(profile, bot, normalise_chat_ref(chat))
        if not proactive:
            return
        cap = run.agent.limits.max_proactive_messages_per_day
        if not self._journal.reserve_proactive(run.agent.name, run.day, cap):
            raise self._cap_reached(run)

    def release(self, profile: str, bot: str, chat: str) -> None:
        run = self._runs.get(profile)
        if run is not None and self._proactive(run, bot, normalise_chat_ref(chat)):
            self._journal.release_proactive(run.agent.name, run.day)

    def sent(self, profile: str, bot: str, chat: str) -> None:
        """Count a message that went out (its daily slot was reserved before)."""
        run = self._runs.get(profile)
        if run is None:
            return
        run.messages_sent += 1
        if self._proactive(run, bot, normalise_chat_ref(chat)):
            run.proactive_messages += 1

    def chats(self, profile: str) -> list[ChatInfo]:
        run = self._runs.get(profile)
        if run is None:
            return []
        rows = [
            ChatInfo(bot=c.bot, chat=c.chat, destination=None, can_send=True)
            for c in run.agent.reports_to.telegram
        ]
        if run.asking is not None and (run.asking.bot, run.asking.chat) not in {
            (r.bot, r.chat) for r in rows
        }:
            rows.append(
                ChatInfo(
                    bot=run.asking.bot,
                    chat=run.asking.chat,
                    destination=f"agent:{run.agent.name}",
                    can_send=True,
                )
            )
        return rows


__all__ = [
    "CHANGE_TOOLS",
    "SEND_TOOLS",
    "ActiveRuns",
    "AgentTelegramFence",
    "AskingChat",
    "RunContext",
    "RunGuardMiddleware",
]
