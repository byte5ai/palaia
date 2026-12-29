"""Bookkeeping for what the marketplace has installed (SPEC-304 #1/#4).

One JSON file, one record per installed add-on — deliberately not a
second source of truth for *whether* an add-on is mounted (that is
:class:`~palaia_hub.upstream.service.UpstreamService`'s job, keyed the
same way); this store only remembers what an
:class:`~palaia_hub.upstream.models.UpstreamConfig` alone cannot: which
marketplace entry it came from, what its ``source`` looked like at
install time (to detect "the curated index now lists a newer image" —
deliverable #4's update surface), and — for a container — the deterministic
name its ``docker run`` was given, so uninstall can remove it by name even
if the upstream registry entry is already gone.

The file is a SPEC-707 state file: written aside, synced, read back and
renamed into place; a read error is never taken as "nothing installed",
and a file palaia did not write locks the store with a plain message
instead of being overwritten with fewer records (#995). An install or
update records what it is about to start (:class:`PendingChange`) before
it starts it, so a process end is finished or undone at the next start
instead of leaving an untracked container (#994).
"""

from __future__ import annotations

import json
import math
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

from ..config import palaia_home
from ..state import StateFile

INSTALLED_RELATIVE_PATH = "market_installed.json"


@dataclass(frozen=True, slots=True)
class ApprovedContainer:
    """How the owner approved a container add-on to run, apart from its
    image and settings (rc16 review H4.3): the ports it listens on, the
    path of its MCP server and the rights it was given. A failed update
    starts the previous version again from exactly this, never from what
    the listing says by then."""

    port: int
    web_port: int | None
    path: str
    network: bool
    writable_root: bool
    #: The memory limit in MiB (#1351); ``None``: the supervisor's own.
    memory_mb: int | None = None

    def to_json(self) -> dict[str, Any]:
        return {
            "port": self.port,
            "web_port": self.web_port,
            "path": self.path,
            "network": self.network,
            "writable_root": self.writable_root,
            "memory_mb": self.memory_mb,
        }

    @classmethod
    def from_json(cls, data: Any) -> ApprovedContainer | None:
        if not isinstance(data, dict):
            return None
        try:
            web_port = data.get("web_port")
            memory_mb = data.get("memory_mb")
            return cls(
                port=int(data["port"]),
                web_port=None if web_port is None else int(web_port),
                path=str(data["path"]),
                network=bool(data["network"]),
                writable_root=bool(data["writable_root"]),
                memory_mb=None if memory_mb is None else int(memory_mb),
            )
        except (KeyError, TypeError, ValueError):
            return None


def _approved(raw: object) -> ApprovedContainer | None:
    """``approved`` as stored; :class:`ValueError` for one palaia did not write."""
    if raw is None:
        return None
    approved = ApprovedContainer.from_json(raw)
    if approved is None:
        raise ValueError("an approved runtime is not one")
    return approved


def _text(data: dict[str, Any], key: str, *, optional: bool = False) -> Any:
    value = data.get(key)
    if value is None and optional:
        return None
    if not isinstance(value, str):
        raise ValueError(f"its {key!r} is not text")
    return value


def _schema(data: dict[str, Any]) -> dict[str, Any] | None:
    """``config_schema`` as stored; :class:`ValueError` for one palaia did not write."""
    value = data.get("config_schema")
    if value is not None and not isinstance(value, dict):
        raise ValueError("its 'config_schema' is not an object")
    return value


def _list_of_names(data: dict[str, Any], key: str) -> tuple[str, ...]:
    value = data.get(key) or []
    if not isinstance(value, list) or not all(isinstance(v, str) for v in value):
        raise ValueError(f"its {key!r} is not a list of names")
    return tuple(value)


def _names(data: dict[str, Any], key: str) -> dict[str, str]:
    value = data.get(key) or {}
    if not isinstance(value, dict) or not all(
        isinstance(k, str) and isinstance(v, str) for k, v in value.items()
    ):
        raise ValueError(f"its {key!r} is not a map of names")
    return dict(value)


#: What a :class:`PendingChange` can be.
PENDING_ACTIONS = ("install", "update", "settings")


