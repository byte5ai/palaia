"""Pieces of ``v3/deploy/get-palaia.sh`` run for real in ``sh``.

The installer as a whole needs root, Docker and Tailscale and is exercised on
a real server; these tests take single functions out of the shipped file and
run them against stand-ins, so the logic itself is checked, not its text.
"""

from __future__ import annotations

import contextlib
import hashlib
import os
import re
import shutil
import signal
import sqlite3
import stat
import subprocess
import sys
import tarfile
import threading
import time
from dataclasses import dataclass
from pathlib import Path

import pytest

from palaia_hub import backup_crypto
from palaia_hub.backup_check import check_plain_archive
from palaia_hub.restore import restore_archive

SCRIPT = Path(__file__).resolve().parents[3] / "deploy" / "get-palaia.sh"


_HEREDOC = re.compile(r"<<-?\s*'?([A-Za-z_][A-Za-z0-9_]*)'?")


def _function(name: str) -> str:
    """The function's source, up to its closing brace; a heredoc inside it
    (the embedded update helper) may hold a `}` line of its own."""
    lines = SCRIPT.read_text(encoding="utf-8").splitlines(keepends=True)
    start = f"{name}() {{\n"
    assert start in lines, f"get-palaia.sh no longer defines {name}()"
    body: list[str] = []
    until = None
    for line in lines[lines.index(start) :]:
        body.append(line)
        if until is not None:
            if line.rstrip("\n") == until:
                until = None
        elif line == "}\n":
            return "".join(body)
        elif heredoc := _HEREDOC.search(line):
            until = heredoc.group(1)
    raise AssertionError(f"{name}() in get-palaia.sh never closes")


def _run(body: str, env: dict[str, str], tmp_path: Path) -> subprocess.CompletedProcess[str]:
    return subprocess.run(
        ["sh", "-c", body],
        env={"PATH": f"{tmp_path / 'bin'}{os.pathsep}{os.environ['PATH']}", **env},
        capture_output=True,
        text=True,
        timeout=30,
        check=False,
    )


def _stub(tmp_path: Path, name: str, script: str) -> None:
    bindir = tmp_path / "bin"
    bindir.mkdir(exist_ok=True)
    path = bindir / name
    path.write_text("#!/bin/sh\n" + script, encoding="utf-8")
    path.chmod(path.stat().st_mode | stat.S_IEXEC)


def test_cleanup_removes_a_key_the_caller_cannot_see_without_sudo(tmp_path: Path) -> None:
    """Run by a sudo user, the key lives under /root, which that user cannot
    search: an existence test without sudo says "missing" and keeps it."""
    hidden = tmp_path / "root"
    hidden.mkdir()
    key = hidden / ".palaia-tskey"
    key.write_text("tskey-auth-synthetic", encoding="utf-8")
    hidden.chmod(0)
    # "sudo" here: grant access for the one command, as the real one would.
    _stub(
        tmp_path,
        "fakesudo",
        f'chmod 700 "{hidden}"\n"$@"\nstatus=$?\nchmod 0 "{hidden}"\nexit $status\n',
    )
    try:
        result = _run(
            _function("fresh_unstage")
            + _function("fresh_restart")
            + _function("cleanup")
            + "cleanup\n",
            {"SUDO": "fakesudo", "KEYFILE": str(key), "UFW_OPENED": "0"},
            tmp_path,
        )
        assert result.returncode == 0, result.stderr
    finally:
        hidden.chmod(0o700)
    assert not key.exists()


HELPERS = (
    'log()  { echo "palaia: $*"; }\n'
    'err()  { echo "palaia: ERROR: $*" >&2; }\n'
    'die()  { err "$@"; exit 1; }\n'
)
TS_HINT = "Installation complete! Log in to start using Tailscale by running:\n\ntailscale up\n"


def _tailscale_install(
    tmp_path: Path, script: str, *, download_ok: bool = True
) -> subprocess.CompletedProcess[str]:
    """Run install_tailscale() with `curl` handing back ``script`` as
    Tailscale's installer (or failing to download it)."""
    source = tmp_path / "ts-install.sh"
    source.write_text(script, encoding="utf-8")
    fetch = (
        f'while [ "$#" -gt 0 ]; do [ "$1" = "-o" ] && out="$2"; shift; done\ncp "{source}" "$out"\n'
    )
    _stub(tmp_path, "curl", fetch if download_ok else "exit 22\n")
    # Only the tools the function needs, so a `tailscale` on the machine
    # running the tests cannot stand in for the one the install must leave.
    tools = tmp_path / "tools"
    tools.mkdir()
    for tool in ("sh", "mktemp", "rm", "cp", "cat", "tail", "sed", "mkdir", "chmod", "printf"):
        found = shutil.which(tool)
        assert found, f"{tool} is needed to run this test"
        (tools / tool).symlink_to(found)
    return subprocess.run(
        ["sh", "-c", HELPERS + _function("install_tailscale") + "install_tailscale\necho after\n"],
        env={"PATH": f"{tmp_path / 'bin'}{os.pathsep}{tools}", "SUDO": ""},
        capture_output=True,
        text=True,
        timeout=30,
        check=False,
    )


def test_tailscale_install_keeps_its_login_hint_off_the_screen(tmp_path: Path) -> None:
    """Tailscale's "run tailscale up" hint contradicts the setup page (#616)."""
    tailscale = tmp_path / "bin" / "tailscale"
    result = _tailscale_install(
        tmp_path,
        f"printf '#!/bin/sh\\n' > '{tailscale}'; chmod +x '{tailscale}'\n"
        "echo 'Installing Tailscale for ubuntu noble, using method apt'\n"
        f"printf '%s' '{TS_HINT}'\n",
    )
    assert result.returncode == 0, result.stderr
    assert "tailscale up" not in result.stdout + result.stderr
    assert "Installation complete" not in result.stdout + result.stderr
    assert result.stdout.strip().endswith("after")


def test_a_failed_tailscale_install_shows_its_error(tmp_path: Path) -> None:
    result = _tailscale_install(
        tmp_path,
        "echo 'Installing Tailscale'\necho 'E: Unable to locate package tailscale'\nexit 100\n",
    )
    assert result.returncode != 0
    assert "E: Unable to locate package tailscale" in result.stderr
    assert "installing Tailscale failed" in result.stderr
    assert "after" not in result.stdout


def test_a_tailscale_install_that_leaves_no_tailscale_is_a_failure(tmp_path: Path) -> None:
    """Exit 0 is not enough: the installer needs the `tailscale` command."""
    result = _tailscale_install(tmp_path, "echo 'Unsupported, nothing installed'\nexit 0\n")
    assert result.returncode != 0
    assert "Unsupported, nothing installed" in result.stderr
    assert "after" not in result.stdout


def test_a_failed_download_of_tailscales_installer_stops_the_install(tmp_path: Path) -> None:
    result = _tailscale_install(tmp_path, "", download_ok=False)
    assert result.returncode != 0
    assert "could not download Tailscale's installer" in result.stderr
    assert "after" not in result.stdout


UFW_ACTIVE = (
    "Status: active\n\n"
    "To                         Action      From\n"
    "--                         ------      ----\n"
)


@pytest.mark.parametrize(
    ("rules", "allowed"),
    [
        ("8420/tcp                   ALLOW       Anywhere\n", True),
        ("8420                       ALLOW IN    Anywhere\n", True),
        ("8420/tcp on tailscale0     ALLOW       Anywhere\n", False),
        ("8420/tcp                   ALLOW       203.0.113.7\n", False),
        ("8420/tcp                   DENY        Anywhere\n", False),
        ("18420/tcp                  ALLOW       Anywhere\n", False),
        ("OpenSSH                    ALLOW       Anywhere\n", False),
    ],
)
def test_only_a_rule_for_everyone_counts_as_open(tmp_path: Path, rules: str, allowed: bool) -> None:
    """A tailnet-only rule left by an earlier run, or one for a single source,
    must not stop the installer from opening the setup page's port."""
    (tmp_path / "status.txt").write_text(UFW_ACTIVE + rules, encoding="utf-8")
    _stub(tmp_path, "ufw", f'cat "{tmp_path / "status.txt"}"\n')
    result = _run(
        _function("ufw_allows_everyone") + 'ufw_allows_everyone "$PORT"\n',
        {"SUDO": "", "PORT": "8420"},
        tmp_path,
    )
    assert (result.returncode == 0) is allowed, result.stderr


def _ss(tmp_path: Path, listeners: list[str]) -> None:
    """`ss -Hltn` standing in: one LISTEN line per local address given."""
    lines = "".join(f"LISTEN 0      4096   {local}   0.0.0.0:*\n" for local in listeners)
    (tmp_path / "ss.txt").write_text(lines, encoding="utf-8")
    _stub(tmp_path, "ss", f'cat "{tmp_path / "ss.txt"}"\n')


def _choose_port80(tmp_path: Path, listeners: list[str], bind: str) -> tuple[str, str]:
    _ss(tmp_path, listeners)
    result = _run(
        _function("port80_free")
        + _function("choose_port80")
        + 'choose_port80\necho "publish=$HTTP_PUBLISH"\necho "port80=$PORT80"\n',
        {"SUDO": "", "BIND_ADDR": bind, "PORT": "8420"},
        tmp_path,
    )
    assert result.returncode == 0, result.stderr
    out = dict(line.split("=", 1) for line in result.stdout.splitlines())
    return out["publish"], out["port80"]


@pytest.mark.parametrize(
    ("listeners", "published"),
    [
        ([], True),
        (["127.0.0.1:80"], True),  # another single address: no conflict
        (["100.64.0.70:80"], True),  # a different address that merely starts the same
        (["100.64.0.7:8420", "0.0.0.0:22"], True),  # other ports
        (["0.0.0.0:80"], False),
        (["*:80"], False),
        (["[::]:80"], False),
        (["100.64.0.7:80"], False),
        (["127.0.0.1:80", "[::]:80"], False),
    ],
)
def test_port_80_is_published_on_the_tailnet_address_only_when_free(
    tmp_path: Path, listeners: list[str], published: bool
) -> None:
    """#620: port 80 of the tailnet address goes straight to the container, so
    each caller keeps its own address (per-device sign-in limits); but never
    over a program that already listens there."""
    publish, port80 = _choose_port80(tmp_path, listeners, "100.64.0.7")
    if published:
        assert (publish, port80) == ("-p 100.64.0.7:80:8420", "1")
    else:
        assert (publish, port80) == ("", "0")


def test_without_tailscale_port_80_is_never_published(tmp_path: Path) -> None:
    """PALAIA_NO_TAILSCALE=1 binds 0.0.0.0; that path stays as it is."""
    assert _choose_port80(tmp_path, [], "0.0.0.0") == ("", "0")


def test_before_the_join_only_listeners_on_every_address_count(tmp_path: Path) -> None:
    """The setup page runs before the tailnet address exists."""
    script = _function("port80_free") + 'port80_free ""\n'
    _ss(tmp_path, ["127.0.0.1:80", "192.0.2.5:80"])
    assert _run(script, {"SUDO": ""}, tmp_path).returncode == 0
    _ss(tmp_path, ["0.0.0.0:80"])
    assert _run(script, {"SUDO": ""}, tmp_path).returncode != 0


def test_the_hub_is_published_with_the_port_80_choice(tmp_path: Path) -> None:
    """The container really gets the publish chosen above (and the boot unit
    later restarts that same container, so it stays)."""
    _stub(tmp_path, "docker", f'echo "$*" >> "{tmp_path / "docker.log"}"\n')
    result = _start_hub(tmp_path, "-p 100.64.0.7:80:8420")
    assert result.returncode == 0, result.stderr
    calls = (tmp_path / "docker.log").read_text(encoding="utf-8").splitlines()
    assert len(calls) == 1
    assert "-p 100.64.0.7:8420:8420 -p 100.64.0.7:80:8420 -p 127.0.0.1:8420:8420" in calls[0]


@pytest.mark.parametrize(
    ("bind", "ports", "publish"),
    [
        ("100.64.0.7", '{"8420/tcp":{},"8422/tcp":{},"8423/tcp":{}}', "-p 127.0.0.1:8430:8423"),
        # An image from before the tunnel door.
        ("100.64.0.7", '{"8420/tcp":{},"8422/tcp":{}}', "-p 127.0.0.1:8430:8420"),
        ("0.0.0.0", '{"8423/tcp":{}}', ""),
    ],
)
def test_a_tunnel_on_the_server_gets_a_door_of_its_own(
    tmp_path: Path, bind: str, ports: str, publish: str
) -> None:
    """Issue #1449: only what the server's loopback publishes leads to the door
    that takes the caller's address from the tunnel."""
    _stub(tmp_path, "docker", f"echo '{ports}'\n")
    result = _run(
        _function("choose_loopback_publish") + 'choose_loopback_publish; echo "$LOOPBACK_PUBLISH"',
        {**HUB_ENV, "BIND_ADDR": bind, "PORT": "8430"},
        tmp_path,
    )
    assert result.stdout.strip() == publish, result.stderr


@pytest.mark.parametrize(("bind", "door"), [("100.64.0.7", "1"), ("0.0.0.0", "0")])
def test_the_hub_learns_whether_a_tunnel_has_a_door_of_its_own(
    tmp_path: Path, bind: str, door: str
) -> None:
    _stub(tmp_path, "docker", f'for a in "$@"; do echo "$a"; done >> "{tmp_path / "docker.log"}"\n')
    result = _run(
        HELPERS
        + _function("rerun_options")
        + _function("choose_loopback_publish")
        + _function("run_hub")
        + "choose_loopback_publish; run_hub\n",
        {**HUB_ENV, "HTTP_PUBLISH": "", "BIND_ADDR": bind},
        tmp_path,
    )
    assert result.returncode == 0, result.stderr
    assert f"PALAIA_TUNNEL_DOOR={door}" in (tmp_path / "docker.log").read_text().splitlines()


HUB_ENV = {
    "SUDO": "",
    "DOCKER": "docker",
    "CONTAINER_NAME": "palaia",
    "BIND_ADDR": "100.64.0.7",
    "PORT": "8420",
    "CLOUD_PORT": "8422",
    "CLOUD_URL": "",
    "VOLUME": "palaia_home",
    "IMAGE": "ghcr.io/byte5ai/palaia:beta",
    "LOOPBACK_PUBLISH": "-p 127.0.0.1:8420:8420",
    "TUNNEL_DOOR": "1",
}


def test_the_hub_learns_how_it_was_installed_and_how_to_run_that_again(tmp_path: Path) -> None:
    """#822: without an update button the dashboard shows the one line that
    updates this install, so the hub is told it came from this installer and
    with which options a re-run finds it again (never a key or code; the
    data it finds by itself). PALAIA_INSTALL, never PALAIA_DEPLOYMENT: this
    installer also starts palaia 3.0.0-rc15 and older, which refuse a
    deployment value they don't know."""
    _stub(tmp_path, "docker", f'for a in "$@"; do echo "$a"; done >> "{tmp_path / "docker.log"}"\n')
    result = _run(
        HELPERS + _function("rerun_options") + _function("run_hub") + "run_hub\n",
        {
            **HUB_ENV,
            "HTTP_PUBLISH": "",
            "CONTAINER_NAME": "hub",
            "PALAIA_NO_TAILSCALE": "1",
            "PALAIA_TS_HOSTNAME": "mcp",
            "PALAIA_VOLUME": "/srv/my data",
            "PALAIA_TSKEY": "tskey-auth-secret",
            "PALAIA_SETUP_CODE": "ABCD-EFGH-IJKL",
        },
        tmp_path,
    )
    assert result.returncode == 0, result.stderr
    args = (tmp_path / "docker.log").read_text(encoding="utf-8").splitlines()
    assert args[args.index("PALAIA_INSTALL=installer") - 1] == "-e"
    options = "PALAIA_INSTALL_OPTIONS=PALAIA_CONTAINER_NAME=hub PALAIA_NO_TAILSCALE=1 "
    options += "PALAIA_TS_HOSTNAME=mcp "
    assert args[args.index(options) - 1] == "-e"
    assert not any("PALAIA_DEPLOYMENT" in arg for arg in args)
    assert not any("tskey" in arg or "ABCD" in arg or "my data" in arg for arg in args)


def test_the_update_helper_and_the_hub_share_one_list_of_rerun_options() -> None:
    text = SCRIPT.read_text(encoding="utf-8")
    assert text.count('echo "PALAIA_NO_TAILSCALE=1"') == 1
    assert text.count("$(rerun_options)\n") == 1
    assert "rerun_options | grep -v '^PALAIA_VOLUME='" in _function("run_hub")


# --- The backup folder (issue #1057) ----------------------------------------
# The hub gets a folder of the server as /backups on every run, so a backup
# target with `path: /backups` works, and keeps working after an update (the
# update button runs the installer again). One folder per container name; a
# missing one is made for the hub's user alone, one that is there (a drive
# mounted there) keeps its owner and mode.


def _prepare_backup_dir(
    tmp_path: Path, folder: Path, name: str = "palaia", install_fails: bool = False
) -> tuple[subprocess.CompletedProcess[str], list[str]]:
    """Runs prepare_backup_dir() against ``folder``; `install` records the
    owner it is asked for (setting it needs root) and makes the folder."""
    calls = tmp_path / "install.log"
    real = shutil.which("install")
    assert real
    _stub(
        tmp_path,
        "install",
        f'echo "install $*" >> "{calls}"\n'
        + ("exit 1\n" if install_fails else "")
        + 'args=""; for a in "$@"; do case "$prev" in -o|-g) ;; *) case "$a" in -o|-g) ;; '
        '*) args="$args \\"$a\\"" ;; esac ;; esac; prev="$a"; done\n'
        f'eval "exec {real} $args"\n',
    )
    result = _run(
        HELPERS
        + _function("prepare_backup_dir")
        + 'BACKUP_MOUNT=""\nprepare_backup_dir\nstatus=$?\n'
        + 'echo "mount=$BACKUP_MOUNT"\nexit $status\n',
        {"SUDO": "", "CONTAINER_NAME": name, "BACKUP_DIR": str(folder)},
        tmp_path,
    )
    made = calls.read_text(encoding="utf-8").splitlines() if calls.exists() else []
    return result, made


def test_a_missing_backup_folder_is_made_for_the_hubs_user_alone(tmp_path: Path) -> None:
    folder = tmp_path / "var" / "lib" / "palaia" / "backups" / "palaia"
    result, made = _prepare_backup_dir(tmp_path, folder)
    assert result.returncode == 0, result.stderr
    assert made == [f"install -d -m 0700 -o 1000 -g 1000 {folder}"]
    assert folder.stat().st_mode & 0o777 == 0o700
    assert result.stdout.splitlines()[-1] == f"mount=-v {folder}:/backups"


def test_a_backup_folder_that_is_there_stays_as_it_is(tmp_path: Path) -> None:
    """A drive or share mounted there keeps its owner and mode; a re-run (an
    update) mounts it again."""
    folder = tmp_path / "drive"
    folder.mkdir()
    folder.chmod(0o750)
    result, made = _prepare_backup_dir(tmp_path, folder)
    assert result.returncode == 0, result.stderr
    assert made == []
    assert folder.stat().st_mode & 0o777 == 0o750
    assert result.stdout.splitlines()[-1] == f"mount=-v {folder}:/backups"


def test_a_backup_folder_that_cannot_be_made_leaves_the_hub_without_the_mount(
    tmp_path: Path,
) -> None:
    folder = tmp_path / "backups" / "palaia"
    result, _ = _prepare_backup_dir(tmp_path, folder, install_fails=True)
    assert result.returncode != 0
    assert result.stdout.splitlines()[-1] == "mount="


@pytest.mark.parametrize("name", ["../etc", ".hidden", "-x", "a/b", "a b", ""])
def test_a_container_name_docker_refuses_makes_no_folder(tmp_path: Path, name: str) -> None:
    folder = tmp_path / "backups" / name
    result, made = _prepare_backup_dir(tmp_path, folder, name=name)
    assert result.returncode != 0
    assert made == []
    assert not (tmp_path / "backups").exists()
    assert result.stdout.splitlines()[-1] == "mount="


def test_each_hub_has_a_backup_folder_of_its_own() -> None:
    """keep_last deletes every palaia backup file in its folder beyond its
    number, so two hubs on one server must never share one."""
    text = SCRIPT.read_text(encoding="utf-8")
    assert 'BACKUP_DIR="/var/lib/palaia/backups/${CONTAINER_NAME}"' in text
    assert text.index('CONTAINER_NAME="${PALAIA_CONTAINER_NAME:-palaia}"') < text.index(
        "BACKUP_DIR="
    )


def test_the_hub_gets_the_backup_folder_as_backups(tmp_path: Path) -> None:
    _stub(tmp_path, "docker", f'for a in "$@"; do echo "$a"; done >> "{tmp_path / "docker.log"}"\n')
    result = _run(
        HELPERS + _function("rerun_options") + _function("run_hub") + "run_hub\n",
        {
            **HUB_ENV,
            "HTTP_PUBLISH": "",
            "BACKUP_MOUNT": "-v /var/lib/palaia/backups/palaia:/backups",
        },
        tmp_path,
    )
    assert result.returncode == 0, result.stderr
    args = (tmp_path / "docker.log").read_text(encoding="utf-8").splitlines()
    assert args[args.index("/var/lib/palaia/backups/palaia:/backups") - 1] == "-v"
    # The container's posture does not change for it.
    assert "--read-only" in args and "no-new-privileges:true" in args
    assert args[args.index("--cap-drop") + 1] == "ALL"


def test_the_backup_folder_is_ready_before_the_hub_starts() -> None:
    """Made before every start of the hub, after an old container is gone,
    and a failure only warns: palaia still starts."""
    text = SCRIPT.read_text(encoding="utf-8")
    call = text.index("if prepare_backup_dir </dev/null; then")
    assert text.index('$DOCKER rm -f "${CONTAINER_NAME}" >/dev/null\nfi') < call
    assert call < text.index("start_hub || die")
    after = text[call : text.index("\nfi\n", call)]
    assert "WARNING: could not create the backup folder" in after and "die" not in after


def test_the_docs_name_the_backup_folder_the_installer_mounts() -> None:
    """The backup page and the deploy README tell installer and Pi users the
    folder and the path for config.yaml the installer really uses."""
    v3 = SCRIPT.parents[1]
    docs = (v3 / "site/docs/src/content/docs/backup-restore.md").read_text(encoding="utf-8")
    readme = (v3 / "deploy/README.md").read_text(encoding="utf-8")
    text = SCRIPT.read_text(encoding="utf-8")
    assert 'BACKUP_DIR="/var/lib/palaia/backups/${CONTAINER_NAME}"' in text
    assert "`/var/lib/palaia/backups/palaia`" in docs and "`path: /backups`" in docs
    assert "`/var/lib/palaia/backups/<container name>`" in readme
    assert "mounted as `/backups`" in readme
    assert "cannot be added" not in docs


def _start_hub(tmp_path: Path, http_publish: str) -> subprocess.CompletedProcess[str]:
    return _run(
        HELPERS
        + _function("rerun_options")
        + _function("run_hub")
        + _function("start_hub")
        + 'start_hub\nstatus=$?\necho "port80=$PORT80 publish=$HTTP_PUBLISH"\nexit $status\n',
        {**HUB_ENV, "HTTP_PUBLISH": http_publish, "PORT80": "1" if http_publish else "0"},
        tmp_path,
    )


def _docker_failing_on(tmp_path: Path, message: str) -> None:
    """`docker run` fails with ``message`` while the port-80 publish is in its arguments."""
    _stub(
        tmp_path,
        "docker",
        f'echo "$*" >> "{tmp_path / "docker.log"}"\n'
        'case "$1 $*" in\n'
        f'  run*"-p 100.64.0.7:80:8420"*) echo "{message}" >&2; exit 125 ;;\n'
        "esac\n",
    )


def test_a_port_80_taken_since_the_check_is_retried_without_it(tmp_path: Path) -> None:
    _docker_failing_on(
        tmp_path,
        "docker: Error response from daemon: driver failed programming external "
        "connectivity on endpoint palaia: Bind for 100.64.0.7:80 failed: "
        "port is already allocated.",
    )
    result = _start_hub(tmp_path, "-p 100.64.0.7:80:8420")
    assert result.returncode == 0, result.stderr
    assert result.stdout.splitlines()[-1] == "port80=0 publish="
    calls = (tmp_path / "docker.log").read_text(encoding="utf-8").splitlines()
    assert [call.split()[0] for call in calls] == ["run", "rm", "run"]
    assert "100.64.0.7:80:8420" in calls[0]
    assert calls[1] == "rm -f palaia"
    assert ":80:8420" not in calls[2]


def test_another_start_failure_is_not_retried(tmp_path: Path) -> None:
    _docker_failing_on(tmp_path, "docker: Error response from daemon: no space left on device.")
    result = _start_hub(tmp_path, "-p 100.64.0.7:80:8420")
    assert result.returncode != 0
    assert "no space left on device" in result.stderr
    calls = (tmp_path / "docker.log").read_text(encoding="utf-8").splitlines()
    assert len(calls) == 1


def _report_address(
    tmp_path: Path, answer: str, bind: str = "100.64.0.7", port80: str = "1"
) -> list[str]:
    """Run report_address() with `python3` standing in for setup-page.py."""
    (tmp_path / "answer.txt").write_text(answer, encoding="utf-8")
    _stub(
        tmp_path,
        "python3",
        f'echo "$*" > "{tmp_path / "args.txt"}"\ncat "{tmp_path / "answer.txt"}"\n',
    )
    result = _run(
        HELPERS + _function("report_address") + "report_address\n",
        {
            "SUDO": "",
            "BIND_ADDR": bind,
            "PORT": "8420",
            "PORT80": port80,
            "URL": f"http://{bind}:8420/",
        },
        tmp_path,
    )
    assert result.returncode == 0, result.stderr
    return result.stdout.splitlines()


DONE = "palaia: done ✓  Open {} from any device on your tailnet to finish setup."


@pytest.mark.parametrize("port80", ["1", "0"])
def test_the_last_line_names_palaia_instead_of_its_number(tmp_path: Path, port80: str) -> None:
    """#619/#620: the installer's last line is what the person opens, and the
    first sign-in is tied to it — the name, and the full name next to it. The
    address step is told whether port 80 was really published."""
    lines = _report_address(
        tmp_path,
        "address=http://palaia/\nfull_address=http://palaia.tail1234.ts.net/\naddress_note=\n",
        port80=port80,
    )
    assert lines == [
        DONE.format("http://palaia/"),
        "palaia:   full name: http://palaia.tail1234.ts.net/",
    ]
    args = (tmp_path / "args.txt").read_text(encoding="utf-8").split()
    assert args == ["/opt/palaia/setup-page.py", "address", "--port", "8420", "--port-80", port80]


def test_without_magicdns_the_last_line_keeps_the_number_and_says_why(tmp_path: Path) -> None:
    note = "Your Tailscale network has MagicDNS turned off, so palaia has no name there."
    lines = _report_address(
        tmp_path, f"address=http://100.64.0.7:8420/\nfull_address=\naddress_note={note}\n"
    )
    assert lines == [DONE.format("http://100.64.0.7:8420/"), f"palaia:   {note}"]


def test_no_answer_keeps_the_address_the_installer_had(tmp_path: Path) -> None:
    assert _report_address(tmp_path, "") == [DONE.format("http://100.64.0.7:8420/")]


def test_without_tailscale_nothing_asks_tailscale(tmp_path: Path) -> None:
    """PALAIA_NO_TAILSCALE=1 binds 0.0.0.0 and has no setup page to ask."""
    lines = _report_address(tmp_path, "address=http://palaia/\n", bind="0.0.0.0")
    assert lines == [DONE.format("http://0.0.0.0:8420/")]
    assert not (tmp_path / "args.txt").exists()


def test_a_new_server_joins_the_tailnet_as_palaia() -> None:
    """One name, `palaia` (#619): the tailnet name people type (`http://palaia/`)
    and the container's name.

    Both the key path (the installer's own `tailscale up`) and the setup page
    (its `--hostname` default, which the installer passes through) use it.
    """
    text = SCRIPT.read_text(encoding="utf-8")
    for line in (
        'HOSTNAME_TS="${PALAIA_TS_HOSTNAME:-palaia}"',
        'CONTAINER_NAME="${PALAIA_CONTAINER_NAME:-palaia}"',
    ):
        assert re.search(rf"^{re.escape(line)}$", text, re.MULTILINE), line
    assert 'parser.add_argument("--hostname", default="palaia")' in text
    page = (SCRIPT.parent / "setup-page.py").read_text(encoding="utf-8")
    assert 'parser.add_argument("--hostname", default="palaia")' in page


# --- #621: each tailnet device keeps its own address -------------------------


def _source_settings() -> str:
    """The installer's own SOURCE_* lines, so the tests use its paths and names."""
    lines = re.findall(r"^SOURCE_[A-Z_]+=.*$", SCRIPT.read_text(encoding="utf-8"), re.M)
    assert lines, "get-palaia.sh no longer sets SOURCE_RULES and friends"
    return "\n".join(lines) + "\n"


def _keep_tailnet_source(
    tmp_path: Path, *, bind: str, http_publish: str, nft: bool = True, load_ok: bool = True
) -> subprocess.CompletedProcess[str]:
    """keep_tailnet_source() with stand-ins for systemctl, nft and apt-get, on
    a PATH without the machine's own tools, under paths inside tmp_path."""
    tools = tmp_path / "tools"
    tools.mkdir(exist_ok=True)
    for tool in ("sh", "cat", "tee", "mkdir", "dirname", "rm"):
        found = shutil.which(tool)
        assert found, f"{tool} is needed to run this test"
        if not (tools / tool).exists():
            (tools / tool).symlink_to(found)
    calls = tmp_path / "calls.log"
    _stub(
        tmp_path,
        "systemctl",
        f'echo "systemctl $*" >> "{calls}"\n'
        + ("" if load_ok else '[ "$1" = restart ] && exit 1\n'),
    )
    _stub(tmp_path, "apt-get", f'echo "apt-get $*" >> "{calls}"\nexit 100\n')
    if nft:
        _stub(tmp_path, "nft", f'echo "nft $*" >> "{calls}"\n')
    (tmp_path / "systemd").mkdir(exist_ok=True)
    paths = (
        f'SOURCE_RULES="{tmp_path}/opt/tailnet-source-palaia.nft"\n'
        f'SOURCE_UNIT_FILE="{tmp_path}/systemd/palaia-tailnet-source@.service"\n'
    )
    return subprocess.run(
        [
            "sh",
            "-c",
            HELPERS
            + 'CONTAINER_NAME="palaia"\n'
            + _source_settings()
            + paths
            + _function("tailnet_source_rules")
            + _function("tailnet_source_unit")
            + _function("keep_tailnet_source")
            + "keep_tailnet_source\necho after\n",
        ],
        env={
            "PATH": f"{tmp_path / 'bin'}{os.pathsep}{tools}",
            "SUDO": "",
            "BIND_ADDR": bind,
            "PORT": "8420",
            "HTTP_PUBLISH": http_publish,
        },
        capture_output=True,
        text=True,
        timeout=30,
        check=False,
    )


def _calls(tmp_path: Path) -> list[str]:
    log = tmp_path / "calls.log"
    return log.read_text(encoding="utf-8").splitlines() if log.exists() else []


@pytest.mark.parametrize(
    ("http_publish", "ports"),
    [("-p 100.64.0.7:80:8420", "{ 8420, 80 }"), ("", "{ 8420 }")],
)
def test_the_tailnet_rule_covers_exactly_the_ports_palaia_publishes(
    tmp_path: Path, http_publish: str, ports: str
) -> None:
    """Port 80 only when palaia has it: another program's port 80 is not ours
    to change."""
    result = _keep_tailnet_source(tmp_path, bind="100.64.0.7", http_publish=http_publish)
    assert result.returncode == 0, result.stderr
    rules = (tmp_path / "opt" / "tailnet-source-palaia.nft").read_text(encoding="utf-8")
    rule = next(line for line in rules.splitlines() if "meta mark set" in line)
    assert "ct original ip daddr 100.64.0.7 " in rule
    assert f"ct original proto-dst {ports} " in rule


def test_the_tailnet_rule_is_loaded_now_and_at_every_boot(tmp_path: Path) -> None:
    result = _keep_tailnet_source(tmp_path, bind="100.64.0.7", http_publish="")
    assert result.returncode == 0, result.stderr
    assert "WARNING" not in result.stdout
    # restart, not start: a re-run must load the file it just rewrote.
    assert _calls(tmp_path) == [
        "systemctl daemon-reload",
        "systemctl enable palaia-tailnet-source@palaia.service",
        "systemctl restart palaia-tailnet-source@palaia.service",
    ]
    unit = (tmp_path / "systemd" / "palaia-tailnet-source@.service").read_text(encoding="utf-8")
    assert "WantedBy=multi-user.target" in unit


def test_the_boot_unit_loads_and_removes_what_the_installer_writes(tmp_path: Path) -> None:
    """The unit names the file and the table through %i; both must be the ones
    the installer uses for this container."""
    result = _run(
        HELPERS
        + 'CONTAINER_NAME="palaia"\n'
        + _source_settings()
        + _function("tailnet_source_unit")
        + "tailnet_source_unit /usr/sbin/nft\n"
        + 'echo "rules=$SOURCE_RULES"\necho "table=$SOURCE_TABLE"\n',
        {},
        tmp_path,
    )
    assert result.returncode == 0, result.stderr
    out = result.stdout.replace("%i", "palaia")
    rules = re.search(r"^rules=(.*)$", out, re.M)
    table = re.search(r"^table=(.*)$", out, re.M)
    assert rules and table
    assert f"ExecStart=/usr/sbin/nft -f {rules.group(1)}\n" in out
    assert f"ExecStop=/usr/sbin/nft delete table {table.group(1)}\n" in out
    assert "Type=oneshot\nRemainAfterExit=yes\n" in out


def test_without_nft_the_install_goes_on_and_says_what_is_missing(tmp_path: Path) -> None:
    result = _keep_tailnet_source(tmp_path, bind="100.64.0.7", http_publish="", nft=False)
    assert result.returncode == 0, result.stderr
    assert result.stdout.strip().endswith("after")
    assert "apt-get install -y nftables" in _calls(tmp_path)
    assert "WARNING: nft is not available" in result.stdout
    assert not (tmp_path / "opt").exists()


