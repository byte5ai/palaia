"""Import a Bear backup (``.bear2bk``) (#743).

Bear's backup (Bear FAQ "Backup and Restore Your Notes in Bear",
bear.app/faq/backup-restore, read 2026-12-11: on a Mac File → Backup
Notes…, on iPhone/iPad the sidebar's more menu (⋮) → Backup all notes)
writes one ``.bear2bk`` file: a zip with one TextBundle per note. The
import takes the file as it is (the CLI reads any zip, whatever its name;
the dashboard takes it renamed to ``.zip``, as Bear's FAQ suggests for
reading a backup) or its unzipped folder. It keeps what a Markdown export loses: Bear's note id,
creation and modification dates, and the archived/trashed/pinned state.

Format sources (read 2026-12-11):

- the TextBundle spec, textbundle.org/spec: a ``<name>.textbundle`` folder
  with ``text.<ext>`` (Markdown), ``info.json`` and ``assets/``;
- Bear's ``info.json`` and the backup layout as the Obsidian importer reads
  and records them (github.com/obsidianmd/obsidian-importer, MIT, at
  fa9444a, 2026-11-12: ``src/formats/bear-bear2bk.ts``,
  ``src/formats/bear/convert.ts`` and the real backups
  ``tests/bear/backup.bear2bk``, ``markdown-samples.bear2bk``,
  ``tags.bear2bk``): the key ``net.shinyfrog.bear`` holds
  ``uniqueIdentifier``, ``creationDate`` / ``modificationDate`` (ISO 8601
  UTC), ``archived`` / ``trashed`` / ``pinned`` (0 or 1) with their dates,
  and for a locked note ``encrypted: 1`` with ``encryptedData`` and an
  empty ``text.md``; the zip also holds ``tags.json`` (and, from Bear 2.4,
  ``backup.json``); a note links another as ``[[Title]]`` or
  ``bear://x-callback-url/open-note?id=<id>``; inline tags are ``#tag``,
  ``#nested/tag`` and ``#multi word tag#``, never inside code, and a
  digits-only word or a hex colour is no tag.

No code was taken from that importer; it is read as a format reference.

An iPhone/iPad export that holds ``Application Data/database.sqlite``
instead of TextBundles is a database, which the import does not read (it
is reported as a binary file): make a backup (``.bear2bk``) instead.
"""

from __future__ import annotations

import json
import re
from collections.abc import Callable, Iterator, Sequence
from dataclasses import replace
from typing import Any

from .items import SourceItem
from .markdown import (
    Doc,
    LinkIndex,
    MarkdownSource,
    clean_tags,
    code_free_lines,
    first_heading,
    first_line,
    in_hidden_folder,
    rewrite_links,
)
from .markup import outside_code
from .models import ImportOptions, SkippedItem
from .timestamps import source_times

NAME = "bear"
LABEL = "Bear backup (.bear2bk)"
#: The key Bear writes its own fields under in a TextBundle's ``info.json``.
BEAR_KEY = "net.shinyfrog.bear"
#: Bear's own marker: only Bear writes ``net.shinyfrog.bear`` metadata.
SCORE = 100

_BUNDLE_SUFFIX = ".textbundle"
_TEXT_RE = re.compile(r"^text\.[^/]+$")
# The patterns below run over a note's text, which can be anything: none of
# them may scan the same text again from every later start position, which
# is quadratic in the text (rc16 review).
#: Bear note links: ``bear://x-callback-url/open-note?<query>`` with an
#: ``id`` parameter (:func:`_note_id`). The query is URL-encoded, so it holds
#: no ``[``: a link that never closes ends where the next one starts.
_BEAR_LINK_RE = re.compile(
    r"\[(?P<text>[^\[\]\n]*)\]\(bear://x-callback-url/open-note\?(?P<query>[^)\s\[]*)\)"
)
_NOTE_ID_RE = re.compile(r"[A-Za-z0-9-]+")
#: A link to a file of the bundle; one line, ending in ``)``
#: (:func:`_closed_links`).
_ASSET_LINK_RE = re.compile(r"!?\[(?P<alt>[^\[\]\n]*)\]\((?P<href>assets/[^)\n]+)\)")
#: Bear's size hint after an image: ``<!-- {"width":200} -->``. The spaces
#: before it go with it (:func:`_without_size_hints`).
_IMAGE_SIZE_RE = re.compile(r"<!--\s*\{[^}<]*\}\s*-->")
#: Characters that end a tag (whitespace aside): ASCII punctuation except
#: ``/``, ``-`` and ``_``, and the CJK full-width punctuation.
_STOP = r"""!"$%&'()*+,.:;<=>?@\[\\\]^`{|}~，。、；：！？「」『』（）"""
_TAG_CHAR = rf"[^\s#{_STOP}]"
#: ``#multi word tag#``: starts and ends with a tag character.
_MULTI_TAG_RE = re.compile(
    rf"(?<![^\s(])(?<!\\)#(?P<tag>{_TAG_CHAR}(?:{_TAG_CHAR}| )*{_TAG_CHAR})#"
)
#: ``#tag`` / ``#nested/tag``: runs to the first stop character.
_TAG_RE = re.compile(rf"(?<![^\s(])(?<!\\)#(?P<tag>{_TAG_CHAR}+)")
_HEX_COLOUR_RE = re.compile(r"^(?:[0-9a-f]{3,4}|[0-9a-f]{6}|[0-9a-f]{8})$", re.IGNORECASE)

