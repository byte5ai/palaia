"""SPEC-501 deliverable #3: "SPEC-112's CI grows a channel input" — the
release workflow bakes PALAIA_CHANNEL and the
``org.opencontainers.image.version`` annotation into the pushed image, and
accepts a manual channel override. This is not something a container build
can be run against in this environment (no docker daemon), so it is
checked structurally instead: the workflow YAML actually wires what
``palaia_hub.update.check_for_update`` reads back.
"""

from __future__ import annotations

import functools
import importlib.util
import json
import os
import shlex
import shutil
import subprocess
from pathlib import Path
from types import ModuleType

import pytest
import yaml

_WORKFLOW_PATH = Path(__file__).resolve().parents[3] / ".github" / "workflows" / "v3-release.yml"


def _load_workflow() -> dict:
    text = _WORKFLOW_PATH.read_text(encoding="utf-8")
    # PyYAML parses the bare `on:` key as the boolean True (YAML 1.1) —
    # harmless here since this test only reads the "true" key back with
    # the same quirk, but spelled out so a future reader isn't confused by
    # `workflow["true"]` below.
    return yaml.safe_load(text)


def test_workflow_accepts_a_manual_channel_input() -> None:
    workflow = _load_workflow()
    dispatch = workflow[True]["workflow_dispatch"]
    assert "channel" in dispatch["inputs"]
    options = dispatch["inputs"]["channel"]["options"]
    assert set(options) >= {"stable", "beta"}


def test_the_build_step_bakes_palaia_channel_and_a_version_annotation() -> None:
    workflow = _load_workflow()
    steps = workflow["jobs"]["build-and-push"]["steps"]
    build_step = next(s for s in steps if s.get("uses", "").startswith("docker/build-push-action"))

    assert "PALAIA_CHANNEL=" in build_step["with"]["build-args"]
    annotations = build_step["with"]["annotations"]
    assert "org.opencontainers.image.version=" in annotations
    # #319: buildx only annotates the OCI *index* (what the channel tag
    # resolves to) when told so explicitly via the level prefix; the
    # update check reads the index first.
    assert "index,manifest:org.opencontainers.image.version=" in annotations


def test_the_compute_tags_step_derives_stable_and_beta_channels() -> None:
    workflow = _load_workflow()
    steps = workflow["jobs"]["build-and-push"]["steps"]
    compute_step = next(s for s in steps if s.get("id") == "tags")
    script = compute_step["run"]

    assert 'channel="stable"' in script
    assert 'channel="beta"' in script
    assert 'channel="edge"' in script
    assert 'echo "channel=${channel}" >> "$GITHUB_OUTPUT"' in script


def test_the_compute_tags_step_fails_the_build_on_a_version_file_mismatch() -> None:
    """SPEC-506: a `v3.*` tag whose stripped version disagrees with
    `v3/VERSION` must fail the release build loudly, not silently publish
    an image under the wrong tag — the last-mile guard on top of
    `test_version_drift.py`'s artifact checks, which only run on the repo
    checkout, not on the tag actually being released."""
    workflow = _load_workflow()
    steps = workflow["jobs"]["build-and-push"]["steps"]
    compute_step = next(s for s in steps if s.get("id") == "tags")
    script = compute_step["run"]

    assert "file_version=" in script
    assert "cat v3/VERSION" in script
    assert '"${version}" != "${file_version}"' in script
    assert "exit 1" in script


# ---------------------------------------------------------------------------
# Issue #386: pre-release detection. The workflows, the dry-run script and
# the drift test all used to ask "does the version contain `rc` or `beta`?"
# — so a `3.1.0-alpha1` or `3.0.1-dev1` (both valid per the drift test's own
# `_SEMVER_RE`) would have published as a non-prerelease marked "Latest",
# repointed `stable`, and baked `PALAIA_CHANNEL=stable`. SemVer says any
# `-suffix` is a pre-release; these tests pin that reading in every copy of
# the shell, and *run* the release workflow's own tag arithmetic under bash.
# ---------------------------------------------------------------------------

_V3_ROOT = Path(__file__).resolve().parents[2]
_CUT_WORKFLOW_PATH = _WORKFLOW_PATH.with_name("v3-cut-release.yml")
_DRY_RUN_PATH = _V3_ROOT / "tools" / "release-dry-run.sh"

_NEEDS_BASH = pytest.mark.skipif(shutil.which("bash") is None, reason="needs bash")


def _compute_tags_script() -> str:
    workflow = _load_workflow()
    steps = workflow["jobs"]["build-and-push"]["steps"]
    return next(s for s in steps if s.get("id") == "tags")["run"]


def _cut_guard_script() -> str:
    workflow = yaml.safe_load(_CUT_WORKFLOW_PATH.read_text(encoding="utf-8"))
    steps = workflow["jobs"]["cut"]["steps"]
    return next(s for s in steps if s.get("id") == "guard")["run"]


def _run_compute_tags(
    tmp_path: Path,
    *,
    ref: str,
    version_file: str,
    channel_input: str = "none",
) -> tuple[subprocess.CompletedProcess[str], dict[str, str]]:
    """Run the real `Compute tags` step under bash, the way Actions would:
    `${{ github.event.inputs.channel }}` substituted, `v3/VERSION` read from
    the working directory, outputs collected from `$GITHUB_OUTPUT`."""
    script = _compute_tags_script().replace("${{ github.event.inputs.channel }}", channel_input)
    (tmp_path / "v3").mkdir(exist_ok=True)
    (tmp_path / "v3" / "VERSION").write_text(version_file + "\n", encoding="utf-8")
    output_file = tmp_path / "github_output"
    output_file.write_text("", encoding="utf-8")
    env = {
        "PATH": os.environ.get("PATH", "/usr/bin:/bin"),
        "GITHUB_REF": ref,
        "GITHUB_SHA": "0123456789abcdef0123456789abcdef01234567",
        "GITHUB_OUTPUT": str(output_file),
        "IMAGE": "ghcr.io/byte5ai/palaia",
    }
    result = subprocess.run(
        ["bash", "-e", "-c", script],
        cwd=tmp_path,
        env=env,
        capture_output=True,
        text=True,
        check=False,
    )
    outputs = dict(
        line.split("=", 1)
        for line in output_file.read_text(encoding="utf-8").splitlines()
        if "=" in line
    )
    return result, outputs


