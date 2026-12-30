"""Release-channel update check (SPEC-501 deliverable #3/#4, amendment
2026-12-09).

Compares this hub's own version against the latest version published on
the user's update channel — ``GET /api/update/check``'s job. The channel is
the user's setting (``update_channel`` in ``config.yaml``, see
:mod:`palaia_hub.update_service`), not the channel baked into the image:

* ``stable`` ("Releases only") reads the ``:stable`` tag and offers only a
  final release. Before the first final release there is no ``:stable``;
  the hub then reports ``up_to_date`` with the reason "no release yet".
* ``beta`` ("Test versions too") reads ``:stable`` *and* ``:beta`` and
  offers whichever is newer by SemVer precedence — a final release that is
  newer than the last test version is offered too.

A tag the registry answers 404 for counts as not published. Three states,
and only three: ``up_to_date``, ``update_available``, ``cannot_check``. The
last one is deliberate: any network failure, timeout, oversized response,
or unparsable answer collapses to "could not check", never an error page
(this SPEC's non-negotiable: offline-safe).

The remote version comes from the GHCR image manifest's own
``org.opencontainers.image.version`` OCI annotation (set by the release
workflow's ``docker/build-push-action`` ``annotations`` input — see
``.github/workflows/v3-release.yml``), read via the same anonymous
token-then-manifest flow ``docker pull`` uses against a public GHCR image.
A multi-platform channel tag resolves to an OCI *index*; the annotation is
read from the index itself when present and otherwise from the first
linux/amd64|arm64 platform manifest the index points at (#319: buildx
writes ``--annotation`` to the platform manifests only unless told to
annotate the index too, and older releases were built that way)
(`GHCR API reference
<https://docs.github.com/en/packages/working-with-a-github-packages-registry/working-with-the-container-registry>`_,
`OCI Distribution Spec token auth
<https://github.com/opencontainers/distribution-spec/blob/main/spec.md#endpoints>`_).
No credentials are ever sent or needed — palaia's own images are public.

An ``edge`` image is never version-compared, whatever its update channel:
it moves on every ``main`` build and carries no stable
``org.opencontainers.image.version`` (its own tag is a moving target, not a
release), so checking it would either lie about "up to date" or nag on
every commit. It reports ``cannot_check`` with an honest reason instead.
"""

from __future__ import annotations

import re
import shlex
import time
from collections.abc import Mapping
from dataclasses import dataclass
from typing import Literal

import httpx

from .netroute.transport import routed_client
from .security.bounded_fetch import ResponseTooLargeError, get_bounded

Channel = Literal["edge", "beta", "stable"]
#: The two published channel tags a check reads.
ChannelTag = Literal["stable", "beta"]
UpdateState = Literal["up_to_date", "update_available", "cannot_check"]
#: How this hub was installed (SPEC-501 deliverable #4, issue #822):
#: ``installer`` (``get-palaia.sh``), ``pi`` (the Raspberry Pi image),
#: ``docker`` (the documented ``docker run`` commands), ``compose``, an app
#: store, or ``unknown``. See :attr:`palaia_hub.config.HubConfig.deployment`.
Deployment = Literal[
    "installer", "pi", "docker", "compose", "umbrel", "casaos", "runtipi", "truenas", "unknown"
]

#: The published image this hub's channel tags live on. Not configurable
#: (like the curated index's pinned public key, MASTERPLAN-consistent):
#: this is palaia's own release, not a bring-your-own registry setting.
DEFAULT_OWNER = "byte5ai"
DEFAULT_IMAGE = "palaia"
DEFAULT_REGISTRY = "https://ghcr.io"

DEFAULT_TIMEOUT_SECONDS = 6.0
DEFAULT_MAX_BYTES = 2 * 1024 * 1024

_INDEX_MEDIA_TYPES = frozenset(
    (
        "application/vnd.oci.image.index.v1+json",
        "application/vnd.docker.distribution.manifest.list.v2+json",
    )
)
_IMAGE_MANIFEST_MEDIA_TYPES = (
    "application/vnd.oci.image.manifest.v1+json",
    "application/vnd.docker.distribution.manifest.v2+json",
)
_MANIFEST_ACCEPT = ", ".join((*sorted(_INDEX_MEDIA_TYPES), *_IMAGE_MANIFEST_MEDIA_TYPES))
_IMAGE_MANIFEST_ACCEPT = ", ".join(_IMAGE_MANIFEST_MEDIA_TYPES)
_VERSION_ANNOTATION = "org.opencontainers.image.version"
#: Platform children of an index worth descending into for the annotation
#: — the two the release workflow builds. Attestation manifests (buildx
#: provenance/SBOM) advertise ``architecture: unknown`` and are skipped.
_PLATFORM_ARCHITECTURES = frozenset(("amd64", "arm64"))

