"""The HTTP side of devices (SPEC-705, "Devices").

Two routers:

**For devices** (:func:`build_device_gateway_router`), under
``/gateway/v1/`` — the credential gateway's prefix, reachable wherever
``/mcp`` is: on the private network, and through the cloud entry in Cloud
and Open mode. No dashboard session; these are the device program's calls.

* ``POST /gateway/v1/device/authorize`` ``{"name", "platform"}`` starts a
  sign-in in the shape of RFC 8628 §3.2: ``device_code``, ``user_code``
  (``ABCD-EFGH``), ``verification_uri`` (the dashboard's confirm page),
  ``verification_uri_complete`` (the same with the code filled in),
  ``expires_in`` (600) and ``interval`` (5). At most three sign-ins wait per
  network, twenty in all (issue #935). When the hub knows no trusted
  address for the dashboard, both links are empty and ``message`` tells
  the person to confirm the code on the dashboard's Devices screen
  (:func:`confirm_base`, issue #940).
* ``POST /gateway/v1/device/token`` ``{"device_code"}`` answers RFC 8628
  §3.5's errors with 400 (``authorization_pending``, ``slow_down`` when
  polled faster than ``interval``, ``expired_token``, ``access_denied``),
  or 200 ``{"device_key", "device"}`` exactly once, after the owner
  approved. This answer is the only place a device key ever appears.
* ``POST /gateway/v1/device/signout`` with ``X-Palaia-Device`` revokes that
  key (204), or answers 401.
* ``GET /gateway/v1/install.sh`` and ``GET /gateway/v1/install.ps1``: the
  installers the dashboard's "Add a device" lines fetch, with this hub's
  address and version filled in (:mod:`palaia_hub.devices.install`).

A device code the hub does not know (never issued, used, expired and gone)
is answered ``expired_token``, and a refused device key ``401``; both are
marked for the SPEC-205 failure limit
(:data:`palaia_hub.modes.rate_limit.FAILED_ATTEMPT_HEADER`), which counts
only marked answers under ``/gateway/`` (issue #936).

**For the dashboard** (:func:`build_devices_dashboard_router`), under
``/api/devices`` — only for a signed-in owner, in every mode (SPEC-705
"Safety"): the router requires the owner session the admin session gate
resolved (:func:`palaia_hub.admin_session.require_owner_session`), so in
Locked mode without dashboard sign-in, and during the first-start window,
nobody on the private network can approve a device or sign one out. Without
sign-in the routes answer 403 and the dashboard offers to turn it on. The
cross-site check still covers every change:

* ``GET /api/devices`` — signed-in devices (name, platform, signed in,
  last use), sign-ins waiting for the owner, and the two "Add a device"
  lines.
* ``DELETE /api/devices/{id}`` — revoke, effective with the next request.
* ``GET /api/devices/sign-ins/{user_code}`` and ``POST …/approve`` /
  ``POST …/deny`` — the confirm page behind ``verification_uri``.

A device signed out — by the owner or by itself — loses its credential grants
(``on_revoked``), so the dashboard never lists a grant it cannot show.

Events: ``device.signed_in`` when a device picks up its key,
``device.revoked`` when the owner or the device itself signs it out. Their
data is ``{device, name, platform}`` (plus ``by`` on a revocation); never a
key or a device code.
"""

from __future__ import annotations

import ipaddress
import json
import re
from collections.abc import Callable
from pathlib import Path
from typing import Any, cast
from urllib.parse import urlencode, urlsplit

from fastapi import APIRouter, HTTPException, Request, Response
from fastapi.responses import JSONResponse, PlainTextResponse
from starlette.concurrency import run_in_threadpool

from .. import __version__
from ..admin_session import owner_only_route, require_owner_session
from ..config import HubConfig
from ..events import EventBus, publish_event
from ..i18n import define_messages
from ..modes.cloud_entry import is_cloud_entry
from ..modes.rate_limit import FAILED_ATTEMPT_HEADER
from ..security.client_ip import client_ip_for_scope
from ..security.quiet_validation import QuietValidationRoute
from .install import render_install_ps1, render_install_sh, unix_line, windows_line
from .keys import format_user_code, normalize_user_code
from .registry import DeviceRegistry, SignInRequest, TooManySignIns

