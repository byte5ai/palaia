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

The network route (SPEC-709, ADR-008 amendment 2026-12-21): the supervisor
also runs the route gateway ``palaia-route`` from its own image, on a
network of its own with egress. An add-on or script step on a route gets
no egress network; the gateway joins its internal network under the alias
``palaia-route`` and is its only way out. Without the gateway, such an
add-on has no way out at all (fail closed).
"""

from __future__ import annotations

import asyncio
import contextlib
import logging
import re
import secrets
import socket
import time
from collections import defaultdict, deque
from collections.abc import Callable
from pathlib import Path
from typing import Any, Literal

from pydantic import BaseModel, ConfigDict

from ..netroute.common import (
    GATEWAY_ALIAS,
    GATEWAY_CONTAINER,
    GATEWAY_NETWORK,
    GATEWAY_PORT,
    GATEWAY_VOLUME,
)
from ..security.addon_origin import AddonNetwork
from .docker_api import DockerAPIError, DockerEngine
from .policy import (
    ADDON_LABEL,
    EGRESS_NETWORK,
    GATEWAY_CONFIG_LABEL,
    JOB_LABEL,
    JOB_MAX_OUTPUT,
    JOB_NETWORK_LABEL,
    JOB_RUN_LABEL,
    MANAGED_LABEL,
    MANAGED_VALUE,
    MEMORY_LABEL,
    OWN_ADDON_IMAGES,
    PORT_LABEL,
    ROUTE_LABEL,
    SPEC_LABEL,
    VOLUME_ID_LABEL,
    VOLUME_OWNER_LABEL,
    WEB_PORT_LABEL,
    AddonSpec,
    JobResult,
    JobSpec,
    PolicyError,
    check_key,
    container_create_body,
    container_name,
    egress_network_create_body,
    gateway_config_hash,
    gateway_config_json,
    gateway_network_create_body,
    gateway_volume_create_body,
    image_repository,
    is_gateway,
    is_managed,
    job_container_create_body,
    job_container_name,
    job_network_create_body,
    job_network_name,
    job_volume_create_body,
    job_volume_name,
    network_create_body,
    network_name,
    route_gateway_create_body,
    volume_create_body,
    volume_name,
)

#: The ``code`` of an answer that says an add-on's image could not be
#: downloaded: the hub tells the owner so in their language (#1293).
IMAGE_PULL_FAILED = "image_pull_failed"

logger = logging.getLogger("palaia_hub.supervisor")

STOP_SECONDS = 10
MAX_LOG_LINES = 1000
#: The most of an image health check's last output passed on, in characters.
#: It comes from inside the container: the hub reads it as untrusted text.
MAX_HEALTH_OUTPUT = 4096

#: Stopped runs remembered per job owner (a run has at most a few steps).
STOPPED_RUNS_KEPT = 32

#: How often the add-on networks are checked for changes made without the supervisor.
NETWORKS_REPORT_SECONDS = 30.0

#: What a job of a stopped run answers instead of running.
_STOPPED_BEFORE_START = JobResult(
    exit_code=-1, errors="the run this step belonged to was stopped before the step started."
)


class DataVolume(BaseModel):
    """An add-on's data volume, as it says itself (its Docker labels)."""

    #: ``None`` when a supervisor cannot say.
    exists: bool | None
    #: The volume's own id: given when it is created, never used again.
    #: Empty without one (made by rc23 or earlier, or no volume); ``None``
    #: from a supervisor that does not know ids.
    id: str | None = None
    #: The marketplace entry it was created for; empty when it does not say.
    owner: str = ""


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
    #: The hash of the network route it was created with (SPEC-709), or
    #: ``None`` without one.
    route: str | None = None
    exit_code: int | None = None
    error: str | None = None


class AddonMemory(BaseModel):
    """What one running add-on uses of its memory limit (issue #1350)."""

    model_config = ConfigDict(extra="ignore")

    key: str
    #: Memory the kernel cannot take back: programs, shared memory and the
    #: files in ``/tmp``, which count towards the limit. Not the file cache.
    used: int
    limit: int


class MemoryReport(BaseModel):
    """``GET /v1/memory``: every running add-on's memory, now."""

    model_config = ConfigDict(extra="ignore")

    #: When it was read, by the daemon's server (Unix seconds): the next
    #: request asks for what happened ``since`` then.
    at: int
    addons: list[AddonMemory]
    #: The add-ons in which the kernel ended a process because the memory
    #: was used up, since the time the request named.
    out_of_memory: list[str]


