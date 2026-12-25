"""Marketplace install, update and uninstall leave the last consistent state.

rc16 review, extra round: an install or update that fails or is cancelled at
any step — a full disk on any write, an unreadable stored secret, a cancel
between two steps — must leave what was published before it: no container
without a record, no record naming a version that does not run, no secret
of another add-on overwritten or deleted.

Steps mapped (and each one failed below):

- install: consent → plan → read the secrets it replaces → apply the
  container → wait until ready → write secrets → register the upstream →
  mount on profiles → write ``config.yaml`` → write the install record.
- update: checks → read stored secrets → check the running container is
  what a rollback would start → apply the new container → wait → point the
  upstream at it and write ``config.yaml`` → write the install record
  (commit) → delete dropped secrets.
"""

from __future__ import annotations

import asyncio
import errno
import sqlite3
from pathlib import Path
from typing import Any

import pytest
import yaml

from palaia_hub.config import load_config
from palaia_hub.market import install as install_module
from palaia_hub.market import installed_store as store_module
from palaia_hub.market.install import InstallRequest, UpdateRequest, _secret_name
from palaia_hub.modes import patch as patch_module
from palaia_hub.serve import ProductionApp, build_production_app
from palaia_hub.state import fs as state_fs
from palaia_hub.supervisor.policy import AddonSpec
from palaia_hub.supervisor.service import AddonStatus
from palaia_hub.upstream.models import UpstreamAuthConfig, UpstreamConfig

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
    _listed,
    _market_secrets,
    _running,
    _update,
)

pytestmark = [pytest.mark.anyio, pytest.mark.integration]

KEY = "acme-tool"
ENOSPC = OSError(errno.ENOSPC, "No space left on device")


def _fail_write(
    monkeypatch: pytest.MonkeyPatch, module: Any, *, at: int = 1, times: int = 1
) -> list[int]:
    """Make ``module``'s atomic file write fail with ENOSPC on its ``at``-th
    call (and the ``times - 1`` after it); returns the call counter.

    The install record is a SPEC-707 state file: its writes are counted at
    ``palaia_hub.state.fs.write_file``, for that file only. An install and an
    update write it twice: the pending change first (#994), then the commit.
    """
    calls = [0]
    if module is store_module:
        real_file = state_fs.write_file

        def write_file(target: Path, data: bytes, **kwargs: Any) -> None:
            if target.name == "market_installed.json":
                calls[0] += 1
                if at <= calls[0] < at + times:
                    raise ENOSPC
            real_file(target, data, **kwargs)

        monkeypatch.setattr(state_fs, "write_file", write_file)
        return calls
    # ``config.yaml``: every write of it goes through ``_write_config``.
    assert module is patch_module
    real = patch_module._write_config

    def write(path: Path, text: str) -> None:
        calls[0] += 1
        if at <= calls[0] < at + times:
            raise ENOSPC
        real(path, text)

    monkeypatch.setattr(patch_module, "_write_config", write)
    return calls


def _config_text(tmp_path: Path) -> str:
    return (tmp_path / "config.yaml").read_text(encoding="utf-8")


def _config_upstreams(tmp_path: Path) -> list[str]:
    """The upstream keys ``config.yaml`` lists, and every profile mounts."""
    data = yaml.safe_load(_config_text(tmp_path)) or {}
    gateway = data.get("gateway") or {}
    keys = [u["key"] for u in gateway.get("upstreams") or []]
    keys += [k for p in gateway.get("profiles") or [] for k in p.get("upstreams") or []]
    return keys


def _service(production: ProductionApp) -> install_module.InstallService:
    assert production.install_service is not None
    return production.install_service


# ------------------------------------------------- update: after the switch


