"""SPEC-603: static, no-privilege checks on the Pi appliance image pipeline
(``v3/deploy/pi-image/``).

This file cannot itself loop-mount, chroot into, or boot anything — that
needs root, real loop devices, and (for the boot half) real hardware, none
of which this test environment has. What it *can* and does check, matching
this repo's own established pattern for deploy artifacts CI can't fully
exercise (``test_cloud_init.py``'s docstring makes the same point for
SPEC-601):

1. The pieces the real pipeline is built from are internally consistent —
   ``base-image.env``'s pinned URL and checksum look like a real, matched
   pair; ``systemd/palaia.service`` never forks ``install.sh``'s own
   SPEC-502 hardening flag list (the same drift-test pattern
   ``test_cloud_init.py`` already applies); the shell scripts at least
   parse (``bash -n``).
2. The things ``.github/workflows/v3-pi-image.yml`` and ``inspect.sh``
   assert at runtime (Docker enabled, palaia unit enabled, mDNS on, SSH
   off) are assertions this file can *also* make about the static unit
   file, one layer removed from a real rootfs — so a change that would
   obviously break one of those four assertions is caught here too,
   without waiting for the next real image build.

The actual "does it build, is it reproducible, does it pass inspection"
proof is the real ``workflow_dispatch``/release-tag run of
``v3-pi-image.yml`` — see that run's link in this SPEC's PR description,
not this file.
"""

from __future__ import annotations

import re
import shutil
import subprocess
from pathlib import Path

import pytest

# v3/server/tests/deploy -> v3/server/tests -> v3/server -> v3 -> v3/deploy
DEPLOY_ROOT = Path(__file__).resolve().parents[3] / "deploy"
PI_IMAGE_ROOT = DEPLOY_ROOT / "pi-image"

#: Same extractor pattern test_cloud_init.py uses — pulled from install.sh's
#: own text so this test cannot drift from the real flag list on either
#: side.
_HARDENING_BLOCK_RE = re.compile(r"--restart unless-stopped.*?--tmpfs /run", re.DOTALL)


def _extract_hardening_flags(install_sh_text: str) -> list[str]:
    match = _HARDENING_BLOCK_RE.search(install_sh_text)
    assert match, (
        "install.sh's docker run block no longer has the expected shape "
        "(looked for '--restart unless-stopped' ... '--tmpfs /run') — "
        "update this extractor to match, never hand-copy the flag list instead"
    )
    lines = [line.strip().rstrip("\\").strip() for line in match.group(0).splitlines()]
    # install.sh's own block starts with a flag this appliance's systemd
    # unit deliberately does not repeat (`--restart unless-stopped`
    # duplicates systemd's own `Restart=`/`RestartSec=`, which
    # palaia.service already sets) — every *other* line is the SPEC-502
    # hardening set proper, which must match verbatim.
    return [line for line in lines if line and line != "--restart unless-stopped"]


def test_pi_image_directory_layout() -> None:
    for name in (
        "README.md",
        "BOOT-TEST.md",
        "base-image.env",
        "build.sh",
        "inspect.sh",
        "pin-base-image.sh",
        "release-channel.sh",
        "systemd/palaia.service",
        "systemd/palaia-http-redirect.service",
        "http-redirect.sh",
    ):
        path = PI_IMAGE_ROOT / name
        assert path.is_file(), f"missing {path} — SPEC-603 deliverable"


def test_scripts_are_executable_and_parse() -> None:
    for name in (
        "build.sh",
        "inspect.sh",
        "pin-base-image.sh",
        "http-redirect.sh",
        "release-channel.sh",
    ):
        path = PI_IMAGE_ROOT / name
        assert path.stat().st_mode & 0o111, f"{path} is not executable"
        result = subprocess.run(
            ["bash", "-n", str(path)], capture_output=True, text=True, timeout=30
        )
        assert result.returncode == 0, f"{path} failed to parse:\n{result.stderr}"


@pytest.mark.skipif(shutil.which("shellcheck") is None, reason="shellcheck not on PATH")
@pytest.mark.parametrize(
    "name",
    ["build.sh", "inspect.sh", "pin-base-image.sh", "http-redirect.sh", "release-channel.sh"],
)
def test_scripts_pass_shellcheck(name: str) -> None:
    result = subprocess.run(
        ["shellcheck", "--severity=warning", str(PI_IMAGE_ROOT / name)],
        capture_output=True,
        text=True,
        timeout=30,
    )
    assert result.returncode == 0, result.stdout + result.stderr


def test_base_image_env_is_a_matched_pinned_pair() -> None:
    text = (PI_IMAGE_ROOT / "base-image.env").read_text(encoding="utf-8")

    url_match = re.search(r'BASE_IMAGE_URL="([^"]+)"', text)
    sha_match = re.search(r'BASE_IMAGE_SHA256="([0-9a-f]{64})"', text)
    assert url_match, "base-image.env has no BASE_IMAGE_URL"
    assert sha_match, "base-image.env has no 64-hex-char BASE_IMAGE_SHA256"

    url = url_match.group(1)
    assert url.startswith("https://downloads.raspberrypi.org/raspios_lite_arm64/"), (
        f"BASE_IMAGE_URL does not look like a Raspberry Pi OS Lite (arm64) release: {url!r}"
    )
    assert url.endswith(".img.xz"), f"BASE_IMAGE_URL should point at a .img.xz: {url!r}"
    assert "lite" in url.lower(), f"BASE_IMAGE_URL should be the Lite build, not desktop: {url!r}"
    assert "arm64" in url.lower(), f"BASE_IMAGE_URL should be arm64, not armhf: {url!r}"


def test_palaia_service_hardening_flags_match_install_sh_verbatim() -> None:
    """Drift test: the Pi appliance's systemd unit must reuse install.sh's
    own SPEC-502 hardening flags verbatim, never a second, forked copy —
    same pattern test_cloud_init.py already applies to cloud-init.yaml."""
    install_sh = (DEPLOY_ROOT / "install.sh").read_text(encoding="utf-8")
    unit = (PI_IMAGE_ROOT / "systemd" / "palaia.service").read_text(encoding="utf-8")

    flags = _extract_hardening_flags(install_sh)
    assert flags, "no hardening flags extracted from install.sh"
    for flag in flags:
        assert flag in unit, (
            f"palaia.service's docker run command is missing install.sh's own "
            f"{flag!r} flag — the two must never fork this list"
        )


_IMAGE_REF_RE = re.compile(r"ghcr\.io/byte5ai/palaia:(\S+)")
_INSTALLER_CHANNEL_RE = re.compile(r'^DEFAULT_CHANNEL="([a-z]+)"$', re.M)


