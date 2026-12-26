"""Container add-ons run again after a restore on another server (#1293).

A backup holds the list of installed add-ons, not their containers or their
data. The restore tests go over a real backup and a real restore, on the whole
hub; only the supervisor is the fake of :mod:`.test_install_container`: a new
one has neither containers nor volumes, as a new server.

* The version the owner approved is started, not today's listing's, and what
  palaia cannot show to be approved is not started;
* it gets an empty volume or its own, never another add-on's data;
* it is never started without its network route;
* a failure is said on the add-on's card in the user's language, and tried
  again after a while.
"""

from __future__ import annotations

import asyncio
from collections.abc import Iterator
from dataclasses import dataclass, field, replace
from pathlib import Path
from typing import Any

import httpx
import pytest

from palaia_hub.market import install as install_module
from palaia_hub.market.supervisor_client import (
    IMAGE_PULL_FAILED,
    SupervisorBusy,
    SupervisorRequestError,
)
from palaia_hub.serve import ProductionApp
from palaia_hub.startup import PROBLEMS
from palaia_hub.supervisor.policy import AddonSpec
from palaia_hub.supervisor.service import AddonStatus

from .conftest import HttpUpstream
from .test_data_volume_identity import _back_up, _restore
from .test_install_container import DIGEST_2, FakeSupervisor, _entry, _fake, _hub, _running
from .test_install_crash_safe import _reconciled, _restart
from .test_install_route import Routes
from .test_kept_data_owner import KEY, _add, _image, _lists

pytestmark = [pytest.mark.anyio, pytest.mark.integration]


@pytest.fixture(autouse=True)
def _no_problems() -> Iterator[None]:
    PROBLEMS.clear()
    yield
    PROBLEMS.clear()


def _service(production: ProductionApp) -> install_module.InstallService:
    assert production.install_service is not None
    return production.install_service


async def _card(http: httpx.AsyncClient, language: str = "en") -> dict[str, Any]:
    response = await http.get("/api/market/installed", headers={"Accept-Language": language})
    (installed,) = response.json()
    return dict(installed)


async def _installed(home: Path, upstream: HttpUpstream, fake: FakeSupervisor) -> None:
    home.mkdir()
    async with _running(production := await _hub(home, fake)) as http:
        _lists(production, _entry("acme.tool", upstream))
        assert (await _add(http, "acme.tool")).status_code == 200


async def _restored(tmp_path: Path, upstream: HttpUpstream) -> tuple[Path, FakeSupervisor]:
    """The home of a new server with a backup restored into it, and the
    supervisor of the server the backup was made on."""
    old = _fake(upstream)
    home = tmp_path / "home"
    await _installed(home, upstream, old)
    elsewhere = tmp_path / "new-server"
    _restore(_back_up(home, tmp_path / "backups"), elsewhere)
    return elsewhere, old


def _quick(monkeypatch: pytest.MonkeyPatch, *, start_again: float) -> None:
    monkeypatch.setattr(install_module, "RECONCILE_RETRY_SECONDS", 0.01)
    monkeypatch.setattr(install_module, "START_RETRY_SECONDS", start_again)


async def _until_card(http: httpx.AsyncClient, said: str) -> dict[str, Any]:
    async with asyncio.timeout(10):
        while said not in (card := await _card(http))["status"]:
            await asyncio.sleep(0.01)
    return card


# ------------------------------------------------------------ it runs again


async def test_after_a_restore_on_an_empty_server_the_approved_version_runs_again(
    tmp_path: Path, http_upstream: HttpUpstream
) -> None:
    home, old = await _restored(tmp_path, http_upstream)
    new = _fake(http_upstream)
    new.digest = DIGEST_2  # what the image's name stands for by now
    newer = _entry(
        "acme.tool",
        http_upstream,
        **_image("ghcr.io/acme/addon-tool:2.0.0"),
        permissions=["network", "filesystem"],
    )
    production = await _restart(home, new)
    _lists(production, newer)
    async with _running(production) as http:
        await _reconciled(production)
        assert new.applied == [(KEY, old.running[KEY])]
        card = await _card(http)
        assert card["up"] is True, card
        assert card["tool_count"] == 4
        # It has a volume of its own, which it is known by from now on.
        record = _service(production).installed_store.get(KEY)
        assert record is not None and record.volume
        assert new.volume_labels[KEY] == (record.volume, "acme.tool")
        # The owner hears that its data did not come with the backup.
        (problem,) = PROBLEMS
        assert "If it had saved data of its own" in str(problem)
        assert (await http.delete(f"/api/market/installed/{KEY}")).status_code == 204


