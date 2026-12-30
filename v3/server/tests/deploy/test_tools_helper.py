"""SPEC-701: the helper for the AI tools on the host — its systemd units
(``v3/deploy/tools-helper/``), how ``get-palaia.sh`` installs it and hands it
to the container, and the probe of the tools' installer URLs
(``v3/tools/check_ai_tool_installers.py``).

The installer's functions are taken out of the shipped file and run in ``sh``
against stand-ins for docker, systemctl, getent and useradd, with every path
in a temporary folder, so the logic itself is checked, not its text.
"""

from __future__ import annotations

import http.server
import importlib.util
import os
import re
import shutil
import stat
import subprocess
import sys
import threading
from collections.abc import Iterator
from pathlib import Path

import pytest

V3 = Path(__file__).resolve().parents[3]
DEPLOY = V3 / "deploy"
SCRIPT = DEPLOY / "get-palaia.sh"
UNITS = DEPLOY / "tools-helper"
DOCKERFILE = DEPLOY / "Dockerfile"
PROBE = V3 / "tools" / "check_ai_tool_installers.py"

HELPERS = (
    'log()  { echo "palaia: $*"; }\n'
    'err()  { echo "palaia: ERROR: $*" >&2; }\n'
    'die()  { err "$@"; exit 1; }\n'
)
TOOLS_FUNCTIONS = (
    "plain_user_name",
    "harden_get",
    "recall_choice",
    "remember_choice",
    "tools_helper_user",
    "tools_user_gone",
    "tools_helper_python",
    "tools_helper_extract",
    "tools_helper_system_user",
    "tools_helper_render",
    "tools_helper_previous_user",
    "tools_helper_label",
    "tools_helper_labels",
    "tools_helper_where",
    "tools_helper_install_tool",
    "tools_helper_move",
    "report_tools_move",
    "remove_tools_helper",
    "install_tools_helper",
)
MOUNT = "-v /var/lib/palaia-tools:/palaia-tools:ro"


def _function(name: str) -> str:
    text = SCRIPT.read_text(encoding="utf-8")
    match = re.search(rf"^{name}\(\) \{{\n.*?^\}}\n", text, re.S | re.M)
    assert match, f"get-palaia.sh no longer defines {name}()"
    return match.group(0)


def _assignment(name: str) -> str:
    """The value get-palaia.sh gives ``name`` (a plain ``NAME="..."`` line)."""
    text = SCRIPT.read_text(encoding="utf-8")
    match = re.search(rf'^{name}="([^"$]*)"$', text, re.M)
    assert match, f"get-palaia.sh no longer sets {name}"
    return match.group(1)


def _move_limit() -> str:
    match = re.search(r"^TOOLS_MOVE_LIMIT=(\d+)$", SCRIPT.read_text(encoding="utf-8"), re.M)
    assert match, "get-palaia.sh no longer sets TOOLS_MOVE_LIMIT"
    return match.group(1)


_MOVE_LIMIT = _move_limit()


def _hub_uid() -> str:
    match = re.search(r"useradd --system --uid (\d+)", DOCKERFILE.read_text(encoding="utf-8"))
    assert match, "the Dockerfile no longer creates the hub's user with a fixed uid"
    return match.group(1)


def _stub(bindir: Path, name: str, body: str) -> None:
    bindir.mkdir(exist_ok=True)
    path = bindir / name
    path.write_text("#!/bin/sh\n" + body, encoding="utf-8")
    path.chmod(path.stat().st_mode | stat.S_IEXEC)


