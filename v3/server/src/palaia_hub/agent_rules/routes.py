"""REST for agent rules (SPEC-710 "Dashboard", "Device endpoints").

``/api/agent-rules``: the dashboard. Reading rules, texts, hooks and the
preview goes through the dashboard's own gate like every ``/api`` route;
the list of computers and their sync reports, like ``/api/devices``, and
**every change need the signed-in owner** in every mode, or an admin tool
(``hub:admin``): rules are
instructions to every agent, and hooks become commands on the owner's
computers. The refusal comes before the body is read
(:func:`~palaia_hub.admin_session.owner_only_route`).

``/gateway/v1/agents``: the ``palaia`` program on a signed-in computer
(``X-Palaia-Device``). It reads what it serves and reports what it did; it
never changes a rule.
"""

from __future__ import annotations

import json
from collections.abc import Callable, Sequence
from datetime import date
from typing import Any, Literal

from fastapi import APIRouter, HTTPException, Request, Response
from pydantic import BaseModel, ConfigDict, Field

from ..admin_session import owner_only_route, session_owner
from ..i18n import define_messages
from ..security.quiet_validation import QuietValidationRoute
from .matching import match_project
from .models import (
    APP_NAMES,
    APPS,
    BLOCK_BEGIN,
    BLOCK_END,
    BRIEFING_MAX,
    BRIEFING_MIN,
    HOOK_APPS,
    HOOK_EVENT_NAMES,
    HOOK_EVENTS,
    AgentRulesDoc,
    ProjectId,
    normalize_remote,
)
from .render import longest_briefing, render_briefing, render_file_block
from .service import AgentRulesError, AgentRulesService, HookInput, ProjectInput, RuleInput

_T = define_messages(
    "agent_rules_routes",
    {
        "en": {
            "owner_only": (
                "Only a signed-in owner can change agent rules, and nobody is signed in to "
                "this dashboard: rules are instructions to every AI agent, and hooks run on "
                "your computers. Fix: turn on sign-in in Settings › Access & sign-in, then "
                "sign in."
            ),
            "no_device": (
                "There is no signed-in computer {id}. Fix: reload the page; a computer signed out "
                "is gone from the list."
            ),
        },
        "de": {
            "owner_only": (
                "Agent-Regeln ändern geht nur mit dem angemeldeten Inhaber-Konto, und in "
                "diesem Dashboard ist niemand angemeldet: Regeln sind Anweisungen an jeden "
                "KI-Agenten, und Hooks laufen auf deinen Computern. So geht's: Schalte die "
                "Anmeldung unter Einstellungen › Zugang & Anmeldung ein und melde dich an."
            ),
            "no_device": (
                "Es gibt keinen angemeldeten Computer {id}. So geht's: Lade die Seite neu; ein "
                "abgemeldeter Computer steht nicht mehr in der Liste."
            ),
        },
        "es": {
            "owner_only": (
                "Solo un propietario con sesión iniciada puede cambiar las reglas de agentes, "
                "y nadie ha iniciado sesión en este panel: las reglas son instrucciones para "
                "todos los agentes de IA y los hooks se ejecutan en tus ordenadores. Solución: "
                "activa el inicio de sesión en Ajustes › Acceso e inicio de sesión e inicia sesión."
            ),
            "no_device": (
                "No hay ningún ordenador con sesión iniciada {id}. Solución: recarga la página; un "
                "ordenador que cerró sesión ya no aparece en la lista."
            ),
        },
        "fr": {
            "owner_only": (
                "Seul un propriétaire connecté peut modifier les règles des agents, et personne "
                "n'est connecté à ce tableau de bord : les règles sont des instructions pour "
                "tous les agents d'IA, et les hooks s'exécutent sur tes ordinateurs. Solution : "
                "active la connexion dans Réglages › Accès et connexion, puis connecte-toi."
            ),
            "no_device": (
                "Il n'y a pas d'ordinateur connecté {id}. Solution : recharge la page ; un "
                "ordinateur déconnecté n'est plus dans la liste."
            ),
        },
        "it": {
            "owner_only": (
                "Solo un proprietario che ha effettuato l'accesso può cambiare le regole degli "
                "agenti, e nessuno ha effettuato l'accesso a questa dashboard: le regole sono "
                "istruzioni per ogni agente IA e gli hook vengono eseguiti sui tuoi computer. "
                "Soluzione: attiva l'accesso in Impostazioni › Accesso, poi accedi."
            ),
            "no_device": (
                "Non c'è nessun computer collegato {id}. Soluzione: ricarica la pagina; un "
                "computer scollegato non è più nell'elenco."
            ),
        },
    },
)

