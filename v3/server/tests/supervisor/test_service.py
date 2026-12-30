"""The add-on lifecycle against a fake Docker Engine API."""

from __future__ import annotations

import asyncio
from typing import Any

import pytest

from palaia_hub.security.addon_origin import AddonNetwork
from palaia_hub.supervisor.docker_api import DockerAPIError, DockerEngine
from palaia_hub.supervisor.policy import (
    EGRESS_NETWORK,
    VOLUME_ID_LABEL,
    VOLUME_OWNER_LABEL,
    AddonSpec,
    JobSpec,
    PolicyError,
)
from palaia_hub.supervisor.service import AddonSupervisor, DataVolume

from .conftest import FakeDocker

pytestmark = pytest.mark.anyio

DIGEST = "sha256:" + "b" * 64
IMAGE = f"ghcr.io/byte5ai/palaia-browser:0.1.0@{DIGEST}"


def _spec(**overrides: Any) -> AddonSpec:
    fields: dict[str, Any] = {"image": IMAGE, "port": 8931, "web_port": 6080}
    fields.update(overrides)
    return AddonSpec.model_validate(fields)


async def _supervisor(
    engine: DockerEngine, fake: FakeDocker, *, hub: str | None
) -> AddonSupervisor:
    if hub is not None:
        fake.add_hub(mode=hub)
    supervisor = AddonSupervisor(engine, hub_container="palaia" if hub else None)
    await supervisor.start()
    return supervisor


async def test_install_creates_volume_internal_network_and_container(
    engine: DockerEngine, fake_docker: FakeDocker
) -> None:
    supervisor = await _supervisor(engine, fake_docker, hub="host")
    status = await supervisor.apply("browser", _spec())
    assert fake_docker.pulls == [IMAGE]
    assert fake_docker.networks["palaia-addon-browser"]["Internal"] is True
    assert "palaia-addon-browser-data" in fake_docker.volumes
    assert EGRESS_NETWORK not in fake_docker.networks
    assert status.state == "running"
    assert status.port == 8931 and status.web_port == 6080
    assert status.network is False
    # Host-network hub: reached by address, not joined.
    assert status.address == "172.30.0.2"
    assert (
        "palaia-addon-browser"
        not in fake_docker.containers["palaia"]["NetworkSettings"]["Networks"]
    )


async def test_the_network_permission_adds_the_egress_network(
    engine: DockerEngine, fake_docker: FakeDocker
) -> None:
    supervisor = await _supervisor(engine, fake_docker, hub="host")
    status = await supervisor.apply("browser", _spec(network=True))
    assert fake_docker.networks[EGRESS_NETWORK]["Internal"] is False
    assert status.network is True


async def test_a_bridge_hub_is_joined_and_reaches_the_add_on_by_name(
    engine: DockerEngine, fake_docker: FakeDocker
) -> None:
    supervisor = await _supervisor(engine, fake_docker, hub="bridge")
    status = await supervisor.apply("browser", _spec())
    assert status.address == "palaia-addon-browser"
    assert "palaia-addon-browser" in fake_docker.containers["palaia"]["NetworkSettings"]["Networks"]


async def test_a_replaced_hub_is_joined_again_on_attach(
    engine: DockerEngine, fake_docker: FakeDocker
) -> None:
    supervisor = await _supervisor(engine, fake_docker, hub="bridge")
    await supervisor.apply("browser", _spec())
    fake_docker.add_hub(mode="bridge")  # a new hub container, joined to nothing
    await supervisor.attach_hub()
    assert "palaia-addon-browser" in fake_docker.containers["palaia"]["NetworkSettings"]["Networks"]


async def test_a_hub_sharing_the_daemon_network_reaches_add_ons_by_address(
    engine: DockerEngine, fake_docker: FakeDocker
) -> None:
    # The Umbrel package: the hub runs on Umbrel's daemon inside the network
    # namespace of the supervisor's own daemon, so there is no hub container
    # here to join or inspect.
    supervisor = AddonSupervisor(engine, hub_container=None, hub_on_daemon_network=True)
    await supervisor.start()
    status = await supervisor.apply("browser", _spec())
    assert status.address == "172.30.0.2"
    assert (await supervisor.info()).hub_network == "host"


