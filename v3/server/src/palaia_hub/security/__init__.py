"""Cross-cutting security machinery (SPEC-502).

Small modules, each the single place one hardening rule is written
down so no caller re-derives it:

* :mod:`palaia_hub.security.files` — the on-disk posture every store shares
  (``0600`` files in a ``0700`` home, SQLite write-ahead siblings included).
* :mod:`palaia_hub.security.headers` — the response headers the browser
  surfaces answer with (content security policy, sniffing, referrer,
  framing, and HSTS where the hub is reachable over TLS).
* :mod:`palaia_hub.security.addon_origin` — requests that come from an
  add-on's own network, which the hub refuses.
* :mod:`palaia_hub.security.client_ip` — who a request is *from*, which the
  failed-attempt limiter keys on and which a reverse proxy in front of the
  hub otherwise flattens to one address.
* :mod:`palaia_hub.security.cross_site` — the changes under ``/api/*`` that
  another site's page could make through the owner's browser, refused in
  every mode (issue #587).
* :mod:`palaia_hub.security.own_address` — the addresses palaia answers at
  where no sign-in is asked for (issue #1447).
* :mod:`palaia_hub.security.cookie_names` — separate cookies for http and
  https under one host name.
* :mod:`palaia_hub.security.cookies` — the cookies a request carries, read
  by the admin gate and by the limiter that counts its refusals.
* :mod:`palaia_hub.security.ws_tickets` — the one-time tickets a WebSocket
  under ``/api/*`` must present, which the cross-site rule spends.

Nothing here opens anything, and the only state is those short-lived
tickets: this package is policy, applied by the modules that own the
resources.
"""

from __future__ import annotations

from .addon_origin import NETWORKS_NAME, AddonNetworks, AddonOriginMiddleware
from .client_ip import client_ip_for_scope
from .cookie_names import CookieNamesMiddleware
from .cookies import request_cookies
from .cross_site import CrossSiteRequestGuard
from .files import (
    DIR_MODE,
    FILE_MODE,
    SQLITE_SIBLING_SUFFIXES,
    enforce_private_mode,
    harden_directory,
    harden_file,
    harden_sqlite_database,
)
from .headers import (
    DASHBOARD_CSP,
    OAUTH_PAGE_CSP,
    SecurityHeadersMiddleware,
)
from .own_address import configured_names
from .ws_tickets import WebSocketTickets, build_ws_ticket_router

__all__ = [
    "DASHBOARD_CSP",
    "DIR_MODE",
    "FILE_MODE",
    "NETWORKS_NAME",
    "OAUTH_PAGE_CSP",
    "SQLITE_SIBLING_SUFFIXES",
    "AddonNetworks",
    "AddonOriginMiddleware",
    "CookieNamesMiddleware",
    "CrossSiteRequestGuard",
    "SecurityHeadersMiddleware",
    "WebSocketTickets",
    "build_ws_ticket_router",
    "client_ip_for_scope",
    "configured_names",
    "enforce_private_mode",
    "harden_directory",
    "harden_file",
    "harden_sqlite_database",
    "request_cookies",
]
