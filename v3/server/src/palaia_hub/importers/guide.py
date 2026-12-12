"""The migration guide for agents (issue #744): how any connected AI brings
a user's existing memory into palaia.

**A general part and one page per source.** ``migration_guide.md`` next to
this module is the general part: what to ask, the routes, how to send files,
preview then apply, the rules, and the table of every source with its
status. A source with an export step, script or prompt of its own keeps it
in ``guide_sources/<source>.md``, named after its ``source`` name and
starting with a ``## `` heading; its table row says **its steps**. A new
source adds its row and, if it needs one, its file: nothing else.

**Who reads what.** The ``import_guide`` tool
(:mod:`palaia_hub.gateway.memory_tools`) answers with the general part, and
with ``source`` set, the general part plus that source's page; the
``migration_guide`` resource serves the whole text, general part and every
page (:func:`migration_guide`). The ``palaia-migrate`` skill
(``v3/clients/skills/palaia-migrate/SKILL.md``) carries the general part
verbatim, so it stays one page a client can load whole (issue #742 took the
whole text past the skill length ceiling); it sends the agent to
``import_guide`` for a source's steps. ``server/tests/importers/
test_migration_guide.py`` fails when the skill and the general part differ
(``PALAIA_UPDATE_GUIDE=1`` rewrites the skill).

**Kept in step with the importers by tests, not by care.** The guide's
source table names every registered source (:data:`.registry.SOURCE_MODULES`)
as ``supported``, and no other; a source moves from ``on demand`` to
``supported`` in the PR that registers it. Every page belongs to a supported
source whose row points to it, and every such row has its page. The chat-app
export prompts are the sources' own
(:attr:`.chat_memory.ChatMemorySource.export_prompt`), and every export
command matches ``docs/import-mappings.md``. The docs site's "Bring your
existing memory" page is held to the same source list.

Importing this module loads the import core's package, whose runner imports
the gateway's ``inbox`` module, so the gateway imports it inside the
functions that serve the guide, never at module level (the same reason as
``EngineVaultService.import_files``).
"""

from __future__ import annotations

from functools import cache
from importlib.resources import files

#: The general part's file, in this package.
GUIDE_FILE = "migration_guide.md"
#: The folder of per-source pages, in this package: ``<source>.md`` each.
SOURCE_PAGES_DIR = "guide_sources"


@cache
def general_guide() -> str:
    """The general part, as shipped in the package."""
    return files(__package__).joinpath(GUIDE_FILE).read_text(encoding="utf-8")


@cache
def source_pages() -> dict[str, str]:
    """Each source's own page by ``source`` name, in name order."""
    folder = files(__package__).joinpath(SOURCE_PAGES_DIR)
    pages = {
        entry.name.removesuffix(".md"): entry.read_text(encoding="utf-8")
        for entry in folder.iterdir()
        if entry.name.endswith(".md")
    }
    return dict(sorted(pages.items()))


def source_page(source: str) -> str | None:
    """One source's own page, or ``None`` when it has none."""
    return source_pages().get(source)


@cache
def migration_guide() -> str:
    """The whole guide: the general part, then every source's page."""
    pages = "\n".join(source_pages().values())
    return f"{general_guide().rstrip()}\n\n{pages}"


__all__ = [
    "GUIDE_FILE",
    "SOURCE_PAGES_DIR",
    "general_guide",
    "migration_guide",
    "source_page",
    "source_pages",
]
