"""Issue #829: the files the hub writes once and needs on every start survive a
power cut right after they were written, and what an earlier version left
behind after one does not keep the hub from starting.

A power cut is modelled the way ext4 with delayed allocation behaves: a file
whose bytes were never ``fsync``ed comes back empty. The model watches every
``os.fsync`` and, at the cut, empties each watched file whose inode was not
synced. Before the fix, ``secrets.key`` was created with ``O_EXCL`` and
``os.write`` and never synced, and came back empty on a test VM.
"""

from __future__ import annotations

import errno
import logging
import os
import sqlite3
from collections.abc import Callable, Iterator
from pathlib import Path

import pytest
from cryptography.fernet import Fernet

from palaia_hub.config import DEFAULT_CONFIG_TEMPLATE, config_file_path, load_config
from palaia_hub.market.installed_store import InstalledAddonRecord, InstalledAddonStore
from palaia_hub.mcpb.signing import CERT_FILE, KEY_FILE, MCPB_DIR_NAME, signing_cert_paths
from palaia_hub.oauth.keys import OAUTH_DIR_NAME, SIGNING_KEY_FILE, SigningKey
from palaia_hub.upstream.secrets import (
    SECRETS_DB_NAME,
    SECRETS_KEY_NAME,
    SecretStore,
    SecretStoreError,
)
from palaia_hub.vault.atomic import atomic_create_bytes, is_blank

PowerCut = Callable[..., None]


@pytest.fixture
def power_cut(monkeypatch: pytest.MonkeyPatch) -> Iterator[PowerCut]:
    """``power_cut(path, ...)``: what is left of those files after a power cut."""
    synced: set[int] = set()
    real_fsync = os.fsync

    def fsync(fd: int) -> None:
        real_fsync(fd)
        synced.add(os.fstat(fd).st_ino)

    monkeypatch.setattr(os, "fsync", fsync)

    def cut(*paths: Path) -> None:
        for path in paths:
            if path.exists() and path.stat().st_ino not in synced:
                path.write_bytes(b"")

    yield cut


# --- written once, then the power goes -------------------------------------


def test_the_secret_store_key_survives_a_power_cut_after_the_first_start(
    tmp_path: Path, power_cut: PowerCut
) -> None:
    store = SecretStore(tmp_path)
    store.put("linear-token", "sk-live-4711")
    store.close()
    key = (tmp_path / SECRETS_KEY_NAME).read_bytes()

    power_cut(tmp_path / SECRETS_KEY_NAME)

    store = SecretStore(tmp_path)
    try:
        assert (tmp_path / SECRETS_KEY_NAME).read_bytes() == key
        assert store.get("linear-token") == "sk-live-4711"
    finally:
        store.close()


def test_the_oauth_signing_key_survives_a_power_cut(tmp_path: Path, power_cut: PowerCut) -> None:
    kid = SigningKey.load_or_create(tmp_path).kid

    power_cut(tmp_path / OAUTH_DIR_NAME / SIGNING_KEY_FILE)

    assert SigningKey.load_or_create(tmp_path).kid == kid


def test_the_mcpb_signing_pair_survives_a_power_cut(tmp_path: Path, power_cut: PowerCut) -> None:
    cert_path, key_path = signing_cert_paths(tmp_path)
    cert, key = cert_path.read_bytes(), key_path.read_bytes()

    power_cut(cert_path, key_path)

    assert signing_cert_paths(tmp_path) == (cert_path, key_path)
    assert (cert_path.read_bytes(), key_path.read_bytes()) == (cert, key)


def test_the_default_config_survives_a_power_cut(tmp_path: Path, power_cut: PowerCut) -> None:
    load_config(home=tmp_path)

    power_cut(config_file_path(tmp_path))

    assert config_file_path(tmp_path).read_text(encoding="utf-8") == DEFAULT_CONFIG_TEMPLATE


def test_the_installed_add_ons_survive_a_power_cut(tmp_path: Path, power_cut: PowerCut) -> None:
    store = InstalledAddonStore(tmp_path / "installed.json")
    record = InstalledAddonRecord(
        upstream_key="palaia-fetch",
        entry_id="palaia.fetch",
        name="Fetch",
        kind="container",
        provenance="curated",
        installed_ref="ghcr.io/palaia/addon-fetch:1.0.0",
        image="ghcr.io/palaia/addon-fetch:1.0.0",
        container_name="palaia-addon-fetch",
        installed_at=1234.5,
    )
    store.put(record)

    power_cut(tmp_path / "installed.json")

    assert InstalledAddonStore(tmp_path / "installed.json").get("palaia-fetch") == record


# --- what an earlier version left behind ------------------------------------

#: What a cut-off write leaves: ext4 keeps the name with length 0, XFS can keep
#: the length filled with zero bytes.
RESIDUE = [b"", b"\x00" * 44]


@pytest.mark.parametrize("residue", RESIDUE, ids=["empty", "zeros"])
def test_an_empty_secret_key_with_no_secret_stored_is_replaced(
    tmp_path: Path, residue: bytes, caplog: pytest.LogCaptureFixture
) -> None:
    (tmp_path / SECRETS_KEY_NAME).write_bytes(residue)

    with caplog.at_level(logging.WARNING, logger="palaia_hub.upstream.secrets"):
        store = SecretStore(tmp_path)
    try:
        Fernet((tmp_path / SECRETS_KEY_NAME).read_bytes())  # a usable key now
        store.put("linear-token", "sk-live-4711")
        assert store.get("linear-token") == "sk-live-4711"
    finally:
        store.close()
    assert "No secret was stored with it" in caplog.text


