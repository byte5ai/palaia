"""The credential gateway (SPEC-705 "The gateway (hub)").

One component, used by every way in (a device's ``palaia run`` through
``/gateway/v1/forward``, an AI app through ``palaia_api_request``). For each
request it does the seven steps of the SPEC:

1. **Caller and grant.** The caller (a device, an AI-app profile) was
   identified before this module is reached; only credentials granted to it
   are considered.
2. **Binding.** Host (exact, HTTPS, port 443) and path prefix must match a
   granted credential's binding; anything else is refused, never forwarded
   with a credential. The host's addresses are checked when the gateway
   connects, and it connects to exactly the address it checked: one on a
   private network only for a credential the owner allowed there
   (:mod:`palaia_hub.credentials.addresses`). Among several matches the longest path prefix wins,
   then the one whose placeholder the request carries; otherwise
   ``ambiguous``.
3. **Rules.** The most specific rule decides: allow, block, or allow up to N
   per day (counted per credential and rule).
4. **Insertion.** Every header form of the credential the request carries is
   replaced with the real value (``Authorization: Key …`` from Higgsfield's
   Python SDK, ``hf-api-key``/``hf-secret`` from its JavaScript SDK); when it
   carries none, the binding's first form is inserted. A query form replaces
   its parameter. The request goes out over HTTPS; its body and the response
   body are streamed, within the credential's size limit.
5. **Redirects** are never followed: a redirect goes back to the caller as it
   came, so the credential never travels to the host it points at.
6. **Echoes** of the credential's values — and their base64 forms and every
   percent-escape of them — in a response are masked, in header values and
   body; a header whose name carries one is dropped. A response in an
   encoding the hub cannot undo is refused, since a mask cannot see into it.
7. **Journal and events.** Every use and refusal is journaled (time,
   credential, caller, method, host, path, status, size — never a body, a
   header or a query) and published as ``credential.used`` /
   ``credential.refused``.

**Use, never reveal.** No message, log line, journal entry, event or error
this module writes contains a value: refusals name the credential and the
reason, upstream failures are described in fixed words (an HTTP library's
exception text can quote the URL, which in a query form holds the value).
"""

from __future__ import annotations

import base64
import bisect
import contextvars
import http.cookiejar
import logging
import re
import ssl
import time
import urllib.parse
from collections.abc import AsyncGenerator, AsyncIterator, Callable, Iterable, Mapping
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

import httpx
from httpx import _decoders as _httpx_decoders

from .addresses import (
    CheckedBackend,
    CheckedTransport,
    PrivateAddress,
    Resolved,
    UnresolvedHost,
    environment_proxy_mounts,
    system_resolve,
)
from .models import Credential, Rule, template_fields
from .paths import canonical_path, is_plain, path_matches, prefix_rank
from .presets import field_placeholders
from .store import CredentialStore, JournalEntry

logger = logging.getLogger("palaia_hub.credentials.gateway")

#: Refusal and failure codes, with the HTTP status the gateway answers with.
#: The first ten are the device protocol's (``docs/credential-gateway.md``);
#: ``not_found`` reaches only AI apps (``palaia_api_request`` names a
#: credential; a device never does); ``no_value`` reaches both, for a granted
#: credential whose value the owner has not typed in yet.
REFUSAL_STATUS: dict[str, int] = {
    "unauthenticated": 401,
    "not_granted": 403,
    "no_binding": 403,
    "ambiguous": 409,
    "rule_blocked": 403,
    "daily_limit": 429,
    "paused": 423,
    "too_large": 413,
    "upstream_unreachable": 502,
    "upstream_tls": 502,
    "upstream_encoding": 502,
    "not_found": 404,
    "no_value": 409,
}
#: Codes that mean "the gateway failed", not "the gateway refused".
ERROR_CODES = frozenset({"upstream_unreachable", "upstream_tls", "upstream_encoding"})
#: The methods a request with a credential may use, from a device and from an
#: AI app alike (issue #938): no ``TRACE`` (it echoes the request, credential
#: included), no ``CONNECT``, no WebDAV or made-up verbs.
FORWARD_METHODS = ("GET", "HEAD", "POST", "PUT", "PATCH", "DELETE", "OPTIONS")

