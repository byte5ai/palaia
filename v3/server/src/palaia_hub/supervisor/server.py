"""Running the supervisor: the control socket, its token, and the server loop.

The supervisor's container runs as root with every capability dropped
except ``CHOWN``, no network, and a read-only root filesystem. Root is
what opens the docker socket (owned by root, mode 660 on every
mainstream install) without knowing the host's ``docker`` group id;
``CHOWN`` is what hands the control socket and the token to the hub's
user, so only the hub can connect and read the token. Neither file is
readable by any other user in either container.
"""

from __future__ import annotations

import asyncio
import contextlib
import logging
import os
import secrets
import socket
from dataclasses import dataclass
from pathlib import Path

import uvicorn

from ..security.addon_origin import NETWORKS_NAME, AddonNetwork, networks_json
from .api import build_supervisor_app
from .docker_api import DockerAPIError, DockerEngine, socket_path_from_env
from .policy import IMAGE_PATTERN
from .service import AddonSupervisor

logger = logging.getLogger("palaia_hub.supervisor")

DEFAULT_CONTROL_DIR = "/run/palaia-addons"
SOCKET_NAME = "supervisor.sock"
TOKEN_NAME = "token"
DOCKER_RETRY_SECONDS = 5.0


@dataclass(frozen=True, slots=True)
class SupervisorSettings:
    control_dir: Path
    hub_uid: int
    hub_gid: int
    docker_socket: str
    hub_container: str | None
    #: ``PALAIA_HUB_NETWORK=host``: the hub shares the network namespace of
    #: the daemon the supervisor drives (Umbrel) and reaches add-ons by address.
    hub_on_daemon_network: bool = False
    #: ``PALAIA_SUPERVISOR_IMAGE``: the image the route gateway runs (SPEC-709)
    #: where the supervisor's own container is not on the daemon it drives
    #: (Umbrel). Elsewhere it reads its own image off its container.
    supervisor_image: str | None = None

    @classmethod
    def from_env(cls, environ: dict[str, str] | None = None) -> SupervisorSettings:
        env = dict(os.environ if environ is None else environ)
        hub_network = env.get("PALAIA_HUB_NETWORK", "")
        if hub_network not in ("", "host"):
            raise ValueError(f"PALAIA_HUB_NETWORK must be 'host' or unset, not {hub_network!r}")
        hub_container = env.get("PALAIA_HUB_CONTAINER") or None
        supervisor_image = env.get("PALAIA_SUPERVISOR_IMAGE") or None
        if supervisor_image is not None and not IMAGE_PATTERN.match(supervisor_image):
            raise ValueError("PALAIA_SUPERVISOR_IMAGE is not an image reference")
        if hub_network and hub_container:
            raise ValueError("set PALAIA_HUB_CONTAINER or PALAIA_HUB_NETWORK, not both")
        return cls(
            control_dir=Path(env.get("PALAIA_ADDONS_CONTROL_DIR", DEFAULT_CONTROL_DIR)),
            hub_uid=int(env.get("PALAIA_HUB_UID", "1000")),
            hub_gid=int(env.get("PALAIA_HUB_GID", "1000")),
            docker_socket=socket_path_from_env(env.get("DOCKER_HOST")),
            hub_container=hub_container,
            hub_on_daemon_network=hub_network == "host",
            supervisor_image=supervisor_image,
        )


def _hand_to_hub(path: Path, settings: SupervisorSettings) -> None:
    # Mode first: once the hub's user owns the file, root without
    # CAP_FOWNER may no longer change it.
    os.chmod(path, 0o600)
    if os.getuid() != settings.hub_uid:
        os.chown(path, settings.hub_uid, settings.hub_gid)


def _write_for_hub(settings: SupervisorSettings, name: str, text: str) -> None:
    """Write ``name`` in the control folder at once, readable only by the hub's user."""
    settings.control_dir.mkdir(parents=True, exist_ok=True)
    temporary = settings.control_dir / f".{name}.tmp"
    # A leftover from an interrupted start may belong to the hub's user
    # already, which root without CAP_DAC_OVERRIDE cannot open: replace it.
    with contextlib.suppress(FileNotFoundError):
        temporary.unlink()
    fd = os.open(temporary, os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o600)
    with os.fdopen(fd, "w") as handle:
        handle.write(text)
    _hand_to_hub(temporary, settings)
    temporary.replace(settings.control_dir / name)


