/**
 * Memories › Import (issue 739, 782, 1301): notes from another tool into one
 * of palaia's memories, as an import job of the hub.
 *
 * The page is a sequence of views, one at a time, each with one next step:
 * where the notes come from (`Choose`, `FromTool`), palaia at work
 * (`Working`), what would come in (`Preview`), and the end (`Done`). The
 * address says which one is open: `?tool=` a tool's own page, `?job=` an
 * import, `?new=1` the choice. Without any of them the newest import that is
 * not finished opens, else the choice, so a reload, another browser or the
 * notification about it lead back to where it stands.
 *
 * Everything after the upload runs on the hub: this page only follows the
 * job. An upload cut off half-way continues where it stands when the same
 * file is chosen again: same name, size and modification date, and the same
 * bytes as far as the hub holds them (issues 921, 957). A service whose
 * access ran out while it was read is read on from there (issue 1340). An import begun is
 * given up only on the person's word (issue 1049); until then the choice
 * lists it.
 */
import { useCallback, useEffect, useMemo, useRef, useState } from "react";
import { useSearchParams } from "react-router-dom";

import {
  Button,
  Callout,
  ErrorState,
  LabeledInput,
  LinkButton,
  LoadingState,
  PageHeader,
} from "../components";
import type {
  ConsolidationAnswer,
  ImportJob,
  ImportReport,
  ImportSources,
  LiveFrom,
  VaultSummary,
} from "../lib/api/client";
import { ApiError, api } from "../lib/api/client";
import { describeApiError } from "../lib/errors";
import { shortDateTime } from "../lib/format";
import { type Locale, useLocale, useMessages } from "../lib/i18n";
import { Choose } from "./importing/Choose";
import { FromTool } from "./importing/FromTool";
import { conflictJob, continues, uploadCut } from "./importing/jobs";
import { importMessages } from "./importing/messages";
import { Done, Preview, type Tidy, Trouble } from "./importing/Results";
import { fileSource, type Tool, toolOf, toolsOf } from "./importing/tools";
import { type Work, Working } from "./importing/Working";
import "./importing/import.css";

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

const RUNNING: ImportJob["state"][] = ["previewing", "queued", "running"];
const FINISHED: ImportJob["state"][] = ["done", "cancelled"];

interface Loaded {
  vaults: VaultSummary[];
  sources: ImportSources;
  tools: Tool[];
}

/** The hub is still reading the tool, so stopping leaves nothing behind. */
function reading(job: ImportJob): boolean {
  return job.transport === "live" && job.state === "previewing" && !job.staged;
}

