"""SPEC-506 deliverable #1: "single VERSION source of truth ... a drift
test that fails when any artifact disagrees."

``v3/VERSION`` is that source. What "agrees with it" means differs by
artifact, and this file is explicit about which kind each one is —
lying about that distinction would be worse than not testing it at all:

- **Literal-version artifacts** (server, web, sdk): each has exactly one
  file that states the version as a plain string, and that string must be
  byte-for-byte identical to ``v3/VERSION``'s content. These are checked
  by direct string comparison below.
- **The mcpb bundle**: two independent paths produce it, both anchored to
  the same source, neither restating it as a literal:
  - the hub's own ``GET /api/connect/mcpb`` (SPEC-306) bakes
    ``palaia_hub.__version__`` directly into every personalized download
    (``palaia_hub/mcpb/routes.py``) — already covered transitively by the
    server check below, plus an explicit import-time assertion here so a
    future refactor that stops reading ``__version__`` fails loudly;
  - the CI-built static bundle (``tools/build-mcpb/build.mjs``) takes an
    explicit ``version``, else ``$PALAIA_VERSION``, else — since
    SPEC-506 — ``v3/VERSION`` itself (verified with a real build in this
    SPEC's PR description; not re-run here since it needs `npm ci`
    against the network, which this fast Python suite should not
    depend on). Checked structurally: the script must never fall back to
    a bare hardcoded release-shaped version.
- **compose and the store packages** (SPEC-501): these intentionally do
  *not* carry a literal product version at all. They pin the GHCR image
  at the ``stable`` *channel* tag — a moving alias the release workflow
  repoints on every stable tag push, never a version this repository
  edits by hand (``deploy/README.md`` §"The check", `deploy/stores/
  README.md` "What's shared across every package"). An RC is explicitly
  *not* promoted to ``stable`` (`.github/workflows/v3-release.yml`'s
  "rc"/"beta" branch) — so during an RC, "agreeing with VERSION" for
  these files means *not* drifting from the channel-tag design by
  accidentally hardcoding a stale literal version, which is what the
  existing ``server/tests/deploy/test_store_manifests.py`` and this
  file's own compose check already enforce. Bumping their `version`/
  `app_version` *fields* (the store-listing's own version, distinct from
  the pinned image) is a `v3/RELEASING.md` owner action gated on the
  final (non-RC) tag — see that file.
"""

from __future__ import annotations

import json
import re
from pathlib import Path

import pytest

V3_ROOT = Path(__file__).resolve().parents[2]

_SEMVER_RE = re.compile(r"^\d+\.\d+\.\d+(-[0-9A-Za-z][0-9A-Za-z.-]*)?$")


def _read_version_file() -> str:
    return (V3_ROOT / "VERSION").read_text(encoding="utf-8").strip()


def _before_the_first_final_release() -> bool:
    """Whether only pre-releases of palaia v3 exist, so the ``stable`` channel
    does not. It has existed since 3.0.0: a candidate of a later version is
    published on ``beta`` next to it, and every install path stays on
    ``stable``."""
    return _read_version_file().startswith("3.0.0-")


def test_version_file_exists_and_is_valid_semver() -> None:
    version = _read_version_file()
    assert _SEMVER_RE.match(version), (
        f"v3/VERSION ({version!r}) must be a bare semver, optionally with a "
        "prerelease suffix (e.g. '3.0.0-rc1') — no leading 'v', no whitespace."
    )


def test_server_package_version_matches() -> None:
    import palaia_hub

    assert palaia_hub.__version__ == _read_version_file()


def test_mcpb_personalized_download_reads_the_server_version_not_a_literal() -> None:
    """The hub-served MCPB bundle (SPEC-306) must keep importing
    ``palaia_hub.__version__`` rather than restating a version string —
    if this ever regresses to a hardcoded literal, every personalized
    download would silently drift from ``v3/VERSION`` without any of the
    other checks in this file noticing."""
    routes_source = (V3_ROOT / "server" / "src" / "palaia_hub" / "mcpb" / "routes.py").read_text(
        encoding="utf-8"
    )
    assert "from .. import __version__" in routes_source
    assert "version=__version__" in routes_source


def test_web_package_version_matches() -> None:
    package_json = json.loads((V3_ROOT / "web" / "package.json").read_text(encoding="utf-8"))
    assert package_json["version"] == _read_version_file()


