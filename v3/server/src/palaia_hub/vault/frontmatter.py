"""Frontmatter handling — raw YAML only.

Scope discipline: this module reads and writes the YAML block *as data* so
the engine can maintain the identity keys it owns (``title``, ``permalink``,
``created``/``modified``, ``aliases``, ``origin``) and render the canonical
write form of format spec §2.2. It deliberately does **not** interpret note
*semantics* — observations, relations, embeds and the warning taxonomy are
SPEC-103's job. Unknown keys are preserved verbatim.
"""

from __future__ import annotations

from collections.abc import Iterable, Mapping
from dataclasses import dataclass
from datetime import UTC, datetime
from typing import Any

import yaml

FENCE = "---"

#: Canonical key order for engine writes (format spec §2.1 table order);
#: unknown keys follow, sorted alphabetically (§2.2).
KEY_ORDER: tuple[str, ...] = (
    "title",
    "permalink",
    "type",
    "tags",
    "created",
    "modified",
    "scope",
    "origin",
    "aliases",
    "status",
    "capture_id",
    "schema",
)

_BOM = "﻿"

#: How much YAML aliases may add to a frontmatter block, counted in nodes
#: plus the characters of repeated text. A parsed block keeps an alias as a
#: shared reference, but everything that reads it (the index, the importers,
#: the writer) walks the expanded values: chained aliases (``b: [*a, *a]``,
#: ``c: [*b, *b]``, …) turn a few hundred bytes into billions of elements.
_MAX_ALIAS_EXPANSION = 100_000

#: How deep a frontmatter block may nest, aliases expanded. PyYAML builds a
#: block recursively, and so does everything that walks its values (the
#: writer, the index): nesting a few hundred levels deep, spelled out or
#: through a chain of aliases, overflows the interpreter's stack (issue
#: #777). Real frontmatter stays within a handful of levels.
_MAX_DEPTH = 64

#: Largest frontmatter block parsed, in characters. PyYAML reads about a
#: quarter of a megabyte per second, so an 8 MB block (the upload cap per
#: file) takes half a minute; far above any real block (issue #777).
MAX_FRONTMATTER_CHARS = 256 * 1024


#: What makes a block unreadable besides broken YAML, for the messages that
#: tell a user what to fix.
UNREADABLE_CAUSES = (
    f"broken YAML, nesting deeper than {_MAX_DEPTH} levels, "
    f"or a block over {MAX_FRONTMATTER_CHARS // 1024} KB"
)


class _AliasExpansionError(yaml.YAMLError):
    """Aliases that repeat too much content, or that contain themselves."""


class _NestingError(yaml.YAMLError):
    """A block that nests deeper than :data:`_MAX_DEPTH`."""


class UnreadableRenderError(ValueError):
    """The canonical write form of a frontmatter mapping would not read back
    (issue #881): over :data:`MAX_FRONTMATTER_CHARS` once rendered — PyYAML
    doubles every apostrophe of a quoted value — or nested too deep. Writing
    it would turn a valid note into one whose frontmatter is discarded."""


class _DepthLimitedLoader(yaml.SafeLoader):
    """``yaml.SafeLoader`` that refuses a block nesting deeper than
    :data:`_MAX_DEPTH` while composing it, before the recursion gets deep."""

    def __init__(self, stream: str) -> None:
        super().__init__(stream)
        self._depth = 0

    def compose_node(self, parent: yaml.Node | None, index: int) -> yaml.Node | None:
        self._depth += 1
        try:
            if self._depth > _MAX_DEPTH:
                raise _NestingError(f"the YAML nests deeper than {_MAX_DEPTH} levels")
            return super().compose_node(parent, index)
        finally:
            self._depth -= 1


@dataclass(frozen=True, slots=True)
class ParsedFile:
    """The raw split of a note file into frontmatter mapping and body."""

    frontmatter: dict[str, Any]
    body: str
    has_fence: bool
    malformed: bool


def normalize_newlines(text: str) -> str:
    """Strip a BOM and normalize CRLF/CR to LF (engine reads tolerate both)."""
    if text.startswith(_BOM):
        text = text[len(_BOM) :]
    return text.replace("\r\n", "\n").replace("\r", "\n")


