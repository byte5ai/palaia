"""Issue #1103: ``/api/targets`` and the automations that use a target."""

from __future__ import annotations

import asyncio
import contextlib
import json
import sqlite3
from collections.abc import Callable, Collection
from pathlib import Path
from typing import Any

import httpx
import pytest
from fastapi import FastAPI
from pydantic import ValidationError
from signed_in_owner import SignedInOwner

from palaia_hub.automations.dispatcher import AutomationDispatcher
from palaia_hub.automations.models import (
    AgentAction,
    MessengerAction,
    NotificationAction,
    TargetAction,
)
from palaia_hub.automations.outbox import AutomationOutbox, DeliveryRow
from palaia_hub.automations.store import AutomationStore
from palaia_hub.events.schema import Envelope
from palaia_hub.i18n import LocaleMiddleware
from palaia_hub.notifications.store import NotificationStore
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
    # Issue #1164: the same key comes with the same body; the label's
    # marker was drawn anew for every attempt.
    assert fake.requests[0].content == fake.requests[1].content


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


def _stops_during_the_first_call() -> Callable[[httpx.Request], httpx.Response]:
    """A target that is being called when the hub stops: the first call is
    cut off by the stop (the task is cancelled mid-request), later ones are
    answered."""
    calls: list[int] = []

    def handler(request: httpx.Request) -> httpx.Response:
        calls.append(1)
        if len(calls) == 1:
            raise asyncio.CancelledError
        return httpx.Response(200, json={"claude_code_session_url": "https://claude.ai/x"})

    return handler


async def _stopped_during_delivery(dispatcher: AutomationDispatcher) -> None:
    with contextlib.suppress(asyncio.CancelledError):
        await dispatcher.deliver_due()


async def _after_a_restart(
    tmp_path: Path, svc: Any, store: AutomationStore, automation_id: str
) -> DeliveryRow:
    """A new outbox and dispatcher on the same files, as after a restart; its
    worker runs until the row is resolved."""
    outbox = AutomationOutbox(tmp_path / "outbox.sqlite3")
    dispatcher = AutomationDispatcher(store, outbox, targets=svc)
    worker = asyncio.create_task(dispatcher.run_forever(poll_seconds=0.01))
    try:
        for _ in range(500):
            [row] = outbox.list_for_automation(automation_id, limit=5)
            if row.status != "pending":
                return row
            await asyncio.sleep(0.01)
        raise AssertionError(f"the delivery was never resolved: {row}")
    finally:
        worker.cancel()
        with contextlib.suppress(asyncio.CancelledError):
            await worker


async def test_a_routine_call_cut_off_by_a_stop_is_not_sent_again(tmp_path: Path) -> None:
    """#1153: the hub stopped while a routine was being fired. The call may
    have arrived, and a routine has no idempotency key: after the restart the
    delivery is unclear, not fired a second time."""
    svc, fake = service(tmp_path, _stops_during_the_first_call(), secrets={"triage-token": TOKEN})
    svc.store.create(parse_target(ROUTINE))
    store, _outbox, dispatcher = _dispatcher(tmp_path, svc)
    automation = store.create(
        name="triage", trigger_event="inbox.captured", action=TargetAction(target="triage")
    )
    dispatcher.on_event(_event())
    await _stopped_during_delivery(dispatcher)
    assert len(fake.requests) == 1

    row = await _after_a_restart(tmp_path, svc, store, automation.id)
    assert row.status == "unclear"
    assert "may have arrived" in row.last_error
    assert len(fake.requests) == 1


async def test_a_web_service_call_cut_off_by_a_stop_is_sent_again(tmp_path: Path) -> None:
    """A target that recognises a retry gets the interrupted call again,
    with the same idempotency key."""
    svc, fake = service(tmp_path, _stops_during_the_first_call())
    svc.store.create(parse_target({"kind": "http", "name": "hook", "url": "https://h.example/"}))
    store, _outbox, dispatcher = _dispatcher(tmp_path, svc)
    automation = store.create(
        name="to n8n", trigger_event="inbox.captured", action=TargetAction(target="hook")
    )
    dispatcher.on_event(_event())
    await _stopped_during_delivery(dispatcher)

    row = await _after_a_restart(tmp_path, svc, store, automation.id)
    assert row.status == "delivered"
    assert len(fake.requests) == 2
    assert len({r.headers["idempotency-key"] for r in fake.requests}) == 1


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
        async def on_automation(
            self, agent: str, automation: str, text: str, *, delivery: str = ""
        ) -> str:
            if agent != "scout":
                raise LookupError(f"there is no agent {agent!r}")
            started.append((agent, automation, text))
            return "started"

        def causing_agents(self, envelope: Envelope) -> set[str]:
            return set()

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


