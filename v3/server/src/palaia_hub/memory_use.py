"""How much memory and disk space the server has left, and a warning in time
(issues #1350, #1397).

Every container add-on runs under a memory limit without swap. When it is
used up, the kernel ends a process inside while the add-on itself goes on
"running"; when the server's own memory is used up, everything on it suffers.
:class:`MemoryWatch` reads both regularly: the server's from
``/proc/meminfo`` (inside a container that is the server's too), the add-ons'
from the supervisor. It keeps the latest reading for the dashboard and the
tools, and posts a notification when

- the server has had hardly any free memory for :data:`HOLD_SECONDS`,
- a disk palaia writes to has had hardly any free space for as long: once it
  is full, no note can be saved and no update installed,
- an add-on has been close to its limit for as long, or
- the kernel ended a process of an add-on because its memory was used up.

Each is said once: again only after it was over, and never more often than
every :data:`REPEAT_SECONDS`.
"""

from __future__ import annotations

import asyncio
import contextlib
import logging
import time
from collections.abc import Callable, Iterable
from dataclasses import dataclass
from pathlib import Path

from fastapi import APIRouter
from pydantic import BaseModel, ConfigDict

from .disk_space import low_below, read_disks
from .i18n import Text, define_messages
from .market.addon_memory import AddonMemoryOut
from .market.installed_store import InstalledAddonStore
from .market.supervisor_client import (
    MemoryRuntime,
    SupervisorRequestError,
    SupervisorUnavailable,
)
from .notifications.store import NotificationStore
from .supervisor.service import MemoryReport

logger = logging.getLogger("palaia_hub.memory_use")

MIB = 1024 * 1024
GIB = 1024 * MIB
#: Seconds between two readings.
READ_SECONDS = 30.0
#: A page that asks sooner than this gets the last reading.
FRESH_SECONDS = 5.0
#: How long memory must stay scarce before it is said: opening a page in a
#: browser add-on peaks for some seconds, and nobody can act on that.
HOLD_SECONDS = 60.0
#: The least time between two notifications about the same thing.
REPEAT_SECONDS = 6 * 3600.0
#: An add-on is close to its limit from this share on, and clear of it again
#: below the second one.
ADDON_HIGH = 0.90
ADDON_CLEAR = 0.80
#: How long an add-on is shown as having run out of memory.
RAN_OUT_SECONDS = 24 * 3600.0
#: The server's memory is low below a tenth of it, within these bounds.
SERVER_LOW_SHARE = 0.10
SERVER_LOW_LEAST = 256 * MIB
SERVER_LOW_MOST = 1024 * MIB
#: ... and clear again from this many times that on.
SERVER_CLEAR = 1.5
#: A disk with little room is clear again from this many times its bound on.
DISK_CLEAR = 1.2

