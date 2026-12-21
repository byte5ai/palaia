"""The interface the rest of the hub uses to apply the network route (SPEC-709).

:class:`palaia_hub.netroute.service.NetworkRouteService` implements
:class:`RouteProvider`. The AI tools, the add-on install service and the
hub's HTTP transport depend only on this protocol, so their tests use
:class:`DirectRoutes` or a fake.

Fail closed: when a component's route is ``proxy`` or ``tailscale`` but the
route gateway cannot be reached, nothing may fall back to direct.
:meth:`RouteProvider.helper_route` then raises :class:`RouteUnavailable`
(the caller refuses to start the tool and shows the reason),
:meth:`RouteProvider.hub_route` returns a :class:`HubRoute` with ``error``
set, and the add-on and script-step environments point at the gateway's
alias, which nothing else answers. None of them ever returns "direct" for a
component that is not on ``direct``.
"""

from __future__ import annotations

from dataclasses import dataclass
from typing import TYPE_CHECKING, Literal, Protocol

from .common import RouteKind

if TYPE_CHECKING:
    from .settings import NetworkSettings

#: How an add-on takes the route (catalog ``network_route``).
AddonRouteMode = Literal["env", "settings", "ignored"]


class RouteUnavailable(RuntimeError):
    """A component's route is not ``direct`` but cannot be used right now.

    The message is plain words for the owner and holds no secret.
    """


@dataclass(frozen=True)
class ProcessRoute:
    """The route for one process the helper starts (SPEC-709 "Host helper")."""

    #: ``http://<user>:<password>@<host>:<port>`` of the route gateway.
    proxy: str
    #: ``NO_PROXY`` for the process.
    no_proxy: str

    def as_helper(self) -> dict[str, str]:
        """The ``route`` value of a helper request."""
        return {"proxy": self.proxy, "no_proxy": self.no_proxy}


@dataclass(frozen=True)
class HubRoute:
    """The route of the hub's own outbound HTTP right now."""

    kind: RouteKind
    #: The gateway URL with the hub's credential; ``None`` for ``direct`` or
    #: when the gateway is not reachable (then ``error`` says why).
    proxy_url: str | None = None
    #: Why a non-direct route cannot be used now (plain words, no secret).
    error: str | None = None


class RouteProvider(Protocol):
    """What the hub's components ask about the network route."""

    def kind_for(self, component: str) -> RouteKind:
        """The route in effect for ``component`` (``hub``, ``addon:<key>``,
        ``aitool:<tool>``)."""
        ...

    def hub_route(self) -> HubRoute:
        """The hub's own route (synchronous: called per outbound connection)."""
        ...

    async def helper_route(self, tool: str, *, tag: str | None = None) -> ProcessRoute | None:
        """The route for an AI tool's process, ``None`` for ``direct``.

        ``tag`` (1-16 lowercase letters or digits) marks one run, so the
        gateway's count shows whether that run's traffic went through it.
        Raises :class:`RouteUnavailable` when the route cannot be used now.
        """
        ...

    async def addon_route_env(self, addon_key: str, mode: AddonRouteMode) -> dict[str, str] | None:
        """The environment that puts add-on ``addon_key`` on its route, or
        ``None`` for ``direct``. ``mode`` ``env``: the proxy variables;
        ``settings``: ``ROUTE``/``PROXY_URL``/``PROXY_USERNAME``/
        ``PROXY_PASSWORD``; ``ignored``: the proxy variables as well (the
        add-on still has no other way out)."""
        ...

    async def job_route_env(self) -> dict[str, str] | None:
        """The environment of a script step with network access (it follows
        the hub's route), or ``None`` for ``direct``."""
        ...

    async def tool_used(self, tool: str, tag: str | None, *, network_expected: bool) -> None:
        """An AI tool operation tagged ``tag`` finished. With
        ``network_expected`` (a run, a sign-in, an install), a route that saw
        no connection from it marks the tool as ignoring the route."""
        ...


class DirectRoutes:
    """Every component on ``direct``: the default, and for tests."""

    def kind_for(self, component: str) -> RouteKind:
        return "direct"

    def hub_route(self) -> HubRoute:
        return HubRoute(kind="direct")

    async def helper_route(self, tool: str, *, tag: str | None = None) -> ProcessRoute | None:
        return None

    async def addon_route_env(self, addon_key: str, mode: AddonRouteMode) -> dict[str, str] | None:
        return None

    async def job_route_env(self) -> dict[str, str] | None:
        return None

    async def tool_used(self, tool: str, tag: str | None, *, network_expected: bool) -> None:
        return None


class ConfiguredRoutes:
    """The saved route, for a palaia command outside the running server.

    Only the running server has the route gateway's address and key, so a
    command such as ``palaia curator`` or ``palaia doctor`` cannot use a
    ``proxy`` or ``tailscale`` route. It must not go out directly instead:
    every component on such a route is refused here with a plain reason, and
    only components on ``direct`` connect.
    """

    def __init__(self, settings: NetworkSettings) -> None:
        self._settings = settings

    def kind_for(self, component: str) -> RouteKind:
        return self._settings.kind_for(component)

    def _reason(self, component: str) -> str:
        return (
            f"{component} is set to the network route ({self.kind_for(component)}), which only "
            "palaia's running server can use; this command does not connect directly instead"
        )

    def hub_route(self) -> HubRoute:
        kind = self.kind_for("hub")
        if kind == "direct":
            return HubRoute(kind="direct")
        return HubRoute(kind=kind, error=self._reason("palaia"))

    async def helper_route(self, tool: str, *, tag: str | None = None) -> ProcessRoute | None:
        if self.kind_for(f"aitool:{tool}") == "direct":
            return None
        raise RouteUnavailable(self._reason(tool))

    async def addon_route_env(self, addon_key: str, mode: AddonRouteMode) -> dict[str, str] | None:
        if self.kind_for(f"addon:{addon_key}") == "direct":
            return None
        raise RouteUnavailable(self._reason(addon_key))

    async def job_route_env(self) -> dict[str, str] | None:
        if self.kind_for("hub") == "direct":
            return None
        raise RouteUnavailable(self._reason("palaia"))

    async def tool_used(self, tool: str, tag: str | None, *, network_expected: bool) -> None:
        return None


__all__ = [
    "AddonRouteMode",
    "ConfiguredRoutes",
    "DirectRoutes",
    "HubRoute",
    "ProcessRoute",
    "RouteProvider",
    "RouteUnavailable",
]
