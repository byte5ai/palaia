/**
 * Import, the two pages with an answer: the preview (what would come in, one
 * question, one button) and the end (it is there, and what next).
 */
import { type ReactNode, useEffect, useState } from "react";
import { Link } from "react-router-dom";

import { Button, Callout, Disclosure, LinkButton, ProgressBar, Segmented } from "../../components";
import type {
  ConsolidationAnswer,
  GatewayUpstream,
  ImportJob,
  ImportReport,
  VaultSummary,
} from "../../lib/api/client";
import { api } from "../../lib/api/client";
import { describeApiError } from "../../lib/errors";
import { useLocale, useMessages } from "../../lib/i18n";
import { ReviewIcon } from "../../shell/icons";
import { disconnect, onlyForImport } from "./connection";
import { importMessages } from "./messages";
import { folders, leftOut } from "./report";
import type { Tool } from "./tools";

/** Names listed under one reason, and new notes listed at all. */
const NAMES_SHOWN = 10;
const NOTES_SHOWN = 500;

/** The question "tidy up afterwards" for one memory (SPEC-702). */
export interface Tidy {
  /** Nobody answered it for this memory yet. */
  unset: boolean;
  answer: ConsolidationAnswer;
  /** Whether a model is there to do it. */
  model: boolean;
}

export function Preview({
  job,
  report,
  tool,
  vaults,
  tidy,
  busy,
  onTidy,
  onMemory,
  onStart,
  onDiscard,
  onReadAgain,
}: {
  job: ImportJob;
  report: ImportReport;
  tool: string;
  vaults: VaultSummary[];
  /** `null` on a hub without the question, or until it is known. */
  tidy: Tidy | null;
  busy: boolean;
  onTidy: (answer: ConsolidationAnswer) => void;
  onMemory: (key: string) => void;
  onStart: () => void;
  onDiscard: () => void;
  /** Only for a tool palaia reads itself. */
  onReadAgain?: () => void;
}) {
  const t = useMessages(importMessages);
  const locale = useLocale();
  const number = (n: number) => new Intl.NumberFormat(locale).format(n);
  const created = report.items.filter((item) => item.outcome === "created");
  const toFile = created.filter((item) => item.destination === "capture").length;
  const { shown, more } = folders(report);
  const most = Math.max(more, ...shown.map((folder) => folder.count));
  const nothing = report.created === 0;
  return (
    <div className="card import-result">
      <div className="import-result__head">
        <div className="import-row__main">
          <h2 className="import-stage__title">
            {nothing ? t.nothingNew : t.newNotes(number(report.created), report.created === 1)}
          </h2>
          <p className="t-muted">{t.fromInto(tool, job.vault)}</p>
        </div>
        {vaults.length > 1 ? (
          <label className="import-memory">
            <span className="t-sm t-muted">{t.memory}</span>
            <select
              className="input input--short"
              value={job.vault}
              disabled={busy}
              onChange={(event) => onMemory(event.target.value)}
            >
              {vaults.map((vault) => (
                <option key={vault.key} value={vault.key}>
                  {vault.key}
                </option>
              ))}
            </select>
          </label>
        ) : null}
      </div>

      {shown.length > 0 ? (
        <ul className="import-folders" aria-label={t.byFolder}>
          {[
            ...shown.map((folder) => ({ name: folder.name ?? t.noFolder, count: folder.count })),
            ...(more > 0 ? [{ name: t.otherFolders, count: more }] : []),
          ].map((folder) => (
            <li key={folder.name}>
              <span className="import-folders__name" title={folder.name}>
                {folder.name}
              </span>
              <ProgressBar flat value={folder.count} total={most} />
              <span className="t-num">{number(folder.count)}</span>
            </li>
          ))}
        </ul>
      ) : null}
      {toFile > 0 ? <p className="t-sm t-muted">{t.toFile(number(toFile), toFile === created.length)}</p> : null}
      {report.already_imported > 0 ? (
        <p className="t-sm t-muted">
          {t.alreadyThere(number(report.already_imported), report.already_imported === 1)}
        </p>
      ) : null}

      {!nothing && tidy ? (
        <div className="import-result__part">
          <h3 className="t-strong">{t.tidyTitle}</h3>
          <Segmented<ConsolidationAnswer>
            ariaLabel={t.tidyTitle}
            value={tidy.answer}
            onChange={onTidy}
            options={[
              { value: "off", label: t.tidyOff },
              { value: "suggest", label: t.tidySuggest },
              { value: "auto", label: t.tidyAuto },
            ]}
          />
          <p className="t-sm t-muted">
            {{ off: t.tidyOffText, suggest: t.tidySuggestText, auto: t.tidyAutoText }[tidy.answer]}
            {tidy.unset ? ` ${t.tidyStays(job.vault)}` : ""}
          </p>
          {tidy.answer !== "off" && !tidy.model ? (
            <p className="t-sm">
              {t.tidyNoModel} <Link to="/settings/model">{t.tidyChooseModel}</Link>
            </p>
          ) : null}
        </div>
      ) : null}

      {!nothing ? (
        <div className="import-result__part">
          <Disclosure summary={t.showNotes}>
            <ul className="stack stack--1 import-names">
              {created.slice(0, NOTES_SHOWN).map((item) => (
                <li key={item.permalink} className="t-sm">
                  {item.source_path.replace(/\.md$/, "")}
                </li>
              ))}
              {created.length > NOTES_SHOWN ? (
                <li className="t-sm t-muted">{t.andMore(number(created.length - NOTES_SHOWN))}</li>
              ) : null}
            </ul>
          </Disclosure>
        </div>
      ) : null}
      <LeftOutList report={report} busy={busy} onReadAgain={onReadAgain} />

      <div className="import-result__actions">
        {nothing ? (
          <LinkButton variant="primary" to={`/memories?memory=${encodeURIComponent(job.vault)}`}>
            {t.showMemory}
          </LinkButton>
        ) : (
          <Button variant="primary" disabled={busy} onClick={onStart}>
            {t.importNotes(number(report.created), report.created === 1)}
          </Button>
        )}
        <Button variant="plain" disabled={busy} onClick={onDiscard}>
          {t.discard}
        </Button>
      </div>
    </div>
  );
}

