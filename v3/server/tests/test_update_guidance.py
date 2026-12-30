"""What the "Update available" banner and Settings › Updates tell a user
whose palaia has no update button (issue #822): plain words and exactly the
command that installs the offered version on this kind of install — never
"pull the image and recreate the container".

The kind of install comes from ``PALAIA_INSTALL`` (installer, Raspberry Pi
image, the documented ``docker run`` commands) or ``PALAIA_DEPLOYMENT``
(compose, app stores); see :mod:`palaia_hub.config`.
"""

from __future__ import annotations

import json
import re
import shutil
import subprocess
from pathlib import Path

import pytest
from compose_fakes import run_powershell

from palaia_hub.config import load_config
from palaia_hub.update import (
    UPDATE_DOCS_URL,
    Deployment,
    docker_run_commands,
    update_guidance,
)

V3_ROOT = Path(__file__).resolve().parents[2]
REPO_ROOT = V3_ROOT.parent
INSTALL_LINE = "curl -fsSL https://get.palaia.ai | sh"

#: Words that told the user nothing they could act on (the rc13 banner:
#: "Pull the new image for your channel and recreate the container — how you
#: started it is how you restart it."). None may appear in a message; the
#: commands next to it carry the Docker words where they are needed.
JARGON = (
    re.compile(r"recreat", re.IGNORECASE),
    re.compile(r"\bpull\b", re.IGNORECASE),
    re.compile(r"\bimage\b", re.IGNORECASE),
    re.compile(r"\bcontainer\b", re.IGNORECASE),
    re.compile(r"\bchannel\b", re.IGNORECASE),
    re.compile(r"\bghcr\b", re.IGNORECASE),
    re.compile(r"\bregistry\b", re.IGNORECASE),
    re.compile(r"how you started it", re.IGNORECASE),
)

ALL_KINDS: tuple[Deployment, ...] = (
    "installer",
    "pi",
    "docker",
    "compose",
    "umbrel",
    "casaos",
    "runtipi",
    "truenas",
    "unknown",
)


# -- installer -----------------------------------------------------------------


def test_installer_without_updater_gets_the_one_install_line() -> None:
    guidance = update_guidance("installer", version="3.0.0", tag="stable")
    assert guidance.kind == "command"
    assert guidance.commands == (INSTALL_LINE,)
    assert "once on your palaia server" in guidance.message
    assert "3.0.0" in guidance.message
    assert "update button" in guidance.message
    for kept in ("data", "name", "ports", "cloud access"):
        assert kept in guidance.message


def test_installer_offering_a_test_version_asks_the_installer_for_it() -> None:
    """Without PALAIA_CHANNEL the line installs the newest release, which
    would be no update — or a step back — when the offer is a test version."""
    guidance = update_guidance("installer", version="3.1.0-rc1", tag="beta")
    assert guidance.commands == ("curl -fsSL https://get.palaia.ai | PALAIA_CHANNEL=beta sh",)


def test_installer_repeats_the_options_the_install_was_made_with() -> None:
    guidance = update_guidance(
        "installer",
        version="3.0.0",
        tag="stable",
        install_options="PALAIA_CONTAINER_NAME=hub PALAIA_NO_TAILSCALE=1 "
        "PALAIA_TS_LOGIN_SERVER=https://headscale.example ",
    )
    assert guidance.commands == (
        "curl -fsSL https://get.palaia.ai | PALAIA_CONTAINER_NAME=hub PALAIA_NO_TAILSCALE=1 "
        "PALAIA_TS_LOGIN_SERVER=https://headscale.example sh",
    )


@pytest.mark.parametrize(
    "options",
    [
        "PALAIA_CONTAINER_NAME=palaia",
        "PALAIA_TSKEY=tskey-auth-secret",
        "PALAIA_SETUP_CODE=ABCD-EFGH-IJKL",
        "PALAIA_VOLUME=/srv/palaia",
        "not-an-option",
        "PALAIA_NO_TAILSCALE=",
    ],
)
def test_installer_drops_defaults_and_anything_it_does_not_know(options: str) -> None:
    guidance = update_guidance("installer", version="3.0.0", tag="stable", install_options=options)
    assert guidance.commands == (INSTALL_LINE,)