#: Hop-by-hop headers (RFC 9110 §7.6.1) and the ones the transport owns.
HOP_BY_HOP = frozenset(
    {
        "connection",
        "keep-alive",
        "proxy-authenticate",
        "proxy-authorization",
        "proxy-connection",
        "te",
        "trailer",
        "transfer-encoding",
        "upgrade",
        "host",
        "content-length",
        # Added by the hub's own proxy (nginx), not by the caller: they would
        # tell the service the device's address and the hub's inner layout.
        "forwarded",
        "x-forwarded-for",
        "x-forwarded-host",
        "x-forwarded-proto",
        "x-real-ip",
    }
)
#: Content encodings the hub undoes itself, so a mask sees the plain bytes:
#: exactly the names the pinned ``httpx`` has a decoder for, taken from
#: ``httpx`` itself rather than listed here. ``httpx`` silently passes any
#: other name through undecoded (``x-gzip`` in 0.28.1, ``br`` without the
#: brotli package), so a list kept by hand let compressed bytes pass
#: unmasked. Anything else, aliases included, is refused: dropping the header
#: would hand the caller bytes it cannot read.
DECODABLE_ENCODINGS = frozenset(_httpx_decoders.SUPPORTED_DECODERS)
#: Response headers that frame the body. Masked, their value would be one
#: the caller's HTTP library refuses (``Content-Length: ***``), so one a mask
#: would change is dropped instead (issue #955): the body still ends where
#: the stream ends.
_FRAMING_HEADERS = frozenset({"content-length", "content-encoding"})
#: Response headers in palaia's own namespace (``X-Palaia-Gateway``, the
#: limiter's failure marker): only the hub sets them, so a provider's are
#: dropped (issue #936), or a provider could make a device's answer look
#: like the gateway's refusal or count as a failed sign-in.
_RESERVED_PREFIX = "x-palaia-"
#: Statuses whose response has no body, whatever its ``Content-Length`` says.
_NO_BODY_STATUSES = frozenset({204, 304})
_MB = 1024 * 1024

#: Set while the gateway's HTTP client works on a request. The HTTP library
#: logs each request's URL (INFO) and, at DEBUG, the headers it receives — a
#: query-form credential, or a provider echoing the value, would land in the
#: hub's log. :class:`_QuietGatewayTraffic` drops those records; the gateway
#: journals its traffic itself, without a value.
_GATEWAY_TRAFFIC: contextvars.ContextVar[bool] = contextvars.ContextVar(
    "palaia_gateway_traffic", default=False
)


class _QuietGatewayTraffic(logging.Filter):
    def filter(self, record: logging.LogRecord) -> bool:
        return not _GATEWAY_TRAFFIC.get()


_QUIET_FILTER = _QuietGatewayTraffic()
#: A logger's filters apply only to records created on that logger, not to
#: its children's, so every logger the HTTP library writes to is named.
_HTTP_LOGGERS = (
    "httpx",
    "httpcore",
    "httpcore.connection",
    "httpcore.http11",
    "httpcore.http2",
    "httpcore.proxy",
    "httpcore.socks",
)
for _name in _HTTP_LOGGERS:
    _logger = logging.getLogger(_name)
    if _QUIET_FILTER not in _logger.filters:
        _logger.addFilter(_QUIET_FILTER)


async def _quietly(chunks: AsyncIterator[bytes]) -> AsyncIterator[bytes]:
    """Iterate ``chunks`` with the HTTP library's logging muted for each step."""
    iterator = chunks.__aiter__()
    while True:
        token = _GATEWAY_TRAFFIC.set(True)
        try:
            chunk = await iterator.__anext__()
        except StopAsyncIteration:
            return
        finally:
            _GATEWAY_TRAFFIC.reset(token)
        yield chunk


class Refusal(Exception):
    """The gateway refused or failed a request; ``message`` is a plain sentence."""

    def __init__(
        self,
        code: str,
        message: str,
        *,
        credential: str | None = None,
        dashboard_url: str | None = None,
    ) -> None:
        super().__init__(message)
        self.code = code
        self.message = message
        self.credential = credential
        self.dashboard_url = dashboard_url

    @property
    def status(self) -> int:
        return REFUSAL_STATUS.get(self.code, 403)

    @property
    def is_error(self) -> bool:
        return self.code in ERROR_CODES

    def as_json(self) -> dict[str, Any]:
        body: dict[str, Any] = {"error": self.code, "message": self.message}
        if self.dashboard_url:
            body["dashboard_url"] = self.dashboard_url
        return body


@dataclass(frozen=True, slots=True)
class Caller:
    """Who is asking: a device or an AI-app connection (profile)."""

    kind: str  # "device" | "profile"
    id: str
    name: str
    #: How the request came in: "device" (``/gateway/v1/forward``) or "mcp".
    via: str
    #: For a profile: the generation of it that is calling now
    #: (:mod:`palaia_hub.gateway.generations`); a grant counts only for it.
    generation: str | None = None


@dataclass(frozen=True, slots=True)
class TestSeam:
    """Test-only upstream redirection; never read from configuration.

    ``host_overrides`` maps a bound host to the ``address:port`` the gateway
    connects to instead, keeping the host name in the request, for TLS (SNI
    and certificate check) and in the ``Host`` header; these stand-ins are
    not address-checked. ``resolve`` answers DNS for the hosts it names, as
    ``(address, port)`` pairs that are checked like a real resolver's
    answers. ``extra_ca_file`` is trusted next to the system's CAs. ``proxy``
    is the outbound proxy a test hub uses in place of the environment's
    (which a test hub ignores). Together they let end-to-end tests run
    against a local fake API with a real certificate, without DNS or the
    internet.

    Only code passes one in: the tests, and the test entry point
    ``server/tests/credentials/seam_hub.py`` through
    ``build_production_app(credential_test_seam=...)``. ``palaia serve``
    never does, and refuses to start when ``config.yaml`` names one
    (``HubConfig``), so a test target copied into a real hub's configuration
    can never receive a credential.
    """

    host_overrides: Mapping[str, str] = field(default_factory=dict)
    resolve: Mapping[str, Resolved] = field(default_factory=dict)
    extra_ca_file: Path | None = None
    proxy: str | None = None