_T = define_messages(
    "memory_use",
    {
        "en": {
            "server_title": "The server has hardly any free memory",
            "server_body": (
                "{free} of {total} MB are free. If nothing is left, programs on the server "
                "stop. Remove add-ons you don't need, or give the server more memory."
            ),
            "server_body_addon": (
                "{free} of {total} MB are free. Of the add-ons, {name} uses the most: {used} MB. "
                "If nothing is left, programs on the server stop. Remove add-ons you don't "
                "need, or give the server more memory."
            ),
            "disk_title": "The server has hardly any free disk space",
            "disk_body": (
                "{free} MB of {total} GB are free. If nothing is left, palaia can't save notes "
                "or install updates. Delete files on the server that you don't need, or give it"
                " a larger disk."
            ),
            "addon_title": "{name} is almost out of memory",
            "addon_body": (
                "It uses {used} of the {limit} MB it may use. When they are full, the server "
                "ends a part of the add-on. Close what you don't need in it."
            ),
            "out_title": "{name} ran out of memory",
            "out_body": (
                "The server ended a part of the add-on because its memory was full. "
                "If something no longer works in it, open it again."
            ),
        },
        "de": {
            "server_title": "Der Server hat kaum noch freien Speicher",
            "server_body": (
                "{free} von {total} MB sind frei. Ist nichts mehr frei, werden Programme auf "
                "dem Server beendet. Entferne Add-ons, die du nicht brauchst, oder gib dem "
                "Server mehr Speicher."
            ),
            "server_body_addon": (
                "{free} von {total} MB sind frei. Von den Add-ons belegt {name} am meisten: "
                "{used} MB. Ist nichts mehr frei, werden Programme auf dem Server beendet. "
                "Entferne Add-ons, die du nicht brauchst, oder gib dem Server mehr Speicher."
            ),
            "disk_title": "Auf der Festplatte des Servers ist kaum noch Platz",
            "disk_body": (
                "{free} MB von {total} GB sind frei. Ist nichts mehr frei, kann palaia keine "
                "Notizen speichern und keine Updates installieren. Lösche auf dem Server "
                "Dateien, die du nicht brauchst, oder gib ihm eine größere Festplatte."
            ),
            "addon_title": "{name} hat kaum noch Speicher",
            "addon_body": (
                "Es belegt {used} von {limit} MB, die es nutzen darf. Sind sie voll, beendet "
                "der Server einen Teil des Add-ons. Schließ darin, was du nicht brauchst."
            ),
            "out_title": "{name} hatte zu wenig Speicher",
            "out_body": (
                "Der Server hat einen Teil des Add-ons beendet, weil sein Speicher voll war. "
                "Wenn darin etwas nicht mehr geht, öffne es neu."
            ),
        },
        "es": {
            "server_title": "Al servidor casi no le queda memoria libre",
            "server_body": (
                "Quedan libres {free} de {total} MB. Si se agotan, se cierran programas del "
                "servidor. Quita los complementos que no necesites o dale más memoria al "
                "servidor."
            ),
            "server_body_addon": (
                "Quedan libres {free} de {total} MB. El complemento que más usa es {name}: "
                "{used} MB. Si se agotan, se cierran programas del servidor. Quita los "
                "complementos que no necesites o dale más memoria al servidor."
            ),
            "disk_title": "Al servidor casi no le queda espacio en disco",
            "disk_body": (
                "Quedan libres {free} MB de {total} GB. Si se agotan, palaia no puede guardar "
                "notas ni instalar actualizaciones. Borra del servidor los archivos que no "
                "necesites o dale un disco más grande."
            ),
            "addon_title": "A {name} casi no le queda memoria",
            "addon_body": (
                "Usa {used} de los {limit} MB que puede usar. Cuando se llenan, el servidor "
                "cierra una parte del complemento. Cierra en él lo que no necesites."
            ),
            "out_title": "{name} se quedó sin memoria",
            "out_body": (
                "El servidor cerró una parte del complemento porque su memoria estaba llena. "
                "Si algo ya no funciona en él, ábrelo de nuevo."
            ),
        },
        "fr": {
            "server_title": "Le serveur n'a presque plus de mémoire libre",
            "server_body": (
                "{free} Mo sur {total} sont libres. S'il n'en reste plus, des programmes du "
                "serveur s'arrêtent. Retire les modules dont tu n'as pas besoin ou donne plus "
                "de mémoire au serveur."
            ),
            "server_body_addon": (
                "{free} Mo sur {total} sont libres. Le module qui en utilise le plus est "
                "{name} : {used} Mo. S'il n'en reste plus, des programmes du serveur "
                "s'arrêtent. Retire les modules dont tu n'as pas besoin ou donne plus de "
                "mémoire au serveur."
            ),
            "disk_title": "Le serveur n'a presque plus d'espace disque",
            "disk_body": (
                "{free} Mo sur {total} Go sont libres. S'il n'en reste plus, palaia ne peut "
                "plus enregistrer de notes ni installer de mises à jour. Supprime du serveur "
                "les fichiers dont tu n'as pas besoin ou donne-lui un disque plus grand."
            ),
            "addon_title": "{name} n'a presque plus de mémoire",
            "addon_body": (
                "Il utilise {used} des {limit} Mo auxquels il a droit. Quand ils sont pleins, "
                "le serveur arrête une partie du module. Ferme ce dont tu n'as pas besoin."
            ),
            "out_title": "{name} a manqué de mémoire",
            "out_body": (
                "Le serveur a arrêté une partie du module parce que sa mémoire était pleine. "
                "Si quelque chose n'y fonctionne plus, ouvre-le de nouveau."
            ),
        },
        "it": {
            "server_title": "Il server non ha quasi più memoria libera",
            "server_body": (
                "Sono liberi {free} MB su {total}. Se finiscono, alcuni programmi del server "
                "vengono chiusi. Rimuovi i componenti che non ti servono o dai più memoria al "
                "server."
            ),
            "server_body_addon": (
                "Sono liberi {free} MB su {total}. Il componente che ne usa di più è {name}: "
                "{used} MB. Se finiscono, alcuni programmi del server vengono chiusi. Rimuovi "
                "i componenti che non ti servono o dai più memoria al server."
            ),
            "disk_title": "Il server non ha quasi più spazio su disco",
            "disk_body": (
                "Sono liberi {free} MB su {total} GB. Se finiscono, palaia non può più salvare "
                "note né installare aggiornamenti. Elimina dal server i file che non ti servono"
                " o dagli un disco più grande."
            ),
            "addon_title": "{name} non ha quasi più memoria",
            "addon_body": (
                "Usa {used} dei {limit} MB che può usare. Quando sono pieni, il server chiude "
                "una parte del componente. Chiudi quello che non ti serve."
            ),
            "out_title": "{name} ha esaurito la memoria",
            "out_body": (
                "Il server ha chiuso una parte del componente perché la sua memoria era piena. "
                "Se qualcosa non funziona più, aprilo di nuovo."
            ),
        },
    },
)


