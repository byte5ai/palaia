"""Shared scaffolding for the SPEC-703 admin tool tests."""

from __future__ import annotations

from collections.abc import AsyncIterator, Iterator
from pathlib import Path

import pytest
from fastmcp.server.auth import AccessToken
from mcp.server.auth.middleware.auth_context import auth_context_var
from mcp.server.auth.middleware.bearer_auth import AuthenticatedUser

from palaia_hub.auth.models import CreatedToken
from palaia_hub.config import DashboardSettings, OAuthSettings, load_config
from palaia_hub.oauth import AuthorizationServer
from palaia_hub.serve import ProductionApp, build_production_app
from palaia_hub.vault import VaultRegistry

VAULT_SCOPES = ["vault:work:read", "vault:work:write"]


@pytest.fixture
def anyio_backend() -> str:
    return "asyncio"


@pytest.fixture
async def production(tmp_path: Path) -> AsyncIterator[ProductionApp]:
    registry = VaultRegistry(tmp_path)
    await registry.create("work", tmp_path / "vaults" / "work", purpose="Work notes.")
    (tmp_path / "config.yaml").write_text(
        "mode: locked\ngateway:\n  profiles:\n    - path: default\n      vaults: [work]\n",
        encoding="utf-8",
    )
    config = load_config(home=tmp_path, create_if_missing=False)
    built = await build_production_app(config, home=tmp_path)
    try:
        async with built.app.router.lifespan_context(built.app):
            yield built
    finally:
        await built.dynamic_gateway.aclose()
        if built.stash_store is not None:
            built.stash_store.close()


@pytest.fixture
async def production_oauth(tmp_path: Path) -> AsyncIterator[ProductionApp]:
    """The hub with the sign-in server and dashboard sign-in on, so every router
    a hub can mount is there and the backup routes answer (an ungated hub
    refuses them, to the dashboard and the admin tools alike)."""
    config = load_config(home=tmp_path).model_copy(
        update={
            "oauth": OAuthSettings(enabled=True, issuer="https://hub.example.test"),
            "dashboard": DashboardSettings(require_sign_in=True),
        }
    )
    server = AuthorizationServer.build(config, {"default": ["vault:work:read"]}, home=tmp_path)
    built = await build_production_app(config, home=tmp_path, oauth_server=server)
    try:
        yield built
    finally:
        await built.dynamic_gateway.aclose()
        if built.stash_store is not None:
            built.stash_store.close()
        server.store.close()


def access_token(created: CreatedToken) -> AccessToken:
    """The verified token fastmcp would hand a tool for ``created``."""
    return AccessToken(
        token=created.token,
        client_id=created.info.id,
        scopes=list(created.info.scopes),
    )


@pytest.fixture
def as_caller() -> Iterator[object]:
    """Run code as if inside an MCP call carrying a given token."""
    tokens: list[object] = []

    def enter(token: AccessToken | None) -> None:
        user = AuthenticatedUser(token) if token is not None else None
        tokens.append(auth_context_var.set(user))

    yield enter
    # anyio runs teardown in another context than the test, so the tokens
    # cannot be reset there; clear the variable instead.
    if tokens:
        auth_context_var.set(None)
