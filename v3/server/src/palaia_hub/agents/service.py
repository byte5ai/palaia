"""The agent service: definitions, triggers, the run queue and the run pipeline (SPEC-704).

**One run** (the spec's "One run"):

1. a trigger fires — a schedule, an event, a Telegram message routed to the
   agent, a message to its messenger handle (:mod:`.messenger`), a click or
   an MCP call. Runs of one agent never overlap: a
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
from collections.abc import Callable, Collection
from dataclasses import dataclass, field
from datetime import UTC, datetime
from pathlib import Path
from typing import Any, Literal, Protocol
from urllib.parse import urlsplit
from zoneinfo import ZoneInfo

from fastmcp.server.dependencies import get_access_token

from ..aitools.model_settings import ModelSettings
from ..aitools.providers import provider_info, resolve_base_url
from ..auth.attribution import AGENT_ACTOR_PREFIX
from ..auth.store import TokenStore
from ..automations.conditions import ConditionError, evaluate, validate_condition
from ..curator.session import SessionRequest
from ..events.schema import Envelope
from ..gateway.config import ProfileConfig
from ..i18n import Text
from ..netroute.provider import DirectRoutes, RouteProvider
from ..telegram.models import InboundMessage, MessageRefusedError
from .cron import CronSchedule, parse_timezone
from .messenger import AgentHandles, Taken, agent_handle, agent_of_handle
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
from .store import AgentError, AgentJournal, AgentNotFound, AgentStore, Order
from .texts import T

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
#: Messages one run takes, at most, and their total size. A busy Telegram
#: chat keeps only its newest (the oldest are left out, and the run is told
#: so); messenger mail beyond them stays in the inbox for the next run.
MAX_WAITING_MESSAGES = 20
MAX_WAITING_CHARS = 16000
#: Runs waiting behind a running one, at most (one per chat that wrote, plus
#: one for every other trigger); a trigger beyond is refused, said plainly.
MAX_WAITING_RUNS = 10
#: A run's token is named this plus the agent's name; it is also the actor
#: of what the run writes (:func:`palaia_hub.auth.attribution.client_attribution`).
RUN_TOKEN_PREFIX = AGENT_ACTOR_PREFIX
#: Seconds to wait for the supervisor to confirm a stopped script step.
STEP_STOP_SECONDS = 30.0

Publish = Callable[[str, dict[str, Any]], None]
Notify = Callable[[str | Text, str | Text], object]


class ProfileHost(Protocol):
    """Where agent profiles are mounted: the hub's dynamic gateway."""

    def vault_keys(self) -> set[str]: ...

    def addon_keys(self) -> set[str]: ...

    def user_profile_exists(self, path: str) -> bool: ...

    def owns(self, path: str) -> bool:
        """Whether ``path`` is mounted as an agent's own profile right now."""
        ...

    async def upsert(self, profile: ProfileConfig, guard: RunGuardMiddleware) -> None: ...

    async def remove(self, path: str) -> None: ...


@dataclass
class _Pending:
    kind: TriggerKind
    detail: str
    inputs: list[UntrustedInput] = field(default_factory=list)
    asking: AskingChat | None = None
    #: The Telegram messages this run answers, oldest first: those of one chat
    #: that wait together are one run (issue #1437).
    telegram: list[InboundMessage] = field(default_factory=list)
    reply_hint: str = ""
    test: bool = False
    done: asyncio.Future[TestOutcome] | None = None
    #: Messages from this chat left out because too many arrived meanwhile.
    dropped: int = 0
    #: Started by a message to the agent's messenger handle: the run takes
    #: what is in its inbox when it starts (#1086).
    messenger: bool = False
    #: The messages the run took, envelope id → writer: what it may answer.
    messages: dict[str, str] = field(default_factory=dict)
    #: Messenger messages that did not fit into this run: they stay in the
    #: inbox, and the next run, started right after this one, takes them.
    more_waiting: int = 0
    #: An automation's order: it carries input of its own, so it is never
    #: folded into another waiting run (that would drop the input while the
    #: automation counts it as taken).
    keep: bool = False
    #: The journal's record of an automation's order (#1189): removed in the
    #: transaction that journals its run (#1260), or when it is dropped;
    #: still there after a restart, which queues it again.
    order: int | None = None


@dataclass
class TestOutcome:
    run: RunRecord
    messages: list[dict[str, Any]]


@dataclass
class _Queue:
    running: bool = False
    #: What the queue's task works on now.
    current: _Pending | None = None
    pending: list[_Pending] = field(default_factory=list)
    task: asyncio.Task[None] | None = None

    def held(self) -> list[_Pending]:
        """What runs now and what waits, in this order."""
        return [*([self.current] if self.current is not None else []), *self.pending]


TriggerState = Literal["started", "queued", "collapsed", "disabled", "full"]