@pytest.mark.parametrize("hub", ["host", "bridge"])
async def test_remove_leaves_nothing_behind_for_either_hub(
    engine: DockerEngine, fake_docker: FakeDocker, hub: str
) -> None:
    supervisor = await _supervisor(engine, fake_docker, hub=hub)
    await supervisor.apply("browser", _spec())
    await supervisor.remove("browser")
    assert "palaia-addon-browser" not in fake_docker.containers
    assert "palaia-addon-browser" not in fake_docker.networks
    assert "palaia-addon-browser-data" not in fake_docker.volumes
    assert "palaia" in fake_docker.containers  # the hub itself is untouched


async def test_the_same_spec_keeps_the_container_and_a_new_one_replaces_it(
    engine: DockerEngine, fake_docker: FakeDocker
) -> None:
    supervisor = await _supervisor(engine, fake_docker, hub=None)
    await supervisor.apply("browser", _spec())
    first = fake_docker.containers["palaia-addon-browser"]["Id"]
    await supervisor.apply("browser", _spec())
    assert fake_docker.containers["palaia-addon-browser"]["Id"] == first
    assert len(fake_docker.created) == 1
    newer = f"ghcr.io/byte5ai/palaia-browser:0.2.0@sha256:{'c' * 64}"
    status = await supervisor.apply("browser", _spec(image=newer))
    assert fake_docker.containers["palaia-addon-browser"]["Id"] != first
    assert status.image == newer
    # The data volume survives an update.
    assert "palaia-addon-browser-data" in fake_docker.volumes
    # The running old container got its stop (SIGTERM, grace period)
    # before it was removed, so it could write its profile out (#807).
    old_calls = [c for c in fake_docker.calls if f"/containers/{first}" in c]
    assert [c.split()[0] + " " + c.rsplit("/", 1)[-1] for c in old_calls][-2:] == [
        "POST stop",
        f"DELETE {first}",
    ]


async def test_a_stopped_add_on_is_started_by_apply(
    engine: DockerEngine, fake_docker: FakeDocker
) -> None:
    supervisor = await _supervisor(engine, fake_docker, hub=None)
    await supervisor.apply("browser", _spec())
    stopped = await supervisor.stop_addon("browser")
    assert stopped.state == "exited"
    assert stopped.address is None
    status = await supervisor.apply("browser", _spec())
    assert status.state == "running"


async def test_an_apply_cut_off_after_the_create_is_finished_by_the_next(
    engine: DockerEngine, fake_docker: FakeDocker, monkeypatch: pytest.MonkeyPatch
) -> None:
    """#1047: the container carries its spec's label from the create on, before
    it joined the egress network and started; the same spec again completes it."""
    supervisor = await _supervisor(engine, fake_docker, hub=None)
    real_connect = engine.connect_network

    async def cut_off(network: str, container: str) -> None:
        raise RuntimeError("the process ended here")

    monkeypatch.setattr(engine, "connect_network", cut_off)
    with pytest.raises(RuntimeError):
        await supervisor.apply("browser", _spec(network=True))
    assert (await supervisor.status("browser")).state == "created"
    monkeypatch.setattr(engine, "connect_network", real_connect)
    status = await supervisor.apply("browser", _spec(network=True))
    assert status.state == "running"
    assert status.network is True