DEVICE_HEADER = "x-palaia-device"
EVENT_ORIGIN = "devices"

#: Where ``verification_uri`` points, under the dashboard's address.
CONFIRM_PATH = "/devices/confirm"

#: Bodies of the anonymous sign-in calls are tiny; anything larger is refused
#: before it is read whole.
MAX_BODY_BYTES = 4096
NAME_MAX = 64
_PLATFORM_RE = re.compile(r"^[a-z0-9]{1,16}-[a-z0-9_]{1,16}$")
_CONTROL_RE = re.compile(r"[\x00-\x1f\x7f]")

_T = define_messages(
    "devices.api",
    {
        "en": {
            "owner_only": "Only a signed-in owner can approve devices or sign them "
            "out, and nobody is signed in to this dashboard: without sign-in, anyone "
            "on your network could let a computer use your saved keys. Fix: turn on "
            "sign-in in Settings › Access & sign-in, then sign in.",
            "no_code": "There is no sign-in with this code. Check the code on the device.",
            "not_signed_in": "This device is not signed in.",
            "expired": "This sign-in has expired or does not exist. Start it again on the device.",
            "decided": "This sign-in was already decided.",
        },
        "de": {
            "owner_only": "Nur ein angemeldeter Eigentümer kann Geräte freigeben oder "
            "abmelden, und in diesem Dashboard ist niemand angemeldet: Ohne Anmeldung "
            "könnte jeder in deinem Netzwerk einen Computer deine gespeicherten "
            "Schlüssel nutzen lassen. Lösung: schalte die Anmeldung unter "
            "Einstellungen › Zugang & Anmeldung ein und melde dich dann an.",
            "no_code": "Es gibt keine Anmeldung mit diesem Code. Prüf den Code auf dem Gerät.",
            "not_signed_in": "Dieses Gerät ist nicht angemeldet.",
            "expired": "Diese Anmeldung ist abgelaufen oder existiert nicht. Starte "
            "sie auf dem Gerät noch einmal.",
            "decided": "Über diese Anmeldung wurde schon entschieden.",
        },
        "es": {
            "owner_only": "Solo un propietario con sesión iniciada puede aprobar "
            "dispositivos o cerrarles la sesión, y nadie ha iniciado sesión en este "
            "panel: sin inicio de sesión, cualquiera de tu red podría dejar que un "
            "ordenador use tus claves guardadas. Solución: activa el inicio de sesión "
            "en Ajustes › Acceso e inicio de sesión y luego inicia sesión.",
            "no_code": "No hay ningún inicio de sesión con este código. Comprueba el "
            "código en el dispositivo.",
            "not_signed_in": "Este dispositivo no tiene la sesión iniciada.",
            "expired": "Este inicio de sesión ha caducado o no existe. Vuelve a "
            "iniciarlo en el dispositivo.",
            "decided": "Este inicio de sesión ya se resolvió.",
        },
        "fr": {
            "owner_only": "Seul un propriétaire connecté peut approuver des appareils "
            "ou les déconnecter, et personne n'est connecté à ce tableau de bord : "
            "sans connexion, n'importe qui sur ton réseau pourrait laisser un "
            "ordinateur utiliser tes clés enregistrées. Solution : active la connexion "
            "dans Réglages › Accès et connexion, puis connecte-toi.",
            "no_code": "Aucune connexion ne correspond à ce code. Vérifie le code sur l'appareil.",
            "not_signed_in": "Cet appareil n'est pas connecté.",
            "expired": "Cette connexion a expiré ou n'existe pas. Relance-la sur l'appareil.",
            "decided": "Cette connexion a déjà été tranchée.",
        },
        "it": {
            "owner_only": "Solo un proprietario che ha effettuato l'accesso può "
            "approvare i dispositivi o disconnetterli, e nessuno ha effettuato "
            "l'accesso a questo dashboard: senza accesso, chiunque nella tua rete "
            "potrebbe far usare a un computer le tue chiavi salvate. Soluzione: attiva "
            "l'accesso in Impostazioni › Accesso e login, poi accedi.",
            "no_code": "Non esiste nessun accesso con questo codice. Controlla il "
            "codice sul dispositivo.",
            "not_signed_in": "Questo dispositivo non ha effettuato l'accesso.",
            "expired": "Questo accesso è scaduto o non esiste. Avvialo di nuovo sul dispositivo.",
            "decided": "Su questo accesso è già stata presa una decisione.",
        },
    },
)