_VERSION_RE = re.compile(
    r"^(?P<core>\d+(?:\.\d+)*)"
    r"(?:-(?P<prerelease>[0-9A-Za-z-]+(?:\.[0-9A-Za-z-]+)*))?"
    r"(?:\+[0-9A-Za-z-]+(?:\.[0-9A-Za-z-]+)*)?$"
)
_IDENTIFIER_RUNS_RE = re.compile(r"\d+|[^\d]+")

_STORE_NAMES: dict[str, str] = {
    "umbrel": "Umbrel",
    "casaos": "CasaOS",
    "runtipi": "Runtipi",
    "truenas": "TrueNAS SCALE",
}

#: The docs section that explains updating every kind of install.
UPDATE_DOCS_URL = "https://palaia.byte5.ai/docs/install/#later-updating"
#: The image every channel tag and version tag lives on.
IMAGE_REPO = f"ghcr.io/{DEFAULT_OWNER}/{DEFAULT_IMAGE}"
_INSTALLER_URL = "https://get.palaia.ai"
#: What the Pi image's updater works with (``pi-image/updater.conf``,
#: ``pi-image/systemd/``); ``test_update_guidance.py`` checks them there.
_PI_ENV_FILE = "/etc/palaia/palaia.env"
_PI_SERVICES = ("palaia", "palaia-addons")
_PI_BUTTON_SETUP = "palaia-updater-setup"

#: The installer options a re-run needs to find an install again, as the
#: installer hands them to the hub (``PALAIA_INSTALL_OPTIONS``, written by
#: ``rerun_options`` in ``deploy/get-palaia.sh``, the list the update helper
#: keeps too). Anything else in that variable is ignored: never a key or a
#: code, and the data folder a re-run finds by itself.
_RERUN_OPTIONS = (
    "PALAIA_CONTAINER_NAME",
    "PALAIA_NO_TAILSCALE",
    "PALAIA_TS_LOGIN_SERVER",
    "PALAIA_TS_HOSTNAME",
)
#: Option values a re-run would also choose without being told.
_RERUN_DEFAULTS = {"PALAIA_CONTAINER_NAME": "palaia"}

#: The hub's ``docker run`` command of ``v3/deploy/README.md``'s Quick start,
#: Linux form (host network, cloud entry on loopback), with ``{image}`` in
#: place of the image. ``test_update_guidance.py`` keeps it equal to the
#: README character for character.
_DOCKER_RUN_HUB_LINUX = (
    "docker run -d --name palaia \\\n"
    "  --network host -e PALAIA_CLOUD_BIND=127.0.0.1 \\\n"
    "  -e PALAIA_INSTALL=docker \\\n"
    "  -v palaia_home:/data -v palaia_addons_control:/run/palaia-addons \\\n"
    "  --restart unless-stopped \\\n"
    "  --security-opt no-new-privileges:true --cap-drop ALL \\\n"
    "  --read-only --tmpfs /tmp --tmpfs /run \\\n"
    "  {image}"
)
_DOCKER_RUN_ADDONS_LINUX = (
    "docker run -d --name palaia-addons --entrypoint palaia --workdir / --user 0:0 "
    "--network none \\\n"
    "  -v /var/run/docker.sock:/var/run/docker.sock \\\n"
    "  -v palaia_addons_control:/run/palaia-addons \\\n"
    "  -e PALAIA_HUB_CONTAINER=palaia \\\n"
    '  --health-cmd "grep -qF /run/palaia-addons/supervisor.sock /proc/net/unix" \\\n'
    "  --health-interval 30s --health-timeout 5s --health-start-period 10s --health-retries 3 \\\n"
    "  --restart unless-stopped \\\n"
    "  --security-opt no-new-privileges:true --cap-drop ALL --cap-add CHOWN \\\n"
    "  --read-only --tmpfs /tmp \\\n"
    "  {image} supervisor"
)
#: The Docker Desktop pair: one line each (PowerShell does not continue a
#: line ending in a backslash), the ports published instead of the
#: host network. PALAIA_CLOUD_HOST_PORT also tells the hub that the cloud
#: entry's port is among them (:func:`cloud_port_commands`).
_DOCKER_RUN_HUB_DESKTOP = (
    "docker run -d --name palaia -p 8420:8420 -p 127.0.0.1:8422:8422 "
    "-e PALAIA_CLOUD_HOST_PORT=8422 -e PALAIA_INSTALL=docker -v palaia_home:/data "
    "-v palaia_addons_control:/run/palaia-addons --restart unless-stopped "
    "--security-opt no-new-privileges:true --cap-drop ALL --read-only --tmpfs /tmp "
    "--tmpfs /run {image}"
)
_DOCKER_RUN_ADDONS_DESKTOP = (
    "docker run -d --name palaia-addons --entrypoint palaia --workdir / --user 0:0 "
    "--network none -v /var/run/docker.sock:/var/run/docker.sock "
    "-v palaia_addons_control:/run/palaia-addons -e PALAIA_HUB_CONTAINER=palaia "
    '--health-cmd "grep -qF /run/palaia-addons/supervisor.sock /proc/net/unix" '
    "--health-interval 30s "
    "--health-timeout 5s --health-start-period 10s --health-retries 3 "
    "--restart unless-stopped --security-opt no-new-privileges:true --cap-drop ALL "
    "--cap-add CHOWN --read-only --tmpfs /tmp {image} supervisor"
)


