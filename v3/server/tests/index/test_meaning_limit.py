"""What the search by meaning may add to a result, and what it may not.

Issue #1367: the nearest note is not necessarily a near one.
"""

from __future__ import annotations

from collections.abc import Sequence
from pathlib import Path
from typing import Any

import pytest

from palaia_hub.gateway.wiring import EngineVaultService
from palaia_hub.index import EmbeddingConfig

pytestmark = pytest.mark.anyio

#: Direction per word: the similarity of two texts is known in advance.
_DIRECTIONS = {"küche": (1.0, 0.0), "herd": (0.8, 0.6), "vulkan": (-1.0, 0.0)}


class _Directions:
    """Texts point where their first known word says, others straight up."""

    name = "stub/directions"
    dim = 2

    def embed(self, texts: Sequence[str]) -> list[list[float]]:
        return [
            list(next((v for k, v in _DIRECTIONS.items() if k in t.casefold()), (0.0, 1.0)))
            for t in texts
        ]


@pytest.fixture
async def service(tmp_path: Path, open_index: Any) -> EngineVaultService:
    root = tmp_path / "haus"
    root.mkdir()
    for name, body in {
        "umbau": "Der Küchenumbau beginnt.",
        "kochen": "Ein neuer Herd kommt.",
        "garten": "Tomaten pflanzen.",
    }.items():
        (root / f"{name}.md").write_text(
            f"---\ntitle: {name}\npermalink: {name}\n---\n\n{body}\n", encoding="utf-8"
        )
    engine, index = await open_index(
        root, "haus", embedding=EmbeddingConfig(enabled=True), embedder=_Directions()
    )
    await index.drain_embeddings()
    return EngineVaultService(engine, index)


async def test_a_word_that_is_nowhere_finds_nothing(service: EngineVaultService) -> None:
    response = await service.search("Vulkan", limit=50)
    assert response.hits == []
    # The search by meaning ran and answered. That is no fallback.
    assert response.effective_mode == "hybrid"
    assert not response.degraded


async def test_only_close_notes_join_and_say_so(service: EngineVaultService) -> None:
    hits = (await service.search("Küche", limit=50)).hits
    assert [(hit.permalink, hit.matched) for hit in hits] == [
        ("umbau", ["text", "meaning"]),
        ("kochen", ["meaning"]),
    ]


async def test_recall_keeps_the_far_ones(service: EngineVaultService) -> None:
    """The limit costs some right answers, so recall ranks without it."""
    recalled = await service.recall(query="Küche", limit=10)
    assert {entry.permalink for entry in recalled.entries} >= {"umbau", "kochen", "garten"}
    assert recalled.entries[0].permalink == "umbau"
