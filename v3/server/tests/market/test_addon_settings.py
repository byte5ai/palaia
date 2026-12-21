"""Changing an installed add-on's settings without a reinstall (#844).

A container add-on starts again with the new environment and keeps its
data volume; a remote add-on's server gets the new headers and key. Values
are checked like an install's, a secret left empty keeps its value, and a
failure or a process end puts the previous settings back or completes the
change at the next start (SPEC-707, the pending pattern of #994).
"""

from __future__ import annotations

import errno
from dataclasses import dataclass, replace
from pathlib import Path
from typing import Any

import httpx
import pytest
import yaml

from palaia_hub.market import install as install_module
from palaia_hub.serve import ProductionApp
from palaia_hub.startup import PROBLEMS
from palaia_hub.state import faults
from palaia_hub.supervisor.policy import AddonSpec
from palaia_hub.supervisor.service import AddonStatus
from palaia_hub.upstream.models import UpstreamAuthConfig, UpstreamConfig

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


async def test_a_rollback_whose_server_cannot_be_put_back_is_finished_at_the_next_start(
    tmp_path: Path, http_upstream: HttpUpstream, monkeypatch: pytest.MonkeyPatch
) -> None:
    """#1092: the answer says the previous settings come back; the undo is
    journaled, so the next start puts them back instead of adopting the new
    key that config.yaml already held."""
    fake = _fake(http_upstream)
    production = await _hub(tmp_path, fake)
    async with _running(production) as http:
        key = await _remote_installed(production, http, http_upstream)
        old = _record(production, key)

        async def fails(*_args: Any, **_kwargs: Any) -> None:
            raise RuntimeError("refresh failed")

        monkeypatch.setattr(production.dynamic_gateway, "refresh_upstreams", fails)
        monkeypatch.setattr(install_module.InstallService, "_put_upstream_back", fails)
        changed = await _change(http, {"config": {"api_key": NEW_SECRET}}, key=key)
        assert changed.status_code == 500, changed.text
        assert "when it starts next" in changed.json()["detail"]
        pending = _record(production, key).pending
        assert pending is not None and pending.undo
        # config.yaml already names the new key.
        saved = yaml.safe_load((tmp_path / "config.yaml").read_text())
        [server] = [u for u in saved["gateway"]["upstreams"] if u["key"] == key]
        assert server["auth"]["secret_name"] != old.secret_env["API_KEY"]
    monkeypatch.undo()

    restarted = await _restart(tmp_path, fake)
    async with _running(restarted):
        await _reconciled(restarted)
        assert _record(restarted, key) == old
        upstream = restarted.upstream_service.config(key)
        assert upstream.auth is not None
        assert upstream.auth.secret_name == old.secret_env["API_KEY"]
        assert _market_secrets(restarted) == {old.secret_env["API_KEY"]: SECRET}
        saved = yaml.safe_load((tmp_path / "config.yaml").read_text())
        [server] = [u for u in saved["gateway"]["upstreams"] if u["key"] == key]
        assert server["auth"]["secret_name"] == old.secret_env["API_KEY"]


async def test_an_undo_at_the_start_gives_a_server_at_another_address_nothing(
    tmp_path: Path, http_upstream: HttpUpstream, monkeypatch: pytest.MonkeyPatch
) -> None:
    """#1173: the undo of a cut-off change puts the previous headers and key
    back only on the server they were for. Pointed at another server since,
    the server under that name keeps its own settings and gets none of the
    add-on's, and palaia says so."""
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
        pending = _record(production, key).pending
        assert pending is not None and pending.undo
    monkeypatch.undo()
    # Before the next start, the server under that name is pointed elsewhere.
    elsewhere = "http://127.0.0.1:9/elsewhere"
    saved = yaml.safe_load((tmp_path / "config.yaml").read_text())
    [server] = [u for u in saved["gateway"]["upstreams"] if u["key"] == key]
    server.update({"url": elsewhere, "headers": {"X-OWN": "b"}})
    server.pop("auth", None)
    (tmp_path / "config.yaml").write_text(yaml.safe_dump(saved))

    restarted = await _restart(tmp_path, fake)
    try:
        async with _running(restarted):
            await _reconciled(restarted)
            upstream = restarted.upstream_service.config(key)
            assert upstream.url == elsewhere
            assert upstream.headers == {"X-OWN": "b"}
            assert upstream.auth is None
            assert _record(restarted, key).pending is None
            assert any("now connects to another address" in str(p) for p in PROBLEMS)
    finally:
        PROBLEMS.clear()