def docker_run_commands(*, tag: str, desktop: bool) -> tuple[str, str]:
    """The documented ``docker run`` pair (hub, add-on supervisor) for ``tag``:
    the Linux form, or the Docker Desktop form with the port published."""
    image = f"{IMAGE_REPO}:{tag}"
    if desktop:
        return (
            _DOCKER_RUN_HUB_DESKTOP.format(image=image),
            _DOCKER_RUN_ADDONS_DESKTOP.format(image=image),
        )
    return (
        _DOCKER_RUN_HUB_LINUX.format(image=image),
        _DOCKER_RUN_ADDONS_LINUX.format(image=image),
    )


def _cloud_port_check(tag: str) -> str:
    """Opens the cloud entry's port the way the Docker Desktop command does,
    with a container that ends at once: Docker refuses while another program
    holds the port. Docker's own command, because Terminal and PowerShell
    share no other one for it."""
    return f"docker run --rm -p 127.0.0.1:8422:8422 --entrypoint true {IMAGE_REPO}:{tag}"


def cloud_port_commands(channel: str, environ: Mapping[str, str]) -> tuple[str, str] | None:
    """What starts palaia again with its cloud entry (port 8422) open on this
    computer; ``None`` where nothing says it is closed (issue #1395).

    Two steps, the second only once the first worked: the port is free, then
    the old containers go and the new ones start (issue #1431).

    The Docker Desktop command up to 3.1.0-rc8 published port 8420 only, so a
    tunnel on the computer reached nothing. Every documented way to start
    palaia names the port in the environment or listens on the computer's own
    network, except that one."""
    if environ.get("PALAIA_CLOUD_HOST_PORT") or environ.get("PALAIA_CLOUD_BIND"):
        return None
    start = docker_run_commands(tag=channel, desktop=True)
    return _cloud_port_check(channel), "\n".join(("docker rm -f palaia palaia-addons", *start))


#: What a compose install runs to download and start what its file names:
#: the last part of the dashboard's compose line, and the line
#: ``palaia update`` prints after it set the tag itself.
COMPOSE_UPDATE_LINE = "docker compose pull && docker compose up -d"
#: The same in Windows PowerShell, which (5.1) has no ``&&``: the restart only
#: once the download worked.
COMPOSE_UPDATE_POWERSHELL = "docker compose pull; if ($?) { docker compose up -d }"
#: The compose file the install guide ships.
COMPOSE_FILE = "docker-compose.yml"


def _compose(file: str | None) -> str:
    """``docker compose``, with ``-f`` and the file quoted for ``sh`` when
    the person named a compose file of their own (issue #1091): without it
    every call works on the project in the current folder instead."""
    if file is None:
        return "docker compose"
    return f"docker compose -f {shlex.quote(file)}"


def _compose_powershell(file: str | None) -> str:
    """:func:`_compose` for PowerShell, the file in single quotes (a quote
    inside doubled), which PowerShell takes literally."""
    if file is None:
        return "docker compose"
    quoted = file.replace("'", "''")
    return f"docker compose -f '{quoted}'"


def compose_pull_line(file: str | None = None) -> str:
    """:data:`COMPOSE_UPDATE_LINE` for the compose file ``file``."""
    compose = _compose(file)
    return f"{compose} pull && {compose} up -d"


def compose_pull_powershell(file: str | None = None) -> str:
    """:data:`COMPOSE_UPDATE_POWERSHELL` for the compose file ``file``."""
    compose = _compose_powershell(file)
    return f"{compose} pull; if ($?) {{ {compose} up -d }}"


def _compose_retag_line(tag: str) -> str:
    """The ``sed`` call that points every ``IMAGE_REPO:<tag>`` in the compose
    file at ``tag``: both palaia services, whatever tag or version they
    named."""
    repo = IMAGE_REPO.replace(".", "\\.")
    return f"sed -i.bak -E 's#({repo}):[A-Za-z0-9_.-]+#\\1:{tag}#' {COMPOSE_FILE}"