#: Triggers that start a run on their own; an agent switched off takes none.
AUTOMATIC: frozenset[TriggerKind] = frozenset({"schedule", "event", "message"})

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
        route_provider: RouteProvider | None = None,
        publish: Publish | None = None,
        notify: Notify | None = None,
        hub_model: Callable[[], Any] | None = None,
        telegram_routes: Callable[[], list[tuple[str, str, list[str]]]] | None = None,
        handles: AgentHandles | None = None,
        clock: Callable[[], datetime] | None = None,
        hub_zone: Callable[[], ZoneInfo | None] = lambda: None,
    ) -> None:
        self.store = store
        #: The hub's time zone, for an agent without its own (issue #1365).
        self._hub_zone = hub_zone
        self.journal = journal
        self.runs = ActiveRuns()
        #: The profiles this service mounted (and so owns).
        self._mounted: set[str] = set()
        #: Why an agent's profile could not be mounted at the hub's start
        #: (a profile of the person's own took its path): it does not run.
        self._mount_errors: dict[str, str] = {}
        self.fence = AgentTelegramFence(
            self.runs, journal, is_agent_profile=lambda p: p in self._mounted
        )
        self._profiles = profiles
        self._runner_factory = runner_factory
        self._tokens = tokens
        self._base = local_base_url.rstrip("/")
        self._agents_home = agents_home
        self._jobs = jobs
        #: The network route script steps with internet access follow (SPEC-709).
        self._routes: RouteProvider = route_provider or DirectRoutes()
        self._publish = publish
        self._notify = notify
        #: Told which Telegram message gets no answer after all, why, and
        #: what its sender is told (issue #1387). Set by the hub.
        self.message_refused: Callable[[InboundMessage, Text, Text], object] | None = None
        #: The day each agent's skipped runs were last notified about.
        self._skips_told: dict[str, str] = {}
        self._hub_model = hub_model
        self._telegram_routes = telegram_routes
        #: The agents' messenger handles; ``None``: this hub has no messenger.
        self._handles = handles
        self._clock = clock or (lambda: datetime.now(UTC))
        self._queues: dict[str, _Queue] = {}
        #: Agents being deleted right now: nothing starts or waits for them.
        self._deleting: set[str] = set()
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
            except Exception as exc:  # noqa: BLE001 - one broken agent must not stop the hub
                # The agent does not start: every run of it fails with this
                # until its profile is its own again (#1090 rc19 review).
                self._mount_errors[agent.name] = str(exc)
                logger.exception("agents: could not mount the tool set of %r", agent.name)
        # The handles come back with new secrets; mail already in them stays
        # and is answered now.
        await self._keep_handles()
        for agent in self.store.list():
            if agent.enabled and agent.tools.messenger:
                await self._answer_waiting(agent.name)
        await self._resume_orders()
        self._scheduler = asyncio.create_task(self._schedule_loop(), name="palaia-agents")

    def _holds_order(self, order: Order) -> bool:
        """Whether ``order`` waits in memory for its run already."""
        queue = self._queues.get(order.agent)
        if queue is None:
            return False
        return any(pending.order == order.id for pending in queue.held())

    async def _resume_orders(self, name: str | None = None) -> None:
        """Queue the automations' orders (``name``'s, or every agent's) that
        wait only in the journal: those taken before the last stop (#1189),
        and those the queue had no room for then (#1260). An order that still
        finds the queue full stays in the journal for the next free slot."""
        full: set[str] = set()
        for order in self.journal.orders():
            if name not in (None, order.agent) or order.agent in full or self._holds_order(order):
                continue
            if order.agent in self._deleting:
                continue
            state: TriggerState | None = None
            if self.store.get(order.agent) is not None:
                queue = self._queues.get(order.agent)
                if queue is not None and len(queue.pending) >= MAX_WAITING_RUNS:
                    full.add(order.agent)
                    continue
                pending = _automation_pending(order.automation, order.text, order.id)
                state = await self.trigger(order.agent, pending)
            if state not in ("started", "queued"):
                logger.warning(
                    "agents: an automation's order for %r taken before the stop was dropped (%s)",
                    order.agent,
                    state or "the agent is gone",
                )
                self.journal.drop_order(order.id)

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
        name = agent.name
        guard = RunGuardMiddleware(
            path,
            self.runs,
            self.fence,
            identity=lambda: self._handles.identity(name) if self._handles else None,
        )
        await self._profiles.upsert(agent_profile_config(agent), guard)
        self._mounted.add(path)
        self._mount_errors.pop(name, None)

    def _profile_problem(self, agent: AgentDefinition) -> str | None:
        """Why ``agent`` cannot run now, if its profile is not its own.

        A run, and the token it is given, exist only on the profile this
        service mounted for the agent and the gateway still holds as the
        agent's: never on a path a person's own profile took.
        """
        path = agent_profile_path(agent.name)
        if path in self._mounted and self._profiles.owns(path):
            return None
        error = self._mount_errors.get(agent.name) or T("profile_gone", path=path)
        return T("mount_failed", error=error)

    # --------------------------------------------------------- definitions

    def _check_references(self, spec: AgentSpec) -> None:
        memory = spec.tools.memory
        if memory and memory not in self._profiles.vault_keys():
            raise AgentError(T("no_memory", memory=memory))
        unknown = sorted(set(spec.tools.addons) - self._profiles.addon_keys())
        if unknown:
            raise AgentError(T("unknown_addon", addons=", ".join(unknown)))
        for trigger in spec.triggers.events:
            try:
                validate_condition(trigger.condition)
            except ConditionError as exc:
                raise AgentError(str(exc)) from exc

    async def prepare(self, name: str, spec: AgentSpec, *, create: bool) -> AgentDefinition:
        """The definition a create or update would save, checked, images pinned."""
        existing = self.store.get(name)
        if create and existing is not None:
            raise AgentError(T("exists", name=name))
        if not create and existing is None:
            raise AgentNotFound(T("no_agent", name=name))
        self._check_references(spec)
        if spec.tools.messenger and self._handles is None:
            raise AgentError(T("no_messenger"))
        path = agent_profile_path(name)
        if self._profiles.user_profile_exists(path):
            raise AgentError(T("own_profile", path=path, name=name))
        hub = self._current_hub_model()
        problem = (
            None
            if spec.mode == "script_only"
            else endpoint_problem(spec.model, hub)
            or turns_problem(spec, spec.model if spec.model is not None else hub)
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
            if previous is None:
                # A new agent never reads mail left for an earlier agent of
                # its name (#1146): nobody could write to it before now.
                await self._clear_inbox(agent.name, strict=True)
            # The handle first: when it cannot be had, nothing changed yet.
            await self._sync_handle(agent, strict=True)
            counted_from = self._counts_from(previous) if previous is not None else None
            self.store.put(agent)
            if previous is not None and (
                (agent.enabled and not previous.enabled)
                or agent.triggers.schedule != previous.triggers.schedule
                or agent.timezone != previous.timezone
            ):
                # Before anything is awaited: a scheduler pass during the
                # mount already sees the new schedule (issue #1438).
                self._count_from_now(agent.name)
            try:
                await self._mount(agent)
            except Exception as exc:
                if previous is None or counted_from is None:
                    self.store.delete(agent.name)
                else:
                    self.store.put(previous)
                    self.journal.set_last_fired(agent.name, counted_from)
                await self._sync_handle(previous, name=agent.name)
                raise AgentError(T("mount_failed", error=exc)) from exc
        self._emit("agent.saved", {"agent": agent.name})
        return agent

    async def _sync_handle(
        self, agent: AgentDefinition | None, *, name: str = "", strict: bool = False
    ) -> None:
        """Give ``agent`` its messenger handle, with what it says about it
        now, or take it away (no messenger, or no agent: ``name``'s)."""
        if self._handles is None:
            return
        try:
            if agent is not None and agent.tools.messenger:
                await self._handles.ensure(agent)
            else:
                await self._handles.drop(agent.name if agent is not None else name)
        except Exception as exc:
            if strict:
                handle = agent_handle(agent.name if agent is not None else name)
                raise AgentError(T("handle_failed", handle=handle, error=exc)) from exc
            logger.exception("agents: could not update the messenger handle of %r", name)

    async def _clear_inbox(self, name: str, *, strict: bool = False) -> None:
        if self._handles is None:
            return
        try:
            await self._handles.clear_inbox(name)
        except Exception as exc:
            if strict:
                handle = agent_handle(name)
                raise AgentError(T("handle_failed", handle=handle, error=exc)) from exc
            logger.exception("agents: could not clear the messenger inbox of %r", name)

    async def _keep_handles(self) -> None:
        if self._handles is None:
            return
        # Under the lock: a handle an agent's delete or update just took
        # away is never registered again from a list read before it.
        async with self._lock:
            await self._handles.keep_alive([a for a in self.store.list() if a.tools.messenger])

    async def create(self, name: str, spec: AgentSpec) -> AgentDefinition:
        return await self.save(await self.prepare(name, spec, create=True))

    async def update(self, name: str, spec: AgentSpec) -> AgentDefinition:
        return await self.save(await self.prepare(name, spec, create=False))

    async def set_enabled(self, name: str, enabled: bool) -> AgentDefinition:
        agent = self.store.require(name)
        updated = agent.model_copy(update={"enabled": enabled})
        self.store.put(updated)
        if enabled and not agent.enabled:
            self._count_from_now(name)
        if updated.tools.messenger:
            # The directory says whether it answers now.
            await self._sync_handle(updated)
        if not enabled:
            # Switched off: what a schedule, an event or a message queued
            # behind the current run does not run any more (#1090). A click
            # or a dry run still does, as it would have started now.
            queue = self._queues.get(name)
            if queue is not None:
                for dropped in [p for p in queue.pending if p.kind in AUTOMATIC]:
                    self._drop_order(dropped)
                    self._refuse_message(
                        dropped, T.later("msg_off", name=name), T.later("chat_off", name=name)
                    )
                queue.pending[:] = [p for p in queue.pending if p.kind not in AUTOMATIC]
            # The orders that had no room in the queue go too.
            for order in self.journal.orders():
                if order.agent == name and not self._holds_order(order):
                    self.journal.drop_order(order.id)
        elif updated.tools.messenger:
            # Messages written to it while it was off are answered now.
            await self._answer_waiting(name)
        return updated

    async def _answer_waiting(self, name: str) -> None:
        """Start a run for messages waiting in ``name``'s messenger inbox."""
        if self._handles is None:
            return
        try:
            waiting = await self._handles.waiting(name)
        except Exception:  # noqa: BLE001 - they wait for the next message
            logger.exception("agents: could not look into the messenger inbox of %r", name)
            return
        if waiting:
            await self.trigger(
                name, _Pending(kind="message", detail="messenger, waiting", messenger=True)
            )

    async def delete(self, name: str) -> None:
        async with self._lock:
            agent = self.store.require(name)
            self._deleting.add(name)
            unanswered: list[_Pending] = []
            try:
                unanswered = await self._stop_queue(name)
                await self._delete_stopped(agent)
            finally:
                self._deleting.discard(name)
                # Who wrote to it hears that nothing comes any more, also
                # when the agent could not be removed: its queue is gone.
                gone = self.store.get(name) is None
                reason = T.later("msg_no_agent" if gone else "msg_stopped", name=name)
                answer = T.later("chat_off" if gone else "chat_stopped", name=name)
                for pending in unanswered:
                    self._refuse_message(pending, reason, answer)
        self._emit("agent.deleted", {"agent": name})

    async def _stop_queue(self, name: str) -> list[_Pending]:
        """Stop ``name``'s run and drop what waits behind it. Returns those
        of them whose messages the agent has not answered yet."""
        queue = self._queues.get(name)
        if queue is None:
            return []
        running, left = queue.current, queue.held()
        run = self.runs.get(agent_profile_path(name))
        if queue.task is not None:
            queue.task.cancel()
            with contextlib.suppress(asyncio.CancelledError, Exception):
                await queue.task
        # A task stopped before its first step never cleaned up itself.
        self._end_queue(name, queue)
        answered = run is not None and run.messages_sent > run.proactive_messages
        return [pending for pending in left if not (answered and pending is running)]

    async def _delete_stopped(self, agent: AgentDefinition) -> None:
        name = agent.name
        if self._jobs is not None:
            # By the agent's name, whatever its steps are now: steps
            # removed before the delete still left their volume (#1090).
            had_steps = bool(agent.steps) or self.journal.has_step_data(name)
            try:
                await self._jobs.remove_job_data(job_key(name))
            except Exception as exc:  # noqa: BLE001 - said plainly, nothing removed
                if had_steps:
                    raise AgentError(T("step_data", error=exc)) from exc
                logger.info("agents: %r never ran a script step; no step data to remove", name)
        self.store.delete(name)
        await self._sync_handle(None, name=name)
        # Its waiting mail goes with it (#1146).
        await self._clear_inbox(name)
        with contextlib.suppress(KeyError):
            await self._profiles.remove(agent_profile_path(name))
        self._mounted.discard(agent_profile_path(name))
        self._mount_errors.pop(name, None)
        self.journal.forget(name)
        self._queues.pop(name, None)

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

    def _zone(self, agent: AgentDefinition) -> ZoneInfo | None:
        """The zone ``agent``'s schedule and its day are read in: its own,
        else the hub's, else (``None``) the server's."""
        return parse_timezone(agent.timezone) or self._hub_zone()

    def zone_changed(self) -> None:
        """The hub's time zone is another one now: an agent without its own
        counts from now, so none runs at once for a time that only passed
        because the zone moved."""
        for agent in self.store.list():
            if not agent.timezone and agent.triggers.schedule:
                self._count_from_now(agent.name)

    def next_run(self, agent: AgentDefinition) -> datetime | None:
        if not agent.enabled or not agent.triggers.schedule:
            return None
        tz = self._zone(agent)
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
        model = (
            None
            if agent.mode == "script_only"
            else effective_model(agent, hub_model)
            if hub_model is not None
            else agent.model
        )
        return {
            "agent": agent.model_dump(mode="json"),
            "running": bool(queue and queue.running),
            "queued": len(queue.pending) if queue else 0,
            "last_run": last[0].model_dump(mode="json") if last else None,
            # Switched off, it does not keep failing: nothing runs.
            "failing": agent.enabled and self._keeps_failing(agent.name),
            "next_run": nxt.isoformat() if nxt else None,
            "telegram_chats": self.telegram_chats_of(agent.name),
            "messenger_handle": agent_handle(agent.name) if agent.tools.messenger else None,
            "model": model.model_dump(mode="json") if model is not None else None,
            # Unreadable (a damaged spending journal, said in the log): 0.
            "spent_this_month_usd": round(self._spent(agent.name) or 0.0, 4),
            "summary": self.summary(agent),
        }

    def summary(self, agent: AgentDefinition) -> str:
        """What the agent will do, when, with which tools and where it speaks up,
        in plain words (SPEC-704: shown to the person before ``confirm: true``)."""
        lines = [T("sum_head", name=agent.name, purpose=agent.purpose)]
        model = agent.model
        if agent.mode == "script_only":
            lines.append(T("sum_model_script_only"))
        elif self._model_missing(agent):
            lines.append(T("sum_model_missing"))
        elif model is None:
            lines.append(T("sum_model_settings"))
        elif model.choice == "tool":
            lines.append(T("sum_model_tool", tool=model.tool))
        elif model.api is not None:
            endpoint = resolve_base_url(model.api)
            lines.append(
                T(
                    "sum_model_api",
                    provider=provider_info(model.api.provider).label,
                    host=urlsplit(endpoint).netloc or endpoint,
                    budget=f"{agent.limits.monthly_budget_usd:.2f}",
                )
            )
        when: list[str] = []
        zone = str(self._zone(agent) or T("sum_server_tz"))
        when += [T("sum_on_schedule", schedule=s, zone=zone) for s in agent.triggers.schedule]
        for trigger in agent.triggers.events:
            cond = " && ".join(f"{c.field} {c.op} {c.value!r}" for c in trigger.condition)
            when.append(
                T("sum_on_event_if", event=trigger.event, condition=cond)
                if cond
                else T("sum_on_event", event=trigger.event)
            )
        chats = self.telegram_chats_of(agent.name)
        when += [T("sum_on_telegram", bot=c["bot"], chat=c["chat"]) for c in chats]
        handle = agent_handle(agent.name)
        if agent.tools.messenger:
            when.append(T("sum_on_messenger", handle=handle))
        when.append(T("sum_on_manual"))
        lines.append(T("sum_runs", when="; ".join(when)))
        if not agent.enabled:
            lines.append(T("sum_off"))
        tools: list[str] = []
        if agent.tools.memory:
            tools.append(T("sum_memory", memory=agent.tools.memory))
        else:
            tools.append(T("sum_no_memory"))
        if agent.tools.stash:
            tools.append(T("sum_stash"))
        if agent.tools.telegram:
            tools.append("Telegram")
        if agent.tools.messenger:
            tools.append(T("sum_messenger", handle=handle))
        tools += [T("sum_addon", key=key) for key in agent.tools.addons]
        lines.append(T("sum_tools", tools=", ".join(tools)))
        for step in agent.steps:
            lines.append(
                T(
                    "sum_step",
                    step=step.name,
                    image=step.image,
                    network=T("sum_net_on") if step.network else T("sum_net_off"),
                    seconds=step.timeout_seconds,
                )
            )
        speak: list[str] = []
        if agent.reports_to.telegram:
            speak += [
                T("sum_speak_chat", bot=c.bot, chat=c.chat) for c in agent.reports_to.telegram
            ]
        if agent.tools.telegram:
            speak.append(T("sum_speak_asking"))
        if agent.tools.messenger:
            speak.append(T("sum_speak_messenger", handle=handle))
        if agent.reports_to.dashboard:
            speak.append(T("sum_speak_dashboard"))
        lines.append(
            T(
                "sum_speaks",
                where=", ".join(speak) if speak else T("sum_nowhere"),
                count=agent.limits.max_proactive_messages_per_day,
            )
        )
        limits = agent.limits
        turns = (
            T("sum_turns", turns=limits.max_turns)
            if limits.max_turns is not None
            else T("sum_turns_default", turns=DEFAULT_TURNS)
        )
        lines.append(
            T(
                "sum_limits",
                seconds=limits.max_run_seconds,
                runs=limits.max_runs_per_day,
                turns=turns,
            )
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
                "messenger": "a handle of its own in palaia's messenger, agent-<name>: a "
                "message there starts a run, and the agent answers only who wrote to it",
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
        if pending.kind in AUTOMATIC and (not agent.enabled or name in self._deleting):
            return "disabled"
        if name in self._deleting:
            raise AgentError(T("being_deleted", name=name))
        queue = self._queues.setdefault(name, _Queue())
        if queue.running:
            if pending.test:
                raise AgentError(T("busy_dry_run", name=name))
            for waiting in queue.pending:
                if (
                    pending.kind == "message"
                    and waiting.kind == "message"
                    and waiting.asking is not None
                    and pending.asking is not None
                    and (waiting.asking.bot, waiting.asking.chat)
                    == (pending.asking.bot, pending.asking.chat)
                ):
                    waiting.inputs.extend(pending.inputs)
                    waiting.dropped += _trim_waiting(waiting.inputs)
                    waiting.telegram.extend(pending.telegram)
                    waiting.asking = pending.asking
                    waiting.reply_hint = pending.reply_hint
                    return "collapsed"
                if pending.messenger and waiting.messenger:
                    # The waiting run takes the whole inbox when it starts.
                    return "collapsed"
                if pending.kind != "message" and waiting.kind != "message" and not pending.keep:
                    return "collapsed"
            if len(queue.pending) >= MAX_WAITING_RUNS:
                logger.warning(
                    "agents: %r has %d runs waiting; one more was refused", name, len(queue.pending)
                )
                return "full"
            queue.pending.append(pending)
            return "queued"
        queue.running = True
        queue.current = pending
        queue.task = asyncio.create_task(self._drain(name, pending), name=f"agent-{name}")
        return "started"

    async def _drain(self, name: str, first: _Pending) -> None:
        queue = self._queues[name]
        current: _Pending | None = first
        try:
            while current is not None:
                queue.current = current
                agent = self.store.get(name)
                if agent is not None and (agent.enabled or current.kind not in AUTOMATIC):
                    outcome = await self._execute(name, current)
                    if outcome is not None and current.done is not None and not current.done.done():
                        current.done.set_result(outcome)
                else:
                    # Switched off while it waited: an automatic run is
                    # dropped, checked again right before it would start.
                    logger.info(
                        "agents: %r is off; a waiting %s run was dropped", name, current.kind
                    )
                    # A restart must not queue it again.
                    self._drop_order(current)
                    self._refuse_message(
                        current, T.later("msg_off", name=name), T.later("chat_off", name=name)
                    )
                queue.current = None
                if current.more_waiting:
                    await self._answer_waiting(name)
                current = await self._next(name, queue)
        finally:
            self._end_queue(name, queue)

    def _end_queue(self, name: str, queue: _Queue) -> None:
        """Nothing runs or waits in ``queue`` any more. Stopped early (hub
        stopping, agent deleted), it leaves no dry-run caller waiting."""
        for left in queue.held():
            if left.done is not None and not left.done.done():
                left.done.set_exception(AgentError(f"agent {name!r} stopped before the run"))
        queue.running = False
        queue.current = None
        queue.task = None
        queue.pending.clear()

    async def _next(self, name: str, queue: _Queue) -> _Pending | None:
        """The run after this one. The orders waiting only in the journal
        take the free slots, before and after it leaves the queue (#1260)."""
        await self._resume_orders(name)
        current = queue.current = queue.pending.pop(0) if queue.pending else None
        if current is not None:
            await self._resume_orders(name)
        return current

    async def run_now(self, name: str) -> TriggerState:
        self._require_model(name)
        return await self.trigger(name, _Pending(kind="manual", detail="started by hand"))

    async def test(self, name: str, message: str | None = None) -> TestOutcome:
        """One dry run: its Telegram messages are kept for the caller."""
        self._require_model(name)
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
                names = ", ".join("@" + a for a in agents)
                raise MessageRefusedError(
                    T.later("msg_name_one", names=names),
                    answer=T.later("chat_name_one", names=names),
                )
            name = chosen[0]
        agent = self.store.get(name)
        if agent is None:
            raise MessageRefusedError(T.later("msg_no_agent", name=name))
        sender = message.sender_label
        asking = AskingChat(bot=message.bot, chat=message.chat_ref, message_id=message.message_id)
        pending = _Pending(
            kind="message",
            detail=f"Telegram {message.bot}/{message.chat_ref}",
            inputs=[UntrustedInput(f"telegram message from {sender}", message.text or "(no text)")],
            asking=asking,
            telegram=[message],
            reply_hint=(
                f"Someone wrote to you in Telegram. Answer with telegram_reply(bot="
                f"{message.bot!r}, chat={message.chat_ref!r}, reply_to_message_id="
                f"{message.message_id}, text=...)."
            ),
        )
        day = _day(self._clock(), self._zone(agent))
        if agent.enabled and self.journal.runs_on(name, day) >= agent.limits.max_runs_per_day:
            self._skip(agent, pending, day)
            raise MessageRefusedError(
                self._limit_reached(agent), answer=T.later("chat_limit", name=name)
            )
        state = await self.trigger(name, pending)
        if state == "disabled":
            raise MessageRefusedError(
                T.later("msg_off", name=name), answer=T.later("chat_off", name=name)
            )
        if state == "full":
            raise MessageRefusedError(
                T.later("msg_full", name=name), answer=T.later("chat_full", name=name)
            )
        return f"agent {name!r}: run {state}"

    def exists(self, name: str) -> bool:
        return self.store.get(name) is not None

    def _limit_reached(self, agent: AgentDefinition) -> Text:
        return T.later("msg_limit", name=agent.name, count=agent.limits.max_runs_per_day)

    def _refuse_message(self, pending: _Pending, reason: Text, answer: Text) -> None:
        """The Telegram messages ``pending`` waited with get no answer from
        the agent: the owner reads ``reason``, who wrote is told ``answer``."""
        if self.message_refused is None:
            return
        for message in pending.telegram:
            self.message_refused(message, reason, answer)

    def _skip(self, agent: AgentDefinition, pending: _Pending, day: str) -> RunRecord:
        """Journal a run past the daily limit, and tell the owner once a day
        (issue #1387: it used to end without a word)."""
        run_id = self.journal.record_skipped(
            agent.name,
            pending.kind,
            pending.detail,
            f"skipped: the agent already ran {agent.limits.max_runs_per_day} times today "
            "(limits.max_runs_per_day; dry runs count too)",
            day=day,
            test=pending.test,
            order=pending.order,
        )
        pending.order = None
        if (
            not pending.test
            and agent.reports_to.dashboard
            and self._notify is not None
            and self._skips_told.get(agent.name) != day
        ):
            self._skips_told[agent.name] = day
            try:
                self._notify(T.later("skip_title", name=agent.name), self._limit_reached(agent))
            except Exception:  # noqa: BLE001
                logger.exception("agents: could not post a notification")
        record = self.journal.run(run_id)
        assert record is not None
        return record

    async def on_automation(
        self, agent: str, automation: str, text: str, *, delivery: str = ""
    ) -> TriggerState:
        """An automation's ``agent`` action (issue #1103): start a run of
        ``agent`` with ``text`` as its untrusted input.

        Returns whether the agent took the order: ``started`` or ``queued``
        (it runs with this text), ``disabled`` (the agent is switched off)
        or ``full`` (too many runs wait already; the automation tries again
        later). The order is never collapsed into another waiting run, and a
        taken one is kept in the journal until its run starts, so a restart
        before that queues it again (#1189). ``delivery`` is the automation's
        durable id for this order: one taken before, whose confirmation a stop
        cut off, is answered ``queued`` and starts nothing more (#1260).

        Raises:
            LookupError: there is no agent of that name.
        """
        if self.journal.is_taken(delivery):
            logger.info("agents: %r took %s before; not started again", agent, delivery)
            return "queued"
        try:
            self.store.require(agent)
        except AgentNotFound as exc:
            raise LookupError(str(exc)) from exc
        text = text[:MAX_EVENT_CHARS]
        # On disk before the automation counts it as taken (#1189): a
        # restart before its run starts queues it again.
        order = self.journal.add_order(agent, automation, text, delivery)
        if order is None:
            return "queued"
        state: TriggerState | None = None
        try:
            state = await self.trigger(agent, _automation_pending(automation, text, order))
        finally:
            if state not in ("started", "queued"):
                self.journal.drop_order(order)
        return state

    async def forget_deliveries(self, keep: Collection[str]) -> int:
        """Drop the old receipts of automations' orders, except for those the
        automations' outbox can still send again (``keep``)."""
        return await asyncio.to_thread(self.journal.forget_deliveries, keep)

    def _drop_order(self, pending: _Pending) -> None:
        """``pending`` never runs: a restart does not queue its order again."""
        if pending.order is not None:
            self.journal.drop_order(pending.order)
            pending.order = None

    def on_event(self, envelope: Envelope) -> None:
        """The bus subscriber: start agents whose event trigger matches."""
        event = envelope.event
        if event.startswith(LOOP_GUARD_PREFIX) or event in NEVER_TRIGGERS:
            return
        if event == "message.sent" and isinstance(envelope.data, dict):
            self._on_messenger_message(envelope.data)
        data_vault = envelope.data.get("vault") if isinstance(envelope.data, dict) else None
        if envelope.vault is None and data_vault:
            # A memory's event that does not say so in its envelope cannot
            # be kept to the agent given that memory: it reaches none (#1090).
            logger.warning("agents: %s names a memory only in its data; not handed on", event)
            return
        caused_by = self.causing_agents(envelope)
        for agent in self.store.list():
            if not agent.enabled:
                continue
            # What an agent's own run caused (its memory writes, its stash,
            # its messages, its failure finding, the indexing of its notes)
            # never starts it again; anything else does, also during a run
            # (it then waits once).
            if agent.name in caused_by:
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

    def _on_messenger_message(self, data: dict[str, Any]) -> None:
        """A message to an agent's handle starts a run (#1086).

        Not a broadcast (an agent answers what was written to it), and
        never a message from another agent, so agents cannot keep each
        other running."""
        name = agent_of_handle(str(data.get("recipient") or ""))
        if name is None or self._handles is None or self._handles.identity(name) is None:
            return
        agent = self.store.get(name)
        if agent is None or not agent.tools.messenger or data.get("type") == "broadcast":
            return
        sender = str(data.get("from") or "")
        other = agent_of_handle(sender)
        if other is not None and self._handles.identity(other) is not None:
            logger.info("agents: %r got a message from agent %r; it starts no run", name, other)
            return
        pending = _Pending(kind="message", detail=f"messenger, from {sender}", messenger=True)
        with contextlib.suppress(RuntimeError):
            asyncio.get_running_loop().create_task(self.trigger(name, pending))

    def causing_agents(self, envelope: Envelope) -> set[str]:
        """The agents whose runs caused ``envelope``.

        Events are published while the tool call that caused them runs, so
        the call's access token names the run; a memory change also names
        it as its actor; an event produced later from such changes (the
        index caught up with them) names their ``actors``; a failure
        finding names the agent.
        """
        found: set[str] = set()
        token = None
        with contextlib.suppress(Exception):
            token = get_access_token()
        if token is not None:
            for profile in list(self._mounted):
                run = self.runs.get(profile)
                if run is not None and run.token_id == token.client_id:
                    found.add(run.agent.name)
        data = envelope.data if isinstance(envelope.data, dict) else {}
        actors = [data.get("actor")]
        if isinstance(data.get("actors"), list):
            actors += data["actors"]
        for actor in actors:
            if isinstance(actor, str) and actor.startswith(RUN_TOKEN_PREFIX):
                found.add(actor[len(RUN_TOKEN_PREFIX) :])
        if envelope.event == "doctor.finding" and isinstance(data.get("agent"), str):
            found.add(data["agent"])
        if envelope.event.startswith("message.") and isinstance(data.get("from"), str):
            sender = agent_of_handle(data["from"])
            if sender is not None:
                found.add(sender)
        return found

    # ----------------------------------------------------------- schedule

    def _count_from_now(self, name: str) -> None:
        """The schedule of ``name`` counts from now on (issue #1388): what
        would have been due while it was off, or by a schedule it did not
        have yet, was not missed. Only a hub that was down makes up for a
        run."""
        self.journal.set_last_fired(name, self._clock())

    def _counts_from(self, agent: AgentDefinition) -> datetime:
        """When ``agent``'s schedule last fired (or was made to
        :meth:`_count_from_now`), else its creation."""
        last = self.journal.last_fired(agent.name)
        return last or datetime.fromisoformat(agent.created_at.replace("Z", "+00:00"))

    def _due(self, agent: AgentDefinition, now: datetime) -> str | None:
        """The schedule that is due for ``agent`` now, if any.

        Catch-up rule: measured from :meth:`_counts_from`, so slots missed
        while the hub was down fire **once**, at the next look — never once
        per missed slot.
        """
        last = self._counts_from(agent)
        tz = self._zone(agent)
        for expression in agent.triggers.schedule:
            moment = CronSchedule.parse(expression).next_after(last, tz)
            if moment is not None and moment <= now:
                return expression
        return None

    async def tick(self) -> list[str]:
        """One scheduler pass: keep the messenger handles live, start every
        agent whose schedule is due, and answer messenger mail that is still
        waiting once its agent may run again (#1147)."""
        await self._keep_handles()
        await self._resume_orders()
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
        for agent in self.store.list():
            if self._may_answer_waiting(agent, now):
                await self._answer_waiting(agent.name)
        return started

    def _may_answer_waiting(self, agent: AgentDefinition, now: datetime) -> bool:
        """Whether the scheduler should look for messenger mail ``agent`` left
        waiting: a message that came while it had used up its runs for the
        day, or while its queue was full, starts no run of its own again.

        Only for an agent that is idle (a waiting run takes the whole inbox
        anyway), under its daily cap (else every pass would journal one
        more skipped run) and able to run."""
        if not agent.enabled or not agent.tools.messenger or self._handles is None:
            return False
        queue = self._queues.get(agent.name)
        if queue is not None and (queue.running or queue.pending):
            return False
        day = _day(now, self._zone(agent))
        if self.journal.runs_on(agent.name, day) >= agent.limits.max_runs_per_day:
            return False
        return self._profile_problem(agent) is None

    async def _schedule_loop(self) -> None:
        while True:
            try:
                await self.tick()
            except Exception:  # noqa: BLE001 - the timer never stops
                logger.exception("agents: scheduler pass failed")
            await asyncio.sleep(SCHEDULER_TICK_SECONDS)

    # ---------------------------------------------------------------- runs

    async def _execute(self, name: str, pending: _Pending) -> TestOutcome | None:
        agent = self.store.require(name)
        tz = self._zone(agent)
        day = _day(self._clock(), tz)
        # A dry run costs what a run costs (its steps and its model), so it
        # counts against the same daily cap (#1090).
        if self.journal.runs_on(name, day) >= agent.limits.max_runs_per_day:
            skipped = self._skip(agent, pending, day)
            self._refuse_message(
                pending, self._limit_reached(agent), T.later("chat_limit", name=name)
            )
            return TestOutcome(run=skipped, messages=[])
        # An agent that cannot run leaves its messenger mail where it is.
        runnable = self._profile_problem(agent) is None
        waiting: list[Taken] = []
        if runnable and pending.messenger:
            waiting = await self._waiting_messages(name)
            if not waiting:
                # Another run took them already (they arrived during it).
                logger.info("agents: %r has no messenger message left; no run", name)
                return None
        run_id = self.journal.start_run(
            name, pending.kind, pending.detail, day=day, test=pending.test, order=pending.order
        )
        pending.order = None
        # Acknowledged only now that the run is journaled (#1145): a stop
        # before this leaves them in the inbox, and the run keeps every
        # message it could acknowledge.
        if waiting and not await self._take_messages(name, pending, waiting):
            self.journal.finish_run(
                run_id,
                outcome="failed",
                detail="palaia could not take the messenger messages from the inbox; they "
                "wait there for the next run",
                duration=0.0,
            )
            record = self.journal.run(run_id)
            assert record is not None
            self._after_run(agent, record)
            return TestOutcome(run=record, messages=[])
        profile = agent_profile_path(name)
        context = RunContext(
            agent=agent,
            run_id=run_id,
            day=day,
            test=pending.test,
            asking=pending.asking,
            messenger_messages=dict(pending.messages),
        )
        self.runs.begin(profile, context)
        started = time.monotonic()
        outcome: RunOutcome = "failed"
        detail = ""
        cost_before: float | None = None
        # Everything after begin() is inside the block that always ends the
        # run: whatever fails here, the agent is never left marked running.
        try:
            self._emit("agent.run.started", {"agent": name, "run": run_id, "trigger": pending.kind})
            cost_before = self._spent(name)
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
            spent_after = self._spent(name)
            cost = (
                max(0.0, spent_after - cost_before)
                if cost_before is not None and spent_after is not None
                else 0.0
            )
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

    async def _waiting_messages(self, name: str) -> list[Taken]:
        """What waits in the agent's messenger inbox now (not taken yet)."""
        if self._handles is None:
            return []
        try:
            return await self._handles.peek(name)
        except Exception:  # noqa: BLE001 - the messages stay in the inbox for the next run
            logger.exception("agents: could not read the messenger inbox of %r", name)
            return []

    async def _take_messages(self, name: str, pending: _Pending, waiting: list[Taken]) -> bool:
        """Acknowledge the oldest of ``waiting`` that fit into one run and
        hand ``pending`` the messages that are acknowledged now; whether
        there is any. The others stay in the inbox for the next run: a
        message is acknowledged only when a run takes it."""
        assert self._handles is not None
        fitting = _fitting(waiting)
        done = await self._handles.acknowledge(name, [item.id for item in fitting])
        taken = [item for item in fitting if item.id in done]
        if not taken:
            return False
        pending.more_waiting = len(waiting) - len(fitting)
        pending.inputs = [_messenger_input(item) for item in taken]
        pending.messages = {item.id: item.sender for item in taken}
        newest = taken[-1]
        pending.reply_hint = (
            "Someone wrote to you in palaia's messenger. Answer with messenger_send(to="
            f"{newest.sender!r}, reply_to={newest.id!r}, subject=..., body=...), and the "
            "same way to each message below you answer, with its own id and its writer; "
            "an answer goes only to who wrote the message it answers."
        )
        return True

    def _spent(self, name: str) -> float | None:
        """This month's API spending of ``name``; ``None`` when its spending
        journal cannot be read (the run still ends and is journaled)."""
        try:
            return agent_ledger_usage(self._agents_home, name).cost_usd
        except Exception:  # noqa: BLE001 - a damaged journal must not stop a run's end
            logger.exception("agents: could not read the spending journal of %r", name)
            return None

    async def _pipeline(
        self, agent: AgentDefinition, pending: _Pending, context: RunContext
    ) -> tuple[RunOutcome, str]:
        problem = self._profile_problem(agent)
        if problem:
            return "failed", problem
        model: ModelSettings | None = None
        if agent.mode == "model":
            hub = self._current_hub_model()
            model = agent.model if agent.model is not None else hub
            problem = endpoint_problem(agent.model, hub) or turns_problem(agent, model)
            if problem:
                return "failed", problem
        inputs = list(pending.inputs)
        deadline = time.monotonic() + agent.limits.max_run_seconds
        if agent.steps:
            self.journal.mark_step_data(agent.name)
        outputs = await run_steps(
            agent,
            self._jobs,
            deadline=deadline,
            run=f"{agent.name}-{context.run_id}",
            routes=self._routes,
        )
        if agent.mode == "script_only":
            # No model: the steps are the work; the last one's words are
            # what the journal keeps (#1090).
            said = outputs[-1][1].strip() if outputs else ""
            return "ok", said[-1000:]
        assert model is not None
        for step_name, output in outputs:
            inputs.append(UntrustedInput(f"script step {step_name}", output))
        hint = pending.reply_hint
        if pending.dropped:
            hint = (
                f"{pending.dropped} earlier message(s) from this chat arrived while you were "
                "busy and were left out; only the newest are below. " + hint
            ).strip()
        if pending.more_waiting:
            hint = (
                f"{pending.more_waiting} more message(s) wait in your messenger inbox; your "
                "next run takes them, so answer only the ones below. " + hint
            ).strip()
        trigger = RunTrigger(
            kind=pending.kind, detail=pending.detail, inputs=inputs, reply_hint=hint
        )
        prompt = build_prompt(agent, trigger, dry_run=pending.test)
        profile = agent_profile_path(agent.name)
        # Checked again right before the token is made: the steps took time.
        problem = self._profile_problem(agent)
        if problem:
            return "failed", problem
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
            # The runner is built for the model checked above, not for what
            # Settings › Model says by now (#1090).
            result = await self._runner_factory(agent, model).run(request)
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

    def _model_missing(self, agent: AgentDefinition) -> bool:
        """Whether ``agent`` needs a model and none is chosen (issue #1377)."""
        if agent.mode == "script_only" or agent.model is not None:
            return False
        hub = self._current_hub_model()
        return hub is not None and hub.choice == "none"

    def _require_model(self, name: str) -> None:
        """Said to the person who starts a run, not only in its journal."""
        if self._model_missing(self.store.require(name)):
            raise AgentError(T("no_model", name=name))

    def _current_hub_model(self) -> Any:
        if self._hub_model is None:
            return None
        try:
            return self._hub_model()
        except Exception:  # noqa: BLE001 - no settings: judged as none
            return None

    def _keeps_failing(self, name: str) -> bool:
        """Whether the agent's last :data:`FAILURES_FOR_FINDING` runs all
        failed, as its journal has it (so a restart does not forget it)."""
        recent = self.journal.recent_outcomes(name, FAILURES_FOR_FINDING)
        return len(recent) == FAILURES_FOR_FINDING and all(o != "ok" for o in recent)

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
        if self._keeps_failing(agent.name):
            detail = (
                f"agent {agent.name!r} failed {FAILURES_FOR_FINDING} runs in a row; "
                f"the last: {record.detail[:200]}"
            )
            self._emit(
                "doctor.finding",
                {
                    "code": "agent.failing",
                    "severity": "warning",
                    "agent": agent.name,
                    "detail": detail,
                    "message": detail,  # its name in release candidates
                },
            )

    # -------------------------------------------------------------- journal

    def runs_of(self, name: str, *, limit: int = 50, before: int | None = None) -> list[RunRecord]:
        self.store.require(name)
        return self.journal.runs(name, limit=limit, before=before)


def _automation_pending(automation: str, text: str, order: int) -> _Pending:
    """The run an automation's order asks for: never folded into another."""
    return _Pending(
        kind="event",
        detail=f"automation {automation}",
        inputs=[UntrustedInput(f"automation {automation}", text)],
        keep=True,
        order=order,
    )


def _messenger_input(item: Taken) -> UntrustedInput:
    """One taken message as untrusted input: the source names only the
    envelope and its writer (it is cut short); the subject travels with the
    body, whole (#1148: a message without a body is all subject). The
    message is never cut (#1269): the run acknowledged it when it took it,
    and the messenger's caps keep it within one run."""
    text = f"subject: {item.subject}\n\n{item.body or '(no text)'}"
    if item.refs:
        text += "\nrefs: " + ", ".join(item.refs)
    return UntrustedInput(
        f"messenger message {item.id} from {item.sender} ({item.type})", text, whole=True
    )


def _fitting(waiting: list[Taken]) -> list[Taken]:
    """The oldest of ``waiting`` that fit into one run's caps, in order; at
    least the oldest one, whatever its size."""
    fitting: list[Taken] = []
    size = 0
    for item in waiting:
        length = len(_messenger_input(item).text)
        if fitting and (len(fitting) >= MAX_WAITING_MESSAGES or size + length > MAX_WAITING_CHARS):
            break
        fitting.append(item)
        size += length
    return fitting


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