#: The 403 the dashboard's device routes answer without an owner session.
OWNER_ONLY_DETAIL = _T.text("owner_only", locale="en")

#: Called with a device's id once it is signed out (its grants go with it).
OnRevoked = Callable[[str], object]


def request_base(request: Request) -> str:
    """The address this request was sent to: scheme and host, no path.

    Behind the packaged nginx and any TLS-terminating tunnel the scheme
    arrives as ``X-Forwarded-Proto`` (as for the sign-in cookies).
    """
    forwarded = request.headers.get("x-forwarded-proto", "").split(",")[0].strip().lower()
    scheme = "https" if forwarded == "https" or request.url.scheme == "https" else "http"
    host = request.headers.get("host") or request.url.netloc
    return f"{scheme}://{host}"


#: Loopback names: a device never reaches the owner's dashboard under one,
#: so none is ever stored or used as a confirm link's address (issue #940).
_LOOPBACK_NAMES = ("localhost", "localhost.localdomain", "ip6-localhost", "ip6-loopback")
_HOST_LABEL = re.compile(r"^[a-z0-9]([a-z0-9-]{0,61}[a-z0-9])?$")


def trusted_base(base: str | None) -> str | None:
    """``base`` as ``scheme://host[:port]`` when it can be a confirm link's address.

    Only ``http``/``https``, a plain host name or IP address and an optional
    port: no user info, path, query or fragment, and never a loopback name
    or address. Anything else is ``None``.
    """
    if not base:
        return None
    try:
        parts = urlsplit(base)
        port = parts.port
    except ValueError:
        return None
    host = (parts.hostname or "").rstrip(".")
    if (
        parts.scheme not in ("http", "https")
        or not host
        or parts.username is not None
        or parts.password is not None
        or parts.path not in ("", "/")
        or parts.query
        or parts.fragment
    ):
        return None
    try:
        address = ipaddress.ip_address(host)
    except ValueError:
        address = None
    if address is not None:
        if address.is_loopback or address.is_unspecified:
            return None
        shown = f"[{address}]" if address.version == 6 else str(address)
    else:
        labels = host.split(".")
        if host in _LOOPBACK_NAMES or labels[-1] == "localhost":
            return None
        if len(host) > 253 or not all(_HOST_LABEL.match(label) for label in labels):
            return None
        shown = host
    return f"{parts.scheme}://{shown}" + (f":{port}" if port is not None else "")


def confirm_base(config: HubConfig, request: Request, remembered: str | None) -> str | None:
    """Where a device's sign-in link points: the dashboard, at a trusted address.

    The device's own request is anonymous, so its ``Host`` is the device's
    to choose; it is never trusted on its own (issue #940):

    1. Open mode with a public address: that address.
    2. The trusted addresses: the one the signed-in owner opened the Devices
       screen at (``remembered``) and the OAuth issuer, the address the
       owner set when turning sign-in on (not the cloud entry, which serves
       no dashboard).
    3. A device on the private network that reached the hub at one of them
       gets that one; any other device the first of them.
    4. None known: ``None``; the device is told to open the Devices screen.
    """
    if config.mode == "open" and config.exposure.public_url:
        return config.exposure.public_url.rstrip("/")
    issuer = trusted_base(config.oauth.issuer) if config.oauth.enabled else None
    public = trusted_base(config.exposure.public_url)
    if issuer is not None and config.mode == "cloud" and issuer == public:
        issuer = None
    trusted = [b for b in (trusted_base(remembered), issuer) if b is not None]
    if not is_cloud_entry(cast(dict[str, Any], request.scope)):
        own = trusted_base(request_base(request))
        if own is not None and own in trusted:
            return own
    return trusted[0] if trusted else None


