/**
 * Settings: one card that says what this palaia is and how it runs, then
 * one row per area, each with its current state in its description (Home
 * Assistant's and umbrelOS's settings pattern).
 */
import { type ReactNode, useEffect, useState } from "react";
import { useOutletContext } from "react-router-dom";

import {
  Card,
  ListRow,
  PageHeader,
  RestartButton,
  RestartCallout,
  Segmented,
  StatusPill,
} from "../../components";
import type {
  BackupTargetsResponse,
  ModeStatus,
  SetupStatus,
  SignInInfo,
  TelegramStatus,
  UpdateCheckResponse,
} from "../../lib/api/client";
import { api, ApiError } from "../../lib/api/client";
import type { EventStreamState } from "../../lib/events";
import { hubHealth } from "../../lib/health";
import { type Locale, useLocale, useMessages } from "../../lib/i18n";
import { isHubMode, modeLabel } from "../../lib/mode";
import { useSession } from "../../lib/session";
import { type ThemeMode, useTheme } from "../../lib/theme";
import { __version__ } from "../../version";
import { TimeZoneRow } from "../timeZone/HubTimeZone";
import { aiToolsMessages } from "./AiTools.messages";
import { devicesMessages } from "./Devices.messages";
import { modelMessages } from "./Model.messages";
import { networkRouteMessages } from "./NetworkRoute.messages";
import { settingsAreasMessages } from "./settingsAreas.messages";
import { settingsHubMessages } from "./SettingsHub.messages";
import {
  AppearanceIcon,
  ClientsIcon,
  BackupIcon,
  DevicesIcon,
  DownloadIcon,
  InfoIcon,
  KeyIcon,
  LinkIcon,
  LockIcon,
  PalaiaMark,
  SlidersIcon,
  SparkleIcon,
  TelegramIcon,
  ToolsIcon,
} from "../../shell/icons";

/** `undefined` while loading, `null` when the hub could not answer. */
type Loaded<T> = T | null | undefined;