class _Agents:
    """The agent service's answer to an automation's order, scripted."""

    def __init__(self, state: str) -> None:
        self.state = state
        self.orders: list[str] = []

    async def forget_deliveries(self, keep: Collection[str]) -> int:
        return 0

    async def on_automation(
        self, agent: str, automation: str, text: str, *, delivery: str = ""
    ) -> str:
        self.orders.append(text)
        return self.state

    def causing_agents(self, envelope: Envelope) -> set[str]:
        return set()


async def test_an_agent_that_does_not_take_the_order_is_not_marked_delivered(
    tmp_path: Path,
) -> None:
    """rc19 review: the dispatcher marked an ``agent`` delivery delivered
    whatever the agent service answered, so an order a switched-off agent or
    a full queue refused was lost without a trace."""
    svc, _ = service(tmp_path, lambda r: httpx.Response(200))
    off = _Agents("disabled")
    store, outbox, dispatcher = _dispatcher(tmp_path, svc, agents=off)
    rule = store.create(name="wake", trigger_event="inbox.captured", action=AgentAction(agent="a"))
    dispatcher.on_event(_event())
    await dispatcher.deliver_due()
    [row] = outbox.list_for_automation(rule.id, limit=1)
    assert row.status == "dead"
    assert "is off" in row.last_error

    busy = _Agents("full")
    dispatcher.agents = busy
    dispatcher.on_event(_event({"title": "second"}))
    await dispatcher.deliver_due()
    [row] = [r for r in outbox.list_for_automation(rule.id, limit=5) if r.status != "dead"]
    assert row.status == "pending" and row.attempts == 0
    assert "busy" in row.last_error
    # Once the agent takes it, the order is delivered.
    busy.state = "queued"
    outbox._conn.execute("UPDATE deliveries SET next_attempt_at = 0")  # due now
    await dispatcher.deliver_due()
    statuses = sorted(r.status for r in outbox.list_for_automation(rule.id, limit=5))
    assert statuses == ["dead", "delivered"]
    assert len(busy.orders) == 2


async def test_another_automation_hears_that_an_automations_target_call_failed(
    tmp_path: Path,
) -> None:
    """rc19 review: ``target.failed`` from an automation's own call was
    dropped for every automation, so the documented failure notification
    never ran for exactly this failure."""
    svc, _ = service(tmp_path, lambda r: httpx.Response(200))
    svc.store.create(
        parse_target(
            {"kind": "http", "name": "hook", "url": "https://h.example/", "enabled": False}
        )
    )
    store = AutomationStore(tmp_path / "automations")
    outbox = AutomationOutbox(tmp_path / "outbox.sqlite3")
    notes = NotificationStore(tmp_path / "notifications.sqlite3")
    dispatcher = AutomationDispatcher(store, outbox, targets=svc, notification_store=notes)
    svc.publish = lambda name, data: dispatcher.on_event(
        Envelope(event=name, data=data, origin="targets")
    )
    caller = store.create(
        name="to n8n", trigger_event="inbox.captured", action=TargetAction(target="hook")
    )
    alarm = store.create(
        name="alarm",
        trigger_event="target.failed",
        action=NotificationAction(title_template="call to {{data.target}} failed"),
    )
    dispatcher.on_event(_event())
    for _ in range(5):
        await dispatcher.deliver_due()
    assert outbox.list_for_automation(caller.id, limit=1)[0].status == "dead"
    [row] = outbox.list_for_automation(alarm.id, limit=5)
    assert row.status == "delivered"
    assert [n.title for n in notes.list()] == [
        "call to hook failed",
        "The automation to n8n does not work any more",
    ]


