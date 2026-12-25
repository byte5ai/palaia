"""Removing an add-on keeps its data unless the owner deletes it
(owner decision 2026-12-23, the second review of the Add-ons page).

The supervisor is the fake of :mod:`.test_install_container`, which keeps a
volume per add-on as the real one does; everything on the hub's side runs.
"""

from __future__ import annotations

from pathlib import Path

import httpx
import pytest

from palaia_hub.market.kept_data import KeptData
from palaia_hub.supervisor.service import DataVolume

from .conftest import HttpUpstream
from .test_install_container import (
    SECRET,
    _consent,
    _entry,
    _fake,
    _follow,
    _hub,
    _install,
    _market_secrets,
    _running,
)

pytestmark = [pytest.mark.anyio, pytest.mark.integration]

KEY = "acme-tool"


async def test_removing_keeps_the_data_and_installing_again_uses_it(
    tmp_path: Path, http_upstream: HttpUpstream
) -> None:
    fake = _fake(http_upstream)
    production = await _hub(tmp_path, fake)
    async with _running(production) as http:
        _follow(
            production,
            _entry(
                "acme.tool",
                http_upstream,
                data_note="your notes",
                translations={"de": {"data_note": "deine Notizen"}},
            ),
        )
        consent = await _consent(http, "acme.tool")
        assert (await _install(http, "acme.tool", consent["token"])).status_code == 200
        installed = (await http.get("/api/market/installed")).json()
        assert installed[0]["tool_count"] >= 1
        assert installed[0]["data_note"] == "your notes"
        german = await http.get("/api/market/installed", headers={"Accept-Language": "de"})
        assert german.json()[0]["data_note"] == "deine Notizen"

        assert (await http.delete(f"/api/market/installed/{KEY}")).status_code == 204
        assert fake.kept[-1] is True
        assert KEY in fake.volumes
        # The keys go with it all the same: a new install asks for them again.
        assert not any(_market_secrets(production).values())
        kept = (await http.get("/api/market/kept-data")).json()
        assert [(k["addon_key"], k["entry_id"], k["name"]) for k in kept] == [
            (KEY, "acme.tool", "Addon Tool")
        ]

        consent = await _consent(http, "acme.tool")
        assert (await _install(http, "acme.tool", consent["token"])).status_code == 200
        # The same volume, by the same key; no longer left behind.
        assert fake.applied[-1][0] == KEY and KEY in fake.volumes
        assert (await http.get("/api/market/kept-data")).json() == []
        assert fake.applied[-1][1].env["API_KEY"] == SECRET


async def test_removing_with_its_data_deletes_the_data(
    tmp_path: Path, http_upstream: HttpUpstream
) -> None:
    fake = _fake(http_upstream)
    production = await _hub(tmp_path, fake)
    async with _running(production) as http:
        _follow(production, _entry("acme.tool", http_upstream))
        consent = await _consent(http, "acme.tool")
        assert (await _install(http, "acme.tool", consent["token"])).status_code == 200

        removed = await http.delete(
            f"/api/market/installed/{KEY}",
            params={"delete_data": "true", "installed_at": await _installed_at(http)},
        )
        assert removed.status_code == 204
        assert fake.kept[-1] is False
        assert KEY not in fake.volumes
        assert (await http.get("/api/market/kept-data")).json() == []


async def test_kept_data_is_deleted_on_request_and_never_while_in_use(
    tmp_path: Path, http_upstream: HttpUpstream
) -> None:
    fake = _fake(http_upstream)
    production = await _hub(tmp_path, fake)
    async with _running(production) as http:
        _follow(production, _entry("acme.tool", http_upstream))
        consent = await _consent(http, "acme.tool")
        assert (await _install(http, "acme.tool", consent["token"])).status_code == 200
        assert (await http.delete(f"/api/market/installed/{KEY}")).status_code == 204

        # Installed again: its data is in use and cannot be deleted from here.
        consent = await _consent(http, "acme.tool")
        assert (await _install(http, "acme.tool", consent["token"])).status_code == 200
        assert production.install_service is not None
        # A record left over from the removal (say, a process end before the
        # install cleared it): its volume is the installed add-on's now.
        production.install_service.kept_data.put(_record())
        assert (await http.get("/api/market/kept-data")).json() == []
        refused = await http.delete(f"/api/market/kept-data/{KEY}")
        assert refused.status_code == 409
        assert KEY in fake.volumes

        assert (await http.delete(f"/api/market/installed/{KEY}")).status_code == 204
        shown = {"removal_id": await _removal_id(http)}
        url = f"/api/market/kept-data/{KEY}"
        assert (await http.delete(url, params=shown)).status_code == 204
        assert KEY not in fake.volumes
        assert (await http.get("/api/market/kept-data")).json() == []
        assert (await http.delete(f"/api/market/kept-data/{KEY}")).status_code == 404


