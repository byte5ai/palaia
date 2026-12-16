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

from fastapi import APIRouter, HTTPException, Request
from pydantic import BaseModel, ConfigDict, Field

from ..auth.routes import refuse_admin_key_without_owner
from ..i18n import define_messages
from .models import SignedInApp
from .service import AuthorizationServer

SIGN_INS_PATH = "/api/auth/sign-ins"
SIGN_OUT_PATH = "/api/auth/sign-ins/revoke"
SIGN_IN_ADMIN_PATH = "/api/auth/sign-ins/admin"


#: The Clients screen's refusals, in the dashboard's language (issue 718).
_T = define_messages(
    "oauth.sign_ins_api",
    {
        "en": {
            "not_signed_in": (
                "That app is not signed in to this tool set. Fix: check the list of signed-in apps."
            ),
        },
        "de": {
            "not_signed_in": (
                "Diese App ist bei diesem Tool-Set nicht angemeldet. Lösung: prüf die Liste "
                "der angemeldeten Apps."
            ),
        },
        "es": {
            "not_signed_in": (
                "Esa app no ha iniciado sesión en este conjunto de herramientas. Solución: "
                "revisa la lista de apps con sesión iniciada."
            ),
        },
        "fr": {
            "not_signed_in": (
                "Cette app n'est pas connectée à cet ensemble d'outils. Solution : vérifie la "
                "liste des apps connectées."
            ),
        },
        "it": {
            "not_signed_in": (
                "Quell'app non ha effettuato l'accesso a questo set di strumenti. Soluzione: "
                "controlla l'elenco delle app che hanno effettuato l'accesso."
            ),
        },
    },
)


class SignOutRequest(BaseModel):
    """Which app to sign out, of which tool set."""

    model_config = ConfigDict(extra="forbid")

    client_id: str = Field(min_length=1, max_length=2048)
    profile: str = Field(min_length=1, max_length=200)


class SignInAdminRequest(BaseModel):
    """Let an app that signed in manage palaia through one tool set, or not (SPEC-703)."""

    model_config = ConfigDict(extra="forbid")

    client_id: str = Field(min_length=1, max_length=2048)
    profile: str = Field(min_length=1, max_length=200)
    allowed: bool


class SignInAdminResult(BaseModel):
    """How many of the app's sign-ins for that tool set now carry the choice."""

    model_config = ConfigDict(extra="forbid")

    sign_ins: int
    allowed: bool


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

    @router.post(SIGN_IN_ADMIN_PATH, response_model=SignInAdminResult)
    async def set_sign_in_admin(body: SignInAdminRequest, request: Request) -> SignInAdminResult:
        """SPEC-703: the Clients screen's "may manage palaia" for a signed-in app.

        Granting needs a signed-in owner, like a key that may manage palaia
        (:func:`palaia_hub.auth.routes.refuse_admin_key_without_owner`);
        taking it back does not.
        """
        if body.allowed:
            refuse_admin_key_without_owner(request)
        held = await asyncio.to_thread(
            server.set_app_hub_admin, body.client_id, body.profile, body.allowed
        )
        if not held:
            raise HTTPException(
                status_code=404,
                detail=_T("not_signed_in"),
            )
        return SignInAdminResult(sign_ins=held, allowed=body.allowed)

    return router


__all__ = ["SIGN_INS_PATH", "SIGN_IN_ADMIN_PATH", "SIGN_OUT_PATH", "build_sign_ins_router"]