def test_a_rule_that_does_not_load_is_reported(tmp_path: Path) -> None:
    result = _keep_tailnet_source(tmp_path, bind="100.64.0.7", http_publish="", load_ok=False)
    assert result.returncode == 0, result.stderr
    assert "WARNING: could not load" in result.stdout
    assert result.stdout.strip().endswith("after")


def test_off_the_tailnet_a_rule_from_an_earlier_install_goes(tmp_path: Path) -> None:
    """PALAIA_NO_TAILSCALE=1 after a tailnet install: nothing of #621 stays."""
    (tmp_path / "opt").mkdir()
    (tmp_path / "opt" / "tailnet-source-palaia.nft").write_text("old\n", encoding="utf-8")
    result = _keep_tailnet_source(tmp_path, bind="0.0.0.0", http_publish="")
    assert result.returncode == 0, result.stderr
    assert not (tmp_path / "opt" / "tailnet-source-palaia.nft").exists()
    assert _calls(tmp_path) == [
        "systemctl disable --now palaia-tailnet-source@palaia.service",
        "nft delete table ip palaia_source_palaia",
    ]


def test_without_tailscale_and_no_earlier_rule_nothing_is_touched(tmp_path: Path) -> None:
    result = _keep_tailnet_source(tmp_path, bind="0.0.0.0", http_publish="")
    assert result.returncode == 0, result.stderr
    assert _calls(tmp_path) == []
    assert not (tmp_path / "opt").exists()


# --- #646: the install runs on its own, apart from the session that started it


LAUNCH_TOOLS = (
    "sh", "cat", "tr", "grep", "sleep", "tail", "mkdir", "mv", "rm", "chmod",
    "dirname", "sed", "setsid", "touch", "printf", "env",
)  # fmt: skip


def _launcher(tmp_path: Path) -> str:
    """get-palaia.sh's launcher part (everything before the install text),
    with its files under ``tmp_path``."""
    text = SCRIPT.read_text(encoding="utf-8")
    runner = re.search(r"^INSTALL_RUNNER='.*?'$", text, re.S | re.M)
    variables = re.search(r'^INSTALL_VARS=".*?"$', text, re.S | re.M)
    check_vars = re.search(r'^CHECK_VARS=".*?"$', text, re.S | re.M)
    assert runner and variables and check_vars, (
        "get-palaia.sh no longer sets INSTALL_RUNNER, INSTALL_VARS and CHECK_VARS"
    )
    run = tmp_path / "run"
    run.mkdir(exist_ok=True)
    paths = (
        f'INSTALLER_FILE="{tmp_path}/opt/installer.sh"\n'
        f'INSTALL_LOG="{tmp_path}/install.log"\n'
        f'INSTALL_ENV="{run}/palaia-install.env"\n'
        f'INSTALL_PID="{run}/palaia-install.pid"\n'
        f'INSTALL_STATUS="{run}/palaia-install.status"\n'
        'INSTALL_UNIT="palaia-install"\n'
    )
    functions = "".join(
        _function(name)
        for name in (
            "launch_options",
            "launch_running",
            "launch_claim",
            "launch_start",
            "launch_follow",
            "launch_drop_keyfile",
            "launch_abort",
            "launch_check",
            "launch",
        )
    )
    return (
        "set -eu\n"
        + HELPERS
        + 'SUDO=""\n'
        + paths
        + runner.group(0)
        + "\n"
        + variables.group(0)
        + "\n"
        + check_vars.group(0)
        + "\n"
        + "LAUNCHED=0\nCLAIMED=0\n"
        + functions
        + 'launch < "$PAYLOAD"\n'
    )


def _launch_env(tmp_path: Path, payload: Path, *, systemd_run: bool) -> dict[str, str]:
    tools = tmp_path / "tools"
    tools.mkdir(exist_ok=True)
    for tool in LAUNCH_TOOLS:
        found = shutil.which(tool)
        if found is None:
            pytest.skip(f"{tool} is needed to run this test")
        if not (tools / tool).exists():
            (tools / tool).symlink_to(found)
    if systemd_run:
        # Stands in for systemd-run: records the call, then runs the command
        # after the options the way the service would — apart, with no
        # terminal, and with systemd's expansion of its command line ($$ is
        # a $, $NAME and ${NAME} the variable's value: empty here).
        runner = tmp_path / "systemd-run.py"
        calls = str(tmp_path / "systemd-run.log")
        runner.write_text(
            "import os, re, sys\n"
            f"open({calls!r}, 'a').write(' '.join(sys.argv[1:]) + '\\n')\n"
            "args = sys.argv[sys.argv.index('/bin/sh'):]\n"
            "expand = lambda a: re.sub(r'\\$(\\$|\\{\\w+\\}|\\w+)',"
            " lambda m: '$' if m.group(1) == '$' else '', a)\n"
            "if os.fork() == 0:\n"
            "    os.setsid()\n"
            "    fd = os.open(os.devnull, os.O_RDWR)\n"
            "    for n in (0, 1, 2): os.dup2(fd, n)\n"
            "    os.execvp(args[0], [expand(a) for a in args])\n",
            encoding="utf-8",
        )
        _stub(tmp_path, "systemd-run", f'exec "{sys.executable}" "{runner}" "$@"\n')
    # Stands in for sync (#829): notes what the status file held when the
    # runner flushed the disks, instead of flushing this machine's.
    _stub(
        tmp_path,
        "sync",
        f'printf "sync, status=%s\\n" "$(cat "{_status_file(tmp_path)}" 2>/dev/null || echo none)"'
        f' >> "{_order_log(tmp_path)}"\n',
    )
    return {"PATH": f"{tmp_path / 'bin'}{os.pathsep}{tools}", "PAYLOAD": str(payload)}


def _status_file(tmp_path: Path) -> Path:
    return tmp_path / "run" / "palaia-install.status"


def _order_log(tmp_path: Path) -> Path:
    """What the runner's stubbed sync and rm saw, in the order they ran."""
    return tmp_path / "order.log"


def _payload(tmp_path: Path, body: str, name: str = "payload.sh", *, complete: bool = True) -> Path:
    path = tmp_path / name
    path.write_text(
        "#!/bin/sh\n" + body + ("# palaia installer: end\n" if complete else ""), encoding="utf-8"
    )
    return path


TICKING = (
    'echo "install started, code=${PALAIA_SETUP_CODE:-none}"\n'
    "i=0\n"
    'while [ "$i" -lt 40 ]; do echo "step $i"; i=$((i + 1)); sleep 0.05; done\n'
    'echo "palaia: done ✓  Open http://palaia/ from any device on your tailnet to finish setup."\n'
    "exit ${PAYLOAD_EXIT:-0}\n"
)


def _wait_for(path: Path, seconds: float = 20) -> None:
    deadline = time.monotonic() + seconds
    while not path.exists():
        assert time.monotonic() < deadline, f"{path} never appeared"
        time.sleep(0.05)


def _wait_until_gone(path: Path, seconds: float = 20) -> None:
    deadline = time.monotonic() + seconds
    while path.exists():
        assert time.monotonic() < deadline, f"{path} never went away"
        time.sleep(0.05)


@pytest.mark.parametrize("systemd_run", [False, True])
def test_the_install_finishes_after_the_session_that_started_it_is_gone(
    tmp_path: Path, systemd_run: bool
) -> None:
    """#646: `ssh server 'curl … | sh'` ends (timeout, dropped connection):
    its output pipe closes. The install goes on to its end, its log has every
    line, and its status is kept for whoever looks next.

    #750: the runner writes the status, then removes its pid file; whoever
    waits for the end waits for the pid file to go. A slow `rm` (1 s here)
    turned that gap into a flaky check. #829: before the status, `sync`."""
    if systemd_run and not Path("/run/systemd/system").is_dir():
        pytest.skip("the systemd-run path is taken only where systemd runs")
    payload = _payload(tmp_path, TICKING)
    env = {**_launch_env(tmp_path, payload, systemd_run=systemd_run)}
    status = _status_file(tmp_path)
    pidfile = tmp_path / "run" / "palaia-install.pid"
    real_rm = shutil.which("rm")
    _stub(
        tmp_path,
        "rm",
        'for a in "$@"; do case "$a" in */palaia-install.pid)\n'
        f'  printf "pid file goes, status=%s\\n" "$(cat "{status}" 2>/dev/null || echo none)"'
        f' >> "{_order_log(tmp_path)}"\n'
        "  sleep 1 ;;\n"
        "esac; done\n"
        f'exec "{real_rm}" "$@"\n',
    )
    env["PALAIA_SETUP_CODE"] = "ABCD-EFGH-JKLM"
    proc = subprocess.Popen(
        ["sh", "-c", _launcher(tmp_path)],
        env=env,
        stdout=subprocess.PIPE,
        stderr=subprocess.STDOUT,
        text=True,
    )
    assert proc.stdout is not None
    seen = ""
    while "step 1" not in seen:
        line = proc.stdout.readline()
        assert line, f"the command ended before the install showed progress: {seen!r}"
        seen += line
    assert "the install runs on its own now" in seen
    proc.stdout.close()  # the session is gone
    proc.wait(timeout=30)

    _wait_for(status)
    _wait_until_gone(pidfile)  # the runner is done once its pid file is gone
    assert status.read_text(encoding="utf-8").strip() == "0"
    # Flushed while no status existed; the pid file went once it was complete.
    assert _order_log(tmp_path).read_text(encoding="utf-8").splitlines() == [
        "sync, status=none",
        "pid file goes, status=0",
    ]
    log = (tmp_path / "install.log").read_text(encoding="utf-8")
    assert "install started, code=ABCD-EFGH-JKLM" in log
    assert "step 39" in log
    assert "palaia: done ✓  Open http://palaia/" in log
    assert stat.S_IMODE((tmp_path / "install.log").stat().st_mode) == 0o600
    # The options file is gone.
    assert not (tmp_path / "run" / "palaia-install.env").exists()
    if systemd_run:
        call = (tmp_path / "systemd-run.log").read_text(encoding="utf-8")
        assert "--unit=palaia-install" in call
        assert "--collect" in call
        assert "ABCD-EFGH-JKLM" not in call  # options never on a command line


def test_while_it_runs_the_command_shows_the_progress_and_ends_with_it(tmp_path: Path) -> None:
    payload = _payload(tmp_path, TICKING)
    env = {**_launch_env(tmp_path, payload, systemd_run=False), "PAYLOAD_EXIT": "0"}
    result = subprocess.run(
        ["sh", "-c", _launcher(tmp_path)],
        env=env,
        capture_output=True,
        text=True,
        timeout=60,
        check=False,
    )
    assert result.returncode == 0, result.stderr
    lines = result.stdout.splitlines()
    assert "step 39" in lines
    assert lines[-1].startswith("palaia: done ✓  Open")


def test_its_exit_status_is_the_commands(tmp_path: Path) -> None:
    payload = _payload(tmp_path, 'echo "palaia: ERROR: something failed" >&2\nexit 1\n')
    result = subprocess.run(
        ["sh", "-c", _launcher(tmp_path)],
        env=_launch_env(tmp_path, payload, systemd_run=False),
        capture_output=True,
        text=True,
        timeout=60,
        check=False,
    )
    assert result.returncode == 1
    assert "palaia: ERROR: something failed" in result.stdout


def test_a_second_command_shows_the_running_install_instead_of_starting_one(
    tmp_path: Path,
) -> None:
    """#646: a rerun while an install runs attaches to it: no second install,
    no traceback, no "run again" — and a key file given to it is not left
    behind."""
    first = _payload(tmp_path, TICKING.replace("sleep 0.05", "sleep 0.1"), "first.sh")
    env = {**_launch_env(tmp_path, first, systemd_run=False), "PAYLOAD_EXIT": "3"}
    started = subprocess.Popen(
        ["sh", "-c", _launcher(tmp_path)],
        env=env,
        stdout=subprocess.DEVNULL,
        stderr=subprocess.DEVNULL,
    )
    pidfile = tmp_path / "run" / "palaia-install.pid"
    deadline = time.monotonic() + 20
    while not (pidfile.exists() and pidfile.read_text(encoding="utf-8").strip().isdigit()):
        assert time.monotonic() < deadline, "the first install never started"
        time.sleep(0.05)

    second = _payload(tmp_path, f'touch "{tmp_path / "second-ran"}"\n', "second.sh")
    key = tmp_path / "tskey"
    key.write_text("tskey-auth-synthetic", encoding="utf-8")
    result = subprocess.run(
        ["sh", "-c", _launcher(tmp_path)],
        env={**env, "PAYLOAD": str(second), "PALAIA_TSKEY_FILE": str(key)},
        capture_output=True,
        text=True,
        timeout=60,
        check=False,
    )
    started.wait(timeout=30)
    assert "still running" in result.stdout
    assert "install started" in result.stdout  # its progress from the start
    assert "step 39" in result.stdout
    assert result.returncode == 3  # the running install's own result
    assert not (tmp_path / "second-ran").exists()
    assert "second-ran" not in (tmp_path / "opt" / "installer.sh").read_text(encoding="utf-8")
    assert not key.exists()


def test_after_an_install_ended_the_command_starts_a_new_one(tmp_path: Path) -> None:
    once = _payload(tmp_path, f'echo run >> "{tmp_path / "runs"}"\n')
    env = _launch_env(tmp_path, once, systemd_run=False)
    for _ in range(2):
        result = subprocess.run(
            ["sh", "-c", _launcher(tmp_path)],
            env=env,
            capture_output=True,
            text=True,
            timeout=60,
            check=False,
        )
        assert result.returncode == 0, result.stdout + result.stderr
    assert (tmp_path / "runs").read_text(encoding="utf-8") == "run\nrun\n"


def test_a_pid_file_left_by_a_killed_install_does_not_block_the_next(tmp_path: Path) -> None:
    (tmp_path / "run").mkdir()
    gone = subprocess.Popen(["true"])
    gone.wait()
    (tmp_path / "run" / "palaia-install.pid").write_text(f"{gone.pid}\n", encoding="utf-8")
    once = _payload(tmp_path, f'touch "{tmp_path / "ran"}"\n')
    result = subprocess.run(
        ["sh", "-c", _launcher(tmp_path)],
        env=_launch_env(tmp_path, once, systemd_run=False),
        capture_output=True,
        text=True,
        timeout=60,
        check=False,
    )
    assert result.returncode == 0, result.stdout + result.stderr
    assert (tmp_path / "ran").exists()


def test_an_install_that_arrived_cut_short_never_runs(tmp_path: Path) -> None:
    cut = _payload(tmp_path, f'touch "{tmp_path / "ran"}"\n', complete=False)
    key = tmp_path / "tskey"
    key.write_text("tskey-auth-synthetic", encoding="utf-8")
    env = {**_launch_env(tmp_path, cut, systemd_run=False), "PALAIA_TSKEY_FILE": str(key)}
    result = subprocess.run(
        ["sh", "-c", _launcher(tmp_path)],
        env=env,
        capture_output=True,
        text=True,
        timeout=60,
        check=False,
    )
    assert result.returncode != 0
    assert "did not arrive complete" in result.stderr
    assert not (tmp_path / "ran").exists()
    assert sorted(p.name for p in (tmp_path / "run").iterdir()) == []
    assert not key.exists()


def test_the_options_reach_the_install_unchanged(tmp_path: Path) -> None:
    tricky = 'it\'s $HOME "quoted" `x` \\ end'
    payload = _payload(
        tmp_path,
        'printf "%s\\n" "$PALAIA_TS_LOGIN_SERVER" > "$OUT"\n'
        'printf "%s\\n" "${PALAIA_CLOUD-unset}" >> "$OUT"\n',
    )
    out = tmp_path / "seen"
    env = {
        **_launch_env(tmp_path, payload, systemd_run=False),
        "PALAIA_TS_LOGIN_SERVER": tricky,
    }
    script = _launcher(tmp_path).replace("set -eu\n", f'set -eu\nOUT="{out}"\n', 1)
    # OUT reaches the install only through the options file, like PALAIA_*.
    script = script.replace('INSTALL_VARS="', 'INSTALL_VARS="OUT ', 1)
    result = subprocess.run(
        ["sh", "-c", script], env=env, capture_output=True, text=True, timeout=60, check=False
    )
    assert result.returncode == 0, result.stdout + result.stderr
    assert out.read_text(encoding="utf-8") == f"{tricky}\nunset\n"


def _strip_heredocs(text: str) -> str:
    """The install's own text, without the files it writes (their variables
    are read by those files, not by the install)."""
    return re.sub(r"<<'([A-Z_]+)'\n.*?^\1$", "", text, flags=re.S | re.M)


def test_every_option_the_install_reads_is_passed_on() -> None:
    """The install runs in a service of its own: an option it reads but the
    command does not pass on would silently do nothing."""
    text = SCRIPT.read_text(encoding="utf-8")
    install = re.search(r"<<'PALAIA_INSTALLER'\n(.*?)^PALAIA_INSTALLER$", text, re.S | re.M)
    assert install, "get-palaia.sh no longer carries the install between PALAIA_INSTALLER lines"
    read = set(re.findall(r"\$\{(PALAIA_[A-Z_]+)", _strip_heredocs(install.group(1))))
    variables = re.search(r'^INSTALL_VARS="(.*?)"$', text, re.S | re.M)
    assert variables
    # The securing steps (#823) run the same text with their own options.
    harden = re.search(r'^HARDEN_VARS="(.*?)"$', text, re.S | re.M)
    assert harden
    assert read == set(variables.group(1).split()) | set(harden.group(1).split())
    assert {name for name in read if name.startswith("PALAIA_HARDEN")} <= set(
        harden.group(1).split()
    )


def test_the_install_text_ends_with_the_line_the_command_checks() -> None:
    text = SCRIPT.read_text(encoding="utf-8")
    install = re.search(r"<<'PALAIA_INSTALLER'\n(.*?)^PALAIA_INSTALLER$", text, re.S | re.M)
    assert install
    last = install.group(1).rstrip("\n").splitlines()[-1]
    assert f'!= "{last}" ]' in _function("launch")


def test_a_closed_output_pipe_still_removes_the_key_file(tmp_path: Path) -> None:
    """#646: dash ends on a closed pipe without running its EXIT trap; the
    install's own PIPE trap runs the clean-up."""
    text = SCRIPT.read_text(encoding="utf-8")
    traps = re.findall(r"^trap .*$", text.split("<<'PALAIA_INSTALLER'", 1)[1], re.M)
    assert traps
    key = tmp_path / "tskey"
    key.write_text("tskey-auth-synthetic", encoding="utf-8")
    script = (
        HELPERS
        + 'SUDO=""\n'
        + _function("fresh_unstage")
        + _function("fresh_restart")
        + _function("cleanup")
        + "\n".join(traps)
        + "\nwhile :; do echo still here; sleep 0.05; done\n"
    )
    proc = subprocess.Popen(
        ["sh", "-c", script],
        env={**os.environ, "KEYFILE": str(key), "UFW_OPENED": "0"},
        stdout=subprocess.PIPE,
        stderr=subprocess.DEVNULL,
        text=True,
    )
    assert proc.stdout is not None
    assert proc.stdout.readline().strip() == "still here"
    proc.stdout.close()
    proc.wait(timeout=30)
    assert not key.exists()


def _free_setup_port(tmp_path: Path, holders: dict[int, str]) -> subprocess.CompletedProcess[str]:
    """free_setup_port() with `ss` listing ``holders`` (pid → its command
    line) as listening on the port for as long as each process lives."""
    table = tmp_path / "holders.txt"
    table.write_text("".join(f"{pid} {args}\n" for pid, args in holders.items()), encoding="utf-8")
    _stub(
        tmp_path,
        "ss",
        f'while read -r pid args; do kill -0 "$pid" 2>/dev/null && '
        f'echo "LISTEN 0 5 0.0.0.0:8420 0.0.0.0:* users:((\\"x\\",pid=$pid,fd=3))"; '
        f'done < "{table}"\n',
    )
    _stub(
        tmp_path,
        "ps",
        f'pid="$4"\ngrep "^$pid " "{table}" | cut -d" " -f2-\n',
    )
    _stub(tmp_path, "docker", "exit 1\n")
    return _run(
        HELPERS
        + _what_runs_functions()
        + _function("free_setup_port")
        + "ts_look() { :; }\nfree_setup_port\necho after\n",
        {"SUDO": "", "PORT": "8420", "CLOUD_PORT": "8422", "CONTAINER_NAME": "palaia"},
        tmp_path,
    )


def _orphan_sleep() -> int:
    """A process that is not this test's child, like a page an earlier run
    left behind: once stopped it is reaped by init, not left as a zombie."""
    out = subprocess.run(
        ["sh", "-c", "sleep 300 >/dev/null 2>&1 & echo $!"],
        capture_output=True,
        text=True,
        timeout=10,
        check=True,
    )
    return int(out.stdout.strip())


def _alive(pid: int) -> bool:
    try:
        os.kill(pid, 0)
    except ProcessLookupError:
        return False
    return Path(f"/proc/{pid}/status").read_text(encoding="utf-8").find("State:\tZ") < 0


def test_a_setup_page_an_earlier_run_left_open_is_closed_for_a_new_one(tmp_path: Path) -> None:
    """#646: a page left behind (its install gone, or an installer before
    this fix) held port 8420, and the rerun failed with a traceback."""
    page = _orphan_sleep()
    try:
        result = _free_setup_port(tmp_path, {page: "python3 /opt/palaia/setup-page.py --port 8420"})
        assert result.returncode == 0, result.stderr
        assert "a setup page from an earlier run is still open" in result.stdout
        assert result.stdout.strip().endswith("after")
        assert not _alive(page)  # it was stopped
    finally:
        if _alive(page):
            os.kill(page, signal.SIGKILL)


def test_another_program_on_the_setup_port_is_named_and_left_alone(tmp_path: Path) -> None:
    other = _orphan_sleep()
    try:
        result = _free_setup_port(tmp_path, {other: "/usr/sbin/some-web-server"})
        assert result.returncode != 0
        assert "port 8420 is used by /usr/sbin/some-web-server on this server" in result.stderr
        # #706: palaia moves aside — a free port to run again with, never
        # "stop that program".
        assert "PALAIA_INSTALL_PORT=8430" in result.stderr
        assert "stop that program" not in result.stderr
        assert "Traceback" not in result.stderr
        assert "after" not in result.stdout
        assert _alive(other)
    finally:
        os.kill(other, signal.SIGKILL)


def test_a_free_setup_port_needs_nothing(tmp_path: Path) -> None:
    result = _free_setup_port(tmp_path, {})
    assert result.returncode == 0, result.stderr
    assert result.stdout.strip() == "after"


# --- #732: a page that closed is checked against the tailnet first ----------


def _page_ended(
    tmp_path: Path, status: int, *, on_tailnet: bool
) -> subprocess.CompletedProcess[str]:
    """Run setup_page_ended() for a page that exited with ``status``, with a
    `tailscale` whose `ip -4` answers only when the server is on a tailnet."""
    answer = "echo 100.64.0.7; exit 0" if on_tailnet else "exit 1"
    _stub(tmp_path, "tailscale", f'[ "$1 $2" = "ip -4" ] && {{ {answer}; }}\nexit 1\n')
    return _run(
        HELPERS
        + _function("setup_page_ended")
        + 'port_taken() { die "port $1 is taken"; }\n'
        + f'setup_page_ended {status}\necho "went on; cloud asked: ${{CLOUD_ASKED:-0}}"\n',
        {"SUDO": "", "PORT": "8420"},
        tmp_path,
    )


@pytest.mark.parametrize(
    ("status", "on_tailnet", "cloud_asked"),
    [
        (0, True, "1"),
        # The page ran out of time, but a login finished at Tailscale just
        # then: the install used to stop here, and a rerun found the server
        # "already on a tailnet".
        (1, True, "0"),
        # The page saw the login finish as it closed (setup-page.py: 6).
        (6, True, "0"),
    ],
)
def test_a_page_that_ended_on_the_tailnet_goes_on(
    tmp_path: Path, status: int, on_tailnet: bool, cloud_asked: str
) -> None:
    """Only a page that asked about cloud access (status 0) skips the
    installer's own cloud step."""
    result = _page_ended(tmp_path, status, on_tailnet=on_tailnet)
    assert result.returncode == 0, result.stderr
    assert result.stdout.strip().endswith(f"went on; cloud asked: {cloud_asked}")
    assert "ERROR" not in result.stderr
    if status != 0:
        assert "this server is on the tailnet: going on" in result.stdout


@pytest.mark.parametrize(
    ("status", "says"),
    [
        (1, "the setup page closed without joining the tailnet. Run this command again"),
        (6, "the setup page closed without joining the tailnet. Run this command again"),
        (5, "Tailscale could not join this server"),
        (4, "port 8420 is taken"),
    ],
)
def test_a_page_that_ended_off_the_tailnet_stops_the_install(
    tmp_path: Path, status: int, says: str
) -> None:
    result = _page_ended(tmp_path, status, on_tailnet=False)
    assert result.returncode == 1
    assert says in result.stderr
    assert "went on" not in result.stdout


# --- choices a later run keeps: cloud access (PR #804 review) ---------------

CHOICE_FUNCTIONS = (
    "plain_user_name",
    "recall_choice",
    "remember_choice",
    "cloud_choice",
    "keep_cloud_choice",
    "adopt_cloud_state",
)


def _choices(tmp_path: Path, body: str, **env: str) -> subprocess.CompletedProcess[str]:
    """Run ``body`` with the functions that keep this server's choices, the
    file in ``tmp_path`` (root's /etc/palaia/install-choices on a server)."""
    return _run(
        "set -eu\n"
        + HELPERS
        + "".join(_function(name) for name in (*CHOICE_FUNCTIONS, "setup_page_ended"))
        + body,
        {"SUDO": "", "PORT": "8420", "CHOICES_FILE": str(_choices_file(tmp_path)), **env},
        tmp_path,
    )


def _choices_file(tmp_path: Path) -> Path:
    return tmp_path / "etc" / "palaia" / "install-choices"


def _cloud_for_a_rerun(tmp_path: Path, **env: str) -> str:
    """The cloud decision of a later run, by hand or by the update button
    (which sets no PALAIA_CLOUD of its own)."""
    result = _choices(tmp_path, "cloud_choice\n", **env)
    assert result.returncode == 0, result.stderr
    return result.stdout.strip()


def test_keep_it_private_on_the_setup_page_holds_for_every_later_run(tmp_path: Path) -> None:
    """The page ends with 7 when the person chose "Keep it private"; a rerun
    or an update must not turn cloud access (Funnel) on after that."""
    result = _choices(
        tmp_path, 'CLOUD=1\nsetup_page_ended 7\necho "cloud=$CLOUD asked=$CLOUD_ASKED"\n'
    )
    assert result.returncode == 0, result.stderr
    assert "cloud=0 asked=1" in result.stdout
    assert "cloud access stays off, as chosen on the setup page" in result.stdout
    assert _cloud_for_a_rerun(tmp_path) == "0"
    # Only an explicit PALAIA_CLOUD=1 turns it on again.
    assert _cloud_for_a_rerun(tmp_path, PALAIA_CLOUD="1") == "1"


def test_a_page_that_turned_cloud_access_on_keeps_no_choice(tmp_path: Path) -> None:
    result = _choices(tmp_path, "setup_page_ended 0\n")
    assert result.returncode == 0, result.stderr
    assert not _choices_file(tmp_path).exists()
    assert _cloud_for_a_rerun(tmp_path) == "1"


@pytest.mark.parametrize(("given", "later"), [("0", "0"), ("1", "1")])
def test_palaia_cloud_given_once_holds_until_it_is_given_again(
    tmp_path: Path, given: str, later: str
) -> None:
    result = _choices(
        tmp_path,
        'CLOUD="$(cloud_choice)"\nkeep_cloud_choice\necho "cloud=$CLOUD"\n',
        PALAIA_CLOUD=given,
    )
    assert result.returncode == 0, result.stderr
    assert f"cloud={given}" in result.stdout
    assert _cloud_for_a_rerun(tmp_path) == later
    # PALAIA_CLOUD=1 after an earlier 0 (or 0 after 1) wins and is kept.
    flipped = "1" if given == "0" else "0"
    _choices(tmp_path, 'CLOUD="$(cloud_choice)"\nkeep_cloud_choice\n', PALAIA_CLOUD=flipped)
    assert _cloud_for_a_rerun(tmp_path) == flipped


def test_without_a_choice_cloud_access_is_offered(tmp_path: Path) -> None:
    assert _cloud_for_a_rerun(tmp_path) == "1"
    result = _choices(tmp_path, 'CLOUD="$(cloud_choice)"\nkeep_cloud_choice\n')
    assert result.returncode == 0, result.stderr
    assert not _choices_file(tmp_path).exists()


@pytest.mark.parametrize("written", ["PALAIA_CLOUD=no\n", "PALAIA_CLOUD=0 \n", "PALAIA_CLOUD=\n"])
def test_a_damaged_choice_counts_as_none(tmp_path: Path, written: str) -> None:
    _choices_file(tmp_path).parent.mkdir(parents=True)
    _choices_file(tmp_path).write_text(written, encoding="utf-8")
    assert _cloud_for_a_rerun(tmp_path) == "1"


def test_a_choice_through_a_link_counts_as_none(tmp_path: Path) -> None:
    elsewhere = tmp_path / "elsewhere"
    elsewhere.write_text("PALAIA_CLOUD=0\n", encoding="utf-8")
    _choices_file(tmp_path).parent.mkdir(parents=True)
    _choices_file(tmp_path).symlink_to(elsewhere)
    assert _cloud_for_a_rerun(tmp_path) == "1"


def _rerun_cloud(
    tmp_path: Path, *, container: bool, funnel_on: bool, **env: str
) -> subprocess.CompletedProcess[str]:
    """The cloud decision of a run on a server already on the tailnet (no
    setup page): ``container`` says whether palaia is installed here,
    ``funnel_on`` whether its Funnel is on now (what ``setup-page.py cloud
    --check-only`` reports)."""
    _stub(tmp_path, "docker", f'[ "$1" = inspect ] && exit {0 if container else 1}\nexit 1\n')
    url = "https://palaia.tail1234.ts.net" if funnel_on else ""
    _stub(
        tmp_path,
        "python3",
        f'echo "$*" >> "{tmp_path}/check.log"\necho "cloud_url={url}"\n'
        f"exit {0 if funnel_on else 3}\n",
    )
    return _choices(
        tmp_path,
        'CLOUD="$(cloud_choice)"\nkeep_cloud_choice\nadopt_cloud_state\necho "cloud=$CLOUD"\n',
        DOCKER="docker",
        CONTAINER_NAME="palaia",
        CLOUD_TARGET="http://127.0.0.1:8422",
        **env,
    )


def _checked(tmp_path: Path) -> list[str]:
    log = tmp_path / "check.log"
    return log.read_text(encoding="utf-8").splitlines() if log.exists() else []


def test_a_rerun_of_an_older_private_install_keeps_cloud_access_off(tmp_path: Path) -> None:
    """An install from before install-choices: its owner chose "Keep it
    private" back then, and the rerun that brings the update helper must not
    turn Funnel on."""
    result = _rerun_cloud(tmp_path, container=True, funnel_on=False)
    assert result.returncode == 0, result.stderr
    assert "cloud=0" in result.stdout
    assert "cloud access stays off, as before; PALAIA_CLOUD=1 turns it on." in result.stdout
    assert _checked(tmp_path) == [
        "/opt/palaia/setup-page.py cloud --target http://127.0.0.1:8422 --check-only"
    ]
    assert _cloud_for_a_rerun(tmp_path) == "0"


def test_a_rerun_of_an_older_install_with_cloud_access_keeps_it_on(tmp_path: Path) -> None:
    result = _rerun_cloud(tmp_path, container=True, funnel_on=True)
    assert result.returncode == 0, result.stderr
    assert "cloud=1" in result.stdout
    assert "stays off" not in result.stdout
    assert _choices_file(tmp_path).read_text(encoding="utf-8") == "PALAIA_CLOUD=1\n"


def test_a_fresh_install_on_a_tailnet_still_turns_cloud_access_on(tmp_path: Path) -> None:
    result = _rerun_cloud(tmp_path, container=False, funnel_on=False)
    assert result.returncode == 0, result.stderr
    assert "cloud=1" in result.stdout
    assert _checked(tmp_path) == []
    assert not _choices_file(tmp_path).exists()


def test_palaia_cloud_1_turns_on_what_was_kept_off(tmp_path: Path) -> None:
    _choices_file(tmp_path).parent.mkdir(parents=True)
    _choices_file(tmp_path).write_text("PALAIA_CLOUD=0\n", encoding="utf-8")
    result = _rerun_cloud(tmp_path, container=True, funnel_on=False, PALAIA_CLOUD="1")
    assert result.returncode == 0, result.stderr
    assert "cloud=1" in result.stdout
    assert _checked(tmp_path) == []
    assert _cloud_for_a_rerun(tmp_path) == "1"


def _cloud_note(tmp_path: Path, cloud: str, *, funnel_on: bool) -> subprocess.CompletedProcess[str]:
    url = "https://palaia.tail1234.ts.net" if funnel_on else ""
    _stub(
        tmp_path,
        "python3",
        f'echo "$*" >> "{tmp_path}/check.log"\necho "cloud_url={url}"\n'
        f"exit {0 if funnel_on else 3}\n",
    )
    return _choices(
        tmp_path,
        _function("note_cloud_left_on") + f"CLOUD={cloud}\nnote_cloud_left_on\n",
        CLOUD_TARGET="http://127.0.0.1:8422",
    )


def test_cloud_access_kept_private_says_what_still_runs_and_what_keeps_it_out(
    tmp_path: Path,
) -> None:
    """PALAIA_CLOUD=0 sets up no cloud access and turns none off: the
    dashboard's Private setting is what keeps AI apps out (#805)."""
    result = _cloud_note(tmp_path, "0", funnel_on=True)
    assert result.returncode == 0, result.stderr
    assert result.stdout == (
        "palaia: cloud access: kept private as chosen for this server, so palaia sets none "
        "up; the one set up before stays as it is: https://palaia.tail1234.ts.net\n"
        "palaia:   To keep AI apps on the internet out, choose Private in palaia's dashboard "
        "under Settings › Access & sign-in.\n"
    )
    assert _checked(tmp_path) == [
        "/opt/palaia/setup-page.py cloud --target http://127.0.0.1:8422 --check-only"
    ]
    text = SCRIPT.read_text(encoding="utf-8")
    call = text.index("    adopt_cloud_state\n    note_cloud_left_on\n")
    assert call < text.index('    if [ "$CLOUD" != "0" ]; then\n', call)


