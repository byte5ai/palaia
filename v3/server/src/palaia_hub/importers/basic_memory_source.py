"""Read a basic-memory vault and map its entities to v3 notes.

**Clean-room, concept-only, license-safe.** basic-memory is AGPL-3.0
(ADR-002); no code or literal grammar definitions from that project are
read or copied. This module implements the mapping described in
``v3/research/basic-memory.md`` §1 (a public concept dossier, not their
source) against v3's own format-spec grammar (``docs/vault-format.md``
§2/§5), documented in full in ``docs/import-mappings.md``.

Mapping:

- Frontmatter ``title``/``type``/``tags``/``created``/``modified``/``schema``
  copy across 1:1 (same key names in both formats); unknown custom keys are
  preserved verbatim, same as v3's own §2 rule.
- The old ``permalink`` is never reused as-is: v3 mints its own permalink
  (deterministic, from the old permalink so re-imports are idempotent) and
  keeps the old value as an alias, per the interop note in
  ``docs/vault-format.md`` §11.
- A note imported before is recognised by what basic-memory keeps for it
  (issue #1285; docs.basicmemory.com, "Configuration", read 2026-12-26). Its
  id (``external_id``) is in basic-memory's database, not in the file, so an
  export holds the permalink and the file path. The permalink is stored in
  the note and by default stays when the file moves
  (``update_permalinks_on_move`` is off) or its title changes; the path stays
  when only the permalink changes. See :func:`_recognised_by`.
- basic-memory observations are **already** ``- [category] text #tags
  (context)`` — identical surface grammar to v3's (§5.1) — *except* a bare
  bullet with no ``[category]`` is implicitly a ``Note``-category
  observation in basic-memory, whereas v3's explicit-only rule (§5.1) treats
  the same bare bullet as plain prose. To preserve that observation instead
  of silently downgrading it to prose, a bare bullet that is not a checkbox
  (E1), not a bare/quoted-type relation line, and not a bare wikilink line
  (which v3 already treats as an explicit ``links_to``, matching bm's own
  fallback) is rewritten to ``- [note] <text>``, per the interop note.
- basic-memory relation lines already sharing v3's ``rel-type
  [[Target]] (context)`` shape need no rewriting; a relation line carrying
  extra prose after the wikilink (bm tolerates this, v3's §5.2 does not) is
  left as-is and parses as plain prose with an implicit ``links_to`` — the
  interop note's "prose relations import as prose".
- Fenced code blocks and blockquotes are left untouched (the rewrite never
  reaches into them, matching E2/E3).
- Non-``.md`` files (bm indexes them as opaque attachment entities) are not
  imported in v1 — reported as unmappable, since v3 has no attachment
  ingestion path yet.
"""

from __future__ import annotations

import hashlib
import re
from collections import Counter
from collections.abc import Iterator, Sequence
from dataclasses import dataclass
from typing import Any

from palaia_hub.vault import frontmatter as fm

from .compose import content_digest, identity_digest, import_permalink, safe_title
from .items import SourceItem, path_sort_key
from .markdown import MALFORMED_REASON
from .models import ImportOptions, MappedNote, Recognition, SkippedItem

IMPORT_FOLDER = "imported/basic-memory"

#: ``import.source`` of every note this source wrote.
PROVENANCE = "basic-memory"

#: Frontmatter keys v3 sets itself and must not blindly copy through.
_ENGINE_OWNED_KEYS = frozenset({"title", "permalink", "aliases", "origin"})

#: Format spec §2.1 keys that pass straight through unchanged when present.
_PASSTHROUGH_KEYS = ("type", "tags", "schema")

_BULLET_RE = re.compile(r"^(?P<indent>\s*)(?P<mark>[-*])\s+(?P<rest>.*)$")
_FENCE_RE = re.compile(r"^\s*(```|~~~)")
_CATEGORY_RE = re.compile(r"^\[(?P<cat>[^\[\]]{1,64})\]\s?")
_BARE_OR_QUOTED_RELTYPE_RE = re.compile(r'^(?:[a-z][a-z0-9_]*|"[^"]+")\s+\[\[')
_WIKILINK_ONLY_RE = re.compile(r"^\[\[[^\[\]]+\]\]\s*(\([^()]*\))?\s*$")


@dataclass(frozen=True, slots=True)
class BMSourceEntry:
    """One raw basic-memory file, before mapping."""

    source_path: str
    is_markdown: bool
    frontmatter: dict[str, Any]
    body: str
    malformed_frontmatter: bool = False


#: Folders that are tool state, not notes (Obsidian, VCS, basic-memory, trash).
IGNORED_FOLDERS = frozenset({".obsidian", ".git", ".basic-memory", ".trash"})


