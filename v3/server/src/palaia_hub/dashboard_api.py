"""Dashboard REST surface for the wizard and the memory explorer (SPEC-110).

SPEC-109 built the shell and the always-on ``/api/health``/``/api/info``/
``/api/events`` routes; SPEC-107/108 added the opt-in inbox-status and
token-management surfaces. This module is the last opt-in piece: the two
screens that need an API SPEC-109 never built — the onboarding wizard's
"first vault" step, and the memory explorer's folder tree / note view /
local graph. Mounted by :func:`palaia_hub.app.create_app` only when it is
given a ``vault_registry`` (a :class:`~palaia_hub.vault.VaultRegistry`),
same opt-in pattern as ``gateway``/``token_store`` — a caller that only
needs the MCP surface, or only the inbox-status endpoint, does not gain an
unused router.

SPEC-208 adds the review queue's REST mirror here too (``GET .../review``,
``POST .../review/{permalink}/decision``): the future dashboard
review-queue screen and the review-queue MCP App both end up calling the
same :meth:`~palaia_hub.gateway.vault_protocol.VaultService.review_decide`
underneath, so "approve from the app" and "approve from the dashboard" are
one code path, not two that could drift.

Every route talks to the real vault engine through
:class:`~palaia_hub.gateway.wiring.EngineVaultService` (SPEC-113's
adapter) for the actions that protocol already covers (list/read/search);
history and the local link graph reach past that protocol into the engine
directly, because :class:`~palaia_hub.gateway.vault_protocol.VaultService`
has no method for either (by design — see that module's docstring: it is
the narrow surface the *memory tools* need, not the dashboard's).

**Local graph, not a global hairball** (SPEC-110's deliverable #2): outbound
links come from scanning the note's own body with
:func:`palaia_hub.vault.links.iter_links`; inbound links come from a linear
scan of every other note's body for a link that resolves back to this note
— the same trade-off :class:`EngineVaultService.search` already makes (no
SPEC-104 index exists yet). A link that resolves to nothing yet (format
spec: "linked before it exists") is silently skipped rather than treated as
an error — it is not a graph edge until the target note exists.
"""

from __future__ import annotations

import asyncio
import dataclasses
import errno
import logging
from collections.abc import Awaitable, Callable
from datetime import UTC, datetime, timedelta
from pathlib import Path
from typing import Literal

from fastapi import APIRouter, HTTPException, Query
from pydantic import BaseModel, ConfigDict, Field

from .backup import archive_holds
from .consolidation.service import ConsolidationService
from .curator.profile import CURATOR_PROFILE_PATH
from .curator.wiring import CuratorWiring
from .events.bus import EventBus, publish_event
from .gateway.config import CONSOLIDATION_PROFILE_PATH, DEFAULT_GATEWAY_PROFILE, VaultMountConfig
from .gateway.dynamic import DynamicGateway
from .gateway.vault_protocol import (
    NoteRecord,
    NoteSummary,
    ReviewDecideResult,
    ReviewQueueResult,
    SearchHit,
    VaultServiceError,
)
from .gateway.wiring import EngineVaultService
from .i18n import define_messages
from .importers.jobs import ImportJobError
from .index import IndexStatus, VaultIndex, embed_progress
from .memory_services import MemoryServices
from .state import Transaction
from .vault import (
    HUMAN,
    AmbiguousReferenceError,
    CatalogEntry,
    CommitInfo,
    InvalidPathError,
    Note,
    NoteNotFoundError,
    VaultConfigError,
    VaultEngine,
    VaultError,
    VaultInfo,
    VaultNotFoundError,
    VaultRegistry,
)
from .vault import permalink as pl
from .vault.links import iter_links
from .vault.registry import UNDO_CREATE, creation_intent, mark_creation
from .vault.watcher import VaultWatcher
from .vault_remote import VaultRemotes

# Two starter notes offered by the wizard's "start from a template" switch
# (deliverable #1). Deliberately small and deletable — a template is a
# learning aid, never a dependency (onboarding.html: "Deletable, no
# lock-in."). The welcome note's wikilink to itself would be silly, so the
# example note links to it instead, demonstrating that a link works before
# its target note is read again.
logger = logging.getLogger("palaia_hub.dashboard_api")


async def _async(action: Callable[..., object], *args: object) -> None:
    action(*args)


async def _drop_index(indexes: dict[str, VaultIndex], key: str, index: VaultIndex) -> None:
    if indexes.get(key) is index:
        del indexes[key]
    await index.close()


async def _drop_watcher(watchers: dict[str, VaultWatcher], key: str, watcher: VaultWatcher) -> None:
    if watchers.get(key) is watcher:
        del watchers[key]
    await watcher.stop()


