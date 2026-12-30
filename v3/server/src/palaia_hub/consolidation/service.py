"""Consolidation runs: when, how, and what is remembered (SPEC-702).

:class:`ConsolidationService` is the one place a run happens, whatever
started it — the dashboard's "run now", ``palaia consolidate``, the MCP
tool, the schedule, or the end of an import. A run:

1. refuses unless the memory's mode is ``suggest`` or ``auto`` (``unset``
   and ``off`` change nothing, from any trigger);
2. waits for a running import into the same memory, and holds the memory's
   one run slot;
3. finds candidate groups without a model (:mod:`.candidates`) — an
   unchanged memory ends here, at no cost;
4. per group, asks the model for a plan through the consolidation profile
   (read-only tools), checks it (:mod:`.checks`), and either applies it with
   a journal (``auto``, :mod:`.apply`) or writes a ``review/`` proposal
   (``suggest``); a group the model leaves, or whose plan fails a check, is
   remembered and not asked about again until one of its notes changes;
5. stops at a group boundary when the mode is switched away, when the
   run's cap is reached, or when the model's usage limit is hit (runs then
   pause until the limit resets);
6. writes the journal: the store, a ``meta/consolidation/<run>`` note, and
   ``consolidation.run.*`` events; repeated failures raise a
   ``doctor.finding``.
"""

from __future__ import annotations

import asyncio
import contextlib
import dataclasses
import json
import logging
import secrets
from collections.abc import Awaitable, Callable, Mapping, Sequence
from datetime import UTC, datetime, timedelta, tzinfo
from typing import Any

from ..curator.models import SessionResult
from ..curator.session import SessionRequest, SessionRunner
from ..i18n import Text, text_from_json
from ..vault import Note, VaultEngine, VaultError
from ..vault.links import iter_links
from .apply import ApplyFailed, GroupChanged, PlanApplier, UndoRefused, attribution, now_iso
from .candidates import Similar, body_hash, find_candidates
from .checks import (
    CatalogName,
    OverBudget,
    PlanRejected,
    SimNote,
    apply_sim,
    check_plan,
    is_reserved,
    plan_resolver,
    protections,
    resolve_plan,
)
from .models import (
    CandidateGroup,
    ChangeRecord,
    ConsolidationPlan,
    ConsolidationSettings,
    ImportAnswer,
    LeftGroup,
    MergeOp,
    MoveOp,
    PlanParseError,
    ReplaceBodyOp,
    RetireOp,
    RetitleOp,
    RunRecord,
    Trigger,
    parse_plan_output,
)
from .ops import merged_body, moved_path
from .prompt import PROMPT_VERSION, build_prompt
from .store import ConsolidationStore
from .texts import TEXTS as _T

logger = logging.getLogger("palaia_hub.consolidation.service")

#: Consecutive failed runs of one memory before a ``doctor.finding``.
FAILURES_BEFORE_FINDING = 3
#: Failed sessions in a row inside one run before the run gives up.
SESSION_FAILURES_BEFORE_STOP = 3
#: The most groups one run asks the model about (more only when the person
#: allows more changes than this). The rest waits for the next run.
GROUPS_PER_RUN = 200
#: Seconds between checks for a running import / a due schedule.
POLL_SECONDS = 5.0
#: The store's state key an import outside the hub (the ``palaia import``
#: command) leaves for the hub: its answer, or empty for "the memory's
#: setting". The next schedule tick starts the run.
AFTER_IMPORT_STATE = "after_import_requested"
#: The state key ``palaia consolidate <memory>`` leaves: run now, by hand.
RUN_REQUEST_STATE = "run_requested"
SCHEDULE_TICK_SECONDS = 60.0
#: How long a run waits for an import into the same memory.
IMPORT_WAIT_SECONDS = 6 * 3600.0

JOURNAL_FOLDER = "meta/consolidation"

Publish = Callable[[str, dict[str, Any]], None]
EngineFor = Callable[[str], Awaitable[VaultEngine]]


class ConsolidationRefused(RuntimeError):
    """The memory's settings do not allow this (off / unset / running)."""


class ConsolidationUnanswered(ConsolidationRefused):
    """An import into a memory that was never asked about consolidation."""


class UnknownRun(LookupError):
    pass


def unanswered_message(vault: str) -> Text:
    return _T.later("unanswered", vault=vault)


def refused_message(vault: str, settings: ConsolidationSettings) -> Text:
    key = "refused_unset" if settings.mode == "unset" else "refused_off"
    return _T.later(key, vault=vault)


