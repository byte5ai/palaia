"""SPEC-706: the protocol checks that need no server — challenges, addresses,
the network boundary, bounded answers, the authorization response and the
pasted address."""

from __future__ import annotations

import asyncio
import time
from collections.abc import AsyncIterator, Callable
from typing import Any

import httpcore
import httpx
import pytest

from palaia_hub.credentials.addresses import UnresolvedHost
from palaia_hub.upstream import oauth_protocol
from palaia_hub.upstream.models import UpstreamAuthConfig, UpstreamConfig, UpstreamOAuthConfig
from palaia_hub.upstream.oauth import LOOPBACK_REDIRECT_URI, parse_pasted_address
from palaia_hub.upstream.oauth_protocol import (
    AuthorizationResponseError,
    ClientRegistration,
    NotProtectedError,
    OAuthError,
    PrivateNetworkError,
    ServerMetadata,
    SignInBackend,
    TokenEndpointUnavailableError,
    check_authorization_response,
    check_endpoint,
    exchange_code,
    fetch_challenge,
    host_header_matches,
    is_unambiguous_path,
    parse_challenge,
    register_client,
    resource_matches,
    same_address,
    sign_in_client,
)

pytestmark = pytest.mark.anyio

ISSUER = "https://auth.example"


def test_the_bearer_challenge_is_read_among_others_with_quoted_commas() -> None:
    challenge = parse_challenge(
        [
            'Basic realm="x, y"',
            'Bearer error="insufficient_scope", scope="files:read files:write", '
            'resource_metadata="https://mcp.example/.well-known/oauth-protected-resource"',
        ]
    )
    assert challenge is not None
    assert challenge.error == "insufficient_scope"
    assert challenge.scope == ("files:read", "files:write")
    assert challenge.resource_metadata == (
        "https://mcp.example/.well-known/oauth-protected-resource"
    )


def test_a_challenge_without_bearer_is_none() -> None:
    assert parse_challenge(['Basic realm="x"']) is None


def test_the_real_inference_sh_challenge_parses() -> None:
    # As api.inference.sh/mcp answered on 2026-12-15 (shortened scope list).
    challenge = parse_challenge(
        [
            'Bearer resource_metadata="https://api.inference.sh/.well-known/'
            'oauth-protected-resource/mcp", scope="agents:read apps:read"'
        ]
    )
    assert challenge is not None
    assert challenge.resource_metadata == (
        "https://api.inference.sh/.well-known/oauth-protected-resource/mcp"
    )
    assert challenge.scope == ("agents:read", "apps:read")


@pytest.mark.parametrize(
    ("resource", "server", "expected"),
    [
        ("https://mcp.example/mcp", "https://mcp.example/mcp", True),
        ("https://mcp.example", "https://mcp.example/mcp", True),
        ("https://mcp.example/mc", "https://mcp.example/mcp", False),
        ("https://other.example/mcp", "https://mcp.example/mcp", False),
        ("http://mcp.example/mcp", "https://mcp.example/mcp", False),
        ("https://mcp.example:8443/mcp", "https://mcp.example/mcp", False),
        # One resource, any spelling of its origin (#1044).
        ("https://MCP.example:443/mcp", "https://mcp.example/mcp/session", True),
        ("https://mcp.example/mcp", "https://Mcp.Example:443/mcp", True),
        # A resource with a query names exactly that address.
        ("https://mcp.example/mcp?tenant=a", "https://mcp.example/mcp?tenant=a", True),
        ("https://MCP.example:443/mcp?tenant=a", "https://mcp.example/mcp?tenant=a", True),
        ("https://mcp.example/mcp?tenant=a", "https://mcp.example/mcp?tenant=b", False),
        ("https://mcp.example/mcp?tenant=a", "https://mcp.example/mcp", False),
        ("https://mcp.example/mcp?tenant=a", "https://mcp.example/mcp/x?tenant=a", False),
    ],
)
def test_resource_metadata_must_describe_this_server(
    resource: str, server: str, expected: bool
) -> None:
    assert resource_matches(resource, server) is expected


