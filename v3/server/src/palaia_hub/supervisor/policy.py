"""What an add-on container may be, and the only container body that exists (ADR-008).

The supervisor holds the docker socket, so every rule ADR-008 Decision 3
names is enforced here and nowhere else:

- :class:`AddonSpec` is everything a caller can say about an add-on. It has
  no field for privileged mode, host paths, devices, host namespaces,
  published ports or capabilities, so no request can ask for them.
- :func:`container_create_body` is the only function that builds a Docker
  ``containers/create`` body. Its posture is fixed; the spec chooses only
  the image, the environment, the declared ports and the two permissions.
- :func:`route_gateway_create_body` is the only body of the route gateway
  (SPEC-709), the one container the supervisor runs that is no add-on: the
  supervisor's own image under the same fixed posture.
- :func:`is_managed` decides whether an existing container, network or
  volume belongs to the supervisor. Nothing it did not label is ever
  stopped, changed or removed.
"""

from __future__ import annotations

import hashlib
import json
import re
from typing import Any

from pydantic import BaseModel, ConfigDict, Field, field_validator, model_validator

from ..netroute.common import (
    GATEWAY_CONFIG_ENV,
    GATEWAY_NETWORK,
    GATEWAY_PORT,
    GATEWAY_VOLUME,
)

#: Label every object the supervisor creates carries, with this value.
MANAGED_LABEL = "ai.palaia.managed-by"
MANAGED_VALUE = "palaia-addons"
#: Label carrying the add-on key.
ADDON_LABEL = "ai.palaia.addon"
#: Label carrying the hash of the spec the container was created from.
SPEC_LABEL = "ai.palaia.spec"
#: Label carrying the hash of the network route a container was created
#: with (SPEC-709); absent without one. It is not part of the spec label:
#: the spec's fingerprint is the hub's approval identity, the route is not.
ROUTE_LABEL = "ai.palaia.route"
#: Label carrying the memory limit in MiB an add-on asked for (#1351); absent
#: without one. Not part of the spec label either: a palaia from before it,
#: after going back, must still know the add-on as the approved one.
MEMORY_LABEL = "ai.palaia.memory-mb"
#: Labels carrying the declared MCP and web-view ports.
PORT_LABEL = "ai.palaia.port"
WEB_PORT_LABEL = "ai.palaia.web-port"
#: Labels on an add-on's data volume, set once when it is created: the id of
#: this very volume, and the marketplace entry it was created for.
VOLUME_ID_LABEL = "ai.palaia.volume-id"
VOLUME_OWNER_LABEL = "ai.palaia.volume-owner"
#: What the id of a data volume looks like; empty for a volume without one.
VOLUME_ID_PATTERN = r"^[0-9a-f]{0,64}$"
#: The longest owner (an entry id) a volume is labelled with.
VOLUME_OWNER_MAX = 1024

#: Where the add-on's own named volume is mounted.
DATA_PATH = "/data"
#: The shared network that gives add-ons with the ``network`` permission
#: egress. Inter-container traffic is off on it, so add-ons cannot reach
#: each other through it.
EGRESS_NETWORK = "palaia-addons-egress"

#: Fixed ceilings (the hub's own posture, issue #350).
MEMORY_BYTES = 1024 * 1024 * 1024
#: What an add-on may ask for instead, in MiB (issue #1351): a full browser
#: needs more than :data:`MEMORY_BYTES`. The upper end keeps one add-on from
#: taking a small server's whole memory.
MIN_MEMORY_MB = 128
MAX_MEMORY_MB = 4096
PIDS_LIMIT = 512
SHM_BYTES = 256 * 1024 * 1024
TMPFS_OPTIONS = "rw,nosuid,nodev,size=512m"
LOG_CONFIG = {"Type": "json-file", "Config": {"max-size": "10m", "max-file": "3"}}

