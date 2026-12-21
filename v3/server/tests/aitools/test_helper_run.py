"""SPEC-701 host helper: ``run`` — the fixed confined command per tool.

Acceptance: "a run gets only palaia's MCP server and a token limited to its
profile"; the hub cannot pass flags or commands.
"""

from __future__ import annotations

import json
import time
from typing import TYPE_CHECKING, Any

import pytest

if TYPE_CHECKING:
    from _helper_harness import HelperClient, HelperEnv

TOOLS = ("claude", "codex", "agy", "grok")
SMUGGLED = "--dangerously-skip-permissions --yolo\n`touch /tmp/pwned` $(id) ; --tools Bash"


def _ready(helper: HelperClient, henv: HelperEnv, tool: str, **cfg: Any) -> None:
    henv.add_tool(tool, signed_in=True)
    assert helper.wait_confinement(tool)["confinement"] == "passed"
    if cfg:
        henv.configure(tool, **cfg)


def _last_run(henv: HelperEnv, tool: str) -> dict[str, Any]:
    return henv.run_calls(tool)[-1]


def _expected_argv(tool: str, call: dict[str, Any], henv: HelperEnv) -> list[str]:
    """The exact argv the helper must use; per-run paths taken from the call."""
    argv = call["argv"]
    if tool == "claude":
        return [
            "-p",
            "--restricted",
            "--tools",
            "",
            "--strict-mcp-config",
            "--mcp-config",
            argv[6],
            "--settings",
            '{"disableClaudeAiConnectors":true}',
            "--allowedTools",
            "mcp__palaia__*",
            "--permission-mode",
            "dontAsk",
            "--permission-prompts",
            "none",
            "--disable-slash-commands",
            "--max-turns",
            "7",
            "--no-session-persistence",
            "--output-format",
            "stream-json",
            "--verbose",
        ]
    if tool == "codex":
        return [
            "exec",
            "--ignore-user-config",
            "--ignore-rules",
            "--skip-git-repo-check",
            "--ephemeral",
            "-s",
            "read-only",
            "-c",
            'approval_policy="never"',
            *(
                "--disable shell_tool --disable view_image --disable image_generation "
                "--disable apps --disable plugins --disable remote_plugin "
                "--disable tool_suggest --disable multi_agent"
            ).split(),
            "-c",
            "agents.enabled=false",
            *(
                "--disable hooks --disable memories --disable goals --disable sleep_tool "
                "--disable computer_use --disable browser_use --disable in_app_browser"
            ).split(),
            "-c",
            'web_search="disabled"',
            "-c",
            "skills.bundled.enabled=false",
            "-c",
            f'mcp_servers.palaia.url="{henv.mcp_url}"',
            "-c",
            'mcp_servers.palaia.bearer_token_env_var="PALAIA_MCP_TOKEN"',
            "-c",
            'mcp_servers.palaia.default_tools_approval_mode="approve"',
            "--json",
            "-o",
            argv[-2],
            "-",
        ]
    if tool == "agy":
        return [
            "--print=",
            "--input-format",
            "stream-json",
            "--output-format",
            "stream-json",
            "--agent",
            "palaia",
            "--settings",
            argv[8],
            "--sandbox",
            "--disable-slash-commands",
            "--print-timeout",
            "60s",
        ]
    return [
        "--prompt-file",
        argv[1],
        "--cwd",
        call["cwd"],
        "--output-format",
        "json",
        "--tools",
        "search_tool,use_tool",
        "--disallowed-tools",
        "run_terminal_cmd,search_replace,write,read_file,grep,list_dir,web_search,web_fetch,"
        "todo_write,task,Agent",
        "--no-subagents",
        "--disable-web-search",
        "--no-plan",
        "--permission-mode",
        "dontAsk",
        "--allow",
        "MCPTool(palaia__*)",
        *"--deny Bash --deny Edit --deny Write --deny Read --deny Grep --deny WebFetch".split(),
        "--deny",
        "WebSearch",
        "--sandbox",
        "palaia",
        "--max-turns",
        "7",
        "--no-auto-update",
        "--no-memory",
        "--no-wait-for-background",
    ]


@pytest.mark.parametrize("tool", TOOLS)
def test_fixed_confined_argv_and_nothing_smuggled(
    helper: HelperClient, henv: HelperEnv, tool: str
) -> None:
    _ready(helper, henv, tool)
    reply = helper.run(tool, prompt=SMUGGLED)
    assert reply["type"] == "result", reply
    call = _last_run(henv, tool)
    assert call["argv"] == _expected_argv(tool, call, henv)
    # The prompt arrives as prompt content, unchanged, never as argv.
    assert call["prompt"] == SMUGGLED
    assert all(SMUGGLED not in a and "pwned" not in a for a in call["argv"])
    # The token never appears in argv (visible in /proc/*/cmdline).
    assert all(henv.token not in a for a in call["argv"])
    # Only codex reads the token from its environment.
    env_with_token = sorted(k for k, v in call["env"].items() if henv.token in v)
    assert env_with_token == (["PALAIA_MCP_TOKEN"] if tool == "codex" else [])
    # Built from scratch: none of the helper's own variables leak through.
    assert not any(k.startswith("PALAIA_TOOLS_") for k in call["env"])
    # An empty working directory of its own.
    assert call["cwd"] != str(henv.home)