def compose_check_line(tag: str, file: str | None = None) -> str:
    """The shell step that stops a compose update unless compose itself
    resolves every palaia image to ``IMAGE_REPO:<tag>`` (issue #1049).

    ``sed`` succeeds on a file whose palaia image is a variable
    (``palaia:${PALAIA_TAG:-stable}``) or pinned to a digest (``@sha256:…``)
    without changing the image compose uses, and the pull and restart after
    it would start the version before. ``docker compose config --images``
    prints each service's image as compose resolves it (variables filled
    in), so this compares what will actually run. At least one service must
    name palaia; every one that does must name exactly the target. The bare
    repository name (no tag, which Docker reads as ``latest``) names palaia
    too (issue #1091).
    """
    want = f"{IMAGE_REPO}:{tag}"
    refusal = _compose_refusal(want)
    program = (
        '$0 == repo || index($0, repo ":") == 1 || index($0, repo "@") == 1 '
        "{ n++; if ($0 != want) bad = 1 } "
        'END { if (bad || n == 0) { print msg > "/dev/stderr"; exit 1 } }'
    )
    return (
        f"{_compose(file)} config --images | awk"
        f" -v repo={shlex.quote(IMAGE_REPO)} -v want={shlex.quote(want)}"
        f" -v msg={shlex.quote(refusal)} {shlex.quote(program)}"
    )


def _compose_refusal(want: str) -> str:
    return (
        "palaia: a variable, a digest or a missing tag in the compose file still picks "
        "another palaia version. Nothing was downloaded. Set both palaia images to "
        f"{want}, then run this again."
    )


def compose_update_line(tag: str, file: str | None = None) -> str:
    """The pull and restart for ``tag``, run only once compose resolves the
    palaia images to it (:func:`compose_check_line`)."""
    return f"{compose_check_line(tag, file)} && {compose_pull_line(file)}"


def compose_update_powershell(tag: str, file: str | None = None) -> str:
    """:func:`compose_update_line` for Windows PowerShell, which has no
    ``awk`` (and Windows PowerShell 5.1 no ``&&``): the same check of what
    ``docker compose config --images`` resolves, written in PowerShell
    itself, then the pull and, only once it worked, the restart. Runs in
    Windows PowerShell 5.1 and PowerShell 7 alike.

    Issue #1091: the images are read only from a ``config`` that worked,
    compared case-sensitively as the ``awk`` check does (``-clike``,
    ``-ceq``, ``-cne``; PowerShell's plain operators ignore case), and a
    refusal ``throw``s, so the command fails instead of ending as if it
    had worked."""
    want = f"{IMAGE_REPO}:{tag}"
    compose = _compose_powershell(file)
    unreadable = "palaia: docker compose could not read the compose file. Nothing was downloaded."
    return (
        f"$i = @({compose} config --images); "
        f"if ($LASTEXITCODE -ne 0) {{ throw '{unreadable}' }}; "
        f"$p = @($i | Where-Object {{ $_ -ceq '{IMAGE_REPO}' -or "
        f"$_ -clike '{IMAGE_REPO}:*' -or $_ -clike '{IMAGE_REPO}@*' }}); "
        f"if ($p.Count -eq 0 -or @($p | Where-Object {{ $_ -cne '{want}' }}).Count -gt 0) "
        f"{{ throw '{_compose_refusal(want)}' }}; "
        f"{compose_pull_powershell(file)}"
    )


def _docker_guidance(
    target: str, tag: str, *, desktop: bool, cloud_port_closed: bool
) -> UpdateGuidance:
    """Issue #881: the old palaia is removed only once the new version is
    downloaded. A failed download used to remove it anyway, and the start
    commands after it failed too: palaia was down. On Linux one command
    chains the steps with ``&&``. Docker Desktop's commands are pasted into
    Windows PowerShell too, which has no ``&&``: there the download is a
    step of its own, run before the rest. A palaia started without the cloud
    entry's port gets it with these commands, so the port is checked first,
    too (issue #1431); one that has it holds it itself."""
    pull = f"docker pull {IMAGE_REPO}:{tag}"
    remove = "docker rm -f palaia palaia-addons"
    hub, addons = docker_run_commands(tag=tag, desktop=desktop)
    keeps = (
        "Your data stays in its volume. If you changed a name, port or volume in "
        "those commands when you installed palaia, change it here the same way."
    )
    if desktop and cloud_port_closed:
        return UpdateGuidance(
            kind="command",
            message=f"Run these on the computer palaia runs on, one after the other, each "
            f"only once the one before worked. The first downloads {target}. The second "
            f"checks that port 8422 is free, which a tunnel for cloud AI apps uses. If it "
            f"reports an error, another program uses that port. The third removes the old "
            f"palaia and starts the new one with the install guide's commands. {keeps}",
            commands=(pull, _cloud_port_check(tag), f"{remove}\n{hub}\n{addons}"),
        )
    if desktop:
        return UpdateGuidance(
            kind="command",
            message=f"Run these on the computer palaia runs on, one after the other. The "
            f"first downloads {target}. Run the second only once that worked: it removes "
            f"the old palaia and starts the new one with the install guide's commands. "
            f"{keeps}",
            commands=(pull, f"{remove}\n{hub}\n{addons}"),
        )
    return UpdateGuidance(
        kind="command",
        message=f"Run this command on the computer palaia runs on. It downloads {target} "
        f"and, only once that worked, removes the old palaia and starts the new one with "
        f"the install guide's commands. {keeps}",
        commands=(f"{pull} && \\\n  {remove} && \\\n  {hub} && \\\n  {addons}",),
    )


