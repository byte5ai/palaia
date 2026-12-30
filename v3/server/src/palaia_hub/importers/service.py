"""One import entry point for every transport (CLI, MCP, dashboard upload).

:class:`ImportService` takes what a transport loaded (a
:class:`~.items.LoadResult`), the source name or ``"auto"``, the target
memory and the user's options, and returns the :class:`~.models.ImportReport`
— as a preview (dry run) or an apply. Transports only load and render; the
source choice, the caps, the target memory and the write all happen here,
so every transport gives the same result for the same files.
"""

from __future__ import annotations

import asyncio
import dataclasses
from collections.abc import Awaitable, Callable
from pathlib import Path

from palaia_hub.vault.engine import VaultEngine

from ..i18n import define_messages
from .items import (
    BATCH_LIMITS,
    NESTED_ARCHIVE_REASON,
    UNSAFE_PATH_REASON,
    ImportLimitError,
    ImportLimits,
    LoadResult,
    check_limits,
    too_large,
)
from .models import ImportOptions, ImportReport, SkippedItem
from .registry import (
    AUTO,
    AmbiguousSourceError,
    ArchiveInsideError,
    ChatGptExportError,
    NoSourceDetectedError,
    UnknownSourceError,
    is_chatgpt_export,
    left_out,
    resolve_source,
)
from .runner import BATCH_SIZE, DiskGuard, ImportJournal, ImportRunner, ProgressHook

_T = define_messages(
    "importers.service",
    {
        "en": {
            "read_only": "a newer palaia has written to the memory “{memory}”, so this one "
            "can only read it. Fix: update palaia, or import into another memory.",
        },
        "de": {
            "read_only": "Ein neueres palaia hat in das Gedächtnis „{memory}“ geschrieben, "
            "deshalb kann dieses es nur lesen. Lösung: aktualisiere palaia oder importiere in "
            "ein anderes Gedächtnis.",
        },
        "es": {
            "read_only": "Un palaia más nuevo escribió en la memoria «{memory}», así que este "
            "solo puede leerla. Solución: actualiza palaia o importa en otra memoria.",
        },
        "fr": {
            "read_only": "Un palaia plus récent a écrit dans la mémoire « {memory} », celui-ci "
            "ne peut donc que la lire. Solution : mets palaia à jour ou importe dans une autre "
            "mémoire.",
        },
        "it": {
            "read_only": "Un palaia più recente ha scritto nella memoria «{memory}», quindi "
            "questo può solo leggerla. Soluzione: aggiorna palaia o importa in un'altra memoria.",
        },
    },
)

#: Opens the engine of a memory by name; raises :class:`UnknownVaultError`
#: (or any ``LookupError``) for a name the hub does not serve.
EngineFor = Callable[[str], Awaitable[VaultEngine]]


class UnknownVaultError(LookupError):
    """The target memory of an import does not exist."""


class ReadOnlyVaultError(ValueError):
    """The target memory cannot be written: its folder declares a vault format
    newer than this hub writes (format spec §1.1). ``text`` is what the
    dashboard shows."""

    def __init__(self, vault: str) -> None:
        self.text = _T.later("read_only", memory=vault)
        super().__init__(
            f"memory {vault!r} is read-only: its folder declares a newer vault format "
            f"than this hub writes. Fix: update palaia, or import into another memory."
        )


#: Every error :meth:`ImportService.run` raises for the caller's input (a cap,
#: the source choice), always before anything is written. Each message says
#: what to do; a transport shows it as it is, without a traceback.
IMPORT_INPUT_ERRORS: tuple[type[Exception], ...] = (
    ImportLimitError,
    UnknownSourceError,
    NoSourceDetectedError,
    AmbiguousSourceError,
    ReadOnlyVaultError,
)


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
        progress: ProgressHook | None = None,
        batch_size: int = BATCH_SIZE,
        workdir: Path | None = None,
        journal: ImportJournal | None = None,
        disk_guard: DiskGuard | None = None,
    ) -> ImportReport:
        """Check caps, pick the source, map and run; ``progress`` hears
        ``(done, total)`` after each batch of ``batch_size`` notes (one
        commit each). With ``workdir`` the mapped notes are kept on disk
        there, not in memory, and ``disk_guard`` is asked before each
        further piece of them is written; ``journal`` makes the run
        resumable (:class:`~.runner.ImportJournal`, issue #782).

        Raises :class:`~.items.ImportLimitError` over a cap,
        :class:`~.registry.UnknownSourceError` /
        :class:`~.registry.NoSourceDetectedError` /
        :class:`~.registry.AmbiguousSourceError` for the source choice, and
        whatever ``engine_for`` raises for an unknown memory, and
        :class:`ReadOnlyVaultError` for a memory this hub cannot write (the
        preview too, so it never promises what the apply cannot do) — all
        before anything is written.
        """
        check_limits(load, self.limits)
        named = [item.path for item in load.items] + [skip.source_path for skip in load.skipped]
        if source in (AUTO, "chatgpt") and is_chatgpt_export(named):
            raise ChatGptExportError
        # Detection reads the files (frontmatter, headings): CPU work that
        # stays off the event loop, like the mapping in the runner (#777).
        try:
            chosen, detected = await asyncio.to_thread(resolve_source, source, load.items)
        except NoSourceDetectedError:
            if any(skip.reason == NESTED_ARCHIVE_REASON for skip in load.skipped):
                raise ArchiveInsideError from None
            raise
        items = [item for item in load.items if chosen.wants(item.path)]
        streams: frozenset[str] = getattr(chosen, "streams", frozenset())
        unstreamed = [item for item in items if item.streamed and item.suffix not in streams]
        items = [item for item in items if not item.streamed or item.suffix in streams]
        # Every file the source does not read is reported as not imported.
        dropped = [item.path for item in load.items if not chosen.wants(item.path)]
        loader_skips = [
            SkippedItem(item.path, too_large(item.size, self.limits)) for item in unstreamed
        ]
        for skip in load.skipped:
            # An unsafe path is always reported: it names no file of any source.
            if skip.reason == UNSAFE_PATH_REASON or chosen.wants(skip.source_path):
                loader_skips.append(skip)
            else:
                dropped.append(skip.source_path)
        engine = await self._engine_for(vault)
        if not engine.writable:
            raise ReadOnlyVaultError(vault)
        # A source may parse everything as soon as map() is called (Notion
        # does), so the call itself runs in the worker thread too (#777);
        # the runner consumes what it yields in a worker thread as well, one
        # item at a time (an ENEX file is streamed, #760).
        unread = {skip.source_path: skip.reason for skip in loader_skips}
        options = dataclasses.replace(options or ImportOptions(), unread=unread)
        mapped = await asyncio.to_thread(chosen.map, items, options)
        report = await ImportRunner(engine).run(
            chosen.name,
            origin or chosen.label,
            mapped,
            dry_run=dry_run,
            vault=vault,
            progress=progress,
            batch_size=batch_size,
            workdir=workdir,
            journal=journal,
            disk_guard=disk_guard,
        )
        report.skipped[:0] = [*loader_skips, *left_out(dropped, chosen)]
        report.detected = detected
        return report


__all__ = [
    "IMPORT_INPUT_ERRORS",
    "EngineFor",
    "ImportService",
    "ReadOnlyVaultError",
    "UnknownVaultError",
]
