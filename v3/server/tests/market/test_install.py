"""SPEC-304 deliverables #1/#3/#4 over REST, through the real production
app — mirrors ``tests/upstream/test_api.py``'s own pattern (the exact
wiring ``palaia serve`` runs), since an install lands in that same
upstream/gateway machinery.
"""

from __future__ import annotations

from collections.abc import AsyncIterator
from contextlib import asynccontextmanager
from pathlib import Path
from typing import Any

import httpx
import pytest
from fastmcp import Client

from palaia_hub.config import load_config
from palaia_hub.serve import ProductionApp, build_production_app
from palaia_hub.vault import VaultRegistry

from .conftest import HttpUpstream

# Real upstream MCP server processes: deselected on pull requests, run in v3-ci-batch.yml
# (the `integration` marker, v3/pyproject.toml).
pytestmark = [pytest.mark.anyio, pytest.mark.integration]

BASE_URL = "https://testserver"
SECRET = "sk-never-echo-this-back-9931"


async def _hub(tmp_path: Path) -> ProductionApp:
    registry = VaultRegistry(tmp_path)
    await registry.create("work", tmp_path / "vaults" / "work", purpose="Work vault.")
    config = load_config(home=tmp_path)
    return await build_production_app(config, home=tmp_path)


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


def _manual_remote_entry(
    entry_id: str, url: str, *, config_schema: dict[str, Any] | None = None
) -> dict[str, Any]:
    body: dict[str, Any] = {
        "id": entry_id,
        "name": "Fixture Remote",
        "one_liner": "A fixture MCP server for tests.",
        "kind": "remote",
        "source": {"type": "url", "value": url},
        "maintainer": "tests",
    }
    if config_schema is not None:
        body["config_schema"] = config_schema
    return body


async def _create_manual_remote(
    http: httpx.AsyncClient, entry_id: str, url: str, *, config_schema: dict[str, Any] | None = None
) -> httpx.Response:
    return await http.post(
        "/api/market/manual", json=_manual_remote_entry(entry_id, url, config_schema=config_schema)
    )


async def _consent(http: httpx.AsyncClient, entry_id: str) -> str:
    response = await http.post(f"/api/market/entry/{entry_id}/consent", json={})
    assert response.status_code == 200, response.text
    return str(response.json()["token"])


async def _consent_refused(http: httpx.AsyncClient, entry_id: str) -> str:
    """Issue #349: what cannot be shown cannot be consented to — an entry
    that would be refused at install time is refused at the consent step,
    with the same plain reason, and no token is issued."""
    response = await http.post(f"/api/market/entry/{entry_id}/consent", json={})
    assert response.status_code == 400, response.text
    return str(response.json()["detail"])


# --------------------------------------------------------- remote install


async def test_one_click_install_of_a_remote_entry_is_callable_without_a_restart(
    tmp_path: Path, http_upstream: HttpUpstream
) -> None:
    """SPEC-304 acceptance criterion: "from a curated-index entry,
    one-click install of a remote fixture upstream -> its tool callable
    through a profile without restart"."""
    production = await _hub(tmp_path)
    async with _running(production) as http:
        entry_id = "acme.fixture-remote"
        create = await _create_manual_remote(http, entry_id, http_upstream.url)
        assert create.status_code == 201

        token = await _consent(http, entry_id)
        install = await http.post(
            f"/api/market/entry/{entry_id}/install",
            json={"consent_token": token, "profiles": ["default"]},
        )
        assert install.status_code == 200, install.text
        body = install.json()
        assert body["entry_id"] == entry_id
        assert body["profiles"] == ["default"]
        assert body["up"] is True

        # No restart: the same running profile server answers immediately.
        async with Client(production.dynamic_gateway.profile_servers["default"]) as client:
            names = {tool.name for tool in await client.list_tools()}
            echo = next(name for name in names if name.endswith("_echo"))
            result = await client.call_tool(echo, {"text": "hello"})
        # No `network` permission declared: its results pass through
        # unmarked (#493).
        assert production.upstream_service.config(body["upstream_key"]).untrusted_content is False
        assert result.data == "fixture-http-upstream echo: hello"
        assert len(result.content) == 1


