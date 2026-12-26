"""Which routes an app really serves, included routers followed."""

from __future__ import annotations

from collections.abc import Iterable, Iterator
from typing import Any

from starlette.routing import Route


def walk_routes(routes: Iterable[Any]) -> Iterator[Route]:
    """Every route of an app, following included routers.

    This FastAPI version keeps an included router as one opaque entry
    (``original_router``) rather than splicing its routes into ``app.routes``
    — the same walk ``tests/security/test_threat_model_coverage.py`` uses.
    """
    for route in routes:
        original = getattr(route, "original_router", None)
        if original is not None:
            yield from walk_routes(original.routes)
        elif isinstance(route, Route):
            yield route