def hub_url(config: HubConfig, request: Request) -> str:
    """The hub address a device is given: public in Cloud/Open mode, else this one."""
    if config.mode != "locked" and config.exposure.public_url:
        return config.exposure.public_url.rstrip("/")
    return request_base(request)


def _error(status: int, error: str, message: str, *, failed_attempt: bool = False) -> JSONResponse:
    headers = {"cache-control": "no-store"}
    if failed_attempt:
        headers[FAILED_ATTEMPT_HEADER.decode("ascii")] = "1"
    return JSONResponse({"error": error, "message": message}, status_code=status, headers=headers)


async def _read_json(request: Request) -> dict[str, Any] | None:
    size = 0
    chunks: list[bytes] = []
    async for chunk in request.stream():
        size += len(chunk)
        if size > MAX_BODY_BYTES:
            return None
        chunks.append(chunk)
    try:
        body = json.loads(b"".join(chunks) or b"null")
    except (ValueError, UnicodeDecodeError):
        return None
    return body if isinstance(body, dict) else None


def _clean_name(value: object) -> str | None:
    if not isinstance(value, str):
        return None
    name = " ".join(value.split())
    if not name or len(name) > NAME_MAX or _CONTROL_RE.search(name):
        return None
    return name


def _sign_in_out(sign_in: SignInRequest) -> dict[str, Any]:
    return {
        "user_code": format_user_code(sign_in.user_code),
        "name": sign_in.name,
        "platform": sign_in.platform,
        "requested_at": sign_in.requested_at,
        "expires_at": sign_in.expires_at,
        "state": sign_in.state,
    }


