"""The marketplace on the crash-safe state mechanism (SPEC-707; #994-#997).

* an install or update cut off by a process end is undone or completed at the
  next start, and a container that is not the recorded version is never
  connected with the recorded rights (#994);
* a read error or damage in the list of installed add-ons never drops the
  others (#995);
* an install that fails removes only the data it created (#996);
* an install never takes a secret name the store already holds (#997).
"""

from __future__ import annotations

import asyncio
from pathlib import Path
from typing import Any

import pytest

from palaia_hub.config import load_config
from palaia_hub.market import install as install_module
from palaia_hub.market.install import _secret_name
from palaia_hub.market.kept_data import KeptData
from palaia_hub.serve import ProductionApp, build_production_app
from palaia_hub.startup import PROBLEMS
from palaia_hub.state import faults
from palaia_hub.supervisor.policy import AddonSpec

from .conftest import HttpUpstream
from .test_install_container import (
    DIGEST_2,
    IMAGE,
    FakeSupervisor,
    _consent,
    _entry,
    _fake,
    _follow,
    _hub,
    _install,
    _running,
    _update,
)
from .test_install_transactions import _installed_v1

pytestmark = [pytest.mark.anyio, pytest.mark.integration]

KEY = "acme-tool"


async def _restart(tmp_path: Path, fake: FakeSupervisor) -> ProductionApp:
    restarted = await build_production_app(load_config(home=tmp_path), home=tmp_path)
    assert restarted.install_service is not None
    restarted.install_service.runtime = fake
    return restarted


async def _reconciled(restarted: ProductionApp) -> None:
    assert restarted.install_service is not None
    startup = restarted.install_service._reconcile_task
    assert startup is not None
    await asyncio.wait_for(startup, 30)


def _cut_off_at(monkeypatch: pytest.MonkeyPatch, method: str) -> None:
    """The process ends at ``method``: nothing after it, no undo, runs."""

    async def ended(*_args: Any, **_kwargs: Any) -> Any:
        raise faults.Crash(f"process end at {method}")

    async def no_undo(*_args: Any, **_kwargs: Any) -> Any:
        return False

    monkeypatch.setattr(install_module.InstallService, method, ended)
    monkeypatch.setattr(install_module.InstallService, "_undo_install", no_undo)
    monkeypatch.setattr(install_module.InstallService, "_undo_update", no_undo)


async def test_an_install_cut_off_after_its_container_started_is_undone_at_the_start(
    tmp_path: Path, http_upstream: HttpUpstream, monkeypatch: pytest.MonkeyPatch
) -> None:
    """#994: the container ran, the record never got written."""
    fake = _fake(http_upstream)
    production = await _hub(tmp_path, fake)
    async with _running(production) as http:
        _follow(production, _entry("acme.tool", http_upstream))
        _cut_off_at(monkeypatch, "_mount_on")
        consent = await _consent(http, "acme.tool")
        with pytest.raises(faults.Crash):
            await _install(http, "acme.tool", consent["token"])
        assert KEY in fake.running
    monkeypatch.undo()

    restarted = await _restart(tmp_path, fake)
    async with _running(restarted):
        await _reconciled(restarted)
        assert KEY not in fake.running
        # The data was new: it goes with the container.
        assert fake.kept[-1] is False
        assert restarted.install_service is not None
        assert restarted.install_service.installed_store.get(KEY) is None
        assert KEY not in restarted.upstream_service.configs


