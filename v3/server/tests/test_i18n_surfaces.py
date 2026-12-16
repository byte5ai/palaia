"""Issue 718: the add-on, upstream, gateway, automation, bundle and AI-tool
surfaces answer in the language the request asks for (``Accept-Language``).

One or two representative texts per area; every catalog's completeness is
checked by ``test_i18n.py``.
"""

from __future__ import annotations

import errno
from pathlib import Path
from unittest.mock import AsyncMock, MagicMock

import httpx
import pytest
from fastapi import FastAPI

from palaia_hub.aitools.client import HelperError, HelperUnavailable, describe_failure
from palaia_hub.automations.routes import build_automations_router
from palaia_hub.gateway.api import _not_saved
from palaia_hub.i18n import LocaleMiddleware, use_locale
from palaia_hub.market.api import build_market_router
from palaia_hub.mcpb.routes import build_mcpb_router
from palaia_hub.upstream.models import UpstreamConfig
from palaia_hub.upstream.service import UpstreamService

pytestmark = pytest.mark.anyio


async def _get(app: FastAPI, path: str, language: str | None) -> httpx.Response:
    headers = {"Accept-Language": language} if language else {}
    transport = httpx.ASGITransport(app=LocaleMiddleware(app))
    async with httpx.AsyncClient(transport=transport, base_url="http://hub") as client:
        return await client.get(path, headers=headers)


@pytest.mark.parametrize(
    ("language", "expected"),
    [
        (None, "palaia's marketplace has no source 'registry'."),
        ("de", "Der Marktplatz von palaia hat keine Quelle 'registry'."),
        ("fr", "La place de marché de palaia n'a pas de source 'registry'."),
    ],
)
async def test_market_refusal_follows_the_requests_language(
    language: str | None, expected: str
) -> None:
    app = FastAPI()
    app.include_router(build_market_router(MagicMock()))
    response = await _get(app, "/api/market/search?source=registry", language)
    assert response.status_code == 400
    assert response.json()["detail"].startswith(expected)


async def test_market_unknown_entry_follows_the_requests_language() -> None:
    service = MagicMock()
    service.get_entry = AsyncMock(return_value=None)
    app = FastAPI()
    app.include_router(build_market_router(service))
    response = await _get(app, "/api/market/entry/nope", "es")
    assert response.status_code == 404
    assert response.json()["detail"].startswith("El mercado de palaia no tiene ningún complemento")


async def test_automation_not_found_follows_the_requests_language() -> None:
    store = MagicMock()
    store.get.return_value = None
    app = FastAPI()
    app.include_router(build_automations_router(store, MagicMock(), MagicMock()))
    english = await _get(app, "/api/automations/x1", None)
    italian = await _get(app, "/api/automations/x1", "it")
    assert english.json()["detail"] == "no automation with id 'x1'"
    assert italian.json()["detail"] == "Nessuna automazione con l'id 'x1'."


async def test_bundle_without_authentication_follows_the_requests_language(tmp_path: Path) -> None:
    app = FastAPI()
    app.include_router(
        build_mcpb_router(
            vault_registry=MagicMock(), token_store=None, oauth_server=None, home=tmp_path
        )
    )
    response = await _get(app, "/api/connect/mcpb", "de")
    assert response.status_code == 501
    assert response.json()["detail"].startswith("Es ist keine Anmeldemethode für Clients")


def test_gateway_save_failure_follows_the_requests_language() -> None:
    full = OSError(errno.ENOSPC, "no space")
    with use_locale("fr"):
        assert "le disque est plein" in str(_not_saved(full).detail)
    assert "the disk is full" in str(_not_saved(full).detail)


def test_ai_tool_helper_failures_follow_the_requests_language() -> None:
    busy = HelperError("busy", "internal wording")
    with use_locale("de"):
        assert describe_failure(busy).detail.startswith("palaia installiert dieses Tool gerade")
        assert describe_failure(HelperUnavailable("")).detail.startswith(
            "Für diesen palaia-Server ist kein KI-Tool-Helfer"
        )
    failure = describe_failure(busy)
    assert failure.code == "busy"
    assert failure.detail.startswith("palaia is already installing")


def test_upstream_status_follows_the_requests_language() -> None:
    config = UpstreamConfig(
        key="docs", kind="http", display_name="Docs", url="https://docs.example.test/mcp"
    )
    status = UpstreamService([config]).status("docs")
    assert status.detail == "Not checked yet."
    with use_locale("it"):
        assert status.localized_detail == "Non ancora controllato."
    with use_locale("de"):
        assert status.localized_detail == "Noch nicht geprüft."
