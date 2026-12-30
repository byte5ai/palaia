"""Marketplace install, update and settings change under the SPEC-707
harness (#994, #1047, #844).

Every disk step of an install, an update and a settings change — the install record (its
pending change and its commit), the add-on's secrets, ``config.yaml`` — and
every request to the add-on supervisor fails once with an error, a process
end or a power cut; then the hub starts again, as ``palaia serve`` does
(:func:`~palaia_hub.state.startup.recover_home`, then the start-up's own
reconcile, which undoes an interrupted install and completes or undoes an
interrupted update). What the restarted hub has must be the state before or
after, with no part of one mixed into the other: no container without its
record, no record of a version that does not run, no secret or server of an
install that did not happen.

The supervisor here is a fake whose containers outlive the hub process, as
real ones do; a power cut leaves them running.
"""

from __future__ import annotations

import asyncio
import contextlib
import errno
import functools
import gc
import sys
from collections.abc import Callable, Coroutine, Iterator
from dataclasses import dataclass
from pathlib import Path
from typing import Any
from urllib.parse import urlsplit

import pytest

from palaia_hub.config import load_config
from palaia_hub.market import install as install_module
from palaia_hub.serve import ProductionApp, build_production_app
from palaia_hub.state import faults
from palaia_hub.state.harness import Scenario, run_matrix
from palaia_hub.state.startup import recover_home
from palaia_hub.supervisor.policy import AddonSpec
from palaia_hub.supervisor.service import AddonStatus
from palaia_hub.vault import VaultRegistry

from .conftest import HttpUpstream
from .test_install_container import (
    DIGEST_1,
    DIGEST_2,
    SECRET,
    FakeSupervisor,
    _consent,
    _entry,
    _follow,
    _install,
    _market_secrets,
    _running,
)
from .test_install_transactions import _config_upstreams

pytestmark = pytest.mark.integration

KEY = "acme-tool"
NEW_SECRET = "sk-rotated-in-the-matrix-5108"


@dataclass
class _Supervisor(FakeSupervisor):
    """The fake supervisor, with each request that changes a container a
    step the harness can fail or cut off. An apply has the real one's steps
    (#1047): the old container is removed, the new one created (labelled
    with its spec from then on), then started."""

    async def apply(
        self, key: str, spec: AddonSpec, *, volume: str | None = None, owner: str = ""
    ) -> AddonStatus:
        faults.point("supervisor-apply")
        current = self.running.get(key)
        if current is None or current.fingerprint() != spec.fingerprint():
            if current is not None:
                faults.point("supervisor-remove-old")
                self.running.pop(key)
                self.created.discard(key)
            faults.point("supervisor-create")
            self.running[key] = spec
            self.created.add(key)
            self.mount(key, volume, owner)
        faults.point("supervisor-start")
        return await super().apply(key, spec, volume=volume, owner=owner)

    async def remove(self, key: str, *, keep_data: bool = False, volume: str | None = None) -> None:
        faults.point("supervisor-remove")
        await super().remove(key, keep_data=keep_data, volume=volume)


@contextlib.contextmanager
def _unwatched() -> Iterator[None]:
    """Steps outside the change under test (the hub's own start) are not
    counted or failed."""
    previous = faults._injector
    faults._injector = None
    try:
        yield
    finally:
        faults._injector = previous


def _end_process() -> None:
    """Free what a hub process gives back when it ends.

    FastAPI and FastMCP remember the functions they inspected in caches of
    the whole process, and through them the hub those belong to. A matrix
    starts hundreds of hubs in one process: kept, they filled the CI
    runner's memory until it was shut down."""
    for name, module in list(sys.modules.items()):
        if name.partition(".")[0] in {"fastapi", "fastmcp"}:
            for value in list(vars(module).values()):
                if isinstance(value, functools._lru_cache_wrapper):
                    value.cache_clear()
    gc.collect()


def _run(coroutine: Coroutine[Any, Any, Any]) -> Any:
    """Run one hub process; a failure inside a task group comes out as itself."""
    try:
        return asyncio.run(coroutine)
    except BaseExceptionGroup as group:
        leaf: BaseException = group
        while isinstance(leaf, BaseExceptionGroup):
            leaf = leaf.exceptions[0]
        raise leaf from None
    finally:
        _end_process()