def _rerun_assignments(install_options: str) -> list[str]:
    """``KEY=value`` words for the installer line, from the whitespace-
    separated ``PALAIA_INSTALL_OPTIONS``: only the re-run options, without
    the ones a re-run picks anyway, each value quoted for the shell."""
    assignments: list[str] = []
    for word in install_options.split():
        key, sep, value = word.partition("=")
        if not sep or not value or key not in _RERUN_OPTIONS:
            continue
        if _RERUN_DEFAULTS.get(key) == value:
            continue
        assignments.append(f"{key}={shlex.quote(value)}")
    return assignments


def _installer_line(tag: str, install_options: str) -> str:
    """The install line that updates this install: its re-run options, and
    ``PALAIA_CHANNEL=beta`` when the offer is a test version (without it the
    line installs the newest release, which would be no update, or a step
    back)."""
    assignments = _rerun_assignments(install_options)
    if tag == "beta":
        assignments.append("PALAIA_CHANNEL=beta")
    return " ".join([f"curl -fsSL {_INSTALLER_URL} |", *assignments, "sh"])


@dataclass(frozen=True, slots=True)
class UpdateGuidance:
    """What a user without the update button is told (SPEC-501 deliverable
    #4, issue #822): plain words, and the commands that install the offered
    version on this kind of install.

    ``kind`` picks the shape: ``command`` — ``commands`` hold what to run,
    shown as one block with one copy button; ``store`` — the app store this
    install came from updates it (no command); ``link`` — palaia does not
    know how it was installed, ``docs_url`` explains every way. ``docs_url``
    is set for every kind.
    """

    kind: Literal["store", "command", "link"]
    message: str
    commands: tuple[str, ...] = ()
    docs_url: str = UPDATE_DOCS_URL
    #: What Windows runs in PowerShell in place of ``commands``, where
    #: those need a Unix shell (compose: ``sed``, ``awk``); else empty.
    windows_commands: tuple[str, ...] = ()


def update_guidance(
    deployment: Deployment,
    *,
    version: str | None = None,
    tag: str = "stable",
    install_options: str = "",
    docker_desktop: bool = False,
    cloud_port_closed: bool = False,
) -> UpdateGuidance:
    """SPEC-501 deliverable #4: how to install ``version`` (published on the
    channel tag ``tag``) on this kind of install, in plain words.

    ``install_options`` is the installer's ``PALAIA_INSTALL_OPTIONS``;
    ``docker_desktop`` picks the Docker Desktop form of the documented
    ``docker run`` commands (no host network), and ``cloud_port_closed`` says
    that this palaia runs without the cloud entry's port. Never a silent in-place swap:
    every path ends with the user, or their app store, starting the update.
    """
    target = f"version {version}" if version else "the new version"
    store_name = _STORE_NAMES.get(deployment)
    if store_name is not None:
        return UpdateGuidance(
            kind="store",
            message=f"{store_name} updates palaia for you: open {store_name}, where you "
            f"installed palaia, and install the update there. Your data stays.",
        )
    if deployment == "installer":
        return UpdateGuidance(
            kind="command",
            message=f"Run this command once on your palaia server. It installs {target} "
            "and the update button. Your data, name, ports and cloud access stay. After "
            "that, palaia updates with one click in Settings › Updates.",
            commands=(_installer_line(tag, install_options),),
        )
    if deployment == "pi":
        # The updater's own steps on the Pi image (palaia-updater.py,
        # update_pi): download the version, pin it in the units' environment
        # file, restart the hub and the add-on supervisor. Then the setup that
        # turns the button on, which did not finish when the button is
        # missing on this image; it waits for palaia to run by itself.
        image = f"{IMAGE_REPO}:{version or tag}"
        return UpdateGuidance(
            kind="command",
            message=f"Log in on your Raspberry Pi, with a keyboard and screen or over SSH, "
            f"and run this command once. It downloads {target}, restarts palaia with it "
            "and turns the update button back on. Your data stays.",
            commands=(
                f"sudo docker pull {image}"
                f" && echo PALAIA_IMAGE={image} | sudo tee {_PI_ENV_FILE} >/dev/null"
                f" && sudo systemctl restart {' '.join(_PI_SERVICES)}"
                f" && sudo systemctl start --no-block {_PI_BUTTON_SETUP}",
            ),
        )
    if deployment == "docker":
        return _docker_guidance(
            target, tag, desktop=docker_desktop, cloud_port_closed=cloud_port_closed
        )
    if deployment == "compose":
        # Issue #881: `docker compose pull` gets what the compose file names,
        # which may be another tag than the offer's, or a version number. The
        # line first sets both services' image to the offered tag; `sed -i.bak`
        # is the in-place edit GNU and BSD sed (macOS) both understand.
        return UpdateGuidance(
            kind="command",
            message=f"Run this command in the folder with your compose file. It first changes "
            f"{COMPOSE_FILE} to get {target} (the old file stays as {COMPOSE_FILE}.bak), then "
            f"downloads it and restarts palaia with it. Your data stays. If your compose file "
            f"has another name, put that name in the command. It stops before the download "
            f"if the file still lets a variable or a digest pick another version. On Windows, "
            f"without sed: in both palaia lines of the file, change what follows 'palaia:' to "
            f"'{tag}' yourself, then run the command for Windows in PowerShell instead.",
            commands=(f"{_compose_retag_line(tag)} && {compose_update_line(tag)}",),
            windows_commands=(compose_update_powershell(tag),),
        )
    return UpdateGuidance(
        kind="link",
        message="palaia doesn't know how it was installed here, so it can't show you the "
        "one command for it. The update guide shows the steps for each way to install palaia.",
    )


