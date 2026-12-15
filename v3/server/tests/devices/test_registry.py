"""The device registry: keys, sign-in states, revocation, last use (SPEC-705)."""

from __future__ import annotations

import asyncio
import re
import sqlite3
from collections.abc import Iterator
from pathlib import Path

import pytest

from palaia_hub.devices import (
    averify_device_key,
    list_devices,
    registry_for,
    touch,
    verify_device_key,
)
from palaia_hub.devices import registry as registry_module
from palaia_hub.devices.keys import (
    is_device_key_shaped,
    new_device_key,
    normalize_user_code,
)
from palaia_hub.devices.registry import (
    LAST_USED_FLUSH_SECONDS,
    MAX_PENDING_PER_SOURCE,
    MAX_PENDING_SIGN_INS,
    SIGN_IN_LIFETIME_SECONDS,
    DeviceRegistry,
    TooManySignIns,
    close_registries,
)


class Clock:
    def __init__(self, now: float = 1_800_000_000.0) -> None:
        self.now = now

    def __call__(self) -> float:
        return self.now


@pytest.fixture
def clock() -> Clock:
    return Clock()


@pytest.fixture
def registry(tmp_path: Path, clock: Clock) -> Iterator[DeviceRegistry]:
    reg = DeviceRegistry(tmp_path / "devices.sqlite3", clock=clock)
    yield reg
    reg.close()


@pytest.fixture(autouse=True)
def _fresh_registries() -> Iterator[None]:
    yield
    close_registries()


def signed_in(registry: DeviceRegistry, name: str = "laptop") -> tuple[str, str]:
    """Run a whole sign-in; return ``(device_key, device_id)``."""
    started = registry.start_sign_in(name, "linux-amd64")
    assert registry.decide(started.user_code, approve=True) is not None
    outcome = registry.poll(started.device_code)
    assert outcome.device_key is not None and outcome.device is not None
    return outcome.device_key, outcome.device.id


# ------------------------------------------------------------------ key shape


def test_a_device_key_has_the_contract_shape() -> None:
    key = new_device_key()
    assert re.fullmatch(r"pld_[A-Za-z0-9_-]{43}", key)
    assert is_device_key_shaped(key)
    assert new_device_key() != key


@pytest.mark.parametrize(
    "value",
    ["", "pld_", "pld_" + "A" * 42, "pld_" + "A" * 44, "plt_" + "A" * 43, "pld_" + "A" * 42 + "+"],
)
def test_malformed_keys_are_not_key_shaped(value: str) -> None:
    assert not is_device_key_shaped(value)


def test_user_codes_are_normalized_from_how_people_type_them() -> None:
    assert normalize_user_code("bcdf-ghjk") == "BCDFGHJK"
    assert normalize_user_code(" BCDF GHJK ") == "BCDFGHJK"
    assert normalize_user_code("BCDF-GHJA") is None  # a vowel never appears
    assert normalize_user_code("BCDF-GHJ") is None


# ------------------------------------------------------------ verification


def test_a_signed_in_key_verifies_to_its_device(registry: DeviceRegistry) -> None:
    key, device_id = signed_in(registry)
    identity = registry.verify(key)
    assert identity is not None
    assert (identity.id, identity.name, identity.platform) == (device_id, "laptop", "linux-amd64")
    assert device_id.startswith("dev_")


def test_only_a_digest_of_the_key_is_stored(registry: DeviceRegistry, tmp_path: Path) -> None:
    key, _ = signed_in(registry)
    raw = b"".join(p.read_bytes() for p in tmp_path.glob("devices.sqlite3*"))
    assert key.encode() not in raw
    assert key[4:].encode() not in raw


@pytest.mark.parametrize(
    "presented", ["", "nonsense", "pld_short", "Bearer pld_x", "pld_" + "A" * 43, None, 42]
)
def test_malformed_and_unknown_keys_are_refused(
    registry: DeviceRegistry, presented: object
) -> None:
    signed_in(registry)
    assert registry.verify(presented) is None


def test_a_revoked_key_is_refused_at_once(registry: DeviceRegistry) -> None:
    key, device_id = signed_in(registry)
    assert registry.verify(key) is not None  # now remembered as verified
    assert registry.revoke(device_id) is not None
    assert registry.verify(key) is None
    assert registry.revoke(device_id) is None  # a second revoke finds nothing


def test_a_revocation_by_another_process_applies_to_the_next_request(
    registry: DeviceRegistry, tmp_path: Path
) -> None:
    key, device_id = signed_in(registry)
    assert registry.verify(key) is not None  # remembered in this process
    with sqlite3.connect(tmp_path / "devices.sqlite3") as other:
        other.execute(
            "UPDATE devices SET key_hash = NULL, revoked_at = 1 WHERE id = ?", (device_id,)
        )
    assert registry.verify(key) is None