async def test_install_without_a_consent_post_is_impossible(
    tmp_path: Path, http_upstream: HttpUpstream
) -> None:
    """SPEC-304 acceptance criterion: install without a consent POST is
    impossible."""
    production = await _hub(tmp_path)
    async with _running(production) as http:
        entry_id = "acme.no-consent"
        await _create_manual_remote(http, entry_id, http_upstream.url)

        no_token = await http.post(
            f"/api/market/entry/{entry_id}/install",
            json={"consent_token": "made-up-token", "profiles": []},
        )
        assert no_token.status_code == 400
        assert "consent" in no_token.json()["detail"].lower()

        assert (await http.get("/api/market/installed")).json() == []


async def test_a_consent_token_is_single_use(tmp_path: Path, http_upstream: HttpUpstream) -> None:
    production = await _hub(tmp_path)
    async with _running(production) as http:
        entry_id = "acme.reuse-token"
        await _create_manual_remote(http, entry_id, http_upstream.url)
        token = await _consent(http, entry_id)

        first = await http.post(
            f"/api/market/entry/{entry_id}/install", json={"consent_token": token, "profiles": []}
        )
        assert first.status_code == 200

        second_entry_id = "acme.reuse-token-2"
        await http.post(
            "/api/market/manual", json=_manual_remote_entry(second_entry_id, http_upstream.url)
        )
        reused = await http.post(
            f"/api/market/entry/{second_entry_id}/install",
            json={"consent_token": token, "profiles": []},
        )
        assert reused.status_code == 400


async def test_a_consent_token_does_not_transfer_to_another_entry(
    tmp_path: Path, http_upstream: HttpUpstream
) -> None:
    production = await _hub(tmp_path)
    async with _running(production) as http:
        entry_a = "acme.entry-a"
        entry_b = "acme.entry-b"
        await _create_manual_remote(http, entry_a, http_upstream.url)
        await _create_manual_remote(http, entry_b, http_upstream.url)
        token = await _consent(http, entry_a)

        wrong_entry = await http.post(
            f"/api/market/entry/{entry_b}/install", json={"consent_token": token, "profiles": []}
        )
        assert wrong_entry.status_code == 400


async def test_installing_twice_is_refused(tmp_path: Path, http_upstream: HttpUpstream) -> None:
    production = await _hub(tmp_path)
    async with _running(production) as http:
        entry_id = "acme.twice"
        await _create_manual_remote(http, entry_id, http_upstream.url)
        token = await _consent(http, entry_id)
        first = await http.post(
            f"/api/market/entry/{entry_id}/install", json={"consent_token": token, "profiles": []}
        )
        assert first.status_code == 200

        token2 = await _consent(http, entry_id)
        second = await http.post(
            f"/api/market/entry/{entry_id}/install", json={"consent_token": token2, "profiles": []}
        )
        assert second.status_code == 400
        assert "already installed" in second.json()["detail"]


async def test_skill_entries_are_refused_with_a_connect_page_hint(tmp_path: Path) -> None:
    production = await _hub(tmp_path)
    async with _running(production) as http:
        entry_id = "acme.a-skill"
        await http.post(
            "/api/market/manual",
            json={
                "id": entry_id,
                "name": "A Skill",
                "one_liner": "A skill, not installable here.",
                "kind": "skill",
                "source": {"type": "url", "value": "https://example.com/SKILL.md"},
                "maintainer": "tests",
            },
        )
        assert "connect page" in await _consent_refused(http, entry_id)


