"""Changing an installed add-on's settings without a reinstall (#844).

A container add-on starts again with the new environment and keeps its
data volume; a remote add-on's server gets the new headers and key. Values
are checked like an install's, a secret left empty keeps its value, and a
failure or a process end puts the previous settings back or completes the
change at the next start (SPEC-707, the pending pattern of #994).
"""

from __future__ import annotations

from dataclasses import dataclass, replace
from pathlib import Path
from typing import Any

import httpx
import pytest
import yaml

from palaia_hub.market import install as install_module
from palaia_hub.serve import ProductionApp
from palaia_hub.state import faults
from palaia_hub.supervisor.policy import AddonSpec
from palaia_hub.supervisor.service import AddonStatus

from .conftest import HttpUpstream
from .test_install_container import (
    SECRET,
    FakeSupervisor,
    _consent,
    _entry,
    _fake,
    _follow,
    _hub,
    _install,
    _market_secrets,
    _running,
)
from .test_install_crash_safe import _reconciled, _restart

pytestmark = [pytest.mark.anyio, pytest.mark.integration]

KEY = "acme-tool"
NEW_SECRET = "sk-rotated-secret-7720"


async def _installed(
    production: ProductionApp, http: httpx.AsyncClient, upstream: HttpUpstream
) -> None:
    _follow(production, _entry("acme.tool", upstream))
    consent = await _consent(http, "acme.tool")
    response = await _install(http, "acme.tool", consent["token"])
    assert response.status_code == 200, response.text


async def _change(http: httpx.AsyncClient, body: dict[str, Any], key: str = KEY) -> httpx.Response:
    return await http.post(f"/api/market/installed/{key}/settings", json=body)


def _record(production: ProductionApp, key: str = KEY) -> install_module.InstalledAddonRecord:
    assert production.install_service is not None
    record = production.install_service.installed_store.get(key)
    assert record is not None
    return record


async def test_new_settings_restart_the_add_on_with_them_and_keep_its_data(
    tmp_path: Path, http_upstream: HttpUpstream
) -> None:
    fake = _fake(http_upstream)
    production = await _hub(tmp_path, fake)
    async with _running(production) as http:
        await _installed(production, http, http_upstream)
        old_name = _record(production).secret_env["API_KEY"]

        changed = await _change(http, {"config": {"region": "us", "api_key": NEW_SECRET}})

        assert changed.status_code == 200, changed.text
        _key, spec = fake.applied[-1]
        assert spec.env == {"REGION": "us", "API_KEY": NEW_SECRET}
        assert spec.image == fake.applied[0][1].image  # the same version
        # The container was replaced, never removed: its volume and /data stay.
        assert fake.removed == [] and KEY in fake.volumes
        record = _record(production)
        assert record.pending is None and record.spec == spec.fingerprint()
        new_name = record.secret_env["API_KEY"]
        # The new key went under a new name; the old one is gone.
        assert new_name != old_name
        assert _market_secrets(production) == {new_name: NEW_SECRET}
        body = changed.json()
        assert body["config"] == {"region": "us"}
        assert body["secrets_set"] == ["api_key"]
        assert set(body["config_schema"]["properties"]) == {"region", "api_key"}
        assert body["up"] is True
        listed = await http.get("/api/market/installed")
        assert NEW_SECRET not in listed.text and SECRET not in changed.text


