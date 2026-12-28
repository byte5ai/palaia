"""The services palaia reads through their HTTP API (issue #1301).

Each reader yields the files the service's export step writes
(``guide_sources/``), so the import source maps both alike. The calls come
from the services' published API descriptions, checked 2026-12-27; the
source modules name the versions of the record formats.

========== =================================================================
Service    Listing
========== =================================================================
Hindsight  ``GET /v1/default/banks`` and ``.../{bank}/memories/list``, by
           ``offset``, each with its ``total``
Mem0       ``POST /v3/memories/`` once per kind of owner (``{"user_id": "*"}``
           and so on; a call without an owner is refused), by ``page``, with
           ``count``
Zep        ``POST /users/list`` and ``/graphs/list``, then the five listings
           of each graph, all by ``cursor``
Supermem.  ``GET /ns`` and ``POST /ns/{ns}/list/memories`` (v5), by
           ``cursor``, with ``totalItems``
Honcho     ``POST /v3/workspaces/list`` and ``.../conclusions/list``, by
           ``page``, with ``total``; the peer cards of every peer about
           itself and of every pair that has a conclusion
OpenViking ``GET /api/v1/fs/ls`` for the users and their peers, ``POST
           /api/v1/pack/export`` for the memories of each
Roam       ``POST /api/graph/{graph}/q`` for the pages, ``/pull-many`` for
           their blocks (as Roam's own backend SDK calls them)
========== =================================================================
"""

from __future__ import annotations

import asyncio
import io
import re
import zipfile
import zlib
from collections.abc import AsyncIterator, Iterator, Mapping
from datetime import UTC, datetime
from functools import partial
from typing import Any, Literal
from urllib.parse import unquote, urlsplit

from .api_live import (
    ApiReader,
    ApiService,
    Route,
    file_name,
    fits,
    in_files,
    json_item,
    plain_base,
    record_items,
    segment,
    too_large,
)
from .items import BOUNDED_METHODS, COMPRESSION_REASON, JOB_LIMITS
from .live import LiveImportError, LiveItem, Page, Progress, whole_listing
from .roam_source import part_name

_PAGE = 100
#: One segment of a request path, as :func:`segment` writes it.
_ID = r"[^/?#]+"


def _route(method: Literal["GET", "POST"], pattern: str) -> Route:
    return Route(method, re.compile(pattern))


def _text(value: Any) -> str:
    return value if isinstance(value, str) else ""


def _nothing(service: ApiService) -> LiveImportError:
    return LiveImportError(f"There is nothing to import in {service.name}.")


class _Bearer:
    """What most services share."""

    default_address = ""
    key_required = True
    redirect_re: re.Pattern[str] | None = None
    routes: tuple[Route, ...] = ()

    def base(self, address: str) -> str:
        return plain_base(address)

    def headers(self, key: str) -> dict[str, str]:
        return {"Authorization": f"Bearer {key}"}


async def _cursor_pages(
    service: ApiService,
    path: str,
    *,
    body: Any,
    limit: str,
    next_of: Any,
) -> AsyncIterator[Any]:
    """Every page of a listing that hands out the cursor of the next one."""
    cursor: str | None = None
    used: set[str] = set()
    while True:
        page = await service.ask("POST", path, params={limit: _PAGE, "cursor": cursor}, body=body)
        yield page
        cursor = next_of(page)
        if not cursor:
            return
        if not isinstance(cursor, str) or cursor in used:
            raise service.unexpected()
        used.add(cursor)


