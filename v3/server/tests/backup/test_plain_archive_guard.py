"""SPEC-705: no plain archive ever carries what the hub stored after its
first backup password, or a credential (security review finding B9).

What each test guards against:

* a backup key file that went missing while credentials exist turning every
  archive back into a plain, readable ``tar.gz``;
* a plain archive already being written when the first password is set
  going on to read the credential created right after it;
* an archive planned plain before the password was set being written plain
  after it.
"""

from __future__ import annotations

import io
import os
import tarfile
import threading
from pathlib import Path

import pytest

from palaia_hub import backup, backup_check, backup_crypto
from palaia_hub.backup import ArchivePlan, BackupError, iter_archive_bytes
from palaia_hub.credentials.models import Binding, Credential, HeaderForm, ValueField
from palaia_hub.credentials.store import DB_NAME, CredentialStore
from palaia_hub.upstream.secrets import SecretStore

PASSWORD = "first backup password"  # noqa: S105 - test fixture
VALUE = "credential-value-canary-0004"


def _home(tmp_path: Path) -> Path:
    home = tmp_path / "home"
    home.mkdir()
    (home / "config.yaml").write_text("mode: locked\n", encoding="utf-8")
    return home


def _add_credential(home: Path) -> None:
    secrets = SecretStore(home)
    store = CredentialStore(home, secrets)
    try:
        store.create(
            Credential(
                name="api",
                fields=[ValueField(key="token", label="Token")],
                binding=Binding(
                    hosts=["api.example.com"],
                    headers=[HeaderForm(name="Authorization", template="Bearer {token}")],
                ),
            )
        )
        store.set_values("api", {"token": VALUE})
    finally:
        store.close()
        secrets.close()


def _members(data: bytes) -> set[str]:
    with tarfile.open(fileobj=io.BytesIO(data), mode="r:gz") as tar:
        return set(tar.getnames())


# ------------------------------------------------------------ the key file is gone


def test_a_missing_key_file_with_credentials_stored_refuses_the_archive(tmp_path: Path) -> None:
    home = _home(tmp_path)
    backup_crypto.set_password(home, PASSWORD)
    _add_credential(home)
    backup_crypto.key_file_path(home).unlink()

    with pytest.raises(BackupError, match="stores credentials"):
        ArchivePlan(home)
    with pytest.raises(BackupError, match="stores credentials"):
        b"".join(iter_archive_bytes(home))


def test_credential_values_alone_are_enough_to_refuse(tmp_path: Path) -> None:
    """The shapes' file lost as well: the values in the secret store still
    count."""
    home = _home(tmp_path)
    backup_crypto.set_password(home, PASSWORD)
    _add_credential(home)
    backup_crypto.key_file_path(home).unlink()
    (home / DB_NAME).unlink()

    with pytest.raises(BackupError, match="stores credentials"):
        ArchivePlan(home)


def test_a_sign_in_to_an_outside_server_alone_refuses_a_plain_archive(tmp_path: Path) -> None:
    """SPEC-706 keeps a sign-in's tokens and client secret in the secret
    store: with no credential and no backup password, a plain archive would
    carry them and the key that opens them."""
    home = _home(tmp_path)
    secrets = SecretStore(home)
    try:
        secrets.put_oauth_record("notes", "https://auth.example", "tokens", VALUE)
    finally:
        secrets.close()

    assert backup_check.encryption_duty(home) == "no-key"
    with pytest.raises(BackupError, match="sign-ins to outside servers"):
        ArchivePlan(home)
    with pytest.raises(BackupError, match="sign-ins to outside servers"):
        b"".join(iter_archive_bytes(home))