async def test_an_add_on_whose_container_was_deleted_runs_again_on_its_own_data(
    tmp_path: Path, http_upstream: HttpUpstream
) -> None:
    fake = _fake(http_upstream)
    home = tmp_path / "home"
    await _installed(home, http_upstream, fake)
    approved, labels = fake.running.pop(KEY), dict(fake.volume_labels)
    async with _running(production := await _restart(home, fake)) as http:
        _lists(production, _entry("acme.tool", http_upstream))
        await _reconciled(production)
        assert fake.running[KEY] == approved
        assert (await _card(http))["up"] is True
        assert fake.volume_labels == labels
        assert PROBLEMS == []


async def test_a_container_that_was_created_and_never_started_is_started(
    tmp_path: Path, http_upstream: HttpUpstream
) -> None:
    """The server went down between the two while the add-on was started again."""
    fake = _fake(http_upstream)
    home = tmp_path / "home"
    await _installed(home, http_upstream, fake)
    fake.created.add(KEY)
    async with _running(production := await _restart(home, fake)) as http:
        _lists(production, _entry("acme.tool", http_upstream))
        await _reconciled(production)
        assert (await _card(http))["up"] is True


async def test_an_add_on_the_owner_stopped_is_not_started(
    tmp_path: Path, http_upstream: HttpUpstream, monkeypatch: pytest.MonkeyPatch
) -> None:
    _quick(monkeypatch, start_again=0.01)
    fake = _fake(http_upstream)
    home = tmp_path / "home"
    await _installed(home, http_upstream, fake)
    fake.stopped.add(KEY)
    applied = len(fake.applied)
    async with _running(production := await _restart(home, fake)):
        await asyncio.sleep(0.3)
        assert len(fake.applied) == applied and KEY in fake.stopped
        assert production.upstream_service.is_held(KEY)


async def test_on_a_route_it_is_never_started_with_a_direct_way_out(
    tmp_path: Path, http_upstream: HttpUpstream
) -> None:
    home, old = await _restored(tmp_path, http_upstream)
    new = _fake(http_upstream)
    production = await _restart(home, new)
    _service(production).route_provider = Routes()
    async with _running(production) as http:
        _lists(production, _entry("acme.tool", http_upstream))
        await _reconciled(production)
        assert new.applied and all(spec.route is not None for _key, spec in new.applied)
        assert new.running[KEY].fingerprint() == old.running[KEY].fingerprint()
        assert (await new.status(KEY)).network is False
        assert (await _card(http))["up"] is True
        assert _service(production).applied_routes()[KEY] is not None


# ------------------------------------------------------- it cannot be started


@dataclass
class _Offline(FakeSupervisor):
    """A server that cannot download the image while ``offline``."""

    offline: bool = True
    tries: list[str] = field(default_factory=list)

    async def apply(
        self, key: str, spec: AddonSpec, *, volume: str | None = None, owner: str = ""
    ) -> AddonStatus:
        self.tries.append(spec.image)
        if self.offline:
            raise SupervisorRequestError(
                "pulling the image failed: no route to host", status=502, code=IMAGE_PULL_FAILED
            )
        return await super().apply(key, spec, volume=volume, owner=owner)


async def test_an_image_that_cannot_be_downloaded_is_said_and_tried_again_later(
    tmp_path: Path, http_upstream: HttpUpstream, monkeypatch: pytest.MonkeyPatch
) -> None:
    _quick(monkeypatch, start_again=1.0)
    home, _old = await _restored(tmp_path, http_upstream)
    new = _Offline(host=_fake(http_upstream).host)
    async with _running(production := await _restart(home, new)) as http:
        _lists(production, _entry("acme.tool", http_upstream))
        card = await _until_card(http, "could not download")
        assert card["up"] is False and "no route to host" in card["status"]
        assert "konnte 'Addon Tool' nicht herunterladen" in (await _card(http, "de"))["status"]
        # Many passes of the start check, not one more download.
        await asyncio.sleep(0.3)
        assert len(new.tries) == 1
        new.offline = False
        await _reconciled(production)
        assert len(new.tries) == 2
        assert (await _card(http))["up"] is True