class CountingHash:
    def __init__(self) -> None:
        self.calls = 0
        self._real = registry_module.lookup_hash

    def __call__(self, secret: str, salt: bytes) -> str:
        self.calls += 1
        return self._real(secret, salt)


@pytest.fixture
def counted(monkeypatch: pytest.MonkeyPatch) -> CountingHash:
    counter = CountingHash()
    monkeypatch.setattr(registry_module, "lookup_hash", counter)
    return counter


def test_every_kind_of_miss_costs_one_argon2_run(
    registry: DeviceRegistry, counted: CountingHash
) -> None:
    """Malformed, unknown, revoked (remembered or not): one run each.

    A miss that skipped argon2 would answer measurably faster than a wrong
    key and tell a caller which kind of miss it was.
    """
    key, device_id = signed_in(registry)
    other_key, other_id = signed_in(registry, "desktop")
    assert registry.verify(other_key) is not None  # remembered
    registry.revoke(device_id)
    with sqlite3.connect(registry.path) as other:  # revoked behind the cache's back
        other.execute(
            "UPDATE devices SET key_hash = NULL, revoked_at = 1 WHERE id = ?", (other_id,)
        )

    for presented in ("garbage", "pld_" + "B" * 43, key, other_key):
        counted.calls = 0
        assert registry.verify(presented) is None
        assert counted.calls == 1, presented


def test_a_valid_key_is_remembered_so_busy_devices_skip_argon2(
    registry: DeviceRegistry, counted: CountingHash
) -> None:
    key, _ = signed_in(registry)
    counted.calls = 0
    assert registry.verify(key) is not None
    assert registry.verify(key) is not None
    assert counted.calls == 1


def test_the_module_seams_use_the_hub_home(tmp_path: Path) -> None:
    key, device_id = signed_in(registry_for(tmp_path))
    identity = verify_device_key(tmp_path, key)
    assert identity is not None and identity.id == device_id
    assert asyncio.run(averify_device_key(tmp_path, key)) == identity
    assert [d.id for d in list_devices(tmp_path)] == [device_id]
    assert verify_device_key(tmp_path / "elsewhere", key) is None


# ------------------------------------------------------------------ sign-in


def test_a_sign_in_waits_then_slows_down_a_device_polling_too_fast(
    registry: DeviceRegistry, clock: Clock
) -> None:
    started = registry.start_sign_in("laptop", "darwin-arm64")
    assert (started.expires_in, started.interval) == (600, 5)
    assert registry.poll(started.device_code).error == "authorization_pending"
    clock.now += 1
    assert registry.poll(started.device_code).error == "slow_down"
    clock.now += 5
    assert registry.poll(started.device_code).error == "authorization_pending"


def test_an_approved_sign_in_issues_one_key_once(registry: DeviceRegistry) -> None:
    started = registry.start_sign_in("laptop", "linux-arm64")
    registry.decide(started.user_code, approve=True)
    first = registry.poll(started.device_code)
    assert first.device_key is not None
    again = registry.poll(started.device_code)
    assert again.device_key is None
    assert again.error == "expired_token"
    assert again.failed_attempt


def test_a_denied_sign_in_answers_access_denied_once(registry: DeviceRegistry) -> None:
    started = registry.start_sign_in("laptop", "linux-amd64")
    registry.decide(started.user_code, approve=False)
    assert registry.poll(started.device_code).error == "access_denied"
    assert registry.poll(started.device_code).error == "expired_token"
    assert registry.list() == []


def test_a_sign_in_expires_after_ten_minutes(registry: DeviceRegistry, clock: Clock) -> None:
    started = registry.start_sign_in("laptop", "linux-amd64")
    clock.now += SIGN_IN_LIFETIME_SECONDS
    assert registry.decide(started.user_code, approve=True) is None
    outcome = registry.poll(started.device_code)
    assert outcome.error == "expired_token"
    assert not outcome.failed_attempt  # a real code that ran out is no guess
    assert registry.find_sign_in(started.user_code) is None


def test_an_approval_after_expiry_issues_nothing(registry: DeviceRegistry, clock: Clock) -> None:
    started = registry.start_sign_in("laptop", "linux-amd64")
    registry.decide(started.user_code, approve=True)
    clock.now += SIGN_IN_LIFETIME_SECONDS + 1
    assert registry.poll(started.device_code).error == "expired_token"
    assert registry.list() == []


def test_an_unknown_device_code_is_a_failed_attempt(registry: DeviceRegistry) -> None:
    outcome = registry.poll("not-a-code-the-hub-issued")
    assert outcome.error == "expired_token" and outcome.failed_attempt


def test_a_decision_is_final(registry: DeviceRegistry) -> None:
    started = registry.start_sign_in("laptop", "linux-amd64")
    assert registry.decide(started.user_code, approve=False) is not None
    assert registry.decide(started.user_code, approve=True) is None


