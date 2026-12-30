"""Session-monitor MCP App (SPEC-405 deliverable #3, MASTERPLAN §5.7's
Phase-4 "Session monitor / messenger" row: "live agent directory + message
flows").

Its own standalone ``FastMCP`` instance, mounted at ``/mcp/team`` — same
"one hub-level server, not per-vault" shape as
:mod:`~palaia_hub.gateway.apps.hub_status_app` and
:mod:`~palaia_hub.gateway.apps.market_app`, gated on *both* the SPEC-402
directory service and the SPEC-403 messenger service being wired (there is
nothing to monitor without either).

**Sending is the assistant's job.** The panel has no compose form: a
message goes out under an agent's own handle and session secret, which only
that agent holds, so the person asks in the chat. This server registers the
identical ``messenger_send`` tool for that, via
:func:`~palaia_hub.gateway.messenger_tools.register_messenger_send_tool` —
one implementation on two mounts, so an assistant connected only here can
answer what the panel shows.

**Read-only for everyone else: no bodies, no destructive controls.** The
directory + flows read (``session_monitor``) never shows a message body
(the flows feed here is metadata only, same as the dashboard's own
``/api/messenger`` mirror) — an MCP App is not the owner's admin surface,
so it gets the same withheld-body treatment every non-owner reader does.
Ending a conversation and deregistering a session are the SPEC-304 rule
this SPEC inherits: dashboard-only. This page never calls a tool for
either — it deep-links to the dashboard's Agents screen instead, the exact
"Install itself always deep-links..." pattern
:mod:`~palaia_hub.gateway.apps.market_app` already established for its own
destructive-elsewhere action.
"""

from __future__ import annotations

from fastmcp import FastMCP
from fastmcp.apps import AppConfig
from fastmcp.server.auth import AuthProvider
from fastmcp.tools.base import ToolResult
from mcp.types import ToolAnnotations
from pydantic import BaseModel, ConfigDict, Field

from ...auth.enforcement import missing_directory_scope_error, missing_messenger_scope_error
from ...directory.models import SessionRecord
from ...directory.service import DirectoryService
from ...i18n import define_messages
from ...messenger.models import EnvelopeMetadata
from ...messenger.service import MessengerService
from ..messenger_tools import register_messenger_send_tool
from .shell import PANEL_PAGE, render_app_page

RESOURCE_URI = "ui://palaia/team.html"

_TITLE = "palaia · Agents"

#: How many recent flows `session_monitor` renders — a monitor panel, not
#: a full message archive (same reasoning as
#: `~palaia_hub.gateway.apps.market_app`'s text-fallback limit, applied to
#: the structured payload here rather than only the text one).
_FLOW_LIMIT = 30


class TeamMonitorResult(BaseModel):
    """``session_monitor``'s result: the live directory, recent message
    flows (metadata only — no bodies, see the module docstring) and
    this hub's dashboard for the
    destructive controls this app never performs itself."""

    model_config = ConfigDict(extra="forbid")

    sessions: list[SessionRecord] = Field(default_factory=list)
    flows: list[EnvelopeMetadata] = Field(default_factory=list)
    #: This hub's dashboard, if known (`config.exposure.public_url` in `open`
    #: mode, see `palaia_hub.app.dashboard_link_base`) — the
    #: base the "Open in the dashboard" deep link is built from. `None`
    #: means the page shows no link.
    dashboard_url: str | None = None


class TeamAppDeps:
    """State ``session_monitor`` reads — a plain bag, mirroring
    :class:`~palaia_hub.gateway.apps.hub_status_app.HubStatusDeps`."""

    def __init__(
        self,
        *,
        directory_service: DirectoryService,
        messenger_service: MessengerService,
        dashboard_url: str | None,
    ) -> None:
        self.directory_service = directory_service
        self.messenger_service = messenger_service
        self.dashboard_url = dashboard_url


async def collect_team_monitor(deps: TeamAppDeps) -> TeamMonitorResult:
    directory_result = await deps.directory_service.list()
    flows_result = await deps.messenger_service.flows(limit=_FLOW_LIMIT)
    return TeamMonitorResult(
        sessions=directory_result.sessions,
        flows=flows_result.flows,
        dashboard_url=deps.dashboard_url,
    )


def _text_summary(result: TeamMonitorResult) -> str:
    """The plain-text fallback (SPEC-405 deliverable #3): a compact
    directory listing, for a host with no MCP Apps extension."""
    if not result.sessions:
        return "No agents are registered with this hub right now."
    lines = [f"{len(result.sessions)} agent(s) registered:"]
    for session in result.sessions:
        platform = session.platform or "unknown platform"
        scope = session.scope or "no scope reported"
        lines.append(f"- {session.handle} ({platform}, {session.status}) — {scope}")
    if result.flows:
        lines.append(f"{len(result.flows)} recent message(s) — see the dashboard to read them.")
    return "\n".join(lines)


