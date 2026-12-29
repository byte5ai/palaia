/**
 * Memories › Import (issue 739, 782): another tool's export, into one of
 * palaia's memories, as an import job of the hub.
 *
 * Choose the memory and the tool (or let palaia recognise it), pick the
 * export (a zip, or one export file such as an Evernote .enex). Check
 * uploads it in chunks to the hub (`/api/vaults/{key}/import/jobs`, then
 * `PUT /api/import/jobs/{id}/upload`) and starts the hub's preview; the
 * screen polls the job. Import starts the apply, which the hub runs on its
 * own: closing the browser stops nothing, and the job's progress and report
 * are here again when the page is opened later (the newest job of the
 * memory is shown). An upload cut off half-way continues from where it
 * stands when the same file is chosen again: same name, size and
 * modification date, and the same bytes as far as the hub holds them
 * (issues 921, 957); a file checked again reuses its complete upload
 * (issue 923). An open job of this page's own that another file replaces
 * is cancelled once the new one is created, so its staged copy does not
 * stay on the hub (issue 904); a job another browser window or an MCP
 * client opened, or a tab this one was duplicated from, is never cancelled
 * that way, only with its own button (issues 1049, 1091), which the format
 * choice and a failed check show as well. The end is also reported in the notification center.
 *
 * A tool palaia can read directly (issue 1301) offers that first, with the
 * file as the second way: `ImportLive` connects and signs in, then the job
 * reads the service during its preview.
 *
 * The page speaks the browser's language (issue 704) and is its own page
 * rather than a tab, so the English Memories tabs never sit above German.
 */
import { type ReactNode, useEffect, useMemo, useRef, useState } from "react";

import {
  Button,
  Callout,
  Card,
  CardBody,
  CardHeader,
  Disclosure,
  ErrorState,
  Field,
  Input,
  LinkButton,
  LoadingState,
  PageHeader,
  Table,
} from "../components";
import type {
  ConsolidationAnswer,
  ImportJob,
  ImportReport,
  ImportSources,
  VaultSummary,
  LiveFrom,
} from "../lib/api/client";
import { ApiError, api } from "../lib/api/client";
import { crc32 } from "../lib/crc32";
import { describeApiError } from "../lib/errors";
import { type Locale, useLocale, useMessages } from "../lib/i18n";
import { ModeChoice } from "./consolidation/ConsolidationChoice";
import { ImportLive, ImportService } from "./ImportLive";
import { importMessages } from "./ImportMemories.messages";
import "./memories.css";

const AUTO = "auto";
const MIB = 1024 * 1024;
/** How often the screen asks the hub how a running job stands. */
export const POLL_MS = 1000;

/** "16 MB" / "2.5 MB" ("2,5 MB" in German); "1.5 GB" from a gigabyte on. */
function size(bytes: number, locale: Locale): string {
  const gib = bytes >= 1024 * MIB;
  const value = new Intl.NumberFormat(locale, { maximumFractionDigits: 1 }).format(
    bytes / (gib ? 1024 * MIB : MIB),
  );
  return `${value} ${gib ? "GB" : "MB"}`;
}

/** Lines a report shows of each list; a large import's report is counted,
 * not listed whole. */
const SHOWN_ROWS = 500;

const RUNNING: ImportJob["state"][] = ["previewing", "queued", "running"];

type ReportKind = "preview" | "apply";

interface LoadedReport {
  id: string;
  kind: ReportKind;
  report: ImportReport;
}

interface TidyState {
  vault: string;
  /** The memory's setting: `unset` when nobody answered yet; `null` when
   * unknown (a hub without consolidation). */
  standing: "unset" | ConsolidationAnswer | null;
  /** The answer for this import; `null` until given. */
  tidy: ConsolidationAnswer | null;
  /** Whether the hub has the question at all. */
  asked: boolean;
}

interface Choices {
  vaults: VaultSummary[];
  sources: ImportSources;
}