def _release_channel() -> str:
    """The channel to install from: `beta` while only pre-releases of 3.0.0
    existed, `stable` ever since, also in a candidate of a later version."""
    version = (DEPLOY_ROOT.parent / "VERSION").read_text(encoding="utf-8").strip()
    return "beta" if version.startswith("3.0.0-") else "stable"


def _run_release_channel(script: Path, *args: str) -> subprocess.CompletedProcess[str]:
    return subprocess.run(["bash", str(script), *args], capture_output=True, text=True, timeout=30)


def test_palaia_service_leaves_its_image_channel_to_the_build() -> None:
    """Issue #668: a fixed `:stable` pulled a tag that does not exist during
    release candidates. The unit names no channel of its own; build.sh fills
    in the release's."""
    unit = (PI_IMAGE_ROOT / "systemd" / "palaia.service").read_text(encoding="utf-8")
    assert _IMAGE_REF_RE.findall(unit) == ["@PALAIA_CHANNEL@"]


def test_the_rendered_unit_runs_the_channel_of_its_release(tmp_path: Path) -> None:
    """What build.sh installs into the image: the unit with install.sh's
    DEFAULT_CHANNEL, which must be the channel that exists for v3/VERSION.
    (get-palaia.sh picks its image at install time, issue #783; a unit baked
    into an image cannot.)"""
    installer = (DEPLOY_ROOT / "install.sh").read_text(encoding="utf-8")
    assert _INSTALLER_CHANNEL_RE.findall(installer) == [_release_channel()]

    out = tmp_path / "palaia.service"
    result = _run_release_channel(
        PI_IMAGE_ROOT / "release-channel.sh",
        "--render",
        str(PI_IMAGE_ROOT / "systemd" / "palaia.service"),
        str(out),
    )
    assert result.returncode == 0, result.stderr
    rendered = out.read_text(encoding="utf-8")
    assert _IMAGE_REF_RE.findall(rendered) == [_release_channel()]
    assert "@PALAIA_CHANNEL@" not in rendered

    printed = _run_release_channel(PI_IMAGE_ROOT / "release-channel.sh")
    assert printed.returncode == 0, printed.stderr
    assert printed.stdout == f"{_release_channel()}\n"


@pytest.mark.parametrize(
    "installer_lines",
    [
        "",
        'DEFAULT_CHANNEL="beta"\nDEFAULT_CHANNEL="stable"\n',
    ],
    ids=["no-channel", "two-channels"],
)
def test_release_channel_refuses_an_installer_without_exactly_one_channel(
    tmp_path: Path, installer_lines: str
) -> None:
    """The Pi must never guess a channel: without exactly one installer
    default, the build stops instead of shipping a unit that pulls nothing."""
    (tmp_path / "pi-image").mkdir()
    script = tmp_path / "pi-image" / "release-channel.sh"
    shutil.copy(PI_IMAGE_ROOT / "release-channel.sh", script)
    (tmp_path / "install.sh").write_text("#!/bin/sh\n" + installer_lines, encoding="utf-8")

    result = _run_release_channel(script)
    assert result.returncode != 0
    assert "exactly one DEFAULT_CHANNEL" in result.stderr


def test_build_sh_renders_the_unit_and_inspect_sh_checks_the_same_channel() -> None:
    build_sh = (PI_IMAGE_ROOT / "build.sh").read_text(encoding="utf-8")
    inspect_sh = (PI_IMAGE_ROOT / "inspect.sh").read_text(encoding="utf-8")
    assert (
        '"${SCRIPT_DIR}/release-channel.sh" --render "${SCRIPT_DIR}/systemd/palaia.service" '
        '"${rootfs}/etc/systemd/system/palaia.service"' in build_sh
    )
    assert 'install -m 644 "${SCRIPT_DIR}/systemd/palaia.service"' not in build_sh
    assert 'CHANNEL="$("${SCRIPT_DIR}/release-channel.sh")"' in inspect_sh
    assert "ghcr\\.io/byte5ai/palaia:${CHANNEL}" in inspect_sh
    assert "palaia:stable" not in inspect_sh


def test_palaia_service_is_installed_and_enabled_by_wanted_by() -> None:
    unit = (PI_IMAGE_ROOT / "systemd" / "palaia.service").read_text(encoding="utf-8")
    assert "[Install]" in unit and "WantedBy=multi-user.target" in unit, (
        "palaia.service has no [Install] WantedBy=multi-user.target — "
        "`systemctl --root=<rootfs> enable palaia.service` (build.sh) has nothing to act on"
    )


def test_palaia_service_uses_host_networking_for_mdns() -> None:
    """'mDNS on' (SPEC-603 acceptance) depends on the container reaching the
    host's real network — see mdns_announce.py's own docstring for why
    Docker's default bridge network can't do this."""
    unit = (PI_IMAGE_ROOT / "systemd" / "palaia.service").read_text(encoding="utf-8")
    assert "--network host" in unit
    assert "PALAIA_MDNS_ENABLED=0" not in unit


def test_build_sh_enables_docker_and_disables_ssh() -> None:
    build_sh = (PI_IMAGE_ROOT / "build.sh").read_text(encoding="utf-8")
    assert re.search(r"systemctl --root=.* enable .*docker\.service", build_sh), (
        "build.sh no longer enables docker.service — "
        "'Docker enabled' assertion would have nothing behind it"
    )
    assert re.search(r"systemctl --root=.* enable .*palaia\.service", build_sh), (
        "build.sh no longer enables palaia.service"
    )
    assert "disable ssh.service" in build_sh, (
        "build.sh should explicitly (and idempotently) disable ssh.service, "
        "not rely only on the base image's own default — see README.md"
    )
    assert "apt-get install" in build_sh and "docker.io" in build_sh


# ---------------------------------------------------------------------------
# Issue #443: Debian 13 ships the `docker` command (docker-cli) apart from the
# daemon (docker.io), which only recommends it; --no-install-recommends left
# it out, and palaia.service and palaia-addons.service failed at every start
# with 203/EXEC (seen booting the rc18 image under emulation). build.sh names
# docker-cli, and inspect.sh checks every program the image's palaia units
# start against the built rootfs.
# ---------------------------------------------------------------------------

_INSPECT_PROGRAMS_RE = re.compile(
    r"^# --- Every program palaia's units start is in the image -+\n(.*?)^# --- ",
    re.DOTALL | re.MULTILINE,
)


def test_build_sh_installs_the_docker_command() -> None:
    build_sh = (PI_IMAGE_ROOT / "build.sh").read_text(encoding="utf-8")
    assert re.search(r"apt-get install -y --no-install-recommends .*\bdocker-cli\b", build_sh), (
        "build.sh no longer installs docker-cli — palaia.service has no `docker` to run"
    )


