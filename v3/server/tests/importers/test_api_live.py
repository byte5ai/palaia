"""Importing from a service through its HTTP API (issue #1301).

Stand-ins hand out the records of the golden fixtures the way the services'
API descriptions say: in pages, with their totals and cursors. The import
jobs are the real ones over a real vault. What a service sends must import
like its export files, so importing those afterwards creates nothing.
"""

from __future__ import annotations

import asyncio
import contextlib
import io
import json
import re
import threading
import zipfile
from collections.abc import AsyncIterator, Callable
from pathlib import Path
from typing import Any
from urllib.parse import unquote

import httpx
import pytest

from palaia_hub.config import load_config
from palaia_hub.importers import api_live, api_readers, mempalace_live
from palaia_hub.importers import live as live_module
from palaia_hub.importers.jobs import ImportJob, ImportJobManager
from palaia_hub.importers.live import LiveImportError, LiveServer
from palaia_hub.serve import build_production_app
from palaia_hub.upstream.secrets import SecretStore
from palaia_hub.vault import VaultEngine, VaultRegistry

pytestmark = pytest.mark.anyio

FIXTURES = Path(__file__).parent.parent / "fixtures"
KEY = "fixture-service-key"
PAGE = 2


def _load(path: str) -> Any:
    return json.loads((FIXTURES / path).read_text(encoding="utf-8"))


class FakeService:
    """One service: answers a request as ``(method, path, query, body)``."""

    source = ""
    fixture = ""
    address = "https://service.example.com"
    header = ("authorization", f"Bearer {KEY}")

    def __init__(self) -> None:
        self.calls: list[tuple[str, str]] = []
        #: Added to every total.
        self.off_by = 0
        #: Answers before the service itself does, to disturb it.
        self.before: Callable[[httpx.Request], httpx.Response | None] = lambda _request: None

    def handle(self, request: httpx.Request) -> httpx.Response:
        path = request.url.raw_path.decode().split("?")[0]
        self.calls.append((request.method, path))
        early = self.before(request)
        if early is not None:
            return early
        name, value = self.header
        if request.headers.get(name) != value:
            return httpx.Response(401, json={"detail": "no"})
        body = json.loads(request.content) if request.content else None
        answer = self.answer(request.method, path, dict(request.url.params), body)
        if isinstance(answer, httpx.Response):
            return answer
        return httpx.Response(200, json=answer)

    def answer(self, method: str, path: str, query: dict[str, str], body: Any) -> Any:
        raise NotImplementedError

    def by_cursor(self, records: list[Any], query: dict[str, str], size: str) -> tuple[Any, Any]:
        start = int(query.get("cursor", "0"))
        end = start + int(query[size])
        return records[start:end], str(end) if end < len(records) else None


NOT_FOUND = httpx.Response(404, json={"detail": "not found"})


class Hindsight(FakeService):
    source = fixture = "hindsight"

    def answer(self, method: str, path: str, query: dict[str, str], body: Any) -> Any:
        items = _load("import-hindsight/source/hermes/memories-0.json")["items"]
        banks = [{"bank_id": "hermes"}, {"bank_id": "empty/one"}, {"bank_id": "third"}]
        start, size = int(query["offset"]), int(query["limit"])
        if path == "/v1/default/banks":
            return {"banks": banks[start : start + size], "total": len(banks)}
        bank = path.split("/")[4]
        assert bank in ("hermes", "empty%2Fone", "third")
        held = items if bank == "hermes" else []
        total = len(held) + self.off_by
        return {"items": held[start : start + size], "total": total, "limit": size, "offset": start}


class Mem0(FakeService):
    source = "mem0"
    fixture = "mem0-platform"
    header = ("authorization", f"Token {KEY}")

    def answer(self, method: str, path: str, query: dict[str, str], body: Any) -> Any:
        assert (method, path) == ("POST", "/v3/memories/")
        ((owner, anyone),) = body["filters"].items()
        assert anyone == "*"
        # A memory of a user and an agent is listed under both.
        records = _load("import-mem0-platform/source/page-1.json")["results"]
        held = {"user_id": records, "agent_id": records[:1]}.get(owner, [])
        page, size = int(query["page"]), int(query["page_size"])
        return {
            "count": len(held) + (self.off_by if held else 0),
            "next": "https://elsewhere.example.com" if page * size < len(held) else None,
            "previous": None,
            "results": held[(page - 1) * size : page * size],
        }


class Zep(FakeService):
    source = fixture = "zep"
    header = ("authorization", f"Api-Key {KEY}")

    def answer(self, method: str, path: str, query: dict[str, str], body: Any) -> Any:
        held = _load("import-zep/source/alex.json")
        graph = held["graph_uuid"]
        if path == "/users/list":
            records = [{"uuid": "u", "user_id": "alex", "graph_uuid": graph}]
        elif path == "/graphs/list":
            records = [{"uuid": graph}, {"uuid": "shared", "graph_id": "shared"}]
        else:
            _, _, of, kind, _ = path.split("/")
            records = held.get(kind.replace("-", "_"), []) if of == graph else []
        page, cursor = self.by_cursor(records, query, "page_size")
        answer = {"next_cursor": cursor, "total_size": len(records) + self.off_by}
        return {"items": page, **answer} if page else answer


class Supermemory(FakeService):
    source = fixture = "supermemory"

    def answer(self, method: str, path: str, query: dict[str, str], body: Any) -> Any:
        held = _load("import-supermemory/source/user_alex-001.json")["memories"]
        if path == "/ns":
            names = [{"namespace": name} for name in ("user_alex", "empty", "a b")]
            page, size = int(query["page"]), int(query["limit"])
            return {
                "namespaces": names[(page - 1) * size : page * size],
                "pagination": {"hasMore": page * size < len(names), "totalItems": len(names)},
            }
        assert body == {"include": {"forgotten": True}}
        records = held if path == "/ns/user_alex/list/memories" else []
        page_, cursor = self.by_cursor(records, query, "limit")
        paging: dict[str, Any] = {"nextCursor": cursor}
        if "cursor" not in query:
            paging["totalItems"] = len(records) + self.off_by
        return {"memories": page_, "documents": [], "chunks": [], "pagination": paging}


class Honcho(FakeService):
    source = fixture = "honcho"

    def answer(self, method: str, path: str, query: dict[str, str], body: Any) -> Any:
        if path.endswith("/card"):
            if path == "/v3/workspaces/hermes/peers/hermes/card" and query == {"target": "alex"}:
                card = _load("import-honcho/source/hermes/card-hermes-alex.json")["peer_card"]
                return {"peer_card": card}
            return NOT_FOUND if "/alex/" in path else {"peer_card": None}
        records = {
            "/v3/workspaces/list": [{"id": "hermes"}],
            "/v3/workspaces/hermes/peers/list": [{"id": "alex"}, {"id": "hermes"}],
            "/v3/workspaces/hermes/conclusions/list": _load(
                "import-honcho/source/hermes/conclusions-001.json"
            )["items"],
        }[path]
        page, size = int(query["page"]), int(query["size"])
        return {
            "items": records[(page - 1) * size : page * size],
            "total": len(records) + self.off_by,
            "page": page,
        }


