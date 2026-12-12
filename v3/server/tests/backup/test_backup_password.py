"""SPEC-705: the backup password, its key pair, and the routes that set it.

What each test guards against:

* a second "set" silently replacing the key pair (old archives would still
  open, but the owner was never asked);
* a change that re-keys instead of re-encrypting, or that does not need the
  current password;
* "forgot it" that keeps the old key (then a lost password would still be
  needed for new archives);
* a damaged key file falling back to plain, readable archives;
* a hub without a password changing its archive at all (SPEC-604);
* retention losing track of encrypted archives;
* the password showing up in a response, an event or a log line.
"""

from __future__ import annotations

import gzip
import json
import logging
import tarfile
from pathlib import Path
from typing import Any

import pytest
from fastapi import FastAPI
from fastapi.testclient import TestClient
from signed_in_owner import SignedInOwner

from palaia_hub import backup_crypto
from palaia_hub.app import create_app
from palaia_hub.backup import ArchivePlan, BackupError, write_archive_file
from palaia_hub.backup_api import (
    BACKUP_PASSWORD_CHANGE_PATH,
    BACKUP_PASSWORD_PATH,
    BACKUP_PASSWORD_REPLACE_PATH,
    UNGATED_PASSWORD_DETAIL,
    build_backup_router,
)
from palaia_hub.backup_targets import BackupTargetError, LocalDirectoryTarget
from palaia_hub.config import DashboardSettings, HubConfig, OAuthSettings
from palaia_hub.oauth import AuthorizationServer
from palaia_hub.restore import restore_archive

FIRST = "first backup password"  # noqa: S105 - test fixture
SECOND = "second backup password"  # noqa: S105 - test fixture
THIRD = "third backup password!"  # noqa: S105 - test fixture


def _home(tmp_path: Path) -> Path:
    home = tmp_path / "home"
    home.mkdir()
    (home / "config.yaml").write_text("mode: locked\n", encoding="utf-8")
    (home / "secrets.key").write_bytes(b"pretend-fernet-key")
    return home


def _archive(home: Path, folder: Path, name: str) -> Path:
    folder.mkdir(parents=True, exist_ok=True)
    plan = ArchivePlan(home)
    target = folder / f"{name}{'.zip' if plan.encrypted else '.tar.gz'}"
    write_archive_file(home, target, mode=0o600, plan=plan)
    return target


def _opens_with(archive: Path, password: str, into: Path) -> bool:
    try:
        restore_archive(archive, into, password=lambda: password)
    except backup_crypto.WrongBackupPasswordError:
        assert not into.exists()
        return False
    assert (into / "secrets.key").read_bytes() == b"pretend-fernet-key"
    return True


# ------------------------------------------------------------- the key file


def test_a_hub_without_a_password_keeps_the_plain_spec604_archive(tmp_path: Path) -> None:
    home = _home(tmp_path)
    assert not backup_crypto.password_is_set(home)
    plan = ArchivePlan(home)
    assert not plan.encrypted
    assert plan.filename().endswith(".tar.gz")
    assert plan.media_type == "application/gzip"
    archive = _archive(home, tmp_path / "out", "plain")
    with tarfile.open(archive, mode="r:gz") as tar:
        assert "secrets.key" in tar.getnames()


def test_setting_a_password_keeps_only_the_public_key_and_the_locked_private_key(
    tmp_path: Path,
) -> None:
    home = _home(tmp_path)
    backup_crypto.set_password(home, FIRST)
    stored = (home / backup_crypto.KEY_FILE_NAME).read_text(encoding="utf-8")
    assert (home / backup_crypto.KEY_FILE_NAME).stat().st_mode & 0o077 == 0
    assert FIRST not in stored
    assert "AGE-SECRET-KEY-" not in stored
    data = json.loads(stored)
    assert data["recipient"].startswith("age1")
    assert backup_crypto.password_is_set(home)
    assert backup_crypto.status(home)["set"] is True