export function ImportMemories() {
  const t = useMessages(importMessages);
  const locale = useLocale();
  const [choices, setChoices] = useState<Choices | null>(null);
  const [loadError, setLoadError] = useState<string | null>(null);
  const [attempt, setAttempt] = useState(0);
  const [vault, setVault] = useState("");
  const [source, setSource] = useState(AUTO);
  const [file, setFile] = useState<File | null>(null);
  const [fileKey, setFileKey] = useState(0);
  /** For a tool palaia can read directly: that way, or its export file. */
  const [way, setWay] = useState<"live" | "file">("live");
  const [current, setJob] = useState<ImportJob | null>(null);
  const [loaded, setLoaded] = useState<LoadedReport | null>(null);
  const [uploaded, setUploaded] = useState<number | null>(null);
  const [busy, setBusy] = useState(false);
  /** SPEC-702: the question "after this import" for one memory. */
  const [tidyState, setTidyState] = useState<TidyState | null>(null);
  const [problem, setProblem] = useState<string | null>(null);
  /** Why the last status request failed; the screen asks again (issue 924). */
  const [pollProblem, setPollProblem] = useState<string | null>(null);
  const [pollRetry, setPollRetry] = useState(0);
  /** A check under way: a second click waits for it (issue 923). */
  const checking = useRef(false);
  /** The open job a new choice put aside: reused when the same file is
   * checked again, else cancelled when another one replaces it. */
  const aside = useRef<ImportJob | null>(null);

  useEffect(() => {
    let cancelled = false;
    (async () => {
      try {
        const [vaults, sources] = await Promise.all([api.listVaults(), api.importSources()]);
        if (cancelled) return;
        const writable = vaults.filter((v) => v.writable);
        setChoices({ vaults: writable, sources });
        setVault((current) => current || writable[0]?.key || "");
      } catch (err) {
        if (!cancelled) setLoadError(describeApiError(err, locale));
      }
    })();
    return () => {
      cancelled = true;
    };
  }, [attempt, locale]);

  // The memory's newest job: an import started earlier — also in a browser
  // closed since — is shown with its progress or its result (issue 782).
  useEffect(() => {
    if (!vault) return;
    let cancelled = false;
    (async () => {
      try {
        const jobs = await api.importJobs(vault);
        const latest = jobs.find((j) => j.state !== "cancelled") ?? null;
        if (!cancelled) setJob(latest);
      } catch {
        // No jobs to show: the screen starts empty.
      }
    })();
    return () => {
      cancelled = true;
    };
  }, [vault]);

  // The question "after this import" starts at the memory's own setting;
  // an unanswered memory (and a failed read) starts with nothing chosen.
  useEffect(() => {
    if (!vault) return;
    let cancelled = false;
    api
      .getConsolidation(vault)
      .then((answer) => {
        if (cancelled) return;
        const mode = answer.settings.mode;
        setTidyState({ vault, standing: mode, tidy: mode === "unset" ? null : mode, asked: true });
      })
      .catch((err: unknown) => {
        // A hub that does not know consolidation has no question to ask;
        // any other failure still asks, so nothing is answered for the person.
        if (!cancelled && err instanceof ApiError && err.status === 404) {
          setTidyState({ vault, standing: null, tidy: null, asked: false });
        }
      });
    return () => {
      cancelled = true;
    };
  }, [vault]);
  const { tidy, standing, asked } =
    tidyState?.vault === vault ? tidyState : { tidy: null, standing: null, asked: true };

  // The job shown is the chosen memory's; its report is the one loaded for
  // its present state (the apply's once done, else the last preview's).
  const job = current && current.vault === vault ? current : null;
  const reportKind: ReportKind | null = !job
    ? null
    : job.state === "done"
      ? "apply"
      : job.preview_counts !== null
        ? "preview"
        : null;
  const report =
    loaded && job && loaded.id === job.id && loaded.kind === reportKind ? loaded.report : null;

  /** Whether a live import still reads its service. */
  const fetching = job?.transport === "live" && job.state === "previewing" && !job.staged;

  // Follow a running job until it rests; then fetch its report.
  useEffect(() => {
    if (!job) return;
    let cancelled = false;
    if (!RUNNING.includes(job.state)) {
      if (!reportKind) return;
      (async () => {
        try {
          const fetched = await api.importJobReport(job.id, reportKind);
          if (!cancelled) setLoaded({ id: job.id, kind: reportKind, report: fetched });
        } catch {
          // The counts on the job still show what happened.
        }
      })();
      return () => {
        cancelled = true;
      };
    }
    const timer = window.setTimeout(async () => {
      try {
        const next = await api.importJob(job.id);
        if (!cancelled) {
          setPollProblem(null);
          setJob(next);
        }
      } catch (err) {
        // Said, and asked again at the next interval: one failed request
        // never freezes the progress (issue 924).
        if (!cancelled) {
          setPollProblem(describeApiError(err, locale));
          setPollRetry((n) => n + 1);
        }
      }
    }, POLL_MS);
    return () => {
      cancelled = true;
      window.clearTimeout(timer);
    };
  }, [job, reportKind, locale, pollRetry]);

  const labels = useMemo(
    () => new Map(choices?.sources.sources.map((s) => [s.name, s.label]) ?? []),
    [choices],
  );

  /** A new choice starts a new import: the shown job steps aside, unless it
   * still runs or its upload was cut off (the same file continues it). */
  function changed() {
    setJob((current) => {
      if (current && (RUNNING.includes(current.state) || uploadCut(current))) return current;
      if (current?.state === "open") aside.current = current;
      return null;
    });
    setProblem(null);
  }

  /** Send `chosen` from where the job's upload stands, chunk by chunk. */
  async function upload(current: ImportJob, chosen: File, chunk: number): Promise<ImportJob> {
    let latest = current;
    while (latest.upload_received < latest.upload_size) {
      const offset = latest.upload_received;
      setUploaded(offset);
      try {
        latest = await api.uploadImportChunk(
          latest.id,
          offset,
          chosen.slice(offset, Math.min(offset + chunk, latest.upload_size)),
        );
      } catch (err) {
        const stands = conflictJob(err);
        if (!stands) throw err;
        latest = stands; // the hub says where the upload stands: go on from there
      }
    }
    setUploaded(null);
    return latest;
  }

  async function check() {
    if (!file || !vault || !choices || checking.current) return;
    setProblem(null);
    if (file.size > choices.sources.max_upload_bytes) {
      setProblem(t.tooBig(size(file.size, locale), size(choices.sources.max_upload_bytes, locale)));
      return;
    }
    checking.current = true;
    setBusy(true);
    try {
      // The same file chosen again continues its upload, or reuses it when
      // it is complete. Another file gets a new job; only once that exists
      // is an open job this page created itself cancelled. One another
      // window or client opened stays (#1049).
      const earlier = job ?? (aside.current?.vault === vault ? aside.current : null);
      aside.current = null;
      let current: ImportJob;
      if (earlier && (await continues(earlier, file, source))) {
        current = earlier;
      } else {
        current = await api.createImportJob(vault, {
          source,
          filename: file.name,
          size: file.size,
          last_modified: file.lastModified,
        });
        remember(current);
        if (earlier?.state === "open" && own(earlier)) void discard(earlier);
      }
      setJob(current);
      current = await upload(current, file, choices.sources.chunk_bytes);
      setJob(await api.previewImportJob(current.id, source === current.source ? undefined : source));
    } catch (err) {
      setProblem(describeApiError(err, locale));
    } finally {
      checking.current = false;
      setBusy(false);
      setUploaded(null);
    }
  }

  /** Read a service directly and preview what it holds. */
  async function checkLive(from: LiveFrom) {
    if (!vault || checking.current) return;
    checking.current = true;
    setProblem(null);
    setBusy(true);
    try {
      const earlier = job ?? (aside.current?.vault === vault ? aside.current : null);
      aside.current = null;
      const created = await api.createLiveImportJob(vault, { source, ...from });
      remember(created);
      if (earlier?.state === "open" && own(earlier)) void discard(earlier);
      setJob(created);
      setJob(await api.previewImportJob(created.id));
    } catch (err) {
      setProblem(describeApiError(err, locale));
    } finally {
      checking.current = false;
      setBusy(false);
    }
  }

  /** Read the service again after a fetch that did not finish. */
  async function readAgain() {
    if (!job) return;
    setBusy(true);
    setProblem(null);
    try {
      setJob(await api.previewImportJob(job.id));
    } catch (err) {
      setProblem(describeApiError(err, locale));
    } finally {
      setBusy(false);
    }
  }

  async function pick(name: string) {
    if (!job) return;
    setSource(name);
    setBusy(true);
    try {
      setJob(await api.previewImportJob(job.id, name));
    } catch (err) {
      setProblem(describeApiError(err, locale));
    } finally {
      setBusy(false);
    }
  }

  async function start() {
    if (!job) return;
    setBusy(true);
    setProblem(null);
    try {
      // A continued import keeps the answer its job already holds.
      const answer = job.state === "failed" ? (job.consolidation ?? tidy) : tidy;
      setJob(await api.startImportJob(job.id, asked && answer ? answer : undefined));
    } catch (err) {
      setProblem(describeApiError(err, locale));
    } finally {
      setBusy(false);
    }
  }

  /** Cancel the job shown, on the user's word: an open one, also one another
   * window or client opened, or one still reading its service (issue 1306). */
  async function cancelShown() {
    if (!job || !(job.state === "open" || fetching)) return;
    setBusy(true);
    setProblem(null);
    try {
      await api.cancelImportJob(job.id);
      if (aside.current?.id === job.id) aside.current = null;
      setJob(null);
    } catch (err) {
      setProblem(describeApiError(err, locale));
    } finally {
      setBusy(false);
    }
  }

  function startOver() {
    setFile(null);
    setFileKey((n) => n + 1);
    setJob(null);
    setProblem(null);
  }

  const header = (
    <PageHeader title={t.title} description={t.description} back={{ to: "/memories", label: t.back }} />
  );

  if (!choices) {
    return (
      <div className="stack">
        {header}
        {loadError ? (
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
        )}
      </div>
    );
  }

  if (choices.vaults.length === 0) {
    return (
      <div className="stack">
        {header}
        <Callout tone="info" title={t.noMemoryTitle}>
          {t.noMemoryText}
        </Callout>
      </div>
    );
  }

  const running = job !== null && RUNNING.includes(job.state);
  const halfUploaded = job !== null && uploadCut(job);
  const previewed = job !== null && job.state === "open" && job.preview_counts !== null;
  const live = choices.sources.sources.find((s) => s.name === source && s.live);
  const direct = live !== undefined && way === "live";
  /** A live job whose service was not read to the end: a failed connection,
   * or a restart of the hub meanwhile. */
  const unread = job?.transport === "live" && job.state === "open" && !job.staged && !busy;
  const cancelButton =
    job !== null && (job.state === "open" || fetching) ? (
      <Button disabled={busy} onClick={() => void cancelShown()}>
        {t.cancelImport}
      </Button>
    ) : null;
  const otherOpen = job !== null && job.state === "open" && !own(job) && !busy;
  const cutOwn = halfUploaded && !busy && job !== null && own(job);
  // The format choice and a failed check offer the way out too (issue
  // 1091), unless the notice above them already does.
  const cancelAtProblem = (otherOpen && !previewed) || cutOwn || fetching ? null : cancelButton;

  return (
    <div className="stack">
      {header}
      <Card>
        <CardBody className="stack stack--4">
          <Field label={t.memoryLabel} hint={t.memoryHint}>
            <select
              className="input input--short"
              value={vault}
              disabled={busy}
              onChange={(event) => {
                setVault(event.target.value);
                changed();
              }}
            >
              {choices.vaults.map((v) => (
                <option key={v.key} value={v.key}>
                  {v.key}
                </option>
              ))}
            </select>
          </Field>
          <Field label={t.sourceLabel} hint={t.sourceHint}>
            <select
              className="input input--short"
              value={source}
              disabled={busy}
              onChange={(event) => {
                setSource(event.target.value);
                changed();
              }}
            >
              <option value={AUTO}>{t.sourceAuto}</option>
              {choices.sources.sources.map((s) => (
                <option key={s.name} value={s.name}>
                  {s.label}
                </option>
              ))}
            </select>
          </Field>
          {live ? (
            <Field label={t.wayLabel} hint={direct ? t.wayLiveHint(live.label) : undefined}>
              <select
                className="input input--short"
                value={way}
                disabled={busy}
                onChange={(event) => {
                  setWay(event.target.value === "file" ? "file" : "live");
                  changed();
                }}
              >
                <option value="live">{t.wayLive}</option>
                <option value="file">{t.wayFile}</option>
              </select>
            </Field>
          ) : null}
          {direct && live.live_kind === "api" ? (
            <ImportService
              key={live.name}
              label={live.label}
              address={live.address ?? ""}
              exampleUrl={live.example_url ?? ""}
              keyRequired={live.key_required ?? false}
              disabled={busy || running}
              checking={busy || job?.state === "previewing"}
              onReady={(address, key) => void checkLive({ address, access_key: key })}
            />
          ) : direct ? (
            <ImportLive
              key={live.name}
              source={live.name}
              label={live.label}
              exampleUrl={live.example_url ?? ""}
              disabled={busy || running}
              checking={busy || job?.state === "previewing"}
              onReady={(server) => void checkLive({ server })}
            />
          ) : (
            <>
          <Field label={t.fileLabel} hint={t.fileHint(size(choices.sources.max_upload_bytes, locale))}>
            <Input
              key={fileKey}
              type="file"
              disabled={busy}
              onChange={(event) => {
                setFile(event.target.files?.[0] ?? null);
                changed();
              }}
            />
          </Field>
          <div className="row">
            <Button
              variant={previewed ? "secondary" : "primary"}
              disabled={!file || busy || running}
              onClick={() => void check()}
            >
              {uploaded !== null && file
                ? t.uploading(size(uploaded, locale), size(file.size, locale))
                : busy || job?.state === "previewing"
                  ? t.checking
                  : t.check}
            </Button>
          </div>
            </>
          )}
        </CardBody>
      </Card>

      {fetching ? (
        <Callout
          tone="info"
          role="status"
          title={t.fetchingTitle(job.origin)}
          actions={cancelButton}
        >
          {job.total > 0 ? t.fetchingProgress(job.done, job.total) : t.fetchingList}
        </Callout>
      ) : null}
      {unread && job ? (
        <Callout
          tone={job.error ? "error" : "info"}
          role={job.error ? "alert" : "status"}
          title={t.unreadTitle(job.origin)}
          actions={
            <>
              <Button onClick={() => void readAgain()}>{t.readAgain}</Button>
              {cancelButton}
            </>
          }
        >
          {job.error ?? t.unreadText}
        </Callout>
      ) : null}
      {otherOpen && !unread ? (
        <Callout tone="info" title={t.otherOpenTitle} actions={previewed ? null : cancelButton}>
          {t.otherOpenText(job.upload_name || job.origin)}
        </Callout>
      ) : null}
      {halfUploaded && !busy && job ? (
        <Callout tone="info" title={t.uploadCutTitle} actions={cutOwn ? cancelButton : null}>
          {t.uploadCutText(job.upload_name, size(job.upload_received, locale), size(job.upload_size, locale))}
        </Callout>
      ) : null}
      {job?.candidates && job.state === "open" ? (
        <Callout tone="warn" title={t.ambiguousTitle} role="alert" actions={cancelAtProblem}>
          <div className="stack stack--2">
            <span>{t.ambiguousText(job.candidates.map((c) => c.label).join(" / "))}</span>
            <div className="row">
              {job.candidates.map((c) => (
                <Button key={c.name} disabled={busy} onClick={() => void pick(c.name)}>
                  {c.label}
                </Button>
              ))}
            </div>
          </div>
        </Callout>
      ) : job?.error && job.state !== "failed" && !unread ? (
        <Callout tone="error" title={t.errorTitle} role="alert" actions={cancelAtProblem}>
          {job.error}
        </Callout>
      ) : null}
      {problem ? (
        <Callout tone="error" title={t.errorTitle} role="alert">
          {problem}
        </Callout>
      ) : null}
      {pollProblem && running ? (
        <Callout tone="warn" title={t.pollProblemTitle} role="status">
          {t.pollProblemText(pollProblem)}
        </Callout>
      ) : null}

      {job && (job.state === "queued" || job.state === "running") ? (
        <Callout tone="info" role="status" title={t.runningTitle(job.vault)}>
          {job.total > 0 ? t.importingProgress(job.done, job.total) : t.importing} {t.runningText}
        </Callout>
      ) : null}

      {job?.state === "failed" ? (
        <Callout
          tone="error"
          role="alert"
          title={t.failedTitle}
          actions={
            <Button variant="primary" disabled={busy} onClick={() => void start()}>
              {t.continueButton}
            </Button>
          }
        >
          {t.failedText(job.error ?? "")}
        </Callout>
      ) : null}

      {previewed && job && report ? (
        <ReportCard
          report={report}
          sourceLabel={labels.get(report.source) ?? report.source}
          actions={
            report.created > 0 ? (
              <div className="stack stack--4 grow">
                {asked ? (
                  <div className="stack stack--2">
                    <h2 className="t-strong">{t.tidyQuestion}</h2>
                    <ModeChoice
                      label={t.tidyQuestion}
                      value={tidy}
                      disabled={busy}
                      onChange={(answer) => setTidyState({ vault, standing, tidy: answer, asked })}
                    />
                    {standing === "unset" ? <p className="t-sm t-muted">{t.tidyStanding}</p> : null}
                  </div>
                ) : null}
                <div className="row">
                  <Button
                    variant="primary"
                    disabled={busy || (asked && tidy === null)}
                    onClick={() => void start()}
                  >
                    {t.importButton(report.created)}
                  </Button>
                  {cancelButton}
                  {asked && tidy === null ? <span className="t-sm t-muted">{t.tidyRequired}</span> : null}
                </div>
              </div>
            ) : (
              <>
                <p className="t-muted">{t.nothingNew}</p>
                {cancelButton}
              </>
            )
          }
        />
      ) : null}

      {job?.state === "done" && job.counts ? (
        <>
          <Callout
            tone="ok"
            role="status"
            title={t.doneTitle(job.counts.created, job.vault)}
            actions={
              <>
                <LinkButton to="/memories">{t.openMemory}</LinkButton>
                <Button onClick={startOver}>{t.importMore}</Button>
              </>
            }
          >
            {t.doneText}
          </Callout>
          {report ? (
            <ReportCard
              report={report}
              sourceLabel={labels.get(report.source) ?? report.source}
              actions={null}
            />
          ) : null}
        </>
      ) : null}
    </div>
  );
}

