/**
 * Agent rules › Computers (SPEC-710 "On a computer"): every computer signed
 * in with the `palaia` program, read every few seconds while the page is
 * visible — its apps and modes, each file palaia keeps there with its state,
 * the hooks waiting for a person's approval — and "Stop on this computer" /
 * "Resume". Nothing happens on a computer before `palaia agents setup` runs
 * there, so a computer without a report says exactly that.
 */
import { useState } from "react";

import {
  Button,
  Callout,
  Card,
  CardHeader,
  ConfirmDialog,
  EmptyState,
  ErrorState,
  InlineEmpty,
  LinkButton,
  LoadingState,
  StatusPill,
  Table,
  useToast,
  type StatusTone,
} from "../../components";
import type { AgentDevice, AgentDeviceReport } from "../../lib/api/client";
import { api } from "../../lib/api/client";
import { exactTime, timeAgo } from "../../lib/format";
import { useLocale, useMessages } from "../../lib/i18n";
import { ClientsIcon } from "../../shell/icons";
import { CopyLine } from "../settings/Devices";
import { systemName } from "../settings/deviceSystem";
import { devicesMessages } from "../settings/Devices.messages";
import { computersTabMessages } from "./ComputersTab.messages";
import {
  type Failure,
  fileStateTone,
  useAgentDevices,
  useAgentRules,
  useAppName,
  useFailure,
} from "./context";
import { APPROVE_COMMAND } from "./HooksTab";
import { FailureNote } from "./shared";

/** The command that sets palaia up on a computer: a command, not language. */
const SETUP_COMMAND = "palaia agents setup";

type Text = (typeof computersTabMessages)["byLocale"]["en"];
type ReportFile = NonNullable<AgentDeviceReport["files"]>[number];

/** The report of a computer palaia is set up on. After `palaia agents
 * remove` the last report names no app: nothing is set up there any more. */
function setUpReport(device: AgentDevice): AgentDeviceReport | null {
  return (device.report?.apps ?? []).length > 0 ? (device.report ?? null) : null;
}

/** One word for the whole computer. */
function overall(device: AgentDevice, t: Text): { tone: StatusTone; word: string } {
  if (device.stopped) return { tone: "neutral", word: t.stateStopped };
  const report = setUpReport(device);
  if (!report) return { tone: "neutral", word: t.stateNotSetUp };
  const trouble =
    (report.files ?? []).some((f) => ["changed", "removed", "damaged", "error"].includes(f.state)) ||
    (report.hooks ?? []).some((h) => ["changed", "damaged", "error"].includes(h.state));
  if (trouble) return { tone: "warn", word: t.stateAttention };
  if ((report.hooks ?? []).some((h) => h.state === "waiting")) {
    return { tone: "info", word: t.stateWaiting };
  }
  return { tone: "ok", word: t.stateInSync };
}

