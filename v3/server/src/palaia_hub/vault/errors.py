"""Exception hierarchy for the vault engine.

Every error carries a message a human can act on: what was attempted, on
which vault-relative path, and what to do instead.
"""

from __future__ import annotations

from collections.abc import Sequence

from ..i18n import define_messages

#: The texts of the errors a person can meet in the dashboard (issue 718).
#: Raised inside a request they follow its language; from an MCP tool (no
#: ``Accept-Language``) they stay English.
_T = define_messages(
    "vault.errors",
    {
        "en": {
            "being_created": "the memory {name!r} or its folder {path} is being created "
            "right now by another request. Fix: wait a moment, then reload the list of "
            "memories; try again only if it is not there.",
            "invalid_name": "vault name {name!r} is invalid. Fix: use 1-32 characters of "
            "[a-z0-9-], starting with a letter or digit (it becomes the "
            "vault's MCP tool-family name).",
            "shared_directory": "vault {name!r} would share its directory with {other!r} "
            "({path}). Fix: give each vault its own directory — isolation "
            "is physical, not conventional.",
            "nested_directory": "vault {name!r} at {path} is nested with {other!r} at "
            "{other_path}. Fix: use sibling directories so notes, git history and "
            "index storage can never overlap.",
            "already_registered": "vault {name!r} is already registered at {path}. "
            "Fix: pick another name, or unregister the existing entry first.",
            "unknown_vault_known": "no vault named {name!r} is registered (known vaults: {known}). "
            "Fix: use one of the known names, or create the vault first.",
            "unknown_vault": "no vault named {name!r} is registered. Fix: check the name.",
            "expire_needs_ephemeral": "only an ephemeral vault can expire. "
            "Fix: pass ephemeral=True, or drop expires.",
            "empty_path": "empty path. Fix: pass a vault-relative path like 'projects/api.md'.",
            "path_escapes": "path {raw!r} escapes the vault root. "
            "Fix: use a path inside the vault.",
            "path_private": "path {raw!r} points at engine-private or VCS storage ({private}). "
            "Fix: write vault content outside {private}.",
            "path_symlink": "path {relative!r} goes through the symbolic link {linked!r}, "
            "which can lead outside the vault. Fix: use a real folder inside the vault.",
            "no_access": "palaia has no access to {path!r} in vault {name!r}. Fix: give palaia "
            "read and write access to it, or use another title or folder.",
            "empty_reference": "empty reference. Fix: pass a permalink, title or path.",
            "no_note_matches": "no note in vault {name!r} matches {reference!r}. "
            "Fix: check the permalink, title or path (resolution order: permalink, "
            "alias, title, path suffix).",
            "ambiguous_title": "title {candidate!r} matches {count} notes "
            "({matches}). Fix: reference the permalink instead.",
            "ambiguous_path": "path suffix {candidate!r} matches {count} notes "
            "({matches}). Fix: use the full path or the permalink.",
            "directory_private": "directory {relative!r} is engine-private or VCS storage, "
            "not vault content.",
            "directory_missing": "directory {relative!r} does not exist in vault {name!r}. "
            "Fix: check the path, or create a note in it (parents are created).",
            "edit_missing": "note {relative!r} does not exist, so it cannot be edited. "
            "Fix: write it as a new note.",
            "delete_missing": "note {relative!r} does not exist in vault {name!r}. "
            "Fix: there is nothing to delete.",
        },
        "de": {
            "being_created": "Das Gedächtnis {name!r} oder sein Ordner {path} wird gerade "
            "von einer anderen Anfrage angelegt. Lösung: warte einen Moment und lade dann "
            "die Liste der Gedächtnisse neu; versuch es nur erneut, wenn es dort fehlt.",
            "invalid_name": "Der Gedächtnis-Name {name!r} ist ungültig. Lösung: nimm 1 bis 32 "
            "Zeichen aus [a-z0-9-], beginnend mit einem Buchstaben oder einer Ziffer "
            "(er wird zum Namen der MCP-Tool-Familie des Gedächtnisses).",
            "shared_directory": "Das Gedächtnis {name!r} würde sein Verzeichnis mit {other!r} "
            "teilen ({path}). Lösung: gib jedem Gedächtnis ein eigenes Verzeichnis — "
            "die Trennung ist physisch, nicht nur Konvention.",
            "nested_directory": "Das Gedächtnis {name!r} in {path} liegt verschachtelt mit "
            "{other!r} in {other_path}. Lösung: nimm nebeneinanderliegende Verzeichnisse, "
            "damit sich Notizen, Git-Verlauf und Index nie überschneiden.",
            "already_registered": "Das Gedächtnis {name!r} ist schon unter {path} registriert. "
            "Lösung: wähle einen anderen Namen oder hebe zuerst die bestehende "
            "Registrierung auf.",
            "unknown_vault_known": "Es ist kein Gedächtnis namens {name!r} registriert "
            "(bekannte Gedächtnisse: {known}). Lösung: nimm einen der bekannten Namen "
            "oder lege das Gedächtnis zuerst an.",
            "unknown_vault": "Es ist kein Gedächtnis namens {name!r} registriert. "
            "Lösung: prüfe den Namen.",
            "expire_needs_ephemeral": "Nur ein flüchtiges Gedächtnis kann ablaufen. "
            "Lösung: übergib ephemeral=True oder lass expires weg.",
            "empty_path": "Der Pfad ist leer. Lösung: gib einen Pfad relativ zum Gedächtnis "
            "an, etwa 'projects/api.md'.",
            "path_escapes": "Der Pfad {raw!r} verlässt das Gedächtnis. "
            "Lösung: nimm einen Pfad innerhalb des Gedächtnisses.",
            "path_private": "Der Pfad {raw!r} zeigt auf internen Speicher oder Git-Daten "
            "({private}). Lösung: schreib Inhalte außerhalb von {private}.",
            "path_symlink": "Der Pfad {relative!r} führt über den symbolischen Link {linked!r}, "
            "der aus dem Gedächtnis hinausführen kann. Lösung: nimm einen echten Ordner "
            "im Gedächtnis.",
            "no_access": "palaia hat keinen Zugriff auf {path!r} im Gedächtnis {name!r}. "
            "Lösung: gib palaia dort Lese- und Schreibrechte oder nimm einen anderen Titel "
            "oder Ordner.",
            "empty_reference": "Die Angabe ist leer. Lösung: gib einen Permalink, Titel "
            "oder Pfad an.",
            "no_note_matches": "Im Gedächtnis {name!r} passt keine Notiz zu {reference!r}. "
            "Lösung: prüfe Permalink, Titel oder Pfad (Reihenfolge der Suche: Permalink, "
            "Alias, Titel, Pfadende).",
            "ambiguous_title": "Der Titel {candidate!r} passt zu {count} Notizen "
            "({matches}). Lösung: nimm stattdessen den Permalink.",
            "ambiguous_path": "Das Pfadende {candidate!r} passt zu {count} Notizen "
            "({matches}). Lösung: nimm den vollständigen Pfad oder den Permalink.",
            "directory_private": "Das Verzeichnis {relative!r} ist interner Speicher oder "
            "Git-Daten, kein Inhalt des Gedächtnisses.",
            "directory_missing": "Das Verzeichnis {relative!r} gibt es im Gedächtnis {name!r} "
            "nicht. Lösung: prüfe den Pfad oder lege darin eine Notiz an (übergeordnete "
            "Ordner entstehen mit).",
            "edit_missing": "Die Notiz {relative!r} gibt es nicht, deshalb lässt sie sich nicht "
            "bearbeiten. Lösung: leg sie als neue Notiz an.",
            "delete_missing": "Die Notiz {relative!r} gibt es im Gedächtnis {name!r} nicht. "
            "Lösung: es gibt nichts zu löschen.",
        },
        "es": {
            "being_created": "Otra solicitud está creando ahora mismo la memoria {name!r} o "
            "su carpeta {path}. Solución: espera un momento y vuelve a cargar la lista de "
            "memorias; inténtalo de nuevo solo si no aparece.",
            "invalid_name": "El nombre de memoria {name!r} no es válido. Solución: usa de 1 a "
            "32 caracteres de [a-z0-9-], empezando por una letra o un dígito (pasa a ser "
            "el nombre de la familia de herramientas MCP de la memoria).",
            "shared_directory": "La memoria {name!r} compartiría su directorio con {other!r} "
            "({path}). Solución: dale a cada memoria su propio directorio — el "
            "aislamiento es físico, no una convención.",
            "nested_directory": "La memoria {name!r} en {path} está anidada con {other!r} en "
            "{other_path}. Solución: usa directorios hermanos para que las notas, el "
            "historial de git y el índice nunca se solapen.",
            "already_registered": "La memoria {name!r} ya está registrada en {path}. "
            "Solución: elige otro nombre o quita antes el registro existente.",
            "unknown_vault_known": "No hay ninguna memoria llamada {name!r} registrada "
            "(memorias conocidas: {known}). Solución: usa uno de los nombres "
            "conocidos o crea antes la memoria.",
            "unknown_vault": "No hay ninguna memoria llamada {name!r} registrada. "
            "Solución: comprueba el nombre.",
            "expire_needs_ephemeral": "Solo una memoria efímera puede caducar. "
            "Solución: pasa ephemeral=True o quita expires.",
            "empty_path": "La ruta está vacía. Solución: indica una ruta relativa a la memoria, "
            "como 'projects/api.md'.",
            "path_escapes": "La ruta {raw!r} sale de la memoria. "
            "Solución: usa una ruta dentro de la memoria.",
            "path_private": "La ruta {raw!r} apunta al almacenamiento interno o a datos de git "
            "({private}). Solución: escribe el contenido fuera de {private}.",
            "path_symlink": "La ruta {relative!r} pasa por el enlace simbólico {linked!r}, que "
            "puede llevar fuera de la memoria. Solución: usa una carpeta real dentro de la "
            "memoria.",
            "no_access": "palaia no tiene acceso a {path!r} en la memoria {name!r}. Solución: "
            "da a palaia permiso de lectura y escritura o usa otro título u otra carpeta.",
            "empty_reference": "La referencia está vacía. Solución: indica un permalink, un "
            "título o una ruta.",
            "no_note_matches": "En la memoria {name!r} ninguna nota coincide con {reference!r}. "
            "Solución: comprueba el permalink, el título o la ruta (orden de búsqueda: "
            "permalink, alias, título, final de ruta).",
            "ambiguous_title": "El título {candidate!r} coincide con {count} notas "
            "({matches}). Solución: usa mejor el permalink.",
            "ambiguous_path": "El final de ruta {candidate!r} coincide con {count} notas "
            "({matches}). Solución: usa la ruta completa o el permalink.",
            "directory_private": "El directorio {relative!r} es almacenamiento interno o datos "
            "de git, no contenido de la memoria.",
            "directory_missing": "El directorio {relative!r} no existe en la memoria {name!r}. "
            "Solución: comprueba la ruta o crea una nota en él (las carpetas superiores se "
            "crean solas).",
            "edit_missing": "La nota {relative!r} no existe, así que no se puede editar. "
            "Solución: créala como nota nueva.",
            "delete_missing": "La nota {relative!r} no existe en la memoria {name!r}. "
            "Solución: no hay nada que borrar.",
        },
        "fr": {
            "being_created": "Une autre demande est en train de créer la mémoire {name!r} ou "
            "son dossier {path}. Solution : attends un instant, puis recharge la liste des "
            "mémoires ; réessaie seulement si elle n'y est pas.",
            "invalid_name": "Le nom de mémoire {name!r} n'est pas valide. Solution : utilise de "
            "1 à 32 caractères parmi [a-z0-9-], en commençant par une lettre ou un chiffre "
            "(il devient le nom de la famille d'outils MCP de la mémoire).",
            "shared_directory": "La mémoire {name!r} partagerait son dossier avec {other!r} "
            "({path}). Solution : donne à chaque mémoire son propre dossier — "
            "l'isolation est physique, pas une simple convention.",
            "nested_directory": "La mémoire {name!r} dans {path} est imbriquée avec {other!r} "
            "dans {other_path}. Solution : utilise des dossiers voisins pour que les notes, "
            "l'historique git et l'index ne se chevauchent jamais.",
            "already_registered": "La mémoire {name!r} est déjà enregistrée dans {path}. "
            "Solution : choisis un autre nom ou supprime d'abord l'enregistrement existant.",
            "unknown_vault_known": "Aucune mémoire nommée {name!r} n'est enregistrée "
            "(mémoires connues : {known}). Solution : utilise un des noms connus "
            "ou crée d'abord la mémoire.",
            "unknown_vault": "Aucune mémoire nommée {name!r} n'est enregistrée. "
            "Solution : vérifie le nom.",
            "expire_needs_ephemeral": "Seule une mémoire éphémère peut expirer. "
            "Solution : passe ephemeral=True ou retire expires.",
            "empty_path": "Le chemin est vide. Solution : indique un chemin relatif à la "
            "mémoire, comme 'projects/api.md'.",
            "path_escapes": "Le chemin {raw!r} sort de la mémoire. "
            "Solution : utilise un chemin à l'intérieur de la mémoire.",
            "path_private": "Le chemin {raw!r} pointe vers le stockage interne ou des données "
            "git ({private}). Solution : écris le contenu en dehors de {private}.",
            "path_symlink": "Le chemin {relative!r} passe par le lien symbolique {linked!r}, qui "
            "peut mener hors de la mémoire. Solution : utilise un vrai dossier dans la "
            "mémoire.",
            "no_access": "palaia n'a pas accès à {path!r} dans la mémoire {name!r}. Solution : "
            "donne à palaia les droits de lecture et d'écriture ou utilise un autre titre ou "
            "un autre dossier.",
            "empty_reference": "La référence est vide. Solution : indique un permalien, un "
            "titre ou un chemin.",
            "no_note_matches": "Dans la mémoire {name!r}, aucune note ne correspond à "
            "{reference!r}. Solution : vérifie le permalien, le titre ou le chemin (ordre de "
            "recherche : permalien, alias, titre, fin de chemin).",
            "ambiguous_title": "Le titre {candidate!r} correspond à {count} notes "
            "({matches}). Solution : utilise plutôt le permalien.",
            "ambiguous_path": "La fin de chemin {candidate!r} correspond à {count} notes "
            "({matches}). Solution : utilise le chemin complet ou le permalien.",
            "directory_private": "Le dossier {relative!r} est un stockage interne ou des "
            "données git, pas du contenu de la mémoire.",
            "directory_missing": "Le dossier {relative!r} n'existe pas dans la mémoire "
            "{name!r}. Solution : vérifie le chemin ou crée une note dedans (les dossiers "
            "parents sont créés).",
            "edit_missing": "La note {relative!r} n'existe pas, elle ne peut donc pas être "
            "modifiée. Solution : crée-la comme nouvelle note.",
            "delete_missing": "La note {relative!r} n'existe pas dans la mémoire {name!r}. "
            "Solution : il n'y a rien à supprimer.",
        },
        "it": {
            "being_created": "Un'altra richiesta sta creando proprio ora la memoria {name!r} "
            "o la sua cartella {path}. Soluzione: aspetta un momento, poi ricarica l'elenco "
            "delle memorie; riprova solo se non c'è.",
            "invalid_name": "Il nome di memoria {name!r} non è valido. Soluzione: usa da 1 a 32 "
            "caratteri tra [a-z0-9-], iniziando con una lettera o una cifra (diventa il nome "
            "della famiglia di strumenti MCP della memoria).",
            "shared_directory": "La memoria {name!r} condividerebbe la sua cartella con "
            "{other!r} ({path}). Soluzione: dai a ogni memoria una cartella propria — "
            "l'isolamento è fisico, non una convenzione.",
            "nested_directory": "La memoria {name!r} in {path} è annidata con {other!r} in "
            "{other_path}. Soluzione: usa cartelle affiancate, così note, cronologia git e "
            "indice non si sovrappongono mai.",
            "already_registered": "La memoria {name!r} è già registrata in {path}. "
            "Soluzione: scegli un altro nome o rimuovi prima la registrazione esistente.",
            "unknown_vault_known": "Nessuna memoria di nome {name!r} è registrata "
            "(memorie note: {known}). Soluzione: usa uno dei nomi noti "
            "o crea prima la memoria.",
            "unknown_vault": "Nessuna memoria di nome {name!r} è registrata. "
            "Soluzione: controlla il nome.",
            "expire_needs_ephemeral": "Solo una memoria effimera può scadere. "
            "Soluzione: passa ephemeral=True oppure togli expires.",
            "empty_path": "Il percorso è vuoto. Soluzione: indica un percorso relativo alla "
            "memoria, come 'projects/api.md'.",
            "path_escapes": "Il percorso {raw!r} esce dalla memoria. "
            "Soluzione: usa un percorso dentro la memoria.",
            "path_private": "Il percorso {raw!r} punta all'archivio interno o ai dati git "
            "({private}). Soluzione: scrivi il contenuto fuori da {private}.",
            "path_symlink": "Il percorso {relative!r} passa per il collegamento simbolico "
            "{linked!r}, che può portare fuori dalla memoria. Soluzione: usa una cartella "
            "reale dentro la memoria.",
            "no_access": "palaia non ha accesso a {path!r} nella memoria {name!r}. Soluzione: "
            "dai a palaia i permessi di lettura e scrittura o usa un altro titolo o "
            "un'altra cartella.",
            "empty_reference": "Il riferimento è vuoto. Soluzione: indica un permalink, un "
            "titolo o un percorso.",
            "no_note_matches": "Nella memoria {name!r} nessuna nota corrisponde a "
            "{reference!r}. Soluzione: controlla permalink, titolo o percorso (ordine di "
            "ricerca: permalink, alias, titolo, fine del percorso).",
            "ambiguous_title": "Il titolo {candidate!r} corrisponde a {count} note "
            "({matches}). Soluzione: usa invece il permalink.",
            "ambiguous_path": "La fine del percorso {candidate!r} corrisponde a {count} note "
            "({matches}). Soluzione: usa il percorso completo o il permalink.",
            "directory_private": "La cartella {relative!r} è archivio interno o dati git, non "
            "contenuto della memoria.",
            "directory_missing": "La cartella {relative!r} non esiste nella memoria {name!r}. "
            "Soluzione: controlla il percorso o crea una nota al suo interno (le cartelle "
            "superiori vengono create).",
            "edit_missing": "La nota {relative!r} non esiste, quindi non si può modificare. "
            "Soluzione: creala come nuova nota.",
            "delete_missing": "La nota {relative!r} non esiste nella memoria {name!r}. "
            "Soluzione: non c'è nulla da eliminare.",
        },
    },
)


