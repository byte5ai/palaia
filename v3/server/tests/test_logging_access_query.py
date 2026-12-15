"""uvicorn's access lines keep the path, never the query (issue #1044).

The return from an outside server's sign-in carries the authorization code
and ``state`` in its query (SPEC-706).
"""

from __future__ import annotations

import logging

import pytest

from palaia_hub.config import HubConfig
from palaia_hub.logging import ACCESS_LOGGER_NAME, setup_logging


def test_an_access_line_keeps_the_path_and_drops_the_query(
    caplog: pytest.LogCaptureFixture,
) -> None:
    setup_logging(HubConfig())
    with caplog.at_level(logging.INFO, logger=ACCESS_LOGGER_NAME):
        # uvicorn's own call (uvicorn.protocols.http.h11_impl).
        logging.getLogger(ACCESS_LOGGER_NAME).info(
            '%s - "%s %s HTTP/%s" %d',
            "203.0.113.7:5000",
            "GET",
            "/api/gateway/upstream-oauth/callback?code=secret-code-4711&state=s-4711",
            "1.1",
            303,
        )
    [line] = [r.getMessage() for r in caplog.records]
    assert line == '203.0.113.7:5000 - "GET /api/gateway/upstream-oauth/callback HTTP/1.1" 303'