def wants_path(path: str) -> bool:
    """Every file except those inside a tool-state folder."""
    return not any(part in IGNORED_FOLDERS for part in path.split("/")[:-1])


def entries_from_items(items: Sequence[SourceItem]) -> Iterator[BMSourceEntry]:
    """Every wanted item as a raw entry, sorted by path (folder by folder),
    read one at a time (a vault of any size never sits in memory whole)."""
    for item in sorted(items, key=lambda item: path_sort_key(item.path)):
        if not wants_path(item.path):
            continue
        if item.suffix != ".md":
            yield BMSourceEntry(source_path=item.path, is_markdown=False, frontmatter={}, body="")
            continue
        try:
            text = item.text
        except UnicodeDecodeError:
            yield BMSourceEntry(
                source_path=item.path,
                is_markdown=True,
                frontmatter={"__undecodable__": True},
                body="",
            )
            continue
        parsed = fm.parse(text)
        yield BMSourceEntry(
            source_path=item.path,
            is_markdown=True,
            frontmatter=parsed.frontmatter,
            body=parsed.body,
            malformed_frontmatter=parsed.malformed,
        )


def _old_permalink(entry: BMSourceEntry) -> str | None:
    value = entry.frontmatter.get("permalink")
    return str(value) if value else None


def map_bm_entry(entry: BMSourceEntry, *, shared: bool = False) -> MappedNote | SkippedItem:
    """Map one basic-memory entity to a v3 :class:`MappedNote`.

    ``shared``: another file of the import has the same permalink. It is
    unique within one basic-memory project only (issue #1308), so the note's
    own address comes from its path as well.
    """
    if not entry.is_markdown:
        return SkippedItem(
            entry.source_path,
            "non-markdown attachment; v3 import does not ingest attachments yet",
        )
    if entry.frontmatter.get("__undecodable__"):
        return SkippedItem(entry.source_path, "cannot decode file as UTF-8 text")
    if entry.malformed_frontmatter:
        return SkippedItem(
            entry.source_path,
            MALFORMED_REASON,
        )

    old_permalink = _old_permalink(entry)
    stable_key = old_permalink or entry.source_path
    if shared:
        stable_key = f"{stable_key}\n{entry.source_path}"
    digest = identity_digest(PROVENANCE, stable_key)

    raw_title = entry.frontmatter.get("title")
    source_title = str(raw_title) if raw_title else _stem(entry.source_path)
    title, original_title = safe_title(
        source_title, fallback=f"Imported basic-memory note {digest}"
    )
    # The note's own folder, and its title rather than its file name.
    folder, slash, _ = entry.source_path.rpartition("/")
    permalink = import_permalink(
        PROVENANCE, f"{folder}{slash}{title.replace('/', ' ')}.md", key=stable_key
    )

    frontmatter: dict[str, Any] = {}
    for key in _PASSTHROUGH_KEYS:
        if key in entry.frontmatter:
            frontmatter[key] = entry.frontmatter[key]
    frontmatter.setdefault("type", "note")

    aliases: list[str] = []
    if old_permalink and old_permalink != permalink:
        aliases.append(old_permalink)
    if original_title is not None:
        # The name its links, and people, know it by (format spec §4.2).
        aliases.append(original_title)
    if aliases:
        frontmatter["aliases"] = aliases

    import_meta: dict[str, Any] = {"source": PROVENANCE, "source_path": entry.source_path}
    if old_permalink:
        import_meta["source_permalink"] = old_permalink
    for key in ("created", "modified"):
        if key in entry.frontmatter:
            import_meta[f"source_{key}"] = entry.frontmatter[key]
    import_meta["source_title"] = source_title
    import_meta["content_digest"] = said = content_digest(entry.body)
    frontmatter["import"] = import_meta

    for key, value in entry.frontmatter.items():
        if key in _ENGINE_OWNED_KEYS or key in _PASSTHROUGH_KEYS or key in ("created", "modified"):
            continue
        frontmatter.setdefault(key, value)

    body = _rewrite_bare_observations(entry.body)
    if original_title is not None:
        body = body.rstrip("\n") + f"\n\n- [imported-title] {source_title}\n"

    describe = f"basic-memory note -> {permalink}"
    return MappedNote(
        source_path=entry.source_path,
        permalink=permalink,
        title=title,
        body=body,
        frontmatter=frontmatter,
        describe=describe,
        recognised_by=_recognised_by(
            path=entry.source_path,
            permalink=old_permalink,
            title=source_title,
            digest=said if entry.body.strip() else None,
            shared=shared,
        ),
        address_keys=(digest, _former_address_key(stable_key)),
        link_names=(source_title, old_permalink) if old_permalink else (source_title,),
    )


