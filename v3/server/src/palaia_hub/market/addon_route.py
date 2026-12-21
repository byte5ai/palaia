"""The route a container add-on's traffic takes, as its health check reports it (issue #1204).

The browser add-on can send its traffic through a proxy or an exit node of
the owner's tailnet. A route that is down does not make the container
unhealthy (the screen keeps working, every page says what is wrong), so
Docker's health verdict does not show it. The image's health check prints
one JSON line instead, documented in palaia-browser's README ("Route
status")::

    {"mcp":"ok","route":{"route":"proxy","target":"proxy socks5://host:1080",
     "state":"reachable","detail":"proxy answers","checked_at":"…", …}}

With the direct route it is ``{"mcp":"ok","route":{"route":"direct"}}``.

Since palaia's network route (SPEC-709) the browser takes its route through
palaia: on a route its own proxy is palaia's route gateway, so what it
reports here is its connection to the gateway. The route palaia's
components use, and whether it works, is shown on the network page.

The text comes from inside the container, so it is read as untrusted: only
the known keys, only values of the expected type and form, each cut short
and stripped of control characters. Anything else, including an image that
prints no route at all, is "no route", never an error.
"""

from __future__ import annotations

import json
import re
from typing import Any, Literal

from pydantic import BaseModel, ConfigDict

RouteKind = Literal["direct", "proxy", "tailscale"]
RouteState = Literal["starting", "reachable", "unreachable"]

_KINDS: frozenset[str] = frozenset({"direct", "proxy", "tailscale"})
_STATES: frozenset[str] = frozenset({"starting", "reachable", "unreachable"})
#: The longest target or reason shown; the add-on's own are far shorter.
MAX_TEXT = 200
#: An ISO 8601 time as the add-on writes it, and nothing else.
_TIMESTAMP = re.compile(r"^\d{4}-\d{2}-\d{2}T\d{2}:\d{2}:\d{2}(\.\d{1,9})?(Z|[+-]\d{2}:\d{2})$")
_CONTROL = re.compile(r"[\x00-\x1f\x7f-\x9f\u2028\u2029\u200e\u200f\u202a-\u202e\u2066-\u2069]")


class AddonRouteOut(BaseModel):
    """Which way the add-on reaches the internet, and whether that works."""

    model_config = ConfigDict(extra="forbid")

    route: RouteKind
    #: Where it leaves, in the add-on's words ("proxy socks5://host:1080").
    target: str | None = None
    #: ``None`` with the direct route, or when the add-on did not say.
    state: RouteState | None = None
    #: Why, in plain words ("the exit node home-router is offline").
    detail: str | None = None
    #: When the add-on last checked the route (ISO 8601).
    checked_at: str | None = None


class AddonRouteStateOut(BaseModel):
    """``GET /api/market/installed/{key}/route``."""

    model_config = ConfigDict(extra="forbid")

    route: AddonRouteOut | None = None


def _text(value: Any) -> str | None:
    if not isinstance(value, str):
        return None
    cleaned = " ".join(_CONTROL.sub(" ", value).split())
    if not cleaned:
        return None
    return cleaned if len(cleaned) <= MAX_TEXT else cleaned[: MAX_TEXT - 1] + "…"


def parse_route(output: str | None) -> AddonRouteOut | None:
    """The route in a health check's output, or ``None`` when it names none."""
    if not output:
        return None
    try:
        report = json.loads(output)
    except ValueError:
        return None
    if not isinstance(report, dict):
        return None
    route = report.get("route")
    if not isinstance(route, dict):
        return None
    kind = route.get("route")
    if not isinstance(kind, str) or kind not in _KINDS:
        return None
    if kind == "direct":
        return AddonRouteOut(route="direct")
    state = route.get("state")
    checked_at = route.get("checked_at")
    return AddonRouteOut(
        route=kind,  # type: ignore[arg-type]
        target=_text(route.get("target")),
        state=state if isinstance(state, str) and state in _STATES else None,  # type: ignore[arg-type]
        detail=_text(route.get("detail")),
        checked_at=(
            checked_at if isinstance(checked_at, str) and _TIMESTAMP.match(checked_at) else None
        ),
    )


def on_network_route(
    reported: AddonRouteOut | None, kind: RouteKind, target: str | None
) -> AddonRouteOut | None:
    """What the owner sees for an add-on on palaia's network route (SPEC-709).

    Such an add-on's own proxy is palaia's route gateway, so it reports that
    connection ("proxy http://palaia-route:3128"). Shown instead: the route
    it is on (``kind``) and where that leaves (``target``, e.g. ``proxy
    socks5://proxy.example.net:1080`` or ``exit node home-router``), with
    the add-on's own state and reason. An add-on that still reports the
    direct route (not yet restarted onto the new one) is shown as it is.
    """
    if kind == "direct" or reported is None or reported.route == "direct":
        return reported
    return reported.model_copy(update={"route": kind, "target": target})


__all__ = ["AddonRouteOut", "AddonRouteStateOut", "on_network_route", "parse_route"]
