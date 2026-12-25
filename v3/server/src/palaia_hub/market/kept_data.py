"""Data of removed add-ons that palaia kept (owner decision 2026-12-23).

Removing an add-on keeps its data unless the owner chooses to delete it:
a container add-on's named volume (its portfolio, watchlists, browser
sign-ins …) outlives the add-on. Installing the same add-on again uses it
again. The volume is named by the add-on's key, which several entry ids can
share (``acme.tool`` and ``acme-tool``), so the name says nothing about whose
data it holds. This store does: it remembers which removed add-on a kept
volume belongs to, by its entry id and where it came from. Only that add-on
gets it again (:func:`is_same_addon`, the one rule for whose data and keys
these are, also for an update); for every other one the owner deletes it
first.

The volume itself is the truth, not this file, which a restored backup takes
back to an earlier day: the supervisor labels every volume with an id when it
creates it, and a record holds for that very volume only
(:func:`proves_volume`). A record whose volume is gone is dropped when
listed; one whose volume is another by now says nothing about whose it is,
and becomes a record of data palaia does not know the add-on of.

Every removal has an id of its own (``removal_id``). The key and the volume
name come back with every install of the same add-on, so they do not say
*which* data an old view shows; the id does, and only the removal it names
is ever deleted (rc24 review M5).

The file is a SPEC-707 state file like the list of installed add-ons.
"""

from __future__ import annotations

import hashlib
import json
import secrets
import time
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any, Protocol

from ..config import palaia_home
from ..state import StateFile
from ..supervisor.service import DataVolume
from .models import MarketEntry
from .official import OFFICIAL_IMAGE_PREFIX

KEPT_DATA_RELATIVE_PATH = "market_kept_data.json"


def _repository(image: str) -> str:
    """An image reference without its tag and digest."""
    name = image.partition("@")[0]
    folder, slash, last = name.rpartition("/")
    return f"{folder}{slash}{last.partition(':')[0]}"


def _same_image(installed_ref: str | None, entry: MarketEntry) -> bool:
    return installed_ref is not None and _repository(installed_ref) == _repository(
        entry.source.value
    )


class _Installed(Protocol):
    @property
    def entry_id(self) -> str: ...
    @property
    def provenance(self) -> str | None: ...
    @property
    def installed_ref(self) -> str | None: ...


def was_official(add_on: _Installed) -> bool:
    """Until rc23 palaia's own add-ons were recorded as ``curated``."""
    return add_on.provenance == "curated" and (add_on.installed_ref or "").startswith(
        OFFICIAL_IMAGE_PREFIX
    )


def is_same_addon(add_on: _Installed, entry: MarketEntry) -> bool:
    """Whether ``entry`` lists ``add_on`` itself, installed or removed, and
    not something else under its id: the one rule for whose data and keys
    these are, for the offer of an update, the update and the takeover of
    kept data.

    The same entry id from the same source. palaia's own add-ons are the ones
    its signed catalog lists, which may move them to another image; any other
    source could give the same id to something else, so there the image must
    come from the same repository too, whatever its version."""
    if add_on.provenance is None or add_on.entry_id != entry.id:
        return False
    same_image = _same_image(add_on.installed_ref, entry)
    if entry.provenance == "official":
        return add_on.provenance == "official" or same_image or was_official(add_on)
    return add_on.provenance == entry.provenance and same_image


def proves_volume(known: str | None, found: DataVolume) -> bool:
    """Whether the data volume ``found`` is the one a record knows by the id
    ``known``.

    A volume without an id is older than the supervisor that gives them, so
    a record of a volume without one (or from a time before ids) still means
    that volume: every later one has an id."""
    return found.id == known or (known is None and found.id == "")


def _optional_text(value: object) -> str | None:
    if value is not None and not isinstance(value, str):
        raise ValueError("where it came from or its volume is not text")
    return value


def _new_removal_id() -> str:
    return secrets.token_hex(16)


def _older_removal_id(addon_key: str, removed_at: float) -> str:
    """The id of a record written without one (rc23, or rc23 after a
    downgrade): the same at every read, another one for another removal."""
    return hashlib.sha256(f"{addon_key}\0{removed_at!r}".encode()).hexdigest()[:32]


