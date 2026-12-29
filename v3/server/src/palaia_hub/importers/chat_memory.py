"""What a chat app remembers about its user, pasted as text (issue #741).

claude.ai, ChatGPT and the Gemini app keep a memory of their user but give
no file of it that palaia can read: the way out is to ask the app to write
its memory out (an *export prompt*) or to copy it from the app's settings
by hand. Either way the result reaches the hub as one block of text — one
:class:`~.items.SourceItem` — and this module turns it into one inbox
capture per memory (format spec §7): unreviewed claims about the user that
the curator files, merges or drops.

**The format the export prompts ask for** (:attr:`ChatMemorySource.export_prompt`),
read strictly::

    palaia-export: chatgpt
    ## Personal details
    [2024-11-03] - Lives in Leipzig.
    [unknown] - Has a dog named Juno.

**What the parser takes besides** — what a chat app really returns:
remarks before and after the code block, several code blocks or none,
``#`` headings at any depth, bold or ``Label:`` lines as headings,
bulleted, numbered and checkbox lines, lists nested under a ``Label:``
item, indented continuation lines, dates in ``[…]``, ``(…)``, bold or bare
in ISO, German (``14.03.2025``, ``14. März 2025``) and English (``March
14, 2025``) forms, placeholders for empty categories, duplicate lines,
very long lines, German and English side by side. ``docs/import-mappings.md``
lists every shape.

**Nothing is dropped silently**: every non-blank line becomes the header,
a heading, a memory (or part of one), or a :class:`LineSkip` with a reason,
which :class:`ChatMemorySource` reports as a :class:`~.models.SkippedItem`.
A memory's ``[raw]`` line keeps the original line verbatim, so a misread
date or category never loses text.

Identity is the memory's wording: re-importing the same block, pasted
through any transport under any name, maps every memory to the capture it
created before (``import.source_key`` is a digest of the normalised text).
"""

from __future__ import annotations

import hashlib
import re
import unicodedata
from collections.abc import Iterator, Mapping, Sequence
from dataclasses import dataclass, field, replace
from pathlib import PurePosixPath

from .compose import build_item
from .items import SourceItem
from .models import ImportOptions, MappedNote, SkippedItem
from .timestamps import normalize_time, source_times

#: The registry name of every chat-app source and the spellings of the app
#: a header line (``palaia-export: <app>``) may use for it; a spelling
#: followed by more (``chatgpt-4o``, ``claude-sonnet``) counts too.
APP_ALIASES: Mapping[str, tuple[str, ...]] = {
    "claude-ai": ("claude-ai", "claude", "claudeai", "anthropic"),
    "chatgpt": ("chatgpt", "chat-gpt", "openai"),
    "gemini-app": ("gemini-app", "gemini", "google-gemini"),
}

#: Suffixes a pasted export may carry; a path without a real suffix
#: (``pasted``, ``claude.ai memory``) is taken too.
TEXT_SUFFIXES = frozenset({".txt", ".text", ".md", ".markdown"})

#: More items than this is a folder of files, never pasted exports.
DETECT_MAX_ITEMS = 20
#: Detection scores (registry levels). A header naming the app is a marker
#: only this importer's prompts write. The bare line format is shareable
#: (Anthropic's own memory import asks for it too) and names no app, so it
#: scores below "strong" and ties between the chat apps: the caller asks
#: the user which app it came from.
SCORE_HEADER = 100
SCORE_LINE_FORMAT = 40
#: Lines of the prompt's exact shape the bare format needs to be recognised.
DETECT_MIN_STRICT_LINES = 2

#: Longest title kept from a memory (the whole memory stays in ``[raw]``).
TITLE_LIMIT = 80
#: How much of a skipped line a report quotes.
EXCERPT_LIMIT = 60
#: A ``Label:`` line counts as a heading up to this size.
LABEL_MAX_CHARS = 60
LABEL_MAX_WORDS = 6
#: The depth given to bold and ``Label:`` headings: below every ``#`` level.
LABEL_LEVEL = 7