async def _installed_v1(
    production: ProductionApp, http: Any, upstream: HttpUpstream
) -> dict[str, Any]:
    """Install v1 (no network right), then list a v2 with the network right
    on another path, so every piece of state differs between the two."""
    listing = _follow(production, _entry("acme.tool", upstream, permissions=[]))
    consent = await _consent(http, "acme.tool")
    assert (await _install(http, "acme.tool", consent["token"])).status_code == 200
    port = _entry("acme.tool", upstream)["container"]["port"]
    listing["result"] = _listed(
        _entry(
            "acme.tool",
            upstream,
            permissions=["network"],
            container={"port": port, "path": "/v2", "web_port": 6080},
        )
    )
    return listing


@pytest.mark.parametrize("step", ["config", "record"])
async def test_a_full_disk_after_the_switch_puts_back_container_upstream_and_record(
    tmp_path: Path,
    http_upstream: HttpUpstream,
    monkeypatch: pytest.MonkeyPatch,
    step: str,
) -> None:
    """Reported: ENOSPC after the new container ran left v2 running while
    the record named v1. Every write after the switch now goes back."""
    fake = _fake(http_upstream)
    production = await _hub(tmp_path, fake)
    async with _running(production) as http:
        await _installed_v1(production, http, http_upstream)
        v1 = fake.running[KEY]
        record = _service(production).installed_store.get(KEY)
        upstream = production.upstream_service.config(KEY)
        config_before = _config_text(tmp_path)

        fake.digest = DIGEST_2
        # The record's commit, after the switch (its first write is the
        # pending change, before it).
        _fail_write(
            monkeypatch,
            patch_module if step == "config" else store_module,
            at=1 if step == "config" else 2,
        )
        failed = await _update(http)

        assert failed.status_code == 500, failed.text
        assert "No space left on device" in failed.json()["detail"]
        assert "started the previous version again" in failed.json()["detail"]
        assert fake.running[KEY] == v1
        assert _service(production).installed_store.get(KEY) == record
        assert production.upstream_service.config(KEY) == upstream
        assert _config_text(tmp_path) == config_before


async def test_a_record_whose_folder_sync_fails_after_its_rename_stands(
    tmp_path: Path, http_upstream: HttpUpstream, monkeypatch: pytest.MonkeyPatch
) -> None:
    """SPEC-707: the rename is the record's commit. A failure after it (the
    folder sync) is logged, not reported as a failed update, so memory, the
    record and the running version never disagree."""
    fake = _fake(http_upstream)
    production = await _hub(tmp_path, fake)
    async with _running(production) as http:
        await _installed_v1(production, http, http_upstream)

        real = state_fs.fsync_dir
        calls = [0]

        def fsync_dir(path: Path) -> None:
            if (path / "market_installed.json").exists():
                calls[0] += 1
                if calls[0] == 2:  # the commit's
                    raise ENOSPC
            real(path)

        monkeypatch.setattr(state_fs, "fsync_dir", fsync_dir)
        fake.digest = DIGEST_2
        done = await _update(http)

        assert done.status_code == 200, done.text
        record = _service(production).installed_store.get(KEY)
        assert record is not None and record.pending is None
        assert fake.running[KEY].image == record.image


async def test_a_cancelled_update_puts_the_previous_version_back(
    tmp_path: Path, http_upstream: HttpUpstream, monkeypatch: pytest.MonkeyPatch
) -> None:
    """A cancel while the new version starts up stops nothing halfway: the
    previous version runs again and stays on record."""
    fake = _fake(http_upstream)
    production = await _hub(tmp_path, fake)
    async with _running(production) as http:
        await _installed_v1(production, http, http_upstream)
        v1 = fake.running[KEY]
        record = _service(production).installed_store.get(KEY)
        upstream = production.upstream_service.config(KEY)

        fake.digest = DIGEST_2
        waiting = asyncio.Event()
        real_status = fake._status

        def status(key: str) -> AddonStatus:
            spec = fake.running.get(key)
            if spec is not None and spec.image.endswith(DIGEST_2):
                waiting.set()
                return AddonStatus(key=key, state="created")
            return real_status(key)

        monkeypatch.setattr(fake, "_status", status)
        monkeypatch.setattr(install_module, "READY_POLL_SECONDS", 0.01)
        consent = await _consent(http, "acme.tool")
        task = asyncio.create_task(
            _service(production).update(KEY, UpdateRequest(consent_token=consent["token"]))
        )
        await asyncio.wait_for(waiting.wait(), 10)
        task.cancel()
        with pytest.raises(asyncio.CancelledError):
            await task

        assert fake.running[KEY] == v1
        assert _service(production).installed_store.get(KEY) == record
        assert production.upstream_service.config(KEY) == upstream


