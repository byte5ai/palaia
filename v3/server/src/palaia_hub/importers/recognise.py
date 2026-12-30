"""Recognise an item imported before by what its note recorded of it (issue #1285).

Most sources end every permalink with a digest of the item's stable key, so
:class:`~.runner.ImportRunner` finds an earlier import by the permalink
alone. palaia v2 and basic-memory build the permalink from the item's title
and part of its id, and notes imported that way are in people's memories: a
new title gives a new permalink, so the permalink alone cannot find them.
What does is the provenance every import has always written under
``import``: v2's entry id, basic-memory's permalink and file path.

A source names the values that recognise its item
(:attr:`~.models.MappedNote.recognised_by`, strongest first), and they are
compared for equality only: a similar title or text recognises nothing.

An item without an id of its own goes by its path or file name, which a move
or a new export changes. :func:`moved` finds its note by what it says: the
same title and the same text (issue #1339), unless its creation time or its
tags say that it is another one (issue #1421).
"""

from __future__ import annotations

from collections.abc import Container, Iterable, Mapping, Sequence
from dataclasses import dataclass
from typing import TYPE_CHECKING, Any, Literal, Protocol

from palaia_hub.vault import frontmatter as fm

from .compose import (
    IMPORTED_ROOT,
    INBOX_ROOT,
    content_digest,
    one_word_tags,
    permalink_identity,
)
from .timestamps import normalize_time

if TYPE_CHECKING:
    from palaia_hub.vault.engine import VaultEngine

    from .models import Destination, Recognition


class Recognisable(Protocol):
    """What recognising needs of a mapped item."""

    @property
    def permalink(self) -> str: ...
    @property
    def recognised_by(self) -> tuple[Recognition, ...]: ...
    @property
    def address_keys(self) -> tuple[str, ...]: ...
    @property
    def link_names(self) -> tuple[str, ...]: ...
    @property
    def content_digest(self) -> str | None: ...


@dataclass(frozen=True, slots=True)
class EarlierNote:
    """A note in the vault that an earlier import may have written."""

    permalink: str
    #: The permalinks it has or had under this source's folder or ``inbox/``.
    addresses: tuple[str, ...]
    #: The recorded values the items of this run ask for, plus the digest.
    provenance: Mapping[str, str]


def earlier_notes(
    engine: VaultEngine, source: str, items: Sequence[Recognisable]
) -> list[EarlierNote]:
    """The notes in the vault that ``source`` may have imported.

    A note keeps its permalink when it is moved and gets the old one as an
    alias when it is renamed, so both are looked at. Reads each of those
    notes once: call it on a worker thread.
    """
    fields = {name for item in items for way in item.recognised_by for name, _ in way}
    if not fields:
        return []
    fields.add("content_digest")
    prefixes = (f"{IMPORTED_ROOT}/{source}/", f"{INBOX_ROOT}/")
    found: list[EarlierNote] = []
    for path, entry in sorted(engine.catalog.items()):
        if entry.permalink is None:
            continue
        addresses = tuple(
            name for name in (entry.permalink, *entry.aliases) if name.startswith(prefixes)
        )
        if not addresses:
            continue
        try:
            meta = engine.read_note_at(path).frontmatter.get("import")
        except (OSError, ValueError):
            continue
        recorded = meta if isinstance(meta, Mapping) else {}
        found.append(
            EarlierNote(
                permalink=entry.permalink,
                addresses=addresses,
                provenance={
                    name: str(recorded[name]) for name in fields if recorded.get(name) is not None
                },
            )
        )
    return found


