"""The backup password and the key pair behind it (SPEC-705, "Backup
encryption", extending SPEC-604).

**Why a key pair, not the password itself.** palaia writes archives with no
person present (a backup target's schedule, issues #297 and #438), so it has
to encrypt without knowing the password. When the owner sets a backup
password, palaia makes an age X25519 key pair, keeps the public key, keeps
the private key only encrypted with the password (age's own passphrase
format, scrypt), and forgets the password. Every archive is then encrypted
to the public key; nothing on the hub can read one again.

**What one archive looks like.** A zip file (stored, not compressed: what is
inside is already compressed and encrypted) with three members:

* ``README.txt`` — how to restore, in plain words;
* ``key.age`` — the private key, encrypted with the backup password. It is
  a standard passphrase-protected age identity file;
* ``backup.tar.gz.age`` — SPEC-604's ``tar.gz`` of the whole hub home,
  encrypted to the public key in the age format (age-encryption.org/v1).

So the archive and the password are all a restore needs, with no palaia
server: ``palaia restore`` (this module's :func:`open_sealed_payload`), or
the standard ``age`` command, which decrypts a passphrase-protected identity
file given to ``-i`` after asking for its passphrase::

    unzip palaia-backup-….zip
    age -d -i key.age -o backup.tar.gz backup.tar.gz.age

A zip and not a tar on the outside because the archive is streamed (the
dashboard download starts before the last vault is read): a tar header must
state its member's size up front, a zip member written to a stream carries
its size after the data (a data descriptor), which every unzip tool reads.

**The cryptography is not palaia's.** Encryption, decryption, key generation
and the passphrase format are pyrage (MIT, Python bindings to rage, the
Rust implementation of age); this module only decides which key goes where.

**Changing and replacing.** Changing the password needs the old one and
re-encrypts the same private key: archives written before keep the old
encrypted key inside them, so they keep needing the old password. A
forgotten password can only be replaced by a new key pair, which protects
new archives only.

**When an archive must be encrypted.** As soon as the key file exists, and
as soon as the hub stores a credential (:func:`credentials_stored`, read
from the credential store itself): a key file lost while credentials exist
stops every archive with a message instead of letting a plain one carry
them. The first password and a plain archive being written are serialised
through a lock on the hub folder itself (:func:`plain_archive_lease`): the
password is set only once every plain archive already running has been
written completely, and a plain archive never starts once it is set, so no
file the hub writes after the password (a credential above all) ever lands
in a plain archive. The lock is ``flock``, so it holds between the hub and
a ``palaia backup`` or ``palaia backup-password`` run in another process;
it ends with the process that holds it and leaves no file behind (issue
#1183: a lock file made by a ``root`` run could not be opened by the hub's
own account again).

**The password never leaves this module's callers' request.** It is never
stored, logged, put in an event, or accepted or returned by an MCP tool;
:func:`password_is_set` is all anything else may learn.
"""

from __future__ import annotations

import base64
import contextlib
import fcntl
import io
import json
import logging
import os
import threading
import time
import zipfile
from collections.abc import Iterator
from dataclasses import dataclass
from pathlib import Path
from typing import IO, Any

import pyrage
from pyrage import passphrase as age_passphrase
from pyrage import x25519

from . import backup_check
from .i18n import define_messages
from .security.files import harden_sqlite_database
from .upstream.secrets import SECRETS_DB_NAME
from .vault.atomic import atomic_write_bytes

logger = logging.getLogger("palaia_hub.backup_crypto")