_T = define_messages(
    "dashboard_api",
    {
        "en": {
            "not_undone": "palaia could not create the memory {name!r}, and could not take "
            "all of it back yet. Nothing is lost. Fix: free disk space or make palaia's data "
            "folder writable, then restart palaia: the start takes back the rest, and you can "
            "create the memory again.",
            "path_not_absolute": "the folder {path!r} is not a full path, so palaia cannot "
            "tell where it would be. Fix: give the whole path (for example /srv/notes/work), "
            "or leave the folder out to keep the memory in palaia's data folder.",
            "disk_full": "palaia could not save the change: the disk is full. Nothing was "
            "changed. Fix: free disk space, then try again.",
            "not_saved": "palaia could not save the change ({reason}). Nothing was "
            "changed. Fix: check that palaia's data folder is writable, then try again.",
            "ttl_needs_ephemeral": "only an ephemeral vault has a time limit. Fix: set "
            "ephemeral to true, or leave ttl_days out.",
            "promote_into_itself": "a vault cannot promote notes into itself. "
            "Fix: name another target.",
            "target_read_only": "vault {target!r} is read-only (unknown vault format version).",
            "note_listed_twice": "note {reference!r} is listed more than once.",
            "housekeeping": "{path!r} is vault housekeeping (the manifest or a curator "
            "proposal), not knowledge to keep. Fix: leave it out.",
            "cannot_copy": "{path!r} cannot be copied safely (broken frontmatter or "
            "not UTF-8). Fix: repair it in the source vault first.",
            "path_taken": "vault {target!r} already has a note at {path!r}. "
            "Nothing was copied. Fix: move or rename one of the two first.",
            "permalink_taken": "vault {target!r} already has a note with the permalink "
            "{permalink!r}. Nothing was copied. Fix: rename one of the two first.",
            "promote_stopped": "stopped at {path!r}: {reason} — {done} note(s) before "
            "it were already copied into {target!r}.",
            "confirm_mismatch": "confirmation does not match. Fix: send confirm={vault_key!r} "
            "to close this vault.",
            "not_ephemeral": "vault {vault_key!r} is not ephemeral, and only an ephemeral "
            "vault can be closed here. A long-lived vault stays until you remove it by hand.",
            "archive_failed": "could not move vault {vault_key!r} into the archive: {reason}. "
            "Nothing was lost: the vault is still open and reachable, as before. Fix: "
            "check the free space and permissions of {archive_dir}, then close it again.",
            "reset_confirm_mismatch": "the confirmation does not match. Fix: send "
            "confirm={vault_key!r} to "
            "delete everything in this memory.",
            "reset_own_folder": "this memory is in a folder you chose yourself ({path}), and other "
            "files may be there too, so palaia does not empty it. Fix: delete the "
            "files there yourself.",
            "reset_pushed": "the memory {vault_key!r} is pushed to a Git repository, and an "
            "emptied "
            "memory no longer fits what is there. Fix: remove the repository under "
            "Backups, then try again.",
            "reset_consolidating": "palaia is tidying up the memory {vault_key!r} right now. Fix: "
            "wait "
            "until it is done, then try again.",
            "reset_failed": "palaia could not empty the memory {vault_key!r} completely: {reason}. "
            "Some notes may already be gone. Fix: check that palaia's data folder "
            "is writable, then try again.",
            "no_index": "no index open for vault {vault_key!r}",
            "no_note": "no note matching {permalink!r}",
        },
        "de": {
            "not_undone": "palaia konnte das Gedächtnis {name!r} nicht anlegen und noch nicht "
            "alles davon zurücknehmen. Es ist nichts verloren. Lösung: schaff Platz auf der "
            "Festplatte oder mach den Datenordner von palaia beschreibbar und starte palaia "
            "dann neu: der Start nimmt den Rest zurück, und du kannst das Gedächtnis erneut "
            "anlegen.",
            "path_not_absolute": "Der Ordner {path!r} ist kein vollständiger Pfad, deshalb "
            "weiß palaia nicht, wo er liegen soll. Lösung: gib den ganzen Pfad an (zum "
            "Beispiel /srv/notes/work) oder lass den Ordner weg, dann liegt das Gedächtnis "
            "im Datenordner von palaia.",
            "disk_full": "palaia konnte die Änderung nicht speichern: Der Speicherplatz ist "
            "voll. Es wurde nichts geändert. Lösung: gib Speicherplatz frei und versuch es "
            "noch einmal.",
            "not_saved": "palaia konnte die Änderung nicht speichern ({reason}). Es wurde "
            "nichts geändert. Lösung: prüf, ob der Datenordner von palaia beschreibbar ist, "
            "und versuch es noch einmal.",
            "ttl_needs_ephemeral": "Nur ein flüchtiges Gedächtnis hat ein Zeitlimit. Lösung: "
            "setz ephemeral auf true oder lass ttl_days weg.",
            "promote_into_itself": "Ein Gedächtnis kann keine Notizen in sich selbst "
            "übernehmen. Lösung: nenn ein anderes Ziel.",
            "target_read_only": "Das Gedächtnis {target!r} ist schreibgeschützt (unbekannte "
            "Format-Version).",
            "note_listed_twice": "Die Notiz {reference!r} ist mehrfach aufgeführt.",
            "housekeeping": "{path!r} gehört zur Verwaltung des Gedächtnisses (Manifest oder "
            "Kurator-Vorschlag) und ist kein Wissen zum Behalten. Lösung: lass es weg.",
            "cannot_copy": "{path!r} lässt sich nicht sicher kopieren (defekter Frontmatter "
            "oder kein UTF-8). Lösung: repariere sie zuerst im Quell-Gedächtnis.",
            "path_taken": "Im Gedächtnis {target!r} gibt es unter {path!r} schon eine Notiz. "
            "Es wurde nichts kopiert. Lösung: verschieb oder benenne eine der beiden zuerst "
            "um.",
            "permalink_taken": "Im Gedächtnis {target!r} gibt es schon eine Notiz mit dem "
            "Permalink {permalink!r}. Es wurde nichts kopiert. Lösung: benenne eine der "
            "beiden zuerst um.",
            "promote_stopped": "Bei {path!r} abgebrochen: {reason} — {done} Notiz(en) davor "
            "wurden schon nach {target!r} kopiert.",
            "confirm_mismatch": "Die Bestätigung passt nicht. Lösung: sende "
            "confirm={vault_key!r}, um dieses Gedächtnis zu schließen.",
            "not_ephemeral": "Das Gedächtnis {vault_key!r} ist nicht flüchtig, und nur ein "
            "flüchtiges Gedächtnis lässt sich hier schließen. Ein dauerhaftes Gedächtnis "
            "bleibt, bis du es von Hand entfernst.",
            "archive_failed": "Das Gedächtnis {vault_key!r} ließ sich nicht ins Archiv "
            "verschieben: {reason}. Nichts ging verloren: Das Gedächtnis ist weiter offen "
            "und erreichbar wie zuvor. Lösung: prüf freien Platz und Rechte von "
            "{archive_dir} und schließ es dann noch einmal.",
            "reset_confirm_mismatch": "Die Bestätigung passt nicht. Lösung: sende "
            "confirm={vault_key!r}, um "
            "alles in diesem Gedächtnis zu löschen.",
            "reset_own_folder": "Dieses Gedächtnis liegt in einem Ordner, den du selbst gewählt "
            "hast "
            "({path}). Dort können auch andere Dateien liegen, deshalb leert palaia "
            "ihn nicht. Lösung: lösch die Dateien dort selbst.",
            "reset_pushed": "Das Gedächtnis {vault_key!r} wird in ein Git-Repository übertragen, "
            "und ein geleertes Gedächtnis passt nicht mehr zum Stand dort. Lösung: "
            "entferne das Repository unter Backups und versuch es dann noch einmal.",
            "reset_consolidating": "palaia räumt das Gedächtnis {vault_key!r} gerade auf. Lösung: "
            "warte, "
            "bis das fertig ist, und versuch es dann noch einmal.",
            "reset_failed": "palaia konnte das Gedächtnis {vault_key!r} nicht vollständig leeren: "
            "{reason}. Einige Notizen können schon gelöscht sein. Lösung: prüf, ob "
            "der Datenordner von palaia beschreibbar ist, und versuch es noch "
            "einmal.",
            "no_index": "Für das Gedächtnis {vault_key!r} ist kein Index geöffnet.",
            "no_note": "Keine Notiz passt zu {permalink!r}.",
        },
        "es": {
            "not_undone": "palaia no pudo crear la memoria {name!r} y todavía no pudo "
            "deshacerla del todo. No se ha perdido nada. Solución: libera espacio en el disco "
            "o haz que la carpeta de datos de palaia se pueda escribir y reinicia palaia: el "
            "inicio deshace el resto y podrás crear la memoria de nuevo.",
            "path_not_absolute": "La carpeta {path!r} no es una ruta completa, así que palaia "
            "no sabe dónde estaría. Solución: indica la ruta entera (por ejemplo "
            "/srv/notes/work) o deja la carpeta en blanco para guardar la memoria en la "
            "carpeta de datos de palaia.",
            "disk_full": "palaia no pudo guardar el cambio: el disco está lleno. No se "
            "cambió nada. Solución: libera espacio en disco y vuelve a intentarlo.",
            "not_saved": "palaia no pudo guardar el cambio ({reason}). No se cambió nada. "
            "Solución: comprueba que la carpeta de datos de palaia tenga permiso de "
            "escritura y vuelve a intentarlo.",
            "ttl_needs_ephemeral": "Solo una memoria efímera tiene límite de tiempo. "
            "Solución: pon ephemeral en true o quita ttl_days.",
            "promote_into_itself": "Una memoria no puede promover notas a sí misma. "
            "Solución: indica otro destino.",
            "target_read_only": "La memoria {target!r} es de solo lectura (versión de formato "
            "desconocida).",
            "note_listed_twice": "La nota {reference!r} aparece más de una vez.",
            "housekeeping": "{path!r} es administración de la memoria (el manifiesto o una "
            "propuesta del curador), no conocimiento que conservar. Solución: déjalo fuera.",
            "cannot_copy": "{path!r} no se puede copiar con seguridad (frontmatter dañado o "
            "no es UTF-8). Solución: repárala primero en la memoria de origen.",
            "path_taken": "La memoria {target!r} ya tiene una nota en {path!r}. No se copió "
            "nada. Solución: mueve o renombra antes una de las dos.",
            "permalink_taken": "La memoria {target!r} ya tiene una nota con el permalink "
            "{permalink!r}. No se copió nada. Solución: renombra antes una de las dos.",
            "promote_stopped": "Se detuvo en {path!r}: {reason} — {done} nota(s) anteriores "
            "ya se copiaron a {target!r}.",
            "confirm_mismatch": "La confirmación no coincide. Solución: envía "
            "confirm={vault_key!r} para cerrar esta memoria.",
            "not_ephemeral": "La memoria {vault_key!r} no es efímera, y aquí solo se puede "
            "cerrar una memoria efímera. Una memoria duradera se queda hasta que la quites "
            "a mano.",
            "archive_failed": "No se pudo mover la memoria {vault_key!r} al archivo: "
            "{reason}. No se perdió nada: la memoria sigue abierta y accesible, como antes. "
            "Solución: comprueba el espacio libre y los permisos de {archive_dir} y ciérrala "
            "de nuevo.",
            "reset_confirm_mismatch": "La confirmación no coincide. Solución: envía "
            "confirm={vault_key!r} "
            "para eliminar todo lo que hay en esta memoria.",
            "reset_own_folder": "Esta memoria está en una carpeta que elegiste tú ({path}). Puede "
            "haber "
            "otros archivos, por eso palaia no la vacía. Solución: elimina tú los "
            "archivos.",
            "reset_pushed": "La memoria {vault_key!r} se envía a un repositorio Git, y una memoria "
            "vaciada ya no encaja con lo que hay allí. Solución: quita el "
            "repositorio en Copias de seguridad y vuelve a intentarlo.",
            "reset_consolidating": "palaia está ordenando ahora la memoria {vault_key!r}. "
            "Solución: espera "
            "a que termine y vuelve a intentarlo.",
            "reset_failed": "palaia no pudo vaciar del todo la memoria {vault_key!r}: {reason}. "
            "Puede que algunas notas ya estén eliminadas. Solución: comprueba que "
            "la carpeta de datos de palaia tenga permiso de escritura y vuelve a "
            "intentarlo.",
            "no_index": "No hay ningún índice abierto para la memoria {vault_key!r}.",
            "no_note": "Ninguna nota coincide con {permalink!r}.",
        },
        "fr": {
            "not_undone": "palaia n'a pas pu créer la mémoire {name!r} et n'a pas encore pu "
            "tout annuler. Rien n'est perdu. Solution : libère de l'espace disque ou rends le "
            "dossier de données de palaia accessible en écriture, puis redémarre palaia : le "
            "démarrage annule le reste, et tu pourras créer la mémoire à nouveau.",
            "path_not_absolute": "Le dossier {path!r} n'est pas un chemin complet, palaia ne "
            "sait donc pas où il se trouverait. Solution : indique le chemin entier (par "
            "exemple /srv/notes/work) ou laisse le dossier vide pour garder la mémoire dans "
            "le dossier de données de palaia.",
            "disk_full": "palaia n'a pas pu enregistrer la modification : le disque est "
            "plein. Rien n'a été modifié. Solution : libère de l'espace disque, puis "
            "réessaie.",
            "not_saved": "palaia n'a pas pu enregistrer la modification ({reason}). Rien n'a "
            "été modifié. Solution : vérifie que le dossier de données de palaia est "
            "accessible en écriture, puis réessaie.",
            "ttl_needs_ephemeral": "Seule une mémoire éphémère a une limite de durée. "
            "Solution : mets ephemeral à true ou retire ttl_days.",
            "promote_into_itself": "Une mémoire ne peut pas promouvoir des notes vers "
            "elle-même. Solution : indique une autre cible.",
            "target_read_only": "La mémoire {target!r} est en lecture seule (version de "
            "format inconnue).",
            "note_listed_twice": "La note {reference!r} apparaît plusieurs fois.",
            "housekeeping": "{path!r} relève de la gestion de la mémoire (le manifeste ou une "
            "proposition du curateur), pas d'un savoir à conserver. Solution : laisse-le de "
            "côté.",
            "cannot_copy": "{path!r} ne peut pas être copiée sans risque (frontmatter "
            "cassé ou pas en UTF-8). Solution : répare-la d'abord dans la mémoire source.",
            "path_taken": "La mémoire {target!r} a déjà une note à {path!r}. Rien n'a été "
            "copié. Solution : déplace ou renomme d'abord l'une des deux.",
            "permalink_taken": "La mémoire {target!r} a déjà une note avec le permalien "
            "{permalink!r}. Rien n'a été copié. Solution : renomme d'abord l'une des deux.",
            "promote_stopped": "Arrêt à {path!r} : {reason} — {done} note(s) précédentes "
            "ont déjà été copiées dans {target!r}.",
            "confirm_mismatch": "La confirmation ne correspond pas. Solution : envoie "
            "confirm={vault_key!r} pour fermer cette mémoire.",
            "not_ephemeral": "La mémoire {vault_key!r} n'est pas éphémère, et seule une "
            "mémoire éphémère peut être fermée ici. Une mémoire durable reste jusqu'à ce que "
            "tu la retires à la main.",
            "archive_failed": "Impossible de déplacer la mémoire {vault_key!r} vers "
            "l'archive : {reason}. Rien n'est perdu : la mémoire reste ouverte et "
            "accessible, comme avant. Solution : vérifie l'espace libre et les droits de "
            "{archive_dir}, puis ferme-la à nouveau.",
            "reset_confirm_mismatch": "La confirmation ne correspond pas. Solution : envoie "
            "confirm={vault_key!r} pour supprimer tout le contenu de cette mémoire.",
            "reset_own_folder": "Cette mémoire se trouve dans un dossier que tu as choisi "
            "({path}). Il "
            "peut contenir d'autres fichiers, palaia ne le vide donc pas. Solution "
            ": supprime toi-même les fichiers.",
            "reset_pushed": "La mémoire {vault_key!r} est envoyée vers un dépôt Git, et une "
            "mémoire "
            "vidée ne correspond plus à ce qui s'y trouve. Solution : retire le "
            "dépôt dans Sauvegardes, puis réessaie.",
            "reset_consolidating": "palaia range la mémoire {vault_key!r} en ce moment. Solution "
            ": attends "
            "la fin, puis réessaie.",
            "reset_failed": "palaia n'a pas pu vider entièrement la mémoire {vault_key!r} : "
            "{reason}. Certaines notes sont peut-être déjà supprimées. Solution : "
            "vérifie que le dossier de données de palaia est accessible en "
            "écriture, puis réessaie.",
            "no_index": "Aucun index n'est ouvert pour la mémoire {vault_key!r}.",
            "no_note": "Aucune note ne correspond à {permalink!r}.",
        },
        "it": {
            "not_undone": "palaia non è riuscito a creare la memoria {name!r} e non è ancora "
            "riuscito ad annullarla del tutto. Non si è perso nulla. Soluzione: libera spazio "
            "sul disco o rendi scrivibile la cartella dei dati di palaia, poi riavvia palaia: "
            "l'avvio annulla il resto e potrai creare di nuovo la memoria.",
            "path_not_absolute": "La cartella {path!r} non è un percorso completo, quindi "
            "palaia non sa dove si troverebbe. Soluzione: indica il percorso intero (per "
            "esempio /srv/notes/work) oppure lascia vuota la cartella per tenere la memoria "
            "nella cartella dei dati di palaia.",
            "disk_full": "palaia non ha potuto salvare la modifica: il disco è pieno. Non è "
            "stato cambiato nulla. Soluzione: libera spazio su disco e riprova.",
            "not_saved": "palaia non ha potuto salvare la modifica ({reason}). Non è stato "
            "cambiato nulla. Soluzione: controlla che la cartella dati di palaia sia "
            "scrivibile e riprova.",
            "ttl_needs_ephemeral": "Solo una memoria effimera ha un limite di tempo. "
            "Soluzione: imposta ephemeral su true oppure togli ttl_days.",
            "promote_into_itself": "Una memoria non può promuovere note in se stessa. "
            "Soluzione: indica un'altra destinazione.",
            "target_read_only": "La memoria {target!r} è di sola lettura (versione del formato "
            "sconosciuta).",
            "note_listed_twice": "La nota {reference!r} compare più di una volta.",
            "housekeeping": "{path!r} è gestione interna della memoria (il manifesto o una "
            "proposta del curatore), non conoscenza da conservare. Soluzione: lascialo fuori.",
            "cannot_copy": "{path!r} non si può copiare in sicurezza (frontmatter rotto o non "
            "UTF-8). Soluzione: riparala prima nella memoria di origine.",
            "path_taken": "La memoria {target!r} ha già una nota in {path!r}. Non è stato "
            "copiato nulla. Soluzione: sposta o rinomina prima una delle due.",
            "permalink_taken": "La memoria {target!r} ha già una nota con il permalink "
            "{permalink!r}. Non è stato copiato nulla. Soluzione: rinomina prima una delle "
            "due.",
            "promote_stopped": "Interrotto a {path!r}: {reason} — {done} nota/e precedenti "
            "erano già state copiate in {target!r}.",
            "confirm_mismatch": "La conferma non corrisponde. Soluzione: invia "
            "confirm={vault_key!r} per chiudere questa memoria.",
            "not_ephemeral": "La memoria {vault_key!r} non è effimera, e qui si può chiudere "
            "solo una memoria effimera. Una memoria duratura resta finché non la rimuovi a "
            "mano.",
            "archive_failed": "Non è stato possibile spostare la memoria {vault_key!r} "
            "nell'archivio: {reason}. Non si è perso nulla: la memoria è ancora aperta e "
            "raggiungibile, come prima. Soluzione: controlla lo spazio libero e i permessi "
            "di {archive_dir}, poi chiudila di nuovo.",
            "reset_confirm_mismatch": "La conferma non corrisponde. Soluzione: invia "
            "confirm={vault_key!r} "
            "per eliminare tutto il contenuto di questa memoria.",
            "reset_own_folder": "Questa memoria si trova in una cartella scelta da te ({path}). "
            "Può "
            "contenere altri file, quindi palaia non la svuota. Soluzione: elimina "
            "tu i file.",
            "reset_pushed": "La memoria {vault_key!r} viene inviata a un repository Git, e una "
            "memoria svuotata non corrisponde più a ciò che si trova lì. Soluzione: "
            "rimuovi il repository in Backup e riprova.",
            "reset_consolidating": "palaia sta riordinando la memoria {vault_key!r}. Soluzione: "
            "aspetta "
            "che finisca e riprova.",
            "reset_failed": "palaia non è riuscito a svuotare del tutto la memoria {vault_key!r}: "
            "{reason}. Alcune note potrebbero essere già eliminate. Soluzione: "
            "controlla che la cartella dei dati di palaia sia scrivibile e riprova.",
            "no_index": "Nessun indice aperto per la memoria {vault_key!r}.",
            "no_note": "Nessuna nota corrisponde a {permalink!r}.",
        },
    },
)


