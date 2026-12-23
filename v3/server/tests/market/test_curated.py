"""SPEC-303 acceptance: a tampered curated index (bad signature, wrong
key, downgraded generated_at) is refused and the last good copy served,
with a WARNING naming the reason. Plus issue #321: the outcome of a fetch,
good or bad, is cached on disk so the URL is asked once per TTL, not once
per marketplace request."""

from __future__ import annotations

import base64
import json
import logging
from collections.abc import Callable
from pathlib import Path
from typing import Any

import httpx
import pytest
from cryptography.hazmat.primitives.asymmetric.ed25519 import Ed25519PrivateKey

from palaia_hub.market.curated import (
    CuratedIndexClient,
    CuratedIndexResult,
    canonical_bytes,
    index_entries,
    load_starter_index,
)
from palaia_hub.market.models import MarketEntry

from .conftest import dump, make_document, make_entry

#: palaia's own add-ons, served next to every configured index (#931).
OFFICIAL = tuple(entry.id for entry in index_entries(load_starter_index()))


def configured(result: CuratedIndexResult) -> list[MarketEntry]:
    """The entries the configured index contributed; the official ones
    come first in every result."""
    assert tuple(entry.id for entry in result.entries[: len(OFFICIAL)]) == OFFICIAL
    return list(result.entries[len(OFFICIAL) :])


def _client_for(handler: httpx.MockTransport) -> httpx.AsyncClient:
    return httpx.AsyncClient(transport=handler)


@pytest.mark.anyio
async def test_a_validly_signed_document_is_accepted_fresh(
    tmp_path: Path,
    keypair: tuple[Ed25519PrivateKey, str],
    sign_document: Callable[[dict], dict],
) -> None:
    _, public_key_b64 = keypair
    document = sign_document(make_document())

    def handler(request: httpx.Request) -> httpx.Response:
        return httpx.Response(200, content=dump(document))

    async with _client_for(httpx.MockTransport(handler)) as http:
        client = CuratedIndexClient(
            index_url="https://index.example.test/market-index.json",
            client=http,
            public_key_b64=public_key_b64,
            last_good_path=tmp_path / "last_good.json",
        )
        result = await client.fetch()

    assert result.stale is False
    assert result.warning == ""
    assert len(configured(result)) == 1
    assert configured(result)[0].id == "acme.tool"
    assert configured(result)[0].provenance == "curated"
    # The index says its entry is reviewed; palaia vouches only for its own
    # add-ons (owner decision 2026-12-23), so it is not.
    assert document["entries"][0].get("verified") is True
    assert configured(result)[0].verified is False
    # palaia's own add-ons next to it are official and reviewed.
    official = [e for e in result.entries if e.provenance == "official"]
    assert official and all(e.verified for e in official)


@pytest.mark.anyio
async def test_a_bad_signature_is_refused_and_falls_back(
    tmp_path: Path,
    keypair: tuple[Ed25519PrivateKey, str],
    sign_document: Callable[[dict], dict],
    caplog: pytest.LogCaptureFixture,
) -> None:
    _, public_key_b64 = keypair
    good = sign_document(make_document(generated_at="2026-08-01T00:00:00Z"))
    tampered = dict(good)
    tampered["entries"] = [make_entry("evil.tool")]  # payload changed, signature now stale

    def handler(request: httpx.Request) -> httpx.Response:
        return httpx.Response(200, content=dump(tampered))

    last_good_path = tmp_path / "last_good.json"
    last_good_path.write_text(json.dumps(good), encoding="utf-8")

    with caplog.at_level(logging.WARNING):
        async with _client_for(httpx.MockTransport(handler)) as http:
            client = CuratedIndexClient(
                index_url="https://index.example.test/market-index.json",
                client=http,
                public_key_b64=public_key_b64,
                last_good_path=last_good_path,
            )
            result = await client.fetch()

    assert result.stale is True
    assert "signature" in result.warning.lower()
    assert configured(result)[0].id == "acme.tool"  # the last GOOD copy, not the tampered one
    assert any("signature" in record.message.lower() for record in caplog.records)


