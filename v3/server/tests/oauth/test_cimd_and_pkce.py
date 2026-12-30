"""CIMD document validation (incl. the SSRF fence) and PKCE.

The SSRF tests deliberately drive the *real* :class:`CimdFetcher`, not the
static test double: the whole security value of that class is the fetch it
refuses, so a test that stubs the transport would prove nothing about it.
Every URL used here resolves to a private, loopback or otherwise
non-public address, so nothing leaves the test machine either way.
"""

from __future__ import annotations

import logging

import pytest

from palaia_hub.oauth import OAuthError
from palaia_hub.oauth.cimd import (
    CimdFetcher,
    is_cimd_client_id,
    match_redirect_uri,
    select_token_endpoint_auth_method,
    validate_metadata,
    validate_redirect_uri,
)
from palaia_hub.oauth.pkce import challenge_for, validate_challenge, verify_verifier

from .cloud_hub import (
    CHATGPT_CLIENT_ID,
    CHATGPT_DOCUMENT,
    CHATGPT_REDIRECT_URI,
    CLAUDE_CLIENT_ID,
    CLAUDE_CODE_CLIENT_ID,
    CLAUDE_CODE_DOCUMENT,
    CLAUDE_DOCUMENT,
    CLAUDE_REDIRECT_URI,
)

CLIENT_ID = "https://client.test/app.json"
JWT_BEARER = "urn:ietf:params:oauth:grant-type:jwt-bearer"


# ----------------------------------------------------------- document shape


def test_a_well_formed_document_is_normalized() -> None:
    normalized = validate_metadata(
        {
            "client_id": CLIENT_ID,
            "client_name": "Connector",
            "redirect_uris": ["https://client.test/cb"],
            "grant_types": ["authorization_code", "refresh_token"],
            "token_endpoint_auth_method": "none",
            "some_future_member": {"ignored": True},
        },
        expected_client_id=CLIENT_ID,
    )

    assert normalized == {
        "client_id": CLIENT_ID,
        "client_name": "Connector",
        "redirect_uris": ["https://client.test/cb"],
        "grant_types": ["authorization_code", "refresh_token"],
    }


def test_a_document_claiming_another_client_id_is_refused() -> None:
    with pytest.raises(OAuthError) as excinfo:
        validate_metadata(
            {"client_id": "https://evil.test/app.json", "redirect_uris": ["https://x.test/cb"]},
            expected_client_id=CLIENT_ID,
        )

    assert excinfo.value.error == "invalid_client_metadata"


@pytest.mark.parametrize(
    "document",
    [
        "a string",
        {"client_id": CLIENT_ID},
        {"client_id": CLIENT_ID, "redirect_uris": []},
        {"client_id": CLIENT_ID, "redirect_uris": ["https://c.test/cb"] * 11},
        {"client_id": CLIENT_ID, "redirect_uris": [42]},
        {
            "client_id": CLIENT_ID,
            "redirect_uris": ["https://c.test/cb"],
            "grant_types": "authorization_code",
        },
        {
            "client_id": CLIENT_ID,
            "redirect_uris": ["https://c.test/cb"],
            "grant_types": ["client_credentials"],
        },
        {
            "client_id": CLIENT_ID,
            "redirect_uris": ["https://c.test/cb"],
            "token_endpoint_auth_method": "client_secret_post",
        },
    ],
)
def test_malformed_documents_are_refused(document: object) -> None:
    with pytest.raises(OAuthError):
        validate_metadata(document, expected_client_id=CLIENT_ID)


def test_claudes_document_is_registered_with_the_grants_palaia_gives(
    caplog: pytest.LogCaptureFixture,
) -> None:
    """Issue #705: Claude's published document lists the jwt-bearer grant
    too. It is accepted with the two grants a self-registering client gets
    (RFC 7591 §3.2.1), and the hub says what it left out."""
    with caplog.at_level(logging.INFO, logger="palaia_hub.oauth.cimd"):
        normalized = validate_metadata(dict(CLAUDE_DOCUMENT), expected_client_id=CLAUDE_CLIENT_ID)

    assert normalized == {
        "client_id": CLAUDE_CLIENT_ID,
        "client_name": "Claude",
        "redirect_uris": [CLAUDE_REDIRECT_URI],
        "grant_types": ["authorization_code", "refresh_token"],
    }
    (record,) = [r for r in caplog.records if r.name == "palaia_hub.oauth.cimd"]
    assert record.levelno == logging.INFO
    assert CLAUDE_CLIENT_ID in record.getMessage()
    assert repr(JWT_BEARER) in record.getMessage()


