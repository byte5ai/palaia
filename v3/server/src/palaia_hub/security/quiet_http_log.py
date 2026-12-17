"""Keep the HTTP library's own log away from requests that carry a secret.

``httpx`` logs every request's full address at INFO, and ``httpcore``
logs the headers it sends and receives at DEBUG. For a request the hub
makes with a credential that is the credential itself: a query-form key in
the credential gateway (SPEC-705), or an agent target's address that *is*
the credential (a Zapier, Make or n8n hook, issue #1103). Both journal
their traffic themselves, without a value.

:func:`quiet_http_log` mutes those records for the code it wraps, in that
task only: the HTTP library keeps logging every other request as before.
A logger's filters apply only to records created on that logger, not to
its children's, so every logger the HTTP library writes to is named.
"""

from __future__ import annotations

import contextvars
import logging
from collections.abc import Iterator
from contextlib import contextmanager

#: Set while a request that carries a secret is on its way, and while its
#: answer is read.
MUTED: contextvars.ContextVar[bool] = contextvars.ContextVar("palaia_quiet_http_log", default=False)


class _QuietHttpLog(logging.Filter):
    def filter(self, record: logging.LogRecord) -> bool:
        return not MUTED.get()


_FILTER = _QuietHttpLog()

HTTP_LOGGERS = (
    "httpx",
    "httpcore",
    "httpcore.connection",
    "httpcore.http11",
    "httpcore.http2",
    "httpcore.proxy",
    "httpcore.socks",
)

for _name in HTTP_LOGGERS:
    _logger = logging.getLogger(_name)
    if _FILTER not in _logger.filters:
        _logger.addFilter(_FILTER)


@contextmanager
def quiet_http_log() -> Iterator[None]:
    """Drop the HTTP library's log records made inside this block."""
    token = MUTED.set(True)
    try:
        yield
    finally:
        MUTED.reset(token)


__all__ = ["HTTP_LOGGERS", "MUTED", "quiet_http_log"]
