"""The dashboard's import: another tool's export, into one memory, as a job
(issue #739, #782).

An import is an :class:`~palaia_hub.importers.jobs.ImportJobManager` job:
the hub's own work, independent of the browser. The browser uploads the
export file (a zip, or one export file such as an Evernote ``.enex``) in
chunks to the hub's data volume, then asks for a preview, then starts the
apply. Closing the browser, a dropped connection or a hub restart stop
none of it: the upload resumes from where it stands, the apply continues
after the last batch it wrote, and the job's progress and report are there
when the dashboard is opened again. The end is reported in the
notification center.

Routes (all under the dashboard router, opt-in on the hub's vault
registry, :func:`palaia_hub.app.create_app`):

* ``GET /api/vaults/import-sources`` — the sources (plus ``auto``), the
  largest import and the chunk size.
* ``POST /api/vaults/{vault}/import/jobs`` — a new job for an upload:
  ``{source, exported_at, destination, filename, size, last_modified}``
  (``last_modified``: the file's ``File.lastModified``, the time a single
  export file keeps as its own; without it the file has none). Checks the size
  against the cap and the free disk space first (413 over the cap, 507
  without the space).
* ``GET /api/import/live-servers?source=`` — the connected outside servers a
  live import of that source could read (issue #1301): those that offer the
  tools its reader calls, and those waiting for a sign-in, whose tools are
  not known yet.
* ``POST /api/vaults/{vault}/import/live`` — a new job that reads such a
  server instead of a file: ``{source, server}``. Its preview reads the
  whole service first (``staged`` turns true), then maps it.
* ``PUT /api/import/jobs/{id}/access-key`` — another access key for a job
  whose service refused the one it had (issue #1340): ``{access_key}``. The
  next preview goes on where the last one stopped.
* ``GET /api/vaults/{vault}/import/jobs`` — the memory's jobs, newest first.
* ``PUT /api/import/jobs/{id}/upload?offset=N`` — one chunk of the file
  (``application/octet-stream``, at most 8 MB). A chunk that does not start
  where the upload stands is answered 409 with the job, whose
  ``upload_received`` says where to go on.
* ``GET /api/import/jobs/{id}/upload`` — the chunks the hub holds, each with
  its CRC-32: a browser continues a cut-off upload only when its file has
  the same bytes there (issue #921), and only when the file's name, size and
  ``last_modified`` match the job's (issue #957).
* ``GET /api/import/jobs/{id}`` — the job: state, upload, progress, counts.
* ``POST /api/import/jobs/{id}/preview`` / ``/start`` — the dry run and the
  apply, both in the background; poll the job. ``?source=`` changes the
  source first (the user's pick after a preview found several candidates).
  ``/start?consolidation=off|suggest|auto`` answers SPEC-702's question for
  this import; a memory with no consolidation setting refuses the start
  (409) without one.
* ``GET /api/import/jobs/{id}/report?kind=preview|apply`` — the full
  report, the same JSON the CLI prints with ``--json`` and the MCP tools
  return (:class:`~palaia_hub.gateway.vault_protocol.ImportReportResult`).
* ``DELETE /api/import/jobs/{id}`` — cancel a job that is not running, or
  one that still reads a service (issue #1306), and drop its staged files.

The upload is the untrusted input here. A zip is unpacked by
:func:`~palaia_hub.importers.items.extract_zip` under the same rules as
every other import (no absolute or ``..`` paths, no links, every entry and
the whole capped, read a piece at a time), and the runner writes only under
``imported/<source>/`` and ``inbox/`` and never changes an existing note.
"""

from __future__ import annotations

import logging
from typing import Any, Literal
from urllib.parse import urlsplit

from fastapi import APIRouter, HTTPException, Request
from fastapi.responses import JSONResponse
from pydantic import BaseModel, Field, SecretStr