@dataclass(frozen=True, slots=True)
class PendingChange:
    """An install, update or settings change that started and is not
    committed yet (#994, #844).

    Written into the record before the add-on's container is started, so
    the hub's next start knows what may be running: the container of an
    install that never finished is removed, and an update or a settings
    change is completed only if the running container (for a remote
    add-on: its server's configuration) is exactly the one it started.
    """

    #: ``install``, ``update`` or ``settings``.
    action: str
    image: str | None
    #: The fingerprint of the spec it starts (the supervisor's label).
    spec: str | None
    approved: ApprovedContainer | None
    installed_ref: str
    plain_env: dict[str, str] = field(default_factory=dict)
    secret_env: dict[str, str] = field(default_factory=dict)
    #: Install only: the add-on's data was there before this attempt, so an
    #: undo keeps it (#996).
    keep_data: bool = True
    #: The settings form of the version the change starts (#844).
    config_schema: dict[str, Any] | None = None
    #: A remote add-on's settings change: the setting its server gets as
    #: its key once the change is committed, kept even while that setting
    #: is cleared (#1092).
    auth_env: str | None = None
    #: A remote add-on's settings change: its server's headers and key
    #: before the change, so an undo the next start finishes puts back
    #: exactly them (#1092).
    previous: dict[str, Any] | None = None
    #: The change failed and is being undone (#1092): the next start puts
    #: the settings before it back instead of completing it.
    undo: bool = False
    #: Secret names the old settings used that completing the change must
    #: not delete (#1242): an add-on's own route credentials whose copy in
    #: the network route was not confirmed stay in the store.
    keep_secrets: tuple[str, ...] = ()
    #: An update's new version takes the network route this way (SPEC-709);
    #: ``None``: as the record says (a settings change, or an update an
    #: older palaia began).
    network_route: str | None = None

    def to_json(self) -> dict[str, Any]:
        return {
            "action": self.action,
            "image": self.image,
            "spec": self.spec,
            "approved": None if self.approved is None else self.approved.to_json(),
            "installed_ref": self.installed_ref,
            "plain_env": dict(self.plain_env),
            "secret_env": dict(self.secret_env),
            "keep_data": self.keep_data,
            "config_schema": self.config_schema,
            "auth_env": self.auth_env,
            "previous": self.previous,
            "undo": self.undo,
            "keep_secrets": list(self.keep_secrets),
            "network_route": self.network_route,
        }

    @classmethod
    def from_json(cls, data: object) -> PendingChange | None:
        if data is None:
            return None
        if not isinstance(data, dict) or data.get("action") not in PENDING_ACTIONS:
            raise ValueError("an unfinished change is not one")
        keep = data.get("keep_data", True)
        undo = data.get("undo", False)
        previous = data.get("previous")
        if (
            not isinstance(keep, bool)
            or not isinstance(undo, bool)
            or (previous is not None and not isinstance(previous, dict))
        ):
            raise ValueError("an unfinished change is not one")
        return cls(
            action=data["action"],
            image=_text(data, "image", optional=True),
            spec=_text(data, "spec", optional=True),
            approved=_approved(data.get("approved")),
            installed_ref=_text(data, "installed_ref"),
            plain_env=_names(data, "plain_env"),
            secret_env=_names(data, "secret_env"),
            keep_data=keep,
            config_schema=_schema(data),
            auth_env=_text(data, "auth_env", optional=True),
            previous=previous,
            undo=undo,
            keep_secrets=_list_of_names(data, "keep_secrets"),
            network_route=_route_mode(data),
        )


