"""Building blocks every import source uses to turn an item into a note.

- :func:`import_permalink` / :func:`capture_permalink` — the deterministic
  permalink of an item, from the source's own identity for it (its path, or
  a key the source passes), volatility-free (format spec §4.1);
- :func:`source_title` — the title as the source has it, never changed;
- :func:`address_title` — the words of it a permalink can carry;
- :func:`build_item` — a complete :class:`~.models.MappedNote` for either
  destination, with ``import`` provenance, original times and, for a
  capture, the §7 body shape the curator needs.

A source that uses :func:`build_item` gets every guarantee of the import
contract (SPEC-111 "Import core") without restating it.
"""

from __future__ import annotations

import hashlib
import json
import re
import unicodedata
from collections.abc import Iterable, Mapping, Sequence
from datetime import date
from pathlib import PurePosixPath
from typing import Any

from palaia_hub.vault import permalink as pl
from palaia_hub.vault.links import iter_links

from .models import Destination, ImportOptions, MappedNote
from .timestamps import SourceTimes

#: Every imported note lives below ``imported/<source>/``.
IMPORTED_ROOT = "imported"
#: Captures live in the inbox (format spec §7).
INBOX_ROOT = "inbox"

#: Frontmatter keys the engine or the runner owns; a source passing one in
#: ``frontmatter`` is a programming error.
ENGINE_OWNED_KEYS = frozenset(
    {"title", "permalink", "created", "modified", "origin", "capture_id", "import"}
)

#: Length of the identity digest at the end of every import permalink.
DIGEST_LENGTH = 10
#: Longest slug kept from a file name or capture subject.
SLUG_LIMIT = 60

#: Length of ``import.content_digest``, the digest of what an item says.
CONTENT_DIGEST_LENGTH = 16

#: The digest alphabet: letters only, so a digest can never complete a
#: date or version token next to a slug that ends in digits (§4.1).
_DIGEST_LETTERS = str.maketrans("0123456789abcdef", "abcdefghijklmnop")
#: An import permalink: under ``imported/`` or ``inbox/``, ending in the digest.
_IMPORT_PERMALINK_RE = re.compile(
    rf"^(?:{IMPORTED_ROOT}/|{INBOX_ROOT}/).*-(?P<identity>[a-p]{{{DIGEST_LENGTH}}})$"
)

DEFAULT_CAPTURE_WHY = (
    "Imported from {label}; unreviewed. A curator should file this properly, "
    "merge it with what the memory already knows, or discard it."
)


def import_folder(source: str) -> str:
    """``imported/<source>`` — the folder every note of ``source`` lands in."""
    return f"{IMPORTED_ROOT}/{source}"


def identity_digest(source: str, key: str) -> str:
    """A short, stable, letters-only digest of ``(source, key)``."""
    digest = hashlib.sha256(f"{source}\n{key}".encode()).hexdigest()
    return digest[:DIGEST_LENGTH].translate(_DIGEST_LETTERS)


def permalink_identity(permalink: str) -> str | None:
    """The identity digest at the end of an import permalink, else ``None``."""
    match = _IMPORT_PERMALINK_RE.match(permalink)
    return match.group("identity") if match else None


def content_digest(text: str, *, linked: bool = True) -> str:
    """A digest of what an item says, to tell an item imported again from one
    that changed in the source since (issue #769).

    Line ends and trailing spaces do not count, and a link to another
    imported item counts by that item's identity only: renaming or moving
    the linked item in the source changes its permalink and the link's text,
    not what this item says. Without ``linked`` it does not count at all
    which item is meant: an item without an id of its own gets another
    identity when it is moved (issue #1339).
    """
    lines = [line.rstrip() for line in text.replace("\r\n", "\n").strip().split("\n")]
    normalized = "\n".join(lines)
    parts: list[str] = []
    cursor = 0
    for link in iter_links(normalized):
        identity = permalink_identity(link.target)
        if identity is None:
            continue
        anchor = f"#{link.anchor}" if link.anchor else ""
        named = identity if linked else ""
        parts.extend((normalized[cursor : link.start], f"[[{named}{anchor}]]"))
        cursor = link.end
    parts.append(normalized[cursor:])
    return hashlib.sha256("".join(parts).encode()).hexdigest()[:CONTENT_DIGEST_LENGTH]