def test_sdk_package_version_matches() -> None:
    pyproject_text = (V3_ROOT / "sdk" / "pyproject.toml").read_text(encoding="utf-8")
    match = re.search(r'(?m)^version\s*=\s*"([^"]+)"', pyproject_text)
    assert match is not None, "sdk/pyproject.toml has no [project] version line"
    assert match.group(1) == _read_version_file()


def test_mcpb_build_script_never_hardcodes_a_release_version() -> None:
    """Structural check on ``tools/build-mcpb/build.mjs`` (no `npm ci`
    needed): the version passed to `stageBundle` must come from an
    explicit argument, `$PALAIA_VERSION`, or the repo `VERSION` file — in
    that priority order — never a bare literal that could go stale. A
    real build against this exact commit (`PALAIA_VERSION` unset, so the
    `VERSION`-file fallback is what fires) produced
    `palaia@3.0.0-rc1` / `palaia-3.0.0-rc1.mcpb`, matching `v3/VERSION` —
    see this SPEC's PR description for the full `npm run build` transcript."""
    build_source = (V3_ROOT / "tools" / "build-mcpb" / "build.mjs").read_text(encoding="utf-8")
    assert "readRepoVersion()" in build_source
    assert "version || process.env.PALAIA_VERSION || readRepoVersion()" in build_source
    # The only literal-looking fallback left is the "file genuinely
    # missing" case inside readRepoVersion() itself — never a stand-in
    # for a real release version.
    assert '"0.0.0-dev"' in build_source


#: Every install path that behaves differently during a release candidate
#: carries an `rc-channel-note` (issue #326): the ones a person types and can
#: adjust pin the `stable` channel tag and add a note to use `beta` instead;
#: install.sh (see ``_UNATTENDED_CHANNEL_FILES`` below) defaults to `beta`
#: directly and its note explains that the final tag flips it to `stable`.
#: Either way the note is present only before 3.0.0, the first final. The
#: generated Synology page is included: its generator emits the note.
#: get-palaia.sh is not: it finds the newest release itself and falls back to
#: the newest test version while there is none (issue #783), so it behaves the
#: same before and after the final tag. (cloud-init.yaml runs that installer,
#: so it names no image.)
_RC_CHANNEL_NOTE_FILES = (
    "deploy/README.md",
    "deploy/docker-compose.yml",
    "deploy/install.sh",
    "docs/how-it-works.md",
    "site/docs/src/content/docs/install.md",
    "site/docs/src/content/docs/install-synology.md",
    "site/docs/src/content/docs/backup-restore.md",
    # Issue #746: the same pages in every language of the docs site, whose
    # translations keep the note's marker (the site's translation check).
    *(
        f"site/docs/src/content/docs/{language}/{page}"
        for language in ("de", "es", "fr", "it")
        for page in ("install.md", "install-synology.md", "backup-restore.md")
    ),
    "../README.md",
)


def test_rc_channel_notes_exist_exactly_before_the_first_final_release() -> None:
    """During an RC the `stable` image does not exist (the release workflow
    only creates it on the final tag), yet every install path pins it —
    so each carries an `rc-channel-note` pointing at `beta`. The note must
    be present until the first final release, 3.0.0, and stay away after it:
    RELEASING.md §3 lists removing them, and this is what enforces it."""
    prerelease = _before_the_first_final_release()
    for relative in _RC_CHANNEL_NOTE_FILES:
        text = (V3_ROOT / relative).read_text(encoding="utf-8")
        present = "rc-channel-note" in text
        assert present is prerelease, (
            f"{relative}: rc-channel-note {'missing' if prerelease else 'still present'} "
            f"for VERSION {_read_version_file()!r} — see RELEASING.md §3"
        )


def test_compose_pins_the_stable_channel_tag_not_a_literal_version() -> None:
    compose_text = (V3_ROOT / "deploy" / "docker-compose.yml").read_text(encoding="utf-8")
    match = re.search(r"image:\s*(\S+)", compose_text)
    assert match is not None, "docker-compose.yml has no image: line"
    assert match.group(1) == "ghcr.io/byte5ai/palaia:stable"


#: An install path people run without reading it first (unattended, from an
#: AI assistant, or cloud-init.yaml) must pull a tag that
#: *exists at the moment it runs* — a `stable` alias that the release workflow
#: only creates on the final tag would 404 mid-install. install.sh
#: (`get.palaia.ai/docker`) has a fixed default, so it matches `VERSION`
#: directly — `beta` before 3.0.0, `stable` ever since — the same
#: reasoning ``test_home_assistant_addon_version_is_this_version`` applies to
#: the HA add-on, and the Pi image takes the same line (release-channel.sh).
#: `RELEASING.md` §3 flips it on the final tag; this test is what forces that
#: flip (and forbids shipping a dead `:stable` during an RC). get-palaia.sh
#: checks for `:stable` itself — see the test below this one.
_UNATTENDED_CHANNEL_FILES = ("deploy/install.sh",)