from .consolidation.service import ConsolidationService, ConsolidationUnanswered
from .gateway.vault_protocol import ImportReportResult
from .i18n import define_messages
from .importers import IMPORT_INPUT_ERRORS, sources
from .importers.items import ImportLimitError
from .importers.jobs import (
    MAX_CHUNK_BYTES,
    ImportJob,
    ImportJobError,
    ImportJobManager,
    InsufficientDiskError,
    UnknownImportJobError,
)
from .importers.live import LiveImportError, api_readers, get_reader, readers, tools_for
from .importers.reasons import ReasonKind, reason_kind
from .security.quiet_validation import QuietValidationRoute
from .upstream.secrets import SecretStoreError
from .upstream.service import UpstreamNotConfiguredError, UpstreamService
from .vault import VaultNotFoundError

logger = logging.getLogger("palaia_hub.import_api")

_T = define_messages(
    "import_api",
    {
        "en": {
            "chunk_too_big": "a chunk may hold at most {mb} MB",
            "no_report": "import job {job_id} has no {kind} report yet",
        },
        "de": {
            "chunk_too_big": "Ein Teil darf höchstens {mb} MB groß sein.",
            "no_report": "Der Import-Auftrag {job_id} hat noch keinen Bericht ({kind}).",
        },
        "es": {
            "chunk_too_big": "Un fragmento puede tener como máximo {mb} MB.",
            "no_report": "La tarea de importación {job_id} todavía no tiene informe ({kind}).",
        },
        "fr": {
            "chunk_too_big": "Un morceau peut faire au plus {mb} Mo.",
            "no_report": "La tâche d'import {job_id} n'a pas encore de rapport ({kind}).",
        },
        "it": {
            "chunk_too_big": "Un blocco può contenere al massimo {mb} MB.",
            "no_report": "Il processo di importazione {job_id} non ha ancora un rapporto ({kind}).",
        },
    },
)

#: The name an upload is reported under when the screen sends none.
DEFAULT_UPLOAD_NAME = "uploaded file"


class ImportSourceOut(BaseModel):
    name: str
    label: str
    #: Whether palaia can read it directly from a running service.
    live: bool = False
    #: For those: what an address looks like.
    example_url: str | None = None
    #: ``server``: an MCP server palaia connects to. ``api``: the service's
    #: own API, with an access key.
    live_kind: Literal["server", "api"] | None = None
    #: For ``api``: where the hosted service answers, if there is one.
    address: str = ""
    #: For ``api``: whether it never answers without a key.
    key_required: bool = False


class LiveServerOut(BaseModel):
    """A connected outside server a live import could read."""

    key: str
    name: str
    #: It waits for its owner to sign in (again).
    sign_in_needed: bool


class LiveImportIn(BaseModel):
    source: str
    #: The key of a connected server, for a source read over MCP.
    server: str = ""
    #: The service's address, for one read through its API.
    address: str = Field(default="", max_length=2000)
    #: Kept in the secret store until everything is read; never returned.
    access_key: SecretStr = Field(default=SecretStr(""), max_length=10_000)


class AccessKeyIn(BaseModel):
    """Another access key for an import that still reads its service."""

    access_key: SecretStr = Field(max_length=10_000)


class ImportSourcesOut(BaseModel):
    """What the import screen offers: every source by name and label, the
    largest import in bytes (the free disk space is checked on top) and the
    chunk size of the upload. ``auto`` is always accepted on top."""

    sources: list[ImportSourceOut]
    max_upload_bytes: int
    chunk_bytes: int


class ImportJobIn(BaseModel):
    source: str = "auto"
    exported_at: str = ""
    destination: Literal["note", "capture"] | None = None
    filename: str = ""
    size: int = Field(ge=0)
    #: The file's ``File.lastModified``: milliseconds since the epoch.
    last_modified: int | None = Field(default=None, ge=0, le=253_402_300_799_000)


