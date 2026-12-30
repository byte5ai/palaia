"""The hub's side of updates: the user's update channel, the check, and the
update button (SPEC-501 amendment 2026-12-09, issue #783).

One class, :class:`UpdateService`, used by the dashboard's REST routes
(:mod:`palaia_hub.update_api`) and by the admin tools over MCP (SPEC-703) —
the same code for both, never a second implementation.

**The update channel** is the user's setting, ``update_channel`` in
``config.yaml`` (``stable`` by default, or ``beta``). :meth:`set_channel`
writes it with the comment-preserving patch the other dashboard settings
use and takes effect on the next check, without a restart.

**The update button** works through files, not a port. Installer and Pi
installs carry a small host updater that watches the ``host/`` folder of
the hub's data volume (``/data/host`` in the container). The file contract
with it, shared with the updater and changed only on both sides at once:

* ``host/updater.json`` — written by the updater when it is installed,
  ``{"kind": "installer" | "pi", "updater_version": 1}``. Present: the
  dashboard offers *Update now*. Absent (compose, store, ``docker run`` and
  older installs): it shows the one command that installs the update there
  (SPEC-501 deliverable 4, :func:`palaia_hub.update.update_guidance`).
* ``host/update-request.json`` — written by the hub, atomically (temporary
  file + rename):
  ``{"action": "update", "version": "<semver>", "request_id": "<uuid4>",
  "requested_at": "<ISO-8601 UTC>"}``. The updater moves it to
  ``update-request.json.taken`` before it acts and deletes it at the end.
* ``host/update-status.json`` — written by the updater:
  ``{"request_id", "state": "running" | "done" | "failed" | "rejected",
  "version", "from_version", "message", "log_tail", "started_at",
  "finished_at"}``. It survives the hub's own restart, which is how the
  restarted hub shows how the update went.

The updater re-checks every request on its own (a published tag, newer than
the running version); the checks here exist so the dashboard and the MCP
tools refuse early and say why, not as the security boundary.
"""

from __future__ import annotations

import json
import logging
import os
import re
import threading
import uuid
from collections.abc import Mapping
from datetime import UTC, datetime
from pathlib import Path
from typing import Any, Literal, cast

import httpx

from . import __version__
from .config import HubConfig, config_file_path
from .i18n import define_messages
from .modes.patch import patch_config_values
from .update import (
    DEFAULT_IMAGE,
    DEFAULT_OWNER,
    DEFAULT_REGISTRY,
    Channel,
    UpdateCheckResult,
    check_for_update,
)
from .vault.atomic import atomic_write_text

logger = logging.getLogger(__name__)

UpdateChannel = Literal["stable", "beta"]
UPDATE_CHANNELS: tuple[UpdateChannel, ...] = ("stable", "beta")

#: The folder under the hub's data directory the host updater shares.
HOST_DIR_NAME = "host"
#: Owner ``rwx``, everyone else ``r-x``: the root updater writes into it, the
#: hub (uid 1000) owns it.
HOST_DIR_MODE = 0o755
UPDATER_FILE = "updater.json"
REQUEST_FILE = "update-request.json"
TAKEN_FILE = "update-request.json.taken"
STATUS_FILE = "update-status.json"

#: The version shape the updater accepts (contract): SemVer core plus an
#: optional pre-release part, no build metadata.
VERSION_PATTERN = re.compile(r"^[0-9]+\.[0-9]+\.[0-9]+(-[0-9A-Za-z.-]+)?$")

UpdaterKind = Literal["installer", "pi"]
UpdateRunState = Literal["running", "done", "failed", "rejected"]
_UPDATER_KINDS: frozenset[str] = frozenset(("installer", "pi"))
_RUN_STATES: frozenset[str] = frozenset(("running", "done", "failed", "rejected"))
#: Files in ``host/`` are small; anything larger is not ours to parse.
_MAX_HOST_FILE_BYTES = 256 * 1024
#: How many of the updater's last log lines are passed on.
_MAX_LOG_LINES = 200