class _Hubs:
    """One fake supervisor per run's home, outliving each hub process."""

    def __init__(self, upstream: HttpUpstream) -> None:
        self.upstream = upstream
        self.fakes: dict[Path, _Supervisor] = {}
        self.v1 = _entry("acme.tool", upstream, permissions=[])
        port = self.v1["container"]["port"]
        self.v2 = _entry(
            "acme.tool",
            upstream,
            permissions=["network"],
            container={"port": port, "path": "/v2", "web_port": 6080},
        )

    async def build(self, home: Path, listing: dict[str, Any]) -> ProductionApp:
        production = await build_production_app(load_config(home=home), home=home)
        assert production.install_service is not None
        production.install_service.runtime = self.fakes[home]
        _follow(production, listing)
        return production

    def setup(self, *, installed: bool) -> Callable[[Path], None]:
        def setup(home: Path) -> None:
            self.fakes[home] = _Supervisor(host=str(urlsplit(self.upstream.url).hostname))

            async def go() -> None:
                registry = VaultRegistry(home)
                await registry.create("work", home / "vaults" / "work", purpose="Work vault.")
                production = await self.build(home, self.v1)
                async with _running(production) as http:
                    await _started(production)
                    if installed:
                        consent = await _consent(http, "acme.tool")
                        response = await _install(http, "acme.tool", consent["token"])
                        assert response.status_code == 200, response.text

            _run(go())
            if installed:
                # The listing now offers v2, from a new digest.
                self.fakes[home].digest = DIGEST_2

        return setup

    def operation(self, *, update: bool) -> Callable[[Path], None]:
        def operation(home: Path) -> None:
            async def go() -> None:
                async with contextlib.AsyncExitStack() as stack:
                    with _unwatched():
                        production = await self.build(home, self.v2 if update else self.v1)
                        http = await stack.enter_async_context(_running(production))
                        await _started(production)
                        consent = await _consent(http, "acme.tool")
                    if update:
                        response = await http.post(
                            f"/api/market/installed/{KEY}/update",
                            json={"consent_token": consent["token"]},
                        )
                    else:
                        response = await _install(http, "acme.tool", consent["token"])
                    if response.status_code != 200:
                        # The hub reported the failure: for the harness, an error.
                        raise OSError(errno.ENOSPC, response.text)

            _run(go())

        return operation

    def change_settings(self, home: Path) -> None:
        """New values for both settings of the installed v1 (#844)."""

        async def go() -> None:
            async with contextlib.AsyncExitStack() as stack:
                with _unwatched():
                    production = await self.build(home, self.v1)
                    http = await stack.enter_async_context(_running(production))
                    await _started(production)
                response = await http.post(
                    f"/api/market/installed/{KEY}/settings",
                    json={"config": {"region": "us", "api_key": NEW_SECRET}},
                )
                if response.status_code != 200:
                    raise OSError(errno.ENOSPC, response.text)

        _run(go())

    def observe(self, *, update: bool) -> Callable[[Path], tuple[Any, ...]]:
        def observe(home: Path) -> tuple[Any, ...]:
            async def go() -> tuple[Any, ...]:
                recover_home(home)
                fake = self.fakes[home]
                production = await self.build(home, self.v2 if update else self.v1)
                async with _running(production):
                    await _started(production)
                    service = production.install_service
                    assert service is not None
                    record = service.installed_store.get(KEY)
                    kept = (
                        None
                        if record is None
                        else (record.image, record.spec, record.pending is not None)
                    )
                    running = fake.running.get(KEY)
                    assert production.upstream_service is not None
                    configs = production.upstream_service.configs
                    upstream = configs[KEY] if KEY in configs else None
                    return (
                        kept,
                        None
                        if running is None
                        else (running.image, running.fingerprint(), KEY in fake.created),
                        tuple(sorted(_market_secrets(production).items())),
                        None if upstream is None else (upstream.url, upstream.enabled),
                        KEY in _config_upstreams(home),
                    )

            state: tuple[Any, ...] = _run(go())
            return state

        return observe


