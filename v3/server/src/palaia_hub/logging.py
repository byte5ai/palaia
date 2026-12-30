"""Structured logging for the hub, with mandatory secret redaction.

Two output formats (human-readable default, JSON opt-in), per-component log
levels via the standard logging hierarchy (``palaia_hub.<component>``), and
a filter that redacts anything that looks like a token/key/secret/password
before it reaches a handler — tokens must never appear in log output. A
second filter drops the MCP library's false error report for a session a
client ended (:class:`SessionEndFilter`). A third keeps the values of a badly
formed tool call out of FastMCP's lines (:class:`ArgumentValueFilter`).
"""

from __future__ import annotations

import json
import logging
import re
import sys
import traceback
from typing import Any

import anyio
from pydantic import ValidationError

from .config import HubConfig

ROOT_LOGGER_NAME = "palaia_hub"

REDACTED = "***REDACTED***"

# `Authorization: Bearer <token>` (and bare `Bearer <token>`) mentions.
_BEARER_RE = re.compile(r"(?i)\bBearer\s+[A-Za-z0-9\-_.=]{8,}")

# `key=value` / `key: value` / `key="value"` where the key name looks
# secret-ish (token, api key, secret, password, authorization header, ...).
_KV_SECRET_RE = re.compile(
    r"(?i)\b(token|api[_-]?key|secret|password|authorization)\b"
    r"(\s*[:=]\s*)"
    r"(\"|')?"
    r"([^\s\"',}]{3,})"
    r"(\3)?"
)

# The OAuth 2.1 credential parameter names (SPEC-203). Kept as a second
# pattern rather than folded into the alternation above because these are
# exact, whole-word parameter names rather than secret-ish substrings — and
# because `code` in particular must NOT match inside an innocent
# `status_code=404` (it does not: `_` is a word character, so `\bcode\b`
# cannot match the tail of `status_code`).
#
# These names travel in query strings and form bodies, which is exactly why
# no handler in `palaia_hub.oauth.routes` logs a request line at all. This
# filter is the second line of defense, not the first.
# The separator group deliberately absorbs a closing quote after the key
# name, so a JSON body (`{"refresh_token": "..."}`) is covered as well as a
# query string (`refresh_token=...`) — token responses are JSON, and a log
# line that echoed one would otherwise slip through.
#
# SPEC-502 finding: ``session_secret`` — the credential the session
# directory mints (SPEC-402) and the messenger authenticates every send
# with — matched *none* of the patterns above. ``\bsecret\b`` cannot match
# inside ``session_secret`` (``_`` is a word character), so a log line
# reading ``session_secret=...`` passed through untouched. It is named
# explicitly here, with its siblings, rather than by loosening ``secret``
# into a substring match: a substring rule would also mask
# ``secret_hash=``/``has_secret=True``, which are exactly the diagnostics an
# operator needs to read.
_OAUTH_SECRET_RE = re.compile(
    r"(?i)\b(code|code_verifier|client_secret|refresh_token|access_token|id_token"
    r"|assertion|session|csrf_token|session_secret|secret_half|token_secret)\b"
    r"([\"']?\s*[:=]\s*)"
    r"([\"'])?"
    r"([^\s\"',}&]{3,})"
    r"(\3)?"
)


# Issue #411: a Telegram bot token is `<bot id>:<35-char secret>` and it
# travels in the URL *path* (`/bot<token>/sendMessage`) — the one place none
# of the patterns above look, because there is no key name next to it and no
# `Bearer` in front of it. Matched by shape instead, which is safe here: the
# `\d{6,}:` prefix followed by 20+ token characters is not something an
# ordinary diagnostic line contains. `palaia_hub.telegram.api` scrubs the
# same shape before raising, so this is the second line of defense there,
# and the first for anything that logs a URL it built itself.
#
# No word boundaries on purpose — see the same pattern in
# `palaia_hub.telegram.api`: `\b` matches at neither end of
# `…/bot123456789:AAH…/sendMessage`, which is the only place this ever
# actually appears.
_TELEGRAM_TOKEN_RE = re.compile(r"\d{6,}:[A-Za-z0-9_-]{20,}")


# SPEC-701: provider API keys and palaia's own client tokens, matched by
# their published shapes, because an AI tool's or a provider's error text can
# echo one with no key name in front of it (`key=sk-ant-…`, a pasted
# `plt_…` in a message). Each prefix is distinctive enough that an ordinary
# diagnostic line never contains it: Anthropic `sk-ant-…`, OpenAI `sk-…` /
# `sk-proj-…`, xAI `xai-…`, Google `AIza…`, palaia `plt_<id>.<secret>`.
_KEY_SHAPE_RE = re.compile(
    r"\b(?:sk-[A-Za-z0-9_-]{20,}|xai-[A-Za-z0-9_-]{20,}|AIza[0-9A-Za-z_-]{30,}"
    r"|plt_[A-Za-z0-9_-]{8,}\.[A-Za-z0-9_-]{16,})"
)


def _mask(match: re.Match[str]) -> str:
    quote = match.group(3) or ""
    return f"{match.group(1)}{match.group(2)}{quote}{REDACTED}{quote}"


