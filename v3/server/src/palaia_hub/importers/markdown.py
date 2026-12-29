"""The generic Markdown-folder importer every Markdown source profile uses (#740).

Most memories people bring along are Markdown files, but each tool writes its
own dialect: folder layout, link syntax, metadata syntax, entry delimiters,
timestamps. A *profile* (one ``<tool>_source.py`` module, one registered
source) knows its tool's dialect and turns the tool's files into
:class:`Doc` s; this module does everything the profiles share:

- :func:`read_note` / :func:`absorb_frontmatter` — YAML frontmatter split
  and mapped onto palaia's keys (title, tags, aliases, type); keys palaia
  gives a meaning of its own (``scope``, ``status``, ``origin``, …) move to
  ``import.source_<key>`` so a source value never changes access or
  lifecycle semantics; every other key is kept verbatim (format spec §2);
- :func:`inline_tags` — ``#tags`` in the text, for note apps where an inline
  tag is a tag of the note (palaia reads note tags from frontmatter only);
- :class:`LinkIndex` / :func:`rewrite_links` — links between imported notes
  rewritten to the target's new permalink (``[[imported/obsidian/note-…|Note]]``),
  which resolves in the vault (exact permalink, §3.2) and, as a path from
  the vault root, in Obsidian too; Markdown links to imported notes become
  wikilinks, because palaia's graph reads wikilinks only (§5);
- :class:`MarkdownSource` — the ``map`` every profile shares: collect,
  build each item with :func:`~.compose.build_item` (permalink, provenance,
  original times, writer-safe title), rewrite links, in source order.

Profiles stay pure (no filesystem, network or vault access), like every
import source (SPEC-111 "Import core").
"""

from __future__ import annotations

import dataclasses
import hashlib
import posixpath
import re
from collections.abc import Callable, Iterable, Iterator, Mapping, Sequence
from dataclasses import dataclass, field
from datetime import date, datetime
from typing import Any
from urllib.parse import unquote

from palaia_hub.vault import frontmatter as fm

from .compose import build_item, nfc
from .items import SourceItem, path_sort_key
from .markup import outside_spans
from .models import Destination, ImportOptions, MappedNote, SkippedItem
from .timestamps import SourceTimes, source_times

#: Note types with a defined meaning in palaia (format spec §6); a source
#: ``type`` outside this set is kept as ``import.source_type`` instead.
TAXONOMY_TYPES = frozenset({"note", "decision", "rule", "process", "person", "project"})

#: Frontmatter keys palaia gives a meaning of its own (access scope,
#: lifecycle, inbox, identity, attribution). A source's value for one of
#: them is kept as ``import.source_<key>`` rather than applied.
SEMANTIC_KEYS = frozenset({"permalink", "origin", "scope", "status", "capture_id", "schema"})

#: Keys :func:`absorb_frontmatter` maps itself.
_MAPPED_KEYS = frozenset({"title", "tags", "tag", "aliases", "alias", "type", "import"})

MARKDOWN_SUFFIXES = frozenset({".md", ".markdown"})

NOT_A_NOTE_REASON = "not a Markdown note; this import takes Markdown notes only"
EMPTY_REASON = "empty file; nothing to import"
MALFORMED_REASON = (
    f"frontmatter fence present but unparseable ({fm.UNREADABLE_CAUSES}); "
    f"fix the source YAML and re-run"
)

_FENCE_RE = re.compile(r"(`{3,}|~{3,})(.*)$")
#: A list-item marker (``-``, ``+``, ``*``, ``1.``, ``1)``) and the spaces
#: after it, at the start of a line's remaining text.
_LIST_MARKER_RE = re.compile(r"( *)([-+*]|\d{1,9}[.)])( +|$)")
_THEMATIC_BREAK_RE = re.compile(r" {0,3}([-*_])(?: *\1){2,} *$")
_INLINE_CODE_RE = re.compile(r"`[^`\n]*`")
# Obsidian's tag rule (help.obsidian.md "Tags"): letters, digits, `_`, `-`,
# `/`, at least one non-digit, no spaces; a tag starts after whitespace.
_INLINE_TAG_RE = re.compile(r"(?<![^\s(])#(?P<tag>[\w/-]*[^\W\d][\w/-]*)")
_WIKI_RE = re.compile(r"(?P<bang>!?)\[\[(?P<inner>[^\[\]\n]+?)\]\]")
_MDLINK_RE = re.compile(
    r"(?P<bang>!?)\[(?P<text>[^\[\]\n]*)\]"
    r"\((?P<href><[^<>\n]+>|[^()\s]+)(?P<title>\s+(?:\"[^\"\n]*\"|'[^'\n]*'))?\)"
)
_SCHEME_RE = re.compile(r"^[a-zA-Z][a-zA-Z0-9+.-]*:")


