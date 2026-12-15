"""One spelling per request path (SPEC-705 gateway, RFC 3986 §6.2.2).

Binding prefixes, rules, daily limits, their ranking and the request the
gateway sends upstream all work on :func:`canonical_path`: the exact bytes the
hub's HTTP client (``httpx``) puts on the request line. Kept apart from the
engine so the credential models can refuse, when the owner saves it, a prefix
that could never match a path that can be sent.
"""

from __future__ import annotations

import re
import urllib.parse

import httpx

#: RFC 3986 §2.3: percent-encoded, these mean the same as themselves.
_UNRESERVED = frozenset("ABCDEFGHIJKLMNOPQRSTUVWXYZabcdefghijklmnopqrstuvwxyz0123456789-._~")
_ESCAPE = re.compile(r"%([0-9A-Fa-f]{2})")


def canonical_path(path: str) -> str:
    """The one spelling of ``path``: the exact bytes the gateway sends upstream.

    First RFC 3986 §6.2.2.1–2: an escaped unreserved character is decoded
    (``%61`` → ``a``, ``%7E`` → ``~``); every other escape gets upper-case
    hex (``%2b`` → ``%2B``). Then the path is encoded the way the hub's HTTP
    client encodes it on the wire, so a raw international character and its
    escape are one path (``/v1/ä`` and ``/v1/%c3%a4`` both become
    ``/v1/%C3%A4``, the bytes ``httpx`` sends for either). A provider reads
    every one of these spellings as the same path, so binding, rules, daily
    limits and their ranking must see it so too, and the provider gets
    exactly the path that was checked. The result is a fixed point: encoding
    it again changes nothing.

    Raises:
        ValueError: the path cannot be sent at all (a raw ``?`` or ``#``
            inside it, or no leading ``/``).
    """
    sent = _sent_path(_ESCAPE.sub(_normal_escape, path))
    # httpx keeps escapes as they come and writes its own in upper case; one
    # more pass only matters for an escape httpx itself produced around a
    # character it left alone, and keeps the fixed point honest.
    return _ESCAPE.sub(_normal_escape, sent)


def _normal_escape(match: re.Match[str]) -> str:
    char = chr(int(match.group(1), 16))
    return char if char in _UNRESERVED else "%" + match.group(1).upper()


def _sent_path(path: str) -> str:
    """The path as ``httpx`` puts it on the request line."""
    try:
        url = httpx.URL(scheme="https", host="palaia.invalid", path=path)
    except httpx.InvalidURL as exc:
        raise ValueError("not a path that can be sent") from exc
    return url.raw_path.decode("ascii")


def is_plain(path: str) -> bool:
    """No dot segments, raw or percent-encoded, no empty segment and no encoded slash or backslash.

    The gateway sends credentials only to such paths (an upstream that
    normalizes ``/v1/../admin`` or ``/v1//admin`` would otherwise receive a
    path outside the binding or past a rule), so a binding prefix or a rule
    must be one too, or it could never match (issue #965). ``path`` is
    canonical (:func:`canonical_path`).
    """
    lowered = path.lower()
    if "%2f" in lowered or "%5c" in lowered or "\\" in path or "//" in path:
        return False
    decoded = urllib.parse.unquote(path)
    return all(segment not in (".", "..") for segment in decoded.split("/"))


def path_matches(path: str, prefix: str) -> bool:
    """Whether ``path`` is ``prefix`` or below it (``/v1`` matches ``/v1/x``, not ``/v1x``).

    ``path`` is canonical (:func:`parse_target`); ``prefix`` is made so here,
    so a prefix the owner wrote with an escape, or with an international
    character raw, means what it says.
    """
    canonical = _canonical_prefix(prefix)
    if canonical is None:
        return False
    if canonical == "/" or path == canonical:
        return True
    return path.startswith(canonical if canonical.endswith("/") else canonical + "/")


def _canonical_prefix(prefix: str) -> str | None:
    """``prefix`` in the spelling :func:`canonical_path` gives, or ``None``
    when it could never match a path that can be sent."""
    try:
        return canonical_path(prefix)
    except ValueError:
        return None


def prefix_rank(prefix: str) -> int:
    """How specific ``prefix`` is: the length of its canonical spelling.

    Ranked by what is compared and sent, never by how the owner typed it:
    ``/v1/ä`` (5 characters raw) is the same prefix as ``/v1/%C3%A4``, and
    must rank above ``/v1/`` by the same margin either way.
    """
    canonical = _canonical_prefix(prefix)
    return len(canonical) if canonical is not None else -1


__all__ = ["canonical_path", "is_plain", "path_matches", "prefix_rank"]
