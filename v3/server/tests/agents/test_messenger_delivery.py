"""How messages to an agent's messenger handle reach its runs (rc19 review).

The agent service runs against the real directory and messenger (their
SQLite stores in a temporary folder); only the model is scripted. Each test
names what it holds:

* a long subject without a body reaches the model whole (#1148);
* a message is acknowledged only for a journaled run, and one that cannot be
  acknowledged never takes the others with it (#1145);
* a message left waiting by the daily run limit is answered once the agent
  may run again, without a new message (#1147);
* a new agent with a deleted agent's name never reads its predecessor's
  inbox (#1146);
* a message that does not fit into a run stays in the inbox for the next
  run instead of being acknowledged and left out (pre-rc23 review).
"""

from __future__ import annotations

from collections.abc import AsyncIterator
from dataclasses import dataclass
from datetime import timedelta
from pathlib import Path
from typing import Any

import pytest

from palaia_hub.agents.messenger import AgentHandles, Taken
from palaia_hub.agents.models import AgentDefinition
from palaia_hub.agents.prompt import RunTrigger, build_prompt
from palaia_hub.agents.service import AgentService, _messenger_input, _Pending
from palaia_hub.agents.store import AgentJournal, AgentStore
from palaia_hub.aitools.model_settings import ModelSettings
from palaia_hub.auth.store import TokenStore
from palaia_hub.directory.service import DirectoryService
from palaia_hub.directory.store import DirectoryStore
from palaia_hub.messenger.service import MessengerService
from palaia_hub.messenger.store import MessengerStore

from .conftest import Clock, FakeJobs, FakeProfileHost, ScriptedRunner, spec, until

pytestmark = pytest.mark.anyio

HANDLE = "agent-watcher"


@dataclass
class Hub:
    service: AgentService
    runner: ScriptedRunner
    clock: Clock
    messenger: MessengerService
    directory: DirectoryService
    handles: AgentHandles
    #: A person's session: (handle, secret).
    person: tuple[str, str]

    async def send(self, subject: str, body: str = "") -> str:
        result = await self.messenger.send(
            sender=self.person[0],
            session_secret=self.person[1],
            message_type="question",
            to=HANDLE,
            subject=subject,
            body=body,
        )
        return str(result.envelopes[0].id)

    def runs(self) -> list[Any]:
        return [r for r in self.service.journal.runs("watcher") if r.outcome != "running"]


@pytest.fixture
async def hub(tmp_path: Path) -> AsyncIterator[Hub]:
    directory_store = DirectoryStore(tmp_path / "directory.db")
    messenger_store = MessengerStore(tmp_path / "messenger.db")
    directory = DirectoryService(directory_store)
    messenger = MessengerService(messenger_store, directory)
    handles = AgentHandles(directory, messenger)
    runner = ScriptedRunner()
    clock = Clock()
    journal = AgentJournal(tmp_path / "agents" / "journal.sqlite3")
    service = AgentService(
        AgentStore(tmp_path / "agents"),
        journal,
        profiles=FakeProfileHost(),
        runner_factory=runner.factory,
        tokens=TokenStore(home=tmp_path),
        local_base_url="http://127.0.0.1:8765",
        agents_home=tmp_path / "agents",
        jobs=FakeJobs(),
        hub_model=lambda: ModelSettings.model_validate({"choice": "tool", "tool": "claude"}),
        handles=handles,
        clock=clock,
    )
    person = await directory.register(scope="a person's app")
    try:
        yield Hub(
            service,
            runner,
            clock,
            messenger,
            directory,
            handles,
            (person.session.handle, person.session_secret),
        )
    finally:
        await service.aclose()
        journal.close()
        directory_store.close()
        messenger_store.close()


def _messenger_spec(**overrides: Any) -> Any:
    return spec(tools={"memory": "watch", "messenger": True}, **overrides)


def test_a_long_subject_without_a_body_reaches_the_model_whole() -> None:
    subject = ("Please look at the tender list for the north region and " * 4)[:180]
    subject += " Is it open?"
    assert len(subject) <= 200  # the messenger's own cap
    item = Taken(
        id="e" * 32, sender="brave-otter-1234", type="question", subject=subject, body="", refs=()
    )
    prompt = build_prompt(
        _definition(),
        RunTrigger(kind="message", detail="messenger", inputs=[_messenger_input(item)]),
    )
    assert subject in prompt
    assert "Is it open?" in prompt
    # The source still names the envelope and its writer, for the answer.
    assert f'source="messenger message {"e" * 32} from brave-otter-1234 _question_"' in prompt


#: 600 references: the message of the rc23 review that reached 21,514
#: characters (issue #1269 item 10).
MANY_REFS = tuple(f"memory://watch/notes/reference-{n:04d}" for n in range(600))