def test_no_word_on_cloud_access_when_none_is_on_or_it_is_wanted(tmp_path: Path) -> None:
    assert _cloud_note(tmp_path, "0", funnel_on=False).stdout == ""
    (tmp_path / "check.log").unlink()
    assert _cloud_note(tmp_path, "1", funnel_on=True).stdout == ""
    assert _checked(tmp_path) == []


def test_keeping_one_choice_keeps_the_others(tmp_path: Path) -> None:
    result = _choices(
        tmp_path,
        "remember_choice PALAIA_INSTALLED_BY alice\n"
        "remember_choice PALAIA_CLOUD 1\n"
        "remember_choice PALAIA_CLOUD 0\n",
    )
    assert result.returncode == 0, result.stderr
    text = _choices_file(tmp_path).read_text(encoding="utf-8")
    assert text == "PALAIA_INSTALLED_BY=alice\nPALAIA_CLOUD=0\n"
    assert stat.S_IMODE(_choices_file(tmp_path).stat().st_mode) == 0o644


# --- #647: a failed join says what Tailscale said, and why ------------------


def _explain(tmp_path: Path, said: str, *, tun: bool) -> subprocess.CompletedProcess[str]:
    out = tmp_path / "ts.out"
    out.write_text(said, encoding="utf-8")
    tun_device = tmp_path / "tun"
    if tun:
        tun_device.touch()
    return _run(
        HELPERS + _function("explain_tailscale_failure") + f'explain_tailscale_failure "{out}"\n',
        {"TUN_DEVICE": str(tun_device)},
        tmp_path,
    )


@pytest.mark.parametrize(
    ("said", "tun", "cause"),
    [
        ("backend error: invalid key: unable to validate API key\n", True, "rejected the key"),
        ("anything\n", False, "has no "),
        (
            "Error: changing settings via 'tailscale up' requires mentioning all\n"
            "non-default flags.\n",
            True,
            "already has settings of its own",
        ),
        (
            "failed to connect to local tailscaled; it doesn't appear to be running\n",
            True,
            "(tailscaled) is not running",
        ),
    ],
)
def test_a_failed_key_join_shows_tailscales_words_and_the_cause(
    tmp_path: Path, said: str, tun: bool, cause: str
) -> None:
    """Before #647 every failure here blamed the key, even a missing tun
    device on an LXC server."""
    result = _explain(tmp_path, said + "tskey-auth-kSECRET0123 was used\n", tun=tun)
    assert said.splitlines()[0] in result.stderr
    assert cause in result.stderr
    assert "kSECRET0123" not in result.stderr
    assert result.stderr.count("palaia: ERROR:") == 2


# --- #706: beside other services, palaia moves aside -------------------------

#: The functions that look at what runs on the server, in the order the
#: installer defines them.
WHAT_RUNS = (
    "docker_q",
    "has_line",
    "listeners",
    "other_containers",
    "hub_owner",
    "hub_name_clash",
    "free_container_name",
    "addons_owner",
    "addons_name_clash",
    "port_users",
    "one_line",
    "free_port_from",
    "ufw_state",
    "palaia_data",
    "palaia_bindings",
    "adopt_installed_ports",
    "port_taken",
    "port80_free",
    "check_report",
    "others_snapshot",
    "report_others",
    "tag_version",
    "version_newer",
    "resolve_image",
    # The `server:` line (#823): new, already set up or not sure.
    "plain_user_name",
    "harden_get",
    "harden_provider",
    "harden_undo_time",
    "ssh_ports",
    "system_listener",
    "local_address",
    "other_listeners",
    "person_accounts",
    "server_reasons",
    "foreign_firewall_rules",
    "server_line",
    # The setup page's port in the firewall line (#828), and what palaia's
    # own firewall holds beyond palaia's rules (#858).
    "setup_rules",
    "setup_page_open",
    "check_firewall",
    "same_file",
    "harden_ufw_mode",
    "harden_ufw_rules",
    "harden_ufw_others",
    "harden_ufw_others_note",
)

#: A stand-in for `docker`, driven by files in $FAKE: ps.txt (the `ps -a`
#: lines), bindings.txt, mounts.txt and state.txt (what `inspect` says about
#: the container named palaia; no state.txt: there is none), hub.txt (what
#: `inspect` says about its entrypoint and /data mount; without it, those of
#: palaia's own hub), addons-<name>.txt (a
#: container <name>-addons exists; its content is what `inspect` says about
#: its entrypoint, command and control volume), container-<name> (another
#: container palaia2, palaia3, ... exists), volume-<name> (a volume that exists;
#: its content is the mountpoint). Every call that changes something is
#: logged to calls.log, and `rm`/`volume rm`/`stop`/`start` make it so;
#: stop-fails makes `stop` fail with the container still running,
#: stop-ignored makes it succeed without stopping it, and docker-down makes
#: `inspect` and `ps` fail as when the daemon does not answer.
#: A step of the change under test: counted, and failed when it is the one
#: in ``fail-at`` — with an error, or (``fail-ends``) as the end of the
#: installer's process, killed without its clean-up (SPEC-707). The fake's
#: own bookkeeping (``FAKE_INTERNAL``) is not a step.
GATE = """\
gate() {
  [ -z "${FAKE_INTERNAL:-}" ] || return 0
  n=$(( $(cat "$FAKE/step-count" 2>/dev/null || echo 0) + 1 ))
  echo "$n" > "$FAKE/step-count"
  echo "$1" >> "$FAKE/steps.log"
  [ -f "$FAKE/fail-at" ] && [ "$n" = "$(cat "$FAKE/fail-at")" ] || return 0
  if [ -f "$FAKE/fail-ends" ]; then
    kill -9 "$(cat "$FAKE/shell.pid")" 2>/dev/null
  fi
  echo "injected: $1 failed" >&2
  exit 1
}
"""

FAKE_DOCKER = (
    GATE
    + """\
case "$1" in
  stop|start|run|rm) gate "docker $1" ;;
  volume) [ "${2:-}" != rm ] || gate "docker volume rm" ;;
esac
FAKE_INTERNAL=1
export FAKE_INTERNAL
log() { echo "docker $*" >> "$FAKE/calls.log"; }
last="$(eval echo "\\${$#}")"
case "$1" in
  ps|inspect) [ ! -f "$FAKE/docker-down" ] || exit 1 ;;
esac
case "$1" in
  ps)
    case "$*" in
      *"{{.Names}}") cut -d'|' -f1 "$FAKE/ps.txt" 2>/dev/null ;;
      *) cat "$FAKE/ps.txt" 2>/dev/null ;;
    esac
    exit 0 ;;
  inspect)
    case "$last" in
      *-addons)
        [ -f "$FAKE/addons-$last.txt" ] || exit 1
        case "$*" in *Config.Entrypoint*) cat "$FAKE/addons-$last.txt" ;; esac
        exit 0 ;;
      palaia[0-9]*) [ -f "$FAKE/container-$last" ]; exit ;;
    esac
    [ -f "$FAKE/state.txt" ] || exit 1
    case "$3" in
      *.Id*) echo "c0ffee-palaia" ;;
      *Config.Entrypoint*)
        cat "$FAKE/hub.txt" 2>/dev/null || echo '["/opt/palaia/entrypoint.sh"]|/data' ;;
      *PortBindings*) cat "$FAKE/bindings.txt" 2>/dev/null ;;
      *Mounts*) cat "$FAKE/mounts.txt" 2>/dev/null ;;
      *State.Status*)
        cat "$FAKE/state.txt"
        # starts-after-inspect-N: something starts the container right after
        # the N-th look at its state.
        looks=$(( $(cat "$FAKE/looks" 2>/dev/null || echo 0) + 1 ))
        echo "$looks" > "$FAKE/looks"
        if [ -f "$FAKE/starts-after-inspect-$looks" ]; then
          echo "running 2026-12-12T10:45:00.000000000Z" > "$FAKE/state.txt"
        fi ;;
    esac
    exit 0 ;;
  volume)
    if [ "$2" = rm ]; then log "$@"; rm -f "$FAKE/volume-$3"; exit 0; fi
    name="$(eval echo "\\${$#}")"
    [ -f "$FAKE/volume-$name" ] || exit 1
    case "$*" in *Mountpoint*) cat "$FAKE/volume-$name" ;; esac
    exit 0 ;;
  rm)
    log "$@"
    if [ "$2" != -f ] && grep -q "^running" "$FAKE/state.txt" 2>/dev/null; then
      echo "Error response from daemon: cannot remove container $last: container is running" >&2
      exit 1
    fi
    case "$last" in
      *-addons) rm -f "$FAKE/addons-$last.txt" ;;
      *) rm -f "$FAKE/state.txt" ;;
    esac
    exit 0 ;;
  run) log "$@"; [ ! -x "$FAKE/run" ] || exec "$FAKE/run" "$@"; exit 0 ;;
  stop)
    log "$@"
    if [ ! -f "$FAKE/state.txt" ]; then
      echo "Error response from daemon: No such container: $last" >&2; exit 1
    fi
    if [ -f "$FAKE/stop-fails" ]; then
      echo "Error response from daemon: cannot stop container: $last: permission denied" >&2
      exit 1
    fi
    [ -f "$FAKE/stop-ignored" ] || echo "exited 2026-12-12T10:00:00.000000000Z" > "$FAKE/state.txt"
    exit 0 ;;
  start)
    log "$@"
    [ ! -f "$FAKE/state.txt" ] || echo "running 2026-12-12T11:00:00.000000000Z" > "$FAKE/state.txt"
    exit 0 ;;
esac
exit 0
"""
)


def _what_runs_functions() -> str:
    return "".join(_function(name) for name in WHAT_RUNS)


def _server(
    tmp_path: Path,
    *,
    listeners: tuple[str, ...] = (),
    containers: tuple[str, ...] = (),
    palaia: dict[str, str] | None = None,
    ufw: str | None = None,
    tailscale_ip: str | None = None,
) -> Path:
    """Stand-ins for a server: `ss` lists ``listeners`` ("<address:port>
    <program>"), `docker ps` the ``containers`` lines, ``palaia`` (bindings,
    mounts, state) describes palaia's own container, `ufw status` prints
    ``ufw``, and `tailscale ip -4` answers ``tailscale_ip``."""
    fake = tmp_path / "fake"
    fake.mkdir(exist_ok=True)
    lines = "".join(
        f'LISTEN 0 4096 {local} 0.0.0.0:* users:(("{name}",pid=4242,fd=3))\n'
        for local, name in (entry.split() for entry in listeners)
    )
    (fake / "ss.txt").write_text(lines, encoding="utf-8")
    _stub(tmp_path, "ss", f'cat "{fake / "ss.txt"}"\n')
    _stub(tmp_path, "ps", "exit 0\n")
    (fake / "ps.txt").write_text("".join(f"{c}\n" for c in containers), encoding="utf-8")
    for name, content in (palaia or {}).items():
        (fake / f"{name}.txt").write_text(content, encoding="utf-8")
    _stub(tmp_path, "docker", FAKE_DOCKER)
    if ufw is None:
        _stub(tmp_path, "ufw", "exit 127\n")
        (tmp_path / "bin" / "ufw").unlink()
    else:
        (fake / "ufw.txt").write_text(ufw, encoding="utf-8")
        _stub(tmp_path, "ufw", f'[ "$1" = status ] && cat "{fake / "ufw.txt"}"\nexit 0\n')
    # No registry here: the image choice keeps its channel (resolve_image).
    _stub(tmp_path, "curl", "exit 7\n")
    answer = f"echo {tailscale_ip}\nexit 0\n" if tailscale_ip else "exit 1\n"
    _stub(tmp_path, "tailscale", f'[ "$1" = ip ] && {{ {answer} }}\nexit 0\n')
    _new_server_system(tmp_path)
    return fake


#: The provider's image as it ships, for the `server:` line (#823): SSH on 22
#: with the system's own settings and the cloud image's drop-in, accounts
#: root and the provider's ubuntu, no firewall service, nothing enabled.
_SHIPPED_SSHD = "Include /etc/ssh/sshd_config.d/*.conf\nKbdInteractiveAuthentication no\n"
_PASSWD = (
    "root:x:0:0:root:/root:/bin/bash\n"
    "daemon:x:1:1:daemon:/usr/sbin:/usr/sbin/nologin\n"
    "ubuntu:x:1000:1000:Ubuntu:/home/ubuntu:/bin/bash\n"
    "nobody:x:65534:65534:nobody:/nonexistent:/usr/sbin/nologin\n"
)


def _new_server_system(tmp_path: Path) -> None:
    """Stand-ins for what the `server:` line reads besides listeners,
    containers and ufw: sshd's settings, the accounts, systemd's units."""
    etc = tmp_path / "etc"
    (etc / "sshd_config.d").mkdir(parents=True, exist_ok=True)
    (etc / "sshd_config").write_text(_SHIPPED_SSHD, encoding="utf-8")
    (etc / "sshd_config.shipped").write_text(_SHIPPED_SSHD, encoding="utf-8")
    (etc / "sshd_config.d" / "50-cloud-init.conf").write_text(
        "PasswordAuthentication yes\n", encoding="utf-8"
    )
    (etc / "login.defs").write_text("UID_MIN 1000\nUID_MAX 60000\n", encoding="utf-8")
    (etc / "passwd").write_text(_PASSWD, encoding="utf-8")
    _stub(tmp_path, "getent", f'[ "$1" = passwd ] || exit 2\ncat "{etc / "passwd"}"\n')
    _stub(tmp_path, "sshd", '[ "$1" = -T ] && echo "port 22"\nexit 0\n')
    # Nothing is active or enabled (systemctl's "inactive"/"disabled": 1-3).
    _stub(tmp_path, "systemctl", "exit 3\n")


def _server_paths(tmp_path: Path) -> dict[str, str]:
    """The installer's paths for the `server:` line, in the test's folder."""
    etc = tmp_path / "etc"
    return {
        "HARDEN_STATE": str(tmp_path / "state" / "hardening"),
        "HARDEN_DROPIN": str(etc / "sshd_config.d" / "00-palaia-hardening.conf"),
        "HARDEN_UNDO_SECONDS": "600",
        "SSHD_CONFIG": str(etc / "sshd_config"),
        "SSHD_DROPINS": str(etc / "sshd_config.d"),
        "SSHD_SHIPPED": str(etc / "sshd_config.shipped"),
        "LOGIN_DEFS": str(etc / "login.defs"),
        # No firewall rules beyond the stubs: never the host's own.
        "NFT_MODULE": str(tmp_path / "sys" / "module" / "nf_tables"),
        "IPT_PROC": str(tmp_path / "proc" / "net"),
        "TAILSCALE_UDP_PORT": "41641",
    }


def _look(look: str) -> str:
    """ts_look() standing in for setup-page.py's `look` (run for real in
    test_setup_page.py): it prints ``look``."""
    return "ts_look() { cat <<'LOOK'\n" + look + "LOOK\n}\n"


def _sh(tmp_path: Path, body: str, look: str = "", **env: str) -> subprocess.CompletedProcess[str]:
    base = {
        "SUDO": "",
        "PORT": "8420",
        "CLOUD_PORT": "8422",
        "CLOUD_TARGET": "http://127.0.0.1:8422",
        "CONTAINER_NAME": "palaia",
        "VOLUME": "palaia_home",
        "HOSTNAME_TS": "palaia",
        "CHANNEL": "stable",
        "IMAGE_REPO": "ghcr.io/byte5ai/palaia",
        "REGISTRY_API": "https://ghcr.io",
        "UPDATER_UNITS": str(tmp_path / "no-systemd"),
        "FAKE": str(tmp_path / "fake"),
        "ADDONS_CONTAINER": "palaia-addons",
        "CONTROL_VOLUME": "palaia_addons_control",
        "PALAIA_INSTALLED_BY": "ubuntu",
        "SETUP_RULE_NOTE": SETUP_RULE_NOTE,
        **_server_paths(tmp_path),
    }
    return _run(
        "set -eu\n" + HELPERS + _what_runs_functions() + _look(look) + body,
        {**base, **env},
        tmp_path,
    )


def test_a_port_used_by_a_program_a_container_or_tailscale_serve_is_taken(
    tmp_path: Path,
) -> None:
    """Each of the three holds port 8420 against palaia; palaia's own
    container, and Docker's helper for any container, are not "a program"."""
    _server(
        tmp_path,
        listeners=("0.0.0.0:8420 nginx", "[::]:8080 docker-proxy", "127.0.0.1:18420 other"),
        containers=("agents|running|example/agents:2|0.0.0.0:8080->80/tcp, [::]:8080->80/tcp",),
    )
    result = _sh(
        tmp_path,
        'TS_LOOK="$(ts_look)"\nport_users 8420; echo "--"; port_users 8080; echo "--";'
        ' port_users 443; echo "--";'
        " port_users 18421\n",
        look="served_port=443\n",
    )
    assert result.returncode == 0, result.stderr
    p8420, p8080, p443, free = result.stdout.split("--\n")
    assert p8420 == "nginx on 0.0.0.0:8420\n"
    assert p8080 == "container 'agents'\n"
    assert p443 == "Tailscale Serve or Funnel\n"
    assert free.strip() == ""


def test_palaias_own_container_never_holds_its_port(tmp_path: Path) -> None:
    """On an update the old palaia publishes 8420: that is no conflict."""
    _server(
        tmp_path,
        listeners=("100.64.0.7:8420 docker-proxy", "127.0.0.1:8420 docker-proxy"),
        containers=("palaia|running|ghcr.io/byte5ai/palaia:beta|100.64.0.7:8420->8420/tcp",),
        palaia={"state": "running ghcr.io/byte5ai/palaia:beta\n"},
    )
    result = _sh(tmp_path, "port_users 8420\n")
    assert result.returncode == 0, result.stderr
    assert result.stdout == ""


def test_a_taken_port_stops_with_a_free_one_to_use_and_never_says_stop_it(
    tmp_path: Path,
) -> None:
    _server(tmp_path, listeners=("0.0.0.0:8420 nginx", "0.0.0.0:8430 other"))
    result = _sh(tmp_path, 'port_taken 8420 "$(port_users 8420)"\necho after\n')
    assert result.returncode == 1
    assert "port 8420 is used by nginx on 0.0.0.0:8420" in result.stderr
    # 8430 is taken too, so the next free one.
    assert "PALAIA_INSTALL_PORT=8440" in result.stderr
    assert "stop that" not in result.stderr
    assert "after" not in result.stdout


def test_a_rerun_keeps_the_ports_palaia_was_installed_with(tmp_path: Path) -> None:
    """Installed beside a program on 8420 with PALAIA_INSTALL_PORT=8430, an
    update without the option must not move palaia back to 8420."""
    bindings = (
        "8420/tcp 100.64.0.7 8430\n8420/tcp 100.64.0.7 80\n8420/tcp 127.0.0.1 8430\n"
        "8422/tcp 127.0.0.1 8432\n"
    )
    _server(tmp_path, palaia={"bindings": bindings, "state": "running x\n"})
    show = 'adopt_installed_ports\necho "$PORT $CLOUD_PORT $CLOUD_TARGET"\n'
    kept = _sh(tmp_path, show)
    assert kept.stdout.strip() == "8430 8432 http://127.0.0.1:8432", kept.stderr
    # The same with the tunnel door behind loopback (#1449).
    door = bindings.replace("8420/tcp 127.0.0.1", "8423/tcp 127.0.0.1")
    door = "8420/tcp 100.64.0.7 80\n" + door.replace("8420/tcp 100.64.0.7 80\n", "")
    _server(tmp_path, palaia={"bindings": door, "state": "running x\n"})
    assert _sh(tmp_path, show).stdout == kept.stdout
    given = _sh(tmp_path, show, PALAIA_INSTALL_PORT="8500", PORT="8500")
    assert given.stdout.strip() == "8500 8432 http://127.0.0.1:8432", given.stderr
    (tmp_path / "fake" / "state.txt").unlink()
    fresh = _sh(tmp_path, show)
    assert fresh.stdout.strip() == "8420 8422 http://127.0.0.1:8422", fresh.stderr


def test_a_tailscale_serve_entry_on_port_80_keeps_palaias_port_number(tmp_path: Path) -> None:
    """tailscaled answers its Serve ports on the tailnet address itself, so a
    publish on port 80 there would never be reached."""
    _server(tmp_path)
    free = _sh(tmp_path, 'TS_LOOK="served_port=443"\nport80_free 100.64.0.7 && echo free\n')
    assert free.stdout.strip() == "free", free.stderr
    taken = _sh(
        tmp_path, 'TS_LOOK="$(printf "served_port=80\\nx")"\nport80_free 100.64.0.7 || echo taken\n'
    )
    assert taken.stdout.strip() == "taken", taken.stderr


CHECK_LOOK = (
    "name=agents.tail1234.ts.net\nmagicdns=1\nserved_port=443\n"
    "other_entry=https://agents.tail1234.ts.net:443/ -> http://127.0.0.1:3000 (Funnel on)\n"
    "funnel_port=8443\n"
)


def test_the_check_says_what_runs_and_what_palaia_would_change(tmp_path: Path) -> None:
    """A server running another agent platform (Docker, Tailscale with its
    own Funnel, a program on 8420, an active firewall): the check names each,
    says palaia shares and moves aside, and ends with the options to use."""
    _server(
        tmp_path,
        listeners=("0.0.0.0:22 sshd", "0.0.0.0:8420 agentd", "100.64.0.7:41641 tailscaled"),
        containers=("agents|running|example/agents:2|127.0.0.1:3000->3000/tcp",),
        ufw="Status: active\n\nTo Action From\n-- ------ ----\n22/tcp ALLOW Anywhere\n",
        tailscale_ip="100.64.0.7",
    )
    result = _sh(tmp_path, "check_report\n", look=CHECK_LOOK, PALAIA_TS_HOSTNAME="mcp")
    assert result.returncode == 0, result.stderr
    out = result.stdout
    assert all(line.startswith("palaia check: ") for line in out.splitlines()), out
    assert "this check changes nothing" in out
    assert "palaia: not installed." in out
    assert "container 'agents': running, image example/agents:2" in out
    assert "on a tailnet as agents.tail1234.ts.net" in out
    assert "keeps the name 'agents'" in out
    assert "PALAIA_TS_HOSTNAME=mcp is not used: this server is already 'agents'" in out
    assert "left as it is: https://agents.tail1234.ts.net:443/ -> http://127.0.0.1:3000" in out
    assert "used by agentd on 0.0.0.0:8420" in out
    assert "moves to port 8430 (PALAIA_INSTALL_PORT=8430)" in out
    assert "http://agents:8430/" not in out  # port 80 is free on the tailnet address
    assert "palaia opens as http://agents/" in out
    assert "https://agents.tail1234.ts.net:8443 — port 443 is used by another" in out
    assert "firewall (ufw): on; palaia changes none of its rules" in out
    assert "other programs listening: agentd on 0.0.0.0:8420; sshd on 0.0.0.0:22" in out
    assert "tailscaled" not in out
    # #823: a server that runs other things is not palaia's to secure.
    assert out.splitlines()[-2].startswith("palaia check: server: already set up — ")
    assert "agentd on 0.0.0.0:8420 is reachable from outside" in out.splitlines()[-2]
    assert "palaia leaves its SSH, firewall, accounts and updates as they are" in out
    assert out.splitlines()[-1] == "palaia check: options: PALAIA_INSTALL_PORT=8430"


def test_the_check_finds_an_installed_palaia_and_its_data(tmp_path: Path) -> None:
    _server(
        tmp_path,
        palaia={
            "bindings": "8420/tcp 100.64.0.7 8420\n8422/tcp 127.0.0.1 8422\n",
            "mounts": "palaia_home\n",
            "state": "running ghcr.io/byte5ai/palaia:beta\n",
        },
        containers=("palaia|running|ghcr.io/byte5ai/palaia:beta|100.64.0.7:8420->8420/tcp",),
        listeners=("100.64.0.7:8420 docker-proxy",),
    )
    result = _sh(tmp_path, "check_report\n")
    assert result.returncode == 0, result.stderr
    out = result.stdout
    assert "palaia: installed, running (container 'palaia'" in out
    assert "data in 'palaia_home'" in out
    assert "updates it and keeps everything; PALAIA_FRESH=1 starts from scratch" in out
    assert "Docker: installed, no other containers." in out
    assert "port 8420 (palaia's setup page and dashboard): free." in out
    assert out.splitlines()[-1] == "palaia check: options: none"
    # Its data without a container still counts as palaia being there.
    (tmp_path / "fake" / "state.txt").unlink()
    (tmp_path / "fake" / "volume-palaia_home").write_text("/x\n", encoding="utf-8")
    again = _sh(tmp_path, "check_report\n")
    assert "not running, but its data 'palaia_home' is still here" in again.stdout


UPDATE_LOOK = "name=palaia.tail1234.ts.net\nmagicdns=1\ncloud_url=https://palaia.tail1234.ts.net\n"


def test_the_check_on_an_update_keeps_the_address_without_a_port(tmp_path: Path) -> None:
    """palaia already answers on port 80 of the tailnet address: that is its
    own container, which the update replaces, so http://palaia/ stays; a
    container of another service on port 80 does take it."""
    palaia = {
        "bindings": (
            "8420/tcp 100.64.0.7 8420\n8420/tcp 100.64.0.7 80\n"
            "8420/tcp 127.0.0.1 8420\n8422/tcp 127.0.0.1 8422\n"
        ),
        "mounts": "palaia_home\n",
        "state": "running ghcr.io/byte5ai/palaia:beta\n",
    }
    own = "palaia|running|ghcr.io/byte5ai/palaia:beta|100.64.0.7:80->8420/tcp"
    _server(
        tmp_path,
        palaia=palaia,
        containers=(own,),
        listeners=("100.64.0.7:80 docker-proxy", "100.64.0.7:8420 docker-proxy"),
        tailscale_ip="100.64.0.7",
    )
    update = _sh(tmp_path, "check_report\n", look=UPDATE_LOOK)
    assert update.returncode == 0, update.stderr
    assert "port 80 on the tailnet address: free, so palaia opens as http://palaia/." in (
        update.stdout
    )
    assert "used by" not in update.stdout
    assert "other programs listening: none." in update.stdout
    _server(
        tmp_path,
        palaia=palaia,
        containers=(own, "web|running|nginx:1|0.0.0.0:80->80/tcp"),
        listeners=("0.0.0.0:80 docker-proxy", "100.64.0.7:8420 docker-proxy"),
        tailscale_ip="100.64.0.7",
    )
    other = _sh(tmp_path, "check_report\n", look=UPDATE_LOOK)
    assert (
        "port 80 on the tailnet address: used by container 'web', so palaia's address"
        " keeps its port number: http://palaia:8420/." in other.stdout
    ), other.stdout


def test_the_check_without_a_tailnet_name_gives_the_number_address(tmp_path: Path) -> None:
    """On a tailnet, but Tailscale's settings unread or MagicDNS off: no empty
    name, no http:/// — the address is the tailnet IP with palaia's port."""
    _server(tmp_path, tailscale_ip="100.64.0.7")
    for look in ("", "name=box.tail1234.ts.net\nmagicdns=0\nfunnel_port=443\n"):
        out = _sh(tmp_path, "check_report\n", look=look).stdout
        assert "palaia's address: http://100.64.0.7:8420/ (MagicDNS is off or not known" in out
        assert "''" not in out
        assert "http:///" not in out
        assert "https://." not in out
    unread = _sh(tmp_path, "check_report\n").stdout
    assert "Tailscale's settings could not be read" in unread
    assert "cloud access: not known here" in unread


def test_all_funnel_ports_taken_says_cloud_access_is_not_possible(tmp_path: Path) -> None:
    _server(tmp_path, tailscale_ip="100.64.0.7")
    look = "name=box.tail1234.ts.net\nmagicdns=1\nfunnel_port=\n"
    result = _sh(tmp_path, "check_report\n", look=look)
    assert "cloud access: not possible here — all three ports Funnel offers" in result.stdout


SNAPSHOT_SERVER = {
    "listeners": ("0.0.0.0:22 sshd", "0.0.0.0:80 nginx"),
    "containers": ("agents|running|example/agents:2|0.0.0.0:80->80/tcp",),
    "ufw": "Status: active\n\nTo Action From\n-- ------ ----\n22/tcp ALLOW 203.0.113.7\n",
}


def test_other_services_unchanged_after_the_install_say_so(tmp_path: Path) -> None:
    """palaia's own additions — its container, docker-proxy, its firewall rule,
    its Funnel — do not count as a change to the others."""
    _server(tmp_path, **SNAPSHOT_SERVER)  # type: ignore[arg-type]
    look = "name=agents.tail1234.ts.net\nother_entry=https://agents:443/ -> http://127.0.0.1:3000\n"
    before = _sh(tmp_path, "others_snapshot\n", look=look)
    assert before.returncode == 0, before.stderr
    assert "container agents|running|example/agents:2|0.0.0.0:80->80/tcp" in before.stdout
    assert "listening sshd on 0.0.0.0:22" in before.stdout
    assert "tailscale name agents.tail1234.ts.net" in before.stdout
    assert "tailscale serve https://agents:443/ -> http://127.0.0.1:3000" in before.stdout
    assert "firewall rule 22/tcp ALLOW 203.0.113.7" in before.stdout
    _server(
        tmp_path,
        listeners=(*SNAPSHOT_SERVER["listeners"], "100.64.0.7:8420 docker-proxy"),
        containers=(*SNAPSHOT_SERVER["containers"], "palaia|running|ghcr.io/byte5ai/palaia:beta|"),
        ufw=SNAPSHOT_SERVER["ufw"] + "8420/tcp on tailscale0 ALLOW Anywhere\n",  # type: ignore[operator]
    )
    after = _sh(
        tmp_path,
        "report_others\n",
        look=look + "other_entry=\n",
        OTHERS_BEFORE=before.stdout,
    )
    assert after.returncode == 0, after.stderr
    assert "other services: as before ✓" in after.stdout
    assert "WARNING" not in after.stdout


def test_a_changed_service_is_named_after_the_install(tmp_path: Path) -> None:
    _server(tmp_path, **SNAPSHOT_SERVER)  # type: ignore[arg-type]
    look = "name=agents.tail1234.ts.net\nother_entry=https://agents:443/ -> http://127.0.0.1:3000\n"
    before = _sh(tmp_path, "others_snapshot\n", look=look).stdout
    _server(
        tmp_path,
        listeners=("0.0.0.0:22 sshd",),
        containers=("agents|exited|example/agents:2|",),
        ufw="Status: active\n\nTo Action From\n-- ------ ----\n",
    )
    after = _sh(
        tmp_path, "report_others\n", look="name=palaia.tail1234.ts.net\n", OTHERS_BEFORE=before
    )
    out = after.stdout
    assert "WARNING: other services: these were here before the install" in out
    for gone in (
        "container agents|running|example/agents:2|0.0.0.0:80->80/tcp",
        "listening nginx on 0.0.0.0:80",
        "tailscale name agents.tail1234.ts.net",
        "tailscale serve https://agents:443/ -> http://127.0.0.1:3000",
        "firewall rule 22/tcp ALLOW 203.0.113.7",
    ):
        assert f"palaia:     {gone}" in out, gone
    assert "listening sshd" not in out


# --- palaia's add-on supervisor (ADR-008): its own, never another's ------------
# (#816: a rerun reports no change for it; #805: a container of that name
# palaia did not start is never removed.)

#: What `inspect` says about palaia's own supervisor: `palaia supervisor`
#: with its control volume (run_addons, install.sh).
OURS = '["palaia"]|["supervisor"]|palaia_addons_control\n'
#: Someone's own container that happens to have the name.
FOREIGN = '["/docker-entrypoint.sh"]|["nginx","-g","daemon off;"]|\n'


def _supervisor(fake: Path, inspect: str, name: str = "palaia-addons") -> None:
    (fake / f"addons-{name}.txt").write_text(inspect, encoding="utf-8")


def test_a_rerun_reports_no_change_for_palaias_own_supervisor(tmp_path: Path) -> None:
    """The update replaces palaia-addons with the new image; that is palaia's
    own change, not another service's (#816)."""

    def server(version: str) -> None:
        fake = _server(
            tmp_path,
            containers=(
                f"palaia|running|ghcr.io/byte5ai/palaia:{version}|100.64.0.7:8420->8420/tcp",
                f"palaia-addons|running|ghcr.io/byte5ai/palaia:{version}|",
                "agents|running|example/agents:2|",
            ),
            palaia={"state": f"running ghcr.io/byte5ai/palaia:{version}\n"},
        )
        _supervisor(fake, OURS)

    server("3.3.0-rc15")
    before = _sh(tmp_path, "others_snapshot\n")
    assert before.returncode == 0, before.stderr
    assert "container agents|running|example/agents:2|" in before.stdout
    assert "palaia-addons" not in before.stdout
    server("3.3.0-rc16")
    after = _sh(tmp_path, "report_others\n", OTHERS_BEFORE=before.stdout)
    assert after.returncode == 0, after.stderr
    assert "other services: as before ✓" in after.stdout
    assert "WARNING" not in after.stdout
    check = _sh(tmp_path, "check_report\n").stdout
    assert "container 'agents'" in check
    assert "palaia-addons" not in check


def test_a_container_of_that_name_palaia_did_not_start_is_another_service(
    tmp_path: Path,
) -> None:
    fake = _server(tmp_path, containers=("palaia-addons|running|nginx:1|0.0.0.0:80->80/tcp",))
    _supervisor(fake, FOREIGN)
    out = _sh(tmp_path, "others_snapshot\n").stdout
    assert "container palaia-addons|running|nginx:1|0.0.0.0:80->80/tcp" in out
    # Mounted the control volume, but not started as `palaia supervisor`.
    _supervisor(fake, '["palaia"]|["serve"]|palaia_addons_control\n')
    assert "container palaia-addons|" in _sh(tmp_path, "others_snapshot\n").stdout


