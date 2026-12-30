"""Calling targets: limits, secrets, retries and events, the same for every
kind (issue #1103).

:meth:`TargetService.call` makes one attempt: it checks the target is on,
counts the call against the target's and the rule's hourly limits (first
attempt only), reads the secrets the target names for this call only, and
hands the content to the kind's adapter. It never raises for a failed call;
the :class:`CallResult` says what happened and whether another attempt may
be made, which follows the kind's retry rule
(:data:`~palaia_hub.targets.models.RetryKind`): a call that certainly did not
arrive may always be retried, one that may have arrived only where the
service recognises a retry.

Automations retry through their own durable outbox and call
:meth:`TargetService.call` once per attempt. A Telegram rule cannot keep the
message on disk (ADR-006), so :meth:`TargetService.call_with_retries` retries
in memory, a few times within minutes, and is lost on a restart.
"""

from __future__ import annotations

import asyncio
import contextlib
import logging
import time
from collections.abc import Awaitable, Callable, Mapping
from dataclasses import dataclass
from http.cookiejar import CookieJar, DefaultCookiePolicy
from typing import Any, Protocol

import httpx

from ..credentials.addresses import (
    CheckedBackend,
    CheckedTransport,
    environment_proxy_mounts,
)
from ..i18n import Text, reason_of
from ..netroute.transport import wrap
from .adapters import ADAPTERS, CallContext, CallFailed
from .framing import Forward
from .ledger import DONE, PENDING, UNDELIVERED, TargetLedger
from .models import (
    KindInfo,
    TargetConfig,
    TargetInfo,
    collecting_problems,
    without_credentials,
)
from .store import TargetStore
from .texts import T

logger = logging.getLogger("palaia_hub.targets.service")

#: In-memory retries of a call no outbox carries (a Telegram rule).
BACKGROUND_ATTEMPTS = 4
_BACKGROUND_BACKOFF = (5.0, 30.0, 120.0)
#: The longest wait a service's ``Retry-After`` may impose on a retry.
_MAX_RETRY_AFTER = 300.0

#: What a test call sends when the owner typed nothing.
TEST_TEXT = "This is a test message from palaia. No action is needed."


class SecretReader(Protocol):
    def get(self, name: str) -> str | None: ...


Publish = Callable[[str, dict[str, Any]], None]
ClientFactory = Callable[[bool], httpx.AsyncClient]


@dataclass
class CallResult:
    """What one call to a target did."""

    ok: bool
    detail: str | Text
    target: str
    kind: str
    link: str | None = None
    reply: str | None = None
    #: Whether another attempt may be made (the kind's retry rule allows it).
    retryable: bool = False
    retry_after: float | None = None
    #: Refused by an hourly limit; never retried.
    limited: bool = False
    #: Refused because the same operation was handed over before.
    duplicate: bool = False
    #: The call certainly did not reach the target (no connection, refused
    #: before it was made): handing it over again cannot act twice.
    not_arrived: bool = False

    def as_json(self) -> dict[str, Any]:
        return {
            "ok": self.ok,
            "detail": str(self.detail),
            "target": self.target,
            "kind": self.kind,
            "link": self.link,
            "reply": self.reply,
            "retryable": self.retryable,
            "limited": self.limited,
        }


@dataclass(frozen=True)
class HandOver:
    """Whether a Telegram rule's message was taken for a target (issue
    #1155), decided before the call is made in the background: the switch,
    the hourly limits and a redelivery are checked first, so a message is
    never reported handed over when the target would refuse it."""

    accepted: bool
    detail: str | Text
    #: Handed over before (a redelivered update); nothing new is sent.
    duplicate: bool = False


def _no_cookies() -> CookieJar:
    """A cookie jar that accepts none: a target's ``Set-Cookie`` never
    travels with a later call."""
    return CookieJar(policy=DefaultCookiePolicy(allowed_domains=[]))


