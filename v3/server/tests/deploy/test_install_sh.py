"""``v3/deploy/install.sh`` (``get.palaia.ai/docker``): which network it picks.

On Linux the container runs on the host network so ``palaia.local`` reaches
the other devices (issue #619), with the cloud entry kept on loopback; on
Docker Desktop, whose containers live in a virtual machine, it publishes the
port instead. Runs the real script against a stand-in ``docker`` that
records what it was asked to do.
"""

from __future__ import annotations

import subprocess
import textwrap
from pathlib import Path

import pytest

INSTALL_SH = Path(__file__).resolve().parents[3] / "deploy" / "install.sh"


def _run_all(
    tmp_path: Path, operating_system: str, existing: str = "", taken: str = "", **env: str
) -> tuple[list[list[str]], subprocess.CompletedProcess[str]]:
    """Run install.sh; return each ``docker run`` it made (argv lists) and the result."""
    bin_dir = tmp_path / "bin"
    bin_dir.mkdir()
    record = tmp_path / "run-args"
    fake = bin_dir / "docker"
    fake.write_text(
        textwrap.dedent(
            f"""\
            #!/bin/sh
            case "$1" in
              info) [ "$2" = "--format" ] && echo "{operating_system}"; exit 0 ;;
              pull) exit 0 ;;
              inspect) [ "$2" = "{existing}" ] && exit 0; exit 1 ;;
              run) shift
                   if [ "$1" = "--rm" ]; then
                     [ "$3" != "{taken}" ] && exit 0
                     echo "port is already allocated" >&2; exit 125
                   fi
                   for arg in "$@"; do echo "$arg"; done >> "{record}"
                   echo "--END--" >> "{record}"; exit 0 ;;
            esac
            exit 1
            """
        ),
        encoding="utf-8",
    )
    fake.chmod(0o755)
    result = subprocess.run(  # noqa: S603 - fixed argv
        ["bash", str(INSTALL_SH)],  # noqa: S607
        env={"PATH": f"{bin_dir}:/usr/bin:/bin", "HOME": str(tmp_path), **env},
        capture_output=True,
        text=True,
        timeout=30,
        check=False,
    )
    runs: list[list[str]] = []
    if record.exists():
        current: list[str] = []
        for line in record.read_text(encoding="utf-8").splitlines():
            if line == "--END--":
                runs.append(current)
                current = []
            else:
                current.append(line)
    return runs, result


def _run(tmp_path: Path, operating_system: str, **env: str) -> tuple[list[str], str]:
    """The hub's ``docker run`` arguments (the first one) and the script's output."""
    runs, result = _run_all(tmp_path, operating_system, **env)
    assert result.returncode == 0, result.stdout + result.stderr
    return runs[0], result.stdout


def test_linux_runs_on_the_host_network_with_the_cloud_entry_on_loopback(tmp_path: Path) -> None:
    args, out = _run(tmp_path, "Ubuntu 24.04.3 LTS")
    assert args[args.index("--network") + 1] == "host"
    assert "PALAIA_CLOUD_BIND=127.0.0.1" in args
    assert "-p" not in args
    assert "http://palaia.local:8420/" in out


@pytest.mark.parametrize("name", ["Docker Desktop", "docker desktop for linux"])
def test_docker_desktop_publishes_the_port_instead(tmp_path: Path, name: str) -> None:
    args, out = _run(tmp_path, name)
    assert args[args.index("-p") + 1] == "8420:8420"
    # The cloud entry, for a tunnel on this computer only (#1395).
    assert "127.0.0.1:8422:8422" in args
    assert "PALAIA_CLOUD_HOST_PORT=8422" in args
    assert "--network" not in args
    assert not any(arg.startswith("PALAIA_CLOUD_BIND") for arg in args)
    assert "http://localhost:8420/" in out
    assert "http://palaia.local" not in out


def test_another_port_on_the_host_network_moves_the_hub_itself(tmp_path: Path) -> None:
    args, out = _run(tmp_path, "Debian GNU/Linux 13", PALAIA_INSTALL_PORT="9420")
    assert "PUBLIC_PORT=9420" in args
    assert "http://palaia.local:9420/" in out


