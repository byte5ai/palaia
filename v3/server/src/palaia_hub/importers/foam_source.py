"""Foam workspaces (#740).

Format rules, from foambubble/foam (docs/, read at 63e7835) and its
template foambubble/foam-template (f3d3abd):

- a workspace is "simply a folder containing Markdown files"; the template
  ships ``.foam/templates/`` and a ``.vscode/extensions.json`` recommending
  ``foam.foam-vscode`` — the only on-disk markers (docs/user/features/
  templates.md; template repo);
- ``[[identifier]]`` resolves "relative to the whole workspace" by any
  unique path suffix, a link starting with ``/`` or ``.`` is a path, an
  ambiguous identifier resolves alphabetically (wikilinks.md);
- Foam may append *link reference definitions* for its wikilinks, one per
  line after a blank line at the end of the file — ``[label]: url "title"``
  (``NoteLinkDefinition.format`` in packages/foam-core/src/model/note.ts;
  the docs show single quotes), optionally between ``[//begin]: # "…"`` and
  ``[//end]: # "…"`` markers (generate-link-references.ts). They exist only
  so plain Markdown renders the wikilinks; kept, every link would appear
  twice, so they are dropped;
- frontmatter ``title``, ``type``, ``tags``, ``alias`` (comma separated)
  (note-properties.md); daily notes are ``journal/YYYY-MM-DD.md``
  (daily-note-location.ts), whose date becomes the created time;
- a note's title is the frontmatter ``title``, else its first ``#``
  heading, else the file name (``titlePlugin`` in packages/foam-core/src/
  services/markdown-parser.ts).
"""

from __future__ import annotations

import re
from collections.abc import Iterator, Sequence

from .items import SourceItem
from .markdown import (
    NOT_A_NOTE_REASON,
    Doc,
    MarkdownSource,
    code_free_lines,
    in_hidden_folder,
    is_markdown,
    markdown_doc,
    read_note,
)
from .models import ImportOptions, SkippedItem

SCORE = 84

_DEFINITION_RE = re.compile(
    r"^\[(?P<label>[^\]\n]+)\]:\s+(?:<[^>\n]*>|\S+)(?:\s+(?:\"[^\"\n]*\"|'[^'\n]*'))?\s*$"
)
_MARKER_RE = re.compile(r"^\[//(?:begin|end)\]:\s+#\s+(?:\"[^\"\n]*\"|'[^'\n]*')\s*$")
_WIKI_INNER_RE = re.compile(r"\[\[([^\[\]\n]+)\]\]")


def strip_link_definitions(body: str) -> str:
    """Drop the trailing block of link reference definitions Foam generated.

    Only definitions whose label is a wikilink of the same note go (and
    the ``[//begin]``/``[//end]`` markers): a definition a user wrote for a
    Markdown reference link stays.
    """
    labels = {
        match.group(1).strip()
        for line in code_free_lines(body)
        for match in _WIKI_INNER_RE.finditer(line)
    }
    lines = body.rstrip("\n").split("\n")
    end = len(lines)
    while end > 0:
        line = lines[end - 1]
        definition = _DEFINITION_RE.match(line)
        if _MARKER_RE.match(line) or (definition and definition.group("label").strip() in labels):
            end -= 1
            continue
        break
    if end == len(lines):
        return body
    return "\n".join(lines[:end]).rstrip("\n") + "\n"


class FoamSource(MarkdownSource):
    name = "foam"
    label = "Foam workspace"
    #: A note app: the whole folder is its notes (registry: ``note_vault``).
    note_vault = True

    def wants(self, path: str) -> bool:
        return not in_hidden_folder(path)

    def detect(self, items: Sequence[SourceItem]) -> int:
        for item in items:
            if item.parts[0] == ".foam":
                return SCORE
            if item.path == ".vscode/extensions.json" and "foam.foam-vscode" in item.text:
                return SCORE
        return 0

    def collect(
        self, items: Sequence[SourceItem], options: ImportOptions
    ) -> Iterator[Doc | SkippedItem]:
        for item in items:
            if not is_markdown(item.path):
                yield SkippedItem(item.path, NOT_A_NOTE_REASON)
                continue
            parsed = read_note(item)
            if parsed.malformed:
                yield markdown_doc(item)  # reports the broken frontmatter
                continue
            yield markdown_doc(
                item,
                title_from_heading=True,
                with_inline_tags=True,
                front=parsed.frontmatter,
                body=strip_link_definitions(parsed.body),
            )


SOURCE = FoamSource()