def _not_saved(exc: OSError) -> HTTPException:
    """A change palaia could not write; every step taken was undone."""
    if exc.errno in (errno.ENOSPC, errno.EDQUOT):
        return HTTPException(
            status_code=507,
            detail=_T("disk_full"),
        )
    return HTTPException(
        status_code=500,
        detail=_T("not_saved", reason=exc.strerror or exc),
    )


_TEMPLATE_NOTES: tuple[tuple[str, str], ...] = (
    (
        "Welcome to this memory",
        "This is a starter note so the memory is not empty on day one.\n\n"
        "Delete it whenever you like; nothing depends on it. Connect an AI app "
        "and ask it to remember something, or write your first real note "
        "yourself under Memories.\n",
    ),
    (
        "Example project",
        "An example of what a note can look like: a title, a folder, and "
        "whatever you want to say. Link to another note with two square "
        "brackets around its title, like [[Welcome to this memory]] — the "
        "link resolves even if you write the target note later.\n",
    ),
)


class VaultOut(BaseModel):
    """One registered vault (registry name + manifest-declared identity)."""

    model_config = ConfigDict(extra="forbid")

    key: str
    purpose: str | None = None
    path: str
    writable: bool
    note_count: int
    #: A task-bound vault (issue #168): promote what is worth keeping, then
    #: close it (``POST .../promote``, ``POST .../close``).
    ephemeral: bool = False
    #: When an ephemeral vault is due to be closed (ISO 8601 UTC), if set.
    expires: str | None = None
    #: Whether a backup holds this vault: false for one kept in a folder
    #: outside the hub's data folder (:func:`palaia_hub.backup.archive_holds`).
    in_backup: bool = True