class Host:
    """A stand-in server: stub commands on PATH, the helper's paths under tmp."""

    def __init__(self, tmp_path: Path) -> None:
        self.tmp = tmp_path
        self.bin = tmp_path / "bin"
        self.calls = tmp_path / "calls.log"
        self.calls.touch()
        self.image = tmp_path / "image" / "tools-helper"
        self.image.mkdir(parents=True)
        (self.image / "palaia-tools-helper.py").write_text("# helper\n", encoding="utf-8")
        for unit in ("palaia-tools.socket", "palaia-tools.service"):
            shutil.copy(UNITS / unit, self.image / unit)
        self.systemd_run = tmp_path / "run-systemd"
        self.systemd_run.mkdir()
        self.unit_dir = tmp_path / "etc-systemd"
        self.unit_dir.mkdir()
        self.tools_dir = tmp_path / "var-lib-palaia-tools"
        # The system's folders the helper finds a tool in (/usr/bin and so on).
        self.system = tmp_path / "usr-bin"
        self.system.mkdir()
        # What this server chose before (root's /etc/palaia/install-choices).
        self.choices = tmp_path / "etc-palaia" / "install-choices"
        self.home = tmp_path / "home-alice"
        self.home.mkdir()
        self.passwd = tmp_path / "passwd"
        self.passwd.write_text(
            "root:x:0:0:root:/root:/bin/bash\n"
            "toor:x:0:0:root alias:/root:/bin/sh\n"
            f"alice:x:1000:1000:Alice:{self.home}:/bin/bash\n"
            f"bob:x:1001:1001:Bob:{tmp_path / 'no-such-home'}:/bin/bash\n",
            encoding="utf-8",
        )
        log = f'echo "$(basename "$0") $*" >> "{self.calls}"\n'
        # getent passwd NAME|UID, from the file above.
        _stub(
            self.bin,
            "getent",
            log
            + "awk -F: -v k=\"$2\" '$1 == k || $3 == k {print; f=1} END {exit !f}' "
            + f'"{self.passwd}"\n',
        )
        _stub(
            self.bin,
            "useradd",
            log
            + 'eval "name=\\${$#}"\n'
            + f'echo "$name:x:999:999::{self.tools_dir}/home:/usr/sbin/nologin" '
            + f'>> "{self.passwd}"\n',
        )
        _stub(self.bin, "chown", log)
        # runuser -u USER -- env -i HOME=... python helper install ... TOOL:
        # the tool's installer, which puts it into that HOME's ~/.local/bin.
        _stub(
            self.bin,
            "runuser",
            log
            + 'eval "tool=\\${$#}"\n'
            + 'case " ${RUNUSER_FAILS:-} " in *" $tool "*) exit 1 ;; esac\n'
            + 'for arg in "$@"; do case "$arg" in HOME=*) home="${arg#HOME=}" ;; esac; done\n'
            + 'mkdir -p "$home/.local/bin"\n'
            + 'printf "#!/bin/sh\\n" > "$home/.local/bin/$tool"\n'
            + 'chmod 755 "$home/.local/bin/$tool"\n',
        )
        _stub(
            self.bin,
            "systemctl",
            log + 'case "$*" in *enable*) exit "${SYSTEMCTL_ENABLE_EXIT:-0}" ;; esac\n',
        )
        _stub(
            self.bin,
            "docker",
            log
            + 'case "$1" in\n'
            + "  create) echo cid123 ;;\n"
            + '  cp) [ -n "${IMAGE_HAS_NO_HELPER:-}" ] && exit 1; '
            + f'cp -R "{self.image}/." "$3" ;;\n'
            + "esac\n",
        )

    def env(self, **extra: str) -> dict[str, str]:
        return {
            "PATH": f"{self.bin}{os.pathsep}{os.environ['PATH']}",
            "SUDO": "",
            "DOCKER": "docker",
            "IMAGE": "ghcr.io/byte5ai/palaia:beta",
            "PORT": "8420",
            "TOOLS_DIR": str(self.tools_dir),
            "TOOLS_HOME": str(self.tools_dir / "home"),
            "TOOLS_SYSTEM_USER": "palaia-tools",
            "TOOLS_HELPER_FILE": str(self.tmp / "usr-local-lib-palaia" / "palaia-tools-helper.py"),
            "TOOLS_UNIT_DIR": str(self.unit_dir),
            "TOOLS_IMAGE_DIR": _assignment("TOOLS_IMAGE_DIR"),
            "TOOLS_PYTHON": sys.executable,
            "TOOLS_SYSTEMD_RUN": str(self.systemd_run),
            "TOOLS_SYSTEM_DIRS": str(self.system),
            "TOOLS_MOVED_NOTE": str(self.tools_dir / "moved"),
            "TOOLS_MOVE_LIMIT": _MOVE_LIMIT,
            "TOOLS_MOVED_FROM": "",
            "TOOLS_MOVED": "",
            "TOOLS_MOVED_MISSING": "",
            "CHOICES_FILE": str(self.choices),
            "HARDEN_STATE": str(self.tmp / "etc-palaia" / "hardening"),
            **extra,
        }

    def run(self, body: str, **extra: str) -> subprocess.CompletedProcess[str]:
        script = HELPERS + "".join(_function(name) for name in TOOLS_FUNCTIONS) + body
        return subprocess.run(
            ["sh", "-c", "set -eu\n" + script],
            env=self.env(**extra),
            capture_output=True,
            text=True,
            timeout=60,
            check=False,
        )

    def install(self, **extra: str) -> subprocess.CompletedProcess[str]:
        return self.run('install_tools_helper\necho "ARGS=$TOOLS_HELPER_ARGS"\n', **extra)

    def logged(self, command: str) -> list[str]:
        lines = self.calls.read_text(encoding="utf-8").splitlines()
        return [line for line in lines if line.split()[0] == command]

    def unit(self, name: str) -> str:
        return (self.unit_dir / name).read_text(encoding="utf-8")


def _args(result: subprocess.CompletedProcess[str]) -> str:
    assert result.returncode == 0, result.stdout + result.stderr
    lines = [line for line in result.stdout.splitlines() if line.startswith("ARGS=")]
    assert len(lines) == 1, result.stdout
    return lines[0][len("ARGS=") :]


EXPECTED_ARGS = (
    "-v {dir}:/palaia-tools:ro -e PALAIA_TOOLS_SOCKET=/palaia-tools/helper.sock "
    "-e PALAIA_TOOLS_HUB_URL=http://127.0.0.1:8420"
)


# --- who the helper runs as -------------------------------------------------


@pytest.mark.parametrize(
    ("installed_by", "expected"),
    [
        ("alice", "alice"),  # the person who ran the installer, with a home
        ("", "palaia-tools"),  # only root ran it (cloud-init, a root shell)
        ("root", "palaia-tools"),
        ("toor", "palaia-tools"),  # another name for uid 0 is root too
        ("bob", "palaia-tools"),  # no home to keep tools and sign-ins in
        ("carol", "palaia-tools"),  # not a user of this server
        ("1000", "palaia-tools"),  # a number names a uid, not a person
        ("al ice", "palaia-tools"),
    ],
)
def test_the_helper_runs_as_the_installing_person_or_the_system_user_never_root(
    tmp_path: Path, installed_by: str, expected: str
) -> None:
    host = Host(tmp_path)
    result = host.run(f'tools_helper_user "{installed_by}"\n')
    assert result.returncode == 0, result.stderr
    assert result.stdout == f"{expected}\n"


