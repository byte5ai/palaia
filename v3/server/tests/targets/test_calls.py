"""Issue #1103: calls to each kind of target, against local fakes of the
services as their documentation describes them. No real external call."""

from __future__ import annotations

import json
import logging
import sqlite3
import time
from pathlib import Path
from typing import Any

import httpx
import pytest

from palaia_hub.targets import Forward
from palaia_hub.targets.ledger import UNDELIVERED, Admission, TargetLedger
from palaia_hub.targets.service import TargetService, default_client_factory
from palaia_hub.targets.store import TargetStore, parse_target

from .conftest import Secrets, service

pytestmark = pytest.mark.anyio

TOKEN = "sk-ant-oat01-SECRET-routine-token"
API_KEY = "sk-ant-api03-SECRET-platform-key"
GPT_TOKEN = "SECRET-workspace-agent-token"
HOOK_TOKEN = "SECRET-n8n-header-token"


def _forward(text: str = "hello from Anna", call_id: str = "call-1") -> Forward:
    return Forward(
        text=text,
        source="a Telegram message (bot 'ops', chat -1001, sender 42)",
        conversation="telegram:support:-100123",
        call_id=call_id,
    )


def _add(svc: TargetService, record: dict[str, Any]) -> None:
    svc.store.create(parse_target(record))


# ----------------------------------------------------------------- http


async def test_an_http_call_carries_the_labelled_content_secret_header_and_retry_key(
    tmp_path: Path,
) -> None:
    svc, fake = service(tmp_path, lambda r: httpx.Response(202), secrets={"n8n-token": HOOK_TOKEN})
    _add(
        svc,
        {
            "kind": "http",
            "name": "n8n",
            "url": "https://n8n.example.com/webhook/abc",
            "headers": [
                {"name": "Authorization", "secret": "n8n-token", "prefix": "Bearer "},
                {"name": "X-Team", "value": "ops"},
            ],
        },
    )
    result = await svc.call("n8n", _forward('say "hi"\nnow'), rule="automation:a1")
    assert result.ok, result.detail
    request = fake.requests[0]
    assert request.headers["authorization"] == f"Bearer {HOOK_TOKEN}"
    assert request.headers["x-team"] == "ops"
    assert request.headers["idempotency-key"] == "call-1"
    body = fake.json()
    assert body["untrusted"] is True and body["id"] == "call-1"
    assert body["source"] == "a Telegram message (bot 'ops', chat -1001, sender 42)"
    # The content, JSON-escaped intact, between the two label lines.
    lines = body["text"].split("\n")
    assert lines[0].startswith("[palaia] Untrusted content ")
    assert 'say "hi"' in body["text"] and lines[-1].endswith("ends.")
    assert TOKEN not in str(result.detail)


async def test_an_http_failure_is_retried_with_the_same_key_unless_switched_off(
    tmp_path: Path,
) -> None:
    answers = iter([httpx.Response(503), httpx.Response(200)])
    svc, fake = service(tmp_path, lambda r: next(answers))
    _add(svc, {"kind": "http", "name": "hook", "url": "https://hook.example.com/"})
    result = await svc.call_with_retries("hook", _forward(), rule="telegram:support/-100123")
    assert result.ok
    assert [r.headers["idempotency-key"] for r in fake.requests] == ["call-1", "call-1"]

    svc2, fake2 = service(tmp_path / "b", lambda r: httpx.Response(503))
    _add(svc2, {"kind": "http", "name": "hook", "url": "https://hook.example.com/", "retry": False})
    result2 = await svc2.call_with_retries("hook", _forward(), rule="r")
    assert not result2.ok and not result2.retryable
    assert len(fake2.requests) == 1


async def test_a_body_template_that_is_not_json_is_refused_before_sending(
    tmp_path: Path,
) -> None:
    svc, fake = service(tmp_path, lambda r: httpx.Response(200))
    _add(
        svc,
        {
            "kind": "http",
            "name": "hook",
            "url": "https://hook.example.com/",
            "body_template": '{"text": {{text}}}',
        },
    )
    result = await svc.call("hook", _forward(), rule="r")
    assert not result.ok and not result.retryable
    assert "valid JSON" in str(result.detail)
    assert fake.requests == []


