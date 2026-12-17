"""How the hub builds its agent service (SPEC-704), next to the curator's.

:class:`GatewayProfileHost` mounts each agent's profile on the dynamic
gateway — never persisted to ``config.yaml``, always with a token check of
its own (the run's short-lived token, also on a hub whose other profiles
check none), and with the run guard attached before the first build.
"""

from __future__ import annotations

from pathlib import Path
from typing import Any

from fastmcp.server.auth import AccessToken, TokenVerifier

from ..auth.store import TokenStore
from ..auth.verifier import PalaiaTokenVerifier
from ..gateway.config import ProfileConfig
from ..gateway.dynamic import DynamicGateway, ProfileExistsError
from ..oauth.verifier import ProfileAuth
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

    def user_profile_exists(self, path: str) -> bool:
        """A profile of the person's own (config.yaml) already uses ``path``."""
        return not self._gateway.is_agent_profile(path) and any(
            p.path == path for p in self._gateway.config.profiles
        )

    def owns(self, path: str) -> bool:
        """The gateway holds ``path`` as a palaia agent's own profile."""
        return self._gateway.is_agent_profile(path)

    async def upsert(self, profile: ProfileConfig, guard: RunGuardMiddleware) -> None:
        # Only the current run's own token passes the profile's entry, for
        # every MCP method (tools, resources, prompts): outside a run, or
        # with any other key for the profile, the profile answers 401.
        verifier: Any = ProfileAuth(verifiers=[RunTokenVerifier(self._tokens, profile.path, guard)])
        try:
            # Who owns the path, the guard and the "no admin tools" mark are
            # settled by the gateway under the lock of the change (#1090).
            await self._gateway.upsert_profile(
                profile.path,
                profile.vaults,
                label=profile.label,
                stash=profile.stash,
                messenger=profile.messenger,
                telegram=profile.telegram,
                upstreams=profile.upstreams,
                auth=verifier,
                agent_middleware=[guard],
            )
        except ProfileExistsError as exc:
            raise ValueError(str(exc)) from exc

    async def remove(self, path: str) -> None:
        if not self._gateway.is_agent_profile(path):
            return
        await self._gateway.remove_profile(path)


class RunTokenVerifier(TokenVerifier):
    """An agent profile's entry: the run's own short-lived token, nothing else.

    It wraps the profile's :class:`~palaia_hub.auth.verifier.PalaiaTokenVerifier`
    and admits a token only while it is the token of the run the profile
    is in (:meth:`RunGuardMiddleware.admits`). Checked on every request, so
    a lasting key for the profile reaches neither its tools nor the
    resources and prompts of a server mounted on it.
    """

    def __init__(self, tokens: TokenStore, profile: str, guard: RunGuardMiddleware) -> None:
        super().__init__()
        self._inner = PalaiaTokenVerifier(tokens, profile)
        self._guard = guard

    async def verify_token(self, token: str) -> AccessToken | None:
        access = await self._inner.verify_token(token)
        if access is None or not self._guard.admits(access.client_id):
            return None
        return access


def agents_home(home: Path) -> Path:
    """Where agents keep their per-agent files (spending ledgers)."""
    return home / "agents"


__all__ = ["GatewayProfileHost", "RunTokenVerifier", "agents_home"]
