"""The one merged marketplace read model (SPEC-303 deliverable #4).

:class:`MarketService` is the single place that knows about the sources —
the curated index (palaia's official add-ons bundled with the release, or
the signed index an operator configured) and manual entries — and the only
thing SPEC-304's UI/install flows talk to. Every result is a
:class:`~palaia_hub.market.models.MarketEntry`, whichever source it came
from.

The official MCP registry is not a source (owner decision 2026-12-12,
SPEC-303): too many listings to find anything in, most of them unusable,
and its listings could steer what the package runner loads.
"""

from __future__ import annotations

import logging
from collections.abc import Callable, Iterable
from dataclasses import dataclass, field
from typing import Any

from ..i18n import define_messages
from .curated import CuratedIndexClient, CuratedIndexResult
from .localize import search_texts
from .manual import ListedIdError, ManualEntryStore
from .models import ManualEntryCreate, MarketEntry, Provenance
from .official import OfficialCatalogStatus

logger = logging.getLogger("palaia_hub.market.service")

#: A hub subsystem that cannot depend on the event bus directly reports
#: through this narrow hook instead, same pattern as
#: ``palaia_hub.stash.service.StashService.publish`` — ``app.py`` wires it
#: onto the real :class:`~palaia_hub.events.bus.EventBus` when both a
#: ``market_service`` and an ``event_bus`` are given.
PublishHook = Callable[[str, dict[str, Any]], None]


_T = define_messages(
    "market_service",
    {
        "en": {
            "unknown_entry": (
                "palaia's marketplace has no add-on {entry_id!r}. It offers palaia's official "
                "add-ons, the reviewed list this server follows if it has one, and servers "
                "added here by hand; it does not offer servers from the public MCP registry. "
                "To use another MCP server, add it by hand with its address: an AI app you "
                "allowed to manage palaia (AI apps › Manage palaia) can do that for you."
            ),
        },
        "de": {
            "unknown_entry": (
                "Im Marktplatz von palaia gibt es kein Add-on {entry_id!r}. Er bietet die "
                "offiziellen Add-ons von palaia, die geprüfte Liste, der dieser Server folgt "
                "(falls er eine hat), und von Hand hinzugefügte Server; Server aus der "
                "öffentlichen MCP-Registry bietet er nicht an. Um einen anderen MCP-Server zu "
                "nutzen, füge ihn mit seiner Adresse von Hand hinzu: Eine KI-App, der du erlaubt "
                "hast, palaia zu verwalten (KI-Apps › palaia verwalten), kann das für dich "
                "übernehmen."
            ),
        },
        "es": {
            "unknown_entry": (
                "El mercado de palaia no tiene ningún complemento {entry_id!r}. Ofrece los "
                "complementos oficiales de palaia, la lista revisada que sigue este servidor "
                "si tiene una y los servidores añadidos a mano; no ofrece servidores del "
                "registro público de MCP. Para usar otro servidor MCP, añádelo a mano con su "
                "dirección: una app de IA a la que hayas permitido administrar palaia (Apps de "
                "IA › Administrar palaia) puede hacerlo por ti."
            ),
        },
        "fr": {
            "unknown_entry": (
                "La place de marché de palaia n'a aucun module {entry_id!r}. Elle propose les "
                "modules officiels de palaia, la liste vérifiée que suit ce serveur s'il en a "
                "une, et les serveurs ajoutés à la main ; elle ne propose pas de serveurs du "
                "registre MCP public. Pour utiliser un autre serveur MCP, ajoute-le à la main "
                "avec son adresse : une app d'IA que tu as autorisée à gérer palaia (Apps d'IA "
                "› Gérer palaia) peut le faire pour toi."
            ),
        },
        "it": {
            "unknown_entry": (
                "Il marketplace di palaia non ha nessun componente aggiuntivo {entry_id!r}. "
                "Offre i componenti ufficiali di palaia, l'elenco verificato che questo server "
                "segue se ne ha uno e i server aggiunti a mano; non offre server del registro "
                "MCP pubblico. Per usare un altro server MCP, aggiungilo a mano con il suo "
                "indirizzo: un'app di AI a cui hai permesso di gestire palaia (App di AI › "
                "Gestisci palaia) può farlo per te."
            ),
        },
    },
)


def unknown_entry_message(entry_id: str) -> str:
    """What palaia says about an id no source lists — a typo, an entry that
    was removed, or a server from the public MCP registry, which palaia no
    longer offers."""
    return _T("unknown_entry", entry_id=entry_id)


@dataclass(frozen=True, slots=True)
class HiddenEntry:
    """An entry added by hand whose id a listed add-on uses by now. It is
    never offered (one id, one add-on); the owner can still see and remove it."""

    entry: MarketEntry
    #: The listed add-on its id stands for.
    hidden_by: MarketEntry
    #: Names this entry when it is removed.
    revision: str


@dataclass(frozen=True, slots=True)
class MarketSearchResult:
    #: Each is what :meth:`MarketService.get_entry` answers for its id.
    entries: tuple[MarketEntry, ...]
    stale: bool
    #: Per-source honest notes (empty string when that source had none),
    #: e.g. {"curated": "serving last verified copy"}.
    notes: dict[str, str]
    #: Where palaia's official add-ons come from (issue #409); ``None`` when
    #: the search did not include the curated source.
    catalog: OfficialCatalogStatus | None = None
    #: Entries added by hand that match but are not offered, because a listed
    #: add-on uses their id.
    hidden: tuple[HiddenEntry, ...] = ()
    #: The revision of each entry added by hand in ``entries``, by its id:
    #: names the entry when it is removed, as :attr:`HiddenEntry.revision`.
    revisions: dict[str, str] = field(default_factory=dict)