def write_token(settings: SupervisorSettings) -> str:
    """A fresh token, readable only by the hub's user."""
    token = secrets.token_urlsafe(32)
    _write_for_hub(settings, TOKEN_NAME, token)
    return token


def write_networks(settings: SupervisorSettings, networks: list[AddonNetwork]) -> None:
    """The networks add-ons run on, for the hub's own check of who is calling
    (:mod:`palaia_hub.security.addon_origin`). It stays when the supervisor
    ends: the add-ons keep running then."""
    _write_for_hub(settings, NETWORKS_NAME, networks_json(networks))


def bind_control_socket(settings: SupervisorSettings) -> socket.socket:
    """The listening unix socket, connectable only by the hub's user."""
    path = settings.control_dir / SOCKET_NAME
    with contextlib.suppress(FileNotFoundError):
        path.unlink()
    sock = socket.socket(socket.AF_UNIX, socket.SOCK_STREAM)
    old_umask = os.umask(0o177)
    try:
        sock.bind(str(path))
    finally:
        os.umask(old_umask)
    _hand_to_hub(path, settings)
    sock.listen(64)
    return sock


async def _start_with_retry(supervisor: AddonSupervisor) -> None:
    while True:
        try:
            await supervisor.start()
            return
        except DockerAPIError as exc:
            logger.warning("Docker is not ready (%s); retrying in %.0fs", exc, DOCKER_RETRY_SECONDS)
            await asyncio.sleep(DOCKER_RETRY_SECONDS)


async def serve(settings: SupervisorSettings, token: str) -> None:
    """Start the supervisor, then serve its API on the control socket.

    The socket is bound only once the supervisor has started (Docker
    answered): the container's health check and every installer take a
    listening socket for a working supervisor, so binding it while Docker
    still refused would report add-ons ready that cannot run (review of
    rc16, #879). Until then no socket is there; one an earlier run left
    behind is removed first, so the hub finds none rather than a dead one.
    """
    with contextlib.suppress(FileNotFoundError):
        (settings.control_dir / SOCKET_NAME).unlink()
    engine = DockerEngine(settings.docker_socket)
    try:
        supervisor = AddonSupervisor(
            engine,
            hub_container=settings.hub_container,
            hub_on_daemon_network=settings.hub_on_daemon_network,
            supervisor_image=settings.supervisor_image,
            on_networks=lambda networks: write_networks(settings, networks),
        )
        await _start_with_retry(supervisor)
        info = await supervisor.info()
        logger.info(
            "add-on supervisor ready: Docker %s (API %s), hub %s on %s network",
            info.docker_version,
            info.api_version,
            info.hub_container or "(not named)",
            info.hub_network,
        )
        sock = bind_control_socket(settings)
        app = build_supervisor_app(supervisor, token=token)
        config = uvicorn.Config(app, log_level="info", access_log=False, lifespan="off")
        reporting = asyncio.create_task(supervisor.keep_networks_reported())
        try:
            await uvicorn.Server(config).serve(sockets=[sock])
        finally:
            reporting.cancel()
            with contextlib.suppress(asyncio.CancelledError):
                await reporting
    finally:
        await engine.aclose()


def run_supervisor(settings: SupervisorSettings | None = None) -> None:
    settings = settings or SupervisorSettings.from_env()
    logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(name)s %(message)s")
    # One line per Docker call drowns what matters.
    logging.getLogger("httpx").setLevel(logging.WARNING)
    token = write_token(settings)
    asyncio.run(serve(settings, token))


__all__ = [
    "DEFAULT_CONTROL_DIR",
    "SOCKET_NAME",
    "TOKEN_NAME",
    "SupervisorSettings",
    "bind_control_socket",
    "run_supervisor",
    "serve",
    "write_networks",
    "write_token",
]
