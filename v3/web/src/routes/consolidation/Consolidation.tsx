/**
 * Memories › Tidying up (SPEC-702 "Settings", "The journal and undo",
 * deliverable 5): whether and when a memory is tidied up, "Run now", and the
 * journal of the runs with undo per change and per run.
 *
 * Settings and journal come from `/api/vaults/{key}/consolidation[/runs]`
 * and `/api/consolidation/runs/{id}`. While a run is going the screen asks
 * again every few seconds (`POLL_MS`), like the import screen follows a job.
 * An undo the hub refuses because a later change is in the way (409) shows
 * the hub's own sentence, which names that change; nothing changed then.
 *
 * It speaks the browser's language (issue 704) inside the Memories tabs,
 * which are still English.
 */
import { useEffect, useMemo, useState } from "react";
import { Link, useSearchParams } from "react-router-dom";

import {
  Button,
  Callout,
  Card,
  CardBody,
  CardHeader,
  EmptyState,
  ErrorState,
  Field,
  InlineEmpty,
  LinkButton,
  LoadingState,
  CountInput,
  StatusPill,
  useToast,
} from "../../components";
import type { StatusTone } from "../../components/StatusPill";
import type {
  ConsolidationAnswer,
  ConsolidationChange,
  ConsolidationOp,
  ConsolidationRun,
  ConsolidationSettings,
  ConsolidationStatus,
  VaultSummary,
} from "../../lib/api/client";
import { api } from "../../lib/api/client";
import { describeApiError } from "../../lib/errors";
import { exactTime, shortDateTime } from "../../lib/format";
import { browserLocale, useLocale, useMessages } from "../../lib/i18n";
import { notePath } from "../../lib/palette";
import { LocaleProvider } from "../../lib/LocaleProvider";
import { TOOL_LABELS } from "../../lib/tidyUp";
import { ReviewIcon } from "../../shell/icons";
import { useAiTools } from "../settings/useAiTools";
import { consolidationMessages } from "./Consolidation.messages";
import { ModeChoice, WhenFields } from "./ConsolidationChoice";
import "./consolidation.css";

/** How often the screen asks again while a run is going. */
export const POLL_MS = 3000;
const MAX_CHANGES = 500;

/** The settings being edited: `mode` is `null` until the person answers
 * (a memory starts "unset", and a save may not set that). */
type Draft = Omit<ConsolidationSettings, "mode"> & {
  mode: ConsolidationAnswer | null;
};

function toDraft(settings: ConsolidationSettings): Draft {
  return { ...settings, mode: settings.mode === "unset" ? null : settings.mode };
}

export function Consolidation() {
  const [locale] = useState(() => browserLocale());
  return (
    <LocaleProvider locale={locale}>
      <ConsolidationScreen />
    </LocaleProvider>
  );
}

function ConsolidationScreen() {
  const t = useMessages(consolidationMessages);
  const locale = useLocale();
  const [vaults, setVaults] = useState<VaultSummary[] | null>(null);
  // Issue 1221: the Overview's "when to tidy up" note links to one memory.
  const [params] = useSearchParams();
  const asked = params.get("memory");
  const [vault, setVault] = useState("");
  const [error, setError] = useState<string | null>(null);
  const [attempt, setAttempt] = useState(0);

  useEffect(() => {
    let cancelled = false;
    api
      .listVaults()
      .then((list) => {
        if (cancelled) return;
        const writable = list.filter((v) => v.writable);
        setVaults(writable);
        setVault(
          (current) =>
            current || writable.find((v) => v.key === asked)?.key || writable[0]?.key || "",
        );
      })
      .catch((err: unknown) => {
        if (!cancelled) setError(describeApiError(err, locale));
      });
    return () => {
      cancelled = true;
    };
  }, [attempt, locale, asked]);

  if (vaults === null) {
    return error ? (
      <ErrorState
        title={t.loadErrorTitle}
        details={error}
        onRetry={() => {
          setError(null);
          setAttempt((n) => n + 1);
        }}
      >
        {t.loadErrorText}
      </ErrorState>
    ) : (
      <LoadingState label={t.loading} />
    );
  }
  if (vaults.length === 0) {
    return (
      <EmptyState mark={<ReviewIcon className="icon icon--xl" />} title={t.noMemoryTitle}>
        {t.noMemoryText}
      </EmptyState>
    );
  }
  return (
    <div className="stack">
      <Field label={t.memoryLabel}>
        <select
          className="input input--short"
          value={vault}
          onChange={(event) => setVault(event.target.value)}
        >
          {vaults.map((v) => (
            <option key={v.key} value={v.key}>
              {v.key}
            </option>
          ))}
        </select>
      </Field>
      <MemoryPanel key={vault} vault={vault} />
    </div>
  );
}

