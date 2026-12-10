"""Release what FastAPI and FastMCP cache per function, between tests (issue #850).

FastAPI and FastMCP each keep module-level ``functools.lru_cache`` caches keyed
by the endpoint, dependency or tool function they were handed, and those
caches hold the function strongly:

* ``fastapi.dependencies.models`` classifies every endpoint and dependency
  callable (generator? coroutine?) in three caches of 4096 entries each
  (FastAPI 0.140 and later; fastapi/fastapi discussion #16786);
* ``fastmcp.server.dependencies.without_injected_parameters``,
  ``fastmcp.tools.function_tool._wrap_body_errors`` and
  ``fastmcp.utilities.types.get_cached_typeadapter`` keep two wrappers and a
  pydantic ``TypeAdapter`` per tool function, 5000 entries each.

The hub's endpoints and tools are closures over the hub's own objects, so an
entry in any of these caches keeps the whole app it came from alive. A running
hub builds its app once, so these entries stay a fixed set there. The suite
builds a new app in almost every test, and without this release every one of
them stayed in memory: about 7 GB in one process, until the OOM killer ended
the run.

Only modules that are already imported are touched: one that was never
imported has cached nothing. Clearing costs nothing but the next lookup, since
these caches only memoize what can be computed again from the function.
``test_suite_memory.py`` proves that an app built and closed in a test is
really freed once this has run.
"""

from __future__ import annotations

import sys

#: The modules whose own ``lru_cache`` functions are keyed by a function and
#: hold it strongly. Each cache found here is cleared whole.
CACHING_MODULES = (
    "fastapi.dependencies.models",
    "fastmcp.server.dependencies",
    "fastmcp.tools.function_tool",
    "fastmcp.utilities.types",
)


def release_framework_caches() -> int:
    """Clear every ``lru_cache`` defined in :data:`CACHING_MODULES`.

    Returns how many caches were cleared.
    """
    cleared = 0
    for name in CACHING_MODULES:
        module = sys.modules.get(name)
        if module is None:
            continue
        for value in list(vars(module).values()):
            if getattr(value, "__module__", None) != name:
                continue
            cache_clear = getattr(value, "cache_clear", None)
            if callable(cache_clear) and callable(getattr(value, "cache_info", None)):
                cache_clear()
                cleared += 1
    return cleared
