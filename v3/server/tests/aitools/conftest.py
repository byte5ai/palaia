"""Fixtures for the SPEC-701 host helper tests (harness: ``_helper_harness``)."""

from __future__ import annotations

import subprocess
import time
from collections.abc import Callable, Iterator
from pathlib import Path

import pytest
from _helper_harness import HELPER_PATH, HELPER_PYTHON, HelperClient, HelperEnv


@pytest.fixture
def henv(tmp_path: Path) -> HelperEnv:
    return HelperEnv(tmp_path)


@pytest.fixture
def start_helper(henv: HelperEnv) -> Iterator[Callable[..., HelperClient]]:
    """Start a helper subprocess; keyword arguments override its environment."""
    procs: list[subprocess.Popen[bytes]] = []

    def start(**overrides: str) -> HelperClient:
        path = henv.root / f"h{len(procs)}.sock"
        env = henv.helper_env()
        env.update(overrides)
        with open(henv.log, "ab") as log:
            proc = subprocess.Popen(
                [HELPER_PYTHON, "-I", str(HELPER_PATH), "serve", "--socket", str(path)],
                env=env,
                stdin=subprocess.DEVNULL,
                stdout=log,
                stderr=log,
            )
        procs.append(proc)
        deadline = time.monotonic() + 10
        while not path.exists():
            if proc.poll() is not None or time.monotonic() > deadline:
                pytest.fail(f"helper did not start:\n{henv.log.read_text()}")
            time.sleep(0.02)
        return HelperClient(henv, path, proc)

    yield start
    for proc in procs:
        proc.terminate()
        try:
            proc.wait(timeout=10)
        except subprocess.TimeoutExpired:
            proc.kill()
            proc.wait()


@pytest.fixture
def helper(start_helper: Callable[..., HelperClient]) -> HelperClient:
    return start_helper()