@pytest.mark.parametrize(
    ("first", "second", "expected"),
    [
        ("https://notes.example/mcp", "https://Notes.EXAMPLE/mcp", True),
        ("https://notes.example/mcp", "https://notes.example:443/mcp", True),
        ("HTTPS://notes.example/mcp", "https://notes.example/%6Dcp", True),
        ("http://notes.example:80/mcp", "http://notes.example/mcp", True),
        ("https://notes.example/mcp", "https://notes.example:8443/mcp", False),
        ("https://notes.example/mcp", "http://notes.example/mcp", False),
        ("https://notes.example/mcp", "https://notes.example/mcp/v2", False),
        ("https://notes.example/mcp", "https://notes.example/mcp?tenant=b", False),
        ("https://notes.example/mcp", "https://other.example/mcp", False),
    ],
)
def test_only_a_real_change_of_address_counts(first: str, second: str, expected: bool) -> None:
    """The case of the host or a default port written out is the same
    address: such an edit must not end the owner's sign-in."""
    assert same_address(first, second) is expected


@pytest.mark.parametrize(
    ("url", "expected"),
    [
        ("https://notes.example/mcp", True),
        ("https://notes.example/mcp/session?x=../y", True),
        ("https://notes.example/mcp/%2e%2e/admin", False),
        ("https://notes.example/mcp/%2E%2E/admin", False),
        ("https://notes.example/mcp/.%2e/admin", False),
        ("https://notes.example/mcp/%2e/admin", False),
        ("https://notes.example/mcp/..%2fadmin", False),
        ("https://notes.example/mcp%2F..%2Fadmin", False),
        ("https://notes.example/mcp/a%5c..%5cadmin", False),
        ("https://notes.example/mcp/a\\..\\admin", False),
        ("https://notes.example/mcp//admin", False),
    ],
)
def test_a_path_a_proxy_could_read_differently_is_ambiguous(url: str, expected: bool) -> None:
    assert is_unambiguous_path(url) is expected


@pytest.mark.parametrize(
    ("host", "expected"),
    [
        ("notes.example", True),
        ("NOTES.example:443", True),
        ("notes.example:8443", False),
        ("other.example", False),
        ("notes.example.other.example", False),
        ("notes.example/x", False),
        ("user@notes.example", False),
        ("notes.example:bad", False),
    ],
)
def test_a_host_header_must_name_the_host_of_the_address(host: str, expected: bool) -> None:
    assert host_header_matches("https://notes.example/mcp", host) is expected


def test_endpoints_must_use_https_for_an_outside_server() -> None:
    with pytest.raises(OAuthError, match="HTTPS"):
        check_endpoint(
            "http://auth.example/token", resource_url="https://mcp.example/mcp", what="x"
        )
    assert check_endpoint(
        "https://auth.example/token", resource_url="https://mcp.example/mcp", what="x"
    )


def test_an_outside_server_cannot_point_the_hub_into_a_private_network() -> None:
    for address in ("https://10.0.0.5/token", "https://169.254.169.254/x", "https://[::1]/t"):
        with pytest.raises(OAuthError):
            check_endpoint(address, resource_url="https://mcp.example/mcp", what="x")


def test_a_server_on_this_machine_may_use_a_local_http_authorization_server() -> None:
    assert check_endpoint(
        "http://127.0.0.1:9000/token", resource_url="http://127.0.0.1:8000/mcp", what="x"
    )
    with pytest.raises(OAuthError):
        check_endpoint(
            "http://auth.example/token", resource_url="http://127.0.0.1:8000/mcp", what="x"
        )
    # Its exception is this machine, not the network it runs in.
    for address in ("https://10.0.0.5/token", "https://192.168.1.2/t", "https://[fd00::1]/t"):
        with pytest.raises(OAuthError, match="private network"):
            check_endpoint(address, resource_url="http://127.0.0.1:8000/mcp", what="x")


def _resolver(table: dict[str, list[str]]) -> oauth_protocol.Resolver:
    async def resolve(host: str, port: int) -> list[tuple[str, int]]:
        return [(address, port) for address in table[host]]

    return resolve


