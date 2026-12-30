"""Import jobs: large imports that finish (issue #782, #760).

An import job is the hub's own piece of work, independent of the browser
or the AI chat that started it. Its files are staged first in a folder on
the hub's data volume — by a chunked, resumable dashboard upload, by an
agent's import session that sends any number of batches, or by the hub
itself reading a connected service (issue #1301, :mod:`.live`) — and every
preview and apply runs on the whole staged set, so the job is ONE import:
links between notes in different batches resolve, a Notion database meets
its row pages, a Logseq or Letta export is read across its files.

Layout under the jobs root (``<hub home>/import-jobs/<id>/``):

- ``job.json`` — the job's state, choices and progress (:class:`ImportJob`),
  rewritten atomically after each change;
- ``upload.part`` — a dashboard upload as it arrives, chunk by chunk;
- ``files/`` — the staged files, as the import source names them;
- ``incoming/<n>/`` — batch ``n`` of an import session on its way into
  ``files/``: its files and ``batch.json``, their records (see below);
- ``staged-skipped.json`` — entries of an uploaded zip that were not
  unpacked, with the reason, for the report;
- ``staged-untimed.json`` — the staged files whose source gave no time of
  their own (a file on disk always has one: the time it was staged, which
  must not pass for the export's, rc15 review);
- ``items.jsonl`` and ``pending.json`` — the apply's journal
  (:class:`~.runner.ImportJournal`): the outcomes of the batches written so
  far and the permalinks of the batch being written;
- ``preview.json`` / ``report.json`` — the last preview's and the apply's
  full report;
- ``work/`` — the mapped notes of a running import, spilled to disk.

**Resume.** A job that was running when the hub stopped (a restart, an
update) is started again when the hub starts and continues after the last
batch it recorded; imports are idempotent by permalink, and the batch that
was being written is counted as this job's, so nothing is duplicated and
the final counts equal those of a run that never stopped. The journal
records outcomes by their position among the mapped notes, so once an
apply has written notes the job's files and source stay as they are
(rc15 review: a file added after a failed apply took the place of one
already written); more files go into a new import.

**Staging is stored before the upload goes** (rc15 review): an uploaded
zip is removed only after the job records its staged files, and a single
file is moved into ``files/`` after its records are written, so a stop or
a full disk anywhere in between leaves either the upload or complete
staged files, and the job starts again from them. A job ends ``done`` only
once its report is stored, and its staged files go after that; a failure
on the way leaves it ``failed``, and starting it again finishes it from
its journal without writing anything twice.

**An upload is staged whole**: every file of it, for no source in
particular (the source reads its own when it runs), so the source can
still change until the apply wrote notes, also after a preview found
several that fit (issue #922). A start takes a new source over only once
its checks passed: a start refused on the way leaves the job as it was
(issue #967). Each chunk of an upload is recorded with its CRC-32, so a
browser continues a cut-off upload only with the same file (issue #921).

A job that keeps the hub from running (it stopped while the job ran, again
and again, without the job getting further: the server running out of
memory, say) is not started again by itself: after
:data:`MAX_STALLED_RESTARTS` such restarts it ends as failed, with a
message, and the user starts it again when the cause is gone.

**A batch counts once it is stored** (rc16 review): a session's batch
is written aside into ``incoming/<n>/`` first, files and records, and the
job takes it over by storing ``n`` as its last accepted batch in
``job.json``; only then are its files moved into ``files/`` and its records
merged. A batch whose ``n`` the job never stored (a full disk on
``job.json``, a stop) is removed and never read; one it stored is moved in
before anything reads the staged files, also after a stop half-way. So an
import reads exactly the files the job's status counts, replacements
included.

**One change at a time** (rc16 review): everything that changes a job
from outside — a chunk of its upload, a batch of its files, its source, a
preview, a start, a cancel — runs under the job's own lock and to its end,
even when the caller goes away in between. So the files and the source a
start reads are the whole set the job took before it, a file sent while
it starts is either in that set or refused (the job is no longer open),
and a cancel never meets a staging still writing.

**A state is shown only once it is stored** (rc16 review): every change
of a job is written to ``job.json`` first; when that write fails (a full
disk), or the change is refused half-way, the job is put back to its last
published state and the caller gets the error, so a start that could not
store "queued" leaves the job as it was, to be started again once there
is room. A worker that ends always leaves its job at rest (open, failed,
done); if even that cannot be stored, the job is still at rest in this
hub — that rest is its published state, the one a later failed change
returns to — while the stored state still says the import is under way,
so the hub's next start continues it.

**One job never stops the hub**: the hub's start takes up each job on its
own; a job whose folder cannot be read or cleaned up (leftover files the
hub may not delete, say) is logged, put at rest, and the hub starts with
the others.

**One bad item never stops the job.** The import core reports an item it
cannot map or write as skipped, with its reason, and goes on; the job
report lists them.

**Disk space** (rc16 review): every write a job makes is budgeted against
the free space of the data volume minus :data:`DISK_MARGIN_BYTES` and the
space other jobs have claimed for writes they are making (an upload under
way, a zip being unpacked, a preview or an apply). Before a zip is
unpacked, the sizes its entries declare (bounded by the import's size cap)
are checked; while it is unpacked, every piece is checked again, so a zip
whose headers understate it, or a disk that fills from elsewhere, stops
the job before the margin is reached. An upload is checked chunk by
chunk, an apply between its batches. A refusal says how much is needed
and what to do; nothing half-written stays behind.

**Memory**: the staged files stay on disk and are read when a source reads
them (``items_from_directory(..., lazy=True)``), so the job holds no file's
content, whatever the size of the export.

**Consolidation** (issue #782 item 5, SPEC-702): the user's answer to
"tidy this memory up after the import?" is part of the job
(:attr:`ImportJob.consolidation`: ``off``, ``suggest`` or ``auto``; ``None``
when the memory's own setting decides). When an apply ends ``done``,
:attr:`ImportJobManager.on_done` hears of it — the hub's consolidation
service, which runs once if the answer (or the memory's ``after_import``
setting) says so. A job resumed after a restart reports its end the same
way.
"""

from __future__ import annotations

import asyncio
import contextlib
import copy
import dataclasses
import json
import logging
import os
import secrets
import shutil
import threading
import time
import types
import zipfile
import zlib
from collections.abc import AsyncIterator, Awaitable, Callable, Iterator, Sequence
from dataclasses import dataclass, field
from datetime import UTC, datetime, timedelta
from pathlib import Path, PurePosixPath
from typing import Any, Literal, Protocol, Union, get_args, get_origin, get_type_hints

from ..i18n import Text, define_messages, text_from_json, use_locale
from ..startup import report_problem
from ..state import StateDamaged, StateError, read_bytes, write_file
from ..state import fs as state_fs
from ..vault import VaultEngine, VaultNotFoundError
from .api_live import address_problem, open_service
from .items import (
    JOB_LIMITS,
    ImportLimitError,
    ImportLimits,
    LoadResult,
    SourceItem,
    UnsafePathError,
    extract_zip,
    items_from_directory,
    make_item,
    normalize_item_path,
)
from .live import (
    Connect,
    LiveImportError,
    LiveItem,
    Progress,
    api_readers,
    get_reader,
    open_reader,
)
from .live_answers import KeptAnswers
from .live_messages import LIVE_MESSAGES
from .models import Destination, ImportedItem, ImportOptions, ImportReport, SkippedItem
from .registry import AUTO, AmbiguousSourceError, LoaderFilter, get_source
from .runner import BATCH_SIZE, DISK_CHECK_BYTES
from .service import EngineFor, ImportService