def test_both_networks_keep_the_hardening_flags(tmp_path: Path) -> None:
    for name, sub in (("Ubuntu 24.04.3 LTS", "linux"), ("Docker Desktop", "desktop")):
        workdir = tmp_path / sub
        workdir.mkdir()
        args, _ = _run(workdir, name)
        joined = " ".join(args)
        for flag in (
            "--restart unless-stopped",
            "--security-opt no-new-privileges:true",
            "--cap-drop ALL",
            "--read-only",
            "--tmpfs /tmp",
            "--tmpfs /run",
        ):
            assert flag in joined, (name, flag)


def _flag_values(args: list[str], flag: str) -> list[str]:
    return [args[i + 1] for i, arg in enumerate(args) if arg == flag]


@pytest.mark.parametrize("name", ["Ubuntu 24.04.3 LTS", "Docker Desktop"])
def test_the_hub_says_it_was_started_with_the_docker_commands(tmp_path: Path, name: str) -> None:
    """#822: this script runs the documented `docker run` pair, so the hub
    hands out those commands when an update is due. PALAIA_INSTALL, never
    PALAIA_DEPLOYMENT, which palaia 3.0.0-rc15 and older refuse."""
    runs, result = _run_all(tmp_path, name)
    assert result.returncode == 0, result.stdout + result.stderr
    hub, sup = runs
    assert "PALAIA_INSTALL=docker" in _flag_values(hub, "-e")
    assert not any("PALAIA_INSTALL" in arg or "PALAIA_DEPLOYMENT" in arg for arg in sup)
    assert not any("PALAIA_DEPLOYMENT" in arg for arg in hub)


@pytest.mark.parametrize(
    "option",
    [
        {"PALAIA_CONTAINER_NAME": "hub"},
        {"PALAIA_INSTALL_PORT": "9420"},
        {"PALAIA_VOLUME": "my_palaia"},
        {"PALAIA_IMAGE": "registry.example/palaia:beta"},
    ],
)
def test_with_other_names_the_hub_is_not_told_the_documented_commands(
    tmp_path: Path, option: dict[str, str]
) -> None:
    """#822: the dashboard's commands for a `docker` install start a hub
    named palaia on port 8420 with the palaia_home volume; another name,
    port, volume or image would make them start a different palaia, so the
    hub links the update guide instead."""
    runs, result = _run_all(tmp_path, "Ubuntu 24.04.3 LTS", **option)
    assert result.returncode == 0, result.stdout + result.stderr
    hub, _sup = runs
    assert not any("PALAIA_INSTALL" in arg for arg in hub)


@pytest.mark.parametrize("name", ["Ubuntu 24.04.3 LTS", "Docker Desktop"])
def test_the_add_on_supervisor_starts_with_get_palaia_shs_flags(tmp_path: Path, name: str) -> None:
    runs, result = _run_all(tmp_path, name)
    assert result.returncode == 0, result.stdout + result.stderr
    assert len(runs) == 2, runs
    hub, sup = runs
    assert hub[hub.index("--name") + 1] == "palaia"
    assert sup[sup.index("--name") + 1] == "palaia-addons"
    assert sup[sup.index("--entrypoint") + 1] == "palaia"
    assert sup[sup.index("--user") + 1] == "0:0"
    assert sup[sup.index("--network") + 1] == "none"
    assert sup[-1] == "supervisor"
    assert sup[-2] == hub[-1]  # the same image as the hub
    assert "PALAIA_HUB_CONTAINER=palaia" in sup
    assert "--restart" in sup and "unless-stopped" in sup
    assert "no-new-privileges:true" in _flag_values(sup, "--security-opt")
    assert _flag_values(sup, "--cap-drop") == ["ALL"]
    assert _flag_values(sup, "--cap-add") == ["CHOWN"]
    assert "--read-only" in sup
    assert _flag_values(sup, "--tmpfs") == ["/tmp"]  # noqa: S108 - a container path
    mounts = _flag_values(sup, "-v")
    assert "/var/run/docker.sock:/var/run/docker.sock" in mounts
    assert "palaia_addons_control:/run/palaia-addons" in mounts