async def test_after_a_double_failure_a_restart_lands_on_the_recorded_version(
    tmp_path: Path, http_upstream: HttpUpstream, monkeypatch: pytest.MonkeyPatch
) -> None:
    """``config.yaml`` already names v2 when the record write fails, and the
    disk is still full when the rollback writes it back. The record is what
    the hub trusts at startup: the upstream points where v1 listens again,
    marked as v1's rights say."""
    fake = _fake(http_upstream)
    production = await _hub(tmp_path, fake)
    async with _running(production) as http:
        await _installed_v1(production, http, http_upstream)
        v1 = fake.running[KEY]
        upstream = production.upstream_service.config(KEY)
        assert upstream.untrusted_content is False

        fake.digest = DIGEST_2
        _fail_write(monkeypatch, store_module, at=2)  # the commit, after the switch
        _fail_write(monkeypatch, patch_module, at=2)  # the rollback's write
        failed = await _update(http)
        assert failed.status_code == 500, failed.text
        assert fake.running[KEY] == v1
        assert "/v2" in _config_text(tmp_path)  # the double failure, on disk
    monkeypatch.undo()

    restarted = await build_production_app(load_config(home=tmp_path), home=tmp_path)
    assert restarted.install_service is not None
    restarted.install_service.runtime = fake
    async with _running(restarted):
        # The hub reconnects its add-ons at startup, in the background.
        startup = restarted.install_service._reconcile_task
        assert startup is not None
        await asyncio.wait_for(startup, 30)
        again = restarted.upstream_service.config(KEY)
        assert again.url == upstream.url
        assert again.untrusted_content is False
        assert "/v2" not in _config_text(tmp_path)


# ---------------------------------------------- update: exact restorability


async def test_an_update_after_a_rotated_key_is_refused_before_anything_changes(
    tmp_path: Path, http_upstream: HttpUpstream
) -> None:
    """Reported: the key was changed in the secret store after the add-on
    started; a failed update then started the old image with the new key —
    another runtime than before. The update is refused up front instead."""
    fake = _fake(http_upstream)
    production = await _hub(tmp_path, fake)
    async with _running(production) as http:
        listing = _follow(production, _entry("acme.tool", http_upstream))
        consent = await _consent(http, "acme.tool")
        assert (await _install(http, "acme.tool", consent["token"])).status_code == 200
        v1 = fake.running[KEY]
        record = _service(production).installed_store.get(KEY)
        assert record is not None
        _service(production).secret_store.put(record.secret_env["API_KEY"], "sk-rotated")

        fake.digest = DIGEST_2
        fake.broken.add(f"{IMAGE}@{DIGEST_2}")
        listing["result"] = _listed(_entry("acme.tool", http_upstream))
        refused = await _update(http)

        assert refused.status_code == 409, refused.text
        assert "other settings" in refused.json()["detail"]
        assert len(fake.applied) == 1
        assert fake.running[KEY] == v1
        assert _service(production).installed_store.get(KEY) == record


async def test_an_update_of_a_hand_edited_record_is_refused(
    tmp_path: Path, http_upstream: HttpUpstream
) -> None:
    """The same for a plain setting: the record no longer says what runs."""
    import json

    fake = _fake(http_upstream)
    production = await _hub(tmp_path, fake)
    async with _running(production) as http:
        _follow(production, _entry("acme.tool", http_upstream))
        consent = await _consent(http, "acme.tool")
        assert (await _install(http, "acme.tool", consent["token"])).status_code == 200
        path = tmp_path / "market_installed.json"
        records = json.loads(path.read_text())
        records[KEY]["plain_env"] = {"REGION": "us"}
        path.write_text(json.dumps(records))

        fake.digest = DIGEST_2
        refused = await _update(http)
        assert refused.status_code == 409, refused.text
        assert len(fake.applied) == 1


