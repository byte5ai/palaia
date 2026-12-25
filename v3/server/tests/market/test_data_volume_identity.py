"""The data volume itself says whose it is (final rc24 review, finding 6).

A restored backup takes the hub's record of kept data back to an earlier day,
while the volumes stay as they are. The first tests are the reviewer's own
scenario, over a real backup and a real restore; the supervisor is the fake of
:mod:`.test_install_container`, which labels volumes as the real one does.
"""

from __future__ import annotations

import shutil
from pathlib import Path
from typing import Any

import httpx
import pytest

from palaia_hub import backup_crypto
from palaia_hub.backup import ArchivePlan, write_archive_file
from palaia_hub.market.kept_data import KEPT_DATA_RELATIVE_PATH, KeptData, KeptDataStore
from palaia_hub.restore import restore_archive
from palaia_hub.upstream.monitor import UpstreamHealthMonitor

from .conftest import HttpUpstream
from .test_install_container import FakeSupervisor, _entry, _fake, _hub, _running, _update
from .test_install_crash_safe import _reconciled, _restart
from .test_kept_data_owner import DATA, KEY, _add, _image, _left_behind, _lists

pytestmark = [pytest.mark.anyio, pytest.mark.integration]

PASSWORD = "a backup password"
OTHER_IMAGE = "ghcr.io/somebody/other-tool:1.0.0"


def _both(upstream: HttpUpstream) -> list[dict[str, Any]]:
    """Two add-ons whose ids share one key, and so one volume name."""
    return [
        _entry("acme.tool", upstream),
        _entry("acme-tool", upstream, name="Other Tool", **_image(OTHER_IMAGE)),
    ]


def _back_up(home: Path, folder: Path) -> Path:
    backup_crypto.set_password(home, PASSWORD)
    folder.mkdir()
    plan = ArchivePlan(home)
    target = folder / "backup.zip"
    write_archive_file(home, target, mode=0o600, plan=plan)
    return target


def _restore(archive: Path, home: Path) -> None:
    restore_archive(archive, home, password=lambda: PASSWORD, replace=True)


async def _kept(http: httpx.AsyncClient) -> list[dict[str, Any]]:
    found: list[dict[str, Any]] = (await http.get("/api/market/kept-data")).json()
    return found


async def _delete_kept(http: httpx.AsyncClient) -> None:
    (kept,) = await _kept(http)
    gone = await http.delete(DATA, params={"removal_id": kept["removal_id"]})
    assert gone.status_code == 204, gone.text


async def _restored_over_another_ones_data(
    tmp_path: Path, upstream: HttpUpstream, fake: FakeSupervisor
) -> Path:
    """acme.tool is removed with its data kept and a backup is made. Its data
    is deleted; acme-tool is installed and leaves its own. The backup is
    restored: the hub's record names acme.tool, the volume is acme-tool's."""
    home = tmp_path / "home"
    home.mkdir()
    async with _running(production := await _hub(home, fake)) as http:
        _lists(production, *_both(upstream))
        await _left_behind(http, "acme.tool")
    archive = _back_up(home, tmp_path / "backups")
    async with _running(production := await _restart(home, fake)) as http:
        _lists(production, *_both(upstream))
        await _delete_kept(http)
        await _left_behind(http, "acme-tool")
        assert KEY in fake.volumes
    _restore(archive, home)
    return home


@pytest.mark.parametrize("entry_id", ["acme.tool", "acme-tool"])
async def test_after_a_restore_the_data_of_another_add_on_is_not_mounted(
    tmp_path: Path, http_upstream: HttpUpstream, entry_id: str
) -> None:
    """The reviewer's scenario: acme.tool ran on acme-tool's data."""
    fake = _fake(http_upstream)
    home = await _restored_over_another_ones_data(tmp_path, http_upstream, fake)
    async with _running(production := await _restart(home, fake)) as http:
        _lists(production, *_both(http_upstream))
        applied = len(fake.applied)
        refused = await _add(http, entry_id)
        assert refused.status_code == 409, refused.text
        assert refused.json()["code"] == "kept_data"
        assert "Add-ons › Installed › Kept data" in refused.json()["detail"]
        assert len(fake.applied) == applied and KEY in fake.volumes

        # The way out it names: look at it, delete it, install.
        await _delete_kept(http)
        assert KEY not in fake.volumes
        assert (await _add(http, entry_id)).status_code == 200


