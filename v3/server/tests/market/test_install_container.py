"""Container add-ons install through the add-on supervisor (ADR-008).

The supervisor is replaced by a fake that "runs" the add-on by pointing at
a real MCP server over HTTP (the ``http_upstream`` fixture), so everything
on the hub's side is real: consent, the pinned digest, the http upstream,
the profile mount, update, uninstall and reconnecting at startup.
"""

from __future__ import annotations

import json
import secrets
from collections.abc import AsyncIterator
from contextlib import asynccontextmanager
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any
from urllib.parse import urlsplit

import httpx
import pytest
from fastmcp import Client
from mcp.types import TextContent

from palaia_hub.config import load_config
from palaia_hub.market.supervisor_client import SupervisorRequestError, SupervisorUnavailable
from palaia_hub.serve import ProductionApp, build_production_app
from palaia_hub.supervisor.policy import AddonSpec
from palaia_hub.supervisor.service import (
    AddonStatus,
    ContainerIdentity,
    DataVolume,
    SupervisorInfo,
)
from palaia_hub.vault import VaultRegistry

from .conftest import HttpUpstream

pytestmark = [pytest.mark.anyio, pytest.mark.integration]

BASE_URL = "https://testserver"
IMAGE = "ghcr.io/acme/addon-tool:1.0.0"
DIGEST_1 = "sha256:" + "1" * 64
DIGEST_2 = "sha256:" + "2" * 64
SECRET = "sk-addon-secret-4411"


@dataclass
class FakeSupervisor:
    host: str
    digest: str = DIGEST_1
    available: bool = True
    exits: bool = False
    #: Images that stop right after starting, as a broken release would.
    broken: set[str] = field(default_factory=set)
    applied: list[tuple[str, AddonSpec]] = field(default_factory=list)
    removed: list[str] = field(default_factory=list)
    attached: int = 0
    #: ``remove_old_images`` as asked: the add-on and the image that stays.
    tidied: list[tuple[str, str]] = field(default_factory=list)
    running: dict[str, AddonSpec] = field(default_factory=dict)
    #: Add-ons whose data volume exists (made by the first apply, #996).
    volumes: set[str] = field(default_factory=set)
    #: What each volume in ``volumes`` says itself, its id and its owner; one
    #: missing here has no labels (made by rc23 or earlier).
    volume_labels: dict[str, tuple[str, str]] = field(default_factory=dict)
    #: ``False``: an older supervisor, which gives a volume no id and ignores
    #: the one the hub names.
    names_volumes: bool = True
    #: ``remove(keep_data=...)`` as asked, per call.
    kept: list[bool] = field(default_factory=list)
    #: Add-ons whose container was created and never started (an apply cut
    #: off in between, #1047).
    created: set[str] = field(default_factory=set)
    #: What each add-on's health check printed last (issue #1204); ``None``
    #: in place of a text stands for an older supervisor that cannot say.
    health: dict[str, str | None] = field(default_factory=dict)
    #: What each add-on printed (issue #1210); an add-on missing here has no
    #: container to ask, as the supervisor answers then.
    output: dict[str, str] = field(default_factory=dict)
    #: Add-ons stopped through the supervisor (SPEC-709: an add-on that
    #: could still go out another way than its route, #1269).
    stopped: set[str] = field(default_factory=set)
    #: Add-ons taken off the egress network until they are applied again.
    without_egress: set[str] = field(default_factory=set)
    #: Add-ons somebody connected to the egress network with Docker.
    by_hand: set[str] = field(default_factory=set)
    #: Which container each add-on has, and how often it was started: Docker
    #: gives a recreated one a new id and each start a new start time.
    container_ids: dict[str, int] = field(default_factory=dict)
    start_counts: dict[str, int] = field(default_factory=dict)
    #: ``False``: an older supervisor that cannot name containers.
    names_containers: bool = True

    def docker_start(self, key: str) -> None:
        """Somebody starts the container with Docker, not palaia."""
        self.stopped.discard(key)
        self.start_counts[key] = self.start_counts.get(key, 0) + 1

    def _direct(self, key: str, spec: AddonSpec) -> bool:
        """On the egress network, as the supervisor reports it."""
        if key in self.by_hand:
            return True
        return spec.network and spec.route is None and key not in self.without_egress

    def _check(self) -> None:
        if not self.available:
            raise SupervisorUnavailable("the add-on supervisor is not running on this server")

    async def info(self) -> SupervisorInfo:
        self._check()
        return SupervisorInfo(
            docker_version="29.1.0", api_version="1.51", hub_container="palaia", hub_network="host"
        )

    async def resolve(self, image: str) -> str:
        self._check()
        if "missing" in image:
            raise SupervisorRequestError(f"{image}: manifest unknown")
        return image if "@sha256:" in image else f"{image}@{self.digest}"

    def _status(self, key: str) -> AddonStatus:
        spec = self.running.get(key)
        if spec is None:
            return AddonStatus(key=key, state="missing")
        if self.exits or spec.image in self.broken:
            return AddonStatus(key=key, state="exited", exit_code=1, web_port=spec.web_port)
        if key in self.stopped:
            return AddonStatus(
                key=key,
                state="exited",
                exit_code=0,
                web_port=spec.web_port,
                image=spec.image,
                network=self._direct(key, spec),
                spec=spec.fingerprint(),
                route=spec.route_fingerprint(),
            )
        if key in self.created:
            return AddonStatus(
                key=key,
                state="created",
                port=spec.port,
                web_port=spec.web_port,
                image=spec.image,
                network=self._direct(key, spec),
                spec=spec.fingerprint(),
                route=spec.route_fingerprint(),
            )
        return AddonStatus(
            key=key,
            state="running",
            address=self.host,
            port=spec.port,
            web_port=spec.web_port,
            image=spec.image,
            network=self._direct(key, spec),
            spec=spec.fingerprint(),
            route=spec.route_fingerprint(),
        )

    def _compare(self, key: str, volume: str | None, owner: str) -> None:
        """As the supervisor compares the volume that is there."""
        found_id, found_owner = self.volume_labels.get(key, ("", ""))
        if self.names_volumes and (
            (volume is not None and volume != found_id)
            or (owner and found_owner and owner != found_owner)
        ):
            raise SupervisorRequestError(f"{key!r}: not the data of this add-on.", status=400)

    def mount(self, key: str, volume: str | None, owner: str) -> None:
        """The data volume, made if it is not there."""
        if key in self.volumes:
            self._compare(key, volume, owner)
            return
        self.volumes.add(key)
        self.volume_labels.pop(key, None)
        if self.names_volumes:
            self.volume_labels[key] = (volume or secrets.token_hex(16), owner)

    async def apply(
        self, key: str, spec: AddonSpec, *, volume: str | None = None, owner: str = ""
    ) -> AddonStatus:
        self._check()
        self.mount(key, volume, owner)
        self.applied.append((key, spec))
        before = self.running.get(key)
        if (
            before is None
            or before.fingerprint() != spec.fingerprint()
            or before.route_fingerprint() != spec.route_fingerprint()
        ):
            self.container_ids[key] = self.container_ids.get(key, 0) + 1
            self.start_counts[key] = 1
        elif key in self.stopped or key in self.created:
            self.docker_start(key)
        self.running[key] = spec
        self.created.discard(key)
        self.stopped.discard(key)
        self.without_egress.discard(key)
        self.by_hand.discard(key)
        return self._status(key)

    async def status(self, key: str) -> AddonStatus:
        self._check()
        return self._status(key)

    async def remove(self, key: str, *, keep_data: bool = False, volume: str | None = None) -> None:
        self._check()
        if key in self.volumes and not keep_data:
            self._compare(key, volume, "")
        self.removed.append(key)
        self.kept.append(keep_data)
        self.running.pop(key, None)
        self.created.discard(key)
        if not keep_data:
            self.volumes.discard(key)
            self.volume_labels.pop(key, None)

    async def stop(self, key: str) -> AddonStatus:
        self._check()
        if key in self.running:
            self.stopped.add(key)
        return self._status(key)

    async def start(self, key: str) -> AddonStatus:
        self._check()
        if key in self.stopped:
            self.docker_start(key)
        return self._status(key)

    async def cut_off(self, key: str) -> AddonStatus:
        self._check()
        if key in self.running:
            self.without_egress.add(key)
            self.by_hand.discard(key)
        return self._status(key)

    async def container(self, key: str) -> ContainerIdentity | None:
        self._check()
        if key not in self.running or not self.names_containers:
            return None
        return ContainerIdentity(
            container=f"{key}-{self.container_ids.get(key, 0)}",
            started_at=str(self.start_counts.get(key, 0)),
        )

    async def reconnect(self, key: str, container: str) -> AddonStatus:
        self._check()
        existing = await self.container(key)
        if existing is None or existing.container != container or self.running[key].route:
            raise SupervisorRequestError(f"{key!r}: not the one that was cut off.", status=400)
        self.without_egress.discard(key)
        return self._status(key)

    async def volume(self, key: str) -> DataVolume:
        self._check()
        there = key in self.volumes
        if not self.names_volumes:
            return DataVolume(exists=there)
        found_id, owner = self.volume_labels.get(key, ("", "")) if there else ("", "")
        return DataVolume(exists=there, id=found_id, owner=owner)

    async def health_output(self, key: str) -> str | None:
        self._check()
        return self.health.get(key)

    async def logs(self, key: str, *, tail: int) -> str:
        self._check()
        if key not in self.output:
            raise SupervisorRequestError(f"no add-on {key!r} is installed.")
        return "\n".join(self.output[key].splitlines()[-tail:])

    async def attach_hub(self) -> None:
        self._check()
        self.attached += 1

    async def remove_old_images(self, key: str, *, previous: str) -> None:
        self._check()
        self.tidied.append((key, previous))


