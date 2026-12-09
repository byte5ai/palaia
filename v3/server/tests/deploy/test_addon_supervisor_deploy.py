"""ADR-008 Decision 6: every install path runs the add-on supervisor.

The one-liner, compose, the Pi image and the CasaOS, Runtipi, TrueNAS and
Umbrel packages each start the supervisor next to the hub, with the same
posture: root without capabilities except CHOWN, no network, read-only,
the docker socket (on Umbrel, the socket of the app's own Docker daemon)
and the control folder it shares with the hub. The hub never gets a docker
socket. A package that drops the supervisor, mounts the socket into the hub
or loosens the posture turns these red.
"""

from __future__ import annotations

import re
from pathlib import Path
from typing import Any

import pytest
import yaml

DEPLOY = Path(__file__).resolve().parents[3] / "deploy"
STORES = DEPLOY / "stores"
CONTROL_DIR = "/run/palaia-addons"
HOST_SOCKET = "/var/run/docker.sock"


def _render_truenas() -> dict[str, Any]:
    """The TrueNAS Jinja2 template with every expression replaced by a
    placeholder: it uses no control flow, so the rest is the compose file."""
    text = STORES / "truenas" / "community" / "palaia" / "templates" / "docker-compose.yaml"
    source = text.read_text(encoding="utf-8")
    assert "{%" not in source, "the template grew control flow; render it properly here"
    source = re.sub(r"\{#.*?#\}", "", source, flags=re.S)
    source = re.sub(r"\{\{.*?\}\}", "rendered", source)
    rendered: dict[str, Any] = yaml.safe_load(source)
    return rendered


def _load(path: Path) -> dict[str, Any]:
    data: dict[str, Any] = yaml.safe_load(path.read_text(encoding="utf-8"))
    return data


#: name -> (compose services, the supervisor's service name)
COMPOSE_PATHS: dict[str, tuple[dict[str, Any], str]] = {
    "compose": (_load(DEPLOY / "docker-compose.yml")["services"], "addons"),
    "casaos": (_load(STORES / "casaos" / "docker-compose.yml")["services"], "addons"),
    "runtipi": (
        _load(STORES / "runtipi" / "apps" / "palaia" / "docker-compose.yml")["services"],
        "addons",
    ),
    "truenas": (_render_truenas()["services"], "addons"),
    "umbrel": (_load(STORES / "umbrel" / "docker-compose.yml")["services"], "addons"),
}


def _mounts(service: dict[str, Any]) -> list[tuple[str, str]]:
    """(source, target) of every volume entry, short or long syntax."""
    mounts = []
    for volume in service.get("volumes") or []:
        if isinstance(volume, str):
            source, target = volume.split(":")[:2]
        else:
            source, target = str(volume.get("source", "")), str(volume["target"])
        mounts.append((source, target))
    return mounts


def _env(service: dict[str, Any]) -> dict[str, str]:
    environment = service.get("environment") or {}
    if isinstance(environment, list):
        return dict(item.split("=", 1) for item in environment)
    return {str(k): str(v) for k, v in environment.items()}


@pytest.mark.parametrize("path", sorted(COMPOSE_PATHS))
def test_the_supervisor_runs_with_the_fixed_posture(path: str) -> None:
    services, name = COMPOSE_PATHS[path]
    supervisor = services[name]
    assert supervisor["entrypoint"] == ["palaia", "supervisor"]
    # The image's home folder is closed to root without capabilities, and
    # importing fastmcp reads `.env` from the working directory.
    assert supervisor["working_dir"] == "/"
    assert supervisor["image"].startswith(("ghcr.io/byte5ai/palaia:", "rendered"))
    assert supervisor["user"] == "0:0"
    assert supervisor["network_mode"] == "none"
    assert supervisor["cap_drop"] == ["ALL"]
    assert supervisor["cap_add"] == ["CHOWN"]
    assert supervisor["read_only"] is True
    assert "no-new-privileges:true" in supervisor["security_opt"]
    assert "privileged" not in supervisor