KEY_PATTERN = re.compile(r"^[a-z0-9][a-z0-9-]{0,47}$")
_COMPONENT = r"[a-z0-9]+(?:(?:[._]|__|-+)[a-z0-9]+)*"
_HOST = r"(?:[a-zA-Z0-9-]+(?:\.[a-zA-Z0-9-]+)*(?::[0-9]+)?/)?"
#: An image reference pinned to a digest: ``name[:tag]@sha256:<64 hex>``.
PINNED_IMAGE_PATTERN = re.compile(
    rf"^{_HOST}{_COMPONENT}(?:/{_COMPONENT})*(?::[A-Za-z0-9_][A-Za-z0-9_.-]{{0,127}})?"
    r"@sha256:[0-9a-f]{64}$"
)
#: Where palaia's own add-ons are published. Only images from here are ever
#: deleted (:meth:`~palaia_hub.supervisor.service.AddonSupervisor.remove_old_images`):
#: another image may well be on the server for something else.
OWN_ADDON_IMAGES = "ghcr.io/byte5ai/palaia-"

#: An image reference without a digest, as the hub may ask to resolve.
IMAGE_PATTERN = re.compile(
    rf"^{_HOST}{_COMPONENT}(?:/{_COMPONENT})*(?::[A-Za-z0-9_][A-Za-z0-9_.-]{{0,127}})?"
    r"(?:@sha256:[0-9a-f]{64})?$"
)
ENV_NAME_PATTERN = re.compile(r"^[A-Za-z_][A-Za-z0-9_]{0,127}$")
MAX_ENV_VALUE = 8192
MAX_ENV_VARS = 64


class PolicyError(ValueError):
    """A request the rules do not allow. The message is safe to return."""


def check_key(key: str) -> str:
    if not KEY_PATTERN.match(key):
        raise PolicyError(
            "an add-on key is 1-48 characters: lowercase letters, digits and '-', "
            "starting with a letter or digit."
        )
    return key


def container_name(key: str) -> str:
    return f"palaia-addon-{check_key(key)}"


def network_name(key: str) -> str:
    return f"palaia-addon-{check_key(key)}"


def volume_name(key: str) -> str:
    return f"palaia-addon-{check_key(key)}-data"


def _check_env(value: dict[str, str]) -> dict[str, str]:
    if len(value) > MAX_ENV_VARS:
        raise ValueError(f"at most {MAX_ENV_VARS} environment variables")
    for name, item in value.items():
        if not ENV_NAME_PATTERN.match(name):
            raise ValueError(f"{name!r} is not a valid environment variable name")
        if len(item) > MAX_ENV_VALUE or "\x00" in item:
            raise ValueError(f"the value of {name} is too long or contains a NUL byte")
    return value


def _hash(value: Any) -> str:
    canonical = json.dumps(value, sort_keys=True, separators=(",", ":"))
    return hashlib.sha256(canonical.encode("utf-8")).hexdigest()[:32]


class AddonRoute(BaseModel):
    """The network route of an add-on (SPEC-709): the environment that sends
    its traffic to the route gateway. The supervisor does not read it; with
    a route the add-on loses the egress network, and the gateway, joined to
    its own network, is its only way out."""

    model_config = ConfigDict(extra="forbid", frozen=True)

    env: dict[str, str] = Field(default_factory=dict)

    @field_validator("env")
    @classmethod
    def _env(cls, value: dict[str, str]) -> dict[str, str]:
        return _check_env(value)

    def fingerprint(self) -> str:
        """The hash the container carries as :data:`ROUTE_LABEL`."""
        return _hash(self.model_dump())