async def test_a_rollback_keeps_a_new_key_another_server_was_set_up_with(
    tmp_path: Path, http_upstream: HttpUpstream, monkeypatch: pytest.MonkeyPatch
) -> None:
    """#1174: a server set up meanwhile with the key the change had just
    stored keeps it when the change is rolled back."""
    production = await _hub(tmp_path, _fake(http_upstream))
    async with _running(production) as http:
        key = await _remote_installed(production, http, http_upstream)
        service = production.upstream_service
        register = service.register
        taken: list[str] = []

        async def refusing(upstream: Any) -> Any:
            status = await register(upstream)
            if upstream.key == key and upstream.auth is not None and not taken:
                # Another server is set up with the new key, then the add-on's
                # server refuses it.
                taken.append(upstream.auth.secret_name)
                await register(
                    UpstreamConfig(
                        key="other",
                        kind="http",
                        display_name="Other",
                        url="http://127.0.0.1:9/other",
                        auth=UpstreamAuthConfig(secret_name=upstream.auth.secret_name),
                    )
                )
                return replace(status, up=False, detail="The server answered 401.")
            return status

        monkeypatch.setattr(service, "register", refusing)
        changed = await _change(http, {"config": {"api_key": NEW_SECRET}}, key=key)

        assert changed.status_code == 400, changed.text
        assert taken
        assert _market_secrets(production).get(taken[0]) == NEW_SECRET


async def test_the_start_keeps_a_new_key_its_own_server_is_still_set_up_with(
    tmp_path: Path, http_upstream: HttpUpstream, monkeypatch: pytest.MonkeyPatch
) -> None:
    """#1174: the new key reached config.yaml, then a header there changed,
    so the change counts as not reached and is undone at the start. The
    server is still set up with the new key; it is not deleted under it."""
    fake = _fake(http_upstream)
    production = await _hub(tmp_path, fake)
    async with _running(production) as http:
        key = await _remote_installed(production, http, http_upstream)
        _cut_off(monkeypatch, production.dynamic_gateway, "refresh_upstreams")
        with pytest.raises(faults.Crash):
            await _change(http, {"config": {"api_key": NEW_SECRET}}, key=key)
        assert _record(production, key).pending is not None
    monkeypatch.undo()
    saved = yaml.safe_load((tmp_path / "config.yaml").read_text())
    [server] = [u for u in saved["gateway"]["upstreams"] if u["key"] == key]
    new_name = server["auth"]["secret_name"]
    server["headers"] = {"REGION": "changed-by-hand"}
    (tmp_path / "config.yaml").write_text(yaml.safe_dump(saved))

    restarted = await _restart(tmp_path, fake)
    async with _running(restarted):
        await _reconciled(restarted)
        assert _record(restarted, key).pending is None
        upstream = restarted.upstream_service.config(key)
        assert upstream.auth is not None and upstream.auth.secret_name == new_name
        assert _market_secrets(restarted).get(new_name) == NEW_SECRET


# ------------------------------------------------------- #1092 edge cases


def _required_remote_entry(url: str) -> dict[str, Any]:
    entry = _remote_entry(url)
    entry["config_schema"]["required"] = ["region", "api_key"]
    return entry


