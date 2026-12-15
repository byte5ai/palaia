"""What the owner types on an owner-only route never reaches the server log.

The class (extra round J2, finding 2): **every user input parsed on an
owner-only route**. A repository address with an international separator
(``https://<token>＠host/…``) made :func:`urllib.parse.urlsplit` raise a
``ValueError`` that quoted the whole authority as typed; the route did not
catch it, so the hub answered 500 and uvicorn logged the exception with its
traceback — a token pasted into the address field included. A parser error
must become a fixed message, without the original exception.

The test runs the hub's real assembly under a real uvicorn server, with the
production logging set-up (``log_config=None``) and a handler that keeps
every record with its traceback. Which routes are owner-only is asked of the
route table itself: the routes a caller without an owner session is refused
on (403) in a hub whose dashboard is open. Then, signed in as the owner,
every input of every such route — each body field, query parameter and path
parameter — is sent, one at a time, in shapes that break a parser, each
carrying a canary. No answer may be a 500 and no log record may carry the
canary.
"""

from __future__ import annotations

import asyncio
import logging
import socket
import sys
from collections.abc import AsyncIterator, Iterator
from contextlib import asynccontextmanager
from pathlib import Path
from typing import Any
from urllib.parse import quote

import httpx
import pytest
import uvicorn
from fastapi.routing import APIRoute

from palaia_hub.admin.invoker import walk_routes
from palaia_hub.admin_session import GUARDED_PREFIX

sys.path.insert(0, str(Path(__file__).parent))
from test_owner_only_grants import (  # noqa: E402 - the walk's own helpers
    REQUEST_TIMEOUT,
    GateState,
    Running,
    _body,
    _requests,
    _start,
    _stop,
)

CANARY = "tok3n-CANARY-5e1f0a"
#: The loggers of this test's own HTTP client, which is not the server.
CLIENT_LOGGERS = ("httpx", "httpcore")

#: Shapes that break a parser, each carrying the canary: the reported one
#: (an international '@' in front of the host), the other separators Python
#: refuses under NFKC normalization, a bracket left open, a port that is no
#: number or out of range, control characters, and far too much.
BROKEN_STRINGS = [
    f"https://{CANARY}＠git.example/you/notes.git",
    f"https://git.example／{CANARY}",
    f"https://{CANARY}：x@git.example/you/notes.git",
    f"https://[{CANARY}/you/notes.git",
    f"https://git.example:{CANARY}/you/notes.git",
    "https://git.example:99999/" + CANARY,
    f"{CANARY}\x00\r\n",
    f"{CANARY}．{CANARY}",
    CANARY * 400,
]
#: The same canary where a field expects something other than text.
BROKEN_SHAPES: list[Any] = [{"x": CANARY}, [CANARY], [{"x": CANARY}]]

#: A valid value per field name, so the parser of every *other* field of a
#: request is reached while one field carries the canary. Field names, not
#: routes: a route added later with these fields is covered as it is.
VALID = {
    "url": "https://git.example/you/notes.git",
    "branch": "main",
    "username": "x-access-token",
    "token": "a-valid-token",
    "password": "a-long-enough-backup-password",
    "current_password": "a-long-enough-backup-password",
    "new_password": "another-long-enough-password",
    "value": "a-valid-value",
    "name": "new",
    "profile": "default",
    "preset": "bearer",
    "hosts": ["api.example.test"],
    "purpose": "testing",
    "path_prefixes": ["/"],
    "scopes": [],
}

pytestmark = pytest.mark.anyio


@pytest.fixture
def anyio_backend() -> str:
    return "asyncio"


class Kept(logging.Handler):
    """Every record, as the server's log would print it, traceback included."""

    def __init__(self) -> None:
        super().__init__(logging.DEBUG)
        self.lines: list[tuple[str, str]] = []
        self.setFormatter(logging.Formatter("%(name)s %(levelname)s %(message)s"))

    def emit(self, record: logging.LogRecord) -> None:
        self.lines.append((record.name, self.format(record)))