function MemoryPanel({ vault }: { vault: string }) {
  const t = useMessages(consolidationMessages);
  const locale = useLocale();
  const toast = useToast();
  const [status, setStatus] = useState<ConsolidationStatus | null>(null);
  const [runs, setRuns] = useState<ConsolidationRun[] | null>(null);
  const [draft, setDraft] = useState<Draft | null>(null);
  const [loadError, setLoadError] = useState<string | null>(null);
  const [attempt, setAttempt] = useState(0);
  const [saving, setSaving] = useState(false);
  const [saveError, setSaveError] = useState<string | null>(null);
  const [starting, setStarting] = useState(false);
  const { view: aiTools } = useAiTools();
  const [runError, setRunError] = useState<string | null>(null);
  /** Counts the polls, so an open run's changes are asked for again too. */
  const [tick, setTick] = useState(0);

  useEffect(() => {
    let cancelled = false;
    Promise.all([api.getConsolidation(vault), api.listConsolidationRuns(vault)])
      .then(([nextStatus, nextRuns]) => {
        if (cancelled) return;
        setStatus(nextStatus);
        setRuns(nextRuns);
        setDraft(toDraft(nextStatus.settings));
      })
      .catch((err: unknown) => {
        if (!cancelled) setLoadError(describeApiError(err, locale));
      });
    return () => {
      cancelled = true;
    };
  }, [vault, attempt, locale]);

  const going = status?.running === true || runs?.some((run) => run.state === "running") === true;
  useEffect(() => {
    if (!going) return;
    let cancelled = false;
    const timer = window.setTimeout(async () => {
      try {
        const [nextStatus, nextRuns] = await Promise.all([
          api.getConsolidation(vault),
          api.listConsolidationRuns(vault),
        ]);
        if (cancelled) return;
        setStatus(nextStatus);
        setRuns(nextRuns);
      } catch {
        // Asked again at the next interval; one lost answer changes nothing.
      } finally {
        if (!cancelled) setTick((n) => n + 1);
      }
    }, POLL_MS);
    return () => {
      cancelled = true;
      window.clearTimeout(timer);
    };
  }, [going, tick, vault]);

  const dirty = useMemo(
    () =>
      status !== null &&
      draft !== null &&
      JSON.stringify(draft) !== JSON.stringify(toDraft(status.settings)),
    [status, draft],
  );

  if (!status || !runs || !draft) {
    return loadError ? (
      <ErrorState
        title={t.loadErrorTitle}
        details={loadError}
        onRetry={() => {
          setLoadError(null);
          setAttempt((n) => n + 1);
        }}
      >
        {t.loadErrorText}
      </ErrorState>
    ) : (
      <LoadingState label={t.loading} />
    );
  }

  const changesValid =
    Number.isInteger(draft.max_changes_per_run) &&
    draft.max_changes_per_run >= 1 &&
    draft.max_changes_per_run <= MAX_CHANGES;
  const canSave = dirty && draft.mode !== null && changesValid && !saving;

  async function save() {
    if (!draft || draft.mode === null) return;
    setSaving(true);
    setSaveError(null);
    try {
      const next = await api.putConsolidation(vault, { ...draft, mode: draft.mode });
      setStatus(next);
      setDraft(toDraft(next.settings));
      toast.show(t.saved);
    } catch (err) {
      setSaveError(describeApiError(err, locale));
    } finally {
      setSaving(false);
    }
  }

  async function runNow() {
    setStarting(true);
    setRunError(null);
    try {
      const run = await api.runConsolidation(vault);
      setRuns((list) => [run, ...(list ?? []).filter((other) => other.id !== run.id)]);
      setStatus((current) => (current ? { ...current, running: true } : current));
    } catch (err) {
      setRunError(describeApiError(err, locale));
      // A 409 may mean a run is already going: show what the hub says now.
      void api
        .getConsolidation(vault)
        .then(setStatus)
        .catch(() => undefined);
    } finally {
      setStarting(false);
    }
  }

  function replaceRun(run: ConsolidationRun) {
    setRuns((list) => list?.map((other) => (other.id === run.id ? { ...run, changes: [] } : other)) ?? list);
  }

  // The hub lists every AI tool it knows. Offered are only those this install
  // can use, as under Settings › Model, plus the one that is saved. Without an
  // answer about the tools nothing is known, so nothing is left out.
  const saved = status.settings.runner ?? null;
  const usable = (value: string) =>
    aiTools === null ||
    (aiTools?.available === true &&
      aiTools.tools.some((row) => row.tool === value && row.state === "signed_in"));
  const runnerOptions = status.runner_options.filter(
    ({ value }) => value === null || value === saved || !(value in TOOL_LABELS) || usable(value),
  );

  const savedMode = status.settings.mode;
  const runBlock = status.running || starting
    ? t.runDisabledRunning
    : savedMode === "off" || savedMode === "unset"
      ? t.runDisabledOff
      : dirty
        ? t.runDisabledUnsaved
        : null;

  return (
    <div className="stack">
      {status.paused ? (
        <Callout tone="warn" title={t.pausedTitle} role="status">
          {status.paused}
        </Callout>
      ) : null}
      {!status.model_active ? (
        <Callout
          tone="info"
          title={t.noModelTitle}
          actions={
            <LinkButton size="sm" variant="primary" to="/tidy-up">
              {t.noModelSetUp}
            </LinkButton>
          }
        >
          {t.noModelText}
        </Callout>
      ) : null}

      <Card>
        <CardHeader title={t.settingsTitle} description={t.settingsDescription(vault)} />
        <CardBody className="stack stack--4">
          <ModeChoice
            label={t.question}
            value={draft.mode}
            onChange={(mode) => setDraft({ ...draft, mode })}
          />
          {draft.mode === null ? <p className="t-sm t-muted">{t.notAnsweredYet}</p> : null}
          {draft.mode !== null && draft.mode !== "off" ? (
            <WhenFields
              afterImport={draft.after_import}
              schedule={draft.schedule}
              onChange={(when) => setDraft({ ...draft, ...when })}
            />
          ) : null}
          <label className="checkrow">
            <input
              type="checkbox"
              checked={draft.include_human_notes}
              onChange={(event) => setDraft({ ...draft, include_human_notes: event.target.checked })}
            />
            <span className="stack stack--1">
              <span>{t.humanNotes}</span>
              <span className="t-sm t-muted">{t.humanNotesHint}</span>
            </span>
          </label>
          <CountInput
            min={1}
            max={MAX_CHANGES}
            label={t.maxChangesLabel}
            hint={t.maxChangesHint}
            value={draft.max_changes_per_run}
            onValue={(next) => setDraft({ ...draft, max_changes_per_run: next })}
          />
          <Field label={t.runnerLabel} hint={t.runnerHint}>
            <select
              className="input consolidation-runner"
              value={draft.runner ?? ""}
              onChange={(event) => setDraft({ ...draft, runner: event.target.value || null })}
            >
              {runnerOptions.map((option) => (
                <option key={option.value ?? ""} value={option.value ?? ""}>
                  {option.label}
                </option>
              ))}
            </select>
          </Field>
          <p className="t-sm t-muted">{t.modelLine(status.model_label)}</p>
          {saveError ? (
            <Callout tone="error" title={t.saveFailed} role="alert">
              {saveError}
            </Callout>
          ) : null}
          <div className="row">
            <Button variant="primary" disabled={!canSave} loading={saving} onClick={() => void save()}>
              {saving ? t.saving : t.save}
            </Button>
            {draft.mode === null ? <span className="t-sm t-muted">{t.chooseFirst}</span> : null}
          </div>
        </CardBody>
      </Card>

      <Card>
        <CardHeader title={t.runTitle} description={t.runDescription} />
        <CardBody className="stack stack--3">
          <div className="row">
            <Button
              variant="secondary"
              disabled={runBlock !== null}
              loading={starting}
              onClick={() => void runNow()}
            >
              {t.runNow}
            </Button>
            {runBlock ? (
              <span className="t-sm t-muted" role="status">
                {runBlock}
              </span>
            ) : null}
          </div>
          {runError ? (
            <Callout tone="error" title={t.runFailed} role="alert">
              {runError}
            </Callout>
          ) : null}
        </CardBody>
      </Card>

      <Card>
        <CardHeader title={t.journalTitle} description={t.journalDescription} />
        <CardBody className="stack stack--3">
          {runs.length === 0 ? (
            <InlineEmpty>{t.journalEmpty}</InlineEmpty>
          ) : (
            <ul className="consolidation-runs">
              {runs.map((run) => (
                <RunRow key={run.id} run={run} tick={tick} onChanged={replaceRun} />
              ))}
            </ul>
          )}
        </CardBody>
      </Card>
    </div>
  );
}

