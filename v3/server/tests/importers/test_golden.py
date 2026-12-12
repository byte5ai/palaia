"""Golden fixtures: every import source round-trips byte-stable (SPEC-111).

Convention (one folder per fixture, ``server/tests/fixtures/import-<name>/``):

- ``source/`` — the export exactly as the tool writes it (built from the
  tool's documented format or produced by the tool itself, never invented);
- ``expected/vault/`` — every file the import writes into the vault,
  byte for byte (the manifest ``meta/vault.md`` excluded);
- ``expected/report.json`` — the apply report (commit shas reduced to
  ``true``/``false``);
- optional ``fixture.json`` — ``{"source": <registry name>, "exported_at":
  …, "destination": …, "extra": {…}}``; without it the source is ``<name>``.

The clock is frozen and every item's mtime pinned, so the expected output
does not depend on when the test runs or when the fixture was checked out.

Regenerating after an intended mapping change::

    PALAIA_UPDATE_GOLDEN=1 uv run pytest server/tests/importers/test_golden.py

then review the diff of ``expected/`` like any other change — the expected
output is reviewed content, not something the test trusts on its own.
"""

from __future__ import annotations

import dataclasses
import json
import os
import shutil
from pathlib import Path
from typing import Any

import pytest

from palaia_hub.importers import (
    CLI_LIMITS,
    ImportOptions,
    ImportService,
    LoadResult,
    get_source,
    items_from_directory,
)
from palaia_hub.importers.timestamps import normalize_time
from palaia_hub.vault import frontmatter as fm
from palaia_hub.vault.engine import VaultEngine

pytestmark = pytest.mark.anyio

FIXTURES = Path(__file__).parent.parent / "fixtures"
FROZEN_NOW = "2026-12-08T00:00:00Z"
#: Every item's mtime in a golden run (checkout times vary between machines).
PINNED_MTIME = "2026-01-01T00:00:00Z"
UPDATE = os.environ.get("PALAIA_UPDATE_GOLDEN") == "1"


def _fixtures() -> list[Path]:
    return sorted(path for path in FIXTURES.glob("import-*") if (path / "source").is_dir())


def _settings(fixture: Path) -> dict[str, Any]:
    settings_file = fixture / "fixture.json"
    settings: dict[str, Any] = (
        json.loads(settings_file.read_text(encoding="utf-8")) if settings_file.exists() else {}
    )
    settings.setdefault("source", fixture.name.removeprefix("import-"))
    return settings


def _pinned(load: LoadResult) -> LoadResult:
    from datetime import datetime

    moment = datetime.fromisoformat(PINNED_MTIME)
    return LoadResult(
        items=[dataclasses.replace(item, mtime=moment) for item in load.items],
        skipped=list(load.skipped),
    )


def _vault_files(root: Path) -> dict[str, bytes]:
    files: dict[str, bytes] = {}
    for path in sorted(root.rglob("*")):
        relative = path.relative_to(root)
        if not path.is_file() or relative.parts[0] in (".git", ".palaia", "meta"):
            continue
        if relative.as_posix() == ".gitignore":
            continue
        files[relative.as_posix()] = path.read_bytes()
    return files


def _expected_files(expected: Path) -> dict[str, bytes]:
    vault = expected / "vault"
    return {
        path.relative_to(vault).as_posix(): path.read_bytes()
        for path in sorted(vault.rglob("*"))
        if path.is_file()
    }


def _report_json(report: Any) -> str:
    payload = report.to_json()
    for item in payload["items"]:
        item["commit"] = item["commit"] is not None
    return json.dumps(payload, indent=2, ensure_ascii=False) + "\n"


async def _run(
    fixture: Path, tmp_path: Path, *, lazy: bool = False
) -> tuple[dict[str, bytes], str, Any, Any]:
    settings = _settings(fixture)
    source = get_source(settings["source"])
    load = _pinned(items_from_directory(fixture / "source", wants=source.wants, lazy=lazy))
    engine = VaultEngine(tmp_path / "vault", "golden")
    await engine.open()

    async def engine_for(_name: str) -> VaultEngine:
        return engine

    exported, _ = normalize_time(settings.get("exported_at"))
    options = ImportOptions(
        exported_at=exported,
        destination=settings.get("destination"),
        extra=settings.get("extra", {}),
    )
    service = ImportService(engine_for, limits=CLI_LIMITS)
    report = await service.apply(
        load, source=source.name, vault="golden", options=options, origin="fixture"
    )
    rerun = await service.apply(
        load, source=source.name, vault="golden", options=options, origin="fixture"
    )
    return _vault_files(tmp_path / "vault"), _report_json(report), report, rerun


@pytest.mark.parametrize("lazy", [False, True], ids=["in-memory", "on-disk"])
@pytest.mark.parametrize("fixture", _fixtures(), ids=lambda path: path.name)
async def test_golden_fixture_round_trips_byte_stable(
    fixture: Path, lazy: bool, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """Each fixture imports to the same bytes whether its files are held in
    memory (the CLI) or read from disk only when needed (an import job)."""
    monkeypatch.setattr(fm, "utc_now_iso", lambda: FROZEN_NOW)
    files, report_text, report, rerun = await _run(fixture, tmp_path, lazy=lazy)
    expected = fixture / "expected"

    if UPDATE and not lazy:
        if expected.exists():
            shutil.rmtree(expected)
        for relative, data in files.items():
            target = expected / "vault" / relative
            target.parent.mkdir(parents=True, exist_ok=True)
            target.write_bytes(data)
        (expected / "report.json").write_text(report_text, encoding="utf-8")

    assert expected.is_dir(), f"{fixture.name} has no expected/ output; see this module's doc"
    assert _expected_files(expected) == files
    assert (expected / "report.json").read_text(encoding="utf-8") == report_text
    # Idempotence: the identical second run writes nothing.
    assert rerun.created_count == 0
    assert rerun.already_imported_count == report.created_count


def test_every_registered_source_has_a_golden_fixture() -> None:
    from palaia_hub.importers import sources

    covered = {_settings(fixture)["source"] for fixture in _fixtures()}
    missing = sorted(set(sources()) - covered)
    assert not missing, f"import sources without a golden fixture: {missing}"
