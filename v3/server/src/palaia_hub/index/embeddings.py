"""Chunking and local embeddings.

**Why everything here is off the write path.** SPEC-003 Q4 measured 437 ms to
embed one note against 0.6 ms to FTS-index it — a factor of ~700. Embedding
synchronously would turn a sub-10 ms note write into a half-second one, so
the write path stops at "chunks written, state pending" and a background
worker drains the backlog (see :class:`~.service.VaultIndex`). That is a
hard constraint from the spike, not a preference.

**Chunking.** Notes are split on blank lines into ~``max_chars`` windows with
a small overlap, so an observation list and the paragraph introducing it tend
to land in the same chunk. Each chunk carries a content fingerprint: on
re-index, a chunk whose fingerprint is unchanged keeps its vector, so editing
one paragraph of a long note re-embeds one chunk instead of the note.

**The model's token limit** (issue #1384). A model silently ignores whatever
exceeds its window, and how many characters fit depends on the language: the
default model reads 256 tokens, about 1400 characters of English but only
about 800 of German. Characters are all the write path can count, because the
tokenizer belongs to the model and the model loads in the background. So the
embed worker asks the loaded model (:func:`pieces_for`) and cuts a chunk that
is too long into pieces that fit, each with a vector of its own.

**Model choice** is config (:class:`EmbeddingConfig`). The default was picked
by benchmark, not by reputation — run ``python -m palaia_hub.index.bench`` to
reproduce the comparison.

**Where the model is stored** (issue #698): under the hub home, never in a
library default. Left to itself, fastembed keeps its models in
``<tempdir>/fastembed_cache`` — the tmpfs ``/tmp`` in the container, emptied
on every restart — and huggingface_hub's Xet download client writes its
staging files and logs under ``~/.cache/huggingface``, which the hardened
container mounts read-only, so the download failed there every time. See
:func:`model_cache_dir` and :func:`huggingface_home`.
"""

from __future__ import annotations

import logging
import os
import re
import threading
from collections.abc import Sequence
from dataclasses import dataclass
from pathlib import Path
from typing import Any, Protocol, runtime_checkable

from ..config import palaia_home
from .models import fingerprint

logger = logging.getLogger("palaia_hub.index.embeddings")

#: Default local model, chosen by measurement rather than reputation — the
#: SPEC-003 follow-up the spike asked for ("investigate ... a smaller/faster
#: model before committing to bge-small-en-v1.5 as *the* default").
#: :mod:`palaia_hub.index.bench` on the golden vault, 4 vCPUs, 45 chunks:
#:
#: =================================== ======== ============
#: model                               batch    ms/chunk
#: =================================== ======== ============
#: sentence-transformers/all-MiniLM-L6-v2   8    **15.6**
#: sentence-transformers/all-MiniLM-L6-v2  32      17.7
#: BAAI/bge-small-en-v1.5                   8     152.8
#: BAAI/bge-small-en-v1.5                  32     224.0
#: =================================== ======== ============
#:
#: ~10x faster at the same 384 dimensions, so the index schema is unaffected
#: by the choice and a deployment that prefers bge-small only has to set
#: ``model`` and re-embed. FTS on the same corpus: 0.013 ms/chunk — three
#: orders of magnitude cheaper, which is why embedding is async, full stop.
DEFAULT_MODEL = "sentence-transformers/all-MiniLM-L6-v2"

#: Texts per ``embed()`` call, and chunks claimed per worker transaction. 8 was
#: the measured optimum on 4 vCPUs (above); bigger batches lost ~12% there,
#: probably to thread oversubscription, so re-run the benchmark before raising
#: it on very different hardware.
DEFAULT_BATCH_SIZE = 8

#: Chunk sizing, in characters: how much of a note is one unit of incremental
#: re-indexing. This is not the model's limit. The worker cuts a chunk that
#: exceeds that into pieces (see :func:`pieces_for`).
DEFAULT_MAX_CHARS = 1200
DEFAULT_OVERLAP_CHARS = 120