def recognise(items: Sequence[Recognisable], earlier: Sequence[EarlierNote]) -> dict[int, str]:
    """Position of each item imported before -> the permalink of its note.

    Every item is looked up by its strongest way first, and a note one item
    was found as is not offered to another, so a weaker way (the same file
    path) never takes a note from the item it belongs to.
    """
    known: dict[int, str] = {}
    free = set(range(len(earlier)))
    first_of: dict[Recognition, int] = {}
    copies: dict[int, int] = {}
    waiting: list[int] = []
    for index, item in enumerate(items):
        if not item.recognised_by:
            continue
        first = first_of.setdefault(item.recognised_by[0], index)
        if first == index:
            waiting.append(index)
        else:
            copies[index] = first

    def take(index: int, hits: list[int], *, every: bool) -> None:
        item = items[index]
        chosen = min(
            hits,
            key=lambda hit: (
                earlier[hit].permalink != item.permalink,
                earlier[hit].provenance.get("content_digest") != item.content_digest,
                earlier[hit].permalink,
            ),
        )
        known[index] = earlier[chosen].permalink
        free.difference_update(hits if every else (chosen,))

    for level in range(max((len(items[index].recognised_by) for index in waiting), default=0)):
        tables: dict[tuple[str, ...], dict[tuple[str | None, ...], list[int]]] = {}
        for index in waiting:
            ways = items[index].recognised_by
            if index in known or level >= len(ways):
                continue
            names = tuple(name for name, _ in ways[level])
            if names not in tables:
                tables[names] = _table(earlier, sorted(free), names)
            hits = tables[names].get(tuple(value for _, value in ways[level]), [])
            if hits := [hit for hit in hits if hit in free]:
                # The strongest way names one item: an earlier palaia that
                # imported it twice (retitled in between) left two notes.
                take(index, hits, every=level == 0)

    # A note whose provenance was edited away still has its address.
    bare = [hit for hit in sorted(free) if "source" not in earlier[hit].provenance]
    lengths = {len(key) for index in waiting for key in items[index].address_keys}
    ends: dict[str, list[int]] = {}
    for hit in bare:
        for end in _ends(earlier[hit].addresses, lengths):
            ends.setdefault(end, []).append(hit)
    for index in waiting:
        if index in known:
            continue
        found = {hit for key in items[index].address_keys for hit in ends.get(key, [])}
        if hits := sorted(found & free):
            take(index, hits, every=True)

    for index, first in copies.items():
        if first in known:
            known[index] = known[first]
    return known


class Movable(Protocol):
    """What :func:`moved` needs of a mapped item."""

    @property
    def permalink(self) -> str: ...
    @property
    def title(self) -> str: ...
    @property
    def destination(self) -> Destination: ...
    @property
    def content_digest(self) -> str | None: ...
    @property
    def properties_digest(self) -> str | None: ...
    @property
    def unlinked_digest(self) -> str | None: ...
    @property
    def created(self) -> str | None: ...
    @property
    def created_stated(self) -> bool: ...
    @property
    def tags(self) -> frozenset[str]: ...


@dataclass(frozen=True, slots=True)
class Moved:
    """What :func:`moved` found."""

    #: Position of an item -> the permalink of the note it was imported as.
    known: Mapping[int, str]
    #: Those of them that only title and text speak for: they can be another
    #: note that says the same.
    unsure: frozenset[int]


def moved(
    engine: VaultEngine, source: str, items: Mapping[int, Movable], taken: Container[str]
) -> Moved:
    """Each of ``items`` that ``source`` imported before from another place.

    ``taken`` are the notes other items of this run were imported as: two
    different notes that say the same are both in the source, so both come
    in. Each note is found for one item only, for the same reason. An item
    whose time or tags are a note's goes before one that has neither.
    """
    wanted: dict[tuple[Destination, str], list[int]] = {}
    for index, item in items.items():
        wanted.setdefault((item.destination, item.title), []).append(index)
    found: dict[int, str] = {}
    possible: list[tuple[str, list[int]]] = []
    if not wanted:
        return Moved(found, frozenset())
    for path, entry in sorted(engine.catalog.items()):
        permalink = entry.permalink
        if permalink is None or permalink in taken or permalink_identity(permalink) is None:
            continue
        if permalink.startswith(f"{IMPORTED_ROOT}/{source}/"):
            destination: Destination = "note"
        elif permalink.startswith(f"{INBOX_ROOT}/{source}-"):
            destination = "capture"
        else:
            continue
        # Its title at the import, which a rename in palaia keeps as an alias.
        titles = dict.fromkeys((entry.title, *entry.aliases))
        waiting = [
            index
            for title in titles
            for index in wanted.get((destination, title), [])
            if index not in found
        ]
        if not waiting:
            continue
        try:
            note = engine.read_note_at(path)
        except (OSError, ValueError):
            continue
        meta = note.frontmatter.get("import")
        recorded = meta if isinstance(meta, Mapping) else {}
        alike = [
            (index, _same_origin(items[index], recorded, note.frontmatter))
            for index in sorted(waiting)
            if _says(items[index], recorded, note.body)
        ]
        same = next((index for index, origin in alike if origin == "same"), None)
        if same is not None:
            found[same] = permalink
        elif unsure := [index for index, origin in alike if origin == "unknown"]:
            possible.append((permalink, unsure))
    guessed: set[int] = set()
    for permalink, candidates in possible:
        guess = next((index for index in candidates if index not in found), None)
        if guess is not None:
            found[guess] = permalink
            guessed.add(guess)
    return Moved(found, frozenset(guessed))


