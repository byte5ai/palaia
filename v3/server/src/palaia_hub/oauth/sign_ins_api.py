"""``/api/auth/sign-ins`` — the apps signed in through the browser (issue #703).

An app that connects with an access key shows up as connected once its key
is used (``/api/auth/tokens``' ``last_used_at``). An app that signs in with
the owner's palaia account instead — Claude Code added by its address, with
no key — has no key to look at, so the dashboard's connect panel would wait
forever. This list is what it looks at instead: which apps are signed in,
for which tool set, since when.

The hub cannot tell whether the app still holds its sign-in: removing palaia
from Claude Code deletes the sign-in there without telling the hub, which
keeps it until it runs out. So the panel offers what an access key has too,
a way to take the access back: ``POST /api/auth/sign-ins/revoke`` signs an
app out of one tool set.

Both sit under ``/api/*``, so the admin session gate covers them like every
other dashboard route (:mod:`palaia_hub.admin_session`), and the revoke, a
change, passes the cross-site rule (JSON only,
:mod:`palaia_hub.security.cross_site`). They are mounted only while the
sign-in server runs; without one, nothing can be signed in and the routes
answer 404, which the dashboard reads as "nobody is signed in".
"""

from __future__ import annotations

import asyncio

from fastapi import APIRouter
from pydantic import BaseModel, ConfigDict, Field

from .models import SignedInApp
from .service import AuthorizationServer

SIGN_INS_PATH = "/api/auth/sign-ins"
SIGN_OUT_PATH = "/api/auth/sign-ins/revoke"


class SignOutRequest(BaseModel):
    """Which app to sign out, of which tool set."""

    model_config = ConfigDict(extra="forbid")

    client_id: str = Field(min_length=1, max_length=2048)
    profile: str = Field(min_length=1, max_length=200)


class SignOutResult(BaseModel):
    """How many of the app's sign-ins for that tool set were revoked."""

    model_config = ConfigDict(extra="forbid")

    revoked: int


def build_sign_ins_router(server: AuthorizationServer) -> APIRouter:
    """Build the router listing ``server``'s live sign-ins and revoking them."""
    router = APIRouter(tags=["auth"])

    @router.get(SIGN_INS_PATH, response_model=list[SignedInApp])
    async def sign_ins() -> list[SignedInApp]:
        return await asyncio.to_thread(server.sign_ins)

    @router.post(SIGN_OUT_PATH, response_model=SignOutResult)
    async def sign_out(body: SignOutRequest) -> SignOutResult:
        revoked = await asyncio.to_thread(server.revoke_app_sign_ins, body.client_id, body.profile)
        return SignOutResult(revoked=revoked)

    return router


__all__ = ["SIGN_INS_PATH", "SIGN_OUT_PATH", "build_sign_ins_router"]