def _launcher_user(tmp_path: Path, uid: str, **env: str) -> str:
    bindir = tmp_path / "bin"
    _stub(bindir, "id", f'case "$1" in -u) echo {uid} ;; -un) echo alice ;; esac\n')
    result = subprocess.run(
        ["sh", "-c", _function("launch_installed_by") + "launch_installed_by\n"],
        env={"PATH": f"{bindir}{os.pathsep}{os.environ['PATH']}", **env},
        capture_output=True,
        text=True,
        timeout=30,
        check=False,
    )
    assert result.returncode == 0, result.stderr
    return result.stdout.strip()


def test_the_command_names_who_ran_it_for_the_install(tmp_path: Path) -> None:
    """The install runs as root in a service of its own, where SUDO_USER is
    gone: the command that starts it has to say who ran it."""
    assert _launcher_user(tmp_path, "1000") == "alice"  # `curl … | sh` as alice
    assert _launcher_user(tmp_path, "0", SUDO_USER="bob") == "bob"  # `| sudo sh`
    assert _launcher_user(tmp_path, "0", SUDO_USER="root") == ""
    assert _launcher_user(tmp_path, "0") == ""  # root, cloud-init
    text = SCRIPT.read_text(encoding="utf-8")
    assignment = text.index(LAUNCH_ASSIGNMENT)
    assert assignment < text.index("launch <<'PALAIA_INSTALLER'\n")
    variables = re.search(r'^INSTALL_VARS="(.*?)"$', text, re.S | re.M)
    assert variables and "PALAIA_INSTALLED_BY" in variables.group(1).split()


LAUNCH_ASSIGNMENT = 'PALAIA_INSTALLED_BY="${PALAIA_INSTALLED_BY:-$(launch_installed_by)}"\n'


def _launched_for(tmp_path: Path, uid: str, **env: str) -> str:
    """PALAIA_INSTALLED_BY as the launcher hands it to the install."""
    bindir = tmp_path / "bin"
    _stub(bindir, "id", f'case "$1" in -u) echo {uid} ;; -un) echo alice ;; esac\n')
    assert LAUNCH_ASSIGNMENT in SCRIPT.read_text(encoding="utf-8")
    result = subprocess.run(
        [
            "sh",
            "-c",
            _function("launch_installed_by") + LAUNCH_ASSIGNMENT + 'echo "$PALAIA_INSTALLED_BY"\n',
        ],
        env={"PATH": f"{bindir}{os.pathsep}{os.environ['PATH']}", **env},
        capture_output=True,
        text=True,
        timeout=30,
        check=False,
    )
    assert result.returncode == 0, result.stderr
    return result.stdout.strip()


def test_a_user_named_for_the_command_wins_over_who_ran_it(tmp_path: Path) -> None:
    """root installing palaia for alice (`PALAIA_INSTALLED_BY=alice sh`, no
    SUDO_USER) keeps alice; without it the launcher still finds who ran it
    (#805)."""
    assert _launched_for(tmp_path, "0", PALAIA_INSTALLED_BY="carol") == "carol"
    assert _launched_for(tmp_path, "0", PALAIA_INSTALLED_BY="carol", SUDO_USER="bob") == "carol"
    assert _launched_for(tmp_path, "0", SUDO_USER="bob") == "bob"
    assert _launched_for(tmp_path, "1000", PALAIA_INSTALLED_BY="") == "alice"


# --- installing it ----------------------------------------------------------


def test_installed_for_the_person_who_ran_the_installer(tmp_path: Path) -> None:
    host = Host(tmp_path)
    args = _args(host.install(PALAIA_INSTALLED_BY="alice"))
    assert args == EXPECTED_ARGS.format(dir=host.tools_dir)
    service = host.unit("palaia-tools.service")
    assert "User=alice\n" in service and "@HELPER_USER@" not in service
    assert (tmp_path / "usr-local-lib-palaia" / "palaia-tools-helper.py").read_text() == (
        "# helper\n"
    )
    assert host.logged("useradd") == []
    systemctl = [line.split(maxsplit=1)[1] for line in host.logged("systemctl")]
    assert systemctl == [
        "daemon-reload",
        "stop palaia-tools.service palaia-tools.socket",
        "enable --now palaia-tools.socket",
    ]
    # The container `create` made only to copy the files out goes, volume too.
    assert host.logged("docker")[-1] == "docker rm -v cid123"


def test_installed_for_the_system_user_when_only_root_ran_it(tmp_path: Path) -> None:
    host = Host(tmp_path)
    args = _args(host.install(PALAIA_INSTALLED_BY=""))
    assert args == EXPECTED_ARGS.format(dir=host.tools_dir)
    assert "User=palaia-tools\n" in host.unit("palaia-tools.service")
    [useradd] = host.logged("useradd")
    assert "--system" in useradd.split()
    assert f"--home-dir {host.tools_dir}/home" in useradd
    assert useradd.split()[-1] == "palaia-tools"
    home = host.tools_dir / "home"
    assert stat.S_IMODE(home.stat().st_mode) == 0o700
    assert host.logged("chown") == [f"chown palaia-tools: {home}"]


