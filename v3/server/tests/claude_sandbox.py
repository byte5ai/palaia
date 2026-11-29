"""A throwaway Claude Code configuration for every test that runs the real ``claude`` CLI.

Issue #715: the tests that drive the real CLI used to run it with the
developer's own environment, so ``claude mcp add`` wrote into their real
``~/.claude.json`` and every ``claude -p`` turn ran with their own settings,
plugins, hooks and login. Now each such test gets a :class:`ClaudeSandbox`:
a fresh ``HOME`` and ``CLAUDE_CONFIG_DIR`` under the test's ``tmp_path``.
Claude Code keeps its settings, session history, plugins, ``.credentials.json``
and ``.claude.json`` under ``CLAUDE_CONFIG_DIR`` when it is set
(code.claude.com/docs/en/env-vars, /claude-directory, /authentication), so
the CLI never sees or changes the real configuration.

The price is the stored login: a fresh configuration has none. Tests that
need a model turn therefore run only with a credential of their own in the
environment, one of :data:`AUTH_VARS`:

- ``CLAUDE_CODE_OAUTH_TOKEN``: a long-lived subscription token from
  ``claude setup-token`` (it prints the token and stores it nowhere);
- ``ANTHROPIC_API_KEY``: a Claude Console API key, billed per token.

Without one they skip and say so. Tests that only add and probe MCP servers
(``claude mcp add`` / ``get``) need no credential.

Machines whose managed Claude Code settings refuse MCP servers the test adds
(``allowManagedMcpServersOnly``, ``allowedMcpServers``) skip as well:
:func:`mcp_policy_block` asks a throwaway configuration once per process and
reports the CLI's own refusal ("not allowed by enterprise policy").

The binary is the first ``claude`` on ``PATH``, or the file named by
:data:`ENV_BIN` when the ``claude`` on ``PATH`` is a wrapper that should be
bypassed. A wrapper that is used must pass ``HOME`` and ``CLAUDE_CONFIG_DIR``
through unchanged, the way the CLI documents them.

Run the real-CLI tests locally, from ``v3/``::

    CLAUDE_CODE_OAUTH_TOKEN=... uv run pytest \\
        server/tests/gateway/test_e2e_claude_code.py \\
        server/tests/e2e/test_spec209_client_matrix.py \\
        server/tests/e2e/test_spec308_phase3_gate.py \\
        server/tests/e2e/test_spec407_phase4_gate.py \\
        server/tests/e2e/test_spec506_phase5_gate.py -v -rs

``-rs`` prints why a test skipped. The opt-in suites that also drive the CLI
(``effectiveness/``, ``curator/test_real_runner_smoke.py``) use the same
sandbox and the same credential variables.
"""

from __future__ import annotations

import functools
import os
import shutil
import subprocess
import tempfile
from collections.abc import Mapping, Sequence
from dataclasses import dataclass
from pathlib import Path

import pytest

#: Names the ``claude`` binary to run, for a machine whose ``claude`` on
#: ``PATH`` is a wrapper the tests should not go through.
ENV_BIN = "PALAIA_TEST_CLAUDE_BIN"

#: The credentials a sandboxed CLI can authenticate a model turn with. They
#: reach the child unchanged; nothing else from the parent's Claude Code
#: environment does.
AUTH_VARS = ("CLAUDE_CODE_OAUTH_TOKEN", "ANTHROPIC_API_KEY")

#: Every inherited variable whose name starts with this is dropped: the
#: parent's ``CLAUDE_CONFIG_DIR`` and, when the suite itself runs inside a
#: Claude Code session, that session's ``CLAUDECODE``/``CLAUDE_CODE_*``
#: plumbing (session id, messaging socket, entrypoint).
_DROPPED_PREFIX = "CLAUDE"

#: The XDG base directories, pointed into the sandbox's home as well, so a
#: parent's explicit ``XDG_*`` cannot lead the CLI back to real folders.
_XDG_DIRS = {
    "XDG_CONFIG_HOME": ".config",
    "XDG_CACHE_HOME": ".cache",
    "XDG_DATA_HOME": ".local/share",
    "XDG_STATE_HOME": ".local/state",
}

_POLICY_MARKER = "enterprise policy"
_PROBE_TIMEOUT = 60.0


def claude_binary() -> str | None:
    """The ``claude`` executable the tests run, or ``None`` when there is none."""
    explicit = os.environ.get(ENV_BIN, "").strip()
    if explicit:
        return explicit if os.access(explicit, os.X_OK) else None
    return shutil.which("claude")


def has_model_credential(environ: Mapping[str, str] | None = None) -> bool:
    source = os.environ if environ is None else environ
    return any(source.get(name, "").strip() for name in AUTH_VARS)


def dropped_variables(environ: Mapping[str, str]) -> list[str]:
    """The inherited names a sandboxed CLI must not see: every ``CLAUDE*``
    variable except ``CLAUDE_CODE_OAUTH_TOKEN``."""
    return [key for key in environ if key.startswith(_DROPPED_PREFIX) and key not in AUTH_VARS]


