/**
 * Settings › Updates (SPEC-501 amendment 2026-12-09, issue 783): which
 * palaia runs, which updates it offers ("Releases only" or "Test versions
 * too"), "Check now", and "Update now" when an update is on offer and this
 * install has a host updater. While an update runs, the page follows the
 * updater's progress; the hub restarts in the middle of it, so a status call
 * that fails then is "restarting", not an error, and the page keeps asking
 * until the new version answers and shows how the update went. Without an
 * updater (compose, app stores, older installs) it shows the instructions
 * of SPEC-501 deliverable 4 instead.
 */
import { useCallback, useEffect, useState } from "react";

import {
  Button,
  Callout,
  Card,
  CardHeader,
  Disclosure,
  LoadingState,
  PageHeader,
  Segmented,
  StatusPill,
} from "../../components";
import type {
  UpdateChannel,
  UpdateCheckResponse,
  UpdateRefusal,
  UpdateRun,
  UpdateStatus,
} from "../../lib/api/client";
import { api, ApiError } from "../../lib/api/client";
import { browserLocale, useMessages } from "../../lib/i18n";
import { LocaleProvider } from "../../lib/LocaleProvider";
import { POLL_INITIAL_MS } from "../../lib/polling";
import { __version__ } from "../../version";
import { updatesMessages } from "./Updates.messages";

type Messages = (typeof updatesMessages)["byLocale"]["en"];

export function Updates() {
  const [locale] = useState(() => browserLocale());
  return (
    <LocaleProvider locale={locale}>
      <UpdatesScreen />
    </LocaleProvider>
  );
}

/** An update the updater has not finished: requested, taken or running. */
function isInProgress(status: UpdateStatus): boolean {
  return status.pending !== null || status.last_run?.state === "running";
}

function refusalText(err: unknown, t: Messages): string {
  if (err instanceof ApiError && err.status === 409) {
    const detail = (err.body as { detail?: Partial<UpdateRefusal> } | null)?.detail;
    if (detail?.code === "no_updater") return t.refusedNoUpdater;
    if (detail?.code === "version_not_available") return t.refusedVersion;
    if (detail?.code === "already_running") return t.refusedRunning;
  }
  return t.refusedOther;
}