async def test_automations_that_react_to_failed_calls_cannot_feed_each_other_forever(
    tmp_path: Path,
) -> None:
    svc, _ = service(tmp_path, lambda r: httpx.Response(200))
    svc.store.create(
        parse_target(
            {"kind": "http", "name": "hook", "url": "https://h.example/", "enabled": False}
        )
    )
    store, outbox, dispatcher = _dispatcher(tmp_path, svc)
    svc.publish = lambda name, data: dispatcher.on_event(
        Envelope(event=name, data=data, origin="targets")
    )
    start = store.create(
        name="start", trigger_event="inbox.captured", action=TargetAction(target="hook")
    )
    rules = [
        store.create(
            name=f"retry {n}", trigger_event="target.failed", action=TargetAction(target="hook")
        )
        for n in range(2)
    ]
    dispatcher.on_event(_event())
    for _ in range(20):
        if not await dispatcher.deliver_due():
            break
    else:
        raise AssertionError("the automations kept triggering each other")
    assert outbox.list_for_automation(start.id, limit=5)[0].status == "dead"
    # Each rule reacts to the first failure and to the other rule's, never
    # to a failure its own call caused.
    for rule in rules:
        assert len(outbox.list_for_automation(rule.id, limit=10)) == 2


async def test_an_address_with_a_password_is_refused_without_repeating_it(
    tmp_path: Path,
) -> None:
    """Issue #1157: the refusal names ``url_secret`` and never the password."""
    svc, _ = service(tmp_path, lambda _: httpx.Response(204))
    app = FastAPI()
    app.include_router(build_targets_router(svc))
    async with _client(app) as client:
        answer = await client.post(
            "/api/targets",
            json={
                "target": {
                    "kind": "http",
                    "name": "hook",
                    "url": "https://ops:hunter2-secret@hooks.example.com/in",
                }
            },
        )
    assert answer.status_code == 422
    assert "url_secret" in answer.text
    assert "hunter2" not in answer.text
    assert svc.store.get("hook") is None


async def test_a_target_cannot_be_named_like_the_kind_list(tmp_path: Path) -> None:
    """Issue #1163: ``GET /api/targets/kinds`` answered with the kind list,
    so a target named ``kinds`` could not be read by name."""
    svc, _ = service(tmp_path, lambda _: httpx.Response(204))
    app = FastAPI()
    app.include_router(build_targets_router(svc))
    async with _client(app) as client:
        answer = await client.post(
            "/api/targets",
            json={"target": {"kind": "http", "name": "kinds", "url": "https://example.com/"}},
        )
        assert answer.status_code == 422
        assert "reserved" in answer.text
        assert svc.store.get("kinds") is None
        kinds = await client.get("/api/targets/kinds")
        assert isinstance(kinds.json(), list)


def test_a_target_name_with_a_trailing_newline_is_refused() -> None:
    with pytest.raises(ValueError, match="name cannot be used"):
        parse_target({"kind": "http", "name": "hook\n", "url": "https://example.com/"})


async def test_an_invalid_record_in_targets_yaml_loads_switched_off_and_editable(
    tmp_path: Path,
) -> None:
    """Issue #1196: one invalid record (valid on an earlier build, or hand
    edited) stopped the whole hub start. It now loads switched off, says
    what is wrong, is never called, and can be fixed by saving it again; a
    record wrong in shape is kept in the file as it is."""
    import yaml

    home = tmp_path / "home"
    home.mkdir()
    (home / "targets.yaml").write_text(
        yaml.safe_dump(
            {
                "targets": [
                    {
                        "kind": "http",
                        "name": "page",
                        "url": "https://h.example/in",
                        "content_type": "text/html",
                        "body_template": "<p>{{text}}</p>",
                    },
                    {"kind": "http", "name": "fine", "url": "https://h.example/ok"},
                    {"kind": "carrier-pigeon", "name": "odd"},
                ]
            }
        ),
        encoding="utf-8",
    )
    svc, fake = service(tmp_path, lambda _: httpx.Response(204))
    assert {r.name for r in svc.store.records()} == {"page", "fine"}
    app = FastAPI()
    app.include_router(build_targets_router(svc))
    async with _client(app) as client:
        listed = (await client.get("/api/targets")).json()
        by_name = {item["target"]["name"]: item for item in listed}
        assert by_name["page"]["target"]["enabled"] is False
        assert "JSON, form" in by_name["page"]["problem"]
        assert by_name["fine"]["problem"] is None
        one = await client.get("/api/targets/page")
        assert one.status_code == 200 and one.json()["problem"]

        tested = (await client.post("/api/targets/page/test", json={})).json()
        assert tested["ok"] is False and "not valid" in tested["detail"]
        enabled = await client.patch("/api/targets/page", json={"enabled": True})
        assert enabled.status_code == 400
        assert fake.requests == []

        fixed = await client.put(
            "/api/targets/page",
            json={
                "target": {
                    "kind": "http",
                    "name": "page",
                    "url": "https://h.example/in",
                    "content_type": "text/plain",
                    "body_template": "{{text}}",
                }
            },
        )
        assert fixed.status_code == 200, fixed.text
        assert fixed.json()["problem"] is None
        assert (await client.patch("/api/targets/page", json={"enabled": True})).status_code == 200
        assert (await client.post("/api/targets/page/test", json={})).json()["ok"] is True

    saved = yaml.safe_load((home / "targets.yaml").read_text(encoding="utf-8"))["targets"]
    assert {"kind": "carrier-pigeon", "name": "odd"} in saved


