"""Stand in for the admin session gate having admitted a signed-in owner.

The credential and device routers require that admission in every mode
(SPEC-705 "Safety"; :func:`palaia_hub.admin_session.require_owner_session`).
Tests about what those routes *do* wrap their app in :class:`SignedInOwner`;
the tests about who may reach them (``tests/credentials/test_access.py``)
use a hub with the real gate and a real sign-in instead.
"""

from __future__ import annotations

from typing import Any

from palaia_hub.admin_session import OWNER_SCOPE_KEY

OWNER = "owner"


class SignedInOwner:
    """ASGI wrapper: every HTTP request arrives as the signed-in owner's."""

    def __init__(self, app: Any) -> None:
        self.app = app

    def __getattr__(self, name: str) -> Any:
        # `hub.app.router`, `hub.app.state`, … still reach the wrapped app.
        return getattr(self.app, name)

    async def __call__(self, scope: Any, receive: Any, send: Any) -> None:
        if scope["type"] in ("http", "websocket"):
            scope = {**scope, OWNER_SCOPE_KEY: OWNER}
        await self.app(scope, receive, send)