OwnerRoute = owner_only_route(_T.later("owner_only"))

#: What the dashboard says per app about how the briefing reaches it.
_CHANNEL: dict[str, str] = {app: "hook" for app in HOOK_APPS}


class _Body(BaseModel):
    model_config = ConfigDict(extra="forbid")


class RuleBody(_Body):
    text: str = Field(max_length=4000)
    kind: Literal["always", "situational"] = "always"
    when: str | None = Field(None, max_length=1000)
    recall: str | None = Field(None, max_length=1000)
    project: str | None = Field(None, max_length=48)
    apps: list[str] = Field(default_factory=list, max_length=len(APPS))
    overrides: list[str] = Field(default_factory=list, max_length=50)
    reason: str = Field("", max_length=4000)
    review_by: date | None = None
    enabled: bool = True
    order: int | None = None

    def input(self) -> RuleInput:
        return RuleInput(
            text=self.text,
            kind=self.kind,
            when=self.when,
            recall=self.recall,
            project=self.project,
            apps=self.apps,
            overrides=self.overrides,
            reason=self.reason,
            review_by=self.review_by,
            enabled=self.enabled,
            order=self.order,
        )


class RestoreBody(_Body):
    version: int = Field(ge=1)


class ImportBody(_Body):
    text: str = Field(max_length=100_000)
    kind: Literal["always", "situational"] = "always"
    when: str | None = Field(None, max_length=1000)
    project: str | None = Field(None, max_length=48)
    apps: list[str] = Field(default_factory=list, max_length=len(APPS))
    #: ``false`` lists the rules the text holds and changes nothing.
    apply: bool = False


class ProjectBody(_Body):
    name: str = Field(max_length=400)
    remotes: list[str] = Field(default_factory=list, max_length=20)
    paths: list[str] = Field(default_factory=list, max_length=20)

    def input(self) -> ProjectInput:
        return ProjectInput(name=self.name, remotes=self.remotes, paths=self.paths)


class NewProjectBody(ProjectBody):
    id: ProjectId


class TextBody(_Body):
    body: str = Field(max_length=40_000)


class HookBody(_Body):
    name: str = Field(max_length=400)
    event: Literal[
        "session_start", "user_prompt", "pre_tool_use", "post_tool_use", "stop", "session_end"
    ]
    matcher: str = Field("", max_length=1000)
    command: str = Field(max_length=8000)
    timeout_s: int = 30
    apps: list[str] = Field(max_length=len(HOOK_APPS))
    enabled: bool = True

    def input(self) -> HookInput:
        return HookInput(
            name=self.name,
            event=self.event,
            matcher=self.matcher,
            command=self.command,
            timeout_s=self.timeout_s,
            apps=self.apps,
            enabled=self.enabled,
        )


class SettingsBody(_Body):
    briefing_max_chars: int | None = None
    instructions_digest: bool | None = None


class PreviewBody(_Body):
    app: str = Field(max_length=40)
    project: str | None = Field(None, max_length=48)


def _by(request: Request) -> str:
    return session_owner(request.scope) or "owner"


def _fail(exc: AgentRulesError) -> HTTPException:
    return HTTPException(status_code=exc.status, detail=str(exc.message))


def _without_history(model: BaseModel) -> dict[str, Any]:
    data: dict[str, Any] = model.model_dump(mode="json", exclude={"history"})
    if "text" in data and isinstance(data["text"], dict):
        data["text"].pop("history", None)
    return data