def test_the_check_says_the_install_would_stop_on_that_name(tmp_path: Path) -> None:
    """With palaia installed: rename the other container. Without: install
    palaia under a name that is free, which leaves that container alone."""
    fake = _server(
        tmp_path,
        containers=("palaia-addons|running|nginx:1|",),
        palaia={"state": "running ghcr.io/byte5ai/palaia:beta\n"},
    )
    _supervisor(fake, FOREIGN)
    out = _sh(tmp_path, "check_report\n").stdout
    assert (
        "palaia check: the install would stop before changing anything: a container named "
        "'palaia-addons' is here that palaia did not start, and palaia needs that name for "
        "the container that runs its add-ons. palaia leaves that container as it is.\n"
        "palaia check:   Give that container another name, then run this again: "
        "docker rename palaia-addons palaia-addons-other\n"
    ) in out
    (fake / "state.txt").unlink()
    (fake / "container-palaia2").touch()
    _supervisor(fake, FOREIGN, "palaia3-addons")
    out = _sh(tmp_path, "check_report\n").stdout
    assert (
        "palaia check:   To install palaia beside it under another name, run: "
        "curl -fsSL https://get.palaia.ai | PALAIA_CONTAINER_NAME=palaia4 sh\n"
    ) in out
    # palaia's own supervisor, or none, is no reason to stop.
    _supervisor(fake, OURS)
    assert "would stop" not in _sh(tmp_path, "check_report\n").stdout
    (fake / "addons-palaia-addons.txt").unlink()
    assert "would stop" not in _sh(tmp_path, "check_report\n").stdout


def test_the_name_offered_beside_a_clash_is_free_also_past_palaia9(tmp_path: Path) -> None:
    """With palaia2 to palaia9 all taken, the name offered is palaia10, not
    palaia9 again (review of rc16, #879): the recovery command must create a
    new installation, never meet another clash or update palaia9."""
    fake = _server(tmp_path, palaia={"state": "running ghcr.io/byte5ai/palaia:beta\n"})
    for n in range(2, 10):
        (fake / f"container-palaia{n}").touch()
    assert _sh(tmp_path, "free_container_name\n").stdout == "palaia10\n"
    _supervisor(fake, FOREIGN, "palaia10-addons")
    assert _sh(tmp_path, "free_container_name\n").stdout == "palaia11\n"


def _early_stop() -> str:
    """The install's stop on that name, as the install text has it."""
    text = SCRIPT.read_text(encoding="utf-8")
    match = re.search(r'^clash="\$\(addons_name_clash </dev/null\)"\n.*?\n', text, re.M)
    assert match, "the install no longer stops on a foreign add-on container"
    # Before anything changes: before Docker is installed or a container is
    # started, but after the other services were noted.
    assert text.index("OTHERS_BEFORE=") < match.start() < text.index("# --- Docker ---")
    return match.group(0)


def test_the_install_stops_before_any_change_on_that_name(tmp_path: Path) -> None:
    fake = _server(tmp_path, containers=("palaia-addons|running|nginx:1|",))
    _supervisor(fake, FOREIGN)
    result = _sh(tmp_path, _early_stop() + "echo went-on\n", DOCKER="docker")
    assert result.returncode == 1
    assert "went-on" not in result.stdout
    assert result.stderr == (
        "palaia: ERROR: a container named 'palaia-addons' is here that palaia did not "
        "start, and palaia needs that name for the container that runs its add-ons. palaia "
        "leaves that container as it is. Nothing was changed. To install palaia beside it "
        "under another name, run: curl -fsSL https://get.palaia.ai | PALAIA_CONTAINER_NAME="
        "palaia2 sh\n"
    )
    assert _docker_calls(tmp_path) == []
    _supervisor(fake, OURS)
    ours = _sh(tmp_path, _early_stop() + "echo went-on\n", DOCKER="docker")
    assert ours.returncode == 0, ours.stderr
    assert ours.stdout == "went-on\n"


def _run_addons(tmp_path: Path) -> subprocess.CompletedProcess[str]:
    return _sh(
        tmp_path,
        _function("run_addons") + "run_addons\n",
        DOCKER="docker",
        IMAGE="ghcr.io/byte5ai/palaia:beta",
    )


SUPERVISOR_HEALTH = (
    "--health-cmd grep -qF /run/palaia-addons/supervisor.sock /proc/net/unix --health-interval 30s "
    "--health-timeout 5s --health-start-period 10s --health-retries 3"
)


def test_starting_the_supervisor_replaces_only_palaias_own(tmp_path: Path) -> None:
    fake = _server(tmp_path)
    _supervisor(fake, OURS)
    result = _run_addons(tmp_path)
    assert result.returncode == 0, result.stderr
    rm, run = _docker_calls(tmp_path)
    assert rm == "docker rm -f palaia-addons"
    assert run.startswith("docker run -d --name palaia-addons --entrypoint palaia ")
    assert run.endswith(" ghcr.io/byte5ai/palaia:beta supervisor")
    # Its own health check: the image's checks the hub over HTTP.
    assert SUPERVISOR_HEALTH in run
    (fake / "calls.log").unlink()
    assert _run_addons(tmp_path).returncode == 0  # none there: just started
    assert [call.split()[1] for call in _docker_calls(tmp_path)] == ["run"]


def test_a_container_of_that_name_palaia_did_not_start_is_never_removed(
    tmp_path: Path,
) -> None:
    fake = _server(tmp_path, palaia={"state": "running x\n"})
    _supervisor(fake, FOREIGN)
    result = _run_addons(tmp_path)
    assert result.returncode == 1
    assert "a container named 'palaia-addons' is here that palaia did not start" in result.stderr
    assert _docker_calls(tmp_path) == []
    assert (fake / "addons-palaia-addons.txt").exists()


def _addons_ready(tmp_path: Path, states: list[str], **env: str) -> int:
    """addons_ready against a supervisor that reports ``states`` (status,
    restart count, health) one per check; an empty line: no such container."""
    answers = tmp_path / "states.txt"
    answers.write_text("".join(f"{state}\n" for state in states), encoding="utf-8")
    _stub(
        tmp_path,
        "docker",
        f'line="$(head -n1 "{answers}")"\n'
        f'tail -n +2 "{answers}" > "{answers}.next"; mv "{answers}.next" "{answers}"\n'
        '[ -n "$line" ] || exit 1\n'
        'echo "$line"\n',
    )
    _stub(tmp_path, "sleep", "exit 0\n")
    result = _run(
        _function("addons_ready") + "addons_ready\n",
        {"DOCKER": "docker", "ADDONS_CONTAINER": "palaia-addons", **env},
        tmp_path,
    )
    return result.returncode


@pytest.mark.parametrize(
    ("states", "ready"),
    [
        (["running 0 starting", "running 0 starting", "running 0 healthy"], True),
        (["running 0 healthy"], True),
        (["running 0 starting", "exited 0 none"], False),  # it stopped
        (["running 0 starting", "restarting 1 starting"], False),  # it crashed
        (["running 1 healthy"], False),  # it crashed and came back
        (["running 0 unhealthy"], False),  # no control socket
        ([""], False),  # never started
        (["running 0 none"] * 4, False),  # no health check: never counts as ready
    ],
)
def test_the_install_waits_until_the_supervisor_is_healthy(
    tmp_path: Path, states: list[str], ready: bool
) -> None:
    assert (_addons_ready(tmp_path, states, ADDONS_WAIT="3") == 0) is ready


def test_a_supervisor_that_does_not_get_ready_fails_the_install(tmp_path: Path) -> None:
    """…after the hub answers and before the closing report, so an update
    through the dashboard goes back to the version before (#805)."""
    text = SCRIPT.read_text(encoding="utf-8")
    block = re.search(r'^log "waiting for \$\{ADDONS_CONTAINER\}.*?^fi\n', text, re.S | re.M)
    assert block
    assert text.index("# --- Readiness") < block.start() < text.index("\nreport_others\n")
    _stub(
        tmp_path,
        "docker",
        'case "$1" in\n'
        '  inspect) echo "exited 0 none" ;;\n'
        '  logs) echo "Error: permission denied on /var/run/docker.sock" ;;\n'
        "esac\n",
    )
    _stub(tmp_path, "sleep", "exit 0\n")
    result = _run(
        HELPERS + _function("addons_ready") + block.group(0) + "echo went-on\n",
        {"DOCKER": "docker", "ADDONS_CONTAINER": "palaia-addons"},
        tmp_path,
    )
    assert result.returncode == 1
    assert "went-on" not in result.stdout
    assert result.stderr == (
        "palaia: ERROR: palaia-addons, which runs palaia's add-ons, did not start. "
        "Its last log lines:\n"
        "    Error: permission denied on /var/run/docker.sock\n"
        "palaia: ERROR: Fix what they name and run this again; your data is kept.\n"
    )


def _firewall(tmp_path: Path, status: str, **env: str) -> list[str]:
    calls = tmp_path / "ufw-calls.log"
    _stub(
        tmp_path,
        "ufw",
        f'if [ "$1" = status ]; then printf "%s" "{status}"; exit 0; fi\n'
        f'echo "ufw $*" >> "{calls}"\n',
    )
    _ss(tmp_path, [])
    result = _run(
        HELPERS + _function("ufw_state") + _function("firewall_rules") + "firewall_rules\n",
        {"SUDO": "", "PORT": "8420", **env},
        tmp_path,
    )
    assert result.returncode == 0, result.stderr
    (tmp_path / "firewall.out").write_text(result.stdout, encoding="utf-8")
    return calls.read_text(encoding="utf-8").splitlines() if calls.exists() else []


def test_an_active_firewall_is_left_exactly_as_it_is(tmp_path: Path) -> None:
    """#706, #823: an active ufw is someone's choice, and on a server that was
    set up before, palaia changes nothing of its firewall. Adding "allow
    OpenSSH" would open SSH to everyone on a server that allowed it from one
    address; palaia's hub needs no rule (Docker forwards its ports to the
    tailnet address before ufw sees them)."""
    calls = _firewall(tmp_path, "Status: active\\n", PALAIA_FIREWALL="on")
    assert calls == []
    assert "ufw: on; palaia changed none of its rules." in (tmp_path / "firewall.out").read_text(
        encoding="utf-8"
    )


def test_an_inactive_firewall_is_switched_on_only_when_asked(tmp_path: Path) -> None:
    assert _firewall(tmp_path, "Status: inactive\\n") == []
    calls = _firewall(tmp_path, "Status: inactive\\n", PALAIA_FIREWALL="on")
    assert calls[0] == "ufw allow OpenSSH"
    assert calls[-1] == "ufw --force enable"


def test_a_server_on_a_tailnet_keeps_its_name(tmp_path: Path) -> None:
    """#701/#706: a name asked for does not rename a machine another service
    is reached at; the installer says that it keeps the name."""
    _server(tmp_path)
    body = _function("note_kept_name") + 'TS_LOOK="name=agents.tail1234.ts.net"\nnote_kept_name\n'
    other = _sh(tmp_path, body, PALAIA_TS_HOSTNAME="mcp")
    assert "it is on it as 'agents'" in other.stdout, other.stderr
    assert "(PALAIA_TS_HOSTNAME=mcp is not used)" in other.stdout
    same = _sh(tmp_path, body, PALAIA_TS_HOSTNAME="agents")
    assert same.stdout == ""


# --- palaia's hub container: its own, never another's (#838) -----------------

#: What `inspect` says about palaia's own hub: palaia's entrypoint, and its
#: data at /data (this installer, install.sh, the compose files).
OURS_HUB = '["/opt/palaia/entrypoint.sh"]|/data\n'
#: What `inspect` says about a container named palaia that someone else
#: started: their image's entrypoint, and no palaia data at /data.
FOREIGN_HUB = '["/docker-entrypoint.sh"]|\n'


def _foreign_hub(tmp_path: Path) -> Path:
    """Someone's own web server, named palaia and on palaia's port."""
    return _server(
        tmp_path,
        containers=("palaia|running|nginx:1|0.0.0.0:8420->80/tcp",),
        listeners=("0.0.0.0:8420 docker-proxy",),
        palaia={
            "state": "running nginx:1\n",
            "mounts": "their_data\n",
            "bindings": "80/tcp * 8420\n",
            "hub": FOREIGN_HUB,
        },
    )


@pytest.mark.parametrize(
    ("inspect", "owner"),
    [
        (OURS_HUB, "ours"),
        # palaia's image, but not started as its hub.
        ('["/opt/palaia/entrypoint.sh"]|\n', "foreign"),
        ('["palaia"]|/data\n', "foreign"),
        (FOREIGN_HUB, "foreign"),
    ],
)
def test_only_a_hub_palaia_started_counts_as_palaias(
    tmp_path: Path, inspect: str, owner: str
) -> None:
    _server(tmp_path, palaia={"state": "running x\n", "hub": inspect})
    assert _sh(tmp_path, "hub_owner\n").stdout == f"{owner}\n"
    (tmp_path / "fake" / "state.txt").unlink()
    assert _sh(tmp_path, "hub_owner\n").stdout == "none\n"


def test_a_container_of_palaias_name_palaia_did_not_start_is_another_service(
    tmp_path: Path,
) -> None:
    """Its ports, its data and its name are not palaia's."""
    _foreign_hub(tmp_path)
    out = _sh(tmp_path, "others_snapshot\n").stdout
    assert "container palaia|running|nginx:1|0.0.0.0:8420->80/tcp" in out
    assert _sh(tmp_path, "port_users 8420\n").stdout == "container 'palaia'\n"
    adopted = _sh(tmp_path, 'adopt_installed_ports\necho "$PORT $CLOUD_PORT"\npalaia_data\n')
    assert adopted.stdout == "8420 8422\n\n", adopted.stderr
    assert "in use: container 'palaia'" in _sh(tmp_path, "server_reasons\n").stdout


def test_the_check_says_the_install_would_stop_on_palaias_name(tmp_path: Path) -> None:
    fake = _foreign_hub(tmp_path)
    out = _sh(tmp_path, "check_report\n").stdout
    assert "palaia check: palaia: not installed." in out
    assert "palaia check:   container 'palaia': running, image nginx:1" in out
    assert (
        "palaia check: the install would stop before changing anything: a container named "
        "'palaia' is here that palaia did not start, and palaia needs that name for its own "
        "container. palaia leaves that container as it is.\n"
        "palaia check:   To install palaia beside it under another name, run: "
        "curl -fsSL https://get.palaia.ai | PALAIA_CONTAINER_NAME=palaia2 sh\n"
    ) in out
    # palaia's own hub is no reason to stop.
    (fake / "hub.txt").unlink()
    ours = _sh(tmp_path, "check_report\n").stdout
    assert "palaia check: palaia: installed, running (container 'palaia'" in ours
    assert "would stop" not in ours


def _hub_stop() -> str:
    """The install's stop on palaia's name, as the install text has it."""
    text = SCRIPT.read_text(encoding="utf-8")
    match = re.search(r'^clash="\$\(hub_name_clash </dev/null\)"\n.*?\n', text, re.M)
    assert match, "the install no longer stops on a foreign container of palaia's name"
    # Before anything changes, and before the port check, whose way out is to
    # run the same command again.
    port_check = text.index('taken="$(port_users "$PORT" </dev/null)"')
    assert text.index("OTHERS_BEFORE=") < match.start() < port_check
    assert port_check < text.index("# --- Docker ---")
    return match.group(0)


def test_the_install_stops_before_any_change_on_palaias_name(tmp_path: Path) -> None:
    fake = _foreign_hub(tmp_path)
    result = _sh(tmp_path, _hub_stop() + "echo went-on\n", DOCKER="docker")
    assert result.returncode == 1
    assert "went-on" not in result.stdout
    assert result.stderr == (
        "palaia: ERROR: a container named 'palaia' is here that palaia did not start, and "
        "palaia needs that name for its own container. palaia leaves that container as it is. "
        "Nothing was changed. To install palaia beside it under another name, run: "
        "curl -fsSL https://get.palaia.ai | PALAIA_CONTAINER_NAME=palaia2 sh\n"
    )
    assert _docker_calls(tmp_path) == []
    (fake / "hub.txt").unlink()
    ours = _sh(tmp_path, _hub_stop() + "echo went-on\n", DOCKER="docker")
    assert ours.returncode == 0, ours.stderr
    assert ours.stdout == "went-on\n"


def _container_step() -> str:
    """The install's step that replaces palaia's container."""
    text = SCRIPT.read_text(encoding="utf-8")
    match = re.search(r"^# --- Container -+\n.*?^fi\n", text, re.S | re.M)
    assert match, "get-palaia.sh no longer has its # --- Container step"
    return match.group(0)


def test_only_palaias_own_hub_is_ever_replaced(tmp_path: Path) -> None:
    fake = _foreign_hub(tmp_path)
    result = _sh(tmp_path, _container_step() + "echo went-on\n", DOCKER="docker")
    assert result.returncode == 1
    assert "a container named 'palaia' is here that palaia did not start" in result.stderr
    assert "went-on" not in result.stdout
    assert _docker_calls(tmp_path) == []
    assert (fake / "state.txt").exists()
    (fake / "hub.txt").unlink()
    ours = _sh(tmp_path, _container_step() + "echo went-on\n", DOCKER="docker")
    assert ours.returncode == 0, ours.stderr
    assert _docker_calls(tmp_path) == ["docker rm -f palaia"]


#: `docker run` for start_fresh, run for real: the image's `palaia backup`
#: and `python3` are this checkout's, with the container's paths (``-v``)
#: mapped to the test's folders and a volume to the folder it names.
_FAKE_RUN = """\
import gzip, io, os, signal, subprocess, sys, tarfile
from pathlib import Path

fake = Path(os.environ["FAKE"])
args = sys.argv[2:]  # after "run"
mounts, entrypoint, user = {}, None, None
while args[0].startswith("-"):
    flag = args.pop(0)
    if flag in ("--rm", "-it", "-i", "-t"):
        continue
    value = args.pop(0)
    if flag == "-v":
        source, target = value.split(":")[:2]
        if not source.startswith("/"):
            source = (fake / f"volume-{source}").read_text().strip()
        mounts[target] = source
    elif flag == "--entrypoint":
        entrypoint = value
    elif flag == "--user":
        user = value
args.pop(0)  # the image

def host(arg):
    for target, source in mounts.items():
        if arg == target or arg.startswith(target + "/"):
            return source + arg[len(target):]
    return arg

(fake / "run-users.log").open("a").write(f"{entrypoint} {user}\\n")
if (fake / "run-fails").exists() and entrypoint == "palaia":
    sys.exit(1)
env = {**os.environ, "PALAIA_HOME": mounts.get("/data", "/nonexistent")}
old_image = (fake / "image-plain").exists()
if entrypoint == "palaia" and old_image:
    # An older image: its `palaia backup` cannot encrypt, and its walk skips
    # what it cannot read without a word, as rc15's did.
    out = Path(host(args[-1])) / "palaia-backup-20261212T120000Z.tar.gz"
    data = Path(mounts["/data"])
    with tarfile.open(out, "w:gz") as tar:
        for dirpath, dirnames, filenames in os.walk(data):
            for name in dirnames + filenames:
                path = Path(dirpath) / name
                try:
                    tar.add(path, arcname=str(path.relative_to(data)), recursive=False)
                except OSError:
                    pass
    code = 0
elif entrypoint == "palaia":
    command = [sys.executable, "-m", "palaia_hub.cli", *[host(a) for a in args]]
    code = subprocess.run(command, env=env, check=False).returncode
elif entrypoint == "python3":
    # An older image has no palaia that encrypts: its Python sees none.
    plain = ["-S"] if old_image else []
    command = [sys.executable, *plain, *[host(a) for a in args]]
    sys.exit(subprocess.run(command, env=env, check=False).returncode)
else:
    sys.exit(f"unexpected entrypoint {entrypoint}")
written = sorted(Path(host(args[-1])).glob("palaia-backup-*"))
damage = fake / "damage"
if code == 0 and damage.exists() and written:
    # The backup is damaged on its way to the disk.
    raw = written[0].read_bytes()
    if damage.read_text() == "crc":
        changed = bytearray(raw)
        changed[-8] ^= 0xFF
    elif damage.read_text() == "uid":
        # The second member's owner field is not a number, its checksum
        # made to fit again: tarfile stops reading there, without an error.
        tar = bytearray(gzip.decompress(raw))
        with tarfile.open(fileobj=io.BytesIO(bytes(tar))) as t:
            second = t.getmembers()[1].offset
        tar[second + 108 : second + 116] = b"0001x00\\x00"
        tar[second + 148 : second + 156] = b" " * 8
        tar[second + 148 : second + 156] = b"%06o\\x00 " % sum(tar[second : second + 512])
        changed = bytearray(gzip.compress(bytes(tar)))
    else:
        tar = bytearray(gzip.decompress(raw))
        with tarfile.open(fileobj=io.BytesIO(bytes(tar))) as t:
            second = t.getmembers()[1].offset
        tar[second + 10] ^= 0x01
        changed = bytearray(gzip.compress(bytes(tar)))
    written[0].write_bytes(bytes(changed))
if (fake / "starts-during-backup").exists() and entrypoint == "palaia":
    # Something starts palaia's container again while its data is backed up.
    (fake / "state.txt").write_text("running 2026-12-12T10:30:00.000000000Z\\n")
if (fake / "abort").exists():
    # The person stops the installer while the backup is written.
    os.kill(int((fake / "shell.pid").read_text()), signal.SIGTERM)
sys.exit(code)
"""

_SECRET = "s3cret-value-palaia-test"
_BACKUP_PASSWORD = "correct horse battery staple"


def _fresh(
    tmp_path: Path,
    *,
    run_ok: bool = True,
    sync_ok: bool = True,
    password: bool = False,
    image_plain: bool = False,
    damage: str = "",
    credentials: str = "",
    closed: str = "",
    abort: bool = False,
    linked: bool = False,
    container: str = "running",
    starts_during_backup: bool = False,
    starts_after_inspect: int | None = None,
    earlier_backups: tuple[str, ...] = (),
    backup_dir_fails: bool = False,
) -> tuple[subprocess.CompletedProcess[str], Path]:
    data = tmp_path / "volume-data"
    data.mkdir(exist_ok=True)
    (data / "config.yaml").write_text("owner: me\n", encoding="utf-8")
    # A secret store and its key, as SPEC-705 keeps them.
    (data / "secrets.key").write_text(_SECRET, encoding="utf-8")
    with sqlite3.connect(data / "secrets.sqlite3") as db:
        db.execute("create table secrets (value text)")
        db.execute("insert into secrets values (?)", (_SECRET,))
    (data / "vaults" / "main" / "projects").mkdir(parents=True, exist_ok=True)
    (data / "vaults" / "main" / "projects" / "control.md").write_text("# control\n", "utf-8")
    if credentials == "value":
        # A credential's value in the secret store (SPEC-705).
        with sqlite3.connect(data / "secrets.sqlite3") as db:
            db.execute("create table credential_values (credential text, value blob)")
            db.execute("insert into credential_values values ('mail', x'00')")
    elif credentials == "sign-in":
        # A sign-in to an outside server, its tokens in the secret store (SPEC-706).
        with sqlite3.connect(data / "secrets.sqlite3") as db:
            db.execute("create table upstream_oauth (upstream text, record text, value blob)")
            db.execute("insert into upstream_oauth values ('notes', 'tokens', x'00')")
    elif credentials == "shape":
        with sqlite3.connect(data / "credentials.sqlite3") as db:
            db.execute("create table credentials (name text)")
            db.execute("insert into credentials values ('mail')")
    if linked:
        # A second name for the secret store's file (a hard link).
        (data / "secrets-link.sqlite3").unlink(missing_ok=True)
        os.link(data / "secrets.sqlite3", data / "secrets-link.sqlite3")
    if password:
        backup_crypto.set_password(data, _BACKUP_PASSWORD)
    if closed:
        # A folder of the data that palaia's own user cannot read.
        (data / closed).chmod(0)
    fake = _server(
        tmp_path,
        palaia={"mounts": "palaia_home\n", "state": "running x\n", "bindings": ""},
    )
    (fake / "volume-palaia_home").write_text(f"{data}\n", encoding="utf-8")
    # "running" (stops when asked), "stop-fails", "stop-ignored",
    # "docker-down" or "absent" (only its data volume is left).
    if container == "absent":
        (fake / "state.txt").unlink()
    elif container != "running":
        (fake / container).touch()
    if starts_during_backup:
        (fake / "starts-during-backup").touch()
    if starts_after_inspect is not None:
        (fake / f"starts-after-inspect-{starts_after_inspect}").touch()
    run = fake / "run"
    run.write_text(f"#!{sys.executable}\n" + _FAKE_RUN, encoding="utf-8")
    run.chmod(0o755)
    if not run_ok:
        (fake / "run-fails").touch()
    if image_plain:
        (fake / "image-plain").touch()
    # `sync` goes into the same log as Docker's changes, to see the order.
    log_sync = f'echo "sync $*" >> "{fake / "calls.log"}"\n'
    _stub(tmp_path, "sync", GATE + "gate sync\n" + log_sync + ("" if sync_ok else "exit 1\n"))
    # A test is not root: `chown` only says what it would have changed.
    _stub(
        tmp_path,
        "chown",
        GATE + "gate chown\n" + f'echo "chown $*" >> "{fake / "chown.log"}"\n',
    )
    # The installer's own file steps, each one a step the matrix can fail.
    for tool in ("mkdir", "chmod", "mktemp", "ln", "rm"):
        real = shutil.which(tool)
        assert real is not None
        _stub(tmp_path, tool, GATE + f'gate {tool}\nexec {real} "$@"\n')
    if damage:
        (fake / "damage").write_text(damage, encoding="utf-8")
    if abort:
        (fake / "abort").touch()
    backups = tmp_path / "backups"
    for name in earlier_backups:
        backups.mkdir(mode=0o700, exist_ok=True)
        (backups / name).write_bytes(b"an earlier backup")
    if backup_dir_fails:
        # The backup folder cannot be made: its parent is read-only.
        locked = tmp_path / "locked"
        locked.mkdir()
        locked.chmod(0o500)
        backups = locked / "backups"
    try:
        return _run_fresh(tmp_path, backups), backups
    finally:
        if closed:
            (data / closed).chmod(0o700)
        if backup_dir_fails:
            (tmp_path / "locked").chmod(0o700)


def _run_fresh(tmp_path: Path, backups: Path) -> subprocess.CompletedProcess[str]:
    """Run the installer's fresh start against the stand-ins ``_fresh`` made."""
    fake = tmp_path / "fake"
    body = (
        _function("fresh_unstage")
        + _function("fresh_restart")
        + _function("cleanup")
        + "trap cleanup EXIT\ntrap 'cleanup; exit 130' INT TERM HUP\n"
        + f'echo $$ > "{fake / "shell.pid"}"\n'
        + "".join(
            _function(name)
            for name in (
                "fresh_check",
                "fresh_hub_state",
                "fresh_stop",
                "fresh_publish",
                "fresh_sweep",
                "start_fresh",
            )
        )
        + 'start_fresh\necho "volume=$VOLUME"\n'
    )
    env = {
        "DOCKER": "docker",
        "FRESH_BACKUP_DIR": str(backups),
        "IMAGE": "palaia:new",
        "FRESH_STAGING": "",
        "FRESH_RESTART": "0",
        "KEYFILE": "",
        "UFW_OPENED": "0",
    }
    env["FRESH_CHECK_PY"] = _fresh_check_py()
    return _sh(tmp_path, body, **env)


def _fresh_check_py() -> str:
    """The installer's own check of the backup, as the script sets it."""
    text = SCRIPT.read_text(encoding="utf-8")
    match = re.search(r"^FRESH_CHECK_PY='(.*?)'$", text, re.S | re.M)
    return match.group(1) if match else ""


def _docker_steps(tmp_path: Path) -> list[str]:
    """The Docker calls and syncs, each `docker run` cut to its entrypoint
    (the check's Python, logged with it, spans lines of its own)."""
    steps = []
    for call in _docker_calls(tmp_path):
        if not call.startswith(("docker ", "sync ")):
            continue
        if call.startswith("docker run "):
            entry = call.split("--entrypoint ", 1)[1].split(" ", 1)[0]
            call = f"docker run {entry}"
        steps.append(call)
    return steps


def _docker_calls(tmp_path: Path) -> list[str]:
    log = tmp_path / "fake" / "calls.log"
    return log.read_text(encoding="utf-8").splitlines() if log.exists() else []


#: What a fresh start runs before palaia's own backup: the check whether the
#: backup must be encrypted, then whether every file of the data is readable.
_PRECHECKS = ["docker run python3", "docker run python3"]


def _run_commands(tmp_path: Path) -> list[str]:
    """What each `docker run python3` ran: the check's command."""
    commands = []
    for call in _docker_calls(tmp_path):
        # The check's text ends in a newline; its command follows, after
        # the one space the log puts between arguments.
        if call.startswith(" ") and not call.startswith("  "):
            commands.append(call.split()[0])
    return commands


def _left_in(backups: Path) -> list[str]:
    """Everything a fresh start left in the backup folder, hidden ones too."""
    return sorted(p.relative_to(backups).as_posix() for p in backups.rglob("*"))


def test_a_fresh_start_backs_up_first_then_deletes_only_palaias_data(tmp_path: Path) -> None:
    result, backups = _fresh(tmp_path)
    assert result.returncode == 0, result.stderr
    files = list(backups.iterdir())
    assert len(files) == 1 and files[0].name.startswith("palaia-backup-")
    assert files[0].name.endswith(".tar.gz")
    assert stat.S_IMODE(backups.stat().st_mode) == 0o700
    assert stat.S_IMODE(files[0].stat().st_mode) == 0o600
    listing = subprocess.run(
        ["tar", "-tzf", str(files[0])], capture_output=True, text=True, check=True
    ).stdout
    assert "config.yaml" in listing
    assert "vaults/main/projects/control.md" in listing
    # Whether it must be encrypted and whether all is readable are known
    # first; then palaia's own backup, run as the owner of the data, then
    # checked; the backup, its folder and the folder above are on the disk
    # before palaia's container and data are deleted (#861).
    assert _docker_steps(tmp_path) == [
        "docker stop palaia",
        *_PRECHECKS,
        "docker run palaia",
        "docker run python3",
        f"sync {files[0]} {backups} {tmp_path}",
        "docker rm c0ffee-palaia",
        "docker volume rm palaia_home",
    ]
    assert _run_commands(tmp_path) == ["duty", "readable", "plain"]
    owner = f"{os.getuid()}:{os.getgid()}"
    users = (tmp_path / "fake" / "run-users.log").read_text(encoding="utf-8")
    assert users == "".join(f"{e} {owner}\n" for e in ("python3", "python3", "palaia", "python3"))
    # palaia writes into a folder of the data's owner; the file is root's.
    chowns = (tmp_path / "fake" / "chown.log").read_text(encoding="utf-8").splitlines()
    assert chowns[0].startswith(f"chown {owner} {backups}/.writing-")
    assert chowns[1].startswith("chown 0:0 ") and chowns[1].endswith(files[0].name)
    assert f"backed up to {files[0]}" in result.stdout
    assert result.stdout.strip().endswith("volume=palaia_home")


def test_a_fresh_start_with_a_backup_password_leaves_only_an_encrypted_backup(
    tmp_path: Path,
) -> None:
    """SPEC-705: with a backup password set every archive is encrypted, the
    one a fresh start leaves behind too. It holds no readable secret, opens
    with the password, and a wrong password opens nothing."""
    result, backups = _fresh(tmp_path, password=True)
    assert result.returncode == 0, result.stderr
    files = list(backups.iterdir())
    assert len(files) == 1
    archive = files[0]
    # Not readable without the password: not a tar of the data, compressed
    # or not, and the secret appears nowhere in it.
    assert not tarfile.is_tarfile(archive)
    assert backup_crypto.is_sealed_archive(archive)
    assert _SECRET.encode() not in archive.read_bytes()
    assert archive.name.startswith("palaia-backup-") and archive.name.endswith(".zip")
    assert stat.S_IMODE(archive.stat().st_mode) == 0o600
    assert "encrypted with your backup password" in result.stdout
    assert _run_commands(tmp_path) == ["duty", "writer", "readable", "sealed"]
    assert _docker_steps(tmp_path)[-2:] == [
        "docker rm c0ffee-palaia",
        "docker volume rm palaia_home",
    ]

    restored = tmp_path / "restored"
    report = restore_archive(archive, restored, password=lambda: _BACKUP_PASSWORD)
    assert report.encrypted
    assert (restored / "secrets.key").read_text(encoding="utf-8") == _SECRET
    with sqlite3.connect(restored / "secrets.sqlite3") as db:
        assert db.execute("select value from secrets").fetchall() == [(_SECRET,)]
    with pytest.raises(backup_crypto.WrongBackupPasswordError):
        restore_archive(archive, tmp_path / "wrong", password=lambda: "not the password!")
    assert not (tmp_path / "wrong" / "secrets.key").exists()


def _kept(tmp_path: Path, result: subprocess.CompletedProcess[str], backups: Path) -> None:
    """Nothing was deleted and palaia runs again; no backup file is left."""
    assert result.returncode == 1, result.stdout
    steps = _docker_steps(tmp_path)
    assert steps[-1] == "docker start palaia"
    assert "docker volume rm palaia_home" not in steps
    assert not any(step.startswith("docker rm ") for step in steps)
    assert (tmp_path / "volume-data" / "config.yaml").exists()
    assert not backups.exists() or _left_in(backups) == []


def test_a_fresh_start_never_writes_a_plain_backup_when_a_password_is_set(
    tmp_path: Path,
) -> None:
    """An image whose backup cannot encrypt (an older version) never runs its
    backup: no plain file is written, not even for a moment, nothing is
    deleted, palaia runs on (finding H1.4)."""
    result, backups = _fresh(tmp_path, password=True, image_plain=True)
    _kept(tmp_path, result, backups)
    assert "a backup password is set, so the backup must be encrypted" in result.stderr
    assert "nothing was written or deleted" in result.stderr
    assert _docker_steps(tmp_path) == [
        "docker stop palaia",
        "docker run python3",
        "docker run python3",
        "docker start palaia",
    ]
    assert _run_commands(tmp_path) == ["duty", "writer"]
    assert (tmp_path / "volume-data" / "secrets.key").exists()


@pytest.mark.parametrize("credentials", ["value", "shape", "sign-in"])
@pytest.mark.parametrize("image_plain", [False, True], ids=["new-image", "older-image"])
def test_stored_credentials_without_a_key_file_stop_before_any_backup(
    tmp_path: Path, credentials: str, image_plain: bool
) -> None:
    """The credential store decides too, not only the key file: a hub that
    stores a credential but lost its key file gets no backup at all, plain
    or otherwise (finding H1.4)."""
    result, backups = _fresh(tmp_path, credentials=credentials, image_plain=image_plain)
    _kept(tmp_path, result, backups)
    assert (
        "palaia stores credentials or sign-ins to outside servers on this server, but its "
        "backup key file is missing"
    ) in result.stderr
    assert "docker run palaia" not in _docker_steps(tmp_path)
    assert _run_commands(tmp_path) == ["duty"]


