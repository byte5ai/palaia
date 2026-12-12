"""The encrypted secret store (SPEC-302 deliverable #2 — fixed design).

Upstream API keys, bearer tokens and OAuth client secrets live here, and
nowhere else: not in ``config.yaml`` (which is plain text, edited by hand and
often copied around), not in a client's own configuration file, and never in
a log line or a REST response.

**On-disk shape** (fixed by the SPEC, implemented verbatim):

- ``<home>/secrets.sqlite3`` — one table, ``secrets(name, ciphertext,
  created_at, updated_at)``. Created ``0600`` inside the ``0700`` hub home.
- ``<home>/secrets.key`` — a single Fernet key (``cryptography``, already a
  dependency), created ``0600`` and never briefly world-readable, never
  overwriting an existing key, and on disk before the hub uses it
  (:func:`palaia_hub.vault.atomic.atomic_create_bytes`; issue #829).

Both are re-narrowed on every load via
:func:`palaia_hub.security.files.enforce_private_mode` — the pattern
SPEC-203's signing key established, which SPEC-502 moved into
:mod:`palaia_hub.security.files` so every store in the hub shares one copy
of it. The database's write-ahead siblings are narrowed with it (SPEC-502
finding: they were not, and they carry the same pages).

**The never-return-values rule.** :meth:`SecretStore.get` exists because the
hub itself must decrypt a value to build an upstream's ``Authorization``
header or a child process's environment, since the Telegram connector
runs (issue #439) to put a bot token into one Bot API call or compare a
webhook's secret header, and since vaults can be pushed to a git repository
(issue #438) to put the owner's access token into one ``git push``
(:mod:`palaia_hub.vault_remote`). Those three in-process readers are the
*only* consumers. No
REST response model in this repository has a field a secret value could be
placed in (see :mod:`palaia_hub.upstream.api` — the listing model carries
``name``/``created_at``/``updated_at`` and nothing else), and nothing in this
module logs a value, an exception message containing one, or a ciphertext.
Errors name the *secret's name* only. A test asserts all three halves of
that (``tests/upstream/test_secrets.py``,
``tests/upstream/test_secret_never_leaks.py``).
"""

from __future__ import annotations

import logging
import re
import sqlite3
import time
from dataclasses import dataclass
from pathlib import Path

from cryptography.fernet import Fernet, InvalidToken

from ..security.files import (
    DIR_MODE,
    FILE_MODE,
    enforce_private_mode,
    harden_directory,
    harden_sqlite_database,
)
from ..vault.atomic import atomic_create_bytes, atomic_write_bytes, is_blank

logger = logging.getLogger("palaia_hub.upstream.secrets")

#: The encrypted store, in the hub home.
SECRETS_DB_NAME = "secrets.sqlite3"
#: The Fernet key that store is encrypted under, in the same home.
SECRETS_KEY_NAME = "secrets.key"

#: Secret names are operator-chosen identifiers that travel through URLs
#: (``PUT /api/secrets/{name}``) and into ``config.yaml`` as plain
#: references. Narrow, boring charset — a bad name is a loud error, never
#: silently sanitized (the same posture ``gateway/config.py`` takes for
#: vault keys and profile paths).
_NAME_RE = re.compile(r"^[a-zA-Z0-9][a-zA-Z0-9._-]{0,127}$")

#: Names under this prefix hold the values of credentials (SPEC-705). They
#: live in this store, under its key, but belong to
#: :mod:`palaia_hub.credentials` alone: the ordinary API (:meth:`SecretStore.
#: put`, :meth:`~SecretStore.get`, :meth:`~SecretStore.delete`,
#: :meth:`~SecretStore.names`) neither lists, reads, writes nor deletes them,
#: so no other reader in the hub (an outside server's auth header, a bot, a
#: ``git push``, ``PUT /api/secrets``, ``palaia_secret_set``) can send a
#: credential anywhere but to the hosts it is bound to.
RESERVED_PREFIX = "palaia.credential."


def is_reserved_secret_name(name: str) -> bool:
    """Whether ``name`` belongs to the credential store (SPEC-705)."""
    return name.lower().startswith(RESERVED_PREFIX)


class SecretStoreError(RuntimeError):
    """A secret could not be stored or read back.

    Its message names the secret by *name* and says what went wrong — never
    the value, never the ciphertext.
    """


def validate_secret_name(name: str) -> str:
    """Return ``name`` if it is a legal secret name, else raise.

    Raises:
        SecretStoreError: the name is empty, too long, or uses characters
            outside ``[A-Za-z0-9._-]``.
    """
    if not _NAME_RE.match(name):
        raise SecretStoreError(
            f"{name!r} is not a usable secret name. Use 1-128 characters from "
            "letters, digits, '.', '_' or '-', starting with a letter or digit."
        )
    return name


@dataclass(frozen=True, slots=True)
class SecretInfo:
    """What a listing may reveal about a stored secret: never its value."""

    name: str
    created_at: float
    updated_at: float