def _units_programs() -> set[str]:
    programs: set[str] = set()
    for unit in SYSTEMD_DIR.glob("palaia*.service"):
        for line in unit.read_text(encoding="utf-8").splitlines():
            match = re.match(r"Exec[A-Za-z]*=[-@!+:]*(\S+)", line)
            if match:
                programs.add(match.group(1))
    return programs


def _run_programs_check(rootfs: Path) -> subprocess.CompletedProcess[str]:
    inspect_sh = (PI_IMAGE_ROOT / "inspect.sh").read_text(encoding="utf-8")
    match = _INSPECT_PROGRAMS_RE.search(inspect_sh)
    assert match, "inspect.sh no longer checks the programs palaia's units start"
    script = (
        'fail() { echo "FAIL $1"; exit 1; }\n'
        'pass() { echo "ok $1"; }\n'
        f"ROOTFS={str(rootfs)!r}\n" + match.group(1)
    )
    return subprocess.run(["bash", "-c", script], capture_output=True, text=True, timeout=30)


def _rootfs_with_units(tmp_path: Path, missing: str = "") -> Path:
    rootfs = tmp_path / "rootfs"
    units = rootfs / "etc/systemd/system"
    units.mkdir(parents=True)
    for unit in SYSTEMD_DIR.glob("palaia*.service"):
        shutil.copy(unit, units / unit.name)
    for program in _units_programs() - {missing}:
        path = rootfs / program.lstrip("/")
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text("#!/bin/sh\n", encoding="utf-8")
        path.chmod(0o755)
    return rootfs


def test_the_units_start_the_docker_command() -> None:
    assert "/usr/bin/docker" in _units_programs()


def test_inspect_sh_fails_an_image_without_the_docker_command(tmp_path: Path) -> None:
    result = _run_programs_check(_rootfs_with_units(tmp_path, missing="/usr/bin/docker"))
    assert result.returncode == 1, result.stdout + result.stderr
    assert "starts /usr/bin/docker, which is not in the image" in result.stdout


def test_inspect_sh_passes_an_image_with_every_program(tmp_path: Path) -> None:
    result = _run_programs_check(_rootfs_with_units(tmp_path))
    assert result.returncode == 0, result.stdout + result.stderr
    assert result.stdout.startswith("ok every program palaia's units start is in the image")


def test_inspect_sh_asserts_the_four_spec_603_properties() -> None:
    """The SPEC's own acceptance wording: 'loop-mount inspection asserts:
    Docker enabled, palaia unit enabled, mDNS on, SSH off'."""
    inspect_sh = (PI_IMAGE_ROOT / "inspect.sh").read_text(encoding="utf-8")
    for marker in (
        "docker.service",
        "palaia.service",
        "--network host",
        "ssh.service",
    ):
        assert marker in inspect_sh, f"inspect.sh no longer checks for {marker!r}"


def test_workflow_is_dispatch_and_tag_only_never_pr() -> None:
    workflow_path = (
        Path(__file__).resolve().parents[4] / ".github" / "workflows" / "v3-pi-image.yml"
    )
    assert workflow_path.is_file(), f"missing {workflow_path}"
    text = workflow_path.read_text(encoding="utf-8")

    assert "workflow_dispatch" in text
    assert re.search(r"tags:\s*\[.?v3\.\*.?\]", text), (
        "workflow should trigger on v3.* release tags, matching v3-release.yml's own tags"
    )
    assert "pull_request" not in text, (
        "SPEC-603: 'it must not run on every PR' — "
        "this workflow must never gain a pull_request trigger"
    )


def test_the_release_cut_dispatches_the_pi_image_build_on_the_new_tag() -> None:
    """Issue #341: a tag created with the Actions token does not fire this
    workflow's `push: tags:` trigger, so v3-cut-release.yml must dispatch it
    explicitly — otherwise a release ships with no appliance image."""
    workflows = Path(__file__).resolve().parents[4] / ".github" / "workflows"
    cut = (workflows / "v3-cut-release.yml").read_text(encoding="utf-8")
    assert "gh workflow run v3-pi-image.yml --ref" in cut, (
        "v3-cut-release.yml no longer dispatches the Pi appliance image build"
    )
    # Ordered after the release exists, so the image attaches to it.
    assert cut.index("gh release create") < cut.index("gh workflow run v3-pi-image.yml")
    assert "actions: write" in cut

    pi = (workflows / "v3-pi-image.yml").read_text(encoding="utf-8")
    assert "release creation is an owner step" not in pi, (
        "stale: the release is created by v3-cut-release.yml since #305"
    )
    releasing = (Path(__file__).resolve().parents[3] / "RELEASING.md").read_text(encoding="utf-8")
    assert "v3-pi-image.yml" in releasing


# ---------------------------------------------------------------------------
# Issue #620: http://palaia.local/ without a port. A oneshot unit on the box
# adds a kernel redirect of incoming port 80 to the container's own port
# (nftables, a table of its own) unless port 80 is already taken. No proxy,
# so nginx still sees each caller's address (SPEC-502's per-client limit).
# ---------------------------------------------------------------------------

SYSTEMD_DIR = PI_IMAGE_ROOT / "systemd"
REDIRECT_UNIT = SYSTEMD_DIR / "palaia-http-redirect.service"
REDIRECT_SCRIPT = PI_IMAGE_ROOT / "http-redirect.sh"
#: Where build.sh installs the script on the image.
INSTALLED_SCRIPT = "/usr/local/lib/palaia/http-redirect"


def _unit_lines(path: Path) -> list[str]:
    """The unit's directive lines, comments and blanks dropped."""
    lines = []
    for raw in path.read_text(encoding="utf-8").splitlines():
        line = raw.strip()
        if line and not line.startswith(("#", ";")):
            lines.append(line)
    return lines


def _values(path: Path, key: str) -> list[str]:
    prefix = f"{key}="
    return [line[len(prefix) :] for line in _unit_lines(path) if line.startswith(prefix)]


def _container_public_port() -> str:
    """The port nginx listens on inside the image (`PUBLIC_PORT`), read from
    the Dockerfile so the redirect cannot drift from it."""
    dockerfile = (DEPLOY_ROOT / "Dockerfile").read_text(encoding="utf-8")
    match = re.search(r"\bPUBLIC_PORT=(\d+)", dockerfile)
    assert match, "v3/deploy/Dockerfile no longer sets PUBLIC_PORT — update this test"
    return match.group(1)


