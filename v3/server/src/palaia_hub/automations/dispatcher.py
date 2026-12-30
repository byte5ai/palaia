"""The automation dispatcher: matches events, evaluates conditions, renders
templates, and executes one of the three action kinds (SPEC-307).

Same split as :class:`palaia_hub.hooks.delivery.HookDispatcher`:
:meth:`on_event` is the cheap, synchronous bus subscriber that only ever
enqueues a durable row (:mod:`.outbox`); :meth:`deliver_due` is the worker
loop that actually performs the action. An event is never lost in flight —
by the time ``on_event`` returns, every delivery it owes exists as a
committed SQLite row.

:meth:`test_fire` is deliverable #4's test-fire button: it builds one
synthetic :class:`~palaia_hub.events.schema.Envelope`, runs it through
*exactly* the same match/condition/render/execute code every real event
goes through — this is what "runs the real pipeline" means — but is scoped
to one automation (a test click must not also fire every other automation
subscribed to the same trigger event) and resolves synchronously rather
than going through the pending queue, so the caller gets an answer in one
request.
"""

from __future__ import annotations

import asyncio
import contextvars
import logging
import time
import uuid
from collections.abc import Callable, Collection
from datetime import UTC, datetime
from typing import Any, Protocol

from ..events.schema import Envelope, HubEventHook
from ..gateway.vault_protocol import VaultServiceError
from ..gateway.wiring import EngineVaultService
from ..messenger.models import MessengerError
from ..notifications.store import NotificationStore
from ..stash.models import StashError
from ..stash.service import StashService
from ..targets.framing import Forward, new_marker
from ..targets.service import TargetService
from ..vault import VaultNotFoundError, VaultRegistry
from ..vault.models import Attribution
from . import conditions
from .models import (
    Action,
    AgentAction,
    AutomationInfo,
    AutomationRecord,
    MemoryWriteAction,
    MessengerAction,
    NotificationAction,
    StashSetAction,
    TargetAction,
)
from .outbox import AutomationOutbox, DeliveryRow, PendingDelivery
from .store import LOOP_GUARD_PREFIX, AutomationStore
from .templates import render

logger = logging.getLogger("palaia_hub.automations.dispatcher")

#: Deliverable #4 acceptance: "delivery failures retry per SPEC-201's
#: policy" — reusing the exact same constants and backoff formula as
#: :mod:`palaia_hub.hooks.delivery`.
DEFAULT_MAX_ATTEMPTS = 5
_BASE_BACKOFF_SECONDS = 2.0
_MAX_BACKOFF_SECONDS = 300.0
#: The longest wait a target's ``Retry-After`` may put before the next
#: attempt of a delivery (issue #1165). Longer than the in-memory retries'
#: bound: the outbox keeps the delivery on disk, so it can wait an hour.
_MAX_RETRY_AFTER_SECONDS = 3600.0

#: ``(event_name, data)`` — the same narrow shape
#: :data:`palaia_hub.events.schema.HubEventHook` uses, so wiring this into
#: the public bus (``palaia_hub.events.bus.publish_from_hook``) is a
#: one-line call in ``palaia_hub.app``, same as the curator/index/stash.
Emit = Callable[[str, dict[str, Any]], None]

#: The automations whose action is executing right now, on this task
#: (issue #338): the one acting last, after the ones whose actions led to
#: the event it answers. The events an action causes — the
#: ``memory.entry.created`` of its own ``memory_write``, the ``stash.set`` of
#: its own ``stash_set`` — are published synchronously, on the same task,
#: before the action returns, so :meth:`AutomationDispatcher.on_event` sees
#: this chain and does not enqueue anything for them: an automation's output
#: never becomes any automation's input, whatever its trigger says.
_ACTING: contextvars.ContextVar[tuple[str, ...]] = contextvars.ContextVar(
    "palaia_automation_acting", default=()
)

#: The one exception: a report that an automation's action failed. Another
#: automation may answer it (the documented failure notification for a
#: target call, docs/targets.md §8) — but never one already in the chain
#: that led to the failure, so automations that answer each other's
#: failures stop after each has acted once, and a test fire notifies no one.
REPORTED_TO_OTHER_AUTOMATIONS = frozenset({"target.failed"})