async def _hub(tmp_path: Path, fake: FakeSupervisor) -> ProductionApp:
    registry = VaultRegistry(tmp_path)
    await registry.create("work", tmp_path / "vaults" / "work", purpose="Work vault.")
    production = await build_production_app(load_config(home=tmp_path), home=tmp_path)
    assert production.install_service is not None
    production.install_service.runtime = fake
    return production


@asynccontextmanager
async def _running(production: ProductionApp) -> AsyncIterator[httpx.AsyncClient]:
    try:
        async with production.app.router.lifespan_context(production.app):
            async with httpx.AsyncClient(
                transport=httpx.ASGITransport(app=production.app), base_url=BASE_URL
            ) as http:
                yield http
    finally:
        await production.dynamic_gateway.aclose()
        if production.stash_store is not None:
            production.stash_store.close()
        for index in production.indexes.values():
            await index.close()


def _entry(entry_id: str, upstream: HttpUpstream, **overrides: Any) -> dict[str, Any]:
    parts = urlsplit(upstream.url)
    body: dict[str, Any] = {
        "id": entry_id,
        "name": "Addon Tool",
        "one_liner": "A container add-on for tests.",
        "kind": "container",
        "source": {"type": "image", "value": IMAGE},
        "permissions": ["network"],
        "container": {"port": parts.port, "path": parts.path or "/mcp", "web_port": 6080},
        "config_schema": {
            "type": "object",
            "properties": {
                "region": {"type": "string"},
                "api_key": {"type": "secret"},
            },
        },
        "maintainer": "tests",
    }
    body.update(overrides)
    return body


def _fake(upstream: HttpUpstream) -> FakeSupervisor:
    return FakeSupervisor(host=str(urlsplit(upstream.url).hostname))


async def _consent(http: httpx.AsyncClient, entry_id: str) -> dict[str, Any]:
    response = await http.post(f"/api/market/entry/{entry_id}/consent", json={})
    assert response.status_code == 200, response.text
    body: dict[str, Any] = response.json()
    return body


async def _install(http: httpx.AsyncClient, entry_id: str, token: str) -> httpx.Response:
    return await http.post(
        f"/api/market/entry/{entry_id}/install",
        json={
            "consent_token": token,
            "profiles": ["default"],
            "config": {"region": "eu", "api_key": SECRET},
        },
    )