class ConsolidationService:
    """Settings, runs, the schedule and the journal of every memory."""

    def __init__(
        self,
        store: ConsolidationStore,
        engine_for: EngineFor,
        *,
        vault_names: Callable[[], Sequence[str]],
        runner_for: Callable[[ConsolidationSettings], SessionRunner],
        model_info: Callable[[ConsolidationSettings], tuple[bool, str]],
        allowed_tools: Callable[[str], Sequence[str]] = lambda _vault: (),
        runner_options: Callable[[], list[tuple[str | None, str]]] = lambda: [],
        similar_for: Callable[[str], Similar | None] = lambda _vault: None,
        import_busy: Callable[[str], bool] = lambda _vault: False,
        purpose_for: Callable[[str], str] = lambda _vault: "",
        publish: Publish | None = None,
        timezone: Callable[[], tzinfo | None] = lambda: None,
        clock: Callable[[], datetime] | None = None,
        utc_now: Callable[[], datetime] = lambda: datetime.now(UTC),
        poll_seconds: float = POLL_SECONDS,
    ) -> None:
        self.store = store
        self._engine_for = engine_for
        self._vault_names = vault_names
        self._runner_for = runner_for
        self._model_info = model_info
        self._allowed_tools = allowed_tools
        self._runner_options = runner_options
        self._similar_for = similar_for
        self._import_busy = import_busy
        self._purpose_for = purpose_for
        self._publish = publish
        #: The hub's time zone (issue #1365), asked at every moment.
        #: ``None``: the server's own with its rules (daylight saving),
        #: never a fixed offset taken once at start.
        self._tz = timezone
        self._utc_now = utc_now
        self._clock = clock or (lambda: local_time(self._utc_now(), self._tz()))
        self._poll = poll_seconds
        self._running: dict[str, asyncio.Task[RunRecord]] = {}
        #: Memories whose run still waits for an import to end.
        self._waiting: set[str] = set()
        #: An import's answer that arrived while the memory's run waited for
        #: that import: the run takes it over before it judges anything.
        self._import_answers: dict[str, ImportAnswer] = {}
        self._schedule_task: asyncio.Task[None] | None = None
        #: Called after every tick of the schedule: the clean-up of old
        #: imports (:meth:`~palaia_hub.importers.jobs.ImportJobManager.clean_up`).
        self.on_tick: Callable[[], Awaitable[None]] | None = None

    # ------------------------------------------------------------ settings

    def vault_names(self) -> list[str]:
        return list(self._vault_names())

    def settings(self, vault: str) -> ConsolidationSettings:
        return self.store.settings(vault)

    def update_settings(self, vault: str, settings: ConsolidationSettings) -> ConsolidationSettings:
        if settings.mode == "unset":
            raise ValueError(_T.later("mode_unset"))
        options = {value for value, _label in self._runner_options()}
        if settings.runner is not None and options and settings.runner not in options:
            raise ValueError(
                _T.later(
                    "runner_unavailable",
                    runner=settings.runner,
                    options=", ".join(sorted(str(o) for o in options if o)),
                )
            )
        previous = self.store.settings(vault)
        if settings.runs and (not previous.runs or settings.schedule != previous.schedule):
            # The schedule counts from now (issue #1434, as for agents in
            # #1388): a time that already passed is done, one still to come
            # is not, also when the old time ran in the same day or week.
            self.store.set_state(vault, "last_slot", due_slot(settings, self._clock()))
        self.store.save_settings(vault, settings)
        return settings

    def unanswered(self, vaults: Sequence[str] | None = None) -> list[str]:
        names = list(self._vault_names() if vaults is None else vaults)
        return sorted(name for name in names if not self.store.settings(name).answered)

    def require_import_answer(self, vault: str, answer: str | None) -> ImportAnswer | None:
        """The import's answer, validated; refuses an import into an unset
        memory without one (SPEC-702 "Asked at every migration/import")."""
        if answer is not None and answer not in ("off", "suggest", "auto"):
            raise ValueError(_T.later("bad_answer", answer=answer))
        if answer is None and not self.store.settings(vault).answered:
            raise ConsolidationUnanswered(unanswered_message(vault))
        return answer  # type: ignore[return-value]

    def record_import_answer(self, vault: str, answer: ImportAnswer | None) -> None:
        """While a memory is unset, an import's answer becomes its setting."""
        if answer is None:
            return
        current = self.store.settings(vault)
        if current.answered:
            return
        self.store.save_settings(
            vault, current.model_copy(update={"mode": answer, "after_import": answer != "off"})
        )

    def import_question(self, vault: str) -> dict[str, Any]:
        """What a preview tells the user and the agent (SPEC-702)."""
        settings = self.store.settings(vault)
        return {
            "question": (
                "Should palaia tidy this memory up after the import (merge duplicates, "
                "file imported notes where they belong, mark outdated notes as "
                "superseded)? Nothing is deleted and every change can be undone."
            ),
            "options": {
                "off": "No, leave the imported notes as they are",
                "suggest": "Suggest changes for me to approve",
                "auto": "Tidy up automatically",
            },
            "current": settings.mode,
            "required": not settings.answered,
        }

    # -------------------------------------------------------------- status

    def status(self, vault: str) -> dict[str, Any]:
        settings = self.store.settings(vault)
        active, label = self._model_info(settings)
        runs = self.store.runs(vault, limit=1)
        return {
            "vault": vault,
            "settings": settings.model_dump(),
            "answered": settings.answered,
            "running": self.is_running(vault),
            "model_active": active,
            "model_label": label,
            "runner_options": [
                {"value": value, "label": text} for value, text in self._runner_options()
            ],
            "paused": self._paused(vault),
            "last_run": runs[0].model_dump() if runs else None,
        }

    def _paused(self, vault: str) -> str | None:
        """Why runs are paused, in the language of the request."""
        paused = self.store.get_state(vault, "paused")
        said = self.store.get_state(vault, "paused_text")
        text = text_from_json(json.loads(said)) if paused and said else None
        return paused if text is None else str(text)

    def speak(self, vault: str, language: str) -> None:
        """The language the person uses for ``vault``: the model gives its
        reasons in it."""
        self.store.set_state(vault, "language", language)

    def forget(self, vault: str) -> None:
        """A memory of this name is created anew: it starts unanswered."""
        self.store.forget_vault(vault)

    def is_running(self, vault: str) -> bool:
        task = self._running.get(vault)
        return task is not None and not task.done()

    def runs(self, vault: str, *, limit: int = 20) -> list[RunRecord]:
        return self.store.runs(vault, limit=limit)

    def run_record(self, run_id: str) -> RunRecord:
        run = self.store.run(run_id)
        if run is None:
            raise UnknownRun(_T.later("no_run", run=run_id))
        return run

    # ------------------------------------------------------------------ runs

    def _check_runnable(self, vault: str, mode: str | None) -> ConsolidationSettings:
        if vault not in set(self._vault_names()):
            raise LookupError(_T.later("no_memory", vault=vault))
        settings = self.store.settings(vault)
        effective = mode or settings.mode
        if effective not in ("suggest", "auto"):
            raise ConsolidationRefused(refused_message(vault, settings))
        if self.is_running(vault):
            raise ConsolidationRefused(_T.later("already_running", vault=vault))
        return settings

    async def start(
        self,
        vault: str,
        trigger: Trigger,
        *,
        mode: str | None = None,
        memory_id: str | None = None,
    ) -> RunRecord:
        """Start a run in the background; returns it as it starts.

        The run is bound to the memory's durable identity
        (:meth:`~palaia_hub.vault.VaultEngine.identity`): it changes that
        memory only, never a later one of the same name. With
        ``memory_id``, a memory that is no longer that one refuses."""
        self._check_runnable(vault, mode)
        current_id = await (await self._engine_for(vault)).identity()
        if memory_id is not None and current_id != memory_id:
            raise ConsolidationRefused(_T.later("memory_replaced", vault=vault))
        # Again after the await: another start may have taken the slot.
        settings = self._check_runnable(vault, mode)
        run = self._new_run(vault, trigger, mode or settings.mode, settings)
        run.memory_id = current_id
        self.store.save_run(run)
        # Until it is past the wait for imports, an import's answer is this
        # run's to take (:meth:`import_answered`).
        self._waiting.add(vault)
        self._running[vault] = asyncio.create_task(self._run_guarded(run, settings.mode))
        return run

    async def run(self, vault: str, trigger: Trigger, *, mode: str | None = None) -> RunRecord:
        """Run now and wait for the end (the CLI, tests)."""
        await self.start(vault, trigger, mode=mode)
        done = await self._running[vault]
        return self.store.run(done.id) or done

    async def wait(self, vault: str) -> RunRecord | None:
        task = self._running.get(vault)
        if task is None:
            return None
        return await asyncio.shield(task)

    def _new_run(
        self, vault: str, trigger: Trigger, mode: str, settings: ConsolidationSettings
    ) -> RunRecord:
        _active, label = self._model_info(settings)
        stamp = self._clock().strftime("%Y%m%d-%H%M%S")
        return RunRecord(
            id=f"cons-{stamp}-{secrets.token_hex(3)}",
            vault=vault,
            trigger=trigger,
            mode="auto" if mode == "auto" else "suggest",
            started_at=now_iso(),
            model=label,
        )

    async def _run_guarded(self, run: RunRecord, baseline: str) -> RunRecord:
        self._emit("consolidation.run.started", _event(run))
        try:
            await self._run(run, baseline)
        except asyncio.CancelledError:
            self._waiting.discard(run.vault)
            self._import_answers.pop(run.vault, None)
            run.stop("stopped", _T.later("run_server_stopped"))
            self._finish(run)
            raise
        except Exception as exc:  # noqa: BLE001 - a run's failure is its outcome
            self._waiting.discard(run.vault)
            self._import_answers.pop(run.vault, None)
            logger.exception("consolidation run %s of %r failed", run.id, run.vault)
            run.state = "failed"
            run.error = str(exc) or type(exc).__name__
            run.error_text = None
        self._finish(run)
        return run

    def _finish(self, run: RunRecord) -> None:
        run.finished_at = now_iso()
        if run.state == "running":
            run.state = "finished"
        run.summary = run.counts.summary()
        self.store.save_run(run)
        if run.state == "failed":
            failures = int(self.store.get_state(run.vault, "failures") or "0") + 1
            self.store.set_state(run.vault, "failures", str(failures))
            self._emit("consolidation.run.failed", _event(run))
            if failures >= FAILURES_BEFORE_FINDING:
                detail = (
                    f"Consolidation of {run.vault!r} failed {failures} times in a row "
                    f"(last: {run.error}). Check Settings > Model and Settings > AI "
                    "tools — the model may have lost its sign-in."
                )
                self._emit(
                    "doctor.finding",
                    {
                        "vault": run.vault,
                        "code": "consolidation-failing",
                        "severity": "warning",
                        "detail": detail,
                        "message": detail,  # its name in release candidates
                    },
                )
        else:
            self.store.set_state(run.vault, "failures", None)
            self._emit("consolidation.run.finished", _event(run))

    async def _wait_for_imports(self, vault: str) -> bool:
        """Wait while an import writes into ``vault``; ``False`` when it
        still writes after :data:`IMPORT_WAIT_SECONDS`."""
        waited = 0.0
        try:
            while self._import_busy(vault):
                if waited >= IMPORT_WAIT_SECONDS:
                    return False
                await asyncio.sleep(self._poll)
                waited += self._poll
            return True
        finally:
            self._waiting.discard(vault)

    async def _run(self, run: RunRecord, baseline: str) -> None:
        """One run. ``baseline`` is the memory's mode when the run was asked
        for: a change of it from then on (also while the run waits for an
        import) stops the run before its next group."""
        vault = run.vault
        if not await self._wait_for_imports(vault):
            # Never judged or written while an import still writes: the run
            # ends here, visibly; the import's end starts the next one.
            hours = f"{IMPORT_WAIT_SECONDS / 3600:g}"
            run.stop("stopped", _T.later("run_import_busy", hours=hours))
            return
        answer = self._import_answers.pop(vault, None)
        if answer is not None:
            # The import this run waited for came with its own answer: that
            # answer decides what happens to the imported notes, before
            # anything the waiting run was asked for.
            if answer == "off":
                run.stop("stopped", _T.later("run_import_said_no"))
                return
            run.mode = answer
            run.trigger = "import"
            self.store.save_run(run)
        engine = await self._engine_for(vault)
        if run.memory_id is not None and await engine.identity() != run.memory_id:
            run.stop("stopped", _T.later("run_memory_replaced"))
            return
        settings = self.store.settings(vault)
        if settings.mode != baseline:
            run.stop("stopped", _switched_to(settings.mode))
            return
        # Edits made outside palaia (an editor, a sync) are committed first,
        # as a person's: the protection of human-edited notes sees them.
        guard_people = run.mode == "auto" and not settings.include_human_notes
        try:
            await engine.commit_external_changes()
        except VaultError as exc:
            if guard_people:
                # Uncommitted edits would pass for palaia's own: a person's
                # notes cannot be told apart, so nothing is judged this time.
                run.stop("failed", _T.later("run_outside_edits", detail=str(exc)))
                return
            logger.warning("consolidation %s: outside edits not recorded: %s", run.id, exc)
        if self.store.get_state(vault, "prompt") != PROMPT_VERSION:
            # What the model left alone, it left under other instructions:
            # those groups are judged once more. A note with a suggestion
            # is not: it would get the same one twice.
            paths = map(engine.path_for_permalink, self.store.proposed(vault))
            self.store.reopen_left(vault, keep={path for path in paths if path})
            self.store.set_state(vault, "prompt", PROMPT_VERSION)
        scan = await find_candidates(
            engine,
            self.store.seen(vault),
            left=self.store.left_signatures(vault),
            similar=self._similar_for(vault),
        )
        if not scan.groups:
            # SPEC-702 "an unchanged memory: a scheduled run makes no model call".
            self.store.replace_seen(vault, scan.seen)
            return
        run.found = len(scan.groups)
        self.store.save_run(run)
        language = self.store.get_state(vault, "language")
        run_changes: list[ChangeRecord] = []
        runner = self._runner_for(settings)
        applier = PlanApplier(engine, self.store)
        budget = settings.max_changes_per_run
        folders = _folders(engine)
        purpose = self._purpose_for(vault) or (engine.info().purpose or "a palaia memory")
        unprocessed: set[str] = set()
        session_failures = 0
        index = 0
        # One model session per group, and most groups need no change: the
        # sessions have a bound of their own, so a run gets through a memory
        # while a large import still cannot start a session per note.
        sessions_left = max(GROUPS_PER_RUN, settings.max_changes_per_run)
        links, catalog = await _link_inputs(engine)
        for position, group in enumerate(scan.groups):
            current = self.store.settings(vault)
            if current.mode != baseline or budget <= 0 or sessions_left <= 0:
                for rest in scan.groups[position:]:
                    unprocessed.update(note.path for note in rest.notes)
                if current.mode != baseline:
                    # Switched while the run went on (to off, or to the other
                    # mode): the next run follows the new setting.
                    run.stop("stopped", _switched_to(current.mode))
                break
            notes = await _read_group(engine, group)
            if notes is None:
                unprocessed.update(note.path for note in group.notes)
                continue  # changed since the scan: looked at next run
            human_last, unknown = await _origins(engine, notes)
            if guard_people and unknown:
                # Whether a person edited these last cannot be read: judged
                # again next run rather than written as if palaia had.
                unprocessed.update(note.path for note in group.notes)
                logger.info(
                    "consolidation %s: origin of %s unknown, deferred", run.id, sorted(unknown)
                )
                continue
            sessions_left -= 1
            session = await self._judge(
                runner, run, position, vault, purpose, group, notes, folders, language
            )
            if session.limit_hit or not session.launched or session.not_signed_in:
                for rest in scan.groups[position:]:
                    unprocessed.update(note.path for note in rest.notes)
                detail = _session_detail(session)
                if session.limit_hit:
                    reason = _T.later("run_limit", detail=detail)
                    run.stop("stopped", reason)
                    self.store.set_state(vault, "paused", run.error)
                    self.store.set_state(vault, "paused_text", json.dumps(reason.to_json()))
                else:
                    run.stop("failed", _T.later("run_no_model", detail=detail))
                break
            self.store.set_state(vault, "paused", None)
            self.store.set_state(vault, "paused_text", None)
            if session.failed:
                session_failures += 1
                unprocessed.update(note.path for note in group.notes)
                if session_failures >= SESSION_FAILURES_BEFORE_STOP:
                    for rest in scan.groups[position + 1 :]:
                        unprocessed.update(note.path for note in rest.notes)
                    run.stop(
                        "failed",
                        _T.later(
                            "run_sessions_failed",
                            count=session_failures,
                            detail=_session_detail(session),
                        ),
                    )
                    break
                continue
            session_failures = 0
            try:
                plan = parse_plan_output(session.stdout)
            except PlanParseError as exc:
                self._leave(run, group, f"no usable plan: {exc}", rejected=True)
                continue
            if plan.leaves:
                self._leave(run, group, plan.reason)
                continue
            sim, others = _simulation_inputs(engine, notes)
            try:
                plan = resolve_plan(plan, sim)
                check_plan(
                    plan,
                    sim,
                    protected=protections(
                        sim,
                        human_last=human_last,
                        include_human_notes=settings.include_human_notes,
                    )
                    if run.mode == "auto"
                    else protections(sim, human_last=(), include_human_notes=True),
                    other_names=others,
                    budget=budget,
                    keep_every_line=run.mode == "auto",
                    links=links,
                    catalog=catalog,
                    vault=vault,
                )
            except OverBudget as exc:
                # Not wrong, only larger than what this run may still change:
                # judged again by a run with room for it, never remembered
                # as rejected.
                unprocessed.update(note.path for note in group.notes)
                logger.info("consolidation %s: group deferred: %s", run.id, exc)
                continue
            except PlanRejected as exc:
                self._leave(run, group, f"plan rejected: {exc}", rejected=True)
                continue
            # What was checked: each note's text *and* place.
            expected = {(note.permalink or note.path): (note.path, note.checksum) for note in notes}
            # Numbered after every change journaled so far, also one a failed
            # group journaled and rolled back again.
            index = max(index, self.store.next_index(run.id))
            if run.mode == "auto":
                try:
                    changes = await applier.apply(
                        run.id, plan, expected=expected, first_index=index
                    )
                except GroupChanged as exc:
                    # Changed while the model judged it: judged again next run.
                    unprocessed.update(note.path for note in group.notes)
                    logger.info("consolidation %s: group changed, deferred: %s", run.id, exc)
                    continue
                except ApplyFailed as exc:
                    unprocessed.update(note.path for note in group.notes)
                    run.counts.rejected += 1
                    run.judged += 1
                    self.store.add_left(run.id, _left_group(group, rejected=True))
                    logger.warning("consolidation %s: group not applied: %s", run.id, exc)
                    continue
                run_changes.extend(changes)
                for change in changes:
                    run.counts.add(change.op)
                index += len(changes)
                budget -= len(changes)
                # Only the group's notes changed: refresh their names and
                # the links they carry now (a merge brings the source's).
                catalog = _catalog_names(engine)
                for note in notes:
                    with contextlib.suppress(VaultError):
                        changed = await engine.read_note(note.permalink or note.path)
                        links = sorted(
                            {*links, *(li.target for li in iter_links(changed.body) if li.target)}
                        )
            else:
                change = await self._propose(engine, run, index, plan, sim, expected)
                run.counts.add("proposal")
                index += 1
                budget -= len(plan.operations)
            run.judged += 1
            self.store.save_run(run)
        await self._update_seen(engine, vault, scan.seen, unprocessed, run_changes)
        if self.store.next_index(run.id):
            await self._write_journal_note(engine, run)

    async def _judge(
        self,
        runner: SessionRunner,
        run: RunRecord,
        position: int,
        vault: str,
        purpose: str,
        group: CandidateGroup,
        notes: Sequence[Note],
        folders: Sequence[str],
        language: str | None,
    ) -> SessionResult:
        prompt = build_prompt(
            vault=vault,
            purpose=purpose,
            group=group,
            notes=notes,
            folders=folders,
            language=language,
        )
        request = SessionRequest(
            vault=vault,
            capture_id=f"{run.id}-g{position + 1}",
            prompt=prompt,
            endpoint="",
            allowed_tools=tuple(self._allowed_tools(vault)),
        )
        try:
            return await runner.run(request)
        except Exception as exc:  # noqa: BLE001 - a broken session is an outcome
            logger.exception("consolidation: session raised")
            return SessionResult(exit_code=-1, stderr=f"session raised: {exc}")

    def _leave(
        self, run: RunRecord, group: CandidateGroup, reason: str, *, rejected: bool = False
    ) -> None:
        if rejected:
            run.counts.rejected += 1
        else:
            run.counts.left += 1
        run.judged += 1
        self.store.add_left(
            run.id, _left_group(group, reason="" if rejected else reason, rejected=rejected)
        )
        self.store.remember_left(run.vault, group.signature, reason, now_iso())
        self.store.save_run(run)

    async def _update_seen(
        self,
        engine: VaultEngine,
        vault: str,
        scanned: Mapping[str, tuple[str, str]],
        unprocessed: set[str],
        changes: Sequence[ChangeRecord],
    ) -> None:
        """Remember what this run looked at: the versions its scan saw, and
        what its own changes wrote — nothing else.

        A note created or edited by someone else while the run went on is
        not among them, so the next run looks at it. A note this run wrote
        is remembered as its write left it, and only while it is still
        that: an edit right after is looked at next run."""
        await engine.refresh()
        seen = {path: value for path, value in scanned.items() if path not in unprocessed}
        written: dict[str, tuple[str, str]] = {}
        for change in changes:
            for item in change.touched:
                seen.pop(item.path_before, None)
                written[item.permalink] = (item.path_after, item.checksum_after)
        for permalink, (path, checksum) in written.items():
            seen.pop(path, None)
            entry = engine.catalog.get(path)
            if entry is None or entry.checksum != checksum or is_reserved(path):
                continue
            try:
                note = await engine.read_note(path)
            except VaultError:  # pragma: no cover - vanished
                continue
            if note.checksum == checksum and (note.permalink or note.path) == permalink:
                seen[path] = (checksum, body_hash(note.body))
        self.store.replace_seen(vault, seen)

    async def _propose(
        self,
        engine: VaultEngine,
        run: RunRecord,
        index: int,
        plan: ConsolidationPlan,
        sim: Mapping[str, SimNote],
        expected: Mapping[str, tuple[str, str]],
    ) -> ChangeRecord:
        """``suggest`` mode: a ``review/`` proposal the curator's apply runs
        once a person approves it (format spec §8).

        Each step is written from the state the steps before it leave —
        the same simulation the checks ran — so a merge into a note that
        an earlier merge already grew carries what that merge brought. The
        proposal records the checksum each note had, and the curator's
        apply writes nothing if one changed since."""
        state = {
            key: dataclasses.replace(
                note, aliases=list(note.aliases), frontmatter=dict(note.frontmatter)
            )
            for key, note in sim.items()
        }
        resolve = plan_resolver(sim)
        operations: list[dict[str, Any]] = []
        lines: list[str] = []
        for op in plan.operations:
            if isinstance(op, MergeOp):
                source, target = state[op.source], state[op.target]
                merged = merged_body(target.body, source.body, source.title)
                if merged != target.body:
                    operations.append(
                        {
                            "op": "append",
                            "target": op.target,
                            "text": merged[len(target.body.rstrip()) :].strip("\n"),
                        }
                    )
                operations.append({"op": "supersede", "target": op.source, "by": op.target})
                lines.append(f"- Merge “{source.title}” into “{target.title}”: {op.reason}")
            elif isinstance(op, RetireOp):
                operations.append({"op": "supersede", "target": op.target, "by": op.replaced_by})
                lines.append(f"- Mark {op.target} superseded by {op.replaced_by}: {op.reason}")
            elif isinstance(op, MoveOp):
                folder = (
                    moved_path("x.md", op.folder).rsplit("/", 1)[0] if op.folder.strip("/") else ""
                )
                operations.append({"op": "move", "target": op.target, "folder": folder})
                lines.append(f"- Move {op.target} to {folder or 'the top folder'}: {op.reason}")
            elif isinstance(op, RetitleOp):
                operations.append({"op": "retitle", "target": op.target, "title": op.title.strip()})
                lines.append(f"- Retitle {op.target} to “{op.title.strip()}”: {op.reason}")
            elif isinstance(op, ReplaceBodyOp):
                operations.append({"op": "replace_body", "target": op.target, "body": op.body})
                lines.append(f"- Rewrite {op.target}: {op.reason}")
            else:
                operations.append({"op": "append", "target": op.target, "text": op.text})
                lines.append(f"- Add to {op.target}: {op.reason}")
            apply_sim(state, resolve, op)
        targets = sorted({ref for op in plan.operations for ref in _refs(op)})
        title = f"Consolidation proposal {run.id} #{index + 1}"
        body = "\n".join(
            [
                "palaia's consolidation suggests the changes below. Approve by setting "
                "`status: approved`; nothing is deleted, notes that go are archived as "
                "superseded.",
                "",
                *lines,
                "",
                "```json plan",
                json.dumps(
                    {
                        "operations": operations,
                        "expected": {key: checksum for key, (_path, checksum) in expected.items()},
                        "expected_paths": {key: path for key, (path, _sum) in expected.items()},
                    },
                    indent=2,
                    ensure_ascii=False,
                ),
                "```",
                "",
            ]
        )
        path = f"review/consolidation-{run.id}-{index + 1}.md"
        result = await engine.write_note(
            path,
            body=body,
            title=title,
            frontmatter={"type": "proposal", "status": "proposed", "proposed_by": "consolidation"},
            attribution=attribution(run.id),
            summary=f"consolidation proposal {run.id} #{index + 1}",
            must_create=True,
        )
        said = _T.later(
            "did_propose",
            count=len(plan.operations),
            note=result.note.permalink if result.note else path,
        )
        change = ChangeRecord(
            run_id=run.id,
            index=index,
            op="proposal",
            targets=targets,
            reason=plan.reason or "; ".join(op.reason for op in plan.operations if op.reason),
            summary=said.render("en"),
            summary_text=said.to_json(),
            created_at=now_iso(),
        )
        self.store.add_change(run.vault, change)
        return change

    async def _write_journal_note(self, engine: VaultEngine, run: RunRecord) -> None:
        run.summary = run.counts.summary()
        changes = self.store.changes(run.id)
        lines = [
            f"Consolidation run {run.id} of this memory ({run.mode}, started by {run.trigger}).",
            "",
            f"- [summary] {run.summary}",
            f"- [model] {run.model or 'unknown'}",
            "",
            "## Changes",
            "",
        ]
        for change in changes:
            reason = f" — {change.reason}" if change.reason else ""
            lines.append(f"{change.index + 1}. {change.summary}{reason}")
        lines.append("")
        lines.append(
            "Undo a change or the whole run in the dashboard (Memories › Tidying up) or "
            f"with `palaia consolidate {run.vault} --undo {run.id}`."
        )
        try:
            await engine.write_note(
                f"{JOURNAL_FOLDER}/{run.id}.md",
                body="\n".join(lines) + "\n",
                title=f"Consolidation {run.id}",
                frontmatter={"type": "meta", "consolidation_run": run.id},
                attribution=attribution(run.id),
                summary=f"consolidation journal {run.id}",
            )
        except VaultError:
            logger.exception("consolidation: could not write the journal note of %s", run.id)

    # ------------------------------------------------------------------ undo

    async def undo_run(self, run_id: str) -> RunRecord:
        run = self.run_record(run_id)
        engine = await self._engine_for(run.vault)
        await self._undo(engine, run, list(reversed(run.changes)))
        return self.run_record(run_id)

    async def undo_change(self, run_id: str, index: int) -> RunRecord:
        run = self.run_record(run_id)
        change = next((c for c in run.changes if c.index == index), None)
        if change is None:
            raise UnknownRun(_T.later("no_change", run=run_id, number=index + 1))
        if not change.undoable:
            raise UndoRefused(_T.later("proposal_not_undoable"))
        engine = await self._engine_for(run.vault)
        await self._undo(engine, run, [change])
        return self.run_record(run_id)

    async def _undo(self, engine: VaultEngine, run: RunRecord, changes: list[ChangeRecord]) -> None:
        if self.is_running(run.vault):
            raise UndoRefused(_T.later("undo_while_running"))
        if not await _run_of_this_memory(engine, run):
            # A memory of the same name created after this run is another
            # memory: its notes are never "restored" from this journal.
            raise UndoRefused(_T.later("undo_other_memory", vault=run.vault, run=run.id))
        await engine.refresh()
        await PlanApplier(engine, self.store).undo(changes)
        undone = [c for c in changes if c.undoable and not c.undone]
        if undone:
            with contextlib.suppress(VaultError):
                note_path = f"{JOURNAL_FOLDER}/{run.id}.md"
                note = await engine.read_note(note_path)
                added = "\n".join(f"- [undone] change {c.index + 1} ({now_iso()})" for c in undone)
                await engine.edit_note(
                    note_path,
                    body=f"{note.body.rstrip()}\n{added}\n",
                    expected_checksum=note.checksum,
                    attribution=attribution(run.id),
                    summary=f"consolidation journal {run.id}: undo",
                )
        # Undone notes changed: the next run looks at them again.
        self._emit(
            "consolidation.run.finished",
            {**_event(run), "undone": [c.index for c in undone]},
        )

    # ------------------------------------------------------------- triggers

    def import_answered(self, vault: str, answer: str | None) -> bool:
        """An import into ``vault`` ended with ``answer``: when a run of the
        memory is waiting for that import, the answer is handed to it, to
        decide before it judges anything (``True``). Synchronous, so it is
        in place before the waiting run can notice the import ended."""
        if answer not in ("off", "suggest", "auto") or vault not in self._waiting:
            return False
        self._import_answers[vault] = answer  # type: ignore[assignment]
        return True

    async def after_import(
        self, vault: str, answer: str | None, *, memory_id: str | None = None
    ) -> RunRecord | None:
        """An import into ``vault`` finished: run if its answer (or, with no
        answer, the memory's ``after_import`` setting) says so.

        ``memory_id`` binds the answer to the memory the import went into:
        a memory of the same name created since never gets it."""
        if memory_id is not None:
            try:
                current_id = await (await self._engine_for(vault)).identity()
            except LookupError:
                return None
            if current_id != memory_id:
                logger.info(
                    "consolidation after import of %r dropped: the memory was created anew", vault
                )
                return None
        if self.import_answered(vault, answer):
            return None
        settings = self.store.settings(vault)
        if answer is not None:
            mode = answer if answer in ("suggest", "auto") else None
        else:
            mode = settings.mode if settings.after_import and settings.runs else None
        if mode is None:
            return None
        if self.is_running(vault):
            # A run is already judging: the answer waits for it, and runs
            # after it with the mode it names.
            self.store.set_state(vault, AFTER_IMPORT_STATE, answer or "")
            return None
        try:
            return await self.start(vault, "import", mode=mode, memory_id=memory_id)
        except ConsolidationRefused as exc:
            logger.info("consolidation after import of %r not started: %s", vault, exc)
            return None
        except LookupError:
            return None

    def start_schedule(self) -> None:
        """The hub starts: runs a stopped hub left ``running`` are over, and
        the schedule (with the requests ``palaia`` commands leave) begins.
        Only the hub calls this: a command's own service never marks the
        hub's runs."""
        if self._schedule_task is None:
            interrupted = self.store.mark_interrupted_runs(_T.later("run_server_stopped"))
            if interrupted:
                logger.info("consolidation: %d run(s) were interrupted by a restart", interrupted)
            self._schedule_task = asyncio.create_task(self._schedule_loop())

    async def aclose(self) -> None:
        if self._schedule_task is not None:
            self._schedule_task.cancel()
            with contextlib.suppress(asyncio.CancelledError):
                await self._schedule_task
            self._schedule_task = None
        for task in list(self._running.values()):
            if not task.done():
                task.cancel()
                with contextlib.suppress(asyncio.CancelledError, Exception):
                    await task

    async def recover_interrupted(self) -> list[str]:
        """Roll back operations a stop interrupted half-way (their journal
        entry is still pending). Returns what could not be rolled back."""
        problems: list[str] = []
        for vault, change in self.store.pending_changes():
            try:
                engine = await self._engine_for(vault)
            except LookupError:
                continue
            run = self.store.run(change.run_id, with_changes=False)
            if run is not None and not await _run_of_this_memory(engine, run):
                # The memory was created anew: its notes are not the ones
                # this change wrote, and are never rolled back.
                continue
            try:
                await PlanApplier(engine, self.store).recover(change)
                logger.info(
                    "consolidation: rolled back interrupted change %d of %s",
                    change.index + 1,
                    change.run_id,
                )
            except (UndoRefused, VaultError) as exc:
                problem = (
                    f"Change {change.index + 1} of consolidation run {change.run_id} was "
                    f"interrupted and could not be rolled back: {exc}"
                )
                problems.append(problem)
                logger.warning("consolidation: %s", problem)
                self._emit(
                    "doctor.finding",
                    {
                        "vault": vault,
                        "code": "consolidation-interrupted",
                        "severity": "warning",
                        "detail": problem,
                        "message": problem,  # its name in release candidates
                    },
                )
        return problems

    async def _schedule_loop(self) -> None:
        try:
            await self.recover_interrupted()
        except Exception:  # noqa: BLE001 - recovery must not stop the schedule
            logger.exception("consolidation: recovering interrupted changes failed")
        while True:
            try:
                await self.tick()
            except asyncio.CancelledError:
                raise
            except Exception:  # noqa: BLE001 - the loop must survive one bad tick
                logger.exception("consolidation: schedule tick failed")
            if self.on_tick is not None:
                try:
                    await self.on_tick()
                except Exception:  # noqa: BLE001 - see above
                    logger.exception("the clean-up of old imports failed")
            await asyncio.sleep(SCHEDULE_TICK_SECONDS)

    def zone_changed(self) -> None:
        """The hub's time zone is another one now: a time that already passed
        there today counts as done, so no memory is tidied up at once."""
        now = self._clock()
        for vault in list(self._vault_names()):
            settings = self.store.settings(vault)
            if not settings.runs or settings.schedule.kind == "off":
                continue
            slot = due_slot(settings, now)
            if slot is not None:
                self.store.set_state(vault, "last_slot", slot)

    async def tick(self) -> list[RunRecord]:
        """Start every scheduled run that is due (once per slot), and the
        runs an import outside the hub asked for (``palaia import``)."""
        started: list[RunRecord] = []
        now = self._clock()
        for vault in list(self._vault_names()):
            if self.is_running(vault):
                requested = self.store.get_state(vault, AFTER_IMPORT_STATE)
                if requested and self.import_answered(vault, requested):
                    self.store.set_state(vault, AFTER_IMPORT_STATE, None)
                continue
            requested = self.store.get_state(vault, AFTER_IMPORT_STATE)
            if requested is not None:
                self.store.set_state(vault, AFTER_IMPORT_STATE, None)
                run = await self.after_import(vault, requested or None)
                if run is not None:
                    started.append(run)
                continue
            if self.store.get_state(vault, RUN_REQUEST_STATE) is not None:
                self.store.set_state(vault, RUN_REQUEST_STATE, None)
                try:
                    started.append(await self.start(vault, "manual"))
                except (ConsolidationRefused, LookupError) as exc:
                    logger.info("consolidation: requested run of %r not started: %s", vault, exc)
                continue
            settings = self.store.settings(vault)
            if not settings.runs or settings.schedule.kind == "off":
                continue
            slot = due_slot(settings, now)
            if slot is None or self.store.get_state(vault, "last_slot") == slot:
                continue
            if self.is_running(vault):
                continue
            self.store.set_state(vault, "last_slot", slot)
            try:
                started.append(await self.start(vault, "schedule"))
            except (ConsolidationRefused, LookupError) as exc:
                logger.info("consolidation: scheduled run of %r not started: %s", vault, exc)
        return started

    # ---------------------------------------------------------------- events

    def _emit(self, event: str, data: dict[str, Any]) -> None:
        if self._publish is None:
            return
        try:
            self._publish(event, data)
        except Exception:  # noqa: BLE001 - an event never fails a run
            logger.exception("consolidation event publish failed")