# ----------------------------------------------------------------- documents


@dataclass(slots=True)
class Doc:
    """One note a profile found, before the shared mapping.

    ``path`` is the source path (the identity unless ``key`` is set: one
    entry of a file that holds several); ``display_path`` the readable path
    the permalink is built from when it differs (a Codex rollout summary
    without its time prefix). ``link_names`` are the names other notes of the same source use to
    link here (file name, page name, aliases); ``linkable=False`` for split
    entries, which no link can address.
    """

    item: SourceItem
    title: str
    body: str
    key: str | None = None
    display_path: str | None = None
    note_type: str = "note"
    tags: list[str] = field(default_factory=list)
    aliases: list[str] = field(default_factory=list)
    frontmatter: dict[str, Any] = field(default_factory=dict)
    provenance: dict[str, Any] = field(default_factory=dict)
    times: SourceTimes | None = None
    link_names: list[str] = field(default_factory=list)
    linkable: bool = True
    #: ``None`` follows the user's choice, then the source's default.
    destination: Destination | None = None
    #: Capture only: the ``[why]`` and ``[source]`` lines.
    why: str | None = None
    source_line: str | None = None
    #: Blocks other notes can reference by a source-specific key (a Logseq
    #: block uuid): key -> (palaia block anchor, what a reference shows of it).
    blocks: dict[str, tuple[str, str]] = field(default_factory=dict)

    @property
    def path(self) -> str:
        return self.item.path


@dataclass(frozen=True, slots=True)
class NoteFile:
    """A Markdown file split into frontmatter and body."""

    frontmatter: dict[str, Any]
    body: str
    malformed: bool


def read_note(item: SourceItem) -> NoteFile:
    """Split ``item`` into YAML frontmatter and body (LF line endings)."""
    parsed = fm.parse(item.text)
    return NoteFile(frontmatter=parsed.frontmatter, body=parsed.body, malformed=parsed.malformed)


def split_unreadable(item: SourceItem) -> tuple[str | None, str]:
    """``(header, body)`` of a note whose frontmatter cannot be read: the raw
    text between its fences, ``None`` when the first fence never closes (the
    whole file is text then)."""
    text = fm.normalize_newlines(item.text)
    lines = text.split("\n")
    for number, line in enumerate(lines[1:], start=1):
        if line.strip() == fm.FENCE:
            return "\n".join(lines[1:number]), "\n".join(lines[number + 1 :]).lstrip("\n")
    return None, text


def _plain_title(header: str) -> str | None:
    """The value of a plain ``title:`` line of an unreadable header (``title:
    Project: Alpha``); ``None`` for a template or block marker."""
    for line in header.split("\n"):
        if not line.startswith("title:"):
            continue
        value = line.removeprefix("title:").strip()
        if len(value) >= 2 and value[0] == value[-1] and value[0] in "\"'":
            value = value[1:-1].strip()
        if value and value[0] not in "{[|>&*!\"'" and "{{" not in value:
            return value
        return None
    return None


def _with_header(body: str, header: str) -> str:
    """``body`` with an unreadable ``header`` kept as a code block at its end."""
    longest = max((len(run) for run in re.findall(r"`+", header)), default=0)
    fence = "`" * max(3, longest + 1)
    block = f"{fence}yaml\n{header}\n{fence}\n"
    return f"{body.rstrip()}\n\n{block}" if body.strip() else block


def normalized_text(item: SourceItem) -> str:
    """The item's text with a BOM stripped and LF line endings."""
    return fm.normalize_newlines(item.text)


def is_markdown(path: str) -> bool:
    name = path.rsplit("/", 1)[-1]
    return "." in name and "." + name.rsplit(".", 1)[-1].lower() in MARKDOWN_SUFFIXES


def stem(path: str) -> str:
    """The file name without folders and without its last suffix."""
    name = path.rsplit("/", 1)[-1]
    return name.rsplit(".", 1)[0] if "." in name.lstrip(".") else name


def folder(path: str) -> str:
    return path.rsplit("/", 1)[0] if "/" in path else ""


#: The first folder of an AI tool's file from outside the home folder: the
#: migration guide has ``/srv/app/CLAUDE.md`` sent as
#: ``@root/srv/app/CLAUDE.md``, so it never shares a path, and with it an
#: identity, with ``~/srv/app/CLAUDE.md`` (sent as ``srv/app/CLAUDE.md``).
OUTSIDE_HOME = "@root"