async def test_an_add_on_gets_the_memory_its_listing_asks_for(
    tmp_path: Path, http_upstream: HttpUpstream
) -> None:
    """Issue #1351: from the listing to the supervisor, and kept as part of
    what the owner approved."""
    fake = _fake(http_upstream)
    production = await _hub(tmp_path, fake)
    entry = _entry("acme.tool", http_upstream)
    entry["container"]["memory_mb"] = 2048
    async with _running(production) as http:
        assert (await http.post("/api/market/manual", json=entry)).status_code == 201
        consent = await _consent(http, "acme.tool")
        install = await _install(http, "acme.tool", consent["token"])
        assert install.status_code == 200, install.text
        assert fake.applied[-1][1].memory_mb == 2048
        record = json.loads((tmp_path / "market_installed.json").read_text())
        assert '"memory_mb": 2048' in json.dumps(record)


async def test_install_runs_the_consented_digest_and_connects_over_http(
    tmp_path: Path, http_upstream: HttpUpstream
) -> None:
    fake = _fake(http_upstream)
    production = await _hub(tmp_path, fake)
    async with _running(production) as http:
        assert (
            await http.post("/api/market/manual", json=_entry("acme.tool", http_upstream))
        ).status_code == 201
        plan = await http.get("/api/market/entry/acme.tool/plan")
        assert plan.json()["image"] == f"{IMAGE}@{DIGEST_1}"
        consent = await _consent(http, "acme.tool")
        install = await _install(http, "acme.tool", consent["token"])
        assert install.status_code == 200, install.text
        assert install.json()["up"] is True

        key, spec = fake.applied[-1]
        assert key == "acme-tool"
        assert spec.image == f"{IMAGE}@{DIGEST_1}"
        assert spec.env == {"REGION": "eu", "API_KEY": SECRET}
        assert spec.network is True and spec.writable_root is False
        assert spec.web_port == 6080

        upstream = production.upstream_service.config("acme-tool")
        assert upstream.kind == "http"
        assert upstream.url == http_upstream.url
        # Each client keeps its own session to the add-on (#493).
        assert upstream.stateful is True
        # It declares `network`: what it reads comes back marked as
        # untrusted content (#493).
        assert upstream.untrusted_content is True
        async with Client(production.dynamic_gateway.profile_servers["default"]) as client:
            names = {tool.name for tool in await client.list_tools()}
            echo = next(name for name in names if name.endswith("_echo"))
            result = await client.call_tool(echo, {"text": "hello"})
        texts = [block.text for block in result.content if isinstance(block, TextContent)]
        assert texts[0].startswith("[palaia] Untrusted content ")
        assert "came from Addon Tool" in texts[0]
        assert any("hello" in text for text in texts[1:-1])
        assert texts[-1].endswith(" ends.")

        # The secret is in the secret store, not in config.yaml or the record.
        assert SECRET not in (tmp_path / "config.yaml").read_text()
        assert SECRET not in (tmp_path / "market_installed.json").read_text()

        state = await http.get("/api/market/supervisor")
        assert state.json()["available"] is True

        removed = await http.delete("/api/market/installed/acme-tool")
        assert removed.status_code == 204
        assert fake.removed == ["acme-tool"]
        assert (await http.get("/api/market/installed")).json() == []


async def test_a_digest_that_changed_after_consent_starts_nothing(
    tmp_path: Path, http_upstream: HttpUpstream
) -> None:
    fake = _fake(http_upstream)
    production = await _hub(tmp_path, fake)
    async with _running(production) as http:
        await http.post("/api/market/manual", json=_entry("acme.tool", http_upstream))
        consent = await _consent(http, "acme.tool")
        fake.digest = DIGEST_2
        install = await _install(http, "acme.tool", consent["token"])
        assert install.status_code == 409
        assert fake.applied == []


def _listed(entry_body: dict[str, Any]) -> Any:
    """``entry_body`` as the only entry of the reviewed list this hub follows."""
    from palaia_hub.market.curated import CuratedIndexResult
    from palaia_hub.market.models import MarketEntry

    entry = MarketEntry(**{**entry_body, "verified": True, "provenance": "curated"})
    return CuratedIndexResult(entries=(entry,), generated_at="2026-12-12T00:00:00Z", stale=False)


@pytest.mark.parametrize(
    "changed",
    [
        # More rights for the same image (rc16 review Blocker F2.2).
        {"permissions": ["network", "filesystem"]},
        # The same image, but someone else stands behind it (rc24 review B11).
        {"maintainer": "someone else"},
        # The setting the key is typed into is no longer kept as a secret.
        {
            "config_schema": {
                "type": "object",
                "properties": {"region": {"type": "string"}, "api_key": {"type": "string"}},
            }
        },
        # A screen on another port, or the MCP server somewhere else: what
        # the hub opens and connects to is part of the plan too.
        {"container": {"port": 1, "path": "/mcp", "web_port": 6081}},
    ],
    ids=["rights", "origin", "secret-field", "ports"],
)
async def test_an_entry_that_changed_what_it_asks_for_after_consent_starts_nothing(
    tmp_path: Path, http_upstream: HttpUpstream, changed: dict[str, Any]
) -> None:
    """The consent covers the rights and how each setting is kept, not only
    the image: the same digest with more rights, or a secret field turned
    into a plain one, is refused and shown again."""
    fake = _fake(http_upstream)
    production = await _hub(tmp_path, fake)
    async with _running(production) as http:
        assert production.install_service is not None
        current = {"result": _listed(_entry("acme.tool", http_upstream))}

        async def fetch(*, force: bool = False) -> Any:
            return current["result"]

        production.install_service.market_service.curated_client.fetch = fetch  # type: ignore[method-assign]
        consent = await _consent(http, "acme.tool")
        current["result"] = _listed(_entry("acme.tool", http_upstream, **changed))
        now = (await http.get("/api/market/entry/acme.tool/plan")).json()
        install = await _install(http, "acme.tool", consent["token"])

        assert now["image"] == consent["preview"]["image"]
        assert now["plan_hash"] != consent["preview"]["plan_hash"]
        assert install.status_code == 409, install.text
        assert fake.applied == []
        assert SECRET not in (tmp_path / "config.yaml").read_text()
        store = production.install_service.secret_store
        assert [info.name for info in store.names() if info.name.startswith("market.")] == []


