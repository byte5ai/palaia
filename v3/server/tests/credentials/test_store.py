"""SPEC-705: where credential values are kept, and that a key pair is never
seen half rotated (security review findings B11 and B12).

What each test guards against:

* an rc15 secret whose name starts like a credential value
  (``palaia.credential.<name>.<field>``, a legal secret name since SPEC-302)
  vanishing from the outside server that references it, and its value
  turning up as the value of a new credential of that name;
* a refused rotation of a key pair storing its first half;
* a key pair written or read in two steps, so a request could carry one new
  and one old half.
"""

from __future__ import annotations

import sqlite3
import time
from pathlib import Path

import pytest
from cryptography.fernet import Fernet

from palaia_hub.credentials.models import Binding, Credential, HeaderForm, ValueField
from palaia_hub.credentials.store import CredentialError, CredentialStore
from palaia_hub.upstream.secrets import SECRETS_DB_NAME, SECRETS_KEY_NAME, SecretStore

OLD_KEY_ID = "old-key-id-0001"
OLD_SECRET = "old-secret-0001"  # noqa: S105 - test fixture
NEW_KEY_ID = "new-key-id-0002"
NEW_SECRET = "new-secret-0002"  # noqa: S105 - test fixture
CONNECTOR_KEY = "rc15-connector-api-key-0003"


def _pair(name: str = "hf") -> Credential:
    return Credential(
        name=name,
        preset="higgsfield",
        fields=[ValueField(key="key_id", label="Key ID"), ValueField(key="secret", label="Secret")],
        binding=Binding(
            hosts=["api.higgsfield.ai"],
            headers=[HeaderForm(name="Authorization", template="Key {key_id}:{secret}")],
        ),
    )


def _single(name: str, field: str) -> Credential:
    return Credential(
        name=name,
        fields=[ValueField(key=field, label=field.title())],
        binding=Binding(
            hosts=["api.example.com"],
            headers=[HeaderForm(name="Authorization", template=f"Bearer {{{field}}}")],
        ),
    )


def _rc15_store(home: Path, name: str, value: str) -> None:
    """A secret store exactly as rc15 wrote it: its key file and one table,
    ``secrets(name, ciphertext, created_at, updated_at)``, nothing else."""
    home.mkdir(parents=True, exist_ok=True)
    key = Fernet.generate_key()
    (home / SECRETS_KEY_NAME).write_bytes(key)
    conn = sqlite3.connect(home / SECRETS_DB_NAME)
    try:
        conn.execute(
            "CREATE TABLE secrets (name TEXT PRIMARY KEY, ciphertext BLOB NOT NULL, "
            "created_at REAL NOT NULL, updated_at REAL NOT NULL)"
        )
        now = time.time()
        conn.execute(
            "INSERT INTO secrets VALUES (?, ?, ?, ?)",
            (name, Fernet(key).encrypt(value.encode()), now, now),
        )
        conn.commit()
    finally:
        conn.close()


# ------------------------------------------------------------ B11


def test_an_rc15_secret_named_like_a_credential_value_stays_the_connectors(
    tmp_path: Path,
) -> None:
    home = tmp_path / "home"
    # rc15 allowed this name; an outside server's auth references it.
    _rc15_store(home, "palaia.credential.foo.token", CONNECTOR_KEY)
    secrets = SecretStore(home)
    store = CredentialStore(home, secrets)
    try:
        # The old reference keeps working, and the secret stays listed.
        assert secrets.get("palaia.credential.foo.token") == CONNECTOR_KEY
        assert [s.name for s in secrets.names()] == ["palaia.credential.foo.token"]
        # A new credential of the matching name and field does not take it.
        foo = store.create(_single("foo", "token"))
        assert store.has_values(foo) is False
        assert store.values(foo) is None
        # Its own value lives apart, and the old secret is untouched.
        store.set_values("foo", {"token": NEW_SECRET})
        assert store.values(store.require("foo")) == {"token": NEW_SECRET}
        assert secrets.get("palaia.credential.foo.token") == CONNECTOR_KEY
        # Deleting the credential does not delete the connector's secret.
        assert store.delete("foo") is True
        assert secrets.get("palaia.credential.foo.token") == CONNECTOR_KEY
    finally:
        store.close()
        secrets.close()