_T = define_messages(
    "importers.jobs",
    {
        "en": {
            "no_live": "this palaia cannot read from connected services. Fix: import an export "
            "file instead.",
            "key_gone": "palaia no longer has the access key you entered for this import. Fix: "
            "enter it again, then check again.",
            "no_key_needed": "this import needs no access key any more, or never did. Fix: go on "
            "without one.",
            "not_fetched": "palaia has not read anything from the service yet. Fix: check first, "
            "then import.",
            "source_locked_live": "this import reads from a connected service, so its source "
            "cannot change. Fix: start a new import.",
            "live_too_big": "the service holds more than one import takes ({count} files or "
            "{limit}). Fix: import it from export files, in several parts.",
            "list_failed": "palaia could not list its import jobs in {root} "
            "({reason}), so imports under way do not continue. Fix: check the disk and "
            "the folder's permissions, then restart palaia.",
            "set_aside": "palaia set the import job in {folder} aside: {reason}",
            "no_job": "there is no import job {job_id!r}. Fix: list the jobs of the memory and "
            "use one of their ids.",
            "empty_upload": "the upload is empty. Fix: choose the export file again.",
            "file_too_big": "the file is {size}, over the limit of {limit} for one import. "
            "Fix: split the export into several files and import them one after another; "
            "files imported before are skipped.",
            "no_more_upload": "import job {job_id} takes no more upload data",
            "chunk_too_big": "a chunk may hold at most {mb} MB",
            "wrong_offset": "the upload stands at byte {received}, not {offset}. Fix: send "
            "the next chunk from byte {received}.",
            "past_size": "the chunk goes past the announced size of {size} bytes",
            "no_more_files": "import job {job_id} takes no more files (it is {state}). Fix: "
            "open a new import session for more files.",
            "already_written": "import job {job_id} has written notes into the memory "
            "already, so its files cannot change any more. Fix: start it again to finish it "
            "(it continues where it stopped), then open a new import session for the other "
            "files.",
            "too_many_files": "this import session would hold more than {count} files. "
            "Fix: apply this session, then open a new one for the rest.",
            "session_too_big": "this import session would hold more than {limit}. "
            "Fix: apply this session, then open a new one for the rest.",
            "upload_incomplete": "the upload is not complete ({received} of {size} "
            "bytes). Fix: send the rest first.",
            "upload_incomplete_resume": "the upload is not complete ({received} of {size} "
            "bytes). Fix: send the rest first; it continues where it stopped.",
            "upload_gone": "the uploaded file is no longer on the palaia server. Fix: start "
            "a new import and upload the file again.",
            "preview_running": "a preview of this import is running. Fix: cancel the import "
            "once the preview is done.",
            "cannot_cancel_running": "an import that is running cannot be cancelled; it stops "
            "by itself when it is done, and what it wrote can be deleted afterwards.",
            "source_locked_unpacked": "the upload is unpacked already, so its source cannot "
            "change. Fix: start a new import with the source chosen.",
            "memory_locked_written": "this import has written notes into its memory already. "
            "Fix: finish it, then start a new import into the other memory.",
            "source_locked_written": "this import has written notes into the memory already, "
            "so its source cannot change. Fix: start it again with its source to finish it, "
            "then open a new import for the other source.",
            "no_files_yet": "this import session has no files yet. Fix: send the export's "
            "files first.",
            "already_running": "this import is already running. palaia tells you when it is done.",
            "being_checked": "this import is still being checked. Fix: wait until that is done, "
            "then import.",
            "already_done": "this import is already finished. Fix: start a new import to bring "
            "in more.",
            "was_cancelled": "this import was cancelled. Fix: start a new import.",
            "memory_gone": "the memory “{memory}” this import belongs to no longer exists. Fix: "
            "start a new import into another memory.",
            "memory_importing": "an import into the memory “{memory}” is still running, so it "
            "cannot be closed now. Fix: wait until the import is done, then close it.",
            "memory_checking": "palaia is still checking an import into the memory “{memory}”, "
            "so it cannot be closed now. Fix: try again in a moment.",
            "memory_closing": "the memory “{memory}” is being closed. Fix: import into another "
            "memory.",
            "stalled": "palaia stopped {count} times in a row at the same point of this import "
            "(for example because the server ran out of memory), so it did not start the "
            "import again by itself.",
            "not_taken_up": "palaia could not take this import up again when it started: "
            "{reason}. Fix: start it again; it continues where it stopped.",
            "session_name": "an import from a connected AI app",
            "told_ready": "Import ready to check",
            "told_ready_body": "palaia has read {name}. Nothing is imported yet: look at it and "
            "decide.",
            "told_done": "Import finished",
            "told_done_body": "{name} into the memory “{memory}”: {created} new, {known} already "
            "there.",
            "told_done_left_body": "{name} into the memory “{memory}”: {created} new, {known} "
            "already there, {left} not imported. The import page says why.",
            "told_stopped": "Import stopped",
            "told_stopped_body": "The import of {name} into the memory “{memory}” stopped: "
            "{reason} What was imported stays.",
            "told_stopped_plain_body": "The import of {name} into the memory “{memory}” stopped. "
            "What was imported stays. The import page says why.",
            "disk_short": "there is not enough free disk space on the palaia server for this "
            "import: it needs about {needed}, {free} are free{held}. Fix: free disk space on "
            "the server (or give it a larger disk), then try again.",
            "disk_held": " ({others} of them are kept for other imports under way)",
            "name_clash": "the file {path!r} and a folder of the same name are both in this "
            "import. Fix: leave one of them out or rename it, then send the batch again.",
        },
        "de": {
            "no_live": "Dieses palaia kann nicht aus verbundenen Diensten lesen. Lösung: "
            "importiere stattdessen eine Export-Datei.",
            "key_gone": "palaia hat den Zugangsschlüssel nicht mehr, den du für diesen Import "
            "eingegeben hast. Lösung: gib ihn noch einmal ein, dann prüf noch einmal.",
            "no_key_needed": "Dieser Import braucht keinen Zugangsschlüssel mehr oder hat nie "
            "einen gebraucht. Lösung: mach ohne einen weiter.",
            "not_fetched": "palaia hat noch nichts aus dem Dienst gelesen. Lösung: prüf zuerst, "
            "dann importiere.",
            "source_locked_live": "Dieser Import liest aus einem verbundenen Dienst, deshalb lässt "
            "sich seine Quelle nicht ändern. Lösung: starte einen neuen Import.",
            "live_too_big": "Der Dienst enthält mehr, als ein Import aufnimmt ({count} Dateien "
            "oder {limit}). Lösung: importiere ihn aus Export-Dateien, in mehreren Teilen.",
            "list_failed": "palaia konnte seine Import-Aufträge in {root} nicht "
            "auflisten ({reason}), laufende Importe werden deshalb nicht fortgesetzt. "
            "Lösung: prüf die Platte und die Rechte des Ordners und starte palaia dann "
            "neu.",
            "set_aside": "palaia hat den Import-Auftrag in {folder} beiseitegelegt: {reason}",
            "no_job": "Es gibt keinen Import-Auftrag {job_id!r}. Lösung: lass dir die Aufträge "
            "des Gedächtnisses auflisten und nimm eine ihrer IDs.",
            "empty_upload": "Der Upload ist leer. Lösung: wähl die Export-Datei noch einmal aus.",
            "file_too_big": "Die Datei ist {size} groß, über dem Limit von {limit} für einen "
            "Import. Lösung: teil den Export in mehrere Dateien und importiere sie nacheinander; "
            "schon importierte Dateien werden übersprungen.",
            "no_more_upload": "Der Import-Auftrag {job_id} nimmt keine Upload-Daten mehr an.",
            "chunk_too_big": "Ein Teil darf höchstens {mb} MB groß sein.",
            "wrong_offset": "Der Upload steht bei Byte {received}, nicht bei {offset}. "
            "Lösung: sende den nächsten Teil ab Byte {received}.",
            "past_size": "Der Teil geht über die angekündigte Größe von {size} Bytes hinaus.",
            "no_more_files": "Der Import-Auftrag {job_id} nimmt keine Dateien mehr an (Status: "
            "{state}). Lösung: öffne eine neue Import-Sitzung für weitere Dateien.",
            "already_written": "Der Import-Auftrag {job_id} hat schon Notizen ins Gedächtnis "
            "geschrieben, seine Dateien lassen sich deshalb nicht mehr ändern. Lösung: starte "
            "ihn erneut, um ihn zu beenden (er macht dort weiter, wo er aufgehört hat), und "
            "öffne dann eine neue Import-Sitzung für die anderen Dateien.",
            "too_many_files": "Diese Import-Sitzung würde mehr als {count} Dateien enthalten. "
            "Lösung: wende diese Sitzung an und öffne dann eine neue für den Rest.",
            "session_too_big": "Diese Import-Sitzung würde mehr als {limit} enthalten. "
            "Lösung: wende diese Sitzung an und öffne dann eine neue für den Rest.",
            "upload_incomplete": "Der Upload ist nicht vollständig ({received} von {size} "
            "Bytes). Lösung: sende zuerst den Rest.",
            "upload_incomplete_resume": "Der Upload ist nicht vollständig ({received} von "
            "{size} Bytes). Lösung: sende zuerst den Rest; der Import macht dort weiter, wo "
            "er aufgehört hat.",
            "upload_gone": "Die hochgeladene Datei liegt nicht mehr auf dem palaia-Server. "
            "Lösung: starte einen neuen Import und lade die Datei noch einmal hoch.",
            "preview_running": "Für diesen Import läuft gerade eine Vorschau. Lösung: brich "
            "den Import ab, sobald die Vorschau fertig ist.",
            "cannot_cancel_running": "Ein laufender Import lässt sich nicht abbrechen; er "
            "hört von selbst auf, wenn er fertig ist, und was er geschrieben hat, lässt sich "
            "danach löschen.",
            "source_locked_unpacked": "Der Upload ist schon entpackt, deshalb lässt sich seine "
            "Quelle nicht mehr ändern. Lösung: starte einen neuen Import mit der gewählten "
            "Quelle.",
            "memory_locked_written": "Dieser Import hat schon Notizen in sein Gedächtnis "
            "geschrieben. Lösung: bring ihn zu Ende und starte dann einen neuen für das "
            "andere Gedächtnis.",
            "source_locked_written": "Dieser Import hat schon Notizen ins Gedächtnis "
            "geschrieben, deshalb lässt sich seine Quelle nicht mehr ändern. Lösung: starte "
            "ihn mit seiner Quelle erneut, um ihn zu beenden, und öffne dann einen neuen "
            "Import für die andere Quelle.",
            "no_files_yet": "Diese Import-Sitzung hat noch keine Dateien. Lösung: sende "
            "zuerst die Dateien des Exports.",
            "already_running": "Dieser Import läuft schon. palaia sagt dir Bescheid, wenn er "
            "fertig ist.",
            "being_checked": "Dieser Import wird noch geprüft. Lösung: warte, bis das fertig "
            "ist, und importiere dann.",
            "already_done": "Dieser Import ist schon fertig. Lösung: starte einen neuen Import, "
            "um mehr zu holen.",
            "was_cancelled": "Dieser Import wurde abgebrochen. Lösung: starte einen neuen Import.",
            "memory_gone": "Das Gedächtnis „{memory}“, zu dem dieser Import gehört, gibt es "
            "nicht mehr. Lösung: starte einen neuen Import in ein anderes Gedächtnis.",
            "memory_importing": "In das Gedächtnis „{memory}“ läuft noch ein Import, deshalb "
            "lässt es sich jetzt nicht schließen. Lösung: warte, bis der Import fertig ist, "
            "und schließ es dann.",
            "memory_checking": "palaia prüft noch einen Import in das Gedächtnis „{memory}“, "
            "deshalb lässt es sich jetzt nicht schließen. Lösung: versuch es gleich noch "
            "einmal.",
            "memory_closing": "Das Gedächtnis „{memory}“ wird gerade geschlossen. Lösung: "
            "importiere in ein anderes Gedächtnis.",
            "stalled": "palaia ist {count}-mal hintereinander an derselben Stelle dieses Imports "
            "stehen geblieben (zum Beispiel, weil dem Server der Arbeitsspeicher ausging) und "
            "hat ihn deshalb nicht von selbst neu gestartet.",
            "not_taken_up": "palaia konnte diesen Import beim Start nicht wieder aufnehmen: "
            "{reason}. Lösung: starte ihn noch einmal; er macht dort weiter, wo er aufgehört "
            "hat.",
            "session_name": "ein Import aus einer verbundenen KI-App",
            "told_ready": "Import bereit zum Prüfen",
            "told_ready_body": "palaia hat {name} gelesen. Importiert ist noch nichts: Sieh es "
            "dir an und entscheide.",
            "told_done": "Import fertig",
            "told_done_body": "{name} in das Gedächtnis „{memory}“: {created} neu, {known} schon "
            "vorhanden.",
            "told_done_left_body": "{name} in das Gedächtnis „{memory}“: {created} neu, {known} "
            "schon vorhanden, {left} nicht importiert. Die Importseite zeigt, warum.",
            "told_stopped": "Import stehen geblieben",
            "told_stopped_body": "Der Import von {name} in das Gedächtnis „{memory}“ ist stehen "
            "geblieben: {reason} Was schon importiert ist, bleibt.",
            "told_stopped_plain_body": "Der Import von {name} in das Gedächtnis „{memory}“ ist "
            "stehen geblieben. Was schon importiert ist, bleibt. Die Importseite zeigt, warum.",
            "disk_short": "Auf dem palaia-Server ist nicht genug Speicherplatz für diesen "
            "Import frei: Er braucht etwa {needed}, frei sind {free}{held}. Lösung: gib "
            "Speicherplatz auf dem Server frei (oder gib ihm eine größere Platte) und versuch "
            "es noch einmal.",
            "disk_held": " ({others} davon sind für andere laufende Importe reserviert)",
            "name_clash": "Die Datei {path!r} und ein Ordner mit demselben Namen sind beide in "
            "diesem Import. Lösung: lass eines von beiden weg oder benenne es um und sende den "
            "Stapel noch einmal.",
        },
        "es": {
            "no_live": "Este palaia no puede leer de servicios conectados. Solución: importa un "
            "archivo de exportación.",
            "key_gone": "palaia ya no tiene la clave de acceso que introdujiste para esta "
            "importación. Solución: introdúcela otra vez y vuelve a comprobar.",
            "no_key_needed": "Esta importación ya no necesita una clave de acceso o nunca la "
            "necesitó. Solución: continúa sin ella.",
            "not_fetched": "palaia aún no ha leído nada del servicio. Solución: comprueba primero "
            "y luego importa.",
            "source_locked_live": "Esta importación lee de un servicio conectado, así que su "
            "origen no puede cambiar. Solución: inicia una nueva importación.",
            "live_too_big": "El servicio contiene más de lo que admite una importación ({count} "
            "archivos o {limit}). Solución: impórtalo desde archivos de exportación, en varias "
            "partes.",
            "list_failed": "palaia no pudo listar sus tareas de importación en {root} "
            "({reason}), así que las importaciones en curso no continúan. Solución: "
            "comprueba el disco y los permisos de la carpeta y reinicia palaia.",
            "set_aside": "palaia apartó la tarea de importación en {folder}: {reason}",
            "no_job": "No existe ninguna tarea de importación {job_id!r}. Solución: lista las "
            "tareas de la memoria y usa uno de sus ids.",
            "empty_upload": "La subida está vacía. Solución: elige de nuevo el archivo de "
            "exportación.",
            "file_too_big": "El archivo ocupa {size}, por encima del límite de {limit} para "
            "una importación. Solución: divide la exportación en varios archivos e impórtalos "
            "uno tras otro; los archivos ya importados se omiten.",
            "no_more_upload": "La tarea de importación {job_id} ya no admite más datos de subida.",
            "chunk_too_big": "Un fragmento puede tener como máximo {mb} MB.",
            "wrong_offset": "La subida está en el byte {received}, no en {offset}. Solución: "
            "envía el siguiente fragmento desde el byte {received}.",
            "past_size": "El fragmento supera el tamaño anunciado de {size} bytes.",
            "no_more_files": "La tarea de importación {job_id} ya no admite más archivos "
            "(estado: {state}). Solución: abre una nueva sesión de importación para más "
            "archivos.",
            "already_written": "La tarea de importación {job_id} ya escribió notas en la "
            "memoria, así que sus archivos ya no pueden cambiar. Solución: inícialo de nuevo "
            "para terminarlo (continúa donde se detuvo) y luego abre una nueva sesión de "
            "importación para los otros archivos.",
            "too_many_files": "Esta sesión de importación tendría más de {count} archivos. "
            "Solución: aplica esta sesión y abre otra para el resto.",
            "session_too_big": "Esta sesión de importación tendría más de {limit}. Solución: "
            "aplica esta sesión y abre otra para el resto.",
            "upload_incomplete": "La subida no está completa ({received} de {size} bytes). "
            "Solución: envía primero el resto.",
            "upload_incomplete_resume": "La subida no está completa ({received} de {size} "
            "bytes). Solución: envía primero el resto; la importación continúa donde se "
            "detuvo.",
            "upload_gone": "El archivo subido ya no está en el servidor de palaia. Solución: "
            "inicia una nueva importación y sube el archivo otra vez.",
            "preview_running": "Hay una vista previa de esta importación en curso. Solución: "
            "cancela la importación cuando termine la vista previa.",
            "cannot_cancel_running": "Una importación en curso no se puede cancelar; se "
            "detiene sola al terminar, y lo que escribió se puede borrar después.",
            "source_locked_unpacked": "La subida ya está descomprimida, así que su origen no "
            "puede cambiar. Solución: inicia una nueva importación con el origen elegido.",
            "memory_locked_written": "Esta importación ya escribió notas en su memoria. "
            "Solución: termínala y luego inicia otra para la otra memoria.",
            "source_locked_written": "Esta importación ya escribió notas en la memoria, así "
            "que su origen no puede cambiar. Solución: inícialo de nuevo con su origen para "
            "terminarlo y luego abre una nueva importación para el otro origen.",
            "no_files_yet": "Esta sesión de importación aún no tiene archivos. Solución: envía "
            "primero los archivos de la exportación.",
            "already_running": "Esta importación ya está en marcha. palaia te avisa cuando "
            "termine.",
            "being_checked": "Esta importación todavía se está comprobando. Solución: espera a "
            "que termine y luego importa.",
            "already_done": "Esta importación ya ha terminado. Solución: inicia una nueva "
            "importación para traer más.",
            "was_cancelled": "Esta importación se canceló. Solución: inicia una nueva importación.",
            "memory_gone": "La memoria «{memory}» de esta importación ya no existe. Solución: "
            "inicia una nueva importación en otra memoria.",
            "memory_importing": "Todavía hay una importación en marcha en la memoria «{memory}», "
            "así que ahora no se puede cerrar. Solución: espera a que termine y luego ciérrala.",
            "memory_checking": "palaia todavía está comprobando una importación en la memoria "
            "«{memory}», así que ahora no se puede cerrar. Solución: inténtalo de nuevo en un "
            "momento.",
            "memory_closing": "La memoria «{memory}» se está cerrando. Solución: importa en otra "
            "memoria.",
            "stalled": "palaia se detuvo {count} veces seguidas en el mismo punto de esta "
            "importación (por ejemplo, porque el servidor se quedó sin memoria), así que no la "
            "reinició por su cuenta.",
            "not_taken_up": "palaia no pudo retomar esta importación al arrancar: {reason}. "
            "Solución: iníciala de nuevo; continúa donde se quedó.",
            "session_name": "una importación desde una app de IA conectada",
            "told_ready": "Importación lista para revisar",
            "told_ready_body": "palaia ha leído {name}. Todavía no se ha importado nada: échale "
            "un vistazo y decide.",
            "told_done": "Importación terminada",
            "told_done_body": "{name} en la memoria «{memory}»: nuevas: {created}, ya presentes: "
            "{known}.",
            "told_done_left_body": "{name} en la memoria «{memory}»: nuevas: {created}, ya "
            "presentes: {known}, no importadas: {left}. La página de importación explica por "
            "qué.",
            "told_stopped": "Importación detenida",
            "told_stopped_body": "La importación de {name} en la memoria «{memory}» se detuvo: "
            "{reason} Lo ya importado se conserva.",
            "told_stopped_plain_body": "La importación de {name} en la memoria «{memory}» se "
            "detuvo. Lo ya importado se conserva. La página de importación explica por qué.",
            "disk_short": "No hay suficiente espacio libre en disco en el servidor de palaia "
            "para esta importación: necesita unos {needed}, hay {free} libres{held}. "
            "Solución: libera espacio en el servidor (o dale un disco más grande) y vuelve a "
            "intentarlo.",
            "disk_held": " ({others} de ellos están reservados para otras importaciones en curso)",
            "name_clash": "El archivo {path!r} y una carpeta con el mismo nombre están en esta "
            "importación. Solución: deja fuera uno de los dos o renómbralo y envía el lote "
            "otra vez.",
        },
        "fr": {
            "no_live": "Ce palaia ne peut pas lire depuis des services connectés. Solution : "
            "importe plutôt un fichier d'export.",
            "key_gone": "palaia n'a plus la clé d'accès que tu as saisie pour cet import. "
            "Solution : saisis-la à nouveau, puis vérifie encore une fois.",
            "no_key_needed": "Cet import n'a plus besoin de clé d'accès, ou n'en a jamais eu "
            "besoin. Solution : continue sans clé.",
            "not_fetched": "palaia n'a encore rien lu dans le service. Solution : vérifie d'abord, "
            "puis importe.",
            "source_locked_live": "Cet import lit depuis un service connecté, sa source ne peut "
            "donc pas changer. Solution : démarre un nouvel import.",
            "live_too_big": "Le service contient plus que ce qu'un import accepte ({count} "
            "fichiers ou {limit}). Solution : importe-le depuis des fichiers d'export, en "
            "plusieurs parties.",
            "list_failed": "palaia n'a pas pu lister ses tâches d'import dans {root} "
            "({reason}), les imports en cours ne reprennent donc pas. Solution : "
            "vérifie le disque et les droits du dossier, puis redémarre palaia.",
            "set_aside": "palaia a mis de côté la tâche d'import dans {folder} : {reason}",
            "no_job": "Il n'y a pas de tâche d'import {job_id!r}. Solution : liste les tâches "
            "de la mémoire et utilise l'un de leurs identifiants.",
            "empty_upload": "Le téléversement est vide. Solution : choisis à nouveau le "
            "fichier d'export.",
            "file_too_big": "Le fichier fait {size}, au-delà de la limite de {limit} pour un "
            "import. Solution : découpe l'export en plusieurs fichiers et importe-les l'un "
            "après l'autre ; les fichiers déjà importés sont ignorés.",
            "no_more_upload": "La tâche d'import {job_id} n'accepte plus de données de "
            "téléversement.",
            "chunk_too_big": "Un morceau peut faire au plus {mb} Mo.",
            "wrong_offset": "Le téléversement en est à l'octet {received}, pas {offset}. "
            "Solution : envoie le morceau suivant à partir de l'octet {received}.",
            "past_size": "Le morceau dépasse la taille annoncée de {size} octets.",
            "no_more_files": "La tâche d'import {job_id} n'accepte plus de fichiers (état : "
            "{state}). Solution : ouvre une nouvelle session d'import pour d'autres fichiers.",
            "already_written": "La tâche d'import {job_id} a déjà écrit des notes dans la "
            "mémoire, ses fichiers ne peuvent donc plus changer. Solution : relance-la pour la "
            "terminer (elle reprend là où elle s'est arrêtée), puis ouvre une nouvelle session "
            "d'import pour les autres fichiers.",
            "too_many_files": "Cette session d'import contiendrait plus de {count} fichiers. "
            "Solution : applique cette session, puis ouvres-en une nouvelle pour le reste.",
            "session_too_big": "Cette session d'import contiendrait plus de {limit}. "
            "Solution : applique cette session, puis ouvres-en une nouvelle pour le reste.",
            "upload_incomplete": "Le téléversement n'est pas complet ({received} octets sur "
            "{size}). Solution : envoie d'abord le reste.",
            "upload_incomplete_resume": "Le téléversement n'est pas complet ({received} octets "
            "sur {size}). Solution : envoie d'abord le reste ; l'import reprend là où il "
            "s'était arrêté.",
            "upload_gone": "Le fichier téléversé n'est plus sur le serveur palaia. Solution : "
            "démarre un nouvel import et téléverse à nouveau le fichier.",
            "preview_running": "Un aperçu de cet import est en cours. Solution : annule "
            "l'import une fois l'aperçu terminé.",
            "cannot_cancel_running": "Un import en cours ne peut pas être annulé ; il "
            "s'arrête tout seul à la fin, et ce qu'il a écrit peut être supprimé ensuite.",
            "source_locked_unpacked": "Le téléversement est déjà décompressé, sa source ne "
            "peut donc plus changer. Solution : démarre un nouvel import avec la source "
            "choisie.",
            "memory_locked_written": "Cet import a déjà écrit des notes dans sa mémoire. "
            "Solution : termine-le, puis lances-en un autre pour l'autre mémoire.",
            "source_locked_written": "Cet import a déjà écrit des notes dans la mémoire, sa "
            "source ne peut donc plus changer. Solution : relance-le avec sa source pour le "
            "terminer, puis ouvre un nouvel import pour l'autre source.",
            "no_files_yet": "Cette session d'import n'a pas encore de fichiers. Solution : "
            "envoie d'abord les fichiers de l'export.",
            "already_running": "Cet import est déjà en cours. palaia te prévient quand il est "
            "terminé.",
            "being_checked": "Cet import est encore en cours de vérification. Solution : attends "
            "qu'elle soit terminée, puis importe.",
            "already_done": "Cet import est déjà terminé. Solution : lance un nouvel import pour "
            "en ajouter.",
            "was_cancelled": "Cet import a été annulé. Solution : lance un nouvel import.",
            "memory_gone": "La mémoire « {memory} » de cet import n'existe plus. Solution : "
            "lance un nouvel import dans une autre mémoire.",
            "memory_importing": "Un import est encore en cours dans la mémoire « {memory} », "
            "elle ne peut donc pas être fermée maintenant. Solution : attends la fin de "
            "l'import, puis ferme-la.",
            "memory_checking": "palaia vérifie encore un import dans la mémoire « {memory} », "
            "elle ne peut donc pas être fermée maintenant. Solution : réessaie dans un instant.",
            "memory_closing": "La mémoire « {memory} » est en cours de fermeture. Solution : "
            "importe dans une autre mémoire.",
            "stalled": "palaia s'est arrêté {count} fois de suite au même endroit de cet import "
            "(par exemple parce que le serveur manquait de mémoire vive) et ne l'a donc pas "
            "relancé de lui-même.",
            "not_taken_up": "palaia n'a pas pu reprendre cet import à son démarrage : {reason}. "
            "Solution : relance-le ; il reprend là où il s'est arrêté.",
            "session_name": "un import depuis une app d'IA connectée",
            "told_ready": "Import prêt à vérifier",
            "told_ready_body": "palaia a lu {name}. Rien n'est encore importé : regarde et décide.",
            "told_done": "Import terminé",
            "told_done_body": "{name} dans la mémoire « {memory} » : nouveaux : {created}, déjà "
            "présents : {known}.",
            "told_done_left_body": "{name} dans la mémoire « {memory} » : nouveaux : {created}, "
            "déjà présents : {known}, non importés : {left}. La page d'import explique "
            "pourquoi.",
            "told_stopped": "Import arrêté",
            "told_stopped_body": "L'import de {name} dans la mémoire « {memory} » s'est arrêté : "
            "{reason} Ce qui est déjà importé reste.",
            "told_stopped_plain_body": "L'import de {name} dans la mémoire « {memory} » s'est "
            "arrêté. Ce qui est déjà importé reste. La page d'import explique pourquoi.",
            "disk_short": "Il n'y a pas assez d'espace disque libre sur le serveur palaia pour "
            "cet import : il lui faut environ {needed}, {free} sont libres{held}. Solution : "
            "libère de l'espace sur le serveur (ou donne-lui un disque plus grand), puis "
            "réessaie.",
            "disk_held": " ({others} d'entre eux sont réservés à d'autres imports en cours)",
            "name_clash": "Le fichier {path!r} et un dossier du même nom sont tous deux dans "
            "cet import. Solution : laisse l'un des deux de côté ou renomme-le, puis renvoie "
            "le lot.",
        },
        "it": {
            "no_live": "Questo palaia non può leggere da servizi collegati. Soluzione: importa "
            "invece un file di esportazione.",
            "key_gone": "palaia non ha più la chiave di accesso che hai inserito per questa "
            "importazione. Soluzione: inseriscila di nuovo, poi controlla ancora una volta.",
            "no_key_needed": "Questa importazione non ha più bisogno di una chiave di accesso, o "
            "non ne ha mai avuto bisogno. Soluzione: continua senza.",
            "not_fetched": "palaia non ha ancora letto nulla dal servizio. Soluzione: prima "
            "controlla, poi importa.",
            "source_locked_live": "Questa importazione legge da un servizio collegato, quindi la "
            "sua origine non può cambiare. Soluzione: avvia una nuova importazione.",
            "live_too_big": "Il servizio contiene più di quanto accetta un'importazione ({count} "
            "file o {limit}). Soluzione: importalo da file di esportazione, in più parti.",
            "list_failed": "palaia non ha potuto elencare i suoi processi di "
            "importazione in {root} ({reason}), quindi le importazioni in corso non "
            "proseguono. Soluzione: controlla il disco e i permessi della cartella, "
            "poi riavvia palaia.",
            "set_aside": "palaia ha messo da parte il processo di importazione in "
            "{folder}: {reason}",
            "no_job": "Non esiste nessun processo di importazione {job_id!r}. Soluzione: "
            "elenca i processi della memoria e usa uno dei loro id.",
            "empty_upload": "Il caricamento è vuoto. Soluzione: scegli di nuovo il file di "
            "esportazione.",
            "file_too_big": "Il file è di {size}, oltre il limite di {limit} per una "
            "importazione. Soluzione: dividi l'esportazione in più file e importali uno dopo "
            "l'altro; i file già importati vengono saltati.",
            "no_more_upload": "Il processo di importazione {job_id} non accetta più dati di "
            "caricamento.",
            "chunk_too_big": "Un blocco può contenere al massimo {mb} MB.",
            "wrong_offset": "Il caricamento è al byte {received}, non a {offset}. Soluzione: "
            "invia il blocco successivo dal byte {received}.",
            "past_size": "Il blocco supera la dimensione annunciata di {size} byte.",
            "no_more_files": "Il processo di importazione {job_id} non accetta più file "
            "(stato: {state}). Soluzione: apri una nuova sessione di importazione per altri "
            "file.",
            "already_written": "Il processo di importazione {job_id} ha già scritto note nella "
            "memoria, quindi i suoi file non possono più cambiare. Soluzione: riavvialo per "
            "completarlo (riprende da dove si era fermato), poi apri una nuova sessione di "
            "importazione per gli altri file.",
            "too_many_files": "Questa sessione di importazione conterrebbe più di {count} "
            "file. Soluzione: applica questa sessione, poi aprine una nuova per il resto.",
            "session_too_big": "Questa sessione di importazione conterrebbe più di {limit}. "
            "Soluzione: applica questa sessione, poi aprine una nuova per il resto.",
            "upload_incomplete": "Il caricamento non è completo ({received} di {size} byte). "
            "Soluzione: invia prima il resto.",
            "upload_incomplete_resume": "Il caricamento non è completo ({received} di {size} "
            "byte). Soluzione: invia prima il resto; l'importazione riprende da dove si era "
            "fermata.",
            "upload_gone": "Il file caricato non è più sul server palaia. Soluzione: avvia una "
            "nuova importazione e carica di nuovo il file.",
            "preview_running": "È in corso un'anteprima di questa importazione. Soluzione: "
            "annulla l'importazione quando l'anteprima è finita.",
            "cannot_cancel_running": "Un'importazione in corso non si può annullare; si ferma "
            "da sola quando ha finito, e ciò che ha scritto si può eliminare dopo.",
            "source_locked_unpacked": "Il caricamento è già decompresso, quindi la sua origine "
            "non può più cambiare. Soluzione: avvia una nuova importazione con l'origine "
            "scelta.",
            "memory_locked_written": "Questa importazione ha già scritto note nella sua "
            "memoria. Soluzione: completala, poi avviane un'altra per l'altra memoria.",
            "source_locked_written": "Questa importazione ha già scritto note nella memoria, "
            "quindi la sua origine non può più cambiare. Soluzione: riavviala con la sua "
            "origine per completarla, poi apri una nuova importazione per l'altra origine.",
            "no_files_yet": "Questa sessione di importazione non ha ancora file. Soluzione: "
            "invia prima i file dell'esportazione.",
            "already_running": "Questa importazione è già in corso. palaia ti avvisa quando è "
            "finita.",
            "being_checked": "Questa importazione è ancora in fase di controllo. Soluzione: "
            "aspetta che finisca, poi importa.",
            "already_done": "Questa importazione è già finita. Soluzione: avvia una nuova "
            "importazione per portare altro.",
            "was_cancelled": "Questa importazione è stata annullata. Soluzione: avvia una nuova "
            "importazione.",
            "memory_gone": "La memoria «{memory}» di questa importazione non esiste più. "
            "Soluzione: avvia una nuova importazione in un'altra memoria.",
            "memory_importing": "C'è ancora un'importazione in corso nella memoria «{memory}», "
            "quindi ora non si può chiudere. Soluzione: aspetta che finisca, poi chiudila.",
            "memory_checking": "palaia sta ancora controllando un'importazione nella memoria "
            "«{memory}», quindi ora non si può chiudere. Soluzione: riprova tra un momento.",
            "memory_closing": "La memoria «{memory}» è in fase di chiusura. Soluzione: importa "
            "in un'altra memoria.",
            "stalled": "palaia si è fermato {count} volte di fila nello stesso punto di questa "
            "importazione (per esempio perché il server ha esaurito la memoria RAM), quindi "
            "non l'ha riavviata da solo.",
            "not_taken_up": "palaia non è riuscito a riprendere questa importazione all'avvio: "
            "{reason}. Soluzione: avviala di nuovo; continua da dove si è fermata.",
            "session_name": "un'importazione da un'app di AI collegata",
            "told_ready": "Importazione pronta da controllare",
            "told_ready_body": "palaia ha letto {name}. Non è ancora stato importato nulla: dai "
            "un'occhiata e decidi.",
            "told_done": "Importazione finita",
            "told_done_body": "{name} nella memoria «{memory}»: nuove: {created}, già presenti: "
            "{known}.",
            "told_done_left_body": "{name} nella memoria «{memory}»: nuove: {created}, già "
            "presenti: {known}, non importate: {left}. La pagina di importazione spiega perché.",
            "told_stopped": "Importazione interrotta",
            "told_stopped_body": "L'importazione di {name} nella memoria «{memory}» si è "
            "interrotta: {reason} Ciò che è già importato resta.",
            "told_stopped_plain_body": "L'importazione di {name} nella memoria «{memory}» si è "
            "interrotta. Ciò che è già importato resta. La pagina di importazione spiega "
            "perché.",
            "disk_short": "Non c'è abbastanza spazio libero sul server palaia per questa "
            "importazione: servono circa {needed}, ne sono liberi {free}{held}. Soluzione: "
            "libera spazio sul server (o dagli un disco più grande) e riprova.",
            "disk_held": " ({others} di questi sono riservati ad altre importazioni in corso)",
            "name_clash": "Il file {path!r} e una cartella con lo stesso nome sono entrambi in "
            "questa importazione. Soluzione: lascia fuori uno dei due o rinominalo, poi invia "
            "di nuovo il blocco.",
        },
    },
)


