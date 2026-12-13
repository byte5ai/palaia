"""The credential tools for AI apps without a shell (SPEC-705, way 1: MCP).

Two tools, mounted on every profile (AI-app connection) the owner granted at
least one credential to:

* ``palaia_credentials_list`` — name, purpose, hosts and environment variable
  names of the credentials this profile may use. Never a value.
* ``palaia_api_request`` — one API call through the gateway: palaia checks
  the grant, the binding and the rules, puts the credential into the request
  and returns status, the useful headers and the body (text, or base64 for
  binary content), size-capped. A credential's value is never an argument
  and never in a result: echoes are masked by the gateway.

**Built per profile, and the profile is an argument, not a lookup** — the
same fence as the Telegram tools (``gateway/telegram_tools.py``): a
mis-mounted server can only ever call as the profile it was built for.

**Only for a verified caller** (SPEC-705 "Safety"). The tools call as the
profile, so they exist only where the profile knows who is calling: the
gateway mounts them only on a profile with a token verifier, whose access
tokens are pinned to that one path, and each tool also refuses — and is
left out of ``tools/list`` — when the call carries no verified access token.
An anonymous connection never gets them, whatever was granted to its path.
"""

from __future__ import annotations

import base64
from typing import Annotated, Any

from fastmcp import FastMCP
from fastmcp.server.dependencies import get_access_token
from fastmcp.tools.base import ToolResult
from fastmcp.utilities.authorization import AuthContext
from mcp.types import ToolAnnotations
from pydantic import AliasChoices, Field

from .engine import Caller, Refusal
from .service import CredentialService

CREDENTIAL_TOOL_NAMES: tuple[str, ...] = ("palaia_credentials_list", "palaia_api_request")

#: The most of a response body ``palaia_api_request`` returns.
MAX_RESULT_BYTES = 1024 * 1024
#: The largest request body ``palaia_api_request`` sends.
MAX_REQUEST_BYTES = 8 * 1024 * 1024
#: Response headers worth showing an agent; the rest are transport detail.
SHOWN_HEADERS = frozenset(
    {
        "content-type",
        "content-length",
        "content-disposition",
        "location",
        "retry-after",
        "etag",
        "last-modified",
        "link",
        "x-request-id",
        "request-id",
        "x-ratelimit-limit",
        "x-ratelimit-remaining",
        "x-ratelimit-reset",
    }
)

CREDENTIALS_IDENTITY = (
    "IDENTITY: palaia's credential gateway. You can call web APIs with credentials the "
    "owner keeps in palaia, without ever seeing them: name the credential, and palaia puts "
    "it into the request on the way out. Only the credentials granted to this connection "
    "work, only towards the hosts they are bound to, and within the owner's rules. Never "
    "ask the user for an API key or token for these services: use palaia_api_request."
)

#: What a call without a verified access token is told.
UNVERIFIED = (
    "This connection does not sign in, so palaia cannot tell who is calling and does not "
    "use credentials for it. Fix: connect this app with an access key or palaia sign-in."
)

_TEXT_TYPES = ("text/", "application/json", "application/xml", "application/javascript")


def _is_text(content_type: str, data: bytes) -> bool:
    lowered = content_type.lower()
    if any(lowered.startswith(t) for t in _TEXT_TYPES) or "+json" in lowered or "+xml" in lowered:
        try:
            data.decode("utf-8")
        except UnicodeDecodeError:
            return False
        return True
    if not content_type:
        try:
            data.decode("utf-8")
        except UnicodeDecodeError:
            return False
        return True
    return False


def _verified(context: AuthContext) -> bool:
    """fastmcp's component ``auth`` hook: list and resolve only for a verified token."""
    return context.token is not None


def _unverified_result() -> ToolResult | None:
    """The refusal for a call with no verified access token, else ``None``."""
    if get_access_token() is None:
        return ToolResult(content=UNVERIFIED, is_error=True)
    return None


def _refusal_result(refusal: Refusal) -> ToolResult:
    text = refusal.message
    if refusal.dashboard_url:
        text += f" Dashboard: {refusal.dashboard_url}"
    return ToolResult(content=text, structured_content=refusal.as_json(), is_error=True)