_TEXTS = define_messages(
    "app_team",
    {
        "en": {
            "empty": "No agent is signed in right now.",
            "agents_one": "{count} agent",
            "agents_other": "{count} agents",
            "active": "active",
            "idle": "idle",
            "stale": "not heard from",
            "no_task": "no task named",
            "messages_one": "{count} recent message",
            "messages_other": "{count} recent messages",
            "manage": "Open in the dashboard",
        },
        "de": {
            "empty": "Gerade ist kein Agent angemeldet.",
            "agents_one": "{count} Agent",
            "agents_other": "{count} Agenten",
            "active": "aktiv",
            "idle": "wartet",
            "stale": "meldet sich nicht",
            "no_task": "keine Aufgabe genannt",
            "messages_one": "{count} neuere Nachricht",
            "messages_other": "{count} neuere Nachrichten",
            "manage": "Im Dashboard öffnen",
        },
        "es": {
            "empty": "Ahora mismo no hay ningún agente conectado.",
            "agents_one": "{count} agente",
            "agents_other": "{count} agentes",
            "active": "activo",
            "idle": "en espera",
            "stale": "no responde",
            "no_task": "sin tarea indicada",
            "messages_one": "{count} mensaje reciente",
            "messages_other": "{count} mensajes recientes",
            "manage": "Abrir en el panel",
        },
        "fr": {
            "empty": "Aucun agent n'est connecté en ce moment.",
            "agents_one": "{count} agent",
            "agents_other": "{count} agents",
            "active": "actif",
            "idle": "en attente",
            "stale": "ne répond pas",
            "no_task": "aucune tâche indiquée",
            "messages_one": "{count} message récent",
            "messages_other": "{count} messages récents",
            "manage": "Ouvrir dans le tableau de bord",
        },
        "it": {
            "empty": "Al momento nessun agente è collegato.",
            "agents_one": "{count} agente",
            "agents_other": "{count} agenti",
            "active": "attivo",
            "idle": "in attesa",
            "stale": "non risponde",
            "no_task": "nessun compito indicato",
            "messages_one": "{count} messaggio recente",
            "messages_other": "{count} messaggi recenti",
            "manage": "Apri nella dashboard",
        },
    },
)

#: Who works on what; the recent messages open on a click. Sending one is
#: the assistant's job: the person says so in the chat.
_SCRIPT_JS = r"""
palaiaPanel("palaia-team", function (data, ui) {
  var t = ui.t;
  var TONE = { active: " is-ok", stale: " is-warn" };
  var names = {};
  data.sessions.forEach(function (session) {
    names[session.handle] = session.scope || session.platform || session.handle;
  });

  function agent(session) {
    var where = [session.platform, session.host].filter(Boolean).join(" · ");
    return ui.row(session.scope || t("no_task"), where,
      ui.el("div", "row__side" + (TONE[session.status] || ""), t(session.status)));
  }
  function message(flow) {
    var route = (names[flow.from] || flow.from) + " → " + (names[flow.recipient] || flow.recipient);
    return ui.row(flow.subject, route, ui.relative(flow.created_at * 1000));
  }
  function manageHref() {
    return data.dashboard_url.replace(/\/+$/, "") + "/apps/sessions";
  }

  ui.show(
    data.sessions.length ? ui.head(t("agents", { count: data.sessions.length })) : null,
    data.sessions.length ? ui.list(data.sessions, 5, agent) : ui.line(t("empty")),
    data.flows.length
      ? ui.disclosure(t("messages", { count: data.flows.length }), "",
          ui.list(data.flows, 5, message)) : null,
    data.dashboard_url && data.sessions.length
      ? ui.link(t("manage"), "plain", manageHref()) : null
  );
});
"""


def render_team_html() -> str:
    return render_app_page(title=_TITLE, messages=_TEXTS, script_js=_SCRIPT_JS)


def build_team_server(deps: TeamAppDeps, *, auth: AuthProvider | None = None) -> FastMCP:
    """The standalone hub-level ``session_monitor`` (+ ``messenger_send``)
    server, mounted at ``/mcp/team`` by :func:`palaia_hub.app.create_app` —
    mirrors :func:`~palaia_hub.gateway.apps.hub_status_app.
    build_hub_status_server`'s shape."""
    server = FastMCP(
        auth=auth,
        name="palaia-team",
        instructions=(
            "IDENTITY: this is the team monitor — the live directory of "
            "connected agent sessions and recent message flows for this "
            "palaia hub. Call session_monitor to see who is around and "
            "what has been said (message bodies are not shown here — read "
            "them the same way you always do, with messenger_check/"
            "messenger_thread on your own connection). messenger_send here "
            "is the exact same tool as on the messenger's own connection: "
            "it needs your own handle and session_secret from "
            "directory_register, same as always."
        ),
    )

    @server.tool(
        name="session_monitor",
        description=(
            "The live agent directory and recent message flows (metadata "
            "only — no message bodies). Renders as a panel in clients that "
            "support it, or a compact plain-text listing otherwise."
        ),
        annotations=ToolAnnotations(
            readOnlyHint=True, destructiveHint=False, idempotentHint=True, openWorldHint=False
        ),
        app=AppConfig(resource_uri=RESOURCE_URI),
    )
    async def session_monitor() -> ToolResult:
        # Reuse the directory's/messenger's own established read actions
        # ("directory_list", "messenger_check") to ask for exactly the
        # `directory:read`/`messenger:read` scopes those already carry,
        # rather than adding "session_monitor" to either family's own
        # read-action allow-list — those lists are that family's *own* tool
        # names (asserted exhaustively in
        # ``server/tests/auth/test_directory_scopes.py``/
        # ``test_messenger_scopes.py``), and this tool lives in neither
        # family's server.
        missing = missing_directory_scope_error("directory_list") or missing_messenger_scope_error(
            "messenger_check"
        )
        if missing is not None:
            return ToolResult(content=missing, is_error=True)
        result = await collect_team_monitor(deps)
        return ToolResult(content=_text_summary(result), structured_content=result)

    register_messenger_send_tool(server, deps.messenger_service)

    @server.resource(RESOURCE_URI, name="team_app", app=PANEL_PAGE)
    def _team_resource() -> str:
        return render_team_html()

    return server


__all__ = [
    "RESOURCE_URI",
    "TeamAppDeps",
    "TeamMonitorResult",
    "build_team_server",
    "collect_team_monitor",
    "render_team_html",
]
