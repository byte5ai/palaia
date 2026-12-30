"""The device registry: signed-in devices and pending sign-ins (SPEC-705).

One SQLite database, ``devices.sqlite3`` in the hub's home, with three
tables:

* ``devices`` — one row per signed-in device: its stable id
  (``dev_`` + random), the name and platform it reported, when it signed
  in, when it last used the gateway, and the argon2id digest of its key.
  Revoking a device clears the digest and stamps ``revoked_at``; the row
  stays so the id is never reissued.
* ``sign_ins`` — the RFC 8628 device-authorization requests, each for ten
  minutes: the SHA-256 digest of its device code, the user code, the name
  and platform, its state (``pending`` → ``approved``/``denied`` →
  ``used``), when the device last polled, and the network it came from
  (:func:`sign_in_source`). A row is deleted once it has
  expired, so a device code works once and never again.
* ``meta`` — the store's random lookup salt, and the address the owner
  last opened the dashboard's Devices screen at (where ``verification_uri``
  points; the hub cannot know its private address otherwise).

**Key verification.** A device key has no public id half to look it up by
(the build contract fixes its shape: ``pld_`` + 32 random bytes), so the
stored value is a deterministic argon2id digest of the key under the
store's salt (:func:`palaia_hub.auth.hashing.lookup_hash`) and the digest
is the lookup key. Every presented value costs exactly one argon2 run,
whether it is malformed, unknown, revoked or valid, so a miss of any kind
takes as long as a hit (the constant-time rule of
:mod:`palaia_hub.auth.hashing`). A key that verified is remembered in
memory by its SHA-256 digest for :data:`VERIFIED_TTL_SECONDS`, so a device
busy with many requests is not argon2-bound; the device row is still read
on every request, so a revocation applies to the very next one, and a
revoked key that was remembered pays the argon2 run like any other miss.

**Last use.** :meth:`DeviceRegistry.touch` records the time in memory at
once and in the database at most once per :data:`LAST_USED_FLUSH_SECONDS`
per device, so the gateway's every request does not become a disk write.
"""

from __future__ import annotations

import asyncio
import hashlib
import ipaddress
import secrets
import sqlite3
import threading
import time
from collections.abc import Callable, Iterable
from concurrent.futures import ThreadPoolExecutor
from dataclasses import dataclass
from pathlib import Path
from typing import Literal

from ..auth.hashing import lookup_hash
from ..security.files import harden_sqlite_database
from .keys import (
    device_code_digest,
    is_device_key_shaped,
    new_device_code,
    new_device_id,
    new_device_key,
    new_user_code,
)

DEVICES_RELATIVE_PATH = "devices.sqlite3"

#: How long a sign-in waits for the owner (RFC 8628 ``expires_in``).
SIGN_IN_LIFETIME_SECONDS = 600
#: How often a device may poll (RFC 8628 ``interval``).
POLL_INTERVAL_SECONDS = 5
#: A poll this much earlier than ``interval`` still counts as on time:
#: timers and networks jitter, and a device that waits exactly ``interval``
#: must not be told to slow down.
POLL_GRACE_SECONDS = 1.0
#: At most this many sign-ins wait at once. The authorize endpoint needs no
#: credential, so without a cap anyone who can reach it could fill the table.
MAX_PENDING_SIGN_INS = 20
#: At most this many of them from one network (:func:`sign_in_source`), so
#: one caller cannot take every slot for ten minutes and keep the owner's
#: own computers out (issue #935). A person signs in one computer at a time;
#: three leave room for a retry or two.
MAX_PENDING_PER_SOURCE = 3
#: How long a verified key skips argon2 (see the module docstring).
VERIFIED_TTL_SECONDS = 300.0
VERIFIED_CACHE_MAX = 256
#: How stale the stored last-use time may get while a device is busy.
LAST_USED_FLUSH_SECONDS = 60.0

#: How many argon2 runs for device keys happen at once, process-wide.
HASH_WORKERS = 2

