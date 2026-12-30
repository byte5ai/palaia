"""What kind of reason an import report gives for leaving something out.

A report says in English, for agents and logs, exactly why each item was not
imported. The dashboard groups those lines and says the few kinds there are
in the person's own words; the exact line stays available as a detail.
"""

from __future__ import annotations

import re
from typing import Literal

ReasonKind = Literal[
    "changed",
    "duplicate",
    "missing",
    "failed",
    "outdated",
    "locked",
    "empty",
    "not_a_note",
    "unreadable",
    "not_memory",
    "other",
]

#: In order: the first that matches tells the kind.
_PATTERNS: tuple[tuple[ReasonKind, str], ...] = (
    ("changed", r"^imported before as "),
    # Before the others: it quotes the service's own words.
    ("failed", r"^could not be read: "),
    ("duplicate", r"^possible duplicate|same permalink as|same source item as|listed twice"),
    ("missing", r"did not return it"),
    ("outdated", r"superseded|expired on|stopped holding|holds until|forgotten"),
    ("unreadable", r": expected |is not bear's metadata"),
    ("locked", r"encrypted|locked|'s trash"),
    ("empty", r"nothing to import|\bis empty\b|\bhas no text\b|\bhas none\b|never filled in"),
    ("not_a_note", r"attachment|not a markdown|markdown (?:notes|pages) only|whiteboard"),
    (
        "unreadable",
        r"cannot decode|unparseable|could not read|cannot be read|not valid json|export again"
        r"|unsafe path|symbolic link|zip archive|zip entry|too large|over the",
    ),
    (
        "not_memory",
        r"not (?:part of|a|an|memory)\b.*|does not read this file|hidden folder|generated"
        r"|settings|metadata|index|not memory|read, not imported|\bignores\b",
    ),
)
_KINDS = tuple((kind, re.compile(pattern, re.IGNORECASE)) for kind, pattern in _PATTERNS)


def reason_kind(reason: str) -> ReasonKind:
    """The kind of a report's ``reason`` (or ``detail`` of an item not written)."""
    for kind, pattern in _KINDS:
        if pattern.search(reason):
            return kind
    return "other"


__all__ = ["ReasonKind", "reason_kind"]