function UpdatesScreen() {
  const t = useMessages(updatesMessages);
  const [status, setStatus] = useState<UpdateStatus | null | undefined>(undefined);
  const [check, setCheck] = useState<UpdateCheckResponse | null | undefined>(undefined);
  const [checking, setChecking] = useState(false);
  const [requesting, setRequesting] = useState(false);
  const [unreachable, setUnreachable] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const [attempt, setAttempt] = useState(0);
  const [pollTick, setPollTick] = useState(0);

  /** Ask the registry again; "couldn't check" is a state, not an error. */
  const fetchCheck = useCallback(
    () =>
      api
        .updateCheck()
        .then(setCheck)
        .catch(() => setCheck(null)),
    [],
  );
  const runCheck = useCallback(() => {
    setChecking(true);
    void fetchCheck().finally(() => setChecking(false));
  }, [fetchCheck]);

  useEffect(() => {
    let cancelled = false;
    api
      .updateStatus()
      .then((value) => {
        if (!cancelled) setStatus(value);
      })
      .catch(() => {
        if (!cancelled) setStatus(null);
      });
    void fetchCheck();
    return () => {
      cancelled = true;
    };
  }, [attempt, fetchCheck]);

  const inProgress = status ? isInProgress(status) : false;
  const polling = inProgress || unreachable;

  // Follow an update while it runs — and through the restart in its middle.
  // Once it has finished, the offer has changed: check again.
  useEffect(() => {
    if (!polling) return;
    const timer = window.setTimeout(() => {
      api
        .updateStatus()
        .then((next) => {
          setUnreachable(false);
          setStatus(next);
          if (!isInProgress(next)) void fetchCheck();
        })
        .catch(() => setUnreachable(true))
        .finally(() => setPollTick((n) => n + 1));
    }, POLL_INITIAL_MS);
    return () => window.clearTimeout(timer);
  }, [polling, pollTick, fetchCheck]);

  const header = <PageHeader title={t.title} back={{ to: "/settings", label: t.back }} />;

  if (status === undefined) {
    return (
      <div className="stack narrow">
        {header}
        <LoadingState label={t.loading} />
      </div>
    );
  }
  if (status === null) {
    return (
      <div className="stack narrow">
        {header}
        <Callout
          tone="error"
          role="alert"
          title={t.loadErrorTitle}
          actions={
            <Button size="sm" onClick={() => setAttempt((n) => n + 1)}>
              {t.retry}
            </Button>
          }
        >
          {t.loadErrorText}
        </Callout>
      </div>
    );
  }

  const changeChannel = (channel: UpdateChannel) => {
    setError(null);
    api
      .setUpdateChannel(channel)
      .then((next) => {
        setStatus(next);
        runCheck();
      })
      .catch(() => setError(t.channelSaveFailed));
  };

  const updateNow = (version: string) => {
    setError(null);
    setRequesting(true);
    api
      .requestUpdateInstall(version)
      .then(() => api.updateStatus().then(setStatus))
      .catch((err: unknown) => setError(refusalText(err, t)))
      .finally(() => setRequesting(false));
  };

  const imageText =
    status.image_channel === "edge"
      ? t.imageEdge
      : status.image_channel === "beta"
        ? t.imageBeta
        : t.imageRelease;

  return (
    <div className="stack narrow">
      {header}

      {status.current_version !== __version__ ? (
        <Callout
          tone="info"
          role="status"
          title={t.reloadTitle}
          actions={
            <Button size="sm" onClick={() => window.location.reload()}>
              {t.reload}
            </Button>
          }
        >
          {t.reloadText}
        </Callout>
      ) : null}

      {error ? (
        <Callout tone="error" role="alert" title={error} />
      ) : null}

      <Card>
        <CardHeader title={t.versionTitle} />
        <div className="card__body stack stack--3">
          <p>
            <strong>{t.running(status.current_version)}</strong>
          </p>
          <p className="t-muted">{imageText}</p>
        </div>
      </Card>

      <Card>
        <CardHeader title={t.channelTitle} />
        <div className="card__body stack stack--3">
          <Segmented<UpdateChannel>
            ariaLabel={t.channelLabel}
            options={[
              { value: "stable", label: t.channelStable },
              { value: "beta", label: t.channelBeta },
            ]}
            value={status.update_channel}
            onChange={changeChannel}
          />
          <p className="t-muted">
            {status.update_channel === "beta" ? t.channelBetaHint : t.channelStableHint}
          </p>
        </div>
      </Card>

      {polling ? (
        <ProgressCard status={status} unreachable={unreachable} t={t} />
      ) : (
        <CheckCard
          check={check}
          checking={checking}
          requesting={requesting}
          hasUpdater={status.updater !== null}
          onCheck={runCheck}
          onUpdate={updateNow}
          t={t}
        />
      )}

      {!polling && status.last_run ? <LastRunCard run={status.last_run} t={t} /> : null}
    </div>
  );
}

