"""Issue #1450: nothing that runs on an add-on's network opens the hub, and
nobody else is refused for it."""

from __future__ import annotations

import json
from pathlib import Path
from typing import Any

import httpx
import pytest

from palaia_hub.app import create_app
from palaia_hub.config import HubConfig
from palaia_hub.security.addon_origin import (
    NETWORKS_NAME,
    AddonNetwork,
    AddonNetworks,
    AddonOriginMiddleware,
    networks_json,
)

ADDON = "172.30.0.2"
SERVER = "172.30.0.1"
PATHS = ("/api/health", "/api/vaults", "/mcp/default", "/oauth/login")


@pytest.fixture
def anyio_backend() -> str:
    return "asyncio"


@pytest.fixture
def networks_file(tmp_path: Path) -> Path:
    path = tmp_path / NETWORKS_NAME
    path.write_text(networks_json([AddonNetwork("172.30.0.0/16", SERVER)]), encoding="utf-8")
    return path


async def _status(app: Any, path: str, client: str, headers: dict[str, str]) -> int:
    transport = httpx.ASGITransport(app=app, client=(client, 4000))
    async with httpx.AsyncClient(transport=transport, base_url="http://hub") as http:
        response = await http.get(path, headers=headers)
        if response.status_code == 403 and response.json().get("error") == "addon_refused":
            return -1
        return response.status_code


@pytest.mark.anyio
@pytest.mark.parametrize("path", PATHS)
async def test_the_running_hub_refuses_an_add_on(
    networks_file: Path, tmp_path: Path, monkeypatch: pytest.MonkeyPatch, path: str
) -> None:
    monkeypatch.setenv("PALAIA_ADDONS_CONTROL_DIR", str(networks_file.parent))
    app = create_app(HubConfig(), home=tmp_path / "home")
    # Through nginx, on either door, whoever it says it is; and directly.
    named = {"X-Palaia-Peer": ADDON, "X-Forwarded-For": "203.0.113.5"}
    assert await _status(app, path, "127.0.0.1", named) == -1
    assert await _status(app, path, "127.0.0.1", {**named, "X-Palaia-Entry": "cloud"}) == -1
    assert await _status(app, path, ADDON, {}) == -1


async def _ok(scope: Any, receive: Any, send: Any) -> None:
    if scope["type"] == "websocket":
        await send({"type": "websocket.accept"})
        return
    await send({"type": "http.response.start", "status": 200, "headers": []})
    await send({"type": "http.response.body", "body": b""})


@pytest.mark.anyio
@pytest.mark.parametrize(
    "peer",
    [
        "127.0.0.1",
        SERVER,  # the server itself, or a source Docker hides
        "172.31.0.2",  # another container of the owner's
        "192.168.1.20",
        "100.64.0.7",
        "fd7a:115c:a1e0::1",
        "unix:",
    ],
)
async def test_everybody_else_reaches_the_hub(networks_file: Path, peer: str) -> None:
    app = AddonOriginMiddleware(_ok, networks=AddonNetworks(networks_file))
    assert await _status(app, "/api/x", "127.0.0.1", {"X-Palaia-Peer": peer}) == 200


@pytest.mark.anyio
async def test_only_the_hubs_own_proxy_names_the_peer(networks_file: Path) -> None:
    app = AddonOriginMiddleware(_ok, networks=AddonNetworks(networks_file))
    assert await _status(app, "/api/x", ADDON, {"X-Palaia-Peer": "192.168.1.20"}) == -1


@pytest.mark.anyio
async def test_an_add_on_opens_no_websocket(networks_file: Path) -> None:
    app = AddonOriginMiddleware(_ok, networks=AddonNetworks(networks_file))
    sent: list[dict[str, Any]] = []

    async def send(message: dict[str, Any]) -> None:
        sent.append(message)

    scope = {"type": "websocket", "client": (ADDON, 1), "headers": []}
    await app(scope, send, send)  # type: ignore[arg-type]
    assert sent == [{"type": "websocket.close", "code": 4403}]


def test_the_networks_follow_the_supervisors_file(networks_file: Path) -> None:
    networks = AddonNetworks(networks_file)
    assert networks.contains(ADDON) and networks.contains(f"::ffff:{ADDON}")
    networks_file.write_text(networks_json([AddonNetwork("172.31.0.0/24")]), encoding="utf-8")
    assert not networks.contains(ADDON)
    assert networks.contains("172.31.0.9")
    # A file that cannot be read changes nothing.
    networks_file.write_text(json.dumps({"networks": "?"}), encoding="utf-8")
    assert networks.contains("172.31.0.9")
    networks_file.unlink()
    assert not networks.contains("172.31.0.9")