def _by_id(entries: Iterable[MarketEntry]) -> dict[str, MarketEntry]:
    """One entry per id, the first one listed: the rule the search and the
    lookup by id share."""
    found: dict[str, MarketEntry] = {}
    for entry in entries:
        found.setdefault(entry.id, entry)
    return found


class MarketService:
    """Merges the curated index and manual entries into one API."""

    def __init__(
        self,
        *,
        curated_client: CuratedIndexClient,
        manual_store: ManualEntryStore,
    ) -> None:
        self.curated_client = curated_client
        self.manual_store = manual_store
        #: Set by ``app.py`` to bridge ``market.index.updated`` onto the
        #: hub's real event bus; a no-op default keeps this service usable
        #: standalone (tests, scripts) with no bus at all.
        self.publish: PublishHook = lambda event, data: None

    async def search(
        self, query: str = "", *, source: Provenance | None = None
    ) -> MarketSearchResult:
        """Search across whichever sources ``source`` selects (all of them
        when omitted), merged into one list, one shape.

        Every entry is the one :meth:`get_entry` resolves its id to, before
        any word is looked for (rc24 review M8): a card never leads to another
        add-on's plan. An entry added by hand under an id that is listed by
        now comes back in ``hidden`` instead.
        """
        entries: list[MarketEntry] = []
        hidden: list[HiddenEntry] = []
        revisions: dict[str, str] = {}
        stale = False
        notes: dict[str, str] = {}
        catalog: OfficialCatalogStatus | None = None

        curated = await self.curated_client.fetch()
        listed = _by_id(curated.entries)
        if source in (None, "official", "curated"):
            catalog = curated.catalog
            # One client serves both: palaia's official add-ons and the
            # index the owner configured, told apart by ``provenance``.
            entries.extend(e for e in listed.values() if source in (None, e.provenance))
            if curated.warning and not curated.stale:
                # Issue #409: "no index configured" is a note, not staleness.
                notes["curated"] = curated.warning
            if curated.stale:
                stale = True
                notes["curated"] = curated.warning or "serving last verified copy"

        if source in (None, "manual"):
            for entry, revision in self.manual_store.list_revisions():
                hidden_by = listed.get(entry.id)
                if hidden_by is None:
                    entries.append(entry)
                    revisions[entry.id] = revision
                else:
                    hidden.append(HiddenEntry(entry, hidden_by, revision))

        if query:
            # Owner decision 2026-12-23: the words the owner reads match too,
            # so "Aktien" finds Finance in a German dashboard.
            needle = query.lower()

            def matches(entry: MarketEntry) -> bool:
                return any(needle in text.lower() for text in search_texts(entry))

            entries = [e for e in entries if matches(e)]
            hidden = [h for h in hidden if matches(h.entry)]

        return MarketSearchResult(
            entries=tuple(entries),
            stale=stale,
            notes=notes,
            catalog=catalog,
            hidden=tuple(hidden),
            revisions={e.id: revisions[e.id] for e in entries if e.id in revisions},
        )

    async def get_entry(
        self, entry_id: str, *, curated: CuratedIndexResult | None = None
    ) -> MarketEntry | None:
        """Look up one entry by id: palaia's official add-ons and the
        configured index first, then entries added by hand. An entry added by
        hand never stands in for an official one (owner decision 2026-12-23,
        the second review of the Add-ons page): installing ``palaia.browser``
        installs palaia's browser, whatever was added under that id.
        ``None`` for an id no source lists — :func:`unknown_entry_message`
        says why.

        ``curated`` lets a caller resolving *many* ids in one request
        (``GET /api/market/installed``) hand over one already-fetched
        index instead of asking the client once per id (issue #321).
        """
        if curated is None:
            curated = await self.curated_client.fetch()
        return _by_id(curated.entries).get(entry_id) or self.manual_store.get(entry_id)

    async def refresh_curated_index(self) -> CuratedIndexResult:
        """Force a fetch of palaia's official catalog and the curated index
        and emit ``market.index.updated`` (SPEC-303 deliverable #5) with the
        outcome, whether fresh or a refused/offline fallback — the event
        names both cases honestly. Returns the result, whose ``catalog``
        says where the official add-ons come from now."""
        result = await self.curated_client.fetch(force=True)
        self.publish(
            "market.index.updated",
            {
                "generated_at": result.generated_at,
                "entry_count": len(result.entries),
                "stale": result.stale,
                "warning": result.warning,
                "catalog_source": result.catalog.source if result.catalog else None,
            },
        )
        return result

    async def add_manual_entry(self, payload: ManualEntryCreate) -> MarketEntry:
        """Add an entry by hand; one id names one add-on (owner decision
        2026-12-23). Raises :class:`~palaia_hub.market.manual.ListedIdError`
        for an id palaia's catalog or the configured index uses, and
        :class:`~palaia_hub.market.manual.ManualEntryError` for one an entry
        added by hand has."""
        curated = await self.curated_client.fetch()
        listed = next((e for e in curated.entries if e.id == payload.id), None)
        if listed is not None:
            raise ListedIdError(payload.id, listed_by=listed.provenance)
        return self.manual_store.add(payload)

    def remove_manual_entry(self, entry_id: str, *, revision: str | None) -> bool:
        """Remove an entry added by hand, also one that is not offered any
        more; an add-on installed from it stays. ``False`` when there is none;
        raises :class:`~palaia_hub.market.manual.ManualEntryChanged` when it is
        not the one ``revision`` names."""
        return self.manual_store.remove(entry_id, revision=revision)


__all__ = [
    "HiddenEntry",
    "MarketSearchResult",
    "MarketService",
    "PublishHook",
    "unknown_entry_message",
]
