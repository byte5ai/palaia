"""Single-use tickets for the sign-in terminal (SPEC-701).

A browser cannot put the CSRF header on a WebSocket handshake. So the
dashboard asks for a ticket with an ordinary, CSRF-checked ``POST`` and
presents it once on ``WS /api/ai-tools/terminal?ticket=…``. A ticket names
the tool and the action, is good for :data:`TICKET_TTL_SECONDS`, is spent on
its first use, and exists only in this hub process's memory.
"""

from __future__ import annotations

import secrets
import time
from collections.abc import Callable
from dataclasses import dataclass

from .client import LoginAction
from .model_settings import ToolName

#: How long a ticket can wait for its WebSocket.
TICKET_TTL_SECONDS = 60

#: At most this many unspent tickets are kept; the oldest goes first.
MAX_TICKETS = 64


@dataclass(frozen=True, slots=True)
class Ticket:
    tool: ToolName
    action: LoginAction
    expires: float


class TicketBook:
    """Issues and redeems single-use terminal tickets."""

    def __init__(
        self,
        *,
        ttl_seconds: float = TICKET_TTL_SECONDS,
        clock: Callable[[], float] = time.monotonic,
    ) -> None:
        self._ttl = ttl_seconds
        self._clock = clock
        self._tickets: dict[str, Ticket] = {}

    @property
    def ttl_seconds(self) -> int:
        return int(self._ttl)

    def issue(self, tool: ToolName, action: LoginAction = "sign_in") -> str:
        now = self._clock()
        for key in [k for k, t in self._tickets.items() if t.expires <= now]:
            del self._tickets[key]
        while len(self._tickets) >= MAX_TICKETS:
            del self._tickets[next(iter(self._tickets))]
        value = secrets.token_urlsafe(32)
        self._tickets[value] = Ticket(tool=tool, action=action, expires=now + self._ttl)
        return value

    def redeem(self, value: str | None) -> Ticket | None:
        """The ticket's tool and action, once; ``None`` if unknown, spent or expired."""
        if not value:
            return None
        ticket = self._tickets.pop(value, None)
        if ticket is None or ticket.expires <= self._clock():
            return None
        return ticket


__all__ = ["MAX_TICKETS", "TICKET_TTL_SECONDS", "Ticket", "TicketBook"]
