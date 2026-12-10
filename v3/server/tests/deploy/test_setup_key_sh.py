"""``v3/deploy/setup-key.sh`` (issues #685, #700): the install guide's password step.

Someone whose server only has a password gets a setup key on their own
computer with one line, ``curl -fsSL https://get.palaia.ai/key | bash -s
<user>@<address>``, which the assistant starts itself. The script asks for the
password in a window of the operating system (macOS ``osascript``, Windows
PowerShell from Git Bash, a Linux desktop's ``zenity`` or ``kdialog``); where
no window can be shown it says so and asks on the terminal, with a star per
character.

These tests run the script the way that line does (piped into ``bash -s``)
against stand-ins for ``ssh`` and for each window program, in a throwaway home
with a PATH that holds nothing else, so no real window opens and no real
program of the machine running the tests takes part. They check which window
is used, what Cancel does, the terminal fallback, and what the password
reaches: ssh's askpass helper, once, never a command line, the screen, an
environment variable other than the one ssh reads, or a file. They also
check that the window and every line the person reads are German when the
computer is set to German, English otherwise (#700): a stand-in for macOS's
``defaults`` answers with the language list, the Windows stand-in reports
its display language, and LANG and its relatives are set the way a Linux
desktop sets them. Whether a real window appears on the person's screen is
the owner's test on macOS and Windows (see the PR); these tests pin the
script's side of it.

The same windows set the password of the person's own account on a server
palaia secures (#823), with ``--password <account>``: asked twice, at least 8
characters, and handed to ``chpasswd`` on the server through ssh's stdin,
never a command line, the screen, an environment variable or a file.
"""

from __future__ import annotations

import base64
import fcntl
import os
import pty
import select
import shutil
import subprocess
import termios
import time
from dataclasses import dataclass
from pathlib import Path

import pytest

DEPLOY_ROOT = Path(__file__).resolve().parents[3] / "deploy"
SCRIPT = DEPLOY_ROOT / "setup-key.sh"
TARGET = "root@198.51.100.7"
BASH = shutil.which("bash")

#: What the person reads, in English and in German (#700).
EN_WINDOW = (
    f"Server password for {TARGET}. palaia uses it once to add a setup key and does not save it."
)
DE_WINDOW = (
    f"Server-Passwort für {TARGET}. palaia nutzt es einmal für einen Setup-Schlüssel "
    "und speichert es nicht."
)
EN_NO_PASSWORD = "No password was given, so no key was added. Nothing was saved."
DE_NO_PASSWORD = (
    "Kein Passwort eingegeben, also kein Schlüssel hinzugefügt. Es wurde nichts gespeichert."
)
DE_NO_WINDOW = (
    "Hier kann kein Passwortfenster angezeigt werden, also wird das Passwort im Terminal abgefragt."
)
DE_NO_TERMINAL = (
    "Hier gibt es auch kein Terminal, in das du das Passwort eingeben kannst. "
    "Führ diese Zeile in einem Terminal aus."
)
DE_ADDED = "Der Schlüssel wurde hinzugefügt. Dein Passwort wurde nicht gespeichert."
DE_NOT_ADDED = "Kein Schlüssel hinzugefügt. Es wurde nichts gespeichert."

#: The usage lines, English on any computer.
USAGE = (
    "Usage: curl -fsSL https://get.palaia.ai/key | bash -s <user>@<address>\n"
    "       curl -fsSL https://get.palaia.ai/key | bash -s <user>@<address> --password <account>\n"
)

#: ``--password <account>`` (#823): the person's own account and what they read.
NEW_USER = "anna"
EN_PW_TITLE = f"palaia: new password for {NEW_USER}"
EN_AGAIN_TITLE = f"palaia: the password for {NEW_USER} again"
EN_PW_WINDOW = (
    f"New password for {NEW_USER} on 198.51.100.7, at least 8 characters. palaia does not save it."
)
EN_AGAIN_WINDOW = f"Type the new password for {NEW_USER} again."
EN_PW_SET = f"Password set for {NEW_USER}. palaia did not save it."
DE_PW_SET = f"Passwort für {NEW_USER} gesetzt. palaia hat es nicht gespeichert."
#: What runs on the server: chpasswd as root, only for the account palaia
#: recorded as the person's own; grep reads a file, so the password on stdin
#: reaches chpasswd alone.
_PW_STEP = f"sh -c 'grep -qx user={NEW_USER} /etc/palaia/hardening && chpasswd'"
PW_REMOTE = f'if [ "$(id -u)" = 0 ]; then {_PW_STEP}; else sudo -n {_PW_STEP}; fi'

#: What ``defaults read NSGlobalDomain AppleLanguages`` prints on a Mac whose
#: first preferred language is German: an old-style property list, one entry
#: per line, quoted because of the hyphen.
APPLE_GERMAN = '(\n    "de-DE",\n    "en-DE"\n)\n'

#: The real programs the script and the stand-ins use; nothing else of the
#: machine running the tests is on the sandbox's PATH.
_TOOLS = ("ssh-keygen", "mkdir", "chmod", "base64", "cat", "env", "sleep")

_FAKE_SSH = """#!/bin/sh
# Stands in for ssh: records how the password and the key would reach it.
printf '%s\\n' "$@" > "$CAPTURE/ssh.args"
env > "$CAPTURE/ssh.env"
if [ -n "${SSH_ASKPASS:-}" ]; then
    printf '%s' "$SSH_ASKPASS_REQUIRE" > "$CAPTURE/require"
    "$SSH_ASKPASS" "root@198.51.100.7's password: " > "$CAPTURE/askpass"
fi
cat > "$CAPTURE/stdin"
exit "${FAKE_SSH_EXIT:-0}"
"""

