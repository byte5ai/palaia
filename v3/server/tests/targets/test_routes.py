"""Issue #1103: ``/api/targets`` and the automations that use a target."""

from __future__ import annotations

from pathlib import Path
from typing import Any

import httpx
import pytest
from fastapi import FastAPI
from signed_in_owner import SignedInOwner

from palaia_hub.automations.dispatcher import AutomationDispatcher
from palaia_hub.automations.models import AgentAction, MessengerAction, TargetAction
from palaia_hub.automations.outbox import AutomationOutbox
from palaia_hub.automations.store import AutomationStore
from palaia_hub.events.schema import Envelope
from palaia_hub.i18n import LocaleMiddleware
from palaia_hub.targets import build_targets_router
from palaia_hub.targets.store import parse_target

from .conftest import service

pytestmark = pytest.mark.anyio

TOKEN = "sk-ant-oat01-SECRET-routine-token"
ROUTINE = {
    "kind": "claude_routine",
    "name": "triage",
    "routine_id": "trig_01ABC",
    "token_secret": "triage-token",
}


def _client(app: FastAPI) -> httpx.AsyncClient:
    """The signed-in owner's client: creating or changing a target needs one
    (``test_safety.py`` has the refusal without)."""
    return httpx.AsyncClient(
        transport=httpx.ASGITransport(app=LocaleMiddleware(SignedInOwner(app))),
        base_url="http://hub",
    )


async def test_crud_names_secrets_only_and_a_used_target_cannot_be_deleted(
    tmp_path: Path,
) -> None:
    svc, fake = service(
        tmp_path,
        lambda r: httpx.Response(200, json={"claude_code_session_url": "https://claude.ai/x"}),
        secrets={"triage-token": TOKEN},
    )
    users: dict[str, list[str]] = {"triage": ["automation 'Daily'"]}
    app = FastAPI()
    app.include_router(build_targets_router(svc, users_of=lambda n: users.get(n, [])))
    async with _client(app) as client:
        created = await client.post("/api/targets", json={"target": ROUTINE})
        assert created.status_code == 200, created.text
        body = created.json()
        assert body["capabilities"] == {
            "kind": "claude_routine",
            "can_reply": False,
            "retry": "only_if_not_received",
            "new_run_per_call": True,
        }
        assert body["missing_secrets"] == []
        assert TOKEN not in created.text
        twice = await client.post("/api/targets", json={"target": ROUTINE})
        assert twice.status_code == 400
        kinds = await client.get("/api/targets/kinds")
        assert {k["kind"] for k in kinds.json()} == {
            "http",
            "claude_routine",
            "claude_managed_agent",
            "chatgpt_workspace_agent",
        }
        tested = await client.post("/api/targets/triage/test", json={"text": ""})
        assert tested.json()["ok"] is True
        assert "This is a test message from palaia." in fake.json()["text"]
        off = await client.patch("/api/targets/triage", json={"enabled": False})
        assert off.json()["target"]["enabled"] is False
        refused = await client.delete("/api/targets/triage", headers={"Accept-Language": "de"})
        assert refused.status_code == 409
        assert "automation 'Daily'" in refused.json()["detail"]
        assert refused.json()["detail"].startswith("Das Ziel 'triage' wird noch genutzt")
        users.clear()
        assert (await client.delete("/api/targets/triage")).status_code == 204
        assert (await client.get("/api/targets/triage")).status_code == 404


async def test_renaming_or_changing_a_targets_kind_is_refused(tmp_path: Path) -> None:
    svc, _ = service(tmp_path, lambda r: httpx.Response(200))
    app = FastAPI()
    app.include_router(build_targets_router(svc))
    async with _client(app) as client:
        await client.post("/api/targets", json={"target": ROUTINE})
        renamed = await client.put(
            "/api/targets/triage", json={"target": {**ROUTINE, "name": "other"}}
        )
        assert renamed.status_code == 400
        other_kind = await client.put(
            "/api/targets/triage",
            json={"target": {"kind": "http", "name": "triage", "url": "https://x.example/"}},
        )
        assert other_kind.status_code == 400


# ------------------------------------------------------------- automations


def _dispatcher(
    tmp_path: Path, svc: Any, **extra: Any
) -> tuple[AutomationStore, AutomationOutbox, AutomationDispatcher]:
    store = AutomationStore(tmp_path / "automations")
    outbox = AutomationOutbox(tmp_path / "outbox.sqlite3")
    return store, outbox, AutomationDispatcher(store, outbox, targets=svc, **extra)


def _event(data: dict[str, Any] | None = None) -> Envelope:
    return Envelope(event="inbox.captured", data=data or {"title": "Hi"}, origin="test")