_T = define_messages(
    "backup_crypto",
    {
        "en": {
            "kept_folder": "{path} holds secrets, keys, credentials or sign-ins: an "
            "earlier restore kept the files from before it there. palaia will not write a "
            "backup without a password that would carry them unencrypted. Fix: set a backup "
            "password in the dashboard (Settings › Backups), or move back from that folder "
            "what you need and delete it.",
            "no_lock_plain": "palaia could not open the hub folder {lock} ({reason}) to keep "
            "a backup without a password apart from setting one. Fix: make the hub folder "
            "readable for the user palaia runs as.",
            "no_lock": "palaia could not open the hub folder {lock} ({reason}). Fix: make the "
            "hub folder readable for the user palaia runs as.",
            "plain_running": "A backup without a password is being written right now. Set the "
            "backup password once it has finished.",
            "key_unreadable": "the backup key file {path} cannot be read ({reason}). Fix: "
            "restore it from a backup, or set a new backup password in the dashboard "
            "(Backups).",
            "key_damaged": "the backup key file {path} is damaged, so palaia cannot write an "
            "encrypted backup. Fix: restore it from a backup, or replace the backup password "
            "in the dashboard (Backups, 'I forgot it').",
            "must_be_text": "The backup password must be text.",
            "too_short": "The backup password must be at least {count} characters.",
            "too_long": "The backup password must be at most {count} characters.",
            "wrong_archive_password": "That is not the backup password this backup was "
            "written with.",
            "already_set": "A backup password is already set. Change it, or replace it if it "
            "is lost.",
            "enter_current": "Enter the current backup password.",
            "not_set": "No backup password is set yet.",
            "key_changed_meanwhile": "the backup password changed while this backup was "
            "being prepared, so it "
            "was not written with the old one. Start the backup again.",
            "password_set_meanwhile": "a backup password was set while this backup was being "
            "prepared, so it is written encrypted from now on. Start the backup again.",
            "key_missing": "this hub stores credentials or sign-ins to outside servers, but "
            "its backup key file {path} is missing, so palaia will not write a backup that "
            "would carry them unencrypted. Fix: set a backup password in the dashboard "
            "(Settings › Backups), or restore the key file from a backup; backups written "
            "before keep needing the password they were written with.",
        },
        "de": {
            "kept_folder": "{path} enthält Geheimnisse, Schlüssel, Zugangsdaten oder "
            "Anmeldungen: Eine frühere Wiederherstellung hat dort die Dateien von vor ihr "
            "aufbewahrt. palaia schreibt kein Backup ohne Passwort, das sie unverschlüsselt "
            "enthielte. Lösung: setz im Dashboard (Einstellungen › Backups) ein "
            "Backup-Passwort oder hol dir aus diesem Ordner zurück, was du brauchst, und "
            "lösch ihn dann.",
            "no_lock_plain": "palaia konnte den Hub-Ordner {lock} nicht öffnen ({reason}), "
            "um ein Backup ohne Passwort vom Setzen eines Passworts fernzuhalten. Lösung: mach "
            "den Hub-Ordner für den Benutzer lesbar, unter dem palaia läuft.",
            "no_lock": "palaia konnte den Hub-Ordner {lock} nicht öffnen ({reason}). Lösung: "
            "mach den Hub-Ordner für den Benutzer lesbar, unter dem palaia läuft.",
            "plain_running": "Gerade wird ein Backup ohne Passwort geschrieben. Setz das "
            "Backup-Passwort, sobald es fertig ist.",
            "key_unreadable": "Die Backup-Schlüsseldatei {path} lässt sich nicht lesen "
            "({reason}). Lösung: stell sie aus einem Backup wieder her oder setz im Dashboard "
            "(Backups) ein neues Backup-Passwort.",
            "key_damaged": "Die Backup-Schlüsseldatei {path} ist beschädigt, deshalb kann "
            "palaia kein verschlüsseltes Backup schreiben. Lösung: stell sie aus einem Backup "
            "wieder her oder ersetz das Backup-Passwort im Dashboard (Backups, „Ich habe es "
            "vergessen“).",
            "must_be_text": "Das Backup-Passwort muss Text sein.",
            "too_short": "Das Backup-Passwort muss mindestens {count} Zeichen lang sein.",
            "too_long": "Das Backup-Passwort darf höchstens {count} Zeichen lang sein.",
            "wrong_archive_password": "Das ist nicht das Backup-Passwort, mit dem dieses "
            "Backup geschrieben wurde.",
            "already_set": "Ein Backup-Passwort ist schon gesetzt. Ändere es oder ersetze es, "
            "wenn es verloren ist.",
            "enter_current": "Gib das aktuelle Backup-Passwort ein.",
            "not_set": "Es ist noch kein Backup-Passwort gesetzt.",
            "key_changed_meanwhile": "Während dieses Backup vorbereitet wurde, "
            "hat sich das Backup-Passwort "
            "geändert, deshalb wurde es nicht mit dem alten geschrieben. Starte das "
            "Backup noch einmal.",
            "password_set_meanwhile": "Während dieses Backup vorbereitet wurde, wurde ein "
            "Backup-Passwort gesetzt, deshalb wird es ab jetzt verschlüsselt geschrieben. "
            "Starte das Backup noch einmal.",
            "key_missing": "Dieser Hub speichert Zugangsdaten oder Anmeldungen bei fremden "
            "Servern, aber seine Backup-Schlüsseldatei {path} fehlt. Deshalb schreibt palaia "
            "kein Backup, das sie unverschlüsselt enthielte. Lösung: setz im Dashboard "
            "(Einstellungen › Backups) ein Backup-Passwort oder stell die Schlüsseldatei aus "
            "einem Backup wieder her; früher geschriebene Backups brauchen weiter das Passwort, "
            "mit dem sie geschrieben wurden.",
        },
        "es": {
            "kept_folder": "{path} contiene secretos, claves, credenciales o inicios de "
            "sesión: una restauración anterior guardó allí los archivos de antes. palaia no "
            "escribirá una copia sin contraseña que los llevaría sin cifrar. Solución: fija "
            "una contraseña en el panel (Ajustes › Copias de seguridad) o recupera de esa "
            "carpeta lo que necesites y bórrala.",
            "no_lock_plain": "palaia no pudo abrir la carpeta del hub {lock} ({reason}) para "
            "mantener una copia sin contraseña separada de la fijación de una contraseña. "
            "Solución: haz que la carpeta del hub sea legible para el usuario con el que corre "
            "palaia.",
            "no_lock": "palaia no pudo abrir la carpeta del hub {lock} ({reason}). Solución: "
            "haz que la carpeta del hub sea legible para el usuario con el que corre palaia.",
            "plain_running": "Ahora mismo se está escribiendo una copia de seguridad sin "
            "contraseña. Fija la contraseña cuando termine.",
            "key_unreadable": "No se puede leer el archivo de clave de las copias de seguridad "
            "{path} ({reason}). Solución: restáuralo desde una copia o fija una contraseña "
            "nueva en el panel (Copias de seguridad).",
            "key_damaged": "El archivo de clave de las copias de seguridad {path} está dañado, "
            "así que palaia no puede escribir una copia cifrada. Solución: restáuralo desde "
            "una copia o reemplaza la contraseña en el panel (Copias de seguridad, «La "
            "olvidé»).",
            "must_be_text": "La contraseña de las copias de seguridad debe ser texto.",
            "too_short": "La contraseña de las copias de seguridad debe tener al menos {count} "
            "caracteres.",
            "too_long": "La contraseña de las copias de seguridad debe tener como máximo "
            "{count} caracteres.",
            "wrong_archive_password": "Esa no es la contraseña con la que se escribió esta "
            "copia de seguridad.",
            "already_set": "Ya hay una contraseña de copias de seguridad. Cámbiala, o "
            "reemplázala si la perdiste.",
            "enter_current": "Escribe la contraseña actual de las copias de seguridad.",
            "not_set": "Todavía no hay contraseña de copias de seguridad.",
            "key_changed_meanwhile": "La contraseña de las copias de seguridad "
            "cambió mientras se preparaba "
            "esta copia, así que no se escribió con la anterior. Vuelve a iniciar la "
            "copia.",
            "password_set_meanwhile": "Se fijó una contraseña mientras se preparaba esta "
            "copia, así que desde ahora se escribe cifrada. Vuelve a iniciar la copia.",
            "key_missing": "Este hub guarda credenciales o inicios de sesión en servidores "
            "externos, pero falta su archivo de clave {path}, así que palaia no escribirá una "
            "copia que los llevaría sin cifrar. Solución: fija una contraseña en el panel "
            "(Ajustes › Copias de seguridad) o restaura el archivo de clave desde una copia; "
            "las copias anteriores siguen necesitando la contraseña con la que se escribieron.",
        },
        "fr": {
            "kept_folder": "{path} contient des secrets, des clés, des identifiants ou des "
            "connexions : une restauration antérieure y a gardé les fichiers d'avant. "
            "palaia n'écrira pas de sauvegarde sans mot de passe qui les contiendrait en "
            "clair. Solution : définis un mot de passe de sauvegarde dans le tableau de bord "
            "(Réglages › Sauvegardes), ou récupère dans ce dossier ce dont tu as besoin, puis "
            "supprime-le.",
            "no_lock_plain": "palaia n'a pas pu ouvrir le dossier du hub {lock} ({reason}) "
            "pour tenir une sauvegarde sans mot de passe à l'écart de la définition d'un mot "
            "de passe. Solution : rends le dossier du hub lisible pour l'utilisateur sous "
            "lequel tourne palaia.",
            "no_lock": "palaia n'a pas pu ouvrir le dossier du hub {lock} ({reason}). "
            "Solution : rends le dossier du hub lisible pour l'utilisateur sous lequel tourne "
            "palaia.",
            "plain_running": "Une sauvegarde sans mot de passe est en cours d'écriture. "
            "Définis le mot de passe une fois qu'elle est terminée.",
            "key_unreadable": "Le fichier de clé des sauvegardes {path} est illisible "
            "({reason}). Solution : restaure-le depuis une sauvegarde ou définis un nouveau "
            "mot de passe dans le tableau de bord (Sauvegardes).",
            "key_damaged": "Le fichier de clé des sauvegardes {path} est endommagé, palaia ne "
            "peut donc pas écrire de sauvegarde chiffrée. Solution : restaure-le depuis une "
            "sauvegarde ou remplace le mot de passe dans le tableau de bord (Sauvegardes, "
            "« Je l'ai oublié »).",
            "must_be_text": "Le mot de passe des sauvegardes doit être du texte.",
            "too_short": "Le mot de passe des sauvegardes doit faire au moins {count} caractères.",
            "too_long": "Le mot de passe des sauvegardes doit faire au plus {count} caractères.",
            "wrong_archive_password": "Ce n'est pas le mot de passe avec lequel cette "
            "sauvegarde a été écrite.",
            "already_set": "Un mot de passe de sauvegarde est déjà défini. Modifie-le, ou "
            "remplace-le s'il est perdu.",
            "enter_current": "Saisis le mot de passe actuel des sauvegardes.",
            "not_set": "Aucun mot de passe de sauvegarde n'est encore défini.",
            "key_changed_meanwhile": "Le mot de passe des sauvegardes a changé pendant "
            "la préparation de cette "
            "sauvegarde, elle n'a donc pas été écrite avec l'ancien. Relance la "
            "sauvegarde.",
            "password_set_meanwhile": "Un mot de passe de sauvegarde a été défini pendant la "
            "préparation de cette sauvegarde, elle est donc écrite chiffrée à partir de "
            "maintenant. Relance la sauvegarde.",
            "key_missing": "Ce hub conserve des identifiants ou des connexions vers des "
            "serveurs extérieurs, mais son fichier de clé {path} est absent : palaia n'écrira "
            "donc pas de sauvegarde qui les contiendrait en clair. Solution : définis un mot "
            "de passe de sauvegarde dans le tableau de bord (Réglages › Sauvegardes) ou "
            "restaure le fichier de clé depuis une sauvegarde ; les sauvegardes antérieures "
            "continuent d'exiger le mot de passe avec lequel elles ont été écrites.",
        },
        "it": {
            "kept_folder": "{path} contiene segreti, chiavi, credenziali o accessi: un "
            "ripristino precedente vi ha conservato i file di prima. palaia non scrive un "
            "backup senza password che li conterrebbe in chiaro. Soluzione: imposta una "
            "password dei backup nella dashboard (Impostazioni › Backup) oppure recupera da "
            "quella cartella ciò che ti serve e poi cancellala.",
            "no_lock_plain": "palaia non ha potuto aprire la cartella dell'hub {lock} "
            "({reason}) per tenere un backup senza password separato dall'impostazione di una "
            "password. Soluzione: rendi la cartella dell'hub leggibile per l'utente con cui "
            "gira palaia.",
            "no_lock": "palaia non ha potuto aprire la cartella dell'hub {lock} ({reason}). "
            "Soluzione: rendi la cartella dell'hub leggibile per l'utente con cui gira palaia.",
            "plain_running": "In questo momento viene scritto un backup senza password. "
            "Imposta la password quando ha finito.",
            "key_unreadable": "Il file della chiave dei backup {path} non si può leggere "
            "({reason}). Soluzione: ripristinalo da un backup oppure imposta una nuova "
            "password nella dashboard (Backup).",
            "key_damaged": "Il file della chiave dei backup {path} è danneggiato, quindi "
            "palaia non può scrivere un backup cifrato. Soluzione: ripristinalo da un backup "
            "oppure sostituisci la password nella dashboard (Backup, «L'ho dimenticata»).",
            "must_be_text": "La password dei backup deve essere testo.",
            "too_short": "La password dei backup deve avere almeno {count} caratteri.",
            "too_long": "La password dei backup deve avere al massimo {count} caratteri.",
            "wrong_archive_password": "Questa non è la password con cui è stato scritto questo "
            "backup.",
            "already_set": "Una password dei backup è già impostata. Cambiala, oppure "
            "sostituiscila se l'hai persa.",
            "enter_current": "Inserisci la password attuale dei backup.",
            "not_set": "Non è ancora impostata nessuna password dei backup.",
            "key_changed_meanwhile": "La password dei backup è cambiata mentre "
            "questo backup veniva preparato, "
            "quindi non è stato scritto con quella vecchia. Avvia di nuovo il backup.",
            "password_set_meanwhile": "Mentre questo backup veniva preparato è stata "
            "impostata una password, quindi da ora viene scritto cifrato. Avvia di nuovo il "
            "backup.",
            "key_missing": "Questo hub conserva credenziali o accessi a server esterni, ma il "
            "suo file della chiave {path} manca, quindi palaia non scrive un backup che li "
            "conterrebbe in chiaro. Soluzione: imposta una password dei backup nella dashboard "
            "(Impostazioni › Backup) oppure ripristina il file della chiave da un backup; i "
            "backup precedenti continuano a richiedere la password con cui sono stati "
            "scritti.",
        },
    },
)


