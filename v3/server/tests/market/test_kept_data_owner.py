"""Whose kept data it is (rc24 review B4): a data volume is named by the
add-on's key, which several entry ids share, so palaia mounts it only for
the add-on that left it: the same entry id from the same source.
"""

from __future__ import annotations

import asyncio
from pathlib import Path
from typing import Any

import httpx
import pytest

from palaia_hub.market.curated import CuratedIndexResult
from palaia_hub.market.kept_data import KeptData, KeptDataStore, is_same_addon
from palaia_hub.market.models import MarketEntry
from palaia_hub.serve import ProductionApp
from palaia_hub.supervisor.service import DataVolume

from .conftest import HttpUpstream
from .test_install_container import (
    IMAGE,
    FakeSupervisor,
    _consent,
    _entry,
    _fake,
    _hub,
    _install,
    _running,
    _update,
)

DATA = "/api/market/kept-data/acme-tool"
pytestmark = [pytest.mark.anyio, pytest.mark.integration]

KEY = "acme-tool"
OFFICIAL = "ghcr.io/byte5ai/palaia-tool"


def _lists(production: ProductionApp, *bodies: dict[str, Any], provenance: str = "curated") -> None:
    """The catalog lists ``bodies`` now."""
    result = CuratedIndexResult(
        entries=tuple(
            MarketEntry(**{"verified": True, "provenance": provenance, **body}) for body in bodies
        ),
        generated_at="2026-12-24T00:00:00Z",
        stale=False,
    )

    async def fetch(*, force: bool = False) -> CuratedIndexResult:
        return result

    assert production.install_service is not None
    production.install_service.market_service.curated_client.fetch = fetch  # type: ignore[method-assign]


def _image(value: str) -> dict[str, Any]:
    return {"source": {"type": "image", "value": value}}


async def _add(http: httpx.AsyncClient, entry_id: str) -> httpx.Response:
    return await _install(http, entry_id, (await _consent(http, entry_id))["token"])


async def _left_behind(http: httpx.AsyncClient, entry_id: str) -> None:
    """``entry_id`` was installed and removed; its data stayed."""
    installed = await _add(http, entry_id)
    assert installed.status_code == 200, installed.text
    assert (await http.delete(f"/api/market/installed/{KEY}")).status_code == 204


def _refused(response: httpx.Response, fake: FakeSupervisor, applied: int) -> str:
    """Nothing was started and nothing deleted; the message."""
    assert response.status_code == 409, response.text
    assert len(fake.applied) == applied
    assert KEY in fake.volumes
    return str(response.json()["detail"])


async def test_an_add_on_with_the_same_key_does_not_get_another_one_s_data(
    tmp_path: Path, http_upstream: HttpUpstream
) -> None:
    fake = _fake(http_upstream)
    production = await _hub(tmp_path, fake)
    async with _running(production) as http:
        _lists(
            production,
            _entry("acme.tool", http_upstream),
            _entry("acme-tool", http_upstream, name="Look-alike"),
        )
        await _left_behind(http, "acme.tool")
        applied = len(fake.applied)
        message = _refused(await _add(http, "acme-tool"), fake, applied)
        # It names the data and the way to delete it.
        assert "'Addon Tool' (acme.tool, key acme-tool)" in message
        assert "Add-ons › Installed › Kept data" in message
        assert (await http.get("/api/market/installed")).json() == []
        # Still its owner's.
        assert (await _add(http, "acme.tool")).status_code == 200
        assert (await http.delete(f"/api/market/installed/{KEY}")).status_code == 204

        # Deleted by the owner, the place is free.
        (kept,) = (await http.get("/api/market/kept-data")).json()
        assert (
            await http.delete(DATA, params={"removal_id": kept["removal_id"]})
        ).status_code == 204
        assert (await _add(http, "acme-tool")).status_code == 200


