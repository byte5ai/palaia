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
           their blocks (as Roam's own backend SDK calls them); a large
           graph becomes several files, which the import takes as one
========== =================================================================
"""

from __future__ import annotations

import asyncio
import io
import re
import zipfile
from collections.abc import AsyncIterator, Mapping
from typing import Any, Literal
from urllib.parse import unquote, urlsplit

from .api_live import (
    ApiReader,
    ApiService,
    Route,
    file_name,
    in_files,
    json_item,
    json_size,
    plain_base,
    record_items,
    segment,
)
from .items import (
    BOUNDED_METHODS,
    COMPRESSION_REASON,
    JOB_LIMITS,
    ZIP_READ_ERRORS,
    too_large,
    zip_mtime,
)
from .live import LiveImportError, LiveItem, Page, Progress, total_of, whole_listing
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

    async def read(self, service: ApiService, progress: Progress) -> AsyncIterator[LiveItem]:
        async def bank_page(_number: int, offset: int) -> Page:
            params = {"limit": _PAGE, "offset": offset}
            answer = await service.ask("GET", "/v1/default/banks", params=params)
            ids = [
                _text(bank.get("bank_id")) if isinstance(bank, dict) else ""
                for bank in service.records(answer, "banks")
            ]
            if not all(ids):
                raise service.unexpected()
            return Page(ids, total_of(answer.get("total")), last=not ids)

        folders: set[str] = set()
        done = 0
        async for bank_ids, _total in whole_listing(service.name, bank_page, set()):
            for bank_id in bank_ids:
                folder = file_name(bank_id, folders)
                held = 0
                async for page, units, total in self._units(service, bank_id):
                    for item in record_items(
                        f"{folder}/memories-{held}.json", page, "items", units
                    ):
                        yield item
                    held += len(units)
                    done += len(units)
                    await progress(done, max(done, done - held + total))
        if not done:
            raise _nothing(service)

    async def _units(
        self, service: ApiService, bank_id: str
    ) -> AsyncIterator[tuple[dict[str, Any], list[Any], int]]:
        """The memories of a bank not read before, each time with the page
        they are on and the number the bank holds."""
        path = f"/v1/default/banks/{segment(bank_id)}/memories/list"
        page: dict[str, Any] = {}

        async def fetch(_number: int, offset: int) -> Page:
            nonlocal page
            page = await service.ask("GET", path, params={"limit": _PAGE, "offset": offset})
            units = service.records(page, "items")
            return Page(units, total_of(page.get("total")), last=not units)

        async for units, total in whole_listing(service.name, fetch, set()):
            yield page, units, total


def _count(value: Any) -> int:
    return value if isinstance(value, int) else 0


class Mem0Reader(_Bearer):
    source = "mem0"
    default_address = "https://api.mem0.ai"
    example_url = "https://api.mem0.ai"
    routes: tuple[Route, ...] = (_route("POST", r"/v3/memories/"),)

    def headers(self, key: str) -> dict[str, str]:
        return {"Authorization": f"Token {key}"}

    async def read(self, service: ApiService, progress: Progress) -> AsyncIterator[LiveItem]:
        seen: set[str] = set()
        for owner in ("user_id", "agent_id", "app_id", "run_id"):
            answer: dict[str, Any] = {}

            async def fetch(number: int, _offset: int, owner: str = owner) -> Page:
                nonlocal answer
                answer = await service.ask(
                    "POST",
                    "/v3/memories/",
                    params={"page": number, "page_size": _PAGE},
                    body={"filters": {owner: "*"}, "show_expired": True},
                )
                records = service.records(answer, "results")
                more = bool(answer.get("next"))
                if more and not records:
                    raise service.unexpected()
                return Page(records, total_of(answer.get("count")), last=not more)

            files = 0
            # A memory of a user and an agent is in both listings: ``seen``
            # hands it out once.
            async for records, total in whole_listing(service.name, fetch, seen):
                files += 1
                for item in record_items(f"{owner}-{files:04d}.json", answer, "results", records):
                    yield item
                await progress(len(seen), max(len(seen), total))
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
                for part, group in enumerate(in_files(records), 1):
                    if group:
                        yield json_item(
                            f"{name}/{kind}-{part:03d}.json",
                            {**head, kind: group},
                            required=len(group) > 1,
                        )
            await progress(number, len(graphs))
        if not read:
            raise _nothing(service)


class SupermemoryReader(_Bearer):
    source = "supermemory"
    default_address = "https://api.supermemory.ai"
    example_url = "https://api.supermemory.ai"
    routes: tuple[Route, ...] = (_route("GET", r"/ns"), _route("POST", rf"/ns/{_ID}/list/memories"))

    async def read(self, service: ApiService, progress: Progress) -> AsyncIterator[LiveItem]:
        async def fetch(number: int, _offset: int) -> Page:
            answer = await service.ask("GET", "/ns", params={"page": number, "limit": _PAGE})
            found = [
                _text(entry.get("namespace")) if isinstance(entry, dict) else ""
                for entry in service.records(answer, "namespaces")
            ]
            paging = answer.get("pagination")
            if not isinstance(paging, dict) or not all(found):
                raise service.unexpected()
            more = bool(paging.get("hasMore"))
            if more and not found:
                raise service.unexpected()
            return Page(found, total_of(paging.get("totalItems")), last=not more)

        namespaces = [
            namespace
            async for found, _total in whole_listing(service.name, fetch, set())
            for namespace in found
        ]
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
                for item in record_items(
                    f"{name}-{number:04d}.json",
                    {**page, "namespace": namespace},
                    "memories",
                    memories,
                ):
                    yield item
                ids.update(str(m.get("id")) for m in memories if isinstance(m, dict))
                done += len(memories)
                await progress(done, max(done, done - len(ids) + _count(total)))
            service.check_total(len(ids), total)
        if not done:
            raise _nothing(service)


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

    async def _pages(self, service: ApiService, path: str) -> AsyncIterator[tuple[Any, list[Any]]]:
        """Every entry of a listing once: a page, and what is new on it."""
        answer: Any = None

        async def fetch(number: int, _offset: int) -> Page:
            nonlocal answer
            # Oldest first: what is added meanwhile lands on the last page.
            answer = await service.ask(
                "POST", path, params={"page": number, "size": _PAGE, "reverse": "true"}, body={}
            )
            items = service.records(answer, "items")
            # An empty last page names an upper bound, not a count.
            exact = answer.get("total_kind", "exact") == "exact" and (number == 1 or items)
            total = total_of(answer.get("total")) if exact else None
            return Page(items, total, last=len(items) < _PAGE)

        async for items, _total in whole_listing(service.name, fetch, set()):
            yield answer, items

    async def read(self, service: ApiService, progress: Progress) -> AsyncIterator[LiveItem]:
        workspaces = [
            _text(entry.get("id")) if isinstance(entry, dict) else ""
            async for _page, items in self._pages(service, "/v3/workspaces/list")
            for entry in items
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
            async for page, items in self._pages(service, f"{at}/conclusions/list"):
                number += 1
                for item in record_items(
                    f"{folder}/conclusions-{number:04d}.json",
                    {**page, "workspace": workspace},
                    "items",
                    items,
                ):
                    yield item
                for entry in items:
                    if isinstance(entry, dict):
                        observer = _text(entry.get("observer_id"))
                        observed = _text(entry.get("observed_id"))
                        if observer and observed:
                            pairs[observer, observed] = None
                found += len(items)
                done += len(items)
                await progress(done, max(done, _count(page.get("total"))))
            async for _page, items in self._pages(service, f"{at}/peers/list"):
                for peer in items:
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

    async def _folders(self, service: ApiService, uri: str) -> list[str]:
        """The names of the folders directly under ``uri``; none if it is
        not there."""

        async def fetch(_number: int, offset: int) -> Page:
            answer = await service.ask(
                "GET",
                "/api/v1/fs/ls",
                params={"uri": uri, "output": "original", "limit": 1000, "offset": offset},
                missing={"result": []},
            )
            entries = service.records(answer, "result")
            if not all(isinstance(e, dict) and _text(e.get("name")) for e in entries):
                raise service.unexpected()
            more = bool(answer.get("has_more"))
            if more and not entries:
                raise service.unexpected()
            return Page([(e["name"], bool(e.get("isDir"))) for e in entries], None, last=not more)

        return [
            name.strip("/")
            async for entries, _total in whole_listing(service.name, fetch, set())
            for name, is_folder in entries
            if is_folder
        ]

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
            uri = f"{owner}/memories"
            data = await service.raw(
                "POST",
                "/api/v1/pack/export",
                body={"uri": uri, "include_vectors": False, "wait": True},
            )
            name = file_name(owner.removeprefix("viking://user/"), names)
            async for item in _unpack(service, data, name, uri):
                yield item
            await progress(number, len(owners))
        if not owners:
            raise _nothing(service)


#: The most a package may unpack to, and the most files it may hold.
MAX_UNPACKED_BYTES = 1024 * 1024 * 1024
_MANIFEST = "_ovpack/manifest.json"
_PLAIN_URI_RE = re.compile(r"viking://[\w./@-]+", re.ASCII)


async def _unpack(
    service: ApiService, data: bytes, folder: str, uri: str
) -> AsyncIterator[LiveItem]:
    """The files of a package, under ``folder``, one at a time: each is
    unpacked in a thread when it is asked for, so other requests go on and
    memory holds one of them. Paths are checked by the job."""

    # The names in it come from the service: only one a shell takes as it
    # stands goes into a command to copy.
    export = (
        f"run 'ov export {uri} memories.ovpack' where OpenViking runs"
        if _PLAIN_URI_RE.fullmatch(uri)
        else "export these memories with 'ov export' where OpenViking runs"
    )

    def by_hand(what: str) -> LiveImportError:
        return LiveImportError(
            f"{service.name} {what}, so palaia imported nothing rather than a part. Check "
            f"again; if it happens again, {export} and import that file here instead."
        )

    def read(archive: zipfile.ZipFile, entry: zipfile.ZipInfo) -> bytes:
        with archive.open(entry) as handle:
            # Never more than it declares, whatever it unpacks to.
            return handle.read(entry.file_size)

    damaged = "sent a damaged package"
    try:
        archive = await asyncio.to_thread(zipfile.ZipFile, io.BytesIO(data))
    except ZIP_READ_ERRORS as exc:
        raise by_hand(damaged) from exc
    with archive:
        entries = [entry for entry in archive.infolist() if not entry.is_dir()]
        if not any(entry.filename.endswith(_MANIFEST) for entry in entries):
            raise service.unexpected()
        limit = JOB_LIMITS.max_item_bytes
        size = sum(entry.file_size for entry in entries if entry.file_size <= limit)
        if size > MAX_UNPACKED_BYTES or len(entries) > JOB_LIMITS.max_items:
            raise by_hand(
                f"sent a package that is too large to read directly ({len(entries)} files, "
                f"{size // (1024 * 1024)} MB unpacked)"
            )
        for entry in entries:
            path = f"{folder}/{entry.filename}"
            if entry.file_size > limit:
                yield LiveItem(path, reason=too_large(entry.file_size, JOB_LIMITS))
            elif entry.compress_type not in BOUNDED_METHODS:
                yield LiveItem(path, reason=COMPRESSION_REASON)
            else:
                try:
                    content = await asyncio.to_thread(read, archive, entry)
                except ZIP_READ_ERRORS as exc:
                    raise by_hand(damaged) from exc
                yield LiveItem(path, content=content, mtime=zip_mtime(entry))


PAGE_TOO_LARGE_REASON = (
    "this page alone is larger than palaia takes (16 MB). Move part of its blocks to another "
    "page in Roam, then import again; what is already imported stays as it is"
)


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
        files = read = 0
        pages: list[dict[str, Any]] = []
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
            read += len(got)
            for page in got:
                if json_size(page) > JOB_LIMITS.max_item_bytes:
                    yield LiveItem(f"{name}/{page.get('title')}.json", reason=PAGE_TOO_LARGE_REASON)
                else:
                    pages.append(page)
            # A full file is handed over at once; the last one may still grow.
            *full, pages = in_files(pages)
            for group in full:
                files += 1
                yield json_item(part_name(name, files), group)
            await progress(read, len(uids))
        if pages:
            yield json_item(part_name(name, files + 1), pages)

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