class AddonSpec(BaseModel):
    """Everything a caller can ask of an add-on container."""

    model_config = ConfigDict(extra="forbid", frozen=True)

    #: The image, pinned to a digest (ADR-008 Decision 7).
    image: str
    #: The port its MCP server listens on inside the container.
    port: int = Field(ge=1, le=65535)
    #: An optional second port serving a web view (the browser's noVNC).
    web_port: int | None = Field(default=None, ge=1, le=65535)
    env: dict[str, str] = Field(default_factory=dict)
    #: The ``network`` permission: egress to the internet.
    network: bool = False
    #: The ``filesystem`` permission: a writable root filesystem.
    writable_root: bool = False
    #: Its memory limit in MiB; ``None``: :data:`MEMORY_BYTES`.
    memory_mb: int | None = Field(default=None, ge=MIN_MEMORY_MB, le=MAX_MEMORY_MB)
    #: The network route (SPEC-709); ``None``: the add-on's egress, if it
    #: has the ``network`` permission, is the shared egress network.
    route: AddonRoute | None = None

    @field_validator("image")
    @classmethod
    def _pinned(cls, value: str) -> str:
        if not PINNED_IMAGE_PATTERN.match(value):
            raise ValueError("the image must be pinned to a digest: name[:tag]@sha256:<digest>")
        return value

    @field_validator("env")
    @classmethod
    def _env(cls, value: dict[str, str]) -> dict[str, str]:
        return _check_env(value)

    @model_validator(mode="after")
    def _route_needs_network(self) -> AddonSpec:
        # A route is a way out; an add-on without the permission has none.
        if self.route is not None and not self.network:
            raise ValueError("a route needs the network permission")
        return self

    def fingerprint(self) -> str:
        """A stable hash of the spec, stored on the container as a label.

        The route is left out: the fingerprint is what the hub approved and
        records, and a route change must not make an approved add-on look
        unapproved. The route has its own label (:data:`ROUTE_LABEL`).
        So is the memory limit (:data:`MEMORY_LABEL`).
        """
        return _hash(self.model_dump(exclude={"route", "memory_mb"}))

    def memory_bytes(self) -> int:
        """The memory limit the container gets."""
        return MEMORY_BYTES if self.memory_mb is None else self.memory_mb * 1024 * 1024

    def route_fingerprint(self) -> str | None:
        return None if self.route is None else self.route.fingerprint()

    def container_env(self) -> dict[str, str]:
        """The container's environment: its own, and the route's on top."""
        if self.route is None:
            return dict(self.env)
        return {**self.env, **self.route.env}


def labels(key: str, *, spec: AddonSpec | None = None) -> dict[str, str]:
    result = {MANAGED_LABEL: MANAGED_VALUE, ADDON_LABEL: check_key(key)}
    if spec is not None:
        result[SPEC_LABEL] = spec.fingerprint()
        result[PORT_LABEL] = str(spec.port)
        if spec.web_port is not None:
            result[WEB_PORT_LABEL] = str(spec.web_port)
        route = spec.route_fingerprint()
        if route is not None:
            result[ROUTE_LABEL] = route
        if spec.memory_mb is not None:
            result[MEMORY_LABEL] = str(spec.memory_mb)
    return result


def image_repository(reference: str) -> str:
    """The repository of a tag or digest reference."""
    head, slash, last = reference.partition("@")[0].rpartition("/")
    return head + slash + last.partition(":")[0]


def is_managed(obj_labels: dict[str, str] | None, key: str | None = None) -> bool:
    """Whether an object carries the supervisor's labels (for ``key``, if given)."""
    found = obj_labels or {}
    if found.get(MANAGED_LABEL) != MANAGED_VALUE:
        return False
    return key is None or found.get(ADDON_LABEL) == key


def container_create_body(key: str, spec: AddonSpec) -> dict[str, Any]:
    """The Docker ``containers/create`` body for one add-on, posture fixed."""
    network = network_name(key)
    exposed: dict[str, dict[str, Any]] = {f"{spec.port}/tcp": {}}
    if spec.web_port is not None:
        exposed[f"{spec.web_port}/tcp"] = {}
    return {
        "Image": spec.image,
        "Env": [f"{name}={value}" for name, value in sorted(spec.container_env().items())],
        "Labels": labels(key, spec=spec),
        "ExposedPorts": exposed,
        "HostConfig": {
            "Privileged": False,
            "CapDrop": ["ALL"],
            "CapAdd": [],
            "SecurityOpt": ["no-new-privileges:true"],
            "ReadonlyRootfs": not spec.writable_root,
            "Tmpfs": {"/tmp": TMPFS_OPTIONS},
            "ShmSize": SHM_BYTES,
            "Memory": spec.memory_bytes(),
            "MemorySwap": spec.memory_bytes(),
            "PidsLimit": PIDS_LIMIT,
            "Init": True,
            "NetworkMode": network,
            "IpcMode": "private",
            "PortBindings": {},
            "PublishAllPorts": False,
            "Devices": [],
            "Binds": [],
            "Mounts": [
                {
                    "Type": "volume",
                    "Source": volume_name(key),
                    "Target": DATA_PATH,
                    "ReadOnly": False,
                }
            ],
            "RestartPolicy": {"Name": "unless-stopped"},
            "LogConfig": LOG_CONFIG,
        },
        "NetworkingConfig": {"EndpointsConfig": {network: {}}},
    }