def test_claude_gets_only_palaia_in_a_private_config(helper: HelperClient, henv: HelperEnv) -> None:
    _ready(helper, henv, "claude")
    helper.run("claude")
    call = _last_run(henv, "claude")
    assert call["mcp_config_mode"] == "0o600"
    assert json.loads(call["mcp_config"]) == {
        "mcpServers": {
            "palaia": {
                "type": "http",
                "url": henv.mcp_url,
                "headers": {"Authorization": f"Bearer {henv.token}"},
            }
        }
    }
    env = call["env"]
    assert env["CLAUDE_CODE_DISABLE_CLAUDE_MDS"] == "1"
    assert env["ENABLE_CLAUDEAI_MCP_SERVERS"] == "false"


def test_agy_gets_its_per_run_agent_and_settings(helper: HelperClient, henv: HelperEnv) -> None:
    _ready(helper, henv, "agy")
    helper.run("agy")
    call = _last_run(henv, "agy")
    assert call["mcp_config_mode"] == "0o600"
    server = json.loads(call["mcp_config"])["mcpServers"]["palaia"]
    assert server["serverUrl"] == henv.mcp_url
    assert server["headers"] == {"Authorization": f"Bearer {henv.token}"}
    assert "tools: []" in call["agent"] and "inheritCustomizations: false" in call["agent"]
    settings = json.loads(call["settings"])
    assert "command(*)" in settings["permissions"]["deny"]
    assert call["env"]["AGY_CLI_DISABLE_AUTO_UPDATE"] == "true"
    # The conversation agy saved is cleaned afterwards.
    cleans = [c["argv"] for c in henv.calls("agy") if c["argv"][:2] == ["conversations", "clean"]]
    assert ["conversations", "clean", "conv-42", "--yes"] in cleans


def test_grok_runs_with_palaia_home_and_empty_home(helper: HelperClient, henv: HelperEnv) -> None:
    _ready(helper, henv, "grok")
    helper.run("grok")
    call = _last_run(henv, "grok")
    env = call["env"]
    assert env["GROK_HOME"] == str(henv.grok_home)
    assert env["HOME"] != str(henv.home)
    assert env["PALAIA_MCP_URL"] == henv.mcp_url
    assert call["token"] == henv.token and call["token_mode"] == "0o600"
    assert '[mcp_servers.palaia]\nurl = "${PALAIA_MCP_URL}"' in call["config"]
    assert oct(henv.grok_home.stat().st_mode & 0o777) == "0o700"
    # Session transcripts in palaia's Grok home are removed after the run.
    assert list((henv.grok_home / "sessions").iterdir()) == []


@pytest.mark.parametrize(
    ("tool", "input_tokens", "output_tokens"),
    [
        # claude: modelUsage incl. 5 cache-read tokens
        ("claude", 1205, 77),
        ("codex", 1200, 77),
        ("agy", 1200, 77),
        # grok: uncached + 7 cache-read tokens
        ("grok", 1207, 77),
    ],
)
def test_text_and_usage_are_parsed(
    helper: HelperClient, henv: HelperEnv, tool: str, input_tokens: int, output_tokens: int
) -> None:
    _ready(helper, henv, tool, text=f"tidied by {tool}", input_tokens=1200, output_tokens=77)
    reply = helper.run(tool)
    assert reply["type"] == "result"
    assert reply["exit_code"] == 0
    assert reply["timed_out"] is False
    assert reply["limit_hit"] is False
    assert reply["signed_out"] is False
    assert reply["error"] is None
    assert reply["text"] == f"tidied by {tool}"
    assert reply["usage"] == {"input_tokens": input_tokens, "output_tokens": output_tokens}
    assert reply["duration_seconds"] >= 0


@pytest.mark.parametrize("tool", TOOLS)
def test_usage_limit_is_reported(helper: HelperClient, henv: HelperEnv, tool: str) -> None:
    _ready(helper, henv, tool, limit=True)
    reply = helper.run(tool)
    assert reply["type"] == "result"
    assert reply["exit_code"] != 0
    assert reply["limit_hit"] is True
    assert reply["error"]


@pytest.mark.parametrize("tool", TOOLS)
def test_working_directory_and_secrets_are_removed(
    helper: HelperClient, henv: HelperEnv, tool: str
) -> None:
    _ready(helper, henv, tool)
    helper.run(tool)
    call = _last_run(henv, tool)
    assert not (henv.tmp / call["cwd"]).exists()
    # Nothing of the run (token file, MCP config, prompt file) is left.
    assert list(henv.tmp.iterdir()) == []


