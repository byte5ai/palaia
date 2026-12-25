"""Who stands behind an add-on, and its texts in the owner's language
(owner decision 2026-12-23, the second review of the Add-ons page).

* palaia vouches only for its official add-ons: ``verified`` is true for
  ``official`` entries alone, never for an index the owner configured or an
  entry added by hand, and an entry added by hand never takes the id of a
  listed one.
* An entry's texts come in the language of the request, its raw
  ``translations`` are never sent, and the search matches those words too.
* An ``ordered-list`` setting takes only its own choices, each once.
"""

from __future__ import annotations

from pathlib import Path
from typing import Any

import httpx
import pytest
from fastapi import FastAPI

from palaia_hub.i18n import LocaleMiddleware, use_locale
from palaia_hub.market.api import build_market_router
from palaia_hub.market.curated import (
    CuratedIndexClient,
    CuratedIndexResult,
    index_entries,
    load_starter_index,
)
from palaia_hub.market.install import (
    MarketInstallError,
    _plan_hash,
    _preview,
    _provenance_of,
    _split_config,
)
from palaia_hub.market.installed_store import InstalledAddonRecord
from palaia_hub.market.localize import localized_entry
from palaia_hub.market.manual import ManualEntryStore
from palaia_hub.market.models import ManualEntryCreate, MarketEntry
from palaia_hub.market.official import bundled_catalog_result
from palaia_hub.market.service import MarketService

from .conftest import make_document, make_entry


@pytest.fixture
def anyio_backend() -> str:
    return "asyncio"


def _service(tmp_path: Path, document: dict[str, Any] | None = None) -> MarketService:
    """A market with palaia's bundled catalog, and ``document`` as the index
    the owner configured (signature checks are another test's business)."""
    curated = CuratedIndexClient(index_url=None, last_good_path=tmp_path / "last_good.json")
    if document is not None:
        listed = CuratedIndexClient._with_official(
            index_entries(document), bundled_catalog_result()
        )

        async def fetch(*, force: bool = False) -> CuratedIndexResult:
            return CuratedIndexResult(
                entries=listed, generated_at="2026-12-23T00:00:00Z", stale=False
            )

        curated.fetch = fetch  # type: ignore[method-assign]
    return MarketService(
        curated_client=curated, manual_store=ManualEntryStore(tmp_path / "manual.sqlite3")
    )


def _app(service: MarketService) -> FastAPI:
    app = FastAPI()
    app.include_router(build_market_router(service))
    app.add_middleware(LocaleMiddleware)
    return app


def _http(service: MarketService, language: str = "en") -> httpx.AsyncClient:
    return httpx.AsyncClient(
        transport=httpx.ASGITransport(app=_app(service)),
        base_url="http://testserver",
        headers={"Accept-Language": language},
    )


# ------------------------------------------------------------------ trust


def test_palaias_own_add_ons_are_official_and_reviewed() -> None:
    entries = bundled_catalog_result().entries
    assert entries
    assert {e.provenance for e in entries} == {"official"}
    assert all(e.verified for e in entries)


@pytest.mark.anyio
async def test_an_index_cannot_mark_its_entries_reviewed_by_palaia(tmp_path: Path) -> None:
    service = _service(tmp_path, make_document(entries=[make_entry("acme.tool")]))
    async with _http(service) as http:
        entries = (await http.get("/api/market/search")).json()["entries"]
    by_id = {e["id"]: e for e in entries}
    assert by_id["acme.tool"]["provenance"] == "curated"
    assert by_id["acme.tool"]["verified"] is False
    assert by_id["palaia.browser"]["provenance"] == "official"
    assert by_id["palaia.browser"]["verified"] is True


@pytest.mark.anyio
async def test_the_source_filter_tells_official_from_curated(tmp_path: Path) -> None:
    service = _service(tmp_path, make_document(entries=[make_entry("acme.tool")]))
    async with _http(service) as http:
        official = (await http.get("/api/market/search?source=official")).json()["entries"]
        curated = (await http.get("/api/market/search?source=curated")).json()["entries"]
    assert official and {e["provenance"] for e in official} == {"official"}
    assert [e["id"] for e in curated] == ["acme.tool"]