@pytest.mark.parametrize("kind", ["container", "network", "volume"])
async def test_it_never_takes_over_objects_it_did_not_create(
    engine: DockerEngine, fake_docker: FakeDocker, kind: str
) -> None:
    supervisor = await _supervisor(engine, fake_docker, hub=None)
    if kind == "container":
        fake_docker.containers["palaia-addon-browser"] = {
            "Id": "foreign",
            "Name": "/palaia-addon-browser",
            "Config": {"Labels": {"ai.palaia.addon": "browser"}},
            "State": {"Running": True},
        }
    elif kind == "network":
        fake_docker.networks["palaia-addon-browser"] = {
            "Name": "palaia-addon-browser",
            "Internal": True,
            "Labels": {},
        }
    else:
        fake_docker.volumes["palaia-addon-browser-data"] = {
            "Name": "palaia-addon-browser-data",
            "Labels": {},
        }
    with pytest.raises(PolicyError):
        await supervisor.apply("browser", _spec())
    with pytest.raises(PolicyError) if kind == "container" else _no_error():
        await supervisor.remove("browser")
    # Whatever it did not create is still there.
    store = {
        "container": fake_docker.containers,
        "network": fake_docker.networks,
        "volume": fake_docker.volumes,
    }[kind]
    assert any(name.startswith("palaia-addon-browser") for name in store)


class _no_error:
    def __enter__(self) -> None:
        return None

    def __exit__(self, *exc: object) -> bool:
        return False


async def test_remove_deletes_container_network_and_data(
    engine: DockerEngine, fake_docker: FakeDocker
) -> None:
    supervisor = await _supervisor(engine, fake_docker, hub="bridge")
    await supervisor.apply("browser", _spec())
    await supervisor.remove("browser")
    assert "palaia-addon-browser" not in fake_docker.containers
    assert "palaia-addon-browser" not in fake_docker.networks
    assert "palaia-addon-browser-data" not in fake_docker.volumes
    assert (await supervisor.status("browser")).state == "missing"


async def test_remove_stops_a_running_add_on_before_removing_it(
    engine: DockerEngine, fake_docker: FakeDocker
) -> None:
    supervisor = await _supervisor(engine, fake_docker, hub=None)
    await supervisor.apply("browser", _spec())
    container_id = fake_docker.containers["palaia-addon-browser"]["Id"]
    await supervisor.remove("browser")
    calls = [c for c in fake_docker.calls if f"/containers/{container_id}" in c]
    assert calls[-2].startswith("POST ") and calls[-2].endswith("/stop")
    assert calls[-1].startswith("DELETE ")


async def test_remove_can_keep_the_data(engine: DockerEngine, fake_docker: FakeDocker) -> None:
    supervisor = await _supervisor(engine, fake_docker, hub=None)
    await supervisor.apply("browser", _spec())
    await supervisor.remove("browser", keep_data=True)
    assert "palaia-addon-browser-data" in fake_docker.volumes


async def test_resolve_pins_the_current_digest(
    engine: DockerEngine, fake_docker: FakeDocker
) -> None:
    supervisor = await _supervisor(engine, fake_docker, hub=None)
    fake_docker.remote_digests["ghcr.io/byte5ai/palaia-browser:0.1.0"] = DIGEST
    assert await supervisor.resolve("ghcr.io/byte5ai/palaia-browser:0.1.0") == IMAGE
    assert await supervisor.resolve(IMAGE) == IMAGE
    with pytest.raises(DockerAPIError):
        await supervisor.resolve("ghcr.io/byte5ai/unknown:1")


async def test_a_failed_pull_creates_nothing(engine: DockerEngine, fake_docker: FakeDocker) -> None:
    supervisor = await _supervisor(engine, fake_docker, hub=None)
    fake_docker.pull_error = "manifest unknown"
    with pytest.raises(DockerAPIError, match="manifest unknown"):
        await supervisor.apply("browser", _spec())
    assert not fake_docker.created
    assert not fake_docker.volumes and not fake_docker.networks


async def test_list_and_logs(engine: DockerEngine, fake_docker: FakeDocker) -> None:
    supervisor = await _supervisor(engine, fake_docker, hub="host")
    await supervisor.apply("browser", _spec())
    listed = await supervisor.list()
    assert [s.key for s in listed] == ["browser"]
    assert await supervisor.logs("browser") == "hello\n"
    with pytest.raises(PolicyError):
        await supervisor.logs("missing")