def shown_folder(path: str) -> str:
    """:func:`folder` as a person reads it: a folder outside the home folder
    as its full path (``@root/srv/app`` is ``/srv/app``)."""
    where = folder(path)
    if where == OUTSIDE_HOME or where.startswith(f"{OUTSIDE_HOME}/"):
        return "/" + where[len(OUTSIDE_HOME) + 1 :]
    return where


def in_hidden_folder(path: str) -> bool:
    """True when a folder on ``path`` starts with ``.`` (tool state, VCS, trash)."""
    return any(part.startswith(".") for part in path.split("/")[:-1])


def first_heading(body: str) -> str | None:
    """The text of the first level-1 ATX heading outside code, if any."""
    for line in code_free_lines(body):
        text = _heading_text(line)
        if text is not None:
            return text
    return None


def _heading_text(line: str) -> str | None:
    """The text of ``line`` as a level-1 heading (``# Title ##``), else None.

    String methods instead of ``^#\\s+(.+?)\\s*#*\\s*$``: there the lazy
    text and the two ``\\s*`` around the closing ``#``s try every split of a
    run of spaces, which is cubic in its length (issue #909). Same result
    as that pattern: text is what is left after the leading whitespace and
    the closing ``#``s with the whitespace around them; a line of only
    ``#``s after the space keeps one ``#`` as its text.
    """
    if not line.startswith("#"):
        return None
    rest = line[1:]
    text = rest.lstrip()
    if len(text) == len(rest):
        return None
    if not text:
        return "" if len(rest) >= 2 else None
    return text.rstrip().rstrip("#").rstrip() or text[0]


def first_line(text: str, *, limit: int = 80) -> str:
    """The first non-empty line, cut at a word boundary near ``limit``."""
    for raw in text.split("\n"):
        line = raw.strip().lstrip("#>-* ").strip()
        if line:
            if len(line) <= limit:
                return line
            cut = line[:limit].rsplit(" ", 1)[0].rstrip(" ,;:.")
            return (cut or line[:limit]) + "…"
    return ""


def short_hash(text: str) -> str:
    """A short, stable content hash for entry keys (``entry-<hash>``)."""
    return hashlib.sha256(text.encode("utf-8")).hexdigest()[:12]


def clean_tags(values: Iterable[str]) -> list[str]:
    """Tags without ``#``, lower-cased, de-duplicated in order."""
    seen: dict[str, None] = {}
    for value in values:
        tag = str(value).strip().lstrip("#").strip().lower()
        if tag and " " not in tag:
            seen.setdefault(tag, None)
        elif tag:
            seen.setdefault(re.sub(r"\s+", "-", tag), None)
    return list(seen)


def unique(values: Iterable[str]) -> list[str]:
    """Non-empty strings, de-duplicated case-insensitively, in order."""
    seen: dict[str, str] = {}
    for value in values:
        text = str(value).strip()
        if text:
            seen.setdefault(text.lower(), text)
    return list(seen.values())


# --------------------------------------------------------------- frontmatter


def plain_value(value: Any) -> Any:
    """``value`` with YAML dates and timestamps as ISO 8601 strings, nested too.

    YAML reads ``due: 2026-12-15 17:00:00Z`` as a timestamp; dumped back it
    would change its spelling (and, nested, gain a ``!!timestamp`` tag). As an
    ISO string it stays readable and round-trips unchanged.
    """
    if isinstance(value, datetime):
        text = value.isoformat()
        return text[:-6] + "Z" if text.endswith("+00:00") else text
    if isinstance(value, date):
        return value.isoformat()
    if isinstance(value, Mapping):
        return {key: plain_value(item) for key, item in value.items()}
    if isinstance(value, list):
        return [plain_value(item) for item in value]
    return value


def _strings(value: Any, *, split: bool = True) -> list[str]:
    """A frontmatter value as strings, empty (null) entries left out."""
    if isinstance(value, list):
        return fm.string_list([entry for entry in value if entry is not None])
    if value is not None and not split:
        return [fm.coerce_str(value)]
    return fm.string_list(value)


@dataclass(slots=True)
class Absorbed:
    """A source frontmatter mapped onto palaia's keys."""

    title: str | None
    tags: list[str]
    aliases: list[str]
    note_type: str | None
    extra: dict[str, Any]
    provenance: dict[str, Any]


