"""The embedding model is stored under the hub home (issue #698).

fastembed keeps its models in the system temp folder unless it is given one,
and huggingface_hub's Xet download client writes under
``~/.cache/huggingface``. In the hardened container the first is a tmpfs,
emptied on every restart, and the second is read-only, so semantic search
never worked there. These tests pin what :class:`FastEmbedEmbedder` hands
to fastembed and huggingface_hub, without downloading a model: fastembed's
``TextEmbedding`` is replaced by a stand-in that records its arguments and
the ``HF_HOME`` it would have seen.
"""

from __future__ import annotations

from pathlib import Path
from typing import Any

import pytest

fastembed = pytest.importorskip("fastembed", reason="the embeddings extra is not installed")

from palaia_hub.index.embeddings import (  # noqa: E402
    EmbeddingConfig,
    FastEmbedEmbedder,
    huggingface_home,
    model_cache_dir,
)


class _RecordingTextEmbedding:
    """Takes ``TextEmbedding``'s place; remembers how it was built."""

    calls: list[dict[str, Any]] = []

    def __init__(self, **kwargs: Any) -> None:
        import os

        type(self).calls.append({"kwargs": kwargs, "hf_home": os.environ.get("HF_HOME")})

    def embed(self, texts: list[str], batch_size: int = 8) -> list[list[float]]:
        return [[0.0, 1.0, 0.0] for _ in texts]


@pytest.fixture
def recorder(monkeypatch: pytest.MonkeyPatch) -> type[_RecordingTextEmbedding]:
    _RecordingTextEmbedding.calls = []
    monkeypatch.setattr(fastembed, "TextEmbedding", _RecordingTextEmbedding)
    return _RecordingTextEmbedding


@pytest.fixture
def hub_home(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> Path:
    """A hub home with no cache variable set by an operator. ``HF_HOME`` is
    removed through monkeypatch, so whatever the embedder sets is undone
    after the test."""
    home = tmp_path / "home"
    monkeypatch.setenv("PALAIA_HOME", str(home))
    monkeypatch.delenv("FASTEMBED_CACHE_PATH", raising=False)
    monkeypatch.delenv("HF_HOME", raising=False)
    return home


def test_the_model_and_the_hugging_face_folder_go_under_the_hub_home(
    hub_home: Path, recorder: type[_RecordingTextEmbedding]
) -> None:
    FastEmbedEmbedder(EmbeddingConfig())

    [call] = recorder.calls
    assert call["kwargs"]["cache_dir"] == str(hub_home / "models" / "fastembed")
    assert call["hf_home"] == str(hub_home / "models" / "huggingface")
    assert model_cache_dir() == hub_home / "models" / "fastembed"
    assert huggingface_home() == hub_home / "models" / "huggingface"


def test_an_operators_fastembed_cache_path_is_kept(
    hub_home: Path,
    recorder: type[_RecordingTextEmbedding],
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    chosen = tmp_path / "operator-models"
    monkeypatch.setenv("FASTEMBED_CACHE_PATH", str(chosen))

    FastEmbedEmbedder(EmbeddingConfig())

    [call] = recorder.calls
    assert call["kwargs"]["cache_dir"] == str(chosen)
    assert call["hf_home"] == str(hub_home / "models" / "huggingface")


def test_an_operators_hf_home_is_kept(
    hub_home: Path,
    recorder: type[_RecordingTextEmbedding],
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    chosen = tmp_path / "operator-hf"
    monkeypatch.setenv("HF_HOME", str(chosen))

    FastEmbedEmbedder(EmbeddingConfig())

    [call] = recorder.calls
    assert call["hf_home"] == str(chosen)
    assert call["kwargs"]["cache_dir"] == str(hub_home / "models" / "fastembed")


def test_the_suite_keeps_downloaded_models_out_of_the_real_hub_home(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """A real embedder built by any test downloads into a test folder.

    ``tests/conftest.py`` sets both cache variables for the session. Without
    it, a test that builds a real embedder with no ``PALAIA_HOME`` of its own
    would put the model into the developer's real hub home.
    """
    monkeypatch.delenv("PALAIA_HOME", raising=False)
    from palaia_hub.config import palaia_home

    real_home = palaia_home()
    hf_default = Path.home() / ".cache" / "huggingface"
    for folder in (model_cache_dir(), huggingface_home()):
        assert not folder.is_relative_to(real_home), folder
        assert not folder.is_relative_to(hf_default), folder
