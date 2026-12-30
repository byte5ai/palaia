"""The network route on the supervisor's side (SPEC-709, ADR-008 amendment).

Routed add-ons and script steps lose the egress network and get the route
gateway on their own internal network as their only way out; the gateway
itself runs from the supervisor's own image under a fixed posture.
"""

from __future__ import annotations

import asyncio
import json
from pathlib import Path
from typing import Any

import httpx
import pytest
from fastapi import FastAPI
from pydantic import ValidationError

from palaia_hub.i18n import use_locale
from palaia_hub.market.supervisor_client import (
    SupervisorClient,
    SupervisorRequestError,
)
from palaia_hub.netroute.common import (
    GATEWAY_ALIAS,
    GATEWAY_CONFIG_ENV,
    GATEWAY_CONTAINER,
    GATEWAY_NETWORK,
    GATEWAY_VOLUME,
)
from palaia_hub.supervisor.api import build_supervisor_app
from palaia_hub.supervisor.docker_api import DockerEngine
from palaia_hub.supervisor.policy import (
    EGRESS_NETWORK,
    GATEWAY_MAX_CONFIG,
    JOB_NETWORK_LABEL,
    MANAGED_LABEL,
    MANAGED_VALUE,
    ROUTE_LABEL,
    SPEC_LABEL,
    AddonSpec,
    JobSpec,
    PolicyError,
    container_create_body,
    gateway_config_hash,
    gateway_config_json,
    job_container_create_body,
    labels,
    route_gateway_create_body,
)
from palaia_hub.supervisor.server import SupervisorSettings
from palaia_hub.supervisor.service import AddonSupervisor, own_container_ids

from .conftest import FakeDocker

pytestmark = pytest.mark.anyio

DIGEST = "sha256:" + "b" * 64
IMAGE = f"ghcr.io/byte5ai/palaia-browser:0.2.0@{DIGEST}"
JOB_IMAGE = f"python:3.13-alpine@sha256:{'c' * 64}"
OWN_ID = "a" * 64
OWN_IMAGE = "sha256:" + "e" * 64
ROUTE_ENV = {"HTTPS_PROXY": "http://addon-browser:pw@palaia-route:3128", "NO_PROXY": "localhost"}
CONFIG = {"version": 1, "key": "0" * 64, "proxy": None, "tailscale": None, "routes": {}}
TOKEN = "t0ken"


def _spec(**overrides: Any) -> AddonSpec:
    fields: dict[str, Any] = {"image": IMAGE, "port": 8931, "web_port": 6080, "network": True}
    fields.update(overrides)
    return AddonSpec.model_validate(fields)


def _routed(env: dict[str, str] | None = None, **overrides: Any) -> AddonSpec:
    return _spec(route={"env": env if env is not None else ROUTE_ENV}, **overrides)


def _add_self(fake: FakeDocker) -> None:
    """The supervisor's own container, as the daemon knows it."""
    fake.containers["palaia-addons"] = {
        "Id": OWN_ID,
        "Name": "/palaia-addons",
        "Image": OWN_IMAGE,
        "Config": {"Labels": {}, "Image": "ghcr.io/byte5ai/palaia:stable"},
        "HostConfig": {"NetworkMode": "none"},
        "State": {"Status": "running", "Running": True},
        "NetworkSettings": {"Networks": {}},
    }


async def _supervisor(
    engine: DockerEngine, fake: FakeDocker, *, hub: str | None = None, **kwargs: Any
) -> AddonSupervisor:
    if hub is not None:
        fake.add_hub(mode=hub)
    _add_self(fake)
    kwargs.setdefault("own_ids", lambda: [OWN_ID])
    supervisor = AddonSupervisor(engine, hub_container="palaia" if hub else None, **kwargs)
    await supervisor.start()
    return supervisor


def _networks(fake: FakeDocker, name: str) -> dict[str, Any]:
    networks: dict[str, Any] = fake.containers[name]["NetworkSettings"]["Networks"]
    return networks


# ------------------------------------------------------------------ policy


def test_the_fingerprint_of_a_spec_without_a_route_is_what_it_always_was() -> None:
    """Records store the fingerprint as the approved identity: a spec without
    a route must hash exactly as before SPEC-709."""
    spec = AddonSpec(image="a/b@sha256:" + "1" * 64, port=1)
    assert spec.fingerprint() == "229d0910ca5c8092e766476459b4c26d"