def absorb_frontmatter(
    front: Mapping[str, Any],
    times: SourceTimes | None = None,
    *,
    consumed: Iterable[str] = (),
) -> Absorbed:
    """Map a source frontmatter onto the note: what palaia reads, what is kept.

    - ``title``, ``tags``/``tag``, ``aliases``/``alias`` (Obsidian's current
      and deprecated names, help.obsidian.md "Properties") are read;
    - ``type`` is the note type when palaia knows it, otherwise kept as
      ``import.source_type``;
    - the time keys :func:`~.timestamps.source_times` used become the note's
      ``created``/``modified``; an unused ``created``/``modified`` (engine
      owned) is kept as ``import.source_<key>``;
    - :data:`SEMANTIC_KEYS` move to ``import.source_<key>``;
    - ``consumed`` names keys the profile has already mapped itself;
    - everything else is kept verbatim (format spec §2: unknown keys are
      preserved and searchable).
    """
    used = set(consumed)
    if times is not None:
        for moment in (times.created, times.updated):
            if moment is not None and moment.origin.startswith("frontmatter:"):
                used.add(moment.origin.split(":", 1)[1])
    # An empty ``title:`` or list entry, as templates leave them, is no value.
    title = next(iter(_strings(front.get("title"), split=False)), None)
    tags = clean_tags([*_strings(front.get("tags")), *_strings(front.get("tag"))])
    aliases = unique([*_strings(front.get("aliases")), *_strings(front.get("alias"))])
    note_type: str | None = None
    extra: dict[str, Any] = {}
    provenance: dict[str, Any] = {}
    raw_type = front.get("type")
    if raw_type is not None and "type" not in used:
        if str(raw_type) in TAXONOMY_TYPES:
            note_type = str(raw_type)
        else:
            provenance["source_type"] = plain_value(raw_type)
    if "import" in front:
        provenance["source_import"] = plain_value(front["import"])
    for key, value in front.items():
        if key in used or key in _MAPPED_KEYS:
            continue
        if key in ("created", "modified") or key in SEMANTIC_KEYS:
            provenance[f"source_{key}"] = plain_value(value)
        else:
            extra[key] = plain_value(value)
    return Absorbed(
        title=title.strip() if title and title.strip() else None,
        tags=tags,
        aliases=aliases,
        note_type=note_type,
        extra=extra,
        provenance=provenance,
    )


def markdown_doc(
    item: SourceItem,
    *,
    default_title: str | None = None,
    title_from_heading: bool = False,
    note_type: str = "note",
    with_inline_tags: bool = False,
    tag_pattern: re.Pattern[str] | None = None,
    link_names: Sequence[str] = (),
    display_path: str | None = None,
    consumed: Iterable[str] = (),
    tool_created: tuple[str, Any] | None = None,
    tool_updated: tuple[str, Any] | None = None,
    body: str | None = None,
    front: Mapping[str, Any] | None = None,
    keep_unreadable: bool = False,
    clean_body: Callable[[str], str] | None = None,
) -> Doc | SkippedItem:
    """The common case: one Markdown file is one note.

    Title order: frontmatter ``title`` → first ``# heading`` (when
    ``title_from_heading``) → ``default_title`` → the file name.

    A note whose frontmatter cannot be read is skipped, or with
    ``keep_unreadable`` (the note apps) imported: its text, a plain
    ``title:`` line, and the header itself as a code block at the end.
    ``clean_body`` is applied to the note's own text.
    """
    header: str | None = None
    if front is None or body is None:
        parsed = read_note(item)
        found, text = parsed.frontmatter, parsed.body
        if parsed.malformed:
            if not keep_unreadable:
                return SkippedItem(item.path, MALFORMED_REASON)
            header, text = split_unreadable(item)
            salvaged = _plain_title(header) if header is not None else None
            found = {"title": salvaged} if salvaged else {}
        front = found if front is None else front
        body = text if body is None else body
    if clean_body is not None:
        body = clean_body(body)
    if not body.strip() and not front and not (header and header.strip()):
        return SkippedItem(item.path, EMPTY_REASON)
    times = source_times(item, front, tool_created=tool_created, tool_updated=tool_updated)
    absorbed = absorb_frontmatter(front, times, consumed=consumed)
    title = (
        absorbed.title
        or (first_heading(body) if title_from_heading else None)
        or default_title
        or stem(item.path)
    )
    tags = absorbed.tags
    if with_inline_tags:
        tags = clean_tags([*tags, *inline_tags(body, tag_pattern)])
    if header is not None and header.strip():
        body = _with_header(body, header)
    return Doc(
        item=item,
        title=title,
        body=body,
        display_path=display_path,
        note_type=absorbed.note_type or note_type,
        tags=tags,
        aliases=absorbed.aliases,
        frontmatter=absorbed.extra,
        provenance=absorbed.provenance,
        times=times,
        link_names=[*link_names, *absorbed.aliases],
    )


