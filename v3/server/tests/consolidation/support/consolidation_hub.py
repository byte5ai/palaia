"""A standalone hub serving only the consolidation profile, for the smoke test.

Invoked as ``sys.executable consolidation_hub.py <vault_root> <port>`` by
``tests/consolidation/test_consolidation_real_smoke.py`` (env-gated, never in
CI). Like the curator's smoke hub, no token verifier is attached: the point
is the policy surface — that a real session reaches the four read-only tools
and nothing else.
"""

from __future__ import annotations

import asyncio
import sys
from pathlib import Path

import uvicorn

from palaia_hub.app import create_app
from palaia_hub.config import HubConfig
from palaia_hub.consolidation.profile import ReadOnlyProfileMiddleware, consolidation_profile
from palaia_hub.curator.profile import curator_tool_actions
from palaia_hub.gateway.build import build_gateway
from palaia_hub.gateway.config import (
    CONSOLIDATION_PROFILE_PATH,
    GatewayConfig,
    VaultMountConfig,
)
from palaia_hub.gateway.wiring import EngineVaultService
from palaia_hub.vault import VaultEngine


async def _run(vault_root: Path, port: int) -> None:
    engine = VaultEngine(vault_root, name="work")
    await engine.open(purpose="Smoke-test vault for consolidation.", create=False)
    mount = VaultMountConfig(key="work", name="work", purpose="Smoke-test vault.")
    gateway = build_gateway(
        GatewayConfig(vaults=[mount], profiles=[consolidation_profile([mount.key])]),
        {mount.key: EngineVaultService(engine)},
        profile_middleware={
            CONSOLIDATION_PROFILE_PATH: [ReadOnlyProfileMiddleware(curator_tool_actions([mount]))]
        },
    )
    app = create_app(HubConfig(auth_enabled=False), gateway=gateway)
    server = uvicorn.Server(uvicorn.Config(app, host="127.0.0.1", port=port, log_config=None))
    try:
        await server.serve()
    finally:
        await engine.close()


if __name__ == "__main__":
    asyncio.run(_run(Path(sys.argv[1]), int(sys.argv[2])))