async def test_a_host_name_resolving_into_a_private_network_is_not_connected_to() -> None:
    """The network boundary holds for names too: an endpoint whose name
    resolves to an internal address is refused before any connection, a
    name with a public and a private answer as well. The server's own
    host, which the owner chose, is exempt."""
    table = {
        "auth.example": ["10.0.0.5"],
        "split.example": ["93.184.216.34", "192.168.1.9"],
        "public.example": ["93.184.216.34"],
        "mcp.example": ["10.1.2.3"],
        "loop.example": ["127.0.0.1"],
    }
    outside = SignInBackend(
        owner_host="mcp.example", local_resource=False, resolve=_resolver(table)
    )
    for host in ("auth.example", "split.example", "loop.example", "169.254.169.254"):
        with pytest.raises(PrivateNetworkError):
            await outside.addresses(host, 443)
    assert await outside.addresses("public.example", 443) == [("93.184.216.34", 443)]
    assert await outside.addresses("mcp.example", 443) == [("10.1.2.3", 443)]

    local = SignInBackend(owner_host="127.0.0.1", local_resource=True, resolve=_resolver(table))
    assert await local.addresses("loop.example", 80) == [("127.0.0.1", 80)]
    with pytest.raises(PrivateNetworkError):
        await local.addresses("auth.example", 443)


async def test_a_metadata_name_inside_the_network_fails_with_a_plain_reason() -> None:
    table = {"mcp.example": ["93.184.216.34"], "internal.example": ["10.0.0.5"]}
    async with sign_in_client("https://mcp.example/mcp", resolve=_resolver(table)) as client:
        with pytest.raises(OAuthError, match="private network"):
            await oauth_protocol._get_json(client, "https://internal.example/.well-known/x")  # noqa: SLF001


