"""SPEC-705 extra round J3: profile generations, OAuth and access keys.

The class: **a profile's lifecycle (create, delete, removal from config.yaml,
a restart with a damaged or missing record) must, when any step fails or is
interrupted, leave the last consistent, published state — and nothing issued
to one generation of a profile (an access key, an OAuth code, grant, refresh
or access token) may count for another.**

Steps mapped, each with a failure injected below:

* create: write the new generation → change the live config and mount →
  write config.yaml (each fails: ENOSPC, a failed mount, a cancellation);
* delete: end the generation → unmount → write config.yaml → forget grants,
  revoke keys and sign-ins (each fails: ENOSPC on the generation, on
  config.yaml, on tokens.yaml);
* a start: adopt the profiles config.yaml names (first start, later starts,
  a profile added or removed by hand, a damaged record, a missing record,
  a record that cannot be written);
* OAuth: code issued → profile deleted/re-created → code exchanged; grant →
  restart without the profile → restart with it → refresh; access token
  minted in the same second as a re-creation.
"""

from __future__ import annotations

import asyncio
import contextlib
import errno
import json
import os
import time
from collections.abc import AsyncIterator, Callable
from pathlib import Path
from typing import Any

import httpx
import pytest
from auth._asgi_mcp_client import mcp_client_transport
from fastmcp import Client
from signed_in_owner import SignedInOwner

import palaia_hub.auth.store as token_store_module
from palaia_hub.config import load_config
from palaia_hub.gateway.dynamic import DynamicGateway
from palaia_hub.gateway.generations import FILE_NAME, MIGRATED_FILE_NAME, ProfileGenerations
from palaia_hub.oauth import AuthorizationServer, pkce
from palaia_hub.oauth.errors import OAuthError
from palaia_hub.oauth.models import ClientRow
from palaia_hub.serve import ProductionApp, build_production_app
from palaia_hub.state.harness import Scenario, run_matrix
from palaia_hub.vault import VaultRegistry

pytestmark = pytest.mark.anyio

ISSUER = "https://testserver"
SCOPES = ["vault:work:read", "vault:work:write"]
CLIENT_ID = "https://client.test/app.json"
REDIRECT = "https://client.test/callback"
VERIFIER = "v" * 64


@pytest.fixture
def anyio_backend() -> str:
    return "asyncio"


@contextlib.asynccontextmanager
async def _hub(home: Path, profiles: list[str]) -> AsyncIterator[tuple[ProductionApp, Any]]:
    """One start of a hub whose config.yaml names ``profiles``, with OAuth on."""
    if not (home / "vaults" / "work").exists():
        await VaultRegistry(home).create("work", home / "vaults" / "work", purpose="Work.")
    lines = "".join(f"    - path: {p}\n      vaults: [work]\n" for p in profiles)
    (home / "config.yaml").write_text(
        f"mode: locked\noauth:\n  enabled: true\n  issuer: {ISSUER}\n"
        f"gateway:\n  profiles:\n{lines}",
        encoding="utf-8",
    )
    config = load_config(home=home, create_if_missing=False)
    from palaia_hub.cli import _gateway_profiles_for_oauth, _profile_scopes

    scopes = dict(_profile_scopes(_gateway_profiles_for_oauth(config)))
    for path in ("default", "other", "spare", "curator"):
        scopes.setdefault(path, SCOPES)
    server = AuthorizationServer.build(config, scopes, home=home)
    server.store.put_client(
        ClientRow(
            client_id=CLIENT_ID,
            source="cimd",
            client_name="App",
            redirect_uris=(REDIRECT,),
            grant_types=("authorization_code", "refresh_token"),
            scopes=tuple(SCOPES),
            created_at=int(time.time()),
            last_seen_at=int(time.time()),
        )
    )
    built = await build_production_app(config, home=home, oauth_server=server)
    try:
        async with built.app.router.lifespan_context(built.app):
            yield built, server
    finally:
        await built.dynamic_gateway.aclose()
        if built.stash_store is not None:
            built.stash_store.close()
        server.store.close()


