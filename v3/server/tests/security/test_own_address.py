"""Without a sign-in, palaia answers only at an address of its own (issue #1447)."""

from __future__ import annotations

import re
from collections.abc import AsyncIterator, Iterator
from pathlib import Path

import httpx
import pytest
from fastapi import FastAPI

from palaia_hub.admin_session import OWNER_SCOPE_KEY, SIGN_IN_FREE_PATHS
from palaia_hub.config import HubConfig, load_config
from palaia_hub.oauth.login import SESSION_COOKIE
from palaia_hub.security import cross_site
from palaia_hub.security.own_address import configured_names, is_own_address
from palaia_hub.serve import ProductionApp, build_production_app

from .conftest import Hub, build_hub
from .test_threat_model_coverage import _walk

FOREIGN = "http://notes.example.com:8420"
OWN = "http://palaia.local:8420"


@pytest.fixture
def anyio_backend() -> str:
    return "asyncio"


@pytest.fixture
async def private_hub(tmp_path: Path) -> AsyncIterator[ProductionApp]:
    """The hub as installed: Private, no dashboard sign-in."""
    production = await build_production_app(load_config(home=tmp_path), home=tmp_path)
    try:
        yield production
    finally:
        await production.dynamic_gateway.aclose()
        for attribute in ("stash_store", "directory_store", "messenger_store", "secret_store"):
            store = getattr(production, attribute)
            if store is not None:
                store.close()
        for index in production.indexes.values():
            await index.close()


@pytest.fixture
def signed_in_hub(tmp_path: Path) -> Iterator[Hub]:
    built = build_hub(tmp_path, mode="locked", require_sign_in=True)
    try:
        yield built
    finally:
        built.server.store.close()


def _client(app: FastAPI, base_url: str) -> httpx.AsyncClient:
    return httpx.AsyncClient(transport=httpx.ASGITransport(app=app), base_url=base_url)


@pytest.mark.anyio
async def test_every_api_route_refuses_a_foreign_address(private_hub: ProductionApp) -> None:
    routes = [
        (method, re.sub(r"\{[^}]+\}", "placeholder", route.path))
        for route in _walk(private_hub.app.routes)
        if route.path.startswith("/api/") and route.path not in SIGN_IN_FREE_PATHS
        for method in sorted((route.methods or set()) - {"HEAD", "OPTIONS"})
    ]
    assert len(routes) > 100
    async with _client(private_hub.app, FOREIGN) as client:
        for method, path in routes:
            headers = {"content-type": "application/json", "origin": FOREIGN}
            answer = await client.request(method, path, headers=headers)
            assert answer.status_code == 421, f"{method} {path}: {answer.status_code}"
        assert "notes.example.com" in answer.json()["detail"]
        for path in SIGN_IN_FREE_PATHS:
            assert (await client.get(path)).status_code == 200


@pytest.mark.anyio
@pytest.mark.parametrize(
    ("base_url", "headers"),
    [
        (OWN, {}),
        ("http://192.168.1.20:8420", {"origin": "http://192.168.1.20:8420"}),
        ("http://[fd7a::1]:8420", {}),
        ("http://nas:8420", {}),
        # The owner's own https address: only a browser on a proven name sends this.
        ("http://notes.example.com", {"sec-fetch-site": "same-origin"}),
    ],
)
async def test_the_owners_ways_in_stay_open(
    private_hub: ProductionApp, base_url: str, headers: dict[str, str]
) -> None:
    async with _client(private_hub.app, base_url) as client:
        assert (await client.get("/api/vaults", headers=headers)).status_code == 200


@pytest.mark.anyio
async def test_a_foreign_origin_is_refused_behind_a_proxy_that_rewrites_the_host(
    private_hub: ProductionApp,
) -> None:
    async with _client(private_hub.app, OWN) as client:
        for origin in (FOREIGN, "http://[::1"):
            assert (await client.get("/api/vaults", headers={"origin": origin})).status_code == 421


@pytest.mark.anyio
async def test_ai_apps_reach_mcp_by_any_name_but_no_foreign_page_does(
    private_hub: ProductionApp,
) -> None:
    async with _client(private_hub.app, FOREIGN) as client:
        app = await client.post("/mcp/default/", json={})
        page = await client.post("/mcp/default/", json={}, headers={"origin": FOREIGN})
    assert app.status_code != 421
    assert page.status_code == 421


@pytest.mark.anyio
async def test_a_signed_in_owner_may_use_any_address(signed_in_hub: Hub) -> None:
    async with _client(signed_in_hub.app, FOREIGN) as client:
        client.cookies.set(SESSION_COOKIE, signed_in_hub.session_cookie())
        assert (await client.get("/api/mode")).status_code != 421
    assert cross_site._OWNER_SCOPE_KEY == OWNER_SCOPE_KEY


def test_names_the_owner_configured_are_palaias_own() -> None:
    config = HubConfig.model_validate(
        {
            "exposure": {"public_url": "https://hub.example.com/"},
            "dashboard": {"trusted_hosts": ["Notes.example.com:8420"]},
        }
    )
    names = configured_names(config)
    assert names == {"hub.example.com", "notes.example.com"}
    assert is_own_address("notes.example.com.", names)
    for foreign in ("example.com", "x.notes.example.com", "evil-local.example.com", "", "a b.c"):
        assert not is_own_address(foreign, names), foreign
