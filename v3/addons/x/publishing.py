"""One pending, signed preview per MCP session. The private key stays off the hub."""

import base64
import json
import os
import re
import secrets
import threading
import time
import unicodedata

from cryptography.exceptions import InvalidSignature
from cryptography.hazmat.primitives.asymmetric.ed25519 import Ed25519PublicKey
from fastmcp import Context
from fastmcp.exceptions import ToolError
from xdk.posts.models import CreateRequest

TTL = 300


def validate(text):
    # Conservative upper bound. Never shorten a URL or count a joined emoji as one.
    def weight(c):
        return (
            1
            if ord(c) <= 4351
            or 8192 <= ord(c) <= 8205
            or 8208 <= ord(c) <= 8223
            or 8242 <= ord(c) <= 8247
            else 2
        )

    if not text.strip() or sum(map(weight, text)) > 280:
        raise ToolError("Enter a nonempty post within the 280 character limit.")
    if any(unicodedata.category(c) in ("Cc", "Cs", "Cf") and c not in "\n\u200d" for c in text):
        raise ToolError("Remove invisible control characters.")
    if re.search(r"(?i)(?:x|twitter)\.com/\S*status(?:es)?/|t\.co/", text):
        raise ToolError("Remove the link to another post. Only standalone posts are supported.")
    if len(re.findall(r"\$[A-Za-z]", text)) > 1:
        raise ToolError("Use at most one cashtag.")


def identity(client):
    me = client.users.get_me().data
    if not me or me.id != os.getenv("X_USER_ID"):
        raise ToolError("Check the connected X account ID before publishing.")
    return me.id, me.username


def install_publisher(mcp, connection):
    try:
        key = Ed25519PublicKey.from_public_bytes(
            base64.b64decode(os.environ["X_APPROVAL_KEY"], validate=True)
        )
    except ValueError:
        raise RuntimeError("Replace the X approval public key in settings.") from None
    lock = threading.Lock()
    pending = {}

    @mcp.tool
    def preview_post(text: str, ctx: Context) -> dict:
        """Prepare a standalone post. Give the exact preview to the user for local approval."""
        validate(text)
        with connection(user=True) as client:
            uid, handle = identity(client)
        entry = {
            "action": "palaia.x.publish",
            "id": uid,
            "handle": handle,
            "text": text,
            "nonce": secrets.token_hex(16),
            "expires": int(time.time()) + TTL,
        }
        preview = json.dumps(entry, ensure_ascii=False, separators=(",", ":"))
        with lock:
            now = time.monotonic()
            for session in list(pending):
                if pending[session][0] <= now:
                    del pending[session]
            if len(pending) >= 128 and ctx.session_id not in pending:
                raise ToolError("Too many pending previews. Try again in five minutes.")
            pending[ctx.session_id] = (now + TTL, preview)
        return {
            "preview": preview,
            "instructions": "Review this preview in the X approval page within five minutes.",
        }

    @mcp.tool(annotations={"destructiveHint": True, "idempotentHint": False})
    def publish_post(approval: str, ctx: Context) -> dict:
        """Publish the latest preview in this session once, using its user's signature."""
        with lock:
            expires, preview = pending.get(ctx.session_id, (0, None))
            if not preview or expires <= time.monotonic():
                raise ToolError("No current preview. Prepare a new post for approval.")
            try:
                key.verify(base64.b64decode(approval, validate=True), preview.encode())
            except (InvalidSignature, ValueError):
                raise ToolError(
                    "Approval does not match the current preview. Review it again."
                ) from None
            del pending[ctx.session_id]
        entry = json.loads(preview)
        with connection(user=True) as client:
            if identity(client) != (entry["id"], entry["handle"]) or time.monotonic() >= expires:
                raise ToolError("Account changed or approval expired. Request a new preview.")
            try:
                result = client.posts.create(body=CreateRequest(text=entry["text"]))
                pid = result.data.id
                if not pid:
                    raise ValueError
            except Exception:
                raise ToolError(
                    "Publication unconfirmed. Check the account timeline before posting again."
                ) from None
        return {"id": pid, "link": f"https://x.com/{entry['handle']}/status/{pid}"}
