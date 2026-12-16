"""SPEC-501 acceptance, end to end through the real REST surface:
"mocked GHCR answers drive 'up to date'/'update available'/'cannot check'
states end-to-end into the dashboard banner", "channel plumbed", and the
amendment of 2026-12-09: the update channel and the update button's routes
(``palaia_hub.update_api``), behind the admin session like every other
settings route. ``test_update.py``/``test_update_channels.py`` cover the
check itself, ``test_update_service.py`` the service behind these routes.
"""

from __future__ import annotations

import json
from pathlib import Path
from typing import Any

import pytest
from fastapi.testclient import TestClient

import palaia_hub.update_service as service_module
from palaia_hub.admin_session import CSRF_HEADER
from palaia_hub.app import create_app
from palaia_hub.config import DEFAULT_CONFIG_TEMPLATE, HubConfig, OAuthSettings, load_config
from palaia_hub.oauth import AuthorizationServer, set_owner_password
from palaia_hub.oauth.login import CSRF_COOKIE, SESSION_COOKIE
from palaia_hub.update import UpdateCheckResult, update_guidance
from palaia_hub.update_service import REQUEST_FILE, STATUS_FILE, TAKEN_FILE, UPDATER_FILE


def _fake_check(seen_channels: list[str], **fields: Any):
    """Stands in for the registry: records the channel each check used and
    answers with ``fields`` on top of an up-to-date result."""

    async def _check(*, channel, current_version, deployment, **_ignored):  # noqa: ANN001, ANN003
        seen_channels.append(channel)
        values: dict[str, Any] = {
            "state": "up_to_date",
            "channel": channel,
            "current_version": current_version,
            "latest_version": current_version,
            "checked_at": 1.0,
            "deployment": deployment,
            "guidance": update_guidance(deployment),
        }
        values.update(fields)
        return UpdateCheckResult(**values)

    return _check


@pytest.fixture
def home(tmp_path: Path) -> Path:
    hub_home = tmp_path / "home"
    hub_home.mkdir()
    # A release image: an edge image is never version-checked.
    config = DEFAULT_CONFIG_TEMPLATE.replace("\nchannel: edge\n", "\nchannel: stable\n")
    assert config != DEFAULT_CONFIG_TEMPLATE
    (hub_home / "config.yaml").write_text(config, encoding="utf-8")
    return hub_home


def test_update_available_reaches_the_rest_response(
    monkeypatch: pytest.MonkeyPatch, home: Path
) -> None:
    seen: list[str] = []
    guidance = update_guidance("compose", version="0.2.0", tag="stable")
    monkeypatch.setattr(
        service_module,
        "check_for_update",
        _fake_check(
            seen,
            state="update_available",
            current_version="0.1.0",
            latest_version="0.2.0",
            latest_tag="stable",
            guidance=guidance,
        ),
    )

    app = create_app(HubConfig(channel="stable", deployment="compose"), home=home)
    response = TestClient(app).get("/api/update/check")

    assert response.status_code == 200
    body = response.json()
    assert body["state"] == "update_available"
    assert body["latest_version"] == "0.2.0"
    assert body["latest_tag"] == "stable"
    assert body["image_channel"] == "stable"
    assert body["updater_present"] is False
    assert body["guidance"] == {
        "kind": "command",
        "message": guidance.message,
        "commands": list(guidance.commands),
        "docs_url": "https://palaia.byte5.ai/docs/install/#later-updating",
        "windows_commands": list(guidance.windows_commands),
    }
    assert body["guidance"]["windows_commands"]  # compose: sed and awk are not on Windows
    assert seen == ["stable"]


