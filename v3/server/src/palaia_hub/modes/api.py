"""REST surface for the exposure wizard (SPEC-205).

Mounted unconditionally by :func:`palaia_hub.app.create_app` (like
``/api/health``/``/api/info`` — every hub has an operating mode, so this
router needs no opt-in parameter). Every route is thin: it calls into
:mod:`palaia_hub.modes`'s own modules and serializes the answer, so the
*rules* live in ``policy.py``/``hardening.py``/``tunnel.py``/
``selftest.py`` and this module only wires them to HTTP.
"""

from __future__ import annotations

import asyncio
from pathlib import Path
from typing import TYPE_CHECKING, Any, Literal

from fastapi import APIRouter, HTTPException, Request
from pydantic import BaseModel, ConfigDict

from ..admin_session import owner_account_exists
from ..app_routes import walk_routes
from ..config import HubConfig, config_file_path, environment_variables, load_config
from ..events import EventBus, publish_event
from ..i18n import define_messages
from ..vault import VaultRegistry
from .audit import ModeAuditLog
from .detect import detect_tunnels
from .hardening import build_checklist
from .patch import patch_config_values
from .policy import ModeChangeError, build_candidate_config
from .selftest import SelfTestCode, SelfTestResult, check_public_url
from .tunnel import cloudflared_guidance, default_local_port, tailscale_guidance

_T = define_messages(
    "modes.api",
    {
        "en": {
            "fixed_by_environment": "Nothing was saved: {variable} is set where palaia "
            "was installed, and it wins over this dashboard. Fix: remove {variable} "
            "there (in the app's settings or its compose file), start palaia again, "
            "then change this here.",
            "first_memory": "Create your first memory before turning on sign-in. The "
            "sign-in server gives AI apps access to a memory, and this hub has none "
            "yet.",
            "open_needs_sign_in": "Fully public also needs a way for you to sign in to "
            "this dashboard — it would otherwise be reachable from the internet by "
            "anyone. Fix: set your own password (the dashboard's first-run setup, or "
            "`palaia oauth set-password`) or connect a sign-in provider, and turn the "
            "sign-in server on with a public address for it; then choose fully public "
            "again.",
        },
        "de": {
            "fixed_by_environment": "Nichts wurde gespeichert: Dort, wo palaia "
            "installiert wurde, ist {variable} gesetzt, und das hat Vorrang vor diesem "
            "Dashboard. Lösung: entferne {variable} dort (in den Einstellungen der App "
            "oder in ihrer Compose-Datei), starte palaia neu und ändere es dann hier.",
            "first_memory": "Leg dein erstes Gedächtnis an, bevor du die Anmeldung "
            "einschaltest. Der Anmelde-Server gibt KI-Apps Zugriff auf ein Gedächtnis, "
            "und dieser Hub hat noch keines.",
            "open_needs_sign_in": "Ganz öffentlich braucht auch einen Weg, dass du "
            "dich an diesem Dashboard anmeldest — sonst könnte es jeder aus dem "
            "Internet erreichen. Lösung: setz dein eigenes Passwort (in der "
            "Ersteinrichtung des Dashboards oder mit `palaia oauth set-password`) oder "
            "verbinde einen Anmelde-Anbieter und schalte den Anmelde-Server mit einer "
            "öffentlichen Adresse ein; wähl dann noch einmal „ganz öffentlich“.",
        },
        "es": {
            "fixed_by_environment": "No se guardó nada: {variable} está definida donde "
            "se instaló palaia y tiene prioridad sobre este panel. Solución: quita "
            "{variable} allí (en los ajustes de la app o en su archivo compose), "
            "reinicia palaia y luego cámbialo aquí.",
            "first_memory": "Crea tu primera memoria antes de activar el inicio de "
            "sesión. El servidor de inicio de sesión da a las apps de IA acceso a una "
            "memoria, y este hub aún no tiene ninguna.",
            "open_needs_sign_in": "Totalmente público también necesita una forma de "
            "que inicies sesión en este panel — si no, cualquiera podría alcanzarlo "
            "desde internet. Solución: fija tu propia contraseña (en la configuración "
            "inicial del panel o con `palaia oauth set-password`) o conecta un "
            "proveedor de inicio de sesión, y activa el servidor de inicio de sesión "
            "con una dirección pública; luego elige de nuevo totalmente público.",
        },
        "fr": {
            "fixed_by_environment": "Rien n'a été enregistré : {variable} est définie là "
            "où palaia a été installé et l'emporte sur ce tableau de bord. Solution : "
            "retire {variable} à cet endroit (dans les réglages de l'app ou dans son "
            "fichier compose), redémarre palaia, puis change-le ici.",
            "first_memory": "Crée ta première mémoire avant d'activer la connexion. Le "
            "serveur de connexion donne aux apps d'IA l'accès à une mémoire, et ce hub "
            "n'en a pas encore.",
            "open_needs_sign_in": "Entièrement public exige aussi un moyen de te "
            "connecter à ce tableau de bord — sinon n'importe qui pourrait y accéder "
            "depuis Internet. Solution : définis ton propre mot de passe (dans la "
            "configuration initiale du tableau de bord ou avec `palaia oauth "
            "set-password`) ou connecte un fournisseur de connexion, et active le "
            "serveur de connexion avec une adresse publique ; choisis ensuite de "
            "nouveau entièrement public.",
        },
        "it": {
            "fixed_by_environment": "Non è stato salvato nulla: {variable} è impostata "
            "dove palaia è stato installato e ha la precedenza su questa dashboard. "
            "Soluzione: rimuovi {variable} lì (nelle impostazioni dell'app o nel suo "
            "file compose), riavvia palaia e poi cambialo qui.",
            "first_memory": "Crea la tua prima memoria prima di attivare l'accesso. Il "
            "server di accesso dà alle app di AI l'accesso a una memoria, e questo hub "
            "non ne ha ancora nessuna.",
            "open_needs_sign_in": "Completamente pubblico richiede anche un modo per "
            "accedere a questa dashboard — altrimenti chiunque potrebbe raggiungerla "
            "da internet. Soluzione: imposta la tua password (nella configurazione "
            "iniziale della dashboard o con `palaia oauth set-password`) oppure collega "
            "un provider di accesso, e attiva il server di accesso con un indirizzo "
            "pubblico; poi scegli di nuovo completamente pubblico.",
        },
    },
)


