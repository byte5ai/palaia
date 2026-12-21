"""The public event envelope (SPEC-201) — one schema, three consumers.

Every palaia subsystem that wants to tell the outside world "something
happened" emits one of these. The in-process subscription API
(:class:`~palaia_hub.events.bus.EventBus`), the ``/api/events`` SSE stream,
and outbound webhooks all carry exactly this shape — see
``v3/docs/events.md`` for the full contract and the additive-evolution
rule this module's ``SCHEMA_VERSION`` anchors.

Envelope shape (MASTERPLAN §5.6 / SPEC-201 deliverable #1)::

    {event, ts, vault?, permalink?, origin, data, id, schema_version}

``event`` and ``data`` carry the payload; ``id`` is this event's stable
idempotency key (a webhook receiver that sees the same ``id`` twice knows
it is the same delivery retried, not a new occurrence); ``vault``/
``permalink`` are populated whenever the event concerns one specific vault
entry, ``None`` otherwise (e.g. ``hub.started``).
"""

from __future__ import annotations

import dataclasses
import json
import time
import uuid
from collections.abc import Callable
from typing import Any, Literal, get_args

#: Bumped only on a breaking change to the *envelope* shape itself (a field
#: renamed or removed). Adding a new event name, a new optional envelope
#: field, or a new key inside ``data`` is additive and does NOT bump this —
#: see docs/events.md "Evolution rule". A consumer must ignore any field or
#: event name it does not recognize rather than fail closed.
SCHEMA_VERSION = 1