#: Where the public key and the password-encrypted private key live, in the
#: hub home. Inside every archive too: harmless, the private key in it is
#: encrypted with the password, like the ``key.age`` next to it.
KEY_FILE_NAME = "backup-key.json"

#: The lock file earlier builds used to serialise the first password with
#: plain archives being written; the lock is now on the hub folder itself
#: (:func:`plain_archive_lease`). One left behind is never opened and never
#: put into an archive.
LOCK_FILE_NAME = "backup-key.lock"

#: How long setting the first password waits for a plain archive that is
#: still being written before it gives up with a message.
FIRST_PASSWORD_WAIT_SECONDS = 30.0
_LOCK_POLL_SECONDS = 0.1

#: The same minimum as the owner password (``oauth/login.py``): the archive
#: may sit on a share or a drive anyone can copy, so a guessable password is
#: the whole protection gone.
MIN_PASSWORD_LENGTH = 12
MAX_PASSWORD_LENGTH = 1024

#: The members of an encrypted archive (see the module docstring).
README_MEMBER = "README.txt"
KEY_MEMBER = "key.age"
PAYLOAD_MEMBER = "backup.tar.gz.age"

#: The event every set, change and replacement publishes (SPEC-201 bus).
#: ``data`` is ``{"change": "set" | "changed" | "replaced"}``: never the
#: password, never a key.
PASSWORD_SET_EVENT = "backup.password_set"