class RecentChangeOut(BaseModel):
    """One recently changed note, for Home's activity feed on first load."""

    vault: str
    permalink: str
    title: str
    #: The note's ``modified`` frontmatter (ISO 8601), or empty when the note
    #: carries none (a file written outside the engine).
    modified: str
    #: Who made the note's last change, as its last commit names them: an AI
    #: app ("Claude Code CLI"), ``"human"`` for an edit outside palaia, or
    #: empty for palaia's own writes and when the history cannot say.
    actor: str = ""


class CreateVaultRequest(BaseModel):
    """The wizard's "first vault" step, and any later "add a vault" call."""

    model_config = ConfigDict(extra="forbid")

    key: str
    purpose: str | None = None
    #: Absolute directory for the vault's files. Omitted (the common case,
    #: the wizard never asks for a path unless the owner clicks "Change…")
    #: defaults to ``<hub home>/vaults/<key>``.
    path: str | None = None
    #: Seed the two starter notes above (onboarding.html's "Start from a
    #: template" switch).
    template: bool = False
    #: Create a task-bound vault (issue #168): gather the sources for one
    #: task in it, promote what is worth keeping into a long-lived vault,
    #: then close it. Written to the manifest as ``lifecycle: ephemeral``.
    ephemeral: bool = False
    #: Days until the ephemeral vault is due to be closed; the doctor warns
    #: once it is overdue. Nothing is closed or deleted automatically.
    ttl_days: int | None = Field(default=None, ge=1, le=3650)


class PromoteRequest(BaseModel):
    """Copy chosen notes out of a vault into another one (issue #168)."""

    model_config = ConfigDict(extra="forbid")

    #: The vault the notes are copied into — usually a long-lived one.
    target: str
    #: The notes to copy, by permalink (or anything the vault resolves: a
    #: path or a title). Order is kept; duplicates are refused.
    notes: list[str] = Field(min_length=1, max_length=500)


class PromotedNoteOut(BaseModel):
    """One note :class:`PromoteRequest` copied."""

    model_config = ConfigDict(extra="forbid")

    source: str
    permalink: str
    path: str


class PromoteOut(BaseModel):
    """What ``POST .../promote`` copied, and where to."""

    model_config = ConfigDict(extra="forbid")

    source: str
    target: str
    promoted: list[PromotedNoteOut]


class CloseVaultRequest(BaseModel):
    """Close an ephemeral vault — the explicit, typed confirmation."""

    model_config = ConfigDict(extra="forbid")

    #: Must repeat the vault's key exactly, so a stray or replayed call on
    #: the wrong vault is refused instead of acted on.
    confirm: str


class ResetVaultRequest(BaseModel):
    """Delete everything in a memory and start it anew."""

    model_config = ConfigDict(extra="forbid")

    #: Must repeat the vault's key exactly, like :class:`CloseVaultRequest`.
    confirm: str


class CloseVaultOut(BaseModel):
    """What ``POST .../close`` did."""

    model_config = ConfigDict(extra="forbid")

    key: str
    #: Where the vault's files — notes, git history, index — now live.
    archived_to: str


class ReviewDecisionRequest(BaseModel):
    """The review-queue screen's approve/reject action (SPEC-208, format
    spec §8) — the identical decision the review-queue MCP App's
    ``review_decide`` tool makes, through the same
    :meth:`~palaia_hub.gateway.vault_protocol.VaultService.review_decide`
    call, so both paths flip a proposal's status the exact same way."""

    model_config = ConfigDict(extra="forbid")

    decision: Literal["approved", "rejected"]


class ListedNoteOut(NoteSummary):
    """A note on the notes page. Two files can carry the same permalink (a
    copy made in an editor), so the path is what tells the rows apart."""

    path: str


class FoundNoteOut(SearchHit):
    """A search hit on the notes page, with the path of its file."""

    path: str


class NotesRequest(BaseModel):
    """The notes an action on the notes page is for, each by its permalink
    or, to mean exactly one file, by its path."""

    model_config = ConfigDict(extra="forbid")

    permalinks: list[str] = Field(min_length=1, max_length=20_000)


class MoveNotesRequest(NotesRequest):
    #: The folder they go to; empty for the top level.
    folder: str = Field(default="", max_length=500)


class NotesDeletedOut(BaseModel):
    deleted: int
    #: The notes whose files palaia could not delete.
    not_deleted: list[str] = Field(default_factory=list)


class NotesMovedOut(BaseModel):
    moved: int
    #: The notes left where they are: a file of that name is in the folder,
    #: or theirs is gone or cannot be moved.
    not_moved: list[str] = Field(default_factory=list)


