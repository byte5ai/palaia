"""SPEC-705 gateway hardening: the engine findings of the cross-provider review.

* Equivalent paths written differently are one path for binding, rules,
  daily limits and the request upstream (RFC 3986 §2.3, §6.2.2).
* The hub's HTTP client keeps no provider cookie between requests.
* Echoes are masked for every accepted value and every percent-escape of
  it; a header whose name carries a value is dropped; an encoding the hub
  cannot undo is refused.
* A response over the size limit is refused before its headers when its
  length is known; a late failure breaks the downstream stream instead of
  ending it cleanly.
"""

from __future__ import annotations

import asyncio
import socket
import urllib.parse
from collections.abc import AsyncIterator

import httpx
from httpx import _decoders as httpx_decoders
import pytest
import uvicorn

from palaia_hub.credentials.models import Binding, Credential, Grant, HeaderForm, Rule, ValueField
from palaia_hub.credentials.paths import canonical_path, path_matches, prefix_rank

from .conftest import (
    API_HOST,
    CANARY_ID,
    CANARY_SECRET,
    DEVICE_KEY,
    OTHER_DEVICE_KEY,
    Hub,
    assert_no_canary,
)

pytestmark = pytest.mark.anyio

URL = f"https://{API_HOST}"


def _refused(response: httpx.Response, code: str) -> None:
    assert response.status_code >= 400, response.text
    assert response.headers.get("x-palaia-gateway") in ("refused", "error"), response.headers
    assert response.json()["error"] == code, response.text


# ------------------------------------------------------------ B5: one path, one meaning


async def test_an_escaped_path_cannot_pass_a_block_rule(hub: Hub) -> None:
    await hub.higgsfield(rules=[Rule(id="r1", method="*", path_prefix="/v1/admin", action="block")])
    # %61 is "a": the provider reads /v1/admin.
    _refused(await hub.forward(f"{URL}/v1/%61dmin/keys"), "rule_blocked")
    _refused(await hub.forward(f"{URL}/v1/%61%64%6D%69%6e"), "rule_blocked")
    assert hub.api.seen == []


async def test_an_escaped_path_counts_against_the_same_daily_limit(hub: Hub) -> None:
    await hub.higgsfield(
        rules=[Rule(id="r1", method="POST", path_prefix="/v1/jobs", action="limit", per_day=1)]
    )
    assert (await hub.forward(f"{URL}/v1/jobs", method="POST")).status_code == 200
    _refused(await hub.forward(f"{URL}/v1/%6Aobs", method="POST"), "daily_limit")
    _refused(await hub.forward(f"{URL}/v1/%6a%6f%62%73", method="POST"), "daily_limit")
    assert len(hub.api.seen) == 1


async def test_the_provider_receives_the_path_that_was_checked(hub: Hub) -> None:
    await hub.higgsfield(path_prefixes=["/v1/"])
    response = await hub.forward(f"{URL}/v1/%6Aobs/%7euser/a%2bb?q=%6A")
    assert response.status_code == 200, response.text
    # Unreserved characters decoded, every other escape in upper-case hex;
    # the query is left as it came.
    assert hub.api.last().path == "/v1/jobs/~user/a%2Bb?q=%6A"
    entry = hub.service.store.journal()[0]
    assert entry.path == "/v1/jobs/~user/a%2Bb"


async def test_an_escaped_binding_prefix_is_matched_by_its_meaning(hub: Hub) -> None:
    await hub.higgsfield(path_prefixes=["/v1/%7Euser/"])
    assert (await hub.forward(f"{URL}/v1/~user/x")).status_code == 200
    _refused(await hub.forward(f"{URL}/v1/other/x"), "no_binding")


# ------------------------------------------------------------ last round B5: what httpx sends


#: One path, spelled every way a caller or the owner can write it. The HTTP
#: client sends every one of them as the same bytes.
_SPELLINGS_OF_A_UMLAUT = ["/v1/\u00e4/x", "/v1/%C3%A4/x", "/v1/%c3%a4/x", "/v1/%c3%A4/x"]