function CheckCard({
  check,
  checking,
  requesting,
  hasUpdater,
  onCheck,
  onUpdate,
  t,
}: {
  check: UpdateCheckResponse | null | undefined;
  checking: boolean;
  requesting: boolean;
  hasUpdater: boolean;
  onCheck: () => void;
  onUpdate: (version: string) => void;
  t: Messages;
}) {
  const pill =
    !check || check.state === "cannot_check" ? (
      check === undefined ? null : (
        <StatusPill tone="neutral">{t.couldNotCheck}</StatusPill>
      )
    ) : check.state === "update_available" ? (
      <StatusPill tone="info">{t.updateAvailable}</StatusPill>
    ) : (
      <StatusPill tone="ok">{t.upToDate}</StatusPill>
    );

  return (
    <Card>
      <CardHeader
        title={t.checkTitle}
        actions={
          <>
            {checking ? null : pill}
            <Button size="sm" onClick={onCheck} loading={checking}>
              {checking ? t.checking : t.checkNow}
            </Button>
          </>
        }
      />
      <div className="card__body stack stack--3">
        {check === undefined ? (
          <LoadingState label={t.checking} lines={1} />
        ) : check === null ? (
          <p>{t.couldNotCheckText(t.noAnswer)}</p>
        ) : check.state === "cannot_check" ? (
          <p>{t.couldNotCheckText(check.reason ?? t.unknownReason)}</p>
        ) : check.state === "up_to_date" ? (
          <p>
            {check.latest_version !== null
              ? t.upToDateText(check.current_version)
              : check.channel === "stable"
                ? t.noReleaseYet
                : t.nothingPublished}
          </p>
        ) : (
          <>
            <p>{t.availableText(check.latest_version ?? "", check.latest_tag === "beta")}</p>
            {hasUpdater && check.latest_version ? (
              <div className="stack stack--2">
                <div>
                  <Button
                    variant="primary"
                    loading={requesting}
                    onClick={() => onUpdate(check.latest_version as string)}
                  >
                    {requesting ? t.requesting : t.updateNow}
                  </Button>
                </div>
                <p className="t-muted">{t.updateNowHint}</p>
              </div>
            ) : (
              <div className="stack stack--2">
                <p>
                  <strong>{t.instructionsTitle}</strong>
                </p>
                <p>{check.guidance.message}</p>
                {check.guidance.commands.length > 0 ? (
                  <pre className="snippet snippet--block">
                    <code>{check.guidance.commands.join("\n")}</code>
                  </pre>
                ) : null}
              </div>
            )}
          </>
        )}
      </div>
    </Card>
  );
}

function ProgressCard({
  status,
  unreachable,
  t,
}: {
  status: UpdateStatus;
  unreachable: boolean;
  t: Messages;
}) {
  const run = status.last_run;
  const pending = status.pending;
  const version = pending?.version ?? run?.version ?? "";
  let text: string;
  if (unreachable) text = t.restarting;
  else if (pending && !pending.taken) text = t.waitingForUpdater(version);
  else text = t.updating(version);
  const logTail = run?.state === "running" ? run.log_tail : [];

  return (
    <Card>
      <CardHeader
        title={t.progressTitle}
        actions={<StatusPill tone="info">{t.progressTitle}</StatusPill>}
      />
      <div className="card__body stack stack--3" role="status" aria-live="polite">
        <p>{text}</p>
        {!unreachable && run?.state === "running" && run.message ? (
          <p className="t-muted">{run.message}</p>
        ) : null}
        {logTail.length > 0 ? <LogTail lines={logTail} t={t} /> : null}
      </div>
    </Card>
  );
}

function LastRunCard({ run, t }: { run: UpdateRun; t: Messages }) {
  const version = run.version ?? "";
  const { tone, title } =
    run.state === "done"
      ? { tone: "ok" as const, title: t.done(version) }
      : run.state === "rejected"
        ? { tone: "warn" as const, title: t.rejected(version) }
        : { tone: "error" as const, title: t.failed(version) };
  return (
    <Card>
      <CardHeader title={t.lastRunTitle} />
      <div className="card__body">
        <Callout tone={tone} title={title}>
          {run.message ? <p>{run.message}</p> : null}
          {run.state === "failed" && run.from_version ? (
            <p>{t.stillRunning(run.from_version)}</p>
          ) : null}
          {run.log_tail.length > 0 && run.state !== "done" ? (
            <LogTail lines={run.log_tail} t={t} />
          ) : null}
        </Callout>
      </div>
    </Card>
  );
}

function LogTail({ lines, t }: { lines: string[]; t: Messages }) {
  return (
    <Disclosure summary={t.showLog}>
      <pre className="snippet snippet--block">
        <code>{lines.join("\n")}</code>
      </pre>
    </Disclosure>
  );
}
