"""What the hub, the supervisor, the route gateway and the tests share (SPEC-709).

Kept free of the hub's own modules so the gateway and the supervisor import
it without pulling in the rest of palaia.
"""

from __future__ import annotations

import hashlib
import hmac
import ipaddress
import json
import re
from collections.abc import Mapping
from typing import Any, Literal

RouteKind = Literal["direct", "proxy", "tailscale"]
ROUTE_KINDS: tuple[RouteKind, ...] = ("direct", "proxy", "tailscale")
#: An override may also say "use the server-wide route".
OverrideChoice = Literal["default", "direct", "proxy", "tailscale"]
OVERRIDE_CHOICES: tuple[OverrideChoice, ...] = ("default", "direct", "proxy", "tailscale")

AI_TOOLS: tuple[str, ...] = ("claude", "codex", "agy", "grok")

#: The secret-store names of the two route credentials.
PROXY_PASSWORD_SECRET = "network-proxy-password"
TAILSCALE_AUTH_KEY_SECRET = "network-tailscale-auth-key"
ROUTE_SECRETS: tuple[str, ...] = (PROXY_PASSWORD_SECRET, TAILSCALE_AUTH_KEY_SECRET)

#: The route gateway (container name, its network, the alias it has on the
#: networks of routed add-ons and script steps, its volume and its port).
GATEWAY_CONTAINER = "palaia-route"
GATEWAY_NETWORK = "palaia-route"
GATEWAY_ALIAS = "palaia-route"
GATEWAY_VOLUME = "palaia-route-data"
GATEWAY_PORT = 3128
GATEWAY_CONFIG_ENV = "PALAIA_ROUTE_CONFIG"
#: The ``version`` of ``PALAIA_ROUTE_CONFIG``. 2: every component credential
#: is bound to the component's route (:func:`route_binding`, #1269).
GATEWAY_CONFIG_VERSION = 2

#: Where a probe asks which address a request came from (``ip=`` line).
ADDRESS_SERVICE_URL = "https://www.cloudflare.com/cdn-cgi/trace"

#: Destinations that always stay direct (SPEC-709 "Local and tailnet").
LOCAL_NETWORKS: tuple[str, ...] = (
    "127.0.0.0/8",
    "::1/128",
    "10.0.0.0/8",
    "172.16.0.0/12",
    "192.168.0.0/16",
    "169.254.0.0/16",
    "100.64.0.0/10",
    "fc00::/7",
    "fe80::/10",
    "fd7a:115c:a1e0::/48",
)
LOCAL_SUFFIXES: tuple[str, ...] = (".local", ".internal", ".lan", ".home.arpa", ".ts.net")
_LOCAL_NETS = tuple(ipaddress.ip_network(n) for n in LOCAL_NETWORKS)

#: ``NO_PROXY`` as every routed process gets it.
NO_PROXY = ",".join(["localhost", *LOCAL_NETWORKS[:1], "::1", *LOCAL_NETWORKS[2:], *LOCAL_SUFFIXES])

#: The proxy variables a routed process gets (values filled per component).
PROXY_ENV_NAMES: tuple[str, ...] = (
    "HTTPS_PROXY",
    "HTTP_PROXY",
    "https_proxy",
    "http_proxy",
    "NO_PROXY",
    "no_proxy",
    "NODE_USE_ENV_PROXY",
)

_TAG = re.compile(r"^[a-z0-9]{1,16}$")
_ADDON_KEY = re.compile(r"^[a-z0-9][a-z0-9-]{0,47}$")
_USERNAME = re.compile(
    r"^(hub|addon-[a-z0-9][a-z0-9-]{0,47}|aitool-(?:claude|codex|agy|grok))"
    r"(?:\.([a-z0-9]{1,16}))?$"
)


def component_id_ok(component: str) -> bool:
    """Whether ``component`` is ``hub``, ``addon:<key>`` or ``aitool:<tool>``."""
    if component == "hub":
        return True
    kind, _, name = component.partition(":")
    if kind == "addon":
        return bool(_ADDON_KEY.match(name))
    if kind == "aitool":
        return name in AI_TOOLS
    return False


def gateway_user(component: str, tag: str | None = None) -> str:
    """The gateway user name for ``component`` (``addon:x`` → ``addon-x``)."""
    if not component_id_ok(component):
        raise ValueError(f"unknown component {component!r}")
    base = component.replace(":", "-")
    if tag is None:
        return base
    if not _TAG.match(tag):
        raise ValueError("a tag is 1-16 lowercase letters or digits")
    return f"{base}.{tag}"


def component_of_user(username: str) -> str | None:
    """The gateway route key (``addon-x``) a user name belongs to, or ``None``."""
    match = _USERNAME.match(username)
    return match.group(1) if match else None