async def test_an_address_on_the_hubs_own_network_is_refused_unless_allowed(
    tmp_path: Path,
) -> None:
    """The real client: the address check runs before any connection."""
    svc = TargetService(
        TargetStore(tmp_path),
        Secrets(),
        TargetLedger(tmp_path / "targets.sqlite3"),
        client_factory=default_client_factory(),
    )
    svc.store.create(
        parse_target({"kind": "http", "name": "lan", "url": "http://127.0.0.1:9/hook"})
    )
    result = await svc.call("lan", _forward(), rule="r")
    assert not result.ok and not result.retryable
    assert "private network" in str(result.detail)
    await svc.aclose()


async def test_the_real_client_keeps_no_cookie_a_target_sets() -> None:
    """A ``Set-Cookie`` from one call never travels with a later one."""
    client = default_client_factory()(False)
    request = httpx.Request("POST", "https://hooks.example.test/in")
    response = httpx.Response(200, headers={"set-cookie": "session=abc; Path=/"}, request=request)
    client.cookies.extract_cookies(response)
    assert len(client.cookies.jar) == 0
    await client.aclose()


async def test_a_missing_secret_is_named_and_nothing_is_sent(tmp_path: Path) -> None:
    svc, fake = service(tmp_path, lambda r: httpx.Response(200))
    _add(svc, {"kind": "http", "name": "zap", "url_secret": "zapier-hook"})
    result = await svc.call("zap", _forward(), rule="r")
    assert not result.ok and not result.retryable
    assert "'zapier-hook'" in str(result.detail)
    assert fake.requests == []
    info = svc.info(svc.store.require("zap"))
    assert info.missing_secrets == ["zapier-hook"]


# --------------------------------------------------------------- routine


def _routine(svc: TargetService) -> None:
    _add(
        svc,
        {
            "kind": "claude_routine",
            "name": "triage",
            "routine_id": "trig_01ABC",
            "token_secret": "triage-token",
        },
    )


async def test_a_routine_fire_matches_the_documented_request(tmp_path: Path) -> None:
    def answer(request: httpx.Request) -> httpx.Response:
        return httpx.Response(
            200,
            json={
                "type": "routine_fire",
                "claude_code_session_id": "session_01X",
                "claude_code_session_url": "https://claude.ai/code/session_01X",
            },
        )

    svc, fake = service(tmp_path, answer, secrets={"triage-token": TOKEN})
    _routine(svc)
    result = await svc.call("triage", _forward("x" * 70_000), rule="r")
    assert result.ok and result.link == "https://claude.ai/code/session_01X"
    request = fake.requests[0]
    assert request.method == "POST"
    assert request.url.path == "/v1/claude_code/routines/trig_01ABC/fire"
    assert request.headers["authorization"] == f"Bearer {TOKEN}"
    assert request.headers["anthropic-version"] == "2023-06-01"
    assert request.headers["anthropic-beta"] == "experimental-cc-routine-2026-04-01"
    text = fake.json()["text"]
    assert len(text) <= 65_536 and text.startswith("[palaia] Untrusted content ")


@pytest.mark.parametrize(
    ("status", "retryable"),
    [
        (429, True),  # refused before a session was made
        (500, False),  # may have started one: a retry could start a second
        (503, False),
        (401, False),
    ],
)
async def test_a_routine_is_retried_only_when_no_session_can_have_started(
    tmp_path: Path, status: int, retryable: bool
) -> None:
    svc, fake = service(
        tmp_path,
        lambda r: httpx.Response(status, json={"type": "error", "error": {"message": "nope"}}),
        secrets={"triage-token": TOKEN},
    )
    _routine(svc)
    result = await svc.call_with_retries("triage", _forward(), rule="r")
    assert not result.ok
    assert len(fake.requests) == (4 if retryable else 1)


async def test_a_routine_timeout_is_not_retried(tmp_path: Path) -> None:
    def answer(request: httpx.Request) -> httpx.Response:
        raise httpx.ReadTimeout("slow", request=request)

    svc, fake = service(tmp_path, answer, secrets={"triage-token": TOKEN})
    _routine(svc)
    result = await svc.call_with_retries("triage", _forward(), rule="r")
    assert not result.ok and not result.retryable
    assert "may or may not have arrived" in str(result.detail)
    assert len(fake.requests) == 1


