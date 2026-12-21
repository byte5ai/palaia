"""The dashboard's AI tools and model surface (SPEC-701).

Settings › AI tools and Settings › Model, and the model step of the setup:

* ``GET /api/ai-tools`` / ``POST /api/ai-tools/refresh`` — what the host
  helper finds on the palaia server, one row per tool with a plain state,
  and ``moved`` when securing the server moved the tools to the helper's own
  user and some still need installing or signing in there (issue #826).
* ``GET /api/ai-tools/moved`` — that move as the installer noted it, read
  from the note alone without asking the helper, for the Overview.
* ``POST /api/ai-tools/{tool}/install`` — the tool's official installer,
  its output streamed as NDJSON.
* ``WS /api/ai-tools/{tool}/terminal`` — connects the browser's terminal
  panel to the tool's own sign-in command running on the server. Like every
  WebSocket under ``/api/*`` it opens only with a one-time ticket the
  dashboard fetched for its path from ``POST /api/ws-tickets``, which the
  cross-site guard spends (:mod:`palaia_hub.security.ws_tickets`).
* ``POST /api/ai-tools/{tool}/sign-out`` — the tool's own sign-out command.
* ``POST /api/ai-tools/{tool}/agent-sign-in``, ``GET /api/ai-tools/sign-ins/
  {id}``, ``POST /api/ai-tools/sign-ins/{id}/code`` — the same sign-in for an
  AI app that manages palaia (SPEC-703), which has no terminal:
  :mod:`palaia_hub.aitools.agent_sign_in` reads the link and device code out
  of the tool's output in memory and hands them back.
* ``GET``/``PUT /api/model`` — which model the curator (and consolidation)
  use, persisted to ``config.yaml``'s ``model:`` section and applied to the
  next session without a restart.

Everything here is behind the admin session gate like every ``/api`` route
(:mod:`palaia_hub.admin_session`), and every change needs the CSRF header.

A refusal or failure answers ``{"detail": str, "code": str}``: ``detail`` is
plain text the dashboard shows as is, ``code`` is stable for it to switch on
(the helper's own error codes, :data:`~palaia_hub.aitools.client.
HELPER_ERROR_MESSAGES`, plus this module's). The install stream's and the
terminal's ``error`` frames carry the same ``message`` and ``code``.

**What passes through the terminal and the installer is never stored,
logged or parsed here** (the agent sign-in above reads its output for the
link and code only, in memory, and drops it when the sign-in ends). The
bytes go from the helper to the browser and from the browser to the helper,
and nothing else keeps them. The dashboard alone turns a printed link into
a button. API keys are never part of this surface: the dashboard stores
them with ``PUT /api/secrets/<name>``, and ``/api/model`` only says whether
one is there.
"""

from __future__ import annotations

import asyncio
import codecs
import contextlib
import functools
import json
import logging
import re
from collections.abc import AsyncIterator, Awaitable, Callable
from pathlib import Path
from typing import Any, Literal, cast

import yaml
from fastapi import APIRouter, WebSocket, WebSocketDisconnect
from fastapi.responses import JSONResponse, StreamingResponse
from pydantic import BaseModel, ConfigDict, Field, ValidationError

from ..config import installed_with
from ..i18n import define_messages
from ..modes.cloud_entry import is_cloud_entry
from ..modes.patch import replace_config_section
from ..security.cross_site import WEBSOCKET_REFUSED_CODE
from ..upstream.secrets import SecretStore
from .agent_sign_in import AgentSignIns, SignInError
from .client import (
    LOGIN_MAX_SECONDS,
    DetectResult,
    ExitFrame,
    HelperClient,
    HelperError,
    HelperProtocolError,
    HelperUnavailable,
    OutputFrame,
    StreamFrame,
    ToolStatus,
    describe_failure,
    route_unsupported_text,
)
from .model_settings import (
    TOOL_NAMES,
    ApiModelSettings,
    ModelChoice,
    ModelSettings,
    ProviderName,
    ToolName,
    api_key_secret_name,
)
from .providers import PROVIDERS, resolve_base_url, resolve_model
from .runner import ModelSelection
from .spending import SpendingLedger, SpendingLedgerError

logger = logging.getLogger("palaia_hub.aitools.api")

#: How each tool is named on the dashboard.
TOOL_LABELS: dict[str, str] = {
    "claude": "Claude Code",
    "codex": "Codex",
    "agy": "Antigravity",
    "grok": "Grok Build",
}

#: Claude Code asks for 4 GB of memory (SPEC-701 "Platforms").
_RAM_NEEDS_MB: dict[str, int] = {"claude": 4096}

#: Terminal size a sign-in starts with, until the browser sends its own.
_DEFAULT_COLS = 100
_DEFAULT_ROWS = 30

#: Seconds a sign-out may take.
_SIGN_OUT_TIMEOUT = 120.0

ToolState = Literal[
    "not_installed",
    "signed_out",
    "sign_in_unknown",
    "signed_in",
    "cannot_confine",
    "checking",
    "check_incomplete",
]