def build_device_gateway_router(
    registry: Callable[[], DeviceRegistry],
    config: HubConfig,
    *,
    event_bus: EventBus | None = None,
    mark_failures: bool = True,
    on_revoked: OnRevoked | None = None,
) -> APIRouter:
    """The device program's routes (module docstring).

    Args:
        registry: returns the hub's device registry (opened on first use).
        mark_failures: tag a refused unknown device code for the SPEC-205
            limiter. ``create_app`` turns it off where no limiter is mounted
            (Locked mode), so the marker never reaches a client.
        on_revoked: called with a device's id after it signed itself out.
    """
    router = APIRouter(route_class=QuietValidationRoute)

    def _publish(event: str, data: dict[str, Any]) -> None:
        if event_bus is not None:
            publish_event(event_bus, event, origin=EVENT_ORIGIN, data=data)

    @router.post("/gateway/v1/device/authorize")
    async def authorize(request: Request) -> Response:
        body = await _read_json(request)
        name = _clean_name(body.get("name")) if body else None
        platform = body.get("platform") if body else None
        if name is None or not isinstance(platform, str) or not _PLATFORM_RE.match(platform):
            return _error(
                400,
                "invalid_request",
                'Send {"name": "<computer name>", "platform": "<os>-<arch>"}.',
            )
        try:
            started = registry().start_sign_in(
                name, platform, client_ip_for_scope(cast(dict[str, Any], request.scope))
            )
        except TooManySignIns as full:
            return _error(
                429,
                "too_many_sign_ins",
                "Too many sign-ins from this network are waiting to be confirmed. Confirm or "
                "deny them in the dashboard under Devices, or wait ten minutes, and try again."
                if full.per_source
                else "Too many devices are waiting to be confirmed. Confirm or deny them in the "
                "dashboard, or wait ten minutes, and try again.",
            )
        shown = format_user_code(started.user_code)
        base = confirm_base(config, request, registry().dashboard_base())
        verification_uri = base + CONFIRM_PATH if base is not None else ""
        complete = f"{verification_uri}?{urlencode({'code': shown})}" if base is not None else ""
        answer: dict[str, Any] = {
            "device_code": started.device_code,
            "user_code": shown,
            "verification_uri": verification_uri,
            "verification_uri_complete": complete,
            "expires_in": started.expires_in,
            "interval": started.interval,
        }
        if base is None:
            answer["message"] = (
                "Open your palaia dashboard, go to Settings › Devices and confirm the code "
                f"{shown}."
            )
        return JSONResponse(answer, headers={"cache-control": "no-store"})

    @router.post("/gateway/v1/device/token")
    async def token(request: Request) -> Response:
        body = await _read_json(request)
        device_code = body.get("device_code") if body else None
        if not isinstance(device_code, str) or not device_code or len(device_code) > 256:
            return _error(
                400,
                "invalid_request",
                'Send {"device_code": "<the code from /device/authorize>"}.',
                failed_attempt=mark_failures,
            )
        # The approved case runs argon2 once; keep it off the event loop.
        outcome = await run_in_threadpool(registry().poll, device_code)
        if outcome.error is not None:
            return _error(
                400,
                outcome.error,
                _POLL_MESSAGES[outcome.error],
                failed_attempt=mark_failures and outcome.failed_attempt,
            )
        assert outcome.device is not None and outcome.device_key is not None
        device = outcome.device
        _publish(
            "device.signed_in",
            {"device": device.id, "name": device.name, "platform": device.platform},
        )
        return JSONResponse(
            {
                "device_key": outcome.device_key,
                "device": {"id": device.id, "name": device.name, "platform": device.platform},
            },
            headers={"cache-control": "no-store", "pragma": "no-cache"},
        )

    @router.post("/gateway/v1/device/signout")
    async def signout(request: Request) -> Response:
        presented = request.headers.get(DEVICE_HEADER, "")
        identity = await registry().averify(presented)
        if identity is None or registry().revoke(identity.id) is None:
            return _error(
                401,
                "unauthenticated",
                "This device is not signed in to this palaia hub.",
                failed_attempt=mark_failures,
            )
        if on_revoked is not None:
            on_revoked(identity.id)
        _publish(
            "device.revoked",
            {
                "device": identity.id,
                "name": identity.name,
                "platform": identity.platform,
                "by": "device",
            },
        )
        return Response(status_code=204)

    @router.get("/gateway/v1/install.sh")
    async def install_sh(request: Request) -> Response:
        return PlainTextResponse(
            render_install_sh(hub_url(config, request), __version__),
            media_type="text/x-shellscript",
            headers={"cache-control": "no-store"},
        )

    @router.get("/gateway/v1/install.ps1")
    async def install_ps1(request: Request) -> Response:
        return PlainTextResponse(
            render_install_ps1(hub_url(config, request), __version__),
            headers={"cache-control": "no-store"},
        )

    return router


_POLL_MESSAGES: dict[str, str] = {
    "authorization_pending": "Waiting for the owner to confirm this device in the dashboard.",
    "slow_down": "Asking too often; wait the interval between requests.",
    "expired_token": "This sign-in has expired or was already used. Start the sign-in again.",
    "access_denied": "The owner denied this sign-in in the dashboard.",
}