@pytest.mark.parametrize("damage", ["crc", "header", "uid"])
def test_a_damaged_backup_deletes_nothing(tmp_path: Path, damage: str) -> None:
    """Damage the old check did not see (finding H1.2): only the gzip CRC,
    or a second TAR header with a valid gzip around it; and (extra round J1)
    a second header whose owner field is no number, checksum intact, which
    the installer's own parser read as whole while restore's stopped after
    the first member. The installer reads the archive with restore's reader
    and keeps palaia's data."""
    result, backups = _fresh(tmp_path, damage=damage)
    _kept(tmp_path, result, backups)
    assert "the backup did not work, so nothing was deleted" in result.stderr
    assert _run_commands(tmp_path) == ["duty", "readable", "plain"]


@pytest.mark.skipif(os.geteuid() == 0, reason="root reads every folder; CI runs as a normal user")
@pytest.mark.parametrize("image_plain", [False, True], ids=["new-image", "older-image"])
def test_data_palaias_user_cannot_read_stops_before_the_backup(
    tmp_path: Path, image_plain: bool
) -> None:
    """A vault folder the data's owner cannot read (finding H1.3): an older
    image's backup would leave its notes out without a word. The installer
    finds it before any backup runs, names it and keeps the data."""
    result, backups = _fresh(tmp_path, closed="vaults/main/projects", image_plain=image_plain)
    _kept(tmp_path, result, backups)
    assert "palaia's own user cannot read part of its data" in result.stderr
    assert "vaults/main/projects" in result.stderr
    assert "sudo chown -R" in result.stderr
    assert "docker run palaia" not in _docker_steps(tmp_path)
    assert _run_commands(tmp_path) == ["duty", "readable"]


def test_two_names_for_one_database_survive_a_fresh_start_with_a_password(
    tmp_path: Path,
) -> None:
    """Extra round J1.2: a SQLite file with a second name (a hard link). The
    backup stored the second name as a link that carries data; the ZIP check
    could not look inside, the data was deleted, and the right password then
    restored nothing. Now each name is a whole file, and the backup the
    fresh start leaves behind restores both."""
    result, backups = _fresh(tmp_path, password=True, linked=True)
    assert result.returncode == 0, result.stderr
    (archive,) = list(backups.iterdir())
    assert _docker_steps(tmp_path)[-1] == "docker volume rm palaia_home"
    restored = tmp_path / "restored"
    restore_archive(archive, restored, password=lambda: _BACKUP_PASSWORD)
    for name in ("secrets.sqlite3", "secrets-link.sqlite3"):
        with sqlite3.connect(restored / name) as db:
            assert db.execute("select value from secrets").fetchall() == [(_SECRET,)]


@pytest.mark.parametrize("container", ["stop-fails", "stop-ignored", "docker-down"])
def test_a_hub_that_does_not_stop_is_neither_backed_up_nor_deleted(
    tmp_path: Path, container: str
) -> None:
    """Extra round J1.3: every `docker stop` error was ignored, so the checks
    and the backup ran while palaia went on writing, and what it wrote after
    the backup was deleted with the data. Now the container must be stopped
    (or gone) before the first check, whatever `docker stop` said."""
    result, backups = _fresh(tmp_path, container=container)
    _kept(tmp_path, result, backups)
    assert "palaia's container 'palaia' did not stop" in result.stderr
    assert "nothing was backed up or deleted" in result.stderr
    if container == "stop-fails":
        assert "permission denied" in result.stderr
    assert _docker_steps(tmp_path) == ["docker stop palaia", "docker start palaia"]
    assert not backups.exists()


def test_a_hub_started_during_the_backup_deletes_nothing(tmp_path: Path) -> None:
    """The container was stopped, then started again while the backup ran:
    the backup may lack what it wrote since. It is not kept, nothing is
    deleted."""
    result, backups = _fresh(tmp_path, starts_during_backup=True)
    _kept(tmp_path, result, backups)
    assert "was started again while its data was backed up" in result.stderr
    assert _run_commands(tmp_path) == ["duty", "readable", "plain"]


def test_data_without_a_container_is_still_backed_up_and_deleted(tmp_path: Path) -> None:
    """Only palaia's data volume is left, its container gone: `docker stop`
    fails for want of one, and the fresh start goes on with the backup."""
    result, backups = _fresh(tmp_path, container="absent")
    assert result.returncode == 0, result.stderr
    (archive,) = list(backups.iterdir())
    assert check_plain_archive(archive) > 3
    assert _docker_steps(tmp_path)[0] == "docker stop palaia"
    assert _docker_steps(tmp_path)[-1] == "docker volume rm palaia_home"


DOCS_RESTORE = (
    Path(__file__).resolve().parents[3] / "site" / "docs" / "src" / "content" / "docs"
) / "backup-restore.md"


def _doc_block(after: str) -> str:
    """The first ```bash block of the restore guide after the line holding
    ``after``, as a person copies it."""
    text = DOCS_RESTORE.read_text(encoding="utf-8")
    start = text.index("```bash\n", text.index(after)) + len("```bash\n")
    return text[start : text.index("```", start)]


def test_the_documented_restore_of_a_fresh_start_backup_works(tmp_path: Path) -> None:
    """#952: the guide's own commands, as written, restore the encrypted
    backup a fresh start left in the root-only folder: copied out for
    palaia's user first, then restored with palaia's `restore`. Only `sudo`
    and the owner change (a test is not root) stand in."""
    result, backups = _fresh(tmp_path, password=True)
    assert result.returncode == 0, result.stderr
    (archive,) = backups.iterdir()
    assert archive.name.endswith(".zip")
    # The data volume the fresh start deleted, made again (empty).
    restored = tmp_path / "restored-volume"
    restored.mkdir()
    (tmp_path / "fake" / "volume-palaia_home").write_text(f"{restored}\n", encoding="utf-8")
    copy_dir = tmp_path / "copy"
    copy_dir.mkdir()
    copy = (
        _doc_block("the file out for it first")
        .replace("/tmp/", f"{copy_dir}/")
        .replace("cd /tmp", f"cd {copy_dir}")
        .replace("/var/backups/palaia/palaia-backup-YOUR-FILE.zip", str(archive))
    )
    restore = _doc_block("### An encrypted backup").replace(
        "palaia-backup-YOUR-FILE.zip", archive.name
    )
    assert "sudo install" in copy and "restore /backup/" in restore
    _stub(tmp_path, "sudo", 'exec "$@"\n')
    # Not root: `install` keeps the file's owner instead of giving it to 1000.
    _stub(
        tmp_path,
        "install",
        'args=""\nwhile [ $# -gt 0 ]; do case "$1" in -o|-g) shift 2 ;; '
        '*) args="$args $1"; shift ;; esac; done\nexec /usr/bin/install $args\n',
    )
    done = subprocess.run(
        ["sh", "-c", f"set -eu\n{copy}\n{restore}"],
        env={
            "PATH": f"{tmp_path / 'bin'}{os.pathsep}{os.environ['PATH']}",
            "FAKE": str(tmp_path / "fake"),
        },
        input=f"{_BACKUP_PASSWORD}\n",
        capture_output=True,
        text=True,
        timeout=120,
        check=False,
    )
    assert done.returncode == 0, done.stderr
    assert (restored / "config.yaml").read_text(encoding="utf-8") == "owner: me\n"
    assert (restored / "secrets.key").read_text(encoding="utf-8") == _SECRET
    assert (restored / "vaults" / "main" / "projects" / "control.md").exists()


def test_a_stopped_fresh_start_leaves_no_backup_file(tmp_path: Path) -> None:
    """The installer is stopped while the backup is being written: what was
    written is removed on the way out, nothing is deleted, and the palaia it
    stopped runs again (#985)."""
    result, backups = _fresh(tmp_path, abort=True)
    assert result.returncode == 130, result.stderr
    assert _left_in(backups) == []
    steps = _docker_steps(tmp_path)
    assert "docker volume rm palaia_home" not in steps
    assert steps[-2:] == ["docker run palaia", "docker start palaia"]


def test_a_backup_folder_that_cannot_be_made_leaves_palaia_running(tmp_path: Path) -> None:
    """#985: the stopped palaia is started again; nothing is deleted."""
    result, _backups = _fresh(tmp_path, backup_dir_fails=True)
    assert result.returncode == 1, result.stdout
    assert "could not make the backup folder" in result.stderr
    steps = _docker_steps(tmp_path)
    assert steps == ["docker stop palaia", *_PRECHECKS, "docker start palaia"]
    assert (tmp_path / "volume-data" / "config.yaml").exists()


def test_a_container_started_after_the_last_look_is_not_deleted(tmp_path: Path) -> None:
    """#983: palaia is started again right after the last look at it, before
    the deletion: its container is not forced out, its data stays, and the
    backup that may lack what it wrote since goes."""
    result, backups = _fresh(tmp_path, starts_after_inspect=3)
    assert result.returncode == 1, result.stdout
    assert "was started again before its data could be deleted" in result.stderr
    steps = _docker_steps(tmp_path)
    assert "docker rm c0ffee-palaia" in steps
    assert not any(step.startswith("docker rm -f") for step in steps)
    assert "docker volume rm palaia_home" not in steps
    assert (tmp_path / "volume-data" / "config.yaml").exists()
    assert _left_in(backups) == []


def _same_second_names() -> tuple[str, ...]:
    """A backup's name for every second of the next two minutes: whichever
    second the backup is written in, an earlier one has its name."""
    now = int(time.time())
    return tuple(
        time.strftime("palaia-backup-%Y%m%dT%H%M%SZ.tar.gz", time.gmtime(now + offset))
        for offset in range(-5, 120)
    )


def test_a_failed_fresh_start_never_deletes_an_earlier_backup_of_the_same_second(
    tmp_path: Path,
) -> None:
    """#984: the check of the new backup fails; an earlier backup that has
    the very same name stays."""
    names = _same_second_names()
    result, backups = _fresh(tmp_path, damage="crc", earlier_backups=names)
    assert result.returncode == 1, result.stdout
    assert sorted(p.name for p in backups.iterdir()) == sorted(names)
    assert all((backups / n).read_bytes() == b"an earlier backup" for n in names)


def test_a_fresh_start_never_replaces_an_earlier_backup_of_the_same_second(
    tmp_path: Path,
) -> None:
    names = _same_second_names()
    result, backups = _fresh(tmp_path, earlier_backups=names)
    assert result.returncode == 0, result.stderr
    assert all((backups / n).read_bytes() == b"an earlier backup" for n in names)
    (new,) = [p for p in backups.iterdir() if p.name not in names]
    assert new.name.endswith("-2.tar.gz")
    assert f"backed up to {new}" in result.stdout


def test_a_failed_backup_deletes_nothing_and_palaia_runs_on(tmp_path: Path) -> None:
    result, backups = _fresh(tmp_path, run_ok=False)
    _kept(tmp_path, result, backups)
    assert "the backup did not work, so nothing was deleted" in result.stderr
    assert _docker_steps(tmp_path) == [
        "docker stop palaia",
        *_PRECHECKS,
        "docker run palaia",
        "docker start palaia",
    ]


def test_a_backup_that_cannot_be_put_on_the_disk_deletes_nothing(tmp_path: Path) -> None:
    """#861: a sync that fails (a full or failing disk) stops like a failed
    backup: palaia's data stays, palaia runs on, and no backup is left that
    may not be complete."""
    result, backups = _fresh(tmp_path, sync_ok=False)
    _kept(tmp_path, result, backups)
    assert result.stderr == (
        "palaia: ERROR: the backup did not work, so nothing was deleted; palaia runs on with "
        "its data. The disk may be full: make room on it, then run this again.\n"
    )
    *before, synced, start = _docker_steps(tmp_path)
    assert before == [
        "docker stop palaia",
        *_PRECHECKS,
        "docker run palaia",
        "docker run python3",
    ]
    assert synced.startswith("sync ")
    assert start == "docker start palaia"


def test_a_fresh_start_without_palaia_data_just_installs(tmp_path: Path) -> None:
    _server(tmp_path)
    body = _function("fresh_sweep") + _function("start_fresh") + "start_fresh\n"
    result = _sh(tmp_path, body, DOCKER="docker", FRESH_BACKUP_DIR=str(tmp_path / "none"))
    assert result.returncode == 0, result.stderr
    assert "no palaia data on this server; installing as new" in result.stdout
    assert _docker_calls(tmp_path) == []


def test_the_check_runs_here_and_starts_no_install(tmp_path: Path) -> None:
    """PALAIA_CHECK=1: the install text runs in this session with only the
    check's options — never the setup code — and no service, log file or
    status file is made."""
    payload = _payload(
        tmp_path,
        'echo "check=${PALAIA_CHECK:-} port=${PALAIA_INSTALL_PORT:-}'
        ' code=${PALAIA_SETUP_CODE:-none}"\n',
    )
    env = {
        **_launch_env(tmp_path, payload, systemd_run=False),
        "PALAIA_CHECK": "1",
        "PALAIA_INSTALL_PORT": "8430",
        "PALAIA_SETUP_CODE": "ABCD-EFGH-JKLM",
    }
    result = subprocess.run(
        ["sh", "-c", _launcher(tmp_path)], env=env, capture_output=True, text=True, timeout=60
    )
    assert result.returncode == 0, result.stderr
    assert result.stdout.strip() == "check=1 port=8430 code=none"
    assert not (tmp_path / "install.log").exists()
    assert sorted(p.name for p in (tmp_path / "run").iterdir()) == []


#: Commands the install may run in check mode: each only reads.
READ_ONLY_CALLS = re.compile(
    r"^(docker (ps|inspect|volume inspect) .*|ss .*|ps .*|tailscale (ip|status).*"
    r"|ufw status.*|ufw show added|python3 - look .*"
    # The `server:` line reads SSH's settings and how the cloud image set them.
    r"|sshd -T|cloud-init query combined_cloud_config\.ssh_pwauth"
    # The `server:` line (#823): whether a firewall service runs or starts.
    r"|systemctl (is-active|is-enabled) --quiet (firewalld|nftables|netfilter-persistent)"
    # ... and the rules in effect now that ufw, Docker and Tailscale did not set (#932).
    r"|nft list ruleset|ip6?tables-legacy-save "
    # The image choice (resolve_image): GETs on the registry's read API.
    r"|curl -f?sS --max-time 15 .*https://ghcr\.io/(token\?|v2/byte5ai/palaia/manifests/)\S*)$"
)


def test_the_real_install_text_in_check_mode_only_reads(tmp_path: Path) -> None:
    """The install text itself, run as root with PALAIA_CHECK=1 and every
    command that could change the server standing in: it reports and stops
    before Docker, Tailscale, systemd, the firewall or a file is touched."""
    text = SCRIPT.read_text(encoding="utf-8")
    install = re.search(r"<<'PALAIA_INSTALLER'\n(.*?)^PALAIA_INSTALLER$", text, re.S | re.M)
    assert install
    calls = tmp_path / "calls.log"
    _server(
        tmp_path,
        listeners=("0.0.0.0:22 sshd", "0.0.0.0:8420 agentd"),
        containers=("agents|running|example/agents:2|127.0.0.1:3000->3000/tcp",),
        ufw="Status: active\n\nTo Action From\n-- ------ ----\n22/tcp ALLOW Anywhere\n",
        tailscale_ip="100.64.0.7",
    )
    log = f'printf "%s\\n" "$(basename "$0") $*" >> "{calls}"\n'
    bindir = tmp_path / "bin"
    for name in ("docker", "ss", "ps", "tailscale", "ufw"):
        stub = bindir / name
        stub.write_text(
            stub.read_text(encoding="utf-8").replace("#!/bin/sh\n", "#!/bin/sh\n" + log, 1)
        )
    _stub(
        tmp_path,
        "python3",
        log
        + "cat >/dev/null\n"
        + "printf 'name=agents.tail1234.ts.net\\nmagicdns=1\\nfunnel_port=443\\n'\n",
    )
    _stub(tmp_path, "id", "echo 0\n")
    # The real `cloud-init query` (a Python start-up, a metadata lookup on a cloud
    # runner) and `sshd -T` would answer for the machine the test runs on, and
    # took ~2.5 s here and >30 s on a slow runner (#884).
    _stub(tmp_path, "cloud-init", log + "exit 1\n")
    _stub(tmp_path, "sshd", log + "exit 1\n")
    for name in (
        "systemctl",
        "curl",
        "apt-get",
        "nft",
        "iptables-legacy-save",
        "ip6tables-legacy-save",
        "sudo",
        "mkdir",
        "tee",
        "chmod",
        "chown",
        "install",
        "cp",
        "mv",
        "rm",
        "ln",
        "mktemp",
        "tar",
        "sysctl",
        "modprobe",
        "useradd",
    ):
        _stub(tmp_path, name, log)
    script = tmp_path / "installer.sh"
    script.write_text(install.group(1), encoding="utf-8")
    result = _run(
        f'sh "{script}"',
        {"PALAIA_CHECK": "1", "FAKE": str(tmp_path / "fake"), "HOME": str(tmp_path)},
        tmp_path,
    )
    assert result.returncode == 0, result.stdout + result.stderr
    assert result.stdout.splitlines()[-1] == "palaia check: options: PALAIA_INSTALL_PORT=8430"
    made = calls.read_text(encoding="utf-8").splitlines()
    assert any(line.startswith("python3 - look") for line in made)
    assert [line for line in made if not READ_ONLY_CALLS.match(line)] == []


# ---------------------------------------------------------------------------
# Which image (SPEC-501 amendment 2026-12-09, issue #783): the newest
# release by default, the newest test version while there is none; `beta`
# the newer of both. `curl` stands in for GHCR: $FAKE/tag-<tag> holds the
# version a published tag carries, a missing file is a tag that does not exist.
# ---------------------------------------------------------------------------

FAKE_CURL = r"""
url=""
for a in "$@"; do url="$a"; done
echo "curl $url" >> "$FAKE/curl.log"
[ ! -f "$FAKE/registry-down" ] || exit 7
case "$url" in
  *"/token?"*) echo '{"token":"anon"}' ;;
  */manifests/*)
    tag="${url##*/}"
    if [ -f "$FAKE/tag-$tag" ]; then
      printf '{\n  "annotations": {\n    "org.opencontainers.image.version": "%s"\n' \
        "$(cat "$FAKE/tag-$tag")"
      printf '  }\n}\nhttp=200'
    else
      printf '{"errors":[{"code":"MANIFEST_UNKNOWN"}]}\nhttp=404'
    fi ;;
esac
exit 0
"""


def _image_settings() -> str:
    """The install's own lines that set the channel and image."""
    text = SCRIPT.read_text(encoding="utf-8")
    match = re.search(r"^DEFAULT_CHANNEL=.*?^REGISTRY_API=.*?\n", text, re.S | re.M)
    assert match, "get-palaia.sh no longer sets DEFAULT_CHANNEL ... REGISTRY_API"
    return match.group(0)


def _resolve(
    tmp_path: Path, tags: dict[str, str], *, down: bool = False, **env: str
) -> tuple[str, str, str, list[str]]:
    fake = tmp_path / "fake"
    fake.mkdir(exist_ok=True)
    for tag, version in tags.items():
        (fake / f"tag-{tag}").write_text(version, encoding="utf-8")
    if down:
        (fake / "registry-down").touch()
    _stub(tmp_path, "curl", FAKE_CURL)
    body = (
        "set -eu\n"
        + _image_settings()
        + _function("tag_version")
        + _function("version_newer")
        + _function("resolve_image")
        + 'resolve_image\nprintf "%s|%s|%s\\n" "$IMAGE" "$IMAGE_NOTE" "$IMAGE_MISSING"\n'
    )
    result = _run(body, {"FAKE": str(fake), **env}, tmp_path)
    assert result.returncode == 0, result.stdout + result.stderr
    image, note, missing = result.stdout.rstrip("\n").split("|")
    log = fake / "curl.log"
    calls = log.read_text(encoding="utf-8").splitlines() if log.exists() else []
    return image, note, missing, calls


IMAGE_CASES = [
    # id, PALAIA_CHANNEL, published tags, image, words in the note, missing
    ("release", None, {"stable": "3.0.0", "beta": "3.1.0-rc1"}, "stable", "", ""),
    ("no-release-yet", None, {"beta": "3.0.0-rc14"}, "beta", "no release of palaia exists yet", ""),
    (
        "stable-asked-none-yet",
        "stable",
        {"beta": "3.0.0-rc14"},
        "stable",
        "PALAIA_CHANNEL=beta",
        "1",
    ),
    (
        "beta-release-newer",
        "beta",
        {"stable": "3.0.0", "beta": "3.0.0-rc14"},
        "stable",
        "the newest release (3.0.0) is newer than the newest test version (3.0.0-rc14)",
        "",
    ),
    ("beta-test-newer", "beta", {"stable": "3.0.0", "beta": "3.1.0-rc10"}, "beta", "", ""),
    ("beta-rc-order", "beta", {"stable": "3.0.0-rc9", "beta": "3.0.0-rc10"}, "beta", "", ""),
    ("beta-no-release", "beta", {"beta": "3.0.0-rc14"}, "beta", "", ""),
    ("beta-no-test-version", "beta", {"stable": "3.0.0"}, "stable", "is newer", ""),
    ("edge", "edge", {"stable": "3.0.0"}, "edge", "", ""),
]


@pytest.mark.parametrize(
    ("channel", "tags", "image", "note", "missing"),
    [case[1:] for case in IMAGE_CASES],
    ids=[case[0] for case in IMAGE_CASES],
)
def test_the_installer_picks_the_newest_image_of_the_channel(
    tmp_path: Path,
    channel: str | None,
    tags: dict[str, str],
    image: str,
    note: str,
    missing: str,
) -> None:
    env = {"PALAIA_CHANNEL": channel} if channel else {}
    got_image, got_note, got_missing, _ = _resolve(tmp_path, tags, **env)
    assert got_image == f"ghcr.io/byte5ai/palaia:{image}"
    assert (note in got_note) if note else got_note == ""
    assert got_missing == missing


def test_the_fallback_says_so_in_one_plain_line(tmp_path: Path) -> None:
    _, note, _, _ = _resolve(tmp_path, {"beta": "3.0.0-rc14"})
    assert note == (
        "no release of palaia exists yet, so this installs a test version (the newest beta)."
    )


def test_a_registry_it_cannot_reach_keeps_the_channel(tmp_path: Path) -> None:
    """The pull then names the problem; a guess would be worse."""
    image, note, missing, _ = _resolve(tmp_path, {}, down=True)
    assert (image, note, missing) == ("ghcr.io/byte5ai/palaia:stable", "", "")


def test_a_pinned_image_asks_no_registry(tmp_path: Path) -> None:
    image, note, _, calls = _resolve(
        tmp_path, {}, PALAIA_IMAGE="ghcr.io/byte5ai/palaia:3.0.0-rc13", PALAIA_CHANNEL="beta"
    )
    assert (image, note, calls) == ("ghcr.io/byte5ai/palaia:3.0.0-rc13", "", [])


def test_the_install_stops_before_any_change_when_no_release_exists_for_stable() -> None:
    text = SCRIPT.read_text(encoding="utf-8")
    image = text.index("# --- Image ---")
    block = text[image : text.index('log "pulling ${IMAGE} ..."', image)]
    assert "resolve_image </dev/null" in block
    assert '[ -z "$IMAGE_MISSING" ] || die "$IMAGE_NOTE"' in block
    assert '[ -z "$IMAGE_NOTE" ] || log "$IMAGE_NOTE"' in block


def test_the_check_says_which_image_and_that_an_update_helper_comes(tmp_path: Path) -> None:
    _server(tmp_path)
    _stub(tmp_path, "curl", FAKE_CURL)
    (tmp_path / "fake" / "tag-beta").write_text("3.0.0-rc14", encoding="utf-8")
    (tmp_path / "units").mkdir()
    _stub(tmp_path, "systemctl", "exit 0\n")
    result = _sh(tmp_path, "check_report\n", UPDATER_UNITS=str(tmp_path / "units"))
    assert result.returncode == 0, result.stderr
    lines = result.stdout.splitlines()
    assert (
        "palaia check: image: ghcr.io/byte5ai/palaia:beta — no release of palaia exists yet, "
        "so this installs a test version (the newest beta)."
    ) in lines
    assert any(
        line.startswith("palaia check: update button: the installer adds a small update helper")
        and "no open port" in line
        for line in lines
    )
    assert lines[-1] == "palaia check: options: none"


# ---------------------------------------------------------------------------
# The update button's host helper (issue #783), installed for real into a
# temporary tree: the program, its two units with the data volume's host/
# folder filled in, its configuration and host/updater.json.
# ---------------------------------------------------------------------------

UPDATER_SOURCE = SCRIPT.parent / "palaia-updater.py"
PI_SYSTEMD = SCRIPT.parent / "pi-image" / "systemd"


def _install_updater(
    tmp_path: Path, volume: str, *, systemd: bool = True, systemctl: str = "", **env: str
) -> subprocess.CompletedProcess[str]:
    """``systemctl``: what the stand-in does after logging the call."""
    fake = tmp_path / "fake"
    fake.mkdir(exist_ok=True)
    _stub(tmp_path, "docker", FAKE_DOCKER)
    _stub(tmp_path, "systemctl", f'echo "systemctl $*" >> "{fake}/systemctl.log"\n' + systemctl)
    units = tmp_path / "units"
    if systemd:
        units.mkdir(exist_ok=True)
    body = (
        "set -eu\n"
        + HELPERS
        + "".join(
            _function(name)
            for name in (
                "rerun_options",
                "install_updater",
                "updater_path_unit",
                "updater_service_unit",
                "updater_source",
            )
        )
        + "install_updater\n"
    )
    base = {
        "SUDO": "",
        "DOCKER": "docker",
        "VOLUME": volume,
        "CONTAINER_NAME": "palaia",
        "FAKE": str(fake),
        "UPDATER_BIN": str(tmp_path / "lib" / "palaia-updater"),
        "UPDATER_UNITS": str(units),
        "PALAIA_UPDATER_CONFIG": str(tmp_path / "etc" / "updater.conf"),
        "PALAIA_UPDATER_DATA_UID": str(os.getuid()),
        "HOME": str(tmp_path),
    }
    return _run(body, {**base, **env}, tmp_path)


def _config(tmp_path: Path) -> dict[str, object]:
    import json

    return dict(json.loads((tmp_path / "etc" / "updater.conf").read_text(encoding="utf-8")))


def test_the_updater_watches_the_named_volumes_host_folder(tmp_path: Path) -> None:
    mount = tmp_path / "docker" / "volumes" / "palaia_home" / "_data"
    mount.mkdir(parents=True)
    (tmp_path / "fake").mkdir()
    (tmp_path / "fake" / "volume-palaia_home").write_text(f"{mount}\n", encoding="utf-8")
    result = _install_updater(tmp_path, "palaia_home")
    assert result.returncode == 0, result.stdout + result.stderr
    assert "update button: on" in result.stdout
    program = tmp_path / "lib" / "palaia-updater"
    assert program.read_text(encoding="utf-8") == UPDATER_SOURCE.read_text(encoding="utf-8")
    assert stat.S_IMODE(program.stat().st_mode) == 0o755
    path_unit = (tmp_path / "units" / "palaia-updater.path").read_text(encoding="utf-8")
    assert f"PathExists={mount}/host/update-request.json\n" in path_unit
    assert "@HOST_DIR@" not in path_unit
    assert (tmp_path / "units" / "palaia-updater.service").read_text(encoding="utf-8") == (
        PI_SYSTEMD / "palaia-updater.service"
    ).read_text(encoding="utf-8")
    assert _config(tmp_path) == {
        "kind": "installer",
        "host_dir": f"{mount}/host",
        "container": "palaia",
        "install_options": {"PALAIA_CONTAINER_NAME": "palaia"},
    }
    assert (mount / "host" / "updater.json").read_text(encoding="utf-8").count('"installer"') == 1
    # The watcher runs before the button turns on (the helper's setup checks).
    assert (tmp_path / "fake" / "systemctl.log").read_text(encoding="utf-8").splitlines() == [
        "systemctl daemon-reload",
        "systemctl enable palaia-updater.path palaia-updater.service",
        "systemctl restart palaia-updater.path",
        "systemctl is-active --quiet palaia-updater.path",
        "systemctl is-active --quiet palaia-updater.path",
    ]


@pytest.mark.parametrize(
    "systemctl",
    [
        'case "$1" in restart|is-active) exit 3 ;; esac\n',  # it fails to start
        'case "$1" in is-active) exit 3 ;; esac\n',  # "started", a condition unmet
    ],
)
def test_a_watcher_that_does_not_start_leaves_no_button(tmp_path: Path, systemctl: str) -> None:
    """Requests from a button nobody acts on would wait forever: the button
    an earlier install turned on goes off too (#805)."""
    folder = tmp_path / "data"
    (folder / "host").mkdir(parents=True)
    marker = folder / "host" / "updater.json"
    marker.write_text('{"kind": "installer", "updater_version": 1}\n', encoding="utf-8")
    result = _install_updater(tmp_path, str(folder), systemctl=systemctl)
    assert result.returncode == 0, result.stdout + result.stderr
    assert (
        "palaia: WARNING: the update helper did not start ('systemctl status "
        "palaia-updater.path' says why), so the dashboard's update button stays off; palaia "
        "runs, and running this command again updates it.\n"
    ) in result.stdout
    assert "update button: on" not in result.stdout
    assert not marker.exists()
    # Everything else is in place for the run that starts it.
    assert _config(tmp_path)["host_dir"] == f"{folder}/host"


def test_a_data_folder_of_its_own_is_watched_where_it_is(tmp_path: Path) -> None:
    folder = tmp_path / "srv" / "palaia-data"
    folder.mkdir(parents=True)
    result = _install_updater(tmp_path, f"{folder}/", PALAIA_VOLUME=f"{folder}/")
    assert result.returncode == 0, result.stdout + result.stderr
    path_unit = (tmp_path / "units" / "palaia-updater.path").read_text(encoding="utf-8")
    assert f"PathExists={folder}/host/update-request.json\n" in path_unit
    assert (folder / "host" / "updater.json").is_file()
    options = _config(tmp_path)["install_options"]
    assert options == {"PALAIA_CONTAINER_NAME": "palaia", "PALAIA_VOLUME": f"{folder}/"}


def test_the_options_a_rerun_needs_are_kept_and_no_key(tmp_path: Path) -> None:
    folder = tmp_path / "data"
    folder.mkdir()
    result = _install_updater(
        tmp_path,
        str(folder),
        CONTAINER_NAME="hub",
        PALAIA_NO_TAILSCALE="1",
        PALAIA_CLOUD="0",
        PALAIA_TS_HOSTNAME="mcp",
        PALAIA_TS_LOGIN_SERVER="https://headscale.example",
        PALAIA_TSKEY="tskey-auth-secret",
        PALAIA_SETUP_CODE="ABCD-EFGH-IJKL",
        PALAIA_INSTALL_PORT="8430",
    )
    assert result.returncode == 0, result.stdout + result.stderr
    config = _config(tmp_path)
    assert config["container"] == "hub"
    # Cloud access is not among them: the install keeps it with the other
    # choices (install-choices), where a later "Keep it private" or
    # PALAIA_CLOUD replaces it; a copy here would undo that on every update.
    assert config["install_options"] == {
        "PALAIA_CONTAINER_NAME": "hub",
        "PALAIA_NO_TAILSCALE": "1",
        "PALAIA_TS_HOSTNAME": "mcp",
        "PALAIA_TS_LOGIN_SERVER": "https://headscale.example",
    }
    text = (tmp_path / "etc" / "updater.conf").read_text(encoding="utf-8")
    assert "tskey" not in text and "ABCD" not in text


def test_without_systemd_the_button_stays_off_and_nothing_is_written(tmp_path: Path) -> None:
    folder = tmp_path / "data"
    folder.mkdir()
    result = _install_updater(tmp_path, str(folder), systemd=False)
    assert result.returncode == 0, result.stderr
    assert "update button stays off" in result.stdout
    assert not (tmp_path / "lib").exists()
    assert not (folder / "host").exists()


def test_a_folder_name_a_unit_cannot_watch_keeps_the_button_off(tmp_path: Path) -> None:
    folder = tmp_path / "my data"
    folder.mkdir()
    result = _install_updater(tmp_path, str(folder))
    assert result.returncode == 0, result.stderr
    assert "update button stays off" in result.stdout
    assert not (tmp_path / "units" / "palaia-updater.path").exists()


def test_the_updater_is_installed_once_the_hub_has_started() -> None:
    """After start_hub: the volume exists then (Docker creates it with the
    hub's ownership on the first start) and before the readiness wait, so a
    hub that is slow to answer still gets its updater."""
    text = SCRIPT.read_text(encoding="utf-8")
    start = text.index("start_hub || die")
    assert text.index("install_updater </dev/null", start) < text.index("# --- Readiness", start)


# ---------------------------------------------------------------------------
# Securing a new server (issue #823, SPEC-605 amendment 2026-12-10). The
# check's `server:` line says whether a server is new; only a new one, after
# the person's yes, gets PALAIA_HARDEN=prepare and keyonly, and, only when
# the person chooses it, close and confirm, whose undo timer opens SSH to the
# internet again unless a login over Tailscale was seen. Every command that
# would change the server stands in here, in a PATH that holds nothing else
# of the machine running the tests (a GitHub runner has nginx and apache2,
# which would make no server new).
# ---------------------------------------------------------------------------

#: The real programs the functions use; nothing else of this machine is on
#: their PATH.
_SECURE_TOOLS = (
    "awk",
    "basename",
    "cat",
    "chmod",
    "cmp",
    "cp",
    "cut",
    "date",
    "dirname",
    "env",
    "grep",
    "head",
    "ls",
    "md5sum",
    "mkdir",
    "mktemp",
    "mv",
    "rm",
    "sed",
    "sh",
    "sort",
    "ssh-keygen",
    "tail",
    "tee",
    "touch",
    "tr",
    "uniq",
    "wc",
)