@dataclass(frozen=True, slots=True)
class InstalledAddonRecord:
    """One installed marketplace entry."""

    upstream_key: str
    entry_id: str
    name: str
    kind: str
    provenance: str
    #: The entry's ``source.value`` at install time (an image ref or a
    #: url) — compared against the *current* entry on
    #: every ``GET /api/market/installed`` to decide ``update_available``.
    installed_ref: str
    #: The digest-pinned image a container add-on runs — ``None`` for
    #: every other kind.
    image: str | None
    #: Set only by palaia before ADR-008, which ran container add-ons with
    #: ``docker run``; such a record can be uninstalled, not updated.
    container_name: str | None
    installed_at: float
    #: The key the add-on supervisor knows a container add-on by (ADR-008).
    addon_key: str | None = None
    #: A container add-on's plain settings and ``{ENV NAME: secret name}``
    #: (issue #344): an update starts the new image with the settings the
    #: new version still declares. A remote add-on records its secret names
    #: here too, so uninstall can delete them.
    plain_env: dict[str, str] = field(default_factory=dict)
    secret_env: dict[str, str] = field(default_factory=dict)
    #: The rest of a container add-on's approved runtime; ``None`` in a
    #: record written before rc16 (read off the running container instead).
    approved: ApprovedContainer | None = None
    #: The fingerprint of the spec the recorded version runs with (the
    #: supervisor's label); ``None`` in a record written before #994.
    spec: str | None = None
    #: An install, update or settings change under way (#994); ``None``
    #: once committed.
    pending: PendingChange | None = None
    #: The settings form of the installed version, as its listing declared
    #: it (#844): what the add-on's settings can be changed to later.
    #: ``None`` in a record written before.
    config_schema: dict[str, Any] | None = None
    #: Secret names a committed change no longer uses (#844). They are
    #: deleted right after the commit; a process end in between leaves them
    #: here, and the next start deletes them.
    unused_secrets: tuple[str, ...] = ()
    #: The setting a remote add-on sends to its server as its key (#844):
    #: the ENV name in ``secret_env`` its auth comes from. A settings change
    #: puts only this setting there, never another of its secrets.
    auth_env: str | None = None
    #: How a container add-on takes the network route (SPEC-709), from its
    #: listing at install or update: ``env``, ``settings`` or ``ignored``.
    #: ``None`` in a record written before; filled in at the next start.
    network_route: str | None = None
    #: The container whose direct way out palaia took away because the route
    #: is not direct (SPEC-709): back on direct, exactly this one gets it
    #: back. ``None``: none, or it was put on its route since.
    cut_off_container: str | None = None
    #: The container palaia stopped because it could not be put on its route
    #: and would still have gone out directly, with its start time: palaia
    #: starts it again once it can, unless somebody started it meanwhile.
    route_stopped: str | None = None
    #: The id of the add-on's data volume: the volume carries the same one,
    #: and only that volume is mounted or deleted for this record. Empty for
    #: a volume without an id (made by rc23 or earlier); ``None`` when
    #: palaia does not know it (an older record or supervisor).
    volume: str | None = None
    #: palaia started the add-on again on a new, empty data volume and has
    #: not told the owner yet: it does once the add-on runs (#1293).
    starts_empty: bool = False

    def to_json(self) -> dict[str, Any]:
        return {
            "upstream_key": self.upstream_key,
            "entry_id": self.entry_id,
            "name": self.name,
            "kind": self.kind,
            "provenance": self.provenance,
            "installed_ref": self.installed_ref,
            "image": self.image,
            "container_name": self.container_name,
            "installed_at": self.installed_at,
            "addon_key": self.addon_key,
            "plain_env": dict(self.plain_env),
            "secret_env": dict(self.secret_env),
            "approved": None if self.approved is None else self.approved.to_json(),
            "spec": self.spec,
            "pending": None if self.pending is None else self.pending.to_json(),
            "config_schema": self.config_schema,
            "unused_secrets": list(self.unused_secrets),
            "auth_env": self.auth_env,
            "network_route": self.network_route,
            "cut_off_container": self.cut_off_container,
            "route_stopped": self.route_stopped,
            "volume": self.volume,
            "starts_empty": self.starts_empty,
        }

    @classmethod
    def from_json(cls, data: object) -> InstalledAddonRecord:
        """A stored record; :class:`ValueError` for one palaia did not write."""
        if not isinstance(data, dict):
            raise ValueError("a record is not an object")
        installed_at = data.get("installed_at")
        if (
            not isinstance(installed_at, int | float)
            or isinstance(installed_at, bool)
            or not math.isfinite(installed_at)
        ):
            raise ValueError("a record has no valid install time")
        return cls(
            upstream_key=_text(data, "upstream_key"),
            entry_id=_text(data, "entry_id"),
            name=_text(data, "name"),
            kind=_text(data, "kind"),
            provenance=_text(data, "provenance"),
            installed_ref=_text(data, "installed_ref"),
            image=_text(data, "image", optional=True),
            container_name=_text(data, "container_name", optional=True),
            installed_at=float(installed_at),
            addon_key=_text(data, "addon_key", optional=True),
            plain_env=_names(data, "plain_env"),
            secret_env=_names(data, "secret_env"),
            approved=_approved(data.get("approved")),
            spec=_text(data, "spec", optional=True),
            pending=PendingChange.from_json(data.get("pending")),
            config_schema=_schema(data),
            unused_secrets=_list_of_names(data, "unused_secrets"),
            auth_env=_text(data, "auth_env", optional=True),
            network_route=_route_mode(data),
            cut_off_container=_text(data, "cut_off_container", optional=True),
            route_stopped=_text(data, "route_stopped", optional=True),
            volume=_text(data, "volume", optional=True),
            starts_empty=data.get("starts_empty") is True,
        )


