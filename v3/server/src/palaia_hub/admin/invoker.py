"""Run one of the hub's own HTTP routes in-process, for an admin tool (SPEC-703).

Principle 1 of SPEC-703 is parity "through the same service code (no second
implementation)". The strictest form of that is the one used here: an admin
tool does not re-implement what a dashboard route does, it *runs that route*
— the same handler, the same request model, the same validation, the same
events and audit lines — by handing an ASGI request straight to the app's
router.

What the request skips, on purpose, is the HTTP middleware stack: the
browser-facing guards (the admin session gate, the cross-site guard, the
cloud-entry door, the sign-in rate limiter, the security headers). Those
decide whether a *browser request* may reach a route; an admin tool call
has already been decided on by :class:`palaia_hub.admin.guard.AdminGuard`
(the connection holds ``hub:admin``), and nothing outside this process can
produce a request through this path — it exists only as a Python call. The
chain that remains is FastAPI's own innermost part (exception handlers, the
request's exit stack, the router), built exactly as
``FastAPI.build_middleware_stack`` builds it.

Only routes a tool names can be reached: :meth:`RouteInvoker.call` takes a
route *template* that must be one the app mounts, and fills its path
parameters itself. A value can never change which route answers — a
parameter that is not a ``:path`` parameter may not contain ``/``, and none
may be ``.``/``..`` or carry a control character.
"""

from __future__ import annotations

import asyncio
import json
import re
from collections.abc import Iterable, Iterator, Mapping
from dataclasses import dataclass
from typing import Any
from urllib.parse import quote, urlencode

from fastapi import FastAPI
from fastapi.middleware.asyncexitstack import AsyncExitStackMiddleware
from starlette.middleware.exceptions import ExceptionMiddleware
from starlette.routing import Route
from starlette.types import ASGIApp, Message

from ..admin_session import ADMIN_TOOL_OWNER, OWNER_SCOPE_KEY

#: ``{name}`` or ``{name:converter}`` in a route template.
_PARAM_RE = re.compile(r"\{([A-Za-z_][A-Za-z0-9_]*)(?::([A-Za-z_]+))?\}")
_CONTROL_RE = re.compile(r"[\x00-\x1f\x7f]")

#: The ``Host`` an in-process request carries. Not a real name; no route
#: answers differently for it.
_INTERNAL_HOST = "palaia.admin-tool"


class RouteNotMounted(LookupError):  # noqa: N818 - reads as a sentence at the raise site
    """The route a tool names is not part of this hub (the feature is not set up)."""


class RouteParamError(ValueError):
    """A path parameter value that could address a different route."""


@dataclass(frozen=True)
class RouteResponse:
    """What the route answered."""

    status: int
    #: The parsed JSON body; for an NDJSON stream, the list of its lines.
    body: Any
    content_type: str

    @property
    def ok(self) -> bool:
        return 200 <= self.status < 300

    def detail(self) -> str:
        """The route's error message, in its own words."""
        body = self.body
        if isinstance(body, dict) and "detail" in body:
            detail = body["detail"]
            if isinstance(detail, str):
                return detail
            if isinstance(detail, list):
                return "; ".join(_validation_line(item) for item in detail)
            return json.dumps(detail)
        if isinstance(body, str) and body:
            return body
        return f"palaia answered with status {self.status}."


def _validation_line(item: Any) -> str:
    if not isinstance(item, dict):
        return str(item)
    where = ".".join(str(part) for part in item.get("loc", ()) if part not in ("body", "query"))
    message = str(item.get("msg", "invalid value"))
    return f"{where}: {message}" if where else message


def walk_routes(routes: Iterable[Any]) -> Iterator[Route]:
    """Every route of an app, following included routers.

    This FastAPI version keeps an included router as one opaque entry
    (``original_router``) rather than splicing its routes into ``app.routes``
    — the same walk ``tests/security/test_threat_model_coverage.py`` uses.
    """
    for route in routes:
        original = getattr(route, "original_router", None)
        if original is not None:
            yield from walk_routes(original.routes)
        elif isinstance(route, Route):
            yield route


def fill_path(template: str, params: Mapping[str, str]) -> tuple[str, str]:
    """``template`` with ``params`` put in: ``(decoded path, encoded raw path)``.

    Raises :class:`RouteParamError` for a missing parameter or a value that
    could make the router pick a different route than ``template``.
    """
    path_parts: list[str] = []
    raw_parts: list[str] = []
    cursor = 0
    for match in _PARAM_RE.finditer(template):
        name, converter = match.group(1), match.group(2)
        literal = template[cursor : match.start()]
        path_parts.append(literal)
        raw_parts.append(literal)
        cursor = match.end()
        if name not in params:
            raise RouteParamError(f"{name} is required.")
        value = str(params[name])
        if not value or _CONTROL_RE.search(value):
            raise RouteParamError(f"{name} must be a plain, non-empty value.")
        segments = value.split("/")
        if converter != "path" and len(segments) > 1:
            raise RouteParamError(f"{name} must not contain '/'.")
        if any(segment in ("", ".", "..") for segment in segments):
            raise RouteParamError(f"{name} must not contain empty, '.' or '..' parts.")
        path_parts.append(value)
        raw_parts.append(quote(value, safe="/" if converter == "path" else ""))
    path_parts.append(template[cursor:])
    raw_parts.append(template[cursor:])
    return "".join(path_parts), "".join(raw_parts)