@_NEEDS_BASH
@pytest.mark.parametrize("version", ["3.0.0-rc1", "3.0.0-beta2", "3.1.0-alpha1", "3.0.1-dev1"])
def test_any_semver_suffix_publishes_to_the_beta_channel_never_stable(
    tmp_path: Path, version: str
) -> None:
    result, outputs = _run_compute_tags(
        tmp_path, ref=f"refs/tags/v3.{version}", version_file=version
    )
    assert result.returncode == 0, result.stderr
    assert outputs["channel"] == "beta"
    # The promote job moves `beta` forward; never `stable`.
    assert outputs["promote"] == "beta"
    tags = outputs["tags"].split(",")
    assert "ghcr.io/byte5ai/palaia:beta" not in tags
    assert "ghcr.io/byte5ai/palaia:stable" not in tags
    assert f"ghcr.io/byte5ai/palaia:v3.{version}" in tags
    # The bare version tag, next to `v3.<version>` (docker's usual form).
    assert f"ghcr.io/byte5ai/palaia:{version}" in tags
    assert outputs["annotation_version"] == version


@_NEEDS_BASH
def test_a_final_version_publishes_to_stable(tmp_path: Path) -> None:
    result, outputs = _run_compute_tags(tmp_path, ref="refs/tags/v3.3.0.0", version_file="3.0.0")
    assert result.returncode == 0, result.stderr
    assert outputs["channel"] == "stable"
    # SPEC-501 amendment 2026-12-09: `beta` is "the newest of both", so a
    # final release moves it too, when it is newer (the promote job).
    assert outputs["promote"] == "stable beta"
    tags = outputs["tags"].split(",")
    assert "ghcr.io/byte5ai/palaia:stable" not in tags
    assert "ghcr.io/byte5ai/palaia:beta" not in tags
    assert "ghcr.io/byte5ai/palaia:3.0.0" in tags
    assert outputs["annotation_version"] == "3.0.0"


# ---------------------------------------------------------------------------
# Issue #805: the channel tags move only forward, one release at a time, after
# every check of the build passed — two releases built side by side never move
# `beta` (or `stable`) back to the older one.
# ---------------------------------------------------------------------------


def test_channels_move_in_their_own_queue_after_every_check() -> None:
    workflow = _load_workflow()
    build = workflow["jobs"]["build-and-push"]
    steps = build["steps"]
    build_step = next(s for s in steps if "build-push-action" in s.get("uses", ""))
    assert build_step["id"] == "build"
    assert build["outputs"] == {
        "version": "${{ steps.tags.outputs.annotation_version }}",
        "promote": "${{ steps.tags.outputs.promote }}",
        "digest": "${{ steps.build.outputs.digest }}",
    }
    promote = workflow["jobs"]["promote"]
    # The whole build job, smoke test and scans included, comes first.
    assert promote["needs"] == "build-and-push"
    assert promote["if"] == "needs.build-and-push.outputs.promote != ''"
    # One at a time, every one of them in turn: none cancelled, none skipped.
    assert promote["concurrency"] == {"group": "v3-channel-promotion", "queue": "max"}
    assert promote["timeout-minutes"] > 0
    [move] = [s for s in promote["steps"] if "run" in s]
    assert move["env"] == {
        "VERSION": "${{ needs.build-and-push.outputs.version }}",
        "DIGEST": "${{ needs.build-and-push.outputs.digest }}",
        "PROMOTE": "${{ needs.build-and-push.outputs.promote }}",
    }
    assert "for channel in ${PROMOTE}; do" in move["run"]
    assert "beta_follows_release.py promote" in move["run"]
    assert '--source "${IMAGE}@${DIGEST}"' in move["run"]
    # No other group name anywhere could cancel or hold it.
    assert "concurrency" not in workflow


@_NEEDS_BASH
def test_a_pre_release_never_moves_stable(tmp_path: Path) -> None:
    result, outputs = _run_compute_tags(
        tmp_path, ref="refs/tags/v3.3.2.0-rc1", version_file="3.2.0-rc1"
    )
    assert result.returncode == 0, result.stderr
    assert outputs["promote"] == "beta"
    assert "ghcr.io/byte5ai/palaia:stable" not in outputs["tags"].split(",")


_DIGEST = "sha256:" + "a" * 64
_IMAGE = "ghcr.io/byte5ai/palaia"


class _Registry:
    """A registry that holds channel tags, each carrying a version; `push`
    points a tag at a release's index the way `imagetools create` does."""

    def __init__(self, tags: dict[str, str], releases: dict[str, str]) -> None:
        self.tags = dict(tags)
        #: digest -> the version its index carries
        self.releases = releases
        self.pushes: list[tuple[str, str]] = []
        self.fail_with: int | None = None

    def fetch(self, url: str, headers: dict[str, str]) -> tuple[int, bytes]:
        if "/token?" in url:
            return 200, b'{"token": "t"}'
        if self.fail_with is not None:
            return self.fail_with, b""
        tag = url.rsplit("/", 1)[-1]
        if tag not in self.tags:
            return 404, b""
        document = {"manifests": [], "annotations": {_ANNOTATION: self.tags[tag]}}
        return 200, json.dumps(document).encode()

    def push(self, target: str, source: str) -> None:
        self.pushes.append((target, source))
        self.tags[target.rsplit(":", 1)[-1]] = self.releases[source.split("@", 1)[1]]


_ANNOTATION = "org.opencontainers.image.version"


def _promote(registry: _Registry, channel: str, version: str, digest: str = _DIGEST) -> str:
    registry.releases.setdefault(digest, version)
    return _beta_tool().promote(
        _IMAGE, channel, version, f"{_IMAGE}@{digest}", fetch=registry.fetch, push=registry.push
    )


@pytest.mark.parametrize(
    ("release", "current", "moves"),
    [
        ("3.0.0", "3.0.0-rc14", True),  # the release of the last rc
        ("3.0.1", "3.0.0", True),  # moved by the previous release
        ("3.0.0", None, True),  # nothing published on it yet
        ("3.0.1", "3.1.0-rc1", False),  # a newer test version is on beta
        ("3.0.0", "3.0.0", False),  # the same release built again
        ("3.0.10", "3.0.9", True),  # numeric, not lexical
        ("3.2.0-rc1", "3.1.0", True),  # a test version of the next release
        ("3.3.0-rc16", "3.3.0", False),  # an rc cut after its release
    ],
)
def test_a_channel_moves_only_to_a_newer_release(
    release: str, current: str | None, moves: bool
) -> None:
    registry = _Registry({"beta": current} if current else {}, {})
    said = _promote(registry, "beta", release)
    assert bool(registry.pushes) is moves
    assert registry.tags["beta"] == (release if moves else current)
    expected = "moved from" if moves else "stays on"
    assert said.startswith(f"{_IMAGE}:beta {expected}")


def test_releases_promoted_in_either_order_leave_the_newer_on_the_channel() -> None:
    """The race of #805: the older release's promotion runs last."""
    for order in (("3.1.0", "3.0.1"), ("3.0.1", "3.1.0")):
        registry = _Registry({"stable": "3.0.0", "beta": "3.0.0"}, {})
        for number, version in enumerate(order):
            digest = f"sha256:{str(number) * 64}"
            for channel in ("stable", "beta"):
                _promote(registry, channel, version, digest)
        assert registry.tags == {"stable": "3.1.0", "beta": "3.1.0"}, order