def load_or_create_key(home: Path) -> bytes:
    """Load ``<home>/secrets.key``, generating it if absent.

    The home directory is created ``0700`` if missing and re-narrowed if it
    was widened; the key file is created ``0600``, complete and on disk before
    it is used, then re-narrowed on every load.

    A key file that holds nothing (issue #829: a power cut right after the
    first start, before the key reached the disk) is replaced by a new key,
    but only while the store holds no secret: nothing was ever encrypted
    with it, so nothing is lost. With secrets stored it stays an error.
    """
    directory = Path(home)
    directory.mkdir(parents=True, exist_ok=True)
    enforce_private_mode(directory, DIR_MODE)
    path = directory / SECRETS_KEY_NAME
    if path.exists():
        enforce_private_mode(path, FILE_MODE)
        material = path.read_bytes()
        if is_blank(material) and not _store_holds_secrets(directory):
            material = Fernet.generate_key()
            atomic_write_bytes(path, material)
            enforce_private_mode(path, FILE_MODE)
            logger.warning(
                "%s was empty: a start was cut off (a power cut or a crash) before "
                "the key reached the disk. No secret was stored with it, so palaia "
                "made a new key.",
                path,
            )
            return material
        material = material.strip()
        try:
            Fernet(material)
        except (ValueError, TypeError) as exc:
            raise SecretStoreError(
                f"{path} does not contain a usable encryption key. Fix: move the "
                "file aside and re-enter your upstream secrets — palaia will "
                "generate a new key. (Every stored secret becomes unreadable, "
                "which is why the file is never overwritten automatically.)"
            ) from exc
        return material
    material = Fernet.generate_key()
    if not atomic_create_bytes(path, material):
        # Another start created it a moment ago: use that key, not this one.
        return load_or_create_key(home)
    enforce_private_mode(path, FILE_MODE)
    logger.info("generated a new secret-store encryption key at %s", path)
    return material


def _store_holds_secrets(home: Path) -> bool:
    """Whether ``<home>/secrets.sqlite3`` holds at least one secret.

    Anything that cannot be read counts as holding secrets, so a key is
    never replaced on a guess.
    """
    path = home / SECRETS_DB_NAME
    if not path.exists():
        return False
    try:
        conn = sqlite3.connect(path)
        try:
            row = conn.execute("SELECT 1 FROM secrets LIMIT 1").fetchone()
        finally:
            conn.close()
    except sqlite3.OperationalError as exc:
        # A database created but never given its table holds nothing.
        return "no such table" not in str(exc)
    except sqlite3.Error:
        return True
    finally:
        harden_sqlite_database(path)
    return row is not None