def template_params(template: str) -> list[str]:
    """The path parameter names of ``template``, in order."""
    return [match.group(1) for match in _PARAM_RE.finditer(template)]


class RouteInvoker:
    """Calls the app's routes in-process. Built empty; :meth:`bind` gives it the app."""

    def __init__(self) -> None:
        self._app: FastAPI | None = None
        self._inner: ASGIApp | None = None
        self._mounted: frozenset[tuple[str, str]] = frozenset()

    @property
    def bound(self) -> bool:
        return self._app is not None

    def bind(self, app: FastAPI) -> None:
        """Use ``app``'s routes from now on.

        The chain is FastAPI's own innermost part (see the module
        docstring): its exception handlers (minus the 500 handler, which
        FastAPI also keeps outside) around the request exit stack around
        the router.
        """
        handlers = {
            key: value
            for key, value in app.exception_handlers.items()
            if key not in (500, Exception)
        }
        self._app = app
        self._inner = ExceptionMiddleware(
            AsyncExitStackMiddleware(app.router), handlers=handlers, debug=app.debug
        )
        self._mounted = frozenset(self.routes())

    def routes(self) -> list[tuple[str, str]]:
        """Every ``(method, template)`` the bound app mounts."""
        if self._app is None:
            return []
        pairs: list[tuple[str, str]] = []
        for route in walk_routes(self._app.routes):
            for method in route.methods or ():
                pairs.append((method, route.path))
        return pairs

    def mounts(self, method: str, template: str) -> bool:
        return (method, template) in self._mounted

    async def call(
        self,
        method: str,
        template: str,
        *,
        path_params: Mapping[str, str] | None = None,
        query: Mapping[str, Any] | None = None,
        json_body: Any = None,
        raw_body: bytes | None = None,
        content_type: str | None = None,
    ) -> RouteResponse:
        """Run route ``method template`` and return what it answered.

        Raises :class:`RouteNotMounted` when the hub does not mount it, and
        :class:`RouteParamError` for a path parameter that is refused.
        """
        if self._app is None or self._inner is None:
            raise RouteNotMounted("palaia is still starting; try again in a moment.")
        if (method, template) not in self._mounted:
            raise RouteNotMounted(f"{method} {template}")
        path, raw_path = fill_path(template, path_params or {})
        body = b""
        headers: list[tuple[bytes, bytes]] = [(b"host", _INTERNAL_HOST.encode())]
        if raw_body is not None:
            body = raw_body
            headers.append((b"content-type", (content_type or "application/octet-stream").encode()))
        elif json_body is not None:
            body = json.dumps(json_body).encode("utf-8")
            headers.append((b"content-type", b"application/json"))
        if body or method in ("POST", "PUT", "PATCH"):
            headers.append((b"content-length", str(len(body)).encode()))
        query_pairs = [
            (key, _query_value(value)) for key, value in (query or {}).items() if value is not None
        ]
        scope: dict[str, Any] = {
            "type": "http",
            "asgi": {"version": "3.0", "spec_version": "2.4"},
            "http_version": "1.1",
            "method": method,
            "scheme": "http",
            "path": path,
            "raw_path": raw_path.encode("ascii"),
            "root_path": "",
            "query_string": urlencode(query_pairs).encode("ascii"),
            "headers": headers,
            "client": None,
            "server": (_INTERNAL_HOST, 80),
            "app": self._app,
            "state": {},
            # The admin guard admitted this call (module docstring); routes
            # that need an owner session accept that admission instead.
            OWNER_SCOPE_KEY: ADMIN_TOOL_OWNER,
        }
        finished = asyncio.Event()
        sent_body = False

        async def receive() -> Message:
            nonlocal sent_body
            if not sent_body:
                sent_body = True
                return {"type": "http.request", "body": body, "more_body": False}
            # Nobody hangs up on an in-process call: a route that listens for
            # a disconnect hears one only once its answer is complete.
            await finished.wait()
            return {"type": "http.disconnect"}

        status = 500
        response_headers: dict[str, str] = {}
        chunks: list[bytes] = []

        async def send(message: Message) -> None:
            nonlocal status
            if message["type"] == "http.response.start":
                status = int(message["status"])
                for name, value in message.get("headers", ()):
                    response_headers[name.decode("latin-1").lower()] = value.decode("latin-1")
            elif message["type"] == "http.response.body":
                chunks.append(message.get("body", b""))
                if not message.get("more_body", False):
                    finished.set()

        try:
            await self._inner(scope, receive, send)
        finally:
            finished.set()
        content_type_out = response_headers.get("content-type", "")
        return RouteResponse(
            status=status,
            body=_parse_body(b"".join(chunks), content_type_out),
            content_type=content_type_out,
        )


def _query_value(value: Any) -> str:
    if isinstance(value, bool):
        return "true" if value else "false"
    return str(value)


def _parse_body(raw: bytes, content_type: str) -> Any:
    if not raw:
        return None
    text = raw.decode("utf-8", errors="replace")
    if "ndjson" in content_type:
        lines = []
        for line in text.splitlines():
            if line.strip():
                try:
                    lines.append(json.loads(line))
                except ValueError:
                    lines.append(line)
        return lines
    if "json" in content_type:
        try:
            return json.loads(text)
        except ValueError:
            return text
    return text


__all__ = [
    "RouteInvoker",
    "RouteNotMounted",
    "RouteParamError",
    "RouteResponse",
    "fill_path",
    "template_params",
    "walk_routes",
]