def _rest(built: ProductionApp) -> httpx.AsyncClient:
    transport = httpx.ASGITransport(app=SignedInOwner(built.app), raise_app_exceptions=False)
    return httpx.AsyncClient(transport=transport, base_url="http://hub.test")


async def _tools(built: ProductionApp, path: str, token: str) -> set[str] | None:
    """The tool names ``token`` sees on ``path``; ``None`` when it is refused."""
    transport = mcp_client_transport(built.app, f"{ISSUER}/mcp/{path}/", token=token)
    try:
        async with Client(transport) as client:
            return {t.name for t in await client.list_tools()}
    except Exception as exc:  # noqa: BLE001 - a refused token surfaces as a client error
        # 401: the key is refused; a deleted profile has no mount at all.
        if any(m in str(exc) for m in ("401", "nauthorized", "404", "Session terminated")):
            return None
        raise


def _code(server: Any, path: str, **extra: Any) -> str:
    code: str = server.store.create_code(
        client_id=CLIENT_ID,
        redirect_uri=REDIRECT,
        code_challenge=pkce.challenge_for(VERIFIER),
        audience=server.resources.audience(path),
        subject="owner",
        scopes=SCOPES,
        now=server.now(),
        ttl=120,
        **extra,
    )
    return code


def _exchange(server: Any, code: str) -> Any:
    return server.token(
        {
            "grant_type": "authorization_code",
            "code": code,
            "client_id": CLIENT_ID,
            "redirect_uri": REDIRECT,
            "code_verifier": VERIFIER,
        }
    )


def _refresh(server: Any, refresh_token: str) -> Any:
    return server.token(
        {"grant_type": "refresh_token", "refresh_token": refresh_token, "client_id": CLIENT_ID}
    )


def _fail_writes(
    monkeypatch: pytest.MonkeyPatch, name: str, *, err: int = errno.ENOSPC
) -> Callable[[], None]:
    """Make every atomic write onto a file called ``name`` fail with ``err``.

    Returns a function that frees the disk again.
    """
    real = os.replace
    failing = [True]

    def replace(src: Any, dst: Any, *args: Any, **kwargs: Any) -> None:
        if failing[0] and Path(dst).name == name:
            raise OSError(err, os.strerror(err), str(dst))
        real(src, dst, *args, **kwargs)

    monkeypatch.setattr(os, "replace", replace)

    def free() -> None:
        failing[0] = False

    return free


def _current(home: Path, path: str) -> Any:
    """What a restart would read for ``path`` from the record on disk."""
    raw = json.loads((home / FILE_NAME).read_text(encoding="utf-8"))
    return raw.get("profiles", raw).get(path)


# ------------------------------------------------ finding 1: OAuth codes, grants


async def test_a_code_issued_before_a_delete_is_refused_after_it(tmp_path: Path) -> None:
    """The reported probe: the pending code stayed valid after the delete."""
    async with _hub(tmp_path, ["default", "other"]) as (built, server):
        code = _code(server, "other")
        again = _code(server, "other")
        async with _rest(built) as rest:
            assert (await rest.delete("/api/gateway/profiles/other")).status_code == 204
            with pytest.raises(OAuthError):
                _exchange(server, code)
            created = await rest.post(
                "/api/gateway/profiles", json={"path": "other", "vaults": ["work"]}
            )
            assert created.status_code == 200, created.text
        with pytest.raises(OAuthError):
            _exchange(server, again)


async def test_a_code_of_an_earlier_generation_is_refused_without_any_revocation(
    tmp_path: Path,
) -> None:
    """Bound to the generation, not only revoked: deleted and re-created on the
    gateway directly (no revocation runs), the old code opens nothing, and
    the grant it produced is revoked."""
    async with _hub(tmp_path, ["default", "other"]) as (built, server):
        gateway = built.dynamic_gateway
        first = gateway.generation_id("other")
        code = _code(server, "other", generation=first)
        issued = _exchange(server, _code(server, "other", generation=first))
        await gateway.remove_profile("other")
        await gateway.upsert_profile("other", ["work"], auth=_auth(built, server, "other"))
        assert gateway.generation_id("other") != first
        with pytest.raises(OAuthError):
            _exchange(server, code)
        with pytest.raises(OAuthError):
            _refresh(server, issued.refresh_token)
        assert await _tools(built, "other", issued.access_token) is None
        # A code issued now, for the connection as it is, works.
        fresh = _exchange(server, _code(server, "other", generation=gateway.generation_id("other")))
        assert await _tools(built, "other", fresh.access_token) is not None


