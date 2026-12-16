"""One-time tickets for the WebSockets under ``/api/*`` (issue #493).

**Why a ticket.** A browser opens a WebSocket to any address a page names,
from any site, and unlike ``fetch`` nothing stops that page from reading
what comes back. The cookie rules do not close that gap on their own: a
plain-http hub on the owner's network may run without the admin session
gate (``locked`` mode), and ``SameSite=Lax`` is the browser's promise, not
the hub's. The usual header check (``Origin`` against ``Host``) is the one
:mod:`palaia_hub.security.cross_site` rules out, because a reverse proxy
that rewrites ``Host`` would break the dashboard's own requests.

So a WebSocket under ``/api/*`` opens only with a ticket the dashboard
fetched a moment before with ``POST /api/ws-tickets``. That POST passes the
same rules as every other change: it must be JSON (no other site can send
JSON here, the hub grants no CORS preflight) and, where the gate runs, it
must carry the session and its CSRF token. Its answer cannot be read from
another site. A ticket is random, names the one path it opens, works once
and expires after :data:`TICKET_TTL_SECONDS`.

:class:`~palaia_hub.security.cross_site.CrossSiteRequestGuard` spends the
ticket for every WebSocket under ``/api/*``, in every mode, so a WebSocket
route added later is covered without doing anything.

Tickets live in memory: a hub restart drops them, and the dashboard fetches
a new one for every connection anyway.
"""

from __future__ import annotations

import secrets
import threading
import time
from collections.abc import Callable

from fastapi import APIRouter, HTTPException
from pydantic import BaseModel, ConfigDict, Field

from ..i18n import define_messages

#: How long a ticket can wait to be used. The dashboard opens the WebSocket
#: right after fetching it.
TICKET_TTL_SECONDS = 30.0

#: At most this many tickets wait at once; issuing one more drops the
#: oldest. A ticket is one request's worth of state, so this only bounds
#: memory against a client that keeps asking.
MAX_OPEN_TICKETS = 256

#: The query parameter a WebSocket carries its ticket in. A browser's
#: WebSocket cannot send headers.
TICKET_PARAM = "ticket"

#: Only WebSockets under this prefix take tickets.
TICKET_PREFIX = "/api/"

#: The ticket route's refusal, in the dashboard's language (issue 718).
_T = define_messages(
    "security.ws_tickets",
    {
        "en": {"outside_api": "tickets open only paths under {prefix}"},
        "de": {"outside_api": "Tickets öffnen nur Pfade unter {prefix}"},
        "es": {"outside_api": "los tickets solo abren rutas bajo {prefix}"},
        "fr": {"outside_api": "les tickets n'ouvrent que des chemins sous {prefix}"},
        "it": {"outside_api": "i ticket aprono solo percorsi sotto {prefix}"},
    },
)


class WebSocketTickets:
    """Issue and spend one-time tickets, each bound to one path."""

    def __init__(self, *, clock: Callable[[], float] = time.monotonic) -> None:
        self._clock = clock
        self._lock = threading.Lock()
        #: ticket -> (path, expires_at); insertion order is issue order.
        self._open: dict[str, tuple[str, float]] = {}

    def issue(self, path: str) -> str:
        """A new ticket that opens ``path`` once, within the time limit."""
        if not path.startswith(TICKET_PREFIX):
            raise ValueError(_T.text("outside_api", locale="en", prefix=TICKET_PREFIX))
        ticket = secrets.token_urlsafe(32)
        now = self._clock()
        with self._lock:
            self._drop_expired(now)
            while len(self._open) >= MAX_OPEN_TICKETS:
                del self._open[next(iter(self._open))]
            self._open[ticket] = (path, now + TICKET_TTL_SECONDS)
        return ticket

    def spend(self, path: str, ticket: str) -> bool:
        """Use ``ticket`` for ``path``: True once, if it was issued for that path
        and has not expired. A ticket presented for another path is used up."""
        if not ticket:
            return False
        with self._lock:
            held = self._open.pop(ticket, None)
        if held is None:
            return False
        issued_path, expires_at = held
        return issued_path == path and self._clock() < expires_at

    def _drop_expired(self, now: float) -> None:
        for ticket in [t for t, (_p, expires) in self._open.items() if expires <= now]:
            del self._open[ticket]


class TicketRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    #: The WebSocket's path, e.g. ``/api/market/installed/browser/screen``.
    path: str = Field(min_length=len(TICKET_PREFIX) + 1, max_length=512)


class TicketOut(BaseModel):
    model_config = ConfigDict(extra="forbid")

    ticket: str
    expires_in: float


def build_ws_ticket_router(tickets: WebSocketTickets) -> APIRouter:
    router = APIRouter(tags=["security"])

    @router.post("/api/ws-tickets", response_model=TicketOut)
    async def issue_ticket(body: TicketRequest) -> TicketOut:
        """A one-time ticket for opening the WebSocket at ``path``."""
        try:
            ticket = tickets.issue(body.path)
        except ValueError as exc:
            raise HTTPException(
                status_code=400, detail=_T("outside_api", prefix=TICKET_PREFIX)
            ) from exc
        return TicketOut(ticket=ticket, expires_in=TICKET_TTL_SECONDS)

    return router


__all__ = [
    "MAX_OPEN_TICKETS",
    "TICKET_PARAM",
    "TICKET_PREFIX",
    "TICKET_TTL_SECONDS",
    "TicketOut",
    "TicketRequest",
    "WebSocketTickets",
    "build_ws_ticket_router",
]