#: The note the installer leaves next to the helper's socket when securing
#: the server moved the helper to its own user (``get-palaia.sh``,
#: ``tools_helper_move``; issue #826): ``from=<account>`` and
#: ``tools=<names>``, the tools that account had.
MOVED_NOTE_NAME = "moved"
_MOVED_NOTE_MAX_BYTES = 4096
_ACCOUNT_NAME = re.compile(r"^[a-z_][a-z0-9_-]{0,31}$")
#: The states in which a tool a move left behind still needs the person.
_NOT_YET_SIGNED_IN: frozenset[ToolState] = frozenset(
    {"not_installed", "signed_out", "sign_in_unknown"}
)


# ---------------------------------------------------------------- shapes


class HelperOut(BaseModel):
    model_config = ConfigDict(extra="forbid")

    version: str
    user: str
    arch: str
    glibc: str | None
    mem_mb: int


class ToolOut(BaseModel):
    model_config = ConfigDict(extra="forbid")

    tool: ToolName
    label: str
    found: bool
    path: str | None
    version: str | None
    signed_in: bool | None
    plan: str | None
    confinement: Literal["passed", "failed", "pending"]
    confinement_reason: str | None
    can_sign_out: bool
    sign_in_hint: str | None
    state: ToolState
    ram_warning: bool
    #: Why the tool's network route cannot be used right now (SPEC-709);
    #: palaia then starts none of its programs.
    route_error: str | None
    #: Whether the helper keeps the tool on its network route (Landlock):
    #: ``None`` when the tool's route is ``direct`` or cannot be used now.
    route_enforced: bool | None
    #: Why the route is not enforced, as the helper says it.
    route_enforcement_reason: str | None


class MovedOut(BaseModel):
    """Securing this server moved the AI tools from ``from_user`` to the
    helper's own user (issue #826). Their sign-ins stayed with ``from_user``,
    which palaia never reads or copies (SPEC-701)."""

    model_config = ConfigDict(extra="forbid")

    from_user: str
    #: In ``AiToolsView``: the tools ``from_user`` had that are not installed
    #: or not signed in here yet. From ``GET /api/ai-tools/moved``: every
    #: tool ``from_user`` had.
    tools: list[ToolName]


class AiToolsView(BaseModel):
    model_config = ConfigDict(extra="forbid")

    available: bool
    reason: str | None = None
    helper: HelperOut | None = None
    tools: list[ToolOut] = Field(default_factory=list)
    moved: MovedOut | None = None
    #: How palaia was installed (``PALAIA_INSTALL``: installer, pi, docker;
    #: unset elsewhere), so the dashboard names the fix that fits this
    #: install when the AI tools are not available (#1237).
    install: Literal["installer", "pi", "docker"] | None = None


class SignOutOut(BaseModel):
    model_config = ConfigDict(extra="forbid")

    ok: bool
    code: int


class AgentSignInOut(BaseModel):
    """A sign-in an AI app started (SPEC-703): what to hand to the user."""

    model_config = ConfigDict(extra="forbid")

    sign_in_id: str
    tool: ToolName
    #: The sign-in command still runs (it waits for the user).
    running: bool
    #: The newest link the tool printed: the user opens it in a browser.
    link: str | None
    links: list[str]
    #: The device code the tool showed, for the user to enter on that page.
    device_code: str | None
    #: The tool waits for the code the browser shows to be passed back
    #: (``POST /api/ai-tools/sign-ins/{id}/code``).
    asks_for_code: bool
    exit_code: int | None
    timed_out: bool
    #: Seconds until the sign-in is closed.
    expires_in: int
    #: Whether the tool now reports itself signed in (after the command ended).
    signed_in: bool | None = None


class SignInCodeIn(BaseModel):
    model_config = ConfigDict(extra="forbid")

    #: The code the browser showed the user after signing in.
    code: str


class ApiSettingsOut(BaseModel):
    model_config = ConfigDict(extra="forbid")

    provider: ProviderName
    model: str
    base_url: str | None
    monthly_limit_usd: float
    price_input_per_mtok: float | None
    price_output_per_mtok: float | None
    has_key: bool


class ProviderOut(BaseModel):
    model_config = ConfigDict(extra="forbid")

    id: ProviderName
    label: str
    default_model: str
    needs_base_url: bool
    key_secret: str
    default_price_input_per_mtok: float
    default_price_output_per_mtok: float


class UsageOut(BaseModel):
    model_config = ConfigDict(extra="forbid")

    month: str
    cost_usd: float
    input_tokens: int
    output_tokens: int
    runs: int
    limit_reached: bool


class ModelView(BaseModel):
    model_config = ConfigDict(extra="forbid")

    choice: ModelChoice
    tool: ToolName | None
    api: ApiSettingsOut | None
    providers: list[ProviderOut]
    #: ``None`` only when the spending ledger cannot be read.
    usage: UsageOut | None
    runner_override: bool
    curator_active: bool


class ModelUpdate(BaseModel):
    """``PUT /api/model``. Omitted ``tool``/``api`` keep their current value."""

    model_config = ConfigDict(extra="forbid")

    choice: ModelChoice
    tool: ToolName | None = None
    api: ApiModelSettings | None = None


# ---------------------------------------------------------------- helpers