def test_installer_quotes_an_option_value_the_shell_would_read_differently() -> None:
    guidance = update_guidance(
        "installer", version="3.0.0", tag="stable", install_options="PALAIA_TS_HOSTNAME=a;b"
    )
    assert guidance.commands == ("curl -fsSL https://get.palaia.ai | PALAIA_TS_HOSTNAME='a;b' sh",)


# -- Raspberry Pi --------------------------------------------------------------


def test_pi_without_updater_gets_the_updaters_own_steps_as_one_command() -> None:
    """What palaia-updater does on a Pi (update_pi): pull the version, pin it
    in /etc/palaia/palaia.env, restart the hub and the add-on helper; then
    the setup that turns the update button on, which is what is missing."""
    guidance = update_guidance("pi", version="3.0.0-rc17", tag="beta")
    image = "ghcr.io/byte5ai/palaia:3.0.0-rc17"
    assert guidance.kind == "command"
    assert guidance.commands == (
        f"sudo docker pull {image}"
        f" && echo PALAIA_IMAGE={image} | sudo tee /etc/palaia/palaia.env >/dev/null"
        " && sudo systemctl restart palaia palaia-addons"
        " && sudo systemctl start --no-block palaia-updater-setup",
    )
    assert "Raspberry Pi" in guidance.message
    assert "3.0.0-rc17" in guidance.message
    assert "update button" in guidance.message
    assert "data stays" in guidance.message


def test_the_pi_command_works_with_what_the_pi_image_has() -> None:
    """The file, services and setup the command names are the Pi image's
    own: the units read the file, the updater writes it the same way and
    restarts the same services, build.sh installs the setup unit."""
    deploy = V3_ROOT / "deploy"
    systemd = deploy / "pi-image" / "systemd"
    for name in ("palaia.service", "palaia-addons.service"):
        text = (systemd / name).read_text(encoding="utf-8")
        assert "EnvironmentFile=-/etc/palaia/palaia.env" in text
        assert "${PALAIA_IMAGE}" in text
    conf = json.loads((deploy / "pi-image" / "updater.conf").read_text(encoding="utf-8"))
    assert conf["env_file"] == "/etc/palaia/palaia.env"
    assert conf["services"] == ["palaia.service", "palaia-addons.service"]
    updater = (deploy / "palaia-updater.py").read_text(encoding="utf-8")
    assert 'f"PALAIA_IMAGE={target}\\n"' in updater
    setup_unit = (systemd / "palaia-updater-setup.service").read_text(encoding="utf-8")
    assert "palaia-updater setup" in setup_unit
    assert "Type=oneshot" in setup_unit
    build = (deploy / "pi-image" / "build.sh").read_text(encoding="utf-8")
    assert "systemd/palaia-updater-setup.service" in build


# -- docker run ----------------------------------------------------------------


def _quick_start_fences() -> list[str]:
    readme = (V3_ROOT / "deploy" / "README.md").read_text(encoding="utf-8")
    section = readme[readme.index("## Quick start") :]
    section = section[: section.index("\n## ", 1)]
    return [
        fence.rstrip("\n")
        for fence in re.findall(r"```bash\n(.*?)```", section, re.DOTALL)
        if fence.startswith("docker run")
    ]


@pytest.mark.parametrize("desktop", [False, True])
def test_the_hubs_docker_commands_are_the_documented_ones(desktop: bool) -> None:
    """The commands the dashboard hands out are v3/deploy/README.md's Quick
    start pair, character for character, with only the version tag
    swapped (#822)."""
    linux, docker_desktop = _quick_start_fences()
    documented = docker_desktop if desktop else linux
    tag = re.findall(r"ghcr\.io/byte5ai/palaia:(\w+)", documented)[0]
    assert "\n".join(docker_run_commands(tag=tag, desktop=desktop)) == documented


def test_the_documented_docker_commands_say_how_palaia_was_installed() -> None:
    for fence in _quick_start_fences():
        hub, supervisor = fence.split("docker run -d --name palaia-addons")
        assert "-e PALAIA_INSTALL=docker" in hub
        assert "PALAIA_INSTALL" not in supervisor


