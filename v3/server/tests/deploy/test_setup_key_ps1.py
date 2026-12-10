"""``v3/deploy/setup-key.ps1`` (issue #720): the key step on PowerShell hosts.

Windows computers whose shell is PowerShell (Codex's default shell there, the
Claude app's Code tab without Git for Windows) cannot run setup-key.sh. They
get the same step as a PowerShell script, run with the one line at its top
(``RUN_LINE``): TLS 1.2 for Windows PowerShell 5.1, then
``& ([scriptblock]::Create((irm https://get.palaia.ai/key.ps1))) <user>@<address>``.
It shows the same palaia password window as setup-key.sh on Windows, uses
the password once to add the setup key, and saves it nowhere.

These tests run the script in a real PowerShell 7 (``pwsh``; GitHub's
ubuntu runners have it, so CI runs them) the way that line does, as a
script block with the target as its argument, against stand-ins for ``ssh``
and for the window's ``powershell.exe``, in a throwaway home with a PATH that
holds nothing else. WinForms and Windows' own ssh do not exist here: the
stand-in answers as the window would after the person clicked, and the
Windows-only parts (the window code, the askpass command Windows' ssh runs)
are pinned by what can be checked on any machine. Whether the window appears
and Windows' ssh takes the password is the owner's test on Windows.
"""

from __future__ import annotations

import base64
import fcntl
import http.server
import os
import pty
import re
import select
import shutil
import subprocess
import termios
import threading
import time
from collections.abc import Iterator
from dataclasses import dataclass
from pathlib import Path

import pytest

DEPLOY_ROOT = Path(__file__).resolve().parents[3] / "deploy"
SCRIPT = DEPLOY_ROOT / "setup-key.ps1"
SH_SCRIPT = DEPLOY_ROOT / "setup-key.sh"
TARGET = "root@198.51.100.7"
PWSH = shutil.which("pwsh")
RUN_LINE = (
    "[Net.ServicePointManager]::SecurityProtocol = [Net.ServicePointManager]::SecurityProtocol"
    " -bor [Net.SecurityProtocolType]::Tls12;"
    " & ([scriptblock]::Create((irm https://get.palaia.ai/key.ps1))) <user>@<address>"
)

#: What the person reads (#700); setup-key.sh's texts, word for word.
EN_WINDOW = (
    f"Server password for {TARGET}. palaia uses it once to add a setup key and does not save it."
)
DE_WINDOW = (
    f"Server-Passwort für {TARGET}. palaia nutzt es einmal für einen Setup-Schlüssel "
    "und speichert es nicht."
)
EN_ADDED = "Key added. Your password was not saved."
DE_ADDED = "Der Schlüssel wurde hinzugefügt. Dein Passwort wurde nicht gespeichert."
EN_NOT_ADDED = "No key added. Nothing was saved."
DE_NOT_ADDED = "Kein Schlüssel hinzugefügt. Es wurde nichts gespeichert."
EN_NO_PASSWORD = "No password was given, so no key was added. Nothing was saved."
DE_NO_PASSWORD = (
    "Kein Passwort eingegeben, also kein Schlüssel hinzugefügt. Es wurde nichts gespeichert."
)
EN_NO_WINDOW = "No password window can be shown here, so the password is asked in the terminal."
DE_NO_WINDOW = (
    "Hier kann kein Passwortfenster angezeigt werden, also wird das Passwort im Terminal abgefragt."
)
EN_NO_TERMINAL = (
    "There is no terminal here to type the password into either. Run this line in a terminal."
)
DE_NO_TERMINAL = (
    "Hier gibt es auch kein Terminal, in das du das Passwort eingeben kannst. "
    "Führ diese Zeile in einem Terminal aus."
)
#: Only here: Windows can lack ssh (the optional feature "OpenSSH Client").
EN_NO_SSH = "This computer has no ssh, so no key was added. Nothing was saved."
DE_NO_SSH = (
    "Auf diesem Computer gibt es kein ssh, also wurde kein Schlüssel hinzugefügt. "
    "Es wurde nichts gespeichert."
)
USAGE = f"Usage: {RUN_LINE}\n"

#: The real programs the script and the stand-ins use; nothing else of the
#: machine running the tests is on the sandbox's PATH.
_TOOLS = ("ssh-keygen", "cat", "env")

_FAKE_SSH = """#!/bin/sh
# Stands in for ssh: records how the password and the key would reach it.
printf '%s\\n' "$@" > "$CAPTURE/ssh.args"
env > "$CAPTURE/ssh.env"
printf '%s' "$SSH_ASKPASS_REQUIRE" > "$CAPTURE/require"
"$SSH_ASKPASS" "root@198.51.100.7's password: " > "$CAPTURE/askpass"
cat > "$CAPTURE/stdin"
exit "${FAKE_SSH_EXIT:-0}"
"""

