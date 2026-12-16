"""Real-model smoke test for palaia agents (SPEC-704 acceptance criterion).

Excluded from CI by construction: it needs ``PALAIA_AGENT_SMOKE=1`` and an
``ANTHROPIC_API_KEY``, and it spends real model calls (a few cents at most:
one run, ten turns). What it proves is what no scripted runner can: the
hub's own runner factory, a real model and the agent's profile fit
together over real HTTP, with the run's short-lived token. Run it with::

    PALAIA_AGENT_SMOKE=1 ANTHROPIC_API_KEY=... uv run pytest \\
        server/tests/agents/test_real_model_smoke.py -q -s -rs

The assertion is deliberately weak where a model is free to differ: the run
must finish ``ok`` and leave a note in the agent's memory.
"""

from __future__ import annotations

import asyncio
import os
from pathlib import Path

import pytest
from aitools._hub_app import loopback_socket, serve_http

from palaia_hub.agents.models import AgentSpec
from palaia_hub.aitools.model_settings import api_key_secret_name
from palaia_hub.config import load_config
from palaia_hub.serve import build_production_app
from palaia_hub.vault import VaultRegistry

ENV_FLAG = "PALAIA_AGENT_SMOKE"

pytestmark = [
    pytest.mark.skipif(
        os.environ.get(ENV_FLAG) != "1" or not os.environ.get("ANTHROPIC_API_KEY"),
        reason=f"real-model smoke test: set {ENV_FLAG}=1 and ANTHROPIC_API_KEY (spends calls)",
    ),
    pytest.mark.anyio,
]


async def test_a_real_model_runs_an_agent_and_writes_its_memory(tmp_path: Path) -> None:
    registry = VaultRegistry(tmp_path)
    await registry.create("watch", tmp_path / "vaults" / "watch", purpose="The agent's notes.")
    sock = loopback_socket()
    port = sock.getsockname()[1]
    (tmp_path / "config.yaml").write_text(
        f"mode: locked\nport: {port}\ngateway:\n  profiles:\n    - path: default\n"
        "      vaults: [watch]\n",
        encoding="utf-8",
    )
    production = await build_production_app(
        load_config(home=tmp_path, create_if_missing=False), home=tmp_path
    )
    assert production.secret_store is not None
    production.secret_store.put(api_key_secret_name("anthropic"), os.environ["ANTHROPIC_API_KEY"])
    service = production.agent_service
    assert service is not None
    try:
        async with production.app.router.lifespan_context(production.app):
            async with serve_http(production.app, sock):
                await service.create(
                    "smoke",
                    AgentSpec.model_validate(
                        {
                            "purpose": "Smoke test.",
                            "instructions": (
                                "Write one note into your memory titled 'Smoke check' whose "
                                "body is 'the agent ran'. Then stop."
                            ),
                            "model": {"choice": "api", "api": {"provider": "anthropic"}},
                            "tools": {"memory": "watch"},
                            "limits": {"max_turns": 10, "monthly_budget_usd": 1.0},
                        }
                    ),
                )
                await service.run_now("smoke")
                for _ in range(1200):
                    runs = service.journal.runs("smoke")
                    if runs and runs[0].outcome != "running":
                        break
                    await asyncio.sleep(0.25)
                run = service.journal.runs("smoke")[0]
                print(f"\nsmoke run: {run.outcome} / {run.detail!r} / {run.tools_called}")
                assert run.outcome == "ok", run.detail
                notes = list((tmp_path / "vaults" / "watch").rglob("*.md"))
                assert any("the agent ran" in p.read_text() for p in notes)
                assert all(not t.startswith("palaia_") for t in run.tools_called)
    finally:
        await production.dynamic_gateway.aclose()
        if production.stash_store is not None:
            production.stash_store.close()