class HindsightReader(_Bearer):
    source = "hindsight"
    default_address = "https://api.hindsight.vectorize.io"
    example_url = "https://api.hindsight.vectorize.io"
    key_required = False
    routes: tuple[Route, ...] = (
        _route("GET", r"/v1/default/banks"),
        _route("GET", rf"/v1/default/banks/{_ID}/memories/list"),
    )

    async def _pages(self, service: ApiService, path: str, key: str) -> AsyncIterator[Page]:
        offset = 0
        while True:
            answer = await service.ask("GET", path, params={"limit": _PAGE, "offset": offset})
            records = service.records(answer, key)
            yield Page(records, answer.get("total"), answer)
            if not records:
                return
            offset += len(records)

    async def read(self, service: ApiService, progress: Progress) -> AsyncIterator[LiveItem]:
        banks: list[str] = []
        async for page in whole_listing(
            service.name, lambda: self._pages(service, "/v1/default/banks", "banks"), _bank_id
        ):
            banks += [_bank_id(bank) for bank in page.records]
        if not all(banks):
            raise service.unexpected()
        folders: set[str] = set()
        done = 0
        for bank_id in banks:
            folder = file_name(bank_id, folders)
            path = f"/v1/default/banks/{segment(bank_id)}/memories/list"
            read = 0
            async for page in whole_listing(
                service.name, partial(self._pages, service, path, "items")
            ):
                for item in record_items(
                    f"{folder}/memories-{read}", page.answer, "items", page.records
                ):
                    yield item
                read += len(page.records)
                await progress(done + read, done + max(read, _count(page.total)))
            done += read
        if not done:
            raise _nothing(service)


def _bank_id(bank: Any) -> str:
    return _text(bank.get("bank_id")) if isinstance(bank, dict) else ""


def _count(value: Any) -> int:
    return value if isinstance(value, int) else 0


class Mem0Reader(_Bearer):
    source = "mem0"
    default_address = "https://api.mem0.ai"
    example_url = "https://api.mem0.ai"
    routes: tuple[Route, ...] = (_route("POST", r"/v3/memories/"),)

    def headers(self, key: str) -> dict[str, str]:
        return {"Authorization": f"Token {key}"}

    async def _pages(self, service: ApiService, owner: str) -> AsyncIterator[Page]:
        number = 1
        while True:
            answer = await service.ask(
                "POST",
                "/v3/memories/",
                params={"page": number, "page_size": _PAGE},
                body={"filters": {owner: "*"}, "show_expired": True},
            )
            records = service.records(answer, "results")
            yield Page(records, answer.get("count"), answer)
            if not answer.get("next"):
                return
            if not records:
                raise service.unexpected()
            number += 1

    async def read(self, service: ApiService, progress: Progress) -> AsyncIterator[LiveItem]:
        seen: set[str] = set()
        for owner in ("user_id", "agent_id", "app_id", "run_id"):
            number = 0
            async for page in whole_listing(service.name, partial(self._pages, service, owner)):
                number += 1
                # A memory of a user and an agent is in both listings: the
                # import takes it once, by its id.
                for item in record_items(
                    f"{owner}-{number:04d}", page.answer, "results", page.records
                ):
                    yield item
                seen.update(str(r.get("id")) for r in page.records if isinstance(r, dict))
                await progress(len(seen), max(len(seen), _count(page.total)))
        if not seen:
            raise _nothing(service)


