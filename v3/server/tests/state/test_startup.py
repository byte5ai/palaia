"""SPEC-707: ``palaia serve`` finishes interrupted changes before it reads config.yaml."""

from __future__ import annotations

from pathlib import Path

import pytest

from palaia_hub import cli
from palaia_hub.state import Transaction, faults
from palaia_hub.state.txn import JOURNAL_DIR


class _Stop(Exception):
    pass


def test_serve_undoes_an_interrupted_change_before_loading_the_config(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setenv("PALAIA_HOME", str(tmp_path))
    (tmp_path / "config.yaml").write_bytes(b"mode: locked\n")
    (tmp_path / "profile-generations.json").write_bytes(b"{}")

    # A change of both files ends right after config.yaml was renamed into place.
    injector = faults.Injector()
    with faults.installed(injector), Transaction(tmp_path, "probe") as tx:
        tx.write(tmp_path / "config.yaml", b"mode: cloud\n", what="config.yaml")
        tx.write(tmp_path / "profile-generations.json", b'{"a": 1}', what="generations")
    publish = next(
        i
        for i, s in enumerate(injector.steps)
        if s.name == "publish" and s.path == tmp_path / "config.yaml"
    )
    (tmp_path / "config.yaml").write_bytes(b"mode: locked\n")
    (tmp_path / "profile-generations.json").write_bytes(b"{}")
    with (
        faults.installed(faults.Injector(fail_at=publish + 1, mode="crash")),
        pytest.raises(faults.Crash),
        Transaction(tmp_path, "add a profile") as tx,
    ):
        tx.write(tmp_path / "config.yaml", b"mode: cloud\n", what="config.yaml")
        tx.write(tmp_path / "profile-generations.json", b'{"a": 1}', what="generations")
    assert (tmp_path / "config.yaml").read_bytes() == b"mode: cloud\n"

    seen: list[bytes] = []

    def load_config() -> object:
        seen.append((tmp_path / "config.yaml").read_bytes())
        raise _Stop

    monkeypatch.setattr(cli, "load_config", load_config)
    with pytest.raises(_Stop):
        cli.serve()
    assert seen == [b"mode: locked\n"]
    assert (tmp_path / "profile-generations.json").read_bytes() == b"{}"
    assert not list((tmp_path / JOURNAL_DIR).iterdir())


def test_serve_stops_with_a_plain_message_on_a_damaged_journal(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    monkeypatch.setenv("PALAIA_HOME", str(tmp_path))
    (tmp_path / JOURNAL_DIR).mkdir(parents=True)
    (tmp_path / JOURNAL_DIR / "abc.json").write_bytes(b"{")
    with pytest.raises(SystemExit) as stopped:
        cli.serve()
    assert stopped.value.code == 1
    assert "change journal" in capsys.readouterr().err