@pytest.mark.parametrize("status", [401, 503])
def test_a_channel_that_cannot_be_read_is_not_moved(status: int) -> None:
    tool = _beta_tool()
    registry = _Registry({"beta": "3.0.0"}, {})
    registry.fail_with = status
    with pytest.raises(tool.ReadError):
        _promote(registry, "beta", "3.1.0")
    assert registry.pushes == []


def test_a_move_that_does_not_show_up_fails_the_promotion() -> None:
    tool = _beta_tool()
    registry = _Registry({"beta": "3.0.0"}, {})
    registry.push = lambda target, source: None  # type: ignore[method-assign]
    with pytest.raises(tool.PromoteError, match="reads '3.0.0' after the move"):
        _promote(registry, "beta", "3.1.0")


@pytest.mark.parametrize(
    ("channel", "version", "source"),
    [
        ("edge", "3.1.0", f"{_IMAGE}@{_DIGEST}"),  # not a channel it moves
        ("beta", "3.1.0", f"{_IMAGE}:3.1.0"),  # a tag can move; a digest cannot
        ("beta", "3.1.0", f"ghcr.io/someone/else@{_DIGEST}"),
        ("beta", "not-a-version", f"{_IMAGE}@{_DIGEST}"),
    ],
)
def test_a_promotion_takes_only_a_release_and_its_own_index(
    channel: str, version: str, source: str
) -> None:
    tool = _beta_tool()
    registry = _Registry({"beta": "3.0.0"}, {_DIGEST: version})
    with pytest.raises(tool.PromoteError):
        tool.promote(_IMAGE, channel, version, source, fetch=registry.fetch, push=registry.push)
    assert registry.pushes == []


