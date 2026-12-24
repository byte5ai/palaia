"""Data of removed add-ons that palaia kept (owner decision 2026-12-23).

Removing an add-on keeps its data unless the owner chooses to delete it:
a container add-on's named volume (its portfolio, watchlists, browser
sign-ins …) outlives the add-on. Installing the same add-on again uses it
again, because the volume is named by the add-on's key, which comes from
the entry id (:func:`palaia_hub.market.install._derive_upstream_key`). This
store remembers which removed add-on a kept volume belongs to, so the
dashboard can name it and delete it later. The volume itself is the
truth: a record whose volume is gone is dropped when listed.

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
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

from ..config import palaia_home
from ..state import StateFile

KEPT_DATA_RELATIVE_PATH = "market_kept_data.json"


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
    #: Names this removal, and no other of the same add-on.
    removal_id: str = field(default_factory=_new_removal_id)

    def to_json(self) -> dict[str, Any]:
        return {
            "addon_key": self.addon_key,
            "entry_id": self.entry_id,
            "name": self.name,
            "removed_at": self.removed_at,
            "removal_id": self.removal_id,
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
                removal_id=str(data.get("removal_id") or _older_removal_id(addon_key, removed_at)),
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
            fix="Fix: restore the file from a backup, or remove it; the data stays on the "
            "server, and installing the add-on again uses it again.",
        )
        with self._state.lock:
            self._state.sweep()

    def put(self, record: KeptData) -> None:
        with self._state.lock:
            records = self._state.load()
            records[record.addon_key] = record
            self._state.save(records)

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


__all__ = ["KEPT_DATA_RELATIVE_PATH", "KeptData", "KeptDataStore"]
