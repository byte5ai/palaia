"""Where credentials live (SPEC-705).

* **Values** — in the hub's secret store (:mod:`palaia_hub.upstream.secrets`,
  SPEC-302: Fernet-encrypted, ``0600``), in its own table
  ``credential_values`` beside the ordinary secrets, which no other reader
  in the hub can list, read, write or delete. A credential's values are
  replaced together in one transaction and read together in one statement.
* **Shape** — name, purpose, binding, env, rules, grants, paused, size limit —
  in ``<home>/credentials.sqlite3`` beside it, as JSON per credential. No
  value is ever written there.
* **Journal** — one row per use or refusal: time, credential, caller, method,
  host, path, status, size. Never a body, a header or a query string.
* **Daily counters** — per credential, rule and day, for "allow up to N per
  day".

Both files sit in the hub home, so a backup carries them (SPEC-604); once a
credential exists every archive is encrypted (SPEC-705 "Backup encryption").
"""

from __future__ import annotations

import sqlite3
import threading
import time
from dataclasses import asdict, dataclass
from pathlib import Path
from typing import Any

from ..i18n import define_messages
from ..security.files import harden_directory, harden_sqlite_database
from ..upstream.secrets import SecretStore, SecretStoreError
from .models import STORED, Credential
from .presets import field_label

_T = define_messages(
    "credentials.store",
    {
        "en": {
            "not_found": "There is no credential with this name.",
            "exists": "A credential with this name exists already.",
            "enter_all": "Enter every value of this credential: {labels}.",
            "only_these": "This credential takes only these values: {labels}. Nothing was saved.",
            "line_breaks": "A value cannot contain line breaks. Paste it on one line.",
            "not_stored": "palaia could not store this value. Nothing was saved.",
        },
        "de": {
            "not_found": "Es gibt keine Zugangsdaten mit diesem Namen.",
            "exists": "Zugangsdaten mit diesem Namen gibt es schon.",
            "enter_all": "Gib jeden Wert dieser Zugangsdaten ein: {labels}.",
            "only_these": "Diese Zugangsdaten nehmen nur diese Werte: {labels}. Es "
            "wurde nichts gespeichert.",
            "line_breaks": "Ein Wert darf keine Zeilenumbrüche enthalten. Füg ihn in "
            "einer Zeile ein.",
            "not_stored": "palaia konnte diesen Wert nicht speichern. Es wurde nichts gespeichert.",
        },
        "es": {
            "not_found": "No hay ninguna credencial con este nombre.",
            "exists": "Ya existe una credencial con este nombre.",
            "enter_all": "Introduce todos los valores de esta credencial: {labels}.",
            "only_these": "Esta credencial solo admite estos valores: {labels}. No se guardó nada.",
            "line_breaks": "Un valor no puede contener saltos de línea. Pégalo en una sola línea.",
            "not_stored": "palaia no pudo guardar este valor. No se guardó nada.",
        },
        "fr": {
            "not_found": "Il n'y a aucun identifiant de ce nom.",
            "exists": "Un identifiant de ce nom existe déjà.",
            "enter_all": "Saisis chaque valeur de cet identifiant : {labels}.",
            "only_these": "Cet identifiant n'accepte que ces valeurs : {labels}. Rien "
            "n'a été enregistré.",
            "line_breaks": "Une valeur ne peut pas contenir de sauts de ligne. "
            "Colle-la sur une seule ligne.",
            "not_stored": "palaia n'a pas pu enregistrer cette valeur. Rien n'a été enregistré.",
        },
        "it": {
            "not_found": "Non esiste nessuna credenziale con questo nome.",
            "exists": "Esiste già una credenziale con questo nome.",
            "enter_all": "Inserisci ogni valore di questa credenziale: {labels}.",
            "only_these": "Questa credenziale accetta solo questi valori: {labels}. "
            "Non è stato salvato nulla.",
            "line_breaks": "Un valore non può contenere interruzioni di riga. "
            "Incollalo su una sola riga.",
            "not_stored": "palaia non ha potuto salvare questo valore. Non è stato salvato nulla.",
        },
    },
)

DB_NAME = "credentials.sqlite3"
#: Journal rows kept; the oldest are dropped beyond this.
JOURNAL_KEEP = 20_000


#: The answer for a credential name that does not exist. It never repeats the
#: name: what arrives there may be anything (SPEC-705 B8).
NOT_FOUND_DETAIL = _T.text("not_found", locale="en")


class CredentialError(RuntimeError):
    """A credential could not be created or changed.

    ``code`` is stable (``not_found``, ``exists``, ``invalid``,
    ``backup_password_missing``); the message is a plain sentence that never
    contains a value.
    """

    def __init__(self, code: str, message: str) -> None:
        super().__init__(message)
        self.code = code


