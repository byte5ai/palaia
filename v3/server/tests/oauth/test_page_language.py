"""Issue 718: the sign-in, consent and error pages speak the browser's language.

The language comes from ``Accept-Language`` (English otherwise); the page
says which one it is in (``<html lang>``, ``Content-Language``) and that it
varies by that header. Protocol words stay as they are: the OAuth error code
on the error page, and every ``error_description`` a client reads.
"""

from __future__ import annotations

from collections.abc import Iterator
from pathlib import Path

import pytest
from fastapi.testclient import TestClient

from palaia_hub.i18n import use_locale
from palaia_hub.oauth.errors import OAuthError
from palaia_hub.oauth.login import CSRF_FIELD, LOGIN_CSRF_COOKIE
from palaia_hub.oauth.routes import _authorize_error_page, _consent_page, _describe_scope
from palaia_hub.oauth.service import ConsentRequired

from .harness import OWNER_USERNAME, Harness, build_harness


@pytest.fixture
def harness(tmp_path: Path) -> Iterator[Harness]:
    built = build_harness(tmp_path)
    try:
        yield built
    finally:
        built.store.close()


def test_the_sign_in_page_and_its_refusal_follow_the_browser(harness: Harness) -> None:
    with TestClient(harness.app, base_url="https://hub.example.test") as client:
        german = client.get("/oauth/login", headers={"Accept-Language": "de-DE,de;q=0.9"})
        english = client.get("/oauth/login", headers={"Accept-Language": "pt-BR"})
        refused = client.post(
            "/oauth/login",
            data={
                "username": OWNER_USERNAME,
                "password": "not-the-password",
                CSRF_FIELD: client.cookies.get(LOGIN_CSRF_COOKIE) or "",
            },
            headers={"Accept-Language": "fr-CH, fr;q=0.9"},
        )
    assert '<html lang="de">' in german.text
    assert "<h1>Bei palaia anmelden</h1>" in german.text
    assert "Passwort vergessen?" in german.text
    assert german.headers["content-language"] == "de"
    assert german.headers["vary"] == "Accept-Language"
    assert '<html lang="en">' in english.text and "Sign in to palaia" in english.text
    assert english.headers["content-language"] == "en"
    assert refused.status_code == 401
    assert '<html lang="fr">' in refused.text
    assert "Se connecter à palaia" in refused.text
    assert "La connexion a échoué. Vérifie le nom d&#x27;utilisateur" in refused.text


def test_a_refused_consent_answer_is_explained_in_the_browsers_language(
    harness: Harness,
) -> None:
    with TestClient(harness.app, base_url="https://hub.example.test") as client:
        page = client.post(
            "/oauth/authorize",
            data={"decision": "allow"},
            headers={"Accept-Language": "es-MX"},
        )
    assert page.status_code == 403
    assert '<html lang="es">' in page.text
    assert "<h1>No se puede continuar</h1>" in page.text
    assert "No se pudo confirmar que esta respuesta" in page.text
    # The OAuth error code stays the protocol's.
    assert "<code>invalid_request</code>" in page.text
    assert page.headers["content-language"] == "es"


def test_an_error_without_a_translation_is_introduced_in_the_browsers_language() -> None:
    detail = "'grant_types' must be a list."
    with use_locale("it"):
        body = bytes(_authorize_error_page(OAuthError("invalid_client_metadata", detail)).body)
    page = body.decode("utf-8")
    assert "Impossibile continuare" in page
    assert "palaia non può accettare questa richiesta" in page
    assert "&#x27;grant_types&#x27; must be a list." in page
    english = bytes(_authorize_error_page(OAuthError("invalid_client_metadata", detail)).body)
    assert "Here is what went wrong" not in english.decode("utf-8")


def test_a_translated_error_keeps_its_english_for_the_protocol() -> None:
    from palaia_hub.oauth.cimd import match_redirect_uri

    with pytest.raises(OAuthError) as caught, use_locale("de"):
        match_redirect_uri(["https://app.example/cb"], "https://evil.example/cb")
    error = caught.value
    assert error.body() == {
        "error": "invalid_redirect_uri",
        "error_description": (
            "the redirect_uri does not exactly match one this client registered."
        ),
    }
    with use_locale("de"):
        assert error.human().startswith("Die redirect_uri stimmt mit keiner überein")
    assert error.human() == error.description


def test_the_consent_page_is_drawn_in_the_browsers_language() -> None:
    outcome = ConsentRequired(
        client_id="https://app.example/client.json",
        client_name="Claude <Desktop>",
        redirect_uri="https://app.example/cb",
        audience="https://hub.example.test/mcp/alpha",
        scopes=("vault:work:read", "telegram:send"),
        params={"client_id": "https://app.example/client.json"},
        admin_requested=True,
    )
    with use_locale("it"):
        page = _consent_page(outcome, csrf="x")
    assert '<html lang="it">' in page
    assert "<h1>Consentire questa app di AI?</h1>" in page
    assert "<strong>Claude &lt;Desktop&gt;</strong> vuole usare il tuo palaia" in page
    assert "Leggere la memoria «work»" in page
    assert "Inviare tramite i tuoi bot Telegram" in page
    assert "Lascia che questa app gestisca palaia" in page
    assert "L&#x27;app l&#x27;ha chiesto" in page or "L'app l'ha chiesto" in page
    assert ">Consenti</button>" in page and ">Nega</button>" in page
    assert 'value="allow"' in page and 'value="deny"' in page


def test_a_scope_reads_as_a_sentence_in_every_language() -> None:
    with use_locale("de"):
        assert _describe_scope("vault:work:write") == "In das Gedächtnis „work“ speichern"
        assert _describe_scope("stash:read") == "Den gemeinsamen Zwischenspeicher lesen"
        assert _describe_scope("unknown:thing") == "unknown:thing"


def test_the_consent_page_names_the_host_the_browser_goes_to() -> None:
    """Also for an app registered before such a return address was refused."""
    outcome = ConsentRequired(
        client_id="app",
        client_name="App",
        redirect_uri="https://known.example@other.example/cb",
        audience="https://hub.example.test/mcp/alpha",
        scopes=(),
        params={},
        admin_requested=False,
    )
    page = _consent_page(outcome, csrf="x")
    assert "https://other.example" in page
    assert "known.example" not in page
