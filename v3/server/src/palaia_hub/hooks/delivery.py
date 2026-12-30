"""The webhook delivery worker (SPEC-201 deliverable #2).

Two halves, both deliberately synchronous with the outbox rather than
in-memory: :meth:`HookDispatcher.on_event` — the hub event bus subscriber
(wired via :meth:`palaia_hub.events.bus.EventBus.on`) that turns a published
:class:`~palaia_hub.events.schema.Envelope` into one durable outbox row per
matching, enabled hook — and :meth:`HookDispatcher.deliver_due`, the worker
loop that actually POSTs. Splitting them means an event is never "lost in
flight": by the time ``on_event`` returns, every delivery it owes exists as
a committed SQLite row (:mod:`palaia_hub.hooks.outbox`), so a crash between
"event published" and "HTTP call sent" just means the next ``deliver_due``
picks the row back up.
"""

from __future__ import annotations

import asyncio
import json
import logging
import time
from collections.abc import Callable
from urllib.parse import urlsplit

import httpx

from ..events.schema import Envelope
from ..i18n import Text, define_messages
from ..netroute.transport import routed_client
from .models import HookRecord
from .outbox import HookOutbox, OutboxRow
from .signing import ATTEMPT_HEADER, EVENT_HEADER, EVENT_ID_HEADER, SIGNATURE_HEADER, sign
from .store import HookStore

logger = logging.getLogger("palaia_hub.hooks.delivery")

#: Deliverable #2: "dead-letter after N attempts".
DEFAULT_MAX_ATTEMPTS = 5
#: Exponential backoff base; capped so a long-broken receiver does not
#: starve the queue for everyone else for hours between checks.
_BASE_BACKOFF_SECONDS = 2.0
_MAX_BACKOFF_SECONDS = 300.0
_DELIVERY_TIMEOUT_SECONDS = 10.0


_T = define_messages(
    "hooks_delivery",
    {
        "en": {
            "off": "The address was removed or switched off before this event was sent.",
            "unreachable": "The address could not be reached ({error}).",
            "answered": "The address answered with error {status}.",
            "failing_title": "Events no longer reach {host}",
            "failing_body": "palaia tried {count} times and dropped an event. {reason}",
        },
        "de": {
            "off": "Die Adresse wurde entfernt oder ausgeschaltet, bevor das Ereignis raus war.",
            "unreachable": "Die Adresse war nicht erreichbar ({error}).",
            "answered": "Die Adresse antwortete mit Fehler {status}.",
            "failing_title": "Ereignisse kommen bei {host} nicht mehr an",
            "failing_body": "palaia hat es {count} Mal versucht und ein Ereignis verworfen. "
            "{reason}",
        },
        "es": {
            "off": "La dirección se quitó o se desactivó antes de enviar este evento.",
            "unreachable": "No se pudo contactar con la dirección ({error}).",
            "answered": "La dirección respondió con el error {status}.",
            "failing_title": "Los eventos ya no llegan a {host}",
            "failing_body": "palaia lo intentó {count} veces y descartó un evento. {reason}",
        },
        "fr": {
            "off": "L'adresse a été retirée ou désactivée avant l'envoi de cet événement.",
            "unreachable": "L'adresse n'a pas pu être jointe ({error}).",
            "answered": "L'adresse a répondu avec l'erreur {status}.",
            "failing_title": "Les événements n'arrivent plus à {host}",
            "failing_body": "palaia a essayé {count} fois et a abandonné un événement. {reason}",
        },
        "it": {
            "off": "L'indirizzo è stato rimosso o spento prima dell'invio di questo evento.",
            "unreachable": "L'indirizzo non è raggiungibile ({error}).",
            "answered": "L'indirizzo ha risposto con l'errore {status}.",
            "failing_title": "Gli eventi non arrivano più a {host}",
            "failing_body": "palaia ha provato {count} volte e ha scartato un evento. {reason}",
        },
    },
)


def _backoff_seconds(attempt: int) -> float:
    """``attempt`` is 1-indexed (the attempt that just failed)."""
    delay = _BASE_BACKOFF_SECONDS * float(2 ** (attempt - 1))
    return min(delay, _MAX_BACKOFF_SECONDS)


def _encode(envelope: Envelope) -> bytes:
    return json.dumps(envelope.to_json()).encode("utf-8")