const STATE_TONE: Record<ConsolidationRun["state"], StatusTone> = {
  running: "info",
  finished: "ok",
  failed: "error",
  stopped: "neutral",
};

/** What a run did, said from its counts: how far it is while it goes on,
 * afterwards what came of it and how much waits for the next run. */
function RunResult({ run }: { run: ConsolidationRun }) {
  const t = useMessages(consolidationMessages);
  const { counts } = run;
  if (run.state === "running") {
    return run.found > 0 ? <p role="status">{t.progress(run.judged, run.found)}</p> : null;
  }
  const done = (
    [
      [counts.proposals, t.countProposals],
      [counts.merged, t.countMerged],
      [counts.moved, t.countMoved],
      [counts.retitled, t.countRetitled],
      [counts.superseded, t.countSuperseded],
      [counts.appended, t.countAppended],
      [counts.rewritten, t.countRewritten],
    ] as const
  ).flatMap(([count, say]) => (count > 0 ? [say(count)] : []));
  const kept = (
    [
      [counts.left, t.countLeft],
      [counts.rejected, t.countRejected],
    ] as const
  ).flatMap(([count, say]) => (count > 0 ? [say(count)] : []));
  if (done.length === 0 && kept.length === 0 && run.found === 0) {
    return run.error ? null : <p>{t.nothingFound}</p>;
  }
  // Nothing was judged: "no changes needed" would be a claim nobody checked.
  const none = kept.length === 0 ? null : run.mode === "auto" ? t.changesNone : t.suggestionsNone;
  const waiting = run.found - run.judged;
  return (
    <div className="stack stack--1">
      {done.length > 0 || none ? <p className="t-strong">{done.join(", ") || none}</p> : null}
      <p className="t-sm t-muted">
        {[
          run.judged > 0 ? t.judged(run.judged) : null,
          kept.length > 0 ? `${kept.join(", ")}.` : null,
          waiting > 0 ? t.waiting(waiting) : null,
        ]
          .filter(Boolean)
          .join(" ")}
      </p>
    </div>
  );
}