@pytest.mark.parametrize(
    ("language", "place"),
    [
        ("de", "Add-ons › Installiert › Aufbewahrte Daten"),
        ("es", "Complementos › Instalados › Datos conservados"),
        ("fr", "Modules › Installés › Données conservées"),
        ("it", "Componenti aggiuntivi › Installati › Dati conservati"),
    ],
)
async def test_the_refusal_names_the_place_as_the_dashboard_does(
    tmp_path: Path, http_upstream: HttpUpstream, language: str, place: str
) -> None:
    fake = _fake(http_upstream)
    production = await _hub(tmp_path, fake)
    async with _running(production) as http:
        http.headers["Accept-Language"] = language
        _lists(production, _entry("acme.tool", http_upstream))
        fake.volumes.add(KEY)
        assert place in _refused(await _add(http, "acme.tool"), fake, 0)
        assert production.install_service is not None
        production.install_service.kept_data.put(
            KeptData(KEY, "acme-tool", "Other", 1.0, provenance="curated", installed_ref=IMAGE)
        )
        message = _refused(await _add(http, "acme.tool"), fake, 0)
        assert place in message and "'Other' (acme-tool, " in message


@pytest.mark.parametrize(
    ("provenance", "image"),
    [("curated", "ghcr.io/somebody/else:1.0.0"), ("manual", f"{IMAGE}")],
    ids=["another image", "another source"],
)
async def test_the_same_id_from_elsewhere_does_not_get_the_data(
    tmp_path: Path, http_upstream: HttpUpstream, provenance: str, image: str
) -> None:
    fake = _fake(http_upstream)
    production = await _hub(tmp_path, fake)
    async with _running(production) as http:
        _lists(production, _entry("acme.tool", http_upstream))
        await _left_behind(http, "acme.tool")
        applied = len(fake.applied)
        _lists(
            production,
            _entry("acme.tool", http_upstream, **_image(image)),
            provenance=provenance,
        )
        _refused(await _add(http, "acme.tool"), fake, applied)


async def test_data_nobody_is_known_for_is_refused_listed_and_deletable(
    tmp_path: Path, http_upstream: HttpUpstream
) -> None:
    """A volume rc23 left behind: no record says whose it is."""
    fake = _fake(http_upstream)
    fake.volumes.add(KEY)
    production = await _hub(tmp_path, fake)
    async with _running(production) as http:
        _lists(production, _entry("acme.tool", http_upstream))
        message = _refused(await _add(http, "acme.tool"), fake, 0)
        assert KEY in message
        (kept,) = (await http.get("/api/market/kept-data")).json()
        assert (kept["addon_key"], kept["entry_id"], kept["name"]) == (KEY, "", KEY)
        assert (
            await http.delete(DATA, params={"removal_id": kept["removal_id"]})
        ).status_code == 204
        assert (await _add(http, "acme.tool")).status_code == 200


async def test_a_new_version_of_the_same_add_on_gets_its_data(
    tmp_path: Path, http_upstream: HttpUpstream
) -> None:
    fake = _fake(http_upstream)
    production = await _hub(tmp_path, fake)
    async with _running(production) as http:
        _lists(production, _entry("acme.tool", http_upstream))
        await _left_behind(http, "acme.tool")
        _lists(
            production,
            _entry("acme.tool", http_upstream, **_image(IMAGE.rpartition(":")[0] + ":2.0.0")),
        )
        assert (await _add(http, "acme.tool")).status_code == 200
        assert (await http.get("/api/market/kept-data")).json() == []


async def test_when_the_supervisor_cannot_say_nothing_is_mounted(
    tmp_path: Path, http_upstream: HttpUpstream, monkeypatch: pytest.MonkeyPatch
) -> None:
    fake = _fake(http_upstream)
    production = await _hub(tmp_path, fake)

    async def cannot_say(key: str) -> DataVolume:
        return DataVolume(exists=None)

    async with _running(production) as http:
        _lists(production, _entry("acme.tool", http_upstream))
        monkeypatch.setattr(fake, "volume", cannot_say)
        refused = await _add(http, "acme.tool")
        assert refused.status_code == 503, refused.text
        assert fake.applied == []


