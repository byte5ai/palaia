"""Issue 718: the hub's guards refuse in the language the request asks for.

The sign-in gate, the cross-site guard and the cloud entry answer before any
route runs; their sentences still follow ``Accept-Language`` (the dashboard
sends its page language there), and stay English without one. Machine codes
(``error``) do not change.
"""

from __future__ import annotations

from pathlib import Path

from fastapi.testclient import TestClient

from palaia_hub.app import create_app
from palaia_hub.config import HubConfig

from .conftest import build_hub


def test_the_sign_in_gate_asks_in_the_dashboards_language(tmp_path: Path) -> None:
    hub = build_hub(tmp_path)
    client = TestClient(hub.app)
    german = client.get("/api/auth/tokens", headers={"Accept-Language": "de"})
    english = client.get("/api/auth/tokens")
    assert german.status_code == 401
    assert german.json()["detail"].startswith("Bitte melde dich an, um weiterzumachen.")
    assert english.json()["detail"].startswith("Please sign in to continue.")


def test_the_cross_site_guard_refuses_in_the_requests_language(tmp_path: Path) -> None:
    hub = build_hub(tmp_path, mode="locked", require_sign_in=False)
    client = TestClient(hub.app)
    refused = client.post(
        "/api/mode",
        json={},
        headers={"Accept-Language": "fr-FR,fr;q=0.9", "Sec-Fetch-Site": "cross-site"},
    )
    assert refused.status_code == 403
    assert refused.json()["detail"].startswith("Cette modification vient d'un autre site web.")


def test_the_cloud_entry_refuses_a_browser_in_its_language(tmp_path: Path) -> None:
    config = HubConfig(mode="locked", host="127.0.0.1", auth_enabled=True)  # type: ignore[arg-type]
    client = TestClient(create_app(config, home=tmp_path))
    cloud = {"x-palaia-entry": "cloud"}
    browser = client.get("/oauth/login", headers={**cloud, "Accept-Language": "es"})
    agent = client.get("/oauth/login", headers=cloud)
    assert browser.status_code == 403
    assert browser.json()["error"] == "cloud_access_off"
    assert browser.json()["error_description"].startswith(
        "Este hub de palaia no acepta conexiones desde internet."
    )
    assert "turn on cloud access in the dashboard" in agent.json()["error_description"]


def test_a_quiet_422_names_the_problem_in_the_requests_language() -> None:
    from palaia_hub.i18n import use_locale
    from palaia_hub.security.quiet_validation import describe_errors

    errors = [
        {"type": "missing", "loc": ("body", "name")},
        {"type": "json_invalid", "loc": ("body",)},
    ]
    with use_locale("de"):
        assert describe_errors(errors, ["name"]) == (
            "'name' fehlt. Der Inhalt der Anfrage ist kein gültiges JSON."
        )
    assert describe_errors(errors, ["name"]) == (
        "'name' is missing. The request body is not valid JSON."
    )