export function ImportMemories() {
  const t = useMessages(importMessages);
  const locale = useLocale();
  const [params, setParams] = useSearchParams();
  const toolId = params.get("tool");
  const jobId = params.get("job");
  const [loaded, setLoaded] = useState<Loaded | null>(null);
  const [loadError, setLoadError] = useState<string | null>(null);
  const [attempt, setAttempt] = useState(0);
  /** Every import the hub knows, of all memories, newest first. */
  const [jobs, setJobs] = useState<ImportJob[]>([]);
  const [uploading, setUploading] = useState<{ job: string; sent: number } | null>(null);
  const [busy, setBusy] = useState(false);
  const [problem, setProblem] = useState<string | null>(null);
  /** Why the last status request failed; the screen asks again (issue 924). */
  const [pollProblem, setPollProblem] = useState<string | null>(null);
  const [pollRetry, setPollRetry] = useState(0);
  const [reports, setReports] = useState<{ key: string; report: ImportReport } | null>(null);
  const [tidyFor, setTidyFor] = useState<{ vault: string; tidy: Tidy | null } | null>(null);
  /** One start at a time: a second click waits for the first (issue 923). */
  const starting = useRef(false);
  /** The key entered for an import whose access key ran out, with its job. */
  const [entered, setEntered] = useState<{ job: string; key: string } | null>(null);
  /** The upload the person gave up. */
  const stopped = useRef<string | null>(null);

  /** Show `job` as the hub gave it back. */
  const put = useCallback((job: ImportJob) => {
    setJobs((list) =>
      list.some((other) => other.id === job.id)
        ? list.map((other) => (other.id === job.id ? job : other))
        : [job, ...list],
    );
  }, []);
  const open = useCallback(
    (to: { job: string } | { new: "1" }, replace = false) => setParams(to, { replace }),
    [setParams],
  );

  // What can be imported, into what, and what was begun before.
  useEffect(() => {
    let cancelled = false;
    (async () => {
      try {
        const [all, sources] = await Promise.all([api.listVaults(), api.importSources()]);
        const vaults = all.filter((vault) => vault.writable);
        const known = await Promise.all(
          // Without its jobs a memory can still be imported into.
          vaults.map((vault) => api.importJobs(vault.key).catch(() => [] as ImportJob[])),
        );
        if (cancelled) return;
        setJobs(known.flat().sort((a, b) => b.created_at.localeCompare(a.created_at)));
        setLoaded({ vaults, sources, tools: toolsOf(sources.sources) });
      } catch (err) {
        if (!cancelled) setLoadError(describeApiError(err, locale));
      }
    })();
    return () => {
      cancelled = true;
    };
  }, [attempt, locale]);

  const unfinished = useMemo(() => jobs.filter((job) => !FINISHED.includes(job.state)), [jobs]);
  // Opened without saying what to show: the import that waits for the person.
  // One an AI app is still sending files for does not.
  const resumed =
    !toolId && !jobId && !params.has("new")
      ? unfinished.find((job) => job.transport !== "session" || job.state !== "open" || job.preview_counts)
      : undefined;
  useEffect(() => {
    if (resumed) open({ job: resumed.id }, true);
  }, [resumed, open]);

  const job = jobId ? (jobs.find((item) => item.id === jobId) ?? null) : null;
  useEffect(() => {
    if (!loaded || !jobId || job) return;
    let cancelled = false;
    api
      .importJob(jobId)
      .then((found) => {
        if (!cancelled) put(found);
      })
      .catch(() => {
        // Gone: an old address, or an import given up elsewhere.
        if (!cancelled) open({ new: "1" }, true);
      });
    return () => {
      cancelled = true;
    };
  }, [loaded, jobId, job, put, open]);
  useEffect(() => {
    if (job?.state === "cancelled") open({ new: "1" }, true);
  }, [job?.state, open]);

  // Follow a running job until it rests.
  const running = job !== null && RUNNING.includes(job.state);
  useEffect(() => {
    if (!job || !running) return;
    let cancelled = false;
    const timer = window.setTimeout(async () => {
      try {
        const next = await api.importJob(job.id);
        if (cancelled) return;
        setPollProblem(null);
        put(next);
      } catch (err) {
        // Said, and asked again at the next interval: one failed request
        // never freezes the progress (issue 924).
        if (cancelled) return;
        setPollProblem(describeApiError(err, locale));
        setPollRetry((n) => n + 1);
      }
    }, POLL_MS);
    return () => {
      cancelled = true;
      window.clearTimeout(timer);
    };
  }, [job, running, locale, pollRetry, put]);

  // The report of the job's present state, once it rests.
  const kind = job?.state === "done" ? "apply" : job?.preview_counts ? "preview" : null;
  const reportKey = job && kind && !running ? `${job.id}:${job.vault}:${kind}` : null;
  const report = reports && reports.key === reportKey ? reports.report : null;
  useEffect(() => {
    if (!job || !kind || !reportKey || report) return;
    let cancelled = false;
    api
      .importJobReport(job.id, kind)
      .then((fetched) => {
        if (!cancelled) setReports({ key: reportKey, report: fetched });
      })
      .catch((err: unknown) => {
        // The end shows its counts without; a preview needs it.
        if (!cancelled && kind === "preview") setProblem(describeApiError(err, locale));
      });
    return () => {
      cancelled = true;
    };
  }, [job, kind, reportKey, report, locale]);

  // "Tidy up afterwards" starts at the memory's own answer. A memory nobody
  // answered for starts at "suggest", which changes nothing without a go, and
  // at "off" while no model is there to suggest anything.
  const vault = job?.vault ?? null;
  useEffect(() => {
    if (!vault) return;
    let cancelled = false;
    api
      .getConsolidation(vault)
      .then(({ settings: { mode }, model_active: model }) => {
        if (cancelled) return;
        const unset = mode === "unset";
        const answer = unset ? (model ? "suggest" : "off") : mode;
        setTidyFor({ vault, tidy: { unset, answer, model } });
      })
      .catch((err: unknown) => {
        // A hub that does not know consolidation has no question to ask; any
        // other failure still asks, so nothing is answered for the person.
        if (cancelled) return;
        const unknown = err instanceof ApiError && err.status === 404;
        setTidyFor({ vault, tidy: unknown ? null : { unset: true, answer: "suggest", model: true } });
      });
    return () => {
      cancelled = true;
    };
  }, [vault]);
  const tidyKnown = tidyFor !== null && tidyFor.vault === vault;
  const tidy = tidyKnown ? tidyFor.tidy : null;

  /** Run one action of the person's; its failure is said on the page. */
  async function act(work: () => Promise<void>) {
    if (starting.current) return;
    starting.current = true;
    setBusy(true);
    setProblem(null);
    try {
      await work();
    } catch (err) {
      setProblem(describeApiError(err, locale));
    } finally {
      starting.current = false;
      setBusy(false);
      setUploading(null);
    }
  }

  /** Send `file` from where the job's upload stands, chunk by chunk; `null`
   * when the person gave it up meanwhile. */
  async function upload(from: ImportJob, file: File, chunk: number): Promise<ImportJob | null> {
    let latest = from;
    while (latest.upload_received < latest.upload_size) {
      if (stopped.current === latest.id) return null;
      const offset = latest.upload_received;
      setUploading({ job: latest.id, sent: offset });
      try {
        latest = await api.uploadImportChunk(
          latest.id,
          offset,
          file.slice(offset, Math.min(offset + chunk, latest.upload_size)),
        );
      } catch (err) {
        const stands = conflictJob(err);
        if (!stands) throw err;
        latest = stands; // the hub says where the upload stands: go on from there
      }
    }
    return latest;
  }

  const fromFile = (file: File, tool: Tool | null) =>
    act(async () => {
      const target = loaded?.vaults[0];
      if (!loaded || !target) return;
      const { max_upload_bytes: max, chunk_bytes: chunk } = loaded.sources;
      if (file.size > max) {
        setProblem(t.tooBig(size(file.size, locale), size(max, locale)));
        return;
      }
      const source = fileSource(tool);
      // The same file chosen again continues its upload, or reuses it when
      // it is complete.
      let current: ImportJob | undefined;
      for (const earlier of unfinished) {
        if (await continues(earlier, file, source)) {
          current = earlier;
          break;
        }
      }
      current ??= await api.createImportJob(target.key, {
        source,
        filename: file.name,
        size: file.size,
        last_modified: file.lastModified,
      });
      put(current);
      setUploading({ job: current.id, sent: current.upload_received });
      open({ job: current.id });
      const sent = await upload(current, file, chunk);
      if (!sent) return;
      put(sent);
      put(
        await api.previewImportJob(sent.id, source === sent.source ? {} : { source }),
      );
    });

  const read = (source: string, from: LiveFrom, into?: string, instead?: ImportJob) =>
    act(async () => {
      const target = into ?? loaded?.vaults[0]?.key;
      if (!target) return;
      // One that was cut off before everything was read goes on, after a new
      // sign-in too (issue 1340).
      const cutOff =
        !instead && "server" in from
          ? unfinished.find(
              (other) =>
                other.transport === "live" &&
                other.state === "open" &&
                !other.staged &&
                other.source === source &&
                other.server === from.server,
            )
          : undefined;
      const created = cutOff ?? (await api.createLiveImportJob(target, { source, ...from }));
      put({ ...created, state: "previewing" });
      open({ job: created.id }, instead !== undefined);
      try {
        put(await api.previewImportJob(created.id));
      } catch (err) {
        put(created);
        throw err;
      }
      if (instead) put(await api.cancelImportJob(instead.id));
    });

  const preview = (of: ImportJob, change: { source?: string; memory?: string } = {}) =>
    act(async () => put(await api.previewImportJob(of.id, change)));

  /** Read a service on, with another access key when one was entered. */
  const readOn = (of: ImportJob) =>
    act(async () => {
      const key = entered?.job === of.id ? entered.key.trim() : "";
      if (key) {
        await api.replaceImportKey(of.id, key);
        setEntered(null);
      }
      put(await api.previewImportJob(of.id, {}));
    });

  const start = (of: ImportJob) =>
    act(async () => {
      // A continued import keeps the answer its job already holds.
      const answer = of.state === "failed" ? (of.consolidation ?? tidy?.answer) : tidy?.answer;
      try {
        put(await api.startImportJob(of.id, answer));
      } catch (err) {
        // Started in another window meanwhile: show that instead.
        const now = await api.importJob(of.id).catch(() => null);
        if (!now || now.state === of.state) throw err;
        put(now);
      }
    });

  const discard = (of: ImportJob) =>
    act(async () => {
      await api.cancelImportJob(of.id);
      setJobs((list) => list.filter((other) => other.id !== of.id));
      if (jobId === of.id) open({ new: "1" }, true);
    });

  /** Stops an upload under way: `act` is busy with it, so it only gets told. */
  async function giveUpUpload(of: ImportJob) {
    stopped.current = of.id;
    try {
      await api.cancelImportJob(of.id);
    } catch {
      // The choice still lists it, with the way to discard it.
    }
    setJobs((list) => list.filter((other) => other.id !== of.id));
    open({ new: "1" }, true);
  }

  const tool = loaded?.tools.find((item) => item.id === toolId) ?? null;
  const atStart = !jobId && !tool;
  const header = (
    <PageHeader
      title={tool ? t.titleFrom(tool.name) : t.title}
      description={atStart ? t.description : undefined}
      back={
        atStart
          ? { to: "/memories", label: t.memories }
          : { to: "/memories/import?new=1", label: t.allTools }
      }
    />
  );

  if (!loaded || resumed || (jobId && !job)) {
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
  if (loaded.vaults.length === 0) {
    return (
      <div className="stack">
        {header}
        <Callout tone="info" title={t.noMemoryTitle}>
          {t.noMemoryText}
        </Callout>
      </div>
    );
  }

  const max = size(loaded.sources.max_upload_bytes, locale);
  return (
    <div className="stack">
      {header}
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
      {job ? (
        jobView(job)
      ) : tool ? (
        <FromTool
          key={tool.id}
          tool={tool}
          maxSize={max}
          busy={busy}
          onFile={(file) => void fromFile(file, tool)}
          onRead={(source, server) => void read(source, { server })}
          onService={(source, address, access_key) => void read(source, { address, access_key })}
        />
      ) : (
        <Choose
          tools={loaded.tools}
          unfinished={unfinished}
          maxSize={max}
          busy={busy}
          onFile={(file) => void fromFile(file, null)}
          onRead={(source, server) => void read(source, { server })}
          onDiscard={(of) => void discard(of)}
        />
      )}
    </div>
  );

  function jobView(of: ImportJob) {
    const { vaults, tools } = loaded!;
    const from = toolOf(tools, of.detected_source ?? of.source);
    const name = from?.name ?? (of.upload_name || of.origin);
    const count = (n: number) => new Intl.NumberFormat(locale).format(n);
    const sending = uploading?.job === of.id ? uploading.sent : null;
    const discardButton = (
      <Button variant="plain" disabled={busy} onClick={() => void discard(of)}>
        {t.discard}
      </Button>
    );

    if (sending !== null || RUNNING.includes(of.state)) {
      const work: Work =
        sending !== null
          ? "upload"
          : of.state === "queued"
            ? "wait"
            : of.state === "running"
              ? "import"
              : reading(of)
                ? "read"
                : "check";
      const [done, total] =
        sending !== null ? [sending, of.upload_size] : work === "wait" ? [0, 0] : [of.done, of.total];
      return (
        <Working
          key={work}
          work={work}
          mark={from?.mark ?? "…"}
          done={done}
          total={total}
          amount={
            sending !== null
              ? t.amount(size(done, locale), size(total, locale))
              : t.amount(count(done), count(total))
          }
          now={work === "read" ? of.reading : undefined}
          busy={busy && sending === null}
          onCancel={
            sending !== null
              ? () => void giveUpUpload(of)
              : reading(of)
                ? () => void discard(of)
                : undefined
          }
        />
      );
    }

    if (of.state === "done") {
      return (
        <Done key={of.id} job={of} report={report} tool={from} onNext={() => open({ new: "1" })} />
      );
    }

    if (of.state === "failed") {
      return (
        <Trouble
          title={t.failedTitle}
          text={t.failedText(of.error ?? "")}
          when={t.lastTried(shortDateTime(of.updated_at, undefined, locale))}
        >
          <Button variant="primary" disabled={busy} onClick={() => void start(of)}>
            {t.goOn}
          </Button>
          {discardButton}
        </Trouble>
      );
    }

    if (uploadCut(of)) {
      return (
        <Trouble
          title={t.cutTitle}
          text={t.cutText(
            of.upload_name,
            size(of.upload_received, locale),
            size(of.upload_size, locale),
          )}
        >
          <LinkButton variant="primary" to="/memories/import?new=1">
            {t.chooseAgain}
          </LinkButton>
          {discardButton}
        </Trouble>
      );
    }

    if (of.candidates) {
      return (
        <Trouble title={t.whichTitle} text={t.whichText}>
          {of.candidates.map((candidate) => (
            <Button
              key={candidate.name}
              disabled={busy}
              onClick={() => void preview(of, { source: candidate.name })}
            >
              {toolOf(tools, candidate.name)?.name ?? candidate.label}
            </Button>
          ))}
          {discardButton}
        </Trouble>
      );
    }

    if (of.error || !of.preview_counts) {
      const live = of.transport === "live";
      const unread = live && !of.staged;
      return (
        <Trouble
          field={
            unread && of.keyed ? (
              <LabeledInput
                label={t.newKeyLabel}
                hint={t.newKeyHint}
                optional
                type="password"
                autoComplete="new-password"
                value={entered?.job === of.id ? entered.key : ""}
                disabled={busy}
                onChange={(event) => setEntered({ job: of.id, key: event.target.value })}
              />
            ) : undefined
          }
          title={unread ? t.notReadTitle(name) : t.notCheckedTitle}
          text={of.error ?? t.interrupted}
          when={t.lastTried(shortDateTime(of.updated_at, undefined, locale))}
        >
          {!live && of.staged_all && of.error ? (
            <select
              className="input input--short"
              aria-label={t.whichTool}
              value=""
              disabled={busy}
              onChange={(event) => void preview(of, { source: event.target.value })}
            >
              <option value="" disabled>
                {t.chooseTool}
              </option>
              {tools.flatMap((item) =>
                item.sources.map((source) => (
                  <option key={source.name} value={source.name}>
                    {item.sources.length > 1 ? source.label : item.name}
                  </option>
                )),
              )}
            </select>
          ) : null}
          <Button
            variant="primary"
            disabled={busy}
            onClick={() => void (unread ? readOn(of) : preview(of))}
          >
            {unread ? t.readAgain : t.tryAgain}
          </Button>
          {discardButton}
        </Trouble>
      );
    }

    if (!report || !tidyKnown) return problem ? null : <LoadingState label={t.loading} />;
    return (
      <Preview
        job={of}
        report={report}
        tool={toolOf(tools, report.source)?.name ?? name}
        vaults={vaults}
        tidy={tidy}
        busy={busy}
        onTidy={(answer: ConsolidationAnswer) =>
          setTidyFor(tidy && vault ? { vault, tidy: { ...tidy, answer } } : tidyFor)
        }
        onMemory={(memory) => void preview(of, { memory })}
        onStart={() => void start(of)}
        onDiscard={() => void discard(of)}
        onReadAgain={
          of.transport === "live" && of.server
            ? () => void read(of.source, { server: of.server! }, of.vault, of)
            : undefined
        }
      />
    );
  }
}
