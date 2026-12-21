"""SPEC-501 acceptance: "compose helper prints correct commands for the
shipped compose file" — ``palaia update``, driven through the real CLI
parser."""

from __future__ import annotations

import os
import subprocess
import sys
from pathlib import Path

import pytest
from compose_fakes import run_powershell, run_sh

from palaia_hub import cli_update
from palaia_hub.cli import main
from palaia_hub.update import compose_pull_powershell, compose_update_powershell


def test_update_with_no_channel_just_prints_the_two_commands(
    tmp_path: Path, capsys: pytest.CaptureFixture[str], monkeypatch: pytest.MonkeyPatch
) -> None:
    compose = tmp_path / "docker-compose.yml"
    compose.write_text("image: ghcr.io/byte5ai/palaia:stable\n", encoding="utf-8")
    monkeypatch.chdir(tmp_path)

    main(["update"])

    out = capsys.readouterr().out
    assert "docker compose -f docker-compose.yml pull" in out
    assert "docker compose -f docker-compose.yml up -d" in out
    # No channel requested — the file is untouched.
    assert compose.read_text(encoding="utf-8") == "image: ghcr.io/byte5ai/palaia:stable\n"


def test_update_with_a_channel_rewrites_the_file_and_prints_the_commands(
    tmp_path: Path, capsys: pytest.CaptureFixture[str], monkeypatch: pytest.MonkeyPatch
) -> None:
    compose = tmp_path / "docker-compose.yml"
    compose.write_text("image: ghcr.io/byte5ai/palaia:stable\n", encoding="utf-8")
    monkeypatch.chdir(tmp_path)

    main(["update", "--channel", "beta"])

    out = capsys.readouterr().out
    assert "beta" in out
    assert "docker compose -f docker-compose.yml pull" in out
    assert "docker compose -f docker-compose.yml up -d" in out
    assert compose.read_text(encoding="utf-8") == "image: ghcr.io/byte5ai/palaia:beta\n"


def test_update_against_the_shipped_compose_file_prints_correct_commands(
    capsys: pytest.CaptureFixture[str], monkeypatch: pytest.MonkeyPatch
) -> None:
    shipped = Path(__file__).resolve().parents[2] / "deploy" / "docker-compose.yml"
    monkeypatch.chdir(shipped.parent)

    main(["update"])

    out = capsys.readouterr().out
    lines = [line.strip() for line in out.splitlines() if line.strip()]
    # The one line of the dashboard for a compose install (#822), naming the
    # file it read (#1180), and plain words around it.
    assert (
        "docker compose -f docker-compose.yml pull && docker compose -f docker-compose.yml up -d"
        in lines
    )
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
    tmp_path: Path, capsys: pytest.CaptureFixture[str], monkeypatch: pytest.MonkeyPatch
) -> None:
    compose = tmp_path / "docker-compose.yml"
    compose.write_text("image: ghcr.io/byte5ai/palaia:stable\n", encoding="utf-8")
    monkeypatch.chdir(tmp_path)

    main(["update", "--channel", "beta"])

    out = capsys.readouterr().out
    assert "docker compose -f docker-compose.yml config --images" in out
    assert out.index("config --images") < out.index("docker-compose.yml pull")


@pytest.mark.parametrize("channel", [None, "beta"])
def test_update_on_windows_prints_a_line_powershell_runs(
    tmp_path: Path,
    capsys: pytest.CaptureFixture[str],
    monkeypatch: pytest.MonkeyPatch,
    channel: str | None,
) -> None:
    """Windows has no awk, and Windows PowerShell 5.1 no ``&&``."""
    monkeypatch.setattr(cli_update, "on_windows", lambda: True)
    compose = tmp_path / "docker-compose.yml"
    compose.write_text("image: ghcr.io/byte5ai/palaia:stable\n", encoding="utf-8")

    main(["update", "--file", str(compose), *(["--channel", channel] if channel else [])])

    out = capsys.readouterr().out
    file = str(compose)
    expected = (
        compose_update_powershell(channel, file) if channel else compose_pull_powershell(file)
    )
    assert f"  {expected}\n" in out
    assert "&&" not in out
    assert "awk" not in out


def _printed_line(out: str) -> str:
    """The command ``palaia update`` prints: its last, indented line."""
    return out.rstrip("\n").splitlines()[-1].strip()


@pytest.mark.parametrize("channel", [None, "beta"])
def test_update_with_a_file_runs_every_compose_call_on_that_file(
    tmp_path: Path,
    capsys: pytest.CaptureFixture[str],
    monkeypatch: pytest.MonkeyPatch,
    channel: str | None,
) -> None:
    """#1091: the file was changed, but the printed line checked, downloaded
    and restarted the project in the current folder."""
    folder = tmp_path / "my stack"
    folder.mkdir()
    compose = folder / "palaia's compose.yml"
    compose.write_text("image: ghcr.io/byte5ai/palaia:stable\n", encoding="utf-8")
    elsewhere = tmp_path / "elsewhere"
    elsewhere.mkdir()
    monkeypatch.chdir(elsewhere)

    main(["update", "--file", str(compose), *(["--channel", channel] if channel else [])])

    calls, code = run_sh(_printed_line(capsys.readouterr().out), elsewhere)
    assert code == 0
    expected = ["config --images"] if channel else []
    assert calls == [f"compose -f {compose} {rest}" for rest in [*expected, "pull", "up -d"]]