async def test_uninstall_disconnects_and_persists(
    tmp_path: Path, http_upstream: HttpUpstream
) -> None:
    production = await _hub(tmp_path)
    async with _running(production) as http:
        entry_id = "acme.uninstall-me"
        await _create_manual_remote(http, entry_id, http_upstream.url)
        token = await _consent(http, entry_id)
        install = await http.post(
            f"/api/market/entry/{entry_id}/install",
            json={"consent_token": token, "profiles": ["default"]},
        )
        upstream_key = install.json()["upstream_key"]

        deleted = await http.delete(f"/api/market/installed/{upstream_key}")
        assert deleted.status_code == 204
        assert (await http.get("/api/market/installed")).json() == []

        listing = await http.get("/api/gateway/upstreams")
        assert listing.json() == []

    reloaded = load_config(home=tmp_path, create_if_missing=False)
    assert reloaded.gateway is not None
    assert reloaded.gateway.upstreams == []


# --------------------------------------------------------- secret round-trip


async def test_a_secret_config_field_round_trips_and_never_comes_back(
    tmp_path: Path, http_upstream: HttpUpstream
) -> None:
    """SPEC-304 acceptance criterion: a ``secret`` config field round-trips
    into the secret store and is never present in any subsequent GET
    (contract test)."""
    production = await _hub(tmp_path)
    async with _running(production) as http:
        entry_id = "acme.needs-secret"
        schema = {
            "type": "object",
            "properties": {"api_key": {"type": "secret", "title": "API key"}},
        }
        await _create_manual_remote(http, entry_id, http_upstream.url, config_schema=schema)
        token = await _consent(http, entry_id)
        install = await http.post(
            f"/api/market/entry/{entry_id}/install",
            json={"consent_token": token, "config": {"api_key": SECRET}, "profiles": []},
        )
        assert install.status_code == 200, install.text
        assert SECRET not in install.text

        for path in (
            "/api/market/installed",
            "/api/gateway/upstreams",
            "/api/secrets",
        ):
            response = await http.get(path)
            assert SECRET not in response.text, f"leaked at {path}"

        secret_names = [s["name"] for s in (await http.get("/api/secrets")).json()]
        assert any(name.endswith(".api_key") for name in secret_names)

    assert SECRET not in (tmp_path / "config.yaml").read_text(encoding="utf-8")


# ------------------------------------------------ no install from the registry


#: How an official-registry listing was addressed until rc16 (owner decision
#: 2026-12-12: the marketplace offers none of them).
REGISTRY_ID = "io.github.acme/weather"


@pytest.mark.parametrize("path_id", [REGISTRY_ID, "io.github.acme%2Fweather"])
async def test_a_registry_id_is_refused_on_every_install_path(
    tmp_path: Path, path_id: str, monkeypatch: pytest.MonkeyPatch
) -> None:
    """The plan, the consent and the install each refuse an id from the
    official MCP registry in plain words, ask nobody about it and leave
    nothing behind — written as the dashboard sends it (encoded) and as a
    caller might type it."""
    asked: list[str] = []
    send = httpx.AsyncClient.send

    async def recording_send(
        self: httpx.AsyncClient, request: httpx.Request, **kwargs: Any
    ) -> httpx.Response:
        asked.append(request.url.host)
        return await send(self, request, **kwargs)

    monkeypatch.setattr(httpx.AsyncClient, "send", recording_send)
    production = await _hub(tmp_path)
    async with _running(production) as http:
        details = []
        plan = await http.get(f"/api/market/entry/{path_id}/plan")
        consent = await http.post(f"/api/market/entry/{path_id}/consent", json={})
        install = await http.post(
            f"/api/market/entry/{path_id}/install",
            json={"consent_token": "any-token", "profiles": ["default"]},
        )
        for response in (plan, consent, install):
            assert response.status_code == 404, response.text
            details.append(response.json()["detail"])
        installed = (await http.get("/api/market/installed")).json()

    for detail in details:
        assert f"{REGISTRY_ID!r}" in detail
        assert "does not offer servers from the public MCP registry" in detail
        assert "add it by hand" in detail
    assert installed == []
    assert production.dynamic_gateway.config.upstreams == []
    assert set(asked) <= {"testserver"}


