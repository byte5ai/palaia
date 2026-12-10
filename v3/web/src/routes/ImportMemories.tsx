/**
 * Memories › Import (issue 739): a zip of another tool's memory, into one of
 * palaia's memories.
 *
 * Choose the memory and the tool (or let palaia recognise it), pick the zip,
 * Check: the hub's preview (`POST /api/vaults/{key}/import/preview`) says
 * what would be created, what was imported before, and every file it cannot
 * take with the reason. Import sends the same zip again for real
 * (`…/import/apply`), and the button counts along as the hub writes. Changing
 * the memory, the tool or the file drops the preview, and the answer of a
 * check still on its way for the old choice (issue 765); Import sends the
 * memory, zip and choices its preview checked, so what is imported is always
 * what was checked. The import is the hub's import core, the same as
 * `palaia import` and the agents' import tools.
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
  ImportAmbiguity,
  ImportChoice,
  ImportReport,
  ImportSources,
  VaultSummary,
} from "../lib/api/client";
import { ApiError, api, ImportInterruptedError } from "../lib/api/client";
import { describeApiError } from "../lib/errors";
import { browserLocale, type Locale, useLocale, useMessages } from "../lib/i18n";
import { LocaleProvider } from "../lib/LocaleProvider";
import { importMessages } from "./ImportMemories.messages";
import "./memories.css";

const AUTO = "auto";
const MIB = 1024 * 1024;

/** "16 MB" / "2.5 MB" ("2,5 MB" in German). */
function megabytes(bytes: number, locale: Locale): string {
  const value = new Intl.NumberFormat(locale, { maximumFractionDigits: 1 }).format(bytes / MIB);
  return `${value} MB`;
}

function ambiguityOf(err: unknown): ImportAmbiguity["candidates"] | null {
  if (!(err instanceof ApiError) || err.status !== 409) return null;
  const body = err.body as Partial<ImportAmbiguity> | undefined;
  return Array.isArray(body?.candidates) ? body.candidates : null;
}

export function ImportMemories() {
  const [locale] = useState(() => browserLocale());
  return (
    <LocaleProvider locale={locale}>
      <ImportScreen />
    </LocaleProvider>
  );
}

interface Choices {
  vaults: VaultSummary[];
  sources: ImportSources;
}

/** What one check looked at: the memory, the zip and the choices sent with it. */
interface Selection {
  vault: string;
  file: File;
  choice: ImportChoice;
}

/** A check's answer, with the selection it checked: Import sends exactly that. */
interface Checked {
  report: ImportReport;
  selection: Selection;
}