@dataclass(frozen=True, slots=True)
class KeptData:
    """The data volume a removed add-on left behind."""

    #: The supervisor's key: it names the volume.
    addon_key: str
    entry_id: str
    #: The add-on's name when it was removed.
    name: str
    removed_at: float
    #: Where the add-on came from (its install record's provenance and the
    #: image it ran). ``None`` when palaia cannot tell whose data it is; then
    #: ``entry_id`` may be empty too.
    provenance: str | None = None
    installed_ref: str | None = None
    #: Names this removal, and no other of the same add-on.
    removal_id: str = field(default_factory=_new_removal_id)
    #: The id of the volume, as in the add-on's install record.
    volume: str | None = None

    @classmethod
    def of_nobody(cls, addon_key: str, volume: DataVolume) -> KeptData:
        """The data in ``volume``, which palaia cannot tell the add-on of:
        listed, so the owner can delete it, and never handed out."""
        return cls(
            addon_key=addon_key,
            entry_id="",
            name=volume.owner or addon_key,
            removed_at=time.time(),
            volume=volume.id,
        )

    def to_json(self) -> dict[str, Any]:
        return {
            "addon_key": self.addon_key,
            "entry_id": self.entry_id,
            "name": self.name,
            "removed_at": self.removed_at,
            "provenance": self.provenance,
            "installed_ref": self.installed_ref,
            "removal_id": self.removal_id,
            "volume": self.volume,
        }

    @classmethod
    def from_json(cls, data: object) -> KeptData:
        if not isinstance(data, dict):
            raise ValueError("a record is not a JSON object")
        try:
            addon_key = str(data["addon_key"])
            removed_at = float(data["removed_at"])
            return cls(
                addon_key=addon_key,
                entry_id=str(data["entry_id"]),
                name=str(data["name"]),
                removed_at=removed_at,
                provenance=_optional_text(data.get("provenance")),
                installed_ref=_optional_text(data.get("installed_ref")),
                removal_id=str(data.get("removal_id") or _older_removal_id(addon_key, removed_at)),
                volume=_optional_text(data.get("volume")),
            )
        except (KeyError, TypeError, ValueError) as exc:
            raise ValueError(f"a record is incomplete ({exc})") from exc


def _parse(raw: bytes) -> dict[str, KeptData]:
    data = json.loads(raw.decode("utf-8"))
    if not isinstance(data, dict):
        raise ValueError("it is not a JSON object")
    records: dict[str, KeptData] = {}
    for key, value in data.items():
        record = KeptData.from_json(value)
        if record.addon_key != key:
            raise ValueError(f"the record under {key!r} names another add-on")
        records[key] = record
    return records


def _dump(records: dict[str, KeptData]) -> bytes:
    return json.dumps({k: records[k].to_json() for k in sorted(records)}).encode("utf-8")


def doubt_restored(home: Path) -> None:
    """For a backup unpacked into ``home``: a record that does not name its
    volume by an id proves nothing any more, because the volumes are not part
    of the backup and may be others by now. Its data is listed as nobody's.
    A file that cannot be read is left for the hub's start to report."""
    path = home / KEPT_DATA_RELATIVE_PATH
    try:
        records = _parse(path.read_bytes())
    except (OSError, ValueError):
        return
    doubted = {
        key: record
        if record.volume is not None
        else KeptData.of_nobody(key, DataVolume(exists=None))
        for key, record in records.items()
    }
    if doubted != records:
        path.write_bytes(_dump(doubted))


class KeptDataStore:
    """The kept data of removed add-ons, keyed by ``addon_key``."""

    def __init__(self, path: Path | None = None) -> None:
        self.path = path or (palaia_home() / KEPT_DATA_RELATIVE_PATH)
        self._state: StateFile[dict[str, KeptData]] = StateFile(
            self.path,
            what="the list of data kept from removed add-ons",
            parse=_parse,
            dump=_dump,
            default=dict,
            fix="Fix: restore the file from a backup. Without one, remove it: the data stays "
            "on the server, but palaia no longer knows whose it is and asks you to delete it "
            "before you install that add-on again.",
        )
        with self._state.lock:
            self._state.sweep()

    def put(self, record: KeptData, *, instead_of: str | None = None) -> bool:
        """Write ``record``; with ``instead_of`` only in place of the record
        of that removal."""
        with self._state.lock:
            records = self._state.load()
            if instead_of is not None:
                there = records.get(record.addon_key)
                if there is None or there.removal_id != instead_of:
                    return False
            records[record.addon_key] = record
            self._state.save(records)
        return True

    def get(self, addon_key: str) -> KeptData | None:
        with self._state.lock:
            return self._state.load().get(addon_key)

    def list(self) -> list[KeptData]:
        with self._state.lock:
            records = self._state.load()
        return sorted(records.values(), key=lambda record: (-record.removed_at, record.addon_key))

    def delete(self, addon_key: str, *, removal_id: str | None = None) -> bool:
        """Forget the record of ``addon_key``; with ``removal_id`` only if it
        is still that removal's."""
        with self._state.lock:
            records = self._state.load()
            record = records.get(addon_key)
            if record is None or removal_id not in (None, record.removal_id):
                return False
            del records[addon_key]
            self._state.save(records)
        return True


__all__ = [
    "KEPT_DATA_RELATIVE_PATH",
    "KeptData",
    "KeptDataStore",
    "doubt_restored",
    "is_same_addon",
    "proves_volume",
    "was_official",
]
