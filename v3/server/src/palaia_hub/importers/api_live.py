"""Reading a memory service through its own HTTP API (issue #1301).

For the services that offer no MCP server a hub could read completely, or
whose API lists more surely. A reader (:mod:`.api_readers`) names the
routes it calls; :class:`ApiService` refuses every other one, so an import
can never write to the source. What the reader yields are the files the
service's export step would have written, so an import from the service and
one from its export find each other's items.

The access key goes to the address the user entered and nowhere else:
redirects are not followed, except where a reader says which ones its
service needs (:attr:`ApiReader.redirect_re`). It is never part of a
message, a log line or a file.
"""

from __future__ import annotations

import asyncio
import contextlib
import json
import logging
import re
from collections.abc import AsyncIterator, Iterator, Mapping, Sequence
from dataclasses import dataclass, field
from typing import Any, Literal, Protocol
from urllib.parse import quote, urlsplit

import httpx

from ..netroute.transport import routed_client
from ..upstream.oauth_protocol import is_header_text
from ..upstream.service import one_line
from . import live
from .live import CALL_ATTEMPTS, LiveImportError, LiveItem, Progress

logger = logging.getLogger("palaia_hub.importers.api_live")

#: Seconds one request may take (a package is built while palaia waits).
TIMEOUT = httpx.Timeout(300.0, connect=20.0)
#: The largest answer read into memory: a page of a listing, a package.
MAX_ANSWER_BYTES = 256 * 1024 * 1024
#: How often a request the service puts off ("too many requests") is sent.
WAIT_ATTEMPTS = 12
#: The longest wait before such a request is sent again, in seconds.
MAX_WAIT = 60.0
#: Records are grouped into files of about this size.
FILE_BYTES = 4 * 1024 * 1024
#: The largest single record taken (a file an import takes may have 16 MB).
MAX_RECORD_BYTES = 15 * 1024 * 1024


@dataclass(frozen=True, slots=True)
class Route:
    """One call a reader may make: the method and a pattern for the path."""

    method: Literal["GET", "POST"]
    path: re.Pattern[str]


class ApiReader(Protocol):
    """Reads one kind of service completely over HTTP."""

    #: The import source that maps what this reader delivers.
    source: str
    #: Where the hosted service answers; "" when there is none.
    default_address: str
    #: An address to show as an example.
    example_url: str
    #: Whether it never answers without a key.
    key_required: bool
    #: The calls it makes, all of them reading.
    routes: tuple[Route, ...]
    #: The addresses the service may send a request on to, key included.
    redirect_re: re.Pattern[str] | None

    def base(self, address: str) -> str:
        """The address requests go to, from the one entered."""
        ...

    def headers(self, key: str) -> dict[str, str]:
        """How the service takes its key."""
        ...

    def read(self, service: ApiService, progress: Progress) -> AsyncIterator[LiveItem]: ...


class _NotFoundError(LiveImportError):
    """The service does not know what was asked for."""