/** How many of the groups a run left are shown before "Show all". */
const LEFT_SHOWN = 10;

function LeftGroups({ run }: { run: ConsolidationRun }) {
  const t = useMessages(consolidationMessages);
  const [all, setAll] = useState(false);
  const shown = all ? run.left : run.left.slice(0, LEFT_SHOWN);
  return (
    <div className="stack stack--2">
      <h4 className="t-strong">{t.leftTitle}</h4>
      <ul className="consolidation-changes">
        {shown.map((group, index) => (
          <li key={index} className="consolidation-change">
            <span className="consolidation-left__notes">
              {group.notes.map((note) => (
                <Link key={note.permalink} to={notePath(run.vault, note.permalink)}>
                  {note.title}
                </Link>
              ))}
            </span>
            <p className="t-sm t-muted">
              {group.rejected ? t.leftRejected : group.reason || t.leftNoReason}
            </p>
          </li>
        ))}
      </ul>
      {shown.length < run.left.length ? (
        <div className="row">
          <Button size="sm" variant="plain" onClick={() => setAll(true)}>
            {t.showAllLeft(run.left.length)}
          </Button>
        </div>
      ) : null}
    </div>
  );
}

function RunRow({
  run,
  tick,
  onChanged,
}: {
  run: ConsolidationRun;
  tick: number;
  onChanged: (run: ConsolidationRun) => void;
}) {
  const t = useMessages(consolidationMessages);
  const locale = useLocale();
  const [open, setOpen] = useState(false);
  const [detail, setDetail] = useState<ConsolidationRun | null>(null);
  const [detailError, setDetailError] = useState<string | null>(null);
  const [busy, setBusy] = useState<"run" | number | null>(null);
  const [undoError, setUndoError] = useState<string | null>(null);

  const poll = run.state === "running" ? tick : 0;
  // An open run's changes: loaded on opening, and asked for again when the
  // run's state moved or while it is still going.
  useEffect(() => {
    if (!open) return;
    let cancelled = false;
    api
      .getConsolidationRun(run.id)
      .then((loaded) => {
        if (cancelled) return;
        setDetail(loaded);
        setDetailError(null);
      })
      .catch((err: unknown) => {
        if (!cancelled) setDetailError(describeApiError(err, locale));
      });
    return () => {
      cancelled = true;
    };
  }, [open, run.id, run.state, run.finished_at, run.judged, poll, locale]);

  const stateNames: Record<ConsolidationRun["state"], string> = {
    running: t.stateRunning,
    finished: t.stateFinished,
    failed: t.stateFailed,
    stopped: t.stateStopped,
  };
  const triggerNames: Record<ConsolidationRun["trigger"], string> = {
    manual: t.triggerManual,
    schedule: t.triggerSchedule,
    import: t.triggerImport,
  };
  const opNames: Record<ConsolidationOp, string> = {
    merge: t.opMerge,
    move: t.opMove,
    retitle: t.opRetitle,
    append: t.opAppend,
    replace_body: t.opReplaceBody,
    retire: t.opRetire,
    proposal: t.opProposal,
  };

  async function undo(what: "run" | number) {
    setBusy(what);
    setUndoError(null);
    try {
      const next =
        what === "run"
          ? await api.undoConsolidationRun(run.id)
          : await api.undoConsolidationChange(run.id, what);
      setDetail(next);
      onChanged(next);
    } catch (err) {
      setUndoError(describeApiError(err, locale));
    } finally {
      setBusy(null);
    }
  }

  const undoable = (change: ConsolidationChange) => !change.undone && change.op !== "proposal";
  const canUndoRun = detail !== null && run.state !== "running" && detail.changes.some(undoable);

  return (
    <li className="consolidation-run">
      <div className="row row--wrap">
        <StatusPill tone={STATE_TONE[run.state]}>{stateNames[run.state]}</StatusPill>
        <span className="t-strong" title={exactTime(run.started_at)}>
          {shortDateTime(run.started_at)}
        </span>
        <span className="t-sm t-muted">
          {triggerNames[run.trigger]} · {run.mode === "auto" ? t.modeAuto : t.modeSuggest} ·{" "}
          {t.modelOf(run.model)}
        </span>
      </div>
      <RunResult run={run} />
      {run.error ? (
        <p className={run.state === "failed" ? "t-sm consolidation-run__error" : "t-sm"}>
          {run.state === "failed" ? t.runFailedWith(run.error) : run.error}
        </p>
      ) : null}
      <div className="row">
        <Button size="sm" variant="plain" aria-expanded={open} onClick={() => setOpen(!open)}>
          {open ? t.hideChanges : t.showChanges}
        </Button>
      </div>
      {open ? (
        <div className="stack stack--3">
          {detailError ? (
            <Callout tone="error" title={t.changesLoadFailed} role="alert">
              {detailError}
            </Callout>
          ) : null}
          {!detail && !detailError ? <LoadingState label={t.loadingChanges} lines={2} /> : null}
          {undoError ? (
            <Callout tone="warn" title={t.undoFailedTitle} role="alert">
              {undoError}
            </Callout>
          ) : null}
          {detail && detail.changes.length === 0 && detail.left.length === 0 ? <p className="t-muted">{t.noChanges}</p> : null}
          {detail && detail.changes.length > 0 ? (
            <ul className="consolidation-changes">
              {detail.changes.map((change) => (
                <li key={change.index} className="consolidation-change">
                  <div className="row row--wrap">
                    <StatusPill tone={change.undone ? "neutral" : "info"} dot={false}>
                      {opNames[change.op]}
                    </StatusPill>
                    <span className="grow">{change.summary}</span>
                    {change.undone ? (
                      <StatusPill
                        tone="neutral"
                        title={change.undone_at ? exactTime(change.undone_at) : undefined}
                      >
                        {change.undone_at ? t.undoneAt(shortDateTime(change.undone_at)) : t.undone}
                      </StatusPill>
                    ) : undoable(change) ? (
                      <Button
                        size="sm"
                        disabled={busy !== null}
                        loading={busy === change.index}
                        onClick={() => void undo(change.index)}
                      >
                        {t.undoChange}
                      </Button>
                    ) : (
                      <span className="t-sm t-muted">{t.proposalNote}</span>
                    )}
                  </div>
                  {change.reason ? (
                    <p className="t-sm t-muted">
                      {t.reasonLabel}: {change.reason}
                    </p>
                  ) : null}
                  {change.targets.length > 0 ? (
                    <p className="t-mono t-sm t-muted consolidation-change__targets">
                      {change.targets.join(", ")}
                    </p>
                  ) : null}
                </li>
              ))}
            </ul>
          ) : null}
          {detail && detail.left.length > 0 ? <LeftGroups run={detail} /> : null}
          {canUndoRun ? (
            <div className="row">
              <Button disabled={busy !== null} loading={busy === "run"} onClick={() => void undo("run")}>
                {t.undoRun}
              </Button>
            </div>
          ) : null}
        </div>
      ) : null}
    </li>
  );
}
