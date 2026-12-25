"""The health monitor when an external server goes away or the hub stops
while a pass is out."""

from __future__ import annotations

import asyncio

import pytest

from palaia_hub.upstream.models import UpstreamConfig
from palaia_hub.upstream.monitor import UpstreamHealthMonitor
from palaia_hub.upstream.service import UpstreamService, UpstreamStatus

pytestmark = pytest.mark.anyio


def _upstream(key: str) -> UpstreamConfig:
    return UpstreamConfig(key=key, kind="http", display_name=key, url=f"http://{key}.invalid/mcp/")


class _Client:
    """A connection whose answer comes only once ``answer`` is set."""

    def __init__(self, asked: asyncio.Event, answer: asyncio.Event) -> None:
        self._asked, self._answer = asked, answer

    async def __aenter__(self) -> _Client:
        self._asked.set()
        try:
            await self._answer.wait()
        except asyncio.CancelledError:
            # What a transport does with a cancellation while it closes.
            raise RuntimeError("the connection was closed") from None
        return self

    async def __aexit__(self, *_: object) -> None:
        return None

    async def list_tools(self) -> list[object]:
        return []


async def _asking(
    monkeypatch: pytest.MonkeyPatch, *keys: str
) -> tuple[UpstreamService, asyncio.Event, asyncio.Event]:
    service = UpstreamService([_upstream(key) for key in keys])
    asked, answer = asyncio.Event(), asyncio.Event()

    async def client_for(_config: UpstreamConfig) -> _Client:
        return _Client(asked, answer)

    monkeypatch.setattr(service, "_client_for", client_for)
    return service, asked, answer


async def test_one_removed_during_a_pass_does_not_end_it(monkeypatch: pytest.MonkeyPatch) -> None:
    service, asked, answer = await _asking(monkeypatch, "gone", "stays")
    monitor = UpstreamHealthMonitor(service)
    running = asyncio.create_task(monitor.probe_once())
    await asked.wait()
    await service.unregister("gone")
    answer.set()
    assert await asyncio.wait_for(running, 5) == ["stays"]
    statuses: list[UpstreamStatus] = service.statuses()
    assert [(status.key, status.up) for status in statuses] == [("stays", True)]


@pytest.mark.parametrize("removed", [False, True])
async def test_the_hub_stops_while_a_pass_is_out(
    monkeypatch: pytest.MonkeyPatch, removed: bool
) -> None:
    service, asked, _answer = await _asking(monkeypatch, "gone", "stays")
    monitor = UpstreamHealthMonitor(service, interval=600)
    await monitor.start()
    await asked.wait()
    if removed:
        await service.unregister("gone")
    # Not wait_for: aclose takes its cancellation for the monitor's own.
    closing = asyncio.create_task(monitor.aclose())
    done, _ = await asyncio.wait({closing}, timeout=5)
    closing.cancel()
    assert done
