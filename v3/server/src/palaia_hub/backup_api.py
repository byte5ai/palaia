"""``/api/backup`` — the archive, out of this hub (SPEC-604, issue #297).

The routes, one posture:

* ``GET /api/backup`` downloads the whole hub home as one ``tar.gz``
  (SPEC-604 deliverable #1).
* ``GET /api/backup/targets`` lists the destinations this hub is configured
  to write that same archive to itself.
* ``POST /api/backup/targets/{name}/run`` writes one now — the dashboard's
  half of issue #297's "on demand", with no browser in the data path: the
  bytes go from the hub to the operator's directory, never through the
  client that asked for it. A target already being written (by the
  schedule, issue #438, or an earlier click) answers 409.
* ``GET``/``PUT /api/backup/password``, ``POST /api/backup/password/change``
  and ``POST /api/backup/password/replace`` (SPEC-705): whether a backup
  password is set; set the first one; change it with the current one; or
  replace a lost one with a new key pair. Bodies are read by hand so no
  error ever echoes a password, and no MCP tool maps to them
  (:mod:`palaia_hub.admin.catalog`).

Always mounted, the same posture as ``/api/health``/``/api/info``/the funnel
router (:mod:`palaia_hub.app`): every hub has a home directory from the
moment it first boots, so there is nothing to opt into and no store this
route depends on beyond the filesystem itself. A hub with no ``backup:``
section simply lists no targets.

**Never without a signed-in owner (issue #317).** Every route here, the
target ones included: naming (or triggering a write to) a destination is
not as grave as handing the archive out, but it is still hub administration
over a surface whose whole subject is key material. The archive contains the
OAuth signing key, the upstream secret store *and* its encryption key
(:mod:`palaia_hub.upstream.secrets`), the owner's password hash and every
client token — a file that can act as the hub. When the admin session gate
is mounted (:mod:`palaia_hub.admin_session`) and an owner account exists, it
answers 401 for an anonymous caller before this route runs. Every other way
a request can arrive without a session — ``mode: locked`` with no
``dashboard.require_sign_in`` override, a hub with no sign-in server at all,
and the first-start window in which the gate lets every caller through
because no account exists yet — "trusts the network" is the documented
posture for the rest of ``/api/*``, but not for key material: these routes
then refuse with 403 and name the two ways out (turn on sign-in, or
``palaia backup`` on the host). Each route asks per request whether the gate
admitted a signed-in owner (:func:`palaia_hub.admin_session.session_owner`),
so the answer is right in every one of those states, not only in the one the
hub started in (SPEC-705 "Safety"). An admin tool's in-process call carries
its own admission (:data:`palaia_hub.admin_session.ADMIN_TOOL_OWNER`).

Nothing here writes the archive to disk; :func:`palaia_hub.backup.
iter_archive_bytes` streams it straight from the builder thread to the
response body. ``Cache-Control: no-store`` on top, so nothing between the
hub and the browser is tempted to keep a copy either.
"""

from __future__ import annotations

import logging
from collections.abc import Mapping
from pathlib import Path
from typing import Any

from fastapi import APIRouter, HTTPException, Request
from starlette.concurrency import run_in_threadpool
from starlette.responses import StreamingResponse

from . import backup_crypto
from .admin_session import session_owner
from .backup import ArchivePlan, BackupError
from .backup_schedule import (
    MANUAL_TRIGGER,
    BackupLedger,
    BackupScheduler,
    BackupTargetBusyError,
)
from .backup_targets import BackupTarget, BackupTargetError
from .events.schema import HubEventHook
from .i18n import define_messages
from .security.quiet_validation import QuietValidationRoute