_KEY_FILE_VERSION = 1

_README = """\
This is a palaia backup, encrypted with your backup password.

It holds three files:
  key.age             the backup key, locked with your backup password
  backup.tar.gz.age   your palaia data, locked with that key
  README.txt          this text

To restore it you need this file and the backup password that was set when
it was written. Without the password nobody can open it, palaia included.

With palaia (the guide "Back up & restore" shows the full command):
  palaia restore palaia-backup-<date>.zip --into <empty folder>

With the free tool "age" (https://age-encryption.org), on any computer:
  unzip palaia-backup-<date>.zip
  age -d -i key.age -o backup.tar.gz backup.tar.gz.age
age asks for the backup password. backup.tar.gz is then the same archive an
unencrypted palaia backup is, and restores the same way.
"""

# One lock for every change to the key file in this process: two clicks (or
# a click and the CLI in the same process) must not both create a key pair.
_LOCK = threading.Lock()


class BackupPasswordError(ValueError):
    """A backup password request that cannot be carried out. The message is
    a plain sentence for the owner and never contains the password."""


class BackupPasswordAlreadySetError(BackupPasswordError):
    """A first password was asked for, but one is already set."""


class BackupPasswordNotSetError(BackupPasswordError):
    """A change was asked for, but no password is set yet."""


