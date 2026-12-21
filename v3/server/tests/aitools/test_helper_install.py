"""SPEC-701 host helper: ``install`` — the official installer, streamed.

The real installer URLs are replaced through the helper's test seam
(``PALAIA_TOOLS_INSTALLER_DIR``, read from the helper's own environment,
never from a request) with local scripts, fetched by the same
``curl -fsSL <url> | <shell>`` pipeline.
"""

from __future__ import annotations

import base64
import subprocess
import time
from typing import TYPE_CHECKING, Any

from _helper_harness import HELPER_PATH, HELPER_PYTHON, wait_dead

if TYPE_CHECKING:
    from _helper_harness import HelperClient, HelperEnv


def _install(helper: HelperClient, tool: str) -> tuple[bytes, list[dict[str, Any]]]:
    output = b""
    others = []
    for frame in helper.request({"op": "install", "tool": tool, "route": None}, timeout=60):
        if frame["type"] == "output":
            output += base64.b64decode(frame["data"])
        else:
            others.append(frame)
    return output, others


def test_install_streams_output_and_the_tool_appears(helper: HelperClient, henv: HelperEnv) -> None:
    (henv.installers / "codex.sh").write_text(
        "echo installing fake codex\n"
        'echo "noninteractive=$CODEX_NON_INTERACTIVE"\n'
        'mkdir -p "$HOME/.local/bin"\n'
        f'ln -sf {henv.fake_dir / "codex"} "$HOME/.local/bin/codex"\n'
        "echo done >&2\n"
    )
    assert helper.detect()["codex"]["found"] is False
    output, others = _install(helper, "codex")
    assert b"installing fake codex" in output
    assert b"noninteractive=1" in output
    assert b"done" in output  # stderr is streamed too
    assert others == [{"type": "exit", "code": 0, "timed_out": False}]
    row = helper.detect()["codex"]
    assert row["found"] is True
    assert row["path"] == str(henv.home / ".local" / "bin" / "codex")
    assert "op=install tool=codex" in helper.log_once_it_has("op=install tool=codex")


def test_installer_exit_code_is_passed_on(helper: HelperClient, henv: HelperEnv) -> None:
    (henv.installers / "claude.sh").write_text("echo boom\nexit 3\n")
    output, others = _install(helper, "claude")
    assert b"boom" in output
    assert others == [{"type": "exit", "code": 3, "timed_out": False}]


def test_failed_download_is_a_failure(helper: HelperClient) -> None:
    # No grok.sh: curl fails, and pipefail makes the pipeline fail with it
    # (the shell reading an empty script alone would exit 0).
    _output, others = _install(helper, "grok")
    assert others[-1]["type"] == "exit"
    assert others[-1]["code"] != 0


def test_install_drops_the_cached_status(helper: HelperClient, henv: HelperEnv) -> None:
    henv.add_tool("agy")
    assert helper.detect()["agy"]["signed_in"] is False
    henv.sign_in("agy")
    assert helper.detect()["agy"]["signed_in"] is False  # cached
    (henv.installers / "agy.sh").write_text("echo already installed\n")
    _install(helper, "agy")
    assert helper.detect()["agy"]["signed_in"] is True


# ``install TOOL`` on the command line (issue #826): what the installer runs
# as palaia-tools when securing a server moves the helper to that user.


def _install_command(henv: HelperEnv, *args: str) -> subprocess.CompletedProcess[bytes]:
    return subprocess.run(
        [HELPER_PYTHON, str(HELPER_PATH), "install", *args],
        env=henv.helper_env(),
        stdin=subprocess.DEVNULL,
        capture_output=True,
        timeout=60,
        check=False,
    )


def test_install_on_the_command_line_runs_the_same_installer(henv: HelperEnv) -> None:
    (henv.installers / "codex.sh").write_text(
        "echo installing fake codex\n"
        'echo "noninteractive=$CODEX_NON_INTERACTIVE"\n'
        'mkdir -p "$HOME/.local/bin"\n'
        f'ln -sf {henv.fake_dir / "codex"} "$HOME/.local/bin/codex"\n'
        "echo done >&2\n"
    )
    finished = _install_command(henv, "codex")
    assert finished.returncode == 0
    assert b"installing fake codex" in finished.stdout
    assert b"noninteractive=1" in finished.stdout
    assert b"done" in finished.stdout
    assert (henv.home / ".local" / "bin" / "codex").resolve() == henv.fake_dir / "codex"


def test_install_on_the_command_line_fails_with_the_installer(henv: HelperEnv) -> None:
    (henv.installers / "claude.sh").write_text("echo boom\nexit 3\n")
    finished = _install_command(henv, "claude")
    assert finished.returncode == 3
    assert b"boom" in finished.stdout
    # No grok.sh: the download fails, and so does the command.
    assert _install_command(henv, "grok").returncode != 0


def test_install_on_the_command_line_stops_an_installer_past_its_limit(henv: HelperEnv) -> None:
    pid_file = henv.root / "installer.pid"
    (henv.installers / "agy.sh").write_text(f'echo $$ > "{pid_file}"\nsleep 60\n')
    started = time.monotonic()
    finished = _install_command(henv, "--limit", "1", "agy")
    assert time.monotonic() - started < 30
    assert finished.returncode == 1
    assert b"did not finish within 1 seconds" in finished.stderr
    assert wait_dead(int(pid_file.read_text()))