@pytest.mark.parametrize(
    "body",
    [{"clear": ["api_key"]}, {"clear": ["region"]}, {"config": {"region": ""}}],
    ids=["clear-secret", "clear-plain", "empty-plain"],
)
async def test_a_required_setting_cannot_be_cleared_through_the_api(
    tmp_path: Path, http_upstream: HttpUpstream, body: dict[str, Any]
) -> None:
    """#1092: the dashboard keeps required fields filled; the server checks
    the end state too, so the API cannot leave one without a value."""
    production = await _hub(tmp_path, _fake(http_upstream))
    async with _running(production) as http:
        _follow(production, _required_remote_entry(http_upstream.url))
        consent = await _consent(http, "acme.remote")
        installed = await http.post(
            "/api/market/entry/acme.remote/install",
            json={
                "consent_token": consent["token"],
                "profiles": ["default"],
                "config": {"region": "eu", "api_key": SECRET},
            },
        )
        assert installed.status_code == 200, installed.text
        key = str(installed.json()["upstream_key"])
        before = (
            _record(production, key),
            production.upstream_service.config(key),
            _market_secrets(production),
        )

        refused = await _change(http, body, key=key)

        assert refused.status_code == 400, refused.text
        assert "needs the setting" in refused.json()["detail"]
        after = (
            _record(production, key),
            production.upstream_service.config(key),
            _market_secrets(production),
        )
        assert after == before
        # A change that keeps them filled goes through.
        kept = await _change(http, {"config": {"region": "us"}}, key=key)
        assert kept.status_code == 200, kept.text


async def test_a_secret_an_earlier_change_could_not_delete_is_deleted_by_the_next(
    tmp_path: Path, http_upstream: HttpUpstream, monkeypatch: pytest.MonkeyPatch
) -> None:
    """#1092: a name left on ``unused_secrets`` stays listed when the next
    change succeeds, and that change deletes it."""
    production = await _hub(tmp_path, _fake(http_upstream))
    async with _running(production) as http:
        key = await _remote_installed(production, http, http_upstream)
        first = _record(production, key).secret_env["API_KEY"]
        assert production.install_service is not None
        store = production.install_service.secret_store
        delete = store.delete

        def stuck(name: str) -> Any:
            if name == first:
                raise OSError("the secret store is busy")
            return delete(name)

        monkeypatch.setattr(store, "delete", stuck)
        rotated = await _change(http, {"config": {"api_key": NEW_SECRET}}, key=key)
        assert rotated.status_code == 200, rotated.text
        assert _record(production, key).unused_secrets == (first,)
        assert first in _market_secrets(production)
        monkeypatch.undo()

        again = await _change(http, {"config": {"region": "us"}}, key=key)

        assert again.status_code == 200, again.text
        record = _record(production, key)
        assert record.unused_secrets == ()
        assert _market_secrets(production) == {record.secret_env["API_KEY"]: NEW_SECRET}


async def test_a_full_disk_during_a_settings_change_says_so_in_every_language(
    tmp_path: Path, http_upstream: HttpUpstream, monkeypatch: pytest.MonkeyPatch
) -> None:
    """#1092 (with #1088): the settings path has its sentence for a write
    that could not be saved, in the reader's language, not a KeyError."""
    production = await _hub(tmp_path, _fake(http_upstream))
    async with _running(production) as http:
        key = await _remote_installed(production, http, http_upstream)
        old = _record(production, key)

        persist = install_module.InstallService._persist
        writes = {"n": 0}

        def full_once(service: Any) -> None:
            # The change's own write fails; the undo's write gets through.
            writes["n"] += 1
            if writes["n"] % 2:
                raise OSError(errno.ENOSPC, "No space left on device")
            persist(service)

        monkeypatch.setattr(install_module.InstallService, "_persist", full_once)
        said: set[str] = set()
        for language in ("en", "de", "es", "fr", "it"):
            failed = await http.post(
                f"/api/market/installed/{key}/settings",
                json={"config": {"region": language}},
                headers={"Accept-Language": language},
            )
            assert failed.status_code == 500, failed.text
            detail = failed.json()["detail"]
            assert "No space left on device" in detail
            said.add(detail)
        assert len(said) == 5
        assert "could not save the settings" in next(d for d in said if "palaia could" in d)
        assert _record(production, key) == old


