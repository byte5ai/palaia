"""Shared test fixtures across the whole suite."""

from __future__ import annotations

import shutil
import tempfile
from collections.abc import Iterator
from pathlib import Path

import pytest
from claude_sandbox import ClaudeSandbox, sandbox_or_skip
from framework_caches import release_framework_caches
from webhook_receiver import LocalReceiver

#: The embedding-model folders the suite points the hub at, and the
#: monkeypatch that undoes it when the session ends.
_MODEL_ENV_KEY = pytest.StashKey[pytest.MonkeyPatch]()
_MODEL_TEMP_KEY = pytest.StashKey[Path]()


def pytest_configure(config: pytest.Config) -> None:
    """Keep downloaded embedding models out of the developer's real hub home.

    A real ``FastEmbedEmbedder`` stores its model under the hub home and points
    ``HF_HOME`` there (issue #698). A test that builds one without its own
    ``PALAIA_HOME`` (``test_hybrid_relevance``, or any in-process hub with
    embeddings on) would otherwise download about 90 MB into the home of the
    developer's local hub. So the whole session gets its own model folders,
    set here rather than in a fixture because huggingface_hub reads
    ``HF_HOME`` when it is imported, which can happen at collection time.

    The folders sit in pytest's cache directory, so a later run reuses the
    download; with the cache plugin disabled they are a temporary folder
    removed at the end of the session. Subprocesses the tests start inherit
    the same variables. Tests that check the hub's own defaults remove them
    with ``monkeypatch.delenv``.
    """
    cache = getattr(config, "cache", None)
    if cache is not None:
        root = Path(cache.mkdir("palaia-embedding-models"))
    else:
        root = Path(tempfile.mkdtemp(prefix="palaia-test-models-"))
        config.stash[_MODEL_TEMP_KEY] = root
    patch = pytest.MonkeyPatch()
    patch.setenv("FASTEMBED_CACHE_PATH", str(root / "fastembed"))
    patch.setenv("HF_HOME", str(root / "huggingface"))
    config.stash[_MODEL_ENV_KEY] = patch


def pytest_unconfigure(config: pytest.Config) -> None:
    patch = config.stash.get(_MODEL_ENV_KEY, None)
    if patch is not None:
        patch.undo()
    temp = config.stash.get(_MODEL_TEMP_KEY, None)
    if temp is not None:
        shutil.rmtree(temp, ignore_errors=True)


@pytest.fixture(autouse=True)
def _official_catalog_offline(monkeypatch: pytest.MonkeyPatch) -> None:
    """A hub a test builds serves the bundled official add-on catalog and
    never loads it online (issue #409): no test depends on palaia's live
    ``main`` branch or on the network. ``tests/market/test_official.py``
    gives its clients their own addresses."""
    import palaia_hub.market.official as official

    monkeypatch.setattr(official, "OFFICIAL_CATALOG_URLS", ())


@pytest.fixture(autouse=True)
def _release_framework_caches() -> Iterator[None]:
    """Let the app a test built be freed once the test is over (issue #850).

    See :mod:`framework_caches`: FastAPI and FastMCP cache per function and
    hold the function, and with it the whole app its closure belongs to.
    """
    yield
    release_framework_caches()


@pytest.fixture
def local_receiver() -> Iterator[LocalReceiver]:
    receiver = LocalReceiver()
    receiver.start()
    try:
        yield receiver
    finally:
        receiver.stop()


@pytest.fixture
def claude_sandbox(tmp_path: Path) -> ClaudeSandbox:
    """The real ``claude`` CLI with a throwaway configuration (issue #715).

    For tests that only add and probe MCP servers; skips when the CLI is
    missing or this machine's managed settings refuse the test's server.
    See :mod:`claude_sandbox`.
    """
    return sandbox_or_skip(tmp_path / "claude-sandbox", needs_model=False)


@pytest.fixture
def claude_model_sandbox(tmp_path: Path) -> ClaudeSandbox:
    """Like :func:`claude_sandbox`, for tests that run a model turn: also
    skips without a credential of the test's own in the environment."""
    return sandbox_or_skip(tmp_path / "claude-sandbox", needs_model=True)
