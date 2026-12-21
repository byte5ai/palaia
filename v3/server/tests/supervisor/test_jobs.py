"""SPEC-704 script steps: one-shot job containers under ADR-008's posture.

The policy half checks the ``containers/create`` body against the rules
ADR-008 sets for add-ons (and the stricter ones a job adds: no hub network,
no network at all unless asked). The service half runs a job against the
fake Docker Engine and checks what was actually sent and what is left over.
"""

from __future__ import annotations

import asyncio
import collections
import contextlib
from typing import Any

import pytest
from pydantic import ValidationError

from palaia_hub.supervisor.docker_api import DockerEngine
from palaia_hub.supervisor.policy import (
    EGRESS_NETWORK,
    JOB_LABEL,
    JOB_MAX_OUTPUT,
    JOB_RUN_LABEL,
    JobSpec,
    PolicyError,
    is_managed,
    job_container_create_body,
    job_volume_name,
)
from palaia_hub.supervisor.service import AddonSupervisor

from .conftest import FakeDocker

DIGEST = "sha256:" + "c" * 64
IMAGE = f"python:3.13-alpine@{DIGEST}"
KEY = "agent-watcher"


def _job(**overrides: Any) -> JobSpec:
    fields: dict[str, Any] = {"image": IMAGE, "script": "print('hi')"}
    fields.update(overrides)
    return JobSpec.model_validate(fields)


# ------------------------------------------------------------------ policy


@pytest.mark.parametrize(
    "field",
    ["privileged", "binds", "devices", "cap_add", "ports", "env", "user", "network_mode"],
)
def test_a_job_spec_cannot_express_anything_beyond_its_fields(field: str) -> None:
    with pytest.raises(ValidationError):
        _job(**{field: "x"})


@pytest.mark.parametrize("image", ["python:3.13-alpine", "python", "python@sha256:short"])
def test_a_job_image_must_be_pinned_to_a_digest(image: str) -> None:
    with pytest.raises(ValidationError):
        _job(image=image)


def test_script_and_timeout_are_bounded() -> None:
    with pytest.raises(ValidationError):
        _job(script="")
    with pytest.raises(ValidationError):
        _job(script="x" * 8001)
    with pytest.raises(ValidationError):
        _job(script="a\x00b")
    with pytest.raises(ValidationError):
        _job(timeout_seconds=601)


def test_the_job_body_has_adr_008_posture_and_no_network() -> None:
    body = job_container_create_body(KEY, _job())
    host = body["HostConfig"]
    assert host["Privileged"] is False
    assert host["CapDrop"] == ["ALL"]
    assert host["CapAdd"] == []
    assert host["SecurityOpt"] == ["no-new-privileges:true"]
    assert host["ReadonlyRootfs"] is True
    assert host["PortBindings"] == {}
    assert host["PublishAllPorts"] is False
    assert host["Devices"] == []
    assert host["Binds"] == []
    assert host["IpcMode"] == "private"
    assert "PidMode" not in host and "UsernsMode" not in host
    assert host["RestartPolicy"] == {"Name": "no"}
    assert host["Memory"] == host["MemorySwap"] == 256 * 1024 * 1024
    assert host["PidsLimit"] == 64
    # No network at all: not the add-on networks the hub joins, not egress.
    assert host["NetworkMode"] == "none"
    assert body["NetworkDisabled"] is True
    # Only the agent's own named volume, never a host path.
    assert host["Mounts"] == [
        {"Type": "volume", "Source": job_volume_name(KEY), "Target": "/data", "ReadOnly": False}
    ]
    assert "ExposedPorts" not in body
    assert body["Image"] == IMAGE
    assert is_managed(body["Labels"])
    assert body["Labels"][JOB_LABEL] == KEY


def test_internet_access_is_the_egress_network_only() -> None:
    body = job_container_create_body(KEY, _job(network=True))
    assert body["HostConfig"]["NetworkMode"] == EGRESS_NETWORK
    assert body["NetworkDisabled"] is False
    closed = job_container_create_body(KEY, _job())
    for one in (body, closed):
        one["HostConfig"].pop("NetworkMode")
        one.pop("NetworkDisabled")
    assert body == closed


def test_the_script_travels_in_the_environment_and_runs_isolated() -> None:
    body = job_container_create_body(KEY, _job(script="import sys\nprint(sys.argv)"))
    assert body["Env"] == ["PALAIA_SCRIPT=import sys\nprint(sys.argv)"]
    assert body["Cmd"][:2] == ["python3", "-I"]
    assert "Entrypoint" not in body


@pytest.mark.parametrize("key", ["", "Agent", "a/b", "../x"])
def test_job_keys_are_checked(key: str) -> None:
    with pytest.raises(PolicyError):
        job_container_create_body(key, _job())


