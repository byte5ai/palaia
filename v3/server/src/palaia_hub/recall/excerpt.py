"""Fitting recalled notes into a budget by quoting their best passages.

``recall`` answers with note bodies, and a vault may hold notes of any
length, so the answer needs a bound (issue #1379). Two steps:

* :func:`share_budget` divides the budget: a note that needs less than an
  equal share gets what it needs, and what it leaves goes to the longer ones.
* :func:`excerpt` shortens one body to its share. It keeps whole paragraphs,
  the opening one first and then those that share most words with the query,
  puts them back in the note's own order and marks every gap. Only a single
  paragraph larger than the whole share is cut, and then between two words.
"""

from __future__ import annotations

import re
from collections.abc import Sequence

#: Marks text left out between two quoted passages.
GAP = "…"

_WORD = re.compile(r"\w+", re.UNICODE)
_BLANK_LINES = re.compile(r"\n[ \t]*\n+")

#: Query words shorter than this ("a", "of", "zu") say nothing about a passage.
_MIN_WORD_CHARS = 3


def share_budget(needs: Sequence[int], budget: int) -> list[int]:
    """What each of ``needs`` gets out of ``budget``, in the given order."""
    shares = [0] * len(needs)
    left = max(0, budget)
    by_need = sorted(range(len(needs)), key=lambda index: needs[index])
    for position, index in enumerate(by_need):
        shares[index] = min(needs[index], left // (len(by_need) - position))
        left -= shares[index]
    return shares


def excerpt(body: str, *, words: str, limit: int) -> tuple[str, bool]:
    """``body`` within ``limit`` characters, and whether anything was left out."""
    text = body.strip()
    if len(text) <= limit:
        return text, False
    blocks = _blocks(text)
    wanted = {w for w in _words(words) if len(w) >= _MIN_WORD_CHARS}
    order = sorted(
        range(len(blocks)),
        key=lambda index: (index != 0, -_score(blocks[index], wanted), index),
    )
    kept: set[int] = set()
    for index in order:
        if len(_join(blocks, kept | {index})) <= limit:
            kept.add(index)
    best = max(range(len(blocks)), key=lambda index: (_score(blocks[index], wanted), -index))
    if not kept:
        return _cut(blocks[best], limit), True
    if best not in kept and _score(blocks[best], wanted):
        # The passage that answers the question is too long to go in whole:
        # its beginning says more than any number of unrelated paragraphs.
        return _cut(blocks[best], limit), True
    return _join(blocks, kept), True


def _words(text: str) -> set[str]:
    return {word.casefold() for word in _WORD.findall(text)}


def _score(block: str, wanted: set[str]) -> int:
    """How many of the wanted words the block has, also inside longer words."""
    folded = block.casefold()
    return sum(1 for word in wanted if word in folded)


def _blocks(text: str) -> list[str]:
    """Paragraphs, a fenced code block being one, a heading with what follows."""
    blocks: list[str] = []
    fence = False
    joined = False
    for part in _BLANK_LINES.split(text):
        if (fence or joined) and blocks:
            blocks[-1] = f"{blocks[-1]}\n\n{part}"
        else:
            blocks.append(part)
        if sum(1 for line in part.splitlines() if line.lstrip().startswith("```")) % 2:
            fence = not fence
        joined = not fence and part.lstrip().startswith("#") and "\n" not in part.strip()
    return blocks


def _join(blocks: Sequence[str], kept: set[int]) -> str:
    parts: list[str] = []
    previous = -1
    for index in sorted(kept):
        if index != previous + 1:
            parts.append(GAP)
        parts.append(blocks[index].rstrip())
        previous = index
    if previous != len(blocks) - 1:
        parts.append(GAP)
    return "\n\n".join(parts)


def _cut(block: str, limit: int) -> str:
    room = max(0, limit - len(GAP) - 1)
    head = block[:room]
    if len(block) > room and " " in head:
        head = head[: head.rindex(" ")]
    return f"{head.rstrip()} {GAP}"


__all__ = ["GAP", "excerpt", "share_budget"]