def route_binding(config: Mapping[str, Any], kind: str) -> str:
    """What a component's gateway credential is bound to (SPEC-709
    "Consistency", #1269): its route in the gateway configuration
    ``config``, the route's kind and its whole upstream section (address,
    user name and credential of the proxy, or exit node and auth key).

    The hub mints a component's credential from the configuration the owner
    wants; the gateway checks it against the configuration it runs. So a
    credential opens the gateway only while the gateway runs exactly the
    route the owner wants for that component: one handed out for a later
    route is refused by a gateway still running an earlier one, and one
    from an earlier route is refused once the gateway runs the new one.
    Never leaves the hub or the gateway; only the password derived from it
    does.
    """
    upstream = config.get(kind) if kind in ("proxy", "tailscale") else None
    canonical = json.dumps(
        {"kind": kind, "upstream": upstream},
        sort_keys=True,
        separators=(",", ":"),
        ensure_ascii=True,
    )
    return hashlib.sha256(canonical.encode("ascii")).hexdigest()


def gateway_password(key: str, username: str, binding: str) -> str:
    """The password the gateway expects for ``username`` on the route
    ``binding`` stands for (:func:`route_binding`; SPEC-709)."""
    message = f"palaia-route:{username}:{binding}".encode()
    return hmac.new(bytes.fromhex(key), message, hashlib.sha256).hexdigest()[:40]


def status_token(key: str) -> str:
    """The bearer token of the gateway's ``/status`` and ``/probe``."""
    digest = hmac.new(bytes.fromhex(key), b"palaia-route-status", hashlib.sha256)
    return digest.hexdigest()[:40]


def proxy_url_for(
    key: str, component: str, host: str, *, binding: str, tag: str | None = None
) -> str:
    """``http://user:password@host:3128`` for ``component`` on the route
    ``binding`` stands for (IPv6 hosts bracketed)."""
    user = gateway_user(component, tag)
    shown = f"[{host}]" if ":" in host and not host.startswith("[") else host
    return f"http://{user}:{gateway_password(key, user, binding)}@{shown}:{GATEWAY_PORT}"


def proxy_env(proxy_url: str) -> dict[str, str]:
    """The proxy variables for a routed process."""
    return {
        "HTTPS_PROXY": proxy_url,
        "HTTP_PROXY": proxy_url,
        "https_proxy": proxy_url,
        "http_proxy": proxy_url,
        "NO_PROXY": NO_PROXY,
        "no_proxy": NO_PROXY,
        "NODE_USE_ENV_PROXY": "1",
    }


def is_local_address(address: str) -> bool:
    """Whether an IP address is loopback, private, link-local or in a tailnet."""
    try:
        ip = ipaddress.ip_address(address.strip("[]").split("%", 1)[0])
    except ValueError:
        return False
    if isinstance(ip, ipaddress.IPv6Address) and ip.ipv4_mapped is not None:
        ip = ip.ipv4_mapped
    return any(ip in net for net in _LOCAL_NETS if net.version == ip.version)


def is_local_name(host: str) -> bool:
    """Whether a host name stays direct without a lookup: ``localhost``, a
    single label (``nas``), a local suffix, or a local IP literal."""
    name = host.strip("[]").rstrip(".").lower()
    if not name:
        return False
    if is_local_address(name):
        return True
    try:
        ipaddress.ip_address(name)
        return False
    except ValueError:
        pass
    if name == "localhost" or name.endswith(".localhost") or "." not in name:
        return True
    return name.endswith(LOCAL_SUFFIXES)


__all__ = [
    "ADDRESS_SERVICE_URL",
    "AI_TOOLS",
    "GATEWAY_ALIAS",
    "GATEWAY_CONFIG_ENV",
    "GATEWAY_CONFIG_VERSION",
    "GATEWAY_CONTAINER",
    "GATEWAY_NETWORK",
    "GATEWAY_PORT",
    "GATEWAY_VOLUME",
    "LOCAL_NETWORKS",
    "LOCAL_SUFFIXES",
    "NO_PROXY",
    "OVERRIDE_CHOICES",
    "PROXY_ENV_NAMES",
    "PROXY_PASSWORD_SECRET",
    "ROUTE_KINDS",
    "ROUTE_SECRETS",
    "TAILSCALE_AUTH_KEY_SECRET",
    "OverrideChoice",
    "RouteKind",
    "component_id_ok",
    "component_of_user",
    "gateway_password",
    "gateway_user",
    "is_local_address",
    "is_local_name",
    "proxy_env",
    "proxy_url_for",
    "route_binding",
    "status_token",
]