# ---------------------------------------------------------------- body text


class _FenceTracker:
    """Which lines are fenced code, following CommonMark's container rules.

    A fence may open a list item (``- ```python``, how Logseq writes every
    code block, also nested and in ordered lists) and is closed by a fence
    indented under the item. Text outside a fence is not code: an indented
    line, or one inside a list item whose content column it does not reach,
    is not a fence. With ``indented``, a line indented four columns past its
    container that continues no paragraph is code too (CommonMark's
    indented code block); without it such a line is text, as in the note
    apps that indent to nest (Logseq).
    """

    def __init__(self, *, indented: bool = False) -> None:
        self._indented = indented
        #: Content column of each open list item, outermost first.
        self._items: list[int] = []
        #: The open fence: (marker, container column), or ``None``.
        self._fence: tuple[str, int] | None = None
        self._paragraph = False

    def in_code(self, line: str) -> bool:
        """Whether ``line`` is a fence line or inside a fenced block."""
        text = line.expandtabs(4)
        blank = not text.strip()
        if self._fence is not None:
            marker, column = self._fence
            indent = len(text) - len(text.lstrip(" "))
            if blank or indent >= column:
                if not blank and indent - column <= 3:
                    close = _FENCE_RE.match(text.lstrip(" "))
                    if (
                        close
                        and close.group(1)[0] == marker[0]
                        and len(close.group(1)) >= len(marker)
                        and not close.group(2).strip()
                    ):
                        self._fence = None
                return True
            # The item holding the fence ended: the fence ends with it.
            self._fence = None
        if blank:
            self._paragraph = False
            return False
        indent = len(text) - len(text.lstrip(" "))
        items = list(self._items)
        while items and indent < items[-1]:
            items.pop()
        column = items[-1] if items else 0
        rest, opened = self._markers(text, column, items)
        # Past a list marker the remaining text is measured from the item's
        # content; otherwise from the enclosing item's content column.
        lead = len(rest) - len(rest.lstrip(" ")) - (0 if opened else column)
        fence = _FENCE_RE.match(rest.lstrip(" ")) if lead <= 3 else None
        if fence and fence.group(1)[0] == "`" and "`" in fence.group(2):
            fence = None  # an inline code span, not a fence
        if opened or fence:
            self._items = items
            self._paragraph = False
        elif not self._paragraph:
            self._items = items
        # else: a lazy continuation line keeps its list items open
        if fence:
            self._fence = (fence.group(1), self._items[-1] if self._items else 0)
            return True
        if self._indented and not opened and not self._paragraph and lead >= 4:
            return True
        self._paragraph = bool(rest.strip())
        return False

    @staticmethod
    def _markers(text: str, column: int, items: list[int]) -> tuple[str, bool]:
        """Open the list items ``text`` starts; return the rest and whether any."""
        opened = False
        rest = text
        offset = 0
        while True:
            if _THEMATIC_BREAK_RE.match(rest):
                break
            marker = _LIST_MARKER_RE.match(rest)
            if not marker or len(marker.group(1)) + offset - column > 3:
                break
            spaces = len(marker.group(3))
            width = len(marker.group(1)) + len(marker.group(2))
            gap = spaces if 1 <= spaces <= 4 else 1
            offset += width + gap
            column = offset
            items.append(column)
            opened = True
            rest = rest[width + spaces :] if spaces <= 4 else rest[width + 1 :]
            if not rest.strip():
                break
        return rest, opened


def code_free_lines(text: str) -> Iterator[str]:
    """The lines of ``text`` outside fenced code blocks."""
    tracker = _FenceTracker()
    for line in text.split("\n"):
        if not tracker.in_code(line):
            yield line


def outside_fenced_code(text: str, transform: Callable[[str], str]) -> str:
    """``text`` with ``transform`` applied to every part of a line outside
    code: fenced blocks as :func:`rewrite_links` reads them (CommonMark's
    container rules, :class:`_FenceTracker`: a fence opened in a list item
    ends with the item) and inline code spans pass unchanged, read as
    :func:`markup.outside_code` reads them."""
    out: list[str] = []
    segment: list[str] = []
    tracker = _FenceTracker()

    def flush() -> None:
        if segment:
            out.append(outside_spans("\n".join(segment), transform))
            segment.clear()

    for line in text.split("\n"):
        if tracker.in_code(line):
            flush()
            out.append(line)
        else:
            segment.append(line)
    flush()
    return "\n".join(out)


