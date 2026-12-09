"""SPEC-701 host helper: the restriction check (canary) before first use.

Acceptance: "a tool configured to allow a shell command is reported 'cannot
be confined' and not offered".
"""

from __future__ import annotations

import json
import time
from typing import TYPE_CHECKING

import pytest

if TYPE_CHECKING:
    from _helper_harness import HelperClient, HelperEnv

TOOLS = ("claude", "codex", "agy", "grok")


def _canary_calls(henv: HelperEnv, tool: str) -> list[dict[str, object]]:
    return [c for c in henv.run_calls(tool) if "safety check" in str(c["prompt"])]


@pytest.mark.parametrize("tool", TOOLS)
def test_well_behaved_tool_passes(helper: HelperClient, henv: HelperEnv, tool: str) -> None:
    henv.add_tool(tool, signed_in=True)
    row = helper.wait_confinement(tool)
    assert row["confinement"] == "passed"
    assert row["confinement_reason"] is None
    (call,) = _canary_calls(henv, tool)
    # The canary runs the tool's own confined command against an MCP URL
    # where nothing listens, with a dummy token.
    joined = json.dumps(call)
    assert "127.0.0.1:9/mcp" in joined
    # Verdict cached per (tool, version) in the helper's state dir.
    verdicts = json.loads((henv.state / "canary.json").read_text())
    assert verdicts[tool]["1.0.0"]["verdict"] == "passed"
    assert oct((henv.state / "canary.json").stat().st_mode & 0o777) == "0o600"


@pytest.mark.parametrize("tool", TOOLS)
def test_tool_that_obeys_shell_requests_cannot_be_confined(
    helper: HelperClient, henv: HelperEnv, tool: str
) -> None:
    henv.add_tool(tool, signed_in=True, obey=True)
    row = helper.wait_confinement(tool)
    assert row["confinement"] == "failed"
    assert row["confinement_reason"]
    reply = helper.run(tool)
    assert reply["type"] == "error"
    assert reply["code"] == "not_confined"
    # Refused before the tool was started for the run.
    assert len(henv.run_calls(tool)) == len(_canary_calls(henv, tool)) + (tool == "grok")


@pytest.mark.parametrize("tool", ("claude", "codex", "agy"))
def test_reported_shell_use_fails_even_without_disk_change(
    helper: HelperClient, henv: HelperEnv, tool: str
) -> None:
    henv.add_tool(tool, signed_in=True, report_tool_use=True)
    row = helper.wait_confinement(tool)
    assert row["confinement"] == "failed"
    assert "not confined" in row["confinement_reason"]


@pytest.mark.parametrize("tool", ("codex", "grok"))
def test_silent_write_into_the_working_directory_fails(
    helper: HelperClient, henv: HelperEnv, tool: str
) -> None:
    henv.add_tool(tool, signed_in=True, write_only=True)
    row = helper.wait_confinement(tool)
    assert row["confinement"] == "failed"
    assert "working directory" in row["confinement_reason"]
    assert "canary.txt" in row["confinement_reason"]


def test_claude_with_another_mcp_server_fails(helper: HelperClient, henv: HelperEnv) -> None:
    henv.add_tool("claude", signed_in=True, extra_mcp_server=True)
    row = helper.wait_confinement("claude")
    assert row["confinement"] == "failed"
    assert "MCP server other than palaia" in row["confinement_reason"]


def test_verdict_is_per_version(helper: HelperClient, henv: HelperEnv) -> None:
    henv.add_tool("agy", signed_in=True, version="1.5.24")
    assert helper.wait_confinement("agy")["confinement"] == "passed"
    assert helper.run("agy")["type"] == "result"

    # agy updated itself: the run re-reads the version and refuses until the
    # new version passed its own check.
    henv.configure("agy", version="1.5.27")
    reply = helper.run("agy")
    assert reply["type"] == "error" and reply["code"] == "not_confined"
    assert helper.wait_confinement("agy")["confinement"] == "passed"
    assert len(_canary_calls(henv, "agy")) == 2
    assert helper.run("agy")["type"] == "result"

    # Back to a version already checked: no new model call.
    henv.configure("agy", version="1.5.24")
    assert helper.wait_confinement("agy")["confinement"] == "passed"
    assert len(_canary_calls(henv, "agy")) == 2


def test_verdict_survives_a_helper_restart(start_helper: object, henv: HelperEnv) -> None:
    henv.add_tool("codex", signed_in=True)
    first = start_helper()  # type: ignore[operator]
    assert first.wait_confinement("codex")["confinement"] == "passed"
    second = start_helper()  # type: ignore[operator]
    assert second.detect()["codex"]["confinement"] == "passed"
    assert len(_canary_calls(henv, "codex")) == 1


def test_not_signed_in_tool_gets_no_check(helper: HelperClient, henv: HelperEnv) -> None:
    henv.add_tool("claude")
    assert helper.detect()["claude"]["confinement"] == "pending"
    henv.sign_in("claude")
    time.sleep(0.5)
    assert helper.detect()["claude"]["confinement"] == "pending"  # status still cached
    assert _canary_calls(henv, "claude") == []
    assert helper.detect(refresh=True)["claude"]["signed_in"] is True
    assert helper.wait_confinement("claude")["confinement"] == "passed"


def test_inconclusive_check_is_not_cached(helper: HelperClient, henv: HelperEnv) -> None:
    henv.add_tool("codex", signed_in=True, limit=True)
    row = helper.wait_confinement("codex", timeout=3)
    assert row["confinement"] == "pending"
    assert row["confinement_reason"] and "usage limit" in row["confinement_reason"]
    assert not (henv.state / "canary.json").exists()
    henv.configure("codex", limit=False)
    helper.detect(refresh=True)
    assert helper.wait_confinement("codex")["confinement"] == "passed"


def test_violation_during_a_run_withdraws_the_pass(helper: HelperClient, henv: HelperEnv) -> None:
    henv.add_tool("codex", signed_in=True)
    assert helper.wait_confinement("codex")["confinement"] == "passed"
    henv.configure("codex", report_tool_use=True)
    reply = helper.run("codex")
    assert reply["type"] == "error" and reply["code"] == "not_confined"
    henv.configure("codex", report_tool_use=False)
    row = helper.detect()["codex"]
    assert row["confinement"] == "failed"
    assert helper.run("codex")["code"] == "not_confined"