function ComputerCard({
  device,
  now,
  onChanged,
  onStop,
}: {
  device: AgentDevice;
  now: number;
  onChanged: () => void;
  onStop: () => void;
}) {
  const t = useMessages(computersTabMessages);
  const devicesText = useMessages(devicesMessages);
  const locale = useLocale();
  const toast = useToast();
  const toFailure = useFailure();
  const { doc } = useAgentRules();
  const appName = useAppName();
  const [busy, setBusy] = useState(false);
  const [failure, setFailure] = useState<Failure | null>(null);
  const state = overall(device, t);
  const report = setUpReport(device);
  const files = (report?.files ?? []).map((file, index) => ({ ...file, id: `${index}` }));
  const waiting = (report?.hooks ?? []).filter((hook) => hook.state === "waiting");
  const hookName = (id: string) => doc.hooks.find((hook) => hook.id === id)?.name ?? id;
  const changed = files.some((file) => file.state === "changed" || file.state === "removed");
  const meta = [
    systemName(device.platform, devicesText),
    device.reported_at ? t.lastReport(timeAgo(device.reported_at, now, locale)) : null,
  ].filter(Boolean);

  async function resume() {
    setBusy(true);
    setFailure(null);
    try {
      await api.resumeAgentRulesOnDevice(device.id);
      toast.show(t.resumed(device.name));
      onChanged();
    } catch (err) {
      setFailure(toFailure(err));
    } finally {
      setBusy(false);
    }
  }

  return (
    <Card data-testid={`computer-${device.id}`}>
      <CardHeader
        title={device.name}
        description={
          <span title={device.reported_at ? exactTime(device.reported_at, locale) : undefined}>
            {meta.join(" · ")}
          </span>
        }
        actions={<StatusPill tone={state.tone}>{state.word}</StatusPill>}
      />
      <div className="card__body stack stack--3">
        {device.stopped ? (
          <>
            <p className="t-sm">{t.stoppedBody}</p>
            <p className="t-sm t-muted">{t.resumeNote}</p>
          </>
        ) : !report ? (
          <>
            <p className="t-sm">{t.notSetUpBody}</p>
            <CopyLine label={t.setupLabel} line={SETUP_COMMAND} />
          </>
        ) : (
          <>
            {(report.apps ?? []).length > 0 ? (
              <div className="stack stack--1">
                <h3 className="t-strong">{t.appsTitle}</h3>
                <ul className="agentrules-states">
                  {(report.apps ?? []).map((app) => (
                    <li key={app.app} className="t-sm">
                      {t.appMode(appName(app.app), app.mode, app.files)}
                    </li>
                  ))}
                </ul>
              </div>
            ) : null}
            {files.length === 0 ? <InlineEmpty>{t.noFiles}</InlineEmpty> : null}
          </>
        )}
      </div>
      {!device.stopped && files.length > 0 ? (
        <Table<ReportFile & { id: string }>
          caption={t.filesCaption}
          rows={files}
          columns={[
            {
              key: "file",
              header: t.colFile,
              render: (file) => (
                <span className="stack stack--1">
                  <code className="agentrules-path">{file.path}</code>
                  <span className="t-meta">{t.level(file.level)}</span>
                </span>
              ),
            },
            {
              key: "apps",
              header: t.colApps,
              render: (file) => (file.apps ?? []).map(appName).join(", "),
            },
            {
              key: "state",
              header: t.colState,
              render: (file) => (
                <StatusPill tone={fileStateTone(file.state)} title={file.detail ?? undefined}>
                  {t.fileState(file.state)}
                </StatusPill>
              ),
            },
          ]}
        />
      ) : null}
      <div className="card__body stack stack--3">
        {!device.stopped && changed ? <p className="t-sm">{t.changedNote}</p> : null}
        {!device.stopped && waiting.length > 0 ? (
          <Callout tone="info" title={t.waitingTitle}>
            <div className="stack stack--2">
              <ul className="agentrules-states">
                {waiting.map((hook) => (
                  <li key={`${hook.id}-${hook.app}`}>
                    {t.waitingLine(hookName(hook.id), appName(hook.app))}
                  </li>
                ))}
              </ul>
              <CopyLine label={t.setupLabel} line={APPROVE_COMMAND} />
            </div>
          </Callout>
        ) : null}
        <FailureNote failure={failure} />
        <div className="row row--wrap">
          {device.stopped ? (
            <Button onClick={() => void resume()} loading={busy}>
              {t.resume}
            </Button>
          ) : (
            <Button variant="destructive" onClick={onStop}>
              {t.stop}
            </Button>
          )}
        </div>
      </div>
    </Card>
  );
}

export function ComputersTab() {
  const t = useMessages(computersTabMessages);
  const toast = useToast();
  const toFailure = useFailure();
  const { devices, error, readAt, reload } = useAgentDevices();
  const [stopping, setStopping] = useState<AgentDevice | null>(null);
  const [busy, setBusy] = useState(false);
  const [failure, setFailure] = useState<Failure | null>(null);

  async function stop(device: AgentDevice) {
    setBusy(true);
    setFailure(null);
    try {
      await api.stopAgentRulesOnDevice(device.id);
      toast.show(t.stopped(device.name));
      setStopping(null);
      reload();
    } catch (err) {
      setFailure(toFailure(err));
    } finally {
      setBusy(false);
    }
  }

  let body;
  if (devices === null) {
    body = error ? (
      <ErrorState title={t.errorTitle} details={error} onRetry={reload}>
        {t.errorBody}
      </ErrorState>
    ) : (
      <LoadingState label={t.loading} />
    );
  } else if (devices.length === 0) {
    body = (
      <>
        <EmptyState mark={<ClientsIcon className="icon icon--xl" />} title={t.emptyTitle}>
          {t.emptyBody}
        </EmptyState>
        <Card>
          <div className="card__body stack stack--3">
            <div className="stack stack--2">
              <p className="t-strong">{t.stepInstall}</p>
              <div>
                <LinkButton to="/settings/devices">{t.toDevices}</LinkButton>
              </div>
            </div>
            <CopyLine label={t.stepSetup} line={SETUP_COMMAND} />
          </div>
        </Card>
      </>
    );
  } else {
    body = devices.map((device) => (
      <ComputerCard
        key={device.id}
        device={device}
        now={readAt}
        onChanged={reload}
        onStop={() => {
          setFailure(null);
          setStopping(device);
        }}
      />
    ));
  }

  return (
    <div className="stack stack--4">
      <p className="t-muted">{t.intro}</p>
      {body}
      <ConfirmDialog
        open={stopping !== null}
        onCancel={() => setStopping(null)}
        onConfirm={() => stopping && void stop(stopping)}
        title={t.stopTitle(stopping?.name ?? "")}
        confirmLabel={t.stopConfirm}
        destructive
        busy={busy}
      >
        <p>{t.stopBody}</p>
        <FailureNote failure={failure} />
      </ConfirmDialog>
    </div>
  );
}
