"""Crash and race windows of add-on installs, updates and the start (#1091).

* a failed update whose rollback could not start the previous version keeps
  its change on record, so the next start settles it instead of skipping it;
* an install that fails after another add-on's job saved the shared gateway
  config with its server in it never comes back as a configured server;
* no container add-on is probed or mounted before its container was checked;
* the start's check of an add-on runs under its lock, so an uninstall in
  between is never undone;
* a new update replaces a change an earlier start could not settle: its
  record and its hold go once the new version runs;
* every hold the start makes is settled: an add-on comes back once a late
  supervisor answers, however late, and the hold of an install the start
  took back ends, so a new install under the same key connects.
"""

from __future__ import annotations

import asyncio
from dataclasses import dataclass, field, replace
from pathlib import Path
from typing import Any

import pytest

from palaia_hub.config import load_config
from palaia_hub.market import install as install_module
from palaia_hub.market.curated import CuratedIndexResult
from palaia_hub.market.install import InstallRequest
from palaia_hub.market.installed_store import PendingChange
from palaia_hub.market.models import MarketEntry
from palaia_hub.market.supervisor_client import SupervisorRequestError
from palaia_hub.serve import ProductionApp
from palaia_hub.startup import PROBLEMS
from palaia_hub.state import faults
from palaia_hub.supervisor.policy import AddonSpec
from palaia_hub.supervisor.service import AddonStatus