_HEADER_RE = re.compile(
    r"^\s*(?:[#>/*-]+\s*)?[*_`]*palaia[\s_-]?export[*_`]*\s*[:=]?\s*[*_`]*"
    r"(?P<app>[^\W_][\w.-]*?)[*_`]*\s*$",
    re.IGNORECASE,
)
_FENCE_RE = re.compile(r"^\s{0,3}(?P<fence>`{3,}|~{3,})(?P<info>.*)$")
_HEADING_RE = re.compile(r"^\s{0,3}(?P<hashes>#{1,6})\s+(?P<text>.*?)\s*#*\s*$")
_BOLD_LINE_RE = re.compile(r"^\s*(?P<mark>\*\*|__)(?P<text>[^*_].*?)(?P=mark)\s*:?\s*$")
_LIST_RE = re.compile(
    r"^(?P<indent>[ \t]*)(?:[-*+•▪◦‣·–—]|\d{1,3}[.)]|\(\d{1,3}\))[ \t]+(?P<rest>.*)$"
)
_CHECKBOX_RE = re.compile(r"^\[[ xX]\]\s+")
_BRACKET_PREFIX_RE = re.compile(
    r"^\[(?P<inner>[^\[\]]{0,40})\]\s*(?P<sep>[-–—:|]\s*)?(?P<rest>.*)$"
)
_PAREN_PREFIX_RE = re.compile(r"^\((?P<inner>[^()]{4,40})\)\s*[-–—:|]\s*(?P<rest>.*)$")
_BOLD_PREFIX_RE = re.compile(r"^\*\*(?P<inner>[^*]{4,40})\*\*\s*[-–—:|]?\s*(?P<rest>.*)$")
_BARE_DATE_PREFIX_RE = re.compile(
    r"^(?P<inner>\d{4}-\d{1,2}-\d{1,2}(?:[T ]\d{2}:\d{2}(?::\d{2})?(?:Z|[+-]\d{2}:?\d{2})?)?"
    r"|\d{1,2}\.\s?\d{1,2}\.\s?\d{4})\s*[-–—:|]\s+(?P<rest>.*)$"
)
#: The exact line shapes the export prompts ask for.
_STRICT_LINE_RE = re.compile(r"^\[(?:\d{4}-\d{2}-\d{2}|unknown)\] - \S")

_YMD_RE = re.compile(r"^(?P<y>\d{4})-(?P<m>\d{1,2})-(?P<d>\d{1,2})$")
_ISO_MONTH_RE = re.compile(r"^(?P<y>\d{4})-(?P<m>\d{1,2})$")
_YEAR_RE = re.compile(r"^(?P<y>(?:19|20)\d{2})$")
_DOTTED_RE = re.compile(r"^(?P<d>\d{1,2})\.\s?(?P<m>\d{1,2})\.\s?(?P<y>\d{4})$")
_SLASHED_RE = re.compile(r"^(?P<a>\d{1,2})/(?P<b>\d{1,2})/(?P<y>\d{4})$")
_DAY_MONTH_YEAR_RE = re.compile(r"^(?P<d>\d{1,2})\.?\s+(?P<mon>[^\W\d_]+)\.?,?\s+(?P<y>\d{4})$")
_MONTH_DAY_YEAR_RE = re.compile(
    r"^(?P<mon>[^\W\d_]+)\.?\s+(?P<d>\d{1,2})(?:st|nd|rd|th)?,?\s+(?P<y>\d{4})$"
)
_MONTH_YEAR_RE = re.compile(r"^(?P<mon>[^\W\d_]+)\.?,?\s+(?P<y>\d{4})$")
_HAS_YEAR_RE = re.compile(r"(?<!\d)(?:19|20)\d{2}(?!\d)")

_MONTHS: Mapping[str, int] = {
    name: number
    for number, names in enumerate(
        (
            ("january", "jan", "januar", "jänner"),
            ("february", "feb", "februar"),
            ("march", "mar", "märz", "maerz", "mär", "mrz"),
            ("april", "apr"),
            ("may", "mai"),
            ("june", "jun", "juni"),
            ("july", "jul", "juli"),
            ("august", "aug"),
            ("september", "sep", "sept"),
            ("october", "oct", "oktober", "okt"),
            ("november", "nov"),
            ("december", "dec", "dezember", "dez"),
        ),
        start=1,
    )
    for name in names
}

#: What a date prefix may hold to say "no date" (English, German, and the
#: prompt's own placeholders copied literally).
_UNDATED = frozenset(
    {
        "",
        "?",
        "-",
        "—",
        "–",
        "unknown",
        "unk",
        "n/a",
        "na",
        "none",
        "no date",
        "undated",
        "date unknown",
        "unknown date",
        "not available",
        "unavailable",
        "date",
        "date saved",
        "date saved, if available",
        "yyyy-mm-dd",
        "unbekannt",
        "kein datum",
        "ohne datum",
        "datum unbekannt",
        "k.a.",
        "k. a.",
    }
)