async def test_after_a_restore_the_list_does_not_name_the_wrong_add_on(
    tmp_path: Path, http_upstream: HttpUpstream
) -> None:
    """The same scenario, seen from the list the owner deletes from."""
    fake = _fake(http_upstream)
    home = await _restored_over_another_ones_data(tmp_path, http_upstream, fake)
    old = KeptDataStore(home / KEPT_DATA_RELATIVE_PATH).get(KEY)
    assert old is not None
    async with _running(production := await _restart(home, fake)) as http:
        _lists(production, *_both(http_upstream))
        # Asked with the removal the restored record names, unseen.
        silently = await http.delete(DATA, params={"removal_id": old.removal_id})
        assert silently.status_code == 409, silently.text
        assert KEY in fake.volumes
        (kept,) = await _kept(http)
        assert kept["entry_id"] == ""
        assert kept["removal_id"] != old.removal_id


async def test_after_a_restore_an_installed_add_on_leaves_another_ones_data_alone(
    tmp_path: Path, http_upstream: HttpUpstream
) -> None:
    """The backup says acme.tool is installed; the volume is acme-tool's."""
    fake = _fake(http_upstream)
    home = tmp_path / "home"
    home.mkdir()
    async with _running(production := await _hub(home, fake)) as http:
        _lists(production, *_both(http_upstream))
        assert (await _add(http, "acme.tool")).status_code == 200
    archive = _back_up(home, tmp_path / "backups")
    async with _running(production := await _restart(home, fake)) as http:
        _lists(production, *_both(http_upstream))
        assert (await http.delete(f"/api/market/installed/{KEY}")).status_code == 204
        await _delete_kept(http)
        await _left_behind(http, "acme-tool")
    theirs = fake.volume_labels[KEY]
    _restore(archive, home)

    async with _running(production := await _restart(home, fake)) as http:
        _lists(
            production,
            _entry("acme.tool", http_upstream, **_image("ghcr.io/acme/addon-tool:2.0.0")),
        )
        applied = len(fake.applied)
        (installed,) = (await http.get("/api/market/installed")).json()
        assert installed["up"] is False
        url = f"/api/market/installed/{KEY}"
        refused = await http.delete(
            url, params={"delete_data": "true", "installed_at": installed["installed_at"]}
        )
        assert refused.status_code == 409, refused.text
        assert "Kept data" in refused.json()["detail"]
        assert len(fake.applied) == applied
        # Removed with the data kept: it is nobody's in the list.
        assert (await http.delete(url)).status_code == 204
        assert fake.volume_labels[KEY] == theirs
        (kept,) = await _kept(http)
        assert kept["entry_id"] == ""


@pytest.mark.parametrize("age", ["now", "rc23", "older supervisor"])
async def test_on_one_hub_nothing_changes_for_the_add_ons_own_data(
    tmp_path: Path, http_upstream: HttpUpstream, monkeypatch: pytest.MonkeyPatch, age: str
) -> None:
    """Update, restart, removal with the data kept and the same add-on again;
    also on a volume without an id, and with a supervisor that knows none."""

    async def not_now(_monitor: UpstreamHealthMonitor) -> None:
        """The regular health check: a hub that stops during the first one,
        while an add-on is removed, waits for it without end."""

    monkeypatch.setattr(UpstreamHealthMonitor, "start", not_now)
    fake = _fake(http_upstream)
    fake.names_volumes = age == "now"
    home = tmp_path / "home"
    home.mkdir()
    async with _running(production := await _hub(home, fake)) as http:
        _lists(production, _entry("acme.tool", http_upstream))
        assert (await _add(http, "acme.tool")).status_code == 200
    # The server was updated: hub and, except in one case, supervisor.
    fake.names_volumes = age != "older supervisor"
    newer = _entry("acme.tool", http_upstream, **_image("ghcr.io/acme/addon-tool:2.0.0"))
    async with _running(production := await _restart(home, fake)) as http:
        await _reconciled(production)
        labels = dict(fake.volume_labels)
        _lists(production, newer)
        (installed,) = (await http.get("/api/market/installed")).json()
        assert installed["up"] is True, installed
        updated = await _update(http)
        assert updated.status_code == 200, updated.text
        assert (await http.delete(f"/api/market/installed/{KEY}")).status_code == 204
        (kept,) = await _kept(http)
        assert kept["entry_id"] == "acme.tool"
    async with _running(production := await _restart(home, fake)) as http:
        _lists(production, newer)
        again = await _add(http, "acme.tool")
        assert again.status_code == 200, again.text
        assert await _kept(http) == []
        # The very volume it had.
        assert fake.volume_labels == labels and KEY in fake.volumes
        await _uninstall_with_data(http)
        assert KEY not in fake.volumes