class ZepReader(_Bearer):
    source = "zep"
    default_address = "https://api.getzep.com/api/v4"
    example_url = "https://api.getzep.com/api/v4"
    _KINDS = {
        "edges": "edges",
        "nodes": "nodes",
        "observations": "observations",
        "thread_summaries": "thread-summaries",
        "episodes": "episodes",
    }
    routes: tuple[Route, ...] = (
        _route("POST", r"/(users|graphs)/list"),
        _route("POST", rf"/graphs/{_ID}/({'|'.join(_KINDS.values())})/list"),
    )

    def headers(self, key: str) -> dict[str, str]:
        return {"Authorization": f"Api-Key {key}"}

    async def _list(self, service: ApiService, path: str) -> list[Any]:
        found: list[Any] = []
        total: Any = None
        async for page in _cursor_pages(
            service,
            path,
            body={},
            limit="page_size",
            next_of=lambda page: page.get("next_cursor"),
        ):
            if not isinstance(page, dict):
                raise service.unexpected()
            if page.get("items") is not None:  # left out when there are none
                found += service.records(page, "items")
            elif page.get("next_cursor") or not page.keys() <= {
                "items",
                "next_cursor",
                "total_size",
            }:
                raise service.unexpected()
            total = page.get("total_size")
        service.check_total(len(found), total)
        return found

    async def read(self, service: ApiService, progress: Progress) -> AsyncIterator[LiveItem]:
        graphs: dict[str, str] = {}
        for user in await self._list(service, "/users/list"):
            if not isinstance(user, dict):
                raise service.unexpected()
            graph = _text(user.get("graph_uuid"))
            if graph:
                graphs[graph] = _text(user.get("user_id")) or _text(user.get("uuid")) or graph
        for entry in await self._list(service, "/graphs/list"):
            if not isinstance(entry, dict) or not _text(entry.get("uuid")):
                raise service.unexpected()
            graphs.setdefault(
                entry["uuid"],
                _text(entry.get("graph_id")) or _text(entry.get("name")) or entry["uuid"],
            )
        names: set[str] = set()
        read = 0
        await progress(0, len(graphs))
        for number, (graph, owner) in enumerate(graphs.items(), 1):
            name = file_name(owner, names)
            head = {"zep_export": 1, "user_id": owner, "graph_uuid": graph}
            for kind, route in self._KINDS.items():
                records = await self._list(service, f"/graphs/{segment(graph)}/{route}/list")
                read += len(records)
                for item in record_items(f"{name}/{kind}", head, kind, records):
                    yield item
            await progress(number, len(graphs))
        if not read:
            raise _nothing(service)


class SupermemoryReader(_Bearer):
    source = "supermemory"
    default_address = "https://api.supermemory.ai"
    example_url = "https://api.supermemory.ai"
    routes: tuple[Route, ...] = (_route("GET", r"/ns"), _route("POST", rf"/ns/{_ID}/list/memories"))

    async def _namespaces(self, service: ApiService) -> AsyncIterator[Page]:
        number = 1
        while True:
            answer = await service.ask("GET", "/ns", params={"page": number, "limit": _PAGE})
            found = service.records(answer, "namespaces")
            paging = answer.get("pagination")
            if not isinstance(paging, dict):
                raise service.unexpected()
            yield Page(found, paging.get("totalItems"), answer)
            if not paging.get("hasMore"):
                return
            if not found:
                raise service.unexpected()
            number += 1

    async def read(self, service: ApiService, progress: Progress) -> AsyncIterator[LiveItem]:
        namespaces: list[str] = []
        async for spaces in whole_listing(
            service.name, lambda: self._namespaces(service), _namespace
        ):
            namespaces += [_namespace(entry) for entry in spaces.records]
        if not all(namespaces):
            raise service.unexpected()
        names: set[str] = set()
        done = 0
        for namespace in namespaces:
            name = file_name(namespace, names)
            ids: set[str] = set()
            total: Any = None
            number = 0
            async for page in _cursor_pages(
                service,
                f"/ns/{segment(namespace)}/list/memories",
                # Forgotten ones too: the report names them, as for a file.
                body={"include": {"forgotten": True}},
                limit="limit",
                next_of=lambda page: (page.get("pagination") or {}).get("nextCursor"),
            ):
                memories = service.records(page, "memories")
                if number == 0:  # pages asked for by cursor carry no count
                    total = (page.get("pagination") or {}).get("totalItems")
                number += 1
                if memories:
                    head = {**page, "namespace": namespace}
                    for item in record_items(f"{name}-{number:04d}", head, "memories", memories):
                        yield item
                ids.update(str(m.get("id")) for m in memories if isinstance(m, dict))
                done += len(memories)
                await progress(done, max(done, done - len(ids) + _count(total)))
            service.check_total(len(ids), total)
        if not done:
            raise _nothing(service)


def _namespace(entry: Any) -> str:
    return _text(entry.get("namespace")) if isinstance(entry, dict) else ""


