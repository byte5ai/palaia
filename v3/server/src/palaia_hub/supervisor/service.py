"""The add-on lifecycle, on top of the Docker Engine API (ADR-008 Decision 2/3/5).

Every operation is addressed by add-on key, never by container id, and
every existing object it touches must carry the supervisor's labels for
that key (:func:`~palaia_hub.supervisor.policy.is_managed`). The one
foreign container it acts on is the hub itself, named by the supervisor's
own configuration (``PALAIA_HUB_CONTAINER``), never by a request: it is
joined to each add-on network so a hub on a bridge network can reach its
add-ons by name. A hub on the host network reaches them by address without
joining (verified on Docker 29: the host reaches a container on an
``internal`` network, the container still has no egress).

A hub that runs on another daemon but shares this daemon's network
namespace (the Umbrel package, where the supervisor drives a Docker daemon
of its own) is declared with ``PALAIA_HUB_NETWORK=host`` instead of a hub
container: it reaches add-ons by address exactly like a host-network hub.
"""

from __future__ import annotations

import asyncio
import contextlib
import logging
import secrets
from collections import defaultdict, deque
from typing import Any, Literal

from pydantic import BaseModel, ConfigDict

from .docker_api import DockerAPIError, DockerEngine
from .policy import (
    ADDON_LABEL,
    EGRESS_NETWORK,
    JOB_LABEL,
    JOB_MAX_OUTPUT,
    JOB_RUN_LABEL,
    MANAGED_LABEL,
    MANAGED_VALUE,
    PORT_LABEL,
    SPEC_LABEL,
    WEB_PORT_LABEL,
    AddonSpec,
    JobResult,
    JobSpec,
    PolicyError,
    check_key,
    container_create_body,
    container_name,
    egress_network_create_body,
    is_managed,
    job_container_create_body,
    job_container_name,
    job_volume_create_body,
    job_volume_name,
    network_create_body,
    network_name,
    volume_create_body,
    volume_name,
)

logger = logging.getLogger("palaia_hub.supervisor")

STOP_SECONDS = 10
MAX_LOG_LINES = 1000
#: The most of an image health check's last output passed on, in characters.
#: It comes from inside the container: the hub reads it as untrusted text.
MAX_HEALTH_OUTPUT = 4096

#: Stopped runs remembered per job owner (a run has at most a few steps).
STOPPED_RUNS_KEPT = 32
#: What a job of a stopped run answers instead of running.
_STOPPED_BEFORE_START = JobResult(
    exit_code=-1, errors="the run this step belonged to was stopped before the step started."
)


class AddonStatus(BaseModel):
    """What the hub learns about one add-on."""

    model_config = ConfigDict(extra="forbid")

    key: str
    #: Docker's container state, or ``missing`` when there is no container.
    state: str
    #: The image health check's verdict, when the image declares one.
    health: str | None = None
    image: str | None = None
    #: The host name or address the hub connects to, without port.
    address: str | None = None
    port: int | None = None
    web_port: int | None = None
    network: bool = False
    spec: str | None = None
    exit_code: int | None = None
    error: str | None = None


class SupervisorInfo(BaseModel):
    model_config = ConfigDict(extra="forbid")

    docker_version: str
    api_version: str
    hub_container: str | None
    hub_network: Literal["host", "bridge", "unknown"]


def _label_port(labels: dict[str, str], name: str) -> int | None:
    value = labels.get(name, "")
    return int(value) if value.isdigit() else None


