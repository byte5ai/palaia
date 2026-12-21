"""SPEC-710 wired into the whole hub: events, the device credential, and the
profile rebuild that brings a changed digest to every new connection."""

from __future__ import annotations

import asyncio
from collections.abc import Iterator
from pathlib import Path

import httpx
import pytest
from fastapi import FastAPI
from fastmcp import Client
from signed_in_owner import SignedInOwner

from palaia_hub.agent_rules.service import AgentRulesService
from palaia_hub.app import create_app
from palaia_hub.config import HubConfig
from palaia_hub.devices.registry import close_registries, registry_for
from palaia_hub.events import EventBus
from palaia_hub.events.schema import Envelope
from palaia_hub.gateway.config import GatewayConfig, ProfileConfig, VaultMountConfig
from palaia_hub.gateway.dynamic import DynamicGateway
from palaia_hub.gateway.fake_vault import FakeVaultService
from palaia_hub.i18n import LocaleMiddleware

from .conftest import make_service

pytestmark = pytest.mark.anyio


@pytest.fixture(autouse=True)
def _fresh_registries() -> Iterator[None]:
    yield
    close_registries()


async def _instructions(gateway: DynamicGateway) -> str:
    async with Client(gateway.profile_servers["default"]) as client:
        init = client.initialize_result
    assert init is not None
    return init.instructions or ""


async def test_a_rule_change_reaches_events_devices_and_new_connections(tmp_path: Path) -> None:
    svc = make_service(tmp_path)
    config = GatewayConfig(
        vaults=[VaultMountConfig(key="work", name="work")],
        profiles=[ProfileConfig(path="default", vaults=["work"])],
    )
    gateway = DynamicGateway(config, {"work": FakeVaultService()}, agent_rules_service=svc)
    bus = EventBus()
    events: list[Envelope] = []
    bus.on(lambda e: events.append(e) if e.event.startswith("agent_rules.") else None)
    app = create_app(
        HubConfig(),
        home=tmp_path,
        dynamic_gateway=gateway,
        event_bus=bus,
        agent_rules_service=svc,
    )
    await gateway.start()
    try:
        await _changes_reach_everyone(app, gateway, svc, events, tmp_path)
    finally:
        await gateway.aclose()


async def _changes_reach_everyone(
    app: FastAPI,
    gateway: DynamicGateway,
    svc: AgentRulesService,
    events: list[Envelope],
    tmp_path: Path,
) -> None:
    assert "RULES:" not in await _instructions(gateway)

    transport = httpx.ASGITransport(app=LocaleMiddleware(SignedInOwner(app)))
    async with httpx.AsyncClient(transport=transport, base_url="http://hub") as owner:
        created = await owner.post("/api/agent-rules/rules", json={"text": "Never push to main."})
        assert created.status_code == 200, created.text
        for _ in range(100):
            if "Never push to main." in await _instructions(gateway):
                break
            await asyncio.sleep(0.02)
        assert "- Never push to main." in await _instructions(gateway)
        assert [e.event for e in events] == ["agent_rules.changed"]
        assert events[0].data["id"] == created.json()["id"]

    registry = registry_for(tmp_path)
    started = registry.start_sign_in("laptop", "linux-amd64")
    assert registry.decide(started.user_code, approve=True) is not None
    outcome = registry.poll(started.device_code)
    assert outcome.device_key is not None and outcome.device is not None

    plain = httpx.ASGITransport(app=LocaleMiddleware(app))
    async with httpx.AsyncClient(transport=plain, base_url="http://hub") as device:
        body = {"app": "codex"}
        refused = await device.post(
            "/gateway/v1/agents/briefing", json=body, headers={"X-Palaia-Device": "pld_" + "A" * 43}
        )
        assert refused.status_code == 401
        headers = {"X-Palaia-Device": outcome.device_key}
        got = await device.post("/gateway/v1/agents/briefing", json=body, headers=headers)
        assert got.status_code == 200 and "Never push to main." in got.json()["text"]
        report = {"files": [{"slot": "agents-md", "state": "removed", "path": "~/x/AGENTS.md"}]}
        sent = await device.post("/gateway/v1/agents/report", json=report, headers=headers)
        assert sent.status_code == 204
        conflict = events[-1]
        assert conflict.event == "agent_rules.device_conflict"
        assert conflict.data["device"] == outcome.device.id
        assert conflict.data["state"] == "removed"

        # A computer that signs out is forgotten by the rules too.
        signout = await device.post("/gateway/v1/device/signout", headers=headers)
        assert signout.status_code in (200, 204), signout.text
    assert outcome.device.id not in svc.load().devices
