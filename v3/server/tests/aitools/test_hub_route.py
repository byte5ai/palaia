"""SPEC-709 on the hub's side of the helper: every operation carries its
tool's route from the route provider, tagged, and a helper too old for the
route never starts a routed tool."""

from __future__ import annotations

import re
from collections.abc import Iterator
from typing import Any

import pytest
from _hub_fakes import FakeHelper

from palaia_hub.aitools.client import (
    ROUTE_UNAVAILABLE,
    ROUTE_UNSUPPORTED,
    ExitFrame,
    HelperClient,
    HelperError,
    RouteCheckResult,
    describe_failure,
)
from palaia_hub.aitools.runner import HelperSessionRunner
from palaia_hub.curator.session import SessionRequest
from palaia_hub.netroute.provider import ProcessRoute, RouteUnavailable

pytestmark = pytest.mark.anyio

ROUTE = ProcessRoute(
    proxy="http://aitool-codex.1a2b3c4d:0123456789abcdef0123456789abcdef01234567@172.30.0.2:3128",
    no_proxy="localhost,127.0.0.0/8",
)
NO_ROUTES = {"claude": None, "codex": None, "agy": None, "grok": None}
TAG = re.compile(r"^[0-9a-f]{8}$")


@pytest.fixture
def anyio_backend() -> str:
    return "asyncio"


@pytest.fixture
def fake() -> Iterator[FakeHelper]:
    helper = FakeHelper().start()
    try:
        yield helper
    finally:
        helper.stop()


class FakeRoutes:
    """A route provider: ``routes`` per tool, ``down`` tools raise."""

    def __init__(self, routes: dict[str, ProcessRoute] | None = None, down: set[str] | None = None):
        self.routes = routes or {}
        self.down = down or set()
        self.asked: list[tuple[str, str | None]] = []
        self.used: list[tuple[str, str | None, bool]] = []

    def kind_for(self, component: str) -> str:
        return "proxy"

    def hub_route(self) -> Any:
        raise AssertionError("not used by the helper client")

    async def helper_route(self, tool: str, *, tag: str | None = None) -> ProcessRoute | None:
        self.asked.append((tool, tag))
        if tool in self.down:
            raise RouteUnavailable("The route gateway is not running.")
        return self.routes.get(tool)

    async def addon_route_env(self, addon_key: str, mode: str) -> dict[str, str] | None:
        return None

    async def job_route_env(self) -> dict[str, str] | None:
        return None

    async def tool_used(self, tool: str, tag: str | None, *, network_expected: bool) -> None:
        self.used.append((tool, tag, network_expected))


def _legacy(fake: FakeHelper) -> None:
    """Make the fake answer as helper 1.0 does."""
    fake.legacy = True
    fake.helper["version"] = "1.0.0"
    fake.helper.pop("route_enforcement")
    fake.helper.pop("route_enforcement_reason")


async def _run(client: HelperClient, **kwargs: Any) -> Any:
    return await client.run(
        tool="codex",
        prompt="curate this",
        mcp_url="http://127.0.0.1:8420/mcp/curator",
        token="plt_abcdefgh.0123456789abcdef",
        timeout=120,
        max_turns=7,
        **kwargs,
    )


# --------------------------------------------------------------- per operation


async def test_a_run_carries_its_tagged_route_and_reports_its_end(fake: FakeHelper) -> None:
    routes = FakeRoutes({"codex": ROUTE})
    await _run(HelperClient(fake.path, routes=routes))
    (request,) = fake.requests
    assert request["route"] == {"proxy": ROUTE.proxy, "no_proxy": ROUTE.no_proxy}
    ((tool, tag),) = routes.asked
    assert tool == "codex" and tag is not None and TAG.match(tag)
    # A run that finished reached the model: the gateway must have seen it.
    assert routes.used == [("codex", tag, True)]


async def test_every_operation_gets_a_fresh_tag(fake: FakeHelper) -> None:
    routes = FakeRoutes({"codex": ROUTE})
    client = HelperClient(fake.path, routes=routes)
    await _run(client)
    await _run(client)
    tags = [tag for _tool, tag in routes.asked]
    assert len(set(tags)) == 2


