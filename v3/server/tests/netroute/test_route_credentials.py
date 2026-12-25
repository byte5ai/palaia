"""SPEC-709 "Consistency": a route credential is stored with the address it
belongs to and found only through it.

Whatever is missing, damaged, old or half written, the worst outcome is "no
credential for this address"; another address's credential is never used,
neither by this version nor by rc23, which reads the owner-facing secret
together with ``config.yaml``.
"""

from __future__ import annotations

import asyncio
import hashlib
import hmac
import json
import sqlite3
import threading
from collections.abc import Awaitable, Callable
from dataclasses import dataclass, field, replace
from pathlib import Path
from typing import Any

import httpx
import pytest
import yaml
from fastapi import FastAPI

from palaia_hub import backup, backup_crypto
from palaia_hub.config import load_config
from palaia_hub.netroute.api import build_network_router
from palaia_hub.netroute.common import (
    PROXY_PASSWORD_SECRET,
    ROUTE_SECRETS,
    TAILSCALE_AUTH_KEY_SECRET,
)
from palaia_hub.netroute.service import NetworkRouteRuntime, NetworkRouteService
from palaia_hub.netroute.settings import NetworkSettings
from palaia_hub.restore import restore_archive
from palaia_hub.state import faults
from palaia_hub.upstream.api import build_secrets_router
from palaia_hub.upstream.secrets import SecretStore

from .test_service import FakeAddons, FakeRuntime, _addon

pytestmark = pytest.mark.anyio

A_URL = "http://a.example.net:3128"
B_URL = "http://b.example.net:3128"
C_URL = "http://c.example.net:3128"
D_URL = "http://d.example.net:3128"
TEST_BUILD_IDS = "network-credentials.json"
#: Every field an rc23 ``network:`` section may hold; it refuses any other
#: and does not start.
RC23_FIELDS = {"route", "proxy_url", "proxy_username", "tailscale_exit_node", "overrides"}

#: (proxy address, user name, password) and (exit node, auth key).
Pairs = tuple[tuple[str | None, str | None, str | None], tuple[str | None, str | None]]


def _via(url: str, **fields: Any) -> NetworkSettings:
    return NetworkSettings.model_validate({"route": "proxy", "proxy_url": url, **fields})


def _section(home: Path) -> dict[str, Any]:
    raw = yaml.safe_load((home / "config.yaml").read_text(encoding="utf-8"))
    return dict(raw.get("network") or {})


def _write_config(home: Path, section: dict[str, Any]) -> None:
    home.mkdir(parents=True, exist_ok=True)
    text = yaml.safe_dump({"mode": "locked", "network": section})
    (home / "config.yaml").write_text(text, encoding="utf-8")


def _open(home: Path, addons: Any = None) -> NetworkRouteService:
    """The network service of a hub that starts on ``home``."""
    if not (home / "config.yaml").exists():
        _write_config(home, {"route": "direct"})
    service = NetworkRouteService(
        settings=NetworkSettings.model_validate(_section(home)),
        config_path=home / "config.yaml",
        home=home,
        secret_store=SecretStore(home),
        runtime=FakeRuntime(),
    )
    service.set_addon_routes(addons)
    return service


async def _restart(home: Path) -> NetworkRouteService:
    service = _open(home)
    await service.start()
    return service


def _pairs(service: NetworkRouteService) -> Pairs:
    """What this version pairs: each address in use and its credential."""
    now = service.settings
    return (
        (now.proxy_url, now.proxy_username, service.credential(PROXY_PASSWORD_SECRET)),
        (now.tailscale_exit_node, service.credential(TAILSCALE_AUTH_KEY_SECRET)),
    )


def _proxy(service: NetworkRouteService) -> tuple[str | None, str | None]:
    url, _user, password = _pairs(service)[0]
    return url, password


def _rc23(home: Path) -> Pairs:
    """What rc23 pairs on this home: ``config.yaml`` and the public names."""
    section = _section(home)
    store = SecretStore(home)
    return (
        (
            section.get("proxy_url"),
            section.get("proxy_username"),
            store.get(PROXY_PASSWORD_SECRET),
        ),
        (section.get("tailscale_exit_node"), store.get(TAILSCALE_AUTH_KEY_SECRET)),
    )


def _rc23_proxy(home: Path) -> tuple[str | None, str | None]:
    url, _user, password = _rc23(home)[0]
    return url, password


async def _enter(service: NetworkRouteService, name: str, value: str | None) -> None:
    """Store or remove a credential as somebody who sees the settings now."""
    await service.set_credential(name, value, owner_only=False, revision=service.revision)


def _client(service: NetworkRouteService, home: Path) -> httpx.AsyncClient:
    app = FastAPI()
    store = SecretStore(home)
    app.include_router(build_network_router(service, store))
    app.include_router(
        build_secrets_router(store, route_credentials=service, route_credential_names=ROUTE_SECRETS)
    )
    return httpx.AsyncClient(transport=httpx.ASGITransport(app=app), base_url="http://hub")


async def _form(http: httpx.AsyncClient) -> dict[str, Any]:
    """What a dashboard tab that loads the settings now would send back."""
    loaded = (await http.get("/api/network")).json()
    kept = ("route", "proxy_url", "proxy_username", "tailscale_exit_node", "revision")
    return {
        **{name: loaded[name] for name in kept if name in loaded},
        "overrides": {
            c["id"]: c["override"] for c in loaded["components"] if c["override"] != "default"
        },
    }


# ------------------------------------------------------- the review's probes


