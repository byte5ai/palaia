"""Removing an add-on keeps its data unless the owner deletes it
(owner decision 2026-12-23, the second review of the Add-ons page).

The supervisor is the fake of :mod:`.test_install_container`, which keeps a
volume per add-on as the real one does; everything on the hub's side runs.
"""

from __future__ import annotations

from pathlib import Path

import pytest

from palaia_hub.market.kept_data import KeptData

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

        removed = await http.delete(f"/api/market/installed/{KEY}", params={"delete_data": "true"})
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
        assert (await http.delete(f"/api/market/kept-data/{KEY}")).status_code == 204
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


def _record() -> KeptData:
    return KeptData(addon_key=KEY, entry_id="acme.tool", name="Addon Tool", removed_at=1.0)
