"""The admin tool framework: how one admin tool call runs (SPEC-703).

A tool is an :class:`AdminToolSpec` — a name, plain description, input
schema, the hub routes it stands for, and a handler that calls those routes
through :class:`~palaia_hub.admin.invoker.RouteInvoker`. Every call goes
through :meth:`AdminToolkit.run_tool`, in this order:

1. **May this connection manage palaia?** :class:`~palaia_hub.admin.guard.
   AdminGuard` decides; a refusal changes nothing.
2. **Arguments** — names the schema does not know are refused rather than
   silently dropped.
3. **Say what happens first** (principles 4 and 5). A tool that is hard to
   undo or interrupts service, and *any* call whose change would cut this
   connection's own access, does nothing without ``confirm: true``; it
   answers with a plain description of what would happen, the lock-out
   warning included.
4. **Run** the route(s), in-process.
5. **No secret leaves**: the answer and the journaled arguments are passed
   through :func:`~palaia_hub.admin.journal.redact` with every secret the
   hub stores (principle 6). The one credential a tool may hand out is one
   it just made (a new access key, shown once).
6. **Journal and event**: the call, its redacted arguments and its outcome
   go to the admin journal and the event bus as ``admin.action``.
"""

from __future__ import annotations

import json
import logging
from collections.abc import Awaitable, Callable, Mapping, Sequence
from dataclasses import dataclass, field
from pathlib import Path
from typing import TYPE_CHECKING, Any, Literal

from fastmcp import FastMCP
from fastmcp.server.dependencies import get_access_token
from fastmcp.tools.base import Tool, ToolResult
from mcp.types import ToolAnnotations
from pydantic import BaseModel, PrivateAttr

from .guard import AdminCaller, AdminGuard
from .invoker import RouteInvoker, RouteNotMounted, RouteParamError, template_params
from .journal import JOURNAL_RELATIVE_PATH, AdminJournal, Outcome, redact

if TYPE_CHECKING:  # pragma: no cover - typing only
    from ..auth.store import TokenStore
    from ..oauth import AuthorizationServer
    from ..upstream.secrets import SecretStore

logger = logging.getLogger("palaia_hub.admin")

#: Every admin tool's name starts with this (SPEC-301's naming rule).
TOOL_PREFIX = "palaia_"

#: The ``confirm`` argument every confirm-tool takes.
CONFIRM_ARG = "confirm"
CONFIRM_SCHEMA: dict[str, Any] = {
    "type": "boolean",
    "default": False,
    "description": (
        "true to really do it. Without it nothing changes: you get a plain description "
        "of what would happen, to show the user before asking them."
    ),
}

#: The longest answer text a tool returns; the structured result is whole.
MAX_TEXT = 40_000

Publish = Callable[[str, dict[str, Any]], None]


class AdminToolError(Exception):
    """A plain-language refusal or failure, shown to the calling AI as is."""


@dataclass(frozen=True)
class RouteRef:
    """One hub HTTP route an admin tool stands for."""

    method: str
    path: str


@dataclass
class CallContext:
    """What a tool handler gets: the caller, and the hub's routes."""

    toolkit: AdminToolkit
    caller: AdminCaller

    async def route(
        self,
        method: str,
        path: str,
        *,
        path_params: Mapping[str, Any] | None = None,
        query: Mapping[str, Any] | None = None,
        json_body: Any = None,
        raw_body: bytes | None = None,
        content_type: str | None = None,
    ) -> Any:
        """Run route ``method path``; its JSON answer, or :class:`AdminToolError`."""
        try:
            response = await self.toolkit.invoker.call(
                method,
                path,
                path_params={k: str(v) for k, v in (path_params or {}).items()},
                query=query,
                json_body=json_body,
                raw_body=raw_body,
                content_type=content_type,
            )
        except RouteNotMounted as exc:
            raise AdminToolError(
                "This palaia does not offer that: the part of palaia it belongs to is not "
                f"set up here ({exc})."
            ) from exc
        except RouteParamError as exc:
            raise AdminToolError(str(exc)) from exc
        if not response.ok:
            raise AdminToolError(response.detail())
        return response.body

    async def maybe(self, method: str, path: str, **kwargs: Any) -> Any:
        """:meth:`route`, or ``None`` when it fails (for summaries)."""
        try:
            return await self.route(method, path, **kwargs)
        except AdminToolError:
            return None


Handler = Callable[[CallContext, dict[str, Any]], Awaitable[Any]]
Preview = Callable[[CallContext, dict[str, Any]], Awaitable[str]]
Lockout = Callable[[AdminCaller, dict[str, Any]], str | None]
ConfirmRule = Literal["never", "always", "when"]