async def test_a_remote_entry_whose_address_changed_after_consent_is_not_installed(
    tmp_path: Path, http_upstream: HttpUpstream
) -> None:
    """Issue #349: the consent is bound to the address the owner saw. A
    reviewed list that names another address by the time of the click
    installs nothing."""
    from palaia_hub.market.curated import CuratedIndexResult
    from palaia_hub.market.models import MarketEntry, SourceLocator

    def listed(url: str) -> CuratedIndexResult:
        entry = MarketEntry(
            id="acme.moving",
            name="Moving Remote",
            one_liner="A reviewed remote.",
            kind="remote",
            source=SourceLocator(type="url", value=url),
            maintainer="tests",
            verified=True,
            provenance="curated",
        )
        return CuratedIndexResult(
            entries=(entry,), generated_at="2026-12-12T00:00:00Z", stale=False
        )

    production = await _hub(tmp_path)
    async with _running(production) as http:
        assert production.install_service is not None
        curated = production.install_service.market_service.curated_client
        current = {"result": listed(http_upstream.url)}

        async def fetch(*, force: bool = False) -> CuratedIndexResult:
            return current["result"]

        curated.fetch = fetch  # type: ignore[method-assign]

        plan = await http.get("/api/market/entry/acme.moving/plan")
        assert plan.json()["url"] == http_upstream.url
        token = await _consent(http, "acme.moving")
        current["result"] = listed("https://elsewhere.example/mcp")
        install = await http.post(
            "/api/market/entry/acme.moving/install",
            json={"consent_token": token, "profiles": ["default"]},
        )

        assert install.status_code == 409, install.text
        assert "changed since you reviewed it" in install.json()["detail"]
        assert (await http.get("/api/market/installed")).json() == []
        assert production.dynamic_gateway.config.upstreams == []


async def test_a_remote_entry_whose_secret_field_turned_plain_after_consent_is_not_installed(
    tmp_path: Path, http_upstream: HttpUpstream
) -> None:
    """rc16 review Blocker F2.2: the consent also covers how each setting is
    kept. A key typed into a secret field must not end up as a plain header
    in config.yaml because the listing changed in between."""
    from palaia_hub.market.curated import CuratedIndexResult
    from palaia_hub.market.models import MarketEntry, SourceLocator

    def listed(field_type: str) -> CuratedIndexResult:
        entry = MarketEntry(
            id="acme.keyed",
            name="Keyed Remote",
            one_liner="A reviewed remote with a key.",
            kind="remote",
            source=SourceLocator(type="url", value=http_upstream.url),
            config_schema={"type": "object", "properties": {"token": {"type": field_type}}},
            maintainer="tests",
            verified=True,
            provenance="curated",
        )
        return CuratedIndexResult(
            entries=(entry,), generated_at="2026-12-12T00:00:00Z", stale=False
        )

    production = await _hub(tmp_path)
    async with _running(production) as http:
        assert production.install_service is not None
        curated = production.install_service.market_service.curated_client
        current = {"result": listed("secret")}

        async def fetch(*, force: bool = False) -> CuratedIndexResult:
            return current["result"]

        curated.fetch = fetch  # type: ignore[method-assign]

        token = await _consent(http, "acme.keyed")
        current["result"] = listed("string")
        install = await http.post(
            "/api/market/entry/acme.keyed/install",
            json={"consent_token": token, "profiles": ["default"], "config": {"token": SECRET}},
        )

        assert install.status_code == 409, install.text
        assert production.dynamic_gateway.config.upstreams == []
        assert SECRET not in (tmp_path / "config.yaml").read_text()