async def test_an_address_change_never_takes_the_old_password_along(tmp_path: Path) -> None:
    """B1: A has a password, B is saved with the same user name and without
    a word about it. Refused; with a decision it goes through."""
    service = _open(tmp_path)
    alice = _via(A_URL, proxy_username="alice")
    await service.change(alice, {PROXY_PASSWORD_SECRET: "password-a"})
    async with _client(service, tmp_path) as http:
        form = await _form(http)
        for change in ({"proxy_url": B_URL}, {"proxy_username": "bob"}, {"proxy_url": None}):
            fields = {**form, "route": "direct", **change}
            refused = await http.put("/api/network", json=fields)
            assert refused.status_code == 422, refused.text
            assert "password" in refused.json()["detail"].lower()
            assert "password-a" not in refused.text
        assert _pairs(service)[0] == (A_URL, "alice", "password-a")
        assert _rc23(tmp_path)[0] == (A_URL, "alice", "password-a")

        without = await http.put(
            "/api/network", json={**form, "proxy_url": B_URL, "no_proxy_password": True}
        )
        assert without.status_code == 200, without.text
        assert without.json()["proxy_password_set"] is False
        assert _proxy(service) == _rc23_proxy(tmp_path) == (B_URL, None)

        both = {"proxy_password": "x", "no_proxy_password": True}
        assert (await http.put("/api/network", json={**await _form(http), **both})).status_code == (
            422
        )
        given = await http.put(
            "/api/network", json={**await _form(http), "proxy_url": A_URL, "proxy_password": "new"}
        )
        assert given.status_code == 200, given.text
        assert _proxy(service) == _rc23_proxy(tmp_path) == (A_URL, "new")


async def test_an_exit_node_change_asks_about_the_auth_key(tmp_path: Path) -> None:
    service = _open(tmp_path)
    home = NetworkSettings(route="tailscale", tailscale_exit_node="home")
    await service.change(home, {TAILSCALE_AUTH_KEY_SECRET: "tskey-home"})
    async with _client(service, tmp_path) as http:
        form = {**await _form(http), "tailscale_exit_node": "office"}
        refused = await http.put("/api/network", json=form)
        assert refused.status_code == 422, refused.text
        assert "auth key" in refused.json()["detail"]
        assert _pairs(service)[1] == ("home", "tskey-home")
        kept = await http.put("/api/network", json={**form, "no_tailscale_auth_key": True})
        assert kept.status_code == 200, kept.text
    assert _pairs(service)[1] == _rc23(tmp_path)[1] == ("office", None)


async def test_a_stale_form_neither_reverts_the_address_nor_pairs_it_wrongly(
    tmp_path: Path,
) -> None:
    """B1: a tab loaded under A changes one component's route after another
    tab saved B with its password."""
    service = _open(tmp_path)
    await service.change(_via(A_URL), {PROXY_PASSWORD_SECRET: "password-a"})
    async with _client(service, tmp_path) as http:
        stale = await _form(http)
        fresh = {**stale, "proxy_url": B_URL, "proxy_password": "password-b"}
        assert (await http.put("/api/network", json=fresh)).status_code == 200
        late = await http.put("/api/network", json={**stale, "overrides": {"hub": "direct"}})
        assert late.status_code == 409, late.text
        assert _proxy(service) == (B_URL, "password-b")
        # A page from before the update does not name what it started from.
        unnamed = {k: v for k, v in (await _form(http)).items() if k != "revision"}
        assert (await http.put("/api/network", json=unnamed)).status_code == 422
        assert _proxy(service) == (B_URL, "password-b")


def test_the_request_model_says_that_a_change_needs_a_revision(tmp_path: Path) -> None:
    """rc24 review 2, M4: a request the schema allows is not always refused."""
    app = FastAPI()
    app.include_router(build_network_router(_open(tmp_path), SecretStore(tmp_path)))
    body = app.openapi()["components"]["schemas"]["NetworkRouteIn"]
    assert "revision" in body["required"]
    assert body["properties"]["revision"]["type"] == "string"


SECRET_URL = f"/api/secrets/{PROXY_PASSWORD_SECRET}"


@pytest.mark.parametrize("names_revision", [False, True], ids=["unnamed", "with-revision"])
@pytest.mark.parametrize("method", ["PUT", "DELETE"])
async def test_a_credential_meant_for_a_never_reaches_b(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, method: str, names_revision: bool
) -> None:
    """rc24 review 2, finding 1: the change from A to B waits right before
    ``config.yaml``, ``GET`` still shows A, and somebody saves or removes A's
    password on its own."""
    from palaia_hub.modes import patch

    service = _open(tmp_path)
    await service.change(_via(A_URL), {PROXY_PASSWORD_SECRET: "password-a"})
    real = patch.replace_config_section
    writing, go_on = asyncio.Event(), threading.Event()
    loop = asyncio.get_running_loop()

    def held(*args: Any) -> None:
        loop.call_soon_threadsafe(writing.set)
        assert go_on.wait(30)
        real(*args)

    async with _client(service, tmp_path) as http:
        monkeypatch.setattr(patch, "replace_config_section", held)
        form = {**await _form(http), "proxy_url": B_URL, "proxy_password": "password-b"}
        change = asyncio.create_task(http.put("/api/network", json=form))
        await writing.wait()
        seen = (await http.get("/api/network")).json()
        assert seen["proxy_url"] == A_URL
        named = {"revision": seen["revision"]} if names_revision else {}
        request = (
            http.put(SECRET_URL, json={"value": "new-password-of-a", **named})
            if method == "PUT"
            else http.delete(SECRET_URL, params=named)
        )
        alone = asyncio.create_task(request)
        await asyncio.sleep(0.05)
        go_on.set()
        assert (await change).status_code == 200
        refused = await alone
        assert _proxy(service) == _rc23_proxy(tmp_path) == (B_URL, "password-b")
        assert refused.status_code == 409, refused.text
        assert "password-of-a" not in refused.text