async def test_a_sign_in_does_not_survive_a_removal_from_config_yaml(tmp_path: Path) -> None:
    """The reported probe: three starts, the profile removed from config.yaml
    and added back — the old grant and its refresh token were still live."""
    async with _hub(tmp_path, ["default", "other"]) as (built, server):
        issued = _exchange(server, _code(server, "other"))
        grant = server.store.get_refresh_token(issued.refresh_token).grant_id
        key = built.token_store.create("app", "other", SCOPES)
    async with _hub(tmp_path, ["default"]) as (built, server):
        # Removed by hand: revoked at this start, like a delete in the dashboard.
        assert server.store.get_grant(grant).revoked_at is not None
        assert built.token_store.get(key.info.id).revoked_at is not None
    async with _hub(tmp_path, ["default", "other"]) as (built, server):
        with pytest.raises(OAuthError):
            _refresh(server, issued.refresh_token)
        assert await _tools(built, "other", issued.access_token) is None
        assert await _tools(built, "other", key.token) is None


async def test_a_code_for_a_deleted_profile_is_not_issued(tmp_path: Path) -> None:
    async with _hub(tmp_path, ["default", "other"]) as (built, server):
        async with _rest(built) as rest:
            assert (await rest.delete("/api/gateway/profiles/other")).status_code == 204
        with pytest.raises(OAuthError, match="does not exist"):
            server._generation_of(server.resources.canonical_audience("other"))


# ------------------------------------------------ finding 2: ids, not seconds


async def test_keys_issued_in_the_second_of_a_re_creation_are_told_apart(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """The reported probe: the verifier accepted the whole birth second."""
    async with _hub(tmp_path, ["default", "other"]) as (built, server):
        # Every issuance lands in one second, later than the re-creation
        # below: a check by time cannot tell them apart.
        second = int(time.time()) + 5
        monkeypatch.setattr(
            token_store_module,
            "_now",
            lambda: time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime(second)),
        )
        server._clock = lambda: second
        old_key = built.token_store.create("app", "other", SCOPES)
        old_oauth = _exchange(server, _code(server, "other"))
        async with _rest(built) as rest:
            assert (await rest.delete("/api/gateway/profiles/other")).status_code == 204
            created = await rest.post(
                "/api/gateway/profiles", json={"path": "other", "vaults": ["work"]}
            )
            assert created.status_code == 200, created.text
        # Revocation is not what refuses them: undo it.
        built.token_store._records[old_key.info.id] = built.token_store._records[
            old_key.info.id
        ].model_copy(update={"revoked_at": None})
        assert await _tools(built, "other", old_key.token) is None
        assert await _tools(built, "other", old_oauth.access_token) is None
        new_key = built.token_store.create("app", "other", SCOPES)
        assert await _tools(built, "other", new_key.token) is not None


async def test_a_key_of_a_deleted_connection_opens_no_hub_wide_mount(tmp_path: Path) -> None:
    async with _hub(tmp_path, ["default", "other"]) as (built, server):
        key = built.token_store.create("app", "other", SCOPES)
        await built.dynamic_gateway.remove_profile("other")  # no revocation
        transport = mcp_client_transport(built.app, f"{ISSUER}/mcp/stash/", token=key.token)
        with pytest.raises(Exception, match="401|nauthorized"):
            async with Client(transport) as client:
                await client.list_tools()


# ------------------------------------------------ finding 3: the record itself