#: Lines that stand for "nothing in this category".
_PLACEHOLDERS = frozenset(
    {
        "none",
        "nothing",
        "n/a",
        "na",
        "-",
        "—",
        "–",
        "empty",
        "no entries",
        "no memories",
        "nothing stored",
        "nothing saved",
        "keine",
        "nichts",
        "leer",
        "keine einträge",
        "keine erinnerungen",
        "nichts gespeichert",
    }
)

#: How the app's own remarks around an export begin (English and German):
#: hand-overs, offers to help, completeness statements. Tested only on a
#: heading, a line ending in a colon, or a plain line *before the first or
#: after the last* list item or dated line — where an app puts its remarks
#: — so a memory in the middle of the export is never taken for one.
_CHATTER_RE = re.compile(
    r"^(?:"
    r"here(?:'s| is| are)\b|below (?:is|are)\b"
    r"|(?:sure|certainly|of course|absolutely|okay|ok)(?:[,!.:]|\s|$)"
    r"|let me know\b|i hope (?:this|that|it)\b|hope this helps\b"
    r"|is there anything\b|anything else\b|feel free\b|would you like\b"
    r"|(?:that|this)(?:'s| is) (?:all|everything|it|the (?:complete|full|entire|whole))\b"
    r"|(?:these|those) are (?:all|everything)\b|i(?:'ve| have) (?:listed|included)\b"
    r"|no (?:other |more |further )?(?:entries|memories) remain\b|(?:please )?note:"
    r"|if you(?:'d| would)? (?:like|want) me to\b"
    r"|hier (?:ist|sind)\b|(?:gerne?|natürlich|selbstverständlich|klar)(?:[,!.:]|\s|$)"
    r"|lass mich wissen\b|sag (?:mir )?bescheid\b|gib mir bescheid\b"
    r"|ich hoffe,? (?:das|dies|es)\b|möchtest du\b|soll ich\b"
    r"|das (?:ist|sind|war|waren|wären) (?:alles|alle|die vollständige|vollständig)\b"
    r"|(?:es )?(?:sind|gibt) keine weiteren\b|hinweis:"
    r"|(?:falls|wenn) du (?:möchtest|willst),? (?:kann|könnte) ich\b"
    r")",
    re.IGNORECASE,
)
_EMPHASIS_RE = re.compile(r"\*\*|__|`")
_SPACES_RE = re.compile(r"\s+")

REASON_OUTSIDE = (
    "outside the code block, so the app's own remark; if it is a memory, put it inside the block"
)
REASON_REMARK = "the app's own remark, not a memory"


@dataclass(frozen=True, slots=True)
class MemoryLine:
    """One memory read from an export."""

    #: 1-based number of the memory's (first) line in the pasted text.
    line: int
    #: The memory itself: list marker and date removed, continuation joined.
    text: str
    #: The original line(s), verbatim except for indentation.
    raw: str
    #: The headings it sits under (``Work / History``), or ``None``.
    category: str | None
    #: The date exactly as the app wrote it, or ``None`` when none was given.
    date_text: str | None
    #: What :func:`~.timestamps.source_times` reads: an ISO date when the
    #: date was understood, the app's text when not (kept as unparsed),
    #: ``None`` without a date.
    date_value: str | None
    #: True when the line has exactly the shape the export prompts ask for.
    strict: bool


@dataclass(frozen=True, slots=True)
class LineSkip:
    """A non-blank line that is no memory, and why."""

    line: int
    reason: str
    text: str

    def describe(self) -> str:
        return f"line {self.line}: {self.reason}: {_excerpt(self.text)!r}"


@dataclass(slots=True)
class ParsedExport:
    """Everything :func:`parse_export` read from one pasted block."""

    #: The app a ``palaia-export:`` header names (as written), if any.
    app: str | None = None
    app_line: int | None = None
    memories: list[MemoryLine] = field(default_factory=list)
    skipped: list[LineSkip] = field(default_factory=list)
    #: Lines read as structure: code fences, the header, headings, labels.
    structure: list[int] = field(default_factory=list)

    @property
    def strict_count(self) -> int:
        return sum(1 for memory in self.memories if memory.strict)


def normalize_app(token: str) -> str | None:
    """The registry name a header's app token stands for, or ``None``."""
    slug = re.sub(r"[^a-z0-9]+", "-", token.casefold()).strip("-")
    for name, aliases in APP_ALIASES.items():
        if any(slug == alias or slug.startswith(f"{alias}-") for alias in aliases):
            return name
    return None


