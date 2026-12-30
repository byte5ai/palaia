"""What every kind of target implements, and the shared HTTP handling.

An adapter turns one :class:`~palaia_hub.targets.framing.Forward` into the
calls one kind of service needs. It never decides limits, retries or where
an answer goes: :class:`palaia_hub.targets.service.TargetService` does that
for every kind alike. A new kind (MCP Events, the OpenAI Agents or Responses
API, Gemini Interactions, xAI, a device CLI, ACP) is a new adapter here and a
model in :mod:`palaia_hub.targets.models`, registered in
:data:`palaia_hub.targets.adapters.ADAPTERS`.

**What a failure says about the call.** :class:`CallFailed` carries whether
the call reached the service: ``arrived=False`` when it certainly did not (no
connection, or the service answered "too many requests"), ``None`` when it
may have (a timeout, a broken connection, a server error). The service
retries a ``None`` only for kinds whose retries cannot act twice
(:attr:`~palaia_hub.targets.models.KindInfo.retry`).
"""

from __future__ import annotations

import asyncio
import json
from collections.abc import Awaitable, Callable
from dataclasses import dataclass, field
from typing import Any, Protocol
from urllib.parse import urlsplit

import httpx

from ...credentials.addresses import PrivateAddress, UnresolvedHost
from ...i18n import Text
from ...security.quiet_http_log import quiet_http_log
from ..framing import Forward
from ..ledger import TargetLedger
from ..models import KindInfo, TargetConfig
from ..texts import T

#: The most of a response body palaia reads (decoded). The rest is never
#: read: a target answering with a huge body cannot fill the hub's memory.
MAX_RESPONSE_BYTES = 256 * 1024


#: Headers about the body's bytes on the wire, not about what was read.
_WIRE_HEADERS = frozenset({"content-encoding", "content-length", "transfer-encoding"})

#: The whole call may take this many times its per-step timeout.
TOTAL_TIMEOUT_FACTOR = 2.0


class CallFailed(Exception):
    """One call did not succeed. ``str()`` is a plain-language line that
    never quotes a secret or the forwarded content.

    Attributes:
        arrived: ``False`` when the call certainly did not reach the
            service, ``None`` when it may have, ``True`` when it did (and
            something after it failed).
        permanent: no retry can help (a refused credential, a bad address).
        retry_after: seconds the service asked to wait, when it said.
        status: the HTTP status the service answered, when it answered.
    """

    def __init__(
        self,
        message: str | Text,
        *,
        arrived: bool | None,
        permanent: bool = False,
        retry_after: float | None = None,
        status: int | None = None,
    ) -> None:
        super().__init__(message)
        self.arrived = arrived
        self.permanent = permanent
        self.retry_after = retry_after
        self.status = status


@dataclass
class CallOutcome:
    """What one successful call did."""

    #: One line for the log and the dashboard.
    detail: str | Text
    #: Where to look at the run, when the service says (a session address).
    link: str | None = None
    #: The target's answer, when its kind can answer and palaia waited.
    reply: str | None = None


ClientFor = Callable[[bool], httpx.AsyncClient]
SecretFor = Callable[[str], str]
Sleep = Callable[[float], Awaitable[None]]


@dataclass
class CallContext:
    """Everything an adapter may use for one call."""

    target: TargetConfig
    #: The HTTP client: ``client(private_network)``.
    client: ClientFor
    #: A secret's value by name; raises :class:`CallFailed` when missing.
    secret: SecretFor
    ledger: TargetLedger
    #: Wait for the target's answer (Telegram), or only hand it over.
    wait_for_reply: bool = False
    sleep: Sleep | None = None
    #: Service base addresses by kind: the test seam for local fakes, never
    #: read from configuration.
    base_urls: dict[str, str] = field(default_factory=dict)


class Adapter(Protocol):
    """One kind of target."""

    info: KindInfo

    async def call(self, forward: Forward, context: CallContext) -> CallOutcome: ...


def host_of(url: str) -> str:
    return urlsplit(url).hostname or "?"


def _retry_after(response: httpx.Response) -> float | None:
    value = response.headers.get("retry-after")
    if value is None:
        return None
    try:
        return max(0.0, float(value))
    except ValueError:
        return None