def _manual(entry_id: str) -> dict[str, Any]:
    return {
        "id": entry_id,
        "name": "Look-alike",
        "one_liner": "Added by hand.",
        "kind": "remote",
        "source": {"type": "url", "value": "https://example.com/mcp"},
        "maintainer": "someone",
    }


@pytest.mark.anyio
async def test_an_entry_added_by_hand_cannot_take_an_official_id(tmp_path: Path) -> None:
    service = _service(tmp_path)
    async with _http(service, "de") as http:
        refused = await http.post("/api/market/manual", json=_manual("palaia.browser"))
        assert refused.status_code == 409
        assert "offiziellen Add-ons von palaia" in refused.json()["detail"]
        assert (await http.post("/api/market/manual", json=_manual("me.tool"))).status_code == 201


@pytest.mark.anyio
async def test_an_entry_added_by_hand_never_stands_in_for_a_listed_one(tmp_path: Path) -> None:
    """A row written before the refusal existed (or straight into the store)
    with an official id: the official entry is what gets installed."""
    service = _service(tmp_path)
    service.manual_store.add(ManualEntryCreate(**_manual("palaia.browser")))
    entry = await service.get_entry("palaia.browser")
    assert entry is not None
    assert entry.provenance == "official"
    assert entry.source.value.startswith("ghcr.io/byte5ai/palaia-browser:")


@pytest.mark.anyio
@pytest.mark.parametrize("source", [None, "manual"])
@pytest.mark.parametrize("words", ["", "look-alike"])
async def test_the_search_offers_what_the_id_installs_and_names_what_it_hides(
    tmp_path: Path, source: str | None, words: str
) -> None:
    """rc24 review M8: two cards under one id led to the same plan, one of
    them under the name of the other add-on."""
    service = _service(tmp_path, make_document(entries=[make_entry("acme.tool")]))
    for entry_id in ("palaia.browser", "acme.tool", "me.tool"):
        service.manual_store.add(ManualEntryCreate(**_manual(entry_id)))
    params = {"q": words, **({"source": source} if source else {})}
    async with _http(service) as http:
        found = (await http.get("/api/market/search", params=params)).json()
        ids = [e["id"] for e in found["entries"]]
        assert len(ids) == len(set(ids)) and "me.tool" in ids
        for entry in found["entries"]:
            # Only an entry added by hand can be removed, so only it has one.
            assert (entry.pop("revision") is not None) is (entry["provenance"] == "manual")
            assert (await http.get(f"/api/market/entry/{entry['id']}")).json() == entry
        assert [(h["entry"]["id"], h["entry"]["name"]) for h in found["hidden"]] == [
            ("acme.tool", "Look-alike"),
            ("palaia.browser", "Look-alike"),
        ]
        assert found["hidden"][1]["hidden_by"] == "Browser"


@pytest.mark.anyio
async def test_a_hidden_entry_added_by_hand_can_be_removed(tmp_path: Path) -> None:
    service = _service(tmp_path)
    service.manual_store.add(ManualEntryCreate(**_manual("palaia.browser")))
    url = "/api/market/manual/palaia.browser"
    async with _http(service) as http:
        old = (await http.get("/api/market/search")).json()["hidden"][0]["revision"]
        # Removed and added again elsewhere: the old view names another entry.
        assert (await http.delete(url, params={"revision": old})).status_code == 204
        service.manual_store.add(
            ManualEntryCreate(**{**_manual("palaia.browser"), "name": "Another"})
        )
        assert (await http.delete(url, params={"revision": old})).status_code == 409
        assert (await http.delete(url)).status_code == 409
        hidden = (await http.get("/api/market/search")).json()["hidden"]
        assert [h["entry"]["name"] for h in hidden] == ["Another"]
        gone = await http.delete(url, params={"revision": hidden[0]["revision"]})
        assert gone.status_code == 204
        assert (await http.get("/api/market/search")).json()["hidden"] == []
        assert (await http.delete(url, params={"revision": old})).status_code == 404