class VaultError(RuntimeError):
    """Base class for every vault-engine failure."""


class VaultNotFoundError(VaultError):
    """The vault directory or registry entry does not exist."""


class VaultConfigError(VaultError):
    """A vault registry entry is invalid (bad name, duplicate, nested path)."""


class VaultFormatVersionError(VaultError):
    """The vault manifest declares a ``vault_format`` this engine cannot write.

    Reads degrade to best-effort (format spec §1.1); writes are refused.
    """


class NoteNotFoundError(VaultError):
    """No note matched the given reference."""


class NoteExistsError(VaultError):
    """A note already exists at the target path and creation was requested."""


class InvalidPathError(VaultError):
    """A path escapes the vault root or names engine-private storage."""


class NoteAccessError(VaultError, PermissionError):
    """The file system refuses palaia access to a file or folder of the vault
    (issue #1426). Says which one by its path in the vault, never by the
    server's path, which the system's own message names."""


class ChecksumConflictError(VaultError):
    """The note changed on disk since the caller last read it.

    Optimistic concurrency: the caller passed ``expected_checksum`` and the
    file's current checksum differs, so the write was refused rather than
    silently clobbering the other writer's content.
    """


class AmbiguousReferenceError(VaultError):
    """A reference matched more than one note; the candidates are listed."""