@pytest.mark.parametrize("spelling", _SPELLINGS_OF_A_UMLAUT)
def test_the_canonical_path_is_exactly_what_httpx_sends(spelling: str) -> None:
    canonical = canonical_path(spelling)
    assert canonical == "/v1/%C3%A4/x"
    assert httpx.URL(f"https://{API_HOST}{canonical}").raw_path.decode() == canonical
    assert canonical_path(canonical) == canonical


@pytest.mark.parametrize(
    ("raw", "escaped"),
    [("/v1/\u00e4", "/v1/%C3%A4"), ("/v1/a b", "/v1/a%20b"), ("/v1/{id}", "/v1/%7Bid%7D")],
)
def test_a_prefix_ranks_by_its_sent_spelling(raw: str, escaped: str) -> None:
    """``/v1/ä`` written raw is as specific as written escaped, and both
    outrank ``/v1/``, whichever way each was typed."""
    assert prefix_rank(raw) == prefix_rank(escaped) == len(escaped)
    assert path_matches(canonical_path(escaped + "/deeper"), raw)


async def test_an_international_block_rule_holds_in_every_spelling(hub: Hub) -> None:
    await hub.higgsfield(
        rules=[Rule(id="r1", method="*", path_prefix="/v1/\u00e4", action="block")]
    )
    for spelling in ("/v1/%C3%A4/keys", "/v1/%c3%a4/keys"):
        _refused(await hub.forward(f"{URL}{spelling}"), "rule_blocked")
    assert hub.api.seen == []


async def test_the_more_specific_allowing_rule_wins_however_it_was_written(hub: Hub) -> None:
    """Two allowing rules: the general one written escaped (10 characters),
    the specific one with the umlaut raw (7 characters, 12 once sent). The
    specific one decides, so its path is not held to the general daily limit.
    """
    await hub.higgsfield(
        rules=[
            Rule(id="r1", method="*", path_prefix="/v1/%C3%A4", action="limit", per_day=1),
            Rule(id="r2", method="*", path_prefix="/v1/\u00e4/x", action="allow"),
        ]
    )
    for _ in range(3):
        response = await hub.forward(f"{URL}/v1/%c3%a4/x")
        assert response.status_code == 200, response.text
    # The general rule still limits what only it covers.
    assert (await hub.forward(f"{URL}/v1/%C3%A4/y")).status_code == 200
    _refused(await hub.forward(f"{URL}/v1/%C3%A4/y"), "daily_limit")


async def test_an_international_binding_prefix_binds_the_path_that_is_sent(hub: Hub) -> None:
    await hub.higgsfield(path_prefixes=["/v1/\u00e4/"])
    response = await hub.forward(f"{URL}/v1/%c3%a4/x")
    assert response.status_code == 200, response.text
    assert hub.api.last().path == "/v1/%C3%A4/x"
    _refused(await hub.forward(f"{URL}/v1/%C3%B6/x"), "no_binding")


def test_a_prefix_that_could_never_be_sent_is_refused_when_saved() -> None:
    with pytest.raises(ValueError):
        Rule(id="r1", path_prefix="/v1/a?b")
    with pytest.raises(ValueError):
        Binding(hosts=[API_HOST], path_prefixes=["/v1/#x"], headers=[_HEADER])


_HEADER = HeaderForm(name="Authorization", template="Bearer {token}")


# ------------------------------------------------------------ B6: no shared cookies


