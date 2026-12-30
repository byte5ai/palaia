"""OAuth Client ID Metadata Documents — the registration path MCP recommends.

Facts this module is built on (``v3/research/mcp-landscape-2026.md`` §1):
MCP 2025-11-25 introduced **CIMD** as the recommended client registration
mechanism, and MCP 2026-07-28 **deprecated RFC 7591 Dynamic Client
Registration** in its favour. A CIMD client's ``client_id`` *is* an https URL
that resolves to a JSON metadata document describing the client; there is no
registration request, so there is no registration table to fill up with a
fresh row on every reconnect (which is the disease
:meth:`palaia_hub.oauth.store.OAuthStore.prune_clients` treats on the DCR
side).

**The whole security surface here is one outbound fetch of a URL an
unauthenticated caller chose**, so it is server-side request forgery bait.
The fetch therefore goes through fastmcp's own
:func:`fastmcp.server.auth.ssrf.ssrf_safe_fetch` rather than a plain
``httpx.get``: HTTPS only, DNS resolved and the resulting IP validated
against private/loopback/link-local/CGNAT ranges, the connection made to
that pinned IP (so a rebind between check and connect cannot redirect it),
redirects disabled, response size capped, overall timeout enforced. That is
the same hardened path fastmcp uses for untrusted JWKS URIs; reusing it
beats writing a second one here.

**Validation is strict and closed.** A document is accepted only if it is a
JSON object whose ``client_id`` equals the URL it was fetched from
exactly — otherwise a document could claim someone else's identity — and
whose redirect URIs, grant types and auth method all pass the checks below.
Unknown members are ignored rather than rejected (the document format is
allowed to grow), but nothing unknown is ever *used*. The same goes for
grant types (issue #705): a client may list more than this hub grants a
self-registering client — Claude's own document lists
``urn:ietf:params:oauth:grant-type:jwt-bearer`` — and is registered with
the ones it is allowed (:func:`narrow_grant_types`), the way RFC 7591
§3.2.1 lets a server replace requested metadata. Nothing outside
:data:`ALLOWED_GRANT_TYPES` is ever stored, so nothing outside it can be
used at the token endpoint.

Token endpoint authentication works the same way (issue #726): a client
lists the methods it can use in ``token_endpoint_auth_methods_supported``,
and this hub, which signs a self-registering client in as a public client,
accepts it when that list includes ``none``
(:func:`select_token_endpoint_auth_method`). ChatGPT's document lists
``none`` and ``private_key_jwt`` and prefers the second; it is registered
as a public client, and the token endpoint refuses any client
authentication from it.
"""

from __future__ import annotations

import asyncio
import json
import logging
from collections.abc import Sequence
from typing import Any
from urllib.parse import urlsplit

import httpx
from fastmcp.server.auth.ssrf import (
    SSRFError,
    SSRFFetchError,
    format_ip_for_url,
    ssrf_safe_fetch,
    validate_url,
)

from ..i18n import define_messages
from ..netroute.transport import hub_route, routed_client
from ..security.bounded_fetch import ResponseTooLargeError, send_bounded
from .errors import OAuthError

logger = logging.getLogger("palaia_hub.oauth.cimd")