class ImportJobOut(BaseModel):
    """One import job as the screen shows it (:class:`ImportJob`)."""

    id: str
    vault: str
    source: str
    transport: str
    server: str
    origin: str
    state: str
    exported_at: str | None
    destination: str | None
    consolidation: str | None
    created_at: str
    updated_at: str
    upload_name: str
    upload_size: int
    upload_received: int
    #: The file's ``last_modified`` as the job was created, in milliseconds
    #: since the epoch (``None``: none was sent).
    upload_last_modified: int | None = None
    staged: bool
    #: It reads its service with an access key (never returned).
    keyed: bool = False
    #: Every file of the upload is staged, so its source may still change.
    staged_all: bool = False
    staged_files: int
    staged_bytes: int
    done: int
    total: int
    #: The note read last, while a service is being read.
    reading: str = ""
    detected_source: str | None
    preview_counts: dict[str, int] | None
    counts: dict[str, int] | None
    error: str | None
    candidates: list[dict[str, str]] | None = None
    resumed: int
    started_at: str | None
    finished_at: str | None

    @classmethod
    def of(cls, job: ImportJob) -> ImportJobOut:
        data = job.to_json()
        data["error"] = job.error_shown()
        modified = job.upload_modified
        data["upload_last_modified"] = round(modified * 1000) if modified is not None else None
        return cls.model_validate(data)


class ImportJobReportOut(ImportReportResult):
    """A job's report, with the kind of every reason in it."""

    #: Each ``reason`` and each ``detail`` of an item not written -> its kind.
    reason_kinds: dict[str, ReasonKind] = Field(default_factory=dict)

    @classmethod
    def of(cls, report: dict[str, Any]) -> ImportJobReportOut:
        out = cls.model_validate(report)
        reasons = [skip.reason for skip in out.skipped]
        reasons += [item.detail for item in out.items if item.outcome == "skipped"]
        out.reason_kinds = {reason: reason_kind(reason) for reason in reasons}
        return out


class UploadChunkOut(BaseModel):
    offset: int
    length: int
    crc32: int


class UploadOut(BaseModel):
    """What the hub holds of a job's upload, chunk by chunk."""

    received: int
    chunks: list[UploadChunkOut]


def _source_out(name: str, label: str, *, live: bool) -> ImportSourceOut:
    out = ImportSourceOut(name=name, label=label)
    if not live:
        return out
    server, api = readers().get(name), api_readers().get(name)
    if server is not None:
        out.live, out.live_kind, out.example_url = True, "server", server.example_url
    elif api is not None:
        out.live, out.live_kind, out.example_url = True, "api", api.example_url
        out.address, out.key_required = api.default_address, api.key_required
    return out


def _service_name(source: str, address: str) -> str:
    """How the job and its messages name the service: tool and host."""
    label = sources()[source].label
    try:
        host = urlsplit(address).hostname
    except ValueError:
        host = None
    return f"{label} ({host})" if host else label