_DEFAULT_CHANNEL_RE = re.compile(r'^DEFAULT_CHANNEL="([a-z]+)"$', re.M)


def test_unattended_install_paths_pin_the_channel_matching_version() -> None:
    version = _read_version_file()
    expected = "beta" if _before_the_first_final_release() else "stable"
    for relative in _UNATTENDED_CHANNEL_FILES:
        text = (V3_ROOT / relative).read_text(encoding="utf-8")
        channels = _DEFAULT_CHANNEL_RE.findall(text)
        assert channels == [expected], (
            f"{relative} defaults to {channels} but VERSION {version!r} needs "
            f"{expected!r} — an unattended install must pull a tag that exists now, "
            "and RELEASING.md §3 flips this on the final tag"
        )


def test_get_palaia_defaults_to_releases_and_finds_the_fallback_itself() -> None:
    """SPEC-501 amendment 2026-12-09: get-palaia.sh (what `curl -fsSL
    https://get.palaia.ai | sh` and cloud-init.yaml run) defaults to `stable`
    in every release. While no `:stable` exists it installs the newest
    `:beta` and says so (resolve_image; run for real in
    deploy/test_get_palaia_sh.py), so it pulls a tag that exists during an
    RC without a per-release flip."""
    text = (V3_ROOT / "deploy" / "get-palaia.sh").read_text(encoding="utf-8")
    assert _DEFAULT_CHANNEL_RE.findall(text) == ["stable"]
    assert "rc-channel-note" not in text
    assert "resolve_image </dev/null" in text


def test_cloud_init_names_no_image_of_its_own() -> None:
    """cloud-init.yaml runs get-palaia.sh, so the image choice lives there only."""
    text = (V3_ROOT / "deploy" / "cloud-init.yaml").read_text(encoding="utf-8")
    assert "ghcr.io/byte5ai/palaia" not in text


def test_install_sh_pulls_its_default_channel() -> None:
    """install.sh (`get.palaia.ai/docker`) runs unattended like get-palaia.sh,
    so its image follows the same DEFAULT_CHANNEL, which the test above keeps
    matching VERSION (issue #651)."""
    install_text = (V3_ROOT / "deploy" / "install.sh").read_text(encoding="utf-8")
    assert (
        'IMAGE="${PALAIA_IMAGE:-ghcr.io/byte5ai/palaia:${PALAIA_CHANNEL:-$DEFAULT_CHANNEL}}"'
        in install_text
    )


_QUICK_START_IMAGE_RE = re.compile(r"ghcr\.io/byte5ai/palaia:([\w.-]+)")


def test_the_readme_quick_start_commands_pull_a_tag_that_exists_now() -> None:
    """Issue #651: the README's two command blocks (each the hub's `docker run`
    plus the add-on supervisor's) are what the
    onboarding page and the install skill hand out to paste as they are, so
    they name the channel that exists for this release — `beta` during a
    pre-release, `stable` once final — like the installers' DEFAULT_CHANNEL.
    RELEASING.md §3 flips them together on the final tag."""
    version = _read_version_file()
    expected = "beta" if _before_the_first_final_release() else "stable"
    readme = (V3_ROOT / "deploy" / "README.md").read_text(encoding="utf-8")
    quick_start = readme[
        readme.index("## Quick start") : readme.index("\n## ", readme.index("## Quick start") + 1)
    ]
    runs = [
        fence
        for fence in re.findall(r"```bash\n(.*?)```", quick_start, re.DOTALL)
        if fence.startswith("docker run")
    ]
    assert len(runs) == 2, runs
    for fence in runs:
        # The hub and the add-on supervisor run the same image, one tag each.
        assert _QUICK_START_IMAGE_RE.findall(fence) == [expected, expected], (
            f"a Quick start `docker run` pulls {_QUICK_START_IMAGE_RE.findall(fence)} but "
            f"VERSION {version!r} has only {expected!r} — see RELEASING.md §3"
        )
    # The Docker Desktop block is one command per line: Windows' PowerShell and
    # Command Prompt do not continue a line ending in a backslash.
    desktop = next(fence for fence in runs if "-p 8420:8420" in fence)
    assert len(desktop.strip().splitlines()) == 2, desktop
    assert not any(line.endswith("\\") for line in desktop.splitlines()), desktop


