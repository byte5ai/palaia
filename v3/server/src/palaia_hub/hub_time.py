"""The hub's time zone (issue #1365) and ``/api/timezone``.

A schedule says a clock time ("every day at 7:00"), and a clock time needs a
zone. The container has none set, so it runs in UTC, and "7:00" was 8 or 9
o'clock in Germany. ``timezone`` in ``config.yaml`` names the zone every
schedule is read in: the palaia agents' (unless one names its own) and the
time memories are tidied up.

Without the setting a schedule stays in the server's own zone, as before:
updating palaia moves nobody's jobs. The dashboard shows the zone and its
current time next to every schedule and offers the browser's zone.
"""

from __future__ import annotations

import logging
import threading
from collections.abc import Callable
from datetime import UTC, datetime
from pathlib import Path
from zoneinfo import ZoneInfo, ZoneInfoNotFoundError

from fastapi import APIRouter, HTTPException
from pydantic import BaseModel, ConfigDict

from .i18n import define_messages

logger = logging.getLogger("palaia_hub.hub_time")

_T = define_messages(
    "hub_time",
    {
        "en": {
            "unknown": "palaia does not know the time zone {zone}. Use a name such as "
            "Europe/Berlin.",
        },
        "de": {
            "unknown": "palaia kennt die Zeitzone {zone} nicht. Nimm einen Namen wie "
            "Europe/Berlin.",
        },
        "es": {
            "unknown": "palaia no conoce la zona horaria {zone}. Usa un nombre como Europe/Berlin.",
        },
        "fr": {
            "unknown": "palaia ne connaît pas le fuseau horaire {zone}. Utilise un nom comme "
            "Europe/Berlin.",
        },
        "it": {
            "unknown": "palaia non conosce il fuso orario {zone}. Usa un nome come Europe/Berlin.",
        },
    },
)


def zone_named(name: str) -> ZoneInfo:
    """The zone ``name``; raises :class:`ValueError` with a plain reason."""
    try:
        return ZoneInfo(name)
    except (ZoneInfoNotFoundError, ValueError, OSError) as exc:
        raise ValueError(_T("unknown", zone=name)) from exc


class HubTime:
    """The zone every schedule without its own is read in."""

    def __init__(self, config_path: Path, name: str | None = None) -> None:
        self._config_path = config_path
        self._lock = threading.Lock()
        self._name = name
        self._zone = zone_named(name) if name else None
        #: Called after a change, so that no schedule makes up for a time
        #: that only passed because the zone moved.
        self.on_change: list[Callable[[], None]] = []

    @property
    def name(self) -> str | None:
        """The chosen zone, ``None`` while the server's own applies."""
        return self._name

    def zone(self) -> ZoneInfo | None:
        return self._zone

    def now(self) -> datetime:
        return datetime.now(UTC).astimezone(self._zone)

    def set(self, name: str | None) -> None:
        """Choose the zone and keep it in ``config.yaml``; applies at once."""
        from .modes.patch import patch_config_values

        zone = zone_named(name) if name else None
        with self._lock:
            if (name or None) == self._name:
                return
            patch_config_values(self._config_path, {"timezone": name or None})
            self._name, self._zone = name or None, zone
        for told in self.on_change:
            try:
                told()
            except Exception:  # noqa: BLE001 - the zone is saved either way
                logger.exception("a schedule could not follow the new time zone")


class TimezoneOut(BaseModel):
    #: The chosen zone, ``null`` while the server's own applies.
    timezone: str | None
    #: The zone schedules are read in now, by name.
    zone: str
    #: The time there, with its offset.
    now: str


class TimezoneIn(BaseModel):
    model_config = ConfigDict(extra="forbid")

    timezone: str | None


def _out(time: HubTime) -> TimezoneOut:
    now = time.now()
    return TimezoneOut(
        timezone=time.name,
        zone=time.name or now.tzname() or "UTC",
        now=now.isoformat(timespec="seconds"),
    )


def build_timezone_router(time: HubTime) -> APIRouter:
    router = APIRouter(tags=["timezone"])

    @router.get("/api/timezone")
    async def read_timezone() -> TimezoneOut:
        return _out(time)

    @router.put("/api/timezone")
    async def set_timezone(body: TimezoneIn) -> TimezoneOut:
        """Choose the zone schedules are read in; ``null`` is the server's."""
        try:
            time.set(body.timezone)
        except ValueError as exc:
            raise HTTPException(status_code=400, detail=str(exc)) from exc
        return _out(time)

    return router


__all__ = ["HubTime", "TimezoneIn", "TimezoneOut", "build_timezone_router", "zone_named"]
