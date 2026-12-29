import { useState } from "react";
import { useLocation } from "react-router-dom";

import { Button, LinkButton } from "../components/Button";
import { Callout } from "../components/Callout";
import type { UpdateRun } from "../lib/api/client";
import { useMessages } from "../lib/i18n";
import {
  failedRunNote,
  progressText,
  type UpdatesText,
  useUpdateFlow,
} from "../routes/settings/updateFlow";
import { UpdateInstructions } from "../routes/settings/UpdateInstructions";
import { updatesMessages } from "../routes/settings/Updates.messages";
import { __version__ } from "../version";

const DISMISSED_KEY = "palaia.update.dismissed_version";
const UPDATES_PATH = "/settings/updates";

function readDismissedVersion(): string | null {
  try {
    return window.localStorage.getItem(DISMISSED_KEY);
  } catch {
    // Private browsing / blocked site data: the banner just reappears
    // every visit instead of remembering a dismissal — no worse than not
    // having one.
    return null;
  }
}

function writeDismissedVersion(version: string): void {
  try {
    window.localStorage.setItem(DISMISSED_KEY, version);
  } catch {
    // Same as above — dismissing this once, this visit, is still fine.
  }
}

/**
 * SPEC-501 deliverable #4 and issue 822: the "Update available" banner.
 * Renders nothing until the hub reports an update — "up to date" and
 * "could not check" are quiet states (no nagging, no error page for an
 * offline hub). Every offer comes with its action: where this install has
 * the update button, "Update now" right here, the same request, progress
 * and result as Settings › Updates (`updateFlow.tsx`); otherwise the one
 * command that installs the update, with a copy button, or the update guide
 * where palaia doesn't know how it was installed. On Settings › Updates
 * itself the page is the banner, so it stays away there.
 */
export function UpdateBanner({
  newVersionRuns = false,
}: {
  /** The hub runs another version than this tab's dashboard, however it was
   * updated: from this page, another one, another tab or by an agent. */
  newVersionRuns?: boolean;
}) {
  const { pathname } = useLocation();
  if (pathname.replace(/\/+$/, "") === UPDATES_PATH) return null;
  return <UpdateBannerBody newVersionRuns={newVersionRuns} />;
}

function UpdateBannerBody({ newVersionRuns }: { newVersionRuns: boolean }) {
  const t = useMessages(updatesMessages);
  const flow = useUpdateFlow();
  const [dismissedVersion, setDismissedVersion] = useState<string | null>(() =>
    readDismissedVersion(),
  );
  // Issue 882: the run whose result was closed, not "any result": a retry's
  // own result still shows.
  const [closedRun, setClosedRun] = useState<string | null>(null);
  const { status, check } = flow;

  if (flow.polling && status) {
    return (
      <div className="update-banner">
        <Callout
          tone="info"
          role="status"
          title={t.progressTitle}
          actions={<DetailsLink label={t.showProgress} />}
        >
          <p>{progressText(status, flow.unreachable, t)}</p>
        </Callout>
      </div>
    );
  }

  const run = status?.last_run;
  if (flow.followed && status && run && run.state !== "running" && runKey(run) !== closedRun) {
    return (
      <RunResult
        run={run}
        currentVersion={status.current_version}
        newVersionRuns={status.current_version !== __version__}
        onClose={() => setClosedRun(runKey(run))}
        t={t}
      />
    );
  }

  if (newVersionRuns) {
    return (
      <div className="update-banner">
        <Callout
          tone="info"
          role="status"
          title={t.reloadTitle}
          actions={
            <Button size="sm" variant="primary" onClick={() => window.location.reload()}>
              {t.reload}
            </Button>
          }
        >
          <p>{t.reloadText}</p>
        </Callout>
      </div>
    );
  }

  if (!check || check.state !== "update_available" || !check.latest_version) return null;
  const latest = check.latest_version;
  if (latest === dismissedVersion) return null;
  const dismiss = {
    label: t.dismiss,
    onClick: () => {
      writeDismissedVersion(latest);
      setDismissedVersion(latest);
    },
  };
  const offer = t.bannerOffer(check.current_version, latest, check.latest_tag === "beta");

  if (flow.hasUpdater) {
    return (
      <div className="update-banner">
        <Callout
          tone="info"
          role="status"
          title={t.updateAvailable}
          actions={
            <>
              <Button
                size="sm"
                variant="primary"
                loading={flow.requesting}
                onClick={() => flow.updateNow(latest)}
              >
                {flow.requesting ? t.requesting : t.updateNow}
              </Button>
              {flow.error ? <DetailsLink label={t.showDetails} /> : null}
            </>
          }
          dismiss={dismiss}
        >
          <p>
            {offer} {t.updateNowHint}
          </p>
          {flow.error ? <p role="alert">{flow.error}</p> : null}
        </Callout>
      </div>
    );
  }

  return (
    <div className="update-banner">
      <Callout
        tone="info"
        role="status"
        title={t.updateAvailable}
        actions={<DetailsLink label={t.showDetails} />}
        dismiss={dismiss}
      >
        <div className="stack stack--2">
          <p>{offer}</p>
          {flow.error ? <p role="alert">{flow.error}</p> : null}
          <UpdateInstructions guidance={check.guidance} />
        </div>
      </Callout>
    </div>
  );
}

/** One run of the updater: its request, or for a run without one (an
 * update started on the server itself) its version and start. */
function runKey(run: UpdateRun): string {
  return run.request_id ?? `${run.version ?? ""}@${run.started_at ?? ""}`;
}

/** The way to Settings › Updates, named after what it shows there: the
 * run's progress while one goes, its details and log otherwise (issue 1202). */
function DetailsLink({ label }: { label: string }) {
  return (
    <LinkButton size="sm" to={UPDATES_PATH}>
      {label}
    </LinkButton>
  );
}

/** How the update this banner followed went; the log stays in Settings ›
 * Updates. After a good update this tab still has the old dashboard, so the
 * banner offers to reload it. */
function RunResult({
  run,
  currentVersion,
  newVersionRuns,
  onClose,
  t,
}: {
  run: UpdateRun;
  currentVersion: string;
  newVersionRuns: boolean;
  onClose: () => void;
  t: UpdatesText;
}) {
  const version = run.version ?? "";
  const note = failedRunNote(run, currentVersion, t);
  const dismiss = { label: t.dismiss, onClick: onClose };
  if (run.state === "done") {
    return (
      <div className="update-banner">
        <Callout
          tone="ok"
          role="status"
          title={t.done(version)}
          actions={
            newVersionRuns ? (
              <Button size="sm" variant="primary" onClick={() => window.location.reload()}>
                {t.reload}
              </Button>
            ) : undefined
          }
          dismiss={newVersionRuns ? undefined : dismiss}
        >
          {newVersionRuns ? <p>{t.reloadText}</p> : null}
        </Callout>
      </div>
    );
  }
  return (
    <div className="update-banner">
      <Callout
        tone={run.state === "rejected" ? "warn" : "error"}
        role="alert"
        title={run.state === "rejected" ? t.rejected(version) : t.failed(version)}
        actions={<DetailsLink label={t.showDetails} />}
        dismiss={dismiss}
      >
        {run.message ? <p>{run.message}</p> : null}
        {note ? <p>{note}</p> : null}
      </Callout>
    </div>
  );
}