def properties_digest(properties: Mapping[str, Any]) -> str:
    """A digest of an item's property values (see :func:`build_item`); the
    order of the properties does not count."""
    canonical = json.dumps(properties, sort_keys=True, ensure_ascii=False, default=str)
    return hashlib.sha256(canonical.encode()).hexdigest()[:CONTENT_DIGEST_LENGTH]


_MONTHS = (
    *("January", "February", "March", "April", "May", "June"),
    *("July", "August", "September", "October", "November", "December"),
)
#: A name that is a date and nothing else: ``2026-03-05`` (also with ``_`` or
#: ``.``), ``2026-03``, and ``05.03.2026``, where dots mean day first.
_YEAR_FIRST_RE = re.compile(r"(\d{4})([-_.])(\d{2})(?:\2(\d{2}))?")
_DAY_FIRST_RE = re.compile(r"(\d{1,2})\.(\d{1,2})\.(\d{4})")

#: A date inside a longer text, with a time of day written onto it.
_DATE_IN_TEXT_RE = re.compile(
    r"(?<![\d.-])(?P<date>\d{4}-\d{2}(?:-\d{2})?)(?![\d-])"
    r"(?:T\d{2}:\d{2}(?::\d{2}(?:\.\d+)?)?(?:Z|[+-]\d{2}:?\d{2})?)?"
)

#: Volatility tokens as they read in a slug (§4.1), and how a folder name
#: spells them so that it stays apart from its neighbours.
_SLUG_VERSION_RE = re.compile(r"(?<![a-z0-9])v(\d+(?:-\d+)+)(?![a-z0-9])")
_SLUG_DATE_RE = re.compile(r"(?<!\d)(\d{4})-(\d{2})(?:-(\d{2}))?(?!\d)")


def nfc(text: str) -> str:
    """``text`` with composed characters: a Mac may store ``ü`` in a file name
    as ``u`` and a combining mark, which is the same name (NFC)."""
    return unicodedata.normalize("NFC", text)


def _pure_date(text: str) -> tuple[int, int, int | None] | None:
    """``(year, month, day)`` when ``text`` is a date and nothing else; the
    day is ``None`` for a month."""
    stripped = text.strip()
    if match := _YEAR_FIRST_RE.fullmatch(stripped):
        year, month, day = match.group(1), match.group(3), match.group(4)
        if day is None and match.group(2) == ".":
            return None  # "2026.11" is as likely a version
    elif match := _DAY_FIRST_RE.fullmatch(stripped):
        day, month, year = match.groups()
    else:
        return None
    try:
        moment = date(int(year), int(month), int(day or 1))
    except ValueError:
        return None
    return moment.year, moment.month, None if day is None else moment.day


def spelled_date(text: str) -> str | None:
    """``2026-03-05`` → ``5 March 2026``, ``2026-11`` → ``November 2026``;
    ``None`` when ``text`` is not a date and nothing else."""
    found = _pure_date(text)
    if found is None:
        return None
    year, month, day = found
    return f"{'' if day is None else f'{day} '}{_MONTHS[month - 1]} {year:04d}"


def _spell_dates(text: str) -> str:
    """``text`` with each date in it spelled out, its time of day left out:
    ``Standup 2026-12-08`` → ``Standup 8 December 2026``."""

    def spell(match: re.Match[str]) -> str:
        return spelled_date(match.group("date")) or match.group()

    return _DATE_IN_TEXT_RE.sub(spell, text)


def folder_segments(name: str) -> list[str]:
    """The permalink segments of one source folder.

    A folder keeps what tells it apart, spelled so that the writer accepts
    it: a date becomes folders of its own (``2026-11`` → ``2026``, ``11``),
    a version its words (``v1.2`` → ``version-1-2``), a date inside a longer
    name keeps its month's name (``Sprint 2026-11`` →
    ``sprint-2026-november``). A name without a Latin letter or digit, or
    cut for its length, gets a digest.
    """
    name = nfc(name)
    found = _pure_date(name)
    if found is not None:
        year, month, day = found
        return [f"{year:04d}", f"{month:02d}", *([] if day is None else [f"{day:02d}"])]
    if not name.strip():
        return []

    def spell(match: re.Match[str]) -> str:
        year, month, day = match.groups()
        if not 1 <= int(month) <= 12:  # "2019-20", "1234-56": no date
            return f"{year}-to-{month}" + (f"-{day}" if day else "")
        return f"{year}-{_MONTHS[int(month) - 1].lower()}" + (f"-{day}" if day else "")

    slug = _SLUG_DATE_RE.sub(spell, _SLUG_VERSION_RE.sub(r"version-\1", pl.slugify(name)))
    kept = slug if len(slug) <= SLUG_LIMIT else clean_slug(slug)
    if kept and kept == slug and not pl.volatility_violations(kept):
        return [kept]
    mark = hashlib.sha256(name.encode()).hexdigest()[:6].translate(_DIGEST_LETTERS)
    return [f"{clean_slug(kept) or 'folder'}-{mark}"]


