"""Cron-style schedules for palaia agents (SPEC-704 "triggers: schedule").

Five fields, the way crontab(5) spells them: minute, hour, day of month,
month, day of week. Each field is ``*``, a number, a range ``a-b``, a step
``*/n`` or ``a-b/n``, or a comma list of those. Day of week runs 0-7 with
both 0 and 7 meaning Sunday. When both day fields are restricted, a day
matches if either does (crontab's own rule). The shortcuts ``@hourly``,
``@daily``, ``@weekly`` and ``@monthly`` are accepted too.

No dependency: palaia needs "the next time this fires after t" and nothing
else, so this module is that one function over a parsed spec.
"""

from __future__ import annotations

from dataclasses import dataclass
from datetime import datetime, timedelta
from zoneinfo import ZoneInfo, ZoneInfoNotFoundError

_SHORTCUTS = {
    "@hourly": "0 * * * *",
    "@daily": "0 0 * * *",
    "@midnight": "0 0 * * *",
    "@weekly": "0 0 * * 0",
    "@monthly": "0 0 1 * *",
}

_BOUNDS = (
    ("minute", 0, 59),
    ("hour", 0, 23),
    ("day of month", 1, 31),
    ("month", 1, 12),
    ("day of week", 0, 7),
)

#: How far ahead :meth:`CronSchedule.next_after` looks before deciding a
#: schedule never fires (``0 0 30 2 *`` — February 30th).
_HORIZON_DAYS = 366 * 5


class CronError(ValueError):
    """A schedule that cannot be read; the message says what is wrong."""


def _parse_field(text: str, name: str, low: int, high: int) -> frozenset[int]:
    values: set[int] = set()
    for part in text.split(","):
        part = part.strip()
        if not part:
            raise CronError(f"the {name} field has an empty list entry.")
        step = 1
        if "/" in part:
            base, _, step_text = part.partition("/")
            if not step_text.isdigit() or int(step_text) < 1:
                raise CronError(f"the {name} field has a bad step {part!r}.")
            step = int(step_text)
        else:
            base = part
        if base == "*":
            start, end = low, high
        elif "-" in base:
            first, _, last = base.partition("-")
            if not (first.isdigit() and last.isdigit()):
                raise CronError(f"the {name} field has a bad range {part!r}.")
            start, end = int(first), int(last)
        elif base.isdigit():
            start = end = int(base)
            if "/" in part:
                end = high
        else:
            raise CronError(f"the {name} field has {part!r}, which is not a number.")
        if start < low or end > high or start > end:
            raise CronError(f"the {name} field must stay within {low}-{high} (got {part!r}).")
        values.update(range(start, end + 1, step))
    return frozenset(values)


@dataclass(frozen=True)
class CronSchedule:
    """One parsed schedule; :meth:`next_after` is what the scheduler asks."""

    expression: str
    minutes: frozenset[int]
    hours: frozenset[int]
    days: frozenset[int]
    months: frozenset[int]
    weekdays: frozenset[int]
    day_restricted: bool
    weekday_restricted: bool

    @classmethod
    def parse(cls, expression: str) -> CronSchedule:
        text = " ".join(expression.split())
        spelled = _SHORTCUTS.get(text.lower(), text)
        fields = spelled.split(" ")
        if len(fields) != 5:
            raise CronError(
                f"{expression!r} is not a schedule: it needs five fields (minute hour "
                "day-of-month month day-of-week), e.g. '0 7 * * *' for every day at 7:00, "
                "or one of @hourly, @daily, @weekly, @monthly."
            )
        parsed = [
            _parse_field(value, name, low, high)
            for value, (name, low, high) in zip(fields, _BOUNDS, strict=True)
        ]
        weekdays = frozenset(0 if day == 7 else day for day in parsed[4])
        return cls(
            expression=text,
            minutes=parsed[0],
            hours=parsed[1],
            days=parsed[2],
            months=parsed[3],
            weekdays=weekdays,
            day_restricted=fields[2] != "*",
            weekday_restricted=fields[4] != "*",
        )

    def _day_matches(self, day: datetime) -> bool:
        if day.month not in self.months:
            return False
        dom = day.day in self.days
        # Python: Monday is 0; cron: Sunday is 0.
        dow = (day.weekday() + 1) % 7 in self.weekdays
        if self.day_restricted and self.weekday_restricted:
            return dom or dow
        if self.day_restricted:
            return dom
        if self.weekday_restricted:
            return dow
        return True

    def next_after(self, moment: datetime, tz: ZoneInfo | None = None) -> datetime | None:
        """The first time strictly after ``moment`` this schedule fires.

        Computed in ``tz`` (the server's own local zone when omitted),
        returned timezone-aware. ``None`` when it never fires within five
        years.
        """
        local = moment.astimezone(tz)
        start = (local + timedelta(minutes=1)).replace(second=0, microsecond=0)
        day = start.replace(hour=0, minute=0)
        for _ in range(_HORIZON_DAYS):
            if self._day_matches(day):
                for hour in sorted(self.hours):
                    for minute in sorted(self.minutes):
                        candidate = day.replace(hour=hour, minute=minute)
                        if candidate >= start:
                            # A wall-clock time inside a DST gap still fires
                            # once; ``fold`` keeps an ambiguous one single.
                            return candidate
            day = (day + timedelta(days=1)).replace(hour=0, minute=0)
        return None


def parse_timezone(name: str | None) -> ZoneInfo | None:
    """The zone named ``name``, or ``None`` for the hub's own local time."""
    if not name:
        return None
    try:
        return ZoneInfo(name)
    except (ZoneInfoNotFoundError, ValueError) as exc:
        raise CronError(
            f"{name!r} is not a time zone palaia knows. Fix: use an IANA name such as "
            "'Europe/Berlin', or leave it empty for the server's own time zone."
        ) from exc


__all__ = ["CronError", "CronSchedule", "parse_timezone"]