class _Refusal(ModeChangeError):
    """A refused mode change: said in the request's language, audited in English."""

    def __init__(self, key: str, **params: object) -> None:
        super().__init__(_T(key, **params))
        self.english = _T.text(key, locale="en", **params)


if TYPE_CHECKING:
    from ..oauth import OAuthStore

Mode = Literal["locked", "cloud", "open"]

#: Settings that require restarting the hub process to actually take
#: effect — everything the gateway/oauth wiring is built from once, at
#: startup (:func:`palaia_hub.app.create_app`/`palaia_hub.serve.
#: build_production_app`). ``exposure.public_url``/``exposure.tunnel`` are
#: deliberately not in this set: nothing reads them at wiring time, so a
#: change to either is live the moment it is saved.
_RESTART_SENSITIVE_FIELDS = (
    "mode",
    "host",
    "auth_enabled",
    "oauth.enabled",
    "oauth.issuer",
    "dashboard.require_sign_in",
)


def _field(config: HubConfig, dotted: str) -> Any:
    if "." not in dotted:
        return getattr(config, dotted)
    section, key = dotted.split(".", 1)
    return getattr(getattr(config, section), key)


def _restart_required(active: HubConfig, configured: HubConfig) -> bool:
    return any(_field(active, f) != _field(configured, f) for f in _RESTART_SENSITIVE_FIELDS)


