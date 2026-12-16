"""The agent service: definitions, triggers, the run queue and the run pipeline (SPEC-704).

**One run** (the spec's "One run"):

1. a trigger fires — a schedule, an event, a Telegram message routed to the
   agent, a click or an MCP call. Runs of one agent never overlap: a
   trigger during a run waits for it (one schedule/event/manual trigger is
   kept; later ones collapse into it; messages from one chat are gathered
   into one run);
2. its script steps run in the supervisor's sandbox (:mod:`.steps`);
3. its model step runs through SPEC-701 (:mod:`.model`) on the agent's own
   profile with a short-lived token for that profile, revoked when the run
   ends;
4. the run is journaled (:class:`~.store.AgentJournal`) and announced as
   ``agent.run.finished``/``agent.run.failed``; a failure becomes a
   notification, three failures in a row a ``doctor.finding``.

**Limits** stop a run: runs per day (a run past the cap is journaled as
skipped), the run time (the whole run, steps included), the model turns
(the runner's own cap) and, for API-key models, the monthly budget.
"""

from __future__ import annotations

import asyncio
import contextlib
import json
import logging
import re
import time
from collections.abc import Callable
from dataclasses import dataclass, field
from datetime import UTC, datetime
from pathlib import Path
from typing import Any, Literal, Protocol
from urllib.parse import urlsplit
from zoneinfo import ZoneInfo

from fastmcp.server.dependencies import get_access_token

from ..aitools.providers import provider_info, resolve_base_url
from ..auth.store import TokenStore
from ..automations.conditions import ConditionError, evaluate, validate_condition
from ..curator.session import SessionRequest
from ..events.schema import Envelope
from ..gateway.config import ProfileConfig
from ..telegram.models import InboundMessage
from .cron import CronSchedule, parse_timezone
from .model import (
    RunnerFactory,
    agent_ledger_usage,
    effective_model,
    endpoint_problem,
    turns_problem,
)
from .models import (
    DEFAULT_TURNS,
    LOOP_GUARD_PREFIX,
    NEVER_TRIGGERS,
    AgentDefinition,
    AgentSpec,
    RunOutcome,
    RunRecord,
    TriggerKind,
)
from .profile import agent_profile_config, agent_profile_path, agent_scopes
from .prompt import RunTrigger, UntrustedInput, build_prompt
from .runtime import ActiveRuns, AgentTelegramFence, AskingChat, RunContext, RunGuardMiddleware
from .steps import JobRuntime, StepError, job_key, pin_images, run_steps
from .store import AgentError, AgentJournal, AgentNotFound, AgentStore

logger = logging.getLogger("palaia_hub.agents")

#: Failures in a row that make a ``doctor.finding``.
FAILURES_FOR_FINDING = 3
#: Seconds a run may take beyond its own limit for the journal and the
#: token to be cleaned up.
GRACE_SECONDS = 15.0
#: The scheduler looks at least this often.
SCHEDULER_TICK_SECONDS = 30.0
#: Event data handed to a run, at most.
MAX_EVENT_CHARS = 4000
#: Telegram messages gathered for one waiting run, at most, and their total
#: size: a busy chat keeps only its newest (the oldest are left out, and the
#: run is told so).
MAX_WAITING_MESSAGES = 20
MAX_WAITING_CHARS = 16000
#: Runs waiting behind a running one, at most (one per chat that wrote, plus
#: one for every other trigger); a trigger beyond is refused, said plainly.
MAX_WAITING_RUNS = 10
#: A run's token is named this plus the agent's name; it is also the actor
#: of what the run writes (:func:`palaia_hub.auth.attribution.client_attribution`).
RUN_TOKEN_PREFIX = "agent "
#: Seconds to wait for the supervisor to confirm a stopped script step.
STEP_STOP_SECONDS = 30.0

Publish = Callable[[str, dict[str, Any]], None]
Notify = Callable[[str, str], object]


class ProfileHost(Protocol):
    """Where agent profiles are mounted: the hub's dynamic gateway."""

    def vault_keys(self) -> set[str]: ...

    def addon_keys(self) -> set[str]: ...

    def user_profile_exists(self, path: str) -> bool: ...

    async def upsert(self, profile: ProfileConfig, guard: RunGuardMiddleware) -> None: ...

    async def remove(self, path: str) -> None: ...


