"""``/api/network`` — the network route in the dashboard (SPEC-709 "REST").

The two route credentials are never read back through these routes: the
dashboard sees only whether each is set. A new one travels write-only with
``PUT /api/network``, so the hub stores it together with the address it
belongs to, and only once that address is accepted.
"""

from __future__ import annotations

import logging
from collections.abc import Callable
from typing import Literal

from fastapi import APIRouter, HTTPException, Request
from pydantic import BaseModel, ConfigDict, Field, SecretStr, ValidationError

from ..upstream.api import SecretWriteGuard
from ..upstream.secrets import SecretStore, SecretStoreError
from .common import (
    AI_TOOLS,
    PROXY_PASSWORD_SECRET,
    TAILSCALE_AUTH_KEY_SECRET,
    RouteKind,
)
from .credentials import RouteChangeRefused, StaleSettings, said_both_ways
from .service import TOOL_LABELS, NetworkRouteService
from .settings import NetworkSettings, unusable_proxy_port

logger = logging.getLogger(__name__)

Override = Literal["default", "direct", "proxy", "tailscale"]
ComponentKind = Literal["hub", "addon", "aitool"]
ComponentState = Literal["ok", "failing", "unverified", "ignores", "not_enforced", "no_traffic"]


class NetworkComponentOut(BaseModel):
    model_config = ConfigDict(extra="forbid")

    #: ``hub``, ``addon:<key>`` or ``aitool:<tool>``.
    id: str
    kind: ComponentKind
    name: str
    #: The component's own choice; ``default`` = the server-wide route.
    override: Override
    #: The route in effect.
    effective: RouteKind
    #: AI tools: installed on this server; the hub and add-ons: always true.
    installed: bool


class NetworkRouteOut(BaseModel):
    model_config = ConfigDict(extra="forbid")

    route: RouteKind
    proxy_url: str | None
    proxy_username: str | None
    proxy_password_set: bool
    tailscale_exit_node: str | None
    tailscale_auth_key_set: bool
    #: An earlier version of palaia, or a test build, left a credential that
    #: is not known to belong to this address: it is not used, and the owner
    #: has to enter it again or say that there is none.
    proxy_password_asked: bool
    tailscale_auth_key_asked: bool
    components: list[NetworkComponentOut]
    #: These settings and their credentials; every change sends it back, so
    #: a form loaded before somebody else's change is refused instead of
    #: undoing it.
    revision: str


class NetworkRouteIn(BaseModel):
    """``PUT /api/network``: the settings, and optionally a new credential.

    A credential given here is stored only when the settings are accepted,
    with the address it belongs to: the proxy's address and user name, or
    the exit node. Omitted, the stored one stays while its address does; a
    request that changes the address must give the new one's credential or
    say that there is none. Never echoed back.
    """

    model_config = ConfigDict(extra="forbid")

    route: RouteKind = "direct"
    proxy_url: str | None = None
    proxy_username: str | None = None
    tailscale_exit_node: str | None = None
    #: Components not listed use the server-wide route.
    overrides: dict[str, RouteKind] = Field(default_factory=dict)
    #: A new proxy password (write-only).
    proxy_password: SecretStr | None = None
    #: A new Tailscale auth key (write-only).
    tailscale_auth_key: SecretStr | None = None
    #: The proxy needs no password: a stored one is removed.
    no_proxy_password: bool = False
    #: Go on without an auth key: a stored one is removed.
    no_tailscale_auth_key: bool = False
    #: The ``revision`` of the settings this change starts from.
    revision: str

    def settings_fields(self) -> dict[str, object]:
        return self.model_dump(include=set(NetworkSettings.model_fields))

    def credentials(self) -> dict[str, str | None]:
        """Secret name → new value (``None``: none from now on), for the
        credentials this request decides about."""
        out: dict[str, str | None] = {}
        for name, value, none in (
            (PROXY_PASSWORD_SECRET, self.proxy_password, self.no_proxy_password),
            (TAILSCALE_AUTH_KEY_SECRET, self.tailscale_auth_key, self.no_tailscale_auth_key),
        ):
            if value is not None and none:
                raise SecretStoreError(said_both_ways())
            if value is not None:
                out[name] = value.get_secret_value()
            elif none:
                out[name] = None
        return out


class RouteStateOut(BaseModel):
    model_config = ConfigDict(extra="forbid")

    state: Literal["starting", "reachable", "unreachable"]
    #: E.g. ``proxy socks5://proxy.example.net:1080``; never a credential.
    target: str
    detail: str | None = None
    address: str | None = None
    checked_at: str | None = None
    last_ok_at: str | None = None
    last_error_at: str | None = None


class DirectStateOut(BaseModel):
    model_config = ConfigDict(extra="forbid")

    address: str | None = None
    checked_at: str | None = None


class RoutesOut(BaseModel):
    model_config = ConfigDict(extra="forbid")

    proxy: RouteStateOut | None = None
    tailscale: RouteStateOut | None = None
    direct: DirectStateOut


class GatewayOut(BaseModel):
    model_config = ConfigDict(extra="forbid")

    state: Literal["off", "starting", "running", "unavailable"]
    detail: str | None = None


class ComponentStatusOut(BaseModel):
    model_config = ConfigDict(extra="forbid")

    id: str
    effective: RouteKind
    state: ComponentState
    #: The address the component leaves through, as the address service saw it.
    address: str | None = None
    detail: str | None = None
    checked_at: str | None = None
    #: The last time the gateway saw the component's traffic.
    last_used_at: str | None = None
    #: Whether nothing but the route is open to it (``None``: unknown).
    enforced: bool | None = None


