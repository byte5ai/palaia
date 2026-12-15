"""Import OpenViking memories, from an OVPack export (issue #742).

OpenViking (https://github.com/volcengine/OpenViking, AGPL-3.0) is a
context database and a Hermes Agent memory provider. It keeps what it
extracts from sessions as Markdown files under
``viking://user/<user>/memories/`` (``profile.md``, ``preferences/<user>/
<topic>.md``, ``entities/<category>/<name>.md``, ``events/<y>/<m>/<d>/
<event>.md``, ``cases/``, ``experiences/``, ``trajectories/``, ``tools/``,
``skills/``; a peer's under ``viking://user/<user>/peers/<peer>/memories/``)
(``docs/en/api/16-memory.md``, "Built-in Memory Types", and the templates
``openviking/system_assets/memory/memory_templates/builtin/*.yaml``). A
memory file ends in a ``<!-- MEMORY_FIELDS {json} -->`` comment that holds
its fields (``openviking/session/memory/utils/memory_fields.py`` and
``memory_file_utils.py``: ``user``/``topic`` of a preference,
``category``/``name`` of an entity, ``event_name``/``summary`` of an
event, ``version``, ``memory_type``, ``links``).

Its way out is ``ov export viking://user/<user>/memories <file>.ovpack``:
an OVPack v3 zip with one root folder, ``<root>/files/`` holding the files
under their OpenViking paths (each folder with generated
``.abstract.md``/``.overview.md`` summaries) and ``<root>/_ovpack/``
holding ``manifest.json`` (``kind`` ``openviking.ovpack``,
``format_version`` 3, ``root.uri``) and ``index_records.jsonl``
(``docs/en/guides/09-ovpack.md``, "Package Layout" and "Index Fields").
All of this is read from those docs and files at commit ``435740b``
(2026-12-11); no OpenViking code is used (AGPL-3.0). The fixture is built
from them (synthetic: extracting memories needs OpenViking's
memory-extraction and embedding models).

The import takes the ``.ovpack`` file as it is (the CLI reads any zip; the
dashboard takes it renamed to ``.zip``) or its unzipped folder.

Mapping: each memory file is a capture (``--as note``: a note under
``<user>/`` with the file's folders), its identity the file's
``viking://`` URI, its fields under ``import.*``; its links to other
memory files of the import point at where those land. OpenViking keeps no
creation or change time in a package (its index fields ``created_at`` and
``updated_at`` are rebuilt on import, says the OVPack guide), so the
times are a field's own ``created_at``/``updated_at`` when a file has
them, an event's day from its path, else the file's time in the zip. Not
imported: the generated folder summaries, ``soul.md``/``identity.md``
(the agent's instructions, not memory), anything outside ``memories/``
(sessions, resources), and the package's own metadata.
"""

from __future__ import annotations

import json
import re
from collections.abc import Iterator, Mapping, Sequence
from dataclasses import dataclass, replace
from pathlib import PurePosixPath
from typing import Any
from urllib.parse import unquote

from .api_export import (
    Record,
    is_text,
    load_json,
    map_records,
    option_problems,
    title_of,
    without_none,
)
from .items import SourceItem
from .markdown import LinkIndex, LinkTarget, rewrite_links
from .models import ImportOptions, MappedNote, SkippedItem

NAME = "openviking"
LABEL = "OpenViking"

NOT_AN_EXPORT_REASON = (
    "not part of an OpenViking package: expected the files of 'ov export ... <file>.ovpack', "
    'with its _ovpack/manifest.json (see docs/import-mappings.md, "OpenViking")'
)
METADATA_REASON = "OpenViking's package metadata (manifest and index), not memory; not imported"
INSTRUCTIONS_REASON = "the agent's instructions in OpenViking, not memory; not imported"
OUTSIDE_REASON = "OpenViking content outside memories/ (a session or resource); not imported"

#: The opening line of a memory file's fields comment. The comment is found
#: from its end (see :func:`_split`): a pattern searched for with a leading
#: ``\s*`` retries it from every position of a long run of whitespace, which
#: is quadratic in the file (rc16 review).
_FIELDS_OPEN_RE = re.compile(r"<!--\s*MEMORY_FIELDS\s*\n")
_FIELDS_CLOSE = "\n-->"
_SCHEME = "viking://"
#: Owner and memory path of a memory file's URI.
_MEMORY_URI_RE = re.compile(
    r"^viking://user/(?P<user>[^/]+)/(?:peers/(?P<peer>[^/]+)/)?memories/(?P<path>.+)$"
)
_EVENT_DAY_RE = re.compile(r"^events/(?P<y>\d{4})/(?P<m>\d{1,2})/(?P<d>\d{1,2})/")
_SUMMARIES = frozenset({".abstract.md", ".overview.md"})
_INSTRUCTIONS = frozenset({"soul.md", "identity.md"})
_KINDS = {
    "profile": "profile",
    "preferences": "preference",
    "entities": "entity",
    "events": "event",
    "cases": "case",
    "experiences": "experience",
    "trajectories": "trajectory",
    "tools": "tool memory",
    "skills": "skill memory",
    "rules": "rule",
}


