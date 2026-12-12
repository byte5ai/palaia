"""Issue #850: an app a test builds is freed once the test is over.

The suite once grew to about 7 GB in one process, because every app a test
built stayed referenced from FastAPI's and FastMCP's per-function caches (see
:mod:`framework_caches`). This builds the heaviest assembly the suite uses —
the production hub in Cloud mode, every hub-wide MCP mount, the dashboard
shell — uses it through REST and MCP, closes it, and checks that nothing
keeps it alive once the root conftest's per-test release has run.

It turns red when a FastAPI or FastMCP update adds or moves a cache keyed by
the endpoint or tool function, or when the hub itself starts keeping its app
in a module-level registry.
"""

from __future__ import annotations

import asyncio
import gc
import weakref
from pathlib import Path

import pytest
from fastmcp import Client
from framework_caches import release_framework_caches
from oauth.cloud_hub import MCP_ADDRESS, PROFILE, cloud_hub


async def _build_use_and_close(home: Path) -> weakref.ref[object]:
    async with cloud_hub(home) as hub:
        app = weakref.ref(hub.app)
        token = hub.production.token_store.create("connector", PROFILE, ["vault:work:read"])
        async with hub.http() as http:
            assert (await http.get("/api/health")).status_code == 200
        async with Client(hub.mcp_transport(MCP_ADDRESS, token=token.token)) as client:
            assert await client.list_tools()
    return app


def test_the_root_conftest_releases_framework_caches_after_every_test(
    request: pytest.FixtureRequest,
) -> None:
    assert "_release_framework_caches" in request.fixturenames


def test_a_closed_production_app_is_freed_once_the_caches_are_released(tmp_path: Path) -> None:
    # Its own event loop, closed before the check: sse-starlette runs one
    # shutdown watcher per event loop, started inside the first streamed
    # response and holding that request's context until the loop ends.
    app = asyncio.run(_build_use_and_close(tmp_path))

    release_framework_caches()
    gc.collect()

    assert app() is None, "something still holds the production app the test closed"
