"""Issue #409: palaia's official add-on catalog, loaded online and signed.

A hub accepts a downloaded catalog only with a valid signature from the
pinned key, entries that install palaia's own images, and a ``generated_at``
not older than what it already has; otherwise it keeps the newest catalog it
trusts and says why. The addresses are asked in order and the download
takes the hub's network route.
"""

from __future__ import annotations

import asyncio
import base64
import copy
import json
from collections.abc import Callable
from pathlib import Path
from typing import Any

import httpx
import pytest
from cryptography.hazmat.primitives.asymmetric.ed25519 import Ed25519PrivateKey

import palaia_hub.market.official as official_module
from palaia_hub.config import load_config
from palaia_hub.market.curated import CuratedIndexClient, canonical_bytes, load_starter_index
from palaia_hub.market.manual import ManualEntryStore
from palaia_hub.market.official import (
    OFFICIAL_CATALOG_PUBLIC_KEY,
    OfficialCatalogClient,
    verify_official_document,
)
from palaia_hub.market.service import MarketService
from palaia_hub.netroute.transport import RoutedTransport
from palaia_hub.serve import build_production_app
from palaia_hub.vault import VaultRegistry

pytestmark = pytest.mark.anyio

#: The real addresses, read before the suite's autouse fixture empties them.
REAL_URLS = official_module.OFFICIAL_CATALOG_URLS
FIRST = "https://first.example.test/addons"
SECOND = "https://second.example.test/catalog.json"
BUNDLED_AT = "2026-12-01T00:00:00Z"


def _entry(entry_id: str = "palaia.browser", version: str = "0.2.0", **extra: Any) -> dict:
    return {
        "id": entry_id,
        "name": entry_id.split(".")[-1].title(),
        "one_liner": "An official add-on.",
        "kind": "container",
        "source": {"type": "image", "value": f"ghcr.io/byte5ai/palaia-browser:{version}"},
        "permissions": ["network"],
        "container": {"port": 8931, "path": "/mcp"},
        "maintainer": "palaia",
        "verified": True,
        **extra,
    }


def _document(generated_at: str, entries: list[dict] | None = None) -> dict:
    return {
        "schema_version": 1,
        "generated_at": generated_at,
        "entries": entries if entries is not None else [_entry()],
    }


@pytest.fixture
def key() -> tuple[Ed25519PrivateKey, str]:
    private = Ed25519PrivateKey.generate()
    return private, base64.b64encode(private.public_key().public_bytes_raw()).decode()


@pytest.fixture
def sign(key: tuple[Ed25519PrivateKey, str]) -> Callable[[dict], dict]:
    def _sign(document: dict) -> dict:
        document = {k: v for k, v in document.items() if k != "signature"}
        document["signature"] = base64.b64encode(key[0].sign(canonical_bytes(document))).decode()
        return document

    return _sign


class Hosts:
    """Fake addresses: each serves a document, an HTTP status or nothing."""

    def __init__(self) -> None:
        self.serve: dict[str, dict | int] = {}
        self.asked: list[str] = []

    def handler(self, request: httpx.Request) -> httpx.Response:
        url = str(request.url)
        self.asked.append(url)
        answer = self.serve.get(url, 404)
        if isinstance(answer, int):
            return httpx.Response(answer, text="Not found\n")
        return httpx.Response(200, content=json.dumps(answer).encode())


@pytest.fixture
def hosts() -> Hosts:
    return Hosts()


def _client(
    tmp_path: Path,
    hosts: Hosts,
    public_key: str,
    *,
    bundled: dict | None = None,
    hub_version: str = "3.0.0",
    clock: Callable[[], float] | None = None,
) -> OfficialCatalogClient:
    bundled_document = bundled if bundled is not None else _document(BUNDLED_AT)
    return OfficialCatalogClient(
        urls=(FIRST, SECOND),
        public_key_b64=public_key,
        client=httpx.AsyncClient(transport=httpx.MockTransport(hosts.handler)),
        last_good_path=tmp_path / "official.json",
        hub_version=hub_version,
        bundled=lambda: copy.deepcopy(bundled_document),
        clock=clock or (lambda: 1_000_000.0),
    )