@pytest.mark.parametrize("image_channel", ["stable", "beta"])
@pytest.mark.parametrize("update_channel", ["stable", "beta"])
def test_the_check_follows_the_update_channel_not_the_image_channel(
    monkeypatch: pytest.MonkeyPatch, home: Path, image_channel: str, update_channel: str
) -> None:
    seen: list[str] = []
    monkeypatch.setattr(service_module, "check_for_update", _fake_check(seen))
    config = HubConfig(channel=image_channel, update_channel=update_channel)  # type: ignore[arg-type]

    response = TestClient(create_app(config, home=home)).get("/api/update/check")

    assert response.status_code == 200
    assert response.json()["channel"] == update_channel
    assert response.json()["image_channel"] == image_channel
    assert seen == [update_channel]


def test_cannot_check_is_a_200_state_not_an_error_page(
    monkeypatch: pytest.MonkeyPatch, home: Path
) -> None:
    seen: list[str] = []
    monkeypatch.setattr(
        service_module,
        "check_for_update",
        _fake_check(
            seen,
            state="cannot_check",
            latest_version=None,
            reason="network error: no route to host",
        ),
    )

    response = TestClient(create_app(HubConfig(channel="stable"), home=home)).get(
        "/api/update/check"
    )

    assert response.status_code == 200
    body = response.json()
    assert body["state"] == "cannot_check"
    assert body["latest_version"] is None
    assert "network error" in body["reason"]


def test_switching_the_channel_through_the_api_applies_to_the_next_check(
    monkeypatch: pytest.MonkeyPatch, home: Path
) -> None:
    seen: list[str] = []
    monkeypatch.setattr(service_module, "check_for_update", _fake_check(seen))
    client = TestClient(create_app(load_config(home), home=home))

    assert client.get("/api/update/status").json()["update_channel"] == "stable"
    client.get("/api/update/check")
    switched = client.put("/api/update/channel", json={"update_channel": "beta"})
    client.get("/api/update/check")

    assert switched.status_code == 200
    assert switched.json()["update_channel"] == "beta"
    assert seen == ["stable", "beta"]
    assert load_config(home).update_channel == "beta"


@pytest.mark.parametrize("body", [{"update_channel": "edge"}, {"update_channel": ""}, {}])
def test_an_unknown_channel_is_a_422_and_changes_nothing(home: Path, body: dict) -> None:
    client = TestClient(create_app(load_config(home), home=home))
    assert client.put("/api/update/channel", json=body).status_code == 422
    assert load_config(home).update_channel == "stable"


def test_status_reports_updater_pending_request_and_last_run(home: Path) -> None:
    host = home / "host"
    host.mkdir()
    client = TestClient(create_app(load_config(home), home=home))

    bare = client.get("/api/update/status").json()
    assert bare["updater"] is None
    assert bare["pending"] is None
    assert bare["last_run"] is None

    (host / UPDATER_FILE).write_text('{"kind": "pi", "updater_version": 1}', encoding="utf-8")
    (host / TAKEN_FILE).write_text(
        json.dumps({"action": "update", "version": "3.1.0", "request_id": "r1"}),
        encoding="utf-8",
    )
    (host / STATUS_FILE).write_text(
        json.dumps({"request_id": "r1", "state": "running", "version": "3.1.0"}),
        encoding="utf-8",
    )
    body = client.get("/api/update/status").json()
    assert body["updater"] == {"kind": "pi", "updater_version": 1}
    assert body["pending"]["taken"] is True
    assert body["pending"]["request_id"] == "r1"
    assert body["last_run"]["state"] == "running"
    assert body["last_run"]["log_tail"] == []