def test_claude_codes_document_is_accepted_as_it_is(caplog: pytest.LogCaptureFixture) -> None:
    with caplog.at_level(logging.INFO, logger="palaia_hub.oauth.cimd"):
        normalized = validate_metadata(
            dict(CLAUDE_CODE_DOCUMENT), expected_client_id=CLAUDE_CODE_CLIENT_ID
        )

    assert normalized["grant_types"] == ["authorization_code", "refresh_token"]
    assert normalized["redirect_uris"] == CLAUDE_CODE_DOCUMENT["redirect_uris"]
    assert [r for r in caplog.records if r.name == "palaia_hub.oauth.cimd"] == []


def test_chatgpts_document_is_registered_as_a_public_client() -> None:
    """Issue #726: ChatGPT's document prefers ``private_key_jwt`` but lists
    ``none`` too; it is accepted, with the grants palaia gives (#705)."""
    normalized = validate_metadata(dict(CHATGPT_DOCUMENT), expected_client_id=CHATGPT_CLIENT_ID)

    assert normalized == {
        "client_id": CHATGPT_CLIENT_ID,
        "client_name": "ChatGPT",
        "redirect_uris": [CHATGPT_REDIRECT_URI],
        "grant_types": ["authorization_code", "refresh_token"],
    }


@pytest.mark.parametrize(
    "fields",
    [
        {
            "token_endpoint_auth_methods_supported": ["none", "private_key_jwt"],
            "token_endpoint_auth_method": "private_key_jwt",
        },
        {"token_endpoint_auth_methods_supported": ["private_key_jwt", "none"]},
        {"token_endpoint_auth_methods_supported": ["none"]},
        {"token_endpoint_auth_method": "none"},
        {},
        {"token_endpoint_auth_method": None},
    ],
    ids=["chatgpt", "none-second", "none-only", "singular-none", "neither", "singular-null"],
)
def test_a_document_that_can_use_none_is_a_public_client(fields: dict[str, object]) -> None:
    """draft-ietf-oauth-client-id-metadata-document-03 §5: the list counts,
    the singular field only without it, and neither means ``none``."""
    assert select_token_endpoint_auth_method(fields) == "none"


@pytest.mark.parametrize(
    "fields",
    [
        {"token_endpoint_auth_methods_supported": ["private_key_jwt"]},
        {
            "token_endpoint_auth_methods_supported": ["private_key_jwt"],
            "token_endpoint_auth_method": "none",
        },
        {"token_endpoint_auth_methods_supported": []},
        {"token_endpoint_auth_methods_supported": ["client_secret_basic", "tls_client_auth"]},
        {"token_endpoint_auth_method": "private_key_jwt"},
        {"token_endpoint_auth_method": "client_secret_post"},
    ],
    ids=[
        "private-key-jwt-only",
        "list-wins-over-singular",
        "empty-list",
        "secret-and-mtls",
        "singular-private-key-jwt",
        "singular-secret",
    ],
)
def test_a_document_offering_no_supported_method_is_refused(fields: dict[str, object]) -> None:
    with pytest.raises(OAuthError) as excinfo:
        select_token_endpoint_auth_method(fields)

    assert excinfo.value.error == "invalid_client"


@pytest.mark.parametrize(
    "fields",
    [
        {"token_endpoint_auth_methods_supported": "none"},
        {"token_endpoint_auth_methods_supported": ["none", 42]},
        {"token_endpoint_auth_methods_supported": ["none", ""]},
        {"token_endpoint_auth_method": ["none"]},
    ],
)
def test_malformed_auth_method_fields_are_refused(fields: dict[str, object]) -> None:
    with pytest.raises(OAuthError) as excinfo:
        select_token_endpoint_auth_method(fields)

    assert excinfo.value.error == "invalid_client_metadata"


