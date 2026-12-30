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
from palaia_hub.i18n import use_locale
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


def test_every_kind_of_user_is_found(tmp_path: Path) -> None:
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
            "zap-mcp": SimpleNamespace(
                key="zap-mcp", auth=SimpleNamespace(secret_name=SHARED), env_secrets={}
            ),
            "other": SimpleNamespace(key="other", auth=None, env_secrets={"TOKEN": "other-token"}),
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

    def users(name: str) -> list[str] | None:
        return _secret_users(
            name,
            target_service=targets,  # type: ignore[arg-type]
            upstream_service=upstreams,  # type: ignore[arg-type]
            dynamic_gateway=None,
            install_service=installs,  # type: ignore[arg-type]
            telegram_runtime=telegram,  # type: ignore[arg-type]
            config_path=tmp_path / "config.yaml",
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
    with use_locale("de"):
        assert users("network-proxy-password") == ["die Netzwerkroute"]


CONFIG_WITH_SERVER = """\
mode: locked
auth_enabled: false
gateway:
  upstreams:
    - key: linear
      kind: http
      display_name: Linear
      url: https://mcp.example.invalid/mcp
      auth:
        secret_name: linear-token
"""


async def test_a_secret_the_saved_configuration_still_names_stays(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """Issue #1269 item 9: a server's change applied in memory while saving
    ``config.yaml`` failed (here: removing the server) left the file naming
    its secret; the next ``only_unused`` delete checked the memory alone and
    removed the secret, so the server lost its key at the next start. The
    check now reads the saved configuration too, and refuses while that
    cannot be read."""
    from palaia_hub.config import load_config
    from palaia_hub.serve import build_production_app
    from palaia_hub.upstream import api as upstream_api

    (tmp_path / "config.yaml").write_text(CONFIG_WITH_SERVER, encoding="utf-8")
    production = await build_production_app(
        load_config(home=tmp_path, create_if_missing=False), home=tmp_path
    )
    try:
        async with httpx.AsyncClient(
            transport=httpx.ASGITransport(app=production.app, raise_app_exceptions=False),
            base_url="http://127.0.0.1:8420",
        ) as client:
            put = await client.put("/api/secrets/linear-token", json={"value": "linear-value"})
            assert put.status_code == 200, put.text

            def fail(*_: object, **__: object) -> None:
                raise OSError("disk full")

            monkeypatch.setattr(upstream_api, "persist_gateway_settings", fail)
            removed = await client.delete("/api/gateway/upstreams/linear")
            assert removed.status_code == 500
            assert "linear" not in production.upstream_service.configs
            assert "linear-token\n" in (tmp_path / "config.yaml").read_text(encoding="utf-8")

            kept = await client.delete("/api/secrets/linear-token", params={"only_unused": "true"})
            assert kept.status_code == 409, kept.text
            assert "linear" in kept.json()["detail"]

            (tmp_path / "config.yaml").write_text("gateway: [unclosed\n", encoding="utf-8")
            unknown = await client.delete(
                "/api/secrets/linear-token", params={"only_unused": "true"}
            )
            assert unknown.status_code == 409, unknown.text
            assert "cannot tell" in unknown.json()["detail"]
            assert production.secret_store is not None
            assert production.secret_store.get("linear-token") == "linear-value"
    finally:
        await production.dynamic_gateway.aclose()
        if production.stash_store is not None:
            production.stash_store.close()
        for index in production.indexes.values():
            await index.close()
