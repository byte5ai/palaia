"""What keeps add-ons on palaia's network route (SPEC-709, rc24 review B5,
M3, M4): only the install records and the supervisor's answers decide, never
the catalog; one add-on's error stops no other; a direct way out palaia took
is given back to the same container only; and an add-on palaia stopped
itself is known as such after a restart of the hub.
"""

from __future__ import annotations

from collections.abc import AsyncIterator
from contextlib import asynccontextmanager
from dataclasses import dataclass, replace
from pathlib import Path
from typing import Any

import httpx
import pytest

from palaia_hub.market.install import MarketInstallError
from palaia_hub.market.supervisor_client import SupervisorRequestError
from palaia_hub.netroute.service import NetworkRouteRuntime
from palaia_hub.serve import ProductionApp
from palaia_hub.supervisor.service import AddonStatus

from .conftest import HttpUpstream
from .test_install_container import SECRET, FakeSupervisor, _entry, _fake, _hub, _running
from .test_install_crash_safe import _restart
from .test_install_route import KEY, Routes, _install_listed, _service

pytestmark = [pytest.mark.anyio, pytest.mark.integration]

OTHER = "acme-other"


@pytest.fixture(autouse=True)
def _no_background(monkeypatch: pytest.MonkeyPatch) -> None:
    """Each test calls what the hub's background work calls, in its order."""

    async def start(self: NetworkRouteRuntime) -> None:
        return None

    monkeypatch.setattr(NetworkRouteRuntime, "start", start)


async def _catalog_down(*, force: bool = False) -> Any:
    raise OSError(28, "No space left on device")


@dataclass
class _Hub:
    production: ProductionApp
    fake: FakeSupervisor
    http: httpx.AsyncClient
    service: Any
    routes: Routes

    def record(self, key: str = KEY) -> Any:
        return self.service.installed_store.get(key)

    def change(self, key: str = KEY, **fields: Any) -> None:
        self.service.installed_store.put(replace(self.record(key), **fields))


@asynccontextmanager
async def _direct_hub(
    tmp_path: Path, upstream: HttpUpstream, fake: FakeSupervisor, *entries: str
) -> AsyncIterator[_Hub]:
    """A hub on the direct route with ``entries`` installed and running."""
    production = await _hub(tmp_path, fake)
    service = _service(production)
    async with _running(production) as http:
        for entry_id in entries:
            await _install_listed(
                http, production, _entry(entry_id, upstream), {"region": "eu", "api_key": SECRET}
            )
        routes = Routes(direct=True)
        service.route_provider = routes
        yield _Hub(production, fake, http, service, routes)


# --------------------------------------------------------------- B5: catalog


async def test_a_catalog_error_leaves_no_add_on_on_its_direct_way_out(
    tmp_path: Path, http_upstream: HttpUpstream
) -> None:
    fake = _fake(http_upstream)
    async with _direct_hub(tmp_path, http_upstream, fake, "acme.tool", "acme.other") as hub:
        hub.service.market_service.curated_client.fetch = _catalog_down
        hub.routes.direct = False
        await hub.service.apply_routes()
        for key in (KEY, OTHER):
            assert fake.running[key].route is not None
            assert fake._status(key).network is False
        assert hub.service.route_failures() == {}


async def test_the_minute_check_needs_no_catalog_and_sees_the_real_network(
    tmp_path: Path, http_upstream: HttpUpstream
) -> None:
    """An add-on already confirmed on its route that has a direct way out
    again, because somebody connected its container with Docker."""
    fake = _fake(http_upstream)
    async with _direct_hub(tmp_path, http_upstream, fake, "acme.tool") as hub:
        hub.routes.direct = False
        await hub.service.apply_routes()
        assert KEY in hub.service.applied_routes()
        hub.service.market_service.curated_client.fetch = _catalog_down
        fake.by_hand.add(KEY)
        await hub.service.recheck_routes()
        assert fake._status(KEY).network is False
        assert fake._status(KEY).state == "running"


async def test_the_minute_check_covers_add_ons_from_before_rc16(
    tmp_path: Path, http_upstream: HttpUpstream
) -> None:
    fake = _fake(http_upstream)
    async with _direct_hub(tmp_path, http_upstream, fake, "acme.tool") as hub:
        hub.change(approved=None, spec=None)
        hub.routes.direct = False
        await hub.service.apply_routes()
        fake.by_hand.add(KEY)
        await hub.service.recheck_routes()
        assert fake._status(KEY).network is False