async def test_an_invalid_target_never_shows_the_credentials_it_holds(
    tmp_path: Path,
) -> None:
    """A ``targets.yaml`` record with a plain ``Authorization`` value or a
    token in its address loads switched off (issue #1196), but the REST view
    returned those values, also to a caller nobody signed in as. Every view
    now leaves the credentials out; the hub keeps them in the file until the
    owner saves the target valid, and the view cannot be saved back as is."""
    import yaml

    home = tmp_path / "home"
    home.mkdir()
    records = [
        {
            "kind": "http",
            "name": "header",
            "url": "https://h.example/in",
            "headers": [
                {"name": "Authorization", "value": "Bearer SECRET-header-token"},
                {"name": "X-Trace", "value": "visible"},
            ],
        },
        {"kind": "http", "name": "query", "url": "https://h.example/in?a=1&token=SECRET-query"},
        {"kind": "http", "name": "userinfo", "url": "https://ops:SECRET-pass@h.example/in"},
    ]
    (home / "targets.yaml").write_text(yaml.safe_dump({"targets": records}), encoding="utf-8")
    svc, _ = service(tmp_path, lambda _: httpx.Response(204))
    app = FastAPI()
    app.include_router(build_targets_router(svc))
    anonymous = httpx.AsyncClient(
        transport=httpx.ASGITransport(app=LocaleMiddleware(app)), base_url="http://hub"
    )
    async with anonymous as client:
        listed = await client.get("/api/targets")
        assert listed.status_code == 200
        by_name = {item["target"]["name"]: item for item in listed.json()}
        assert set(by_name) == {"header", "query", "userinfo"}
        assert all(item["problem"] for item in by_name.values())
        answers = [listed.text]
        for name in by_name:
            answers.append((await client.get(f"/api/targets/{name}")).text)
            answers.append(
                (await client.patch(f"/api/targets/{name}", json={"enabled": False})).text
            )
        for text in answers:
            assert "SECRET" not in text
        headers = {h["name"]: h for h in by_name["header"]["target"]["headers"]}
        assert headers["X-Trace"]["value"] == "visible"
        assert by_name["query"]["target"]["url"].startswith("https://h.example/in?a=1&token=")

    async with _client(app) as client:
        # The view, sent back unchanged, is refused: what stands in for the
        # credential is never saved as the credential.
        for name in by_name:
            echoed = {k: v for k, v in by_name[name]["target"].items() if not k.endswith("_at")}
            again = await client.put(f"/api/targets/{name}", json={"target": echoed})
            assert again.status_code == 422, again.text
        added = await client.post(
            "/api/targets", json={"target": {"kind": "http", "name": "new", "url": "https://n.ex/"}}
        )
        assert added.status_code == 200, added.text

    saved = (home / "targets.yaml").read_text(encoding="utf-8")
    for secret in ("SECRET-header-token", "SECRET-query", "SECRET-pass"):
        assert secret in saved


