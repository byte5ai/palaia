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

import json
from collections.abc import Awaitable, Callable
from dataclasses import dataclass, field
from typing import Any, Protocol
from urllib.parse import urlsplit

import httpx

from ...credentials.addresses import PrivateAddress, UnresolvedHost
from ..framing import Forward
from ..ledger import TargetLedger
from ..models import KindInfo, TargetConfig
from ..texts import T

#: The longest piece of a service's own error message palaia repeats.
MAX_SERVICE_MESSAGE = 300

#: The most of a response body palaia reads.
MAX_RESPONSE_BYTES = 256 * 1024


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
        message: str,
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
    detail: str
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


def service_message(response: httpx.Response) -> str:
    """The service's own error message, when it sent one, clipped."""
    try:
        data: Any = json.loads(response.content[:MAX_RESPONSE_BYTES])
    except (ValueError, UnicodeDecodeError):
        return ""
    message: Any = None
    if isinstance(data, dict):
        error = data.get("error")
        if isinstance(error, dict):
            message = error.get("message") or error.get("code")
        elif isinstance(error, str):
            message = error
        if message is None:
            message = data.get("message")
    if not isinstance(message, str):
        return ""
    text = " ".join(message.split())
    return text[:MAX_SERVICE_MESSAGE]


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
    **kwargs: Any,
) -> httpx.Response:
    """One request, its failures translated into :class:`CallFailed`.

    ``host`` is what the messages name: never the full address, which may
    hold a credential (a Zapier hook address, say).
    """
    try:
        response = await client.request(method, url, timeout=timeout, **kwargs)
    except PrivateAddress:
        raise CallFailed(T("private", host=host), arrived=False, permanent=True) from None
    except UnresolvedHost:
        raise CallFailed(T("unreachable", host=host, error="no such name"), arrived=False) from None
    except (httpx.ConnectError, httpx.ConnectTimeout, httpx.PoolTimeout) as exc:
        raise CallFailed(
            T("unreachable", host=host, error=type(exc).__name__), arrived=False
        ) from None
    except httpx.TimeoutException:
        raise CallFailed(T("timeout", host=host), arrived=None) from None
    except httpx.HTTPError:
        raise CallFailed(T("broken", host=host), arrived=None) from None
    return response


def check_status(response: httpx.Response, *, host: str) -> None:
    """Raise :class:`CallFailed` for anything but a 2xx answer."""
    status = response.status_code
    if 200 <= status < 300:
        return
    if 300 <= status < 400:
        raise CallFailed(
            T("redirect", host=host, status=status), arrived=True, permanent=True, status=status
        )
    if status in (401, 403):
        raise CallFailed(
            T("auth", host=host, status=status), arrived=True, permanent=True, status=status
        )
    if status == 429:
        raise CallFailed(
            T("rate_limited", host=host),
            arrived=False,
            retry_after=_retry_after(response),
            status=status,
        )
    message = service_message(response)
    text = (
        T("status_said", host=host, status=status, message=message)
        if message
        else T("status", host=host, status=status)
    )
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
    "MAX_SERVICE_MESSAGE",
    "Adapter",
    "CallContext",
    "CallFailed",
    "CallOutcome",
    "check_status",
    "host_of",
    "json_body",
    "send",
    "service_message",
]