def test_a_rerun_replaces_the_helper_and_restarts_it(tmp_path: Path) -> None:
    host = Host(tmp_path)
    _args(host.install(PALAIA_INSTALLED_BY=""))
    first = host.unit("palaia-tools.service")
    (host.image / "palaia-tools-helper.py").write_text("# helper, next release\n")
    _args(host.install(PALAIA_INSTALLED_BY=""))
    assert host.unit("palaia-tools.service") == first
    assert (tmp_path / "usr-local-lib-palaia" / "palaia-tools-helper.py").read_text() == (
        "# helper, next release\n"
    )
    # The system user exists after the first run and is not created again.
    assert len(host.logged("useradd")) == 1
    stops = [line for line in host.logged("systemctl") if " stop " in f" {line} "]
    assert len(stops) == 2


def test_opting_out_installs_nothing(tmp_path: Path) -> None:
    host = Host(tmp_path)
    result = host.install(PALAIA_NO_AI_TOOLS="1", PALAIA_INSTALLED_BY="alice")
    assert _args(result) == ""
    assert "PALAIA_NO_AI_TOOLS=1" in result.stdout
    assert host.logged("docker") == [] and host.logged("systemctl") == []
    assert list(host.unit_dir.iterdir()) == []


def test_opting_out_removes_a_helper_an_earlier_run_installed(tmp_path: Path) -> None:
    host = Host(tmp_path)
    _args(host.install(PALAIA_INSTALLED_BY=""))
    host.calls.write_text("")
    assert _args(host.install(PALAIA_NO_AI_TOOLS="1")) == ""
    assert list(host.unit_dir.iterdir()) == []
    assert not (tmp_path / "usr-local-lib-palaia" / "palaia-tools-helper.py").exists()
    systemctl = [line.split(maxsplit=1)[1] for line in host.logged("systemctl")]
    assert systemctl[0] == "disable --now palaia-tools.socket palaia-tools.service"
    # The tools and sign-ins in the user's home stay.
    assert (host.tools_dir / "home").is_dir()


# --- what a later run keeps (PR #804 review) ---------------------------------
# The update button runs the installer as root from a service: no SUDO_USER,
# so PALAIA_INSTALLED_BY comes empty, and no PALAIA_NO_AI_TOOLS.


@pytest.mark.parametrize("stage", ["prepared", "closing", "secured"])
def test_on_a_server_palaia_secures_the_helper_runs_as_its_own_user(
    tmp_path: Path, stage: str
) -> None:
    """#823 item 3: once securing started, palaia's helper runs as its own
    system user, never as the provider's account that ran the installer,
    and an update keeps it there."""
    host = Host(tmp_path)
    state = tmp_path / "etc-palaia" / "hardening"
    state.parent.mkdir(parents=True)
    state.write_text(f"provider=alice\nuser=anna\nstage={stage}\n", encoding="utf-8")
    _args(host.install(PALAIA_INSTALLED_BY="alice"))
    assert "User=palaia-tools\n" in host.unit("palaia-tools.service")
    _args(host.install(PALAIA_INSTALLED_BY=""))
    assert "User=palaia-tools\n" in host.unit("palaia-tools.service")


# --- a move to palaia-tools keeps the tools usable (issue #826) --------------
# An rc15 server: the helper ran as the account that installed palaia, with
# tools in its home. Securing it moves the helper to palaia-tools on the next
# run (an update), which cannot take that account's sign-ins along.


def _executable(path: Path) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text("#!/bin/sh\n", encoding="utf-8")
    path.chmod(0o755)


def _secured_after_an_install_as_alice(tmp_path: Path) -> Host:
    host = Host(tmp_path)
    _args(host.install(PALAIA_INSTALLED_BY="alice"))
    assert "User=alice\n" in host.unit("palaia-tools.service")
    _executable(host.home / ".local" / "bin" / "claude")
    _executable(host.home / ".grok" / "bin" / "grok")
    _executable(host.system / "codex")
    # Not executable: no tool the helper would have run.
    (host.home / ".local" / "bin" / "agy").write_text("not a program\n", encoding="utf-8")
    state = tmp_path / "etc-palaia" / "hardening"
    state.parent.mkdir(parents=True, exist_ok=True)
    state.write_text("provider=alice\nuser=anna\nstage=secured\n", encoding="utf-8")
    host.calls.write_text("")
    return host


def _move(host: Host, **extra: str) -> subprocess.CompletedProcess[str]:
    """The update's run: the helper's part, and the end of the run."""
    result = host.run("install_tools_helper\nreport_tools_move\n", PALAIA_INSTALLED_BY="", **extra)
    assert result.returncode == 0, result.stdout + result.stderr
    return result