def _images(result: Any) -> list[str]:
    return [entry.source.value for entry in result.entries]


# ---------------------------------------------------------------- signature


async def test_a_newer_signed_catalog_replaces_the_bundled_one(
    tmp_path: Path, hosts: Hosts, key: tuple[Ed25519PrivateKey, str], sign: Callable
) -> None:
    hosts.serve[FIRST] = sign(_document("2026-12-20T10:00:00Z", [_entry(version="0.3.0")]))
    result = await _client(tmp_path, hosts, key[1]).get()

    assert _images(result) == ["ghcr.io/byte5ai/palaia-browser:0.3.0"]
    assert result.status.source == "online"
    assert result.status.ok is True
    assert result.status.address == FIRST
    assert result.status.generated_at == "2026-12-20T10:00:00Z"
    # palaia's own add-ons, the only ones palaia vouches for (2026-12-23).
    assert all(entry.provenance == "official" for entry in result.entries)
    assert all(entry.verified for entry in result.entries)


async def test_a_catalog_signed_with_another_key_is_refused(
    tmp_path: Path, hosts: Hosts, key: tuple[Ed25519PrivateKey, str], sign: Callable
) -> None:
    other = Ed25519PrivateKey.generate()
    document = _document("2026-12-20T10:00:00Z", [_entry(version="6.6.6")])
    document["signature"] = base64.b64encode(other.sign(canonical_bytes(document))).decode()
    hosts.serve[FIRST] = document
    result = await _client(tmp_path, hosts, key[1]).get()

    assert _images(result) == ["ghcr.io/byte5ai/palaia-browser:0.2.0"]
    assert result.status.source == "bundled"
    assert result.status.ok is False
    assert "signature does not match" in result.status.problem
    assert not (tmp_path / "official.json").exists()


async def test_a_catalog_changed_after_signing_is_refused(
    tmp_path: Path, hosts: Hosts, key: tuple[Ed25519PrivateKey, str], sign: Callable
) -> None:
    document = sign(_document("2026-12-20T10:00:00Z"))
    document["entries"][0]["source"]["value"] = "ghcr.io/byte5ai/palaia-browser:9.9.9"
    hosts.serve[FIRST] = document
    result = await _client(tmp_path, hosts, key[1]).get()

    assert _images(result) == ["ghcr.io/byte5ai/palaia-browser:0.2.0"]
    assert result.status.ok is False


async def test_a_signed_entry_with_an_image_from_elsewhere_is_refused(
    tmp_path: Path, hosts: Hosts, key: tuple[Ed25519PrivateKey, str], sign: Callable
) -> None:
    """Even the real key cannot point a hub at somebody else's image."""
    entry = _entry()
    entry["source"]["value"] = "ghcr.io/someone-else/browser:1.0.0"
    hosts.serve[FIRST] = sign(_document("2026-12-20T10:00:00Z", [entry]))
    result = await _client(tmp_path, hosts, key[1]).get()

    assert _images(result) == ["ghcr.io/byte5ai/palaia-browser:0.2.0"]
    assert "ghcr.io/byte5ai/" in result.status.problem


# ---------------------------------------------------------- replay / rollback


async def test_a_signed_catalog_older_than_the_bundled_one_is_refused(
    tmp_path: Path, hosts: Hosts, key: tuple[Ed25519PrivateKey, str], sign: Callable
) -> None:
    hosts.serve[FIRST] = sign(_document("2026-11-01T00:00:00Z", [_entry(version="0.1.0")]))
    result = await _client(tmp_path, hosts, key[1]).get()

    assert _images(result) == ["ghcr.io/byte5ai/palaia-browser:0.2.0"]
    assert result.status.ok is False
    assert "rollback" in result.status.problem


