"""Requests from add-ons are refused (issue #1450).

The hub calls its add-ons, never the other way round: no add-on, script
step or route gateway has a reason to open the dashboard's API, an MCP
endpoint or the sign-in. So whatever comes from a network the add-on
supervisor made is refused here, on both doors and in every mode.

**Which networks.** The supervisor writes the address ranges of its own
networks to :data:`NETWORKS_NAME` in the control folder both containers
share, before a container starts on a new one. The hub reads the file again
whenever it changed. Only those ranges count: the owner's other containers,
their local network and their tailnet are in none of them.

**Who is calling.** The packaged nginx says which address the connection
came from (:data:`PEER_HEADER`), which no caller can choose: nginx sets the
header itself. As with ``X-Forwarded-For`` (:mod:`.client_ip`) it counts
only from a loopback peer. The caller named by ``X-Forwarded-For`` is
checked as well: a proxy on the server may stand between the two.

**The gateway of a network is not one of its containers.** It is the
server's own address there, and also what a caller looks like whose address
Docker hides behind its own. Such a caller may just as well be the owner, so
nobody is refused for it; the dashboard sign-in is the control there.
"""

from __future__ import annotations

import ipaddress
import json
import logging
from collections.abc import Awaitable, Callable, Iterable
from dataclasses import dataclass
from pathlib import Path
from typing import Any

from ..i18n import define_messages
from .client_ip import client_ip_for_scope, is_loopback

logger = logging.getLogger("palaia_hub.security")

Scope = dict[str, Any]
Receive = Callable[[], Awaitable[dict[str, Any]]]
Send = Callable[[dict[str, Any]], Awaitable[None]]
ASGIApp = Callable[[Scope, Receive, Send], Awaitable[None]]

#: The file in the control folder (``PALAIA_ADDONS_CONTROL_DIR``).
NETWORKS_NAME = "networks.json"
#: The address nginx was connected from (``deploy/nginx.conf.template``).
PEER_HEADER = b"x-palaia-peer"

_T = define_messages(
    "security.addon_origin",
    {
        "en": {"refused": "Add-ons cannot open palaia itself."},
        "de": {"refused": "Add-ons können palaia selbst nicht öffnen."},
        "es": {"refused": "Los complementos no pueden abrir palaia."},
        "fr": {"refused": "Les modules ne peuvent pas ouvrir palaia."},
        "it": {"refused": "I componenti aggiuntivi non possono aprire palaia."},
    },
)


@dataclass(frozen=True, slots=True)
class AddonNetwork:
    """One address range of a network the supervisor made."""

    subnet: str
    #: The server's own address in it; empty when Docker names none.
    gateway: str = ""


def networks_json(networks: Iterable[AddonNetwork]) -> str:
    return json.dumps({"networks": [{"subnet": n.subnet, "gateway": n.gateway} for n in networks]})


_Address = ipaddress.IPv4Address | ipaddress.IPv6Address
_Network = ipaddress.IPv4Network | ipaddress.IPv6Network


def _parse(text: str) -> list[tuple[_Network, _Address | None]]:
    return [
        (
            ipaddress.ip_network(item["subnet"], strict=False),
            # Docker may write a gateway with its prefix length.
            ipaddress.ip_address(item["gateway"].partition("/")[0]) if item["gateway"] else None,
        )
        for item in json.loads(text)["networks"]
    ]


class AddonNetworks:
    """The networks add-ons run on, as the supervisor last wrote them."""

    def __init__(self, path: Path) -> None:
        self._path = path
        self._seen: tuple[int, int, int] | None = None
        self._networks: list[tuple[_Network, _Address | None]] = []

    def _refresh(self) -> None:
        try:
            stat = self._path.stat()
        except OSError:
            # No supervisor here (yet): no add-ons either.
            self._seen, self._networks = None, []
            return
        seen = (stat.st_ino, stat.st_mtime_ns, stat.st_size)
        if seen == self._seen:
            return
        self._seen = seen
        try:
            self._networks = _parse(self._path.read_text(encoding="utf-8"))
        except (OSError, ValueError, KeyError, TypeError, AttributeError) as exc:
            # What was known before stays in force.
            logger.warning("could not read the add-ons' networks: %s", exc)

    def contains(self, address: str) -> bool:
        """Whether ``address`` is a container's on one of the networks."""
        self._refresh()
        if not self._networks:
            return False
        try:
            ip = ipaddress.ip_address(address)
        except ValueError:
            return False
        if isinstance(ip, ipaddress.IPv6Address) and ip.ipv4_mapped is not None:
            ip = ip.ipv4_mapped
        return any(ip in network and ip != gateway for network, gateway in self._networks)


def _peer(scope: Scope) -> str:
    """The address the connection to palaia came from."""
    client = scope.get("client")
    peer = str(client[0]) if client else ""
    if is_loopback(peer):
        for name, value in scope.get("headers") or ():
            if name == PEER_HEADER:
                return bytes(value).decode("latin-1").strip() or peer
    return peer


class AddonOriginMiddleware:
    """Refuse every request and WebSocket that comes from an add-on."""

    def __init__(self, app: ASGIApp, *, networks: AddonNetworks) -> None:
        self.app = app
        self.networks = networks

    async def __call__(self, scope: Scope, receive: Receive, send: Send) -> None:
        if scope["type"] not in ("http", "websocket") or not (
            self.networks.contains(_peer(scope))
            or self.networks.contains(client_ip_for_scope(scope))
        ):
            await self.app(scope, receive, send)
            return
        if scope["type"] == "websocket":
            await send({"type": "websocket.close", "code": 4403})
            return
        body = json.dumps({"error": "addon_refused", "detail": _T("refused")}).encode()
        await send(
            {
                "type": "http.response.start",
                "status": 403,
                "headers": [
                    (b"content-type", b"application/json"),
                    (b"content-length", str(len(body)).encode()),
                    (b"cache-control", b"no-store"),
                ],
            }
        )
        await send({"type": "http.response.body", "body": body})


__all__ = [
    "NETWORKS_NAME",
    "PEER_HEADER",
    "AddonNetwork",
    "AddonNetworks",
    "AddonOriginMiddleware",
    "networks_json",
]
