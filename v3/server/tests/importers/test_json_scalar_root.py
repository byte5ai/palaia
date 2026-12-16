"""A JSON file whose root is a scalar never ends detection or a preview (#1049).

``null``, ``42``, ``true`` and a string are valid JSON. Format detection
walked the root's children unguarded and raised ``TypeError``, which only
``ValueError`` handlers stood between: one extra such file aborted the
preview of an otherwise usable export.
"""

from __future__ import annotations

import json
from pathlib import Path
from typing import Any

import pytest

from palaia_hub.importers import ImportService, LoadResult, SourceItem, items_from_directory
from palaia_hub.importers.items import parse_json
from palaia_hub.importers.registry import sources
from palaia_hub.vault.engine import VaultEngine

pytestmark = pytest.mark.anyio

FIXTURES = Path(__file__).parent.parent / "fixtures"
SCALARS = ("null", "42", "true", '"text"', "1.5")


@pytest.fixture
def anyio_backend() -> str:
    return "asyncio"


@pytest.mark.parametrize("text", SCALARS)
def test_a_scalar_root_is_returned_as_it_is(text: str) -> None:
    assert parse_json(text) == json.loads(text)


def _fixtures() -> list[Path]:
    return sorted(path for path in FIXTURES.glob("import-*") if (path / "source").is_dir())


def _source_name(fixture: Path) -> str:
    settings_file = fixture / "fixture.json"
    settings: dict[str, Any] = (
        json.loads(settings_file.read_text(encoding="utf-8")) if settings_file.exists() else {}
    )
    return str(settings.get("source", fixture.name.removeprefix("import-")))


@pytest.mark.parametrize("fixture", _fixtures(), ids=lambda path: path.name)
async def test_an_extra_scalar_json_file_never_ends_a_preview(
    tmp_path: Path, fixture: Path
) -> None:
    load = items_from_directory(fixture / "source")
    extra = [
        SourceItem(path=f"extra-{n}.json", content=text.encode(), mtime=None)
        for n, text in enumerate(SCALARS)
    ]
    load = LoadResult(items=[*load.items, *extra], skipped=list(load.skipped))
    for source in sources().values():
        source.detect(load.items)

    engine = VaultEngine(tmp_path / "vault", "work")
    await engine.open()

    async def engine_for(_name: str) -> VaultEngine:
        return engine

    report = await ImportService(engine_for).preview(
        load, source=_source_name(fixture), vault="work"
    )
    assert report.items