#: The cosine similarity from which a note counts as close in meaning to a
#: search (issue #1367). A nearest-neighbour search always returns something,
#: so without a limit every word "finds" the whole memory.
#:
#: Measured with :data:`DEFAULT_MODEL` on 24 short everyday notes per
#: language, about 40 searches each that a note answers in other words, and
#: 20 words that no note is about. "Kept" counts the right notes among the
#: first five hits, "empty" the unrelated words that find nothing. The notes
#: of the golden vaults were mixed in:
#:
#: ===== ============= ============= ============= =============
#: limit German kept   German empty  English kept  English empty
#: ===== ============= ============= ============= =============
#: 0.20  24 of 24      20 %          35 of 37      40 %
#: 0.25  22 of 24      35 %          33 of 37      70 %
#: 0.30  20 of 24      70 %          28 of 37      95 %
#: 0.35  15 of 24      85 %          23 of 37      100 %
#: ===== ============= ============= ============= =============
#:
#: The number belongs to the model. Another model needs its own measurement.
DEFAULT_MIN_SIMILARITY = 0.30

#: Where the downloaded embedding models live by default, relative to the hub
#: home: fastembed's model files, and huggingface_hub's own folder
#: (``HF_HOME``). Both are rebuildable — a missing cache downloads again on
#: first use — so backups leave them out (:mod:`palaia_hub.backup`).
FASTEMBED_CACHE_RELATIVE_PATH = "models/fastembed"
HF_HOME_RELATIVE_PATH = "models/huggingface"

#: The variables an operator can set to put the caches somewhere else. Both
#: are the libraries' own: fastembed reads ``FASTEMBED_CACHE_PATH`` when no
#: cache folder is passed to it, and huggingface_hub and its Xet client read
#: ``HF_HOME``.
FASTEMBED_CACHE_ENV = "FASTEMBED_CACHE_PATH"
HF_HOME_ENV = "HF_HOME"

_HF_HOME_LOCK = threading.Lock()


def model_cache_dir(home: Path | None = None) -> Path:
    """The folder fastembed keeps its models in.

    ``FASTEMBED_CACHE_PATH`` when the operator set it, otherwise
    ``<hub home>/models/fastembed``. palaia always passes this folder to
    fastembed explicitly, because fastembed's own default is a folder in the
    system temp directory, which does not survive a restart.
    """
    override = os.environ.get(FASTEMBED_CACHE_ENV)
    if override:
        return Path(override).expanduser()
    return (home or palaia_home()) / FASTEMBED_CACHE_RELATIVE_PATH


def huggingface_home(home: Path | None = None) -> Path:
    """The folder huggingface_hub and its Xet client write to.

    ``HF_HOME`` when the operator set it, otherwise
    ``<hub home>/models/huggingface``. A model download writes there even
    though the model files themselves go to :func:`model_cache_dir`: the Xet
    client keeps its staging files and logs in ``HF_HOME/xet``. Its default,
    ``~/.cache/huggingface``, is read-only in the hardened container.
    """
    override = os.environ.get(HF_HOME_ENV)
    if override:
        return Path(override).expanduser()
    return (home or palaia_home()) / HF_HOME_RELATIVE_PATH


def _point_huggingface_at(path: Path) -> None:
    """Set ``HF_HOME`` for this process unless the operator already did.

    huggingface_hub takes no folder for this as an argument: it reads
    ``HF_HOME`` once, when it is first imported, and the Xet client reads it
    when it starts its first download. So this has to run before fastembed
    (which imports huggingface_hub) is imported, and it changes the process
    environment. The hub imports neither anywhere else.

    Two consequences of changing the environment: every child process the
    hub starts afterwards (hooks, automation runs, git) inherits this
    ``HF_HOME``, and because huggingface_hub and its Xet client rank
    ``HF_HOME`` above ``XDG_CACHE_HOME``, an operator's ``XDG_CACHE_HOME``
    no longer decides where their files go. An operator who wants another
    folder sets ``HF_HOME`` itself.
    """
    with _HF_HOME_LOCK:
        if not os.environ.get(HF_HOME_ENV):
            os.environ[HF_HOME_ENV] = str(path)