from .conftest import HttpUpstream
from .test_install_container import (
    DIGEST_2,
    IMAGE,
    SECRET,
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
V1 = f"{IMAGE}@sha256:{'1' * 64}"
V2 = f"{IMAGE}@{DIGEST_2}"


def _service(production: ProductionApp) -> install_module.InstallService:
    assert production.install_service is not None
    return production.install_service


async def _restarted(tmp_path: Path, fake: FakeSupervisor) -> ProductionApp:
    restarted = await _restart(tmp_path, fake)
    PROBLEMS.clear()
    return restarted


# ------------------------------------------- update rollback keeps pending


@dataclass
class _NoWayBack(FakeSupervisor):
    """Once the new version was applied, the previous one fails to start too."""

    def __post_init__(self) -> None:
        self.broken.add(V2)

    async def apply(
        self, key: str, spec: AddonSpec, *, volume: str | None = None, owner: str = ""
    ) -> AddonStatus:
        if spec.image == V2:
            self.broken.add(V1)
        return await super().apply(key, spec, volume=volume, owner=owner)


async def test_an_update_whose_rollback_fails_stays_open_for_the_next_start(
    tmp_path: Path, http_upstream: HttpUpstream
) -> None:
    fake = _NoWayBack(host=_fake(http_upstream).host)
    production = await _hub(tmp_path, fake)
    async with _running(production) as http:
        await _installed_v1(production, http, http_upstream)
        fake.digest = DIGEST_2
        failed = await _update(http)
        assert failed.status_code == 400, failed.text
        assert "could not start the previous version again" in failed.json()["detail"]
        # The change stays on record: the add-on is off, not settled.
        record = _service(production).installed_store.get(KEY)
        assert record is not None and record.pending is not None
        assert record.pending.action == "update"
        assert production.upstream_service.is_held(KEY)
        assert not production.upstream_service.is_up(KEY)

    fake.broken.clear()  # the cause is gone by the next start
    restarted = await _restarted(tmp_path, fake)
    async with _running(restarted):
        await _reconciled(restarted)
        record = _service(restarted).installed_store.get(KEY)
        assert record is not None and record.pending is None
        assert record.image == V1
        assert fake.running[KEY].image == V1
        assert fake.running[KEY].fingerprint() == record.spec
        assert not restarted.upstream_service.is_held(KEY)
        assert restarted.upstream_service.is_up(KEY)


# --------------------------------------------------- two installs at once


def _listed(*bodies: dict[str, Any]) -> CuratedIndexResult:
    entries = tuple(
        MarketEntry(**{**body, "verified": True, "provenance": "curated"}) for body in bodies
    )
    return CuratedIndexResult(entries=entries, generated_at="2026-12-12T00:00:00Z", stale=False)


async def test_a_failed_install_never_comes_back_from_another_installs_save(
    tmp_path: Path, http_upstream: HttpUpstream, monkeypatch: pytest.MonkeyPatch
) -> None:
    """Install B saves the shared gateway config while A's server is
    registered; A then fails before its own save."""
    fake = _fake(http_upstream)
    production = await _hub(tmp_path, fake)
    service = _service(production)
    listing = _listed(
        _entry("acme.tool", http_upstream), _entry("beta.tool", http_upstream, name="Beta Tool")
    )

    async def fetch(*, force: bool = False) -> Any:
        return listing

    service.market_service.curated_client.fetch = fetch  # type: ignore[method-assign]
    real_mount = install_module.InstallService._mount_on

    async def mount_on(self: install_module.InstallService, key: str, paths: list[str]) -> None:
        if key != KEY:
            await real_mount(self, key, paths)
            return
        # B runs its whole install while A's server is registered.
        done = await self.install(
            "beta.tool",
            InstallRequest(
                consent_token=beta["token"],
                profiles=["default"],
                config={"region": "eu", "api_key": SECRET},
            ),
        )
        assert done.upstream_key == "beta-tool"
        raise OSError(28, "No space left on device")

    async with _running(production) as http:
        acme = await _consent(http, "acme.tool")
        beta = await _consent(http, "beta.tool")
        monkeypatch.setattr(install_module.InstallService, "_mount_on", mount_on)
        failed = await _install(http, "acme.tool", acme["token"])
        monkeypatch.undo()
        assert failed.status_code == 500, failed.text
        assert service.installed_store.get(KEY) is None
        assert service.installed_store.get("beta-tool") is not None
        saved = load_config(home=tmp_path).gateway.upstreams
        assert [u.key for u in saved] == ["beta-tool"]

    restarted = await _restarted(tmp_path, fake)
    async with _running(restarted):
        await _reconciled(restarted)
        assert KEY not in restarted.upstream_service.configs
        assert "beta-tool" in restarted.upstream_service.configs


# --------------------------------------- no probe before the container check


@dataclass
class _SlowStatus(FakeSupervisor):
    """Every status answer is held back until ``gate`` opens; ``asked`` is
    set by the first request. The answer is what ran when it was asked."""

    gate: asyncio.Event = field(default_factory=asyncio.Event)
    asked: asyncio.Event = field(default_factory=asyncio.Event)

    async def status(self, key: str) -> AddonStatus:
        answer = await super().status(key)
        self.asked.set()
        await self.gate.wait()
        return answer


async def test_a_container_add_on_is_not_connected_before_its_container_was_checked(
    tmp_path: Path, http_upstream: HttpUpstream
) -> None:
    fake = _fake(http_upstream)
    production = await _hub(tmp_path, fake)
    async with _running(production) as http:
        await _installed_v1(production, http, http_upstream)
        assert production.upstream_service.is_up(KEY)

    slow = _SlowStatus(host=fake.host, running=fake.running, volumes=fake.volumes)
    restarted = await _restarted(tmp_path, slow)
    async with _running(restarted):
        await asyncio.wait_for(slow.asked.wait(), 10)
        # The health monitor's pass while the supervisor has not answered.
        await restarted.upstream_service.probe_all()
        assert restarted.upstream_service.is_held(KEY)
        assert not restarted.upstream_service.is_up(KEY)
        slow.gate.set()
        await _reconciled(restarted)
        assert not restarted.upstream_service.is_held(KEY)
        assert restarted.upstream_service.is_up(KEY)


async def test_a_container_that_is_not_the_approved_version_stays_held(
    tmp_path: Path, http_upstream: HttpUpstream
) -> None:
    """Held, not switched off: the owner's own setting is untouched, also in
    ``config.yaml`` when something else saves it meanwhile."""
    fake = _fake(http_upstream)
    production = await _hub(tmp_path, fake)
    async with _running(production) as http:
        await _installed_v1(production, http, http_upstream)
    v1 = fake.running[KEY]
    fake.running[KEY] = AddonSpec.model_validate({**v1.model_dump(), "network": True})
    restarted = await _restarted(tmp_path, fake)
    async with _running(restarted):
        await _reconciled(restarted)
        assert any("did not approve" in str(p) for p in PROBLEMS)
        await restarted.upstream_service.probe_all()
        assert restarted.upstream_service.is_held(KEY)
        assert not restarted.upstream_service.is_up(KEY)
        _service(restarted)._persist()
        saved = {u.key: u for u in load_config(home=tmp_path).gateway.upstreams}
        assert saved[KEY].enabled is True
    PROBLEMS.clear()


# --------------------------------------------- start check under the lock


async def test_an_uninstall_while_the_start_checks_the_add_on_stays_done(
    tmp_path: Path, http_upstream: HttpUpstream
) -> None:
    """A record from before #994 gets its fingerprint at the start; an
    uninstall meanwhile is not undone by writing the old record back. (No
    secret setting: the uninstall leaves nothing the check would miss.)"""
    fake = _fake(http_upstream)
    production = await _hub(tmp_path, fake)
    async with _running(production) as http:
        plain = {"type": "object", "properties": {"region": {"type": "string"}}}
        _follow(production, _entry("acme.tool", http_upstream, config_schema=plain))
        consent = await _consent(http, "acme.tool")
        installed = await http.post(
            "/api/market/entry/acme.tool/install",
            json={"consent_token": consent["token"], "profiles": [], "config": {"region": "eu"}},
        )
        assert installed.status_code == 200, installed.text
        store = _service(production).installed_store
        record = store.get(KEY)
        assert record is not None and record.approved is not None
        store.put(replace(record, spec=None))
    slow = _SlowStatus(host=fake.host, running=fake.running, volumes=fake.volumes)
    restarted = await _restarted(tmp_path, slow)
    service = _service(restarted)
    async with _running(restarted):
        await asyncio.wait_for(slow.asked.wait(), 10)
        uninstall = asyncio.create_task(service.uninstall(KEY))
        await asyncio.sleep(0.1)
        slow.gate.set()
        await _reconciled(restarted)
        await asyncio.wait_for(uninstall, 10)
        assert service.installed_store.get(KEY) is None
        assert KEY not in slow.running
        assert KEY not in restarted.upstream_service.configs


# ------------------------------------------- a new update over an old job


async def test_a_new_update_replaces_a_change_the_start_could_not_settle(
    tmp_path: Path, http_upstream: HttpUpstream
) -> None:
    fake = _fake(http_upstream)
    production = await _hub(tmp_path, fake)
    service = _service(production)
    async with _running(production) as http:
        _follow(production, _entry("acme.tool", http_upstream))
        consent = await _consent(http, "acme.tool")
        assert (await _install(http, "acme.tool", consent["token"])).status_code == 200
        record = service.installed_store.get(KEY)
        assert record is not None
        # What an earlier, unsettled change left: its job on record, its own
        # secret, and the add-on held.
        service.secret_store.put("market.acme.tool.stale", "sk-stale")
        service.installed_store.put(
            replace(
                record,
                pending=PendingChange(
                    action="settings",
                    image=record.image,
                    spec="sha256:stale",
                    approved=record.approved,
                    installed_ref=record.installed_ref,
                    plain_env=record.plain_env,
                    secret_env={"API_KEY": "market.acme.tool.stale"},
                ),
            )
        )
        production.upstream_service.hold(KEY)

        fake.digest = DIGEST_2
        done = await _update(http)
        assert done.status_code == 200, done.text
        record = service.installed_store.get(KEY)
        assert record is not None and record.pending is None and record.image == V2
        assert service.secret_store.get("market.acme.tool.stale") is None
        assert not production.upstream_service.is_held(KEY)
        assert production.upstream_service.is_up(KEY)
        assert ":6080/" in await service.screen_url(KEY)
        applied = len(fake.applied)

    restarted = await _restarted(tmp_path, fake)
    async with _running(restarted):
        await _reconciled(restarted)
        # No stale job runs at the next start.
        assert len(fake.applied) == applied
        assert _service(restarted).installed_store.get(KEY) == record
        assert restarted.upstream_service.is_up(KEY)


# ------------------------------------------------- every start hold settles


@dataclass
class _LateSupervisor(FakeSupervisor):
    """Not running at first; counts the requests it could not answer."""

    refused: int = 0

    def _check(self) -> None:
        if not self.available:
            self.refused += 1
        super()._check()


async def test_an_add_on_comes_back_when_the_supervisor_answers_after_the_first_tries(
    tmp_path: Path, http_upstream: HttpUpstream, monkeypatch: pytest.MonkeyPatch
) -> None:
    """The supervisor comes up only after the start's quick tries: the
    add-on is connected then, without another start of the hub."""
    fake = _fake(http_upstream)
    production = await _hub(tmp_path, fake)
    async with _running(production) as http:
        await _installed_v1(production, http, http_upstream)
        assert production.upstream_service.is_up(KEY)

    monkeypatch.setattr(install_module, "RECONCILE_ATTEMPTS", 2)
    monkeypatch.setattr(install_module, "RECONCILE_RETRY_SECONDS", 0.01)
    monkeypatch.setattr(install_module, "RECONCILE_MAX_RETRY_SECONDS", 0.05, raising=False)
    late = _LateSupervisor(
        host=fake.host, running=fake.running, volumes=fake.volumes, available=False
    )
    restarted = await _restarted(tmp_path, late)
    async with _running(restarted):
        async with asyncio.timeout(10):
            while late.refused < 2:
                await asyncio.sleep(0.01)
        # Well past the quick tries, and longer than the longest wait.
        await asyncio.sleep(0.3)
        assert restarted.upstream_service.is_held(KEY)
        late.available = True
        await _reconciled(restarted)
        assert not restarted.upstream_service.is_held(KEY)
        assert restarted.upstream_service.is_up(KEY)
        assert late.refused > 2


async def test_a_new_install_after_the_start_took_back_a_cut_off_one_connects(
    tmp_path: Path, http_upstream: HttpUpstream, monkeypatch: pytest.MonkeyPatch
) -> None:
    """Cut off after its record, before its server was saved: the start
    takes the install back, with no server to unregister. The hold the
    start put on its key ends with it, so a new install connects."""
    fake = _fake(http_upstream)
    production = await _hub(tmp_path, fake)
    async with _running(production) as http:
        _follow(production, _entry("acme.tool", http_upstream))
        _cut_off_at(monkeypatch, "_mount_on")
        consent = await _consent(http, "acme.tool")
        with pytest.raises(faults.Crash):
            await _install(http, "acme.tool", consent["token"])
    monkeypatch.undo()
    assert KEY not in (tmp_path / "config.yaml").read_text()

    restarted = await _restarted(tmp_path, fake)
    async with _running(restarted) as http:
        await _reconciled(restarted)
        assert _service(restarted).installed_store.get(KEY) is None
        assert not restarted.upstream_service.is_held(KEY)
        _follow(restarted, _entry("acme.tool", http_upstream))
        consent = await _consent(http, "acme.tool")
        installed = await _install(http, "acme.tool", consent["token"])
        assert installed.status_code == 200, installed.text
        assert restarted.upstream_service.is_up(KEY)


# --------------------------------------------- no release to a stale address


async def test_a_container_that_does_not_run_at_the_start_stays_held_until_it_runs(
    tmp_path: Path, http_upstream: HttpUpstream, monkeypatch: pytest.MonkeyPatch
) -> None:
    """#1172: with its container stopped, the recorded address may belong to
    another container by now. Nothing there is asked for tools; the add-on
    connects once a later try finds its container running. (A container that
    is gone is started again: test_addon_restored.py.)"""
    fake = _fake(http_upstream)
    production = await _hub(tmp_path, fake)
    async with _running(production) as http:
        await _installed_v1(production, http, http_upstream)
        assert production.upstream_service.is_up(KEY)
    fake.stopped.add(KEY)  # the container does not run at the next start

    monkeypatch.setattr(install_module, "RECONCILE_RETRY_SECONDS", 0.01)
    status_calls = 0
    original_status = fake.status

    async def counted(key: str) -> AddonStatus:
        nonlocal status_calls
        status_calls += 1
        return await original_status(key)

    monkeypatch.setattr(fake, "status", counted)
    restarted = await _restarted(tmp_path, fake)
    async with _running(restarted):
        async with asyncio.timeout(10):
            while status_calls < 1:
                await asyncio.sleep(0.01)
        await asyncio.sleep(0.2)  # the start has acted on the answer
        # The health monitor's pass: what answers at the old address (here
        # the test server, standing in for another container) is not asked.
        await restarted.upstream_service.probe_all()
        assert restarted.upstream_service.is_held(KEY)
        assert not restarted.upstream_service.is_up(KEY)
        fake.docker_start(KEY)  # it runs again
        await _reconciled(restarted)
        assert not restarted.upstream_service.is_held(KEY)
        assert restarted.upstream_service.is_up(KEY)


async def test_container_add_ons_stay_held_when_the_installed_list_cannot_be_read(
    tmp_path: Path, http_upstream: HttpUpstream
) -> None:
    """#1172: without the list nothing can check a container add-on; what
    answers at its recorded address is not asked for tools. A server that
    cannot be a container add-on is still connected."""
    fake = _fake(http_upstream)
    production = await _hub(tmp_path, fake)
    async with _running(production) as http:
        await _installed_v1(production, http, http_upstream)
        assert production.upstream_service.is_up(KEY)
        own = await http.post(
            "/api/gateway/upstreams",
            json={
                "upstream": {
                    "key": "own-server",
                    "kind": "http",
                    "display_name": "Own server",
                    "url": http_upstream.url,
                }
            },
        )
        assert own.status_code in (200, 201), own.text
    (tmp_path / "market_installed.json").write_bytes(b"{")

    restarted = await _restarted(tmp_path, fake)
    try:
        async with _running(restarted):
            await restarted.upstream_service.probe_all()
            assert restarted.upstream_service.is_held(KEY)
            assert not restarted.upstream_service.is_up(KEY)
            assert not restarted.upstream_service.is_held("own-server")
            assert restarted.upstream_service.is_up("own-server")
    finally:
        PROBLEMS.clear()


# ------------------------------------ one refused add-on holds back no other


@dataclass
class _RefusesOne(FakeSupervisor):
    """Answers every request about ``refused`` with an error (HTTP 400), as
    for a foreign container of the same name."""

    refused: str = "acme-tool"
    asked: int = 0

    async def status(self, key: str) -> AddonStatus:
        if key == self.refused:
            self.asked += 1
            raise SupervisorRequestError(f"a container named palaia-addon-{key} is not palaia's")
        return await super().status(key)


@pytest.mark.parametrize("open_change", [False, True], ids=["check", "open-change"])
async def test_an_add_on_the_supervisor_keeps_refusing_holds_back_no_other(
    tmp_path: Path, http_upstream: HttpUpstream, monkeypatch: pytest.MonkeyPatch, open_change: bool
) -> None:
    """#1195: every pass stopped at the refused add-on, so the healthy ones
    after it stayed held. Now each add-on is checked on its own, also when
    the refused one has an interrupted change to settle first."""
    fake = _fake(http_upstream)
    production = await _hub(tmp_path, fake)
    listing = _follow(production, _entry("acme.tool", http_upstream))
    listing["result"] = _listed(
        _entry("acme.tool", http_upstream), _entry("beta.tool", http_upstream, name="Beta Tool")
    )
    async with _running(production) as http:
        for entry_id in ("acme.tool", "beta.tool"):
            consent = await _consent(http, entry_id)
            assert (await _install(http, entry_id, consent["token"])).status_code == 200
        if open_change:
            store = _service(production).installed_store
            record = store.get(KEY)
            assert record is not None
            pending = PendingChange(
                action="update",
                image=record.image,
                spec=record.spec,
                approved=record.approved,
                installed_ref=record.installed_ref,
                plain_env=record.plain_env,
                secret_env=record.secret_env,
            )
            store.put(replace(record, pending=pending))

    monkeypatch.setattr(install_module, "RECONCILE_RETRY_SECONDS", 0.01)
    refusing = _RefusesOne(host=fake.host, running=fake.running, volumes=fake.volumes)
    restarted = await _restarted(tmp_path, refusing)
    async with _running(restarted):
        async with asyncio.timeout(10):
            while refusing.asked < 3 or restarted.upstream_service.is_held("beta-tool"):
                await asyncio.sleep(0.01)
        assert restarted.upstream_service.is_held(KEY)
        assert not restarted.upstream_service.is_held("beta-tool")
        assert restarted.upstream_service.is_up("beta-tool")