def redact(message: str) -> str:
    """Return ``message`` with any token/key/secret-shaped substrings masked."""
    message = _BEARER_RE.sub(f"Bearer {REDACTED}", message)
    message = _KV_SECRET_RE.sub(_mask, message)
    message = _OAUTH_SECRET_RE.sub(_mask, message)
    message = _TELEGRAM_TOKEN_RE.sub(REDACTED, message)
    message = _KEY_SHAPE_RE.sub(REDACTED, message)
    return message


class RedactionFilter(logging.Filter):
    """Logging filter that redacts secrets from the fully-formatted message.

    Formats the record eagerly (``record.getMessage()``), redacts the
    result, and — if anything changed — replaces ``record.msg`` with the
    redacted string and clears ``record.args`` so later formatting (by a
    ``Formatter``) does not re-apply ``%``-substitution to already-formatted
    text.
    """

    def filter(self, record: logging.LogRecord) -> bool:
        try:
            message = record.getMessage()
        except Exception:  # pragma: no cover - malformed log call
            return True
        redacted = redact(message)
        if redacted != message:
            record.msg = redacted
            record.args = ()
        return True


#: The MCP library's streamable-HTTP transport, which every ``/mcp/...``
#: mount runs on.
MCP_TRANSPORT_LOGGER_NAME = "mcp.server.streamable_http"

_SESSION_END_MESSAGE = "Error in standalone SSE writer"


class SessionEndFilter(logging.Filter):
    """Drops the MCP library's error report for a session a client ended (issue #627).

    A client that ends its session sends ``DELETE``. In ``mcp`` 1.x the
    transport's ``terminate()`` then closes the stream that feeds the
    client's open event stream (``GET``) while that stream's writer task is
    still waiting on it, so the writer's ``async for`` raises
    :class:`anyio.ClosedResourceError` instead of ending, and the library
    logs "Error in standalone SSE writer" with a traceback at ERROR. That
    is one error and one traceback in the hub's log for every session a
    client ends normally.

    ``mcp`` 2.x treats exactly this case as session teardown and logs
    nothing (modelcontextprotocol/python-sdk#2838, not on the 1.x line).
    ``fastmcp`` 3.x requires ``mcp`` < 2, so the hub drops the same record
    here. Only this pairing of message and exception is dropped; the same
    message with any other exception still reaches the log.
    """

    def filter(self, record: logging.LogRecord) -> bool:
        if record.msg != _SESSION_END_MESSAGE or record.exc_info is None:
            return True
        return not isinstance(record.exc_info[1], anyio.ClosedResourceError)


#: FastMCP's loggers that see the arguments of a call. A logger's filters
#: apply only to records created on that logger, so each one is named.
ARGUMENT_LOGGER_NAMES = (
    "fastmcp.server.server",
    "fastmcp.server.mixins.mcp_operations",
    "fastmcp.prompts.function_prompt",
)

_INVALID_ARGUMENTS_MESSAGE = "Invalid arguments for tool %r: %s"
#: The MCP library writes these to the root logger, already formatted.
_INVALID_MESSAGE_PREFIXES = (
    "Failed to validate request",
    "Failed to validate notification",
    "Message that failed validation",
)
_LEFT_OUT = "values left out"


def _exception_chain(error: BaseException | None) -> list[BaseException]:
    chain: list[BaseException] = []
    waiting = [error]
    while waiting:
        found = waiting.pop(0)
        if found is None or any(found is seen for seen in chain):
            continue
        chain.append(found)
        waiting.append(found.__cause__ or found.__context__)
        if isinstance(found, BaseExceptionGroup):
            waiting.extend(found.exceptions)
    return chain


def _traceback_without_texts(chain: list[BaseException]) -> str:
    """The tracebacks of ``chain``, innermost first, each with its exception's
    type in place of its text."""
    return "\n".join(
        "".join(traceback.format_tb(error.__traceback__)) + f"{type(error).__name__} ({_LEFT_OUT})"
        for error in reversed(chain)
    )


