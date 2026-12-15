"""``/api/backup/vault-remotes`` — push a vault to a git repository (issue #438).

The dashboard's Backups screen configures, runs and removes the push of each
vault into a git repository the owner names (:mod:`palaia_hub.vault_remote`):

* ``GET /api/backup/vault-remotes`` — every vault, with its push if one is
  set up and how the last push went. Never a token, only whether one is
  stored.
* ``PUT /api/backup/vault-remotes/{vault}`` — set or change the repository
  URL, branch, user name and (write-only) token.
* ``DELETE /api/backup/vault-remotes/{vault}`` — stop pushing, delete the token.
* ``POST /api/backup/vault-remotes/{vault}/push`` — push now. 409 while that
  vault is already being pushed.

Same posture as the rest of ``/api/backup`` (:mod:`palaia_hub.backup_api`):
only a signed-in owner reaches it. Every route asks per request whether the
admin session gate admitted a signed-in owner
(:func:`palaia_hub.admin_session.require_owner_session`) and refuses with 403
otherwise — never trusting how the hub started: the gate can be mounted and
still let every caller through, in the first-start window before an owner
account exists (SPEC-705 B1). The token entered here can write to the
owner's repository; handing that form to anyone who can reach the hub would
be the same mistake as handing out the archive.

Mounted only when the hub has both a vault registry and a secret store —
there is nothing to push without the first and nowhere to keep the token
without the second.
"""

from __future__ import annotations

from typing import Any, Literal

from fastapi import APIRouter, HTTPException
from pydantic import BaseModel, ConfigDict, Field
from starlette.concurrency import run_in_threadpool

from .admin_session import require_owner_session
from .backup_schedule import MANUAL_TRIGGER
from .security.quiet_validation import QuietValidationRoute
from .upstream.secrets import SecretStoreError
from .vault_remote import VaultRemoteBusyError, VaultRemoteError, VaultRemotes

VAULT_REMOTES_PATH = "/api/backup/vault-remotes"
VAULT_REMOTE_PATH = "/api/backup/vault-remotes/{vault}"
VAULT_REMOTE_PUSH_PATH = "/api/backup/vault-remotes/{vault}/push"
VAULT_REMOTE_LEGACY_PATH = "/api/backup/vault-remotes/{vault}/legacy-secret"

UNGATED_VAULT_REMOTES_DETAIL = (
    "Only a signed-in owner can copy memories to a git repository: the access "
    "token entered here can write to your repository. Fix: sign in to the "
    "dashboard, or turn on sign-in in Settings › Access & sign-in."
)


class VaultRemoteIn(BaseModel):
    """What the Backups screen sends. ``token`` is write-only: it goes to the
    encrypted secret store and is never sent back."""

    model_config = ConfigDict(extra="forbid")

    url: str = Field(min_length=1, max_length=2048)
    branch: str | None = Field(default=None, max_length=200)
    username: str | None = Field(default=None, max_length=100)
    token: str | None = Field(default=None, max_length=4096)


class LegacySecretIn(BaseModel):
    """The owner's answer for an rc15 secret both a push and a connector
    named (#986): it is the push's token, or the connector's key."""

    model_config = ConfigDict(extra="forbid")

    use_for: Literal["push", "connector"]


def build_vault_remote_router(remotes: VaultRemotes) -> APIRouter:
    """Build the ``/api/backup/vault-remotes`` router.

    Args:
        remotes: the hub's configured vault pushes.
    """
    router = APIRouter(
        tags=["backup"],
        dependencies=[require_owner_session(UNGATED_VAULT_REMOTES_DETAIL)],
        route_class=QuietValidationRoute,
    )

    def _one(vault: str) -> dict[str, Any]:
        for entry in remotes.describe():
            if entry["vault"] == vault:
                return entry
        raise HTTPException(status_code=404, detail="There is no vault with this name on this hub.")

    @router.get(VAULT_REMOTES_PATH)
    async def list_vault_remotes() -> dict[str, Any]:
        return {"vaults": remotes.describe()}

    @router.put(VAULT_REMOTE_PATH)
    async def configure_vault_remote(vault: str, body: VaultRemoteIn) -> dict[str, Any]:
        try:
            await run_in_threadpool(
                remotes.configure,
                vault,
                url=body.url,
                branch=body.branch,
                username=body.username,
                token=body.token,
            )
        except (VaultRemoteError, SecretStoreError) as exc:
            raise HTTPException(status_code=422, detail=str(exc)) from exc
        return _one(vault)

    @router.delete(VAULT_REMOTE_PATH)
    async def remove_vault_remote(vault: str) -> dict[str, Any]:
        if not await run_in_threadpool(remotes.remove, vault):
            raise HTTPException(
                status_code=404, detail="This vault is not pushed to a git repository."
            )
        return {"removed": vault}

    @router.post(VAULT_REMOTE_LEGACY_PATH)
    async def decide_legacy_secret(vault: str, body: LegacySecretIn) -> dict[str, Any]:
        """Say what the secret ``vault-remote.<vault>`` is (#986)."""
        try:
            await run_in_threadpool(remotes.decide_legacy_secret, vault, use_for=body.use_for)
        except (VaultRemoteError, SecretStoreError) as exc:
            raise HTTPException(status_code=422, detail=str(exc)) from exc
        return _one(vault)

    @router.post(VAULT_REMOTE_PUSH_PATH)
    async def push_vault(vault: str) -> dict[str, Any]:
        """Push one vault now, on a worker thread (a push is network I/O)."""
        if remotes.get(vault) is None:
            raise HTTPException(
                status_code=404,
                detail=(
                    "This vault is not pushed to a git repository. Fix: set one up "
                    "on the Backups screen first."
                ),
            )
        try:
            record = await run_in_threadpool(remotes.push, vault, trigger=MANUAL_TRIGGER)
        except VaultRemoteBusyError as exc:
            raise HTTPException(status_code=409, detail=str(exc)) from exc
        except VaultRemoteError as exc:
            # The owner's repository refused, or could not be reached: the
            # request was fine, this hub could not carry it out.
            raise HTTPException(status_code=500, detail=str(exc)) from exc
        return {"vault": vault, **record.to_json()}

    return router


__all__ = [
    "UNGATED_VAULT_REMOTES_DETAIL",
    "VAULT_REMOTES_PATH",
    "VAULT_REMOTE_PATH",
    "VAULT_REMOTE_PUSH_PATH",
    "VaultRemoteIn",
    "build_vault_remote_router",
]