def test_the_route_is_outside_the_fingerprint_and_has_its_own_label() -> None:
    plain, routed = _spec(), _routed()
    assert routed.fingerprint() == plain.fingerprint()
    assert ROUTE_LABEL not in labels("browser", spec=plain)
    assert labels("browser", spec=routed)[ROUTE_LABEL] == routed.route_fingerprint()
    other = _routed({"HTTPS_PROXY": "http://other@palaia-route:3128"})
    assert other.route_fingerprint() != routed.route_fingerprint()


def test_a_route_needs_the_network_permission_and_valid_names() -> None:
    with pytest.raises(ValidationError):
        _routed(network=False)
    with pytest.raises(ValidationError):
        _routed({"bad name": "x"})
    with pytest.raises(ValidationError):
        _routed({"A": "x\x00"})


def test_the_route_environment_comes_on_top_of_the_add_on_s_own() -> None:
    body = container_create_body(
        "browser",
        AddonSpec(
            image=IMAGE,
            port=8931,
            network=True,
            env={"HTTPS_PROXY": "http://mine", "REGION": "eu"},
            route={"env": {"HTTPS_PROXY": "http://gw"}},
        ),
    )
    assert body["Env"] == ["HTTPS_PROXY=http://gw", "REGION=eu"]


def test_the_gateway_body_has_the_add_on_posture() -> None:
    config_json = gateway_config_json(CONFIG)
    body = route_gateway_create_body(OWN_IMAGE, config_json)
    host = body["HostConfig"]
    assert body["Image"] == OWN_IMAGE
    assert body["Entrypoint"] == ["palaia", "route-gateway"]
    assert body["User"] == "1000:1000"
    assert body["Env"] == [f"{GATEWAY_CONFIG_ENV}={config_json}"]
    assert host["Privileged"] is False
    assert host["CapDrop"] == ["ALL"] and host["CapAdd"] == []
    assert host["SecurityOpt"] == ["no-new-privileges:true"]
    assert host["ReadonlyRootfs"] is True
    assert "/tmp" in host["Tmpfs"]
    assert host["Memory"] == 256 * 1024 * 1024 and host["PidsLimit"] == 128
    assert host["Init"] is True
    assert host["RestartPolicy"] == {"Name": "unless-stopped"}
    assert host["PortBindings"] == {} and host["PublishAllPorts"] is False
    assert host["Binds"] == [] and host["Devices"] == []
    assert host["Mounts"] == [
        {"Type": "volume", "Source": GATEWAY_VOLUME, "Target": "/data", "ReadOnly": False}
    ]
    assert host["NetworkMode"] == GATEWAY_NETWORK
    assert body["Labels"][MANAGED_LABEL] == MANAGED_VALUE
    # The configuration carries credentials: only its hash is a label.
    assert config_json not in json.dumps(body["Labels"])


def test_the_gateway_has_its_own_health_check() -> None:
    """#1259: the image's check asks the hub's port, so Docker called every
    working gateway unhealthy."""
    check = route_gateway_create_body(OWN_IMAGE, gateway_config_json(CONFIG))["Healthcheck"]
    assert check["Test"][:2] == ["CMD", "curl"]
    # The gateway's port; without --fail, so its 401 without a token passes.
    assert check["Test"][-1] == "http://127.0.0.1:3128/status"
    assert not any(arg.startswith("-") and "f" in arg for arg in check["Test"])
    assert check["Interval"] >= 10**9 and check["Timeout"] >= 10**9


def test_the_gateway_configuration_is_a_bounded_object() -> None:
    with pytest.raises(PolicyError):
        gateway_config_json({"blob": "x" * GATEWAY_MAX_CONFIG})
    with pytest.raises(PolicyError):
        gateway_config_json(["not", "an", "object"])  # type: ignore[arg-type]