#: Stands in for the window's powershell.exe: records how it was started,
#: then prints what the test put in ``<name>.out`` and exits with
#: ``<name>.rc``, as the window would after the person clicked.
_FAKE_PROGRAM = """#!/bin/sh
name=${0##*/}
printf '%s\\n' "$@" > "$CAPTURE/$name.args"
env > "$CAPTURE/$name.env"
cat "$CAPTURE/$name.out" 2>/dev/null
exit "$(cat "$CAPTURE/$name.rc")"
"""

#: Runs the script as the run line does: a script block made from its text,
#: the target as its argument (none when KEY_TARGET is unset), then the
#: status it leaves in $LASTEXITCODE as pwsh's exit code.
_RUN = (
    "$targets = @(); if (Test-Path env:KEY_TARGET) { $targets = @($env:KEY_TARGET) }; "
    "& ([scriptblock]::Create([IO.File]::ReadAllText($env:KEY_SCRIPT))) @targets; "
    "exit $LASTEXITCODE"
)

needs_pwsh = pytest.mark.skipif(
    PWSH is None or any(shutil.which(tool) is None for tool in _TOOLS),
    reason=f"needs pwsh (PowerShell 7) and {', '.join(_TOOLS)}",
)


@dataclass
class Sandbox:
    env: dict[str, str]
    home: Path
    capture: Path
    bin: Path

    def window(self, out: str, rc: int = 0) -> None:
        """Make powershell.exe a window that answers ``out`` and exits ``rc``."""
        program = self.bin / "powershell.exe"
        program.write_text(_FAKE_PROGRAM, encoding="utf-8")
        program.chmod(0o755)
        (self.capture / "powershell.exe.out").write_text(out, encoding="utf-8")
        (self.capture / "powershell.exe.rc").write_text(str(rc), encoding="utf-8")

    def started(self, name: str) -> list[str] | None:
        """The arguments ``name`` was started with, or None if it never was."""
        args = self.capture / f"{name}.args"
        return args.read_text(encoding="utf-8").splitlines() if args.exists() else None

    def started_env(self, name: str) -> dict[str, str]:
        lines = (self.capture / f"{name}.env").read_text(encoding="utf-8").splitlines()
        return dict(line.split("=", 1) for line in lines if "=" in line)


def _sandbox(tmp_path: Path, ssh_exit: int = 0, *, ssh: bool = True, **extra: str) -> Sandbox:
    home, capture = tmp_path / "home", tmp_path / "capture"
    fake_bin, tools = tmp_path / "bin", tmp_path / "tools"
    for directory in (home, capture, fake_bin, tools):
        directory.mkdir(exist_ok=True)
    for tool in _TOOLS:
        link = tools / tool
        if not link.exists():
            link.symlink_to(shutil.which(tool) or tool)
    if ssh:
        (fake_bin / "ssh").write_text(_FAKE_SSH, encoding="utf-8")
        (fake_bin / "ssh").chmod(0o755)
    else:
        (tools / "ssh-keygen").unlink()
    env = {
        "HOME": str(home),
        "PATH": f"{fake_bin}:{tools}",
        "CAPTURE": str(capture),
        "FAKE_SSH_EXIT": str(ssh_exit),
        "KEY_SCRIPT": str(SCRIPT),
        "POWERSHELL_TELEMETRY_OPTOUT": "1",
        "POWERSHELL_UPDATECHECK": "Off",
        **extra,
    }
    return Sandbox(env, home, capture, fake_bin)


def _run(
    box: Sandbox, target: str | None = TARGET, command: str = _RUN
) -> subprocess.CompletedProcess[str]:
    """Run the script as an assistant's shell does: no terminal, stdin empty."""
    env = dict(box.env)
    if target is not None:
        env["KEY_TARGET"] = target
    return subprocess.run(
        [str(PWSH), "-NoProfile", "-NonInteractive", "-Command", command],
        stdin=subprocess.DEVNULL,
        capture_output=True,
        encoding="utf-8",
        env=env,
        timeout=60,
        start_new_session=True,
    )


def _key_line(box: Sandbox) -> str:
    return (box.home / ".palaia-setup" / "key.pub").read_text(encoding="utf-8").strip()


def _append_command(line: str) -> str:
    """What ssh runs on the server: the setup key's line goes to the end of
    authorized_keys, after a line break when the last line lacks one (#827)."""
    return (
        "umask 077; mkdir -p .ssh && if tail -c 1 .ssh/authorized_keys 2>/dev/null | grep -q .; "
        f"then echo >> .ssh/authorized_keys; fi && echo '{line}' >> .ssh/authorized_keys"
    )