@dataclass
class ApiService:
    """A service as its reader sees it: named, read-only."""

    name: str
    #: The address as entered.
    address: str
    base: str
    client: httpx.AsyncClient
    routes: tuple[Route, ...]
    redirect_re: re.Pattern[str] | None = None
    _moved: str = field(default="", repr=False)

    async def ask(
        self,
        method: Literal["GET", "POST"],
        path: str,
        *,
        params: Mapping[str, Any] | None = None,
        body: Any = None,
        missing: Any = ...,
    ) -> Any:
        """The answer as data. ``missing`` is returned for a 404."""
        try:
            data = await self.raw(method, path, params=params, body=body)
        except _NotFoundError:
            if missing is ...:
                raise
            return missing
        try:
            return json.loads(data)
        except (ValueError, RecursionError) as exc:
            raise self.unexpected() from exc

    async def raw(
        self,
        method: Literal["GET", "POST"],
        path: str,
        *,
        params: Mapping[str, Any] | None = None,
        body: Any = None,
    ) -> bytes:
        if not any(r.method == method and r.path.fullmatch(path) for r in self.routes):
            raise AssertionError(f"{method} {path} is not one of this reader's calls")
        failed = waited = 0
        while True:
            try:
                status, headers, data = await self._send(method, path, params, body)
            except (httpx.HTTPError, httpx.InvalidURL) as exc:
                failed += 1
                if failed == CALL_ATTEMPTS:
                    raise LiveImportError(
                        f"palaia could not reach {self.name} ({one_line(exc)}). "
                        f"Nothing was "
                        f"imported. Check the address and that the service is running, then "
                        f"check again."
                    ) from exc
                logger.warning("live import: %s failed (%s), trying again", path, type(exc))
                await asyncio.sleep(live.RETRY_DELAYS[failed - 1])
                continue
            if status < 300:
                return data
            if status == 429 and waited < WAIT_ATTEMPTS:
                waited += 1
                await asyncio.sleep(_wait_of(headers, waited))
                continue
            if status >= 500:
                failed += 1
                if failed < CALL_ATTEMPTS:
                    await asyncio.sleep(live.RETRY_DELAYS[failed - 1])
                    continue
            raise self._refusal(status, headers.get("location", ""))

    async def _send(
        self, method: str, path: str, params: Mapping[str, Any] | None, body: Any
    ) -> tuple[int, httpx.Headers, bytes]:
        for _hop in range(3):
            async with self.client.stream(
                method,
                (self._moved or self.base) + path,
                params={k: v for k, v in (params or {}).items() if v is not None},
                json=body,
            ) as response:
                target = response.headers.get("location", "")
                if response.is_redirect and self.redirect_re is not None:
                    match = self.redirect_re.match(target)
                    if match is not None:
                        self._moved = match.group(0)
                        continue
                data = bytearray()
                async for piece in response.aiter_bytes():
                    data += piece
                    if len(data) > MAX_ANSWER_BYTES:
                        raise LiveImportError(
                            f"{self.name} sent more than palaia takes in one answer "
                            f"({MAX_ANSWER_BYTES // (1024 * 1024)} MB). Import its export "
                            f"files instead."
                        )
                return response.status_code, response.headers, bytes(data)
        raise self.unexpected()

    def _refusal(self, status: int, target: str = "") -> LiveImportError:
        if 300 <= status < 400:
            # Not followed: the key would go along.
            moved = _origin(target)
            there = f" to {moved}" if moved else ""
            return LiveImportError(
                f"{self.name} sent palaia on{there} ({status}); palaia does not follow, because "
                f"your access key would go there too. If the service has moved, start a new "
                f"import with its new address."
            )
        if status in (401, 403):
            return LiveImportError(
                f"{self.name} refused the access key ({status}). Check that the key is complete, "
                f"still valid and may read everything, then check again."
            )
        if status == 404:
            return _NotFoundError(
                f"{self.name} does not know what palaia asked for (404). Check that the address "
                f"belongs to the tool you chose and that the tool is up to date."
            )
        if status == 429:
            return LiveImportError(
                f"{self.name} takes no more requests at the moment (429). Nothing was imported. "
                f"Check again later."
            )
        return LiveImportError(
            f"{self.name} answered with an error ({status}). Nothing was imported. Check again "
            f"later, or import its export file instead."
        )

    def unexpected(self) -> LiveImportError:
        return LiveImportError(
            f"{self.name} answered differently than palaia expects, so palaia imported nothing "
            f"rather than a part. Check that the address belongs to the tool you chose, or "
            f"import its export file instead."
        )

    def records(self, answer: Any, key: str) -> list[Any]:
        """The list under ``key`` of a page, or the refusal to guess."""
        found = answer.get(key) if isinstance(answer, dict) else None
        if not isinstance(found, list):
            raise self.unexpected()
        return found

    def check_total(self, read: int, total: Any) -> None:
        """Fails when fewer records were read than the service counts."""
        if isinstance(total, int) and not isinstance(total, bool) and read < total:
            raise LiveImportError(
                f"{self.name} counts {total} entries but gave palaia only {read}, so palaia "
                f"imported nothing rather than a part. If something was deleted there "
                f"meanwhile, check again."
            )


def _wait_of(headers: httpx.Headers, attempt: int) -> float:
    with contextlib.suppress(ValueError):
        return min(max(float(headers.get("retry-after", "")), 0.0), MAX_WAIT)
    return min(live.RETRY_DELAYS[-1] * attempt, MAX_WAIT)


def _origin(target: str) -> str:
    """The server a redirect names, or "" when it is not fit to show."""
    try:
        parts = urlsplit(target)
        host, port = parts.hostname or "", parts.port
    except ValueError:
        return ""
    if parts.scheme not in ("http", "https") or not re.fullmatch(r"[a-z0-9.-]{1,253}", host):
        return ""
    return f"{parts.scheme}://{host}{f':{port}' if port else ''}"