#: The v1 event vocabulary (SPEC-201 deliverable #1), plus ``health`` — the
#: SPEC-109 dashboard heartbeat, carried over unchanged as an additive,
#: hub-internal event so the existing "connection alive" indicator keeps
#: working on the same one bus rather than a second parallel mechanism.
EventName = Literal[
    "hub.started",
    "hub.mode_changed",
    "client.connected",
    # SPEC-504: the wizard's "first vault" step, fired once per
    # `POST /api/vaults` call (dashboard_api.build_dashboard_router). Named
    # `memory.vault.*` (not `vault.*`) to sit next to `memory.entry.*` in
    # this vocabulary — both describe the same "memory" concept the rest of
    # the public API talks about. Additive to the v1 vocabulary, same rule
    # as every other addition below.
    "memory.vault.created",
    "memory.entry.created",
    "memory.entry.updated",
    "memory.entry.deleted",
    "memory.entry.moved",
    "inbox.captured",
    "index.reindexed",
    "index.embed_backlog_drained",
    "doctor.finding",
    # SPEC-206 (the curator): one event per capture outcome, one per applied
    # proposal, one per run. Additive to the v1 vocabulary — a consumer that
    # has never heard of them ignores them (docs/events.md "Evolution rule").
    "curator.capture.ingested",
    "curator.capture.needs_review",
    "curator.capture.unverified",
    "curator.capture.retired",
    "curator.run.finished",
    "curator.proposal.applied",
    "curator.proposal.apply_failed",
    "curator.proposal.manual",
    # SPEC-702 (consolidation): one event when a run starts and one when it
    # ends, finished or failed. Additive to the v1 vocabulary.
    "consolidation.run.started",
    "consolidation.run.finished",
    "consolidation.run.failed",
    "stash.set",
    "stash.get",
    "stash.del",
    "stash.evicted",
    # SPEC-301 (gateway config): one per runtime profile-editor mutation
    # (create/edit/delete) through `POST/PATCH/DELETE /api/gateway/profiles`.
    # Additive to the v1 vocabulary.
    "gateway.profile.created",
    "gateway.profile.updated",
    "gateway.profile.deleted",
    # SPEC-302 (external servers): one pair for reachability — emitted only
    # when it *changes*, so a healthy server is silent — plus one per
    # connect/edit/disconnect through `/api/gateway/upstreams`. Additive to
    # the v1 vocabulary.
    "gateway.upstream.up",
    "gateway.upstream.down",
    "gateway.upstream.connected",
    "gateway.upstream.updated",
    "gateway.upstream.disconnected",
    # SPEC-303: the curated marketplace index was (re)fetched — fresh or a
    # refused/offline fallback, named honestly in the event's own data.
    # Additive to the v1 vocabulary, same rule as the curator events above.
    "market.index.updated",
    # SPEC-307 (automations): one event per delivery outcome. Additive to
    # the v1 vocabulary, same as the curator's events above. Guarded against
    # a loop by a fixed rule enforced in two places: an automation is
    # refused at create time if its trigger event starts with
    # "automation." (palaia_hub.automations.store), and the dispatcher
    # itself never matches an automation.* event even against a "*"
    # trigger (palaia_hub.automations.dispatcher).
    "automation.fired",
    "automation.failed",
    # Issue #1103 (agent targets): one per call to an outside agent or
    # service, from an automation, a Telegram rule or a test. `data` is
    # `{target, kind, rule, test}` plus `replied` (called) or `error`
    # (failed) — never the content the call carried, and never a secret.
    "target.called",
    "target.failed",
    # SPEC-710 (agent rules): one per change of a rule, project, agent text,
    # hook, setting or computer stop (`{what, id, change, by, revision}`),
    # and one when a computer newly reports a file changed, removed or
    # damaged there (`{device, slot, path, state}`) — never a rule's text.
    "agent_rules.changed",
    "agent_rules.device_conflict",
    # SPEC-402 (session directory): one per lifecycle transition a session
    # goes through — registered on `directory_register`, updated/idle on a
    # `directory_update` call (idle specifically when the self-reported
    # status becomes "idle"; every other update field change is `updated`),
    # stale the first time a session's computed status crosses into `stale`
    # (never repeated for the same staleness spell), deregistered on
    # `directory_deregister`. Additive to the v1 vocabulary, same rule as
    # the curator's events above. Named `session.*` per MASTERPLAN §5.6.
    "session.registered",
    "session.updated",
    "session.idle",
    "session.stale",
    "session.deregistered",
    # SPEC-403 (messenger): one per envelope sent, one per envelope handed
    # to its recipient by `messenger_check`, one per envelope the TTL sweep
    # deletes. Additive to the v1 vocabulary, same rule as the events above.
    #
    # `data` is always a
    # `palaia_hub.messenger.models.EnvelopeMetadata` dump — the envelope
    # *without* its body, by construction rather than by convention (that
    # class has no body field). SPEC-403 deliverable #5 requires it of
    # `message.received` specifically; all three follow it, because a body
    # on a bus is a body in every webhook receiver's logs.
    "message.sent",
    "message.received",
    "message.expired",
    # Issue #297 (backup targets): one event per run of one configured
    # target, either way round — "failures surface as events/notifications,
    # never silently" is the owner decision this pair implements, and the
    # success event is what makes "my backups stopped happening" visible at
    # all. Additive to the v1 vocabulary, same rule as the events above.
    # `data` is a `palaia_hub.backup_targets.BackupRun` dump on success and
    # `{target, kind, destination, reason}` on failure — never a path
    # inside the archive, never anything about its contents.
    "backup.target.succeeded",
    "backup.target.failed",
    # Issue #438: one event per push of a vault to the git repository the
    # owner configured, either way round, for the same reason as the pair
    # above. `data` is `{vault, url, branch, commit, trigger}` on success and
    # `{vault, url, branch, reason, trigger}` on failure. The reason is
    # scrubbed of the token; the token itself is never on the bus.
    "backup.vault_remote.pushed",
    "backup.vault_remote.failed",
    # SPEC-705: the backup password was set, changed or replaced by a new
    # key pair. `data` is `{change: "set" | "changed" | "replaced"}` — never
    # the password, never a key.
    "backup.password_set",
    # Issue #411 (the Telegram connector). Additive to the v1 vocabulary,
    # same rule as every addition above.
    #
    # `telegram.message.received` and `telegram.message.dropped` carry
    # `InboundMessage.metadata()` — the message *without its text*, for the
    # reason the three `message.*` events above withhold a body: a human's
    # words on a bus are a human's words in every webhook receiver's logs.
    # `telegram.message.sent` carries what an agent sent, by the same rule.
    #
    # `telegram.routed` is the exception, and the only one: a route
    # configured with `kind: event` puts the message text on the bus,
    # because that is precisely what the operator asked for by writing it.
    # See v3/docs/telegram.md.
    "telegram.message.received",
    "telegram.message.dropped",
    "telegram.message.sent",
    "telegram.routed",
    # Issue #439 (the dashboard's Telegram panel): a polling bot's state
    # becoming known (its first answered poll, `ok`, or its first failure)
    # and every later move between `ok` and `failing` — once per
    # transition, never once per poll. `data` is `{bot, state, detail}`:
    # `detail` is the scrubbed error line (empty when `ok`), never a token.
    "telegram.bot.state",
    # Issue #439: a message's outcome was recorded for the panel's recent
    # list. `data` is `InboundMessage.metadata()` plus `routed`,
    # `destination` and `delivered` — no text and no exception's words,
    # by the same rule as `telegram.message.received`. It fires after the
    # delivery, so a panel refetching on it sees the new entry.
    "telegram.message.handled",
    # Issue #463: the dashboard's editor saved a change to the `telegram:`
    # section (a bot, a routing rule or a grant) and the running connector
    # now follows it. `data` is `{subject, action, key}` — a bot key, a
    # `bot/chat` pair or a profile path; never a token, never a secret's
    # name.
    "telegram.config.updated",
    # SPEC-703: an admin tool call finished (done, preview or failed). `data`
    # is the admin journal entry (`palaia_hub.admin.journal.JournalEntry`):
    # which connection, which tool, the arguments with every secret hidden,
    # the outcome. Never a secret's value.
    "admin.action",
    # SPEC-705: one per use or refusal of a credential by the gateway —
    # metadata only (credential, caller, method, host, path, status, sizes),
    # never a value, a header, a body or a query string.
    "credential.used",
    "credential.refused",
    # SPEC-705 (devices): a device picked up its key after the owner
    # approved its sign-in, and a device was signed out (by the owner in the
    # dashboard, or by the device itself). `data` is `{device, name,
    # platform}` plus `by` (`owner`/`device`) on a revocation; never a
    # device key or a sign-in code.
    "device.signed_in",
    "device.revoked",
    # SPEC-704 (palaia agents): a definition saved or deleted, and one per
    # run start and end. `data` carries names, counts and the outcome, never
    # a message's text or a prompt. Agents never run on `agent.*` events
    # (palaia_hub.agents.models.EventTrigger refuses them, and the service
    # skips them), so runs cannot chain.
    "agent.saved",
    "agent.deleted",
    "agent.run.started",
    "agent.run.finished",
    "agent.run.failed",
    "health",
]

