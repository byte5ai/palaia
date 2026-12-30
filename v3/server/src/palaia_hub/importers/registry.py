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
registry never picks silently. Nor does it let a source that reads only
some files of a folder (an AI tool's memory files, an ``.enex``) win over a
note app that recognised the folder as its vault (``note_vault = True`` on
the source: Obsidian, Logseq, …) while leaving that vault's notes out: that
is an :class:`AmbiguousSourceError` too.

**Files a source does not read** (``wants`` is ``False``) are not imported
and are listed in the report (:func:`left_out`): each file on its own line,
the files of a hidden folder (``.obsidian/``, ``.trash/``) as one line.
"""

from __future__ import annotations

import importlib
import re
from collections.abc import Iterable, Sequence
from functools import cache
from typing import Protocol, runtime_checkable

from ..i18n import define_messages
from .items import LoadResult, SourceItem, is_ignored, path_sort_key
from .markdown import is_markdown
from .models import ImportOptions, MappedNote, SkippedItem

_T = define_messages(
    "importers.registry",
    {
        "en": {
            "no_source": "palaia could not tell which tool this file comes from. Choose the "
            "tool and try again.",
            "zip_inside": "This file holds another zip next to other files, and palaia does "
            "not open that one. Unpack this file, then import each zip in it on its own.",
            "chatgpt_export": "This is ChatGPT's own export, which palaia cannot read. Ask "
            "ChatGPT instead: start a new import, choose ChatGPT, copy the question there, and "
            "bring its answer to palaia.",
            "ambiguous": "This file could come from more than one tool. Choose the right one "
            "and try again.",
        },
        "de": {
            "no_source": "palaia konnte nicht erkennen, aus welchem Tool diese Datei stammt. "
            "Wähl das Tool aus und versuch es noch einmal.",
            "zip_inside": "In dieser Datei steckt neben anderen Dateien eine weitere Zip-Datei, "
            "die palaia nicht öffnet. Entpack diese Datei und importiere dann jede Zip-Datei "
            "darin einzeln.",
            "chatgpt_export": "Das ist der eigene Export von ChatGPT, den palaia nicht lesen kann. "
            "Frag stattdessen ChatGPT: starte einen neuen Import, wähl ChatGPT, kopier dort die "
            "Frage und bring die Antwort zu palaia.",
            "ambiguous": "Diese Datei kann aus mehr als einem Tool stammen. Wähl das richtige "
            "aus und versuch es noch einmal.",
        },
        "es": {
            "no_source": "palaia no pudo reconocer de qué herramienta procede este archivo. "
            "Elige la herramienta e inténtalo de nuevo.",
            "zip_inside": "Este archivo contiene otro zip junto a otros archivos, y palaia no "
            "lo abre. Descomprime este archivo e importa después cada zip por separado.",
            "chatgpt_export": "Esta es la exportación propia de ChatGPT, que palaia no puede leer. "
            "Pregunta a ChatGPT: inicia una nueva importación, elige ChatGPT, copia allí la "
            "pregunta y trae la respuesta a palaia.",
            "ambiguous": "Este archivo puede proceder de más de una herramienta. Elige la "
            "correcta e inténtalo de nuevo.",
        },
        "fr": {
            "no_source": "palaia n'a pas pu reconnaître de quel outil vient ce fichier. "
            "Choisis l'outil et réessaie.",
            "zip_inside": "Ce fichier contient un autre zip à côté d'autres fichiers, et "
            "palaia ne l'ouvre pas. Décompresse ce fichier, puis importe chaque zip séparément.",
            "chatgpt_export": "C'est l'export propre à ChatGPT, que palaia ne peut pas lire. "
            "Demande plutôt à ChatGPT : démarre un nouvel import, choisis ChatGPT, copies-y la "
            "question et apporte la réponse à palaia.",
            "ambiguous": "Ce fichier peut venir de plusieurs outils. Choisis le bon et réessaie.",
        },
        "it": {
            "no_source": "palaia non è riuscito a riconoscere da quale strumento proviene "
            "questo file. Scegli lo strumento e riprova.",
            "zip_inside": "Questo file contiene un altro zip accanto ad altri file, e palaia "
            "non lo apre. Estrai questo file, poi importa ogni zip da solo.",
            "chatgpt_export": "Questa è l'esportazione propria di ChatGPT, che palaia non può "
            "leggere. Chiedi invece a ChatGPT: avvia una nuova importazione, scegli ChatGPT, "
            "copia lì la domanda e porta la risposta in palaia.",
            "ambiguous": "Questo file può provenire da più strumenti. Scegli quello giusto e "
            "riprova.",
        },
    },
)

#: The source modules, relative to this package, in listing order. One
#: line per source; each module defines ``SOURCE`` (an :class:`ImportSource`).
SOURCE_MODULES: tuple[str, ...] = (
    "v2_source",
    "basic_memory_source",
    "mempalace_source",
    "mem0_source",
    "zep_source",
    "graphiti_source",
    "supermemory_source",
    "honcho_source",
    "hindsight_source",
    "letta_af_source",
    "openclaw_lancedb_source",
    "openviking_source",
    "holographic_source",
    "openclaw_intents_source",
    "claude_ai_source",
    "chatgpt_source",
    "gemini_app_source",
    "evernote_source",
    "roam_source",
    "notion_source",
    "joplin_jex_source",
    "bear_source",
    "apple_notes_source",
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

#: Report line for a file the chosen source does not read.
LEFT_OUT_REASON = "the {label} import does not read this file; not imported"
#: Report line for the files of a hidden folder the chosen source does not read.
HIDDEN_FOLDER_REASON = (
    "{count} file{plural} in a hidden folder (app settings, trash or version control); not imported"
)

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

        ``False`` leaves the file out unread (a v2 store's ``palaia.db``, an
        Obsidian vault's ``.obsidian/``); the report lists it as not
        imported (:func:`left_out`). Everything this returns ``True`` for is
        either mapped or reported as skipped with a reason.

        A source may set ``note_vault = True``: a note app whose export is a
        whole folder of notes (a vault, a graph, a workspace). Auto-detection
        then asks rather than let a source that reads only some of the files
        win over it (see the module doc).

        A source that reads a file too large to hold in memory piece by
        piece names its suffixes in ``streams`` (a frozenset; see
        :data:`~.items.STREAM_SUFFIXES`). Without it such a file is reported
        as too large and never reaches the source.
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
    """Auto-detection found no source that recognises the items.

    ``str()`` names every source, for an AI app or the command line;
    :attr:`text` is what the dashboard shows, next to its list of tools.
    """

    text = _T.later("no_source")


class ArchiveInsideError(NoSourceDetectedError):
    """Auto-detection found no source, and a zip among the files was left
    unopened: what it holds may well be the export (issue #1386)."""

    text = _T.later("zip_inside")

    def __init__(self) -> None:
        super().__init__(
            "could not tell which tool these files come from, and a zip among them was "
            "not opened. Fix: unpack it, or import that zip on its own."
        )


class ChatGptExportError(NoSourceDetectedError):
    """The files are ChatGPT's own data export: it holds the chats, not the
    memory, so what works is named instead (issue #1342)."""

    text = _T.later("chatgpt_export")

    def __init__(self) -> None:
        super().__init__(
            "this is ChatGPT's own data export, which palaia cannot read. Fix: ask ChatGPT "
            "for its memory with the export prompt for source 'chatgpt', and import the answer."
        )


def is_chatgpt_export(paths: Iterable[str]) -> bool:
    """Whether these are the files of ChatGPT's data export: ``chat.html``
    beside ``conversations.json`` (a large one has ``conversations-000.json``…)."""
    chats: set[str] = set()
    pages: set[str] = set()
    for path in paths:
        folder, _, name = path.rpartition("/")
        if name == "chat.html":
            pages.add(folder)
        elif re.fullmatch(r"conversations(?:-\d+)?\.json", name):
            chats.add(folder)
    return not chats.isdisjoint(pages)


class AmbiguousSourceError(ValueError):
    """Auto-detection found several likely sources: ask the user.

    ``candidates[0]`` leads; with ``vault_notes_left_out`` the others are note
    apps whose vault the files are, and importing them as the leader would
    leave that vault's notes out. :attr:`text` is what the dashboard shows.
    """

    text = _T.later("ambiguous")

    def __init__(
        self, candidates: Sequence[ImportSource], *, vault_notes_left_out: bool = False
    ) -> None:
        self.candidates = tuple(candidates)
        names = ", ".join(f"{source.name} ({source.label})" for source in self.candidates)
        if vault_notes_left_out:
            what = (
                f"these files are a note app's vault that also holds files another tool "
                f"writes: {names}. Imported as {self.candidates[0].name}, only that "
                f"tool's files would come in and the vault's notes would be left out"
            )
        else:
            what = f"these files match several import sources equally well: {names}"
        super().__init__(
            f"{what}. Fix: ask the user which tool they come from and pass that source "
            f"name instead of {AUTO!r}."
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


def is_note_vault(source: ImportSource) -> bool:
    """Whether ``source`` is a note app that imports a whole folder of notes."""
    return getattr(source, "note_vault", False) is True


def detect_source(items: Sequence[SourceItem]) -> ImportSource:
    """The single source that recognises ``items`` best.

    Raises :class:`NoSourceDetectedError` when none does and
    :class:`AmbiguousSourceError` when the best score is shared, or when
    the best source would leave out notes of a note app's vault that the
    files also are (a ``MEMORY.md`` with typed memory files in an Obsidian
    vault, a ``GEMINI.md`` with saved memories in one).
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
    leader = leaders[0]
    if not is_note_vault(leader):
        vaults = [
            source
            for score, source in scored
            if score > 0 and is_note_vault(source) and _leaves_out_notes(leader, source, items)
        ]
        if vaults:
            raise AmbiguousSourceError([leader, *vaults], vault_notes_left_out=True)
    return leader


def _leaves_out_notes(
    source: ImportSource, vault: ImportSource, items: Sequence[SourceItem]
) -> bool:
    return any(
        is_markdown(item.path) and vault.wants(item.path) and not source.wants(item.path)
        for item in items
    )


def left_out(paths: Iterable[str], source: ImportSource) -> list[SkippedItem]:
    """The report lines for files ``source`` does not read, in path order:
    one per file, one per hidden folder (``.obsidian/``) for the files in it."""
    hidden: dict[str, int] = {}
    order: list[str] = []
    for path in sorted(paths, key=path_sort_key):
        parts = path.split("/")
        depth = next((i for i, part in enumerate(parts[:-1]) if part.startswith(".")), None)
        if depth is None:
            order.append(path)
            continue
        folder = "/".join(parts[: depth + 1]) + "/"
        if folder not in hidden:
            hidden[folder] = 0
            order.append(folder)
        hidden[folder] += 1
    reason = LEFT_OUT_REASON.format(label=source.label)
    return [
        SkippedItem(
            key,
            HIDDEN_FOLDER_REASON.format(count=hidden[key], plural="" if hidden[key] == 1 else "s")
            if key in hidden
            else reason,
        )
        for key in order
    ]


class LoaderFilter:
    """``source.wants`` as a loader's path filter, noting what it leaves out.

    A loader given this filter reads only the files ``source`` reads (a
    large ``~/.claude`` is not read whole for its memory files); the paths
    it rejected (version-control folders and OS clutter aside) are added to
    the load by :meth:`add_left_out`, so the report lists them like those of
    an ``auto`` import.
    """

    def __init__(self, source: ImportSource) -> None:
        self.source = source
        self.rejected: list[str] = []

    def __call__(self, path: str) -> bool:
        if self.source.wants(path):
            return True
        if not is_ignored(path):
            self.rejected.append(path)
        return False

    def add_left_out(self, load: LoadResult) -> LoadResult:
        reason = LEFT_OUT_REASON.format(label=self.source.label)
        load.skipped.extend(SkippedItem(path, reason) for path in self.rejected)
        return load


def resolve_source(name: str, items: Sequence[SourceItem]) -> tuple[ImportSource, bool]:
    """``(source, detected)`` for a name or :data:`AUTO`."""
    if name == AUTO:
        return detect_source(items), True
    return get_source(name), False


__all__ = [
    "AUTO",
    "HIDDEN_FOLDER_REASON",
    "LEFT_OUT_REASON",
    "SOURCE_MODULES",
    "AmbiguousSourceError",
    "ArchiveInsideError",
    "ChatGptExportError",
    "ImportSource",
    "LoaderFilter",
    "NoSourceDetectedError",
    "UnknownSourceError",
    "detect_source",
    "get_source",
    "is_chatgpt_export",
    "is_note_vault",
    "left_out",
    "resolve_source",
    "source_names",
    "sources",
]