def memory_key(text: str) -> str:
    """The identity of a memory: a digest of its normalised wording.

    Case, whitespace, emphasis and trailing punctuation do not make a new
    memory, so the same claim pasted twice — or exported again with another
    date or under another heading — maps to the same capture.
    """
    return "memory:" + hashlib.sha256(_normal_form(text).encode("utf-8")).hexdigest()[:20]


def read_date(inner: str) -> tuple[str, str | None]:
    """Classify the text of a date prefix (``[…]``, ``(…)``, bold or bare).

    Returns ``(kind, value)``: ``("none", None)`` for an "unknown" marker,
    ``("date", iso)`` for a date understood, ``("unparsed", text)`` for
    something with a year in it that is no readable date (kept verbatim as
    an unparsed time), ``("label", None)`` for no date at all (a bracketed
    label such as ``[Work]``).
    """
    text = inner.strip()
    folded = text.casefold()
    if folded in _UNDATED or folded.strip(" .") in _UNDATED:
        return "none", None
    iso = _to_iso(text)
    if iso is not None:
        return "date", iso
    if _HAS_YEAR_RE.search(text):
        return "unparsed", text
    return "label", None


def parse_export(text: str) -> ParsedExport:
    """Read one pasted export: header, headings, memories, skipped lines."""
    return _Parser(_lines(text)).run()