logger = logging.getLogger("palaia_hub.importers.jobs")

JobState = Literal["open", "previewing", "queued", "running", "done", "failed", "cancelled"]
Transport = Literal["upload", "session", "live"]

#: States in which a job takes files and can be previewed or started.
OPEN_STATES: frozenset[str] = frozenset({"open", "failed"})
#: States that end a job.
FINAL_STATES: frozenset[str] = frozenset({"done", "cancelled"})

#: The jobs' folder under the hub's home (its data volume).
IMPORT_JOBS_RELATIVE_PATH = "import-jobs"

#: The dashboard page a notification about an import opens.
IMPORT_PAGE = "/memories/import"

#: An import nobody touched for this long is cancelled, its files removed.
ABANDONED_AFTER = timedelta(days=14)
#: How long closing a memory waits for a preview that cannot be stopped.
CLOSE_WAIT_SECONDS = 20.0

#: Disk space kept free beyond what an import needs.
DISK_MARGIN_BYTES = 256 * 1024 * 1024
#: An apply writes the notes and git stores them again: about twice what
#: is staged (Markdown is a little larger than the source text, git packs).
APPLY_SPACE_FACTOR = 2
#: A preview and an apply first spill the mapped notes to the job's
#: ``work/`` folder: about as much as is staged.
SPILL_SPACE_FACTOR = 1
#: What a run of the staged files writes, per staged byte (spill and apply).
_RUN_FACTOR = SPILL_SPACE_FACTOR + APPLY_SPACE_FACTOR
#: An upload claims the space for its rest while chunks arrive; the claim
#: lapses when none arrived for this long (the page was closed), so an
#: upload nobody continues holds no space (the next chunk claims it again).
UPLOAD_CLAIM_SECONDS = 15 * 60
#: Hub stops during a job's apply, in a row at the same point of the job
#: (no batch recorded in between), after which the job is not resumed.
MAX_STALLED_RESTARTS = 2
#: Dashboard chunks are at most this large (below the packaged nginx's
#: ``client_max_body_size`` of 16 MB).
MAX_CHUNK_BYTES = 8 * 1024 * 1024

