"""The one place that decides whether a call may manage palaia (SPEC-703).

Every admin tool asks :meth:`AdminGuard.denial`, and nothing else decides:

* fastmcp asks it through each admin tool's component ``auth`` check
  (:meth:`AdminGuard.auth_check`), which is how a connection without the
  permission never sees the tools in ``tools/list`` and gets "unknown tool"
  when it names one anyway — on a profile served directly *and* behind
  ``find_tool``/``invoke_tool`` (semantic routing calls the same server's
  ``list_tools``/``call_tool``);
* every admin tool's own :meth:`~palaia_hub.admin.tools.AdminTool.run` asks
  it again before doing anything, so a path that skips fastmcp's component
  check (fastmcp skips it on the stdio transport) still refuses.

The rule is fail-closed. A call may manage palaia only when all of these hold:

1. it carries a verified access token — a profile mounted without a token
   check (``auth_enabled: false`` in Private mode) gets no admin tools at
   all, even though its other tools work without a token;
2. the token names ``hub:admin`` (:data:`palaia_hub.auth.scopes.HUB_ADMIN_SCOPE`);
3. the credential behind the token still grants it, asked afresh on every
   call: for a ``plt_`` token, its live record in the token store; for an
   OAuth access token, a live grant of that app for that tool set in the
   sign-in server's store. A token the owner revoked, or whose permission
   was taken back, is refused on its very next call — including an OAuth
   access token signed before the change, whose own claim cannot change.

Anything else — an unknown credential kind, a store that is missing, an
exception while looking — is a refusal.
"""

from __future__ import annotations

import logging
from dataclasses import dataclass
from typing import TYPE_CHECKING, Literal

from fastmcp.server.auth import AccessToken
from fastmcp.server.dependencies import get_http_request
from fastmcp.utilities.authorization import AuthContext

from ..auth.scopes import HUB_ADMIN_SCOPE
from ..auth.store import TOKEN_PREFIX, TokenError, TokenStore
from ..modes.cloud_entry import is_cloud_entry

if TYPE_CHECKING:  # pragma: no cover - typing only
    from ..oauth import AuthorizationServer

logger = logging.getLogger("palaia_hub.admin.guard")

#: What a refused call is told. Deliberately the same text for every reason:
#: it says what to do, not which of the checks failed.
REFUSED = (
    "This connection may not manage palaia. Fix: the owner allows it in the palaia "
    "dashboard under AI apps (the 'manage palaia' choice for this app), or when "
    "connecting the app."
)


@dataclass(frozen=True)
class AdminCaller:
    """Who is managing palaia: the connection behind the current call."""

    #: ``token``: a ``plt_`` access key; ``oauth``: an app signed in with the
    #: owner's account.
    kind: Literal["token", "oauth"]
    #: The token's id, or the app's OAuth ``client_id`` (both public).
    id: str
    #: The token's name, or the app's ``client_id`` again.
    name: str
    #: The tool set (profile) the connection uses, when known.
    profile: str | None
    #: The call came in through the cloud entry (the public tunnel).
    via_cloud_entry: bool

    def describe(self) -> dict[str, object]:
        return {
            "kind": self.kind,
            "id": self.id,
            "name": self.name,
            "profile": self.profile,
            "via_cloud_entry": self.via_cloud_entry,
        }


class AdminGuard:
    """Decides, per call, whether the connection may manage palaia.

    Args:
        token_store: the hub's ``plt_`` token store, or ``None`` when the hub
            checks no such tokens (then no ``plt_`` token is ever admitted).
        oauth_server: the sign-in server, or ``None`` (then no OAuth access
            token is ever admitted).
    """

    def __init__(
        self,
        *,
        token_store: TokenStore | None,
        oauth_server: AuthorizationServer | None,
    ) -> None:
        self._token_store = token_store
        self._oauth_server = oauth_server

    def denial(self, token: AccessToken | None) -> str | None:
        """``None`` when ``token``'s connection may manage palaia; else why not."""
        try:
            if self._admits(token):
                return None
        except Exception:  # noqa: BLE001 - fail closed on anything unexpected
            logger.exception("admin check failed; refusing the call")
        return REFUSED

    def _admits(self, token: AccessToken | None) -> bool:
        if token is None or HUB_ADMIN_SCOPE not in token.scopes:
            return False
        if token.token.startswith(f"{TOKEN_PREFIX}_"):
            if self._token_store is None:
                return False
            try:
                info = self._token_store.get(token.client_id)
            except TokenError:
                return False
            return info.revoked_at is None and HUB_ADMIN_SCOPE in info.scopes
        if self._oauth_server is None:
            return False
        audience = token.claims.get("aud")
        if not isinstance(audience, str) or not token.client_id:
            return False
        return self._oauth_server.grant_allows_hub_admin(token.client_id, audience)

    def auth_check(self, context: AuthContext) -> bool:
        """fastmcp's component ``auth`` hook: list and resolve only for admins."""
        return self.denial(context.token) is None

    def caller(self, token: AccessToken) -> AdminCaller:
        """Describe the connection behind an admitted ``token``."""
        if token.token.startswith(f"{TOKEN_PREFIX}_"):
            profile: str | None = None
            name = token.client_id
            if self._token_store is not None:
                try:
                    info = self._token_store.get(token.client_id)
                    profile, name = info.profile, info.name
                except TokenError:
                    pass
            return AdminCaller(
                kind="token",
                id=token.client_id,
                name=name,
                profile=profile,
                via_cloud_entry=_via_cloud_entry(),
            )
        audience = token.claims.get("aud")
        profile = (
            self._oauth_server.resources.profile_for_audience(audience)
            if self._oauth_server is not None and isinstance(audience, str)
            else None
        )
        return AdminCaller(
            kind="oauth",
            id=token.client_id,
            name=token.client_id,
            profile=profile,
            via_cloud_entry=_via_cloud_entry(),
        )


def _via_cloud_entry() -> bool:
    """Did the current MCP request come through the public tunnel's door?"""
    try:
        request = get_http_request()
    except RuntimeError:
        return False
    return is_cloud_entry(dict(request.scope))


__all__ = ["REFUSED", "AdminCaller", "AdminGuard"]