SECURE_FUNCTIONS = (
    "plain_user_name",
    "one_line",
    "docker_q",
    "palaia_data",
    "ufw_state",
    "harden_get",
    "harden_set",
    "harden_provider",
    "harden_user_name",
    "harden_key",
    "harden_add_key",
    "ssh_ports",
    "system_listener",
    "local_address",
    "other_listeners",
    "person_accounts",
    "hub_owner",
    "addons_owner",
    "server_reasons",
    "foreign_firewall_rules",
    "shipped_dropin",
    "same_file",
    "ufw_as_shipped",
    "server_line",
    "tailnet_address",
    "key_logins_since",
    "tailnet_login_since",
    "tailnet_login_after",
    "journal_mark",
    "sshd_pids",
    "harden_packages",
    "harden_basics",
    "harden_ufw_mode",
    "harden_ufw_rules",
    "harden_firewall",
    "harden_ufw_others",
    "harden_ufw_others_note",
    "harden_ufw_exact",
    "harden_prepare",
    "harden_reload_ssh",
    "harden_dropin_text",
    "sshd_settings",
    "ssh_match_reopens",
    "harden_ssh_keyonly",
    "harden_still_keyonly",
    "harden_still_closed",
    "harden_keyonly",
    "harden_keyonly_back",
    "harden_save",
    "harden_restore",
    "harden_arm",
    "harden_disarm",
    "harden_undo_time",
    "harden_close",
    "harden_back",
    "harden_keep",
    "harden_confirm",
    "harden_undo",
    "harden_step",
    # The setup page's temporary firewall rule (#828).
    "ufw_allows_everyone",
    "setup_rules",
    "setup_page_open",
    "open_setup_rule",
    "drop_setup_rules",
    "fresh_unstage",
    "fresh_restart",
    "cleanup",
    # The check's firewall line (#858).
    "check_firewall",
)

#: The comment that marks the setup page's firewall rule as palaia's.
_NOTE = re.search(r'^SETUP_RULE_NOTE="(.*)"$', SCRIPT.read_text(encoding="utf-8"), re.M)
assert _NOTE, "get-palaia.sh no longer sets SETUP_RULE_NOTE"
SETUP_RULE_NOTE = _NOTE.group(1)

#: Stand-ins, each logging "<name> <args>" to $FAKE/calls.log first. State
#: lives in $FAKE: ufw (status, its incoming default; its rules in
#: user.rules), packages, accounts (passwd), set passwords, the tailnet
#: interface, sshd's log (journal: "<epoch> <pid> <line>", its cursor the
#: line count), active units, running processes, cloud-init's ssh_pwauth,
#: dpkg's checksums of ufw's settings files.
#: Faults on demand: $FAKE/ufw-fails-<command> (enable, disable, reload,
#: delete, show) makes that ufw command fail, $FAKE/ufw-fails-matching one
#: whose arguments hold the text in it (once), $FAKE/ufw-delete-ignored makes
#: a delete leave the rule, $FAKE/reload-fails a failed SSH reload, and
#: $FAKE/on-reload holds journal lines that appear while ufw reloads. A fault
#: file ending in -once fails one call only and is gone afterwards.
_SECURE_STUBS = {
    "ufw": r"""
call="$*"
# Its rules live in user.rules, as ufw keeps them ("### tuple ### <rule>",
# the rule as `ufw show added` lists it after "ufw allow").
rules="$UFW_DIR/user.rules"
state="$(cat "$FAKE/ufw-state" 2>/dev/null || echo inactive)"
word="$1"
[ "$1" != --force ] || word="$2"
[ ! -f "$FAKE/ufw-fails-$word" ] || exit 1
once="$FAKE/ufw-fails-$word-once"
if [ -f "$once" ]; then rm -f "$once"; exit 1; fi
if [ -f "$FAKE/ufw-fails-matching" ]; then
  case "$call" in
    *"$(cat "$FAKE/ufw-fails-matching")"*) rm -f "$FAKE/ufw-fails-matching"; exit 1 ;;
  esac
fi
case "$1" in
  status)
    echo "Status: $state"
    if [ "$state" = active ]; then
      if [ "${2:-}" = verbose ]; then
        incoming="$(cat "$FAKE/ufw-incoming" 2>/dev/null || echo deny)"
        echo "Logging: on (low)"
        echo "Default: $incoming (incoming), allow (outgoing), disabled (routed)"
        echo "New profiles: skip"
      fi
      printf '\n%-27s%-12s%s\n' To Action From
      printf '%-27s%-12s%s\n' -- ------ ----
      # A port rule as ufw prints it ("8420/tcp  ALLOW  Anywhere  # note");
      # the others as they are kept.
      sed -n 's/^### tuple ### //p' "$rules" | while IFS= read -r rule; do
        case "$rule" in
          [0-9]*)
            note="$(printf '%s\n' "$rule" | sed -n "s/.* comment '\\(.*\\)'\$/  # \\1/p")"
            printf '%-27s%-12s%s%s\n' "${rule%% *}" ALLOW Anywhere "$note" ;;
          *) echo "$rule" ;;
        esac
      done
    fi
    exit 0 ;;
  show)
    echo "Added user rules (see 'ufw status' for running firewall):"
    if grep -q '^### tuple ### ' "$rules"; then
      sed -n 's/^### tuple ### /ufw allow /p' "$rules"
    else
      echo "(None)"
    fi
    exit 0 ;;
  default)
    [ "$3" != incoming ] || echo "$2" > "$FAKE/ufw-incoming" ;;
  --force)
    case "$2" in
      enable) echo active > "$FAKE/ufw-state" ;;
      disable) echo inactive > "$FAKE/ufw-state" ;;
      reset) sed '/^### tuple ### /d' "$rules" > "$rules.new"; mv "$rules.new" "$rules" ;;
    esac ;;
  reload)
    [ ! -f "$FAKE/on-reload" ] || cat "$FAKE/on-reload" >> "$FAKE/journal" ;;
  allow)
    shift
    rule="" quote=0
    for arg; do
      [ "$quote" = 0 ] || arg="'$arg'"
      quote=0
      [ "$arg" != comment ] || quote=1
      rule="${rule:+$rule }$arg"
    done
    grep -qxF "### tuple ### $rule" "$rules" || echo "### tuple ### $rule" >> "$rules" ;;
  delete)
    shift 2
    if [ ! -f "$FAKE/ufw-delete-ignored" ]; then
      grep -v -e "^### tuple ### $1 " -e "^### tuple ### $1\$" "$rules" > "$rules.new"
      mv "$rules.new" "$rules"
    fi ;;
esac
exit 0
""",
    "dpkg": '[ -f "$FAKE/pkg-$2" ]\n',
    "dpkg-query": '[ -f "$FAKE/pkg-ufw" ] && cat "$FAKE/conffiles"\n',
    "cloud-init": r"""
if [ "$1 $2" = "query combined_cloud_config.ssh_pwauth" ] && [ -f "$FAKE/ssh_pwauth" ]; then
  cat "$FAKE/ssh_pwauth"
  exit 0
fi
exit 1
""",
    "apt-get": r"""
if [ "$1" = install ]; then for p in "$@"; do touch "$FAKE/pkg-$p"; done; fi
exit 0
""",
    "useradd": r"""
for name; do :; done
home="$HOMES/$name"
mkdir -p "$home"
echo "$name:x:1001:1001::$home:/bin/bash" >> "$FAKE/passwd"
""",
    "getent": r"""
case "$1" in
  passwd)
    if [ -n "${2:-}" ]; then grep "^$2:" "$FAKE/passwd"; else cat "$FAKE/passwd"; fi ;;
  group) [ "$2" = sudo ] && echo "sudo:x:27:" ;;
esac
""",
    "id": r"""
case "$1" in
  -gn) grep -q "^$2:" "$FAKE/passwd" && echo "$2" ;;
  -u) echo 0 ;;
esac
""",
    "install": r"""
args=""
while [ "$#" -gt 0 ]; do
  case "$1" in -o|-g) shift 2 ;; *) args="$args '$1'"; shift ;; esac
done
eval "exec \"$REAL_INSTALL\" $args"
""",
    "passwd": r"""
[ "$1" = -S ] || exit 1
status=L
[ -f "$FAKE/pw-$2" ] && status=P
echo "$2 $status 12/10/2026 0 99999 7 -1"
""",
    "chpasswd": "exit 0\n",
    "usermod": "exit 0\n",
    "ip": r"""
case "$1 $2" in
  "link show") [ -f "$FAKE/tailscale0" ] ;;
  "route get")
    case "$3" in
      100.*) echo "$3 dev tailscale0 table 52 src 100.64.0.7 uid 0" ;;
      *) echo "$3 via 203.0.113.1 dev eth0 src 203.0.113.5 uid 0" ;;
    esac ;;
esac
""",
    "tailscale": r"""
[ "$1" = ip ] && [ -f "$FAKE/tailscale0" ] && echo 100.64.0.7
""",
    "journalctl": r"""
since=0 after="" show=0 count="" format=cat
while [ "$#" -gt 0 ]; do
  case "$1" in
    --since) since="${2#@}"; shift ;;
    --after-cursor) after="${2##*i=}"; shift ;;
    --show-cursor) show=1 ;;
    -n) count="$2"; shift ;;
    -o) format="$2"; shift ;;
  esac
  shift
done
lines=0
[ ! -f "$FAKE/journal" ] || lines="$(wc -l < "$FAKE/journal")"
if [ "$count" = 0 ]; then
  [ "$show" = 0 ] || echo "-- cursor: s=fake;i=${lines}"
  exit 0
fi
[ -f "$FAKE/journal" ] || exit 0
i=0
while read -r when pid line; do
  i=$((i + 1))
  [ -z "$after" ] || [ "$i" -gt "$after" ] || continue
  [ "$when" -ge "$since" ] || continue
  if [ "$format" = short ]; then
    echo "Dec 10 03:00:00 server sshd[$pid]: $line"
  else
    echo "$line"
  fi
done < "$FAKE/journal"
exit 0
""",
    "systemctl": r"""
case "$1" in
  is-active) [ -f "$FAKE/active-$3" ] || [ -f "$FAKE/running-$3" ] ;;
  is-enabled) [ -f "$FAKE/active-$3" ] ;;
  reload)
    once="$FAKE/reload-fails-once"
    if [ -f "$once" ]; then rm -f "$once"; exit 1; fi
    [ ! -f "$FAKE/reload-fails" ] ;;
  *) [ ! -f "$FAKE/systemd-broken" ] ;;
esac
""",
    # sshd -T: each setting once, the first value sshd reads winning: the
    # drop-in's (unless $FAKE/sshd-ignores says sshd_config does not include
    # it), then the defaults. With -C, a Match block in $FAKE/sshd-match
    # ("<address prefix> <setting> <value>" lines) wins for the addresses it
    # names; every -C spec asked is kept in $FAKE/sshd-specs.
    "sshd": r"""
[ "$1" = -T ] || exit 0
spec=""
[ "${2:-}" != -C ] || spec="$3"
[ -z "$spec" ] || echo "$spec" >> "$FAKE/sshd-specs"
{
  if [ -n "$spec" ] && [ -f "$FAKE/sshd-match" ]; then
    addr="$(echo "$spec" | tr ',' '\n' | sed -n 's/^addr=//p')"
    while read -r prefix key value; do
      case "$addr" in "$prefix"*) echo "$key $value" ;; esac
    done < "$FAKE/sshd-match"
  fi
  echo "port 22"
  if [ -f "$HARDEN_DROPIN" ] && [ ! -f "$FAKE/sshd-ignores" ]; then
    sed 's/prohibit-password/without-password/' "$HARDEN_DROPIN" | grep -v '^#' \
      | awk '{ print tolower($1), $2 }'
  fi
  echo "passwordauthentication yes"
  echo "kbdinteractiveauthentication no"
  echo "permitrootlogin without-password"
} | awk '!seen[$1]++'
""",
    "ss": 'cat "$FAKE/ss-$(echo "$1" | tr -dc tu)" 2>/dev/null\nexit 0\n',
    # ps -eo: the processes in $FAKE/ps ("<pid> <name>" lines).
    "ps": '[ "$1" != -eo ] || cat "$FAKE/ps" 2>/dev/null\nexit 0\n',
}

_LOG_CALL = 'printf "%s %s\\n" "${0##*/}" "$*" >> "$FAKE/calls.log"\n'

#: What the ufw package puts in /usr/share/ufw (rule files under iptables/)
#: and copies to /etc/ufw, and its two settings files dpkg tracks.
_UFW_TEMPLATES = {
    "iptables/before.rules": "*filter\n-A ufw-before-input -i lo -j ACCEPT\nCOMMIT\n",
    "iptables/before6.rules": "*filter\n-A ufw6-before-input -i lo -j ACCEPT\nCOMMIT\n",
    "iptables/after.rules": (
        "*filter\n-A ufw-after-input -p udp --dport 137 -j ufw-skip-to-policy-input\nCOMMIT\n"
    ),
    "iptables/after6.rules": "*filter\nCOMMIT\n",
    "iptables/user.rules": "*filter\n### RULES ###\n### END RULES ###\nCOMMIT\n",
    "iptables/user6.rules": "*filter\n### RULES ###\n### END RULES ###\nCOMMIT\n",
    "before.init": "#!/bin/sh\nset -e\n",
    "after.init": "#!/bin/sh\nset -e\n",
    "ufw.conf": "ENABLED=no\nLOGLEVEL=low\n",
}
_UFW_DEFAULTS = 'IPV6=yes\nDEFAULT_INPUT_POLICY="DROP"\n'
_UFW_SYSCTL = "net/ipv4/conf/default/rp_filter=1\n"


def _login_line(account: str, address: str, at: int, pid: int) -> str:
    """A key login as sshd's log in the stand-in journal holds it."""
    return (
        f"{at} {pid} Accepted publickey for {account} from {address} port 50022 ssh2: "
        "ED25519 SHA256:abc\n"
    )


@dataclass
class Server:
    """A stand-in server for the securing steps, in ``root``."""

    root: Path

    @property
    def fake(self) -> Path:
        return self.root / "fake"

    def path(self, name: str) -> Path:
        return self.root / name

    def calls(self) -> list[str]:
        log = self.fake / "calls.log"
        return log.read_text(encoding="utf-8").splitlines() if log.exists() else []

    def state(self) -> dict[str, str]:
        state = self.path("etc/palaia/hardening")
        if not state.exists():
            return {}
        return dict(line.split("=", 1) for line in state.read_text(encoding="utf-8").splitlines())

    def keys(self, account: str) -> list[str]:
        keys = self.path(f"home/{account}/.ssh/authorized_keys")
        return keys.read_text(encoding="utf-8").splitlines() if keys.exists() else []

    def ufw_rules(self) -> list[str]:
        rules = self.path("etc/ufw/user.rules")
        if not rules.exists():
            return []
        lines = rules.read_text(encoding="utf-8").splitlines()
        return [
            line.removeprefix("### tuple ### ")
            for line in lines
            if line.startswith("### tuple ### ")
        ]

    def login(self, account: str, address: str, at: int, pid: int = 0) -> None:
        """sshd's log gets a key login of ``account`` from ``address``, by the
        SSH process ``pid`` (by default one of its own)."""
        journal = self.fake / "journal"
        if not pid:
            pid = 5000 + (len(journal.read_text("utf-8").splitlines()) if journal.exists() else 0)
        with journal.open("a", encoding="utf-8") as log:
            log.write(_login_line(account, address, at, pid))

    def run(self, body: str, **env: str) -> subprocess.CompletedProcess[str]:
        functions = "".join(_function(name) for name in SECURE_FUNCTIONS)
        base = {
            "PATH": f"{self.root / 'bin'}:{self.root / 'tools'}",
            "SUDO": "",
            "FAKE": str(self.fake),
            "HOMES": str(self.path("home")),
            "REAL_INSTALL": shutil.which("install") or "install",
            "CONTAINER_NAME": "palaia",
            "ADDONS_CONTAINER": "palaia-addons",
            "CONTROL_VOLUME": "palaia_addons_control",
            "VOLUME": "palaia_home",
            "PALAIA_INSTALLED_BY": "ubuntu",
            "HARDEN_STATE": str(self.path("etc/palaia/hardening")),
            "HARDEN_SAVED": str(self.path("var/lib/palaia/hardening")),
            "HARDEN_DROPIN": str(self.path("etc/ssh/sshd_config.d/00-palaia-hardening.conf")),
            "HARDEN_UNITS": str(self.path("etc/systemd/system")),
            "HARDEN_UNDO_SECONDS": "600",
            "HARDEN_SCRIPT": "/opt/palaia/harden.sh",
            "HARDEN_F2B": str(self.path("etc/fail2ban/jail.d/palaia-sshd.local")),
            "HARDEN_UPGRADES": str(self.path("etc/apt/apt.conf.d/20auto-upgrades")),
            "SSHD_CONFIG": str(self.path("etc/ssh/sshd_config")),
            "SSHD_DROPINS": str(self.path("etc/ssh/sshd_config.d")),
            "SSHD_SHIPPED": str(self.path("usr/share/openssh/sshd_config")),
            "LOGIN_DEFS": str(self.path("etc/login.defs")),
            "UFW_DIR": str(self.path("etc/ufw")),
            "UFW_SHIPPED": str(self.path("usr/share/ufw")),
            "UFW_DEFAULTS": str(self.path("etc/default/ufw")),
            "NFT_MODULE": str(self.path("sys/module/nf_tables")),
            "IPT_PROC": str(self.path("proc/net")),
            "TAILSCALE_UDP_PORT": "41641",
            "SETUP_RULE_NOTE": SETUP_RULE_NOTE,
            "PORT": "8420",
            "UFW_OPENED": "0",
            "KEYFILE": "",
        }
        script = self.root / "run.sh"
        script.write_text("set -eu\n" + HELPERS + functions + body, encoding="utf-8")
        return subprocess.run(
            [shutil.which("sh") or "sh", str(script)],
            env={**base, **env},
            capture_output=True,
            text=True,
            timeout=60,
            check=False,
        )


def _install_ufw_files(server: Server) -> None:
    """What installing the ufw package leaves: its files copied to /etc/ufw
    and its settings files, as shipped."""
    for name, text in _UFW_TEMPLATES.items():
        target = server.path("etc/ufw") / Path(name).name
        if not target.exists():
            target.write_text(text, encoding="utf-8")
    server.path("etc/default").mkdir(parents=True, exist_ok=True)
    if not server.path("etc/default/ufw").exists():
        server.path("etc/default/ufw").write_text(_UFW_DEFAULTS, encoding="utf-8")
    if not server.path("etc/ufw/sysctl.conf").exists():
        server.path("etc/ufw/sysctl.conf").write_text(_UFW_SYSCTL, encoding="utf-8")


def _new_server(tmp_path: Path, *, provider: str = "ubuntu", ufw: str = "inactive") -> Server:
    """A server as the provider made it: SSH as the system ships it plus the
    drop-in cloud-init writes for ``ssh_pwauth: true``, the provider's
    account with a key of its own, ufw installed as its package ships it
    (``ufw``: inactive, active or none), and no unattended-upgrades or
    fail2ban yet."""
    server = Server(tmp_path)
    server.fake.mkdir()
    bindir, tools = tmp_path / "bin", tmp_path / "tools"
    bindir.mkdir()
    tools.mkdir()
    for tool in _SECURE_TOOLS:
        real = shutil.which(tool)
        assert real, tool
        (tools / tool).symlink_to(real)
    for name, script in _SECURE_STUBS.items():
        if name == "ufw" and ufw == "none":
            continue
        _stub(tmp_path, name, _LOG_CALL + script.lstrip("\n"))
    for folder in (
        "etc/ssh/sshd_config.d",
        "etc/ufw/applications.d",
        "etc/apt/apt.conf.d",
        "usr/share/openssh",
        "usr/share/ufw/iptables",
        "etc/systemd/system",
    ):
        server.path(folder).mkdir(parents=True, exist_ok=True)
    # openssh-server's profile for ufw is there with or without ufw.
    server.path("etc/ufw/applications.d/openssh-server").write_text(
        "[OpenSSH]\nports=22/tcp\n", encoding="utf-8"
    )
    for name, text in _UFW_TEMPLATES.items():
        server.path(f"usr/share/ufw/{name}").write_text(text, encoding="utf-8")
    conffiles = "".join(
        f" {server.path(path)} {hashlib.md5(text.encode(), usedforsecurity=False).hexdigest()}\n"
        for path, text in (("etc/default/ufw", _UFW_DEFAULTS), ("etc/ufw/sysctl.conf", _UFW_SYSCTL))
    )
    (server.fake / "conffiles").write_text(conffiles, encoding="utf-8")
    if ufw != "none":
        (server.fake / "ufw-state").write_text(f"{ufw}\n", encoding="utf-8")
        (server.fake / "pkg-ufw").touch()
        _install_ufw_files(server)
    else:
        # Installing ufw puts the stand-in on the PATH and the package's files
        # in place, as its postinst does.
        ufw_stub = "#!/bin/sh\n" + _LOG_CALL + _SECURE_STUBS["ufw"].lstrip("\n")
        (server.fake / "ufw.stub").write_text(ufw_stub, encoding="utf-8")
        _stub(
            tmp_path,
            "apt-get",
            _LOG_CALL
            + _SECURE_STUBS["apt-get"]
            .lstrip("\n")
            .replace(
                "exit 0",
                'case " $* " in *" ufw "*) cp "$FAKE/ufw.stub" "$FAKE/../bin/ufw"; '
                'chmod +x "$FAKE/../bin/ufw"; cp -R "$FAKE/ufw-package/." "$FAKE/.." ;; esac\n'
                "exit 0",
            ),
        )
        package = server.fake / "ufw-package"
        for name, text in _UFW_TEMPLATES.items():
            target = package / "etc/ufw" / Path(name).name
            target.parent.mkdir(parents=True, exist_ok=True)
            target.write_text(text, encoding="utf-8")
        (package / "etc/default").mkdir(parents=True)
        (package / "etc/default/ufw").write_text(_UFW_DEFAULTS, encoding="utf-8")
        (package / "etc/ufw/sysctl.conf").write_text(_UFW_SYSCTL, encoding="utf-8")
    shipped = (
        f"Include {server.path('etc/ssh/sshd_config.d')}/*.conf\nKbdInteractiveAuthentication no\n"
    )
    server.path("etc/ssh/sshd_config").write_text(shipped, encoding="utf-8")
    server.path("usr/share/openssh/sshd_config").write_text(shipped, encoding="utf-8")
    server.path("etc/ssh/sshd_config.d/50-cloud-init.conf").write_text(
        "PasswordAuthentication yes\n", encoding="utf-8"
    )
    (server.fake / "ssh_pwauth").write_text("true\n", encoding="utf-8")
    server.path("etc/login.defs").write_text("UID_MIN 1000\nUID_MAX 60000\n", encoding="utf-8")
    home = server.path(f"home/{provider}")
    (home / ".ssh").mkdir(parents=True)
    (home / ".ssh" / "authorized_keys").write_text(
        "ssh-ed25519 AAAAProvidersOwnKey provider@console\n", encoding="utf-8"
    )
    passwd = "root:x:0:0:root:/root:/bin/bash\n"
    if provider == "root":
        passwd = f"root:x:0:0:root:{home}:/bin/bash\n"
    else:
        passwd += f"{provider}:x:1000:1000::{home}:/bin/bash\n"
    (server.fake / "passwd").write_text(passwd, encoding="utf-8")
    # The provider's account has its password; nobody else has one yet.
    (server.fake / f"pw-{provider}").touch()
    return server


@pytest.fixture(scope="module")
def person_key(tmp_path_factory: pytest.TempPathFactory) -> str:
    """A real public key line from "the person's computer", with a comment."""
    folder = tmp_path_factory.mktemp("person")
    subprocess.run(
        [
            "ssh-keygen",
            "-q",
            "-t",
            "ed25519",
            "-N",
            "",
            "-C",
            "anna@laptop",
            "-f",
            str(folder / "k"),
        ],
        check=True,
        timeout=30,
        stdin=subprocess.DEVNULL,
    )
    return (folder / "k.pub").read_text(encoding="utf-8").strip()


def _prepare(server: Server, key: str, account: str = "anna") -> subprocess.CompletedProcess[str]:
    return server.run("harden_step prepare\n", PALAIA_HARDEN_USER=account, PALAIA_HARDEN_KEY=key)


def _changes(server: Server) -> list[str]:
    """Calls that change something (everything but status and look-ups)."""
    looks = (
        "ufw status",
        "ufw show",
        "getent ",
        "id ",
        "dpkg ",
        "dpkg-query ",
        "cloud-init query",
        "passwd -S",
        "ip ",
        "tailscale ip",
        "journalctl ",
        "systemctl is-",
        "sshd -T",
        "ss ",
        "ps ",
    )
    return [call for call in server.calls() if not call.startswith(looks)]


def _ufw_calls(server: Server) -> list[str]:
    return [
        c
        for c in server.calls()
        if c.startswith("ufw ") and not c.startswith(("ufw status", "ufw show"))
    ]


def _exact(server: Server, mode: str) -> bool:
    return server.run(f"harden_ufw_exact {mode}\n").returncode == 0


# --- prepare ----------------------------------------------------------------


def test_prepare_makes_the_persons_account_and_switches_the_basics_on(
    tmp_path: Path, person_key: str
) -> None:
    """#823 items 1, 2, 5, 6: the person's own account in the sudo group,
    their key on it and on the provider's account (whose own key and
    password stay), automatic security updates, fail2ban for SSH, and ufw on
    letting in only Tailscale, its port, and SSH; password login stays until
    keyonly."""
    server = _new_server(tmp_path)

    result = _prepare(server, person_key)

    assert result.returncode == 0, result.stdout + result.stderr
    calls = server.calls()
    assert "useradd --create-home --shell /bin/bash --groups sudo anna" in calls
    body = " ".join(person_key.split()[:2])
    assert server.keys("anna") == [body]
    assert server.keys("ubuntu") == ["ssh-ed25519 AAAAProvidersOwnKey provider@console", body]
    # The provider's account keeps its password and its keys.
    assert not [c for c in calls if c.startswith(("passwd ", "chpasswd", "usermod"))], calls
    state = server.state()
    assert state["provider"] == "ubuntu"
    assert state["user"] == "anna"
    assert state["stage"] == "prepared"
    assert state["firewall"] == "palaia"
    assert int(state["prepared_at"]) > 0
    assert any(
        c.startswith("apt-get install -y -q")
        and "unattended-upgrades" in c
        and "fail2ban" in c
        and "python3-systemd" in c
        for c in calls
    ), calls
    assert server.path("etc/apt/apt.conf.d/20auto-upgrades").read_text(encoding="utf-8") == (
        'APT::Periodic::Update-Package-Lists "1";\nAPT::Periodic::Unattended-Upgrade "1";\n'
    )
    jail = server.path("etc/fail2ban/jail.d/palaia-sshd.local").read_text(encoding="utf-8")
    assert "[sshd]\nenabled = true\nbackend = systemd\n" in jail
    assert "systemctl restart fail2ban" in calls
    assert _ufw_calls(server) == [
        "ufw default deny incoming",
        "ufw default allow outgoing",
        "ufw allow in on tailscale0 comment palaia: your Tailscale network",
        "ufw allow 41641/udp comment palaia: Tailscale direct connections",
        "ufw allow 22/tcp comment palaia: SSH",
        "ufw --force enable",
    ]
    assert _exact(server, "internet")
    assert not server.path("etc/ssh/sshd_config.d/00-palaia-hardening.conf").exists()
    assert "anna" not in result.stderr


@pytest.mark.parametrize("ending", ["", "\n"], ids=["no-final-line-break", "final-line-break"])
def test_prepare_adds_the_key_on_a_line_of_its_own_and_keeps_every_key_whole(
    tmp_path: Path, person_key: str, ending: str
) -> None:
    """#827: an authorized_keys whose last line lacks its line break is valid
    for sshd. The person's key then starts a line of its own, both keys stay
    whole and sshd's parser (ssh-keygen reads authorized_keys the same way)
    finds both; nothing else in the file changes."""
    server = _new_server(tmp_path)
    folder = tmp_path / "provider-key"
    folder.mkdir()
    subprocess.run(
        [
            "ssh-keygen",
            *("-q", "-t", "ed25519", "-N", "", "-C", "provider@console"),
            *("-f", str(folder / "k")),
        ],
        check=True,
        timeout=30,
        stdin=subprocess.DEVNULL,
    )
    provider_key = (folder / "k.pub").read_text(encoding="utf-8").strip()
    keys = server.path("home/ubuntu/.ssh/authorized_keys")
    keys.write_text(provider_key + ending, encoding="utf-8")

    result = _prepare(server, person_key)

    assert result.returncode == 0, result.stdout + result.stderr
    body = " ".join(person_key.split()[:2])
    assert keys.read_text(encoding="utf-8") == f"{provider_key}\n{body}\n"
    found = subprocess.run(
        ["ssh-keygen", "-l", "-f", str(keys)],
        capture_output=True,
        text=True,
        timeout=30,
        check=True,
        stdin=subprocess.DEVNULL,
    ).stdout.splitlines()
    assert len(found) == 2, found
    assert found[0].endswith(" provider@console (ED25519)"), found
    assert found[1].endswith(" (ED25519)"), found


def test_prepare_again_changes_nothing_it_did_before(tmp_path: Path, person_key: str) -> None:
    server = _new_server(tmp_path)
    assert _prepare(server, person_key).returncode == 0
    state = server.path("etc/palaia/hardening")
    first = state.read_bytes()
    keys = server.keys("ubuntu")
    rules = server.ufw_rules()
    (server.fake / "calls.log").unlink()

    again = _prepare(server, person_key)

    assert again.returncode == 0, again.stdout + again.stderr
    assert state.read_bytes() == first
    assert server.keys("ubuntu") == keys and len(server.keys("anna")) == 1
    assert server.ufw_rules() == rules
    assert not [
        c for c in server.calls() if c.startswith(("useradd", "apt-get", "ufw --force reset"))
    ]
    assert "account anna: there already (made by palaia)." in again.stdout


def test_prepare_without_a_key_secures_the_rest_and_keeps_password_login(tmp_path: Path) -> None:
    """#823, without a key (the setup file without one, or lines pasted into
    a console): updates, fail2ban and a firewall that lets in only SSH and
    Tailscale; no account, password login stays, and the check says so. No
    later step closes anything there."""
    server = _new_server(tmp_path, ufw="none")

    result = server.run("harden_step prepare\n")

    assert result.returncode == 0, result.stdout + result.stderr
    calls = server.calls()
    assert not [c for c in calls if c.startswith("useradd")]
    assert any(c.startswith("apt-get install") and " ufw" in c for c in calls), calls
    assert "ufw allow 22/tcp comment palaia: SSH" in calls
    assert _exact(server, "internet")
    state = server.state()
    assert state["stage"] == "prepared"
    assert "user" not in state and "provider" not in state
    assert not server.path("etc/ssh/sshd_config.d/00-palaia-hardening.conf").exists()
    assert "SSH keeps password login for now" in result.stdout
    verdict = _verdict(server)
    assert "SSH still takes passwords (no key yet), so anyone can keep guessing" in verdict, verdict
    assert "from a computer with a terminal" in verdict

    keyonly = server.run("harden_step keyonly\n")
    close = server.run("harden_step close\n")

    assert keyonly.returncode == 1 and "there is no own account yet" in keyonly.stderr
    assert close.returncode == 1 and "PALAIA_HARDEN=keyonly comes first" in close.stderr
    assert not server.path("etc/ssh/sshd_config.d/00-palaia-hardening.conf").exists()


def test_a_key_later_finishes_a_server_secured_without_one(tmp_path: Path, person_key: str) -> None:
    """From a computer with a terminal, later: prepare with account and key
    goes on from the securing without a key, through the provider's login."""
    server = _new_server(tmp_path)
    assert server.run("harden_step prepare\n").returncode == 0

    result = _prepare(server, person_key)

    assert result.returncode == 0, result.stdout + result.stderr
    assert server.state()["user"] == "anna" and server.state()["provider"] == "ubuntu"
    assert " ".join(person_key.split()[:2]) in server.keys("ubuntu")
    assert "next PALAIA_HARDEN=keyonly" in _verdict(server)


@pytest.mark.parametrize(
    ("account", "key", "why"),
    [
        ("root", None, "'root' cannot be an account name"),
        ("Anna", None, "'Anna' cannot be an account name"),
        ("ubuntu", None, "'ubuntu' is the provider's account"),
        ("bob", None, "an account 'bob' exists already and palaia did not make it"),
        ("anna", "-----BEGIN OPENSSH PRIVATE KEY-----", "that is a private key"),
        ("anna", "ssh-ed25519 not-base64!", "PALAIA_HARDEN_KEY is not a public key"),
        ("", None, "PALAIA_HARDEN_USER and PALAIA_HARDEN_KEY go together"),
        ("anna", "", "PALAIA_HARDEN_USER and PALAIA_HARDEN_KEY go together"),
    ],
)
def test_prepare_refuses_and_changes_nothing(
    tmp_path: Path, person_key: str, account: str, key: str | None, why: str
) -> None:
    server = _new_server(tmp_path)
    with (server.fake / "passwd").open("a", encoding="utf-8") as passwd:
        passwd.write(f"bob:x:1001:1001::{server.path('home/bob')}:/bin/bash\n")

    result = _prepare(server, person_key if key is None else key, account)

    assert result.returncode == 1
    assert why in result.stderr
    assert "Nothing was changed." in result.stderr
    assert server.state() == {}
    assert _changes(server) == []


def test_an_ufw_someone_else_switched_on_keeps_its_rules(tmp_path: Path, person_key: str) -> None:
    server = _new_server(tmp_path, ufw="active")

    result = _prepare(server, person_key)

    assert result.returncode == 0, result.stdout + result.stderr
    assert _ufw_calls(server) == []
    assert "firewall" not in server.state()
    assert "set up by someone else; its rules stay as they are" in result.stdout
    assert "firewall: on;" not in result.stdout