def parse(text: str) -> ParsedFile:
    """Split ``text`` into frontmatter and body.

    A file with no ``---`` fence at all is an ordinary plain note (format
    spec §2): no frontmatter, no malformed flag. ``malformed`` is set only
    when a fence is present but broken — unparseable YAML (aliases that
    would expand past :data:`_MAX_ALIAS_EXPANSION` and nesting deeper than
    :data:`_MAX_DEPTH` included), a block over
    :data:`MAX_FRONTMATTER_CHARS`, a non-mapping document, or an opening
    fence that is never closed.
    """
    text = normalize_newlines(text)
    if not text.startswith(FENCE + "\n") and text.rstrip() != FENCE:
        return ParsedFile(frontmatter={}, body=text, has_fence=False, malformed=False)

    lines = text.split("\n")
    closing: int | None = None
    for number, line in enumerate(lines[1:], start=1):
        if line.strip() == FENCE:
            closing = number
            break
    if closing is None:
        return ParsedFile(frontmatter={}, body=text, has_fence=True, malformed=True)

    raw_yaml = "\n".join(lines[1:closing])
    body = "\n".join(lines[closing + 1 :])
    body = body[1:] if body.startswith("\n") else body
    if len(raw_yaml) > MAX_FRONTMATTER_CHARS:
        return ParsedFile(frontmatter={}, body=body, has_fence=True, malformed=True)
    try:
        loaded = _load_yaml(raw_yaml) if raw_yaml.strip() else {}
    except yaml.YAMLError:
        return ParsedFile(frontmatter={}, body=body, has_fence=True, malformed=True)
    if loaded is None:
        return ParsedFile(frontmatter={}, body=body, has_fence=True, malformed=False)
    if not isinstance(loaded, dict):
        return ParsedFile(frontmatter={}, body=body, has_fence=True, malformed=True)
    frontmatter = {str(key): value for key, value in loaded.items()}
    return ParsedFile(frontmatter=frontmatter, body=body, has_fence=True, malformed=False)


def _load_yaml(text: str) -> Any:
    """``yaml.safe_load``, refusing an alias bomb and deep nesting before
    any value is built."""
    loader = _DepthLimitedLoader(text)
    try:
        node = loader.get_single_node()
        if node is None:
            return None
        _check_alias_expansion(node)
        return loader.construct_document(node)
    finally:
        loader.dispose()


def _check_alias_expansion(root: yaml.Node) -> None:
    """Raise when expanding the aliases under ``root`` would add more than
    :data:`_MAX_ALIAS_EXPANSION`, nest deeper than :data:`_MAX_DEPTH`, or
    never end (an alias inside its anchor).

    The composed document is a graph in which an alias is its anchored node
    met again. Each node's expanded size and depth are computed once, without
    recursion; the expansion is the expanded document minus what it spells out.
    The check stops at the first node whose expanded size passes the limit, so
    the sizes it keeps stay small numbers however far the aliases would go.
    """
    spelled = _spelled_size(root)
    limit = spelled + _MAX_ALIAS_EXPANSION
    expanded: dict[int, int] = {}
    depths: dict[int, int] = {}
    open_nodes: set[int] = set()
    stack: list[tuple[yaml.Node, bool]] = [(root, False)]
    while stack:
        node, children_done = stack.pop()
        key = id(node)
        children = _child_nodes(node)
        if children_done:
            open_nodes.discard(key)
            size = _own_size(node)
            depth = 1
            for child in children:
                size += expanded[id(child)]
                depth = max(depth, depths[id(child)] + 1)
                # Every node is part of the document, so one node past the
                # limit puts the whole document past it.
                if size > limit:
                    raise _AliasExpansionError("YAML aliases repeat too much content")
            if depth > _MAX_DEPTH:
                raise _NestingError(f"YAML aliases nest deeper than {_MAX_DEPTH} levels")
            expanded[key] = size
            depths[key] = depth
            continue
        if key in expanded:
            continue
        if key in open_nodes:
            raise _AliasExpansionError("a YAML alias refers to a node that contains it")
        open_nodes.add(key)
        stack.append((node, True))
        stack.extend((child, False) for child in children)


def _spelled_size(root: yaml.Node) -> int:
    """The size of what the document spells out: every node counted once."""
    seen: set[int] = set()
    total = 0
    stack = [root]
    while stack:
        node = stack.pop()
        if id(node) in seen:
            continue
        seen.add(id(node))
        total += _own_size(node)
        stack.extend(_child_nodes(node))
    return total


def _child_nodes(node: yaml.Node) -> list[yaml.Node]:
    if isinstance(node, yaml.MappingNode):
        return [part for pair in node.value for part in pair]
    if isinstance(node, yaml.SequenceNode):
        return list(node.value)
    return []


def _own_size(node: yaml.Node) -> int:
    return 1 + len(node.value) if isinstance(node, yaml.ScalarNode) else 1