#: Stands in for a window program (osascript, powershell.exe, zenity,
#: kdialog) or macOS's ``defaults``: records how it was started (the last
#: start in ``<name>.args``, the n-th in ``<name>.args.<n>``), then prints
#: what the test put in ``<name>.out.<n>``, else ``<name>.out``, and exits
#: with ``<name>.rc``, as the real one would after the person clicked.
_FAKE_WINDOW = """#!/bin/sh
name=${0##*/}
n=$(( $(cat "$CAPTURE/$name.count" 2>/dev/null || echo 0) + 1 ))
echo "$n" > "$CAPTURE/$name.count"
printf '%s\\n' "$@" > "$CAPTURE/$name.args"
printf '%s\\n' "$@" > "$CAPTURE/$name.args.$n"
env > "$CAPTURE/$name.env"
if [ -f "$CAPTURE/$name.out.$n" ]; then
    cat "$CAPTURE/$name.out.$n"
else
    cat "$CAPTURE/$name.out" 2>/dev/null
fi
exit "$(cat "$CAPTURE/$name.rc")"
"""

#: Stands in for timeout(1): records its arguments, then runs the program it
#: was given, so that program's exit status comes back as the real one's would.
_FAKE_TIMEOUT = """#!/bin/sh
printf '%s\\n' "$@" > "$CAPTURE/timeout.args"
shift
exec "$@"
"""

pytestmark = pytest.mark.skipif(
    BASH is None or any(shutil.which(tool) is None for tool in _TOOLS),
    reason=f"needs bash and {', '.join(_TOOLS)}",
)


@dataclass
class Sandbox:
    env: dict[str, str]
    home: Path
    capture: Path

    def window(self, name: str, out: str, rc: int) -> None:
        """Make ``name`` a window program that answers ``out`` with ``rc``."""
        self.program(name, out, rc)

    def program(self, name: str, out: str, rc: int) -> None:
        """Make ``name`` a program that prints ``out`` and exits with ``rc``."""
        program = Path(self.env["PATH"].split(":")[0]) / name
        program.write_text(_FAKE_WINDOW, encoding="utf-8")
        program.chmod(0o755)
        (self.capture / f"{name}.out").write_text(out, encoding="utf-8")
        (self.capture / f"{name}.rc").write_text(str(rc), encoding="utf-8")

    def answers(self, name: str, *outs: str) -> None:
        """Make ``name`` a window program that answers its n-th start with
        the n-th of ``outs``, each with exit status 0."""
        self.program(name, outs[-1], 0)
        for n, out in enumerate(outs, start=1):
            (self.capture / f"{name}.out.{n}").write_text(out, encoding="utf-8")

    def starts(self, name: str) -> list[list[str]]:
        """The arguments of each start of ``name``, in order."""
        count = self.capture / f"{name}.count"
        if not count.exists():
            return []
        return [
            (self.capture / f"{name}.args.{n}").read_text(encoding="utf-8").splitlines()
            for n in range(1, int(count.read_text(encoding="utf-8")) + 1)
        ]

    def timeout_program(self) -> None:
        """Put a stand-in for ``timeout`` on the PATH."""
        program = Path(self.env["PATH"].split(":")[0]) / "timeout"
        program.write_text(_FAKE_TIMEOUT, encoding="utf-8")
        program.chmod(0o755)

    def started(self, name: str) -> list[str] | None:
        """The arguments ``name`` was started with, or None if it never was."""
        args = self.capture / f"{name}.args"
        return args.read_text(encoding="utf-8").splitlines() if args.exists() else None

    def started_env(self, name: str) -> dict[str, str]:
        lines = (self.capture / f"{name}.env").read_text(encoding="utf-8").splitlines()
        return dict(line.split("=", 1) for line in lines if "=" in line)


def _sandbox(tmp_path: Path, ssh_exit: int = 0, **extra_env: str) -> Sandbox:
    home, capture = tmp_path / "home", tmp_path / "capture"
    fake_bin, tools = tmp_path / "bin", tmp_path / "tools"
    for directory in (home, capture, fake_bin, tools):
        directory.mkdir(exist_ok=True)
    for tool in _TOOLS:
        link = tools / tool
        if not link.exists():
            link.symlink_to(shutil.which(tool) or tool)
    (fake_bin / "ssh").write_text(_FAKE_SSH, encoding="utf-8")
    (fake_bin / "ssh").chmod(0o755)
    env = {
        "HOME": str(home),
        "PATH": f"{fake_bin}:{tools}",
        "CAPTURE": str(capture),
        "FAKE_SSH_EXIT": str(ssh_exit),
        **extra_env,
    }
    return Sandbox(env, home, capture)


def _run_without_a_terminal(
    box: Sandbox, args: tuple[str, ...] = (TARGET,)
) -> subprocess.CompletedProcess[str]:
    """Pipe the script into ``bash -s TARGET`` as an assistant's shell does:
    no controlling terminal, so nobody could type anything into one."""
    with SCRIPT.open("rb") as script:
        return subprocess.run(
            [str(BASH), "-s", *args],
            stdin=script,
            capture_output=True,
            encoding="utf-8",
            env=box.env,
            timeout=30,
            start_new_session=True,
        )


def _assert_the_password_went_to_ssh_only(box: Sandbox, password: str, output: str) -> None:
    """ssh got the password once through its askpass helper and the setup key
    on stdin; the password is in no command line, no output, no file in the
    home folder, and in no environment variable but the one ssh reads."""
    assert (box.capture / "askpass").read_text(encoding="utf-8") == password + "\n"
    assert (box.capture / "require").read_text(encoding="utf-8") == "force"
    args = box.started("ssh")
    assert args is not None
    assert args[-2:] == [TARGET, APPEND_COMMAND]
    key_pub = (box.home / ".palaia-setup" / "key.pub").read_text(encoding="utf-8")
    assert key_pub.rstrip().endswith(" palaia-setup")
    assert (box.capture / "stdin").read_text(encoding="utf-8") == key_pub
    for started in box.capture.glob("*.args"):
        assert password not in started.read_text(encoding="utf-8"), started.name
    ssh_env = box.started_env("ssh")
    assert [name for name, value in ssh_env.items() if password in value] == ["SETUP_PW"]
    assert password not in output
    saved = [p for p in box.home.rglob("*") if p.is_file() and password.encode() in p.read_bytes()]
    assert saved == [], saved
    assert oct((box.home / ".palaia-setup").stat().st_mode & 0o777) == "0o700"