ENCRYPTED_REASON = (
    "a locked (encrypted) Bear note; the backup holds only its ciphertext. Remove the "
    "note's encryption in Bear and back up again to import it"
)
TRASHED_REASON = "in Bear's trash; restore it in Bear and back up again to import it"
NO_TEXT_REASON = "TextBundle without a text file; nothing to import"
UNREADABLE_INFO_REASON = (
    "info.json is not Bear's metadata (no 'net.shinyfrog.bear' key); the note is "
    "imported without Bear's dates and state"
)
SIDE_FILE_REASON = "Bear's {what}; read from the notes themselves, not imported"
_SIDE_FILES = {"tags.json": "tag list", "backup.json": "backup summary"}


def _in_bundle(path: str) -> tuple[str, str] | None:
    """The first ``<name>.textbundle`` folder on ``path`` and the path
    inside it, or ``None`` when ``path`` is in no bundle."""
    end = -1
    for part in path.split("/")[:-1]:
        end += len(part) + 1
        if len(part) > len(_BUNDLE_SUFFIX) and part.endswith(_BUNDLE_SUFFIX):
            inside = path[end + 1 :]
            return (path[:end], inside) if inside else None
    return None


def _note_id(query: str) -> str | None:
    """The note id a Bear link's query names (its last ``id`` parameter)."""
    found = None
    for parameter in query.split("&"):
        if parameter.startswith("id="):
            match = _NOTE_ID_RE.match(parameter, 3)
            if match:
                found = match.group(0)
    return found


def _closed_links(
    pattern: re.Pattern[str], replace_link: Callable[[re.Match[str]], str], text: str
) -> str:
    """``pattern.sub(replace_link, text)`` for a pattern whose matches lie in
    one line and end in ``)``.

    Each line is searched only up to its last ``)``: there, every link
    destination that starts runs to a ``)`` and closes, so no part of the
    line is scanned again from a later start position.
    """
    lines = text.split("\n")
    for number, line in enumerate(lines):
        cut = line.rfind(")") + 1
        if cut:
            lines[number] = pattern.sub(replace_link, line[:cut]) + line[cut:]
    return "\n".join(lines)


def _without_size_hints(text: str) -> str:
    """``text`` without Bear's image size hints and the spaces before them."""
    pieces: list[str] = []
    cursor = 0
    for match in _IMAGE_SIZE_RE.finditer(text):
        pieces.append(text[cursor : match.start()].rstrip(" \t"))
        cursor = match.end()
    pieces.append(text[cursor:])
    return "".join(pieces)


def bear_tags(body: str) -> list[str]:
    """Bear's inline tags of ``body``, outside code, in reading order."""
    found: list[str] = []
    for line in code_free_lines(body):
        masked = re.sub(r"`[^`\n]*`", lambda m: " " * len(m.group(0)), line)
        hits: list[tuple[int, str]] = [
            (match.start(), match.group("tag")) for match in _MULTI_TAG_RE.finditer(masked)
        ]
        masked = _MULTI_TAG_RE.sub(lambda m: " " * len(m.group(0)), masked)
        for match in _TAG_RE.finditer(masked):
            tag = match.group("tag").strip("/-_")
            if not tag or tag.isdigit() or (_HEX_COLOUR_RE.match(tag) and re.search(r"\d", tag)):
                continue
            hits.append((match.start(), tag))
        found.extend(tag for _, tag in sorted(hits))
    return clean_tags(found)


def _info(item: SourceItem | None) -> dict[str, Any] | None:
    if item is None:
        return None
    try:
        data = json.loads(item.text)
    except ValueError:
        return None
    meta = data.get(BEAR_KEY) if isinstance(data, dict) else None
    return meta if isinstance(meta, dict) else None


def _first_text(body: str) -> str:
    for line in body.split("\n"):
        text = line.strip().lstrip("#").strip()
        if text:
            return first_line(text)
    return ""


def _id_name(unique_id: Any) -> str:
    """The link name a note is found under by its Bear id."""
    return f"bear-note-id:{unique_id}"


def _flag(meta: dict[str, Any], key: str) -> bool:
    return meta.get(key) in (1, True, "1")


