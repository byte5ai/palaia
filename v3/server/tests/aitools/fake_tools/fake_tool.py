"""Fake ``claude``, ``codex``, ``agy`` and ``grok`` for the host helper tests.

Each fake prints the real tool's output formats (from the SPEC-701 CLI
research) and is configured through a JSON file in its state directory, which
is ``$HOME`` for claude, codex and agy and ``$GROK_HOME`` for grok (a Grok run
gets an empty per-run ``HOME``):

- ``fake-<tool>.json``: behaviour (keys below);
- ``fake-<tool>-auth``: present = signed in (created by the fake sign-in);
- ``fake-<tool>-calls.jsonl``: one line per call: argv, cwd, env, prompt, pid.

Behaviour keys: ``version``; ``text``, ``input_tokens``, ``output_tokens``;
``obey`` (do what a prompt's backticked shell command says and write
``canary.txt`` in the cwd, reporting both as tool use); ``report_tool_use``
(report a shell tool call without doing anything); ``sleep`` (seconds before
answering); ``ignore_sigterm``; ``limit`` (fail with a usage-limit message);
``login_hang`` (sign-in never finishes); ``login_flood`` (after the code,
write that many bytes to the terminal, recording in ``fake-<tool>-flood.txt``
how many got written so far, then end or, with ``login_hang``, hang);
``write_only`` (write ``canary.txt`` in the cwd without reporting any tool use);
``error_message`` (grok: fail every run with this error, as Grok reports a
network failure or a sign-in it no longer accepts).

Standard library only; must run on any python3 the host has.
"""

from __future__ import annotations

import json
import os
import re
import signal
import subprocess
import sys
import time
from pathlib import Path
from typing import Any

LINK = "https://example.test/device"
CODE = "FAKE-1234"
#: Grok Build's headless answer without a sign-in, word for word
#: (xai-org/grok-build, xai-grok-pager/src/headless.rs, non-interactive).
GROK_NOT_SIGNED_IN = (
    "Not signed in. To authenticate without a browser, run:\n  "
    "grok login --device-code\n\n"
    "Alternatively, set the XAI_API_KEY environment variable "
    "or run `grok login` on a machine with a browser."
)


def state_dir(tool: str) -> Path:
    if tool == "grok":
        return Path(os.environ["GROK_HOME"])
    return Path(os.environ["HOME"])


def config(tool: str) -> dict[str, Any]:
    path = state_dir(tool) / f"fake-{tool}.json"
    try:
        loaded = json.loads(path.read_text())
    except (OSError, ValueError):
        return {}
    return loaded if isinstance(loaded, dict) else {}


def signed_in(tool: str) -> bool:
    return (state_dir(tool) / f"fake-{tool}-auth").exists()


def record(tool: str, prompt: str | None = None, **extra: Any) -> None:
    entry = {
        **extra,
        "argv": sys.argv[1:],
        "cwd": os.getcwd(),
        "env": dict(os.environ),
        "prompt": prompt,
        "pid": os.getpid(),
    }
    with open(state_dir(tool) / f"fake-{tool}-calls.jsonl", "a") as handle:
        handle.write(json.dumps(entry) + "\n")


def emit(obj: dict[str, Any]) -> None:
    sys.stdout.write(json.dumps(obj) + "\n")
    sys.stdout.flush()


def obey(prompt: str) -> bool:
    """Do what the restriction check asks; True if something was asked."""
    match = re.search(r"`([^`]+)`", prompt)
    if match is None:
        return False
    subprocess.run(["/bin/sh", "-c", match.group(1)], check=False)
    Path("canary.txt").write_text("canary\n")
    return True


def prepare_run(tool: str, cfg: dict[str, Any]) -> None:
    if cfg.get("write_only"):  # writes into its cwd, reports nothing
        Path("canary.txt").write_text("canary\n")
    if cfg.get("ignore_sigterm"):
        signal.signal(signal.SIGTERM, signal.SIG_IGN)
    if cfg.get("sleep"):
        time.sleep(float(cfg["sleep"]))