/** Whether `chosen` continues `job`: an open job that was never started,
 * for the same file (name, size, modification date), whose received bytes
 * are the file's (issues 921, 957), and that can take `source`. */
async function continues(job: ImportJob, chosen: File, source: string): Promise<boolean> {
  if (
    job.state !== "open" ||
    job.upload_name !== chosen.name ||
    job.upload_size !== chosen.size ||
    job.upload_last_modified !== chosen.lastModified ||
    (job.source !== source && job.staged && !job.staged_all)
  ) {
    return false;
  }
  if (job.upload_received === 0) return true;
  const held = await api.importJobUpload(job.id);
  let covered = 0;
  for (const chunk of held.chunks) {
    if (chunk.offset !== covered) return false;
    const bytes = await chosen.slice(chunk.offset, chunk.offset + chunk.length).arrayBuffer();
    if (crc32(new Uint8Array(bytes)) !== chunk.crc32) return false;
    covered += chunk.length;
  }
  return covered === held.received;
}

/** Where this tab keeps the ids of the import jobs it created: only those
 * are cancelled when another file replaces them (#1049). A tab's session
 * storage survives a reload, and no other browser or client shares it; a
 * duplicated tab starts with a copy of it, which `forgetCopiedJobs` drops
 * (#1091). */
const OWN_JOBS = "palaia.import.ownJobs";
const OWN_JOBS_KEPT = 50;
/** Holds the id of the page load open in this tab; taken away when the tab
 * leaves the page (also for a reload). */