def ordered_keys(frontmatter: Mapping[str, Any]) -> list[str]:
    """Return ``frontmatter``'s keys in canonical write order (§2.2)."""
    known = [key for key in KEY_ORDER if key in frontmatter]
    unknown = sorted(key for key in frontmatter if key not in KEY_ORDER)
    return known + unknown


def render(frontmatter: Mapping[str, Any], body: str) -> str:
    """Render the canonical write form: ordered keys, LF, one blank line.

    Quoting is left to PyYAML, which quotes only where YAML requires it.
    Leaf collections render in flow style (``tags: [infra]``) to match the
    examples in the format spec.

    Raises :class:`UnreadableRenderError` when the rendered block would not
    read back with :func:`parse` (issue #881), so no caller writes a note
    whose frontmatter would be dropped as unreadable on its next read.
    """
    if not frontmatter:
        return _normalize_body(body)
    chunks = [_render_key(key, frontmatter[key]) for key in ordered_keys(frontmatter)]
    block = "\n".join(chunks)
    _check_readable(block)
    return f"{FENCE}\n" + block + f"\n{FENCE}\n\n" + _normalize_body(body)


def _check_readable(block: str) -> None:
    """Refuse a rendered block that :func:`parse` would call malformed."""
    if len(block) > MAX_FRONTMATTER_CHARS:
        raise UnreadableRenderError(
            f"the frontmatter would be {len(block) // 1024} KB once written, over the "
            f"{MAX_FRONTMATTER_CHARS // 1024} KB palaia reads"
        )
    try:
        _load_yaml(block)
    except yaml.YAMLError as exc:
        raise UnreadableRenderError(f"the frontmatter would not read back: {exc}") from exc


def _render_key(key: str, value: Any) -> str:
    if isinstance(value, list | dict | tuple | set):
        flow = yaml.safe_dump(
            _plain(value),
            default_flow_style=True,
            allow_unicode=True,
            sort_keys=False,
            width=1_000_000,
        ).strip()
        return f"{key}: {flow}"
    dumped = yaml.safe_dump(
        {key: value},
        sort_keys=False,
        allow_unicode=True,
        default_flow_style=False,
        width=1_000_000,
    )
    return dumped.rstrip("\n")


def _plain(value: Any) -> Any:
    """Convert tuples/sets to lists so PyYAML emits plain collections."""
    if isinstance(value, tuple | set):
        return [_plain(item) for item in value]
    if isinstance(value, list):
        return [_plain(item) for item in value]
    if isinstance(value, dict):
        return {str(key): _plain(item) for key, item in value.items()}
    return value


def _normalize_body(body: str) -> str:
    body = normalize_newlines(body).lstrip("\n")
    if not body:
        return ""
    return body if body.endswith("\n") else body + "\n"


def coerce_str(value: Any) -> str:
    """Coerce a YAML scalar to a string (§2: dates/numbers/bools arrive native)."""
    if isinstance(value, str):
        return value
    if isinstance(value, bool):
        return "true" if value else "false"
    if isinstance(value, datetime):
        return value.isoformat()
    return str(value)


def string_value(frontmatter: Mapping[str, Any], key: str) -> tuple[str | None, bool]:
    """Return ``(value, coerced)`` for a string-typed key.

    A list value coerces to its first item (warning ``title-coerced`` in
    SPEC-103's taxonomy); a comma-bearing plain string is *not* split.
    """
    if key not in frontmatter:
        return None, False
    raw = frontmatter[key]
    if isinstance(raw, list):
        if not raw:
            return None, True
        return coerce_str(raw[0]), True
    if isinstance(raw, str):
        return raw, False
    return coerce_str(raw), True


def string_list(value: Any) -> list[str]:
    """Normalize a list-or-comma-string frontmatter value to a list of strings."""
    if value is None:
        return []
    if isinstance(value, str):
        return [part.strip() for part in value.split(",") if part.strip()]
    if isinstance(value, Iterable) and not isinstance(value, bytes | Mapping):
        return [coerce_str(item) for item in value if coerce_str(item)]
    return [coerce_str(value)]


def utc_now_iso() -> str:
    """Return the current time as an ISO 8601 UTC timestamp (seconds precision)."""
    return datetime.now(tz=UTC).replace(microsecond=0).isoformat().replace("+00:00", "Z")


def is_imported(frontmatter: Mapping[str, Any]) -> bool:
    """True for a note an import brought in: it says where it is from in its
    ``import`` key, and its title is the one it has there (format spec §4.1)."""
    return isinstance(frontmatter.get("import"), Mapping)