_UPLOAD = "upload.part"
_FILES = "files"
#: What a service answered so far (:mod:`.live_answers`).
_ANSWERS = "answers"
_STAGED_SKIPPED = "staged-skipped.json"
_UNTIMED = "staged-untimed.json"
_ITEMS = "items.jsonl"
_PENDING = "pending.json"
_PREVIEW = "preview.json"
_REPORT = "report.json"
_WORK = "work"
_JOB = "job.json"
_INCOMING = "incoming"
_BATCH = "batch.json"


class ImportJobError(ValueError):
    """A request a job cannot take in its state, or input it refuses; the
    message says what to do."""


class UnknownImportJobError(LookupError):
    """No import job has this id."""


class InsufficientDiskError(ImportJobError):
    """The data volume has too little free space for the import."""


#: Reports the end of a job to the user: ``(title, body, link)``, said in the
#: language of whoever reads it, and the dashboard page that shows the job.
Notify = Callable[[Text, Text, str], object]


async def _to_end[T](work: Awaitable[T]) -> T:
    """Await ``work`` to its end even when the caller is cancelled (the
    cancellation is raised once it ended): a change of a job or a write to
    its folder never stops half-way, and a thread is never left writing
    after its lock was released."""
    task = asyncio.ensure_future(work)
    cancelled = False
    while not task.done():
        try:
            await asyncio.wait({task})
        except asyncio.CancelledError:
            cancelled = True
    if cancelled:
        raise asyncio.CancelledError
    return task.result()


@dataclass
class ImportJob:
    """One import job, as stored in ``job.json`` and shown to the user."""

    id: str
    vault: str
    source: str
    transport: Transport
    origin: str
    state: JobState = "open"
    exported_at: str | None = None
    destination: Destination | None = None
    options: dict[str, str] = field(default_factory=dict)
    #: The user's answer to "should consolidation run on these notes"
    #: (issue #782 item 5, SPEC-702): ``off``, ``suggest`` or ``auto``;
    #: ``None`` leaves it to the memory's own setting.
    consolidation: str | None = None
    #: Which memory ``vault`` names (:meth:`~palaia_hub.vault.VaultEngine.identity`):
    #: one created later under the same name is another. Empty: not known.
    memory_id: str = ""
    created_at: str = ""
    updated_at: str = ""
    #: A live import (issue #1301): the key of the outside server it reads,
    #: or the address of the service whose HTTP API it reads. Never the
    #: access key, which only :attr:`ImportJobManager.access_keys` holds.
    server: str = ""
    #: Whether the user entered an access key for it (issue #1306): without
    #: the key, the service is not read as if none were needed.
    keyed: bool = False
    #: A dashboard upload: its file name and size, and how much arrived.
    upload_name: str = ""
    upload_size: int = 0
    upload_received: int = 0
    #: When the uploaded file last changed, in seconds since the epoch, as
    #: the browser knows it (``File.lastModified``); ``None`` when unknown.
    #: A single uploaded file has this time as its own; a zip's entries
    #: carry theirs.
    upload_modified: float | None = None
    #: Each chunk received, ``[offset, length, CRC-32]``, so a browser that
    #: continues a cut-off upload first checks that the bytes the hub holds
    #: are the ones of the file it is about to send the rest of (issue #921).
    upload_chunks: list[list[int]] = field(default_factory=list)
    #: Files staged (unpacked upload, or session batches) and their bytes.
    staged: bool = False
    staged_files: int = 0
    staged_bytes: int = 0
    #: Whether every file of the upload was staged, for no source in
    #: particular, so its source may still change (issue #922). Uploads
    #: staged before this field (rc16) were unpacked for their source only.
    staged_all: bool = False
    #: The last batch of an import session the job took over: a batch
    #: ``incoming/<n>`` counts only while ``n`` is at most this (see the
    #: module doc).
    batches: int = 0
    #: Progress of the running preview or apply: items decided / total.
    done: int = 0
    total: int = 0
    #: The note a live import read last, while it reads.
    reading: str = ""
    #: The source that was used (``source`` may be ``auto``).
    detected_source: str | None = None
    #: Counts of the last preview and of the apply.
    preview_counts: dict[str, int] | None = None
    #: The memory's last commit when the last finished preview began: while
    #: it still is, that preview says what an apply would do.
    preview_head: str | None = None
    counts: dict[str, int] | None = None
    #: Why it stopped, in English (logs, agents, notifications). Set with
    #: :meth:`fail`.
    error: str | None = None
    #: The same as a :class:`~palaia_hub.i18n.Text` in its stored form, for
    #: the dashboard's language; ``None``: there are only the English words.
    error_text: dict[str, Any] | None = None
    #: When the files match several sources equally well: ``{name, label}``
    #: of each, for the user to pick one (then preview again with it).
    candidates: list[dict[str, str]] | None = None
    #: How often the apply was resumed after the hub stopped.
    resumed: int = 0
    #: Journal entries when the apply was last resumed after the hub
    #: stopped, and how many such resumes in a row found no new entry.
    resume_mark: int | None = None
    stalled_restarts: int = 0
    #: The share of the apply's notes already decided (0 to 1), so an apply
    #: started again budgets the disk space of what is left only.
    applied: float = 0.0
    started_at: str | None = None
    finished_at: str | None = None

    def fail(self, error: str | None, text: Text | None = None) -> None:
        """Keep why the job stopped (``None``: nothing did)."""
        self.error = error
        self.error_text = text.to_json() if text is not None else None

    def error_shown(self) -> str | None:
        """:attr:`error` in the language of the request being served."""
        text = text_from_json(self.error_text)
        return str(text) if text is not None else self.error

    def name_shown(self) -> str | Text:
        """What the job reads, for a sentence about it."""
        return _T.later("session_name") if self.transport == "session" else self.origin

    def to_json(self) -> dict[str, Any]:
        return dataclasses.asdict(self)

    @classmethod
    def from_json(cls, data: dict[str, Any]) -> ImportJob:
        names = {item.name for item in dataclasses.fields(cls)}
        return cls(**{key: value for key, value in data.items() if key in names})


def _now() -> str:
    return datetime.now(UTC).isoformat(timespec="seconds").replace("+00:00", "Z")


def _touched(job: ImportJob) -> datetime:
    """When ``job`` last changed; now when it does not say."""
    try:
        return datetime.fromisoformat(job.updated_at or job.created_at).astimezone(UTC)
    except ValueError:
        return datetime.now(UTC)


def _counts(report: ImportReport) -> dict[str, int]:
    return {
        "created": report.created_count,
        "already_imported": report.already_imported_count,
        "not_written": sum(1 for item in report.items if item.outcome == "skipped"),
        "unmappable": report.unmappable_count,
        "total": report.total_count,
    }


def _size(count: int) -> str:
    gib = 1024 * 1024 * 1024
    if count >= gib:
        return f"{count / gib:.1f} GB"
    return f"{count / (1024 * 1024):.0f} MB"


class _Journal:
    """The apply's :class:`~.runner.ImportJournal`, in the job's folder."""

    def __init__(self, folder: Path) -> None:
        self._items = folder / _ITEMS
        self._pending = folder / _PENDING

    def recorded(self) -> list[ImportedItem]:
        if not self._items.exists():
            return []
        items: list[ImportedItem] = []
        with self._items.open(encoding="utf-8") as handle:
            for line in handle:
                try:
                    items.append(ImportedItem(**json.loads(line)))
                except (ValueError, TypeError):
                    # A line cut by a power loss: everything after it is
                    # decided again (idempotently).
                    break
        return items

    def pending(self) -> frozenset[str]:
        try:
            return frozenset(json.loads(self._pending.read_text(encoding="utf-8")))
        except (OSError, ValueError):
            return frozenset()

    async def begin(self, permalinks: Sequence[str]) -> None:
        await asyncio.to_thread(_write_json, self._pending, list(permalinks))

    async def commit(self, items: Sequence[ImportedItem]) -> None:
        def run() -> None:
            with self._items.open("a", encoding="utf-8") as handle:
                for item in items:
                    handle.write(json.dumps(dataclasses.asdict(item)) + "\n")
                handle.flush()
                os.fsync(handle.fileno())
            self._pending.unlink(missing_ok=True)

        await asyncio.to_thread(run)


def _write_json(path: Path, payload: Any) -> None:
    """Write ``payload`` to ``path`` atomically and durably (SPEC-707)."""
    write_file(path, json.dumps(payload).encode("utf-8"), what=f"the import record {path.name}")


def _read_json(path: Path, what: str, fix: str | None = None) -> Any:
    """The JSON in ``path``; ``None`` only when the file is missing.

    A read error is :class:`~palaia_hub.state.StateUnreadable`, never
    "empty" (#999); content palaia did not write is
    :class:`~palaia_hub.state.StateDamaged`.
    """
    data = read_bytes(path, what)
    if data is None:
        return None
    try:
        return json.loads(data.decode("utf-8"))
    except UnicodeDecodeError as exc:
        raise StateDamaged(path, what, f"it is not valid UTF-8 text ({exc.reason})", fix) from exc
    except ValueError as exc:
        raise StateDamaged(path, what, f"it is not valid JSON ({exc})", fix) from exc


#: How a damaged job or batch is fixed.
_JOB_FIX = (
    "Fix: remove that job's folder to drop the import and start it again in "
    "Memories › Import, or restore the folder from a backup."
)


def _matches(value: Any, hint: Any) -> bool:
    """Whether a JSON value fits the type ``hint`` of an :class:`ImportJob` field."""
    origin, args = get_origin(hint), get_args(hint)
    if hint is Any:
        return True
    if origin is Literal:
        return value in args
    if origin in (Union, types.UnionType):
        return any(_matches(value, arg) for arg in args)
    if hint is type(None):
        return value is None
    if origin is dict:
        return isinstance(value, dict) and all(
            _matches(k, args[0]) and _matches(v, args[1]) for k, v in value.items()
        )
    if origin is list:
        return isinstance(value, list) and all(_matches(v, args[0]) for v in value)
    if hint in (int, float):
        return (
            isinstance(value, int | float)
            and not isinstance(value, bool)
            and (hint is float or isinstance(value, int))
        )
    return isinstance(hint, type) and isinstance(value, hint)