def _assert_nothing_happened(box: Sandbox) -> None:
    assert not (box.home / ".palaia-setup").exists()
    assert box.started("ssh") is None


def _decoded(value: str) -> str:
    """A text the script hands PowerShell: Base64 of its UTF-8, in one line."""
    return base64.b64decode(value, validate=True).decode("utf-8")


# --- the window, on each operating system ----------------------------------


def test_macos_asks_in_a_system_dialog_with_a_hidden_field(tmp_path: Path) -> None:
    password = 'pa ss"w$rd\\1 ä'
    box = _sandbox(tmp_path)
    box.window("osascript", f"ok:{password}\n", 0)

    result = _run_without_a_terminal(box)

    assert result.returncode == 0, result.stdout + result.stderr
    assert "Key added. Your password was not saved." in result.stdout
    assert "terminal" not in result.stdout + result.stderr
    args = box.started("osascript")
    assert args is not None
    script = "\n".join(args)
    # AppleScript's display dialog with a hidden field, a timeout, and
    # Cancel (error -128) told apart from a dialog that could not be shown;
    # osascript comes to the front first, so the dialog does not open behind
    # the app that started it.
    assert 'default answer "" with hidden answer' in script
    lines = script.splitlines()
    dialog = next(i for i, line in enumerate(lines) if "display dialog" in line)
    assert "activate" in lines[:dialog]
    assert "giving up after" in script
    assert "on error number -128" in script
    # The text names the server; it and the timeout are run-handler arguments.
    assert args[-2] == EN_WINDOW
    assert args[-1] == "300"
    _assert_the_password_went_to_ssh_only(box, password, result.stdout + result.stderr)


def test_macos_cancel_stops_cleanly(tmp_path: Path) -> None:
    box = _sandbox(tmp_path)
    box.window("osascript", "cancel:\n", 0)

    result = _run_without_a_terminal(box)

    assert result.returncode == 1
    assert "No password was given, so no key was added. Nothing was saved." in result.stdout
    assert "terminal" not in result.stdout + result.stderr
    _assert_nothing_happened(box)


def test_windows_asks_in_a_powershell_window(tmp_path: Path) -> None:
    password = 'Grüße 1/2"x'
    encoded = base64.b64encode(password.encode("utf-8")).decode("ascii")
    box = _sandbox(tmp_path)
    box.window("powershell.exe", f"en:ok:{encoded}\r\n", 0)

    result = _run_without_a_terminal(box)

    assert result.returncode == 0, result.stdout + result.stderr
    assert "Key added. Your password was not saved." in result.stdout
    args = box.started("powershell.exe")
    assert args is not None
    assert args[:3] == ["-NoProfile", "-NoLogo", "-Command"]
    command = "\n".join(args[3:])
    # Windows PowerShell 5.1's own window with a password field, which tells
    # Cancel apart from a window that could not be shown.
    assert "UseSystemPasswordChar = $true" in command
    assert "':cancel:'" in command and "':none:'" in command
    assert "Get-Credential" not in command
    # Git Bash rewrites slashes and double quotes on the way to a Windows
    # program; the command has neither.
    assert "/" not in command and '"' not in command
    env = box.started_env("powershell.exe")
    assert _decoded(env["PALAIA_KEY_TEXT_EN"]) == EN_WINDOW
    assert env["PALAIA_KEY_SECONDS"] == "300"
    _assert_the_password_went_to_ssh_only(box, password, result.stdout + result.stderr)


def test_windows_cancel_stops_cleanly(tmp_path: Path) -> None:
    box = _sandbox(tmp_path)
    box.window("powershell.exe", "en:cancel:", 0)

    result = _run_without_a_terminal(box)

    assert result.returncode == 1
    assert "No password was given, so no key was added. Nothing was saved." in result.stdout
    _assert_nothing_happened(box)


#: What ssh runs on the server: the setup key on stdin goes to the end of
#: authorized_keys, after a line break when the last line lacks one (#827).
APPEND_COMMAND = (
    "umask 077; mkdir -p .ssh && if tail -c 1 .ssh/authorized_keys 2>/dev/null | grep -q .; "
    "then echo >> .ssh/authorized_keys; fi && cat >> .ssh/authorized_keys"
)

#: A key the provider put on the server, before the setup key comes.
PROVIDER_KEY = (
    "ssh-ed25519 AAAAC3NzaC1lZDI1NTE5AAAAIProviderOwnKeyProviderOwnKeyProvide provider@console"
)


def _on_the_server(tmp_path: Path, command: str, stdin: bytes, before: bytes | None) -> bytes:
    """Run ``command`` as the server's login shell would, in a home folder
    whose authorized_keys holds ``before`` (None: no .ssh folder yet), and
    return the file afterwards."""
    home = tmp_path / "server-home"
    home.mkdir()
    keys = home / ".ssh" / "authorized_keys"
    if before is not None:
        keys.parent.mkdir()
        keys.write_bytes(before)
    subprocess.run(
        [shutil.which("sh") or "sh", "-c", command],
        cwd=home,
        input=stdin,
        env={"PATH": os.environ.get("PATH", "/usr/bin:/bin"), "HOME": str(home)},
        capture_output=True,
        timeout=30,
        check=True,
    )
    return keys.read_bytes()


