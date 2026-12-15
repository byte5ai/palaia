"""The installers behind "Add a device" (SPEC-705, deliverable 3).

``install.sh`` is fetched from the hub exactly as the dashboard's line does
(``curl … | sh``: the script arrives on standard input) and run under
``sh`` and ``dash`` against a fake download server standing in for the
GitHub release (``PALAIA_DEVICE_DOWNLOAD``). The fake ``palaia`` it
installs records the arguments it was started with, so the test sees
whether ``palaia signin --hub <url>`` ran with this hub's address.

``install.ps1`` is rendered and checked here; it runs for real under
Windows PowerShell 5.1 and PowerShell 7 in the Windows CI job
(``install_ps1_check.ps1`` next to this file).
"""

from __future__ import annotations

import hashlib
import os
import platform
import shutil
import stat
import subprocess
import sys
import threading
from collections.abc import Iterator
from dataclasses import dataclass
from functools import partial
from http.server import SimpleHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path

import pytest
from fastapi.testclient import TestClient

from palaia_hub import __version__
from palaia_hub.devices.install import (
    ps_quote,
    render_install_ps1,
    render_install_sh,
    sh_quote,
    unix_line,
    windows_line,
)

from .conftest import DeviceHub

HUB = "http://palaia.local:8080"

FAKE_PALAIA = """#!/bin/sh
printf '%s\\n' "$@" > "$PALAIA_TEST_ARGS"
"""


def _os_arch() -> tuple[str, str]:
    system = platform.system().lower()
    machine = platform.machine().lower()
    arch = {"x86_64": "amd64", "amd64": "amd64", "aarch64": "arm64", "arm64": "arm64"}[machine]
    return system, arch


def _shells() -> list[str]:
    found = [shell for shell in ("sh", "dash") if shutil.which(shell)]
    if "dash" not in found and platform.system() == "Linux":
        pytest.fail("dash is not installed; the installer must be tested under dash on Linux")
    return found


class _Quiet(SimpleHTTPRequestHandler):
    def log_message(self, format: str, *args: object) -> None:  # noqa: A002
        pass


@dataclass
class Release:
    base: str
    folder: Path
    asset: str
    sums: str

    def publish(self, binary: bytes, sums_text: str | None = None) -> None:
        (self.folder / self.asset).write_bytes(binary)
        digest = hashlib.sha256(binary).hexdigest()
        text = sums_text if sums_text is not None else f"{digest}  {self.asset}\n"
        (self.folder / self.sums).write_text(text)


@pytest.fixture
def release(tmp_path: Path) -> Iterator[Release]:
    folder = tmp_path / "release"
    folder.mkdir()
    server = ThreadingHTTPServer(("127.0.0.1", 0), partial(_Quiet, directory=str(folder)))
    thread = threading.Thread(target=server.serve_forever, daemon=True)
    thread.start()
    system, arch = _os_arch()
    try:
        yield Release(
            base=f"http://127.0.0.1:{server.server_address[1]}",
            folder=folder,
            asset=f"palaia_{__version__}_{system}_{arch}",
            sums=f"palaia_{__version__}_checksums.txt",
        )
    finally:
        server.shutdown()
        server.server_close()


@dataclass
class Run:
    result: subprocess.CompletedProcess[str]
    home: Path
    args_file: Path
    tmp: Path

    @property
    def installed(self) -> Path:
        return self.home / ".local" / "bin" / "palaia"

    def signin_args(self) -> list[str]:
        return self.args_file.read_text().splitlines()


def run_installer(script: str, shell: str, release: Release, tmp_path: Path, **env: str) -> Run:
    home = tmp_path / f"home-{shell}"
    home.mkdir()
    scratch = tmp_path / f"tmp-{shell}"
    scratch.mkdir()
    args_file = tmp_path / f"args-{shell}"
    environment = {
        "PATH": os.environ["PATH"],
        "HOME": str(home),
        "TMPDIR": str(scratch),
        "PALAIA_DEVICE_DOWNLOAD": release.base,
        "PALAIA_TEST_ARGS": str(args_file),
        **env,
    }
    result = subprocess.run(  # noqa: S603 - fixed shells, test input
        [shell], input=script, env=environment, capture_output=True, text=True, timeout=60
    )
    return Run(result=result, home=home, args_file=args_file, tmp=scratch)


@pytest.fixture
def served_script(hub: DeviceHub) -> str:
    with TestClient(hub.app, base_url=HUB) as client:
        response = client.get("/gateway/v1/install.sh")
    assert response.status_code == 200
    assert response.headers["content-type"].startswith("text/x-shellscript")
    return response.text