def memory_in_use(stats: dict[str, Any]) -> int | None:
    """The memory in use of one reading of the Docker stats, without the file
    cache the kernel gives back when it is needed; ``None`` without a value.

    ``file`` (cgroup v2) and ``total_cache`` (v1) include shared memory and
    tmpfs, which cannot be given back without swap: that part counts.
    """
    memory = stats.get("memory_stats") or {}
    usage = memory.get("usage")
    if not isinstance(usage, int):
        return None
    detail = memory.get("stats") or {}
    cache = int(detail.get("file", detail.get("total_cache", 0)))
    shared = int(detail.get("shmem", detail.get("total_shmem", 0)))
    return max(0, usage - max(0, cache - shared))


class ContainerIdentity(BaseModel):
    """``GET /v1/addons/{key}/container``: which container is the add-on's
    now, and since when. A container that was recreated has another id, one
    that was started again another start time."""

    model_config = ConfigDict(extra="forbid")

    container: str
    started_at: str = ""


class RouteGatewayStatus(BaseModel):
    """``GET /v1/route``: the route gateway (SPEC-709)."""

    model_config = ConfigDict(extra="forbid")

    state: Literal["running", "stopped", "missing"]
    #: Its address on :data:`GATEWAY_NETWORK`, where the hub and the host
    #: reach it; ``None`` while it does not run.
    address: str | None = None
    port: int = GATEWAY_PORT
    #: The hash of the configuration the gateway was created with (its
    #: label): the hub confirms by it that the gateway runs what it asked
    #: for. ``None`` while there is no gateway.
    config: str | None = None


class SupervisorInfo(BaseModel):
    model_config = ConfigDict(extra="forbid")

    docker_version: str
    api_version: str
    hub_container: str | None
    hub_network: Literal["host", "bridge", "unknown"]


def _label_port(labels: dict[str, str], name: str) -> int | None:
    value = labels.get(name, "")
    return int(value) if value.isdigit() else None


_CONTAINER_ID = re.compile(r"(?<![0-9a-f])([0-9a-f]{64})(?![0-9a-f])")
_SHORT_ID = re.compile(r"^[0-9a-f]{12,64}$")
#: Files Docker bind-mounts into every container from the container's own
#: folder (``.../containers/<id>/hostname``), whatever its network mode.
_ID_MOUNTS = ("/etc/hostname", "/etc/hosts", "/etc/resolv.conf")


def own_container_ids(mountinfo: Path = Path("/proc/self/mountinfo")) -> list[str]:
    """The ids this process's container may have, most certain first.

    The full id from the source folder of ``/etc/hostname`` and its
    siblings, then the host name, which Docker sets to the short id unless
    a host name was configured. Each is only a candidate: the caller keeps
    one only if the daemon knows a container whose id starts with it.
    """
    found: list[str] = []
    try:
        lines = mountinfo.read_text(encoding="utf-8", errors="replace").splitlines()
    except OSError:
        lines = []
    for line in lines:
        fields = line.split()
        if len(fields) > 4 and fields[4] in _ID_MOUNTS:
            for candidate in _CONTAINER_ID.findall(fields[3]):
                if candidate not in found:
                    found.append(candidate)
    host = socket.gethostname()
    if _SHORT_ID.match(host) and host not in found:
        found.append(host)
    return found


class ImagePullError(DockerAPIError):
    """An add-on's image is not on this server and could not be downloaded."""