def test_the_number_of_waiting_sign_ins_is_capped(registry: DeviceRegistry, clock: Clock) -> None:
    for i in range(MAX_PENDING_SIGN_INS):
        registry.start_sign_in(f"device {i}", "linux-amd64", f"203.0.113.{i + 1}")
    with pytest.raises(TooManySignIns) as full:
        registry.start_sign_in("one more", "linux-amd64", "198.51.100.1")
    assert not full.value.per_source
    clock.now += SIGN_IN_LIFETIME_SECONDS
    registry.start_sign_in("after expiry", "linux-amd64", "198.51.100.1")


def test_one_network_gets_its_share_of_waiting_sign_ins(
    registry: DeviceRegistry, clock: Clock
) -> None:
    for _ in range(MAX_PENDING_PER_SOURCE):
        registry.start_sign_in("spam", "linux-amd64", "2001:db8::1")
    with pytest.raises(TooManySignIns) as full:
        registry.start_sign_in("spam", "linux-amd64", "2001:db8::ffff")  # the same /64
    assert full.value.per_source
    registry.start_sign_in("mine", "linux-amd64", "2001:db8:0:1::1")  # another /64


def test_a_registry_from_before_the_per_network_share_opens(tmp_path: Path) -> None:
    """The ``source`` column is added to a ``sign_ins`` table that lacks it."""
    import sqlite3

    path = tmp_path / "old.sqlite3"
    with sqlite3.connect(path) as conn:
        conn.execute(
            "CREATE TABLE sign_ins (code_hash TEXT PRIMARY KEY, user_code TEXT NOT NULL UNIQUE,"
            " name TEXT NOT NULL, platform TEXT NOT NULL, requested_at REAL NOT NULL,"
            " expires_at REAL NOT NULL, interval INTEGER NOT NULL, last_poll_at REAL,"
            " state TEXT NOT NULL, device_id TEXT)"
        )
    old = DeviceRegistry(path)
    try:
        old.start_sign_in("laptop", "linux-amd64", "192.0.2.1")
    finally:
        old.close()


def test_pending_lists_only_live_waiting_sign_ins(registry: DeviceRegistry, clock: Clock) -> None:
    waiting = registry.start_sign_in("waiting", "linux-amd64")
    decided = registry.start_sign_in("decided", "linux-amd64")
    registry.decide(decided.user_code, approve=False)
    assert [s.user_code for s in registry.pending_sign_ins()] == [waiting.user_code]
    clock.now += SIGN_IN_LIFETIME_SECONDS
    assert registry.pending_sign_ins() == []


# ----------------------------------------------------------------- last use


def test_touch_records_last_use_and_writes_it_at_most_once_a_minute(
    registry: DeviceRegistry, clock: Clock, tmp_path: Path
) -> None:
    _, device_id = signed_in(registry)
    assert registry.list()[0].last_used_at is None

    def stored() -> float | None:
        with sqlite3.connect(tmp_path / "devices.sqlite3") as conn:
            (value,) = conn.execute(
                "SELECT last_used_at FROM devices WHERE id = ?", (device_id,)
            ).fetchone()
        return value

    registry.touch(device_id)
    first = clock.now
    assert stored() == first
    clock.now += 10
    registry.touch(device_id)
    assert registry.list()[0].last_used_at == first + 10  # exact in memory
    assert stored() == first  # not yet written
    clock.now += LAST_USED_FLUSH_SECONDS
    registry.touch(device_id)
    assert stored() == clock.now


def test_the_module_touch_reaches_the_same_registry(tmp_path: Path) -> None:
    reg = registry_for(tmp_path)
    _, device_id = signed_in(reg)
    touch(tmp_path, device_id)
    assert reg.list()[0].last_used_at is not None


def test_a_revoked_device_leaves_the_list(registry: DeviceRegistry) -> None:
    _, first = signed_in(registry, "first")
    _, second = signed_in(registry, "second")
    registry.revoke(first)
    assert [d.id for d in registry.list()] == [second]


def test_signed_out_names_only_devices_that_signed_in_here_once(
    registry: DeviceRegistry, tmp_path: Path
) -> None:
    """Issue #953: a grant form may still list a signed-out device; a made-up id stays unknown."""
    _, gone = signed_in(registry, "gone")
    _, active = signed_in(registry, "active")
    registry.revoke(gone)
    assert registry.signed_out([gone, active, "dev_never_here"]) == {gone}
    assert registry.signed_out([]) == set()
    # The module seam the credential service uses reads the hub's own registry.
    from palaia_hub.credentials.devices import HubDevices
    from palaia_hub.devices import registry_for

    home = tmp_path / "hub"
    _, other = signed_in(registry_for(home), "other")
    registry_for(home).revoke(other)
    assert HubDevices(home).signed_out([other, "dev_never_here"]) == {other}
