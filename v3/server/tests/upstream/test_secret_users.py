"""``DELETE /api/secrets/<name>?only_unused=true``: a secret something on the
hub is still configured to read is never removed (pre-rc23 review: a key
change on an agent target deleted the secret a connected server shared)."""

from __future__ import annotations

from pathlib import Path
from types import SimpleNamespace
from typing import Any

import httpx
import pytest
from fastapi import FastAPI

from palaia_hub.app import _secret_users
from palaia_hub.targets.models import HttpTarget
from palaia_hub.upstream.api import build_secrets_router
from palaia_hub.upstream.secrets import SecretStore

pytestmark = pytest.mark.anyio

SHARED = "target-zap-header-1"


def _app(store: SecretStore, users: Any) -> FastAPI:
    app = FastAPI()
    app.include_router(build_secrets_router(store, secret_users=users))
    return app


async def test_a_secret_in_use_stays_and_an_unused_one_goes(tmp_path: Path) -> None:
    store = SecretStore(tmp_path)
    try:
        store.put(SHARED, "shared-value")
        store.put("target-zap-header-1-vold", "old-value")
        users = {SHARED: ["external server 'zap-mcp'"]}
        app = _app(store, lambda name: users.get(name, []))
        async with httpx.AsyncClient(
            transport=httpx.ASGITransport(app=app), base_url="http://127.0.0.1:8420"
        ) as client:
            kept = await client.delete(f"/api/secrets/{SHARED}", params={"only_unused": "true"})
            assert kept.status_code == 409
            assert "zap-mcp" in kept.json()["detail"]
            assert store.get(SHARED) == "shared-value"

            gone = await client.delete(
                "/api/secrets/target-zap-header-1-vold", params={"only_unused": "true"}
            )
            assert gone.status_code == 204
            assert store.get("target-zap-header-1-vold") is None

            # Without the flag a delete stays what it was.
            assert (await client.delete(f"/api/secrets/{SHARED}")).status_code == 204
    finally:
        store.close()


async def test_without_a_way_to_see_users_nothing_is_removed_as_unused(tmp_path: Path) -> None:
    store = SecretStore(tmp_path)
    try:
        store.put("some-key", "value")
        app = _app(store, None)
        async with httpx.AsyncClient(
            transport=httpx.ASGITransport(app=app), base_url="http://127.0.0.1:8420"
        ) as client:
            refused = await client.delete("/api/secrets/some-key", params={"only_unused": "true"})
        assert refused.status_code == 409
        assert store.get("some-key") == "value"
    finally:
        store.close()


def test_every_kind_of_user_is_found() -> None:
    target = HttpTarget.model_validate(
        {
            "name": "zap",
            "kind": "http",
            "url": "https://hooks.example.net/zap",
            "headers": [{"name": "Authorization", "secret": SHARED}],
        }
    )
    targets = SimpleNamespace(store=SimpleNamespace(records=lambda: [target]))
    upstreams = SimpleNamespace(
        configs={
            "zap-mcp": SimpleNamespace(auth=SimpleNamespace(secret_name=SHARED), env_secrets={}),
            "other": SimpleNamespace(auth=None, env_secrets={"TOKEN": "other-token"}),
        }
    )
    installs = SimpleNamespace(
        installed_store=SimpleNamespace(
            list=lambda: [SimpleNamespace(upstream_key="addon-x", secret_env={"KEY": SHARED})]
        )
    )
    telegram = SimpleNamespace(
        service=SimpleNamespace(
            settings=SimpleNamespace(
                bots=[SimpleNamespace(key="ops", token_secret=SHARED, webhook_secret=None)]
            )
        )
    )

    def users(name: str) -> list[str]:
        return _secret_users(
            name,
            target_service=targets,  # type: ignore[arg-type]
            upstream_service=upstreams,  # type: ignore[arg-type]
            install_service=installs,  # type: ignore[arg-type]
            telegram_runtime=telegram,  # type: ignore[arg-type]
        )

    assert users(SHARED) == [
        "agent target 'zap'",
        "external server 'addon-x'",
        "external server 'zap-mcp'",
        "Telegram bot 'ops'",
    ]
    assert users("other-token") == ["external server 'other'"]
    assert users("network-proxy-password") == ["the network route"]
    assert users("model-api-key-anthropic") == ["the model's API key"]
    assert users("target-zap-header-1-vold") == []