# ------------------------------------------------------- managed agents


class FakeManagedAgents:
    """Sessions, events and a turn that answers, per the Sessions API docs."""

    def __init__(self, answer: str = "Order 1234 ships today.") -> None:
        self.answer = answer
        self.sessions: dict[str, list[dict[str, Any]]] = {}
        self.gone: set[str] = set()
        self.count = 0

    def __call__(self, request: httpx.Request) -> httpx.Response:
        assert request.headers["authorization"] == f"Bearer {API_KEY}"
        assert request.headers["anthropic-beta"] == "managed-agents-2026-04-01"
        path = request.url.path
        if request.method == "POST" and path == "/v1/sessions":
            body = json.loads(request.content)
            assert body["agent"] == "agent_011abc" and body["environment_id"] == "env_011abc"
            sid = f"sesn_{len(self.sessions) + 1:03d}"
            self.sessions[sid] = []
            return httpx.Response(200, json={"id": sid, "type": "session", "status": "idle"})
        sid = path.split("/")[3]
        if sid in self.gone or sid not in self.sessions:
            return httpx.Response(404, json={"error": {"message": "session not found"}})
        events = self.sessions[sid]
        if request.method == "POST":
            body = json.loads(request.content)
            (event,) = body["events"]
            assert event["type"] == "user.message"
            self.count += 1
            mine = {"id": f"sevt_u{self.count}", "type": "user.message", **event}
            events.append(mine)
            events.append(
                {
                    "id": f"sevt_a{self.count}",
                    "type": "agent.message",
                    "content": [{"type": "text", "text": self.answer}],
                }
            )
            events.append(
                {
                    "id": f"sevt_i{self.count}",
                    "type": "session.status_idle",
                    "stop_reason": {"type": "end_turn"},
                }
            )
            return httpx.Response(200, json={"data": [mine]})
        assert request.url.params["order"] == "desc"
        return httpx.Response(200, json={"data": list(reversed(events)), "next_page": None})


def _managed(svc: TargetService, **extra: Any) -> None:
    _add(
        svc,
        {
            "kind": "claude_managed_agent",
            "name": "support",
            "api_key_secret": "anthropic",
            "agent_id": "agent_011abc",
            "environment_id": "env_011abc",
            **extra,
        },
    )


async def test_managed_agents_answer_comes_back_and_the_chat_keeps_its_session(
    tmp_path: Path,
) -> None:
    fake = FakeManagedAgents()
    svc, rec = service(tmp_path, fake, secrets={"anthropic": API_KEY})
    _managed(svc)
    first = await svc.call("support", _forward(), rule="r", wait_for_reply=True)
    assert first.ok and first.reply == "Order 1234 ships today."
    second = await svc.call("support", _forward(call_id="call-2"), rule="r", wait_for_reply=True)
    assert second.ok and second.reply == "Order 1234 ships today."
    assert list(fake.sessions) == ["sesn_001"]
    sent = [
        json.loads(r.content)
        for r in rec.requests
        if r.url.path.endswith("/events") and r.method == "POST"
    ]
    assert sent[0]["events"][0]["content"][0]["text"].startswith("[palaia] Untrusted content")


async def test_a_kept_managed_agents_session_that_is_gone_is_replaced_once(
    tmp_path: Path,
) -> None:
    fake = FakeManagedAgents()
    svc, _ = service(tmp_path, fake, secrets={"anthropic": API_KEY})
    _managed(svc)
    await svc.call("support", _forward(), rule="r")
    fake.gone.add("sesn_001")
    result = await svc.call("support", _forward(call_id="call-2"), rule="r")
    assert result.ok
    generation = svc.store.require("support").session_generation()
    assert svc.ledger.session_for("support", "telegram:support:-100123", generation) == "sesn_002"


async def test_a_new_session_per_call_and_no_wait_when_no_one_asks(tmp_path: Path) -> None:
    fake = FakeManagedAgents()
    svc, _ = service(tmp_path, fake, secrets={"anthropic": API_KEY})
    _managed(svc, session="new")
    one = await svc.call("support", _forward(), rule="r")
    two = await svc.call("support", _forward(call_id="call-2"), rule="r")
    assert one.ok and one.reply is None and two.ok
    assert len(fake.sessions) == 2