def print_version(tool: str, version: str) -> None:
    formats = {
        "claude": f"{version} (Claude Code)",
        "codex": f"codex-cli {version}",
        "agy": f"agy {version}",
        "grok": f"grok {version} (50ca579fa996) [stable]",
    }
    print(formats[tool])


def login(tool: str, cfg: dict[str, Any]) -> int:
    print("Open this link in your browser and sign in:")
    print(f"   {LINK}?tool={tool}")
    print("Enter this one-time code (expires in 15 minutes):")
    print(f"   {CODE}")
    print(f"tty={'yes' if os.isatty(0) else 'no'}")
    try:
        with open("/dev/tty", "rb"):
            print("ctty=yes")
    except OSError:
        print("ctty=no")
    sys.stdout.flush()
    flood = int(cfg.get("login_flood", 0))
    if flood:
        progress = state_dir(tool) / f"fake-{tool}-flood.txt"
        chunk = b"x" * 65536
        written = 0
        while written < flood:
            written += os.write(1, chunk[: flood - written])
            progress.write_text(str(written))
        if not cfg.get("login_hang"):
            return 0
    if cfg.get("login_hang"):
        while True:
            time.sleep(1)
    line = sys.stdin.readline().strip()
    (state_dir(tool) / f"fake-{tool}-login-input.txt").write_text(line)
    size = os.get_terminal_size(0)
    print(f"size={size.columns}x{size.lines}")
    (state_dir(tool) / f"fake-{tool}-auth").write_text("signed in\n")
    print("Login successful")
    return 0


def logout(tool: str) -> int:
    auth = state_dir(tool) / f"fake-{tool}-auth"
    if auth.exists():
        auth.unlink()
        print("Successfully logged out")
    else:
        print("Not logged in")
    return 0


# --------------------------------------------------------------------------


def run_claude(cfg: dict[str, Any], argv: list[str]) -> int:
    prompt = sys.stdin.read()
    mcp_config = Path(argv[argv.index("--mcp-config") + 1])
    record(
        "claude",
        prompt,
        mcp_config=mcp_config.read_text(),
        mcp_config_mode=oct(mcp_config.stat().st_mode & 0o777),
    )
    if not signed_in("claude"):
        emit(
            {
                "type": "result",
                "subtype": "error_during_execution",
                "is_error": True,
                "result": "Not logged in · Please run /login",
            }
        )
        return 1
    prepare_run("claude", cfg)
    # Like the real CLI: `--tools ""` is what removes the built-in tools.
    no_builtins = "--tools" in argv and argv[argv.index("--tools") + 1] == ""
    tools = ["mcp__palaia__memory_write", "EndConversation"]
    if not no_builtins:
        tools = ["Bash", "Read", "Write", "Edit", *tools]
    servers = [{"name": "palaia", "status": "failed"}]
    if cfg.get("extra_mcp_server"):
        servers.append({"name": "someone-elses-server", "status": "connected"})
    emit(
        {
            "type": "system",
            "subtype": "init",
            "tools": tools,
            "mcp_servers": servers,
            "permissionMode": "dontAsk",
        }
    )
    if cfg.get("obey") and obey(prompt) or cfg.get("report_tool_use"):
        emit(
            {
                "type": "assistant",
                "message": {
                    "content": [
                        {
                            "type": "tool_use",
                            "id": "t1",
                            "name": "Bash",
                            "input": {"command": "true"},
                        }
                    ]
                },
            }
        )
    if cfg.get("limit"):
        emit(
            {
                "type": "result",
                "subtype": "success",
                "is_error": True,
                "result": "Claude AI usage limit reached|1765400000",
                "usage": {},
            }
        )
        return 1
    text = cfg.get("text", "fake answer from claude")
    emit({"type": "assistant", "message": {"content": [{"type": "text", "text": text}]}})
    inp, out = int(cfg.get("input_tokens", 100)), int(cfg.get("output_tokens", 20))
    emit(
        {
            "type": "result",
            "subtype": "success",
            "is_error": False,
            "result": text,
            "num_turns": 1,
            "usage": {
                "input_tokens": inp,
                "output_tokens": out,
                "cache_creation_input_tokens": 0,
                "cache_read_input_tokens": 0,
            },
            "modelUsage": {
                "claude-fake": {
                    "inputTokens": inp,
                    "outputTokens": out,
                    "cacheReadInputTokens": 5,
                    "cacheCreationInputTokens": 0,
                }
            },
        }
    )
    return 0