class HonchoReader(_Bearer):
    source = "honcho"
    default_address = "https://api.honcho.dev"
    example_url = "https://api.honcho.dev"
    key_required = False
    routes: tuple[Route, ...] = (
        _route("POST", r"/v3/workspaces/list"),
        _route("POST", rf"/v3/workspaces/{_ID}/(peers|conclusions)/list"),
        _route("GET", rf"/v3/workspaces/{_ID}/peers/{_ID}/card"),
    )

    async def _once(self, service: ApiService, path: str) -> AsyncIterator[Page]:
        number = 1
        while True:
            # Oldest first: what is added meanwhile lands on the last page.
            answer = await service.ask(
                "POST", path, params={"page": number, "size": _PAGE, "reverse": "true"}, body={}
            )
            items = service.records(answer, "items")
            # An empty last page names an upper bound, not a count.
            exact = answer.get("total_kind", "exact") == "exact" and (items or number == 1)
            yield Page(items, answer.get("total") if exact else None, answer)
            if len(items) < _PAGE:
                return
            number += 1

    def _pages(self, service: ApiService, path: str) -> AsyncIterator[Page]:
        return whole_listing(service.name, lambda: self._once(service, path))

    async def read(self, service: ApiService, progress: Progress) -> AsyncIterator[LiveItem]:
        workspaces = [
            _text(entry.get("id")) if isinstance(entry, dict) else ""
            async for page in self._pages(service, "/v3/workspaces/list")
            for entry in page.records
        ]
        if not all(workspaces):
            raise service.unexpected()
        folders: set[str] = set()
        done = found = 0
        for workspace in workspaces:
            folder = file_name(workspace, folders)
            at = f"/v3/workspaces/{segment(workspace)}"
            pairs: dict[tuple[str, str], None] = {}
            number = 0
            async for page in self._pages(service, f"{at}/conclusions/list"):
                number += 1
                head = {**page.answer, "workspace": workspace}
                for item in record_items(
                    f"{folder}/conclusions-{number:04d}", head, "items", page.records
                ):
                    yield item
                for entry in page.records:
                    if isinstance(entry, dict):
                        observer = _text(entry.get("observer_id"))
                        observed = _text(entry.get("observed_id"))
                        if observer and observed:
                            pairs[observer, observed] = None
                found += len(page.records)
                done += len(page.records)
                await progress(done, max(done, _count(page.total)))
            async for page in self._pages(service, f"{at}/peers/list"):
                for peer in page.records:
                    if not isinstance(peer, dict) or not _text(peer.get("id")):
                        raise service.unexpected()
                    pairs[peer["id"], peer["id"]] = None
            cards: set[str] = set()
            for index, (observer, target) in enumerate(pairs, 1):
                card = await service.ask(
                    "GET",
                    f"{at}/peers/{segment(observer)}/card",
                    params={"target": target} if target != observer else None,
                    missing={},
                )
                if not isinstance(card, dict):
                    raise service.unexpected()
                if card.get("peer_card"):
                    found += 1
                    name = file_name(f"card-{observer}-{target}", cards)
                    yield json_item(
                        f"{folder}/{name}.json",
                        {**card, "workspace": workspace, "observer": observer, "target": target},
                    )
                await progress(done + index, done + len(pairs))
            done += len(pairs)
        if not found:
            raise _nothing(service)


