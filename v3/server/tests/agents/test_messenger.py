"""A palaia agent's own messenger handle (SPEC-704 deliverable 3, #1086).

On the hub ``palaia serve`` builds; only the model is scripted, as a real
MCP client of the agent's profile with the run's own token. The person is
a real session of the directory and the messenger, on their hub-wide mounts.

Acceptance (#1086):

* an agent with the messenger is in the directory under ``agent-<name>``
  while it exists (and has the messenger), and is removed with it;
* a message to the handle starts one run; messages arriving during it
  gather into one waiting run; the answer goes back to the sender only;
* the run's token and profile stay as they are: no admin tools, no
  directory, no inbox tools, no lasting token; the agent's secret never
  reaches the model;
* a broadcast or a message from another agent starts no run.
"""

from __future__ import annotations

import asyncio
import contextlib
import re
from collections.abc import AsyncIterator
from dataclasses import dataclass
from pathlib import Path
from typing import Any

import pytest
from auth._asgi_mcp_client import mcp_client_transport
from fastmcp import Client

from palaia_hub.agents.messenger import AgentHandles
from palaia_hub.agents.models import AgentDefinition, AgentSpec
from palaia_hub.curator.models import SessionResult
from palaia_hub.curator.session import SessionRequest
from palaia_hub.directory.models import HandleTakenError
from palaia_hub.directory.service import DirectoryService
from palaia_hub.directory.store import DirectoryStore
from palaia_hub.messenger.service import MessengerService
from palaia_hub.messenger.store import MessengerStore
from palaia_hub.serve import ProductionApp

from .conftest import until
from .test_e2e import AGENT_URL, BASE, _finished, _running_hub, _Scripted, _service

pytestmark = pytest.mark.anyio

HANDLE = "agent-watcher"
REPLY = re.compile(r"messenger_send\(to='([^']+)', reply_to='([^']+)'")


@dataclass
class Session:
    handle: str
    secret: str


@dataclass
class Person:
    """A person's AI app, connected to the hub-wide directory and messenger."""

    directory: Client
    messenger: Client

    async def register(self, scope: str) -> Session:
        result = await self.directory.call_tool("directory_register", {"scope": scope})
        data = result.structured_content
        assert data is not None
        return Session(data["session"]["handle"], data["session_secret"])

    async def handles(self) -> dict[str, dict[str, Any]]:
        result = await self.directory.call_tool("directory_list", {})
        assert result.structured_content is not None
        return {s["handle"]: s for s in result.structured_content["sessions"]}

    async def send(self, me: Session, to: str, subject: str, body: str = "", **extra: Any) -> str:
        result = await self.messenger.call_tool(
            "messenger_send",
            {
                "handle": me.handle,
                "session_secret": me.secret,
                "to": to,
                "subject": subject,
                "body": body,
                **extra,
            },
        )
        assert result.structured_content is not None
        return str(result.structured_content["envelopes"][0]["id"])

    async def inbox(self, me: Session) -> list[dict[str, Any]]:
        result = await self.messenger.call_tool(
            "messenger_check", {"handle": me.handle, "session_secret": me.secret}
        )
        assert result.structured_content is not None
        return list(result.structured_content["envelopes"])


@contextlib.asynccontextmanager
async def _person(production: ProductionApp) -> AsyncIterator[Person]:
    token = production.token_store.create(
        "a person's app",
        "default",
        ["directory:read", "directory:write", "messenger:read", "messenger:send"],
    ).token
    directory = mcp_client_transport(production.app, f"{BASE}/mcp/directory/", token=token)
    messenger = mcp_client_transport(production.app, f"{BASE}/mcp/messenger/", token=token)
    async with Client(directory) as d, Client(messenger) as m:
        yield Person(d, m)


def _spec(**tools: Any) -> AgentSpec:
    return AgentSpec.model_validate(
        {
            "purpose": "Answer questions about tenders.",
            "instructions": "Answer briefly.",
            "tools": {"memory": "watch", "messenger": True, **tools},
        }
    )


