"""Vault push tokens on the crash-safe state mechanism (SPEC-707; #986, #987).

* a target and its token are published together: a full disk or a stop
  while both change leaves the old target with the old token (#987);
* an rc15 ``vault-remote.<vault>`` secret becomes the push's token only when
  no external server or bot names it; one only they name is theirs again;
  one both name is held until the owner decides (#986).
"""

from __future__ import annotations

import errno
import json
import os
import subprocess
from collections.abc import Iterator
from pathlib import Path
from typing import Any

import pytest

from palaia_hub.startup import PROBLEM_PAGES, PROBLEMS
from palaia_hub.state.harness import Scenario, run_matrix
from palaia_hub.upstream.secrets import SecretStore
from palaia_hub.vault_remote import REMOTES_FILENAME, VaultRemoteError, VaultRemotes

URL = "https://git.example.test/owner/notes.git"
OTHER = "https://git.example.test/owner/other.git"


@pytest.fixture(autouse=True)
def _forget_start_up_problems() -> Iterator[None]:
    """The start-up problems these tests record are global: leave none behind."""
    yield
    PROBLEMS.clear()
    PROBLEM_PAGES.clear()


def _vault(tmp_path: Path) -> Path:
    root = tmp_path / "vaults" / "work"
    root.mkdir(parents=True, exist_ok=True)
    return root


def _open(home: Path, vault: Path, references: tuple[str, ...] = ()) -> tuple[Any, SecretStore]:
    secrets = SecretStore(home)
    return VaultRemotes(home, secrets, lambda: {"work": vault}, references=lambda: references), (
        secrets
    )


def _pair(home: Path, vault: Path) -> tuple[str | None, str | None]:
    """The target and the token a fresh start pushes with."""
    remotes, secrets = _open(home, vault)
    try:
        remote = remotes.get("work")
        if remote is None:
            return (None, None)
        token = secrets.get_push_token(remote.token_id) if remote.token_id else None
        # A token no target names is gone after the start.
        assert set(secrets.push_token_ids()) <= {remote.token_id}
        return (remote.url, token)
    finally:
        secrets.close()


def test_a_target_and_its_token_change_together_at_every_step(tmp_path: Path) -> None:
    vault = _vault(tmp_path)

    def setup(home: Path) -> None:
        remotes, secrets = _open(home, vault)
        remotes.configure("work", url=URL, token="old-token")
        secrets.close()

    def operation(home: Path) -> None:
        remotes, secrets = _open(home, vault)
        try:
            remotes.configure("work", url=OTHER, token="new-token")
        finally:
            secrets.close()

    matrix = run_matrix(
        tmp_path / "runs",
        Scenario(setup=setup, operation=operation, observe=lambda home: _pair(home, vault)),
    )
    assert matrix.before == (URL, "old-token")
    assert matrix.after == (OTHER, "new-token")