async def test_an_update_whose_container_is_gone_starts_the_recorded_version_on_failure(
    tmp_path: Path, http_upstream: HttpUpstream
) -> None:
    """Nothing runs, so nothing can differ: the rollback starts the version
    on record, as approved."""
    fake = _fake(http_upstream)
    production = await _hub(tmp_path, fake)
    async with _running(production) as http:
        _follow(production, _entry("acme.tool", http_upstream))
        consent = await _consent(http, "acme.tool")
        assert (await _install(http, "acme.tool", consent["token"])).status_code == 200
        v1 = fake.running.pop(KEY)

        fake.digest = DIGEST_2
        fake.broken.add(f"{IMAGE}@{DIGEST_2}")
        failed = await _update(http)
        assert failed.status_code == 400, failed.text
        assert fake.running[KEY] == v1


# ------------------------------------------------------ install: every step


def _install_request(token: str) -> InstallRequest:
    return InstallRequest(
        consent_token=token, profiles=["default"], config={"region": "eu", "api_key": SECRET}
    )


async def _assert_nothing_installed(
    production: ProductionApp, fake: FakeSupervisor, config_before: list[str], tmp_path: Path
) -> None:
    assert fake.running == {}
    assert _service(production).installed_store.list() == []
    assert KEY not in production.upstream_service.configs
    assert all(KEY not in p.upstreams for p in production.dynamic_gateway.config.profiles)
    assert _market_secrets(production) == {}
    assert _config_upstreams(tmp_path) == config_before


@pytest.mark.parametrize("step", ["apply", "ready", "register"])
async def test_a_cancelled_install_leaves_no_container_behind(
    tmp_path: Path,
    http_upstream: HttpUpstream,
    monkeypatch: pytest.MonkeyPatch,
    step: str,
) -> None:
    """Reported: a cancel between the supervisor's apply and readiness left
    the container running with no install record. From apply on, a cancel
    removes exactly what this install started."""
    fake = _fake(http_upstream)
    production = await _hub(tmp_path, fake)
    async with _running(production) as http:
        _follow(production, _entry("acme.tool", http_upstream))
        config_before = _config_upstreams(tmp_path)
        reached = asyncio.Event()
        hold = asyncio.Event()

        if step == "apply":
            real_apply = fake.apply

            async def apply(key: str, spec: AddonSpec, **volume: Any) -> AddonStatus:
                status = await real_apply(key, spec, **volume)  # the supervisor made it
                reached.set()
                await hold.wait()  # ... and the answer never arrives
                return status

            monkeypatch.setattr(fake, "apply", apply)
        elif step == "ready":

            def status(key: str) -> AddonStatus:
                reached.set()
                return AddonStatus(key=key, state="created")

            monkeypatch.setattr(fake, "_status", status)
            monkeypatch.setattr(install_module, "READY_POLL_SECONDS", 0.01)
        else:
            real_register = production.upstream_service.register

            async def register(upstream: UpstreamConfig) -> Any:
                result = await real_register(upstream)
                reached.set()
                await hold.wait()
                return result

            monkeypatch.setattr(production.upstream_service, "register", register)

        consent = await _consent(http, "acme.tool")
        task = asyncio.create_task(
            _service(production).install("acme.tool", _install_request(consent["token"]))
        )
        await asyncio.wait_for(reached.wait(), 10)
        task.cancel()
        with pytest.raises(asyncio.CancelledError):
            await task
        await _assert_nothing_installed(production, fake, config_before, tmp_path)
        assert fake.removed == [KEY]