async def test_an_update_cut_off_after_its_container_started_is_completed_at_the_start(
    tmp_path: Path, http_upstream: HttpUpstream, monkeypatch: pytest.MonkeyPatch
) -> None:
    """#994: v1 was on record while v2 ran; the start finishes the update
    with v2's own rights instead of v1's."""
    fake = _fake(http_upstream)
    production = await _hub(tmp_path, fake)
    async with _running(production) as http:
        await _installed_v1(production, http, http_upstream)
        fake.digest = DIGEST_2
        _cut_off_at(monkeypatch, "_point_upstream_at")
        with pytest.raises(faults.Crash):
            await _update(http)
        v2 = fake.running[KEY]
        assert v2.image.endswith(DIGEST_2)
    monkeypatch.undo()

    restarted = await _restart(tmp_path, fake)
    async with _running(restarted):
        await _reconciled(restarted)
        assert restarted.install_service is not None
        record = restarted.install_service.installed_store.get(KEY)
        assert record is not None and record.pending is None
        assert record.image == v2.image and record.spec == v2.fingerprint()
        upstream = restarted.upstream_service.config(KEY)
        assert upstream.untrusted_content is True  # v2 reads the internet
        assert upstream.url is not None and "/v2" in upstream.url


async def test_a_container_that_is_not_the_recorded_version_is_not_connected(
    tmp_path: Path, http_upstream: HttpUpstream
) -> None:
    """#994: something else runs under the add-on's name: the start does not
    connect it with the port and rights of the recorded version."""
    fake = _fake(http_upstream)
    production = await _hub(tmp_path, fake)
    async with _running(production) as http:
        await _installed_v1(production, http, http_upstream)
    v1 = fake.running[KEY]
    fake.running[KEY] = AddonSpec.model_validate(
        {**v1.model_dump(), "image": v1.image.replace(v1.image.split("@")[-1], DIGEST_2)}
    )
    PROBLEMS.clear()
    restarted = await _restart(tmp_path, fake)
    async with _running(restarted):
        await _reconciled(restarted)
        # Held, not switched off (#1091): nothing of it is connected.
        assert restarted.upstream_service.is_held(KEY)
        assert not restarted.upstream_service.is_up(KEY)
        assert any("did not approve" in str(p) for p in PROBLEMS)
    PROBLEMS.clear()


async def test_a_failed_install_keeps_data_an_earlier_install_left(
    tmp_path: Path, http_upstream: HttpUpstream
) -> None:
    """#996: the image download fails; the volume that was there stays."""
    fake = _fake(http_upstream)
    fake.volumes.add(KEY)
    fake.broken.add(f"{_entry('acme.tool', http_upstream)['source']['value']}@{fake.digest}")
    production = await _hub(tmp_path, fake)
    async with _running(production) as http:
        _follow(production, _entry("acme.tool", http_upstream))
        assert production.install_service is not None
        kept = KeptData(KEY, "acme.tool", "Addon Tool", 1.0, "curated", IMAGE)
        production.install_service.kept_data.put(kept)
        consent = await _consent(http, "acme.tool")
        failed = await _install(http, "acme.tool", consent["token"])
        assert failed.status_code in (400, 500), failed.text
        # Still known as this add-on's, for the next try.
        assert production.install_service.kept_data.get(KEY) == kept
    assert fake.kept == [True]
    assert KEY in fake.volumes


async def test_an_install_never_takes_a_secret_name_the_store_holds(
    tmp_path: Path, http_upstream: HttpUpstream
) -> None:
    """#997: a name already in use (here a Telegram bot's token under the very
    name the install would pick) is neither overwritten nor deleted."""
    fake = _fake(http_upstream)
    production = await _hub(tmp_path, fake)
    async with _running(production) as http:
        _follow(production, _entry("acme.tool", http_upstream))
        assert production.install_service is not None
        store = production.install_service.secret_store
        name = _secret_name("acme.tool", "api_key")
        store.put(name, "the-bot-token")
        consent = await _consent(http, "acme.tool")
        assert (await _install(http, "acme.tool", consent["token"])).status_code == 200
        record = production.install_service.installed_store.get(KEY)
        assert record is not None and name not in record.secret_env.values()
        assert store.get(name) == "the-bot-token"
        assert (await http.delete(f"/api/market/installed/{KEY}")).status_code in (200, 204)
        assert store.get(name) == "the-bot-token"
