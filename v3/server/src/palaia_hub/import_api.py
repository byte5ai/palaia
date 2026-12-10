"""The dashboard's import: a zip of another tool's memory, into one memory (issue #739).

Three routes, mounted with the dashboard router (opt-in on the hub's vault
registry, :func:`palaia_hub.app.create_app`):

* ``GET /api/vaults/import-sources`` — the sources an upload can name (plus
  ``auto``) and the upload size cap, so the screen can say "too big" before
  sending anything.
* ``POST /api/vaults/{vault}/import/preview`` — the zip itself as the
  request body (``Content-Type: application/zip``), the choices as query
  parameters: ``source`` (a name or ``auto``), ``exported_at``,
  ``destination``, ``filename``. Writes nothing and answers the import
  core's report, the same JSON the CLI prints with ``--json`` and the MCP
  tools return (:class:`~palaia_hub.gateway.vault_protocol.ImportReportResult`).
* ``POST /api/vaults/{vault}/import/apply`` — the same request, for real.
  It answers a stream of JSON lines (``application/x-ndjson``):
  ``{"done": 3, "total": 120}`` after each item, then ``{"report": {...}}``
  (or ``{"error": "..."}`` if the hub failed half-way). Every item is its own
  commit, which takes a while for a large export, and a stream that keeps
  talking is not cut off by a proxy's read timeout the way one long silent
  request is (the packaged nginx waits 300 s). A browser that goes away
  does not stop the import: it finishes on the hub, and a new preview shows
  what was imported.

Everything past reading the upload is the import core's
(:class:`~palaia_hub.importers.ImportService`): source choice, mapping,
caps and the writes are the same for every transport. This module only
reads the body under :data:`MAX_UPLOAD_BYTES` and turns the core's input
errors into HTTP answers, before anything is written: 413 over the cap, 409
when the files match several sources equally well (``candidates`` names
them, so the screen can ask), 400 for every other input problem, 404 for an
unknown memory.

The zip is the untrusted input here. :func:`~palaia_hub.importers.
items_from_zip` refuses absolute and ``..`` paths, never follows symbolic
links, caps every file and the uncompressed total
(:data:`~palaia_hub.importers.UPLOAD_LIMITS`), and reads each entry with a
cap so a lying size header cannot inflate past it. The runner writes only
under ``imported/<source>/`` and ``inbox/`` and never changes an existing
note.

The body is sent as the file itself, not as JSON with the bytes inside, so
a 16 MB upload costs 16 MB and not a base64 copy plus a parsed string. The
cross-site rule (:mod:`palaia_hub.security.cross_site`) accepts
``application/zip`` for that reason: a browser cannot send it across sites
without a CORS preflight either, which this hub never grants.
"""

from __future__ import annotations

import asyncio
import json
import logging
from collections.abc import AsyncIterator, Awaitable, Callable
from functools import partial
from typing import Any, Literal

from fastapi import APIRouter, HTTPException, Request
from fastapi.responses import JSONResponse, StreamingResponse
from pydantic import BaseModel

from .gateway.vault_protocol import ImportReportResult
from .importers import (
    AUTO,
    IMPORT_INPUT_ERRORS,
    UPLOAD_LIMITS,
    AmbiguousSourceError,
    ImportOptions,
    ImportReport,
    ImportService,
    LoaderFilter,
    get_source,
    items_from_zip,
    sources,
)
from .vault import VaultEngine, VaultNotFoundError, VaultRegistry

logger = logging.getLogger("palaia_hub.import_api")

#: The largest zip the dashboard may upload. Matches ``client_max_body_size``
#: of the packaged image's nginx (``deploy/nginx.conf.template``), so a bigger
#: upload is answered by the hub with a way out, not by nginx with a bare 413
#: page (``tests/test_import_api.py`` keeps the two in step). The uncompressed
#: content is capped separately (:data:`~palaia_hub.importers.UPLOAD_LIMITS`).
MAX_UPLOAD_BYTES = 16 * 1024 * 1024

#: The name an upload is reported under when the screen sends none.
DEFAULT_UPLOAD_NAME = "uploaded zip"


class ImportSourceOut(BaseModel):
    name: str
    label: str


class ImportSourcesOut(BaseModel):
    """What the import screen offers: every source by name and label, and
    the upload cap in bytes. ``auto`` is always accepted on top."""

    sources: list[ImportSourceOut]
    max_upload_bytes: int


def _too_big(size_note: str) -> HTTPException:
    megabytes = MAX_UPLOAD_BYTES // (1024 * 1024)
    return HTTPException(
        status_code=413,
        detail=(
            f"The zip is {size_note}, over the upload limit of {megabytes} MB. Fix: zip only "
            "the files to import (for palaia v2 the hot, warm and cold folders), or split "
            "it into several zips — files imported before are skipped — or run "
            "`palaia import` on the server."
        ),
    )


async def _read_upload(request: Request) -> bytes:
    """The request body, refused with 413 as soon as it passes the cap."""
    declared = request.headers.get("content-length", "")
    if declared.isdigit() and int(declared) > MAX_UPLOAD_BYTES:
        raise _too_big(f"{int(declared) / (1024 * 1024):.0f} MB")
    body = bytearray()
    async for chunk in request.stream():
        body += chunk
        if len(body) > MAX_UPLOAD_BYTES:
            raise _too_big("larger than that")
    return bytes(body)


def _ambiguous(exc: AmbiguousSourceError) -> JSONResponse:
    return JSONResponse(
        status_code=409,
        content={
            "detail": str(exc),
            "candidates": [
                {"name": candidate.name, "label": candidate.label} for candidate in exc.candidates
            ],
        },
    )


