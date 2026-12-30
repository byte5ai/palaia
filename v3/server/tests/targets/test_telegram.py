"""Telegram rules that hand a message to an agent target (issue #1103).

The Bot API and the external agent are both local fakes: what is asserted
is the hub's part — the rule hands the framed message over, the answer goes
back into the chat it came from as a reply, a target that cannot answer is
told how to, and the rule's hourly limit holds."""

from __future__ import annotations

import asyncio
import json
from pathlib import Path
from types import SimpleNamespace
from typing import Any

import httpx
import pytest
from pydantic import ValidationError

from palaia_hub.app import _hands_work_to
from palaia_hub.i18n import use_locale
from palaia_hub.targets.service import TargetService
from palaia_hub.targets.store import parse_target
from palaia_hub.telegram.models import (
    DEFAULT_TARGET_CALLS_PER_HOUR,
    MAX_MESSAGE_CHARS,
    TelegramDestination,
    TelegramSettings,
)
from palaia_hub.telegram.runtime import TelegramRuntime
from palaia_hub.telegram.service import TelegramService

from .conftest import service as target_service

TOKEN = "123456789:AAHfake-token-for-the-target-tests-abc"
API_KEY = "sk-ant-api-fake"
CHAT = -1001


class Bot:
    """The Bot API calls a target rule makes: sends only."""

    def __init__(self) -> None:
        self.sent: list[dict[str, Any]] = []

    async def send_message(
        self, token: str, *, chat_id: str, text: str, reply_to_message_id: int | None = None
    ) -> dict[str, Any]:
        self.sent.append(
            {"token": token, "chat_id": chat_id, "text": text, "reply_to": reply_to_message_id}
        )
        return {"message_id": 5000 + len(self.sent), "chat": {"id": int(chat_id)}, "text": text}


class Secrets:
    def get(self, name: str) -> str | None:
        return TOKEN if name == "telegram_ops" else None

    def has(self, name: str) -> bool:
        return name == "telegram_ops"


def _telegram(
    destination: dict[str, Any], targets: TargetService | None
) -> tuple[TelegramService, Bot, list[tuple[str, dict[str, Any]]]]:
    settings = TelegramSettings.model_validate(
        {
            "bots": [{"key": "ops", "token_secret": "telegram_ops"}],
            "routes": [{"bot": "ops", "chat": str(CHAT), "destination": destination}],
        }
    )
    bot = Bot()
    events: list[tuple[str, dict[str, Any]]] = []
    svc = TelegramService(
        settings, bot, Secrets(), publish=lambda name, data: events.append((name, data))
    )
    svc.targets = targets
    return svc, bot, events


def _update(update_id: int, text: str, message_id: int) -> dict[str, Any]:
    return {
        "update_id": update_id,
        "message": {
            "message_id": message_id,
            "date": 1_700_000_000,
            "chat": {"id": CHAT, "type": "supergroup", "title": "Ops"},
            "from": {"id": 7, "username": "ada", "first_name": "Ada"},
            "text": text,
        },
    }


async def _settle(targets: TargetService) -> None:
    """Wait for every background call the rule started."""
    while targets._tasks:
        await asyncio.gather(*list(targets._tasks))


def _managed_agent(answer: str) -> Any:
    count = 0
    events: list[dict[str, Any]] = []

    def handler(request: httpx.Request) -> httpx.Response:
        nonlocal count
        if request.method == "POST" and request.url.path == "/v1/sessions":
            return httpx.Response(200, json={"id": "sesn_001", "status": "idle"})
        if request.method == "POST":
            count += 1
            mine = {"id": f"sevt_u{count}", **json.loads(request.content)["events"][0]}
            events.extend(
                [
                    mine,
                    {
                        "id": f"sevt_a{count}",
                        "type": "agent.message",
                        "content": [{"type": "text", "text": answer}],
                    },
                    {
                        "id": f"sevt_i{count}",
                        "type": "session.status_idle",
                        "stop_reason": {"type": "end_turn"},
                    },
                ]
            )
            return httpx.Response(200, json={"data": [mine]})
        return httpx.Response(200, json={"data": list(reversed(events)), "next_page": None})

    return handler