def tool_state(row: ToolStatus) -> ToolState:
    """The row's state as the contract defines it."""
    if not row.found:
        return "not_installed"
    if row.signed_in is None:
        # The helper could not tell (its status command timed out, or the check
        # failed for a reason that is not about the sign-in). Not the same as
        # signed out: the person may well be signed in.
        return "sign_in_unknown"
    if not row.signed_in:
        return "signed_out"
    if row.confinement == "failed":
        return "cannot_confine"
    if row.confinement == "passed":
        return "signed_in"
    if row.confinement_reason:
        # The helper's restriction check ended without a verdict (it timed
        # out, hit the usage limit or failed); the helper tries again later
        # or on "Check again". Not "checking": nothing runs now (issue #1240).
        return "check_incomplete"
    return "checking"


def read_moved_note(path: Path | None) -> MovedOut | None:
    """The installer's note on a move of the helper (:data:`MOVED_NOTE_NAME`),
    or ``None`` when there is none or it names no account or tool."""
    if path is None:
        return None
    try:
        with path.open("rb") as handle:
            raw = handle.read(_MOVED_NOTE_MAX_BYTES)
    except OSError:
        return None
    fields: dict[str, str] = {}
    for line in raw.decode("utf-8", "replace").splitlines():
        key, sep, value = line.partition("=")
        if sep:
            fields[key.strip()] = value.strip()
    from_user = fields.get("from", "")
    names = [name for name in fields.get("tools", "").split() if name in TOOL_NAMES]
    tools = cast("list[ToolName]", list(dict.fromkeys(names)))
    if not _ACCOUNT_NAME.match(from_user) or not tools:
        return None
    return MovedOut(from_user=from_user, tools=tools)


def moved_note_path(client: HelperClient) -> Path | None:
    """The note sits next to the helper's socket (the folder the container
    gets read-only)."""
    if client.socket_path is None:
        return None
    return client.socket_path.parent / MOVED_NOTE_NAME


def _view(result: DetectResult, note: MovedOut | None = None) -> AiToolsView:
    mem = result.helper.mem_mb
    enforced = result.helper.route_enforcement == "landlock"
    tools = []
    for row in result.tools:
        route_error = row.route_error
        if route_error is None and row.routed and not result.helper.supports_route:
            # palaia starts none of its programs on a helper this old.
            route_error = route_unsupported_text()
        on_route = row.routed and route_error is None
        tools.append(
            ToolOut(
                **row.model_dump(exclude={"routed", "route_error"}),
                route_error=route_error,
                label=TOOL_LABELS.get(row.tool, row.tool),
                state=tool_state(row),
                ram_warning=mem < _RAM_NEEDS_MB.get(row.tool, 0),
                route_enforced=enforced if on_route else None,
                route_enforcement_reason=(
                    result.helper.route_enforcement_reason if on_route and not enforced else None
                ),
            )
        )
    moved = None
    # A note about a user the helper still runs as is not a move. A tool the
    # move left behind stays named until palaia sees it signed in: one whose
    # sign-in could not be checked just now is not known to be signed in.
    if note is not None and note.from_user != result.helper.user:
        states = {row.tool: row.state for row in tools}
        waiting = [
            tool for tool in note.tools if states.get(tool, "not_installed") in _NOT_YET_SIGNED_IN
        ]
        if waiting:
            moved = MovedOut(from_user=note.from_user, tools=waiting)
    return AiToolsView(
        available=True,
        helper=HelperOut(
            **result.helper.model_dump(exclude={"route_enforcement", "route_enforcement_reason"})
        ),
        tools=tools,
        moved=moved,
    )


def render_model_section(settings: ModelSettings) -> str:
    """The ``model:`` section's body as ``config.yaml`` expects it (header
    excluded; :func:`~palaia_hub.modes.patch.replace_config_section` adds it)."""
    payload = settings.model_dump(mode="json", exclude_none=True)
    if not payload.get("key_endpoints"):
        payload.pop("key_endpoints", None)
    dumped = yaml.safe_dump({"model": payload}, default_flow_style=False, sort_keys=False)
    _, _, body = dumped.partition("\n")
    if body and not body.endswith("\n"):
        body += "\n"
    return body or "  choice: none\n"


