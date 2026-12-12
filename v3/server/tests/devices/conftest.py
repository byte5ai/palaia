"""A hub with the device routes, for the SPEC-705 device tests."""

from __future__ import annotations

from collections.abc import Iterator
from dataclasses import dataclass, field
from pathlib import Path

import pytest
from fastapi import FastAPI
from signed_in_owner import SignedInOwner

from palaia_hub.app import create_app
from palaia_hub.config import ExposureSettings, HubConfig, OAuthSettings
from palaia_hub.devices.registry import DeviceRegistry, close_registries, registry_for
from palaia_hub.events import EventBus
from palaia_hub.events.schema import Envelope
from palaia_hub.oauth import AuthorizationServer, set_owner_password

ISSUER = "https://hub.example.test"
PUBLIC_URL = "https://palaia.example.test"
OWNER = "owner"
PASSWORD = "a-long-enough-passphrase"  # noqa: S105 - test fixture
NOW = 1_800_000_000


class Clock:
    def __init__(self, now: float = float(NOW)) -> None:
        self.now = now

    def __call__(self) -> float:
        return self.now


@dataclass
class DeviceHub:
    app: FastAPI | SignedInOwner
    home: Path
    registry: DeviceRegistry
    clock: Clock
    events: list[Envelope] = field(default_factory=list)
    server: AuthorizationServer | None = None

    def session_cookie(self) -> str:
        assert self.server is not None
        session, _ = self.server.store.create_login_session(
            OWNER, now=NOW, ttl=self.server.settings.session_ttl
        )
        return session


def build_device_hub(
    home: Path, *, mode: str = "locked", sign_in: bool = False, as_owner: bool = False
) -> DeviceHub:
    """A hub in ``mode``; with ``sign_in`` (always in Cloud/Open) it has an owner.

    ``as_owner`` lets every request in as the signed-in owner
    (:class:`SignedInOwner`), for the tests about what the device routes do
    rather than who may reach them.
    """
    bus = EventBus()
    server = None
    if mode in ("cloud", "open") or sign_in:
        config = HubConfig(
            mode=mode,  # type: ignore[arg-type]
            host="127.0.0.1",
            oauth=OAuthSettings(enabled=True, issuer=ISSUER),
            exposure=ExposureSettings(public_url=PUBLIC_URL),
        )
        server = AuthorizationServer.build(config, {"default": ["vault:work:read"]}, home=home)
        set_owner_password(server.store, OWNER, PASSWORD, now=NOW)
    else:
        config = HubConfig(mode="locked", host="127.0.0.1")
    built = create_app(config, home=home, oauth_server=server, event_bus=bus)
    app: FastAPI | SignedInOwner = SignedInOwner(built) if as_owner else built
    registry = registry_for(home)
    clock = Clock()
    registry.clock = clock
    hub = DeviceHub(app=app, home=home, registry=registry, clock=clock, server=server)
    bus.on(lambda e: hub.events.append(e) if e.event.startswith("device.") else None)
    return hub


@pytest.fixture(autouse=True)
def _fresh_registries() -> Iterator[None]:
    yield
    close_registries()


@pytest.fixture
def hub(tmp_path: Path) -> Iterator[DeviceHub]:
    built = build_device_hub(tmp_path, as_owner=True)
    yield built
    if built.server is not None:
        built.server.store.close()