@dataclass(frozen=True, slots=True)
class UpdateCheckResult:
    state: UpdateState
    #: The channel the check compared against: the hub's update channel, or
    #: ``edge`` for an edge image (which is never version-checked).
    channel: Channel
    current_version: str
    latest_version: str | None
    checked_at: float
    deployment: Deployment
    guidance: UpdateGuidance
    #: Set when ``state == "cannot_check"`` (the honest reason, never shown
    #: as an error page, per this SPEC's offline-safe requirement), and on
    #: ``up_to_date`` when the channel has nothing published yet.
    reason: str | None = None
    #: Which published tag ``latest_version`` was read from — on the beta
    #: channel the newer of ``stable`` and ``beta``. ``None`` when nothing
    #: was read.
    latest_tag: ChannelTag | None = None


#: Sortable form of a version: ``(core, 1, ())`` for a final release and
#: ``(core, 0, <pre-release key>)`` for a pre-release, so that a final
#: release outranks every pre-release of the same core (SemVer 2.0 §11).
_VersionKey = tuple[tuple[int, ...], int, tuple[tuple[tuple[int, int, str], ...], ...]]


def _identifier_key(identifier: str) -> tuple[tuple[int, int, str], ...]:
    """SemVer §11 ordering for one pre-release identifier: numeric
    identifiers compare numerically and rank below alphanumeric ones, which
    compare lexically. One pragmatic extension: an alphanumeric identifier
    is split into its text and digit runs (``rc10`` -> ``rc``, ``10``) so
    the house style ``rc1 < rc2 < rc10`` holds, where strict ASCII order
    would put ``rc10`` before ``rc2``."""
    runs = _IDENTIFIER_RUNS_RE.findall(identifier)
    return tuple((0, int(run), "") if run.isdigit() else (1, 0, run) for run in runs)


def _parse_version(text: str) -> _VersionKey | None:
    """Best-effort SemVer parse into a sortable key, ``None`` for anything
    that isn't ``<digits>(.<digits>)*`` with an optional ``-<pre-release>``
    and optional ``+<build>`` — those make :func:`_compare_versions` fall
    back to "any difference is an update". Build metadata (``+edge.<sha>``
    on the edge channel's annotation) is ignored per SemVer §10; the
    pre-release part orders per §11 with ``1.2.3-rc1 < 1.2.3``."""
    match = _VERSION_RE.match(text.strip())
    if match is None:
        return None
    core = tuple(int(part) for part in match.group("core").split("."))
    prerelease = match.group("prerelease")
    if prerelease is None:
        return (core, 1, ())
    return (core, 0, tuple(_identifier_key(part) for part in prerelease.split(".")))


def _compare_versions(current: str, latest: str) -> UpdateState:
    """``update_available`` only when ``latest`` outranks ``current`` —
    never for an equal version and never for a downgrade (a hub on
    ``3.0.0`` is not nagged about ``3.0.0-rc2``)."""
    if current == latest:
        return "up_to_date"
    current_parsed = _parse_version(current)
    latest_parsed = _parse_version(latest)
    if current_parsed is not None and latest_parsed is not None:
        return "update_available" if latest_parsed > current_parsed else "up_to_date"
    # Unparsable version strings on either side: any difference is reported
    # as an update rather than silently treated as "up to date" — a hub
    # that cannot tell versions apart should not tell the operator
    # everything is fine.
    return "update_available"


def _is_final_release(version: str) -> bool:
    """A parsable version without a pre-release part (``3.0.0``, not
    ``3.0.0-rc1``). Unparsable text is not a final release: the stable
    channel offers only what it can prove is one."""
    parsed = _parse_version(version)
    return parsed is not None and parsed[1] == 1


def _newest(candidates: list[tuple[ChannelTag, str]]) -> tuple[ChannelTag, str]:
    """The candidate with the highest SemVer precedence; on a tie (the
    same version on both tags) the first one listed."""
    best_tag, best = candidates[0]
    for tag, version in candidates[1:]:
        if _compare_versions(best, version) == "update_available":
            best_tag, best = tag, version
    return best_tag, best