SignInState = Literal["pending", "approved", "denied", "used"]
PollError = Literal["authorization_pending", "slow_down", "expired_token", "access_denied"]

_SCHEMA_SQL = """
CREATE TABLE IF NOT EXISTS meta (
    key TEXT PRIMARY KEY,
    value TEXT NOT NULL
);
CREATE TABLE IF NOT EXISTS devices (
    id TEXT PRIMARY KEY,
    name TEXT NOT NULL,
    platform TEXT NOT NULL,
    key_hash TEXT UNIQUE,
    signed_in_at REAL NOT NULL,
    last_used_at REAL,
    revoked_at REAL
);
CREATE TABLE IF NOT EXISTS sign_ins (
    code_hash TEXT PRIMARY KEY,
    user_code TEXT NOT NULL UNIQUE,
    name TEXT NOT NULL,
    platform TEXT NOT NULL,
    requested_at REAL NOT NULL,
    expires_at REAL NOT NULL,
    interval INTEGER NOT NULL,
    last_poll_at REAL,
    state TEXT NOT NULL,
    device_id TEXT,
    source TEXT NOT NULL DEFAULT ''
);
"""

# Malformed keys are hashed in place of themselves, so they cost what a
# well-formed unknown key costs (module docstring).
_MALFORMED_STAND_IN = "pld_" + "A" * 43

_hash_pool = ThreadPoolExecutor(max_workers=HASH_WORKERS, thread_name_prefix="palaia-device-hash")


@dataclass(frozen=True, slots=True)
class DeviceIdentity:
    """Who a device key belongs to. Never carries the key."""

    id: str
    name: str
    platform: str


@dataclass(frozen=True, slots=True)
class DeviceInfo:
    """One signed-in device as the dashboard lists it."""

    id: str
    name: str
    platform: str
    signed_in_at: float
    last_used_at: float | None


@dataclass(frozen=True, slots=True)
class SignInRequest:
    """One device sign-in as the owner sees it. Never carries the device code."""

    user_code: str
    name: str
    platform: str
    requested_at: float
    expires_at: float
    state: SignInState


@dataclass(frozen=True, slots=True)
class StartedSignIn:
    """What ``/gateway/v1/device/authorize`` hands the device."""

    device_code: str
    user_code: str
    expires_in: int
    interval: int


@dataclass(frozen=True, slots=True)
class PollOutcome:
    """The answer to one ``/gateway/v1/device/token`` poll.

    Exactly one of ``error`` and ``device_key`` is set. ``failed_attempt``
    marks an answer the failure rate limit counts: a device code the hub does
    not know (never issued, used up, or gone after expiry). Waiting, being
    told to slow down and being denied are not attempts at guessing.
    """

    error: PollError | None = None
    device_key: str | None = None
    device: DeviceIdentity | None = None
    failed_attempt: bool = False


class TooManySignIns(Exception):
    """Raised by :meth:`DeviceRegistry.start_sign_in` when the table is full.

    ``per_source`` says the caller's own network has its share waiting
    already, while others may still start one.
    """

    def __init__(self, *, per_source: bool = False) -> None:
        super().__init__("too many sign-ins waiting")
        self.per_source = per_source


def sign_in_source(address: str) -> str:
    """The network a sign-in counts against: an IPv4 address, or an IPv6 /64.

    One IPv6 host commonly holds a whole /64 and can pick a new address for
    each request, so the prefix is the source; anything that is not an
    address (a test client) counts as itself.
    """
    try:
        ip = ipaddress.ip_address(address)
    except ValueError:
        return address
    if isinstance(ip, ipaddress.IPv6Address):
        if ip.ipv4_mapped is not None:
            return str(ip.ipv4_mapped)
        return str(ipaddress.IPv6Network((int(ip) >> 64 << 64, 64)))
    return str(ip)


@dataclass(slots=True)
class _Remembered:
    device_id: str
    until: float