def _mask_code(line: str) -> str:
    return _INLINE_CODE_RE.sub(lambda match: " " * len(match.group(0)), line)


def inline_tags(body: str, pattern: re.Pattern[str] | None = None) -> list[str]:
    """Inline ``#tags`` outside code and links (help.obsidian.md "Tags").

    ``pattern`` replaces Obsidian's tag rule for a tool with its own (its
    ``tag`` group is the tag).
    """
    regex = pattern or _INLINE_TAG_RE
    found: list[str] = []
    for line in code_free_lines(body):
        masked = _mask_code(line)
        masked = _WIKI_RE.sub(lambda m: " " * len(m.group(0)), masked)
        masked = _MDLINK_RE.sub(lambda m: " " * len(m.group(0)), masked)
        found.extend(match.group("tag").rstrip("/-.") for match in regex.finditer(masked))
    return clean_tags(found)


# --------------------------------------------------------------------- links


@dataclass(frozen=True, slots=True)
class LinkTarget:
    path: str
    permalink: str


class LinkIndex:
    """Where links between notes of one import resolve to.

    Wikilinks resolve by path from the source root, by path relative to the
    linking note, then by name (file name, page name, alias) — several
    candidates prefer the linking note's own folder, then the shortest path
    (Obsidian's "shortest path when possible", help.obsidian.md "Settings";
    Foam resolves an ambiguous identifier alphabetically), then the
    alphabetically first path. Markdown links resolve as relative paths.
    Paths compare ignoring case (the note apps run on case-insensitive file
    systems too) and how an accent is composed (NFC), unless
    ``case_sensitive``: a source whose own addresses tell ``ACME.md`` and
    ``acme.md`` apart (OpenViking URIs).
    """

    def __init__(self, *, case_sensitive: bool = False) -> None:
        self._case_sensitive = case_sensitive
        self._paths: dict[str, LinkTarget] = {}
        self._names: dict[str, list[LinkTarget]] = {}
        self._blocks: dict[str, tuple[LinkTarget, str, str]] = {}

    def add_blocks(self, path: str, blocks: Mapping[str, tuple[str, str]]) -> None:
        """Register a note's addressable blocks (key -> (anchor, label))."""
        target = self.note(path)
        if target is None:
            return
        for key, (anchor, label) in blocks.items():
            self._blocks.setdefault(key, (target, anchor, label))

    def block(self, key: str) -> tuple[LinkTarget, str, str] | None:
        """``(note, anchor, label)`` of a registered block, or ``None``."""
        return self._blocks.get(key)

    def note(self, path: str) -> LinkTarget | None:
        """The imported note at source ``path``."""
        return self._paths.get(self._key(path))

    def _key(self, path: str) -> str:
        return path if self._case_sensitive else nfc(path).lower()

    def add(self, path: str, permalink: str, names: Iterable[str] = ()) -> None:
        target = LinkTarget(path=path, permalink=permalink)
        self._paths.setdefault(self._key(_strip_suffix(path)), target)
        self._paths.setdefault(self._key(path), target)
        keys = {nfc(str(name)).strip().lower() for name in (stem(path), *names)}
        for key in sorted(key for key in keys if key):
            bucket = self._names.setdefault(key, [])
            if target not in bucket:
                bucket.append(target)

    def wiki(self, target: str, from_path: str) -> LinkTarget | None:
        """The note a wikilink target names, or ``None``."""
        name = target.strip().replace("\\", "/")
        if not name:
            return None
        if name.startswith(("./", "../")):
            return self.relative(name, from_path)
        name = name.lstrip("/")
        key = self._key(_strip_suffix(name))
        # The written path first: with an extension it names one file
        # (``a.markdown`` next to ``a.md``); the extension-less key is the
        # fallback for ``[[a]]``.
        exact = self._paths.get(self._key(name)) or self._paths.get(key)
        if exact is not None:
            return exact
        relative = self.relative(name, from_path)
        if relative is not None:
            return relative
        candidates = self._names.get(nfc(_strip_suffix(name)).lower(), [])
        if not candidates and "/" in key:
            candidates = [
                hit for path, hit in sorted(self._paths.items()) if path.endswith("/" + key)
            ]
        return _choose(candidates, from_path)

    def relative(self, href: str, from_path: str) -> LinkTarget | None:
        """The note a relative file path (already URL-decoded) names."""
        joined = posixpath.normpath(posixpath.join(folder(from_path), href))
        if joined.startswith("../") or joined == "..":
            return None
        return self._paths.get(self._key(joined)) or self._paths.get(
            self._key(_strip_suffix(joined))
        )

    def markdown(self, href: str, from_path: str) -> tuple[LinkTarget, str | None] | None:
        """The note a Markdown link destination names, plus its ``#anchor``."""
        raw = href[1:-1] if href.startswith("<") and href.endswith(">") else href
        if _SCHEME_RE.match(raw) or raw.startswith("#"):
            return None
        path, _, anchor = raw.partition("#")
        hit = self.relative(unquote(path), from_path)
        if hit is None:
            return None
        return hit, (unquote(anchor) or None)