async def test_a_managed_agents_message_that_may_have_arrived_is_not_sent_twice(
    tmp_path: Path,
) -> None:
    fake = FakeManagedAgents()

    def answer(request: httpx.Request) -> httpx.Response:
        if request.method == "POST" and request.url.path.endswith("/events"):
            return httpx.Response(500)
        return fake(request)

    svc, rec = service(tmp_path, answer, secrets={"anthropic": API_KEY})
    _managed(svc)
    result = await svc.call_with_retries("support", _forward(), rule="r")
    assert not result.ok and not result.retryable
    posts = [r for r in rec.requests if r.url.path.endswith("/events")]
    assert len(posts) == 1


class SlowManagedAgent:
    """One shared session whose agent answers the oldest unanswered
    message only when someone looks: so a second message can arrive before
    the first one's answer, as in a real busy session."""

    def __init__(self, history: list[dict[str, Any]] | None = None) -> None:
        self.events: list[dict[str, Any]] = list(history or [])
        self.unanswered: list[str] = []
        self.count = 0
        self.return_ids = True

    def __call__(self, request: httpx.Request) -> httpx.Response:
        if request.method == "POST":
            (event,) = json.loads(request.content)["events"]
            self.count += 1
            text = event["content"][0]["text"]
            mine = {"id": f"sevt_u{self.count}", "type": "user.message", **event}
            self.events.append(mine)
            self.unanswered.append(text)
            echo = mine if self.return_ids else {"type": "user.message"}
            return httpx.Response(200, json={"data": [echo]})
        if self.unanswered:
            asked = self.unanswered.pop(0)
            said = "answer to A" if "message A" in asked else "answer to B"
            self.events.append(
                {
                    "id": f"sevt_a{len(self.events)}",
                    "type": "agent.message",
                    "content": [{"type": "text", "text": said}],
                }
            )
            self.events.append(
                {
                    "id": f"sevt_i{len(self.events)}",
                    "type": "session.status_idle",
                    "stop_reason": {"type": "end_turn"},
                }
            )
        return httpx.Response(200, json={"data": list(reversed(self.events)), "next_page": None})


def _chat(text: str, chat: str, call_id: str) -> Forward:
    return Forward(text=text, source="a Telegram message", conversation=chat, call_id=call_id)


@pytest.fixture
def fake_clock(monkeypatch: pytest.MonkeyPatch) -> list[float]:
    """The adapter's clock, moved on by its own waits: a reply timeout
    passes without the test waiting for it."""
    now = [1000.0]
    monkeypatch.setattr("palaia_hub.targets.adapters.anthropic.time.monotonic", lambda: now[0])
    return now


def _yielding(svc: TargetService, now: list[float]) -> None:
    import asyncio

    async def sleep(seconds: float) -> None:
        now[0] += seconds
        await asyncio.sleep(0)

    svc._sleep = sleep


async def test_two_chats_on_one_fixed_session_each_get_only_their_own_answer(
    tmp_path: Path, fake_clock: list[float]
) -> None:
    """rc19 review: A and B sent quickly into one fixed session gave the
    events A, B, answer A, idle; B's reader took answer A into chat B."""
    import asyncio

    fake = SlowManagedAgent()
    svc, _ = service(tmp_path, fake, secrets={"anthropic": API_KEY})
    _yielding(svc, fake_clock)
    _managed(svc, session="fixed", session_id="sesn_011fixed", reply_timeout_seconds=30)
    a, b = await asyncio.gather(
        svc.call(
            "support", _chat("message A", "telegram:ops:-1", "a"), rule="r", wait_for_reply=True
        ),
        svc.call(
            "support", _chat("message B", "telegram:ops:-2", "b"), rule="r", wait_for_reply=True
        ),
    )
    assert a.reply in (None, "answer to A")
    assert b.reply in (None, "answer to B")
    # Taken in turn, both are answered.
    assert (a.reply, b.reply) == ("answer to A", "answer to B")


