"""SPEC-601: the cloud-init VPS install template.

Three things this file proves, matching the SPEC's own acceptance
criteria:

1. ``v3/deploy/cloud-init.yaml`` parses as a valid cloud-config document
   (``cloud-init schema --config-file``, run in CI — see
   :func:`test_cloud_init_schema_validates`'s own docstring for why that
   needs ``uvx`` rather than a plain ``pip install``).
2. It runs palaia's own installer (``get-palaia.sh``) instead of a second,
   hand-copied install procedure, and that installer's ``docker run`` never
   forks ``install.sh``'s hardening flag list — the same "extract, don't
   hand-copy" drift-test pattern ``v3/site/docs/tests/onboarding.test.ts``
   already applies to the onboarding page's snippets.
3. The only thing to fill in is the setup code (SPEC-605) or, instead, a
   Tailscale auth key — the guard picks the right path for each, and a key
   reaches the installer as a root-only file, never as an argument — and the
   hub port is bound so it is reachable over the tailnet only, never the
   public internet.
"""

from __future__ import annotations

import re
import shutil
import subprocess
from pathlib import Path

import pytest

# v3/server/tests/deploy -> v3/server/tests -> v3/server -> v3 -> v3/deploy
DEPLOY_ROOT = Path(__file__).resolve().parents[3] / "deploy"
CLOUD_INIT_PATH = DEPLOY_ROOT / "cloud-init.yaml"
GET_PALAIA_PATH = DEPLOY_ROOT / "get-palaia.sh"

# The exact pinned tag `test_cloud_init_schema_validates` installs cloud-init
# from. 24.1.3 is the last tagged release still shipping a setuptools
# `pyproject.toml`/`build-backend` — cloud-init's own `main` branch moved to
# a meson build with an intentionally empty `build-backend` ("to avoid RTD
# builds"), which `pip`/`uv` cannot build a wheel from at all. 24.1.3 is
# also the version Ubuntu 24.04 ("noble")'s own `cloud-init` apt package is
# built from, so pinning it here validates against the same real tool a
# fresh Ubuntu VPS actually runs, not an arbitrary snapshot.
CLOUD_INIT_PYPI_REF = "cloud-init @ git+https://github.com/canonical/cloud-init@24.1.3"

#: The block of `docker run` flags in install.sh between the volume mount
#: and the image argument — everything that is *not* specific to a single
#: container instance (`--name`/`-p`/`-v`), i.e. the SPEC-502 hardening set.
#: Extracted from install.sh's own text rather than retyped here, so this
#: test cannot silently drift from the real flag list on either side.
_HARDENING_BLOCK_RE = re.compile(r"--restart unless-stopped.*?--tmpfs /run", re.DOTALL)


def _extract_hardening_flags(install_sh_text: str) -> list[str]:
    match = _HARDENING_BLOCK_RE.search(install_sh_text)
    assert match, (
        "install.sh's docker run block no longer has the expected shape "
        "(looked for '--restart unless-stopped' ... '--tmpfs /run') — "
        "update this extractor to match, never hand-copy the flag list instead"
    )
    lines = [line.strip().rstrip("\\").strip() for line in match.group(0).splitlines()]
    return [line for line in lines if line]


def test_cloud_init_yaml_exists() -> None:
    assert CLOUD_INIT_PATH.is_file(), f"no cloud-init template at {CLOUD_INIT_PATH}"
    assert CLOUD_INIT_PATH.read_text(encoding="utf-8").startswith("#cloud-config"), (
        "cloud-init.yaml must open with the '#cloud-config' header or cloud-init ignores it"
    )


def test_hardening_flags_match_install_sh_verbatim() -> None:
    """Drift test: the installer's docker run (which cloud-init.yaml runs)
    must reuse install.sh's own hardening flags verbatim, never a second,
    separately-maintained copy."""
    install_sh = (DEPLOY_ROOT / "install.sh").read_text(encoding="utf-8")
    installer = GET_PALAIA_PATH.read_text(encoding="utf-8")

    flags = _extract_hardening_flags(install_sh)
    assert flags, "no hardening flags extracted from install.sh"
    for flag in flags:
        assert flag in installer, (
            f"get-palaia.sh's docker run command is missing install.sh's own {flag!r} "
            "flag — the two must never fork this list"
        )