@pytest.mark.parametrize(
    "grant_types",
    [
        ["refresh_token"],
        [JWT_BEARER],
        ["refresh_token", JWT_BEARER],
        ["client_credentials"],
        ["implicit", "password"],
    ],
)
def test_a_document_without_the_code_grant_is_refused(grant_types: list[str]) -> None:
    """Nothing to narrow to: this hub signs AI apps in with the code flow."""
    with pytest.raises(OAuthError) as excinfo:
        validate_metadata(
            {**CLAUDE_DOCUMENT, "grant_types": grant_types}, expected_client_id=CLAUDE_CLIENT_ID
        )

    assert excinfo.value.error == "invalid_client_metadata"
    assert "authorization_code" in excinfo.value.description


@pytest.mark.parametrize(
    "grant_types", [["authorization_code", 42], ["authorization_code", ""], [None]]
)
def test_a_grant_type_that_is_not_a_string_is_refused(grant_types: list[object]) -> None:
    with pytest.raises(OAuthError) as excinfo:
        validate_metadata(
            {**CLAUDE_DOCUMENT, "grant_types": grant_types}, expected_client_id=CLAUDE_CLIENT_ID
        )

    assert excinfo.value.error == "invalid_client_metadata"


def test_the_log_line_about_left_out_grants_stays_bounded(
    caplog: pytest.LogCaptureFixture,
) -> None:
    """The grant type strings are an unauthenticated caller's: no line break
    of theirs reaches the log, and a flood of them makes no huge line."""
    flood = [
        "authorization_code",
        "evil\nINFO forged line",
        *[f"{i}" + "x" * 5000 for i in range(50)],
    ]
    with caplog.at_level(logging.INFO, logger="palaia_hub.oauth.cimd"):
        validate_metadata(
            {**CLAUDE_DOCUMENT, "grant_types": flood}, expected_client_id=CLAUDE_CLIENT_ID
        )

    (record,) = [r for r in caplog.records if r.name == "palaia_hub.oauth.cimd"]
    message = record.getMessage()
    assert "\n" not in message
    assert len(message) < 1000
    assert "and 46 more" in message


def test_a_long_client_name_is_truncated_rather_than_rejected() -> None:
    normalized = validate_metadata(
        {"client_id": CLIENT_ID, "client_name": "x" * 5000, "redirect_uris": ["https://c.test/cb"]},
        expected_client_id=CLIENT_ID,
    )

    assert len(str(normalized["client_name"])) == 200


# ---------------------------------------------------------------- redirects


@pytest.mark.parametrize(
    "uri",
    [
        "https://client.test/cb",
        "http://127.0.0.1:1234/cb",
        "http://localhost:1234/cb",
        "http://[::1]:1234/cb",
    ],
)
def test_acceptable_redirect_uris(uri: str) -> None:
    assert validate_redirect_uri(uri) == uri


@pytest.mark.parametrize(
    "uri",
    [
        "http://client.test/cb",
        "https://client.test/cb#frag",
        "/relative/cb",
        "javascript:alert(1)",
        "ftp://client.test/cb",
    ],
)
def test_unacceptable_redirect_uris(uri: str) -> None:
    with pytest.raises(OAuthError):
        validate_redirect_uri(uri)


def test_redirect_matching_is_exact_never_prefix() -> None:
    registered = ("https://client.test/cb",)

    assert match_redirect_uri(registered, "https://client.test/cb") == "https://client.test/cb"
    for attempt in (
        "https://client.test/cb/../evil",
        "https://client.test/cb?next=https://evil.test",
        "https://client.test/cbevil",
        "https://client.test/CB",
    ):
        with pytest.raises(OAuthError):
            match_redirect_uri(registered, attempt)


