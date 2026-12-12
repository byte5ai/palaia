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

Same atomic-write pattern as
:meth:`palaia_hub.market.curated.CuratedIndexClient._write_last_good`:
write to a sibling temp file, then ``rename`` over the real path, so a
crash mid-write never leaves a half-written file behind.
"""

from __future__ import annotations

import json
import threading
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

from ..config import palaia_home
from ..security.files import harden_file
from ..vault.atomic import atomic_write_text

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

    def to_json(self) -> dict[str, Any]:
        return {
            "port": self.port,
            "web_port": self.web_port,
            "path": self.path,
            "network": self.network,
            "writable_root": self.writable_root,
        }

    @classmethod
    def from_json(cls, data: Any) -> ApprovedContainer | None:
        if not isinstance(data, dict):
            return None
        try:
            web_port = data.get("web_port")
            return cls(
                port=int(data["port"]),
                web_port=None if web_port is None else int(web_port),
                path=str(data["path"]),
                network=bool(data["network"]),
                writable_root=bool(data["writable_root"]),
            )
        except (KeyError, TypeError, ValueError):
            return None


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
        }

    @classmethod
    def from_json(cls, data: dict[str, Any]) -> InstalledAddonRecord:
        return cls(
            upstream_key=data["upstream_key"],
            entry_id=data["entry_id"],
            name=data["name"],
            kind=data["kind"],
            provenance=data["provenance"],
            installed_ref=data["installed_ref"],
            image=data.get("image"),
            container_name=data.get("container_name"),
            installed_at=data["installed_at"],
            addon_key=data.get("addon_key"),
            plain_env={str(k): str(v) for k, v in (data.get("plain_env") or {}).items()},
            secret_env={str(k): str(v) for k, v in (data.get("secret_env") or {}).items()},
            approved=ApprovedContainer.from_json(data.get("approved")),
        )


class InstalledAddonStore:
    """CRUD for :class:`InstalledAddonRecord`, keyed by ``upstream_key``."""

    def __init__(self, path: Path | None = None) -> None:
        self.path = path or (palaia_home() / INSTALLED_RELATIVE_PATH)
        self._lock = threading.Lock()

    def _read_all(self) -> dict[str, dict[str, Any]]:
        try:
            raw: Any = json.loads(self.path.read_text(encoding="utf-8"))
        except (FileNotFoundError, json.JSONDecodeError, OSError):
            return {}
        return raw if isinstance(raw, dict) else {}

    def _write_all(self, records: dict[str, dict[str, Any]]) -> None:
        # Synced before the rename (issue #829): after a power cut the file
        # holds the old records or the new ones, never nothing; an unreadable
        # file would make the hub forget every installed add-on. The temp
        # file is 0600 from the start (SPEC-502: never world-readable).
        atomic_write_text(self.path, json.dumps(records))
        harden_file(self.path)

    def put(self, record: InstalledAddonRecord) -> None:
        with self._lock:
            records = self._read_all()
            records[record.upstream_key] = record.to_json()
            self._write_all(records)

    def get(self, upstream_key: str) -> InstalledAddonRecord | None:
        with self._lock:
            raw = self._read_all().get(upstream_key)
        return InstalledAddonRecord.from_json(raw) if raw is not None else None

    def list(self) -> list[InstalledAddonRecord]:
        with self._lock:
            records = self._read_all()
        return [InstalledAddonRecord.from_json(records[key]) for key in sorted(records)]

    def delete(self, upstream_key: str) -> bool:
        with self._lock:
            records = self._read_all()
            if upstream_key not in records:
                return False
            del records[upstream_key]
            self._write_all(records)
        return True


__all__ = [
    "INSTALLED_RELATIVE_PATH",
    "ApprovedContainer",
    "InstalledAddonRecord",
    "InstalledAddonStore",
]