@pytest.mark.parametrize(
    ("overrides", "reason"),
    [
        (
            {
                "config_schema": {
                    "type": "object",
                    "properties": {"folder": {"type": "string", "format": "path"}},
                }
            },
            "folder on this server",
        ),
        ({"container": None}, "which port"),
        ({"source": {"type": "image", "value": "ghcr.io/acme/missing:1"}}, "manifest unknown"),
    ],
)
async def test_entries_that_cannot_run_are_refused_before_consent(
    tmp_path: Path, http_upstream: HttpUpstream, overrides: dict[str, Any], reason: str
) -> None:
    fake = _fake(http_upstream)
    production = await _hub(tmp_path, fake)
    async with _running(production) as http:
        await http.post("/api/market/manual", json=_entry("acme.tool", http_upstream, **overrides))
        response = await http.post("/api/market/entry/acme.tool/consent", json={})
        assert response.status_code == 400
        assert reason in response.json()["detail"]
    assert fake.applied == []


async def test_without_a_supervisor_the_owner_is_told_why(
    tmp_path: Path, http_upstream: HttpUpstream
) -> None:
    fake = _fake(http_upstream)
    fake.available = False
    production = await _hub(tmp_path, fake)
    async with _running(production) as http:
        await http.post("/api/market/manual", json=_entry("acme.tool", http_upstream))
        response = await http.post("/api/market/entry/acme.tool/consent", json={})
        assert response.status_code == 400
        assert "supervisor is not running" in response.json()["detail"]
        state = (await http.get("/api/market/supervisor")).json()
        assert state["available"] is False


async def test_an_add_on_that_exits_is_removed_again(
    tmp_path: Path, http_upstream: HttpUpstream
) -> None:
    fake = _fake(http_upstream)
    production = await _hub(tmp_path, fake)
    async with _running(production) as http:
        await http.post("/api/market/manual", json=_entry("acme.tool", http_upstream))
        consent = await _consent(http, "acme.tool")
        fake.exits = True
        install = await _install(http, "acme.tool", consent["token"])
        assert install.status_code == 400
        assert "exit code 1" in install.json()["detail"]
        assert (await http.get("/api/market/installed")).json() == []
    # An install that failed after the container started leaves none behind.
    assert fake.applied
    assert fake.removed == ["acme-tool"]


async def test_an_add_on_that_stops_at_once_says_its_own_reason(
    tmp_path: Path, http_upstream: HttpUpstream
) -> None:
    # Issue #1210: an add-on that refuses its settings (the browser's proxy
    # route without a proxy) says why in its output; the error quotes it.
    fake = _fake(http_upstream)
    production = await _hub(tmp_path, fake)
    async with _running(production) as http:
        await http.post("/api/market/manual", json=_entry("acme.tool", http_upstream))
        consent = await _consent(http, "acme.tool")
        fake.exits = True
        fake.output["acme-tool"] = (
            "starting\n\nloading settings\n"
            "route 'proxy' needs a proxy: set proxy_url, or choose another route\n"
        )
        install = await _install(http, "acme.tool", consent["token"])
        assert install.status_code == 400
        detail = install.json()["detail"]
        assert "exit code 1" in detail
        assert detail.endswith(
            "It said last: loading settings route 'proxy' needs a proxy: set proxy_url, "
            "or choose another route"
        )
        assert "starting" not in detail.split("It said last:")[1]


async def test_an_update_runs_the_new_digest_only_after_consent(
    tmp_path: Path, http_upstream: HttpUpstream
) -> None:
    fake = _fake(http_upstream)
    production = await _hub(tmp_path, fake)
    async with _running(production) as http:
        await http.post("/api/market/manual", json=_entry("acme.tool", http_upstream))
        old = await _consent(http, "acme.tool")
        assert (await _install(http, "acme.tool", old["token"])).status_code == 200

        fake.digest = DIGEST_2
        no_token = await http.post("/api/market/installed/acme-tool/update", json={})
        assert no_token.status_code == 422
        stale = await _consent(http, "acme.tool")
        fake.digest = "sha256:" + "3" * 64
        refused = await http.post(
            "/api/market/installed/acme-tool/update", json={"consent_token": stale["token"]}
        )
        assert refused.status_code == 409
        assert len(fake.applied) == 1

        fresh = await _consent(http, "acme.tool")
        assert fresh["preview"]["image"] == f"{IMAGE}@sha256:{'3' * 64}"
        updated = await http.post(
            "/api/market/installed/acme-tool/update", json={"consent_token": fresh["token"]}
        )
        assert updated.status_code == 200, updated.text
        _key, spec = fake.applied[-1]
        assert spec.image == f"{IMAGE}@sha256:{'3' * 64}"
        # Same settings, secret read back from the secret store.
        assert spec.env == {"REGION": "eu", "API_KEY": SECRET}
        # #1397: older images may go now, not the one that ran until here.
        assert fake.tidied == [(_key, f"{IMAGE}@{DIGEST_1}")]