async def test_an_update_to_something_else_under_the_same_id_is_refused(
    tmp_path: Path, http_upstream: HttpUpstream
) -> None:
    """The installed add-on's data would go to it just the same."""
    fake = _fake(http_upstream)
    production = await _hub(tmp_path, fake)
    async with _running(production) as http:
        _lists(production, _entry("acme.tool", http_upstream))
        assert (await _add(http, "acme.tool")).status_code == 200
        applied = len(fake.applied)
        _lists(
            production,
            _entry("acme.tool", http_upstream, **_image("ghcr.io/somebody/else:9.0.0")),
            provenance="manual",
        )
        (listed,) = (await http.get("/api/market/installed")).json()
        assert listed["update_available"] is False
        response = await _update(http)
        assert response.status_code == 409, response.text
        assert len(fake.applied) == applied


async def test_two_installs_at_once_do_not_share_the_place(
    tmp_path: Path, http_upstream: HttpUpstream
) -> None:
    fake = _fake(http_upstream)
    production = await _hub(tmp_path, fake)
    async with _running(production) as http:
        _lists(
            production,
            _entry("acme.tool", http_upstream),
            _entry("acme-tool", http_upstream, name="Look-alike"),
        )
        first = (await _consent(http, "acme.tool"))["token"]
        second = (await _consent(http, "acme-tool"))["token"]
        answers = await asyncio.gather(
            _install(http, "acme.tool", first), _install(http, "acme-tool", second)
        )
        assert sorted(a.status_code for a in answers) == [200, 400]
        assert len({key for key, _spec in fake.applied}) == 1
        assert len(fake.applied) == 1


def _market_entry(provenance: str, image: str, entry_id: str = "palaia.tool") -> MarketEntry:
    return MarketEntry.model_validate(
        {
            "id": entry_id,
            "name": "Tool",
            "one_liner": "A tool.",
            "kind": "container",
            "source": {"type": "image", "value": image},
            "maintainer": "tests",
            "provenance": provenance,
            "verified": provenance != "manual",
        }
    )


@pytest.mark.parametrize(
    ("provenance", "ref", "entry", "own"),
    [
        # palaia's own add-on: its catalog entry changed only its version …
        ("official", f"{OFFICIAL}:1", ("official", f"{OFFICIAL}:2@sha256:{'a' * 64}"), True),
        # … or moved to another image, which its signed catalog may do.
        ("official", f"{OFFICIAL}:1", ("official", "ghcr.io/byte5ai/palaia-new:2"), True),
        # Until rc23 it was recorded as curated.
        ("curated", f"{OFFICIAL}:1", ("official", "ghcr.io/byte5ai/palaia-new:2"), True),
        ("curated", "ghcr.io/somebody/tool:1", ("official", f"{OFFICIAL}:2"), False),
        # Somebody else's list naming palaia's id.
        ("official", f"{OFFICIAL}:1", ("curated", "ghcr.io/somebody/tool:1"), False),
        ("manual", "localhost:5000/tool:1", ("manual", "localhost:5000/tool:2"), True),
        ("manual", "localhost:5000/tool:1", ("manual", "localhost:5000/tool2:1"), False),
        # Nothing is known about where it came from.
        (None, None, ("official", f"{OFFICIAL}:2"), False),
    ],
)
def test_the_owner_is_the_entry_id_and_where_it_came_from(
    provenance: str | None, ref: str | None, entry: tuple[str, str], own: bool
) -> None:
    kept = KeptData("palaia-tool", "palaia.tool", "Tool", 1.0, provenance, ref)
    assert is_same_addon(kept, _market_entry(*entry)) is own
    assert is_same_addon(kept, _market_entry(*entry, entry_id="palaia-tool")) is False