@pytest.mark.parametrize("way", ["download", "file"])
def test_a_sign_in_stored_after_the_check_never_goes_into_a_plain_archive(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, way: str
) -> None:
    """The plan and the lease see an empty sign-in table; the owner's first
    sign-in lands before the secret store is read. The snapshot that would
    go into the archive decides: the dashboard download, a backup target and
    ``palaia backup`` (the last two write a file) all refuse it."""
    home = _home(tmp_path)
    SecretStore(home).close()  # a secret store with its new, empty table
    plan = ArchivePlan(home)
    assert not plan.encrypted
    real_snapshot = backup._snapshot_sqlite

    def signed_in_meanwhile(path: Path) -> bytes:
        if path.name == backup_check.SECRETS_DB_NAME:
            store = SecretStore(home)
            try:
                store.put_oauth_record("notes", "https://auth.example", "tokens", VALUE)
            finally:
                store.close()
        return real_snapshot(path)

    monkeypatch.setattr(backup, "_snapshot_sqlite", signed_in_meanwhile)
    target = tmp_path / "out" / "backup.tar.gz"
    target.parent.mkdir()
    with pytest.raises(BackupError, match="stored while this backup"):
        if way == "download":
            b"".join(plan.iter_bytes())
        else:
            backup.write_archive_file(home, target, mode=0o600, plan=plan)
    assert list(target.parent.iterdir()) == []


def test_an_unreadable_credential_store_counts_as_credentials_stored(tmp_path: Path) -> None:
    home = _home(tmp_path)
    (home / DB_NAME).write_bytes(b"this is not a database")

    with pytest.raises(BackupError, match="stores credentials"):
        ArchivePlan(home)


def test_a_hub_without_credentials_or_password_keeps_its_plain_archive(tmp_path: Path) -> None:
    home = _home(tmp_path)
    SecretStore(home).close()  # a secret store with its new, empty table

    plan = ArchivePlan(home)
    assert not plan.encrypted
    members = _members(b"".join(plan.iter_bytes()))
    assert "config.yaml" in members
    assert backup_crypto.LOCK_FILE_NAME not in members


def test_setting_the_password_again_brings_the_encrypted_archive_back(tmp_path: Path) -> None:
    home = _home(tmp_path)
    backup_crypto.set_password(home, PASSWORD)
    _add_credential(home)
    backup_crypto.key_file_path(home).unlink()

    backup_crypto.set_password(home, "a new backup password")
    assert ArchivePlan(home).encrypted


# ------------------------------------------------------------ the first password


def _big_home(tmp_path: Path) -> Path:
    """A home whose plain archive is far larger than the stream's buffer,
    so the archive is still being written after its first chunk."""
    home = _home(tmp_path)
    (home / "notes").mkdir()
    for index in range(8):
        (home / "notes" / f"n{index}.bin").write_bytes(os.urandom(1024 * 1024))
    return home


def test_the_first_password_waits_for_a_plain_archive_being_written(tmp_path: Path) -> None:
    home = _big_home(tmp_path)
    chunks = iter_archive_bytes(home)
    data = bytearray(next(chunks))  # the archive is being written now

    done = threading.Event()
    failure: list[BaseException] = []

    def set_password_then_add_a_credential() -> None:
        try:
            backup_crypto.set_password(home, PASSWORD)
            _add_credential(home)
        except BaseException as exc:  # noqa: BLE001 - reported below
            failure.append(exc)
        finally:
            done.set()

    worker = threading.Thread(target=set_password_then_add_a_credential)
    worker.start()
    # While the plain archive is not finished, no password is set.
    assert not done.wait(1.0)
    assert not backup_crypto.password_is_set(home)

    for chunk in chunks:
        data += chunk
    worker.join(timeout=30)
    assert done.is_set() and not failure, failure

    # The plain archive holds the hub as it was before the password: no key
    # file, no credential, no credential value.
    members = _members(bytes(data))
    assert backup_crypto.KEY_FILE_NAME not in members
    assert DB_NAME not in members
    assert VALUE.encode() not in bytes(data)
    # And from now on every archive is encrypted.
    assert ArchivePlan(home).encrypted