async def test_a_providers_cookie_never_reaches_another_caller(hub: Hub) -> None:
    await hub.higgsfield()
    await hub.service.set_grants(
        "hf", [Grant(kind="device", id="dev_laptop"), Grant(kind="device", id="dev_server")]
    )
    first = await hub.forward(f"{URL}/set-cookie", key=DEVICE_KEY)
    assert first.status_code == 200
    # The first caller gets its own Set-Cookie back, as the provider sent it.
    assert "first-callers-session" in first.headers.get("set-cookie", "")
    # The callers' side keeps nothing (one test client stands in for both).
    hub.client.cookies.clear()
    await hub.forward(f"{URL}/v1/status", key=OTHER_DEVICE_KEY)
    assert "cookie" not in hub.api.last().headers
    # Not to the same caller either: its own cookies are its program's to send.
    await hub.forward(f"{URL}/v1/status", key=DEVICE_KEY)
    assert "cookie" not in hub.api.last().headers


# ------------------------------------------------------------ B7: masking


def _no_value_in_any_escape(text: str, where: str) -> None:
    decoded = urllib.parse.unquote(text)
    for value in (CANARY_ID, CANARY_SECRET):
        assert value not in decoded, f"{where} carries the value in an escaped form"
    assert_no_canary(text, where)


async def test_url_echoes_in_any_escape_are_masked(hub: Hub) -> None:
    await hub.higgsfield()
    response = await hub.forward(f"{URL}/echo-escapes")
    assert response.status_code == 200
    _no_value_in_any_escape(response.text, "the body")
    _no_value_in_any_escape(response.headers["x-echo-url"], "a header")
    assert int(response.headers["content-length"]) == len(response.content)


async def test_a_short_value_is_masked_too(hub: Hub) -> None:
    hub.service.store.create(
        Credential(
            name="pin",
            fields=[ValueField(key="pin", label="PIN")],
            binding=Binding(hosts=[API_HOST], headers=[HeaderForm(name="X-Pin", template="{pin}")]),
            grants=[Grant(kind="device", id="dev_laptop")],
        )
    )
    hub.service.set_values("pin", {"pin": "Zq9"})
    response = await hub.forward(f"{URL}/echo")
    assert response.status_code == 200
    assert hub.api.last().headers["x-pin"] == "Zq9"
    assert "Zq9" not in response.text
    assert response.json()["headers"]["x-pin"] == "***"


async def test_a_header_whose_name_carries_the_value_is_dropped(hub: Hub) -> None:
    await hub.higgsfield()
    response = await hub.forward(
        f"{URL}/echo-name", headers={"hf-api-key": "palaia-hf", "hf-secret": "palaia"}
    )
    assert response.status_code == 200
    names = " ".join(response.headers.keys()).lower()
    assert CANARY_SECRET.lower() not in names
    assert response.headers["x-kept"] == "yes"


async def test_an_encoding_the_hub_cannot_undo_is_refused(hub: Hub) -> None:
    await hub.higgsfield()
    response = await hub.forward(
        f"{URL}/unknown-encoding", headers={"hf-api-key": "palaia-hf", "hf-secret": "palaia"}
    )
    _refused(response, "upstream_encoding")
    assert response.headers["x-palaia-gateway"] == "error"
    entry = hub.service.store.journal()[0]
    assert entry.outcome == "failed" and entry.reason == "upstream_encoding"


#: Content codings httpx 0.28.1 has no decoder for, aliases of ones it has
#: included: it passes their bytes through undecoded, so a mask cannot see
#: into them.
_UNDECODED = sorted(
    {"x-gzip", "x-deflate", "compress", "x-compress", "br", "zstd"}
    - set(httpx_decoders.SUPPORTED_DECODERS)
)


@pytest.mark.parametrize("coding", _UNDECODED)
async def test_a_coding_httpx_does_not_decode_is_refused(hub: Hub, coding: str) -> None:
    await hub.higgsfield()
    response = await hub.forward(
        f"{URL}/encoded/{coding}", headers={"hf-api-key": "palaia-hf", "hf-secret": "palaia"}
    )
    _refused(response, "upstream_encoding")
    assert_no_canary(response.text, f"a {coding} answer")