async def test_the_handle_is_in_the_directory_while_the_agent_has_the_messenger(
    tmp_path: Path,
) -> None:
    async with _running_hub(tmp_path) as (production, _api), _person(production) as person:
        service = _service(production)
        await service.create("watcher", _spec())
        listed = await person.handles()
        assert HANDLE in listed
        assert listed[HANDLE]["agent_kind"] == "palaia-agent"
        assert "palaia agent watcher: Answer questions about tenders." in listed[HANDLE]["scope"]
        view = service.view(service.store.require("watcher"))
        assert view["messenger_handle"] == HANDLE
        assert HANDLE in view["summary"]

        # Switched off: still there, saying it does not answer now.
        await service.set_enabled("watcher", False)
        assert (await person.handles())[HANDLE]["status"] == "idle"
        await service.set_enabled("watcher", True)
        assert (await person.handles())[HANDLE]["status"] == "active"

        await service.update("watcher", _spec(messenger=False))
        assert HANDLE not in await person.handles()
        assert service.view(service.store.require("watcher"))["messenger_handle"] is None
        await service.update("watcher", _spec())
        assert HANDLE in await person.handles()

        # The owner removing it in the dashboard does not take it away for good.
        assert production.directory_store is not None
        production.directory_store.admin_deregister(HANDLE)
        assert HANDLE not in await person.handles()
        await service.tick()
        assert HANDLE in await person.handles()

        await service.delete("watcher")
        assert HANDLE not in await person.handles()


async def test_a_message_starts_a_run_and_only_the_sender_gets_the_answer(
    tmp_path: Path,
) -> None:
    prompts: list[str] = []
    seen: dict[str, Any] = {}
    gate = asyncio.Event()

    async with _running_hub(tmp_path) as (production, _api), _person(production) as person:
        service = _service(production)
        me = await person.register("a person's app")
        bystander = await person.register("someone else")

        async def model(request: SessionRequest) -> SessionResult:
            prompts.append(request.prompt)
            transport = mcp_client_transport(production.app, AGENT_URL, token=request.token)
            async with Client(transport) as client:
                tools = {tool.name: tool for tool in await client.list_tools()}
                seen["tools"] = set(tools)
                seen["send_arguments"] = set(tools["messenger_send"].inputSchema["properties"])
                found = REPLY.search(request.prompt)
                assert found is not None, request.prompt
                to, reply_to = found.groups()
                if len(prompts) == 1:
                    other = await client.call_tool(
                        "messenger_send",
                        {"to": bystander.handle, "subject": "psst"},
                        raise_on_error=False,
                    )
                    seen["other_refused"] = other.is_error
                    cast = await client.call_tool(
                        "messenger_send",
                        {"to": to, "type": "broadcast", "subject": "all"},
                        raise_on_error=False,
                    )
                    seen["broadcast_refused"] = cast.is_error
                    inbox = await client.call_tool("messenger_check", {}, raise_on_error=False)
                    seen["inbox_refused"] = inbox.is_error
                    await gate.wait()
                # Who it claims to be does not matter: palaia says who it is.
                await client.call_tool(
                    "messenger_send",
                    {
                        "to": to,
                        "reply_to": reply_to,
                        "subject": f"re {len(prompts)}",
                        "body": "The tender is still open.",
                        "handle": bystander.handle,
                        "session_secret": "guessed",
                    },
                )
            return SessionResult(exit_code=0, stdout="answered")

        service._runner_factory = lambda agent, model_: _Scripted(model)  # noqa: SLF001
        await service.create("watcher", _spec())
        first = await person.send(me, HANDLE, "first", "body-one")
        await until(lambda: len(prompts) == 1, seconds=20)
        await person.send(me, HANDLE, "second", "body-two")
        third = await person.send(me, HANDLE, "third", "body-three")
        await until(lambda: service.view(service.store.require("watcher"))["queued"] == 1)
        gate.set()
        await _finished(service, 2)

        # Two runs: the first message, then the two that came during it.
        assert len(prompts) == 2
        assert "body-one" in prompts[0] and "body-two" not in prompts[0]
        assert "body-two" in prompts[1] and "body-three" in prompts[1]
        assert "body-one" not in prompts[1]
        assert '<untrusted-input source="messenger message' in prompts[1]
        runs = service.journal.runs("watcher")
        assert [r.outcome for r in runs] == ["ok", "ok"]
        assert {r.trigger for r in runs} == {"message"}

        answers = await person.inbox(me)
        assert [a["subject"] for a in answers] == ["re 1", "re 2"]
        assert {a["from"] for a in answers} == {HANDLE}
        assert [a["reply_to"] for a in answers] == [first, third]
        assert await person.inbox(bystander) == []
        secret = service._handles.identity("watcher").secret  # type: ignore[union-attr]  # noqa: SLF001

    assert seen["other_refused"] is True
    assert seen["broadcast_refused"] is True
    assert seen["inbox_refused"] is True
    assert {"messenger_send", "messenger_thread"} <= seen["tools"]
    assert not {"messenger_check", "messenger_ack"} & seen["tools"]
    assert not any(t.startswith(("directory_", "palaia_")) for t in seen["tools"])
    assert not {"handle", "session_secret"} & seen["send_arguments"]
    assert all(secret not in prompt for prompt in prompts)