@dataclass(frozen=True, slots=True)
class EmbeddingConfig:
    """How this index embeds — or that it does not."""

    enabled: bool = True
    model: str = DEFAULT_MODEL
    batch_size: int = DEFAULT_BATCH_SIZE
    max_chars: int = DEFAULT_MAX_CHARS
    overlap_chars: int = DEFAULT_OVERLAP_CHARS
    min_similarity: float = DEFAULT_MIN_SIMILARITY
    threads: int | None = None


@dataclass(frozen=True, slots=True)
class Chunk:
    """One embedding unit of a note."""

    seq: int
    text: str
    fingerprint: str


class Embedder(Protocol):
    """Minimal embedding interface — a list of texts in, vectors out.

    A protocol rather than a class so tests can substitute a deterministic
    stub (embedding a real model in a unit test would dominate its runtime)
    and so a future remote embedder is a drop-in.
    """

    @property
    def dim(self) -> int:
        """Vector dimension."""
        ...

    @property
    def name(self) -> str:
        """Model identifier, stored in the index's ``meta`` table."""
        ...

    def embed(self, texts: Sequence[str]) -> list[list[float]]:
        """Embed ``texts``, returning one vector per input, in order."""
        ...


@runtime_checkable
class WindowedEmbedder(Protocol):
    """An embedder that reads only so much of a text and can cut it to size."""

    def split(self, text: str) -> list[str]:
        """``text`` in pieces that each fit the model's window, in order."""
        ...


def pieces_for(embedder: Embedder, text: str) -> list[str]:
    """``text`` as the pieces ``embedder`` can read whole (never empty).

    An embedder without a window of its own gets the text as it is.
    """
    if not isinstance(embedder, WindowedEmbedder):
        return [text]
    return embedder.split(text) or [text]


#: Where a piece may end, best first: a paragraph, a line, a sentence, a word.
_PIECE_BREAKS = tuple(
    re.compile(p) for p in (r"\n\s*\n", r"\n", r"(?<=[.!?…])\s+|(?<=[。！？])", r"\s+")
)