def test_cloud_init_runs_the_installer_rather_than_its_own_copy() -> None:
    script = _setup_script()
    assert 'INSTALLER_URL="https://get.palaia.ai/install"' in script
    assert "sh /opt/palaia/get-palaia.sh" in script
    assert "docker run" not in CLOUD_INIT_PATH.read_text(encoding="utf-8")


#: The two values a person may fill in (SPEC-605: the setup code is the
#: default, the Tailscale key the alternative) — and the guard's own pattern.
_PLACEHOLDERS = ("setup-code-REPLACE_ME", "tskey-REPLACE_ME", "*REPLACE_ME*")


def test_the_setup_code_and_the_key_are_the_only_placeholders() -> None:
    cloud_init = CLOUD_INIT_PATH.read_text(encoding="utf-8")

    for marker in (
        'PALAIA_SETUP_CODE="setup-code-REPLACE_ME"',
        'TAILSCALE_AUTH_KEY="tskey-REPLACE_ME"',
    ):
        assert marker in cloud_init, f"the placeholder line {marker!r} is gone"
    # Every "REPLACE_ME" belongs to one of those two values or to the guard
    # that checks them — none stands alone as a third thing to edit.
    stray = [
        m.start()
        for m in re.finditer("REPLACE_ME", cloud_init)
        if not any(
            cloud_init[m.start() - marker.index("REPLACE_ME") :].startswith(marker)
            for marker in _PLACEHOLDERS
        )
    ]
    assert not stray, f"a 'REPLACE_ME' outside the known placeholders at offset(s) {stray}"
    assert not re.search(r"CHANGE_?ME|YOUR_[A-Z_]+", cloud_init), (
        "found another placeholder-looking marker"
    )


def _guard(script: str) -> str:
    """The setup script from its start up to the Docker step: variables + guard."""
    return script[: script.index("# --- Run the installer")] + 'echo "USE_KEY=${USE_KEY}"\n'


def _setup_script() -> str:
    import yaml

    document = yaml.safe_load(CLOUD_INIT_PATH.read_text(encoding="utf-8"))
    files = {entry["path"]: entry["content"] for entry in document["write_files"]}
    return str(files["/opt/palaia/cloud-init-setup.sh"])


@pytest.mark.skipif(shutil.which("sh") is None, reason="sh not on PATH")
@pytest.mark.parametrize(
    ("edit", "exit_code", "use_key"),
    [
        ({}, 1, None),
        # An emptied key line is "no key", not a key: it must not skip the page.
        ({"tskey-REPLACE_ME": ""}, 1, None),
        ({"tskey-REPLACE_ME": "", "setup-code-REPLACE_ME": "K7QM-R2XD-9FTP"}, 0, "0"),
        ({"setup-code-REPLACE_ME": "K7QM-R2XD-9FTP"}, 0, "0"),
        ({"tskey-REPLACE_ME": "tskey-auth-kEXAMPLE-0123"}, 0, "1"),
        (
            {
                "setup-code-REPLACE_ME": "K7QM-R2XD-9FTP",
                "tskey-REPLACE_ME": "tskey-auth-kEXAMPLE-0123",
            },
            0,
            "1",
        ),
    ],
)
def test_the_guard_picks_the_setup_page_or_the_key(
    tmp_path: Path, edit: dict[str, str], exit_code: int, use_key: str | None
) -> None:
    """SPEC-605: unedited stops with a clear error; a code alone means the
    setup page; a key (with or without a code) means the key path."""
    script = _setup_script()
    for placeholder, value in edit.items():
        script = script.replace(f'"{placeholder}"', f'"{value}"')
    path = tmp_path / "guard.sh"
    path.write_text(_guard(script), encoding="utf-8")
    result = subprocess.run(
        ["sh", str(path)], capture_output=True, text=True, timeout=30, check=False
    )
    assert result.returncode == exit_code, (result.stdout, result.stderr)
    if use_key is not None:
        assert f"USE_KEY={use_key}" in result.stdout
    else:
        assert "PALAIA_SETUP_CODE" in result.stdout