class ModeStatusOut(BaseModel):
    model_config = ConfigDict(extra="forbid")

    active_mode: Mode
    configured_mode: Mode
    restart_required: bool
    host: str
    auth_enabled: bool
    oauth_enabled: bool
    oauth_issuer: str | None
    #: The dashboard's own sign-in gate; ``None`` = what the mode implies
    #: (on in cloud/open once an account exists, off in locked).
    dashboard_require_sign_in: bool | None
    public_url: str | None
    tunnel: str | None
    #: The settings on this page an environment variable fixes (issue #1291),
    #: each with that variable's name: it wins over ``config.yaml``, so a
    #: change saved there would never apply and is refused instead.
    fixed_by_environment: dict[str, str]


class ModeChangeRequest(BaseModel):
    """The wizard's "change mode" step. Every field is optional — send only
    what you are changing; omitted fields keep their current value."""

    model_config = ConfigDict(extra="forbid")

    mode: Mode | None = None
    host: str | None = None
    auth_enabled: bool | None = None
    oauth_enabled: bool | None = None
    oauth_issuer: str | None = None
    #: Issue #571: the dashboard sign-in requirement had no control at all,
    #: which left backups unreachable in the default private setup.
    dashboard_require_sign_in: bool | None = None
    public_url: str | None = None
    tunnel: Literal["tailscale", "cloudflared", "reverse_proxy"] | None = None


def _dotted_updates(body: ModeChangeRequest) -> dict[str, Any]:
    updates: dict[str, Any] = {}
    if body.mode is not None:
        updates["mode"] = body.mode
    if body.host is not None:
        updates["host"] = body.host
    if body.auth_enabled is not None:
        updates["auth_enabled"] = body.auth_enabled
    if body.oauth_enabled is not None:
        updates["oauth.enabled"] = body.oauth_enabled
    if body.oauth_issuer is not None:
        updates["oauth.issuer"] = body.oauth_issuer
    if body.dashboard_require_sign_in is not None:
        updates["dashboard.require_sign_in"] = body.dashboard_require_sign_in
    if body.public_url is not None:
        updates["exposure.public_url"] = body.public_url
    if body.tunnel is not None:
        updates["exposure.tunnel"] = body.tunnel
    return updates


def _sign_in_configured(
    candidate: HubConfig, *, home: Path, oauth_store: OAuthStore | None
) -> bool:
    """Does ``candidate`` describe a hub the owner can actually sign in to?

    The same three-part question :func:`palaia_hub.admin_session.
    sign_in_configured` asks — a sign-in server with an address, and either a
    provider or an owner account — answered against the live store when this
    router was given one (the authoritative source, and the one the running
    hub itself reads), falling back to the read-only on-disk probe otherwise.
    """
    if not candidate.oauth.enabled or not candidate.oauth.issuer:
        return False
    if candidate.oauth.idp is not None:
        return True
    if oauth_store is not None:
        return oauth_store.get_owner() is not None
    return owner_account_exists(home)


def _serves_no_profile(candidate: HubConfig, *, home: Path) -> bool:
    """Would ``candidate``'s sign-in server start with nothing to grant?

    The same resolution the hub's start-up uses (``palaia_hub.cli``), against
    the memories that exist right now.
    """
    from ..cli import _gateway_profiles_for_oauth  # lazy: cli imports the app

    keys = VaultRegistry(home).names()
    try:
        return not _gateway_profiles_for_oauth(candidate, keys)
    except SystemExit:  # a gateway configuration error, refused on its own
        return False


def _nested_overrides(updates: dict[str, Any]) -> dict[str, Any]:
    """Turn dotted ``updates`` into the nested dict :func:`build_candidate_config` expects."""
    nested: dict[str, Any] = {}
    for dotted, value in updates.items():
        if "." in dotted:
            section, key = dotted.split(".", 1)
            nested.setdefault(section, {})[key] = value
        else:
            nested[dotted] = value
    return nested