class DeviceRegistry:
    """Signed-in devices and pending sign-ins, in one SQLite file."""

    def __init__(self, path: Path, *, clock: Callable[[], float] = time.time) -> None:
        self.path = Path(path)
        self.clock = clock
        self._lock = threading.RLock()
        self.path.parent.mkdir(parents=True, exist_ok=True)
        self._conn = sqlite3.connect(self.path, check_same_thread=False, isolation_level=None)
        self._conn.row_factory = sqlite3.Row
        self._conn.execute("PRAGMA journal_mode=WAL")
        self._conn.execute("PRAGMA synchronous=NORMAL")
        self._conn.execute("PRAGMA busy_timeout=5000")
        self._conn.executescript(_SCHEMA_SQL)
        columns = {row[1] for row in self._conn.execute("PRAGMA table_info(sign_ins)")}
        if "source" not in columns:  # a registry from before issue #935
            self._conn.execute("ALTER TABLE sign_ins ADD COLUMN source TEXT NOT NULL DEFAULT ''")
        self._conn.execute(
            "INSERT OR IGNORE INTO meta (key, value) VALUES ('lookup_salt', ?)",
            (secrets.token_hex(16),),
        )
        row = self._conn.execute("SELECT value FROM meta WHERE key = 'lookup_salt'").fetchone()
        self._salt = bytes.fromhex(str(row["value"]))
        harden_sqlite_database(self.path)
        self._verified: dict[bytes, _Remembered] = {}
        self._last_used: dict[str, float] = {}
        self._flushed: dict[str, float] = {}

    def close(self) -> None:
        with self._lock:
            self._conn.close()
        harden_sqlite_database(self.path)

    # -- sign-in (RFC 8628) -------------------------------------------------

    def _purge_expired(self, now: float) -> None:
        self._conn.execute("DELETE FROM sign_ins WHERE expires_at <= ?", (now,))

    def start_sign_in(self, name: str, platform: str, source: str = "") -> StartedSignIn:
        """Open a sign-in for a device; raises :class:`TooManySignIns` if full.

        ``source`` is the caller's address; at most
        :data:`MAX_PENDING_PER_SOURCE` sign-ins wait per network
        (:func:`sign_in_source`), and :data:`MAX_PENDING_SIGN_INS` in all.
        """
        now = self.clock()
        network = sign_in_source(source)
        device_code = new_device_code()
        with self._lock:
            self._conn.execute("BEGIN IMMEDIATE")
            try:
                self._purge_expired(now)
                (waiting,) = self._conn.execute(
                    "SELECT COUNT(*) FROM sign_ins WHERE state IN ('pending', 'approved')"
                ).fetchone()
                if waiting >= MAX_PENDING_SIGN_INS:
                    raise TooManySignIns
                (mine,) = self._conn.execute(
                    "SELECT COUNT(*) FROM sign_ins WHERE state IN ('pending', 'approved')"
                    " AND source = ?",
                    (network,),
                ).fetchone()
                if mine >= MAX_PENDING_PER_SOURCE:
                    raise TooManySignIns(per_source=True)
                while True:
                    user_code = new_user_code()
                    taken = self._conn.execute(
                        "SELECT 1 FROM sign_ins WHERE user_code = ?", (user_code,)
                    ).fetchone()
                    if taken is None:
                        break
                self._conn.execute(
                    "INSERT INTO sign_ins (code_hash, user_code, name, platform, requested_at,"
                    " expires_at, interval, state, source)"
                    " VALUES (?, ?, ?, ?, ?, ?, ?, 'pending', ?)",
                    (
                        device_code_digest(device_code),
                        user_code,
                        name,
                        platform,
                        now,
                        now + SIGN_IN_LIFETIME_SECONDS,
                        POLL_INTERVAL_SECONDS,
                        network,
                    ),
                )
                self._conn.execute("COMMIT")
            except BaseException:
                self._conn.execute("ROLLBACK")
                raise
        return StartedSignIn(
            device_code=device_code,
            user_code=user_code,
            expires_in=SIGN_IN_LIFETIME_SECONDS,
            interval=POLL_INTERVAL_SECONDS,
        )

    def poll(self, device_code: str) -> PollOutcome:
        """One poll of the token endpoint (see :class:`PollOutcome`)."""
        now = self.clock()
        code_hash = device_code_digest(device_code)
        with self._lock:
            self._conn.execute("BEGIN IMMEDIATE")
            try:
                outcome = self._poll_locked(code_hash, now)
                self._conn.execute("COMMIT")
            except BaseException:
                self._conn.execute("ROLLBACK")
                raise
        return outcome

    def _poll_locked(self, code_hash: str, now: float) -> PollOutcome:
        row = self._conn.execute(
            "SELECT * FROM sign_ins WHERE code_hash = ?", (code_hash,)
        ).fetchone()
        if row is None:
            return PollOutcome(error="expired_token", failed_attempt=True)
        if now >= float(row["expires_at"]):
            self._conn.execute("DELETE FROM sign_ins WHERE code_hash = ?", (code_hash,))
            return PollOutcome(error="expired_token")
        state = str(row["state"])
        if state == "used":
            return PollOutcome(error="expired_token", failed_attempt=True)
        if state == "denied":
            self._conn.execute(
                "UPDATE sign_ins SET state = 'used' WHERE code_hash = ?", (code_hash,)
            )
            return PollOutcome(error="access_denied")
        if state == "pending":
            last = row["last_poll_at"]
            self._conn.execute(
                "UPDATE sign_ins SET last_poll_at = ? WHERE code_hash = ?", (now, code_hash)
            )
            if last is not None and now - float(last) < int(row["interval"]) - POLL_GRACE_SECONDS:
                return PollOutcome(error="slow_down")
            return PollOutcome(error="authorization_pending")
        # approved: issue the key, once.
        key = new_device_key()
        device = DeviceIdentity(
            id=new_device_id(), name=str(row["name"]), platform=str(row["platform"])
        )
        self._conn.execute(
            "INSERT INTO devices (id, name, platform, key_hash, signed_in_at)"
            " VALUES (?, ?, ?, ?, ?)",
            (device.id, device.name, device.platform, lookup_hash(key, self._salt), now),
        )
        self._conn.execute(
            "UPDATE sign_ins SET state = 'used', device_id = ? WHERE code_hash = ?",
            (device.id, code_hash),
        )
        return PollOutcome(device_key=key, device=device)

    @staticmethod
    def _sign_in(row: sqlite3.Row) -> SignInRequest:
        state = str(row["state"])
        return SignInRequest(
            user_code=str(row["user_code"]),
            name=str(row["name"]),
            platform=str(row["platform"]),
            requested_at=float(row["requested_at"]),
            expires_at=float(row["expires_at"]),
            state=state,  # type: ignore[arg-type]
        )

    def find_sign_in(self, user_code: str) -> SignInRequest | None:
        """The live sign-in with ``user_code`` (normalized), if it has not expired."""
        now = self.clock()
        with self._lock:
            row = self._conn.execute(
                "SELECT * FROM sign_ins WHERE user_code = ? AND expires_at > ?", (user_code, now)
            ).fetchone()
        return self._sign_in(row) if row is not None else None

    def pending_sign_ins(self) -> list[SignInRequest]:
        """Every sign-in still waiting for the owner, oldest first."""
        now = self.clock()
        with self._lock:
            rows = self._conn.execute(
                "SELECT * FROM sign_ins WHERE state = 'pending' AND expires_at > ?"
                " ORDER BY requested_at",
                (now,),
            ).fetchall()
        return [self._sign_in(row) for row in rows]

    def decide(self, user_code: str, *, approve: bool) -> SignInRequest | None:
        """Approve or deny a pending sign-in; ``None`` if none is pending."""
        now = self.clock()
        with self._lock:
            cursor = self._conn.execute(
                "UPDATE sign_ins SET state = ? WHERE user_code = ? AND state = 'pending'"
                " AND expires_at > ?",
                ("approved" if approve else "denied", user_code, now),
            )
            if cursor.rowcount != 1:
                return None
        return self.find_sign_in(user_code)

    # -- keys -----------------------------------------------------------------

    def verify(self, presented: object) -> DeviceIdentity | None:
        """The device ``presented`` belongs to, or ``None`` (module docstring)."""
        if not isinstance(presented, str) or not is_device_key_shaped(presented):
            lookup_hash(_MALFORMED_STAND_IN, self._salt)
            return None
        now = time.monotonic()
        remembered_key = hashlib.sha256(presented.encode("ascii")).digest()
        with self._lock:
            remembered = self._verified.get(remembered_key)
        if remembered is not None and remembered.until > now:
            identity = self._active(remembered.device_id)
            if identity is not None:
                return identity
        with self._lock:
            self._verified.pop(remembered_key, None)
        digest = lookup_hash(presented, self._salt)
        with self._lock:
            row = self._conn.execute(
                "SELECT id, name, platform FROM devices WHERE key_hash = ? AND revoked_at IS NULL",
                (digest,),
            ).fetchone()
        if row is None:
            return None
        identity = DeviceIdentity(
            id=str(row["id"]), name=str(row["name"]), platform=str(row["platform"])
        )
        with self._lock:
            if len(self._verified) >= VERIFIED_CACHE_MAX:
                self._verified.pop(next(iter(self._verified)), None)
            self._verified[remembered_key] = _Remembered(identity.id, now + VERIFIED_TTL_SECONDS)
        return identity

    async def averify(self, presented: object) -> DeviceIdentity | None:
        """:meth:`verify` with its argon2 run off the event loop."""
        return await asyncio.get_running_loop().run_in_executor(_hash_pool, self.verify, presented)

    def _active(self, device_id: str) -> DeviceIdentity | None:
        with self._lock:
            row = self._conn.execute(
                "SELECT id, name, platform FROM devices WHERE id = ? AND revoked_at IS NULL",
                (device_id,),
            ).fetchone()
        if row is None:
            return None
        return DeviceIdentity(
            id=str(row["id"]), name=str(row["name"]), platform=str(row["platform"])
        )

    def revoke(self, device_id: str) -> DeviceIdentity | None:
        """Revoke a device at once; ``None`` if it is unknown or already revoked."""
        identity = self._active(device_id)
        if identity is None:
            return None
        with self._lock:
            cursor = self._conn.execute(
                "UPDATE devices SET key_hash = NULL, revoked_at = ?"
                " WHERE id = ? AND revoked_at IS NULL",
                (self.clock(), device_id),
            )
            if cursor.rowcount != 1:
                return None
            for key in [k for k, v in self._verified.items() if v.device_id == device_id]:
                del self._verified[key]
        return identity

    def signed_out(self, device_ids: Iterable[str]) -> set[str]:
        """Those of ``device_ids`` that were signed in here once and are signed out now.

        A revoked device keeps its row (without its key), so a grant form
        that still lists it can be told apart from one naming a device this
        hub never had (issue #953).
        """
        wanted = sorted(set(device_ids))
        if not wanted:
            return set()
        marks = ", ".join("?" for _ in wanted)
        with self._lock:
            rows = self._conn.execute(
                f"SELECT id FROM devices WHERE revoked_at IS NOT NULL AND id IN ({marks})",  # noqa: S608
                wanted,
            ).fetchall()
        return {str(row["id"]) for row in rows}

    # -- listing and last use -------------------------------------------------

    def list(self) -> list[DeviceInfo]:
        """Every signed-in device, oldest first."""
        with self._lock:
            rows = self._conn.execute(
                "SELECT * FROM devices WHERE revoked_at IS NULL ORDER BY signed_in_at, id"
            ).fetchall()
        devices = []
        for row in rows:
            stored = row["last_used_at"]
            latest = max(
                (t for t in (stored, self._last_used.get(str(row["id"]))) if t is not None),
                default=None,
            )
            devices.append(
                DeviceInfo(
                    id=str(row["id"]),
                    name=str(row["name"]),
                    platform=str(row["platform"]),
                    signed_in_at=float(row["signed_in_at"]),
                    last_used_at=float(latest) if latest is not None else None,
                )
            )
        return devices

    def touch(self, device_id: str) -> None:
        """Record that ``device_id`` used the gateway now."""
        now = self.clock()
        self._last_used[device_id] = now
        if now - self._flushed.get(device_id, float("-inf")) < LAST_USED_FLUSH_SECONDS:
            return
        self._flushed[device_id] = now
        with self._lock:
            self._conn.execute(
                "UPDATE devices SET last_used_at = ? WHERE id = ? AND revoked_at IS NULL",
                (now, device_id),
            )

    # -- the dashboard's address ------------------------------------------------

    def dashboard_base(self) -> str | None:
        with self._lock:
            row = self._conn.execute(
                "SELECT value FROM meta WHERE key = 'dashboard_base'"
            ).fetchone()
        return str(row["value"]) if row is not None else None

    def remember_dashboard_base(self, base: str) -> None:
        with self._lock:
            self._conn.execute(
                "INSERT INTO meta (key, value) VALUES ('dashboard_base', ?)"
                " ON CONFLICT(key) DO UPDATE SET value = excluded.value",
                (base,),
            )