@pytest.mark.parametrize(
    "before",
    [PROVIDER_KEY.encode(), (PROVIDER_KEY + "\n").encode(), b"", None],
    ids=["no-final-line-break", "final-line-break", "empty", "no-file"],
)
def test_the_setup_key_gets_a_line_of_its_own_and_every_key_before_stays_whole(
    tmp_path: Path, before: bytes | None
) -> None:
    """A last line without its line break is valid for sshd; appending to it
    would glue the setup key onto the provider's key, and sshd would read
    neither (#827). Anything else in the file stays byte for byte."""
    box = _sandbox(tmp_path, DISPLAY=":0")
    box.window("zenity", "pw\n", 0)
    result = _run_without_a_terminal(box)
    assert result.returncode == 0, result.stdout + result.stderr
    args = box.started("ssh")
    assert args is not None
    key_pub = (box.capture / "stdin").read_bytes()

    after = _on_the_server(tmp_path, args[-1], key_pub, before)

    if before:
        kept = before if before.endswith(b"\n") else before + b"\n"
        assert after == kept + key_pub
        assert after.decode().splitlines() == [PROVIDER_KEY, key_pub.decode().strip()]
    else:
        assert after == key_pub


def test_linux_desktop_asks_in_zenity(tmp_path: Path) -> None:
    password = "linux-desk top"
    box = _sandbox(tmp_path, DISPLAY=":0")
    box.window("zenity", f"{password}\n", 0)
    box.window("kdialog", "not-this-one\n", 0)

    result = _run_without_a_terminal(box)

    assert result.returncode == 0, result.stdout + result.stderr
    args = box.started("zenity")
    assert args is not None
    assert "--password" in args and "--timeout=300" in args
    assert f"--title=palaia: server password for {TARGET}" in args
    assert box.started("kdialog") is None
    _assert_the_password_went_to_ssh_only(box, password, result.stdout + result.stderr)


@pytest.mark.parametrize("has_timeout", [True, False])
def test_linux_desktop_without_zenity_asks_in_kdialog(tmp_path: Path, has_timeout: bool) -> None:
    password = "kde-pass"
    box = _sandbox(tmp_path, WAYLAND_DISPLAY="wayland-0")
    box.window("kdialog", f"{password}\n", 0)
    if has_timeout:
        box.timeout_program()

    result = _run_without_a_terminal(box)

    assert result.returncode == 0, result.stdout + result.stderr
    args = box.started("kdialog")
    assert args is not None
    assert args[:3] == ["--title", "palaia", "--password"]
    assert TARGET in args[3]
    # kdialog has no timeout of its own: timeout(1) closes it after the same
    # 300 seconds the other windows wait, where the computer has timeout.
    if has_timeout:
        assert (box.started("timeout") or [])[:2] == ["300", "kdialog"]
    _assert_the_password_went_to_ssh_only(box, password, result.stdout + result.stderr)


def test_kdialog_left_open_too_long_stops_cleanly(tmp_path: Path) -> None:
    box = _sandbox(tmp_path, DISPLAY=":0")
    box.window("kdialog", "", 124)  # what timeout(1) returns once it closed it
    box.timeout_program()

    result = _run_without_a_terminal(box)

    assert result.returncode == 1
    assert "No password was given, so no key was added. Nothing was saved." in result.stdout
    _assert_nothing_happened(box)


def test_kdialog_without_timeout_is_still_closed_after_the_limit(tmp_path: Path) -> None:
    """#768: with neither zenity nor timeout, a kdialog nobody answers must not
    stay open forever: the script closes it itself after the same 300 seconds."""
    box = _sandbox(tmp_path, DISPLAY=":0")
    real_sleep = shutil.which("sleep")
    fake_bin = Path(box.env["PATH"].split(":")[0])
    # A kdialog nobody answers: it records its process id and waits.
    (fake_bin / "kdialog").write_text(
        f'#!/bin/sh\necho $$ > "$CAPTURE/kdialog.pid"\nexec {real_sleep} 60\n', encoding="utf-8"
    )
    (fake_bin / "kdialog").chmod(0o755)
    # The clock: the watchdog's sleep returns at once, as if the limit had run out.
    (fake_bin / "sleep").write_text(
        '#!/bin/sh\nprintf \'%s\\n\' "$@" > "$CAPTURE/sleep.args"\n', encoding="utf-8"
    )
    (fake_bin / "sleep").chmod(0o755)

    result = _run_without_a_terminal(box)

    assert result.returncode == 1
    assert "No password was given, so no key was added. Nothing was saved." in result.stdout
    assert (box.capture / "sleep.args").read_text(encoding="utf-8").split() == ["300"]
    pid = int((box.capture / "kdialog.pid").read_text(encoding="utf-8"))
    with pytest.raises(ProcessLookupError):
        os.kill(pid, 0)
    _assert_nothing_happened(box)


def test_kdialog_with_no_way_to_limit_it_asks_on_the_terminal_instead(tmp_path: Path) -> None:
    box = _sandbox(tmp_path, DISPLAY=":0")
    box.window("kdialog", "x\n", 0)
    (tmp_path / "tools" / "sleep").unlink()

    result = _run_without_a_terminal(box)

    assert box.started("kdialog") is None
    assert result.returncode == 3
    assert "No password window can be shown here" in result.stdout


@pytest.mark.parametrize(("rc", "why"), [(1, "Cancel"), (5, "the timeout ran out")])
def test_linux_cancel_or_timeout_stops_cleanly(tmp_path: Path, rc: int, why: str) -> None:
    box = _sandbox(tmp_path, DISPLAY=":0")
    box.window("zenity", "", rc)

    result = _run_without_a_terminal(box)

    assert result.returncode == 1, why
    assert "No password was given, so no key was added. Nothing was saved." in result.stdout
    _assert_nothing_happened(box)


def test_without_a_desktop_no_linux_window_is_tried(tmp_path: Path) -> None:
    """zenity and kdialog need a display; without one (a server, an SSH
    session) they are never started."""
    box = _sandbox(tmp_path)
    box.window("zenity", "x\n", 0)
    box.window("kdialog", "x\n", 0)

    result = _run_without_a_terminal(box)

    assert result.returncode == 3
    assert box.started("zenity") is None and box.started("kdialog") is None
    _assert_nothing_happened(box)


