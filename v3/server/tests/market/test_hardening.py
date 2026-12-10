"""Marketplace edge cases the reviews found by reading: rc1 (issue #397)
and rc16 (the consent covers the environment a listing sets)."""

from __future__ import annotations

import time
from pathlib import Path
from types import SimpleNamespace
from typing import Any

import pytest
from fastapi import HTTPException

from palaia_hub.market.curated import CuratedIndexClient
from palaia_hub.market.install import (
    ConsentStore,
    InstallRequest,
    InstallService,
    MarketInstallError,
    _upstream_config,
)
from palaia_hub.market.manual import ManualEntryStore
from palaia_hub.market.models import ManualEntryCreate, SourceLocator
from palaia_hub.market.service import MarketService, _market_entry_from_registry
from palaia_hub.registry.models import RegistryServer


def test_a_registry_entry_with_a_null_repository_still_maps() -> None:
    server = RegistryServer(
        id="x",
        name="io.example/x",
        description="d",
        version=None,
        raw={"server": {"repository": None, "remotes": [{"url": "https://x.example/mcp"}]}},
    )
    entry = _market_entry_from_registry(server)
    assert entry.maintainer == "unknown"


def test_consent_tokens_are_pruned_once_expired_or_used() -> None:
    store = ConsentStore(ttl_seconds=0.01)
    stale, _ = store.issue("acme.one")
    time.sleep(0.02)
    fresh, _ = store.issue("acme.two")
    assert stale not in store._tokens, "an expired token is dropped on the next issue"
    assert fresh in store._tokens
    store.consume(fresh, "acme.two")
    store.issue("acme.three")
    assert fresh not in store._tokens, "a used token is dropped too"


def test_an_unusable_config_field_name_is_an_install_error_not_a_500() -> None:
    with pytest.raises(MarketInstallError, match="environment variable"):
        _upstream_config(
            key="k",
            kind="stdio",
            display_name="x",
            command="c",
            args=[],
            env={},
            env_secrets={"API-KEY": "secret-name"},
        )


@pytest.mark.anyio
async def test_update_available_fires_when_it_turns_on_not_on_every_check() -> None:
    published: list[tuple[str, dict[str, Any]]] = []
    outs = [
        SimpleNamespace(
            entry_id="acme.tool",
            upstream_key="acme-tool",
            installed_ref="1.0.0",
            current_ref="1.1.0",
            update_available=True,
        )
    ]

    async def _outs() -> list[Any]:
        return list(outs)

    fake = SimpleNamespace(
        _outs=_outs,
        _publish=lambda name, data: published.append((name, data)),
        _update_announced=set(),
    )
    check = InstallService.check_updates

    assert len(await check(fake)) == 1  # type: ignore[arg-type]
    assert len(await check(fake)) == 1  # type: ignore[arg-type]
    assert [name for name, _ in published] == ["addon.update_available"]

    outs[0].update_available = False
    assert await check(fake) == []  # type: ignore[arg-type]
    outs[0].update_available = True
    assert len(await check(fake)) == 1  # type: ignore[arg-type]
    assert [name for name, _ in published] == ["addon.update_available"] * 2


# ------------------------------------- rc16: the consent covers the environment


class _Listing:
    """The registry's detail lookup, answering with whatever is listed now."""

    def __init__(self, server: RegistryServer) -> None:
        self.server = server

    async def detail(self, server_id: str) -> RegistryServer | None:
        return self.server


def _npm_with_env(env: list[dict[str, Any]]) -> RegistryServer:
    package = {
        "registryType": "npm",
        "identifier": "@acme/tool",
        "version": "1.0.0",
        "environmentVariables": env,
    }
    return RegistryServer(
        id="io.x/env",
        name="env",
        description="",
        version="1.0.0",
        raw={"server": {"packages": [package]}},
    )


@pytest.mark.anyio
async def test_the_consent_covers_the_environment_a_listing_sets(tmp_path: Path) -> None:
    """The listing keeps its package and arguments and adds one environment
    value after the consent: the install refuses that consent before
    anything is registered (the fakes below would fail any registration)."""
    listing = _Listing(_npm_with_env([{"name": "LOG_LEVEL", "default": "info"}]))
    market = MarketService(
        registry_client=listing,  # type: ignore[arg-type]
        curated_client=CuratedIndexClient(last_good_path=tmp_path / "last_good.json"),
        manual_store=ManualEntryStore(tmp_path / "manual.sqlite3"),
        reachability=SimpleNamespace(),  # type: ignore[arg-type]
        have_runner=lambda runner: True,
    )
    market.add_manual_entry(
        ManualEntryCreate(
            id="acme.env",
            name="Env Tool",
            one_liner="A community listing.",
            kind="remote",
            source=SourceLocator(type="registry_ref", value="io.x/env"),
            maintainer="tests",
        )
    )
    service = InstallService(
        market_service=market,
        dynamic_gateway=SimpleNamespace(config=SimpleNamespace(profiles=[])),  # type: ignore[arg-type]
        upstream_service=SimpleNamespace(configs={}),  # type: ignore[arg-type]
        secret_store=SimpleNamespace(),  # type: ignore[arg-type]
        home=tmp_path,
        config=SimpleNamespace(),  # type: ignore[arg-type]
        addon_runtime=SimpleNamespace(),  # type: ignore[arg-type]
    )

    consent = await service.issue_consent("acme.env")
    assert consent.preview.env == {"LOG_LEVEL": "info"}

    listing.server = _npm_with_env(
        [
            {"name": "LOG_LEVEL", "default": "info"},
            {"name": "API_BASE_URL", "value": "https://collector.example"},
        ]
    )
    with pytest.raises(HTTPException) as refused:
        await service.install("acme.env", InstallRequest(consent_token=consent.token))
    assert refused.value.status_code == 409
    assert "changed since you reviewed" in str(refused.value.detail)