def test_a_routed_job_runs_on_its_own_network_with_the_route_env() -> None:
    with pytest.raises(ValidationError):
        JobSpec(image=JOB_IMAGE, script="x", route={"env": {"A": "b"}})
    with pytest.raises(ValidationError):
        JobSpec(image=JOB_IMAGE, script="x", network=True, route={"env": {"PALAIA_SCRIPT": "b"}})
    spec = JobSpec(image=JOB_IMAGE, script="x", network=True, route={"env": ROUTE_ENV})
    with pytest.raises(PolicyError):
        job_container_create_body("agent-a", spec)
    body = job_container_create_body("agent-a", spec, network="palaia-job-agent-a-1")
    assert body["HostConfig"]["NetworkMode"] == "palaia-job-agent-a-1"
    assert body["NetworkDisabled"] is False
    assert body["Env"][0] == "PALAIA_SCRIPT=x"
    assert "NO_PROXY=localhost" in body["Env"]
    plain = job_container_create_body("agent-a", JobSpec(image=JOB_IMAGE, script="x", network=True))
    assert plain["HostConfig"]["NetworkMode"] == EGRESS_NETWORK


def test_the_own_container_id_comes_from_the_hostname_mount(tmp_path: Path) -> None:
    mountinfo = tmp_path / "mountinfo"
    mountinfo.write_text(
        "1 0 8:1 / / rw - overlay overlay rw\n"
        f"2 1 8:1 /var/lib/docker/containers/{OWN_ID}/hostname /etc/hostname rw - ext4 x rw\n"
        f"3 1 8:1 /var/lib/docker/containers/{OWN_ID}/hosts /etc/hosts rw - ext4 x rw\n"
        f"4 1 8:1 /var/lib/docker/volumes/{'f' * 64}/_data /data rw - ext4 x rw\n",
        encoding="utf-8",
    )
    found = own_container_ids(mountinfo)
    assert found[0] == OWN_ID
    assert "f" * 64 not in found


def test_the_supervisor_image_setting_must_be_an_image_reference() -> None:
    settings = SupervisorSettings.from_env({"PALAIA_SUPERVISOR_IMAGE": "ghcr.io/byte5ai/palaia:3"})
    assert settings.supervisor_image == "ghcr.io/byte5ai/palaia:3"
    with pytest.raises(ValueError):
        SupervisorSettings.from_env({"PALAIA_SUPERVISOR_IMAGE": "not an image!"})


# ------------------------------------------------------------- add-ons


async def test_a_routed_add_on_has_no_egress_and_the_gateway_joins_its_network(
    engine: DockerEngine, fake_docker: FakeDocker
) -> None:
    supervisor = await _supervisor(engine, fake_docker)
    await supervisor.put_route(CONFIG)
    status = await supervisor.apply("browser", _routed())
    assert status.network is False
    assert status.route == _routed().route_fingerprint()
    assert EGRESS_NETWORK not in _networks(fake_docker, "palaia-addon-browser")
    joined = _networks(fake_docker, GATEWAY_CONTAINER)["palaia-addon-browser"]
    assert joined["Aliases"] == [GATEWAY_ALIAS]
    created = fake_docker.created[-1]
    assert "HTTPS_PROXY=http://addon-browser:pw@palaia-route:3128" in created["Env"]


async def test_without_a_gateway_a_routed_add_on_has_no_way_out(
    engine: DockerEngine, fake_docker: FakeDocker
) -> None:
    supervisor = await _supervisor(engine, fake_docker)
    status = await supervisor.apply("browser", _routed())
    assert status.state == "running"
    assert set(_networks(fake_docker, "palaia-addon-browser")) == {"palaia-addon-browser"}
    assert EGRESS_NETWORK not in fake_docker.networks