_T = define_messages(
    "update_service",
    {
        "en": {
            "no_updater": "This install has no update button yet, so palaia cannot "
            "update itself here. Run the command Settings › Updates shows instead.",
            "not_offered": "Version {version} is not the update this hub offers. {offered}",
            "on_offer": "The update on offer is {latest}.",
            "check_first": "Check for updates first.",
            "requested": "An update has already been requested and is not finished yet.",
            "running": "An update is running right now.",
        },
        "de": {
            "no_updater": "Diese Installation hat noch keinen Update-Knopf, deshalb "
            "kann sich palaia hier nicht selbst aktualisieren. Führ stattdessen den "
            "Befehl aus, den Einstellungen › Updates zeigt.",
            "not_offered": "Version {version} ist nicht das Update, das dieser Hub "
            "anbietet. {offered}",
            "on_offer": "Angeboten wird das Update {latest}.",
            "check_first": "Such zuerst nach Updates.",
            "requested": "Ein Update wurde schon angefordert und ist noch nicht fertig.",
            "running": "Gerade läuft ein Update.",
        },
        "es": {
            "no_updater": "Esta instalación aún no tiene botón de actualización, así "
            "que palaia no puede actualizarse aquí. Ejecuta en su lugar el comando que "
            "muestra Ajustes › Actualizaciones.",
            "not_offered": "La versión {version} no es la actualización que ofrece "
            "este hub. {offered}",
            "on_offer": "La actualización disponible es {latest}.",
            "check_first": "Busca primero actualizaciones.",
            "requested": "Ya se solicitó una actualización y todavía no ha terminado.",
            "running": "Ahora mismo se está ejecutando una actualización.",
        },
        "fr": {
            "no_updater": "Cette installation n'a pas encore de bouton de mise à jour, "
            "palaia ne peut donc pas se mettre à jour ici. Exécute plutôt la commande "
            "que montre Réglages › Mises à jour.",
            "not_offered": "La version {version} n'est pas la mise à jour que ce hub "
            "propose. {offered}",
            "on_offer": "La mise à jour proposée est {latest}.",
            "check_first": "Recherche d'abord les mises à jour.",
            "requested": "Une mise à jour a déjà été demandée et n'est pas encore terminée.",
            "running": "Une mise à jour est en cours.",
        },
        "it": {
            "no_updater": "Questa installazione non ha ancora un pulsante di "
            "aggiornamento, quindi palaia non può aggiornarsi da sola qui. Esegui "
            "invece il comando mostrato in Impostazioni › Aggiornamenti.",
            "not_offered": "La versione {version} non è l'aggiornamento offerto da "
            "questo hub. {offered}",
            "on_offer": "L'aggiornamento disponibile è {latest}.",
            "check_first": "Cerca prima gli aggiornamenti.",
            "requested": "Un aggiornamento è già stato richiesto e non è ancora finito.",
            "running": "In questo momento è in corso un aggiornamento.",
        },
    },
)


class UpdateInstallError(RuntimeError):
    """:meth:`UpdateService.request_install` refused; the message is one
    plain sentence for the user, ``code`` the machine-readable reason."""

    code = "refused"


class NoUpdaterError(UpdateInstallError):
    """This install has no host updater (``host/updater.json`` is absent)."""

    code = "no_updater"


class VersionNotAvailableError(UpdateInstallError):
    """The requested version is not the update the last check offered."""

    code = "version_not_available"


class UpdateAlreadyRunningError(UpdateInstallError):
    """A request is waiting for the updater, or an update is running."""

    code = "already_running"


def _read_json_object(path: Path) -> dict[str, Any] | None:
    """``path`` parsed as a JSON object, or ``None`` when it is absent,
    too large, unreadable, or not a JSON object (logged, never raised)."""
    try:
        with path.open("rb") as handle:
            data = handle.read(_MAX_HOST_FILE_BYTES + 1)
    except FileNotFoundError:
        return None
    except OSError as exc:
        logger.warning("could not read %s: %s", path, exc)
        return None
    if len(data) > _MAX_HOST_FILE_BYTES:
        logger.warning("ignoring %s: larger than %d bytes", path, _MAX_HOST_FILE_BYTES)
        return None
    try:
        document = json.loads(data.decode("utf-8"))
    except (UnicodeDecodeError, ValueError) as exc:
        logger.warning("ignoring %s: not valid JSON (%s)", path, exc)
        return None
    if not isinstance(document, dict):
        logger.warning("ignoring %s: not a JSON object", path)
        return None
    return document


def _optional_str(value: object) -> str | None:
    return value if isinstance(value, str) else None