class OpenViking(FakeService):
    source = fixture = "openviking"
    address = "http://service.example.com:1933/"
    header = ("x-api-key", KEY)

    def answer(self, method: str, path: str, query: dict[str, str], body: Any) -> Any:
        if path == "/api/v1/fs/ls":
            tree = {
                "viking://user": ["alex", "bo"],
                "viking://user/alex": ["memories", "peers"],
                "viking://user/alex/peers": [],
                "viking://user/bo": ["resources"],
            }
            if query["uri"] not in tree:
                return NOT_FOUND
            names = tree[query["uri"]]
            start = int(query["offset"])
            entries: list[dict[str, Any]] = [{"name": n, "isDir": True} for n in names]
            entries.append({"name": "profile.md", "isDir": False})
            return {"result": entries[start : start + 1], "has_more": start + 1 < len(entries)}
        assert body["uri"] == "viking://user/alex/memories"
        return httpx.Response(200, content=_zip(FIXTURES / "import-openviking" / "source"))


class Roam(FakeService):
    source = fixture = "roam"
    address = "https://roamresearch.com/#/app/team-wiki/page/abc"
    PEER = "https://peer-7.api.roamresearch.com:3001"

    def answer(self, method: str, path: str, query: dict[str, str], body: Any) -> Any:
        raise NotImplementedError

    def handle(self, request: httpx.Request) -> httpx.Response:
        if request.url.host == "api.roamresearch.com":
            self.calls.append((request.method, request.url.path))
            early = self.before(request)
            if early is not None:
                return early
            return httpx.Response(308, headers={"location": self.PEER + request.url.path})
        assert str(request.url).startswith(self.PEER)
        assert request.headers["x-authorization"] == f"Bearer {KEY}"
        pages = {page["uid"]: page for page in _load("import-roam/source/team-wiki.json")}
        body = json.loads(request.content)
        if request.url.path == "/api/graph/team-wiki/q":
            return httpx.Response(
                200, json={"result": [[uid, page["title"]] for uid, page in pages.items()]}
            )
        assert request.url.path == "/api/graph/team-wiki/pull-many"
        uids = re.findall(r'"([^"]+)"', body["eids"])
        got = [self._pulled(pages[uid], 0) for uid in uids]
        return httpx.Response(200, json={"result": got[: len(got) - self.off_by]})

    def _pulled(self, block: dict[str, Any], order: int) -> dict[str, Any]:
        words = {
            "title": ":node/title",
            "uid": ":block/uid",
            "string": ":block/string",
            "heading": ":block/heading",
            "create-time": ":create/time",
            "edit-time": ":edit/time",
        }
        raw: dict[str, Any] = {words[key]: block[key] for key in words if key in block}
        raw[":block/order"] = order
        if "children" in block:
            children = [self._pulled(child, n) for n, child in enumerate(block["children"])]
            raw[":block/children"] = children[::-1]  # they come in no order
        return raw


SERVICES = (Hindsight, Mem0, Zep, Supermemory, Honcho, OpenViking, Roam)
ALL = pytest.mark.parametrize("kind", SERVICES, ids=lambda kind: kind.source)


def _zip(folder: Path) -> bytes:
    buffer = io.BytesIO()
    with zipfile.ZipFile(buffer, "w") as archive:
        for path in sorted(p for p in folder.rglob("*") if p.is_file()):
            archive.write(path, path.relative_to(folder).as_posix())
    return buffer.getvalue()


