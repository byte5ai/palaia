"""A real, in-process hub for the SPEC-701 hub tests (``build_production_app``)."""

from __future__ import annotations

import asyncio
import socket
import sys
from collections.abc import AsyncIterator
from contextlib import asynccontextmanager
from pathlib import Path
from typing import Any

import uvicorn

from palaia_hub.config import load_config
from palaia_hub.serve import ProductionApp, build_production_app
from palaia_hub.vault import VaultRegistry

sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "auth"))
from _asgi_mcp_client import mcp_client_transport  # noqa: E402

BASE_URL = "http://testserver"


async def registered_vault(home: Path, key: str = "work") -> None:
    registry = VaultRegistry(home)
    engine = await registry.create(key, home / "vaults" / key, purpose=f"{key} vault.")
    await engine.close()


@asynccontextmanager
async def production_hub(
    home: Path, config_text: str | None = None
) -> AsyncIterator[ProductionApp]:
    """Build the hub exactly as ``palaia serve`` does, run its lifespan, tear down."""
    if config_text is not None:
        (home / "config.yaml").write_text(config_text, encoding="utf-8")
    config = load_config(home=home)
    production = await build_production_app(config, home=home)
    try:
        async with production.app.router.lifespan_context(production.app):
            yield production
    finally:
        await production.dynamic_gateway.aclose()
        for store in (
            production.directory_store,
            production.messenger_store,
            production.stash_store,
        ):
            if store is not None:
                store.close()
        await production.registry.aclose()


def loopback_socket() -> socket.socket:
    """A listening-ready TCP socket on a free loopback port."""
    sock = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
    sock.bind(("127.0.0.1", 0))
    return sock


@asynccontextmanager
async def serve_http(app: Any, sock: socket.socket | None = None) -> AsyncIterator[str]:
    """Serve ``app`` over real HTTP on a loopback port, in this event loop.

    For what a test cannot reach in-process: a WebSocket client, or a tool
    the helper starts as a separate process. The app's lifespan is the
    caller's (``production_hub``), so uvicorn runs with ``lifespan="off"``.
    ``sock`` (from :func:`loopback_socket`) fixes the port before the app is
    built, for a hub that must know its own URL.
    """
    sock = sock or loopback_socket()
    port = sock.getsockname()[1]
    server = uvicorn.Server(
        uvicorn.Config(app, lifespan="off", log_config=None, ws="websockets-sansio")
    )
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


__all__ = [
    "BASE_URL",
    "loopback_socket",
    "mcp_client_transport",
    "production_hub",
    "registered_vault",
    "serve_http",
]