async def test_an_old_remove_dialog_removes_no_newer_password(tmp_path: Path) -> None:
    """Finding 1: the dialog was opened for A; since then A's password was
    replaced, and later the address."""
    service = _open(tmp_path)
    await service.change(_via(A_URL), {PROXY_PASSWORD_SECRET: "password-a"})
    async with _client(service, tmp_path) as http:
        opened = (await _form(http))["revision"]
        await service.change(None, {PROXY_PASSWORD_SECRET: "password-a2"})
        assert (await http.delete(SECRET_URL, params={"revision": opened})).status_code == 409
        assert _proxy(service) == _rc23_proxy(tmp_path) == (A_URL, "password-a2")
        await service.change(_via(B_URL), {PROXY_PASSWORD_SECRET: "password-b"})
        assert (await http.delete(SECRET_URL, params={"revision": opened})).status_code == 409
        assert _proxy(service) == _rc23_proxy(tmp_path) == (B_URL, "password-b")
        # Opened now, it does what it says.
        opened = (await _form(http))["revision"]
        assert (await http.delete(SECRET_URL, params={"revision": opened})).status_code == 204
        assert _proxy(service) == _rc23_proxy(tmp_path) == (B_URL, None)


async def test_other_secrets_need_no_revision(tmp_path: Path) -> None:
    async with _client(_open(tmp_path), tmp_path) as http:
        assert (await http.put("/api/secrets/api-key", json={"value": "v"})).status_code == 200
        assert (await http.delete("/api/secrets/api-key")).status_code == 204


TWICE = f"""mode: locked
network:
  route: proxy
  proxy_url: {A_URL}
# written in by hand
network:
  route: proxy
  proxy_url: {A_URL}
"""


async def test_a_file_with_two_network_sections_is_refused_before_anything_is_written(
    tmp_path: Path,
) -> None:
    """rc24 review 2, finding 4: B replaced the first of two sections, the
    loader kept reading A from the second, and rc23 paired A with B's
    password."""
    (tmp_path / "config.yaml").write_text(TWICE, encoding="utf-8")
    SecretStore(tmp_path).put(PROXY_PASSWORD_SECRET, "password-a")
    service = await _restart(tmp_path)
    assert _proxy(service) == (A_URL, "password-a")
    async with _client(service, tmp_path) as http:
        form = {**await _form(http), "proxy_url": B_URL, "proxy_password": "password-b"}
        answer = await http.put("/api/network", json=form)
        loaded = load_config(tmp_path).network
        assert loaded.proxy_url == A_URL
        assert (loaded.proxy_url, _rc23_proxy(tmp_path)[1]) == (A_URL, "password-a")
        assert answer.status_code == 422, answer.text
        assert "more than once" in answer.json()["detail"]
    assert (tmp_path / "config.yaml").read_text(encoding="utf-8") == TWICE
    assert _proxy(service) == (A_URL, "password-a")