async def test_a_malformed_target_never_shows_a_credential(tmp_path: Path) -> None:
    """Issue #1269 item 6: masking decided on the exact header name and on
    an address that parsed. A header stored as ``Authorization `` (trailing
    space) or ``AUTHORIZATION:`` was refused by validation but shown with
    its value; an address with an unbalanced IPv6 bracket made the parser
    raise, so its token came back in full, to a caller nobody signed in as.
    Masking now fails closed: a header name that is not a clean token counts
    as a credential, and an address that does not parse cleanly is hidden
    as a whole."""
    import yaml

    home = tmp_path / "home"
    home.mkdir()
    records = [
        {
            "kind": "http",
            "name": "spaced",
            "url": "https://h.example/in",
            "headers": [
                {"name": "Authorization ", "value": "Bearer SECRET-trailing-space"},
                {"name": " x-api-key", "value": "SECRET-leading-space"},
                {"name": "AUTHORIZATION:", "value": "SECRET-colon", "prefix": "SECRET-prefix"},
                {"name": "X-Trace", "value": "visible"},
            ],
        },
        {
            # rc24 review, M6: the credential typed into the prefix, next to
            # a secret or to nothing at all.
            "kind": "http",
            "name": "prefixed",
            "url": "https://h.example/in",
            "headers": [
                {"name": "Authorization ", "secret": "hook-token", "prefix": "SECRET-p1"},
                {"name": "Authorization", "prefix": "SECRET-p2"},
                {"name": "Authorization", "secret": "hook-token", "prefix": "SECRET-p3\n"},
            ],
        },
        {"kind": "http", "name": "bracket", "url": "https://[::1/in?token=SECRET-bracket"},
        {"kind": "http", "name": "closing", "url": "https://h.example]/in?token=SECRET-closing"},
        {"kind": "http", "name": "userbracket", "url": "https://ops:SECRET-ub@[::1/in"},
        {"kind": "http", "name": "port", "url": "https://h.example:99999/in?token=SECRET-port"},
        {"kind": "http", "name": "space", "url": "https://h.example/in ?token=SECRET-space"},
    ]
    (home / "targets.yaml").write_text(yaml.safe_dump({"targets": records}), encoding="utf-8")
    svc, _ = service(tmp_path, lambda _: httpx.Response(204))
    app = FastAPI()
    app.include_router(build_targets_router(svc))
    anonymous = httpx.AsyncClient(
        transport=httpx.ASGITransport(app=LocaleMiddleware(app)), base_url="http://hub"
    )
    async with anonymous as client:
        listed = await client.get("/api/targets")
        assert listed.status_code == 200
        by_name = {item["target"]["name"]: item for item in listed.json()}
        assert set(by_name) == {r["name"] for r in records}
        answers = [listed.text]
        for name in by_name:
            answers.append((await client.get(f"/api/targets/{name}")).text)
        for text in answers:
            assert "SECRET" not in text
        headers = by_name["spaced"]["target"]["headers"]
        assert [h["value"] for h in headers[:3]] == ["***", "***", "***"]
        assert headers[2]["prefix"] == "***"
        assert headers[-1]["name"] == "X-Trace" and headers[-1]["value"] == "visible"
        prefixed = by_name["prefixed"]["target"]["headers"]
        assert [h["prefix"] for h in prefixed] == ["***", "***", "***"]
        assert [h["name"] for h in prefixed] == ["***", "Authorization", "Authorization"]
        for name in ("bracket", "closing", "userbracket", "port", "space"):
            assert by_name[name]["target"]["url"] == "***"


@pytest.mark.parametrize(
    "header",
    [
        {"name": "***", "secret": "hook-token"},
        {"name": "Authorization", "secret": "hook-token", "prefix": "***"},
    ],
)
def test_a_hidden_header_sent_back_unchanged_is_refused(header: dict[str, str]) -> None:
    """``***`` is a valid header name by its characters: saving a target's
    view as it was shown made it valid, and sent the secret under that name."""
    record = {"kind": "http", "name": "hook", "url": "https://h.example/", "headers": [header]}
    with pytest.raises(ValidationError):
        parse_target(record)


async def test_a_routine_whose_outcome_could_not_be_written_is_not_fired_again(
    tmp_path: Path,
) -> None:
    """The call went out, then the outbox could not be written (a full disk).
    The hub keeps running and finds the row again: it may have arrived, just
    as after a stop, also when the automation was switched off in between."""
    svc, fake = service(
        tmp_path,
        lambda r: httpx.Response(200, json={"claude_code_session_url": "https://claude.ai/x"}),
        secrets={"triage-token": TOKEN},
    )
    svc.store.create(parse_target(ROUTINE))
    store, outbox, dispatcher = _dispatcher(tmp_path, svc)
    automation = store.create(
        name="triage", trigger_event="inbox.captured", action=TargetAction(target="triage")
    )

    def full(row_id: int) -> None:
        raise sqlite3.OperationalError("database or disk is full")

    outbox.mark_delivered = full  # type: ignore[method-assign]
    dispatcher.on_event(_event())
    with pytest.raises(sqlite3.OperationalError):
        await dispatcher.deliver_due()
    store.set_enabled(automation.id, False)
    await dispatcher.deliver_due()
    store.set_enabled(automation.id, True)
    outbox._conn.execute("UPDATE deliveries SET next_attempt_at = 0")
    await dispatcher.deliver_due()
    [row] = outbox.list_for_automation(automation.id, limit=5)
    assert row.status == "unclear"
    assert len(fake.requests) == 1


