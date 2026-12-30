"""Claude Code routines and Claude Managed Agents (issue #1103).

Both endpoints as Anthropic documents them (read 2026-12-17):

**Routine fire** (platform.claude.com/docs/en/api/claude-code/routines-fire,
code.claude.com/docs/en/routines): ``POST https://api.anthropic.com/v1/
claude_code/routines/{trig_id}/fire``, ``Authorization: Bearer`` with the
routine's own token, ``anthropic-version``, optional ``anthropic-beta:
experimental-cc-routine-2026-04-01`` (the API reference accepts requests with
and without it; the routines guide sends it, so palaia does too), body
``{"text": ...}`` of at most 65,536 characters. Answers ``200`` with
``claude_code_session_id`` and ``claude_code_session_url``. Marked
experimental. No idempotency key: every accepted call starts a new session,
so palaia retries only a call that certainly did not arrive. Limits: 30
fires per hour per routine, 100 per hour per account. The text arrives in a
``<routine-fire-payload>`` block the routine's saved prompt has to refer to.
There is no API to read the session's answer.

**Managed Agents** (platform.claude.com/docs/en/managed-agents/sessions,
.../events-and-streaming, .../api/beta/sessions/*): beta header
``anthropic-beta: managed-agents-2026-04-01`` on every request, a Claude
Platform API key as ``Authorization: Bearer`` (the API reference's own
example). ``POST /v1/sessions`` with ``agent`` and
``environment_id`` creates an idle session; ``POST /v1/sessions/{id}/events``
with ``{"events": [{"type": "user.message", "content": [{"type": "text",
"text": ...}]}]}`` starts or continues it; ``GET /v1/sessions/{id}/events``
lists events (``agent.message`` carries the answer's text blocks;
``session.status_idle`` ends a turn). No idempotency key is documented, so a
message is retried only when it certainly did not arrive.

Which ``agent.message`` events answer palaia's message is not spelled out by
the documentation: messages sent to a session queue up and are worked on in
order, and an ``agent.message`` names no message it answers. So palaia
relays an answer only where it provably answers palaia's own message
(rc19 review): it sends one message at a time into a session and waits for
that turn to end before the next (per session, not per chat: two chats on one
``fixed`` session take turns), and it takes the ``agent.message`` events
after its own ``user.message`` up to the next ``session.status_idle`` (or
``session.status_terminated``) only when

- the service named the event palaia's message became (no starting point,
  no answer);
- the turn before it had ended when it arrived (the event right before it is
  a turn end, or there is none): otherwise the session was still working on
  an earlier message, from another client or another hub, and what follows
  may answer that one;
- no other ``user.message`` arrived before the turn ended.

Otherwise the message counts as sent and the answer is not passed on.
"""

from __future__ import annotations

import asyncio
import contextlib
import time
from collections.abc import AsyncIterator, Hashable
from typing import Any, Literal

import httpx

from ..framing import Forward, clip, frame
from ..models import ClaudeManagedAgentTarget, ClaudeRoutineTarget, KindInfo
from ..texts import T
from .base import CallContext, CallFailed, CallOutcome, check_status, json_body, send

ANTHROPIC_BASE = "https://api.anthropic.com"
ANTHROPIC_VERSION = "2023-06-01"
ROUTINE_BETA = "experimental-cc-routine-2026-04-01"
MANAGED_AGENTS_BETA = "managed-agents-2026-04-01"

#: The routine API's own limit on ``text``.
ROUTINE_TEXT_LIMIT = 65_536

_TIMEOUT = 30.0
#: How often palaia looks for a Managed Agents answer, at first and at most.
_POLL_FIRST = 2.0
_POLL_MAX = 10.0
#: Event pages walked back per look, newest first.
_MAX_PAGES = 10

_TURN_END = {"session.status_idle", "session.status_terminated"}
_EVENT_TYPES = ["user.message", "agent.message", *_TURN_END]