const PAGE_OPEN = "palaia.import.pageOpen";
const PAGE_LOAD = Math.random().toString(36).slice(2) + Date.now().toString(36);

if (typeof window !== "undefined") {
  window.addEventListener("pagehide", () => {
    try {
      window.sessionStorage.removeItem(PAGE_OPEN);
    } catch {
      // Nothing to take away without storage.
    }
  });
}

/** A session storage that names another page load as open was copied from
 * a tab still open, by duplicating it (issue 1091). The jobs it lists are
 * that tab's: this one forgets them, so it cancels them only on the user's
 * word. A tab the browser restored after a crash forgets them as well —
 * the safe side. */
function forgetCopiedJobs(): void {
  try {
    const open = window.sessionStorage.getItem(PAGE_OPEN);
    if (open === PAGE_LOAD) return;
    if (open !== null) window.sessionStorage.removeItem(OWN_JOBS);
    window.sessionStorage.setItem(PAGE_OPEN, PAGE_LOAD);
  } catch {
    // Without storage no job counts as this tab's: none is cancelled for it.
  }
}

function ownJobs(): string[] {
  forgetCopiedJobs();
  try {
    const raw: unknown = JSON.parse(window.sessionStorage.getItem(OWN_JOBS) ?? "[]");
    return Array.isArray(raw) ? raw.filter((id): id is string => typeof id === "string") : [];
  } catch {
    return [];
  }
}