async def test_an_automation_waits_as_long_as_the_target_asked(tmp_path: Path) -> None:
    """Issue #1165: on ``429`` with ``Retry-After: 300`` the outbox used only
    its own backoff (seconds) and could use up every attempt before the
    service's wait was over."""
    import time

    svc, fake = service(tmp_path, lambda r: httpx.Response(429, headers={"Retry-After": "300"}))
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
    before = time.time()
    await dispatcher.deliver_due()
    [row] = outbox.list_for_automation(automation.id, limit=5)
    assert row.status == "pending" and row.attempts == 1
    (next_at,) = outbox._conn.execute(
        "SELECT next_attempt_at FROM deliveries WHERE id = ?", (row.id,)
    ).fetchone()
    assert next_at - before >= 299
    # Not due again until then.
    assert await dispatcher.deliver_due() == 0
    assert len(fake.requests) == 1

    # A wait beyond the bound is cut to an hour.
    svc2, _ = service(
        tmp_path / "b", lambda r: httpx.Response(429, headers={"Retry-After": "86400"})
    )
    svc2.store.create(
        parse_target({"kind": "http", "name": "hook", "url": "https://h.example.com/"})
    )
    store2, outbox2, dispatcher2 = _dispatcher(tmp_path / "b", svc2)
    automation2 = store2.create(
        name="to n8n",
        trigger_event="inbox.captured",
        action=TargetAction(target="hook", text_template="x"),
    )
    dispatcher2.on_event(_event())
    before = time.time()
    await dispatcher2.deliver_due()
    [row2] = outbox2.list_for_automation(automation2.id, limit=5)
    (next_at,) = outbox2._conn.execute(
        "SELECT next_attempt_at FROM deliveries WHERE id = ?", (row2.id,)
    ).fetchone()
    assert 3590 <= next_at - before <= 3610


# ------------------------------------------------------ kept sessions (#1154)

MANAGED = {
    "kind": "claude_managed_agent",
    "name": "support",
    "api_key_secret": "anthropic",
    "agent_id": "agent_011abc",
    "environment_id": "env_011abc",
}


class _ManagedAgents:
    """Managed Agents sessions, each created for the agent the request named;
    a creation can be held until the test lets it finish."""

    def __init__(self) -> None:
        self.created: dict[str, str] = {}
        self.messages: list[str] = []
        self.hold: Any = None

    async def __call__(self, request: httpx.Request) -> httpx.Response:
        import json

        if request.method == "POST" and request.url.path == "/v1/sessions":
            if self.hold is not None:
                await self.hold.wait()
            session = f"sesn_{len(self.created) + 1:03d}"
            self.created[session] = json.loads(request.content)["agent"]
            return httpx.Response(200, json={"id": session})
        session = request.url.path.split("/")[3]
        self.messages.append(session)
        return httpx.Response(200, json={"data": [{"id": "sevt_1", "type": "user.message"}]})


def _chat(text: str = "hi") -> Any:
    from palaia_hub.targets.framing import Forward

    return Forward(text=text, source="a test", conversation="telegram:ops:-1", call_id=text)


async def test_a_new_label_keeps_the_kept_sessions_and_a_new_agent_drops_them(
    tmp_path: Path,
) -> None:
    """Issue #1154: every edit, even of the label, dropped every kept session."""
    agents = _ManagedAgents()
    svc, _ = service(tmp_path, agents, secrets={"anthropic": "sk-ant-api-x"})
    app = FastAPI()
    app.include_router(build_targets_router(svc))
    async with _client(app) as client:
        assert (await client.post("/api/targets", json={"target": MANAGED})).status_code == 200
        assert (await svc.call("support", _chat("one"), rule="r")).ok
        relabelled = {**MANAGED, "label": "Support", "max_calls_per_hour": 50}
        assert (
            await client.put("/api/targets/support", json={"target": relabelled})
        ).status_code == 200
        assert (await svc.call("support", _chat("two"), rule="r")).ok
        assert list(agents.created) == ["sesn_001"]
        assert agents.messages == ["sesn_001", "sesn_001"]

        moved = {**relabelled, "agent_id": "agent_022def"}
        assert (await client.put("/api/targets/support", json={"target": moved})).status_code == 200
        assert (await svc.call("support", _chat("three"), rule="r")).ok
        assert agents.created == {"sesn_001": "agent_011abc", "sesn_002": "agent_022def"}
        assert agents.messages[-1] == "sesn_002"