def clean_slug(text: str, *, limit: int = SLUG_LIMIT) -> str:
    """Slugify ``text`` with every volatility token cut out.

    ``2026-12-08 Standup`` → ``standup``; ``Release v2.1 notes`` →
    ``release-notes``. Returns ``""`` when nothing stable is left.
    """
    slug = pl.slugify(nfc(text))
    while True:
        stripped = pl.slugify(pl.strip_volatile(slug))
        if stripped == slug:
            break
        slug = stripped
    if len(slug) > limit:
        slug = slug[:limit].rsplit("-", 1)[0] if "-" in slug[:limit] else slug[:limit]
    return slug.strip("-")


def import_permalink(source: str, path: str, *, key: str | None = None) -> str:
    """The permalink of a note imported from ``source`` at ``path``.

    ``imported/<source>/<folders>/<file-name slug>-<digest>``: the source's
    folder structure is kept (:func:`folder_segments`), a file named by a
    date only is spelled as its title is, and the digest comes from
    ``key`` (default: ``path``) — the item's identity in the source. The
    same item therefore always maps to the same permalink, which is what
    makes a re-run report it as already imported. Pass ``key`` when the
    readable ``path`` is not the identity (a Notion file name with its ID
    suffix stripped, one entry of a file that holds several).
    """
    identity = path if key is None else key
    parts = [part for part in path.split("/") if part]
    folders = [segment for part in parts[:-1] for segment in folder_segments(part)]
    name = _stem(parts[-1]) if parts else ""
    leaf = clean_slug(spelled_date(name) or name) or "entry"
    segments = [IMPORTED_ROOT, source, *folders]
    return "/".join([*segments, f"{leaf}-{identity_digest(source, identity)}"])


def capture_permalink(source: str, key: str, subject: str) -> str:
    """The permalink of an inbox capture imported from ``source``.

    ``inbox/<source>-<subject slug>-<digest>``, the digest from ``key`` (the
    item's identity in the source, e.g. the export file plus the memory
    line). Deterministic like :func:`import_permalink`; the capture id is
    derived from it (format spec §7).
    """
    slug = clean_slug(subject, limit=40) or "capture"
    return f"{INBOX_ROOT}/{source}-{slug}-{identity_digest(source, key)}"


#: A pre-release version, whose suffix the volatility patterns leave behind.
_PRERELEASE_RE = re.compile(r"(?i)\bv?\d+(?:\.\d+)+-(?:rc|alpha|beta|pre|dev)[.\d]*")
_EMPTY_BRACKETS_RE = re.compile(r"\(\s*\)|\[\s*\]")


#: A volatility token in a sentence with what is written onto it: a currency
#: sign, a unit (``3.5%``, ``1.5GB``), a time of day after a date.
_TOKEN_IN_SENTENCE_RE = re.compile(
    r"(?i)[$€£¥]?(?:"
    r"(?<!\d)\d{4}-\d{2}(?:-\d{2})?(?!\d)(?:T\d{2}:\d{2}(?::\d{2}(?:\.\d+)?)?(?:Z|[+-]\d{2}:?\d{2})?)?"
    r"|(?<![a-z0-9])v\d+(?:[.-]\d+)+(?![a-z0-9])"
    r"|(?<![\d.])\d+\.\d+(?:\.\d+)*(?![\d.])(?:[%‰€$£¥]|°[CF]?|[a-zµ]{1,4}\b)?"
    r")"
)
_ELLIPSES_RE = re.compile(r"…(?:\s*[-–,/]?\s*…)+")
#: What is trimmed off the ends of a title a token was cut from.
_TITLE_EDGES = " -_.,:;"


def source_title(title: str, *, fallback: str) -> str:
    """The title of an imported note: the source's own, character for
    character, dates and versions included (format spec §4.1 leaves the
    titles of imported notes alone). ``fallback`` only names an item that has
    none."""
    return nfc(title).strip() or fallback