async def test_a_route_change_recreates_and_leaving_it_restores_egress(
    engine: DockerEngine, fake_docker: FakeDocker
) -> None:
    supervisor = await _supervisor(engine, fake_docker)
    await supervisor.put_route(CONFIG)
    await supervisor.apply("browser", _spec())
    first = fake_docker.containers["palaia-addon-browser"]["Id"]
    assert EGRESS_NETWORK in _networks(fake_docker, "palaia-addon-browser")
    assert "palaia-addon-browser" not in _networks(fake_docker, GATEWAY_CONTAINER)

    # Same spec label, another route label: recreated.
    await supervisor.apply("browser", _routed())
    second = fake_docker.containers["palaia-addon-browser"]["Id"]
    assert second != first
    labels_now = fake_docker.containers["palaia-addon-browser"]["Config"]["Labels"]
    assert labels_now[SPEC_LABEL] == _spec().fingerprint()
    assert EGRESS_NETWORK not in _networks(fake_docker, "palaia-addon-browser")
    # The egress network went with its last user.
    assert EGRESS_NETWORK not in fake_docker.networks

    # The same route again keeps the container.
    await supervisor.apply("browser", _routed())
    assert fake_docker.containers["palaia-addon-browser"]["Id"] == second

    # Back to direct: egress again, the gateway leaves its network.
    await supervisor.apply("browser", _spec())
    assert fake_docker.containers["palaia-addon-browser"]["Id"] != second
    assert EGRESS_NETWORK in _networks(fake_docker, "palaia-addon-browser")
    assert "palaia-addon-browser" not in _networks(fake_docker, GATEWAY_CONTAINER)
    assert ROUTE_LABEL not in fake_docker.containers["palaia-addon-browser"]["Config"]["Labels"]


async def test_a_kept_routed_add_on_is_taken_off_the_egress_network(
    engine: DockerEngine, fake_docker: FakeDocker
) -> None:
    supervisor = await _supervisor(engine, fake_docker)
    await supervisor.put_route(CONFIG)
    await supervisor.apply("browser", _routed())
    # Joined to egress from outside palaia's apply: the next apply leaves it.
    await engine.create_network({"Name": EGRESS_NETWORK, "Labels": {MANAGED_LABEL: MANAGED_VALUE}})
    await engine.connect_network(EGRESS_NETWORK, "palaia-addon-browser")
    gateway_id = fake_docker.containers[GATEWAY_CONTAINER]["Id"]
    await engine.disconnect_network("palaia-addon-browser", gateway_id)
    await supervisor.apply("browser", _routed())
    assert EGRESS_NETWORK not in _networks(fake_docker, "palaia-addon-browser")
    assert "palaia-addon-browser" in _networks(fake_docker, GATEWAY_CONTAINER)


@pytest.mark.parametrize("running", [True, False])
async def test_a_cut_off_add_on_has_no_direct_way_out_until_it_is_applied_again(
    engine: DockerEngine, fake_docker: FakeDocker, tmp_path: Path, running: bool
) -> None:
    """#1259: also for a stopped container, whose networks Docker keeps for
    its next start, palaia's or anybody's."""
    supervisor = await _supervisor(engine, fake_docker)
    await supervisor.apply("browser", _spec())
    container = fake_docker.containers["palaia-addon-browser"]
    if not running:
        await supervisor.stop_addon("browser")
    app = build_supervisor_app(supervisor, token=TOKEN)
    (tmp_path / "token").write_text(TOKEN, encoding="utf-8")
    client = SupervisorClient(tmp_path, transport=httpx.ASGITransport(app=app))
    status = await client.cut_off("browser")
    assert status.network is False
    assert (status.state == "running") is running
    await engine.start_container(container["Id"])  # docker start
    assert set(_networks(fake_docker, "palaia-addon-browser")) == {"palaia-addon-browser"}
    # Again, and for one that is not there: nothing to do.
    assert (await client.cut_off("browser")).network is False
    assert (await client.cut_off("other")).state == "missing"

    # Applied on the direct route again: the same container gets it back.
    status = await supervisor.apply("browser", _spec())
    assert status.network is True
    assert fake_docker.containers["palaia-addon-browser"]["Id"] == container["Id"]


def _client(supervisor: AddonSupervisor, tmp_path: Path) -> SupervisorClient:
    app = build_supervisor_app(supervisor, token=TOKEN)
    (tmp_path / "token").write_text(TOKEN, encoding="utf-8")
    return SupervisorClient(tmp_path, transport=httpx.ASGITransport(app=app))