def _fake_tools(tmp_path: Path, *, port_80_taken: bool, nft_fails: bool = False) -> Path:
    """`ss` and `nft` stand-ins on PATH: `ss` reports a listener on port 80
    or none, `nft` records its arguments and stdin and succeeds or fails."""
    bin_dir = tmp_path / "bin"
    bin_dir.mkdir(exist_ok=True)
    listener = "LISTEN 0 511 0.0.0.0:80 0.0.0.0:*" if port_80_taken else ""
    (bin_dir / "ss").write_text(
        f'#!/bin/sh\necho "$@" >> "{tmp_path}/ss.args"\n'
        + (f'echo "{listener}"\n' if listener else "")
        + "exit 0\n",
        encoding="utf-8",
    )
    (bin_dir / "nft").write_text(
        "#!/bin/sh\n"
        f'echo "$*" >> "{tmp_path}/nft.args"\n'
        f'if [ "$1" = "-f" ]; then cat >> "{tmp_path}/nft.stdin"; fi\n'
        + ("exit 1\n" if nft_fails else "exit 0\n"),
        encoding="utf-8",
    )
    for tool in ("ss", "nft"):
        (bin_dir / tool).chmod(0o755)
    return bin_dir


def _run_script(tmp_path: Path, action: str, bin_dir: Path) -> subprocess.CompletedProcess[str]:
    return subprocess.run(
        ["sh", str(REDIRECT_SCRIPT), action],
        capture_output=True,
        text=True,
        timeout=30,
        env={"PATH": f"{bin_dir}:/usr/bin:/bin"},
    )


def _read(path: Path) -> str:
    return path.read_text(encoding="utf-8") if path.exists() else ""


def test_with_port_80_free_the_redirect_leads_to_the_hubs_own_port(tmp_path: Path) -> None:
    result = _run_script(tmp_path, "start", _fake_tools(tmp_path, port_80_taken=False))
    assert result.returncode == 0, result.stderr
    ruleset = _read(tmp_path / "nft.stdin")
    port = _container_public_port()
    assert f"fib daddr type local tcp dport 80 redirect to :{port}" in ruleset, ruleset
    assert "type nat hook prerouting priority dstnat;" in ruleset
    # `inet`: one rule for IPv4 and IPv6 — an `ip` table would leave IPv6 out.
    assert re.findall(r"\btable (\w+) palaia_http", ruleset) == ["inet"] * 3
    assert result.stdout.strip().splitlines() == [
        f"palaia-http-redirect: port 80 now leads to the hub on :{port}"
    ]