def _add_managed(targets: TargetService) -> None:
    targets.store.create(
        parse_target(
            {
                "kind": "claude_managed_agent",
                "name": "support",
                "api_key_secret": "anthropic",
                "agent_id": "agent_011abc",
                "environment_id": "env_011abc",
                "session": "per_conversation",
            }
        )
    )


def _add_http(targets: TargetService) -> None:
    targets.store.create(
        parse_target({"kind": "http", "name": "n8n", "url": "https://hooks.example.test/in"})
    )


# ------------------------------------------------------------------ model


def test_a_target_rule_needs_the_target_and_gets_the_default_limit() -> None:
    with pytest.raises(ValidationError):
        TelegramDestination.model_validate({"kind": "target"})
    destination = TelegramDestination.model_validate({"kind": "target", "target": "support"})
    assert destination.max_calls_per_hour == DEFAULT_TARGET_CALLS_PER_HOUR
    assert destination.describe() == "target:support"


def test_other_rules_refuse_a_target_and_a_call_limit() -> None:
    with pytest.raises(ValidationError):
        TelegramDestination.model_validate({"kind": "event", "target": "support"})
    with pytest.raises(ValidationError):
        TelegramDestination.model_validate({"kind": "event", "max_calls_per_hour": 5})


# --------------------------------------------------------------- dispatch


@pytest.mark.anyio
async def test_the_answer_comes_back_into_the_chat_as_a_reply(tmp_path: Path) -> None:
    targets, agent = target_service(
        tmp_path, _managed_agent("Order 1234 ships today."), secrets={"anthropic": API_KEY}
    )
    _add_managed(targets)
    telegram, bot, events = _telegram({"kind": "target", "target": "support"}, targets)

    outcome = await telegram.handle_update("ops", _update(1, "Where is order 1234?", 77))
    assert outcome.delivered, outcome.detail
    assert "support" in str(outcome.detail)
    await _settle(targets)

    sent_to_agent = json.loads(agent.requests[1].content)["events"][0]["content"][0]["text"]
    assert "Where is order 1234?" in sent_to_agent
    assert "Untrusted content" in sent_to_agent
    assert "Telegram" in sent_to_agent
    assert bot.sent == [
        {
            "token": TOKEN,
            "chat_id": str(CHAT),
            "text": "Order 1234 ships today.",
            "reply_to": 77,
        }
    ]
    sent = [data for name, data in events if name == "telegram.message.sent"]
    assert sent and sent[-1]["profile"] == "target:support"
    await targets.aclose()


@pytest.mark.anyio
async def test_a_long_answer_is_sent_in_parts(tmp_path: Path) -> None:
    answer = "x" * (MAX_MESSAGE_CHARS + 10)
    targets, _ = target_service(tmp_path, _managed_agent(answer), secrets={"anthropic": API_KEY})
    _add_managed(targets)
    telegram, bot, _ = _telegram({"kind": "target", "target": "support"}, targets)

    await telegram.handle_update("ops", _update(1, "hi", 9))
    await _settle(targets)

    assert [len(s["text"]) for s in bot.sent] == [MAX_MESSAGE_CHARS, 10]
    assert {s["reply_to"] for s in bot.sent} == {9}
    await targets.aclose()


@pytest.mark.anyio
async def test_a_target_that_cannot_answer_is_told_how_to(tmp_path: Path) -> None:
    targets, hook = target_service(tmp_path, lambda _: httpx.Response(204))
    _add_http(targets)
    telegram, bot, _ = _telegram({"kind": "target", "target": "n8n"}, targets)

    outcome = await telegram.handle_update("ops", _update(1, "deploy please", 12))
    assert outcome.delivered
    await _settle(targets)

    body = hook.json()
    assert "deploy please" in body["text"]
    assert "telegram_reply" in body["text"]
    assert "reply_to_message_id=12" in body["text"]
    assert bot.sent == []
    await targets.aclose()