#: What a person reads on the authorization error page (issue 718).
_T = define_messages(
    "oauth.cimd",
    {
        "en": {
            "url_not_https": "a client-id metadata document URL must be https with no fragment.",
            "fetch_unsafe": (
                "the client-id metadata document could not be fetched safely (it must be a "
                "publicly reachable https URL)."
            ),
            "not_json": "the client-id metadata document is not valid JSON.",
            "redirect_mismatch": (
                "the redirect_uri does not exactly match one this client registered."
            ),
        },
        "de": {
            "url_not_https": (
                "Die URL eines Client-ID-Metadatendokuments muss https sein und darf kein "
                "Fragment haben."
            ),
            "fetch_unsafe": (
                "Das Client-ID-Metadatendokument ließ sich nicht sicher abrufen (es muss unter "
                "einer öffentlich erreichbaren https-URL liegen)."
            ),
            "not_json": "Das Client-ID-Metadatendokument ist kein gültiges JSON.",
            "redirect_mismatch": (
                "Die redirect_uri stimmt mit keiner überein, die dieser Client registriert hat."
            ),
        },
        "es": {
            "url_not_https": (
                "La URL de un documento de metadatos de client-id debe ser https y sin fragmento."
            ),
            "fetch_unsafe": (
                "No se pudo obtener de forma segura el documento de metadatos de client-id "
                "(debe estar en una URL https accesible públicamente)."
            ),
            "not_json": "El documento de metadatos de client-id no es JSON válido.",
            "redirect_mismatch": (
                "El redirect_uri no coincide exactamente con ninguno de los que registró este "
                "cliente."
            ),
        },
        "fr": {
            "url_not_https": (
                "L'URL d'un document de métadonnées client-id doit être en https, sans fragment."
            ),
            "fetch_unsafe": (
                "Le document de métadonnées client-id n'a pas pu être récupéré en toute "
                "sécurité (il doit se trouver à une URL https accessible publiquement)."
            ),
            "not_json": "Le document de métadonnées client-id n'est pas du JSON valide.",
            "redirect_mismatch": (
                "Le redirect_uri ne correspond exactement à aucun de ceux que ce client a "
                "enregistrés."
            ),
        },
        "it": {
            "url_not_https": (
                "L'URL di un documento di metadati client-id deve essere https, senza frammento."
            ),
            "fetch_unsafe": (
                "Non è stato possibile recuperare in modo sicuro il documento di metadati "
                "client-id (deve trovarsi a un URL https raggiungibile pubblicamente)."
            ),
            "not_json": "Il documento di metadati client-id non è un JSON valido.",
            "redirect_mismatch": (
                "Il redirect_uri non corrisponde esattamente a nessuno di quelli registrati da "
                "questo client."
            ),
        },
    },
)

#: Cap on the metadata document body. A client description is a few hundred
#: bytes; anything larger is either a mistake or an attempt to make the hub
#: chew through a large response.
MAX_DOCUMENT_BYTES = 16384

FETCH_TIMEOUT_SECONDS = 10.0
OVERALL_TIMEOUT_SECONDS = 20.0

#: The grant types a self-registering (CIMD or DCR) client is registered
#: with, at most. ``client_credentials`` is deliberately absent: machine
#: identities are admin-provisioned only (MASTERPLAN §5.5), and a
#: self-registering client must never be able to talk itself into one.
#: Anything else a client lists is left out of its registration
#: (:func:`narrow_grant_types`), never stored.
ALLOWED_GRANT_TYPES = ("authorization_code", "refresh_token")

#: The grant a self-registering client cannot do without: this hub signs
#: interactive clients in with the authorization code flow (+ PKCE) only.
REQUIRED_GRANT_TYPE = "authorization_code"

#: The one token endpoint authentication method a self-registering client
#: is registered with: none, a public client that proves itself with PKCE.
#: A metadata document is public, so it can carry no shared secret, and
#: this hub implements no key-based client authentication
#: (``private_key_jwt``).
PUBLIC_CLIENT_AUTH_METHOD = "none"

#: How many ignored grant types one log line names, and how much of each.
#: The values come from an unauthenticated caller, so the line stays bounded.
_LOGGED_GRANTS = 5
_LOGGED_GRANT_CHARS = 100

MAX_REDIRECT_URIS = 10
MAX_CLIENT_NAME_CHARS = 200


def is_cimd_client_id(client_id: str) -> bool:
    """Is ``client_id`` shaped like a Client ID Metadata Document URL?

    Only ``https`` counts. An http URL would make the document — and
    therefore the client's declared redirect URIs — trivially forgeable in
    transit, and ``ssrf_safe_fetch`` refuses it anyway.
    """
    parts = urlsplit(client_id)
    return parts.scheme == "https" and bool(parts.netloc) and not parts.fragment