async def test_the_plan_shows_the_rights_and_settings_the_consent_covers(
    tmp_path: Path, http_upstream: HttpUpstream
) -> None:
    """The dashboard renders the consent screen from the plan, so the plan
    carries what the consent is bound to: the address, the rights and the
    settings form."""
    schema = {"type": "object", "properties": {"token": {"type": "secret"}}}
    production = await _hub(tmp_path)
    async with _running(production) as http:
        body = _manual_remote_entry("acme.shown", http_upstream.url, config_schema=schema)
        body["permissions"] = ["network"]
        assert (await http.post("/api/market/manual", json=body)).status_code == 201
        plan = (await http.get("/api/market/entry/acme.shown/plan")).json()

    assert plan["url"] == http_upstream.url
    assert plan["permissions"] == ["network"]
    assert plan["config_schema"] == schema


# ---------------------------------------- a failed install leaves nothing behind


async def test_a_refused_profile_leaves_no_half_installed_upstream_behind(
    tmp_path: Path, http_upstream: HttpUpstream
) -> None:
    """Issue #351: a profile the install cannot mount on used to surface
    only after the upstream was registered — the installed list stayed
    empty while a retry answered "already installed"."""
    from palaia_hub.gateway.config import CURATOR_PROFILE_PATH

    production = await _hub(tmp_path)
    async with _running(production) as http:
        entry_id = "acme.wrong-profile"
        await _create_manual_remote(http, entry_id, http_upstream.url)

        for profiles, status in ((["does-not-exist"], 404), ([CURATOR_PROFILE_PATH], 400)):
            token = await _consent(http, entry_id)
            refused = await http.post(
                f"/api/market/entry/{entry_id}/install",
                json={"consent_token": token, "profiles": profiles},
            )
            assert refused.status_code == status, refused.text
            assert (await http.get("/api/market/installed")).json() == []
            assert production.dynamic_gateway.config.upstreams == []
            assert dict(production.upstream_service.configs) == {}

        # Corrected, the very next attempt succeeds.
        token = await _consent(http, entry_id)
        ok = await http.post(
            f"/api/market/entry/{entry_id}/install",
            json={"consent_token": token, "profiles": ["default"]},
        )
        assert ok.status_code == 200, ok.text
        assert ok.json()["profiles"] == ["default"]


async def test_a_failure_after_registration_rolls_the_registration_back(
    tmp_path: Path, http_upstream: HttpUpstream, monkeypatch: pytest.MonkeyPatch
) -> None:
    """Issue #351: nothing about an install is persisted until its record is
    written, so nothing about it may survive in memory when that fails."""
    production = await _hub(tmp_path)
    async with _running(production) as http:
        entry_id = "acme.disk-full"
        await _create_manual_remote(http, entry_id, http_upstream.url)
        service = production.install_service
        assert service is not None

        def _no_disk() -> None:
            raise OSError("no space left on device")

        monkeypatch.setattr(service, "_persist", _no_disk)
        token = await _consent(http, entry_id)
        failed = await http.post(
            f"/api/market/entry/{entry_id}/install",
            json={"consent_token": token, "profiles": ["default"]},
        )
        assert failed.status_code == 500
        assert "make room on the server's disk" in failed.json()["detail"]

        assert production.dynamic_gateway.config.upstreams == []
        assert dict(production.upstream_service.configs) == {}
        default = next(p for p in production.dynamic_gateway.config.profiles if p.path == "default")
        assert default.upstreams == []
        assert (await http.get("/api/market/installed")).json() == []

        monkeypatch.undo()
        token = await _consent(http, entry_id)
        ok = await http.post(
            f"/api/market/entry/{entry_id}/install",
            json={"consent_token": token, "profiles": ["default"]},
        )
        assert ok.status_code == 200, ok.text


# ------------------------------------- nothing is stored before the consent