def _read_job(path: Path, folder_name: str) -> ImportJob:
    """The job stored in ``path``, checked field by field (#998)."""
    what = "an import job"
    raw = _read_json(path, what, _JOB_FIX)
    if not isinstance(raw, dict):
        raise StateDamaged(path, what, "it is not a JSON object", _JOB_FIX)
    hints = get_type_hints(ImportJob)
    for item in dataclasses.fields(ImportJob):
        if item.name not in raw:
            required = (
                item.default is dataclasses.MISSING and item.default_factory is dataclasses.MISSING
            )
            if required:
                raise StateDamaged(path, what, f"it has no {item.name!r}", _JOB_FIX)
            continue
        if not _matches(raw[item.name], hints[item.name]):
            raise StateDamaged(path, what, f"its {item.name!r} is not valid", _JOB_FIX)
    if raw["id"] != folder_name:
        raise StateDamaged(path, what, "it names another job than its folder", _JOB_FIX)
    return ImportJob.from_json(raw)


class AccessKeys(Protocol):
    """Keeps the access keys of live imports (the hub's secret store)."""

    def put(self, name: str, value: str) -> object: ...

    def get(self, name: str) -> str | None: ...

    def delete(self, name: str) -> object: ...


def _key_name(job: ImportJob) -> str:
    return f"import-{job.id}"


