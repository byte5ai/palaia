"""Original created/updated times of an imported item.

Git records *when* a note was imported; the time the knowledge itself was
written must therefore land in the note's frontmatter (``created`` /
``modified``), where recency ranking reads it (format spec §2.1).
Every source resolves it in the same order (issue #740):

1. the item's own frontmatter — ``created`` / ``date`` for the creation
   time, ``updated`` / ``modified`` for the last change;
2. a field of the tool's own format, passed in by the source
   (``updated_at`` of a Codex thread, ``filed_at`` of a MemPalace drawer, …);
3. a date in the file name (``memory/2026-12-08.md``,
   ``journals/2026_12_08.md``);
4. the file's modification time.

A last change can't predate the creation: when it does, a guessed creation
time (file name, mtime) gives way to a stated last change, otherwise the
creation time wins (issue #764).

Values are normalised to ISO 8601 UTC (``2026-12-08T09:30:00Z``, the
engine's canonical form). When the conversion had to assume something — a
bare date, a time without a zone — the source's own text is kept as well
(:attr:`SourceTime.original`), and a value that is no time at all is kept
verbatim (:attr:`SourceTimes.unparsed`) while the order moves on.
"""

from __future__ import annotations

import re
from collections.abc import Mapping
from dataclasses import dataclass, field
from datetime import UTC, date, datetime
from email.utils import parsedate_to_datetime
from typing import TYPE_CHECKING, Any

if TYPE_CHECKING:
    from .items import SourceItem

#: Frontmatter keys read for each time, in order.
CREATED_KEYS: tuple[str, ...] = ("created", "date")
UPDATED_KEYS: tuple[str, ...] = ("updated", "modified")

#: The origin of a creation time taken from the stated last change, when
#: the only creation time found was a guess from after that change.
FROM_UPDATED = "updated"

#: Origins whose value is a guess rather than a recorded time; the note's
#: ``import`` provenance names them so a reviewer can tell.
WEAK_ORIGINS = frozenset({"filename", "mtime", FROM_UPDATED})

_FILENAME_DATE_RE = re.compile(r"(?<!\d)(\d{4})([-_.])(\d{2})\2(\d{2})(?!\d)")
_SLASH_DATE_RE = re.compile(r"^(\d{4})/(\d{2})/(\d{2})")
_EPOCH_RE = re.compile(r"^\d{9,13}(?:\.\d+)?$")
#: Epoch values above this are milliseconds (1973 in ms; 5138 in seconds).
_EPOCH_MS_THRESHOLD = 100_000_000_000
_MIN_YEAR, _MAX_YEAR = 1970, 2200


@dataclass(frozen=True, slots=True)
class SourceTime:
    """One resolved time: canonical value, where it came from, and the
    source's own text when the conversion assumed a zone or a time of day."""

    #: ISO 8601 UTC, seconds precision, ``Z`` suffix.
    value: str
    #: ``frontmatter:<key>``, ``tool:<field>``, ``filename``, ``mtime``, or
    #: ``updated`` for a creation time no later than the stated last change.
    origin: str
    #: The source's own text, kept when the conversion was ambiguous.
    original: str | None = None


@dataclass(frozen=True, slots=True)
class SourceTimes:
    """The created and updated time of one item, after the shared order."""

    created: SourceTime | None = None
    updated: SourceTime | None = None
    #: ``origin -> raw text`` of values that were present but no readable time.
    unparsed: Mapping[str, str] = field(default_factory=dict)

    def provenance(self) -> dict[str, Any]:
        """The ``import`` frontmatter keys that keep what normalisation lost."""
        meta: dict[str, Any] = {}
        for label, moment in (("created", self.created), ("updated", self.updated)):
            if moment is None:
                continue
            if moment.original is not None:
                meta[f"{label}_original"] = moment.original
            if moment.origin in WEAK_ORIGINS:
                meta[f"{label}_from"] = moment.origin
        for origin, raw in self.unparsed.items():
            meta.setdefault("unparsed_times", {})[origin] = raw
        return meta