def test_a_secret_may_still_be_given_a_name_like_a_credential_value(tmp_path: Path) -> None:
    secrets = SecretStore(tmp_path)
    store = CredentialStore(tmp_path, secrets)
    try:
        store.create(_single("foo", "token"))
        store.set_values("foo", {"token": NEW_SECRET})
        # PUT /api/secrets and palaia_secret_set accepted this name in rc15.
        secrets.put("palaia.credential.foo.token", CONNECTOR_KEY)
        assert secrets.get("palaia.credential.foo.token") == CONNECTOR_KEY
        assert store.values(store.require("foo")) == {"token": NEW_SECRET}
    finally:
        store.close()
        secrets.close()


# ------------------------------------------------------------ B12


def _store_with_old_pair(tmp_path: Path) -> tuple[SecretStore, CredentialStore]:
    secrets = SecretStore(tmp_path)
    store = CredentialStore(tmp_path, secrets)
    store.create(_pair())
    store.set_values("hf", {"key_id": OLD_KEY_ID, "secret": OLD_SECRET})
    return secrets, store


@pytest.mark.parametrize("bad", ["new\nsecret", "new\rsecret", "new\0secret"])
def test_a_refused_rotation_leaves_the_old_pair_whole(tmp_path: Path, bad: str) -> None:
    secrets, store = _store_with_old_pair(tmp_path)
    try:
        with pytest.raises(CredentialError) as refused:
            store.set_values("hf", {"key_id": NEW_KEY_ID, "secret": bad})
        assert refused.value.code == "invalid"
        assert store.values(store.require("hf")) == {"key_id": OLD_KEY_ID, "secret": OLD_SECRET}
    finally:
        store.close()
        secrets.close()


def test_a_rotation_that_fails_while_writing_leaves_the_old_pair_whole(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    secrets, store = _store_with_old_pair(tmp_path)
    real_encrypt = Fernet.encrypt

    def encrypt(self: Fernet, data: bytes) -> bytes:
        if data == NEW_SECRET.encode():
            raise OSError("disk full")
        return real_encrypt(self, data)

    monkeypatch.setattr(Fernet, "encrypt", encrypt)
    try:
        with pytest.raises(OSError, match="disk full"):
            store.set_values("hf", {"key_id": NEW_KEY_ID, "secret": NEW_SECRET})
        monkeypatch.setattr(Fernet, "encrypt", real_encrypt)
        assert store.values(store.require("hf")) == {"key_id": OLD_KEY_ID, "secret": OLD_SECRET}
    finally:
        store.close()
        secrets.close()


def test_a_pair_is_read_as_one_even_while_it_is_rotated(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """Another process rotates the pair between the moment the gateway has
    decrypted the first half and the moment it reads the second: the
    gateway still sends one whole pair."""
    secrets, store = _store_with_old_pair(tmp_path)
    rotated = False
    real_decrypt = Fernet.decrypt

    def decrypt(self: Fernet, token: bytes | str, ttl: int | None = None) -> bytes:
        nonlocal rotated
        plain = real_decrypt(self, token, ttl)
        if not rotated:
            rotated = True
            other_secrets = SecretStore(tmp_path)
            other = CredentialStore(tmp_path, other_secrets)
            try:
                other.set_values("hf", {"key_id": NEW_KEY_ID, "secret": NEW_SECRET})
            finally:
                other.close()
                other_secrets.close()
        return plain

    monkeypatch.setattr(Fernet, "decrypt", decrypt)
    try:
        seen = store.values(store.require("hf"))
        assert rotated
        assert seen in (
            {"key_id": OLD_KEY_ID, "secret": OLD_SECRET},
            {"key_id": NEW_KEY_ID, "secret": NEW_SECRET},
        ), seen
    finally:
        store.close()
        secrets.close()
