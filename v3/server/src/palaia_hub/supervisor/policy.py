"""What an add-on container may be, and the only container body that exists (ADR-008).

The supervisor holds the docker socket, so every rule ADR-008 Decision 3
names is enforced here and nowhere else:

- :class:`AddonSpec` is everything a caller can say about an add-on. It has
  no field for privileged mode, host paths, devices, host namespaces,
  published ports or capabilities, so no request can ask for them.
- :func:`container_create_body` is the only function that builds a Docker
  ``containers/create`` body. Its posture is fixed; the spec chooses only
  the image, the environment, the declared ports and the two permissions.
- :func:`is_managed` decides whether an existing container, network or
  volume belongs to the supervisor. Nothing it did not label is ever
  stopped, changed or removed.
"""

from __future__ import annotations

import hashlib
import json
import re
from typing import Any

from pydantic import BaseModel, ConfigDict, Field, field_validator

#: Label every object the supervisor creates carries, with this value.
MANAGED_LABEL = "ai.palaia.managed-by"
MANAGED_VALUE = "palaia-addons"
#: Label carrying the add-on key.
ADDON_LABEL = "ai.palaia.addon"
#: Label carrying the hash of the spec the container was created from.
SPEC_LABEL = "ai.palaia.spec"
#: Labels carrying the declared MCP and web-view ports.
PORT_LABEL = "ai.palaia.port"
WEB_PORT_LABEL = "ai.palaia.web-port"

#: Where the add-on's own named volume is mounted.
DATA_PATH = "/data"
#: The shared network that gives add-ons with the ``network`` permission
#: egress. Inter-container traffic is off on it, so add-ons cannot reach
#: each other through it.
EGRESS_NETWORK = "palaia-addons-egress"

#: Fixed ceilings (the hub's own posture, issue #350).
MEMORY_BYTES = 1024 * 1024 * 1024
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

    @field_validator("image")
    @classmethod
    def _pinned(cls, value: str) -> str:
        if not PINNED_IMAGE_PATTERN.match(value):
            raise ValueError("the image must be pinned to a digest: name[:tag]@sha256:<digest>")
        return value

    @field_validator("env")
    @classmethod
    def _env(cls, value: dict[str, str]) -> dict[str, str]:
        if len(value) > MAX_ENV_VARS:
            raise ValueError(f"at most {MAX_ENV_VARS} environment variables")
        for name, item in value.items():
            if not ENV_NAME_PATTERN.match(name):
                raise ValueError(f"{name!r} is not a valid environment variable name")
            if len(item) > MAX_ENV_VALUE or "\x00" in item:
                raise ValueError(f"the value of {name} is too long or contains a NUL byte")
        return value

    def fingerprint(self) -> str:
        """A stable hash of the spec, stored on the container as a label."""
        canonical = json.dumps(self.model_dump(), sort_keys=True, separators=(",", ":"))
        return hashlib.sha256(canonical.encode("utf-8")).hexdigest()[:32]


def labels(key: str, *, spec: AddonSpec | None = None) -> dict[str, str]:
    result = {MANAGED_LABEL: MANAGED_VALUE, ADDON_LABEL: check_key(key)}
    if spec is not None:
        result[SPEC_LABEL] = spec.fingerprint()
        result[PORT_LABEL] = str(spec.port)
        if spec.web_port is not None:
            result[WEB_PORT_LABEL] = str(spec.web_port)
    return result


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
        "Env": [f"{name}={value}" for name, value in sorted(spec.env.items())],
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
            "Memory": MEMORY_BYTES,
            "MemorySwap": MEMORY_BYTES,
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


def volume_create_body(key: str) -> dict[str, Any]:
    return {"Name": volume_name(key), "Driver": "local", "Labels": labels(key)}


# ---------------------------------------------------------------- jobs (SPEC-704)

#: Label carrying the key of the job owner (``agent-<name>``) on a one-shot
#: script-step container.
JOB_LABEL = "ai.palaia.job"
#: Label carrying the run a script-step container belongs to (``JobSpec.run``),
#: so a stop for one run never reaches the next run's step (#1149).
JOB_RUN_LABEL = "ai.palaia.job.run"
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


class JobSpec(BaseModel):
    """One script step: everything a caller can ask of a one-shot container.

    Like :class:`AddonSpec`, it has no field for privileges, host paths,
    devices, namespaces, ports or capabilities. A job never reaches the hub:
    its container has no network (``none``) or only the shared egress
    network, never an add-on network the hub joins.
    """

    model_config = ConfigDict(extra="forbid", frozen=True)

    image: str
    script: str = Field(min_length=1, max_length=JOB_MAX_SCRIPT)
    network: bool = False
    timeout_seconds: int = Field(default=60, ge=1, le=JOB_MAX_SECONDS)
    #: The caller's run this step belongs to: a stop for that run also
    #: cancels the step while its image is still being fetched.
    run: str = Field(default="", max_length=80, pattern=r"^[A-Za-z0-9._-]*$")

    @field_validator("image")
    @classmethod
    def _pinned(cls, value: str) -> str:
        if not PINNED_IMAGE_PATTERN.match(value):
            raise ValueError("the image must be pinned to a digest: name[:tag]@sha256:<digest>")
        return value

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


def job_volume_create_body(key: str) -> dict[str, Any]:
    return {"Name": job_volume_name(key), "Driver": "local", "Labels": job_labels(key)}


def job_container_create_body(key: str, spec: JobSpec) -> dict[str, Any]:
    """The Docker ``containers/create`` body for one script step, posture fixed.

    ADR-008's rules, as for an add-on: nothing privileged, all capabilities
    dropped, ``no-new-privileges``, a read-only root, memory and process
    ceilings, no host path (only the owner's named volume), no published
    port, no restart. Its network is ``none``, or the shared egress network
    when the step asked for internet access.
    """
    return {
        "Image": spec.image,
        "Cmd": list(JOB_COMMAND),
        "Env": [f"PALAIA_SCRIPT={spec.script}"],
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
            "NetworkMode": EGRESS_NETWORK if spec.network else "none",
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


__all__ = [
    "ADDON_LABEL",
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