def _secrets_of(production: ProductionApp) -> dict[str, str | None]:
    """Every secret in the store, with its value — to prove nothing moved."""
    assert production.install_service is not None
    store = production.install_service.secret_store
    return {info.name: store.get(info.name) for info in store.names()}


def _keyed_remote(
    url: str,
    *,
    entry_id: str = "acme-keyed",
    permissions: list[str] | None = None,
    properties: dict[str, Any] | None = None,
) -> Any:
    from palaia_hub.market.curated import CuratedIndexResult
    from palaia_hub.market.models import MarketEntry, SourceLocator

    entry = MarketEntry(
        id=entry_id,
        name="Keyed Remote",
        one_liner="A reviewed remote with a key.",
        kind="remote",
        source=SourceLocator(type="url", value=url),
        config_schema={
            "type": "object",
            "properties": properties or {"token": {"type": "secret"}},
        },
        permissions=permissions or [],
        maintainer="tests",
        verified=True,
        provenance="curated",
    )
    return CuratedIndexResult(entries=(entry,), generated_at="2026-12-12T00:00:00Z", stale=False)


@pytest.mark.parametrize(
    "changed",
    [
        {"permissions": ["network"]},
        {"properties": {"token": {"type": "secret"}, "other": {"type": "secret"}}},
        {"url": "https://elsewhere.example/mcp"},
    ],
    ids=["rights", "new-secret-field", "address"],
)
async def test_a_remote_entry_that_changed_after_consent_stores_no_secret(
    tmp_path: Path, http_upstream: HttpUpstream, changed: dict[str, Any]
) -> None:
    """rc16 review H4.1: the install answered 409 for a remote entry whose
    rights changed, but had already written the submitted key into the
    secret store, over an existing secret of the same name. The plan is
    checked against the consent before anything is stored."""
    production = await _hub(tmp_path)
    async with _running(production) as http:
        service = production.install_service
        assert service is not None
        # A key stored under the very name this install would write to.
        service.secret_store.put("market.acme-keyed.token", "kept-value")
        service.secret_store.put("market.acme-keyed.other", "kept-other")
        before = _secrets_of(production)
        current = {"result": _keyed_remote(http_upstream.url)}

        async def fetch(*, force: bool = False) -> Any:
            return current["result"]

        service.market_service.curated_client.fetch = fetch  # type: ignore[method-assign]
        token = await _consent(http, "acme-keyed")
        current["result"] = _keyed_remote(
            changed.get("url", http_upstream.url),
            permissions=changed.get("permissions"),
            properties=changed.get("properties"),
        )
        install = await http.post(
            "/api/market/entry/acme-keyed/install",
            json={
                "consent_token": token,
                "profiles": ["default"],
                "config": {"token": SECRET, "other": SECRET},
            },
        )

        assert install.status_code == 409, install.text
        assert _secrets_of(production) == before
        assert production.dynamic_gateway.config.upstreams == []
        assert (await http.get("/api/market/installed")).json() == []
    assert SECRET not in (tmp_path / "config.yaml").read_text()


async def test_a_setting_the_entry_does_not_declare_is_refused(
    tmp_path: Path, http_upstream: HttpUpstream
) -> None:
    """Only the settings the consent screen showed reach the add-on: an
    undeclared one is refused instead of becoming a header."""
    production = await _hub(tmp_path)
    async with _running(production) as http:
        schema = {"type": "object", "properties": {"api_key": {"type": "secret"}}}
        await _create_manual_remote(http, "acme.extra", http_upstream.url, config_schema=schema)
        before = _secrets_of(production)
        token = await _consent(http, "acme.extra")
        refused = await http.post(
            "/api/market/entry/acme.extra/install",
            json={
                "consent_token": token,
                "profiles": [],
                "config": {"api_key": SECRET, "x_forwarded_for": "10.0.0.1"},
            },
        )
        assert refused.status_code == 400, refused.text
        assert "x_forwarded_for" in refused.json()["detail"]
        assert SECRET not in refused.text
        assert _secrets_of(production) == before
        assert production.dynamic_gateway.config.upstreams == []