def test_an_empty_secret_key_next_to_a_store_without_its_table_is_replaced(
    tmp_path: Path,
) -> None:
    sqlite3.connect(tmp_path / SECRETS_DB_NAME).close()  # created, never set up
    (tmp_path / SECRETS_KEY_NAME).write_bytes(b"")

    SecretStore(tmp_path).close()

    Fernet((tmp_path / SECRETS_KEY_NAME).read_bytes())


def _stored_secret(home: Path) -> None:
    store = SecretStore(home)
    store.put("linear-token", "sk-live-4711")
    store.close()


def _unreadable_store(home: Path) -> None:
    (home / SECRETS_DB_NAME).write_bytes(b"this is not a database" * 100)


@pytest.mark.parametrize("store_state", [_stored_secret, _unreadable_store])
def test_an_empty_secret_key_is_never_replaced_while_secrets_may_depend_on_it(
    tmp_path: Path, store_state: Callable[[Path], None]
) -> None:
    store_state(tmp_path)
    (tmp_path / SECRETS_KEY_NAME).write_bytes(b"")
    database = (tmp_path / SECRETS_DB_NAME).read_bytes()

    with pytest.raises(SecretStoreError, match="does not contain a usable encryption key"):
        SecretStore(tmp_path)

    assert (tmp_path / SECRETS_KEY_NAME).read_bytes() == b""
    assert (tmp_path / SECRETS_DB_NAME).read_bytes() == database


@pytest.mark.parametrize("residue", RESIDUE, ids=["empty", "zeros"])
def test_an_empty_oauth_signing_key_is_replaced(tmp_path: Path, residue: bytes) -> None:
    path = tmp_path / OAUTH_DIR_NAME / SIGNING_KEY_FILE
    path.parent.mkdir(parents=True)
    path.write_bytes(residue)

    kid = SigningKey.load_or_create(tmp_path).kid

    assert not is_blank(path.read_bytes())
    assert SigningKey.load_or_create(tmp_path).kid == kid


@pytest.mark.parametrize(
    "left",
    [
        {KEY_FILE: "keep"},  # the key was written, the certificate never was
        {KEY_FILE: b"", CERT_FILE: b""},
        {KEY_FILE: "keep", CERT_FILE: b"\x00" * 64},
    ],
    ids=["key-without-cert", "both-empty", "cert-zeros"],
)
def test_an_incomplete_mcpb_signing_pair_is_made_again(
    tmp_path: Path, left: dict[str, bytes | str]
) -> None:
    cert_path, key_path = signing_cert_paths(tmp_path)
    for name in (CERT_FILE, KEY_FILE):
        path = tmp_path / MCPB_DIR_NAME / name
        content = left.get(name)
        if content is None:
            path.unlink()
        elif isinstance(content, bytes):
            path.write_bytes(content)

    assert signing_cert_paths(tmp_path) == (cert_path, key_path)

    from cryptography import x509
    from cryptography.hazmat.primitives import serialization

    cert = x509.load_pem_x509_certificate(cert_path.read_bytes())
    key = serialization.load_pem_private_key(key_path.read_bytes(), password=None)
    info = serialization.PublicFormat.SubjectPublicKeyInfo
    der = serialization.Encoding.DER
    assert cert.public_key().public_bytes(der, info) == key.public_key().public_bytes(der, info)


def test_a_usable_mcpb_signing_pair_is_kept(tmp_path: Path) -> None:
    cert_path, key_path = signing_cert_paths(tmp_path)
    before = (cert_path.read_bytes(), key_path.read_bytes())

    signing_cert_paths(tmp_path)

    assert (cert_path.read_bytes(), key_path.read_bytes()) == before


@pytest.mark.parametrize("residue", RESIDUE, ids=["empty", "zeros"])
def test_an_empty_config_file_means_the_defaults_and_gets_the_default_file(
    tmp_path: Path, residue: bytes
) -> None:
    config_file_path(tmp_path).write_bytes(residue)

    config = load_config(home=tmp_path)

    assert config.mode == "locked"
    assert config_file_path(tmp_path).read_text(encoding="utf-8") == DEFAULT_CONFIG_TEMPLATE


def test_an_empty_config_file_on_a_read_only_mount_still_means_the_defaults(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    config_file_path(tmp_path).write_bytes(b"\x00" * 16)

    def read_only(*_args: object, **_kwargs: object) -> None:
        raise OSError(errno.EROFS, "Read-only file system")

    monkeypatch.setattr("palaia_hub.vault.atomic.atomic_write_text", read_only)

    assert load_config(home=tmp_path).mode == "locked"


# --- the primitive -----------------------------------------------------------


def test_create_never_replaces_a_file_that_exists(tmp_path: Path) -> None:
    path = tmp_path / "key"
    assert atomic_create_bytes(path, b"first")
    assert not atomic_create_bytes(path, b"second")
    assert path.read_bytes() == b"first"
    assert [p.name for p in tmp_path.iterdir()] == ["key"]  # no temp file left


def test_create_without_hard_links_still_never_replaces_a_file(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    def no_links(*_args: object) -> None:
        raise OSError(errno.EPERM, "Operation not permitted")

    monkeypatch.setattr(os, "link", no_links)
    path = tmp_path / "key"
    assert atomic_create_bytes(path, b"first")
    assert not atomic_create_bytes(path, b"second")
    assert path.read_bytes() == b"first"
    assert [p.name for p in tmp_path.iterdir()] == ["key"]