class WrongBackupPasswordError(BackupPasswordError):
    """The password given does not unlock the backup key."""


class BackupKeyFileError(RuntimeError):
    """The key file exists but cannot be read. Archives are then refused,
    never silently written unencrypted."""


class PlainArchiveRefusedError(RuntimeError):
    """An archive was about to be written without encryption although this
    hub must encrypt (a password is set, or credentials are stored)."""


@dataclass(frozen=True)
class Sealing:
    """What an archive is encrypted with: the public key, and the private
    key encrypted with the password, which travels inside every archive."""

    recipient: str
    key_file: bytes
    set_at: str


def key_file_path(home: Path) -> Path:
    return home / KEY_FILE_NAME


def password_is_set(home: Path) -> bool:
    """Whether this hub has a backup password (and so encrypts every archive).

    True as soon as the key file exists, also if it is damaged: a damaged
    key file makes archives fail with a message, and must not be read as
    "no password" by anything that waits for one (SPEC-705: the first
    credential needs a backup password).
    """
    return key_file_path(home).is_file()


def credentials_stored(home: Path) -> bool:
    """Whether this hub stores credentials, read from the credential store
    itself (SPEC-705): a credential's shape in ``credentials.sqlite3``, a
    credential's value in the secret store, or a sign-in to an outside server
    kept there (SPEC-706: tokens, client secret), in the hub itself or in a
    folder an earlier restore kept in it. Once one exists every archive
    must be encrypted, whatever happened to the key file. Anything that
    cannot be read counts as "stored", so a damaged file never lets a plain
    archive through.

    The reading itself is :func:`palaia_hub.backup_check.credentials_stored`,
    the one the installer runs before a fresh start writes a backup.
    """
    return bool(_credential_holders(home))


def _credential_holders(home: Path) -> list[Path]:
    """:func:`palaia_hub.backup_check.credential_holders`, with the
    databases it opened narrowed to the owner again."""
    from .credentials.store import DB_NAME  # noqa: PLC0415 - the package imports this module

    holders: list[Path] = []
    try:
        holders = backup_check.credential_holders(home)
    finally:
        for folder in dict.fromkeys([home, *holders]):
            for name in (SECRETS_DB_NAME, DB_NAME):
                if (folder / name).is_file():
                    harden_sqlite_database(folder / name)
    return holders


def plain_archive_refusal(home: Path) -> str | None:
    """Why ``home`` must not be written as a plain archive right now, or
    ``None`` when it may be."""
    if password_is_set(home):
        return _T("password_set_meanwhile")
    holders = _credential_holders(home)
    kept = [folder for folder in holders if folder != home]
    if kept and home not in holders:
        return _T("kept_folder", path=kept[0])
    if holders:
        return _T("key_missing", path=key_file_path(home))
    return None


