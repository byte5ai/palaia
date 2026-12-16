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

from palaia_hub.aitools.api import _T as _AITOOLS_API
from palaia_hub.aitools.client import HelperError, HelperUnavailable, describe_failure
from palaia_hub.automations.models import NotificationAction
from palaia_hub.automations.routes import build_automations_router
from palaia_hub.automations.store import AutomationStore
from palaia_hub.credentials.models import ValueField
from palaia_hub.credentials.presets import PRESETS, field_label, preset_description, preset_label
from palaia_hub.gateway.api import _not_saved
from palaia_hub.i18n import LocaleMiddleware, use_locale
from palaia_hub.market.api import build_market_router
from palaia_hub.mcpb.routes import build_mcpb_router
from palaia_hub.messenger.models import (
    BodyTooLargeError,
    InvalidEnvelopeError,
    check_body,
    check_subject,
)
from palaia_hub.telegram.models import BotCheck, TelegramConfigError, normalise_chat_ref
from palaia_hub.upstream.models import (
    UpstreamConfig,
    UpstreamConflictError,
    check_namespace_conflicts,
)
from palaia_hub.upstream.oauth_protocol import OAuthError, RefreshRejectedError, check_endpoint
from palaia_hub.upstream.secrets import SecretStoreError, validate_secret_name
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
            "Für diesen palaia-Server ist kein KI-Werkzeug-Helfer"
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


def test_oauth_protocol_errors_are_kept_to_be_said_in_the_readers_language() -> None:
    with pytest.raises(OAuthError) as caught:
        check_endpoint(
            "http://auth.example.test/x",
            resource_url="https://mcp.example.test",
            what="token address",
        )
    assert str(caught.value) == (
        "the token address 'http://auth.example.test/x' does not use HTTPS. "
        "palaia sends sign-in requests over HTTPS only."
    )
    with use_locale("de"):
        assert str(caught.value).startswith("Die als Token-Adresse angegebene Adresse")
    # What a later reader gets is the message, not the language of the failure.
    assert caught.value.english().startswith("the token address")
    assert caught.value.message.render("fr").startswith(  # type: ignore[union-attr]
        "L'adresse indiquée comme adresse du jeton"
    )
    refused = RefreshRejectedError(OAuthError("x").message)
    assert str(refused) == "x"


def test_secret_store_errors_follow_the_requests_language() -> None:
    with pytest.raises(SecretStoreError) as caught:
        validate_secret_name("not usable!")
    assert str(caught.value).startswith("'not usable!' is not a usable secret name.")
    with use_locale("es"):
        assert str(caught.value).startswith("'not usable!' no es un nombre de secreto válido.")


def test_namespace_conflicts_name_both_claimants_in_the_requests_language() -> None:
    first = UpstreamConfig(
        key="a", kind="http", display_name="A", url="https://a.example.test/mcp", namespace="shared"
    )
    second = first.model_copy(update={"key": "b", "display_name": "B"})
    with pytest.raises(UpstreamConflictError) as caught:
        check_namespace_conflicts([first, second])
    assert "claimed by both upstream 'a' and upstream 'b'" in str(caught.value)
    with use_locale("de"):
        assert "sowohl von dem Upstream 'a' als auch vom Upstream 'b'" in str(caught.value)


async def test_automation_refusal_follows_the_requests_language(tmp_path: Path) -> None:
    app = FastAPI()
    app.include_router(
        build_automations_router(AutomationStore(tmp_path), MagicMock(), MagicMock())
    )
    body = {
        "name": "loop",
        "trigger_event": "automation.fired",
        "action": NotificationAction(title_template="t", body_template="b").model_dump(),
    }
    transport = httpx.ASGITransport(app=LocaleMiddleware(app))
    async with httpx.AsyncClient(transport=transport, base_url="http://hub") as client:
        english = await client.post("/api/automations", json=body)
        german = await client.post("/api/automations", json=body, headers={"Accept-Language": "de"})
    assert english.status_code == german.status_code == 400
    assert english.json()["detail"].startswith("an automation cannot trigger on 'automation.fired'")
    assert german.json()["detail"].startswith("Eine Automation kann nicht auf 'automation.fired'")


def test_messenger_refusals_follow_the_requests_language() -> None:
    with pytest.raises(InvalidEnvelopeError) as empty:
        check_subject("  ")
    assert str(empty.value).startswith("subject is empty.")
    with use_locale("fr"), pytest.raises(InvalidEnvelopeError) as french:
        check_subject("  ")
    assert str(french.value).startswith("L'objet est vide.")
    with use_locale("it"), pytest.raises(BodyTooLargeError) as big:
        check_body("x" * 100_000)
    assert "Il corpo è di 100000 byte UTF-8" in str(big.value)


def test_a_telegram_check_failure_is_said_in_the_language_of_whoever_reads_it() -> None:
    from palaia_hub.telegram.service import _T as telegram_texts

    check = BotCheck.failed(
        checked_at=1.0,
        error="Telegram bot 'ops' names the secret 'tok', ...",
        text=telegram_texts.later("token_missing", key="ops", secret="tok"),
    )
    assert check.model_dump()["error"].startswith("Telegram bot 'ops'")
    with use_locale("de"):
        assert "Telegram-Bot" in check.model_dump()["error"]
        assert check.model_dump_json().count("Telegram-Bot") == 1
    # A check that has nothing of palaia's own words keeps what it was given.
    plain = BotCheck.failed(checked_at=1.0, error="telegram getMe failed (HTTP 401): x")
    with use_locale("de"):
        assert plain.model_dump()["error"] == "telegram getMe failed (HTTP 401): x"
    with use_locale("es"), pytest.raises(TelegramConfigError) as chat:
        normalise_chat_ref("not a chat")
    assert str(chat.value).startswith("'not a chat' no es una referencia de chat válida.")


def test_credential_kinds_and_their_field_labels_follow_the_requests_language() -> None:
    higgsfield = PRESETS["higgsfield"]
    secret = next(f for f in higgsfield.fields if f.key == "secret")
    assert preset_label(higgsfield) == "Higgsfield API"
    assert field_label("higgsfield", secret) == "Key secret"
    with use_locale("fr"):
        assert preset_label(PRESETS["query"]) == "Clé dans l'URL"
        assert preset_description(PRESETS["bearer"]).startswith("Un jeton envoyé")
        assert field_label("higgsfield", secret) == "Secret de clé"
        # A label the owner wrote is shown as written.
        assert field_label("higgsfield", ValueField(key="secret", label="Mine")) == "Mine"
        assert field_label("custom", secret) == "Key secret"


def test_pages_are_named_as_the_dashboard_names_them() -> None:
    with use_locale("de"):
        assert "Einstellungen › KI-Werkzeuge" in _AITOOLS_API("tool_not_installed", label="Codex")
    with use_locale("es"):
        assert "Ajustes › Herramientas de IA" in _AITOOLS_API("tool_signed_out", label="Codex")
    with use_locale("fr"):
        assert "Réglages › Outils d'IA" in _AITOOLS_API("tool_not_installed", label="Codex")
    with use_locale("it"):
        assert "Impostazioni › Strumenti di AI" in _AITOOLS_API("tool_not_installed", label="X")
    assert "Settings › AI tools" in _AITOOLS_API("tool_not_installed", label="Codex")