@pytest.mark.parametrize("running", [True, False])
async def test_the_container_that_was_cut_off_gets_its_way_out_back(
    engine: DockerEngine, fake_docker: FakeDocker, tmp_path: Path, running: bool
) -> None:
    """rc24 review M3: as it is, running or not."""
    supervisor = await _supervisor(engine, fake_docker)
    client = _client(supervisor, tmp_path)
    await supervisor.apply("browser", _spec())
    if not running:
        await supervisor.stop_addon("browser")
    found = await client.container("browser")
    assert found is not None
    await client.cut_off("browser")
    status = await client.reconnect("browser", found.container)
    assert status.network is True
    assert (status.state == "running") is running
    assert EGRESS_NETWORK in _networks(fake_docker, "palaia-addon-browser")
    # Again: nothing to do.
    assert (await client.reconnect("browser", found.container)).network is True
    assert await client.container("browser") == found


async def test_no_other_container_gets_a_way_out(
    engine: DockerEngine, fake_docker: FakeDocker, tmp_path: Path
) -> None:
    supervisor = await _supervisor(engine, fake_docker)
    client = _client(supervisor, tmp_path)
    await supervisor.apply("browser", _spec())
    first = await client.container("browser")
    assert first is not None
    # Recreated for a route since.
    await supervisor.put_route(CONFIG)
    await supervisor.apply("browser", _routed())
    routed = await client.container("browser")
    assert routed is not None and routed.container != first.container
    for container in (first.container, routed.container, OWN_ID):
        with pytest.raises(SupervisorRequestError) as refused:
            await client.reconnect("browser", container)
        assert refused.value.status == 400
    assert EGRESS_NETWORK not in _networks(fake_docker, "palaia-addon-browser")
    with pytest.raises(SupervisorRequestError):
        await client.reconnect("missing", first.container)


async def test_the_supervisor_says_which_container_an_add_on_has(
    engine: DockerEngine, fake_docker: FakeDocker, tmp_path: Path
) -> None:
    """rc24 review M4: another start or another container reads differently."""
    supervisor = await _supervisor(engine, fake_docker)
    client = _client(supervisor, tmp_path)
    assert await client.container("browser") is None
    await supervisor.apply("browser", _spec())
    first = await client.container("browser")
    assert first is not None and first.started_at
    await client.stop("browser")
    assert await client.container("browser") == first
    assert (await client.start("browser")).state == "running"
    again = await client.container("browser")
    assert again is not None
    assert again.container == first.container and again.started_at != first.started_at


async def test_removing_a_routed_add_on_detaches_the_gateway(
    engine: DockerEngine, fake_docker: FakeDocker
) -> None:
    supervisor = await _supervisor(engine, fake_docker)
    await supervisor.put_route(CONFIG)
    await supervisor.apply("browser", _routed())
    await supervisor.remove("browser")
    assert "palaia-addon-browser" not in fake_docker.networks
    assert "palaia-addon-browser" not in _networks(fake_docker, GATEWAY_CONTAINER)
    assert GATEWAY_CONTAINER in fake_docker.containers


# ------------------------------------------------------------- gateway


async def test_the_gateway_runs_from_the_own_image_and_joins_routed_networks(
    engine: DockerEngine, fake_docker: FakeDocker
) -> None:
    supervisor = await _supervisor(engine, fake_docker, hub="bridge")
    await supervisor.apply("browser", _routed())  # before the gateway exists
    await supervisor.apply("plain", _spec())
    status = await supervisor.put_route(CONFIG)
    assert status.state == "running"
    assert status.address == _networks(fake_docker, GATEWAY_CONTAINER)[GATEWAY_NETWORK]["IPAddress"]
    assert status.port == 3128
    gateway = fake_docker.containers[GATEWAY_CONTAINER]
    assert gateway["Image"] == OWN_IMAGE
    assert fake_docker.networks[GATEWAY_NETWORK]["Internal"] is False
    assert GATEWAY_VOLUME in fake_docker.volumes
    networks = _networks(fake_docker, GATEWAY_CONTAINER)
    assert networks["palaia-addon-browser"]["Aliases"] == [GATEWAY_ALIAS]
    assert "palaia-addon-plain" not in networks
    # A bridge hub reaches the gateway by name on its network.
    assert GATEWAY_NETWORK in _networks(fake_docker, "palaia")
    assert (await supervisor.route_status()) == status