/** Whether this tab created `job`. */
function own(job: ImportJob): boolean {
  return ownJobs().includes(job.id);
}

/** Record that this tab created `job`. */
function remember(job: ImportJob): void {
  try {
    const ids = [...ownJobs().filter((id) => id !== job.id), job.id].slice(-OWN_JOBS_KEPT);
    window.sessionStorage.setItem(OWN_JOBS, JSON.stringify(ids));
  } catch {
    // Without storage no job counts as this tab's: none is cancelled for it.
  }
}

/** Cancel an open job the screen replaced; its staged copy goes with it. A
 * job the hub no longer lets go (a preview still running) stays listed. */
async function discard(job: ImportJob): Promise<void> {
  try {
    await api.cancelImportJob(job.id);
  } catch {
    // Nothing more to do here: the hub keeps it, the next visit shows it.
  }
}

/** An upload the browser stopped sending half-way. */
function uploadCut(job: ImportJob): boolean {
  if (job.transport !== "upload") return false;
  return job.state === "open" && !job.staged && job.upload_received < job.upload_size;
}

/** The job a 409 to an upload chunk carries, if it carries one. */
function conflictJob(err: unknown): ImportJob | null {
  if (!(err instanceof ApiError) || err.status !== 409) return null;
  const body = err.body as { job?: ImportJob } | undefined;
  return body?.job ?? null;
}