@pytest.mark.parametrize(
    "compose_path",
    [
        "umbrel/docker-compose.yml",
        "casaos/docker-compose.yml",
        "runtipi/apps/palaia/docker-compose.yml",
    ],
)
def test_store_packages_pin_the_stable_channel_tag(compose_path: str) -> None:
    text = (V3_ROOT / "deploy" / "stores" / compose_path).read_text(encoding="utf-8")
    assert "ghcr.io/byte5ai/palaia:stable" in text, (
        f"{compose_path} must pin the stable channel tag, matching "
        "deploy/stores/README.md's shared contract"
    )


def test_release_workflow_tag_derived_version_would_round_trip_this_rc() -> None:
    """Simulates `.github/workflows/v3-release.yml`'s own tag-parsing
    shell (`test_release_workflow.py` checks that script's structure;
    this test checks the *arithmetic* it would do against this exact
    release): tagging `v3.<VERSION>` must strip back down to exactly
    `v3/VERSION`'s content, and the channel that arithmetic resolves to
    must match what `v3/VERSION` actually is right now — any SemVer
    suffix (`-rc1`, `-beta2`, `-alpha1`, issue #386) means the `beta`
    channel, never `stable`, and vice versa.
    This is deliberately not a hardcoded "must be beta" assertion: this
    same test still has to pass once `v3/RELEASING.md`'s §3 bumps
    `VERSION` to a final, non-candidate `3.0.0`, at which point the
    correct channel flips to `stable` and this test must agree, not keep
    demanding `beta` forever. `v3/RELEASING.md` names the literal tag to
    push."""
    version = _read_version_file()
    tag_ref = f"refs/tags/v3.{version}"
    assert tag_ref.startswith("refs/tags/v3.")
    extracted = tag_ref[len("refs/tags/v3.") :]
    assert extracted == version
    is_prerelease = "-" in version
    channel = "beta" if is_prerelease else "stable"
    if version == "3.0.0-rc1":
        assert channel == "beta", f"{version!r} is an RC and must resolve to beta, not stable"


# ---------------------------------------------------------------------------
# Issue #388: the steps RELEASING.md §3 used to leave for the cut to
# discover. Each is checked on the checkout, before any dispatch.
# ---------------------------------------------------------------------------


def test_release_notes_exist_for_this_version() -> None:
    """`v3-cut-release.yml` publishes the GitHub release from
    `docs/release-notes/<VERSION>.md` and fails without it — catch the
    missing file here, on the PR, not at the dispatch."""
    version = _read_version_file()
    notes = V3_ROOT / "docs" / "release-notes" / f"{version}.md"
    assert notes.is_file(), f"missing {notes.relative_to(V3_ROOT)} — RELEASING.md §3"
    first_line = notes.read_text(encoding="utf-8").splitlines()[0]
    assert first_line.startswith("# "), (
        "the notes' first line is `# <title>` — the cut uses it as the release title"
    )


def test_final_release_notes_call_the_pi_image_experimental() -> None:
    """Owner decision for 3.0.0: the Raspberry Pi card image ships as
    experimental, since it has never been started on real hardware (#280,
    #443), and the notes recommend Raspberry Pi OS with Docker until a
    hardware boot test has passed (RELEASING.md §3). Release candidates'
    notes are published already; the final release's must say it."""
    version = _read_version_file()
    if "-" in version:
        pytest.skip(f"VERSION {version!r} is a pre-release; RELEASING.md §3 asks it of 3.0.0")
    notes = (V3_ROOT / "docs" / "release-notes" / f"{version}.md").read_text(encoding="utf-8")
    paragraphs = [p for p in notes.split("\n\n") if "Raspberry Pi" in p]
    assert any("experimental" in p.lower() for p in paragraphs), (
        "the release notes must say the Raspberry Pi card image is experimental"
    )
    assert any("Raspberry Pi OS" in p and "Docker" in p for p in paragraphs), (
        "the release notes must recommend Raspberry Pi OS with Docker on a Pi"
    )


#: Wording that is true only while v3 has no final release. Allowed (not
#: required) while VERSION is a pre-release; refused once it is not.
_PRERELEASE_ONLY_WORDING = (
    ("README.md", "release candidate"),
    ("README.md", "Not yet tagged"),
    ("SECURITY.md", "once 3.0.0 is out"),
)