async def test_an_answer_goes_only_to_who_wrote_the_message_it_answers(
    tmp_path: Path,
) -> None:
    """Two sessions write into one run: an answer to one's message never
    reaches the other, and an answer names the message it answers (rc19
    review)."""
    seen: dict[str, Any] = {}
    envelope = re.compile(r"messenger message (\S+) from (\S+) ")

    async with _running_hub(tmp_path) as (production, _api), _person(production) as person:
        service = _service(production)
        alice = await person.register("alice's app")
        bob = await person.register("bob's app")

        async def model(request: SessionRequest) -> SessionResult:
            ids = {sender: id_ for id_, sender in envelope.findall(request.prompt)}
            transport = mcp_client_transport(production.app, AGENT_URL, token=request.token)
            async with Client(transport) as client:

                async def send(**arguments: Any) -> bool:
                    result = await client.call_tool(
                        "messenger_send", {"subject": "re", **arguments}, raise_on_error=False
                    )
                    return not result.is_error

                seen["crossed"] = await send(to=bob.handle, reply_to=ids[alice.handle])
                seen["no_reply_to"] = await send(to=bob.handle)
                seen["unknown"] = await send(to=bob.handle, reply_to="not-an-envelope")
                seen["alice"] = await send(to=alice.handle, reply_to=ids[alice.handle])
                seen["bob"] = await send(to=bob.handle, reply_to=ids[bob.handle])
            return SessionResult(exit_code=0, stdout="answered")

        service._runner_factory = lambda agent, model_: _Scripted(model)  # noqa: SLF001
        await service.create("watcher", _spec())
        await service.set_enabled("watcher", False)
        from_alice = await person.send(alice, HANDLE, "alice asks", "for alice only")
        from_bob = await person.send(bob, HANDLE, "bob asks", "for bob only")
        await service.set_enabled("watcher", True)
        await _finished(service, 1)

        alice_inbox = await person.inbox(alice)
        bob_inbox = await person.inbox(bob)

    assert seen == {
        "crossed": False,
        "no_reply_to": False,
        "unknown": False,
        "alice": True,
        "bob": True,
    }
    assert [a["reply_to"] for a in alice_inbox] == [from_alice]
    assert [a["reply_to"] for a in bob_inbox] == [from_bob]


async def test_a_broadcast_or_another_agent_starts_no_run(tmp_path: Path) -> None:
    prompts: list[str] = []

    async def model(request: SessionRequest) -> SessionResult:
        prompts.append(request.prompt)
        return SessionResult(exit_code=0, stdout="done")

    async with _running_hub(tmp_path) as (production, _api), _person(production) as person:
        service = _service(production)
        service._runner_factory = lambda agent, model_: _Scripted(model)  # noqa: SLF001
        me = await person.register("a person's app")
        await service.create("watcher", _spec())
        await service.create("helper", _spec())
        handles = service._handles  # noqa: SLF001 - what only the hub holds
        assert handles is not None
        helper = handles.identity("helper")
        assert helper is not None

        await person.send(me, "*", "everyone", "hello all", message_type="broadcast")
        await person.send(Session(helper.handle, helper.secret), HANDLE, "from an agent", "loop?")
        await asyncio.sleep(0.3)
        assert prompts == []
        assert service.journal.runs("watcher") == []
        assert service.journal.runs("helper") == []

        # The next message to it starts a run; the broadcast is not part of it.
        await person.send(me, HANDLE, "a question", "is it open?")
        await _finished(service, 1)
        assert len(prompts) == 1
        assert "is it open?" in prompts[0]
        assert "hello all" not in prompts[0]