@dataclass(frozen=True, slots=True)
class _Package:
    #: The package's folder in the import ("" when a zip's one root folder
    #: was taken off, as the zip loader does), ending in "/" otherwise.
    prefix: str
    uri: str


@dataclass(frozen=True, slots=True)
class _Memory:
    """A memory file the import brings, planned without its text."""

    item: SourceItem
    uri: str
    match: re.Match[str]

    def record(self) -> Record:
        """The memory's record, its file read now."""
        return _record(self.item, self.uri, self.match)


def _manifest(document: Any) -> str | None:
    """The package's root URI, when ``document`` is an OVPack manifest."""
    if not isinstance(document, dict) or document.get("kind") != "openviking.ovpack":
        return None
    root = document.get("root")
    uri = root.get("uri") if isinstance(root, dict) else None
    return str(uri).rstrip("/") if is_text(uri) else None


_MANIFEST = "_ovpack/manifest.json"


def _is_manifest_path(path: str) -> bool:
    return path == _MANIFEST or path.endswith(f"/{_MANIFEST}")


class OpenVikingSource:
    """OpenViking memory files, from an OVPack export."""

    name = NAME
    label = LABEL

    def wants(self, path: str) -> bool:
        return path.lower().endswith((".md", ".json", ".jsonl"))

    def detect(self, items: Sequence[SourceItem]) -> int:
        # The manifest's kind "openviking.ovpack" is OpenViking's own marker.
        for item in items:
            if _is_manifest_path(item.path) and _manifest(load_json(item)) is not None:
                return 100
        return 0

    def map(
        self, items: Sequence[SourceItem], options: ImportOptions
    ) -> Iterator[MappedNote | SkippedItem]:
        yield from option_problems(options)
        packages = self._packages(items)
        summaries: dict[str, int] = {}
        # Every memory planned first, so that a link can point at where its
        # target lands: a record's permalink comes from its key and title,
        # never from its text. The plan keeps no text (an export may be far
        # larger than the hub's memory, rc16 review #914): a memory's record
        # is built once for the link index and again when it is written.
        planned: list[SkippedItem | _Memory] = []
        for item in items:
            if not self.wants(item.path):
                continue
            package = next((p for p in packages if item.path.startswith(p.prefix)), None)
            parts = PurePosixPath(item.path[len(package.prefix) :]).parts if package else ()
            if package is None or len(parts) < 2:
                planned.append(SkippedItem(item.path, NOT_AN_EXPORT_REASON))
                continue
            if parts[0] == "_ovpack":
                planned.append(SkippedItem(item.path, METADATA_REASON))
                continue
            if parts[0] != "files" or not item.path.lower().endswith(".md"):
                planned.append(SkippedItem(item.path, NOT_AN_EXPORT_REASON))
                continue
            if parts[-1] in _SUMMARIES:
                summaries[package.prefix] = summaries.get(package.prefix, 0) + 1
                continue
            uri = "/".join([package.uri, *parts[1:]])
            match = _MEMORY_URI_RE.match(uri)
            if match is None:
                planned.append(SkippedItem(item.path, OUTSIDE_REASON))
                continue
            if match["path"] in _INSTRUCTIONS:
                planned.append(SkippedItem(item.path, INSTRUCTIONS_REASON))
                continue
            planned.append(_Memory(item, uri, match))
        index = self._link_index(planned, options)
        seen: set[str] = set()
        for entry in planned:
            if isinstance(entry, SkippedItem):
                yield entry
                continue
            record = entry.record()
            text = _linked(record.text, record.key, index)
            yield from map_records(
                NAME,
                label=LABEL,
                item=entry.item,
                records=[replace(record, text=text)],
                options=options,
                seen=seen,
            )
        for prefix, count in summaries.items():
            yield SkippedItem(
                f"{prefix}files#summaries",
                f"{count} folder summar{'y' if count == 1 else 'ies'} OpenViking generated "
                f"(.abstract.md, .overview.md), made from the memories themselves; not imported",
            )

    @staticmethod
    def _link_index(planned: Sequence[SkippedItem | _Memory], options: ImportOptions) -> LinkIndex:
        """Where each memory this import brings lands, by its URI: exactly as
        written, since ``entities/ACME.md`` and ``entities/acme.md`` are two
        memories with two permalinks (rc16 review, #913)."""
        index = LinkIndex(case_sensitive=True)
        seen: set[str] = set()
        for entry in planned:
            if isinstance(entry, SkippedItem):
                continue
            record = entry.record()
            for out in map_records(
                NAME, label=LABEL, item=entry.item, records=[record], options=options, seen=seen
            ):
                if isinstance(out, MappedNote):
                    index.add(_link_path(record.key), out.permalink)
        return index

    @staticmethod
    def _packages(items: Sequence[SourceItem]) -> list[_Package]:
        """Each package in ``items`` with its root URI, deepest folder first."""
        packages = []
        for item in items:
            if _is_manifest_path(item.path):
                uri = _manifest(load_json(item))
                if uri is not None:
                    prefix = item.path[: -len(_MANIFEST)]
                    packages.append(_Package(prefix=prefix, uri=uri))
        return sorted(packages, key=lambda package: len(package.prefix), reverse=True)


