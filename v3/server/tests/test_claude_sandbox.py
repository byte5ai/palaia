"""Issue #715: tests that run the real ``claude`` CLI never reach the caller's config.

A fake ``claude`` records the environment it was started with and, like the
real CLI, writes ``mcp add`` into ``$CLAUDE_CONFIG_DIR/.claude.json`` (or
``$HOME/.claude.json`` without it). The caller's "real" home and config dir
are folders of this test, so nothing here touches a real Claude Code setup.
"""

from __future__ import annotations

import json
import os
import re
import stat
import sys
from pathlib import Path

import claude_sandbox
import pytest
from claude_sandbox import AUTH_VARS, ENV_BIN, ClaudeSandbox, mcp_policy_block, skip_reason

_FAKE_CLAUDE = """\
import json, os, sys
from pathlib import Path

args = sys.argv[1:]
with open(os.environ["FAKE_CLAUDE_RECORD"], "a", encoding="utf-8") as record:
    record.write(json.dumps({"argv": args, "env": dict(os.environ)}) + "\\n")
if args[:2] == ["mcp", "add"]:
    if os.environ.get("FAKE_CLAUDE_POLICY") == "1":
        sys.stderr.write(f'Cannot add MCP server "{args[4]}": not allowed by enterprise policy\\n')
        sys.exit(1)
    config_dir = os.environ.get("CLAUDE_CONFIG_DIR")
    config = Path(config_dir) / ".claude.json" if config_dir else Path.home() / ".claude.json"
    data = json.loads(config.read_text()) if config.exists() else {}
    data.setdefault("mcpServers", {})[args[4]] = {"type": "http", "url": args[5]}
    config.write_text(json.dumps(data))
"""


@pytest.fixture
def fake_claude(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> Path:
    """A fake ``claude`` on ``PATH``, and a caller environment that looks like
    a developer's: own home, own config dir, a running Claude Code session."""
    bin_dir = tmp_path / "bin"
    bin_dir.mkdir()
    fake = bin_dir / "claude"
    fake.write_text(f"#!{sys.executable}\n{_FAKE_CLAUDE}", encoding="utf-8")
    fake.chmod(fake.stat().st_mode | stat.S_IXUSR)

    real_home = tmp_path / "real-home"
    (real_home / ".claude-work").mkdir(parents=True)
    monkeypatch.setenv("PATH", f"{bin_dir}{os.pathsep}{os.environ.get('PATH', '')}")
    monkeypatch.delenv(ENV_BIN, raising=False)
    monkeypatch.setenv("HOME", str(real_home))
    monkeypatch.setenv("CLAUDE_CONFIG_DIR", str(real_home / ".claude-work"))
    monkeypatch.setenv("XDG_CONFIG_HOME", str(real_home / ".config"))
    monkeypatch.setenv("CLAUDECODE", "1")
    monkeypatch.setenv("CLAUDE_CODE_SESSION_ID", "the-parent-session")
    monkeypatch.setenv("FAKE_CLAUDE_RECORD", str(tmp_path / "record.jsonl"))
    for name in AUTH_VARS:
        monkeypatch.delenv(name, raising=False)
    mcp_policy_block.cache_clear()
    return fake


def _records(tmp_path: Path) -> list[dict[str, object]]:
    lines = (tmp_path / "record.jsonl").read_text(encoding="utf-8").splitlines()
    return [json.loads(line) for line in lines]


def test_the_cli_gets_the_sandbox_config_and_never_the_callers(
    fake_claude: Path, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setenv("CLAUDE_CODE_OAUTH_TOKEN", "the-tests-own-token")
    real_home = tmp_path / "real-home"
    sandbox = ClaudeSandbox.create(tmp_path / "sandbox")
    work = tmp_path / "work"
    work.mkdir()

    result = sandbox.run(
        ["mcp", "add", "--transport", "http", "palaia-x", "http://127.0.0.1:1/mcp/"],
        cwd=work,
        timeout=30,
    )

    assert result.returncode == 0, result.stderr
    [record] = _records(tmp_path)
    env = record["env"]
    assert isinstance(env, dict)
    sandbox_root = (tmp_path / "sandbox").resolve()
    assert env["HOME"] == str(sandbox.home)
    assert env["CLAUDE_CONFIG_DIR"] == str(sandbox.config_dir)
    for name in ("HOME", "CLAUDE_CONFIG_DIR", "XDG_CONFIG_HOME", "XDG_DATA_HOME"):
        assert Path(env[name]).is_relative_to(sandbox_root), (name, env[name])
    # The parent session's plumbing stays out; the test's own credential gets in.
    assert "CLAUDECODE" not in env
    assert "CLAUDE_CODE_SESSION_ID" not in env
    assert env["CLAUDE_CODE_OAUTH_TOKEN"] == "the-tests-own-token"
    # The server landed in the sandbox, nowhere in the caller's config.
    assert not (real_home / ".claude.json").exists()
    assert not (real_home / ".claude-work" / ".claude.json").exists()
    written = json.loads((sandbox.config_dir / ".claude.json").read_text())
    assert "palaia-x" in written["mcpServers"]


def test_an_explicit_binary_wins_over_the_one_on_path(
    fake_claude: Path, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    other = tmp_path / "elsewhere" / "claude-real"
    other.parent.mkdir()
    other.write_bytes(fake_claude.read_bytes())
    other.chmod(0o755)
    monkeypatch.setenv(ENV_BIN, str(other))

    assert ClaudeSandbox.create(tmp_path / "sandbox").binary == str(other)


def test_a_missing_explicit_binary_is_a_skip_reason(
    fake_claude: Path, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setenv(ENV_BIN, str(tmp_path / "no-such-claude"))

    reason = skip_reason(needs_model=False)

    assert reason is not None and ENV_BIN in reason


def test_a_model_turn_without_a_credential_skips_and_says_how_to_run_it(
    fake_claude: Path,
) -> None:
    reason = skip_reason(needs_model=True)

    assert reason is not None
    assert "CLAUDE_CODE_OAUTH_TOKEN" in reason and "ANTHROPIC_API_KEY" in reason
    # Adding and probing MCP servers needs no credential.
    assert skip_reason(needs_model=False) is None


def test_a_managed_policy_refusal_is_a_skip_reason_and_stays_in_the_probe(
    fake_claude: Path, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setenv("FAKE_CLAUDE_POLICY", "1")
    monkeypatch.setenv("CLAUDE_CODE_OAUTH_TOKEN", "the-tests-own-token")

    reason = skip_reason(needs_model=True)

    assert reason is not None and "not allowed by enterprise policy" in reason
    [record] = _records(tmp_path)
    env = record["env"]
    assert isinstance(env, dict)
    assert env["CLAUDE_CONFIG_DIR"] != str(tmp_path / "real-home" / ".claude-work")
    assert not Path(env["CLAUDE_CONFIG_DIR"]).exists(), "the probe's config is removed"


def test_no_test_starts_the_claude_cli_outside_the_sandbox() -> None:
    """Every real-CLI test goes through :mod:`claude_sandbox`; a new one that
    looks the binary up itself would run against the developer's config."""
    tests_root = Path(__file__).parent
    lookup = re.compile(r"""which\(\s*["']claude["']\s*\)""")
    offenders = [
        str(path.relative_to(tests_root))
        for path in tests_root.rglob("*.py")
        if path.resolve() != Path(claude_sandbox.__file__).resolve()
        and lookup.search(path.read_text(encoding="utf-8"))
    ]
    assert offenders == []