@pytest.mark.parametrize("step", ["secret", "config", "pending", "record"])
async def test_a_full_disk_at_any_install_write_leaves_nothing_behind(
    tmp_path: Path,
    http_upstream: HttpUpstream,
    monkeypatch: pytest.MonkeyPatch,
    step: str,
) -> None:
    fake = _fake(http_upstream)
    production = await _hub(tmp_path, fake)
    async with _running(production) as http:
        _follow(production, _entry("acme.tool", http_upstream))
        config_before = _config_upstreams(tmp_path)
        if step == "secret":
            store = _service(production).secret_store
            real_put = store.put
            calls = [0]

            def put(name: str, value: str) -> Any:
                calls[0] += 1
                if calls[0] == 1:
                    raise sqlite3.OperationalError("database or disk is full")
                return real_put(name, value)

            monkeypatch.setattr(store, "put", put)
        elif step == "config":
            _fail_write(monkeypatch, patch_module)
        else:
            # The pending change (#994), or the record's commit.
            _fail_write(monkeypatch, store_module, at=1 if step == "pending" else 2)

        consent = await _consent(http, "acme.tool")
        failed = await _install(http, "acme.tool", consent["token"])
        assert failed.status_code in (400, 500), failed.text
        assert SECRET not in failed.text
        await _assert_nothing_installed(production, fake, config_before, tmp_path)


async def test_an_install_over_an_existing_record_touches_nothing(
    tmp_path: Path, http_upstream: HttpUpstream
) -> None:
    """The upstream was removed elsewhere, but the add-on is still on record
    and runs: a second install must not replace (or, failing, remove) it."""
    fake = _fake(http_upstream)
    production = await _hub(tmp_path, fake)
    async with _running(production) as http:
        _follow(production, _entry("acme.tool", http_upstream))
        consent = await _consent(http, "acme.tool")
        assert (await _install(http, "acme.tool", consent["token"])).status_code == 200
        await production.upstream_service.unregister(KEY)
        v1 = fake.running[KEY]

        again = await _consent(http, "acme.tool")
        refused = await _install(http, "acme.tool", again["token"])
        assert refused.status_code == 400, refused.text
        assert "already installed" in refused.json()["detail"]
        assert len(fake.applied) == 1
        assert fake.running[KEY] == v1


# ------------------------------------------------ install: unreadable secret


def _plant_unreadable(production: ProductionApp, name: str) -> bytes:
    """A row the current key cannot decrypt, as a copied store leaves it."""
    store = _service(production).secret_store
    marker = b"not-a-fernet-token-marker"
    with store._lock, store._conn:
        store._conn.execute(
            "INSERT INTO secrets (name, ciphertext, created_at, updated_at) VALUES (?, ?, 0, 0)",
            (name, marker),
        )
    return marker


def _row(production: ProductionApp, name: str) -> bytes | None:
    store = _service(production).secret_store
    with store._lock:
        row = store._conn.execute(
            "SELECT ciphertext FROM secrets WHERE name = ?", (name,)
        ).fetchone()
    return None if row is None else bytes(row[0])


async def test_an_unreadable_secret_under_the_name_is_never_touched(
    tmp_path: Path, http_upstream: HttpUpstream
) -> None:
    """Reported: a value that could not be read counted as missing, so when
    the install failed later its rollback deleted it. #997: a name the store
    holds is never chosen at all; the install takes another one."""
    fake = _fake(http_upstream)
    production = await _hub(tmp_path, fake)
    async with _running(production) as http:
        _follow(production, _entry("acme.tool", http_upstream))
        name = _secret_name("acme.tool", "api_key")
        marker = _plant_unreadable(production, name)

        consent = await _consent(http, "acme.tool")
        done = await _install(http, "acme.tool", consent["token"])

        assert done.status_code == 200, done.text
        assert _row(production, name) == marker
        record = _service(production).installed_store.get(KEY)
        assert record is not None and name not in record.secret_env.values()


