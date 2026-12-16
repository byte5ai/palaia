"""Helpers for the consolidation suite (SPEC-702): a scripted model and a
service wired to one engine."""

from __future__ import annotations

import json
from collections.abc import Callable
from dataclasses import dataclass, field
from typing import Any

from palaia_hub.consolidation.service import ConsolidationService
from palaia_hub.consolidation.store import ConsolidationStore
from palaia_hub.curator.models import SessionResult
from palaia_hub.curator.session import SessionRequest
from palaia_hub.vault import VaultEngine


@dataclass
class ScriptedRunner:
    """A model stand-in: answers each group with what ``decide`` returns.

    ``decide(request)`` returns a plan dict (printed as JSON after some
    chatter the hub must ignore), a raw string, or a ready SessionResult.
    """

    decide: Callable[[SessionRequest], Any]
    requests: list[SessionRequest] = field(default_factory=list)

    async def run(self, request: SessionRequest) -> SessionResult:
        self.requests.append(request)
        answer = self.decide(request)
        if isinstance(answer, SessionResult):
            return answer
        text = answer if isinstance(answer, str) else json.dumps(answer)
        return SessionResult(
            exit_code=0, stdout=f"Looking at the notes now.\nI will do this:\n{text}\n"
        )


def permalink_of(request: SessionRequest, title: str) -> str:
    """The permalink the prompt shows for the note titled ``title``."""
    for block in request.prompt.split("--- note permalink=")[1:]:
        header, _, text = block.partition("\n")
        if f"title: {title}\n" in text:
            return header.split(" ", 1)[0]
    raise AssertionError(f"no note titled {title!r} in the prompt")


@dataclass
class Harness:
    service: ConsolidationService
    runner: ScriptedRunner
    events: list[tuple[str, dict[str, Any]]]
    busy: dict[str, bool]


def make_service(
    engine: VaultEngine,
    store: ConsolidationStore,
    decide: Callable[[SessionRequest], Any],
    **kwargs: Any,
) -> Harness:
    runner = ScriptedRunner(decide)
    events: list[tuple[str, dict[str, Any]]] = []
    busy: dict[str, bool] = {}

    async def engine_for(name: str) -> VaultEngine:
        if name != engine.name:
            raise LookupError(name)
        return engine

    service = ConsolidationService(
        store,
        engine_for,
        vault_names=lambda: [engine.name],
        runner_for=lambda _settings: runner,
        model_info=lambda _settings: (True, "Scripted test model"),
        publish=lambda event, data: events.append((event, data)),
        import_busy=lambda vault: busy.get(vault, False),
        poll_seconds=0.01,
        **kwargs,
    )
    return Harness(service=service, runner=runner, events=events, busy=busy)