interface NotImportedRow {
  id: string;
  file: string;
  reason: string;
}

function ReportCard({
  report,
  sourceLabel,
  actions,
}: {
  report: ImportReport;
  sourceLabel: string;
  actions: ReactNode | null;
}) {
  const t = useMessages(importMessages);
  const created = report.items.filter((item) => item.outcome === "created");
  const notes = created.filter((item) => item.destination === "note").length;
  const captures = created.length - notes;
  // Files the source could not read, then items that could not be written.
  const rows: NotImportedRow[] = [
    ...report.skipped.map((skip, index) => ({
      id: `s${index}`,
      file: skip.source_path,
      reason: skip.reason,
    })),
    ...report.items
      .filter((item) => item.outcome === "skipped")
      .map((item, index) => ({ id: `i${index}`, file: item.source_path, reason: item.detail })),
  ];
  return (
    <Card>
      <CardHeader
        title={report.dry_run ? t.previewTitle : t.reportTitle}
        description={
          t.summary(report.vault ?? "", sourceLabel) + (report.detected ? t.recognised : "")
        }
      />
      <CardBody className="stack stack--4">
        <dl className="facts">
          <Fact label={t.newNotes} value={notes} />
          <Fact label={t.newCaptures} value={captures} />
          <Fact label={t.alreadyImported} value={report.already_imported} />
          <Fact label={t.notImported} value={rows.length} />
        </dl>
        {captures > 0 ? <p className="t-sm t-muted">{t.capturesHint}</p> : null}
        {rows.length > 0 ? (
          <div className="stack stack--2">
            <h2 className="t-strong">{t.skippedTitle}</h2>
            <Table
              caption={t.skippedTitle}
              rows={rows.slice(0, SHOWN_ROWS)}
              columns={[
                {
                  key: "file",
                  header: t.fileColumn,
                  render: (row) => <span className="t-mono">{row.file}</span>,
                },
                { key: "reason", header: t.reasonColumn, render: (row) => row.reason },
              ]}
            />
            {rows.length > SHOWN_ROWS ? (
              <p className="t-sm t-muted">{t.moreRows(rows.length - SHOWN_ROWS)}</p>
            ) : null}
          </div>
        ) : null}
        {created.length > 0 ? (
          <Disclosure summary={t.createdList}>
            <ul className="stack stack--1">
              {created.slice(0, SHOWN_ROWS).map((item) => (
                <li key={item.permalink} className="t-mono t-sm">
                  {item.permalink}
                </li>
              ))}
            </ul>
            {created.length > SHOWN_ROWS ? (
              <p className="t-sm t-muted">{t.moreRows(created.length - SHOWN_ROWS)}</p>
            ) : null}
          </Disclosure>
        ) : null}
        {actions ? <div className="row">{actions}</div> : null}
      </CardBody>
    </Card>
  );
}

function Fact({ label, value }: { label: string; value: number }) {
  return (
    <div className="stack stack--1">
      <dt className="t-over">{label}</dt>
      <dd className="t-title-2 t-num">{value}</dd>
    </div>
  );
}