def test_the_key_reaches_the_installer_as_a_root_only_file() -> None:
    """Issue #564: never `--auth-key="$KEY"` (argv) — a 0600 file, read by
    Tailscale itself through `file:`."""
    script = _setup_script()
    assert "umask 077 && printf '%s' \"${TAILSCALE_AUTH_KEY}\" > /root/.palaia-tskey" in script
    assert "export PALAIA_TSKEY_FILE=/root/.palaia-tskey" in script
    installer = GET_PALAIA_PATH.read_text(encoding="utf-8")
    assert '--auth-key="file:${KEYFILE}"' in installer
    assert not re.search(r"--auth-key=\"?\$(TSKEY|PALAIA_TSKEY|TAILSCALE_AUTH_KEY)", installer)


def test_hub_port_is_bound_to_the_tailnet_address_only() -> None:
    """SPEC-601: 'firewalls the hub port so it is reachable via the tailnet
    only' — the installer's docker publish binds to the tailnet address, and
    its other two ports to loopback only (for a tunnel on the server)."""
    installer = GET_PALAIA_PATH.read_text(encoding="utf-8")
    assert '-p "${BIND_ADDR}:${PORT}:8420"' in installer
    # The tunnel door (#1449), or the whole hub on an image from before it.
    assert 'LOOPBACK_PUBLISH="-p 127.0.0.1:${PORT}:8423"' in installer
    assert 'LOOPBACK_PUBLISH="-p 127.0.0.1:${PORT}:8420"' in installer
    assert '-p "127.0.0.1:${CLOUD_PORT}:8422"' in installer
    assert '-p "${PORT}:8420"' not in installer
    # Port 80 of the tailnet address too, when it is free (#620) — never on
    # every address.
    assert 'HTTP_PUBLISH="-p ${BIND_ADDR}:80:8420"' in installer
    published = re.findall(r'-p "?([^\s"]+:84\d\d)\b', installer)
    assert len(published) == 5, published
    for spec in published:
        assert spec.startswith(("${BIND_ADDR}:", "127.0.0.1:")), spec
    # The firewall the securing switches on lets in the tailscale interface
    # (#823); the file asks for that securing, not for PALAIA_FIREWALL.
    assert "ufw allow in on tailscale0" in installer
    assert "PALAIA_HARDEN=prepare" in _setup_script()


# Installs cloud-init from git through uvx (network, a native build):
# deselected on pull requests, run in v3-ci-batch.yml.
@pytest.mark.integration
def test_cloud_init_schema_validates() -> None:
    """SPEC-601 acceptance: 'cloud-init file passes `cloud-init schema
    --config-file` validation in CI'.

    cloud-init is not on PyPI under a name pip can install directly off its
    current `main` branch (see ``CLOUD_INIT_PYPI_REF``'s comment above for
    why 24.1.3 is pinned instead). ``uvx --from <git ref>`` installs it into
    a throwaway tool environment for exactly this one subprocess call — no
    dependency added to this project's own `pyproject.toml`/lockfile, which
    is the SPEC's own "cheapest clean way" instruction.
    """
    if shutil.which("uvx") is None:
        pytest.skip("uvx not on PATH in this environment")

    result = subprocess.run(
        [
            "uvx",
            "--from",
            CLOUD_INIT_PYPI_REF,
            "cloud-init",
            "schema",
            "--config-file",
            str(CLOUD_INIT_PATH),
        ],
        capture_output=True,
        text=True,
        timeout=180,
    )
    assert result.returncode == 0, result.stdout + result.stderr
    assert "Valid schema" in result.stdout, result.stdout + result.stderr