class CommitOut(BaseModel):
    """One git commit from a note's history (explorer's "History" panel)."""

    model_config = ConfigDict(extra="forbid")

    sha: str
    subject: str
    author_name: str
    committed_at: str

    @classmethod
    def from_commit(cls, commit: CommitInfo) -> CommitOut:
        return cls(
            sha=commit.sha,
            subject=commit.subject,
            author_name=commit.author_name,
            committed_at=commit.committed_at.isoformat(),
        )


class GraphNodeOut(BaseModel):
    """One node in a note's local graph — enough to link to it."""

    model_config = ConfigDict(extra="forbid")

    permalink: str
    title: str


class ResolvedLinkOut(BaseModel):
    """One link target as the author wrote it, and the note it leads to."""

    model_config = ConfigDict(extra="forbid")

    target: str
    permalink: str
    title: str


class LocalGraphOut(BaseModel):
    """A note's one-hop neighborhood: what it links to, what links to it."""

    model_config = ConfigDict(extra="forbid")

    outbound: list[GraphNodeOut]
    inbound: list[GraphNodeOut]
    #: Every link target as written in the body (``[[target]]``) that resolves
    #: to another note, so the reader can turn exactly those into links.
    resolved: list[ResolvedLinkOut]


class EmbedStatusOut(BaseModel):
    """Embedding backlog — SPEC-210 deliverable #3's status surface."""

    model_config = ConfigDict(extra="forbid")

    enabled: bool
    available: bool
    model: str
    dim: int
    total: int
    ready: int
    pending: int
    failed: int
    reason: str


class IndexStatusOut(BaseModel):
    """One vault's index status: the dashboard's "index status" tile.

    ``embed_progress_percent`` and ``embed_summary`` are pre-computed here
    rather than left for the dashboard to derive, so the wording (SPEC-210's
    "searchable now, semantic search catching up — N%") comes from one
    place instead of being re-implemented in TypeScript.
    """

    model_config = ConfigDict(extra="forbid")

    vault: str
    schema_version: int
    notes: int
    observations: int
    relations: int
    unresolved_relations: int
    embeds: EmbedStatusOut
    embed_progress_percent: int
    embed_summary: str

    @classmethod
    def from_status(cls, status: IndexStatus) -> IndexStatusOut:
        embeds = status.embeds
        percent, summary = embed_progress(embeds)
        return cls(
            vault=status.vault,
            schema_version=status.schema_version,
            notes=status.notes,
            observations=status.observations,
            relations=status.relations,
            unresolved_relations=status.unresolved_relations,
            embeds=EmbedStatusOut(**dataclasses.asdict(embeds)),
            embed_progress_percent=percent,
            embed_summary=summary,
        )


async def _last_author(engine: VaultEngine, permalink: str) -> str:
    """The author of a note's last commit, or "" when it is palaia itself or
    the history cannot say (a note deleted since, a vault without history)."""
    try:
        commits = await engine.history(permalink, limit=1)
    except (VaultError, OSError):
        return ""
    author = commits[0].author_name.strip() if commits else ""
    return "" if author == "palaia" else author


def _vault_out(key: str, info: VaultInfo, *, home: Path) -> VaultOut:
    return VaultOut(
        key=key,
        purpose=info.purpose,
        path=info.path,
        writable=info.writable,
        note_count=info.note_count,
        ephemeral=info.ephemeral,
        expires=info.expires,
        in_backup=archive_holds(home, Path(info.path)),
    )


#: Promotion never copies the vault manifest or a curator proposal: the
#: first is the source vault's identity, the second only means anything
#: inside the vault whose notes it proposes to change.
_UNPROMOTABLE_DIRS = ("meta/", "review/")


@dataclasses.dataclass(frozen=True)
class _Released:
    """What a vault was attached to before its files were touched."""

    mount: VaultMountConfig | None
    profile_paths: list[str]
    index: bool
    watcher: bool
    curated: bool


async def _get_engine(registry: VaultRegistry, vault_key: str) -> VaultEngine:
    try:
        return await registry.get(vault_key)
    except VaultNotFoundError as exc:
        raise HTTPException(status_code=404, detail=str(exc)) from exc


