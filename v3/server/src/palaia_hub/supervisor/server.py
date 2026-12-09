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
from collections.abc import AsyncIterator
from dataclasses import dataclass
from pathlib import Path

import uvicorn
from fastapi import FastAPI

from .api import build_supervisor_app
from .docker_api import DockerAPIError, DockerEngine, socket_path_from_env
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

    @classmethod
    def from_env(cls, environ: dict[str, str] | None = None) -> SupervisorSettings:
        env = dict(os.environ if environ is None else environ)
        hub_network = env.get("PALAIA_HUB_NETWORK", "")
        if hub_network not in ("", "host"):
            raise ValueError(f"PALAIA_HUB_NETWORK must be 'host' or unset, not {hub_network!r}")
        hub_container = env.get("PALAIA_HUB_CONTAINER") or None
        if hub_network and hub_container:
            raise ValueError("set PALAIA_HUB_CONTAINER or PALAIA_HUB_NETWORK, not both")
        return cls(
            control_dir=Path(env.get("PALAIA_ADDONS_CONTROL_DIR", DEFAULT_CONTROL_DIR)),
            hub_uid=int(env.get("PALAIA_HUB_UID", "1000")),
            hub_gid=int(env.get("PALAIA_HUB_GID", "1000")),
            docker_socket=socket_path_from_env(env.get("DOCKER_HOST")),
            hub_container=hub_container,
            hub_on_daemon_network=hub_network == "host",
        )


def _hand_to_hub(path: Path, settings: SupervisorSettings) -> None:
    # Mode first: once the hub's user owns the file, root without
    # CAP_FOWNER may no longer change it.
    os.chmod(path, 0o600)
    if os.getuid() != settings.hub_uid:
        os.chown(path, settings.hub_uid, settings.hub_gid)


def write_token(settings: SupervisorSettings) -> str:
    """A fresh token, readable only by the hub's user."""
    settings.control_dir.mkdir(parents=True, exist_ok=True)
    token = secrets.token_urlsafe(32)
    temporary = settings.control_dir / f".{TOKEN_NAME}.tmp"
    # A leftover from an interrupted start may belong to the hub's user
    # already, which root without CAP_DAC_OVERRIDE cannot open: replace it.
    with contextlib.suppress(FileNotFoundError):
        temporary.unlink()
    fd = os.open(temporary, os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o600)
    with os.fdopen(fd, "w") as handle:
        handle.write(token)
    _hand_to_hub(temporary, settings)
    temporary.replace(settings.control_dir / TOKEN_NAME)
    return token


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


def build_app(settings: SupervisorSettings, token: str) -> FastAPI:
    engine = DockerEngine(settings.docker_socket)
    supervisor = AddonSupervisor(
        engine,
        hub_container=settings.hub_container,
        hub_on_daemon_network=settings.hub_on_daemon_network,
    )
    app = build_supervisor_app(supervisor, token=token)

    @contextlib.asynccontextmanager
    async def lifespan(_app: FastAPI) -> AsyncIterator[None]:
        await _start_with_retry(supervisor)
        info = await supervisor.info()
        logger.info(
            "add-on supervisor ready: Docker %s (API %s), hub %s on %s network",
            info.docker_version,
            info.api_version,
            info.hub_container or "(not named)",
            info.hub_network,
        )
        try:
            yield
        finally:
            await engine.aclose()

    app.router.lifespan_context = lifespan
    return app


def run_supervisor(settings: SupervisorSettings | None = None) -> None:
    settings = settings or SupervisorSettings.from_env()
    logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(name)s %(message)s")
    # One line per Docker call drowns what matters.
    logging.getLogger("httpx").setLevel(logging.WARNING)
    token = write_token(settings)
    sock = bind_control_socket(settings)
    app = build_app(settings, token)
    server = uvicorn.Server(uvicorn.Config(app, log_level="info", access_log=False))
    asyncio.run(server.serve(sockets=[sock]))


__all__ = [
    "DEFAULT_CONTROL_DIR",
    "SOCKET_NAME",
    "TOKEN_NAME",
    "SupervisorSettings",
    "bind_control_socket",
    "build_app",
    "run_supervisor",
    "write_token",
]