_T = define_messages(
    "aitools_api",
    {
        "en": {
            "unknown_tool": "palaia knows no AI tool {tool!r}; it knows {known}.",
            "install_nothing": "The install produced nothing.",
            "sign_out_nothing": "Signing out ended without a result.",
            "sign_out_timeout": "Signing out did not finish. Try again in a moment.",
            "tool_not_installed": (
                "{label} is not installed on this palaia server. Install it in "
                "Settings › AI tools first."
            ),
            "tool_sign_in_unknown": (
                "palaia couldn't check whether {label} is signed in just now. Choose "
                "Check again in Settings › AI tools, then pick it once it shows as signed in."
            ),
            "tool_signed_out": (
                "{label} is not signed in on this palaia server. Sign in to it in "
                "Settings › AI tools first."
            ),
            "cannot_confine_reason": (
                "{label} cannot be confined on this server, so palaia does not use it: {reason}"
            ),
            "cannot_confine": (
                "{label} cannot be confined on this server, so palaia does not use it."
            ),
            "checking": (
                "palaia is still checking that {label} can be confined. Try again in a minute."
            ),
            "api_model_missing": "Name the model to use on this endpoint (model.api.model).",
            "api_key_missing": (
                "No API key for {label} is stored yet. Enter the key first; palaia "
                "keeps it in its encrypted secret store."
            ),
        },
        "de": {
            "unknown_tool": "palaia kennt kein KI-Werkzeug {tool!r}; es kennt {known}.",
            "install_nothing": "Die Installation hat nichts ergeben.",
            "sign_out_nothing": "Das Abmelden ist ohne Ergebnis zu Ende gegangen.",
            "sign_out_timeout": (
                "Das Abmelden ist nicht fertig geworden. Versuch es gleich noch einmal."
            ),
            "tool_not_installed": (
                "{label} ist auf diesem palaia-Server nicht installiert. Installiere es "
                "zuerst unter Einstellungen › KI-Werkzeuge."
            ),
            "tool_sign_in_unknown": (
                "palaia konnte gerade nicht prüfen, ob {label} angemeldet ist. Wähl unter "
                "Einstellungen › KI-Werkzeuge „Erneut prüfen“ und such es erst aus, wenn es als "
                "angemeldet angezeigt wird."
            ),
            "tool_signed_out": (
                "{label} ist auf diesem palaia-Server nicht angemeldet. Melde es zuerst unter "
                "Einstellungen › KI-Werkzeuge an."
            ),
            "cannot_confine_reason": (
                "{label} lässt sich auf diesem Server nicht abschotten, deshalb nutzt palaia "
                "es nicht: {reason}"
            ),
            "cannot_confine": (
                "{label} lässt sich auf diesem Server nicht abschotten, deshalb nutzt palaia "
                "es nicht."
            ),
            "checking": (
                "palaia prüft noch, ob sich {label} abschotten lässt. Versuch es in einer "
                "Minute noch einmal."
            ),
            "api_model_missing": (
                "Gib das Modell an, das an diesem Endpunkt genutzt werden soll (model.api.model)."
            ),
            "api_key_missing": (
                "Für {label} ist noch kein API-Schlüssel gespeichert. Gib zuerst den "
                "Schlüssel ein; palaia bewahrt ihn in seinem verschlüsselten Geheimnisspeicher "
                "auf."
            ),
        },
        "es": {
            "unknown_tool": "palaia no conoce ninguna herramienta de IA {tool!r}; conoce {known}.",
            "install_nothing": "La instalación no produjo nada.",
            "sign_out_nothing": "Cerrar sesión terminó sin resultado.",
            "sign_out_timeout": "Cerrar sesión no terminó. Vuelve a intentarlo en un momento.",
            "tool_not_installed": (
                "{label} no está instalado en este servidor de palaia. Instálalo primero en "
                "Ajustes › Herramientas de IA."
            ),
            "tool_sign_in_unknown": (
                "palaia no pudo comprobar ahora si {label} tiene la sesión iniciada. Elige "
                "Comprobar de nuevo en Ajustes › Herramientas de IA y selecciónalo cuando "
                "aparezca con la sesión iniciada."
            ),
            "tool_signed_out": (
                "{label} no tiene la sesión iniciada en este servidor de palaia. Inicia "
                "sesión primero en Ajustes › Herramientas de IA."
            ),
            "cannot_confine_reason": (
                "{label} no se puede aislar en este servidor, así que palaia no lo usa: {reason}"
            ),
            "cannot_confine": (
                "{label} no se puede aislar en este servidor, así que palaia no lo usa."
            ),
            "checking": (
                "palaia aún está comprobando si {label} se puede aislar. Vuelve a intentarlo "
                "en un minuto."
            ),
            "api_model_missing": "Indica el modelo que usar en este endpoint (model.api.model).",
            "api_key_missing": (
                "Aún no hay guardada ninguna clave de API para {label}. Introduce primero la "
                "clave; palaia la guarda en su almacén de secretos cifrado."
            ),
        },
        "fr": {
            "unknown_tool": "palaia ne connaît aucun outil d'IA {tool!r} ; il connaît {known}.",
            "install_nothing": "L'installation n'a rien produit.",
            "sign_out_nothing": "La déconnexion s'est terminée sans résultat.",
            "sign_out_timeout": "La déconnexion ne s'est pas terminée. Réessaie dans un instant.",
            "tool_not_installed": (
                "{label} n'est pas installé sur ce serveur palaia. Installe-le d'abord dans "
                "Réglages › Outils d'IA."
            ),
            "tool_sign_in_unknown": (
                "palaia n'a pas pu vérifier à l'instant si {label} est connecté. Choisis "
                "Vérifier à nouveau dans Réglages › Outils d'IA, puis sélectionne-le quand il "
                "s'affiche comme connecté."
            ),
            "tool_signed_out": (
                "{label} n'est pas connecté sur ce serveur palaia. Connecte-le d'abord dans "
                "Réglages › Outils d'IA."
            ),
            "cannot_confine_reason": (
                "{label} ne peut pas être confiné sur ce serveur, donc palaia ne l'utilise "
                "pas : {reason}"
            ),
            "cannot_confine": (
                "{label} ne peut pas être confiné sur ce serveur, donc palaia ne l'utilise pas."
            ),
            "checking": (
                "palaia vérifie encore que {label} peut être confiné. Réessaie dans une minute."
            ),
            "api_model_missing": (
                "Indique le modèle à utiliser sur ce point d'accès (model.api.model)."
            ),
            "api_key_missing": (
                "Aucune clé d'API pour {label} n'est encore enregistrée. Saisis d'abord la "
                "clé ; palaia la garde dans son stockage de secrets chiffré."
            ),
        },
        "it": {
            "unknown_tool": "palaia non conosce nessuno strumento di AI {tool!r}; conosce {known}.",
            "install_nothing": "L'installazione non ha prodotto nulla.",
            "sign_out_nothing": "La disconnessione è terminata senza risultato.",
            "sign_out_timeout": "La disconnessione non è terminata. Riprova tra poco.",
            "tool_not_installed": (
                "{label} non è installato su questo server palaia. Installalo prima in "
                "Impostazioni › Strumenti di AI."
            ),
            "tool_sign_in_unknown": (
                "palaia non è riuscito a controllare ora se {label} ha effettuato l'accesso. "
                "Scegli Controlla di nuovo in Impostazioni › Strumenti di AI, poi selezionalo "
                "quando risulta con l'accesso effettuato."
            ),
            "tool_signed_out": (
                "{label} non ha effettuato l'accesso su questo server palaia. Accedi prima in "
                "Impostazioni › Strumenti di AI."
            ),
            "cannot_confine_reason": (
                "{label} non può essere confinato su questo server, quindi palaia non lo "
                "usa: {reason}"
            ),
            "cannot_confine": (
                "{label} non può essere confinato su questo server, quindi palaia non lo usa."
            ),
            "checking": (
                "palaia sta ancora controllando se {label} può essere confinato. Riprova tra "
                "un minuto."
            ),
            "api_model_missing": "Indica il modello da usare su questo endpoint (model.api.model).",
            "api_key_missing": (
                "Non è ancora salvata nessuna chiave API per {label}. Inserisci prima la "
                "chiave; palaia la conserva nel suo archivio dei segreti cifrato."
            ),
        },
    },
)