@pytest.mark.parametrize(
    "coding", sorted({*httpx_decoders.SUPPORTED_DECODERS, "GZIP", " Deflate "})
)
async def test_every_coding_httpx_decodes_is_masked(hub: Hub, coding: str) -> None:
    await hub.higgsfield()
    response = await hub.forward(
        f"{URL}/encoded/{urllib.parse.quote(coding.strip())}",
        headers={"hf-api-key": "palaia-hf", "hf-secret": "palaia"},
    )
    assert response.status_code == 200, response.text
    assert "content-encoding" not in response.headers or coding.strip() == "identity"
    assert set(response.json()["echo"]) == {"*"}, response.text
    assert_no_canary(response.text, f"a {coding} answer")


# ------------------------------------------------------------ B17: size and breaks


async def test_a_response_known_to_be_too_large_is_refused_before_its_headers(hub: Hub) -> None:
    await hub.higgsfield(size_limit_mb=1)
    response = await hub.forward(f"{URL}/big/{1024 * 1024 + 1}")
    _refused(response, "too_large")
    assert response.status_code == 413
    entry = hub.service.store.journal()[0]
    assert entry.outcome == "refused" and entry.reason == "too_large"


async def test_a_response_at_the_limit_still_streams_through(hub: Hub) -> None:
    await hub.higgsfield(size_limit_mb=1)
    response = await hub.forward(f"{URL}/big/{1024 * 1024}")
    assert response.status_code == 200 and len(response.content) == 1024 * 1024


def _free_port() -> int:
    with socket.socket() as probe:
        probe.bind(("127.0.0.1", 0))
        return int(probe.getsockname()[1])


@pytest.fixture
async def served(hub: Hub) -> AsyncIterator[str]:
    """The gateway behind a real HTTP server, as a device reaches it.

    ASGI test transports collect the whole body; only a real server shows
    whether a broken stream arrives broken.
    """
    port = _free_port()
    server = uvicorn.Server(
        uvicorn.Config(hub.app, host="127.0.0.1", port=port, log_config=None, lifespan="off")
    )
    task = asyncio.create_task(server.serve())
    while not server.started:
        await asyncio.sleep(0.01)
    try:
        yield f"http://127.0.0.1:{port}"
    finally:
        server.should_exit = True
        await task


async def _read_through(base: str, target: str) -> tuple[int, int, BaseException | None]:
    headers = {"X-Palaia-Device": DEVICE_KEY, "X-Palaia-Target": target}
    received = 0
    async with httpx.AsyncClient(base_url=base, timeout=30) as client:
        async with client.stream("GET", "/gateway/v1/forward", headers=headers) as response:
            try:
                async for chunk in response.aiter_raw():
                    received += len(chunk)
            except httpx.HTTPError as exc:
                return response.status_code, received, exc
            return response.status_code, received, None


async def test_a_response_without_length_over_the_limit_arrives_broken(
    hub: Hub, served: str
) -> None:
    await hub.higgsfield(size_limit_mb=1)
    status, received, error = await _read_through(served, f"{URL}/chunked/{3 * 1024 * 1024}")
    assert status == 200
    assert isinstance(error, httpx.RemoteProtocolError), "the stream ended cleanly"
    assert received <= 1024 * 1024
    entry = hub.service.store.journal()[0]
    assert entry.outcome == "failed" and entry.reason == "too_large"


async def test_a_response_that_breaks_off_upstream_arrives_broken(hub: Hub, served: str) -> None:
    await hub.higgsfield()
    status, _received, error = await _read_through(served, f"{URL}/breaks-off")
    assert status == 200
    assert isinstance(error, httpx.RemoteProtocolError), "the stream ended cleanly"
    entry = hub.service.store.journal()[0]
    assert entry.outcome == "failed" and entry.reason == "upstream_unreachable"


async def test_a_complete_response_without_length_ends_cleanly(hub: Hub, served: str) -> None:
    await hub.higgsfield()
    status, received, error = await _read_through(served, f"{URL}/chunked/{200 * 1024}")
    assert (status, received, error) == (200, 200 * 1024, None)