async def test_behind_an_outbound_proxy_the_boundary_still_holds(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """With ``HTTPS_PROXY`` set, a name that resolves into the network is
    still refused before the proxy is asked for anything (issue #1045's
    rule), and a public one is tunnelled to its checked address."""
    asked: list[str] = []

    class Recording(httpcore.AnyIOBackend):
        async def connect_tcp(self, host: str, port: int, *args: object, **kw: object) -> Any:
            asked.append(f"{host}:{port}")
            raise httpcore.ConnectError("no proxy in tests")

    monkeypatch.setenv("HTTPS_PROXY", "http://proxy.example:3128")
    monkeypatch.setattr(httpcore, "AnyIOBackend", Recording)
    table = {"mcp.example": ["93.184.216.34"], "internal.example": ["10.0.0.5"]}
    async with sign_in_client("https://mcp.example/mcp", resolve=_resolver(table)) as client:
        with pytest.raises(OAuthError, match="private network"):
            await oauth_protocol._get_json(client, "https://internal.example/.well-known/x")  # noqa: SLF001
        assert asked == []
        with pytest.raises(OAuthError, match="could not be reached"):
            await oauth_protocol._get_json(client, "https://mcp.example/.well-known/x")  # noqa: SLF001
    assert asked == ["proxy.example:3128"]


async def test_a_name_that_does_not_resolve_is_an_unreachable_server() -> None:
    """A name with no address fails like any server that cannot be reached:
    the consent screen sees no sign-in and discovery names the server,
    instead of an exception escaping from the resolver."""

    async def nowhere(host: str, port: int) -> list[tuple[str, int]]:
        raise UnresolvedHost(host)

    url = "https://mcp.nowhere.test/mcp"
    async with sign_in_client(url, resolve=nowhere) as client:
        assert await oauth_protocol.detect_sign_in(client, url) is False
        with pytest.raises(OAuthError, match="mcp.nowhere.test"):
            await oauth_protocol._get_json(client, "https://mcp.nowhere.test/.well-known/x")  # noqa: SLF001
    async with sign_in_client(url, resolve=_resolver({"mcp.nowhere.test": []})) as client:
        assert await oauth_protocol.detect_sign_in(client, url) is False


def _streaming(
    body: Callable[[], AsyncIterator[bytes]], status: int = 200, **headers: str
) -> httpx.MockTransport:
    """A server answering every request with a fresh ``body()`` stream."""

    async def answer(request: httpx.Request) -> httpx.Response:
        return httpx.Response(status, headers=headers, stream=_Stream(body()))

    return httpx.MockTransport(answer)


class _Stream(httpx.AsyncByteStream):
    def __init__(self, body: AsyncIterator[bytes]) -> None:
        self._body = body

    async def __aiter__(self) -> AsyncIterator[bytes]:
        async for chunk in self._body:
            yield chunk


async def _events_forever() -> AsyncIterator[bytes]:
    while True:
        yield b"event: ping\ndata: {}\n\n"
        await asyncio.sleep(0.05)


async def test_the_sign_in_check_does_not_wait_for_an_open_event_stream() -> None:
    """The marketplace preview needs only the status and the challenge of
    ``initialize``: a server that answers with an event stream that never
    ends does not hold it."""
    transport = _streaming(_events_forever, 200, **{"content-type": "text/event-stream"})
    began = time.monotonic()
    async with httpx.AsyncClient(transport=transport) as client:
        with pytest.raises(NotProtectedError):
            async with asyncio.timeout(5):
                await fetch_challenge(client, "https://mcp.example/mcp")
    assert time.monotonic() - began < 2


SERVER = ServerMetadata(
    issuer="https://auth.example",
    authorization_endpoint="https://auth.example/authorize",
    token_endpoint="https://auth.example/token",
    registration_endpoint="https://auth.example/register",
    scopes_supported=None,
    iss_supported=True,
    token_auth_methods=None,
)
CLIENT = ClientRegistration(
    client_id="c", client_secret=None, auth_method="none", redirect_uri="x", source="dynamic"
)


async def _endless() -> AsyncIterator[bytes]:
    while True:
        yield b"x" * 4096
        await asyncio.sleep(0)


async def test_token_and_registration_answers_are_capped_while_they_are_read() -> None:
    for status in (200, 400):
        transport = _streaming(_endless, status, **{"content-type": "application/json"})
        async with httpx.AsyncClient(transport=transport) as client:
            async with asyncio.timeout(5):
                with pytest.raises(TokenEndpointUnavailableError, match="too large"):
                    await exchange_code(
                        client,
                        SERVER,
                        CLIENT,
                        code="c",
                        code_verifier="v",
                        redirect_uri="x",
                        resource="https://mcp.example/mcp",
                        requested=(),
                        now=0.0,
                    )
                with pytest.raises(OAuthError, match="too large"):
                    await register_client(
                        client, SERVER, redirect_uri="x", client_name="palaia", loopback=True
                    )


async def _drip() -> AsyncIterator[bytes]:
    yield b"{"
    while True:
        await asyncio.sleep(0.1)
        yield b" "


async def test_every_sign_in_request_has_one_deadline_however_the_answer_is_paced(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """A server that sends a byte now and then never trips the read timeout
    of one chunk; the whole request still ends on time."""
    monkeypatch.setattr(oauth_protocol, "REQUEST_TIMEOUT", 0.5)
    monkeypatch.setattr(oauth_protocol, "TOKEN_TIMEOUT", 0.5)
    transport = _streaming(_drip, 200, **{"content-type": "application/json"})
    async with httpx.AsyncClient(transport=transport) as client, asyncio.timeout(5):
        began = time.monotonic()
        with pytest.raises(OAuthError, match="in time"):
            await oauth_protocol._get_json(client, "https://auth.example/meta")  # noqa: SLF001
        with pytest.raises(TokenEndpointUnavailableError, match="in time"):
            await exchange_code(
                client,
                SERVER,
                CLIENT,
                code="c",
                code_verifier="v",
                redirect_uri="x",
                resource="https://mcp.example/mcp",
                requested=(),
                now=0.0,
            )
        assert time.monotonic() - began < 3


async def test_a_registration_refusal_repeats_only_a_known_error_code() -> None:
    def answer(error: str) -> httpx.MockTransport:
        return httpx.MockTransport(lambda request: httpx.Response(400, json={"error": error}))

    async with httpx.AsyncClient(transport=answer("reflected-4711")) as client:
        with pytest.raises(OAuthError) as caught:
            await register_client(
                client, SERVER, redirect_uri="x", client_name="palaia", loopback=True
            )
    assert "reflected-4711" not in str(caught.value)
    assert "(400)" in str(caught.value)
    async with httpx.AsyncClient(transport=answer("invalid_redirect_uri")) as client:
        with pytest.raises(OAuthError, match="invalid_redirect_uri"):
            await register_client(
                client, SERVER, redirect_uri="x", client_name="palaia", loopback=True
            )


def test_iss_must_match_exactly_without_normalization() -> None:
    with pytest.raises(AuthorizationResponseError, match="another authorization server"):
        check_authorization_response(
            {"code": "c", "iss": ISSUER + "/"}, issuer=ISSUER, iss_supported=True
        )
    with pytest.raises(AuthorizationResponseError):
        check_authorization_response(
            {"code": "c", "iss": "HTTPS://auth.example"}, issuer=ISSUER, iss_supported=False
        )
    assert (
        check_authorization_response(
            {"code": "c", "iss": ISSUER}, issuer=ISSUER, iss_supported=True
        )
        == "c"
    )


def test_a_missing_iss_is_refused_only_where_the_server_promises_it() -> None:
    with pytest.raises(AuthorizationResponseError, match="always"):
        check_authorization_response({"code": "c"}, issuer=ISSUER, iss_supported=True)
    assert check_authorization_response({"code": "c"}, issuer=ISSUER, iss_supported=False) == "c"


def test_an_error_from_the_wrong_server_is_never_shown() -> None:
    with pytest.raises(AuthorizationResponseError) as caught:
        check_authorization_response(
            {
                "error": "access_denied",
                "error_description": "click here evil",
                "iss": "https://evil",
            },
            issuer=ISSUER,
            iss_supported=True,
        )
    assert "evil" not in str(caught.value)
    with pytest.raises(AuthorizationResponseError, match="access_denied"):
        check_authorization_response(
            {"error": "access_denied", "iss": ISSUER}, issuer=ISSUER, iss_supported=True
        )
    with pytest.raises(AuthorizationResponseError) as caught:
        check_authorization_response(
            {"error": "not-a-code-4711", "iss": ISSUER}, issuer=ISSUER, iss_supported=True
        )
    assert "not-a-code-4711" not in str(caught.value)


def test_only_the_loopback_redirect_address_is_accepted_when_pasted() -> None:
    pairs = parse_pasted_address(f"  {LOOPBACK_REDIRECT_URI}?code=abc&state=s1&iss=x  ")
    assert pairs == [("code", "abc"), ("state", "s1"), ("iss", "x")]
    # Repeated values come back as they are: the flow refuses them after it
    # has taken its state out (test_oauth_flow).
    assert parse_pasted_address(f"{LOOPBACK_REDIRECT_URI}?code=a&code=b&state=s") == [
        ("code", "a"),
        ("code", "b"),
        ("state", "s"),
    ]
    for wrong in (
        "http://evil.example:47863/palaia/oauth/callback?code=a&state=s",
        "http://127.0.0.1:47864/palaia/oauth/callback?code=a&state=s",
        "https://127.0.0.1:47863/palaia/oauth/callback?code=a&state=s",
        "http://127.0.0.1:47863/other?code=a&state=s",
        "not an address",
        # The whole address, not only host and port: no user info, no
        # fragment, no other spelling of the address.
        "http://someone@127.0.0.1:47863/palaia/oauth/callback?code=a&state=s",
        "http://someone:pw@127.0.0.1:47863/palaia/oauth/callback?code=a&state=s",
        "http://127.0.0.1:47863/palaia/oauth/callback?code=a&state=s#frag",
        "http://127.0.0.1:47863/palaia/oauth/callback?code=a&state=s#",
        "http://127.0.0.1:047863/palaia/oauth/callback?code=a&state=s",
        "http://127.0.0.1:47863/palaia/oauth/callback?code=a b&state=s",
    ):
        with pytest.raises(AuthorizationResponseError):
            parse_pasted_address(wrong)


def test_oauth_is_http_only_and_excludes_a_static_token() -> None:
    with pytest.raises(ValueError, match="both"):
        UpstreamConfig(
            key="x",
            kind="http",
            display_name="X",
            url="https://mcp.example/mcp",
            auth=UpstreamAuthConfig(secret_name="k"),
            oauth=UpstreamOAuthConfig(),
        )
    with pytest.raises(ValueError, match="oauth"):
        UpstreamConfig(
            key="x", kind="stdio", display_name="X", command="run", oauth=UpstreamOAuthConfig()
        )
    with pytest.raises(ValueError, match="scope"):
        UpstreamOAuthConfig(scopes=["has space"])