def _assert_the_password_went_to_ssh_only(box: Sandbox, password: str, output: str) -> None:
    """ssh got the password once, through its askpass helper, and the setup
    key's line in its command; the password is in no command line, no output,
    no file in the home folder, and in no environment variable but the one
    ssh's helper reads."""
    assert (box.capture / "askpass").read_bytes() == (password + "\n").encode("utf-8")
    assert (box.capture / "require").read_text(encoding="utf-8") == "force"
    line = _key_line(box)
    assert re.fullmatch(r"ssh-ed25519 [A-Za-z0-9+/]+=* palaia-setup", line), line
    args = box.started("ssh")
    assert args is not None
    assert args[-2:] == [TARGET, _append_command(line)]
    assert "PreferredAuthentications=password,keyboard-interactive" in args
    # The key is in the command, so ssh's stdin (which its helper inherits)
    # carries nothing.
    assert (box.capture / "stdin").read_text(encoding="utf-8") == ""
    for started in box.capture.glob("*.args"):
        assert password not in started.read_text(encoding="utf-8"), started.name
    ssh_env = box.started_env("ssh")
    assert [name for name, value in ssh_env.items() if password in value] == ["SETUP_PW"]
    assert ssh_env["SSH_ASKPASS"] == str(box.home / ".palaia-setup" / "askpass")
    # Windows 10's ssh (7.7p1, 8.1p1) uses the helper only with DISPLAY set.
    assert ssh_env["DISPLAY"]
    assert password not in output
    saved = [p for p in box.home.rglob("*") if p.is_file() and password.encode() in p.read_bytes()]
    assert saved == [], saved
    for path in (box.home / ".palaia-setup", box.home / ".palaia-setup" / "askpass"):
        assert oct(path.stat().st_mode & 0o777) == "0o700", path


def _assert_nothing_happened(box: Sandbox) -> None:
    assert not (box.home / ".palaia-setup").exists()
    assert box.started("ssh") is None


def _decoded(value: str) -> str:
    return base64.b64decode(value, validate=True).decode("utf-8")


def _encoded(password: str) -> str:
    return base64.b64encode(password.encode("utf-8")).decode("ascii")


def _sh_window_code() -> str:
    """The Windows window code of setup-key.sh, between its heredoc markers."""
    text = SH_SCRIPT.read_text(encoding="utf-8")
    return text.split("<<'POWERSHELL'\n", 1)[1].split("\nPOWERSHELL\n", 1)[0]


# --- the window ---------------------------------------------------------------


@needs_pwsh
def test_asks_in_the_palaia_window_and_hands_the_password_to_ssh_only(tmp_path: Path) -> None:
    password = "Grüße 1/2\"x$y`z' ok"
    box = _sandbox(tmp_path)
    box.window(f"en:ok:{_encoded(password)}\r\n")

    result = _run(box)

    assert result.returncode == 0, result.stdout + result.stderr
    assert result.stdout == EN_ADDED + "\n"
    assert result.stderr == ""
    args = box.started("powershell.exe")
    assert args is not None
    # Windows PowerShell 5.1 shows setup-key.sh's own window, in a process of
    # its own; the texts and the timeout come in as its environment.
    assert args[:3] == ["-NoProfile", "-NoLogo", "-Command"]
    assert "\n".join(args[3:]) == _sh_window_code()
    env = box.started_env("powershell.exe")
    assert _decoded(env["PALAIA_KEY_TEXT_EN"]) == EN_WINDOW
    assert _decoded(env["PALAIA_KEY_TEXT_DE"]) == DE_WINDOW
    assert env["PALAIA_KEY_SECONDS"] == "300"
    _assert_the_password_went_to_ssh_only(box, password, result.stdout + result.stderr)


def test_the_window_is_setup_key_sh_s_window() -> None:
    """One window for both scripts: the owner's test of one holds for the
    other, and a change to one shows up here until the other follows."""
    text = SCRIPT.read_text(encoding="ascii")
    here_string = text.split("$WindowScript = @'\n", 1)[1].split("\n'@\n", 1)[0]
    assert here_string == _sh_window_code()


@needs_pwsh
@pytest.mark.parametrize(("answer", "why"), [("en:cancel:", "Cancel or timeout"), ("en:ok:", "")])
def test_cancel_or_an_empty_password_stops_cleanly(tmp_path: Path, answer: str, why: str) -> None:
    """The window answers cancel on Cancel, on closing it and when its own
    timer ran out; an empty field adds no key either."""
    box = _sandbox(tmp_path)
    box.window(answer)

    result = _run(box)

    assert result.returncode == 1, why
    assert result.stdout == EN_NO_PASSWORD + "\n"
    _assert_nothing_happened(box)