def test_securing_installs_the_tools_from_the_old_home_again_and_names_them(
    tmp_path: Path,
) -> None:
    host = _secured_after_an_install_as_alice(tmp_path)
    result = _move(host)
    assert "User=palaia-tools\n" in host.unit("palaia-tools.service")
    tools_home = host.tools_dir / "home"
    helper = tmp_path / "usr-local-lib-palaia" / "palaia-tools-helper.py"
    # The tools in alice's home, installed again as palaia-tools with the
    # helper's own installer; codex is in a system folder, found by both.
    assert host.logged("runuser") == [
        f"runuser -u palaia-tools -- env -i HOME={tools_home} "
        "PATH=/usr/local/sbin:/usr/local/bin:/usr/sbin:/usr/bin:/sbin:/bin LANG=C.UTF-8 "
        f"{sys.executable} {helper} install --limit {_MOVE_LIMIT} {tool}"
        for tool in ("claude", "grok")
    ]
    note = host.tools_dir / "moved"
    assert note.read_text(encoding="utf-8") == "from=alice\ntools=claude codex grok\n"
    assert stat.S_IMODE(note.stat().st_mode) == 0o644
    # The end of the run says what is left to do, and where.
    assert result.stdout.splitlines()[-2:] == [
        "palaia: AI tools: palaia now runs them as its own user palaia-tools, no longer as "
        "alice. Sign in to Claude Code, Codex and Grok again in palaia's dashboard, under "
        "Settings > AI tools.",
        "palaia:   alice's own sign-ins stay as they are; palaia no longer uses them.",
    ]
    # alice's own tools stay where they are.
    assert (host.home / ".local" / "bin" / "claude").exists()


def test_a_tool_that_could_not_be_installed_again_is_left_to_the_dashboard(
    tmp_path: Path,
) -> None:
    host = _secured_after_an_install_as_alice(tmp_path)
    result = _move(host, RUNUSER_FAILS="grok")
    assert (
        "palaia:   could not install Grok again here; palaia's dashboard installs it under "
        "Settings > AI tools."
    ) in result.stdout.splitlines()
    assert (
        "palaia:   Install Grok there first; it could not be installed again during this run."
    ) in result.stdout.splitlines()
    note = host.tools_dir / "moved"
    assert note.read_text(encoding="utf-8") == "from=alice\ntools=claude codex grok\n"


def test_a_later_run_installs_nothing_again_and_keeps_the_note(tmp_path: Path) -> None:
    host = _secured_after_an_install_as_alice(tmp_path)
    _move(host)
    host.calls.write_text("")
    result = _move(host)
    assert host.logged("runuser") == []
    assert "AI tools:" not in result.stdout
    note = host.tools_dir / "moved"
    assert note.read_text(encoding="utf-8") == "from=alice\ntools=claude codex grok\n"


def test_a_move_from_an_account_without_tools_leaves_no_note(tmp_path: Path) -> None:
    host = Host(tmp_path)
    _args(host.install(PALAIA_INSTALLED_BY="alice"))
    state = tmp_path / "etc-palaia" / "hardening"
    state.parent.mkdir(parents=True, exist_ok=True)
    state.write_text("stage=prepared\n", encoding="utf-8")
    result = _move(host)
    assert "User=palaia-tools\n" in host.unit("palaia-tools.service")
    assert host.logged("runuser") == []
    assert not (host.tools_dir / "moved").exists()
    assert "AI tools:" not in result.stdout


def test_the_note_goes_once_the_helper_runs_as_a_person_again(tmp_path: Path) -> None:
    host = Host(tmp_path)
    _args(host.install(PALAIA_INSTALLED_BY=""))
    (host.tools_dir / "moved").write_text("from=alice\ntools=claude\n", encoding="utf-8")
    _args(host.install(PALAIA_INSTALLED_BY="alice"))
    assert "User=alice\n" in host.unit("palaia-tools.service")
    assert not (host.tools_dir / "moved").exists()


def test_an_update_keeps_the_helper_with_the_person_who_installed_palaia(tmp_path: Path) -> None:
    host = Host(tmp_path)
    _args(host.install(PALAIA_INSTALLED_BY="alice"))
    _args(host.install(PALAIA_INSTALLED_BY=""))
    assert "User=alice\n" in host.unit("palaia-tools.service")
    assert host.logged("useradd") == []


def test_a_rerun_by_someone_else_moves_the_helper_to_them_for_good(tmp_path: Path) -> None:
    host = Host(tmp_path)
    _args(host.install(PALAIA_INSTALLED_BY="alice"))
    # bob has no home: this run falls back to the system user, and so does
    # the update after it, instead of going back to alice.
    _args(host.install(PALAIA_INSTALLED_BY="bob"))
    assert "User=palaia-tools\n" in host.unit("palaia-tools.service")
    _args(host.install(PALAIA_INSTALLED_BY=""))
    assert "User=palaia-tools\n" in host.unit("palaia-tools.service")


def _rename(host: Host, old: str, new: str) -> None:
    host.passwd.write_text(
        host.passwd.read_text(encoding="utf-8").replace(f"\n{old}:", f"\n{new}:"),
        encoding="utf-8",
    )


def test_an_update_after_the_account_was_renamed_keeps_the_choice(tmp_path: Path) -> None:
    """alice's account renamed (same uid and home): the update runs the
    helper as the system user for now, keeps alice as this server's choice
    and names the one command that corrects it (#805)."""
    host = Host(tmp_path)
    _args(host.install(PALAIA_INSTALLED_BY="alice"))
    _rename(host, "alice", "alicia")
    result = host.install(PALAIA_INSTALLED_BY="")
    _args(result)
    assert "User=palaia-tools\n" in host.unit("palaia-tools.service")
    assert host.choices.read_text(encoding="utf-8") == "PALAIA_INSTALLED_BY=alice\n"
    assert (
        "palaia:   alice, who installed palaia, no longer has an account with a home "
        "folder on this server, so the helper runs as the system user palaia-tools "
        "for now.\n"
        "palaia:   If that account has a new name, run the install command again as "
        "that user: curl -fsSL https://get.palaia.ai | sh\n"
    ) in result.stdout
    # The run that names the account again moves the helper there for good.
    _args(host.install(PALAIA_INSTALLED_BY="alicia"))
    assert "User=alicia\n" in host.unit("palaia-tools.service")
    _args(host.install(PALAIA_INSTALLED_BY=""))
    assert "User=alicia\n" in host.unit("palaia-tools.service")