def normalize_time(raw: Any) -> tuple[str | None, bool]:
    """Normalise one source value to ISO 8601 UTC.

    Returns ``(value, ambiguous)``: ``value`` is ``None`` when ``raw`` is no
    readable time; ``ambiguous`` is true when the conversion assumed
    something (a bare date read as midnight UTC, a zone-less time read as
    UTC), so the caller keeps the original text too.
    """
    if raw is None or isinstance(raw, bool):
        return None, False
    if isinstance(raw, datetime):
        return _from_datetime(raw)
    if isinstance(raw, date):
        return _canonical(datetime(raw.year, raw.month, raw.day, tzinfo=UTC)), True
    if isinstance(raw, int | float):
        return _from_epoch(float(raw)), False
    if not isinstance(raw, str):
        return None, False
    text = raw.strip()
    if not text:
        return None, False
    if _EPOCH_RE.match(text):
        return _from_epoch(float(text)), False
    iso = _SLASH_DATE_RE.sub(r"\1-\2-\3", text)
    try:
        parsed = datetime.fromisoformat(iso)
    except ValueError:
        parsed = None
    if parsed is not None:
        value, ambiguous = _from_datetime(parsed)
        if len(iso) <= 10:  # a bare date: no time of day, no zone
            ambiguous = True
        return value, ambiguous
    try:
        mailed = parsedate_to_datetime(text)
    except (TypeError, ValueError, IndexError):
        return None, False
    return _from_datetime(mailed)


def filename_date(path: str) -> str | None:
    """The ``YYYY-MM-DD`` date in a file name (``-``, ``_`` or ``.`` separated)."""
    name = path.rsplit("/", 1)[-1]
    match = _FILENAME_DATE_RE.search(name)
    if match is None:
        return None
    year, _, month, day = match.groups()
    try:
        date(int(year), int(month), int(day))
    except ValueError:
        return None
    return f"{year}-{month}-{day}"


def source_times(
    item: SourceItem,
    frontmatter: Mapping[str, Any] | None = None,
    *,
    tool_created: tuple[str, Any] | None = None,
    tool_updated: tuple[str, Any] | None = None,
    use_filename: bool = True,
) -> SourceTimes:
    """Resolve an item's created/updated time in the shared order.

    ``tool_created`` / ``tool_updated`` are ``(field name, raw value)`` from
    the source's own format; pass ``use_filename=False`` for a source whose
    file names carry dates that are not the item's date.
    """
    unparsed: dict[str, str] = {}
    front = frontmatter or {}
    file_date = filename_date(item.path) if use_filename else None

    def resolve(keys: tuple[str, ...], tool: tuple[str, Any] | None) -> SourceTime | None:
        candidates: list[tuple[str, Any]] = [
            (f"frontmatter:{key}", front[key]) for key in keys if front.get(key) is not None
        ]
        if tool is not None and tool[1] is not None:
            candidates.append((f"tool:{tool[0]}", tool[1]))
        if file_date is not None:
            candidates.append(("filename", file_date))
        for origin, raw in candidates:
            value, ambiguous = normalize_time(raw)
            if value is None:
                unparsed.setdefault(origin, _text(raw))
                continue
            return SourceTime(
                value=value, origin=origin, original=_text(raw) if ambiguous else None
            )
        if item.mtime is not None:
            return SourceTime(value=_canonical(item.mtime), origin="mtime")
        return None

    created = resolve(CREATED_KEYS, tool_created)
    updated = resolve(UPDATED_KEYS, tool_updated)
    if created is not None and updated is not None and updated.value < created.value:
        # A change cannot predate the creation, so one of the two gives way.
        # A guess (a date in the file name, the mtime) never overrides a time
        # the item or its tool states (#764): a copied file's mtime is no
        # reason to move a stated last change. The creation is then no later
        # than that change. Otherwise the creation time wins, as it came
        # first in the order.
        if created.origin in WEAK_ORIGINS and updated.origin not in WEAK_ORIGINS:
            created = SourceTime(value=updated.value, origin=FROM_UPDATED)
        else:
            updated = created
    return SourceTimes(created=created, updated=updated, unparsed=unparsed)


def _from_datetime(moment: datetime) -> tuple[str | None, bool]:
    if moment.year < _MIN_YEAR or moment.year > _MAX_YEAR:
        return None, False
    if moment.utcoffset() is None:
        return _canonical(moment.replace(tzinfo=UTC)), True
    return _canonical(moment), False


def _from_epoch(seconds: float) -> str | None:
    if seconds >= _EPOCH_MS_THRESHOLD:
        seconds /= 1000
    try:
        moment = datetime.fromtimestamp(seconds, tz=UTC)
    except (OverflowError, OSError, ValueError):
        return None
    if moment.year < _MIN_YEAR or moment.year > _MAX_YEAR:
        return None
    return _canonical(moment)


def _canonical(moment: datetime) -> str:
    utc = moment.astimezone(UTC).replace(microsecond=0)
    return utc.isoformat().replace("+00:00", "Z")


def _text(raw: Any) -> str:
    if isinstance(raw, datetime | date):
        return raw.isoformat()
    return str(raw)


__all__ = [
    "CREATED_KEYS",
    "FROM_UPDATED",
    "UPDATED_KEYS",
    "WEAK_ORIGINS",
    "SourceTime",
    "SourceTimes",
    "filename_date",
    "normalize_time",
    "source_times",
]
