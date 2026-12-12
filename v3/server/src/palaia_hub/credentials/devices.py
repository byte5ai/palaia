"""The gateway's view of signed-in devices (SPEC-705 "Devices").

Devices — their sign-in, keys and revocation — belong to
:mod:`palaia_hub.devices`. The gateway needs three things from it, behind
this small protocol so its tests can stand in for it:

* :meth:`DeviceDirectory.verify` — who presents this device key
  (``X-Palaia-Device: pld_…``); ``None`` for an unknown, malformed or revoked
  key. Revocation is therefore immediate: the next request is refused.
* :meth:`DeviceDirectory.list_devices` — the devices the owner can grant a credential
  to (the dashboard's picker).
* :meth:`DeviceDirectory.touch` — "last used", after a request.
"""

from __future__ import annotations

import importlib
from dataclasses import dataclass
from pathlib import Path
from typing import Any, Protocol

import anyio.to_thread


@dataclass(frozen=True, slots=True)
class DeviceRef:
    """A device as the gateway sees it."""

    id: str
    name: str
    platform: str


class DeviceDirectory(Protocol):
    async def verify(self, presented: str) -> DeviceRef | None: ...

    def list_devices(self) -> list[DeviceRef]: ...

    async def touch(self, device_id: str) -> None: ...


def _ref(identity: Any) -> DeviceRef:
    return DeviceRef(id=str(identity.id), name=str(identity.name), platform=str(identity.platform))


class HubDevices:
    """:class:`DeviceDirectory` over the hub's device registry."""

    def __init__(self, home: Path) -> None:
        self._home = Path(home)

    @staticmethod
    def _module() -> Any:
        return importlib.import_module("palaia_hub.devices")

    async def verify(self, presented: str) -> DeviceRef | None:
        identity = await self._module().averify_device_key(self._home, presented)
        return _ref(identity) if identity is not None else None

    def list_devices(self) -> list[DeviceRef]:
        return [_ref(identity) for identity in self._module().list_devices(self._home)]

    async def touch(self, device_id: str) -> None:
        await anyio.to_thread.run_sync(self._module().touch, self._home, device_id)


__all__ = ["DeviceDirectory", "DeviceRef", "HubDevices"]