@pytest.mark.parametrize("where", ["before-rules", "user-rules", "defaults", "logging"])
def test_prepare_never_touches_an_ufw_set_up_while_off(
    tmp_path: Path, person_key: str, where: str
) -> None:
    """Review of #823, finding 6: an ufw that is off but not as its package
    ships it (a rule in before.rules, a saved rule, its defaults or its
    logging changed) is someone's firewall; prepare stops before any change
    and never resets it."""
    server = _new_server(tmp_path)
    if where == "before-rules":
        changed = server.path("etc/ufw/before.rules")
        changed.write_text(
            changed.read_text("utf-8").replace(
                "COMMIT", "-A ufw-before-input -p tcp --dport 9100 -j ACCEPT\nCOMMIT"
            ),
            encoding="utf-8",
        )
    elif where == "user-rules":
        changed = server.path("etc/ufw/user.rules")
        changed.write_text(
            "### tuple ### allow tcp 9100 0.0.0.0/0 any 10.0.0.0/8 in\n", encoding="utf-8"
        )
    elif where == "defaults":
        changed = server.path("etc/default/ufw")
        changed.write_text(_UFW_DEFAULTS.replace("DROP", "ACCEPT"), encoding="utf-8")
    else:
        changed = server.path("etc/ufw/ufw.conf")
        changed.write_text("ENABLED=no\nLOGLEVEL=high\n", encoding="utf-8")
    before = changed.read_text("utf-8")

    result = _prepare(server, person_key)

    assert result.returncode == 1, result.stdout
    assert "ufw is off but not as it ships" in result.stderr
    assert "Nothing was changed." in result.stderr
    assert changed.read_text("utf-8") == before
    assert server.state() == {}
    assert _changes(server) == []
    assert _verdict(server).startswith("already set up — ")
    assert "ufw is off but set up" in _verdict(server)


def test_a_prepare_stopped_halfway_in_the_firewall_goes_on_where_it_stopped(
    tmp_path: Path, person_key: str
) -> None:
    """Review of #823, finding B: the first rule went in, the second failed;
    palaia's own progress is recorded before the first change, so the next
    run takes that rule for its own and finishes."""
    server = _new_server(tmp_path)
    (server.fake / "ufw-fails-matching").write_text("41641/udp", encoding="utf-8")

    first = _prepare(server, person_key)

    assert first.returncode == 1, first.stdout
    assert "ufw did not take palaia's rules; run this again, it goes on where it stopped" in (
        first.stderr
    )
    assert server.state()["firewall"] == "palaia"
    assert server.ufw_rules() == ["in on tailscale0 comment 'palaia: your Tailscale network'"]
    # Found in the VM runs of #823: a prepare that stopped is not finished.
    # The check says to run it again (not keyonly), and keyonly refuses even
    # with the password set and a key login since, so SSH never turns to
    # keys only with the firewall off and reports the server as secured.
    assert "prepared_at" not in server.state()
    assert _verdict(server).startswith(
        "securing started and not finished: PALAIA_HARDEN=prepare stopped before its end"
    ), _verdict(server)
    (server.fake / "pw-anna").touch()
    server.login("anna", "203.0.113.9", int(time.time()))
    refused = _keyonly(server)
    assert refused.returncode == 1, refused.stdout
    assert "PALAIA_HARDEN=prepare stopped before its end" in refused.stderr
    assert "Nothing was changed." in refused.stderr
    assert not server.path("etc/ssh/sshd_config.d/00-palaia-hardening.conf").exists()
    assert server.state()["stage"] == "prepared"

    again = _prepare(server, person_key)

    assert again.returncode == 0, again.stdout + again.stderr
    assert _exact(server, "internet")
    assert int(server.state()["prepared_at"]) > 0
    assert "next PALAIA_HARDEN=keyonly" in _verdict(server)


# --- keyonly ----------------------------------------------------------------


def _prepared(tmp_path: Path, key: str, *, provider: str = "ubuntu") -> Server:
    """A server after prepare, with the password set, on Tailscale, and a
    key login of anna over Tailscale after prepare."""
    server = _new_server(tmp_path, provider=provider)
    result = (
        _prepare(server, key)
        if provider != "root"
        else server.run(
            "harden_step prepare\n",
            PALAIA_HARDEN_USER="anna",
            PALAIA_HARDEN_KEY=key,
            PALAIA_INSTALLED_BY="root",
        )
    )
    assert result.returncode == 0, result.stdout + result.stderr
    (server.fake / "pw-anna").touch()
    (server.fake / "tailscale0").touch()
    # Prepared a minute ago, and anna logged in over Tailscale since: that
    # login is before close, so it never counts as one after it.
    state = server.path("etc/palaia/hardening")
    prepared_at = int(time.time()) - 60
    state.write_text(
        re.sub(r"(?m)^prepared_at=.*$", f"prepared_at={prepared_at}", state.read_text("utf-8")),
        encoding="utf-8",
    )
    server.login("anna", "100.101.102.103", prepared_at + 30)
    (server.fake / "calls.log").unlink()
    return server


def _keyonly(server: Server) -> subprocess.CompletedProcess[str]:
    return server.run("harden_step keyonly\n")


def _secured(tmp_path: Path, key: str, *, provider: str = "ubuntu") -> Server:
    """A server after keyonly: SSH by key only, still open to the internet."""
    server = _prepared(tmp_path, key, provider=provider)
    result = _keyonly(server)
    assert result.returncode == 0, result.stdout + result.stderr
    (server.fake / "calls.log").unlink()
    return server


def _close(server: Server) -> subprocess.CompletedProcess[str]:
    return server.run("harden_step close\n")


def _units(server: Server) -> list[str]:
    return sorted(p.name for p in server.path("etc/systemd/system").iterdir())


def _arm_ssh(server: Server) -> None:
    """sshd runs as ssh.service, so keyonly reloads it."""
    (server.fake / "active-ssh.service").touch()


def test_keyonly_turns_ssh_to_key_only_and_leaves_it_open(tmp_path: Path, person_key: str) -> None:
    """#823 items 4 and 5, the default: the drop-in sorts before the cloud
    image's 50-cloud-init.conf (sshd keeps the first value it reads); SSH
    stays in the firewall, so the person's key is the way in even when
    Tailscale fails; no undo, since the key login was checked before."""
    server = _prepared(tmp_path, person_key)
    _arm_ssh(server)
    rules = server.ufw_rules()

    result = _keyonly(server)

    assert result.returncode == 0, result.stdout + result.stderr
    dropins = sorted(p.name for p in server.path("etc/ssh/sshd_config.d").iterdir())
    assert dropins == ["00-palaia-hardening.conf", "50-cloud-init.conf"]
    settings = [
        line
        for line in server.path("etc/ssh/sshd_config.d/00-palaia-hardening.conf")
        .read_text(encoding="utf-8")
        .splitlines()
        if not line.startswith("#")
    ]
    assert settings == [
        "PasswordAuthentication no",
        "KbdInteractiveAuthentication no",
        "PermitRootLogin no",
    ]
    assert "systemctl reload ssh.service" in server.calls()
    assert _units(server) == []
    assert server.ufw_rules() == rules
    assert _exact(server, "internet")
    state = server.state()
    assert state["stage"] == "secured" and state["ssh"] == "internet"
    assert "it stays open to the internet" in result.stdout.lower()
    assert _verdict(server).startswith("secured by palaia: SSH takes keys only, and anna logs in")


def test_keyonly_keeps_key_login_for_a_provider_account_that_is_root(
    tmp_path: Path, person_key: str
) -> None:
    server = _prepared(tmp_path, person_key, provider="root")

    result = _keyonly(server)

    assert result.returncode == 0, result.stdout + result.stderr
    text = server.path("etc/ssh/sshd_config.d/00-palaia-hardening.conf").read_text("utf-8")
    assert "PermitRootLogin prohibit-password\n" in text
    assert "PermitRootLogin no" not in text


@pytest.mark.parametrize(
    ("change", "why"),
    [
        ("no-password", "anna has no password yet"),
        ("no-login", "first log in as anna with the person's key"),
        ("other-account", "first log in as anna with the person's key"),
        ("login-before-prepare", "first log in as anna with the person's key"),
    ],
)
def test_keyonly_refuses_until_the_key_is_proven(
    tmp_path: Path, person_key: str, change: str, why: str
) -> None:
    """Before passwords go: a password for the account's sudo, and a key
    login of it since prepare (from anywhere). Nothing changes otherwise."""
    server = _prepared(tmp_path, person_key)
    prepared_at = int(server.state()["prepared_at"])
    journal = server.fake / "journal"
    if change == "no-password":
        (server.fake / "pw-anna").unlink()
    elif change == "no-login":
        journal.unlink()
    elif change == "other-account":
        journal.unlink()
        server.login("ubuntu", "198.51.100.20", prepared_at + 5)
    elif change == "login-before-prepare":
        journal.unlink()
        server.login("anna", "198.51.100.20", prepared_at - 60)

    result = _keyonly(server)

    assert result.returncode == 1
    assert why in result.stderr
    assert "Nothing was changed." in result.stderr
    assert not server.path("etc/ssh/sshd_config.d/00-palaia-hardening.conf").exists()
    assert server.state()["stage"] == "prepared"
    assert _changes(server) == []


def test_a_key_login_from_the_internet_is_enough_for_keyonly(
    tmp_path: Path, person_key: str
) -> None:
    server = _prepared(tmp_path, person_key)
    (server.fake / "journal").unlink()
    server.login("anna", "198.51.100.20", int(server.state()["prepared_at"]) + 5)

    assert _keyonly(server).returncode == 0


@pytest.mark.parametrize(
    ("fault", "why"),
    [
        ("sshd-ignores", "SSH did not take palaia's settings for every login"),
        ("reload-fails-once", "SSH did not reload its settings"),
    ],
)
def test_keyonly_that_ssh_does_not_take_takes_its_settings_out_again(
    tmp_path: Path, person_key: str, fault: str, why: str
) -> None:
    """An sshd_config that does not include the drop-in folder (sshd -T
    still allows passwords) or a failed reload: the drop-in goes again."""
    server = _prepared(tmp_path, person_key)
    _arm_ssh(server)
    (server.fake / fault).touch()

    result = _keyonly(server)

    assert result.returncode == 1
    assert why in result.stderr
    assert "SSH is as it was" in result.stderr
    assert not server.path("etc/ssh/sshd_config.d/00-palaia-hardening.conf").exists()
    assert server.state()["stage"] == "prepared"


@pytest.mark.parametrize(
    ("files", "names"),
    [
        # The review's case: another Tailscale device keeps password login.
        (
            {"10-ops.conf": "Match Address 100.64.0.99\n    PasswordAuthentication yes\n"},
            "passwordauthentication yes",
        ),
        (
            {"10-ops.conf": "Match User deploy\n\tKbdInteractiveAuthentication=yes\n"},
            "kbdinteractiveauthentication yes",
        ),
        (
            {"10-ops.conf": "Match Group admins\n    PermitRootLogin yes\n"},
            "permitrootlogin yes",
        ),
        # A file included from a Match block holds only Match settings.
        (
            {
                "10-ops.conf": "Match LocalPort 2222\n    Include extra/*.conf\n",
                "../extra/pw.conf": "PasswordAuthentication yes\n",
            },
            "passwordauthentication yes",
        ),
    ],
)
def test_a_match_block_that_can_let_passwords_back_stops_keyonly(
    tmp_path: Path, person_key: str, files: dict[str, str], names: str
) -> None:
    """Review of #823, finding 7: sshd -T asked for a few connections cannot
    see a Match block for another one; keyonly reads every file SSH reads
    and stops before any change when a Match block can turn a password back
    on, for whichever connection."""
    server = _prepared(tmp_path, person_key)
    for name, text in files.items():
        target = server.path("etc/ssh/sshd_config.d") / name
        target.parent.mkdir(parents=True, exist_ok=True)
        target.write_text(text, encoding="utf-8")

    result = _keyonly(server)

    assert result.returncode == 1, result.stdout
    assert f"a match block setting {names}" in result.stderr.lower()
    assert "Nothing was changed." in result.stderr
    assert not server.path("etc/ssh/sshd_config.d/00-palaia-hardening.conf").exists()
    assert server.state()["stage"] == "prepared"


def test_a_match_block_that_keeps_passwords_off_is_fine(tmp_path: Path, person_key: str) -> None:
    server = _prepared(tmp_path, person_key)
    server.path("etc/ssh/sshd_config.d/10-ops.conf").write_text(
        "Match User deploy\n    PasswordAuthentication no\n    PermitRootLogin no\n",
        encoding="utf-8",
    )

    assert _keyonly(server).returncode == 0


def test_keyonly_asks_ssh_for_every_login_that_matters(tmp_path: Path, person_key: str) -> None:
    server = _prepared(tmp_path, person_key)

    assert _keyonly(server).returncode == 0

    specs = (server.fake / "sshd-specs").read_text(encoding="utf-8").splitlines()
    for account in ("anna", "ubuntu", "root"):
        assert (
            f"user={account},host=100.100.100.100,addr=100.100.100.100,laddr=100.64.0.7,lport=22"
            in specs
        ), specs
        assert (
            f"user={account},host=198.51.100.7,addr=198.51.100.7,laddr=203.0.113.5,lport=22"
            in specs
        ), specs


def test_a_provider_account_named_for_a_run_as_root_gets_the_key_and_no_root_login(
    tmp_path: Path, person_key: str
) -> None:
    """The setup file runs prepare as root and names the image's initial
    account; that account is the provider's, not root."""
    server = _new_server(tmp_path)

    result = server.run(
        "harden_step prepare\n",
        PALAIA_HARDEN_USER="anna",
        PALAIA_HARDEN_KEY=person_key,
        PALAIA_INSTALLED_BY="",
        PALAIA_HARDEN_PROVIDER="ubuntu",
    )

    assert result.returncode == 0, result.stdout + result.stderr
    assert server.state()["provider"] == "ubuntu"
    assert " ".join(person_key.split()[:2]) in server.keys("ubuntu")
    (server.fake / "pw-anna").touch()
    server.login("anna", "198.51.100.20", int(time.time()) + 1)
    assert _keyonly(server).returncode == 0
    text = server.path("etc/ssh/sshd_config.d/00-palaia-hardening.conf").read_text("utf-8")
    assert "PermitRootLogin no\n" in text


# --- close, confirm, undo (only when the person chooses to close SSH) -------


def test_close_arms_the_undo_and_closes_public_ssh(tmp_path: Path, person_key: str) -> None:
    """#823 item 5, when the person chooses it: the undo is armed before
    anything closes; public SSH leaves the firewall, nothing else changes."""
    server = _secured(tmp_path, person_key)
    dropin = server.path("etc/ssh/sshd_config.d/00-palaia-hardening.conf").read_text("utf-8")

    result = _close(server)

    assert result.returncode == 0, result.stdout + result.stderr
    assert _units(server) == ["palaia-harden-undo.service", "palaia-harden-undo.timer"]
    service = server.path("etc/systemd/system/palaia-harden-undo.service").read_text("utf-8")
    assert "Environment=PALAIA_HARDEN=undo\nExecStart=/bin/sh /opt/palaia/harden.sh\n" in service
    timer = server.path("etc/systemd/system/palaia-harden-undo.timer").read_text("utf-8")
    assert "OnActiveSec=600\n" in timer and "WantedBy=timers.target\n" in timer
    calls = server.calls()
    armed = calls.index("systemctl restart palaia-harden-undo.timer")
    closed = calls.index("ufw delete allow 22/tcp")
    assert armed < closed
    assert server.ufw_rules() == [
        "in on tailscale0 comment 'palaia: your Tailscale network'",
        "41641/udp comment 'palaia: Tailscale direct connections'",
    ]
    assert server.path("etc/ssh/sshd_config.d/00-palaia-hardening.conf").read_text("utf-8") == (
        dropin
    )
    saved = server.path("var/lib/palaia/hardening")
    assert (saved / "ufw-state").read_text(encoding="utf-8") == "active\n"
    assert (saved / "user.rules").exists()
    state = server.state()
    assert state["stage"] == "closing"
    assert int(state["closed_at"]) >= int(state["prepared_at"])


@pytest.mark.parametrize(
    ("change", "why"),
    [
        ("not-keyonly", "PALAIA_HARDEN=keyonly comes first"),
        ("no-tailnet", "this server is not on Tailscale yet"),
        ("public-login-only", "first log in as anna over Tailscale"),
        ("other-account", "first log in as anna over Tailscale"),
        ("login-before-prepare", "first log in as anna over Tailscale"),
        ("public-service", "closing the firewall would cut off nginx on 0.0.0.0:80"),
        ("match-block-later", "SSH's settings are no longer as PALAIA_HARDEN=keyonly left them"),
    ],
)
def test_close_refuses_until_the_way_back_in_is_proven(
    tmp_path: Path, person_key: str, change: str, why: str
) -> None:
    """Before public SSH closes: SSH by key only, Tailscale up, and a key
    login of anna seen over tailscale0 since prepare. Nothing is closed or
    armed otherwise."""
    server = (
        _prepared(tmp_path, person_key)
        if change == "not-keyonly"
        else _secured(tmp_path, person_key)
    )
    stage = server.state()["stage"]
    prepared_at = int(server.state()["prepared_at"])
    journal = server.fake / "journal"
    if change == "no-tailnet":
        (server.fake / "tailscale0").unlink()
    elif change == "public-login-only":
        journal.unlink()
        server.login("anna", "198.51.100.20", prepared_at + 5)
    elif change == "other-account":
        journal.unlink()
        server.login("ubuntu", "100.101.102.103", prepared_at + 5)
    elif change == "login-before-prepare":
        journal.unlink()
        server.login("anna", "100.101.102.103", prepared_at - 60)
    elif change == "public-service":
        (server.fake / "ss-t").write_text(
            'LISTEN 0 511 0.0.0.0:80 0.0.0.0:* users:(("nginx",pid=77,fd=6))\n', encoding="utf-8"
        )
    elif change == "match-block-later":
        server.path("etc/ssh/sshd_config.d/10-ops.conf").write_text(
            "Match Address 100.64.0.99\n    PasswordAuthentication yes\n", encoding="utf-8"
        )

    result = _close(server)

    assert result.returncode == 1
    assert why in result.stderr
    assert "Nothing was changed." in result.stderr
    assert _units(server) == []
    assert server.state()["stage"] == stage
    assert not [c for c in server.calls() if c.startswith(("ufw delete", "systemctl"))]


@pytest.mark.parametrize(
    "change", ["port-range", "from-anywhere", "default-allow", "no-answer", "before-rules"]
)
def test_close_takes_only_palaias_own_firewall(
    tmp_path: Path, person_key: str, change: str
) -> None:
    """Review of #823, finding A: a rule palaia did not make (even one that
    does not name SSH's port), a default that lets everything in, a changed
    before.rules or an ufw that does not answer is never palaia's firewall
    as it made it; close then changes nothing."""
    server = _secured(tmp_path, person_key)
    if change == "port-range":
        server.run("ufw allow 20:30/tcp\n")
    elif change == "from-anywhere":
        server.run("ufw allow from 0.0.0.0/0\n")
    elif change == "default-allow":
        server.run("ufw default allow incoming\n")
    elif change == "no-answer":
        (server.fake / "ufw-fails-show").touch()
    else:
        rules = server.path("etc/ufw/before.rules")
        rules.write_text(
            rules.read_text("utf-8").replace(
                "COMMIT", "-A ufw-before-input -p tcp --dport 22 -j ACCEPT\nCOMMIT"
            ),
            encoding="utf-8",
        )
    (server.fake / "calls.log").unlink(missing_ok=True)

    result = _close(server)

    assert result.returncode == 1, result.stdout
    assert "palaia closes only its own firewall" in result.stderr
    assert "Nothing was changed." in result.stderr
    assert _units(server) == []
    assert server.state()["stage"] == "secured"
    assert not [c for c in server.calls() if c.startswith(("ufw delete", "systemctl"))]


@pytest.mark.parametrize(
    ("fault", "why"),
    [
        ("ufw-fails-reload-once", "the firewall did not reload"),
        ("ufw-delete-ignored", "the firewall still lets SSH in from the internet"),
    ],
)
def test_close_that_fails_halfway_puts_the_firewall_back(
    tmp_path: Path, person_key: str, fault: str, why: str
) -> None:
    """A failed firewall reload or a rule that stays is no success; close
    puts the firewall back and ends the undo only once that is proven."""
    server = _secured(tmp_path, person_key)
    rules_before = server.path("etc/ufw/user.rules").read_text(encoding="utf-8")
    (server.fake / fault).touch()

    result = _close(server)

    assert result.returncode == 1, result.stdout
    assert why in result.stderr
    assert "the firewall is as it was, SSH open to the internet (key only)" in result.stderr
    assert server.path("etc/ufw/user.rules").read_text(encoding="utf-8") == rules_before
    assert _units(server) == []
    assert server.state()["stage"] == "secured" and server.state()["ssh"] == "internet"
    assert server.path("etc/ssh/sshd_config.d/00-palaia-hardening.conf").exists()


def test_close_whose_put_back_fails_too_leaves_the_undo_armed(
    tmp_path: Path, person_key: str
) -> None:
    """When the firewall fails to reload for good, putting it back fails as
    well; close says so and leaves the undo to retry."""
    server = _secured(tmp_path, person_key)
    (server.fake / "ufw-fails-reload").touch()

    result = _close(server)

    assert result.returncode == 1
    assert "putting the firewall back did not work either" in result.stderr
    assert "the undo stays armed and tries again every minute" in result.stderr
    assert server.state()["stage"] == "closing"
    assert _units(server) == ["palaia-harden-undo.service", "palaia-harden-undo.timer"]

    (server.fake / "ufw-fails-reload").unlink()
    undo = server.run("harden_step undo\n")

    assert undo.returncode == 0, undo.stdout + undo.stderr
    assert server.state()["stage"] == "secured"
    assert _exact(server, "internet")
    assert _units(server) == []


def test_confirm_needs_a_login_over_tailscale_after_close(tmp_path: Path, person_key: str) -> None:
    server = _secured(tmp_path, person_key)
    assert _close(server).returncode == 0

    early = server.run("harden_step confirm\n")

    assert early.returncode == 1
    assert "no login of anna over Tailscale since SSH was closed" in early.stderr
    assert server.state()["stage"] == "closing"
    assert _units(server) == ["palaia-harden-undo.service", "palaia-harden-undo.timer"]

    server.login("anna", "100.101.102.103", int(server.state()["closed_at"]) + 1)
    confirmed = server.run("harden_step confirm\n")

    assert confirmed.returncode == 0, confirmed.stdout + confirmed.stderr
    state = server.state()
    assert state["stage"] == "secured" and state["ssh"] == "tailnet"
    assert _units(server) == []
    assert "systemctl disable --now palaia-harden-undo.timer" in server.calls()
    assert not server.path("var/lib/palaia/hardening").exists()
    assert _verdict(server).startswith("secured by palaia: anna logs in by key over Tailscale only")


@pytest.mark.parametrize("change", ["ssh-again", "port-range", "no-answer", "match-block"])
def test_confirm_refuses_unless_everything_is_as_close_left_it(
    tmp_path: Path, person_key: str, change: str
) -> None:
    """A login over Tailscale is not enough when public SSH came back, a rule
    palaia did not make appeared (finding A), ufw does not answer, or a Match
    block can let passwords back in (finding 7); the undo stays armed."""
    server = _secured(tmp_path, person_key)
    assert _close(server).returncode == 0
    if change == "ssh-again":
        server.run("ufw allow 22/tcp\n")
    elif change == "port-range":
        server.run("ufw allow 20:30/tcp\n")
    elif change == "no-answer":
        (server.fake / "ufw-fails-show").touch()
    else:
        server.path("etc/ssh/sshd_config.d/10-ops.conf").write_text(
            "Match Address 100.64.0.99\n    PasswordAuthentication yes\n", encoding="utf-8"
        )
    server.login("anna", "100.101.102.103", int(server.state()["closed_at"]) + 1)

    result = server.run("harden_step confirm\n")

    assert result.returncode == 1
    assert "SSH or the firewall is no longer as close left it" in result.stderr
    assert server.state()["stage"] == "closing"
    assert _units(server) == ["palaia-harden-undo.service", "palaia-harden-undo.timer"]


def test_the_undo_opens_ssh_again_without_that_login(tmp_path: Path, person_key: str) -> None:
    """Without a login over Tailscale, the firewall goes back as close found
    it: SSH open to the internet, still by key only."""
    server = _secured(tmp_path, person_key)
    rules_before = server.path("etc/ufw/user.rules").read_text(encoding="utf-8")
    assert _close(server).returncode == 0
    assert server.path("etc/ufw/user.rules").read_text(encoding="utf-8") != rules_before

    result = server.run("harden_step undo\n")

    assert result.returncode == 0, result.stdout + result.stderr
    assert server.path("etc/ssh/sshd_config.d/00-palaia-hardening.conf").exists()
    assert server.path("etc/ufw/user.rules").read_text(encoding="utf-8") == rules_before
    assert _units(server) == []
    state = server.state()
    assert state["stage"] == "secured" and state["ssh"] == "internet"
    assert int(state["undone_at"]) >= int(state["closed_at"])
    assert "undone: the firewall is back as it was before SSH was closed" in result.stdout


def test_the_undo_keeps_ssh_closed_after_a_login_over_tailscale(
    tmp_path: Path, person_key: str
) -> None:
    """The person logged in over Tailscale, but confirm never ran (the chat
    ended): the undo keeps SSH closed rather than opening it."""
    server = _secured(tmp_path, person_key)
    assert _close(server).returncode == 0
    server.login("anna", "100.101.102.103", int(server.state()["closed_at"]) + 1)

    result = server.run("harden_step undo\n")

    assert result.returncode == 0, result.stdout + result.stderr
    assert server.state()["stage"] == "secured" and server.state()["ssh"] == "tailnet"
    assert _exact(server, "tailnet")
    assert _units(server) == []


def test_an_undo_whose_restore_fails_stays_armed_and_succeeds_later(
    tmp_path: Path, person_key: str
) -> None:
    """The undo ends itself only after the restore is proven; a failed run
    exits non-zero, so systemd runs it again a minute later."""
    server = _secured(tmp_path, person_key)
    assert _close(server).returncode == 0
    service = server.path("etc/systemd/system/palaia-harden-undo.service").read_text("utf-8")
    assert "TimeoutStartSec=120\nRestart=on-failure\nRestartSec=60\n" in service
    assert "StartLimitIntervalSec=0\n" in service
    (server.fake / "ufw-fails-enable").touch()

    failed = server.run("harden_step undo\n")

    assert failed.returncode == 1
    assert "the undo stays armed and tries again in a minute" in failed.stderr
    assert _units(server) == ["palaia-harden-undo.service", "palaia-harden-undo.timer"]
    assert server.state()["stage"] == "closing"

    (server.fake / "ufw-fails-enable").unlink()
    again = server.run("harden_step undo\n")

    assert again.returncode == 0, again.stdout + again.stderr
    assert _units(server) == []
    assert server.state()["stage"] == "secured"
    assert _exact(server, "internet")


def test_a_login_before_close_finished_never_counts(tmp_path: Path, person_key: str) -> None:
    """A key login over Tailscale in the same second as close, while it was
    still changing the firewall, proves nothing about the result: neither
    the undo nor confirm may take it."""
    server = _secured(tmp_path, person_key)
    # The login lands while close reloads the firewall, before it is done.
    (server.fake / "on-reload").write_text(
        _login_line("anna", "100.101.102.103", int(time.time()), 6001), encoding="utf-8"
    )

    assert _close(server).returncode == 0
    (server.fake / "on-reload").unlink()
    confirm = server.run("harden_step confirm\n")
    undo = server.run("harden_step undo\n")

    assert confirm.returncode == 1, confirm.stdout
    assert "no login of anna over Tailscale since SSH was closed" in confirm.stderr
    assert undo.returncode == 0, undo.stdout + undo.stderr
    assert "undone: the firewall is back" in undo.stdout
    assert server.state()["stage"] == "secured" and server.state()["ssh"] == "internet"


def test_only_a_connection_made_after_close_counts(tmp_path: Path, person_key: str) -> None:
    """An SSH process that was already running when close ended (a
    connection opened before, authenticated after) does not count; a new
    one does."""
    server = _secured(tmp_path, person_key)
    (server.fake / "ps").write_text("812 sshd\n4711 sshd\n", encoding="utf-8")
    assert _close(server).returncode == 0
    assert server.state()["closed_pids"].split() == ["812", "4711"]
    after = int(server.state()["closed_at"]) + 5

    server.login("anna", "100.101.102.103", after, pid=4711)
    old = server.run("harden_step confirm\n")
    server.login("anna", "100.101.102.103", after, pid=4712)
    new = server.run("harden_step confirm\n")

    assert old.returncode == 1, old.stdout
    assert new.returncode == 0, new.stdout + new.stderr
    assert server.state()["ssh"] == "tailnet"


@pytest.mark.parametrize("closed", [False, True])
def test_a_secured_server_stays_as_it_is_on_every_step_again(
    tmp_path: Path, person_key: str, closed: bool
) -> None:
    server = _secured(tmp_path, person_key)
    if closed:
        assert _close(server).returncode == 0
        server.login("anna", "100.101.102.103", int(server.state()["closed_at"]) + 1)
        assert server.run("harden_step confirm\n").returncode == 0
    dropin = server.path("etc/ssh/sshd_config.d/00-palaia-hardening.conf").read_text("utf-8")
    rules = server.ufw_rules()
    state = server.path("etc/palaia/hardening").read_bytes()
    (server.fake / "calls.log").unlink(missing_ok=True)

    said = {}
    steps = (
        ("prepare", "keyonly", "close", "confirm", "undo")
        if closed
        else (
            "prepare",
            "keyonly",
            "undo",
        )
    )
    for step in steps:
        result = server.run(
            f"harden_step {step}\n", PALAIA_HARDEN_USER="anna", PALAIA_HARDEN_KEY=person_key
        )
        assert result.returncode == 0, (step, result.stdout + result.stderr)
        said[step] = result.stdout

    # What prepare says about the firewall is what it lets in.
    firewall = [line for line in said["prepare"].splitlines() if "firewall:" in line]
    if closed:
        assert firewall == [
            "palaia: firewall: on; it lets in your Tailscale network and Tailscale's port"
            " 41641/udp."
        ], said["prepare"]
    else:
        assert firewall == [
            "palaia: firewall: on; it lets in your Tailscale network, Tailscale's port"
            " 41641/udp and SSH."
        ], said["prepare"]
    assert server.path("etc/palaia/hardening").read_bytes() == state
    assert server.path("etc/ssh/sshd_config.d/00-palaia-hardening.conf").read_text("utf-8") == (
        dropin
    )
    assert server.ufw_rules() == rules
    assert not [
        c
        for c in server.calls()
        if c.startswith(("useradd", "ufw delete", "ufw --force reset", "systemctl reload"))
    ]


def _whole_install_text(tmp_path: Path) -> Path:
    text = SCRIPT.read_text(encoding="utf-8")
    install = re.search(r"<<'PALAIA_INSTALLER'\n(.*?)^PALAIA_INSTALLER$", text, re.S | re.M)
    assert install
    script = tmp_path / "installer.sh"
    script.write_text(install.group(1), encoding="utf-8")
    return script


def test_the_undo_runs_before_docker_is_asked(tmp_path: Path) -> None:
    """The timer's run of the whole install text (PALAIA_HARDEN=undo)
    reaches the undo even when Docker hangs."""
    script = _whole_install_text(tmp_path)
    calls = tmp_path / "calls.log"
    log = f'echo "$(basename "$0") $*" >> "{calls}"\n'
    _stub(tmp_path, "docker", log + "sleep 300\n")
    _stub(tmp_path, "id", 'case "$1" in -u) echo 0 ;; *) echo root ;; esac\n')
    for name in ("systemctl", "rm", "journalctl", "ufw", "sudo"):
        _stub(tmp_path, name, log)

    result = subprocess.run(
        ["sh", str(script)],
        env={
            "PATH": f"{tmp_path / 'bin'}{os.pathsep}{os.environ['PATH']}",
            "PALAIA_HARDEN": "undo",
            "HOME": str(tmp_path),
        },
        capture_output=True,
        text=True,
        timeout=20,
        check=False,
        stdin=subprocess.DEVNULL,
    )

    assert result.returncode == 0, result.stdout + result.stderr
    assert "nothing to undo" in result.stdout
    made = calls.read_text(encoding="utf-8").splitlines()
    assert "systemctl disable --now palaia-harden-undo.timer" in made
    assert not [line for line in made if line.startswith("docker")]


# --- the check's `server:` line -------------------------------------------


def _verdict(server: Server) -> str:
    result = server.run("server_line\n")
    assert result.returncode == 0, result.stderr
    return result.stdout.strip()


def test_a_server_as_the_provider_made_it_is_new(tmp_path: Path) -> None:
    server = _new_server(tmp_path)
    (server.fake / "ss-t").write_text(
        'LISTEN 0 4096 0.0.0.0:22 0.0.0.0:* users:(("sshd",pid=1,fd=3))\n'
        'LISTEN 0 4096 [::]:22 [::]:* users:(("systemd",pid=1,fd=50))\n'
        'LISTEN 0 4096 127.0.0.53%lo:53 0.0.0.0:* users:(("systemd-resolve",pid=2,fd=15))\n',
        encoding="utf-8",
    )
    (server.fake / "ss-u").write_text(
        'UNCONN 0 0 127.0.0.1:323 0.0.0.0:* users:(("chronyd",pid=3,fd=5))\n', encoding="utf-8"
    )

    verdict = _verdict(server)

    assert verdict.startswith("new — only SSH and the system's own services run here"), verdict
    assert "no account besides ubuntu" in verdict
    assert "ask the person first" in verdict


@pytest.mark.parametrize("ufw", ["inactive", "none"])
def test_the_images_own_drop_ins_and_ufw_as_shipped_keep_a_server_new(
    tmp_path: Path, ufw: str
) -> None:
    """What the Ubuntu cloud image and cloud-init write, exactly, is the
    image's; so is an ufw as its package ships it, or none at all."""
    server = _new_server(tmp_path, ufw=ufw)
    server.path("etc/ssh/sshd_config.d/60-cloudimg-settings.conf").write_text(
        "PasswordAuthentication no\n", encoding="utf-8"
    )
    server.path("etc/ssh/sshd_config.d/50-cloud-init.conf").write_text(
        "PasswordAuthentication no\n", encoding="utf-8"
    )
    (server.fake / "ssh_pwauth").write_text("false\n", encoding="utf-8")

    assert _verdict(server).startswith("new — "), _verdict(server)


