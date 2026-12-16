"""When a signed-in app last made a request (issue #589).

An access key says when it was last used; an app that signs in through the
browser used to say only when it signed in, so the AI apps page could not
tell an app that works every day from one that signed in once and was
removed. What must hold:

* every request a tool set admits with an app's access token counts as that
  app's last request to that tool set, and ``/api/auth/sign-ins`` shows it;
* it costs at most one database write per app and tool set a minute, yet the
  list on the hub that answered is never a minute behind;
* the time is in ``oauth.sqlite3`` in the hub home, so it survives a restart
  and is in every backup (a backup archives the whole home);
* an access key, which has no audience, is not counted here (its own last
  use is ``/api/auth/tokens``' ``last_used_at``);
* a deleted tool set takes its times with it, so one created later under the
  same name starts unused.
"""

from __future__ import annotations

from datetime import UTC, datetime
from typing import Any

import pytest
from fastmcp.server.auth import AccessToken

from palaia_hub.oauth.service import AuthorizationServer
from palaia_hub.oauth.store import OAuthStore
from palaia_hub.oauth.usage import FLUSH_SECONDS, ClientUseRecorder, token_audience

from .harness import CIMD_CLIENT_ID, Harness
from .test_flow_e2e import _client
from .test_sign_ins_api import SIGN_INS, _sign_in_app

pytestmark = pytest.mark.anyio


def _iso(epoch: int) -> str:
    return datetime.fromtimestamp(epoch, UTC).isoformat(timespec="seconds").replace("+00:00", "Z")


def _stored(harness: Harness) -> int | None:
    rows = harness.store.live_sign_ins(harness.clock())
    assert len(rows) == 1, rows
    return rows[0][4]


async def test_a_signed_in_apps_last_request_is_listed_and_written_once_a_minute(
    harness: Harness,
) -> None:
    async with harness.app.router.lifespan_context(harness.app):
        scripted = await _client(harness)
        async with scripted.http:
            await scripted.sign_in()
            tokens = await _sign_in_app(scripted, "alpha")
            access = str(tokens["access_token"])
            listed = (await scripted.http.get(SIGN_INS)).json()
            assert listed[0]["last_used_at"] is None, "signed in, no request yet"

            harness.clock.advance(10)
            first = harness.clock()
            result = await scripted.call_tool("alpha", access, "work_memory_search", {"query": "x"})
            assert result.isError is not True
            listed = (await scripted.http.get(SIGN_INS)).json()
            assert listed[0]["last_used_at"] == _iso(first)
            assert _stored(harness) == first

            # Half a minute later: the list says so, the database is not written.
            harness.clock.advance(30)
            await scripted.call_tool("alpha", access, "work_memory_search", {"query": "y"})
            listed = (await scripted.http.get(SIGN_INS)).json()
            assert listed[0]["last_used_at"] == _iso(first + 30)
            assert _stored(harness) == first

            # A minute after the last write: written again.
            harness.clock.advance(FLUSH_SECONDS - 30)
            await scripted.call_tool("alpha", access, "work_memory_search", {"query": "z"})
            assert _stored(harness) == first + FLUSH_SECONDS

    # A restart: a new sign-in server on the same hub home reads it back.
    reopened = OAuthStore(harness.home)
    reopened.open()
    try:
        restarted = AuthorizationServer(
            settings=harness.server.settings,
            profile_scopes={p: [] for p in harness.profiles},
            store=reopened,
            key=harness.key,
            clock=harness.clock,
        )
        [app] = restarted.sign_ins()
    finally:
        reopened.close()
    assert app.client_id == CIMD_CLIENT_ID
    assert app.last_used_at == _iso(first + FLUSH_SECONDS)


async def test_a_request_to_another_tool_set_counts_for_that_one_only(harness: Harness) -> None:
    async with harness.app.router.lifespan_context(harness.app):
        scripted = await _client(harness)
        async with scripted.http:
            await scripted.sign_in()
            await _sign_in_app(scripted, "alpha")
            beta = await _sign_in_app(scripted, "beta")
            harness.clock.advance(5)
            await scripted.call_tool(
                "beta", str(beta["access_token"]), "work_memory_search", {"query": "x"}
            )
            listed = (await scripted.http.get(SIGN_INS)).json()

    assert {entry["profile"]: entry["last_used_at"] for entry in listed} == {
        "alpha": None,
        "beta": _iso(harness.clock()),
    }


async def test_a_refused_request_does_not_count(harness: Harness) -> None:
    async with harness.app.router.lifespan_context(harness.app):
        scripted = await _client(harness)
        async with scripted.http:
            await scripted.sign_in()
            tokens = await _sign_in_app(scripted, "alpha")
            harness.clock.advance(5)
            # alpha's token on beta: refused at the transport.
            refused = await scripted.http.get(
                "/mcp/beta/", headers={"Authorization": f"Bearer {tokens['access_token']}"}
            )
            assert refused.status_code == 401
            listed = (await scripted.http.get(SIGN_INS)).json()

    assert [entry["last_used_at"] for entry in listed] == [None]


async def test_an_access_key_is_not_counted_as_a_signed_in_app() -> None:
    class _Store:
        def __init__(self) -> None:
            self.writes: list[tuple[str, str, int]] = []

        def record_client_use(self, client_id: str, audience: str, at: int) -> None:
            self.writes.append((client_id, audience, at))

    store = _Store()
    recorder = ClientUseRecorder(store, clock=lambda: 100)  # type: ignore[arg-type]
    key = AccessToken(token="plt_x.y", client_id="x", scopes=[], claims={"iat": 1})
    await recorder.note(key)
    assert store.writes == []
    assert token_audience(key) is None

    app = AccessToken(token="jwt", client_id="app", scopes=[], claims={"aud": "https://h/alpha"})
    await recorder.note(app)
    assert store.writes == [("app", "https://h/alpha", 100)]
    assert recorder.latest("app", "https://h/alpha") == 100


async def test_a_failed_write_never_fails_the_request() -> None:
    class _Broken:
        def record_client_use(self, *_: Any) -> None:
            raise RuntimeError("OAuth store is not open — call open() first")

    recorder = ClientUseRecorder(_Broken(), clock=lambda: 7)  # type: ignore[arg-type]
    await recorder.note(
        AccessToken(token="jwt", client_id="app", scopes=[], claims={"aud": "https://h/a"})
    )
    assert recorder.latest("app", "https://h/a") == 7


def test_a_deleted_tool_set_takes_its_times_with_it(harness: Harness) -> None:
    audience = harness.audience("alpha")
    harness.store.record_client_use(CIMD_CLIENT_ID, audience, 50)
    harness.store.record_client_use(CIMD_CLIENT_ID, audience, 40)  # older: kept at 50
    harness.store.record_client_use(CIMD_CLIENT_ID, harness.audience("beta"), 60)
    with harness.store._write() as conn:  # noqa: SLF001 - reading the raw table
        before = dict(
            (str(r["audience"]), int(r["last_used_at"]))
            for r in conn.execute("SELECT audience, last_used_at FROM client_use")
        )
    assert before == {audience: 50, harness.audience("beta"): 60}

    harness.store.revoke_audience(audience, now=harness.clock())
    with harness.store._write() as conn:  # noqa: SLF001
        after = [str(r["audience"]) for r in conn.execute("SELECT audience FROM client_use")]
    assert after == [harness.audience("beta")]
