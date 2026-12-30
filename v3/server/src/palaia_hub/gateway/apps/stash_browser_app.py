"""Stash browser MCP App (SPEC-405 deliverable #4, MASTERPLAN §5.7's
Phase-4 "Stash browser" row: "cache entries with TTL/size ... inspection
utility").

Attached to a new ``stash_browse`` tool in
:mod:`palaia_hub.gateway.stash_tools` via ``meta.ui.resourceUri`` — the same
"attach an app to an existing family's own tool" shape SPEC-208 already used
for ``review_queue`` (:mod:`palaia_hub.gateway.
memory_tools`), applied here to the stash family instead of the memory one.
The stash is a hub-level singleton (one per hub, not one per vault), so —
like :mod:`~palaia_hub.gateway.apps.hub_status_app` and
:mod:`~palaia_hub.gateway.apps.market_app` — its tool and its ``ui://``
resource are registered on the *same* ``FastMCP`` instance rather than
needing the shared-registration indirection the per-vault memory family
uses.

**Small by design, on purpose (the SPEC's own words).** ``stash_browse``
never returns a stored *value* — only ``namespace``/``key``/``size_bytes``/
expiry/staleness. A cache entry can hold anything (a job's working state, a
rate-limit counter, a draft) and this is an inspection utility, not a
viewer: seeing what is cached, how big it is and when it expires answers
"is the stash doing something sane" without dumping arbitrary cached data
into a chat transcript. Reading one entry's actual value still works, the
same way it always has, via ``stash_get`` — this app just never calls it.

**Two levels, one tool, same shape as** :mod:`~palaia_hub.gateway.
apps.hub_status_app`'s "call the same tool again to refresh": an empty
``namespace`` argument renders the namespace overview (counts, total size,
budget); passing one of those namespaces back in renders that namespace's
entries. No second tool, no drill-down tool name to thread through
``structured_content`` — the one tool answers both questions depending on
what it is asked.
"""

from __future__ import annotations

from pydantic import BaseModel, ConfigDict, Field

from ...i18n import define_messages
from ...stash.models import StashEntry
from ...stash.service import StashService
from .shell import render_app_page

RESOURCE_URI = "ui://palaia/stash_browser.html"

_TITLE = "palaia · Scratchpad"


class StashBrowseEntry(BaseModel):
    """One cache entry, minus its value (see the module docstring)."""

    model_config = ConfigDict(extra="forbid")

    namespace: str
    key: str
    size_bytes: int
    created_at: float
    updated_at: float
    expires_at: float | None
    stale: bool


class StashBrowseResult(BaseModel):
    """``stash_browse``'s result: the namespace overview, or one
    namespace's entries — see the module docstring for which."""

    model_config = ConfigDict(extra="forbid")

    #: The namespace this result drills into, or ``""`` for the overview.
    namespace: str = ""
    #: Every namespace's entry count (from ``stash_status``) — always
    #: present, so the overview and a drill-down both know what else there
    #: is to look at.
    namespaces: dict[str, int] = Field(default_factory=dict)
    total_entries: int = 0
    total_bytes: int = 0
    budget_bytes: int = 0
    #: This namespace's entries, minus their values. Empty at the overview
    #: level (``namespace == ""``).
    entries: list[StashBrowseEntry] = Field(default_factory=list)


def _to_browse_entry(namespace: str, entry: StashEntry) -> StashBrowseEntry:
    return StashBrowseEntry(
        namespace=namespace,
        key=entry.key,
        size_bytes=entry.size_bytes,
        created_at=entry.created_at,
        updated_at=entry.updated_at,
        expires_at=entry.expires_at,
        stale=entry.stale,
    )


async def collect_stash_browse(service: StashService, namespace: str = "") -> StashBrowseResult:
    status = await service.status()
    namespace = namespace.strip()
    entries: list[StashBrowseEntry] = []
    if namespace:
        listing = await service.list(namespace)
        entries = [_to_browse_entry(namespace, entry) for entry in listing.entries]
    return StashBrowseResult(
        namespace=namespace,
        namespaces=dict(status.namespaces),
        total_entries=status.total_entries,
        total_bytes=status.total_bytes,
        budget_bytes=status.budget_bytes,
        entries=entries,
    )