def segment(value: str) -> str:
    """``value`` as one segment of a request path."""
    return quote(value, safe="")


def file_name(value: str, taken: set[str]) -> str:
    """``value`` as a file or folder name no other of ``taken`` has."""
    name = re.sub(r"[^\w .@=+-]+", "-", value).strip(" .")[:100] or "unnamed"
    unique, number = name, 1
    while unique.casefold() in taken:
        number += 1
        unique = f"{name}-{number}"
    taken.add(unique.casefold())
    return unique


def json_item(path: str, document: Any) -> LiveItem:
    """``document`` as the export file ``path``; losing it loses many records."""
    return LiveItem(path, content=_json(document), required=True)


def _json(document: Any) -> bytes:
    return json.dumps(document, ensure_ascii=False).encode("utf-8", "replace")


def record_items(
    stem: str, head: Mapping[str, Any], key: str, records: Sequence[Any]
) -> Iterator[LiveItem]:
    """``records`` as export files ``stem``.json of a size an import takes,
    each ``head`` with its records under ``key``. A record too large for one
    is left out, with its reason in the report."""
    taken: list[Any] = []
    for record in records:
        if fits(record):
            taken.append(record)
        else:
            yield too_large(f"{stem}.json", record)
    groups = [group for group in in_files(taken) if group]
    for number, group in enumerate(groups, 1):
        part = f"-part-{number:03d}" if len(groups) > 1 else ""
        yield json_item(f"{stem}{part}.json", {**head, key: group})


def fits(record: Any) -> bool:
    """Whether an import takes ``record`` in a file of its own."""
    return len(_json(record)) <= MAX_RECORD_BYTES


def too_large(path: str, record: Any, name: str = "") -> LiveItem:
    """The report's line for a record no import takes, under the export file
    it would be in: the report drops the reason of a path no source reads."""
    name = name or str(record.get("id") or "" if isinstance(record, dict) else "")
    return LiveItem(
        path,
        reason=f"the entry{f' {name[:100]!r}' if name else ''} is larger than "
        f"{MAX_RECORD_BYTES // (1024 * 1024)} MB; shorten it in the tool, then import again",
    )


def in_files(records: Sequence[Any]) -> list[list[Any]]:
    """``records`` in groups that each make one file of a fair size."""
    groups: list[list[Any]] = [[]]
    size = 0
    for record in records:
        length = len(_json(record))
        if groups[-1] and size + length > FILE_BYTES:
            groups.append([])
            size = 0
        groups[-1].append(record)
        size += length
    return groups


def plain_base(address: str) -> str:
    """The address without a trailing slash, query or fragment."""
    parts = urlsplit(address.strip())
    return f"{parts.scheme}://{parts.netloc}{parts.path.rstrip('/')}"


def address_problem(address: str) -> str | None:
    """Why ``address`` is none palaia can ask, or ``None``."""
    try:
        parts = urlsplit(address.strip())
        usable = parts.scheme in ("http", "https") and bool(parts.hostname)
        _ = parts.port
    except ValueError:
        usable = False
    if not usable:
        return "This is not a web address. Enter one that starts with https:// or http://."
    if parts.username is not None or parts.password is not None:
        return "Leave the user name and password out of the address; enter the key in its field."
    return None


@contextlib.asynccontextmanager
async def open_service(
    reader: ApiReader,
    address: str,
    key: str,
    *,
    name: str,
) -> AsyncIterator[ApiService]:
    """A connection for ``reader`` to the service at ``address``, on the
    hub's network route."""
    if key and not is_header_text(key):
        # The HTTP client would refuse it with an error that quotes it.
        raise LiveImportError(
            "The access key holds characters no key has. Copy it again and start a new import."
        )
    client = routed_client(
        headers={"User-Agent": "palaia-import", **(reader.headers(key) if key else {})},
        timeout=TIMEOUT,
        follow_redirects=False,
    )
    async with client:
        yield ApiService(
            name=name,
            address=address,
            base=reader.base(address),
            client=client,
            routes=reader.routes,
            redirect_re=reader.redirect_re,
        )


__all__ = [
    "ApiReader",
    "ApiService",
    "Route",
    "address_problem",
    "file_name",
    "fits",
    "in_files",
    "json_item",
    "open_service",
    "plain_base",
    "record_items",
    "segment",
    "too_large",
]