def default_client_factory() -> ClientFactory:
    """Two HTTP clients, built on first use: one that connects only to
    public addresses and one that also reaches the hub's own network (for a
    target its owner allowed there). Both check and pin every address they
    connect to (:mod:`palaia_hub.credentials.addresses`), follow no
    redirect, keep no cookie, and follow the hub's network route (SPEC-709):
    through the route gateway, tunnelled to the checked address, or directly
    through the outbound proxy the hub's environment names."""
    clients: dict[bool, httpx.AsyncClient] = {}

    def factory(private_network: bool) -> httpx.AsyncClient:
        client = clients.get(private_network)
        if client is None:

            def backend(proxy: httpx.Proxy | None = None) -> CheckedBackend:
                return CheckedBackend(allow_private=private_network, proxy=proxy)

            client = httpx.AsyncClient(
                transport=wrap(
                    CheckedTransport(verify=True, backend=backend()),
                    direct_mounts=environment_proxy_mounts(True, backend),
                    proxied=lambda url: CheckedTransport(
                        verify=True, backend=backend(httpx.Proxy(url))
                    ),
                ),
                follow_redirects=False,
                trust_env=False,
                cookies=_no_cookies(),
            )
            clients[private_network] = client
        return client

    factory.clients = clients  # type: ignore[attr-defined]
    return factory