def parse_status(document: dict[str, Any]) -> dict[str, Any] | None:
    """The contract's ``update-status.json`` fields, type-checked: a field
    of the wrong type becomes ``None`` (``[]`` for ``log_tail``); a document
    without a known ``state`` is not a status at all (``None``)."""
    state = document.get("state")
    if not isinstance(state, str) or state not in _RUN_STATES:
        return None
    raw_tail = document.get("log_tail")
    log_tail = (
        [line for line in raw_tail if isinstance(line, str)][-_MAX_LOG_LINES:]
        if isinstance(raw_tail, list)
        else []
    )
    return {
        "request_id": _optional_str(document.get("request_id")),
        "state": state,
        "version": _optional_str(document.get("version")),
        "from_version": _optional_str(document.get("from_version")),
        "message": _optional_str(document.get("message")),
        "log_tail": log_tail,
        "started_at": _optional_str(document.get("started_at")),
        "finished_at": _optional_str(document.get("finished_at")),
    }


def _utc_now_iso() -> str:
    return datetime.now(UTC).strftime("%Y-%m-%dT%H:%M:%SZ")


class UpdateService:
    """The update channel, the check, and the update button — see the
    module docstring for the file contract with the host updater.

    Constructing one has no side effect on disk; :meth:`ensure_host_dir`
    creates ``host/`` (called once at hub start).
    """

    def __init__(
        self,
        config: HubConfig,
        *,
        home: Path,
        current_version: str = __version__,
        config_path: Path | None = None,
        client: httpx.AsyncClient | None = None,
        owner: str = DEFAULT_OWNER,
        image: str = DEFAULT_IMAGE,
        registry: str = DEFAULT_REGISTRY,
        environ: Mapping[str, str] | None = None,
    ) -> None:
        env = os.environ if environ is None else environ
        self._config = config
        # What the update command of an install without the update button
        # needs from the container's environment (issue #822): the options
        # the installer was run with, and whether the documented `docker
        # run` commands were the Linux ones (host network, cloud entry on
        # loopback) or the Docker Desktop ones.
        self._install_options = env.get("PALAIA_INSTALL_OPTIONS", "")
        self._docker_desktop = env.get("PALAIA_CLOUD_BIND", "") != "127.0.0.1"
        self._cloud_port_closed = not env.get("PALAIA_CLOUD_HOST_PORT")
        self._home = home
        self._config_path = config_path or config_file_path(home)
        self._current_version = current_version
        self._client = client
        self._owner = owner
        self._image = image
        self._registry = registry
        self._channel: UpdateChannel = config.update_channel
        self._last_check: UpdateCheckResult | None = None
        # Guards the channel against a concurrent switch, and the
        # "nothing running" check against a second request written between
        # that check and the write.
        self._lock = threading.Lock()

    # -- paths -------------------------------------------------------------

    @property
    def host_dir(self) -> Path:
        return self._home / HOST_DIR_NAME

    @property
    def current_version(self) -> str:
        return self._current_version

    @property
    def image_channel(self) -> Channel:
        """The channel baked into this image (``PALAIA_CHANNEL``)."""
        return self._config.channel

    @property
    def deployment(self) -> str:
        return self._config.deployment

    def ensure_host_dir(self) -> Path:
        """Create ``host/`` (mode 0755) if it is missing. A failure is
        logged, never raised: a hub whose data volume refuses it still
        starts, it just cannot offer the update button."""
        path = self.host_dir
        try:
            path.mkdir(parents=True, exist_ok=True)
            if path.stat().st_uid == os.getuid():
                path.chmod(HOST_DIR_MODE)
        except OSError as exc:
            logger.warning("could not create %s for the host updater: %s", path, exc)
        return path

    # -- channel -----------------------------------------------------------

    def get_channel(self) -> UpdateChannel:
        return self._channel

    def set_channel(self, channel: UpdateChannel) -> None:
        """Persist ``update_channel`` to ``config.yaml``; the next check
        uses it, no restart needed."""
        if channel not in UPDATE_CHANNELS:
            raise ValueError(f"unknown update channel {channel!r}; use 'stable' or 'beta'")
        with self._lock:
            patch_config_values(self._config_path, {"update_channel": channel})
            if channel != self._channel:
                self._channel = channel
                # A check against the other channel no longer says what
                # this hub offers.
                self._last_check = None

    def _check_channel(self) -> Channel:
        """What the check compares against: an edge image is never
        version-checked, whatever its update channel."""
        return "edge" if self._config.channel == "edge" else self._channel

    # -- check -------------------------------------------------------------

    async def check(self) -> UpdateCheckResult:
        """Check the registry now. Never raises (see
        :func:`palaia_hub.update.check_for_update`)."""
        channel = self._check_channel()
        result = await check_for_update(
            channel=channel,
            current_version=self._current_version,
            deployment=self._config.deployment,
            install_options=self._install_options,
            docker_desktop=self._docker_desktop,
            cloud_port_closed=self._cloud_port_closed,
            owner=self._owner,
            image=self._image,
            registry=self._registry,
            client=self._client,
        )
        with self._lock:
            # A channel switch while the check was in flight makes it stale.
            if channel == self._check_channel():
                self._last_check = result
        return result

    @property
    def last_check(self) -> UpdateCheckResult | None:
        return self._last_check

    # -- host updater ------------------------------------------------------

    def updater_info(self) -> dict[str, Any] | None:
        """``host/updater.json`` when it is present and names a known kind."""
        document = _read_json_object(self.host_dir / UPDATER_FILE)
        if document is None:
            return None
        kind = document.get("kind")
        if not isinstance(kind, str) or kind not in _UPDATER_KINDS:
            logger.warning("ignoring %s: unknown kind %r", self.host_dir / UPDATER_FILE, kind)
            return None
        version = document.get("updater_version")
        return {
            "kind": cast(UpdaterKind, kind),
            "updater_version": version if isinstance(version, int) else None,
        }

    def updater_present(self) -> bool:
        return self.updater_info() is not None

    def pending_request(self) -> dict[str, Any] | None:
        """The request the updater has not finished yet: waiting
        (``update-request.json``) or taken (``…taken``), else ``None``."""
        for name, taken in ((TAKEN_FILE, True), (REQUEST_FILE, False)):
            path = self.host_dir / name
            if not path.exists():
                continue
            document = _read_json_object(path) or {}
            return {
                "request_id": _optional_str(document.get("request_id")),
                "version": _optional_str(document.get("version")),
                "requested_at": _optional_str(document.get("requested_at")),
                "taken": taken,
            }
        return None

    def status(self) -> dict[str, Any] | None:
        """The parsed ``host/update-status.json``; ``None`` when there is
        none or it is malformed."""
        path = self.host_dir / STATUS_FILE
        document = _read_json_object(path)
        if document is None:
            return None
        parsed = parse_status(document)
        if parsed is None:
            logger.warning("ignoring %s: no known state", path)
        return parsed

    def request_install(self, version: str) -> str:
        """Ask the host updater to install ``version``; return the new
        request's ``request_id``.

        Raises :class:`NoUpdaterError` without an updater,
        :class:`VersionNotAvailableError` unless ``version`` is the update
        the last :meth:`check` offered on the current channel, and
        :class:`UpdateAlreadyRunningError` while a request waits or an
        update runs.
        """
        if not self.updater_present():
            raise NoUpdaterError(_T("no_updater"))
        with self._lock:
            last = self._last_check
            if (
                not VERSION_PATTERN.match(version)
                or last is None
                or last.channel != self._check_channel()
                or last.state != "update_available"
                or last.latest_version != version
            ):
                offered = (
                    _T("on_offer", latest=last.latest_version)
                    if last is not None and last.state == "update_available"
                    else _T("check_first")
                )
                raise VersionNotAvailableError(_T("not_offered", version=version, offered=offered))
            if self.pending_request() is not None:
                raise UpdateAlreadyRunningError(_T("requested"))
            current = self.status()
            if current is not None and current["state"] == "running":
                raise UpdateAlreadyRunningError(_T("running"))
            request_id = str(uuid.uuid4())
            request = {
                "action": "update",
                "version": version,
                "request_id": request_id,
                "requested_at": _utc_now_iso(),
            }
            atomic_write_text(self.host_dir / REQUEST_FILE, json.dumps(request) + "\n")
        logger.info("requested an update to %s (request %s)", version, request_id)
        return request_id


__all__ = [
    "HOST_DIR_NAME",
    "REQUEST_FILE",
    "STATUS_FILE",
    "TAKEN_FILE",
    "UPDATER_FILE",
    "UPDATE_CHANNELS",
    "VERSION_PATTERN",
    "NoUpdaterError",
    "UpdateAlreadyRunningError",
    "UpdateChannel",
    "UpdateInstallError",
    "UpdateService",
    "VersionNotAvailableError",
    "parse_status",
]