class RouteFailure(Exception):
    """A refusal this surface answers as ``{"detail", "code"}`` (module docstring)."""

    def __init__(self, status: int, code: str, detail: str) -> None:
        super().__init__(detail)
        self.status = status
        self.code = code
        self.detail = detail

    def response(self) -> JSONResponse:
        return JSONResponse(
            {"detail": self.detail, "code": self.code},
            status_code=self.status,
            headers={"Cache-Control": "no-store"},
        )


def _helper_failure(exc: BaseException) -> RouteFailure:
    failure = describe_failure(exc)
    return RouteFailure(failure.status, failure.code, failure.detail)


def _error_frame(exc: BaseException) -> dict[str, str]:
    failure = describe_failure(exc)
    return {"type": "error", "message": failure.detail, "code": failure.code}


def _plain_errors[**P](handler: Callable[P, Awaitable[Any]]) -> Callable[P, Awaitable[Any]]:
    """Answer a :class:`RouteFailure` raised by ``handler`` as its JSON body."""

    @functools.wraps(handler)
    async def wrapper(*args: P.args, **kwargs: P.kwargs) -> Any:
        try:
            return await handler(*args, **kwargs)
        except RouteFailure as failure:
            return failure.response()

    return wrapper


def _check_tool(tool: str) -> ToolName:
    if tool not in TOOL_NAMES:
        raise RouteFailure(
            404, "unknown_tool", _T("unknown_tool", tool=tool, known=", ".join(TOOL_NAMES))
        )
    return tool


# ---------------------------------------------------------------- router