class OpenVikingReader(_Bearer):
    source = "openviking"
    example_url = "http://openviking.example.com:1933"
    key_required = False
    routes: tuple[Route, ...] = (
        _route("GET", r"/api/v1/fs/ls"),
        _route("POST", r"/api/v1/pack/export"),
    )

    def headers(self, key: str) -> dict[str, str]:
        return {"X-API-Key": key}

    async def _entries(self, service: ApiService, uri: str) -> AsyncIterator[Page]:
        offset = 0
        while True:
            answer = await service.ask(
                "GET",
                "/api/v1/fs/ls",
                params={"uri": uri, "output": "original", "limit": 1000, "offset": offset},
                missing={"result": []},
            )
            entries = service.records(answer, "result")
            yield Page(entries, None, answer)
            if not answer.get("has_more"):
                return
            if not entries:
                raise service.unexpected()
            offset += len(entries)

    async def _folders(self, service: ApiService, uri: str) -> list[str]:
        """The names of the folders directly under ``uri``; none if it is
        not there."""
        names: list[str] = []
        async for page in whole_listing(
            service.name, lambda: self._entries(service, uri), _entry_name
        ):
            for entry in page.records:
                if not _entry_name(entry):
                    raise service.unexpected()
                if entry.get("isDir"):
                    names.append(_entry_name(entry).strip("/"))
        return names

    async def read(self, service: ApiService, progress: Progress) -> AsyncIterator[LiveItem]:
        owners: list[str] = []
        for user in await self._folders(service, "viking://user"):
            at = f"viking://user/{user}"
            places = [at] + [
                f"{at}/peers/{peer}" for peer in await self._folders(service, f"{at}/peers")
            ]
            owners += [
                place for place in places if "memories" in await self._folders(service, place)
            ]
        names: set[str] = set()
        await progress(0, len(owners))
        for number, owner in enumerate(owners, 1):
            data = await service.raw(
                "POST",
                "/api/v1/pack/export",
                body={"uri": f"{owner}/memories", "include_vectors": False, "wait": True},
            )
            name = file_name(owner.removeprefix("viking://user/"), names)
            # One file at a time, on a worker thread: neither the hub's other
            # requests nor its memory feel how large the package is.
            files = _unpack(service, data, name)
            while (item := await asyncio.to_thread(next, files, None)) is not None:
                yield item
            await progress(number, len(owners))
        if not owners:
            raise _nothing(service)


def _entry_name(entry: Any) -> str:
    return _text(entry.get("name")) if isinstance(entry, dict) else ""


def _unpack(service: ApiService, data: bytes, folder: str) -> Iterator[LiveItem]:
    """The files of a package, under ``folder``, unpacked one by one. Paths
    and the total size are checked by the job."""
    limit = JOB_LIMITS.max_item_bytes
    complete = False
    try:
        with zipfile.ZipFile(io.BytesIO(data)) as archive:
            for entry in archive.infolist():
                if entry.is_dir():
                    continue
                path = f"{folder}/{entry.filename}"
                complete = complete or path.endswith("_ovpack/manifest.json")
                if entry.file_size > limit:
                    reason = f"larger than {limit // (1024 * 1024)} MB; shorten it in OpenViking"
                    yield LiveItem(path, reason=reason)
                    continue
                if entry.compress_type not in BOUNDED_METHODS:
                    yield LiveItem(path, reason=COMPRESSION_REASON)
                    continue
                try:
                    stamp = datetime(*entry.date_time, tzinfo=UTC)
                except ValueError:
                    stamp = None
                with archive.open(entry) as handle:
                    # Never more than it declares, whatever it unpacks to.
                    content = handle.read(entry.file_size)
                if len(content) != entry.file_size:
                    raise EOFError(entry.filename)
                yield LiveItem(path, content=content, mtime=stamp)
    except (
        zipfile.BadZipFile,
        zlib.error,
        NotImplementedError,
        RuntimeError,
        OSError,
        EOFError,
    ) as exc:
        raise LiveImportError(
            f"The package {service.name} built is damaged, so palaia imported nothing rather "
            f"than a part. Check again; if it stays so, look in the log of OpenViking."
        ) from exc
    if not complete:
        raise service.unexpected()