def build_import_router(
    jobs: ImportJobManager,
    *,
    consolidation: ConsolidationService | None = None,
    upstreams: UpstreamService | None = None,
) -> APIRouter:
    """The import routes, bound to the hub's import jobs.

    With ``consolidation`` (SPEC-702), starting an import asks the
    consolidation question first: ``?consolidation=off|suggest|auto``
    answers it for this import; a memory nobody answered for refuses the
    start (409) until it is answered, and takes the answer as its setting.
    With ``upstreams``, an import can also read a connected server directly.
    """
    # Quiet: a live import is created with an access key (issue #1301).
    router = APIRouter(tags=["dashboard"], route_class=QuietValidationRoute)
    consolidation_service = consolidation

    def http_error(exc: Exception) -> HTTPException:
        if isinstance(exc, UnknownImportJobError | VaultNotFoundError | UpstreamNotConfiguredError):
            return HTTPException(status_code=404, detail=str(exc))
        if isinstance(exc, InsufficientDiskError):
            return HTTPException(status_code=507, detail=str(exc))
        if isinstance(exc, ImportLimitError):
            return HTTPException(status_code=413, detail=str(exc))
        return HTTPException(status_code=400, detail=str(exc))

    caller_errors: tuple[type[Exception], ...] = (
        ImportJobError,
        UnknownImportJobError,
        VaultNotFoundError,
        *IMPORT_INPUT_ERRORS,
    )

    live_errors: tuple[type[Exception], ...] = (
        UpstreamNotConfiguredError,
        LiveImportError,
        SecretStoreError,
        *caller_errors,
    )

    @router.get("/api/vaults/import-sources", response_model=ImportSourcesOut)
    async def import_sources() -> ImportSourcesOut:
        return ImportSourcesOut(
            sources=[
                _source_out(source.name, source.label, live=upstreams is not None)
                for source in sources().values()
            ],
            max_upload_bytes=jobs.limits.max_total_bytes,
            chunk_bytes=MAX_CHUNK_BYTES,
        )

    @router.post(
        "/api/vaults/{vault_key}/import/jobs",
        response_model=ImportJobOut,
        status_code=201,
        responses={
            413: {"description": "over the largest import"},
            507: {"description": "not enough free disk space"},
        },
    )
    async def create_job(vault_key: str, body: ImportJobIn) -> ImportJobOut:
        try:
            job = await jobs.create(
                vault=vault_key,
                source=body.source.strip() or "auto",
                transport="upload",
                origin=body.filename.strip() or DEFAULT_UPLOAD_NAME,
                exported_at=body.exported_at.strip() or None,
                destination=body.destination,
                upload_name=body.filename.strip(),
                upload_size=body.size,
                upload_modified=(
                    body.last_modified / 1000 if body.last_modified is not None else None
                ),
            )
        except caller_errors as exc:
            raise http_error(exc) from exc
        return ImportJobOut.of(job)

    @router.get("/api/import/live-servers", response_model=list[LiveServerOut])
    async def live_servers(source: str) -> list[LiveServerOut]:
        if upstreams is None:
            return []
        try:
            reader = get_reader(source)
        except LiveImportError as exc:
            raise http_error(exc) from exc
        found: list[LiveServerOut] = []
        for status in upstreams.statuses():
            config = upstreams.config(status.key)
            if not config.enabled:
                continue
            waiting = upstreams.needs_sign_in(status.key)
            if waiting or tools_for(reader, status.tools) is not None:
                found.append(
                    LiveServerOut(key=status.key, name=status.display_name, sign_in_needed=waiting)
                )
        return found

    @router.post(
        "/api/vaults/{vault_key}/import/live", response_model=ImportJobOut, status_code=201
    )
    async def create_live_job(vault_key: str, body: LiveImportIn) -> ImportJobOut:
        try:
            if upstreams is None:
                raise UnknownImportJobError(body.server)
            if body.source in api_readers():
                server = body.address.strip()
                origin = _service_name(body.source, server)
            else:
                server = body.server
                origin = upstreams.config(server).display_name
            job = await jobs.create(
                vault=vault_key,
                source=body.source,
                transport="live",
                origin=origin,
                server=server,
                access_key=body.access_key.get_secret_value().strip(),
            )
        except live_errors as exc:
            raise http_error(exc) from exc
        return ImportJobOut.of(job)

    @router.put("/api/import/jobs/{job_id}/access-key", response_model=ImportJobOut)
    async def set_access_key(job_id: str, body: AccessKeyIn) -> ImportJobOut:
        try:
            key = body.access_key.get_secret_value().strip()
            return ImportJobOut.of(await jobs.set_access_key(job_id, key))
        except live_errors as exc:
            raise http_error(exc) from exc

    @router.get("/api/vaults/{vault_key}/import/jobs", response_model=list[ImportJobOut])
    async def list_jobs(vault_key: str) -> list[ImportJobOut]:
        return [ImportJobOut.of(job) for job in jobs.list(vault_key)]

    @router.get("/api/import/jobs/{job_id}", response_model=ImportJobOut)
    async def get_job(job_id: str) -> ImportJobOut:
        try:
            return ImportJobOut.of(jobs.get(job_id))
        except UnknownImportJobError as exc:
            raise http_error(exc) from exc

    @router.put("/api/import/jobs/{job_id}/upload", response_model=ImportJobOut)
    async def upload_chunk(job_id: str, request: Request, offset: int = 0) -> Any:
        body = bytearray()
        async for chunk in request.stream():
            body += chunk
            if len(body) > MAX_CHUNK_BYTES:
                raise HTTPException(
                    status_code=413,
                    detail=_T("chunk_too_big", mb=MAX_CHUNK_BYTES // (1024 * 1024)),
                )
        try:
            job = await jobs.receive_chunk(job_id, offset, bytes(body))
        except (UnknownImportJobError, InsufficientDiskError) as exc:
            # A full disk is a 507, never the 409 a browser answers by
            # sending from where the upload stands again.
            raise http_error(exc) from exc
        except ImportJobError as exc:
            current = jobs.get(job_id)
            return JSONResponse(
                status_code=409,
                content={"detail": str(exc), "job": ImportJobOut.of(current).model_dump()},
            )
        return ImportJobOut.of(job)

    @router.get("/api/import/jobs/{job_id}/upload", response_model=UploadOut)
    async def upload_state(job_id: str) -> UploadOut:
        try:
            job = jobs.get(job_id)
            chunks = jobs.upload_chunks(job_id)
        except UnknownImportJobError as exc:
            raise http_error(exc) from exc
        return UploadOut(
            received=job.upload_received,
            chunks=[
                UploadChunkOut(offset=offset, length=length, crc32=crc)
                for offset, length, crc in chunks
            ],
        )

    @router.post("/api/import/jobs/{job_id}/preview", response_model=ImportJobOut)
    async def preview_job(job_id: str, source: str = "", memory: str = "") -> ImportJobOut:
        try:
            return ImportJobOut.of(
                await jobs.preview(
                    job_id, source=source.strip() or None, vault=memory.strip() or None
                )
            )
        except caller_errors as exc:
            raise http_error(exc) from exc

    @router.post(
        "/api/import/jobs/{job_id}/start",
        response_model=ImportJobOut,
        responses={507: {"description": "not enough free disk space"}},
    )
    async def start_job(job_id: str, source: str = "", consolidation: str = "") -> ImportJobOut:
        answer: str | None = consolidation.strip() or None
        if consolidation_service is not None:
            try:
                vault = jobs.get(job_id).vault
                answer = consolidation_service.require_import_answer(vault, answer)
            except UnknownImportJobError as exc:
                raise http_error(exc) from exc
            except ConsolidationUnanswered as exc:
                raise HTTPException(status_code=409, detail=str(exc)) from exc
            except ValueError as exc:
                raise HTTPException(status_code=400, detail=str(exc)) from exc
        try:
            job = await jobs.start_apply(
                job_id, source=source.strip() or None, consolidation=answer
            )
        except caller_errors as exc:
            raise http_error(exc) from exc
        if consolidation_service is not None:
            consolidation_service.record_import_answer(job.vault, job.consolidation)  # type: ignore[arg-type]
        return ImportJobOut.of(job)

    @router.get("/api/import/jobs/{job_id}/report", response_model=ImportJobReportOut)
    async def job_report(
        job_id: str, kind: Literal["preview", "apply"] = "apply"
    ) -> ImportJobReportOut:
        try:
            report = jobs.report(job_id, kind)
        except UnknownImportJobError as exc:
            raise http_error(exc) from exc
        if report is None:
            raise HTTPException(
                status_code=404,
                detail=_T("no_report", job_id=job_id, kind=kind),
            )
        return ImportJobReportOut.of(report)

    @router.delete("/api/import/jobs/{job_id}", response_model=ImportJobOut)
    async def cancel_job(job_id: str) -> ImportJobOut:
        try:
            return ImportJobOut.of(await jobs.cancel(job_id))
        except caller_errors as exc:
            raise http_error(exc) from exc

    return router


__all__ = [
    "DEFAULT_UPLOAD_NAME",
    "ImportJobIn",
    "ImportJobOut",
    "ImportJobReportOut",
    "ImportSourceOut",
    "ImportSourcesOut",
    "UploadChunkOut",
    "UploadOut",
    "build_import_router",
]
