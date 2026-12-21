"""A palaia agent's own messenger handle (SPEC-704 deliverable 3, #1086).

An agent with ``tools.messenger`` is in palaia's session directory
(SPEC-402) under the handle ``agent-<name>`` for as long as it exists, so
other agents and connected AI apps can write to it there the way a Telegram
chat writes to it with ``@name``:

- the hub registers the handle itself (:meth:`AgentHandles.ensure`) and
  keeps its session secret in memory only; neither the model nor anybody
  else ever sees it. After a restart the handle is registered again with a
  new secret; mail already in its inbox stays;
- a message to the handle starts a run. The run's input is what is in the
  inbox when it starts (:meth:`AgentHandles.peek`), each message marked as
  untrusted input; what it took is acknowledged once the run is journaled
  (:meth:`AgentHandles.acknowledge`), so a stop in between leaves the
  messages in the inbox for the next run;
- during the run the agent's guard (:class:`~.runtime.RunGuardMiddleware`)
  fills in the handle and secret on the agent's messenger calls, and lets
  ``messenger_send`` only answer a message this run took, and only to
  the session that wrote it.

Loops cannot start: an agent writes only to a session that wrote to it, and
a message from an agent never starts another agent's run.
"""

from __future__ import annotations

import logging
from dataclasses import dataclass
from typing import Any, Protocol

from ..directory.models import DirectoryError, RegisterResult, ReportedStatus
from .models import AgentDefinition

logger = logging.getLogger(__name__)

#: An agent's handle is this plus its name.
AGENT_HANDLE_PREFIX = "agent-"
#: The directory's ``agent_kind`` and ``platform`` of an agent's handle.
AGENT_KIND = "palaia-agent"
AGENT_PLATFORM = "palaia"
#: How long the handle stays live without a heartbeat; the scheduler beats
#: every 30 s, so it goes stale only while the hub is down.
HANDLE_TTL_SECONDS = 300.0
#: The messenger tools a run may call; the hub fills in who it is.
RUN_MESSENGER_TOOLS = frozenset({"messenger_send", "messenger_thread"})
#: The messenger tools a run never sees: the hub reads the inbox for it.
HIDDEN_MESSENGER_TOOLS = frozenset({"messenger_check", "messenger_ack"})
#: The arguments that say who is calling (the tool's own names and aliases).
IDENTITY_ARGUMENTS = frozenset({"handle", "from", "sender", "me", "session_secret"})


def agent_handle(name: str) -> str:
    return f"{AGENT_HANDLE_PREFIX}{name}"


def agent_of_handle(handle: str) -> str | None:
    """The agent name a handle would belong to, by its form only."""
    return handle[len(AGENT_HANDLE_PREFIX) :] if handle.startswith(AGENT_HANDLE_PREFIX) else None


@dataclass(frozen=True)
class Identity:
    handle: str
    secret: str


@dataclass(frozen=True)
class Taken:
    """A message the run takes from the agent's inbox."""

    id: str
    sender: str
    type: str
    subject: str
    body: str
    refs: tuple[str, ...]


class Directory(Protocol):
    """The parts of :class:`~palaia_hub.directory.service.DirectoryService` used here."""

    async def register_owned(
        self,
        handle: str,
        *,
        scope: str,
        platform: str,
        agent_kind: str,
        model: str = "",
        capabilities: Any = (),
        ttl_seconds: float = ...,
        status: ReportedStatus = "active",
    ) -> RegisterResult: ...

    async def deregister_owned(self, handle: str) -> Any: ...

    async def heartbeat(self, handle: str, session_secret: str) -> Any: ...


class Inbox(Protocol):
    """The parts of :class:`~palaia_hub.messenger.service.MessengerService` used here."""

    async def check(self, handle: str, session_secret: str) -> Any: ...

    async def ack(self, handle: str, session_secret: str, envelope_id: str) -> Any: ...

    async def expire_inbox(self, handle: str) -> Any: ...


def _scope(agent: AgentDefinition) -> str:
    state = "" if agent.enabled else " (switched off: messages wait until it is on)"
    return f"palaia agent {agent.name}: {agent.purpose}"[:400] + state