def overview(doc: AgentRulesDoc, devices: Sequence[Any] = ()) -> dict[str, Any]:
    """``GET /api/agent-rules``: everything but the version histories."""
    today = date.today()
    longest = longest_briefing(doc)
    return {
        "revision": doc.revision,
        "settings": doc.settings.model_dump(mode="json"),
        "limits": {"briefing_min": BRIEFING_MIN, "briefing_max": BRIEFING_MAX},
        "longest_briefing": {"chars": longest[0], "app": longest[1], "project": longest[2]},
        "rules": [
            {
                **_without_history(rule),
                "review_due": rule.review_by is not None and rule.review_by <= today,
            }
            for rule in doc.rules
        ],
        "projects": [_without_history(p) for p in doc.projects],
        "global_text": _without_history(doc.global_text),
        "hooks": [_without_history(h) for h in doc.hooks],
        "apps": [
            {
                "id": app,
                "name": APP_NAMES[app],
                "channel": _CHANNEL.get(app, "instructions"),
                "hook_events": [e for e in HOOK_EVENTS if app in HOOK_EVENT_NAMES[e]],
            }
            for app in APPS
        ],
    }


def build_agent_rules_router(
    service: AgentRulesService,
    *,
    list_devices: Callable[[], Sequence[Any]] | None = None,
) -> APIRouter:
    router = APIRouter(
        prefix="/api/agent-rules", tags=["agent-rules"], route_class=QuietValidationRoute
    )

    def write(path: str, methods: list[str], handler: Callable[..., Any], **kw: Any) -> None:
        router.add_api_route(path, handler, methods=methods, route_class_override=OwnerRoute, **kw)

    @router.get("")
    async def get_all() -> dict[str, Any]:
        return overview(service.load())

    # -- rules
    async def create_rule(body: RuleBody, request: Request) -> dict[str, Any]:
        try:
            return _without_history(service.create_rule(body.input(), by=_by(request)))
        except AgentRulesError as exc:
            raise _fail(exc) from exc

    write("/rules", ["POST"], create_rule)

    async def update_rule(rule_id: str, body: RuleBody, request: Request) -> dict[str, Any]:
        try:
            return _without_history(service.update_rule(rule_id, body.input(), by=_by(request)))
        except AgentRulesError as exc:
            raise _fail(exc) from exc

    write("/rules/{rule_id}", ["PUT"], update_rule)

    async def remove_rule(rule_id: str, request: Request) -> dict[str, Any]:
        try:
            return _without_history(service.remove_rule(rule_id, by=_by(request)))
        except AgentRulesError as exc:
            raise _fail(exc) from exc

    write("/rules/{rule_id}", ["DELETE"], remove_rule)

    @router.get("/rules/{rule_id}/history")
    async def rule_history(rule_id: str) -> list[dict[str, Any]]:
        try:
            history = service.rule_history(rule_id)
        except AgentRulesError as exc:
            raise _fail(exc) from exc
        return [v.model_dump(mode="json") for v in reversed(history)]

    async def restore_rule(rule_id: str, body: RestoreBody, request: Request) -> dict[str, Any]:
        try:
            return _without_history(service.restore_rule(rule_id, body.version, by=_by(request)))
        except AgentRulesError as exc:
            raise _fail(exc) from exc

    write("/rules/{rule_id}/restore", ["POST"], restore_rule)

    async def import_rules(body: ImportBody, request: Request) -> dict[str, Any]:
        try:
            items = service.import_rules(
                body.text,
                project=body.project,
                apps=body.apps,
                kind=body.kind,
                when=body.when,
                apply=body.apply,
                by=_by(request),
            )
        except AgentRulesError as exc:
            raise _fail(exc) from exc
        if body.apply:
            return {"applied": True, "rule_ids": items, "rules": []}
        return {"applied": False, "rule_ids": [], "rules": items}

    write("/import", ["POST"], import_rules)

    # -- projects
    async def create_project(body: NewProjectBody, request: Request) -> dict[str, Any]:
        try:
            return _without_history(service.create_project(body.id, body.input(), by=_by(request)))
        except AgentRulesError as exc:
            raise _fail(exc) from exc

    write("/projects", ["POST"], create_project)

    async def update_project(
        project_id: str, body: ProjectBody, request: Request
    ) -> dict[str, Any]:
        try:
            return _without_history(
                service.update_project(project_id, body.input(), by=_by(request))
            )
        except AgentRulesError as exc:
            raise _fail(exc) from exc

    write("/projects/{project_id}", ["PUT"], update_project)

    async def delete_project(project_id: str, request: Request) -> Response:
        try:
            service.delete_project(project_id, by=_by(request))
        except AgentRulesError as exc:
            raise _fail(exc) from exc
        return Response(status_code=204)

    write("/projects/{project_id}", ["DELETE"], delete_project, status_code=204)

    # -- agent texts
    async def set_global_text(body: TextBody, request: Request) -> dict[str, Any]:
        try:
            return _without_history(service.set_text("global", body.body, by=_by(request)))
        except AgentRulesError as exc:
            raise _fail(exc) from exc

    write("/texts/global", ["PUT"], set_global_text)

    async def set_project_text(project_id: str, body: TextBody, request: Request) -> dict[str, Any]:
        try:
            return _without_history(
                service.set_text(f"project:{project_id}", body.body, by=_by(request))
            )
        except AgentRulesError as exc:
            raise _fail(exc) from exc

    write("/texts/projects/{project_id}", ["PUT"], set_project_text)

    @router.get("/texts/{key}/history")
    async def text_history(key: str) -> list[dict[str, Any]]:
        try:
            return [v.model_dump(mode="json") for v in reversed(service.text_history(key))]
        except AgentRulesError as exc:
            raise _fail(exc) from exc

    async def restore_text(key: str, body: RestoreBody, request: Request) -> dict[str, Any]:
        try:
            return _without_history(service.restore_text(key, body.version, by=_by(request)))
        except AgentRulesError as exc:
            raise _fail(exc) from exc

    write("/texts/{key}/restore", ["POST"], restore_text)

    # -- hooks
    async def create_hook(body: HookBody, request: Request) -> dict[str, Any]:
        try:
            return _without_history(service.create_hook(body.input(), by=_by(request)))
        except AgentRulesError as exc:
            raise _fail(exc) from exc

    write("/hooks", ["POST"], create_hook)

    async def update_hook(hook_id: str, body: HookBody, request: Request) -> dict[str, Any]:
        try:
            return _without_history(service.update_hook(hook_id, body.input(), by=_by(request)))
        except AgentRulesError as exc:
            raise _fail(exc) from exc

    write("/hooks/{hook_id}", ["PUT"], update_hook)

    async def delete_hook(hook_id: str, request: Request) -> dict[str, Any]:
        try:
            return _without_history(service.delete_hook(hook_id, by=_by(request)))
        except AgentRulesError as exc:
            raise _fail(exc) from exc

    write("/hooks/{hook_id}", ["DELETE"], delete_hook)

    # -- settings
    async def set_settings(body: SettingsBody, request: Request) -> dict[str, Any]:
        try:
            settings = service.set_settings(
                briefing_max_chars=body.briefing_max_chars,
                instructions_digest=body.instructions_digest,
                by=_by(request),
            )
        except AgentRulesError as exc:
            raise _fail(exc) from exc
        return settings.model_dump(mode="json")

    write("/settings", ["PUT"], set_settings)

    # -- preview (reads only; open like every read)
    @router.post("/preview")
    async def preview(body: PreviewBody) -> dict[str, Any]:
        doc = service.load()
        app = body.app if body.app in APPS else "generic"
        project = body.project if body.project and doc.project(body.project) else None
        briefing = render_briefing(doc, app, project, doc.settings.briefing_max_chars)
        user_block = render_file_block(doc, project_id=None, apps=[app], include_rules=False)
        project_block = (
            render_file_block(doc, project_id=project, apps=[app], include_rules=False)
            if project
            else None
        )
        return {
            "app": app,
            "project": project,
            "briefing": briefing.text,
            "chars": briefing.chars,
            "budget": doc.settings.briefing_max_chars,
            "left_out": briefing.left_out,
            "user_file_block": _wrap(user_block),
            "project_file_block": _wrap(project_block),
        }

    # -- computers: the owner's only, like ``/api/devices`` — names, systems,
    # ids and sync reports with file paths are no rule text anyone the
    # ``locked`` dashboard lets in may read.
    async def devices() -> list[dict[str, Any]]:
        doc = service.load()
        known = list(list_devices()) if list_devices is not None else []
        out: list[dict[str, Any]] = []
        for ref in known:
            entry = doc.devices.get(ref.id)
            out.append(
                {
                    "id": ref.id,
                    "name": ref.name,
                    "platform": ref.platform,
                    "stopped": bool(entry and entry.stopped),
                    "reported_at": entry.reported_at if entry else None,
                    "report": entry.report if entry else None,
                }
            )
        return out

    write("/devices", ["GET"], devices)

    def known_device(device_id: str) -> None:
        if list_devices is not None and device_id not in {d.id for d in list_devices()}:
            raise _fail(AgentRulesError(404, _T.later("no_device", id=device_id)))

    async def stop_device(device_id: str, request: Request) -> dict[str, Any]:
        known_device(device_id)
        return service.set_device_stopped(device_id, True, by=_by(request)).model_dump(mode="json")

    write("/devices/{device_id}/stop", ["POST"], stop_device)

    async def resume_device(device_id: str, request: Request) -> dict[str, Any]:
        known_device(device_id)
        return service.set_device_stopped(device_id, False, by=_by(request)).model_dump(mode="json")

    write("/devices/{device_id}/resume", ["POST"], resume_device)

    return router


