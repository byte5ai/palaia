"""When each signed-in app last made a request (issue #589).

An access key has its last use in ``tokens_last_used.json``
(:mod:`palaia_hub.auth.store`), so the AI apps page can say "last request
2 min ago" for an app that connects with one. An app that signs in through
the browser presents a short-lived access JWT instead, which no store looks
up: until this, the hub knew only when such an app signed in, not whether
it still uses palaia.

Every access JWT that verifies is noted here, per app (``client_id``) and
resource (the token's ``aud``, one per tool set). The time is kept in
memory on every request and written to ``client_use`` in ``oauth.sqlite3``
on the first request of an app this process and then at most once every
:data:`FLUSH_SECONDS` per app and resource — never a database write per
request. The file lives in the hub home, so the time survives a restart and
is in every backup; what a restart can lose is at most the last minute.

:meth:`palaia_hub.oauth.service.AuthorizationServer.sign_ins` reads the
stored time and the newer one in memory, so the dashboard is never a minute
behind on the hub that answered.
"""

from __future__ import annotations

import asyncio
import logging
import sqlite3
from collections.abc import Callable

from fastmcp.server.auth import AccessToken

from .store import OAuthStore

logger = logging.getLogger("palaia_hub.oauth.usage")

#: At most one ``client_use`` write per app and resource in this many seconds.
FLUSH_SECONDS = 60


def token_audience(access: AccessToken) -> str | None:
    """The resource an access token was issued for: its ``aud`` claim.

    palaia's sign-in server issues exactly one audience per token
    (:mod:`palaia_hub.oauth.service`); a list is read for its first entry
    rather than refused, since the verifier already accepted it.
    """
    aud = access.claims.get("aud")
    if isinstance(aud, str):
        return aud or None
    if isinstance(aud, list) and aud and isinstance(aud[0], str):
        return aud[0] or None
    return None


class ClientUseRecorder:
    """Last request per signed-in app and resource, written at most once a minute."""

    def __init__(
        self,
        store: OAuthStore,
        *,
        clock: Callable[[], int],
        flush_seconds: int = FLUSH_SECONDS,
    ) -> None:
        self._store = store
        self._clock = clock
        self._flush_seconds = flush_seconds
        #: ``(client_id, audience)`` → the newest request this process saw.
        self._latest: dict[tuple[str, str], int] = {}
        #: ``(client_id, audience)`` → when that pair was last written.
        self._written: dict[tuple[str, str], int] = {}

    async def note(self, access: AccessToken) -> None:
        """Record one verified request. Never raises: a request must not
        fail because its time could not be written."""
        audience = token_audience(access)
        if not access.client_id or audience is None:
            return
        key = (access.client_id, audience)
        now = self._clock()
        self._latest[key] = max(now, self._latest.get(key, now))
        written = self._written.get(key)
        if written is not None and now - written < self._flush_seconds:
            return
        self._written[key] = now
        try:
            await asyncio.to_thread(self._store.record_client_use, key[0], key[1], now)
        except (sqlite3.Error, RuntimeError):
            logger.warning("could not save when a signed-in app last made a request")

    def latest(self, client_id: str, audience: str) -> int | None:
        """The newest request of ``client_id`` to ``audience`` this process saw."""
        return self._latest.get((client_id, audience))

    def forget(self, client_id: str | None = None, audience: str | None = None) -> None:
        """Drop the in-memory times of an app, a resource, or both, when the
        store drops theirs (a deleted app, a deleted tool set)."""
        for key in [
            k
            for k in self._latest
            if (client_id is None or k[0] == client_id) and (audience is None or k[1] == audience)
        ]:
            self._latest.pop(key, None)
            self._written.pop(key, None)


__all__ = ["FLUSH_SECONDS", "ClientUseRecorder", "token_audience"]