class AgentHandles:
    """The agents' handles and their secrets, held in memory (module docstring)."""

    def __init__(self, directory: Directory, inbox: Inbox) -> None:
        self._directory = directory
        self._inbox = inbox
        self._identities: dict[str, Identity] = {}

    def identity(self, name: str) -> Identity | None:
        return self._identities.get(name)

    async def ensure(self, agent: AgentDefinition) -> None:
        """Register ``agent``'s handle (again), with what it says about it now."""
        handle = agent_handle(agent.name)
        result = await self._directory.register_owned(
            handle,
            scope=_scope(agent),
            platform=AGENT_PLATFORM,
            agent_kind=AGENT_KIND,
            capabilities=[AGENT_KIND],
            ttl_seconds=HANDLE_TTL_SECONDS,
            status="active" if agent.enabled else "idle",
        )
        self._identities[agent.name] = Identity(handle, result.session_secret)

    async def drop(self, name: str) -> None:
        """Remove ``name``'s handle from the directory (agent deleted, or its
        messenger switched off)."""
        self._identities.pop(name, None)
        await self._directory.deregister_owned(agent_handle(name))

    async def clear_inbox(self, name: str) -> None:
        """Expire what waits in ``name``'s inbox: the agent of that name is
        gone, or a new one takes the name, which must never read its
        predecessor's messages (#1146)."""
        await self._inbox.expire_inbox(agent_handle(name))

    async def keep_alive(self, agents: list[AgentDefinition]) -> None:
        """One heartbeat per handle; a handle that is gone (the owner removed
        it in the dashboard, or a long stop pruned it) is registered again."""
        for agent in agents:
            identity = self._identities.get(agent.name)
            try:
                if identity is None:
                    await self.ensure(agent)
                    continue
                try:
                    await self._directory.heartbeat(identity.handle, identity.secret)
                except DirectoryError:
                    await self.ensure(agent)
            except Exception:  # noqa: BLE001 - one handle must not stop the others
                logger.exception("agents: could not keep the handle of %r live", agent.name)

    async def waiting(self, name: str) -> bool:
        """Whether a message that starts a run waits in ``name``'s inbox:
        written to it (no broadcast), and not by another agent (#1147: the
        scheduler asks this every pass, and agents must not keep each other
        running)."""
        identity = self._identities.get(name)
        if identity is None:
            return False
        result = await self._inbox.check(identity.handle, identity.secret)
        return any(
            envelope.type != "broadcast" and not self.is_agent(envelope.from_)
            for envelope in result.envelopes
        )

    def is_agent(self, handle: str) -> bool:
        """Whether ``handle`` is one of the agents' own handles."""
        other = agent_of_handle(handle)
        return other is not None and other in self._identities

    async def peek(self, name: str) -> list[Taken]:
        """What is in ``name``'s inbox now, oldest first, not acknowledged.

        A broadcast is not taken: an agent answers what was written to it,
        and a broadcast's copy simply expires."""
        identity = self._identities.get(name)
        if identity is None:
            return []
        result = await self._inbox.check(identity.handle, identity.secret)
        return [
            Taken(
                id=envelope.id,
                sender=envelope.from_,
                type=envelope.type,
                subject=envelope.subject,
                body=envelope.body,
                refs=tuple(envelope.refs),
            )
            for envelope in sorted(result.envelopes, key=lambda e: e.created_at)
            if envelope.type != "broadcast"
        ]

    async def acknowledge(self, name: str, ids: list[str]) -> set[str]:
        """Acknowledge the envelopes ``ids`` in ``name``'s inbox; the ids
        that are acknowledged now.

        Each envelope on its own: one that cannot be acknowledged stays in
        the inbox and comes back with the next look, and the others are
        still taken (#1145)."""
        identity = self._identities.get(name)
        if identity is None:
            return set()
        done: set[str] = set()
        for envelope_id in ids:
            try:
                await self._inbox.ack(identity.handle, identity.secret, envelope_id)
            except Exception:  # noqa: BLE001 - it waits for the next run
                logger.exception(
                    "agents: could not acknowledge message %s of %r; it waits", envelope_id, name
                )
                continue
            done.add(envelope_id)
        return done

    async def take(self, name: str) -> list[Taken]:
        """What is in ``name``'s inbox now, oldest first, acknowledged (what
        could not be acknowledged is left out and stays in the inbox)."""
        waiting = await self.peek(name)
        done = await self.acknowledge(name, [item.id for item in waiting])
        return [item for item in waiting if item.id in done]


__all__ = [
    "AGENT_HANDLE_PREFIX",
    "AGENT_KIND",
    "HIDDEN_MESSENGER_TOOLS",
    "IDENTITY_ARGUMENTS",
    "RUN_MESSENGER_TOOLS",
    "AgentHandles",
    "Identity",
    "Taken",
    "agent_handle",
    "agent_of_handle",
]