def _wrap(block: str | None) -> str | None:
    return f"{BLOCK_BEGIN}\n{block}\n{BLOCK_END}" if block else None


# ---- the palaia program on a computer --------------------------------------------------------


class BriefingRequest(_Body):
    app: str = Field(max_length=40)
    cwd: str | None = Field(None, max_length=4096)
    remotes: list[str] = Field(default_factory=list, max_length=20)


class AppChoice(_Body):
    app: str = Field(max_length=40)
    mode: Literal["hook", "file"] = "hook"
    files: bool = True


class SlotRequest(_Body):
    slot: str = Field(max_length=40)
    apps: list[str] = Field(default_factory=list, max_length=len(APPS))
    include_rules: bool = False
    include_text: bool = True


class RepoRequest(_Body):
    repo: str = Field(max_length=64)
    path: str = Field(max_length=4096)
    remotes: list[str] = Field(default_factory=list, max_length=20)
    slots: list[SlotRequest] = Field(default_factory=list, max_length=10)


class SyncRequest(_Body):
    revision: int | None = None
    apps: list[AppChoice] = Field(default_factory=list, max_length=len(APPS))
    user_slots: list[SlotRequest] = Field(default_factory=list, max_length=10)
    repos: list[RepoRequest] = Field(default_factory=list, max_length=200)