@dataclass(frozen=True)
class AdminToolSpec:
    """One admin tool: what it is called, takes, stands for and does."""

    name: str
    family: str
    description: str
    #: JSON schema of the arguments (an object; ``confirm`` included when
    #: the tool can ask for it).
    parameters: dict[str, Any]
    handler: Handler
    #: The hub's routes this tool stands for (the parity test reads these).
    routes: tuple[RouteRef, ...] = ()
    #: For each route whose request body the tool's arguments are taken
    #: from, the body model it uses — the parity test checks it is the
    #: route's own.
    body_models: tuple[tuple[RouteRef, type[BaseModel]], ...] = ()
    #: ``always``: needs ``confirm``; ``when``: needs it when
    #: ``needs_confirm`` says so; ``never``: only when ``lockout`` warns.
    confirm: ConfirmRule = "never"
    needs_confirm: Callable[[dict[str, Any]], bool] | None = None
    #: What the call would do, in plain words (asked only before a confirm).
    preview: Preview | None = None
    #: A warning when the call would cut the calling connection's own access.
    lockout: Lockout | None = None
    #: Arguments never written to the journal.
    secret_args: frozenset[str] = frozenset()
    #: What a call that did not go through (refused, failed) journals
    #: instead of its arguments: only what is safe to keep. A refused
    #: argument may be a token pasted into the wrong field, which no secret
    #: store knows yet (issue #1188). ``None`` journals the arguments.
    refused_args: Callable[[Mapping[str, Any]], dict[str, Any]] | None = None
    read_only: bool = False

    @property
    def takes_confirm(self) -> bool:
        return self.confirm != "never" or self.lockout is not None


def object_schema(
    properties: Mapping[str, Any],
    required: Sequence[str] = (),
    defs: Mapping[str, Any] | None = None,
) -> dict[str, Any]:
    """A closed JSON object schema."""
    schema: dict[str, Any] = {
        "type": "object",
        "properties": dict(properties),
        "additionalProperties": False,
    }
    if required:
        schema["required"] = list(dict.fromkeys(required))
    if defs:
        schema["$defs"] = dict(defs)
    return schema


def string_param(description: str) -> dict[str, Any]:
    return {"type": "string", "description": description}


def body_schema(model: type[BaseModel]) -> tuple[dict[str, Any], list[str], dict[str, Any]]:
    """``model``'s fields as tool arguments: ``(properties, required, $defs)``."""
    schema = model.model_json_schema(ref_template="#/$defs/{model}")
    return (
        dict(schema.get("properties", {})),
        list(schema.get("required", [])),
        dict(schema.get("$defs", {})),
    )


def route_tool(
    name: str,
    family: str,
    description: str,
    method: str,
    path: str,
    *,
    body: type[BaseModel] | None = None,
    params: Mapping[str, str] | None = None,
    path_args: Mapping[str, str] | None = None,
    query: Mapping[str, dict[str, Any]] | None = None,
    confirm: ConfirmRule = "never",
    needs_confirm: Callable[[dict[str, Any]], bool] | None = None,
    preview: Preview | None = None,
    lockout: Lockout | None = None,
    secret_args: Sequence[str] = (),
    refused_args: Callable[[Mapping[str, Any]], dict[str, Any]] | None = None,
    read_only: bool = False,
) -> AdminToolSpec:
    """An admin tool that stands for exactly one hub route.

    Its arguments are the route's path parameters (described by ``params``,
    keyed by the path's own names; ``path_args`` gives one an argument name
    of its own), the fields of its request body model ``body`` (flattened),
    and the ``query`` parameters named. The handler sends them to the route
    unchanged.

    A path parameter and a body field never share an argument: the path
    names the thing the route changes, the body what it becomes, and one
    argument for both could never move a thing to a new identity (issue
    #806: a Telegram rule's bot and chat). Such a tool is refused when it is
    built; name the path parameter apart with ``path_args``.
    """
    path_names = template_params(path)
    renamed = dict(path_args or {})
    if set(renamed) - set(path_names):
        raise ValueError(f"{name}: path_args names no path parameter of {path}")
    arg_of = {param: renamed.get(param, param) for param in path_names}
    properties: dict[str, Any] = {}
    required: list[str] = []
    defs: dict[str, Any] = {}
    for param in path_names:
        properties[arg_of[param]] = string_param((params or {}).get(param, param))
        required.append(arg_of[param])
    body_fields: frozenset[str] = frozenset()
    if body is not None:
        fields, needed, body_defs = body_schema(body)
        shared = sorted(set(arg_of.values()) & set(fields))
        if shared:
            raise ValueError(
                f"{name}: {', '.join(shared)} would be both a path parameter of {path} and a "
                f"field of {body.__name__}; give the path parameter its own name in path_args"
            )
        properties.update(fields)
        required.extend(needed)
        defs.update(body_defs)
        body_fields = frozenset(body.model_fields)
    for key, schema in (query or {}).items():
        properties[key] = schema
    ref = RouteRef(method, path)
    spec_lockout = lockout
    if confirm != "never" or spec_lockout is not None:
        properties[CONFIRM_ARG] = CONFIRM_SCHEMA
    query_names = tuple((query or {}).keys())

    async def handler(context: CallContext, arguments: dict[str, Any]) -> Any:
        json_body = (
            {k: v for k, v in arguments.items() if k in body_fields} if body is not None else None
        )
        return await context.route(
            method,
            path,
            path_params={p: arguments[arg_of[p]] for p in path_names},
            query={q: arguments.get(q) for q in query_names},
            json_body=json_body,
        )

    return AdminToolSpec(
        name=name,
        family=family,
        description=description,
        parameters=object_schema(properties, required, defs),
        handler=handler,
        routes=(ref,),
        body_models=((ref, body),) if body is not None else (),
        confirm=confirm,
        needs_confirm=needs_confirm,
        preview=preview,
        lockout=spec_lockout,
        secret_args=frozenset(secret_args),
        refused_args=refused_args,
        read_only=read_only,
    )


