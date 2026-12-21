"""SPEC-701 host helper: ``detect`` against fake tools."""

from __future__ import annotations

import time
from typing import TYPE_CHECKING, Any

import pytest
from _helper_harness import NO_ROUTES

if TYPE_CHECKING:
    from _helper_harness import HelperClient, HelperEnv

TOOLS = ("claude", "codex", "agy", "grok")


def test_nothing_installed(helper: HelperClient) -> None:
    rows = helper.detect()
    assert list(rows) == list(TOOLS)
    for tool, row in rows.items():
        assert row["found"] is False, tool
        assert row["path"] is None
        assert row["version"] is None
        assert row["signed_in"] is None
        assert row["plan"] is None
        assert row["confinement"] == "pending"
        assert isinstance(row["sign_in_hint"], str) and row["sign_in_hint"]
    assert {t: r["can_sign_out"] for t, r in rows.items()} == {
        "claude": True,
        "codex": True,
        "agy": False,
        "grok": True,
    }


def test_helper_facts(helper: HelperClient) -> None:
    (reply,) = helper.request({"op": "detect", "refresh": False, "route": NO_ROUTES})
    info = reply["helper"]
    assert set(info) == {
        "version",
        "user",
        "arch",
        "glibc",
        "mem_mb",
        "route_enforcement",
        "route_enforcement_reason",
    }
    assert info["mem_mb"] > 0
    assert info["arch"]


@pytest.mark.parametrize("tool", TOOLS)
def test_installed_but_signed_out(helper: HelperClient, henv: HelperEnv, tool: str) -> None:
    henv.add_tool(tool, version="2.5.1")
    row = helper.detect()[tool]
    assert row["found"] is True
    assert row["path"] == str(henv.bin / tool)
    assert row["version"] == "2.5.1"
    assert row["signed_in"] is False
    assert row["confinement"] == "pending"
    # Nobody signed in: no restriction check (no model call) is started;
    # Grok's status probe is the only run.
    time.sleep(0.5)
    prompts = [c["prompt"] for c in henv.run_calls(tool)]
    assert prompts == ([] if tool != "grok" else ["Reply with OK"])


@pytest.mark.parametrize("tool", TOOLS)
def test_signed_in(helper: HelperClient, henv: HelperEnv, tool: str) -> None:
    henv.add_tool(tool, signed_in=True)
    row = helper.detect()[tool]
    assert row["found"] is True
    assert row["signed_in"] is True
    assert row["plan"] == ("max" if tool == "claude" else None)


def test_claude_identity_never_leaves_the_helper(helper: HelperClient, henv: HelperEnv) -> None:
    henv.add_tool("claude", signed_in=True)
    conn = helper.connect()
    conn.send({"op": "detect", "refresh": True, "route": NO_ROUTES})
    conn.frames()
    for private in (b"someone@example.com", b"org-secret-1", b"Secret Org", b"max_20x"):
        assert private not in conn.raw


def test_not_a_regular_executable_is_not_found(helper: HelperClient, henv: HelperEnv) -> None:
    (henv.bin / "codex").mkdir()
    (henv.bin / "agy").write_text("#!/bin/sh\necho 1.0\n")  # not executable
    rows = helper.detect()
    assert rows["codex"]["found"] is False
    assert rows["agy"]["found"] is False


def test_tool_in_home_local_bin_is_found(helper: HelperClient, henv: HelperEnv) -> None:
    local = henv.home / ".local" / "bin"
    local.mkdir(parents=True)
    (local / "claude").symlink_to(henv.fake_dir / "claude")
    row = helper.detect()["claude"]
    assert row["found"] is True
    assert row["path"] == str(local / "claude")


def test_status_is_cached_until_refresh(helper: HelperClient, henv: HelperEnv) -> None:
    henv.add_tool("codex")
    assert helper.detect()["codex"]["signed_in"] is False
    henv.sign_in("codex")  # signed in behind the helper's back
    assert helper.detect()["codex"]["signed_in"] is False
    assert helper.detect(refresh=True)["codex"]["signed_in"] is True


def test_grok_probe_is_a_confined_run_cached_for_ten_minutes(
    helper: HelperClient, henv: HelperEnv
) -> None:
    henv.add_tool("grok", signed_in=True)
    assert helper.detect()["grok"]["signed_in"] is True
    assert helper.wait_confinement("grok")["confinement"] == "passed"

    def probes() -> int:
        return sum(1 for c in henv.run_calls("grok") if c["prompt"] == "Reply with OK")

    assert probes() == 1
    helper.detect()
    helper.detect()
    assert probes() == 1
    helper.detect(refresh=True)
    assert probes() == 2
    probe = next(c for c in henv.run_calls("grok") if c["prompt"] == "Reply with OK")
    assert "--sandbox" in probe["argv"] and "--max-turns" in probe["argv"]
    assert probe["env"]["GROK_HOME"] == str(henv.grok_home)


def test_signed_out_grok_probe(helper: HelperClient, henv: HelperEnv) -> None:
    henv.add_tool("grok")
    row = helper.detect()["grok"]
    assert row["signed_in"] is False
    assert row["confinement"] == "pending"


def test_a_grok_probe_that_times_out_leaves_the_sign_in_unknown(
    start_helper: Any, henv: HelperEnv
) -> None:
    """A probe that gets no answer in time says nothing about the sign-in
    (issue #808)."""
    helper = start_helper(PALAIA_TOOLS_RUN_LIMIT_SECONDS="2")
    henv.add_tool("grok", signed_in=True, sleep=30)
    row = helper.detect()["grok"]
    assert row["signed_in"] is None
    assert row["confinement"] == "pending"


def test_unreadable_version_cannot_be_confined(helper: HelperClient, henv: HelperEnv) -> None:
    henv.add_tool("codex", signed_in=True, version="unknown")
    row = helper.detect()["codex"]
    assert row["version"] is None
    assert row["confinement"] == "failed"
    assert "version" in row["confinement_reason"]