function ImportScreen() {
  const t = useMessages(importMessages);
  const locale = useLocale();
  const [choices, setChoices] = useState<Choices | null>(null);
  const [loadError, setLoadError] = useState<string | null>(null);
  const [attempt, setAttempt] = useState(0);
  const [vault, setVault] = useState("");
  const [source, setSource] = useState(AUTO);
  const [file, setFile] = useState<File | null>(null);
  const [fileKey, setFileKey] = useState(0);
  const [busy, setBusy] = useState<"check" | "import" | null>(null);
  const [problem, setProblem] = useState<string | null>(null);
  const [ambiguous, setAmbiguous] = useState<ImportAmbiguity["candidates"] | null>(null);
  const [preview, setPreview] = useState<Checked | null>(null);
  const [done, setDone] = useState<ImportReport | null>(null);
  const [progress, setProgress] = useState<{ done: number; total: number } | null>(null);
  /** Counts the changes of what would be imported: a check answers only if
   * nothing changed while it ran (issue 765). */
  const selectionVersion = useRef(0);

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

  const labels = useMemo(
    () => new Map(choices?.sources.sources.map((s) => [s.name, s.label]) ?? []),
    [choices],
  );

  /** Any change of what would be imported drops the last answer, and the
   * answer of a check still on its way. */
  function changed() {
    selectionVersion.current += 1;
    setPreview(null);
    setDone(null);
    setProblem(null);
  }

  /** What is chosen right now, ready to check. */
  function chosen(): Selection | null {
    return file && vault ? { vault, file, choice: { source, filename: file.name } } : null;
  }

  async function run(dryRun: boolean) {
    // A check looks at what is chosen now; Import sends what its preview checked.
    const selection = dryRun ? chosen() : (preview?.selection ?? null);
    if (!selection || !choices) return;
    const version = selectionVersion.current;
    setProblem(null);
    setAmbiguous(null);
    if (selection.file.size > choices.sources.max_upload_bytes) {
      setProblem(
        t.tooBig(
          megabytes(selection.file.size, locale),
          megabytes(choices.sources.max_upload_bytes, locale),
        ),
      );
      return;
    }
    setBusy(dryRun ? "check" : "import");
    try {
      if (dryRun) {
        const report = await api.importPreview(selection.vault, selection.file, selection.choice);
        // The choice changed while this check ran: its answer is for something
        // no longer chosen, and offering Import on it would import unchecked.
        if (version === selectionVersion.current) setPreview({ report, selection });
      } else {
        setProgress(null);
        const report = await api.importApply(
          selection.vault,
          selection.file,
          selection.choice,
          (done, total) => setProgress({ done, total }),
        );
        setPreview(null);
        setDone(report);
      }
    } catch (err) {
      if (dryRun && version !== selectionVersion.current) return;
      const candidates = ambiguityOf(err);
      if (candidates) setAmbiguous(candidates);
      else if (err instanceof ImportInterruptedError)
        setProblem(err.reason ? t.stoppedHalfWay(err.reason) : t.connectionLost);
      else setProblem(describeApiError(err, locale));
    } finally {
      setBusy(null);
      setProgress(null);
    }
  }

  function startOver() {
    setFile(null);
    setFileKey((n) => n + 1);
    changed();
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

  return (
    <div className="stack">
      {header}
      <Card>
        <CardBody className="stack stack--4">
          <Field label={t.memoryLabel} hint={t.memoryHint}>
            <select
              className="input input--short"
              value={vault}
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
              onChange={(event) => {
                setSource(event.target.value);
                setAmbiguous(null);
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
          <Field
            label={t.fileLabel}
            hint={t.fileHint(megabytes(choices.sources.max_upload_bytes, locale))}
          >
            <Input
              key={fileKey}
              type="file"
              accept=".zip,application/zip"
              onChange={(event) => {
                setFile(event.target.files?.[0] ?? null);
                setAmbiguous(null);
                changed();
              }}
            />
          </Field>
          <div className="row">
            <Button
              variant={preview ? "secondary" : "primary"}
              disabled={!file || busy !== null}
              onClick={() => void run(true)}
            >
              {busy === "check" ? t.checking : t.check}
            </Button>
          </div>
        </CardBody>
      </Card>

      {ambiguous ? (
        <Callout tone="warn" title={t.ambiguousTitle} role="alert">
          {t.ambiguousText(ambiguous.map((c) => c.label).join(" / "))}
        </Callout>
      ) : null}
      {problem ? (
        <Callout tone="error" title={t.errorTitle} role="alert">
          {problem}
        </Callout>
      ) : null}

      {preview ? (
        <ReportCard
          report={preview.report}
          sourceLabel={labels.get(preview.report.source) ?? preview.report.source}
          actions={
            preview.report.created > 0 ? (
              <Button variant="primary" disabled={busy !== null} onClick={() => void run(false)}>
                {busy === "import"
                  ? progress
                    ? t.importingProgress(progress.done, progress.total)
                    : t.importing
                  : t.importButton(preview.report.created)}
              </Button>
            ) : (
              <p className="t-muted">{t.nothingNew}</p>
            )
          }
        />
      ) : null}

      {done ? (
        <Callout
          tone="ok"
          role="status"
          title={t.doneTitle(done.created, done.vault ?? vault)}
          actions={
            <>
              <LinkButton to="/memories">{t.openMemory}</LinkButton>
              <Button onClick={startOver}>{t.importMore}</Button>
            </>
          }
        >
          {t.doneText}
        </Callout>
      ) : null}
    </div>
  );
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
  actions: ReactNode;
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
        title={t.previewTitle}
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
              rows={rows}
              columns={[
                {
                  key: "file",
                  header: t.fileColumn,
                  render: (row) => <span className="t-mono">{row.file}</span>,
                },
                { key: "reason", header: t.reasonColumn, render: (row) => row.reason },
              ]}
            />
          </div>
        ) : null}
        {created.length > 0 ? (
          <Disclosure summary={t.createdList}>
            <ul className="stack stack--1">
              {created.map((item) => (
                <li key={item.permalink} className="t-mono t-sm">
                  {item.permalink}
                </li>
              ))}
            </ul>
          </Disclosure>
        ) : null}
        <div className="row">{actions}</div>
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