class _OneFails(FakeSupervisor):
    """The supervisor has a problem with one add-on's container."""

    async def status(self, key: str) -> AddonStatus:
        if key == OTHER:
            raise SupervisorRequestError("the container cannot be read", status=502)
        return await super().status(key)


async def test_one_add_on_s_error_keeps_no_other_from_its_route(
    tmp_path: Path, http_upstream: HttpUpstream
) -> None:
    fake = _fake(http_upstream)
    # Looked at first: the list is in the order of the keys.
    assert OTHER < KEY
    async with _direct_hub(tmp_path, http_upstream, fake, "acme.other", "acme.tool") as hub:
        failing = _OneFails(host=fake.host, running=fake.running, container_ids=fake.container_ids)
        hub.service.runtime = failing
        hub.routes.direct = False
        await hub.service.recheck_routes()
        assert failing.running[KEY].route is not None
        assert "cannot be read" in hub.service.route_failures()[OTHER]
        assert KEY not in hub.service.route_failures()


async def test_a_failed_lookup_is_never_written_down_as_the_add_on_s_way(
    tmp_path: Path, http_upstream: HttpUpstream
) -> None:
    """A record from before SPEC-709 while the catalog cannot be read: the
    next start asks again, and nothing about the other add-ons waits."""
    fake = _fake(http_upstream)
    async with _direct_hub(tmp_path, http_upstream, fake, "acme.tool") as hub:
        hub.change(network_route=None)
        working = hub.service.market_service.curated_client.fetch
        hub.service.market_service.curated_client.fetch = _catalog_down
        assert await hub.service.take_route_settings() == []
        assert hub.record().network_route is None
        hub.service.market_service.curated_client.fetch = working
        await hub.service.take_route_settings()
        assert hub.record().network_route == "env"


async def test_palaia_s_browser_takes_the_route_its_way_without_the_catalog(
    tmp_path: Path, http_upstream: HttpUpstream
) -> None:
    fake = _fake(http_upstream)
    async with _direct_hub(tmp_path, http_upstream, fake, "palaia.browser") as hub:
        hub.change("palaia-browser", network_route=None)
        hub.service.market_service.curated_client.fetch = _catalog_down
        hub.routes.direct = False
        await hub.service.apply_routes()
        route = fake.running["palaia-browser"].route
        assert route is not None and route.env["ROUTE"] == "proxy"


# ---------------------------------------------- M3: the way out, given back


@pytest.mark.parametrize("running", [True, False])
async def test_an_add_on_from_before_rc16_gets_its_way_out_back_on_direct(
    tmp_path: Path, http_upstream: HttpUpstream, running: bool
) -> None:
    fake = _fake(http_upstream)
    async with _direct_hub(tmp_path, http_upstream, fake, "acme.tool") as hub:
        hub.change(approved=None, spec=None)
        if not running:
            fake.stopped.add(KEY)
        hub.routes.direct = False
        await hub.service.apply_routes()
        assert fake._status(KEY).network is False
        applied = len(fake.applied)
        hub.routes.direct = True
        await hub.service.apply_routes()
        assert fake._status(KEY).network is True
        # The same container, and a stopped one stays stopped.
        assert len(fake.applied) == applied
        assert (KEY in fake.stopped) is not running
        assert hub.record().cut_off_container is None


async def test_the_way_out_comes_back_after_a_restart_of_the_hub(
    tmp_path: Path, http_upstream: HttpUpstream
) -> None:
    fake = _fake(http_upstream)
    async with _direct_hub(tmp_path, http_upstream, fake, "acme.tool") as hub:
        hub.change(approved=None, spec=None)
        hub.routes.direct = False
        await hub.service.apply_routes()
        assert fake._status(KEY).network is False
    restarted = await _restart(tmp_path, fake)
    async with _running(restarted):
        _service(restarted).route_provider = Routes(direct=True)
        await _service(restarted).apply_routes()
        assert fake._status(KEY).network is True


async def test_another_container_does_not_inherit_the_way_out(
    tmp_path: Path, http_upstream: HttpUpstream
) -> None:
    """Somebody recreated the container without internet meanwhile."""
    fake = _fake(http_upstream)
    async with _direct_hub(tmp_path, http_upstream, fake, "acme.tool") as hub:
        hub.change(approved=None, spec=None)
        hub.routes.direct = False
        await hub.service.apply_routes()
        fake.container_ids[KEY] += 1
        hub.routes.direct = True
        await hub.service.apply_routes()
        assert fake._status(KEY).network is False