#: Answers to a message for a session that no longer takes one.
_SESSION_GONE = frozenset({404, 409, 410})


class _OneAtATime:
    """A lock per key, kept only while someone holds or waits for it."""

    def __init__(self) -> None:
        self._locks: dict[Hashable, tuple[asyncio.Lock, int]] = {}

    @contextlib.asynccontextmanager
    async def hold(self, key: Hashable) -> AsyncIterator[None]:
        lock, users = self._locks.get(key, (asyncio.Lock(), 0))
        self._locks[key] = (lock, users + 1)
        try:
            async with lock:
                yield
        finally:
            lock, users = self._locks[key]
            if users <= 1:
                del self._locks[key]
            else:
                self._locks[key] = (lock, users - 1)


#: One message at a time per kept conversation: two quick messages from one
#: chat must not each create a session of their own.
_CONVERSATIONS = _OneAtATime()
#: One turn at a time per provider session, from sending to its end: the
#: answer that follows is then this turn's.
_SESSIONS = _OneAtATime()

_Look = (
    tuple[Literal["pending"]] | tuple[Literal["unclear"]] | tuple[Literal["done"], list[str], str]
)


def _base(context: CallContext, kind: str) -> str:
    return context.base_urls.get(kind, ANTHROPIC_BASE).rstrip("/")


class ClaudeRoutineAdapter:
    info = KindInfo(
        kind="claude_routine",
        can_reply=False,
        retry="only_if_not_received",
        new_run_per_call=True,
    )

    async def call(self, forward: Forward, context: CallContext) -> CallOutcome:
        target = context.target
        assert isinstance(target, ClaudeRoutineTarget)
        base = _base(context, "claude_routine")
        host = "api.anthropic.com"
        token = context.secret(target.token_secret)
        text = clip(frame(forward), ROUTINE_TEXT_LIMIT)
        response = await send(
            context.client(False),
            "POST",
            f"{base}/v1/claude_code/routines/{target.routine_id}/fire",
            host=host,
            timeout=_TIMEOUT,
            headers={
                "Authorization": f"Bearer {token}",
                "anthropic-version": ANTHROPIC_VERSION,
                "anthropic-beta": ROUTINE_BETA,
                "Content-Type": "application/json",
            },
            json={"text": text},
        )
        check_status(response, host=host)
        data = json_body(response)
        url = data.get("claude_code_session_url")
        link = url if isinstance(url, str) else None
        return CallOutcome(detail=T.later("routine_started", url=link or "?"), link=link)


def _text_of(event: dict[str, Any]) -> str:
    parts: list[str] = []
    for block in event.get("content") or []:
        if isinstance(block, dict) and block.get("type") == "text":
            text = block.get("text")
            if isinstance(text, str):
                parts.append(text)
    return "".join(parts)