@pytest.mark.anyio
async def test_an_offered_entry_added_by_hand_can_be_removed_with_what_the_list_says(
    tmp_path: Path,
) -> None:
    """rc24 final review M3: the search named no revision for an entry added by
    hand that is offered, and removing it asks for one."""
    service = _service(tmp_path)
    service.manual_store.add(ManualEntryCreate(**_manual("me.tool")))
    url = "/api/market/manual/me.tool"
    async with _http(service) as http:
        found = (await http.get("/api/market/search", params={"q": "look-alike"})).json()
        (entry,) = (e for e in found["entries"] if e["id"] == "me.tool")
        assert (await http.delete(url)).status_code == 409
        gone = await http.delete(url, params={"revision": entry["revision"]})
        assert gone.status_code == 204, gone.text
        entries = (await http.get("/api/market/search")).json()["entries"]
        assert "me.tool" not in [e["id"] for e in entries]


def test_an_installed_official_add_on_from_before_reads_as_official() -> None:
    """Records written until rc23 say ``curated`` for palaia's own add-ons."""
    record = InstalledAddonRecord.from_json(
        {
            "upstream_key": "palaia-browser",
            "entry_id": "palaia.browser",
            "name": "Browser",
            "kind": "container",
            "provenance": "curated",
            "installed_ref": "ghcr.io/byte5ai/palaia-browser:0.2.0",
            "image": None,
            "container_name": None,
            "installed_at": 1.0,
        }
    )
    assert _provenance_of(record, None) == "official"
    other = InstalledAddonRecord.from_json(
        {**record.to_json(), "installed_ref": "ghcr.io/acme/tool:1.0.0"}
    )
    assert _provenance_of(other, None) == "curated"


# --------------------------------------------------------------- languages


@pytest.mark.anyio
async def test_entries_come_in_the_language_of_the_request(tmp_path: Path) -> None:
    service = _service(tmp_path)
    async with _http(service, "de-DE,de;q=0.9") as http:
        german = {e["id"]: e for e in (await http.get("/api/market/search")).json()["entries"]}
        single = (await http.get("/api/market/entry/palaia.browser")).json()
    async with _http(service, "en") as http:
        english = {e["id"]: e for e in (await http.get("/api/market/search")).json()["entries"]}

    browser = german["palaia.browser"]
    assert browser["one_liner"].startswith("Ein echter Browser")
    assert browser["data_note"] == "deine Anmeldungen bei Websites"
    assert browser["config_schema"]["properties"]["allowed_sites"]["title"] == "Erlaubte Websites"
    # Only texts change: names, types and defaults stay the catalog's.
    site_access = browser["config_schema"]["properties"]["site_access"]
    assert site_access["enum"] == ["all", "listed"] and site_access["default"] == "all"
    assert single["one_liner"] == browser["one_liner"]
    assert english["palaia.browser"]["one_liner"].startswith("A real browser")
    for entry in [*german.values(), *english.values(), single]:
        assert "translations" not in entry


@pytest.mark.anyio
async def test_the_search_finds_the_words_the_owner_reads(tmp_path: Path) -> None:
    service = _service(tmp_path)
    async with _http(service, "de") as http:
        found = (await http.get("/api/market/search", params={"q": "anmeldungen"})).json()
        # The English words still match in a German dashboard.
        english = (await http.get("/api/market/search", params={"q": "signed in"})).json()
    async with _http(service, "en") as http:
        not_in_english = (await http.get("/api/market/search", params={"q": "anmeldungen"})).json()
    assert [e["id"] for e in found["entries"]] == ["palaia.browser"]
    assert [e["id"] for e in english["entries"]] == ["palaia.browser"]
    assert not_in_english["entries"] == []


