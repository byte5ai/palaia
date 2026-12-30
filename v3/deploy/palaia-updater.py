#!/usr/bin/env python3
# palaia v3 — host updater: the host half of the dashboard's update button
# (SPEC-501 amendment 2026-12-09, issue #783).
#
# The hub runs in a container without the Docker socket, so it cannot update
# itself. It writes a request into its own data volume instead
# (`/data/host/update-request.json`, on this server `<volume>/host/`), and a
# systemd path unit (palaia-updater.path) starts this program as root
# (palaia-updater.service) when the file appears. Nothing listens on a port.
#
#   run                 act on the request: check it, update, write the status
#   finish              after every end of a run (ExecStopPost): a status a
#                       killed or crashed run left `running` becomes `failed`
#   setup ...           write the configuration, create `host/` (owned by the
#                       hub's user) and, while palaia-updater.path watches
#                       for requests, `host/updater.json`, which tells the
#                       hub that the update button works here
#   remove-old-images   after an update that worked: delete palaia's own
#                       images that are older than the one before the update
#                       and that no container uses (the installer calls it at
#                       its end; `run` does it itself on a Pi)
#
# It accepts exactly one request shape:
#   {"action": "update", "version": "<semver>", "request_id": "<uuid4>",
#    "requested_at": "<ISO-8601 UTC>"}
# The version must be published as ghcr.io/byte5ai/palaia:<version> and newer
# than the running one. Anything else is rejected and nothing changes. Progress
# and result go to `host/update-status.json`.
#
#   installer install   runs the installer of that release
#                       (https://get.palaia.ai/v3.<version>/install) with the
#                       image pinned to that version and the options this
#                       server was installed with; it keeps data, ports, the
#                       tailnet name and cloud access. If the new version
#                       or its add-on supervisor (`<container>-addons`,
#                       ADR-008) does not start, it goes back to the one
#                       before.
#   Pi image            pulls the pinned image, writes it into the
#                       environment file of palaia.service and
#                       palaia-addons.service (the add-on supervisor, the
#                       same image) and restarts both; if the new version
#                       does not answer or its supervisor is not healthy,
#                       it restores the file and restarts the old version.
#                       The helper for the AI tools and its two units come
#                       out of the new image with it (issue #1237), as the
#                       installer takes them, and go back with it. Every
#                       failure after the first replaced file (a full disk,
#                       a unit that ran before and does not start again)
#                       puts all of them back, by a rename, and starts the
#                       units that ran before again. None of that needs free
#                       space or a log that can be written.
#
# The add-on supervisor counts as started once Docker reports it healthy:
# every install path gives it its own health check (it listens on its
# control socket; a socket file an earlier container left does not count),
# never the hub's HTTP check, which a container without a network can never
# pass.
#
# `host/` belongs to the hub's user, so everything in it is opened relative
# to the directory, never following a link, and written to a new file that is
# renamed into place: a hub that has been taken over cannot point this
# program, which runs as root, at another file.
#
# Only the unit's own environment can change where it downloads from
# (PALAIA_UPDATER_INSTALLER_BASE, PALAIA_UPDATER_REGISTRY; for tests), never
# the request. Standard library only; run with `python3 -I`.
from __future__ import annotations

import argparse
import contextlib
import datetime as dt
import fcntl
import json
import os
import re
import shutil
import signal
import stat
import subprocess
import sys
import tempfile
import time
import urllib.error
import urllib.request
import uuid
from collections.abc import Callable, Iterator
from typing import Any

UPDATER_VERSION = 1
IMAGE_REPO = "ghcr.io/byte5ai/palaia"
REGISTRY_REPO = "byte5ai/palaia"
VERSION_ANNOTATION = "org.opencontainers.image.version"

REQUEST = "update-request.json"
TAKEN = REQUEST + ".taken"
STATUS = "update-status.json"
MARKER = "updater.json"
#: The systemd path unit that starts this program when a request appears.
WATCHER = "palaia-updater.path"

INSTALLER_BASE = os.environ.get("PALAIA_UPDATER_INSTALLER_BASE", "https://get.palaia.ai")
REGISTRY = os.environ.get("PALAIA_UPDATER_REGISTRY", "https://ghcr.io")
CONFIG = os.environ.get("PALAIA_UPDATER_CONFIG", "/etc/palaia/updater.conf")
LOCK = os.environ.get("PALAIA_UPDATER_LOCK", "/run/palaia-updater.lock")
WORK = os.environ.get("PALAIA_UPDATER_WORK", "/run")
#: The hub's user in the container (the image pins it, issue #329).
DATA_UID = int(os.environ.get("PALAIA_UPDATER_DATA_UID", "1000"))
#: How long one installer run, pull or restart may take.
STEP_TIMEOUT = int(os.environ.get("PALAIA_UPDATER_STEP_TIMEOUT", "3000"))
#: How long a restarted Pi hub may take to answer (arm64 starts slowly).
HEALTH_TIMEOUT = int(os.environ.get("PALAIA_UPDATER_HEALTH_TIMEOUT", "600"))
POLL_SECONDS = float(os.environ.get("PALAIA_UPDATER_POLL", "1"))

VERSION_RE = re.compile(r"[0-9]+\.[0-9]+\.[0-9]+(-[0-9A-Za-z.-]+)?")
UUID4_RE = re.compile(r"[0-9a-f]{8}-[0-9a-f]{4}-4[0-9a-f]{3}-[89ab][0-9a-f]{3}-[0-9a-f]{12}")
REQUESTED_AT_RE = re.compile(r"\d{4}-\d{2}-\d{2}T\d{2}:\d{2}:\d{2}(\.\d{1,6})?(Z|\+00:00)")
#: An absolute path without white space: host_dir also goes into a unit file.
HOST_DIR_RE = re.compile(r"/[^\s]*")
CONTAINER_RE = re.compile(r"[A-Za-z0-9][A-Za-z0-9_.-]{0,127}")
UNIT_RE = re.compile(r"[A-Za-z0-9][A-Za-z0-9_.@-]{0,250}\.service")
REQUEST_FIELDS = frozenset(("action", "version", "request_id", "requested_at"))
#: The installer options a re-run needs to find this install again. Ports,
#: data volume and tailnet name it reads from the running install itself.
INSTALL_OPTIONS = frozenset(
    (
        "PALAIA_CONTAINER_NAME",
        "PALAIA_NO_TAILSCALE",
        "PALAIA_CLOUD",
        "PALAIA_TS_LOGIN_SERVER",
        "PALAIA_TS_HOSTNAME",
        "PALAIA_VOLUME",
        "PALAIA_INSTALL_PORT",
        "PALAIA_CLOUD_PORT",
    )
)
MAX_REQUEST_BYTES = 4096
#: The helper for the AI tools (SPEC-701) as the hub image carries it: the
#: program and its two unit templates, whose @HELPER_USER@ the user it runs
#: as replaces (get-palaia.sh, tools_helper_extract and tools_helper_render).
TOOLS_IMAGE_DIR = "/usr/share/palaia/tools-helper"
TOOLS_HELPER_NAME = "palaia-tools-helper.py"
TOOLS_SOCKET = "palaia-tools.socket"
TOOLS_SERVICE = "palaia-tools.service"
TOOLS_USER_RE = re.compile(r"[a-z_][a-z0-9_-]{0,31}")
MAX_TOOLS_FILE_BYTES = 4 * 1024 * 1024
#: This program, its configuration and its units on a Pi as the hub image
#: carries them (pi-image/build.sh installs the same files): an update
#: replaces them with the new image's, so the next run is the new updater.
UPDATER_IMAGE_DIR = "/usr/share/palaia/pi-updater"
UPDATER_PROGRAM = "palaia-updater"
UPDATER_CONF = "updater.conf"
UPDATER_PATH_UNIT = WATCHER
UPDATER_SERVICE = "palaia-updater.service"
UPDATER_SETUP_SERVICE = "palaia-updater-setup.service"
#: The Pi's environment file with the image to run, by the name its
#: :class:`HostFiles` knows it.
ENV_NAME = "palaia.env"
MAX_DOWNLOAD_BYTES = 4 * 1024 * 1024
MAX_MANIFEST_BYTES = 2 * 1024 * 1024
LOG_TAIL_LINES = 20
_MANIFEST_ACCEPT = ", ".join(
    (
        "application/vnd.oci.image.index.v1+json",
        "application/vnd.docker.distribution.manifest.list.v2+json",
        "application/vnd.oci.image.manifest.v1+json",
        "application/vnd.docker.distribution.manifest.v2+json",
    )
)
_PATH = "/usr/local/sbin:/usr/local/bin:/usr/sbin:/usr/bin:/sbin:/bin"


