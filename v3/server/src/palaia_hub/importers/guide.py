"""The migration guide for agents (issue #744): how any connected AI brings
a user's existing memory into palaia.

**One text, every reader.** ``migration_guide.md`` next to this module is
the only copy. The hub serves it to connected agents as each memory's
``migration_guide`` resource and ``import_guide`` tool
(:mod:`palaia_hub.gateway.memory_tools`); the ``palaia-migrate`` skill
(``v3/clients/skills/palaia-migrate/SKILL.md``) carries the same text for
clients that load skills, and ``server/tests/importers/test_migration_guide.py``
fails when the two differ (``PALAIA_UPDATE_GUIDE=1`` rewrites the skill).

**Kept in step with the importers by tests, not by care.** The guide's
source table names every registered source (:data:`.registry.SOURCE_MODULES`)
as ``supported``, and no other; a source moves from ``planned`` to
``supported`` in the PR that registers it. The chat-app export prompts are
the sources' own (:attr:`.chat_memory.ChatMemorySource.export_prompt`), and
every export command matches ``docs/import-mappings.md``. The docs site's
"Bring your existing memory" page is held to the same source list.

Importing this module loads the import core's package, whose runner imports
the gateway's ``inbox`` module, so the gateway imports it inside the
functions that serve the guide, never at module level (the same reason as
``EngineVaultService.import_files``).
"""

from __future__ import annotations

from functools import cache
from importlib.resources import files

#: The guide's file, in this package.
GUIDE_FILE = "migration_guide.md"


@cache
def migration_guide() -> str:
    """The guide's Markdown text, as shipped in the package."""
    return files(__package__).joinpath(GUIDE_FILE).read_text(encoding="utf-8")


__all__ = ["GUIDE_FILE", "migration_guide"]
