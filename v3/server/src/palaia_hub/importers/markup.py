"""Text helpers the note-app sources share: rewrite Markdown outside code.

A link or reference written inside a fenced code block or an inline code
span is an example, not a link (format spec §5.5 E2); every rewrite a
source does to a body goes through :func:`outside_code`.
"""

from __future__ import annotations

import re
from collections.abc import Callable

_FENCE_RE = re.compile(r"^[ \t]*(`{3,}|~{3,})")
#: An inline code span: a run of backticks, content, the same run again.
_CODE_SPAN_RE = re.compile(r"(`+)(?!`).*?(?<!`)\1(?!`)", re.DOTALL)


def outside_code(text: str, transform: Callable[[str], str]) -> str:
    """``text`` with ``transform`` applied to everything outside code.

    Fenced blocks (```` ``` ```` / ``~~~``, closed by a fence of the same
    character at least as long) and inline code spans pass through
    unchanged; an unclosed fence runs to the end of the text.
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


def _outside_spans(text: str, transform: Callable[[str], str]) -> str:
    parts: list[str] = []
    position = 0
    for match in _CODE_SPAN_RE.finditer(text):
        parts.append(transform(text[position : match.start()]))
        parts.append(match.group(0))
        position = match.end()
    parts.append(transform(text[position:]))
    return "".join(parts)


__all__ = ["outside_code"]