@pytest.fixture
def kept() -> Iterator[Kept]:
    handler = Kept()
    root = logging.getLogger()
    previous = root.level
    root.addHandler(handler)
    root.setLevel(logging.DEBUG)
    try:
        yield handler
    finally:
        root.removeHandler(handler)
        root.setLevel(previous)


@asynccontextmanager
async def _served(app: Any) -> AsyncIterator[str]:
    sock = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
    sock.bind(("127.0.0.1", 0))
    port = sock.getsockname()[1]
    # The hub's own production set-up: `palaia_hub.cli._serve_async`.
    server = uvicorn.Server(uvicorn.Config(app, lifespan="off", log_config=None))
    task = asyncio.create_task(server.serve(sockets=[sock]))
    try:
        for _ in range(500):
            if server.started:
                break
            await asyncio.sleep(0.01)
        assert server.started, "uvicorn did not start"
        yield f"http://127.0.0.1:{port}"
    finally:
        server.should_exit = True
        await task
        sock.close()


async def _owner_only_routes(home: Path) -> set[tuple[str, str]]:
    """(method, route path) the hub refuses without an owner session.

    Asked of a hub whose dashboard is open to everyone on its network
    (Private with a sign-in server, dashboard sign-in off): there the only
    refusals are the owner checks.
    """
    running = await _start(home, GateState(True, False, True, False))
    found: set[tuple[str, str]] = set()
    try:
        app = running.production.app
        templates = {
            route.path_format: route
            for route in walk_routes(app.routes)
            if isinstance(route, APIRoute)
        }
        for method, path, body, query in _requests(app, running.path_values[:1]):
            try:
                response = await asyncio.wait_for(
                    running.client.request(
                        method, path, json=None if method == "GET" else body, params=query
                    ),
                    REQUEST_TIMEOUT,
                )
            except TimeoutError:
                continue  # a stream (the event feed) — not a refusal
            # Under the admin surface only: the sign-in pages' own 403 (a
            # sign-out without a session) is no owner check.
            if response.status_code == 403 and path.startswith(GUARDED_PREFIX):
                for template in templates:
                    if _fills(template, path):
                        found.add((method, template))
    finally:
        await _stop(running)
    return found


def _fills(template: str, path: str) -> bool:
    from test_owner_only_grants import PROTECTED

    parts, filled = template.split("/"), path.split("/")
    return len(parts) == len(filled) and all(
        p == f or (p.startswith("{") and f == PROTECTED) for p, f in zip(parts, filled, strict=True)
    )


def _valid(body: Any, key: str | None = None) -> Any:
    """``body`` with every leaf replaced by a valid example where one is known."""
    if isinstance(body, dict):
        return {k: VALID[k] if k in VALID else _valid(v, k) for k, v in body.items()}
    if isinstance(body, list):
        return [_valid(v, key) for v in body]
    return body


def _leaves(body: Any, prefix: tuple[Any, ...] = ()) -> Iterator[tuple[Any, ...]]:
    if isinstance(body, dict):
        for k, v in body.items():
            yield (*prefix, k)
            yield from _leaves(v, (*prefix, k))
    elif isinstance(body, list):
        for i, v in enumerate(body):
            yield (*prefix, i)
            yield from _leaves(v, (*prefix, i))


def _replaced(body: Any, where: tuple[Any, ...], value: Any) -> Any:
    if not where:
        return value
    head, rest = where[0], where[1:]
    if isinstance(body, dict):
        return {k: _replaced(v, rest, value) if k == head else v for k, v in body.items()}
    return [_replaced(v, rest, value) if i == head else v for i, v in enumerate(body)]


