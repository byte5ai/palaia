"""Auto-detection across every source's golden fixture (SPEC-111 import core).

Each export must be recognised by its own source alone, with every other
source scoring strictly lower: a tie would make ``import auto`` ask the
user, and a wrong winner would import the files with the wrong mapping.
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
def test_each_export_is_detected_as_its_own_source_without_a_tie(
    fixture: Path, expected: str
) -> None:
    items = items_from_directory(fixture / "source").items
    assert detect_source(items).name == expected
    scores = {name: source.detect(items) for name, source in sources().items()}
    winner = scores.pop(expected)
    assert all(score < winner for score in scores.values()), scores
