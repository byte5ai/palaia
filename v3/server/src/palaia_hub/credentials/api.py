"""The dashboard's credential surface, ``/api/credentials`` (SPEC-705).

Behind the admin session like every ``/api`` route. **Write-only for
values**: ``PUT /api/credentials/{name}/value`` is the one place a value
travels inbound, and no response model here has a field a value could be
placed in — a listing shows a credential's shape, whether it has a value and
when it was set.

Where a credential may go (hosts, paths), who may use it (grants), its rules,
pausing and its value are set here and nowhere else: the admin tools stand
only for creating a credential's *shape* (``palaia_credential_prepare``), so
no AI app — even one with admin rights — can widen what it may use
(``palaia_hub.admin.catalog.ROUTE_EXCEPTIONS``).

**Only for a signed-in owner** (SPEC-705 "Safety"). Every route here needs a
real owner session (:func:`palaia_hub.admin_session.require_owner_session`),
also in Locked mode without dashboard sign-in and during the first-start
window, where the admin session gate lets everyone on the private network
through: who may use a credential is not a setting anyone on the network may
change. The one other caller is ``palaia_credential_prepare``, an admin tool
whose connection holds ``hub:admin``. Without sign-in the routes answer 403
and the dashboard offers to turn sign-in on. A request that does not fit its
model is answered without quoting it (:mod:`palaia_hub.security.
quiet_validation`): a value sent in the wrong type would otherwise come back
in the 422.
"""

from __future__ import annotations

import time
from typing import Any, Literal

from fastapi import APIRouter, HTTPException, Query, Response
from pydantic import BaseModel, ConfigDict, Field

from ..admin_session import owner_only_route, require_owner_session
from ..i18n import define_messages
from .models import MAX_SIZE_LIMIT_MB, Credential, Grant, GrantKind, Rule
from .presets import PRESETS, field_label, preset_description, preset_label
from .service import CredentialService, plain_error
from .store import _T as _STORE_T
from .store import CredentialError, JournalEntry

#: The 403 every route here answers without an owner session.
_T = define_messages(
    "credentials.api",
    {
        "en": {
            "owner_only": "Only a signed-in owner can manage credentials, and nobody "
            "is signed in to this dashboard: without sign-in, anyone on your network "
            "could decide who may use your keys. Fix: turn on sign-in in Settings › "
            "Access & sign-in, then sign in.",
        },
        "de": {
            "owner_only": "Nur ein angemeldeter Eigentümer kann Zugangsdaten "
            "verwalten, und in diesem Dashboard ist niemand angemeldet: Ohne Anmeldung "
            "könnte jeder in deinem Netzwerk bestimmen, wer deine Schlüssel nutzen "
            "darf. Lösung: schalte die Anmeldung unter Einstellungen › Zugang & "
            "Anmeldung ein und melde dich dann an.",
        },
        "es": {
            "owner_only": "Solo un propietario con sesión iniciada puede gestionar "
            "credenciales, y nadie ha iniciado sesión en este panel: sin inicio de "
            "sesión, cualquiera de tu red podría decidir quién usa tus claves. "
            "Solución: activa el inicio de sesión en Ajustes › Acceso e inicio de "
            "sesión y luego inicia sesión.",
        },
        "fr": {
            "owner_only": "Seul un propriétaire connecté peut gérer les identifiants, "
            "et personne n'est connecté à ce tableau de bord : sans connexion, "
            "n'importe qui sur ton réseau pourrait décider qui peut utiliser tes clés. "
            "Solution : active la connexion dans Réglages › Accès et connexion, puis "
            "connecte-toi.",
        },
        "it": {
            "owner_only": "Solo un proprietario che ha effettuato l'accesso può "
            "gestire le credenziali, e nessuno ha effettuato l'accesso a questo "
            "dashboard: senza accesso, chiunque nella tua rete potrebbe decidere chi "
            "usa le tue chiavi. Soluzione: attiva l'accesso in Impostazioni › Accesso "
            "e login, poi accedi.",
        },
    },
)

OWNER_ONLY_DETAIL = _T.text("owner_only", locale="en")

_ERROR_STATUS = {
    "not_found": 404,
    "exists": 409,
    "invalid": 422,
    "backup_password_missing": 409,
}