async def test_a_secret_left_empty_keeps_its_value_and_clear_removes_it(
    tmp_path: Path, http_upstream: HttpUpstream
) -> None:
    fake = _fake(http_upstream)
    production = await _hub(tmp_path, fake)
    async with _running(production) as http:
        await _installed(production, http, http_upstream)
        name = _record(production).secret_env["API_KEY"]

        kept = await _change(http, {"config": {"region": "de", "api_key": ""}})
        assert kept.status_code == 200, kept.text
        assert fake.applied[-1][1].env == {"REGION": "de", "API_KEY": SECRET}
        assert _record(production).secret_env == {"API_KEY": name}

        cleared = await _change(http, {"config": {"region": ""}, "clear": ["api_key"]})
        assert cleared.status_code == 200, cleared.text
        assert fake.applied[-1][1].env == {}
        assert _market_secrets(production) == {}
        assert cleared.json()["secrets_set"] == [] and cleared.json()["config"] == {}

        applied = len(fake.applied)
        same = await _change(http, {"config": {"region": ""}})
        assert same.status_code == 200
        assert len(fake.applied) == applied  # nothing changed: no restart


@pytest.mark.parametrize(
    "body",
    [
        {"config": {"proxy": "http://evil.test"}},
        {"clear": ["proxy"]},
        {"config": {"api_key": NEW_SECRET}, "clear": ["api_key"]},
    ],
    ids=["undeclared", "undeclared-clear", "set-and-clear"],
)
async def test_settings_are_checked_like_an_install_before_anything_changes(
    tmp_path: Path, http_upstream: HttpUpstream, body: dict[str, Any]
) -> None:
    fake = _fake(http_upstream)
    production = await _hub(tmp_path, fake)
    async with _running(production) as http:
        await _installed(production, http, http_upstream)
        before = (_record(production), _market_secrets(production), len(fake.applied))

        refused = await _change(http, body)

        assert refused.status_code == 400, refused.text
        assert NEW_SECRET not in refused.text
        assert (_record(production), _market_secrets(production), len(fake.applied)) == before


@dataclass
class _Picky(FakeSupervisor):
    """A container that stops right away with one setting: a bad value."""

    def _status(self, key: str) -> AddonStatus:
        spec = self.running.get(key)
        if spec is not None and spec.env.get("REGION") == "broken":
            return AddonStatus(key=key, state="exited", exit_code=1)
        return super()._status(key)


async def test_a_container_that_does_not_start_with_them_gets_the_previous_settings_back(
    tmp_path: Path, http_upstream: HttpUpstream
) -> None:
    host = _fake(http_upstream).host
    fake = _Picky(host=host)
    production = await _hub(tmp_path, fake)
    async with _running(production) as http:
        await _installed(production, http, http_upstream)
        before = (_record(production), _market_secrets(production))

        failed = await _change(http, {"config": {"region": "broken", "api_key": NEW_SECRET}})

        assert failed.status_code == 400, failed.text
        assert "started it again with its previous settings" in failed.json()["detail"]
        assert NEW_SECRET not in failed.text
        assert fake.applied[-1][1].env == {"REGION": "eu", "API_KEY": SECRET}
        assert (_record(production), _market_secrets(production)) == before
        assert (await http.get("/api/market/installed")).json()[0]["up"] is True


def _cut_off(monkeypatch: pytest.MonkeyPatch, target: object, name: str) -> None:
    """The process ends at ``target.name``; no undo runs."""

    async def ended(*_args: Any, **_kwargs: Any) -> Any:
        raise faults.Crash(f"process end at {name}")

    async def no_undo(*_args: Any, **_kwargs: Any) -> Any:
        return False

    monkeypatch.setattr(target, name, ended)
    monkeypatch.setattr(install_module.InstallService, "_undo_settings", no_undo)
    monkeypatch.setattr(install_module.InstallService, "_undo_remote_settings", no_undo)