def build_ai_tools_router(
    *,
    client: HelperClient,
    selection: ModelSelection,
    config_path: Path,
    secret_store: SecretStore | None,
    ledger: SpendingLedger | None,
    sign_ins: AgentSignIns | None = None,
    runner_override: bool = False,
    curator_active: Callable[[], bool] | None = None,
    model_chosen: Callable[[], None] | None = None,
) -> APIRouter:
    """The SPEC-701 routes (module docstring).

    Args:
        client: the host helper client (one with no socket reports "no
            helper" on every route).
        selection: the live model choice the curator's runner reads;
            ``PUT /api/model`` updates it after writing ``config.yaml``.
        config_path: this hub's ``config.yaml``.
        secret_store: where API keys live (only their names are read here).
        ledger: the API-key spending ledger, for the usage line.
        sign_ins: the sign-ins AI apps started (SPEC-703; a fresh registry
            by default).
        runner_override: ``curator.runner_command`` is the expert override.
        curator_active: whether the curator runs right now.
        model_chosen: called once ``PUT /api/model`` saved an AI tool or an
            API key, so setup forgets an earlier "Don't tidy up" (#1225).
    """
    router = APIRouter(tags=["ai-tools"])
    agent_sign_ins = sign_ins or AgentSignIns(client)
    model_lock = asyncio.Lock()

    async def _detect(refresh: bool) -> AiToolsView:
        install = cast(Literal["installer", "pi", "docker"] | None, installed_with())
        reason = client.unavailable_reason()
        if reason is not None:
            return AiToolsView(available=False, reason=reason, install=install)
        try:
            result = await client.detect(refresh=refresh)
            view = _view(result, read_moved_note(moved_note_path(client)))
            return view.model_copy(update={"install": install})
        except HelperUnavailable as exc:
            return AiToolsView(available=False, reason=str(exc), install=install)
        except (HelperError, HelperProtocolError) as exc:
            raise _helper_failure(exc) from exc

    @router.get("/api/ai-tools", response_model=AiToolsView)
    @_plain_errors
    async def get_ai_tools() -> AiToolsView:
        return await _detect(refresh=False)

    @router.post("/api/ai-tools/refresh", response_model=AiToolsView)
    @_plain_errors
    async def refresh_ai_tools() -> AiToolsView:
        return await _detect(refresh=True)

    @router.get("/api/ai-tools/moved", response_model=MovedOut | None)
    async def get_ai_tools_moved() -> MovedOut | None:
        return read_moved_note(moved_note_path(client))

    @router.post("/api/ai-tools/{tool}/install")
    @_plain_errors
    async def install_tool(tool: str) -> StreamingResponse:
        name = _check_tool(tool)
        frames = client.install(name)
        # The first frame is read before the response starts, so "no helper"
        # is a plain 503, not a stream that ends at once.
        try:
            first = await anext(frames)
        except StopAsyncIteration as exc:  # pragma: no cover - the client never ends empty
            raise RouteFailure(502, "helper_protocol", _T("install_nothing")) from exc
        except (HelperUnavailable, HelperError, HelperProtocolError) as exc:
            raise _helper_failure(exc) from exc

        async def ndjson() -> AsyncIterator[bytes]:
            decoder = codecs.getincrementaldecoder("utf-8")(errors="replace")

            def line(frame: StreamFrame) -> bytes:
                if isinstance(frame, OutputFrame):
                    payload: dict[str, Any] = {"type": "output", "text": decoder.decode(frame.data)}
                else:
                    payload = {"type": "exit", "code": frame.code}
                return json.dumps(payload).encode("utf-8") + b"\n"

            try:
                yield line(first)
                if isinstance(first, ExitFrame):
                    return
                async for frame in frames:
                    if isinstance(frame, ExitFrame):
                        tail = decoder.decode(b"", final=True)
                        if tail:
                            yield json.dumps({"type": "output", "text": tail}).encode() + b"\n"
                    yield line(frame)
            except (HelperUnavailable, HelperError, HelperProtocolError) as exc:
                yield json.dumps(_error_frame(exc)).encode("utf-8") + b"\n"
            finally:
                await frames.aclose()

        return StreamingResponse(
            ndjson(),
            media_type="application/x-ndjson",
            headers={"Cache-Control": "no-store", "X-Accel-Buffering": "no"},
        )

    async def _sign_in_view(view: dict[str, Any]) -> AgentSignInOut:
        out = AgentSignInOut.model_validate(view)
        if out.running:
            return out
        try:
            row = (await client.detect(refresh=True)).tool(out.tool)
        except (HelperUnavailable, HelperError, HelperProtocolError):
            return out
        return out.model_copy(update={"signed_in": row.signed_in if row else None})

    @router.post("/api/ai-tools/{tool}/agent-sign-in", response_model=AgentSignInOut)
    @_plain_errors
    async def agent_sign_in(tool: str) -> AgentSignInOut:
        """Start a tool's sign-in for an AI app; answers with the link and code."""
        name = _check_tool(tool)
        try:
            view = await agent_sign_ins.start(name)
        except SignInError as exc:
            raise RouteFailure(exc.status, exc.code, exc.detail) from exc
        except (HelperUnavailable, HelperError, HelperProtocolError) as exc:
            raise _helper_failure(exc) from exc
        return await _sign_in_view(view)

    @router.get("/api/ai-tools/sign-ins/{sign_in_id}", response_model=AgentSignInOut)
    @_plain_errors
    async def agent_sign_in_state(sign_in_id: str) -> AgentSignInOut:
        try:
            return await _sign_in_view(agent_sign_ins.get(sign_in_id))
        except SignInError as exc:
            raise RouteFailure(exc.status, exc.code, exc.detail) from exc

    @router.post("/api/ai-tools/sign-ins/{sign_in_id}/code", response_model=AgentSignInOut)
    @_plain_errors
    async def agent_sign_in_code(sign_in_id: str, body: SignInCodeIn) -> AgentSignInOut:
        try:
            return await _sign_in_view(await agent_sign_ins.send_code(sign_in_id, body.code))
        except SignInError as exc:
            raise RouteFailure(exc.status, exc.code, exc.detail) from exc

    @router.post("/api/ai-tools/{tool}/sign-out", response_model=SignOutOut)
    @_plain_errors
    async def sign_out(tool: str) -> SignOutOut:
        name = _check_tool(tool)
        try:
            session = await client.login(name, "sign_out", _DEFAULT_COLS, _DEFAULT_ROWS)
        except (HelperUnavailable, HelperError, HelperProtocolError) as exc:
            raise _helper_failure(exc) from exc
        code: int | None = None
        try:
            async with asyncio.timeout(_SIGN_OUT_TIMEOUT):
                # Only the exit code is kept; whatever the command prints is
                # dropped unread.
                async for frame in session.frames():
                    if isinstance(frame, ExitFrame):
                        code = frame.code
        except TimeoutError as exc:
            raise RouteFailure(504, "sign_out_timeout", _T("sign_out_timeout")) from exc
        except (HelperError, HelperProtocolError) as exc:
            raise _helper_failure(exc) from exc
        finally:
            await session.aclose()
        if code is None:  # pragma: no cover - frames() ends only at an exit
            raise RouteFailure(502, "helper_protocol", _T("sign_out_nothing"))
        return SignOutOut(ok=code == 0, code=code)

    @router.websocket("/api/ai-tools/{tool}/terminal")
    async def terminal(websocket: WebSocket, tool: str) -> None:
        # The cross-site guard already spent this path's one-time ticket and
        # the admin gate (when on) checked the session. The cloud entry
        # never reaches the dashboard's surface.
        if is_cloud_entry(cast(dict[str, Any], websocket.scope)):
            await websocket.close(code=WEBSOCKET_REFUSED_CODE)
            return
        await websocket.accept()
        try:
            name = _check_tool(tool)
        except RouteFailure as failure:
            await _send_json(
                websocket, {"type": "error", "message": failure.detail, "code": failure.code}
            )
            await _close(websocket)
            return
        try:
            session = await client.login(name, "sign_in", _DEFAULT_COLS, _DEFAULT_ROWS)
        except (HelperUnavailable, HelperError, HelperProtocolError) as exc:
            await _send_json(websocket, _error_frame(exc))
            await _close(websocket)
            return
        try:
            await _bridge(websocket, session)
        finally:
            await session.aclose()
            await _close(websocket)

    # ------------------------------------------------------------- model

    def _key_names() -> set[str]:
        if secret_store is None:
            return set()
        return {info.name for info in secret_store.names()}

    def _usage(settings: ModelSettings) -> UsageOut | None:
        if ledger is None:
            return None
        try:
            month = ledger.usage()
        except SpendingLedgerError:
            logger.warning("the model spending ledger cannot be read")
            return None
        limit = settings.api.monthly_limit_usd if settings.api is not None else None
        return UsageOut(
            month=month.month,
            cost_usd=round(month.cost_usd, 6),
            input_tokens=month.input_tokens,
            output_tokens=month.output_tokens,
            runs=month.runs,
            limit_reached=limit is not None and month.cost_usd >= limit,
        )

    def _model_view() -> ModelView:
        settings = selection.current
        keys = _key_names()
        api = None
        if settings.api is not None:
            api = ApiSettingsOut(
                **settings.api.model_dump(),
                has_key=api_key_secret_name(settings.api.provider) in keys,
            )
        return ModelView(
            choice=settings.choice,
            tool=settings.tool,
            api=api,
            providers=[
                ProviderOut(
                    id=info.id,
                    label=info.label,
                    default_model=info.default_model,
                    needs_base_url=info.needs_base_url,
                    key_secret=api_key_secret_name(info.id),
                    default_price_input_per_mtok=info.default_price_input_per_mtok,
                    default_price_output_per_mtok=info.default_price_output_per_mtok,
                )
                for info in PROVIDERS.values()
            ],
            usage=_usage(settings),
            runner_override=runner_override,
            curator_active=bool(curator_active()) if curator_active is not None else False,
        )

    async def _refuse_tool(tool: ToolName) -> None:
        reason = client.unavailable_reason()
        if reason is not None:
            raise RouteFailure(409, "helper_unavailable", reason)
        try:
            result = await client.detect(refresh=False)
        except HelperUnavailable as exc:
            raise RouteFailure(409, "helper_unavailable", str(exc)) from exc
        except (HelperError, HelperProtocolError) as exc:
            raise _helper_failure(exc) from exc
        row = result.tool(tool)
        label = TOOL_LABELS.get(tool, tool)
        if row is None or not row.found:
            raise RouteFailure(
                409,
                "tool_not_installed",
                _T("tool_not_installed", label=label),
            )
        if row.signed_in is None:
            raise RouteFailure(
                409,
                "tool_sign_in_unknown",
                _T("tool_sign_in_unknown", label=label),
            )
        if not row.signed_in:
            raise RouteFailure(
                409,
                "tool_signed_out",
                _T("tool_signed_out", label=label),
            )
        if row.confinement != "passed":
            if row.confinement != "failed":
                detail = _T("checking", label=label)
            elif row.confinement_reason:
                detail = _T("cannot_confine_reason", label=label, reason=row.confinement_reason)
            else:
                detail = _T("cannot_confine", label=label)
            code = "tool_cannot_confine" if row.confinement == "failed" else "tool_checking"
            raise RouteFailure(409, code, detail)

    def _refuse_api(settings: ApiModelSettings) -> None:
        if settings.provider == "openai_compatible" and not resolve_model(settings):
            raise RouteFailure(422, "api_model_missing", _T("api_model_missing"))
        name = api_key_secret_name(settings.provider)
        if name not in _key_names():
            label = PROVIDERS[settings.provider].label
            raise RouteFailure(
                409,
                "api_key_missing",
                _T("api_key_missing", label=label),
            )

    @router.get("/api/model", response_model=ModelView)
    @_plain_errors
    async def get_model() -> ModelView:
        return _model_view()

    @router.put("/api/model", response_model=ModelView)
    @_plain_errors
    async def put_model(body: ModelUpdate) -> ModelView:
        async with model_lock:
            current = selection.current
            fields = body.model_fields_set
            merged = {
                "choice": body.choice,
                "tool": body.tool if "tool" in fields else current.tool,
                "api": (
                    body.api.model_dump()
                    if "api" in fields and body.api is not None
                    else (None if "api" in fields else _dump(current.api))
                ),
                "key_endpoints": _key_endpoints(current, body.api if "api" in fields else None),
            }
            try:
                settings = ModelSettings.model_validate(merged)
            except ValidationError as exc:
                raise RouteFailure(
                    422,
                    "invalid_model",
                    "; ".join(str(err.get("msg", err)) for err in exc.errors()),
                ) from exc
            if settings.choice == "tool" and settings.tool is not None:
                await _refuse_tool(settings.tool)
            if settings.choice == "api" and settings.api is not None:
                _refuse_api(settings.api)
            await asyncio.to_thread(
                replace_config_section, config_path, "model", render_model_section(settings)
            )
            selection.update(settings)
            logger.info("model choice set to %s", settings.choice)
            if settings.choice != "none" and model_chosen is not None:
                await asyncio.to_thread(model_chosen)
        return _model_view()

    return router