def _split(text: str) -> tuple[str, dict[str, Any]]:
    """A memory file's text without its fields comment, and the fields.

    The comment is the file's last element (OpenViking writes
    ``<text>\\n\\n<!-- MEMORY_FIELDS\\n<json>\\n-->``): the text must end in
    ``\\n-->``, and the comment opens at the last opening line before it (a
    JSON string holds no line break, so no opening line is inside the JSON).
    Every step is one pass over the text.
    """
    end = len(text.rstrip())
    close = end - len(_FIELDS_CLOSE)
    if close < 0 or not text.startswith(_FIELDS_CLOSE, close):
        return text, {}
    opening = None
    for found in _FIELDS_OPEN_RE.finditer(text, 0, close):
        opening = found
    if opening is None:
        return text, {}
    try:
        fields = json.loads(text[opening.end() : close])
    except ValueError:
        return text, {}
    return text[: opening.start()].rstrip(), fields if isinstance(fields, dict) else {}


def _link_path(uri: str) -> str:
    """A memory's place in the link index: its URI without the scheme
    (``user/alex/memories/profile.md``), so a path relative to a linking
    file and a ``viking://`` URI name it alike."""
    return uri.removeprefix(_SCHEME)


def _linked(text: str, uri: str, index: LinkIndex) -> str:
    """``text`` with its links to memories of this import pointed at them.

    OpenViking links memories with Markdown links, the target a path
    relative to the linking file (percent-encoded) or, where no relative
    path reaches it, its ``viking://`` URI
    (``openviking/session/memory/utils/link_renderer.py``, read as a format
    reference). Such a link becomes ``[[<permalink>|text]]`` as in the
    Markdown imports; a link to anything this import does not bring, and
    any link in code (inline, fenced or indented: OpenViking writes plain
    CommonMark), stays as written.
    """
    here = _link_path(uri)

    def markdown(href: str) -> tuple[LinkTarget, str | None] | None:
        raw = href[1:-1] if href.startswith("<") and href.endswith(">") else href
        if not raw.startswith(_SCHEME):
            return index.markdown(href, here)
        path, _, anchor = raw.removeprefix(_SCHEME).partition("#")
        hit = index.relative(unquote(path), "")
        return (hit, unquote(anchor) or None) if hit is not None else None

    return rewrite_links(text, wiki=None, markdown=markdown, indented_code=True)


def _record(item: SourceItem, uri: str, match: re.Match[str]) -> Record:
    body, fields = _split(item.text)
    path = match["path"]
    memory_type = str(fields.get("memory_type") or path.split("/", 1)[0].removesuffix(".md"))
    owner = match["user"] + (f" (peer {match['peer']})" if match["peer"] else "")
    folder = "/".join(
        [match["user"], *(["peers", match["peer"]] if match["peer"] else [])]
        + list(PurePosixPath(path).parts[:-1])
    )
    created, created_field = fields.get("created_at"), "created_at"
    day = _EVENT_DAY_RE.match(path)
    if created is None and day is not None:
        created = f"{day['y']}-{int(day['m']):02d}-{int(day['d']):02d}"
        created_field = "event path date"
    provenance = without_none(
        {
            "uri": uri,
            "user": match["user"],
            "peer": match["peer"],
            "memory_type": memory_type,
            **{
                key: value
                for key, value in fields.items()
                if key not in {"content", "memory_type"} and value not in (None, "", [], {})
            },
        }
    )
    return Record(
        key=uri,
        text=body.strip(),
        owner=f"user {owner}",
        folder=folder,
        kind=_KINDS.get(memory_type, f"{memory_type} memory"),
        # Never left to the text, whose links are rewritten after the
        # permalinks are planned: the permalink comes from the title.
        title=_title(memory_type, path, fields, owner) or title_of(body),
        created=created,
        created_field=created_field,
        updated=fields.get("updated_at"),
        tags=[memory_type] if re.fullmatch(r"[a-z0-9-]+", memory_type) else [],
        provenance=provenance,
    )


def _words(name: str) -> str:
    return name.replace("_", " ").strip()


def _title(memory_type: str, path: str, fields: Mapping[str, Any], owner: str) -> str:
    stem = PurePosixPath(path).stem
    if memory_type == "profile":
        return f"Profile of {owner}"
    if memory_type == "preferences":
        user = fields.get("user") or PurePosixPath(path).parent.name
        topic = fields.get("topic") or stem
        return f"Preference of {user}: {_words(str(topic))}"
    if memory_type == "events" and is_text(fields.get("summary")):
        return title_of(str(fields["summary"]))
    for key in ("name", "event_name", "title"):
        if is_text(fields.get(key)):
            return _words(str(fields[key]))
    return _words(stem)


SOURCE = OpenVikingSource()

__all__ = [
    "INSTRUCTIONS_REASON",
    "LABEL",
    "METADATA_REASON",
    "NAME",
    "NOT_AN_EXPORT_REASON",
    "OUTSIDE_REASON",
    "SOURCE",
]
