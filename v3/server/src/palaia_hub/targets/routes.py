"""REST surface for agent targets (issue #1103), mounted at ``/api/targets``.

Every response carries secret *names* only. A target in use by an
automation or a Telegram rule cannot be deleted; the refusal names who uses
it.

**Creating or changing a target needs a signed-in owner** (SPEC-705
"Safety"), in every mode: a target decides which stored secret goes to
which address, and whether palaia may reach its own network. In the
``locked`` posture without sign-in everyone on the network uses the
dashboard; such a caller could otherwise bind a secret to an address of its
own and run a test call to read it. The refusal comes before the body is
read (:func:`palaia_hub.admin_session.owner_only_route`). The one other
caller is an admin tool, whose connection holds ``hub:admin``
(:data:`palaia_hub.admin_session.ADMIN_TOOL_OWNER`). Reading, testing,
switching and deleting an owner's target stay open, as before: none of them
sends a secret anywhere the owner did not choose.

**A refusal never repeats the request** (:mod:`palaia_hub.security.
quiet_validation`): a token typed into a plain header value would otherwise
come back in the 422, and from there into the admin journal. Only the
target model's own sentences (:class:`~palaia_hub.targets.models.
TargetConfigError`, which never quote what was sent) are passed on.
"""

from __future__ import annotations

from collections.abc import Callable, Sequence
from typing import Any

from fastapi import APIRouter, HTTPException
from pydantic import BaseModel, ConfigDict, Field

from ..admin_session import owner_only_route
from ..i18n import define_messages
from ..security.quiet_validation import QuietValidationRoute, describe_errors
from .models import KindInfo, TargetConfig, TargetConfigError, TargetInfo
from .service import TargetService
from .store import TargetError, TargetNotFoundError

#: Who uses a target: one plain-language line per automation or rule.
UsersOf = Callable[[str], list[str]]


class TargetRequest(BaseModel):
    """A target to create, or what one becomes."""

    model_config = ConfigDict(extra="forbid")

    target: TargetConfig


class SetEnabledRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    enabled: bool


class TestRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    #: What to send. Empty sends palaia's own short test message.
    text: str = Field("", max_length=4000)


_T = define_messages(
    "targets_routes",
    {
        "en": {
            "in_use": (
                "target {name!r} is still used by: {users}. Fix: point those at another "
                "target, or remove them, first."
            ),
            "owner_only": (
                "Only a signed-in owner can add or change an agent target, and nobody is "
                "signed in to this dashboard: a target decides where your stored keys are "
                "sent, so without sign-in anyone on your network could send them to an "
                "address of their own. Fix: turn on sign-in in Settings › Access & sign-in, "
                "then sign in."
            ),
        },
        "de": {
            "in_use": (
                "Das Ziel {name!r} wird noch genutzt von: {users}. Lösung: Richte diese zuerst "
                "auf ein anderes Ziel oder entferne sie."
            ),
            "owner_only": (
                "Nur ein angemeldeter Inhaber kann ein Agenten-Ziel anlegen oder ändern, und "
                "in diesem Dashboard ist niemand angemeldet: Ein Ziel bestimmt, wohin deine "
                "gespeicherten Schlüssel gehen, also könnte ohne Anmeldung jeder in deinem "
                "Netzwerk sie an eine eigene Adresse schicken. Lösung: Schalte die Anmeldung "
                "unter Einstellungen › Zugang & Anmeldung ein und melde dich dann an."
            ),
        },
        "es": {
            "in_use": (
                "El destino {name!r} aún lo usan: {users}. Solución: apúntalos antes a otro "
                "destino o quítalos."
            ),
            "owner_only": (
                "Solo un propietario con la sesión iniciada puede añadir o cambiar un destino "
                "de agente, y nadie ha iniciado sesión en este panel: un destino decide a "
                "dónde van tus claves guardadas, así que sin inicio de sesión cualquiera en tu "
                "red podría enviarlas a una dirección propia. Solución: activa el inicio de "
                "sesión en Ajustes › Acceso e inicio de sesión y luego inicia sesión."
            ),
        },
        "fr": {
            "in_use": (
                "La cible {name!r} est encore utilisée par : {users}. Solution : dirige-les "
                "d'abord vers une autre cible, ou retire-les."
            ),
            "owner_only": (
                "Seul un propriétaire connecté peut ajouter ou modifier une cible d'agent, et "
                "personne n'est connecté à ce tableau de bord : une cible décide où vont tes "
                "clés enregistrées, donc sans connexion n'importe qui sur ton réseau pourrait "
                "les envoyer à sa propre adresse. Solution : active la connexion dans "
                "Réglages › Accès et connexion, puis connecte-toi."
            ),
        },
        "it": {
            "in_use": (
                "La destinazione {name!r} è ancora usata da: {users}. Soluzione: prima "
                "indirizzali verso un'altra destinazione o rimuovili."
            ),
            "owner_only": (
                "Solo un proprietario che ha effettuato l'accesso può aggiungere o modificare "
                "una destinazione agente, e in questa dashboard non ha effettuato l'accesso "
                "nessuno: una destinazione decide dove vanno le tue chiavi salvate, quindi "
                "senza accesso chiunque nella tua rete potrebbe inviarle a un proprio "
                "indirizzo. Soluzione: attiva l'accesso in Impostazioni › Accesso e login, "
                "poi accedi."
            ),
        },
    },
)