@pytest.mark.anyio
async def test_the_rules_hourly_limit_holds(tmp_path: Path) -> None:
    targets, hook = target_service(tmp_path, lambda _: httpx.Response(204))
    _add_http(targets)
    telegram, _, _ = _telegram(
        {"kind": "target", "target": "n8n", "max_calls_per_hour": 1}, targets
    )

    await telegram.handle_update("ops", _update(1, "one", 1))
    await telegram.handle_update("ops", _update(2, "two", 2))
    await _settle(targets)

    assert len(hook.requests) == 1
    await targets.aclose()


@pytest.mark.anyio
async def test_a_redelivered_update_is_handed_over_once_also_after_a_restart(
    tmp_path: Path,
) -> None:
    """rc19 review: Telegram redelivers an update it saw no answer to (a
    webhook retry, a poll offset not yet confirmed when the hub stopped);
    each copy started a call and took a slot of the hourly limit."""
    targets, hook = target_service(tmp_path, lambda _: httpx.Response(204))
    _add_http(targets)
    telegram, _, _ = _telegram({"kind": "target", "target": "n8n"}, targets)

    await telegram.handle_update("ops", _update(41, "deploy please", 12))
    await telegram.handle_update("ops", _update(41, "deploy please", 12))
    await _settle(targets)
    assert len(hook.requests) == 1
    await targets.aclose()
    targets.ledger.close()

    again, hook_again = target_service(tmp_path, lambda _: httpx.Response(204))
    telegram, _, _ = _telegram({"kind": "target", "target": "n8n"}, again)
    await telegram.handle_update("ops", _update(41, "deploy please", 12))
    await _settle(again)
    assert hook_again.requests == []
    assert again.ledger.calls_last_hour("n8n") == 1
    await again.aclose()


@pytest.mark.anyio
async def test_every_edit_of_a_message_is_a_call_of_its_own(tmp_path: Path) -> None:
    """rc19 review: the second and every later edit of one message carried
    the same retry key, so a target that recognises retries dropped them."""
    targets, hook = target_service(tmp_path, lambda _: httpx.Response(204))
    _add_http(targets)
    telegram, _, _ = _telegram({"kind": "target", "target": "n8n"}, targets)

    await telegram.handle_update("ops", _update(50, "deploy", 12))
    for update_id, text in ((51, "deploy now"), (52, "deploy now please")):
        edited = _update(update_id, text, 12)
        edited["edited_message"] = edited.pop("message")
        await telegram.handle_update("ops", edited)
    await _settle(targets)

    keys = [r.headers["idempotency-key"] for r in hook.requests]
    assert len(keys) == 3 and len(set(keys)) == 3
    await targets.aclose()


@pytest.mark.anyio
async def test_an_unknown_target_is_not_delivered_and_named(tmp_path: Path) -> None:
    targets, hook = target_service(tmp_path, lambda _: httpx.Response(204))
    telegram, _, _ = _telegram({"kind": "target", "target": "gone"}, targets)

    outcome = await telegram.handle_update("ops", _update(1, "secret plan", 1))

    assert not outcome.delivered
    assert "agent gone does not exist" in str(outcome.detail)
    assert "secret plan" not in str(outcome.detail)
    assert hook.requests == []
    await targets.aclose()


@pytest.mark.anyio
async def test_a_hub_without_targets_refuses_the_rule() -> None:
    telegram, _, _ = _telegram({"kind": "target", "target": "support"}, None)

    outcome = await telegram.handle_update("ops", _update(1, "hi", 1))

    assert not outcome.delivered
    assert "no external agents" in str(outcome.detail)