@pytest.mark.parametrize("channel", [None, "beta"])
def test_update_without_a_file_runs_every_compose_call_on_the_file_it_read(
    tmp_path: Path,
    capsys: pytest.CaptureFixture[str],
    monkeypatch: pytest.MonkeyPatch,
    channel: str | None,
) -> None:
    """#1180: without ``--file`` the command reads and edits
    ``./docker-compose.yml``, but printed compose calls without ``-f``. Those
    follow ``COMPOSE_FILE`` from the environment (or a ``compose.yaml`` next
    to the file), so the line pulled and restarted another project."""
    compose = tmp_path / "docker-compose.yml"
    compose.write_text("image: ghcr.io/byte5ai/palaia:stable\n", encoding="utf-8")
    monkeypatch.chdir(tmp_path)

    main(["update", *(["--channel", channel] if channel else [])])

    line = _printed_line(capsys.readouterr().out)
    calls, code = run_sh(f"COMPOSE_FILE=other/compose.yml; export COMPOSE_FILE; {line}", tmp_path)
    assert code == 0
    expected = ["config --images"] if channel else []
    assert calls == [
        f"compose -f docker-compose.yml {rest}" for rest in [*expected, "pull", "up -d"]
    ]


@pytest.mark.parametrize("channel", [None, "beta"])
def test_update_without_a_file_on_windows_names_the_file_it_read(
    tmp_path: Path,
    capsys: pytest.CaptureFixture[str],
    monkeypatch: pytest.MonkeyPatch,
    channel: str | None,
) -> None:
    """#1180, the PowerShell line: every compose call names the file."""
    monkeypatch.setattr(cli_update, "on_windows", lambda: True)
    compose = tmp_path / "docker-compose.yml"
    compose.write_text("image: ghcr.io/byte5ai/palaia:stable\n", encoding="utf-8")
    monkeypatch.chdir(tmp_path)

    main(["update", *(["--channel", channel] if channel else [])])

    out = capsys.readouterr().out
    file = "docker-compose.yml"
    expected = (
        compose_update_powershell(channel, file) if channel else compose_pull_powershell(file)
    )
    assert f"  {expected}\n" in out


@pytest.mark.parametrize("channel", [None, "beta"])
def test_update_with_a_file_on_windows_runs_every_compose_call_on_that_file(
    tmp_path: Path,
    capsys: pytest.CaptureFixture[str],
    monkeypatch: pytest.MonkeyPatch,
    channel: str | None,
) -> None:
    monkeypatch.setattr(cli_update, "on_windows", lambda: True)
    folder = tmp_path / "my stack"
    folder.mkdir()
    compose = folder / "palaia's compose.yml"
    compose.write_text("image: ghcr.io/byte5ai/palaia:stable\n", encoding="utf-8")
    elsewhere = tmp_path / "elsewhere"
    elsewhere.mkdir()
    monkeypatch.chdir(elsewhere)

    main(["update", "--file", str(compose), *(["--channel", channel] if channel else [])])

    calls, output, code = run_powershell(_printed_line(capsys.readouterr().out), elsewhere)
    assert code == 0, output
    expected = ["config --images"] if channel else []
    assert calls == [f"compose -f {compose} {rest}" for rest in [*expected, "pull", "up -d"]]


def test_the_fix_for_a_mirror_image_on_windows_is_a_line_powershell_runs(
    tmp_path: Path, capsys: pytest.CaptureFixture[str], monkeypatch: pytest.MonkeyPatch
) -> None:
    """#1091: the repair line used `&&`, which Windows PowerShell 5.1 rejects."""
    monkeypatch.setattr(cli_update, "on_windows", lambda: True)
    compose = tmp_path / "docker-compose.yml"
    compose.write_text("image: mirror.example.com/byte5ai/palaia:stable\n", encoding="utf-8")
    monkeypatch.chdir(tmp_path)

    with pytest.raises(SystemExit):
        main(["update", "--channel", "beta"])

    err = capsys.readouterr().err
    assert "&&" not in err
    assert compose_pull_powershell("docker-compose.yml") in err


#: Run in a child Python that looks like Windows to palaia: the Unix-only
#: modules cannot be imported and ``os`` has no ``fchmod``/``fchown``
#: (Windows' Python before 3.13 has neither). The command is started the
#: way the installed ``palaia`` script starts it: its console entry point.
_AS_ON_WINDOWS = """
import os, sys
for name in ("fcntl", "pwd", "grp", "termios", "resource"):
    sys.modules[name] = None
del os.fchmod, os.fchown
from importlib.metadata import entry_points
import palaia_hub.cli_update
palaia_hub.cli_update.on_windows = lambda: True
(script,) = entry_points(group="console_scripts", name="palaia")
script.load()(sys.argv[1:])
print("loaded the full CLI:", "palaia_hub.cli" in sys.modules)
"""


def test_update_starts_on_windows(tmp_path: Path) -> None:
    """#1091: the CLI imported ``fcntl`` (backup encryption) before it read
    its arguments, so ``palaia update`` stopped on native Windows; the
    channel switch then needed ``os.fchmod``."""
    compose = tmp_path / "docker-compose.yml"
    compose.write_text("image: ghcr.io/byte5ai/palaia:stable\n", encoding="utf-8")

    result = subprocess.run(
        [sys.executable, "-c", _AS_ON_WINDOWS, "update", "--channel", "beta"],
        cwd=tmp_path,
        env={**os.environ, "PYTHONSAFEPATH": "1"},
        capture_output=True,
        text=True,
        check=False,
        timeout=120,
    )

    assert result.returncode == 0, result.stderr
    assert compose.read_text(encoding="utf-8") == "image: ghcr.io/byte5ai/palaia:beta\n"
    assert f"  {compose_update_powershell('beta', 'docker-compose.yml')}\n" in result.stdout
    assert "loaded the full CLI: False" in result.stdout