class NetworkStatusOut(BaseModel):
    model_config = ConfigDict(extra="forbid")

    gateway: GatewayOut
    routes: RoutesOut
    components: list[ComponentStatusOut]


def _plain(exc: ValidationError) -> str:
    """The first problem in words, without the value that caused it (a user
    may have pasted a password into the proxy address)."""
    for error in exc.errors(include_input=False, include_url=False):
        message = str(error.get("msg", ""))
        for prefix in ("Value error, ", "Assertion failed, "):
            if message.startswith(prefix):
                message = message[len(prefix) :]
        if message:
            return message
    return "The network route settings are not valid."


def network_view(
    service: NetworkRouteService, secrets_get: Callable[[str], str | None]
) -> NetworkRouteOut:
    settings = service.settings
    detect_tools = service.installed_tools()
    components: list[NetworkComponentOut] = [
        NetworkComponentOut(
            id="hub",
            kind="hub",
            name="palaia",
            override=settings.overrides.get("hub", "default"),
            effective=settings.kind_for("hub"),
            installed=True,
        )
    ]
    for tool in AI_TOOLS:
        component = f"aitool:{tool}"
        components.append(
            NetworkComponentOut(
                id=component,
                kind="aitool",
                name=TOOL_LABELS[tool],
                override=settings.overrides.get(component, "default"),
                effective=settings.kind_for(component),
                installed=bool(detect_tools and tool in detect_tools),
            )
        )
    for addon in service.addon_components():
        component = f"addon:{addon.addon_key}"
        components.append(
            NetworkComponentOut(
                id=component,
                kind="addon",
                name=addon.name,
                override=settings.overrides.get(component, "default"),
                effective=settings.kind_for(component),
                installed=True,
            )
        )
    return NetworkRouteOut(
        route=settings.route,
        proxy_url=settings.proxy_url,
        proxy_username=settings.proxy_username,
        proxy_password_set=secrets_get(PROXY_PASSWORD_SECRET) is not None,
        tailscale_exit_node=settings.tailscale_exit_node,
        tailscale_auth_key_set=secrets_get(TAILSCALE_AUTH_KEY_SECRET) is not None,
        proxy_password_asked=service.credential_asked(PROXY_PASSWORD_SECRET),
        tailscale_auth_key_asked=service.credential_asked(TAILSCALE_AUTH_KEY_SECRET),
        components=components,
        revision=service.revision,
    )


def build_network_router(
    service: NetworkRouteService,
    secret_store: SecretStore,
    *,
    guard: SecretWriteGuard | None = None,
) -> APIRouter:
    """``secret_store``: asked only who may write a route credential; they
    are read and written through the service. ``guard``: who may write which secret, the same
    check ``/api/secrets`` makes (#1269); without one only held secrets need
    the owner."""
    router = APIRouter(prefix="/api/network", tags=["network"])
    guard = guard or SecretWriteGuard(secret_store)

    def is_set(name: str) -> str | None:
        return service.credential(name)

    @router.get("", response_model=NetworkRouteOut)
    async def get_network() -> NetworkRouteOut:
        return network_view(service, is_set)

    @router.put("", response_model=NetworkRouteOut)
    async def put_network(body: NetworkRouteIn, request: Request) -> NetworkRouteOut:
        if body.revision != service.revision:
            raise HTTPException(status_code=409, detail=str(StaleSettings()))
        try:
            new = NetworkSettings.model_validate(body.settings_fields())
        except ValidationError as exc:
            raise HTTPException(status_code=422, detail=_plain(exc)) from None
        if (problem := unusable_proxy_port(new)) is not None:
            raise HTTPException(status_code=422, detail=problem)
        known = set(service.component_ids())
        unknown = sorted(c for c in new.overrides if c not in known)
        if unknown:
            raise HTTPException(
                status_code=422,
                detail=f"{unknown[0]} is not a component on this server.",
            )
        try:
            credentials = body.credentials()
        except SecretStoreError as exc:
            raise HTTPException(status_code=422, detail=str(exc)) from exc
        # Everything is checked before anything is written: who may write
        # each credential (one check with /api/secrets), and the values.
        owner_only = {name: guard.owner_only(request, name) for name in credentials}
        if "" in credentials.values():
            raise HTTPException(status_code=422, detail="A route credential must not be empty.")
        try:
            # One serialised change: the credentials are stored with the
            # settings they belong to, or nothing changes (SPEC-709).
            await service.change(new, credentials, owner_only=owner_only, revision=body.revision)
        except StaleSettings as exc:
            raise HTTPException(status_code=409, detail=str(exc)) from exc
        except RouteChangeRefused as exc:
            raise HTTPException(status_code=422, detail=str(exc)) from exc
        except SecretStoreError as exc:
            raise HTTPException(status_code=400, detail=str(exc)) from exc
        return network_view(service, is_set)

    @router.get("/status", response_model=NetworkStatusOut)
    async def get_status() -> NetworkStatusOut:
        return NetworkStatusOut.model_validate(await service.status())

    @router.post("/check", response_model=NetworkStatusOut)
    async def post_check() -> NetworkStatusOut:
        return NetworkStatusOut.model_validate(await service.status(check=True))

    return router


__all__ = [
    "NetworkRouteIn",
    "NetworkRouteOut",
    "NetworkStatusOut",
    "build_network_router",
    "network_view",
]