@pytest.mark.parametrize("path", sorted(COMPOSE_PATHS))
def test_the_hub_shares_the_control_folder_and_never_gets_a_docker_socket(path: str) -> None:
    services, name = COMPOSE_PATHS[path]
    hub_sources = {source for source, target in _mounts(services["hub"]) if target == CONTROL_DIR}
    supervisor_sources = {
        source for source, target in _mounts(services[name]) if target == CONTROL_DIR
    }
    assert hub_sources and hub_sources == supervisor_sources
    for service_name, service in services.items():
        if service_name == name:
            continue
        for source, target in _mounts(service):
            assert "docker.sock" not in source and "docker.sock" not in target, service_name


@pytest.mark.parametrize("path", ["compose", "casaos", "runtipi", "truenas"])
def test_host_socket_paths_join_the_named_hub(path: str) -> None:
    services, name = COMPOSE_PATHS[path]
    supervisor = services[name]
    assert (HOST_SOCKET, HOST_SOCKET) in _mounts(supervisor)
    hub_name = services["hub"].get("container_name")
    assert hub_name and _env(supervisor)["PALAIA_HUB_CONTAINER"] == hub_name


def test_umbrel_runs_add_ons_on_its_own_daemon_in_the_hubs_network() -> None:
    services, name = COMPOSE_PATHS["umbrel"]
    supervisor = services[name]
    # Umbrel's linter refuses the host socket (access.docker_socket).
    for service in services.values():
        assert all(HOST_SOCKET not in source for source, _ in _mounts(service))
    env = _env(supervisor)
    assert env["PALAIA_HUB_NETWORK"] == "host" and "PALAIA_HUB_CONTAINER" not in env
    socket_dir = env["DOCKER_HOST"].removeprefix("unix://").rsplit("/", 1)[0]
    daemon = services["docker"]
    daemon_socket_dirs = {s for s, t in _mounts(daemon) if t == socket_dir}
    assert daemon_socket_dirs and daemon_socket_dirs == {
        s for s, t in _mounts(supervisor) if t == socket_dir
    }
    assert f"--host={env['DOCKER_HOST']}" in daemon["command"]
    assert not any("tcp://" in str(arg) for arg in daemon["command"])
    # The hub and the daemon share one namespace, owned by neither.
    assert services["hub"]["network_mode"] == daemon["network_mode"] == "service:netns"
    assert (
        _load(STORES / "umbrel" / "docker-compose.yml")["services"]["app_proxy"]["environment"][
            "APP_HOST"
        ]
        == "palaia_netns_1"
    )
    assert re.fullmatch(r"docker:[\d.]+-dind@sha256:[0-9a-f]{64}", daemon["image"])


def test_the_one_liner_starts_the_supervisor_with_the_fixed_posture() -> None:
    text = (DEPLOY / "get-palaia.sh").read_text(encoding="utf-8")
    body = text[text.index("run_addons()") :]
    body = body[: body.index("\n}\n")]
    for flag in (
        "--entrypoint palaia",
        "--workdir /",
        "--user 0:0",
        "--network none",
        "--cap-drop ALL",
        "--cap-add CHOWN",
        "--read-only",
        "--security-opt no-new-privileges:true",
        f"/var/run/docker.sock:{HOST_SOCKET}",
        f"${{CONTROL_VOLUME}}:{CONTROL_DIR}",
    ):
        assert flag in body, flag
    assert re.search(r'"\$\{IMAGE\}"\s+supervisor', body)
    hub = text[text.index("run_hub()") :]
    hub = hub[: hub.index("\n}\n")]
    assert f"${{CONTROL_VOLUME}}:{CONTROL_DIR}" in hub
    assert "docker.sock" not in hub


def test_the_pi_image_starts_the_supervisor_with_the_fixed_posture() -> None:
    units = DEPLOY / "pi-image" / "systemd"
    unit = (units / "palaia-addons.service").read_text(encoding="utf-8")
    for flag in (
        "--entrypoint palaia",
        "--workdir /",
        "--user 0:0",
        "--network none",
        "--cap-drop ALL",
        "--cap-add CHOWN",
        "--read-only",
        "--security-opt no-new-privileges:true",
        f"-v /var/run/docker.sock:{HOST_SOCKET}",
        f"-v palaia_addons_control:{CONTROL_DIR}",
    ):
        assert flag in unit, flag
    hub = (units / "palaia.service").read_text(encoding="utf-8")
    assert f"-v palaia_addons_control:{CONTROL_DIR}" in hub
    assert "docker.sock" not in hub
    build = (DEPLOY / "pi-image" / "build.sh").read_text(encoding="utf-8")
    assert "palaia-addons.service" in build