class _Parser:
    """One pass over the lines of a pasted export (see the module docstring)."""

    def __init__(self, lines: list[str]) -> None:
        self.lines = lines
        inside = _fence_mask(lines)
        fenced = any(_FENCE_RE.match(line) for line in lines)
        #: Lines that may hold memories: inside a code block, or every line
        #: when the export has no code block at all.
        self.content = [flag or not fenced for flag in inside]
        structured = [i for i, line in enumerate(lines) if self.content[i] and _structured(line)]
        self.first_structured = structured[0] if structured else None
        self.last_structured = structured[-1] if structured else None
        self.result = ParsedExport()
        #: Open headings by depth: ``level -> (name, line number)``.
        self.headings: dict[int, tuple[str, int]] = {}
        #: Open ``Label:`` list items: ``(indent, name, line number)``.
        self.labels: list[tuple[int, str, int]] = []
        #: Every heading or label line, and whether a memory sits under it.
        self.heading_lines: dict[int, bool] = {}
        #: The memory an indented next line continues, if any.
        self.open_memory: int | None = None

    def run(self) -> ParsedExport:
        for index, line in enumerate(self.lines):
            self.line(index, line)
        self.drop_duplicates()
        for number, used in self.heading_lines.items():
            if not used:
                self.result.structure.remove(number)
                self.skip(
                    number,
                    "a heading with no memory under it; if it is a memory itself, "
                    "write it as a memory line",
                )
        self.result.skipped.sort(key=lambda skip: skip.line)
        return self.result

    # ------------------------------------------------------------ per line

    def line(self, index: int, line: str) -> None:
        number = index + 1
        stripped = line.strip()
        continues, self.open_memory = self.open_memory, None
        if not stripped:
            return
        if _FENCE_RE.match(line):
            self.result.structure.append(number)
            return
        header = _HEADER_RE.match(line)
        if header is not None:
            self.header(number, header.group("app"))
            return
        listed = _LIST_RE.match(line)
        if listed is not None:
            if not self.content[index]:
                self.skip(number, REASON_OUTSIDE)
                return
            self.list_item(index, number, listed)
            return
        plain = _clean(stripped)
        heading = _heading(line)
        if heading is not None:
            if _CHATTER_RE.match(heading[1]):
                self.skip(number, REASON_REMARK)
                return
            self.open_heading(*heading, number)
            return
        if not self.content[index]:
            self.skip(number, REASON_REMARK if _CHATTER_RE.match(plain) else REASON_OUTSIDE)
            return
        dated = _date_prefix(plain) is not None
        if continues is not None and line[:1] in (" ", "\t") and not dated:
            self.continue_memory(continues, stripped)
            return
        if not dated:
            if _is_placeholder(plain):
                self.placeholder(number)
                return
            if plain.endswith("?"):
                self.skip(number, "a question, not a memory")
                return
            if plain.endswith(":"):
                label = plain.rstrip(":").strip()
                if _CHATTER_RE.match(label):
                    self.skip(number, REASON_REMARK)
                elif _is_label(label):
                    self.open_heading(LABEL_LEVEL, label, number)
                else:
                    self.skip(number, "an introduction ending in a colon, not a memory")
                return
            if self.at_edge(index) and _CHATTER_RE.match(plain):
                self.skip(number, REASON_REMARK)
                return
        self.labels.clear()
        self.memory(number, line, stripped, strict=bool(_STRICT_LINE_RE.match(line)))

    def header(self, number: int, app: str) -> None:
        if self.result.app is None:
            self.result.app, self.result.app_line = app, number
        elif normalize_app(app) != normalize_app(self.result.app):
            self.skip(number, "a second header naming another app")
            return
        self.result.structure.append(number)

    def list_item(self, index: int, number: int, listed: re.Match[str]) -> None:
        indent = _indent_width(listed.group("indent"))
        while self.labels and self.labels[-1][0] >= indent:
            self.labels.pop()
        rest = _CHECKBOX_RE.sub("", listed.group("rest").strip())
        text = _clean(rest)
        if not text:
            self.skip(number, "an empty list item")
            return
        if _is_placeholder(text):
            self.placeholder(number)
            return
        if (
            text.endswith(":")
            and _date_prefix(text) is None
            and _next_is_deeper_item(self.lines, index, indent)
        ):
            self.labels.append((indent, text.rstrip(":").strip(), number))
            self.heading_lines[number] = False
            self.result.structure.append(number)
            return
        self.memory(number, self.lines[index], rest, strict=False)

    def open_heading(self, level: int, name: str, number: int) -> None:
        for deeper in [key for key in self.headings if key >= level]:
            del self.headings[deeper]
        self.headings[level] = (name, number)
        self.labels.clear()
        self.heading_lines[number] = False
        self.result.structure.append(number)

    def memory(self, number: int, raw: str, body: str, *, strict: bool) -> None:
        text = _clean(body)
        inline: str | None = None
        date_text: str | None = None
        date_value: str | None = None
        dated = _date_prefix(text)
        if dated is not None:
            kind, value, rest, inner = dated
            if kind == "label":
                inline = inner.strip() or None
            elif kind != "none":
                date_text, date_value = inner.strip(), value
            text = _clean(rest)
            if not text:
                self.skip(number, "a date but no memory text")
                return
        names = [name for name, _ in (self.headings[level] for level in sorted(self.headings))]
        names += [name for _, name, _ in self.labels]
        if inline:
            names.append(inline)
        self.mark_headings_used()
        self.result.memories.append(
            MemoryLine(
                line=number,
                text=text,
                raw=raw.strip(),
                category=" / ".join(names) or None,
                date_text=date_text,
                date_value=date_value,
                strict=strict,
            )
        )
        self.open_memory = len(self.result.memories) - 1

    def drop_duplicates(self) -> None:
        """Keep the first of memories with the same wording.

        Compared whole, continuation lines included: two memories that
        start alike and go on differently are two memories.
        """
        seen: dict[str, int] = {}
        kept: list[MemoryLine] = []
        for memory in self.result.memories:
            first = seen.setdefault(_normal_form(memory.text), memory.line)
            if first == memory.line:
                kept.append(memory)
                continue
            self.skip(memory.line, f"the same memory as line {first}; imported once")
            for number in range(memory.line + 1, memory.line + memory.raw.count("\n") + 1):
                self.skip(
                    number,
                    f"part of the memory on line {memory.line}, the same memory as line "
                    f"{first}; imported once",
                )
        self.result.memories = kept

    def placeholder(self, number: int) -> None:
        """ "(none)" under a heading: the heading is empty on purpose."""
        self.mark_headings_used()
        self.skip(number, "a placeholder for an empty category")

    def mark_headings_used(self) -> None:
        for _, line_number in self.headings.values():
            self.heading_lines[line_number] = True
        for _, _, line_number in self.labels:
            self.heading_lines[line_number] = True

    def continue_memory(self, index: int, text: str) -> None:
        memory = self.result.memories[index]
        self.result.memories[index] = replace(
            memory,
            text=f"{memory.text} {_clean(text)}",
            raw=f"{memory.raw}\n{text}",
            strict=False,
        )
        self.open_memory = index

    def at_edge(self, index: int) -> bool:
        """Before the first or after the last list item / dated line."""
        if self.first_structured is None or self.last_structured is None:
            return True
        return index < self.first_structured or index > self.last_structured

    def skip(self, number: int, reason: str) -> None:
        self.result.skipped.append(LineSkip(number, reason, self.lines[number - 1]))