class RoamReader(_Bearer):
    """A Roam graph, rebuilt in the shape of Roam's own JSON export."""

    source = "roam"
    example_url = "https://roamresearch.com/#/app/my-graph"
    #: As Roam's backend SDK follows it: a graph lives on one of its peers.
    redirect_re: re.Pattern[str] | None = re.compile(
        r"https://peer-\d+\.api\.roamresearch\.com(?::\d+)?(?=/|$)"
    )
    routes: tuple[Route, ...] = (_route("POST", rf"/api/graph/{_ID}/(q|pull-many)"),)
    _PAGES = "[:find ?uid ?title :where [?p :node/title ?title] [?p :block/uid ?uid]]"
    _PULL = (
        "[:node/title :block/uid :block/string :block/order :block/heading "
        ":create/time :edit/time {:block/children ...}]"
    )
    _BATCH = 50
    _KEYS = {
        "node/title": "title",
        "block/uid": "uid",
        "block/string": "string",
        "block/heading": "heading",
        "create/time": "create-time",
        "edit/time": "edit-time",
    }

    def base(self, address: str) -> str:
        return "https://api.roamresearch.com"

    def headers(self, key: str) -> dict[str, str]:
        # Both, as Roam's SDK does: a redirect may drop the first.
        return {"Authorization": f"Bearer {key}", "X-Authorization": f"Bearer {key}"}

    @staticmethod
    def graph(address: str) -> str:
        """The graph's name, from its address in the browser."""
        parts = urlsplit(address.strip())
        match = re.search(r"/(?:app|graph)/([^/?#]+)", f"{parts.path}#{parts.fragment}")
        if parts.hostname is None or not parts.hostname.endswith("roamresearch.com") or not match:
            raise LiveImportError(
                "This is not the address of a Roam graph. Open the graph in the browser and copy "
                "its address (https://roamresearch.com/#/app/ and the graph's name)."
            )
        return unquote(match.group(1))

    async def read(self, service: ApiService, progress: Progress) -> AsyncIterator[LiveItem]:
        graph = self.graph(service.address)
        at = f"/api/graph/{segment(graph)}"
        answer = await service.ask("POST", f"{at}/q", body={"query": self._PAGES})
        uids: list[str] = []
        for row in service.records(answer, "result"):
            if not isinstance(row, list) or len(row) != 2 or not _text(row[0]):
                raise service.unexpected()
            uids.append(row[0])
        uids = sorted(set(uids))
        if not uids:
            raise _nothing(service)
        await progress(0, len(uids))
        name = file_name(graph, set())
        done = part = 0
        waiting: list[dict[str, Any]] = []
        for start in range(0, len(uids), self._BATCH):
            batch = uids[start : start + self._BATCH]
            if any(re.search(r'["\\\s]', uid) for uid in batch):
                raise service.unexpected()
            eids = "[" + " ".join(f'[:block/uid "{uid}"]' for uid in batch) + "]"
            answer = await service.ask(
                "POST", f"{at}/pull-many", body={"eids": eids, "selector": self._PULL}
            )
            got = [self._block(service, entry) for entry in service.records(answer, "result")]
            if {page.get("uid") for page in got} != set(batch):
                raise service.unexpected()
            done += len(got)
            for page in got:
                if fits(page):
                    waiting.append(page)
                else:
                    yield too_large(f"{name}.json", page, _text(page.get("title")))
            *full, waiting = in_files(waiting)
            for group in full:
                part += 1
                yield json_item(part_name(name, part), group)
            await progress(done, len(uids))
        # One file, as Roam exports it, when it fits in one; the source
        # reads the parts of a larger graph as one, references included.
        if waiting:
            yield json_item(part_name(name, part + 1) if part else f"{name}.json", waiting)

    def _block(self, service: ApiService, raw: Any) -> dict[str, Any]:
        """A pulled page or block in the words of the JSON export."""
        if not isinstance(raw, Mapping):
            raise service.unexpected()
        entry = {str(key).lstrip(":"): value for key, value in raw.items()}
        block = {new: entry[old] for old, new in self._KEYS.items() if old in entry}
        if "title" not in block and "string" not in block:
            raise service.unexpected()
        children = entry.get("block/children")
        if children is not None:
            if not isinstance(children, list):
                raise service.unexpected()
            ordered = sorted(
                children,
                key=lambda child: (
                    _count(child.get(":block/order", child.get("block/order")))
                    if isinstance(child, Mapping)
                    else 0
                ),
            )
            block["children"] = [self._block(service, child) for child in ordered]
        return block


READERS: tuple[ApiReader, ...] = (
    HindsightReader(),
    HonchoReader(),
    Mem0Reader(),
    OpenVikingReader(),
    RoamReader(),
    SupermemoryReader(),
    ZepReader(),
)

__all__ = ["READERS"]