@pytest.mark.anyio
async def test_a_document_signed_with_the_wrong_key_is_refused(
    tmp_path: Path, sign_document: Callable[[dict], dict]
) -> None:
    wrong_key = Ed25519PrivateKey.generate()
    wrong_public_b64 = base64.b64encode(wrong_key.public_key().public_bytes_raw()).decode()
    document = sign_document(make_document())  # signed with the *other* keypair fixture's key

    def handler(request: httpx.Request) -> httpx.Response:
        return httpx.Response(200, content=dump(document))

    async with _client_for(httpx.MockTransport(handler)) as http:
        client = CuratedIndexClient(
            index_url="https://index.example.test/market-index.json",
            client=http,
            public_key_b64=wrong_public_b64,
            last_good_path=tmp_path / "last_good.json",
        )
        result = await client.fetch()

    assert result.stale is True
    assert "signature" in result.warning.lower()
    # No last-good copy: the bundled starter index is the fallback (trusted
    # as packaged, not by this key — issue #409), never the refused
    # document's entries.
    starter_ids = [entry["id"] for entry in load_starter_index()["entries"]]
    assert [entry.id for entry in result.entries] == starter_ids
    assert not {entry["id"] for entry in document["entries"]} & set(starter_ids)


@pytest.mark.anyio
async def test_a_downgraded_generated_at_is_refused_as_a_rollback(
    tmp_path: Path,
    keypair: tuple[Ed25519PrivateKey, str],
    sign_document: Callable[[dict], dict],
) -> None:
    _, public_key_b64 = keypair
    newer = sign_document(make_document(generated_at="2026-08-20T00:00:00Z"))
    older = sign_document(make_document(generated_at="2026-08-01T00:00:00Z"))

    last_good_path = tmp_path / "last_good.json"
    last_good_path.write_text(json.dumps(newer), encoding="utf-8")

    def handler(request: httpx.Request) -> httpx.Response:
        return httpx.Response(200, content=dump(older))

    async with _client_for(httpx.MockTransport(handler)) as http:
        client = CuratedIndexClient(
            index_url="https://index.example.test/market-index.json",
            client=http,
            public_key_b64=public_key_b64,
            last_good_path=last_good_path,
        )
        result = await client.fetch()

    assert result.stale is True
    assert "older" in result.warning.lower() or "rollback" in result.warning.lower()
    assert result.generated_at == "2026-08-20T00:00:00Z"  # still the newer, trusted copy


@pytest.mark.anyio
async def test_offline_falls_back_to_the_last_verified_copy(
    tmp_path: Path, keypair: tuple[Ed25519PrivateKey, str], sign_document: Callable[[dict], dict]
) -> None:
    _, public_key_b64 = keypair
    good = sign_document(make_document())
    last_good_path = tmp_path / "last_good.json"
    last_good_path.write_text(json.dumps(good), encoding="utf-8")

    def handler(request: httpx.Request) -> httpx.Response:
        raise httpx.ConnectError("network is unreachable")

    async with _client_for(httpx.MockTransport(handler)) as http:
        client = CuratedIndexClient(
            index_url="https://index.example.test/market-index.json",
            client=http,
            public_key_b64=public_key_b64,
            last_good_path=last_good_path,
        )
        result = await client.fetch()

    assert result.stale is True
    assert "network" in result.warning.lower() or "unreachable" in result.warning.lower()
    assert len(configured(result)) == 1


@pytest.mark.anyio
async def test_a_valid_document_is_written_as_the_new_last_good_copy(
    tmp_path: Path, keypair: tuple[Ed25519PrivateKey, str], sign_document: Callable[[dict], dict]
) -> None:
    _, public_key_b64 = keypair
    document = sign_document(make_document())
    last_good_path = tmp_path / "last_good.json"

    def handler(request: httpx.Request) -> httpx.Response:
        return httpx.Response(200, content=dump(document))

    async with _client_for(httpx.MockTransport(handler)) as http:
        client = CuratedIndexClient(
            index_url="https://index.example.test/market-index.json",
            client=http,
            public_key_b64=public_key_b64,
            last_good_path=last_good_path,
        )
        await client.fetch()

    assert last_good_path.exists()
    on_disk = json.loads(last_good_path.read_text(encoding="utf-8"))
    assert on_disk["generated_at"] == document["generated_at"]


def _rc15_registry_entry() -> dict:
    """A curated entry as an rc15 index could carry it: the ``registry_ref``
    locator was valid then and is abolished since rc16 (SPEC-303)."""
    entry = make_entry("acme.from-registry")
    entry["kind"] = "remote"
    entry["source"] = {"type": "registry_ref", "value": "io.github.acme/weather"}
    return entry