def _recognised_by(
    *, path: str, permalink: str | None, title: str, digest: str | None, shared: bool
) -> tuple[Recognition, ...]:
    """The ways to recognise a note imported before, strongest first.

    1. the same permalink in the same file;
    2. the same permalink: the file was moved or renamed;
    3. the same file, whose permalink basic-memory added since;
    4. the same file saying the same, under another permalink;
    5. the same title and text: the file was moved and got a new permalink.

    A file whose path is known but whose permalink *and* text are others is
    a new note: another basic-memory project has an ``index.md`` too. ``digest``
    is ``None`` for a note without text, which 4 and 5 must not match. When the
    permalink is ``shared``, 2 asks for the same text too: which of the files
    was moved, the permalink alone does not say.
    """
    source = ("source", PROVENANCE)
    at_path = ("source_path", path)
    ways: list[Recognition] = []
    if permalink is None:
        ways.append((source, at_path))
    else:
        named = ("source_permalink", permalink)
        ways.append((source, named, at_path))
        if not shared:
            ways.append((source, named))
        elif digest is not None:
            ways.append((source, named, ("content_digest", digest)))
        ways.append((source, at_path, ("source_permalink", None)))
        if digest is not None:
            ways.append((source, at_path, ("content_digest", digest)))
    if digest is not None:
        ways.append((source, ("source_title", title), ("content_digest", digest)))
    return tuple(ways)


def _stem(relative: str) -> str:
    name = relative.rsplit("/", 1)[-1]
    return name[: -len(".md")] if name.endswith(".md") else name


def _former_address_key(stable_key: str) -> str:
    """The end of the address up to 3.1.0-rc4: in digits as well, which next
    to a title could read as a date, so the writer refused the note."""
    return hashlib.sha256(stable_key.encode("utf-8")).hexdigest()[:10]


def _rewrite_bare_observations(body: str) -> str:
    """Rewrite bare, uncategorized bullets to explicit ``[note]`` observations.

    Skips lines inside fenced code blocks (``` / ~~~) and blockquotes (``>``
    prefix) entirely — those are left byte-for-byte untouched, matching
    v3's own E2/E3 exclusions.
    """
    lines = body.split("\n")
    out: list[str] = []
    in_fence = False
    for line in lines:
        if _FENCE_RE.match(line):
            in_fence = not in_fence
            out.append(line)
            continue
        if in_fence or line.lstrip().startswith(">"):
            out.append(line)
            continue
        out.append(_rewrite_line(line))
    return "\n".join(out)


def _rewrite_line(line: str) -> str:
    match = _BULLET_RE.match(line)
    if not match:
        return line
    rest = match.group("rest")
    if not rest.strip():
        return line

    if _CATEGORY_RE.match(rest):
        # Already carries a bracketed category (explicit observation, or a
        # checkbox task marker like `[ ]`/`[x]`) — leave it exactly as-is.
        return line

    if _BARE_OR_QUOTED_RELTYPE_RE.match(rest):
        return line  # explicit relation line — leave alone
    if _WIKILINK_ONLY_RE.match(rest):
        return line  # bare wikilink bullet — already an explicit links_to

    indent = match.group("indent")
    mark = match.group("mark")
    return f"{indent}{mark} [note] {rest}"


class BasicMemorySource:
    """basic-memory as an :class:`~.registry.ImportSource` (name ``basic-memory``)."""

    name = "basic-memory"
    label = "basic-memory"
    #: A note app: the whole folder is its notes (registry: ``note_vault``).
    note_vault = True

    def wants(self, path: str) -> bool:
        return wants_path(path)

    def detect(self, items: Sequence[SourceItem]) -> int:
        # basic-memory writes a `permalink` into every entity it creates;
        # other Markdown tools rarely do. Strong, but shareable evidence.
        markdown = [item for item in items if item.suffix == ".md" and wants_path(item.path)]
        if not markdown:
            return 0
        with_permalink = 0
        for item in markdown:
            try:
                parsed = fm.parse(item.text)
            except UnicodeDecodeError:
                continue
            if isinstance(parsed.frontmatter.get("permalink"), str):
                with_permalink += 1
        if with_permalink * 2 >= len(markdown):
            return 50
        return 20 if with_permalink else 0

    def map(
        self, items: Sequence[SourceItem], options: ImportOptions
    ) -> Iterator[MappedNote | SkippedItem]:
        held = Counter(_old_permalink(entry) for entry in entries_from_items(items))
        for entry in entries_from_items(items):
            permalink = _old_permalink(entry)
            yield map_bm_entry(entry, shared=permalink is not None and held[permalink] > 1)


SOURCE = BasicMemorySource()


__all__ = [
    "IGNORED_FOLDERS",
    "IMPORT_FOLDER",
    "SOURCE",
    "BMSourceEntry",
    "BasicMemorySource",
    "entries_from_items",
    "map_bm_entry",
    "wants_path",
]