async def _uninstall_with_data(http: httpx.AsyncClient) -> None:
    (installed,) = (await http.get("/api/market/installed")).json()
    gone = await http.delete(
        f"/api/market/installed/{KEY}",
        params={"delete_data": "true", "installed_at": installed["installed_at"]},
    )
    assert gone.status_code == 204, gone.text


async def test_a_restored_record_with_the_volume_s_id_still_counts(
    tmp_path: Path, http_upstream: HttpUpstream
) -> None:
    """The add-on's own data after a restore: the id proves it."""
    fake = _fake(http_upstream)
    home = tmp_path / "home"
    home.mkdir()
    async with _running(production := await _hub(home, fake)) as http:
        _lists(production, *_both(http_upstream))
        await _left_behind(http, "acme.tool")
    _restore(_back_up(home, tmp_path / "backups"), home)
    async with _running(production := await _restart(home, fake)) as http:
        _lists(production, *_both(http_upstream))
        assert (await _add(http, "acme.tool")).status_code == 200


async def test_a_restored_record_without_an_id_proves_nothing(
    tmp_path: Path, http_upstream: HttpUpstream
) -> None:
    """Written by rc23 or with its supervisor: whether the volume was replaced
    since cannot be told, so nobody gets it before the owner looked."""
    fake = _fake(http_upstream)
    fake.names_volumes = False
    home = tmp_path / "home"
    home.mkdir()
    async with _running(production := await _hub(home, fake)) as http:
        _lists(production, *_both(http_upstream))
        await _left_behind(http, "acme.tool")
    _restore(_back_up(home, tmp_path / "backups"), home)
    fake.names_volumes = True
    async with _running(production := await _restart(home, fake)) as http:
        _lists(production, *_both(http_upstream))
        applied = len(fake.applied)
        refused = await _add(http, "acme.tool")
        assert refused.status_code == 409, refused.text
        assert len(fake.applied) == applied and KEY in fake.volumes
        await _delete_kept(http)
        assert (await _add(http, "acme.tool")).status_code == 200


async def test_an_install_cut_off_before_a_restore_does_not_delete_newer_data(
    tmp_path: Path, http_upstream: HttpUpstream
) -> None:
    """The journal of an unfinished install is in the backup too; taking the
    install back deletes only the volume that install made."""
    fake = _fake(http_upstream)
    home = tmp_path / "home"
    home.mkdir()
    async with _running(production := await _hub(home, fake)) as http:
        _lists(production, *_both(http_upstream))
        real = fake.apply

        async def cut_off(*args: Any, **kwargs: Any) -> Any:
            await real(*args, **kwargs)
            shutil.copytree(home, tmp_path / "earlier")
            return await fake.status(KEY)

        fake.apply = cut_off  # type: ignore[method-assign]
        assert (await _add(http, "acme.tool")).status_code == 200
        fake.apply = real  # type: ignore[method-assign]
        await _uninstall_with_data(http)
        await _left_behind(http, "acme-tool")
    theirs = fake.volume_labels[KEY]
    async with _running(production := await _restart(tmp_path / "earlier", fake)) as http:
        await _reconciled(production)
        assert (await http.get("/api/market/installed")).json() == []
        assert KEY in fake.volumes and fake.volume_labels[KEY] == theirs


def test_a_record_of_a_restore_keeps_only_what_an_id_proves(tmp_path: Path) -> None:
    from palaia_hub.market.kept_data import doubt_restored

    path = tmp_path / KEPT_DATA_RELATIVE_PATH
    doubt_restored(tmp_path)
    assert not path.exists()
    store = KeptDataStore(path)
    proven = KeptData("a-tool", "a.tool", "A", 1.0, "curated", OTHER_IMAGE, volume="1f")
    # The supervisor said it has none, so any later one would have an id.
    unlabelled = KeptData("b-tool", "b.tool", "B", 1.0, "curated", OTHER_IMAGE, volume="")
    unknown = KeptData("c-tool", "c.tool", "C", 1.0, "curated", OTHER_IMAGE)
    for record in (proven, unlabelled, unknown):
        store.put(record)
    doubt_restored(tmp_path)
    restored = KeptDataStore(path)
    assert restored.get("a-tool") == proven
    assert restored.get("b-tool") == unlabelled
    doubted = restored.get("c-tool")
    assert doubted is not None
    assert (doubted.entry_id, doubted.provenance) == ("", None)
    assert doubted.removal_id != unknown.removal_id
    # A file that cannot be read is the hub's start to report.
    path.write_bytes(b"{")
    doubt_restored(tmp_path)
    assert path.read_bytes() == b"{"