class SecretStore:
    """Write-mostly encrypted key/value store for upstream credentials.

    Args:
        home: the hub home. ``<home>/secrets.sqlite3`` and
            ``<home>/secrets.key`` are created there, both ``0600``.

    The API is deliberately tiny and matches the SPEC exactly:
    :meth:`put`, :meth:`get`, :meth:`delete`, :meth:`names`.
    """

    def __init__(self, home: Path) -> None:
        self._home = Path(home)
        self._key = load_or_create_key(self._home)
        self._fernet = Fernet(self._key)
        self._path = self._home / SECRETS_DB_NAME
        self._conn = sqlite3.connect(self._path, check_same_thread=False)
        self._conn.execute("PRAGMA journal_mode=WAL")
        self._conn.execute(
            """
            CREATE TABLE IF NOT EXISTS secrets (
                name        TEXT PRIMARY KEY,
                ciphertext  BLOB NOT NULL,
                created_at  REAL NOT NULL,
                updated_at  REAL NOT NULL
            )
            """
        )
        self._conn.commit()
        # SPEC-502 finding: the paragraph that used to stand here claimed
        # SQLite creates the ``-wal``/``-shm`` siblings with the database's
        # own mode. It does not — it creates them under the process umask,
        # so this store's ciphertext pages sat in a world-readable
        # ``secrets.sqlite3-wal`` next to a ``0600`` database until the next
        # checkpoint. :func:`~palaia_hub.security.files.
        # harden_sqlite_database` narrows the whole set, here and on close.
        self._harden()

    # ------------------------------------------------------------------ API

    def put(self, name: str, value: str) -> SecretInfo:
        """Store (or replace) the secret called ``name``.

        Returns the metadata a caller may safely echo back — never the
        value it just wrote. A name under :data:`RESERVED_PREFIX` is refused.
        """
        if is_reserved_secret_name(name):
            raise SecretStoreError(
                f"{name!r} is kept for palaia's credentials. Fix: choose another name, or "
                "enter a credential under Credentials in the dashboard."
            )
        return self._put(name, value)

    def put_reserved(self, name: str, value: str) -> SecretInfo:
        """Store a credential value (SPEC-705). For :mod:`palaia_hub.credentials` only."""
        if not is_reserved_secret_name(name):
            raise SecretStoreError(f"{name!r} is not a credential value's name.")
        return self._put(name, value)

    def _put(self, name: str, value: str) -> SecretInfo:
        validate_secret_name(name)
        if not value:
            raise SecretStoreError(
                f"secret {name!r} would be empty. Fix: send the actual value, or "
                "delete the secret instead of blanking it."
            )
        now = time.time()
        ciphertext = self._fernet.encrypt(value.encode("utf-8"))
        with self._conn:
            self._conn.execute(
                """
                INSERT INTO secrets (name, ciphertext, created_at, updated_at)
                VALUES (?, ?, ?, ?)
                ON CONFLICT(name) DO UPDATE SET
                    ciphertext = excluded.ciphertext,
                    updated_at = excluded.updated_at
                """,
                (name, ciphertext, now, now),
            )
        logger.info("stored secret %r (%d bytes of ciphertext)", name, len(ciphertext))
        info = self._info(name)
        assert info is not None  # just written
        return info

    def get(self, name: str) -> str | None:
        """Decrypt and return the secret called ``name``, or ``None``.

        **In-process callers only** — see this module's docstring. The only
        consumers in this repository are
        :mod:`palaia_hub.upstream.service` (building an upstream's auth
        header or a child process's environment) and
        :mod:`palaia_hub.telegram.service` (a bot token for the duration of
        one Bot API call, a webhook secret for one comparison) and
        :mod:`palaia_hub.vault_remote` (an access token for one ``git push``).
        A credential value (:data:`RESERVED_PREFIX`) reads as absent here.
        """
        if is_reserved_secret_name(name):
            return None
        return self._get(name)

    def get_reserved(self, name: str) -> str | None:
        """Decrypt a credential value (SPEC-705), for the gateway's one request.

        For :mod:`palaia_hub.credentials` only, which puts it into a request
        to a host the credential is bound to and nowhere else.
        """
        if not is_reserved_secret_name(name):
            return None
        return self._get(name)

    def _get(self, name: str) -> str | None:
        row = self._conn.execute(
            "SELECT ciphertext FROM secrets WHERE name = ?", (name,)
        ).fetchone()
        if row is None:
            return None
        try:
            return self._fernet.decrypt(row[0]).decode("utf-8")
        except InvalidToken as exc:
            raise SecretStoreError(
                f"secret {name!r} cannot be decrypted with the current "
                f"{SECRETS_KEY_NAME}. Fix: re-enter it (the key changed, or the "
                "database was copied without its key)."
            ) from exc

    def delete(self, name: str) -> bool:
        """Remove the secret called ``name``. ``True`` if it existed.

        A credential value (:data:`RESERVED_PREFIX`) is never deleted here.
        """
        if is_reserved_secret_name(name):
            return False
        return self._delete(name)

    def delete_reserved(self, name: str) -> bool:
        """Remove a credential value (SPEC-705). For :mod:`palaia_hub.credentials` only."""
        if not is_reserved_secret_name(name):
            return False
        return self._delete(name)

    def _delete(self, name: str) -> bool:
        with self._conn:
            cursor = self._conn.execute("DELETE FROM secrets WHERE name = ?", (name,))
        deleted = cursor.rowcount > 0
        if deleted:
            logger.info("deleted secret %r", name)
        return deleted

    def names(self) -> list[SecretInfo]:
        """Every stored secret's name and timestamps, sorted by name.

        Credential values (:data:`RESERVED_PREFIX`) are not listed.
        """
        rows = self._conn.execute(
            "SELECT name, created_at, updated_at FROM secrets ORDER BY name"
        ).fetchall()
        return [
            SecretInfo(name=r[0], created_at=r[1], updated_at=r[2])
            for r in rows
            if not is_reserved_secret_name(r[0])
        ]

    def info(self, name: str) -> SecretInfo | None:
        """One secret's metadata, or ``None`` — never its value."""
        if is_reserved_secret_name(name):
            return None
        return self._info(name)

    def reserved_info(self, name: str) -> SecretInfo | None:
        """A credential value's timestamps (SPEC-705) — never the value."""
        if not is_reserved_secret_name(name):
            return None
        return self._info(name)

    def _info(self, name: str) -> SecretInfo | None:
        row = self._conn.execute(
            "SELECT name, created_at, updated_at FROM secrets WHERE name = ?", (name,)
        ).fetchone()
        if row is None:
            return None
        return SecretInfo(name=row[0], created_at=row[1], updated_at=row[2])

    def has(self, name: str) -> bool:
        """Whether a secret called ``name`` exists."""
        return self.info(name) is not None

    def _harden(self) -> None:
        """Re-narrow the database, its write-ahead siblings and the home."""
        harden_sqlite_database(self._path)
        harden_directory(self._home)

    def close(self) -> None:
        """Close the SQLite handle."""
        self._conn.close()
        # Closing checkpoints and removes the ``-wal``/``-shm`` pair; a
        # rollback ``-journal`` can appear in its place on some platforms,
        # so the whole set is narrowed again here rather than assumed gone.
        self._harden()


__all__ = [
    "RESERVED_PREFIX",
    "SECRETS_DB_NAME",
    "SECRETS_KEY_NAME",
    "SecretInfo",
    "SecretStore",
    "SecretStoreError",
    "is_reserved_secret_name",
    "load_or_create_key",
    "validate_secret_name",
]