async def test_the_egress_network_goes_with_the_last_add_on_that_used_it(
    engine: DockerEngine, fake_docker: FakeDocker
) -> None:
    supervisor = await _supervisor(engine, fake_docker, hub="host")
    await supervisor.apply("browser", _spec(network=True))
    await supervisor.apply("fetcher", _spec(network=True))
    await supervisor.apply("notes", _spec())

    await supervisor.remove("browser")
    assert EGRESS_NETWORK in fake_docker.networks
    await supervisor.remove("fetcher")
    assert EGRESS_NETWORK not in fake_docker.networks
    # An add-on without the permission is untouched by that.
    assert (await supervisor.status("notes")).state == "running"


async def test_a_stopped_add_on_keeps_the_egress_network(
    engine: DockerEngine, fake_docker: FakeDocker
) -> None:
    # A stopped container joins its networks again when it starts, so the
    # network stays while one is installed, running or not.
    supervisor = await _supervisor(engine, fake_docker, hub="host")
    await supervisor.apply("browser", _spec(network=True))
    await supervisor.stop_addon("browser")
    await supervisor.apply("fetcher", _spec(network=True))
    await supervisor.remove("fetcher")
    assert EGRESS_NETWORK in fake_docker.networks
    assert (await supervisor.start_addon("browser")).network is True


async def test_dropping_the_permission_drops_the_egress_network(
    engine: DockerEngine, fake_docker: FakeDocker
) -> None:
    supervisor = await _supervisor(engine, fake_docker, hub="host")
    await supervisor.apply("browser", _spec(network=True))
    status = await supervisor.apply("browser", _spec())
    assert status.network is False
    assert EGRESS_NETWORK not in fake_docker.networks


async def test_the_health_check_output_is_passed_on_while_the_add_on_runs(
    engine: DockerEngine, fake_docker: FakeDocker
) -> None:
    """Issue #1204: the last output of the image's health check, unread and
    cut short; nothing while the add-on does not run or printed nothing."""
    supervisor = await _supervisor(engine, fake_docker, hub="host")
    assert await supervisor.health_output("browser") is None
    await supervisor.apply("browser", _spec())
    assert await supervisor.health_output("browser") is None
    state = fake_docker.containers["palaia-addon-browser"]["State"]
    state["Health"] = {
        "Status": "healthy",
        "Log": [{"ExitCode": 0, "Output": "old"}, {"ExitCode": 0, "Output": "  \n"}],
    }
    assert await supervisor.health_output("browser") is None
    state["Health"]["Log"].append({"ExitCode": 0, "Output": '  {"route":{"route":"direct"}}\n'})
    assert await supervisor.health_output("browser") == '{"route":{"route":"direct"}}'
    state["Health"]["Log"].append({"ExitCode": 0, "Output": "x" * 10_000})
    assert await supervisor.health_output("browser") == "x" * 4096
    state["Running"] = False
    assert await supervisor.health_output("browser") is None


async def test_the_health_output_is_read_while_an_apply_holds_the_add_on(
    engine: DockerEngine, fake_docker: FakeDocker
) -> None:
    """#1207: an update holds the add-on's lock through its whole image
    pull; the installed list's health output does not wait for it."""
    supervisor = await _supervisor(engine, fake_docker, hub="host")
    await supervisor.apply("browser", _spec())
    state = fake_docker.containers["palaia-addon-browser"]["State"]
    state["Health"] = {"Log": [{"ExitCode": 0, "Output": '{"route":{"route":"direct"}}'}]}
    async with supervisor._locks["browser"]:  # an apply pulling the image
        output = await asyncio.wait_for(supervisor.health_output("browser"), 2)
    assert output == '{"route":{"route":"direct"}}'