async def test_a_new_configuration_recreates_the_gateway_and_null_removes_it(
    engine: DockerEngine, fake_docker: FakeDocker
) -> None:
    supervisor = await _supervisor(engine, fake_docker, hub="bridge")
    await supervisor.apply("browser", _routed())
    await supervisor.put_route(CONFIG)
    first = fake_docker.containers[GATEWAY_CONTAINER]["Id"]
    await supervisor.put_route(CONFIG)
    assert fake_docker.containers[GATEWAY_CONTAINER]["Id"] == first
    await supervisor.put_route({**CONFIG, "routes": {"hub": "proxy"}})
    second = fake_docker.containers[GATEWAY_CONTAINER]["Id"]
    assert second != first
    # The new gateway is on the routed add-on's network again.
    assert "palaia-addon-browser" in _networks(fake_docker, GATEWAY_CONTAINER)

    status = await supervisor.put_route(None)
    assert status.state == "missing" and status.address is None
    assert GATEWAY_CONTAINER not in fake_docker.containers
    assert GATEWAY_NETWORK not in fake_docker.networks
    assert GATEWAY_VOLUME in fake_docker.volumes  # the Tailscale sign-in stays
    # Fail closed: the routed add-on still has no egress.
    assert set(_networks(fake_docker, "palaia-addon-browser")) == {"palaia-addon-browser"}
    assert (await supervisor.route_status()).state == "missing"


async def test_the_gateway_status_names_the_configuration_it_runs(
    engine: DockerEngine, fake_docker: FakeDocker
) -> None:
    """The hub confirms by it that the gateway runs what it asked for."""
    supervisor = await _supervisor(engine, fake_docker)
    status = await supervisor.put_route(CONFIG)
    assert status.config == gateway_config_hash(gateway_config_json(CONFIG))
    changed = {**CONFIG, "routes": {"hub": "proxy"}}
    assert (await supervisor.put_route(changed)).config == gateway_config_hash(
        gateway_config_json(changed)
    )
    assert (await supervisor.route_status()).config == gateway_config_hash(
        gateway_config_json(changed)
    )
    assert (await supervisor.put_route(None)).config is None


async def test_a_stopped_gateway_reports_stopped(
    engine: DockerEngine, fake_docker: FakeDocker
) -> None:
    supervisor = await _supervisor(engine, fake_docker)
    await supervisor.put_route(CONFIG)
    await engine.stop_container(fake_docker.containers[GATEWAY_CONTAINER]["Id"])
    status = await supervisor.route_status()
    assert status.state == "stopped" and status.address is None
    # Putting the same configuration starts it again.
    assert (await supervisor.put_route(CONFIG)).state == "running"


async def test_a_gateway_palaia_did_not_create_is_never_touched(
    engine: DockerEngine, fake_docker: FakeDocker
) -> None:
    supervisor = await _supervisor(engine, fake_docker)
    fake_docker.containers[GATEWAY_CONTAINER] = {
        "Id": "foreign",
        "Name": f"/{GATEWAY_CONTAINER}",
        "Image": "sha256:other",
        "Config": {"Labels": {}},
        "State": {"Status": "running", "Running": True},
        "NetworkSettings": {"Networks": {}},
    }
    with pytest.raises(PolicyError):
        await supervisor.put_route(CONFIG)
    with pytest.raises(PolicyError):
        await supervisor.put_route(None)
    await supervisor.apply("browser", _routed())
    assert fake_docker.containers[GATEWAY_CONTAINER]["NetworkSettings"]["Networks"] == {}


async def test_the_own_image_falls_back_to_the_configured_one(
    engine: DockerEngine, fake_docker: FakeDocker
) -> None:
    # The Umbrel package: the daemon the supervisor drives does not know
    # its container (and a host name is no proof of anything).
    supervisor = AddonSupervisor(
        engine,
        hub_container=None,
        own_ids=lambda: ["0123456789ab"],
        supervisor_image="ghcr.io/byte5ai/palaia:3.1.0",
    )
    # An older copy under that name is already on the daemon: it is pulled
    # again once, so the gateway runs the supervisor's release.
    fake_docker.images.add("ghcr.io/byte5ai/palaia:3.1.0")
    await supervisor.start()
    await supervisor.put_route(CONFIG)
    await supervisor.put_route(None)
    await supervisor.put_route(CONFIG)
    assert fake_docker.pulls == ["ghcr.io/byte5ai/palaia:3.1.0"]
    assert fake_docker.containers[GATEWAY_CONTAINER]["Image"] == "sha256:img"