async def test_a_failed_run_does_not_expect_network(fake: FakeHelper) -> None:
    fake.run_handler = lambda request: {
        "exit_code": 1,
        "timed_out": False,
        "limit_hit": False,
        "text": "",
        "error": "the tool could not be started",
    }
    routes = FakeRoutes({"codex": ROUTE})
    await _run(HelperClient(fake.path, routes=routes))
    assert [used[2] for used in routes.used] == [False]
    fake.errors["run"] = ("not_confined", "no")
    with pytest.raises(HelperError):
        await _run(HelperClient(fake.path, routes=routes))
    assert [used[2] for used in routes.used] == [False, False]


async def test_an_explicit_route_skips_the_provider(fake: FakeHelper) -> None:
    routes = FakeRoutes()
    await _run(HelperClient(fake.path, routes=routes), route=ROUTE)
    assert fake.requests[0]["route"]["proxy"] == ROUTE.proxy
    assert routes.asked == [] and routes.used == []


async def test_a_route_that_cannot_be_used_starts_nothing(fake: FakeHelper) -> None:
    routes = FakeRoutes(down={"codex"})
    client = HelperClient(fake.path, routes=routes)
    with pytest.raises(HelperError) as caught:
        await _run(client)
    assert caught.value.code == ROUTE_UNAVAILABLE
    failure = describe_failure(caught.value)
    assert (failure.status, failure.detail) == (503, "The route gateway is not running.")
    with pytest.raises(HelperError):
        await anext(client.install("codex"))
    with pytest.raises(HelperError):
        await client.login("codex", "sign_in", 80, 24)
    with pytest.raises(HelperError):
        await client.route_check("codex")
    assert fake.requests == []


async def test_a_curation_run_on_a_down_route_is_not_launched(fake: FakeHelper) -> None:
    client = HelperClient(fake.path, routes=FakeRoutes(down={"codex"}))
    runner = HelperSessionRunner(client, lambda: "codex", timeout=300)
    result = await runner.run(
        SessionRequest(
            vault="default",
            capture_id="c1",
            prompt="p",
            endpoint="http://127.0.0.1:8420/mcp/curator",
            token="plt_abcdefgh.0123456789abcdef",
        )
    )
    assert result.launched is False and result.stderr == "The route gateway is not running."
    assert fake.requests == []


async def test_detect_sends_every_tools_route(fake: FakeHelper) -> None:
    routes = FakeRoutes({"codex": ROUTE}, down={"agy"})
    fake.ready_tool("agy")
    client = HelperClient(fake.path, routes=routes)
    result = await client.detect(refresh=True)
    (request,) = fake.requests
    assert request["route"] == {
        "claude": None,
        "codex": ROUTE.as_helper(),
        # Its route cannot be used: the helper starts none of its programs.
        "agy": False,
        "grok": None,
    }
    agy = result.tool("agy")
    assert agy is not None and agy.route_error == "The route gateway is not running."
    assert result.tool("codex").route_error is None  # type: ignore[union-attr]
    # Detect never counts as traffic the gateway must have seen.
    assert sorted((tool, expected) for tool, _tag, expected in routes.used) == [
        ("claude", False),
        ("codex", False),
        ("grok", False),
    ]
    assert client.last_detect is result
    assert result.helper.route_enforcement == "landlock" and client.route_support is True


async def test_route_check_answer(fake: FakeHelper) -> None:
    client = HelperClient(fake.path, routes=FakeRoutes({"codex": ROUTE}))
    result = await client.route_check("codex")
    assert result == RouteCheckResult.model_validate(fake.route_check_result)
    assert result.via_route.address == "203.0.113.7" and result.direct_blocked is True
    assert fake.requests == [{"op": "route_check", "tool": "codex", "route": ROUTE.as_helper()}]
    await client.route_check("claude", None)
    assert fake.requests[-1]["route"] is None


# ------------------------------------------------------------- helper 1.0


async def test_a_direct_request_is_sent_again_without_route_to_helper_1_0(
    fake: FakeHelper,
) -> None:
    _legacy(fake)
    client = HelperClient(fake.path)
    result = await _run(client)
    assert result.exit_code == 0
    assert ["route" in request for request in fake.requests] == [True, False]
    # Remembered: the next request goes without the key at once.
    await _run(client)
    assert ["route" in request for request in fake.requests] == [True, False, False]
    assert client.route_support is False