@needs_pwsh
@pytest.mark.parametrize(
    ("out", "rc", "make"),
    [
        (":none:", 0, True),  # no WinForms, no desktop: the window says so
        ("en:none:", 0, True),
        ("", 1, True),  # Windows PowerShell could not even start the window
        ("en:ok:not base64!", 0, True),
        ("", 0, False),  # no powershell.exe at all
    ],
)
def test_without_a_window_and_a_terminal_it_says_so_and_touches_nothing(
    tmp_path: Path, out: str, rc: int, make: bool
) -> None:
    box = _sandbox(tmp_path)
    if make:
        box.window(out, rc)

    result = _run(box)

    assert result.returncode == 3
    assert result.stdout == EN_NO_WINDOW + "\n"
    assert result.stderr == EN_NO_TERMINAL + "\n"
    _assert_nothing_happened(box)


@needs_pwsh
def test_a_failed_login_says_so_and_fails(tmp_path: Path) -> None:
    box = _sandbox(tmp_path, ssh_exit=255)
    box.window(f"en:ok:{_encoded('wrong-one')}")

    result = _run(box)

    assert result.returncode == 1
    assert result.stdout == EN_NOT_ADDED + "\n"
    assert not [p for p in box.home.rglob("*") if p.is_file() and b"wrong-one" in p.read_bytes()]


#: A key the provider put on the server, before the setup key comes.
PROVIDER_KEY = (
    "ssh-ed25519 AAAAC3NzaC1lZDI1NTE5AAAAIProviderOwnKeyProviderOwnKeyProvide provider@console"
)