#: The hub's own heartbeat is not something an automation means when it says
#: "every event": a ``"*"`` trigger skips ``health`` (it fires every 15 s and
#: describes nothing that happened). Naming ``health`` as the trigger still
#: works for the rare automation that really wants a heartbeat.
HEARTBEAT_EVENT = "health"

#: A ceiling per automation on top of the loop guards: more fires than this
#: within a minute means something is feeding it faster than any workflow a
#: person set up, so the rest of that minute is dropped with one warning
#: rather than filling the outbox (issues #338/#339).
MAX_FIRES_PER_MINUTE = 60

#: A delivery whose automation is *disabled* is not dead, merely waiting
#: (issue #367): it is looked at again after this long, and delivered the
#: moment the automation is enabled again.
DISABLED_RECHECK_SECONDS = 60.0

#: ...unless the automation stays disabled for this long — then the queued
#: delivery is stale enough to dead-letter rather than keep forever.
DISABLED_DEAD_LETTER_SECONDS = 7 * 24 * 3600.0

#: An ``agent`` order the agent could not take (too many runs waiting) is
#: handed over again after this long, without counting an attempt...
AGENT_BUSY_RECHECK_SECONDS = 60.0
#: ...until it has waited this long.
AGENT_BUSY_DEAD_LETTER_SECONDS = 24 * 3600.0


class ActionError(RuntimeError):
    """A rendered action could not be executed. Always a plain-language
    message — never a bare exception repr."""


class RetryLaterActionError(ActionError):
    """An action that may be tried again, not before ``retry_after``
    seconds when the receiver said so (a target's ``Retry-After``, issue
    #1165)."""

    def __init__(self, message: str, *, retry_after: float | None = None) -> None:
        super().__init__(message)
        self.retry_after = retry_after


class PermanentActionError(ActionError):
    """An action no retry can fix (issue #1103): a target that refused the
    credential, an hourly limit reached, a call that may have arrived at a
    service that would act twice on a retry."""


class ActionDeferred(ActionError):
    """The action's receiver cannot take it right now, through no fault of
    the action (an agent with a full queue): it is handed over again later
    and the wait counts no attempt."""


#: Failures that no retry can fix (issue #366): a stash value over its
#: limit, an invalid namespace or key. Retrying them five times over half a
#: minute only delays the honest answer. Issue #1103 adds the actions that
#: say so themselves.
_PERMANENT_FAILURES: tuple[type[Exception], ...] = (StashError, PermanentActionError)


class AgentStarter(Protocol):
    """What an ``agent`` action needs of the agent service (SPEC-704)."""

    async def on_automation(
        self, agent: str, automation: str, text: str, *, delivery: str = ""
    ) -> str:
        """``started`` or ``queued`` once the agent took the order;
        ``disabled`` or ``full`` when it did not. ``delivery`` is the same
        for every attempt at one order, so it is taken once (#1260)."""
        ...

    def causing_agents(self, envelope: Envelope) -> set[str]:
        """The agents whose own runs caused ``envelope``."""
        ...

    async def forget_deliveries(self, keep: Collection[str]) -> int: ...


class OwnerMessenger(Protocol):
    """What a ``messenger`` action needs of the messenger (SPEC-403)."""

    async def send_as_owner(
        self,
        *,
        message_type: Any,
        to: str,
        subject: str,
        body: str = "",
        urgency: Any = "normal",
        expects_reply: bool = False,
        delivery: str = "",
    ) -> Any:
        """``delivery`` is the same for every attempt at one message, so it
        is stored once, a broadcast's copies together."""
        ...

    async def forget_deliveries(self, keep: Collection[str]) -> int: ...


def _age_seconds(created_at: str) -> float:
    """Seconds since an outbox row's ISO ``created_at``; 0 when unparsable."""
    try:
        created = datetime.fromisoformat(created_at.replace("Z", "+00:00"))
    except ValueError:
        return 0.0
    return max(0.0, (datetime.now(UTC) - created).total_seconds())


def _backoff_seconds(attempt: int) -> float:
    delay = _BASE_BACKOFF_SECONDS * float(2 ** (attempt - 1))
    return min(delay, _MAX_BACKOFF_SECONDS)


