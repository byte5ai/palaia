"""SPEC-706: the protocol checks that need no server — challenges, addresses,
the authorization response and the pasted address."""

from __future__ import annotations

import pytest

from palaia_hub.upstream.models import UpstreamAuthConfig, UpstreamConfig, UpstreamOAuthConfig
from palaia_hub.upstream.oauth import LOOPBACK_REDIRECT_URI, parse_pasted_address
from palaia_hub.upstream.oauth_protocol import (
    AuthorizationResponseError,
    OAuthError,
    check_authorization_response,
    check_endpoint,
    parse_challenge,
    resource_matches,
)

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
    ],
)
def test_resource_metadata_must_describe_this_server(
    resource: str, server: str, expected: bool
) -> None:
    assert resource_matches(resource, server) is expected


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


def test_only_the_loopback_redirect_address_is_accepted_when_pasted() -> None:
    params = parse_pasted_address(f"  {LOOPBACK_REDIRECT_URI}?code=abc&state=s1&iss=x  ")
    assert params == {"code": "abc", "state": "s1", "iss": "x"}
    for wrong in (
        "http://evil.example:47863/palaia/oauth/callback?code=a&state=s",
        "http://127.0.0.1:47864/palaia/oauth/callback?code=a&state=s",
        "https://127.0.0.1:47863/palaia/oauth/callback?code=a&state=s",
        "http://127.0.0.1:47863/other?code=a&state=s",
        "not an address",
    ):
        with pytest.raises(AuthorizationResponseError):
            parse_pasted_address(wrong)
    with pytest.raises(AuthorizationResponseError, match="twice"):
        parse_pasted_address(f"{LOOPBACK_REDIRECT_URI}?code=a&state=s&state=t")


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