def describe_target_errors(errors: Sequence[Any], declared: set[str]) -> str:
    """The 422's sentence: the target model's own refusals, which quote
    nothing that was sent, and the quiet description of anything else."""
    own: list[str] = []
    other: list[Any] = []
    for error in errors:
        reason = error.get("ctx", {}).get("error") if isinstance(error, dict) else None
        if isinstance(reason, TargetConfigError):
            sentence = str(reason)
            if sentence not in own:
                own.append(sentence)
        else:
            other.append(error)
    if other or not own:
        own.append(describe_errors(other, declared))
    return " ".join(own)


class TargetRoute(QuietValidationRoute):
    """A route whose 422 says what to fix without repeating the request."""

    def describe(self, errors: Sequence[Any], declared: set[str]) -> str:
        return describe_target_errors(errors, declared)


#: :class:`TargetRoute` that refuses without an owner session first, before
#: the body is read (module docstring).
OwnerTargetRoute = owner_only_route(_T.later("owner_only"), base=TargetRoute)


def build_targets_router(service: TargetService, *, users_of: UsersOf | None = None) -> APIRouter:
    router = APIRouter(prefix="/api/targets", tags=["targets"], route_class=TargetRoute)
    store = service.store

    def not_found(exc: TargetError) -> HTTPException:
        return HTTPException(status_code=404, detail=str(exc))

    @router.get("", response_model=list[TargetInfo])
    async def list_targets() -> list[TargetInfo]:
        return [service.info(t) for t in store.records()]

    @router.get("/kinds", response_model=list[KindInfo])
    async def kinds() -> list[KindInfo]:
        return service.kinds()

    @router.get("/{name}", response_model=TargetInfo)
    async def get_target(name: str) -> TargetInfo:
        try:
            return service.info(store.require(name))
        except TargetNotFoundError as exc:
            raise not_found(exc) from exc

    async def create_target(body: TargetRequest) -> TargetInfo:
        try:
            record = store.create(body.target)
        except TargetError as exc:
            raise HTTPException(status_code=400, detail=str(exc)) from exc
        generation = record.session_generation()
        service.ledger.set_generation(record.name, generation, previous=generation)
        return service.info(record)

    router.add_api_route(
        "",
        create_target,
        methods=["POST"],
        response_model=TargetInfo,
        route_class_override=OwnerTargetRoute,
    )

    async def replace_target(name: str, body: TargetRequest) -> TargetInfo:
        old = store.get(name)
        try:
            record = store.replace(name, body.target)
        except TargetNotFoundError as exc:
            raise not_found(exc) from exc
        except TargetError as exc:
            raise HTTPException(status_code=400, detail=str(exc)) from exc
        # A target pointed at another agent must not continue the sessions it
        # kept for the old one; a new label or limit keeps them (issue #1154).
        previous = old.session_generation() if old is not None else ""
        service.ledger.set_generation(name, record.session_generation(), previous=previous)
        return service.info(record)

    router.add_api_route(
        "/{name}",
        replace_target,
        methods=["PUT"],
        response_model=TargetInfo,
        route_class_override=OwnerTargetRoute,
    )

    @router.patch("/{name}", response_model=TargetInfo)
    async def set_enabled(name: str, body: SetEnabledRequest) -> TargetInfo:
        try:
            return service.info(store.set_enabled(name, body.enabled))
        except TargetNotFoundError as exc:
            raise not_found(exc) from exc
        except TargetError as exc:
            raise HTTPException(status_code=400, detail=str(exc)) from exc

    @router.delete("/{name}", status_code=204)
    async def delete_target(name: str) -> None:
        try:
            store.require(name)
        except TargetNotFoundError as exc:
            raise not_found(exc) from exc
        users = users_of(name) if users_of is not None else []
        if users:
            raise HTTPException(
                status_code=409, detail=_T("in_use", name=name, users="; ".join(users))
            )
        store.delete(name)
        service.ledger.forget_target(name)

    @router.post("/{name}/test")
    async def test_target(name: str, body: TestRequest) -> dict[str, Any]:
        try:
            store.require(name)
        except TargetNotFoundError as exc:
            raise not_found(exc) from exc
        result = await service.test(name, body.text)
        return result.as_json()

    return router


__all__ = [
    "OwnerTargetRoute",
    "SetEnabledRequest",
    "TargetRoute",
    "TargetRequest",
    "TestRequest",
    "UsersOf",
    "build_targets_router",
    "describe_target_errors",
]