def local_time(instant: datetime, timezone: tzinfo | None = None) -> datetime:
    """``instant`` in ``timezone``, or — with ``None`` — in the hub's local
    time zone with the offset its rules give for that very moment, so a
    daylight saving change moves no schedule."""
    return instant.astimezone(timezone) if timezone is not None else instant.astimezone()


def due_slot(settings: ConsolidationSettings, now: datetime) -> str | None:
    """The schedule slot ``now`` is in, once its time has come (else ``None``).

    Daily: today's ``HH:MM``; weekly: this week's day at ``HH:MM``. The slot
    string is remembered, so each slot runs once, also after a restart.
    """
    hour, minute = (int(part) for part in settings.schedule.time.split(":"))
    if settings.schedule.kind == "daily":
        moment = now.replace(hour=hour, minute=minute, second=0, microsecond=0)
        return f"d{moment.date().isoformat()}" if now >= moment else None
    if settings.schedule.kind == "weekly":
        weekday = settings.schedule.weekday or 0
        start = now - timedelta(days=now.weekday())
        moment = (start + timedelta(days=weekday)).replace(
            hour=hour, minute=minute, second=0, microsecond=0
        )
        return f"w{moment.date().isoformat()}" if now >= moment else None
    return None


async def _run_of_this_memory(engine: VaultEngine, run: RunRecord) -> bool:
    """``run`` worked on this memory, not on an earlier one of its name.

    A run records the memory's identity. One recorded by rc18 has none
    (issue #1179): its journal belongs to this memory only if this memory's
    history holds a commit of that run, which a memory created anew under
    the same name never has — however alike its copied notes are."""
    if run.memory_id is not None:
        return await engine.identity() == run.memory_id
    return await engine.session_in_history(run.id)