def test_where_kept_data_came_from_is_stored(tmp_path: Path) -> None:
    store = KeptDataStore(tmp_path / "kept.json")
    kept = KeptData("palaia-tool", "palaia.tool", "Tool", 1.0, "official", f"{OFFICIAL}:1")
    store.put(kept)
    assert KeptDataStore(tmp_path / "kept.json").get("palaia-tool") == kept


FOREIGN = "ghcr.io/somebody/else:9.0.0"


async def _not_offered_and_refused(
    http: httpx.AsyncClient, fake: FakeSupervisor, applied: int
) -> None:
    """No update to it is offered, and none runs with the old data and keys."""
    (listed,) = (await http.get("/api/market/installed")).json()
    assert listed["update_available"] is False
    response = await _update(http)
    assert response.status_code == 409, response.text
    assert len(fake.applied) == applied
    assert not any(FOREIGN.split(":")[0] in spec.image for _key, spec in fake.applied)


async def test_another_image_in_the_same_catalog_is_not_an_update(
    tmp_path: Path, http_upstream: HttpUpstream
) -> None:
    """Final rc24 review 7, first scenario: the followed list names another
    image repository under the same id."""
    fake = _fake(http_upstream)
    production = await _hub(tmp_path, fake)
    async with _running(production) as http:
        _lists(production, _entry("acme.tool", http_upstream))
        assert (await _add(http, "acme.tool")).status_code == 200
        applied = len(fake.applied)
        _lists(production, _entry("acme.tool", http_upstream, **_image(FOREIGN)))
        await _not_offered_and_refused(http, fake, applied)
        # The same repository is one, whatever its version.
        _lists(
            production,
            _entry("acme.tool", http_upstream, **_image(IMAGE.rpartition(":")[0] + ":2.0.0")),
        )
        (listed,) = (await http.get("/api/market/installed")).json()
        assert listed["update_available"] is True
        assert (await _update(http)).status_code == 200


async def test_another_entry_added_by_hand_under_the_same_id_is_not_an_update(
    tmp_path: Path, http_upstream: HttpUpstream
) -> None:
    """Final rc24 review 7, second scenario: an entry added by hand is hidden
    by the catalog, removed as hidden, and added again for another image."""
    fake = _fake(http_upstream)
    production = await _hub(tmp_path, fake)
    async with _running(production) as http:
        _lists(production)
        added = await http.post("/api/market/manual", json=_entry("acme.tool", http_upstream))
        assert added.status_code == 201, added.text
        assert (await _add(http, "acme.tool")).status_code == 200
        applied = len(fake.applied)

        _lists(production, _entry("acme.tool", http_upstream, name="Listed"))
        (hidden,) = (await http.get("/api/market/search")).json()["hidden"]
        gone = await http.delete(
            "/api/market/manual/acme.tool", params={"revision": hidden["revision"]}
        )
        assert gone.status_code == 204, gone.text
        _lists(production)
        added = await http.post(
            "/api/market/manual", json=_entry("acme.tool", http_upstream, **_image(FOREIGN))
        )
        assert added.status_code == 201, added.text
        await _not_offered_and_refused(http, fake, applied)


async def test_a_refused_install_says_why_in_a_word_the_dashboard_reads(
    tmp_path: Path, http_upstream: HttpUpstream
) -> None:
    """Final rc24 review M2: both were a bare 409, so the dashboard called
    another add-on's data a changed plan."""
    fake = _fake(http_upstream)
    production = await _hub(tmp_path, fake)
    async with _running(production) as http:
        _lists(
            production,
            _entry("acme.tool", http_upstream),
            _entry("acme-tool", http_upstream, name="Look-alike"),
        )
        await _left_behind(http, "acme.tool")
        other = await _add(http, "acme-tool")
        assert (other.status_code, other.json().get("code")) == (409, "kept_data")
        token = (await _consent(http, "acme.tool"))["token"]
        fake.digest = "sha256:" + "9" * 64
        changed = await _install(http, "acme.tool", token)
        assert (changed.status_code, changed.json().get("code")) == (409, "plan_changed")