class AddonSupervisor:
    """Applies add-on specs to Docker under the fixed rules of :mod:`.policy`."""

    def __init__(
        self,
        engine: DockerEngine,
        *,
        hub_container: str | None,
        hub_on_daemon_network: bool = False,
    ) -> None:
        if hub_container and hub_on_daemon_network:
            raise ValueError("name the hub container or declare its network, not both")
        self.engine = engine
        self.hub_container = hub_container or None
        self.hub_on_daemon_network = hub_on_daemon_network
        self._locks: defaultdict[str, asyncio.Lock] = defaultdict(asyncio.Lock)
        #: Runs whose jobs were stopped, newest last, per job owner: a job of
        #: such a run that is still fetching its image never starts.
        self._stopped_runs: defaultdict[str, deque[str]] = defaultdict(
            lambda: deque(maxlen=STOPPED_RUNS_KEPT)
        )
        # The egress network is shared by every add-on with the `network`
        # permission: creating it and joining a container to it must not
        # interleave with removing it once no add-on uses it.
        self._egress_lock = asyncio.Lock()
        self._daemon: dict[str, Any] = {}

    async def start(self) -> None:
        self._daemon = await self.engine.negotiate()
        await self.attach_hub()

    # ------------------------------------------------------------- hub

    async def _hub(self) -> dict[str, Any] | None:
        if self.hub_container is None:
            return None
        return await self.engine.inspect_container(self.hub_container)

    async def hub_network(self) -> Literal["host", "bridge", "unknown"]:
        if self.hub_on_daemon_network:
            return "host"
        hub = await self._hub()
        if hub is None:
            return "unknown"
        mode = str((hub.get("HostConfig") or {}).get("NetworkMode", ""))
        return "host" if mode == "host" else "bridge"

    async def info(self) -> SupervisorInfo:
        return SupervisorInfo(
            docker_version=str(self._daemon.get("Version", "")),
            api_version=str(self._daemon.get("ApiVersion", "")),
            hub_container=self.hub_container,
            hub_network=await self.hub_network(),
        )

    async def _attach_hub_to(self, network: str) -> None:
        hub = await self._hub()
        if hub is None:
            return
        if str((hub.get("HostConfig") or {}).get("NetworkMode", "")) == "host":
            return
        joined = (hub.get("NetworkSettings") or {}).get("Networks") or {}
        if network in joined:
            return
        await self.engine.connect_network(network, str(hub["Id"]))

    async def attach_hub(self) -> None:
        """Join the hub to every add-on network (after the hub was replaced)."""
        if self.hub_container is None:
            return
        for container in await self.engine.list_containers(
            label=f"{MANAGED_LABEL}={MANAGED_VALUE}"
        ):
            key = (container.get("Labels") or {}).get(ADDON_LABEL)
            if not key:
                continue
            try:
                await self._attach_hub_to(network_name(key))
            except (DockerAPIError, PolicyError) as exc:
                logger.warning("could not join the hub to %s: %s", key, exc)

    # ------------------------------------------------------- resolving

    async def resolve(self, image: str) -> str:
        """``image`` pinned to its current registry digest."""
        if "@sha256:" in image:
            return image
        digest = await self.engine.remote_digest(image)
        return f"{image}@{digest}"

    # -------------------------------------------------------- lifecycle

    async def _ensure_volume(self, key: str) -> None:
        name = volume_name(key)
        existing = await self.engine.inspect_volume(name)
        if existing is None:
            await self.engine.create_volume(volume_create_body(key))
        elif not is_managed(existing.get("Labels"), key):
            raise PolicyError(f"a volume named {name} exists and palaia did not create it.")

    async def _ensure_network(self, key: str) -> None:
        name = network_name(key)
        existing = await self.engine.inspect_network(name)
        if existing is None:
            await self.engine.create_network(network_create_body(key))
            return
        if not is_managed(existing.get("Labels"), key):
            raise PolicyError(f"a network named {name} exists and palaia did not create it.")
        if not existing.get("Internal"):
            raise PolicyError(f"the network {name} is not internal; remove the add-on first.")

    async def _ensure_egress(self) -> None:
        existing = await self.engine.inspect_network(EGRESS_NETWORK)
        if existing is None:
            await self.engine.create_network(egress_network_create_body())
        elif not is_managed(existing.get("Labels")):
            raise PolicyError(
                f"a network named {EGRESS_NETWORK} exists and palaia did not create it."
            )

    async def _release_egress(self) -> None:
        """Remove the egress network once no add-on uses it any more.

        Stopped add-ons count: they join it again when they start. Docker
        lists a stopped container's networks too, while the network's own
        view shows running ones only, so the containers are asked.
        """
        async with self._egress_lock:
            for container in await self.engine.list_containers(
                label=f"{MANAGED_LABEL}={MANAGED_VALUE}"
            ):
                networks = (container.get("NetworkSettings") or {}).get("Networks") or {}
                if EGRESS_NETWORK in networks:
                    return
            existing = await self.engine.inspect_network(EGRESS_NETWORK)
            if existing is None or not is_managed(existing.get("Labels")):
                return
            try:
                await self.engine.remove_network(EGRESS_NETWORK)
            except DockerAPIError as exc:
                # Cleanup only: the add-on itself is gone either way.
                logger.warning("could not remove %s: %s", EGRESS_NETWORK, exc)

    async def _managed_container(self, key: str) -> dict[str, Any] | None:
        existing = await self.engine.inspect_container(container_name(key))
        if existing is None:
            return None
        if not is_managed((existing.get("Config") or {}).get("Labels"), key):
            raise PolicyError(
                f"a container named {container_name(key)} exists and palaia did not create it."
            )
        return existing

    async def _stop_and_remove(self, existing: dict[str, Any]) -> None:
        """Stop a running add-on with its grace period, then remove it.

        Removing a running container outright kills it (SIGKILL), so its own
        shutdown never runs: the browser add-on's Chromium would lose what
        it had not yet written to its profile, such as a sign-in made just
        before an update (#807). A stop sends SIGTERM first and waits up to
        :data:`STOP_SECONDS`.
        """
        container_id = str(existing["Id"])
        if (existing.get("State") or {}).get("Running"):
            await self.engine.stop_container(container_id, seconds=STOP_SECONDS)
        await self.engine.remove_container(container_id)

    async def apply(self, key: str, spec: AddonSpec) -> AddonStatus:
        """Make add-on ``key`` run exactly ``spec``: create, keep, or recreate."""
        check_key(key)
        async with self._locks[key]:
            if await self.engine.inspect_image(spec.image) is None:
                await self.engine.pull(spec.image)
            await self._ensure_volume(key)
            await self._ensure_network(key)
            existing = await self._managed_container(key)
            fingerprint = spec.fingerprint()
            if existing is not None:
                labels = (existing.get("Config") or {}).get("Labels") or {}
                if labels.get(SPEC_LABEL) == fingerprint:
                    # The label is set when the container is created, before
                    # it is joined to the egress network and started (#1047):
                    # an apply cut off in between is finished here.
                    networks = (existing.get("NetworkSettings") or {}).get("Networks") or {}
                    if spec.network and EGRESS_NETWORK not in networks:
                        async with self._egress_lock:
                            await self._ensure_egress()
                            await self.engine.connect_network(EGRESS_NETWORK, str(existing["Id"]))
                    if not (existing.get("State") or {}).get("Running"):
                        await self.engine.start_container(str(existing["Id"]))
                    await self._attach_hub_to(network_name(key))
                    return await self._status(key)
                await self._stop_and_remove(existing)
            container_id = await self.engine.create_container(
                container_name(key), container_create_body(key, spec)
            )
            if spec.network:
                async with self._egress_lock:
                    await self._ensure_egress()
                    await self.engine.connect_network(EGRESS_NETWORK, container_id)
            elif existing is not None:
                # The add-on may have had the permission before this spec.
                await self._release_egress()
            await self.engine.start_container(container_id)
            await self._attach_hub_to(network_name(key))
            return await self._status(key)

    async def start_addon(self, key: str) -> AddonStatus:
        async with self._locks[check_key(key)]:
            existing = await self._managed_container(key)
            if existing is None:
                raise PolicyError(f"no add-on {key!r} is installed.")
            await self.engine.start_container(str(existing["Id"]))
            await self._attach_hub_to(network_name(key))
            return await self._status(key)

    async def stop_addon(self, key: str) -> AddonStatus:
        async with self._locks[check_key(key)]:
            existing = await self._managed_container(key)
            if existing is None:
                raise PolicyError(f"no add-on {key!r} is installed.")
            await self.engine.stop_container(str(existing["Id"]), seconds=STOP_SECONDS)
            return await self._status(key)

    async def remove(self, key: str, *, keep_data: bool = False) -> None:
        """Remove the add-on's container and network, and its data unless kept."""
        async with self._locks[check_key(key)]:
            existing = await self._managed_container(key)
            if existing is not None:
                await self._stop_and_remove(existing)
            network = await self.engine.inspect_network(network_name(key))
            if network is not None and is_managed(network.get("Labels"), key):
                # Whatever is still attached (the hub, when it was joined) is
                # detached first; Docker refuses to remove a network in use and
                # to detach a container that is not attached (a host-network
                # hub never is).
                for container_id in network.get("Containers") or {}:
                    await self.engine.disconnect_network(network_name(key), str(container_id))
                await self.engine.remove_network(network_name(key))
            await self._release_egress()
            if not keep_data:
                volume = await self.engine.inspect_volume(volume_name(key))
                if volume is not None and is_managed(volume.get("Labels"), key):
                    await self.engine.remove_volume(volume_name(key))

    async def volume_exists(self, key: str) -> bool:
        """Whether the add-on's data volume (one this supervisor made) is there.

        The hub asks before an install, so an install that fails removes only
        a volume it created, never data an earlier install kept (#996).
        """
        async with self._locks[check_key(key)]:
            volume = await self.engine.inspect_volume(volume_name(key))
            return volume is not None and is_managed(volume.get("Labels"), key)

    async def logs(self, key: str, *, tail: int = 200) -> str:
        existing = await self._managed_container(check_key(key))
        if existing is None:
            raise PolicyError(f"no add-on {key!r} is installed.")
        return await self.engine.container_logs(
            str(existing["Id"]), tail=max(1, min(tail, MAX_LOG_LINES))
        )

    async def health_output(self, key: str) -> str | None:
        """What the image's health check printed when it last passed, while it runs.

        ``None`` when it does not run, its image declares no health check,
        or no check has passed and printed something yet. The browser add-on reports
        the state of its route there (issue #1204); the supervisor passes
        the text on unread, cut to :data:`MAX_HEALTH_OUTPUT` characters.

        Read without the add-on's lock, as :meth:`logs` is (#1207): an
        :meth:`apply` holds it through a whole image pull, and the hub asks
        for this on every listing of the installed add-ons.
        """
        attrs = await self._managed_container(check_key(key))
        if attrs is None:
            return None
        state = attrs.get("State") or {}
        if not state.get("Running"):
            return None
        log = (state.get("Health") or {}).get("Log")
        if not isinstance(log, list):
            return None
        # The last check that passed (#1208): a failed one prints why it
        # failed, not the route, and must not hide the route reported before.
        passed = [entry for entry in log if isinstance(entry, dict) and entry.get("ExitCode") == 0]
        if not passed:
            return None
        output = passed[-1].get("Output")
        if not isinstance(output, str) or not output.strip():
            return None
        return output.strip()[:MAX_HEALTH_OUTPUT]

    # ------------------------------------------------------------- jobs

    async def _ensure_job_volume(self, key: str) -> None:
        name = job_volume_name(key)
        existing = await self.engine.inspect_volume(name)
        if existing is None:
            await self.engine.create_volume(job_volume_create_body(key))
        elif (existing.get("Labels") or {}).get(JOB_LABEL) != key or not is_managed(
            existing.get("Labels")
        ):
            raise PolicyError(f"a volume named {name} exists and palaia did not create it.")

    async def run_job(self, key: str, spec: JobSpec) -> JobResult:
        """Run one script step to its end in a one-shot container (SPEC-704).

        The container is created from :func:`~.policy.job_container_create_body`
        only, waited for (killed at ``spec.timeout_seconds``), read and
        removed. Jobs of one owner run one at a time.
        """
        check_key(key)
        if self._stopped(key, spec):
            return _STOPPED_BEFORE_START
        async with self._locks[f"job:{key}"]:
            if await self.engine.inspect_image(spec.image) is None:
                await self.engine.pull(spec.image)
            await self._ensure_job_volume(key)
            # The image download can take minutes; a run stopped meanwhile
            # gets no container (#1090).
            if self._stopped(key, spec):
                return _STOPPED_BEFORE_START
            if spec.network:
                async with self._egress_lock:
                    await self._ensure_egress()
            try:
                started = await self._run_job_container(key, spec)
                if started is None:
                    return _STOPPED_BEFORE_START
                exit_code, output, errors, timed_out = started
            finally:
                if spec.network:
                    await self._release_egress()
            return JobResult(
                exit_code=exit_code,
                output=output[-JOB_MAX_OUTPUT:],
                errors=errors[-JOB_MAX_OUTPUT:],
                timed_out=timed_out,
            )

    def _stopped(self, key: str, spec: JobSpec) -> bool:
        return bool(spec.run) and spec.run in self._stopped_runs[key]

    async def stop_job(self, key: str, run: str = "") -> None:
        """Stop ``key``'s running job containers now (SPEC-704: the run that
        started them ended). Never waits for the job's lock: the job holding
        it is the one being stopped; :meth:`run_job` then reads and removes
        the container as usual. With ``run``, only that run's containers
        stop (a stop that arrives late never reaches the next run's step,
        #1149), and a job of that run that has not started yet (its image
        still downloading, or its request not yet arrived) never starts."""
        check_key(key)
        if run:
            self._stopped_runs[key].append(run)
        for item in await self.engine.list_containers(label=f"{JOB_LABEL}={key}"):
            labels = item.get("Labels") or {}
            if labels.get(JOB_LABEL) != key or not is_managed(labels):
                continue
            if run and labels.get(JOB_RUN_LABEL) != run:
                continue
            with contextlib.suppress(DockerAPIError):
                await self.engine.stop_container(str(item["Id"]), seconds=1)

    async def remove_job_data(self, key: str) -> None:
        """Remove a job owner's volume (its agent was deleted)."""
        check_key(key)
        async with self._locks[f"job:{key}"]:
            name = job_volume_name(key)
            existing = await self.engine.inspect_volume(name)
            if existing is None:
                return
            labels = existing.get("Labels") or {}
            if labels.get(JOB_LABEL) != key or not is_managed(labels):
                raise PolicyError(f"a volume named {name} exists and palaia did not create it.")
            await self.engine.remove_volume(name)

    async def _run_job_container(
        self, key: str, spec: JobSpec
    ) -> tuple[int, str, str, bool] | None:
        """Create, start, wait for and remove one job container; ``None``
        when its run was stopped before it could start."""
        name = job_container_name(key, secrets.token_hex(4))
        container_id = await self.engine.create_container(
            name, job_container_create_body(key, spec)
        )
        timed_out = False
        try:
            if self._stopped(key, spec):
                return None
            await self.engine.start_container(container_id)
            if self._stopped(key, spec):
                # Stopped while it was being started: a stop that looked
                # before the start found nothing to stop.
                await self.engine.stop_container(container_id, seconds=1)
            try:
                exit_code = await asyncio.wait_for(
                    self.engine.wait_container(container_id, timeout=spec.timeout_seconds),
                    timeout=spec.timeout_seconds,
                )
            except TimeoutError:
                timed_out = True
                exit_code = -1
                await self.engine.stop_container(container_id, seconds=1)
            output = await self.engine.container_output(container_id, stream="stdout")
            errors = await self.engine.container_output(container_id, stream="stderr")
        finally:
            await self.engine.remove_container(container_id)
        return exit_code, output, errors, timed_out

    # ----------------------------------------------------------- status

    async def _address(self, key: str, attrs: dict[str, Any]) -> str | None:
        if await self.hub_network() == "bridge":
            return container_name(key)
        networks = (attrs.get("NetworkSettings") or {}).get("Networks") or {}
        address = str((networks.get(network_name(key)) or {}).get("IPAddress") or "")
        return address or None

    async def _status(self, key: str) -> AddonStatus:
        attrs = await self._managed_container(key)
        if attrs is None:
            return AddonStatus(key=key, state="missing")
        state = attrs.get("State") or {}
        config = attrs.get("Config") or {}
        labels = config.get("Labels") or {}
        networks = (attrs.get("NetworkSettings") or {}).get("Networks") or {}
        running = bool(state.get("Running"))
        return AddonStatus(
            key=key,
            state=str(state.get("Status", "unknown")),
            health=((state.get("Health") or {}).get("Status") or None),
            image=str(config.get("Image") or "") or None,
            address=await self._address(key, attrs) if running else None,
            port=_label_port(labels, PORT_LABEL),
            web_port=_label_port(labels, WEB_PORT_LABEL),
            network=EGRESS_NETWORK in networks,
            spec=labels.get(SPEC_LABEL),
            exit_code=state.get("ExitCode") if not running else None,
            error=str(state.get("Error") or "") or None,
        )

    async def status(self, key: str) -> AddonStatus:
        check_key(key)
        async with self._locks[key]:
            return await self._status(key)

    async def list(self) -> list[AddonStatus]:
        keys = sorted(
            {
                str((c.get("Labels") or {}).get(ADDON_LABEL))
                for c in await self.engine.list_containers(label=f"{MANAGED_LABEL}={MANAGED_VALUE}")
                if (c.get("Labels") or {}).get(ADDON_LABEL)
            }
        )
        return [await self.status(key) for key in keys]


__all__ = ["AddonStatus", "AddonSupervisor", "SupervisorInfo"]