async def test_without_a_supervisor_the_card_says_so_until_it_answers(
    tmp_path: Path, http_upstream: HttpUpstream, monkeypatch: pytest.MonkeyPatch
) -> None:
    _quick(monkeypatch, start_again=60.0)
    home, _old = await _restored(tmp_path, http_upstream)
    new = _fake(http_upstream)
    new.available = False
    async with _running(production := await _restart(home, new)) as http:
        _lists(production, _entry("acme.tool", http_upstream))
        await _until_card(http, "add-on supervisor does not answer")
        assert "Add-on-Supervisor" in (await _card(http, "de"))["status"]
        new.available = True
        await _reconciled(production)
        assert (await _card(http))["up"] is True


@pytest.mark.parametrize(
    ("change", "said"),
    [
        ("no approval", "did not save which version and rights"),
        ("setting gone", "one of its stored settings is missing or was changed"),
        ("setting changed", "one of its stored settings is missing or was changed"),
        ("other data", "is not the data it was installed with"),
        ("data of nobody", "cannot tell whether the data on this server"),
    ],
)
async def test_what_palaia_cannot_show_to_be_the_add_ons_own_is_not_started(
    tmp_path: Path,
    http_upstream: HttpUpstream,
    monkeypatch: pytest.MonkeyPatch,
    change: str,
    said: str,
) -> None:
    _quick(monkeypatch, start_again=0.01)
    home, _old = await _restored(tmp_path, http_upstream)
    new = _fake(http_upstream)
    production = await _restart(home, new)
    service = _service(production)
    record = service.installed_store.get(KEY)
    assert record is not None
    (secret,) = record.secret_env.values()
    if change == "no approval":
        service.installed_store.put(replace(record, approved=None, spec=None))
    elif change == "setting gone":
        service.secret_store.delete(secret)
    elif change == "setting changed":
        service.secret_store.put(secret, "another key")
    elif change == "other data":
        new.mount(KEY, "0" * 32, "acme-tool")
    else:
        # Both from before volumes had ids: nothing says whose it is.
        service.installed_store.put(replace(record, volume=None))
        new.volumes.add(KEY)
    volumes = dict(new.volume_labels)
    async with _running(production) as http:
        _lists(production, _entry("acme.tool", http_upstream))
        card = await _until_card(http, said)
        await asyncio.sleep(0.1)
        assert card["up"] is False
        assert new.applied == [] and new.volume_labels == volumes
        # What the message asks for works: removed with its data kept.
        assert (await http.delete(f"/api/market/installed/{KEY}")).status_code == 204


# ------------------------------------------------- other jobs at the same time


@dataclass
class _Slow(FakeSupervisor):
    """Holds the first apply until ``gate`` opens (a long download)."""

    asked: asyncio.Event = field(default_factory=asyncio.Event)
    gate: asyncio.Event = field(default_factory=asyncio.Event)

    async def apply(
        self, key: str, spec: AddonSpec, *, volume: str | None = None, owner: str = ""
    ) -> AddonStatus:
        self.asked.set()
        await self.gate.wait()
        return await super().apply(key, spec, volume=volume, owner=owner)


async def test_while_it_downloads_the_card_says_so_and_a_removal_is_refused_at_once(
    tmp_path: Path, http_upstream: HttpUpstream
) -> None:
    home, _old = await _restored(tmp_path, http_upstream)
    new = _Slow(host=_fake(http_upstream).host)
    async with _running(production := await _restart(home, new)) as http:
        _lists(production, _entry("acme.tool", http_upstream))
        await asyncio.wait_for(new.asked.wait(), 10)
        assert "is starting 'Addon Tool' again" in (await _card(http))["status"]
        # The network route's own start does not wait for the download.
        await asyncio.wait_for(_service(production).take_route_settings(), 5)
        async with asyncio.timeout(5):
            refused = await http.delete(
                f"/api/market/installed/{KEY}", headers={"Accept-Language": "de"}
            )
        assert refused.status_code == 409
        assert "startet 'Addon Tool' gerade neu" in refused.json()["detail"]
        new.gate.set()
        await _reconciled(production)
        assert (await http.delete(f"/api/market/installed/{KEY}")).status_code == 204
        assert KEY not in new.running
        assert (await http.get("/api/market/installed")).json() == []