def stash_browse_summary(result: StashBrowseResult) -> str:
    if not result.namespace:
        if not result.namespaces:
            return "The stash is empty."
        parts = ", ".join(f"{ns} ({count})" for ns, count in result.namespaces.items())
        return (
            f"{result.total_entries} entries, {result.total_bytes}/{result.budget_bytes} "
            f"bytes used, across {len(result.namespaces)} namespace(s): {parts}"
        )
    if not result.entries:
        return f"namespace {result.namespace!r} has no entries."
    lines = [
        f"{len(result.entries)} entr{'y' if len(result.entries) == 1 else 'ies'} "
        f"in {result.namespace!r}:"
    ]
    for entry in result.entries:
        stale_note = " (stale)" if entry.stale else ""
        expiry = "no expiry" if entry.expires_at is None else f"expires {entry.expires_at:.0f}"
        lines.append(f"- {entry.key}: {entry.size_bytes} bytes, {expiry}{stale_note}")
    return "\n".join(lines)


_TEXTS = define_messages(
    "app_stash_browser",
    {
        "en": {
            "title": "Scratchpad",
            "empty": "The scratchpad is empty.",
            "area_empty": "Nothing is stored here.",
            "values_one": "{count} value",
            "values_other": "{count} values",
            "back": "All areas",
            "expires": "expires {when}",
            "stale": "expired",
        },
        "de": {
            "title": "Notizblock",
            "empty": "Der Notizblock ist leer.",
            "area_empty": "Hier ist nichts gespeichert.",
            "values_one": "{count} Wert",
            "values_other": "{count} Werte",
            "back": "Alle Bereiche",
            "expires": "läuft {when} ab",
            "stale": "abgelaufen",
        },
        "es": {
            "title": "Bloc de notas",
            "empty": "El bloc de notas está vacío.",
            "area_empty": "Aquí no hay nada guardado.",
            "values_one": "{count} valor",
            "values_other": "{count} valores",
            "back": "Todas las áreas",
            "expires": "caduca {when}",
            "stale": "caducado",
        },
        "fr": {
            "title": "Bloc-notes",
            "empty": "Le bloc-notes est vide.",
            "area_empty": "Rien n'est enregistré ici.",
            "values_one": "{count} valeur",
            "values_other": "{count} valeurs",
            "back": "Toutes les zones",
            "expires": "expire {when}",
            "stale": "expiré",
        },
        "it": {
            "title": "Blocco appunti",
            "empty": "Il blocco appunti è vuoto.",
            "area_empty": "Qui non è salvato nulla.",
            "values_one": "{count} valore",
            "values_other": "{count} valori",
            "back": "Tutte le aree",
            "expires": "scade {when}",
            "stale": "scaduto",
        },
    },
)

_SCRIPT_JS = r"""
palaiaPanel("palaia-stash-browser", function draw(data, ui) {
  var t = ui.t;

  function browse(area) {
    ui.call("stash_browse", { namespace: area }).then(function (next) {
      draw(next, ui);
    }, function (error) {
      ui.show(ui.line(error.message, true));
    });
  }

  if (data.namespace) {
    ui.show(
      ui.head(data.namespace, ui.button(t("back"), "plain", function () { browse(""); })),
      data.entries.length ? ui.list(data.entries, 8, function (entry) {
        var expiry = entry.stale ? t("stale") : entry.expires_at === null ? ""
          : t("expires", { when: ui.relative(entry.expires_at * 1000) });
        return ui.row(entry.key, expiry, ui.size(entry.size_bytes));
      }) : ui.line(t("area_empty"))
    );
    return;
  }
  var areas = Object.keys(data.namespaces);
  if (!areas.length) {
    ui.show(ui.line(t("empty")));
    return;
  }
  ui.show(ui.head(t("title"), ui.size(data.total_bytes)), ui.list(areas, 8, function (area) {
    return ui.row(area, "", ui.button(t("values", { count: data.namespaces[area] }), "plain",
      function () { browse(area); }));
  }));
});
"""


def render_stash_browser_html() -> str:
    return render_app_page(title=_TITLE, messages=_TEXTS, script_js=_SCRIPT_JS)


__all__ = [
    "RESOURCE_URI",
    "StashBrowseEntry",
    "StashBrowseResult",
    "collect_stash_browse",
    "render_stash_browser_html",
    "stash_browse_summary",
]
