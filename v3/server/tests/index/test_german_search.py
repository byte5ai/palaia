"""Text search in German: "ß", the beginning of words, and what comes first.

Issues #1380 and #1367. No vectors here; what the search by meaning adds is in
``test_meaning_limit.py``.
"""

from __future__ import annotations

from pathlib import Path
from typing import Any

import pytest

pytestmark = pytest.mark.anyio

NOTES = {
    "Post": "Das Bußgeld kam per Post.",
    "Weg": "Die Straße ist gesperrt, bitte die Umleitung nehmen.",
    "Adresse": "Neue Anschrift: Lange Strasse 4.",
    "Umbau": "Der Küchenumbau beginnt im März.",
    "Dach": "Die Solaranlage liefert Strom.",
    "Technik": "Mehr über Solar steht im Ordner, dazu die Unterlagen.",
    "Wasser": "Die Anlage im Garten braucht einen Filter.",
}


@pytest.fixture
async def german(tmp_path: Path, open_index: Any) -> Any:
    root = tmp_path / "notizen"
    root.mkdir()
    for title, body in NOTES.items():
        (root / f"{title.lower()}.md").write_text(
            f"---\ntitle: {title}\npermalink: {title.lower()}\n---\n\n{body}\n", encoding="utf-8"
        )
    _, index = await open_index(root, "notizen")
    return index


async def _found(index: Any, query: str) -> list[str]:
    return [hit.permalink for hit in (await index.search(query, mode="fts")).hits]


@pytest.mark.parametrize("query", ["Bußgeld", "bussgeld", "BUSSGELD", "BUẞGELD"])
async def test_sharp_s_is_found_in_either_spelling(german: Any, query: str) -> None:
    assert await _found(german, query) == ["post"]


@pytest.mark.parametrize("query", ["Straße", "Strasse"])
async def test_both_spellings_find_each_other(german: Any, query: str) -> None:
    assert set(await _found(german, query)) == {"weg", "adresse"}


@pytest.mark.parametrize("query", ["Bußgeld", "Bussgeld"])
async def test_the_snippet_keeps_the_text_as_written(german: Any, query: str) -> None:
    (hit,) = (await german.search(query, mode="fts")).hits
    assert "Bußgeld" in hit.snippet


async def test_a_word_finds_longer_words_that_begin_with_it(german: Any) -> None:
    assert await _found(german, "Küchen") == ["umbau"]
    assert await _found(german, "Kü") == ["umbau"]


async def test_the_very_word_comes_before_longer_ones(german: Any) -> None:
    assert await _found(german, "Solar") == ["technik", "dach"]


async def test_a_short_word_in_a_sentence_matches_only_itself(german: Any) -> None:
    """ "an" is not the beginning of "Anlage" or "Anschrift" here."""
    assert await _found(german, "an Umbau") == ["umbau"]


async def test_editing_a_note_updates_its_folded_words(german: Any) -> None:
    engine = german._engine
    note = await engine.read_note("post")
    await engine.edit_note("post", body="Die Gießkanne ist da.\n", expected_checksum=note.checksum)
    assert await _found(german, "Bussgeld") == []
    assert await _found(german, "Giesskanne") == ["post"]
