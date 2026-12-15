"""Issue #881: a valid note never becomes unreadable through a write.

A double-quoted frontmatter value full of apostrophes is within the size
palaia reads, but its canonical write form quotes it with single quotes and
doubles every apostrophe. Written, the block passed the size limit: the next
read dropped the frontmatter as unreadable and every later edit was refused.
The engine now checks the rendered block before it writes and leaves the
note as it was.
"""

from __future__ import annotations

import pytest
from vault_helpers import EngineFactory, write_raw

from palaia_hub.vault import MalformedFrontmatterError
from palaia_hub.vault import frontmatter as fm

pytestmark = pytest.mark.anyio

QUOTES = "'" * 140_000
RAW = f'---\ntitle: Quotes\npermalink: notes/quotes\nnote: "{QUOTES}"\n---\n\nbody\n'


def test_render_refuses_a_block_that_would_not_read_back() -> None:
    parsed = fm.parse(RAW)
    assert parsed.malformed is False
    assert parsed.frontmatter["note"] == QUOTES
    with pytest.raises(fm.UnreadableRenderError, match="KB"):
        fm.render(parsed.frontmatter, parsed.body)


def test_render_refuses_nesting_deeper_than_palaia_reads() -> None:
    value: object = "x"
    for _ in range(80):
        value = [value]
    with pytest.raises(fm.UnreadableRenderError, match="read back"):
        fm.render({"title": "Deep", "deep": value}, "body")


async def test_an_edit_that_would_make_the_note_unreadable_is_refused(
    make_engine: EngineFactory,
) -> None:
    engine = await make_engine("work")
    path = write_raw(engine, "notes/quotes.md", RAW)
    await engine.refresh()
    note = await engine.read_note("notes/quotes")
    assert not note.malformed_frontmatter

    with pytest.raises(MalformedFrontmatterError, match="Fix:"):
        await engine.edit_note("notes/quotes", body="new body\n", expected_checksum=note.checksum)
    assert path.read_text(encoding="utf-8") == RAW
