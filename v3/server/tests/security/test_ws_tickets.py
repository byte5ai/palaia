"""One-time tickets for WebSockets under /api/* (issue #493)."""

from __future__ import annotations

import pytest

from palaia_hub.security.ws_tickets import (
    MAX_OPEN_TICKETS,
    TICKET_TTL_SECONDS,
    WebSocketTickets,
)

SCREEN = "/api/market/installed/browser/screen"


class Clock:
    def __init__(self) -> None:
        self.now = 1000.0

    def __call__(self) -> float:
        return self.now


def test_a_ticket_opens_its_path_once() -> None:
    tickets = WebSocketTickets()
    ticket = tickets.issue(SCREEN)
    assert tickets.spend(SCREEN, ticket) is True
    assert tickets.spend(SCREEN, ticket) is False


def test_a_ticket_for_another_path_opens_nothing_and_is_used_up() -> None:
    tickets = WebSocketTickets()
    ticket = tickets.issue("/api/market/installed/other/screen")
    assert tickets.spend(SCREEN, ticket) is False
    assert tickets.spend("/api/market/installed/other/screen", ticket) is False


def test_a_ticket_expires() -> None:
    clock = Clock()
    tickets = WebSocketTickets(clock=clock)
    ticket = tickets.issue(SCREEN)
    clock.now += TICKET_TTL_SECONDS
    assert tickets.spend(SCREEN, ticket) is False


def test_tickets_are_random_and_unguessable() -> None:
    tickets = WebSocketTickets()
    issued = {tickets.issue(SCREEN) for _ in range(50)}
    assert len(issued) == 50
    assert all(len(t) >= 40 for t in issued)
    assert tickets.spend(SCREEN, "") is False
    assert tickets.spend(SCREEN, "guessed") is False


def test_open_tickets_are_bounded_oldest_dropped_first() -> None:
    tickets = WebSocketTickets()
    first = tickets.issue(SCREEN)
    rest = [tickets.issue(SCREEN) for _ in range(MAX_OPEN_TICKETS)]
    assert tickets.spend(SCREEN, first) is False
    assert tickets.spend(SCREEN, rest[-1]) is True


def test_tickets_open_only_paths_under_api() -> None:
    with pytest.raises(ValueError):
        WebSocketTickets().issue("/mcp/default")