async def test_a_session_created_for_the_old_agent_is_not_kept_after_the_change(
    tmp_path: Path,
) -> None:
    """Issue #1154: a creation that began before the target was pointed at
    another agent stored its old session again, so the chat kept talking to
    the old agent."""
    import asyncio

    agents = _ManagedAgents()
    svc, _ = service(tmp_path, agents, secrets={"anthropic": "sk-ant-api-x"})
    app = FastAPI()
    app.include_router(build_targets_router(svc))
    async with _client(app) as client:
        assert (await client.post("/api/targets", json={"target": MANAGED})).status_code == 200
        agents.hold = asyncio.Event()
        slow = asyncio.ensure_future(svc.call("support", _chat("one"), rule="r"))
        await asyncio.sleep(0.05)
        moved = {**MANAGED, "agent_id": "agent_022def"}
        assert (await client.put("/api/targets/support", json={"target": moved})).status_code == 200
        agents.hold.set()
        assert (await slow).ok
        agents.hold = None
        assert (await svc.call("support", _chat("two"), rule="r")).ok
    assert agents.created == {"sesn_001": "agent_011abc", "sesn_002": "agent_022def"}
    assert agents.messages == ["sesn_001", "sesn_002"]


def test_sessions_kept_before_generations_existed_are_adopted(tmp_path: Path) -> None:
    """A ledger written before issue #1154 keeps its sessions on upgrade."""
    import sqlite3

    from palaia_hub.targets.ledger import TargetLedger

    path = tmp_path / "targets.sqlite3"
    conn = sqlite3.connect(path)
    conn.executescript(
        "CREATE TABLE conversations (target TEXT NOT NULL, conversation TEXT NOT NULL, "
        "session TEXT NOT NULL, updated_at REAL NOT NULL, PRIMARY KEY (target, conversation));"
        "INSERT INTO conversations VALUES ('support', 'telegram:ops:-1', 'sesn_old', 0);"
    )
    conn.commit()
    conn.close()
    ledger = TargetLedger(path)
    generation = parse_target(MANAGED).session_generation()
    assert ledger.session_for("support", "telegram:ops:-1", generation) == "sesn_old"
    ledger.close()


@pytest.mark.parametrize("missing", [(), ("source",), ("marker", "source")])
async def test_a_retry_after_a_rename_sends_the_same_request(
    tmp_path: Path, missing: tuple[str, ...]
) -> None:
    """The automation is renamed between two attempts (#1260 item 10): the
    retry has the same ``Idempotency-Key``, so it must have the same body. A
    row an earlier version queued without the marker (#1258 item 7: rc22) or
    the source gets them once, kept before the first attempt."""
    answers = iter([httpx.Response(503), httpx.Response(503), httpx.Response(200)])
    svc, fake = service(tmp_path, lambda r: next(answers))
    svc.store.create(
        parse_target({"kind": "http", "name": "hook", "url": "https://h.example.com/"})
    )
    store, outbox, dispatcher = _dispatcher(tmp_path, svc)
    automation = store.create(
        name="old name", trigger_event="inbox.captured", action=TargetAction(target="hook")
    )
    dispatcher.on_event(_event())
    [row] = outbox.all_rows()
    rendered = {k: v for k, v in row.rendered_action.items() if k not in missing}
    outbox._conn.execute("UPDATE deliveries SET rendered_action = ?", (json.dumps(rendered),))
    await dispatcher.deliver_due()
    store.update(automation.id, name="new name")
    for _ in range(2):
        outbox._conn.execute("UPDATE deliveries SET next_attempt_at = 0")
        await dispatcher.deliver_due()
    [row] = outbox.all_rows()
    assert row.status == "delivered"
    assert len(fake.requests) == 3
    assert len({r.headers["idempotency-key"] for r in fake.requests}) == 1
    assert len({r.content for r in fake.requests}) == 1
    assert "'old name'" in fake.json()["source"]