def build_devices_dashboard_router(
    registry: Callable[[], DeviceRegistry],
    config: HubConfig,
    *,
    event_bus: EventBus | None = None,
    on_revoked: OnRevoked | None = None,
) -> APIRouter:
    """The dashboard's Devices screen and confirm page (module docstring)."""
    router = APIRouter(
        dependencies=[require_owner_session(_T.later("owner_only"))],
        route_class=owner_only_route(_T.later("owner_only")),
    )

    def _publish(event: str, data: dict[str, Any]) -> None:
        if event_bus is not None:
            publish_event(event_bus, event, origin=EVENT_ORIGIN, data=data)

    def _code(raw: str) -> str:
        code = normalize_user_code(raw)
        if code is None:
            raise HTTPException(
                status_code=404,
                detail=_T("no_code"),
            )
        return code

    @router.get("/api/devices")
    async def devices(request: Request) -> dict[str, Any]:
        if not is_cloud_entry(cast(dict[str, Any], request.scope)):
            # The address the signed-in owner opens the dashboard at is
            # where a device's confirm link may point (the hub cannot know
            # it otherwise): only a plain, non-loopback one (issue #940).
            base = trusted_base(request_base(request))
            if base is not None and base != registry().dashboard_base():
                registry().remember_dashboard_base(base)
        url = hub_url(config, request)
        return {
            "devices": [
                {
                    "id": device.id,
                    "name": device.name,
                    "platform": device.platform,
                    "signed_in_at": device.signed_in_at,
                    "last_used_at": device.last_used_at,
                }
                for device in registry().list()
            ],
            "pending": [_sign_in_out(s) for s in registry().pending_sign_ins()],
            "add": {"hub_url": url, "unix": unix_line(url), "windows": windows_line(url)},
        }

    @router.delete("/api/devices/{device_id}", status_code=204)
    async def revoke(device_id: str) -> Response:
        identity = registry().revoke(device_id)
        if identity is None:
            raise HTTPException(status_code=404, detail=_T("not_signed_in"))
        if on_revoked is not None:
            on_revoked(identity.id)
        _publish(
            "device.revoked",
            {
                "device": identity.id,
                "name": identity.name,
                "platform": identity.platform,
                "by": "owner",
            },
        )
        return Response(status_code=204)

    @router.get("/api/devices/sign-ins/{user_code}")
    async def sign_in(user_code: str) -> dict[str, Any]:
        found = registry().find_sign_in(_code(user_code))
        if found is None:
            raise HTTPException(
                status_code=404,
                detail=_T("expired"),
            )
        return _sign_in_out(found)

    def _decide(user_code: str, *, approve: bool) -> dict[str, Any]:
        code = _code(user_code)
        decided = registry().decide(code, approve=approve)
        if decided is not None:
            return _sign_in_out(decided)
        found = registry().find_sign_in(code)
        if found is None:
            raise HTTPException(
                status_code=404,
                detail=_T("expired"),
            )
        raise HTTPException(status_code=409, detail=_T("decided"))

    @router.post("/api/devices/sign-ins/{user_code}/approve")
    async def approve(user_code: str) -> dict[str, Any]:
        return _decide(user_code, approve=True)

    @router.post("/api/devices/sign-ins/{user_code}/deny")
    async def deny(user_code: str) -> dict[str, Any]:
        return _decide(user_code, approve=False)

    return router


def build_devices_routers(
    config: HubConfig,
    home: Path,
    *,
    event_bus: EventBus | None = None,
    mark_failures: bool = True,
    registry_factory: Callable[[Path], DeviceRegistry] | None = None,
    on_revoked: OnRevoked | None = None,
) -> list[APIRouter]:
    """Both routers for the hub whose home is ``home``."""
    from .registry import registry_for

    factory = registry_factory or registry_for

    def registry() -> DeviceRegistry:
        # Opened on first use, so building an app touches no file.
        return factory(home)

    return [
        build_device_gateway_router(
            registry,
            config,
            event_bus=event_bus,
            mark_failures=mark_failures,
            on_revoked=on_revoked,
        ),
        build_devices_dashboard_router(
            registry, config, event_bus=event_bus, on_revoked=on_revoked
        ),
    ]


__all__ = [
    "CONFIRM_PATH",
    "DEVICE_HEADER",
    "OWNER_ONLY_DETAIL",
    "build_device_gateway_router",
    "build_devices_dashboard_router",
    "build_devices_routers",
    "confirm_base",
    "hub_url",
    "request_base",
    "trusted_base",
]