@pytest.mark.parametrize("name", ["Ubuntu 24.04.3 LTS", "Docker Desktop"])
def test_the_hub_shares_only_the_control_volume_and_never_the_docker_socket(
    tmp_path: Path, name: str
) -> None:
    runs, result = _run_all(tmp_path, name)
    assert result.returncode == 0, result.stdout + result.stderr
    hub = runs[0]
    mounts = _flag_values(hub, "-v")
    assert "palaia_addons_control:/run/palaia-addons" in mounts
    assert not any("docker.sock" in arg for arg in hub)


def test_the_volume_and_container_names_follow_the_container_name(tmp_path: Path) -> None:
    runs, result = _run_all(tmp_path, "Ubuntu 24.04.3 LTS", PALAIA_CONTAINER_NAME="notes")
    assert result.returncode == 0, result.stdout + result.stderr
    hub, sup = runs
    assert "notes_addons_control:/run/palaia-addons" in _flag_values(hub, "-v")
    assert "notes_addons_control:/run/palaia-addons" in _flag_values(sup, "-v")
    assert sup[sup.index("--name") + 1] == "notes-addons"
    assert "PALAIA_HUB_CONTAINER=notes" in sup


def test_an_existing_supervisor_container_stops_the_install_before_anything_starts(
    tmp_path: Path,
) -> None:
    runs, result = _run_all(tmp_path, "Ubuntu 24.04.3 LTS", existing="palaia-addons")
    assert result.returncode != 0
    assert "palaia-addons" in result.stdout + result.stderr
    assert runs == []


@pytest.mark.parametrize(
    ("taken", "option"),
    [("8420:8420", "PALAIA_INSTALL_PORT"), ("127.0.0.1:8422:8422", "PALAIA_CLOUD_PORT")],
)
def test_docker_desktop_checks_the_ports_before_anything_starts(
    tmp_path: Path, taken: str, option: str
) -> None:
    """Issue #1431: the hub failed to start and left its container behind."""
    runs, result = _run_all(tmp_path, "Docker Desktop", taken=taken)
    assert result.returncode != 0
    assert "port is already allocated" in result.stderr
    assert option in result.stderr
    assert runs == []


def test_a_second_palaia_on_docker_desktop_gets_its_own_cloud_port(tmp_path: Path) -> None:
    runs, result = _run_all(
        tmp_path, "Docker Desktop", taken="127.0.0.1:8422:8422", PALAIA_CLOUD_PORT="8432"
    )
    assert result.returncode == 0, result.stdout + result.stderr
    hub = runs[0]
    assert _flag_values(hub, "-p") == ["8420:8420", "127.0.0.1:8432:8422"]
    assert "PALAIA_CLOUD_HOST_PORT=8432" in hub
    # Not the documented commands any more, which would open 8422.
    assert not any("PALAIA_INSTALL" in arg for arg in hub)


def test_a_second_palaia_on_the_host_network_gets_its_own_internal_port(tmp_path: Path) -> None:
    """Every port of the hub is the computer's own there."""
    (tmp_path / "linux").mkdir()
    (tmp_path / "desktop").mkdir()
    args, _ = _run(tmp_path / "linux", "Debian GNU/Linux 13", PALAIA_HUB_PORT="8431")
    assert "PALAIA_PORT=8431" in args
    # Not the documented commands any more, which would take 8421.
    assert not any("PALAIA_INSTALL" in arg for arg in args)
    args, _ = _run(tmp_path / "desktop", "Docker Desktop", PALAIA_HUB_PORT="8431")
    assert not any("PALAIA_PORT" in arg for arg in args)


def test_another_cloud_port_on_the_host_network_stays_on_loopback(tmp_path: Path) -> None:
    args, _ = _run(tmp_path, "Debian GNU/Linux 13", PALAIA_CLOUD_PORT="8432")
    assert "CLOUD_PORT=8432" in args
    assert "PALAIA_CLOUD_HOST_PORT=8432" in args
    assert "PALAIA_CLOUD_BIND=127.0.0.1" in args