def _event(run: RunRecord) -> dict[str, Any]:
    return {
        "vault": run.vault,
        "run": run.id,
        "trigger": run.trigger,
        "mode": run.mode,
        "state": run.state,
        "summary": run.counts.summary(),
        "error": run.error,
    }


def _session_detail(session: SessionResult) -> str:
    from ..curator.runner import session_detail

    return session_detail(session.stderr) or f"exit {session.exit_code}"


def _switched_to(mode: str) -> Text:
    return _T.later("run_switched", mode=_T.later(f"setting_{mode}"))


def _left_group(group: CandidateGroup, *, reason: str = "", rejected: bool = False) -> LeftGroup:
    return LeftGroup(notes=list(group.notes), reason=reason.strip(), rejected=rejected)


def _refs(op: Any) -> list[str]:
    refs = [getattr(op, name) for name in ("source", "target", "replaced_by") if hasattr(op, name)]
    return [ref for ref in refs if isinstance(ref, str)]


def _folders(engine: VaultEngine) -> list[str]:
    counts: dict[str, int] = {}
    for path, entry in engine.catalog.items():
        if entry.meta or is_reserved(path) or "/" not in path:
            continue
        folder = path.rsplit("/", 1)[0]
        counts[folder] = counts.get(folder, 0) + 1
    return sorted(counts)[:200]