class FieldOut(BaseModel):
    key: str
    label: str


class HeaderFormOut(BaseModel):
    name: str
    template: str


class RuleIn(BaseModel):
    model_config = ConfigDict(extra="forbid")

    id: str | None = Field(default=None, pattern=r"^[a-z0-9]{1,16}$")
    method: str = "*"
    path_prefix: str = "/"
    action: Literal["allow", "block", "limit"] = "allow"
    per_day: int | None = Field(default=None, ge=1, le=1_000_000)


class RuleOut(BaseModel):
    id: str
    method: str
    path_prefix: str
    action: str
    per_day: int | None
    #: Requests counted against a daily limit today.
    used_today: int


class GrantIn(BaseModel):
    model_config = ConfigDict(extra="forbid")

    kind: GrantKind
    id: str = Field(min_length=1, max_length=128)
    #: For an AI-app connection: the generation the dashboard showed
    #: (``GET /api/gateway/profiles``), so a form loaded before the
    #: connection was deleted cannot grant a new one under the same path.
    generation: str | None = Field(default=None, max_length=64)


class GrantOut(BaseModel):
    kind: str
    id: str
    generation: str | None = None


class EnvOut(BaseModel):
    name: str
    placeholder: str


class CredentialOut(BaseModel):
    """A credential's shape. There is no value field, by design."""

    name: str
    purpose: str
    preset: str
    fields: list[FieldOut]
    hosts: list[str]
    path_prefixes: list[str]
    #: Whether it may be sent to a host on a private network (issue #933).
    private_network: bool
    headers: list[HeaderFormOut]
    query_param: str | None
    env: list[EnvOut]
    rules: list[RuleOut]
    grants: list[GrantOut]
    paused: bool
    size_limit_mb: int
    has_value: bool
    value_set_at: float | None
    created_at: float
    updated_at: float
    #: Where the owner manages it (and types its value) in the dashboard.
    dashboard_url: str


class PresetOut(BaseModel):
    id: str
    label: str
    description: str
    fields: list[FieldOut]
    hosts: list[str] | None
    #: The header the value goes into; ``None`` for a query-parameter preset.
    header: str | None
    editable_header: bool
    #: The query parameter the value goes into; ``None`` for a header preset.
    query_param: str | None
    editable_query_param: bool
    editable_env: bool
    env: list[str]


class DeviceOut(BaseModel):
    id: str
    name: str
    platform: str


class CredentialsOverview(BaseModel):
    credentials: list[CredentialOut]
    presets: list[PresetOut]
    devices: list[DeviceOut]
    backup_password_set: bool
    backup_password_url: str
    max_size_limit_mb: int


class CreateCredentialRequest(BaseModel):
    """``POST /api/credentials``: a credential's shape. Never its value."""

    model_config = ConfigDict(extra="forbid")

    name: str = Field(description="Lowercase letters, digits and -, e.g. 'higgsfield-api'.")
    preset: str = Field(default="bearer", description="One of: bearer, header, query, higgsfield.")
    purpose: str = Field(default="", max_length=300, description="What it is for, shown to agents.")
    hosts: list[str] | None = Field(
        default=None, description="Exact host names it may be sent to (https only)."
    )
    path_prefixes: list[str] | None = Field(
        default=None, description="Optional path prefixes, like /v1/. Default: every path."
    )
    header_name: str | None = Field(
        default=None, description="For the 'header' preset: the header the key goes into."
    )
    query_param: str | None = Field(
        default=None,
        description="For the 'query' preset: the URL query parameter the key goes into, "
        "like api_key.",
    )
    env: list[str] | None = Field(
        default=None, description="Environment variable names programs read it from."
    )
    size_limit_mb: int | None = Field(default=None, ge=1, le=MAX_SIZE_LIMIT_MB)
    private_network: bool = Field(
        default=False,
        description="Allow hosts whose addresses are on a private network (your own service).",
    )


class UpdateCredentialRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    purpose: str | None = Field(default=None, max_length=300)
    hosts: list[str] | None = None
    path_prefixes: list[str] | None = None
    private_network: bool | None = None
    header_name: str | None = None
    query_param: str | None = None
    env: list[str] | None = None
    size_limit_mb: int | None = Field(default=None, ge=1, le=MAX_SIZE_LIMIT_MB)