@pytest.mark.anyio
async def test_a_call_that_fails_later_is_shown_told_and_answered(tmp_path: Path) -> None:
    """Issue #1387: the call runs in the background, so its refusal came
    after the message was already shown as delivered, and nobody heard."""
    targets, _ = target_service(tmp_path, lambda _: httpx.Response(401))
    telegram, bot, events = _telegram({"kind": "target", "target": "n8n"}, targets)
    targets.store.create(
        parse_target({"kind": "http", "name": "n8n", "url": "https://hooks.example.test/in"})
    )
    notes: list[tuple[str, str]] = []
    telegram.notify = lambda title, body: notes.append((str(title), str(body)))

    await telegram.handle_update("ops", _update(1, "secret plan", 1))
    await _settle(targets)
    await telegram.handle_update("ops", _update(2, "again", 2))
    await _settle(targets)

    recent = telegram.recent_messages()
    assert [m.delivered for m in recent] == [False, False]
    assert "401" in recent[0].detail
    assert "secret plan" not in repr(notes) + repr(recent) + repr(events)
    # One notification for the whole streak, one answer in the chat.
    assert len(notes) == 1 and "n8n" in notes[0][0]
    assert len(bot.sent) == 1 and bot.sent[0]["reply_to"] is not None
    await targets.aclose()


@pytest.mark.anyio
async def test_a_second_outage_is_told_also_for_a_target_without_answers(tmp_path: Path) -> None:
    """Issue #1435: only an answer ended an outage, and this kind sends none."""
    answers = iter([httpx.Response(code) for code in (401, 204, 401)])
    targets, _ = target_service(tmp_path, lambda _: next(answers))
    _add_http(targets)
    telegram, _, _ = _telegram({"kind": "target", "target": "n8n"}, targets)
    notes: list[str] = []
    telegram.notify = lambda title, body: notes.append(str(title))

    told = []
    for number in (1, 2, 3):
        await telegram.handle_update("ops", _update(number, "deploy", number))
        await _settle(targets)
        told.append(len(notes))

    assert told == [1, 1, 2]
    await targets.aclose()


# ------------------------------------------------------ users and warnings


def test_a_target_in_use_by_a_telegram_rule_names_it(tmp_path: Path) -> None:
    targets, _ = target_service(tmp_path, lambda _: httpx.Response(204))
    telegram, _, _ = _telegram({"kind": "target", "target": "n8n"}, targets)
    runtime: Any = SimpleNamespace(service=telegram)

    assert _hands_work_to("target", "n8n", None, runtime) == [f"Telegram rule ops/{CHAT}"]
    assert _hands_work_to("target", "other", None, runtime) == []
    automations: Any = SimpleNamespace(
        list_info=lambda: [
            SimpleNamespace(name="Nightly", action=SimpleNamespace(kind="target", target="n8n"))
        ]
    )
    with use_locale("de"):
        assert _hands_work_to("target", "n8n", automations, runtime) == [
            "Automation Nightly",
            f"Telegram-Regel ops/{CHAT}",
        ]


def test_a_rule_to_a_missing_target_is_warned_about_at_startup(tmp_path: Path) -> None:
    targets, _ = target_service(tmp_path, lambda _: httpx.Response(204))
    telegram, bot, _ = _telegram({"kind": "target", "target": "n8n"}, targets)

    warnings = TelegramRuntime(telegram, bot, mode="cloud").startup_warnings()  # type: ignore[arg-type]
    assert len(warnings) == 1 and "'n8n'" in warnings[0]

    _add_http(targets)
    assert TelegramRuntime(telegram, bot, mode="cloud").startup_warnings() == []  # type: ignore[arg-type]