async def test_a_cleared_key_cut_off_keeps_its_role_so_no_other_secret_is_sent(
    tmp_path: Path, http_upstream: HttpUpstream, monkeypatch: pytest.MonkeyPatch
) -> None:
    """#1092: a record from before #844 knows no key setting. Clearing the
    key derives it; cut off after config.yaml was saved, the next start
    must keep that role, so a later change never sends the add-on's other
    secret, which comes first in the form, as the server's key."""
    fake = _fake(http_upstream)
    production = await _hub(tmp_path, fake)
    entry = _remote_entry(http_upstream.url)
    entry["config_schema"]["properties"] = {
        "signing_secret": {"type": "secret"},
        "region": {"type": "string"},
        "api_key": {"type": "secret"},
    }
    async with _running(production) as http:
        _follow(production, entry)
        consent = await _consent(http, "acme.remote")
        response = await http.post(
            "/api/market/entry/acme.remote/install",
            json={
                "consent_token": consent["token"],
                "profiles": ["default"],
                "config": {"api_key": SECRET, "signing_secret": "whsec-1"},
            },
        )
        assert response.status_code == 200, response.text
        key = str(response.json()["upstream_key"])
        assert production.install_service is not None
        store = production.install_service.installed_store
        # As written before #844: no record of which setting is the key.
        store.put(replace(_record(production, key), auth_env=None))
        _cut_off(monkeypatch, production.dynamic_gateway, "refresh_upstreams")
        with pytest.raises(faults.Crash):
            await _change(http, {"clear": ["api_key"]}, key=key)
    monkeypatch.undo()

    restarted = await _restart(tmp_path, fake)
    async with _running(restarted) as http:
        await _reconciled(restarted)
        record = _record(restarted, key)
        assert record.pending is None and record.auth_env == "API_KEY"
        assert restarted.upstream_service.config(key).auth is None

        changed = await _change(http, {"config": {"signing_secret": "whsec-2"}}, key=key)

        assert changed.status_code == 200, changed.text
        assert restarted.upstream_service.config(key).auth is None


async def test_a_record_without_a_key_setting_never_picks_one_by_its_place(
    tmp_path: Path, http_upstream: HttpUpstream
) -> None:
    """#1092: with several secrets and no recorded key setting, none is
    sent as the server's key; with the form's only secret, that one is."""
    production = await _hub(tmp_path, _fake(http_upstream))
    entry = _remote_entry(http_upstream.url)
    entry["config_schema"]["properties"]["signing_secret"] = {"type": "secret"}
    async with _running(production) as http:
        _follow(production, entry)
        consent = await _consent(http, "acme.remote")
        response = await http.post(
            "/api/market/entry/acme.remote/install",
            json={"consent_token": consent["token"], "profiles": ["default"], "config": {}},
        )
        assert response.status_code == 200, response.text
        key = str(response.json()["upstream_key"])
        assert production.upstream_service.config(key).auth is None

        changed = await _change(
            http, {"config": {"api_key": SECRET, "signing_secret": NEW_SECRET}}, key=key
        )

        assert changed.status_code == 200, changed.text
        assert production.upstream_service.config(key).auth is None
        assert _record(production, key).auth_env is None


async def test_a_key_refused_by_a_server_thought_down_is_rolled_back(
    tmp_path: Path, http_upstream: HttpUpstream, monkeypatch: pytest.MonkeyPatch
) -> None:
    """#1092: a status from a passing outage (or none yet after the start)
    says down; a new key the server then refuses (401) is still rolled
    back, and the old key kept."""
    production = await _hub(tmp_path, _fake(http_upstream))
    async with _running(production) as http:
        key = await _remote_installed(production, http, http_upstream)
        before = production.upstream_service.config(key)
        old = _record(production, key)
        assert production.install_service is not None
        secrets = production.install_service.secret_store
        service = production.upstream_service
        register = service.register

        async def refusing(upstream: Any) -> Any:
            status = await register(upstream)
            if upstream.auth is not None and secrets.get(upstream.auth.secret_name) == TYPO:
                return replace(
                    status, up=False, detail="The server answered 401.", sign_in_refused=True
                )
            return status

        monkeypatch.setattr(service, "register", refusing)
        monkeypatch.setattr(service, "is_up", lambda _key: False)

        changed = await _change(http, {"config": {"api_key": TYPO}}, key=key)

        assert changed.status_code == 400, changed.text
        assert "401" in changed.json()["detail"]
        assert production.upstream_service.config(key) == before
        assert _record(production, key) == old
        assert _market_secrets(production) == {old.secret_env["API_KEY"]: SECRET}