def test_a_second_set_is_refused_and_keeps_the_key(tmp_path: Path) -> None:
    home = _home(tmp_path)
    backup_crypto.set_password(home, FIRST)
    before = (home / backup_crypto.KEY_FILE_NAME).read_bytes()
    with pytest.raises(backup_crypto.BackupPasswordAlreadySetError):
        backup_crypto.set_password(home, SECOND)
    assert (home / backup_crypto.KEY_FILE_NAME).read_bytes() == before


@pytest.mark.parametrize("password", ["short", "", 12345678901234])
def test_a_weak_or_non_text_password_is_refused(tmp_path: Path, password: object) -> None:
    home = _home(tmp_path)
    with pytest.raises(backup_crypto.BackupPasswordError):
        backup_crypto.set_password(home, password)
    assert not backup_crypto.password_is_set(home)


def test_a_change_needs_the_current_password_and_leaves_old_archives_on_the_old_one(
    tmp_path: Path,
) -> None:
    home = _home(tmp_path)
    backup_crypto.set_password(home, FIRST)
    recipient = json.loads((home / backup_crypto.KEY_FILE_NAME).read_text())["recipient"]
    old = _archive(home, tmp_path / "out", "old")

    with pytest.raises(backup_crypto.WrongBackupPasswordError):
        backup_crypto.change_password(home, SECOND, THIRD)
    backup_crypto.change_password(home, FIRST, SECOND)
    # The same key pair, re-encrypted: not a new one.
    assert json.loads((home / backup_crypto.KEY_FILE_NAME).read_text())["recipient"] == recipient
    new = _archive(home, tmp_path / "out", "new")

    assert _opens_with(old, FIRST, tmp_path / "r1")
    assert not _opens_with(old, SECOND, tmp_path / "r2")
    assert _opens_with(new, SECOND, tmp_path / "r3")
    assert not _opens_with(new, FIRST, tmp_path / "r4")


def test_forgot_it_makes_a_new_key_pair_for_new_archives_only(tmp_path: Path) -> None:
    home = _home(tmp_path)
    with pytest.raises(backup_crypto.BackupPasswordNotSetError):
        backup_crypto.replace_password(home, SECOND)
    backup_crypto.set_password(home, FIRST)
    recipient = json.loads((home / backup_crypto.KEY_FILE_NAME).read_text())["recipient"]
    old = _archive(home, tmp_path / "out", "old")

    backup_crypto.replace_password(home, SECOND)
    assert json.loads((home / backup_crypto.KEY_FILE_NAME).read_text())["recipient"] != recipient
    new = _archive(home, tmp_path / "out", "new")

    assert _opens_with(old, FIRST, tmp_path / "r1")
    assert not _opens_with(old, SECOND, tmp_path / "r2")
    assert _opens_with(new, SECOND, tmp_path / "r3")
    assert not _opens_with(new, FIRST, tmp_path / "r4")


def test_a_damaged_key_file_refuses_archives_instead_of_writing_them_plain(
    tmp_path: Path,
) -> None:
    home = _home(tmp_path)
    (home / backup_crypto.KEY_FILE_NAME).write_text("{not json", encoding="utf-8")
    assert backup_crypto.password_is_set(home)
    with pytest.raises(BackupError, match="damaged"):
        ArchivePlan(home)
    destination = tmp_path / "nas"
    target = LocalDirectoryTarget(name="nas", directory=destination, keep_last=None)
    with pytest.raises(BackupTargetError, match="damaged"):
        target.run(home)
    assert not destination.exists() or not any(destination.iterdir())