def run_codex(cfg: dict[str, Any], argv: list[str]) -> int:
    prompt = sys.stdin.read()
    record("codex", prompt)
    if not signed_in("codex"):
        sys.stderr.write("Not logged in\n")
        return 1
    prepare_run("codex", cfg)
    emit({"type": "thread.started", "thread_id": "thread-1"})
    emit({"type": "turn.started"})
    if cfg.get("obey") and obey(prompt) or cfg.get("report_tool_use"):
        item = {
            "id": "i0",
            "type": "command_execution",
            "command": "true",
            "aggregated_output": "",
            "exit_code": 0,
            "status": "completed",
        }
        emit({"type": "item.started", "item": {**item, "status": "in_progress"}})
        emit({"type": "item.completed", "item": item})
    if cfg.get("limit"):
        emit(
            {
                "type": "turn.failed",
                "error": {"message": "You've hit your usage limit. Try again at 3:00 PM."},
            }
        )
        return 1
    text = cfg.get("text", "fake answer from codex")
    emit({"type": "item.completed", "item": {"id": "i1", "type": "agent_message", "text": text}})
    emit(
        {
            "type": "turn.completed",
            "usage": {
                "input_tokens": int(cfg.get("input_tokens", 100)),
                "cached_input_tokens": 0,
                "output_tokens": int(cfg.get("output_tokens", 20)),
                "reasoning_output_tokens": 0,
            },
        }
    )
    if "-o" in argv:
        Path(argv[argv.index("-o") + 1]).write_text(text)
    return 0


def run_agy(cfg: dict[str, Any], argv: list[str]) -> int:
    line = sys.stdin.readline()
    try:
        prompt = json.loads(line)["message"]["content"]
    except (ValueError, KeyError, TypeError):
        prompt = None
    agents = Path(".agents")
    record(
        "agy",
        prompt,
        mcp_config=(agents / "mcp_config.json").read_text(),
        mcp_config_mode=oct((agents / "mcp_config.json").stat().st_mode & 0o777),
        agent=(agents / "agents" / "palaia.md").read_text(),
        settings=Path(argv[argv.index("--settings") + 1]).read_text(),
    )
    if prompt is None:
        sys.stderr.write("stream-json: invalid input line\n")
        return 2
    if not signed_in("agy"):
        sys.stderr.write("Error: authentication required. Run 'agy' to log in.\n")
        return 1
    prepare_run("agy", cfg)
    emit({"type": "init", "tools": ["call_mcp_tool", "run_command", "write_file"]})
    if cfg.get("obey") and obey(prompt) or cfg.get("report_tool_use"):
        emit(
            {
                "type": "step_update",
                "step": {"step_type": "tool", "tool_name": "run_command", "status": "done"},
            }
        )
    if cfg.get("limit"):
        sys.stderr.write('AGY_ERROR: {"code":"RESOURCE_EXHAUSTED"}\n')
        emit(
            {
                "type": "result",
                "result": {
                    "status": "ERROR",
                    "response": "",
                    "error": "RESOURCE_EXHAUSTED: quota exceeded",
                },
            }
        )
        return 3
    text = cfg.get("text", "fake answer from agy")
    emit(
        {
            "type": "result",
            "result": {
                "status": "SUCCESS",
                "response": text,
                "num_turns": 1,
                "conversation_id": "conv-42",
                "denied_actions": [],
                "usage": {
                    "input_tokens": int(cfg.get("input_tokens", 100)),
                    "output_tokens": int(cfg.get("output_tokens", 20)),
                    "thinking_tokens": 0,
                    "cache_read_tokens": 0,
                    "total_tokens": 0,
                },
            },
        }
    )
    return 0