_T = define_messages(
    "backup_api",
    {
        "en": {
            "ungated_password": "Only a signed-in owner can set the backup password, and this "
            "palaia has no dashboard sign-in. Fix: turn on sign-in in Settings › Access & "
            "sign-in, or run `palaia backup-password` on the server palaia runs on.",
            "ungated_download": "Only a signed-in owner can download a backup, and this palaia "
            "has no dashboard sign-in: the file holds every key palaia keeps, so anyone who "
            "can reach palaia could take it. Fix: turn on sign-in in Settings › Access & "
            "sign-in, or run `palaia backup` on the server palaia runs on.",
            "ungated_targets": "Only a signed-in owner can use backup destinations, and this "
            "palaia has no dashboard sign-in: a backup holds every key palaia keeps. Fix: turn "
            "on sign-in in Settings › Access & sign-in, or run `palaia backup --target "
            "<name>` on the server palaia runs on.",
            "send_object": "Send a JSON object.",
            "missing_field": "Missing field: {fields} (text).",
            "wrong_password": "That is not the current backup password.",
            "no_target": "There is no backup target with this name. Fix: add it under "
            "`backup.targets` in config.yaml and restart the hub (configured targets: "
            "{known}).",
            "none_configured": "none are configured",
        },
        "de": {
            "ungated_password": "Nur ein angemeldeter Inhaber kann das Backup-Passwort "
            "setzen, und dieses palaia hat keine Dashboard-Anmeldung. Lösung: schalte die "
            "Anmeldung unter Einstellungen › Zugang & Anmeldung ein oder führ `palaia "
            "backup-password` auf dem Server aus, auf dem palaia läuft.",
            "ungated_download": "Nur ein angemeldeter Inhaber kann ein Backup "
            "herunterladen, und dieses palaia hat keine Dashboard-Anmeldung: Die Datei enthält "
            "jeden Schlüssel, den palaia verwahrt, also könnte jeder sie nehmen, der palaia "
            "erreicht. Lösung: schalte die Anmeldung unter Einstellungen › Zugang & Anmeldung "
            "ein oder führ `palaia backup` auf dem Server aus, auf dem palaia läuft.",
            "ungated_targets": "Nur ein angemeldeter Inhaber kann Backup-Ziele nutzen, und "
            "dieses palaia hat keine Dashboard-Anmeldung: Ein Backup enthält jeden Schlüssel, "
            "den palaia verwahrt. Lösung: schalte die Anmeldung unter Einstellungen › Zugang "
            "& Anmeldung ein oder führ `palaia backup --target <name>` auf dem Server aus, "
            "auf dem palaia läuft.",
            "send_object": "Sende ein JSON-Objekt.",
            "missing_field": "Fehlendes Feld: {fields} (Text).",
            "wrong_password": "Das ist nicht das aktuelle Backup-Passwort.",
            "no_target": "Es gibt kein Backup-Ziel mit diesem Namen. Lösung: trag es unter "
            "`backup.targets` in der config.yaml ein und starte den Hub neu (eingerichtete "
            "Ziele: {known}).",
            "none_configured": "keine eingerichtet",
        },
        "es": {
            "ungated_password": "Solo un propietario con sesión iniciada puede fijar la "
            "contraseña de las copias de seguridad, y este palaia no tiene inicio de sesión "
            "en el panel. Solución: activa el inicio de sesión en Ajustes › Acceso e inicio "
            "de sesión o ejecuta `palaia backup-password` en el servidor donde corre palaia.",
            "ungated_download": "Solo un propietario con sesión iniciada puede descargar una "
            "copia de seguridad, y este palaia no tiene inicio de sesión en el panel: el "
            "archivo contiene todas las claves que guarda palaia, así que cualquiera que "
            "llegue a palaia podría llevárselo. Solución: activa el inicio de sesión en "
            "Ajustes › Acceso e inicio de sesión o ejecuta `palaia backup` en el servidor "
            "donde corre palaia.",
            "ungated_targets": "Solo un propietario con sesión iniciada puede usar destinos "
            "de copia de seguridad, y este palaia no tiene inicio de sesión en el panel: una "
            "copia contiene todas las claves que guarda palaia. Solución: activa el inicio "
            "de sesión en Ajustes › Acceso e inicio de sesión o ejecuta `palaia backup "
            "--target <name>` en el servidor donde corre palaia.",
            "send_object": "Envía un objeto JSON.",
            "missing_field": "Falta el campo: {fields} (texto).",
            "wrong_password": "Esa no es la contraseña actual de las copias de seguridad.",
            "no_target": "No hay ningún destino de copia con ese nombre. Solución: añádelo en "
            "`backup.targets` de config.yaml y reinicia el hub (destinos configurados: "
            "{known}).",
            "none_configured": "no hay ninguno configurado",
        },
        "fr": {
            "ungated_password": "Seul un propriétaire connecté peut définir le mot de passe "
            "des sauvegardes, et ce palaia n'a pas de connexion au tableau de bord. Solution "
            ": active la connexion dans Réglages › Accès et connexion ou exécute `palaia "
            "backup-password` sur le serveur où tourne palaia.",
            "ungated_download": "Seul un propriétaire connecté peut télécharger une "
            "sauvegarde, et ce palaia n'a pas de connexion au tableau de bord : le fichier "
            "contient toutes les clés que palaia conserve, donc quiconque peut joindre palaia "
            "pourrait le prendre. Solution : active la connexion dans Réglages › Accès et "
            "connexion ou exécute `palaia backup` sur le serveur où tourne palaia.",
            "ungated_targets": "Seul un propriétaire connecté peut utiliser des destinations "
            "de sauvegarde, et ce palaia n'a pas de connexion au tableau de bord : une "
            "sauvegarde contient toutes les clés que palaia conserve. Solution : active la "
            "connexion dans Réglages › Accès et connexion ou exécute `palaia backup --target "
            "<name>` sur le serveur où tourne palaia.",
            "send_object": "Envoie un objet JSON.",
            "missing_field": "Champ manquant : {fields} (texte).",
            "wrong_password": "Ce n'est pas le mot de passe actuel des sauvegardes.",
            "no_target": "Aucune destination de sauvegarde ne porte ce nom. Solution : ajoute-la "
            "sous `backup.targets` dans config.yaml et redémarre le hub (destinations "
            "configurées : {known}).",
            "none_configured": "aucune n'est configurée",
        },
        "it": {
            "ungated_password": "Solo un proprietario che ha effettuato l'accesso può "
            "impostare la password dei backup, e questo palaia non ha l'accesso alla "
            "dashboard. Soluzione: attiva l'accesso in Impostazioni › Accesso e login "
            "oppure esegui `palaia backup-password` sul server su cui gira palaia.",
            "ungated_download": "Solo un proprietario che ha effettuato l'accesso può "
            "scaricare un backup, e questo palaia non ha l'accesso alla dashboard: il file "
            "contiene ogni chiave che palaia custodisce, quindi chiunque raggiunga palaia "
            "potrebbe prenderlo. Soluzione: attiva l'accesso in Impostazioni › Accesso e "
            "login oppure esegui `palaia backup` sul server su cui gira palaia.",
            "ungated_targets": "Solo un proprietario che ha effettuato l'accesso può usare le "
            "destinazioni di backup, e questo palaia non ha l'accesso alla dashboard: un backup "
            "contiene ogni chiave che palaia custodisce. Soluzione: attiva l'accesso in "
            "Impostazioni › Accesso e login oppure esegui `palaia backup --target "
            "<name>` sul server su cui gira palaia.",
            "send_object": "Invia un oggetto JSON.",
            "missing_field": "Campo mancante: {fields} (testo).",
            "wrong_password": "Questa non è la password attuale dei backup.",
            "no_target": "Non esiste nessuna destinazione di backup con questo nome. Soluzione: "
            "aggiungila in `backup.targets` di config.yaml e riavvia l'hub (destinazioni "
            "configurate: {known}).",
            "none_configured": "nessuna configurata",
        },
    },
)