async def _read_group(engine: VaultEngine, group: CandidateGroup) -> list[Note] | None:
    notes: list[Note] = []
    for member in group.notes:
        try:
            note = await engine.read_note(member.permalink)
        except VaultError:
            return None
        if note.checksum != member.checksum:
            return None
        notes.append(note)
    return notes


def _simulation_inputs(
    engine: VaultEngine, notes: Sequence[Note]
) -> tuple[dict[str, SimNote], list[tuple[str, str]]]:
    sim = {
        (note.permalink or note.path): SimNote(
            permalink=note.permalink or note.path,
            path=note.path,
            title=note.title,
            aliases=list(note.aliases),
            frontmatter=dict(note.frontmatter),
            body=note.body,
        )
        for note in notes
    }
    group_paths = {note.path for note in notes}
    others: list[tuple[str, str]] = []
    for path, entry in engine.catalog.items():
        if path in group_paths or entry.permalink is None:
            continue
        stem = path[:-3] if path.endswith(".md") else path
        for name in (entry.permalink, entry.title, stem, *entry.aliases):
            others.append((name, entry.permalink))
    return sim, others


async def _origins(engine: VaultEngine, notes: Sequence[Note]) -> tuple[set[str], set[str]]:
    """Group notes a person changed last, and those whose last change
    cannot be read.

    Only a commit palaia wrote itself (it carries ``Palaia-Operation``) and
    did not record as a person's edit counts as a machine's. Any other last
    commit — ``Origin: human``, or a person's plain ``git commit`` in a
    synced vault — is a person's."""
    human: set[str] = set()
    unknown: set[str] = set()
    for note in notes:
        key = note.permalink or note.path
        try:
            history = await engine.history(key, limit=1)
        except VaultError:
            unknown.add(key)
            continue
        if not history:
            unknown.add(key)
            continue
        trailers = history[0].trailers
        if "operation" not in trailers or trailers.get("origin", "").lower() == "human":
            human.add(key)
    return human, unknown


def _catalog_names(engine: VaultEngine) -> list[CatalogName]:
    return [
        CatalogName(path, entry.permalink, entry.title, tuple(entry.aliases))
        for path, entry in engine.catalog.items()
        if entry.permalink is not None
    ]


async def _link_inputs(engine: VaultEngine) -> tuple[list[str], list[CatalogName]]:
    """Every link target written in the memory, and its notes' names."""
    links: set[str] = set()
    for path in list(engine.catalog):
        try:
            note = await engine.read_note(path)
        except VaultError:
            continue
        links.update(link.target for link in iter_links(note.body) if link.target)
    return sorted(links), _catalog_names(engine)


__all__ = [
    "AFTER_IMPORT_STATE",
    "JOURNAL_FOLDER",
    "RUN_REQUEST_STATE",
    "ConsolidationRefused",
    "ConsolidationService",
    "ConsolidationUnanswered",
    "UnknownRun",
    "due_slot",
    "local_time",
    "refused_message",
    "unanswered_message",
]