def _run(command: str, where: Path, *, failing: str = "") -> list[str]:
    """Run ``command`` in ``sh`` with a ``docker`` that only records its
    arguments, and fails for the subcommand ``failing``."""
    bin_dir = where / "bin"
    bin_dir.mkdir(exist_ok=True)
    calls = where / "calls"
    docker = bin_dir / "docker"
    # `docker compose config --images` prints each image line of the file
    # with a variable's default filled in, as compose does without it set.
    docker.write_text(
        f'#!/bin/sh\necho "$*" >> {calls}\n[ "$1" = "{failing}" ] && exit 1\n'
        'if [ "$1 $2 $3" = "compose config --images" ]; then\n'
        '  sed -n -E \'s/^[[:space:]]*image:[[:space:]]*"?([^" ]+)"?[[:space:]]*$/\\1/p\' '
        "docker-compose.yml | sed -E 's/[$][{][A-Za-z_]+:-([^}]*)[}]/\\1/g'\n"
        "fi\nexit 0\n",
        encoding="utf-8",
    )
    docker.chmod(0o755)
    subprocess.run(
        ["sh", "-c", command], cwd=where, env={"PATH": f"{bin_dir}:/usr/bin:/bin"}, check=False
    )
    return calls.read_text(encoding="utf-8").splitlines() if calls.exists() else []


def test_docker_gets_pull_remove_and_the_documented_commands_with_the_offered_tag(
    tmp_path: Path,
) -> None:
    guidance = update_guidance("docker", version="3.0.0", tag="stable")
    assert guidance.kind == "command"
    (command,) = guidance.commands
    hub, addons = docker_run_commands(tag="stable", desktop=False)
    assert command == (
        "docker pull ghcr.io/byte5ai/palaia:stable && \\\n"
        "  docker rm -f palaia palaia-addons && \\\n"
        f"  {hub} && \\\n"
        f"  {addons}"
    )
    assert "volume" in guidance.message
    assert "3.0.0" in guidance.message
    calls = _run(command, tmp_path)
    assert [call.split()[0] for call in calls] == ["pull", "rm", "run", "run"]
    assert calls[1] == "rm -f palaia palaia-addons"


def test_a_failed_download_leaves_the_running_palaia_alone(tmp_path: Path) -> None:
    """Issue #881: the old containers used to be removed whatever the
    download did, and the start commands after it failed too."""
    (command,) = update_guidance("docker", version="3.0.0", tag="stable").commands
    assert _run(command, tmp_path, failing="pull") == ["pull ghcr.io/byte5ai/palaia:stable"]


def test_docker_desktop_downloads_in_a_step_of_its_own() -> None:
    """Windows PowerShell has no ``&&``: the download is the first step, the
    rest the second, each line one command (no backslash continuation)."""
    guidance = update_guidance("docker", version="3.1.0-rc1", tag="beta", docker_desktop=True)
    pull, rest = guidance.commands
    assert pull == "docker pull ghcr.io/byte5ai/palaia:beta"
    assert rest.split("\n") == [
        "docker rm -f palaia palaia-addons",
        *docker_run_commands(tag="beta", desktop=True),
    ]
    for line in rest.split("\n"):
        assert not line.endswith("\\") and "&&" not in line
    assert "only once that worked" in guidance.message


def test_a_port_the_update_newly_opens_is_checked_before_the_old_palaia_goes() -> None:
    """Issue #1431: another program on port 8422 left no palaia running. One
    that has the port already holds it itself, so there is no check then."""
    pull, check, rest = update_guidance(
        "docker", version="3.1.0", tag="stable", docker_desktop=True, cloud_port_closed=True
    ).commands
    assert pull.startswith("docker pull ")
    assert check == (
        "docker run --rm -p 127.0.0.1:8422:8422 --entrypoint true ghcr.io/byte5ai/palaia:stable"
    )
    assert rest.startswith("docker rm -f palaia palaia-addons\n")


@pytest.mark.parametrize("desktop", [False, True])
def test_the_docker_commands_say_to_change_an_adapted_volume_too(desktop: bool) -> None:
    """Issue #1431: with the default volume an adapted install starts empty."""
    message = update_guidance("docker", tag="stable", docker_desktop=desktop).message
    assert "changed a name, port or volume" in message


# -- compose, stores, unknown ---------------------------------------------------


def test_compose_gets_one_line_in_the_folder_of_the_compose_file() -> None:
    guidance = update_guidance("compose", version="3.0.0", tag="stable")
    assert guidance.kind == "command"
    (command,) = guidance.commands
    assert command.endswith(" && docker compose pull && docker compose up -d")
    assert "docker compose config --images" in command
    assert "compose file" in guidance.message
    assert "'stable'" in guidance.message
    assert ":beta" not in guidance.message