def test_a_window_that_cannot_open_falls_through_to_the_next(tmp_path: Path) -> None:
    """osascript without a GUI session fails without a Cancel; the script
    tries the next window instead of giving up."""
    box = _sandbox(tmp_path, DISPLAY=":0")
    box.window("osascript", "", 1)
    box.window("zenity", "next-one\n", 0)

    result = _run_without_a_terminal(box)

    assert result.returncode == 0, result.stdout + result.stderr
    assert box.started("osascript") is not None
    _assert_the_password_went_to_ssh_only(box, "next-one", result.stdout + result.stderr)


def test_an_empty_password_adds_no_key(tmp_path: Path) -> None:
    box = _sandbox(tmp_path)
    box.window("osascript", "ok:\n", 0)

    result = _run_without_a_terminal(box)

    assert result.returncode == 1
    assert "No password was given" in result.stdout
    _assert_nothing_happened(box)


def test_a_failed_login_from_the_window_says_so_and_fails(tmp_path: Path) -> None:
    box = _sandbox(tmp_path, ssh_exit=255)
    box.window("osascript", "ok:wrong-one\n", 0)

    result = _run_without_a_terminal(box)

    assert result.returncode == 1
    assert "No key added. Nothing was saved." in result.stdout
    assert "Key added." not in result.stdout.replace("No key added.", "")
    assert not [p for p in box.home.rglob("*") if p.is_file() and b"wrong-one" in p.read_bytes()]


# --- no window: the terminal, as before #700 --------------------------------