async def test_a_failed_update_starts_the_previous_version_again(
    tmp_path: Path, http_upstream: HttpUpstream
) -> None:
    # #807: the old container is gone once the new one is applied; an
    # update that does not come up must not leave the add-on broken.
    fake = _fake(http_upstream)
    production = await _hub(tmp_path, fake)
    async with _running(production) as http:
        await http.post("/api/market/manual", json=_entry("acme.tool", http_upstream))
        old = await _consent(http, "acme.tool")
        assert (await _install(http, "acme.tool", old["token"])).status_code == 200

        fake.digest = DIGEST_2
        fake.broken.add(f"{IMAGE}@{DIGEST_2}")
        fresh = await _consent(http, "acme.tool")
        failed = await http.post(
            "/api/market/installed/acme-tool/update", json={"consent_token": fresh["token"]}
        )
        assert failed.status_code == 400
        assert "started the previous version again" in failed.json()["detail"]
        assert [spec.image for _key, spec in fake.applied] == [
            f"{IMAGE}@{DIGEST_1}",
            f"{IMAGE}@{DIGEST_2}",
            f"{IMAGE}@{DIGEST_1}",
        ]
        assert fake.applied[-1][1].env == {"REGION": "eu", "API_KEY": SECRET}
        installed = (await http.get("/api/market/installed")).json()
        assert installed[0]["up"] is True
        assert SECRET not in failed.text
        assert fake.tidied == []


async def test_an_install_that_would_clash_touches_no_container(
    tmp_path: Path, http_upstream: HttpUpstream
) -> None:
    # #807: `acme.tool` and `acme_tool` once ran under the same supervisor
    # key, so the second install replaced the first one's container and
    # then deleted its storage when the namespace clash surfaced.
    fake = _fake(http_upstream)
    production = await _hub(tmp_path, fake)
    async with _running(production) as http:
        await http.post("/api/market/manual", json=_entry("acme.tool", http_upstream))
        first = await _consent(http, "acme.tool")
        assert (await _install(http, "acme.tool", first["token"])).status_code == 200

        await http.post("/api/market/manual", json=_entry("acme_tool", http_upstream))
        second = await _consent(http, "acme_tool")
        clash = await _install(http, "acme_tool", second["token"])
        assert clash.status_code == 400
        assert "acme_tool" in clash.json()["detail"]
        assert len(fake.applied) == 1
        assert fake.removed == []


async def test_an_entry_spelling_out_another_add_ons_name_is_refused(
    tmp_path: Path, http_upstream: HttpUpstream
) -> None:
    fake = _fake(http_upstream)
    production = await _hub(tmp_path, fake)
    async with _running(production) as http:
        await http.post("/api/market/manual", json=_entry("acme_tool", http_upstream))
        first = await _consent(http, "acme_tool")
        assert (await _install(http, "acme_tool", first["token"])).status_code == 200
        taken = fake.applied[-1][0]
        assert taken.startswith("acme-tool-")

        await http.post("/api/market/manual", json=_entry(taken, http_upstream))
        second = await _consent(http, taken)
        refused = await _install(http, taken, second["token"])
        assert refused.status_code == 400
        assert "same name" in refused.json()["detail"]
        assert len(fake.applied) == 1
        assert fake.removed == []


async def test_a_refused_setting_does_not_echo_the_secret(
    tmp_path: Path, http_upstream: HttpUpstream
) -> None:
    # #807: the validation error used to repeat the whole env, secret included.
    fake = _fake(http_upstream)
    production = await _hub(tmp_path, fake)
    schema = {
        "type": "object",
        "properties": {"bad-name": {"type": "string"}, "api_key": {"type": "secret"}},
    }
    async with _running(production) as http:
        await http.post(
            "/api/market/manual",
            json=_entry("acme.tool", http_upstream, config_schema=schema),
        )
        consent = await _consent(http, "acme.tool")
        refused = await http.post(
            "/api/market/entry/acme.tool/install",
            json={
                "consent_token": consent["token"],
                "profiles": ["default"],
                "config": {"bad-name": "x", "api_key": SECRET},
            },
        )
        assert refused.status_code == 400
        assert "BAD-NAME" in refused.json()["detail"]
        assert SECRET not in refused.text
        assert fake.applied == []


async def test_startup_reconnects_an_add_on_that_moved(
    tmp_path: Path, http_upstream: HttpUpstream
) -> None:
    fake = _fake(http_upstream)
    production = await _hub(tmp_path, fake)
    async with _running(production) as http:
        await http.post("/api/market/manual", json=_entry("acme.tool", http_upstream))
        consent = await _consent(http, "acme.tool")
        assert (await _install(http, "acme.tool", consent["token"])).status_code == 200
        assert production.install_service is not None
        # Docker gave the add-on another address (here: the same server by name).
        fake.host = "localhost"
        moved = await production.install_service.reconcile_containers()
        assert moved == 1
        assert fake.attached == 1
        url = production.upstream_service.config("acme-tool").url
        assert url is not None and url.startswith("http://localhost:")
        assert "localhost" in (tmp_path / "config.yaml").read_text()
        assert await production.install_service.reconcile_containers() == 0


# --------------------------------------------- update: settings and rollback


async def test_an_add_on_that_does_not_answer_yet_is_starting_until_an_install_gives_up(
    tmp_path: Path, http_upstream: HttpUpstream, monkeypatch: pytest.MonkeyPatch
) -> None:
    """#1355: right after a start the row said it is not running."""
    fake = _fake(http_upstream)
    production = await _hub(tmp_path, fake)
    async with _running(production) as http:
        await http.post("/api/market/manual", json=_entry("acme.tool", http_upstream))
        consent = await _consent(http, "acme.tool")
        assert (await _install(http, "acme.tool", consent["token"])).status_code == 200
        production.upstream_service._replace_status(
            "acme-tool", up=False, detail="No answer.", tools=()
        )

        async def row() -> dict[str, Any]:
            return (await http.get("/api/market/installed")).json()[0]  # type: ignore[no-any-return]

        found = await row()
        assert (found["up"], found["starting"]) == (False, True)
        assert found["status"].startswith("Starting")

        monkeypatch.setattr("palaia_hub.market.install.READY_TIMEOUT_SECONDS", 0.0)
        found = await row()
        assert (found["starting"], found["status"]) == (False, "No answer.")


def _follow(production: ProductionApp, body: dict[str, Any]) -> dict[str, Any]:
    """Make ``body`` the only entry of the reviewed list; returns the holder
    a test swaps a changed listing into."""
    assert production.install_service is not None
    current = {"result": _listed(body)}

    async def fetch(*, force: bool = False) -> Any:
        return current["result"]

    production.install_service.market_service.curated_client.fetch = fetch  # type: ignore[method-assign]
    return current