class AdminTool(Tool):
    """The fastmcp face of an :class:`AdminToolSpec`.

    Its ``auth`` is the guard's check, so fastmcp lists and resolves it only
    for a connection that may manage palaia; :meth:`run` asks the guard
    again (see :mod:`palaia_hub.admin.guard`).
    """

    _spec: AdminToolSpec = PrivateAttr()
    _toolkit: AdminToolkit = PrivateAttr()

    @classmethod
    def build(cls, spec: AdminToolSpec, toolkit: AdminToolkit) -> AdminTool:
        tool = cls(
            name=spec.name,
            description=spec.description,
            parameters=spec.parameters,
            annotations=ToolAnnotations(
                readOnlyHint=spec.read_only,
                destructiveHint=spec.confirm == "always",
                idempotentHint=spec.read_only,
                openWorldHint=False,
            ),
            tags={"palaia-admin", f"palaia-admin:{spec.family}"},
            auth=toolkit.guard.auth_check,
        )
        tool._spec = spec
        tool._toolkit = toolkit
        return tool

    async def run(self, arguments: dict[str, Any]) -> ToolResult:
        return await self._toolkit.run_tool(self._spec, arguments)


@dataclass
class AdminToolkit:
    """Everything SPEC-703 adds to the hub, in one object.

    Built by :func:`palaia_hub.serve.build_production_app` before the
    gateway (whose profiles mount :attr:`server`) and bound to the app by
    :func:`palaia_hub.app.create_app` (which gives it the routes to run and
    the event bus to report on).
    """

    home: Path
    token_store: TokenStore | None = None
    oauth_server: AuthorizationServer | None = None
    secret_store: SecretStore | None = None
    #: Extra tool families (``(toolkit) -> specs``), for families whose
    #: service is wired outside this package.
    extra_families: Sequence[Callable[[AdminToolkit], Sequence[AdminToolSpec]]] = ()
    guard: AdminGuard = field(init=False)
    invoker: RouteInvoker = field(init=False)
    journal: AdminJournal = field(init=False)
    specs: dict[str, AdminToolSpec] = field(init=False)
    server: FastMCP = field(init=False)
    _publish: Publish | None = field(init=False, default=None)

    def __post_init__(self) -> None:
        from .catalog import build_catalog  # the families import this module

        self.guard = AdminGuard(token_store=self.token_store, oauth_server=self.oauth_server)
        self.invoker = RouteInvoker()
        self.journal = AdminJournal(self.home / JOURNAL_RELATIVE_PATH)
        specs = list(build_catalog(self))
        for family in self.extra_families:
            specs.extend(family(self))
        self.specs = {}
        for spec in specs:
            if not spec.name.startswith(TOOL_PREFIX) or spec.name in self.specs:
                raise ValueError(f"admin tool name {spec.name!r} is not unique or not prefixed")
            self.specs[spec.name] = spec
        self.server = FastMCP(name="palaia-admin")
        for spec in self.specs.values():
            self.server.add_tool(AdminTool.build(spec, self))

    def bind(self, app: Any, *, publish: Publish | None = None) -> None:
        """Run tools against ``app``'s routes; report on ``publish``."""
        self.invoker.bind(app)
        self._publish = publish

    def close(self) -> None:
        self.journal.close()

    # ------------------------------------------------------------- running

    def secret_values(self) -> list[str]:
        """Every secret this hub stores, to keep out of answers and the journal."""
        store = self.secret_store
        if store is None:
            return []
        values: list[str] = []
        try:
            for info in store.names():
                value = store.get(info.name)
                if value:
                    values.append(value)
        except Exception:  # noqa: BLE001 - a store that cannot be read hides nothing extra
            logger.exception("could not read the secret store to hide its values")
        return values

    async def run_tool(self, spec: AdminToolSpec, arguments: Mapping[str, Any]) -> ToolResult:
        token = get_access_token()
        denial = self.guard.denial(token)
        if denial is not None or token is None:
            return ToolResult(content=denial or "refused", is_error=True)
        caller = self.guard.caller(token)
        args = dict(arguments or {})
        known = set(spec.parameters.get("properties", {}))
        unknown = sorted(set(args) - known)
        if unknown:
            return self._finish(
                spec,
                caller,
                args,
                "failed",
                f"{spec.name} does not take {', '.join(unknown)}. It takes: "
                f"{', '.join(sorted(known)) or 'no arguments'}.",
                error=True,
            )
        confirmed = args.pop(CONFIRM_ARG, False) is True
        warning = spec.lockout(caller, args) if spec.lockout is not None else None
        needs = (
            spec.confirm == "always"
            or (
                spec.confirm == "when"
                and spec.needs_confirm is not None
                and spec.needs_confirm(args)
            )
            or warning is not None
        )
        context = CallContext(toolkit=self, caller=caller)
        if needs and not confirmed:
            try:
                what = (
                    await spec.preview(context, args)
                    if spec.preview is not None
                    else f"{spec.description.split('.')[0]}."
                )
            except AdminToolError as exc:
                return self._finish(spec, caller, args, "failed", str(exc), error=True)
            text = "Nothing was changed yet. This would: " + what
            if warning:
                text += "\n\nWarning: " + warning
            text += (
                "\n\nAsk the user. If they agree, call "
                f"{spec.name} again with the same arguments and confirm: true."
            )
            return self._finish(
                spec,
                caller,
                args,
                "preview",
                text,
                structured={"done": False, "preview": what, "lockout_warning": warning},
            )
        try:
            result = await spec.handler(context, args)
        except AdminToolError as exc:
            return self._finish(spec, caller, args, "failed", str(exc), error=True)
        except Exception:  # noqa: BLE001 - one tool's bug must not take the hub down
            logger.exception("admin tool %s failed", spec.name)
            return self._finish(
                spec,
                caller,
                args,
                "failed",
                f"palaia could not finish {spec.name}: an internal error. The hub's log has "
                "the details.",
                error=True,
            )
        return self._finish(spec, caller, args, "done", "", structured={"result": result})

    def _finish(
        self,
        spec: AdminToolSpec,
        caller: AdminCaller,
        args: Mapping[str, Any],
        outcome: Outcome,
        message: str,
        *,
        structured: dict[str, Any] | None = None,
        error: bool = False,
    ) -> ToolResult:
        secrets = self.secret_values()
        if outcome == "failed" and spec.refused_args is not None:
            args = spec.refused_args(args)
        safe_args = redact(args, secret_keys=spec.secret_args, secret_values=secrets)
        safe_message = str(redact(message, secret_values=secrets))
        safe_structured = (
            redact(structured, secret_values=secrets) if structured is not None else None
        )
        journal_message = safe_message if outcome != "done" else _summary(safe_structured)
        try:
            entry = self.journal.record(
                tool=spec.name,
                connection=caller.describe(),
                arguments=safe_args,
                outcome=outcome,
                message=journal_message[:500],
            )
            if self._publish is not None:
                self._publish("admin.action", entry.model_dump())
        except Exception:  # noqa: BLE001 - the answer still goes out; the log says why
            logger.exception("could not write the admin journal for %s", spec.name)
        if error:
            return ToolResult(content=safe_message, is_error=True)
        text = safe_message
        if not text:
            body = safe_structured.get("result") if safe_structured else None
            text = json.dumps(body, ensure_ascii=False, indent=1, default=str)
            if len(text) > MAX_TEXT:
                text = text[:MAX_TEXT] + "\n… (cut; the structured result is complete)"
        return ToolResult(content=text, structured_content=safe_structured)


def _summary(structured: dict[str, Any] | None) -> str:
    """One line for the journal about what a finished call answered."""
    if not structured:
        return "Done."
    result = structured.get("result")
    if isinstance(result, dict):
        keys = ", ".join(list(result)[:6])
        return f"Done ({keys})." if keys else "Done."
    if isinstance(result, list):
        return f"Done ({len(result)} items)."
    return "Done."


__all__ = [
    "CONFIRM_ARG",
    "TOOL_PREFIX",
    "AdminTool",
    "AdminToolError",
    "AdminToolSpec",
    "AdminToolkit",
    "CallContext",
    "RouteRef",
    "body_schema",
    "object_schema",
    "route_tool",
    "string_param",
]