def sandbox_overrides(home: Path, config_dir: Path) -> dict[str, str]:
    """The variables the sandbox sets: ``HOME``, ``CLAUDE_CONFIG_DIR`` and the
    XDG base directories into the sandbox, and the auto-updater off, which
    would otherwise update the shared installation."""
    env = {"HOME": str(home), "CLAUDE_CONFIG_DIR": str(config_dir), "DISABLE_AUTOUPDATER": "1"}
    for name, relative in _XDG_DIRS.items():
        env[name] = str(home / relative)
    return env


def sandbox_environment(
    home: Path, config_dir: Path, parent: Mapping[str, str] | None = None
) -> dict[str, str]:
    """The child's environment: the parent's, pointed at the sandbox.

    Keeps ``PATH``, locale, proxy and CA settings and ``ANTHROPIC_*`` (API
    key, base URL), drops :func:`dropped_variables` and applies
    :func:`sandbox_overrides`.
    """
    source = os.environ if parent is None else parent
    dropped = set(dropped_variables(source))
    env = {key: value for key, value in source.items() if key not in dropped}
    env.update(sandbox_overrides(home, config_dir))
    return env


@dataclass(frozen=True)
class ClaudeSandbox:
    """One test's private Claude Code: its binary, home and config dir."""

    binary: str
    home: Path
    config_dir: Path

    @classmethod
    def create(cls, root: Path, binary: str | None = None) -> ClaudeSandbox:
        chosen = binary or claude_binary()
        if chosen is None:
            raise RuntimeError(_missing_binary_reason())
        home = (root / "home").resolve()
        config_dir = home / ".claude"
        config_dir.mkdir(parents=True, exist_ok=True)
        for relative in _XDG_DIRS.values():
            (home / relative).mkdir(parents=True, exist_ok=True)
        return cls(binary=chosen, home=home, config_dir=config_dir)

    def environment(self) -> dict[str, str]:
        return sandbox_environment(self.home, self.config_dir)

    def overrides(self) -> dict[str, str]:
        """Only what the sandbox sets, for a runner that builds the rest of
        the child's environment itself (the curator's session runner)."""
        return sandbox_overrides(self.home, self.config_dir)

    def argv(self, args: Sequence[str]) -> list[str]:
        return [self.binary, *args]

    def run(
        self, args: Sequence[str], *, cwd: Path, timeout: float
    ) -> subprocess.CompletedProcess[str]:
        """Run the CLI to completion, stdin closed, output captured as text."""
        return subprocess.run(  # noqa: S603 - fixed argv, no shell
            self.argv(args),
            cwd=cwd,
            env=self.environment(),
            stdin=subprocess.DEVNULL,
            capture_output=True,
            text=True,
            timeout=timeout,
        )


def _missing_binary_reason() -> str:
    explicit = os.environ.get(ENV_BIN, "").strip()
    if explicit:
        return f"{ENV_BIN}={explicit} is not an executable file"
    return f"the claude CLI is not on PATH (or name it with {ENV_BIN})"


@functools.cache
def mcp_policy_block(binary: str) -> str | None:
    """Why this machine's managed settings refuse a loopback MCP server, or ``None``.

    Adds one to a throwaway configuration, the same kind of server every
    real-CLI test adds (HTTP on 127.0.0.1); the managed policy applies to
    ``claude mcp add`` and to ``--mcp-config`` alike. Answered once per process.
    """
    root = Path(tempfile.mkdtemp(prefix="palaia-claude-policy-"))
    try:
        sandbox = ClaudeSandbox.create(root, binary)
        work = root / "work"
        work.mkdir()
        result = sandbox.run(
            [
                "mcp",
                "add",
                "--transport",
                "http",
                "palaia-policy-probe",
                "http://127.0.0.1:9/mcp/default/",
                "--scope",
                "local",
            ],
            cwd=work,
            timeout=_PROBE_TIMEOUT,
        )
    finally:
        shutil.rmtree(root, ignore_errors=True)
    if result.returncode == 0:
        return None
    output = f"{result.stderr}\n{result.stdout}".strip()
    if _POLICY_MARKER in output:
        line = next(line for line in output.splitlines() if _POLICY_MARKER in line)
        return (
            "this machine's managed Claude Code settings refuse MCP servers the "
            f"test adds ({line.strip()})"
        )
    # Any other failure is the test's to report, with the CLI's own output.
    return None


def skip_reason(*, needs_model: bool) -> str | None:
    """Why a real-CLI test cannot run here, or ``None`` to run it."""
    binary = claude_binary()
    if binary is None:
        return _missing_binary_reason()
    if needs_model and not has_model_credential():
        return (
            "needs a Claude credential of its own, never this machine's stored login: "
            "set CLAUDE_CODE_OAUTH_TOKEN (from `claude setup-token`) or ANTHROPIC_API_KEY"
        )
    return mcp_policy_block(binary)


def sandbox_or_skip(root: Path, *, needs_model: bool) -> ClaudeSandbox:
    """A fresh sandbox under ``root``, or a pytest skip saying why not."""
    reason = skip_reason(needs_model=needs_model)
    if reason is not None:
        pytest.skip(reason)
    return ClaudeSandbox.create(root)