_registries: dict[Path, DeviceRegistry] = {}
_registries_lock = threading.Lock()


def registry_for(home: Path) -> DeviceRegistry:
    """The one registry of the hub whose home is ``home``, opened once per process."""
    path = (Path(home) / DEVICES_RELATIVE_PATH).resolve()
    with _registries_lock:
        registry = _registries.get(path)
        if registry is None:
            registry = DeviceRegistry(path)
            _registries[path] = registry
        return registry


def close_registries() -> None:
    """Close every open registry: at the end of a hub, and in tests."""
    with _registries_lock:
        for registry in _registries.values():
            registry.close()
        _registries.clear()


def verify_device_key(home: Path, presented: str) -> DeviceIdentity | None:
    """The device a presented key belongs to; ``None`` for malformed, unknown
    or revoked keys, all at the cost of one argon2 run (module docstring).

    Blocks for that run: call :func:`averify_device_key` from async code.
    """
    return registry_for(home).verify(presented)


async def averify_device_key(home: Path, presented: str) -> DeviceIdentity | None:
    """:func:`verify_device_key` with its argon2 run off the event loop."""
    return await registry_for(home).averify(presented)


def list_devices(home: Path) -> list[DeviceIdentity]:
    """Every signed-in device (for the credential grant picker)."""
    return [DeviceIdentity(d.id, d.name, d.platform) for d in registry_for(home).list()]


def touch(home: Path, device_id: str) -> None:
    """Record that ``device_id`` used the gateway now."""
    registry_for(home).touch(device_id)


def signed_out_devices(home: Path, device_ids: Iterable[str]) -> set[str]:
    """Those of ``device_ids`` that signed in to this hub once and are signed out now."""
    return registry_for(home).signed_out(device_ids)


__all__ = [
    "DEVICES_RELATIVE_PATH",
    "MAX_PENDING_PER_SOURCE",
    "MAX_PENDING_SIGN_INS",
    "POLL_INTERVAL_SECONDS",
    "SIGN_IN_LIFETIME_SECONDS",
    "DeviceIdentity",
    "DeviceInfo",
    "DeviceRegistry",
    "PollOutcome",
    "SignInRequest",
    "StartedSignIn",
    "TooManySignIns",
    "sign_in_source",
    "averify_device_key",
    "close_registries",
    "list_devices",
    "registry_for",
    "signed_out_devices",
    "touch",
    "verify_device_key",
]