def test_cloud_init_fits_the_user_data_limits() -> None:
    """Hetzner Cloud takes 32 KiB of user data (DigitalOcean 64 KiB, AWS
    16 KB). Running the installer keeps the file far below all three."""
    assert len(CLOUD_INIT_PATH.read_bytes()) <= 16 * 1000


def test_the_key_is_written_only_once_the_installer_is_downloaded() -> None:
    """The installer deletes the key file however it ends; a key written
    before a failed download would stay on the server for good."""
    text = CLOUD_INIT_PATH.read_text(encoding="utf-8")
    download = text.index("-o /opt/palaia/get-palaia.sh")
    write = text.index("> /root/.palaia-tskey")
    assert download < write


# --- #650: a restart brings a fresh setup page until the setup has finished --

_PER_BOOT_PATH = "/var/lib/cloud/scripts/per-boot/palaia-setup.sh"


def _files() -> dict[str, dict[str, str]]:
    import yaml

    document = yaml.safe_load(CLOUD_INIT_PATH.read_text(encoding="utf-8"))
    return {entry["path"]: entry for entry in document["write_files"]}


def test_the_setup_runs_from_cloud_inits_per_boot_scripts_only() -> None:
    """cloud-init runs per-boot scripts on every start, the first included
    (scripts_per_boot, frequency "always"). runcmd as well would run the
    setup twice on the first start."""
    import yaml

    document = yaml.safe_load(CLOUD_INIT_PATH.read_text(encoding="utf-8"))
    assert "runcmd" not in document
    entry = _files()[_PER_BOOT_PATH]
    assert entry["permissions"] == "0755"  # cloud-init executes it directly
    assert entry["content"].startswith("#!/bin/sh\n")
    assert "sh /opt/palaia/cloud-init-setup.sh" in entry["content"]


def _sandboxed(text: str, root: Path) -> str:
    return text.replace("/opt/palaia", str(root / "opt")).replace(
        "/root/.palaia-tskey", str(root / "tskey")
    )


#: The accounts of a fresh Ubuntu cloud image: cloud-init's default user.
_UBUNTU_PASSWD = (
    "root:x:0:0:root:/root:/bin/bash\n"
    "nobody:x:65534:65534:nobody:/nonexistent:/usr/sbin/nologin\n"
    "ubuntu:x:1000:1000:Ubuntu:/home/ubuntu:/bin/bash\n"
)