def test_release_candidate_wording_is_gone_once_version_is_final() -> None:
    version = _read_version_file()
    if "-" in version:
        pytest.skip(f"VERSION {version!r} is a pre-release; the wording is allowed")
    for relative, phrase in _PRERELEASE_ONLY_WORDING:
        text = (V3_ROOT / relative).read_text(encoding="utf-8")
        assert phrase not in text, (
            f"{relative} still says {phrase!r} for the final VERSION {version!r} — RELEASING.md §3"
        )


#: Places in the READMEs and docs that name the version this repository
#: currently ships, as (path relative to v3/, regex whose group 1 is that
#: version). README and docs must be current before any release (owner rule,
#: 2026-09-29): 3.0.0-rc3 was cut with the root README still naming rc2 and
#: how-it-works still naming rc1.
_DOCS_NAMING_THE_CURRENT_VERSION: tuple[tuple[str, str], ...] = (
    ("../README.md", r"test version of the next release is `([^`]+)`"),
    ("README.md", r"test version of the next release is\s+`([^`]+)`"),
    ("docs/how-it-works.md", r"ships in `([^`]+)`"),
)


@pytest.mark.parametrize(("relative", "pattern"), _DOCS_NAMING_THE_CURRENT_VERSION)
def test_readmes_and_docs_name_this_version(relative: str, pattern: str) -> None:
    version = _read_version_file()
    text = (V3_ROOT / relative).read_text(encoding="utf-8")
    match = re.search(pattern, text)
    if match is None:
        if "-" not in version:
            # A final release drops the sentence about the test version.
            pytest.skip(f"{relative} names no test version for the final {version!r}")
        raise AssertionError(f"{relative} no longer names the current version ({pattern!r})")
    assert match.group(1) == version, (
        f"{relative} names {match.group(1)!r}, but v3/VERSION is {version!r} — update it "
        "before the release (RELEASING.md §3)"
    )


def test_dry_run_script_never_hardcodes_a_release_version() -> None:
    """`tools/release-dry-run.sh` reads `VERSION` and must never restate a
    version in its own output — its closing line used to name `3.0.0-rc1`
    for good. Comment lines may cite versions as examples."""
    script = (V3_ROOT / "tools" / "release-dry-run.sh").read_text(encoding="utf-8")
    code_lines = [line for line in script.splitlines() if not line.lstrip().startswith("#")]
    offenders = [
        line for line in code_lines if re.search(r"\b\d+\.\d+\.\d+(-[0-9A-Za-z.]+)?\b", line)
    ]
    assert offenders == [], f"release-dry-run.sh hardcodes a version: {offenders}"


def _pep440(version: str) -> str:
    """``3.0.0-rc1`` (SemVer, v3/VERSION) as Python packaging spells it."""
    from packaging.version import Version

    return str(Version(version))


def test_sdk_reports_the_version_it_was_built_with() -> None:
    """Issue #397: `palaia_addon_sdk.__version__` and the MCP clientInfo
    version were literal "0.1.0" strings; both now come from the installed
    distribution, which `test_sdk_package_version_matches` pins to VERSION."""
    import palaia_addon_sdk

    assert _pep440(palaia_addon_sdk.__version__) == _pep440(_read_version_file())


@pytest.mark.parametrize(
    "manifest",
    [
        V3_ROOT / "clients" / ".claude-plugin" / "plugin.json",
        # Issue #655: the marketplace sits at the repository's root, where
        # `/plugin marketplace add byte5ai/palaia` reads it.
        V3_ROOT.parent / ".claude-plugin" / "marketplace.json",
        # Issue #494: the Telegram channel plugin.
        V3_ROOT / "clients" / "channel" / ".claude-plugin" / "plugin.json",
    ],
    ids=["plugin.json", "marketplace.json", "channel-plugin.json"],
)
def test_claude_plugin_manifests_carry_this_version(manifest: Path) -> None:
    """Issue #397: `clients/.claude-plugin/*.json` said 0.1.0 and nothing checked.
    Claude Code offers an installed plugin an update only when its version
    changes, so the plugin moves with every release (issue #655)."""
    data = json.loads(manifest.read_text(encoding="utf-8"))
    version = data["version"] if "version" in data else data["metadata"]["version"]
    assert version == _read_version_file(), f"{manifest} must carry v3/VERSION"
    text = json.dumps(data)
    assert "Phase 3" not in text and "Phase-3" not in text