@dataclass(slots=True)
class GatewayResponse:
    """An upstream response on its way back, streamed and masked."""

    status: int
    headers: list[tuple[str, str]]
    body: AsyncGenerator[bytes, None]
    credential: str


Publish = Callable[[str, dict[str, Any]], None]
DashboardLink = Callable[[str], str]


@dataclass(frozen=True, slots=True)
class _Target:
    host: str
    port: int
    path: str
    query: str

    @property
    def authority(self) -> str:
        return self.host if self.port == 443 else f"{self.host}:{self.port}"


def parse_target(target: str) -> _Target:
    """Split ``https://host[:port]/path?query``; refuse anything else."""
    try:
        parts = urllib.parse.urlsplit(target.strip())
        # ``port or 443`` would read an explicit ``:0`` as the default port.
        port = parts.port if parts.port is not None else 443
    except ValueError:
        raise Refusal("no_binding", "The target address is not a valid https:// address.") from None
    if parts.scheme != "https" or not parts.hostname or parts.username or parts.password:
        raise Refusal(
            "no_binding",
            "Credentials are only sent over https:// to the exact host they are bound to.",
        )
    try:
        path = canonical_path(parts.path or "/")
    except ValueError:
        raise Refusal("no_binding", "The target path is not a plain path.") from None
    if not is_plain(path):
        raise Refusal(
            "no_binding",
            "The target path contains '.' or '..' segments or an encoded slash; palaia sends "
            "credentials only to plain paths.",
        )
    return _Target(host=parts.hostname.lower().rstrip("."), port=port, path=path, query=parts.query)


def _binding_prefix(credential: Credential, target: _Target) -> int | None:
    """The rank of the longest bound prefix ``target`` falls under, or ``None``."""
    if target.port != 443 or target.host not in credential.binding.hosts:
        return None
    lengths = [
        prefix_rank(p) for p in credential.binding.path_prefixes if path_matches(target.path, p)
    ]
    return max(lengths) if lengths else None


def _carries_placeholder(
    credential: Credential, headers: Iterable[tuple[str, str]], query: str
) -> bool:
    """Whether the request carries ``credential``'s placeholder, form by form.

    Each of the credential's forms the request has (a header it names, its
    query parameter) must hold exactly that form filled with the
    credential's placeholders, and at least one must be there (issue #937).
    Higgsfield's JavaScript SDK sends ``hf-api-key: palaia-<name>`` and
    ``hf-secret: palaia``: the secret's placeholder is the same for every
    credential, the key's is not, so two Higgsfield credentials on one host
    are told apart by the forms together, as for the Python SDK's
    ``Authorization: Key palaia-<name>:palaia``.
    """
    stand_ins = field_placeholders(credential)
    sent: dict[str, list[str]] = {}
    for name, value in headers:
        sent.setdefault(name.lower(), []).append(value.strip())
    found = False
    for form in credential.binding.headers:
        values = sent.get(form.name.lower())
        if values is None:
            continue
        if values != [render(form.template, stand_ins)]:
            return False
        found = True
    q = credential.binding.query
    if q is not None:
        params = [
            v for k, v in urllib.parse.parse_qsl(query, keep_blank_values=True) if k == q.param
        ]
        if params:
            if params != [render(q.template, stand_ins)]:
                return False
            found = True
    return found


def choose_rule(rules: Iterable[Rule], method: str, path: str) -> Rule | None:
    """The most specific rule matching ``method`` and ``path``, or ``None``."""
    best: tuple[int, int, int] | None = None
    chosen: Rule | None = None
    for index, rule in enumerate(rules):
        if rule.method not in ("*", method) or not path_matches(path, rule.path_prefix):
            continue
        rank = (prefix_rank(rule.path_prefix), 1 if rule.method != "*" else 0, -index)
        if best is None or rank > best:
            best, chosen = rank, rule
    return chosen


#: A percent-escape, in either hex case.
_ANY_ESCAPE = re.compile(rb"%[0-9A-Fa-f]{2}")
#: Up to this many spaces, every ``+``/space spelling of a value is a plain
#: needle; beyond it, a pattern with ``[ +]`` for each space.
_MAX_SPACE_VARIANTS = 3


def _space_spellings(data: bytes) -> set[bytes]:
    """``data`` with each space as itself or ``+`` (form encoding), every combination."""
    pieces = data.split(b" ")
    spellings = {pieces[0]}
    for piece in pieces[1:]:
        spellings = {s + sep + piece for s in spellings for sep in (b" ", b"+")}
    return spellings


