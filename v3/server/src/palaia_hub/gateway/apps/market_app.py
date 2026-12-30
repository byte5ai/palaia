"""Marketplace MCP App (SPEC-304 deliverable #5, MASTERPLAN §5.7 table).

Browse/search as a short list inside the client, with an inline detail
view (permissions, maintainer, verified state) — the same
:class:`~palaia_hub.market.models.MarketEntry` shape the dashboard's own
marketplace screen reads, so nothing here special-cases a source either.

**"Install itself always deep-links to the dashboard consent screen — the
app never performs the install"** (the SPEC's own words, restating
MASTERPLAN §5.7's "security-sensitive administration stays
dashboard-only"). This page contains no install tool call at all: its
"Install" control is a link (opened by the host where it can) to this hub's
dashboard, built server-side from ``config.exposure.public_url`` (the same
field the exposure wizard already fills in — SPEC-205) where that address
serves the dashboard, ``open`` mode (:func:`palaia_hub.app.dashboard_link_base`)
— never a guess at an origin the sandboxed app iframe cannot reliably know.
Any other hub (a locked one, or a cloud one whose public address is the
cloud entry, which refuses the dashboard) shows plain instructions instead
of a dead link, same "never a dead end"
posture :mod:`palaia_hub.gateway.apps.hub_status_app` and the dashboard's
own Clients screen already hold to.
"""

from __future__ import annotations

from fastmcp import FastMCP
from fastmcp.apps import AppConfig
from fastmcp.server.auth import AuthProvider
from fastmcp.tools.base import ToolResult
from mcp.types import ToolAnnotations
from pydantic import BaseModel, ConfigDict, Field

from ...i18n import define_messages
from ...market.models import MarketEntry
from ...market.service import MarketService
from .shell import PANEL_PAGE, render_app_page

RESOURCE_URI = "ui://palaia/marketplace.html"

_TITLE = "palaia · Marketplace"

#: How many results the plain-text fallback (a host without the MCP Apps
#: extension) lists — deliverable #5's "plain-text fallback lists top
#: results".
_TEXT_FALLBACK_LIMIT = 10


class MarketBrowseEntry(BaseModel):
    """One add-on — the fields the list *and* its inline detail view need."""

    model_config = ConfigDict(extra="forbid")

    id: str
    name: str
    one_liner: str
    kind: str
    verified: bool
    provenance: str
    maintainer: str
    permissions: list[str] = Field(default_factory=list)


class MarketBrowseResult(BaseModel):
    model_config = ConfigDict(extra="forbid")

    query: str
    entries: list[MarketBrowseEntry] = Field(default_factory=list)
    stale: bool = False
    #: This hub's dashboard, if known (``config.exposure.public_url`` in
    #: ``open`` mode — SPEC-205) — the base every "Install" deep link is
    #: built from. ``None`` means the page shows plain instructions instead
    #: of a link (see the module docstring).
    dashboard_url: str | None = None


def _to_browse_entry(entry: MarketEntry) -> MarketBrowseEntry:
    return MarketBrowseEntry(
        id=entry.id,
        name=entry.name,
        one_liner=entry.one_liner,
        kind=entry.kind,
        verified=entry.verified,
        provenance=entry.provenance,
        maintainer=entry.maintainer,
        permissions=list(entry.permissions),
    )


class MarketAppDeps:
    """State ``browse_marketplace`` reads — a plain bag, mirroring
    :class:`~palaia_hub.gateway.apps.hub_status_app.HubStatusDeps`."""

    def __init__(self, *, market_service: MarketService, dashboard_url: str | None) -> None:
        self.market_service = market_service
        self.dashboard_url = dashboard_url


async def collect_market_browse(deps: MarketAppDeps, query: str = "") -> MarketBrowseResult:
    result = await deps.market_service.search(query)
    return MarketBrowseResult(
        query=query,
        entries=[_to_browse_entry(e) for e in result.entries],
        stale=result.stale,
        dashboard_url=deps.dashboard_url,
    )


def _text_summary(result: MarketBrowseResult) -> str:
    if not result.entries:
        return "No marketplace entries matched." if result.query else "The marketplace is empty."
    lines = [
        f"{'Search' if result.query else 'Browse'} results"
        f"{f' for {result.query!r}' if result.query else ''} "
        f"({len(result.entries)} found, showing up to {_TEXT_FALLBACK_LIMIT}):"
    ]
    for entry in result.entries[:_TEXT_FALLBACK_LIMIT]:
        mark = "verified" if entry.verified else "unverified"
        lines.append(f"- {entry.name} ({entry.kind}, {mark}) — {entry.one_liner}")
    if result.dashboard_url:
        lines.append(f"Install any of these from the dashboard: {result.dashboard_url}/add-ons")
    else:
        lines.append("Install from palaia's dashboard, under Add-ons.")
    return "\n".join(lines)