async def test_a_failed_health_check_does_not_hide_the_route_reported_before(
    engine: DockerEngine, fake_docker: FakeDocker
) -> None:
    """#1208: a failed check prints why it failed (``unhealthy: ...``); the
    output passed on is the last one of a check that passed."""
    supervisor = await _supervisor(engine, fake_docker, hub="host")
    await supervisor.apply("browser", _spec())
    state = fake_docker.containers["palaia-addon-browser"]["State"]
    route = '{"route":{"route":"proxy","state":"reachable"}}'
    state["Health"] = {
        "Status": "healthy",
        "Log": [
            {"ExitCode": 0, "Output": route},
            {"ExitCode": 1, "Output": "unhealthy: the MCP server did not answer"},
        ],
    }
    assert await supervisor.health_output("browser") == route
    # Only failed checks so far (as right after a restart that fails): nothing.
    state["Health"]["Log"] = [{"ExitCode": 1, "Output": "unhealthy: starting"}]
    assert await supervisor.health_output("browser") is None


VOLUME = "palaia-addon-browser-data"


async def test_a_new_volume_says_which_it_is_and_whose(
    engine: DockerEngine, fake_docker: FakeDocker
) -> None:
    """Final rc24 review 6: the volume itself carries its id and its owner."""
    supervisor = await _supervisor(engine, fake_docker, hub="host")
    assert await supervisor.volume("browser") == DataVolume(exists=False, id="")
    await supervisor.apply("browser", _spec(), volume="ab12", owner="palaia.browser")
    labels = fake_docker.volumes[VOLUME]["Labels"]
    assert labels[VOLUME_ID_LABEL] == "ab12"
    assert labels[VOLUME_OWNER_LABEL] == "palaia.browser"
    assert await supervisor.volume("browser") == DataVolume(
        exists=True, id="ab12", owner="palaia.browser"
    )
    # An older hub names none: the volume gets one all the same, a new one
    # for every volume.
    await supervisor.remove("browser")
    ids = set()
    for _ in range(2):
        await supervisor.apply("browser", _spec())
        ids.add((await supervisor.volume("browser")).id)
        await supervisor.remove("browser")
    assert len(ids) == 2 and all(ids)


@pytest.mark.parametrize(
    "named",
    [{"volume": "cd34"}, {"volume": ""}, {"volume": "ab12", "owner": "palaia-browser"}],
    ids=["another volume", "one without an id", "another owner"],
)
async def test_an_add_on_is_not_started_on_another_volume(
    engine: DockerEngine, fake_docker: FakeDocker, named: dict[str, str]
) -> None:
    supervisor = await _supervisor(engine, fake_docker, hub="host")
    await supervisor.apply("browser", _spec(), volume="ab12", owner="palaia.browser")
    await supervisor.remove("browser", keep_data=True)
    before = set(fake_docker.containers)
    with pytest.raises(PolicyError, match="not the data of this add-on"):
        await supervisor.apply("browser", _spec(), **named)
    assert set(fake_docker.containers) == before
    # The one it was made for gets it.
    await supervisor.apply("browser", _spec(), volume="ab12", owner="palaia.browser")
    assert (await supervisor.volume("browser")).id == "ab12"


async def test_another_volume_is_not_deleted_and_the_add_on_stays(
    engine: DockerEngine, fake_docker: FakeDocker
) -> None:
    supervisor = await _supervisor(engine, fake_docker, hub="host")
    await supervisor.apply("browser", _spec(), volume="ab12", owner="palaia.browser")
    with pytest.raises(PolicyError, match="not the data of this add-on"):
        await supervisor.remove("browser", volume="cd34")
    assert VOLUME in fake_docker.volumes
    assert (await supervisor.status("browser")).state == "running"
    await supervisor.remove("browser", volume="ab12")
    assert VOLUME not in fake_docker.volumes