def network_create_body(key: str) -> dict[str, Any]:
    """The add-on's own network: internal, so it has no egress."""
    return {
        "Name": network_name(key),
        "Driver": "bridge",
        "Internal": True,
        "CheckDuplicate": True,
        "Labels": labels(key),
    }


def egress_network_create_body() -> dict[str, Any]:
    return {
        "Name": EGRESS_NETWORK,
        "Driver": "bridge",
        "Internal": False,
        "CheckDuplicate": True,
        "Options": {"com.docker.network.bridge.enable_icc": "false"},
        "Labels": {MANAGED_LABEL: MANAGED_VALUE},
    }


def volume_create_body(key: str, *, volume_id: str, owner: str) -> dict[str, Any]:
    """The add-on's data volume. Its name comes back with every install of
    any add-on under ``key``; its two labels say which volume it is and whose,
    for as long as it exists (Docker never changes a volume's labels)."""
    return {
        "Name": volume_name(key),
        "Driver": "local",
        "Labels": {
            **labels(key),
            VOLUME_ID_LABEL: volume_id,
            **({VOLUME_OWNER_LABEL: owner} if owner else {}),
        },
    }


# ---------------------------------------------------------------- jobs (SPEC-704)

#: Label carrying the key of the job owner (``agent-<name>``) on a one-shot
#: script-step container.
JOB_LABEL = "ai.palaia.job"
#: Label carrying the run a script-step container belongs to (``JobSpec.run``),
#: so a stop for one run never reaches the next run's step (#1149).
JOB_RUN_LABEL = "ai.palaia.job.run"
#: Label on the network of one routed script step (SPEC-709): the step's
#: own internal network, whose only way out is the route gateway.
JOB_NETWORK_LABEL = "ai.palaia.job-network"
#: The bootstrap a job container runs: the script arrives in an environment
#: variable, never as a file on the host, and runs isolated (``-I``).
JOB_COMMAND: tuple[str, ...] = (
    "python3",
    "-I",
    "-c",
    "import os; exec(compile(os.environ.pop('PALAIA_SCRIPT'), 'script', 'exec'))",
)
#: Ceilings of a script step: smaller than an add-on's, it is one short job.
JOB_MEMORY_BYTES = 256 * 1024 * 1024
JOB_PIDS_LIMIT = 64
JOB_MAX_SCRIPT = 8000
JOB_MAX_SECONDS = 600
#: How much output a job hands back.
JOB_MAX_OUTPUT = 64 * 1024


class JobRoute(AddonRoute):
    """The network route of a script step (SPEC-709): its environment."""

    @field_validator("env")
    @classmethod
    def _no_script(cls, value: dict[str, str]) -> dict[str, str]:
        if "PALAIA_SCRIPT" in value:
            raise ValueError("PALAIA_SCRIPT is the step's script, not a route variable")
        return value