function useLoad<T>(load: () => Promise<T>): Loaded<T> {
  const [value, setValue] = useState<Loaded<T>>(undefined);
  useEffect(() => {
    let cancelled = false;
    load()
      .then((result) => {
        if (!cancelled) setValue(result);
      })
      .catch(() => {
        if (!cancelled) setValue(null);
      });
    return () => {
      cancelled = true;
    };
    // `load` is a stable module-level call in every use below.
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, []);
  return value;
}

/** Backups answer 401/403 until the dashboard asks for sign-in. */
function useBackupState(): Loaded<BackupTargetsResponse | "needs-sign-in"> {
  const [value, setValue] = useState<Loaded<BackupTargetsResponse | "needs-sign-in">>(undefined);
  useEffect(() => {
    let cancelled = false;
    api
      .listBackupTargets()
      .then((result) => {
        if (!cancelled) setValue(result);
      })
      .catch((err: unknown) => {
        if (cancelled) return;
        const gated = err instanceof ApiError && (err.status === 401 || err.status === 403);
        setValue(gated ? "needs-sign-in" : null);
      });
    return () => {
      cancelled = true;
    };
  }, []);
  return value;
}

function Fact({ label, children }: { label: string; children: ReactNode }) {
  return (
    <div className="stack stack--1">
      <dt className="t-over">{label}</dt>
      <dd>{children}</dd>
    </div>
  );
}

type Text = ReturnType<typeof useMessages<(typeof settingsHubMessages.byLocale)["en"]>>;

function accessSummary(
  mode: ModeStatus | null | undefined,
  signIn: SignInInfo | undefined,
  t: Text,
  locale: Locale,
): string {
  if (mode === undefined) return t.loading;
  if (mode === null) return t.accessUnknown;
  const name = isHubMode(mode.active_mode) ? modeLabel(mode.active_mode, locale) : mode.active_mode;
  const dashboard = signIn?.required ? t.signInOn : t.signInOff;
  return `${name} · ${dashboard}`;
}

function backupSummary(
  state: Loaded<BackupTargetsResponse | "needs-sign-in">,
  t: Text,
): ReactNode {
  if (state === undefined) return t.loading;
  if (state === "needs-sign-in") return t.backupNeedsSignIn;
  if (state === null) return t.backupDownload;
  if (state.schedule) return t.backupSchedule(state.schedule.interval_hours);
  if (state.targets.length > 0) return t.backupFolders(state.targets.length);
  return t.backupDownload;
}

function telegramSummary(status: Loaded<TelegramStatus>, t: Text): string {
  if (status === undefined) return t.loading;
  if (status === null || status.bots.length === 0) return t.telegramNotSetUp;
  return t.telegramBots(status.bots.length);
}

function updateSummary(check: Loaded<UpdateCheckResponse>, t: Text): ReactNode {
  if (check?.state === "update_available") {
    return t.updateAvailable(check.latest_version ?? t.newVersion);
  }
  return t.version(__version__);
}

export function SettingsHub() {
  const t = useMessages(settingsHubMessages);
  const areas = useMessages(settingsAreasMessages);
  const network = useMessages(networkRouteMessages);
  const devices = useMessages(devicesMessages);
  const aiTools = useMessages(aiToolsMessages);
  const model = useMessages(modelMessages);
  const locale = useLocale();
  const stream = useOutletContext<EventStreamState | undefined>();
  const health = hubHealth(stream ?? { connection: "connecting", health: null }, locale);
  const { mode: theme, setMode: setTheme } = useTheme();
  const { session, signOut } = useSession();
  const info = useLoad(() => api.info());
  const setup = useLoad<SetupStatus>(() => api.setupStatus());
  const mode = useLoad(() => api.mode());
  const telegram = useLoad(() => api.telegramStatus());
  const update = useLoad(() => api.updateCheck());
  const backups = useBackupState();

  const signIn = info?.sign_in as SignInInfo | undefined;
  const runningMode = isHubMode(info?.mode) ? modeLabel(info.mode, locale) : "…";
  const version = typeof info?.version === "string" ? info.version : __version__;
  const channel = typeof info?.channel === "string" ? info.channel : null;
  const signedInAs = session?.signed_in ? session.username : null;
  const themeOptions: { value: ThemeMode; label: string }[] = [
    { value: "system", label: t.themeSystem },
    { value: "light", label: t.themeLight },
    { value: "dark", label: t.themeDark },
  ];

  return (
    <div className="stack narrow">
      <PageHeader title={t.title} />
      <Card>
        <div className="card__body stack stack--4">
          <div className="row row--top">
            <PalaiaMark className="brand__mark brand__mark--lg" />
            <div className="grow">
              <h2 className="card__title">palaia {version}</h2>
              <p className="t-sm t-muted">{channel ? t.channel(channel) : " "}</p>
            </div>
            <StatusPill tone={health.tone}>{health.label}</StatusPill>
          </div>
          <dl className="facts">
            <Fact label={t.factAccess}>{runningMode}</Fact>
            <Fact label={t.factAddress}>
              <span className="t-mono">{window.location.host}</span>
            </Fact>
            <Fact label={t.factSignIn}>
              {signIn === undefined ? "…" : signIn.required ? t.on : t.off}
            </Fact>
            {signedInAs ? <Fact label={t.factSignedInAs}>{signedInAs}</Fact> : null}
          </dl>
          <div className="row row--wrap">
            {setup?.restart_supported ? <RestartButton /> : null}
            {signedInAs ? (
              <button type="button" className="btn" onClick={() => void signOut()}>
                {t.signOut}
              </button>
            ) : null}
          </div>
        </div>
      </Card>

      {setup?.restart_required ? <RestartCallout supported={setup.restart_supported} /> : null}

      <Card>
        <ListRow
          to="/settings/access"
          icon={<LockIcon className="icon" />}
          title={t.accessTitle}
          description={accessSummary(mode, signIn, t, locale)}
        />
        <ListRow
          to="/settings/network"
          icon={<LinkIcon className="icon" />}
          title={areas.network}
          description={network.description}
        />
        <ListRow
          to="/settings/devices"
          icon={<DevicesIcon className="icon" />}
          title={areas.devices}
          description={devices.description}
        />
        <ListRow
          to="/settings/backups"
          icon={<BackupIcon className="icon" />}
          title={t.backupsTitle}
          description={backupSummary(backups, t)}
        />
        <ListRow
          to="/settings/credentials"
          icon={<KeyIcon className="icon" />}
          title={t.credentialsTitle}
          description={t.credentialsDescription}
        />
        <ListRow
          to="/settings/telegram"
          icon={<TelegramIcon className="icon" />}
          title="Telegram"
          description={telegramSummary(telegram, t)}
        />
        <ListRow
          to="/settings/ai-tools"
          icon={<ToolsIcon className="icon" />}
          title={areas.aiTools}
          description={aiTools.description}
        />
        <ListRow
          to="/settings/model"
          icon={<SparkleIcon className="icon" />}
          title={areas.model}
          description={model.description}
        />
      </Card>

      <Card>
        <ListRow
          setting
          icon={<AppearanceIcon className="icon" />}
          title={t.appearanceTitle}
          description={t.appearanceDescription}
          labelId="appearance-label"
          trailing={
            <Segmented
              ariaLabel={t.appearanceTitle}
              options={themeOptions}
              value={theme}
              onChange={setTheme}
            />
          }
        />
        <TimeZoneRow />
        <ListRow
          to="/settings/advanced"
          icon={<SlidersIcon className="icon" />}
          title={t.advancedTitle}
          description={t.advancedDescription}
        />
        <ListRow
          to="/settings/activity"
          icon={<ClientsIcon className="icon" />}
          title={t.activityTitle}
          description={t.activityDescription}
        />
        <ListRow
          to="/settings/updates"
          icon={<DownloadIcon className="icon" />}
          title={t.updatesTitle}
          description={updateSummary(update, t)}
          trailing={
            update?.state === "update_available" ? (
              <StatusPill tone="info">{t.updateAvailablePill}</StatusPill>
            ) : undefined
          }
        />
        <ListRow
          to="/settings/about"
          icon={<InfoIcon className="icon" />}
          title={t.aboutTitle}
          description={t.aboutDescription}
        />
      </Card>
    </div>
  );
}