_TEXTS = define_messages(
    "app_marketplace",
    {
        "en": {
            "empty": "No add-on found.",
            "addons_one": "{count} add-on",
            "addons_other": "{count} add-ons",
            "by": "By {maintainer}",
            "reviewed": "reviewed by palaia",
            "not_reviewed": "not reviewed by palaia",
            "may": "May use: {permissions}",
            "install": "Install in the dashboard",
            "install_there": "You install it in palaia's dashboard, under Add-ons.",
        },
        "de": {
            "empty": "Kein Add-on gefunden.",
            "addons_one": "{count} Add-on",
            "addons_other": "{count} Add-ons",
            "by": "Von {maintainer}",
            "reviewed": "von palaia geprüft",
            "not_reviewed": "nicht von palaia geprüft",
            "may": "Darf nutzen: {permissions}",
            "install": "Im Dashboard installieren",
            "install_there": "Du installierst es im Dashboard von palaia unter Add-ons.",
        },
        "es": {
            "empty": "No se encontró ningún complemento.",
            "addons_one": "{count} complemento",
            "addons_other": "{count} complementos",
            "by": "De {maintainer}",
            "reviewed": "revisado por palaia",
            "not_reviewed": "no revisado por palaia",
            "may": "Puede usar: {permissions}",
            "install": "Instalar en el panel",
            "install_there": "Lo instalas en el panel de palaia, en Complementos.",
        },
        "fr": {
            "empty": "Aucun module trouvé.",
            "addons_one": "{count} module",
            "addons_other": "{count} modules",
            "by": "Par {maintainer}",
            "reviewed": "vérifié par palaia",
            "not_reviewed": "non vérifié par palaia",
            "may": "Peut utiliser : {permissions}",
            "install": "Installer dans le tableau de bord",
            "install_there": "Tu l'installes dans le tableau de bord de palaia, sous Modules.",
        },
        "it": {
            "empty": "Nessun componente aggiuntivo trovato.",
            "addons_one": "{count} componente aggiuntivo",
            "addons_other": "{count} componenti aggiuntivi",
            "by": "Di {maintainer}",
            "reviewed": "controllato da palaia",
            "not_reviewed": "non controllato da palaia",
            "may": "Può usare: {permissions}",
            "install": "Installa nella dashboard",
            "install_there": "Lo installi nella dashboard di palaia, in Componenti aggiuntivi.",
        },
    },
)

#: Name and one line per add-on. Who made it, what it may do and the way to
#: the install open on a click.
_SCRIPT_JS = r"""
palaiaPanel("palaia-marketplace", function (data, ui) {
  var t = ui.t;

  function installHref(id) {
    return data.dashboard_url.replace(/\/+$/, "") + "/add-ons?install=" + encodeURIComponent(id);
  }

  function addon(entry) {
    var facts = [t("by", { maintainer: entry.maintainer }),
      t(entry.verified ? "reviewed" : "not_reviewed")].join(" · ");
    var name = ui.el("div", "row__main", [
      ui.el("div", "row__title", entry.name), ui.el("div", "row__text", entry.one_liner),
    ]);
    return ui.disclosure(name, "", ui.el("div", "more", [
      ui.el("p", "line", entry.one_liner),
      ui.el("p", "line", facts),
      entry.permissions.length
        ? ui.el("p", "line", t("may", { permissions: entry.permissions.join(", ") })) : null,
      data.dashboard_url
        ? ui.link(t("install"), "", installHref(entry.id))
        : ui.el("p", "line", t("install_there")),
    ]));
  }

  if (!data.entries.length) {
    ui.show(ui.line(t("empty")));
    return;
  }
  ui.show(ui.head(t("addons", { count: data.entries.length })), ui.list(data.entries, 5, addon));
});
"""


def render_marketplace_html() -> str:
    return render_app_page(title=_TITLE, messages=_TEXTS, script_js=_SCRIPT_JS)


def build_market_server(deps: MarketAppDeps, *, auth: AuthProvider | None = None) -> FastMCP:
    """The standalone hub-level ``browse_marketplace`` tool server, mounted
    at ``/mcp/market`` by :func:`palaia_hub.app.create_app` — mirrors
    :func:`~palaia_hub.gateway.apps.hub_status_app.build_hub_status_server`'s
    shape for this SPEC's one hub-level app."""
    server = FastMCP(
        auth=auth,
        name="palaia-marketplace",
        instructions=(
            "IDENTITY: this is the palaia marketplace — browse and search add-ons "
            "(remote tools, containerized servers, skills). Call browse_marketplace "
            "with a search phrase, or with no arguments to see what's available. "
            "Installing is done from this hub's own dashboard, never from here."
        ),
    )

    @server.tool(
        name="browse_marketplace",
        description=(
            "Browse or search palaia's marketplace of add-ons. Shows a short list "
            "in clients that render it, or a plain list otherwise. Installing an "
            "entry always opens this hub's dashboard — this tool never installs "
            "anything itself."
        ),
        annotations=ToolAnnotations(
            readOnlyHint=True, destructiveHint=False, idempotentHint=True, openWorldHint=False
        ),
        app=AppConfig(resource_uri=RESOURCE_URI),
    )
    async def browse_marketplace(query: str = "") -> ToolResult:
        result = await collect_market_browse(deps, query)
        return ToolResult(content=_text_summary(result), structured_content=result)

    @server.resource(RESOURCE_URI, name="marketplace_app", app=PANEL_PAGE)
    def _market_resource() -> str:
        return render_marketplace_html()

    return server


__all__ = [
    "RESOURCE_URI",
    "MarketAppDeps",
    "MarketBrowseEntry",
    "MarketBrowseResult",
    "build_market_server",
    "collect_market_browse",
    "render_marketplace_html",
]
