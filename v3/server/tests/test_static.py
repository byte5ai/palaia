"""Tests for the SPEC-109 static dashboard serving + SPA fallback."""

from __future__ import annotations

from pathlib import Path

import pytest
from fastapi.testclient import TestClient

from palaia_hub.app import create_app
from palaia_hub.config import HubConfig
from palaia_hub.oauth import AuthorizationServer
from palaia_hub.static import WEB_DIST_ENV, _default_dist_dir, resolve_dist_dir


def test_default_dist_dir_points_at_v3_web_dist_not_v3_server_web_dist() -> None:
    """Regression test for a real bug (SPEC-110): every other test here
    sets ``PALAIA_WEB_DIST``, so the *unoverridden* default path was never
    checked and silently pointed one directory short (``v3/server/web/dist``
    instead of ``v3/web/dist``) — a zero-config ``palaia serve`` would
    never find or serve the dashboard build at all.
    """
    default = _default_dist_dir()
    assert default.name == "dist"
    assert default.parent.name == "web"
    assert default.parent.parent.name == "v3"


def _make_fake_build(tmp_path: Path) -> Path:
    dist = tmp_path / "dist"
    dist.mkdir()
    (dist / "index.html").write_text(
        "<!doctype html><title>palaia</title><div id='root'></div>", encoding="utf-8"
    )
    assets = dist / "assets"
    assets.mkdir()
    (assets / "app.js").write_text("console.log('ok')", encoding="utf-8")
    return dist


def test_no_build_means_no_mount_and_no_error(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path
) -> None:
    monkeypatch.setenv(WEB_DIST_ENV, str(tmp_path / "does-not-exist"))
    app = create_app(HubConfig())
    client = TestClient(app)

    assert resolve_dist_dir() is None
    # /api/health still works — a missing frontend build never breaks the API.
    assert client.get("/api/health").status_code == 200
    # And a random path 404s rather than being served by anything.
    assert client.get("/some/deep/link").status_code == 404


def test_build_present_serves_index_and_assets(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path
) -> None:
    dist = _make_fake_build(tmp_path)
    monkeypatch.setenv(WEB_DIST_ENV, str(dist))
    app = create_app(HubConfig())
    client = TestClient(app)

    root = client.get("/")
    assert root.status_code == 200
    assert "palaia" in root.text

    asset = client.get("/assets/app.js")
    assert asset.status_code == 200
    assert "console.log" in asset.text


def test_the_page_is_asked_for_again_after_an_update(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path
) -> None:
    """A browser that keeps ``index.html`` opens the old dashboard on the new hub."""
    monkeypatch.setenv(WEB_DIST_ENV, str(_make_fake_build(tmp_path)))
    client = TestClient(create_app(HubConfig()))
    for path in ("/", "/index.html", "/memories/import"):
        assert client.get(path).headers["cache-control"] == "no-cache", path
    assert "cache-control" not in client.get("/assets/app.js").headers


def test_deep_link_falls_back_to_index_html(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path
) -> None:
    dist = _make_fake_build(tmp_path)
    monkeypatch.setenv(WEB_DIST_ENV, str(dist))
    app = create_app(HubConfig())
    client = TestClient(app)

    response = client.get("/explorer/some-note-id")

    assert response.status_code == 200
    assert "palaia" in response.text


def test_unregistered_api_path_404s_even_with_a_build_mounted(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path
) -> None:
    """Regression test (SPEC-110): an opt-in endpoint whose backing store
    was never given to ``create_app()`` (no ``vault_registry``, no
    ``token_store``) has no route at all — before this fix, such a path
    still matched the SPA mount at "/" and silently got ``index.html``
    back with a 200, masking a disabled feature as if it were a page.
    """
    dist = _make_fake_build(tmp_path)
    monkeypatch.setenv(WEB_DIST_ENV, str(dist))
    app = create_app(HubConfig())
    client = TestClient(app)

    response = client.get("/api/vaults")

    assert response.status_code == 404
    assert "palaia" not in response.text


def test_unregistered_mcp_path_404s_even_with_a_build_mounted(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path
) -> None:
    """Same regression, for the gateway's ``/mcp/*`` mount namespace when
    no gateway is given to ``create_app()`` at all."""
    dist = _make_fake_build(tmp_path)
    monkeypatch.setenv(WEB_DIST_ENV, str(dist))
    app = create_app(HubConfig())
    client = TestClient(app)

    response = client.get("/mcp/default/")

    assert response.status_code == 404
    assert "palaia" not in response.text