@pytest.mark.parametrize("tool", ("claude", "codex", "agy", "grok"))
def test_a_run_after_the_sign_in_expired_says_signed_out(
    helper: HelperClient, henv: HelperEnv, tool: str
) -> None:
    """Not a usage limit and not the capture's fault: the tool's own status,
    checked again after the failed run, says it is signed out."""
    _ready(helper, henv, tool)
    (henv.tool_state(tool) / f"fake-{tool}-auth").unlink()  # expired since the check
    reply = helper.run(tool)
    assert reply["type"] == "result"
    assert reply["exit_code"] != 0
    assert reply["limit_hit"] is False
    assert reply["signed_out"] is True
    row = helper.detect()[tool]
    assert row["signed_in"] is False
    # An expired sign-in withdraws nothing: signed in again, the tool runs.
    assert row["confinement"] == "passed"


#: Grok failures that say nothing about the sign-in: any other error (here a
#: failed request) and Grok's own words for a sign-in it could not check
#: just now (xai-org/grok-build, xai-grok-login/src/error.rs).
GROK_INCONCLUSIVE = [
    "error sending request for url (https://api.x.ai/v1/responses)",
    "Authentication is temporarily unavailable. Run `grok login` if this persists.",
    "Authentication could not be refreshed. Run `grok login` to sign in again.",
    "auth refresh failed: operation timed out",
]
#: Grok's own words for a sign-in that is gone (same sources).
GROK_SIGNED_OUT = [
    "Your session has expired. Run `grok login` to sign in again.",
    "Token expired. Run `grok login` to re-authenticate.",
    "Authentication rejected by server. Run `grok login` to re-authenticate.",
    "Session expired. Run `grok login` to re-authenticate.",
    "Not logged in. Run `grok login`.",
]


@pytest.mark.parametrize("message", GROK_INCONCLUSIVE)
def test_a_grok_failure_that_says_nothing_about_the_sign_in_is_no_sign_out(
    helper: HelperClient, henv: HelperEnv, message: str
) -> None:
    """The run counts as the failure it was; Grok's sign-in is unknown, not
    "signed out" (issue #808)."""
    _ready(helper, henv, "grok", error_message=message)
    reply = helper.run("grok")
    assert reply["type"] == "result" and reply["exit_code"] != 0
    assert reply["limit_hit"] is False
    assert reply["signed_out"] is False
    assert helper.detect()["grok"]["signed_in"] is None


@pytest.mark.parametrize("message", GROK_SIGNED_OUT)
def test_grok_saying_its_sign_in_is_gone_is_a_sign_out(
    helper: HelperClient, henv: HelperEnv, message: str
) -> None:
    _ready(helper, henv, "grok", error_message=message)
    reply = helper.run("grok")
    assert reply["type"] == "result" and reply["exit_code"] != 0
    assert reply["signed_out"] is True
    assert helper.detect()["grok"]["signed_in"] is False


def test_claude_with_another_mcp_server_is_stopped(helper: HelperClient, henv: HelperEnv) -> None:
    _ready(helper, henv, "claude", extra_mcp_server=True)
    reply = helper.run("claude")
    assert reply["type"] == "error" and reply["code"] == "not_confined"
    assert helper.detect()["claude"]["confinement"] == "failed"


def test_not_installed(helper: HelperClient) -> None:
    reply = helper.run("codex")
    assert reply == {"type": "error", "code": "not_found", "message": reply["message"]}


@pytest.mark.parametrize("tool", ("claude", "grok"))
def test_wall_clock_limit_kills(start_helper: Any, henv: HelperEnv, tool: str) -> None:
    helper = start_helper(PALAIA_TOOLS_RUN_LIMIT_SECONDS="2")
    _ready(helper, henv, tool, sleep=60)
    started = time.monotonic()
    reply = helper.run(tool, timeout=300)
    assert reply["type"] == "result"
    assert reply["timed_out"] is True
    assert reply["error"] and "stopped" in reply["error"]
    assert time.monotonic() - started < 15
    assert henv.wait_dead(_last_run(henv, tool)["pid"], timeout=5)
    assert list(henv.tmp.iterdir()) == []


def test_sigterm_ignoring_tool_is_killed_after_grace(start_helper: Any, henv: HelperEnv) -> None:
    helper = start_helper(PALAIA_TOOLS_RUN_LIMIT_SECONDS="2", PALAIA_TOOLS_KILL_GRACE_SECONDS="1")
    _ready(helper, henv, "codex", sleep=60, ignore_sigterm=True)
    started = time.monotonic()
    reply = helper.run("codex")
    assert reply["timed_out"] is True
    assert time.monotonic() - started < 15
    assert henv.wait_dead(_last_run(henv, "codex")["pid"], timeout=5)


def test_detect_answers_during_a_long_run(start_helper: Any, henv: HelperEnv) -> None:
    helper = start_helper(PALAIA_TOOLS_RUN_LIMIT_SECONDS="4")
    _ready(helper, henv, "claude", sleep=60)
    conn = helper.connect()
    conn.send(
        {
            "op": "run",
            "tool": "claude",
            "prompt": "long",
            "mcp_url": henv.mcp_url,
            "token": henv.token,
            "timeout": 60,
            "max_turns": 3,
            "route": None,
        }
    )
    time.sleep(0.5)
    started = time.monotonic()
    assert helper.detect()["claude"]["found"] is True
    assert time.monotonic() - started < 3
    assert conn.frame(timeout=20)["timed_out"] is True