def _dump(settings: ApiModelSettings | None) -> dict[str, Any] | None:
    return settings.model_dump() if settings is not None else None


def _key_endpoints(current: ModelSettings, new: ApiModelSettings | None) -> dict[ProviderName, str]:
    """The endpoint each provider's stored key belongs to, after a save:
    what was recorded, the current provider's (it may be replaced now) and
    the new one's. A key keeps the endpoint it was set up for when another
    provider is chosen (#1194)."""
    endpoints: dict[ProviderName, str] = dict(current.key_endpoints)
    for api in (current.api, new):
        if api is not None:
            endpoints[api.provider] = resolve_base_url(api)
    return endpoints


# ------------------------------------------------------------- terminal


async def _send_json(websocket: WebSocket, payload: dict[str, Any]) -> None:
    with contextlib.suppress(WebSocketDisconnect, RuntimeError, OSError):
        await websocket.send_text(json.dumps(payload))


async def _close(websocket: WebSocket) -> None:
    with contextlib.suppress(WebSocketDisconnect, RuntimeError, OSError):
        await websocket.close()


async def _bridge(websocket: WebSocket, session: Any) -> None:
    """Relay the terminal both ways until the command exits, the browser
    leaves, or :data:`LOGIN_MAX_SECONDS` pass. Nothing is kept."""

    async def to_browser() -> None:
        try:
            async for frame in session.frames():
                if isinstance(frame, OutputFrame):
                    await websocket.send_bytes(frame.data)
                else:
                    await _send_json(
                        websocket,
                        {"type": "exit", "code": frame.code, "timed_out": frame.timed_out},
                    )
                    return
        except (HelperError, HelperProtocolError) as exc:
            await _send_json(websocket, _error_frame(exc))

    async def from_browser() -> None:
        while True:
            message = await websocket.receive()
            if message["type"] == "websocket.disconnect":
                return
            text = message.get("text")
            if text is None:
                continue
            try:
                payload = json.loads(text)
            except ValueError:
                continue
            if not isinstance(payload, dict):
                continue
            kind = payload.get("type")
            if kind == "input" and isinstance(payload.get("data"), str):
                await session.send_input(payload["data"].encode("utf-8"))
            elif kind == "resize":
                cols, rows = payload.get("cols"), payload.get("rows")
                if type(cols) is int and type(rows) is int:
                    await session.resize(max(20, min(500, cols)), max(5, min(200, rows)))

    outbound = asyncio.create_task(to_browser())
    inbound = asyncio.create_task(from_browser())
    try:
        done, _ = await asyncio.wait(
            {outbound, inbound}, timeout=LOGIN_MAX_SECONDS, return_when=asyncio.FIRST_COMPLETED
        )
        if not done:
            await _send_json(
                websocket, {"type": "error", "message": "The sign-in was closed after 15 minutes."}
            )
    finally:
        for task in (outbound, inbound):
            task.cancel()
        for task in (outbound, inbound):
            with contextlib.suppress(asyncio.CancelledError, Exception):
                await task


__all__ = [
    "TOOL_LABELS",
    "AiToolsView",
    "ModelUpdate",
    "ModelView",
    "RouteFailure",
    "build_ai_tools_router",
    "render_model_section",
    "tool_state",
]
