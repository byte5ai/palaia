"""Hub status MCP App (SPEC-208 deliverable #2).

The first-tool-call orientation panel: health, vaults, index/embed
backlog, and connected clients — everything a "is everything okay?" glance
needs, in one hub-level tool (``hub_status``) rather than one per vault
(unlike the memory tool family, this information is not vault-scoped —
mounting it once per hub, at ``/mcp/hub``, mirrors the stash tool family's
own hub-level mount in :mod:`palaia_hub.gateway.stash_tools`).

The panel shows the moment it was asked for and has no control of its own:
asking again shows it again.
"""

from __future__ import annotations

import time
from typing import Any

from fastmcp import FastMCP
from fastmcp.apps import AppConfig
from fastmcp.server.auth import AuthProvider
from fastmcp.tools.base import ToolResult
from mcp.types import ToolAnnotations
from pydantic import BaseModel, ConfigDict, Field

from ...i18n import define_messages
from .shell import PANEL_PAGE, render_app_page

RESOURCE_URI = "ui://palaia/hub_status.html"

_TITLE = "palaia · Hub status"


class ClientStatus(BaseModel):
    """One client token's connection health, for the connected-clients tile."""

    model_config = ConfigDict(extra="forbid")

    name: str
    profile: str
    last_used_at: str | None = None


class VaultStatus(BaseModel):
    """One vault's health: identity, size, and embed backlog if indexed."""

    model_config = ConfigDict(extra="forbid")

    key: str
    purpose: str = ""
    note_count: int
    writable: bool
    embed_progress_percent: int | None = None
    embed_summary: str | None = None


class HubStatusResult(BaseModel):
    """What one ``hub_status`` call answers."""

    model_config = ConfigDict(extra="forbid")

    version: str
    mode: str
    uptime_seconds: float
    vaults: list[VaultStatus] = Field(default_factory=list)
    clients: list[ClientStatus] = Field(default_factory=list)


_TEXTS = define_messages(
    "app_hub_status",
    {
        "en": {
            "running": "palaia is running",
            "no_memory": "No memory yet.",
            "notes_one": "{count} note",
            "notes_other": "{count} notes",
            "indexing": "search index {percent} % ready",
            "apps_one": "{count} AI app",
            "apps_other": "{count} AI apps",
            "no_apps": "No AI app has connected yet.",
            "last_used": "last used {ago}",
        },
        "de": {
            "running": "palaia läuft",
            "no_memory": "Noch kein Gedächtnis.",
            "notes_one": "{count} Notiz",
            "notes_other": "{count} Notizen",
            "indexing": "Suchindex zu {percent} % fertig",
            "apps_one": "{count} KI-App",
            "apps_other": "{count} KI-Apps",
            "no_apps": "Noch keine KI-App verbunden.",
            "last_used": "zuletzt genutzt {ago}",
        },
        "es": {
            "running": "palaia está en marcha",
            "no_memory": "Todavía no hay ninguna memoria.",
            "notes_one": "{count} nota",
            "notes_other": "{count} notas",
            "indexing": "índice de búsqueda listo al {percent} %",
            "apps_one": "{count} app de IA",
            "apps_other": "{count} apps de IA",
            "no_apps": "Todavía no se ha conectado ninguna app de IA.",
            "last_used": "último uso {ago}",
        },
        "fr": {
            "running": "palaia fonctionne",
            "no_memory": "Pas encore de mémoire.",
            "notes_one": "{count} note",
            "notes_other": "{count} notes",
            "indexing": "index de recherche prêt à {percent} %",
            "apps_one": "{count} app d'IA",
            "apps_other": "{count} apps d'IA",
            "no_apps": "Aucune app d'IA connectée pour l'instant.",
            "last_used": "dernière utilisation {ago}",
        },
        "it": {
            "running": "palaia è in funzione",
            "no_memory": "Ancora nessuna memoria.",
            "notes_one": "{count} nota",
            "notes_other": "{count} note",
            "indexing": "indice di ricerca pronto al {percent} %",
            "apps_one": "{count} app di AI",
            "apps_other": "{count} app di AI",
            "no_apps": "Nessuna app di AI ancora collegata.",
            "last_used": "ultimo uso {ago}",
        },
    },
)