# ------------------------------------------------------------------ install.sh


@pytest.mark.parametrize("shell", _shells())
def test_the_installer_downloads_checks_installs_and_signs_in(
    shell: str, served_script: str, release: Release, tmp_path: Path
) -> None:
    release.publish(FAKE_PALAIA.encode())
    run = run_installer(served_script, shell, release, tmp_path)
    assert run.result.returncode == 0, run.result.stderr
    assert run.installed.read_text() == FAKE_PALAIA
    assert stat.S_IMODE(run.installed.stat().st_mode) == 0o755
    assert run.signin_args() == ["signin", "--hub", HUB]
    assert list(run.tmp.iterdir()) == []  # its download folder is gone
    assert "is not on your PATH" in run.result.stdout


@pytest.mark.parametrize("shell", _shells())
def test_a_damaged_download_installs_nothing(
    shell: str, served_script: str, release: Release, tmp_path: Path
) -> None:
    release.publish(FAKE_PALAIA.encode())
    (release.folder / release.asset).write_bytes(FAKE_PALAIA.encode() + b"tampered\n")
    run = run_installer(served_script, shell, release, tmp_path)
    assert run.result.returncode != 0
    assert "SHA-256 does not match" in run.result.stderr
    assert not run.installed.exists() and not run.args_file.exists()
    assert list(run.tmp.iterdir()) == []


@pytest.mark.parametrize("shell", _shells())
def test_a_checksum_list_without_the_file_installs_nothing(
    shell: str, served_script: str, release: Release, tmp_path: Path
) -> None:
    release.publish(FAKE_PALAIA.encode(), sums_text="0" * 64 + "  palaia_other_file\n")
    run = run_installer(served_script, shell, release, tmp_path)
    assert run.result.returncode != 0
    assert "no entry for" in run.result.stderr
    assert not run.installed.exists()


@pytest.mark.parametrize("shell", _shells())
def test_a_missing_release_file_installs_nothing(
    shell: str, served_script: str, release: Release, tmp_path: Path
) -> None:
    run = run_installer(served_script, shell, release, tmp_path)
    assert run.result.returncode != 0
    assert "could not download" in run.result.stderr
    assert not run.installed.exists()


@pytest.mark.parametrize("shell", _shells())
def test_binary_mode_and_upper_case_checksum_lines_are_accepted(
    shell: str, served_script: str, release: Release, tmp_path: Path
) -> None:
    digest = hashlib.sha256(FAKE_PALAIA.encode()).hexdigest().upper()
    release.publish(
        FAKE_PALAIA.encode(),
        sums_text=f"{'1' * 64}  palaia_other\n{digest} *{release.asset}\n",
    )
    run = run_installer(served_script, shell, release, tmp_path)
    assert run.result.returncode == 0, run.result.stderr


def test_the_install_folder_can_be_chosen(
    served_script: str, release: Release, tmp_path: Path
) -> None:
    release.publish(FAKE_PALAIA.encode())
    target = tmp_path / "my bin"
    run = run_installer(
        served_script,
        "sh",
        release,
        tmp_path,
        PALAIA_INSTALL_DIR=str(target),
        PATH=f"{target}:{os.environ['PATH']}",
    )
    assert run.result.returncode == 0, run.result.stderr
    assert (target / "palaia").exists() and not run.installed.exists()
    assert "is not on your PATH" not in run.result.stdout


def test_a_hostile_hub_address_stays_one_string(release: Release, tmp_path: Path) -> None:
    hostile = "http://x/'; touch \"$HOME/pwned\"; echo '$(id)`id`"
    release.publish(FAKE_PALAIA.encode())
    run = run_installer(render_install_sh(hostile, __version__), "sh", release, tmp_path)
    assert run.result.returncode == 0, run.result.stderr
    assert run.signin_args() == ["signin", "--hub", hostile]
    assert not (run.home / "pwned").exists()


def test_without_an_override_it_downloads_the_hubs_own_release() -> None:
    script = render_install_sh(HUB, "3.1.0")
    assert "PALAIA_VERSION='3.1.0'" in script
    assert (
        "PALAIA_RELEASE_DOWNLOAD='https://github.com/byte5ai/palaia/releases/download/v3.3.1.0'"
        in script
    )
    assert "@@" not in script


