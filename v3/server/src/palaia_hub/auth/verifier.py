"""Adapts :class:`~palaia_hub.auth.store.TokenStore` to fastmcp's own auth seam.

``fastmcp.server.auth.TokenVerifier`` is fastmcp's abstract base for "check
a bearer token, hand back an ``AccessToken`` or ``None``" — the same base
class its own ``JWTVerifier`` (OAuth/OIDC-issued JWTs) implements. Handing a
``TokenVerifier`` instance to ``FastMCP(auth=...)`` is what makes fastmcp's
own ``RequireAuthMiddleware``/``BearerAuthBackend`` enforce it: every
request to that profile's MCP endpoint needs a bearer token this verifier
accepts, and a missing/invalid one gets fastmcp's own RFC 6750-compliant
401 + ``WWW-Authenticate`` — none of that is reimplemented here.

**This is the upgrade seam the SPEC asks for.** A Phase-2 OAuth
authorization server hands its issued JWTs to fastmcp's existing
``JWTVerifier`` instead of a :class:`PalaiaTokenVerifier` — a different
``TokenVerifier`` subclass on the same ``FastMCP(auth=...)`` parameter.

Both verifiers call :meth:`TokenStore.averify`, never the synchronous
:meth:`TokenStore.verify`: its argon2 work would otherwise run on the event
loop, and every bearer token presented on the public MCP surface — valid or
not — would stall the hub's other requests for as long (issue #608).
Nothing downstream cares which one produced the ``AccessToken``:
:mod:`palaia_hub.gateway.build` mounts whatever verifier it is given, and
:mod:`palaia_hub.auth.enforcement` (the per-tool scope check) reads only
``AccessToken.scopes``/``.client_id`` off whatever came back. Swapping the
verifier is the entire migration.

Deliberately NOT ``fastmcp.server.auth.StaticTokenVerifier``: that class
keeps its tokens in a plaintext ``dict`` and says so in its own docstring
("Never use this in production — tokens are stored in plain text!"). SPEC-
108 requires argon2id-hashed storage, which is exactly what
:class:`TokenStore` (and nothing else in this codebase) does.
"""

from __future__ import annotations

from datetime import datetime

from fastmcp.server.auth import AccessToken, TokenVerifier

from ..profile_generations import GENERATION_CLAIM
from .models import TokenRecord
from .store import TokenStore


def issued_at(created_at: str) -> int | None:
    """A token record's ``created_at`` (ISO 8601, UTC) as epoch seconds."""
    try:
        return int(datetime.fromisoformat(created_at.replace("Z", "+00:00")).timestamp())
    except ValueError:
        return None


class PalaiaTokenVerifier(TokenVerifier):
    """Verifies a bearer token against ``store``, scoped to one MCP profile.

    Profile binding (SPEC-108 deliverable #2 — "a valid token bound to
    profile A cannot list/call profile B's tools") is enforced right here:
    one instance of this class is built per mounted profile (see
    :func:`palaia_hub.auth.wiring.build_profile_verifiers`), and a token
    whose record names a different profile fails verification exactly like
    an unknown or revoked one — indistinguishable to the client, all of
    them collapsing to fastmcp's standard 401.
    """

    def __init__(self, store: TokenStore, profile: str) -> None:
        super().__init__()
        self._store = store
        self._profile = profile

    async def verify_token(self, token: str) -> AccessToken | None:
        record = await self._store.averify(token)
        if record is None or record.profile != self._profile:
            return None
        return _access(token, record)


class RunTokenVerifier(TokenVerifier):
    """Admits only a live short-lived token issued for one profile.

    For a door only the hub's own background session may use: the
    consolidation profile (SPEC-702) "serves only the live short-lived token
    the hub mints for the run". :class:`PalaiaTokenVerifier` would also admit
    a persisted key created for that path, and a request it admits reaches
    every MCP method (``initialize``, resources, prompts), not only the
    tools the profile's guard checks (issue #1095). Here a persisted key, a
    revoked or expired run token and a run token of another profile all get
    fastmcp's standard 401 before MCP runs at all.
    """

    def __init__(self, store: TokenStore, profile: str) -> None:
        super().__init__()
        self._store = store
        self._profile = profile

    async def verify_token(self, token: str) -> AccessToken | None:
        record = self._store.verify_ephemeral(token)
        if record is None or record.profile != self._profile:
            return None
        return _access(token, record)


def _access(token: str, record: TokenRecord) -> AccessToken:
    """The ``AccessToken`` a profile's verifier hands fastmcp for ``record``."""
    # SPEC-705: the generation the key was issued to lets the profile's
    # auth refuse a key of an earlier profile under the same path
    # (`ProfileAuth`); `iat` is for the record.
    claims: dict[str, object] = {}
    iat = issued_at(record.created_at)
    if iat is not None:
        claims["iat"] = iat
    if record.generation is not None:
        claims[GENERATION_CLAIM] = record.generation
    return AccessToken(
        token=token,
        client_id=record.id,
        scopes=list(record.scopes),
        subject=record.name,
        claims=claims,
    )


class HubTokenVerifier(TokenVerifier):
    """Verifies a bearer token against ``store`` for the hub-wide mounts.

    The six hub-level MCP surfaces (``/mcp/stash``, ``/mcp/directory``,
    ``/mcp/messenger``, ``/mcp/hub``, ``/mcp/market``, ``/mcp/team`` — see
    :func:`palaia_hub.app.create_app`) are not profiles: every client of this
    hub shares them. So the credential check here is "a live ``plt_`` token
    for *any* profile on this hub", and what the token may then do is decided
    by its hub-level scopes (``stash:*``/``directory:*``/``messenger:*``,
    :mod:`palaia_hub.auth.scopes`) inside each tool, exactly as on a profile.
    A revoked, expired or unknown token collapses to fastmcp's standard 401,
    same as :class:`PalaiaTokenVerifier` (issue #313).

    A short-lived session token (:meth:`TokenStore.issue_ephemeral`, SPEC-701)
    is refused here outright: it is minted for one profile only, and the
    hub-wide mounts are not that profile.
    """

    def __init__(self, store: TokenStore) -> None:
        super().__init__()
        self._store = store

    async def verify_token(self, token: str) -> AccessToken | None:
        record = await self._store.averify(token)
        if record is None or self._store.is_ephemeral(record.id):
            return None
        # SPEC-705: a key of a deleted connection opens no hub-wide mount
        # either, revoked or not.
        if self._store.issued_to_ended(record):
            return None
        return AccessToken(
            token=token,
            client_id=record.id,
            scopes=list(record.scopes),
            subject=record.name,
        )


__all__ = ["HubTokenVerifier", "PalaiaTokenVerifier", "RunTokenVerifier", "issued_at"]
