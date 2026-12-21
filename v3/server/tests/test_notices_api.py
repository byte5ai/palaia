"""``/api/notices`` (issue #1201): a dismissed Overview notice stays dismissed
on the hub, whichever browser asks next."""

from __future__ import annotations

import asyncio
import stat
from pathlib import Path

import pytest
from fastapi.testclient import TestClient

from palaia_hub import notices_api
from palaia_hub.app import create_app
from palaia_hub.config import HubConfig
from palaia_hub.notices_api import NOTICES_FILE


def _client(home: Path) -> TestClient:
    return TestClient(create_app(HubConfig(), home=home))


def test_nothing_is_dismissed_on_a_new_hub(tmp_path: Path) -> None:
    response = _client(tmp_path).get("/api/notices")
    assert response.status_code == 200
    assert response.json() == {"dismissed": {}}


def test_a_dismissal_holds_for_the_next_browser_and_a_restart(tmp_path: Path) -> None:
    first = _client(tmp_path)
    put = first.put("/api/notices/first-memory", json={"value": "1"})
    assert put.status_code == 200
    assert put.json() == {"dismissed": {"first-memory": "1"}}

    # A different client (another browser) against a freshly built app
    # (a restart) on the same hub home sees the dismissal.
    assert _client(tmp_path).get("/api/notices").json() == {"dismissed": {"first-memory": "1"}}


def test_the_moved_notice_keeps_which_move_was_dismissed(tmp_path: Path) -> None:
    client = _client(tmp_path)
    client.put("/api/notices/first-memory", json={"value": "1"})
    client.put("/api/notices/ai-tools-moved", json={"value": "alice:claude,codex"})
    client.put("/api/notices/ai-tools-moved", json={"value": "bob:codex"})
    assert client.get("/api/notices").json() == {
        "dismissed": {"first-memory": "1", "ai-tools-moved": "bob:codex"}
    }


def test_the_add_on_updates_notice_keeps_which_updates_were_dismissed(tmp_path: Path) -> None:
    # Issue #1215: hiding it holds for these versions; the dashboard sends a
    # new value, and the notice shows again, once a newer version waits.
    client = _client(tmp_path)
    assert client.put("/api/notices/addon-updates", json={"value": "1:abc"}).status_code == 200
    client.put("/api/notices/addon-updates", json={"value": "1:def"})
    assert client.get("/api/notices").json() == {"dismissed": {"addon-updates": "1:def"}}


def test_only_the_known_notices_and_bounded_values_are_accepted(tmp_path: Path) -> None:
    client = _client(tmp_path)
    assert client.put("/api/notices/anything", json={"value": "1"}).status_code == 422
    assert client.put("/api/notices/first-memory", json={"value": ""}).status_code == 422
    assert client.put("/api/notices/first-memory", json={"value": "x" * 201}).status_code == 422
    assert not (tmp_path / NOTICES_FILE).exists()


def test_the_file_is_owner_only(tmp_path: Path) -> None:
    _client(tmp_path).put("/api/notices/first-memory", json={"value": "1"})
    mode = stat.S_IMODE((tmp_path / NOTICES_FILE).stat().st_mode)
    assert mode == 0o600


def test_a_damaged_file_shows_every_notice_again_instead_of_failing(tmp_path: Path) -> None:
    (tmp_path / NOTICES_FILE).write_text("{not json", encoding="utf-8")
    response = _client(tmp_path).get("/api/notices")
    assert response.status_code == 200
    assert response.json() == {"dismissed": {}}


def test_the_file_is_read_and_written_off_the_event_loop(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    # Issue #1210: the file I/O under a threading lock must not block the
    # event loop, so it runs where no loop is running (FastAPI's thread pool).
    on_loop: list[bool] = []

    def running_loop() -> bool:
        try:
            asyncio.get_running_loop()
        except RuntimeError:
            return False
        return True

    read, write = notices_api.read_dismissed, notices_api.dismiss

    def watched_read(home: Path) -> dict[str, str]:
        on_loop.append(running_loop())
        return read(home)

    def watched_dismiss(home: Path, key: str, value: str) -> dict[str, str]:
        on_loop.append(running_loop())
        return write(home, key, value)

    monkeypatch.setattr(notices_api, "read_dismissed", watched_read)
    monkeypatch.setattr(notices_api, "dismiss", watched_dismiss)
    client = _client(tmp_path)
    assert client.put("/api/notices/first-memory", json={"value": "1"}).status_code == 200
    assert client.get("/api/notices").json() == {"dismissed": {"first-memory": "1"}}
    assert on_loop and not any(on_loop)