def test_every_start_replaces_the_table_in_one_transaction(tmp_path: Path) -> None:
    """Idempotent: create-if-missing, delete, define — in one `nft -f`, so a
    second start neither fails nor adds a second rule."""
    bin_dir = _fake_tools(tmp_path, port_80_taken=False)
    for _ in range(2):
        assert _run_script(tmp_path, "start", bin_dir).returncode == 0
    ruleset = _read(tmp_path / "nft.stdin")
    once = ruleset[: len(ruleset) // 2]
    assert ruleset == once * 2, "both starts must apply the same full replacement"
    lines = [line.strip() for line in once.splitlines() if line.strip()]
    assert lines[:2] == ["table inet palaia_http", "delete table inet palaia_http"]
    assert _read(tmp_path / "nft.args").splitlines() == ["-f -", "-f -"]


def test_with_port_80_taken_nothing_is_redirected(tmp_path: Path) -> None:
    """An owner's own web server keeps port 80; a redirect left from an
    earlier boot is removed, never added."""
    result = _run_script(tmp_path, "start", _fake_tools(tmp_path, port_80_taken=True))
    assert result.returncode == 0, result.stderr
    assert not (tmp_path / "nft.stdin").exists(), "no ruleset may be loaded"
    assert _read(tmp_path / "nft.args").splitlines() == ["delete table inet palaia_http"]
    assert "-Hltn sport = :80" in _read(tmp_path / "ss.args")
    assert len(result.stdout.strip().splitlines()) == 1
    assert "already in use" in result.stdout


def test_a_failing_nft_fails_the_unit_with_one_plain_line(tmp_path: Path) -> None:
    bin_dir = _fake_tools(tmp_path, port_80_taken=False, nft_fails=True)
    result = _run_script(tmp_path, "start", bin_dir)
    assert result.returncode == 1
    assert result.stdout.strip().splitlines() == [
        f"palaia-http-redirect: could not set up port 80 (nft's error is above); "
        f"the hub answers on :{_container_public_port()}"
    ]


def test_stop_removes_the_whole_table_and_never_fails(tmp_path: Path) -> None:
    bin_dir = _fake_tools(tmp_path, port_80_taken=False, nft_fails=True)
    result = _run_script(tmp_path, "stop", bin_dir)
    assert result.returncode == 0
    assert _read(tmp_path / "nft.args").splitlines() == ["delete table inet palaia_http"]


def test_the_redirect_unit_runs_the_installed_script_once_at_boot() -> None:
    assert _values(REDIRECT_UNIT, "Type") == ["oneshot"]
    assert _values(REDIRECT_UNIT, "RemainAfterExit") == ["yes"]
    assert _values(REDIRECT_UNIT, "ExecStart") == [f"{INSTALLED_SCRIPT} start"]
    assert _values(REDIRECT_UNIT, "ExecStop") == [f"{INSTALLED_SCRIPT} stop"]
    assert _values(REDIRECT_UNIT, "WantedBy") == ["multi-user.target"]


def test_the_redirect_runs_after_the_boot_so_a_web_server_on_the_box_wins() -> None:
    """Ordered after multi-user.target, so another service's port-80 listener
    exists by the time the script checks for one."""
    assert "multi-user.target" in " ".join(_values(REDIRECT_UNIT, "After")).split()


def test_the_redirect_unit_may_only_change_the_ruleset() -> None:
    assert _values(REDIRECT_UNIT, "CapabilityBoundingSet") == ["CAP_NET_ADMIN"]
    assert _values(REDIRECT_UNIT, "NoNewPrivileges") == ["yes"]
    assert _values(REDIRECT_UNIT, "ProtectSystem") == ["strict"]


def test_the_hub_and_the_redirect_do_not_depend_on_each_other() -> None:
    """The redirect skipped or failed must never take the hub down, and a
    stopped hub must not stop the redirect."""
    for key in ("Requires", "Requisite", "BindsTo", "PartOf", "Upholds", "Wants"):
        for value in _values(REDIRECT_UNIT, key):
            assert "palaia.service" not in value.split(), f"{key}={value}"
    palaia = (SYSTEMD_DIR / "palaia.service").read_text(encoding="utf-8")
    assert "palaia-http-redirect" not in palaia


def test_build_sh_installs_nftables_the_script_and_the_unit_and_enables_it() -> None:
    build_sh = (PI_IMAGE_ROOT / "build.sh").read_text(encoding="utf-8")
    assert re.search(r"apt-get install -y --no-install-recommends .*\bnftables\b", build_sh), (
        "build.sh no longer installs nftables — the redirect has no `nft`"
    )
    assert (
        'install -D -m 755 "${SCRIPT_DIR}/http-redirect.sh" '
        f'"${{rootfs}}{INSTALLED_SCRIPT}"' in build_sh
    ), "build.sh no longer installs the http-redirect script where the unit runs it"
    assert (
        'install -m 644 "${SCRIPT_DIR}/systemd/palaia-http-redirect.service" '
        '"${rootfs}/etc/systemd/system/palaia-http-redirect.service"' in build_sh
    )
    assert re.search(r"systemctl --root=.* enable .*palaia-http-redirect\.service", build_sh), (
        "build.sh no longer enables palaia-http-redirect.service — port 80 would stay closed"
    )
    assert re.search(r"systemctl --root=.* disable nftables\.service", build_sh), (
        "nftables.service must stay off: its default config flushes the whole ruleset"
    )


WIZARD_DROP_IN = SYSTEMD_DIR / "userconfig.service.d" / "palaia.conf"


def test_the_first_user_wizard_does_not_hold_up_the_boot() -> None:
    """Issue #443: Raspberry Pi OS's first-user wizard (userconfig.service, a
    oneshot waiting on tty8) held multi-user.target, and the redirect runs
    after that target: on a card written without a user, port 80 stayed
    closed (seen booting the rc18 image under emulation). The image's drop-in
    makes it a simple service, so the target and the redirect do not wait."""
    lines = [
        line.strip()
        for line in WIZARD_DROP_IN.read_text(encoding="utf-8").splitlines()
        if line.strip() and not line.lstrip().startswith("#")
    ]
    assert lines == ["[Service]", "Type=simple"]
    redirect_after = " ".join(_values(REDIRECT_UNIT, "After")).split()
    assert "multi-user.target" in redirect_after


def test_build_sh_installs_the_wizard_drop_in_and_inspect_sh_checks_it() -> None:
    build_sh = (PI_IMAGE_ROOT / "build.sh").read_text(encoding="utf-8")
    assert re.search(
        r'install -D -m 644 "\$\{SCRIPT_DIR\}/systemd/userconfig\.service\.d/palaia\.conf" \\\n'
        r'\s+"\$\{rootfs\}/etc/systemd/system/userconfig\.service\.d/palaia\.conf"',
        build_sh,
    ), "build.sh no longer installs the first-user wizard's drop-in"
    inspect_sh = (PI_IMAGE_ROOT / "inspect.sh").read_text(encoding="utf-8")
    check = re.search(
        r"grep -qx '([^']+)' "
        r"\"\$\{ROOTFS\}/etc/systemd/system/userconfig\.service\.d/palaia\.conf\"",
        inspect_sh,
    )
    assert check, "inspect.sh no longer checks the first-user wizard's drop-in"
    assert check.group(1) in WIZARD_DROP_IN.read_text(encoding="utf-8").splitlines()


def test_inspect_sh_checks_the_redirect_against_what_the_script_says() -> None:
    """Every exact text inspect.sh requires of the installed script must be in
    the script — otherwise a correct image fails inspection, or the check
    drifted from what the image ships."""
    inspect_sh = (PI_IMAGE_ROOT / "inspect.sh").read_text(encoding="utf-8")
    script = REDIRECT_SCRIPT.read_text(encoding="utf-8")
    assert "multi-user.target.wants/palaia-http-redirect.service" in inspect_sh
    assert "nftables.service" in inspect_sh and "/usr/sbin/nft" in inspect_sh
    fixed = re.findall(r"grep -qF '([^']+)' \"\$\{REDIRECT_SCRIPT\}\"", inspect_sh)
    fixed += re.findall(r"grep -qF \"([^\"]+)\" \"\$\{REDIRECT_SCRIPT\}\"", inspect_sh)
    exact = re.findall(r"grep -qx '([^']+)' \"\$\{REDIRECT_SCRIPT\}\"", inspect_sh)
    assert fixed and exact, "inspect.sh no longer checks the script's rule and port"
    for text in fixed:
        assert text in script, f"inspect.sh requires {text!r} of the script"
    script_lines = [line.strip() for line in script.splitlines()]
    for line in exact:
        assert line in script_lines, f"inspect.sh requires the line {line!r} of the script"
    assert f"HUB_PORT={_container_public_port()}" in exact


def test_the_pi_keeps_the_cloud_entry_on_loopback() -> None:
    """On the host network the container's cloud entry (8422) would listen on
    every address of the Pi; a tunnel reaches it on loopback."""
    unit = (SYSTEMD_DIR / "palaia.service").read_text(encoding="utf-8")
    assert "-e PALAIA_CLOUD_BIND=127.0.0.1" in unit
    inspect_sh = (PI_IMAGE_ROOT / "inspect.sh").read_text(encoding="utf-8")
    assert "-e PALAIA_CLOUD_BIND=127.0.0.1" in inspect_sh


_SYSTEMD_ANALYZE = shutil.which("systemd-analyze")


def _unit_for_verify(tmp_path: Path) -> Path:
    """The unit with ExecStart/ExecStop pointing at the repo's script, so
    `systemd-analyze verify` finds an executable on a build host too."""
    script = tmp_path / "http-redirect"
    shutil.copy(REDIRECT_SCRIPT, script)
    script.chmod(0o755)
    unit = tmp_path / REDIRECT_UNIT.name
    unit.write_text(
        REDIRECT_UNIT.read_text(encoding="utf-8").replace(INSTALLED_SCRIPT, str(script)),
        encoding="utf-8",
    )
    return unit


@pytest.mark.skipif(_SYSTEMD_ANALYZE is None, reason="needs systemd-analyze (a systemd host)")
def test_the_redirect_unit_passes_systemd_analyze_verify(tmp_path: Path) -> None:
    assert _SYSTEMD_ANALYZE is not None
    unit = _unit_for_verify(tmp_path)
    result = subprocess.run(
        [_SYSTEMD_ANALYZE, "verify", str(unit)],
        capture_output=True,
        text=True,
        timeout=60,
    )
    # verify exits 0 on a value it cannot parse and only warns, naming the
    # unit — so any line about this unit counts as a failure.
    complaints = [
        line for line in (result.stdout + result.stderr).splitlines() if unit.name in line
    ]
    assert result.returncode == 0 and not complaints, result.stdout + result.stderr


def test_readme_states_a_size_budget_matching_build_sh() -> None:
    readme = (PI_IMAGE_ROOT / "README.md").read_text(encoding="utf-8")
    build_sh = (PI_IMAGE_ROOT / "build.sh").read_text(encoding="utf-8")

    budget_match = re.search(r"SIZE_BUDGET_MB:-(\d+)", build_sh)
    assert budget_match, "build.sh has no PI_IMAGE_SIZE_BUDGET_MB default to check against"
    budget = budget_match.group(1)
    assert budget in readme, (
        f"README.md's stated size budget doesn't mention build.sh's actual default ({budget}MB)"
    )


# ---------------------------------------------------------------------------
# SPEC-701: the helper for the AI tools. The Pi has no person's user when the
# image is built (Raspberry Pi OS creates it at first boot), so build.sh
# installs the helper for the system user palaia-tools, from the same unit
# templates the installer uses, and palaia.service hands the hub its socket.
# ---------------------------------------------------------------------------

TOOLS_UNITS = DEPLOY_ROOT / "tools-helper"


def test_the_pi_hub_gets_the_helpers_socket_and_its_own_address() -> None:
    unit = (SYSTEMD_DIR / "palaia.service").read_text(encoding="utf-8")
    assert "-v /var/lib/palaia-tools:/palaia-tools:ro" in unit
    assert "-e PALAIA_TOOLS_SOCKET=/palaia-tools/helper.sock" in unit
    # Host network: the container's own front door is the Pi's.
    assert f"-e PALAIA_TOOLS_HUB_URL=http://127.0.0.1:{_container_public_port()}" in unit
    assert "--network host" in unit
    socket = (TOOLS_UNITS / "palaia-tools.socket").read_text(encoding="utf-8")
    assert "ListenStream=/var/lib/palaia-tools/helper.sock" in socket


def _build_function(name: str) -> str:
    text = (PI_IMAGE_ROOT / "build.sh").read_text(encoding="utf-8")
    match = re.search(rf"^{name}\(\) \{{\n.*?^\}}\n", text, re.S | re.M)
    assert match, f"build.sh no longer defines {name}()"
    return match.group(0)


def _pi_install_tools(tmp_path: Path, rootfs: Path) -> subprocess.CompletedProcess[str]:
    bindir = tmp_path / "bin"
    bindir.mkdir(exist_ok=True)
    calls = tmp_path / "calls.log"
    stubs = {
        # useradd --root ROOTFS ... NAME: records the call and its epoch, adds the user.
        "useradd": (
            f'echo "useradd SOURCE_DATE_EPOCH=$SOURCE_DATE_EPOCH $*" >> "{calls}"\n'
            'root="$2"; eval "name=\\${$#}"\n'
            'echo "$name:x:996:993::/var/lib/palaia-tools/home:/usr/sbin/nologin" '
            '>> "$root/etc/passwd"\n'
        ),
        "systemctl": f'echo "systemctl $*" >> "{calls}"\n',
        # install -o/-g needs root; the owner is recorded instead.
        "install": (
            'args=""; for a in "$@"; do case "$prev" in -o|-g) echo "owner $prev $a" '
            f'>> "{calls}" ;; *) case "$a" in -o|-g) ;; *) args="$args \\"$a\\"" ;; esac ;; esac; '
            'prev="$a"; done\n'
            f'eval "{shutil.which("install")} $args"\n'
        ),
    }
    for name, body in stubs.items():
        path = bindir / name
        path.write_text("#!/bin/sh\n" + body, encoding="utf-8")
        path.chmod(0o755)
    helper = tmp_path / "helper.py"
    helper.write_text("# the helper\n", encoding="utf-8")
    script = (
        "set -euo pipefail\n"
        'TOOLS_USER="palaia-tools"\n'
        f'TOOLS_UNITS="{TOOLS_UNITS}"\n'
        f'TOOLS_HELPER="{helper}"\n'
        'TOOLS_EPOCH="1765000000"\n'
        + _build_function("install_tools_helper")
        + f'install_tools_helper "{rootfs}"\n'
    )
    return subprocess.run(
        ["bash", "-c", script],
        env={"PATH": f"{bindir}:/usr/bin:/bin"},
        capture_output=True,
        text=True,
        timeout=30,
        check=False,
    )


def test_build_sh_installs_the_helper_for_the_system_user(tmp_path: Path) -> None:
    rootfs = tmp_path / "rootfs"
    (rootfs / "etc" / "systemd" / "system").mkdir(parents=True)
    (rootfs / "etc" / "passwd").write_text("root:x:0:0:root:/root:/bin/bash\n")
    for _ in range(2):  # a second run must not add the user again
        result = _pi_install_tools(tmp_path, rootfs)
        assert result.returncode == 0, result.stdout + result.stderr
    calls = (tmp_path / "calls.log").read_text(encoding="utf-8").splitlines()
    useradds = [line for line in calls if line.startswith("useradd ")]
    assert len(useradds) == 1
    assert useradds[0].startswith(f"useradd SOURCE_DATE_EPOCH=1765000000 --root {rootfs} --system")
    assert "--home-dir /var/lib/palaia-tools/home" in useradds[0]
    assert useradds[0].endswith(" palaia-tools")
    # Its home belongs to it (uid/gid from the image's passwd) and only it.
    assert "owner -o 996" in calls and "owner -g 993" in calls
    home = rootfs / "var/lib/palaia-tools/home"
    assert home.stat().st_mode & 0o777 == 0o700
    assert (rootfs / "usr/local/lib/palaia/palaia-tools-helper.py").read_text() == (
        "# the helper\n"
    )
    service = (rootfs / "etc/systemd/system/palaia-tools.service").read_text(encoding="utf-8")
    assert "\nUser=palaia-tools\n" in service and "@HELPER_USER@" not in service
    socket = (rootfs / "etc/systemd/system/palaia-tools.socket").read_text(encoding="utf-8")
    assert socket == (TOOLS_UNITS / "palaia-tools.socket").read_text(encoding="utf-8")
    assert f"systemctl --root={rootfs} enable palaia-tools.socket" in calls


def test_build_sh_installs_python_and_calls_the_helper_step() -> None:
    build_sh = (PI_IMAGE_ROOT / "build.sh").read_text(encoding="utf-8")
    assert re.search(r"apt-get install -y --no-install-recommends .*\bpython3\b", build_sh)
    assert re.search(r'^    install_tools_helper "\$\{rootfs\}"$', build_sh, re.M)
    # Pointed at the same helper the hub image carries.
    assert 'TOOLS_HELPER="${V3_ROOT}/server/src/palaia_hub/aitools/helper.py"' in build_sh
    assert 'TOOLS_UNITS="${V3_ROOT}/deploy/tools-helper"' in build_sh


def test_inspect_sh_checks_the_helper_against_what_the_build_writes() -> None:
    inspect_sh = (PI_IMAGE_ROOT / "inspect.sh").read_text(encoding="utf-8")
    assert "sockets.target.wants/palaia-tools.socket" in inspect_sh
    assert "grep -qx 'User=palaia-tools'" in inspect_sh
    assert 'TOOLS_USER="palaia-tools"' in (PI_IMAGE_ROOT / "build.sh").read_text()
    mount = "-v /var/lib/palaia-tools:/palaia-tools:ro"
    assert f"grep -q -- '{mount}'" in inspect_sh
    assert mount in (SYSTEMD_DIR / "palaia.service").read_text(encoding="utf-8")
    assert "WantedBy=sockets.target" in (TOOLS_UNITS / "palaia-tools.socket").read_text()


# ---------------------------------------------------------------------------
# Issue #783: the dashboard's update button on the Pi. palaia.service runs
# the image PALAIA_IMAGE names — the release's channel tag by default, a
# version the updater pinned in /etc/palaia/palaia.env otherwise.
# ---------------------------------------------------------------------------

UPDATER_CONF = PI_IMAGE_ROOT / "updater.conf"


def _updater_conf() -> dict[str, str]:
    import json

    return dict(json.loads(UPDATER_CONF.read_text(encoding="utf-8")))


def test_palaia_service_runs_the_image_its_environment_names() -> None:
    unit = SYSTEMD_DIR / "palaia.service"
    assert _values(unit, "Environment") == ["PALAIA_IMAGE=ghcr.io/byte5ai/palaia:@PALAIA_CHANNEL@"]
    # The leading "-": without the file (no update yet) the default runs.
    assert _values(unit, "EnvironmentFile") == [f"-{_updater_conf()['env_file']}"]
    exec_start = (
        unit.read_text(encoding="utf-8").split("ExecStart=", 1)[1].split("\nExecStop", 1)[0]
    )
    assert exec_start.rstrip().endswith("${PALAIA_IMAGE}"), exec_start
    assert "--name palaia" in exec_start
    # The order matters: EnvironmentFile= overrides Environment= only when
    # both set the variable (systemd.exec), which they do.
    text = unit.read_text(encoding="utf-8")
    assert text.index("Environment=PALAIA_IMAGE=") < text.index("EnvironmentFile=")


def test_the_add_on_supervisor_runs_the_image_palaia_service_runs() -> None:
    hub = SYSTEMD_DIR / "palaia.service"
    addons = SYSTEMD_DIR / "palaia-addons.service"
    assert _values(addons, "Environment") == _values(hub, "Environment")
    assert _values(addons, "EnvironmentFile") == _values(hub, "EnvironmentFile")
    text = addons.read_text(encoding="utf-8")
    assert re.search(r"^\s+\$\{PALAIA_IMAGE\} supervisor$", text, re.M)
    assert text.index("Environment=PALAIA_IMAGE=") < text.index("EnvironmentFile=")


def test_the_pi_updater_config_matches_the_unit_and_the_volume() -> None:
    conf = _updater_conf()
    assert conf["kind"] == "pi"
    assert conf["container"] == "palaia"
    # The hub and its add-on supervisor run one image and update together.
    assert conf["services"] == ["palaia.service", "palaia-addons.service"]
    assert conf["addons_container"] == "palaia-addons"
    addons = (SYSTEMD_DIR / "palaia-addons.service").read_text(encoding="utf-8")
    assert "--name palaia-addons" in addons
    unit = (SYSTEMD_DIR / "palaia.service").read_text(encoding="utf-8")
    # The volume palaia.service mounts, where Docker keeps it on this image.
    assert "-v palaia_home:/data" in unit
    assert conf["host_dir"] == "/var/lib/docker/volumes/palaia_home/_data/host"
    assert conf["health_url"] == f"http://127.0.0.1:{_container_public_port()}/api/health"


def test_the_pi_updater_refreshes_the_helper_where_build_sh_installs_it() -> None:
    """#1237: the update brings the AI tools helper and its units to the new
    image's version, so the updater must know the files and the user
    build.sh's install_tools_helper writes them for."""
    import json

    tools = json.loads(UPDATER_CONF.read_text(encoding="utf-8"))["tools_helper"]
    build_sh = (PI_IMAGE_ROOT / "build.sh").read_text(encoding="utf-8")
    assert f'TOOLS_USER="{tools["user"]}"' in build_sh
    install = _build_function("install_tools_helper")
    assert f'"${{rootfs}}{tools["helper_file"]}"' in install
    assert f'> "${{rootfs}}{tools["unit_dir"]}/${{unit}}"' in install


def test_build_sh_installs_and_enables_the_updater() -> None:
    build_sh = (PI_IMAGE_ROOT / "build.sh").read_text(encoding="utf-8")
    assert re.search(r"apt-get install -y --no-install-recommends .*\bpython3\b", build_sh)
    assert (
        'install -D -m 755 "${V3_ROOT}/deploy/palaia-updater.py" '
        '"${rootfs}/usr/local/lib/palaia/palaia-updater"' in build_sh
    )
    assert (
        'install -D -m 644 "${SCRIPT_DIR}/updater.conf" "${rootfs}/etc/palaia/updater.conf"'
        in build_sh
    )
    for unit in ("palaia-updater.service", "palaia-updater-setup.service"):
        assert (
            f'install -m 644 "${{SCRIPT_DIR}}/systemd/{unit}" '
            f'"${{rootfs}}/etc/systemd/system/{unit}"' in build_sh
        )
    assert re.search(
        r"systemctl --root=.* enable [^\n]*\\\n"
        r"\s*palaia-updater\.path palaia-updater\.service palaia-updater-setup\.service",
        build_sh,
    )


def test_build_sh_fills_in_the_host_folder_the_config_names(tmp_path: Path) -> None:
    """The two lines build.sh runs to write the path unit, run for real."""
    build_sh = (PI_IMAGE_ROOT / "build.sh").read_text(encoding="utf-8")
    lines = [
        line.strip()
        for line in build_sh.splitlines()
        if line.strip().startswith(('host_dir="$(sed', 'sed "s|@HOST_DIR@|'))
    ]
    assert len(lines) == 2, lines
    (tmp_path / "etc" / "systemd" / "system").mkdir(parents=True)
    script = "set -eu\n" + "\n".join(lines) + "\n"
    result = subprocess.run(
        ["bash", "-c", script],
        env={
            "PATH": "/usr/bin:/bin",
            "SCRIPT_DIR": str(PI_IMAGE_ROOT),
            "rootfs": str(tmp_path),
        },
        capture_output=True,
        text=True,
        timeout=30,
    )
    assert result.returncode == 0, result.stderr
    rendered = (tmp_path / "etc" / "systemd" / "system" / "palaia-updater.path").read_text(
        encoding="utf-8"
    )
    assert f"PathExists={_updater_conf()['host_dir']}/update-request.json" in rendered.splitlines()


def test_the_setup_unit_waits_for_palaia_and_is_enabled_by_wanted_by() -> None:
    unit = SYSTEMD_DIR / "palaia-updater-setup.service"
    assert _values(unit, "Type") == ["oneshot"]
    assert "palaia.service" in " ".join(_values(unit, "After")).split()
    # The marker turns the button on only while the watcher runs (#805):
    # setup checks that, so it starts once the watcher has.
    assert "palaia-updater.path" in " ".join(_values(unit, "After")).split()
    assert "palaia-updater.path" in " ".join(_values(unit, "Wants")).split()
    [exec_start] = _values(unit, "ExecStart")
    assert exec_start.startswith(
        "/usr/bin/python3 -I /usr/local/lib/palaia/palaia-updater setup --wait "
    )
    assert _values(unit, "WantedBy") == ["multi-user.target"]


def test_inspect_sh_checks_the_updater_against_what_build_sh_installs() -> None:
    inspect_sh = (PI_IMAGE_ROOT / "inspect.sh").read_text(encoding="utf-8")
    assert "Environment=PALAIA_IMAGE=ghcr\\.io/byte5ai/palaia:${CHANNEL}" in inspect_sh
    assert f"EnvironmentFile=-{_updater_conf()['env_file']}" in inspect_sh
    assert f"PathExists={_updater_conf()['host_dir']}/update-request.json" in inspect_sh
    enabled = re.search(r"for unit in (palaia-updater[^;]*); do\n    \[ -L", inspect_sh)
    assert enabled, "inspect.sh no longer checks which updater units are enabled"
    assert enabled.group(1).split() == [
        "palaia-updater.path",
        "palaia-updater.service",
        "palaia-updater-setup.service",
    ]
    assert "/usr/bin/python3" in inspect_sh


# ---------------------------------------------------------------------------
# Issue #1057: the backup folder. palaia.service mounts the same folder the
# installer gives its hub, as /backups, and makes it for the hub's user
# before every start when it is missing; one that is there (a drive mounted
# there, say) keeps its owner and mode.
# ---------------------------------------------------------------------------

PI_BACKUP_DIR = "/var/lib/palaia/backups/palaia"


def test_the_pi_hub_gets_the_installers_backup_folder() -> None:
    unit = (SYSTEMD_DIR / "palaia.service").read_text(encoding="utf-8")
    assert f"    -v {PI_BACKUP_DIR}:/backups \\\n" in unit
    # The same folder the installer mounts for its default container name.
    installer = (DEPLOY_ROOT / "get-palaia.sh").read_text(encoding="utf-8")
    assert 'BACKUP_DIR="/var/lib/palaia/backups/${CONTAINER_NAME}"' in installer
    assert 'CONTAINER_NAME="${PALAIA_CONTAINER_NAME:-palaia}"' in installer
    assert 'BACKUP_MOUNT="-v ${BACKUP_DIR}:/backups"' in installer


def _backup_dir_step() -> str:
    """palaia.service's ExecStartPre that makes the backup folder."""
    [step] = [
        value
        for value in _values(SYSTEMD_DIR / "palaia.service", "ExecStartPre")
        if PI_BACKUP_DIR in value
    ]
    return step


def _run_backup_dir_step(tmp_path: Path, folder: Path) -> list[str]:
    """Runs that step's shell command against ``folder``, with `install`
    recording the owner it is asked for (setting it needs root)."""
    step = _backup_dir_step()
    prefix = "-/bin/sh -c '"
    assert step.startswith(prefix) and step.endswith("'"), step
    command = step[len(prefix) : -1].replace(PI_BACKUP_DIR, str(folder))
    calls = tmp_path / "calls.log"
    bindir = tmp_path / "bin"
    bindir.mkdir(exist_ok=True)
    stub = bindir / "install"
    stub.write_text(
        "#!/bin/sh\n"
        f'echo "install $*" >> "{calls}"\n'
        'args=""; for a in "$@"; do case "$prev" in -o|-g) ;; *) case "$a" in -o|-g) ;; '
        '*) args="$args \\"$a\\"" ;; esac ;; esac; prev="$a"; done\n'
        f'eval "exec {shutil.which("install")} $args"\n',
        encoding="utf-8",
    )
    stub.chmod(0o755)
    result = subprocess.run(
        ["/bin/sh", "-c", command],
        env={"PATH": f"{bindir}:/usr/bin:/bin"},
        capture_output=True,
        text=True,
        timeout=30,
        check=False,
    )
    assert result.returncode == 0, result.stdout + result.stderr
    return calls.read_text(encoding="utf-8").splitlines() if calls.exists() else []


def test_palaia_service_makes_a_missing_backup_folder_for_the_hubs_user(tmp_path: Path) -> None:
    # A failure must not keep palaia from starting: the leading "-".
    assert _backup_dir_step().startswith("-")
    folder = tmp_path / "var/lib/palaia/backups/palaia"
    calls = _run_backup_dir_step(tmp_path, folder)
    assert calls == [f"install -d -m 0700 -o 1000 -g 1000 {folder}"]
    assert folder.is_dir()
    assert folder.stat().st_mode & 0o777 == 0o700


def test_palaia_service_leaves_an_existing_backup_folder_as_it_is(tmp_path: Path) -> None:
    folder = tmp_path / "drive"
    folder.mkdir()
    folder.chmod(0o750)
    assert _run_backup_dir_step(tmp_path, folder) == []
    assert folder.stat().st_mode & 0o777 == 0o750


def test_palaia_service_makes_the_backup_folder_before_it_starts_the_hub() -> None:
    lines = _unit_lines(SYSTEMD_DIR / "palaia.service")
    make = next(i for i, line in enumerate(lines) if PI_BACKUP_DIR in line)
    start = next(i for i, line in enumerate(lines) if line.startswith("ExecStart="))
    assert lines[make].startswith("ExecStartPre=") and make < start


def test_inspect_sh_checks_the_backup_folder_the_unit_mounts() -> None:
    inspect_sh = (PI_IMAGE_ROOT / "inspect.sh").read_text(encoding="utf-8")
    unit = (SYSTEMD_DIR / "palaia.service").read_text(encoding="utf-8")
    mount = f"-v {PI_BACKUP_DIR}:/backups"
    make = f"install -d -m 0700 -o 1000 -g 1000 {PI_BACKUP_DIR}"
    assert f"grep -q -- '{mount}'" in inspect_sh and mount in unit
    assert f"grep -q -- '{make}'" in inspect_sh and make in unit