def _open_lock_file(home: Path) -> int:
    """The hub folder itself, opened to ``flock`` it (issue #1183).

    Nothing is created: a lock file a ``root`` run made stayed, owned by
    ``root``, and the hub's own account could not open it any more."""
    flags = os.O_RDONLY | getattr(os, "O_DIRECTORY", 0) | getattr(os, "O_CLOEXEC", 0)
    return os.open(home, flags)


@contextlib.contextmanager
def plain_archive_lease(home: Path) -> Iterator[None]:
    """Hold off the first backup password while a plain archive is written.

    Taken by every plain archive for the whole time it reads the hub home:
    a shared ``flock`` on the hub folder, which :func:`set_password` takes
    exclusively. Under the lock the plan is checked again, so an
    archive planned plain before a password was set is refused with
    :class:`PlainArchiveRefusedError` instead of written.
    """
    try:
        fd = _open_lock_file(home)
    except OSError as exc:
        raise PlainArchiveRefusedError(_T("no_lock_plain", lock=home, reason=exc.strerror)) from exc
    try:
        fcntl.flock(fd, fcntl.LOCK_SH)
        refusal = plain_archive_refusal(home)
        if refusal is not None:
            raise PlainArchiveRefusedError(refusal)
        yield
    finally:
        os.close(fd)  # releases the lock


@contextlib.contextmanager
def _no_plain_archive_running(home: Path) -> Iterator[None]:
    """The exclusive side of :func:`plain_archive_lease`: wait until no
    plain archive is being written, and keep new ones from starting."""
    try:
        fd = _open_lock_file(home)
    except OSError as exc:
        raise BackupPasswordError(_T("no_lock", lock=home, reason=exc.strerror)) from exc
    try:
        deadline = time.monotonic() + FIRST_PASSWORD_WAIT_SECONDS
        while True:
            try:
                fcntl.flock(fd, fcntl.LOCK_EX | fcntl.LOCK_NB)
                break
            except BlockingIOError:
                if time.monotonic() >= deadline:
                    raise BackupPasswordError(_T("plain_running")) from None
                time.sleep(_LOCK_POLL_SECONDS)
        yield
    finally:
        os.close(fd)


def status(home: Path) -> dict[str, Any]:
    """What the dashboard and MCP may learn: whether a password is set, and
    since when. Nothing else."""
    if not password_is_set(home):
        return {"set": False, "set_at": None}
    try:
        sealing = load_sealing(home)
    except BackupKeyFileError:
        return {"set": True, "set_at": None}
    return {"set": True, "set_at": None if sealing is None else sealing.set_at}


def load_sealing(home: Path) -> Sealing | None:
    """The public key and the encrypted private key, or ``None`` without a
    password. Raises :class:`BackupKeyFileError` for a damaged key file."""
    path = key_file_path(home)
    try:
        raw = path.read_bytes()
    except FileNotFoundError:
        return None
    except OSError as exc:
        raise BackupKeyFileError(_T("key_unreadable", path=path, reason=exc.strerror)) from exc
    try:
        data = json.loads(raw)
        recipient = str(data["recipient"])
        key_file = base64.b64decode(data["key_file"], validate=True)
        x25519.Recipient.from_str(recipient)
        if not key_file.startswith(b"age-encryption.org/v1\n"):
            raise ValueError("not an age file")
        set_at = str(data.get("set_at") or "")
    except (ValueError, KeyError, TypeError, pyrage.RecipientError) as exc:
        raise BackupKeyFileError(_T("key_damaged", path=path)) from exc
    return Sealing(recipient=recipient, key_file=key_file, set_at=set_at)


def require_same_key(home: Path, sealing: Sealing) -> None:
    """Refuse an encrypted archive whose key is no longer the hub's (issue
    #1258): the password set now would not open it. Raises
    :class:`BackupKeyFileError`."""
    if load_sealing(home) != sealing:
        raise BackupKeyFileError(_T("key_changed_meanwhile"))


def _check_new_password(password: object) -> str:
    if not isinstance(password, str):
        raise BackupPasswordError(_T("must_be_text"))
    if len(password) < MIN_PASSWORD_LENGTH:
        raise BackupPasswordError(_T("too_short", count=MIN_PASSWORD_LENGTH))
    if len(password) > MAX_PASSWORD_LENGTH:
        raise BackupPasswordError(_T("too_long", count=MAX_PASSWORD_LENGTH))
    return password


def _identity_text(identity: x25519.Identity) -> bytes:
    """A standard age identity file (the shape ``age-keygen`` writes)."""
    public = identity.to_public()
    return f"# palaia backup key\n# public key: {public}\n{identity}\n".encode()


def _parse_identity(text: bytes) -> x25519.Identity:
    for line in text.decode("utf-8", errors="replace").splitlines():
        line = line.strip()
        if line.startswith("AGE-SECRET-KEY-"):
            return x25519.Identity.from_str(line)
    raise BackupKeyFileError("the backup key holds no age identity")