def test_the_plan_is_the_same_in_every_language() -> None:
    """The consent is bound to what runs, not to the words the form shows."""
    entry = next(e for e in bundled_catalog_result().entries if e.id == "palaia.browser")
    with use_locale("de"):
        german = _preview(entry, "container", image="ghcr.io/byte5ai/palaia-browser:0.2.0@x")
    with use_locale("en"):
        english = _preview(entry, "container", image="ghcr.io/byte5ai/palaia-browser:0.2.0@x")
    assert german.plan_hash == english.plan_hash
    assert german.config_schema is not None and english.config_schema is not None
    assert german.config_schema["properties"]["allowed_sites"]["title"] == "Erlaubte Websites"
    assert english.config_schema["properties"]["allowed_sites"]["title"] == "Allowed websites"
    assert _plan_hash(entry, "container", url=None, image="i") == _plan_hash(
        localized_entry(entry, "de"), "container", url=None, image="i"
    )


@pytest.mark.parametrize(
    "other",
    [
        {"provenance": "curated", "verified": False},
        {"provenance": "manual", "verified": False},
        {"verified": False},
        {"maintainer": "someone else"},
    ],
)
def test_the_plan_is_another_one_when_someone_else_stands_behind_it(
    other: dict[str, Any],
) -> None:
    """rc24 review B11: the same image from another source is another plan."""
    entry = next(e for e in bundled_catalog_result().entries if e.id == "palaia.browser")
    moved = entry.model_copy(update=other)
    assert _plan_hash(entry, "container", url=None, image="i") != _plan_hash(
        moved, "container", url=None, image="i"
    )


def test_the_preview_carries_the_listing_it_was_made_from() -> None:
    entry = next(e for e in bundled_catalog_result().entries if e.id == "palaia.browser")
    with use_locale("de"):
        preview = _preview(entry, "container", image="i")
        assert preview.entry == localized_entry(entry)
    sent = preview.model_dump(mode="json")["entry"]
    assert sent["one_liner"].startswith("Ein echter Browser")
    assert (sent["provenance"], sent["verified"]) == ("official", True)
    assert "translations" not in sent


def test_every_translation_names_only_what_its_entry_has() -> None:
    """A translated setting or choice the entry does not declare is a typo
    that would leave the owner with English text."""
    for raw in load_starter_index()["entries"]:
        properties = (raw.get("config_schema") or {}).get("properties") or {}
        for language, said in (raw.get("translations") or {}).items():
            assert language in {"de", "es", "fr", "it"}, (raw["id"], language)
            for name, field in (said.get("config") or {}).items():
                assert name in properties, (raw["id"], language, name)
                values = {str(o["value"]) for o in properties[name].get("options") or []}
                assert set(field.get("options") or {}) <= values, (raw["id"], language, name)


# ------------------------------------------------------------ ordered list


def _ordered_entry() -> MarketEntry:
    return MarketEntry(
        id="acme.prices",
        name="Prices",
        one_liner="Prices.",
        kind="container",
        source={"type": "image", "value": "ghcr.io/acme/prices:1.0.0"},  # type: ignore[arg-type]
        config_schema={
            "type": "object",
            "properties": {
                "services": {
                    "type": "string",
                    "format": "ordered-list",
                    "default": "alpha, beta",
                    "options": [
                        {"value": "alpha", "title": "Alpha"},
                        {"value": "beta", "title": "Beta"},
                        {"value": "gamma", "title": "Gamma", "secret": "gamma_key"},
                    ],
                },
                "gamma_key": {"type": "secret"},
            },
        },
        maintainer="acme",
        verified=False,
        provenance="manual",
    )


def test_an_ordered_list_keeps_the_order_as_one_string() -> None:
    plain, _secret, _mounts = _split_config(_ordered_entry(), {"services": "gamma,alpha ,  beta"})
    assert plain == {"services": "gamma, alpha, beta"}


@pytest.mark.parametrize(
    ("value", "word"),
    [("alpha, delta", "delta"), ("alpha, beta, alpha", "alpha")],
)
def test_an_ordered_list_takes_only_its_own_choices_once(value: str, word: str) -> None:
    with pytest.raises(MarketInstallError, match=word):
        _split_config(_ordered_entry(), {"services": value})