class Masker:
    """Finds every form of a credential's values in response bytes.

    The forms: each value and each rendered header or query value, and
    their base64 forms — as themselves, with any of their bytes
    percent-escaped in either hex case (``%3a``, ``%3A`` and ``:`` are one
    character to a URL parser, and so are ``%68`` and ``h``), and with a
    space as ``+``. Every accepted value is masked, however short: a short
    secret echoed back is still the secret.

    Fast on bodies of any size: the forms are plain byte needles
    (``bytes.find``). Where the bytes hold escapes, they are searched once
    more in the unescaped bytes, and each hit is mapped back to the bytes it
    came from.
    """

    def __init__(self, texts: Iterable[str]) -> None:
        forms: set[bytes] = set()
        for text in {t for t in texts if t}:
            data = text.encode("utf-8")
            forms.update(
                {
                    data,
                    base64.b64encode(data),
                    base64.b64encode(data).rstrip(b"="),
                    base64.urlsafe_b64encode(data).rstrip(b"="),
                }
            )
        needles: set[bytes] = set()
        spaced: list[re.Pattern[bytes]] = []
        for form in forms:
            if form.count(b" ") <= _MAX_SPACE_VARIANTS:
                needles.update(_space_spellings(form))
            else:
                spaced.append(re.compile(re.escape(form).replace(b"\\ ", b"[ +]")))
        self._needles = sorted((n for n in needles if n), key=len, reverse=True)
        self._spaced = spaced
        #: The longest match any form can have: every byte escaped.
        self.longest = 3 * max((len(f) for f in forms), default=0)

    def _find(self, data: bytes, *, fold: bool = False) -> list[tuple[int, int]]:
        hits: list[tuple[int, int]] = []
        for needle in self._needles:
            if fold:
                needle = needle.lower()
            position = data.find(needle)
            while position != -1:
                hits.append((position, position + len(needle)))
                position = data.find(needle, position + 1)
        for pattern in self._spaced:
            if fold:
                pattern = re.compile(pattern.pattern, re.IGNORECASE)
            position = 0
            while (found := pattern.search(data, position)) is not None:
                hits.append(found.span())
                position = found.start() + 1
        return hits

    def _spans(self, data: bytes, *, fold: bool = False) -> list[tuple[int, int]]:
        """Where in ``data`` a form lies, escaped or not."""
        hits = self._find(data, fold=fold)
        starts = [m.start() for m in _ANY_ESCAPE.finditer(data)]
        if not starts:
            return hits
        # Decodes exactly the escapes ``_ANY_ESCAPE`` finds, either hex case.
        plain = urllib.parse.unquote_to_bytes(data)
        if fold:
            plain = plain.lower()
        # Where each escape landed in ``plain``: every earlier one took 2 bytes less.
        marks = [start - 2 * index for index, start in enumerate(starts)]
        for begin, end in self._find(plain, fold=fold):
            before = bisect.bisect_left(marks, begin)
            last = end - 1
            through = bisect.bisect_left(marks, last)
            tail = 3 if through < len(marks) and marks[through] == last else 1
            hits.append((begin + 2 * before, last + 2 * through + tail))
        return hits

    def mask(self, data: bytes) -> bytes:
        """``data`` with every byte inside a match replaced by ``*``, length kept."""
        hits = self._spans(data)
        if not hits:
            return data
        out = bytearray(data)
        for begin, end in hits:
            out[begin:end] = b"*" * (end - begin)
        return bytes(out)

    def in_name(self, name: str) -> bool:
        """Whether a header name carries a value (names have no case)."""
        return bool(self._spans(name.encode("latin-1", "replace").lower(), fold=True))


def masker_for(credential: Credential, values: Mapping[str, str]) -> Masker:
    """Every form of the credential's values a response must not echo."""
    raw: set[str] = {v for v in values.values() if v}
    templates = [h.template for h in credential.binding.headers]
    if credential.binding.query is not None:
        templates.append(credential.binding.query.template)
    for template in templates:
        if not template_fields(template):
            continue
        rendered = render(template, values)
        for piece in (rendered, *rendered.split(" ", 1)[1:]):
            if piece:
                raw.add(piece)
    return Masker(raw)


async def masked_stream(
    chunks: AsyncIterator[bytes], masker: Masker, limit: int | None = None
) -> AsyncIterator[bytes]:
    """Mask across chunk boundaries, keeping the stream's length.

    A tail as long as the longest possible match minus one is held back
    until the next chunk shows whether a match continues there. ``limit``
    stops the stream (with :class:`Refusal` ``too_large``) once more bytes
    came.
    """
    keep = max(masker.longest - 1, 0)
    pending = b""
    seen = 0
    async for chunk in chunks:
        seen += len(chunk)
        if limit is not None and seen > limit:
            raise Refusal("too_large", "The response is larger than this credential allows.")
        pending = masker.mask(pending + chunk)
        if len(pending) > keep:
            cut = len(pending) - keep
            yield pending[:cut]
            pending = pending[cut:]
    if pending:
        yield masker.mask(pending)


def render(template: str, values: Mapping[str, str]) -> str:
    out = template
    for key, value in values.items():
        out = out.replace("{" + key + "}", value)
    return out