def unlock_identity(key_file: bytes, password: str) -> x25519.Identity:
    """The private key from its password-encrypted file.

    Raises :class:`WrongBackupPasswordError` when the password does not
    open it.
    """
    try:
        text = age_passphrase.decrypt(key_file, password)
    except pyrage.DecryptError as exc:
        raise WrongBackupPasswordError(_T("wrong_archive_password")) from exc
    return _parse_identity(text)


def _write_key_file(home: Path, identity: x25519.Identity, password: str, set_at: str) -> None:
    encrypted = age_passphrase.encrypt(_identity_text(identity), password)
    payload = {
        "version": _KEY_FILE_VERSION,
        "recipient": str(identity.to_public()),
        "key_file": base64.b64encode(encrypted).decode("ascii"),
        "set_at": set_at,
    }
    # atomic_write_bytes creates its temp file 0600 (mkstemp) and renames it.
    atomic_write_bytes(key_file_path(home), (json.dumps(payload, indent=2) + "\n").encode("utf-8"))


def _now_iso() -> str:
    return time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime())


def set_password(home: Path, password: object) -> None:
    """The first backup password: make the key pair, keep the public key and
    the private key encrypted with ``password``, forget ``password``.

    Waits (up to :data:`FIRST_PASSWORD_WAIT_SECONDS`) for every plain
    archive already being written to finish, and keeps new ones from
    starting meanwhile (:func:`plain_archive_lease`)."""
    checked = _check_new_password(password)
    with _LOCK, _no_plain_archive_running(home):
        if password_is_set(home):
            raise BackupPasswordAlreadySetError(_T("already_set"))
        _write_key_file(home, x25519.Identity.generate(), checked, _now_iso())


def change_password(home: Path, current: object, new: object) -> None:
    """Re-encrypt the same private key with ``new``. Archives written before
    carry the key encrypted with ``current`` and keep needing it."""
    checked = _check_new_password(new)
    if not isinstance(current, str):
        raise WrongBackupPasswordError(_T("enter_current"))
    with _LOCK:
        sealing = load_sealing(home)
        if sealing is None:
            raise BackupPasswordNotSetError(_T("not_set"))
        identity = unlock_identity(sealing.key_file, current)
        if str(identity.to_public()) != sealing.recipient:
            raise BackupKeyFileError("the backup key file does not match its public key")
        _write_key_file(home, identity, checked, _now_iso())


def replace_password(home: Path, new: object) -> None:
    """A lost password: a new key pair under ``new``. Protects new archives
    only; archives written before still need the old password."""
    checked = _check_new_password(new)
    with _LOCK:
        if not password_is_set(home):
            raise BackupPasswordNotSetError(_T("not_set"))
        _write_key_file(home, x25519.Identity.generate(), checked, _now_iso())


# ------------------------------------------------------------------ writing


class _ChunkReader:
    """A ``read(n)`` file object over an iterator of ``bytes`` chunks, for
    :func:`pyrage.encrypt_io`. An exception from the iterator is kept so the
    caller can raise it as itself, not as pyrage's wrapped I/O error."""

    def __init__(self, chunks: Iterator[bytes]) -> None:
        self._chunks = chunks
        self._buffer = b""
        self.error: BaseException | None = None

    def read(self, size: int = -1) -> bytes:
        try:
            while size < 0 or len(self._buffer) < size:
                chunk = next(self._chunks, None)
                if chunk is None:
                    break
                self._buffer += chunk
        except BaseException as exc:
            self.error = exc
            raise
        if size < 0:
            out, self._buffer = self._buffer, b""
        else:
            out, self._buffer = self._buffer[:size], self._buffer[size:]
        return out

    def readinto(self, target: bytearray | memoryview) -> int:
        data = self.read(len(target))
        target[: len(data)] = data
        return len(data)


def _zip_info(name: str, *, now: float) -> zipfile.ZipInfo:
    # Zip times have no zone; unzip tools read them as local time.
    info = zipfile.ZipInfo(name, date_time=time.localtime(now)[:6])
    info.compress_type = zipfile.ZIP_STORED
    # Unix mode 0600 regular file, so unzip on a POSIX system keeps the key
    # and the payload private to whoever unpacks them.
    info.external_attr = (0o100600 & 0xFFFF) << 16
    return info