def _boot(
    tmp_path: Path,
    installer_exit: int,
    *,
    prepare_exit: int = 0,
    edits: dict[str, str] | None = None,
    default_user: str | None = "ubuntu",
    passwd: str = _UBUNTU_PASSWD,
) -> subprocess.CompletedProcess[str]:
    """One start of the server: the per-boot script, with the real setup
    script behind it, a filled-in code (and ``edits`` to its lines), and
    stand-ins for the download and the installer, which records each run
    in ``runs`` (``install``, or the securing step it was asked for, with
    the account, key and provider's account it got) and exits with
    ``installer_exit``, or ``prepare_exit`` for the securing. cloud-init's
    default user is ``default_user`` (None: its query fails, as on an older
    cloud-init), the server's accounts are ``passwd``."""
    (tmp_path / "opt").mkdir(exist_ok=True)
    setup = _sandboxed(_setup_script(), tmp_path).replace(
        'PALAIA_SETUP_CODE="setup-code-REPLACE_ME"', 'PALAIA_SETUP_CODE="K7QM-R2XD-9FTP"'
    )
    for old, new in (edits or {}).items():
        assert old in setup, old
        setup = setup.replace(old, new)
    (tmp_path / "opt" / "cloud-init-setup.sh").write_text(setup, encoding="utf-8")
    bindir = tmp_path / "bin"
    bindir.mkdir(exist_ok=True)
    installer = (
        'if [ -n "${PALAIA_HARDEN:-}" ]; then\n'
        f'  echo "$PALAIA_HARDEN|$PALAIA_HARDEN_USER|$PALAIA_HARDEN_KEY|'
        f'${{PALAIA_FIREWALL:-}}|$PALAIA_HARDEN_PROVIDER" >> "{tmp_path}/runs"\n'
        f"  exit $(cat {tmp_path}/prepare-exit)\n"
        "fi\n"
        f'echo "install||${{PALAIA_HARDEN_KEY:-}}|${{PALAIA_FIREWALL:-}}" >> "{tmp_path}/runs"\n'
        f"exit {installer_exit}\n"
    )
    (tmp_path / "installer.sh").write_text(installer, encoding="utf-8")
    (tmp_path / "prepare-exit").write_text(str(prepare_exit), encoding="utf-8")
    (tmp_path / "passwd").write_text(passwd, encoding="utf-8")
    query = bindir / "cloud-init"
    query.write_text(
        "#!/bin/sh\n"
        + (
            f'[ "$*" = "query combined_cloud_config.system_info.default_user.name" ] '
            f"&& echo {default_user}\n"
            if default_user
            else "exit 1\n"
        ),
        encoding="utf-8",
    )
    query.chmod(0o755)
    getent = bindir / "getent"
    getent.write_text(
        "#!/bin/sh\n"
        '[ "$1" = passwd ] || exit 2\n'
        f'[ -n "${{2:-}}" ] || exec cat "{tmp_path}/passwd"\n'
        f'grep "^$2:" "{tmp_path}/passwd"\n',
        encoding="utf-8",
    )
    getent.chmod(0o755)
    curl = bindir / "curl"
    curl.write_text(
        "#!/bin/sh\n"
        'while [ "$#" -gt 0 ]; do [ "$1" = "-o" ] && out="$2"; shift; done\n'
        f'cat "{tmp_path}/installer.sh" > "$out"\n',
        encoding="utf-8",
    )
    curl.chmod(0o755)
    per_boot = tmp_path / "per-boot.sh"
    per_boot.write_text(_sandboxed(_files()[_PER_BOOT_PATH]["content"], tmp_path))
    return subprocess.run(
        ["sh", str(per_boot)],
        env={"PATH": f"{bindir}:/usr/bin:/bin"},
        capture_output=True,
        text=True,
        timeout=30,
        check=False,
    )


def _calls(tmp_path: Path) -> list[str]:
    runs = tmp_path / "runs"
    return runs.read_text(encoding="utf-8").splitlines() if runs.exists() else []


def _runs(tmp_path: Path) -> int:
    """How often the install ran (the securing step not counted)."""
    return sum(1 for call in _calls(tmp_path) if call.startswith("install|"))


def test_a_restart_runs_the_setup_again_until_it_has_finished(tmp_path: Path) -> None:
    """#650: the page closed (the installer failed) — the next start opens a
    new one; once the setup finished, a start leaves the server alone."""
    assert _boot(tmp_path, installer_exit=1).returncode != 0
    assert _boot(tmp_path, installer_exit=1).returncode != 0
    assert _runs(tmp_path) == 2
    assert not (tmp_path / "opt" / "cloud-init-done").exists()

    finished = _boot(tmp_path, installer_exit=0)
    assert finished.returncode == 0, finished.stdout + finished.stderr
    assert (tmp_path / "opt" / "cloud-init-done").exists()
    assert _runs(tmp_path) == 3

    later = _boot(tmp_path, installer_exit=0)
    assert later.returncode == 0
    assert _runs(tmp_path) == 3


# --- securing the new server (issue #823) -----------------------------------

_KEY = "ssh-ed25519 AAAAC3NzaC1lZDI1NTE5AAAAIExampleExampleExampleExampleExample anna@laptop"


def test_the_setup_file_secures_the_server_before_the_install(tmp_path: Path) -> None:
    """PALAIA_SECURE="yes" (the default): the installer's prepare step runs
    first, with the account the install guide filled in; the install comes
    after it, and nothing asks the installer to switch ufw on by itself."""
    result = _boot(
        tmp_path,
        installer_exit=0,
        edits={
            'PALAIA_HARDEN_USER=""': 'PALAIA_HARDEN_USER="anna"',
            'PALAIA_HARDEN_KEY=""': f'PALAIA_HARDEN_KEY="{_KEY}"',
        },
    )
    assert result.returncode == 0, result.stdout + result.stderr
    assert _calls(tmp_path) == [f"prepare|anna|{_KEY}||ubuntu", "install|||"]
    assert "securing the server (the provider's account: ubuntu) ..." in result.stdout
    assert 'PALAIA_SECURE="yes"' in _setup_script()
    assert "PALAIA_FIREWALL" not in _setup_script()