class ArgumentValueFilter(logging.Filter):
    """Keeps what a caller sent out of the lines about a bad call (issue #1427).

    pydantic's report on arguments that do not fit quotes them, and FastMCP
    logs that report: as a list in its own line, as the text of an exception
    in a traceback, and, for a message that is no valid request at all, as
    text on the root logger. A tool may take a password or a key, and no
    pattern in :func:`redact` recognizes those. The line keeps the tool, the
    argument's name and the kind of problem. pydantic's own sentence goes
    too, because it can quote the value as well.
    """

    def filter(self, record: logging.LogRecord) -> bool:
        message = record.msg
        args = record.args
        if not isinstance(message, str):
            return True
        if message == _INVALID_ARGUMENTS_MESSAGE and isinstance(args, tuple) and len(args) == 2:
            record.args = (args[0], self._problems(args[1]))
        elif "Handler called: " in message and isinstance(args, tuple) and len(args) == 2:
            given = args[1]
            record.args = (args[0], sorted(given) if isinstance(given, dict) else _LEFT_OUT)
        else:
            for prefix in _INVALID_MESSAGE_PREFIXES:
                if message.startswith(prefix):
                    record.msg = f"{prefix} ({_LEFT_OUT})"
                    record.args = ()
        if record.exc_info:
            chain = _exception_chain(record.exc_info[1])
            if any(isinstance(error, ValidationError) for error in chain):
                try:
                    text = record.getMessage()
                except (TypeError, ValueError):
                    # Arguments that do not fit the message: logging itself
                    # would only print a complaint, so this does not raise.
                    text = str(record.msg)
                record.msg = f"{text}\n{_traceback_without_texts(chain)}"
                record.args = ()
                record.exc_info = None
                record.exc_text = None
        return True

    @staticmethod
    def _problems(detail: object) -> str:
        if not isinstance(detail, list):
            return _LEFT_OUT
        try:
            problems = [
                f"{problem['loc'][0] if problem['loc'] else 'arguments'}: {problem['type']}"
                for problem in detail
            ]
        except (KeyError, IndexError, TypeError):
            return _LEFT_OUT
        return f"{', '.join(problems)} ({_LEFT_OUT})"


def _install_argument_value_filter() -> None:
    # `None` is the root logger.
    for name in (*ARGUMENT_LOGGER_NAMES, None):
        target = logging.getLogger(name)
        for existing in [f for f in target.filters if isinstance(f, ArgumentValueFilter)]:
            target.removeFilter(existing)
        target.addFilter(ArgumentValueFilter())


#: The logger uvicorn writes its access lines to.
ACCESS_LOGGER_NAME = "uvicorn.access"


class AccessQueryFilter(logging.Filter):
    """Drops the query from uvicorn's access lines (issue #1044).

    A query can hold an authorization code and ``state`` (the return from
    an outside server's sign-in, SPEC-706, and the hub's own provider
    sign-in), which no log line may keep. uvicorn writes ``"%s - "%s %s
    HTTP/%s" %d`` with the path and query as its third value; only the path
    is kept. The hub runs uvicorn without a logging configuration, so these
    lines reach no handler today; this keeps them clean wherever one is
    added later.
    """

    def filter(self, record: logging.LogRecord) -> bool:
        args = record.args
        if isinstance(args, tuple) and len(args) >= 3 and isinstance(args[2], str):
            record.args = (*args[:2], args[2].split("?", 1)[0], *args[3:])
        return True


def _install_access_query_filter() -> None:
    access_logger = logging.getLogger(ACCESS_LOGGER_NAME)
    for existing in [f for f in access_logger.filters if isinstance(f, AccessQueryFilter)]:
        access_logger.removeFilter(existing)
    access_logger.addFilter(AccessQueryFilter())


def _install_session_end_filter() -> None:
    transport_logger = logging.getLogger(MCP_TRANSPORT_LOGGER_NAME)
    for existing in [f for f in transport_logger.filters if isinstance(f, SessionEndFilter)]:
        transport_logger.removeFilter(existing)
    transport_logger.addFilter(SessionEndFilter())


class JsonFormatter(logging.Formatter):
    """Renders a log record as a single JSON object per line."""

    def format(self, record: logging.LogRecord) -> str:
        payload: dict[str, Any] = {
            "timestamp": self.formatTime(record, "%Y-%m-%dT%H:%M:%S%z"),
            "level": record.levelname,
            "logger": record.name,
            "message": record.getMessage(),
        }
        if record.exc_info:
            payload["exc_info"] = self.formatException(record.exc_info)
        return json.dumps(payload)


_HUMAN_FORMAT = "%(asctime)s %(levelname)-8s %(name)s: %(message)s"

_LEVELS: dict[str, int] = {
    "debug": logging.DEBUG,
    "info": logging.INFO,
    "warning": logging.WARNING,
    "error": logging.ERROR,
}


def setup_logging(config: HubConfig, *, component_levels: dict[str, str] | None = None) -> None:
    """Configure the ``palaia_hub`` logger tree from ``config``.

    Idempotent: safe to call more than once (e.g. from tests) — it replaces
    the root handler each time rather than accumulating duplicates.

    Args:
        config: hub config; ``log_level``/``log_format`` set the default.
        component_levels: optional per-component overrides, e.g.
            ``{"vault": "debug"}`` sets ``palaia_hub.vault`` to DEBUG while
            everything else stays at ``config.log_level``.
    """
    root = logging.getLogger(ROOT_LOGGER_NAME)
    root.handlers.clear()
    root.filters.clear()

    handler = logging.StreamHandler(sys.stdout)
    formatter = JsonFormatter() if config.log_format == "json" else logging.Formatter(_HUMAN_FORMAT)
    handler.setFormatter(formatter)
    handler.addFilter(RedactionFilter())

    root.addHandler(handler)
    root.setLevel(_LEVELS[config.log_level])
    root.propagate = False

    for component, level in (component_levels or {}).items():
        logging.getLogger(f"{ROOT_LOGGER_NAME}.{component}").setLevel(_LEVELS[level])

    _install_session_end_filter()
    _install_access_query_filter()
    _install_argument_value_filter()
