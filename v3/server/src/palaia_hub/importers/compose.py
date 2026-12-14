"""Building blocks every import source uses to turn an item into a note.

- :func:`import_permalink` / :func:`capture_permalink` — the deterministic
  permalink of an item, from the source's own identity for it (its path, or
  a key the source passes), volatility-free (format spec §4.1);
- :func:`safe_title` — a title the writer accepts, keeping the original;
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
from collections.abc import Mapping, Sequence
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


def content_digest(text: str) -> str:
    """A digest of what an item says, to tell an item imported again from one
    that changed in the source since (issue #769).

    Line ends and trailing spaces do not count, and a link to another
    imported item counts by that item's identity only: renaming or moving
    the linked item in the source changes its permalink and the link's text,
    not what this item says.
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
        parts.extend((normalized[cursor : link.start], f"[[{identity}{anchor}]]"))
        cursor = link.end
    parts.append(normalized[cursor:])
    return hashlib.sha256("".join(parts).encode()).hexdigest()[:CONTENT_DIGEST_LENGTH]


def properties_digest(properties: Mapping[str, Any]) -> str:
    """A digest of an item's property values (see :func:`build_item`); the
    order of the properties does not count."""
    canonical = json.dumps(properties, sort_keys=True, ensure_ascii=False, default=str)
    return hashlib.sha256(canonical.encode()).hexdigest()[:CONTENT_DIGEST_LENGTH]


def clean_slug(text: str, *, limit: int = SLUG_LIMIT) -> str:
    """Slugify ``text`` with every volatility token cut out.

    ``2026-12-08 Standup`` → ``standup``; ``Release v2.1 notes`` →
    ``release-notes``. Returns ``""`` when nothing stable is left.
    """
    slug = pl.slugify(text)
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
    folder structure is kept (each folder slugified), the digest comes from
    ``key`` (default: ``path``) — the item's identity in the source. The
    same item therefore always maps to the same permalink, which is what
    makes a re-run report it as already imported. Pass ``key`` when the
    readable ``path`` is not the identity (a Notion file name with its ID
    suffix stripped, one entry of a file that holds several).
    """
    identity = path if key is None else key
    parts = [part for part in path.split("/") if part]
    folders = [clean_slug(part) for part in parts[:-1]]
    leaf = clean_slug(_stem(parts[-1]) if parts else "") or "entry"
    segments = [IMPORTED_ROOT, source, *[folder for folder in folders if folder]]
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


def safe_title(title: str, *, fallback: str) -> tuple[str, str | None]:
    """A title the writer accepts, and the original when it had to change.

    The writer rejects titles with a date or version token (§4.1). The
    token is cut out when that leaves a usable title (``Standup 2026-12-08``
    → ``Standup``); otherwise ``fallback`` is used. The second value is the
    original title, to keep as an ``- [imported-title]`` line, or ``None``
    when the title was usable as it was.
    """
    stripped = title.strip()
    if stripped and not pl.volatility_violations(stripped):
        return stripped, None
    cleaned = " ".join(pl.strip_volatile(stripped).split()).strip(" -_.,:;()[]")
    if cleaned and pl.slugify(cleaned) and not pl.volatility_violations(cleaned):
        return cleaned, stripped or None
    return fallback, stripped or None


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
    of the item too (rc16 review, issue #880).
    """
    clashing = ENGINE_OWNED_KEYS.intersection(frontmatter or {})
    if clashing:
        raise ValueError(f"frontmatter keys {sorted(clashing)} are set by the import core")
    identity = path if key is None else key
    digest = identity_digest(source, identity)
    use_title, original_title = safe_title(title, fallback=f"Imported {label} entry {digest}")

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

    created = times.created if times is not None else None
    updated = times.updated if times is not None else None

    if destination == "capture":
        permalink = capture_permalink(source, identity, use_title)
        reason = why or DEFAULT_CAPTURE_WHY.format(label=label)
        line = source_line or _default_source_line(label, path, options)
        capture_body = _capture_body(
            entity=use_title, why=reason, raw=body, source_line=line, original=original_title
        )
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
    if original_title is not None:
        note_body = (
            note_body + "\n" if note_body else ""
        ) + f"- [imported-title] {original_title}\n"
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


def _capture_body(
    *, entity: str, why: str, raw: str, source_line: str, original: str | None
) -> str:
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
    if original is not None:
        lines.append(f"- [imported-title] {original}")
    return "\n".join(lines) + "\n"


def _default_source_line(label: str, path: str, options: ImportOptions) -> str:
    exported = f", exported {options.exported_at}" if options.exported_at else ""
    return f"{label} import, {path}{exported}"


def _stem(name: str) -> str:
    suffix = PurePosixPath(name).suffix
    return name[: -len(suffix)] if suffix and len(suffix) <= 10 else name


__all__ = [
    "CONTENT_DIGEST_LENGTH",
    "DEFAULT_CAPTURE_WHY",
    "ENGINE_OWNED_KEYS",
    "IMPORTED_ROOT",
    "INBOX_ROOT",
    "build_item",
    "capture_permalink",
    "clean_slug",
    "content_digest",
    "properties_digest",
    "identity_digest",
    "import_folder",
    "import_permalink",
    "permalink_identity",
    "safe_title",
]
