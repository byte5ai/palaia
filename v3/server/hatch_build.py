"""Build hook: the docs pages and client skills a built hub carries.

Issue #746 and #1074: the wheel packs the docs site's page sources as
``palaia_hub/help_docs`` and the client skills as
``palaia_hub/shipped_skills``. In the repository they live outside the
server folder (``../site/docs/src/content/docs``, ``../clients/skills``).
A source archive (sdist) cannot hold a path outside its own folder, so it
carries them inside the package: ``[tool.hatch.build.targets.sdist.force-
include]`` in ``pyproject.toml`` names both, and is the one list of them.

Issue #1091: the wheel named only the repository's folders, so a wheel
built from the source archive failed. For each entry this hook takes the
copy inside the package where there is one (a source archive), else the
repository's folder.
"""

from __future__ import annotations

from pathlib import Path
from typing import Any

from hatchling.builders.hooks.plugin.interface import BuildHookInterface

#: Where the sdist puts the package, which is where the wheel's paths start.
_SOURCES = "src/"


class ShippedFilesHook(BuildHookInterface):  # type: ignore[type-arg]
    PLUGIN_NAME = "custom"

    def initialize(self, version: str, build_data: dict[str, Any]) -> None:
        root = Path(self.root)
        targets = self.metadata.config["tool"]["hatch"]["build"]["targets"]
        shipped: dict[str, str] = targets["sdist"]["force-include"]
        for source, packed in shipped.items():
            if (root / packed).is_dir():
                continue  # a source archive: the copy is part of the package
            folder = root / source
            if not folder.is_dir():
                raise FileNotFoundError(
                    f"neither {packed} (a source archive) nor {source} (the repository) exists"
                )
            build_data["force_include"][str(folder.resolve())] = packed.removeprefix(_SOURCES)