async def send(
    client: httpx.AsyncClient,
    method: str,
    url: str,
    *,
    host: str,
    timeout: float,
    max_bytes: int = MAX_RESPONSE_BYTES,
    **kwargs: Any,
) -> httpx.Response:
    """One request, its failures translated into :class:`CallFailed`.

    ``timeout`` bounds each step (connecting, sending, every read), and
    twice ``timeout`` bounds the whole call, from connecting to the last
    byte read: a target that keeps sending slowly cannot hold the caller
    (the automation outbox has one worker). The whole-call limit is longer
    than one step, so a connection that cannot be made still fails as one
    (certainly not arrived) and not as a timeout. Of the answer's body at
    most ``max_bytes`` decoded bytes are read (none for ``0``); the returned
    response holds only those.

    ``host`` is what the messages name: never the full address, which may
    hold a credential (a Zapier hook address, say), and the HTTP library's
    own request log is muted for the same reason
    (:mod:`palaia_hub.security.quiet_http_log`).
    """
    try:
        # The HTTP library would log the full address, which may hold a
        # credential; the answer is read inside the same block.
        with quiet_http_log():
            async with asyncio.timeout(TOTAL_TIMEOUT_FACTOR * timeout):
                async with client.stream(method, url, timeout=timeout, **kwargs) as streamed:
                    body = bytearray()
                    if max_bytes > 0:
                        async for chunk in streamed.aiter_bytes():
                            body += chunk
                            if len(body) >= max_bytes:
                                break
                    # The body is decoded and cut already: the headers that
                    # describe the bytes on the wire no longer apply to it.
                    headers = [
                        (key, value)
                        for key, value in streamed.headers.multi_items()
                        if key.lower() not in _WIRE_HEADERS
                    ]
                    response = httpx.Response(
                        streamed.status_code,
                        headers=headers,
                        content=bytes(body[:max_bytes]),
                        request=streamed.request,
                    )
    except PrivateAddress:
        raise CallFailed(T.later("private", host=host), arrived=False, permanent=True) from None
    except UnresolvedHost:
        raise CallFailed(
            T.later("unreachable", host=host, error="no such name"), arrived=False
        ) from None
    except (httpx.ConnectError, httpx.ConnectTimeout, httpx.PoolTimeout) as exc:
        raise CallFailed(
            T.later("unreachable", host=host, error=type(exc).__name__), arrived=False
        ) from None
    except (httpx.TimeoutException, TimeoutError):
        raise CallFailed(T.later("timeout", host=host), arrived=None) from None
    except httpx.HTTPError:
        raise CallFailed(T.later("broken", host=host), arrived=None) from None
    return response


def check_status(response: httpx.Response, *, host: str) -> None:
    """Raise :class:`CallFailed` for anything but a 2xx answer."""
    status = response.status_code
    if 200 <= status < 300:
        return
    if 300 <= status < 400:
        raise CallFailed(
            T.later("redirect", host=host, status=status),
            arrived=True,
            permanent=True,
            status=status,
        )
    if status in (401, 403):
        raise CallFailed(
            T.later("auth", host=host, status=status), arrived=True, permanent=True, status=status
        )
    if status == 429:
        raise CallFailed(
            T.later("rate_limited", host=host),
            arrived=False,
            retry_after=_retry_after(response),
            status=status,
        )
    # palaia's own words only: what a service writes into its error answer
    # may echo a token or the forwarded text, and this line goes into the
    # log, the ``target.failed`` event, the REST answer and an automation's
    # delivery log.
    text = T.later("status", host=host, status=status)
    if status >= 500 or status == 408:
        raise CallFailed(text, arrived=None, retry_after=_retry_after(response), status=status)
    raise CallFailed(text, arrived=True, permanent=True, status=status)


def json_body(response: httpx.Response) -> dict[str, Any]:
    """The response as a JSON object, or ``{}``."""
    try:
        data: Any = json.loads(response.content[:MAX_RESPONSE_BYTES])
    except (ValueError, UnicodeDecodeError):
        return {}
    return data if isinstance(data, dict) else {}


__all__ = [
    "MAX_RESPONSE_BYTES",
    "Adapter",
    "CallContext",
    "CallFailed",
    "CallOutcome",
    "check_status",
    "host_of",
    "json_body",
    "send",
]