class GatewayEngine:
    """Choose, check, insert, forward, mask, journal."""

    def __init__(
        self,
        store: CredentialStore,
        *,
        publish: Publish | None = None,
        dashboard_link: DashboardLink | None = None,
        test_seam: TestSeam | None = None,
        clock: Callable[[], float] = time.time,
        timeout: float = 300.0,
    ) -> None:
        self._store = store
        self._publish = publish
        self._link = dashboard_link or (lambda name: f"/settings/credentials?credential={name}")
        self._seam = test_seam
        self._clock = clock
        verify: ssl.SSLContext | bool = True
        if test_seam is not None and test_seam.extra_ca_file is not None:
            context = ssl.create_default_context()
            context.load_verify_locations(cafile=str(test_seam.extra_ca_file))
            verify = context
        # Two clients, so a connection opened for a credential the owner
        # allowed on the private network is never reused for one that is not.
        self._clients = {
            allow_private: self._new_client(verify, allow_private, test_seam, timeout)
            for allow_private in (False, True)
        }

    @staticmethod
    def _new_client(
        verify: ssl.SSLContext | bool,
        allow_private: bool,
        seam: TestSeam | None,
        timeout: float,
    ) -> httpx.AsyncClient:
        async def resolve(host: str, port: int) -> Resolved:
            if seam is not None and host in seam.resolve:
                return list(seam.resolve[host])
            return await system_resolve(host, port)

        def backend(proxy: httpx.Proxy | None = None) -> CheckedBackend:
            return CheckedBackend(
                allow_private=allow_private,
                resolve=resolve,
                trusted=seam.host_overrides if seam is not None else None,
                proxy=proxy,
                proxy_ssl_context=httpx.create_ssl_context(trust_env=True),
            )

        # The outbound proxy of the hub's environment, tunnelled to checked
        # addresses only (issue #1045); a test hub uses only its seam's.
        mounts: dict[str, httpx.AsyncBaseTransport | None] | None
        if seam is None:
            mounts = environment_proxy_mounts(verify, backend)
        elif seam.proxy is not None:
            mounts = {
                "all://": CheckedTransport(verify=verify, backend=backend(httpx.Proxy(seam.proxy)))
            }
        else:
            mounts = None
        return httpx.AsyncClient(
            transport=CheckedTransport(verify=verify, backend=backend()),
            mounts=mounts,
            # One client serves every caller and credential: a provider's
            # Set-Cookie kept here would ride along on the next caller's
            # request. Cookies stay between a caller and the provider.
            cookies=_no_cookie_jar(),
            follow_redirects=False,
            trust_env=False,
            timeout=httpx.Timeout(timeout, connect=15.0),
        )

    @property
    def store(self) -> CredentialStore:
        return self._store

    def dashboard_link(self, name: str) -> str:
        return self._link(name)

    async def aclose(self) -> None:
        for client in self._clients.values():
            await client.aclose()

    # ------------------------------------------------------------- choosing

    def granted(self, caller: Caller) -> list[Credential]:
        """Credentials granted to ``caller``."""
        return [
            c for c in self._store.all() if c.granted_to(caller.kind, caller.id, caller.generation)
        ]

    def choose(
        self,
        caller: Caller,
        target: _Target,
        headers: Iterable[tuple[str, str]],
        *,
        credential: str | None = None,
    ) -> Credential:
        """Step 1 and 2: the one credential this request may use, or a refusal."""
        if credential is not None:
            chosen = self._store.get(credential)
            if chosen is None:
                raise Refusal(
                    "not_found",
                    "There is no credential with this name. The owner can create it "
                    "in the palaia dashboard under Credentials.",
                    dashboard_url=self._link(""),
                )
            if not chosen.granted_to(caller.kind, caller.id, caller.generation):
                raise Refusal(
                    "not_granted",
                    f"The credential {credential!r} is not granted to {caller.name}.",
                    credential=credential,
                    dashboard_url=self._link(credential),
                )
            if _binding_prefix(chosen, target) is None:
                raise Refusal(
                    "no_binding",
                    f"The credential {credential!r} may not be sent to "
                    f"{target.authority}{target.path}.",
                    credential=credential,
                )
            return chosen
        headers = list(headers)
        candidates = [
            (prefix, c)
            for c in self.granted(caller)
            if (prefix := _binding_prefix(c, target)) is not None
        ]
        if not candidates:
            bound_elsewhere = any(_binding_prefix(c, target) is not None for c in self._store.all())
            if bound_elsewhere:
                raise Refusal(
                    "not_granted",
                    f"No credential for {target.authority}{target.path} is granted to "
                    f"{caller.name}.",
                    dashboard_url=self._link(""),
                )
            raise Refusal(
                "no_binding",
                f"No credential is bound to {target.authority}{target.path}.",
            )
        longest = max(prefix for prefix, _ in candidates)
        best = [c for prefix, c in candidates if prefix == longest]
        if len(best) > 1:
            marked = [c for c in best if _carries_placeholder(c, headers, target.query)]
            if len(marked) == 1:
                return marked[0]
            raise Refusal(
                "ambiguous",
                f"More than one credential fits {target.authority}{target.path} ("
                + ", ".join(sorted(c.name for c in best))
                + "). Give each its own path, or use its placeholder.",
            )
        return best[0]

    def check(self, credential: Credential, method: str, target: _Target) -> None:
        """Step 3 and the switches: paused, no value, rules, daily limits."""
        if credential.paused:
            raise Refusal(
                "paused",
                f"The credential {credential.name!r} is paused. The owner can resume it in the "
                "palaia dashboard.",
                credential=credential.name,
                dashboard_url=self._link(credential.name),
            )
        if not self._store.has_values(credential):
            raise Refusal(
                "no_value",
                f"The credential {credential.name!r} has no value yet. The owner enters it in "
                "the palaia dashboard.",
                credential=credential.name,
                dashboard_url=self._link(credential.name),
            )
        rule = choose_rule(credential.rules, method, target.path)
        if rule is None or rule.action == "allow":
            return
        if rule.action == "block":
            raise Refusal(
                "rule_blocked",
                f"A rule of the credential {credential.name!r} blocks {method} {rule.path_prefix}.",
                credential=credential.name,
                dashboard_url=self._link(credential.name),
            )
        assert rule.per_day is not None  # a limit always has one (Rule's validator)
        day = time.strftime("%Y-%m-%d", time.localtime(self._clock()))
        if not self._store.count_and_add(credential.name, rule.id, day, rule.per_day):
            raise Refusal(
                "daily_limit",
                f"The credential {credential.name!r} may be used for {method} "
                f"{rule.path_prefix} {rule.per_day} times a day, and today's are used up. "
                "The owner can change the limit in the palaia dashboard.",
                credential=credential.name,
                dashboard_url=self._link(credential.name),
            )

    # ------------------------------------------------------------- forwarding

    async def forward(
        self,
        caller: Caller,
        method: str,
        target_url: str,
        headers: Iterable[tuple[str, str]],
        body: AsyncIterator[bytes] | bytes,
        *,
        content_length: int | None = None,
        credential: str | None = None,
    ) -> GatewayResponse:
        """Send one request with a credential; raise :class:`Refusal` if not allowed.

        The returned body must be consumed (or closed): the journal entry and
        the ``credential.used`` event are written when it ends.
        """
        method = method.upper()
        headers = [(k, v) for k, v in headers]
        started = self._clock()
        target: _Target | None = None
        chosen: Credential | None = None
        try:
            if method not in FORWARD_METHODS:
                raise Refusal(
                    "no_binding",
                    "palaia sends credentials only with " + ", ".join(FORWARD_METHODS) + ".",
                )
            target = parse_target(target_url)
            chosen = self.choose(caller, target, headers, credential=credential)
            self.check(chosen, method, target)
            limit = chosen.size_limit_mb * _MB
            if content_length is not None and content_length > limit:
                raise Refusal(
                    "too_large",
                    f"The request is larger than the credential {chosen.name!r} allows "
                    f"({chosen.size_limit_mb} MB).",
                    credential=chosen.name,
                )
            values = self._store.values(chosen)
            if values is None:  # deleted between check and use
                raise Refusal("no_value", f"The credential {chosen.name!r} has no value.")
            out_headers, query = _insert(chosen, values, headers, target.query)
            response, sent = await self._send(
                chosen, method, target, query, out_headers, body, content_length
            )
        except Refusal as refusal:
            if refusal.credential is None and chosen is not None:
                refusal.credential = chosen.name
            self._record_refusal(caller, method, target, refusal, started)
            raise
        try:
            encoded = await self._check_response(chosen, method, response, limit)
        except Refusal as refusal:
            self._record_refusal(caller, method, target, refusal, started)
            raise
        masker = masker_for(chosen, values)
        # The headers the service's ``Connection`` names were meant for its
        # hop to the hub, like those on the way out (issue #1045).
        named = _connection_named(response.headers.multi_items())
        back: list[tuple[str, str]] = []
        for name, value in response.headers.multi_items():
            lowered = name.lower()
            if (
                (lowered in HOP_BY_HOP - {"content-length"} or lowered in named)
                or lowered.startswith(_RESERVED_PREFIX)
                or (encoded and lowered in _FRAMING_HEADERS)
                or masker.in_name(name)
            ):
                continue
            masked = masker.mask(value.encode("latin-1")).decode("latin-1")
            if masked != value and lowered in _FRAMING_HEADERS:
                continue
            back.append((name, masked))
        chunks = response.aiter_bytes() if encoded else response.aiter_raw()
        return GatewayResponse(
            status=response.status_code,
            headers=back,
            body=self._finish(
                caller, method, target, chosen, response, chunks, masker, limit, sent, started
            ),
            credential=chosen.name,
        )

    async def _check_response(
        self, credential: Credential, method: str, response: httpx.Response, limit: int
    ) -> bool:
        """Before any header goes back: refuse what cannot be passed on safely.

        Returns whether the body is in an encoding the hub undoes. Refused,
        the upstream response is closed and the caller gets the gateway's
        own answer, never a ``200`` that breaks off later.
        """
        # Split and folded exactly as ``httpx`` reads the header when it
        # picks its decoders (``Response._get_content_decoder``).
        codings = [
            c.strip().lower()
            for c in response.headers.get_list("content-encoding", split_commas=True)
            if c.strip()
        ]
        refusal: Refusal | None = None
        if any(c not in DECODABLE_ENCODINGS for c in codings):
            refusal = Refusal(
                "upstream_encoding",
                "The service answered in an encoding palaia cannot read, so it could not check "
                "the answer for the credential's value and did not pass it on.",
                credential=credential.name,
            )
        encoded = any(c != "identity" for c in codings)
        length = response.headers.get("content-length", "")
        has_body = method != "HEAD" and response.status_code not in _NO_BODY_STATUSES
        if (
            refusal is None
            and has_body
            and not encoded
            and length.isdigit()
            and int(length) > limit
        ):
            refusal = Refusal(
                "too_large",
                f"The response is larger than the credential {credential.name!r} allows "
                f"({credential.size_limit_mb} MB).",
                credential=credential.name,
            )
        if refusal is not None:
            token = _GATEWAY_TRAFFIC.set(True)
            try:
                await response.aclose()
            finally:
                _GATEWAY_TRAFFIC.reset(token)
            raise refusal
        return encoded

    async def _send(
        self,
        credential: Credential,
        method: str,
        target: _Target,
        query: str,
        headers: list[tuple[str, str]],
        body: AsyncIterator[bytes] | bytes,
        content_length: int | None = None,
    ) -> tuple[httpx.Response, list[int]]:
        limit = credential.size_limit_mb * _MB
        sent = [0]
        if isinstance(body, bytes):
            if len(body) > limit:
                raise Refusal(
                    "too_large",
                    f"The request is larger than the credential {credential.name!r} allows.",
                    credential=credential.name,
                )
            sent[0] = len(body)
            content: Any = body
        else:
            content = _counted(body, limit, sent, credential.name)
            if content_length is not None:
                # Sent as it came: a known length, not chunked.
                headers = [*headers, ("content-length", str(content_length))]
        url = f"https://{target.authority}{target.path}" + (f"?{query}" if query else "")
        headers = [*headers, ("host", target.authority)]
        client = self._clients[credential.binding.private_network]
        request = client.build_request(method, url, headers=headers, content=content)
        token = _GATEWAY_TRAFFIC.set(True)
        try:
            response = await client.send(request, stream=True)
        except Refusal:
            raise
        except PrivateAddress:
            logger.info("credential %r: %s is on a private network", credential.name, target.host)
            raise Refusal(
                "no_binding",
                f"{target.host} resolves to an address on a private network, so the credential "
                f"{credential.name!r} was not sent there. If this service really runs on your "
                "own network, the owner can allow that for this credential in the palaia "
                "dashboard.",
                credential=credential.name,
                dashboard_url=self._link(credential.name),
            ) from None
        except UnresolvedHost:
            logger.info("credential %r: upstream_unreachable for %s", credential.name, target.host)
            raise Refusal(
                "upstream_unreachable",
                f"{target.host} could not be reached.",
                credential=credential.name,
            ) from None
        except httpx.HTTPError as exc:
            if _is_tls_failure(exc):
                code, message = (
                    "upstream_tls",
                    f"{target.host} did not present a valid certificate, so the credential "
                    "was not sent.",
                )
            elif isinstance(exc, httpx.ProxyError):
                code, message = (
                    "upstream_unreachable",
                    f"{target.host} could not be reached through the hub's outbound proxy."
                    + (
                        ""
                        if credential.binding.private_network
                        else " palaia asks the proxy for the address it checked, not the name, "
                        "and a proxy that allows only names refuses that."
                    ),
                )
            else:
                code, message = (
                    "upstream_unreachable",
                    f"{target.host} could not be reached.",
                )
            logger.info("credential %r: %s for %s", credential.name, code, target.host)
            raise Refusal(code, message, credential=credential.name) from None
        finally:
            _GATEWAY_TRAFFIC.reset(token)
        return response, sent

    async def _finish(
        self,
        caller: Caller,
        method: str,
        target: _Target,
        credential: Credential,
        response: httpx.Response,
        chunks: AsyncIterator[bytes],
        masker: Masker,
        limit: int,
        sent: list[int],
        started: float,
    ) -> AsyncGenerator[bytes, None]:
        received = 0
        outcome, reason = "used", ""
        try:
            async for piece in masked_stream(_quietly(chunks), masker, limit):
                received += len(piece)
                yield piece
        except Refusal as refusal:
            outcome, reason = "failed", refusal.code
            raise
        except httpx.HTTPError:
            outcome, reason = "failed", "upstream_unreachable"
            raise Refusal(
                "upstream_unreachable",
                f"{target.host} stopped answering.",
                credential=credential.name,
            ) from None
        finally:
            token = _GATEWAY_TRAFFIC.set(True)
            try:
                await response.aclose()
            finally:
                _GATEWAY_TRAFFIC.reset(token)
            entry = JournalEntry(
                ts=started,
                credential=credential.name,
                caller_kind=caller.kind,
                caller_id=caller.id,
                caller_name=caller.name,
                method=method,
                host=target.host,
                path=target.path,
                status=response.status_code,
                outcome=outcome,
                reason=reason,
                bytes_sent=sent[0],
                bytes_received=received,
                via=caller.via,
            )
            self._store.journal_add(entry)
            self._emit("credential.used", entry)

    def _record_refusal(
        self,
        caller: Caller,
        method: str,
        target: _Target | None,
        refusal: Refusal,
        started: float,
    ) -> None:
        entry = JournalEntry(
            ts=started,
            credential=refusal.credential or "",
            caller_kind=caller.kind,
            caller_id=caller.id,
            caller_name=caller.name,
            method=method,
            host=target.host if target else "",
            path=target.path if target else "",
            status=None,
            outcome="failed" if refusal.is_error else "refused",
            reason=refusal.code,
            bytes_sent=0,
            bytes_received=0,
            via=caller.via,
        )
        self._store.journal_add(entry)
        self._emit("credential.refused", entry)

    def record_unauthenticated(self, method: str, target_url: str) -> None:
        """Publish ``credential.refused`` for a request with no valid device key.

        Not journaled: no credential and no caller is known, and an anonymous
        caller must not be able to fill the owner's journal.
        """
        if self._publish is None:
            return
        try:
            host = (urllib.parse.urlsplit(target_url).hostname or "")[:253]
        except ValueError:
            host = ""
        self._publish(
            "credential.refused",
            {"credential": "", "reason": "unauthenticated", "method": method, "host": host},
        )

    def _emit(self, event: str, entry: JournalEntry) -> None:
        if self._publish is None:
            return
        data = entry.as_dict()
        data.pop("ts", None)
        self._publish(event, data)


