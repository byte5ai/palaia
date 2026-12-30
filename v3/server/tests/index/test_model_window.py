"""A passage is never longer than what the model reads (issue #1384)."""

from __future__ import annotations

from pathlib import Path
from typing import Any

import pytest
from stub_embedder import StubEmbedder

from palaia_hub.index import EmbeddingConfig
from palaia_hub.index.embeddings import split_to_window

pytestmark = pytest.mark.anyio


class _ShortSighted(StubEmbedder):
    """Reads twenty words and cuts longer texts."""

    WINDOW = 20

    def split(self, text: str) -> list[str]:
        words = text.split()
        return [
            " ".join(words[start : start + self.WINDOW])
            for start in range(0, len(words), self.WINDOW)
        ]


def _states(index: Any) -> list[str]:
    with index.db.lock:
        rows = index.db.conn.execute(
            "SELECT c.state FROM chunks c JOIN notes n ON n.id = c.note_id WHERE n.path = 'long.md'"
        ).fetchall()
    return [str(row["state"]) for row in rows]


def _tokenizer() -> Any:
    tokenizers = pytest.importorskip("tokenizers", reason="the embeddings extra is not installed")
    # One token per letter: a long word is many tokens, as in German.
    tok = tokenizers.Tokenizer(tokenizers.models.WordLevel({"[UNK]": 0}, unk_token="[UNK]"))
    tok.pre_tokenizer = tokenizers.pre_tokenizers.Split(tokenizers.Regex("."), "isolated")
    return tok


def test_pieces_fit_and_lose_nothing() -> None:
    tok = _tokenizer()
    text = "Erster Satz über den Umbau. Zweiter Satz.\n\nEin neuer Absatz mit 3.000 Euro darin."
    pieces = split_to_window(text, tok, 30)
    assert all(len(tok.encode(piece).ids) <= 30 for piece in pieces)
    assert "".join("".join(pieces).split()) == "".join(text.split())
    # Cut after a sentence or a word, never inside one or inside a number.
    assert pieces[0] == "Erster Satz über den Umbau."
    assert set(" ".join(pieces).split()) == set(text.split())


def test_a_word_longer_than_the_window_is_cut() -> None:
    assert split_to_window("x" * 25, _tokenizer(), 10) == ["x" * 10, "x" * 10, "x" * 5]


async def test_the_end_of_a_long_passage_has_a_vector_of_its_own(
    tmp_path: Path, open_index: Any
) -> None:
    root = tmp_path / "notes"
    root.mkdir()
    filler = " ".join(f"wort{n}" for n in range(45))
    (root / "long.md").write_text(f"---\ntitle: Lang\n---\n\n{filler} Schlussgedanke\n")
    embedder = _ShortSighted()
    engine, index = await open_index(
        root, "notes", embedding=EmbeddingConfig(enabled=True, batch_size=2), embedder=embedder
    )
    await index.drain_embeddings()

    assert embedder.embedded
    assert all(len(text.split()) <= embedder.WINDOW for text in embedder.embedded)
    assert any("Schlussgedanke" in text for text in embedder.embedded)
    assert _states(index) == ["ready"] * 3

    # An unchanged passage keeps the vectors of all its pieces …
    note = await engine.read_note("long")
    embedded = len(embedder.embedded)
    await engine.edit_note("long", frontmatter={"tags": ["neu"]}, expected_checksum=note.checksum)
    assert await index.drain_embeddings() == 0
    assert len(embedder.embedded) == embedded
    # … and a changed one leaves none of the old ones behind.
    note = await engine.read_note("long")
    await engine.edit_note("long", body="Kurz.\n", expected_checksum=note.checksum)
    await index.drain_embeddings()
    assert _states(index) == ["ready"]
    with index.db.lock:
        vectors = index.db.conn.execute("SELECT COUNT(*) FROM vec_chunks").fetchone()[0]
    assert vectors == index.status().embeds.ready