@pytest.mark.parametrize("started", [True, False], ids=["after-start", "before-start"])
async def test_a_change_cut_off_by_a_process_end_is_settled_at_the_next_start(
    tmp_path: Path, http_upstream: HttpUpstream, monkeypatch: pytest.MonkeyPatch, started: bool
) -> None:
    """#994's pending pattern: the new settings ran (completed) or never
    reached the container (undone, the new key deleted)."""
    fake = _fake(http_upstream)
    production = await _hub(tmp_path, fake)
    async with _running(production) as http:
        await _installed(production, http, http_upstream)
        old = _record(production)
        if started:
            _cut_off(monkeypatch, install_module.InstallService, "_point_upstream_at")
        else:
            _cut_off(monkeypatch, install_module, "_start_and_wait")
        with pytest.raises(faults.Crash):
            await _change(http, {"config": {"region": "us", "api_key": NEW_SECRET}})
        assert _record(production).pending is not None
    monkeypatch.undo()

    restarted = await _restart(tmp_path, fake)
    async with _running(restarted):
        await _reconciled(restarted)
        record = _record(restarted)
        assert record.pending is None
        running: AddonSpec = fake.running[KEY]
        assert record.spec == running.fingerprint()
        secrets = _market_secrets(restarted)
        if started:
            assert record.plain_env == {"REGION": "us"}
            assert secrets == {record.secret_env["API_KEY"]: NEW_SECRET}
        else:
            assert record == old
            assert secrets == {old.secret_env["API_KEY"]: SECRET}


async def test_the_same_key_entered_again_and_cut_off_before_it_is_stored_keeps_the_old_one(
    tmp_path: Path, http_upstream: HttpUpstream, monkeypatch: pytest.MonkeyPatch
) -> None:
    """The same value goes under a new name, so the container's fingerprint
    does not change. A process end before that name is written must not
    count the old container as the new settings and delete the old key."""
    fake = _fake(http_upstream)
    production = await _hub(tmp_path, fake)
    async with _running(production) as http:
        await _installed(production, http, http_upstream)
        old = _record(production)

        def ended(*_args: Any, **_kwargs: Any) -> None:
            raise faults.Crash("process end before the secrets are written")

        async def no_undo(*_args: Any, **_kwargs: Any) -> bool:
            return False

        monkeypatch.setattr(install_module.InstallService, "_write_secrets", ended)
        monkeypatch.setattr(install_module.InstallService, "_undo_settings", no_undo)
        with pytest.raises(faults.Crash):
            await _change(http, {"config": {"api_key": SECRET}})
        assert _record(production).pending is not None
    monkeypatch.undo()

    restarted = await _restart(tmp_path, fake)
    async with _running(restarted):
        await _reconciled(restarted)
        record = _record(restarted)
        assert record.pending is None
        assert record.secret_env == old.secret_env
        assert _market_secrets(restarted) == {old.secret_env["API_KEY"]: SECRET}


# ------------------------------------------------------------------ remote


def _remote_entry(url: str) -> dict[str, Any]:
    return {
        "id": "acme.remote",
        "name": "Acme Remote",
        "one_liner": "A remote add-on for tests.",
        "kind": "remote",
        "source": {"type": "url", "value": url},
        "config_schema": {
            "type": "object",
            "properties": {
                "region": {"type": "string"},
                "api_key": {"type": "secret"},
            },
        },
        "maintainer": "tests",
    }


async def _remote_installed(
    production: ProductionApp, http: httpx.AsyncClient, upstream: HttpUpstream
) -> str:
    _follow(production, _remote_entry(upstream.url))
    consent = await _consent(http, "acme.remote")
    response = await http.post(
        "/api/market/entry/acme.remote/install",
        json={
            "consent_token": consent["token"],
            "profiles": ["default"],
            "config": {"region": "eu", "api_key": SECRET},
        },
    )
    assert response.status_code == 200, response.text
    return str(response.json()["upstream_key"])