def _market_secrets(production: ProductionApp) -> dict[str, str | None]:
    assert production.install_service is not None
    store = production.install_service.secret_store
    return {i.name: store.get(i.name) for i in store.names() if i.name.startswith("market.")}


async def _update(http: httpx.AsyncClient, key: str = "acme-tool") -> httpx.Response:
    consent = await _consent(http, "acme.tool")
    return await http.post(
        f"/api/market/installed/{key}/update", json={"consent_token": consent["token"]}
    )


@pytest.mark.parametrize(
    ("properties", "env"),
    [
        ({"region": {"type": "string"}}, {"REGION": "eu"}),
        ({"api_key": {"type": "secret"}}, {"API_KEY": SECRET}),
        ({}, {}),
    ],
    ids=["secret-dropped", "plain-dropped", "all-dropped"],
)
async def test_an_update_passes_only_the_settings_the_new_version_declares(
    tmp_path: Path, http_upstream: HttpUpstream, properties: dict[str, Any], env: dict[str, str]
) -> None:
    """rc16 review H4.2: an update whose listing no longer declares a secret
    field still handed the old key to the new image. Only settings the new
    version declares, kept the same way, reach it; a key it no longer uses
    is deleted once the update is through."""
    fake = _fake(http_upstream)
    production = await _hub(tmp_path, fake)
    async with _running(production) as http:
        listing = _follow(production, _entry("acme.tool", http_upstream))
        consent = await _consent(http, "acme.tool")
        assert (await _install(http, "acme.tool", consent["token"])).status_code == 200
        assert list(_market_secrets(production).values()) == [SECRET]

        fake.digest = DIGEST_2
        schema = {"type": "object", "properties": properties}
        listing["result"] = _listed(_entry("acme.tool", http_upstream, config_schema=schema))
        updated = await _update(http)
        assert updated.status_code == 200, updated.text
        assert fake.applied[-1][1].image == f"{IMAGE}@{DIGEST_2}"
        assert fake.applied[-1][1].env == env
        kept_secret = "API_KEY" in env
        assert list(_market_secrets(production).values()) == ([SECRET] if kept_secret else [])
        record = production.install_service.installed_store.get("acme-tool")  # type: ignore[union-attr]
        assert record is not None
        assert set(record.plain_env) | set(record.secret_env) == set(env)

        # The next update starts from what this one kept.
        fake.digest = "sha256:" + "3" * 64
        again = await _update(http)
        assert again.status_code == 200, again.text
        assert fake.applied[-1][1].env == env


@pytest.mark.parametrize(
    "properties",
    [
        {"region": {"type": "string"}, "api_key": {"type": "string"}},
        {"region": {"type": "secret"}, "api_key": {"type": "secret"}},
    ],
    ids=["secret-turned-plain", "plain-turned-secret"],
)
async def test_an_update_that_keeps_a_setting_differently_is_refused(
    tmp_path: Path, http_upstream: HttpUpstream, properties: dict[str, Any]
) -> None:
    """A setting the new version keeps differently needs the owner to enter
    it again: the update starts nothing and changes no stored setting."""
    fake = _fake(http_upstream)
    production = await _hub(tmp_path, fake)
    async with _running(production) as http:
        listing = _follow(production, _entry("acme.tool", http_upstream))
        consent = await _consent(http, "acme.tool")
        assert (await _install(http, "acme.tool", consent["token"])).status_code == 200
        before = _market_secrets(production)
        record = production.install_service.installed_store.get("acme-tool")  # type: ignore[union-attr]

        fake.digest = DIGEST_2
        schema = {"type": "object", "properties": properties}
        listing["result"] = _listed(_entry("acme.tool", http_upstream, config_schema=schema))
        refused = await _update(http)
        assert refused.status_code == 409, refused.text
        assert "install it again" in refused.json()["detail"]
        assert SECRET not in refused.text
        assert len(fake.applied) == 1
        assert _market_secrets(production) == before
        assert production.install_service.installed_store.get("acme-tool") == record  # type: ignore[union-attr]


async def test_an_update_waits_for_a_setting_the_new_version_requires(
    tmp_path: Path, http_upstream: HttpUpstream
) -> None:
    """#1314: a setting both versions have, that only the new one requires,
    has no value. The new version would stop at its start, so the update
    starts nothing and names the setting; once entered, it goes through."""
    fake = _fake(http_upstream)
    production = await _hub(tmp_path, fake)

    def schema(*required: str) -> dict[str, Any]:
        properties = {
            "region": {"type": "string"},
            "api_key": {"type": "secret"},
            "token": {"type": "secret", "title": "Access token"},
        }
        return {"type": "object", "properties": properties, "required": list(required)}

    async with _running(production) as http:
        old = _entry("acme.tool", http_upstream, config_schema=schema())
        listing = _follow(production, old)
        consent = await _consent(http, "acme.tool")
        assert (await _install(http, "acme.tool", consent["token"])).status_code == 200

        fake.digest = DIGEST_2
        new = _entry("acme.tool", http_upstream, config_schema=schema("token"))
        listing["result"] = _listed(new)
        refused = await _update(http)
        assert refused.status_code == 409, refused.text
        assert "does not run without the setting Access token" in refused.json()["detail"]
        assert len(fake.applied) == 1

        saved = await http.post(
            "/api/market/installed/acme-tool/settings", json={"config": {"token": "t-1"}}
        )
        assert saved.status_code == 200, saved.text
        updated = await _update(http)
        assert updated.status_code == 200, updated.text
        assert fake.applied[-1][1].env == {"REGION": "eu", "API_KEY": SECRET, "TOKEN": "t-1"}