def write_sealed_archive(
    plain_chunks: Iterator[bytes], sealing: Sealing, out: IO[bytes], *, now: float | None = None
) -> None:
    """Write the encrypted archive (see the module docstring) to ``out``.

    ``plain_chunks`` is SPEC-604's ``tar.gz`` stream; it is encrypted as it
    arrives and never held whole. ``out`` may be a stream that cannot seek.
    """
    stamp = time.time() if now is None else now
    recipient = x25519.Recipient.from_str(sealing.recipient)
    reader = _ChunkReader(plain_chunks)
    with zipfile.ZipFile(out, mode="w", compression=zipfile.ZIP_STORED) as archive:
        archive.writestr(_zip_info(README_MEMBER, now=stamp), _README)
        archive.writestr(_zip_info(KEY_MEMBER, now=stamp), sealing.key_file)
        with archive.open(_zip_info(PAYLOAD_MEMBER, now=stamp), "w", force_zip64=True) as member:
            try:
                pyrage.encrypt_io(reader, member, [recipient])
            except Exception:
                if reader.error is not None:
                    raise reader.error from None
                raise


# ------------------------------------------------------------------ reading


def is_sealed_archive(path: Path) -> bool:
    """Whether ``path`` is an encrypted palaia archive (a zip holding the
    key and the payload), as opposed to SPEC-604's plain ``tar.gz``."""
    if not zipfile.is_zipfile(path):
        return False
    with zipfile.ZipFile(path) as archive:
        names = set(archive.namelist())
    return {KEY_MEMBER, PAYLOAD_MEMBER} <= names


class _PipeWriter:
    def __init__(self, fd: int) -> None:
        self._handle = os.fdopen(fd, "wb", buffering=0)

    def write(self, data: bytes) -> int:
        view = memoryview(data)
        while view:
            written = self._handle.write(view)
            view = view[written or 0 :]
        return len(data)

    def flush(self) -> None:
        pass

    def close(self) -> None:
        self._handle.close()


@contextlib.contextmanager
def open_sealed_payload(path: Path, password: str) -> Iterator[IO[bytes]]:
    """Yield a readable stream of the plain ``tar.gz`` inside the encrypted
    archive at ``path``.

    The password is checked first, against ``key.age``: a wrong one raises
    :class:`WrongBackupPasswordError` before a single byte of the payload is
    decrypted. A payload that turns out damaged or changed fails the stream
    with an ``OSError`` (age authenticates every chunk).
    """
    with zipfile.ZipFile(path) as archive:
        try:
            key_file = archive.read(KEY_MEMBER)
        except KeyError as exc:
            raise BackupPasswordError(f"{path.name} is not an encrypted palaia backup.") from exc
        identity = unlock_identity(key_file, password)
        read_fd, write_fd = os.pipe()
        writer = _PipeWriter(write_fd)
        failure: list[BaseException] = []

        def _decrypt() -> None:
            try:
                with archive.open(PAYLOAD_MEMBER) as payload:
                    pyrage.decrypt_io(payload, writer, [identity])
            except BaseException as exc:  # noqa: BLE001 - reported to the reader below
                failure.append(exc)
            finally:
                with contextlib.suppress(OSError):
                    writer.close()

        worker = threading.Thread(target=_decrypt, daemon=True, name="palaia-restore-decrypt")
        worker.start()
        reader = io.BufferedReader(_FailingReader(os.fdopen(read_fd, "rb"), failure, worker))
        try:
            yield reader
        finally:
            reader.close()
            worker.join(timeout=10.0)


class _FailingReader(io.RawIOBase):
    """The pipe's reading end, which turns a decryption failure in the
    worker into an error at the end of the stream instead of a quiet EOF."""

    def __init__(
        self, handle: IO[bytes], failure: list[BaseException], worker: threading.Thread
    ) -> None:
        super().__init__()
        self._handle = handle
        self._failure = failure
        self._worker = worker

    def readable(self) -> bool:
        return True

    def readinto(self, target: Any) -> int:
        data = self._handle.read(len(target))
        if not data:
            self._worker.join(timeout=10.0)
            if self._failure:
                raise OSError(
                    "the backup could not be decrypted to the end; it is damaged or was changed"
                ) from self._failure[0]
            return 0
        target[: len(data)] = data
        return len(data)

    def close(self) -> None:
        with contextlib.suppress(OSError):
            self._handle.close()
        super().close()


__all__ = [
    "FIRST_PASSWORD_WAIT_SECONDS",
    "KEY_FILE_NAME",
    "KEY_MEMBER",
    "LOCK_FILE_NAME",
    "MIN_PASSWORD_LENGTH",
    "PASSWORD_SET_EVENT",
    "PAYLOAD_MEMBER",
    "README_MEMBER",
    "BackupKeyFileError",
    "BackupPasswordAlreadySetError",
    "BackupPasswordError",
    "BackupPasswordNotSetError",
    "PlainArchiveRefusedError",
    "Sealing",
    "WrongBackupPasswordError",
    "change_password",
    "credentials_stored",
    "is_sealed_archive",
    "load_sealing",
    "open_sealed_payload",
    "password_is_set",
    "plain_archive_lease",
    "plain_archive_refusal",
    "replace_password",
    "set_password",
    "status",
    "unlock_identity",
    "write_sealed_archive",
]
