"""One import entry point for every transport (CLI, MCP, dashboard upload).

:class:`ImportService` takes what a transport loaded (a
:class:`~.items.LoadResult`), the source name or ``"auto"``, the target
memory and the user's options, and returns the :class:`~.models.ImportReport`
— as a preview (dry run) or an apply. Transports only load and render; the
source choice, the caps, the target memory and the write all happen here,
so every transport gives the same result for the same files.
"""

from __future__ import annotations

from collections.abc import Awaitable, Callable

from palaia_hub.vault.engine import VaultEngine

from .items import BATCH_LIMITS, UNSAFE_PATH_REASON, ImportLimits, LoadResult, check_limits
from .models import ImportOptions, ImportReport
from .registry import resolve_source
from .runner import ImportRunner

#: Opens the engine of a memory by name; raises :class:`UnknownVaultError`
#: (or any ``LookupError``) for a name the hub does not serve.
EngineFor = Callable[[str], Awaitable[VaultEngine]]


class UnknownVaultError(LookupError):
    """The target memory of an import does not exist."""


class ImportService:
    """Preview or apply one import into one memory."""

    def __init__(self, engine_for: EngineFor, *, limits: ImportLimits = BATCH_LIMITS) -> None:
        self._engine_for = engine_for
        self.limits = limits

    async def preview(
        self,
        load: LoadResult,
        *,
        source: str,
        vault: str,
        options: ImportOptions | None = None,
        origin: str = "",
    ) -> ImportReport:
        """What an apply would do — every check, no write."""
        return await self.run(
            load, source=source, vault=vault, options=options, origin=origin, dry_run=True
        )

    async def apply(
        self,
        load: LoadResult,
        *,
        source: str,
        vault: str,
        options: ImportOptions | None = None,
        origin: str = "",
    ) -> ImportReport:
        """Write every mappable item: one commit each, already-imported ones skipped."""
        return await self.run(
            load, source=source, vault=vault, options=options, origin=origin, dry_run=False
        )

    async def run(
        self,
        load: LoadResult,
        *,
        source: str,
        vault: str,
        options: ImportOptions | None,
        origin: str,
        dry_run: bool,
    ) -> ImportReport:
        """Check caps, pick the source, map and run.

        Raises :class:`~.items.ImportLimitError` over a cap,
        :class:`~.registry.UnknownSourceError` /
        :class:`~.registry.NoSourceDetectedError` /
        :class:`~.registry.AmbiguousSourceError` for the source choice, and
        whatever ``engine_for`` raises for an unknown memory — all before
        anything is written.
        """
        check_limits(load, self.limits)
        chosen, detected = resolve_source(source, load.items)
        items = [item for item in load.items if chosen.wants(item.path)]
        # An unsafe path is always reported: it names no file of any source.
        loader_skips = [
            skip
            for skip in load.skipped
            if skip.reason == UNSAFE_PATH_REASON or chosen.wants(skip.source_path)
        ]
        engine = await self._engine_for(vault)
        report = await ImportRunner(engine).run(
            chosen.name,
            origin or chosen.label,
            chosen.map(items, options or ImportOptions()),
            dry_run=dry_run,
            vault=vault,
        )
        report.skipped[:0] = loader_skips
        report.detected = detected
        return report


__all__ = ["EngineFor", "ImportService", "UnknownVaultError"]