def now() -> str:
    return dt.datetime.now(dt.timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")  # noqa: UP017 - runs on Python 3.9+


def say(line: str) -> None:
    # The journal may take no more lines (a full disk); nothing waits for that.
    with contextlib.suppress(Exception):
        print(f"palaia-updater: {line}", flush=True)


class Rejected(Exception):
    """The request is not carried out; nothing was changed."""


class RegistryError(Exception):
    pass


class Stopped(BaseException):
    """A stop signal (systemctl stop, shutdown, timeout) arrived mid-run."""


_STOP_SIGNALS = (signal.SIGTERM, signal.SIGHUP, signal.SIGINT)


def _on_signal(signum: int, _frame: object) -> None:
    # The run ends with the first one: a second must not interrupt putting
    # things back and writing the final status.
    for each in _STOP_SIGNALS:
        signal.signal(each, signal.SIG_IGN)
    raise Stopped(signal.Signals(signum).name)


#: Why a run ended early, as systemd reports it to ExecStopPost ($SERVICE_RESULT).
_SERVICE_RESULTS = {
    "signal": "it was killed",
    "core-dump": "it crashed",
    "timeout": "it ran out of time",
    "exit-code": "it failed",
    "oom-kill": "the server ran out of memory",
    "watchdog": "it stopped answering",
}


def stopped_message(version: str, why: str) -> str:
    what = f"The update to {version}" if version else "The update"
    return (
        f"{what} stopped before it finished because {why}; check which version of palaia runs now."
    )


# --- versions -----------------------------------------------------------------


_RUNS_RE = re.compile(r"\d+|\D+")


def _semver_key(version: str) -> tuple[Any, ...]:
    """The hub's own ordering (palaia_hub.update._parse_version): SemVer 2.0
    precedence, with an alphanumeric identifier split into its text and
    digit runs so that rc9 < rc10, as the hub offers them."""
    core, _, pre = version.partition("-")
    numbers = tuple(int(part) for part in core.split("."))
    if not pre:
        return (numbers, 1, ())
    identifiers = tuple(
        tuple(
            (0, int(run), "") if run.isdigit() else (1, 0, run) for run in _RUNS_RE.findall(ident)
        )
        for ident in pre.split(".")
    )
    return (numbers, 0, identifiers)


def is_newer(candidate: str, current: str) -> bool:
    """SemVer 2.0 precedence: is ``candidate`` newer than ``current``?"""
    return _semver_key(candidate) > _semver_key(current)


def valid_version(value: object) -> bool:
    return isinstance(value, str) and len(value) <= 64 and VERSION_RE.fullmatch(value) is not None


# --- the shared directory -----------------------------------------------------


def _write_all(fd: int, data: bytes) -> None:
    """All of ``data``: a disk that fills up may take a part of it without
    an error, which only the next write then reports."""
    view = memoryview(data)
    while view:
        view = view[os.write(fd, view) :]


class HostDir:
    """`<volume>/host/`, opened once; every access is relative to it and never
    follows a link (the hub's user owns the directory)."""

    def __init__(self, path: str) -> None:
        self.path = path
        self.fd = os.open(path, os.O_RDONLY | os.O_DIRECTORY | os.O_NOFOLLOW | os.O_CLOEXEC)

    def exists(self, name: str) -> bool:
        try:
            os.stat(name, dir_fd=self.fd, follow_symlinks=False)
        except FileNotFoundError:
            return False
        return True

    def rename(self, src: str, dst: str) -> bool:
        try:
            os.rename(src, dst, src_dir_fd=self.fd, dst_dir_fd=self.fd)
        except FileNotFoundError:
            return False
        return True

    def read(self, name: str, limit: int = MAX_REQUEST_BYTES) -> bytes | None:
        """The file's bytes; None when it is not a plain file or too large."""
        try:
            fd = os.open(
                name,
                os.O_RDONLY | os.O_NOFOLLOW | os.O_NONBLOCK | os.O_CLOEXEC,
                dir_fd=self.fd,
            )
        except OSError:
            return None
        try:
            info = os.fstat(fd)
            if not stat.S_ISREG(info.st_mode) or info.st_size > limit:
                return None
            chunks: list[bytes] = []
            size = 0
            while size <= limit:
                chunk = os.read(fd, limit + 1 - size)
                if not chunk:
                    break
                chunks.append(chunk)
                size += len(chunk)
            data = b"".join(chunks)
            return data if len(data) <= limit else None
        finally:
            os.close(fd)

    def remove(self, name: str) -> None:
        with contextlib.suppress(FileNotFoundError, IsADirectoryError, PermissionError):
            os.unlink(name, dir_fd=self.fd)

    def write_json(self, name: str, document: dict[str, Any]) -> None:
        """Root-owned, mode 0644, written to a new file and renamed into place."""
        data = (json.dumps(document, indent=2, sort_keys=True) + "\n").encode("utf-8")
        tmp = f".{name}.{uuid.uuid4().hex}.tmp"
        fd = os.open(
            tmp,
            os.O_WRONLY | os.O_CREAT | os.O_EXCL | os.O_NOFOLLOW | os.O_CLOEXEC,
            0o600,
            dir_fd=self.fd,
        )
        try:
            try:
                _write_all(fd, data)
                os.fchmod(fd, 0o644)
                os.fsync(fd)
            finally:
                os.close(fd)
            os.rename(tmp, name, src_dir_fd=self.fd, dst_dir_fd=self.fd)
        except BaseException:
            self.remove(tmp)
            raise


# --- configuration --------------------------------------------------------------


def load_config(path: str = CONFIG) -> dict[str, Any]:
    with open(path, encoding="utf-8") as handle:
        cfg = json.load(handle)
    return check_config(cfg, path)


def check_config(cfg: object, path: str) -> dict[str, Any]:
    """``cfg`` when it is a configuration this program can act on."""
    if not isinstance(cfg, dict) or cfg.get("kind") not in ("installer", "pi"):
        raise ValueError(f"{path}: kind must be 'installer' or 'pi'")
    host_dir = cfg.get("host_dir")
    if not isinstance(host_dir, str) or not HOST_DIR_RE.fullmatch(host_dir):
        raise ValueError(f"{path}: host_dir must be an absolute path")
    container = cfg.get("container")
    if not isinstance(container, str) or not CONTAINER_RE.fullmatch(container):
        raise ValueError(f"{path}: container is not a container name")
    if cfg["kind"] == "installer":
        options = cfg.get("install_options", {})
        if not isinstance(options, dict) or not all(
            key in INSTALL_OPTIONS and isinstance(value, str) for key, value in options.items()
        ):
            raise ValueError(f"{path}: install_options holds an unknown option")
    else:
        for key in ("env_file", "health_url"):
            if not isinstance(cfg.get(key), str) or not cfg[key]:
                raise ValueError(f"{path}: {key} is missing")
        services = cfg.get("services")
        if (
            not isinstance(services, list)
            or not services
            or not all(isinstance(unit, str) and UNIT_RE.fullmatch(unit) for unit in services)
        ):
            raise ValueError(f"{path}: services must name the units to restart")
        addons = cfg.get("addons_container")
        if addons is not None and not (isinstance(addons, str) and CONTAINER_RE.fullmatch(addons)):
            raise ValueError(f"{path}: addons_container is not a container name")
        tools = cfg.get("tools_helper")
        if tools is not None and not (
            isinstance(tools, dict)
            and set(tools) == {"user", "helper_file", "unit_dir"}
            and isinstance(tools["user"], str)
            and TOOLS_USER_RE.fullmatch(tools["user"])
            and all(
                isinstance(tools[key], str) and os.path.isabs(tools[key])
                for key in ("helper_file", "unit_dir")
            )
        ):
            raise ValueError(
                f"{path}: tools_helper must name the helper's user, helper_file and unit_dir"
            )
        own = cfg.get("updater")
        if own is not None and not (
            isinstance(own, dict)
            and set(own) == {"program", "unit_dir"}
            and all(isinstance(value, str) and os.path.isabs(value) for value in own.values())
        ):
            raise ValueError(f"{path}: updater must name the program and unit_dir")
    return cfg


def _write_root_file(path: str, data: bytes, mode: int) -> None:
    directory = os.path.dirname(path)
    os.makedirs(directory, mode=0o755, exist_ok=True)
    fd, tmp = tempfile.mkstemp(dir=directory, prefix=".palaia-updater-")
    try:
        _write_all(fd, data)
        os.fchmod(fd, mode)
        os.fsync(fd)
        os.close(fd)
        os.replace(tmp, path)
    except BaseException:
        with contextlib.suppress(OSError):
            os.close(fd)
        with contextlib.suppress(FileNotFoundError):
            os.unlink(tmp)
        raise


# --- registry -----------------------------------------------------------------


def _get(url: str, headers: dict[str, str], limit: int, timeout: float = 20) -> tuple[int, bytes]:
    request = urllib.request.Request(url, headers=headers)
    try:
        with urllib.request.urlopen(request, timeout=timeout) as response:  # noqa: S310 - fixed bases
            data = response.read(limit + 1)
            status = getattr(response, "status", None) or 200
    except urllib.error.HTTPError as exc:
        return exc.code, b""
    except (urllib.error.URLError, OSError, ValueError) as exc:
        raise RegistryError(str(exc)) from exc
    if len(data) > limit:
        raise RegistryError(f"answer from {url} is too large")
    return status, data


def _registry_token() -> str:
    url = f"{REGISTRY}/token?service=ghcr.io&scope=repository:{REGISTRY_REPO}:pull"
    status, data = _get(url, {}, MAX_MANIFEST_BYTES)
    if status != 200:
        raise RegistryError(f"the registry's token endpoint answered HTTP {status}")
    try:
        token = json.loads(data).get("token")
    except (ValueError, AttributeError) as exc:
        raise RegistryError("the registry's token answer was not JSON") from exc
    if not isinstance(token, str) or not token:
        raise RegistryError("the registry gave no token")
    return token


def _manifest(reference: str, token: str) -> dict[str, Any] | None:
    """The manifest (or index) of a tag or digest; None when it is not published."""
    url = f"{REGISTRY}/v2/{REGISTRY_REPO}/manifests/{reference}"
    headers = {"Authorization": f"Bearer {token}", "Accept": _MANIFEST_ACCEPT}
    status, data = _get(url, headers, MAX_MANIFEST_BYTES)
    if status == 404:
        return None
    if status != 200:
        raise RegistryError(f"the registry answered HTTP {status} for {reference}")
    try:
        document = json.loads(data)
    except ValueError as exc:
        raise RegistryError(f"the registry's answer for {reference} was not JSON") from exc
    if not isinstance(document, dict):
        raise RegistryError(f"the registry's answer for {reference} was not a manifest")
    return document


def _annotation(document: object) -> str | None:
    if not isinstance(document, dict):
        return None
    annotations = document.get("annotations")
    if not isinstance(annotations, dict):
        return None
    version = annotations.get(VERSION_ANNOTATION)
    return version if valid_version(version) else None


def published(version: str) -> bool:
    return _manifest(version, _registry_token()) is not None


def version_of_digest(digest: str) -> str | None:
    """The release version an image digest (index or manifest) carries."""
    token = _registry_token()
    document = _manifest(digest, token)
    if document is None:
        return None
    version = _annotation(document)
    children = document.get("manifests")
    if version is None and isinstance(children, list):
        for child in children:
            platform = child.get("platform") if isinstance(child, dict) else None
            if not isinstance(platform, dict) or platform.get("os") != "linux":
                continue
            if platform.get("architecture") not in ("amd64", "arm64"):
                continue
            version = _annotation(child)
            digest_value = child.get("digest")
            if version is None and isinstance(digest_value, str):
                version = _annotation(_manifest(digest_value, token))
            break
    return version


# --- docker -------------------------------------------------------------------


def _docker(*args: str, timeout: float = 60) -> str | None:
    try:
        result = subprocess.run(
            ["docker", *args],
            stdin=subprocess.DEVNULL,
            capture_output=True,
            text=True,
            timeout=timeout,
            check=False,
        )
    except (OSError, subprocess.TimeoutExpired):
        return None
    return result.stdout.strip() if result.returncode == 0 else None


def container_image(name: str) -> str | None:
    """The image id the container runs; None when there is no such container."""
    return _docker("inspect", "--format", "{{.Image}}", name) or None


def container_running(name: str) -> bool:
    return _docker("inspect", "--format", "{{.State.Running}}", name) == "true"


def container_healthy(name: str) -> bool:
    """Docker's own health check of the container says healthy (a container
    without one never counts)."""
    status = _docker(
        "inspect", "--format", "{{if .State.Health}}{{.State.Health.Status}}{{end}}", name
    )
    return status == "healthy"


def supervisor_on(name: str, image_id: str | None) -> bool:
    """The add-on supervisor ``name`` runs ``image_id`` and is healthy."""
    return (
        image_id is not None
        and container_running(name)
        and container_image(name) == image_id
        and container_healthy(name)
    )


def image_info(reference: str) -> dict[str, Any] | None:
    out = _docker("image", "inspect", reference)
    if not out:
        return None
    try:
        info = json.loads(out)
    except ValueError:
        return None
    if isinstance(info, list) and info and isinstance(info[0], dict):
        return info[0]
    return None


def running_version(name: str) -> str | None:
    """`org.opencontainers.image.version` of the running image: its label, or
    the release annotation of the digest it was pulled by."""
    image = container_image(name)
    info = image_info(image) if image else None
    if info is None:
        return None
    labels = (info.get("Config") or {}).get("Labels") or {}
    label = labels.get(VERSION_ANNOTATION) if isinstance(labels, dict) else None
    if valid_version(label):
        return str(label)
    for digest in info.get("RepoDigests") or []:
        if isinstance(digest, str) and digest.startswith(IMAGE_REPO + "@sha256:"):
            try:
                version = version_of_digest(digest.split("@", 1)[1])
            except RegistryError:
                continue
            if version:
                return version
    return None


def image_reference(info: dict[str, Any]) -> str | None:
    """A reference that pulls exactly this image again: its digest, else a tag."""
    for digest in info.get("RepoDigests") or []:
        if isinstance(digest, str) and digest.startswith(IMAGE_REPO + "@sha256:"):
            return digest
    for tag in info.get("RepoTags") or []:
        if isinstance(tag, str) and tag.startswith(IMAGE_REPO + ":"):
            return tag
    return None


def _repository(reference: str) -> str:
    """The repository of an image's tag or digest reference."""
    name = reference.split("@", 1)[0]
    head, _, last = name.rpartition("/")
    last = last.split(":", 1)[0]
    return f"{head}/{last}" if head else last


def _docker_all(command: list[str], ids: list[str]) -> list[Any] | None:
    """The `inspect` output of every one of ``ids``; None when one is missing."""
    out = _docker(*command, *ids)
    try:
        found = json.loads(out or "")
    except ValueError:
        return None
    if not isinstance(found, list) or not all(isinstance(item, dict) for item in found):
        return None
    return found


def remove_old_images(container: str, previous: str | None) -> list[str]:
    """Delete the images palaia's earlier updates left (issue #1397), once
    ``container`` runs the new one; the ids that are gone.

    Every update pulls a whole image. ``previous``, the id of the one that ran
    before this update, stays for going back. An image goes only when all of
    this holds: every name it has is one of palaia's own repository, no
    container on this server uses it, running or not, and it was built before
    the one that runs now. Never forced, so Docker refuses one in use as well.
    When anything cannot be read, or nothing was updated, all of them stay.
    """
    current = container_image(container)
    if not current or not previous or current == previous:
        return []
    containers = _docker("ps", "--all", "--quiet", "--no-trunc")
    images = _docker("image", "ls", "--quiet", "--no-trunc", IMAGE_REPO)
    if not containers or not images:
        return []
    running = _docker_all(["inspect"], containers.split())
    found = _docker_all(["image", "inspect"], sorted({*images.split(), current, previous}))
    if running is None or found is None:
        return []
    keep = {current, previous, *(str(item.get("Image")) for item in running)}
    # "2026-12-30T01:22:22.4…Z", always UTC: to the second it compares as text.
    built = {str(info.get("Id")): str(info.get("Created") or "")[:19] for info in found}
    gone = []
    for info in found:
        image_id = str(info.get("Id"))
        tags = [str(ref) for ref in info.get("RepoTags") or []]
        names = tags + [str(ref) for ref in info.get("RepoDigests") or []]
        if (
            image_id in keep
            or not names
            or any(_repository(name) != IMAGE_REPO for name in names)
            or not built[image_id]
            or built[image_id] >= built.get(current, "")
        ):
            continue
        # By its tags first: Docker deletes an image with several only so.
        for tag in tags:
            _docker("image", "rm", tag, timeout=300)
        if image_info(image_id) is not None:
            _docker("image", "rm", image_id, timeout=300)
        if image_info(image_id) is None:
            gone.append(image_id)
    if gone:
        say(f"deleted {len(gone)} old palaia image(s); the one before this update stays")
    return gone


# --- one update ---------------------------------------------------------------


def parse_request(raw: bytes | None) -> tuple[dict[str, str] | None, str | None, str]:
    """(request, request_id, reason): the request when it is valid; otherwise
    the reason it is rejected and its request_id when that much is valid."""
    if raw is None:
        return None, None, "The update request is not a plain file of at most 4 KB."

    def no_duplicates(pairs: list[tuple[str, Any]]) -> dict[str, Any]:
        keys = [key for key, _ in pairs]
        if len(keys) != len(set(keys)):
            raise ValueError("duplicate field")
        return dict(pairs)

    try:
        document = json.loads(raw.decode("utf-8"), object_pairs_hook=no_duplicates)
    except (UnicodeDecodeError, ValueError, RecursionError):
        return None, None, "The update request is not valid JSON."
    if not isinstance(document, dict):
        return None, None, "The update request is not a JSON object."
    request_id = document.get("request_id")
    rid = (
        request_id
        if isinstance(request_id, str) and UUID4_RE.fullmatch(request_id.lower())
        else None
    )
    if set(document) != REQUEST_FIELDS:
        return (
            None,
            rid,
            "The update request must have exactly the fields action, version, "
            "request_id and requested_at.",
        )
    if not all(isinstance(value, str) for value in document.values()):
        return None, rid, "Every field of the update request must be a text value."
    if document["action"] != "update":
        return None, rid, "The update request's action must be 'update'."
    if rid is None:
        return None, None, "The update request's request_id is not a UUID."
    if not valid_version(document["version"]):
        return None, rid, "The update request's version is not a version number like 3.1.0."
    requested_at = document["requested_at"]
    try:
        valid_time = REQUESTED_AT_RE.fullmatch(requested_at) is not None and bool(
            dt.datetime.fromisoformat(requested_at.replace("Z", "+00:00"))
        )
    except ValueError:
        valid_time = False
    if not valid_time:
        return None, rid, "The update request's requested_at is not an ISO-8601 time in UTC."
    return {key: str(value) for key, value in document.items()}, rid, ""


def _clean(line: str) -> str:
    line = re.sub(r"tskey-[A-Za-z0-9_-]*", "tskey-…", line)
    line = "".join(ch if ch.isprintable() else " " for ch in line)
    return line.strip()[:300]


def log_tail(path: str | None) -> list[str]:
    if not path:
        return []
    try:
        with open(path, "rb") as handle:
            handle.seek(0, os.SEEK_END)
            handle.seek(max(0, handle.tell() - 65536))
            text = handle.read(65536).decode("utf-8", "replace")
    except OSError:
        return []
    lines = [_clean(line) for line in text.splitlines()]
    return [line for line in lines if line][-LOG_TAIL_LINES:]


class Run:
    """One request, from the moment it is taken to its final status."""

    def __init__(self, host: HostDir, cfg: dict[str, Any]) -> None:
        self.host = host
        self.cfg = cfg
        self.container: str = cfg["container"]
        #: The add-on supervisor next to the hub (ADR-008): the installer
        #: names it after the hub, the Pi's configuration names it.
        self.addons: str | None = cfg.get("addons_container")
        if cfg["kind"] == "installer":
            self.addons = f"{self.container}-addons"
        self.status: dict[str, Any] = {
            "request_id": None,
            "state": "running",
            "version": "",
            "from_version": "",
            "message": "",
            "log_tail": [],
            "started_at": now(),
            "finished_at": None,
        }
        self.log_path: str | None = None
        #: A final state (done, failed, rejected) has been reached.
        self.final = False
        #: It could not be written yet (a full disk): :meth:`settle` tries again.
        self.unwritten = False

    def write(self, state: str, message: str) -> None:
        self.status["state"] = state
        self.status["message"] = message
        self.status["log_tail"] = log_tail(self.log_path)
        self.status["finished_at"] = None if state == "running" else now()
        say(f"{state}: {message}")
        if state == "running":
            self.host.write_json(STATUS, self.status)
            return
        self.final = True
        self.unwritten = True
        self.settle()

    def settle(self) -> None:
        """Writes the final status, if that did not work yet."""
        if not self.unwritten:
            return
        try:
            self.host.write_json(STATUS, self.status)
        except OSError as exc:
            say(f"could not write the status: {exc}")
        else:
            self.unwritten = False

    def note(self, line: str) -> None:
        """One line in the log. Never fails: nothing an update does, least of
        all undoing it, depends on the log."""
        self._log(f"palaia-updater: {line}\n".encode("utf-8", "replace"))

    def _log(self, data: bytes) -> None:
        if self.log_path:
            with contextlib.suppress(Exception), open(self.log_path, "ab") as handle:
                handle.write(data)

    # Requests that arrive while this one runs are rejected right away.
    def reject_newcomer(self) -> None:
        if not self.host.exists(REQUEST):
            return
        raw = self.host.read(REQUEST)
        self.host.remove(REQUEST)
        _, rid, _ = parse_request(raw)
        rejected = {
            "request_id": rid,
            "state": "rejected",
            "version": self.status["version"],
            "from_version": self.status["from_version"],
            "message": (
                f"Another update (to {self.status['version']}) is running, "
                "so this request was not carried out."
            ),
            "log_tail": [],
            "started_at": now(),
            "finished_at": now(),
        }
        try:
            self.host.write_json(STATUS, rejected)
        except OSError as exc:
            # A full disk: no reason to break off the update that runs.
            say(f"could not write the status of a request that was not carried out: {exc}")
            return
        say("rejected a request that arrived while an update was running")

    def step(self, argv: list[str], env: dict[str, str] | None = None) -> int:
        """Runs one command with its output in the log; watches for new
        requests while it runs."""
        assert self.log_path
        try:
            log = open(self.log_path, "ab", buffering=0)  # noqa: SIM115 - closed below
        except OSError:
            # It runs without a log rather than not at all.
            log = open(os.devnull, "ab", buffering=0)  # noqa: SIM115 - closed below
        with log:
            try:
                proc = subprocess.Popen(
                    argv, stdin=subprocess.DEVNULL, stdout=log, stderr=subprocess.STDOUT, env=env
                )
            except OSError as exc:
                self.note(f"could not start {argv[0]}: {exc}")
                return 127
            deadline = time.monotonic() + STEP_TIMEOUT
            try:
                while True:
                    try:
                        return proc.wait(timeout=POLL_SECONDS)
                    except subprocess.TimeoutExpired:
                        pass
                    self.reject_newcomer()
                    if time.monotonic() > deadline:
                        proc.kill()
                        proc.wait()
                        self.note("stopped after the time limit")
                        return 124
            except BaseException:
                # Stopped (or crashed) while it ran: never leave it behind.
                proc.kill()
                proc.wait()
                raise

    def on(self, image_id: str | None) -> bool:
        return (
            image_id is not None
            and container_running(self.container)
            and container_image(self.container) == image_id
        )

    def all_on(self, image_id: str | None, *, supervisor: bool = True) -> bool:
        """The hub runs ``image_id``, and so does its add-on supervisor
        (the same image), healthy; ``supervisor=False`` when there was none
        before the update to go back to."""
        return self.on(image_id) and (
            not supervisor or self.addons is None or supervisor_on(self.addons, image_id)
        )


def _check(run: Run, request: dict[str, str]) -> None:
    version = request["version"]
    current = run.status["from_version"]
    if not current:
        raise Rejected("Could not tell which version of palaia runs now, so nothing was changed.")
    if not is_newer(version, current):
        raise Rejected(
            f"Version {version} is not newer than the running {current}; "
            "this only updates, it never goes back."
        )
    try:
        is_published = published(version)
    except RegistryError as exc:
        raise Rejected(
            f"Could not ask the image registry whether {version} exists ({exc}); "
            "nothing was changed, try again later."
        ) from exc
    if not is_published:
        raise Rejected(f"Version {version} is not published, so nothing was changed.")


def _installer_env(cfg: dict[str, Any], image: str) -> dict[str, str]:
    env = {"PATH": _PATH, "HOME": "/root", "LANG": "C.UTF-8"}
    env.update(cfg.get("install_options", {}))
    env["PALAIA_CONTAINER_NAME"] = cfg["container"]
    env["PALAIA_IMAGE"] = image
    return env


def _download(url: str, path: str) -> None:
    request = urllib.request.Request(url, headers={"User-Agent": "palaia-updater"})
    with urllib.request.urlopen(request, timeout=60) as response:  # noqa: S310 - fixed base
        data = response.read(MAX_DOWNLOAD_BYTES + 1)
    if len(data) > MAX_DOWNLOAD_BYTES:
        raise ValueError("the download is larger than an installer can be")
    lines = data.decode("utf-8", "replace").rstrip("\n").splitlines()
    if not lines or lines[0] != "#!/bin/sh" or lines[-1] != "PALAIA_INSTALLER":
        raise ValueError("the download is not a complete palaia installer")
    fd = os.open(path, os.O_WRONLY | os.O_CREAT | os.O_EXCL | os.O_NOFOLLOW, 0o600)
    try:
        _write_all(fd, data)
    finally:
        os.close(fd)


def update_installer(run: Run, version: str, work: str) -> None:
    current = run.status["from_version"]
    target = f"{IMAGE_REPO}:{version}"
    old_id = container_image(run.container)
    old_info = image_info(old_id) if old_id else None
    old_ref = image_reference(old_info) if old_info else None
    # Going back brings the supervisor back only where one ran before.
    had_supervisor = run.addons is not None and container_image(run.addons) is not None
    script = os.path.join(work, "install")
    url = f"{INSTALLER_BASE.rstrip('/')}/v3.{version}/install"
    run.note(f"downloading {url}")
    try:
        _download(url, script)
    except (urllib.error.URLError, OSError, ValueError) as exc:
        run.note(f"the download failed: {exc}")
        run.write(
            "failed",
            f"Could not download the installer of {version}; nothing was changed, "
            f"palaia still runs {current}.",
        )
        return
    run.note(f"running the installer of {version} with {target}")
    status = run.step(["sh", script], _installer_env(run.cfg, target))
    new_info = image_info(target)
    if status == 0 and new_info is not None and run.all_on(new_info.get("Id")):
        run.write("done", f"palaia was updated from {current} to {version}.")
        return
    run.note(f"the installer ended with status {status}")
    if status == 0 and new_info is not None and run.on(new_info.get("Id")):
        run.note(f"{run.addons}, which runs palaia's add-ons, is not running {version} healthy")
    # The installer replaces the hub before the supervisor: a hub still on
    # the old version means it changed nothing.
    if run.on(old_id):
        run.write("failed", f"The update to {version} did not work; palaia still runs {current}.")
        return
    if old_ref is None:
        run.write(
            "failed",
            f"The update to {version} did not work and palaia could not go back to "
            f"{current}; run the installer again.",
        )
        return
    run.note(f"going back to {current} ({old_ref})")
    run.step(["sh", script], _installer_env(run.cfg, old_ref))
    if run.all_on(old_id, supervisor=had_supervisor):
        run.write("failed", f"The update to {version} did not work; palaia went back to {current}.")
    else:
        run.write(
            "failed",
            f"The update to {version} did not work and going back to {current} did not "
            "work either; run the installer again.",
        )


def _healthy(url: str) -> bool:
    try:
        status, data = _get(url, {}, 65536, timeout=5)
    except RegistryError:
        return False
    return status == 200 and b'"status":"ok"' in data.replace(b" ", b"")


def _wait_until_on(run: Run, image_id: str | None) -> bool:
    deadline = time.monotonic() + HEALTH_TIMEOUT
    while time.monotonic() < deadline:
        if run.all_on(image_id) and _healthy(run.cfg["health_url"]):
            return True
        run.reject_newcomer()
        time.sleep(POLL_SECONDS)
    return False


def _read_plain_file(path: str, limit: int) -> tuple[bytes, int] | None:
    """The bytes and mode of the plain file at ``path``, never following a
    link; None when there is nothing there. Raises OSError for a link,
    anything but a plain file, or a file larger than ``limit``."""
    try:
        fd = os.open(path, os.O_RDONLY | os.O_NOFOLLOW | os.O_NONBLOCK | os.O_CLOEXEC)
    except FileNotFoundError:
        return None
    try:
        info = os.fstat(fd)
        if not stat.S_ISREG(info.st_mode):
            raise OSError(f"{path} is not a plain file")
        if info.st_size > limit:
            raise OSError(f"{path} is larger than it can be")
        chunks: list[bytes] = []
        size = 0
        while size <= limit:
            chunk = os.read(fd, limit + 1 - size)
            if not chunk:
                break
            chunks.append(chunk)
            size += len(chunk)
        data = b"".join(chunks)
        if len(data) > limit:
            raise OSError(f"{path} is larger than it can be")
        return data, stat.S_IMODE(info.st_mode)
    finally:
        os.close(fd)


def _backup_path(path: str) -> str:
    directory, name = os.path.split(path)
    return os.path.join(directory, f".palaia-updater-old-{name}")


class HostFiles:
    """Files on the host that an update replaces and a roll-back puts back:
    ``targets`` maps each file's name (in ``image_dir``, where the new
    image's come from) to where it goes and its mode. Each is written to a
    new file next to its place and renamed over it; the old one stays under
    another name until the update is through, so putting it back is a rename,
    which needs no free space. None is read or written through a link."""

    def __init__(
        self, run: Run, what: str, image_dir: str, targets: dict[str, tuple[str, int]]
    ) -> None:
        self.run = run
        self.what = what
        self.image_dir = image_dir
        self.targets = targets
        self.saved: dict[str, tuple[bytes, int] | None] = {}
        #: The files written so far, which a roll-back puts back.
        self.written: list[str] = []
        #: The names whose content the update changed.
        self.changed: set[str] = set()

    def read(self, folder: str) -> dict[str, bytes] | None:
        """The files as ``docker cp`` put them into ``folder``; None (with
        a note) when one is missing or empty."""
        files: dict[str, bytes] = {}
        for name in self.targets:
            try:
                found = _read_plain_file(os.path.join(folder, name), MAX_TOOLS_FILE_BYTES)
            except OSError:
                found = None
            if found is None or not found[0]:
                self.run.note(f"the new image carries no {self.what}; the one here stays")
                return None
            files[name] = found[0]
        return files

    def install(self, files: dict[str, bytes]) -> bool:
        """Saves the files there are now and writes ``files`` in their place.
        False when one cannot be read (nothing was written) or written
        (:meth:`restore` puts back those that were)."""
        try:
            for name, (path, _mode) in self.targets.items():
                self.saved[name] = _read_plain_file(path, MAX_TOOLS_FILE_BYTES)
        except OSError as exc:
            self.run.note(f"left the {self.what} as it is: {exc}")
            self.saved = {}
            return False
        try:
            for name, (path, mode) in self.targets.items():
                saved = self.saved[name]
                if saved is not None:
                    self._keep(path, saved)
                # Noted first: a stop right after the file was replaced
                # must put it back too.
                self.written.append(name)
                if saved is None or saved[0] != files[name]:
                    self.changed.add(name)
                _write_root_file(path, files[name], mode)
        except OSError as exc:
            self.run.note(f"could not write the {self.what}: {exc}")
            return False
        return True

    @staticmethod
    def _keep(path: str, saved: tuple[bytes, int]) -> None:
        """The file at ``path`` also under its backup name: a second name for
        it, or a copy where that is not possible (no hard links). Raises
        OSError when neither works; the file must not be replaced then."""
        backup = _backup_path(path)
        with contextlib.suppress(FileNotFoundError):
            os.unlink(backup)
        try:
            os.link(path, backup, follow_symlinks=False)
        except OSError:
            _write_root_file(backup, saved[0], saved[1])

    def restore(self) -> bool:
        """Puts back the files :meth:`install` replaced, each one whatever
        happens to the others; False when one could not be put back (its old
        file then stays under its backup name)."""
        left: list[str] = []
        for name in self.written:
            path = self.targets[name][0]
            try:
                if self.saved[name] is not None:
                    os.replace(_backup_path(path), path)
                else:
                    with contextlib.suppress(FileNotFoundError, NotADirectoryError):
                        os.unlink(path)
            except OSError as exc:
                self.run.note(f"could not put back {path}: {exc}")
                left.append(name)
        self.written = left
        self.forget()
        return not left

    def forget(self) -> None:
        """Removes the old files kept for a roll-back, but none that a
        roll-back could not put back."""
        for name, (path, _mode) in self.targets.items():
            if name in self.written:
                continue
            with contextlib.suppress(OSError):
                os.unlink(_backup_path(path))


def _tools_helper_files(run: Run, cfg: dict[str, Any]) -> HostFiles:
    """The helper for the AI tools on a Pi (issue #1237): the image it was
    flashed with wrote it once, so an update brings it, as the installer
    does, to the version of the new image. ``tools_helper`` in the
    configuration says where it lives and as whom it runs."""
    unit_dir: str = cfg["unit_dir"]
    return HostFiles(
        run,
        "AI tools helper",
        TOOLS_IMAGE_DIR,
        {
            TOOLS_HELPER_NAME: (cfg["helper_file"], 0o644),
            TOOLS_SOCKET: (os.path.join(unit_dir, TOOLS_SOCKET), 0o644),
            TOOLS_SERVICE: (os.path.join(unit_dir, TOOLS_SERVICE), 0o644),
        },
    )


def _updater_files(run: Run, cfg: dict[str, Any]) -> HostFiles:
    """This program, its configuration and its units on a Pi (issue #1237):
    replaced with the new image's, they take effect with the next run. The
    run under way keeps the program it started with (Python has read it
    whole), so nothing is swapped under it."""
    unit_dir: str = cfg["unit_dir"]
    return HostFiles(
        run,
        "updater",
        UPDATER_IMAGE_DIR,
        {
            UPDATER_PROGRAM: (cfg["program"], 0o755),
            UPDATER_CONF: (CONFIG, 0o644),
            UPDATER_PATH_UNIT: (os.path.join(unit_dir, UPDATER_PATH_UNIT), 0o644),
            UPDATER_SERVICE: (os.path.join(unit_dir, UPDATER_SERVICE), 0o644),
            UPDATER_SETUP_SERVICE: (os.path.join(unit_dir, UPDATER_SETUP_SERVICE), 0o644),
        },
    )


def _ready_tools_helper(cfg: dict[str, Any], files: dict[str, bytes]) -> dict[str, bytes]:
    """The helper's units rendered for the user it runs as, as get-palaia.sh's
    tools_helper_render does."""
    ready = dict(files)
    for unit in (TOOLS_SOCKET, TOOLS_SERVICE):
        ready[unit] = files[unit].replace(b"@HELPER_USER@", cfg["user"].encode())
    return ready


def _ready_updater(run: Run, files: dict[str, bytes]) -> dict[str, bytes] | None:
    """The new updater's files as they are installed: the program only when
    it is a complete Python program, the configuration only when this kind
    of configuration, and the path unit with the configuration's host_dir
    (as build.sh renders it). None (with a note) otherwise."""
    program = files[UPDATER_PROGRAM]
    try:
        if not program.startswith(b"#!/usr/bin/env python3\n"):
            raise ValueError("it does not start as a Python program")
        compile(program, UPDATER_PROGRAM, "exec")
        cfg = check_config(json.loads(files[UPDATER_CONF].decode("utf-8")), UPDATER_CONF)
        if cfg["kind"] != "pi":
            raise ValueError("its configuration is not a Pi's")
    except (ValueError, SyntaxError, UnicodeDecodeError, RecursionError) as exc:
        run.note(f"the new image's updater cannot be used ({exc}); the one here stays")
        return None
    ready = dict(files)
    ready[UPDATER_PATH_UNIT] = files[UPDATER_PATH_UNIT].replace(
        b"@HOST_DIR@", cfg["host_dir"].encode()
    )
    return ready


def _from_image(
    run: Run, image: str, work: str, sets: list[HostFiles]
) -> list[dict[str, bytes] | None]:
    """Each set's files out of ``image``: one container is created (never
    started), each set's folder copied out of it, and the container removed
    with its anonymous volume, as get-palaia.sh's tools_helper_extract does."""
    found: list[dict[str, bytes] | None] = [None] * len(sets)
    cid = _docker("create", image)
    if not cid or not CONTAINER_RE.fullmatch(cid):
        run.note(f"could not create a container of {image} to copy files out of")
        return found
    try:
        for index, files in enumerate(sets):
            folder = os.path.join(work, f"image-{index}")
            os.mkdir(folder, 0o700)
            if _docker("cp", f"{cid}:{files.image_dir}/.", folder) is None:
                run.note(f"the new image carries no {files.what}; the one here stays")
                continue
            found[index] = files.read(folder)
    finally:
        # -v: the image declares a volume, and `create` made an empty one.
        _docker("rm", "-v", cid)
    return found


def _unit_active(unit: str) -> bool | None:
    """Whether systemd says ``unit`` is active; None when it does not say."""
    try:
        result = subprocess.run(
            ["systemctl", "is-active", "--quiet", unit],
            stdin=subprocess.DEVNULL,
            capture_output=True,
            timeout=30,
            check=False,
        )
    except (OSError, subprocess.TimeoutExpired):
        return None
    if result.returncode == 0:
        return True
    # 3: not active; 4: no such unit. Anything else: systemd did not answer.
    return False if result.returncode in (3, 4) else None


def _still_active(run: Run, units: list[str]) -> bool:
    """Whether each of ``units``, which ran before the update, runs."""
    down = [unit for unit in units if not _unit_active(unit)]
    for unit in down:
        run.note(f"{unit} ran before the update and does not run now")
    return not down


def _reload(run: Run, sets: list[HostFiles], active: list[str]) -> bool:
    """systemd reads the units again, and those whose files changed run with
    them: a helper that runs stops, and its socket starts the one now in
    place on the hub's next request; a changed path unit watches again.

    Each of ``active`` (the units that ran before the update) is started
    whatever state it is in now: a unit that failed is not running, and
    ``try-restart`` would leave it off. A unit that was off stays off. False
    when systemd refused a step, or one of ``active`` does not run
    afterwards."""

    def ask(*argv: str) -> bool:
        status = run.step(["systemctl", *argv])
        # 5: the unit is not known (any more), so it does not run either.
        if status == 0 or (argv[0] == "stop" and status == 5):
            return True
        run.note(f"'systemctl {' '.join(argv)}' ended with status {status}")
        return False

    names = {name for files in sets for name in files.changed}
    worked = ask("daemon-reload")
    again: list[str] = []
    if names & {TOOLS_HELPER_NAME, TOOLS_SOCKET, TOOLS_SERVICE}:
        # Both in one step: a request in between cannot start the helper
        # again, which would keep its socket from starting.
        worked = ask("stop", TOOLS_SOCKET, TOOLS_SERVICE) and worked
        again.append(TOOLS_SOCKET)
    if UPDATER_PATH_UNIT in names:
        again.append(UPDATER_PATH_UNIT)
    for unit in again:
        if unit in active:
            _reset_failed(run, [unit])
            worked = ask("restart", unit) and worked
    return _still_active(run, active) and worked


def _reset_failed(run: Run, units: list[str]) -> None:
    """systemd starts no unit that failed too often in a short time; this
    clears its count. It refuses for a unit without one, which is fine."""
    run.step(["systemctl", "reset-failed", *units])


@contextlib.contextmanager
def _no_stop() -> Iterator[None]:
    """Holds back a stop signal until the block is through; it is delivered
    then."""
    before = signal.pthread_sigmask(signal.SIG_BLOCK, _STOP_SIGNALS)
    try:
        yield
    finally:
        signal.pthread_sigmask(signal.SIG_SETMASK, before)


class PiChange:
    """What an update has changed on a Pi so far, and the one way back from
    every failure after its first replaced file."""

    def __init__(self, run: Run, services: list[str], old_id: str | None) -> None:
        self.run = run
        self.services = services
        self.old_id = old_id
        #: The file sets whose files were (or were being) replaced.
        self.sets: list[HostFiles] = []
        #: Of the units the new files belong to, those that ran before.
        self.active: list[str] = []
        self.reloaded = False
        self.restarted = False

    def install(self, files: HostFiles, found: dict[str, bytes]) -> bool:
        self.sets.append(files)
        return files.install(found)

    def reload(self) -> bool:
        self.reloaded = True
        return _reload(self.run, self.sets, self.active)

    def restart(self) -> None:
        self.restarted = True
        self.run.step(["systemctl", "restart", *self.services])

    def undo(self) -> bool:
        """Files, units and services as they were before. True when the
        files are back and so are the units that ran; whether palaia itself
        runs again is for the caller to wait for.

        Every part is tried whatever happens to the others, and a stop
        signal waits until all are through."""
        with _no_stop():
            back = [self._try(files.restore) for files in self.sets]
            # Also when systemd was not asked to read the new files yet: a
            # request may have started the new helper in between.
            if self.reloaded or any(files.changed - {ENV_NAME} for files in self.sets):
                back.append(self._try(lambda: _reload(self.run, self.sets, self.active)))
            if self.restarted:
                back.append(self._try(self._restart_again))
        return all(back)

    def _restart_again(self) -> bool:
        _reset_failed(self.run, self.services)
        self.run.step(["systemctl", "restart", *self.services])
        return True

    def _try(self, part: Callable[[], bool]) -> bool:
        try:
            return part()
        except Exception as exc:  # the other parts still have to be undone
            self.run.note(f"undoing the update hit an unexpected error: {exc!r}")
            return False

    def finish(self) -> None:
        """The update is through: the old files are not needed any more."""
        for files in self.sets:
            files.written = []
            files.forget()


def _go_back(run: Run, change: PiChange, problem: str) -> None:
    """Undoes ``change`` and writes the final status: ``problem``, and what
    palaia runs now."""
    current = run.status["from_version"]
    run.note(f"going back to {current}")
    restarted = change.restarted
    undone = change.undo()
    if restarted and not _wait_until_on(run, change.old_id):
        run.write(
            "failed",
            f"{problem} and going back to {current} did not work either; restart the device.",
        )
    elif not undone:
        run.write(
            "failed",
            f"{problem}; palaia runs {current}, but not everything around it could be put "
            "back. Restart the device.",
        )
    elif restarted:
        run.write("failed", f"{problem}; palaia went back to {current}.")
    else:
        run.write("failed", f"{problem}; nothing was changed, palaia still runs {current}.")


def update_pi(run: Run, version: str, work: str) -> None:
    current = run.status["from_version"]
    target = f"{IMAGE_REPO}:{version}"
    services: list[str] = run.cfg["services"]
    old_id = container_image(run.container)
    run.note(f"pulling {target}")
    new_info = image_info(target) if run.step(["docker", "pull", target]) == 0 else None
    if new_info is None:
        run.write(
            "failed",
            f"Could not download version {version}; nothing was changed, "
            f"palaia still runs {current}.",
        )
        return
    change = PiChange(run, services, old_id)
    try:
        problem = _change_pi(run, change, version, target, work, new_info.get("Id"))
    except BaseException as exc:
        # A stop signal or an unexpected error: act() writes the status.
        run.note(f"undoing what was changed so far: {exc!r}")
        change.undo()
        raise
    if problem is not None:
        _go_back(run, change, problem)
        return
    change.finish()
    run.write("done", f"palaia was updated from {current} to {version}.")


def _change_pi(
    run: Run, change: PiChange, version: str, target: str, work: str, new_id: str | None
) -> str | None:
    """Brings the Pi to ``version``; None when all of it runs, else what
    went wrong (the caller then undoes ``change``)."""
    # The AI tools helper and this updater come out of the new image with it.
    sets: list[HostFiles] = []
    if run.cfg.get("tools_helper"):
        sets.append(_tools_helper_files(run, run.cfg["tools_helper"]))
    if run.cfg.get("updater"):
        sets.append(_updater_files(run, run.cfg["updater"]))
    if sets:
        for files, found in zip(sets, _from_image(run, target, work, sets), strict=True):
            unit = UPDATER_PATH_UNIT
            if found is not None and files.image_dir == TOOLS_IMAGE_DIR:
                found = _ready_tools_helper(run.cfg["tools_helper"], found)
                unit = TOOLS_SOCKET
            elif found is not None and files.image_dir == UPDATER_IMAGE_DIR:
                found = _ready_updater(run, found)
            if found is None:
                continue
            run.note(f"bringing the {files.what} to the version of {version}")
            ran = _unit_active(unit)
            if ran is None:
                # Without knowing that, it could not be brought back.
                run.note(f"systemd does not say whether {unit} runs")
                return f"Could not bring the {files.what} to version {version}"
            if ran:
                change.active.append(unit)
            if not change.install(files, found):
                return f"Could not bring the {files.what} to version {version}"
        if change.sets and not change.reload():
            return f"palaia's helper services did not start with version {version}"
    env = HostFiles(run, "version setting", "", {ENV_NAME: (run.cfg["env_file"], 0o644)})
    if not change.install(env, {ENV_NAME: f"PALAIA_IMAGE={target}\n".encode()}):
        return f"Could not store version {version} as the one to run"
    run.note(f"restarting {' and '.join(change.services)} with {target}")
    change.restart()
    if not _wait_until_on(run, new_id):
        return f"Version {version} did not start"
    if not _still_active(run, change.active):
        return f"palaia's helper services did not stay up with version {version}"
    return None


def act(run: Run, raw: bytes | None) -> None:
    request, rid, reason = parse_request(raw)
    run.status["request_id"] = rid
    if raw is not None and request is None:
        with contextlib.suppress(ValueError, UnicodeDecodeError, RecursionError):
            claimed = json.loads(raw.decode("utf-8"))
            if isinstance(claimed, dict) and valid_version(claimed.get("version")):
                run.status["version"] = claimed["version"]
    run.status["from_version"] = running_version(run.container) or ""
    if request is None:
        run.write("rejected", reason)
        return
    version = request["version"]
    run.status["version"] = version
    try:
        _check(run, request)
    except Rejected as exc:
        run.write("rejected", str(exc))
        return
    work = tempfile.mkdtemp(prefix="palaia-updater-", dir=WORK)
    try:
        run.log_path = os.path.join(work, "update.log")
        run.write("running", f"Updating palaia from {run.status['from_version']} to {version}.")
        if run.cfg["kind"] == "installer":
            update_installer(run, version, work)
        else:
            update_pi(run, version, work)
    except BaseException as exc:  # every way out of a run ends in a final status
        if isinstance(exc, Stopped):
            why = f"the update helper was stopped ({exc})"
        else:
            why = "the update helper hit an unexpected error"
        run.note(f"{why}: {exc!r}")
        run.write("failed", stopped_message(version, why))
        if not isinstance(exc, Exception):
            raise
    finally:
        shutil.rmtree(work, ignore_errors=True)
        # The log is gone now, which may be the space the status needs.
        run.settle()


def cmd_run() -> int:
    try:
        cfg = load_config()
        host = HostDir(cfg["host_dir"])
    except (OSError, ValueError) as exc:
        say(f"cannot start: {exc}")
        return 1
    for signum in _STOP_SIGNALS:
        signal.signal(signum, _on_signal)
    lock = os.open(LOCK, os.O_RDWR | os.O_CREAT | os.O_NOFOLLOW | os.O_CLOEXEC, 0o600)
    run = Run(host, cfg)
    try:
        fcntl.flock(lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
    except BlockingIOError:
        # Another run holds the lock: this request waits for nobody.
        status = host.read(STATUS, MAX_MANIFEST_BYTES)
        with contextlib.suppress(ValueError, UnicodeDecodeError, TypeError):
            previous = json.loads(status or b"")
            if isinstance(previous, dict):
                run.status["version"] = str(previous.get("version") or "")
                run.status["from_version"] = str(previous.get("from_version") or "")
        run.reject_newcomer()
        return 0
    if not host.rename(REQUEST, TAKEN):
        # Nothing to do; a request an interrupted run took is cleared, and
        # it gets a status that says it stopped.
        _close_interrupted(host, "the server restarted or the update helper was stopped")
        return 0
    try:
        previous = container_image(run.container)
        act(run, host.read(TAKEN))
        # Its result is written: nothing below can change it. The installer
        # does this itself at its end.
        if run.status["state"] == "done" and cfg["kind"] == "pi":
            with contextlib.suppress(Exception):
                remove_old_images(run.container, previous)
    except BaseException as exc:
        # Ended before act() wrote a final state (a stop signal while it
        # checked the request, say): the consumed request still gets one.
        if not run.final:
            why = (
                f"the update helper was stopped ({exc})"
                if isinstance(exc, Stopped)
                else "the update helper hit an unexpected error"
            )
            with contextlib.suppress(Exception):
                run.write("failed", stopped_message(run.status["version"], why))
        if isinstance(exc, Stopped):
            return 1
        raise
    finally:
        # Kept while its result is not written: `finish` or the next run closes it.
        if not run.unwritten:
            host.remove(TAKEN)
    return 0


def _close_interrupted(host: HostDir, why: str) -> None:
    """Clears the request a run that is gone took, and gives it a final
    status, so the hub never waits for it and never shows an older result
    in its place: a status left `running` becomes `failed`, and a run
    stopped before its first status write (while it checked the request)
    gets a `failed` one rebuilt from the request it took."""
    taken = host.read(TAKEN) if host.exists(TAKEN) else None
    host.remove(TAKEN)
    raw = host.read(STATUS, MAX_MANIFEST_BYTES)
    try:
        status = json.loads(raw or b"")
    except (ValueError, UnicodeDecodeError):
        status = None
    if isinstance(status, dict) and status.get("state") == "running":
        version = status.get("version")
        status["state"] = "failed"
        status["message"] = stopped_message(version if valid_version(version) else "", why)
        status["finished_at"] = now()
        host.write_json(STATUS, status)
        say(f"failed: {status['message']}")
        return
    if taken is None:
        return
    _, rid, _ = parse_request(taken)
    if rid is not None and isinstance(status, dict) and status.get("request_id") == rid:
        return  # that request has its final status already
    version = ""
    with contextlib.suppress(ValueError, UnicodeDecodeError, RecursionError):
        claimed = json.loads(taken.decode("utf-8"))
        if isinstance(claimed, dict) and valid_version(claimed.get("version")):
            version = claimed["version"]
    message = stopped_message(version, why)
    host.write_json(
        STATUS,
        {
            "request_id": rid,
            "state": "failed",
            "version": version,
            "from_version": "",
            "message": message,
            "log_tail": [],
            "started_at": now(),
            "finished_at": now(),
        },
    )
    say(f"failed: {message}")


def cmd_finish() -> int:
    """ExecStopPost: runs after every end of palaia-updater.service, also
    when the run was killed or crashed and could not write its own status."""
    try:
        cfg = load_config()
        host = HostDir(cfg["host_dir"])
        lock = os.open(LOCK, os.O_RDWR | os.O_CREAT | os.O_NOFOLLOW | os.O_CLOEXEC, 0o600)
    except (OSError, ValueError) as exc:
        say(f"cannot check the last run: {exc}")
        return 0
    try:
        fcntl.flock(lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
    except BlockingIOError:
        return 0  # a run is still going; it writes its own status
    result = os.environ.get("SERVICE_RESULT", "")
    if result == "success" and not host.exists(TAKEN):
        why = "the update helper ended without a final word"
    else:
        why = f"the update helper ended early: {_SERVICE_RESULTS.get(result, 'it stopped')}"
    _close_interrupted(host, why)
    return 0


# --- setup --------------------------------------------------------------------


def _prepare_host_dir(host_dir: str) -> HostDir:
    """Creates `host/` owned by the hub's user."""
    parent, name = os.path.split(host_dir.rstrip("/"))
    parent_fd = os.open(parent, os.O_RDONLY | os.O_DIRECTORY | os.O_CLOEXEC)
    try:
        with contextlib.suppress(FileExistsError):
            os.mkdir(name, 0o755, dir_fd=parent_fd)
        fd = os.open(
            name, os.O_RDONLY | os.O_DIRECTORY | os.O_NOFOLLOW | os.O_CLOEXEC, dir_fd=parent_fd
        )
        try:
            if os.fstat(fd).st_uid != DATA_UID:
                os.fchown(fd, DATA_UID, DATA_UID)
                os.fchmod(fd, 0o755)
        finally:
            os.close(fd)
    finally:
        os.close(parent_fd)
    return HostDir(host_dir)


def watcher_active() -> bool:
    """palaia-updater.path runs, so a request starts an update."""
    return _unit_active(WATCHER) is True


def _wait_for_container(cfg: dict[str, Any], seconds: int) -> bool:
    parent = os.path.dirname(cfg["host_dir"].rstrip("/"))
    deadline = time.monotonic() + seconds
    while True:
        if container_running(cfg["container"]) and os.path.isdir(parent):
            return True
        if time.monotonic() >= deadline:
            return False
        time.sleep(POLL_SECONDS)


def cmd_setup(args: argparse.Namespace) -> int:
    if args.kind:
        options: dict[str, str] = {}
        for item in args.option:
            key, sep, value = item.partition("=")
            if not sep or key not in INSTALL_OPTIONS:
                say(f"unknown option {key!r}")
                return 2
            options[key] = value
        cfg: dict[str, Any] = {
            "kind": args.kind,
            "host_dir": args.host_dir,
            "container": args.container,
            "install_options": options,
        }
        data = (json.dumps(cfg, indent=2, sort_keys=True) + "\n").encode("utf-8")
        _write_root_file(CONFIG, data, 0o600)
    try:
        cfg = load_config()
    except (OSError, ValueError) as exc:
        say(f"cannot set up: {exc}")
        return 1
    if args.wait and not _wait_for_container(cfg, args.wait):
        say(f"{cfg['container']} did not start; the update button stays off until it runs")
        return 1
    try:
        host = _prepare_host_dir(cfg["host_dir"])
    except OSError as exc:
        say(f"could not prepare {cfg['host_dir']}: {exc}")
        return 1
    # The marker turns the hub's update button on: only while the watcher
    # runs, else the button would write requests nobody acts on.
    if not watcher_active():
        host.remove(MARKER)
        say(f"{WATCHER} is not running, so the update button stays off")
        return 1
    host.write_json(MARKER, {"kind": cfg["kind"], "updater_version": UPDATER_VERSION})
    say(f"ready: {cfg['host_dir']}/{REQUEST} starts an update")
    return 0


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(prog="palaia-updater")
    sub = parser.add_subparsers(dest="command", required=True)
    sub.add_parser("run")
    sub.add_parser("finish")
    setup = sub.add_parser("setup")
    setup.add_argument("--kind", choices=("installer", "pi"))
    setup.add_argument("--host-dir")
    setup.add_argument("--container", default="palaia")
    setup.add_argument("--option", action="append", default=[])
    setup.add_argument("--wait", type=int, default=0)
    old_images = sub.add_parser("remove-old-images")
    old_images.add_argument("--container", required=True)
    old_images.add_argument("--previous", required=True)
    args = parser.parse_args(argv)
    if args.command == "run":
        return cmd_run()
    if args.command == "finish":
        return cmd_finish()
    if args.command == "remove-old-images":
        remove_old_images(args.container, args.previous)
        return 0
    if args.kind and not (args.host_dir and args.host_dir.startswith("/")):
        parser.error("--kind needs an absolute --host-dir")
    return cmd_setup(args)


if __name__ == "__main__":
    sys.exit(main())