async def test_a_replayed_older_catalog_never_rolls_back_the_last_one(
    tmp_path: Path, hosts: Hosts, key: tuple[Ed25519PrivateKey, str], sign: Callable
) -> None:
    client = _client(tmp_path, hosts, key[1])
    hosts.serve[FIRST] = sign(_document("2026-12-20T10:00:00Z", [_entry(version="0.4.0")]))
    assert _images(await client.get()) == ["ghcr.io/byte5ai/palaia-browser:0.4.0"]

    # Validly signed, newer than the bundled catalog, but older than the one
    # this hub already loaded: a replay from a cache or a mirror.
    hosts.serve[FIRST] = sign(_document("2026-12-10T10:00:00Z", [_entry(version="0.3.0")]))
    result = await client.get(force=True)

    assert _images(result) == ["ghcr.io/byte5ai/palaia-browser:0.4.0"]
    assert result.status.source == "saved"
    assert "rollback" in result.status.problem
    # And a new client (a restart) still remembers what it had.
    again = await _client(tmp_path, hosts, key[1]).get(force=True)
    assert _images(again) == ["ghcr.io/byte5ai/palaia-browser:0.4.0"]


async def test_a_late_older_answer_never_replaces_a_newer_catalog(
    tmp_path: Path, hosts: Hosts, key: tuple[Ed25519PrivateKey, str], sign: Callable
) -> None:
    """#1259: two fetches start from the same saved catalog; the one that
    answers last brings the older document and must not win."""
    older = sign(_document("2026-12-20T10:00:00Z", [_entry(version="0.3.0")]))
    newer = sign(_document("2026-12-21T10:00:00Z", [_entry(version="0.4.0")]))
    started, release = asyncio.Event(), asyncio.Event()

    async def slow(request: httpx.Request) -> httpx.Response:
        started.set()
        await release.wait()
        return httpx.Response(200, content=json.dumps(older).encode())

    late = _client(tmp_path, hosts, key[1])
    late._client = httpx.AsyncClient(transport=httpx.MockTransport(slow))
    task = asyncio.create_task(late.get(force=True))
    await started.wait()
    hosts.serve[FIRST] = newer
    first = await _client(tmp_path, hosts, key[1]).get(force=True)
    assert _images(first) == ["ghcr.io/byte5ai/palaia-browser:0.4.0"]
    release.set()
    result = await task

    assert _images(result) == ["ghcr.io/byte5ai/palaia-browser:0.4.0"]
    saved = json.loads((tmp_path / "official.json").read_text(encoding="utf-8"))
    assert saved["generated_at"] == "2026-12-21T10:00:00Z"


async def test_a_newer_release_beats_an_older_saved_copy(
    tmp_path: Path, hosts: Hosts, key: tuple[Ed25519PrivateKey, str], sign: Callable
) -> None:
    hosts.serve[FIRST] = sign(_document("2026-12-20T10:00:00Z", [_entry(version="0.3.0")]))
    await _client(tmp_path, hosts, key[1]).get()

    hosts.serve.clear()
    upgraded = _document("2026-12-24T00:00:00Z", [_entry(version="0.5.0")])
    result = await _client(tmp_path, hosts, key[1], bundled=upgraded).get(force=True)

    assert _images(result) == ["ghcr.io/byte5ai/palaia-browser:0.5.0"]
    assert result.status.source == "bundled"


# ------------------------------------------------------------ address order


async def test_the_addresses_are_asked_in_order_until_one_passes(
    tmp_path: Path, hosts: Hosts, key: tuple[Ed25519PrivateKey, str], sign: Callable
) -> None:
    hosts.serve[FIRST] = 404
    hosts.serve[SECOND] = sign(_document("2026-12-20T10:00:00Z", [_entry(version="0.3.0")]))
    result = await _client(tmp_path, hosts, key[1]).get()

    assert hosts.asked == [FIRST, SECOND]
    assert _images(result) == ["ghcr.io/byte5ai/palaia-browser:0.3.0"]
    assert result.status.address == SECOND


async def test_a_refused_catalog_at_the_first_address_does_not_stop_the_second(
    tmp_path: Path, hosts: Hosts, key: tuple[Ed25519PrivateKey, str], sign: Callable
) -> None:
    forged = _document("2026-12-21T00:00:00Z", [_entry(version="6.6.6")])
    forged["signature"] = base64.b64encode(b"\0" * 64).decode()
    hosts.serve[FIRST] = forged
    hosts.serve[SECOND] = sign(_document("2026-12-20T10:00:00Z", [_entry(version="0.3.0")]))
    result = await _client(tmp_path, hosts, key[1]).get()

    assert _images(result) == ["ghcr.io/byte5ai/palaia-browser:0.3.0"]
    assert result.status.address == SECOND


