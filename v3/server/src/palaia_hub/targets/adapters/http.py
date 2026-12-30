"""The generic HTTP target: one call to any address, shaped by a template."""

from __future__ import annotations

import json
import re
from urllib.parse import quote_plus
from xml.sax.saxutils import escape as xml_escape

from ..framing import Forward, frame
from ..models import PLACEHOLDER_RE, BodyEncoding, HttpTarget, KindInfo, body_encoding
from ..texts import T
from .base import CallContext, CallFailed, CallOutcome, check_status, host_of, send

_CDATA_OPEN = "<![CDATA["
_CDATA_CLOSE = "]]>"
#: What can hold the text ``<![CDATA[`` without opening a section (a comment,
#: a processing instruction, an entity declaration's quoted value), and the
#: sections themselves. Unclosed, each runs to the end.
_XML_OPAQUE = re.compile(
    r"<!--.*?(?:-->|\Z)"
    r"|<\?.*?(?:\?>|\Z)"
    r"|<!ENTITY\s(?:\"[^\"]*\"|'[^']*'|[^\"'>])*(?:>|\Z)"
    r"|<!\[CDATA\[(?P<cdata>.*?)(?:\]\]>|\Z)",
    re.DOTALL,
)


def _encode(value: str, encoding: BodyEncoding, *, cdata: bool = False) -> str:
    if encoding == "json":
        # Inside a JSON string: ``"{{text}}"`` stays one valid string.
        return json.dumps(value, ensure_ascii=False)[1:-1]
    if encoding == "form":
        # One form value: ``&`` and ``=`` cannot start another field.
        return quote_plus(value)
    if encoding == "xml":
        if cdata:
            # A CDATA section takes text as it is (an entity would arrive
            # literally); only its end marker cannot appear inside it, so
            # the section is closed and reopened around it.
            return value.replace(_CDATA_CLOSE, "]]" + _CDATA_CLOSE + _CDATA_OPEN + ">")
        return xml_escape(value, {'"': "&quot;", "'": "&apos;"})
    return value


def _cdata_sections(template: str) -> list[tuple[int, int]]:
    """Where ``template``'s CDATA sections are: ``(start, end)`` of each
    section's content. The opening marker written inside a comment opens
    none (issue #1260). An unclosed section runs to the end."""
    return [
        found.span("cdata")
        for found in _XML_OPAQUE.finditer(template)
        if found.group("cdata") is not None
    ]


def render_body(template: str, values: dict[str, str], *, encoding: BodyEncoding) -> str:
    """``template`` with each placeholder replaced by its value, encoded for
    the body's type (:func:`~palaia_hub.targets.models.body_encoding`), so
    the forwarded content can never add or change the body's structure. In
    XML the encoding also follows where the placeholder stands: escaped as
    text or an attribute value, as is inside a CDATA section."""
    sections = _cdata_sections(template) if encoding == "xml" else []

    def _sub(match: re.Match[str]) -> str:
        inside = any(start <= match.start() < end for start, end in sections)
        return _encode(values.get(match.group(1), ""), encoding, cdata=inside)

    return PLACEHOLDER_RE.sub(_sub, template)


class HttpAdapter:
    info = KindInfo(kind="http", can_reply=False, retry="keyed", new_run_per_call=False)

    async def call(self, forward: Forward, context: CallContext) -> CallOutcome:
        target = context.target
        assert isinstance(target, HttpTarget)
        url = target.url if target.url is not None else context.secret(target.url_secret or "")
        url = url.strip()
        if not re.match(r"^https?://[^\s/?#]+", url):
            raise CallFailed(T.later("bad_url"), arrived=False, permanent=True)
        host = host_of(url)
        headers: dict[str, str] = {
            "User-Agent": "palaia",
            # The same on every retry of this call: a receiver that honours
            # it acts once.
            "Idempotency-Key": forward.call_id,
        }
        for spec in target.headers:
            if spec.secret is not None:
                headers[spec.name] = spec.prefix + context.secret(spec.secret)
            else:
                headers[spec.name] = spec.value or ""
        content: bytes | None = None
        if target.method != "GET":
            # ``None`` only for a template without placeholders: the model
            # refuses placeholders in a body palaia cannot encode.
            encoding = body_encoding(target.content_type)
            body = render_body(
                target.body_template,
                {
                    "text": frame(forward),
                    "source": forward.source,
                    "id": forward.call_id,
                    "event": forward.event or "",
                    "conversation": forward.conversation,
                },
                encoding=encoding or "plain",
            )
            if encoding == "json":
                try:
                    json.loads(body)
                except ValueError as exc:
                    raise CallFailed(
                        T.later("bad_body", error=str(exc).split(":")[0]),
                        arrived=False,
                        permanent=True,
                    ) from None
            headers["Content-Type"] = target.content_type
            content = body.encode("utf-8")
        response = await send(
            context.client(target.private_network),
            target.method,
            url,
            host=host,
            timeout=target.timeout_seconds,
            # The status says whether the call was taken; the body is never
            # used, so none of it is read.
            max_bytes=0,
            headers=headers,
            content=content,
        )
        check_status(response, host=host)
        return CallOutcome(detail=T.later("http_ok", host=host, status=response.status_code))


__all__ = ["HttpAdapter", "render_body"]