# ----------------------------------------------------------------- service


async def _supervisor(engine: DockerEngine) -> AddonSupervisor:
    supervisor = AddonSupervisor(engine, hub_container=None)
    await supervisor.start()
    return supervisor


@pytest.mark.anyio
async def test_a_job_runs_and_leaves_only_its_volume(
    engine: DockerEngine, fake_docker: FakeDocker
) -> None:
    fake_docker.job_stdout = "page changed\n"
    fake_docker.job_stderr = "a warning\n"
    supervisor = await _supervisor(engine)
    result = await supervisor.run_job(KEY, _job())
    assert result.exit_code == 0
    assert result.output == "page changed\n"
    assert result.errors == "a warning\n"
    assert result.timed_out is False
    assert fake_docker.pulls == [IMAGE]
    [created] = fake_docker.created
    assert created == job_container_create_body(KEY, _job())
    # The container is gone; the agent's volume stays for its next run.
    assert not [n for n in fake_docker.containers if n.startswith("palaia-job-")]
    assert job_volume_name(KEY) in fake_docker.volumes
    assert EGRESS_NETWORK not in fake_docker.networks


@pytest.mark.anyio
async def test_a_job_with_internet_access_releases_the_egress_network(
    engine: DockerEngine, fake_docker: FakeDocker
) -> None:
    supervisor = await _supervisor(engine)
    await supervisor.run_job(KEY, _job(network=True))
    assert fake_docker.created[0]["HostConfig"]["NetworkMode"] == EGRESS_NETWORK
    # Created for the job, and gone with it (no add-on uses it).
    assert any("POST /v1.51/networks/create" in c for c in fake_docker.calls)
    assert EGRESS_NETWORK not in fake_docker.networks


@pytest.mark.anyio
async def test_a_failing_job_reports_its_exit_code(
    engine: DockerEngine, fake_docker: FakeDocker
) -> None:
    fake_docker.job_exit_code = 3
    fake_docker.job_stderr = "Traceback: boom\n"
    supervisor = await _supervisor(engine)
    result = await supervisor.run_job(KEY, _job())
    assert result.exit_code == 3
    assert "boom" in result.errors


@pytest.mark.anyio
async def test_output_is_capped(engine: DockerEngine, fake_docker: FakeDocker) -> None:
    fake_docker.job_stdout = "x" * (JOB_MAX_OUTPUT + 500)
    supervisor = await _supervisor(engine)
    result = await supervisor.run_job(KEY, _job())
    assert len(result.output) == JOB_MAX_OUTPUT


@pytest.mark.anyio
async def test_a_job_past_its_time_is_stopped_and_removed(
    engine: DockerEngine, fake_docker: FakeDocker, monkeypatch: pytest.MonkeyPatch
) -> None:
    async def never(container_id: str, *, timeout: float) -> int:
        await asyncio.sleep(3600)
        return 0

    monkeypatch.setattr(engine, "wait_container", never)
    supervisor = await _supervisor(engine)
    result = await supervisor.run_job(KEY, _job(timeout_seconds=1))
    assert result.timed_out is True
    assert any(c.endswith("/stop") for c in fake_docker.calls)
    assert not [n for n in fake_docker.containers if n.startswith("palaia-job-")]


@pytest.mark.anyio
async def test_job_data_is_removed_and_foreign_volumes_are_left_alone(
    engine: DockerEngine, fake_docker: FakeDocker
) -> None:
    supervisor = await _supervisor(engine)
    await supervisor.run_job(KEY, _job())
    await supervisor.remove_job_data(KEY)
    assert job_volume_name(KEY) not in fake_docker.volumes
    # Nothing to remove is fine.
    await supervisor.remove_job_data(KEY)

    fake_docker.volumes[job_volume_name("agent-other")] = {
        "Name": job_volume_name("agent-other"),
        "Labels": {},
    }
    with pytest.raises(PolicyError):
        await supervisor.remove_job_data("agent-other")
    with pytest.raises(PolicyError):
        await supervisor.run_job("agent-other", _job())
    assert job_volume_name("agent-other") in fake_docker.volumes