class BearSource(MarkdownSource):
    """Bear backups (``.bear2bk``) as an :class:`~.registry.ImportSource`."""

    name = NAME
    label = LABEL
    #: A note app: the whole backup is its notes (registry: ``note_vault``).
    note_vault = True

    def wants(self, path: str) -> bool:
        return not in_hidden_folder(path)

    def detect(self, items: Sequence[SourceItem]) -> int:
        for item in items:
            found = _in_bundle(item.path)
            if found and found[1] == "info.json" and BEAR_KEY in item.text:
                return SCORE
        return 0

    def collect(
        self, items: Sequence[SourceItem], options: ImportOptions
    ) -> Iterator[Doc | SkippedItem]:
        bundles: dict[str, dict[str, SourceItem]] = {}
        order: list[str] = []
        for item in items:
            found = _in_bundle(item.path)
            if found is None:
                what = _SIDE_FILES.get(item.name)
                reason = (
                    SIDE_FILE_REASON.format(what=what)
                    if what
                    else "not part of a Bear note (no .textbundle folder); not imported"
                )
                yield SkippedItem(item.path, reason)
                continue
            bundle, inside = found
            if bundle not in bundles:
                bundles[bundle] = {}
                order.append(bundle)
            bundles[bundle][inside] = item
        for bundle in order:
            parts = bundles[bundle]
            yield from self._note(bundle, parts)

    def _note(self, bundle: str, parts: dict[str, SourceItem]) -> Iterator[Doc | SkippedItem]:
        texts = sorted(name for name in parts if _TEXT_RE.match(name))
        info_item = parts.get("info.json")
        meta = _info(info_item)
        for name, item in sorted(parts.items()):
            if name != "info.json" and name not in texts[:1]:
                yield SkippedItem(item.path, "not the note's text; not imported")
        if meta is not None and _flag(meta, "encrypted"):
            yield SkippedItem(bundle, ENCRYPTED_REASON)
            return
        if meta is not None and _flag(meta, "trashed"):
            yield SkippedItem(bundle, TRASHED_REASON)
            return
        if not texts:
            yield SkippedItem(bundle, NO_TEXT_REASON)
            return
        item = parts[texts[0]]
        if info_item is not None and meta is None:
            yield SkippedItem(info_item.path, UNREADABLE_INFO_REASON)
        meta = meta or {}
        body = item.text.replace("\r\n", "\n")
        bundle_name = bundle.rsplit("/", 1)[-1].removesuffix(".textbundle")
        # Bear titles a note by its first line; an empty heading leaves the
        # first line of text, as Bear's note list shows it.
        title = (first_heading(body) or "").strip() or _first_text(body) or bundle_name
        if not body.strip():
            yield SkippedItem(item.path, "empty note; nothing to import")
            return
        bear: dict[str, Any] = {}
        unique_id = meta.get("uniqueIdentifier")
        if isinstance(unique_id, str) and unique_id:
            bear["id"] = unique_id
        archived = _flag(meta, "archived")
        if archived:
            bear["archived"] = True
        if _flag(meta, "pinned"):
            bear["pinned"] = True
        folder = "archive/" if archived else ""
        times = source_times(
            # The file's mtime is the backup time, never the note's.
            replace(item, mtime=None),
            tool_created=("creationDate", meta.get("creationDate")),
            tool_updated=("modificationDate", meta.get("modificationDate")),
            use_filename=False,
        )
        yield Doc(
            item=item,
            title=title,
            body=body,
            key=f"bear:{unique_id}" if bear.get("id") else None,
            display_path=f"{folder}{title.replace('/', '-')}.md",
            tags=bear_tags(body),
            frontmatter={"bear": bear} if bear else {},
            times=times,
            link_names=[title, *([_id_name(unique_id)] if bear.get("id") else [])],
        )

    def link_body(self, doc: Doc, body: str, index: LinkIndex) -> str:
        def bear_link(match: re.Match[str]) -> str:
            note_id = _note_id(match.group("query"))
            found = index.wiki(_id_name(note_id), doc.path) if note_id else None
            text = " ".join(match.group("text").replace("|", "-").split())
            if found is None or not text:
                return match.group(0)
            return f"[[{found.permalink}|{text}]]"

        def asset(match: re.Match[str]) -> str:
            name = match.group("href").removeprefix("assets/")
            return f"(attachment not imported: {name})"

        def rewrite(text: str) -> str:
            text = _BEAR_LINK_RE.sub(bear_link, text)
            text = _closed_links(_ASSET_LINK_RE, asset, text)
            return _without_size_hints(text) if "(attachment not imported:" in text else text

        body = outside_code(body, rewrite)
        return rewrite_links(
            body,
            wiki=lambda target: index.wiki(target, doc.path),
            markdown=lambda href: index.markdown(href, doc.path),
        )


SOURCE = BearSource()