def address_title(title: str, *, fallback: str, sentence: bool = False) -> str:
    """The words of ``title`` that go into a note's *address*.

    A permalink holds no date or version token (§4.1), so for the address a
    date is spelled out (``Standup 2026-12-08`` → ``Standup 8 December
    2026``) and any other token cut (``Proj/v1.2`` → ``Proj``), in a
    ``sentence`` with an ``…`` in its place; ``fallback`` when no word is
    left. The note itself is called what :func:`source_title` returns. How
    this spells a title is part of the address: a change gives an item that
    is imported again another one.
    """
    stripped = title.strip()
    if stripped and not pl.volatility_violations(stripped):
        return stripped
    spelled = spelled_date(stripped)
    if spelled is not None:
        return spelled
    # Again while a token is left: a final "." hides one ("to 16.1.").
    cleaned = _spell_dates(stripped)
    while pl.volatility_violations(cleaned):
        cut = _mark_tokens(cleaned) if sentence else _cut_tokens(cleaned)
        if cut == cleaned:
            break
        cleaned = cut
    if not stripped.startswith("/"):
        cleaned = cleaned.lstrip(" /")
    usable = any(char.isalpha() if sentence else char.isalnum() for char in cleaned)
    if usable and not pl.volatility_violations(cleaned):
        return cleaned
    return fallback


def _mark_tokens(text: str) -> str:
    """``text`` with an ``…`` for each volatility token."""
    marked = _TOKEN_IN_SENTENCE_RE.sub("…", _PRERELEASE_RE.sub("…", text))
    return _ELLIPSES_RE.sub("…", " ".join(marked.split())).strip(_TITLE_EDGES)


def _cut_tokens(text: str) -> str:
    """``text`` without its volatility tokens and what belongs to them:
    ``3.0.0-rc5``, ``(2026-10-23)``, the level of ``Proj/v1.2``."""
    cleaned = _PRERELEASE_RE.sub(" ", text)
    cleaned = _EMPTY_BRACKETS_RE.sub(" ", pl.strip_volatile(cleaned))
    cleaned = re.sub(r"\s+(?=[,.:;)\]])", "", " ".join(cleaned.split())).strip(_TITLE_EDGES)
    cleaned = re.sub(r"(?<=[(\[])\s+", "", cleaned)
    if cleaned.count("(") != cleaned.count(")") or cleaned.count("[") != cleaned.count("]"):
        cleaned = cleaned.strip("()[] ")
    return re.sub(r"/(?:\s*/)+", "/", cleaned).rstrip(" /")


def one_word_tags(tags: Iterable[str]) -> list[str]:
    """``tags`` with hyphens for spaces, once each: ``#to read`` in a text
    would be the tag ``to`` (issue #1342)."""
    return list(dict.fromkeys("-".join(tag.split()) for tag in tags if tag.strip()))