class JobSpec(BaseModel):
    """One script step: everything a caller can ask of a one-shot container.

    Like :class:`AddonSpec`, it has no field for privileges, host paths,
    devices, namespaces, ports or capabilities. A job never reaches the hub:
    its container has no network (``none``), only the shared egress
    network, or with a route (SPEC-709) only an internal network of its own
    that the route gateway joins; never an add-on network the hub joins.
    """

    model_config = ConfigDict(extra="forbid", frozen=True)

    image: str
    script: str = Field(min_length=1, max_length=JOB_MAX_SCRIPT)
    network: bool = False
    timeout_seconds: int = Field(default=60, ge=1, le=JOB_MAX_SECONDS)
    #: The caller's run this step belongs to: a stop for that run also
    #: cancels the step while its image is still being fetched.
    run: str = Field(default="", max_length=80, pattern=r"^[A-Za-z0-9._-]*$")
    #: The network route of a step with internet access (SPEC-709).
    route: JobRoute | None = None

    @field_validator("image")
    @classmethod
    def _pinned(cls, value: str) -> str:
        if not PINNED_IMAGE_PATTERN.match(value):
            raise ValueError("the image must be pinned to a digest: name[:tag]@sha256:<digest>")
        return value

    @model_validator(mode="after")
    def _route_needs_network(self) -> JobSpec:
        if self.route is not None and not self.network:
            raise ValueError("a route needs network access")
        return self

    @field_validator("script")
    @classmethod
    def _script(cls, value: str) -> str:
        if "\x00" in value:
            raise ValueError("the script contains a NUL byte")
        return value


class JobResult(BaseModel):
    model_config = ConfigDict(extra="forbid")

    exit_code: int
    #: Standard output, cut to :data:`JOB_MAX_OUTPUT` characters.
    output: str = ""
    #: Standard error, cut the same way.
    errors: str = ""
    timed_out: bool = False


def job_volume_name(key: str) -> str:
    """A job owner's own data volume (the agent's scratch space between runs)."""
    return f"palaia-job-{check_key(key)}-data"


def job_container_name(key: str, run: str) -> str:
    return f"palaia-job-{check_key(key)}-{run}"


def job_labels(key: str, run: str = "") -> dict[str, str]:
    labels = {MANAGED_LABEL: MANAGED_VALUE, JOB_LABEL: check_key(key)}
    if run:
        labels[JOB_RUN_LABEL] = run
    return labels


def job_network_name(key: str, token: str) -> str:
    """The network of one routed script step; ``token`` is the one its
    container name carries."""
    return f"palaia-job-{check_key(key)}-{token}"


def job_network_create_body(key: str, token: str) -> dict[str, Any]:
    """A routed step's own network: internal, so the gateway is its only way out."""
    return {
        "Name": job_network_name(key, token),
        "Driver": "bridge",
        "Internal": True,
        "CheckDuplicate": True,
        "Labels": {**job_labels(key), JOB_NETWORK_LABEL: "1"},
    }


def job_volume_create_body(key: str) -> dict[str, Any]:
    return {"Name": job_volume_name(key), "Driver": "local", "Labels": job_labels(key)}


def job_container_create_body(
    key: str, spec: JobSpec, *, network: str | None = None
) -> dict[str, Any]:
    """The Docker ``containers/create`` body for one script step, posture fixed.

    ADR-008's rules, as for an add-on: nothing privileged, all capabilities
    dropped, ``no-new-privileges``, a read-only root, memory and process
    ceilings, no host path (only the owner's named volume), no published
    port, no restart. Its network is ``none``, or the shared egress network
    when the step asked for internet access, or, for a step with a route,
    ``network``: its own internal network (:func:`job_network_name`).
    """
    if spec.route is not None and network is None:
        raise PolicyError("a script step with a route runs on its own network")
    if spec.route is None:
        network = EGRESS_NETWORK if spec.network else "none"
    assert network is not None
    env = [f"PALAIA_SCRIPT={spec.script}"]
    if spec.route is not None:
        env += [f"{name}={value}" for name, value in sorted(spec.route.env.items())]
    return {
        "Image": spec.image,
        "Cmd": list(JOB_COMMAND),
        "Env": env,
        "Labels": job_labels(key, spec.run),
        "WorkingDir": DATA_PATH,
        "NetworkDisabled": not spec.network,
        "HostConfig": {
            "Privileged": False,
            "CapDrop": ["ALL"],
            "CapAdd": [],
            "SecurityOpt": ["no-new-privileges:true"],
            "ReadonlyRootfs": True,
            "Tmpfs": {"/tmp": TMPFS_OPTIONS},
            "Memory": JOB_MEMORY_BYTES,
            "MemorySwap": JOB_MEMORY_BYTES,
            "PidsLimit": JOB_PIDS_LIMIT,
            "Init": True,
            "NetworkMode": network,
            "IpcMode": "private",
            "PortBindings": {},
            "PublishAllPorts": False,
            "Devices": [],
            "Binds": [],
            "Mounts": [
                {
                    "Type": "volume",
                    "Source": job_volume_name(key),
                    "Target": DATA_PATH,
                    "ReadOnly": False,
                }
            ],
            "RestartPolicy": {"Name": "no"},
            "LogConfig": LOG_CONFIG,
        },
    }