def validate_redirect_uri(uri: str) -> str:
    """Validate one redirect URI, returning it unchanged.

    Accepts https anywhere, and http **only** on a loopback host — the
    native/CLI client case OAuth 2.1 §10.3.3 explicitly allows (a desktop
    client listening on ``http://127.0.0.1:<port>/callback``). Anything else,
    including a fragment (RFC 6749 §3.1.2 forbids one) or a non-loopback
    http URL, is rejected.
    """
    parts = urlsplit(uri)
    if parts.fragment:
        raise OAuthError(
            "invalid_redirect_uri",
            "a redirect_uri must not contain a fragment (RFC 6749 §3.1.2).",
        )
    if not parts.netloc:
        raise OAuthError("invalid_redirect_uri", "a redirect_uri must be an absolute URL.")
    # Browsers read "\\" as "/", so the host they open would not be the one shown.
    if "@" in parts.netloc or "\\" in uri or not parts.hostname:
        raise OAuthError(
            "invalid_redirect_uri",
            "a redirect_uri must name a host, without a user name or a backslash.",
        )
    if parts.scheme == "https":
        return uri
    if parts.scheme == "http" and parts.hostname in ("127.0.0.1", "::1", "localhost"):
        return uri
    raise OAuthError(
        "invalid_redirect_uri",
        "a redirect_uri must use https, or http on a loopback host for a native "
        "client (OAuth 2.1 §10.3.3).",
    )


def narrow_grant_types(declared: Any) -> tuple[tuple[str, ...], tuple[str, ...]]:
    """Split a client's declared ``grant_types`` into kept and ignored ones.

    Returns ``(kept, ignored)``: ``kept`` is the declared grant types this
    hub grants a self-registering client (:data:`ALLOWED_GRANT_TYPES`), in
    the client's order, de-duplicated; ``ignored`` is everything else it
    listed. An omitted or empty list means the hub's default,
    ``authorization_code`` + ``refresh_token``.

    RFC 7591 §3.2.1 lets the server replace requested client metadata
    values, and clients do list grants a hub need not offer them — Claude's
    published document lists ``urn:ietf:params:oauth:grant-type:jwt-bearer``
    next to the two it uses here. Refusing such a client outright locked
    Claude out (issue #705); registering it with only ``kept`` keeps the
    fence, because nothing else is ever stored, and the token endpoint
    gives a self-registering client no grant beyond these two: it refuses
    every other grant type, and ``client_credentials`` needs an
    operator-provisioned machine client with its secret. Within the two,
    the token endpoint issues and accepts a refresh token only when ``kept``
    includes ``refresh_token`` (issue #717) — which the default does, so a
    client that lists no grant types still refreshes.

    Raises:
        OAuthError: ``invalid_client_metadata`` when ``grant_types`` is not
            a list of non-empty strings, or when ``authorization_code`` is
            not among them — such a client could never sign in here.
    """
    if not declared:
        return ALLOWED_GRANT_TYPES, ()
    if not isinstance(declared, list):
        raise OAuthError("invalid_client_metadata", "'grant_types' must be a list.")
    grants = tuple(dict.fromkeys(_as_str(grant, "grant_types") for grant in declared))
    kept = tuple(grant for grant in grants if grant in ALLOWED_GRANT_TYPES)
    ignored = tuple(grant for grant in grants if grant not in ALLOWED_GRANT_TYPES)
    if REQUIRED_GRANT_TYPE not in kept:
        raise OAuthError(
            "invalid_client_metadata",
            "a self-registering client must use the 'authorization_code' grant: this "
            "hub signs AI apps in with the authorization code flow and PKCE. "
            "Machine-to-machine credentials are provisioned by the hub's operator, "
            "never requested.",
        )
    return kept, ignored


def log_ignored_grant_types(client_id: str, kept: Sequence[str], ignored: Sequence[str]) -> None:
    """Say, at INFO, which declared grant types a registration left out.

    Names the client and the grant type strings only — no credential is
    involved in a registration. The strings are the caller's, so each is
    ``repr``-quoted (no line breaks reach the log) and the line is capped.
    """
    if not ignored:
        return
    shown = ", ".join(repr(grant[:_LOGGED_GRANT_CHARS]) for grant in ignored[:_LOGGED_GRANTS])
    more = len(ignored) - _LOGGED_GRANTS
    logger.info(
        "client %s also listed grant types this hub does not give a self-registering "
        "client; registered it with %s only (left out: %s%s)",
        client_id,
        ", ".join(kept),
        shown,
        f" and {more} more" if more > 0 else "",
    )