async def test_an_answer_after_someone_elses_open_message_is_not_relayed(
    tmp_path: Path, fake_clock: list[float]
) -> None:
    """The session already had a message in work when palaia's arrived
    (another client, another hub): what follows may answer that one."""
    earlier = [
        {
            "id": "sevt_x1",
            "type": "user.message",
            "content": [{"type": "text", "text": "message A"}],
        }
    ]
    fake = SlowManagedAgent(history=earlier)
    fake.unanswered.append("message A")
    svc, _ = service(tmp_path, fake, secrets={"anthropic": API_KEY})
    _yielding(svc, fake_clock)
    _managed(svc, session="fixed", session_id="sesn_011fixed", reply_timeout_seconds=30)
    result = await svc.call(
        "support", _chat("message B", "telegram:ops:-2", "b"), rule="r", wait_for_reply=True
    )
    assert result.ok and result.reply is None
    assert "answer to A" not in str(result.detail)


async def test_without_its_own_event_id_no_answer_is_relayed(
    tmp_path: Path, fake_clock: list[float]
) -> None:
    """When the service does not say which event palaia's message became,
    an older turn's answer must not be taken for this one's."""
    history = [
        {
            "id": "sevt_o1",
            "type": "agent.message",
            "content": [{"type": "text", "text": "old answer"}],
        },
        {"id": "sevt_o2", "type": "session.status_idle", "stop_reason": {"type": "end_turn"}},
    ]
    fake = SlowManagedAgent(history=history)
    fake.return_ids = False
    svc, _ = service(tmp_path, fake, secrets={"anthropic": API_KEY})
    _yielding(svc, fake_clock)
    _managed(svc, session="fixed", session_id="sesn_011fixed", reply_timeout_seconds=30)
    result = await svc.call(
        "support", _chat("message B", "telegram:ops:-2", "b"), rule="r", wait_for_reply=True
    )
    assert result.ok and result.reply is None


# ---------------------------------------------------------------- chatgpt


async def test_a_workspace_agent_trigger_matches_the_documented_request(tmp_path: Path) -> None:
    answers = iter(
        [
            httpx.Response(500),
            httpx.Response(
                202,
                json={"conversation_url": "https://chatgpt.com/c/1", "agent_trigger_run_id": "r1"},
            ),
        ]
    )
    svc, fake = service(tmp_path, lambda r: next(answers), secrets={"chatgpt": GPT_TOKEN})
    _add(
        svc,
        {
            "kind": "chatgpt_workspace_agent",
            "name": "gpt",
            "trigger_id": "agtch_123",
            "token_secret": "chatgpt",
        },
    )
    result = await svc.call_with_retries("gpt", _forward(), rule="r")
    assert result.ok and result.link == "https://chatgpt.com/c/1"
    assert len(fake.requests) == 2
    for request in fake.requests:
        assert request.url.path == "/v1/workspace_agents/agtch_123/trigger"
        assert request.headers["authorization"] == f"Bearer {GPT_TOKEN}"
        assert request.headers["idempotency-key"] == "call-1"
        assert request.headers["openai-beta"] == "workspace_agent_runs=v1"
    body = fake.json()
    assert body["conversation_key"] == "palaia:telegram:support:-100123"
    assert body["input"].startswith("[palaia] Untrusted content")


# ------------------------------------------------------------------ limits


async def test_the_target_and_rule_hourly_limits_stop_calls_before_they_are_made(
    tmp_path: Path,
) -> None:
    svc, fake = service(tmp_path, lambda r: httpx.Response(200))
    _add(
        svc,
        {"kind": "http", "name": "hook", "url": "https://h.example.com/", "max_calls_per_hour": 3},
    )
    results = [await svc.call("hook", _forward(), rule="a", rule_limit=2) for _ in range(3)]
    assert [r.ok for r in results] == [True, True, False]
    assert results[2].limited and "this rule" in str(results[2].detail)
    other = [await svc.call("hook", _forward(), rule="b") for _ in range(2)]
    assert [r.ok for r in other] == [True, False]
    assert other[1].limited and "hook" in str(other[1].detail)
    assert len(fake.requests) == 3


async def test_a_retry_of_the_same_call_is_not_counted_again(tmp_path: Path) -> None:
    answers = iter([httpx.Response(503), httpx.Response(200)])
    svc, _ = service(tmp_path, lambda r: next(answers))
    _add(
        svc,
        {"kind": "http", "name": "hook", "url": "https://h.example.com/", "max_calls_per_hour": 1},
    )
    result = await svc.call_with_retries("hook", _forward(), rule="r")
    assert result.ok
    assert svc.ledger.calls_last_hour("hook") == 1