class ClaudeManagedAgentAdapter:
    info = KindInfo(
        kind="claude_managed_agent",
        can_reply=True,
        retry="only_if_not_received",
        new_run_per_call=False,
    )

    def _headers(self, context: CallContext, target: ClaudeManagedAgentTarget) -> dict[str, str]:
        return {
            "Authorization": f"Bearer {context.secret(target.api_key_secret)}",
            "anthropic-version": ANTHROPIC_VERSION,
            "anthropic-beta": MANAGED_AGENTS_BETA,
            "Content-Type": "application/json",
        }

    async def call(self, forward: Forward, context: CallContext) -> CallOutcome:
        target = context.target
        assert isinstance(target, ClaudeManagedAgentTarget)
        client = context.client(False)
        headers = self._headers(context, target)
        base = _base(context, "claude_managed_agent")
        kept = target.session == "per_conversation"
        # The provider identity this call was made with (issue #1154): a
        # session kept for another one is not continued, and one created
        # here is not kept if the target is pointed elsewhere meanwhile.
        generation = target.session_generation()
        async with _CONVERSATIONS.hold((target.name, forward.conversation)):
            session: str | None
            if target.session == "fixed":
                session = target.session_id
            elif kept:
                session = context.ledger.session_for(target.name, forward.conversation, generation)
            else:
                session = None
            if session is None:
                session = await self._create(client, base, headers, forward, target)
                if kept:
                    context.ledger.remember_session(
                        target.name, forward.conversation, session, generation
                    )
            try:
                return await self._turn(context, target, base, session, forward)
            except CallFailed as exc:
                # A kept session that is gone (deleted, archived) is replaced
                # once; a fixed one is the owner's to fix.
                if not (kept and exc.status in _SESSION_GONE):
                    raise
                context.ledger.forget_session(target.name, forward.conversation)
                session = await self._create(client, base, headers, forward, target)
                context.ledger.remember_session(
                    target.name, forward.conversation, session, generation
                )
                return await self._turn(context, target, base, session, forward)

    async def _turn(
        self,
        context: CallContext,
        target: ClaudeManagedAgentTarget,
        base: str,
        session: str,
        forward: Forward,
    ) -> CallOutcome:
        """Send ``forward`` into ``session`` and, where someone waits for
        the answer, wait for this turn to end before the session takes the
        next message from palaia."""
        client = context.client(False)
        headers = self._headers(context, target)
        async with _SESSIONS.hold((base, session)):
            event_id = await self._send(client, base, headers, session, forward)
            if not context.wait_for_reply:
                return CallOutcome(detail=T.later("managed_sent", session=session))
            if not event_id:
                # Without its own event there is no telling its answer from
                # an earlier one.
                return CallOutcome(detail=T.later("managed_unclear", session=session))
            return await self._await_reply(context, target, session, event_id)

    async def _create(
        self,
        client: httpx.AsyncClient,
        base: str,
        headers: dict[str, str],
        forward: Forward,
        target: ClaudeManagedAgentTarget,
    ) -> str:
        agent: Any = (
            target.agent_id
            if target.agent_version is None
            else {"type": "agent", "id": target.agent_id, "version": target.agent_version}
        )
        try:
            response = await send(
                client,
                "POST",
                f"{base}/v1/sessions",
                host="api.anthropic.com",
                timeout=_TIMEOUT,
                headers=headers,
                json={
                    "agent": agent,
                    "environment_id": target.environment_id,
                    "title": f"palaia: {forward.source}"[:500],
                    "metadata": {"palaia_conversation": forward.conversation[:512]},
                },
            )
            check_status(response, host="api.anthropic.com")
        except CallFailed as exc:
            if exc.arrived is None:
                # A session created without a message does no work: at
                # worst a retry leaves one empty, idle session behind, never
                # a second run. So this step counts as not arrived.
                exc.arrived = False
            raise
        session = json_body(response).get("id")
        if not isinstance(session, str) or not session:
            raise CallFailed(
                T.later("status", host="api.anthropic.com", status=response.status_code),
                arrived=False,
            )
        return session

    async def _send(
        self,
        client: httpx.AsyncClient,
        base: str,
        headers: dict[str, str],
        session: str,
        forward: Forward,
    ) -> str:
        response = await send(
            client,
            "POST",
            f"{base}/v1/sessions/{session}/events",
            host="api.anthropic.com",
            timeout=_TIMEOUT,
            headers=headers,
            json={
                "events": [
                    {"type": "user.message", "content": [{"type": "text", "text": frame(forward)}]}
                ]
            },
        )
        check_status(response, host="api.anthropic.com")
        data = json_body(response).get("data")
        if isinstance(data, list) and data and isinstance(data[0], dict):
            event_id = data[0].get("id")
            if isinstance(event_id, str):
                return event_id
        return ""

    async def _await_reply(
        self,
        context: CallContext,
        target: ClaudeManagedAgentTarget,
        session: str,
        event_id: str,
    ) -> CallOutcome:
        client = context.client(False)
        headers = self._headers(context, target)
        base = _base(context, "claude_managed_agent")
        sleep = context.sleep or asyncio.sleep
        deadline = time.monotonic() + target.reply_timeout_seconds
        delay = _POLL_FIRST
        while True:
            await sleep(delay)
            with contextlib.suppress(CallFailed):
                look = await self._look(client, base, headers, session, event_id)
                if look[0] == "unclear":
                    return CallOutcome(detail=T.later("managed_unclear", session=session))
                if look[0] == "done":
                    _, texts, reason = look
                    reply = "\n\n".join(t for t in texts if t.strip())
                    if reply:
                        return CallOutcome(
                            detail=T.later("managed_replied", session=session, chars=len(reply)),
                            reply=reply,
                        )
                    return CallOutcome(
                        detail=T.later("managed_stopped", session=session, reason=reason or "?")
                    )
            if time.monotonic() >= deadline:
                return CallOutcome(
                    detail=T.later(
                        "managed_no_reply", session=session, seconds=target.reply_timeout_seconds
                    )
                )
            delay = min(delay * 1.5, _POLL_MAX)

    async def _look(
        self,
        client: httpx.AsyncClient,
        base: str,
        headers: dict[str, str],
        session: str,
        event_id: str,
    ) -> _Look:
        """Whether the turn started by ``event_id`` has ended (``done``,
        with the answer's text blocks in order and the reason it ended),
        not yet (``pending``), or cannot be told apart from another
        message's turn (``unclear``; see the module docstring)."""
        newer: list[dict[str, Any]] = []
        page: str | None = None
        found = False
        #: The event right before palaia's own, once seen; ``None`` while
        #: unknown, ``{}`` when there is none (the session's first event).
        before: dict[str, Any] | None = None
        for _ in range(_MAX_PAGES):
            params: list[tuple[str, str]] = [("order", "desc"), ("limit", "100")]
            params += [("types[]", kind) for kind in _EVENT_TYPES]
            if page:
                params.append(("page", page))
            response = await send(
                client,
                "GET",
                f"{base}/v1/sessions/{session}/events",
                host="api.anthropic.com",
                timeout=_TIMEOUT,
                headers=headers,
                params=params,
            )
            check_status(response, host="api.anthropic.com")
            body = json_body(response)
            for event in body.get("data") or []:
                if not isinstance(event, dict):
                    continue
                if found:
                    before = event
                    break
                if event.get("id") == event_id:
                    found = True
                    continue
                newer.append(event)
            next_page = body.get("next_page")
            if before is not None:
                break
            if not isinstance(next_page, str) or not next_page:
                if found:
                    before = {}
                break
            page = next_page
        if not found:
            return ("pending",)
        if before is None or (before and not _ends_turn(before)):
            # The event before palaia's is unknown (too far back) or the
            # session was still busy with an earlier message.
            return ("unclear",)
        texts: list[str] = []
        for event in reversed(newer):
            kind = event.get("type")
            if kind == "agent.message":
                texts.append(_text_of(event))
            elif kind == "user.message":
                # Another message arrived before this turn ended: what
                # follows may answer either.
                return ("unclear",)
            elif _ends_turn(event):
                stop = event.get("stop_reason")
                reason = stop.get("type") if isinstance(stop, dict) else kind
                return ("done", texts, str(reason))
        return ("pending",)


def _ends_turn(event: dict[str, Any]) -> bool:
    """A turn ends at idle (not one waiting for a tool's answer) or when the
    session is terminated."""
    kind = event.get("type")
    if kind not in _TURN_END:
        return False
    stop = event.get("stop_reason")
    return not (
        kind == "session.status_idle"
        and isinstance(stop, dict)
        and stop.get("type") == "requires_action"
    )


__all__ = [
    "ANTHROPIC_BASE",
    "ANTHROPIC_VERSION",
    "MANAGED_AGENTS_BETA",
    "ROUTINE_BETA",
    "ClaudeManagedAgentAdapter",
    "ClaudeRoutineAdapter",
]