@pytest.mark.anyio
async def test_a_last_verified_copy_from_rc15_still_serves_its_other_entries(
    tmp_path: Path, keypair: tuple[Ed25519PrivateKey, str], sign_document: Callable[[dict], dict]
) -> None:
    """rc16 review Blocker F2.1: the copy on disk was verified by rc15; one
    entry with the abolished locator must not take the others down."""
    _, public_key_b64 = keypair
    rc15 = sign_document(make_document(entries=[_rc15_registry_entry(), make_entry()]))
    last_good_path = tmp_path / "last_good.json"
    last_good_path.write_text(json.dumps(rc15), encoding="utf-8")

    def handler(request: httpx.Request) -> httpx.Response:
        raise httpx.ConnectError("network is unreachable")

    async with _client_for(httpx.MockTransport(handler)) as http:
        client = CuratedIndexClient(
            index_url="https://index.example.test/market-index.json",
            client=http,
            public_key_b64=public_key_b64,
            last_good_path=last_good_path,
        )
        result = await client.fetch()

    assert result.stale is True
    assert [e.id for e in configured(result)] == ["acme.tool"]


@pytest.mark.anyio
async def test_a_signed_index_with_a_registry_entry_serves_the_others(
    tmp_path: Path, keypair: tuple[Ed25519PrivateKey, str], sign_document: Callable[[dict], dict]
) -> None:
    """An index published for rc15 hubs may still list a registry entry;
    rc16 leaves that one out and serves the rest, fresh and from the cache."""
    _, public_key_b64 = keypair
    document = sign_document(make_document(entries=[_rc15_registry_entry(), make_entry()]))
    calls = 0

    def handler(request: httpx.Request) -> httpx.Response:
        nonlocal calls
        calls += 1
        return httpx.Response(200, content=dump(document))

    async with _client_for(httpx.MockTransport(handler)) as http:
        client = CuratedIndexClient(
            index_url="https://index.example.test/market-index.json",
            client=http,
            public_key_b64=public_key_b64,
            last_good_path=tmp_path / "last_good.json",
        )
        fresh = await client.fetch()
        cached = await client.fetch()

    assert calls == 1
    for result in (fresh, cached):
        assert result.stale is False
        assert [e.id for e in configured(result)] == ["acme.tool"]


@pytest.mark.anyio
async def test_a_signed_index_with_an_unreadable_entry_keeps_the_last_good_copy(
    tmp_path: Path,
    keypair: tuple[Ed25519PrivateKey, str],
    sign_document: Callable[[dict], dict],
    caplog: pytest.LogCaptureFixture,
) -> None:
    """The last verified copy is replaced only by a document whose entries
    this hub can read; otherwise the document is refused like a bad
    signature, and the copy that worked keeps being served."""
    _, public_key_b64 = keypair
    good = sign_document(make_document())
    last_good_path = tmp_path / "last_good.json"
    last_good_path.write_text(json.dumps(good), encoding="utf-8")
    broken_entry = make_entry("acme.broken")
    broken_entry["kind"] = "spaceship"
    newer = sign_document(
        make_document(
            generated_at="2026-09-01T00:00:00Z", entries=[make_entry("acme.new"), broken_entry]
        )
    )

    def handler(request: httpx.Request) -> httpx.Response:
        return httpx.Response(200, content=dump(newer))

    async with _client_for(httpx.MockTransport(handler)) as http:
        client = CuratedIndexClient(
            index_url="https://index.example.test/market-index.json",
            client=http,
            public_key_b64=public_key_b64,
            last_good_path=last_good_path,
        )
        with caplog.at_level(logging.WARNING, logger="palaia_hub.market.curated"):
            result = await client.fetch()

    assert result.stale is True
    assert "acme.broken" in result.warning
    assert [e.id for e in configured(result)] == ["acme.tool"]
    on_disk = json.loads(last_good_path.read_text(encoding="utf-8"))
    assert on_disk["generated_at"] == good["generated_at"]
    assert any("acme.broken" in record.getMessage() for record in caplog.records)


def test_canonical_bytes_ignores_the_signature_key_and_key_order() -> None:
    doc_a = {"a": 1, "b": 2, "signature": "x"}
    doc_b = {"signature": "y", "b": 2, "a": 1}
    assert canonical_bytes(doc_a) == canonical_bytes(doc_b)


# ------------------------------------------------- TTL cache (issue #321)


