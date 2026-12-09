"""#493: a stateful ``http`` upstream keeps one session per client session.

The fixture's ``count`` tool counts calls per MCP session, the way a browser
add-on keeps a page per session. Through a stateful upstream a client's
second call sees its first (1, 2); through a stateless one every call is a
new session (1, 1). A restarted server (an add-on container that came back)
forgets every session; the client's next call must work again on a new one.
"""

from __future__ import annotations

import pytest
from fastmcp import Client

from palaia_hub.gateway.config import GatewayConfig, ProfileConfig, VaultMountConfig
from palaia_hub.gateway.dynamic import DynamicGateway
from palaia_hub.gateway.fake_vault import FakeVaultService
from palaia_hub.upstream.models import UpstreamConfig
from palaia_hub.upstream.service import UpstreamService

from .conftest import HttpUpstream, restart_http_upstream

# Real upstream MCP server processes: deselected on pull requests, run in v3-ci-batch.yml
# (the `integration` marker, v3/pyproject.toml).
pytestmark = [pytest.mark.anyio, pytest.mark.integration]


async def _gateway(upstream: UpstreamConfig) -> tuple[DynamicGateway, UpstreamService]:
    service = UpstreamService([upstream])
    gateway = DynamicGateway(
        GatewayConfig(
            vaults=[VaultMountConfig(key="work", name="work", purpose="Work vault.")],
            profiles=[ProfileConfig(path="default", vaults=["work"], upstreams=[upstream.key])],
            upstreams=[upstream],
        ),
        {"work": FakeVaultService()},
        upstream_service=service,
    )
    await gateway.start()
    await service.probe_all()
    await gateway.refresh_upstreams([upstream.key])
    return gateway, service


def _upstream(url: str, *, stateful: bool) -> UpstreamConfig:
    return UpstreamConfig(
        key="fixture", kind="http", display_name="Fixture", url=url, stateful=stateful
    )


async def _count(client: Client) -> int:  # type: ignore[type-arg]
    result = await client.call_tool("fixture_count", {})
    assert isinstance(result.data, int), result
    return result.data


async def test_a_stateful_upstream_keeps_the_session_between_calls(
    http_upstream: HttpUpstream,
) -> None:
    gateway, service = await _gateway(_upstream(http_upstream.url, stateful=True))
    try:
        async with Client(gateway.profile_servers["default"]) as first:
            assert [await _count(first), await _count(first)] == [1, 2]
            # Another client session gets a session of its own.
            async with Client(gateway.profile_servers["default"]) as second:
                assert await _count(second) == 1
            assert await _count(first) == 3
    finally:
        await gateway.aclose()
        await service.aclose()


async def test_a_stateless_upstream_opens_a_session_per_call(
    http_upstream: HttpUpstream,
) -> None:
    gateway, service = await _gateway(_upstream(http_upstream.url, stateful=False))
    try:
        async with Client(gateway.profile_servers["default"]) as client:
            assert [await _count(client), await _count(client)] == [1, 1]
    finally:
        await gateway.aclose()
        await service.aclose()


async def test_a_restarted_upstream_serves_the_next_call_on_a_new_session(
    http_upstream: HttpUpstream,
) -> None:
    gateway, service = await _gateway(_upstream(http_upstream.url, stateful=True))
    restarted: HttpUpstream | None = None
    try:
        async with Client(gateway.profile_servers["default"]) as client:
            assert await _count(client) == 1
            restarted = restart_http_upstream(http_upstream)
            # The old session is gone with the old process; the call that
            # finds out is not lost, and the session after it is kept.
            assert await _count(client) == 1
            assert await _count(client) == 2
    finally:
        await gateway.aclose()
        await service.aclose()
        if restarted is not None:
            restarted.stop()