async def test_a_remote_add_on_gets_the_new_headers_and_key(
    tmp_path: Path, http_upstream: HttpUpstream
) -> None:
    production = await _hub(tmp_path, _fake(http_upstream))
    async with _running(production) as http:
        key = await _remote_installed(production, http, http_upstream)
        before = production.upstream_service.config(key)
        assert before.headers == {"REGION": "eu"} and before.auth is not None

        changed = await _change(http, {"config": {"region": "us", "api_key": NEW_SECRET}}, key=key)

        assert changed.status_code == 200, changed.text
        after = production.upstream_service.config(key)
        assert after.url == before.url
        assert after.headers == {"REGION": "us"}
        assert after.auth is not None and after.auth.secret_name != before.auth.secret_name
        assert _market_secrets(production) == {after.auth.secret_name: NEW_SECRET}
        assert changed.json()["config"] == {"region": "us"}
        # config.yaml has it too: a restart keeps the new settings.
        saved = yaml.safe_load((tmp_path / "config.yaml").read_text())
        [server] = [u for u in saved["gateway"]["upstreams"] if u["key"] == key]
        assert server["headers"] == {"REGION": "us"}
        assert server["auth"]["secret_name"] == after.auth.secret_name

        cleared = await _change(http, {"clear": ["api_key", "region"]}, key=key)
        assert cleared.status_code == 200, cleared.text
        assert production.upstream_service.config(key).auth is None
        assert production.upstream_service.config(key).headers == {}
        assert _market_secrets(production) == {}


@pytest.mark.parametrize("reached", [True, False], ids=["saved", "not-saved"])
async def test_a_remote_change_cut_off_by_a_process_end_is_settled_at_the_next_start(
    tmp_path: Path, http_upstream: HttpUpstream, monkeypatch: pytest.MonkeyPatch, reached: bool
) -> None:
    """The server's configuration is the commit for a remote add-on: once
    config.yaml has the new settings they stand, otherwise the old ones do."""
    fake = _fake(http_upstream)
    production = await _hub(tmp_path, fake)
    async with _running(production) as http:
        key = await _remote_installed(production, http, http_upstream)
        old = _record(production, key)
        gateway = production.dynamic_gateway
        # After config.yaml is written, or before the server is changed at all.
        _cut_off(monkeypatch, gateway, "refresh_upstreams" if reached else "register_upstream")
        with pytest.raises(faults.Crash):
            await _change(http, {"config": {"region": "us", "api_key": NEW_SECRET}}, key=key)
        assert _record(production, key).pending is not None
    monkeypatch.undo()

    restarted = await _restart(tmp_path, fake)
    async with _running(restarted):
        await _reconciled(restarted)
        record = _record(restarted, key)
        assert record.pending is None
        upstream = restarted.upstream_service.config(key)
        assert upstream.auth is not None
        assert record.secret_env == {"API_KEY": upstream.auth.secret_name}
        if reached:
            assert upstream.headers == {"REGION": "us"}
            assert _market_secrets(restarted) == {upstream.auth.secret_name: NEW_SECRET}
        else:
            assert record == old and upstream.headers == {"REGION": "eu"}
            assert _market_secrets(restarted) == {upstream.auth.secret_name: SECRET}


TYPO = "sk-mistyped-0000"


async def test_a_key_the_server_refuses_leaves_the_working_one(
    tmp_path: Path, http_upstream: HttpUpstream, monkeypatch: pytest.MonkeyPatch
) -> None:
    """A server that answered before and does not with the new key (a
    typo, 401) keeps the key that worked; the change is refused."""
    production = await _hub(tmp_path, _fake(http_upstream))
    async with _running(production) as http:
        key = await _remote_installed(production, http, http_upstream)
        assert production.upstream_service.is_up(key)
        before = production.upstream_service.config(key)
        old = _record(production, key)
        assert production.install_service is not None
        secrets = production.install_service.secret_store
        service = production.upstream_service
        register = service.register

        async def refusing(upstream: Any) -> Any:
            status = await register(upstream)
            if upstream.auth is not None and secrets.get(upstream.auth.secret_name) == TYPO:
                return replace(status, up=False, detail="The server answered 401.")
            return status

        monkeypatch.setattr(service, "register", refusing)

        changed = await _change(http, {"config": {"api_key": TYPO}}, key=key)

        assert changed.status_code == 400, changed.text
        assert "401" in changed.json()["detail"]
        assert production.upstream_service.config(key) == before
        assert _record(production, key) == old
        assert _market_secrets(production) == {old.secret_env["API_KEY"]: SECRET}


