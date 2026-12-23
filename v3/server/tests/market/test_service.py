"""SPEC-303 acceptance: merged search returns every source in one shape
(contract test). The official MCP registry is no source (owner decision
2026-12-12)."""

from __future__ import annotations

from collections.abc import Callable
from pathlib import Path

import httpx
import pytest
from cryptography.hazmat.primitives.asymmetric.ed25519 import Ed25519PrivateKey

from palaia_hub.market.curated import CuratedIndexClient, index_entries, load_starter_index
from palaia_hub.market.manual import ManualEntryStore
from palaia_hub.market.models import ManualEntryCreate, MarketEntry, SourceLocator
from palaia_hub.market.service import MarketService

from .conftest import dump, make_document

INDEX_URL = "https://index.example.test/market-index.json"

#: How an official-registry listing was addressed until rc16.
REGISTRY_ID = "io.github.acme/weather"


@pytest.fixture
def market_service(
    tmp_path: Path, keypair: tuple[Ed25519PrivateKey, str], sign_document: Callable[[dict], dict]
) -> MarketService:
    _, public_key_b64 = keypair
    document = sign_document(make_document())

    def curated_handler(request: httpx.Request) -> httpx.Response:
        return httpx.Response(200, content=dump(document))

    curated_client = CuratedIndexClient(
        index_url=INDEX_URL,
        client=httpx.AsyncClient(transport=httpx.MockTransport(curated_handler)),
        public_key_b64=public_key_b64,
        last_good_path=tmp_path / "last_good.json",
    )
    manual_store = ManualEntryStore(tmp_path / "manual.sqlite3")
    manual_store.add(
        ManualEntryCreate(
            id="manual.one",
            name="Manual One",
            one_liner="Hand-typed entry.",
            kind="skill",
            source=SourceLocator(type="url", value="https://example.com/SKILL.md"),
            maintainer="someone",
        )
    )
    return MarketService(curated_client=curated_client, manual_store=manual_store)


@pytest.mark.anyio
async def test_merged_search_returns_every_source_in_one_shape(
    market_service: MarketService,
) -> None:
    result = await market_service.search()

    by_provenance = {e.provenance: e for e in result.entries}
    # palaia's own add-ons, the configured index and the entry added by hand.
    assert set(by_provenance) == {"official", "curated", "manual"}
    for entry in result.entries:
        # Every entry, regardless of source, is the same pydantic shape
        # with `source` (locator) and `verified` always present.
        assert isinstance(entry, MarketEntry)
        assert entry.source is not None
        assert isinstance(entry.verified, bool)

    # palaia vouches only for its own add-ons (owner decision 2026-12-23).
    assert by_provenance["official"].verified is True
    assert by_provenance["curated"].verified is False
    assert by_provenance["manual"].verified is False
    assert by_provenance["manual"].provenance == "manual"


@pytest.mark.anyio
async def test_search_can_be_filtered_to_one_source(market_service: MarketService) -> None:
    result = await market_service.search(source="manual")

    assert len(result.entries) == 1
    assert result.entries[0].provenance == "manual"


@pytest.mark.anyio
async def test_search_query_filters_by_name_or_one_liner(market_service: MarketService) -> None:
    result = await market_service.search("hand-typed")

    assert {e.id for e in result.entries} == {"manual.one"}


@pytest.mark.anyio
async def test_get_entry_finds_across_every_source(market_service: MarketService) -> None:
    manual = await market_service.get_entry("manual.one")
    curated = await market_service.get_entry("acme.tool")
    missing = await market_service.get_entry("does-not-exist")

    assert manual is not None and manual.provenance == "manual"
    assert curated is not None and curated.provenance == "curated"
    assert missing is None


@pytest.mark.anyio
async def test_browsing_and_opening_never_ask_the_mcp_registry(
    market_service: MarketService, monkeypatch: pytest.MonkeyPatch
) -> None:
    """Owner decision 2026-12-12: the marketplace offers no server from the
    official MCP registry. Search and a lookup by a registry-style id ask no
    host but the configured index, and the id is simply not listed."""
    asked: list[str] = []
    send = httpx.AsyncClient.send

    async def recording_send(
        self: httpx.AsyncClient, request: httpx.Request, **kwargs: object
    ) -> httpx.Response:
        asked.append(request.url.host)
        return await send(self, request, **kwargs)  # type: ignore[arg-type]

    monkeypatch.setattr(httpx.AsyncClient, "send", recording_send)

    found = await market_service.search("weather")
    entry = await market_service.get_entry(REGISTRY_ID)

    assert found.entries == ()
    assert entry is None
    assert set(asked) <= {httpx.URL(INDEX_URL).host}


@pytest.mark.anyio
async def test_refresh_curated_index_publishes_the_event(market_service: MarketService) -> None:
    published: list[tuple[str, dict]] = []
    market_service.publish = lambda event, data: published.append((event, data))

    await market_service.refresh_curated_index()

    assert len(published) == 1
    event, data = published[0]
    assert event == "market.index.updated"
    assert data["stale"] is False
    # The configured index's one entry, next to palaia's own add-ons (#931).
    assert data["entry_count"] == 1 + len(index_entries(load_starter_index()))