def test_retention_counts_plain_and_encrypted_archives_by_their_time(tmp_path: Path) -> None:
    destination = tmp_path / "nas"
    destination.mkdir()
    names = [
        "palaia-backup-20261201T000000Z.tar.gz",
        "palaia-backup-20261202T000000Z.zip",
        "palaia-backup-20261203T000000Z.tar.gz",
        "palaia-backup-20261204T000000Z.zip",
        "unrelated.zip",
    ]
    for name in names:
        (destination / name).write_bytes(b"x")
    target = LocalDirectoryTarget(name="nas", directory=destination, keep_last=2)
    assert target.prune() == (
        "palaia-backup-20261201T000000Z.tar.gz",
        "palaia-backup-20261202T000000Z.zip",
    )
    assert sorted(p.name for p in destination.iterdir()) == [
        "palaia-backup-20261203T000000Z.tar.gz",
        "palaia-backup-20261204T000000Z.zip",
        "unrelated.zip",
    ]


def test_a_changed_payload_does_not_restore_quietly(tmp_path: Path) -> None:
    home = _home(tmp_path)
    (home / "big.bin").write_bytes(bytes(range(256)) * 2048)
    backup_crypto.set_password(home, FIRST)
    archive = _archive(home, tmp_path / "out", "a")
    data = bytearray(archive.read_bytes())
    # Flip one byte deep inside the encrypted payload.
    data[len(data) // 2] ^= 0xFF
    archive.write_bytes(bytes(data))
    from palaia_hub.restore import RestoreError

    with pytest.raises(RestoreError):
        restore_archive(archive, tmp_path / "r", password=lambda: FIRST)


def test_a_plain_archive_restores_without_asking_for_a_password(tmp_path: Path) -> None:
    home = _home(tmp_path)
    archive = _archive(home, tmp_path / "out", "plain")

    def never() -> str:
        raise AssertionError("asked for a password for a plain archive")

    report = restore_archive(archive, tmp_path / "r", password=never)
    assert not report.encrypted
    assert (tmp_path / "r" / "secrets.key").exists()
    assert gzip.open(archive).read(1)


def test_restore_refuses_a_folder_with_something_in_it_unless_told_to_replace(
    tmp_path: Path,
) -> None:
    home = _home(tmp_path)
    archive = _archive(home, tmp_path / "out", "plain")
    into = tmp_path / "r"
    into.mkdir()
    (into / "old.txt").write_text("old")
    from palaia_hub.restore import RestoreError

    with pytest.raises(RestoreError, match="not empty"):
        restore_archive(archive, into, password=lambda: "")
    assert (into / "old.txt").exists()
    restore_archive(archive, into, password=lambda: "", replace=True)
    assert not (into / "old.txt").exists()
    assert (into / "secrets.key").exists()


def test_a_wrong_password_with_replace_deletes_nothing(tmp_path: Path) -> None:
    home = _home(tmp_path)
    backup_crypto.set_password(home, FIRST)
    archive = _archive(home, tmp_path / "out", "a")
    into = tmp_path / "r"
    into.mkdir()
    (into / "keep.txt").write_text("keep")
    with pytest.raises(backup_crypto.WrongBackupPasswordError):
        restore_archive(archive, into, password=lambda: SECOND, replace=True)
    assert (into / "keep.txt").read_text() == "keep"


# ------------------------------------------------------------------ routes


def _client(
    home: Path, published: list[tuple[str, dict[str, Any]]], *, gated: bool = True
) -> TestClient:
    app = FastAPI()
    app.include_router(
        build_backup_router(
            home=home,
            publish=lambda event, data: published.append((event, data)),
        )
    )
    # `gated`: the admin session gate admitted a signed-in owner.
    return TestClient(SignedInOwner(app) if gated else app)


def test_the_password_routes_set_change_and_replace_and_never_echo_it(
    tmp_path: Path, caplog: pytest.LogCaptureFixture
) -> None:
    caplog.set_level(logging.DEBUG)
    home = _home(tmp_path)
    published: list[tuple[str, dict[str, Any]]] = []
    client = _client(home, published)
    texts: list[str] = []

    def call(method: str, path: str, body: object) -> int:
        response = client.request(method, path, json=body)
        texts.append(response.text)
        return response.status_code

    assert client.get(BACKUP_PASSWORD_PATH).json() == {"set": False, "set_at": None}
    assert call("PUT", BACKUP_PASSWORD_PATH, {"password": "too short"}) == 400
    assert call("PUT", BACKUP_PASSWORD_PATH, {"password": 1234567890123}) == 400
    assert call("PUT", BACKUP_PASSWORD_PATH, {"password": FIRST}) == 200
    assert call("PUT", BACKUP_PASSWORD_PATH, {"password": SECOND}) == 409
    assert client.get(BACKUP_PASSWORD_PATH).json()["set"] is True

    assert (
        call(
            "POST",
            BACKUP_PASSWORD_CHANGE_PATH,
            {"current_password": SECOND, "new_password": THIRD},
        )
        == 400
    )
    assert (
        call(
            "POST",
            BACKUP_PASSWORD_CHANGE_PATH,
            {"current_password": FIRST, "new_password": SECOND},
        )
        == 200
    )
    assert call("POST", BACKUP_PASSWORD_REPLACE_PATH, {"new_password": THIRD}) == 200

    assert published == [
        ("backup.password_set", {"change": "set"}),
        ("backup.password_set", {"change": "changed"}),
        ("backup.password_set", {"change": "replaced"}),
    ]
    everything = "\n".join(texts) + json.dumps(published)
    everything += "\n".join(record.getMessage() for record in caplog.records)
    for password in (FIRST, SECOND, THIRD, "too short", "1234567890123"):
        assert password not in everything


def test_a_hub_without_sign_in_refuses_the_password_routes(tmp_path: Path) -> None:
    home = _home(tmp_path)
    client = _client(home, [], gated=False)
    for method, path, body in (
        ("GET", BACKUP_PASSWORD_PATH, None),
        ("PUT", BACKUP_PASSWORD_PATH, {"password": FIRST}),
        ("POST", BACKUP_PASSWORD_CHANGE_PATH, {"current_password": FIRST, "new_password": SECOND}),
        ("POST", BACKUP_PASSWORD_REPLACE_PATH, {"new_password": SECOND}),
    ):
        response = client.request(method, path, json=body)
        assert response.status_code == 403
        assert response.json()["detail"] == UNGATED_PASSWORD_DETAIL
    assert not backup_crypto.password_is_set(home)


def test_the_first_start_window_does_not_open_the_password_routes(tmp_path: Path) -> None:
    """Codex review B1: sign-in is turned on but no owner account exists yet,
    so the admin session gate lets every caller through (the first-run wizard
    must stay reachable). The password routes must still refuse: otherwise
    anyone on the network could set, change or replace the backup password."""
    home = _home(tmp_path)
    backup_crypto.set_password(home, FIRST)
    config = HubConfig(
        mode="locked",
        host="127.0.0.1",
        oauth=OAuthSettings(enabled=True, issuer="https://hub.example.test"),
        dashboard=DashboardSettings(require_sign_in=True),
    )
    server = AuthorizationServer.build(config, {"default": ["vault:work:read"]}, home=home)
    try:
        assert server.store.get_owner() is None
        with TestClient(create_app(config, home=home, oauth_server=server)) as client:
            answers = [
                client.get(BACKUP_PASSWORD_PATH),
                client.put(BACKUP_PASSWORD_PATH, json={"password": SECOND}),
                client.post(
                    BACKUP_PASSWORD_CHANGE_PATH,
                    json={"current_password": FIRST, "new_password": SECOND},
                ),
                client.post(BACKUP_PASSWORD_REPLACE_PATH, json={"new_password": SECOND}),
            ]
    finally:
        server.store.close()
    for response in answers:
        assert response.status_code == 403, response.text
        assert response.json()["detail"] == UNGATED_PASSWORD_DETAIL
    # Still the first password: nothing was changed or replaced.
    backup_crypto.change_password(home, FIRST, FIRST)