def _run_on_a_terminal(
    tmp_path: Path,
    password: str,
    ssh_exit: int,
    *,
    prompt: str = f"Server password for {TARGET}: ",
    last: str = "saved.",
    args: tuple[str, ...] = (TARGET,),
    then: tuple[tuple[str, str], ...] = (),
    **extra_env: str,
) -> tuple[str, int, Sandbox]:
    """Pipe the script into ``bash -s TARGET`` as curl would, with a real
    terminal as the controlling tty, wait for ``prompt`` and type
    ``password`` with a correction, then the same for each (prompt, text) of
    ``then``; ``last`` ends the script's final line. A macOS window would
    answer, but only with ``extra_env`` telling the script to skip windows;
    else there is no window program."""
    box = _sandbox(tmp_path, ssh_exit, **extra_env)
    if extra_env.get("PALAIA_KEY_TERMINAL") == "1":
        box.window("osascript", "ok:from-a-window\n", 0)
    primary, secondary = pty.openpty()

    def own_terminal() -> None:
        os.setsid()
        fcntl.ioctl(secondary, termios.TIOCSCTTY, 0)

    with SCRIPT.open("rb") as script:
        process = subprocess.Popen(
            [str(BASH), "-s", *args],
            stdin=script,
            stdout=secondary,
            stderr=secondary,
            env=box.env,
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

    stars = corrections = 0
    for asked, typed in ((prompt, password), *then):
        read_until(asked.encode())
        for char in typed[:-1] + "x\x7f" + typed[-1]:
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
    read_until(last.encode())
    returncode = process.wait(timeout=30)
    os.close(primary)
    return output.decode(errors="replace"), returncode, box


def test_without_a_window_it_says_so_and_asks_on_the_terminal(tmp_path: Path) -> None:
    password = 'pa ss"w$rd\\1'
    output, returncode, box = _run_on_a_terminal(tmp_path, password, ssh_exit=0)

    assert returncode == 0
    assert (
        "No password window can be shown here, so the password is asked in the terminal." in output
    )
    assert "\b \b" in output  # the correction took a star back
    assert "Key added. Your password was not saved." in output
    _assert_the_password_went_to_ssh_only(box, password, output)


def test_on_request_it_asks_on_the_terminal_without_trying_a_window(tmp_path: Path) -> None:
    """3c: a window opened where nobody saw it (behind the app, on a desktop
    the person cannot see); PALAIA_KEY_TERMINAL=1 asks on the terminal
    straight away, without the line that says no window can be shown."""
    password = "typed-in-the-terminal"
    output, returncode, box = _run_on_a_terminal(
        tmp_path, password, ssh_exit=0, PALAIA_KEY_TERMINAL="1"
    )

    assert returncode == 0
    assert box.started("osascript") is None
    assert "No password window" not in output
    assert "Key added. Your password was not saved." in output
    _assert_the_password_went_to_ssh_only(box, password, output)


def test_on_request_with_no_terminal_it_says_so_and_touches_nothing(tmp_path: Path) -> None:
    box = _sandbox(tmp_path, PALAIA_KEY_TERMINAL="1")
    box.window("osascript", "ok:from-a-window\n", 0)
    result = _run_without_a_terminal(box)
    assert result.returncode == 3
    assert box.started("osascript") is None
    assert "no terminal here to type the password into either" in result.stderr
    _assert_nothing_happened(box)


def test_a_failed_login_says_so_and_fails(tmp_path: Path) -> None:
    output, returncode, box = _run_on_a_terminal(tmp_path, "wrong-one", ssh_exit=255)
    assert returncode == 1
    assert "No key added. Nothing was saved." in output
    assert "Key added." not in output.replace("No key added.", "")
    assert not [p for p in box.home.rglob("*") if p.is_file() and b"wrong-one" in p.read_bytes()]


def test_a_second_run_adds_the_key_it_made_the_first_time(tmp_path: Path) -> None:
    """Rerunning after a typo (Step 6, "Permission denied") adds the same key,
    not a new one the first login never let in."""
    _run_on_a_terminal(tmp_path, "wrong-one", ssh_exit=255)
    key_pub = (tmp_path / "home" / ".palaia-setup" / "key.pub").read_text(encoding="utf-8")
    output, returncode, box = _run_on_a_terminal(tmp_path, "right-one", ssh_exit=0)
    assert returncode == 0
    assert (box.home / ".palaia-setup" / "key.pub").read_text(encoding="utf-8") == key_pub
    assert (box.capture / "stdin").read_text(encoding="utf-8") == key_pub


def test_with_no_window_and_no_terminal_it_says_so_and_touches_nothing(tmp_path: Path) -> None:
    box = _sandbox(tmp_path)
    result = _run_without_a_terminal(box)
    assert result.returncode == 3
    assert "No password window can be shown here" in result.stdout
    assert "no terminal here to type the password into either" in result.stderr
    _assert_nothing_happened(box)


@pytest.mark.parametrize("target", ["", "198.51.100.7", "-oProxyCommand=x@host", "@host"])
def test_it_needs_a_user_and_an_address(tmp_path: Path, target: str) -> None:
    """The usage line is for whoever typed the line wrong, an assistant
    mostly: it stays English on a German computer too."""
    box = _sandbox(tmp_path, LANG="de_DE.UTF-8")
    box.window("osascript", "ok:never-asked\n", 0)
    with SCRIPT.open("rb") as script:
        result = subprocess.run(
            [str(BASH), "-s", "--", target],
            stdin=script,
            capture_output=True,
            text=True,
            env=box.env,
            timeout=30,
            start_new_session=True,
        )
    assert result.returncode == 2
    assert result.stderr == USAGE
    assert box.started("osascript") is None
    _assert_nothing_happened(box)


# --- the computer's language (#700) ----------------------------------------
#
# The window's own buttons are the system's (macOS "Abbrechen"/"OK", GTK and
# Qt on Linux) and follow the language the computer is set to; the text above
# them, the WinForms buttons palaia draws itself, the terminal prompt and
# every line after the window follow the same setting: German for de, de-*
# and de_*, English for anything else.


def test_a_mac_set_to_german_shows_the_window_and_every_line_in_german(tmp_path: Path) -> None:
    """macOS: the first of the preferred languages decides, as it does for
    the dialog's buttons, even where the shell's LANG says English."""
    password = "auf deutsch ä"
    box = _sandbox(tmp_path, LANG="en_US.UTF-8")
    box.program("defaults", APPLE_GERMAN, 0)
    box.window("osascript", f"ok:{password}\n", 0)

    result = _run_without_a_terminal(box)

    assert result.returncode == 0, result.stdout + result.stderr
    assert box.started("defaults") == ["read", "NSGlobalDomain", "AppleLanguages"]
    args = box.started("osascript")
    assert args is not None
    assert args[-2] == DE_WINDOW
    assert 'with title "palaia"' in "\n".join(args)
    assert result.stdout == DE_ADDED + "\n"
    assert result.stderr == ""
    _assert_the_password_went_to_ssh_only(box, password, result.stdout + result.stderr)


@pytest.mark.parametrize(
    ("languages", "german"),
    [
        ('(\n    "de-DE",\n    "en-DE"\n)\n', True),
        ("(\n    de,\n    en\n)\n", True),  # plain letters come unquoted
        ('("de-AT", en)\n', True),  # the same list on one line
        ('(\n    "de-CH"\n)\n', True),
        ('(\n    "en-DE",\n    "de-DE"\n)\n', False),  # German second: English buttons
        ("(\n    en,\n    de\n)\n", False),
        ('(\n    "fr-FR",\n    "de-DE"\n)\n', False),
        ('(\n    "zh-Hans-DE"\n)\n', False),
    ],
)
def test_on_a_mac_the_first_preferred_language_decides(
    tmp_path: Path, languages: str, german: bool
) -> None:
    """``defaults`` prints the list as an old-style property list; only its
    first entry counts, whatever LANG says."""
    box = _sandbox(tmp_path, LANG="en_US.UTF-8" if german else "de_DE.UTF-8")
    box.program("defaults", languages, 0)
    box.window("osascript", "cancel:\n", 0)

    result = _run_without_a_terminal(box)

    assert result.returncode == 1
    args = box.started("osascript")
    assert args is not None
    assert args[-2] == (DE_WINDOW if german else EN_WINDOW)
    assert result.stdout == (DE_NO_PASSWORD if german else EN_NO_PASSWORD) + "\n"


@pytest.mark.parametrize(("out", "rc"), [("", 1), ("(\n)\n", 0)])
def test_a_mac_without_a_language_list_follows_lang(tmp_path: Path, out: str, rc: int) -> None:
    """No AppleLanguages, or an empty one: the shell's LANG decides."""
    box = _sandbox(tmp_path, LANG="de_DE.UTF-8")
    box.program("defaults", out, rc)
    box.window("osascript", "cancel:\n", 0)

    result = _run_without_a_terminal(box)

    assert result.returncode == 1
    args = box.started("osascript")
    assert args is not None
    assert args[-2] == DE_WINDOW
    assert result.stdout == DE_NO_PASSWORD + "\n"


def test_a_failed_login_on_a_german_computer_says_so_in_german(tmp_path: Path) -> None:
    box = _sandbox(tmp_path, ssh_exit=255)
    box.program("defaults", APPLE_GERMAN, 0)
    box.window("osascript", "ok:wrong-one\n", 0)

    result = _run_without_a_terminal(box)

    assert result.returncode == 1
    assert result.stdout == DE_NOT_ADDED + "\n"


def test_windows_shows_the_window_in_its_display_language(tmp_path: Path) -> None:
    """The window's PowerShell reads the display language itself (no second
    PowerShell start), picks the text and its own Cancel button by it, and
    names the language in its answer; the lines after the window follow
    it, not the shell's LANG."""
    password = "Grüße"
    encoded = base64.b64encode(password.encode("utf-8")).decode("ascii")
    box = _sandbox(tmp_path, LANG="en_US.UTF-8")
    box.window("powershell.exe", f"de:ok:{encoded}\r\n", 0)

    result = _run_without_a_terminal(box)

    assert result.returncode == 0, result.stdout + result.stderr
    assert result.stdout == DE_ADDED + "\n"
    args = box.started("powershell.exe")
    assert args is not None
    command = "\n".join(args[3:])
    assert "Get-UICulture" in command
    assert "'Abbrechen'" in command and "'Cancel'" in command
    assert "/" not in command and '"' not in command
    # Both texts arrive as Base64 of their UTF-8, so no code page on the way
    # changes an umlaut; PowerShell shows the one for its language.
    env = box.started_env("powershell.exe")
    assert _decoded(env["PALAIA_KEY_TEXT_DE"]) == DE_WINDOW
    assert _decoded(env["PALAIA_KEY_TEXT_EN"]) == EN_WINDOW
    _assert_the_password_went_to_ssh_only(box, password, result.stdout + result.stderr)


def test_windows_display_language_wins_over_the_shells(tmp_path: Path) -> None:
    box = _sandbox(tmp_path, LANG="de_DE.UTF-8")
    box.window("powershell.exe", "en:cancel:\r\n", 0)

    result = _run_without_a_terminal(box)

    assert result.returncode == 1
    assert result.stdout == EN_NO_PASSWORD + "\n"


def test_windows_without_a_display_language_follows_lang(tmp_path: Path) -> None:
    """A PowerShell that could tell neither its language nor show a window
    leaves the shell's LANG to decide the lines that follow."""
    box = _sandbox(tmp_path, LANG="de_DE.UTF-8")
    box.window("powershell.exe", ":none:\r\n", 0)

    result = _run_without_a_terminal(box)

    assert result.returncode == 3
    assert result.stdout == DE_NO_WINDOW + "\n"
    assert result.stderr == DE_NO_TERMINAL + "\n"
    _assert_nothing_happened(box)


@pytest.mark.parametrize(
    ("env", "german"),
    [
        ({"LANG": "de_DE.UTF-8"}, True),
        ({"LANG": "de_AT.UTF-8"}, True),
        ({"LANG": "de_DE@euro"}, True),
        ({"LANG": "en_US.UTF-8"}, False),
        ({}, False),
        ({"LANG": "C.UTF-8"}, False),
        # POSIX order: LC_ALL, then LC_MESSAGES, then LANG; empty counts as unset.
        ({"LC_ALL": "en_US.UTF-8", "LANG": "de_DE.UTF-8"}, False),
        ({"LC_ALL": "de_DE.UTF-8", "LC_MESSAGES": "en_US.UTF-8"}, True),
        ({"LC_MESSAGES": "de_DE.UTF-8", "LANG": "en_US.UTF-8"}, True),
        ({"LC_ALL": "", "LANG": "de_DE.UTF-8"}, True),
        # gettext reads LANGUAGE first, its first entry, except in the C locale.
        ({"LANGUAGE": "de_DE:en", "LANG": "en_US.UTF-8"}, True),
        ({"LANGUAGE": "en_US:de", "LANG": "de_DE.UTF-8"}, False),
        ({"LANGUAGE": "de", "LANG": "C"}, False),
        ({"LANGUAGE": "de", "LANG": "C.UTF-8"}, False),
        ({"LANGUAGE": "de"}, False),
    ],
)
def test_a_linux_desktop_follows_the_language_its_programs_use(
    tmp_path: Path, env: dict[str, str], german: bool
) -> None:
    box = _sandbox(tmp_path, DISPLAY=":0", **env)
    box.window("zenity", "", 1)

    result = _run_without_a_terminal(box)

    assert result.returncode == 1
    args = box.started("zenity")
    assert args is not None
    title = "palaia: Server-Passwort für" if german else "palaia: server password for"
    assert f"--title={title} {TARGET}" in args
    assert result.stdout == (DE_NO_PASSWORD if german else EN_NO_PASSWORD) + "\n"


def test_kdialog_shows_the_german_text(tmp_path: Path) -> None:
    box = _sandbox(tmp_path, DISPLAY=":0", LANG="de_DE.UTF-8")
    box.window("kdialog", "kde-pass\n", 0)

    result = _run_without_a_terminal(box)

    assert result.returncode == 0, result.stdout + result.stderr
    args = box.started("kdialog")
    assert args is not None
    assert args == ["--title", "palaia", "--password", DE_WINDOW]
    assert result.stdout == DE_ADDED + "\n"


def test_the_terminal_asks_in_german_on_a_german_computer(tmp_path: Path) -> None:
    password = "im-terminal"
    output, returncode, box = _run_on_a_terminal(
        tmp_path,
        password,
        ssh_exit=0,
        prompt=f"Server-Passwort für {TARGET}: ",
        last="gespeichert.",
        LANG="de_DE.UTF-8",
    )

    assert returncode == 0
    assert DE_NO_WINDOW in output
    assert DE_ADDED in output
    assert "password" not in output and "Key added" not in output
    _assert_the_password_went_to_ssh_only(box, password, output)


def test_with_no_window_and_no_terminal_it_says_so_in_german(tmp_path: Path) -> None:
    box = _sandbox(tmp_path, LANG="de_DE.UTF-8")

    result = _run_without_a_terminal(box)

    assert result.returncode == 3
    assert result.stdout == DE_NO_WINDOW + "\n"
    assert result.stderr == DE_NO_TERMINAL + "\n"
    _assert_nothing_happened(box)


# --- the person's own password (#823) -----------------------------------------


def _set_password(box: Sandbox, *extra: str) -> subprocess.CompletedProcess[str]:
    return _run_without_a_terminal(box, (TARGET, "--password", NEW_USER, *extra))


def _assert_the_password_went_to_chpasswd_only(box: Sandbox, password: str, output: str) -> None:
    """ssh got "<name>:<password>" on stdin, logged in without a password
    prompt, and ran the fixed command; the password is in no command line,
    no output, no environment variable and no file in the home folder."""
    args = box.started("ssh")
    assert args is not None
    assert args[-2:] == [TARGET, PW_REMOTE]
    assert "BatchMode=yes" in args
    assert (box.capture / "stdin").read_text(encoding="utf-8") == f"{NEW_USER}:{password}\n"
    for started in box.capture.glob("*.args*"):
        assert password not in started.read_text(encoding="utf-8"), started.name
    assert not [name for name, value in box.started_env("ssh").items() if password in value]
    assert password not in output
    saved = [p for p in box.home.rglob("*") if p.is_file() and password.encode() in p.read_bytes()]
    assert saved == [], saved


def test_password_asks_twice_and_hands_it_to_chpasswd(tmp_path: Path) -> None:
    password = 'Grüße 1/2"x$y'
    box = _sandbox(tmp_path, DISPLAY=":0")
    box.answers("zenity", f"{password}\n", f"{password}\n")

    result = _set_password(box)

    assert result.returncode == 0, result.stdout + result.stderr
    assert result.stdout == EN_PW_SET + "\n"
    first, again = box.starts("zenity")
    assert f"--title={EN_PW_TITLE}" in first and "--password" in first
    assert f"--title={EN_AGAIN_TITLE}" in again
    _assert_the_password_went_to_chpasswd_only(box, password, result.stdout + result.stderr)
    # No setup key on this computer: ssh logs in with the computer's own keys.
    args = box.started("ssh")
    assert args is not None and "-i" not in args
    assert not (box.home / ".palaia-setup").exists()


def test_password_logs_in_with_the_setup_key_when_there_is_one(tmp_path: Path) -> None:
    box = _sandbox(tmp_path)
    key = box.home / ".palaia-setup" / "key"
    key.parent.mkdir()
    key.write_text("stand-in\n", encoding="utf-8")
    box.answers("osascript", "ok:long-enough\n", "ok:long-enough\n")

    result = _set_password(box)

    assert result.returncode == 0, result.stdout + result.stderr
    first, again = box.starts("osascript")
    assert first[-2] == EN_PW_WINDOW
    assert again[-2] == EN_AGAIN_WINDOW
    ssh_args = box.started("ssh")
    assert ssh_args is not None
    assert ssh_args[ssh_args.index("-i") + 1] == str(key)
    _assert_the_password_went_to_chpasswd_only(box, "long-enough", result.stdout)


@pytest.mark.parametrize(
    ("second", "line"),
    [
        (
            "ok:different-one\n",
            "The two passwords differ, so nothing was changed. Run this line again.",
        ),
        ("cancel:\n", "No password was given, so nothing was changed."),
    ],
)
def test_password_changes_nothing_unless_both_entries_match(
    tmp_path: Path, second: str, line: str
) -> None:
    box = _sandbox(tmp_path)
    box.answers("osascript", "ok:long-enough\n", second)

    result = _set_password(box)

    assert result.returncode == 1
    assert result.stdout == line + "\n"
    assert box.started("ssh") is None
    assert "long-enough" not in result.stdout + result.stderr


def test_password_shorter_than_eight_characters_changes_nothing(tmp_path: Path) -> None:
    box = _sandbox(tmp_path)
    box.answers("osascript", "ok:seven7\n", "ok:seven7\n")

    result = _set_password(box)

    assert result.returncode == 1
    assert result.stdout == (
        "The password has fewer than 8 characters, so nothing was changed. Run this line again.\n"
    )
    assert box.started("ssh") is None


def test_password_cancelled_at_the_first_window_changes_nothing(tmp_path: Path) -> None:
    box = _sandbox(tmp_path)
    box.answers("osascript", "cancel:\n")

    result = _set_password(box)

    assert result.returncode == 1
    assert result.stdout == "No password was given, so nothing was changed.\n"
    assert len(box.starts("osascript")) == 1
    assert box.started("ssh") is None


def test_password_refused_by_the_server_says_so(tmp_path: Path) -> None:
    """The login failed, or the server refused: the name is not the account
    palaia made there (the command exits non-zero), or sudo wants a password."""
    box = _sandbox(tmp_path, ssh_exit=1)
    box.answers("osascript", "ok:long-enough\n", "ok:long-enough\n")

    result = _set_password(box)

    assert result.returncode == 1
    assert result.stdout == (
        "The password was not set: the login or the server refused it. Nothing was changed.\n"
    )


@pytest.mark.parametrize(
    "extra",
    [
        ("--password",),
        ("--password", "root"),
        ("--password", "Anna"),
        ("--password", "1anna"),
        ("--password", "an na"),
        ("--password", "anna;id"),
        ("--password", "a" * 33),
        ("--password", "anna", "more"),
        ("--other", "anna"),
    ],
)
def test_password_needs_one_plain_account_name(tmp_path: Path, extra: tuple[str, ...]) -> None:
    box = _sandbox(tmp_path)
    box.answers("osascript", "ok:never-asked\n")

    result = _run_without_a_terminal(box, (TARGET, *extra))

    assert result.returncode == 2
    assert result.stderr == USAGE
    assert box.starts("osascript") == []
    _assert_nothing_happened(box)


def test_password_on_the_terminal_asks_both_times_there(tmp_path: Path) -> None:
    """No window: the first entry says so once and asks on the terminal; the
    repeat asks there too, without trying a window again."""
    password = "typed twice"
    output, returncode, box = _run_on_a_terminal(
        tmp_path,
        password,
        ssh_exit=0,
        prompt=f"New password for {NEW_USER}: ",
        last="save it.",
        args=(TARGET, "--password", NEW_USER),
        then=(("Again: ", password),),
    )

    assert returncode == 0, output
    assert output.count("No password window can be shown here") == 1
    assert EN_PW_SET in output
    _assert_the_password_went_to_chpasswd_only(box, password, output)


def test_password_speaks_german_on_a_german_computer(tmp_path: Path) -> None:
    box = _sandbox(tmp_path, DISPLAY=":0", LANG="de_DE.UTF-8")
    box.answers("zenity", "lang-genug\n", "lang-genug\n")

    result = _set_password(box)

    assert result.returncode == 0, result.stdout + result.stderr
    first, again = box.starts("zenity")
    assert f"--title=palaia: neues Passwort für {NEW_USER}" in first
    assert f"--title=palaia: das Passwort für {NEW_USER} noch einmal" in again
    assert result.stdout == DE_PW_SET + "\n"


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
