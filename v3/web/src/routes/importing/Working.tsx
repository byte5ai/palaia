/**
 * Import, while palaia works: one picture, one bar, how much, how long, and
 * whether the page may be closed. The same view for a file on its way, a tool
 * being read, notes being checked and notes being imported.
 */
import { useEffect, useRef, useState } from "react";

import { Button, ProgressBar } from "../../components";
import { useLocale, useMessages } from "../../lib/i18n";
import { PalaiaMark } from "../../shell/icons";
import { importMessages } from "./messages";

export type Work = "upload" | "read" | "check" | "wait" | "import";

/** An estimate needs this many seconds of progress behind it. */
const ESTIMATE_AFTER_S = 8;

/** The minutes left at the pace seen so far on this page, or null while
 * there is too little to go by. */
function useMinutesLeft(done: number, total: number): number | null {
  const start = useRef<{ at: number; done: number } | null>(null);
  const [minutes, setMinutes] = useState<number | null>(null);
  useEffect(() => {
    if (total <= 0 || !start.current || done < start.current.done) {
      start.current = total > 0 ? { at: Date.now(), done } : null;
      setMinutes(null);
      return;
    }
    const seconds = (Date.now() - start.current.at) / 1000;
    const gained = done - start.current.done;
    if (seconds < ESTIMATE_AFTER_S || gained <= 0) return;
    setMinutes(Math.max(1, Math.ceil(((total - done) * seconds) / gained / 60)));
  }, [done, total]);
  return minutes;
}

export function Working({
  work,
  mark,
  done,
  total,
  amount,
  now,
  busy,
  onCancel,
}: {
  work: Work;
  /** The tool's two letters. */
  mark: string;
  done: number;
  total: number;
  /** "12 of 40", in the unit of the work. */
  amount: string;
  /** What is being read right now. */
  now?: string;
  busy: boolean;
  /** Only where stopping leaves nothing half done. */
  onCancel?: () => void;
}) {
  const t = useMessages(importMessages);
  const locale = useLocale();
  const minutes = useMinutesLeft(done, total);
  const titles: Record<Work, string> = {
    upload: t.workUpload,
    read: t.workRead,
    check: t.workCheck,
    wait: t.workWait,
    import: t.workImport,
  };
  const notes: Record<Work, string> = {
    upload: t.stayOpen,
    read: t.closeReading,
    check: t.closeReading,
    wait: t.closeImporting,
    import: t.closeImporting,
  };
  return (
    <div className="stack stack--3">
      <div className="card import-stage">
        <div className="import-flow" aria-hidden="true">
          <span className="monogram monogram--lg">{mark}</span>
          <span className="import-wire" />
          <span className="monogram monogram--lg import-flow__palaia">
            <PalaiaMark className="brand__mark--lg" />
          </span>
        </div>
        <h2 className="import-stage__title" role="status">
          {titles[work]}
        </h2>
        <ProgressBar value={done} total={total} label={titles[work]} />
        <div className="import-stage__meta t-sm t-muted t-num">
          <span>{total > 0 ? amount : t.gettingReady}</span>
          <span>{minutes === null ? "" : t.minutesLeft(new Intl.NumberFormat(locale).format(minutes), minutes === 1)}</span>
        </div>
        {now ? (
          <p className="import-stage__now t-sm t-muted" title={now}>
            {t.rightNow(now)}
          </p>
        ) : null}
      </div>
      <div className="import-foot">
        <p className="t-sm t-muted">{notes[work]}</p>
        {onCancel ? (
          <Button variant="plain" disabled={busy} onClick={onCancel}>
            {t.cancel}
          </Button>
        ) : null}
      </div>
    </div>
  );
}