def test_the_installer_passes_shellcheck_as_posix_sh(served_script: str, tmp_path: Path) -> None:
    shellcheck = shutil.which("shellcheck")
    if shellcheck is None:
        pytest.skip("shellcheck is not installed (it is on the CI runners)")
    target = tmp_path / "install.sh"
    target.write_text(served_script)
    result = subprocess.run(  # noqa: S603
        [shellcheck, "--shell=sh", "--severity=warning", str(target)],
        capture_output=True,
        text=True,
    )
    assert result.returncode == 0, result.stdout


# ----------------------------------------------------------------- install.ps1


def test_the_powershell_installer_is_served_with_this_hub_filled_in(hub: DeviceHub) -> None:
    with TestClient(hub.app, base_url=HUB) as client:
        response = client.get("/gateway/v1/install.ps1")
    assert response.status_code == 200
    script = response.text
    assert f"$hub = '{HUB}'" in script
    assert f"$version = '{__version__}'" in script
    assert (
        "$releaseDownload = "
        f"'https://github.com/byte5ai/palaia/releases/download/v3.{__version__}'" in script
    )
    assert "@@" not in script
    assert "signin --hub $hub" in script


def test_powershell_quoting_cannot_be_broken_out_of() -> None:
    assert ps_quote("a'b") == "'a''b'"
    assert ps_quote("a’b") == "'a’’b'"  # PowerShell treats ’ as a quote too
    assert ps_quote("$(evil)") == "'$(evil)'"  # single quotes never expand
    script = render_install_ps1("http://x/'; evil; '", "3.1.0")
    assert "$hub = 'http://x/''; evil; '''" in script


def test_shell_quoting_cannot_be_broken_out_of() -> None:
    assert sh_quote("a'b") == "'a'\\''b'"


# ------------------------------------------------- the "Add a device" lines (#941)

HOSTILE_ADDRESSES = [
    "http://hub.example/$(touch PWNED)",
    "http://hub.example/`touch PWNED`",
    "http://hub.example/; touch PWNED; #",
    "http://hub.example/'; touch PWNED; '",
    "http://hub.example/a b|touch PWNED",
    "http://hub.example/‘; touch PWNED; ’",
    "http://hub.example/‚$(touch PWNED)‛",
]


@pytest.mark.skipif(sys.platform == "win32", reason="runs the line under a POSIX sh")
@pytest.mark.parametrize("address", HOSTILE_ADDRESSES)
def test_the_unix_line_keeps_a_hostile_address_one_word(address: str, tmp_path: Path) -> None:
    """The copied line, run by sh: curl gets the address as one argument, nothing else runs."""
    bin_dir = tmp_path / "bin"
    bin_dir.mkdir()
    seen = tmp_path / "curl-args"
    fake_curl = bin_dir / "curl"
    fake_curl.write_text(f'#!/bin/sh\nfor a in "$@"; do printf "%s\\n" "$a"; done > "{seen}"\n')
    fake_curl.chmod(0o755)
    env = {"PATH": f"{bin_dir}:/usr/bin:/bin", "HOME": str(tmp_path)}
    subprocess.run(  # noqa: S603 - the line under test, in a scratch folder
        ["/bin/sh", "-c", unix_line(address)], cwd=tmp_path, env=env, check=False, timeout=30
    )
    assert not (tmp_path / "PWNED").exists(), "the address ran a command"
    assert seen.read_text().splitlines() == ["-fsSL", f"{address}/gateway/v1/install.sh"]


def _powershell_single_quoted(text: str) -> tuple[str, str]:
    """The value of the single-quoted PowerShell string ``text`` starts with, and the rest.

    PowerShell's tokenizer reads ``'``, ``‘``, ``’``, ``‚`` and ``‛`` all as a
    single quote; inside the string two of them in a row stand for one.
    """
    quotes = "'‘’‚‛"
    assert text[0] in quotes
    value, i = "", 1
    while i < len(text):
        if text[i] in quotes:
            if i + 1 < len(text) and text[i + 1] in quotes:
                value += text[i + 1]
                i += 2
                continue
            return value, text[i + 1 :]
        value += text[i]
        i += 1
    raise AssertionError("the string never ends")


@pytest.mark.parametrize("address", HOSTILE_ADDRESSES)
def test_the_windows_line_keeps_a_hostile_address_one_string(address: str) -> None:
    line = windows_line(address)
    assert line.startswith("irm ")
    value, rest = _powershell_single_quoted(line.removeprefix("irm "))
    assert value == f"{address}/gateway/v1/install.ps1"
    assert rest == " | iex"


def test_powershell_quoting_doubles_every_kind_of_single_quote() -> None:
    for quote in "'‘’‚‛":
        assert ps_quote(f"a{quote}b") == f"'a{quote}{quote}b'"