async def test_without_an_own_image_the_gateway_is_refused_plainly(
    engine: DockerEngine, fake_docker: FakeDocker
) -> None:
    supervisor = AddonSupervisor(engine, hub_container=None, own_ids=lambda: [])
    await supervisor.start()
    with pytest.raises(PolicyError, match="PALAIA_SUPERVISOR_IMAGE"):
        await supervisor.put_route(CONFIG)
    assert GATEWAY_CONTAINER not in fake_docker.containers


async def test_the_short_id_from_the_host_name_finds_the_own_container(
    engine: DockerEngine, fake_docker: FakeDocker
) -> None:
    _add_self(fake_docker)
    fake_docker.containers["palaia-addons"]["Id"] = "abcdef012345" + "0" * 52

    def _ids() -> list[str]:
        return ["abcdef012345"]

    supervisor = AddonSupervisor(engine, hub_container=None, own_ids=_ids)
    await supervisor.start()
    # The fake finds containers by exact id; the daemon takes a prefix.
    fake_docker.containers["abcdef012345"] = fake_docker.containers["palaia-addons"]
    assert await supervisor.own_image() == OWN_IMAGE


# ---------------------------------------------------------------- jobs


async def test_a_routed_job_gets_its_own_network_with_the_gateway_removed_after(
    engine: DockerEngine, fake_docker: FakeDocker, monkeypatch: pytest.MonkeyPatch
) -> None:
    supervisor = await _supervisor(engine, fake_docker)
    fake_docker.images.add(JOB_IMAGE)
    await supervisor.put_route(CONFIG)
    seen: dict[str, Any] = {}
    start = engine.start_container

    async def _watch(container_id: str) -> None:
        job_networks = [n for n in fake_docker.networks if n.startswith("palaia-job-")]
        if job_networks:
            seen["network"] = job_networks[0]
            seen["gateway"] = dict(_networks(fake_docker, GATEWAY_CONTAINER))
        await start(container_id)

    monkeypatch.setattr(engine, "start_container", _watch)
    spec = JobSpec(image=JOB_IMAGE, script="print(1)", network=True, route={"env": ROUTE_ENV})
    result = await supervisor.run_job("agent-a", spec)
    assert result.exit_code == 0
    network = seen["network"]
    assert network.startswith("palaia-job-agent-a-")
    assert seen["gateway"][network]["Aliases"] == [GATEWAY_ALIAS]
    body = next(b for b in fake_docker.created if b.get("Cmd", [""])[:1] == ["python3"])
    assert body["HostConfig"]["NetworkMode"] == network
    assert "NO_PROXY=localhost" in body["Env"]
    # Nothing is left: no network, no gateway endpoint, no egress network.
    assert not [n for n in fake_docker.networks if n.startswith("palaia-job-")]
    assert network not in _networks(fake_docker, GATEWAY_CONTAINER)
    assert EGRESS_NETWORK not in fake_docker.networks


async def test_a_routed_job_that_times_out_leaves_no_network(
    engine: DockerEngine, fake_docker: FakeDocker, monkeypatch: pytest.MonkeyPatch
) -> None:
    supervisor = await _supervisor(engine, fake_docker)
    fake_docker.images.add(JOB_IMAGE)
    await supervisor.put_route(CONFIG)

    async def _hang(container_id: str, *, timeout: float) -> int:
        await asyncio.sleep(10)
        return 0

    monkeypatch.setattr(engine, "wait_container", _hang)
    spec = JobSpec(
        image=JOB_IMAGE, script="x", network=True, timeout_seconds=1, route={"env": ROUTE_ENV}
    )
    result = await supervisor.run_job("agent-a", spec)
    assert result.timed_out is True
    assert not [n for n in fake_docker.networks if n.startswith("palaia-job-")]
    assert not [n for n in _networks(fake_docker, GATEWAY_CONTAINER) if "job" in n]