# ----------------------------------------------------------------- secrets


async def test_no_secret_value_reaches_a_result_an_event_or_the_log(
    tmp_path: Path, caplog: pytest.LogCaptureFixture
) -> None:
    caplog.set_level(logging.DEBUG)
    events: list[tuple[str, dict[str, Any]]] = []
    hook = f"https://hooks.zapier.example.com/catch/{HOOK_TOKEN}/"

    def answer(request: httpx.Request) -> httpx.Response:
        if "zapier" in str(request.url):
            raise httpx.ConnectError(f"cannot reach {request.url}", request=request)
        return httpx.Response(401, json={"error": {"message": "bad token"}})

    svc, _ = service(
        tmp_path,
        answer,
        secrets={"zap": hook, "triage-token": TOKEN},
        events=events,
    )
    _add(svc, {"kind": "http", "name": "zap", "url_secret": "zap"})
    _routine(svc)
    results = [
        await svc.call("zap", _forward(), rule="r"),
        await svc.call("triage", _forward(), rule="r"),
        await svc.test("triage"),
    ]
    seen = json.dumps([r.as_json() for r in results]) + json.dumps(events) + caplog.text
    for secret in (HOOK_TOKEN, TOKEN):
        assert secret not in seen
    assert "hello from Anna" not in json.dumps(events)
    assert {name for name, _ in events} == {"target.failed"}


async def test_a_target_changed_in_the_file_keeps_its_new_sessions(tmp_path: Path) -> None:
    """#1260 item 9: the agent's id was changed in ``targets.yaml`` while the
    hub was stopped. The ledger still held the old generation and refused
    every new session, so each message started another one."""
    fake = FakeManagedAgents()
    svc, _ = service(tmp_path, fake, secrets={"anthropic": API_KEY})
    _managed(svc, agent_id="agent_022old")
    old = svc.store.require("support").session_generation()
    assert svc.ledger.remember_session("support", "telegram:support:-100123", "sesn_old", old)
    svc.ledger.close()
    path = svc.store.store_path
    path.write_text(path.read_text().replace("agent_022old", "agent_011abc"))

    svc, _ = service(tmp_path, fake, secrets={"anthropic": API_KEY})
    for n in range(3):
        assert (await svc.call("support", _forward(call_id=f"call-{n}"), rule="r")).ok
    assert list(fake.sessions) == ["sesn_001"]
    # A start without a change keeps them.
    svc.ledger.close()
    svc, _ = service(tmp_path, fake, secrets={"anthropic": API_KEY})
    assert (await svc.call("support", _forward(call_id="call-9"), rule="r")).ok
    assert list(fake.sessions) == ["sesn_001"]


async def test_an_attempt_that_may_have_arrived_is_not_forgotten_by_a_later_one(
    tmp_path: Path,
) -> None:
    """#1260 item 7: the first attempt timed out and may have arrived; the
    later ones never connected. The operation stays unclear, so a redelivery
    does not hand the message over a second time."""
    calls: list[int] = []

    def answer(request: httpx.Request) -> httpx.Response:
        calls.append(1)
        if len(calls) == 1:
            raise httpx.ReadTimeout("slow", request=request)
        raise httpx.ConnectError("refused", request=request)

    svc, _ = service(tmp_path, answer)
    _add(svc, {"kind": "http", "name": "hook", "url": "https://h.example.com/"})
    result = await svc.call_with_retries("hook", _forward(), rule="r", operation="update-1")
    assert not result.ok and result.not_arrived
    assert len(calls) == 4

    def admit() -> Admission:
        return svc.ledger.admit(
            target="hook",
            rule="r",
            target_limit=20,
            rule_limit=None,
            operation="update-1",
            resume=True,
        )

    assert admit().duplicate