@pytest.mark.anyio
async def test_stopping_a_job_stops_its_running_container_and_no_other(
    engine: DockerEngine, fake_docker: FakeDocker, monkeypatch: pytest.MonkeyPatch
) -> None:
    """SPEC-704: an agent run that ends while its script step runs stops it
    (the run's time was up, the hub stopped, the agent was deleted)."""
    stopped: dict[str, asyncio.Event] = collections.defaultdict(asyncio.Event)
    real_stop = engine.stop_container

    async def wait_for_stop(container_id: str, *, timeout: float) -> int:
        await stopped[container_id].wait()
        return 137

    async def stop(container_id: str, *, seconds: int = 10) -> None:
        await real_stop(container_id, seconds=seconds)
        stopped[container_id].set()

    monkeypatch.setattr(engine, "wait_container", wait_for_stop)
    monkeypatch.setattr(engine, "stop_container", stop)
    supervisor = await _supervisor(engine)
    other = asyncio.create_task(supervisor.run_job("agent-other", _job(timeout_seconds=600)))
    job = asyncio.create_task(supervisor.run_job(KEY, _job(timeout_seconds=600)))
    while len([n for n in fake_docker.containers if n.startswith("palaia-job-")]) < 2:
        await asyncio.sleep(0.01)
    other_name = next(n for n in fake_docker.containers if "agent-other" in n)

    await supervisor.stop_job(KEY)

    result = await asyncio.wait_for(job, 5)
    assert result.exit_code == 137
    assert not [n for n in fake_docker.containers if n.startswith(f"palaia-job-{KEY}-")]
    # The other agent's step is untouched.
    assert fake_docker.containers[other_name]["State"]["Running"] is True
    other.cancel()
    with contextlib.suppress(asyncio.CancelledError, Exception):
        await other


@pytest.mark.anyio
async def test_a_late_stop_of_one_run_leaves_the_next_runs_step_running(
    engine: DockerEngine, fake_docker: FakeDocker, monkeypatch: pytest.MonkeyPatch
) -> None:
    """#1149: the stop of an ended run arrives while the agent's next run
    has a step going; only the ended run's containers stop."""
    stopped: dict[str, asyncio.Event] = collections.defaultdict(asyncio.Event)
    real_stop = engine.stop_container

    async def wait_for_stop(container_id: str, *, timeout: float) -> int:
        await stopped[container_id].wait()
        return 137

    async def stop(container_id: str, *, seconds: int = 10) -> None:
        await real_stop(container_id, seconds=seconds)
        stopped[container_id].set()

    monkeypatch.setattr(engine, "wait_container", wait_for_stop)
    monkeypatch.setattr(engine, "stop_container", stop)
    supervisor = await _supervisor(engine)
    job = asyncio.create_task(supervisor.run_job(KEY, _job(run="watcher-8", timeout_seconds=600)))
    while not [n for n in fake_docker.containers if n.startswith(f"palaia-job-{KEY}-")]:
        await asyncio.sleep(0.01)
    [name] = [n for n in fake_docker.containers if n.startswith(f"palaia-job-{KEY}-")]
    assert fake_docker.containers[name]["Config"]["Labels"][JOB_RUN_LABEL] == "watcher-8"

    await supervisor.stop_job(KEY, "watcher-7")
    await asyncio.sleep(0.05)
    assert fake_docker.containers[name]["State"]["Running"] is True
    assert not job.done()

    await supervisor.stop_job(KEY, "watcher-8")
    result = await asyncio.wait_for(job, 5)
    assert result.exit_code == 137


@pytest.mark.anyio
async def test_a_step_stopped_while_its_image_downloads_never_starts(
    engine: DockerEngine, fake_docker: FakeDocker, monkeypatch: pytest.MonkeyPatch
) -> None:
    """#1090: the run ended while the image was still being fetched; the
    stop found no container then, and none may start afterwards."""
    supervisor = await _supervisor(engine)
    downloading = asyncio.Event()
    downloaded = asyncio.Event()
    plain_pull = engine.pull

    async def slow_pull(image: str) -> None:
        downloading.set()
        await downloaded.wait()
        await plain_pull(image)

    monkeypatch.setattr(engine, "pull", slow_pull)
    job = asyncio.create_task(supervisor.run_job(KEY, _job(run="watcher-7")))
    await downloading.wait()
    await supervisor.stop_job(KEY, "watcher-7")
    downloaded.set()
    result = await job
    assert result.exit_code != 0 and "stopped before the step started" in result.errors
    assert fake_docker.created == []
    # The agent's next run is not affected.
    assert (await supervisor.run_job(KEY, _job(run="watcher-8"))).exit_code == 0


@pytest.mark.anyio
async def test_a_stop_that_arrives_before_its_step_keeps_the_step_from_starting(
    engine: DockerEngine, fake_docker: FakeDocker
) -> None:
    supervisor = await _supervisor(engine)
    await supervisor.stop_job(KEY, "watcher-9")
    result = await supervisor.run_job(KEY, _job(run="watcher-9"))
    assert result.exit_code != 0
    assert fake_docker.pulls == [] and fake_docker.created == []