def build_item(
    source: str,
    *,
    label: str,
    path: str,
    title: str,
    body: str,
    options: ImportOptions,
    destination: Destination = "note",
    note_type: str = "note",
    tags: Sequence[str] = (),
    frontmatter: Mapping[str, Any] | None = None,
    times: SourceTimes | None = None,
    provenance: Mapping[str, Any] | None = None,
    key: str | None = None,
    display_path: str | None = None,
    why: str | None = None,
    source_line: str | None = None,
    content: str | None = None,
    properties: Mapping[str, Any] | None = None,
    sentence: bool | None = None,
) -> MappedNote:
    """Map one source item to a :class:`MappedNote` with every guarantee.

    - ``destination="note"``: a note at :func:`import_permalink` with
      ``type`` / ``tags`` / extra ``frontmatter`` and the body as given;
    - ``destination="capture"``: an inbox capture at
      :func:`capture_permalink` — ``title`` is what it concerns
      (``[entity]``), ``body`` the raw content (``[raw]``), ``why`` the
      reason to keep it (default: "imported, unreviewed"), ``source_line``
      the ``[source]`` text.

    Both carry ``import`` provenance (source, original path, export date,
    plus ``provenance``, and ``content_digest``, a digest of what the item
    says) and the original times from ``times``. ``key`` is the item's
    identity (default ``path``); ``display_path`` the readable path for the
    permalink when it differs from ``path``. ``content`` is what counts for
    the content digest (default ``body``): a source whose key is made from
    the item's normalised wording passes that, so a respelling it treats
    as the same item never counts as a change. ``properties`` is what the
    item says besides its text (a database row's property values, without
    the export's bookkeeping such as its times): stored as
    ``import.properties_digest``, so a changed property counts as a change
    of the item too (rc16 review, issue #880). ``sentence`` says the title is
    one, not a name (default: a capture's is), see :func:`address_title`.

    The note's title is the source's, unchanged (:func:`source_title`). A tag
    of several words becomes one word (:func:`one_word_tags`).
    """
    clashing = ENGINE_OWNED_KEYS.intersection(frontmatter or {})
    if clashing:
        raise ValueError(f"frontmatter keys {sorted(clashing)} are set by the import core")
    identity = path if key is None else key
    digest = identity_digest(source, identity)
    fallback = f"Imported {label} entry {digest}"
    use_title = source_title(title, fallback=fallback)

    meta: dict[str, Any] = {"source": source, "source_path": path}
    if key is not None and key != path:
        meta["source_key"] = key
    if options.exported_at:
        meta["exported"] = options.exported_at
    if times is not None:
        meta.update(times.provenance())
    meta.update(provenance or {})
    meta["content_digest"] = content_digest(body if content is None else content)
    if properties is not None:
        meta["properties_digest"] = properties_digest(properties)

    tags = one_word_tags(tags)
    created = times.created if times is not None else None
    updated = times.updated if times is not None else None

    if destination == "capture":
        subject = address_title(
            use_title, fallback=fallback, sentence=True if sentence is None else sentence
        )
        permalink = capture_permalink(source, identity, subject)
        reason = why or DEFAULT_CAPTURE_WHY.format(label=label)
        line = source_line or _default_source_line(label, path, options)
        capture_body = _capture_body(entity=use_title, why=reason, raw=body, source_line=line)
        capture_tags = ["inbox", *[tag for tag in tags if tag != "inbox"]]
        fm: dict[str, Any] = {"type": "capture", "tags": capture_tags, "status": "uncurated"}
        fm.update(frontmatter or {})
        fm["import"] = meta
        return MappedNote(
            source_path=path,
            permalink=permalink,
            title=use_title,
            body=capture_body,
            frontmatter=fm,
            describe=f"{label} capture -> {permalink}",
            destination="capture",
            created=created,
            updated=updated,
            identity=digest,
        )

    permalink = import_permalink(source, display_path or path, key=identity)
    note_body = body.rstrip("\n") + "\n" if body.strip() else ""
    fm = {"type": note_type}
    if tags:
        fm["tags"] = list(tags)
    fm.update(frontmatter or {})
    fm["import"] = meta
    return MappedNote(
        source_path=path,
        permalink=permalink,
        title=use_title,
        body=note_body,
        frontmatter=fm,
        describe=f"{label} {note_type} -> {permalink}",
        destination="note",
        created=created,
        updated=updated,
        identity=digest,
    )


def _capture_body(*, entity: str, why: str, raw: str, source_line: str) -> str:
    """The canonical capture body (format spec §7): summary, then the
    mandatory ``[entity]`` / ``[why]`` and the ``[raw]`` / ``[source]`` lines.

    A multi-line ``raw`` keeps every line: the first on the ``[raw]``
    bullet, the rest indented below it as the bullet's continuation.
    """
    raw_lines = [line.rstrip() for line in raw.strip("\n").split("\n")] or [""]
    first, rest = raw_lines[0].strip(), raw_lines[1:]
    summary = entity if entity.endswith((".", "!", "?")) else f"{entity}."
    lines = [
        summary,
        "",
        f"- [entity] {entity}",
        f"- [why] {why}",
        f"- [raw] {first}",
        *[f"  {line}" if line else "" for line in rest],
        f"- [source] {source_line}",
    ]
    return "\n".join(lines) + "\n"


def _default_source_line(label: str, path: str, options: ImportOptions) -> str:
    exported = f", exported {options.exported_at}" if options.exported_at else ""
    return f"{label} import, {path}{exported}"


def _stem(name: str) -> str:
    suffix = PurePosixPath(name).suffix
    return name[: -len(suffix)] if suffix and len(suffix) <= 10 else name


__all__ = [
    "address_title",
    "CONTENT_DIGEST_LENGTH",
    "DEFAULT_CAPTURE_WHY",
    "ENGINE_OWNED_KEYS",
    "IMPORTED_ROOT",
    "INBOX_ROOT",
    "build_item",
    "capture_permalink",
    "clean_slug",
    "content_digest",
    "folder_segments",
    "nfc",
    "properties_digest",
    "identity_digest",
    "import_folder",
    "import_permalink",
    "permalink_identity",
    "source_title",
    "spelled_date",
]
