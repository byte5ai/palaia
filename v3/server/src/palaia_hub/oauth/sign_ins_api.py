"""``GET /api/auth/sign-ins`` — the apps signed in through the browser (issue #703).

An app that connects with an access key shows up as connected once its key
is used (``/api/auth/tokens``' ``last_used_at``). An app that signs in with
the owner's palaia account instead — Claude Code added by its address, with
no key — has no key to look at, so the dashboard's connect panel would wait
forever. This read-only list is what it looks at instead: which apps are
signed in, for which tool set, since when.

It sits under ``/api/*``, so the admin session gate covers it like every
other dashboard route (:mod:`palaia_hub.admin_session`). It is mounted only
while the sign-in server runs; without one, nothing can be signed in and the
route answers 404, which the dashboard reads as "nobody is signed in".
"""

from __future__ import annotations

import asyncio

from fastapi import APIRouter

from .models import SignedInApp
from .service import AuthorizationServer

SIGN_INS_PATH = "/api/auth/sign-ins"


def build_sign_ins_router(server: AuthorizationServer) -> APIRouter:
    """Build the read-only router listing ``server``'s live sign-ins."""
    router = APIRouter(tags=["auth"])

    @router.get(SIGN_INS_PATH, response_model=list[SignedInApp])
    async def sign_ins() -> list[SignedInApp]:
        return await asyncio.to_thread(server.sign_ins)

    return router


__all__ = ["SIGN_INS_PATH", "build_sign_ins_router"]
