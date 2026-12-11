"""The import core (SPEC-111): bring existing memory into a palaia vault.

One pipeline for every source and every transport:

1. a transport loads the input into :class:`~.items.SourceItem` s — a
   folder (:func:`~.items.items_from_directory`), a zip
   (:func:`~.items.items_from_zip`), an agent's MCP batch
   (:func:`~.items.items_from_batch`) or pasted text (:func:`~.items.make_item`);
2. :class:`~.service.ImportService` checks the caps, picks the source (by
   name, or auto-detected through :mod:`.registry`) and the target memory;
3. the source (:class:`~.registry.ImportSource`) maps each item to a
   :class:`~.models.MappedNote` — a note under ``imported/<source>/`` or an
   inbox capture — or a :class:`~.models.SkippedItem` with a reason, using
   the shared helpers in :mod:`.compose` and :mod:`.timestamps`;
4. :class:`~.runner.ImportRunner` writes them: one commit per batch of
   about 200, idempotent, dry-run identical except for the write;
5. a large import runs as a resumable job of the hub
   (:class:`~.jobs.ImportJobManager`, issue #782).

Sources: one module each, listed in :data:`.registry.SOURCE_MODULES`
(palaia v2 stores, basic-memory vaults, the MemPalace knowledge graph, Mem0,
the Markdown profiles of AI tools and note apps on the generic Markdown
importer :mod:`.markdown`, …); ``docs/import-mappings.md`` documents each
mapping.
Reading a user's own files has no license implications (ADR-002) — but no
code from any source project is imported or copied; readers are clean-room
re-implementations of the on-disk formats.
"""

from __future__ import annotations

from .items import (
    BATCH_LIMITS,
    CLI_LIMITS,
    JOB_LIMITS,
    UPLOAD_LIMITS,
    ImportLimitError,
    ImportLimits,
    LoadResult,
    SourceItem,
    item_from_text,
    items_from_batch,
    items_from_directory,
    items_from_file,
    items_from_zip,
    make_item,
)
from .models import (
    Destination,
    ImportedItem,
    ImportOptions,
    ImportOutcome,
    ImportReport,
    MappedNote,
    SkippedItem,
)
from .registry import (
    AUTO,
    AmbiguousSourceError,
    ImportSource,
    LoaderFilter,
    NoSourceDetectedError,
    UnknownSourceError,
    detect_source,
    get_source,
    sources,
)
from .runner import ImportContractError, ImportRunner, ProgressHook
from .service import IMPORT_INPUT_ERRORS, ImportService, ReadOnlyVaultError, UnknownVaultError

__all__ = [
    "AUTO",
    "IMPORT_INPUT_ERRORS",
    "BATCH_LIMITS",
    "CLI_LIMITS",
    "JOB_LIMITS",
    "UPLOAD_LIMITS",
    "AmbiguousSourceError",
    "Destination",
    "ImportContractError",
    "ImportLimitError",
    "ImportLimits",
    "ImportOptions",
    "ImportOutcome",
    "ImportReport",
    "ImportRunner",
    "ImportService",
    "ImportSource",
    "ImportedItem",
    "LoadResult",
    "LoaderFilter",
    "MappedNote",
    "NoSourceDetectedError",
    "ProgressHook",
    "ReadOnlyVaultError",
    "SkippedItem",
    "SourceItem",
    "UnknownSourceError",
    "UnknownVaultError",
    "detect_source",
    "get_source",
    "item_from_text",
    "items_from_batch",
    "items_from_directory",
    "items_from_file",
    "items_from_zip",
    "make_item",
    "sources",
]