async def test_a_volume_from_before_ids_keeps_working(
    engine: DockerEngine, fake_docker: FakeDocker
) -> None:
    supervisor = await _supervisor(engine, fake_docker, hub="host")
    await supervisor.apply("browser", _spec())
    for label in (VOLUME_ID_LABEL, VOLUME_OWNER_LABEL):
        fake_docker.volumes[VOLUME]["Labels"].pop(label, None)
    assert await supervisor.volume("browser") == DataVolume(exists=True, id="")
    await supervisor.apply("browser", _spec(), owner="palaia.browser")
    await supervisor.apply("browser", _spec(), volume="", owner="palaia.browser")
    with pytest.raises(PolicyError):
        await supervisor.apply("browser", _spec(), volume="ab12", owner="palaia.browser")
    await supervisor.remove("browser", volume="")
    assert VOLUME not in fake_docker.volumes


async def test_another_memory_limit_takes_effect_on_the_same_image(
    engine: DockerEngine, fake_docker: FakeDocker
) -> None:
    """Issue #1351: the limit is not in the fingerprint, and still counts."""
    supervisor = await _supervisor(engine, fake_docker, hub=None)
    for memory_mb, made in ((None, 1), (2048, 2), (2048, 2), (None, 3)):
        await supervisor.apply("browser", _spec(memory_mb=memory_mb))
        assert len(fake_docker.created) == made
    assert [b["HostConfig"]["Memory"] >> 20 for b in fake_docker.created] == [1024, 2048, 1024]


def _stored(letter: str, created: int, name: str = "ghcr.io/byte5ai/palaia-browser") -> dict:
    return {
        "Id": f"sha256:{letter * 64}",
        "RepoTags": [],
        "RepoDigests": [f"{name}@sha256:{letter * 64}"],
        "Created": created,
    }


async def test_after_an_update_only_older_images_of_that_add_on_go(
    engine: DockerEngine, fake_docker: FakeDocker
) -> None:
    """Issue #1397: every update left the image before it on the disk."""
    supervisor = await _supervisor(engine, fake_docker, hub="host")
    name = "ghcr.io/byte5ai/palaia-browser"
    old = [_stored("1", 10), {**_stored("2", 20), "RepoTags": [f"{name}:0.0.2", f"{name}:beta"]}]
    kept = [
        _stored("a", 30),  # ran until the update
        _stored("b", 40),  # runs now
        _stored("3", 15),  # another container uses it
        _stored("4", 50),  # newer than what runs
        _stored("5", 12, "ghcr.io/byte5ai/palaia-finance"),
        {**_stored("6", 13), "RepoTags": ["example.org/mine:kept"]},
    ]
    fake_docker.stored = [*old, *kept]
    await supervisor.apply("browser", _spec())
    await supervisor.apply("other", _spec(image=f"{name}@sha256:{'3' * 64}"))
    await supervisor.stop_addon("other")

    previous = f"{name}:0.1.0@sha256:{'a' * 64}"
    gone = await supervisor.remove_old_images("browser", previous)
    assert gone == [f"sha256:{'1' * 64}", f"sha256:{'2' * 64}"]
    assert [image["Id"] for image in fake_docker.stored] == [image["Id"] for image in kept]


@pytest.mark.parametrize(
    ("name", "previous"),
    [
        # An image of somebody else may be there for something else.
        ("docker.io/library/redis", "a"),
        # The same version again: which one is there to go back to is not known.
        ("ghcr.io/byte5ai/palaia-browser", "b"),
        ("ghcr.io/byte5ai/palaia-browser", "e"),
    ],
)
async def test_no_image_goes_when_it_is_not_certain(
    engine: DockerEngine, fake_docker: FakeDocker, name: str, previous: str
) -> None:
    supervisor = await _supervisor(engine, fake_docker, hub="host")
    fake_docker.stored = [_stored(c, n, name) for c, n in (("1", 10), ("a", 30), ("b", 40))]
    await supervisor.apply("browser", _spec(image=f"{name}@{DIGEST}"))
    assert await supervisor.remove_old_images("browser", f"{name}@sha256:{previous * 64}") == []
    assert len(fake_docker.stored) == 3