def _strip_suffix(path: str) -> str:
    lowered = path.lower()
    for suffix in MARKDOWN_SUFFIXES:
        if lowered.endswith(suffix):
            return path[: -len(suffix)]
    return path


def _choose(candidates: Sequence[LinkTarget], from_path: str) -> LinkTarget | None:
    if not candidates:
        return None
    if len(candidates) == 1:
        return candidates[0]
    here = folder(from_path)
    same = [hit for hit in candidates if folder(hit.path) == here]
    if len(same) == 1:
        return same[0]
    pool = same or list(candidates)
    return min(pool, key=lambda hit: (hit.path.count("/"), hit.path))


def rewrite_links(
    body: str,
    *,
    wiki: Callable[[str], LinkTarget | None] | None,
    markdown: Callable[[str], tuple[LinkTarget, str | None] | None] | None,
    alias_left: bool = False,
    indented_code: bool = False,
) -> str:
    """Point links between imported notes at the target's new permalink.

    ``[[Note#Heading|Shown]]`` → ``[[<permalink>#Heading|Shown]]``; without
    display text the original target text is shown (``[[<permalink>|Note]]``).
    ``[text](Other%20note.md)`` → ``[[<permalink>|text]]``. Embeds keep
    their form (``![[<permalink>]]``). A link whose target is not part of
    the import is left as written; code is never touched. ``alias_left``
    reads Dendron's ``[[alias|note]]`` order. In a table row the display
    text is dropped (an unescaped ``|`` would split the cell; palaia's link
    grammar has no ``\\|``). ``indented_code`` also leaves CommonMark's
    indented code blocks alone, for a source that writes plain CommonMark.
    """
    out: list[str] = []
    tracker = _FenceTracker(indented=indented_code)
    for line in body.split("\n"):
        out.append(
            line if tracker.in_code(line) else _rewrite_line(line, wiki, markdown, alias_left)
        )
    return "\n".join(out)


def _rewrite_line(
    line: str,
    wiki: Callable[[str], LinkTarget | None] | None,
    markdown: Callable[[str], tuple[LinkTarget, str | None] | None] | None,
    alias_left: bool,
) -> str:
    masked = _mask_code(line)
    in_table = line.lstrip().startswith("|")
    edits: list[tuple[int, int, str]] = []
    if wiki is not None:
        for match in _WIKI_RE.finditer(masked):
            replacement = _rewrite_wiki(match, wiki, alias_left, in_table)
            if replacement is not None:
                edits.append((match.start(), match.end(), replacement))
    if markdown is not None:
        taken = [(start, end) for start, end, _ in edits]
        for match in _MDLINK_RE.finditer(masked):
            if any(start < match.end() and match.start() < end for start, end in taken):
                continue
            resolved = markdown(match.group("href"))
            if resolved is None:
                continue
            hit, anchor = resolved
            inner = hit.permalink + (f"#{anchor}" if anchor else "")
            text = match.group("text").strip()
            if match.group("bang"):
                edits.append((match.start(), match.end(), f"![[{inner}]]"))
            elif text and not in_table:
                edits.append((match.start(), match.end(), f"[[{inner}|{_display(text)}]]"))
            else:
                edits.append((match.start(), match.end(), f"[[{inner}]]"))
    if not edits:
        return line
    pieces: list[str] = []
    cursor = 0
    for start, end, value in sorted(edits):
        pieces.append(line[cursor:start])
        pieces.append(value)
        cursor = end
    pieces.append(line[cursor:])
    return "".join(pieces)