def test_an_account_back_under_its_name_gets_the_helper_back(tmp_path: Path) -> None:
    host = Host(tmp_path)
    _args(host.install(PALAIA_INSTALLED_BY="alice"))
    _rename(host, "alice", "alicia")
    _args(host.install(PALAIA_INSTALLED_BY=""))
    _rename(host, "alicia", "alice")
    _args(host.install(PALAIA_INSTALLED_BY=""))
    assert "User=alice\n" in host.unit("palaia-tools.service")


@pytest.mark.parametrize("kept", ["root", "toor", "1000", "al ice", "-alice", "carol", "bob"])
def test_a_kept_user_is_checked_like_one_given(tmp_path: Path, kept: str) -> None:
    """The file only root may change, and still: a name the installer would
    refuse from PALAIA_INSTALLED_BY never runs the helper from there."""
    host = Host(tmp_path)
    host.choices.parent.mkdir(parents=True)
    host.choices.write_text(f"PALAIA_INSTALLED_BY={kept}\n", encoding="utf-8")
    _args(host.install(PALAIA_INSTALLED_BY=""))
    assert "User=palaia-tools\n" in host.unit("palaia-tools.service")


def test_an_opt_out_holds_for_updates_until_it_is_given_again(tmp_path: Path) -> None:
    host = Host(tmp_path)
    assert _args(host.install(PALAIA_NO_AI_TOOLS="1", PALAIA_INSTALLED_BY="alice")) == ""
    assert _args(host.install(PALAIA_INSTALLED_BY="")) == ""
    assert host.logged("docker") == []
    assert list(host.unit_dir.iterdir()) == []
    # An explicit PALAIA_NO_AI_TOOLS=0 on a manual rerun wins, and holds too.
    assert _args(host.install(PALAIA_NO_AI_TOOLS="0", PALAIA_INSTALLED_BY="alice")) != ""
    assert _args(host.install(PALAIA_INSTALLED_BY="")) == EXPECTED_ARGS.format(dir=host.tools_dir)
    assert "User=alice\n" in host.unit("palaia-tools.service")


def test_the_announcement_names_the_tools_and_the_opt_out(tmp_path: Path) -> None:
    result = Host(tmp_path).install(PALAIA_INSTALLED_BY="alice")
    first = result.stdout.splitlines()[0]
    assert first == (
        "palaia: installing a small helper so palaia can use the AI tools on this server "
        "(Claude Code, Codex, Antigravity, Grok) that you sign in to. "
        "Skip it with PALAIA_NO_AI_TOOLS=1."
    )


@pytest.mark.parametrize(
    "case", ["no-systemd", "old-python", "image-without-helper", "socket-fails"]
)
def test_without_what_it_needs_the_hub_starts_without_the_helper(tmp_path: Path, case: str) -> None:
    host = Host(tmp_path)
    extra = {"PALAIA_INSTALLED_BY": "alice"}
    if case == "no-systemd":
        host.systemd_run.rmdir()
    elif case == "old-python":
        old = tmp_path / "python3.8"
        old.write_text("#!/bin/sh\nexit 1\n")
        old.chmod(0o755)
        extra["TOOLS_PYTHON"] = str(old)
    elif case == "image-without-helper":
        extra["IMAGE_HAS_NO_HELPER"] = "1"
    else:
        extra["SYSTEMCTL_ENABLE_EXIT"] = "1"
    result = host.install(**extra)
    assert _args(result) == ""
    said = result.stdout.splitlines()[1]
    assert "skipped" in said or "WARNING" in said, result.stdout
    if case == "image-without-helper":
        assert host.logged("docker")[-1] == "docker rm -v cid123"


# --- what the container gets -----------------------------------------------

HUB_ENV = {
    "SUDO": "",
    "DOCKER": "docker",
    "CONTAINER_NAME": "palaia",
    "BIND_ADDR": "100.64.0.7",
    "CLOUD_PORT": "8422",
    "CLOUD_URL": "",
    "VOLUME": "palaia_home",
    "CONTROL_VOLUME": "palaia_addons_control",
    "HTTP_PUBLISH": "",
    "LOOPBACK_PUBLISH": "-p 127.0.0.1:8420:8420",
    "TUNNEL_DOOR": "1",
    # Set before every start of the hub (issue #1057); empty: no backup folder.
    "BACKUP_MOUNT": "",
}


@pytest.mark.parametrize("opt_out", ["0", "1"])
def test_the_mount_reaches_the_container_only_with_the_helper(tmp_path: Path, opt_out: str) -> None:
    host = Host(tmp_path)
    result = host.run(
        _function("run_hub") + "install_tools_helper\nrun_hub\n",
        PALAIA_NO_AI_TOOLS=opt_out,
        PALAIA_INSTALLED_BY="alice",
        **HUB_ENV,
    )
    assert result.returncode == 0, result.stdout + result.stderr
    [run] = [line for line in host.logged("docker") if line.startswith("docker run")]
    if opt_out == "1":
        assert "palaia-tools" not in run and "PALAIA_TOOLS" not in run
    else:
        assert f"-v {host.tools_dir}:/palaia-tools:ro" in run
        assert "-e PALAIA_TOOLS_SOCKET=/palaia-tools/helper.sock" in run
        assert "-e PALAIA_TOOLS_HUB_URL=http://127.0.0.1:8420" in run
    # The container's posture does not change for the helper.
    for flag in ("--read-only", "--cap-drop ALL", "--security-opt no-new-privileges:true"):
        assert flag in run
    assert "docker.sock" not in run