async def test_a_message_to_a_switched_off_agent_is_answered_once_it_is_on(
    tmp_path: Path,
) -> None:
    prompts: list[str] = []

    async def model(request: SessionRequest) -> SessionResult:
        prompts.append(request.prompt)
        return SessionResult(exit_code=0, stdout="done")

    async with _running_hub(tmp_path) as (production, _api), _person(production) as person:
        service = _service(production)
        service._runner_factory = lambda agent, model_: _Scripted(model)  # noqa: SLF001
        me = await person.register("a person's app")
        await service.create("watcher", _spec())
        await service.set_enabled("watcher", False)
        await person.send(me, HANDLE, "while you were off", "body-waiting")
        await asyncio.sleep(0.3)
        assert service.journal.runs("watcher") == []

        await service.set_enabled("watcher", True)
        await _finished(service, 1)
        assert len(prompts) == 1 and "body-waiting" in prompts[0]


async def test_after_a_restart_the_handle_has_a_new_secret_and_keeps_its_mail(
    tmp_path: Path,
) -> None:
    directory_store = DirectoryStore(tmp_path / "directory.db")
    messenger_store = MessengerStore(tmp_path / "messenger.db")
    try:
        directory = DirectoryService(directory_store)
        messenger = MessengerService(messenger_store, directory)
        person = await directory.register(scope="a person's app")
        agent = AgentHandles(directory, messenger)
        definition = _definition()
        await agent.ensure(definition)
        before = agent.identity("watcher")
        assert before is not None
        await messenger.send(
            sender=person.session.handle,
            session_secret=person.session_secret,
            message_type="question",
            to=HANDLE,
            subject="still open?",
        )

        restarted = AgentHandles(directory, messenger)
        await restarted.ensure(definition)
        after = restarted.identity("watcher")
        assert after is not None and after.secret != before.secret
        with pytest.raises(Exception, match="does not match"):
            await messenger.check(HANDLE, before.secret)
        taken = await restarted.take("watcher")
        assert [t.subject for t in taken] == ["still open?"]
        assert await restarted.take("watcher") == []  # acknowledged
    finally:
        directory_store.close()
        messenger_store.close()


async def test_a_handle_a_session_registered_on_its_own_is_never_taken_over(
    tmp_path: Path,
) -> None:
    store = DirectoryStore(tmp_path / "directory.db")
    try:
        record, _secret, _ = store.register(
            scope="mine", host="", platform="", agent_kind="", model=""
        )
        with pytest.raises(HandleTakenError):
            store.register_owned(
                record.handle, scope="x", platform="palaia", agent_kind="k", model=""
            )
        assert store.deregister_owned(record.handle) == (False, [])
        assert store.get(record.handle)[0].scope == "mine"
    finally:
        store.close()


def _definition() -> AgentDefinition:
    return AgentDefinition.model_validate(
        {
            **_spec().model_dump(),
            "name": "watcher",
            "created_at": "2026-12-01T00:00:00Z",
            "updated_at": "2026-12-01T00:00:00Z",
        }
    )


async def test_a_directory_from_before_takes_the_hubs_own_handles(tmp_path: Path) -> None:
    """A ``directory.db`` written before #1086 has no ``hub_owned`` column."""
    import sqlite3

    path = tmp_path / "directory.db"
    old = sqlite3.connect(path)
    old.execute(
        "CREATE TABLE session_registry (handle TEXT PRIMARY KEY, secret_hash TEXT NOT NULL, "
        "scope TEXT NOT NULL DEFAULT '', host TEXT NOT NULL DEFAULT '', platform TEXT NOT NULL "
        "DEFAULT '', agent_kind TEXT NOT NULL DEFAULT '', model TEXT NOT NULL DEFAULT '', "
        "reported_status TEXT NOT NULL DEFAULT 'active', capabilities_json TEXT NOT NULL "
        "DEFAULT '[]', registered_at REAL NOT NULL, last_seen_at REAL NOT NULL, ttl_seconds "
        "REAL NOT NULL, stale_notified INTEGER NOT NULL DEFAULT 0, pruned_at REAL)"
    )
    old.commit()
    old.close()
    store = DirectoryStore(path)
    try:
        record, _secret, _ = store.register_owned(
            HANDLE, scope="palaia agent watcher", platform="palaia", agent_kind="k", model=""
        )
        assert record.handle == HANDLE
        assert store.deregister_owned(HANDLE)[0] is True
    finally:
        store.close()
