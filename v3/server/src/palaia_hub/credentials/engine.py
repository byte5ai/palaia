"""The credential gateway (SPEC-705 "The gateway (hub)").

One component, used by every way in (a device's ``palaia run`` through
``/gateway/v1/forward``, an AI app through ``palaia_api_request``). For each
request it does the seven steps of the SPEC:

1. **Caller and grant.** The caller (a device, an AI-app profile) was
   identified before this module is reached; only credentials granted to it
   are considered.
2. **Binding.** Host (exact, HTTPS, port 443) and path prefix must match a
   granted credential's binding; anything else is refused, never forwarded
   with a credential. Among several matches the longest path prefix wins,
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
6. **Echoes** of the credential's exact values — and their base64 and
   URL-encoded forms — in a response are masked, in headers and body.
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
import contextvars
import logging
import ssl
import time
import urllib.parse
from collections.abc import AsyncGenerator, AsyncIterator, Callable, Iterable, Mapping
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

import httpx

from .models import Credential, Rule, template_fields
from .presets import placeholder_markers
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
    "not_found": 404,
    "no_value": 409,
}
#: Codes that mean "the gateway failed", not "the gateway refused".
ERROR_CODES = frozenset({"upstream_unreachable", "upstream_tls"})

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
#: Values shorter than this are not masked in responses: masking every
#: occurrence of two characters would corrupt the body, and a value that
#: short is not a secret anyone could rely on.
MIN_MASK_LENGTH = 4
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


@dataclass(frozen=True, slots=True)
class TestSeam:
    """Test-only upstream redirection (off by default, refused in Cloud/Open).

    ``host_overrides`` maps a bound host to the ``address:port`` the gateway
    connects to instead, keeping the host name for TLS (SNI and certificate
    check) and the ``Host`` header. ``extra_ca_file`` is trusted next to the
    system's CAs. Together they let end-to-end tests run against a local fake
    API with a real certificate, without DNS or the internet.
    """

    host_overrides: Mapping[str, str] = field(default_factory=dict)
    extra_ca_file: Path | None = None


def credential_test_seam(config: Any) -> TestSeam | None:
    """The test-only seam from ``HubConfig.credential_gateway_test``, if set.

    ``HubConfig`` already refuses it in Cloud and Open mode; refused here too,
    so a seam can never be active on a hub reachable from the internet.
    """
    settings = getattr(config, "credential_gateway_test", None)
    if settings is None:
        return None
    if getattr(config, "mode", "locked") in ("cloud", "open"):
        raise ValueError("credential_gateway_test is refused in cloud and open mode")
    logger.warning(
        "the credential gateway's TEST seam is on: bound hosts are redirected (%s). "
        "Never use this outside automated tests.",
        ", ".join(sorted(settings.host_overrides)) or "no hosts",
    )
    return TestSeam(
        host_overrides=dict(settings.host_overrides),
        extra_ca_file=Path(settings.extra_ca_file) if settings.extra_ca_file else None,
    )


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
        port = parts.port or 443
    except ValueError:
        raise Refusal("no_binding", "The target address is not a valid https:// address.") from None
    if parts.scheme != "https" or not parts.hostname or parts.username or parts.password:
        raise Refusal(
            "no_binding",
            "Credentials are only sent over https:// to the exact host they are bound to.",
        )
    path = parts.path or "/"
    if not _clean_path(path):
        raise Refusal(
            "no_binding",
            "The target path contains '.' or '..' segments or an encoded slash; palaia sends "
            "credentials only to plain paths.",
        )
    return _Target(host=parts.hostname.lower().rstrip("."), port=port, path=path, query=parts.query)


def _clean_path(path: str) -> bool:
    """No dot segments, raw or percent-encoded, and no encoded slash or backslash.

    An upstream that normalizes ``/v1/../admin`` would otherwise receive a
    path outside the binding or past a rule.
    """
    lowered = path.lower()
    if "%2f" in lowered or "%5c" in lowered or "\\" in path or "//" in path:
        return False
    decoded = urllib.parse.unquote(path)
    return all(segment not in (".", "..") for segment in decoded.split("/"))


def path_matches(path: str, prefix: str) -> bool:
    """Whether ``path`` is ``prefix`` or below it (``/v1`` matches ``/v1/x``, not ``/v1x``)."""
    if prefix == "/" or path == prefix:
        return True
    return path.startswith(prefix if prefix.endswith("/") else prefix + "/")


def _binding_prefix(credential: Credential, target: _Target) -> int | None:
    """The length of the longest bound prefix ``target`` falls under, or ``None``."""
    if target.port != 443 or target.host not in credential.binding.hosts:
        return None
    lengths = [len(p) for p in credential.binding.path_prefixes if path_matches(target.path, p)]
    return max(lengths) if lengths else None


def _carries_placeholder(
    credential: Credential, headers: Iterable[tuple[str, str]], query: str
) -> bool:
    markers = placeholder_markers(credential.name)
    haystack = " ".join(v for _, v in headers) + " " + urllib.parse.unquote(query)
    return any(marker in haystack for marker in markers)


def choose_rule(rules: Iterable[Rule], method: str, path: str) -> Rule | None:
    """The most specific rule matching ``method`` and ``path``, or ``None``."""
    best: tuple[int, int, int] | None = None
    chosen: Rule | None = None
    for index, rule in enumerate(rules):
        if rule.method not in ("*", method) or not path_matches(path, rule.path_prefix):
            continue
        rank = (len(rule.path_prefix), 1 if rule.method != "*" else 0, -index)
        if best is None or rank > best:
            best, chosen = rank, rule
    return chosen


def mask_needles(credential: Credential, values: Mapping[str, str]) -> list[bytes]:
    """Every form of the credential's values a response must not echo."""
    raw: set[str] = {v for v in values.values() if len(v) >= MIN_MASK_LENGTH}
    templates = [h.template for h in credential.binding.headers]
    if credential.binding.query is not None:
        templates.append(credential.binding.query.template)
    for template in templates:
        rendered = render(template, values)
        for piece in (rendered, *rendered.split(" ", 1)[1:]):
            if len(piece) >= MIN_MASK_LENGTH and template_fields(template):
                raw.add(piece)
    needles: set[bytes] = set()
    for text in raw:
        data = text.encode("utf-8")
        needles.add(data)
        needles.add(base64.b64encode(data))
        needles.add(base64.b64encode(data).rstrip(b"="))
        needles.add(base64.urlsafe_b64encode(data).rstrip(b"="))
        needles.add(urllib.parse.quote(text, safe="").encode())
        needles.add(urllib.parse.quote_plus(text).encode())
    return sorted((n for n in needles if len(n) >= MIN_MASK_LENGTH), key=len, reverse=True)