class _Clock:
    """A settable time source, so TTL expiry needs no sleeping."""

    def __init__(self, now: float = 1_000_000.0) -> None:
        self.now = now

    def __call__(self) -> float:
        return self.now

    def advance(self, seconds: float) -> None:
        self.now += seconds


def _counting_handler(
    respond: Callable[[httpx.Request], httpx.Response],
) -> tuple[Callable[[httpx.Request], httpx.Response], dict[str, int]]:
    calls = {"count": 0}

    def handler(request: httpx.Request) -> httpx.Response:
        calls["count"] += 1
        return respond(request)

    return handler, calls


def _cached_client(
    http: httpx.AsyncClient, tmp_path: Path, public_key_b64: str, clock: _Clock, **kwargs: Any
) -> CuratedIndexClient:
    return CuratedIndexClient(
        index_url="https://index.example.test/market-index.json",
        client=http,
        public_key_b64=public_key_b64,
        last_good_path=tmp_path / "last_good.json",
        cache_dir=tmp_path / "market_curated_cache",
        clock=clock,
        **kwargs,
    )


@pytest.mark.anyio
async def test_a_verified_fetch_is_served_from_disk_within_the_ttl(
    tmp_path: Path, keypair: tuple[Ed25519PrivateKey, str], sign_document: Callable[[dict], dict]
) -> None:
    _, public_key_b64 = keypair
    document = sign_document(make_document())
    handler, calls = _counting_handler(lambda _: httpx.Response(200, content=dump(document)))
    clock = _Clock()

    async with _client_for(httpx.MockTransport(handler)) as http:
        client = _cached_client(http, tmp_path, public_key_b64, clock, ttl_seconds=3600)
        first = await client.fetch()
        clock.advance(3599)
        second = await client.fetch()

    assert calls["count"] == 1
    assert first.stale is False and second.stale is False
    assert second.entries == first.entries
    assert (tmp_path / "market_curated_cache").is_dir()


@pytest.mark.anyio
async def test_the_cache_survives_a_new_client_over_the_same_directory(
    tmp_path: Path, keypair: tuple[Ed25519PrivateKey, str], sign_document: Callable[[dict], dict]
) -> None:
    """It is a *disk* cache: a hub restart (a fresh client) within the TTL
    still asks the network nothing."""
    _, public_key_b64 = keypair
    document = sign_document(make_document())
    handler, calls = _counting_handler(lambda _: httpx.Response(200, content=dump(document)))
    clock = _Clock()

    async with _client_for(httpx.MockTransport(handler)) as http:
        await _cached_client(http, tmp_path, public_key_b64, clock).fetch()
        result = await _cached_client(http, tmp_path, public_key_b64, clock).fetch()

    assert calls["count"] == 1
    assert configured(result)[0].id == "acme.tool"


@pytest.mark.anyio
async def test_the_ttl_expiring_triggers_exactly_one_new_fetch(
    tmp_path: Path, keypair: tuple[Ed25519PrivateKey, str], sign_document: Callable[[dict], dict]
) -> None:
    _, public_key_b64 = keypair
    document = sign_document(make_document())
    handler, calls = _counting_handler(lambda _: httpx.Response(200, content=dump(document)))
    clock = _Clock()

    async with _client_for(httpx.MockTransport(handler)) as http:
        client = _cached_client(http, tmp_path, public_key_b64, clock, ttl_seconds=3600)
        await client.fetch()
        clock.advance(3601)
        await client.fetch()
        await client.fetch()

    assert calls["count"] == 2


@pytest.mark.anyio
async def test_a_dead_index_url_is_not_retried_within_the_failure_ttl(
    tmp_path: Path, keypair: tuple[Ed25519PrivateKey, str], caplog: pytest.LogCaptureFixture
) -> None:
    """The negative cache: the failure that made #321 hurt — an index host
    that never answers — costs one attempt per failure TTL, not one per
    marketplace request, and the fallback is still served every time."""
    _, public_key_b64 = keypair

    def dead(_: httpx.Request) -> httpx.Response:
        raise httpx.ConnectError("no route to host")

    handler, calls = _counting_handler(dead)
    clock = _Clock()

    with caplog.at_level(logging.WARNING, logger="palaia_hub.market.curated"):
        async with _client_for(httpx.MockTransport(handler)) as http:
            client = _cached_client(http, tmp_path, public_key_b64, clock, failure_ttl_seconds=300)
            first = await client.fetch()
            clock.advance(299)
            second = await client.fetch()
            third = await client.fetch()

    assert calls["count"] == 1
    for result in (first, second, third):
        assert result.stale is True
        assert "network error" in result.warning
    # One WARNING for the real failure; the cached repeats do not spam the log.
    warnings = [r for r in caplog.records if r.levelno == logging.WARNING]
    assert len(warnings) == 1