def test_a_full_disk_while_changing_both_keeps_the_old_pair(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """#987: the probe — ENOSPC on the target's write."""
    home = tmp_path / "home"
    vault = _vault(tmp_path)
    remotes, secrets = _open(home, vault)
    remotes.configure("work", url=URL, token="old-token")
    real = os.replace

    def full(src: Any, dst: Any, *args: Any, **kwargs: Any) -> None:
        if Path(dst).name == REMOTES_FILENAME:
            raise OSError(errno.ENOSPC, os.strerror(errno.ENOSPC), str(dst))
        real(src, dst, *args, **kwargs)

    monkeypatch.setattr(os, "replace", full)
    with pytest.raises((OSError, VaultRemoteError)):
        remotes.configure("work", url=OTHER, token="new-token")
    monkeypatch.undo()
    secrets.close()
    assert _pair(home, vault) == (URL, "old-token")


def _rc15(home: Path, vault: Path, value: str, *, pushed: str | None) -> None:
    """A home as rc16 left it: the token as the secret ``vault-remote.<vault>``."""
    secrets = SecretStore(home)
    secrets.put(f"vault-remote.{pushed or 'ci'}", value)
    secrets.close()
    if pushed is not None:
        (home / REMOTES_FILENAME).write_text(
            json.dumps({"vaults": {pushed: {"url": URL, "branch": "main"}}}), encoding="utf-8"
        )


def test_an_rc16_push_token_moves_to_its_own_table(tmp_path: Path) -> None:
    home = tmp_path / "home"
    vault = _vault(tmp_path)
    _rc15(home, vault, "the-push-token", pushed="work")
    remotes, secrets = _open(home, vault)
    try:
        remote = remotes.get("work")
        assert remote is not None and remote.token_id is not None
        assert secrets.get_push_token(remote.token_id) == "the-push-token"
        # Nothing that names a secret reaches it any more.
        assert secrets.get("vault-remote.work") is None
        assert secrets.get("vault-remote.work", owner_only=True) is None
    finally:
        secrets.close()


def test_an_rc15_connector_secret_with_the_old_name_is_the_connectors_again(
    tmp_path: Path,
) -> None:
    """#986: locked for its connector since rc16, though no push named it."""
    home = tmp_path / "home"
    vault = _vault(tmp_path)
    _rc15(home, vault, "the-connector-key", pushed=None)
    remotes, secrets = _open(home, vault, references=("vault-remote.ci",))
    try:
        assert secrets.get("vault-remote.ci") == "the-connector-key"
        assert remotes.get("ci") is None
    finally:
        secrets.close()


@pytest.mark.parametrize("use_for", ["push", "connector"])
def test_a_secret_both_name_is_held_until_the_owner_decides(tmp_path: Path, use_for: str) -> None:
    home = tmp_path / "home"
    vault = _vault(tmp_path)
    subprocess.run(["git", "init", "-q", str(vault)], check=True)  # noqa: S603, S607
    _rc15(home, vault, "whose-is-it", pushed="work")
    remotes, secrets = _open(home, vault, references=("vault-remote.work",))
    try:
        # Neither the push nor the connector uses it.
        assert secrets.get("vault-remote.work") is None
        remote = remotes.get("work")
        assert remote is not None and remote.token_id is None
        with pytest.raises(VaultRemoteError, match="no access token"):
            remotes.push("work", trigger="manual")
        (listed,) = remotes.describe()
        assert listed["legacy_secret"] == "vault-remote.work"
        # Issue #1058: the start-up message links to Backups.
        assert "/settings/backups" in {
            page for message, page in PROBLEM_PAGES.items() if "'vault-remote.work'" in str(message)
        }
        remotes.decide_legacy_secret("work", use_for=use_for)
        remote = remotes.get("work")
        assert remote is not None
        if use_for == "push":
            assert remote.token_id is not None
            assert secrets.get_push_token(remote.token_id) == "whose-is-it"
            assert secrets.get("vault-remote.work", owner_only=True) is None
        else:
            assert remote.token_id is None
            assert secrets.get("vault-remote.work") == "whose-is-it"
    finally:
        secrets.close()
    # The decision holds across a restart.
    again, secrets = _open(home, vault, references=("vault-remote.work",))
    try:
        (listed,) = again.describe()
        assert listed["legacy_secret"] is None
        if use_for == "connector":
            assert secrets.get("vault-remote.work") == "whose-is-it"
    finally:
        secrets.close()


def test_an_unreadable_push_file_keeps_old_push_token_names_for_the_owner(
    tmp_path: Path,
) -> None:
    """#1048: the owner's decision cannot be read, so no ``vault-remote.*``
    secret is handed to an external server or bot that names it."""
    home = tmp_path / "home"
    vault = _vault(tmp_path)
    _rc15(home, vault, "whose-is-it", pushed="work")
    remotes, secrets = _open(home, vault, references=("vault-remote.work",))
    secrets.close()
    assert remotes.problem is None
    (home / REMOTES_FILENAME).write_text("{ not json", encoding="utf-8")

    remotes, secrets = _open(home, vault, references=("vault-remote.work",))
    try:
        assert remotes.problem is not None
        assert secrets.get("vault-remote.work") is None
        assert secrets.get("vault-remote.work", owner_only=True) == "whose-is-it"
    finally:
        secrets.close()

    # Fixed, the decision is read again and applies as before.
    (home / REMOTES_FILENAME).write_text(
        json.dumps({"vaults": {}, "released": ["vault-remote.work"]}), encoding="utf-8"
    )
    remotes, secrets = _open(home, vault, references=("vault-remote.work",))
    try:
        assert remotes.problem is None
        assert secrets.get("vault-remote.work") == "whose-is-it"
    finally:
        secrets.close()


def test_a_failed_move_keeps_the_undecided_old_token_for_the_owner(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """#1048: the move that would hold a secret both name did not run."""
    from palaia_hub.upstream.secrets import SecretStoreError

    home = tmp_path / "home"
    vault = _vault(tmp_path)
    _rc15(home, vault, "whose-is-it", pushed="work")

    def fail(self: Any) -> None:
        raise SecretStoreError("the store is busy")

    monkeypatch.setattr(VaultRemotes, "_migrate_legacy_tokens", fail)
    _remotes, secrets = _open(home, vault, references=("vault-remote.work",))
    try:
        assert secrets.get("vault-remote.work") is None
        assert secrets.get("vault-remote.work", owner_only=True) == "whose-is-it"
    finally:
        secrets.close()


@pytest.mark.parametrize("damaged", [True, False])
def test_a_failed_listing_at_start_keeps_old_push_tokens_held(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, damaged: bool
) -> None:
    """#1091: the secrets could not be listed at the start; once the store
    reads again, no connector gets an old push token."""
    from palaia_hub.upstream.secrets import SecretStoreError

    home = tmp_path / "home"
    vault = _vault(tmp_path)
    _rc15(home, vault, "whose-is-it", pushed="work")
    if damaged:
        (home / REMOTES_FILENAME).write_text("{ not json", encoding="utf-8")
    real_names = SecretStore.names
    calls = {"n": 0}

    def names_once_failing(self: SecretStore) -> Any:
        calls["n"] += 1
        if calls["n"] == 1:
            raise SecretStoreError("the store cannot be read yet")
        return real_names(self)

    monkeypatch.setattr(SecretStore, "names", names_once_failing)
    monkeypatch.setattr(VaultRemotes, "_migrate_legacy_tokens", lambda self: None)
    _remotes, secrets = _open(home, vault, references=("vault-remote.work",))
    try:
        assert calls["n"] >= 1
        # The store reads again: the old push token stays the owner's.
        assert secrets.get("vault-remote.work") is None
        assert secrets.get("vault-remote.work", owner_only=True) == "whose-is-it"
        # A name the push never used is an ordinary secret.
        secrets.put("vault-remote.ci", "connector-key", owner_only=True)
        assert secrets.get("vault-remote.ci") == ("connector-key" if not damaged else None)
    finally:
        secrets.close()