class TargetService:
    """Calls targets for automations and Telegram rules."""

    def __init__(
        self,
        store: TargetStore,
        secrets: SecretReader,
        ledger: TargetLedger,
        *,
        client_factory: ClientFactory | None = None,
        publish: Publish | None = None,
        base_urls: Mapping[str, str] | None = None,
        sleep: Callable[[float], Awaitable[None]] | None = None,
    ) -> None:
        self.store = store
        self.ledger = ledger
        self._secrets = secrets
        self._clients = client_factory or default_client_factory()
        self.publish = publish
        self._base_urls = dict(base_urls or {})
        self._sleep = sleep or asyncio.sleep
        self._tasks: set[asyncio.Task[None]] = set()
        #: Operations with an attempt running in this process: a redelivery
        #: of one of them is a duplicate, whatever its state (issue #1198).
        self._running: set[str] = set()
        for target in store.records():
            # One loaded invalid takes no call; what its identity really is
            # shows once it is saved valid.
            if store.problem(target.name) is None:
                ledger.sync_generation(target.name, target.session_generation())

    # -------------------------------------------------------------- queries

    @staticmethod
    def kinds() -> list[KindInfo]:
        return [adapter.info for adapter in ADAPTERS.values()]

    @staticmethod
    def kind_info(kind: str) -> KindInfo:
        return ADAPTERS[kind].info

    def info(self, target: TargetConfig) -> TargetInfo:
        missing = sorted(
            name for name in target.secret_names() if not (self._secrets.get(name) or "").strip()
        )
        problem = self.store.problem(target.name)
        # A target loaded from a file it is not valid in (issue #1196) is
        # shown with what is wrong, so its owner can fix it, but never with
        # a credential it holds: reading targets needs no sign-in.
        with collecting_problems() if problem is not None else contextlib.nullcontext():
            return TargetInfo(
                target=without_credentials(target),
                capabilities=self.kind_info(target.kind),
                missing_secrets=missing,
                problem=problem,
            )

    def exists(self, name: str) -> bool:
        return self.store.get(name) is not None

    def can_reply(self, name: str) -> bool:
        target = self.store.get(name)
        return target is not None and self.kind_info(target.kind).can_reply

    # ---------------------------------------------------------------- calls

    def _secret(self, target: TargetConfig) -> Callable[[str], str]:
        def read(name: str) -> str:
            value = (self._secrets.get(name) or "").strip()
            if not value:
                raise CallFailed(
                    T.later("missing_secret", target=target.name, secret=name),
                    arrived=False,
                    permanent=True,
                )
            return value

        return read

    def _emit(self, event: str, data: dict[str, Any]) -> None:
        if self.publish is None:
            return
        try:
            self.publish(event, data)
        except Exception:  # noqa: BLE001 - an event must never break a call
            logger.warning("could not publish %s", event, exc_info=True)

    async def call(
        self,
        name: str,
        forward: Forward,
        *,
        rule: str,
        rule_limit: int | None = None,
        first_attempt: bool = True,
        wait_for_reply: bool = False,
        test: bool = False,
        even_if_disabled: bool = False,
        operation: str | None = None,
    ) -> CallResult:
        """One attempt at handing ``forward`` to the target ``name``.

        ``operation`` names what is handed over where the caller may be
        handed the same thing twice (a redelivered Telegram update): the
        first attempt under a key already admitted makes no call."""
        target = self.store.get(name)
        if target is None:
            return CallResult(
                ok=False,
                detail=T.later("missing_target", target=name),
                target=name,
                kind="",
            )
        info = self.kind_info(target.kind)
        refused = self._refusal(target, rule, test=test, even_if_disabled=even_if_disabled)
        if refused is None and first_attempt:
            refused = self._admit(target, rule, rule_limit, operation=operation, test=test)
        if refused is not None:
            return refused
        context = CallContext(
            target=target,
            client=self._clients,
            secret=self._secret(target),
            ledger=self.ledger,
            wait_for_reply=wait_for_reply and info.can_reply,
            sleep=self._sleep,
            base_urls=self._base_urls,
        )
        try:
            outcome = await ADAPTERS[target.kind].call(forward, context)
        except CallFailed as exc:
            retryable = not exc.permanent and (
                exc.arrived is False or (exc.arrived is None and info.retry in ("safe", "keyed"))
            )
            if retryable and target.kind == "http" and not getattr(target, "retry", True):
                retryable = False
            result = self._failed(target, rule, reason_of(exc), test=test)
            result.retryable = retryable
            result.retry_after = exc.retry_after
            result.not_arrived = exc.arrived is False
            return result
        except Exception as exc:  # noqa: BLE001 - one target must not break its caller
            # The exception's type only: its text may quote an address that
            # holds a credential.
            logger.warning("target %r: call failed with %s", name, type(exc).__name__)
            return self._failed(
                target, rule, T.later("unexpected", error=type(exc).__name__), test=test
            )
        self._emit(
            "target.called",
            {
                "target": name,
                "kind": target.kind,
                "rule": rule,
                "test": test,
                "replied": outcome.reply is not None,
            },
        )
        return CallResult(
            ok=True,
            detail=outcome.detail,
            target=name,
            kind=target.kind,
            link=outcome.link,
            reply=outcome.reply,
        )

    def resend_safe(self, name: str) -> bool:
        """Whether a call to ``name`` that may have arrived can be made again
        without acting twice (the kind's retry rule; issue #1153): the kind
        recognises a retry, and a web service's retries are not switched
        off. A target that is gone answers ``True``: its call fails anyway."""
        target = self.store.get(name)
        if target is None:
            return True
        if self.kind_info(target.kind).retry not in ("safe", "keyed"):
            return False
        return not (target.kind == "http" and not getattr(target, "retry", True))

    def _refusal(
        self, target: TargetConfig, rule: str, *, test: bool, even_if_disabled: bool
    ) -> CallResult | None:
        """Why ``target`` takes no call now, or ``None``: invalid as saved,
        or switched off."""
        problem = self.store.problem(target.name)
        if problem is not None:
            # Loaded from a file it is not valid in (issue #1196): never
            # called, not even by a test, until it is saved valid again.
            result = self._failed(
                target, rule, T.later("invalid", target=target.name, problem=problem), test=test
            )
            result.not_arrived = True
            return result
        if not target.enabled and not even_if_disabled:
            result = self._failed(target, rule, T.later("disabled", target=target.name), test=test)
            result.not_arrived = True
            return result
        return None

    def _admit(
        self,
        target: TargetConfig,
        rule: str,
        rule_limit: int | None,
        *,
        operation: str | None,
        test: bool,
        resume: bool = False,
    ) -> CallResult | None:
        """Count a first attempt against the hourly limits (and remember its
        operation), or say why it may not be made."""
        name = target.name
        admission = self.ledger.admit(
            target=name,
            rule=rule,
            target_limit=target.max_calls_per_hour,
            rule_limit=rule_limit,
            operation=operation,
            resume=resume,
        )
        if admission.resumed:
            logger.info(
                "target %r for %s: handed over again; no attempt before reached it", name, rule
            )
        if admission.duplicate:
            logger.info("target %r for %s: already handed over; not again", name, rule)
            return CallResult(
                ok=False,
                detail=T.later("duplicate", target=name),
                target=name,
                kind=target.kind,
                duplicate=True,
            )
        if not admission.allowed:
            key = "limit_target" if admission.limit == "target" else "limit_rule"
            result = self._failed(
                target, rule, T.later(key, target=name, maximum=admission.maximum), test=test
            )
            result.limited = True
            result.not_arrived = True
            return result
        return None

    def _failed(
        self, target: TargetConfig, rule: str, detail: str | Text, *, test: bool
    ) -> CallResult:
        logger.info("target %r (%s) for %s: %s", target.name, target.kind, rule, detail)
        self._emit(
            "target.failed",
            {
                "target": target.name,
                "kind": target.kind,
                "rule": rule,
                "test": test,
                "error": str(detail),
            },
        )
        return CallResult(ok=False, detail=detail, target=target.name, kind=target.kind)

    async def call_with_retries(
        self,
        name: str,
        forward: Forward,
        *,
        rule: str,
        rule_limit: int | None = None,
        wait_for_reply: bool = False,
        operation: str | None = None,
        first_attempt: bool = True,
    ) -> CallResult:
        """:meth:`call`, retried in memory while the kind's rule allows it.
        ``first_attempt=False``: the call was admitted already
        (:meth:`hand_over`)."""
        result = await self.call(
            name,
            forward,
            rule=rule,
            rule_limit=rule_limit,
            first_attempt=first_attempt,
            wait_for_reply=wait_for_reply,
            operation=operation,
        )
        #: Whether an attempt so far may have reached the target. Kept across
        #: the attempts: a later one that surely failed says nothing about it.
        unclear = self._note(operation, result)
        for delay in _BACKGROUND_BACKOFF[: BACKGROUND_ATTEMPTS - 1]:
            if result.ok or not result.retryable:
                return result
            wait = min(max(delay, result.retry_after or 0.0), _MAX_RETRY_AFTER)
            await self._sleep(wait)
            if operation is not None:
                # From here the attempt may reach the target, until it says.
                self.ledger.mark_operation(operation, PENDING)
            result = await self.call(
                name,
                forward,
                rule=rule,
                rule_limit=rule_limit,
                first_attempt=False,
                wait_for_reply=wait_for_reply,
            )
            unclear = self._note(operation, result, unclear=unclear)
        return result

    def _note(self, operation: str | None, result: CallResult, *, unclear: bool = False) -> bool:
        """Keep what the attempts of ``operation`` did, so a redelivery after
        a restart resumes it only if none of them can have arrived (issues
        #1198, #1260). ``unclear``: an earlier one may have; returns whether
        one may have by now. A duplicate refusal changes nothing."""
        unclear = unclear or not (result.ok or result.not_arrived or result.duplicate)
        if operation is None or result.duplicate:
            return unclear
        if result.ok:
            self.ledger.mark_operation(operation, DONE)
        elif not unclear:
            self.ledger.mark_operation(operation, UNDELIVERED)
        return unclear

    def call_in_background(
        self,
        name: str,
        forward: Forward,
        *,
        rule: str,
        rule_limit: int | None = None,
        wait_for_reply: bool = False,
        done: Callable[[CallResult], Awaitable[None]] | None = None,
        operation: str | None = None,
        first_attempt: bool = True,
    ) -> None:
        """Start :meth:`call_with_retries` without waiting for it; ``done``
        gets the result (and relays an answer, for a Telegram rule)."""

        if operation is not None:
            self._running.add(operation)

        async def run() -> None:
            try:
                result = await self.call_with_retries(
                    name,
                    forward,
                    rule=rule,
                    rule_limit=rule_limit,
                    wait_for_reply=wait_for_reply,
                    operation=operation,
                    first_attempt=first_attempt,
                )
            finally:
                if operation is not None:
                    self._running.discard(operation)
            if done is not None:
                try:
                    await done(result)
                except Exception:  # noqa: BLE001 - a relay failure is logged, not raised
                    logger.warning("target %r: handling the result failed", name, exc_info=True)

        task = asyncio.get_running_loop().create_task(run(), name=f"target-{name}")
        self._tasks.add(task)
        task.add_done_callback(self._tasks.discard)

    def hand_over(
        self,
        name: str,
        *,
        text: str,
        source: str,
        conversation: str,
        call_id: str,
        reply_hint: str,
        rule: str,
        rule_limit: int | None,
        on_reply: Callable[[str], Awaitable[None]] | None = None,
        on_failure: Callable[[str | Text], Awaitable[None]] | None = None,
        on_success: Callable[[], None] | None = None,
    ) -> HandOver:
        """A Telegram rule's call (issue #1103): made in the background and
        retried in memory; where the target can answer, its answer goes to
        ``on_reply``. A call that failed for good is told to ``on_failure``
        with the reason (issue #1387), every one that worked to
        ``on_success``, answer or not (issue #1435). ``call_id`` names the update
        it hands over, so a redelivered update is handed over once (also
        across a restart).

        Whether the target takes it is decided here, before anything runs
        in the background (issue #1155): a target that is missing, invalid
        or switched off, or whose hourly limit (or the rule's) is used up,
        refuses it now, and the rule reports the message as not delivered.
        Primitive arguments only, so the Telegram connector needs no import
        of this package."""
        target = self.store.get(name)
        if target is None:
            return HandOver(False, T.later("missing_target", target=name))
        refused = self._refusal(target, rule, test=False, even_if_disabled=False)
        if refused is None:
            refused = self._admit(
                target,
                rule,
                rule_limit,
                operation=call_id,
                test=False,
                # One whose attempts certainly never arrived resumes, unless
                # its retries still run here (issue #1198).
                resume=call_id not in self._running,
            )
        if refused is not None:
            return HandOver(refused.duplicate, refused.detail, duplicate=refused.duplicate)
        forward = Forward(
            text=text,
            source=source,
            conversation=conversation,
            call_id=call_id,
            reply_hint=reply_hint,
        )

        async def done(result: CallResult) -> None:
            if result.ok and on_success is not None:
                on_success()
            if result.ok and result.reply and on_reply is not None:
                await on_reply(result.reply)
            elif not result.ok and not result.duplicate and on_failure is not None:
                await on_failure(result.detail)

        self.call_in_background(
            name,
            forward,
            rule=rule,
            rule_limit=rule_limit,
            wait_for_reply=self.can_reply(name),
            done=done,
            operation=call_id,
            first_attempt=False,
        )
        return HandOver(True, "")

    async def test(self, name: str, text: str | None = None) -> CallResult:
        """One real call with a test text, also to a switched-off target.
        It counts against the target's hourly limit like any call."""
        forward = Forward(
            text=(text or "").strip() or TEST_TEXT,
            source="a test message from palaia's owner",
            conversation=f"test:{name}",
            call_id=f"test-{time.time_ns()}",
        )
        return await self.call(name, forward, rule=f"test:{name}", test=True, even_if_disabled=True)

    async def aclose(self) -> None:
        for task in list(self._tasks):
            task.cancel()
        clients: dict[bool, httpx.AsyncClient] = getattr(self._clients, "clients", {})
        for client in list(clients.values()):
            await client.aclose()
        clients.clear()


__all__ = [
    "BACKGROUND_ATTEMPTS",
    "TEST_TEXT",
    "CallResult",
    "HandOver",
    "TargetService",
    "default_client_factory",
]