KNOWN_EVENT_NAMES: frozenset[str] = frozenset(get_args(EventName))


@dataclasses.dataclass(frozen=True, slots=True)
class Envelope:
    """One item on the public event bus."""

    event: str
    data: dict[str, Any]
    origin: str
    vault: str | None = None
    permalink: str | None = None
    id: str = dataclasses.field(default_factory=lambda: uuid.uuid4().hex)
    ts: float = dataclasses.field(default_factory=time.time)
    schema_version: int = SCHEMA_VERSION

    def to_json(self) -> dict[str, Any]:
        """The wire shape: every consumer (SSE, webhook, in-process) sees this."""
        return {
            "event": self.event,
            "ts": self.ts,
            "vault": self.vault,
            "permalink": self.permalink,
            "origin": self.origin,
            "data": self.data,
            "id": self.id,
            "schema_version": self.schema_version,
        }

    def to_sse(self) -> str:
        """Render as one Server-Sent Events frame.

        The SSE ``event:`` field carries the same dotted name the envelope's
        own ``event`` field does — one name, everywhere — so a browser
        ``EventSource.addEventListener(envelope.event, ...)`` and a
        webhook/in-process subscriber are looking at the same string.
        """
        payload = json.dumps(self.to_json())
        return f"id: {self.id}\nevent: {self.event}\ndata: {payload}\n\n"


#: A producer that cannot reach the hub's :class:`~palaia_hub.events.bus.EventBus`
#: directly (the vault engine, the index, the inbox — packages that must not
#: depend on the hub's transport layer, see their own module docstrings)
#: reports through this narrower shape instead: an event name plus a data
#: dict that MAY carry a ``"vault"`` and/or ``"permalink"`` key, promoted to
#: the envelope's own fields by whichever wiring code owns the real bus
#: (see :func:`palaia_hub.events.bus.publish_from_hook`).
HubEventHook = Callable[[str, dict[str, Any]], None]

__all__ = [
    "KNOWN_EVENT_NAMES",
    "SCHEMA_VERSION",
    "Envelope",
    "EventName",
    "HubEventHook",
]
