"""CLI smoke tests: ``palaia import v2|basic-memory``."""

from __future__ import annotations

import json
import zipfile
from pathlib import Path
from typing import Any

import pytest

from palaia_hub import cli
from palaia_hub.cli import main
from palaia_hub.importers import ImportLimits, ImportReport, ImportService, LoadResult


def test_import_v2_dry_run_json(
    tmp_path: Path, v2_store_fixture: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    vault_root = tmp_path / "vault"
    main(
        [
            "import",
            "v2",
            str(v2_store_fixture),
            "--vault",
            str(vault_root),
            "--dry-run",
            "--json",
        ]
    )
    captured = capsys.readouterr()
    report = json.loads(captured.out)
    assert report["source"] == "v2"
    assert report["dry_run"] is True
    assert report["created"] == 4
    assert report["unmappable"] == 2
    assert not vault_root.exists() or not (vault_root / "imported").exists()


def test_import_basic_memory_apply_creates_vault(
    tmp_path: Path, bm_vault_fixture: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    vault_root = tmp_path / "vault"
    main(
        [
            "import",
            "basic-memory",
            str(bm_vault_fixture),
            "--vault",
            str(vault_root),
            "--vault-name",
            "personal",
        ]
    )
    captured = capsys.readouterr()
    assert "created: 3" in captured.out
    assert (vault_root / "imported" / "basic-memory").is_dir()


def test_import_auto_detects_the_source_from_a_zip(
    tmp_path: Path, bm_vault_fixture: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    archive = tmp_path / "export.zip"
    with zipfile.ZipFile(archive, "w") as handle:
        for path in sorted(bm_vault_fixture.rglob("*")):
            if path.is_file():
                handle.write(path, f"my-vault/{path.relative_to(bm_vault_fixture).as_posix()}")
    vault_root = tmp_path / "vault"

    main(["import", "auto", str(archive), "--vault", str(vault_root), "--json"])
    first = json.loads(capsys.readouterr().out)
    assert (first["source"], first["detected"], first["created"]) == ("basic-memory", True, 3)

    # The zip gives the same item paths as the folder: a re-run from the
    # folder itself finds everything already imported.
    main(["import", "basic-memory", str(bm_vault_fixture), "--vault", str(vault_root), "--json"])
    second = json.loads(capsys.readouterr().out)
    assert (second["created"], second["already_imported"]) == (0, 3)


def test_import_auto_without_a_match_is_a_one_line_error(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    source = tmp_path / "source"
    source.mkdir()
    (source / "data.json").write_text("{}", encoding="utf-8")
    with pytest.raises(SystemExit) as caught:
        main(["import", "auto", str(source), "--vault", str(tmp_path / "vault")])
    assert caught.value.code == 1
    err = capsys.readouterr().err
    assert err.startswith("palaia: import: could not tell which tool")
    assert "Traceback" not in err


EVERNOTE = Path(__file__).parent.parent / "fixtures" / "import-evernote" / "source" / "Work.enex"


def _created(capsys: pytest.CaptureFixture[str], source: str, path: Path, vault: Path) -> int:
    main(["import", source, str(path), "--vault", str(vault), "--dry-run", "--json"])
    created: int = json.loads(capsys.readouterr().out)["created"]
    return created


def test_an_enex_over_the_file_cap_imports_from_a_zip_as_on_its_own(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    """Issue #925: an ENEX file over the per-file cap is streamed on its own
    but was left out inside a zip given to the CLI."""
    size = EVERNOTE.stat().st_size
    monkeypatch.setattr(
        cli,
        "CLI_LIMITS",
        ImportLimits(
            max_items=100,
            max_item_bytes=size - 1,
            max_total_bytes=16 * 1024 * 1024,
            max_stream_bytes=16 * 1024 * 1024,
        ),
    )
    alone = _created(capsys, "evernote", EVERNOTE, tmp_path / "v1")
    archive = tmp_path / "export.zip"
    with zipfile.ZipFile(archive, "w", zipfile.ZIP_DEFLATED) as handle:
        handle.write(EVERNOTE, "Work.enex")
    assert alone > 0
    assert _created(capsys, "evernote", archive, tmp_path / "v2") == alone


@pytest.mark.parametrize("kind", ["folder", "zip"])
def test_the_cli_holds_no_files_content_in_memory(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
    capsys: pytest.CaptureFixture[str],
    bm_vault_fixture: Path,
    kind: str,
) -> None:
    """Issue #926: every file of a folder or zip was read into memory before
    the import began; now each stays on disk until the source reads it."""
    loads: list[LoadResult] = []

    class Recording(ImportService):
        async def run(self, load: LoadResult, **kwargs: Any) -> ImportReport:
            loads.append(load)
            return await super().run(load, **kwargs)

    monkeypatch.setattr(cli, "ImportService", Recording)
    path = bm_vault_fixture
    if kind == "zip":
        path = tmp_path / "export.zip"
        with zipfile.ZipFile(path, "w") as handle:
            for file in sorted(p for p in bm_vault_fixture.rglob("*") if p.is_file()):
                handle.write(file, f"export/{file.relative_to(bm_vault_fixture).as_posix()}")
    assert _created(capsys, "basic-memory", path, tmp_path / "vault") == 3
    (load,) = loads
    assert load.items
    assert all(item.content == b"" and item.file is not None for item in load.items)