class AddonSupervisor:
    """Applies add-on specs to Docker under the fixed rules of :mod:`.policy`."""

    def __init__(
        self,
        engine: DockerEngine,
        *,
        hub_container: str | None,
        hub_on_daemon_network: bool = False,
        supervisor_image: str | None = None,
        own_ids: Callable[[], list[str]] = own_container_ids,
        on_networks: Callable[[list[AddonNetwork]], None] | None = None,
    ) -> None:
        """``supervisor_image`` (``PALAIA_SUPERVISOR_IMAGE``) names the image
        the route gateway runs where the supervisor cannot find its own
        container on the daemon it drives (Umbrel: a daemon of its own).
        ``own_ids`` lists the candidates for its own container id.
        ``on_networks`` is told every network of the supervisor's, whenever
        one was added or removed and before a container starts on a new one."""
        if hub_container and hub_on_daemon_network:
            raise ValueError("name the hub container or declare its network, not both")
        self.engine = engine
        self.hub_container = hub_container or None
        self.hub_on_daemon_network = hub_on_daemon_network
        self.supervisor_image = supervisor_image or None
        self._own_ids = own_ids
        self._on_networks = on_networks
        self._networks_lock = asyncio.Lock()
        #: What :attr:`_on_networks` was told last; ``None`` until it was.
        self._reported_networks: list[AddonNetwork] | None = None
        self._own_image: str | None = None
        # The gateway, and joining it to a network or leaving one, one at a
        # time: a gateway created meanwhile joins exactly the routed networks.
        self._gateway_lock = asyncio.Lock()
        self._locks: defaultdict[str, asyncio.Lock] = defaultdict(asyncio.Lock)
        #: The image each running :meth:`apply` is about to start.
        self._applying: dict[str, str] = {}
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
        await self._sweep_job_networks()
        await self._report_networks()

    # -------------------------------------------------------- networks

    async def keep_networks_reported(self, interval: float = NETWORKS_REPORT_SECONDS) -> None:
        """Report again and again, until cancelled.

        Networks also go without the supervisor (``docker network prune``),
        and Docker then gives their addresses to somebody else's network. A
        failure is logged once and the next round tries again.
        """
        failing = False
        while True:
            await asyncio.sleep(interval)
            try:
                await self._report_networks()
            except Exception as exc:
                if not failing:
                    logger.warning("could not check the add-on networks, still trying: %s", exc)
                failing = True
            else:
                failing = False

    async def _report_networks(self) -> None:
        """Tell :attr:`_on_networks` which networks there are now, if that
        is not what it was told last.

        Docker is asked each time, one report after the other, so the last
        report is never older than the last change.
        """
        if self._on_networks is None:
            return
        async with self._networks_lock:
            found: list[AddonNetwork] = []
            for item in await self.engine.list_networks(label=f"{MANAGED_LABEL}={MANAGED_VALUE}"):
                if not is_managed(item.get("Labels")):
                    continue
                for entry in (item.get("IPAM") or {}).get("Config") or []:
                    if entry.get("Subnet"):
                        found.append(
                            AddonNetwork(
                                subnet=str(entry["Subnet"]), gateway=str(entry.get("Gateway") or "")
                            )
                        )
            found.sort(key=lambda network: (network.subnet, network.gateway))
            if found != self._reported_networks:
                self._on_networks(found)
                self._reported_networks = found

    async def _create_network(self, body: dict[str, Any]) -> None:
        await self.engine.create_network(body)
        try:
            await self._report_networks()
        except Exception:
            # Nothing may start on a network the hub was not told about, and
            # the next attempt must not find this one already there.
            await self.engine.remove_network(str(body["Name"]))
            raise

    async def _remove_network(self, name: str) -> None:
        await self.engine.remove_network(name)
        try:
            await self._report_networks()
        except (DockerAPIError, OSError) as exc:
            logger.warning("could not report that the network %s is gone: %s", name, exc)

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
        gateway_network = await self.engine.inspect_network(GATEWAY_NETWORK)
        if gateway_network is not None and is_gateway(gateway_network.get("Labels")):
            try:
                await self._attach_hub_to(GATEWAY_NETWORK)
            except DockerAPIError as exc:
                logger.warning("could not join the hub to %s: %s", GATEWAY_NETWORK, exc)

    # ------------------------------------------------------- resolving

    async def resolve(self, image: str) -> str:
        """``image`` pinned to its current registry digest."""
        if "@sha256:" in image:
            return image
        digest = await self.engine.remote_digest(image)
        return f"{image}@{digest}"

    # -------------------------------------------------------- lifecycle

    async def _ensure_volume(self, key: str, *, volume: str | None, owner: str) -> None:
        """The add-on's data volume is there, and the one the hub means."""
        name = volume_name(key)
        existing = await self.engine.inspect_volume(name)
        if existing is None:
            await self.engine.create_volume(
                volume_create_body(key, volume_id=volume or secrets.token_hex(16), owner=owner)
            )
        elif not is_managed(existing.get("Labels"), key):
            raise PolicyError(f"a volume named {name} exists and palaia did not create it.")
        else:
            self._refuse_other_volume(key, existing, volume=volume, owner=owner)

    @staticmethod
    def _refuse_other_volume(
        key: str, existing: dict[str, Any], *, volume: str | None, owner: str
    ) -> None:
        """Refuse to use or delete a data volume other than the one the hub
        named. ``None`` and an empty ``owner`` name none (an older hub, or an
        add-on whose volume the hub does not know yet)."""
        found = existing.get("Labels") or {}
        made_for = found.get(VOLUME_OWNER_LABEL) or ""
        if (volume is not None and volume != (found.get(VOLUME_ID_LABEL) or "")) or (
            owner and made_for and owner != made_for
        ):
            raise PolicyError(
                f"the data kept under {key!r} is not the data of this add-on"
                + (f"; it belongs to {made_for!r}." if made_for and made_for != owner else ".")
            )

    async def _ensure_network(self, key: str) -> None:
        name = network_name(key)
        existing = await self.engine.inspect_network(name)
        if existing is None:
            await self._create_network(network_create_body(key))
            return
        if not is_managed(existing.get("Labels"), key):
            raise PolicyError(f"a network named {name} exists and palaia did not create it.")
        if not existing.get("Internal"):
            raise PolicyError(f"the network {name} is not internal; remove the add-on first.")

    async def _ensure_egress(self) -> None:
        existing = await self.engine.inspect_network(EGRESS_NETWORK)
        if existing is None:
            await self._create_network(egress_network_create_body())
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
                await self._remove_network(EGRESS_NETWORK)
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

    async def apply(
        self, key: str, spec: AddonSpec, *, volume: str | None = None, owner: str = ""
    ) -> AddonStatus:
        """Make add-on ``key`` run exactly ``spec``: create, keep, or recreate.

        ``volume`` and ``owner`` are the id and the entry of the data volume
        in the hub's record. A volume that is there must be that one, or
        nothing is started; one that is not is created with them.

        The container is kept only if both its spec label and its route
        label match; otherwise it is recreated (SPEC-709: a new route takes
        effect without anything else changing).
        """
        check_key(key)
        async with self._locks[key]:
            self._applying[key] = spec.image
            try:
                return await self._apply(key, spec, volume=volume, owner=owner)
            finally:
                del self._applying[key]

    async def _apply(
        self, key: str, spec: AddonSpec, *, volume: str | None, owner: str
    ) -> AddonStatus:
        """:meth:`apply`, under the add-on's lock."""
        if await self.engine.inspect_image(spec.image) is None:
            try:
                await self.engine.pull(spec.image)
            except DockerAPIError as exc:
                raise ImagePullError(str(exc), status=exc.status) from exc
        await self._ensure_volume(key, volume=volume, owner=owner)
        await self._ensure_network(key)
        existing = await self._managed_container(key)
        fingerprint = spec.fingerprint()
        route = spec.route_fingerprint()
        if existing is not None:
            labels = (existing.get("Config") or {}).get("Labels") or {}
            memory = None if spec.memory_mb is None else str(spec.memory_mb)
            if (
                labels.get(SPEC_LABEL) == fingerprint
                and labels.get(ROUTE_LABEL) == route
                and labels.get(MEMORY_LABEL) == memory
            ):
                # The labels are set when the container is created, before
                # it is joined to its way out and started (#1047): an
                # apply cut off in between is finished here.
                networks = (existing.get("NetworkSettings") or {}).get("Networks") or {}
                if spec.network and route is None and EGRESS_NETWORK not in networks:
                    async with self._egress_lock:
                        await self._ensure_egress()
                        await self.engine.connect_network(EGRESS_NETWORK, str(existing["Id"]))
                elif route is not None and EGRESS_NETWORK in networks:
                    await self.engine.disconnect_network(EGRESS_NETWORK, str(existing["Id"]))
                    await self._release_egress()
                await self._route_way_out(key, routed=route is not None)
                if not (existing.get("State") or {}).get("Running"):
                    await self.engine.start_container(str(existing["Id"]))
                await self._attach_hub_to(network_name(key))
                return await self._status(key)
            await self._stop_and_remove(existing)
        container_id = await self.engine.create_container(
            container_name(key), container_create_body(key, spec)
        )
        if spec.network and route is None:
            async with self._egress_lock:
                await self._ensure_egress()
                await self.engine.connect_network(EGRESS_NETWORK, container_id)
        elif existing is not None:
            # The add-on may have had the egress network before this spec.
            await self._release_egress()
        # The gateway is there before the add-on starts, so the add-on
        # finds its route at once.
        await self._route_way_out(key, routed=route is not None)
        await self.engine.start_container(container_id)
        await self._attach_hub_to(network_name(key))
        return await self._status(key)

    async def remove_old_images(self, key: str, previous: str) -> list[str]:
        """Delete the images earlier updates of add-on ``key`` left (issue
        #1397), once an update worked; the ids that are gone.

        Every update pulls a whole image. ``previous``, the reference of the
        one that ran before, stays for going back. Another image goes only
        when every name it has is one of this add-on's repository, that is one
        of palaia's own (:data:`OWN_ADDON_IMAGES`), no container on the server
        uses it and it was built before the one that runs now.
        """
        async with self._locks[check_key(key)]:
            existing = await self._managed_container(key)
            if existing is None:
                return []
            current = str(existing.get("Image") or "")
            repository = image_repository(str((existing.get("Config") or {}).get("Image") or ""))
            before = str((await self.engine.inspect_image(previous) or {}).get("Id") or "")
            if not repository.startswith(OWN_ADDON_IMAGES) or not before or before == current:
                return []
            images = {str(image.get("Id")): image for image in await self.engine.list_images()}
            built = int((images.get(current) or {}).get("Created") or 0)
            gone = []
            for image_id, image in images.items():
                tags = [t for t in image.get("RepoTags") or [] if t != "<none>:<none>"]
                digests = [d for d in image.get("RepoDigests") or [] if d != "<none>@<none>"]
                names = [*tags, *digests]
                if (
                    image_id in (current, before)
                    or not names
                    or any(image_repository(name) != repository for name in names)
                    or not 0 < int(image.get("Created") or 0) < built
                    # Asked again for each: another add-on may start meanwhile.
                    or image_id in await self.engine.used_images()
                    or {d.partition("@")[2] for d in digests}
                    & {i.partition("@")[2] for i in self._applying.values()}
                ):
                    continue
                try:
                    # By its tags first: Docker deletes one with several only so.
                    for reference in (*tags, image_id):
                        await self.engine.remove_image(reference)
                except DockerAPIError as exc:
                    logger.warning("could not delete the old image %s: %s", names[0], exc)
                    continue
                gone.append(image_id)
            if gone:
                logger.info("deleted %d old image(s) of %s", len(gone), key)
            return gone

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

    async def cut_off(self, key: str) -> AddonStatus:
        """Take add-on ``key``'s container off the egress network, whether it
        runs or not (SPEC-709): however it is started next, also by
        ``docker start``, it has no direct way out. The next :meth:`apply`
        gives it the way out its route says."""
        async with self._locks[check_key(key)]:
            existing = await self._managed_container(key)
            if existing is not None:
                networks = (existing.get("NetworkSettings") or {}).get("Networks") or {}
                if EGRESS_NETWORK in networks:
                    await self.engine.disconnect_network(EGRESS_NETWORK, str(existing["Id"]))
                    await self._release_egress()
            return await self._status(key)

    async def container(self, key: str) -> ContainerIdentity | None:
        """The add-on's container, running or not; ``None`` without one."""
        async with self._locks[check_key(key)]:
            existing = await self._managed_container(key)
            if existing is None:
                return None
            started = (existing.get("State") or {}).get("StartedAt")
            return ContainerIdentity(container=str(existing["Id"]), started_at=str(started or ""))

    async def reconnect(self, key: str, container: str) -> AddonStatus:
        """Give a container :meth:`cut_off` took off the egress network its
        way out back (SPEC-709), without starting it. Only exactly the
        container the hub names, and never one created with a route."""
        async with self._locks[check_key(key)]:
            existing = await self._managed_container(key)
            if existing is None or str(existing["Id"]) != container:
                raise PolicyError(f"the container of {key!r} is not the one that was cut off.")
            if ((existing.get("Config") or {}).get("Labels") or {}).get(ROUTE_LABEL) is not None:
                raise PolicyError(f"the container of {key!r} was created for a network route.")
            networks = (existing.get("NetworkSettings") or {}).get("Networks") or {}
            if EGRESS_NETWORK not in networks:
                async with self._egress_lock:
                    await self._ensure_egress()
                    await self.engine.connect_network(EGRESS_NETWORK, container)
            return await self._status(key)

    async def remove(self, key: str, *, keep_data: bool = False, volume: str | None = None) -> None:
        """Remove the add-on's container and network, and its data unless kept.

        With ``volume``, the data only if it is that very volume; otherwise
        nothing at all is removed."""
        async with self._locks[check_key(key)]:
            data = None if keep_data else await self.engine.inspect_volume(volume_name(key))
            if data is not None and is_managed(data.get("Labels"), key):
                self._refuse_other_volume(key, data, volume=volume, owner="")
            existing = await self._managed_container(key)
            if existing is not None:
                await self._stop_and_remove(existing)
            # The gateway too while it is stopped: the network's own view
            # below lists running containers only.
            await self._leave_gateway(network_name(key))
            network = await self.engine.inspect_network(network_name(key))
            if network is not None and is_managed(network.get("Labels"), key):
                # Whatever is still attached (the hub, when it was joined) is
                # detached first; Docker refuses to remove a network in use and
                # to detach a container that is not attached (a host-network
                # hub never is).
                for container_id in network.get("Containers") or {}:
                    await self.engine.disconnect_network(network_name(key), str(container_id))
                await self._remove_network(network_name(key))
            await self._release_egress()
            if data is not None and is_managed(data.get("Labels"), key):
                await self.engine.remove_volume(volume_name(key))

    async def volume(self, key: str) -> DataVolume:
        """The add-on's data volume (one this supervisor made), if it is there.

        The hub asks before an install, so an install that fails removes only
        a volume it created, never data an earlier install kept (#996), and
        before it hands kept data to an add-on or deletes it.
        """
        async with self._locks[check_key(key)]:
            volume = await self.engine.inspect_volume(volume_name(key))
            found = (volume or {}).get("Labels") or {}
            if volume is None or not is_managed(found, key):
                return DataVolume(exists=False, id="")
            return DataVolume(
                exists=True,
                id=found.get(VOLUME_ID_LABEL) or "",
                owner=found.get(VOLUME_OWNER_LABEL) or "",
            )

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
            # With a route, the step gets a network of its own instead of
            # the egress network (SPEC-709).
            egress = spec.network and spec.route is None
            if egress:
                async with self._egress_lock:
                    await self._ensure_egress()
            try:
                started = await self._run_job_container(key, spec)
                if started is None:
                    return _STOPPED_BEFORE_START
                exit_code, output, errors, timed_out = started
            finally:
                if egress:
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
        when its run was stopped before it could start.

        A step with a route runs on an internal network made for it alone,
        which the gateway joins; the network is removed afterwards, whatever
        the step's end (done, failed, timed out, stopped)."""
        token = secrets.token_hex(4)
        network: str | None = None
        if spec.route is not None:
            network = job_network_name(key, token)
            await self._create_network(job_network_create_body(key, token))
        try:
            if network is not None:
                await self._join_gateway(network)
            return await self._run_job_in(key, spec, job_container_name(key, token), network)
        finally:
            if network is not None:
                await self._remove_job_network(network)

    async def _run_job_in(
        self, key: str, spec: JobSpec, name: str, network: str | None
    ) -> tuple[int, str, str, bool] | None:
        container_id = await self.engine.create_container(
            name, job_container_create_body(key, spec, network=network)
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

    async def _remove_job_network(self, network: str) -> None:
        """Remove a routed step's network (cleanup: a failure is logged)."""
        try:
            await self._leave_gateway(network)
            existing = await self.engine.inspect_network(network)
            labels = (existing or {}).get("Labels") or {}
            if existing is None or not is_managed(labels) or JOB_NETWORK_LABEL not in labels:
                return
            for container_id in existing.get("Containers") or {}:
                await self.engine.disconnect_network(network, str(container_id))
            await self._remove_network(network)
        except DockerAPIError as exc:
            logger.warning("could not remove %s: %s", network, exc)

    async def _sweep_job_networks(self) -> None:
        """Remove routed steps' networks an earlier run of the supervisor
        left behind (it ended during a step): no step runs at start."""
        try:
            found = await self.engine.list_networks(label=f"{JOB_NETWORK_LABEL}=1")
        except DockerAPIError as exc:
            logger.warning("could not list the script steps' networks: %s", exc)
            return
        for item in found:
            labels = item.get("Labels") or {}
            if is_managed(labels) and JOB_NETWORK_LABEL in labels and item.get("Name"):
                await self._remove_job_network(str(item["Name"]))

    # ---------------------------------------------------- route gateway

    async def _gateway(self, *, strict: bool) -> dict[str, Any] | None:
        """The route gateway container, ``None`` when there is none.

        A container of that name palaia did not create is never touched:
        ``strict`` refuses it, otherwise it counts as no gateway.
        """
        existing = await self.engine.inspect_container(GATEWAY_CONTAINER)
        if existing is None:
            return None
        if not is_gateway((existing.get("Config") or {}).get("Labels")):
            if strict:
                raise PolicyError(
                    f"a container named {GATEWAY_CONTAINER} exists and palaia did not create it."
                )
            return None
        return existing

    async def _route_way_out(self, key: str, *, routed: bool) -> None:
        """Join the gateway to add-on ``key``'s network, or have it leave."""
        if routed:
            await self._join_gateway(network_name(key))
        else:
            await self._leave_gateway(network_name(key))

    async def _join_gateway(self, network: str) -> None:
        """Join the gateway to ``network`` as ``palaia-route``. Without a
        gateway nothing happens: the add-on or step then has no way out."""
        async with self._gateway_lock:
            gateway = await self._gateway(strict=False)
            if gateway is None:
                return
            joined = (gateway.get("NetworkSettings") or {}).get("Networks") or {}
            if network not in joined:
                await self.engine.connect_network(
                    network, str(gateway["Id"]), aliases=[GATEWAY_ALIAS]
                )

    async def _leave_gateway(self, network: str) -> None:
        async with self._gateway_lock:
            gateway = await self._gateway(strict=False)
            if gateway is None:
                return
            joined = (gateway.get("NetworkSettings") or {}).get("Networks") or {}
            if network in joined:
                await self.engine.disconnect_network(network, str(gateway["Id"]))

    async def own_image(self) -> str:
        """The image id the supervisor itself runs from: the gateway's image.

        Read off the supervisor's own container (its id from
        :func:`own_container_ids`, checked against the daemon). Where the
        daemon does not know that container (Umbrel, where the supervisor
        drives a daemon of its own), ``PALAIA_SUPERVISOR_IMAGE`` names it,
        pulled when missing.
        """
        if self._own_image is not None:
            return self._own_image
        for candidate in self._own_ids():
            attrs = await self.engine.inspect_container(candidate)
            if attrs is None or not str(attrs.get("Id", "")).startswith(candidate):
                continue
            image = str(attrs.get("Image") or "")
            if image.startswith("sha256:"):
                self._own_image = image
                return image
        if self.supervisor_image is not None:
            # Pulled once per supervisor start (every palaia update starts it
            # anew), so the gateway runs the release the supervisor runs, not
            # whatever this daemon pulled under that name before. Offline, a
            # copy already on the daemon is used.
            try:
                await self.engine.pull(self.supervisor_image)
            except DockerAPIError:
                logger.warning("could not refresh the route gateway's image; using the local copy")
            info = await self.engine.inspect_image(self.supervisor_image)
            image = str((info or {}).get("Id") or "")
            if image.startswith("sha256:"):
                self._own_image = image
                return image
        raise PolicyError(
            "palaia cannot tell which image its add-on supervisor runs from, so it cannot "
            "start the route gateway. Fix: set PALAIA_SUPERVISOR_IMAGE on the supervisor's "
            "container to the image it runs."
        )

    async def _ensure_gateway_network(self) -> None:
        existing = await self.engine.inspect_network(GATEWAY_NETWORK)
        if existing is None:
            await self._create_network(gateway_network_create_body())
        elif not is_gateway(existing.get("Labels")):
            raise PolicyError(
                f"a network named {GATEWAY_NETWORK} exists and palaia did not create it."
            )

    async def _ensure_gateway_volume(self) -> None:
        existing = await self.engine.inspect_volume(GATEWAY_VOLUME)
        if existing is None:
            await self.engine.create_volume(gateway_volume_create_body())
        elif not is_gateway(existing.get("Labels")):
            raise PolicyError(
                f"a volume named {GATEWAY_VOLUME} exists and palaia did not create it."
            )

    async def _routed_networks(self) -> list[str]:
        """The networks the gateway belongs on: every add-on created with a
        route, and every routed script step running now."""
        networks: list[str] = []
        for container in await self.engine.list_containers(
            label=f"{MANAGED_LABEL}={MANAGED_VALUE}"
        ):
            labels = container.get("Labels") or {}
            key = labels.get(ADDON_LABEL)
            if key and labels.get(ROUTE_LABEL):
                try:
                    networks.append(network_name(key))
                except PolicyError:
                    continue
        for item in await self.engine.list_networks(label=f"{JOB_NETWORK_LABEL}=1"):
            labels = item.get("Labels") or {}
            if is_managed(labels) and item.get("Name"):
                networks.append(str(item["Name"]))
        return networks

    async def put_route(self, config: dict[str, Any] | None) -> RouteGatewayStatus:
        """Run the route gateway with ``config``, or remove it (``None``).

        A different configuration, or a new supervisor image, recreates it;
        the volume, and with it the Tailscale device's sign-in, stays. On
        create it joins every routed network, and a bridge hub joins its
        network. Removed, add-ons on a route keep no way out (fail closed).
        """
        async with self._gateway_lock:
            if config is None:
                await self._remove_gateway()
                return await self._gateway_status()
            config_json = gateway_config_json(config)
            config_hash = gateway_config_hash(config_json)
            image = await self.own_image()
            await self._ensure_gateway_network()
            await self._ensure_gateway_volume()
            existing = await self._gateway(strict=True)
            if existing is not None:
                labels = (existing.get("Config") or {}).get("Labels") or {}
                same = labels.get(GATEWAY_CONFIG_LABEL) == config_hash
                if not same or existing.get("Image") != image:
                    await self._stop_and_remove(existing)
                    existing = None
            if existing is None:
                await self.engine.create_container(
                    GATEWAY_CONTAINER, route_gateway_create_body(image, config_json)
                )
            gateway = await self._gateway(strict=True)
            assert gateway is not None
            joined = (gateway.get("NetworkSettings") or {}).get("Networks") or {}
            for network in await self._routed_networks():
                if network in joined:
                    continue
                try:
                    await self.engine.connect_network(
                        network, str(gateway["Id"]), aliases=[GATEWAY_ALIAS]
                    )
                except DockerAPIError as exc:
                    # A step's network may be gone by now; the add-on is
                    # joined again when it is next applied.
                    logger.warning("could not join the route gateway to %s: %s", network, exc)
            if not (gateway.get("State") or {}).get("Running"):
                await self.engine.start_container(str(gateway["Id"]))
            await self._attach_hub_to(GATEWAY_NETWORK)
            return await self._gateway_status()

    async def _remove_gateway(self) -> None:
        existing = await self._gateway(strict=True)
        if existing is not None:
            await self._stop_and_remove(existing)
        network = await self.engine.inspect_network(GATEWAY_NETWORK)
        if network is not None and is_gateway(network.get("Labels")):
            for container_id in network.get("Containers") or {}:
                await self.engine.disconnect_network(GATEWAY_NETWORK, str(container_id))
            await self._remove_network(GATEWAY_NETWORK)

    async def _gateway_status(self) -> RouteGatewayStatus:
        gateway = await self._gateway(strict=True)
        if gateway is None:
            return RouteGatewayStatus(state="missing")
        labels = (gateway.get("Config") or {}).get("Labels") or {}
        config = labels.get(GATEWAY_CONFIG_LABEL) or None
        if not (gateway.get("State") or {}).get("Running"):
            return RouteGatewayStatus(state="stopped", config=config)
        networks = (gateway.get("NetworkSettings") or {}).get("Networks") or {}
        address = str((networks.get(GATEWAY_NETWORK) or {}).get("IPAddress") or "")
        return RouteGatewayStatus(state="running", address=address or None, config=config)

    async def route_status(self) -> RouteGatewayStatus:
        async with self._gateway_lock:
            return await self._gateway_status()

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
            route=labels.get(ROUTE_LABEL),
            exit_code=state.get("ExitCode") if not running else None,
            error=str(state.get("Error") or "") or None,
        )

    async def status(self, key: str) -> AddonStatus:
        check_key(key)
        async with self._locks[key]:
            return await self._status(key)

    async def memory(self, *, since: int | None = None) -> MemoryReport:
        """What each running add-on uses, and in which one the memory ran out
        since ``since``. Reads only: no lock, so a long install holds up no
        reading."""
        managed = f"{MANAGED_LABEL}={MANAGED_VALUE}"
        now = int(time.time())
        out: set[str] = set()
        if since is not None and since < now:
            for event in await self.engine.oom_events(label=managed, since=since, until=now):
                attributes = (event.get("Actor") or {}).get("Attributes") or {}
                if attributes.get(ADDON_LABEL):
                    out.add(str(attributes[ADDON_LABEL]))
        running = [
            (str((c.get("Labels") or {})[ADDON_LABEL]), str(c["Id"]))
            for c in await self.engine.list_containers(label=managed)
            if (c.get("Labels") or {}).get(ADDON_LABEL) and c.get("State") == "running"
        ]
        found = await asyncio.gather(*(self.engine.container_stats(cid) for _, cid in running))
        addons: list[AddonMemory] = []
        for (key, _), stats in zip(running, found, strict=True):
            used = memory_in_use(stats or {})
            limit = ((stats or {}).get("memory_stats") or {}).get("limit")
            if used is not None and isinstance(limit, int) and limit > 0:
                addons.append(AddonMemory(key=key, used=used, limit=limit))
        addons.sort(key=lambda addon: addon.key)
        return MemoryReport(at=now, addons=addons, out_of_memory=sorted(out))

    async def list(self) -> list[AddonStatus]:
        keys = sorted(
            {
                str((c.get("Labels") or {}).get(ADDON_LABEL))
                for c in await self.engine.list_containers(label=f"{MANAGED_LABEL}={MANAGED_VALUE}")
                if (c.get("Labels") or {}).get(ADDON_LABEL)
            }
        )
        return [await self.status(key) for key in keys]


__all__ = [
    "IMAGE_PULL_FAILED",
    "AddonMemory",
    "AddonStatus",
    "AddonSupervisor",
    "ContainerIdentity",
    "DataVolume",
    "ImagePullError",
    "MemoryReport",
    "RouteGatewayStatus",
    "SupervisorInfo",
    "memory_in_use",
    "own_container_ids",
]