def _version_annotation(document: object) -> str | None:
    """The ``org.opencontainers.image.version`` annotation of a manifest,
    index, or index child descriptor — ``None`` when absent or malformed."""
    if not isinstance(document, dict):
        return None
    annotations = document.get("annotations")
    if not isinstance(annotations, dict):
        return None
    version = annotations.get(_VERSION_ANNOTATION)
    return version if isinstance(version, str) and version else None


def _is_index(manifest: dict[str, object]) -> bool:
    return manifest.get("mediaType") in _INDEX_MEDIA_TYPES or isinstance(
        manifest.get("manifests"), list
    )


def _first_platform_child(index: dict[str, object]) -> dict[str, object] | None:
    """The first linux/amd64|arm64 child descriptor of an OCI index, skipping
    buildx attestation entries (``architecture: unknown``)."""
    children = index.get("manifests")
    if not isinstance(children, list):
        return None
    for child in children:
        if not isinstance(child, dict):
            continue
        platform = child.get("platform")
        if not isinstance(platform, dict):
            continue
        if (
            platform.get("os") == "linux"
            and platform.get("architecture") in _PLATFORM_ARCHITECTURES
        ):
            return child
    return None


async def _get_registry_json(
    client: httpx.AsyncClient,
    url: str,
    *,
    what: str,
    not_found: str,
    headers: dict[str, str] | None = None,
    params: dict[str, str] | None = None,
    timeout_seconds: float,
    max_bytes: int,
    missing_is_absent: bool = False,
) -> dict[str, object]:
    """One registry GET, decoded as a JSON object — every failure mode
    becomes a :class:`_CheckFailed` naming ``what`` was being fetched.
    With ``missing_is_absent``, a 404 raises :class:`_TagMissing` instead:
    the tag is simply not published (yet)."""
    try:
        response = await get_bounded(
            client,
            url,
            headers=headers,
            params=params,
            timeout=timeout_seconds,
            max_bytes=max_bytes,
        )
    except ResponseTooLargeError as exc:
        raise _CheckFailed(f"{what} {exc}") from exc
    except httpx.TimeoutException as exc:
        raise _CheckFailed(f"timed out fetching {what} after {timeout_seconds:.0f}s") from exc
    except httpx.RequestError as exc:
        raise _CheckFailed(f"network error fetching {what}: {exc}") from exc
    if response.status_code == 404:
        raise (_TagMissing if missing_is_absent else _CheckFailed)(not_found)
    if response.status_code >= 400:
        raise _CheckFailed(f"registry answered HTTP {response.status_code} for {what}")
    try:
        document = response.json()
    except ValueError as exc:
        raise _CheckFailed(f"{what} response was not valid JSON") from exc
    if not isinstance(document, dict):
        raise _CheckFailed(f"{what} response was not a JSON object")
    return document


async def _fetch_token(
    client: httpx.AsyncClient,
    *,
    owner: str,
    image: str,
    registry: str,
    timeout_seconds: float,
    max_bytes: int,
) -> str:
    """The anonymous pull token ``docker pull`` uses for a public image."""
    token_document = await _get_registry_json(
        client,
        f"{registry}/token",
        what="a registry token",
        not_found="registry token endpoint answered HTTP 404",
        params={"service": "ghcr.io", "scope": f"repository:{owner}/{image}:pull"},
        timeout_seconds=timeout_seconds,
        max_bytes=max_bytes,
    )
    token = token_document.get("token")
    if not isinstance(token, str) or not token:
        raise _CheckFailed("registry token response was not the expected shape")
    return token


async def _fetch_tag_version(
    client: httpx.AsyncClient,
    *,
    token: str,
    owner: str,
    image: str,
    tag: str,
    registry: str,
    timeout_seconds: float,
    max_bytes: int,
) -> str:
    """Return the remote tag's ``org.opencontainers.image.version``
    annotation; raise :class:`_TagMissing` when the tag is not published
    and :class:`_CheckFailed` naming exactly why for anything else.

    Reads the annotation from the tag's manifest itself; when that is an
    OCI index without one (#319), from the first linux platform child's
    descriptor, and failing that from the child manifest fetched by digest
    (one extra request, same anonymous token)."""
    manifests_url = f"{registry}/v2/{owner}/{image}/manifests"
    manifest = await _get_registry_json(
        client,
        f"{manifests_url}/{tag}",
        what=f"the {tag!r} manifest",
        not_found=f"no {tag!r} tag is published for {owner}/{image} yet",
        headers={"Authorization": f"Bearer {token}", "Accept": _MANIFEST_ACCEPT},
        timeout_seconds=timeout_seconds,
        max_bytes=max_bytes,
        missing_is_absent=True,
    )
    version = _version_annotation(manifest)
    if version is None and _is_index(manifest):
        child = _first_platform_child(manifest)
        if child is not None:
            version = _version_annotation(child)
        digest = child.get("digest") if child is not None else None
        if version is None and isinstance(digest, str) and digest:
            child_manifest = await _get_registry_json(
                client,
                f"{manifests_url}/{digest}",
                what=f"the {tag!r} platform manifest",
                not_found=f"the {tag!r} index points at a platform manifest "
                f"the registry does not have ({digest})",
                headers={"Authorization": f"Bearer {token}", "Accept": _IMAGE_MANIFEST_ACCEPT},
                timeout_seconds=timeout_seconds,
                max_bytes=max_bytes,
            )
            version = _version_annotation(child_manifest)
    if version is None:
        raise _CheckFailed(f"the {tag!r} manifest carries no published version annotation")
    return version


