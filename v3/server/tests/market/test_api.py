"""``/api/market/*`` REST surface (SPEC-303 deliverable #4)."""

from __future__ import annotations

import base64
import json
import sqlite3
from pathlib import Path

import httpx
import pytest
from fastapi import FastAPI

from palaia_hub.market.api import build_market_router
from palaia_hub.market.curated import CuratedIndexClient
from palaia_hub.market.manual import ManualEntryStore
from palaia_hub.market.service import MarketService


@pytest.fixture
def anyio_backend() -> str:
    return "asyncio"


def _offline_curated_handler(request: httpx.Request) -> httpx.Response:
    raise httpx.ConnectError("offline in this test")


@pytest.fixture
def app(tmp_path: Path) -> FastAPI:
    curated_client = CuratedIndexClient(
        index_url="https://index.example.test/market-index.json",
        # Any well-formed key: the offline handler never yields a document to verify.
        public_key_b64=base64.b64encode(bytes(32)).decode(),
        client=httpx.AsyncClient(transport=httpx.MockTransport(_offline_curated_handler)),
        last_good_path=tmp_path / "last_good.json",
    )
    manual_store = ManualEntryStore(tmp_path / "manual.sqlite3")
    service = MarketService(curated_client=curated_client, manual_store=manual_store)
    fastapi_app = FastAPI()
    fastapi_app.include_router(build_market_router(service))
    return fastapi_app


@pytest.mark.anyio
async def test_search_endpoint_returns_the_merged_shape(app: FastAPI) -> None:
    async with httpx.AsyncClient(
        transport=httpx.ASGITransport(app=app), base_url="http://testserver"
    ) as http:
        response = await http.get("/api/market/search")

    assert response.status_code == 200
    body = response.json()
    assert "entries" in body and "stale" in body and "notes" in body


@pytest.mark.anyio
async def test_creating_and_fetching_a_manual_entry(app: FastAPI) -> None:
    async with httpx.AsyncClient(
        transport=httpx.ASGITransport(app=app), base_url="http://testserver"
    ) as http:
        create = await http.post(
            "/api/market/manual",
            json={
                "id": "manual.api-test",
                "name": "API Test Tool",
                "one_liner": "Created through the REST endpoint.",
                "kind": "remote",
                "source": {"type": "url", "value": "https://example.com/mcp"},
                "maintainer": "tester",
            },
        )
        assert create.status_code == 201
        assert create.json()["verified"] is False
        assert create.json()["provenance"] == "manual"

        fetched = await http.get("/api/market/entry/manual.api-test")
        assert fetched.status_code == 200
        assert fetched.json()["id"] == "manual.api-test"


@pytest.mark.anyio
async def test_duplicate_manual_entry_is_a_409(app: FastAPI) -> None:
    payload = {
        "id": "manual.dup",
        "name": "Dup",
        "one_liner": "x",
        "kind": "remote",
        "source": {"type": "url", "value": "https://example.com/mcp"},
        "maintainer": "tester",
    }
    async with httpx.AsyncClient(
        transport=httpx.ASGITransport(app=app), base_url="http://testserver"
    ) as http:
        first = await http.post("/api/market/manual", json=payload)
        assert first.status_code == 201
        second = await http.post("/api/market/manual", json=payload)
        assert second.status_code == 409


@pytest.mark.anyio
async def test_a_registry_id_is_a_404_that_says_why(app: FastAPI) -> None:
    """Owner decision 2026-12-12: no server from the official MCP registry;
    an id from there is refused in plain words, with the way out."""
    async with httpx.AsyncClient(
        transport=httpx.ASGITransport(app=app), base_url="http://testserver"
    ) as http:
        response = await http.get("/api/market/entry/io.github.acme/weather")

    assert response.status_code == 404
    detail = response.json()["detail"]
    assert "'io.github.acme/weather'" in detail
    assert "does not offer servers from the public MCP registry" in detail
    assert "add it by hand" in detail


