"""What becomes of an import nobody finishes, of the jobs of a closed memory,
and how a job speaks to the person who looks at it."""

from __future__ import annotations

from datetime import UTC, datetime, timedelta
from pathlib import Path

import pytest

from palaia_hub.i18n import LOCALES, Text, use_locale
from palaia_hub.importers import items_from_batch
from palaia_hub.importers.jobs import (
    ABANDONED_AFTER,
    ImportJob,
    ImportJobError,
    ImportJobManager,
)
from palaia_hub.importers.registry import NoSourceDetectedError
from palaia_hub.vault import VaultRegistry

pytestmark = pytest.mark.anyio


async def _hub(tmp_path: Path) -> VaultRegistry:
    registry = VaultRegistry(tmp_path / "home")
    await registry.create("trip", registry.home / "vaults" / "trip", ephemeral=True)
    return registry


def _manager(
    tmp_path: Path, registry: VaultRegistry, told: list[tuple[Text, Text]] | None = None
) -> ImportJobManager:
    return ImportJobManager(
        tmp_path / "jobs",
        registry.get,
        free_bytes=lambda _path: 1 << 40,
        notify=None if told is None else lambda title, body, _link: told.append((title, body)),
    )


async def _job(jobs: ImportJobManager, source: str = "markdown") -> ImportJob:
    job = await jobs.create(vault="trip", source=source, transport="session", origin="an app")
    notes = [(f"n{i}.md", f"# Note {i}\n\nText {i}.\n".encode(), None) for i in range(4)]
    return await jobs.add_files(job.id, items_from_batch(notes))


async def test_closing_a_memory_takes_its_imports_with_it(tmp_path: Path) -> None:
    registry = await _hub(tmp_path)
    jobs = _manager(tmp_path, registry)
    job = await _job(jobs)
    async with jobs.closing("trip"):
        with pytest.raises(ImportJobError, match="being closed"):
            await jobs.create(vault="trip", source="auto", transport="session", origin="x")
        with pytest.raises(ImportJobError, match="being closed"):
            await jobs.start_apply(job.id)
        await registry.archive("trip")
    assert jobs.list("trip") == []
    assert not (jobs.root / job.id).exists()
    await registry.create("trip", registry.home / "vaults" / "trip", ephemeral=True)
    assert _manager(tmp_path, registry).list("trip") == []  # after a restart too
    assert (await _job(jobs)).state == "open"  # the new memory takes imports


async def test_a_close_that_fails_keeps_the_imports(tmp_path: Path) -> None:
    registry = await _hub(tmp_path)
    jobs = _manager(tmp_path, registry)
    job = await _job(jobs)
    with pytest.raises(OSError):
        async with jobs.closing("trip"):
            raise OSError("read-only")
    await jobs.start_apply(job.id)
    assert (await jobs.wait(job.id, 60)).state == "done"


async def test_a_memory_being_imported_into_is_not_closed(tmp_path: Path) -> None:
    registry = await _hub(tmp_path)
    jobs = _manager(tmp_path, registry)
    job = await _job(jobs)
    await jobs.start_apply(job.id)
    with pytest.raises(ImportJobError, match="still running"):
        async with jobs.closing("trip"):
            raise AssertionError("closed under a running import")
    assert (await jobs.wait(job.id, 60)).state == "done"


async def test_a_new_memory_of_the_same_name_never_gets_an_old_import(tmp_path: Path) -> None:
    """The memory went without the jobs being told (a crash in between)."""
    registry = await _hub(tmp_path)
    told: list[tuple[Text, Text]] = []
    jobs = _manager(tmp_path, registry, told)
    job, other = await _job(jobs), await _job(jobs)
    await registry.archive("trip")
    await jobs.clean_up()
    assert len(jobs.list("trip")) == 2  # not there: maybe only unavailable
    await jobs.start_apply(job.id)
    failed = await jobs.wait(job.id, 60)
    with use_locale("de"):
        assert failed.state == "failed"
        assert "gibt es nicht mehr" in (failed.error_shown() or "")
    await registry.create("trip", registry.home / "vaults" / "trip", ephemeral=True)
    await jobs.start_apply(other.id)
    assert (await jobs.wait(other.id, 60)).state == "failed"
    await jobs.clean_up()
    assert jobs.list("trip") == []


async def test_an_import_nobody_touches_is_cancelled(tmp_path: Path) -> None:
    registry = await _hub(tmp_path)
    jobs = _manager(tmp_path, registry)
    old, recent, done = await _job(jobs), await _job(jobs), await _job(jobs)
    await jobs.start_apply(done.id)
    await jobs.wait(done.id, 60)
    long_ago = (datetime.now(UTC) - ABANDONED_AFTER - timedelta(hours=1)).isoformat()
    jobs.get(old.id).updated_at = long_ago
    jobs.get(done.id).updated_at = long_ago
    jobs.get(recent.id).updated_at = (
        datetime.now(UTC) - ABANDONED_AFTER + timedelta(hours=1)
    ).isoformat()
    await jobs.clean_up()
    assert [jobs.get(j.id).state for j in (old, recent, done)] == ["cancelled", "open", "done"]
    assert not (jobs.root / old.id / "files").exists()


async def test_a_queued_job_shows_no_progress_of_its_preview(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    registry = await _hub(tmp_path)
    jobs = _manager(tmp_path, registry)
    job = await _job(jobs)
    await jobs.preview(job.id)
    assert (await jobs.wait(job.id, 60)).done > 0
    monkeypatch.setattr(jobs, "_spawn", lambda _job, dry_run: None)  # its turn has not come
    started = await jobs.start_apply(job.id)
    assert (started.state, started.done, started.total) == ("queued", 0, 0)


@pytest.mark.parametrize("locale", LOCALES)
async def test_starting_twice_is_refused_in_plain_words(tmp_path: Path, locale: str) -> None:
    registry = await _hub(tmp_path)
    jobs = _manager(tmp_path, registry)
    job = await _job(jobs)
    refusals: list[str] = []
    with use_locale(locale):
        await jobs.start_apply(job.id)
        with pytest.raises(ImportJobError) as running:
            await jobs.start_apply(job.id)
        await jobs.wait(job.id, 60)
        with pytest.raises(ImportJobError) as done:
            await jobs.start_apply(job.id)
        refusals = [str(running.value), str(done.value)]
    assert refusals[0] != refusals[1]
    for text in refusals:
        assert job.id not in text and "queued" not in text and "'done'" not in text


@pytest.mark.parametrize("locale", LOCALES)
async def test_an_unrecognised_source_is_told_in_one_language_without_the_list(
    tmp_path: Path, locale: str
) -> None:
    registry = await _hub(tmp_path)
    told: list[tuple[Text, Text]] = []
    jobs = _manager(tmp_path, registry, told)
    job = await jobs.create(vault="trip", source="auto", transport="session", origin="x")
    await jobs.add_files(job.id, items_from_batch([("data.json", b'{"a": 1}', None)]))
    await jobs.start_apply(job.id)
    job = await jobs.wait(job.id, 60)
    assert job.state == "failed"
    assert "obsidian" in (job.error or "")  # an AI app picks from the names
    shown = NoSourceDetectedError.text.render(locale)
    with use_locale(locale):
        assert job.error_shown() == shown
        assert "obsidian" not in shown.lower()
        [(_title, body)] = told
        assert shown in str(body)
