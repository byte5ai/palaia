"""The hub's time zone (issue #1365): one setting every schedule is read in."""

from __future__ import annotations

import zoneinfo
from datetime import UTC, datetime
from pathlib import Path

import pytest
import yaml
from fastapi import FastAPI
from fastapi.testclient import TestClient
from pydantic import ValidationError

from palaia_hub.config import HubConfig
from palaia_hub.hub_time import HubTime, build_timezone_router, zone_named


def _client(path: Path, name: str | None = None) -> tuple[HubTime, TestClient]:
    time = HubTime(path, name)
    app = FastAPI()
    app.include_router(build_timezone_router(time))
    return time, TestClient(app)


def test_the_zone_is_chosen_kept_and_told(tmp_path: Path) -> None:
    config = tmp_path / "config.yaml"
    config.write_text("# mine\nport: 8422\n", encoding="utf-8")
    time, client = _client(config)
    moved: list[str | None] = []
    time.on_change.append(lambda: moved.append(time.name))

    before = client.get("/api/timezone").json()
    assert before["timezone"] is None and before["zone"]

    chosen = client.put("/api/timezone", json={"timezone": "Asia/Tokyo"}).json()
    assert chosen["timezone"] == chosen["zone"] == "Asia/Tokyo"
    assert datetime.fromisoformat(chosen["now"]).utcoffset().total_seconds() == 9 * 3600  # type: ignore[union-attr]
    text = config.read_text(encoding="utf-8")
    assert "# mine" in text and yaml.safe_load(text)["timezone"] == "Asia/Tokyo"
    client.put("/api/timezone", json={"timezone": "Asia/Tokyo"})
    assert moved == ["Asia/Tokyo"], "told once, and not for the same zone again"

    refused = client.put("/api/timezone", json={"timezone": "Mars/Base"})
    assert refused.status_code == 400 and "Mars/Base" in refused.json()["detail"]
    assert time.name == "Asia/Tokyo"
    assert client.put("/api/timezone", json={"timezone": None}).json()["timezone"] is None


def test_the_config_takes_a_known_zone_only() -> None:
    assert HubConfig().timezone is None
    assert HubConfig(timezone="Europe/Berlin").timezone == "Europe/Berlin"
    with pytest.raises(ValidationError, match="Mars/Base"):
        HubConfig(timezone="Mars/Base")


def test_the_names_browsers_use_are_known_without_the_systems_own() -> None:
    """Chrome says Asia/Calcutta in India; Debian's zone data has no such name."""
    before = zoneinfo.TZPATH
    zoneinfo.reset_tzpath(to=[])
    zoneinfo.ZoneInfo.clear_cache()
    try:
        for name in (
            "Asia/Calcutta",
            "Asia/Katmandu",
            "Asia/Rangoon",
            "Asia/Saigon",
            "Europe/Kiev",
            "America/Buenos_Aires",
            "Europe/Berlin",
        ):
            assert zone_named(name).key == name
    finally:
        zoneinfo.reset_tzpath(to=before)
        zoneinfo.ZoneInfo.clear_cache()


def test_the_time_is_the_zones(tmp_path: Path) -> None:
    time = HubTime(tmp_path / "config.yaml", "Europe/Berlin")
    zone = time.zone()
    assert zone is not None
    assert datetime(2026, 7, 1, 5, 0, tzinfo=UTC).astimezone(zone).hour == 7