async def test_an_automation_hands_the_event_to_a_target_and_a_retry_keeps_its_id(
    tmp_path: Path,
) -> None:
    answers = iter([httpx.Response(503), httpx.Response(200)])
    svc, fake = service(tmp_path, lambda r: next(answers))
    svc.store.create(
        parse_target({"kind": "http", "name": "hook", "url": "https://h.example.com/"})
    )
    store, outbox, dispatcher = _dispatcher(tmp_path, svc)
    automation = store.create(
        name="to n8n",
        trigger_event="inbox.captured",
        action=TargetAction(target="hook", text_template="captured {{data.title}}"),
    )
    dispatcher.on_event(_event())
    await dispatcher.deliver_due()
    [row] = outbox.list_for_automation(automation.id, limit=5)
    assert row.status == "pending" and row.attempts == 1
    outbox._conn.execute("UPDATE deliveries SET next_attempt_at = 0")  # due now
    await dispatcher.deliver_due()
    [row] = outbox.list_for_automation(automation.id, limit=5)
    assert row.status == "delivered"
    keys = {r.headers["idempotency-key"] for r in fake.requests}
    assert len(fake.requests) == 2 and len(keys) == 1
    assert "captured Hi" in fake.json()["text"]
    assert svc.ledger.calls_last_hour("hook") == 1


async def test_an_automation_never_retries_a_routine_that_may_have_started(
    tmp_path: Path,
) -> None:
    svc, fake = service(tmp_path, lambda r: httpx.Response(500), secrets={"triage-token": TOKEN})
    svc.store.create(parse_target(ROUTINE))
    store, outbox, dispatcher = _dispatcher(tmp_path, svc)
    automation = store.create(
        name="triage", trigger_event="inbox.captured", action=TargetAction(target="triage")
    )
    dispatcher.on_event(_event())
    await dispatcher.deliver_due()
    [row] = outbox.list_for_automation(automation.id, limit=5)
    assert row.status == "dead" and row.attempts == 1
    assert len(fake.requests) == 1


async def test_an_automations_own_hourly_limit_drops_further_calls(tmp_path: Path) -> None:
    svc, fake = service(tmp_path, lambda r: httpx.Response(200))
    svc.store.create(parse_target({"kind": "http", "name": "hook", "url": "https://h.example/"}))
    store, outbox, dispatcher = _dispatcher(tmp_path, svc)
    automation = store.create(
        name="busy",
        trigger_event="inbox.captured",
        action=TargetAction(target="hook", max_calls_per_hour=2),
    )
    for n in range(3):
        dispatcher.on_event(_event({"n": n}))
    await dispatcher.deliver_due()
    rows = outbox.list_for_automation(automation.id, limit=5)
    assert sorted(r.status for r in rows) == ["dead", "delivered", "delivered"]
    assert len(fake.requests) == 2


async def test_an_automation_starts_a_palaia_agent_and_messages_the_messenger(
    tmp_path: Path,
) -> None:
    started: list[tuple[str, str, str]] = []
    sent: list[dict[str, Any]] = []

    class Agents:
        async def on_automation(self, agent: str, automation: str, text: str) -> str:
            if agent != "scout":
                raise LookupError(f"there is no agent {agent!r}")
            started.append((agent, automation, text))
            return "started"

    class Messenger:
        async def send_as_owner(self, **kwargs: Any) -> None:
            sent.append(kwargs)

    svc, _ = service(tmp_path, lambda r: httpx.Response(200))
    store, outbox, dispatcher = _dispatcher(tmp_path, svc, agents=Agents(), messenger=Messenger())
    agent = store.create(
        name="wake scout", trigger_event="inbox.captured", action=AgentAction(agent="scout")
    )
    missing = store.create(
        name="wake ghost", trigger_event="inbox.captured", action=AgentAction(agent="ghost")
    )
    message = store.create(
        name="tell ops",
        trigger_event="inbox.captured",
        action=MessengerAction(to="ops", subject_template="new: {{data.title}}"),
    )
    dispatcher.on_event(_event())
    await dispatcher.deliver_due()
    assert started == [("scout", "wake scout", 'palaia event inbox.captured\n{"title": "Hi"}')]
    assert sent[0]["to"] == "ops" and sent[0]["subject"] == "new: Hi"
    assert outbox.list_for_automation(agent.id, limit=1)[0].status == "delivered"
    [ghost] = outbox.list_for_automation(missing.id, limit=1)
    assert ghost.status == "dead" and ghost.attempts == 1
    assert outbox.list_for_automation(message.id, limit=1)[0].status == "delivered"