def _last_break(text: str, end: int) -> int:
    """The best place to cut ``text`` at or before ``end``.

    The first kind of break that occurs in the second half wins, so no piece
    is needlessly short; without any, the cut is at ``end``.
    """
    for pattern in _PIECE_BREAKS:
        cuts = [m.end() for m in pattern.finditer(text, 0, end) if m.end() > end // 2]
        if cuts:
            return cuts[-1]
    return end


def split_to_window(text: str, tokenizer: Any, max_tokens: int) -> list[str]:
    """Cut ``text`` into pieces of at most ``max_tokens`` tokens.

    ``tokenizer`` is a ``tokenizers.Tokenizer`` that neither truncates nor
    pads. ``max_tokens`` includes the special tokens it adds.
    """
    pieces: list[str] = []
    rest = text.strip()
    while rest:
        encoded = tokenizer.encode(rest)
        if len(encoded.ids) <= max_tokens:
            pieces.append(rest)
            break
        # Special tokens have the empty span (0, 0); the others name the
        # characters they stand for.
        ends = [end for start, end in encoded.offsets if end > start]
        budget = max(1, max_tokens - (len(encoded.ids) - len(ends)))
        head = rest[: _last_break(rest, ends[min(budget, len(ends)) - 1])]
        # A cut inside a word can tokenize into more pieces than the word did.
        while len(head) > 1 and len(tokenizer.encode(head).ids) > max_tokens:
            head = head[: max(1, len(head) * 9 // 10)]
        if head.strip():
            pieces.append(head.strip())
        rest = rest[len(head) :].strip()
    return pieces


def align_truncation_with_fixed_padding(tokenizer: Any) -> int | None:
    """Truncate to the fixed padding length when the tokenizer pads to one.

    A ``tokenizers.Tokenizer`` that pads every sequence to a fixed length
    but truncates only at a longer one produces sequences of different
    lengths, and fastembed's ``np.array([e.ids for e in encoded])`` then
    fails with "inhomogeneous shape" for any batch that mixes short and long
    texts. Nothing gets embedded.

    fastembed takes the truncation length from ``tokenizer_config.json``
    (``min(model_max_length, max_length)``) but keeps whatever padding
    ``tokenizer.json`` declares. The 2026-09-27 revision of
    ``qdrant/all-MiniLM-L6-v2-onnx`` (palaia's default model) dropped
    ``max_length: 128`` from its tokenizer config and kept fixed padding at
    128, so truncation moved to 256. Every hub that downloaded the model
    from then on could not embed.

    Truncating at the padding length is what the model did before that
    revision, so new vectors match the ones existing indexes already hold.
    Returns the new truncation length, or ``None`` when nothing had to
    change.
    """
    padding = getattr(tokenizer, "padding", None)
    truncation = getattr(tokenizer, "truncation", None)
    if not isinstance(padding, dict):
        return None
    # The Python binding reports a fixed length as ``length`` (``None`` for
    # dynamic padding); ``tokenizer.json`` spells it ``strategy: {Fixed: n}``.
    fixed = padding.get("length")
    strategy = padding.get("strategy")
    if fixed is None and isinstance(strategy, dict):
        fixed = strategy.get("Fixed")
    if not isinstance(fixed, int) or fixed <= 0:
        return None
    current = truncation.get("max_length") if isinstance(truncation, dict) else None
    if isinstance(current, int) and current <= fixed:
        return None
    tokenizer.enable_truncation(max_length=fixed)
    return fixed


class FastEmbedEmbedder:
    """:class:`Embedder` backed by fastembed's local ONNX models.

    Construction loads the model (and downloads it on first use), which the
    spike measured at ~0.6 s warm — so it happens on the background worker's
    first batch, never on a query or a write.
    """

    def __init__(self, config: EmbeddingConfig | None = None) -> None:
        self._config = config or EmbeddingConfig()
        home = palaia_home()
        cache_dir = model_cache_dir(home)
        _point_huggingface_at(huggingface_home(home))
        try:
            from fastembed import TextEmbedding
        except ImportError as exc:  # pragma: no cover - optional extra
            raise EmbedderUnavailableError(
                f"fastembed is not installed ({exc}). Fix: install the "
                f"'embeddings' extra (uv sync installs it for this workspace), "
                f"or run with embeddings disabled — search degrades to FTS."
            ) from exc
        kwargs: dict[str, object] = {
            "model_name": self._config.model,
            "cache_dir": str(cache_dir),
        }
        if self._config.threads is not None:
            kwargs["threads"] = self._config.threads
        logger.info(
            "loading embedding model %s from %s (downloaded there on first use)",
            self._config.model,
            cache_dir,
        )
        try:
            self._model = TextEmbedding(**kwargs)  # type: ignore[arg-type]
        except Exception as exc:  # noqa: BLE001 - fastembed raises broadly
            raise EmbedderUnavailableError(
                f"could not load embedding model {self._config.model!r} "
                f"(cache {cache_dir}): {exc}. "
                f"Fix: check the model name, or the network and that the "
                f"cache folder is writable for its first download. Search "
                f"stays available as FTS-only."
            ) from exc
        tokenizer = getattr(getattr(self._model, "model", None), "tokenizer", None)
        if tokenizer is not None:
            aligned = align_truncation_with_fixed_padding(tokenizer)
            if aligned is not None:
                logger.info(
                    "embedding model %s pads to %d tokens but truncated later; "
                    "truncating at %d so every batch has one shape",
                    self._config.model,
                    aligned,
                    aligned,
                )
        self._window, self._counter = _window_of(tokenizer)
        self._dim = len(self.embed(["dimension probe"])[0])

    @property
    def dim(self) -> int:
        return self._dim

    @property
    def name(self) -> str:
        return self._config.model

    def split(self, text: str) -> list[str]:
        if self._window is None:
            return [text]
        return split_to_window(text, self._counter, self._window)

    def embed(self, texts: Sequence[str]) -> list[list[float]]:
        if not texts:
            return []
        vectors = self._model.embed(list(texts), batch_size=self._config.batch_size)
        return [[float(value) for value in vector] for vector in vectors]


def _window_of(tokenizer: Any) -> tuple[int | None, Any]:
    """The token limit ``tokenizer`` truncates at, and a copy that counts freely.

    The limit comes from the loaded model, so it follows the model in use and
    its revision. ``(None, None)`` when the tokenizer truncates nowhere.
    """
    truncation = getattr(tokenizer, "truncation", None)
    limit = truncation.get("max_length") if isinstance(truncation, dict) else None
    if not isinstance(limit, int) or limit <= 0 or not hasattr(tokenizer, "to_str"):
        return None, None
    counter = type(tokenizer).from_str(tokenizer.to_str())
    counter.no_truncation()
    counter.no_padding()
    return limit, counter


class EmbedderUnavailableError(RuntimeError):
    """No embedder could be built — the index runs FTS-only and says so."""


def build_embedder(config: EmbeddingConfig) -> Embedder:
    """Construct the configured embedder (currently: fastembed only)."""
    return FastEmbedEmbedder(config)


# --------------------------------------------------------------------- chunking


def embeddable_text(title: str, body: str, observations: Sequence[str]) -> str:
    """The text an embedding sees for one note.

    Title first (it is the strongest short signal), then the body, then the
    observation lines — which the spike's ``entity_text`` did too, and which
    matters because an observation's fact is often nowhere else in the prose.
    """
    parts = [title.strip(), body.strip()]
    parts.extend(text.strip() for text in observations)
    return "\n".join(part for part in parts if part)


def chunk_text(
    text: str, *, max_chars: int = DEFAULT_MAX_CHARS, overlap_chars: int = DEFAULT_OVERLAP_CHARS
) -> list[Chunk]:
    """Split ``text`` into chunks, preferring paragraph boundaries.

    Paragraphs are packed greedily into ``max_chars`` windows. ``overlap_chars``
    applies only where a *single* paragraph exceeds the window and has to be
    hard-split mid-text: there the next piece repeats the tail of the previous
    one, so a phrase straddling the cut survives in at least one chunk.
    """
    normalized = text.strip()
    if not normalized:
        return []
    if len(normalized) <= max_chars:
        return [Chunk(0, normalized, fingerprint(normalized))]

    step = max(1, max_chars - max(0, overlap_chars))
    units: list[str] = []
    for raw in normalized.split("\n\n"):
        para = raw.strip()
        while len(para) > max_chars:
            units.append(para[:max_chars])
            para = para[step:].strip()
        if para:
            units.append(para)

    windows: list[str] = []
    current = ""
    for unit in units:
        candidate = f"{current}\n\n{unit}" if current else unit
        if len(candidate) <= max_chars:
            current = candidate
            continue
        if current:
            windows.append(current)
        current = unit
    if current:
        windows.append(current)

    return [Chunk(seq, window, fingerprint(window)) for seq, window in enumerate(windows)]


__all__ = [
    "DEFAULT_BATCH_SIZE",
    "DEFAULT_MAX_CHARS",
    "DEFAULT_MIN_SIMILARITY",
    "DEFAULT_MODEL",
    "DEFAULT_OVERLAP_CHARS",
    "FASTEMBED_CACHE_ENV",
    "FASTEMBED_CACHE_RELATIVE_PATH",
    "HF_HOME_ENV",
    "HF_HOME_RELATIVE_PATH",
    "Chunk",
    "EmbedderUnavailableError",
    "EmbeddingConfig",
    "Embedder",
    "FastEmbedEmbedder",
    "WindowedEmbedder",
    "build_embedder",
    "chunk_text",
    "embeddable_text",
    "huggingface_home",
    "model_cache_dir",
    "pieces_for",
    "split_to_window",
]