class ServerMemoryOut(BaseModel):
    model_config = ConfigDict(extra="forbid")

    total: int
    #: What programs can still get, the file cache included (bytes).
    available: int
    #: Whether hardly any is left.
    low: bool


class ServerDiskOut(BaseModel):
    """The disk palaia writes to with the least room left."""

    model_config = ConfigDict(extra="forbid")

    total: int
    free: int
    #: Whether hardly any is left.
    low: bool


class AddonMemoryRow(AddonMemoryOut):
    upstream_key: str
    name: str


class MemoryUseOut(BaseModel):
    """``GET /api/memory-use``."""

    model_config = ConfigDict(extra="forbid")

    #: ``None`` where the system does not say (not Linux).
    server: ServerMemoryOut | None
    #: The running container add-ons, the largest first; ``None`` when the
    #: supervisor cannot say (it does not run, or is too old).
    addons: list[AddonMemoryRow] | None
    #: ``None`` when no disk could be read.
    disk: ServerDiskOut | None = None


def read_meminfo(path: Path = Path("/proc/meminfo")) -> tuple[int, int] | None:
    """The server's total and available memory in bytes."""
    found: dict[str, int] = {}
    try:
        for line in path.read_text(encoding="ascii").splitlines():
            name, _, rest = line.partition(":")
            if name in ("MemTotal", "MemAvailable"):
                found[name] = int(rest.split()[0]) * 1024
    except (OSError, ValueError, IndexError):
        return None
    if "MemTotal" not in found or "MemAvailable" not in found:
        return None
    return found["MemTotal"], found["MemAvailable"]


def server_low_below(total: int) -> int:
    return int(min(max(total * SERVER_LOW_SHARE, SERVER_LOW_LEAST), SERVER_LOW_MOST))


def _mb(value: int) -> str:
    return str(round(value / MIB))


@dataclass
class _Alert:
    """One condition: said once it held for a while, again after it was over."""

    since: float | None = None
    told: bool = False
    told_at: float | None = None

    def due(self, now: float) -> bool:
        return self.told_at is None or now - self.told_at >= REPEAT_SECONDS

    def tell(self, now: float) -> None:
        self.told, self.told_at = True, now

    def update(self, now: float, *, bad: bool, clear: bool) -> bool:
        """Whether to say it now."""
        if bad:
            self.since = now if self.since is None else self.since
            if not self.told and now - self.since >= HOLD_SECONDS and self.due(now):
                self.tell(now)
                return True
            return False
        self.since = None
        if clear:
            self.told = False
        return False


