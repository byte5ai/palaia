"""``v3/deploy/setup-key.sh`` (issue #685): the install guide's password step.

Someone whose server only has a password runs one readable line on their own
computer, ``curl -fsSL https://get.palaia.ai/key | bash -s <user>@<address>``,
and types the password once. These tests run the script the way that line
does (piped into ``bash -s``, the terminal reached through ``/dev/tty``)
against a stand-in ``ssh`` in a throwaway home, and check what the password
reaches: ssh's askpass helper, once — never a command line, the screen or a
file.
"""

from __future__ import annotations

import fcntl
import os
import pty
import select
import shutil
import subprocess
import termios
import time
from pathlib import Path

import pytest

DEPLOY_ROOT = Path(__file__).resolve().parents[3] / "deploy"
SCRIPT = DEPLOY_ROOT / "setup-key.sh"
TARGET = "root@198.51.100.7"

_FAKE_SSH = """#!/bin/sh
# Stands in for ssh: records how the password and the key would reach it.
printf '%s\\n' "$@" > "$CAPTURE/args"
printf '%s' "$SSH_ASKPASS_REQUIRE" > "$CAPTURE/require"
"$SSH_ASKPASS" "root@198.51.100.7's password: " > "$CAPTURE/askpass"
cat > "$CAPTURE/stdin"
exit "${FAKE_SSH_EXIT:-0}"
"""

pytestmark = pytest.mark.skipif(
    shutil.which("bash") is None or shutil.which("ssh-keygen") is None,
    reason="needs bash and ssh-keygen",
)


def _sandbox(tmp_path: Path, ssh_exit: int) -> tuple[dict[str, str], Path, Path]:
    home, capture, fake_bin = tmp_path / "home", tmp_path / "capture", tmp_path / "bin"
    for directory in (home, capture, fake_bin):
        directory.mkdir(exist_ok=True)
    (fake_bin / "ssh").write_text(_FAKE_SSH, encoding="utf-8")
    (fake_bin / "ssh").chmod(0o755)
    env = {
        "HOME": str(home),
        "PATH": f"{fake_bin}:{os.environ['PATH']}",
        "CAPTURE": str(capture),
        "FAKE_SSH_EXIT": str(ssh_exit),
    }
    return env, home, capture


def _run_on_a_terminal(tmp_path: Path, password: str, ssh_exit: int) -> tuple[str, int, Path, Path]:
    """Pipe the script into ``bash -s TARGET`` as curl would, with a real
    terminal as the controlling tty, and type ``password`` with a correction."""
    env, home, capture = _sandbox(tmp_path, ssh_exit)
    primary, secondary = pty.openpty()

    def own_terminal() -> None:
        os.setsid()
        fcntl.ioctl(secondary, termios.TIOCSCTTY, 0)

    with SCRIPT.open("rb") as script:
        process = subprocess.Popen(
            ["bash", "-s", TARGET],
            stdin=script,
            stdout=secondary,
            stderr=secondary,
            env=env,
            preexec_fn=own_terminal,
        )
    os.close(secondary)
    output = b""

    def read_until(marker: bytes, count: int = 1) -> None:
        nonlocal output
        while output.count(marker) < count:
            ready, _, _ = select.select([primary], [], [], 10)
            assert ready, f"no {marker!r} on the terminal; got {output!r}"
            try:
                chunk = os.read(primary, 1024)
            except OSError:  # the terminal closed: the script has ended
                break
            if not chunk:
                break
            output += chunk

    def wait_until_it_waits_for_a_key() -> None:
        # `read -rsn1` leaves line mode only while it waits (issue #635): a
        # key sent in between two reads would be handled as line input.
        deadline = time.monotonic() + 10
        while termios.tcgetattr(primary)[3] & termios.ICANON:
            assert time.monotonic() < deadline, f"it never waited for a key; got {output!r}"
            time.sleep(0.001)

    read_until(f"Server password for {TARGET}: ".encode())
    stars = corrections = 0
    for char in password[:-1] + "x\x7f" + password[-1]:
        wait_until_it_waits_for_a_key()
        os.write(primary, char.encode())
        if char == "\x7f":
            corrections += 1
            read_until(b"\b \b", corrections)
        else:
            stars += 1
            read_until(b"*", stars)
    wait_until_it_waits_for_a_key()
    os.write(primary, b"\r")
    read_until(b"saved.")
    returncode = process.wait(timeout=30)
    os.close(primary)
    return output.decode(errors="replace"), returncode, home, capture