class HookDispatcher:
    """Turns published events into durable outbox rows, then delivers them."""

    def __init__(
        self,
        store: HookStore,
        outbox: HookOutbox,
        *,
        client: httpx.AsyncClient | None = None,
        max_attempts: int = DEFAULT_MAX_ATTEMPTS,
        notify: Callable[[Text, Text], object] | None = None,
    ) -> None:
        self._store = store
        self._outbox = outbox
        self._client = client or routed_client(timeout=_DELIVERY_TIMEOUT_SECONDS)
        self._owns_client = client is None
        self._max_attempts = max_attempts
        self._notify = notify

    # -------------------------------------------------------- event -> outbox

    def on_event(self, envelope: Envelope) -> None:
        """The in-process subscriber: enqueue one delivery per matching hook.

        Registered via ``event_bus.on(dispatcher.on_event)`` — see
        :mod:`palaia_hub.app`. Synchronous and cheap (one SQLite insert per
        matching hook): the actual network call happens later, in
        :meth:`deliver_due`, so a slow or unreachable receiver never delays
        the publisher.
        """
        payload = _encode(envelope)
        for hook in self._store.list_hooks(enabled_only=True):
            if not hook.matches(envelope.event):
                continue
            self._outbox.enqueue(
                hook_id=hook.id,
                event_id=envelope.id,
                event_name=envelope.event,
                payload=payload,
                signature=sign(hook.secret, payload),
            )

    # ------------------------------------------------------------- delivery

    async def deliver_due(self, *, limit: int = 20) -> int:
        """Attempt every currently-due delivery once; returns how many were tried."""
        rows = self._outbox.claim_due(limit=limit)
        for row in rows:
            await self._attempt(row)
        return len(rows)

    async def _attempt(self, row: OutboxRow) -> None:
        hook = self._store.get(row.hook_id)
        if hook is None or not hook.enabled:
            self._outbox.mark_not_run(row.id, reason=_T.later("off"))
            return
        attempt = row.attempts + 1
        try:
            response = await self._client.post(
                hook.url,
                content=row.payload,
                headers={
                    "Content-Type": "application/json",
                    SIGNATURE_HEADER: row.signature,
                    EVENT_HEADER: row.event_name,
                    EVENT_ID_HEADER: row.event_id,
                    ATTEMPT_HEADER: str(attempt),
                },
            )
        except httpx.HTTPError as exc:
            self._fail(
                hook, row.id, attempt, _T.later("unreachable", error=str(exc) or type(exc).__name__)
            )
            return
        if 200 <= response.status_code < 300:
            self._outbox.mark_delivered(row.id)
            return
        self._fail(hook, row.id, attempt, _T.later("answered", status=response.status_code))

    def _fail(self, hook: HookRecord, row_id: int, attempt: int, error: Text) -> None:
        if attempt >= self._max_attempts:
            logger.warning("hook delivery dead-lettered after %d attempt(s): %s", attempt, error)
            starts = self._outbox.failure_of(hook.id) is None
            self._outbox.mark_dead(row_id, error=error)
            if starts:
                self._tell_owner(hook, attempt, error)
        else:
            logger.info("hook delivery failed (attempt %d), retrying: %s", attempt, error)
            self._outbox.mark_retry(row_id, delay_seconds=_backoff_seconds(attempt), error=error)

    def _tell_owner(self, hook: HookRecord, attempts: int, error: Text) -> None:
        """One notification when an address starts to fail (issue #1389),
        not one per event. It names the host: the rest of the address can
        carry a key."""
        if self._notify is None:
            return
        host = urlsplit(hook.url).hostname or "?"
        try:
            self._notify(
                _T.later("failing_title", host=host),
                _T.later("failing_body", count=attempts, reason=error),
            )
        except Exception:  # noqa: BLE001 - a notification must not break delivery
            logger.exception("could not post a notification about hook %s", hook.id)

    async def run_forever(
        self, *, poll_seconds: float = 2.0, prune_every_seconds: float = 300.0
    ) -> None:
        """The background task :mod:`palaia_hub.app` starts in its lifespan.

        Also prunes the outbox's resolved rows on a slow cadence (issue
        #339) — once at start, then every ``prune_every_seconds``.
        """
        last_prune = float("-inf")
        while True:
            try:
                if time.monotonic() - last_prune >= prune_every_seconds:
                    self._outbox.prune()
                    last_prune = time.monotonic()
                delivered_any = await self.deliver_due()
                if not delivered_any:
                    await asyncio.sleep(poll_seconds)
            except Exception:  # noqa: BLE001 - the worker must survive anything
                logger.exception("hook delivery loop failed")
                await asyncio.sleep(poll_seconds)

    async def aclose(self) -> None:
        if self._owns_client:
            await self._client.aclose()


__all__ = ["DEFAULT_MAX_ATTEMPTS", "HookDispatcher"]
