"""A ``docker`` stand-in for running the compose update lines palaia prints
(``palaia update``, the dashboard's update guidance) in a real shell, and
PowerShell to run the Windows forms in.

The fake records each call's arguments, one line per call, and answers
``compose config --images`` with the compose file's images, a variable's
default filled in as compose does without it set. It reads the file named
with ``-f``, else ``docker-compose.yml`` in the folder it runs in.
"""

from __future__ import annotations

import os
import shutil
import subprocess
from pathlib import Path

import pytest


def pwsh() -> str:
    """PowerShell 7 (``pwsh``): GitHub's Ubuntu runners have it."""
    found = os.environ.get("PALAIA_TEST_PWSH") or shutil.which("pwsh")
    if found:
        return found
    if os.environ.get("CI"):
        pytest.fail("PowerShell (`pwsh`) is not installed; the CI runner must have it")
    pytest.skip("PowerShell (`pwsh`) is not installed on this machine")


def fake_docker(
    bin_dir: Path, calls: Path, *, failing_pull: bool = False, failing_config: bool = False
) -> None:
    """Write the fake ``docker`` into ``bin_dir``. ``failing_pull`` makes
    ``compose pull`` fail; ``failing_config`` makes ``compose config``
    print the images and then fail anyway."""
    bin_dir.mkdir(exist_ok=True)
    python = shutil.which("python3") or "/usr/bin/python3"
    docker = bin_dir / "docker"
    docker.write_text(
        f"#!{python}\n"
        "import re, sys\n"
        "argv = sys.argv[1:]\n"
        f"open({str(calls)!r}, 'a').write(' '.join(argv) + '\\n')\n"
        "file = 'docker-compose.yml'\n"
        "if argv[:2] == ['compose', '-f']:\n"
        "    file = argv[2]\n"
        "    argv = ['compose', *argv[3:]]\n"
        "if argv == ['compose', 'config', '--images']:\n"
        "    for line in open(file):\n"
        '        m = re.match(r\'\\s*image:\\s*"?([^" ]+)"?\\s*$\', line)\n'
        "        if m:\n"
        "            print(re.sub(r'[$][{][A-Za-z_]+:-([^}]*)[}]', r'\\1', m.group(1)))\n"
        f"    if {failing_config!r}:\n"
        "        sys.exit(1)\n"
        f"if argv == ['compose', 'pull'] and {failing_pull!r}:\n"
        "    sys.exit(1)\n",
        encoding="utf-8",
    )
    docker.chmod(0o755)


def run_powershell(
    command: str,
    where: Path,
    *,
    failing_pull: bool = False,
    failing_config: bool = False,
) -> tuple[list[str], str, int]:
    """Run ``command`` in PowerShell in ``where`` with the fake ``docker``
    and nothing else on the PATH: no ``awk``, no ``sed``, as on Windows.
    Returns the recorded calls, the output and the exit code."""
    bin_dir = where / "bin"
    calls = where / "calls"
    fake_docker(bin_dir, calls, failing_pull=failing_pull, failing_config=failing_config)
    env = {"PATH": str(bin_dir), "HOME": str(where), "TERM": "dumb"}
    env.update({k: v for k, v in os.environ.items() if k.startswith("DOTNET_")})
    result = subprocess.run(
        [pwsh(), "-NoProfile", "-NonInteractive", "-Command", command],
        cwd=where,
        env=env,
        capture_output=True,
        text=True,
        check=False,
        timeout=120,
    )
    lines = calls.read_text(encoding="utf-8").splitlines() if calls.exists() else []
    return lines, result.stdout + result.stderr, result.returncode


def run_sh(command: str, where: Path) -> tuple[list[str], int]:
    """Run ``command`` in ``sh`` in ``where`` with the fake ``docker`` first
    on the PATH. Returns the recorded calls and the exit code."""
    bin_dir = where / "bin"
    calls = where / "calls"
    fake_docker(bin_dir, calls)
    result = subprocess.run(
        ["sh", "-c", command],
        cwd=where,
        env={"PATH": f"{bin_dir}:/usr/bin:/bin"},
        capture_output=True,
        check=False,
    )
    lines = calls.read_text(encoding="utf-8").splitlines() if calls.exists() else []
    return lines, result.returncode
