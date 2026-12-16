"""Issue 718: the dashboard API's error texts follow ``Accept-Language``.

One or two representative requests per area; every catalog's completeness is
checked in ``test_i18n.py``.
"""

from __future__ import annotations

from pathlib import Path

from fastapi.testclient import TestClient

from palaia_hub.app import create_app
from palaia_hub.config import HubConfig
from palaia_hub.hooks.store import HookStore
from palaia_hub.notifications.store import NotificationStore
from palaia_hub.vault import VaultRegistry


def _app(tmp_path: Path) -> TestClient:
    home = tmp_path / "home"
    return TestClient(
        create_app(
            HubConfig(),
            vault_registry=VaultRegistry(home),
            hook_store=HookStore(home),
            notification_store=NotificationStore(home / "notifications.sqlite3"),
        )
    )


def _detail(client: TestClient, method: str, url: str, language: str | None, **kw: object) -> str:
    headers = {"Accept-Language": language} if language else {}
    response = client.request(method, url, headers=headers, **kw)  # type: ignore[arg-type]
    assert response.status_code >= 400, response.text
    return str(response.json()["detail"])


def test_unknown_vault_error_follows_the_language(tmp_path: Path) -> None:
    client = _app(tmp_path)
    url = "/api/vaults/nope/notes"
    assert "no vault named 'nope'" in _detail(client, "GET", url, None)
    assert "Es ist kein Gedächtnis namens 'nope'" in _detail(client, "GET", url, "de-DE,de;q=0.9")
    assert "Aucune mémoire nommée 'nope'" in _detail(client, "GET", url, "fr")
    assert "Nessuna memoria di nome 'nope'" in _detail(client, "GET", url, "it")
    assert "No hay ninguna memoria llamada 'nope'" in _detail(client, "GET", url, "es")


def test_promote_into_itself_is_refused_in_the_language(tmp_path: Path) -> None:
    client = _app(tmp_path)
    assert client.post("/api/vaults", json={"key": "work"}).status_code == 200
    body = {"target": "work", "notes": ["x"]}
    url = "/api/vaults/work/promote"
    assert "cannot promote notes into itself" in _detail(client, "POST", url, None, json=body)
    assert "keine Notizen in sich selbst" in _detail(client, "POST", url, "de", json=body)


def test_hook_and_notification_404s_follow_the_language(tmp_path: Path) -> None:
    client = _app(tmp_path)
    assert _detail(client, "DELETE", "/api/hooks/zz", None) == (
        "no hook with id 'zz'. Fix: check the id with list_info()."
    )
    assert _detail(client, "DELETE", "/api/hooks/zz", "es").startswith(
        "No hay ningún hook con el id 'zz'."
    )
    assert _detail(client, "POST", "/api/notifications/9/read", "fr", json={}) == (
        "Aucune notification n'a l'identifiant 9."
    )


def test_ungated_backup_routes_refuse_in_the_language(tmp_path: Path) -> None:
    client = _app(tmp_path)
    english = _detail(client, "GET", "/api/backup/password", None)
    german = _detail(client, "GET", "/api/backup/password", "de")
    assert english.startswith("Only a signed-in owner can set the backup password")
    assert german.startswith("Nur ein angemeldeter Eigentümer kann das Backup-Passwort setzen")