def build_dashboard_router(
    registry: VaultRegistry,
    *,
    indexes: dict[str, VaultIndex] | None = None,
    watchers: dict[str, VaultWatcher] | None = None,
    dynamic_gateway: DynamicGateway | None = None,
    curator: CuratorWiring | None = None,
    event_bus: EventBus | None = None,
    memories: MemoryServices | None = None,
    consolidation: ConsolidationService | None = None,
    vault_remotes: VaultRemotes | None = None,
) -> APIRouter:
    """Build the wizard + explorer router, bound to ``registry``.

    Args:
        registry: as before this SPEC.
        event_bus: given, a successful ``POST /api/vaults`` also publishes
            ``memory.vault.created`` (SPEC-504) — the wizard-step timestamp
            the local-only funnel store (:mod:`palaia_hub.funnel`) keys its
            "time to first vault" off of. Omitted, vault creation behaves
            exactly as before this parameter existed.
        indexes: the hub's ``{vault_key: VaultIndex}`` mapping (SPEC-210).
            Given, a vault created here also gets a real
            :class:`~palaia_hub.index.VaultIndex` opened and added to this
            same dict (so ``GET .../index_status`` and the hub's own
            shutdown-time ``index.close()`` loop see it too), and
            ``search_notes`` below runs through it instead of the linear
            engine scan. Omitted, vault creation behaves exactly as before
            this parameter existed — no index, no ``index_status`` route.
        dynamic_gateway: the SPEC-210
            :class:`~palaia_hub.gateway.dynamic.DynamicGateway`. Given, a
            vault created here is also mounted into
            :data:`DEFAULT_GATEWAY_PROFILE` on the running gateway — no hub
            restart needed before an MCP client can reach it. Omitted
            (unchanged default), a wizard-created vault stays
            dashboard/REST-visible only, exactly as documented in this
            module's docstring before this parameter existed.
        curator: the hub's wired-up curator (SPEC-206/301), when
            ``curator.enabled``. Given, a vault created here also joins the
            curator profile's vault set and its guard's tool-action map —
            closing SPEC-206's documented "curator starts curating that
            vault's inbox after the next hub restart" gap (SPEC-301
            deliverable #4). Omitted, behavior is unchanged: the vault is
            still mounted on :data:`DEFAULT_GATEWAY_PROFILE` alone.
        memories: how this hub builds a memory's index and MCP service, the
            same for a vault created here as for one opened at the start
            (issue #1284). Omitted, a plain one without events.
        consolidation: memory consolidation (SPEC-702); a vault created
            here asks its import question over MCP like the others.
        vault_remotes: the memories pushed to a git repository; one of them
            is not reset, its new history would not fit the pushed one.
    """
    if memories is None:
        memories = MemoryServices(event_bus=event_bus, consolidation=consolidation)
    router = APIRouter(tags=["dashboard"])

    @router.post("/api/vaults", response_model=VaultOut)
    async def create_vault(body: CreateVaultRequest) -> VaultOut:
        if body.ttl_days is not None and not body.ephemeral:
            raise HTTPException(
                status_code=400,
                detail=_T("ttl_needs_ephemeral"),
            )
        path = Path(body.path).expanduser() if body.path else registry.home / "vaults" / body.key
        if not path.is_absolute():
            # Issue #1091: a relative folder would be marked under the hub
            # home while the engine works under the current directory.
            raise HTTPException(status_code=400, detail=_T("path_not_absolute", path=body.path))
        expires = (
            datetime.now(tz=UTC) + timedelta(days=body.ttl_days)
            if body.ttl_days is not None
            else None
        )
        # SPEC-707 (#1003): registering the memory, its index and watcher,
        # the curator and the mounts are one change. Recorded first, so a
        # process end anywhere in between is undone at the next start; a
        # failure or cancellation here undoes every step taken.
        # Issue #1046: what would refuse the creation is checked before the
        # journal names it, so an undo never acts on another vault; the
        # journal, the folder's mark and the registration carry this
        # creation's own id. Issue #1091: the name and the folder stay held
        # for this creation until it is committed or fully undone, so a
        # second creation of either is refused instead of racing it.
        tx = Transaction(registry.home, f"create the memory {body.key!r}")
        try:
            registry.reserve(body.key, path, tx.id)
        except VaultConfigError as exc:
            raise HTTPException(status_code=400, detail=str(exc)) from exc
        engine = await _create_reserved(body, path, expires, tx)

        if event_bus is not None:
            publish_event(
                event_bus,
                "memory.vault.created",
                origin="dashboard",
                vault=body.key,
                data={"key": body.key, "purpose": body.purpose},
            )

        return _vault_out(body.key, engine.info(), home=registry.home)

    async def _create_reserved(
        body: CreateVaultRequest, path: Path, expires: datetime | None, tx: Transaction
    ) -> VaultEngine:
        """The journaled steps of :func:`create_vault`, under its hold
        (:meth:`VaultRegistry.reserve`), which this releases once the
        creation is committed or fully undone."""
        intent = creation_intent(registry.home, body.key, path, tx.id)
        try:
            tx.intent(UNDO_CREATE, intent)
        except OSError as exc:
            tx.rollback()
            registry.release(body.key, tx.id)
            raise _not_saved(exc) from exc
        undo: list[Callable[[], Awaitable[object]]] = []
        try:
            made_dir = False
            try:
                mark_creation(registry.home, intent)
                made_dir = intent["created"] is True
                # Before the registration: a failure inside it (vaults.yaml
                # not saved) is undone like any later step.
                undo.append(lambda: registry.discard_creation(intent, made_dir=made_dir))
                engine = await registry.create(
                    body.key,
                    path,
                    purpose=body.purpose,
                    ephemeral=body.ephemeral,
                    expires=expires,
                    creation=tx.id,
                )
            except VaultConfigError as exc:
                raise HTTPException(status_code=400, detail=str(exc)) from exc
            if body.template:
                for title, note_body in _TEMPLATE_NOTES:
                    await engine.write_note(f"{pl.slugify(title)}.md", body=note_body, title=title)

            index: VaultIndex | None = None
            if indexes is not None:
                index = memories.index(engine)
                await index.open()
                undo.append(lambda: _drop_index(indexes, body.key, index))
                # Issue #440: the same background doctor pass a vault that
                # existed at startup gets (`palaia_hub.serve`).
                index.start_findings_scan()
                indexes[body.key] = index
            # Issue #316: a vault created through the wizard gets its
            # external-edit watcher right away, same as a vault that existed
            # at startup (`palaia_hub.serve`); the app lifespan stops it.
            if watchers is not None:
                watcher = VaultWatcher(engine)
                await watcher.start()
                undo.append(lambda: _drop_watcher(watchers, body.key, watcher))
                watchers[body.key] = watcher

            if consolidation is not None:
                # SPEC-702: a new memory starts unanswered, also when an
                # earlier memory of the same name had its own answer.
                consolidation.forget(body.key)
            if dynamic_gateway is not None:
                # The same caller lookup the vaults mounted at startup got,
                # so a memory created later attributes its writes too.
                service = memories.service(engine, index)
                mount = VaultMountConfig(
                    key=body.key,
                    name=body.key,
                    purpose=body.purpose or "A palaia memory vault.",
                )
                # Curator wiring first: by the time the curator profile
                # becomes reachable with this vault mounted (next), its guard
                # already recognizes the vault's tools — fail-closed in
                # between rather than briefly wide open.
                if curator is not None:
                    await curator.add_vault(engine, mount)
                    undo.append(lambda: _async(curator.remove_vault, body.key))
                profile_paths = [DEFAULT_GATEWAY_PROFILE]
                if curator is not None:
                    profile_paths.append(CURATOR_PROFILE_PATH)
                    # SPEC-702: consolidation's read-only profile, whose
                    # guard the curator wiring just taught this vault's tools.
                    profile_paths.append(CONSOLIDATION_PROFILE_PATH)
                await dynamic_gateway.add_vault(mount, service, profile_paths=profile_paths)
                # Issue #1170: the commit below can still fail (a full disk).
                gateway = dynamic_gateway
                undo.append(lambda: gateway.remove_vault(body.key))
            tx.commit()
        except BaseException as exc:
            undone = True
            for step in reversed(undo):
                try:
                    await step()
                except Exception:
                    undone = False
                    logger.exception("could not undo a step of creating the memory %r", body.key)
            # Issue #1091: the journal goes only once every step is undone;
            # otherwise it stays, and the next start finishes the undo. The
            # name stays held until then. Issue #1170: also after a commit
            # that failed, which kept the journal for these steps.
            tx.rollback(finished=undone)
            if not undone:
                logger.error(
                    "the memory %r was not created and is not fully taken back yet; the "
                    "next start of palaia takes back the rest",
                    body.key,
                )
                full = isinstance(exc, OSError) and exc.errno in (errno.ENOSPC, errno.EDQUOT)
                raise HTTPException(
                    status_code=507 if full else 500, detail=_T("not_undone", name=body.key)
                ) from exc
            registry.release(body.key, tx.id)
            if isinstance(exc, OSError):
                raise _not_saved(exc) from exc
            raise
        registry.release(body.key, tx.id)
        return engine

    @router.post("/api/vaults/{vault_key}/promote", response_model=PromoteOut)
    async def promote_notes(vault_key: str, body: PromoteRequest) -> PromoteOut:
        """Copy chosen notes into another vault (issue #168).

        All-or-nothing up front: every note is resolved and every target
        slot checked before the first write, so a refused request leaves
        the target vault exactly as it was. Each note keeps its path, its
        permalink (so wikilinks between promoted notes still resolve) and
        its frontmatter, including who originally wrote it; the target
        vault's commit names the source vault. The source is left alone —
        closing it is a separate, explicit step.
        """
        if body.target == vault_key:
            raise HTTPException(
                status_code=400,
                detail=_T("promote_into_itself"),
            )
        source = await _get_engine(registry, vault_key)
        target = await _get_engine(registry, body.target)
        if not target.writable:
            raise HTTPException(
                status_code=409,
                detail=_T("target_read_only", target=body.target),
            )
        plan: list[tuple[str, Note]] = []
        seen: set[str] = set()
        for reference in body.notes:
            try:
                entry = source.resolve(reference)
                note = await source.read_note(entry.path)
            except (NoteNotFoundError, AmbiguousReferenceError, InvalidPathError) as exc:
                raise HTTPException(status_code=404, detail=str(exc)) from exc
            if entry.path in seen:
                raise HTTPException(
                    status_code=400, detail=_T("note_listed_twice", reference=reference)
                )
            seen.add(entry.path)
            if entry.path.startswith(_UNPROMOTABLE_DIRS):
                raise HTTPException(
                    status_code=400,
                    detail=_T("housekeeping", path=entry.path),
                )
            if note.undecodable or note.malformed_frontmatter:
                raise HTTPException(
                    status_code=409,
                    detail=_T("cannot_copy", path=entry.path),
                )
            if (target.root / entry.path).exists() or target.known_entry(entry.path):
                raise HTTPException(
                    status_code=409,
                    detail=_T("path_taken", target=body.target, path=entry.path),
                )
            if note.permalink and target.path_for_permalink(note.permalink) is not None:
                raise HTTPException(
                    status_code=409,
                    detail=_T("permalink_taken", target=body.target, permalink=note.permalink),
                )
            plan.append((reference, note))

        promoted: list[PromotedNoteOut] = []
        for reference, note in plan:
            try:
                result = await target.write_note(
                    note.path,
                    body=note.body,
                    title=note.title,
                    frontmatter=dict(note.frontmatter),
                    permalink=note.permalink,
                    summary=f"promote {note.permalink or note.path} from vault {vault_key}",
                    must_create=True,
                )
            except VaultError as exc:
                raise HTTPException(
                    status_code=409,
                    detail=_T(
                        "promote_stopped",
                        path=note.path,
                        reason=exc,
                        done=len(promoted),
                        target=body.target,
                    ),
                ) from exc
            written = result.note
            promoted.append(
                PromotedNoteOut(
                    source=reference,
                    permalink=(written.permalink if written else None) or note.path,
                    path=written.path if written else note.path,
                )
            )
        return PromoteOut(source=vault_key, target=body.target, promoted=promoted)

    @router.post("/api/vaults/{vault_key}/close", response_model=CloseVaultOut)
    async def close_vault(vault_key: str, body: CloseVaultRequest) -> CloseVaultOut:
        """Close an ephemeral vault: unmount it and archive its files (issue #168).

        Only an ephemeral vault can be closed — a long-lived vault is never
        taken off a running hub. The vault's tools leave every profile, the
        curator stops curating it, its watcher and index are released, and
        its directory moves to the hub's archive. Nothing of it is deleted;
        what waits to be imported into it is dropped. Refused while an import
        writes into it.
        """
        engine = await _get_engine(registry, vault_key)
        if body.confirm != vault_key:
            raise HTTPException(
                status_code=400,
                detail=_T("confirm_mismatch", vault_key=vault_key),
            )
        if not engine.info().ephemeral:
            raise HTTPException(
                status_code=409,
                detail=_T("not_ephemeral", vault_key=vault_key),
            )
        if memories.import_jobs is None:
            return await _close(vault_key)
        try:
            async with memories.import_jobs.closing(vault_key):
                return await _close(vault_key)
        except ImportJobError as exc:
            raise HTTPException(status_code=409, detail=str(exc)) from exc

    @router.post("/api/vaults/{vault_key}/reset", response_model=VaultOut)
    async def reset_vault(vault_key: str, body: ResetVaultRequest) -> VaultOut:
        """Delete a memory with all it holds and create it anew, empty.

        Notes, their history, the search index with its vectors, imports in
        progress and what consolidation remembers are gone for good. Name,
        purpose, tool names and the tool sets it is in stay, so every
        connected app keeps working.
        """
        engine = await _get_engine(registry, vault_key)
        if body.confirm != vault_key:
            raise HTTPException(
                status_code=400, detail=_T("reset_confirm_mismatch", vault_key=vault_key)
            )
        own = registry.home / "vaults" / vault_key
        if Path(engine.info().path).resolve() != own.resolve():
            # A folder the person chose may hold more than this memory, also
            # when it is inside palaia's data folder (`/data/memories/work`).
            raise HTTPException(
                status_code=409, detail=_T("reset_own_folder", path=engine.info().path)
            )
        if vault_remotes is not None and vault_remotes.get(vault_key) is not None:
            raise HTTPException(status_code=409, detail=_T("reset_pushed", vault_key=vault_key))
        if consolidation is not None and consolidation.is_running(vault_key):
            raise HTTPException(
                status_code=409, detail=_T("reset_consolidating", vault_key=vault_key)
            )
        if memories.import_jobs is None:
            await _reset(vault_key)
        else:
            try:
                async with memories.import_jobs.closing(vault_key):
                    await _reset(vault_key)
            except ImportJobError as exc:
                raise HTTPException(status_code=409, detail=str(exc)) from exc
        engine = await registry.get(vault_key)
        return _vault_out(vault_key, engine.info(), home=registry.home)

    async def _reset(vault_key: str) -> None:
        released = await _release(vault_key)
        failure: Exception | None = None
        try:
            await registry.reset(vault_key)
            if consolidation is not None:
                consolidation.forget(vault_key)
        except Exception as exc:  # noqa: BLE001 - whatever failed, the services come back
            logger.warning("could not empty vault %s", vault_key, exc_info=True)
            failure = exc
        finally:
            try:
                await _reattach(vault_key, released)
            except Exception as exc:  # noqa: BLE001 - reported with the reset
                logger.exception("vault %s does not open after a reset", vault_key)
                failure = failure or exc
        if failure is not None:
            raise HTTPException(
                status_code=500, detail=_T("reset_failed", vault_key=vault_key, reason=failure)
            ) from failure

    #: What a failed reset took off a memory that did not open again.
    detached: dict[str, _Released] = {}

    async def _release(vault_key: str) -> _Released:
        """Take a vault off everything that uses its files. Counts what an
        earlier attempt took and could not give back."""
        left = detached.pop(vault_key, None)
        mount = (
            next((v for v in dynamic_gateway.config.vaults if v.key == vault_key), None)
            if dynamic_gateway is not None
            else None
        )
        profile_paths: list[str] = []
        if dynamic_gateway is not None and mount is not None:
            profile_paths = await dynamic_gateway.remove_vault(vault_key)
        curated = curator is not None and vault_key in curator.runners
        if curator is not None:
            curator.remove_vault(vault_key)
        watcher = watchers.pop(vault_key, None) if watchers is not None else None
        if watcher is not None:
            await watcher.stop()
        index = indexes.pop(vault_key, None) if indexes is not None else None
        if index is not None:
            await index.close()
        released = _Released(
            mount=mount,
            profile_paths=profile_paths,
            index=index is not None,
            watcher=watcher is not None,
            curated=curated,
        )
        if left is None:
            return released
        return _Released(
            mount=released.mount or left.mount,
            profile_paths=released.profile_paths or left.profile_paths,
            index=released.index or left.index,
            watcher=released.watcher or left.watcher,
            curated=released.curated or left.curated,
        )

    async def _close(vault_key: str) -> CloseVaultOut:
        """Release and archive an ephemeral vault :func:`close_vault` checked."""
        released = await _release(vault_key)
        try:
            archived = await registry.archive(vault_key)
        except OSError as exc:
            # Issue #609: the registry kept the vault; put back everything
            # released above so it works exactly as before the attempt.
            await _reattach(vault_key, released)
            raise HTTPException(
                status_code=500,
                detail=_T(
                    "archive_failed",
                    vault_key=vault_key,
                    reason=exc,
                    archive_dir=registry.archive_dir,
                ),
            ) from exc
        return CloseVaultOut(key=vault_key, archived_to=str(archived))

    async def _reattach(vault_key: str, released: _Released) -> None:
        """Give a vault back the services :func:`_release` took, in the
        order :func:`create_vault` attaches them. Each step is logged and
        skipped on failure, so one broken service never keeps the others
        from coming back."""
        try:
            engine = await registry.get(vault_key)
        except BaseException:
            detached[vault_key] = released
            raise
        reopened: VaultIndex | None = None
        try:
            if released.index and indexes is not None:
                index = memories.index(engine)
                await index.open()
                index.start_findings_scan()
                reopened = indexes[vault_key] = index
        except Exception:
            logger.exception("could not open the search index of vault %s again", vault_key)
        try:
            if released.watcher and watchers is not None:
                restarted = VaultWatcher(engine)
                await restarted.start()
                watchers[vault_key] = restarted
        except Exception:
            logger.exception("could not watch the files of vault %s again", vault_key)
        mount = released.mount
        if mount is None or dynamic_gateway is None:
            return
        try:
            if released.curated and curator is not None:
                await curator.add_vault(engine, mount)
        except Exception:
            logger.exception("could not start the curator of vault %s again", vault_key)
        try:
            await dynamic_gateway.add_vault(
                mount,
                memories.service(engine, reopened),
                profile_paths=released.profile_paths,
            )
        except Exception:
            logger.exception("could not connect vault %s to the AI apps again", vault_key)

    @router.get("/api/vaults", response_model=list[VaultOut])
    async def list_vaults() -> list[VaultOut]:
        out: list[VaultOut] = []
        for record in registry.records():
            engine = await registry.get(record.name)
            out.append(_vault_out(record.name, engine.info(), home=registry.home))
        return out

    @router.get("/api/vaults/recent-activity", response_model=list[RecentChangeOut])
    async def recent_activity(
        limit: int = Query(default=20, ge=1, le=100),
    ) -> list[RecentChangeOut]:
        """The most recently changed notes across every vault, newest first.

        Home's activity feed is live (the event stream), so a fresh page load
        started empty however much had just happened. This fills it on load
        with what the ``recent_activity`` memory tool already returns per
        vault; live events keep arriving on top.
        """
        changes: list[RecentChangeOut] = []
        for record in registry.records():
            engine = await registry.get(record.name)
            for summary in await EngineVaultService(engine).recent_activity(limit=limit):
                changes.append(
                    RecentChangeOut(
                        vault=record.name,
                        permalink=summary.permalink,
                        title=summary.title,
                        modified=summary.modified,
                    )
                )
        changes.sort(key=lambda change: change.modified, reverse=True)
        newest = changes[:limit]
        # Who saved it: the author of each note's last commit. Asked only for
        # the lines the feed shows, so a page load costs at most `limit`
        # history lookups.
        for change in newest:
            change.actor = await _last_author(await registry.get(change.vault), change.permalink)
        return newest

    @router.get("/api/vaults/{vault_key}/notes", response_model=list[ListedNoteOut])
    async def list_notes(vault_key: str, folder: str = "") -> list[ListedNoteOut]:
        engine = await _get_engine(registry, vault_key)
        return [
            ListedNoteOut(**summary.model_dump(), path=path)
            for path, summary in EngineVaultService(engine).listed(folder=folder)
        ]

    @router.post("/api/vaults/{vault_key}/notes/delete", response_model=NotesDeletedOut)
    async def delete_notes(vault_key: str, body: NotesRequest) -> NotesDeletedOut:
        engine = await _get_engine(registry, vault_key)
        try:
            deleted, failed = await engine.delete_notes(body.permalinks, attribution=HUMAN)
        except VaultError as exc:
            raise HTTPException(status_code=400, detail=str(exc)) from exc
        return NotesDeletedOut(
            deleted=len(deleted), not_deleted=[reference for reference, _ in failed]
        )

    @router.post("/api/vaults/{vault_key}/notes/move", response_model=NotesMovedOut)
    async def move_notes(vault_key: str, body: MoveNotesRequest) -> NotesMovedOut:
        engine = await _get_engine(registry, vault_key)
        try:
            moved, failed = await engine.move_notes(body.permalinks, body.folder, attribution=HUMAN)
        except VaultError as exc:
            raise HTTPException(status_code=400, detail=str(exc)) from exc
        # A folder that cannot be used fails for every note, for one reason.
        invalid = next((exc for _, exc in failed if isinstance(exc, InvalidPathError)), None)
        if invalid is not None and not moved:
            raise HTTPException(status_code=400, detail=str(invalid)) from invalid
        return NotesMovedOut(moved=len(moved), not_moved=[reference for reference, _ in failed])

    @router.get("/api/vaults/{vault_key}/search", response_model=list[FoundNoteOut])
    async def search_notes(vault_key: str, q: str = "", limit: int = 10) -> list[FoundNoteOut]:
        engine = await _get_engine(registry, vault_key)
        if not q.strip():
            return []
        index = indexes.get(vault_key) if indexes is not None else None
        # The dashboard's REST shape stays a plain list of hits; the hits
        # themselves now carry their per-hit provenance (issue #294).
        response, paths = await EngineVaultService(engine, index).located_search(q, limit=limit)
        return [
            FoundNoteOut(**hit.model_dump(), path=path)
            for hit, path in zip(response.hits, paths, strict=True)
        ]

    @router.get("/api/vaults/{vault_key}/index_status", response_model=IndexStatusOut)
    async def index_status(vault_key: str) -> IndexStatusOut:
        index = indexes.get(vault_key) if indexes is not None else None
        if index is None:
            raise HTTPException(
                status_code=404,
                detail=_T("no_index", vault_key=vault_key),
            )
        return IndexStatusOut.from_status(index.status())

    @router.get("/api/vaults/{vault_key}/review", response_model=ReviewQueueResult)
    async def list_review_queue(vault_key: str) -> ReviewQueueResult:
        engine = await _get_engine(registry, vault_key)
        return await EngineVaultService(engine).review_queue()

    @router.post(
        "/api/vaults/{vault_key}/review/{permalink:path}/decision",
        response_model=ReviewDecideResult,
    )
    async def decide_review(
        vault_key: str, permalink: str, body: ReviewDecisionRequest
    ) -> ReviewDecideResult:
        engine = await _get_engine(registry, vault_key)
        try:
            return await EngineVaultService(engine).review_decide(permalink, body.decision)
        except VaultServiceError as exc:
            raise HTTPException(status_code=400, detail=str(exc)) from exc

    @router.get(
        "/api/vaults/{vault_key}/notes/{permalink:path}/history",
        response_model=list[CommitOut],
    )
    async def note_history(vault_key: str, permalink: str, limit: int = 50) -> list[CommitOut]:
        engine = await _get_engine(registry, vault_key)
        try:
            entry = engine.resolve(permalink)
        except (NoteNotFoundError, AmbiguousReferenceError) as exc:
            raise HTTPException(status_code=404, detail=str(exc)) from exc
        commits = await engine.history(entry.path, limit=limit)
        return [CommitOut.from_commit(commit) for commit in commits]

    @router.get(
        "/api/vaults/{vault_key}/notes/{permalink:path}/graph",
        response_model=LocalGraphOut,
    )
    async def note_graph(vault_key: str, permalink: str) -> LocalGraphOut:
        engine = await _get_engine(registry, vault_key)
        return await _local_graph(engine, permalink)

    @router.get("/api/vaults/{vault_key}/notes/{permalink:path}", response_model=NoteRecord)
    async def read_note(vault_key: str, permalink: str) -> NoteRecord:
        engine = await _get_engine(registry, vault_key)
        try:
            return await EngineVaultService(engine).read(permalink)
        except VaultServiceError as exc:
            raise HTTPException(status_code=404, detail=str(exc)) from exc

    return router