async def test_a_routed_run_never_starts_on_helper_1_0(fake: FakeHelper) -> None:
    _legacy(fake)
    routes = FakeRoutes({"codex": ROUTE})
    client = HelperClient(fake.path, routes=routes)
    with pytest.raises(HelperError) as caught:
        await _run(client)
    assert caught.value.code == ROUTE_UNSUPPORTED
    assert "too old" in describe_failure(caught.value).detail
    # Only the refused request reached the helper; nothing ran.
    assert len(fake.requests) == 1 and "route" in fake.requests[0]
    with pytest.raises(HelperError):
        await _run(client)
    assert len(fake.requests) == 1
    assert [used[2] for used in routes.used] == [False, False]


async def test_detect_on_helper_1_0(fake: FakeHelper) -> None:
    _legacy(fake)
    client = HelperClient(fake.path)
    result = await client.detect()
    assert result.helper.version == "1.0.0" and result.helper.route_enforcement is None
    assert client.route_support is False
    assert [request.get("route") for request in fake.requests] == [NO_ROUTES, None]
    routed = HelperClient(fake.path, routes=FakeRoutes({"grok": ROUTE}))
    with pytest.raises(HelperError) as caught:
        await routed.detect()
    assert caught.value.code == ROUTE_UNSUPPORTED


async def test_a_detect_naming_1_0_turns_routed_requests_away_up_front(fake: FakeHelper) -> None:
    _legacy(fake)
    fake.legacy = False  # it does not refuse detect here; its version decides
    client = HelperClient(fake.path, routes=FakeRoutes({"codex": ROUTE}))
    client.routes = FakeRoutes()
    await client.detect()
    client.routes = FakeRoutes({"codex": ROUTE})
    with pytest.raises(HelperError) as caught:
        await _run(client)
    assert caught.value.code == ROUTE_UNSUPPORTED
    assert [r["op"] for r in fake.requests] == ["detect"]


async def test_install_on_helper_1_0(fake: FakeHelper) -> None:
    _legacy(fake)
    frames = [frame async for frame in HelperClient(fake.path).install("grok")]
    assert frames[-1] == ExitFrame(code=0, timed_out=False)
    assert ["route" in request for request in fake.requests] == [True, False]
    routes = FakeRoutes({"grok": ROUTE})
    with pytest.raises(HelperError) as caught:
        await anext(HelperClient(fake.path, routes=routes).install("grok"))
    assert caught.value.code == ROUTE_UNSUPPORTED
    assert len(fake.requests) == 3
    assert routes.used[-1][2] is False


async def test_an_install_reports_its_end(fake: FakeHelper) -> None:
    routes = FakeRoutes({"grok": ROUTE})
    frames = [frame async for frame in HelperClient(fake.path, routes=routes).install("grok")]
    assert frames[-1] == ExitFrame(code=0, timed_out=False)
    ((tool, tag),) = routes.asked
    assert routes.used == [(tool, tag, True)]


async def test_sign_in_on_helper_1_0(fake: FakeHelper) -> None:
    _legacy(fake)
    routes = FakeRoutes()
    session = await HelperClient(fake.path, routes=routes).login("claude", "sign_in", 80, 24)
    async with session:
        frames = session.frames()
        first = await anext(frames)
        await session.send_input(b"FAKE-1234\r")
        codes = [frame.code async for frame in frames if isinstance(frame, ExitFrame)]
    assert first is not None and codes == [0]
    assert ["route" in request for request in fake.requests] == [True, False]
    assert routes.used[-1][2] is True  # a finished sign-in used the network
    routed = await HelperClient(fake.path, routes=FakeRoutes({"claude": ROUTE})).login(
        "claude", "sign_in", 80, 24
    )
    async with routed:
        with pytest.raises(HelperError) as caught:
            await anext(routed.frames())
    assert caught.value.code == ROUTE_UNSUPPORTED
    assert len(fake.requests) == 3


async def test_route_check_on_helper_1_0(fake: FakeHelper) -> None:
    _legacy(fake)
    client = HelperClient(fake.path)
    with pytest.raises(HelperError) as caught:
        await client.route_check("codex", None)
    assert caught.value.code == ROUTE_UNSUPPORTED