class _ConfiguredConfig:
    """``config.yaml`` as last read, re-parsed only when the file changed.

    ``GET /api/mode`` is polled by the dashboard; each poll used to re-parse
    the YAML, re-validate it and re-chmod the file (issue #348). A ``stat``
    per call is what it costs now: the parse runs on the first call, after a
    change this router wrote, and whenever the file's mtime/size/inode moved
    — so an edit made by hand while the hub runs is still picked up.
    """

    def __init__(self, home: Path) -> None:
        self._home = home
        self._path = config_file_path(home)
        self._config: HubConfig | None = None
        self._stamp: tuple[int, int, int] | None = None

    def _fingerprint(self) -> tuple[int, int, int] | None:
        try:
            stat = self._path.stat()
        except FileNotFoundError:
            return None
        return (stat.st_mtime_ns, stat.st_size, stat.st_ino)

    def get(self) -> HubConfig:
        stamp = self._fingerprint()
        if self._config is None or stamp != self._stamp:
            self._config = load_config(home=self._home)
            self._stamp = self._fingerprint()
        return self._config

    def invalidate(self) -> None:
        """The next :meth:`get` re-reads, whatever the stamp says."""
        self._config = None
        self._stamp = None


def _fixed_by_environment() -> dict[str, str]:
    """The settings of this page an environment variable fixes, and which."""
    return {
        key: variable
        for key, variable in environment_variables().items()
        if key in ModeChangeRequest.model_fields
    }


def _refuse_fixed(current: HubConfig, updates: dict[str, Any]) -> None:
    """Refuse a change the environment would undo at the next start."""
    for key, variable in _fixed_by_environment().items():
        if key in updates and updates[key] != getattr(current, key):
            raise _Refusal("fixed_by_environment", variable=variable)


def _status(active: HubConfig, configured: HubConfig) -> ModeStatusOut:
    return ModeStatusOut(
        active_mode=active.mode,
        configured_mode=configured.mode,
        restart_required=_restart_required(active, configured),
        host=configured.host,
        auth_enabled=configured.auth_enabled,
        oauth_enabled=configured.oauth.enabled,
        oauth_issuer=configured.oauth.issuer,
        dashboard_require_sign_in=configured.dashboard.require_sign_in,
        public_url=configured.exposure.public_url,
        tunnel=configured.exposure.tunnel,
        fixed_by_environment=_fixed_by_environment(),
    )


class TunnelGuidanceOut(BaseModel):
    model_config = ConfigDict(extra="forbid")

    label: str
    config: str
    commands: list[str]
    note: str


class TunnelRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    kind: Literal["tailscale", "cloudflared"]
    local_port: int | None = None
    hostname: str | None = None
    #: The mode the guidance is for — the one being set up, which until it
    #: is saved is not the configured one. Omitted, the configured mode.
    mode: Literal["cloud", "open"] | None = None


class SelfTestRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    public_url: str
    #: The profile whose AI connection to probe; ``default`` when omitted.
    profile: str | None = None


class SelfTestCheckOut(BaseModel):
    model_config = ConfigDict(extra="forbid")

    id: Literal["discovery", "mcp", "gateway", "admin_private", "dashboard_private"]
    passed: bool
    #: The result in English.
    detail: str
    #: The same result as a stable code and the values it names, for a reader
    #: that words it in its own language (issue #734) — see ``SelfTestCode``.
    code: SelfTestCode
    params: dict[str, str]


class SelfTestOut(BaseModel):
    model_config = ConfigDict(extra="forbid")

    checked_url: str
    reachable: bool
    status_code: int | None
    latency_ms: float | None
    #: Empty when reachable; otherwise the first failed check's result, or why
    #: nothing could be checked, in English.
    error: str
    #: ``error`` as a code and its values; ``null`` when reachable.
    error_code: SelfTestCode | None
    error_params: dict[str, str]
    checks: list[SelfTestCheckOut]


