"""MCP mounts that answer at their own address, with or without the slash.

Every MCP surface the hub serves (a gateway profile at ``/mcp/<profile>``,
the hub-wide families at ``/mcp/hub``, ``/mcp/stash`` and the rest) is a
FastMCP streamable-HTTP app served at its mount's root
(``http_app(path="/")``). A plain :class:`starlette.routing.Mount` only
matches ``<path>/...``, so the bare address, which is the one the dashboard,
the docs and the "Add to Claude" button hand out, matched nothing.
Starlette's ``redirect_slashes`` then answered it with a 307 to the slashed
form, and a client that does not follow that redirect never reached palaia:
Claude's connector check reported "Not found · 307" (issue #705), and the
Claude Desktop bundle's proxy (``tools/build-mcpb/proxy``) posts with
``node:http``, which follows no redirect at all.

:class:`McpMount` serves the bare address itself. A request for exactly the
mount path goes to the mounted app as if it had carried the trailing slash:
same method, headers, body and query, no round trip. ``/mcp/default`` and
``/mcp/default/`` therefore get the same answer, including the 401 with its
RFC 9728 ``resource_metadata`` pointer. Only that one exact path is added:
anything longer must still match ``<path>/...`` as before, so an
unregistered path under ``/mcp`` stays a 404.
"""

from __future__ import annotations

from typing import Any

from starlette.applications import Starlette
from starlette.routing import Match, Mount
from starlette.types import ASGIApp, Scope


class McpMount(Mount):
    """A :class:`~starlette.routing.Mount` that also matches its bare path.

    Starlette's own match is tried first and wins whenever it applies. Only
    when it does not, and the request path plus one ``/`` would match, is
    the request taken: that is exactly the mount path itself (any longer
    path that matches with a slash appended already matched without it).
    The child scope then carries the slashed ``path`` and ``raw_path``, so
    the mounted app routes the request to its root route.
    """

    def matches(self, scope: Scope) -> tuple[Match, Scope]:
        match, child_scope = super().matches(scope)
        if match is not Match.NONE or scope["type"] not in ("http", "websocket"):
            return match, child_scope
        path = str(scope["path"])
        if path.endswith("/"):
            return Match.NONE, {}
        slashed: dict[str, Any] = {**scope, "path": f"{path}/"}
        raw_path = scope.get("raw_path")
        if isinstance(raw_path, bytes):
            slashed["raw_path"] = raw_path + b"/"
        match, child_scope = super().matches(slashed)
        if match is not Match.FULL:
            return Match.NONE, {}
        child_scope["path"] = slashed["path"]
        if "raw_path" in slashed:
            child_scope["raw_path"] = slashed["raw_path"]
        return match, child_scope


def mount_mcp(app: Starlette, path: str, asgi_app: ASGIApp) -> None:
    """``app.mount(path, asgi_app)``, as an :class:`McpMount`.

    Appended to the app's route list like ``app.mount()`` does, so the
    registration order (the more specific ``/mcp/<family>`` mounts before
    the gateway's ``/mcp``) keeps deciding which mount a request reaches.
    """
    app.router.routes.append(McpMount(path, app=asgi_app))


__all__ = ["McpMount", "mount_mcp"]