def test_an_acknowledged_message_reaches_the_model_whole() -> None:
    """Issue #1269 item 10: a run always takes the oldest waiting message
    and acknowledges it, but the prompt cut every input past 20,000
    characters, so a message with 600 references lost its last 1,514
    characters after it was acknowledged. A messenger message is never cut."""
    item = Taken(
        id="e" * 32,
        sender="brave-otter-1234",
        type="question",
        subject="the reference list",
        body="see refs",
        refs=MANY_REFS,
    )
    prompt = build_prompt(
        _definition(),
        RunTrigger(kind="message", detail="messenger", inputs=[_messenger_input(item)]),
    )
    assert "[cut:" not in prompt
    assert MANY_REFS[-1] in prompt


def test_the_largest_message_the_messenger_accepts_fits_one_run_whole() -> None:
    """The messenger's caps (subject, body, references) bound a message so
    that a run can always take it whole, alone or with the others."""
    from palaia_hub.agents.prompt import MAX_INPUT_CHARS
    from palaia_hub.agents.service import MAX_WAITING_CHARS
    from palaia_hub.messenger.models import (
        MAX_BODY_BYTES,
        MAX_REFS_CHARS,
        MAX_SUBJECT_CHARS,
        check_refs,
    )

    shortest = "memory://x"
    refs = [shortest] * (MAX_REFS_CHARS // len(shortest))
    assert check_refs(refs) == refs
    item = Taken(
        id="e" * 32,
        sender="brave-otter-1234",
        type="question",
        subject="s" * MAX_SUBJECT_CHARS,
        body="b" * MAX_BODY_BYTES,
        refs=tuple(refs),
    )
    size = len(_messenger_input(item).text)
    assert size <= MAX_WAITING_CHARS <= MAX_INPUT_CHARS


class _EveryRefResolves:
    def unresolvable(self, refs: list[str], *, readable_vaults: Any = None) -> list[str]:
        return []


async def test_a_message_too_long_for_a_run_is_refused_when_sent(hub: Hub) -> None:
    """Issue #1269 item 10: the subject and the body had caps, the
    references none, so a message of any length was accepted. A message
    whose references exceed the cap is refused with what to do instead."""
    from palaia_hub.messenger.models import MessengerError

    hub.messenger._ref_validator = _EveryRefResolves()  # noqa: SLF001
    await hub.service.create("watcher", _messenger_spec())
    with pytest.raises(MessengerError, match="references"):
        await hub.messenger.send(
            sender=hub.person[0],
            session_secret=hub.person[1],
            message_type="question",
            to=HANDLE,
            subject="the reference list",
            body="see refs",
            refs=list(MANY_REFS),
        )
    assert await hub.handles.peek("watcher") == []


def _definition() -> AgentDefinition:
    return AgentDefinition.model_validate(
        {
            **spec(tools={"memory": "watch", "messenger": True}).model_dump(),
            "name": "watcher",
            "created_at": "2026-12-01T00:00:00Z",
            "updated_at": "2026-12-01T00:00:00Z",
        }
    )


async def test_a_message_that_cannot_be_acknowledged_never_takes_the_others_with_it(
    hub: Hub, monkeypatch: pytest.MonkeyPatch
) -> None:
    await hub.service.create("watcher", _messenger_spec())
    first = await hub.send("first", "body-one")
    second = await hub.send("second", "body-two")
    real_ack = hub.messenger.ack

    async def ack(handle: str, session_secret: str, envelope_id: str) -> Any:
        if envelope_id == second:
            raise RuntimeError("database is locked")
        return await real_ack(handle, session_secret, envelope_id)

    monkeypatch.setattr(hub.messenger, "ack", ack)
    await hub.service._answer_waiting("watcher")  # noqa: SLF001
    await until(lambda: len(hub.runs()) == 1)
    [run] = hub.runs()
    assert run.outcome == "ok", run.detail
    [request] = hub.runner.requests
    # The acknowledged message is the run's; the other one waits.
    assert "body-one" in request.prompt and "body-two" not in request.prompt
    assert [t.id for t in await hub.handles.peek("watcher")] == [second]

    # The next run takes it; the first is not answered twice.
    monkeypatch.setattr(hub.messenger, "ack", real_ack)
    await hub.service._answer_waiting("watcher")  # noqa: SLF001
    await until(lambda: len(hub.runs()) == 2)
    assert "body-two" in hub.runner.requests[1].prompt
    assert first not in hub.runner.requests[1].prompt
    assert await hub.handles.peek("watcher") == []


async def test_messages_that_do_not_fit_one_run_wait_for_the_next(
    hub: Hub, monkeypatch: pytest.MonkeyPatch
) -> None:
    """Four 4,000-character messages reached rc22's run whole. Counting the
    subjects into a run's size made them too long for one run: all four were
    acknowledged and the oldest left out. A message is acknowledged only
    when the run takes it; what does not fit waits and is answered next."""
    await hub.service.create("watcher", _messenger_spec())
    bodies = [f"body-{n}-" + "x" * (4000 - len(f"body-{n}-")) for n in range(1, 5)]
    for body in bodies:
        await hub.send("test", body)
    acked: list[str] = []
    real_ack = hub.messenger.ack

    async def ack(handle: str, session_secret: str, envelope_id: str) -> Any:
        acked.append(envelope_id)
        return await real_ack(handle, session_secret, envelope_id)

    monkeypatch.setattr(hub.messenger, "ack", ack)
    await hub.service._answer_waiting("watcher")  # noqa: SLF001
    await until(lambda: len(hub.runs()) >= 1)
    await until(lambda: not hub.service._queues["watcher"].running)  # noqa: SLF001
    assert all(run.outcome == "ok" for run in hub.runs())
    prompts = [request.prompt for request in hub.runner.requests]
    # Every message reached a run, and no run was told one was left out.
    for body in bodies:
        assert sum(body in prompt for prompt in prompts) == 1
    assert not any("left out" in prompt for prompt in prompts)
    # Each acknowledged message is in the prompt of a run, once.
    assert len(acked) == len(set(acked)) == 4
    for envelope_id in acked:
        assert sum(envelope_id in prompt for prompt in prompts) == 1
    assert await hub.handles.peek("watcher") == []


async def test_a_message_is_acknowledged_only_once_its_run_is_journaled(
    hub: Hub, monkeypatch: pytest.MonkeyPatch
) -> None:
    """A stop between reading the inbox and journaling the run would leave
    the message in the inbox for the next run: nothing is acknowledged
    before the run is in the journal."""
    await hub.service.create("watcher", _messenger_spec())
    sent = await hub.send("a question", "body-one")
    acked: list[str] = []
    acked_when_journaled: list[list[str]] = []
    real_ack = hub.messenger.ack
    journal = hub.service.journal
    real_start = journal.start_run

    async def ack(handle: str, session_secret: str, envelope_id: str) -> Any:
        acked.append(envelope_id)
        return await real_ack(handle, session_secret, envelope_id)

    def start_run(*args: Any, **kwargs: Any) -> int:
        acked_when_journaled.append(list(acked))
        return real_start(*args, **kwargs)

    monkeypatch.setattr(hub.messenger, "ack", ack)
    monkeypatch.setattr(journal, "start_run", start_run)
    await hub.service._answer_waiting("watcher")  # noqa: SLF001
    await until(lambda: len(hub.runs()) == 1)
    assert acked_when_journaled == [[]]
    assert acked == [sent]
    assert await hub.handles.peek("watcher") == []


async def test_a_message_left_waiting_by_the_daily_limit_is_answered_the_next_day(
    hub: Hub,
) -> None:
    service = hub.service
    await service.create("watcher", _messenger_spec(limits={"max_runs_per_day": 1}))
    await hub.send("first", "body-one")
    await service._answer_waiting("watcher")  # noqa: SLF001
    await until(lambda: len(hub.runs()) == 1)

    # The day's one run is used: the next message is journaled as skipped
    # and waits in the inbox.
    await hub.send("second", "body-two")
    await service.trigger(
        "watcher", _Pending(kind="message", detail="messenger, from someone", messenger=True)
    )
    await until(lambda: len(hub.runs()) == 2)
    assert hub.runs()[0].outcome == "skipped"
    # The scheduler does not keep journaling skipped runs meanwhile.
    await service.tick()
    await service.tick()
    assert len(hub.runs()) == 2

    hub.clock.now += timedelta(days=1)
    await service.tick()
    await until(lambda: len(hub.runs()) == 3)
    assert hub.runs()[0].outcome == "ok"
    assert "body-two" in hub.runner.requests[-1].prompt
    assert await hub.handles.peek("watcher") == []
    await service.tick()
    assert len(hub.runs()) == 3


async def test_the_scheduler_starts_no_run_for_a_message_from_another_agent(hub: Hub) -> None:
    service = hub.service
    await service.create("watcher", _messenger_spec())
    await service.create("helper", _messenger_spec())
    helper = hub.handles.identity("helper")
    assert helper is not None
    await hub.messenger.send(
        sender=helper.handle,
        session_secret=helper.secret,
        message_type="question",
        to=HANDLE,
        subject="from an agent",
    )
    await service.tick()
    await service.tick()
    assert hub.runs() == []
    assert hub.runner.requests == []


async def test_a_new_agent_of_a_deleted_agents_name_does_not_read_its_mail(hub: Hub) -> None:
    service = hub.service
    await service.create("watcher", _messenger_spec())
    await service.set_enabled("watcher", False)
    await hub.send("for the old one", "body-old")
    await service.delete("watcher")

    await service.create("watcher", _messenger_spec())
    assert await hub.handles.peek("watcher") == []
    await hub.send("for the new one", "body-new")
    await service._answer_waiting("watcher")  # noqa: SLF001
    await until(lambda: len(hub.runs()) == 1)
    [request] = hub.runner.requests
    assert "body-new" in request.prompt and "body-old" not in request.prompt


async def test_a_new_agent_starts_with_an_empty_inbox_even_after_a_cut_delete(hub: Hub) -> None:
    """The hub stopped in the middle of a delete: the definition and the
    handle are gone, the mail is still there. A new agent of that name still
    starts with an empty inbox."""
    service = hub.service
    await service.create("watcher", _messenger_spec())
    await service.set_enabled("watcher", False)
    await hub.send("for the old one", "body-old")
    service.store.delete("watcher")
    await hub.handles.drop("watcher")

    await service.create("watcher", _messenger_spec())
    assert await hub.handles.peek("watcher") == []