class ImportJobManager:
    """Every import job of one hub: create, stage, preview, apply, resume.

    ``engine_for`` opens a memory by name (an unknown one raises a
    ``LookupError``); ``notify`` reports a job's end to the user (the
    dashboard's notification center), with the page that shows the job. One
    apply runs at a time; previews run next to it (they write nothing).
    """

    def __init__(
        self,
        root: Path,
        engine_for: EngineFor,
        *,
        notify: Notify | None = None,
        limits: ImportLimits = JOB_LIMITS,
        batch_size: int = BATCH_SIZE,
        free_bytes: Callable[[Path], int] | None = None,
    ) -> None:
        self.root = Path(root)
        self._engine_for = engine_for
        self._notify = notify
        #: Called with a job whose apply just ended ``done`` (SPEC-702: the
        #: consolidation run after an import). Set by the hub's assembly.
        self.on_done: Callable[[ImportJob], None] | None = None
        #: Opens a connection to an outside server for a live import (issue
        #: #1301). Set by the hub's assembly; without it there are none.
        self.connect: Connect | None = None
        #: Where the access key of a live import is kept until everything
        #: is read or the import is cancelled. Set by the hub's assembly.
        self.access_keys: AccessKeys | None = None
        self.limits = limits
        self.batch_size = batch_size
        self._free_bytes = free_bytes or (lambda path: shutil.disk_usage(path).free)
        self._jobs: dict[str, ImportJob] = {}
        #: Each job's last published state: what :meth:`_save` stored, or
        #: the rest :meth:`_rest` put it at when that could not be stored.
        #: A change that fails puts the job back to it (``job.json`` may
        #: still hold an earlier state, the one the hub's next start reads).
        self._published: dict[str, ImportJob] = {}
        #: One lock per job: changes from outside run one at a time.
        self._locks: dict[str, asyncio.Lock] = {}
        self._tasks: dict[str, asyncio.Task[None]] = {}
        self._apply_lock = asyncio.Lock()
        self._loaded = False
        #: Job id -> (disk bytes it is still about to write, when the claim
        #: lapses or ``None``), see the module doc; staging runs in worker
        #: threads, hence the lock.
        self._claims: dict[str, tuple[int, float | None]] = {}
        self._claims_lock = threading.Lock()
        #: Memories being closed: no import into them starts.
        self._closing: set[str] = set()

    # ------------------------------------------------------------ lifecycle

    async def start(self) -> None:
        """Load the stored jobs and resume the ones the hub stopped in.

        Each job is taken up on its own: one that fails here (its folder
        cannot be read or cleaned up) is logged and put at rest, and the
        hub starts with the others."""
        self._load()
        for job in list(self._jobs.values()):
            try:
                await self._take_up(job)
            except Exception as exc:  # noqa: BLE001 - one job never stops the hub
                logger.exception(
                    "could not take up import job %s at the hub's start; starting without it",
                    job.id,
                )
                if job.state in ("previewing", "queued", "running") and job.id not in self._tasks:
                    # No worker runs for it: at rest, for the user to start again.
                    job.state = "open" if job.state == "previewing" else "failed"
                    text = _T.later("not_taken_up", reason=exc)
                    job.fail(text.render("en"), text)
                    self._rest(job)
        await self.clean_up()

    async def _take_up(self, job: ImportJob) -> None:
        """What the hub's start does for ``job`` (see :meth:`start`)."""
        if job.state in FINAL_STATES or job.staged:
            # The hub stopped between storing that and removing the key, or
            # could not remove it then.
            self._forget_key(job)
        if job.state in FINAL_STATES:
            # The hub stopped between storing the end and removing the
            # staged files: they only take room.
            await self._drop_leftovers(job)
            return
        # A batch the job took over is moved in, one it never took goes.
        await asyncio.to_thread(self._settle, job)
        if job.state == "previewing":
            # A preview writes nothing: it is simply asked for again.
            job.state = "open"
            self._rest(job)
        elif job.state in ("queued", "running"):
            if job.state == "running" and self._stalled(job):
                return
            job.state = "queued"
            job.done = job.total = 0
            # Not stored (a full disk): the job still resumes, and its
            # worker ends it as failed if the disk is still full.
            self._rest(job)
            logger.info("resuming import job %s into %r", job.id, job.vault)
            self._spawn(job, dry_run=False)

    def _stalled(self, job: ImportJob) -> bool:
        """Count a restart of the hub during ``job``'s apply; end the job as
        failed when the hub stopped in it :data:`MAX_STALLED_RESTARTS` times
        in a row without a batch recorded in between (it would be started
        into the same stop again and again)."""
        job.resumed += 1
        recorded = len(_Journal(self._folder(job)).recorded())
        job.stalled_restarts = job.stalled_restarts + 1 if job.resume_mark == recorded else 0
        job.resume_mark = recorded
        if job.stalled_restarts < MAX_STALLED_RESTARTS:
            return False
        logger.warning(
            "import job %s into %r stopped the hub %d times without progress; not resumed",
            job.id,
            job.vault,
            job.stalled_restarts + 1,
        )
        job.state = "failed"
        text = _T.later("stalled", count=job.stalled_restarts + 1)
        job.fail(text.render("en"), text)
        job.finished_at = _now()
        self._rest(job)
        self._tell_stopped(job)
        return True

    async def aclose(self) -> None:
        """Stop running work; a stopped apply stays ``queued`` and resumes."""
        tasks = list(self._tasks.values())
        for task in tasks:
            task.cancel()
        for task in tasks:
            with contextlib.suppress(asyncio.CancelledError, Exception):
                await task
        self._tasks.clear()

    def _load(self) -> None:
        """Read the stored jobs; one that is damaged is set aside with a
        plain message, and a jobs folder that cannot be listed starts the
        hub without its imports (#998)."""
        if self._loaded:
            return
        self._loaded = True
        try:
            self.root.mkdir(parents=True, exist_ok=True)
            folders = sorted(self.root.iterdir())
        except OSError as exc:
            self._problem(_T.later("list_failed", root=self.root, reason=exc.strerror or exc))
            return
        for folder in folders:
            try:
                if state_fs.kind_of(folder) != "a folder":
                    continue
                # New versions a stop left aside (nothing writes yet).
                for name in (_JOB, _UNTIMED, _STAGED_SKIPPED, _PENDING, _PREVIEW, _REPORT):
                    state_fs.sweep_staged(folder / name)
                path = folder / _JOB
                if state_fs.kind_of(path) == "missing":
                    continue
                job = _read_job(path, folder.name)
            except (StateError, OSError) as exc:
                self._problem(_T.later("set_aside", folder=folder, reason=exc))
                continue
            self._jobs[job.id] = job
            self._published[job.id] = copy.deepcopy(job)

    def _problem(self, message: str | Text) -> None:
        logger.error("%s", message.render("en") if isinstance(message, Text) else message)
        report_problem(message)

    # ------------------------------------------------------------- queries

    def get(self, job_id: str) -> ImportJob:
        self._load()
        job = self._jobs.get(job_id)
        if job is None:
            raise UnknownImportJobError(_T("no_job", job_id=job_id))
        return job

    def list(self, vault: str | None = None) -> list[ImportJob]:
        """The jobs, newest first; only those of ``vault`` when given."""
        self._load()
        jobs = [job for job in self._jobs.values() if vault is None or job.vault == vault]
        return sorted(jobs, key=lambda job: job.created_at, reverse=True)

    def report(self, job_id: str, kind: Literal["preview", "apply"]) -> dict[str, Any] | None:
        """The full report of the job's last preview or its apply."""
        path = self._folder(self.get(job_id)) / (_PREVIEW if kind == "preview" else _REPORT)
        try:
            data: dict[str, Any] = json.loads(path.read_text(encoding="utf-8"))
        except (OSError, ValueError):
            return None
        return data

    def upload_chunks(self, job_id: str) -> tuple[tuple[int, int, int], ...]:
        """Each chunk of the job's upload the hub holds, ``(offset, length,
        CRC-32)``, in order (see :attr:`ImportJob.upload_chunks`)."""
        return tuple(
            (int(offset), int(length), int(crc))
            for offset, length, crc in self.get(job_id).upload_chunks
        )

    async def wait(self, job_id: str, timeout: float) -> ImportJob:
        """The job once its running preview or apply ends, or after ``timeout``."""
        task = self._tasks.get(job_id)
        if task is not None:
            with contextlib.suppress(TimeoutError, asyncio.CancelledError):
                await asyncio.wait_for(asyncio.shield(task), timeout)
        return self.get(job_id)

    # ------------------------------------------------------------- creation

    async def create(
        self,
        *,
        vault: str,
        source: str,
        transport: Transport,
        origin: str,
        exported_at: str | None = None,
        destination: Destination | None = None,
        options: dict[str, str] | None = None,
        consolidation: str | None = None,
        upload_name: str = "",
        upload_size: int = 0,
        upload_modified: float | None = None,
        server: str = "",
        access_key: str = "",
    ) -> ImportJob:
        """A new open job; for an upload, after checking its size against
        the caps and the free disk space."""
        self._load()
        engine = await self._engine_for(vault)  # an unknown memory fails here
        memory_id = await engine.identity() or ""
        self._require_not_closing(vault)
        if source != AUTO:
            get_source(source)  # an unknown source fails here
        if transport == "live":
            self._check_live(source, server, access_key)
            self._check_disk(0)
        if transport == "upload":
            if upload_size <= 0:
                raise ImportJobError(_T("empty_upload"))
            if upload_size > self.limits.max_total_bytes:
                raise ImportLimitError(
                    _T(
                        "file_too_big",
                        size=_size(upload_size),
                        limit=_size(self.limits.max_total_bytes),
                    )
                )
            # The upload, its unpacked files and what a run writes (the zip's
            # real size inside is checked again before it is unpacked).
            self._check_disk(upload_size * (2 + SPILL_SPACE_FACTOR + APPLY_SPACE_FACTOR))
        job = ImportJob(
            id=secrets.token_hex(8),
            vault=vault,
            source=source,
            transport=transport,
            origin=origin,
            exported_at=exported_at,
            destination=destination,
            options=dict(options or {}),
            consolidation=consolidation,
            memory_id=memory_id,
            created_at=_now(),
            upload_name=upload_name,
            upload_size=upload_size,
            upload_modified=upload_modified,
            server=server,
            keyed=bool(access_key),
        )
        folder = self._folder(job)
        (folder / _FILES).mkdir(parents=True)
        try:
            # The job before its key: a stop in between leaves no key that
            # belongs to no job.
            self._save(job)
            if access_key and self.access_keys is not None:
                self.access_keys.put(_key_name(job), access_key)
        except BaseException:
            # Never shown: nothing of it stays.
            self._published.pop(job.id, None)
            shutil.rmtree(folder, ignore_errors=True)
            if access_key:
                self._forget_key(job)
            raise
        self._jobs[job.id] = job
        if transport == "upload":
            self._claim(job.id, upload_size, lapses=True)
        return job

    # -------------------------------------------------------------- staging

    async def receive_chunk(self, job_id: str, offset: int, data: bytes) -> ImportJob:
        """Append one chunk of a dashboard upload at ``offset``.

        A chunk that starts anywhere but where the upload stands is refused
        (the answer names where it stands, so the browser resumes there); a
        chunk sent again that is already in is acknowledged.
        """
        return await _to_end(self._locked(job_id, self._receive_chunk, offset, data))

    async def _receive_chunk(self, job_id: str, offset: int, data: bytes) -> ImportJob:
        job = self.get(job_id)
        if job.transport != "upload" or job.state not in OPEN_STATES or job.staged:
            raise ImportJobError(_T("no_more_upload", job_id=job_id))
        if len(data) > MAX_CHUNK_BYTES:
            raise ImportJobError(_T("chunk_too_big", mb=MAX_CHUNK_BYTES // (1024 * 1024)))
        if offset + len(data) <= job.upload_received:
            return job
        if offset != job.upload_received:
            raise ImportJobError(_T("wrong_offset", received=job.upload_received, offset=offset))
        if offset + len(data) > job.upload_size:
            raise ImportJobError(_T("past_size", size=job.upload_size))
        # The rest of the upload must still fit (the disk may have filled
        # from elsewhere since the job was created).
        self._check_disk(job.upload_size - offset, job)
        path = self._folder(job) / _UPLOAD

        def append() -> None:
            with path.open("ab") as handle:
                handle.truncate(offset)
                handle.seek(offset)
                handle.write(data)
                handle.flush()
                os.fsync(handle.fileno())

        await asyncio.to_thread(append)
        job.upload_received = offset + len(data)
        job.upload_chunks.append([offset, len(data), zlib.crc32(data)])
        self._save(job)
        self._claim(job.id, job.upload_size - job.upload_received, lapses=True)
        return job

    async def add_files(self, job_id: str, load: LoadResult) -> ImportJob:
        """Stage one batch of an import session (files already checked by
        the batch loader). A file sent again replaces its earlier copy.

        A start that comes while the batch is staged waits for it; a batch
        that comes once the job started is refused."""
        return await _to_end(self._locked(job_id, self._add_files, load))

    async def _add_files(self, job_id: str, load: LoadResult) -> ImportJob:
        job = self.get(job_id)
        if job.transport != "session" or job.state not in OPEN_STATES:
            raise ImportJobError(_T("no_more_files", job_id=job_id, state=job.state))
        if self._has_written(job):
            raise ImportJobError(_T("already_written", job_id=job_id))
        folder = self._folder(job)
        # A batch taken over before is in ``files/`` before this one is
        # weighed against it.
        await asyncio.to_thread(self._settle, job)
        # The session as it would be with this batch: a file sent again
        # replaces its earlier copy, so it counts once (issue #930).
        sizes = await asyncio.to_thread(_staged_sizes, folder / _FILES)
        sizes.update((item.path, item.size) for item in load.items)
        if len(sizes) > self.limits.max_items:
            raise ImportLimitError(_T("too_many_files", count=self.limits.max_items))
        resulting = sum(sizes.values())
        if resulting > self.limits.max_total_bytes:
            raise ImportLimitError(_T("session_too_big", limit=_size(self.limits.max_total_bytes)))
        incoming = sum(item.size for item in load.items)
        # The batch itself, and what a run of the whole session will write.
        self._check_disk(incoming + resulting * _RUN_FACTOR, job)
        number = job.batches + 1
        batch = folder / _INCOMING / str(number)

        def stage() -> tuple[int, int]:
            # Aside first (see the module doc): nothing of the batch is read
            # before the job stored it as taken over.
            state_fs.remove_tree(batch)  # an attempt never taken over
            try:
                return _stage_batch(folder, batch, load)
            except BaseException:
                _discard_batch(batch)
                raise

        job.staged_files, job.staged_bytes = await asyncio.to_thread(stage)
        job.batches = number
        job.staged = True
        job.preview_counts = None
        try:
            self._save(job)
        except BaseException:
            # Not taken over: the batch goes, the job counts what it had.
            await asyncio.to_thread(_discard_batch, batch)
            raise
        try:
            await asyncio.to_thread(self._settle, job)
        except (OSError, StateError):
            # Taken over all the same, its files and records kept: it is
            # moved in before the staged files are read next (that read
            # fails while this does, #999).
            logger.exception("could not move batch %d of import job %s into place", number, job.id)
        return job

    def _stage_upload(self, job: ImportJob) -> None:
        """Unpack a complete upload into ``files/`` (once).

        A zip is unpacked only when the sizes its entries declare fit on
        the disk, and every piece is checked again as it is written; a zip
        that does not fit leaves nothing unpacked behind (the upload stays,
        so the job can be started again once there is room).

        The staging's records are written first, then the job records the
        staged files, and only then does the upload go (a single file is
        moved into ``files/`` before the job records it: the move is
        atomic, and a job that finds no upload but staged files takes them
        as staged). A stop or a failed write anywhere in between therefore
        leaves the upload or complete staged files, never neither.
        """
        if job.staged or job.transport != "upload":
            return
        if job.upload_received < job.upload_size:
            raise ImportJobError(
                _T("upload_incomplete", received=job.upload_received, size=job.upload_size)
            )
        folder = self._folder(job)
        upload = folder / _UPLOAD
        files = folder / _FILES
        if upload.exists():
            self._unpack_upload(job, upload, files)
        elif not any(path.is_file() for path in files.rglob("*")):
            raise ImportJobError(_T("upload_gone"))
        # On stable storage before the job records them and the upload goes
        # (#1000): a power cut after that must not leave them empty.
        state_fs.sync_tree(files)
        state_fs.fsync_dir(folder)
        count = 0
        size = 0
        for path in files.rglob("*"):
            if path.is_file():
                count += 1
                size += path.stat().st_size
        job.staged, job.staged_files, job.staged_bytes = True, count, size
        job.staged_all = True
        self._save(job)
        upload.unlink(missing_ok=True)

    def _unpack_upload(self, job: ImportJob, upload: Path, files: Path) -> None:
        """Stage the upload's files and their records (see :meth:`_stage_upload`).

        Every file is staged, whatever the job's source: the source reads
        what is its own when it runs (:meth:`_load_staged`), so the source
        may still change after a preview (the user's pick when several
        sources fit, issue #922)."""
        folder = self._folder(job)
        skipped: list[SkippedItem] = []
        untimed: list[str] = []
        name = Path(job.upload_name or "upload").name or "upload"
        is_zip = zipfile.is_zipfile(upload)
        if is_zip:

            def budget(declared: int) -> None:
                self._check_disk(declared, job)
                self._claim(job.id, declared)

            def guard(remaining: int) -> None:
                self._check_disk(remaining, job)
                self._claim(job.id, remaining)

            # What an earlier attempt unpacked before it stopped goes first.
            shutil.rmtree(files, ignore_errors=True)
            files.mkdir(parents=True, exist_ok=True)
            try:
                skipped = extract_zip(
                    upload,
                    files,
                    limits=self.limits,
                    budget=budget,
                    guard=guard,
                    untimed=untimed,
                )
            except BaseException:
                # Nothing half-unpacked stays: it would only take room.
                shutil.rmtree(files, ignore_errors=True)
                files.mkdir(parents=True, exist_ok=True)
                raise
            finally:
                self._claim(job.id, 0)
        elif job.upload_modified is None:
            untimed.append(name)
        _write_json(folder / _STAGED_SKIPPED, [dataclasses.asdict(s) for s in skipped])
        _write_json(folder / _UNTIMED, sorted(untimed))
        if not is_zip:
            if job.upload_modified is not None:
                os.utime(upload, (job.upload_modified, job.upload_modified))
            state_fs.publish(upload, files / name)
            state_fs.fsync_dir(files)
            state_fs.fsync_dir(folder)

    def _check_live(self, source: str, server: str, access_key: str) -> None:
        reader = api_readers().get(source)
        if reader is None:
            get_reader(source)  # a source without a live reader fails here
            return
        if access_key and self.access_keys is None:
            raise ImportJobError(_T.later("no_live"))
        problem = address_problem(server)
        if problem is not None:
            raise LiveImportError(problem)
        if reader.key_required and not access_key:
            raise LiveImportError(LIVE_MESSAGES.later("key_missing", tool=get_source(source).label))

    async def set_access_key(self, job_id: str, access_key: str) -> ImportJob:
        """Another access key for a service that is not read yet: the one the
        job has ran out or was refused."""
        return await _to_end(self._locked(job_id, self._set_access_key, access_key))

    async def _set_access_key(self, job_id: str, access_key: str) -> ImportJob:
        job = self.get(job_id)
        self._require_open(job)
        if job.source not in api_readers() or job.staged or self.access_keys is None:
            raise ImportJobError(_T("no_key_needed"))
        if not access_key:
            tool = get_source(job.source).label
            raise LiveImportError(LIVE_MESSAGES.later("key_missing", tool=tool))
        self.access_keys.put(_key_name(job), access_key)
        with self._published_on_failure(job):
            job.keyed = True
            self._save(job)
        return job

    def _forget_key(self, job: ImportJob) -> None:
        """Remove the job's access key: it is needed for reading only. One
        that cannot be removed now goes at the hub's next start."""
        if job.transport != "live" or self.access_keys is None:
            return
        try:
            self.access_keys.delete(_key_name(job))
        except Exception:  # noqa: BLE001 - never fails what the job did
            logger.exception("import job %s: could not remove its access key", job.id)

    @contextlib.asynccontextmanager
    async def _reading(
        self, job: ImportJob, answers: KeptAnswers, progress: Progress
    ) -> AsyncIterator[AsyncIterator[LiveItem]]:
        """What the job's service holds, over a connection that is closed
        when this ends. What it answered before is taken from ``answers``."""
        api = api_readers().get(job.source)
        if api is not None:
            store = self.access_keys
            key = store.get(_key_name(job)) if store is not None else None
            if job.keyed and not key:
                # The hub stopped before it was stored.
                raise ImportJobError(_T.later("key_gone"))
            async with open_service(api, job.server, key or "", name=job.origin) as service:
                service.answers = answers
                yield api.read(service, progress)
            return
        if self.connect is None:
            raise ImportJobError(_T.later("no_live"))
        async with self.connect(job.server) as server:
            server.answers = answers
            yield open_reader(job.source, server).read(server, progress)

    async def _fetch(self, job: ImportJob) -> None:
        """Read everything a live import's server holds into ``files/`` (once).

        All or nothing: a fetch that stops on the way leaves the job without
        staged files. When the access ran out, the connection failed or the
        hub stopped, the next run goes on with the answers the service gave
        until then (:mod:`.live_answers`), else it reads from the start
        again. The job counts as staged only once every file and record is on
        stable storage. A cancel stops it between two writes: each one runs
        to its end first.
        """
        if job.staged or job.transport != "live":
            return
        folder = self._folder(job)
        files = folder / _FILES
        await _to_end(asyncio.to_thread(state_fs.remove_tree, files))
        await _to_end(asyncio.to_thread(state_fs.ensure_dir, files))
        skipped: list[SkippedItem] = []
        untimed: list[str] = []
        sizes: dict[str, int] = {}
        total = 0

        async def progress(done: int, total: int) -> None:
            job.done, job.total = done, total
            await _to_end(asyncio.to_thread(self._save, job))

        def stage(item: SourceItem) -> None:
            target = files / item.path
            state_fs.ensure_dir(target.parent)
            stamp = item.mtime.timestamp() if item.mtime is not None else None
            with item.open() as source:
                sizes[item.path] = state_fs.write_new_from(target, source, mtime=stamp)

        async def staged(items: AsyncIterator[LiveItem]) -> None:
            nonlocal total
            async for live in items:
                name = PurePosixPath(live.path)
                if name.suffix == ".md":  # other files are the service's records, by number
                    job.reading = name.stem
                if live.content is None:
                    skipped.append(SkippedItem(live.path, live.reason))
                    continue
                item = make_item(live.path, live.content, live.mtime, limits=self.limits)
                if isinstance(item, SkippedItem):
                    if live.required:
                        raise LiveImportError(
                            LIVE_MESSAGES.later("cannot_take", name=job.origin, reason=item.reason)
                        )
                    skipped.append(item)
                    continue
                if item.path in sizes:
                    skipped.append(SkippedItem(item.path, "listed twice under this path"))
                    continue
                total += item.size
                if len(sizes) >= self.limits.max_items or total > self.limits.max_total_bytes:
                    raise ImportLimitError(
                        _T.later(
                            "live_too_big",
                            count=self.limits.max_items,
                            limit=_size(self.limits.max_total_bytes),
                        )
                    )
                self._check_disk(item.size, job)
                await _to_end(asyncio.to_thread(stage, item))
                if item.mtime is None:
                    untimed.append(item.path)

        answers = KeptAnswers(folder / _ANSWERS, lambda size: self._check_disk(size, job))
        await answers.open()
        async with self._reading(job, answers, progress) as items:
            try:
                await staged(items)
            except Exception as exc:
                await answers.ended(exc)
                raise

        def record() -> None:
            _write_json(folder / _STAGED_SKIPPED, [dataclasses.asdict(s) for s in skipped])
            _write_json(folder / _UNTIMED, sorted(untimed))
            state_fs.sync_tree(files)
            state_fs.fsync_dir(folder)

        await _to_end(asyncio.to_thread(record))
        job.staged, job.staged_files, job.staged_bytes = True, len(sizes), total
        job.done = job.total = 0
        job.reading = ""
        if job.source in api_readers() and job.exported_at is None:
            # What had expired by then is told by the day it was read.
            job.exported_at = _now()[:10]
        self._save(job)
        self._forget_key(job)
        await _to_end(answers.remove())

    # ---------------------------------------------------------- run control

    async def preview(
        self, job_id: str, *, source: str | None = None, vault: str | None = None
    ) -> ImportJob:
        """Start a dry run of the whole staged set (in the background);
        ``source`` and ``vault`` replace the job's source and memory first."""
        return await _to_end(self._locked(job_id, self._preview, source, vault))

    async def _preview(self, job_id: str, source: str | None, vault: str | None) -> ImportJob:
        job = self.get(job_id)
        self._require_open(job)
        memory_id = job.memory_id
        if vault is not None and vault != job.vault:
            engine = await self._engine_for(vault)  # an unknown memory fails here
            memory_id = await engine.identity() or ""
            if self._has_written(job):
                raise ImportJobError(_T("memory_locked_written"))
        self._require_not_closing(vault or job.vault)
        with self._published_on_failure(job):
            self._set_source(job, source)
            if vault is not None and vault != job.vault:
                job.vault, job.memory_id = vault, memory_id
                job.preview_counts = None
            self._require_files(job)
            job.state = "previewing"
            job.fail(None)
            job.candidates = None
            job.done = job.total = 0
            job.reading = ""
            self._save(job)
        self._spawn(job, dry_run=True)
        return job

    async def start_apply(
        self, job_id: str, *, source: str | None = None, consolidation: str | None = None
    ) -> ImportJob:
        """Queue the job's apply; it runs in the background and survives a
        hub restart. The job's files and source are frozen from here on."""
        return await _to_end(self._locked(job_id, self._start_apply, source, consolidation))

    async def _start_apply(
        self, job_id: str, source: str | None, consolidation: str | None
    ) -> ImportJob:
        job = self.get(job_id)
        self._require_open(job)
        with self._published_on_failure(job):
            self._check_source(job, source)
            self._require_files(job)
            self._require_fetched(job)
            if job.transport == "upload":
                await asyncio.to_thread(self._stage_upload, job)
            self._require_not_closing(job.vault)
            need = self._run_need(job, dry_run=False)
            self._check_disk(need, job)
            # Taken over only now: a start refused on the way (a full disk)
            # leaves the job with the source it had (issue #967).
            self._set_source(job, source)
            if consolidation is not None:
                job.consolidation = consolidation
            job.state = "queued"
            job.done = job.total = 0
            job.fail(None)
            self._save(job)
        self._claim(job.id, need)
        self._spawn(job, dry_run=False)
        return job

    async def cancel(self, job_id: str) -> ImportJob:
        """Cancel a job and drop its staged files and access key: one that
        is not running, or one still reading a service (that is stopped).

        Notes an apply wrote stay in the memory (they are ordinary notes,
        and deleting is the user's call)."""
        return await _to_end(self._locked(job_id, self._cancel))

    async def _cancel(self, job_id: str) -> ImportJob:
        job = self.get(job_id)
        if job.state == "previewing" and job.transport == "live" and not job.staged:
            await self._stop_reading(job)
        if job.state == "previewing":
            # Its worker reads the files and writes its spill in threads
            # that a cancel cannot stop: they would meet the removal.
            raise ImportJobError(_T("preview_running"))
        if job.state in ("queued", "running"):
            raise ImportJobError(_T("cannot_cancel_running"))
        if job.state not in FINAL_STATES:
            # Stored before the files go: a failed write leaves the job as
            # it was, with its files.
            job.state = "cancelled"
            job.finished_at = _now()
            self._save(job)
            self._forget_key(job)
        self._claim(job.id, 0)
        await self._drop_leftovers(job)
        return job

    # ------------------------------------------------------ closing, cleaning up

    @contextlib.asynccontextmanager
    async def closing(self, vault: str) -> AsyncIterator[None]:
        """Around closing the memory ``vault``: its imports go with it.

        Refused (:class:`ImportJobError`) while an import writes into it. No
        import into it starts meanwhile; once it is closed, its jobs and
        their files are removed, and when closing it fails they stay."""
        self._load()
        self._require_not_closing(vault)
        self._closing.add(vault)
        try:
            if any(job.state in ("queued", "running") for job in self.list(vault)):
                raise ImportJobError(_T("memory_importing", memory=vault))
            for job in self.list(vault):
                await self._locked(job.id, self._still, vault)
            yield
            for job in self.list(vault):
                await _to_end(self._locked(job.id, self._remove))
        finally:
            self._closing.discard(vault)

    async def _still(self, job_id: str, vault: str) -> None:
        """Have no worker run for a job of a memory about to close."""
        job = self.get(job_id)
        if job.state == "previewing" and job.transport == "live" and not job.staged:
            await self._stop_reading(job)
        elif job.state == "previewing":
            await self.wait(job_id, CLOSE_WAIT_SECONDS)
        if job.state == "previewing":
            raise ImportJobError(_T("memory_checking", memory=vault))
        if job.state in ("queued", "running"):
            raise ImportJobError(_T("memory_importing", memory=vault))

    async def _remove(self, job_id: str) -> None:
        """Forget a job that is at rest, with everything it kept."""
        job = self.get(job_id)
        self._forget_key(job)
        self._claim(job_id, 0)
        self._jobs.pop(job_id, None)
        self._published.pop(job_id, None)
        try:
            await asyncio.to_thread(state_fs.remove_tree, self._folder(job))
        except OSError:
            # Its memory is gone: :meth:`clean_up` removes it once it is
            # loaded again and another memory has the name.
            logger.exception("could not remove the folder of import job %s", job_id)

    async def clean_up(self) -> None:
        """Remove what is left of old imports: jobs of an earlier memory of
        the same name, and jobs nobody touched for :data:`ABANDONED_AFTER`
        (cancelled, their files dropped). Called at the hub's start and by
        the consolidation schedule's tick."""
        self._load()
        before = datetime.now(UTC) - ABANDONED_AFTER
        for job in list(self._jobs.values()):
            if job.state in ("previewing", "queued", "running") or job.vault in self._closing:
                continue
            try:
                if await self._of_earlier_memory(job):
                    await _to_end(self._locked(job.id, self._remove))
                elif job.state in OPEN_STATES and _touched(job) < before:
                    logger.info("import job %s was left untouched; cancelling it", job.id)
                    await self.cancel(job.id)
            except Exception:  # noqa: BLE001 - one job never stops the others
                logger.exception("could not clean up import job %s", job.id)

    async def _of_earlier_memory(self, job: ImportJob) -> bool:
        """Whether the memory of the job's name is another one by now. One
        that is not there may only be unavailable: its jobs stay."""
        if not job.memory_id:
            return False
        try:
            engine = await self._engine_for(job.vault)
        except (LookupError, VaultNotFoundError):
            return False
        return (await engine.identity() or "") != job.memory_id

    async def _memory_of(self, job: ImportJob) -> VaultEngine:
        """The memory the job was made for, or :class:`ImportJobError`."""
        try:
            engine = await self._engine_for(job.vault)
        except (LookupError, VaultNotFoundError) as exc:
            raise ImportJobError(_T.later("memory_gone", memory=job.vault)) from exc
        if job.memory_id and (await engine.identity() or "") != job.memory_id:
            raise ImportJobError(_T.later("memory_gone", memory=job.vault))
        return engine

    def _require_not_closing(self, vault: str) -> None:
        if vault in self._closing:
            raise ImportJobError(_T("memory_closing", memory=vault))

    async def preview_is_current(self, job_id: str) -> bool:
        """Whether the job's last preview still says what an apply would do:
        it finished, and neither the files nor the memory changed since."""
        job = self.get(job_id)
        if job.state != "open" or job.error or job.preview_counts is None or not job.preview_head:
            return False
        engine = await self._memory_of(job)
        return await asyncio.to_thread(engine.git.head) == job.preview_head

    async def _stop_reading(self, job: ImportJob) -> None:
        """Stop the preview of a live import that still reads its service:
        nothing is staged yet, and what it writes runs to its end first
        (:meth:`_fetch`). Leaves the job open."""
        task = self._tasks.get(job.id)
        if task is not None:
            task.cancel()
            await asyncio.wait({task})
        if job.state == "previewing" and not job.staged:
            # Stopped before its worker began.
            job.state = "open"
            self._rest(job)

    async def _locked[T](self, job_id: str, change: Callable[..., Awaitable[T]], *args: Any) -> T:
        """Run ``change(job_id, *args)`` under the job's lock."""
        self.get(job_id)  # an unknown job fails here, before a lock is made
        lock = self._locks.setdefault(job_id, asyncio.Lock())
        async with lock:
            return await change(job_id, *args)

    def _set_source(self, job: ImportJob, source: str | None) -> None:
        if self._check_source(job, source) and source is not None:
            job.source = source
            job.preview_counts = None

    def _check_source(self, job: ImportJob, source: str | None) -> bool:
        """Whether ``source`` changes ``job``'s source; raise when it may not."""
        if source is None or source == job.source:
            return False
        if source != AUTO:
            get_source(source)  # an unknown source fails here
        if job.transport == "live":
            raise ImportJobError(_T("source_locked_live"))
        if job.transport == "upload" and job.staged and not job.staged_all:
            raise ImportJobError(_T("source_locked_unpacked"))
        if self._has_written(job):
            raise ImportJobError(_T("source_locked_written"))
        return True

    def _has_written(self, job: ImportJob) -> bool:
        """Whether an apply of ``job`` recorded or began a batch: from then
        on its resume relies on the same files and source (see the module
        doc)."""
        folder = self._folder(job)
        return (folder / _ITEMS).exists() or (folder / _PENDING).exists()

    def _require_files(self, job: ImportJob) -> None:
        if job.transport == "upload" and job.upload_received < job.upload_size:
            raise ImportJobError(
                _T("upload_incomplete_resume", received=job.upload_received, size=job.upload_size)
            )
        if job.transport == "session" and not job.staged_files:
            raise ImportJobError(_T("no_files_yet"))

    def _require_fetched(self, job: ImportJob) -> None:
        """A live import is previewed before it is applied: that reads it."""
        if job.transport == "live" and not job.staged:
            raise ImportJobError(_T("not_fetched"))

    def _require_open(self, job: ImportJob) -> None:
        if job.state not in OPEN_STATES:
            raise ImportJobError(
                _T(
                    {
                        "previewing": "being_checked",
                        "done": "already_done",
                        "cancelled": "was_cancelled",
                    }.get(job.state, "already_running")
                )
            )

    def _spawn(self, job: ImportJob, *, dry_run: bool) -> None:
        task = asyncio.create_task(self._run(job, dry_run=dry_run))
        self._tasks[job.id] = task
        task.add_done_callback(lambda done: self._forget(job.id, done))

    def _forget(self, job_id: str, task: asyncio.Task[None]) -> None:
        if self._tasks.get(job_id) is task:
            del self._tasks[job_id]

    async def _run(self, job: ImportJob, *, dry_run: bool) -> None:
        if dry_run:
            await self._run_once(job, dry_run=True)
            return
        async with self._apply_lock:
            await self._run_once(job, dry_run=False)

    async def _run_once(self, job: ImportJob, *, dry_run: bool) -> None:
        folder = self._folder(job)
        try:
            engine = await self._memory_of(job)
            if job.transport == "upload":
                # To its end even when the run is cancelled (the hub
                # stopping): the staging thread goes on regardless, and the
                # run's state is stored only once it ended.
                await _to_end(asyncio.to_thread(self._stage_upload, job))
            fetched = job.transport == "live" and not job.staged
            await self._fetch(job)
            # Checked again when the run really starts: an apply may have
            # waited for another one, a resumed one was checked by nobody.
            need = self._run_need(job, dry_run=dry_run)
            self._check_disk(need, job)
            self._claim(job.id, need)
            if not dry_run:
                job.state = "running"
                job.started_at = job.started_at or _now()
            job.done = 0
            self._save(job)
            load = await asyncio.to_thread(self._load_staged, job, folder)

            async def progress(done: int, total: int) -> None:
                job.done, job.total = done, total
                if not dry_run:
                    job.applied = done / total if total else 0.0
                self._save(job)
                if not dry_run and done < total:
                    # Between two batches: the next one must still fit.
                    left = self._run_need(job, dry_run=False, spilled=True)
                    self._claim(job.id, left)
                    self._check_disk(min(DISK_CHECK_BYTES, left), job)

            def guard(spilled: int) -> None:
                # While the mapped notes are spilled: the next piece must fit.
                left = max(job.staged_bytes * SPILL_SPACE_FACTOR - spilled, 0)
                self._check_disk(min(DISK_CHECK_BYTES, left), job)

            head = await asyncio.to_thread(engine.git.head) if dry_run else None
            work = folder / _WORK
            work.mkdir(exist_ok=True)
            report = await ImportService(self._engine_for, limits=self.limits).run(
                load,
                source=job.source,
                vault=job.vault,
                options=ImportOptions(
                    exported_at=job.exported_at,
                    destination=job.destination,
                    extra=dict(job.options),
                ),
                origin=job.origin,
                dry_run=dry_run,
                progress=progress,
                batch_size=self.batch_size,
                workdir=work,
                journal=None if dry_run else _Journal(folder),
                disk_guard=guard,
            )
            job.detected_source = report.source
            if dry_run:
                await asyncio.to_thread(_write_json, folder / _PREVIEW, report.to_json())
                job.preview_counts = _counts(report)
                job.preview_head = head
                job.done = job.total
                job.state = "open"
                self._rest(job)
                if fetched:
                    # Reading a service takes minutes: nobody has to wait there.
                    self._tell(
                        job,
                        _T.later("told_ready"),
                        _T.later("told_ready_body", name=job.name_shown()),
                    )
                return
            # The report, then "done", then the staged files go: a failed
            # write before "done" is stored leaves a failed job, and starting
            # it again finishes it from its journal (rc15 review).
            await asyncio.to_thread(_write_json, folder / _REPORT, report.to_json())
            job.counts = _counts(report)
            job.done = job.total
            job.state = "done"
            job.finished_at = _now()
            self._save(job)
            if self.on_done is not None:
                try:
                    self.on_done(job)
                except Exception:  # noqa: BLE001 - a listener never fails the import
                    logger.exception("import job %s: the done listener failed", job.id)
        except asyncio.CancelledError:
            # The hub is stopping: an apply resumes at the next start, a
            # preview is asked for again.
            job.state = "open" if dry_run else "queued"
            self._rest(job)
            raise
        except Exception as exc:  # noqa: BLE001 - every failure ends up in the job
            # Its words for the dashboard, where ``str()`` is for AI apps.
            reason = getattr(exc, "text", None) or (exc.args[0] if exc.args else None)
            with use_locale("en"):
                # The task runs in the language of the request that started it.
                logger.exception("import job %s into %r failed", job.id, job.vault)
                job.fail(
                    str(exc) or type(exc).__name__,
                    reason if isinstance(reason, Text) else None,
                )
            job.state = "open" if dry_run else "failed"
            if isinstance(exc, AmbiguousSourceError):
                job.candidates = [
                    {"name": candidate.name, "label": candidate.label}
                    for candidate in exc.candidates
                ]
            if not dry_run:
                job.finished_at = _now()
            # No worker runs any more, whether this is stored or not (when
            # not, the stored state resumes the import at the next start).
            self._rest(job)
            if not dry_run:
                self._tell_stopped(job)
            return
        finally:
            self._claim(job.id, 0)
        if dry_run:
            return
        await self._drop_leftovers(job)
        counts = job.counts
        assert counts is not None
        left = counts["unmappable"] + counts["not_written"]
        self._tell(
            job,
            _T.later("told_done"),
            _T.later(
                "told_done_left_body" if left else "told_done_body",
                name=job.name_shown(),
                memory=job.vault,
                created=counts["created"],
                known=counts["already_imported"],
                **({"left": left} if left else {}),
            ),
        )

    def _load_staged(self, job: ImportJob, folder: Path) -> LoadResult:
        self._settle(job)  # the batches the job took over, all of them
        wants = None if job.source == AUTO else LoaderFilter(get_source(job.source))
        load = items_from_directory(folder / _FILES, limits=self.limits, wants=wants, lazy=True)
        if wants is not None:
            wants.add_left_out(load)
        load.skipped[:0] = _read_skipped(folder)
        untimed = _read_untimed(folder)
        if untimed:
            # Its staging time is no time of the file's own.
            load.items = [
                dataclasses.replace(item, mtime=None) if item.path in untimed else item
                for item in load.items
            ]
        return load

    # --------------------------------------------------------------- helpers

    def _run_need(self, job: ImportJob, *, dry_run: bool, spilled: bool = False) -> int:
        """The disk space a preview or an apply of ``job`` still writes: the
        spill of its mapped notes (unless ``spilled``), and for an apply the
        notes and their git objects of the part not written yet."""
        spill = 0 if spilled else job.staged_bytes * SPILL_SPACE_FACTOR
        if dry_run:
            return spill
        return spill + int(job.staged_bytes * APPLY_SPACE_FACTOR * (1.0 - job.applied))

    def _claim(self, job_id: str, nbytes: int, *, lapses: bool = False) -> None:
        """Record what ``job_id`` is still about to write (0: nothing); an
        upload's claim ``lapses`` after :data:`UPLOAD_CLAIM_SECONDS`."""
        until = time.monotonic() + UPLOAD_CLAIM_SECONDS if lapses else None
        with self._claims_lock:
            if nbytes > 0:
                self._claims[job_id] = (nbytes, until)
            else:
                self._claims.pop(job_id, None)

    def _claimed_by_others(self, job: ImportJob | None) -> int:
        now = time.monotonic()
        with self._claims_lock:
            return sum(
                nbytes
                for job_id, (nbytes, until) in self._claims.items()
                if (job is None or job_id != job.id) and (until is None or until > now)
            )

    def _check_disk(self, needed: int, job: ImportJob | None = None) -> None:
        """Refuse when ``needed`` more bytes would leave less than the margin
        free, counting what other jobs are still about to write."""
        self.root.mkdir(parents=True, exist_ok=True)
        free = self._free_bytes(self.root)
        others = self._claimed_by_others(job)
        if free - others >= needed + DISK_MARGIN_BYTES:
            return
        held = _T.later("disk_held", others=_size(others)) if others else ""
        raise InsufficientDiskError(
            _T.later(
                "disk_short",
                needed=_size(needed + DISK_MARGIN_BYTES),
                free=_size(free),
                held=held,
            )
        )

    def _folder(self, job: ImportJob) -> Path:
        return self.root / job.id

    def _save(self, job: ImportJob) -> None:
        """Store ``job``; when that fails, put it back to its last published
        state and raise: a change is shown only once it is stored (see the
        module doc)."""
        before = job.updated_at
        job.updated_at = _now()
        try:
            _write_json(self._folder(job) / _JOB, job.to_json())
        except BaseException:
            if job.id in self._published:
                self._restore(job)
            else:
                job.updated_at = before
            raise
        self._published[job.id] = copy.deepcopy(job)

    def _restore(self, job: ImportJob) -> None:
        """Put ``job`` back to its last published state."""
        published = self._published[job.id]
        for item in dataclasses.fields(ImportJob):
            setattr(job, item.name, copy.deepcopy(getattr(published, item.name)))

    @contextlib.contextmanager
    def _published_on_failure(self, job: ImportJob) -> Iterator[None]:
        """A change of an open job that is refused or fails half-way (a
        source set, then the files found incomplete, say) leaves the job as
        last published, with what it stored on the way."""
        try:
            yield
        except BaseException:
            self._restore(job)
            raise

    def _rest(self, job: ImportJob) -> None:
        """Store ``job`` at rest, as a worker leaves it or the hub's start
        finds it: when that fails, the job still is at rest in this hub (no
        worker runs for it) — its published state, the one a later failed
        change returns to — and the error is logged."""
        wanted = copy.copy(job)
        try:
            self._save(job)
        except Exception:  # noqa: BLE001 - the stored state stays as it was
            logger.exception("could not store the state of import job %s", job.id)
            for item in dataclasses.fields(ImportJob):
                setattr(job, item.name, getattr(wanted, item.name))
            self._published[job.id] = copy.deepcopy(job)

    def _settle(self, job: ImportJob) -> None:
        """Move the session batches ``job`` took over into ``files/`` and
        remove the ones it never took (see the module doc). Safe to repeat:
        a move cut off half-way is finished by the next call."""
        incoming = self._folder(job) / _INCOMING
        if not incoming.is_dir():
            return
        for batch in sorted(incoming.iterdir(), key=_batch_order):
            number = _batch_number(batch.name)
            if number is None or number > job.batches:
                if state_fs.kind_of(batch) == "a folder":
                    state_fs.remove_tree(batch)
                else:
                    state_fs.remove(batch)
                continue
            state_fs.sweep_staged(batch / _BATCH)
            _take_over(self._folder(job), batch)
        incoming.rmdir()

    async def _drop_leftovers(self, job: ImportJob) -> None:
        """Remove what only the run needed; a file the hub cannot remove is
        logged and left (it only takes room)."""
        try:
            await asyncio.to_thread(_drop_staging, self._folder(job))
        except OSError:
            logger.exception("could not remove the staged files of import job %s", job.id)

    def _tell_stopped(self, job: ImportJob) -> None:
        """Say that ``job`` stopped, with the reason when it can be said in
        the reader's language."""
        reason = text_from_json(job.error_text)
        about: dict[str, object] = {"name": job.name_shown(), "memory": job.vault}
        body = (
            _T.later("told_stopped_plain_body", **about)
            if reason is None
            else _T.later("told_stopped_body", reason=reason, **about)
        )
        self._tell(job, _T.later("told_stopped"), body)

    def _tell(self, job: ImportJob, title: Text, body: Text) -> None:
        if self._notify is None:
            return
        try:
            self._notify(title, body, f"{IMPORT_PAGE}?job={job.id}")
        except Exception:  # noqa: BLE001 - a notification never fails a job
            logger.exception("could not record the import notification")


def _skipped_from(raw: Any, path: Path, what: str) -> list[SkippedItem]:
    if not isinstance(raw, list):
        raise StateDamaged(path, what, "the skipped entries are not a list", _JOB_FIX)
    try:
        return [SkippedItem(**entry) for entry in raw]
    except TypeError as exc:
        raise StateDamaged(path, what, "a skipped entry is not valid", _JOB_FIX) from exc


def _paths_from(raw: Any, path: Path, what: str) -> set[str]:
    if not isinstance(raw, list) or not all(isinstance(entry, str) for entry in raw):
        raise StateDamaged(path, what, "the file list is not a list of names", _JOB_FIX)
    paths: set[str] = set()
    for entry in raw:
        with contextlib.suppress(UnsafePathError):
            paths.add(normalize_item_path(entry))
    return paths


def _read_skipped(folder: Path) -> list[SkippedItem]:
    """The staged entries left out, with the reason; none if not recorded.

    A record that cannot be read or is damaged is raised, never taken as
    "none" (#999): what is written next would drop the entries.
    """
    path = folder / _STAGED_SKIPPED
    what = "the entries an import left out"
    raw = _read_json(path, what, _JOB_FIX)
    return [] if raw is None else _skipped_from(raw, path, what)


def _read_untimed(folder: Path) -> set[str]:
    """The staged files recorded without a time of their own, as item paths
    (raised like :func:`_read_skipped`)."""
    path = folder / _UNTIMED
    what = "the files an import has no time for"
    raw = _read_json(path, what, _JOB_FIX)
    return set() if raw is None else _paths_from(raw, path, what)


def _drop_staging(folder: Path) -> None:
    """Remove what only the run needed; the job, journal and reports stay."""
    for name in (_FILES, _ANSWERS, _WORK, _INCOMING):
        state_fs.remove_tree(folder / name)
    state_fs.remove(folder / _UPLOAD)


def _discard_batch(batch: Path) -> None:
    """Remove a batch the job did not take over (and ``incoming/`` once empty)."""
    state_fs.remove_tree(batch)
    with contextlib.suppress(OSError):
        batch.parent.rmdir()


def _batch_number(name: str) -> int | None:
    return int(name) if name.isdigit() else None


def _batch_order(path: Path) -> tuple[int, str]:
    number = _batch_number(path.name)
    return (-1 if number is None else number, path.name)


def _staged_sizes(files: Path) -> dict[str, int]:
    """Every staged file under ``files`` as item path -> size."""
    sizes: dict[str, int] = {}
    if files.is_dir():
        for path in files.rglob("*"):
            if path.is_file():
                sizes[path.relative_to(files).as_posix()] = path.stat().st_size
    return sizes


def _stage_batch(folder: Path, batch: Path, load: LoadResult) -> tuple[int, int]:
    """Write ``load`` aside into ``batch`` (its files and records) and return
    the job's staged files and bytes once it is taken over."""
    sizes = _staged_sizes(folder / _FILES)
    paths = set(sizes) | {item.path for item in load.items}
    parents: set[str] = set()
    for path in paths:
        parts = path.split("/")
        parents.update("/".join(parts[:end]) for end in range(1, len(parts)))
    clash = sorted(parents & paths)
    if clash:
        raise ImportJobError(_T("name_clash", path=clash[0]))
    files = batch / _FILES
    # Also for a batch of skipped files only: its records still go in.
    state_fs.ensure_dir(files)
    folders: set[Path] = {files}
    for item in load.items:
        target = files / item.path
        state_fs.ensure_dir(target.parent)
        folders.add(target.parent)
        state_fs.remove(target)  # the same file twice in one batch: the later wins
        stamp = item.mtime.timestamp() if item.mtime is not None else None
        with item.open() as source:
            sizes[item.path] = state_fs.write_new_from(target, source, mtime=stamp)
    # Every file and folder of the batch is on stable storage before its
    # records are, and those before the job takes the batch over (#1000).
    for folder_path in sorted(folders, key=lambda f: len(f.parts), reverse=True):
        state_fs.fsync_dir(folder_path)
    _write_json(
        batch / _BATCH,
        {
            "untimed": sorted({item.path for item in load.items if item.mtime is None}),
            "timed": sorted({item.path for item in load.items if item.mtime is not None}),
            "skipped": [dataclasses.asdict(entry) for entry in load.skipped],
        },
    )
    return len(sizes), sum(sizes.values())


def _take_over(folder: Path, batch: Path) -> None:
    """Move a batch the job took over into ``files/`` and merge its records.

    Safe to repeat: the records are merged first (a union), the files moved
    and their folders synced next, and the batch's own records go last, so
    a stop anywhere is finished by the next call. Records that cannot be
    read, or are damaged, stop the take-over with the batch, its files and
    its records kept for the next attempt (#999).
    """
    moved = batch / _FILES
    record = batch / _BATCH
    what = f"the records of import batch {batch.name}"
    raw = _read_json(record, what, _JOB_FIX)
    if raw is None:
        if _staged_sizes(moved):
            raise StateDamaged(record, what, "it is missing while the batch has files", _JOB_FIX)
        _remove_batch(batch)  # taken over before; its empty folders were left
        return
    if not isinstance(raw, dict):
        raise StateDamaged(record, what, "it is not a JSON object", _JOB_FIX)
    untimed_in = _paths_from(raw.get("untimed", []), record, what)
    timed_in = _paths_from(raw.get("timed", []), record, what)
    skipped_in = _skipped_from(raw.get("skipped", []), record, what)
    untimed = _read_untimed(folder)
    merged = (untimed | untimed_in) - timed_in
    if merged != untimed:
        _write_json(folder / _UNTIMED, sorted(merged))
    if skipped_in:
        skipped = _read_skipped(folder)
        known = {entry.source_path for entry in skipped}
        fresh = [entry for entry in skipped_in if entry.source_path not in known]
        if fresh:
            skipped.extend(fresh)
            _write_json(folder / _STAGED_SKIPPED, [dataclasses.asdict(s) for s in skipped])
    files = folder / _FILES
    synced: set[Path] = set()
    if moved.is_dir():
        for path in sorted(moved.rglob("*")):
            if state_fs.kind_of(path) == "file":
                target = files / path.relative_to(moved)
                state_fs.ensure_dir(target.parent)
                state_fs.publish(path, target)
                synced.update((target.parent, path.parent))
    for folder_path in sorted(synced):
        state_fs.fsync_dir(folder_path)
    _remove_batch(batch)


def _remove_batch(batch: Path) -> None:
    """Remove a batch taken over: its emptied files, then its records."""
    state_fs.remove_tree(batch / _FILES)
    state_fs.remove(batch / _BATCH)
    state_fs.remove_tree(batch)
    state_fs.fsync_dir(batch.parent)


__all__ = [
    "APPLY_SPACE_FACTOR",
    "DISK_MARGIN_BYTES",
    "FINAL_STATES",
    "ABANDONED_AFTER",
    "IMPORT_JOBS_RELATIVE_PATH",
    "IMPORT_PAGE",
    "MAX_CHUNK_BYTES",
    "MAX_STALLED_RESTARTS",
    "OPEN_STATES",
    "SPILL_SPACE_FACTOR",
    "UPLOAD_CLAIM_SECONDS",
    "ImportJob",
    "ImportJobError",
    "ImportJobManager",
    "InsufficientDiskError",
    "JobState",
    "Notify",
    "UnknownImportJobError",
]
