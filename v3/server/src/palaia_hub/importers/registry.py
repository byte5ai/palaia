"""The import sources the hub knows, and auto-detection between them.

**Registering a source** is one line: add its module name to
:data:`SOURCE_MODULES`. The module defines a module-level ``SOURCE``
object that satisfies :class:`ImportSource`. Everything else — the CLI
subcommand, the MCP tools, the dashboard's source list, auto-detection —
reads this registry, so nothing else needs touching.

**Detection**: each source scores a set of items with ``detect`` — ``0`` for
"not mine", higher for more specific evidence. Suggested levels: ``100`` for
a marker only that tool writes (``logseq/config.edn``, a v2 tier folder),
``50`` for strong but shareable evidence (frontmatter keys typical of the
tool), ``10`` for a generic fallback (any Markdown folder). The highest
score wins; two sources sharing the highest non-zero score is an
:class:`AmbiguousSourceError` naming both — the caller asks the user, the
registry never picks silently.
"""

from __future__ import annotations

import importlib
import re
from collections.abc import Iterable, Sequence
from functools import cache
from typing import Protocol, runtime_checkable

from .items import SourceItem
from .models import ImportOptions, MappedNote, SkippedItem

#: The source modules, relative to this package, in listing order. One
#: line per source; each module defines ``SOURCE`` (an :class:`ImportSource`).
SOURCE_MODULES: tuple[str, ...] = (
    "v2_source",
    "basic_memory_source",
    "mempalace_source",
    "mem0_source",
    "claude_ai_source",
    "chatgpt_source",
    "gemini_app_source",
    "evernote_source",
    "roam_source",
    "notion_source",
    # Markdown profiles (#740): AI tools that keep memory as files, then
    # note apps, then any Markdown folder (Notion is #743's notion_source).
    "claude_code_source",
    "codex_source",
    "gemini_cli_source",
    "cline_source",
    "cursor_source",
    "openclaw_source",
    "hermes_source",
    "letta_source",
    "mempalace_export_source",
    "obsidian_source",
    "logseq_source",
    "foam_source",
    "dendron_source",
    "joplin_source",
    "markdown_folder_source",
)

#: The name callers pass to let the hub detect the source.
AUTO = "auto"

_NAME_RE = re.compile(r"^[a-z0-9]+(?:-[a-z0-9]+)*$")


@runtime_checkable
class ImportSource(Protocol):
    """One kind of source the hub can import (a tool, an app, an export format).

    Sources are pure: they read the :class:`~.items.SourceItem` s they are
    given and return mapped items; they never touch the filesystem, the
    network or the vault (the runner writes, the transports load).
    """

    #: Slug (``[a-z0-9-]``); also the ``imported/<name>/`` folder and the
    #: name callers pass (CLI subcommand, MCP ``source`` argument).
    name: str
    #: Human name for reports and the dashboard ("Obsidian vault").
    label: str

    def wants(self, path: str) -> bool:
        """Whether ``path`` belongs to this source at all.

        ``False`` drops the file silently (a v2 store's ``palaia.db``, an
        Obsidian vault's ``.obsidian/``); everything this returns ``True``
        for is either mapped or reported as skipped with a reason.
        """
        ...

    def detect(self, items: Sequence[SourceItem]) -> int:
        """How sure this source is that ``items`` are its export (0 = not)."""
        ...

    def map(
        self, items: Sequence[SourceItem], options: ImportOptions
    ) -> Iterable[MappedNote | SkippedItem]:
        """Map every wanted item to a note/capture or a skip reason, in order."""
        ...


class UnknownSourceError(ValueError):
    """A source name the registry does not know."""


class NoSourceDetectedError(ValueError):
    """Auto-detection found no source that recognises the items."""


class AmbiguousSourceError(ValueError):
    """Auto-detection found several equally likely sources: ask the user."""

    def __init__(self, candidates: Sequence[ImportSource]) -> None:
        self.candidates = tuple(candidates)
        names = ", ".join(f"{source.name} ({source.label})" for source in self.candidates)
        super().__init__(
            f"these files match several import sources equally well: {names}. "
            f"Fix: ask the user which tool they come from and pass that source name "
            f"instead of {AUTO!r}."
        )


@cache
def sources() -> dict[str, ImportSource]:
    """Every registered source by name, in :data:`SOURCE_MODULES` order."""
    found: dict[str, ImportSource] = {}
    for module_name in SOURCE_MODULES:
        module = importlib.import_module(f"{__package__}.{module_name}")
        source = getattr(module, "SOURCE", None)
        if not isinstance(source, ImportSource):
            raise TypeError(f"import source module {module_name!r} defines no SOURCE")
        if not _NAME_RE.match(source.name) or source.name == AUTO:
            raise ValueError(f"import source name {source.name!r} is not a usable slug")
        if source.name in found:
            raise ValueError(f"two import sources are named {source.name!r}")
        found[source.name] = source
    return found


def source_names() -> list[str]:
    return list(sources())


def get_source(name: str) -> ImportSource:
    """The source called ``name``; :class:`UnknownSourceError` lists the known ones."""
    known = sources()
    if name not in known:
        raise UnknownSourceError(
            f"unknown import source {name!r}. Known sources: {', '.join(known)}; "
            f"or {AUTO!r} to detect it from the files."
        )
    return known[name]


def detect_source(items: Sequence[SourceItem]) -> ImportSource:
    """The single source that recognises ``items`` best.

    Raises :class:`NoSourceDetectedError` when none does and
    :class:`AmbiguousSourceError` when the best score is shared.
    """
    scored = [(source.detect(items), source) for source in sources().values()]
    best = max((score for score, _ in scored), default=0)
    if best <= 0:
        raise NoSourceDetectedError(
            "could not tell which tool these files come from. Fix: name the source "
            f"explicitly (one of {', '.join(sources())})."
        )
    leaders = [source for score, source in scored if score == best]
    if len(leaders) > 1:
        raise AmbiguousSourceError(leaders)
    return leaders[0]


def resolve_source(name: str, items: Sequence[SourceItem]) -> tuple[ImportSource, bool]:
    """``(source, detected)`` for a name or :data:`AUTO`."""
    if name == AUTO:
        return detect_source(items), True
    return get_source(name), False


__all__ = [
    "AUTO",
    "SOURCE_MODULES",
    "AmbiguousSourceError",
    "ImportSource",
    "NoSourceDetectedError",
    "UnknownSourceError",
    "detect_source",
    "get_source",
    "resolve_source",
    "source_names",
    "sources",
]
