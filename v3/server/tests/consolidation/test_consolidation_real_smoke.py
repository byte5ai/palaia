"""Real-runner smoke test for consolidation (SPEC-702 acceptance criterion).

Excluded from CI by construction: it needs ``PALAIA_CONSOLIDATION_SMOKE=1``
and a Claude credential for the throwaway Claude Code configuration
(``server/tests/claude_sandbox.py``): ``CLAUDE_CODE_OAUTH_TOKEN`` (from
``claude setup-token``) or ``ANTHROPIC_API_KEY``. It spends real model
calls. Run it with::

    PALAIA_CONSOLIDATION_SMOKE=1 CLAUDE_CODE_OAUTH_TOKEN=... uv run pytest \\
        server/tests/consolidation/test_consolidation_real_smoke.py -q -s -rs

What it proves is what no scripted runner can: a real model, over real HTTP
on the read-only consolidation profile, answers with a plan the hub can
parse and check. The outcome is not deterministic, so the assertions are:
the session ran, the run ended, and whatever was applied kept every fact.
"""

from __future__ import annotations

import os
import socket
import subprocess
import sys
import time
import urllib.error
import urllib.request
from collections.abc import Iterator
from dataclasses import replace
from pathlib import Path
from typing import Any

import pytest
from claude_sandbox import ClaudeSandbox, dropped_variables

from palaia_hub.config import HubConfig
from palaia_hub.consolidation.models import ConsolidationSettings
from palaia_hub.consolidation.service import ConsolidationService
from palaia_hub.consolidation.store import ConsolidationStore
from palaia_hub.curator.models import SessionResult
from palaia_hub.curator.session import SessionRequest, SubprocessSessionRunner
from palaia_hub.gateway.config import CONSOLIDATION_PROFILE_PATH
from palaia_hub.vault import VaultEngine

ENV_FLAG = "PALAIA_CONSOLIDATION_SMOKE"

pytestmark = pytest.mark.skipif(
    os.environ.get(ENV_FLAG) != "1",
    reason=f"real-runner smoke test: set {ENV_FLAG}=1 to run it (spends model calls)",
)

_HUB_SCRIPT = Path(__file__).parent / "support" / "consolidation_hub.py"
FACTS = ("100 requests per minute", "bursts of 20", "old wiki", "Notion")


def _free_port() -> int:
    with socket.socket() as sock:
        sock.bind(("127.0.0.1", 0))
        return int(sock.getsockname()[1])


@pytest.fixture
def running_hub(tmp_path: Path) -> Iterator[tuple[str, Path, str]]:
    root = tmp_path / "work"
    port = _free_port()
    token_file = tmp_path / "run-token"
    process = subprocess.Popen(  # noqa: S603 - fixed argv, test-only
        [sys.executable, str(_HUB_SCRIPT), str(root), str(port), str(token_file)],
        stdout=subprocess.PIPE,
        stderr=subprocess.STDOUT,
    )
    base = f"http://127.0.0.1:{port}"
    deadline = time.monotonic() + 20.0
    try:
        while time.monotonic() < deadline:
            try:
                with urllib.request.urlopen(f"{base}/api/health", timeout=1.0) as response:
                    if response.status == 200:
                        break
            except (urllib.error.URLError, TimeoutError):
                time.sleep(0.2)
        else:  # pragma: no cover - startup failure
            raise RuntimeError("the smoke-test hub did not start")
        yield base, root, token_file.read_text(encoding="utf-8")
    finally:
        process.terminate()
        process.wait(timeout=10)


@pytest.fixture
def seeded(tmp_path: Path) -> Path:
    """The memory, created and seeded before the hub opens it."""
    import asyncio

    async def seed() -> None:
        engine = VaultEngine(tmp_path / "work", name="work")
        await engine.open(purpose="Smoke-test vault for consolidation.", create=True)
        await engine.write_note(
            "projects/Rate limits.md",
            body=(
                "Rate limits of the public API.\n\n- [limit] 100 requests per minute per key\n"
                "- [source] imported from the old wiki\n"
            ),
        )
        await engine.write_note(
            "imported/notion/Rate limits.md",
            body=(
                "Rate limits of the public API.\n\n- [limit] 100 requests per minute per key\n"
                "- [limit] bursts of 20 are allowed\n- [source] imported from Notion\n"
            ),
        )
        await engine.close()

    asyncio.run(seed())
    return tmp_path / "work"


class _AtEndpoint:
    def __init__(self, runner: SubprocessSessionRunner, endpoint: str, token: str) -> None:
        self._runner = runner
        self._endpoint = endpoint
        self._token = token

    async def run(self, request: SessionRequest) -> SessionResult:
        return await self._runner.run(replace(request, endpoint=self._endpoint, token=self._token))


@pytest.mark.anyio
async def test_a_real_model_judges_one_group(
    seeded: Path,
    claude_model_sandbox: ClaudeSandbox,
    running_hub: tuple[str, Path, str],
    monkeypatch: pytest.MonkeyPatch,
    tmp_path: Path,
) -> None:
    base, root, token = running_hub
    for name in dropped_variables(os.environ):
        monkeypatch.delenv(name)
    engine = VaultEngine(root, name="work")
    await engine.open(create=False)
    settings = HubConfig().curator
    _program, *arguments = settings.runner_command
    runner = _AtEndpoint(
        SubprocessSessionRunner(
            command=[claude_model_sandbox.binary, *arguments],
            timeout=settings.session_timeout,
            env=claude_model_sandbox.overrides(),
        ),
        f"{base}/mcp/{CONSOLIDATION_PROFILE_PATH}",
        token,
    )

    async def engine_for(_name: str) -> VaultEngine:
        return engine

    store = ConsolidationStore(tmp_path / "consolidation.db")
    service = ConsolidationService(
        store,
        engine_for,
        vault_names=lambda: ["work"],
        runner_for=lambda _settings: runner,
        model_info=lambda _settings: (True, "Claude (smoke test)"),
    )
    service.update_settings("work", ConsolidationSettings(mode="auto"))
    run = await service.run("work", "manual")

    text: dict[str, Any] = {
        path: (root / path).read_text() for path in engine.catalog if not path.startswith("meta/")
    }
    await engine.close()
    store.close()
    print(f"\nreal-runner run: {run.state} — {run.counts.summary()} {run.error or ''}")
    for change in run.changes:
        print(f"- {change.op}: {change.summary} ({change.reason})")
    assert run.state in ("finished", "stopped"), run.error
    joined = "\n".join(text.values())
    for fact in FACTS:
        assert fact in joined, f"{fact!r} was lost"