def tag_set(frontmatter: Mapping[str, Any]) -> frozenset[str]:
    """The tags of a note to compare, without the one every capture has."""
    tags = one_word_tags(fm.string_list(frontmatter.get("tags")))
    return frozenset(tag.casefold() for tag in tags) - {"inbox"}


def _same_origin(
    item: Movable, recorded: Mapping[str, Any], frontmatter: Mapping[str, Any]
) -> Literal["same", "other", "unknown"]:
    """Whether a note that says what ``item`` says was made from it, by the
    time it was created and its tags, where both have them. A time taken from
    a file changes with a copy: another one says nothing. Nor do tags that
    one of the two has on top: they can be added in palaia or in the source
    since."""
    tags = tag_set(frontmatter)
    both_tagged = bool(tags and item.tags)
    if both_tagged and not (tags <= item.tags or item.tags <= tags):
        return "other"
    created, _ = normalize_time(frontmatter.get("created"))
    if created is not None and item.created is not None:
        if created == item.created:
            return "same"
        if item.created_stated and "created_from" not in recorded:
            return "other"
    return "same" if both_tagged and tags == item.tags else "unknown"


def _says(item: Movable, recorded: Mapping[str, Any], body: str) -> bool:
    """Whether a note imported before says what ``item`` says."""
    properties = recorded.get("properties_digest")
    if None not in (properties, item.properties_digest) and properties != item.properties_digest:
        return False
    if item.content_digest is not None and recorded.get("content_digest") == item.content_digest:
        return True
    # The items it links to may have moved with it.
    return item.unlinked_digest is not None and item.unlinked_digest == content_digest(
        body, linked=False
    )


def filed_since(
    engine: VaultEngine, items: Sequence[Recognisable], known: Mapping[int, str]
) -> frozenset[int]:
    """The items that were captures in ``inbox/`` once and are in the vault no
    more: filed or removed since. One git call, however many items."""
    wanted = {
        index: item.address_keys
        for index, item in enumerate(items)
        if item.address_keys and index not in known
    }
    if not wanted:
        return frozenset()
    lengths = {len(key) for keys in wanted.values() for key in keys}
    stems = (path.removesuffix(".md") for path in engine.git.paths_in_history(f"{INBOX_ROOT}/"))
    ends = set(_ends(stems, lengths))
    return frozenset(index for index, keys in wanted.items() if not ends.isdisjoint(keys))


def renamed_links(
    engine: VaultEngine, items: Sequence[Recognisable], known: Mapping[int, str]
) -> dict[str, str]:
    """Name an item is linked by in the source (lower case) -> the note it was
    imported as, for the names that note does not go by.

    A note retitled in the source keeps its old title in palaia, so a link
    to the new title would lead nowhere. A name two items share is left out:
    it says nothing about which one is meant.
    """
    targets: dict[str, set[str]] = {}
    for index, item in enumerate(items):
        for name in item.link_names:
            targets.setdefault(name.lower(), set()).add(known.get(index, item.permalink))
    names: dict[str, str] = {}
    for index, existing in known.items():
        path = engine.path_for_permalink(existing)
        if path is None:
            continue
        entry = engine.catalog[path]
        own = {existing.lower(), entry.title.lower(), *(alias.lower() for alias in entry.aliases)}
        for name in items[index].link_names:
            key = name.lower()
            if key not in own and len(targets[key]) == 1:
                names[key] = existing
    return names


def _table(
    earlier: Sequence[EarlierNote], hits: Iterable[int], names: tuple[str, ...]
) -> dict[tuple[str | None, ...], list[int]]:
    table: dict[tuple[str | None, ...], list[int]] = {}
    for hit in hits:
        provenance = earlier[hit].provenance
        table.setdefault(tuple(provenance.get(name) for name in names), []).append(hit)
    return table


def _ends(addresses: Iterable[str], lengths: Iterable[int]) -> set[str]:
    """The last characters of each address, where a ``-`` sets them off."""
    return {
        address[-length:]
        for address in addresses
        for length in lengths
        if address[-length - 1 : -length] == "-"
    }


__all__ = [
    "EarlierNote",
    "Moved",
    "Recognisable",
    "earlier_notes",
    "filed_since",
    "moved",
    "recognise",
    "renamed_links",
    "tag_set",
]