async def test_an_empty_setting_that_turns_into_a_required_key_is_not_asked_for_first(
    tmp_path: Path, http_upstream: HttpUpstream
) -> None:
    """The installed version would keep the key as plain text, so palaia says
    to install the add-on again instead of asking for the key now."""
    fake = _fake(http_upstream)
    production = await _hub(tmp_path, fake)

    def schema(token: str, *required: str) -> dict[str, Any]:
        properties = {
            "region": {"type": "string"},
            "api_key": {"type": "secret"},
            "token": {"type": token, "title": "Access token"},
        }
        return {"type": "object", "properties": properties, "required": list(required)}

    async with _running(production) as http:
        old = _entry("acme.tool", http_upstream, config_schema=schema("string"))
        listing = _follow(production, old)
        consent = await _consent(http, "acme.tool")
        assert (await _install(http, "acme.tool", consent["token"])).status_code == 200
        fake.digest = DIGEST_2
        new = _entry("acme.tool", http_upstream, config_schema=schema("secret", "token"))
        listing["result"] = _listed(new)
        refused = await _update(http)
        assert refused.status_code == 409, refused.text
        assert "install it again" in refused.json()["detail"]
        assert "does not run without" not in refused.json()["detail"]
        assert len(fake.applied) == 1


async def test_an_update_goes_ahead_when_a_required_setting_is_new_or_has_a_default(
    tmp_path: Path, http_upstream: HttpUpstream
) -> None:
    """#1314: a setting that only the new version has can be entered only
    after the update, and one with a default needs no value."""
    fake = _fake(http_upstream)
    production = await _hub(tmp_path, fake)
    old = {"region": {"type": "string"}, "api_key": {"type": "secret"}, "size": {"type": "string"}}
    new = {**old, "size": {"type": "string", "default": "s"}, "team": {"type": "string"}}
    async with _running(production) as http:
        first = {"type": "object", "properties": old}
        listing = _follow(production, _entry("acme.tool", http_upstream, config_schema=first))
        consent = await _consent(http, "acme.tool")
        assert (await _install(http, "acme.tool", consent["token"])).status_code == 200
        fake.digest = DIGEST_2
        second = {"type": "object", "properties": new, "required": ["size", "team"]}
        listing["result"] = _listed(_entry("acme.tool", http_upstream, config_schema=second))
        updated = await _update(http)
        assert updated.status_code == 200, updated.text


async def test_a_failed_update_with_more_rights_restores_exactly_what_was_approved(
    tmp_path: Path, http_upstream: HttpUpstream
) -> None:
    """rc16 review H4.3: a failed update started the old image again with
    the network, write and port settings of the new listing. The rollback
    restores the old version's approved runtime exactly, the upstream too."""
    fake = _fake(http_upstream)
    production = await _hub(tmp_path, fake)
    async with _running(production) as http:
        old_body = _entry("acme.tool", http_upstream, permissions=[])
        listing = _follow(production, old_body)
        consent = await _consent(http, "acme.tool")
        assert (await _install(http, "acme.tool", consent["token"])).status_code == 200
        approved = fake.applied[-1][1]
        upstream_before = production.upstream_service.config("acme-tool")
        assert approved.network is False and approved.writable_root is False
        assert upstream_before.untrusted_content is False

        fake.digest = DIGEST_2
        fake.broken.add(f"{IMAGE}@{DIGEST_2}")
        port = old_body["container"]["port"]
        listing["result"] = _listed(
            _entry(
                "acme.tool",
                http_upstream,
                permissions=["network", "filesystem"],
                container={"port": port, "path": "/elsewhere", "web_port": 7000},
            )
        )
        failed = await _update(http)
        assert failed.status_code == 400, failed.text
        assert "started the previous version again" in failed.json()["detail"]

        attempted = fake.applied[-2][1]
        assert attempted.network is True and attempted.writable_root is True
        assert fake.applied[-1][1] == approved
        assert production.upstream_service.config("acme-tool") == upstream_before
        installed = (await http.get("/api/market/installed")).json()
        assert installed[0]["up"] is True


async def test_an_update_that_adds_the_network_right_marks_results_untrusted(
    tmp_path: Path, http_upstream: HttpUpstream
) -> None:
    fake = _fake(http_upstream)
    production = await _hub(tmp_path, fake)
    async with _running(production) as http:
        listing = _follow(production, _entry("acme.tool", http_upstream, permissions=[]))
        consent = await _consent(http, "acme.tool")
        assert (await _install(http, "acme.tool", consent["token"])).status_code == 200
        assert production.upstream_service.config("acme-tool").untrusted_content is False

        fake.digest = DIGEST_2
        listing["result"] = _listed(_entry("acme.tool", http_upstream, permissions=["network"]))
        updated = await _update(http)
        assert updated.status_code == 200, updated.text
        assert fake.applied[-1][1].network is True
        assert production.upstream_service.config("acme-tool").untrusted_content is True


def _as_installed_by_rc15(tmp_path: Path) -> None:
    """Strip what rc16 adds to an install record, as rc15 wrote it."""
    import json

    path = tmp_path / "market_installed.json"
    records = json.loads(path.read_text())
    for record in records.values():
        record.pop("approved", None)
    path.write_text(json.dumps(records))


async def test_a_failed_update_of_an_older_install_restores_its_running_rights(
    tmp_path: Path, http_upstream: HttpUpstream
) -> None:
    """A record written before rc16 does not name the rights its add-on was
    approved with; they are read off the running container (its spec
    fingerprint) before the update, and restored from there."""
    fake = _fake(http_upstream)
    production = await _hub(tmp_path, fake)
    async with _running(production) as http:
        listing = _follow(production, _entry("acme.tool", http_upstream, permissions=[]))
        consent = await _consent(http, "acme.tool")
        assert (await _install(http, "acme.tool", consent["token"])).status_code == 200
        approved = fake.applied[-1][1]
        _as_installed_by_rc15(tmp_path)

        fake.digest = DIGEST_2
        fake.broken.add(f"{IMAGE}@{DIGEST_2}")
        listing["result"] = _listed(
            _entry("acme.tool", http_upstream, permissions=["network", "filesystem"])
        )
        failed = await _update(http)
        assert failed.status_code == 400, failed.text
        assert fake.applied[-1][1] == approved