@pytest.mark.anyio
async def test_the_failure_ttl_is_shorter_and_expires_into_a_retry(
    tmp_path: Path, keypair: tuple[Ed25519PrivateKey, str], sign_document: Callable[[dict], dict]
) -> None:
    _, public_key_b64 = keypair
    document = sign_document(make_document())
    state = {"up": False}

    def flaky(_: httpx.Request) -> httpx.Response:
        if not state["up"]:
            raise httpx.ConnectError("still down")
        return httpx.Response(200, content=dump(document))

    handler, calls = _counting_handler(flaky)
    clock = _Clock()

    async with _client_for(httpx.MockTransport(handler)) as http:
        client = _cached_client(
            http, tmp_path, public_key_b64, clock, ttl_seconds=3600, failure_ttl_seconds=300
        )
        assert (await client.fetch()).stale is True
        state["up"] = True
        clock.advance(301)
        recovered = await client.fetch()

    assert calls["count"] == 2
    assert recovered.stale is False
    assert configured(recovered)[0].id == "acme.tool"


@pytest.mark.anyio
async def test_a_refused_document_is_negatively_cached_too(
    tmp_path: Path, sign_document: Callable[[dict], dict]
) -> None:
    """A document that downloads fine but fails verification is the case
    #321 describes for every hub today (the pinned key is the discarded
    starter key) — it must not be re-downloaded per request either."""
    wrong_key = Ed25519PrivateKey.generate()
    wrong_public_b64 = base64.b64encode(wrong_key.public_key().public_bytes_raw()).decode()
    document = sign_document(make_document())
    handler, calls = _counting_handler(lambda _: httpx.Response(200, content=dump(document)))
    clock = _Clock()

    async with _client_for(httpx.MockTransport(handler)) as http:
        client = _cached_client(http, tmp_path, wrong_public_b64, clock)
        first = await client.fetch()
        second = await client.fetch()

    assert calls["count"] == 1
    assert "signature" in first.warning.lower()
    assert second.warning == first.warning


@pytest.mark.anyio
async def test_force_bypasses_the_cache_but_records_the_outcome(
    tmp_path: Path, keypair: tuple[Ed25519PrivateKey, str], sign_document: Callable[[dict], dict]
) -> None:
    """The explicit refresh (``MarketService.refresh_curated_index``) always
    asks the URL — and what it learns is what the next plain fetch serves."""
    _, public_key_b64 = keypair
    document = sign_document(make_document())
    handler, calls = _counting_handler(lambda _: httpx.Response(200, content=dump(document)))
    clock = _Clock()

    async with _client_for(httpx.MockTransport(handler)) as http:
        client = _cached_client(http, tmp_path, public_key_b64, clock)
        await client.fetch()
        await client.fetch(force=True)
        await client.fetch()

    assert calls["count"] == 2


@pytest.mark.anyio
async def test_a_changed_key_or_url_does_not_reuse_the_old_outcome(
    tmp_path: Path, keypair: tuple[Ed25519PrivateKey, str], sign_document: Callable[[dict], dict]
) -> None:
    """The cache is keyed by URL *and* public key: fixing ``config.yaml``
    after a failure must take effect at once, not after the failure TTL."""
    _, public_key_b64 = keypair
    document = sign_document(make_document())
    handler, calls = _counting_handler(lambda _: httpx.Response(200, content=dump(document)))
    wrong_key = Ed25519PrivateKey.generate()
    wrong_public_b64 = base64.b64encode(wrong_key.public_key().public_bytes_raw()).decode()
    clock = _Clock()

    async with _client_for(httpx.MockTransport(handler)) as http:
        refused = await _cached_client(http, tmp_path, wrong_public_b64, clock).fetch()
        accepted = await _cached_client(http, tmp_path, public_key_b64, clock).fetch()

    assert calls["count"] == 2
    assert refused.stale is True
    assert accepted.stale is False