@pytest.mark.parametrize("bind", ["100.64.0.7", "0.0.0.0"])
def test_the_hub_url_the_tools_get_is_published_in_every_bind_case(bind: str) -> None:
    """PALAIA_TOOLS_HUB_URL is 127.0.0.1:PORT on the server: the tailnet
    install publishes it on loopback, the one without Tailscale on 0.0.0.0."""
    script = _function("choose_loopback_publish") + "choose_loopback_publish\n"
    result = subprocess.run(
        ["sh", "-c", script + 'echo "$LOOPBACK_PUBLISH"\n'],
        env={
            "PATH": os.environ["PATH"],
            "BIND_ADDR": bind,
            "PORT": "8421",
            "IMAGE": "x",
            "DOCKER": """echo {"8423/tcp":{}}""",
        },
        capture_output=True,
        text=True,
        timeout=30,
        check=False,
    )
    assert result.returncode == 0, result.stderr
    published = [result.stdout.strip(), f"-p {bind}:8421:8420"]
    assert any(p in ("-p 127.0.0.1:8421:8423", "-p 0.0.0.0:8421:8420") for p in published)
    assert '-p "${BIND_ADDR}:${PORT}:8420"' in _function("run_hub")
    assert "$LOOPBACK_PUBLISH" in _function("run_hub")
    assert "PALAIA_TOOLS_HUB_URL=http://127.0.0.1:${PORT}" in _function("install_tools_helper")


# --- the units ----------------------------------------------------------------


def _directives(text: str) -> list[str]:
    return [
        line.strip()
        for line in text.splitlines()
        if line.strip() and not line.strip().startswith(("#", ";"))
    ]


def test_the_socket_is_the_one_the_container_mounts_and_belongs_to_the_hub() -> None:
    socket = _directives((UNITS / "palaia-tools.socket").read_text(encoding="utf-8"))
    tools_dir = _assignment("TOOLS_DIR")
    assert f"ListenStream={tools_dir}/helper.sock" in socket
    assert "SocketMode=0600" in socket
    assert "RemoveOnStop=yes" in socket
    # A number systemd's SocketUser= would look up (and fail on a server where
    # no user has it); chown takes it as it is.
    assert f"ExecStartPost=/bin/chown -h {_hub_uid()} {tools_dir}/helper.sock" in socket
    assert not any(line.startswith("SocketUser=") for line in socket)
    assert "WantedBy=sockets.target" in socket
    assert not any(line.startswith(("ListenDatagram", "ListenSequential")) for line in socket)
    assert all("ListenStream=" not in line or "/" in line for line in socket), (
        "a TCP ListenStream= would put the helper on the network"
    )


def test_the_service_runs_the_installed_helper_as_its_user_never_root() -> None:
    service = _directives((UNITS / "palaia-tools.service").read_text(encoding="utf-8"))
    helper = _assignment("TOOLS_HELPER_FILE")
    assert f"ExecStart=/usr/bin/python3 {helper} serve" in service
    assert _assignment("TOOLS_PYTHON") == "/usr/bin/python3"
    assert "User=@HELPER_USER@" in service
    assert f"Environment=PALAIA_TOOLS_HUB_UID={_hub_uid()}" in service
    assert "NoNewPrivileges=yes" in service
    # It makes openat2() fail with ENOSYS, and tar builds that rely on it
    # then cannot unpack an installer's archive (issue #1235).
    assert not any(line.startswith("RestrictSUIDSGID=") for line in service)
    assert "Restart=on-failure" in service
    assert "Requires=palaia-tools.socket" in service
    # The tools live in the user's home: hiding it would hide them.
    assert not any(line.startswith("ProtectHome=") for line in service)
    assert not any(line.startswith("DynamicUser=") for line in service)


def test_the_image_carries_the_helper_where_the_installer_takes_it_from() -> None:
    dockerfile = DOCKERFILE.read_text(encoding="utf-8")
    image_dir = _assignment("TOOLS_IMAGE_DIR")
    assert (
        "COPY v3/server/src/palaia_hub/aitools/helper.py "
        f"{image_dir}/palaia-tools-helper.py" in dockerfile
    )
    assert (
        "COPY v3/deploy/tools-helper/palaia-tools.socket "
        f"v3/deploy/tools-helper/palaia-tools.service {image_dir}/" in dockerfile
    )