class ChatMemorySource:
    """A chat app's memory, pasted as text, as an :class:`~.registry.ImportSource`.

    One instance per app (``claude-ai``, ``chatgpt``, ``gemini-app``): the
    source name is the app, so a capture's ``import.source`` and permalink
    (``inbox/chatgpt-…``) say where the claim came from, and the user or
    their agent names the app instead of the hub guessing it.
    """

    def __init__(self, name: str, *, label: str, app: str, scope: str, grouping: str) -> None:
        if name not in APP_ALIASES:
            raise ValueError(f"no header spellings for chat-app source {name!r}")
        self.name = name
        self.label = label
        #: The app's own name ("ChatGPT"), for the lines the curator reads.
        self.app = app
        #: The prompt to paste into the app; its answer is what this source reads.
        self.export_prompt = EXPORT_PROMPT_TEMPLATE.format(
            name=name, scope=scope, grouping=grouping
        )

    def wants(self, path: str) -> bool:
        suffix = PurePosixPath(path.rsplit("/", 1)[-1]).suffix.lower()
        if not re.fullmatch(r"\.[a-z0-9]{1,8}", suffix):
            return True  # no real suffix: "pasted", "claude.ai memory"
        return suffix in TEXT_SUFFIXES

    def detect(self, items: Sequence[SourceItem]) -> int:
        if not items or len(items) > DETECT_MAX_ITEMS:
            return 0
        if not all(self.wants(item.path) for item in items):
            return 0
        exports = [parse_export(item.text) for item in items]
        if all(export.app and normalize_app(export.app) == self.name for export in exports):
            return SCORE_HEADER
        if len(exports) == 1 and exports[0].app is None:
            strict = exports[0].strict_count
            if strict >= DETECT_MIN_STRICT_LINES and strict * 2 >= len(exports[0].memories):
                return SCORE_LINE_FORMAT
        return 0

    def map(
        self, items: Sequence[SourceItem], options: ImportOptions
    ) -> Iterator[MappedNote | SkippedItem]:
        for item in items:
            yield from self._map_item(item, options)

    def _map_item(
        self, item: SourceItem, options: ImportOptions
    ) -> Iterator[MappedNote | SkippedItem]:
        export = parse_export(item.text)
        if export.app is not None and normalize_app(export.app) != self.name:
            other = normalize_app(export.app)
            fix = f"import it with source {other!r}" if other else "name the app it came from"
            yield SkippedItem(
                item.path,
                f"line {export.app_line}: this export is marked 'palaia-export: "
                f"{export.app}', so it does not come from {self.app}. Fix: {fix}",
            )
            return
        if not export.memories:
            yield SkippedItem(
                item.path,
                "no memory lines found. Expected the block the export prompt asks for: "
                "one memory per line, '[YYYY-MM-DD] - memory' (docs/import-mappings.md)",
            )
        pending = list(export.skipped)
        for memory in export.memories:
            while pending and pending[0].line < memory.line:
                yield SkippedItem(item.path, pending.pop(0).describe())
            yield self._capture(item, memory, options)
        for skip in pending:
            yield SkippedItem(item.path, skip.describe())

    def _capture(self, item: SourceItem, memory: MemoryLine, options: ImportOptions) -> MappedNote:
        provenance: dict[str, object] = {"line": memory.line}
        if memory.category:
            provenance["category"] = memory.category
        if memory.date_text and memory.date_text != memory.date_value:
            # The app's own wording of a date read as another form (14.03.2025);
            # an ISO date is kept by the timestamps already, as is an unreadable one.
            provenance["saved"] = memory.date_text
        saved = ("saved", memory.date_value) if memory.date_value else None
        where = f" (category: {memory.category})" if memory.category else ""
        source_line = f"{self.label} export, {item.path} line {memory.line}"
        if memory.date_text:
            source_line += f", saved {memory.date_text}"
        if options.exported_at:
            source_line += f", exported {options.exported_at}"
        title = _title(memory.text)
        key = memory_key(memory.text)
        return build_item(
            self.name,
            label=self.label,
            path=item.path,
            key=key,
            content=key,  # the wording is the identity: no other change to tell
            display_path=_display_path(memory.category, title),
            title=title,
            body=memory.raw,
            options=options,
            destination=options.destination or "capture",
            sentence=True,  # a title made from the text
            times=source_times(item, None, tool_created=saved, tool_updated=saved),
            provenance=provenance,
            why=(
                f"{self.app} had saved this about its user{where}. Imported unreviewed: "
                f"file it with what this memory knows about the user, merge it, or drop "
                f"it if it is outdated."
            ),
            source_line=source_line,
        )


