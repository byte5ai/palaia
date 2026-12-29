/**
 * Settings › Updates (SPEC-501 amendment 2026-12-09, issue 783): which
 * palaia runs, which updates it offers ("Releases only" or "Test versions
 * too"), "Check now", and "Update now" when an update is on offer and this
 * install has a host updater. While an update runs, the page follows the
 * updater's progress; the hub restarts in the middle of it, so a status call
 * that fails then is "restarting", not an error, and the page keeps asking
 * until the new version answers and shows how the update went. Without an
 * updater (compose, app stores, `docker run`, older installs) it shows the
 * one command that installs the update there, with a copy button (issue
 * 822). The flow itself lives in `updateFlow.tsx`, shared with the
 * dashboard's update banner.
 */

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
  UpdateRun,
  UpdateStatus,
} from "../../lib/api/client";
import { useMessages } from "../../lib/i18n";
import { __version__ } from "../../version";
import {
  failedRunNote,
  type ProgressPhase,
  progressPhase,
  progressText,
  type UpdatesText,
  useUpdateFlow,
} from "./updateFlow";
import { UpdateInstructions } from "./UpdateInstructions";
import { updatesMessages } from "./Updates.messages";

type Messages = UpdatesText;

export function Updates() {
  const t = useMessages(updatesMessages);
  const {
    status,
    check,
    checking,
    requesting,
    unreachable,
    polling,
    hasUpdater,
    error,
    runCheck,
    retry,
    changeChannel,
    updateNow,
  } = useUpdateFlow();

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
            <Button size="sm" onClick={retry}>
              {t.retry}
            </Button>
          }
        >
          {t.loadErrorText}
        </Callout>
      </div>
    );
  }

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
          hasUpdater={hasUpdater}
          onCheck={runCheck}
          onUpdate={updateNow}
          t={t}
        />
      )}

      {!polling && status.last_run ? (
        <LastRunCard run={status.last_run} currentVersion={status.current_version} t={t} />
      ) : null}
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
                <UpdateInstructions guidance={check.guidance} />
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
  const text = progressText(status, unreachable, t);
  const phase = progressPhase(status, unreachable);
  const logTail = run?.state === "running" ? run.log_tail : [];

  return (
    <Card>
      <CardHeader
        title={t.progressTitle}
        actions={<StatusPill tone="info">{t.progressTitle}</StatusPill>}
      />
      <div className="card__body stack stack--3" role="status" aria-live="polite">
        <p className="update-progress__line">
          <span className="update-progress__spinner" aria-hidden="true" />
          {text}
        </p>
        <PhaseBar phase={phase} t={t} />
        {logTail.length > 0 ? <LogTail lines={logTail} t={t} /> : null}
      </div>
    </Card>
  );
}

/** The steps of a running update as one continuous bar: the finished steps
 * are filled, the current step's third pulses, and the step names sit
 * underneath. */
function PhaseBar({ phase, t }: { phase: ProgressPhase; t: Messages }) {
  const steps = [t.phaseRequested, t.phaseInstalling, t.phaseRestarting];
  return (
    <div className="update-progress">
      <div
        className="update-progress__bar"
        role="progressbar"
        aria-label={t.progressTitle}
        aria-valuemin={1}
        aria-valuemax={steps.length}
        aria-valuenow={phase + 1}
        aria-valuetext={t.phaseOf(phase + 1, steps.length, steps[phase])}
      >
        <span className="update-progress__done" data-phase={phase} />
        <span className="update-progress__current" data-phase={phase} />
      </div>
      <ol className="update-progress__steps">
        {steps.map((step, i) => (
          <li key={step} aria-current={i === phase ? "step" : undefined}>
            {step}
          </li>
        ))}
      </ol>
    </div>
  );
}

function LastRunCard({
  run,
  currentVersion,
  t,
}: {
  run: UpdateRun;
  currentVersion: string;
  t: Messages;
}) {
  const version = run.version ?? "";
  const note = failedRunNote(run, currentVersion, t);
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
          {/* The updater writes in English. Once done, the title says it all. */}
          {run.message && run.state !== "done" ? <p>{run.message}</p> : null}
          {note ? <p>{note}</p> : null}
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