class DetectionOut(BaseModel):
    model_config = ConfigDict(extra="forbid")

    tailscale: bool
    cloudflared: bool


class ChecklistItemOut(BaseModel):
    model_config = ConfigDict(extra="forbid")

    id: str
    title: str
    detail: str
    auto: bool
    passed: bool | None


class ExposureOut(BaseModel):
    model_config = ConfigDict(extra="forbid")

    status: ModeStatusOut
    detected: DetectionOut
    checklist: list[ChecklistItemOut]


def build_modes_router(
    config: HubConfig,
    *,
    home: Path,
    event_bus: EventBus | None = None,
    audit_log: ModeAuditLog | None = None,
    oauth_store: OAuthStore | None = None,
) -> APIRouter:
    """Build the exposure-wizard router.

    Args:
        config: the live, running configuration (what this process was
            actually built from). Never mutated — a mode change is written
            to ``config.yaml`` and takes effect on the next restart; the
            response says so via ``restart_required`` rather than
            pretending the running process reconfigured itself live.
        home: the hub's home directory — where ``config.yaml`` and the
            mode-change audit log live.
        event_bus: publishes ``hub.mode_changed`` on a successful change
            when given. Omitted, changes are still validated, persisted
            and audited, just not announced on the bus.
        audit_log: defaults to :class:`~palaia_hub.modes.audit.ModeAuditLog`
            at ``home`` when omitted.
        oauth_store: backs the hardening checklist's "owner account
            configured" item with a real answer; omitted, that item is
            rendered as manual (the router has no way to check).
    """
    audit = audit_log or ModeAuditLog(home)
    path = config_file_path(home)
    rate_limiting_active = config.mode in ("cloud", "open")

    router = APIRouter(tags=["modes"])

    cache = _ConfiguredConfig(home)

    def _configured() -> HubConfig:
        return cache.get()

    @router.get("/api/mode", response_model=ModeStatusOut)
    async def get_mode() -> ModeStatusOut:
        return _status(config, _configured())

    @router.post("/api/mode", response_model=ModeStatusOut)
    async def post_mode(body: ModeChangeRequest) -> ModeStatusOut:
        current = _configured()
        updates = _dotted_updates(body)
        target_mode = body.mode or current.mode
        try:
            _refuse_fixed(current, updates)
            candidate = build_candidate_config(current, _nested_overrides(updates))
            # Issue #242 / SPEC-401 deliverable #5: `open` puts this
            # dashboard on the public internet, so it is accepted only once
            # there is a way to sign in to it. Checked against the
            # *candidate* (the operator may be turning the sign-in server on
            # in the same call) and refused before anything is written, so
            # the wizard says why instead of leaving a config.yaml the hub
            # would refuse to load on its next start. Same rule as
            # `load_config`, in plain language for the person in the
            # dashboard.
            # Issue #561: turning the sign-in server on before a memory
            # exists used to be accepted, and the next start then failed —
            # the server issues access to memories and had none. Refused
            # here, before anything is written.
            if (
                candidate.oauth.enabled
                and not current.oauth.enabled
                and _serves_no_profile(candidate, home=home)
            ):
                raise _Refusal("first_memory")
            if candidate.mode == "open" and not _sign_in_configured(
                candidate, home=home, oauth_store=oauth_store
            ):
                raise _Refusal("open_needs_sign_in")
        except ModeChangeError as exc:
            audit.record(
                from_mode=current.mode,
                to_mode=target_mode,
                accepted=False,
                reason=getattr(exc, "english", str(exc)),
                changed_keys=tuple(updates),
            )
            raise HTTPException(status_code=400, detail=str(exc)) from exc

        patch_config_values(path, updates)
        cache.invalidate()
        audit.record(
            from_mode=current.mode,
            to_mode=candidate.mode,
            accepted=True,
            changed_keys=tuple(updates),
        )
        status = _status(config, candidate)
        if event_bus is not None:
            publish_event(
                event_bus,
                "hub.mode_changed",
                origin="hub",
                data={
                    "from_mode": current.mode,
                    "to_mode": candidate.mode,
                    "restart_required": status.restart_required,
                    "changed_keys": list(updates),
                },
            )
        return status

    @router.get("/api/exposure", response_model=ExposureOut)
    async def get_exposure() -> ExposureOut:
        configured = _configured()
        detection = detect_tunnels()
        owner_configured = None if oauth_store is None else oauth_store.get_owner() is not None
        checklist = build_checklist(
            configured,
            rate_limiting_active=rate_limiting_active,
            owner_account_configured=owner_configured,
        )
        return ExposureOut(
            status=_status(config, configured),
            detected=DetectionOut(tailscale=detection.tailscale, cloudflared=detection.cloudflared),
            checklist=[
                ChecklistItemOut(
                    id=item.id,
                    title=item.title,
                    detail=item.detail,
                    auto=item.auto,
                    passed=item.passed,
                )
                for item in checklist
            ],
        )

    @router.post("/api/exposure/tunnel", response_model=TunnelGuidanceOut)
    async def post_tunnel_guidance(body: TunnelRequest) -> TunnelGuidanceOut:
        configured = _configured()
        # The dashboard asks for the mode it is switching to: guidance for
        # the configured one would point a new Cloud tunnel at the whole
        # hub (8420) while Public is still configured.
        tunnel_mode: Literal["cloud", "open"] = body.mode or (
            "open" if configured.mode == "open" else "cloud"
        )
        # Issue #567: the port the tunnel can actually reach on the server —
        # the loopback publish the installer made — never `config.port`,
        # which inside the image is the hub's own internal port.
        port = body.local_port or default_local_port(tunnel_mode)
        if body.kind == "tailscale":
            guidance = tailscale_guidance(
                mode=tunnel_mode,
                local_port=port,
                hostname=body.hostname or "<this server's tailnet name>",
            )
        else:
            guidance = cloudflared_guidance(
                mode=tunnel_mode,
                local_port=port,
                hostname=body.hostname or "hub.example.com",
            )
        return TunnelGuidanceOut(
            label=guidance.label,
            config=guidance.config,
            commands=list(guidance.commands),
            note=guidance.note,
        )

    @router.post("/api/exposure/selftest", response_model=SelfTestOut)
    async def post_selftest(body: SelfTestRequest, request: Request) -> SelfTestOut:
        # Checked against what the running hub serves: its sign-in address
        # (the issuer it signs tokens for), one of its profiles and — where
        # this hub has it — the credential gateway for devices (SPEC-705).
        issuer = config.oauth.issuer if config.oauth.enabled else None
        has_gateway = any(
            route.path == "/gateway/v1/config" for route in walk_routes(request.app.routes)
        )
        result: SelfTestResult = await check_public_url(
            body.public_url,
            issuer=issuer,
            profile=body.profile or "default",
            mode=config.mode,
            gateway=has_gateway,
        )
        # The setup wizard ticks cloud access on this result, not on
        # configuration alone (issue #561).
        from ..setup_api import record_cloud_check  # lazy: setup_api imports this module

        await asyncio.to_thread(record_cloud_check, home, body.public_url, result.reachable)
        return SelfTestOut(
            checked_url=result.checked_url,
            reachable=result.reachable,
            status_code=result.status_code,
            latency_ms=result.latency_ms,
            error=result.error,
            error_code=result.error_code,
            error_params=result.error_params,
            checks=[
                SelfTestCheckOut.model_validate(
                    {
                        "id": check.id,
                        "passed": check.passed,
                        "detail": check.detail,
                        "code": check.code,
                        "params": check.params,
                    }
                )
                for check in result.checks
            ],
        )

    return router


__all__ = ["ModeChangeRequest", "ModeStatusOut", "build_modes_router"]