async def test_the_hub_knows_every_network_before_anything_starts_on_it(
    engine: DockerEngine, fake_docker: FakeDocker, monkeypatch: pytest.MonkeyPatch
) -> None:
    """Issue #1450: the hub refuses callers by the networks it was told."""
    reported: list[AddonNetwork] = []

    def report(networks: list[AddonNetwork]) -> None:
        reported[:] = networks

    def existing() -> set[str]:
        return {n["IPAM"]["Config"][0]["Subnet"] for n in fake_docker.networks.values()}

    started: list[str] = []
    start = engine.start_container

    async def checked_start(container_id: str) -> None:
        assert {n.subnet for n in reported} == existing()
        started.append(container_id)
        await start(container_id)

    monkeypatch.setattr(engine, "start_container", checked_start)
    supervisor = AddonSupervisor(engine, hub_container=None, on_networks=report)
    await supervisor.start()
    assert reported == []
    await supervisor.apply("browser", _spec(network=True))
    routed = {"image": IMAGE, "script": "print(1)", "network": True, "route": {"env": {}}}
    await supervisor.run_job("agent-a", JobSpec.model_validate(routed))
    await supervisor.run_job("agent-a", JobSpec.model_validate({**routed, "route": None}))
    assert len(started) == 3
    assert len(reported) == 2 and all(n.gateway for n in reported)
    await supervisor.remove("browser")
    assert reported == []


async def test_nothing_starts_on_a_network_the_hub_could_not_be_told_about(
    engine: DockerEngine, fake_docker: FakeDocker
) -> None:
    def report(networks: list[AddonNetwork]) -> None:
        if networks:
            raise OSError("no space left on device")

    supervisor = AddonSupervisor(engine, hub_container=None, on_networks=report)
    await supervisor.start()
    for _ in range(2):
        with pytest.raises(OSError, match="no space"):
            await supervisor.apply("browser", _spec())
        assert fake_docker.networks == {} and fake_docker.containers == {}


async def test_networks_that_go_without_the_supervisor_are_reported_too(
    engine: DockerEngine, fake_docker: FakeDocker
) -> None:
    """Issue #1450: Docker may give their addresses to somebody else's network."""
    reports: list[list[AddonNetwork]] = []
    supervisor = AddonSupervisor(engine, hub_container=None, on_networks=reports.append)
    await supervisor.start()
    await supervisor.apply("browser", _spec())
    told = len(reports)
    assert reports[-1]
    task = asyncio.create_task(supervisor.keep_networks_reported(interval=0.01))
    try:
        await _rounds(fake_docker, 3)
        assert len(reports) == told, "reported although nothing changed"
        fake_docker.networks.clear()
        await _rounds(fake_docker, 3)
        assert reports[told:] == [[]]
    finally:
        task.cancel()


async def test_a_failing_report_is_logged_once_and_tried_again(
    engine: DockerEngine, fake_docker: FakeDocker, caplog: pytest.LogCaptureFixture
) -> None:
    reported: list[list[AddonNetwork]] = []
    full = False

    def report(networks: list[AddonNetwork]) -> None:
        if full:
            raise OSError("no space left on device")
        reported.append(networks)

    supervisor = AddonSupervisor(engine, hub_container=None, on_networks=report)
    await supervisor.start()
    await supervisor.apply("browser", _spec())
    full = True
    fake_docker.networks.clear()
    task = asyncio.create_task(supervisor.keep_networks_reported(interval=0.01))
    try:
        await _rounds(fake_docker, 4)
        assert reported[-1] != []
        assert sum("no space left" in r.getMessage() for r in caplog.records) == 1
        full = False
        await _rounds(fake_docker, 3)
        assert reported[-1] == []
    finally:
        task.cancel()


async def _rounds(fake: FakeDocker, count: int) -> None:
    """Wait until the networks were listed ``count`` more times."""

    def listed() -> int:
        return sum(
            "GET" in call and call.partition("?")[0].endswith("/networks") for call in fake.calls
        )

    until = listed() + count
    async with asyncio.timeout(5):
        while listed() < until:
            await asyncio.sleep(0.005)
