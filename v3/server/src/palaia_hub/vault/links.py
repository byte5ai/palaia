"""Wikilink scanning and target rewriting.

Only what the engine needs to keep identity intact: find ``[[target]]`` /
``![[target]]`` occurrences and rewrite their *target* part while preserving
``#anchor`` and ``|display`` exactly as the author wrote them (format spec
§4.2 step 3, §5.2, §5.3). Relation/observation *semantics* are SPEC-103's.

Code is never rewritten: fenced blocks (``` / ~~~) and inline code spans are
skipped, a deliberately conservative subset of the format spec's E2
exclusion — rewriting a link inside a user's code sample would corrupt
content the engine does not own. Four-space-indented code blocks are *not*
excluded here on purpose: indistinguishable from nested list items without
block-level parsing, and missing a nested ``- [[Target]]`` during a rename
would leave a dangling backlink, which is the worse failure.
"""

from __future__ import annotations

import re
from collections.abc import Callable, Iterator
from dataclasses import dataclass

_LINK_RE = re.compile(r"(?P<embed>!)?\[\[(?P<inner>[^\[\]\n]*)\]\]")
_FENCE_RE = re.compile(r"^\s{0,3}(?P<fence>`{3,}|~{3,})")
_PATH_TARGET_RE = re.compile(
    r"(?P<before>(?:memory://)?/?)(?P<path>.*?)(?P<after>(?:\.md)?\\?)", re.IGNORECASE | re.DOTALL
)
_INLINE_CODE_RE = re.compile(r"`[^`\n]*`")


@dataclass(frozen=True, slots=True)
class WikiLink:
    """One ``[[target#anchor|display]]`` occurrence in a note body."""

    line: int
    target: str
    anchor: str | None
    display: str | None
    embed: bool
    start: int
    end: int
    escaped: bool = False
    """Written ``[[target\\|display]]``: inside a table the pipe of a link is
    escaped, as Obsidian does it."""

    @property
    def text(self) -> str:
        """Render the link back to its source form."""
        inner = self.target
        if self.anchor is not None:
            inner = f"{inner}#{self.anchor}"
        if self.display is not None:
            inner = f"{inner}{'\\' if self.escaped else ''}|{self.display}"
        return f"{'!' if self.embed else ''}[[{inner}]]"


def _split_inner(inner: str) -> tuple[str, str | None, str | None, bool]:
    display: str | None = None
    anchor: str | None = None
    escaped = False
    if "|" in inner:
        inner, display = inner.split("|", 1)
        escaped = inner.endswith("\\")
        inner = inner.removesuffix("\\")
    if "#" in inner:
        inner, anchor = inner.split("#", 1)
    return inner, anchor, display, escaped


def _code_free_lines(text: str) -> Iterator[tuple[int, int, str]]:
    """Yield ``(line_number, offset, line)`` for lines outside code blocks."""
    offset = 0
    fence: str | None = None
    for number, line in enumerate(text.split("\n"), start=1):
        stripped_match = _FENCE_RE.match(line)
        if fence is not None:
            if stripped_match and stripped_match.group("fence")[0] == fence[0]:
                fence = None
            offset += len(line) + 1
            continue
        if stripped_match:
            fence = stripped_match.group("fence")
            offset += len(line) + 1
            continue
        yield number, offset, line
        offset += len(line) + 1


def _masked(line: str) -> str:
    """Blank out inline code spans so links inside them are not matched."""
    return _INLINE_CODE_RE.sub(lambda match: " " * len(match.group(0)), line)


def iter_links(text: str) -> Iterator[WikiLink]:
    """Yield every wikilink/embed in ``text`` outside code."""
    for number, offset, line in _code_free_lines(text):
        for match in _LINK_RE.finditer(_masked(line)):
            target, anchor, display, escaped = _split_inner(match.group("inner"))
            yield WikiLink(
                line=number,
                target=target.strip(),
                anchor=anchor,
                display=display,
                embed=match.group("embed") is not None,
                start=offset + match.start(),
                end=offset + match.end(),
                escaped=escaped,
            )


#: What a link to a file that is no note shows, by the file's ending: the
#: files Obsidian shows in place.
_ATTACHMENT_KINDS = {
    **dict.fromkeys(
        ("png", "jpg", "jpeg", "gif", "svg", "webp", "avif", "bmp", "heic", "tif", "tiff"),
        "image",
    ),
    **dict.fromkeys(("mp3", "wav", "m4a", "ogg", "oga", "opus", "flac", "3gp"), "audio"),
    **dict.fromkeys(("mp4", "mov", "mkv", "webm", "ogv"), "video"),
    **dict.fromkeys(("pdf", "canvas", "base"), "file"),
}


def attachment_kind(target: str) -> str | None:
    """``image``, ``audio``, ``video`` or ``file`` for a link target that
    names an attachment, ``None`` for one that names a note."""
    _, dot, ending = target.strip().rpartition(".")
    return _ATTACHMENT_KINDS.get(ending.lower()) if dot else None


def path_forms(path: str) -> Iterator[str]:
    """How a link can name the note at ``path`` by its path, lowercased and
    without the suffix: ``a/b/c.md`` as ``a/b/c``, ``b/c`` and ``c``."""
    parts = path.removesuffix(".md").lower().split("/")
    for start in range(len(parts)):
        yield "/".join(parts[start:])


def split_path_target(target: str) -> tuple[str, str, str]:
    """A link target as ``(before, path, after)``: what surrounds the path in
    the author's spelling is a scheme or slash, and ``.md`` or the backslash
    that a link inside a table has before its ``|``."""
    match = _PATH_TARGET_RE.fullmatch(target)
    if match is None:  # pragma: no cover - every part may be empty
        return "", target, ""
    return match.group("before"), match.group("path"), match.group("after")


def rewrite_targets(text: str, resolve: Callable[[str], str | None]) -> tuple[str, int]:
    """Rewrite link targets via ``resolve``; return ``(new_text, count)``.

    ``resolve`` receives a link target as written and returns its replacement,
    or ``None`` to leave the link untouched. Anchors and display text are
    preserved verbatim.
    """
    links = [link for link in iter_links(text)]
    replacements: list[tuple[int, int, str]] = []
    for link in links:
        replacement = resolve(link.target)
        if replacement is None or replacement == link.target:
            continue
        rewritten = WikiLink(
            line=link.line,
            target=replacement,
            anchor=link.anchor,
            display=link.display,
            embed=link.embed,
            start=link.start,
            end=link.end,
            escaped=link.escaped,
        )
        replacements.append((link.start, link.end, rewritten.text))
    if not replacements:
        return text, 0
    out: list[str] = []
    cursor = 0
    for start, end, value in replacements:
        out.append(text[cursor:start])
        out.append(value)
        cursor = end
    out.append(text[cursor:])
    return "".join(out), len(replacements)


def link_changes(before: str, after: str) -> dict[str, str] | None:
    """What a link update changed: ``{target before: target after}``, or
    ``None`` when the two texts differ in more than their links' targets."""
    if rewrite_targets(before, lambda _: "\0")[0] != rewrite_targets(after, lambda _: "\0")[0]:
        return None
    changes: dict[str, str] = {}
    for old, new in zip(iter_links(before), iter_links(after), strict=True):
        if changes.setdefault(old.target, new.target) != new.target:
            return None
    return {old: new for old, new in changes.items() if old != new}