def test_the_first_password_gives_up_on_a_plain_archive_that_does_not_finish(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr(backup_crypto, "FIRST_PASSWORD_WAIT_SECONDS", 0.5)
    home = _big_home(tmp_path)
    chunks = iter_archive_bytes(home)
    next(chunks)
    try:
        with pytest.raises(backup_crypto.BackupPasswordError, match="being written"):
            backup_crypto.set_password(home, PASSWORD)
        assert not backup_crypto.password_is_set(home)
    finally:
        chunks.close()  # type: ignore[attr-defined]
    # Once the archive is gone, the password can be set.
    backup_crypto.set_password(home, PASSWORD)
    assert backup_crypto.password_is_set(home)


def test_an_archive_planned_plain_is_refused_once_a_password_is_set(tmp_path: Path) -> None:
    home = _home(tmp_path)
    plan = ArchivePlan(home)
    assert not plan.encrypted
    backup_crypto.set_password(home, PASSWORD)
    _add_credential(home)

    with pytest.raises(BackupError, match="password was set"):
        b"".join(plan.iter_bytes())


# ------------------------------------------- folders an earlier restore left


def _kept_restore_folder(home: Path, *nested: str) -> Path:
    """A folder in which an earlier restore kept the hub's files before it
    (rc16's ``.palaia-restore-old-*``), with a credential and its key."""
    folder = home.joinpath(".palaia-restore-old-1f2e3d4c", *nested)
    folder.mkdir(parents=True)
    (folder / "config.yaml").write_text("mode: locked\n", encoding="utf-8")
    _add_credential(folder)
    return folder


@pytest.mark.parametrize("nested", [(), (".palaia-restore-old-5a6b7c8d",)])
def test_a_credential_in_a_kept_restore_folder_refuses_a_plain_archive(
    tmp_path: Path, nested: tuple[str, ...]
) -> None:
    """The hub itself stores no credential and has no backup password; the
    original files an earlier restore kept in its folder do (issue #1046
    keeps that folder). A plain archive would carry that secret store and
    the key that opens it, so none is written. A folder kept inside such a
    folder (a second failed restore) counts too."""
    home = _home(tmp_path)
    SecretStore(home).close()  # the hub's own store: new and empty
    folder = _kept_restore_folder(home, *nested)

    assert backup_check.encryption_duty(home) == "no-key"
    with pytest.raises(BackupError, match=folder.name):
        ArchivePlan(home)
    with pytest.raises(BackupError, match=folder.name):
        b"".join(iter_archive_bytes(home))
    target = tmp_path / "out" / "backup.tar.gz"
    target.parent.mkdir()
    with pytest.raises(BackupError, match=folder.name):
        backup.write_archive_file(home, target, mode=0o600)
    assert list(target.parent.iterdir()) == []


def test_a_kept_restore_folder_goes_into_an_encrypted_archive(tmp_path: Path) -> None:
    """With a backup password the archive is encrypted and still holds the
    whole home, the kept folder included."""
    home = _home(tmp_path)
    backup_crypto.set_password(home, PASSWORD)
    folder = _kept_restore_folder(home)

    plan = ArchivePlan(home)
    assert plan.encrypted
    assert VALUE.encode() not in b"".join(plan.iter_bytes())
    assert folder.is_dir()


def _kept_secret(folder: Path, name: str) -> None:
    """One of the files that hold or open a secret, in a kept folder."""
    if name == backup_check.SECRETS_DB_NAME:
        # A secret that is no credential and no sign-in, as a Telegram bot
        # token is: the store alone counts.
        store = SecretStore(folder)
        store.close()
        (folder / backup_check.SECRETS_KEY_NAME).unlink()
    else:
        (folder / name).write_bytes(b"key material")


@pytest.mark.parametrize("nested", [(), (".palaia-restore-old-5a6b7c8d",)], ids=["top", "nested"])
@pytest.mark.parametrize("name", backup_check.KEPT_SECRET_FILES)
def test_a_secret_store_or_key_in_a_kept_restore_folder_refuses_a_plain_archive(
    tmp_path: Path, name: str, nested: tuple[str, ...]
) -> None:
    """#1091: a kept home that had other secrets than credentials (a
    Telegram bot token in its secret store) with the key that opens them,
    or a backup key, never goes into an archive without a password."""
    home = _home(tmp_path)
    folder = home.joinpath(".palaia-restore-old-1f2e3d4c", *nested)
    folder.mkdir(parents=True)
    _kept_secret(folder, name)
    assert sorted(p.name for p in folder.iterdir() if not p.name.endswith(("-wal", "-shm"))) == [
        name
    ]

    assert backup_check.encryption_duty(home) == "no-key"
    with pytest.raises(BackupError, match=folder.name):
        ArchivePlan(home)
    with pytest.raises(BackupError, match=folder.name):
        b"".join(iter_archive_bytes(home))


def test_the_hub_home_itself_keeps_its_plain_archive_with_an_empty_secret_store(
    tmp_path: Path,
) -> None:
    """Only folders an earlier restore kept are held to the stricter rule."""
    home = _home(tmp_path)
    SecretStore(home).close()
    folder = home / ".palaia-restore-old-1f2e3d4c"
    folder.mkdir()
    (folder / "config.yaml").write_text("mode: locked\n", encoding="utf-8")

    plan = ArchivePlan(home)
    assert not plan.encrypted
    members = _members(b"".join(plan.iter_bytes()))
    assert backup_check.SECRETS_DB_NAME in members
    assert f"{folder.name}/config.yaml" in members


@pytest.mark.parametrize("name", backup_check.KEPT_SECRET_FILES)
def test_a_secret_file_that_appears_in_a_kept_restore_folder_meanwhile_is_refused(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, name: str
) -> None:
    """The last check, on what goes into the archive, covers a secret store
    or key in a kept folder that appeared after the plan was checked."""
    home = _home(tmp_path)
    folder = home / ".palaia-restore-old-1f2e3d4c"
    folder.mkdir()
    (folder / "config.yaml").write_text("mode: locked\n", encoding="utf-8")
    plan = ArchivePlan(home)
    assert not plan.encrypted
    real_add = backup._add_member

    def appears_meanwhile(tar: tarfile.TarFile, root: Path, path: Path, *args, **kwargs):  # type: ignore[no-untyped-def]
        if path == root / "config.yaml":
            _kept_secret(folder, name)
        return real_add(tar, root, path, *args, **kwargs)

    monkeypatch.setattr(backup, "_add_member", appears_meanwhile)
    with pytest.raises(BackupError, match="from before an earlier restore"):
        b"".join(plan.iter_bytes())


def test_a_lock_file_left_by_a_root_run_stops_neither_backups_nor_the_first_password(
    tmp_path: Path,
) -> None:
    """Issue #1183: ``palaia backup`` as ``root`` left ``backup-key.lock``
    owned by ``root`` (``0600``); the hub's own account could not open it,
    and every plain backup and the first password stopped at it."""
    home = _home(tmp_path)
    left = home / backup_crypto.LOCK_FILE_NAME
    left.write_bytes(b"")
    left.chmod(0)  # what the hub's account sees of a root-owned 0600 file
    try:
        members = _members(b"".join(ArchivePlan(home).iter_bytes()))
        assert "config.yaml" in members
        backup_crypto.set_password(home, PASSWORD)
        assert backup_crypto.password_is_set(home)
    finally:
        left.chmod(0o600)


def test_a_plain_backup_and_the_first_password_leave_no_lock_file(tmp_path: Path) -> None:
    """Issue #1183: the lock is on the hub folder and ends with its holder."""
    home = _home(tmp_path)
    b"".join(ArchivePlan(home).iter_bytes())
    backup_crypto.set_password(home, PASSWORD)

    assert not (home / backup_crypto.LOCK_FILE_NAME).exists()
