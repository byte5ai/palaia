"""Issue #1284: on the assembled hub a capture reaches the bus, so an
automation on "A note is captured" starts, whether the memory was there at
the start or created in the running hub. The service alone always could
publish the event; the hub never gave it anywhere to publish to."""

from __future__ import annotations

import asyncio
import time
from collections.abc import AsyncIterator, Callable
from contextlib import asynccontextmanager
from pathlib import Path
from typing import Any

import httpx
import pytest
from fastmcp import Client

from palaia_hub.config import load_config
from palaia_hub.events import Envelope
from palaia_hub.serve import ProductionApp, build_production_app
from palaia_hub.vault import VaultRegistry

_CAPTURE = {
    "what_it_concerns": "API rate limit",
    "why_keep": "Chosen on purpose.",
    "content": "Ingest is capped at 100 requests a minute.",
}


@asynccontextmanager
async def _hub(home: Path) -> AsyncIterator[tuple[ProductionApp, httpx.AsyncClient]]:
    production = await build_production_app(load_config(home=home), home=home)
    try:
        async with (
            production.app.router.lifespan_context(production.app),
            httpx.AsyncClient(
                transport=httpx.ASGITransport(app=production.app), base_url="http://testserver"
            ) as http,
        ):
            yield production, http
    finally:
        await production.dynamic_gateway.aclose()
        for store in (
            production.stash_store,
            production.directory_store,
            production.messenger_store,
        ):
            if store is not None:
                store.close()


async def _until(condition: Callable[[], Any], seconds: float = 10.0) -> None:
    end = time.monotonic() + seconds
    while not condition():
        assert time.monotonic() < end, "it never happened"
        await asyncio.sleep(0.02)


async def _capture(production: ProductionApp, vault: str) -> None:
    async with Client(production.dynamic_gateway.profile_servers["default"]) as client:
        await client.call_tool(f"{vault}_memory_capture", _CAPTURE)


@pytest.mark.anyio
@pytest.mark.parametrize("created", ["before the start", "in the running hub"])
async def test_a_capture_starts_the_automation_on_it(tmp_path: Path, created: str) -> None:
    if created == "before the start":
        await VaultRegistry(tmp_path).create("work", tmp_path / "vaults" / "work", purpose="Work.")
    async with _hub(tmp_path) as (production, http):
        if created == "in the running hub":
            made = await http.post("/api/vaults", json={"key": "work", "purpose": "Work."})
            assert made.status_code == 200, made.text
        rule = await http.post(
            "/api/automations",
            json={
                "name": "Tell me",
                "trigger_event": "inbox.captured",
                "action": {
                    "kind": "notification",
                    "title_template": "Captured: {{data.title}} in {{vault}}",
                },
            },
        )
        assert rule.status_code == 200, rule.text

        await _capture(production, "work")

        titles: list[str] = []

        async def _notified() -> bool:
            listed = (await http.get("/api/notifications")).json()
            entries = listed["notifications"] if isinstance(listed, dict) else listed
            titles[:] = [entry["title"] for entry in entries]
            return any(title.startswith("Captured:") for title in titles)

        end = time.monotonic() + 10
        while not await _notified():
            assert time.monotonic() < end, titles
            await asyncio.sleep(0.05)
        assert titles.count("Captured: API rate limit in work") == 1


@pytest.mark.anyio
async def test_a_note_an_automation_captures_is_announced_but_starts_no_automation(
    tmp_path: Path,
) -> None:
    """The recipe that copies a capture into another memory: its own copy is
    a capture too. It is announced (tidying up files it), but no automation
    answers it, or the two would go on forever."""
    registry = VaultRegistry(tmp_path)
    for key in ("work", "archive"):
        await registry.create(key, tmp_path / "vaults" / key, purpose=key)
    async with _hub(tmp_path) as (production, http):
        captured: list[Envelope] = []
        production.event_bus.on(
            lambda event: captured.append(event) if event.event == "inbox.captured" else None
        )
        rule = await http.post(
            "/api/automations",
            json={
                "name": "Copy",
                "trigger_event": "inbox.captured",
                "action": {
                    "kind": "memory_write",
                    "vault": "archive",
                    "what_it_concerns_template": "Copy of {{data.title}}",
                    "why_keep_template": "Kept twice.",
                    "content_template": "{{data.title}}",
                },
            },
        )
        assert rule.status_code == 200, rule.text

        await _capture(production, "work")
        await _until(lambda: len(captured) == 2)

        assert [event.vault for event in captured] == ["work", "archive"]
        await asyncio.sleep(1.5)  # longer than the dispatcher's pass
        assert len(captured) == 2


@pytest.mark.anyio
async def test_a_memory_created_in_the_running_hub_publishes_its_index_events(
    tmp_path: Path,
) -> None:
    async with _hub(tmp_path) as (production, http):
        seen: list[Envelope] = []
        production.event_bus.on(seen.append)
        made = await http.post("/api/vaults", json={"key": "fresh", "purpose": "New."})
        assert made.status_code == 200, made.text

        await production.indexes["fresh"].reindex()

        assert [event.vault for event in seen if event.event == "index.reindexed"][-1] == "fresh"