def test_install_writes_the_request_when_the_update_is_on_offer(
    monkeypatch: pytest.MonkeyPatch, home: Path
) -> None:
    seen: list[str] = []
    monkeypatch.setattr(
        service_module,
        "check_for_update",
        _fake_check(seen, state="update_available", latest_version="9.9.9"),
    )
    (home / "host").mkdir()
    (home / "host" / UPDATER_FILE).write_text('{"kind": "installer", "updater_version": 1}')
    client = TestClient(create_app(load_config(home), home=home))

    # No check has run in this process yet: the route checks first.
    response = client.post("/api/update/install", json={"version": "9.9.9"})

    assert response.status_code == 200, response.text
    request = json.loads((home / "host" / REQUEST_FILE).read_text(encoding="utf-8"))
    assert request["version"] == "9.9.9"
    assert request["request_id"] == response.json()["request_id"]
    assert seen == ["stable"]

    again = client.post("/api/update/install", json={"version": "9.9.9"})
    assert again.status_code == 409
    assert again.json()["detail"]["code"] == "already_running"


def test_install_without_an_updater_is_a_409_with_a_code(
    monkeypatch: pytest.MonkeyPatch, home: Path
) -> None:
    monkeypatch.setattr(
        service_module,
        "check_for_update",
        _fake_check([], state="update_available", latest_version="9.9.9"),
    )
    client = TestClient(create_app(load_config(home), home=home))

    response = client.post("/api/update/install", json={"version": "9.9.9"})

    assert response.status_code == 409
    assert response.json()["detail"]["code"] == "no_updater"
    assert not (home / "host" / REQUEST_FILE).exists()


def test_install_of_a_version_not_on_offer_is_a_409(
    monkeypatch: pytest.MonkeyPatch, home: Path
) -> None:
    monkeypatch.setattr(
        service_module,
        "check_for_update",
        _fake_check([], state="update_available", latest_version="9.9.9"),
    )
    (home / "host").mkdir()
    (home / "host" / UPDATER_FILE).write_text('{"kind": "installer", "updater_version": 1}')
    client = TestClient(create_app(load_config(home), home=home))

    response = client.post("/api/update/install", json={"version": "9.9.8"})

    assert response.status_code == 409
    assert response.json()["detail"]["code"] == "version_not_available"
    assert not (home / "host" / REQUEST_FILE).exists()


# -- the admin session gate ------------------------------------------------

_ISSUER = "https://hub.example.test"
_OWNER = "owner"
_PASSWORD = "a-long-enough-passphrase"  # noqa: S105 - test fixture
_NOW = 1_800_000_000


def test_every_update_route_needs_a_session_and_changes_need_the_csrf_token(
    monkeypatch: pytest.MonkeyPatch, home: Path
) -> None:
    monkeypatch.setattr(service_module, "check_for_update", _fake_check([]))
    config = HubConfig(
        mode="cloud", host="127.0.0.1", oauth=OAuthSettings(enabled=True, issuer=_ISSUER)
    )
    server = AuthorizationServer.build(config, {"default": ["vault:work:read"]}, home=home)
    set_owner_password(server.store, _OWNER, _PASSWORD, now=_NOW)
    app = create_app(config, home=home, oauth_server=server)
    routes = [
        ("GET", "/api/update/check", None),
        ("GET", "/api/update/status", None),
        ("PUT", "/api/update/channel", {"update_channel": "beta"}),
        ("POST", "/api/update/install", {"version": "9.9.9"}),
    ]
    try:
        with TestClient(app) as client:
            for method, path, body in routes:
                anonymous = client.request(method, path, json=body)
                assert anonymous.status_code == 401, (method, path)

            session, _expires = server.store.create_login_session(
                _OWNER, now=_NOW, ttl=server.settings.session_ttl
            )
            client.cookies.set(SESSION_COOKIE, session)
            client.cookies.set(CSRF_COOKIE, "csrf-value")
            no_csrf = client.put("/api/update/channel", json={"update_channel": "beta"})
            assert no_csrf.status_code == 403
            assert load_config(home).update_channel == "stable"

            signed_in = client.put(
                "/api/update/channel",
                json={"update_channel": "beta"},
                headers={CSRF_HEADER: "csrf-value"},
            )
            assert signed_in.status_code == 200
            assert client.get("/api/update/status").json()["update_channel"] == "beta"
    finally:
        server.store.close()