def select_token_endpoint_auth_method(document: dict[str, Any]) -> str:
    """Pick how a metadata document's client authenticates at the token endpoint.

    The rules of draft-ietf-oauth-client-id-metadata-document-03 §5:
    ``token_endpoint_auth_methods_supported`` lists every method the client
    can use, and the server picks one it supports without treating the rest
    as an error. Only when that list is absent does the singular
    ``token_endpoint_auth_method`` count, and a document carrying neither
    means ``none``. This hub supports :data:`PUBLIC_CLIENT_AUTH_METHOD`
    only, so that is the one answer.

    ChatGPT's document lists ``["none", "private_key_jwt"]`` and names
    ``private_key_jwt`` as its singular preference. ChatGPT picks from the
    intersection with this hub's advertised
    ``token_endpoint_auth_methods_supported``, which holds no
    ``private_key_jwt``, so it signs in as a public client (issue #726).

    Raises:
        OAuthError: ``invalid_client_metadata`` when a field is malformed;
            ``invalid_client`` when the document offers no method this hub
            supports (draft §5) — a client that can only authenticate with
            a key or a secret cannot sign in here.
    """
    methods = document.get("token_endpoint_auth_methods_supported")
    if methods is not None:
        if not isinstance(methods, list):
            raise OAuthError(
                "invalid_client_metadata",
                "'token_endpoint_auth_methods_supported' must be a list.",
            )
        offered = [_as_str(method, "token_endpoint_auth_methods_supported") for method in methods]
    else:
        single = document.get("token_endpoint_auth_method")
        offered = [
            PUBLIC_CLIENT_AUTH_METHOD
            if single is None
            else _as_str(single, "token_endpoint_auth_method")
        ]
    if PUBLIC_CLIENT_AUTH_METHOD not in offered:
        raise OAuthError(
            "invalid_client",
            "this hub signs an AI app in as a public client, with PKCE instead of a "
            "secret or key, and the client's metadata document does not offer that: "
            "it must list 'none' in 'token_endpoint_auth_methods_supported' (or, "
            "without that list, declare 'token_endpoint_auth_method' 'none').",
        )
    return PUBLIC_CLIENT_AUTH_METHOD


def validate_metadata(document: Any, *, expected_client_id: str) -> dict[str, Any]:
    """Validate a parsed CIMD document against ``expected_client_id``.

    Returns a normalized dict with exactly the members this hub uses:
    ``client_id``, ``client_name``, ``redirect_uris``, ``grant_types``.
    ``grant_types`` is the narrowed list (:func:`narrow_grant_types`); what
    was left out is logged. The client is always a public client
    (:func:`select_token_endpoint_auth_method`), so no auth method is
    returned: none is the only one there is.

    Raises:
        OAuthError: ``invalid_client_metadata`` (or ``invalid_redirect_uri``)
            for anything malformed; ``invalid_client`` when the document
            offers no token endpoint authentication method this hub supports.
    """
    if not isinstance(document, dict):
        raise OAuthError(
            "invalid_client_metadata",
            "the client-id metadata document must be a JSON object.",
        )
    declared = document.get("client_id")
    if declared != expected_client_id:
        # A document that names a different client_id is either misconfigured
        # or trying to be issued tokens under someone else's identity.
        raise OAuthError(
            "invalid_client_metadata",
            "the metadata document's 'client_id' must equal the URL it was fetched from.",
        )
    redirect_uris = document.get("redirect_uris")
    if not isinstance(redirect_uris, list) or not redirect_uris:
        raise OAuthError(
            "invalid_client_metadata",
            "the metadata document must list at least one 'redirect_uris' entry.",
        )
    if len(redirect_uris) > MAX_REDIRECT_URIS:
        raise OAuthError(
            "invalid_client_metadata",
            f"a client may declare at most {MAX_REDIRECT_URIS} redirect URIs.",
        )
    validated = [validate_redirect_uri(_as_str(uri, "redirect_uris")) for uri in redirect_uris]

    grant_types, ignored = narrow_grant_types(document.get("grant_types"))

    # The client is registered as a public client, whatever else it offers:
    # its row carries no secret, and the token endpoint refuses any client
    # authentication on the code and refresh grants.
    select_token_endpoint_auth_method(document)

    name = document.get("client_name") or expected_client_id
    client_name = _as_str(name, "client_name")[:MAX_CLIENT_NAME_CHARS]

    log_ignored_grant_types(expected_client_id, grant_types, ignored)
    return {
        "client_id": expected_client_id,
        "client_name": client_name,
        "redirect_uris": validated,
        "grant_types": list(grant_types),
    }