@dataclass(frozen=True, slots=True)
class JournalEntry:
    """One use or refusal of a credential. Never a body, header or query."""

    ts: float
    credential: str
    caller_kind: str
    caller_id: str
    caller_name: str
    method: str
    host: str
    path: str
    status: int | None
    outcome: str  # "used" | "refused" | "failed"
    reason: str  # the refusal or failure code; "" when used
    bytes_sent: int
    bytes_received: int
    via: str  # "device" | "mcp"

    def as_dict(self) -> dict[str, Any]:
        return asdict(self)


class CredentialStore:
    """The credentials' shapes, journal and counters, plus their values."""

    def __init__(self, home: Path, secrets: SecretStore) -> None:
        self._home = Path(home)
        self._secrets = secrets
        self._path = self._home / DB_NAME
        self._lock = threading.Lock()
        self._conn = sqlite3.connect(self._path, check_same_thread=False)
        self._conn.execute("PRAGMA journal_mode=WAL")
        with self._conn:
            self._conn.executescript(
                """
                CREATE TABLE IF NOT EXISTS credentials (
                    name        TEXT PRIMARY KEY,
                    spec        TEXT NOT NULL
                );
                CREATE TABLE IF NOT EXISTS journal (
                    id              INTEGER PRIMARY KEY AUTOINCREMENT,
                    ts              REAL NOT NULL,
                    credential      TEXT NOT NULL,
                    caller_kind     TEXT NOT NULL,
                    caller_id       TEXT NOT NULL,
                    caller_name     TEXT NOT NULL,
                    method          TEXT NOT NULL,
                    host            TEXT NOT NULL,
                    path            TEXT NOT NULL,
                    status          INTEGER,
                    outcome         TEXT NOT NULL,
                    reason          TEXT NOT NULL,
                    bytes_sent      INTEGER NOT NULL,
                    bytes_received  INTEGER NOT NULL,
                    via             TEXT NOT NULL
                );
                CREATE INDEX IF NOT EXISTS journal_credential ON journal (credential, id);
                CREATE TABLE IF NOT EXISTS counters (
                    credential  TEXT NOT NULL,
                    rule        TEXT NOT NULL,
                    day         TEXT NOT NULL,
                    count       INTEGER NOT NULL,
                    PRIMARY KEY (credential, rule, day)
                );
                """
            )
        harden_sqlite_database(self._path)
        harden_directory(self._home)

    # ------------------------------------------------------------ shapes

    def all(self) -> list[Credential]:
        with self._lock:
            rows = self._conn.execute("SELECT spec FROM credentials ORDER BY name").fetchall()
        return [Credential.model_validate_json(row[0], context=STORED) for row in rows]

    def get(self, name: str) -> Credential | None:
        with self._lock:
            row = self._conn.execute(
                "SELECT spec FROM credentials WHERE name = ?", (name,)
            ).fetchone()
        return Credential.model_validate_json(row[0], context=STORED) if row else None

    def require(self, name: str) -> Credential:
        credential = self.get(name)
        if credential is None:
            raise CredentialError("not_found", _T("not_found"))
        return credential

    def create(self, credential: Credential) -> Credential:
        now = time.time()
        stored = credential.model_copy(
            update={"created_at": now, "updated_at": now, "value_set_at": None}
        )
        with self._lock, self._conn:
            exists = self._conn.execute(
                "SELECT 1 FROM credentials WHERE name = ?", (stored.name,)
            ).fetchone()
            if exists:
                raise CredentialError("exists", _T("exists"))
            self._conn.execute(
                "INSERT INTO credentials (name, spec) VALUES (?, ?)",
                (stored.name, stored.model_dump_json()),
            )
        return stored

    def save(self, credential: Credential) -> Credential:
        """Replace a credential's shape (never its values)."""
        stored = credential.model_copy(update={"updated_at": time.time()})
        # Checked as a stored credential: what the owner changed was checked
        # in full where it came in (``CredentialService.update``); a shape
        # saved before a stricter check keeps saving (``models.STORED``).
        stored = Credential.model_validate(stored.model_dump(), context=STORED)
        with self._lock, self._conn:
            cursor = self._conn.execute(
                "UPDATE credentials SET spec = ? WHERE name = ?",
                (stored.model_dump_json(), stored.name),
            )
        if cursor.rowcount == 0:
            raise CredentialError("not_found", _T("not_found"))
        return stored

    def delete(self, name: str) -> bool:
        credential = self.get(name)
        if credential is None:
            return False
        self._secrets.delete_credential_values(name)
        with self._lock, self._conn:
            self._conn.execute("DELETE FROM credentials WHERE name = ?", (name,))
            self._conn.execute("DELETE FROM counters WHERE credential = ?", (name,))
        return True

    # ------------------------------------------------------------ values

    def set_values(self, name: str, values: dict[str, str]) -> Credential:
        """Store a credential's values, replacing the old ones.

        Every field must be given, non-empty and on one line, and all of
        them are checked before anything is written; then the whole set is
        replaced in one transaction. A half-replaced key pair would send
        one new and one old half.
        """
        credential = self.require(name)
        keys = [f.key for f in credential.fields]
        missing = [k for k in keys if not isinstance(values.get(k), str) or not values.get(k)]
        if missing:
            labels = ", ".join(
                field_label(credential.preset, f) for f in credential.fields if f.key in missing
            )
            raise CredentialError("invalid", _T("enter_all", labels=labels))
        if set(values) - set(keys):
            # The unknown names are not repeated: a value pasted into the
            # wrong place arrives as exactly such a name (SPEC-705 "Safety").
            labels = ", ".join(field_label(credential.preset, f) for f in credential.fields)
            raise CredentialError("invalid", _T("only_these", labels=labels))
        if any(c in values[key] for key in keys for c in "\r\n\0"):
            raise CredentialError("invalid", _T("line_breaks"))
        try:
            self._secrets.put_credential_values(name, {key: values[key] for key in keys})
        except SecretStoreError:
            # The secret store's own text may name what it was given.
            raise CredentialError("invalid", _T("not_stored")) from None
        return self.save(credential.model_copy(update={"value_set_at": time.time()}))

    def values(self, credential: Credential) -> dict[str, str] | None:
        """The credential's values, decrypted, or ``None`` if one is missing.

        **For the gateway's one request only** (:mod:`palaia_hub.credentials.
        engine`): it puts them into a request to a bound host and nowhere else.
        All of them are read at once, so a rotation is never seen half done.
        """
        return self._secrets.credential_values(
            credential.name, [field.key for field in credential.fields]
        )

    def has_values(self, credential: Credential) -> bool:
        stored = self._secrets.credential_value_fields(credential.name)
        return all(field.key in stored for field in credential.fields)

    # ------------------------------------------------------------ counters

    def count_and_add(self, credential: str, rule: str, day: str, limit: int) -> bool:
        """Count one request against a daily limit; ``False`` if it is used up."""
        with self._lock, self._conn:
            row = self._conn.execute(
                "SELECT count FROM counters WHERE credential = ? AND rule = ? AND day = ?",
                (credential, rule, day),
            ).fetchone()
            count = row[0] if row else 0
            if count >= limit:
                return False
            self._conn.execute(
                """
                INSERT INTO counters (credential, rule, day, count) VALUES (?, ?, ?, 1)
                ON CONFLICT(credential, rule, day) DO UPDATE SET count = count + 1
                """,
                (credential, rule, day),
            )
            self._conn.execute("DELETE FROM counters WHERE day < ?", (_days_before(day, 7),))
        return True

    def counts(self, credential: str, day: str) -> dict[str, int]:
        with self._lock:
            rows = self._conn.execute(
                "SELECT rule, count FROM counters WHERE credential = ? AND day = ?",
                (credential, day),
            ).fetchall()
        return {row[0]: row[1] for row in rows}

    # ------------------------------------------------------------ journal

    def journal_add(self, entry: JournalEntry) -> None:
        with self._lock, self._conn:
            self._conn.execute(
                """
                INSERT INTO journal (ts, credential, caller_kind, caller_id, caller_name,
                    method, host, path, status, outcome, reason, bytes_sent,
                    bytes_received, via)
                VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                """,
                (
                    entry.ts,
                    entry.credential,
                    entry.caller_kind,
                    entry.caller_id,
                    entry.caller_name,
                    entry.method,
                    entry.host,
                    entry.path,
                    entry.status,
                    entry.outcome,
                    entry.reason,
                    entry.bytes_sent,
                    entry.bytes_received,
                    entry.via,
                ),
            )
            self._conn.execute(
                "DELETE FROM journal WHERE id <= (SELECT MAX(id) FROM journal) - ?",
                (JOURNAL_KEEP,),
            )

    def journal(self, *, credential: str | None = None, limit: int = 200) -> list[JournalEntry]:
        query = (
            "SELECT ts, credential, caller_kind, caller_id, caller_name, method, host, path, "
            "status, outcome, reason, bytes_sent, bytes_received, via FROM journal"
        )
        args: list[Any] = []
        if credential is not None:
            query += " WHERE credential = ?"
            args.append(credential)
        query += " ORDER BY id DESC LIMIT ?"
        args.append(max(1, min(limit, 1000)))
        with self._lock:
            rows = self._conn.execute(query, args).fetchall()
        return [JournalEntry(*row) for row in rows]

    def close(self) -> None:
        with self._lock:
            self._conn.close()
        harden_sqlite_database(self._path)


def _days_before(day: str, days: int) -> str:
    stamp = time.mktime(time.strptime(day, "%Y-%m-%d")) - days * 86400
    return time.strftime("%Y-%m-%d", time.localtime(stamp))


__all__ = [
    "DB_NAME",
    "CredentialError",
    "CredentialStore",
    "JournalEntry",
    "NOT_FOUND_DETAIL",
]
