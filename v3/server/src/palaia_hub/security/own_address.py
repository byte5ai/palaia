"""The addresses palaia answers at without a sign-in.

Where the dashboard asks for no sign-in, whoever can open palaia's address may
use it, so palaia answers there only at an address of its own. A request passes
when the name it was sent to is

* an IP address, ``localhost`` or a name with no dot (a host or container name),
* a name under a suffix nobody can register on the internet
  (:data:`PRIVATE_SUFFIXES`), or a tailnet name,
* a name the owner configured: the issuer, the public address, or one listed in
  ``dashboard.trusted_hosts``, or
* any name a browser opened over https. A browser sends ``Sec-Fetch-Site``
  only to a server that proved its name with a certificate (or to this
  machine), and no page can set that header.

Everything else gets a 421 that says what to do. A request the sign-in gate
admitted (:data:`palaia_hub.admin_session.OWNER_SCOPE_KEY`) is not looked at:
the session is bound to its address already.

``/mcp`` takes its own tokens and is called by programs, which reach palaia by
any name. Only the ``Origin`` a browser adds is checked there.
"""

from __future__ import annotations

import ipaddress
from collections.abc import Iterable
from typing import TYPE_CHECKING
from urllib.parse import urlsplit

if TYPE_CHECKING:  # pragma: no cover - typing only
    from ..config import HubConfig

#: Suffixes that never belong to a stranger: reserved for private use, or
#: handed out by a home router or by Tailscale.
PRIVATE_SUFFIXES = (
    "local",
    "localhost",
    "localdomain",
    "lan",
    "home",
    "internal",
    "intranet",
    "intern",
    "localnet",
    "corp",
    "private",
    "test",
    "home.arpa",
    "fritz.box",
    "speedport.ip",
    "attlocal.net",
    "ts.net",
)


def host_name(host: str) -> str:
    """The bare, lower-case name in a ``Host`` header; ``""`` if there is none."""
    try:
        name = urlsplit(f"//{host.strip()}").hostname or ""
    except ValueError:
        return ""
    return name.rstrip(".").lower()


def _is_private_name(name: str) -> bool:
    if "." not in name and ":" not in name:
        return True
    try:
        ipaddress.ip_address(name)
    except ValueError:
        return any(name.endswith(f".{suffix}") or name == suffix for suffix in PRIVATE_SUFFIXES)
    return True


def configured_names(config: HubConfig) -> frozenset[str]:
    """The names the owner told palaia about."""
    urls = (config.oauth.issuer, config.exposure.public_url)
    names = {host_name(urlsplit(url).netloc) for url in urls if url}
    names.update(host_name(entry) for entry in config.dashboard.trusted_hosts)
    return frozenset(names - {""})


def is_own_address(host: str, names: Iterable[str]) -> bool:
    """Is ``host`` (a ``Host`` header, or the host of an ``Origin``) palaia's own?"""
    name = host_name(host)
    return bool(name) and (_is_private_name(name) or name in names)


__all__ = ["PRIVATE_SUFFIXES", "configured_names", "host_name", "is_own_address"]
