"""Local fakes for agent-target tests (issue #1103): no real external call
ever leaves a test. Each fake answers the way the service's documentation
describes it (see the adapters' module docstrings)."""

from __future__ import annotations

import json
from collections.abc import Callable
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

import httpx

from palaia_hub.targets import TargetLedger, TargetService, TargetStore

Handler = Callable[[httpx.Request], httpx.Response]


class Secrets(dict[str, str]):
    """The secret store's one read method."""

    def get(self, name: str, default: Any = None) -> Any:  # type: ignore[override]
        return super().get(name, default)


@dataclass
class Recorder:
    """Every request a fake received, and the handler that answers."""

    handler: Handler
    requests: list[httpx.Request] = field(default_factory=list)

    def __call__(self, request: httpx.Request) -> httpx.Response:
        self.requests.append(request)
        return self.handler(request)

    def json(self, index: int = -1) -> Any:
        return json.loads(self.requests[index].content)


def service(
    tmp_path: Path,
    handler: Handler,
    *,
    secrets: dict[str, str] | None = None,
    events: list[tuple[str, dict[str, Any]]] | None = None,
) -> tuple[TargetService, Recorder]:
    recorder = Recorder(handler)
    client = httpx.AsyncClient(transport=httpx.MockTransport(recorder))

    async def no_sleep(_: float) -> None:
        return None

    svc = TargetService(
        TargetStore(tmp_path / "home"),
        Secrets(secrets or {}),
        TargetLedger(tmp_path / "home" / "targets.sqlite3"),
        client_factory=lambda _private: client,
        publish=(lambda name, data: events.append((name, data))) if events is not None else None,
        base_urls={
            "claude_routine": "https://fake-anthropic.test",
            "claude_managed_agent": "https://fake-anthropic.test",
            "chatgpt_workspace_agent": "https://fake-chatgpt.test",
        },
        sleep=no_sleep,
    )
    return svc, recorder


__all__ = ["Recorder", "Secrets", "service"]
