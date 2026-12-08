"""CLI smoke tests: ``palaia import v2|basic-memory``."""

from __future__ import annotations

import json
import zipfile
from pathlib import Path

import pytest

from palaia_hub.cli import main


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