# --------------------------------------------------- route gateway (SPEC-709)

#: Label marking the route gateway container (and nothing else).
GATEWAY_LABEL = "ai.palaia.route-gateway"
#: Label carrying the hash of the configuration the gateway was created with.
GATEWAY_CONFIG_LABEL = "ai.palaia.route-config"
#: What the gateway runs: the supervisor's own image, another command.
GATEWAY_COMMAND: tuple[str, ...] = ("palaia", "route-gateway")
#: The image's own non-root user (v3/deploy/Dockerfile).
GATEWAY_USER = "1000:1000"
#: Ceilings of the gateway: a proxy and, for an exit node, tailscaled.
GATEWAY_MEMORY_BYTES = 256 * 1024 * 1024
GATEWAY_PIDS_LIMIT = 128
GATEWAY_TMPFS_OPTIONS = "rw,nosuid,nodev,size=64m"
#: Healthy while the gateway answers HTTP on its port: any answer counts
#: (``/status`` without the token answers 401), so the check needs no
#: credential. Whether the routes themselves work is ``/status``'s to say.
#: Times are nanoseconds, as Docker takes them.
GATEWAY_HEALTHCHECK: dict[str, Any] = {
    "Test": [
        "CMD",
        "curl",
        "-sS",
        "--noproxy",
        "*",
        "-o",
        "/dev/null",
        f"http://127.0.0.1:{GATEWAY_PORT}/status",
    ],
    "Interval": 30 * 10**9,
    "Timeout": 5 * 10**9,
    "StartPeriod": 30 * 10**9,
    "Retries": 3,
}
#: The largest configuration accepted, serialized (it travels in one
#: environment variable).
GATEWAY_MAX_CONFIG = 64 * 1024


def gateway_config_json(config: dict[str, Any]) -> str:
    """The configuration as the gateway gets it; refused above the size cap.

    The supervisor does not read it: it carries the route's credentials to
    the gateway and nowhere else (no label, no log).
    """
    if not isinstance(config, dict):
        raise PolicyError("the route gateway's configuration must be a JSON object.")
    text = json.dumps(config, sort_keys=True, separators=(",", ":"))
    if len(text) > GATEWAY_MAX_CONFIG or "\x00" in text:
        raise PolicyError(
            f"the route gateway's configuration is larger than {GATEWAY_MAX_CONFIG} bytes."
        )
    return text


def gateway_config_hash(config_json: str) -> str:
    return hashlib.sha256(config_json.encode("utf-8")).hexdigest()[:32]


def gateway_labels(config_hash: str | None = None) -> dict[str, str]:
    result = {MANAGED_LABEL: MANAGED_VALUE, GATEWAY_LABEL: "1"}
    if config_hash is not None:
        result[GATEWAY_CONFIG_LABEL] = config_hash
    return result


def is_gateway(obj_labels: dict[str, str] | None) -> bool:
    """Whether an object is the supervisor's route gateway (or its network
    or volume)."""
    found = obj_labels or {}
    return is_managed(found) and found.get(GATEWAY_LABEL) == "1"