def _matches_trigger(trigger_event: str, envelope: Envelope) -> bool:
    if envelope.event.startswith(LOOP_GUARD_PREFIX):
        # Dispatcher-level loop guard (belt-and-suspenders with the
        # create-time refusal in .store): even a "*" trigger never fires on
        # an automation.* event.
        return False
    if trigger_event == envelope.event:
        return True
    return trigger_event == "*" and envelope.event != HEARTBEAT_EVENT


def _delivery_id(automation_id: str, event_id: str) -> str:
    """One delivery's id: the same on every attempt, also after a restart."""
    return f"palaia-automation-{automation_id}-{event_id}"


def _target_source(event: object, automation_name: str) -> str:
    """How a target is told where the content comes from."""
    return f"the palaia event {event!r} (automation {automation_name!r})"


def render_action(
    action: Action, envelope: Envelope, *, automation_id: str = "", automation_name: str = ""
) -> dict[str, Any]:
    """Render ``action``'s templates against ``envelope`` into a plain dict
    the dispatcher can persist and later execute without needing the
    original envelope again."""
    if isinstance(action, TargetAction):
        return {
            "target": action.target,
            "text": render(action.text_template, envelope),
            "event": envelope.event,
            "max_calls_per_hour": action.max_calls_per_hour,
            # The same on every retry of this delivery, so a target that
            # recognises retries acts once (issue #1103).
            "call_id": _delivery_id(automation_id, envelope.id),
            # The label's marker, drawn once, and its source, with the name
            # the automation has now: every retry sends the same body under
            # the same ``Idempotency-Key`` (issues #1164, #1260).
            "marker": new_marker(),
            "source": _target_source(envelope.event, automation_name),
        }
    if isinstance(action, AgentAction):
        return {
            "agent": action.agent,
            "text": render(action.text_template, envelope),
            "event": envelope.event,
        }
    if isinstance(action, MessengerAction):
        return {
            "to": action.to,
            "message_type": action.message_type,
            "urgency": action.urgency,
            "subject": render(action.subject_template, envelope),
            "body": render(action.body_template, envelope),
        }
    if isinstance(action, MemoryWriteAction):
        return {
            "vault": action.vault,
            "what_it_concerns": render(action.what_it_concerns_template, envelope),
            "why_keep": render(action.why_keep_template, envelope),
            "content": render(action.content_template, envelope),
            "source": render(action.source_template, envelope) if action.source_template else None,
        }
    if isinstance(action, StashSetAction):
        return {
            "namespace": action.namespace,
            "key": render(action.key_template, envelope),
            "value": render(action.value_template, envelope),
        }
    if isinstance(action, NotificationAction):
        return {
            "title": render(action.title_template, envelope),
            "body": render(action.body_template, envelope),
        }
    raise ActionError(f"unknown action kind {action.kind!r}")  # pragma: no cover - closed union