async def test_no_copy_goes_out_when_the_file_still_says_the_old_address(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """Finding 4: the write reports success, and the loader reads A."""
    from palaia_hub.modes import patch

    service = _open(tmp_path)
    await service.change(_via(A_URL), {PROXY_PASSWORD_SECRET: "password-a"})
    real = patch.replace_config_section

    def overtaken(path: Path, *args: Any) -> None:
        old = path.read_text(encoding="utf-8")
        real(path, *args)
        section = old[old.index("network:") :]
        path.write_text(path.read_text(encoding="utf-8") + section, encoding="utf-8")

    monkeypatch.setattr(patch, "replace_config_section", overtaken)
    async with _client(service, tmp_path) as http:
        form = {**await _form(http), "proxy_url": B_URL, "proxy_password": "password-b"}
        answer = await http.put("/api/network", json=form)
    assert _rc23_proxy(tmp_path) == (A_URL, "password-a")
    assert answer.status_code == 422, answer.text
    assert _proxy(service) == _proxy(await _restart(tmp_path)) == (A_URL, "password-a")


async def test_a_password_alone_reaches_no_address_edited_into_the_file(tmp_path: Path) -> None:
    """Finding 4: ``config.yaml`` was edited to B while the hub runs on A."""
    service = _open(tmp_path)
    await service.change(_via(A_URL), {PROXY_PASSWORD_SECRET: "password-a"})
    _write_config(tmp_path, {"route": "proxy", "proxy_url": B_URL})
    await _enter(service, PROXY_PASSWORD_SECRET, "password-a2")
    assert _rc23_proxy(tmp_path) == _proxy(service) == (A_URL, "password-a2")


@pytest.mark.parametrize(
    "header", ["network: {route: direct}  # mine", '"network":\n  route: direct']
)
async def test_a_section_written_another_way_is_replaced_not_doubled(
    tmp_path: Path, header: str
) -> None:
    config = tmp_path / "config.yaml"
    config.write_text(f"mode: locked\n{header}\n# next\nport: 8421\n", encoding="utf-8")
    service = _open(tmp_path)
    for url in (A_URL, B_URL):
        await service.change(_via(url), {PROXY_PASSWORD_SECRET: f"password of {url}"})
        assert load_config(tmp_path).network.proxy_url == url
        assert _rc23_proxy(tmp_path) == _proxy(service) == (url, f"password of {url}")
    text = config.read_text(encoding="utf-8")
    assert text.count("network") == 1
    assert "# next\nport: 8421\n" in text


async def test_an_override_touches_neither_address_nor_credential(tmp_path: Path) -> None:
    service = _open(tmp_path)
    given = {PROXY_PASSWORD_SECRET: "password-a", TAILSCALE_AUTH_KEY_SECRET: "tskey-home"}
    await service.change(_via(A_URL, tailscale_exit_node="home"), given)
    before = _pairs(service)
    async with _client(service, tmp_path) as http:
        saved = await http.put(
            "/api/network", json={**await _form(http), "overrides": {"hub": "tailscale"}}
        )
        assert saved.status_code == 200, saved.text
    assert _section(tmp_path)["overrides"] == {"hub": "tailscale"}
    assert _pairs(service) == _rc23(tmp_path) == before


class FailAfterAddress(faults.Injector):
    """``config.yaml`` is written, the first database write after it fails."""

    def __init__(self) -> None:
        super().__init__()
        self.written = self.failed = False

    def __call__(self, step: faults.Step) -> None:
        if step.name == "commit" and step.path is not None and step.path.name == "config.yaml":
            self.written = True
        elif step.name == "db-write" and self.written and not self.failed:
            self.failed = True
            raise OSError("disk I/O error")


async def _b_with_an_unfinished_copy(home: Path) -> NetworkRouteService:
    """A's route was changed to B, and the last database write failed."""
    service = _open(home)
    await service.change(_via(A_URL), {PROXY_PASSWORD_SECRET: "password-a"})
    with faults.installed(FailAfterAddress()) as injector:
        await service.change(_via(B_URL), {PROXY_PASSWORD_SECRET: "password-b"})
    assert isinstance(injector, FailAfterAddress) and injector.failed
    assert _proxy(service) == (B_URL, "password-b")
    return service


async def test_a_failed_next_change_does_not_lose_the_password_in_use(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """B2, first way: then a change to C fails at ``config.yaml``."""
    from palaia_hub.modes import patch

    service = await _b_with_an_unfinished_copy(tmp_path)

    def full(*_args: Any) -> None:
        raise OSError("no space left on device")

    with monkeypatch.context() as patched:
        patched.setattr(patch, "replace_config_section", full)
        with pytest.raises(OSError, match="no space"):
            await service.change(_via(C_URL), {PROXY_PASSWORD_SECRET: "password-c"})
    assert _proxy(service) == (B_URL, "password-b")
    assert _rc23_proxy(tmp_path) in {(B_URL, "password-b"), (B_URL, None)}
    assert _proxy(await _restart(tmp_path)) == (B_URL, "password-b")
    assert _rc23_proxy(tmp_path) == (B_URL, "password-b")


async def test_a_damaged_id_file_never_pairs_b_with_the_password_of_a(tmp_path: Path) -> None:
    """B2, second way: the ids' file is unreadable at the next start."""
    await _b_with_an_unfinished_copy(tmp_path)
    (tmp_path / TEST_BUILD_IDS).write_bytes(b"{ not json")
    assert _proxy(await _restart(tmp_path)) == (B_URL, "password-b")


async def test_rc23_never_reads_the_new_address_with_the_old_password(tmp_path: Path) -> None:
    """B3: right after the failed write, without another start."""
    service = await _b_with_an_unfinished_copy(tmp_path)
    assert _rc23_proxy(tmp_path) == (B_URL, None)
    # The running hub finishes it by itself.
    await service.finish_if_needed()
    assert _rc23_proxy(tmp_path) == _proxy(service) == (B_URL, "password-b")


@pytest.mark.parametrize("b_password", ["password-b", None], ids=["new", "none"])
async def test_a_backup_taken_across_a_change_restores_no_foreign_password(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, b_password: str | None
) -> None:
    """B7 and rc24 review 2, finding 5: the route changes between the
    archive's copy of ``config.yaml`` and its snapshot of the secret store, in
    a real encrypted backup; rc23 reads the restored home before this version
    ever starts on it."""
    home = tmp_path / "home"
    service = _open(home)
    await service.change(_via(A_URL), {PROXY_PASSWORD_SECRET: "password-a"})
    backup_crypto.set_password(home, "correct horse battery staple")
    changed: list[bool] = []
    real = backup._snapshot_sqlite

    def snapshot(path: Path) -> bytes:
        if path.name == "secrets.sqlite3" and not changed:
            changed.append(True)
            asyncio.run(_open(home).change(_via(B_URL), {PROXY_PASSWORD_SECRET: b_password}))
        return real(path)

    monkeypatch.setattr(backup, "_snapshot_sqlite", snapshot)
    archive = tmp_path / "palaia.age"
    archive.write_bytes(b"".join(backup.iter_archive_bytes(home)))
    assert changed and _rc23_proxy(home) == (B_URL, b_password)

    restored = tmp_path / "restored"
    restore_archive(archive, restored, password=lambda: "correct horse battery staple")
    assert _rc23_proxy(restored) == (A_URL, None)
    started = await _restart(restored)
    assert started.settings.proxy_url == A_URL
    assert _proxy(started) == _rc23_proxy(restored) == (A_URL, None)


def _backup_and_restore(home: Path, restored: Path) -> bytes:
    """The archive's snapshot of the secret store."""
    backup_crypto.set_password(home, "correct horse battery staple")
    archive = home.with_suffix(".age")
    archive.write_bytes(b"".join(backup.iter_archive_bytes(home)))
    restore_archive(archive, restored, password=lambda: "correct horse battery staple")
    return (restored / "secrets.sqlite3").read_bytes()


async def test_a_backup_holds_the_credentials_only_with_their_address(tmp_path: Path) -> None:
    """Finding 5: no public copy in the archive, not even in a free page;
    the next start of this version writes it again from the row."""
    home, restored = tmp_path / "home", tmp_path / "restored"
    settings = _via(A_URL, tailscale_exit_node="home")
    given = {PROXY_PASSWORD_SECRET: "password-a", TAILSCALE_AUTH_KEY_SECRET: "tskey-home"}
    await _open(home).change(settings, given)
    SecretStore(home).put("api-key", "kept")
    with sqlite3.connect(home / "secrets.sqlite3") as conn:
        rows = conn.execute("SELECT name, ciphertext FROM secrets").fetchall()
    copies = {name: bytes(ciphertext) for name, ciphertext in rows if name in ROUTE_SECRETS}
    assert set(copies) == set(ROUTE_SECRETS)

    snapshot = _backup_and_restore(home, restored)
    assert not [name for name, ciphertext in copies.items() if ciphertext in snapshot]
    assert {i.name for i in SecretStore(restored).names()} == {"api-key"}
    assert _rc23(restored) == ((A_URL, None, None), ("home", None))
    assert SecretStore(restored).get("api-key") == "kept"

    started = await _restart(restored)
    assert _pairs(started) == _rc23(restored)
    assert _pairs(started) == ((A_URL, None, "password-a"), ("home", "tskey-home"))
    # The backup changed nothing in the home it was taken from.
    assert _rc23(home) == _pairs(started)


async def test_a_backup_of_an_rc23_home_keeps_its_only_password(tmp_path: Path) -> None:
    """There the secret is no copy: this version never started on it."""
    home, restored = tmp_path / "home", tmp_path / "restored"
    _write_config(home, SECTION_A)
    SecretStore(home).put(PROXY_PASSWORD_SECRET, "pw-a")
    _backup_and_restore(home, restored)
    assert _rc23(restored)[0] == (A_URL, "alice", "pw-a")
    assert _pairs(await _restart(restored))[0] == (A_URL, "alice", "pw-a")


class UnreadableAddons(FakeAddons):
    broken = False

    def route_components(self) -> list[Any]:
        if self.broken:
            raise OSError("disk I/O error")
        return super().route_components()


async def test_an_unreadable_add_on_list_costs_no_override(tmp_path: Path) -> None:
    """B8: a new password, and then a saved form, while the installed
    add-ons cannot be listed."""
    addons = UnreadableAddons([_addon("browser")])
    service = _open(tmp_path, addons)
    addons.provider = service
    settings = NetworkSettings(proxy_url=A_URL, overrides={"addon:browser": "proxy"})
    await service.change(settings, {PROXY_PASSWORD_SECRET: "password-a"})

    addons.broken = True
    await _enter(service, PROXY_PASSWORD_SECRET, "password-new")
    assert _section(tmp_path)["overrides"] == {"addon:browser": "proxy"}
    assert service.kind_for("addon:browser") == "proxy"
    config = service.gateway_config()
    assert config is not None and config["routes"] == {"addon-browser": "proxy"}
    async with _client(service, tmp_path) as http:
        form = await _form(http)
        assert form["overrides"] == {"addon:browser": "proxy"}
        form["overrides"]["hub"] = "proxy"
        assert (await http.put("/api/network", json=form)).status_code == 200
    assert _section(tmp_path)["overrides"] == {"addon:browser": "proxy", "hub": "proxy"}


async def test_only_a_settings_change_forgets_a_removed_add_on(tmp_path: Path) -> None:
    addons = FakeAddons([_addon("browser")])
    service = _open(tmp_path, addons)
    await service.change(NetworkSettings(proxy_url=A_URL, overrides={"addon:browser": "proxy"}))
    addons.components.clear()
    await _enter(service, PROXY_PASSWORD_SECRET, "password-a")
    assert _section(tmp_path)["overrides"] == {"addon:browser": "proxy"}
    await service.change(service.settings.model_copy(update={"route": "proxy"}))
    assert "overrides" not in _section(tmp_path)


async def test_a_person_s_own_staged_secret_is_never_touched(tmp_path: Path) -> None:
    """B9: ``<name>.staged`` is a legal name, and rc23 let anybody use it."""
    own = {f"{name}.staged": f"mine {name}" for name in (PROXY_PASSWORD_SECRET, "network-x")}
    store = SecretStore(tmp_path)
    for name, value in own.items():
        store.put(name, value)
    service = await _restart(tmp_path)
    await service.change(_via(A_URL), {PROXY_PASSWORD_SECRET: "password-a"})
    await service.change(_via(B_URL), {PROXY_PASSWORD_SECRET: "password-b"})
    await _enter(service, PROXY_PASSWORD_SECRET, None)
    await _restart(tmp_path)
    assert {name: SecretStore(tmp_path).get(name) for name in own} == own


# ---------------------------------------------- every write of every change


@dataclass
class Case:
    """A home, what happens on it, and whose each credential is."""

    prepare: Callable[[Path], Awaitable[None]]
    act: Callable[[NetworkRouteService], Awaitable[None]]
    #: What the route has after it all went through.
    after: Pairs
    #: What it has when it did not happen; ``None``: as :attr:`after`.
    before: Pairs | None = None
    #: Pairs only an earlier version made: not this version's to answer for
    #: until its first write.
    given: Pairs | None = None
    #: The credentials the owner is asked for again afterwards.
    asked: set[str] = field(default_factory=set)
    owned: set[tuple[str | None, ...]] = field(default_factory=set)

    def right(self, pairs: Pairs) -> bool:
        """Every credential belongs to the address it is paired with."""
        known = {p for whole in (self.before, self.after) if whole for p in whole} | self.owned
        return all(pair[-1] is None or pair in known for pair in pairs)


NOTHING = (None, None)


async def _saved_a(home: Path) -> None:
    given = {PROXY_PASSWORD_SECRET: "pw-a", TAILSCALE_AUTH_KEY_SECRET: "key-home"}
    settings = _via(A_URL, proxy_username="alice", tailscale_exit_node="home")
    await _open(home).change(settings, given)


A_PAIRS: Pairs = ((A_URL, "alice", "pw-a"), ("home", "key-home"))


def _save(
    fields: dict[str, Any] | None, given: dict[str, str | None]
) -> Callable[[NetworkRouteService], Awaitable[None]]:
    async def act(service: NetworkRouteService) -> None:
        new = None
        if fields is not None:
            new = NetworkSettings.model_validate({**service.settings.model_dump(), **fields})
        await service.change(new, given)

    return act


SAVES: dict[str, Case] = {
    "another-proxy": Case(
        _saved_a,
        _save({"proxy_url": B_URL}, {PROXY_PASSWORD_SECRET: "pw-b"}),
        ((B_URL, "alice", "pw-b"), ("home", "key-home")),
        A_PAIRS,
    ),
    "another-proxy-without-password": Case(
        _saved_a,
        _save({"proxy_url": B_URL, "proxy_username": None}, {PROXY_PASSWORD_SECRET: None}),
        ((B_URL, None, None), ("home", "key-home")),
        A_PAIRS,
    ),
    "both-addresses": Case(
        _saved_a,
        _save(
            {"proxy_username": "bob", "tailscale_exit_node": "office"},
            {PROXY_PASSWORD_SECRET: "pw-bob", TAILSCALE_AUTH_KEY_SECRET: "key-office"},
        ),
        ((A_URL, "bob", "pw-bob"), ("office", "key-office")),
        A_PAIRS,
    ),
    "password-and-override": Case(
        _saved_a,
        _save({"overrides": {"hub": "direct"}}, {PROXY_PASSWORD_SECRET: "pw-a2"}),
        ((A_URL, "alice", "pw-a2"), ("home", "key-home")),
        A_PAIRS,
    ),
    "password-only": Case(
        _saved_a,
        _save(None, {PROXY_PASSWORD_SECRET: "pw-a2"}),
        ((A_URL, "alice", "pw-a2"), ("home", "key-home")),
        A_PAIRS,
    ),
    "password-removed": Case(
        _saved_a,
        _save(None, {PROXY_PASSWORD_SECRET: None}),
        ((A_URL, "alice", None), ("home", "key-home")),
        A_PAIRS,
    ),
}


def _earlier(
    section: dict[str, Any],
    secrets: dict[str, str | None],
    *,
    saved: bool = False,
    first: Callable[[Path], Awaitable[None]] | None = None,
    files: Callable[[Path], None] | None = None,
) -> Callable[[Path], Awaitable[None]]:
    """A home an earlier version wrote: ``section`` and the public secrets
    as given, after this version ``saved`` A there or not."""

    async def prepare(home: Path) -> None:
        if saved:
            await _saved_a(home)
        if first is not None:
            await first(home)
        _write_config(home, section)
        store = SecretStore(home)
        for name, value in secrets.items():
            if value is None:
                store.delete(name)
            else:
                store.put(name, value)
        if files is not None:
            files(home)

    return prepare


KEY = "5a" * 32


def _id(value: str) -> str:
    message = b"palaia-route-credential:" + value.encode()
    return hmac.new(bytes.fromhex(KEY), message, hashlib.sha256).hexdigest()[:32]


def _entry(url: str, user: str | None, node: str | None, password: str) -> dict[str, Any]:
    address = hashlib.sha256(json.dumps([url, user, node]).encode("ascii")).hexdigest()
    return {address: {"proxy_password_id": _id(password)}}


def _ids(*entries: dict[str, Any], raw: bytes | None = None) -> Callable[[Path], None]:
    """The files of an rc24 test build."""

    def write(home: Path) -> None:
        (home / "network-route.key").write_text(KEY + "\n", encoding="ascii")
        merged = {k: v for entry in entries for k, v in entry.items()}
        data = json.dumps(merged).encode() if raw is None else raw
        if merged or raw is not None:
            (home / TEST_BUILD_IDS).write_bytes(data)

    return write


def _without_marks(home: Path) -> None:
    """Damage: how the last change ended is not recorded any more."""
    with sqlite3.connect(home / "secrets.sqlite3") as conn:
        assert conn.execute("DELETE FROM route_credential_changes").rowcount


async def _started_once(home: Path) -> None:
    """This version ran here and had no credential to store."""
    await _restart(home)


async def _start(service: NetworkRouteService) -> None:
    await service.settle()


SECTION_A = {"route": "proxy", "proxy_url": A_URL, "proxy_username": "alice"}
SECTION_A_HOME = {**SECTION_A, "tailscale_exit_node": "home"}
SECTION_B = {"route": "proxy", "proxy_url": B_URL}
STAGED = f"{PROXY_PASSWORD_SECRET}.staged"

PROXY = {PROXY_PASSWORD_SECRET}


def _asks(section: dict[str, Any], prepare: Callable[[Path], Awaitable[None]], left: str) -> Case:
    """A home on which an earlier version left ``left`` next to the address
    in ``section``: the address has no password, and the owner is asked."""
    url, user = section["proxy_url"], section.get("proxy_username")
    return Case(
        prepare,
        _start,
        ((url, user, None), NOTHING),
        given=((url, user, left), NOTHING),
        asked=PROXY,
    )


async def _saved_b(home: Path) -> None:
    await _open(home).change(_via(B_URL), {PROXY_PASSWORD_SECRET: "pw-b"})


STARTS: dict[str, Case] = {
    "rc23": Case(
        _earlier(SECTION_A, {PROXY_PASSWORD_SECRET: "pw-a"}),
        _start,
        ((A_URL, "alice", "pw-a"), NOTHING),
    ),
    # From here on this version had been there before: the table counts.
    "rc23-changed-only-the-address": Case(
        _earlier({**SECTION_B, "tailscale_exit_node": "home"}, {}, saved=True),
        _start,
        ((B_URL, None, None), ("home", "key-home")),
        given=((B_URL, None, "pw-a"), ("home", "key-home")),
        asked=PROXY,
    ),
    "rc23-changed-address-and-password": Case(
        _earlier(SECTION_B, {PROXY_PASSWORD_SECRET: "pw-b"}, saved=True),
        _start,
        ((B_URL, None, None), NOTHING),
        given=((B_URL, None, "pw-b"), (None, "key-home")),
        asked=PROXY,
    ),
    "rc23-changed-the-password": Case(
        _earlier(SECTION_A_HOME, {PROXY_PASSWORD_SECRET: "pw-a2"}, saved=True),
        _start,
        ((A_URL, "alice", None), ("home", "key-home")),
        given=((A_URL, "alice", "pw-a2"), ("home", "key-home")),
        asked=PROXY,
        owned={(A_URL, "alice", "pw-a")},
    ),
    "rc23-removed-the-password": Case(
        _earlier(SECTION_A_HOME, {PROXY_PASSWORD_SECRET: None}, saved=True),
        _start,
        ((A_URL, "alice", None), ("home", "key-home")),
        owned={(A_URL, "alice", "pw-a")},
    ),
    # rc24 review 2, finding 3: rc23 ended while it went from B to C, its
    # password already stored and its address not.
    "rc23-cut-off-on-its-way-to-c": replace(
        _asks(
            SECTION_B, _earlier(SECTION_B, {PROXY_PASSWORD_SECRET: "pw-c"}, first=_saved_b), "pw-c"
        ),
        owned={(B_URL, None, "pw-b")},
    ),
    # Two finished changes of rc23: C with its password, then only D.
    "rc23-went-to-c-and-then-to-d": _asks(
        {"route": "proxy", "proxy_url": D_URL},
        _earlier(
            {"route": "proxy", "proxy_url": D_URL}, {PROXY_PASSWORD_SECRET: "pw-c"}, first=_saved_b
        ),
        "pw-c",
    ),
    "rc23-stored-its-first-password-after-this-version": _asks(
        SECTION_A, _earlier(SECTION_A, {PROXY_PASSWORD_SECRET: "pw-?"}, first=_started_once), "pw-?"
    ),
    "damaged-marks-and-a-row-of-another-address": _asks(
        SECTION_A, _earlier(SECTION_A, {}, first=_saved_b, files=_without_marks), "pw-b"
    ),
    "damaged-marks": Case(
        _earlier(SECTION_A_HOME, {}, saved=True, files=_without_marks), _start, A_PAIRS
    ),
    # Nothing an rc24 test build left is taken over, whatever it recorded.
    "test-build": _asks(
        SECTION_A,
        _earlier(
            SECTION_A,
            {PROXY_PASSWORD_SECRET: "pw-a"},
            files=_ids(_entry(A_URL, "alice", None, "pw-a")),
        ),
        "pw-a",
    ),
    # Finding 3: saving B without a word about the password recorded A's as B's.
    "test-build-recorded-the-wrong-pair": _asks(
        SECTION_B,
        _earlier(
            SECTION_B,
            {PROXY_PASSWORD_SECRET: "pw-a"},
            files=_ids(_entry(B_URL, None, None, "pw-a")),
        ),
        "pw-a",
    ),
    "test-build-ids-in-config": _asks(
        SECTION_A,
        _earlier(
            {**SECTION_A, "proxy_password_id": _id("pw-a"), "tailscale_auth_key_id": "-"},
            {PROXY_PASSWORD_SECRET: "pw-a"},
            files=_ids(),
        ),
        "pw-a",
    ),
    "test-build-damaged-ids": _asks(
        SECTION_B,
        _earlier(
            SECTION_B,
            {PROXY_PASSWORD_SECRET: "pw-a", STAGED: "pw-b"},
            files=_ids(raw=b"{ not json"),
        ),
        "pw-a",
    ),
    "test-build-lost-ids": _asks(
        SECTION_B, _earlier(SECTION_B, {PROXY_PASSWORD_SECRET: "pw-a", STAGED: "pw-b"}), "pw-a"
    ),
}


@pytest.mark.parametrize("mode", ["error", "crash"])
@pytest.mark.parametrize("name", [*SAVES, *STARTS])
async def test_no_write_leaves_an_address_with_another_one_s_credential(
    tmp_path: Path, name: str, mode: str
) -> None:
    """The acceptance criterion. Every write of a save, and of the first
    start after an earlier version, is in turn the one that fails (the hub
    runs on) or the last one before the process ends; then rc23 reads the
    home, this version starts on it, and rc23 reads it again."""
    case = {**SAVES, **STARTS}[name]
    seen: list[Pairs] = []
    step = 0
    while True:
        home = tmp_path / str(step)
        await case.prepare(home)
        service = _open(home)
        if name in SAVES:
            await service.settle()
        with faults.installed(faults.Injector(fail_at=step, mode=mode)) as injector:
            try:
                await case.act(service)
            except (OSError, faults.Crash):
                pass
        where = f"step {step}: {injector.steps[-1:]}"
        if mode == "error":
            assert case.right(_pairs(service)), where
        assert case.right(_rc23(home)) or _rc23(home) == case.given, where
        if step:
            # What an earlier version left is put right by the first write.
            assert case.right(_rc23(home)), where
        staged = SecretStore(home).get(STAGED)

        started = await _restart(home)
        assert case.right(_pairs(started)), where
        assert _pairs(started) in (case.before, case.after), where
        assert _rc23(home) == _pairs(started), where
        assert set(_section(home)) <= RC23_FIELDS, where
        assert not (home / TEST_BUILD_IDS).exists(), where
        assert SecretStore(home).get(STAGED) == staged, where
        if _pairs(started) == case.after:
            assert {n for n in ROUTE_SECRETS if started.credential_asked(n)} == case.asked, where
        assert _pairs(await _restart(home)) == _pairs(started), where
        seen.append(_pairs(started))
        if len(injector.steps) <= step:
            break  # nothing failed any more: this one went through
        step += 1
    assert step >= 1
    assert seen[-1] == case.after
    assert seen[0] == (case.before or case.after)


async def test_the_page_is_told_to_ask_until_the_owner_has_answered(tmp_path: Path) -> None:
    """Finding 3: what rc23 stored after going back is entered again."""
    await _saved_a(tmp_path)
    SecretStore(tmp_path).put(PROXY_PASSWORD_SECRET, "pw-of-rc23")
    service = await _restart(tmp_path)
    async with _client(service, tmp_path) as http:
        seen = (await http.get("/api/network")).json()
        assert (seen["proxy_password_set"], seen["proxy_password_asked"]) == (False, True)
        assert (seen["tailscale_auth_key_set"], seen["tailscale_auth_key_asked"]) == (True, False)
        # A change of something else neither answers nor is held up.
        form = {**await _form(http), "overrides": {"hub": "direct"}}
        saved = await http.put("/api/network", json=form)
        assert saved.status_code == 200 and saved.json()["proxy_password_asked"] is True
        answer = {"revision": saved.json()["revision"], "value": "entered again"}
        assert (await http.put(SECRET_URL, json=answer)).status_code == 200
        seen = (await http.get("/api/network")).json()
        assert (seen["proxy_password_set"], seen["proxy_password_asked"]) == (True, False)
    assert _rc23(tmp_path) == _pairs(service)

    # "None" is an answer too.
    SecretStore(tmp_path).put(PROXY_PASSWORD_SECRET, "again from rc23")
    service = await _restart(tmp_path)
    assert service.credential_asked(PROXY_PASSWORD_SECRET)
    async with _client(service, tmp_path) as http:
        form = {**await _form(http), "no_proxy_password": True}
        assert (await http.put("/api/network", json=form)).json()["proxy_password_asked"] is False
    assert not (await _restart(tmp_path)).credential_asked(PROXY_PASSWORD_SECRET)


async def test_the_running_hub_keeps_the_pair_when_config_yaml_turns_unreadable(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """A failed write leaves unknown which address the file holds: then no
    earlier version finds a password there, and the route keeps its own."""
    from palaia_hub.modes import patch

    service = _open(tmp_path)
    await service.change(_via(A_URL), {PROXY_PASSWORD_SECRET: "password-a"})
    saved = (tmp_path / "config.yaml").read_text(encoding="utf-8")

    def torn(path: Path, *_args: Any) -> None:
        path.write_text("network: [", encoding="utf-8")
        raise OSError("I/O error")

    with monkeypatch.context() as patched:
        patched.setattr(patch, "replace_config_section", torn)
        with pytest.raises(OSError, match="I/O"):
            await service.change(_via(B_URL), {PROXY_PASSWORD_SECRET: "password-b"})
    assert _proxy(service) == (A_URL, "password-a")
    assert SecretStore(tmp_path).get(PROXY_PASSWORD_SECRET) is None
    (tmp_path / "config.yaml").write_text(saved, encoding="utf-8")
    await service.finish_if_needed()
    assert _rc23_proxy(tmp_path) == _proxy(service) == (A_URL, "password-a")


async def test_a_save_goes_on_when_its_caller_goes_away(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """A cancelled request leaves no half of a change in the running hub."""
    from palaia_hub.modes import patch

    service = _open(tmp_path)
    await service.change(_via(A_URL), {PROXY_PASSWORD_SECRET: "password-a"})
    real = patch.replace_config_section
    writing = asyncio.Event()
    loop = asyncio.get_running_loop()

    def announced(*args: Any) -> None:
        loop.call_soon_threadsafe(writing.set)
        real(*args)

    monkeypatch.setattr(patch, "replace_config_section", announced)
    save = asyncio.create_task(service.change(_via(B_URL), {PROXY_PASSWORD_SECRET: "password-b"}))
    await writing.wait()
    save.cancel()
    with pytest.raises(asyncio.CancelledError):
        await save
    await service.settle()  # waits for the change's lock
    assert _proxy(service) == _rc23_proxy(tmp_path) == (B_URL, "password-b")


async def test_a_shutdown_waits_for_a_change_being_stored(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """The secret store closes right after the route's shutdown: a change
    that is being stored gets through, and none begins after it."""
    service = _open(tmp_path)
    checking, go_on = threading.Event(), threading.Event()
    refuse = service._refuse_unclear_file

    def slow(section: str, target: NetworkSettings) -> None:
        checking.set()
        go_on.wait(10)
        refuse(section, target)

    monkeypatch.setattr(service, "_refuse_unclear_file", slow)
    first = asyncio.create_task(service.change(_via(A_URL), {PROXY_PASSWORD_SECRET: "password-a"}))
    await asyncio.to_thread(checking.wait, 10)
    second = asyncio.create_task(service.change(_via(B_URL), {PROXY_PASSWORD_SECRET: "password-b"}))
    closing = asyncio.create_task(NetworkRouteRuntime(service).aclose())
    await asyncio.sleep(0.05)
    assert not closing.done()
    go_on.set()
    await closing
    assert _rc23_proxy(tmp_path) == (A_URL, "password-a")
    await first
    with pytest.raises(asyncio.CancelledError):
        await second
    assert _rc23_proxy(tmp_path) == (A_URL, "password-a")


async def test_a_credential_that_cannot_be_decrypted_is_no_credential(tmp_path: Path) -> None:
    service = _open(tmp_path)
    await service.change(_via(A_URL), {PROXY_PASSWORD_SECRET: "password-a"})
    (tmp_path / "secrets.key").unlink()
    started = await _restart(tmp_path)
    assert _proxy(started) == (A_URL, None)
    await _enter(started, PROXY_PASSWORD_SECRET, "entered again")
    assert _proxy(await _restart(tmp_path)) == (A_URL, "entered again")
    assert _rc23_proxy(tmp_path) == (A_URL, "entered again")