@needs_pwsh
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
    neither (#827). The command ssh got runs here as the server's login shell
    would run it; anything else in the file stays byte for byte."""
    box = _sandbox(tmp_path)
    box.window(f"en:ok:{_encoded('pw')}")
    result = _run(box)
    assert result.returncode == 0, result.stdout + result.stderr
    args = box.started("ssh")
    assert args is not None
    line = _key_line(box)
    home = tmp_path / "server-home"
    home.mkdir()
    keys = home / ".ssh" / "authorized_keys"
    if before is not None:
        keys.parent.mkdir()
        keys.write_bytes(before)

    subprocess.run(
        [shutil.which("sh") or "sh", "-c", args[-1]],
        cwd=home,
        env={"PATH": os.environ.get("PATH", "/usr/bin:/bin"), "HOME": str(home)},
        capture_output=True,
        timeout=30,
        check=True,
    )

    after = keys.read_bytes()
    if before:
        kept = before if before.endswith(b"\n") else before + b"\n"
        assert after == kept + (line + "\n").encode()
        assert after.decode().splitlines() == [PROVIDER_KEY, line]
    else:
        assert after == (line + "\n").encode()


@needs_pwsh
def test_a_second_run_adds_the_key_it_made_the_first_time(tmp_path: Path) -> None:
    """Rerunning after a typo adds the same key, not a new one the first
    login never let in."""
    box = _sandbox(tmp_path, ssh_exit=255)
    box.window(f"en:ok:{_encoded('wrong-one')}")
    assert _run(box).returncode == 1
    line = _key_line(box)

    box.env["FAKE_SSH_EXIT"] = "0"
    box.window(f"en:ok:{_encoded('right-one')}")
    result = _run(box)

    assert result.returncode == 0, result.stdout + result.stderr
    assert _key_line(box) == line
    assert (box.started("ssh") or [])[-1].endswith(f"echo '{line}' >> .ssh/authorized_keys")


@needs_pwsh
def test_without_ssh_it_says_so_before_asking(tmp_path: Path) -> None:
    """Windows can lack the optional feature "OpenSSH Client": the person
    learns that before typing a password, not after."""
    box = _sandbox(tmp_path, ssh=False, LANG="de_DE.UTF-8")
    box.window(f"de:ok:{_encoded('never-asked')}")

    result = _run(box)

    assert result.returncode == 1
    assert result.stdout == DE_NO_SSH + "\n"
    assert box.started("powershell.exe") is None
    _assert_nothing_happened(box)


@needs_pwsh
@pytest.mark.parametrize("target", [None, "", "198.51.100.7", "-oProxyCommand=x@host", "@host"])
def test_it_needs_a_user_and_an_address(tmp_path: Path, target: str | None) -> None:
    """The usage line is for whoever typed the line wrong, an assistant
    mostly: it stays English on a German computer too."""
    box = _sandbox(tmp_path, LANG="de_DE.UTF-8")
    box.window(f"de:ok:{_encoded('never-asked')}")

    result = _run(box, target)

    assert result.returncode == 2
    assert result.stdout == ""
    assert result.stderr == USAGE
    assert box.started("powershell.exe") is None
    _assert_nothing_happened(box)


@needs_pwsh
def test_the_password_stays_out_of_the_callers_powershell(tmp_path: Path) -> None:
    """The run line runs inside the caller's PowerShell, which lives on
    (an interactive window, a terminal pane): afterwards the password is in
    none of its environment variables, none of its variables and not in its
    history, and the script's own functions are gone with its scope."""
    password = "stays-out-of-the-session"
    box = _sandbox(tmp_path)
    box.window(f"en:ok:{_encoded(password)}")
    after = box.capture / "after.txt"
    command = _RUN.replace(
        "exit $LASTEXITCODE",
        "$code = $LASTEXITCODE; "
        "& { Get-ChildItem env: | ForEach-Object { $_.Name + '=' + $_.Value }; "
        "Get-Variable | ForEach-Object { $_.Name + '=' + ($_.Value | Out-String) }; "
        "Get-History | ForEach-Object { $_.CommandLine }; "
        "Get-Command -CommandType Function | ForEach-Object { $_.Name } } "
        "| Out-File -LiteralPath (Join-Path $env:CAPTURE 'after.txt'); exit $code",
    )

    result = _run(box, command=command)

    assert result.returncode == 0, result.stdout + result.stderr
    state = after.read_text(encoding="utf-8")
    assert "KEY_SCRIPT=" in state and "TabExpansion2" in state  # the dump itself worked
    assert password not in state
    assert "SETUP_PW" not in state and "Invoke-KeyStep" not in state
    _assert_the_password_went_to_ssh_only(box, password, result.stdout + result.stderr)


@needs_pwsh
def test_the_run_line_itself_works(tmp_path: Path) -> None:
    """The line the script documents at its top, ``irm`` and all, against the
    file served as text/plain without a charset; only the address is a local
    one."""
    body = SCRIPT.read_bytes()
    documented = body.decode("ascii").splitlines()[3].removeprefix("#").strip()
    assert documented.endswith(" <user>@<address>"), documented

    class Handler(http.server.BaseHTTPRequestHandler):
        def do_GET(self) -> None:  # noqa: N802 - http.server's name
            self.send_response(200)
            self.send_header("Content-Type", "text/plain")
            self.send_header("Content-Length", str(len(body)))
            self.end_headers()
            self.wfile.write(body)

        def log_message(self, format: str, *args: object) -> None:  # noqa: A002
            pass

    server = http.server.ThreadingHTTPServer(("127.0.0.1", 0), Handler)
    thread = threading.Thread(target=server.serve_forever, daemon=True)
    thread.start()
    try:
        url = f"http://127.0.0.1:{server.server_address[1]}/key.ps1"
        password = "über-irm"
        box = _sandbox(tmp_path)
        box.window(f"en:ok:{_encoded(password)}")
        line = documented.replace("https://get.palaia.ai/key.ps1", url)
        line = line.replace("<user>@<address>", TARGET)

        result = _run(box, command=f"{line}; exit $LASTEXITCODE")
    finally:
        server.shutdown()
        server.server_close()

    assert result.returncode == 0, result.stdout + result.stderr
    assert result.stdout == EN_ADDED + "\n"
    _assert_the_password_went_to_ssh_only(box, password, result.stdout + result.stderr)


# --- the computer's language (#700) -------------------------------------------


@needs_pwsh
def test_a_german_computer_shows_every_line_in_german(tmp_path: Path) -> None:
    password = "auf deutsch ä"
    box = _sandbox(tmp_path, LANG="de_DE.UTF-8")
    box.window(f"de:ok:{_encoded(password)}")

    result = _run(box)

    assert result.returncode == 0, result.stdout + result.stderr
    assert result.stdout == DE_ADDED + "\n"
    _assert_the_password_went_to_ssh_only(box, password, result.stdout + result.stderr)


@needs_pwsh
@pytest.mark.parametrize(
    ("env", "german"),
    [
        ({"LANG": "de_DE.UTF-8"}, True),
        ({"LANG": "de_AT.UTF-8"}, True),
        ({"LC_ALL": "de_CH.UTF-8", "LANG": "en_US.UTF-8"}, True),
        ({"LANG": "en_US.UTF-8"}, False),
        ({"LANG": "C"}, False),
        ({}, False),
    ],
)
def test_the_display_language_decides(tmp_path: Path, env: dict[str, str], german: bool) -> None:
    """Get-UICulture, the display language Windows shows its own buttons in
    (on Linux .NET reads it from LC_ALL, LC_MESSAGES or LANG)."""
    box = _sandbox(tmp_path, **env)
    box.window(":none:")

    result = _run(box)

    assert result.returncode == 3
    assert result.stdout == (DE_NO_WINDOW if german else EN_NO_WINDOW) + "\n"
    assert result.stderr == (DE_NO_TERMINAL if german else EN_NO_TERMINAL) + "\n"


@needs_pwsh
@pytest.mark.parametrize(
    ("lang", "answer", "line"),
    [
        ("de_DE.UTF-8", "en:cancel:", EN_NO_PASSWORD),
        ("en_US.UTF-8", "de:cancel:", DE_NO_PASSWORD),
    ],
)
def test_the_windows_language_wins(tmp_path: Path, lang: str, answer: str, line: str) -> None:
    """As in setup-key.sh, the lines after the window follow the language the
    window used, so they match its buttons."""
    box = _sandbox(tmp_path, LANG=lang)
    box.window(answer)

    result = _run(box)

    assert result.returncode == 1
    assert result.stdout == line + "\n"


@needs_pwsh
def test_a_failed_login_on_a_german_computer_says_so_in_german(tmp_path: Path) -> None:
    box = _sandbox(tmp_path, ssh_exit=255, LANG="de_DE.UTF-8")
    box.window(f"de:ok:{_encoded('falsch')}")

    result = _run(box)

    assert result.returncode == 1
    assert result.stdout == DE_NOT_ADDED + "\n"


def test_its_texts_are_setup_key_sh_s() -> None:
    """Every line both scripts print is the same text in both, in English and
    in German: the install guide reacts to these lines (SKILL.md, 3b)."""
    sh_texts = dict(
        re.findall(
            r"^\s+(\w\w:\w+)\) printf '([^']*)'",
            SH_SCRIPT.read_text(encoding="utf-8"),
            re.MULTILINE,
        )
    )
    ps1_texts = {
        name: value.encode("ascii").decode("unicode_escape")
        for name, value in re.findall(
            r"^\s+'(\w\w:\w+)'\s+= '([^']*)'$",
            SCRIPT.read_text(encoding="ascii"),
            re.MULTILINE,
        )
    }
    shared = sorted(set(sh_texts) & set(ps1_texts))
    assert shared == sorted(
        f"{lang}:{name}"
        for lang in ("de", "en")
        for name in (
            "window",
            "prompt",
            "no_password",
            "no_window",
            "no_terminal",
            "added",
            "not_added",
        )
    )
    for name in shared:
        assert ps1_texts[name] == sh_texts[name].replace("%s", "{0}"), name
    assert ps1_texts["en:no_ssh"] == EN_NO_SSH
    assert ps1_texts["de:no_ssh"] == DE_NO_SSH


# --- no window: the terminal ---------------------------------------------------


def _run_on_a_terminal(
    tmp_path: Path,
    password: str,
    *,
    prompt: str = f"Server password for {TARGET}: ",
    last: str = "saved.",
    window: bool = False,
    **extra: str,
) -> tuple[str, int, Sandbox]:
    """Run the script with a real terminal as its console, wait for
    ``prompt`` and type ``password`` with a correction; ``last`` ends the
    script's final line. With ``window`` a window would answer, which only
    PALAIA_KEY_TERMINAL=1 in ``extra`` keeps from being asked."""
    box = _sandbox(tmp_path, TERM="xterm", **extra)
    if window:
        box.window(f"en:ok:{_encoded('from-a-window')}")
    env = {**box.env, "KEY_TARGET": TARGET}
    primary, secondary = pty.openpty()

    def own_terminal() -> None:
        os.setsid()
        fcntl.ioctl(secondary, termios.TIOCSCTTY, 0)

    process = subprocess.Popen(
        [str(PWSH), "-NoProfile", "-NonInteractive", "-Command", _RUN],
        stdin=secondary,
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
            ready, _, _ = select.select([primary], [], [], 20)
            assert ready, f"no {marker!r} on the terminal; got {output!r}"
            try:
                chunk = os.read(primary, 1024)
            except OSError:  # the terminal closed: the script has ended
                break
            if not chunk:
                break
            output += chunk

    def wait_until_it_waits_for_a_key() -> None:
        # .NET leaves line mode only while it reads a key: a key sent in
        # between would be echoed as line input.
        deadline = time.monotonic() + 20
        while termios.tcgetattr(primary)[3] & (termios.ICANON | termios.ECHO):
            assert time.monotonic() < deadline, f"it never waited for a key; got {output!r}"
            time.sleep(0.001)

    read_until(prompt.encode())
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
    read_until(last.encode())
    returncode = process.wait(timeout=60)
    os.close(primary)
    return output.decode(errors="replace"), returncode, box


@needs_pwsh
def test_without_a_window_it_says_so_and_asks_on_the_terminal(tmp_path: Path) -> None:
    password = 'pa ss"w$rd\\1 ä'
    output, returncode, box = _run_on_a_terminal(tmp_path, password)

    assert returncode == 0
    assert EN_NO_WINDOW in output
    assert "\b \b" in output  # the correction took a star back
    assert EN_ADDED in output
    _assert_the_password_went_to_ssh_only(box, password, output)


@needs_pwsh
def test_on_request_it_asks_on_the_terminal_without_trying_a_window(tmp_path: Path) -> None:
    """3c: a window opened where nobody saw it; $env:PALAIA_KEY_TERMINAL = 1
    asks on the terminal straight away, without the no-window line."""
    password = "typed-in-the-terminal"
    output, returncode, box = _run_on_a_terminal(
        tmp_path, password, window=True, PALAIA_KEY_TERMINAL="1"
    )

    assert returncode == 0
    assert box.started("powershell.exe") is None
    assert "No password window" not in output
    assert EN_ADDED in output
    _assert_the_password_went_to_ssh_only(box, password, output)


@needs_pwsh
def test_the_terminal_asks_in_german_on_a_german_computer(tmp_path: Path) -> None:
    password = "im-terminal"
    output, returncode, box = _run_on_a_terminal(
        tmp_path,
        password,
        prompt=f"Server-Passwort für {TARGET}: ",
        last="gespeichert.",
        LANG="de_DE.UTF-8",
    )

    assert returncode == 0
    assert DE_NO_WINDOW in output
    assert DE_ADDED in output
    assert "password" not in output and "Key added" not in output
    _assert_the_password_went_to_ssh_only(box, password, output)


@needs_pwsh
def test_on_request_with_no_terminal_it_says_so_and_touches_nothing(tmp_path: Path) -> None:
    box = _sandbox(tmp_path, PALAIA_KEY_TERMINAL="1")
    box.window(f"en:ok:{_encoded('from-a-window')}")

    result = _run(box)

    assert result.returncode == 3
    assert box.started("powershell.exe") is None
    assert result.stdout == ""
    assert result.stderr == EN_NO_TERMINAL + "\n"
    _assert_nothing_happened(box)


# --- what only Windows runs, pinned here ---------------------------------------


def _with_the_scripts_functions(body: str) -> str:
    """PowerShell that defines the script's functions and texts without
    running it (everything but its last line), then runs ``body``."""
    return (
        "$lines = [IO.File]::ReadAllLines($env:KEY_SCRIPT); "
        '. ([scriptblock]::Create(($lines[0..($lines.Count - 2)]) -join "`n")); ' + body
    )


@needs_pwsh
def test_windows_ssh_runs_the_helper_as_a_command_with_the_prompt_as_data(
    tmp_path: Path,
) -> None:
    """Windows' ssh starts SSH_ASKPASS with CreateProcess and adds its prompt
    as one more argument. The command is Windows PowerShell with -File and
    the helper, so the prompt (a server's text, with keyboard-interactive)
    reaches the helper as an argument, never as code; the helper prints the
    password from SETUP_PW once, as UTF-8, and nothing else."""
    box = _sandbox(tmp_path)
    result = _run(
        box,
        command=_with_the_scripts_functions(
            "$h = Get-AskpassHelper $true 'C:\\Users\\Max Muster\\.palaia-setup' 'C:\\WINDOWS'; "
            "[IO.File]::WriteAllText((Join-Path $env:CAPTURE 'helper.ps1'), $h.Content); "
            "$h.File; $h.Command"
        ),
    )
    assert result.returncode == 0, result.stderr
    assert result.stdout.splitlines() == [
        "C:\\Users\\Max Muster\\.palaia-setup\\askpass.ps1",
        "C:\\WINDOWS\\System32\\WindowsPowerShell\\v1.0\\powershell.exe -NoProfile "
        '-NonInteractive -ExecutionPolicy Bypass -File "C:\\Users\\Max Muster\\.palaia-setup'
        '\\askpass.ps1"',
    ]

    helper = box.capture / "helper.ps1"
    assert helper.read_text(encoding="ascii").count("SETUP_PW") >= 1
    password = 'Grüße "1" & $x `y'
    pwned = box.capture / "pwned"
    prompt = f"(root@host) Password:\"; New-Item '{pwned}' & echo \"\n$(New-Item '{pwned}')"
    printed = subprocess.run(
        [str(PWSH), "-NoProfile", "-NonInteractive", "-ExecutionPolicy", "Bypass"]
        + ["-File", str(helper), prompt],
        stdin=subprocess.DEVNULL,
        capture_output=True,
        env={**box.env, "SETUP_PW": password},
        timeout=60,
    )
    assert printed.returncode == 0, printed.stderr
    assert printed.stdout == (password + "\n").encode("utf-8")
    assert not pwned.exists()


@needs_pwsh
@pytest.mark.parametrize(
    "arguments",
    [
        ["-q", "-t", "ed25519", "-N", "", "-C", "palaia-setup", "-f", "C:\\Users\\A B\\key"],
        ["plain", "with space", 'with "quotes"', "trailing\\", "trail space\\", 'back\\\\"q'],
        ["umask 077; mkdir -p .ssh && echo 'ssh-ed25519 AAAA+/= palaia-setup' >> x"],
        ["multi\nline\tscript", "", "\\\\server\\share", 'a\\"b', "ä ü"],
    ],
)
def test_arguments_reach_a_program_as_they_were(tmp_path: Path, arguments: list[str]) -> None:
    """Each program gets its arguments through one command line that it
    splits again (Windows' rules, which .NET follows on Linux too); an empty
    one survives, which Windows PowerShell 5.1 itself would drop."""
    box = _sandbox(tmp_path)
    echo = box.bin / "show-args"
    echo.write_text('#!/bin/sh\nfor a in "$@"; do printf \'%s\\0\' "$a"; done\n')
    echo.chmod(0o755)
    listed = "@(" + ", ".join("'" + a.replace("'", "''") + "'" for a in arguments) + ")"
    result = _run(
        box,
        command=_with_the_scripts_functions(
            f"$r = Invoke-Program '{echo}' {listed} -Capture; "
            "[Console]::Out.Write($r.Output); exit $r.Code"
        ),
    )
    assert result.returncode == 0, result.stderr
    assert result.stdout.split("\0")[:-1] == arguments


# --- the file itself ------------------------------------------------------------


def test_it_is_plain_ascii_and_runs_from_its_last_line() -> None:
    """irm in Windows PowerShell 5.1 reads a download that names no charset
    as ISO-8859-1, and 5.1 reads a .ps1 without a byte order mark in the
    computer's code page: in plain ASCII no letter can change. The German
    texts are \\u escapes. Everything runs from the last line."""
    data = SCRIPT.read_bytes()
    assert all(byte < 0x80 for byte in data)
    assert b"\r" not in data
    lines = data.decode("ascii").rstrip().splitlines()
    assert lines[-1] == "$global:LASTEXITCODE = Invoke-KeyStep $args"
    assert lines[3] == "#   " + RUN_LINE


def test_it_never_calls_exit() -> None:
    """The run line runs the script inside the caller's PowerShell: exit
    would close the person's window or terminal pane."""
    code = [line.split("#", 1)[0] for line in SCRIPT.read_text(encoding="ascii").splitlines()]
    assert not [line for line in code if re.search(r"(^|[\s;{])exit\b", line, re.IGNORECASE)]


@pytest.fixture(scope="module")
def analyzer() -> Iterator[None]:
    if PWSH is None:
        pytest.skip("pwsh not on PATH")
    found = subprocess.run(
        [str(PWSH), "-NoProfile", "-NonInteractive", "-Command"]
        + ["if (Get-Module -ListAvailable PSScriptAnalyzer) { exit 0 } else { exit 1 }"],
        stdin=subprocess.DEVNULL,
        capture_output=True,
        timeout=120,
    )
    if found.returncode != 0:
        pytest.skip("PSScriptAnalyzer not installed (GitHub's ubuntu runners have it)")
    yield


def test_it_passes_psscriptanalyzer_also_for_windows_powershell_5_1(analyzer: None) -> None:
    """The default rules, plus the syntax that Windows PowerShell 5.1 knows:
    the script must run there, and no 5.1 runs in these tests."""
    settings = (
        "@{ Rules = @{ PSUseCompatibleSyntax = @{ Enable = $true; "
        "TargetVersions = @('5.1', '7.0') } } }"
    )
    result = subprocess.run(
        [str(PWSH), "-NoProfile", "-NonInteractive", "-Command"]
        + [
            f"$s = {settings}; "
            "$found = @(Invoke-ScriptAnalyzer -Path $env:KEY_SCRIPT -Settings $s "
            "-Severity Information, Warning, Error); "
            "$found | Format-List RuleName, Line, Message | Out-String -Width 200; "
            "exit $found.Count"
        ],
        stdin=subprocess.DEVNULL,
        capture_output=True,
        encoding="utf-8",
        env={**os.environ, "KEY_SCRIPT": str(SCRIPT)},
        timeout=300,
    )
    assert result.returncode == 0, result.stdout + result.stderr