#: One line that answers "is everything okay?", then each memory with its
#: size. The search index is named only while it is not ready, the AI apps
#: open on a click.
_SCRIPT_JS = r"""
palaiaPanel("palaia-status", function (data, ui) {
  var t = ui.t;
  var used = function (app) { return app.last_used_at ? Date.parse(app.last_used_at) : 0; };
  var apps = data.clients.slice().sort(function (a, b) { return used(b) - used(a); });
  var title = ui.el("div", "head__title is-ok", t("running"));

  function memory(entry) {
    var percent = entry.embed_progress_percent;
    var indexing = typeof percent === "number" && percent < 100;
    return ui.row(entry.key, indexing ? t("indexing", { percent: percent }) : "",
      t("notes", { count: entry.note_count }));
  }
  function app(entry) {
    return ui.row(entry.name, "", used(entry) ? ui.relative(used(entry)) : t("never"));
  }

  ui.show(
    ui.head(title, data.version),
    data.vaults.length ? ui.list(data.vaults, 5, memory) : ui.line(t("no_memory")),
    apps.length
      ? ui.disclosure(t("apps", { count: apps.length }),
          used(apps[0]) ? t("last_used", { ago: ui.relative(used(apps[0])) }) : "",
          ui.list(apps, 8, app))
      : ui.line(t("no_apps"))
  );
});
"""


def render_hub_status_html() -> str:
    return render_app_page(title=_TITLE, messages=_TEXTS, script_js=_SCRIPT_JS)


class HubStatusDeps:
    """The hub-wide state ``hub_status`` reads — a plain bag, not a
    protocol: this tool needs whatever the hub happens to have wired at
    ``create_app`` time (a vault registry, indexes, a token store), none of
    which the per-vault :class:`~palaia_hub.gateway.vault_protocol.
    VaultService` surface has any reason to know about.
    """

    def __init__(
        self,
        *,
        vault_registry: Any,
        indexes: dict[str, Any] | None,
        token_store: Any | None,
        mode: str,
        start_time: float,
    ) -> None:
        self.vault_registry = vault_registry
        self.indexes = indexes or {}
        self.token_store = token_store
        self.mode = mode
        self.start_time = start_time


async def collect_hub_status(deps: HubStatusDeps) -> HubStatusResult:
    from ... import __version__
    from ...index import embed_progress

    vaults: list[VaultStatus] = []
    for record in deps.vault_registry.records():
        engine = await deps.vault_registry.get(record.name)
        info = engine.info()
        percent: int | None = None
        summary: str | None = None
        index = deps.indexes.get(record.name)
        if index is not None:
            status = index.status()
            percent, summary = embed_progress(status.embeds)
        vaults.append(
            VaultStatus(
                key=record.name,
                purpose=info.purpose or "",
                note_count=info.note_count,
                writable=info.writable,
                embed_progress_percent=percent,
                embed_summary=summary,
            )
        )

    clients: list[ClientStatus] = []
    if deps.token_store is not None:
        for info in deps.token_store.list_tokens():
            if info.revoked_at is not None:
                continue
            clients.append(
                ClientStatus(name=info.name, profile=info.profile, last_used_at=info.last_used_at)
            )

    return HubStatusResult(
        version=__version__,
        mode=deps.mode,
        uptime_seconds=round(time.monotonic() - deps.start_time, 3),
        vaults=vaults,
        clients=clients,
    )


def build_hub_status_server(deps: HubStatusDeps, *, auth: AuthProvider | None = None) -> FastMCP:
    """The standalone hub-level ``hub_status`` tool server (mounted at
    ``/mcp/hub`` by :func:`palaia_hub.app.create_app`), mirroring
    :func:`palaia_hub.gateway.stash_tools.build_stash_server`'s shape for
    the one hub-level server this SPEC adds.
    """
    server = FastMCP(
        auth=auth,
        name="palaia-status",
        instructions=(
            "IDENTITY: this is the hub status tool — health, vaults, index/embed "
            "backlog and connected clients for this palaia hub. Call it first to "
            "orient yourself; call it again any time to check in."
        ),
    )

    @server.tool(
        name="hub_status",
        description=(
            "Hub health at a glance: version, operating mode, configured vaults "
            "with their size and embedding backlog, and every client that has "
            "connected. The first-call orientation panel."
        ),
        annotations=ToolAnnotations(
            readOnlyHint=True, destructiveHint=False, idempotentHint=True, openWorldHint=False
        ),
        app=AppConfig(resource_uri=RESOURCE_URI),
    )
    async def hub_status() -> ToolResult:
        result = await collect_hub_status(deps)
        text = (
            f"palaia hub v{result.version} ({result.mode}), up "
            f"{result.uptime_seconds:.0f}s — {len(result.vaults)} vault(s), "
            f"{len(result.clients)} client(s) connected"
        )
        return ToolResult(content=text, structured_content=result)

    @server.resource(RESOURCE_URI, name="hub_status_app", app=PANEL_PAGE)
    def _hub_status_resource() -> str:
        return render_hub_status_html()

    return server


__all__ = [
    "RESOURCE_URI",
    "ClientStatus",
    "HubStatusDeps",
    "HubStatusResult",
    "VaultStatus",
    "build_hub_status_server",
    "collect_hub_status",
    "render_hub_status_html",
]