def test_unregistered_oauth_path_404s_even_with_a_build_mounted(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path
) -> None:
    """Same regression, for the SPEC-203/204 authorization server's
    surface: no ``oauth_server`` given to ``create_app()`` means no
    ``/oauth/*`` route exists at all, so an unregistered one (or, with an
    IdP configured, the deliberately-absent ``/oauth/login``) must 404 —
    not silently come back as the dashboard shell with a 200, which would
    mask SPEC-204's "one door only" rule from ever actually taking effect
    on a hub that has run ``npm run build``.
    """
    dist = _make_fake_build(tmp_path)
    monkeypatch.setenv(WEB_DIST_ENV, str(dist))
    app = create_app(HubConfig())
    client = TestClient(app)

    response = client.get("/oauth/login")

    assert response.status_code == 404
    assert "palaia" not in response.text


def test_unregistered_telegram_path_404s_even_with_a_build_mounted(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path
) -> None:
    """Same regression, for the Telegram connector's webhook surface (issue
    #439): a hub with no ``telegram:`` section has no ``/telegram/*`` route
    at all, and an unmatched path there must 404 — never come back as the
    dashboard shell, which would read as "delivered" to anything that only
    checks the status code."""
    dist = _make_fake_build(tmp_path)
    monkeypatch.setenv(WEB_DIST_ENV, str(dist))
    app = create_app(HubConfig())
    client = TestClient(app)

    for response in (
        client.get("/telegram/webhook/support"),
        client.post("/telegram/webhook/support", json={"update_id": 1}),
    ):
        assert response.status_code == 404
        assert "palaia" not in response.text


def test_an_unknown_discovery_path_404s_even_with_a_build_mounted(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path
) -> None:
    """``/.well-known`` belongs to the hub, and the cloud entry lets all of it
    through: an unknown path there must 404, never hand the dashboard shell
    to the internet — while the real discovery documents still answer."""
    dist = _make_fake_build(tmp_path)
    monkeypatch.setenv(WEB_DIST_ENV, str(dist))
    config = HubConfig(
        mode="cloud",
        host="127.0.0.1",
        oauth={"enabled": True, "issuer": "https://hub.example.test"},  # type: ignore[arg-type]
    )
    server = AuthorizationServer.build(config, {"default": ["vault:work:read"]}, home=tmp_path)
    try:
        client = TestClient(create_app(config, home=tmp_path, oauth_server=server))
        for headers in ({}, {"x-palaia-entry": "cloud"}):
            for path in ("/.well-known/nonexistent", "/.well-known"):
                response = client.get(path, headers=headers)
                assert response.status_code == 404, (path, headers)
                assert "id='root'" not in response.text, (path, headers)
            found = client.get("/.well-known/oauth-authorization-server", headers=headers)
            assert found.status_code == 200
            assert found.json()["issuer"] == "https://hub.example.test"
    finally:
        server.store.close()


def test_the_dashboards_own_telegram_address_gets_the_spa(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path
) -> None:
    """Issue #570: ``/telegram`` is a dashboard address (it redirects to
    Settings › Telegram in the SPA). Only ``/telegram/webhook`` belongs to the
    hub; a reload or a bookmark of ``/telegram`` used to be a blank 404."""
    dist = _make_fake_build(tmp_path)
    monkeypatch.setenv(WEB_DIST_ENV, str(dist))
    app = create_app(HubConfig())
    client = TestClient(app)

    for path in ("/telegram", "/telegram/", "/settings/telegram"):
        response = client.get(path)
        assert response.status_code == 200, path
        assert "<div id='root'>" in response.text, path


def test_api_routes_are_never_shadowed_by_the_spa_fallback(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path
) -> None:
    dist = _make_fake_build(tmp_path)
    monkeypatch.setenv(WEB_DIST_ENV, str(dist))
    app = create_app(HubConfig())
    client = TestClient(app)

    health = client.get("/api/health")
    assert health.status_code == 200
    assert health.headers["content-type"].startswith("application/json")
    assert health.json()["status"] == "ok"