def test_without_an_account_the_setup_file_still_secures_the_rest(tmp_path: Path) -> None:
    result = _boot(tmp_path, installer_exit=0)
    assert result.returncode == 0, result.stdout + result.stderr
    assert _calls(tmp_path) == ["prepare||||ubuntu", "install|||"]


def test_an_account_without_a_key_gets_neither_and_keeps_password_login(tmp_path: Path) -> None:
    """#823, without a key: no account is made, SSH keeps password login for
    now, and the rest is secured; the log says why the account is missing."""
    result = _boot(
        tmp_path, installer_exit=0, edits={'PALAIA_HARDEN_USER=""': 'PALAIA_HARDEN_USER="anna"'}
    )
    assert result.returncode == 0, result.stdout + result.stderr
    assert _calls(tmp_path) == ["prepare||||ubuntu", "install|||"]
    assert "the account and the key go together" in result.stdout
    header = CLOUD_INIT_PATH.read_text(encoding="utf-8")
    assert "Without a key both stay empty and SSH keeps password login" in header
    assert "web console" not in header


@pytest.mark.parametrize(
    ("default_user", "passwd", "provider"),
    [
        # Ubuntu's cloud image: cloud-init's default user.
        ("ubuntu", _UBUNTU_PASSWD, "ubuntu"),
        # Review of #823, finding C: cloud-init says root, so root it is,
        # even with an account of uid 1000 on the image.
        ("root", _UBUNTU_PASSWD, "root"),
        # A provider that logs in as root (no person's account at all).
        (None, "root:x:0:0:root:/root:/bin/bash\n", "root"),
        # The default user cloud-init names was never made, and there is no
        # person's account: root.
        ("ubuntu", "root:x:0:0:root:/root:/bin/bash\n", "root"),
    ],
)
def test_the_provider_is_the_images_initial_account(
    tmp_path: Path, default_user: str | None, passwd: str, provider: str
) -> None:
    """The file runs as root, so the installer cannot see who the provider's
    account is; the file names the image's initial account, and the
    person's key goes on it."""
    result = _boot(
        tmp_path,
        installer_exit=0,
        default_user=default_user,
        passwd=passwd,
        edits={
            'PALAIA_HARDEN_USER=""': 'PALAIA_HARDEN_USER="anna"',
            'PALAIA_HARDEN_KEY=""': f'PALAIA_HARDEN_KEY="{_KEY}"',
        },
    )
    assert result.returncode == 0, result.stdout + result.stderr
    assert _calls(tmp_path)[0] == f"prepare|anna|{_KEY}||{provider}"
    assert f"the provider's account: {provider}" in result.stdout


@pytest.mark.parametrize(
    "passwd",
    [
        # An older cloud-init cannot be asked, and one person's account is
        # there: it may be the provider's, or root may be.
        _UBUNTU_PASSWD.replace("ubuntu", "debian"),
        _UBUNTU_PASSWD + "ops:x:1001:1001::/home/ops:/bin/bash\n",
    ],
)
def test_a_provider_account_that_is_not_clear_is_never_guessed(tmp_path: Path, passwd: str) -> None:
    """Review of #823, finding C: when cloud-init does not say and a
    person's account is there, the file makes no account and puts the key
    nowhere; it secures the rest and says why."""
    result = _boot(
        tmp_path,
        installer_exit=0,
        default_user=None,
        passwd=passwd,
        edits={
            'PALAIA_HARDEN_USER=""': 'PALAIA_HARDEN_USER="anna"',
            'PALAIA_HARDEN_KEY=""': f'PALAIA_HARDEN_KEY="{_KEY}"',
        },
    )
    assert result.returncode == 0, result.stdout + result.stderr
    assert _calls(tmp_path) == ["prepare||||", "install|||"]
    assert "which account is your provider's login is not clear here" in result.stdout