async def test_a_server_no_longer_at_the_approved_address_gets_no_key(
    tmp_path: Path, http_upstream: HttpUpstream
) -> None:
    """Pointed elsewhere since the install, the server under that name is
    not the one approved: the new key is neither stored nor sent."""
    production = await _hub(tmp_path, _fake(http_upstream))
    async with _running(production) as http:
        key = await _remote_installed(production, http, http_upstream)
        current = production.upstream_service.config(key)
        moved = current.model_copy(update={"url": "http://127.0.0.1:9/elsewhere"})
        await production.upstream_service.register(moved)
        old = _record(production, key)

        changed = await _change(http, {"config": {"api_key": NEW_SECRET}}, key=key)

        assert changed.status_code == 409, changed.text
        assert production.upstream_service.config(key) == moved
        assert _record(production, key) == old
        assert _market_secrets(production) == {old.secret_env["API_KEY"]: SECRET}


async def test_clearing_the_key_never_sends_another_secret_in_its_place(
    tmp_path: Path, http_upstream: HttpUpstream
) -> None:
    """A second secret the add-on only stores never becomes the key its
    server gets: cleared, the key is gone and nothing else is sent."""
    production = await _hub(tmp_path, _fake(http_upstream))
    entry = _remote_entry(http_upstream.url)
    entry["config_schema"]["properties"]["signing_secret"] = {"type": "secret"}
    async with _running(production) as http:
        _follow(production, entry)
        consent = await _consent(http, "acme.remote")
        response = await http.post(
            "/api/market/entry/acme.remote/install",
            json={
                "consent_token": consent["token"],
                "profiles": ["default"],
                "config": {"api_key": SECRET, "signing_secret": NEW_SECRET},
            },
        )
        assert response.status_code == 200, response.text
        key = str(response.json()["upstream_key"])
        record = _record(production, key)
        auth = production.upstream_service.config(key).auth
        assert auth is not None and auth.secret_name == record.secret_env["API_KEY"]

        cleared = await _change(http, {"clear": ["api_key"]}, key=key)

        assert cleared.status_code == 200, cleared.text
        assert production.upstream_service.config(key).auth is None
        assert set(_record(production, key).secret_env) == {"SIGNING_SECRET"}


async def test_a_rollback_whose_server_cannot_be_put_back_stays_open_for_the_next_start(
    tmp_path: Path, http_upstream: HttpUpstream, monkeypatch: pytest.MonkeyPatch
) -> None:
    """The record keeps the change open until the server is back, so record,
    server and secrets agree again after the next start."""
    fake = _fake(http_upstream)
    production = await _hub(tmp_path, fake)
    async with _running(production) as http:
        key = await _remote_installed(production, http, http_upstream)

        async def fails(*_args: Any, **_kwargs: Any) -> None:
            raise RuntimeError("refresh failed")

        monkeypatch.setattr(production.dynamic_gateway, "refresh_upstreams", fails)
        monkeypatch.setattr(install_module.InstallService, "_put_upstream_back", fails)
        changed = await _change(http, {"config": {"api_key": NEW_SECRET}}, key=key)
        assert changed.status_code == 500, changed.text
        assert _record(production, key).pending is not None
    monkeypatch.undo()

    restarted = await _restart(tmp_path, fake)
    async with _running(restarted):
        await _reconciled(restarted)
        record = _record(restarted, key)
        assert record.pending is None
        upstream = restarted.upstream_service.config(key)
        assert upstream.auth is not None
        assert record.secret_env == {"API_KEY": upstream.auth.secret_name}
        assert _market_secrets(restarted) == {upstream.auth.secret_name: NEW_SECRET}