def test_loopback_redirects_match_ignoring_only_the_port() -> None:
    """RFC 8252 §7.3 (issue #233): an http loopback redirect URI picks its
    port at request time, so the port — and nothing else — is ignored."""
    registered = ("http://localhost/callback", "http://127.0.0.1/callback")

    for presented in (
        "http://localhost:49152/callback",
        "http://localhost:/callback",  # the empty-port form Claude Code sends
        "http://127.0.0.1:8123/callback",
        "http://localhost/callback",
    ):
        assert match_redirect_uri(registered, presented) == presented

    for attempt in (
        "http://localhost:49152/other",  # different path
        "http://localhost:49152/callback?x=1",  # different query
        "http://[::1]:49152/callback",  # a loopback host the client never registered
        "http://192.168.1.10:49152/callback",  # not loopback at all
        "https://localhost:49152/callback",  # exemption is http-only
        "http://localhost:49152/callback#frag",  # fragments are never valid
    ):
        with pytest.raises(OAuthError):
            match_redirect_uri(registered, attempt)


def test_loopback_port_exemption_never_applies_to_https_registrations() -> None:
    """A registered https URI (even on a loopback name) keeps exact matching."""
    registered = ("https://localhost/callback",)
    with pytest.raises(OAuthError):
        match_redirect_uri(registered, "http://localhost:49152/callback")


@pytest.mark.parametrize(
    "uri",
    [
        "https://app.test@other.test/cb",
        "https://app.test:443@other.test/cb",
        "http://127.0.0.1@localhost/cb",
        "https://other.test\\@app.test/cb",
        "https://:443/cb",
    ],
)
def test_a_return_address_names_its_host_and_nothing_else(uri: str) -> None:
    with pytest.raises(OAuthError):
        validate_redirect_uri(uri)


# --------------------------------------------------------------- SSRF fence


@pytest.mark.parametrize(
    "client_id",
    ["http://client.test/app.json", "https://client.test/app.json#frag", "not-a-url", ""],
)
def test_only_https_fragmentless_urls_count_as_cimd_ids(client_id: str) -> None:
    assert is_cimd_client_id(client_id) is False


@pytest.mark.anyio
@pytest.mark.parametrize(
    "client_id",
    [
        "http://169.254.169.254/latest/meta-data/",  # cloud metadata, plain http
        "https://127.0.0.1/app.json",  # loopback
        "https://localhost/app.json",
        "https://10.0.0.1/app.json",  # RFC1918
        "https://192.168.1.1/app.json",
        "https://[::1]/app.json",
        "file:///etc/passwd",
    ],
)
async def test_the_real_fetcher_refuses_ssrf_targets(client_id: str) -> None:
    with pytest.raises(OAuthError) as excinfo:
        await CimdFetcher().fetch(client_id)

    assert excinfo.value.error == "invalid_client_metadata"
    # The message must not echo anything about the target beyond the rule.
    assert client_id not in excinfo.value.description


# --------------------------------------------------------------------- PKCE


def test_a_valid_s256_pair_verifies() -> None:
    verifier = "a" * 43
    challenge = challenge_for(verifier)

    assert validate_challenge(challenge, "S256") == challenge
    verify_verifier(verifier, challenge)  # does not raise


def test_plain_is_refused_not_downgraded() -> None:
    with pytest.raises(OAuthError) as excinfo:
        validate_challenge("x" * 43, "plain")

    assert excinfo.value.error == "invalid_request"
    assert "plain" in excinfo.value.description


def test_a_missing_or_malformed_challenge_is_refused() -> None:
    with pytest.raises(OAuthError):
        validate_challenge(None, "S256")
    with pytest.raises(OAuthError):
        validate_challenge("too-short", "S256")
    with pytest.raises(OAuthError):
        validate_challenge("!" * 43, "S256")


def test_the_challenge_method_may_be_omitted_and_defaults_to_s256() -> None:
    challenge = challenge_for("b" * 50)

    assert validate_challenge(challenge, None) == challenge


@pytest.mark.parametrize("verifier", [None, "", "short", "x" * 129, "bad chars here" * 5])
def test_a_malformed_verifier_is_invalid_grant(verifier: str | None) -> None:
    with pytest.raises(OAuthError) as excinfo:
        verify_verifier(verifier, challenge_for("a" * 43))

    assert excinfo.value.error == "invalid_grant"


def test_a_wrong_verifier_is_invalid_grant() -> None:
    with pytest.raises(OAuthError) as excinfo:
        verify_verifier("b" * 43, challenge_for("a" * 43))

    assert excinfo.value.error == "invalid_grant"