def build_credentials_server(service: CredentialService, *, profile: str) -> FastMCP:
    """The two credential tools for one profile."""
    server = FastMCP(name="palaia-credentials", instructions=CREDENTIALS_IDENTITY)

    def caller() -> Caller:
        """The connection as it is now: its generation is read per call, so a
        connection deleted and created again does not act on old grants."""
        return Caller(
            kind="profile",
            id=profile,
            name=f"the AI app connection {profile!r}",
            via="mcp",
            generation=service.profile_generation_of(profile),
        )

    def desc(detail: str) -> str:
        return f"{CREDENTIALS_IDENTITY}\n\n{detail}"

    @server.tool(
        name="palaia_credentials_list",
        description=desc(
            "List the credentials this connection may use: name, what each is for, the "
            "hosts it works for and the environment variable names programs read it from. "
            "Never their values. Start here."
        ),
        annotations=ToolAnnotations(readOnlyHint=True, destructiveHint=False, idempotentHint=True),
        auth=_verified,
    )
    async def palaia_credentials_list() -> ToolResult:
        if (refused := _unverified_result()) is not None:
            return refused
        rows = [
            service.describe(c)
            for c in service.store.all()
            if c.granted_to("profile", profile, service.profile_generation_of(profile))
        ]
        if not rows:
            return ToolResult(
                content=(
                    "No credential is granted to this connection. The owner can add one in the "
                    f"palaia dashboard: {service.dashboard_link('')}"
                ),
                structured_content={"credentials": []},
            )
        lines = [
            f"{r['name']}: {r['purpose'] or '(no purpose given)'} — hosts "
            + ", ".join(r["hosts"])
            + (" (paused)" if r["paused"] else "")
            for r in rows
        ]
        return ToolResult(
            content=f"{len(rows)} credential(s):\n" + "\n".join(lines),
            structured_content={"credentials": rows},
        )

    @server.tool(
        name="palaia_api_request",
        description=desc(
            "Call a web API with one of your credentials. palaia adds the credential to the "
            "request (you never send it), sends it to the https:// URL, and returns the "
            "status, the useful headers and the body (text, or base64 for binary content; at "
            "most 1 MB). Redirects are returned, not followed. Refused when the credential is "
            "not granted to this connection, the URL is not one it is bound to, a rule blocks "
            "the call or today's limit is used up."
        ),
        annotations=ToolAnnotations(
            readOnlyHint=False, destructiveHint=False, idempotentHint=False, openWorldHint=True
        ),
        auth=_verified,
    )
    async def palaia_api_request(
        credential: Annotated[
            str,
            Field(
                validation_alias=AliasChoices("credential", "credential_name", "name"),
                description="The credential's name, from palaia_credentials_list.",
            ),
        ],
        url: Annotated[str, Field(description="The full https:// URL to call.")],
        method: Annotated[str, Field(description="GET, POST, PUT, PATCH or DELETE.")] = "GET",
        headers: Annotated[
            dict[str, str] | None,
            Field(description="Extra request headers, like Content-Type. No credentials."),
        ] = None,
        body: Annotated[str | None, Field(description="A text body, e.g. JSON.")] = None,
        body_base64: Annotated[
            str | None, Field(description="A binary body, base64-encoded, instead of body.")
        ] = None,
    ) -> ToolResult:
        if (refused := _unverified_result()) is not None:
            return refused
        if body is not None and body_base64 is not None:
            return ToolResult(content="Send body or body_base64, not both.", is_error=True)
        try:
            data = (
                base64.b64decode(body_base64, validate=True)
                if body_base64 is not None
                else (body or "").encode("utf-8")
            )
        except ValueError:
            return ToolResult(content="body_base64 is not valid base64.", is_error=True)
        if len(data) > MAX_REQUEST_BYTES:
            return ToolResult(
                content=f"The body is larger than {MAX_REQUEST_BYTES // (1024 * 1024)} MB.",
                is_error=True,
            )
        sent_headers = list((headers or {}).items())
        try:
            answer = await service.engine.forward(
                caller(),
                method,
                url,
                sent_headers,
                data,
                credential=credential,
            )
        except Refusal as refusal:
            return _refusal_result(refusal)
        collected = bytearray()
        truncated = False
        try:
            async for chunk in answer.body:
                if len(collected) + len(chunk) > MAX_RESULT_BYTES:
                    collected += chunk[: MAX_RESULT_BYTES - len(collected)]
                    truncated = True
                    break
                collected += chunk
        except Refusal as refusal:
            return _refusal_result(refusal)
        finally:
            await answer.body.aclose()
        shown = {k.lower(): v for k, v in answer.headers if k.lower() in SHOWN_HEADERS}
        payload = bytes(collected)
        result: dict[str, Any] = {"status": answer.status, "headers": shown, "truncated": truncated}
        if _is_text(shown.get("content-type", ""), payload):
            result["body"] = payload.decode("utf-8")
        else:
            result["body_base64"] = base64.b64encode(payload).decode()
        summary = f"HTTP {answer.status}" + (" (body cut at 1 MB)" if truncated else "")
        text = result.get("body")
        content = f"{summary}\n{text}" if text else f"{summary}, {len(payload)} bytes (base64)"
        return ToolResult(content=content, structured_content=result)

    return server


__all__ = ["CREDENTIAL_TOOL_NAMES", "CREDENTIALS_IDENTITY", "build_credentials_server"]