#: The export prompt every chat-app source shares; ``scope`` says what to
#: list in that app's terms, ``grouping`` how to head the categories.
EXPORT_PROMPT_TEMPLATE = """\
I'm moving my memory to palaia and need a complete export. {scope} \
Preserve my words verbatim where possible. Do not summarize, merge or \
leave out any entry.

Output everything in one single code block, in exactly this format:

palaia-export: {name}
## Category
[YYYY-MM-DD] - memory

Rules for the code block:
- The first line is exactly "palaia-export: {name}".
- {grouping}
- One memory per line. Never wrap a memory onto a second line, never \
nest lists, no blank lines between memories.
- Start each memory line with the date it was saved, in square brackets \
as YYYY-MM-DD, or [unknown] when you do not know it, then " - ", then \
the memory.
- Keep every memory in the language it was saved in.

After the code block, say whether this is the complete set or whether \
any entries remain."""

#: The headings the ChatGPT and Gemini prompts ask for: the topics
#: Anthropic's own memory import prompt walks through.
CATEGORY_GROUPING = (
    "Group the memories under these headings, each on its own line starting "
    'with "## ": Instructions (how I want you to respond: tone, format, style, '
    '"always do X", "never do Y"), Personal details (name, location, job, '
    "family, interests), Projects and goals (including recurring topics), "
    "Tools and languages (including frameworks), Preferences and corrections "
    "(what I corrected in your behaviour), Other. Leave out a heading that "
    "has nothing under it."
)


# --------------------------------------------------------------- helpers


def _lines(text: str) -> list[str]:
    text = text.lstrip("\ufeff").replace("\r\n", "\n").replace("\r", "\n")
    return [line.rstrip() for line in text.split("\n")]


def _fence_mask(lines: Sequence[str]) -> list[bool]:
    """``True`` for every line inside a fenced code block (fences excluded).

    An unclosed fence runs to the end (an answer cut short, a copy that
    missed the closing fence).
    """
    mask: list[bool] = []
    open_fence: str | None = None
    for line in lines:
        match = _FENCE_RE.match(line)
        if open_fence is None:
            if match is not None:
                open_fence = match.group("fence")
            mask.append(False)
            continue
        if (
            match is not None
            and match.group("fence")[0] == open_fence[0]
            and len(match.group("fence")) >= len(open_fence)
            and not match.group("info").strip()
        ):
            open_fence = None
            mask.append(False)
            continue
        mask.append(True)
    return mask


def _structured(line: str) -> bool:
    """A list item or a dated line: the body of an export, not its edges."""
    if _LIST_RE.match(line):
        return True
    dated = _date_prefix(_clean(line.strip()))
    return dated is not None and dated[0] != "label"


def _heading(line: str) -> tuple[int, str] | None:
    """``(level, name)`` of a ``#`` heading or a whole-line bold label."""
    match = _HEADING_RE.match(line)
    if match is not None:
        name = _clean(match.group("text")).rstrip(":").strip()
        return (len(match.group("hashes")), name) if name else None
    bold = _BOLD_LINE_RE.match(line)
    if bold is not None:
        name = _clean(bold.group("text")).rstrip(":").strip()
        if name and _date_prefix(name) is None:
            return LABEL_LEVEL, name
    return None


def _is_placeholder(text: str) -> bool:
    return text.casefold().strip(" .()[]") in _PLACEHOLDERS


def _is_label(text: str) -> bool:
    return bool(text) and len(text) <= LABEL_MAX_CHARS and len(text.split()) <= LABEL_MAX_WORDS


def _date_prefix(text: str) -> tuple[str, str | None, str, str] | None:
    """``(kind, value, rest, inner)`` for a line that starts with a date (or a
    bracketed label followed by a separator), else ``None``; see :func:`read_date`."""
    for pattern in (_BRACKET_PREFIX_RE, _PAREN_PREFIX_RE, _BOLD_PREFIX_RE, _BARE_DATE_PREFIX_RE):
        match = pattern.match(text)
        if match is None:
            continue
        inner = match.group("inner")
        kind, value = read_date(inner)
        if pattern is _BRACKET_PREFIX_RE:
            if kind == "label" and match.group("sep") is None:
                continue  # "[x] done", "[[Link]] …": text, not a date
        elif kind in ("label", "none"):
            continue  # "(see below) - …", "**Note** - …": text, not a date
        return kind, value, match.group("rest"), inner
    return None