class SetValueRequest(BaseModel):
    """``PUT /api/credentials/{name}/value`` — the one place a value travels in."""

    model_config = ConfigDict(extra="forbid")

    values: dict[str, str]


class SetGrantsRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    grants: list[GrantIn]


class SetRulesRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    rules: list[RuleIn]


class SetPausedRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    paused: bool


class JournalEntryOut(BaseModel):
    ts: float
    credential: str
    caller_kind: str
    caller_id: str
    caller_name: str
    method: str
    host: str
    path: str
    status: int | None
    outcome: str
    reason: str
    bytes_sent: int
    bytes_received: int
    via: str


def _error(exc: CredentialError) -> HTTPException:
    return HTTPException(status_code=_ERROR_STATUS.get(exc.code, 400), detail=str(exc))


def credential_out(service: CredentialService, credential: Credential) -> CredentialOut:
    day = time.strftime("%Y-%m-%d", time.localtime())
    counts = service.store.counts(credential.name, day)
    return CredentialOut(
        name=credential.name,
        purpose=credential.purpose,
        preset=credential.preset,
        fields=[
            FieldOut(key=f.key, label=field_label(credential.preset, f)) for f in credential.fields
        ],
        hosts=list(credential.binding.hosts),
        path_prefixes=list(credential.binding.path_prefixes),
        private_network=credential.binding.private_network,
        headers=[
            HeaderFormOut(name=h.name, template=h.template) for h in credential.binding.headers
        ],
        query_param=credential.binding.query.param if credential.binding.query else None,
        env=[EnvOut(name=e.name, placeholder=e.placeholder) for e in credential.env],
        rules=[
            RuleOut(
                id=r.id,
                method=r.method,
                path_prefix=r.path_prefix,
                action=r.action,
                per_day=r.per_day,
                used_today=counts.get(r.id, 0),
            )
            for r in credential.rules
        ],
        grants=[GrantOut(kind=g.kind, id=g.id, generation=g.generation) for g in credential.grants],
        paused=credential.paused,
        size_limit_mb=credential.size_limit_mb,
        has_value=service.store.has_values(credential),
        value_set_at=credential.value_set_at,
        created_at=credential.created_at,
        updated_at=credential.updated_at,
        dashboard_url=service.dashboard_link(credential.name),
    )


def _journal_out(entry: JournalEntry) -> JournalEntryOut:
    return JournalEntryOut(**entry.as_dict())


def _rules(rules: list[RuleIn]) -> list[Rule]:
    try:
        return [
            Rule(
                id=r.id or f"r{index + 1}",
                method=r.method,
                path_prefix=r.path_prefix,
                action=r.action,
                per_day=r.per_day,
            )
            for index, r in enumerate(rules)
        ]
    except ValueError as exc:
        raise CredentialError("invalid", plain_error(exc)) from None