class _RefuseAllCookies(http.cookiejar.DefaultCookiePolicy):
    def set_ok(self, cookie: http.cookiejar.Cookie, request: Any) -> bool:
        return False

    def return_ok(self, cookie: http.cookiejar.Cookie, request: Any) -> bool:
        return False


def _no_cookie_jar() -> http.cookiejar.CookieJar:
    """A jar that never keeps a cookie and never sends one."""
    return http.cookiejar.CookieJar(policy=_RefuseAllCookies())


async def _counted(
    body: AsyncIterator[bytes], limit: int, sent: list[int], name: str
) -> AsyncIterator[bytes]:
    async for chunk in body:
        sent[0] += len(chunk)
        if sent[0] > limit:
            raise Refusal(
                "too_large",
                f"The request is larger than the credential {name!r} allows.",
                credential=name,
            )
        yield chunk


def _connection_named(headers: Iterable[tuple[str, str]]) -> set[str]:
    """The header names every ``Connection`` header lists, lower-cased.

    All of them: a message may carry several ``Connection`` lines, and each
    may list several names.
    """
    return {
        token.strip().lower()
        for name, value in headers
        if name.lower() == "connection"
        for token in value.split(",")
        if token.strip()
    }


def _insert(
    credential: Credential,
    values: Mapping[str, str],
    headers: list[tuple[str, str]],
    query: str,
) -> tuple[list[tuple[str, str]], str]:
    """Step 4: drop transport and palaia headers, put the real value in.

    The headers ``Connection`` names are hop-by-hop too (RFC 9110 §7.6.1):
    they were meant for the hop that ended at the hub, and are dropped like
    the device helper drops them (issue #938).
    """
    forms = credential.binding.headers
    form_names = {h.name.lower() for h in forms}
    present = {name.lower() for name, _ in headers} & form_names
    named = _connection_named(headers)
    out = [
        (name, value)
        for name, value in headers
        if name.lower() not in HOP_BY_HOP
        and name.lower() not in named
        and name.lower() not in form_names
        and not name.lower().startswith(_RESERVED_PREFIX)
        and name.lower() != "accept-encoding"
    ]
    # Ask for an uncompressed answer, so an echoed value can be masked.
    out.append(("accept-encoding", "identity"))
    chosen_forms = [h for h in forms if h.name.lower() in present]
    if not chosen_forms and forms:
        chosen_forms = [forms[0]]
    for form in chosen_forms:
        out.append((form.name, render(form.template, values)))
    q = credential.binding.query
    if q is not None:
        pairs = [
            (k, v) for k, v in urllib.parse.parse_qsl(query, keep_blank_values=True) if k != q.param
        ]
        pairs.append((q.param, render(q.template, values)))
        query = urllib.parse.urlencode(pairs)
    return out, query


def _is_tls_failure(exc: BaseException) -> bool:
    seen: set[int] = set()
    current: BaseException | None = exc
    while current is not None and id(current) not in seen:
        seen.add(id(current))
        if isinstance(current, ssl.SSLError):
            return True
        if "CERTIFICATE_VERIFY_FAILED" in str(current) or "SSL" in type(current).__name__:
            return True
        current = current.__cause__ or current.__context__
    return False


__all__ = [
    "FORWARD_METHODS",
    "REFUSAL_STATUS",
    "Caller",
    "GatewayEngine",
    "GatewayResponse",
    "Refusal",
    "Masker",
    "TestSeam",
    "canonical_path",
    "choose_rule",
    "masked_stream",
    "masker_for",
    "parse_target",
    "path_matches",
]
