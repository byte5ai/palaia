"""Auto-detection across every source's golden fixture (SPEC-111 import core).

Each export must be recognised by its own source alone, with every other
source scoring strictly lower: a tie would make ``import auto`` ask the
user, and a wrong winner would import the files with the wrong mapping.
An export its own source deliberately does not recognise (a chat app's
answer without palaia's header) must not be claimed by any other source
either, so ``import auto`` asks for the source instead of guessing.
A Notion export is Markdown, so the Markdown-reading sources are the
neighbours this guards against.
"""

from __future__ import annotations

import json
from pathlib import Path

import pytest

from palaia_hub.importers import items_from_directory, sources
from palaia_hub.importers.registry import detect_source

FIXTURES = Path(__file__).parent.parent / "fixtures"


def _fixtures() -> list[tuple[Path, str]]:
    found = []
    for fixture in sorted(FIXTURES.glob("import-*")):
        if not (fixture / "source").is_dir():
            continue
        settings_file = fixture / "fixture.json"
        settings = json.loads(settings_file.read_text()) if settings_file.exists() else {}
        found.append((fixture, settings.get("source", fixture.name.removeprefix("import-"))))
    return found


@pytest.mark.parametrize(("fixture", "expected"), _fixtures(), ids=lambda value: str(value))
def test_no_other_source_ties_or_outscores_the_exports_own_source(
    fixture: Path, expected: str
) -> None:
    items = items_from_directory(fixture / "source").items
    scores = {name: source.detect(items) for name, source in sources().items()}
    own = scores.pop(expected)
    if own:
        assert detect_source(items).name == expected
        assert all(score < own for score in scores.values()), scores
    else:
        assert all(score == 0 for score in scores.values()), scores