@pytest.mark.parametrize(
    "pinned", ["ghcr.io/byte5ai/palaia:stable", '"ghcr.io/byte5ai/palaia:3.0.0-rc15"']
)
def test_compose_points_both_services_at_the_offered_tag_first(tmp_path: Path, pinned: str) -> None:
    """Issue #881: `docker compose pull` alone gets what the file names — a
    file on another tag, or on a version, stayed where it was."""
    shipped = (V3_ROOT / "deploy" / "docker-compose.yml").read_text(encoding="utf-8")
    assert shipped.count("image: ghcr.io/byte5ai/palaia:stable") == 2
    original = shipped.replace("ghcr.io/byte5ai/palaia:stable", pinned)
    compose = tmp_path / "docker-compose.yml"
    compose.write_text(original, encoding="utf-8")

    (command,) = update_guidance("compose", version="3.1.0-rc1", tag="beta").commands
    calls = _run(command, tmp_path)

    assert calls == ["compose config --images", "compose pull", "compose up -d"]
    assert compose.read_text(encoding="utf-8") == original.replace(
        pinned.strip('"'), "ghcr.io/byte5ai/palaia:beta"
    )
    assert (tmp_path / "docker-compose.yml.bak").read_text(encoding="utf-8") == original


def test_compose_without_the_file_changes_and_starts_nothing(tmp_path: Path) -> None:
    (command,) = update_guidance("compose", version="3.0.0", tag="stable").commands
    assert shutil.which("sed") is not None
    assert _run(command, tmp_path) == []


@pytest.mark.parametrize(
    ("store", "name"),
    [("umbrel", "Umbrel"), ("casaos", "CasaOS"), ("runtipi", "Runtipi"), ("truenas", "TrueNAS")],
)
def test_a_store_install_is_updated_in_its_store(store: Deployment, name: str) -> None:
    guidance = update_guidance(store, version="3.0.0", tag="stable")
    assert guidance.kind == "store"
    assert guidance.commands == ()
    assert name in guidance.message


def test_an_unknown_install_links_the_update_guide() -> None:
    guidance = update_guidance("unknown", version="3.0.0", tag="stable")
    assert guidance.kind == "link"
    assert guidance.commands == ()
    assert guidance.docs_url == UPDATE_DOCS_URL


def test_the_update_guide_link_leads_to_the_update_section() -> None:
    """The docs site serves install.md at <site><base>/install/, and the
    section's heading gives the anchor."""
    docs = V3_ROOT / "site" / "docs"
    astro = (docs / "astro.config.mjs").read_text(encoding="utf-8")
    site = re.search(r'site: "([^"]+)"', astro)
    base = re.search(r'const BASE = "([^"]+)"', astro)
    assert site and base
    page, _, anchor = UPDATE_DOCS_URL.partition("#")
    assert page == f"{site.group(1)}{base.group(1)}/install/"
    install = (docs / "src" / "content" / "docs" / "install.md").read_text(encoding="utf-8")
    headings = re.findall(r"^#{2,3} (.+)$", install, re.MULTILINE)
    slugs = {re.sub(r"[^a-z0-9 -]", "", h.lower()).strip().replace(" ", "-") for h in headings}
    assert anchor in slugs


# -- every kind ------------------------------------------------------------------


@pytest.mark.parametrize("kind", ALL_KINDS)
@pytest.mark.parametrize("tag", ["stable", "beta"])
def test_no_message_uses_jargon_and_every_one_has_an_action(kind: Deployment, tag: str) -> None:
    guidance = update_guidance(kind, version="3.1.0", tag=tag)  # type: ignore[arg-type]
    desktop = update_guidance(kind, version="3.1.0", tag=tag, docker_desktop=True)  # type: ignore[arg-type]
    for pattern in JARGON:
        assert not pattern.search(guidance.message), (kind, pattern.pattern, guidance.message)
        assert not pattern.search(desktop.message), (kind, pattern.pattern, desktop.message)
    assert guidance.docs_url == UPDATE_DOCS_URL
    # A command where one works, the store's own button, or the guide.
    assert (guidance.kind == "command") == bool(guidance.commands)
    assert guidance.kind in ("command", "store", "link")


def test_without_a_known_version_the_message_still_reads() -> None:
    guidance = update_guidance("installer")
    assert "the new version" in guidance.message
    assert guidance.commands == (INSTALL_LINE,)