BACKUP_PATH = "/api/backup"
BACKUP_TARGETS_PATH = "/api/backup/targets"
BACKUP_TARGET_RUN_PATH = "/api/backup/targets/{name}/run"
BACKUP_PASSWORD_PATH = "/api/backup/password"
BACKUP_PASSWORD_CHANGE_PATH = "/api/backup/password/change"
BACKUP_PASSWORD_REPLACE_PATH = "/api/backup/password/replace"

#: The 403 an ungated hub answers on the password routes (SPEC-705).
UNGATED_PASSWORD_DETAIL = _T.text("ungated_password", locale="en")


#: The 403 an ungated hub answers (issue #317). Plain language, and it names
#: both fixes — the same "Fix:" convention every other refusal follows.
UNGATED_DETAIL = _T.text("ungated_download", locale="en")


#: The 403 an ungated hub answers on the target routes (issue #297). Same
#: reasoning as :data:`UNGATED_DETAIL`, different remedy: the archive these
#: write is the same key material, and the CLI can already run a target on
#: the host without a dashboard session.
UNGATED_TARGETS_DETAIL = _T.text("ungated_targets", locale="en")


def build_backup_router(
    *,
    home: Path,
    targets: Mapping[str, BackupTarget] | None = None,
    publish: HubEventHook | None = None,
    ledger: BackupLedger | None = None,
    scheduler: BackupScheduler | None = None,
) -> APIRouter:
    """Build the ``/api/backup`` router.

    Args:
        home: the hub home to archive — the same directory every other
            store in this package persists under.
        targets: the configured destinations, by name
            (:func:`palaia_hub.backup_targets.build_targets`). Omitted or
            empty, the list route answers an empty list and the run route
            404s — a hub with no ``backup:`` section, which is the default.
        publish: the event hook every run reports its outcome on (issue
            #297: failures are never silent). Omitted, runs still happen
            and still return their result; nothing lands on the bus.
            For runs it is ignored when ``ledger`` is given (the ledger
            carries its own); the backup password routes always publish
            ``backup.password_set`` on it (SPEC-705).
        ledger: the :class:`~palaia_hub.backup_schedule.BackupLedger` every
            run goes through (issue #438) — shared with ``scheduler`` so a
            click and a scheduled run of one target never overlap, and the
            source of each target's ``last_run``. Omitted, one is built here
            over ``targets``.
        scheduler: the running hub's
            :class:`~palaia_hub.backup_schedule.BackupScheduler`, when
            ``backup.interval_hours`` is set. Only read, for the list
            route's ``schedule`` block; ``None`` answers ``schedule: null``.
    """
    router = APIRouter(tags=["backup"], route_class=QuietValidationRoute)

    def _signed_in(request: Request) -> bool:
        return session_owner(request.scope) is not None

    runs = ledger if ledger is not None else BackupLedger(home, targets or {}, publish=publish)
    configured: Mapping[str, BackupTarget] = runs.targets

    def _announce_password(change: str) -> None:
        """``backup.password_set`` on the bus — what changed, never a value."""
        if publish is None:
            return
        try:
            publish(backup_crypto.PASSWORD_SET_EVENT, {"change": change})
        except Exception:  # noqa: BLE001 - a broken bus never fails the change itself
            logging.getLogger("palaia_hub.backup_api").exception(
                "could not publish %s", backup_crypto.PASSWORD_SET_EVENT
            )

    async def _password_body(request: Request, *fields: str) -> dict[str, object]:
        """The JSON body, read by hand: a validation error must never echo a
        password back (FastAPI's 422 carries the offending input)."""
        try:
            body = await request.json()
        except ValueError:
            body = None
        if not isinstance(body, dict):
            raise HTTPException(status_code=400, detail=_T("send_object"))
        missing = [name for name in fields if not isinstance(body.get(name), str)]
        if missing:
            raise HTTPException(
                status_code=400, detail=_T("missing_field", fields=", ".join(missing))
            )
        return {name: body[name] for name in fields}

    def _refuse(exc: Exception) -> HTTPException:
        if isinstance(exc, backup_crypto.WrongBackupPasswordError):
            return HTTPException(status_code=400, detail=_T("wrong_password"))
        if isinstance(
            exc,
            backup_crypto.BackupPasswordAlreadySetError | backup_crypto.BackupPasswordNotSetError,
        ):
            return HTTPException(status_code=409, detail=str(exc))
        if isinstance(exc, backup_crypto.BackupKeyFileError):
            return HTTPException(status_code=500, detail=str(exc))
        return HTTPException(status_code=400, detail=str(exc))

    @router.get(BACKUP_PASSWORD_PATH)
    async def backup_password_status(request: Request) -> dict[str, Any]:
        """Whether a backup password is set, and since when. Never more."""
        if not _signed_in(request):
            raise HTTPException(status_code=403, detail=_T("ungated_password"))
        return backup_crypto.status(home)

    @router.put(BACKUP_PASSWORD_PATH)
    async def set_backup_password(request: Request) -> dict[str, Any]:
        """The first backup password (SPEC-705). 409 when one is set."""
        if not _signed_in(request):
            raise HTTPException(status_code=403, detail=_T("ungated_password"))
        body = await _password_body(request, "password")
        try:
            # scrypt takes about a second: off the event loop.
            await run_in_threadpool(backup_crypto.set_password, home, body["password"])
        except (backup_crypto.BackupPasswordError, backup_crypto.BackupKeyFileError) as exc:
            raise _refuse(exc) from None
        _announce_password("set")
        return backup_crypto.status(home)

    @router.post(BACKUP_PASSWORD_CHANGE_PATH)
    async def change_backup_password(request: Request) -> dict[str, Any]:
        """A new password for the same key (needs the current one)."""
        if not _signed_in(request):
            raise HTTPException(status_code=403, detail=_T("ungated_password"))
        body = await _password_body(request, "current_password", "new_password")
        try:
            await run_in_threadpool(
                backup_crypto.change_password,
                home,
                body["current_password"],
                body["new_password"],
            )
        except (backup_crypto.BackupPasswordError, backup_crypto.BackupKeyFileError) as exc:
            raise _refuse(exc) from None
        _announce_password("changed")
        return backup_crypto.status(home)

    @router.post(BACKUP_PASSWORD_REPLACE_PATH)
    async def replace_backup_password(request: Request) -> dict[str, Any]:
        """A lost password: a new key pair, for new archives only."""
        if not _signed_in(request):
            raise HTTPException(status_code=403, detail=_T("ungated_password"))
        body = await _password_body(request, "new_password")
        try:
            await run_in_threadpool(backup_crypto.replace_password, home, body["new_password"])
        except (backup_crypto.BackupPasswordError, backup_crypto.BackupKeyFileError) as exc:
            raise _refuse(exc) from None
        _announce_password("replaced")
        return backup_crypto.status(home)

    @router.get(BACKUP_PATH)
    async def download_backup(request: Request) -> StreamingResponse:
        if not _signed_in(request):
            raise HTTPException(status_code=403, detail=_T("ungated_download"))
        # SPEC-705: encrypted from the moment a backup password is set.
        try:
            # On a worker thread: it first finishes a cut-off restore.
            plan = await run_in_threadpool(ArchivePlan, home)
        except BackupError as exc:
            raise HTTPException(status_code=500, detail=str(exc)) from exc
        filename = plan.filename()
        return StreamingResponse(
            plan.iter_bytes(),
            media_type=plan.media_type,
            headers={
                "Content-Disposition": f'attachment; filename="{filename}"',
                "Cache-Control": "no-store",
            },
        )

    @router.get(BACKUP_TARGETS_PATH)
    async def list_targets(request: Request) -> dict[str, Any]:
        """Every configured destination, in ``config.yaml`` order, with how
        its last run went — and the schedule, when there is one (issue
        #438: "surfaced in the dashboard")."""
        if not _signed_in(request):
            raise HTTPException(status_code=403, detail=_T("ungated_targets"))
        listed = []
        for name, target in configured.items():
            last = runs.last_run(name)
            listed.append(
                {
                    **target.describe(),
                    "running": runs.is_running(name),
                    "last_run": None if last is None else last.to_json(),
                }
            )
        return {
            "targets": listed,
            "schedule": None if scheduler is None else scheduler.status(),
            # SPEC-705: whether archives are encrypted. Only this, never more.
            "password_set": backup_crypto.password_is_set(home),
        }

    @router.post(BACKUP_TARGET_RUN_PATH)
    async def run_backup_target(name: str, request: Request) -> dict[str, Any]:
        """Write a backup to one target, now.

        Runs in a worker thread: building the archive is minutes of
        blocking filesystem and SQLite work, and this route must not hold
        the event loop for the rest of the hub while it happens.
        """
        if not _signed_in(request):
            raise HTTPException(status_code=403, detail=_T("ungated_targets"))
        target = configured.get(name)
        if target is None:
            known = ", ".join(sorted(configured)) or _T("none_configured")
            raise HTTPException(
                status_code=404,
                detail=_T("no_target", known=known),
            )
        try:
            run = await run_in_threadpool(runs.run, name, trigger=MANUAL_TRIGGER)
        except BackupTargetBusyError as exc:
            # Issue #438: the schedule (or an earlier click) is already
            # writing this very backup. A second writer would collide with
            # it on the same second-stamped file name, so this one is
            # refused rather than queued — the backup is on its way.
            raise HTTPException(status_code=409, detail=str(exc)) from exc
        except BackupTargetError as exc:
            # The operator's own destination failed — an unmounted share, a
            # full disk, a directory the hub cannot write. That is a 500
            # (the request was fine, this hub could not carry it out) with
            # the reason stated plainly; the same reason is already on the
            # bus as `backup.target.failed`.
            raise HTTPException(status_code=500, detail=str(exc)) from exc
        return run.to_json()

    return router


__all__ = [
    "BACKUP_PASSWORD_CHANGE_PATH",
    "BACKUP_PASSWORD_PATH",
    "BACKUP_PASSWORD_REPLACE_PATH",
    "BACKUP_PATH",
    "BACKUP_TARGETS_PATH",
    "BACKUP_TARGET_RUN_PATH",
    "UNGATED_DETAIL",
    "UNGATED_PASSWORD_DETAIL",
    "UNGATED_TARGETS_DETAIL",
    "build_backup_router",
]