/** What stays behind and why, folded: a number first, names on demand. */
function LeftOutList({
  report,
  busy = false,
  onReadAgain,
}: {
  report: ImportReport;
  busy?: boolean;
  onReadAgain?: () => void;
}) {
  const t = useMessages(importMessages);
  const locale = useLocale();
  const number = (n: number) => new Intl.NumberFormat(locale).format(n);
  const { kinds, notes, files } = leftOut(report);
  // Reading again may bring these; one button, after the last of them.
  const readable = kinds.map((entry) => entry.kind).findLast((kind) => kind === "missing" || kind === "failed");
  if (kinds.length === 0) return null;
  return (
    <div className="import-result__part">
      <Disclosure
        summary={
          notes > 0 ? t.notesMissing(number(notes), notes === 1) : t.filesLeft(number(files), files === 1)
        }
      >
        <div className="stack stack--4">
          {kinds.map(({ kind, names, reasons }) => (
            <div key={kind} className="stack stack--1">
              <p>{t.reason(kind)}</p>
              {reasons.map((reason) => (
                <p key={reason} className="t-sm t-muted" lang="en">
                  {reason}
                </p>
              ))}
              <ul className="import-names t-sm t-muted">
                {names.slice(0, NAMES_SHOWN).map((name, index) => (
                  <li key={`${name}-${index}`}>{name}</li>
                ))}
                {names.length > NAMES_SHOWN ? (
                  <li>{t.andMore(number(names.length - NAMES_SHOWN))}</li>
                ) : null}
              </ul>
              {kind === readable && onReadAgain ? (
                <div>
                  <Button size="sm" disabled={busy} onClick={onReadAgain}>
                    {t.readAgain}
                  </Button>
                </div>
              ) : null}
            </div>
          ))}
        </div>
      </Disclosure>
    </div>
  );
}

