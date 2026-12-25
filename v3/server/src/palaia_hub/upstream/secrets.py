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

**Credential values (SPEC-705) are a separate table.** A credential's values
live in the same file under the same key, but in their own table,
``credential_values(credential, field, ciphertext, created_at,
updated_at)``, which the ordinary API (:meth:`SecretStore.put`,
:meth:`~SecretStore.get`, :meth:`~SecretStore.delete`,
:meth:`~SecretStore.names`) never touches, so no other reader in the hub (an
outside server's auth header, a bot, a ``git push``, ``PUT /api/secrets``,
``palaia_secret_set``) can read, overwrite, list or delete one. They are
not a name prefix in the ``secrets`` table on purpose: every name
:func:`validate_secret_name` allows was a legal secret name before
credentials existed, so a prefix would take an existing secret away from
the server that references it and hand it to the credential of the same
name. A credential's values are written in one transaction and read in one
statement (:meth:`SecretStore.put_credential_values`,
:meth:`~SecretStore.credential_values`), so a rotation of a key pair is
never seen half done.

**Sign-ins to outside servers (SPEC-706) are a third table.** The client
registration and the tokens palaia holds for an outside MCP server live in
``upstream_oauth(upstream, issuer, record, ciphertext, created_at,
updated_at)``, keyed per server and per authorization server (its
``issuer``), for the same reason credential values have their own table: no
server's ``auth.secret_name``, no ``PUT /api/secrets`` and no
``palaia_secret_set`` can name, read, list, overwrite or delete one, so an
access token issued for one server can never be sent to another. Only
:mod:`palaia_hub.upstream.oauth` reads them.