_ROUTE_MODES = frozenset({"env", "settings", "ignored"})


def _route_mode(data: dict[str, Any]) -> str | None:
    mode: str | None = _text(data, "network_route", optional=True)
    if mode is not None and mode not in _ROUTE_MODES:
        raise ValueError("a record names an unknown network route mode")
    return mode


def _parse(raw: bytes) -> dict[str, InstalledAddonRecord]:
    data = json.loads(raw.decode("utf-8"))
    if not isinstance(data, dict):
        raise ValueError("it is not a JSON object")
    records: dict[str, InstalledAddonRecord] = {}
    for key, entry in data.items():
        record = InstalledAddonRecord.from_json(entry)
        if record.upstream_key != key:
            raise ValueError(f"the record under {key!r} names another add-on")
        records[key] = record
    return records


def _dump(records: dict[str, InstalledAddonRecord]) -> bytes:
    return json.dumps({k: records[k].to_json() for k in sorted(records)}).encode("utf-8")


class InstalledAddonStore:
    """CRUD for :class:`InstalledAddonRecord`, keyed by ``upstream_key``.

    A missing file is "nothing installed". A file that cannot be read raises
    :class:`~palaia_hub.state.StateUnreadable`, and one palaia did not write
    :class:`~palaia_hub.state.StateDamaged` — never an empty list that the
    next write would then make true (#995).
    """

    def __init__(self, path: Path | None = None) -> None:
        self.path = path or (palaia_home() / INSTALLED_RELATIVE_PATH)
        self._state: StateFile[dict[str, InstalledAddonRecord]] = StateFile(
            self.path,
            what="the list of installed add-ons",
            parse=_parse,
            dump=_dump,
            default=dict,
            fix="Fix: restore the file from a backup. Without one, remove it: palaia then "
            "lists no add-on as installed and no longer knows whose data is on the server, so "
            "it asks you to delete an add-on's data before you install that add-on again.",
        )
        # A new version a process end left aside is never published: it goes
        # at the start (SPEC-707), under the lock every write holds.
        with self._state.lock:
            self._state.sweep()

    def put(self, record: InstalledAddonRecord) -> None:
        with self._state.lock:
            records = self._state.load()
            records[record.upstream_key] = record
            self._state.save(records)

    def get(self, upstream_key: str) -> InstalledAddonRecord | None:
        with self._state.lock:
            return self._state.load().get(upstream_key)

    def list(self) -> list[InstalledAddonRecord]:
        with self._state.lock:
            records = self._state.load()
        return [records[key] for key in sorted(records)]

    def delete(self, upstream_key: str) -> bool:
        with self._state.lock:
            records = self._state.load()
            if upstream_key not in records:
                return False
            del records[upstream_key]
            self._state.save(records)
        return True


__all__ = [
    "INSTALLED_RELATIVE_PATH",
    "PENDING_ACTIONS",
    "ApprovedContainer",
    "PendingChange",
    "InstalledAddonRecord",
    "InstalledAddonStore",
]