async def test_a_secret_store_read_error_stops_the_install_before_any_write(
    tmp_path: Path, http_upstream: HttpUpstream, monkeypatch: pytest.MonkeyPatch
) -> None:
    fake = _fake(http_upstream)
    production = await _hub(tmp_path, fake)
    async with _running(production) as http:
        _follow(production, _entry("acme.tool", http_upstream))
        store = _service(production).secret_store
        name = _secret_name("acme.tool", "api_key")
        store.put(name, "sk-older")

        def get(_name: str) -> str | None:
            raise sqlite3.OperationalError("disk I/O error")

        monkeypatch.setattr(store, "get", get)
        consent = await _consent(http, "acme.tool")
        refused = await _install(http, "acme.tool", consent["token"])
        monkeypatch.undo()

        assert refused.status_code == 400, refused.text
        assert store.get(name) == "sk-older"
        assert fake.applied == []


# ------------------------------------------------- rc15 secret names: owners


def _as_rc15_install(production: ProductionApp, tmp_path: Path, key: str) -> str:
    """Rewrite ``key``'s install as rc15 left it: its secret under the
    unhashed rc15 name, referenced by the record. Returns that name."""
    import json

    store = _service(production).secret_store
    path = tmp_path / "market_installed.json"
    records = json.loads(path.read_text())
    record = records[key]
    old_name = "market.acme_keyed.api_key"
    for env, name in list(record["secret_env"].items()):
        value = store.get(name)
        assert value is not None
        store.put(old_name, value)
        store.delete(name)
        record["secret_env"][env] = old_name
    record.pop("approved", None)
    path.write_text(json.dumps(records))
    return old_name


@pytest.mark.parametrize("owner", ["rc15-record", "server-auth"])
async def test_an_install_never_writes_or_deletes_a_secret_another_install_uses(
    tmp_path: Path,
    http_upstream: HttpUpstream,
    owner: str,
) -> None:
    """Reported: rc15 stored ``acme.keyed``'s key as ``market.acme_keyed.api_key``
    — the very name ``acme_keyed`` gets now — and rc16 keeps that reference.
    Installing ``acme_keyed`` overwrote the surviving install's key, and
    uninstalling it deleted it. A name another install or server references
    is owned by it."""
    fake = _fake(http_upstream)
    production = await _hub(tmp_path, fake)
    async with _running(production) as http:
        old = _entry("acme.keyed", http_upstream)
        new = _entry("acme_keyed", http_upstream)
        assert _secret_name("acme_keyed", "api_key") == "market.acme_keyed.api_key"
        await http.post("/api/market/manual", json=old)
        await http.post("/api/market/manual", json=new)
        store = _service(production).secret_store
        if owner == "rc15-record":
            consent = await _consent(http, "acme.keyed")
            assert (await _install(http, "acme.keyed", consent["token"])).status_code == 200
            taken = _as_rc15_install(production, tmp_path, "acme-keyed")
            # Its server was disconnected elsewhere (the two names would
            # claim one tool namespace); the install stays on record.
            await production.dynamic_gateway.remove_upstream("acme-keyed")
            await production.upstream_service.unregister("acme-keyed")
        else:
            taken = "market.acme_keyed.api_key"
            store.put(taken, SECRET)
            await production.upstream_service.register(
                UpstreamConfig(
                    key="by-hand",
                    kind="http",
                    display_name="By hand",
                    url=http_upstream.url,
                    auth=UpstreamAuthConfig(secret_name=taken),
                )
            )

        consent = await _consent(http, "acme_keyed")
        response = await http.post(
            "/api/market/entry/acme_keyed/install",
            json={
                "consent_token": consent["token"],
                "config": {"region": "eu", "api_key": "sk-the-other-one"},
            },
        )
        assert response.status_code == 200, response.text
        assert store.get(taken) == SECRET
        record = _service(production).installed_store.get("acme_keyed")
        assert record is not None
        assert record.secret_env["API_KEY"] != taken
        assert store.get(record.secret_env["API_KEY"]) == "sk-the-other-one"

        assert (await http.delete("/api/market/installed/acme_keyed")).status_code == 204
        assert store.get(taken) == SECRET
        assert record.secret_env["API_KEY"] not in {i.name for i in store.names()}

        if owner == "rc15-record":
            # The rc15 install still deletes its own key when it goes.
            assert (await http.delete("/api/market/installed/acme-keyed")).status_code == 204
            assert store.get(taken) is None