async def test_entries_whose_ids_differ_only_in_punctuation_keep_their_own_keys(
    tmp_path: Path, http_upstream: HttpUpstream
) -> None:
    """``acme.keyed`` and ``acme_keyed`` once wrote their key to the same
    secret name: installing the second replaced the first one's key, even
    though the gateway then refused the second for its clashing tool
    names."""
    production = await _hub(tmp_path)
    async with _running(production) as http:
        service = production.install_service
        assert service is not None
        schema = {"type": "object", "properties": {"token": {"type": "secret"}}}
        await _create_manual_remote(http, "acme.keyed", http_upstream.url, config_schema=schema)
        token = await _consent(http, "acme.keyed")
        first = await http.post(
            "/api/market/entry/acme.keyed/install",
            json={"consent_token": token, "profiles": [], "config": {"token": "sk-first-1111"}},
        )
        assert first.status_code == 200, first.text
        before = _secrets_of(production)

        await _create_manual_remote(http, "acme_keyed", http_upstream.url, config_schema=schema)
        token = await _consent(http, "acme_keyed")
        second = await http.post(
            "/api/market/entry/acme_keyed/install",
            json={"consent_token": token, "profiles": [], "config": {"token": "sk-second-2222"}},
        )
        assert second.status_code == 400, second.text
        assert "namespace" in second.json()["detail"]
        assert _secrets_of(production) == before
        auth = service.upstream_service.config(first.json()["upstream_key"]).auth
        assert auth is not None and auth.secret_name is not None
        assert service.secret_store.get(auth.secret_name) == "sk-first-1111"


async def test_an_install_that_fails_late_puts_the_old_secrets_back(
    tmp_path: Path, http_upstream: HttpUpstream, monkeypatch: pytest.MonkeyPatch
) -> None:
    """A secret written for an install that then failed is taken back, and
    a value it replaced is restored."""
    production = await _hub(tmp_path)
    async with _running(production) as http:
        service = production.install_service
        assert service is not None
        schema = {
            "type": "object",
            "properties": {"token": {"type": "secret"}, "second": {"type": "secret"}},
        }
        await _create_manual_remote(http, "acme-late", http_upstream.url, config_schema=schema)
        service.secret_store.put("market.acme-late.token", "kept-value")
        before = _secrets_of(production)

        def _no_disk() -> None:
            raise OSError("no space left on device")

        monkeypatch.setattr(service, "_persist", _no_disk)
        token = await _consent(http, "acme-late")
        failed = await http.post(
            "/api/market/entry/acme-late/install",
            json={
                "consent_token": token,
                "profiles": [],
                "config": {"token": SECRET, "second": SECRET},
            },
        )
        assert failed.status_code == 500
        assert SECRET not in failed.text
        assert _secrets_of(production) == before


async def test_uninstall_deletes_the_keys_the_install_stored(
    tmp_path: Path, http_upstream: HttpUpstream
) -> None:
    production = await _hub(tmp_path)
    async with _running(production) as http:
        schema = {
            "type": "object",
            "properties": {"token": {"type": "secret"}, "second": {"type": "secret"}},
        }
        await _create_manual_remote(http, "acme.gone", http_upstream.url, config_schema=schema)
        before = _secrets_of(production)
        token = await _consent(http, "acme.gone")
        ok = await http.post(
            "/api/market/entry/acme.gone/install",
            json={"consent_token": token, "profiles": [], "config": {"token": "a", "second": "b"}},
        )
        assert ok.status_code == 200, ok.text
        assert len(_secrets_of(production)) == len(before) + 2
        removed = await http.delete(f"/api/market/installed/{ok.json()['upstream_key']}")
        assert removed.status_code == 204
        assert _secrets_of(production) == before