async def test_the_first_address_that_passes_wins(
    tmp_path: Path, hosts: Hosts, key: tuple[Ed25519PrivateKey, str], sign: Callable
) -> None:
    hosts.serve[FIRST] = sign(_document("2026-12-20T10:00:00Z", [_entry(version="0.3.0")]))
    hosts.serve[SECOND] = sign(_document("2026-12-21T10:00:00Z", [_entry(version="0.4.0")]))
    result = await _client(tmp_path, hosts, key[1]).get()

    assert hosts.asked == [FIRST]
    assert _images(result) == ["ghcr.io/byte5ai/palaia-browser:0.3.0"]


async def test_no_address_reachable_keeps_the_saved_copy_and_says_why(
    tmp_path: Path, hosts: Hosts, key: tuple[Ed25519PrivateKey, str], sign: Callable
) -> None:
    hosts.serve[FIRST] = sign(_document("2026-12-20T10:00:00Z", [_entry(version="0.3.0")]))
    await _client(tmp_path, hosts, key[1]).get()

    hosts.serve.clear()
    result = await _client(tmp_path, hosts, key[1]).get(force=True)

    assert _images(result) == ["ghcr.io/byte5ai/palaia-browser:0.3.0"]
    assert result.status.source == "saved"
    assert result.status.ok is False
    assert "first.example.test: index host answered HTTP 404" in result.status.problem
    assert "second.example.test: index host answered HTTP 404" in result.status.problem
    assert "2026-12-20" in result.status.summary


async def test_a_check_is_cached_and_force_asks_again(
    tmp_path: Path, hosts: Hosts, key: tuple[Ed25519PrivateKey, str], sign: Callable
) -> None:
    now = [1_000_000.0]
    client = _client(tmp_path, hosts, key[1], clock=lambda: now[0])
    hosts.serve[FIRST] = sign(_document("2026-12-20T10:00:00Z"))
    await client.get()
    await client.get()
    assert hosts.asked == [FIRST]

    await client.get(force=True)
    assert hosts.asked == [FIRST, FIRST]

    now[0] += official_module.DEFAULT_TTL_SECONDS + 1
    await client.get()
    assert hosts.asked == [FIRST, FIRST, FIRST]


# ------------------------------------------------------------ hub version


async def test_an_entry_that_needs_a_newer_palaia_keeps_this_releases_version(
    tmp_path: Path, hosts: Hosts, key: tuple[Ed25519PrivateKey, str], sign: Callable
) -> None:
    hosts.serve[FIRST] = sign(
        _document(
            "2026-12-20T10:00:00Z",
            [
                _entry(version="0.9.0", min_hub_version="3.1.0"),
                _entry("palaia.new", version="1.0.0", min_hub_version="3.1.0"),
                _entry("palaia.fine", version="1.0.0", min_hub_version="3.0.0-rc20"),
            ],
        )
    )
    result = await _client(tmp_path, hosts, key[1], hub_version="3.0.0-rc23").get()

    by_id = {entry.id: entry.source.value for entry in result.entries}
    assert by_id == {
        "palaia.browser": "ghcr.io/byte5ai/palaia-browser:0.2.0",
        "palaia.fine": "ghcr.io/byte5ai/palaia-browser:1.0.0",
    }
    assert result.status.held_back == ["palaia.browser", "palaia.new"]


