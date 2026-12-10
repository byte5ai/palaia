from pathlib import Path

import pytest
from fastapi.testclient import TestClient

from palaia_hub import __version__
from palaia_hub.app import create_app
from palaia_hub.config import HubConfig


def test_health_is_ok_with_zero_config() -> None:
    app = create_app(HubConfig())
    client = TestClient(app)

    response = client.get("/api/health")

    assert response.status_code == 200
    body = response.json()
    assert body["status"] == "ok"
    assert "components" in body


def test_info_reports_single_source_version_and_mode() -> None:
    app = create_app(HubConfig(mode="cloud"))
    client = TestClient(app)

    response = client.get("/api/info")

    assert response.status_code == 200
    body = response.json()
    assert body["version"] == __version__
    assert body["mode"] == "cloud"
    assert body["channel"] == "edge"
    assert body["uptime_seconds"] >= 0


def test_test_slow_route_is_absent_by_default() -> None:
    app = create_app(HubConfig())
    client = TestClient(app)

    response = client.get("/api/_test/slow")

    assert response.status_code == 404


def test_test_slow_route_marks_the_request_as_started(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path
) -> None:
    marker = tmp_path / "started"
    monkeypatch.setenv("PALAIA_TEST_SLOW_ENDPOINT_SECONDS", "0.01")
    monkeypatch.setenv("PALAIA_TEST_SLOW_ENDPOINT_STARTED_FILE", str(marker))
    client = TestClient(create_app(HubConfig()))

    assert not marker.exists()
    assert client.get("/api/_test/slow").status_code == 200
    assert marker.exists()