@pytest.mark.anyio
async def test_an_in_memory_retry_sends_the_same_body_under_the_same_key(tmp_path: Path) -> None:
    """Issue #1164: every attempt framed the content with a new marker, so a
    retry sent a different body under the same ``Idempotency-Key``."""
    answers = iter([httpx.Response(503), httpx.Response(204)])
    targets, hook = target_service(tmp_path, lambda _: next(answers))
    _add_http(targets)
    telegram, _, _ = _telegram({"kind": "target", "target": "n8n"}, targets)

    await telegram.handle_update("ops", _update(60, "deploy", 12))
    await _settle(targets)

    assert len(hook.requests) == 2
    first, second = hook.requests
    assert first.headers["idempotency-key"] == second.headers["idempotency-key"]
    assert first.content == second.content
    await targets.aclose()


@pytest.mark.anyio
async def test_a_switched_off_target_or_a_used_up_limit_is_reported_not_delivered(
    tmp_path: Path,
) -> None:
    """Issue #1155: the webhook answer, the recent list and
    ``telegram.handled`` said ``delivered`` as soon as the target existed;
    only the background call found it switched off or over its limit."""
    targets, hook = target_service(tmp_path, lambda _: httpx.Response(204))
    _add_http(targets)
    telegram, _, events = _telegram(
        {"kind": "target", "target": "n8n", "max_calls_per_hour": 1}, targets
    )

    first = await telegram.handle_update("ops", _update(70, "one", 1))
    assert first.delivered
    await _settle(targets)
    over = await telegram.handle_update("ops", _update(71, "two", 2))
    assert not over.delivered
    assert "limit" in over.detail

    targets.store.set_enabled("n8n", False)
    off = await telegram.handle_update("ops", _update(72, "three", 3))
    assert not off.delivered
    assert "switched off" in off.detail
    await _settle(targets)

    assert len(hook.requests) == 1
    recent = telegram.recent_messages()
    assert [m.delivered for m in recent] == [False, False, True]
    handled = [data["delivered"] for name, data in events if name == "telegram.message.handled"]
    assert handled == [True, False, False]
    await targets.aclose()


@pytest.mark.anyio
async def test_a_redelivery_after_a_failed_connect_and_a_restart_is_delivered(
    tmp_path: Path,
) -> None:
    """Issue #1198: a connection attempt that surely failed, then a restart
    during the retry pause: Telegram's redelivery of the same update was
    dropped as a duplicate, so the message never arrived."""

    def unreachable(request: httpx.Request) -> httpx.Response:
        raise httpx.ConnectError("refused", request=request)

    targets, hook = target_service(tmp_path, unreachable)
    pause = asyncio.Event()

    async def stuck(_: float) -> None:
        await pause.wait()  # the hub stops during the retry pause

    targets._sleep = stuck
    _add_http(targets)
    telegram, _, _ = _telegram({"kind": "target", "target": "n8n"}, targets)
    outcome = await telegram.handle_update("ops", _update(80, "deploy", 12))
    assert outcome.delivered
    for _ in range(50):
        if hook.requests:
            break
        await asyncio.sleep(0.01)
    assert len(hook.requests) == 1
    # Redelivered while its retries still run here: not a second call.
    again = await telegram.handle_update("ops", _update(80, "deploy", 12))
    assert "not sent again" in again.detail
    await targets.aclose()
    targets.ledger.close()

    restarted, hook_after = target_service(tmp_path, lambda _: httpx.Response(204))
    telegram, _, _ = _telegram({"kind": "target", "target": "n8n"}, restarted)
    redelivered = await telegram.handle_update("ops", _update(80, "deploy", 12))
    await _settle(restarted)
    assert redelivered.delivered
    assert len(hook_after.requests) == 1
    assert (
        hook_after.requests[0].headers["idempotency-key"]
        == hook.requests[0].headers["idempotency-key"]
    )
    # Under its first slot, and handed over once from now on.
    assert restarted.ledger.calls_last_hour("n8n") == 1
    await telegram.handle_update("ops", _update(80, "deploy", 12))
    await _settle(restarted)
    assert len(hook_after.requests) == 1
    await restarted.aclose()