def test_the_own_account_made_at_an_earlier_start_is_never_the_providers(
    tmp_path: Path,
) -> None:
    passwd = "root:x:0:0:root:/root:/bin/bash\nanna:x:1000:1000::/home/anna:/bin/bash\n"
    result = _boot(
        tmp_path,
        installer_exit=0,
        default_user=None,
        passwd=passwd,
        edits={
            'PALAIA_HARDEN_USER=""': 'PALAIA_HARDEN_USER="anna"',
            'PALAIA_HARDEN_KEY=""': f'PALAIA_HARDEN_KEY="{_KEY}"',
        },
    )
    assert result.returncode == 0, result.stdout + result.stderr
    assert _calls(tmp_path)[0] == f"prepare|anna|{_KEY}||root"


def test_a_no_leaves_the_server_as_the_provider_made_it(tmp_path: Path) -> None:
    result = _boot(tmp_path, installer_exit=0, edits={'PALAIA_SECURE="yes"': 'PALAIA_SECURE="no"'})
    assert result.returncode == 0, result.stdout + result.stderr
    assert _calls(tmp_path) == ["install|||"]
    assert "securing" not in result.stdout


def test_securing_that_did_not_finish_still_installs_palaia(tmp_path: Path) -> None:
    """A failed prepare (its reason is in the log) never keeps palaia from
    installing; the next start tries the securing again until setup ends."""
    result = _boot(tmp_path, installer_exit=0, prepare_exit=1)
    assert result.returncode == 0, result.stdout + result.stderr
    assert _calls(tmp_path) == ["prepare||||ubuntu", "install|||"]
    assert "WARNING: securing the server did not finish" in result.stdout
    assert "the next start of the server tries the securing again" in result.stdout
    assert (tmp_path / "opt" / "cloud-init-done").exists()


def test_securing_that_did_not_finish_runs_again_at_the_next_start(tmp_path: Path) -> None:
    """Finding 10: install and securing finish apart. A failed prepare
    leaves the setup pending; the next start retries only the securing,
    never the install, and once it worked, later starts do nothing."""
    assert _boot(tmp_path, installer_exit=0, prepare_exit=1).returncode == 0
    assert not (tmp_path / "opt" / "cloud-init-secured").exists()

    again = _boot(tmp_path, installer_exit=0, prepare_exit=1)
    assert again.returncode == 0, again.stdout + again.stderr
    assert _calls(tmp_path) == ["prepare||||ubuntu", "install|||", "prepare||||ubuntu"]

    worked = _boot(tmp_path, installer_exit=0, prepare_exit=0)
    assert worked.returncode == 0, worked.stdout + worked.stderr
    assert (tmp_path / "opt" / "cloud-init-secured").exists()
    assert "setup finished; later starts of the server do not run it again." in worked.stdout
    assert _runs(tmp_path) == 1

    later = _boot(tmp_path, installer_exit=0)
    assert later.returncode == 0
    assert len(_calls(tmp_path)) == 4


def test_an_install_that_failed_runs_again_without_securing_twice(tmp_path: Path) -> None:
    assert _boot(tmp_path, installer_exit=1).returncode != 0
    assert (tmp_path / "opt" / "cloud-init-secured").exists()

    finished = _boot(tmp_path, installer_exit=0)
    assert finished.returncode == 0, finished.stdout + finished.stderr
    assert _calls(tmp_path) == ["prepare||||ubuntu", "install|||", "install|||"]


def test_a_no_counts_as_finished_securing(tmp_path: Path) -> None:
    edits = {'PALAIA_SECURE="yes"': 'PALAIA_SECURE="no"'}
    assert _boot(tmp_path, installer_exit=0, edits=edits).returncode == 0
    assert _boot(tmp_path, installer_exit=0, edits=edits).returncode == 0
    assert _calls(tmp_path) == ["install|||"]