class _CheckFailed(RuntimeError):
    """Internal control-flow only — always caught inside :func:`check_for_update`."""


class _TagMissing(_CheckFailed):
    """The registry answered 404 for a channel tag: not published (yet)."""


#: Which tags each update channel reads, in tie-break order.
_CHANNEL_TAGS: dict[ChannelTag, tuple[ChannelTag, ...]] = {
    "stable": ("stable",),
    "beta": ("stable", "beta"),
}

_NOTHING_PUBLISHED: dict[ChannelTag, str] = {
    "stable": "no release has been published yet",
    "beta": "no release or test version has been published yet",
}


async def check_for_update(
    *,
    channel: Channel,
    current_version: str,
    deployment: Deployment = "unknown",
    install_options: str = "",
    docker_desktop: bool = False,
    cloud_port_closed: bool = False,
    owner: str = DEFAULT_OWNER,
    image: str = DEFAULT_IMAGE,
    registry: str = DEFAULT_REGISTRY,
    client: httpx.AsyncClient | None = None,
    timeout_seconds: float = DEFAULT_TIMEOUT_SECONDS,
    max_bytes: int = DEFAULT_MAX_BYTES,
) -> UpdateCheckResult:
    """The whole of ``GET /api/update/check`` in one call.

    ``channel`` is the update channel to compare against (``stable`` or
    ``beta``), or ``edge`` for an edge image. Never raises — a network
    failure, timeout, oversized response, or a manifest with no version
    annotation all become ``state="cannot_check"`` with ``reason`` naming
    why, per this SPEC's "could not check is a state, never an error page"
    rule. A tag that is not published is not a failure: it is left out.

    ``guidance`` says how to install the offered version on this kind of
    install (see :func:`update_guidance`, which ``install_options``,
    ``docker_desktop`` and ``cloud_port_closed`` are passed to).
    """
    checked_at = time.time()

    def result(
        state: UpdateState,
        *,
        latest_version: str | None = None,
        latest_tag: ChannelTag | None = None,
        reason: str | None = None,
    ) -> UpdateCheckResult:
        return UpdateCheckResult(
            state=state,
            channel=channel,
            current_version=current_version,
            latest_version=latest_version,
            checked_at=checked_at,
            deployment=deployment,
            guidance=update_guidance(
                deployment,
                version=latest_version,
                tag=latest_tag or ("beta" if channel == "beta" else "stable"),
                install_options=install_options,
                docker_desktop=docker_desktop,
                cloud_port_closed=cloud_port_closed,
            ),
            reason=reason,
            latest_tag=latest_tag,
        )

    if channel == "edge":
        return result(
            "cannot_check",
            reason="the edge channel tracks every change and isn't version-checked",
        )

    owns_client = client is None
    http = client or routed_client()
    published: list[tuple[ChannelTag, str]] = []
    try:
        token = await _fetch_token(
            http,
            owner=owner,
            image=image,
            registry=registry,
            timeout_seconds=timeout_seconds,
            max_bytes=max_bytes,
        )
        for tag in _CHANNEL_TAGS[channel]:
            try:
                version = await _fetch_tag_version(
                    http,
                    token=token,
                    owner=owner,
                    image=image,
                    tag=tag,
                    registry=registry,
                    timeout_seconds=timeout_seconds,
                    max_bytes=max_bytes,
                )
            except _TagMissing:
                continue
            published.append((tag, version))
    except _CheckFailed as exc:
        return result("cannot_check", reason=str(exc))
    finally:
        if owns_client:
            await http.aclose()

    if channel == "stable":
        # "Releases only" never offers a pre-release, even if one was
        # promoted onto `:stable` by hand.
        published = [(tag, version) for tag, version in published if _is_final_release(version)]
    if not published:
        return result("up_to_date", reason=_NOTHING_PUBLISHED[channel])

    latest_tag, latest_version = _newest(published)
    return result(
        _compare_versions(current_version, latest_version),
        latest_version=latest_version,
        latest_tag=latest_tag,
    )


__all__ = [
    "DEFAULT_IMAGE",
    "DEFAULT_OWNER",
    "DEFAULT_REGISTRY",
    "IMAGE_REPO",
    "UPDATE_DOCS_URL",
    "Channel",
    "ChannelTag",
    "Deployment",
    "UpdateCheckResult",
    "UpdateGuidance",
    "UpdateState",
    "check_for_update",
    "docker_run_commands",
    "cloud_port_commands",
    "update_guidance",
]