def mask(data: bytes, needles: list[bytes]) -> bytes:
    for needle in needles:
        if needle in data:
            data = data.replace(needle, b"*" * len(needle))
    return data


async def masked_stream(
    chunks: AsyncIterator[bytes], needles: list[bytes], limit: int | None = None
) -> AsyncIterator[bytes]:
    """Mask needles across chunk boundaries, keeping the stream's length.

    A tail as long as the longest needle minus one is held back until the
    next chunk shows whether a needle continues there. ``limit`` stops the
    stream (with :class:`Refusal` ``too_large``) once more bytes came.
    """
    keep = max((len(n) for n in needles), default=1) - 1
    pending = b""
    seen = 0
    async for chunk in chunks:
        seen += len(chunk)
        if limit is not None and seen > limit:
            raise Refusal("too_large", "The response is larger than this credential allows.")
        pending = mask(pending + chunk, needles)
        if len(pending) > keep:
            cut = len(pending) - keep
            yield pending[:cut]
            pending = pending[cut:]
    if pending:
        yield mask(pending, needles)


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
        self._client = httpx.AsyncClient(
            verify=verify,
            follow_redirects=False,
            trust_env=test_seam is None,
            timeout=httpx.Timeout(timeout, connect=15.0),
        )

    @property
    def store(self) -> CredentialStore:
        return self._store

    def dashboard_link(self, name: str) -> str:
        return self._link(name)

    async def aclose(self) -> None:
        await self._client.aclose()

    # ------------------------------------------------------------- choosing

    def granted(self, caller: Caller) -> list[Credential]:
        """Credentials granted to ``caller``."""
        return [c for c in self._store.all() if c.granted_to(caller.kind, caller.id)]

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
                    f"There is no credential called {credential!r}. The owner can create it "
                    "in the palaia dashboard under Credentials.",
                    dashboard_url=self._link(""),
                )
            if not chosen.granted_to(caller.kind, caller.id):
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
        needles = mask_needles(chosen, values)
        encoded = response.headers.get("content-encoding", "identity").lower() != "identity"
        back = [
            (name, mask(value.encode("latin-1"), needles).decode("latin-1"))
            for name, value in response.headers.multi_items()
            if name.lower() not in HOP_BY_HOP - {"content-length"}
            and not (encoded and name.lower() in ("content-encoding", "content-length"))
        ]
        chunks = response.aiter_bytes() if encoded else response.aiter_raw()
        return GatewayResponse(
            status=response.status_code,
            headers=back,
            body=self._finish(
                caller, method, target, chosen, response, chunks, needles, limit, sent, started
            ),
            credential=chosen.name,
        )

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
        extensions: dict[str, Any] = {}
        override = (self._seam.host_overrides if self._seam else {}).get(target.host)
        if override is not None:
            url = f"https://{override}{target.path}" + (f"?{query}" if query else "")
            extensions["sni_hostname"] = target.host
        headers = [*headers, ("host", target.authority)]
        request = self._client.build_request(
            method, url, headers=headers, content=content, extensions=extensions
        )
        token = _GATEWAY_TRAFFIC.set(True)
        try:
            response = await self._client.send(request, stream=True)
        except Refusal:
            raise
        except httpx.HTTPError as exc:
            if _is_tls_failure(exc):
                code, message = (
                    "upstream_tls",
                    f"{target.host} did not present a valid certificate, so the credential "
                    "was not sent.",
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
        needles: list[bytes],
        limit: int,
        sent: list[int],
        started: float,
    ) -> AsyncGenerator[bytes, None]:
        received = 0
        outcome, reason = "used", ""
        try:
            async for piece in masked_stream(_quietly(chunks), needles, limit):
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


def _insert(
    credential: Credential,
    values: Mapping[str, str],
    headers: list[tuple[str, str]],
    query: str,
) -> tuple[list[tuple[str, str]], str]:
    """Step 4: drop transport and palaia headers, put the real value in."""
    forms = credential.binding.headers
    form_names = {h.name.lower() for h in forms}
    present = {name.lower() for name, _ in headers} & form_names
    out = [
        (name, value)
        for name, value in headers
        if name.lower() not in HOP_BY_HOP
        and name.lower() not in form_names
        and not name.lower().startswith("x-palaia-")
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
    "REFUSAL_STATUS",
    "Caller",
    "GatewayEngine",
    "GatewayResponse",
    "Refusal",
    "TestSeam",
    "choose_rule",
    "credential_test_seam",
    "mask",
    "mask_needles",
    "masked_stream",
    "parse_target",
    "path_matches",
]