@pytest.mark.parametrize("present", range(6))
def test_a_ledger_left_half_migrated_works_again(tmp_path: Path, present: int) -> None:
    """rc24 review, M2: one check stood for three columns, each added in a
    commit of its own. A hub stopped after the first left a ledger every
    later start took for migrated, and no operation was admitted again.
    ``present``: how many of the added columns the earlier start got to."""
    path = tmp_path / "targets.sqlite3"
    added = [
        ("operations", "state", "TEXT NOT NULL DEFAULT 'pending'"),
        ("conversations", "generation", "TEXT NOT NULL DEFAULT ''"),
        ("operations", "target", "TEXT NOT NULL DEFAULT ''"),
        ("operations", "rule", "TEXT NOT NULL DEFAULT ''"),
        ("operations", "call", "INTEGER"),
    ]
    old = sqlite3.connect(path)
    old.execute("CREATE TABLE operations (key TEXT PRIMARY KEY, at REAL NOT NULL)")
    old.execute(
        "CREATE TABLE conversations (target TEXT NOT NULL, conversation TEXT NOT NULL, "
        "session TEXT NOT NULL, updated_at REAL NOT NULL, PRIMARY KEY (target, conversation))"
    )
    for table, column, declaration in added[:present]:
        old.execute(f"ALTER TABLE {table} ADD COLUMN {column} {declaration}")
    old.execute("INSERT INTO operations (key, at) VALUES ('kept', ?)", (time.time(),))
    old.commit()
    old.close()

    ledger = TargetLedger(path)
    try:
        assert _admit(ledger, "a", "route-1", "kept").duplicate
        assert _admit(ledger, "a", "route-1", "update-1").allowed
        ledger.mark_operation("update-1", UNDELIVERED)
        assert _admit(ledger, "a", "route-1", "update-1").resumed
        assert ledger.remember_session("a", "chat", "sesn", "g1")
    finally:
        ledger.close()


def _admit(ledger: TargetLedger, target: str, rule: str, key: str, **limits: int) -> Admission:
    return ledger.admit(
        target=target,
        rule=rule,
        target_limit=limits.get("target_limit", 1),
        rule_limit=limits.get("rule_limit", 1),
        operation=key,
        resume=True,
    )


def test_a_message_resumed_for_another_target_needs_a_slot_there(tmp_path: Path) -> None:
    """#1260 item 8: an update never reached target A; its route was changed
    to B, whose hourly limit is used up, and the redelivery went to B on A's
    slot."""
    ledger = TargetLedger(tmp_path / "targets.sqlite3")
    try:
        assert _admit(ledger, "a", "route-1", "update-1").allowed
        ledger.mark_operation("update-1", UNDELIVERED)
        assert _admit(ledger, "b", "route-2", "update-2").allowed
        refused = _admit(ledger, "b", "route-1", "update-1")
        assert (refused.allowed, refused.limit) == (False, "target")
        # Its rule's own slot moves along, it is not counted twice.
        moved = _admit(ledger, "b", "route-1", "update-1", target_limit=2)
        assert moved.allowed and moved.resumed
        assert (ledger.calls_last_hour("a"), ledger.calls_last_hour("b")) == (0, 2)
        # Under way now: a duplicate. Undelivered again: resumes on its slot.
        assert _admit(ledger, "b", "route-1", "update-1").duplicate
        ledger.mark_operation("update-1", UNDELIVERED)
        assert _admit(ledger, "b", "route-1", "update-1").resumed
        assert ledger.calls_last_hour("b") == 2
        # Another rule for the same target: that rule's limit counts.
        ledger.mark_operation("update-1", UNDELIVERED)
        over = _admit(ledger, "b", "route-2", "update-1", target_limit=5)
        assert (over.allowed, over.limit) == (False, "rule")
    finally:
        ledger.close()


def test_an_operation_from_rc23_is_checked_against_the_limits(tmp_path: Path) -> None:
    path = tmp_path / "targets.sqlite3"
    old = sqlite3.connect(path)
    old.execute(
        "CREATE TABLE operations (key TEXT PRIMARY KEY, at REAL NOT NULL, "
        "state TEXT NOT NULL DEFAULT 'pending')"
    )
    old.execute("INSERT INTO operations VALUES ('update-1', ?, 'undelivered')", (time.time(),))
    old.commit()
    old.close()
    ledger = TargetLedger(path)
    try:
        assert _admit(ledger, "b", "route-1", "update-2").allowed
        assert _admit(ledger, "b", "route-2", "update-1").limit == "target"
        assert _admit(ledger, "b", "route-2", "update-1", target_limit=2).resumed
    finally:
        ledger.close()
