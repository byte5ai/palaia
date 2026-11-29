"""``McpMount``: a mount that also answers its own bare path (issue #705).

What the mounted app must see for the bare path is exactly what it sees for
the slashed one: the slashed ``path`` and ``raw_path`` (so its root route
matches instead of a slash redirect firing), the mount as ``root_path``, and
the request's method, query and body untouched. Anything that is not the
bare path behaves like a plain Starlette ``Mount``.
"""

from __future__ import annotations

import json

import httpx
import pytest
from starlette.applications import Starlette
from starlette.routing import Router
from starlette.types import Receive, Scope, Send

from palaia_hub.gateway.mounts import McpMount, mount_mcp


async def _echo(scope: Scope, receive: Receive, send: Send) -> None:
    body = b""
    while True:
        message = await receive()
        body += message.get("body", b"")
        if not message.get("more_body"):
            break
    payload = json.dumps(
        {
            "path": scope["path"],
            "raw_path": scope["raw_path"].decode("latin-1"),
            "root_path": scope["root_path"],
            "query": scope["query_string"].decode("latin-1"),
            "method": scope["method"],
            "body": body.decode(),
        }
    ).encode()
    await send(
        {
            "type": "http.response.start",
            "status": 200,
            "headers": [(b"content-type", b"application/json")],
        }
    )
    await send({"type": "http.response.body", "body": payload})


def _app() -> Starlette:
    app = Starlette()
    mount_mcp(app, "/mcp/hub", _echo)
    # The gateway's shape: one `/mcp` mount whose router holds the profiles.
    profiles = Router(routes=[McpMount("/default", app=_echo)], redirect_slashes=False)
    mount_mcp(app, "/mcp", profiles)
    return app


async def _get(method: str, url: str, **kwargs: object) -> httpx.Response:
    async with httpx.AsyncClient(
        transport=httpx.ASGITransport(app=_app()), base_url="http://hub.test"
    ) as http:
        return await http.request(method, url, **kwargs)  # type: ignore[arg-type]


@pytest.fixture
def anyio_backend() -> str:
    return "asyncio"


@pytest.mark.anyio
@pytest.mark.parametrize("mount", ["/mcp/hub", "/mcp/default"])
async def test_the_bare_path_reaches_the_app_as_its_root(mount: str) -> None:
    bare = await _get("POST", f"{mount}?probe=1", content=b'{"jsonrpc":"2.0"}')
    slashed = await _get("POST", f"{mount}/?probe=1", content=b'{"jsonrpc":"2.0"}')

    assert bare.status_code == 200
    assert (
        bare.json()
        == slashed.json()
        == {
            "path": f"{mount}/",
            "raw_path": f"{mount}/",
            "root_path": mount,
            "query": "probe=1",
            "method": "POST",
            "body": '{"jsonrpc":"2.0"}',
        }
    )


@pytest.mark.anyio
async def test_the_raw_path_keeps_its_encoding() -> None:
    response = await _get("GET", "/mcp/d%65fault")

    assert response.json()["path"] == "/mcp/default/"
    assert response.json()["raw_path"] == "/mcp/d%65fault/"


@pytest.mark.anyio
async def test_a_longer_path_is_passed_on_as_it_is() -> None:
    response = await _get("GET", "/mcp/default/deeper")

    assert response.json()["path"] == "/mcp/default/deeper"
    assert response.json()["root_path"] == "/mcp/default"


@pytest.mark.anyio
@pytest.mark.parametrize("path", ["/mcp/defaultx", "/mcp/hubx", "/mcp/nope", "/mcpx"])
async def test_a_path_that_only_starts_like_a_mount_is_not_matched(path: str) -> None:
    response = await _get("GET", path)

    assert response.status_code == 404
    assert "location" not in response.headers