def _probes(
    route: APIRoute, method: str, samples: dict[str, str]
) -> Iterator[tuple[str, Any, dict[str, Any], str]]:
    """Every (path, body, query, which input) with one input broken."""
    path = route.path_format
    for param in route.dependant.path_params:
        path = path.replace("{" + param.alias + "}", samples.get(param.alias, "new"))
    body = _valid(_body(route)) if method != "GET" else None
    query = {p.alias: "1" for p in route.dependant.query_params}
    broken: list[Any] = [*BROKEN_STRINGS, *BROKEN_SHAPES]
    yield path, body, query, "as is"
    if body is not None:
        for where in _leaves(body):
            for value in broken:
                yield path, _replaced(body, where, value), query, f"body {where}"
        yield path, f"{{{CANARY}", query, "not JSON"
    for name in query:
        for value in BROKEN_STRINGS:
            yield path, body, {**query, name: value}, f"query {name}"
    for param in route.dependant.path_params:
        for value in BROKEN_STRINGS:
            broken_path = route.path_format
            for other in route.dependant.path_params:
                filler = (
                    quote(value, safe="") if other is param else samples.get(other.alias, "new")
                )
                broken_path = broken_path.replace("{" + other.alias + "}", filler)
            yield broken_path, body, query, f"path {param.alias}"


async def test_no_input_of_an_owner_only_route_reaches_the_log(tmp_path: Path, kept: Kept) -> None:
    owner_only = await _owner_only_routes(tmp_path / "probe")
    # The routes of the reported finding are among them, or this proves nothing.
    for expected in (
        ("PUT", "/api/backup/vault-remotes/{vault}"),
        ("PUT", "/api/backup/password"),
        ("POST", "/api/credentials"),
        ("POST", "/api/auth/tokens"),
        ("PUT", "/api/secrets/{name}"),
    ):
        assert expected in owner_only, (expected, sorted(owner_only))

    home = tmp_path / "hub"
    home.mkdir()
    running: Running = await _start(home, GateState(True, True, True, True))
    try:
        app = running.production.app
        created = await running.client.post(
            "/api/vaults", json={"key": "work"}, headers=running.headers
        )
        assert created.status_code in (200, 201), created.text
        vaults = sorted(running.production.registry.names())
        assert vaults, "the hub has no vault to push"
        samples = {"vault": vaults[0], "name": "new"}
        routes = {
            (method, route.path_format): route
            for route in walk_routes(app.routes)
            if isinstance(route, APIRoute)
            for method in route.methods or ()
        }
        failures: list[str] = []
        async with _served(app) as base_url:
            async with httpx.AsyncClient(base_url=base_url, timeout=30.0) as client:
                for name, value in running.cookies.items():
                    client.cookies.set(name, value)
                for method, template in sorted(owner_only):
                    route = routes[(method, template)]
                    for path, body, query, which in _probes(route, method, samples):
                        kept.lines.clear()
                        content = body if isinstance(body, str) else None
                        response = await client.request(
                            method,
                            path,
                            json=None if content is not None else body,
                            content=content,
                            params=query,
                            headers={**running.headers, "content-type": "application/json"},
                        )
                        if response.status_code >= 500:
                            failures.append(f"{method} {template} {which}: {response.status_code}")
                        # The same caller for every probe: a cookie a route set
                        # is dropped.
                        client.cookies.clear()
                        for name, value in running.cookies.items():
                            client.cookies.set(name, value)
                        for logger_name, line in kept.lines:
                            if logger_name.startswith(CLIENT_LOGGERS):
                                continue  # this test's own HTTP client
                            if logger_name == "uvicorn.access" and which.startswith(
                                ("path", "query")
                            ):
                                # The access log records the address asked
                                # for, by design: a path or query names a
                                # thing on these routes, the owner types no
                                # key into it.
                                continue
                            if CANARY in line:
                                failures.append(f"{method} {template} {which}: {line[:300]}")
        assert failures == [], "\n".join(failures[:40])
    finally:
        await _stop(running)