def _linking_to(engine: VaultEngine, target: CatalogEntry) -> list[CatalogEntry]:
    """The notes with a link to ``target``, read from the files (blocking).

    Reading a note in full costs far more than looking for links in its
    text, so only one whose text links here is read as a note.
    """

    def links_here(text: str) -> bool:
        for link in iter_links(text):
            name = link.target.strip()
            if not name:
                continue
            try:
                if engine.resolve(name).path == target.path:
                    return True
            except (NoteNotFoundError, AmbiguousReferenceError):
                continue
        return False

    found: list[CatalogEntry] = []
    for candidate in list(engine.catalog.values()):
        if candidate.path == target.path:
            continue
        try:
            text = (engine.root / candidate.path).read_text(encoding="utf-8", errors="replace")
            if "[[" in text and links_here(text):
                # A link in the fields above the text is not one in the text.
                if links_here(engine.read_note_at(candidate.path).body):
                    found.append(candidate)
        except (OSError, NoteNotFoundError):
            continue  # deleted while we looked
    return found


async def _local_graph(engine: VaultEngine, permalink: str) -> LocalGraphOut:
    try:
        entry = engine.resolve(permalink)
        note = await engine.read_note(entry.path)
    except (NoteNotFoundError, AmbiguousReferenceError, InvalidPathError) as exc:
        raise HTTPException(status_code=404, detail=_T("no_note", permalink=permalink)) from exc

    outbound: list[GraphNodeOut] = []
    resolved: dict[str, ResolvedLinkOut] = {}
    seen: set[str] = {entry.path}
    for link in iter_links(note.body):
        target = link.target.strip()
        if not target or target in resolved:
            continue
        try:
            target_entry = engine.resolve(target)
        except (NoteNotFoundError, AmbiguousReferenceError):
            continue  # linked before it exists — not an edge yet
        if target_entry.path == entry.path:
            continue  # a note's link to itself leads nowhere
        target_note = await engine.read_note(target_entry.path)
        node_permalink = target_entry.permalink or target_entry.path
        # Two spellings of one note are one edge, and both are links.
        resolved[target] = ResolvedLinkOut(
            target=target, permalink=node_permalink, title=target_note.title
        )
        if target_entry.path in seen:
            continue
        seen.add(target_entry.path)
        outbound.append(GraphNodeOut(permalink=node_permalink, title=target_note.title))

    inbound = [
        GraphNodeOut(permalink=source.permalink or source.path, title=source.title)
        for source in await asyncio.to_thread(_linking_to, engine, entry)
    ]

    return LocalGraphOut(outbound=outbound, inbound=inbound, resolved=list(resolved.values()))


__all__ = ["build_dashboard_router"]
