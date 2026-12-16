"""A standalone hub serving only the consolidation profile, for the smoke test.

Invoked as ``sys.executable consolidation_hub.py <vault_root> <port>
<token_file>`` by ``tests/consolidation/test_consolidation_real_smoke.py``
(env-gated, never in CI). The point is the policy surface — that a real
session reaches the four read-only tools and nothing else. The profile serves
only a run token of its own token store, so the hub mints one, as a run
would, and writes it to ``token_file`` for the session to use.
"""

from __future__ import annotations

import asyncio
import sys
from pathlib import Path

import uvicorn

from palaia_hub.app import create_app
from palaia_hub.auth.store import TokenStore
from palaia_hub.config import HubConfig
from palaia_hub.consolidation.profile import ReadOnlyProfileMiddleware, consolidation_profile
from palaia_hub.curator.profile import curator_tool_actions, curator_tool_vaults
from palaia_hub.gateway.build import build_gateway
from palaia_hub.gateway.config import (
    CONSOLIDATION_PROFILE_PATH,
    GatewayConfig,
    VaultMountConfig,
)
from palaia_hub.gateway.wiring import EngineVaultService
from palaia_hub.vault import VaultEngine


async def _run(vault_root: Path, port: int, token_file: Path) -> None:
    engine = VaultEngine(vault_root, name="work")
    await engine.open(purpose="Smoke-test vault for consolidation.", create=False)
    mount = VaultMountConfig(key="work", name="work", purpose="Smoke-test vault.")
    tokens = TokenStore(token_file.parent / "hub-home")
    _id, token = tokens.issue_ephemeral(
        "consolidation", CONSOLIDATION_PROFILE_PATH, ["vault:work:read"], ttl_seconds=3600
    )
    token_file.write_text(token, encoding="utf-8")
    token_file.chmod(0o600)
    gateway = build_gateway(
        GatewayConfig(vaults=[mount], profiles=[consolidation_profile([mount.key])]),
        {mount.key: EngineVaultService(engine)},
        profile_middleware={
            CONSOLIDATION_PROFILE_PATH: [
                ReadOnlyProfileMiddleware(
                    curator_tool_actions([mount]), curator_tool_vaults([mount]), token_store=tokens
                )
            ]
        },
    )
    app = create_app(HubConfig(auth_enabled=False), gateway=gateway)
    server = uvicorn.Server(uvicorn.Config(app, host="127.0.0.1", port=port, log_config=None))
    try:
        await server.serve()
    finally:
        await engine.close()


if __name__ == "__main__":
    asyncio.run(_run(Path(sys.argv[1]), int(sys.argv[2]), Path(sys.argv[3])))
