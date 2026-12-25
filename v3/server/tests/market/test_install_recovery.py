"""Recovery of add-on installs and updates a process end cut off (#1047).

* the start reads an open change again under its key's lock, so an install
  that finished while recovery waited is never taken back;
* an update cut off with no container (the old one removed, the new one not
  created yet) or with the new one created but never started is settled
  only once a version runs: the new one if it is exactly what the update
  started, else the one before it;
* a failed install keeps its record until its undo is through, so a process
  end during the undo is finished at the next start;
* a record from before #994 (no fingerprint) is connected only if the
  container is exactly its approved version;
* a remote add-on's interrupted install is settled too, and a damaged list
  of installed add-ons stops only the marketplace, which says so;
* the screen of an add-on palaia holds back is not opened.
"""

from __future__ import annotations

import asyncio
from dataclasses import dataclass, replace
from pathlib import Path
from typing import Any

import pytest

from palaia_hub.market import install as install_module
from palaia_hub.market.screen import ScreenUnavailable
from palaia_hub.serve import ProductionApp
from palaia_hub.startup import PROBLEMS
from palaia_hub.state import faults
from palaia_hub.supervisor.policy import AddonSpec
from palaia_hub.supervisor.service import AddonStatus

from .conftest import HttpUpstream
from .test_install_container import (
    DIGEST_1,
    DIGEST_2,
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
from .test_install_crash_safe import _cut_off_at, _reconciled, _restart
from .test_install_transactions import _installed_v1

pytestmark = [pytest.mark.anyio, pytest.mark.integration]

KEY = "acme-tool"


def _service(production: ProductionApp) -> install_module.InstallService:
    assert production.install_service is not None
    return production.install_service


# ------------------------------------------------------- stale pending


@dataclass
class _GatedSupervisor(FakeSupervisor):
    """Holds every apply until ``gate`` opens."""

    gate: asyncio.Event | None = None

    async def apply(
        self, key: str, spec: AddonSpec, *, volume: str | None = None, owner: str = ""
    ) -> AddonStatus:
        if self.gate is not None:
            await self.gate.wait()
        return await super().apply(key, spec, volume=volume, owner=owner)


async def test_recovery_never_takes_back_an_install_that_finished_while_it_waited(
    tmp_path: Path, http_upstream: HttpUpstream
) -> None:
    gate = asyncio.Event()
    fake = _GatedSupervisor(host=_fake(http_upstream).host, gate=gate)
    production = await _hub(tmp_path, fake)
    service = _service(production)
    async with _running(production) as http:
        _follow(production, _entry("acme.tool", http_upstream))
        consent = await _consent(http, "acme.tool")
        install = asyncio.create_task(_install(http, "acme.tool", consent["token"]))
        while (record := service.installed_store.get(KEY)) is None or record.pending is None:
            await asyncio.sleep(0.01)
        # Recovery sees the open install, then waits for its key's lock.
        recovery = asyncio.create_task(service._finish_interrupted())
        await asyncio.sleep(0.05)
        gate.set()
        assert (await install).status_code == 200
        await recovery
        record = service.installed_store.get(KEY)
        assert record is not None and record.pending is None
        assert KEY in fake.running
        assert KEY in production.upstream_service.configs


# ------------------------------------------------- update cut off midway


@dataclass
class _CutApply(FakeSupervisor):
    """The next apply ends the process after removing the old container
    (``missing``) or after creating the new one (``created``)."""

    cut: str | None = None

    async def apply(
        self, key: str, spec: AddonSpec, *, volume: str | None = None, owner: str = ""
    ) -> AddonStatus:
        cut, self.cut = self.cut, None
        if cut == "missing":
            self.running.pop(key, None)
            raise faults.Crash("process end after the old container was removed")
        if cut == "created":
            self.running[key] = spec
            self.created.add(key)
            raise faults.Crash("process end after the new container was created")
        return await super().apply(key, spec, volume=volume, owner=owner)


async def _cut_update(
    tmp_path: Path, http_upstream: HttpUpstream, monkeypatch: pytest.MonkeyPatch, cut: str
) -> _CutApply:
    fake = _CutApply(host=_fake(http_upstream).host)
    production = await _hub(tmp_path, fake)

    async def no_undo(*_args: Any, **_kwargs: Any) -> bool:
        return False  # the process is gone: nothing more runs in it

    async with _running(production) as http:
        await _installed_v1(production, http, http_upstream)
        fake.digest = DIGEST_2
        fake.cut = cut
        monkeypatch.setattr(install_module.InstallService, "_undo_update", no_undo)
        with pytest.raises(faults.Crash):
            await _update(http)
    monkeypatch.undo()
    return fake


async def test_an_update_cut_off_with_no_container_brings_the_old_version_back(
    tmp_path: Path, http_upstream: HttpUpstream, monkeypatch: pytest.MonkeyPatch
) -> None:
    fake = await _cut_update(tmp_path, http_upstream, monkeypatch, "missing")
    assert KEY not in fake.running
    restarted = await _restart(tmp_path, fake)
    async with _running(restarted):
        await _reconciled(restarted)
        record = _service(restarted).installed_store.get(KEY)
        assert record is not None and record.pending is None
        assert record.image is not None and record.image.endswith(DIGEST_1)
        running = fake.running.get(KEY)
        assert running is not None and KEY not in fake.created
        assert running.image == record.image and running.fingerprint() == record.spec
        upstream = restarted.upstream_service.config(KEY)
        assert upstream.enabled and upstream.url is not None and "/v2" not in upstream.url


async def test_an_update_cut_off_before_its_container_started_completes_only_once_it_runs(
    tmp_path: Path, http_upstream: HttpUpstream, monkeypatch: pytest.MonkeyPatch
) -> None:
    fake = await _cut_update(tmp_path, http_upstream, monkeypatch, "created")
    assert KEY in fake.created
    restarted = await _restart(tmp_path, fake)
    async with _running(restarted):
        await _reconciled(restarted)
        record = _service(restarted).installed_store.get(KEY)
        assert record is not None and record.pending is None
        assert record.image is not None and record.image.endswith(DIGEST_2)
        # Started, not just recorded: the container runs the new version.
        assert KEY not in fake.created
        assert fake.running[KEY].fingerprint() == record.spec
        upstream = restarted.upstream_service.config(KEY)
        assert upstream.enabled and upstream.url is not None and "/v2" in upstream.url


# ------------------------------------------------ install undo cut off


@dataclass
class _RemoveEnds(FakeSupervisor):
    """The first remove ends the process."""

    ends: bool = True

    async def remove(self, key: str, *, keep_data: bool = False, volume: str | None = None) -> None:
        if self.ends:
            self.ends = False
            raise faults.Crash("process end while the failed install was taken back")
        await super().remove(key, keep_data=keep_data, volume=volume)


async def test_a_failed_install_cut_off_while_taken_back_is_finished_at_the_start(
    tmp_path: Path, http_upstream: HttpUpstream, monkeypatch: pytest.MonkeyPatch
) -> None:
    fake = _RemoveEnds(host=_fake(http_upstream).host)
    production = await _hub(tmp_path, fake)

    async def mount_fails(*_args: Any, **_kwargs: Any) -> None:
        raise OSError(28, "No space left on device")

    async with _running(production) as http:
        _follow(production, _entry("acme.tool", http_upstream))
        monkeypatch.setattr(install_module.InstallService, "_mount_on", mount_fails)
        consent = await _consent(http, "acme.tool")
        with pytest.raises(faults.Crash):
            await _install(http, "acme.tool", consent["token"])
        assert KEY in fake.running
        # What the install started is still on record for the next start.
        record = _service(production).installed_store.get(KEY)
        assert record is not None and record.pending is not None
    monkeypatch.undo()

    restarted = await _restart(tmp_path, fake)
    async with _running(restarted):
        await _reconciled(restarted)
        assert KEY not in fake.running
        assert _service(restarted).installed_store.get(KEY) is None
        assert KEY not in restarted.upstream_service.configs


# ------------------------------------------- records without fingerprint


async def _installed_without_fingerprint(
    tmp_path: Path, http_upstream: HttpUpstream
) -> FakeSupervisor:
    """v1 installed, its record as a hub before #994 wrote it: no fingerprint."""
    fake = _fake(http_upstream)
    production = await _hub(tmp_path, fake)
    async with _running(production) as http:
        await _installed_v1(production, http, http_upstream)
        store = _service(production).installed_store
        record = store.get(KEY)
        assert record is not None and record.approved is not None
        store.put(replace(record, spec=None))
    return fake


async def test_a_record_without_fingerprint_is_connected_only_as_approved(
    tmp_path: Path, http_upstream: HttpUpstream
) -> None:
    fake = await _installed_without_fingerprint(tmp_path, http_upstream)
    v1 = fake.running[KEY]
    restarted = await _restart(tmp_path, fake)
    async with _running(restarted):
        await _reconciled(restarted)
        assert restarted.upstream_service.config(KEY).enabled is True
        record = _service(restarted).installed_store.get(KEY)
        # Checked once, then kept for every later start.
        assert record is not None and record.spec == v1.fingerprint()


async def test_a_record_without_fingerprint_does_not_connect_other_settings(
    tmp_path: Path, http_upstream: HttpUpstream
) -> None:
    """Same image, but with the network right the owner never approved."""
    fake = await _installed_without_fingerprint(tmp_path, http_upstream)
    v1 = fake.running[KEY]
    fake.running[KEY] = AddonSpec.model_validate({**v1.model_dump(), "network": True})
    PROBLEMS.clear()
    restarted = await _restart(tmp_path, fake)
    async with _running(restarted):
        await _reconciled(restarted)
        # Held, not switched off (#1091): nothing of it is connected.
        assert restarted.upstream_service.is_held(KEY)
        assert not restarted.upstream_service.is_up(KEY)
        assert any("did not approve" in str(p) for p in PROBLEMS)
        # Its screen stays closed too.
        with pytest.raises(ScreenUnavailable, match="did not approve"):
            await _service(restarted).screen_url(KEY)
    PROBLEMS.clear()


async def test_the_screen_of_a_container_that_is_not_the_recorded_version_stays_closed(
    tmp_path: Path, http_upstream: HttpUpstream
) -> None:
    fake = _fake(http_upstream)
    production = await _hub(tmp_path, fake)
    async with _running(production) as http:
        _follow(production, _entry("acme.tool", http_upstream))
        consent = await _consent(http, "acme.tool")
        assert (await _install(http, "acme.tool", consent["token"])).status_code == 200
        service = _service(production)
        url = await service.screen_url(KEY)
        assert ":6080/" in url
        approved = fake.running[KEY]
        fake.running[KEY] = AddonSpec.model_validate({**approved.model_dump(), "web_port": 5900})
        with pytest.raises(ScreenUnavailable, match="did not approve"):
            await service.screen_url(KEY)


# ------------------------------------------------- remote-only, damaged


def _remote_entry(upstream: HttpUpstream) -> dict[str, Any]:
    body = _entry(
        "acme.remote",
        upstream,
        kind="remote",
        source={"type": "url", "value": upstream.url},
        permissions=[],
    )
    body.pop("container")
    return body


async def test_an_interrupted_remote_install_is_taken_back_at_the_start(
    tmp_path: Path, http_upstream: HttpUpstream, monkeypatch: pytest.MonkeyPatch
) -> None:
    """Nothing in the store has a container: the open install is settled anyway."""
    fake = _fake(http_upstream)
    production = await _hub(tmp_path, fake)
    async with _running(production) as http:
        _follow(production, _remote_entry(http_upstream))
        _cut_off_at(monkeypatch, "_mount_on")
        consent = await _consent(http, "acme.remote")
        with pytest.raises(faults.Crash):
            await _install(http, "acme.remote", consent["token"])
        record = _service(production).installed_store.get("acme-remote")
        assert record is not None and record.pending is not None
    monkeypatch.undo()

    restarted = await _restart(tmp_path, fake)
    async with _running(restarted):
        await _reconciled(restarted)
        assert _service(restarted).installed_store.get("acme-remote") is None
        assert "acme-remote" not in restarted.upstream_service.configs


async def test_a_damaged_list_of_installed_add_ons_stops_only_the_marketplace(
    tmp_path: Path, http_upstream: HttpUpstream
) -> None:
    fake = _fake(http_upstream)
    production = await _hub(tmp_path, fake)
    async with _running(production) as http:
        await _installed_v1(production, http, http_upstream)
    (tmp_path / "market_installed.json").write_text("{not json", encoding="utf-8")
    PROBLEMS.clear()
    restarted = await _restart(tmp_path, fake)
    async with _running(restarted) as http:
        assert any("damaged" in str(p) for p in PROBLEMS)
        listed = await http.get("/api/market/installed")
        assert listed.status_code == 503
        assert "damaged" in listed.json()["detail"]
        assert (await http.get("/api/health")).status_code == 200
    PROBLEMS.clear()