def _line(payload: dict[str, Any]) -> bytes:
    return json.dumps(payload).encode("utf-8") + b"\n"


def build_import_router(registry: VaultRegistry) -> APIRouter:
    """The import routes, bound to the hub's vault registry."""
    router = APIRouter(tags=["dashboard"])
    #: Applies whose browser went away, kept referenced until they finish.
    running: set[asyncio.Task[None]] = set()

    async def engine_for(name: str) -> VaultEngine:
        try:
            return await registry.get(name)
        except VaultNotFoundError as exc:
            raise HTTPException(status_code=404, detail=str(exc)) from exc

    async def start(
        vault_key: str,
        request: Request,
        *,
        source: str,
        exported_at: str,
        destination: Literal["note", "capture"] | None,
        filename: str,
    ) -> Callable[..., Awaitable[ImportReport]]:
        """Read and load the upload: the import, ready to run as a preview
        or an apply, or the HTTP error."""
        # The memory first: an unknown one is refused before the upload is read.
        await engine_for(vault_key)
        body = await _read_upload(request)
        try:
            wants = None if source == AUTO else LoaderFilter(get_source(source))
            load = await asyncio.to_thread(items_from_zip, body, limits=UPLOAD_LIMITS, wants=wants)
            if wants is not None:
                wants.add_left_out(load)
        except IMPORT_INPUT_ERRORS as exc:
            raise HTTPException(status_code=400, detail=str(exc)) from exc
        return partial(
            ImportService(engine_for, limits=UPLOAD_LIMITS).run,
            load,
            source=source,
            vault=vault_key,
            options=ImportOptions(exported_at=exported_at.strip() or None, destination=destination),
            origin=filename.strip() or DEFAULT_UPLOAD_NAME,
        )

    @router.get("/api/vaults/import-sources", response_model=ImportSourcesOut)
    async def import_sources() -> ImportSourcesOut:
        return ImportSourcesOut(
            sources=[
                ImportSourceOut(name=source.name, label=source.label)
                for source in sources().values()
            ],
            max_upload_bytes=MAX_UPLOAD_BYTES,
        )

    @router.post(
        "/api/vaults/{vault_key}/import/preview",
        response_model=ImportReportResult,
        responses={
            409: {"description": "the files match several sources equally well"},
            413: {"description": "the zip is over the upload cap"},
        },
    )
    async def preview_import(
        vault_key: str,
        request: Request,
        source: str = AUTO,
        exported_at: str = "",
        destination: Literal["note", "capture"] | None = None,
        filename: str = "",
    ) -> ImportReportResult | JSONResponse:
        run = await start(
            vault_key,
            request,
            source=source,
            exported_at=exported_at,
            destination=destination,
            filename=filename,
        )
        try:
            report = await run(dry_run=True)
        except AmbiguousSourceError as exc:
            return _ambiguous(exc)
        except IMPORT_INPUT_ERRORS as exc:
            raise HTTPException(status_code=400, detail=str(exc)) from exc
        return ImportReportResult.model_validate(report.to_json())

    @router.post(
        "/api/vaults/{vault_key}/import/apply",
        response_class=StreamingResponse,
        response_model=None,
        responses={
            200: {
                "content": {"application/x-ndjson": {}},
                "description": "progress lines, then the report",
            },
            409: {"description": "the files match several sources equally well"},
            413: {"description": "the zip is over the upload cap"},
        },
    )
    async def apply_import(
        vault_key: str,
        request: Request,
        source: str = AUTO,
        exported_at: str = "",
        destination: Literal["note", "capture"] | None = None,
        filename: str = "",
    ) -> StreamingResponse | JSONResponse:
        run = await start(
            vault_key,
            request,
            source=source,
            exported_at=exported_at,
            destination=destination,
            filename=filename,
        )
        lines: asyncio.Queue[tuple[str, Any]] = asyncio.Queue()
        listening = True

        async def progress(done: int, total: int) -> None:
            if listening:
                await lines.put(("progress", {"done": done, "total": total}))

        async def work() -> None:
            try:
                report = await run(dry_run=False, progress=progress)
            except Exception as exc:  # noqa: BLE001 - handed to the request, or logged
                await lines.put(("error", exc))
                return
            await lines.put(("report", report))

        task = asyncio.create_task(work())
        running.add(task)
        task.add_done_callback(running.discard)
        # The source choice and the caps are checked before the first item is
        # written, so their errors still get a status of their own.
        kind, first = await lines.get()
        if kind == "error":
            if isinstance(first, AmbiguousSourceError):
                return _ambiguous(first)
            if isinstance(first, IMPORT_INPUT_ERRORS):
                raise HTTPException(status_code=400, detail=str(first)) from first
            raise first

        async def stream() -> AsyncIterator[bytes]:
            nonlocal listening
            message: tuple[str, Any] = (kind, first)
            try:
                while True:
                    what, value = message
                    if what == "progress":
                        yield _line(value)
                    elif what == "report":
                        yield _line({"report": value.to_json()})
                        return
                    else:
                        logger.error("import into %r failed half-way", vault_key, exc_info=value)
                        yield _line({"error": f"the import stopped half-way: {value}"})
                        return
                    message = await lines.get()
            finally:
                # A browser that went away stops listening, not the import.
                listening = False

        return StreamingResponse(stream(), media_type="application/x-ndjson")

    return router


__all__ = [
    "DEFAULT_UPLOAD_NAME",
    "MAX_UPLOAD_BYTES",
    "ImportSourceOut",
    "ImportSourcesOut",
    "build_import_router",
]