async def test_a_route_changed_during_the_download_applies_right_after_it(
    tmp_path: Path, http_upstream: HttpUpstream
) -> None:
    """Saving the network route does not wait for the download, and the
    add-on, started with the route from before, does not stay on it."""
    home, _old = await _restored(tmp_path, http_upstream)
    new = _Slow(host=_fake(http_upstream).host)
    production = await _restart(home, new)
    service = _service(production)
    async with _running(production):
        _lists(production, _entry("acme.tool", http_upstream))
        await asyncio.wait_for(new.asked.wait(), 10)
        service.route_provider = Routes()
        await asyncio.wait_for(service.apply_routes(), 5)
        await asyncio.wait_for(service.apply_routes(), 5)
        new.gate.set()
        async with asyncio.timeout(10):
            while KEY not in new.running or new.running[KEY].route is None:
                await asyncio.sleep(0.01)
        # Once without the route, once with it: two changes, one turn.
        assert [spec.route is None for _key, spec in new.applied] == [True, False]
        async with asyncio.timeout(10):
            while not service.applied_routes().get(KEY):
                await asyncio.sleep(0.01)
        assert service.route_failures() == {}


# --------------------------------------------------------------- a slow start


@dataclass
class _NotReady(FakeSupervisor):
    """Starts add-ons that need longer than palaia waits for them."""

    ready: bool = False

    def _status(self, key: str) -> AddonStatus:
        status = super()._status(key)
        if self.ready or status.state != "running":
            return status
        return status.model_copy(update={"address": None, "health": "starting"})


@pytest.mark.parametrize("restarted", [False, True])
async def test_the_owner_hears_of_the_empty_data_also_after_a_slow_start(
    tmp_path: Path,
    http_upstream: HttpUpstream,
    monkeypatch: pytest.MonkeyPatch,
    restarted: bool,
) -> None:
    _quick(monkeypatch, start_again=0.01)
    monkeypatch.setattr(install_module, "READY_TIMEOUT_SECONDS", 0.0)
    home, _old = await _restored(tmp_path, http_upstream)
    new = _NotReady(host=_fake(http_upstream).host)
    async with _running(production := await _restart(home, new)) as http:
        _lists(production, _entry("acme.tool", http_upstream))
        await _until_card(http, "did not become ready")
        assert PROBLEMS == []
        if not restarted:
            new.ready = True
            await _reconciled(production)
            assert len(PROBLEMS) == 1
    if restarted:
        new.ready = True
        async with _running(production := await _restart(home, new)):
            await _reconciled(production)
            assert len(PROBLEMS) == 1
    assert "If it had saved data of its own" in str(PROBLEMS[0])
    PROBLEMS.clear()
    # Once is enough.
    async with _running(production := await _restart(home, new)):
        await _reconciled(production)
        assert PROBLEMS == []


@dataclass
class _Busy(FakeSupervisor):
    """Still downloads one add-on an earlier hub process asked for."""

    busy: set[str] = field(default_factory=set)

    async def status(self, key: str) -> AddonStatus:
        if key in self.busy:
            raise SupervisorBusy("the add-on supervisor did not answer in time.")
        return await super().status(key)


async def test_an_add_on_the_supervisor_is_busy_with_keeps_no_other_waiting(
    tmp_path: Path, http_upstream: HttpUpstream, monkeypatch: pytest.MonkeyPatch
) -> None:
    _quick(monkeypatch, start_again=0.01)
    fake = _Busy(host=_fake(http_upstream).host)
    home = tmp_path / "home"
    home.mkdir()
    async with _running(production := await _hub(home, fake)) as http:
        for entry_id in ("acme.other", "acme.tool"):
            _lists(production, _entry(entry_id, http_upstream))
            assert (await _add(http, entry_id)).status_code == 200
    other = next(key for key in fake.running if key != KEY)
    fake.busy.add(min(KEY, other))
    free = max(KEY, other)
    async with _running(production := await _restart(home, fake)) as http:
        async with asyncio.timeout(10):
            while production.upstream_service.is_held(free):
                await asyncio.sleep(0.01)
        cards = {
            card["upstream_key"]: card["status"]
            for card in (await http.get("/api/market/installed")).json()
        }
        assert "is still working on" in cards[min(KEY, other)]
        assert "supervisor" not in cards[free]
        fake.busy.clear()
        await _reconciled(production)
        assert not production.upstream_service.is_held(min(KEY, other))