@pytest.mark.skipif(shutil.which("systemd-analyze") is None, reason="needs systemd-analyze")
def test_the_rendered_units_pass_systemd_analyze_verify(tmp_path: Path) -> None:
    host = Host(tmp_path)
    _args(host.install(PALAIA_INSTALLED_BY="alice"))
    # verify needs the user and the program to exist here.
    user = subprocess.run(["id", "-un"], capture_output=True, text=True, check=True).stdout.strip()
    helper = tmp_path / "helper.py"
    helper.write_text("#!/usr/bin/env python3\n")
    for name in ("palaia-tools.socket", "palaia-tools.service"):
        text = host.unit(name).replace("User=alice", f"User={user}")
        text = text.replace(_assignment("TOOLS_HELPER_FILE"), str(helper))
        (tmp_path / name).write_text(text)
    result = subprocess.run(
        ["systemd-analyze", "verify", str(tmp_path / "palaia-tools.socket"),
         str(tmp_path / "palaia-tools.service")],
        capture_output=True,
        text=True,
        timeout=60,
        check=False,
    )  # fmt: skip
    complaints = [
        line for line in (result.stdout + result.stderr).splitlines() if "palaia-tools." in line
    ]
    assert result.returncode == 0 and not complaints, result.stdout + result.stderr


# --- the installer URL probe ------------------------------------------------


def _probe_module():
    spec = importlib.util.spec_from_file_location("check_ai_tool_installers", PROBE)
    assert spec and spec.loader
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


class _Handler(http.server.BaseHTTPRequestHandler):
    routes = {
        "/install.sh": (200, b"#!/bin/sh\necho install\n"),
        "/page": (200, b"<!doctype html><title>moved</title>"),
    }

    def do_GET(self) -> None:  # noqa: N802 (http.server's name)
        if self.path == "/moved.sh":
            self.send_response(301)
            self.send_header("Location", "/install.sh")
            self.end_headers()
            return
        status, body = self.routes.get(self.path, (404, b"not found"))
        self.send_response(status)
        self.send_header("Content-Length", str(len(body)))
        self.end_headers()
        self.wfile.write(body)

    def log_message(self, *args: object) -> None:
        pass


@pytest.fixture
def server() -> Iterator[str]:
    httpd = http.server.ThreadingHTTPServer(("127.0.0.1", 0), _Handler)
    thread = threading.Thread(target=httpd.serve_forever, daemon=True)
    thread.start()
    try:
        yield f"http://127.0.0.1:{httpd.server_address[1]}"
    finally:
        httpd.shutdown()
        httpd.server_close()


def test_the_probe_accepts_only_a_shell_script(server: str) -> None:
    probe = _probe_module()
    assert probe.check(f"{server}/install.sh", 10) is None
    assert probe.check(f"{server}/moved.sh", 10) is None  # a redirect is followed
    assert probe.check(f"{server}/gone.sh", 10) == "HTTP 404"
    assert "not a shell script" in probe.check(f"{server}/page", 10)


def test_the_probe_reads_the_real_helpers_table() -> None:
    """The table the probe checks is the one the Install button runs:
    loaded from the helper's own file, as the workflow does (issue #808)."""
    from palaia_hub.aitools.helper import INSTALLER_URLS

    probe = _probe_module()
    assert probe.load_installers(probe.HELPER) == INSTALLER_URLS
    assert set(INSTALLER_URLS) == {"claude", "codex", "agy", "grok"}
    assert probe.MODULE not in sys.modules


def test_the_probe_reads_the_helpers_table_and_fails_on_a_broken_one(tmp_path: Path) -> None:
    probe = _probe_module()
    good = tmp_path / "helper.py"
    good.write_text('INSTALLER_URLS = {"claude": "https://claude.ai/install.sh"}\n')
    assert probe.load_installers(good) == {"claude": "https://claude.ai/install.sh"}
    for broken in (
        "OTHER = {}\n",
        "INSTALLER_URLS = {}\n",
        'INSTALLER_URLS = {"x": "http://a/i.sh"}\n',
        'INSTALLERS = {"claude": "https://claude.ai/install.sh"}\n',
    ):
        good.write_text(broken)
        with pytest.raises(SystemExit):
            probe.load_installers(good)


def test_the_probe_workflow_runs_the_script_by_hand_with_read_access_only() -> None:
    """No schedule: the CI standard starts no runner without a change (cost
    rule 7, issue #841); the regular check runs in the batch
    (test_release_workflow.py)."""
    workflow = (V3.parent / ".github" / "workflows" / "v3-ai-tools-probe.yml").read_text(
        encoding="utf-8"
    )
    assert "schedule:" not in workflow and "workflow_dispatch:" in workflow
    assert "pull_request_target" not in workflow
    assert "contents: read" in workflow and "write" not in workflow
    assert "timeout-minutes: 10" in workflow
    assert "run: python3 -I v3/tools/check_ai_tool_installers.py" in workflow


def test_the_probe_runs_once_on_a_pull_request_that_touches_it() -> None:
    """Not on every pull request (vendors' sites would gate merges), but on
    each that changes the table, the probe or the workflow (issue #808)."""
    workflow = (V3.parent / ".github" / "workflows" / "v3-ai-tools-probe.yml").read_text(
        encoding="utf-8"
    )
    trigger = re.search(r"^  pull_request:\n    paths:\n((?:      - .+\n)+)", workflow, re.M)
    assert trigger is not None, "the probe must run on pull requests, with a paths filter"
    paths = {line.strip()[2:].strip("'\"") for line in trigger.group(1).splitlines()}
    assert paths == {
        "v3/server/src/palaia_hub/aitools/helper.py",
        "v3/tools/check_ai_tool_installers.py",
        ".github/workflows/v3-ai-tools-probe.yml",
    }
    for path in paths:
        assert (V3.parent / path).is_file(), path