@pytest.mark.anyio
async def test_the_registry_is_no_source_to_search(app: FastAPI) -> None:
    async with httpx.AsyncClient(
        transport=httpx.ASGITransport(app=app), base_url="http://testserver"
    ) as http:
        response = await http.get("/api/market/search", params={"source": "registry"})

    assert response.status_code == 400
    detail = response.json()["detail"]
    assert "no source 'registry'" in detail
    assert "public MCP registry" in detail


@pytest.mark.anyio
async def test_a_manual_entry_cannot_point_at_a_registry_listing(app: FastAPI) -> None:
    """A hand-added entry names an address or an image; the old
    `registry_ref` locator, which made the install resolve a registry
    listing into a command, is refused."""
    async with httpx.AsyncClient(
        transport=httpx.ASGITransport(app=app), base_url="http://testserver"
    ) as http:
        response = await http.post(
            "/api/market/manual",
            json={
                "id": "manual.weather",
                "name": "Weather",
                "one_liner": "x",
                "kind": "remote",
                "source": {"type": "registry_ref", "value": "io.github.acme/weather"},
                "maintainer": "tester",
            },
        )
        listed = await http.get("/api/market/search", params={"source": "manual"})

    assert response.status_code == 422
    assert listed.json()["entries"] == []


def _store_rc15_manual_entry(db_path: Path, entry_id: str, source: dict[str, str]) -> None:
    """A manual entry exactly as rc15's store wrote it (``ManualEntryCreate``
    dumped as JSON), including the ``registry_ref`` locator rc16 abolished."""
    row = {
        "id": entry_id,
        "name": f"Entry {entry_id}",
        "one_liner": "Added by hand under rc15.",
        "kind": "remote",
        "source": source,
        "config_schema": None,
        "permissions": [],
        "container": None,
        "maintainer": "tester",
    }
    with sqlite3.connect(db_path) as conn:
        conn.execute(
            "INSERT INTO manual_entries (id, entry_json) VALUES (?, ?)",
            (entry_id, json.dumps(row)),
        )


@pytest.mark.anyio
async def test_an_rc15_manual_registry_entry_does_not_break_the_marketplace(
    app: FastAPI, tmp_path: Path
) -> None:
    """rc16 review Blocker F2.1: a hand-added entry that pointed at a
    registry listing in rc15 (valid then) made search and the entry answer
    HTTP 500 after the upgrade. The other entries are still served, the
    old one is answered like any id the marketplace does not offer."""
    db_path = tmp_path / "manual.sqlite3"
    _store_rc15_manual_entry(
        db_path, "manual.weather", {"type": "registry_ref", "value": "io.github.acme/weather"}
    )
    _store_rc15_manual_entry(
        db_path, "manual.tracker", {"type": "url", "value": "https://tracker.example/mcp"}
    )
    async with httpx.AsyncClient(
        transport=httpx.ASGITransport(app=app), base_url="http://testserver"
    ) as http:
        search = await http.get("/api/market/search")
        old = await http.get("/api/market/entry/manual.weather")
        kept = await http.get("/api/market/entry/manual.tracker")
        again = await http.post(
            "/api/market/manual",
            json={
                "id": "manual.weather",
                "name": "Weather",
                "one_liner": "Now by its address.",
                "kind": "remote",
                "source": {"type": "url", "value": "https://weather.example/mcp"},
                "maintainer": "tester",
            },
        )
        replaced = await http.get("/api/market/entry/manual.weather")

    assert search.status_code == 200, search.text
    assert [e["id"] for e in search.json()["entries"] if e["provenance"] == "manual"] == [
        "manual.tracker"
    ]
    assert old.status_code == 404, old.text
    assert "does not offer servers from the public MCP registry" in old.json()["detail"]
    assert kept.status_code == 200, kept.text
    # The way out the 404 names works under the same id.
    assert again.status_code == 201, again.text
    assert replaced.json()["source"] == {"type": "url", "value": "https://weather.example/mcp"}


@pytest.mark.anyio
async def test_offline_curated_search_reports_stale_and_a_note(app: FastAPI) -> None:
    async with httpx.AsyncClient(
        transport=httpx.ASGITransport(app=app), base_url="http://testserver"
    ) as http:
        response = await http.get("/api/market/search", params={"source": "curated"})

    body = response.json()
    assert body["stale"] is True
    assert "curated" in body["notes"]