async def test_a_container_palaia_never_cut_off_gets_no_way_out(
    tmp_path: Path, http_upstream: HttpUpstream
) -> None:
    fake = _fake(http_upstream)
    async with _direct_hub(tmp_path, http_upstream, fake, "acme.tool") as hub:
        hub.change(approved=None, spec=None)
        fake.without_egress.add(KEY)  # docker network disconnect
        hub.routes.direct = False
        await hub.service.apply_routes()
        hub.routes.direct = True
        await hub.service.apply_routes()
        await hub.service.recheck_routes()
        assert fake._status(KEY).network is False


# ----------------------------------------------- M4: stopped by palaia itself


async def _stopped_by_the_route(hub: _Hub) -> dict[str, str]:
    """The add-on loses a stored setting, and the route changes: palaia
    stops it. Returns the setting's name and value."""
    lost = {}
    for name in hub.record().secret_env.values():
        lost[name] = hub.service.secret_store.get(name)
        hub.service.secret_store.delete(name)
    hub.routes.direct = False
    with pytest.raises(MarketInstallError):
        await hub.service.apply_routes()
    assert KEY in hub.fake.stopped
    return lost


async def test_an_add_on_palaia_stopped_is_started_after_a_restart_of_the_hub(
    tmp_path: Path, http_upstream: HttpUpstream
) -> None:
    fake = _fake(http_upstream)
    async with _direct_hub(tmp_path, http_upstream, fake, "acme.tool") as hub:
        lost = await _stopped_by_the_route(hub)
    restarted = await _restart(tmp_path, fake)
    service = _service(restarted)
    async with _running(restarted):
        for name, value in lost.items():
            service.secret_store.put(name, value)
        service.route_provider = Routes()
        await service.apply_routes()
        assert fake._status(KEY).state == "running"
        assert fake.running[KEY].route is not None
        assert service.installed_store.get(KEY).route_stopped is None

        # Stopped on purpose from now on, it stays stopped.
        await fake.stop(KEY)
        await service.recheck_routes()
        await service.apply_routes()
        assert KEY in fake.stopped


async def test_an_add_on_stopped_on_purpose_after_palaia_s_stop_stays_stopped(
    tmp_path: Path, http_upstream: HttpUpstream
) -> None:
    """The owner starts the add-on palaia stopped and stops it again: that
    stop is theirs, also while palaia's own mark is still on record."""
    fake = _fake(http_upstream)
    async with _direct_hub(tmp_path, http_upstream, fake, "acme.tool") as hub:
        lost = await _stopped_by_the_route(hub)
        fake.docker_start(KEY)
        await fake.stop(KEY)
        for name, value in lost.items():
            hub.service.secret_store.put(name, value)
        await hub.service.apply_routes()
        assert KEY in fake.stopped


async def test_back_on_direct_an_add_on_palaia_cannot_rebuild_runs_as_before(
    tmp_path: Path, http_upstream: HttpUpstream
) -> None:
    """Its setting is still missing, but on direct its own container needs
    no rebuilding: it has its way out again and runs."""
    fake = _fake(http_upstream)
    async with _direct_hub(tmp_path, http_upstream, fake, "acme.tool") as hub:
        await _stopped_by_the_route(hub)
        applied = len(fake.applied)
        hub.routes.direct = True
        await hub.service.apply_routes()
        status = fake._status(KEY)
        assert (status.state, status.network) == ("running", True)
        assert len(fake.applied) == applied
        assert hub.service.route_failures() == {}


async def test_an_older_supervisor_still_starts_what_palaia_stopped(
    tmp_path: Path, http_upstream: HttpUpstream
) -> None:
    """It cannot name containers: known until the hub restarts, as before."""
    fake = _fake(http_upstream)
    fake.names_containers = False
    async with _direct_hub(tmp_path, http_upstream, fake, "acme.tool") as hub:
        lost = await _stopped_by_the_route(hub)
        for name, value in lost.items():
            hub.service.secret_store.put(name, value)
        await hub.service.apply_routes()
        assert fake._status(KEY).state == "running"
        assert fake.running[KEY].route is not None
