"""Devices: machines signed in to the credential gateway (SPEC-705).

The seams other parts of the hub use (the build contract's "Python seams"):

* :func:`verify_device_key` / :func:`averify_device_key` — the device a
  presented ``X-Palaia-Device`` key belongs to, or ``None`` for a
  malformed, unknown or revoked key, each at the same cost;
* :func:`list_devices` — every signed-in device, for the grant picker;
* :func:`touch` — record that a device used the gateway now.

Sign-in, revocation, the dashboard's Devices screen and the installers live
in :mod:`palaia_hub.devices.api`; storage in :mod:`palaia_hub.devices.registry`.
"""

from __future__ import annotations

from .registry import (
    DeviceIdentity,
    DeviceInfo,
    DeviceRegistry,
    averify_device_key,
    list_devices,
    registry_for,
    touch,
    verify_device_key,
)

__all__ = [
    "DeviceIdentity",
    "DeviceInfo",
    "DeviceRegistry",
    "averify_device_key",
    "list_devices",
    "registry_for",
    "touch",
    "verify_device_key",
]