@pytest.mark.parametrize(
    ("name", "content", "pwauth"),
    [
        # The review's case: two lines, the last one cloud-init never writes.
        ("50-cloud-init.conf", "PasswordAuthentication yes\nPasswordAuthentication no\n", "true"),
        # Only the value changed: cloud-init's setting says yes.
        ("50-cloud-init.conf", "PasswordAuthentication no\n", "true"),
        # cloud-init has no ssh_pwauth here, so it wrote no such file.
        ("50-cloud-init.conf", "PasswordAuthentication yes\n", None),
        ("50-cloud-init.conf", "PasswordAuthentication yes\n", "unchanged"),
        ("50-cloud-init.conf", "PasswordAuthentication yes\nPermitRootLogin yes\n", "true"),
        ("60-cloudimg-settings.conf", "PasswordAuthentication yes\n", "true"),
        ("60-cloudimg-settings.conf", "PasswordAuthentication no\n# mine\n", "true"),
    ],
)
def test_a_cloud_image_drop_in_not_as_the_image_wrote_it_makes_a_server_not_sure(
    tmp_path: Path, name: str, content: str, pwauth: str | None
) -> None:
    """Review of #823, finding 5: the file's name and keyword do not make
    its content the image's; only exactly what the image or cloud-init
    writes does, and where that cannot be told the server is not sure."""
    server = _new_server(tmp_path)
    server.path(f"etc/ssh/sshd_config.d/{name}").write_text(content, encoding="utf-8")
    if pwauth is None:
        (server.fake / "ssh_pwauth").unlink()
    else:
        (server.fake / "ssh_pwauth").write_text(f"{pwauth}\n", encoding="utf-8")

    verdict = _verdict(server)

    assert verdict.startswith("not sure — "), verdict
    assert f"SSH has its own settings in {server.path('etc/ssh/sshd_config.d')}/{name}" in verdict


@pytest.mark.parametrize(
    ("change", "start", "reason"),
    [
        ("public-listener", "already set up", "nginx on 0.0.0.0:80 is reachable from outside"),
        ("kernel-socket", "already set up", "a service of the kernel on 0.0.0.0:51820"),
        ("web-server", "already set up", "a web server (caddy) is installed"),
        ("container", "already set up", "container 'n8n'"),
        ("ufw-on", "already set up", "a firewall is on (ufw)"),
        ("firewalld", "already set up", "a firewall is on (firewalld)"),
        ("nftables", "already set up", "firewall rules load at every start (nftables)"),
        ("nftables-running", "already set up", "firewall rules are loaded (nftables)"),
        (
            "nft-rules",
            "already set up",
            "firewall rules are in effect that neither ufw, Docker nor Tailscale set "
            "(nftables: table inet filter, chain input)",
        ),
        (
            "nft-input-policy",
            "already set up",
            "(nftables: table ip filter, chain INPUT)",
        ),
        ("legacy-rules", "already set up", "(iptables: table filter, chain INPUT)"),
        ("ssh-port", "already set up", "SSH listens on port 2222, not 22"),
        ("local-listener", "not sure", "postgres on 127.0.0.1:5432"),
        ("account", "not sure", "an account 'alice' besides ubuntu"),
        ("sshd-edited", "not sure", "differ from what the system ships"),
        ("sshd-dropin", "not sure", "SSH has extra settings in"),
        ("ufw-off-with-rules", "already set up", "ufw is off but set up"),
        ("ufw-gone-files-left", "not sure", "ufw is not installed, but files of it are left"),
        ("docker", "not sure", "Docker is installed, without palaia"),
        ("in-use-and-unsure", "already set up", "an account 'alice' besides ubuntu"),
    ],
)
def test_anything_else_is_already_set_up_or_not_sure(
    tmp_path: Path, change: str, start: str, reason: str
) -> None:
    """In doubt it counts as already set up (#823): only nothing at all makes
    a server new."""
    server = _new_server(tmp_path, ufw="none" if change == "ufw-gone-files-left" else "inactive")
    if change == "public-listener":
        (server.fake / "ss-t").write_text(
            'LISTEN 0 511 0.0.0.0:80 0.0.0.0:* users:(("nginx",pid=7,fd=6))\n', encoding="utf-8"
        )
    elif change == "kernel-socket":
        (server.fake / "ss-u").write_text("UNCONN 0 0 0.0.0.0:51820 0.0.0.0:*\n", encoding="utf-8")
    elif change == "web-server":
        _stub(tmp_path, "caddy", "exit 0\n")
    elif change == "container":
        _stub(tmp_path, "docker", '[ "$1" = ps ] && printf "palaia\\nn8n\\n"\nexit 0\n')
    elif change == "ufw-on":
        (server.fake / "ufw-state").write_text("active\n", encoding="utf-8")
    elif change == "firewalld":
        (server.fake / "active-firewalld").touch()
    elif change == "nftables":
        (server.fake / "active-nftables").touch()
    elif change == "nftables-running":
        # #932: loaded now, but not at boot.
        (server.fake / "running-nftables").touch()
    elif change == "nft-rules":
        _nft_ruleset(tmp_path, server, DOCKER_AND_TAILSCALE_RULES + HAND_MADE_RULES)
    elif change == "nft-input-policy":
        _nft_ruleset(
            tmp_path,
            server,
            DOCKER_AND_TAILSCALE_RULES.replace(
                "hook input priority filter; policy accept;",
                "hook input priority filter; policy drop;",
            ),
        )
    elif change == "legacy-rules":
        server.path("proc/net").mkdir(parents=True)
        server.path("proc/net/ip_tables_names").write_text("filter\n", encoding="utf-8")
        _stub(
            tmp_path,
            "iptables-legacy-save",
            "printf '*filter\\n:INPUT ACCEPT [0:0]\\n:FORWARD DROP [0:0]\\n"
            "-A FORWARD -j DOCKER-USER\\n-A INPUT -p tcp --dport 9100 -j ACCEPT\\nCOMMIT\\n'\n",
        )
    elif change == "ssh-port":
        _stub(tmp_path, "sshd", '[ "$1" = -T ] && echo "port 2222"\nexit 0\n')
    elif change == "local-listener":
        (server.fake / "ss-t").write_text(
            'LISTEN 0 200 127.0.0.1:5432 0.0.0.0:* users:(("postgres",pid=9,fd=7))\n',
            encoding="utf-8",
        )
    elif change in ("account", "in-use-and-unsure"):
        with (server.fake / "passwd").open("a", encoding="utf-8") as passwd:
            passwd.write("alice:x:1001:1001::/home/alice:/bin/bash\n")
        if change == "in-use-and-unsure":
            (server.fake / "active-firewalld").touch()
    elif change == "sshd-edited":
        with server.path("etc/ssh/sshd_config").open("a", encoding="utf-8") as config:
            config.write("PermitRootLogin yes\n")
    elif change == "sshd-dropin":
        server.path("etc/ssh/sshd_config.d/10-hardening.conf").write_text(
            "PasswordAuthentication no\n", encoding="utf-8"
        )
    elif change == "ufw-off-with-rules":
        # Finding 6: rules saved in an ufw that is off are someone's firewall.
        server.path("etc/ufw/user.rules").write_text(
            "### tuple ### allow tcp 9100 0.0.0.0/0 any 10.0.0.0/8 in\n", encoding="utf-8"
        )
    elif change == "ufw-gone-files-left":
        server.path("etc/ufw/before.rules").write_text("*filter\nCOMMIT\n", encoding="utf-8")
    elif change == "docker":
        _stub(tmp_path, "docker", "exit 1\n")

    verdict = _verdict(server)

    assert verdict.startswith(f"{start} — "), verdict
    assert reason in verdict, verdict
    assert not verdict.startswith("new")


#: What `nft list ruleset` shows on a new server once palaia runs: Docker's
#: rules (iptables-nft) and Tailscale's, nothing else.
DOCKER_AND_TAILSCALE_RULES = """\
# Warning: table ip nat is managed by iptables-nft, do not touch!
table ip nat {
\tchain DOCKER {
\t\tiifname "docker0" counter packets 0 bytes 0 return
\t}

\tchain PREROUTING {
\t\ttype nat hook prerouting priority dstnat; policy accept;
\t\tfib daddr type local counter packets 3 bytes 180 jump DOCKER
\t}

\tchain POSTROUTING {
\t\ttype nat hook postrouting priority srcnat; policy accept;
\t\tip saddr 172.17.0.0/16 oifname != "docker0" counter packets 0 bytes 0 masquerade
\t\tip saddr 172.18.0.0/16 oifname != "br-1a2b3c4d5e6f" counter packets 0 bytes 0 masquerade
\t\tcounter packets 10 bytes 600 jump ts-postrouting
\t}

\tchain ts-postrouting {
\t\tmeta mark & 0x00ff0000 == 0x00040000 counter packets 0 bytes 0 masquerade
\t}
}
# Warning: table ip filter is managed by iptables-nft, do not touch!
table ip filter {
\tchain DOCKER {
\t\tip daddr 172.17.0.2 iifname != "docker0" oifname "docker0" tcp dport 8420 accept
\t}

\tchain DOCKER-USER {
\t\tcounter packets 0 bytes 0 return
\t}

\tchain FORWARD {
\t\ttype filter hook forward priority filter; policy drop;
\t\tcounter packets 0 bytes 0 jump ts-forward
\t\tcounter packets 0 bytes 0 jump DOCKER-USER
\t\toifname "docker0" ct state related,established counter packets 0 bytes 0 accept
\t\tiifname "docker0" oifname != "docker0" counter packets 0 bytes 0 accept
\t}

\tchain INPUT {
\t\ttype filter hook input priority filter; policy accept;
\t\tcounter packets 100 bytes 9000 jump ts-input
\t}

\tchain ts-input {
\t\tiifname "lo" ip saddr 100.64.0.7 counter packets 0 bytes 0 accept
\t\tiifname != "tailscale0" ip saddr 100.64.0.0/10 counter packets 0 bytes 0 drop
\t}

\tchain ts-forward {
\t\toifname "tailscale0" counter packets 0 bytes 0 accept
\t}
}
table ip raw {
\tchain PREROUTING {
\t\ttype filter hook prerouting priority raw; policy accept;
\t\tip daddr 172.17.0.2 iifname != "docker0" counter packets 0 bytes 0 drop
\t}
}
"""

#: A firewall someone loaded by hand (`nft -f`), as Debian's example has it.
HAND_MADE_RULES = """\
table inet filter {
\tset admins {
\t\ttype ipv4_addr
\t\telements = { 192.0.2.1, 192.0.2.2 }
\t}

\tchain input {
\t\ttype filter hook input priority filter; policy accept;
\t\ttcp dport 9100 ip saddr @admins accept
\t}
}
"""


def _nft_ruleset(tmp_path: Path, server: Server, rules: str) -> None:
    """nftables' module is loaded and `nft list ruleset` prints ``rules``."""
    server.path("sys/module/nf_tables").mkdir(parents=True)
    (server.fake / "nft-ruleset").write_text(rules, encoding="utf-8")
    _stub(tmp_path, "nft", '[ "$*" = "list ruleset" ] && cat "$FAKE/nft-ruleset"\nexit 0\n')


def test_the_rules_of_docker_and_tailscale_leave_a_server_new(tmp_path: Path) -> None:
    """Docker's and Tailscale's rules, and the policy drop Docker gives
    forwarding, are not someone's firewall (#932); an empty table of
    someone's is not either."""
    server = _new_server(tmp_path)
    _nft_ruleset(
        tmp_path,
        server,
        DOCKER_AND_TAILSCALE_RULES
        + "table inet filter {\n\tchain input {\n"
        + "\t\ttype filter hook input priority filter; policy accept;\n\t}\n}\n",
    )
    server.path("proc/net").mkdir(parents=True)
    server.path("proc/net/ip_tables_names").write_text("filter\n", encoding="utf-8")
    _stub(
        tmp_path,
        "iptables-legacy-save",
        "printf '*filter\\n:INPUT ACCEPT [0:0]\\n:DOCKER - [0:0]\\n"
        "-A FORWARD -o docker0 -j DOCKER\\n-A INPUT -j ts-input\\nCOMMIT\\n'\n",
    )

    verdict = _verdict(server)

    assert verdict.startswith("new — "), verdict


def test_legacy_rules_count_although_procfs_reports_size_zero(tmp_path: Path) -> None:
    """The kernel lists its iptables tables in /proc/net/ip_tables_names,
    which reports size 0 whatever it holds, like every procfs file: the
    check reads it instead of asking its size. Here a FIFO stands in for
    it, also size 0, with the table name for whoever reads it."""
    server = _new_server(tmp_path)
    server.path("proc/net").mkdir(parents=True)
    names = server.path("proc/net/ip_tables_names")
    os.mkfifo(names)
    assert names.stat().st_size == 0
    stop = threading.Event()

    def kernel() -> None:
        while not stop.is_set():
            fd = os.open(names, os.O_WRONLY)  # waits for a reader
            try:
                if not stop.is_set():
                    with contextlib.suppress(BrokenPipeError):
                        os.write(fd, b"filter\n")
            finally:
                os.close(fd)

    lister = threading.Thread(target=kernel, daemon=True)
    lister.start()
    _stub(
        tmp_path,
        "iptables-legacy-save",
        "printf '*filter\\n:INPUT ACCEPT [0:0]\\n"
        "-A INPUT -p tcp --dport 9100 -j ACCEPT\\nCOMMIT\\n'\n",
    )
    try:
        verdict = _verdict(server)
    finally:
        stop.set()
        # Lets a writer still waiting for a reader go.
        os.close(os.open(names, os.O_RDONLY | os.O_NONBLOCK))
        lister.join(timeout=5)

    assert verdict.startswith("already set up — "), verdict
    assert "(iptables: table filter, chain INPUT)" in verdict


@pytest.mark.parametrize(
    "broken",
    ["unreadable list", "tables without the save tool", "save fails", "ip6 save fails"],
)
def test_legacy_tables_whose_rules_cannot_be_read_are_not_sure(tmp_path: Path, broken: str) -> None:
    """A read error is not an empty firewall (#1044): a table list that
    exists but cannot be read, or listed tables whose rules cannot be read,
    leave it open whether someone's rules are in effect."""
    server = _new_server(tmp_path)
    server.path("proc/net").mkdir(parents=True)
    family = "ip6" if broken.startswith("ip6") else "ip"
    names = server.path(f"proc/net/{family}_tables_names")
    if broken == "unreadable list":
        # Stands in for a list cat cannot read (a directory: cat fails).
        names.mkdir()
    else:
        names.write_text("filter\n", encoding="utf-8")
    if broken.endswith("save fails"):
        _stub(tmp_path, f"{family}tables-legacy-save", "echo 'permission denied' >&2\nexit 1\n")

    verdict = _verdict(server)

    assert verdict.startswith("not sure — "), verdict
    assert f"{family}tables" in verdict


def test_an_nftables_ruleset_that_cannot_be_read_is_not_sure(tmp_path: Path) -> None:
    """#1091: with nftables' module loaded, a failing `nft list ruleset`
    read as an empty ruleset, and the server could pass as new without a
    firewall. A read error is not an empty firewall, as for iptables."""
    server = _new_server(tmp_path)
    server.path("sys/module/nf_tables").mkdir(parents=True)
    _stub(tmp_path, "nft", "echo 'netlink: Error: cache initialization failed' >&2\nexit 1\n")

    verdict = _verdict(server)

    assert verdict.startswith("not sure — "), verdict
    assert "nft" in verdict


def test_an_empty_or_missing_legacy_table_list_leaves_a_server_new(tmp_path: Path) -> None:
    server = _new_server(tmp_path)
    server.path("proc/net").mkdir(parents=True)
    server.path("proc/net/ip_tables_names").write_text("", encoding="utf-8")
    # No ip6 list at all, and no save tool: nothing to read.

    verdict = _verdict(server)

    assert verdict.startswith("new — "), verdict


def _docker_with_supervisor(inspect: str) -> str:
    """`docker` on a server with palaia's own hub, a container named
    palaia-addons (`docker inspect` of it prints ``inspect``) and one add-on."""
    return (
        'case "$1" in ps) printf "palaia\\npalaia-addons\\npalaia-addon-mail\\n" ;;'
        ' inspect) for name; do :; done; case "$name" in'
        f" *-addons) printf '%s' '{inspect.strip()}' ;;"
        f" *) printf '%s' '{OURS_HUB.strip()}' ;; esac ;;"
        " volume) exit 0 ;; esac\nexit 0\n"
    )


def test_a_container_named_like_the_supervisor_that_palaia_did_not_start_counts(
    tmp_path: Path,
) -> None:
    """Only palaia's own supervisor is a trace of palaia; another service of
    that name means the server runs something else (#805)."""
    server = _new_server(tmp_path)
    _stub(tmp_path, "docker", _docker_with_supervisor(FOREIGN))

    verdict = _verdict(server)

    assert verdict.startswith("already set up — "), verdict
    assert "container 'palaia-addons'" in verdict


def test_palaias_own_traces_never_count(tmp_path: Path, person_key: str) -> None:
    """A rerun of the check after palaia was installed and securing started
    elsewhere still sees a new server: palaia's containers, Docker's port
    helper, Tailscale, its setup page and its own account and firewall."""
    server = _new_server(tmp_path)
    _stub(tmp_path, "docker", _docker_with_supervisor(OURS))
    (server.fake / "ss-t").write_text(
        'LISTEN 0 4096 100.64.0.7:8420 0.0.0.0:* users:(("docker-proxy",pid=5,fd=4))\n'
        'LISTEN 0 4096 0.0.0.0:41641 0.0.0.0:* users:(("tailscaled",pid=6,fd=9))\n',
        encoding="utf-8",
    )
    server.path("etc/ssh/sshd_config.d/00-palaia-hardening.conf").write_text(
        "PasswordAuthentication no\n", encoding="utf-8"
    )
    with (server.fake / "passwd").open("a", encoding="utf-8") as passwd:
        passwd.write(f"anna:x:1001:1001::{server.path('home/anna')}:/bin/bash\n")
    server.path("etc/palaia").mkdir(parents=True)
    server.path("etc/palaia/hardening").write_text(
        "provider=ubuntu\nuser=anna\nfirewall=palaia\n", encoding="utf-8"
    )
    (server.fake / "ufw-state").write_text("active\n", encoding="utf-8")

    assert _verdict(server).startswith("new — ")


@pytest.mark.parametrize(
    ("state", "start"),
    [
        (
            "user=anna\nstage=prepared\nprepared_at=1765359000",
            "securing started and not finished (account anna); next PALAIA_HARDEN=keyonly",
        ),
        (
            "stage=prepared\nprepared_at=1765359000",
            "securing started and not finished: firewall, automatic updates and fail2ban are on,"
            " but SSH still takes passwords",
        ),
        (
            "user=anna\nstage=prepared",
            "securing started and not finished: PALAIA_HARDEN=prepare stopped before its end",
        ),
        (
            "user=anna\nstage=secured\nssh=internet",
            "secured by palaia: SSH takes keys only, and anna logs in by key, also from the"
            " internet",
        ),
        (
            "user=anna\nstage=closing\nssh=internet",
            "securing started and not finished: SSH is closed to the internet",
        ),
        (
            "user=anna\nstage=secured\nssh=tailnet",
            "secured by palaia: anna logs in by key over Tailscale only",
        ),
    ],
)
def test_a_server_palaia_secures_says_how_far_it_got(
    tmp_path: Path, state: str, start: str
) -> None:
    server = _new_server(tmp_path)
    server.path("etc/palaia").mkdir(parents=True)
    server.path("etc/palaia/hardening").write_text(
        f"provider=ubuntu\n{state}\nclosed_at=1765360000\n", encoding="utf-8"
    )
    assert _verdict(server).startswith(start), _verdict(server)


# --- the setup page's temporary firewall rule (#828) ----------------------------

#: The setup page as `ps -eo args=` lists it while it is open.
_PAGE_PROCESS = (
    "4242 python3 /opt/palaia/setup-page.py --port 8420 --hub-port 8420 --port-80 1"
    " --hostname palaia\n"
)


def _page(server: Server, open_: bool) -> None:
    """A setup page is open (its process runs) or not (a restart ended it)."""
    listed = server.fake / "ps"
    if open_:
        listed.write_text(_PAGE_PROCESS, encoding="utf-8")
    elif listed.exists():
        listed.unlink()


def _setup_rules(server: Server) -> list[str]:
    return [rule for rule in server.ufw_rules() if SETUP_RULE_NOTE in rule]


def _interrupted_page_run(server: Server) -> None:
    """A run without a key opens the page's port, then the server restarts
    while the page is open: no EXIT trap, so the rule stays."""
    _page(server, True)
    opened = server.run('open_setup_rule\necho "opened=$UFW_OPENED"\n')
    assert opened.returncode == 0, opened.stdout + opened.stderr
    assert "opened=1" in opened.stdout
    assert _setup_rules(server) == [f"8420/tcp comment '{SETUP_RULE_NOTE}'"]
    _page(server, False)


@pytest.mark.parametrize("firewall", ["palaia", "own"])
@pytest.mark.parametrize("next_run", ["with-a-key", "the-page-again", "securing-step"])
def test_a_setup_page_rule_a_restart_left_is_gone_after_the_next_run(
    tmp_path: Path, person_key: str, firewall: str, next_run: str
) -> None:
    """#828: the rule carries palaia's comment, so the next run takes it out
    whatever path it takes (a key, the page again, a securing step); every
    other rule stays."""
    if firewall == "palaia":
        server = _prepared(tmp_path, person_key)
    else:
        if next_run == "securing-step":
            pytest.skip("palaia secures only a server whose firewall it set up")
        server = _new_server(tmp_path, ufw="active")
        assert server.run("ufw allow 2222/tcp\n").returncode == 0
    before = server.ufw_rules()
    _interrupted_page_run(server)

    if next_run == "with-a-key":
        # The run's start, before any path: nothing here opens a page.
        result = server.run("drop_setup_rules\n")
    elif next_run == "the-page-again":
        result = server.run(
            'open_setup_rule\necho "during: $(ufw show added | grep -c "palaia setup page")"\n'
            'echo "opened=$UFW_OPENED"\ncleanup\n'
        )
        assert "during: 1" in result.stdout and "opened=1" in result.stdout, result.stdout
    else:
        result = _prepare(server, person_key)

    assert result.returncode == 0, result.stdout + result.stderr
    assert _setup_rules(server) == []
    assert server.ufw_rules() == before
    if firewall == "palaia":
        assert _exact(server, "internet")
    if next_run != "the-page-again":
        assert "took out port 8420/tcp, which a setup page left open" in result.stdout


def test_a_setup_page_rule_stays_while_a_page_is_open(tmp_path: Path, person_key: str) -> None:
    """Another run's page is open: its rule is that run's to take out, at
    its end; a securing step meanwhile leaves it."""
    server = _prepared(tmp_path, person_key)
    _page(server, True)
    assert server.run("open_setup_rule\n").returncode == 0

    result = server.run("drop_setup_rules\n")

    assert result.returncode == 0, result.stdout + result.stderr
    assert _setup_rules(server) == [f"8420/tcp comment '{SETUP_RULE_NOTE}'"]
    assert not [c for c in server.calls() if c.startswith("ufw delete")]


def test_a_rule_of_the_persons_own_for_the_setup_pages_port_stays(tmp_path: Path) -> None:
    """Their own 8420 rule (without palaia's comment) lets the page in
    already: no run adds, adopts or takes out anything there."""
    server = _new_server(tmp_path, ufw="active")
    assert server.run("ufw allow 8420/tcp\n").returncode == 0
    _page(server, True)

    result = server.run('open_setup_rule\necho "opened=$UFW_OPENED"\ncleanup\n')
    _page(server, False)
    after = server.run("drop_setup_rules\n")

    assert result.returncode == 0 and after.returncode == 0, result.stderr + after.stderr
    assert "opened=0" in result.stdout
    assert server.ufw_rules() == ["8420/tcp"]
    assert not [c for c in server.calls() if c.startswith("ufw delete")]


def test_close_takes_out_a_setup_page_rule_a_restart_left_and_closes(
    tmp_path: Path, person_key: str
) -> None:
    """Without it, close refused palaia's own firewall as holding rules
    palaia did not make; with it, close ends with exactly palaia's rules."""
    server = _secured(tmp_path, person_key)
    _interrupted_page_run(server)

    result = _close(server)

    assert result.returncode == 0, result.stdout + result.stderr
    assert server.ufw_rules() == [
        "in on tailscale0 comment 'palaia: your Tailscale network'",
        "41641/udp comment 'palaia: Tailscale direct connections'",
    ]
    assert "it lets in only your Tailscale network" in result.stdout


@pytest.mark.parametrize("page_open", [False, True])
def test_the_check_names_a_setup_page_rule(tmp_path: Path, page_open: bool) -> None:
    """The check changes nothing, so it says what the firewall lets in: the
    setup page's port too, while a page is open or after a restart left it."""
    fake = _server(tmp_path, ufw="Status: active\n")
    (fake / "added.txt").write_text(
        "Added user rules (see 'ufw status' for running firewall):\n"
        "ufw allow 22/tcp\n"
        f"ufw allow 8420/tcp comment '{SETUP_RULE_NOTE}'\n",
        encoding="utf-8",
    )
    _stub(
        tmp_path,
        "ufw",
        f'case "$1" in status) cat "{fake / "ufw.txt"}" ;; '
        f'show) cat "{fake / "added.txt"}" ;; esac\n'
        "exit 0\n",
    )
    if page_open:
        _stub(tmp_path, "ps", f"echo '{_PAGE_PROCESS.strip()}'\n")

    result = _sh(tmp_path, "check_report\n")

    assert result.returncode == 0, result.stderr
    line = next(x for x in result.stdout.splitlines() if "firewall (ufw)" in x)
    if page_open:
        assert "While the setup page is open it also lets in 8420/tcp" in line, line
    else:
        assert "It also still lets in 8420/tcp, left open by a setup page" in line, line
        assert "the installer's next run takes that out" in line, line


def test_every_run_and_every_securing_step_looks_for_a_setup_page_rule() -> None:
    """The run's start takes a leftover out before any path (a key, a server
    on its tailnet, an update), outside any condition; the page's path opens
    the port through open_setup_rule; every securing step starts with it."""
    text = SCRIPT.read_text(encoding="utf-8")
    main = text.split("\nadopt_installed_ports\n", 1)[1].split("\nkeep_cloud_choice\n", 1)[0]
    assert "\ndrop_setup_rules </dev/null" in main, main
    assert "\n        free_setup_port\n        open_setup_rule\n" in text
    step = _function("harden_step")
    assert step.index("drop_setup_rules") < step.index("case")


# --- what palaia's own firewall holds beyond palaia's rules (#858) ------------

#: A rule someone added on a secured server, as the stand-in keeps it.
_OWN_RULE = "8420/tcp comment 'my own dashboard rule'"
#: How the check and prepare name it.
_OWN_RULE_NAMED = "the rule \"allow 8420/tcp comment 'my own dashboard rule'\""
_BEYOND = "Beyond that it holds what palaia did not set up and leaves as it is: "


def _check_firewall(server: Server) -> str:
    result = server.run("check_firewall\n")
    assert result.returncode == 0, result.stdout + result.stderr
    return result.stdout.strip()


def _prepare_firewall(result: subprocess.CompletedProcess[str]) -> str:
    assert result.returncode == 0, result.stdout + result.stderr
    return next(x for x in result.stdout.splitlines() if x.startswith("palaia: firewall: on"))


def test_a_rule_someone_added_to_palaias_firewall_is_named_and_stays(
    tmp_path: Path, person_key: str
) -> None:
    """#858: the check and prepare run again said the firewall lets in only
    palaia's rules; both name the rule someone added, and it stays."""
    server = _secured(tmp_path, person_key)
    assert server.run("ufw allow 8420/tcp comment 'my own dashboard rule'\n").returncode == 0
    assert _OWN_RULE in server.ufw_rules()

    line = _check_firewall(server)
    prepared = _prepare_firewall(_prepare(server, person_key))

    assert line == (
        "palaia check: firewall (ufw): on, palaia's own: it lets in the Tailscale network,"
        f" Tailscale's port 41641/udp and SSH. {_BEYOND}{_OWN_RULE_NAMED}."
    ), line
    assert prepared == (
        "palaia: firewall: on; it lets in your Tailscale network, Tailscale's port 41641/udp"
        f" and SSH. {_BEYOND}{_OWN_RULE_NAMED}."
    ), prepared
    assert _OWN_RULE in server.ufw_rules()
    assert not [c for c in server.calls() if c.startswith("ufw delete")]


def test_the_check_names_a_rule_added_after_close(tmp_path: Path, person_key: str) -> None:
    """Closed to the internet (no SSH rule of palaia's any more), a rule
    added since is named all the same."""
    server = _secured(tmp_path, person_key)
    closed = _close(server)
    assert closed.returncode == 0, closed.stdout + closed.stderr
    assert server.run("ufw allow 8420/tcp comment 'my own dashboard rule'\n").returncode == 0

    line = _check_firewall(server)

    assert line == (
        "palaia check: firewall (ufw): on, palaia's own: it lets in the Tailscale network,"
        f" Tailscale's port 41641/udp. {_BEYOND}{_OWN_RULE_NAMED}."
    ), line


def test_a_default_that_lets_in_and_changed_rule_files_are_named(
    tmp_path: Path, person_key: str
) -> None:
    """Besides a rule: ufw's default for what comes in set to allow, and a
    rule file changed from how ufw ships it, which close refuses too."""
    server = _secured(tmp_path, person_key)
    (server.fake / "ufw-incoming").write_text("allow\n", encoding="utf-8")
    before = server.path("etc/ufw/before.rules")
    before.write_text(
        before.read_text("utf-8") + "-A ufw-before-input -p tcp --dport 8420 -j ACCEPT\n",
        encoding="utf-8",
    )

    line = _check_firewall(server)

    assert line.endswith(
        f"and SSH. {_BEYOND}a default that lets in what no rule turns away;"
        " rule files changed from how ufw ships them (before.rules)."
    ), line


def test_palaias_own_rules_and_a_setup_page_rule_are_not_named_as_someone_elses(
    tmp_path: Path, person_key: str
) -> None:
    """Only palaia's rules: the lines say nothing more. A setup page rule a
    restart left is named once, as the page's (#828), and prepare takes it
    out."""
    server = _secured(tmp_path, person_key)
    plain = _check_firewall(server)
    _interrupted_page_run(server)
    with_page = _check_firewall(server)
    prepared = _prepare_firewall(_prepare(server, person_key))

    assert plain.endswith("Tailscale's port 41641/udp and SSH."), plain
    assert "left open by a setup page" in with_page and _BEYOND not in with_page, with_page
    assert prepared.endswith("Tailscale's port 41641/udp and SSH."), prepared
    assert not _setup_rules(server)


# ------------------------------------- SPEC-707: a fresh start, step by step


def _whole_backups(backups: Path) -> list[str]:
    """The finished backups (never a ``.writing-*`` folder); each must hold
    palaia's data whole, or the test fails."""
    if not backups.exists():
        return []
    found = []
    for path in sorted(backups.iterdir()):
        if not path.name.startswith("palaia-backup-"):
            continue
        with tarfile.open(path, "r:gz") as tar:
            note = tar.extractfile("vaults/main/projects/control.md")
            assert note is not None and note.read() == b"# control\n", path.name
            assert "secrets.sqlite3" in tar.getnames(), path.name
        found.append(path.name)
    return found


def _fresh_steps(tmp_path: Path) -> list[str]:
    tmp_path.mkdir()
    _fresh(tmp_path)
    return (tmp_path / "fake" / "steps.log").read_text(encoding="utf-8").splitlines()


@pytest.mark.parametrize("mode", ["error", "process-end"])
def test_a_fresh_start_failed_or_cut_off_at_any_step_loses_nothing(
    tmp_path: Path, mode: str
) -> None:
    """SPEC-707 for the installer's fresh start (#983, #984, #985): each
    step that changes something — stopping palaia, making the backup
    folder, writing, checking and publishing the backup, syncing, removing
    the container and the data — fails in turn, with an error or as the end
    of the installer's process (killed, no clean-up). Then:

    * palaia's data is still there, or a whole backup of it is;
    * a failure the installer reported leaves palaia running again, unless
      its data was already safe in a backup and its container gone; one it
      did not report (a clean-up step) leaves the fresh start done;
    * running the installer again finishes the fresh start, with a whole
      backup and nothing else left in the backup folder.
    """
    steps = _fresh_steps(tmp_path / "count")
    assert {"docker stop", "docker run", "ln", "sync", "docker volume rm"} <= set(steps)
    for index, step in enumerate(steps, start=1):
        root = tmp_path / f"{index}"
        fake = root / "fake"
        fake.mkdir(parents=True)
        (fake / "fail-at").write_text(f"{index}\n", encoding="utf-8")
        if mode == "process-end":
            (fake / "fail-ends").touch()
        result, backups = _fresh(root)
        label = f"{mode} at step {index} ({step})"
        kept = (fake / "volume-palaia_home").exists()
        whole = _whole_backups(backups)
        if result.returncode == 0:
            # Not reported (a clean-up step): then the fresh start is done.
            assert not kept and whole, f"{label}: an unreported failure left {kept=}"
        assert kept or whole, f"{label}: the data was deleted without a whole backup"
        if mode == "error" and kept and step != "docker start":
            running = (fake / "state.txt").exists() and (fake / "state.txt").read_text(
                encoding="utf-8"
            ).startswith("running")
            container_gone = not (fake / "state.txt").exists()
            assert running or (container_gone and whole), f"{label}: palaia was left stopped"
        # The installer again, nothing failing now.
        (fake / "fail-at").unlink()
        again = _run_fresh(root, backups)
        assert again.returncode == 0, f"{label}, then again: {again.stderr}"
        assert not (fake / "volume-palaia_home").exists(), f"{label}, then again: data kept"
        assert _whole_backups(backups), f"{label}, then again: no whole backup"
        left = [p for p in _left_in(backups) if not p.startswith("palaia-backup-")]
        assert left == [], f"{label}, then again: left {left}"


@pytest.mark.parametrize("previous", ["", "sha256:before"])
def test_old_images_go_only_after_an_update(tmp_path: Path, previous: str) -> None:
    """Issue #1397: a first install has no image to go back to, and deletes none."""
    _stub(tmp_path, "python3", f'cat >/dev/null; printf "%s\\n" "$*" >> "{tmp_path}/python.log"')
    result = _run(
        "updater_source() { echo program; }\n"
        + _function("remove_old_images")
        + "remove_old_images",
        {"PREVIOUS_IMAGE": previous, "CONTAINER_NAME": "palaia", "SUDO": ""},
        tmp_path,
    )
    assert result.returncode == 0, result.stderr
    log = tmp_path / "python.log"
    assert log.exists() == bool(previous)
    if previous:
        assert log.read_text() == (
            "-I - remove-old-images --container palaia --previous sha256:before\n"
        )
    # Only once the new palaia and its add-ons answer.
    text = SCRIPT.read_text(encoding="utf-8")
    assert text.index("\nif ! addons_ready;") < text.index("\nremove_old_images\n")