@pytest.fixture(autouse=True)
def _no_wait_for_an_answer(monkeypatch: pytest.MonkeyPatch) -> None:
    """Nothing answers at v2's path: each update of the matrix would wait."""
    monkeypatch.setattr(install_module, "CONNECT_WAIT_SECONDS", 0.0)


async def _started(production: ProductionApp) -> None:
    """The start-up's reconcile has finished (it undoes or completes an
    interrupted change)."""
    assert production.install_service is not None
    task = production.install_service._reconcile_task
    if task is not None:
        await asyncio.wait_for(task, 30)


def _steps(matrix: Any) -> set[str]:
    return {step.name for step in matrix.steps}


def test_an_install_is_all_or_nothing_at_every_step(
    tmp_path: Path, http_upstream: HttpUpstream
) -> None:
    hubs = _Hubs(http_upstream)
    matrix = run_matrix(
        tmp_path / "runs",
        Scenario(
            setup=hubs.setup(installed=False),
            operation=hubs.operation(update=False),
            observe=hubs.observe(update=False),
        ),
    )
    assert matrix.before == (None, None, (), None, False)
    record, running, secrets, upstream, mounted = matrix.after
    assert record is not None and record[0].endswith(DIGEST_1) and record[2] is False
    assert running == (record[0], record[1], False)
    assert SECRET in dict(secrets).values()
    assert upstream is not None and upstream[1] is True and mounted
    assert {"supervisor-apply", "supervisor-create", "supervisor-start"} <= _steps(matrix)
    assert {"db-write", "publish", "commit"} <= _steps(matrix)


def test_an_update_is_all_or_nothing_at_every_step(
    tmp_path: Path, http_upstream: HttpUpstream
) -> None:
    hubs = _Hubs(http_upstream)
    matrix = run_matrix(
        tmp_path / "runs",
        Scenario(
            setup=hubs.setup(installed=True),
            operation=hubs.operation(update=True),
            observe=hubs.observe(update=True),
        ),
    )
    old, new = matrix.before, matrix.after
    assert old[0] is not None and old[0][0].endswith(DIGEST_1)
    assert new[0] is not None and new[0][0].endswith(DIGEST_2) and new[0][2] is False
    # The container that runs is the recorded one, before and after, and
    # it runs: one only created is never taken for a finished update (#1047).
    for state in (old, new):
        assert state[1] == (state[0][0], state[0][1], False)
    assert old[3] != new[3] and new[3] is not None and "/v2" in new[3][0]
    # The steps between the old container's removal and the new one's start
    # are cut off too (#1047).
    assert {"supervisor-remove-old", "supervisor-create", "supervisor-start"} <= _steps(matrix)
    assert {"supervisor-apply", "publish", "commit"} <= _steps(matrix)


def test_a_settings_change_is_all_or_nothing_at_every_step(
    tmp_path: Path, http_upstream: HttpUpstream
) -> None:
    """#844: the add-on runs with its old settings and their key, or with
    the new ones and the new key, never a mix; the old key goes only with
    the commit."""
    hubs = _Hubs(http_upstream)
    matrix = run_matrix(
        tmp_path / "runs",
        Scenario(
            setup=hubs.setup(installed=True),
            operation=hubs.change_settings,
            observe=hubs.observe(update=False),
        ),
    )
    old, new = matrix.before, matrix.after
    assert old[0] is not None and new[0] is not None and new[0][2] is False
    assert old[0][0] == new[0][0]  # the same version
    assert old[0][1] != new[0][1]  # with other settings
    # The container that runs is the recorded one, and it runs (#1047).
    for state in (old, new):
        assert state[1] == (state[0][0], state[0][1], False)
        assert state[3] is not None and state[3][1] is True and state[4]
    assert list(dict(old[2]).values()) == [SECRET]
    assert list(dict(new[2]).values()) == [NEW_SECRET]
    assert {"supervisor-apply", "db-write", "publish", "commit"} <= _steps(matrix)