class PermalinkConflictError(VaultError):
    """The requested permalink is already taken by another note."""


class VolatileNameError(VaultError):
    """A title or permalink carries volatile data (version, date, vX.Y).

    Format spec §4.1: the *writer* rejects volatile names; the parser only
    warns, so existing user files are never rejected.
    """


class GitError(VaultError):
    """A git operation on the vault repository failed."""


class UncommittedWriteError(GitError):
    """The change reached disk, but its git commit failed (issue #333).

    The files are exactly what the caller asked for and the engine's catalog
    already reflects them; only the commit is missing. The engine remembers
    the paths and commits them — with the original message and attribution —
    at the start of its next successful operation, or when the same write is
    retried. :attr:`events` are the change events the operation would have
    published; the engine publishes them anyway, so the index reflects disk.
    """

    def __init__(self, message: str, *, events: Sequence[object] = ()) -> None:
        super().__init__(message)
        self.events = tuple(events)


class MalformedFrontmatterError(VaultError):
    """The note's frontmatter fence is present but unparseable (issue #335).

    Re-rendering such a note from the empty parse would silently discard the
    user's original YAML block, so every write that rebuilds frontmatter is
    refused until the file is repaired outside the engine.
    """


class NoteEncodingError(VaultError):
    """The note's bytes are not valid UTF-8 (issue #355).

    The engine reads such a note with replacement characters so it can still
    be listed and searched, but refuses to *rewrite* it: writing the decoded
    text back would replace every undecodable byte with U+FFFD for good —
    a Latin-1 note would lose its umlauts on its first edit.
    """