export function Done({
  job,
  report,
  tool,
  onNext,
}: {
  job: ImportJob;
  report: ImportReport | null;
  tool: Tool | null;
  onNext: () => void;
}) {
  const t = useMessages(importMessages);
  const locale = useLocale();
  const created = job.counts?.created ?? 0;
  const memory = encodeURIComponent(job.vault);
  const tidies = job.consolidation === "suggest" || job.consolidation === "auto";
  return (
    <div className="stack stack--3">
      <div className="card import-stage" role="status">
        <span className="import-check" aria-hidden="true">
          <ReviewIcon />
        </span>
        <h2 className="import-stage__title">
          {t.doneTitle(new Intl.NumberFormat(locale).format(created), created === 1)}
        </h2>
        <p className="t-muted">
          {t.doneText}
          {tidies && created > 0 ? (
            <>
              {" "}
              {job.consolidation === "auto" ? t.doneTidies : t.doneSuggests}{" "}
              <Link to={`/memories/consolidation?memory=${memory}`}>{t.doneTidyLink}</Link>
            </>
          ) : null}
        </p>
        <div className="row row--wrap import-stage__actions">
          <LinkButton variant="primary" to={`/memories?memory=${memory}`}>
            {t.showNotesButton}
          </LinkButton>
          <Button onClick={onNext}>{t.nextTool}</Button>
        </div>
      </div>
      {report && leftOut(report).notes > 0 ? (
        <div className="card import-result import-result--only">
          <LeftOutList report={report} />
        </div>
      ) : null}
      {job.transport === "live" && job.server ? (
        <KeepConnection server={job.server} tool={tool} />
      ) : null}
    </div>
  );
}

/** Asked once, at the end: a connection made for the import stays only if
 * the person wants it to. */
function KeepConnection({ server, tool }: { server: string; tool: Tool | null }) {
  const t = useMessages(importMessages);
  const locale = useLocale();
  const [upstream, setUpstream] = useState<GatewayUpstream | null>(null);
  const [busy, setBusy] = useState(false);
  const [problem, setProblem] = useState<string | null>(null);
  useEffect(() => {
    let cancelled = false;
    api
      .listGatewayUpstreams()
      .then((all) => {
        const found = all.find((item) => item.key === server);
        if (!cancelled && found && onlyForImport(found)) setUpstream(found);
      })
      .catch(() => {
        // Then there is nothing to ask.
      });
    return () => {
      cancelled = true;
    };
  }, [server]);
  if (!upstream) return null;
  const name = tool?.name ?? upstream.display_name;

  async function leave(connection: GatewayUpstream) {
    setBusy(true);
    try {
      await disconnect(connection);
      setUpstream(null);
    } catch (err) {
      setProblem(describeApiError(err, locale));
      setBusy(false);
    }
  }

  return (
    <div className="card">
      <div className="import-row">
        <span className="monogram monogram--md" aria-hidden="true">
          {tool?.mark ?? "…"}
        </span>
        <div className="import-row__main">
          <h2 className="t-strong">{t.keepTitle(name)}</h2>
          <p className="t-sm t-muted">{t.keepText}</p>
        </div>
        <div className="import-row__actions">
          <Button disabled={busy} onClick={() => void leave(upstream)}>
            {t.disconnect}
          </Button>
          <Button disabled={busy} onClick={() => setUpstream(null)}>
            {t.keep}
          </Button>
        </div>
      </div>
      {problem ? (
        <div className="import-row__note">
          <Callout tone="error" title={t.errorTitle} role="alert">
            {problem}
          </Callout>
        </div>
      ) : null}
    </div>
  );
}

/** Something the person has to decide or repair before it goes on. */
export function Trouble({
  title,
  text,
  when,
  field,
  children,
}: {
  title: string;
  text: ReactNode;
  /** What the person may enter before it goes on. */
  field?: ReactNode;
  /** When it went wrong: an old trouble must not read like a new one. */
  when?: string;
  children: ReactNode;
}) {
  return (
    <div className="card import-stage" role="alert">
      <h2 className="import-stage__title">{title}</h2>
      <p className="t-muted import-stage__text">{text}</p>
      {when ? <p className="t-meta">{when}</p> : null}
      {field ? <div className="import-stage__field">{field}</div> : null}
      <div className="row row--wrap import-stage__actions">{children}</div>
    </div>
  );
}