@pytest.fixture(autouse=True)
def small_and_fast(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(live_module, "RETRY_DELAYS", (0.0, 0.0))
    monkeypatch.setattr(api_live, "MAX_WAIT", 0.0)
    monkeypatch.setattr(api_readers, "_PAGE", PAGE)
    monkeypatch.setattr(api_readers.RoamReader, "_BATCH", 3)
    monkeypatch.setattr(mempalace_live, "_PAGE", 4)


@pytest.fixture
async def engine(tmp_path: Path) -> VaultEngine:
    vault = VaultEngine(tmp_path / "vault", "work")
    await vault.open(purpose="service import test vault")
    return vault


@pytest.fixture
def secrets(tmp_path: Path) -> SecretStore:
    return SecretStore(tmp_path / "home")


@pytest.fixture
def jobs(tmp_path: Path, engine: VaultEngine, secrets: SecretStore) -> ImportJobManager:
    async def engine_for(_name: str) -> VaultEngine:
        return engine

    manager = ImportJobManager(tmp_path / "jobs", engine_for, free_bytes=lambda _path: 1 << 40)
    manager.access_keys = secrets
    return manager


def _serve(monkeypatch: pytest.MonkeyPatch, service: FakeService) -> None:
    """Every service connection of the jobs goes to ``service``."""

    def client(**named: Any) -> httpx.AsyncClient:
        return httpx.AsyncClient(transport=httpx.MockTransport(service.handle), **named)

    monkeypatch.setattr(api_live, "routed_client", client)


async def _create(jobs: ImportJobManager, service: FakeService, key: str = KEY) -> ImportJob:
    return await jobs.create(
        vault="work",
        source=service.source,
        transport="live",
        origin="My service",
        server=service.address,
        access_key=key,
    )


async def _preview(jobs: ImportJobManager, job: ImportJob) -> ImportJob:
    await jobs.preview(job.id)
    return await jobs.wait(job.id, 60)


async def _apply(jobs: ImportJobManager, job: ImportJob) -> dict[str, int]:
    await jobs.start_apply(job.id)
    job = await jobs.wait(job.id, 60)
    assert job.state == "done", job.error
    assert job.counts is not None
    return job.counts


async def _upload(jobs: ImportJobManager, source: str, fixture: str) -> ImportJob:
    data = _zip(FIXTURES / f"import-{fixture}" / "source")
    job = await jobs.create(
        vault="work",
        source=source,
        transport="upload",
        origin="export.zip",
        upload_name="export.zip",
        upload_size=len(data),
    )
    await jobs.receive_chunk(job.id, 0, data)
    return await _preview(jobs, job)


def _expected(fixture: str) -> int:
    return len(list((FIXTURES / f"import-{fixture}" / "expected" / "vault").rglob("*.md")))


@ALL
async def test_reads_everything_and_the_export_file_then_adds_nothing(
    jobs: ImportJobManager, monkeypatch: pytest.MonkeyPatch, kind: type[FakeService]
) -> None:
    service = kind()
    _serve(monkeypatch, service)
    job = await _preview(jobs, await _create(jobs, service))
    assert job.error is None
    created = (await _apply(jobs, job))["created"]
    assert created == _expected(service.fixture)

    again = await _apply(jobs, await _preview(jobs, await _create(jobs, service)))
    assert (again["created"], again["already_imported"]) == (0, created)
    counts = await _apply(jobs, await _upload(jobs, service.source, service.fixture))
    assert (counts["created"], counts["already_imported"]) == (0, created)


@ALL
async def test_the_key_is_kept_apart_and_removed_once_everything_is_read(
    jobs: ImportJobManager,
    secrets: SecretStore,
    monkeypatch: pytest.MonkeyPatch,
    caplog: pytest.LogCaptureFixture,
    kind: type[FakeService],
) -> None:
    caplog.set_level("DEBUG")
    service = kind()
    _serve(monkeypatch, service)
    job = await _create(jobs, service)
    assert secrets.get(f"import-{job.id}") == KEY
    job = await _preview(jobs, job)
    assert job.staged, job.error
    assert secrets.get(f"import-{job.id}") is None
    await _apply(jobs, job)
    for path in (p for p in jobs.root.rglob("*") if p.is_file()):
        assert KEY.encode() not in path.read_bytes()
    assert KEY not in caplog.text


@ALL
async def test_a_refused_key_says_so_and_imports_nothing(
    jobs: ImportJobManager, monkeypatch: pytest.MonkeyPatch, kind: type[FakeService]
) -> None:
    service = kind()
    service.before = lambda _request: httpx.Response(401)
    _serve(monkeypatch, service)
    job = await _preview(jobs, await _create(jobs, service))
    assert (job.state, job.staged, len(service.calls)) == ("open", False, 1)
    assert job.error is not None and "refused the access key" in job.error


@pytest.mark.parametrize(
    "kind", [k for k in SERVICES if k is not OpenViking], ids=lambda kind: kind.source
)
async def test_fewer_entries_than_the_service_counts_imports_nothing(
    jobs: ImportJobManager, monkeypatch: pytest.MonkeyPatch, kind: type[FakeService]
) -> None:
    service = kind()
    service.off_by = 1
    _serve(monkeypatch, service)
    job = await _preview(jobs, await _create(jobs, service))
    assert (job.state, job.staged) == ("open", False)
    assert job.error is not None and "rather than a part" in job.error


@ALL
async def test_an_answer_of_another_kind_imports_nothing(
    jobs: ImportJobManager, monkeypatch: pytest.MonkeyPatch, kind: type[FakeService]
) -> None:
    for answer in (
        httpx.Response(200, text="<html>Welcome</html>"),
        httpx.Response(200, json={"hello": "world"}),
        httpx.Response(200, json=[]),
    ):
        service = kind()
        service.before = lambda _request, answer=answer: answer  # type: ignore[misc]
        _serve(monkeypatch, service)
        job = await _preview(jobs, await _create(jobs, service))
        assert not job.staged
        assert job.error is not None and "differently than palaia expects" in job.error


async def test_a_repeated_cursor_ends_the_reading(
    jobs: ImportJobManager, monkeypatch: pytest.MonkeyPatch
) -> None:
    service = Zep()
    _serve(monkeypatch, service)
    service.before = lambda _request: httpx.Response(
        200, json={"items": [{"uuid": "x"}], "next_cursor": "same"}
    )
    job = await _preview(jobs, await _create(jobs, service))
    assert not job.staged and len(service.calls) == 2


async def test_a_short_failure_is_tried_again_and_a_lasting_one_keeps_the_key(
    jobs: ImportJobManager, secrets: SecretStore, monkeypatch: pytest.MonkeyPatch
) -> None:
    service = Supermemory()
    _serve(monkeypatch, service)

    def lost(request: httpx.Request) -> httpx.Response:
        raise httpx.ConnectError("lost", request=request)

    for trouble, said in (
        (lambda _request: httpx.Response(503), "an error (503)"),
        (lambda _request: httpx.Response(429, headers={"retry-after": "5"}), "no more requests"),
        (lost, "could not reach My service"),
    ):
        once = iter([True])
        service.before = lambda request, trouble=trouble, once=once: (  # type: ignore[misc]
            trouble(request) if next(once, False) else None
        )
        assert (await _preview(jobs, await _create(jobs, service))).staged

        service.before = trouble
        job = await _preview(jobs, await _create(jobs, service))
        assert (job.state, job.staged) == ("open", False)
        assert job.error is not None and said in job.error
        # The same job reads again, without asking for the key.
        assert secrets.get(f"import-{job.id}") == KEY
        service.before = lambda _request: None
        assert (await _preview(jobs, job)).staged


@pytest.mark.parametrize("kind", [Supermemory, Hindsight], ids=lambda kind: kind.source)
async def test_a_new_key_goes_on_where_the_old_one_ran_out(
    jobs: ImportJobManager,
    secrets: SecretStore,
    monkeypatch: pytest.MonkeyPatch,
    kind: type[FakeService],
) -> None:
    """Issue #1340: nothing read before the key ran out is asked for again."""
    whole = kind()
    _serve(monkeypatch, whole)
    assert (await _preview(jobs, await _create(jobs, whole))).staged

    service = kind()
    _serve(monkeypatch, service)
    good = len(whole.calls) - 1
    service.before = lambda _request: httpx.Response(401) if len(service.calls) > good else None
    job = await _preview(jobs, await _create(jobs, service))
    assert (job.state, job.staged) == ("open", False)
    assert job.error is not None and "refused the access key" in job.error
    # Refused once more: what was read until then still counts.
    assert not (await _preview(jobs, job)).staged

    name, value = service.header
    service.header = (name, value.replace(KEY, "fixture-second-key"))
    service.before = lambda _request: None
    asked = len(service.calls)
    await jobs.set_access_key(job.id, "fixture-second-key")
    job = await _preview(jobs, job)
    assert job.staged, job.error
    assert len(service.calls) - asked == 1
    assert (await _apply(jobs, job))["created"] == _expected(kind.fixture)
    assert secrets.get(f"import-{job.id}") is None
    assert not (jobs.root / job.id / "answers").exists()


async def test_answers_the_service_takes_back_are_not_used_for_ever(
    jobs: ImportJobManager, monkeypatch: pytest.MonkeyPatch
) -> None:
    """A place in a listing the service has forgotten meanwhile: the reading
    after it begins at the start."""
    service = Supermemory()
    _serve(monkeypatch, service)
    service.before = lambda _request: httpx.Response(401) if len(service.calls) > 1 else None
    job = await _preview(jobs, await _create(jobs, service))
    service.before = lambda _request: httpx.Response(400)
    job = await _preview(jobs, job)
    assert job.error is not None and "an error (400)" in job.error
    service.before = lambda _request: None
    asked = len(service.calls)
    assert (await _preview(jobs, job)).staged
    again = Supermemory()
    _serve(monkeypatch, again)
    assert (await _preview(jobs, await _create(jobs, again))).staged
    assert len(service.calls) - asked == len(again.calls)


async def test_a_key_is_replaced_only_while_it_is_needed(
    jobs: ImportJobManager, secrets: SecretStore, monkeypatch: pytest.MonkeyPatch
) -> None:
    service = Supermemory()
    _serve(monkeypatch, service)
    job = await _preview(jobs, await _create(jobs, service))
    assert job.staged
    with pytest.raises(ValueError, match="needs no access key"):
        await jobs.set_access_key(job.id, KEY)
    assert secrets.get(f"import-{job.id}") is None


async def test_an_import_whose_key_is_gone_says_so_and_asks_nothing(
    jobs: ImportJobManager, secrets: SecretStore, monkeypatch: pytest.MonkeyPatch
) -> None:
    """As when the hub stopped between storing the job and its key."""
    service = Hindsight()
    _serve(monkeypatch, service)
    job = await _create(jobs, service)
    secrets.delete(f"import-{job.id}")
    job = await _preview(jobs, job)
    assert job.error is not None and "no longer has the access key" in job.error
    assert (job.staged, service.calls) == (False, [])


async def test_a_cancelled_import_leaves_no_key(
    jobs: ImportJobManager, secrets: SecretStore
) -> None:
    job = await _create(jobs, Zep())
    await jobs.cancel(job.id)
    assert secrets.get(f"import-{job.id}") is None


async def test_cancelling_a_running_reading_stops_it_and_removes_files_and_key(
    jobs: ImportJobManager, secrets: SecretStore, monkeypatch: pytest.MonkeyPatch
) -> None:
    service = Hindsight()
    reading = asyncio.Event()

    async def handle(request: httpx.Request) -> httpx.Response:
        if request.url.path.endswith("/memories/list") and request.url.params["offset"] != "0":
            reading.set()
            await asyncio.Event().wait()  # a service that takes for ever
        return service.handle(request)

    monkeypatch.setattr(
        api_live,
        "routed_client",
        lambda **named: httpx.AsyncClient(transport=httpx.MockTransport(handle), **named),
    )
    job = await _create(jobs, service)
    await jobs.preview(job.id)
    await asyncio.wait_for(reading.wait(), 10)
    assert list((jobs.root / job.id / "files").rglob("*.json"))
    job = await asyncio.wait_for(jobs.cancel(job.id), 10)
    assert (job.state, job.staged) == ("cancelled", False)
    assert jobs._tasks == {}
    assert [p for p in (jobs.root / job.id).rglob("*") if p.name != "job.json"] == []
    assert secrets.get(f"import-{job.id}") is None


async def test_a_start_removes_the_key_of_every_job_that_is_read_or_finished(
    tmp_path: Path, jobs: ImportJobManager, secrets: SecretStore, monkeypatch: pytest.MonkeyPatch
) -> None:
    service = Hindsight()
    _serve(monkeypatch, service)

    def locked(_name: str) -> None:
        raise OSError("the store cannot be written right now")

    with monkeypatch.context() as broken:
        # As when the hub stops between storing the job and removing the key.
        broken.setattr(secrets, "delete", locked)
        read = await _preview(jobs, await _create(jobs, service))
        done = await _preview(jobs, await _create(jobs, service))
        await _apply(jobs, done)
        cancelled = await _create(jobs, service)
        await jobs.cancel(cancelled.id)
    waiting = await _create(jobs, service)
    assert read.staged
    ended = [f"import-{job.id}" for job in (read, done, cancelled)]
    assert all(secrets.get(name) == KEY for name in ended)

    again = ImportJobManager(jobs.root, jobs._engine_for, free_bytes=lambda _path: 1 << 40)
    again.access_keys = secrets
    await again.start()
    assert [secrets.get(name) for name in ended] == [None, None, None]
    # One that is still to be read keeps it.
    assert secrets.get(f"import-{waiting.id}") == KEY


async def test_a_key_is_stored_only_for_a_job_that_is(
    jobs: ImportJobManager, secrets: SecretStore, monkeypatch: pytest.MonkeyPatch
) -> None:
    """A stop in between leaves a job without its key, never a key alone."""
    stored: list[bool] = []
    ordinary = secrets.put

    def put(name: str, value: str) -> object:
        stored.append((jobs.root / name.removeprefix("import-") / "job.json").is_file())
        return ordinary(name, value)

    monkeypatch.setattr(secrets, "put", put)
    await _create(jobs, Zep())
    assert stored == [True]


class Listing:
    """A service whose listing comes in pages, and may change meanwhile."""

    def __init__(self, count: int, *, ident: str = "id") -> None:
        self.held = [{ident: f"m{n}", "text": f"Entry {n}"} for n in range(count)]
        self.pages = 0
        #: What happens after the page of this number was given.
        self.after: dict[int, Callable[[], None]] = {}
        self.stuck = False

    def page(self, start: int, size: int) -> tuple[list[dict[str, str]], int]:
        assert self.pages < 100, "this listing is read for ever"
        self.pages += 1
        start = 0 if self.stuck else start
        answer = self.held[start : start + size], len(self.held)
        self.after.get(self.pages, lambda: None)()
        return answer


def _hindsight(listing: Listing) -> Callable[..., Any]:
    def answer(_method: str, path: str, query: dict[str, str], _body: Any) -> Any:
        if path == "/v1/default/banks":
            banks = [{"bank_id": "one"}] if query["offset"] == "0" else []
            return {"banks": banks, "total": 1}
        items, total = listing.page(int(query["offset"]), int(query["limit"]))
        return {"items": items, "total": total, "limit": query["limit"], "offset": query["offset"]}

    return answer


def _hindsight_banks(listing: Listing) -> Callable[..., Any]:
    def answer(_method: str, path: str, query: dict[str, str], _body: Any) -> Any:
        if path == "/v1/default/banks":
            banks, total = listing.page(int(query["offset"]), int(query["limit"]))
            return {"banks": banks, "total": total}
        bank = path.split("/")[4]
        items = [{"id": bank, "text": bank}] if query["offset"] == "0" else []
        return {"items": items, "total": 1, "limit": query["limit"], "offset": query["offset"]}

    return answer


def _mem0(listing: Listing) -> Callable[..., Any]:
    def answer(_method: str, _path: str, query: dict[str, str], body: Any) -> Any:
        page, size = int(query["page"]), int(query["page_size"])
        if "user_id" not in body["filters"]:
            return {"count": 0, "next": None, "results": []}
        results, count = listing.page((page - 1) * size, size)
        more = listing.stuck or page * size < count
        return {"count": count, "next": "more" if more else None, "results": results}

    return answer


def _honcho(listing: Listing) -> Callable[..., Any]:
    def answer(_method: str, path: str, query: dict[str, str], _body: Any) -> Any:
        page, size = int(query["page"]), int(query["size"])
        if path == "/v3/workspaces/list":
            return {"items": [{"id": "w"}], "total": 1}
        if path.endswith("/peers/list"):
            return {"items": [], "total": 0}
        items, total = listing.page((page - 1) * size, size)
        return {"items": items, "total": total}

    return answer


def _supermemory(listing: Listing) -> Callable[..., Any]:
    def answer(_method: str, path: str, query: dict[str, str], _body: Any) -> Any:
        if path == "/ns":
            page, size = int(query["page"]), int(query["limit"])
            names, total = listing.page((page - 1) * size, size)
            more = listing.stuck or page * size < total
            return {"namespaces": names, "pagination": {"hasMore": more, "totalItems": total}}
        name = path.split("/")[2]
        return {"memories": [{"id": name}], "pagination": {"totalItems": 1}}

    return answer


READERS = pytest.mark.parametrize(
    ("kind", "answering", "ident"),
    [
        (Hindsight, _hindsight, "id"),
        (Hindsight, _hindsight_banks, "bank_id"),
        (Mem0, _mem0, "id"),
        (Honcho, _honcho, "id"),
        (Supermemory, _supermemory, "namespace"),
    ],
    ids=["hindsight", "hindsight-banks", "mem0", "honcho", "supermemory-namespaces"],
)


async def _read(
    monkeypatch: pytest.MonkeyPatch, kind: type[FakeService], answering: Any, listing: Listing
) -> list[str]:
    """The ids of everything the reader hands over, in every file."""
    service = kind()
    service.answer = answering(listing)  # type: ignore[method-assign]
    _serve(monkeypatch, service)

    async def progress(done: int, total: int) -> None:
        assert 0 <= done <= total

    found: list[str] = []
    paths: list[str] = []
    reader = live_module.api_readers()[kind.source]
    async with api_live.open_service(reader, service.address, KEY, name="My service") as opened:
        async for item in reader.read(opened, progress):
            assert item.content is not None
            paths.append(item.path)
            document = json.loads(item.content)
            records = next(document[k] for k in ("items", "results", "memories") if k in document)
            found += [record["id"] for record in records]
    assert len(set(paths)) == len(paths)
    return found


@READERS
async def test_an_entry_deleted_while_reading_hides_no_other(
    monkeypatch: pytest.MonkeyPatch, kind: type[FakeService], answering: Any, ident: str
) -> None:
    listing = Listing(7, ident=ident)
    # m2 moves to the page palaia has read already.
    listing.after = {1: lambda: listing.held.pop(0)}  # type: ignore[dict-item,return-value]
    found = await _read(monkeypatch, kind, answering, listing)
    assert sorted(found) == [f"m{n}" for n in range(7)]


@READERS
async def test_one_deleted_and_one_added_hide_no_other(
    monkeypatch: pytest.MonkeyPatch, kind: type[FakeService], answering: Any, ident: str
) -> None:
    """The total stays the same, so it alone would say all is well."""
    listing = Listing(7, ident=ident)

    def swap() -> None:
        del listing.held[0]
        listing.held.append({ident: "m7", "text": "New"})

    listing.after = {1: swap}
    found = await _read(monkeypatch, kind, answering, listing)
    assert sorted(found) == [f"m{n}" for n in range(8)]


@READERS
async def test_a_listing_that_keeps_changing_imports_nothing(
    monkeypatch: pytest.MonkeyPatch, kind: type[FakeService], answering: Any, ident: str
) -> None:
    listing = Listing(7, ident=ident)
    added = iter(range(7, 200))

    def swap() -> None:
        del listing.held[0]
        listing.held.append({ident: f"m{next(added)}", "text": "New"})

    listing.after = dict.fromkeys(range(1, 200, 3), swap)
    with pytest.raises(LiveImportError, match="kept changing while palaia was reading it"):
        await _read(monkeypatch, kind, answering, listing)


@READERS
@pytest.mark.parametrize("at", [0, 3, 1000], ids=["front", "middle", "end"])
async def test_a_listing_that_only_grows_is_read_completely(
    monkeypatch: pytest.MonkeyPatch, kind: type[FakeService], answering: Any, ident: str, at: int
) -> None:
    listing = Listing(7, ident=ident)
    added = iter(range(7, 200))

    def add() -> None:
        listing.held.insert(at, {ident: f"m{next(added)}", "text": "New"})

    listing.after = dict.fromkeys(range(1, 200, 3), add)
    found = await _read(monkeypatch, kind, answering, listing)
    assert {f"m{n}" for n in range(7)} <= set(found) and len(found) == len(set(found))
    assert listing.pages < 20


@READERS
async def test_an_entry_a_deletion_hid_is_found_though_the_listing_grew(
    monkeypatch: pytest.MonkeyPatch, kind: type[FakeService], answering: Any, ident: str
) -> None:
    """One deleted, two added: the total only ever grows, and m2 is passed."""
    listing = Listing(7, ident=ident)
    added = iter(range(7, 200))

    def add() -> None:
        listing.held.append({ident: f"m{next(added)}", "text": "New"})

    def change() -> None:
        del listing.held[0]
        add()
        add()

    listing.after = {1: change, **dict.fromkeys(range(4, 200, 3), add)}
    found = await _read(monkeypatch, kind, answering, listing)
    assert {f"m{n}" for n in range(7)} <= set(found)


async def test_banks_given_at_once_without_a_total_are_read(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """Hindsight before 1.0 knows no pages of banks."""

    def old(_listing: Listing) -> Callable[..., Any]:
        def answer(_method: str, path: str, query: dict[str, str], _body: Any) -> Any:
            if path == "/v1/default/banks":
                return {"banks": [{"bank_id": name} for name in ("one", "two", "three")]}
            bank = path.split("/")[4]
            items = [{"id": bank, "text": bank}] if query["offset"] == "0" else []
            return {"items": items, "total": 1}

        return answer

    assert await _read(monkeypatch, Hindsight, old, Listing(0)) == ["one", "two", "three"]


@READERS
async def test_a_listing_that_ignores_the_page_ends_with_a_message(
    monkeypatch: pytest.MonkeyPatch, kind: type[FakeService], answering: Any, ident: str
) -> None:
    listing = Listing(7, ident=ident)
    listing.stuck = True
    with pytest.raises(LiveImportError, match="gives the same entries again"):
        await _read(monkeypatch, kind, answering, listing)
    assert listing.pages == 2


async def _facts(listing: Listing) -> list[str]:
    async def call(_tool: str, arguments: dict[str, Any]) -> Any:
        page, total = listing.page(arguments["offset"], arguments["limit"])
        return {"timeline": page, "count": len(page), "total": total, **arguments}

    async def progress(done: int, total: int) -> None:
        assert 0 <= done <= total

    server = LiveServer("My palace", call, {}, frozenset({"mempalace_kg_timeline"}))
    pages = [
        json.loads(item.content or b"")
        async for item in mempalace_live.MemPalaceReader().read(server, progress)
    ]
    assert [page["offset"] for page in pages] == [
        sum(page["count"] for page in pages[:n]) for n in range(len(pages))
    ]
    assert pages[-1]["total"] == sum(page["count"] for page in pages)
    return [fact["text"] for page in pages for fact in page["timeline"]]


@pytest.mark.parametrize("place", [{"offset": 0}, {}])
async def test_facts_from_another_place_than_asked_import_nothing(place: dict[str, int]) -> None:
    """Two such pages can add up to the total and still leave facts out."""

    async def call(_tool: str, arguments: dict[str, Any]) -> Any:
        named = place if arguments["offset"] else {"offset": 0}
        return {"timeline": [{"subject": "a"}], "total": 2, **named}

    async def progress(_done: int, _total: int) -> None: ...

    server = LiveServer("My palace", call, {}, frozenset({"mempalace_kg_timeline"}))
    with pytest.raises(LiveImportError, match="rather than a part"):
        async for _item in mempalace_live.MemPalaceReader().read(server, progress):
            pass


async def test_a_fact_deleted_while_reading_hides_no_other() -> None:
    listing = Listing(11, ident="subject")
    listing.after = {1: lambda: listing.held.pop(0)}  # type: ignore[dict-item,return-value]
    assert sorted(await _facts(listing)) == sorted(f"Entry {n}" for n in range(11))

    # Two facts that say the same are two facts, however often it is read.
    listing = Listing(6, ident="subject")
    listing.held += listing.held[:2]
    assert len(await _facts(listing)) == 8

    listing = Listing(11, ident="subject")
    listing.stuck = True
    with pytest.raises(LiveImportError, match="gives the same entries again"):
        await _facts(listing)


async def test_a_large_page_becomes_several_files(
    jobs: ImportJobManager, monkeypatch: pytest.MonkeyPatch
) -> None:
    """A page of long entries may be larger than one file may be."""
    monkeypatch.setattr(api_live, "FILE_BYTES", 60)
    listing = Listing(5)
    assert len(await _read(monkeypatch, Hindsight, _hindsight, listing)) == 5
    items = list(api_live.record_items("a/b.json", {"total": 5}, "items", listing.held))
    assert [item.path for item in items] == ["a/b.json", "a/b-part2.json", "a/b-part3.json"]
    assert [item.required for item in items] == [True, True, False]


@pytest.mark.parametrize(
    ("kind", "target"),
    [
        (Mem0, "https://elsewhere.example.com"),
        (Roam, "https://elsewhere.example.com"),
        (Roam, "https://peer-1.api.roamresearch.com.example.com"),
        (Roam, "https://peer-1.api.roamresearch.com@example.com"),
        (Roam, "http://peer-1.api.roamresearch.com"),
    ],
)
async def test_the_key_never_follows_a_redirect_elsewhere(
    jobs: ImportJobManager, monkeypatch: pytest.MonkeyPatch, kind: type[FakeService], target: str
) -> None:
    service = kind()
    hosts: list[str] = []

    def moved(request: httpx.Request) -> httpx.Response:
        hosts.append(request.url.host)
        return httpx.Response(308, headers={"location": target + request.url.path})

    service.before = moved
    _serve(monkeypatch, service)
    job = await _preview(jobs, await _create(jobs, service))
    assert not job.staged
    assert job.error is not None and "answered with an error" not in job.error
    assert set(hosts) <= {"service.example.com", "api.roamresearch.com"} and len(hosts) == 1


@pytest.mark.parametrize(
    ("location", "said"),
    [
        (
            "https://eu.example.com/base/v3/memories/?key=canary",
            "has moved: it sends palaia on to another path on https://eu.example.com (301)",
        ),
        ("/login/canary/v3/memories/", "on to another path on https://service.example.com (301)"),
        (
            "https://service.example.com:8443/v3/memories",
            "on to https://service.example.com:8443 (",
        ),
        ("https://user:canary@eu.example.com/v3/memories/", "on to https://eu.example.com ("),
        ("/login?next=canary", "on to https://service.example.com (301) instead of"),
        ("https://sso.example.com/canary/start", "on to https://sso.example.com (301) instead of"),
        ("", "differently than palaia expects"),
        ("https://service.example.com/v3/memories/", "instead of answering"),
    ],
)
async def test_a_redirect_is_named_with_the_address_to_enter(
    jobs: ImportJobManager, monkeypatch: pytest.MonkeyPatch, location: str, said: str
) -> None:
    service = Mem0()
    service.before = lambda _request: httpx.Response(301, headers={"location": location})
    _serve(monkeypatch, service)
    job = await _preview(jobs, await _create(jobs, service))
    assert job.error is not None and said in job.error
    assert "canary" not in job.error and "Check again later" not in job.error
    assert len(service.calls) == 1


def _package(entries: dict[str, bytes]) -> bytes:
    buffer = io.BytesIO()
    with zipfile.ZipFile(buffer, "w", zipfile.ZIP_DEFLATED) as archive:
        archive.writestr("memories/_ovpack/manifest.json", b"{}")
        for name, content in entries.items():
            archive.writestr(name, content)
    return buffer.getvalue()


async def _packaged(
    jobs: ImportJobManager, monkeypatch: pytest.MonkeyPatch, package: bytes
) -> ImportJob:
    service = OpenViking()
    service.before = lambda request: (
        httpx.Response(200, content=package) if request.url.path.endswith("/export") else None
    )
    _serve(monkeypatch, service)
    return await _preview(jobs, await _create(jobs, service))


async def test_a_damaged_package_is_said_in_plain_words(
    jobs: ImportJobManager, monkeypatch: pytest.MonkeyPatch
) -> None:
    whole = _package({"memories/a.md": bytes(range(97, 123)) * 400})
    at = whole.index(b"memories/a.md") + len(b"memories/a.md")
    in_the_middle = whole[:at] + b"\xff" * 20 + whole[at + 20 :]
    for package in (in_the_middle, whole[: len(whole) // 2], b"PK\x03\x04"):
        job = await _packaged(jobs, monkeypatch, package)
        assert not job.staged
        assert job.error is not None and "sent a damaged package" in job.error
        assert "ov export viking://user/alex/memories memories.ovpack" in job.error
        assert "decompress" not in job.error


@pytest.mark.parametrize("name", ["a; id", "$(id)", "a b", "`id`", "a\nid"])
async def test_a_name_from_the_service_is_never_part_of_a_command(name: str) -> None:
    service = OpenViking()
    uri = f"viking://user/{name}/memories"
    async with api_live.open_service(
        live_module.api_readers()["openviking"], service.address, KEY, name="My service"
    ) as opened:
        with pytest.raises(LiveImportError) as caught:
            async for _item in api_readers._unpack(opened, b"PK", "alex", uri):
                pass
    assert name not in str(caught.value) and "with 'ov export' where" in str(caught.value)


async def test_a_package_over_the_limit_is_refused_before_it_is_unpacked(
    jobs: ImportJobManager, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr(api_readers, "MAX_UNPACKED_BYTES", 5_000_000)
    package = _package({f"memories/{n}.md": b"a" * 1_000_000 for n in range(6)})
    assert len(package) < 100_000
    read: list[object] = []
    monkeypatch.setattr(zipfile.ZipFile, "open", lambda *named: read.append(named))
    job = await _packaged(jobs, monkeypatch, package)
    assert not job.staged and read == []
    assert job.error is not None and "too large to read directly (7 files, 5 MB" in job.error
    assert "ov export" in job.error


async def test_a_package_is_unpacked_off_the_event_loop_one_file_at_a_time(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    package = _package({f"memories/{n}.md": b"text" for n in range(3)})
    threads: list[int] = []
    ordinary = zipfile.ZipFile.open

    def open_(self: zipfile.ZipFile, *args: Any, **named: Any) -> Any:
        threads.append(threading.get_ident())
        return ordinary(self, *args, **named)

    monkeypatch.setattr(zipfile.ZipFile, "open", open_)
    service = OpenViking()
    async with api_live.open_service(
        live_module.api_readers()["openviking"], service.address, KEY, name="x"
    ) as opened:
        async for number, _item in _counted(
            api_readers._unpack(opened, package, "alex", "viking://user/alex/memories")
        ):
            assert len(threads) == number
    assert len(threads) == 4 and threading.get_ident() not in threads


async def _counted(items: AsyncIterator[Any]) -> AsyncIterator[tuple[int, Any]]:
    number = 0
    async for item in items:
        number += 1
        yield number, item


class BigRoam(Roam):
    """A graph far larger than one file may be; every page names another."""

    def __init__(self, sizes: list[int]) -> None:
        super().__init__()
        self.pages = [
            {
                "title": f"Page {n}",
                "uid": f"page{n:05}",
                "create-time": 1764577200000,
                "children": [
                    {"uid": f"b{n:08}", "string": f"see ((b{(n + 1) % len(sizes):08}))"},
                    {"uid": f"t{n:08}", "string": "word " * (size // 5)},
                ],
            }
            for n, size in enumerate(sizes)
        ]

    def handle(self, request: httpx.Request) -> httpx.Response:
        if request.url.host == "api.roamresearch.com":
            return super().handle(request)
        held = {str(page["uid"]): page for page in self.pages}
        if request.url.path.endswith("/q"):
            rows = [[uid, page["title"]] for uid, page in held.items()]
            return httpx.Response(200, json={"result": rows})
        uids = re.findall(r'"([^"]+)"', json.loads(request.content)["eids"])
        return httpx.Response(200, json={"result": [self._pulled(held[u], 0) for u in uids]})

    def exported(self) -> bytes:
        """Roam's own JSON export of the graph."""
        return json.dumps(self.pages, indent=1).encode()


async def test_a_large_roam_graph_is_read_whole_and_so_is_its_export(
    jobs: ImportJobManager, monkeypatch: pytest.MonkeyPatch
) -> None:
    """Issue #1308: 16 MB is the most one file may have in memory, not the
    most a graph may have; neither way leaves a page or a reference out."""
    service = BigRoam([1_500_000] * 14)
    _serve(monkeypatch, service)
    job = await _preview(jobs, await _create(jobs, service))
    assert job.error is None
    files = sorted((jobs.root / job.id / "files").iterdir())
    assert files[0].name == "team-wiki.json" and files[1].name == "team-wiki.part-002.json"
    assert sum(path.stat().st_size for path in files) > 16 * 1024 * 1024
    counts = await _apply(jobs, job)
    assert (counts["created"], counts["unmappable"]) == (14, 0)
    engine = await jobs._engine_for("work")
    bodies = [
        (await engine.read_note(entry.permalink)).body
        for entry in engine.catalog.values()
        if entry.permalink and entry.permalink.startswith("imported/")
    ]
    # Each reference was resolved, also the ones into another part.
    assert sum("see ![[imported/roam/team-wiki/page-" in body for body in bodies) == 14

    export = service.exported()
    assert len(export) > 16 * 1024 * 1024
    job = await jobs.create(
        vault="work",
        source="auto",
        transport="upload",
        origin="team-wiki.json",
        upload_name="team-wiki.json",
        upload_size=len(export),
    )
    for start in range(0, len(export), 8_000_000):
        await jobs.receive_chunk(job.id, start, export[start : start + 8_000_000])
    job = await _preview(jobs, job)
    assert (job.error, job.detected_source) == (None, "roam")
    counts = await _apply(jobs, job)
    assert (counts["created"], counts["already_imported"], counts["unmappable"]) == (0, 14, 0)


async def test_a_roam_page_too_large_alone_is_named_and_the_others_come_in(
    jobs: ImportJobManager, monkeypatch: pytest.MonkeyPatch
) -> None:
    service = BigRoam([10, 17 * 1024 * 1024, 10])
    _serve(monkeypatch, service)
    job = await _preview(jobs, await _create(jobs, service))
    assert job.error is None and job.preview_counts is not None
    assert job.preview_counts["created"] == 2
    report = jobs.report(job.id, "preview")
    assert report is not None
    (skipped,) = report["skipped"]
    assert skipped["source_path"] == "team-wiki/Page 1.json"
    assert "Move part of its blocks to another page" in skipped["reason"]


async def test_a_reader_makes_only_the_calls_it_names(monkeypatch: pytest.MonkeyPatch) -> None:
    service = Mem0()
    _serve(monkeypatch, service)
    reader = live_module.api_readers()["mem0"]
    async with api_live.open_service(reader, service.address, KEY, name="x") as opened:
        for method, path in (("POST", "/v1/memories/"), ("GET", "/v3/memories/")):
            with pytest.raises(AssertionError):
                await opened.ask(method, path)  # type: ignore[arg-type]
    assert service.calls == []


async def test_an_id_cannot_leave_its_place_in_the_path(
    jobs: ImportJobManager, monkeypatch: pytest.MonkeyPatch
) -> None:
    service = Hindsight()
    bank = "../../admin?x=1#y"

    def answer(request: httpx.Request) -> httpx.Response:
        if request.url.path == "/v1/default/banks":
            banks = [{"bank_id": bank}] if request.url.params["offset"] == "0" else []
            return httpx.Response(200, json={"banks": banks, "total": 1})
        return httpx.Response(200, json={"items": [], "total": 0})

    service.before = answer
    _serve(monkeypatch, service)
    await _preview(jobs, await _create(jobs, service))
    (asked,) = {path for _method, path in service.calls if path != "/v1/default/banks"}
    assert unquote(asked.split("/")[4]) == bank and asked.endswith("/memories/list")


async def test_a_file_the_import_cannot_take_ends_the_reading(
    jobs: ImportJobManager, monkeypatch: pytest.MonkeyPatch
) -> None:
    service = Roam()
    _serve(monkeypatch, service)
    monkeypatch.setattr(
        api_readers,
        "json_item",
        lambda path, _doc: live_module.LiveItem(f"../{path}", content=b"[]", required=True),
    )
    job = await _preview(jobs, await _create(jobs, service))
    assert not job.staged
    assert job.error is not None and "cannot take what My service holds" in job.error


@pytest.mark.parametrize(
    ("address", "said"),
    [
        ("service.example.com", "not a web address"),
        ("ftp://service.example.com", "not a web address"),
        ("https://", "not a web address"),
        ("https://me:secret@service.example.com", "Leave the user name"),
    ],
)
async def test_an_address_palaia_cannot_ask_is_refused_at_once(
    jobs: ImportJobManager, address: str, said: str
) -> None:
    service = Zep()
    service.address = address
    with pytest.raises(LiveImportError, match=said):
        await _create(jobs, service)
    assert jobs.list() == []


@pytest.mark.parametrize("key", ["fixture\nkey", "fixture-kéy"])
async def test_a_key_no_header_can_carry_is_never_quoted(
    jobs: ImportJobManager, caplog: pytest.LogCaptureFixture, key: str
) -> None:
    caplog.set_level("DEBUG")
    job = await _preview(jobs, await _create(jobs, Zep(), key=key))
    assert not job.staged
    assert job.error is not None and "characters no key has" in job.error
    assert "fixture" not in job.error and key not in caplog.text


async def test_a_missing_key_is_named_where_one_is_needed(jobs: ImportJobManager) -> None:
    with pytest.raises(LiveImportError, match="without an access key"):
        await _create(jobs, Zep(), key="")
    assert (await _create(jobs, Honcho(), key="")).state == "open"  # may run without one


async def test_mempalace_facts_import_like_the_files_the_ai_app_brings(
    jobs: ImportJobManager,
) -> None:
    facts = [
        fact
        for offset in (0, 4, 8)
        for fact in _load(f"import-mempalace/source/kg-timeline-{offset:03}.json")["timeline"]
    ]
    total = len(facts)

    async def call(tool: str, arguments: dict[str, Any]) -> Any:
        assert tool == "mempalace_kg_timeline"
        start = arguments["offset"]
        page = facts[start : start + arguments["limit"]]
        return {"entity": "all", "timeline": page, "count": len(page), "total": total, **arguments}

    @contextlib.asynccontextmanager
    async def connect(_key: str) -> Any:
        tools = {
            "mempalace_kg_timeline": frozenset({"entity", "limit", "offset"}),
            "mempalace_delete": frozenset({"drawer_id"}),
        }
        yield LiveServer("My palace", call, tools)

    jobs.connect = connect

    async def create() -> ImportJob:
        return await jobs.create(
            vault="work", source="mempalace", transport="live", origin="My palace", server="mp"
        )

    job = await _preview(jobs, await create())
    assert job.error is None
    created = (await _apply(jobs, job))["created"]
    assert created == _expected("mempalace")
    counts = await _apply(jobs, await _upload(jobs, "mempalace", "mempalace"))
    assert (counts["created"], counts["already_imported"]) == (0, created)

    total += 1  # one fact it counts but does not hand out
    job = await _preview(jobs, await create())
    assert not job.staged
    assert job.error is not None and "rather than a part" in job.error


async def test_the_dashboard_reads_a_service(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """What the import page calls, through the app ``palaia serve`` runs."""
    service = Supermemory()
    _serve(monkeypatch, service)
    home = tmp_path / "home"
    registry = VaultRegistry(home)
    await registry.create("work", home / "vaults" / "work", purpose="Work vault.")
    production = await build_production_app(load_config(home=home), home=home)
    try:
        async with (
            production.app.router.lifespan_context(production.app),
            httpx.AsyncClient(
                transport=httpx.ASGITransport(app=production.app), base_url="https://testserver"
            ) as http,
        ):
            listed = (await http.get("/api/vaults/import-sources")).json()["sources"]
            kinds = {source["name"]: source["live_kind"] for source in listed}
            assert {name for name, kind in kinds.items() if kind == "api"} == {
                fake.source for fake in SERVICES
            }
            assert {name for name, kind in kinds.items() if kind == "server"} == {
                "basic-memory",
                "mempalace",
            }
            url = "/api/vaults/work/import/live"
            body = {"source": "supermemory", "address": service.address, "access_key": KEY}
            missing = await http.post(url, json={**body, "access_key": ""})
            assert missing.status_code == 400 and "access key" in missing.text
            # What is wrong with the request is said without repeating the key.
            wrong = await http.post(url, json={**body, "access_key": [KEY]})
            assert wrong.status_code == 422 and KEY not in wrong.text

            created = await http.post(url, json=body)
            job = created.json()
            assert job["origin"] == "Supermemory (service.example.com)"
            assert job["keyed"] is True
            replaced = await http.put(
                f"/api/import/jobs/{job['id']}/access-key", json={"access_key": KEY}
            )
            assert replaced.status_code == 200 and KEY not in replaced.text
            await http.post(f"/api/import/jobs/{job['id']}/preview", json={})
            for _ in range(500):
                shown = await http.get(f"/api/import/jobs/{job['id']}")
                if shown.json()["state"] == "open" and shown.json()["preview_counts"]:
                    break
                await asyncio.sleep(0.02)
            assert shown.json()["preview_counts"]["created"] == _expected("supermemory")
            stored = await http.get("/api/secrets")
            for answer in (created, shown, stored):
                assert KEY not in answer.text
            assert job["id"] not in stored.text
    finally:
        await production.dynamic_gateway.aclose()
        if production.stash_store is not None:
            production.stash_store.close()
        for index in production.indexes.values():
            await index.close()
