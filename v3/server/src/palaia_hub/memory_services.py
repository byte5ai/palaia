"""How this hub builds the search index and the service of one memory.

A memory opened at the start, one created in the running hub and one given
back by a failed close must behave the same: publish the same events, name
the same caller, ask before an import, and use the owner's threshold for
similar notes. Issue #1284: they were built in two places with different
arguments, so ``inbox.captured`` was never published by any of them, and a
memory created in the running hub (the first one of every setup) published
none of its index events until the next restart. Building both here is what
keeps the two from drifting apart again.
"""

from __future__ import annotations

from collections.abc import Callable
from dataclasses import dataclass
from typing import TYPE_CHECKING, Any

from .events.bus import EventBus, publish_from_hook
from .gateway.wiring import EngineVaultService
from .index import VaultIndex
from .nudges.models import DEFAULT_SIMILAR_NOTE_THRESHOLD
from .vault import Attribution, VaultEngine

if TYPE_CHECKING:
    from .consolidation.service import ConsolidationService
    from .events.schema import HubEventHook
    from .importers.jobs import ImportJobManager


def index_event_hook(event_bus: EventBus, vault_key: str) -> HubEventHook:
    """Build a :data:`HubEventHook` promoting one vault's index events onto the bus.

    Covers SPEC-201's whole index vocabulary (``index.reindexed``,
    ``index.embed_backlog_drained``, ``doctor.finding``) — the drained event
    is what updates the dashboard's index-status tile live (SPEC-210).
    """

    def _hook(event: str, data: dict[str, Any]) -> None:
        publish_from_hook(event_bus, event, {"vault": vault_key, **data}, origin="index")

    return _hook


def inbox_event_hook(event_bus: EventBus) -> HubEventHook:
    """Put ``inbox.captured`` on the bus (SPEC-201), for every memory alike:
    the event names its memory itself."""

    def _hook(event: str, data: dict[str, Any]) -> None:
        publish_from_hook(event_bus, event, data, origin="inbox")

    return _hook


@dataclass
class MemoryServices:
    """What every memory of this hub is built with."""

    event_bus: EventBus | None = None
    #: Who is calling (see :func:`palaia_hub.auth.attribution.client_attribution`).
    attribution: Callable[[], Attribution | None] | None = None
    #: ``None`` switches the similar-note check off (issue #187).
    similar_note_threshold: float | None = DEFAULT_SIMILAR_NOTE_THRESHOLD
    import_jobs: ImportJobManager | None = None
    #: SPEC-702; the hub sets it once it exists, before anything is served.
    consolidation: ConsolidationService | None = None

    def index(self, engine: VaultEngine) -> VaultIndex:
        """The memory's search index, not opened yet."""
        if self.event_bus is None:
            return VaultIndex(engine)
        return VaultIndex(engine, on_event=index_event_hook(self.event_bus, engine.name))

    def service(self, engine: VaultEngine, index: VaultIndex | None) -> EngineVaultService:
        """The memory's MCP service over its opened ``index``."""
        return EngineVaultService(
            engine,
            index,
            on_event=None if self.event_bus is None else inbox_event_hook(self.event_bus),
            similar_note_threshold=self.similar_note_threshold,
            attribution=self.attribution,
            import_jobs=self.import_jobs,
            consolidation=self.consolidation,
        )


__all__ = ["MemoryServices", "inbox_event_hook", "index_event_hook"]
