"""Container add-ons install through the add-on supervisor (ADR-008).

The supervisor is replaced by a fake that "runs" the add-on by pointing at
a real MCP server over HTTP (the ``http_upstream`` fixture), so everything
on the hub's side is real: consent, the pinned digest, the http upstream,
the profile mount, update, uninstall and reconnecting at startup.
"""

from __future__ import annotations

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
from palaia_hub.supervisor.service import AddonStatus, SupervisorInfo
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
    running: dict[str, AddonSpec] = field(default_factory=dict)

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
        return AddonStatus(
            key=key,
            state="running",
            address=self.host,
            port=spec.port,
            web_port=spec.web_port,
            image=spec.image,
        )

    async def apply(self, key: str, spec: AddonSpec) -> AddonStatus:
        self._check()
        self.applied.append((key, spec))
        self.running[key] = spec
        return self._status(key)

    async def status(self, key: str) -> AddonStatus:
        self._check()
        return self._status(key)

    async def remove(self, key: str, *, keep_data: bool = False) -> None:
        self._check()
        self.removed.append(key)
        self.running.pop(key, None)

    async def attach_hub(self) -> None:
        self._check()
        self.attached += 1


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
        # The setting the key is typed into is no longer kept as a secret.
        {
            "config_schema": {
                "type": "object",
                "properties": {"region": {"type": "string"}, "api_key": {"type": "string"}},
            }
        },
    ],
    ids=["rights", "secret-field"],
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