def _as_str(value: Any, field: str) -> str:
    if not isinstance(value, str) or not value:
        raise OAuthError("invalid_client_metadata", f"'{field}' must contain non-empty strings.")
    return value


class CimdFetcher:
    """Fetches and validates Client ID Metadata Documents, SSRF-safely.

    A separate object (rather than a module function) purely so tests and
    offline deployments can substitute one — see
    :class:`StaticCimdFetcher`. The production implementation has no
    configuration to get wrong.
    """

    async def fetch(self, client_id: str) -> dict[str, Any]:
        """Fetch and validate the document at ``client_id``.

        Raises:
            OAuthError: ``invalid_client_metadata`` when the URL cannot be
                fetched safely, is not JSON, or fails validation. The
                description never echoes the response body — a client could
                otherwise use the hub as a reflector for arbitrary content.
        """
        if not is_cimd_client_id(client_id):
            raise OAuthError("invalid_client_metadata", _T.later("url_not_https"))
        try:
            body = await fetch_document(client_id)
        except (SSRFError, SSRFFetchError) as exc:
            logger.info("refused to fetch client-id metadata document: %s", type(exc).__name__)
            raise OAuthError("invalid_client_metadata", _T.later("fetch_unsafe")) from exc
        try:
            document = json.loads(body)
        except json.JSONDecodeError as exc:
            raise OAuthError("invalid_client_metadata", _T.later("not_json")) from exc
        return validate_metadata(document, expected_client_id=client_id)


async def fetch_document(url: str) -> bytes:
    """The body at ``url``, fetched SSRF-safely along the hub's network route.

    On the direct route this is fastmcp's ``ssrf_safe_fetch``, unchanged. On
    another route (SPEC-709) the same check comes first, fastmcp's own
    ``validate_url`` (https, and every address the name resolves to is
    public), and the request is the one ``ssrf_safe_fetch`` makes: to each
    checked address in turn, ``Host`` and TLS name pinned to the URL's
    host, no redirect, the same size cap and deadlines, only through the
    route gateway's tunnel to that address.

    Raises:
        SSRFError: the URL failed the check; nothing was sent.
        SSRFFetchError: no checked address answered with the document.
    """
    if hub_route().kind == "direct":
        return await ssrf_safe_fetch(
            url,
            max_size=MAX_DOCUMENT_BYTES,
            timeout=FETCH_TIMEOUT_SECONDS,
            overall_timeout=OVERALL_TIMEOUT_SECONDS,
        )
    validated = await validate_url(url)
    targets: list[tuple[str, dict[str, str], dict[str, str]]] = [
        (
            f"https://{format_ip_for_url(ip)}:{validated.port}{validated.path}",
            {"Host": validated.hostname},
            {"sni_hostname": validated.hostname},
        )
        for ip in validated.resolved_ips
    ] or [(url, {}, {})]  # FASTMCP_SSRF_TRUST_PROXY: the proxy resolves the name.
    last: Exception | None = None
    try:
        async with (
            asyncio.timeout(OVERALL_TIMEOUT_SECONDS),
            routed_client(timeout=FETCH_TIMEOUT_SECONDS, follow_redirects=False) as client,
        ):
            for target, headers, extensions in targets:
                try:
                    response = await send_bounded(
                        client,
                        "GET",
                        target,
                        max_bytes=MAX_DOCUMENT_BYTES,
                        error_body=False,
                        headers=headers,
                        extensions=extensions,
                    )
                except httpx.HTTPError as exc:
                    last = exc
                    continue
                if response.status_code != 200:
                    raise SSRFFetchError(f"HTTP {response.status_code} fetching {url}")
                return response.content
    except TimeoutError as exc:
        raise SSRFFetchError(f"Overall timeout exceeded: {url}") from exc
    except ResponseTooLargeError as exc:
        raise SSRFFetchError(f"Response too large (max {MAX_DOCUMENT_BYTES})") from exc
    raise SSRFFetchError(f"Error fetching {url}: {last}") from last


