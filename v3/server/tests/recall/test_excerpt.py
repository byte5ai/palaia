"""``recall`` stays within its budget by quoting the best passages (#1379)."""

from __future__ import annotations

from pathlib import Path

import pytest
from recall_helpers import open_vault

from palaia_hub.recall import RecallService, recall_text
from palaia_hub.recall.budget import DEFAULT_MAX_TOKENS, estimate_tokens
from palaia_hub.recall.excerpt import GAP, excerpt, share_budget
from palaia_hub.recall.service import MAX_RECALL_LIMIT

_FILLER = "Nothing about it here, only words that fill the page. " * 6


def test_a_small_note_leaves_its_room_to_the_long_ones() -> None:
    assert share_budget([100, 5000, 5000], 3100) == [100, 1500, 1500]
    assert share_budget([10, 20], 1000) == [10, 20]
    assert share_budget([], 1000) == []


def test_a_note_that_fits_is_quoted_whole() -> None:
    assert excerpt("One.\n\nTwo.\n", words="two", limit=100) == ("One.\n\nTwo.", False)


def test_the_passage_about_the_question_survives_in_its_place() -> None:
    body = "\n\n".join(
        ["What this is.", _FILLER, "The Gießkanne is in the shed.", _FILLER, _FILLER]
    )
    text, shortened = excerpt(body, words="where is the Gießkanne", limit=120)
    assert shortened
    assert text == f"What this is.\n\n{GAP}\n\nThe Gießkanne is in the shed.\n\n{GAP}"


def test_a_heading_stays_with_its_text_and_a_code_block_in_one_piece() -> None:
    code = "```sh\nmake one\n\nmake two\n```"
    body = "\n\n".join(["Intro.", _FILLER, "## Release", code, _FILLER])
    text, _ = excerpt(body, words="release", limit=120)
    assert f"## Release\n\n{code}" in text


def test_one_oversized_paragraph_is_cut_between_words() -> None:
    text, shortened = excerpt("alpha beta gamma " * 100, words="", limit=50)
    assert shortened and len(text) <= 50
    assert text.endswith(f" {GAP}")
    assert text.removesuffix(f" {GAP}").split()[-1] in {"alpha", "beta", "gamma"}


@pytest.mark.parametrize("limit", [40, 200, 700, 1500])
def test_an_excerpt_never_exceeds_its_limit(limit: int) -> None:
    body = "\n\n".join(f"Part {i}. {_FILLER}" for i in range(20))
    assert len(excerpt(body, words="part", limit=limit)[0]) <= limit


@pytest.mark.anyio
async def test_long_notes_stay_within_the_budget_and_name_the_way_to_the_rest(
    tmp_path: Path,
) -> None:
    root = tmp_path / "long"
    root.mkdir()
    engine, index = await open_vault(root, "work")
    try:
        for n in range(25):
            parts = [f"Garden note {n}.", *[_FILLER] * 40, f"The spade number {n} hangs left."]
            await engine.write_note(f"garden/n{n}.md", body="\n\n".join(parts), title=f"Garden {n}")
        await index.reindex()
        service = RecallService(index, vault="work", track_access=False)
        result = await service.recall(query="garden spade", limit=5000)
        assert len(result.entries) == MAX_RECALL_LIMIT
        assert all(entry.shortened for entry in result.entries)
        bodies = sum(estimate_tokens(entry.body) for entry in result.entries)
        assert bodies <= DEFAULT_MAX_TOKENS + len(result.entries)
        five = await service.recall(query="garden spade", limit=5)
        assert all("The spade number" in entry.body for entry in five.entries)
        text = recall_text(five, read_tool="work_memory_read")
        assert text.count("[shortened: work_memory_read with ") == 5
    finally:
        await index.close()
        await engine.close()