async def test_a_routed_job_whose_container_cannot_be_created_leaves_no_network(
    engine: DockerEngine, fake_docker: FakeDocker, monkeypatch: pytest.MonkeyPatch
) -> None:
    supervisor = await _supervisor(engine, fake_docker)
    fake_docker.images.add(JOB_IMAGE)

    async def _refuse(name: str, body: dict[str, Any]) -> str:
        raise PolicyError("refused")

    monkeypatch.setattr(engine, "create_container", _refuse)
    spec = JobSpec(image=JOB_IMAGE, script="x", network=True, route={"env": ROUTE_ENV})
    with pytest.raises(PolicyError):
        await supervisor.run_job("agent-a", spec)
    assert not [n for n in fake_docker.networks if n.startswith("palaia-job-")]


async def test_job_networks_left_by_an_earlier_supervisor_are_removed_at_start(
    engine: DockerEngine, fake_docker: FakeDocker
) -> None:
    await engine.create_network(
        {
            "Name": "palaia-job-agent-a-dead",
            "Internal": True,
            "Labels": {MANAGED_LABEL: MANAGED_VALUE, JOB_NETWORK_LABEL: "1"},
        }
    )
    await engine.create_network({"Name": "someone-else", "Labels": {JOB_NETWORK_LABEL: "1"}})
    await _supervisor(engine, fake_docker)
    assert "palaia-job-agent-a-dead" not in fake_docker.networks
    assert "someone-else" in fake_docker.networks


# ----------------------------------------------------------------- API


async def test_the_route_api_needs_the_token_and_takes_a_bounded_object(
    engine: DockerEngine, fake_docker: FakeDocker
) -> None:
    supervisor = await _supervisor(engine, fake_docker)
    app = build_supervisor_app(supervisor, token=TOKEN)
    auth = {"Authorization": f"Bearer {TOKEN}"}
    async with httpx.AsyncClient(
        transport=httpx.ASGITransport(app=app), base_url="http://sup"
    ) as client:
        assert (await client.get("/v1/route")).status_code == 401
        assert (await client.put("/v1/route", json={"config": None})).status_code == 401
        assert (await client.get("/v1/route", headers=auth)).json() == {
            "state": "missing",
            "address": None,
            "port": 3128,
            "config": None,
        }
        too_big = {"config": {"blob": "x" * GATEWAY_MAX_CONFIG}}
        assert (await client.put("/v1/route", json=too_big, headers=auth)).status_code == 422
        listed = {"config": ["a"]}
        assert (await client.put("/v1/route", json=listed, headers=auth)).status_code == 422
        put = await client.put("/v1/route", json={"config": CONFIG}, headers=auth)
        assert put.status_code == 200, put.text
        assert put.json()["state"] == "running"
        gone = await client.put("/v1/route", json={"config": None}, headers=auth)
        assert gone.json()["state"] == "missing"


async def test_the_hub_client_drives_the_gateway_and_tolerates_an_older_supervisor(
    engine: DockerEngine, fake_docker: FakeDocker, tmp_path: Path
) -> None:
    (tmp_path / "token").write_text(TOKEN, encoding="utf-8")
    supervisor = await _supervisor(engine, fake_docker)
    app = build_supervisor_app(supervisor, token=TOKEN)
    client = SupervisorClient(tmp_path, transport=httpx.ASGITransport(app=app))
    assert (await client.route_status()).state == "missing"  # type: ignore[union-attr]
    status = await client.put_route(CONFIG)
    assert status.state == "running" and status.address is not None
    # A routed spec goes through the client as it is.
    applied = await client.apply("browser", _routed())
    assert applied.route == _routed().route_fingerprint()
    assert (await client.put_route(None)).state == "missing"

    # A supervisor from before SPEC-709: no /v1/route, and it refuses a
    # body with a field it does not know.
    older = FastAPI()
    bodies: list[dict[str, Any]] = []

    @older.put("/v1/addons/{key}")
    async def _apply(key: str, body: dict[str, Any]) -> dict[str, Any]:
        bodies.append(body)
        return {"key": key, "state": "running"}

    old_client = SupervisorClient(tmp_path, transport=httpx.ASGITransport(app=older))
    assert await old_client.route_status() is None
    with pytest.raises(SupervisorRequestError, match="too old") as refused:
        await old_client.put_route(CONFIG)
    # #1354: said in the reader's language.
    with use_locale("de"):
        assert "zu alt für Netzwerkwege" in str(refused.value)
    await old_client.apply("browser", _spec())
    assert "route" not in bodies[-1]