@pytest.mark.anyio
async def test_a_configured_index_keeps_palaias_own_add_ons(
    tmp_path: Path,
    keypair: tuple[Ed25519PrivateKey, str],
    sign_document: Callable[[dict], dict],
) -> None:
    """Issue #931: an own signed index used to replace the add-ons the
    release ships; Finance could not be found even by id. An id the index
    shares with one of them keeps the bundled entry."""
    _, public_key_b64 = keypair
    shadow = make_entry(OFFICIAL[0])
    shadow["name"] = "Not the official one"
    document = sign_document({**make_document(), "entries": [make_entry("team.tool"), shadow]})

    def handler(request: httpx.Request) -> httpx.Response:
        return httpx.Response(200, content=dump(document))

    async with _client_for(httpx.MockTransport(handler)) as http:
        client = CuratedIndexClient(
            index_url="https://index.example.test/market-index.json",
            client=http,
            public_key_b64=public_key_b64,
            last_good_path=tmp_path / "last_good.json",
        )
        result = await client.fetch()

    assert [entry.id for entry in configured(result)] == ["team.tool"]
    bundled = {
        entry.id: entry
        for entry in index_entries(load_starter_index(), provenance="official")
    }
    assert result.entries[0] == bundled[OFFICIAL[0]]


@pytest.mark.parametrize(
    "copy",
    [
        json.dumps({"schema_version": 1, "entries": []}).encode(),
        b'{"generated_at": "2026-08-01T00:00:00Z", "entries": ["\xff"]}',
    ],
    ids=["no-generated-at", "not-utf8"],
)
@pytest.mark.anyio
async def test_a_damaged_last_copy_falls_back_to_the_bundled_index(
    tmp_path: Path, keypair: tuple[Ed25519PrivateKey, str], copy: bytes
) -> None:
    """Issue #956: a last copy without generated_at, or not UTF-8, raised
    KeyError or UnicodeDecodeError instead of serving the start index."""
    _, public_key_b64 = keypair
    last_good_path = tmp_path / "last_good.json"
    last_good_path.write_bytes(copy)

    def handler(request: httpx.Request) -> httpx.Response:
        raise httpx.ConnectError("offline")

    async with _client_for(httpx.MockTransport(handler)) as http:
        client = CuratedIndexClient(
            index_url="https://index.example.test/market-index.json",
            client=http,
            public_key_b64=public_key_b64,
            last_good_path=last_good_path,
        )
        result = await client.fetch()

    assert result.stale is True
    assert tuple(entry.id for entry in result.entries) == OFFICIAL
    assert result.generated_at == load_starter_index()["generated_at"]


@pytest.mark.anyio
async def test_an_entry_of_the_retired_registry_is_logged_once(
    tmp_path: Path,
    keypair: tuple[Ed25519PrivateKey, str],
    sign_document: Callable[[dict], dict],
    caplog: pytest.LogCaptureFixture,
) -> None:
    """#913: the index is read on every marketplace request; the entry it
    leaves out is named once, not on every read."""
    _, public_key_b64 = keypair
    retired = _rc15_registry_entry()
    retired["id"] = "once.weather"
    document = sign_document({**make_document(), "entries": [make_entry("acme.tool"), retired]})

    def handler(request: httpx.Request) -> httpx.Response:
        return httpx.Response(200, content=dump(document))

    with caplog.at_level(logging.INFO, logger="palaia_hub.market.curated"):
        async with _client_for(httpx.MockTransport(handler)) as http:
            for _ in range(3):
                client = CuratedIndexClient(
                    index_url="https://index.example.test/market-index.json",
                    client=http,
                    public_key_b64=public_key_b64,
                    last_good_path=tmp_path / "last_good.json",
                )
                await client.fetch(force=True)

    named = [r for r in caplog.records if "'once.weather'" in r.getMessage()]
    assert len(named) == 1


def test_a_manual_row_of_the_retired_registry_is_logged_once(
    caplog: pytest.LogCaptureFixture,
) -> None:
    from palaia_hub.market.manual import _row_to_entry

    row = json.dumps(
        {
            "id": "manual.once",
            "name": "Once",
            "one_liner": "Added by hand under rc15.",
            "kind": "remote",
            "source": {"type": "registry_ref", "value": "io.github.acme/once"},
            "maintainer": "tester",
        }
    )
    with caplog.at_level(logging.INFO, logger="palaia_hub.market.manual"):
        assert [_row_to_entry(row) for _ in range(3)] == [None, None, None]
    assert len([r for r in caplog.records if "'manual.once'" in r.getMessage()]) == 1