class StaticCimdFetcher(CimdFetcher):
    """A :class:`CimdFetcher` serving documents from memory, for tests.

    Exists so the CIMD *flow* can be exercised without an outbound network
    call. It performs the same :func:`validate_metadata` checks as the real
    fetcher — only the transport is replaced, so a test cannot accidentally
    prove that validation it skipped works.
    """

    def __init__(self, documents: dict[str, Any] | None = None) -> None:
        self.documents: dict[str, Any] = dict(documents or {})

    async def fetch(self, client_id: str) -> dict[str, Any]:
        if not is_cimd_client_id(client_id):
            raise OAuthError(
                "invalid_client_metadata",
                "a client-id metadata document URL must be https with no fragment.",
            )
        if client_id not in self.documents:
            raise OAuthError(
                "invalid_client_metadata",
                "the client-id metadata document could not be fetched.",
            )
        return validate_metadata(self.documents[client_id], expected_client_id=client_id)


#: Hosts the loopback-port exemption below applies to. The RFC names the
#: loopback IP literals; ``localhost`` is included because real native
#: clients (Claude Code's published CIMD document among them) register it,
#: and :func:`validate_redirect_uri` already accepts it as loopback.
_LOOPBACK_HOSTS = ("127.0.0.1", "::1", "localhost")


def match_redirect_uri(registered: Sequence[str], presented: str) -> str:
    """Return ``presented`` if it matches a registered redirect URI.

    Exact string comparison, deliberately: prefix or "same origin" matching
    is how open redirectors get built, and OAuth 2.1 §4.1.3 requires exact
    matching for this reason.

    One spec-mandated carve-out (RFC 8252 §7.3, folded into OAuth 2.1
    §10.3.3, issue #233): a native client redirecting to an ``http``
    loopback URI picks an **ephemeral port at request time**, so for those
    URIs — and only those — the port is ignored. Everything else must still
    agree exactly: scheme (``http``), hostname (the same loopback name, no
    cross-host equivalence), path, query, and no fragment. Without this,
    a client whose registered loopback URI carries no port (Claude Code's
    default CIMD registration) can never complete a login.

    Raises:
        OAuthError: ``invalid_redirect_uri`` on any mismatch.
    """
    if presented in registered:
        return presented
    if _matches_loopback_port_variant(registered, presented):
        return presented
    raise OAuthError("invalid_redirect_uri", _T.later("redirect_mismatch"))


def _matches_loopback_port_variant(registered: Sequence[str], presented: str) -> bool:
    """RFC 8252 §7.3: match an http-loopback URI ignoring only its port."""
    parts = urlsplit(presented)
    if parts.scheme != "http" or parts.hostname not in _LOOPBACK_HOSTS or parts.fragment:
        return False
    for candidate in registered:
        known = urlsplit(candidate)
        if (
            known.scheme == "http"
            and known.hostname == parts.hostname
            and known.path == parts.path
            and known.query == parts.query
            and not known.fragment
        ):
            return True
    return False


__all__ = [
    "ALLOWED_GRANT_TYPES",
    "MAX_DOCUMENT_BYTES",
    "PUBLIC_CLIENT_AUTH_METHOD",
    "REQUIRED_GRANT_TYPE",
    "CimdFetcher",
    "StaticCimdFetcher",
    "fetch_document",
    "is_cimd_client_id",
    "log_ignored_grant_types",
    "match_redirect_uri",
    "narrow_grant_types",
    "select_token_endpoint_auth_method",
    "validate_metadata",
    "validate_redirect_uri",
]