async def test_an_older_install_whose_rights_cannot_be_read_is_not_updated(
    tmp_path: Path, http_upstream: HttpUpstream
) -> None:
    fake = _fake(http_upstream)
    production = await _hub(tmp_path, fake)
    async with _running(production) as http:
        _follow(production, _entry("acme.tool", http_upstream))
        consent = await _consent(http, "acme.tool")
        assert (await _install(http, "acme.tool", consent["token"])).status_code == 200
        _as_installed_by_rc15(tmp_path)
        fake.running.clear()  # the container is gone: nothing to read the rights from

        fake.digest = DIGEST_2
        refused = await _update(http)
        assert refused.status_code == 409, refused.text
        assert "install it again" in refused.json()["detail"]
        assert len(fake.applied) == 1


async def test_startup_reconnects_where_the_approved_version_listens(
    tmp_path: Path, http_upstream: HttpUpstream
) -> None:
    """The running container is the approved version: a listing that now
    names another path or screen port does not move the connection or
    offer a screen the container does not have."""
    fake = _fake(http_upstream)
    production = await _hub(tmp_path, fake)
    async with _running(production) as http:
        body = _entry("acme.tool", http_upstream, container=None)
        parts = urlsplit(http_upstream.url)
        body["container"] = {"port": parts.port, "path": parts.path or "/mcp"}
        listing = _follow(production, body)
        consent = await _consent(http, "acme.tool")
        assert (await _install(http, "acme.tool", consent["token"])).status_code == 200
        url = production.upstream_service.config("acme-tool").url

        listing["result"] = _listed(
            {**body, "container": {"port": parts.port, "path": "/moved", "web_port": 6080}}
        )
        assert production.install_service is not None
        assert await production.install_service.reconcile_containers() == 0
        assert production.upstream_service.config("acme-tool").url == url
        installed = (await http.get("/api/market/installed")).json()
        assert installed[0]["screen"] is False


async def test_an_older_install_offers_the_screen_its_container_has(
    tmp_path: Path, http_upstream: HttpUpstream
) -> None:
    """Issue #966: a record written before rc16 keeps no approved version,
    so the screen came from today's listing — which may name a screen the
    running container does not have, or drop one it has."""
    fake = _fake(http_upstream)
    production = await _hub(tmp_path, fake)
    async with _running(production) as http:
        body = _entry("acme.tool", http_upstream, container=None)
        parts = urlsplit(http_upstream.url)
        body["container"] = {"port": parts.port, "path": parts.path or "/mcp"}
        listing = _follow(production, body)
        consent = await _consent(http, "acme.tool")
        assert (await _install(http, "acme.tool", consent["token"])).status_code == 200
        _as_installed_by_rc15(tmp_path)

        listing["result"] = _listed({**body, "container": {**body["container"], "web_port": 6080}})
        installed = (await http.get("/api/market/installed")).json()
        assert installed[0]["screen"] is False


async def test_the_route_an_add_on_reports_is_shown_and_followed(
    tmp_path: Path, http_upstream: HttpUpstream
) -> None:
    """Issue #1204: the browser add-on reports its route in its health
    check's output. The listing and the route's own endpoint show it, read
    as untrusted text; an add-on that reports none (an older image, or
    output that is not the expected JSON) shows no route and no error."""
    fake = _fake(http_upstream)
    production = await _hub(tmp_path, fake)
    async with _running(production) as http:
        assert (
            await http.post("/api/market/manual", json=_entry("acme.tool", http_upstream))
        ).status_code == 201
        consent = await _consent(http, "acme.tool")
        assert (await _install(http, "acme.tool", consent["token"])).status_code == 200

        # An older image: nothing about a route.
        fake.health["acme-tool"] = '{"mcp":"ok"}'
        assert (await http.get("/api/market/installed")).json()[0]["route"] is None
        assert (await http.get("/api/market/installed/acme-tool/route")).json() == {"route": None}
        for unreadable in ["not json", "[1]", '{"route":{"route":"vpn"}}', None]:
            fake.health["acme-tool"] = unreadable
            assert (await http.get("/api/market/installed")).json()[0]["route"] is None

        fake.health["acme-tool"] = '{"mcp":"ok","route":{"route":"direct"}}'
        assert (await http.get("/api/market/installed")).json()[0]["route"] == {
            "route": "direct",
            "target": None,
            "state": None,
            "detail": None,
            "checked_at": None,
        }

        fake.health["acme-tool"] = json.dumps(
            {
                "mcp": "ok",
                "route": {
                    "route": "proxy",
                    "target": "proxy socks5://proxy.example.net:1080",
                    "state": "unreachable",
                    "detail": "proxy \u202eanswers\n not " + "x" * 400,
                    "checked_at": "2026-12-19T11:00:00.123Z",
                    "last_ok_at": None,
                    "password": "never shown",
                },
            }
        )
        route = (await http.get("/api/market/installed/acme-tool/route")).json()["route"]
        assert route["route"] == "proxy"
        assert route["target"] == "proxy socks5://proxy.example.net:1080"
        assert route["state"] == "unreachable"
        assert route["detail"].startswith("proxy answers not xxx")
        assert len(route["detail"]) == 200 and route["detail"].endswith("…")
        assert route["checked_at"] == "2026-12-19T11:00:00.123Z"
        assert "password" not in route
        assert (await http.get("/api/market/installed")).json()[0]["route"] == route

        # A state or time not in the documented form is left out, not shown.
        fake.health["acme-tool"] = json.dumps(
            {"route": {"route": "tailscale", "state": "fine", "checked_at": "<b>now</b>"}}
        )
        route = (await http.get("/api/market/installed/acme-tool/route")).json()["route"]
        assert route == {
            "route": "tailscale",
            "target": None,
            "state": None,
            "detail": None,
            "checked_at": None,
        }

        # Without a supervisor there is no route to show, and no error.
        fake.available = False
        assert (await http.get("/api/market/installed/acme-tool/route")).json() == {"route": None}
        assert (await http.get("/api/market/installed/nothing/route")).status_code == 404