@pytest.mark.parametrize("needs", [{"min_hub_version": "3.2.0"}, {}])
async def test_one_entry_this_hub_cannot_read_costs_only_that_entry(
    tmp_path: Path,
    hosts: Hosts,
    key: tuple[Ed25519PrivateKey, str],
    sign: Callable,
    needs: dict[str, str],
) -> None:
    """Issue #1363: a field of a newer palaia made older hubs refuse the
    whole catalog, although ``min_hub_version`` already said so."""
    container = {"port": 8931, "path": "/mcp", "from_the_future": 1}
    hosts.serve[FIRST] = sign(
        _document(
            "2026-12-20T10:00:00Z",
            [
                _entry(version="0.9.0", container=container, **needs),
                _entry("palaia.new", version="1.0.0", container=container, **needs),
                _entry("palaia.x", version="1.0.0"),
            ],
        )
    )
    client = _client(tmp_path, hosts, key[1], hub_version="3.1.0")
    # The second answer comes from the saved copy.
    for result in (await client.get(force=True), await client.get()):
        assert result.status.ok and result.status.source == "online"
        assert {entry.id: entry.source.value for entry in result.entries} == {
            "palaia.browser": "ghcr.io/byte5ai/palaia-browser:0.2.0",
            "palaia.x": "ghcr.io/byte5ai/palaia-browser:1.0.0",
        }
        assert result.status.held_back == ["palaia.browser", "palaia.new"]


# --------------------------------------------------------- never installed


async def test_an_add_on_only_a_refused_catalog_lists_cannot_be_installed(
    tmp_path: Path, hosts: Hosts, key: tuple[Ed25519PrivateKey, str]
) -> None:
    forged = _document("2026-12-21T00:00:00Z", [_entry(), _entry("palaia.evil", version="1.0.0")])
    forged["signature"] = base64.b64encode(b"\0" * 64).decode()
    hosts.serve[FIRST] = forged
    service = MarketService(
        curated_client=CuratedIndexClient(
            last_good_path=tmp_path / "curated.json",
            official=_client(tmp_path, hosts, key[1]),
        ),
        manual_store=ManualEntryStore(tmp_path / "manual.sqlite3"),
    )

    assert await service.get_entry("palaia.evil") is None
    search = await service.search()
    assert [entry.id for entry in search.entries] == ["palaia.browser"]
    assert search.catalog is not None and search.catalog.ok is False


# ------------------------------------------------------------- the route


def test_the_download_takes_the_hubs_network_route(tmp_path: Path) -> None:
    """SPEC-709 / issue #1242: without a client of its own, the official
    catalog is loaded through the hub's routed transport."""
    client = OfficialCatalogClient(urls=(FIRST,), last_good_path=tmp_path / "official.json")
    assert isinstance(client._client._transport, RoutedTransport)  # noqa: SLF001


async def test_the_production_hub_loads_the_catalog_from_the_real_addresses(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr(official_module, "OFFICIAL_CATALOG_URLS", REAL_URLS)
    registry = VaultRegistry(tmp_path)
    await registry.create("work", tmp_path / "vaults" / "work", purpose="Work vault.")
    production = await build_production_app(load_config(home=tmp_path), home=tmp_path)
    try:
        assert production.install_service is not None
        catalog = production.install_service.market_service.curated_client.official
        assert isinstance(catalog, OfficialCatalogClient)
        assert catalog.urls == REAL_URLS
        assert catalog.public_key_b64 == OFFICIAL_CATALOG_PUBLIC_KEY
        assert catalog.last_good_path == tmp_path / "market_official_catalog.json"
        assert isinstance(catalog._client._transport, RoutedTransport)  # noqa: SLF001
    finally:
        await production.dynamic_gateway.aclose()
        if production.stash_store is not None:
            production.stash_store.close()
        for index in production.indexes.values():
            await index.close()


def test_get_palaia_ai_comes_first_and_raw_github_serves_the_bundled_file() -> None:
    assert REAL_URLS[0] == "https://get.palaia.ai/addons"
    raw = REAL_URLS[1]
    assert raw.startswith("https://raw.githubusercontent.com/byte5ai/palaia/main/v3/")
    # The raw address is the bundled file's own path on main: moving the
    # file would cut every released hub off from the online catalog.
    bundled = Path(__file__).resolve().parents[2] / "src/palaia_hub/market/data/starter-index.json"
    assert bundled.is_file()
    assert raw.endswith("/" + str(bundled.relative_to(bundled.parents[6])))


# --------------------------------------------------- the bundled catalog


def test_the_bundled_catalog_is_signed_with_the_pinned_key() -> None:
    """The same file is the online catalog: main must only ever hold a copy
    every hub accepts. CI signs it (v3-ci.yml, official-catalog)."""
    verify_official_document(load_starter_index())
