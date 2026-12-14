"""Text helpers the note-app sources share: rewrite Markdown outside code.

A link or reference written inside a fenced code block or an inline code
span is an example, not a link (format spec §5.5 E2); every rewrite a
source does to a body goes through :func:`outside_code`.
"""

from __future__ import annotations

import bisect
import re
from collections.abc import Callable

#: A code fence, also as the first thing in a list item (Logseq writes a
#: code block as ``- ```lang`` or indented below its bullet); a backtick
#: fence's info string holds no backtick (CommonMark), so ``- ```x``` y``
#: is inline code, not a fence. The run is possessive: a shorter run can
#: never pass the lookahead the whole run failed, and retrying each shorter
#: one rescans the line every time (quadratic in a line of backticks).
_FENCE_RE = re.compile(r"^[ \t]*(?:(?:[-*+]|\d{1,9}[.)])[ \t]+)?(`{3,}+(?!.*`)|~{3,})")
#: A whole run of backticks: an inline code span opens and closes with one.
_BACKTICK_RUN_RE = re.compile(r"`+")


def outside_code(text: str, transform: Callable[[str], str]) -> str:
    """``text`` with ``transform`` applied to everything outside code.

    Fenced blocks (```` ``` ```` / ``~~~``, also opened right after a list
    marker, closed by a fence of the same character at least as long) and
    inline code spans pass through unchanged; an unclosed fence runs to
    the end of the text.
    """
    out: list[str] = []
    segment: list[str] = []
    fence: str | None = None

    def flush() -> None:
        if segment:
            out.append(_outside_spans("\n".join(segment), transform))
            segment.clear()

    for line in text.split("\n"):
        marker = _FENCE_RE.match(line)
        if fence is not None:
            out.append(line)
            if marker and marker.group(1)[0] == fence[0] and len(marker.group(1)) >= len(fence):
                fence = None
            continue
        if marker:
            flush()
            fence = marker.group(1)
            out.append(line)
            continue
        segment.append(line)
    flush()
    return "\n".join(out)


def outside_spans(text: str, transform: Callable[[str], str]) -> str:
    """``text`` (no fenced code in it) with ``transform`` applied to
    everything outside its inline code spans."""
    return _outside_spans(text, transform)


def _outside_spans(text: str, transform: Callable[[str], str]) -> str:
    parts: list[str] = []
    position = 0
    for start, end in _code_spans(text):
        parts.append(transform(text[position:start]))
        parts.append(text[start:end])
        position = end
    parts.append(transform(text[position:]))
    return "".join(parts)


def _code_spans(text: str) -> list[tuple[int, int]]:
    """The ``(start, end)`` of each inline code span in ``text``, in order.

    CommonMark's rule: a span opens with a whole run of backticks and
    closes with the next run of exactly the same length; a run that no such
    run follows is plain text, and the search goes on after it. Each run is
    looked up once per length, so the work stays linear (n log n) in the
    text: a regex that searches for the closing run from every backtick
    rescans the rest of the text each time (issue #909).
    """
    runs = [(match.start(), match.end()) for match in _BACKTICK_RUN_RE.finditer(text)]
    by_length: dict[int, list[int]] = {}
    for index, (start, end) in enumerate(runs):
        by_length.setdefault(end - start, []).append(index)
    spans: list[tuple[int, int]] = []
    index = 0
    while index < len(runs):
        start, end = runs[index]
        same = by_length[end - start]
        later = bisect.bisect_right(same, index)
        if later == len(same):
            index += 1
            continue
        close = same[later]
        spans.append((start, runs[close][1]))
        index = close + 1
    return spans


__all__ = ["outside_code", "outside_spans"]