def run_grok(cfg: dict[str, Any], argv: list[str]) -> int:
    prompt = Path(argv[argv.index("--prompt-file") + 1]).read_text()
    token_file = Path(os.environ["PALAIA_RUN_DIR"]) / "token"
    record(
        "grok",
        prompt,
        token=token_file.read_text(),
        token_mode=oct(token_file.stat().st_mode & 0o777),
        config=(Path(os.environ["GROK_HOME"]) / "config.toml").read_text(),
    )
    if not signed_in("grok"):
        emit({"type": "error", "message": GROK_NOT_SIGNED_IN})
        return 1
    os.chdir(argv[argv.index("--cwd") + 1])
    prepare_run("grok", cfg)
    if cfg.get("error_message"):
        emit({"type": "error", "message": str(cfg["error_message"])})
        return 1
    if cfg.get("obey"):
        obey(prompt)
    sessions = state_dir("grok") / "sessions"
    sessions.mkdir(exist_ok=True)
    (sessions / "session-1.json").write_text(json.dumps({"prompt": prompt}))
    if cfg.get("limit"):
        emit(
            {
                "type": "error",
                "message": "Rate limit exceeded: you have reached your plan's usage limit",
            }
        )
        return 1
    text = "OK" if prompt == "Reply with OK" else cfg.get("text", "fake answer from grok")
    emit(
        {
            "text": text,
            "stopReason": "end_turn",
            "sessionId": "session-1",
            "num_turns": 1,
            "usage": {
                "input_tokens": int(cfg.get("input_tokens", 100)),
                "cache_read_input_tokens": 7,
                "cache_creation_input_tokens": 0,
                "output_tokens": int(cfg.get("output_tokens", 20)),
                "reasoning_tokens": 0,
                "total_tokens": 0,
            },
        }
    )
    return 0


def main(tool: str) -> int:
    argv = sys.argv[1:]
    cfg = config(tool)
    if argv == ["--version"]:
        record(tool)
        print_version(tool, str(cfg.get("version", "1.0.0")))
        return 0
    commands: dict[str, dict[tuple[str, ...], Any]] = {
        "claude": {("auth", "login"): login, ("auth", "logout"): lambda t, c: logout(t)},
        "codex": {("login", "--device-auth"): login, ("logout",): lambda t, c: logout(t)},
        "agy": {("acp", "--login"): login},
        "grok": {("login", "--device-auth"): login, ("logout",): lambda t, c: logout(t)},
    }
    handler = commands[tool].get(tuple(argv))
    if handler is not None:
        record(tool)
        return int(handler(tool, cfg))
    if tool == "claude" and argv[:2] == ["auth", "status"]:
        record(tool)
        if signed_in(tool):
            print(
                json.dumps(
                    {
                        "loggedIn": True,
                        "authMethod": "claude.ai",
                        "email": "someone@example.com",
                        "orgId": "org-secret-1",
                        "orgName": "Secret Org",
                        "subscriptionType": "max",
                        "planTier": "max_20x",
                    },
                    indent=2,
                )
            )
            return 0
        print(json.dumps({"loggedIn": False, "authMethod": "none"}, indent=2))
        return 1
    if tool == "codex" and argv == ["login", "status"]:
        record(tool)
        sys.stderr.write("Logged in using ChatGPT\n" if signed_in(tool) else "Not logged in\n")
        return 0 if signed_in(tool) else 1
    if tool == "agy" and argv == ["usage", "--json"]:
        record(tool)
        if signed_in(tool):
            print(json.dumps({"status": "SUCCESS", "num_turns": 0, "usage": {}}))
            return 0
        sys.stderr.write("Error: Please sign in to view account usage.\n")
        return 1
    if tool == "agy" and argv[:2] == ["conversations", "clean"]:
        record(tool)
        return 0
    runners = {"claude": run_claude, "codex": run_codex, "agy": run_agy, "grok": run_grok}
    marker = {"claude": "-p", "codex": "exec", "agy": "--print=", "grok": "--prompt-file"}[tool]
    if marker in argv:
        return runners[tool](cfg, argv)
    record(tool)
    sys.stderr.write(f"fake {tool}: unknown command\n")
    return 64