async def test_a_rollback_puts_back_the_gateway_even_when_the_registry_kept_the_old_server(
    tmp_path: Path, http_upstream: HttpUpstream, monkeypatch: pytest.MonkeyPatch
) -> None:
    """#1092: the gateway took the new key, the upstream registry failed
    before it did. The rollback puts the gateway back too, so config.yaml
    never names the new key's secret, which the rollback deletes."""
    production = await _hub(tmp_path, _fake(http_upstream))
    async with _running(production) as http:
        key = await _remote_installed(production, http, http_upstream)
        old = _record(production, key)
        service = production.upstream_service
        register = service.register
        calls = {"n": 0}

        async def fails_once(upstream: Any) -> Any:
            calls["n"] += 1
            if calls["n"] == 1:
                raise RuntimeError("the registry is busy")
            return await register(upstream)

        monkeypatch.setattr(service, "register", fails_once)

        changed = await _change(http, {"config": {"api_key": NEW_SECRET}}, key=key)

        assert changed.status_code == 500, changed.text
        assert "previous settings stay" in changed.json()["detail"]
        name = old.secret_env["API_KEY"]
        [in_gateway] = [u for u in production.dynamic_gateway.config.upstreams if u.key == key]
        assert in_gateway.auth is not None and in_gateway.auth.secret_name == name
        saved = yaml.safe_load((tmp_path / "config.yaml").read_text())
        [server] = [u for u in saved["gateway"]["upstreams"] if u["key"] == key]
        assert server["auth"]["secret_name"] == name
        assert _market_secrets(production) == {name: SECRET}
        assert _record(production, key) == old


async def test_an_add_on_from_before_rc16_cut_off_before_its_new_key_is_stored_runs_again(
    tmp_path: Path, http_upstream: HttpUpstream, monkeypatch: pytest.MonkeyPatch
) -> None:
    """#1092: a record from before rc16 keeps no rights; the change derives
    them from the running container. They go into the record with the open
    change, so a process end before the new key is stored leaves an add-on
    the next start brings back, not one it holds back."""
    fake = _fake(http_upstream)
    production = await _hub(tmp_path, fake)
    async with _running(production) as http:
        await _installed(production, http, http_upstream)
        assert production.install_service is not None
        store = production.install_service.installed_store
        legacy = replace(_record(production), approved=None, spec=None)
        store.put(legacy)

        def ended(*_args: Any, **_kwargs: Any) -> None:
            raise faults.Crash("process end before the secrets are written")

        async def no_undo(*_args: Any, **_kwargs: Any) -> bool:
            return False

        monkeypatch.setattr(install_module.InstallService, "_write_secrets", ended)
        monkeypatch.setattr(install_module.InstallService, "_undo_settings", no_undo)
        with pytest.raises(faults.Crash):
            await _change(http, {"config": {"region": "us", "api_key": NEW_SECRET}})
        cut = _record(production)
        assert cut.pending is not None
        assert cut.approved is not None and cut.spec is not None
    monkeypatch.undo()

    restarted = await _restart(tmp_path, fake)
    async with _running(restarted):
        await _reconciled(restarted)
        record = _record(restarted)
        assert record.pending is None
        assert record.plain_env == legacy.plain_env and record.secret_env == legacy.secret_env
        assert record.spec == fake.running[KEY].fingerprint()
        # Not held back: it stays connected.
        assert restarted.upstream_service.config(KEY).enabled
