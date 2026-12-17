"""Issue 718: what the Agents page shows from the server follows its language.

The texts themselves are checked for completeness in ``test_i18n.py``; this
checks that an agent's errors and its summary are picked by the request's
``Accept-Language`` and stay English without one (an MCP call).
"""

from __future__ import annotations

import httpx
import pytest
from fastapi import FastAPI

from palaia_hub.agents import build_agents_router
from palaia_hub.i18n import LocaleMiddleware

from .conftest import Harness

pytestmark = pytest.mark.anyio


def _client(harness: Harness) -> httpx.AsyncClient:
    app = FastAPI()
    app.add_middleware(LocaleMiddleware)
    app.include_router(build_agents_router(harness.service))
    return httpx.AsyncClient(transport=httpx.ASGITransport(app=app), base_url="http://hub")


async def _detail(client: httpx.AsyncClient, url: str, language: str | None, **kw: object) -> str:
    headers = {"Accept-Language": language} if language else {}
    method = "POST" if "json" in kw else "GET"
    response = await client.request(method, url, headers=headers, **kw)  # type: ignore[arg-type]
    assert response.status_code >= 400, response.text
    return str(response.json()["detail"])


async def test_an_unknown_agent_is_reported_in_the_pages_language(harness: Harness) -> None:
    async with _client(harness) as client:
        url = "/api/agents/nope"
        assert await _detail(client, url, None) == "there is no agent 'nope'."
        assert "keinen Agenten 'nope'" in await _detail(client, url, "de-DE,de;q=0.9")
        assert "'nope'" in await _detail(client, url, "fr")
        assert await _detail(client, url, "fr") != await _detail(client, url, None)


async def test_a_bad_schedule_and_the_summary_follow_the_language(harness: Harness) -> None:
    bad = {"name": "watcher", "changes": {**_base(), "triggers": {"schedule": ["0 25 * * *"]}}}
    good = {"name": "watcher", "changes": _base()}
    async with _client(harness) as client:
        english = await _detail(client, "/api/agents/_preview", None, json=bad)
        italian = await _detail(client, "/api/agents/_preview", "it", json=bad)
        assert "0-23" in english and "0-23" in italian
        assert english != italian
        german = await client.post(
            "/api/agents/_preview", json=good, headers={"Accept-Language": "de"}
        )
        plain = await client.post("/api/agents/_preview", json=good)
    assert german.status_code == plain.status_code == 200, german.text
    assert german.json()["summary"].startswith("Agent „watcher“")
    assert plain.json()["summary"].startswith("Agent “watcher”")
    assert "Sonst nichts" in german.json()["summary"]
    assert "Tools:" in plain.json()["summary"]


def _base() -> dict[str, object]:
    return {
        "purpose": "Watch a page.",
        "instructions": "Look at the page and say what changed.",
        "tools": {"memory": "watch"},
    }