async def test_kept_data_whose_volume_is_gone_is_not_listed(
    tmp_path: Path, http_upstream: HttpUpstream
) -> None:
    fake = _fake(http_upstream)
    production = await _hub(tmp_path, fake)
    async with _running(production) as http:
        _follow(production, _entry("acme.tool", http_upstream))
        consent = await _consent(http, "acme.tool")
        assert (await _install(http, "acme.tool", consent["token"])).status_code == 200
        assert (await http.delete(f"/api/market/installed/{KEY}")).status_code == 204
        fake.volumes.discard(KEY)  # removed outside palaia
        assert (await http.get("/api/market/kept-data")).json() == []
        assert production.install_service is not None
        assert production.install_service.kept_data.get(KEY) is None


async def test_an_old_dialog_never_deletes_the_data_of_a_later_removal(
    tmp_path: Path, http_upstream: HttpUpstream
) -> None:
    """rc24 review M5: the key comes back with every install, so it does not
    say whose data a dialog opened earlier showed."""
    fake = _fake(http_upstream)
    production = await _hub(tmp_path, fake)
    url = f"/api/market/kept-data/{KEY}"
    async with _running(production) as http:
        _follow(production, _entry("acme.tool", http_upstream))
        await _install_and_remove(http)
        old = await _removal_id(http)
        assert (await http.delete(url, params={"removal_id": old})).status_code == 204

        await _install_and_remove(http)
        for named in ({"removal_id": old}, {}):
            refused = await http.delete(url, params=named)
            assert refused.status_code == 409, refused.text
            assert "Nothing was deleted" in refused.json()["detail"]
        assert KEY in fake.volumes
        new = await _removal_id(http)
        assert new != old
        assert (await http.delete(url, params={"removal_id": new})).status_code == 204
        assert KEY not in fake.volumes


async def test_an_old_remove_dialog_never_removes_a_later_installation(
    tmp_path: Path, http_upstream: HttpUpstream
) -> None:
    """The same for "Remove with its data" of an add-on installed again since."""
    fake = _fake(http_upstream)
    production = await _hub(tmp_path, fake)
    url = f"/api/market/installed/{KEY}"
    async with _running(production) as http:
        _follow(production, _entry("acme.tool", http_upstream))
        consent = await _consent(http, "acme.tool")
        assert (await _install(http, "acme.tool", consent["token"])).status_code == 200
        old = await _installed_at(http)
        assert (await http.delete(url)).status_code == 204
        consent = await _consent(http, "acme.tool")
        assert (await _install(http, "acme.tool", consent["token"])).status_code == 200

        for named in (
            {"delete_data": "true", "installed_at": old},
            {"installed_at": old},
            {"delete_data": "true"},
        ):
            refused = await http.delete(url, params=named)
            assert refused.status_code == 409, refused.text
            assert "Nothing was removed" in refused.json()["detail"]
        assert KEY in fake.volumes
        assert [a["upstream_key"] for a in (await http.get("/api/market/installed")).json()] == [
            KEY
        ]
        assert (
            await http.delete(
                url, params={"delete_data": "true", "installed_at": await _installed_at(http)}
            )
        ).status_code == 204
        assert KEY not in fake.volumes


async def test_listing_never_drops_the_record_of_a_later_removal(
    tmp_path: Path, http_upstream: HttpUpstream, monkeypatch: pytest.MonkeyPatch
) -> None:
    """The supervisor says the volume of an old record is gone; meanwhile the
    add-on was installed and removed again."""
    fake = _fake(http_upstream)
    production = await _hub(tmp_path, fake)
    async with _running(production) as http:
        assert production.install_service is not None
        kept = production.install_service.kept_data
        kept.put(_record())
        later = _record()

        async def volume(addon_key: str) -> DataVolume:
            kept.put(later)
            return DataVolume(exists=False, id="")

        monkeypatch.setattr(fake, "volume", volume)
        assert (await http.get("/api/market/kept-data")).json() == []
        assert kept.get(KEY) == later


def test_a_record_without_an_id_gets_a_lasting_one() -> None:
    """rc23 wrote none, and drops it when it writes the file after a downgrade."""
    raw = {k: v for k, v in _record().to_json().items() if k != "removal_id"}
    first = KeptData.from_json(raw)
    assert first.removal_id and KeptData.from_json(raw) == first
    assert KeptData.from_json({**raw, "removed_at": 2.0}).removal_id != first.removal_id


async def _install_and_remove(http: httpx.AsyncClient) -> None:
    consent = await _consent(http, "acme.tool")
    assert (await _install(http, "acme.tool", consent["token"])).status_code == 200
    assert (await http.delete(f"/api/market/installed/{KEY}")).status_code == 204


async def _removal_id(http: httpx.AsyncClient) -> str:
    kept = (await http.get("/api/market/kept-data")).json()
    return str(next(item["removal_id"] for item in kept if item["addon_key"] == KEY))


async def _installed_at(http: httpx.AsyncClient) -> str:
    installed = (await http.get("/api/market/installed")).json()
    return repr(next(item["installed_at"] for item in installed if item["upstream_key"] == KEY))


def _record() -> KeptData:
    return KeptData(addon_key=KEY, entry_id="acme.tool", name="Addon Tool", removed_at=1.0)