@dataclass
class _Pending:
    kind: TriggerKind
    detail: str
    inputs: list[UntrustedInput] = field(default_factory=list)
    asking: AskingChat | None = None
    reply_hint: str = ""
    test: bool = False
    done: asyncio.Future[TestOutcome] | None = None
    #: Messages from this chat left out because too many arrived meanwhile.
    dropped: int = 0


@dataclass
class TestOutcome:
    run: RunRecord
    messages: list[dict[str, Any]]


@dataclass
class _Queue:
    running: bool = False
    pending: list[_Pending] = field(default_factory=list)
    task: asyncio.Task[None] | None = None


TriggerState = Literal["started", "queued", "collapsed", "disabled", "full"]

_MENTION = re.compile(r"@([a-z0-9][a-z0-9-]{0,31})\b", re.IGNORECASE)


def _day(moment: datetime, tz: ZoneInfo | None) -> str:
    return moment.astimezone(tz).date().isoformat()


class AgentService:
    """Everything SPEC-704 runs in the hub (module docstring)."""

    def __init__(
        self,
        store: AgentStore,
        journal: AgentJournal,
        *,
        profiles: ProfileHost,
        runner_factory: RunnerFactory,
        tokens: TokenStore,
        local_base_url: str,
        agents_home: Path,
        jobs: JobRuntime | None = None,
        publish: Publish | None = None,
        notify: Notify | None = None,
        hub_model: Callable[[], Any] | None = None,
        telegram_routes: Callable[[], list[tuple[str, str, list[str]]]] | None = None,
        clock: Callable[[], datetime] | None = None,
    ) -> None:
        self.store = store
        self.journal = journal
        self.runs = ActiveRuns()
        #: The profiles this service mounted (and so owns).
        self._mounted: set[str] = set()
        self.fence = AgentTelegramFence(
            self.runs, journal, is_agent_profile=lambda p: p in self._mounted
        )
        self._profiles = profiles
        self._runner_factory = runner_factory
        self._tokens = tokens
        self._base = local_base_url.rstrip("/")
        self._agents_home = agents_home
        self._jobs = jobs
        self._publish = publish
        self._notify = notify
        self._hub_model = hub_model
        self._telegram_routes = telegram_routes
        self._clock = clock or (lambda: datetime.now(UTC))
        self._queues: dict[str, _Queue] = {}
        self._scheduler: asyncio.Task[None] | None = None
        self._lock = asyncio.Lock()
        self._started_at = self._clock()

    # ---------------------------------------------------------------- life

    async def start(self) -> None:
        """Mount every agent's profile and start the scheduler."""
        stopped = self.journal.fail_unfinished()
        if stopped:
            logger.info("agents: %d run(s) were cut short by the last stop", stopped)
        for agent in self.store.list():
            try:
                await self._mount(agent)
            except Exception:  # noqa: BLE001 - one broken agent must not stop the hub
                logger.exception("agents: could not mount the profile of %r", agent.name)
        self._scheduler = asyncio.create_task(self._schedule_loop(), name="palaia-agents")

    async def aclose(self) -> None:
        if self._scheduler is not None:
            self._scheduler.cancel()
            with contextlib.suppress(asyncio.CancelledError):
                await self._scheduler
        tasks = [q.task for q in self._queues.values() if q.task is not None]
        for task in tasks:
            task.cancel()
        for task in tasks:
            with contextlib.suppress(asyncio.CancelledError, Exception):
                await task

    async def _mount(self, agent: AgentDefinition) -> None:
        path = agent_profile_path(agent.name)
        await self._profiles.upsert(
            agent_profile_config(agent), RunGuardMiddleware(path, self.runs, self.fence)
        )
        self._mounted.add(path)

    # --------------------------------------------------------- definitions

    def _check_references(self, spec: AgentSpec) -> None:
        memory = spec.tools.memory
        if memory and memory not in self._profiles.vault_keys():
            raise AgentError(
                f"there is no memory {memory!r}. Fix: create it first (palaia_memory_create, "
                "or Memories in the dashboard) or name an existing one."
            )
        unknown = sorted(set(spec.tools.addons) - self._profiles.addon_keys())
        if unknown:
            raise AgentError(
                f"{', '.join(unknown)} is not an installed add-on or connected server. Fix: "
                "install it first (palaia_addon_install), or check palaia_tools_available."
            )
        for trigger in spec.triggers.events:
            try:
                validate_condition(trigger.condition)
            except ConditionError as exc:
                raise AgentError(str(exc)) from exc

    async def prepare(self, name: str, spec: AgentSpec, *, create: bool) -> AgentDefinition:
        """The definition a create or update would save, checked, images pinned."""
        existing = self.store.get(name)
        if create and existing is not None:
            raise AgentError(f"an agent named {name!r} already exists. Fix: update it instead.")
        if not create and existing is None:
            raise AgentNotFound(f"there is no agent {name!r}.")
        self._check_references(spec)
        path = agent_profile_path(name)
        if self._profiles.user_profile_exists(path):
            raise AgentError(
                f"a profile of your own is already called {path!r}, which is the profile an "
                f"agent named {name!r} would use. Fix: choose another name for the agent, or "
                "rename that profile."
            )
        hub = self._current_hub_model()
        problem = endpoint_problem(spec.model, hub) or turns_problem(
            spec, spec.model if spec.model is not None else hub
        )
        if problem:
            raise AgentError(problem)
        try:
            steps = await pin_images(spec.steps, self._jobs)
        except StepError as exc:
            raise AgentError(str(exc)) from exc
        try:
            return self.store.build(
                name, spec.model_copy(update={"steps": steps}), existing=existing, now=self._clock()
            )
        except ValueError as exc:
            raise AgentError(str(exc)) from exc

    async def save(self, agent: AgentDefinition) -> AgentDefinition:
        async with self._lock:
            previous = self.store.get(agent.name)
            self.store.put(agent)
            try:
                await self._mount(agent)
            except Exception as exc:
                if previous is None:
                    self.store.delete(agent.name)
                else:
                    self.store.put(previous)
                raise AgentError(f"could not set up the agent's tools: {exc}") from exc
        self._emit("agent.saved", {"agent": agent.name})
        return agent

    async def create(self, name: str, spec: AgentSpec) -> AgentDefinition:
        return await self.save(await self.prepare(name, spec, create=True))

    async def update(self, name: str, spec: AgentSpec) -> AgentDefinition:
        return await self.save(await self.prepare(name, spec, create=False))

    async def set_enabled(self, name: str, enabled: bool) -> AgentDefinition:
        agent = self.store.require(name)
        updated = agent.model_copy(update={"enabled": enabled})
        self.store.put(updated)
        return updated

    async def delete(self, name: str) -> None:
        async with self._lock:
            agent = self.store.require(name)
            queue = self._queues.get(name)
            if queue is not None and queue.task is not None:
                queue.task.cancel()
                with contextlib.suppress(asyncio.CancelledError, Exception):
                    await queue.task
            if agent.steps and self._jobs is not None:
                try:
                    await self._jobs.remove_job_data(job_key(name))
                except Exception as exc:  # noqa: BLE001 - said plainly, nothing removed
                    raise AgentError(
                        f"could not remove the data of the agent's script steps: {exc}. "
                        "Nothing was deleted; try again once the add-on supervisor runs."
                    ) from exc
            self.store.delete(name)
            with contextlib.suppress(KeyError):
                await self._profiles.remove(agent_profile_path(name))
            self._mounted.discard(agent_profile_path(name))
            self.journal.forget(name)
            self._queues.pop(name, None)
        self._emit("agent.deleted", {"agent": name})

    # ------------------------------------------------------------- reading

    def telegram_chats_of(self, name: str) -> list[dict[str, str]]:
        """The Telegram chats routed to agent ``name`` (``kind: agent``)."""
        if self._telegram_routes is None:
            return []
        return [
            {"bot": bot, "chat": chat}
            for bot, chat, agents in self._telegram_routes()
            if name in agents
        ]

    def next_run(self, agent: AgentDefinition) -> datetime | None:
        if not agent.enabled or not agent.triggers.schedule:
            return None
        tz = parse_timezone(agent.timezone)
        now = self._clock()
        found = [
            moment
            for expression in agent.triggers.schedule
            if (moment := CronSchedule.parse(expression).next_after(now, tz)) is not None
        ]
        return min(found) if found else None

    def view(self, agent: AgentDefinition) -> dict[str, Any]:
        last = self.journal.runs(agent.name, limit=1)
        nxt = self.next_run(agent)
        queue = self._queues.get(agent.name)
        hub_model = self._hub_model() if self._hub_model is not None else None
        model = effective_model(agent, hub_model) if hub_model is not None else agent.model
        return {
            "agent": agent.model_dump(mode="json"),
            "running": bool(queue and queue.running),
            "queued": len(queue.pending) if queue else 0,
            "last_run": last[0].model_dump(mode="json") if last else None,
            "next_run": nxt.isoformat() if nxt else None,
            "telegram_chats": self.telegram_chats_of(agent.name),
            "model": model.model_dump(mode="json") if model is not None else None,
            "spent_this_month_usd": round(
                agent_ledger_usage(self._agents_home, agent.name).cost_usd, 4
            ),
            "summary": self.summary(agent),
        }

    def summary(self, agent: AgentDefinition) -> str:
        """What the agent will do, when, with which tools and where it speaks up,
        in plain words (SPEC-704: shown to the person before ``confirm: true``)."""
        lines = [f"Agent “{agent.name}”: {agent.purpose}"]
        model = agent.model
        if model is None:
            lines.append("Model: the one chosen in Settings › Model.")
        elif model.choice == "tool":
            lines.append(
                f"Model: the AI tool {model.tool} on the palaia server (runs count against "
                "that subscription's own limits)."
            )
        elif model.api is not None:
            endpoint = resolve_base_url(model.api)
            host = urlsplit(endpoint).netloc or endpoint
            lines.append(
                f"Model: the {provider_info(model.api.provider).label} API at {host} with the "
                f"stored key, at most ${agent.limits.monthly_budget_usd:.2f} a month for this "
                "agent."
            )
        when: list[str] = []
        tz = agent.timezone or "the server's time zone"
        when += [f"on the schedule {s} ({tz})" for s in agent.triggers.schedule]
        for trigger in agent.triggers.events:
            cond = " and ".join(f"{c.field} {c.op} {c.value!r}" for c in trigger.condition)
            when.append(f"when {trigger.event} happens" + (f" with {cond}" if cond else ""))
        chats = self.telegram_chats_of(agent.name)
        when += [f"when someone writes in Telegram chat {c['bot']}/{c['chat']}" for c in chats]
        when.append("when you start it (dashboard or palaia_agent_run)")
        lines.append("Runs: " + "; ".join(when) + ".")
        if not agent.enabled:
            lines.append("It is switched off: nothing starts it until it is switched on.")
        tools: list[str] = []
        if agent.tools.memory:
            tools.append(f"the memory {agent.tools.memory!r} (it can read and change all of it)")
        else:
            tools.append("no memory (it forgets everything between runs)")
        if agent.tools.stash:
            tools.append("the stash")
        if agent.tools.telegram:
            tools.append("Telegram")
        tools += [f"the add-on {key!r}" for key in agent.tools.addons]
        lines.append("Tools: " + ", ".join(tools) + ". Nothing else; it can never manage palaia.")
        for step in agent.steps:
            net = "with internet access" if step.network else "without network"
            lines.append(
                f"Script step {step.name!r}: Python in a sandboxed container ({step.image}), "
                f"{net}, at most {step.timeout_seconds}s; its output goes to the model."
            )
        speak: list[str] = []
        if agent.reports_to.telegram:
            speak += [f"Telegram chat {c.bot}/{c.chat}" for c in agent.reports_to.telegram]
        if agent.tools.telegram:
            speak.append("the Telegram chat that wrote to it (answers)")
        if agent.reports_to.dashboard:
            speak.append("the dashboard's notifications (failures)")
        lines.append(
            "Speaks up in: "
            + (", ".join(speak) if speak else "nowhere")
            + f"; at most {agent.limits.max_proactive_messages_per_day} messages a day on its "
            "own."
        )
        limits = agent.limits
        turns = (
            f"{limits.max_turns} model turns per run"
            if limits.max_turns is not None
            else f"{DEFAULT_TURNS} model turns per run where the model allows such a limit "
            "(Claude Code, Grok, an API key; otherwise only the run time)"
        )
        lines.append(
            f"Limits: {limits.max_run_seconds}s per run, {limits.max_runs_per_day} runs a day, "
            f"{turns}."
        )
        return "\n".join(lines)

    def tools_available(self) -> dict[str, Any]:
        """What an agent can be given (``palaia_tools_available``)."""
        return {
            "memories": sorted(self._profiles.vault_keys()),
            "addons": sorted(self._profiles.addon_keys()),
            "built_in": {
                "stash": "a small key/value store for state between runs",
                "telegram": "telegram_send / telegram_reply, only to reports_to chats and the "
                "chat that wrote to it",
            },
            "telegram_chats_routed": [
                {"bot": bot, "chat": chat, "agents": agents}
                for bot, chat, agents in (self._telegram_routes() if self._telegram_routes else [])
            ],
            "note": "An agent can never use the admin tools (palaia_*): it never manages palaia.",
        }

    # ------------------------------------------------------------ triggers

    def _emit(self, event: str, data: dict[str, Any]) -> None:
        if self._publish is not None:
            try:
                self._publish(event, data)
            except Exception:  # noqa: BLE001 - an event must never break a run
                logger.exception("agents: could not publish %s", event)

    async def trigger(self, name: str, pending: _Pending) -> TriggerState:
        agent = self.store.require(name)
        if not agent.enabled and pending.kind not in ("manual", "test"):
            return "disabled"
        queue = self._queues.setdefault(name, _Queue())
        if queue.running:
            if pending.test:
                raise AgentError(
                    f"agent {name!r} is running right now. Try the dry run again soon."
                )
            for waiting in queue.pending:
                same_chat = (
                    pending.kind == "message"
                    and waiting.kind == "message"
                    and waiting.asking is not None
                    and pending.asking is not None
                    and (waiting.asking.bot, waiting.asking.chat)
                    == (pending.asking.bot, pending.asking.chat)
                )
                if same_chat:
                    waiting.inputs.extend(pending.inputs)
                    waiting.dropped += _trim_waiting(waiting.inputs)
                    waiting.asking = pending.asking
                    waiting.reply_hint = pending.reply_hint
                    return "collapsed"
                if pending.kind != "message" and waiting.kind != "message":
                    return "collapsed"
            if len(queue.pending) >= MAX_WAITING_RUNS:
                logger.warning(
                    "agents: %r has %d runs waiting; one more was refused", name, len(queue.pending)
                )
                return "full"
            queue.pending.append(pending)
            return "queued"
        queue.running = True
        queue.task = asyncio.create_task(self._drain(name, pending), name=f"agent-{name}")
        return "started"

    async def _drain(self, name: str, first: _Pending) -> None:
        queue = self._queues[name]
        current: _Pending | None = first
        try:
            while current is not None:
                outcome = await self._execute(name, current)
                if current.done is not None and not current.done.done():
                    current.done.set_result(outcome)
                current = queue.pending.pop(0) if queue.pending else None
        finally:
            queue.running = False
            queue.task = None
            # A stopped queue (hub stopping, agent deleted) must not leave a
            # dry-run caller waiting forever.
            for left in ([current] if current is not None else []) + queue.pending:
                if left.done is not None and not left.done.done():
                    left.done.set_exception(AgentError(f"agent {name!r} stopped before the run"))
            queue.pending.clear()

    async def run_now(self, name: str) -> TriggerState:
        return await self.trigger(name, _Pending(kind="manual", detail="started by hand"))

    async def test(self, name: str, message: str | None = None) -> TestOutcome:
        """One dry run: its Telegram messages are kept for the caller."""
        loop = asyncio.get_running_loop()
        done: asyncio.Future[TestOutcome] = loop.create_future()
        inputs = [UntrustedInput("test message", message)] if message else []
        pending = _Pending(kind="test", detail="dry run", inputs=inputs, test=True, done=done)
        agent = self.store.require(name)
        await self.trigger(name, pending)
        # The run has its own limit; this only guards the caller against a
        # run that never reports back.
        return await asyncio.wait_for(done, agent.limits.max_run_seconds + 120)

    async def on_telegram_message(self, agents: list[str], message: InboundMessage) -> str:
        """A ``kind: agent`` route delivered ``message`` (SPEC-704 "Talking to an agent")."""
        name: str | None = agents[0] if len(agents) == 1 else None
        if name is None:
            mentioned = [m.lower() for m in _MENTION.findall(message.text or "")]
            chosen = [a for a in agents if a in mentioned]
            if len(chosen) != 1:
                return (
                    "several agents share this chat and the message named none of them; "
                    f"name one with {', '.join('@' + a for a in agents)}"
                )
            name = chosen[0]
        if self.store.get(name) is None:
            raise RuntimeError(f"the route names agent {name!r}, which does not exist")
        sender = message.sender_label
        asking = AskingChat(bot=message.bot, chat=message.chat_ref, message_id=message.message_id)
        pending = _Pending(
            kind="message",
            detail=f"Telegram {message.bot}/{message.chat_ref}",
            inputs=[UntrustedInput(f"telegram message from {sender}", message.text or "(no text)")],
            asking=asking,
            reply_hint=(
                f"Someone wrote to you in Telegram. Answer with telegram_reply(bot="
                f"{message.bot!r}, chat={message.chat_ref!r}, reply_to_message_id="
                f"{message.message_id}, text=...)."
            ),
        )
        state = await self.trigger(name, pending)
        return f"agent {name!r}: run {state}"

    def on_event(self, envelope: Envelope) -> None:
        """The bus subscriber: start agents whose event trigger matches."""
        event = envelope.event
        if event.startswith(LOOP_GUARD_PREFIX) or event in NEVER_TRIGGERS:
            return
        caused_by = self._causing_agent(envelope)
        for agent in self.store.list():
            if not agent.enabled:
                continue
            # What an agent's own run caused (its memory writes, its stash,
            # its messages, its failure finding) never starts it again;
            # anything else does, also during a run (it then waits once).
            if caused_by == agent.name:
                continue
            # A memory's events reach only an agent given that memory: the
            # agent sees no more of other memories than its tools could.
            if envelope.vault is not None and envelope.vault != agent.tools.memory:
                continue
            for trig in agent.triggers.events:
                if trig.event not in (event, "*") or not evaluate(trig.condition, envelope):
                    continue
                data = json.dumps(
                    {"event": event, "vault": envelope.vault, "data": envelope.data},
                    ensure_ascii=False,
                    default=str,
                )[:MAX_EVENT_CHARS]
                pending = _Pending(
                    kind="event",
                    detail=event,
                    inputs=[UntrustedInput(f"event {event}", data)],
                )
                with contextlib.suppress(RuntimeError):
                    asyncio.get_running_loop().create_task(self.trigger(agent.name, pending))
                break

    def _causing_agent(self, envelope: Envelope) -> str | None:
        """The agent whose run caused ``envelope``, if one did.

        Events are published while the tool call that caused them runs, so
        the call's access token names the run; a memory change also names
        it as its actor; a failure finding names the agent.
        """
        token = None
        with contextlib.suppress(Exception):
            token = get_access_token()
        if token is not None:
            for profile in list(self._mounted):
                run = self.runs.get(profile)
                if run is not None and run.token_id == token.client_id:
                    return run.agent.name
        actor = envelope.data.get("actor") if isinstance(envelope.data, dict) else None
        if isinstance(actor, str) and actor.startswith(RUN_TOKEN_PREFIX):
            return actor[len(RUN_TOKEN_PREFIX) :]
        if envelope.event == "doctor.finding" and isinstance(envelope.data, dict):
            agent = envelope.data.get("agent")
            if isinstance(agent, str):
                return agent
        return None

    # ----------------------------------------------------------- schedule

    def _due(self, agent: AgentDefinition, now: datetime) -> str | None:
        """The schedule that is due for ``agent`` now, if any.

        Catch-up rule: measured from the last firing (or the agent's
        creation), so slots missed while the hub was down fire **once**,
        at the next look — never once per missed slot.
        """
        last = self.journal.last_fired(agent.name)
        if last is None:
            created = datetime.fromisoformat(agent.created_at.replace("Z", "+00:00"))
            last = created
        tz = parse_timezone(agent.timezone)
        for expression in agent.triggers.schedule:
            moment = CronSchedule.parse(expression).next_after(last, tz)
            if moment is not None and moment <= now:
                return expression
        return None

    async def tick(self) -> list[str]:
        """One scheduler pass: start every agent whose schedule is due."""
        now = self._clock()
        started: list[str] = []
        for agent in self.store.list():
            if not agent.enabled or not agent.triggers.schedule:
                continue
            expression = self._due(agent, now)
            if expression is None:
                continue
            self.journal.set_last_fired(agent.name, now)
            await self.trigger(
                agent.name, _Pending(kind="schedule", detail=f"schedule {expression}")
            )
            started.append(agent.name)
        return started

    async def _schedule_loop(self) -> None:
        while True:
            try:
                await self.tick()
            except Exception:  # noqa: BLE001 - the timer never stops
                logger.exception("agents: scheduler pass failed")
            await asyncio.sleep(SCHEDULER_TICK_SECONDS)

    # ---------------------------------------------------------------- runs

    async def _execute(self, name: str, pending: _Pending) -> TestOutcome:
        agent = self.store.require(name)
        tz = parse_timezone(agent.timezone)
        day = _day(self._clock(), tz)
        if not pending.test and self.journal.runs_on(name, day) >= agent.limits.max_runs_per_day:
            reason = (
                f"skipped: the agent already ran {agent.limits.max_runs_per_day} times today "
                "(limits.max_runs_per_day)"
            )
            run_id = self.journal.record_skipped(
                name, pending.kind, pending.detail, reason, day=day
            )
            record = self.journal.run(run_id)
            assert record is not None
            return TestOutcome(run=record, messages=[])
        run_id = self.journal.start_run(
            name, pending.kind, pending.detail, day=day, test=pending.test
        )
        profile = agent_profile_path(name)
        context = RunContext(
            agent=agent, run_id=run_id, day=day, test=pending.test, asking=pending.asking
        )
        self.runs.begin(profile, context)
        self._emit("agent.run.started", {"agent": name, "run": run_id, "trigger": pending.kind})
        started = time.monotonic()
        cost_before = agent_ledger_usage(self._agents_home, name).cost_usd
        outcome: RunOutcome = "failed"
        detail = ""
        try:
            async with asyncio.timeout(agent.limits.max_run_seconds + GRACE_SECONDS):
                outcome, detail = await self._pipeline(agent, pending, context)
        except TimeoutError:
            outcome = "timeout"
            detail = f"the run took longer than {agent.limits.max_run_seconds}s and was stopped"
        except StepError as exc:
            outcome, detail = "failed", str(exc)
        except asyncio.CancelledError:
            outcome, detail = (
                "failed",
                "the run was stopped (the hub stopped or the agent was deleted)",
            )
            raise
        except Exception as exc:  # noqa: BLE001 - one run's bug must not stop the agent
            logger.exception("agents: run %d of %r failed", run_id, name)
            outcome, detail = "failed", f"internal error ({type(exc).__name__}); see the hub log"
        finally:
            self.runs.end(profile)
            cost = max(0.0, agent_ledger_usage(self._agents_home, name).cost_usd - cost_before)
            self.journal.finish_run(
                run_id,
                outcome=outcome,
                detail=detail,
                duration=time.monotonic() - started,
                tools_called=context.tools_called,
                messages_sent=context.messages_sent + len(context.kept_messages),
                proactive_messages=context.proactive_messages,
                cost_usd=cost,
            )
        record = self.journal.run(run_id)
        assert record is not None
        self._after_run(agent, record)
        return TestOutcome(run=record, messages=list(context.kept_messages))

    async def _pipeline(
        self, agent: AgentDefinition, pending: _Pending, context: RunContext
    ) -> tuple[RunOutcome, str]:
        hub = self._current_hub_model()
        model = agent.model if agent.model is not None else hub
        problem = endpoint_problem(agent.model, hub) or turns_problem(agent, model)
        if problem:
            return "failed", problem
        inputs = list(pending.inputs)
        deadline = time.monotonic() + agent.limits.max_run_seconds
        for step_name, output in await run_steps(agent, self._jobs, deadline=deadline):
            inputs.append(UntrustedInput(f"script step {step_name}", output))
        hint = pending.reply_hint
        if pending.dropped:
            hint = (
                f"{pending.dropped} earlier message(s) from this chat arrived while you were "
                "busy and were left out; only the newest are below. " + hint
            ).strip()
        trigger = RunTrigger(
            kind=pending.kind, detail=pending.detail, inputs=inputs, reply_hint=hint
        )
        prompt = build_prompt(agent, trigger, dry_run=pending.test)
        profile = agent_profile_path(agent.name)
        token_id, token = self._tokens.issue_ephemeral(
            f"{RUN_TOKEN_PREFIX}{agent.name}",
            profile,
            agent_scopes(agent),
            ttl_seconds=agent.limits.max_run_seconds + GRACE_SECONDS + 60,
        )
        # The run guard answers only this token on the agent's profile.
        context.token_id = token_id
        try:
            request = SessionRequest(
                vault=agent.tools.memory or "",
                capture_id=f"agent-{agent.name}-run-{context.run_id}",
                prompt=prompt,
                endpoint=f"{self._base}/mcp/{profile}",
                token=token,
            )
            result = await self._runner_factory(agent).run(request)
        finally:
            context.token_id = None
            self._tokens.revoke_ephemeral(token_id)
        said = (result.stdout or "").strip()
        if result.exit_code == 0:
            return "ok", said[-1000:]
        reason = (result.stderr or said or "the model run failed").strip()[-1000:]
        if result.timed_out:
            return "timeout", reason
        if result.limit_hit:
            return "limit", reason
        return "failed", reason

    def _current_hub_model(self) -> Any:
        if self._hub_model is None:
            return None
        try:
            return self._hub_model()
        except Exception:  # noqa: BLE001 - no settings: judged as none
            return None

    def _after_run(self, agent: AgentDefinition, record: RunRecord) -> None:
        data = {
            "agent": agent.name,
            "run": record.id,
            "trigger": record.trigger,
            "outcome": record.outcome,
            "duration_seconds": record.duration_seconds,
            "messages_sent": record.messages_sent,
            "test": record.test,
        }
        if record.outcome == "ok":
            self._emit("agent.run.finished", data)
            return
        self._emit("agent.run.failed", {**data, "detail": record.detail[:300]})
        if record.test:
            return
        if agent.reports_to.dashboard and self._notify is not None:
            try:
                self._notify(
                    f"Agent {agent.name}: run {record.outcome}",
                    record.detail[:500] or "The run did not finish.",
                )
            except Exception:  # noqa: BLE001
                logger.exception("agents: could not post a notification")
        recent = self.journal.recent_outcomes(agent.name, FAILURES_FOR_FINDING)
        if len(recent) == FAILURES_FOR_FINDING and all(o != "ok" for o in recent):
            self._emit(
                "doctor.finding",
                {
                    "code": "agent.failing",
                    "severity": "warning",
                    "agent": agent.name,
                    "message": (
                        f"agent {agent.name!r} failed {FAILURES_FOR_FINDING} runs in a row; "
                        f"the last: {record.detail[:200]}"
                    ),
                },
            )

    # -------------------------------------------------------------- journal

    def runs_of(self, name: str, *, limit: int = 50, before: int | None = None) -> list[RunRecord]:
        self.store.require(name)
        return self.journal.runs(name, limit=limit, before=before)


def _trim_waiting(inputs: list[UntrustedInput]) -> int:
    """Drop the oldest of ``inputs`` past the waiting caps; how many went."""
    dropped = 0
    while len(inputs) > 1 and (
        len(inputs) > MAX_WAITING_MESSAGES or sum(len(i.text) for i in inputs) > MAX_WAITING_CHARS
    ):
        inputs.pop(0)
        dropped += 1
    return dropped


def routes_to_agents(settings: Any) -> list[tuple[str, str, list[str]]]:
    """``(bot, chat, agents)`` for every ``kind: agent`` Telegram route."""
    return [
        (route.bot, route.chat, list(route.destination.agents or []))
        for route in settings.routes
        if route.destination.kind == "agent"
    ]


__all__ = ["AgentService", "ProfileHost", "TestOutcome", "TriggerState", "routes_to_agents"]