class AutomationDispatcher:
    """Turns matching events into durable rows, then executes them."""

    def __init__(
        self,
        store: AutomationStore,
        outbox: AutomationOutbox,
        *,
        vault_registry: VaultRegistry | None = None,
        stash_service: StashService | None = None,
        notification_store: NotificationStore | None = None,
        targets: TargetService | None = None,
        agents: AgentStarter | None = None,
        messenger: OwnerMessenger | None = None,
        emit: Emit | None = None,
        on_captured: HubEventHook | None = None,
        max_attempts: int = DEFAULT_MAX_ATTEMPTS,
    ) -> None:
        self._store = store
        self._targets = targets
        #: SPEC-704's agent service; set by the hub after it is built.
        self.agents = agents
        self._messenger = messenger
        self._outbox = outbox
        self._vault_registry = vault_registry
        self._stash_service = stash_service
        self._notification_store = notification_store
        self._emit = emit
        #: Publishes the ``inbox.captured`` of a note this dispatcher saves.
        self._on_captured = on_captured
        self._max_attempts = max_attempts
        self._throttle_warned_at: dict[str, float] = {}

    # -------------------------------------------------------- event -> outbox

    def on_event(self, envelope: Envelope) -> None:
        """The in-process bus subscriber (see ``palaia_hub.app``)."""
        if envelope.event.startswith(LOOP_GUARD_PREFIX):
            return
        acting = _ACTING.get()
        if acting and (
            envelope.event not in REPORTED_TO_OTHER_AUTOMATIONS or envelope.data.get("test")
        ):
            # Caused by an automation's own action (see _ACTING): a
            # memory_write's memory.entry.created, a stash_set's stash.set.
            logger.debug(
                "event %r was caused by automation %s; no automation fires on it",
                envelope.event,
                acting[-1],
            )
            return
        # Issue #396: matches are collected and queued in one transaction —
        # the bus calls this synchronously on the event loop, so every
        # commit here is a stall for whoever published.
        pending: list[PendingDelivery] = []
        for automation in self._store.list_info():
            if not automation.enabled:
                continue
            if automation.id in acting:
                # Its own action led here: answering would be a loop.
                continue
            if not _matches_trigger(automation.trigger_event, envelope):
                continue
            if not conditions.evaluate(automation.condition, envelope):
                continue
            if self._starts_its_cause(automation, envelope):
                continue
            if self._throttled(automation.id):
                continue
            try:
                rendered = render_action(
                    automation.action,
                    envelope,
                    automation_id=automation.id,
                    automation_name=automation.name,
                )
            except Exception:  # noqa: BLE001 - a bad template must not break the publish
                logger.exception(
                    "automation %s failed to render its action for event %r",
                    automation.id,
                    envelope.event,
                )
                continue
            pending.append(
                PendingDelivery(
                    automation_id=automation.id,
                    event_id=envelope.id,
                    event_name=envelope.event,
                    action_kind=automation.action.kind,
                    rendered_action=rendered,
                    caused_by=acting,
                )
            )
        self._outbox.enqueue_many(pending)

    def _starts_its_cause(self, automation: AutomationInfo, envelope: Envelope) -> bool:
        """Whether the action starts the very agent whose run caused
        ``envelope``: a note the agent saves would start it again and again.
        The same rule holds for an agent's own event triggers."""
        action = automation.action
        if self.agents is None or not isinstance(action, AgentAction):
            return False
        if action.agent not in self.agents.causing_agents(envelope):
            return False
        logger.debug(
            "event %r was caused by agent %s; automation %s does not start it again",
            envelope.event,
            action.agent,
            automation.id,
        )
        return True

    def _throttled(self, automation_id: str) -> bool:
        """True when ``automation_id`` already fired its minute's worth."""
        recent = self._outbox.count_recent(automation_id, window_seconds=60.0)
        if recent < MAX_FIRES_PER_MINUTE:
            return False
        now = time.monotonic()
        if now - self._throttle_warned_at.get(automation_id, -1e9) >= 60.0:
            self._throttle_warned_at[automation_id] = now
            logger.warning(
                "automation %s fired %d times within a minute; dropping further "
                "matches for now (limit %d/min). Fix: narrow its trigger or condition.",
                automation_id,
                recent,
                MAX_FIRES_PER_MINUTE,
            )
        return True

    # ------------------------------------------------------------- delivery

    async def deliver_due(self, *, limit: int = 20) -> int:
        rows = self._outbox.claim_due(limit=limit)
        for row in rows:
            await self._attempt(row)
        return len(rows)

    async def _attempt(self, row: DeliveryRow) -> None:
        interrupted = row.attempt_state in ("interrupted", "sending")
        if row.attempt_state == "sending":
            # One worker sends, so nothing sends this row now: its attempt
            # ended and the outcome could not be written (a full disk). It
            # may have arrived, like one a stop cut off.
            self._outbox.mark_interrupted(row.id)
        automation = self._store.get(row.automation_id)
        if automation is None:
            self._outbox.mark_dead(row.id, error="automation was removed")
            self._emit_event("automation.failed", row, error="automation was removed")
            return
        if not automation.enabled:
            # Disabled is not deleted (issue #367): the delivery waits, and
            # runs when the automation is switched back on — unless it has
            # been waiting so long that running it would be a surprise.
            if _age_seconds(row.created_at) > DISABLED_DEAD_LETTER_SECONDS:
                error = "automation stayed disabled for more than 7 days"
                self._outbox.mark_dead(row.id, error=error)
                self._emit_event("automation.failed", row, automation=automation, error=error)
            else:
                self._outbox.defer(
                    row.id,
                    delay_seconds=DISABLED_RECHECK_SECONDS,
                    note="automation is disabled; will run when it is enabled again",
                )
            return
        attempt = row.attempts + 1
        if interrupted and not self._may_resend(row):
            target = row.rendered_action.get("target", "?")
            error = (
                f"palaia stopped while it was handing this to the target {target!r}. The call "
                "may have arrived, and that kind of target would start a second run on a "
                "second call, so palaia did not send it again. Check the target's own runs."
            )
            self._outbox.mark_unclear(row.id, error=error)
            self._emit_event("automation.failed", row, automation=automation, error=error)
            return
        # Durable before anything is sent: a stop during the call leaves the
        # row marked, never looking untried (issue #1153).
        rendered = self._completed(row, automation)
        self._outbox.mark_sending(
            row.id, rendered_action=rendered if rendered != row.rendered_action else None
        )
        try:
            await self._execute_as(
                automation,
                row.action_kind,
                rendered,
                delivery=_delivery_id(row.automation_id, row.event_id),
                # An interrupted attempt was counted against the hourly limits.
                first_attempt=attempt == 1 and not interrupted,
                caused_by=row.caused_by,
            )
        except ActionDeferred as exc:
            if _age_seconds(row.created_at) > AGENT_BUSY_DEAD_LETTER_SECONDS:
                error = f"{exc} It was not taken within a day, so palaia gave up."
                self._outbox.mark_dead(row.id, error=error)
                self._emit_event("automation.failed", row, automation=automation, error=error)
            else:
                self._outbox.defer(row.id, delay_seconds=AGENT_BUSY_RECHECK_SECONDS, note=str(exc))
            return
        except _PERMANENT_FAILURES as exc:
            self._fail(row, attempt, automation, error=str(exc), permanent=True)
            return
        except RetryLaterActionError as exc:
            self._fail(row, attempt, automation, error=str(exc), retry_after=exc.retry_after)
            return
        except (ActionError, VaultServiceError, VaultNotFoundError) as exc:
            self._fail(row, attempt, automation, error=str(exc))
            return
        except Exception as exc:  # noqa: BLE001 - never let a delivery crash the worker
            self._fail(row, attempt, automation, error=f"unexpected error: {exc}")
            return
        self._outbox.mark_delivered(row.id)
        self._emit_event("automation.fired", row, automation=automation)

    @staticmethod
    def _completed(row: DeliveryRow, automation: AutomationRecord) -> dict[str, Any]:
        """``row``'s payload with what a row queued by an earlier version
        lacks (the label's marker, issue #1258; its source, issue #1260),
        made up once here and kept with the row before the attempt."""
        rendered = dict(row.rendered_action)
        if row.action_kind == "target":
            if not rendered.get("marker"):
                rendered["marker"] = new_marker()
            if not rendered.get("source"):
                rendered["source"] = _target_source(rendered.get("event", "?"), automation.name)
        return rendered

    def _may_resend(self, row: DeliveryRow) -> bool:
        """Whether ``row``'s action may be handed over again after an attempt
        that may have arrived: everything palaia does itself may, because its
        receiver keeps the delivery's id with what it stored and takes it
        once; a target only where its kind recognises a retry (issue #1153)."""
        if row.action_kind != "target" or self._targets is None:
            return True
        return self._targets.resend_safe(str(row.rendered_action.get("target", "")))

    def _fail(
        self,
        row: DeliveryRow,
        attempt: int,
        automation: AutomationRecord,
        *,
        error: str,
        permanent: bool = False,
        retry_after: float | None = None,
    ) -> None:
        if permanent or attempt >= self._max_attempts:
            logger.warning(
                "automation %s delivery dead-lettered after %d attempt(s): %s",
                row.automation_id,
                attempt,
                error,
            )
            self._outbox.mark_dead(row.id, error=error)
            self._emit_event("automation.failed", row, automation=automation, error=error)
        else:
            logger.info(
                "automation %s delivery failed (attempt %d), retrying: %s",
                row.automation_id,
                attempt,
                error,
            )
            # Not before the receiver's own wait, when it said one
            # (bounded), so the attempts are not used up while it waits.
            delay = max(
                _backoff_seconds(attempt), min(retry_after or 0.0, _MAX_RETRY_AFTER_SECONDS)
            )
            self._outbox.mark_retry(row.id, delay_seconds=delay, error=error)

    def _emit_event(
        self,
        event_name: str,
        row: DeliveryRow,
        *,
        automation: AutomationRecord | None = None,
        error: str | None = None,
    ) -> None:
        if self._emit is None:
            return
        data: dict[str, Any] = {
            "automation_id": row.automation_id,
            "name": automation.name if automation is not None else None,
            "action_kind": row.action_kind,
            "trigger_event": row.event_name,
        }
        if error is not None:
            data["error"] = error
        try:
            self._emit(event_name, data)
        except Exception:  # noqa: BLE001 - an event subscriber must not break delivery
            logger.exception("failed to emit %s for automation %s", event_name, row.automation_id)

    # ------------------------------------------------------------- execution

    async def _execute_as(
        self,
        automation: AutomationRecord,
        action_kind: str,
        rendered: dict[str, Any],
        *,
        delivery: str,
        first_attempt: bool = True,
        test: bool = False,
        caused_by: tuple[str, ...] = (),
    ) -> None:
        """Run the action with :data:`_ACTING` naming its automation after
        the chain that led to it, so the events it causes are recognised as
        that chain's own (issue #338)."""
        token = _ACTING.set((*caused_by, automation.id))
        try:
            await self._execute(
                automation,
                action_kind,
                rendered,
                delivery=delivery,
                first_attempt=first_attempt,
                test=test,
            )
        finally:
            _ACTING.reset(token)

    async def _execute(
        self,
        automation: AutomationRecord,
        action_kind: str,
        rendered: dict[str, Any],
        *,
        delivery: str,
        first_attempt: bool,
        test: bool,
    ) -> None:
        if action_kind == "memory_write":
            await self._execute_memory_write(
                automation, rendered, delivery=delivery, first_attempt=first_attempt
            )
        elif action_kind == "stash_set":
            await self._execute_stash_set(rendered, delivery=delivery)
        elif action_kind == "notification":
            self._execute_notification(rendered, delivery=delivery)
        elif action_kind == "target":
            await self._execute_target(automation, rendered, first_attempt=first_attempt, test=test)
        elif action_kind == "agent":
            await self._execute_agent(automation, rendered, delivery=delivery)
        elif action_kind == "messenger":
            await self._execute_messenger(rendered, delivery=delivery)
        else:  # pragma: no cover - closed union enforced at store level
            raise ActionError(f"unknown action kind {action_kind!r}")

    async def _execute_target(
        self,
        automation: AutomationRecord,
        rendered: dict[str, Any],
        *,
        first_attempt: bool,
        test: bool,
    ) -> None:
        """Hand the event to an agent target (issue #1103). The automation's
        own outbox carries the retries; whether one may be made is the
        target kind's rule (a routine is never retried once the call may
        have arrived)."""
        if self._targets is None:
            raise PermanentActionError(
                "this automation hands events to an agent target, but this hub has no "
                "targets configured."
            )
        forward = Forward(
            text=str(rendered.get("text", "")),
            source=str(rendered["source"]),
            conversation=f"automation:{automation.id}",
            call_id=str(rendered.get("call_id") or f"palaia-automation-{automation.id}"),
            event=str(rendered.get("event", "")) or None,
            marker=str(rendered["marker"]),
        )
        result = await self._targets.call(
            str(rendered.get("target", "")),
            forward,
            rule=f"automation:{automation.id}",
            rule_limit=int(rendered.get("max_calls_per_hour") or 0) or None,
            first_attempt=first_attempt,
            test=test,
        )
        if result.ok:
            return
        if result.retryable:
            raise RetryLaterActionError(str(result.detail), retry_after=result.retry_after)
        raise PermanentActionError(str(result.detail))

    async def _execute_agent(
        self, automation: AutomationRecord, rendered: dict[str, Any], *, delivery: str
    ) -> None:
        if self.agents is None:
            raise PermanentActionError(
                "this automation starts a palaia agent, but this hub runs no palaia agents."
            )
        name = str(rendered.get("agent", ""))
        try:
            state = await self.agents.on_automation(
                name, automation.name, str(rendered.get("text", "")), delivery=delivery
            )
        except LookupError as exc:
            raise PermanentActionError(str(exc)) from exc
        if state in ("started", "queued"):
            return
        if state == "disabled":
            raise PermanentActionError(
                f"agent {name!r} is switched off, so it took no run from this automation. "
                "Fix: switch the agent on, or point the automation at another agent."
            )
        if state == "full":
            raise ActionDeferred(
                f"agent {name!r} is busy: too many of its runs are waiting already. "
                "palaia hands this over again in a minute."
            )
        raise ActionError(f"agent {name!r} did not take this automation's run ({state}).")

    async def _execute_messenger(self, rendered: dict[str, Any], *, delivery: str) -> None:
        if self._messenger is None:
            raise PermanentActionError(
                "this automation sends a message, but this hub has no messenger."
            )
        try:
            await self._messenger.send_as_owner(
                message_type=rendered.get("message_type", "inform"),
                to=str(rendered.get("to", "")),
                subject=str(rendered.get("subject", "")),
                body=str(rendered.get("body", "")),
                urgency=rendered.get("urgency", "normal"),
                expects_reply=False,
                delivery=delivery,
            )
        except MessengerError as exc:
            # The messenger's own refusals (no such recipient, a body over
            # its limit) say what to fix; no retry changes them.
            raise PermanentActionError(str(exc)) from exc

    async def _execute_memory_write(
        self,
        automation: AutomationRecord,
        rendered: dict[str, Any],
        *,
        delivery: str,
        first_attempt: bool,
    ) -> None:
        if self._vault_registry is None:
            raise ActionError(
                "this automation writes to a vault, but this hub has no vault "
                "registry configured — memory_write actions cannot run here."
            )
        try:
            engine = await self._vault_registry.get(rendered["vault"])
        except VaultNotFoundError as exc:
            raise ActionError(str(exc)) from exc
        # Each delivery writes as a session of its own: the commit that adds
        # the capture is its receipt.
        service = EngineVaultService(
            engine,
            on_event=self._captured_by(automation),
            attribution=lambda: Attribution(session=delivery),
        )
        try:
            if not first_attempt and await service.captured_before(delivery):
                return
            await service.capture(
                what_it_concerns=rendered["what_it_concerns"],
                why_keep=rendered["why_keep"],
                content=rendered["content"],
                source=rendered.get("source") or None,
            )
        except VaultServiceError as exc:
            raise ActionError(str(exc)) from exc

    def _captured_by(self, automation: AutomationRecord) -> HubEventHook | None:
        """The hook for a note ``automation`` saves: its event names the
        automation, so the curator is not woken by it. Else an automation
        that answers a finished curator run would keep it running."""
        publish = self._on_captured
        if publish is None:
            return None
        return lambda event, data: publish(event, {**data, "automation": automation.id})

    async def _execute_stash_set(self, rendered: dict[str, Any], *, delivery: str) -> None:
        if self._stash_service is None:
            raise ActionError(
                "this automation sets a stash entry, but this hub has no stash "
                "configured — stash_set actions cannot run here."
            )
        await self._stash_service.set_once(
            rendered["namespace"], rendered["key"], rendered["value"], delivery=delivery
        )

    def _execute_notification(self, rendered: dict[str, Any], *, delivery: str) -> None:
        if self._notification_store is None:
            raise ActionError(
                "this automation posts a notification, but this hub has no "
                "notification center configured."
            )
        self._notification_store.create_once(
            delivery=delivery,
            title=rendered["title"],
            body=rendered.get("body", ""),
            source="automation",
        )

    # --------------------------------------------------------------- test-fire

    async def test_fire(
        self, automation_id: str, sample_data: dict[str, Any] | None = None
    ) -> DeliveryRow:
        """Deliverable #4: run one automation through the real pipeline with
        synthetic data, marked ``test: true`` in the resulting log entry."""
        automation = self._store.get(automation_id)
        if automation is None:
            raise ActionError(f"no automation with id {automation_id!r}.")
        envelope = Envelope(
            event=automation.trigger_event,
            data=dict(sample_data or {}),
            origin="automations_test",
            vault=(sample_data or {}).get("vault") if sample_data else None,
            id=f"test-{uuid.uuid4().hex}",
        )
        if not conditions.evaluate(automation.condition, envelope):
            return self._outbox.record_resolved(
                automation_id=automation.id,
                event_id=envelope.id,
                event_name=envelope.event,
                action_kind=automation.action.kind,
                rendered_action={},
                status="condition_not_matched",
                last_error="the sample data did not satisfy this automation's condition.",
                test=True,
            )
        rendered = render_action(
            automation.action,
            envelope,
            automation_id=automation.id,
            automation_name=automation.name,
        )
        try:
            await self._execute_as(
                automation,
                automation.action.kind,
                rendered,
                delivery=_delivery_id(automation.id, envelope.id),
                test=True,
            )
        except (ActionError, VaultServiceError, VaultNotFoundError, StashError) as exc:
            return self._outbox.record_resolved(
                automation_id=automation.id,
                event_id=envelope.id,
                event_name=envelope.event,
                action_kind=automation.action.kind,
                rendered_action=rendered,
                status="dead",
                last_error=str(exc),
                test=True,
            )
        return self._outbox.record_resolved(
            automation_id=automation.id,
            event_id=envelope.id,
            event_name=envelope.event,
            action_kind=automation.action.kind,
            rendered_action=rendered,
            status="delivered",
            last_error="",
            test=True,
        )

    # --------------------------------------------------------------- lifecycle

    async def _prune(self) -> None:
        """Drop resolved rows past retention, and with them the receipts of
        deliveries this outbox can no longer send. A receiver whose clean-up
        fails is tried again next time and holds up no delivery."""
        self._outbox.prune()
        keep = frozenset(_delivery_id(*key) for key in self._outbox.pending_keys())
        for receiver in (self.agents, self._messenger, self._stash_service):
            if receiver is None:
                continue
            try:
                await receiver.forget_deliveries(keep)
            except Exception:  # noqa: BLE001 - see above
                logger.exception("could not clean up the receipts of automation deliveries")
        if self._notification_store is not None:
            try:
                self._notification_store.forget_deliveries(keep)
            except Exception:  # noqa: BLE001 - see above
                logger.exception("could not clean up the receipts of automation deliveries")

    async def run_forever(
        self, *, poll_seconds: float = 2.0, prune_every_seconds: float = 300.0
    ) -> None:
        """The background task ``palaia_hub.app`` starts in its lifespan.

        Besides delivering, it prunes the outbox's resolved rows on a slow
        cadence (issue #339) — once at start, then every ``prune_every_seconds``.
        """
        last_prune = float("-inf")
        recovered = self._outbox.recover_interrupted()
        if recovered:
            logger.warning(
                "%d automation deliveries were being handed over when palaia stopped", recovered
            )
        while True:
            try:
                if time.monotonic() - last_prune >= prune_every_seconds:
                    await self._prune()
                    last_prune = time.monotonic()
                delivered_any = await self.deliver_due()
                if not delivered_any:
                    await asyncio.sleep(poll_seconds)
            except Exception:  # noqa: BLE001 - the worker must survive anything
                logger.exception("automation delivery loop failed")
                await asyncio.sleep(poll_seconds)


__all__ = [
    "DEFAULT_MAX_ATTEMPTS",
    "HEARTBEAT_EVENT",
    "MAX_FIRES_PER_MINUTE",
    "AGENT_BUSY_DEAD_LETTER_SECONDS",
    "AGENT_BUSY_RECHECK_SECONDS",
    "REPORTED_TO_OTHER_AUTOMATIONS",
    "ActionDeferred",
    "ActionError",
    "AgentStarter",
    "OwnerMessenger",
    "PermanentActionError",
    "RetryLaterActionError",
    "AutomationDispatcher",
    "render_action",
]