def build_credentials_router(service: CredentialService) -> APIRouter:
    router = APIRouter(
        tags=["credentials"],
        dependencies=[require_owner_session(_T.later("owner_only"))],
        route_class=owner_only_route(_T.later("owner_only")),
    )

    @router.get("/api/credentials", response_model=CredentialsOverview)
    async def list_credentials() -> CredentialsOverview:
        return CredentialsOverview(
            credentials=[credential_out(service, c) for c in service.store.all()],
            presets=[
                PresetOut(
                    id=p.id,
                    label=preset_label(p),
                    description=preset_description(p),
                    fields=[FieldOut(key=f.key, label=field_label(p.id, f)) for f in p.fields],
                    hosts=list(p.hosts) if p.hosts is not None else None,
                    header=p.headers[0].name if p.headers else None,
                    editable_header=p.editable_header,
                    query_param=p.query.param if p.query is not None else None,
                    editable_query_param=p.editable_query_param,
                    editable_env=p.editable_env,
                    env=[e.name for e in p.env("name")],
                )
                for p in PRESETS.values()
            ],
            devices=[
                DeviceOut(id=d.id, name=d.name, platform=d.platform)
                for d in service.devices.list_devices()
            ],
            backup_password_set=service.backup_password_ready(),
            backup_password_url=service.backup_password_link(),
            max_size_limit_mb=MAX_SIZE_LIMIT_MB,
        )

    @router.post("/api/credentials", response_model=CredentialOut, status_code=201)
    async def create_credential(body: CreateCredentialRequest) -> CredentialOut:
        try:
            created = service.create(
                name=body.name,
                preset=body.preset,
                purpose=body.purpose,
                hosts=body.hosts,
                path_prefixes=body.path_prefixes,
                header_name=body.header_name,
                query_param=body.query_param,
                env=body.env,
                size_limit_mb=body.size_limit_mb,
                private_network=body.private_network,
            )
        except CredentialError as exc:
            raise _error(exc) from None
        return credential_out(service, created)

    @router.get("/api/credentials/journal", response_model=list[JournalEntryOut])
    async def journal(limit: int = Query(200, ge=1, le=1000)) -> list[JournalEntryOut]:
        return [_journal_out(e) for e in service.store.journal(limit=limit)]

    @router.get("/api/credentials/{name}", response_model=CredentialOut)
    async def get_credential(name: str) -> CredentialOut:
        try:
            return credential_out(service, service.store.require(name))
        except CredentialError as exc:
            raise _error(exc) from None

    @router.patch("/api/credentials/{name}", response_model=CredentialOut)
    async def update_credential(name: str, body: UpdateCredentialRequest) -> CredentialOut:
        try:
            updated = service.update(
                name,
                purpose=body.purpose,
                hosts=body.hosts,
                path_prefixes=body.path_prefixes,
                header_name=body.header_name,
                query_param=body.query_param,
                env=body.env,
                size_limit_mb=body.size_limit_mb,
                private_network=body.private_network,
            )
        except CredentialError as exc:
            raise _error(exc) from None
        return credential_out(service, updated)

    @router.put("/api/credentials/{name}/value", response_model=CredentialOut)
    async def set_value(name: str, body: SetValueRequest) -> CredentialOut:
        try:
            updated = service.set_values(name, body.values)
        except CredentialError as exc:
            raise _error(exc) from None
        return credential_out(service, updated)

    @router.put("/api/credentials/{name}/grants", response_model=CredentialOut)
    async def set_grants(name: str, body: SetGrantsRequest) -> CredentialOut:
        try:
            updated = await service.set_grants(
                name, [Grant(kind=g.kind, id=g.id, generation=g.generation) for g in body.grants]
            )
        except CredentialError as exc:
            raise _error(exc) from None
        return credential_out(service, updated)

    @router.put("/api/credentials/{name}/rules", response_model=CredentialOut)
    async def set_rules(name: str, body: SetRulesRequest) -> CredentialOut:
        try:
            updated = service.set_rules(name, _rules(body.rules))
        except CredentialError as exc:
            raise _error(exc) from None
        return credential_out(service, updated)

    @router.put("/api/credentials/{name}/paused", response_model=CredentialOut)
    async def set_paused(name: str, body: SetPausedRequest) -> CredentialOut:
        try:
            updated = service.set_paused(name, body.paused)
        except CredentialError as exc:
            raise _error(exc) from None
        return credential_out(service, updated)

    @router.delete("/api/credentials/{name}", status_code=204)
    async def delete_credential(name: str) -> Response:
        if not await service.delete(name):
            raise HTTPException(status_code=404, detail=_STORE_T("not_found"))
        return Response(status_code=204)

    @router.get("/api/credentials/{name}/journal", response_model=list[JournalEntryOut])
    async def credential_journal(
        name: str, limit: int = Query(200, ge=1, le=1000)
    ) -> list[JournalEntryOut]:
        return [_journal_out(e) for e in service.store.journal(credential=name, limit=limit)]

    return router


def describe_for_tools(service: CredentialService, profile: str) -> list[dict[str, Any]]:
    """The credentials granted to an AI-app profile, as ``palaia_credentials_list`` shows them."""
    generation = service.profile_generation_of(profile)
    return [
        service.describe(c)
        for c in service.store.all()
        if c.granted_to("profile", profile, generation)
    ]


__all__ = [
    "OWNER_ONLY_DETAIL",
    "CreateCredentialRequest",
    "CredentialOut",
    "build_credentials_router",
    "credential_out",
    "describe_for_tools",
]