def route_gateway_create_body(image: str, config_json: str) -> dict[str, Any]:
    """The Docker ``containers/create`` body of the route gateway, posture fixed.

    As for an add-on (ADR-008): nothing privileged, every capability
    dropped, ``no-new-privileges``, a read-only root, a tmpfs ``/tmp``,
    memory and process ceilings, no host path (only its own volume at
    ``/data``, which keeps the Tailscale device's state), no published
    port. It runs as the image's non-root user and restarts unless stopped.
    Its one network is :data:`GATEWAY_NETWORK`, which has egress; the
    networks of routed add-ons and script steps are joined later, with the
    alias ``palaia-route``.
    """
    config_hash = gateway_config_hash(config_json)
    return {
        "Image": image,
        "Entrypoint": list(GATEWAY_COMMAND),
        "Cmd": [],
        "User": GATEWAY_USER,
        "WorkingDir": DATA_PATH,
        "Env": [f"{GATEWAY_CONFIG_ENV}={config_json}"],
        "Labels": gateway_labels(config_hash),
        "ExposedPorts": {f"{GATEWAY_PORT}/tcp": {}},
        # The image's own check asks the hub's /api/health, which the gateway
        # does not serve.
        "Healthcheck": GATEWAY_HEALTHCHECK,
        "HostConfig": {
            "Privileged": False,
            "CapDrop": ["ALL"],
            "CapAdd": [],
            "SecurityOpt": ["no-new-privileges:true"],
            "ReadonlyRootfs": True,
            "Tmpfs": {"/tmp": GATEWAY_TMPFS_OPTIONS},
            "Memory": GATEWAY_MEMORY_BYTES,
            "MemorySwap": GATEWAY_MEMORY_BYTES,
            "PidsLimit": GATEWAY_PIDS_LIMIT,
            "Init": True,
            "NetworkMode": GATEWAY_NETWORK,
            "IpcMode": "private",
            "PortBindings": {},
            "PublishAllPorts": False,
            "Devices": [],
            "Binds": [],
            "Mounts": [
                {
                    "Type": "volume",
                    "Source": GATEWAY_VOLUME,
                    "Target": DATA_PATH,
                    "ReadOnly": False,
                }
            ],
            "RestartPolicy": {"Name": "unless-stopped"},
            "LogConfig": LOG_CONFIG,
        },
        "NetworkingConfig": {"EndpointsConfig": {GATEWAY_NETWORK: {}}},
    }


def gateway_network_create_body() -> dict[str, Any]:
    """The gateway's own network: a bridge with egress, like the egress network."""
    return {
        "Name": GATEWAY_NETWORK,
        "Driver": "bridge",
        "Internal": False,
        "CheckDuplicate": True,
        "Labels": gateway_labels(),
    }


def gateway_volume_create_body() -> dict[str, Any]:
    return {"Name": GATEWAY_VOLUME, "Driver": "local", "Labels": gateway_labels()}


__all__ = [
    "ADDON_LABEL",
    "OWN_ADDON_IMAGES",
    "GATEWAY_COMMAND",
    "GATEWAY_CONFIG_LABEL",
    "GATEWAY_LABEL",
    "GATEWAY_MAX_CONFIG",
    "GATEWAY_USER",
    "JOB_NETWORK_LABEL",
    "MEMORY_LABEL",
    "ROUTE_LABEL",
    "AddonRoute",
    "JobRoute",
    "gateway_config_hash",
    "gateway_config_json",
    "gateway_labels",
    "gateway_network_create_body",
    "gateway_volume_create_body",
    "is_gateway",
    "job_network_create_body",
    "job_network_name",
    "route_gateway_create_body",
    "JOB_LABEL",
    "JOB_RUN_LABEL",
    "JobResult",
    "JobSpec",
    "job_container_create_body",
    "job_container_name",
    "job_volume_create_body",
    "job_volume_name",
    "DATA_PATH",
    "EGRESS_NETWORK",
    "MANAGED_LABEL",
    "MANAGED_VALUE",
    "PORT_LABEL",
    "SPEC_LABEL",
    "WEB_PORT_LABEL",
    "AddonSpec",
    "PolicyError",
    "check_key",
    "container_create_body",
    "container_name",
    "egress_network_create_body",
    "is_managed",
    "labels",
    "network_create_body",
    "network_name",
    "volume_create_body",
    "volume_name",
]