**The network route's credentials (SPEC-709) have a table too.** The proxy
password and the Tailscale auth key live in ``route_credentials(name,
address, ciphertext, created_at, updated_at)``: each value next to the
address it belongs to, and found only through it, so a proxy is never sent
another proxy's password. The secret of the same name in ``secrets`` is a
copy for the owner's list of secrets and for an earlier version of palaia;
:mod:`palaia_hub.netroute.credentials`, the only reader and writer, keeps the
two in step (:meth:`SecretStore.write_route_credentials`, one transaction).
"""

from __future__ import annotations

import logging
import re
import secrets
import sqlite3
import threading
import time
from collections.abc import Callable, Iterable, Mapping, Sequence
from dataclasses import dataclass
from pathlib import Path
from typing import Any

from cryptography.fernet import Fernet, InvalidToken

from ..i18n import Text, define_messages
from ..security.files import (
    DIR_MODE,
    FILE_MODE,
    enforce_private_mode,
    harden_directory,
    harden_sqlite_database,
)
from ..state import faults
from ..vault.atomic import atomic_create_bytes, atomic_write_bytes, is_blank

logger = logging.getLogger("palaia_hub.upstream.secrets")

#: The encrypted store, in the hub home.
SECRETS_DB_NAME = "secrets.sqlite3"
#: The Fernet key that store is encrypted under, in the same home.
SECRETS_KEY_NAME = "secrets.key"

#: The name rc15 and rc16 kept each vault push's access token under, in the
#: ``secrets`` table (issue #438, ``vault-remote.<vault>``). Push tokens now
#: have their own table (#986), which no external server, bot or add-on and
#: no ``/api/secrets`` call can name; :class:`palaia_hub.vault_remote.
#: VaultRemotes` moves the old entries over at its start.
LEGACY_PUSH_PREFIX = "vault-remote."

#: The table each vault push's access token lives in (#986, #987): rows are
#: addressed by an id that ``vault-remotes.json`` names together with the
#: push target, so a target and its token are published in one step.
PUSH_TOKENS_TABLE = "push_tokens"


#: Secret names are operator-chosen identifiers that travel through URLs
#: (``PUT /api/secrets/{name}``) and into ``config.yaml`` as plain
#: references. Narrow, boring charset — a bad name is a loud error, never
#: silently sanitized (the same posture ``gateway/config.py`` takes for
#: vault keys and profile paths).
_NAME_RE = re.compile(r"^[a-zA-Z0-9][a-zA-Z0-9._-]{0,127}$")

#: The table credential values live in (SPEC-705; see the module docstring).
CREDENTIAL_VALUES_TABLE = "credential_values"

#: The table sign-ins to outside servers live in (SPEC-706; see the module
#: docstring).
UPSTREAM_OAUTH_TABLE = "upstream_oauth"

#: The table the network route's credentials live in, each with the address
#: it belongs to (SPEC-709; see the module docstring).
ROUTE_CREDENTIALS_TABLE = "route_credentials"
#: Per route credential, how its last change ended (the values below).
ROUTE_CHANGES_TABLE = "route_credential_changes"
#: ``change_open`` there: finished; unfinished, so the secret of the same name
#: is away on purpose; finished, and the owner has to enter it again.
ROUTE_CHANGE_CLOSED, ROUTE_CHANGE_OPEN, ROUTE_CHANGE_ASKED = 0, 1, 2


_T = define_messages(
    "upstream_secrets",
    {
        "en": {
            "bad_name": (
                "{name!r} is not a usable secret name. Use 1-128 characters from "
                "letters, digits, '.', '_' or '-', starting with a letter or digit."
            ),
            "bad_key_file": (
                "{path} does not contain a usable encryption key. Fix: move the "
                "file aside and re-enter your upstream secrets — palaia will "
                "generate a new key. (Every stored secret becomes unreadable, "
                "which is why the file is never overwritten automatically.)"
            ),
            "secret_empty": (
                "secret {name!r} would be empty. Fix: send the actual value, or "
                "delete the secret instead of blanking it."
            ),
            "what_secret": "secret {name!r}",
            "what_push_token": "a vault's git push access token",
            "what_credential_value": "value {field!r} of credential {credential!r}",
            "what_sign_in_record": "the {record} of the sign-in to {upstream!r}",
            "cannot_decrypt": (
                "{what} cannot be decrypted with the current {key}. Fix: re-enter it "
                "(the key changed, or the database was copied without its key)."
            ),
            "held": (
                "{name!r} may be the access token of a vault's git push. Only a signed-in "
                "owner changes it, on the Backups screen, until they said what it is."
            ),
            "token_empty": "the access token would be empty.",
            "credential_needs_name": "a credential's values need its name.",
            "credential_no_value": "credential {credential!r} would have no value.",
            "credential_value_empty": (
                "value {field!r} of credential {credential!r} would be empty."
            ),
            "record_incomplete": "a sign-in record needs its server, issuer, kind and value.",
        },
        "de": {
            "bad_name": (
                "{name!r} ist kein verwendbarer Geheimnisname. Nimm 1–128 Zeichen aus "
                "Buchstaben, Ziffern, „.“, „_“ oder „-“, beginnend mit einem Buchstaben "
                "oder einer Ziffer."
            ),
            "bad_key_file": (
                "{path} enthält keinen verwendbaren Schlüssel. Lösung: Leg die Datei beiseite "
                "und gib deine Upstream-Geheimnisse neu ein — palaia erzeugt einen neuen "
                "Schlüssel. (Jedes gespeicherte Geheimnis wird dadurch unlesbar; deshalb wird "
                "die Datei nie automatisch überschrieben.)"
            ),
            "secret_empty": (
                "Das Geheimnis {name!r} wäre leer. Lösung: Schick den eigentlichen Wert oder "
                "lösch das Geheimnis, statt es zu leeren."
            ),
            "what_secret": "Das Geheimnis {name!r}",
            "what_push_token": "Das Zugriffstoken für den Git-Push eines Gedächtnisses",
            "what_credential_value": "Der Wert {field!r} der Zugangsdaten {credential!r}",
            "what_sign_in_record": "Der Eintrag „{record}“ der Anmeldung bei {upstream!r}",
            "cannot_decrypt": (
                "{what} lässt sich mit dem aktuellen Schlüssel ({key}) nicht entschlüsseln. "
                "Lösung: Gib die Angabe neu ein (der Schlüssel hat sich geändert, oder die "
                "Datenbank wurde ohne ihren Schlüssel kopiert)."
            ),
            "held": (
                "{name!r} könnte das Zugriffstoken für den Git-Push eines Gedächtnisses sein. "
                "Nur ein angemeldeter Inhaber ändert es, im Bereich Backups, bis er gesagt "
                "hat, was es ist."
            ),
            "token_empty": "Das Zugriffstoken wäre leer.",
            "credential_needs_name": "Die Werte von Zugangsdaten brauchen ihren Namen.",
            "credential_no_value": "Die Zugangsdaten {credential!r} hätten keinen Wert.",
            "credential_value_empty": (
                "Der Wert {field!r} der Zugangsdaten {credential!r} wäre leer."
            ),
            "record_incomplete": ("Ein Anmeldeeintrag braucht Server, Aussteller, Art und Wert."),
        },
        "es": {
            "bad_name": (
                "{name!r} no es un nombre de secreto válido. Usa de 1 a 128 caracteres entre "
                "letras, dígitos, '.', '_' o '-', empezando por una letra o un dígito."
            ),
            "bad_key_file": (
                "{path} no contiene una clave de cifrado válida. Solución: aparta el archivo y "
                "vuelve a introducir tus secretos upstream; palaia generará una clave nueva. "
                "(Todos los secretos guardados dejan de poder leerse, por eso el archivo nunca "
                "se sobrescribe automáticamente.)"
            ),
            "secret_empty": (
                "El secreto {name!r} quedaría vacío. Solución: envía el valor real o elimina "
                "el secreto en lugar de vaciarlo."
            ),
            "what_secret": "El secreto {name!r}",
            "what_push_token": "El token de acceso del push de git de una memoria",
            "what_credential_value": "El valor {field!r} de la credencial {credential!r}",
            "what_sign_in_record": "El registro «{record}» del inicio de sesión en {upstream!r}",
            "cannot_decrypt": (
                "{what} no se puede descifrar con la clave actual ({key}). Solución: vuelve a "
                "introducirlo (la clave cambió, o la base de datos se copió sin su clave)."
            ),
            "held": (
                "{name!r} podría ser el token de acceso del push de git de una memoria. Solo "
                "un propietario con sesión iniciada lo cambia, en la pantalla Copias de "
                "seguridad, hasta que diga qué es."
            ),
            "token_empty": "El token de acceso quedaría vacío.",
            "credential_needs_name": "Los valores de una credencial necesitan su nombre.",
            "credential_no_value": "La credencial {credential!r} no tendría ningún valor.",
            "credential_value_empty": (
                "El valor {field!r} de la credencial {credential!r} quedaría vacío."
            ),
            "record_incomplete": (
                "Un registro de inicio de sesión necesita su servidor, emisor, tipo y valor."
            ),
        },
        "fr": {
            "bad_name": (
                "{name!r} n'est pas un nom de secret utilisable. Utilise de 1 à 128 caractères "
                "parmi lettres, chiffres, « . », « _ » ou « - », en commençant par une lettre "
                "ou un chiffre."
            ),
            "bad_key_file": (
                "{path} ne contient pas de clé de chiffrement utilisable. Solution : mets le "
                "fichier de côté et ressaisis tes secrets upstream ; palaia générera une "
                "nouvelle clé. (Tous les secrets enregistrés deviennent illisibles, c'est "
                "pourquoi le fichier n'est jamais écrasé automatiquement.)"
            ),
            "secret_empty": (
                "Le secret {name!r} serait vide. Solution : envoie la vraie valeur, ou "
                "supprime le secret au lieu de le vider."
            ),
            "what_secret": "le secret {name!r}",
            "what_push_token": "le jeton d'accès du push git d'une mémoire",
            "what_credential_value": "la valeur {field!r} de l'identifiant {credential!r}",
            "what_sign_in_record": "l'entrée « {record} » de la connexion à {upstream!r}",
            "cannot_decrypt": (
                "Impossible de déchiffrer {what} avec la clé actuelle ({key}). Solution : "
                "refais la saisie (la clé a changé, ou la base de données a été copiée sans "
                "sa clé)."
            ),
            "held": (
                "{name!r} est peut-être le jeton d'accès du push git d'une mémoire. Seul un "
                "propriétaire connecté le modifie, sur l'écran Sauvegardes, tant qu'il n'a pas "
                "dit ce que c'est."
            ),
            "token_empty": "Le jeton d'accès serait vide.",
            "credential_needs_name": "Les valeurs d'un identifiant ont besoin de son nom.",
            "credential_no_value": "L'identifiant {credential!r} n'aurait aucune valeur.",
            "credential_value_empty": (
                "La valeur {field!r} de l'identifiant {credential!r} serait vide."
            ),
            "record_incomplete": (
                "Une entrée de connexion a besoin de son serveur, de son émetteur, de son "
                "type et de sa valeur."
            ),
        },
        "it": {
            "bad_name": (
                "{name!r} non è un nome di segreto utilizzabile. Usa da 1 a 128 caratteri tra "
                "lettere, cifre, '.', '_' o '-', iniziando con una lettera o una cifra."
            ),
            "bad_key_file": (
                "{path} non contiene una chiave di cifratura utilizzabile. Soluzione: sposta "
                "il file e reinserisci i tuoi segreti upstream; palaia genererà una nuova "
                "chiave. (Ogni segreto salvato diventa illeggibile, per questo il file non "
                "viene mai sovrascritto automaticamente.)"
            ),
            "secret_empty": (
                "Il segreto {name!r} sarebbe vuoto. Soluzione: invia il valore vero oppure "
                "elimina il segreto invece di svuotarlo."
            ),
            "what_secret": "il segreto {name!r}",
            "what_push_token": "il token di accesso del push git di una memoria",
            "what_credential_value": "il valore {field!r} della credenziale {credential!r}",
            "what_sign_in_record": "la voce «{record}» dell'accesso a {upstream!r}",
            "cannot_decrypt": (
                "Impossibile decifrare {what} con la chiave attuale ({key}). Soluzione: "
                "rifai l'inserimento (la chiave è cambiata, o il database è stato copiato "
                "senza la sua chiave)."
            ),
            "held": (
                "{name!r} potrebbe essere il token di accesso del push git di una memoria. "
                "Solo un proprietario con l'accesso eseguito lo modifica, nella schermata "
                "Backup, finché non ha detto di cosa si tratta."
            ),
            "token_empty": "Il token di accesso sarebbe vuoto.",
            "credential_needs_name": "I valori di una credenziale hanno bisogno del suo nome.",
            "credential_no_value": "La credenziale {credential!r} non avrebbe alcun valore.",
            "credential_value_empty": (
                "Il valore {field!r} della credenziale {credential!r} sarebbe vuoto."
            ),
            "record_incomplete": (
                "Una voce di accesso ha bisogno di server, emittente, tipo e valore."
            ),
        },
    },
)


class SecretStoreError(RuntimeError):
    """A secret could not be stored or read back.

    Its message names the secret by *name* and says what went wrong — never
    the value, never the ciphertext. ``str(error)`` puts it into the language
    current at that moment; :attr:`message` is what to keep to show later.
    """

    def __init__(self, message: str | Text) -> None:
        super().__init__(message)
        self.message = message

    def english(self) -> str:
        """The message in English, for logs."""
        return self.message.render("en") if isinstance(self.message, Text) else self.message


def validate_secret_name(name: str) -> str:
    """Return ``name`` if it is a legal secret name, else raise.

    Raises:
        SecretStoreError: the name is empty, too long, or uses characters
            outside ``[A-Za-z0-9._-]``.
    """
    if not _NAME_RE.match(name):
        raise SecretStoreError(_T.later("bad_name", name=name))
    return name


@dataclass(frozen=True, slots=True)
class SecretInfo:
    """What a listing may reveal about a stored secret: never its value."""

    name: str
    created_at: float
    updated_at: float


class RouteCredentialConflict(SecretStoreError):
    """A route credential was to be written for an address that is not, or
    not provably, the one the caller saw (SPEC-709); nothing changed."""


@dataclass(frozen=True, slots=True)
class RouteCredentialState:
    """What is stored of one route credential (SPEC-709). In-process only."""

    #: Address key -> value; ``None``: a row that cannot be decrypted.
    values: dict[str, str | None]
    #: Whether the secret of the same name is stored, and its value
    #: (``None`` also when it cannot be decrypted).
    public_stored: bool
    public: str | None
    #: Whether a change is unfinished: the secret of the same name is away on
    #: purpose. ``None``: not recorded.
    change_open: bool | None
    #: Whether the store has the route credentials' tables at all; without
    #: them no version that keeps a credential with its address ran here.
    has_tables: bool = True
    #: Whether the owner has to enter it again: what an earlier version left
    #: was not taken.
    asked: bool = False


@dataclass(frozen=True, slots=True)
class RouteCredentialWrite:
    """The next state of one route credential (SPEC-709)."""

    name: str
    #: Address key -> value: rows to store.
    put: Mapping[str, str]
    #: Addresses whose rows stay besides :attr:`put`; ``None``: every one.
    keep: frozenset[str] | None
    #: The secret of the same name afterwards; ``None``: none.
    public: str | None
    change_open: bool
    owner_only: bool = False
    #: The owner has to enter it again (:attr:`RouteCredentialState.asked`).
    asked: bool = False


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
            raise SecretStoreError(_T.later("bad_key_file", path=str(path))) from exc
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
            return any(
                _table_holds_rows(conn, table)
                for table in (
                    "secrets",
                    CREDENTIAL_VALUES_TABLE,
                    UPSTREAM_OAUTH_TABLE,
                    ROUTE_CREDENTIALS_TABLE,
                )
            )
        finally:
            conn.close()
    except sqlite3.Error:
        return True
    finally:
        harden_sqlite_database(path)


def _table_holds_rows(conn: sqlite3.Connection, table: str) -> bool:
    """Whether ``table`` holds a row; a table that does not exist holds none
    (a database created but never given its tables, or one from before the
    table was added)."""
    try:
        return conn.execute(f"SELECT 1 FROM {table} LIMIT 1").fetchone() is not None  # noqa: S608 - fixed names
    except sqlite3.OperationalError as exc:
        if "no such table" in str(exc):
            return False
        raise


def holds_credential_values(home: Path) -> bool:
    """Whether ``<home>/secrets.sqlite3`` holds a credential's value, read
    without opening the store for writing. Anything that cannot be read
    counts as holding one (a caller deciding whether a backup must be
    encrypted fails closed)."""
    path = Path(home) / SECRETS_DB_NAME
    if not path.exists():
        return False
    try:
        # Not ``mode=ro``: a WAL database whose ``-shm`` is gone cannot be
        # opened read-only, and that would read as "holds one" on every hub.
        # Reading writes nothing; the siblings SQLite may create are
        # narrowed below, as everywhere else.
        conn = sqlite3.connect(path)
        try:
            return _table_holds_rows(conn, CREDENTIAL_VALUES_TABLE)
        finally:
            conn.close()
    except sqlite3.Error:
        return True
    finally:
        harden_sqlite_database(path)


class SecretStore:
    """Write-mostly encrypted key/value store for upstream credentials.

    Args:
        home: the hub home. ``<home>/secrets.sqlite3`` and
            ``<home>/secrets.key`` are created there, both ``0600``.

    The API is deliberately tiny and matches the SPEC exactly:
    :meth:`put`, :meth:`get`, :meth:`delete`, :meth:`names`; credential
    values (SPEC-705) have their own methods and table.

    One connection is shared by the hub's threads, so every use of it holds
    :attr:`_lock`: a transaction of one thread is never committed, or read
    half done, by another.
    """

    def __init__(self, home: Path) -> None:
        self._home = Path(home)
        self._key = load_or_create_key(self._home)
        self._fernet = Fernet(self._key)
        self._path = self._home / SECRETS_DB_NAME
        self._lock = threading.RLock()
        self._conn = sqlite3.connect(self._path, check_same_thread=False)
        self._conn.execute("PRAGMA journal_mode=WAL")
        # Every commit synced to disk, not only at a checkpoint: a caller
        # that deletes an old secret once its copy is stored relies on the
        # copy surviving a power cut (#1242).
        self._conn.execute("PRAGMA synchronous=FULL")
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
        self._conn.execute(
            f"""
            CREATE TABLE IF NOT EXISTS {CREDENTIAL_VALUES_TABLE} (
                credential  TEXT NOT NULL,
                field       TEXT NOT NULL,
                ciphertext  BLOB NOT NULL,
                created_at  REAL NOT NULL,
                updated_at  REAL NOT NULL,
                PRIMARY KEY (credential, field)
            )
            """
        )
        self._conn.execute(
            f"""
            CREATE TABLE IF NOT EXISTS {UPSTREAM_OAUTH_TABLE} (
                upstream    TEXT NOT NULL,
                issuer      TEXT NOT NULL,
                record      TEXT NOT NULL,
                ciphertext  BLOB NOT NULL,
                created_at  REAL NOT NULL,
                updated_at  REAL NOT NULL,
                PRIMARY KEY (upstream, issuer, record)
            )
            """
        )
        self._conn.execute(
            f"""
            CREATE TABLE IF NOT EXISTS {PUSH_TOKENS_TABLE} (
                id          TEXT PRIMARY KEY,
                vault       TEXT NOT NULL,
                ciphertext  BLOB NOT NULL,
                created_at  REAL NOT NULL
            )
            """
        )
        self._conn.commit()
        #: #986: secrets that may be a vault push's token or a connector's
        #: key (an rc15 entry both name); only the owner reads, changes or
        #: removes one until they decided which it is.
        self._held: set[str] = set()
        #: #1091: rules that hold every name they match, for when the names
        #: could not be listed; a name the owner released is exempt.
        self._held_rules: list[Callable[[str], bool]] = []
        self._released: set[str] = set()
        # SPEC-502 finding: the paragraph that used to stand here claimed
        # SQLite creates the ``-wal``/``-shm`` siblings with the database's
        # own mode. It does not — it creates them under the process umask,
        # so this store's ciphertext pages sat in a world-readable
        # ``secrets.sqlite3-wal`` next to a ``0600`` database until the next
        # checkpoint. :func:`~palaia_hub.security.files.
        # harden_sqlite_database` narrows the whole set, here and on close.
        self._harden()

    # ------------------------------------------------------------------ API

    def put(self, name: str, value: str, *, owner_only: bool = False) -> SecretInfo:
        """Store (or replace) the secret called ``name``.

        Returns the metadata a caller may safely echo back — never the
        value it just wrote. A held name (one that may be a vault push's
        token, #986) needs ``owner_only=True``.
        """
        validate_secret_name(name)
        self._refuse_held(name, owner_only)
        if not value:
            raise SecretStoreError(_T.later("secret_empty", name=name))
        now = time.time()
        ciphertext = self._fernet.encrypt(value.encode("utf-8"))
        faults.point("db-write", self._path)
        with self._lock, self._conn:
            self._put_row(name, ciphertext, now)
        logger.info("stored secret %r (%d bytes of ciphertext)", name, len(ciphertext))
        info = self.info(name)
        assert info is not None  # just written
        return info

    def _put_row(self, name: str, ciphertext: bytes, now: float) -> None:
        """One row of ``secrets``, inside the caller's transaction."""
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

    def get(self, name: str, *, owner_only: bool = False) -> str | None:
        """Decrypt and return the secret called ``name``, or ``None``.

        A held secret (one that may be a vault push's token, #986) is
        ``None`` unless the caller acts for the owner (``owner_only=True``):
        an external server or bot that names one gets nothing to send.

        **In-process callers only** — see this module's docstring. The only
        consumers in this repository are
        :mod:`palaia_hub.upstream.service` (building an upstream's auth
        header or a child process's environment) and
        :mod:`palaia_hub.telegram.service` (a bot token for the duration of
        one Bot API call, a webhook secret for one comparison) and
        :mod:`palaia_hub.vault_remote` (an access token for one ``git push``).
        A credential's values are not secrets in this sense and never read
        here (:meth:`credential_values`).
        """
        if self.is_held(name) and not owner_only:
            return None
        with self._lock:
            row = self._conn.execute(
                "SELECT ciphertext FROM secrets WHERE name = ?", (name,)
            ).fetchone()
        if row is None:
            return None
        return self._decrypt(row[0], _T.later("what_secret", name=name))

    def _decrypt(self, ciphertext: bytes, what: Text) -> str:
        try:
            return self._fernet.decrypt(ciphertext).decode("utf-8")
        except InvalidToken as exc:
            raise SecretStoreError(
                _T.later("cannot_decrypt", what=what, key=SECRETS_KEY_NAME)
            ) from exc

    def delete(self, name: str, *, owner_only: bool = False) -> bool:
        """Remove the secret called ``name``. ``True`` if it existed.

        A held name needs ``owner_only=True``.
        """
        self._refuse_held(name, owner_only)
        faults.point("db-write", self._path)
        with self._lock, self._conn:
            cursor = self._conn.execute("DELETE FROM secrets WHERE name = ?", (name,))
        deleted = cursor.rowcount > 0
        if deleted:
            logger.info("deleted secret %r", name)
        return deleted

    # ------------------------------------------------------- held secrets

    def hold(self, names: Iterable[str]) -> None:
        """Keep ``names`` for the owner until they decided what each is (#986)."""
        with self._lock:
            self._held.update(names)

    def hold_matching(self, rule: Callable[[str], bool]) -> None:
        """Hold every name ``rule`` matches, also one not listed yet (#1091).

        For a start that could not list the secrets: which names exist is
        unknown, so each one is judged when it is read.
        """
        with self._lock:
            self._held_rules.append(rule)

    def release(self, name: str) -> None:
        """The owner decided: ``name`` is an ordinary secret again."""
        with self._lock:
            self._held.discard(name)
            self._released.add(name)

    def is_held(self, name: str) -> bool:
        with self._lock:
            if name in self._held:
                return True
            if name in self._released:
                return False
            return any(rule(name) for rule in self._held_rules)

    def _refuse_held(self, name: str, owner_only: bool) -> None:
        if self.is_held(name) and not owner_only:
            raise SecretStoreError(_T.later("held", name=name))

    # ------------------------------------------------------- push tokens

    def put_push_token(self, vault: str, value: str) -> str:
        """Store a new access token for ``vault``'s push; returns its id.

        A new row each time, never an overwrite: the push keeps using the
        token its target names until the target names the new one (#987).
        """
        if not value:
            raise SecretStoreError(_T.later("token_empty"))
        token_id = secrets.token_hex(12)
        ciphertext = self._fernet.encrypt(value.encode("utf-8"))
        faults.point("db-write", self._path)
        with self._lock, self._conn:
            self._conn.execute(
                f"INSERT INTO {PUSH_TOKENS_TABLE} (id, vault, ciphertext, created_at) "
                "VALUES (?, ?, ?, ?)",
                (token_id, vault, ciphertext, time.time()),
            )
        return token_id

    def get_push_token(self, token_id: str) -> str | None:
        """The push token stored under ``token_id``, or ``None``."""
        with self._lock:
            row = self._conn.execute(
                f"SELECT ciphertext FROM {PUSH_TOKENS_TABLE} WHERE id = ?", (token_id,)
            ).fetchone()
        return None if row is None else self._decrypt(row[0], _T.later("what_push_token"))

    def push_token_ids(self) -> dict[str, str]:
        """Every stored push token's id and vault."""
        with self._lock:
            rows = self._conn.execute(f"SELECT id, vault FROM {PUSH_TOKENS_TABLE}").fetchall()
        return {str(r[0]): str(r[1]) for r in rows}

    def delete_push_token(self, token_id: str) -> bool:
        faults.point("db-write", self._path)
        with self._lock, self._conn:
            cursor = self._conn.execute(
                f"DELETE FROM {PUSH_TOKENS_TABLE} WHERE id = ?", (token_id,)
            )
        return cursor.rowcount > 0

    def names(self) -> list[SecretInfo]:
        """Every stored secret's name and timestamps, sorted by name.

        Credential values are not secrets in this sense and not listed.
        """
        with self._lock:
            rows = self._conn.execute(
                "SELECT name, created_at, updated_at FROM secrets ORDER BY name"
            ).fetchall()
        return [SecretInfo(name=r[0], created_at=r[1], updated_at=r[2]) for r in rows]

    def info(self, name: str) -> SecretInfo | None:
        """One secret's metadata, or ``None`` — never its value."""
        with self._lock:
            row = self._conn.execute(
                "SELECT name, created_at, updated_at FROM secrets WHERE name = ?", (name,)
            ).fetchone()
        if row is None:
            return None
        return SecretInfo(name=row[0], created_at=row[1], updated_at=row[2])

    def has(self, name: str) -> bool:
        """Whether a secret called ``name`` exists."""
        return self.info(name) is not None

    # ------------------------------------------------- credential values

    def put_credential_values(self, credential: str, values: Mapping[str, str]) -> None:
        """Replace every value of ``credential`` (SPEC-705) at once.

        For :mod:`palaia_hub.credentials` only. Every value is checked and
        encrypted before anything is written, and the old set is replaced
        by the new one in one transaction: a key pair is either all old or
        all new, never one new and one old half.
        """
        if not credential:
            raise SecretStoreError(_T.later("credential_needs_name"))
        if not values:
            raise SecretStoreError(_T.later("credential_no_value", credential=credential))
        encrypted: list[tuple[str, bytes]] = []
        for field, value in values.items():
            if not isinstance(value, str) or not value:
                raise SecretStoreError(
                    _T.later("credential_value_empty", field=field, credential=credential)
                )
            encrypted.append((field, self._fernet.encrypt(value.encode("utf-8"))))
        now = time.time()
        with self._lock, self._conn:
            self._conn.execute(
                f"DELETE FROM {CREDENTIAL_VALUES_TABLE} WHERE credential = ?",  # noqa: S608
                (credential,),
            )
            self._conn.executemany(
                f"""
                INSERT INTO {CREDENTIAL_VALUES_TABLE}
                    (credential, field, ciphertext, created_at, updated_at)
                VALUES (?, ?, ?, ?, ?)
                """,  # noqa: S608 - fixed table name
                [(credential, field, ct, now, now) for field, ct in encrypted],
            )
        logger.info("stored the %d values of credential %r", len(encrypted), credential)

    def credential_values(self, credential: str, fields: Sequence[str]) -> dict[str, str] | None:
        """``credential``'s values for ``fields``, decrypted, or ``None`` if
        one is missing. For the gateway's one request only.

        All of them come from one statement, so a rotation running at the
        same time is seen either entirely or not at all.
        """
        with self._lock:
            rows = self._conn.execute(
                f"SELECT field, ciphertext FROM {CREDENTIAL_VALUES_TABLE} "  # noqa: S608
                "WHERE credential = ?",
                (credential,),
            ).fetchall()
        stored = {row[0]: row[1] for row in rows}
        if not fields or any(field not in stored for field in fields):
            return None
        return {
            field: self._decrypt(
                stored[field],
                _T.later("what_credential_value", field=field, credential=credential),
            )
            for field in fields
        }

    def credential_value_fields(self, credential: str) -> set[str]:
        """Which of ``credential``'s values are stored — never a value."""
        with self._lock:
            rows = self._conn.execute(
                f"SELECT field FROM {CREDENTIAL_VALUES_TABLE} WHERE credential = ?",  # noqa: S608
                (credential,),
            ).fetchall()
        return {row[0] for row in rows}

    def delete_credential_values(self, credential: str) -> int:
        """Remove every value of ``credential``; how many there were."""
        with self._lock, self._conn:
            cursor = self._conn.execute(
                f"DELETE FROM {CREDENTIAL_VALUES_TABLE} WHERE credential = ?",  # noqa: S608
                (credential,),
            )
        if cursor.rowcount:
            logger.info("deleted the values of credential %r", credential)
        return cursor.rowcount

    # ------------------------------------------------- route credentials

    def _readable(self, ciphertext: bytes) -> str | None:
        try:
            return self._fernet.decrypt(ciphertext).decode("utf-8")
        except (InvalidToken, UnicodeDecodeError):
            return None

    def _has_route_tables(self) -> bool:
        return (
            self._conn.execute(
                "SELECT 1 FROM sqlite_master WHERE type = 'table' AND name IN (?, ?)",
                (ROUTE_CREDENTIALS_TABLE, ROUTE_CHANGES_TABLE),
            ).fetchone()
            is not None
        )

    def _create_route_tables(self) -> None:
        """Inside the caller's transaction. Not made with the store's other
        tables: that they are missing says that no version which keeps a
        route credential with its address ever wrote one here, and only then
        the secret of the same name is taken over (SPEC-709)."""
        self._conn.execute(
            f"""
            CREATE TABLE IF NOT EXISTS {ROUTE_CREDENTIALS_TABLE} (
                name        TEXT NOT NULL,
                address     TEXT NOT NULL,
                ciphertext  BLOB NOT NULL,
                created_at  REAL NOT NULL,
                updated_at  REAL NOT NULL,
                PRIMARY KEY (name, address)
            )
            """
        )
        self._conn.execute(
            f"""
            CREATE TABLE IF NOT EXISTS {ROUTE_CHANGES_TABLE} (
                name         TEXT PRIMARY KEY,
                change_open  INTEGER NOT NULL
            )
            """
        )

    def route_credential(self, name: str, address: str) -> str | None:
        """The route credential ``name`` that belongs to ``address``, or
        ``None``: there is none, or it cannot be decrypted (SPEC-709).

        For :mod:`palaia_hub.netroute.credentials` only.
        """
        with self._lock:
            if not self._has_route_tables():
                return None
            row = self._conn.execute(
                f"SELECT ciphertext FROM {ROUTE_CREDENTIALS_TABLE} "  # noqa: S608 - fixed name
                "WHERE name = ? AND address = ?",
                (name, address),
            ).fetchone()
        return None if row is None else self._readable(row[0])

    def route_credential_state(self, name: str) -> RouteCredentialState:
        """Everything stored of the route credential ``name``."""
        rows: list[Any] = []
        change = None
        with self._lock:
            has_tables = self._has_route_tables()
            if has_tables:
                rows = self._conn.execute(
                    f"SELECT address, ciphertext FROM {ROUTE_CREDENTIALS_TABLE} "  # noqa: S608
                    "WHERE name = ?",
                    (name,),
                ).fetchall()
                change = self._conn.execute(
                    f"SELECT change_open FROM {ROUTE_CHANGES_TABLE} WHERE name = ?",  # noqa: S608
                    (name,),
                ).fetchone()
            public = self._conn.execute(
                "SELECT ciphertext FROM secrets WHERE name = ?", (name,)
            ).fetchone()
        return RouteCredentialState(
            values={str(row[0]): self._readable(row[1]) for row in rows},
            public_stored=public is not None,
            public=None if public is None else self._readable(public[0]),
            change_open=None if change is None else change[0] == ROUTE_CHANGE_OPEN,
            has_tables=has_tables,
            asked=change is not None and change[0] == ROUTE_CHANGE_ASKED,
        )

    def write_route_credentials(self, writes: Sequence[RouteCredentialWrite]) -> None:
        """Bring the given route credentials into their next state, all in
        one transaction: a process end leaves all of it or nothing."""
        encrypted: list[tuple[RouteCredentialWrite, dict[str, bytes], bytes | None]] = []
        for write in writes:
            validate_secret_name(write.name)
            self._refuse_held(write.name, write.owner_only)
            if write.public == "" or "" in write.put.values():
                raise SecretStoreError(_T.later("secret_empty", name=write.name))
            rows = {a: self._fernet.encrypt(v.encode("utf-8")) for a, v in write.put.items()}
            public = (
                None if write.public is None else self._fernet.encrypt(write.public.encode("utf-8"))
            )
            encrypted.append((write, rows, public))
        now = time.time()
        faults.point("db-write", self._path)
        with self._lock, self._conn:
            # Explicitly: without it, creating a table is its own transaction.
            self._conn.execute("BEGIN IMMEDIATE")
            self._create_route_tables()
            for write, rows, public in encrypted:
                if write.keep is not None:
                    kept = sorted({*write.keep, *rows})
                    marks = ", ".join("?" * len(kept))
                    self._conn.execute(
                        f"DELETE FROM {ROUTE_CREDENTIALS_TABLE} "  # noqa: S608 - fixed name
                        f"WHERE name = ? AND address NOT IN ({marks})",
                        (write.name, *kept),
                    )
                self._conn.executemany(
                    f"""
                    INSERT INTO {ROUTE_CREDENTIALS_TABLE}
                        (name, address, ciphertext, created_at, updated_at)
                    VALUES (?, ?, ?, ?, ?)
                    ON CONFLICT(name, address) DO UPDATE SET
                        ciphertext = excluded.ciphertext,
                        updated_at = excluded.updated_at
                    """,  # noqa: S608 - fixed table name
                    [(write.name, address, ct, now, now) for address, ct in rows.items()],
                )
                if public is None:
                    self._conn.execute("DELETE FROM secrets WHERE name = ?", (write.name,))
                else:
                    self._put_row(write.name, public, now)
                self._conn.execute(
                    f"INSERT INTO {ROUTE_CHANGES_TABLE} (name, change_open) VALUES (?, ?) "  # noqa: S608
                    "ON CONFLICT(name) DO UPDATE SET change_open = excluded.change_open",
                    (
                        write.name,
                        ROUTE_CHANGE_OPEN
                        if write.change_open
                        else ROUTE_CHANGE_ASKED
                        if write.asked
                        else ROUTE_CHANGE_CLOSED,
                    ),
                )
        logger.info("stored the route credentials %s", ", ".join(w.name for w in writes))

    # ------------------------------------------- outside-server sign-ins

    def put_oauth_record(self, upstream: str, issuer: str, record: str, value: str) -> None:
        """Store (or replace) one sign-in record of ``upstream`` at ``issuer``
        (SPEC-706): ``record`` is ``client`` or ``tokens``, ``value`` its JSON.

        For :mod:`palaia_hub.upstream.oauth` only. The value is encrypted
        like every other secret; nothing here logs it.
        """
        if not upstream or not issuer or not record or not value:
            raise SecretStoreError(_T.later("record_incomplete"))
        ciphertext = self._fernet.encrypt(value.encode("utf-8"))
        now = time.time()
        with self._lock, self._conn:
            self._conn.execute(
                f"""
                INSERT INTO {UPSTREAM_OAUTH_TABLE}
                    (upstream, issuer, record, ciphertext, created_at, updated_at)
                VALUES (?, ?, ?, ?, ?, ?)
                ON CONFLICT(upstream, issuer, record) DO UPDATE SET
                    ciphertext = excluded.ciphertext,
                    updated_at = excluded.updated_at
                """,  # noqa: S608 - fixed table name
                (upstream, issuer, record, ciphertext, now, now),
            )

    def replace_oauth_record(self, upstream: str, issuer: str, record: str, value: str) -> None:
        """Make ``value`` the only ``record`` of ``upstream``, at ``issuer``:
        the ``record`` rows of every other issuer are removed in the same
        transaction, so a failed write leaves the old ones in place."""
        if not upstream or not issuer or not record or not value:
            raise SecretStoreError(_T.later("record_incomplete"))
        ciphertext = self._fernet.encrypt(value.encode("utf-8"))
        now = time.time()
        with self._lock, self._conn:
            self._conn.execute(
                f"DELETE FROM {UPSTREAM_OAUTH_TABLE} "  # noqa: S608 - fixed table name
                "WHERE upstream = ? AND record = ? AND issuer != ?",
                (upstream, record, issuer),
            )
            self._conn.execute(
                f"""
                INSERT INTO {UPSTREAM_OAUTH_TABLE}
                    (upstream, issuer, record, ciphertext, created_at, updated_at)
                VALUES (?, ?, ?, ?, ?, ?)
                ON CONFLICT(upstream, issuer, record) DO UPDATE SET
                    ciphertext = excluded.ciphertext,
                    updated_at = excluded.updated_at
                """,  # noqa: S608 - fixed table name
                (upstream, issuer, record, ciphertext, now, now),
            )

    def oauth_record(self, upstream: str, issuer: str, record: str) -> str | None:
        """One sign-in record, decrypted, or ``None``. In-process only."""
        with self._lock:
            row = self._conn.execute(
                f"SELECT ciphertext FROM {UPSTREAM_OAUTH_TABLE} "  # noqa: S608
                "WHERE upstream = ? AND issuer = ? AND record = ?",
                (upstream, issuer, record),
            ).fetchone()
        if row is None:
            return None
        return self._decrypt(
            row[0], _T.later("what_sign_in_record", record=record, upstream=upstream)
        )

    def oauth_issuers(self, upstream: str, record: str) -> list[tuple[str, float]]:
        """``(issuer, updated_at)`` of every ``record`` kept for ``upstream``,
        newest first — never a value."""
        with self._lock:
            rows = self._conn.execute(
                f"SELECT issuer, updated_at FROM {UPSTREAM_OAUTH_TABLE} "  # noqa: S608
                "WHERE upstream = ? AND record = ? ORDER BY updated_at DESC, issuer",
                (upstream, record),
            ).fetchall()
        return [(row[0], row[1]) for row in rows]

    def delete_oauth_records(
        self, upstream: str, *, issuer: str | None = None, record: str | None = None
    ) -> int:
        """Remove ``upstream``'s sign-in records, all of them or those of one
        issuer and/or kind; how many there were."""
        clauses = ["upstream = ?"]
        params: list[str] = [upstream]
        if issuer is not None:
            clauses.append("issuer = ?")
            params.append(issuer)
        if record is not None:
            clauses.append("record = ?")
            params.append(record)
        with self._lock, self._conn:
            cursor = self._conn.execute(
                f"DELETE FROM {UPSTREAM_OAUTH_TABLE} WHERE {' AND '.join(clauses)}",  # noqa: S608
                params,
            )
        if cursor.rowcount:
            logger.info("deleted %d sign-in records of %r", cursor.rowcount, upstream)
        return cursor.rowcount

    def _harden(self) -> None:
        """Re-narrow the database, its write-ahead siblings and the home."""
        harden_sqlite_database(self._path)
        harden_directory(self._home)

    def close(self) -> None:
        """Close the SQLite handle."""
        with self._lock:
            self._conn.close()
        # Closing checkpoints and removes the ``-wal``/``-shm`` pair; a
        # rollback ``-journal`` can appear in its place on some platforms,
        # so the whole set is narrowed again here rather than assumed gone.
        self._harden()


__all__ = [
    "CREDENTIAL_VALUES_TABLE",
    "LEGACY_PUSH_PREFIX",
    "PUSH_TOKENS_TABLE",
    "ROUTE_CHANGES_TABLE",
    "ROUTE_CHANGE_ASKED",
    "ROUTE_CHANGE_CLOSED",
    "ROUTE_CHANGE_OPEN",
    "ROUTE_CREDENTIALS_TABLE",
    "RouteCredentialConflict",
    "RouteCredentialState",
    "RouteCredentialWrite",
    "SECRETS_DB_NAME",
    "SECRETS_KEY_NAME",
    "SecretInfo",
    "SecretStore",
    "SecretStoreError",
    "UPSTREAM_OAUTH_TABLE",
    "holds_credential_values",
    "load_or_create_key",
    "validate_secret_name",
]