def test_the_password_reaches_ssh_once_and_is_saved_nowhere(tmp_path: Path) -> None:
    password = 'pa ss"w$rd\\1'
    output, returncode, home, capture = _run_on_a_terminal(tmp_path, password, ssh_exit=0)

    assert returncode == 0
    # ssh got the password through the helper, and the setup key on stdin
    # to add on the server — the key, not the password.
    assert (capture / "askpass").read_text(encoding="utf-8") == password + "\n"
    assert (capture / "require").read_text(encoding="utf-8") == "force"
    args = (capture / "args").read_text(encoding="utf-8").splitlines()
    assert args[-2:] == [TARGET, "umask 077; mkdir -p .ssh && cat >> .ssh/authorized_keys"]
    key_pub = (home / ".palaia-setup" / "key.pub").read_text(encoding="utf-8")
    assert key_pub.rstrip().endswith(" palaia-setup")
    assert (capture / "stdin").read_text(encoding="utf-8") == key_pub
    # Never in a command line, never on the screen, never in a file.
    assert password not in "\n".join(args)
    assert password not in output
    assert "\b \b" in output  # the correction took a star back
    saved = [p for p in home.rglob("*") if p.is_file() and password.encode() in p.read_bytes()]
    assert saved == [], saved
    assert "Key added. Your password was not saved." in output
    assert oct((home / ".palaia-setup").stat().st_mode & 0o777) == "0o700"


def test_a_failed_login_says_so_and_fails(tmp_path: Path) -> None:
    output, returncode, home, _ = _run_on_a_terminal(tmp_path, "wrong-one", ssh_exit=255)
    assert returncode == 1
    assert "No key added. Nothing was saved." in output
    assert "Key added." not in output.replace("No key added.", "")
    assert not [p for p in home.rglob("*") if p.is_file() and b"wrong-one" in p.read_bytes()]


def test_a_second_run_adds_the_key_it_made_the_first_time(tmp_path: Path) -> None:
    """Rerunning after a typo (Step 6, "Permission denied") adds the same key,
    not a new one the first login never let in."""
    _run_on_a_terminal(tmp_path, "wrong-one", ssh_exit=255)
    key_pub = (tmp_path / "home" / ".palaia-setup" / "key.pub").read_text(encoding="utf-8")
    output, returncode, home, capture = _run_on_a_terminal(tmp_path, "right-one", ssh_exit=0)
    assert returncode == 0
    assert (home / ".palaia-setup" / "key.pub").read_text(encoding="utf-8") == key_pub
    assert (capture / "stdin").read_text(encoding="utf-8") == key_pub


def test_without_a_terminal_it_asks_for_one_and_touches_nothing(tmp_path: Path) -> None:
    env, home, capture = _sandbox(tmp_path, ssh_exit=0)
    with SCRIPT.open("rb") as script:
        result = subprocess.run(
            ["bash", "-s", TARGET],
            stdin=script,
            capture_output=True,
            text=True,
            env=env,
            timeout=30,
            start_new_session=True,  # no controlling terminal, so no /dev/tty
        )
    assert result.returncode == 1
    assert "no terminal here to type the password into" in result.stderr
    assert not (home / ".palaia-setup").exists()
    assert not (capture / "args").exists()


@pytest.mark.parametrize("target", ["", "198.51.100.7", "-oProxyCommand=x@host", "@host"])
def test_it_needs_a_user_and_an_address(tmp_path: Path, target: str) -> None:
    env, home, capture = _sandbox(tmp_path, ssh_exit=0)
    with SCRIPT.open("rb") as script:
        result = subprocess.run(
            ["bash", "-s", "--", target],
            stdin=script,
            capture_output=True,
            text=True,
            env=env,
            timeout=30,
            start_new_session=True,
        )
    assert result.returncode == 2
    assert "bash -s <user>@<address>" in result.stderr
    assert not (home / ".palaia-setup").exists()
    assert not (capture / "args").exists()


def test_a_download_cut_short_runs_nothing() -> None:
    """Piped from curl, bash runs what has arrived so far: the script does all
    its work in main, called on its last line."""
    lines = SCRIPT.read_text(encoding="utf-8").rstrip().splitlines()
    assert lines[-1] == 'main "$@"'


@pytest.mark.skipif(shutil.which("shellcheck") is None, reason="shellcheck not on PATH")
def test_it_passes_shellcheck() -> None:
    result = subprocess.run(
        ["shellcheck", "--severity=warning", str(SCRIPT)],
        capture_output=True,
        text=True,
        timeout=30,
    )
    assert result.returncode == 0, result.stdout + result.stderr