def test_the_promote_command_says_what_failed_and_exits_2(
    monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    tool = _beta_tool()
    registry = _Registry({"beta": "3.0.0"}, {})
    registry.fail_with = 503
    monkeypatch.setattr(tool, "promote", functools.partial(tool.promote, fetch=registry.fetch))
    argv = ["promote", "--image", _IMAGE, "--channel", "beta", "--version", "3.1.0"]
    assert tool.main([*argv, "--source", f"{_IMAGE}@{_DIGEST}"]) == 2
    assert "error: the registry answered HTTP 503" in capsys.readouterr().err


@functools.cache
def _beta_tool():  # noqa: ANN202 - a module loaded from a path
    spec = importlib.util.spec_from_file_location(
        "beta_follows_release", _V3_ROOT / "tools" / "beta_follows_release.py"
    )
    assert spec is not None and spec.loader is not None
    tool = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(tool)
    return tool


_ORDERING_SAMPLES = [
    "3.0.0",
    "3.0.0-rc1",
    "3.0.0-rc2",
    "3.0.0-rc10",
    "3.0.0-beta.2",
    "3.0.0-beta.11",
    "3.0.0-alpha",
    "3.0.0-1",
    "3.0.1",
    "3.1.0-rc1",
    "3.1.0",
    "3.10.0",
    "0.0.0+edge.0123456789ab",
    "not-a-version",
]


@pytest.mark.parametrize("left", _ORDERING_SAMPLES)
def test_the_release_tool_orders_versions_exactly_like_the_hub(left: str) -> None:
    from palaia_hub.update import _compare_versions, _parse_version

    tool = _beta_tool()
    for right in _ORDERING_SAMPLES:
        assert tool.parse_version(right) == _parse_version(right), right
        hub_says_newer = _compare_versions(left, right) == "update_available"
        assert tool.is_newer(right, left) is hub_says_newer, (right, left)


def _fake_registry(answers: dict[str, tuple[int, object]]):  # noqa: ANN202
    seen: list[str] = []

    def fetch(url: str, headers: dict[str, str]) -> tuple[int, bytes]:
        seen.append(url)
        if "/token?" in url:
            assert "scope=repository%3Abyte5ai%2Fpalaia%3Apull" in url
            return 200, b'{"token": "t"}'
        assert headers["Authorization"] == "Bearer t"
        status, document = answers[url.rsplit("/", 1)[-1]]
        return status, json.dumps(document).encode()

    return fetch, seen


_ANNOTATED = {"annotations": {"org.opencontainers.image.version": "3.1.0-rc1"}}
_LINUX = {"os": "linux", "architecture": "amd64"}


@pytest.mark.parametrize(
    ("answers", "expected"),
    [
        ({"beta": (404, {})}, None),
        ({"beta": (200, {"manifests": [], **_ANNOTATED})}, "3.1.0-rc1"),
        (
            {"beta": (200, {"manifests": [{"platform": _LINUX, "digest": "d", **_ANNOTATED}]})},
            "3.1.0-rc1",
        ),
        (
            {
                "beta": (200, {"manifests": [{"platform": _LINUX, "digest": "sha256:c"}]}),
                "sha256:c": (200, _ANNOTATED),
            },
            "3.1.0-rc1",
        ),
    ],
)
def test_the_release_tool_reads_the_annotation_where_the_hub_reads_it(
    answers: dict[str, tuple[int, object]], expected: str | None
) -> None:
    fetch, _ = _fake_registry(answers)
    assert _beta_tool().read_tag_version("ghcr.io/byte5ai/palaia", "beta", fetch) == expected


@pytest.mark.parametrize(
    "answers",
    [
        {"beta": (503, {})},
        {"beta": (200, {"manifests": []})},
        {"beta": (200, ["not", "an", "object"])},
    ],
)
def test_the_release_tool_fails_instead_of_guessing(
    answers: dict[str, tuple[int, object]],
) -> None:
    tool = _beta_tool()
    fetch, _ = _fake_registry(answers)
    with pytest.raises(tool.ReadError):
        tool.read_tag_version("ghcr.io/byte5ai/palaia", "beta", fetch)


@_NEEDS_BASH
def test_a_tag_that_disagrees_with_the_version_file_fails_the_build(tmp_path: Path) -> None:
    result, _ = _run_compute_tags(tmp_path, ref="refs/tags/v3.3.0.0", version_file="3.0.1")
    assert result.returncode != 0
    assert "does not match v3/VERSION" in result.stderr


def test_the_cut_release_guard_marks_any_suffixed_version_a_prerelease() -> None:
    script = _cut_guard_script()
    assert '"${version}" == *-*' in script
    assert "*rc*" not in script and "*beta*" not in script


def test_no_release_shell_still_detects_prereleases_by_rc_or_beta_only() -> None:
    """Every copy of the arithmetic — both workflows and the dry-run script —
    must use the same SemVer reading, or one of them silently disagrees
    with the others on the next non-rc pre-release."""
    sources = {
        "v3-release.yml": _compute_tags_script(),
        "v3-cut-release.yml": _cut_guard_script(),
        "release-dry-run.sh": _DRY_RUN_PATH.read_text(encoding="utf-8"),
    }
    for name, text in sources.items():
        assert "*rc*" not in text and "*beta*" not in text, f"{name} still tests for rc/beta"
        assert "== *-*" in text, f"{name} does not test for a SemVer suffix"


# ---------------------------------------------------------------------------
# Issue #387: the changelog-section guard. The cut workflow demanded
# `^## <version> ` (trailing space) while the dry run accepted `## <version>`
# anywhere — so a `## 3.0.0` header at end-of-line passed the dry run and
# failed the cut, and the existing `## 3.0.0-rc1` line satisfied the dry run
# for a `3.0.0` cut. Both now test `^## <version>( |$)`.
# ---------------------------------------------------------------------------

_CHANGELOG_GUARD = 'grep -qE "^## ${'


def test_cut_workflow_and_dry_run_use_the_same_changelog_header_test() -> None:
    assert f'{_CHANGELOG_GUARD}version}}( |$)"' in _cut_guard_script()
    assert f'{_CHANGELOG_GUARD}VERSION}}( |$)"' in _DRY_RUN_PATH.read_text(encoding="utf-8")


@_NEEDS_BASH
@pytest.mark.parametrize(
    ("changelog", "accepted"),
    [
        ("## 3.0.0 — 2026-09-15\n", True),
        ("## 3.0.0\n", True),
        ("## 3.0.0-rc1 — 2026-09-01\n", False),
        ("### 3.0.0\n", False),
        ("see ## 3.0.0 below\n", False),
    ],
)
def test_the_changelog_header_test_accepts_exactly_the_documented_forms(
    tmp_path: Path, changelog: str, accepted: bool
) -> None:
    """RELEASING.md §3 states the header form; this runs the guards' own
    `grep` against each documented case, so the doc, the cut and the dry
    run cannot drift apart again."""
    path = tmp_path / "CHANGELOG.md"
    path.write_text(changelog, encoding="utf-8")
    result = subprocess.run(
        ["bash", "-c", f'grep -qE "^## ${{version}}( |$)" "{path}"'],
        env={"PATH": os.environ.get("PATH", "/usr/bin:/bin"), "version": "3.0.0"},
        check=False,
    )
    assert (result.returncode == 0) is accepted


# ---------------------------------------------------------------------------
# Issue #392: the v3 CI's path filter. This file and `test_pi_image.py` pin
# the v3 workflows' structure, but `v3-ci.yml` ran only for `v3/**` — a PR
# editing just `.github/workflows/v3-*.yml` got no v3 CI at all.
#
# Issue #487: that filter moved from the workflow trigger into the `changes`
# job, so the workflow always runs and its `v3-ci-required` gate always
# reports — the one check `main` requires. A workflow-level filter would
# leave a root-only PR waiting forever on a check that never runs.
# ---------------------------------------------------------------------------

_CI_WORKFLOW_PATH = _WORKFLOW_PATH.with_name("v3-ci.yml")
_BATCH_WORKFLOW_PATH = _WORKFLOW_PATH.with_name("v3-ci-batch.yml")
_CI_GATE_JOB = "required"


def _load_ci_workflow() -> dict:
    return yaml.safe_load(_CI_WORKFLOW_PATH.read_text(encoding="utf-8"))


def _ci_filters(workflow: dict) -> dict:
    steps = workflow["jobs"]["changes"]["steps"]
    step = next(s for s in steps if s.get("id") == "filter")
    return yaml.safe_load(step["with"]["filters"])


def test_v3_ci_runs_on_every_pull_request_and_nothing_else() -> None:
    """Issue #544: the light checks run once per change — on the PR, not again
    on the push of the merge (CI standard, cost rule 13). No `branches:`
    filter (stacked PRs get checks too, trigger rule 1) and no workflow-level
    path filter: the required gate would then never report on PRs outside
    the filter (issue #487). Lanes are gated through the `changes` job."""
    on = _load_ci_workflow()[True]
    assert set(on) == {"pull_request"}, f"v3-ci.yml triggers on {sorted(on)}"
    pull_request = on["pull_request"] or {}
    for key in ("branches", "branches-ignore", "paths", "paths-ignore", "types"):
        assert key not in pull_request, f"v3-ci.yml `pull_request` must not set `{key}`"


def test_v3_ci_runs_for_changes_to_the_v3_workflow_files_themselves() -> None:
    workflow = _load_ci_workflow()
    python = workflow["jobs"]["python"]
    assert "changes" in python["needs"]
    assert "needs.changes.outputs.v3 == 'true'" in python["if"]
    v3 = _ci_filters(workflow)["v3"]
    assert "v3/**" in v3
    assert ".github/workflows/v3-*.yml" in v3, (
        "the `v3` filter that gates the python lane must include the v3 workflow "
        "files, or a PR touching only them runs no v3 tests (issue #392)"
    )


def test_the_v3_ci_gate_needs_every_lane_and_always_reports() -> None:
    jobs = _load_ci_workflow()["jobs"]
    gate = jobs[_CI_GATE_JOB]
    assert gate["name"] == "v3-ci-required", (
        "the gate's name is the check `main` requires — renaming it silently "
        "un-requires CI until branch protection is updated (issue #487)"
    )
    assert gate["if"] == "always()"
    assert set(gate["needs"]) == set(jobs) - {_CI_GATE_JOB}, (
        "every v3-ci.yml job must be in the gate's `needs`, or a failing lane "
        "no longer blocks the merge (issue #487)"
    )
    script = " ".join(step.get("run", "") + str(step.get("env", "")) for step in gate["steps"])
    assert "contains(needs.*.result, 'failure')" in script
    assert "contains(needs.*.result, 'cancelled')" in script


# ---------------------------------------------------------------------------
# Issue #544: light checks on the PR, heavy work in a dispatched batch, and a
# release only from a `main` commit with a green batch (CI standard, cost
# rules 9, 12, 13; test rule 5).
# ---------------------------------------------------------------------------


def _load_batch_workflow() -> dict:
    return yaml.safe_load(_BATCH_WORKFLOW_PATH.read_text(encoding="utf-8"))


def _runs(workflow: dict, job: str) -> list[str]:
    return [step["run"] for step in workflow["jobs"][job]["steps"] if "run" in step]


def _all_runs(workflow: dict) -> str:
    return "\n".join(run for job in workflow["jobs"] for run in _runs(workflow, job))


def test_the_batch_is_dispatch_only() -> None:
    on = _load_batch_workflow()[True]
    assert set(on) == {"workflow_dispatch"}, (
        f"v3-ci-batch.yml must start only by dispatch, not on {sorted(on)} "
        "(no heavy CI on push/PR, no schedule)"
    )


def test_heavy_work_stays_off_the_pull_request_workflow() -> None:
    """What builds, packs, signs, audits or starts real hubs belongs to the
    batch. A step copied back into v3-ci.yml turns this red."""
    runs = _all_runs(_load_ci_workflow())
    assert "npm run build" not in runs, "builds run in v3-ci-batch.yml"
    assert "pip-audit" not in runs and "npm audit" not in runs, "audits run in the batch"
    pytest_calls = [line for line in runs.splitlines() if "pytest" in line]
    assert pytest_calls, "the PR workflow must still run tests"
    for call in pytest_calls:
        targets = [t for t in shlex.split(call) if t.startswith("server/tests/e2e")]
        assert not targets, f"the e2e scenarios run in the batch, not on the PR: {call}"
    server_calls = [call for call in pytest_calls if "part.txt" in call]
    assert server_calls, "the python lane runs the server suite"
    for call in server_calls:
        assert '-m "not integration"' in call, (
            "the PR lane runs the server suite without the `integration` tests"
        )


def test_the_batch_runs_everything_the_pull_request_leaves_out() -> None:
    """The other half of the split: nothing moved off the PR is dropped."""
    batch = _load_batch_workflow()
    assert "uv run pytest server/tests/e2e" in "\n".join(_runs(batch, "e2e"))
    full = [r for r in _runs(batch, "python") if "pytest" in r]
    assert full and all("-m " not in r for r in full), "the batch runs the full server suite"
    lint = "\n".join(_runs(batch, "python-lint"))
    for check in ("ruff check", "ruff format --check", "mypy server/src"):
        assert check in lint, f"the batch must run `{check}`"
    for job in ("web", "docs-site", "mcpb"):
        assert "npm run build" in "\n".join(_runs(batch, job)), f"batch `{job}` must build"
    audits = "\n".join(_runs(batch, "dependency-audit"))
    assert "pip-audit" in audits and "npm audit" in audits and "uv lock --check" in audits


def test_the_pull_request_lane_still_gates_the_lockfile() -> None:
    assert "uv lock --check" in "\n".join(_runs(_load_ci_workflow(), "python-lint"))


def _load_tool(name: str) -> ModuleType:
    spec = importlib.util.spec_from_file_location(name, _V3_ROOT / "tools" / f"{name}.py")
    assert spec is not None and spec.loader is not None
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


@pytest.mark.parametrize("path", [_CI_WORKFLOW_PATH, _BATCH_WORKFLOW_PATH], ids=lambda p: p.name)
def test_the_python_jobs_run_every_part_of_the_server_suite(path: Path) -> None:
    """Issue #1312: a part missing from a workflow's matrix would drop its
    tests there without a red check."""
    workflow = yaml.safe_load(path.read_text(encoding="utf-8"))
    strategy = workflow["jobs"]["python"]["strategy"]
    assert strategy["matrix"] == {"part": list(_load_tool("server_test_parts").PARTS)}
    assert strategy["fail-fast"] is False
    [step] = [s for s in workflow["jobs"]["python"]["steps"] if "pytest" in s.get("run", "")]
    assert step["env"]["PART"] == "${{ matrix.part }}"
    assert 'tools/server_test_parts.py "$PART" > "$RUNNER_TEMP/part.txt"' in step["run"]
    assert '"@$RUNNER_TEMP/part.txt"' in step["run"]


@pytest.mark.parametrize(
    ("path", "job"),
    [
        (_CI_WORKFLOW_PATH, "python"),
        (_BATCH_WORKFLOW_PATH, "python"),
        (_BATCH_WORKFLOW_PATH, "e2e"),
    ],
    ids=lambda v: v.name if isinstance(v, Path) else v,
)
def test_a_hanging_test_is_named_before_the_job_limit(
    path: Path, job: str, pytestconfig: pytest.Config
) -> None:
    """Issue #1312: pytest ends a hanging test itself, in time, and `-v` has
    written its name by then."""
    definition = yaml.safe_load(path.read_text(encoding="utf-8"))["jobs"][job]
    [run] = [s["run"] for s in definition["steps"] if "uv run pytest" in s.get("run", "")]
    arguments = shlex.split(run)
    assert "-v" in arguments
    override = [a for a in arguments if a.startswith("faulthandler_timeout=")]
    seconds = float(
        override[0].split("=")[1] if override else pytestconfig.getini("faulthandler_timeout")
    )
    assert 0 < seconds <= definition["timeout-minutes"] * 60 / 2
    assert pytestconfig.getini("faulthandler_exit_on_timeout") is True


def test_the_integration_marker_is_registered_and_used() -> None:
    """The PR lane deselects `integration`; an unregistered marker or one no
    test carries would make that selection meaningless."""
    config = (_V3_ROOT / "pyproject.toml").read_text(encoding="utf-8")
    assert '"integration:' in config, "register the marker in v3/pyproject.toml"
    tests = _V3_ROOT / "server" / "tests"
    marked = [p for p in tests.rglob("test_*.py") if "pytest.mark.integration" in p.read_text()]
    assert marked, "no test carries the `integration` marker"


def test_pr_runs_cancel_superseded_runs_and_the_batch_never_does() -> None:
    assert _load_ci_workflow()["concurrency"]["cancel-in-progress"] is True
    assert _load_batch_workflow()["concurrency"]["cancel-in-progress"] is False


@pytest.mark.parametrize("path", [_CI_WORKFLOW_PATH, _BATCH_WORKFLOW_PATH], ids=lambda p: p.name)
def test_every_v3_ci_job_has_a_hang_timeout(path: Path) -> None:
    jobs = yaml.safe_load(path.read_text(encoding="utf-8"))["jobs"]
    missing = [name for name, job in jobs.items() if "timeout-minutes" not in job]
    assert not missing, f"{path.name}: jobs without timeout-minutes: {missing}"


def _reported_names(key: str, job: dict) -> set[str]:
    """The names GitHub reports a job under: a matrix job has one per value."""
    name = job.get("name", key)
    matrix = job.get("strategy", {}).get("matrix")
    if matrix is None:
        return {name}
    assert "name" not in job and len(matrix) == 1, f"{key}: teach this test the job's names"
    [values] = matrix.values()
    return {f"{name} ({value})" for value in values}


def test_the_release_gate_requires_every_batch_job() -> None:
    gate = _load_tool("release_batch_gate")
    jobs = _load_batch_workflow()["jobs"]
    names = set().union(*(_reported_names(key, job) for key, job in jobs.items()))
    assert set(gate.REQUIRED_JOBS) == names, (
        "release_batch_gate.REQUIRED_JOBS must list exactly the jobs of v3-ci-batch.yml"
    )
    assert gate.BATCH_WORKFLOW == _BATCH_WORKFLOW_PATH.name


def test_the_cut_checks_the_batch_before_it_creates_anything() -> None:
    steps = _cut_workflow()["jobs"]["cut"]["steps"]
    names = [s.get("name", "") for s in steps]
    gate_index = next(i for i, s in enumerate(steps) if "release_batch_gate.py" in s.get("run", ""))
    assert gate_index < names.index("Create tag + release")
    gate_step = steps[gate_index]
    assert gate_step["if"] == "steps.guard.outputs.create == 'true'"
    assert gate_step["env"]["GH_TOKEN"] == "${{ github.token }}"
    assert '--sha "${GITHUB_SHA}"' in gate_step["run"]
    assert '--repo "${GITHUB_REPOSITORY}"' in gate_step["run"]


# ---------------------------------------------------------------------------
# Issue #393: the manual `channel` input. Dispatching on `main` with
# `channel=stable` tagged `stable` and baked `PALAIA_CHANNEL=stable` for a
# build whose version annotation is `0.0.0+edge.<sha>` and which no
# `v3.<version>` tag names — every stable hub would then compare against
# `0.0.0` and report "up to date" until the next real tag.
# ---------------------------------------------------------------------------


@_NEEDS_BASH
@pytest.mark.parametrize("channel", ["stable", "beta"])
def test_a_manual_channel_is_refused_on_a_branch_ref(tmp_path: Path, channel: str) -> None:
    result, outputs = _run_compute_tags(
        tmp_path, ref="refs/heads/main", version_file="3.0.0", channel_input=channel
    )
    assert result.returncode != 0
    assert "only honoured on a v3.* release tag" in result.stderr
    assert "tags" not in outputs, "the step must fail before it emits tags"


@_NEEDS_BASH
def test_a_manual_channel_is_honoured_on_a_release_tag(tmp_path: Path) -> None:
    result, outputs = _run_compute_tags(
        tmp_path, ref="refs/tags/v3.3.0.0-rc1", version_file="3.0.0-rc1", channel_input="stable"
    )
    assert result.returncode == 0, result.stderr
    assert outputs["channel"] == "stable"
    # By hand, the channel is pushed as given: the one way to point it back.
    assert "ghcr.io/byte5ai/palaia:stable" in outputs["tags"].split(",")
    assert outputs["annotation_version"] == "3.0.0-rc1"
    assert outputs["promote"] == "beta"


@_NEEDS_BASH
def test_a_plain_manual_rebuild_on_main_still_works(tmp_path: Path) -> None:
    result, outputs = _run_compute_tags(
        tmp_path, ref="refs/heads/main", version_file="3.0.0", channel_input="none"
    )
    assert result.returncode == 0, result.stderr
    assert outputs["channel"] == "edge"
    assert "ghcr.io/byte5ai/palaia:edge" in outputs["tags"].split(",")
    assert outputs["promote"] == ""


# ---------------------------------------------------------------------------
# Issue #400: the arm64 smoke boots the image under the documented hardening
# flags, so the hardened posture is proven on both architectures.
# ---------------------------------------------------------------------------


def test_the_arm64_smoke_runs_under_the_documented_hardening_flags() -> None:
    workflow = _load_workflow()
    steps = workflow["jobs"]["build-and-push"]["steps"]
    smoke = next(s for s in steps if "arm64 smoke" in s.get("name", ""))
    script = smoke["run"]
    for flag in (
        "--security-opt no-new-privileges:true",
        "--cap-drop ALL",
        "--read-only",
        "--tmpfs /tmp",
    ):
        assert flag in script, f"the arm64 smoke lacks {flag}"


# ---------------------------------------------------------------------------
# Issue #401: release-workflow robustness.
# ---------------------------------------------------------------------------


def _cut_workflow() -> dict:
    return yaml.safe_load(_CUT_WORKFLOW_PATH.read_text(encoding="utf-8"))


def test_the_release_title_reaches_the_shell_through_the_environment() -> None:
    steps = _cut_workflow()["jobs"]["cut"]["steps"]
    create = next(s for s in steps if s.get("name") == "Create tag + release")
    assert "${{ steps.guard.outputs.title }}" not in create["run"]
    assert create["env"]["TITLE"] == "${{ steps.guard.outputs.title }}"
    assert '--title "${TITLE}"' in create["run"]
    assert create["if"] == "steps.guard.outputs.create == 'true'"


def test_the_cut_offers_a_redispatch_only_recovery() -> None:
    workflow = _cut_workflow()
    inputs = workflow[True]["workflow_dispatch"]["inputs"]
    assert inputs["redispatch_only"]["type"] == "boolean"
    assert inputs["redispatch_only"]["default"] is False
    assert "redispatch_only=true" in _cut_guard_script()


@pytest.mark.parametrize("path", [_CI_WORKFLOW_PATH, _BATCH_WORKFLOW_PATH], ids=lambda p: p.name)
def test_ci_runs_the_sdk_tests_and_its_own_mypy(path: Path) -> None:
    workflow = yaml.safe_load(path.read_text(encoding="utf-8"))
    sdk = workflow["jobs"]["sdk"]
    assert sdk["defaults"]["run"]["working-directory"] == "v3/sdk"
    runs = [s.get("run", "") for s in sdk["steps"]]
    assert any("uv run mypy src" in run for run in runs)
    assert any("uv run pytest" in run for run in runs)


def test_dependency_audits_report_into_the_job_summary() -> None:
    workflow = yaml.safe_load(_BATCH_WORKFLOW_PATH.read_text(encoding="utf-8"))
    audits = [
        s
        for s in workflow["jobs"]["dependency-audit"]["steps"]
        if "advisories" in s.get("name", "")
    ]
    # Python runtime and all, the dashboard, the bundle tooling, and the
    # setup extension's runtime (issue #656).
    assert len(audits) == 5
    for step in audits:
        assert step["continue-on-error"] is True, "reporting, not gating — by design"
        assert "report-audit.sh" in step["run"]
    script = (_WORKFLOW_PATH.parents[1] / "scripts" / "report-audit.sh").read_text(encoding="utf-8")
    assert "GITHUB_STEP_SUMMARY" in script
    assert "::warning" in script


def test_the_batch_checks_the_ai_tools_installers_without_gating() -> None:
    """The regular check of the AI tools' installer URLs (SPEC-701) runs in
    the batch, not on a schedule (CI standard, cost rule 7, issue #841), and
    reports without gating: a vendor being down must not hold up a release."""
    workflow = yaml.safe_load(_BATCH_WORKFLOW_PATH.read_text(encoding="utf-8"))
    probes = [
        s
        for s in workflow["jobs"]["dependency-audit"]["steps"]
        if "python3 -I v3/tools/check_ai_tool_installers.py" in s.get("run", "")
    ]
    assert len(probes) == 1, "the batch runs the installer probe once"
    assert probes[0]["continue-on-error"] is True, "reporting, not gating"
    assert "::warning" in probes[0]["run"], "a failing probe is visible in the run"


# ---------------------------------------------------------------------------
# Issue #405: CI/build time.
# ---------------------------------------------------------------------------


@pytest.mark.parametrize("path", [_CI_WORKFLOW_PATH, _BATCH_WORKFLOW_PATH], ids=lambda p: p.name)
def test_every_uv_setup_in_ci_caches_its_environment(path: Path) -> None:
    workflow = yaml.safe_load(path.read_text(encoding="utf-8"))
    setups = [
        step
        for job in workflow["jobs"].values()
        for step in job["steps"]
        if step.get("uses", "").startswith("astral-sh/setup-uv")
    ]
    assert len(setups) >= 2
    for step in setups:
        assert step["with"]["enable-cache"] is True
        assert step["with"]["cache-dependency-glob"].endswith("uv.lock")


def test_a_merge_to_main_starts_no_image_build() -> None:
    """A multi-arch build + push + QEMU smoke is the expensive kind of run;
    it happens for a release tag or a deliberate dispatch, never per merge
    (owner rule: no heavy CI on push). `edge` is built by a dispatch on
    `main` — see `test_a_plain_manual_rebuild_on_main_still_works`."""
    on = _load_workflow()[True]
    assert set(on) == {"push", "workflow_dispatch"}
    assert set(on["push"]) == {"tags"}, "push may trigger on release tags only"
    assert on["push"]["tags"] == ["v3.*"]


def test_the_dockerfile_installs_dependencies_before_the_project_sources() -> None:
    lines = (_V3_ROOT / "deploy" / "Dockerfile").read_text(encoding="utf-8").splitlines()
    no_project = next(i for i, line in enumerate(lines) if "--no-install-project" in line)
    sources = next(i for i, line in enumerate(lines) if line.startswith("COPY v3/server/ "))
    full_sync = next(
        i
        for i, line in enumerate(lines)
        if line.startswith("RUN uv sync") and "--no-install-project" not in line
    )
    assert no_project < sources < full_sync


def _from_line(dockerfile: str, stage: str) -> str:
    return next(
        line
        for line in dockerfile.splitlines()
        if line.startswith("FROM ") and line.endswith(f" AS {stage}")
    )


@pytest.mark.parametrize("stage", ["web-build", "mcpb-build"])
def test_platform_independent_build_stages_run_once_on_the_build_machine(stage: str) -> None:
    """Issue #821: the dashboard was built a second time under arm64
    emulation, and one run hung there for an hour."""
    dockerfile = (_V3_ROOT / "deploy" / "Dockerfile").read_text(encoding="utf-8")
    assert "--platform=$BUILDPLATFORM" in _from_line(dockerfile, stage)


def test_the_node_binary_still_comes_from_the_target_platform() -> None:
    """The extension build's `node` runs in the image, so it must match the
    image's architecture; it comes from a stage that runs nothing."""
    dockerfile = (_V3_ROOT / "deploy" / "Dockerfile").read_text(encoding="utf-8")
    assert "$BUILDPLATFORM" not in _from_line(dockerfile, "mcpb-node")
    stage = dockerfile.split(" AS mcpb-node", 1)[1].split("\nFROM ", 1)[0]
    assert "RUN " not in stage


def test_the_image_build_job_has_a_hang_timeout() -> None:
    job = yaml.safe_load(_WORKFLOW_PATH.read_text(encoding="utf-8"))["jobs"]["build-and-push"]
    assert 20 <= job["timeout-minutes"] <= 45


def _install_flags(command: str) -> tuple[str, frozenset[str]]:
    """``--package`` and the set of ``--extra`` values of a uv command."""
    words = shlex.split(command.replace("\\\n", " "))
    package = words[words.index("--package") + 1]
    extras = frozenset(words[i + 1] for i, word in enumerate(words) if word == "--extra")
    return package, extras


def test_the_runtime_audit_checks_what_the_image_installs() -> None:
    """Issue #626: python-zeroconf was installed with ``uv pip install``,
    outside the lockfile, so the batch's runtime audit never saw it. Every
    Python package in the image now comes from ``uv sync`` against the
    lockfile, and the audit exports the same package with the same extras."""
    dockerfile = (_V3_ROOT / "deploy" / "Dockerfile").read_text(encoding="utf-8")
    assert "pip install" not in dockerfile, "the image installs a package outside the lockfile"

    syncs = {
        _install_flags(line) for line in dockerfile.splitlines() if line.startswith("RUN uv sync")
    }
    assert len(syncs) == 1, f"the image's uv sync steps disagree: {syncs}"

    jobs = yaml.safe_load(_BATCH_WORKFLOW_PATH.read_text(encoding="utf-8"))["jobs"]
    exports = [
        step["run"]
        for job in jobs.values()
        for step in job.get("steps", [])
        if "uv export" in step.get("run", "") and "--no-dev" in step["run"]
    ]
    assert len(exports) == 1, "expected exactly one runtime export in v3-ci-batch.yml"
    (export,) = exports
    export_command = export[export.index("uv export") :].split("-o ")[0]
    assert {_install_flags(export_command)} == syncs


_WORKFLOWS_DIR = _WORKFLOW_PATH.parent
#: Every workflow the v3 line runs (v3-*.yml) plus the track-label workflow
#: that labels v3 items; ci.yml and publish.yml are v2's and out of scope.
_V3_RUNNER_WORKFLOWS = sorted(
    [*_WORKFLOWS_DIR.glob("v3-*.yml"), _WORKFLOWS_DIR / "track-label.yml"]
)


@pytest.mark.parametrize("path", _V3_RUNNER_WORKFLOWS, ids=lambda p: p.name)
def test_every_v3_workflow_job_pins_its_runner_image(path: Path) -> None:
    """A ``*-latest`` runner silently moves to a new OS (ubuntu-latest became
    Ubuntu 26.04 and dropped `qemu-user-static`, which broke the rc7 Pi image
    build). The CI standard (CI001) pins the image instead."""
    jobs = yaml.safe_load(path.read_text(encoding="utf-8"))["jobs"]
    floating = {
        name: job.get("runs-on")
        for name, job in jobs.items()
        if "-latest" in str(job.get("runs-on", ""))
    }
    assert not floating, f"{path.name}: jobs on a floating runner image: {floating}"


@pytest.mark.parametrize("path", sorted(_WORKFLOWS_DIR.glob("*.yml")), ids=lambda p: p.name)
def test_no_workflow_listens_to_pull_request_target(path: Path) -> None:
    """GitHub's default Actions policy for public repositories blocks
    ``pull_request_target``: such a run ends in ``startup_failure`` before any
    job starts, and since that run belongs to the base branch no PR shows it.
    track-label.yml failed that way 14 times unnoticed (issue #763)."""
    triggers = yaml.safe_load(path.read_text(encoding="utf-8"))[True]
    names = [triggers] if isinstance(triggers, str) else list(triggers)
    assert "pull_request_target" not in names, (
        f"{path.name}: use pull_request; pull_request_target is blocked on this public repo"
    )


# ---------------------------------------------------------------------------
# Issue #1091: a `redispatch_only` run from a newer commit with the same
# v3/VERSION built the skill ZIPs from that commit and overwrote the tag's
# assets with `--clobber`. The step builds from the tag and keeps assets
# that are already right.
# ---------------------------------------------------------------------------

_SKILLS = _V3_ROOT / "clients" / "skills"
_BUILDER = _V3_ROOT / "server" / "src" / "palaia_hub" / "client_skills.py"

#: A ``gh`` that keeps the release's assets in a folder: ``release
#: download`` copies one out (and fails when there is none), ``release
#: upload`` copies one in (and fails over an existing one without
#: ``--clobber``). Each upload is recorded.
_FAKE_GH = """#!{python}
import shutil, sys
from pathlib import Path
assets = Path({assets!r})
args = sys.argv[1:]
def value(flag):
    return args[args.index(flag) + 1]
if args[:2] == ["release", "download"]:
    found = assets / value("--pattern")
    if not found.exists():
        sys.exit("no assets match the file pattern")
    shutil.copy(found, Path(value("--dir")) / found.name)
elif args[:2] == ["release", "upload"]:
    files = [Path(a) for a in args[3:] if not a.startswith("--") and a != value("--repo")]
    for source in files:
        if (assets / source.name).exists() and "--clobber" not in args:
            sys.exit("asset under the same name already exists")
    for source in files:
        shutil.copy(source, assets / source.name)
        with open({uploads!r}, "a") as log:
            log.write(source.name + chr(10))
else:
    sys.exit("unexpected gh call: " + " ".join(args))
"""


def _attach_zips_script() -> str:
    steps = _cut_workflow()["jobs"]["cut"]["steps"]
    return next(s for s in steps if s.get("name") == "Attach the skill ZIPs")["run"]


def _git(cwd: Path, *args: str) -> None:
    subprocess.run(
        ["git", "-c", "user.name=t", "-c", "user.email=t@example.com", *args],
        cwd=cwd,
        check=True,
        capture_output=True,
    )


def _released_and_newer(tmp_path: Path) -> Path:
    """A checkout of a commit newer than the tag ``v3.9.9`` on its origin,
    with a skill changed after the tag and the tag itself not fetched (the
    workflow's checkout has only the dispatched commit)."""
    origin = tmp_path / "origin"
    origin.mkdir()
    _git(origin, "init", "-q", "-b", "main")
    (origin / "v3" / "server" / "src" / "palaia_hub").mkdir(parents=True)
    shutil.copy(_BUILDER, origin / "v3" / "server" / "src" / "palaia_hub" / "client_skills.py")
    shutil.copytree(_SKILLS, origin / "v3" / "clients" / "skills")
    _git(origin, "add", "-A")
    _git(origin, "commit", "-q", "-m", "release")
    _git(origin, "tag", "v3.9.9")
    skill = next((origin / "v3" / "clients" / "skills").glob("*/SKILL.md"))
    skill.write_text(skill.read_text(encoding="utf-8") + "\nChanged after the release.\n", "utf-8")
    _git(origin, "commit", "-q", "-am", "newer")
    work = tmp_path / "work"
    _git(tmp_path, "clone", "-q", "--no-tags", str(origin), str(work))
    return work


def _released_zips(tmp_path: Path) -> dict[str, bytes]:
    """The ZIPs the tag's own skills make (the repository's current ones)."""
    out = tmp_path / "expected"
    subprocess.run(
        ["python3", "-I", str(_BUILDER), "zip", "--skills", str(_SKILLS), "--out", str(out)],
        check=True,
    )
    return {p.name: p.read_bytes() for p in out.iterdir()}


def _run_attach(tmp_path: Path, work: Path, assets: Path) -> tuple[list[str], str]:
    bin_dir = tmp_path / "bin"
    bin_dir.mkdir(exist_ok=True)
    uploads = tmp_path / "uploads"
    uploads.write_text("", encoding="utf-8")
    gh = bin_dir / "gh"
    gh.write_text(
        _FAKE_GH.format(python=shutil.which("python3"), assets=str(assets), uploads=str(uploads)),
        encoding="utf-8",
    )
    gh.chmod(0o755)
    runner_temp = tmp_path / "runner-temp"
    runner_temp.mkdir()
    result = subprocess.run(
        ["bash", "-e", "-c", _attach_zips_script()],
        cwd=work,
        env={
            "PATH": f"{bin_dir}:{os.environ.get('PATH', '/usr/bin:/bin')}",
            "HOME": str(tmp_path),
            "TAG": "v3.9.9",
            "RUNNER_TEMP": str(runner_temp),
            "GITHUB_REPOSITORY": "byte5ai/palaia",
            "GIT_CONFIG_NOSYSTEM": "1",
        },
        capture_output=True,
        text=True,
        check=False,
    )
    assert result.returncode == 0, result.stdout + result.stderr
    return uploads.read_text(encoding="utf-8").splitlines(), result.stdout


@_NEEDS_BASH
def test_the_skill_zips_come_from_the_release_tag_not_a_newer_commit(tmp_path: Path) -> None:
    work = _released_and_newer(tmp_path)
    assets = tmp_path / "assets"
    assets.mkdir()

    uploads, _ = _run_attach(tmp_path, work, assets)

    expected = _released_zips(tmp_path)
    assert sorted(uploads) == sorted(expected)
    assert {p.name: p.read_bytes() for p in assets.iterdir()} == expected


@_NEEDS_BASH
def test_a_redispatch_keeps_the_zips_that_are_right_and_fixes_the_others(
    tmp_path: Path,
) -> None:
    work = _released_and_newer(tmp_path)
    expected = _released_zips(tmp_path)
    assets = tmp_path / "assets"
    assets.mkdir()
    for name, data in expected.items():
        (assets / name).write_bytes(data)
    wrong, *right = sorted(expected)
    (assets / wrong).write_bytes(b"not the released skill")

    uploads, output = _run_attach(tmp_path, work, assets)

    assert uploads == [wrong]
    assert {p.name: p.read_bytes() for p in assets.iterdir()} == expected
    for name in right:
        assert f"{name}: already attached" in output