# -- where the kind comes from -----------------------------------------------------


@pytest.mark.parametrize("kind", ["installer", "pi", "docker"])
def test_palaia_install_sets_the_kind(
    kind: str, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.delenv("PALAIA_DEPLOYMENT", raising=False)
    monkeypatch.setenv("PALAIA_INSTALL", kind)
    assert load_config(home=tmp_path).deployment == kind


def test_an_unknown_palaia_install_value_never_stops_palaia(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """A newer install method that this palaia does not know yet must not
    keep it from starting — the reason PALAIA_INSTALL exists at all: palaia
    3.0.0-rc15 and older refuse a PALAIA_DEPLOYMENT value they don't know."""
    monkeypatch.delenv("PALAIA_DEPLOYMENT", raising=False)
    monkeypatch.setenv("PALAIA_INSTALL", "something-new")
    assert load_config(home=tmp_path).deployment == "unknown"


def test_palaia_deployment_wins_over_palaia_install(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setenv("PALAIA_DEPLOYMENT", "umbrel")
    monkeypatch.setenv("PALAIA_INSTALL", "docker")
    assert load_config(home=tmp_path).deployment == "umbrel"


# -- every install path says what it is ----------------------------------------------


def test_the_pi_unit_says_it_is_the_pi_image() -> None:
    unit = (V3_ROOT / "deploy" / "pi-image" / "systemd" / "palaia.service").read_text(
        encoding="utf-8"
    )
    assert "    -e PALAIA_INSTALL=pi \\\n" in unit
    inspect = (V3_ROOT / "deploy" / "pi-image" / "inspect.sh").read_text(encoding="utf-8")
    assert "-e PALAIA_INSTALL=pi" in inspect


def test_new_install_paths_never_set_a_deployment_older_palaia_refuses() -> None:
    """palaia 3.0.0-rc15 and older stop at start on a PALAIA_DEPLOYMENT value
    other than compose, a store or unknown. get.palaia.ai serves the
    installer from main, which also installs those versions, and the docs'
    commands pull the newest release: they say PALAIA_INSTALL instead."""
    old_values = {"compose", "umbrel", "casaos", "runtipi", "truenas", "unknown"}
    paths = [
        REPO_ROOT / "README.md",
        V3_ROOT / "deploy" / "README.md",
        V3_ROOT / "deploy" / "get-palaia.sh",
        V3_ROOT / "deploy" / "install.sh",
        V3_ROOT / "deploy" / "pi-image" / "systemd" / "palaia.service",
        V3_ROOT / "site" / "docs" / "src" / "content" / "docs" / "install.md",
        V3_ROOT / "site" / "docs" / "src" / "content" / "docs" / "backup-restore.md",
        V3_ROOT / "docs" / "backup-restore.md",
    ]
    for path in paths:
        for value in re.findall(r"PALAIA_DEPLOYMENT=(\w+)", path.read_text(encoding="utf-8")):
            assert value in old_values, (path, value)


@pytest.mark.parametrize(
    "path",
    [
        "README.md",
        "v3/site/docs/src/content/docs/backup-restore.md",
        "v3/docs/backup-restore.md",
    ],
)
def test_every_documented_hub_command_says_it_was_started_with_docker(path: str) -> None:
    text = (REPO_ROOT / path).read_text(encoding="utf-8")
    hubs = re.findall(
        r"docker run -d --name palaia (?:\\\n|-p).*?ghcr\.io/byte5ai/palaia:\w+", text, re.DOTALL
    )
    assert hubs, path
    for hub in hubs:
        assert "-e PALAIA_INSTALL=docker" in hub, (path, hub)


@pytest.mark.parametrize(
    "pinned",
    [
        "ghcr.io/byte5ai/palaia:${PALAIA_TAG:-stable}",
        "ghcr.io/byte5ai/palaia:stable@sha256:" + "a" * 64,
        "ghcr.io/byte5ai/palaia",
    ],
    ids=["variable", "digest", "untagged"],
)
def test_compose_stops_before_the_download_when_compose_keeps_the_old_image(
    tmp_path: Path, pinned: str
) -> None:
    """#1049: sed succeeds, yet compose resolves the version before; the
    line used to download and restart that one and report success. #1091:
    an untagged image is ``latest`` and was not counted as palaia."""
    shipped = (V3_ROOT / "deploy" / "docker-compose.yml").read_text(encoding="utf-8")
    compose = tmp_path / "docker-compose.yml"
    compose.write_text(shipped.replace("ghcr.io/byte5ai/palaia:stable", pinned, 1), "utf-8")

    (command,) = update_guidance("compose", version="3.1.0-rc1", tag="beta").commands
    calls = _run(command, tmp_path)

    assert calls == ["compose config --images"]


# -- compose on Windows -------------------------------------------------------


def _windows_compose_file(where: Path, tag: str, pinned: str | None = None) -> None:
    """The shipped compose file after a Windows user set ``tag`` by hand,
    with one palaia image then replaced by ``pinned``."""
    shipped = (V3_ROOT / "deploy" / "docker-compose.yml").read_text(encoding="utf-8")
    edited = shipped.replace("ghcr.io/byte5ai/palaia:stable", f"ghcr.io/byte5ai/palaia:{tag}")
    if pinned is not None:
        edited = edited.replace(f"ghcr.io/byte5ai/palaia:{tag}", pinned, 1)
    (where / "docker-compose.yml").write_text(edited, encoding="utf-8")


def test_compose_on_windows_gets_a_powershell_command_that_updates(tmp_path: Path) -> None:
    """The compose line needs sed and awk; Windows has neither. rc17's rest
    of the line (``docker compose pull && docker compose up -d``) ran in
    PowerShell 7; the check added for #1049 made it fail there. Windows
    gets a command of its own that checks the same in PowerShell."""
    guidance = update_guidance("compose", version="3.1.0-rc1", tag="beta")
    (command,) = guidance.windows_commands
    assert "&&" not in command  # Windows PowerShell 5.1 has no &&
    assert "PowerShell" in guidance.message
    _windows_compose_file(tmp_path, "beta")

    calls, output, code = run_powershell(command, tmp_path)

    assert calls == ["compose config --images", "compose pull", "compose up -d"], output
    assert code == 0, output


@pytest.mark.parametrize(
    "pinned",
    [
        "ghcr.io/byte5ai/palaia:${PALAIA_TAG:-stable}",
        "ghcr.io/byte5ai/palaia:beta@sha256:" + "a" * 64,
        "ghcr.io/byte5ai/palaia:stable",
        "ghcr.io/byte5ai/palaia",
        "ghcr.io/byte5ai/palaia:BETA",
    ],
    ids=["variable", "digest", "one-line-left", "untagged", "other-case"],
)
def test_the_windows_command_stops_before_the_download_when_compose_keeps_another_version(
    tmp_path: Path, pinned: str
) -> None:
    """#1091: an untagged image is ``latest``, and ``BETA`` is not the tag
    ``beta`` (PowerShell's ``-like``/``-ne`` ignore case); a refusal fails
    the command instead of printing and ending as if it had worked."""
    (command,) = update_guidance("compose", version="3.1.0-rc1", tag="beta").windows_commands
    _windows_compose_file(tmp_path, "beta", pinned)

    calls, output, code = run_powershell(command, tmp_path)

    assert calls == ["compose config --images"], output
    assert "Nothing was downloaded" in output
    assert code != 0, output


def test_the_windows_command_downloads_nothing_when_compose_cannot_read_the_file(
    tmp_path: Path,
) -> None:
    """#1091: the images were compared even when ``docker compose config``
    failed, so a failed config that printed the right images still led to
    the download."""
    (command,) = update_guidance("compose", version="3.1.0-rc1", tag="beta").windows_commands
    _windows_compose_file(tmp_path, "beta")

    calls, output, code = run_powershell(command, tmp_path, failing_config=True)

    assert calls == ["compose config --images"], output
    assert "Nothing was downloaded" in output
    assert code != 0, output


def test_the_windows_command_restarts_nothing_when_the_download_fails(tmp_path: Path) -> None:
    (command,) = update_guidance("compose", version="3.1.0-rc1", tag="beta").windows_commands
    _windows_compose_file(tmp_path, "beta")

    calls, output, _ = run_powershell(command, tmp_path, failing_pull=True)

    assert calls == ["compose config --images", "compose pull"], output


def test_only_compose_has_a_command_for_windows() -> None:
    for kind in ALL_KINDS:
        guidance = update_guidance(kind, version="3.1.0", tag="stable")
        assert bool(guidance.windows_commands) == (kind == "compose"), kind
