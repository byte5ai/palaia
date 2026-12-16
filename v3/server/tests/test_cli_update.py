"""SPEC-501 acceptance: "compose helper prints correct commands for the
shipped compose file" — ``palaia update``, driven through the real CLI
parser."""

from __future__ import annotations

from pathlib import Path

import pytest

from palaia_hub import cli
from palaia_hub.cli import main
from palaia_hub.update import COMPOSE_UPDATE_POWERSHELL, compose_update_powershell


def test_update_with_no_channel_just_prints_the_two_commands(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    compose = tmp_path / "docker-compose.yml"
    compose.write_text("image: ghcr.io/byte5ai/palaia:stable\n", encoding="utf-8")

    main(["update", "--file", str(compose)])

    out = capsys.readouterr().out
    assert "docker compose pull" in out
    assert "docker compose up -d" in out
    # No channel requested — the file is untouched.
    assert compose.read_text(encoding="utf-8") == "image: ghcr.io/byte5ai/palaia:stable\n"


def test_update_with_a_channel_rewrites_the_file_and_prints_the_commands(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    compose = tmp_path / "docker-compose.yml"
    compose.write_text("image: ghcr.io/byte5ai/palaia:stable\n", encoding="utf-8")

    main(["update", "--channel", "beta", "--file", str(compose)])

    out = capsys.readouterr().out
    assert "beta" in out
    assert "docker compose pull" in out
    assert "docker compose up -d" in out
    assert compose.read_text(encoding="utf-8") == "image: ghcr.io/byte5ai/palaia:beta\n"


def test_update_against_the_shipped_compose_file_prints_correct_commands(
    capsys: pytest.CaptureFixture[str],
) -> None:
    shipped = Path(__file__).resolve().parents[2] / "deploy" / "docker-compose.yml"

    main(["update", "--file", str(shipped)])

    out = capsys.readouterr().out
    lines = [line.strip() for line in out.splitlines() if line.strip()]
    # The same one line the dashboard shows a compose install (#822), and
    # plain words around it.
    assert "docker compose pull && docker compose up -d" in lines
    assert "recreate" not in out.lower()
    assert "pull the" not in out.lower()
    assert "container" not in out.lower()
    # Read-only run (no --channel) must not have touched the real file.
    assert "image: ghcr.io/byte5ai/palaia:stable" in shipped.read_text(encoding="utf-8")


def test_update_refuses_a_missing_compose_file(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    missing = tmp_path / "nope.yml"
    with pytest.raises(SystemExit) as exc_info:
        main(["update", "--file", str(missing)])
    assert exc_info.value.code == 1
    assert "no compose file" in capsys.readouterr().err


def test_update_says_so_when_the_file_pins_no_hub_image(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    """Issue #371: this used to print "already on the 'beta' channel" and
    leave the file exactly as it was."""
    compose = tmp_path / "docker-compose.yml"
    compose.write_text("image: mirror.example.com/byte5ai/palaia:stable\n", encoding="utf-8")

    with pytest.raises(SystemExit) as exc_info:
        main(["update", "--channel", "beta", "--file", str(compose)])

    assert exc_info.value.code == 1
    captured = capsys.readouterr()
    assert "already" not in captured.out
    assert "nothing was changed" in captured.err
    assert "Fix:" in captured.err
    assert (
        compose.read_text(encoding="utf-8") == "image: mirror.example.com/byte5ai/palaia:stable\n"
    )


def test_update_rewrites_a_quoted_image_line(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    compose = tmp_path / "docker-compose.yml"
    compose.write_text('    image: "ghcr.io/byte5ai/palaia:stable"\n', encoding="utf-8")

    main(["update", "--channel", "beta", "--file", str(compose)])

    assert "Set the image channel to 'beta'" in capsys.readouterr().out
    assert compose.read_text(encoding="utf-8") == '    image: "ghcr.io/byte5ai/palaia:beta"\n'


@pytest.mark.parametrize(
    "line",
    [
        "image: ghcr.io/byte5ai/palaia:${PALAIA_TAG:-stable}",
        "image: ghcr.io/byte5ai/palaia:stable@sha256:" + "a" * 64,
        "image: ghcr.io/byte5ai/palaia@sha256:" + "a" * 64,
    ],
    ids=["variable", "tag-and-digest", "digest"],
)
def test_update_refuses_a_file_where_a_variable_or_digest_picks_the_image(
    tmp_path: Path, capsys: pytest.CaptureFixture[str], line: str
) -> None:
    """#1049: the file was reported changed while compose kept the old image."""
    compose = tmp_path / "docker-compose.yml"
    text = (
        f"services:\n  palaia:\n    {line}\n  addons:\n    image: ghcr.io/byte5ai/palaia:stable\n"
    )
    compose.write_text(text, encoding="utf-8")

    with pytest.raises(SystemExit) as exit_info:
        main(["update", "--channel", "beta", "--file", str(compose)])

    assert exit_info.value.code == 1
    assert "a variable or a digest" in capsys.readouterr().err
    assert compose.read_text(encoding="utf-8") == text


def test_update_with_a_channel_prints_the_line_that_checks_the_image_first(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    compose = tmp_path / "docker-compose.yml"
    compose.write_text("image: ghcr.io/byte5ai/palaia:stable\n", encoding="utf-8")

    main(["update", "--channel", "beta", "--file", str(compose)])

    out = capsys.readouterr().out
    assert "docker compose config --images" in out
    assert out.index("config --images") < out.index("docker compose pull")


@pytest.mark.parametrize("channel", [None, "beta"])
def test_update_on_windows_prints_a_line_powershell_runs(
    tmp_path: Path,
    capsys: pytest.CaptureFixture[str],
    monkeypatch: pytest.MonkeyPatch,
    channel: str | None,
) -> None:
    """Windows has no awk, and Windows PowerShell 5.1 no ``&&``."""
    monkeypatch.setattr(cli, "_on_windows", lambda: True)
    compose = tmp_path / "docker-compose.yml"
    compose.write_text("image: ghcr.io/byte5ai/palaia:stable\n", encoding="utf-8")

    main(["update", "--file", str(compose), *(["--channel", channel] if channel else [])])

    out = capsys.readouterr().out
    expected = compose_update_powershell(channel) if channel else COMPOSE_UPDATE_POWERSHELL
    assert f"  {expected}\n" in out
    assert "&&" not in out
    assert "awk" not in out