class FileReport(BaseModel):
    """One agent file in a report. The fields palaia compares and shows are
    typed (issue #1258); anything else a program sends is kept as it came."""

    model_config = ConfigDict(extra="allow")

    slot: str | None = None
    level: str | None = None
    apps: list[str] | None = None
    repo: str | None = None
    path: str | None = None
    state: str | None = None
    detail: str | None = None


class ReportRequest(BaseModel):
    """What a computer did; kept as it came, within limits (shown, never run)."""

    model_config = ConfigDict(extra="allow")

    revision: int | None = None
    apps: list[dict[str, Any]] = Field(default_factory=list, max_length=len(APPS))
    files: list[FileReport] = Field(default_factory=list, max_length=500)
    hooks: list[dict[str, Any]] = Field(default_factory=list, max_length=500)


DeviceAuth = Callable[[Request], Any]


def _no_store(payload: Any, status: int = 200) -> Response:
    return Response(
        content=json.dumps(payload).encode("utf-8"),
        status_code=status,
        media_type="application/json",
        headers={"Cache-Control": "no-store"},
    )


def build_agent_rules_device_router(
    service: AgentRulesService,
    *,
    authenticate: Callable[[Request], Any],
    unauthenticated: Callable[[], Response],
    touch: Callable[[str], Any] | None = None,
    on_conflict: Callable[[str, dict[str, Any]], None] | None = None,
) -> APIRouter:
    """``authenticate(request)`` is awaited and returns the device (with an
    ``id``) or ``None``; ``unauthenticated()`` is the refusal to send then."""
    router = APIRouter(prefix="/gateway/v1/agents", tags=["agent-rules-device"])

    async def device_of(request: Request) -> Any:
        device = await authenticate(request)
        if device is not None and touch is not None:
            await touch(device.id)
        return device

    @router.post("/briefing")
    async def briefing(body: BriefingRequest, request: Request) -> Response:
        device = await device_of(request)
        if device is None:
            return unauthenticated()
        doc = service.load()
        entry = doc.devices.get(device.id)
        if entry is not None and entry.stopped:
            return _no_store({"text": "", "chars": 0, "revision": doc.revision, "project": None})
        app = body.app if body.app in APPS else "generic"
        project = match_project(doc, cwd=body.cwd, remotes=body.remotes)
        rendered = render_briefing(
            doc, app, project.id if project else None, doc.settings.briefing_max_chars
        )
        return _no_store(
            {
                "text": rendered.text,
                "chars": rendered.chars,
                "revision": doc.revision,
                "project": {"id": project.id, "name": project.name} if project else None,
            }
        )

    @router.post("/sync")
    async def sync(body: SyncRequest, request: Request) -> Response:
        device = await device_of(request)
        if device is None:
            return unauthenticated()
        doc = service.load()
        entry = doc.devices.get(device.id)
        stopped = bool(entry and entry.stopped)
        if stopped:
            return _no_store(
                {
                    "revision": doc.revision,
                    "stopped": True,
                    "user_slots": [],
                    "repos": [],
                    "hooks": [],
                }
            )
        user_slots = [
            {
                "slot": slot.slot,
                "content": render_file_block(
                    doc,
                    project_id=None,
                    apps=slot.apps,
                    include_rules=slot.include_rules,
                    include_text=slot.include_text,
                ),
            }
            for slot in body.user_slots
        ]
        repos = []
        for repo in body.repos:
            project = match_project(
                doc, cwd=repo.path, remotes=[normalize_remote(r) for r in repo.remotes]
            )
            repos.append(
                {
                    "repo": repo.repo,
                    "project": {"id": project.id, "name": project.name} if project else None,
                    "slots": [
                        {
                            "slot": slot.slot,
                            "content": render_file_block(
                                doc,
                                project_id=project.id,
                                apps=slot.apps,
                                include_rules=slot.include_rules,
                                include_text=slot.include_text,
                            )
                            if project
                            else None,
                        }
                        for slot in repo.slots
                    ],
                }
            )
        hooks = [
            {
                "id": h.id,
                "name": h.name,
                "event": h.event,
                "matcher": h.matcher,
                "command": h.command,
                "timeout_s": h.timeout_s,
                "apps": h.apps,
                "version": h.version,
                "sha": h.sha,
            }
            for h in doc.hooks
            if h.enabled and not h.removed
        ]
        return _no_store(
            {
                "revision": doc.revision,
                "stopped": False,
                "user_slots": user_slots,
                "repos": repos,
                "hooks": hooks,
            }
        )

    @router.post("/report", status_code=204)
    async def report(body: ReportRequest, request: Request) -> Response:
        device = await device_of(request)
        if device is None:
            return unauthenticated()
        sent = body.model_dump(mode="json")
        sent["files"] = [f.model_dump(mode="json", exclude_unset=True) for f in body.files]
        _, conflicts = service.record_report(device.id, sent)
        if on_conflict is not None:
            for conflict in conflicts:
                on_conflict(device.id, conflict)
        return Response(status_code=204, headers={"Cache-Control": "no-store"})

    return router


__all__ = [
    "build_agent_rules_device_router",
    "build_agent_rules_router",
    "overview",
]