async def test_a_damaged_record_closes_every_connection(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """The reported probe: a damaged record turned a birth of 150.75 into 0,
    so a key issued before the profile was created opened it again."""
    async with _hub(tmp_path, ["default"]) as (built, server):
        monkeypatch.setattr(token_store_module, "_now", lambda: "2026-01-01T00:00:00Z")
        early = built.token_store.create("app", "other", SCOPES)
        monkeypatch.undo()
        async with _rest(built) as rest:
            created = await rest.post(
                "/api/gateway/profiles", json={"path": "other", "vaults": ["work"]}
            )
            assert created.status_code == 200, created.text
        assert await _tools(built, "other", early.token) is None
    (tmp_path / FILE_NAME).write_text("{not json", encoding="utf-8")
    async with _hub(tmp_path, ["default", "other"]) as (built, server):
        assert await _tools(built, "other", early.token) is None
        # Locked, not guessed: even a key issued now opens nothing …
        assert (
            await _tools(built, "other", built.token_store.create("a", "other", SCOPES).token)
            is None
        )
        # … no code is issued, and the owner is told what to do.
        with pytest.raises(OAuthError):
            server._generation_of(server.resources.canonical_audience("other"))
        problem = built.dynamic_gateway.generations_problem
        assert problem is not None and "Fix: delete" in problem
        async with _rest(built) as rest:
            refused = await rest.post(
                "/api/gateway/profiles", json={"path": "spare", "vaults": ["work"]}
            )
        assert refused.status_code == 503 and "Fix:" in refused.json()["detail"]
        assert (tmp_path / FILE_NAME).read_text(encoding="utf-8") == "{not json"
    # The way out: the damaged file deleted, every connection starts anew.
    (tmp_path / FILE_NAME).unlink()
    async with _hub(tmp_path, ["default", "other"]) as (built, server):
        assert built.dynamic_gateway.generations_problem is None
        assert await _tools(built, "other", early.token) is None
        assert await _tools(built, "other", built.token_store.create("a", "other", SCOPES).token)


@pytest.mark.parametrize(
    "damage",
    [
        "[]",
        '{"version": 2, "profiles": {"default": {"id": "", "born": 1}}, "ended": []}',
        '{"version": 2, "profiles": {"default": {"id": "x", "born": "1"}}, "ended": []}',
        '{"version": 2, "profiles": {}, "ended": "other"}',
        '{"version": 9, "profiles": {}, "ended": []}',
        '{"default": {"id": "x", "born": 0}, ".ended": 5}',
        # #990: entries that contradict each other.
        '{"version": 2, "profiles": {"default": {"id": "x", "born": 1}}, "ended": ["default"]}',
        '{"version": 2, "profiles": {"default": {"id": "x", "born": 5, "legacy": true}}, '
        '"ended": []}',
        '{"version": 2, "profiles": {"a": {"id": "x", "born": 1}, "b": {"id": "x", "born": 2}}, '
        '"ended": []}',
        '{"version": 2, "profiles": {"default": {"id": "x", "born": -1}}, "ended": []}',
        # #990: not UTF-8.
        b'{"version": 2, "profiles": {"d\xff": {"id": "x", "born": 1}}, "ended": []}',
    ],
)
def test_every_kind_of_damage_locks_and_is_left_alone(tmp_path: Path, damage: str | bytes) -> None:
    raw = damage if isinstance(damage, bytes) else damage.encode("utf-8")
    (tmp_path / FILE_NAME).write_bytes(raw)
    (tmp_path / MIGRATED_FILE_NAME).write_text("{}", encoding="utf-8")
    generations = ProfileGenerations(tmp_path)
    assert generations.adopt(["default"]) == []
    assert generations.current("default") is None
    assert generations.problem is not None
    with pytest.raises(RuntimeError):
        generations.begin("other")
    generations.end("default")
    assert (tmp_path / FILE_NAME).read_bytes() == raw


def test_an_unreadable_record_locks(tmp_path: Path) -> None:
    (tmp_path / FILE_NAME).mkdir()  # reading it raises IsADirectoryError
    generations = ProfileGenerations(tmp_path)
    generations.adopt(["default"])
    assert generations.current("default") is None and generations.problem is not None


async def test_a_profile_added_to_config_yaml_after_the_first_start_is_new(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """The reported probe: such a profile was dated 0, letting older keys in."""
    async with _hub(tmp_path, ["default"]) as (built, server):
        monkeypatch.setattr(token_store_module, "_now", lambda: "2026-01-01T00:00:00Z")
        early = built.token_store.create("app", "other", SCOPES)
        monkeypatch.undo()
        legacy = built.dynamic_gateway.generation("default")
        assert legacy is not None and legacy.legacy
    assert (tmp_path / MIGRATED_FILE_NAME).exists()
    async with _hub(tmp_path, ["default", "other"]) as (built, server):
        added = built.dynamic_gateway.generation("other")
        assert added is not None and not added.legacy and added.born > 0
        assert await _tools(built, "other", early.token) is None
        assert await _tools(built, "other", built.token_store.create("a", "other", SCOPES).token)
        # The first start's profile stays legacy: keys from before still work.
        assert built.dynamic_gateway.generation("default") == legacy


async def test_rc15_keys_keep_working_on_the_profiles_of_the_first_start(tmp_path: Path) -> None:
    async with _hub(tmp_path, ["default"]) as (built, server):
        pass
    # An rc15 hub: keys and sign-ins from before any generation record.
    (tmp_path / FILE_NAME).unlink()
    (tmp_path / MIGRATED_FILE_NAME).unlink()
    async with _hub(tmp_path, ["default", "other"]) as (built, server):
        key = built.token_store.create("app", "other", SCOPES)
        record = built.token_store._records[key.info.id]
        built.token_store._records[key.info.id] = record.model_copy(update={"generation": None})
        assert await _tools(built, "other", key.token) is not None
        issued = _exchange(server, _code(server, "other"))
        assert _refresh(server, issued.refresh_token).access_token


async def test_a_missing_record_after_the_first_start_starts_every_connection_anew(
    tmp_path: Path,
) -> None:
    async with _hub(tmp_path, ["default", "other"]) as (built, server):
        key = built.token_store.create("app", "other", SCOPES)
        legacy = built.dynamic_gateway.generation("other")
    (tmp_path / FILE_NAME).unlink()
    async with _hub(tmp_path, ["default", "other"]) as (built, server):
        anew = built.dynamic_gateway.generation("other")
        assert anew is not None and legacy is not None
        assert anew.id != legacy.id and not anew.legacy
        assert await _tools(built, "other", key.token) is None


def test_a_record_that_cannot_be_written_at_a_start_locks_until_the_next(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    free = _fail_writes(monkeypatch, FILE_NAME)
    generations = ProfileGenerations(tmp_path)
    assert generations.adopt(["default"]) == []
    assert generations.current("default") is None
    assert generations.problem is not None and "free disk space" in generations.problem
    assert not (tmp_path / FILE_NAME).exists()
    free()
    again = ProfileGenerations(tmp_path)
    again.adopt(["default"])
    adopted = again.current("default")
    assert adopted is not None and adopted.legacy  # still the first start


def test_a_lost_marker_write_leaves_no_record_and_the_next_start_adopts_again(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """SPEC-707: the record and its mark are one change. A mark that cannot
    be written leaves neither, every connection stays closed in that run,
    and the next start is the first one with a record."""
    free = _fail_writes(monkeypatch, MIGRATED_FILE_NAME)
    failed = ProfileGenerations(tmp_path)
    assert failed.adopt(["default"]) == []
    assert failed.current("default") is None and failed.problem is not None
    free()
    assert not (tmp_path / MIGRATED_FILE_NAME).exists()
    assert not (tmp_path / FILE_NAME).exists()
    again = ProfileGenerations(tmp_path)
    again.adopt(["default", "other"])
    assert (tmp_path / MIGRATED_FILE_NAME).exists()
    adopted = again.current("other")
    assert adopted is not None and adopted.legacy
    # From then on a new profile is a new connection.
    later = ProfileGenerations(tmp_path)
    later.adopt(["default", "other", "third"])
    added = later.current("third")
    assert added is not None and not added.legacy


def _adopted(home: Path, paths: tuple[str, ...]) -> tuple[Any, ...]:
    """What a fresh start reads from the record: which connections it has,
    which of them are the legacy ones, which ended, and whether the first
    start is behind it. Ids are left out: every run sets up anew."""
    generations = ProfileGenerations(home)
    seen = tuple((p, g.legacy) for p in paths if (g := generations.current(p)) is not None)
    return (
        generations.problem,
        seen,
        tuple(sorted(generations._ended)),
        (home / MIGRATED_FILE_NAME).exists(),
    )


def _adopt(paths: list[str]) -> Callable[[Path], None]:
    def operation(home: Path) -> None:
        generations = ProfileGenerations(home)
        generations.adopt(paths)
        # adopt reports a change it could not save by locking every
        # connection, not by raising: for the harness that is the error.
        if generations.problem is not None:
            raise OSError(errno.ENOSPC, generations.problem)

    return operation


ALL = ("default", "other", "third")


def test_the_first_adoption_is_all_or_nothing_at_every_step(tmp_path: Path) -> None:
    """SPEC-707 harness: the record and its mark of the first start, failed
    at every write step in every mode, then a restart."""
    matrix = run_matrix(
        tmp_path / "runs",
        Scenario(
            setup=lambda home: None,
            operation=_adopt(["default", "other"]),
            observe=lambda home: _adopted(home, ALL),
        ),
    )
    assert matrix.before == (None, (), (), False)
    assert matrix.after == (None, (("default", True), ("other", True)), (), True)
    assert {"publish", "commit", "fsync-dir"} <= {s.name for s in matrix.steps}


def test_a_later_adoption_is_all_or_nothing_at_every_step(tmp_path: Path) -> None:
    """A later start: ``other`` was removed from config.yaml, ``third`` added."""
    matrix = run_matrix(
        tmp_path / "runs",
        Scenario(
            setup=_adopt(["default", "other"]),
            operation=_adopt(["default", "third"]),
            observe=lambda home: _adopted(home, ALL),
        ),
    )
    assert matrix.before == (None, (("default", True), ("other", True)), (), True)
    assert matrix.after == (None, (("default", True), ("third", False)), ("other",), True)


# ---------------------------------------- finding 4: create is all or nothing


async def _assert_absent(built: ProductionApp, home: Path, rest: httpx.AsyncClient) -> None:
    listed = {p["path"] for p in (await rest.get("/api/gateway/profiles")).json()}
    assert "spare" not in listed
    assert "spare" not in built.dynamic_gateway.profile_servers
    assert "spare" not in (home / "config.yaml").read_text(encoding="utf-8")
    assert _current(home, "spare") is None
    assert built.dynamic_gateway.generation("spare") is None


async def _assert_created(built: ProductionApp, rest: httpx.AsyncClient) -> None:
    created = await rest.post("/api/gateway/profiles", json={"path": "spare", "vaults": ["work"]})
    assert created.status_code == 200, created.text
    key = built.token_store.create("app", "spare", SCOPES)
    assert await _tools(built, "spare", key.token) is not None


@pytest.mark.parametrize("target", [FILE_NAME, "config.yaml"])
async def test_a_create_that_cannot_be_saved_changes_nothing(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, target: str
) -> None:
    """The reported probe (generation file): HTTP 500, then "already exists",
    a listed profile the gateway never mounted."""
    async with _hub(tmp_path, ["default"]) as (built, server):
        async with _rest(built) as rest:
            free = _fail_writes(monkeypatch, target)
            refused = await rest.post(
                "/api/gateway/profiles", json={"path": "spare", "vaults": ["work"]}
            )
            assert refused.status_code == 507, refused.text
            assert "disk is full" in refused.json()["detail"]
            await _assert_absent(built, tmp_path, rest)
            free()
            await _assert_created(built, rest)


async def test_a_create_whose_mount_fails_or_is_cancelled_changes_nothing(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    async with _hub(tmp_path, ["default"]) as (built, server):
        gateway = built.dynamic_gateway
        real = DynamicGateway._prepare_mount
        for failure in (RuntimeError("no mount"), asyncio.CancelledError()):

            async def broken(
                self: DynamicGateway, profile: Any, plan: Any = None, exc: BaseException = failure
            ) -> Any:
                raise exc

            monkeypatch.setattr(DynamicGateway, "_prepare_mount", broken)
            with pytest.raises(type(failure)):
                await gateway.upsert_profile("spare", ["work"], auth=_auth(built, server, "spare"))
            monkeypatch.setattr(DynamicGateway, "_prepare_mount", real)
            async with _rest(built) as rest:
                await _assert_absent(built, tmp_path, rest)
        async with _rest(built) as rest:
            await _assert_created(built, rest)


# ---------------------------------------- delete is all or nothing, too


async def test_a_delete_whose_generation_cannot_be_saved_changes_nothing(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    async with _hub(tmp_path, ["default", "other"]) as (built, server):
        key = built.token_store.create("app", "other", SCOPES)
        before = built.dynamic_gateway.generation("other")
        async with _rest(built) as rest:
            free = _fail_writes(monkeypatch, FILE_NAME)
            refused = await rest.delete("/api/gateway/profiles/other")
            assert refused.status_code == 507, refused.text
            free()
        assert built.dynamic_gateway.generation("other") == before
        assert "other" in built.dynamic_gateway.profile_servers
        assert await _tools(built, "other", key.token) is not None
        assert built.token_store.get(key.info.id).revoked_at is None


async def test_a_delete_whose_config_cannot_be_saved_puts_the_profile_back(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    async with _hub(tmp_path, ["default", "other"]) as (built, server):
        key = built.token_store.create("app", "other", SCOPES)
        issued = _exchange(server, _code(server, "other"))
        before = built.dynamic_gateway.generation("other")
        async with _rest(built) as rest:
            free = _fail_writes(monkeypatch, "config.yaml")
            refused = await rest.delete("/api/gateway/profiles/other")
            assert refused.status_code == 507, refused.text
            free()
            assert built.dynamic_gateway.generation("other") == before
            assert _current(tmp_path, "other")["id"] == before.id  # type: ignore[union-attr]
            assert await _tools(built, "other", key.token) is not None
            assert _refresh(server, issued.refresh_token).access_token
            assert (await rest.delete("/api/gateway/profiles/other")).status_code == 204
        assert await _tools(built, "other", key.token) is None


async def test_a_delete_whose_revocation_fails_still_closes_the_connection(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """The generation ended first; the revocation is finished at the next start."""
    async with _hub(tmp_path, ["default", "other"]) as (built, server):
        key = built.token_store.create("app", "other", SCOPES)
        async with _rest(built) as rest:
            free = _fail_writes(monkeypatch, "tokens.yaml")
            assert (await rest.delete("/api/gateway/profiles/other")).status_code == 204
            free()
        on_disk = token_store_module.TokenStore(tmp_path)
        assert on_disk.get(key.info.id).revoked_at is None
        assert await _tools(built, "other", key.token) is None
    async with _hub(tmp_path, ["default"]) as (built, server):
        assert built.token_store.get(key.info.id).revoked_at is not None


# ------------------------------------------------------------------ helpers


def _auth(built: ProductionApp, server: Any, path: str) -> Any:
    from palaia_hub.oauth.resources import ResourceRegistry
    from palaia_hub.oauth.verifier import build_profile_auth

    resources = server.resources
    if path not in resources.profiles:
        resources = ResourceRegistry(resources.issuer, [*resources.profiles, path])
    return build_profile_auth(
        [path], key=server.key, resources=resources, token_store=built.token_store
    )[path]


async def test_a_profile_the_first_memory_creates_is_a_new_connection(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """The setup's first memory mounts ``default`` through ``add_vault``: it
    gets a generation like a profile created in the dashboard, all or
    nothing."""
    from palaia_hub.gateway.config import GatewayConfig, VaultMountConfig
    from palaia_hub.gateway.fake_vault import FakeVaultService

    generations = ProfileGenerations(tmp_path)
    gateway = DynamicGateway(GatewayConfig(), {}, profile_generations=generations)
    vault = VaultMountConfig(key="work", name="work", purpose="Work.")
    try:
        free = _fail_writes(monkeypatch, FILE_NAME)
        with pytest.raises(OSError):
            await gateway.add_vault(vault, FakeVaultService(), profile_paths=["default"])
        assert gateway.config.profiles == [] and gateway.config.vaults == []
        assert gateway.generation("default") is None
        free()
        await gateway.add_vault(vault, FakeVaultService(), profile_paths=["default"])
        created = gateway.generation("default")
        assert created is not None and not created.legacy
        assert _current(tmp_path, "default")["id"] == created.id
    finally:
        await gateway.aclose()