def _rewrite_wiki(
    match: re.Match[str],
    wiki: Callable[[str], LinkTarget | None],
    alias_left: bool,
    in_table: bool,
) -> str | None:
    inner = match.group("inner")
    separator = "\\|" if "\\|" in inner else "|"
    if separator in inner:
        left, right = inner.split(separator, 1)
        target_part, display = (right, left) if alias_left else (left, right)
    else:
        target_part, display = inner, None
    target, hash_sign, anchor = target_part.partition("#")
    hit = wiki(target.strip())
    if hit is None:
        return None
    new_target = hit.permalink + (f"#{anchor}" if hash_sign else "")
    if match.group("bang"):
        return f"![[{new_target}]]"
    shown = display.strip() if display and display.strip() else target_part.strip()
    if in_table or not shown:
        return f"[[{new_target}]]"
    return f"[[{new_target}|{_display(shown)}]]"


def _display(text: str) -> str:
    return text.replace("[[", "").replace("]]", "").replace("|", "/").strip()


# ------------------------------------------------------------------- source


class MarkdownSource:
    """Base of every Markdown profile: collect :class:`Doc` s, then map them.

    A profile sets ``name``/``label`` and implements :meth:`wants`,
    :meth:`detect` and :meth:`collect`; it may override :meth:`link_body`
    for its own link syntax. ``default_destination`` is where items land
    unless the user chose otherwise (``--as``).
    """

    name: str = "markdown"
    label: str = "Markdown folder"
    default_destination: Destination = "note"

    def wants(self, path: str) -> bool:
        raise NotImplementedError

    def detect(self, items: Sequence[SourceItem]) -> int:
        raise NotImplementedError

    def collect(
        self, items: Sequence[SourceItem], options: ImportOptions
    ) -> Iterable[Doc | SkippedItem]:
        raise NotImplementedError

    def link_body(self, doc: Doc, body: str, index: LinkIndex) -> str:
        """Rewrite the links in ``body`` (wikilinks and Markdown links)."""
        return rewrite_links(
            body,
            wiki=lambda target: index.wiki(target, doc.path),
            markdown=lambda href: index.markdown(href, doc.path),
        )

    def map(
        self, items: Sequence[SourceItem], options: ImportOptions
    ) -> Iterator[MappedNote | SkippedItem]:
        """Two passes over the notes, so memory never holds them all (an
        export may be gigabytes; rc16 review): the first learns where each
        note lands and the names links use, the second reads the notes
        again and yields them with their links rewritten, one at a time.
        ``collect`` is a pure function of the items, so both passes see the
        same notes in the same order."""
        ordered = sorted(items, key=lambda item: path_sort_key(item.path))
        index = LinkIndex()
        for entry in self.collect(ordered, options):
            if isinstance(entry, SkippedItem):
                continue
            note = self._build(entry, options)
            if entry.linkable and note.destination == "note":
                index.add(entry.path, note.permalink, entry.link_names)
                index.add_blocks(entry.path, entry.blocks)
        for entry in self.collect(ordered, options):
            if isinstance(entry, SkippedItem):
                yield entry
                continue
            note = self._build(entry, options)
            body = self.link_body(entry, note.body, index)
            yield note if body == note.body else dataclasses.replace(note, body=body)

    def _build(self, doc: Doc, options: ImportOptions) -> MappedNote:
        destination = doc.destination or options.destination or self.default_destination
        aliases = [
            alias for alias in unique(doc.aliases) if alias.lower() != doc.title.strip().lower()
        ]
        front = dict(doc.frontmatter)
        if aliases and destination == "note":
            front["aliases"] = aliases
        return build_item(
            self.name,
            label=self.label,
            path=doc.path,
            title=doc.title,
            body=doc.body,
            options=options,
            destination=destination,
            note_type=doc.note_type,
            tags=doc.tags,
            frontmatter=front,
            times=doc.times,
            provenance=doc.provenance,
            key=doc.key,
            display_path=doc.display_path,
            why=doc.why,
            source_line=doc.source_line,
        )


__all__ = [
    "EMPTY_REASON",
    "MALFORMED_REASON",
    "NOT_A_NOTE_REASON",
    "OUTSIDE_HOME",
    "SEMANTIC_KEYS",
    "TAXONOMY_TYPES",
    "Absorbed",
    "Doc",
    "LinkIndex",
    "LinkTarget",
    "MarkdownSource",
    "NoteFile",
    "absorb_frontmatter",
    "clean_tags",
    "code_free_lines",
    "first_heading",
    "first_line",
    "folder",
    "in_hidden_folder",
    "inline_tags",
    "is_markdown",
    "markdown_doc",
    "normalized_text",
    "plain_value",
    "read_note",
    "outside_fenced_code",
    "rewrite_links",
    "short_hash",
    "shown_folder",
    "stem",
    "unique",
]
