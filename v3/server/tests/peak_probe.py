"""Measure the peak Python allocation of a piece of code in its own process.

``tracemalloc`` traces the whole process, so in the pytest process every
allocation of anything else that runs meanwhile (thread-pool workers, an
earlier test's leftovers) counts toward the peak. A test that asserts a
memory bound therefore measures in a fresh interpreter where only the code
under test runs (flaky openviking import test).

A *probe* is a module-level function of a test module. The parent passes
JSON arguments; the child imports the module, calls the probe (which does the
setup and may be ``async``) and gets back a zero-argument callable (also
possibly ``async``) that is the part to measure. ``tracemalloc`` starts right
before that callable and stops right after it. Its JSON-able result goes back
with the peak::

    def probe(root: str) -> Callable[[], int]:
        ...  # setup, not measured
        return lambda: do_the_work()

    peak, result = measure_peak(probe, str(path))
"""

from __future__ import annotations

import asyncio
import gc
import importlib.util
import inspect
import json
import os
import subprocess
import sys
import tracemalloc
from collections.abc import Callable
from pathlib import Path
from typing import Any

DEFAULT_TIMEOUT = 600.0


def measure_peak(
    probe: Callable[..., Any], *args: Any, timeout: float = DEFAULT_TIMEOUT
) -> tuple[int, Any]:
    """Run ``probe(*args)`` in a fresh Python process; return the traced peak
    in bytes of the callable it returns, and that callable's result.

    ``args`` must be JSON-able (paths as ``str``). The environment is
    inherited, so the test's temporary HOME applies in the child too.
    """
    source = inspect.getsourcefile(probe)
    assert source is not None and probe.__qualname__ == probe.__name__, (
        "a probe is a module-level function"
    )
    done = subprocess.run(
        [sys.executable, str(Path(__file__).resolve()), source, probe.__name__, json.dumps(args)],
        capture_output=True,
        text=True,
        timeout=timeout,
        check=False,
        stdin=subprocess.DEVNULL,
        env=os.environ.copy(),
    )
    assert done.returncode == 0, f"probe {probe.__name__} failed:\n{done.stderr[-4000:]}"
    reply = json.loads(done.stdout.strip().splitlines()[-1])
    return reply["peak"], reply["result"]


async def _call(function: Callable[..., Any], *args: Any) -> Any:
    value = function(*args)
    return await value if inspect.isawaitable(value) else value


async def _child(source: str, name: str, args: list[Any]) -> dict[str, Any]:
    spec = importlib.util.spec_from_file_location("peak_probe_target", source)
    assert spec is not None and spec.loader is not None
    module = importlib.util.module_from_spec(spec)
    sys.modules[spec.name] = module
    spec.loader.exec_module(module)
    measured = await _call(getattr(module, name), *args)
    gc.collect()
    tracemalloc.start()
    try:
        result = await _call(measured)
        _, peak = tracemalloc.get_traced_memory()
    finally:
        tracemalloc.stop()
    return {"peak": peak, "result": result}


if __name__ == "__main__":
    print(json.dumps(asyncio.run(_child(sys.argv[1], sys.argv[2], json.loads(sys.argv[3])))))