def _to_iso(text: str) -> str | None:
    """An ISO date (or date-time) for the date forms chat apps write."""
    value, _ = normalize_time(text)
    if value is not None:
        return value if ":" in text else value[:10]
    folded = text.casefold()
    if match := _YMD_RE.match(folded):
        return _ymd(match.group("y"), match.group("m"), match.group("d"))
    if match := _ISO_MONTH_RE.match(folded):
        return _ymd(match.group("y"), match.group("m"), "1")
    if match := _YEAR_RE.match(folded):
        return _ymd(match.group("y"), "1", "1")
    if match := _DOTTED_RE.match(folded):
        return _ymd(match.group("y"), match.group("m"), match.group("d"))
    if match := _SLASHED_RE.match(folded):
        first, second = int(match.group("a")), int(match.group("b"))
        if first > 12 >= second:
            return _ymd(match.group("y"), str(second), str(first))
        if second > 12 >= first:
            return _ymd(match.group("y"), str(first), str(second))
        return None  # 03/04/2025: month and day cannot be told apart
    for pattern, day in (
        (_DAY_MONTH_YEAR_RE, "d"),
        (_MONTH_DAY_YEAR_RE, "d"),
        (_MONTH_YEAR_RE, None),
    ):
        if match := pattern.match(folded):
            month = _MONTHS.get(match.group("mon"))
            if month is None:
                return None
            return _ymd(match.group("y"), str(month), match.group(day) if day else "1")
    return None


def _ymd(year: str, month: str, day: str) -> str | None:
    candidate = f"{int(year):04d}-{int(month):02d}-{int(day):02d}"
    value, _ = normalize_time(candidate)
    return candidate if value is not None else None


def _clean(text: str) -> str:
    """A line's text without emphasis wrapping all of it and surplus spaces."""
    stripped = _SPACES_RE.sub(" ", text).strip()
    for mark in ("**", "__", "`"):
        if len(stripped) > 2 * len(mark) and stripped.startswith(mark) and stripped.endswith(mark):
            stripped = stripped[len(mark) : -len(mark)].strip()
    return stripped


def _normal_form(text: str) -> str:
    folded = unicodedata.normalize("NFKC", text).casefold()
    folded = _SPACES_RE.sub(" ", _EMPHASIS_RE.sub("", folded)).strip()
    return folded.strip(" \"'“”„‚‘’").rstrip(".!;,").strip()


def _next_is_deeper_item(lines: Sequence[str], index: int, indent: int) -> bool:
    for following in lines[index + 1 :]:
        if not following.strip():
            continue
        match = _LIST_RE.match(following)
        return match is not None and _indent_width(match.group("indent")) > indent
    return False


def _indent_width(indent: str) -> int:
    return len(indent.replace("\t", "    "))


def _title(text: str) -> str:
    """A short, link-safe title from a memory (the memory stays whole in ``[raw]``)."""
    plain = _EMPHASIS_RE.sub("", text).replace("[", "").replace("]", "").replace("|", "/")
    plain = _SPACES_RE.sub(" ", plain).strip()
    if len(plain) <= TITLE_LIMIT:
        return plain
    cut = plain[: TITLE_LIMIT - 1]
    if " " in cut:
        cut = cut.rsplit(" ", 1)[0]
    return cut.rstrip(" ,;:-.") + "..."


def _display_path(category: str | None, title: str) -> str:
    """The readable path of a memory imported as a note (``--as note``)."""
    parts = [part.replace("/", " ") for part in (category.split(" / ") if category else [])]
    return "/".join([*parts, title.replace("/", " ")])


def _excerpt(text: str) -> str:
    stripped = text.strip()
    return stripped if len(stripped) <= EXCERPT_LIMIT else stripped[: EXCERPT_LIMIT - 1] + "…"


__all__ = [
    "APP_ALIASES",
    "CATEGORY_GROUPING",
    "EXPORT_PROMPT_TEMPLATE",
    "ChatMemorySource",
    "LineSkip",
    "MemoryLine",
    "ParsedExport",
    "memory_key",
    "normalize_app",
    "parse_export",
    "read_date",
]