class MemoryWatch:
    """Reads memory use, keeps the latest reading and warns."""

    def __init__(
        self,
        *,
        runtime: MemoryRuntime,
        installed: InstalledAddonStore,
        notifications: NotificationStore | None,
        disks: Callable[[], Iterable[Path]] = tuple,
        meminfo: Callable[[], tuple[int, int] | None] = read_meminfo,
        clock: Callable[[], float] = time.time,
    ) -> None:
        self._runtime = runtime
        self._installed = installed
        self._notifications = notifications
        self._disks = disks
        self._meminfo = meminfo
        self._clock = clock
        self._lock = asyncio.Lock()
        self._task: asyncio.Task[None] | None = None
        self._read_at: float | None = None
        self._latest = MemoryUseOut(server=None, addons=None)
        #: The supervisor's time of the last reading: the next one asks what
        #: ran out of memory since then.
        self._since: int | None = None
        #: When each add-on last ran out, and the limit it had then: with
        #: another one, that is no news any more.
        self._ran_out: dict[str, tuple[float, int | None]] = {}
        self._server_alert = _Alert()
        self._disk_alert = _Alert()
        self._high_alerts: dict[str, _Alert] = {}
        self._out_alerts: dict[str, _Alert] = {}

    # ------------------------------------------------------------ reading

    def of(self, upstream_key: str) -> AddonMemoryOut | None:
        """The latest reading of one add-on."""
        for row in self._latest.addons or []:
            if row.upstream_key == upstream_key:
                return AddonMemoryOut(
                    used=row.used, limit=row.limit, high=row.high, ran_out_at=row.ran_out_at
                )
        return None

    async def current(self) -> MemoryUseOut:
        """The memory use now, at most :data:`FRESH_SECONDS` old."""
        async with self._lock:
            now = self._clock()
            if self._read_at is None or not 0 <= now - self._read_at < FRESH_SECONDS:
                await self._read(now)
            return self._latest

    def _ran_out_at(self, key: str, limit: int, now: float) -> float | None:
        at, then = self._ran_out.get(key, (None, None))
        if at is None or now - at >= RAN_OUT_SECONDS or then not in (None, limit):
            self._ran_out.pop(key, None)
            return None
        return at

    async def _report(self) -> MemoryReport | None:
        try:
            return await self._runtime.memory(since=self._since)
        except (SupervisorUnavailable, SupervisorRequestError) as exc:
            logger.debug("no memory report of the add-ons: %s", exc)
            return None

    def _read_disk(self) -> ServerDiskOut | None:
        """The disk that is closest to too little room."""
        found = read_disks(self._disks())
        if not found:
            return None
        disk = min(found, key=lambda one: one.free / max(low_below(one.total), 1))
        was = self._latest.disk is not None and self._latest.disk.low
        bound = low_below(disk.total) * (DISK_CLEAR if was else 1)
        return ServerDiskOut(total=disk.total, free=disk.free, low=disk.free < bound)

    async def _read(self, now: float) -> None:
        meminfo = self._meminfo()
        server = None
        if meminfo is not None:
            total, available = meminfo
            # Between the two bounds it stays what it was, so that a page does
            # not show and hide the warning with every reading.
            was = self._latest.server is not None and self._latest.server.low
            bound = server_low_below(total) * (SERVER_CLEAR if was else 1)
            server = ServerMemoryOut(total=total, available=available, low=available < bound)
        report = await self._report()
        rows: list[AddonMemoryRow] | None = None
        if report is not None:
            self._since = report.at
            by_key = {r.addon_key: r for r in self._installed.list() if r.addon_key is not None}
            limits = {addon.key: addon.limit for addon in report.addons}
            for key in report.out_of_memory:
                self._ran_out[key] = (now, limits.get(key))
            rows = [
                AddonMemoryRow(
                    upstream_key=by_key[addon.key].upstream_key,
                    name=by_key[addon.key].name,
                    used=addon.used,
                    limit=addon.limit,
                    high=addon.used >= addon.limit * ADDON_HIGH,
                    ran_out_at=self._ran_out_at(addon.key, addon.limit, now),
                )
                for addon in report.addons
                if addon.key in by_key
            ]
            rows.sort(key=lambda row: (-row.used, row.upstream_key))
            for key in report.out_of_memory:
                if key in by_key:
                    self._warn_ran_out(now, by_key[key].upstream_key, by_key[key].name)
            self._warn_addons(now, rows)
        disk = self._read_disk()
        self._latest = MemoryUseOut(server=server, addons=rows, disk=disk)
        self._read_at = now
        if disk is not None:
            self._warn_disk(now, disk)
        if server is not None:
            self._warn_server(now, server, rows or [])

    # ----------------------------------------------------------- warnings

    def _post(self, title: Text, body: Text, link: str) -> None:
        if self._notifications is None:
            return
        try:
            self._notifications.create(title=title, body=body, source="memory", link=link)
        except Exception:  # noqa: BLE001 - a warning must not end the watch
            logger.exception("could not post a memory warning")

    def _warn_ran_out(self, now: float, key: str, name: str) -> None:
        alert = self._out_alerts.setdefault(key, _Alert())
        if alert.due(now):
            alert.tell(now)
            self._post(_T.later("out_title", name=name), _T.later("out_body"), "/add-ons")

    def _warn_addons(self, now: float, rows: list[AddonMemoryRow]) -> None:
        running = {row.upstream_key for row in rows}
        for key, alert in self._high_alerts.items():
            if key not in running:
                alert.update(now, bad=False, clear=True)
        for row in rows:
            alert = self._high_alerts.setdefault(row.upstream_key, _Alert())
            if alert.update(now, bad=row.high, clear=row.used < row.limit * ADDON_CLEAR):
                self._post(
                    _T.later("addon_title", name=row.name),
                    _T.later("addon_body", used=_mb(row.used), limit=_mb(row.limit)),
                    "/add-ons",
                )

    def _warn_server(self, now: float, server: ServerMemoryOut, rows: list[AddonMemoryRow]) -> None:
        if not self._server_alert.update(now, bad=server.low, clear=not server.low):
            return
        numbers = {"free": _mb(server.available), "total": _mb(server.total)}
        body = (
            _T.later("server_body_addon", name=rows[0].name, used=_mb(rows[0].used), **numbers)
            if rows
            else _T.later("server_body", **numbers)
        )
        self._post(_T.later("server_title"), body, "/")

    def _warn_disk(self, now: float, disk: ServerDiskOut) -> None:
        if self._disk_alert.update(now, bad=disk.low, clear=not disk.low):
            self._post(
                _T.later("disk_title"),
                _T.later("disk_body", free=_mb(disk.free), total=str(round(disk.total / GIB))),
                "/",
            )

    # ---------------------------------------------------------- lifecycle

    async def start(self) -> None:
        if self._task is None:
            self._task = asyncio.create_task(self._run())

    async def _run(self) -> None:
        while True:
            try:
                async with self._lock:
                    await self._read(self._clock())
            except Exception:  # noqa: BLE001 - the next reading may work
                logger.exception("could not read the memory use")
            await asyncio.sleep(READ_SECONDS)

    async def aclose(self) -> None:
        if self._task is not None:
            self._task.cancel()
            with contextlib.suppress(asyncio.CancelledError):
                await self._task
            self._task = None


def build_memory_use_router(watch: MemoryWatch) -> APIRouter:
    router = APIRouter(tags=["memory-use"])

    @router.get("/api/memory-use", response_model=MemoryUseOut)
    async def memory_use() -> MemoryUseOut:
        """How much memory the server and each running add-on use, and how
        much disk space is left."""
        return await watch.current()

    return router


__all__ = [
    "AddonMemoryRow",
    "MemoryUseOut",
    "MemoryWatch",
    "ServerDiskOut",
    "ServerMemoryOut",
    "build_memory_use_router",
    "read_meminfo",
    "server_low_below",
]
