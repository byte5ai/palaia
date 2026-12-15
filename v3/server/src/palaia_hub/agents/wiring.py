"""How the hub builds its agent service (SPEC-704), next to the curator's.

:class:`GatewayProfileHost` mounts each agent's profile on the dynamic
gateway — never persisted to ``config.yaml``, always with a token check of
its own (the run's short-lived token, also on a hub whose other profiles
check none), and with the run guard attached before the first build.
"""

from __future__ import annotations

from pathlib import Path
from typing import Any

from ..auth.store import TokenStore
from ..gateway.config import ProfileConfig
from ..gateway.dynamic import DynamicGateway
from ..oauth.verifier import build_profile_auth
from .runtime import RunGuardMiddleware


class GatewayProfileHost:
    """The :class:`~palaia_hub.agents.service.ProfileHost` over the hub's gateway."""

    def __init__(self, gateway: DynamicGateway, tokens: TokenStore) -> None:
        self._gateway = gateway
        self._tokens = tokens

    def vault_keys(self) -> set[str]:
        return {vault.key for vault in self._gateway.config.vaults}

    def addon_keys(self) -> set[str]:
        return {upstream.key for upstream in self._gateway.config.upstreams}

    async def upsert(self, profile: ProfileConfig, guard: RunGuardMiddleware) -> None:
        self._gateway.set_profile_middleware(profile.path, [guard])
        verifier: Any = build_profile_auth([profile.path], token_store=self._tokens).get(
            profile.path
        )
        await self._gateway.upsert_profile(
            profile.path,
            profile.vaults,
            label=profile.label,
            stash=profile.stash,
            messenger=profile.messenger,
            telegram=profile.telegram,
            upstreams=profile.upstreams,
            auth=verifier,
        )

    async def remove(self, path: str) -> None:
        await self._gateway.remove_profile(path)
        self._gateway.set_profile_middleware(path, [])


def agents_home(home: Path) -> Path:
    """Where agents keep their per-agent files (spending ledgers)."""
    return home / "agents"


__all__ = ["GatewayProfileHost", "agents_home"]
