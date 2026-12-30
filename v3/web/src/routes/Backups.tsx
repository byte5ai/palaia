/**
 * Settings › Backups (SPEC-604, issues 438, 570 and 571).
 *
 * Status first, then the action, then the details (Home Assistant's backup
 * page): the backup card with **Download backup**, the security note that is
 * always visible and "What's included?"; then the backup password (SPEC-705:
 * once set, every backup is encrypted); then automatic backups into
 * folders; then copying a memory's notes to Git.
 *
 * Every backup holds every key palaia has, so the hub serves these routes
 * only to a signed-in owner (issue 317). On a hub whose dashboard asks
 * nobody to sign in — the private default — the page says why, offers the
 * switch that fixes it, and keeps the server command as the second way.
 *
 * Deliberately dashboard-only — no MCP App surface (MASTERPLAN §4 rule 8).
 */
import { type ReactNode, useCallback, useEffect, useState } from "react";
import { Link } from "react-router-dom";

import {
  Button,
  Callout,
  Card,
  CardHeader,
  Disclosure,
  ErrorState,
  IconButton,
  LabeledInput,
  LoadingState,
  ConfirmDialog,
  PageHeader,
  RestartCallout,
  RestrictedInput,
  StatusPill,
  useToast,
} from "../components";
import type {
  BackupLastRun,
  BackupPasswordStatus,
  BackupSchedule,
  BackupTargetInfo,
  BackupTargetsResponse,
  ModeStatus,
  SetupStatus,
  UpdateCheckResponse,
  VaultPushRecord,
  VaultSummary,
  VaultRemoteInfo,
  VaultRemotesResponse,
} from "../lib/api/client";
import { ApiError, api } from "../lib/api/client";
import { nearbyCode } from "../lib/clipboard";
import { docsUrl } from "../lib/docs";
import { saveBlob } from "../lib/download";
import { describeApiError } from "../lib/errors";
import { exactTime, formatRelative } from "../lib/format";
import { type Locale, useLocale, useMessages } from "../lib/i18n";
import { POLL_INITIAL_MS } from "../lib/polling";
import { copyAndTell } from "../lib/useCopy";
import { CopyIcon, DownloadIcon, EditIcon } from "../shell/icons";
import { backupsMessages } from "./Backups.messages";
import "./settings.css";

/** One archive from inside palaia's container, streamed to the machine you
 * type this on. `docker cp` cannot read the container's /tmp (a tmpfs), so
 * the file comes out through standard output instead. */
function dockerBackupCommand(encrypted: boolean): string {
  // SPEC-705: an encrypted backup is a .zip, a plain one a .tar.gz.
  const file = encrypted ? "palaia-backup.zip" : "palaia-backup.tar.gz";
  return (
    `docker exec palaia sh -c 'palaia backup --out /tmp/${file} >&2 ` +
    `&& cat /tmp/${file} && rm /tmp/${file}' > ${file}`
  );
}

/** SPEC-705: the same minimum as the hub's (backup_crypto.MIN_PASSWORD_LENGTH). */
const MIN_BACKUP_PASSWORD = 12;
const PLAIN_BACKUP_COMMAND = "palaia backup";
/** The user name GitHub expects with a token — a value, not a word. */
const GIT_TOKEN_USER = "x-access-token";

const STORE_NAME: Record<string, string> = {
  umbrel: "umbrelOS",
  casaos: "CasaOS",
  runtipi: "Runtipi",
  truenas: "TrueNAS",
};

type T = (typeof backupsMessages)["byLocale"]["en"];

function formatSize(t: T, locale: Locale, bytes: number): string {
  const fixed = (value: number, digits: number) =>
    value.toLocaleString(locale, {
      minimumFractionDigits: digits,
      maximumFractionDigits: digits,
      useGrouping: false,
    });
  if (bytes < 1024) return t.bytes(bytes);
  if (bytes < 1024 * 1024) return t.kb(fixed(bytes / 1024, 0));
  if (bytes < 1024 * 1024 * 1024) return t.mb(fixed(bytes / (1024 * 1024), 1));
  return t.gb(fixed(bytes / (1024 * 1024 * 1024), 2));
}

function formatInterval(t: T, hours: number): string {
  if (hours % 24 === 0) {
    const days = hours / 24;
    return days === 1 ? t.everyDay : t.everyDays(days);
  }
  return hours === 1 ? t.everyHour : t.everyHours(hours);
}

function retentionLine(t: T, target: BackupTargetInfo): string | null {
  if (target.keep_last === undefined) return null;
  if (target.keep_last === null) return t.keepsAll;
  return t.keepsNewest(target.keep_last);
}

/** Plain-language names for a folder's kind — never the config's own word. */
function kindLabel(t: T, kind: string): string {
  return kind === "local_directory" ? t.kindFolder : kind;
}

/** The newest run across every folder, for the status at the top. */
function newestRun(data: BackupTargetsResponse | null): BackupLastRun | null {
  if (!data) return null;
  let newest: BackupLastRun | null = null;
  for (const target of data.targets) {
    if (target.last_run && (!newest || target.last_run.finished_at > newest.finished_at)) {
      newest = target.last_run;
    }
  }
  return newest;
}

function CommandLine({ command }: { command: string }) {
  const toast = useToast();
  const locale = useLocale();
  const t = useMessages(backupsMessages);
  return (
    <div className="snippet">
      <code>{command}</code>
      <IconButton
        title={t.copy}
        onClick={(e) =>
          void copyAndTell(
            toast,
            command,
            { copied: t.commandCopied, failed: t.copyFailed, select: nearbyCode(e.currentTarget) },
            locale,
          )
        }
      >
        <CopyIcon className="icon" />
      </IconButton>
    </div>
  );
}

/** The server-side way to take a backup, for the deployment palaia reports. */
function ServerBackupHelp({
  deployment,
  encrypted = false,
}: {
  deployment: string | null;
  encrypted?: boolean;
}) {
  const t = useMessages(backupsMessages);
  const store = deployment ? STORE_NAME[deployment] : undefined;
  if (store) {
    return (
      <>
        <p>{t.storeHelp(store)}</p>
        <CommandLine command={PLAIN_BACKUP_COMMAND} />
      </>
    );
  }
  return (
    <>
      <p>{t.installerHelp}</p>
      <CommandLine command={dockerBackupCommand(encrypted)} />
      {deployment === "compose" ? null : (
        <>
          <p>{t.plainHelp}</p>
          <CommandLine command={PLAIN_BACKUP_COMMAND} />
        </>
      )}
      <p>{t.eitherWay}</p>
    </>
  );
}

/** The blocked state: why, the control that fixes it, and the server
 * command as the second way. */
function NeedsSignIn({
  mode,
  setup,
  owner,
  deployment,
  onTurnedOn,
}: {
  mode: ModeStatus | null;
  setup: SetupStatus | null;
  owner: boolean | null;
  deployment: string | null;
  onTurnedOn: (status: ModeStatus) => void;
}) {
  const t = useMessages(backupsMessages);
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<string | null>(null);

  // Saved but not yet running: the restart is the one step left.
  const pendingRestart =
    !!mode &&
    mode.restart_required &&
    mode.oauth_enabled &&
    (mode.configured_mode !== "locked" || mode.dashboard_require_sign_in === true);

  async function turnOn() {
    if (!mode) return;
    setBusy(true);
    setError(null);
    try {
      const body: Parameters<typeof api.changeMode>[0] = { dashboard_require_sign_in: true };
      if (!mode.oauth_enabled) {
        body.oauth_enabled = true;
        body.oauth_issuer = mode.oauth_issuer ?? window.location.origin;
      }
      onTurnedOn(await api.changeMode(body));
    } catch (err) {
      setError(describeApiError(err));
    } finally {
      setBusy(false);
    }
  }

  let fix: ReactNode;
  if (pendingRestart) {
    fix = (
      <RestartCallout supported={setup?.restart_supported ?? false}>
        <p>{t.signInOnRestart}</p>
      </RestartCallout>
    );
  } else {
    fix = (
      <Callout
        tone="warn"
        title={t.needsSignInTitle}
        actions={
          owner === false ? (
            <Link className="btn btn--primary" to="/onboarding?step=account">
              {t.createOwner}
            </Link>
          ) : (
            <Button variant="primary" loading={busy} disabled={!mode} onClick={() => void turnOn()}>
              {busy ? t.turningOn : t.turnOn}
            </Button>
          )
        }
      >
        <p>
          {t.needsSignInText} {owner === false ? t.needsOwnerFirst : t.restartsOnce}
        </p>
        {error ? (
          <p className="field__error" role="alert">
            {error}
          </p>
        ) : null}
      </Callout>
    );
  }

  return (
    <div className="stack stack--3" data-testid="backup-needs-sign-in">
      {fix}
      <Disclosure summary={t.backUpFromServer}>
        <ServerBackupHelp deployment={deployment} />
      </Disclosure>
    </div>
  );
}

/** Memories kept outside palaia's data folder: a backup leaves them out, so
 * the card names each one and its folder instead of promising all of them. */
function NotInBackup({ memories }: { memories: VaultSummary[] }) {
  const t = useMessages(backupsMessages);
  if (memories.length === 0) return null;
  return (
    <div data-testid="backup-not-included">
      <Callout
        tone="warn"
        title={
          memories.length === 1
            ? t.outsideTitleOne(memories[0]!.key)
            : t.outsideTitleMany(memories.length)
        }
      >
        <p>
          {memories.length === 1 ? t.outsideTextOne : t.outsideTextMany}
        </p>
        <ul>
          {memories.map((memory) => (
            <li key={memory.key}>
              {memory.key}: <code>{memory.path}</code>
            </li>
          ))}
        </ul>
      </Callout>
    </div>
  );
}

function BackupCard({
  data,
  blocked,
  outside,
  mode,
  setup,
  owner,
  deployment,
  onTurnedOn,
}: {
  data: BackupTargetsResponse | null;
  blocked: boolean;
  outside: VaultSummary[];
  mode: ModeStatus | null;
  setup: SetupStatus | null;
  owner: boolean | null;
  deployment: string | null;
  onTurnedOn: (status: ModeStatus) => void;
}) {
  const t = useMessages(backupsMessages);
  const locale = useLocale();
  const [downloading, setDownloading] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const last = newestRun(data);

  // Issue 382: fetched through the client, so an expired session goes to
  // sign-in and any other refusal shows in palaia's own words.
  async function download() {
    setDownloading(true);
    setError(null);
    try {
      const file = await api.downloadBackup();
      saveBlob(
        file.blob,
        file.filename ?? (data?.password_set ? "palaia-backup.zip" : "palaia-backup.tar.gz"),
      );
    } catch (err) {
      setError(describeApiError(err));
    } finally {
      setDownloading(false);
    }
  }

  return (
    <Card data-testid="backup-card">
      <CardHeader
        title={t.backupTitle}
        description={t.backupDescription}
        actions={
          last ? (
            last.ok ? (
              <StatusPill tone="ok" title={exactTime(last.finished_at * 1000, locale)}>
                {t.backedUpAgo(formatRelative(last.finished_at, undefined, locale))}
              </StatusPill>
            ) : (
              <StatusPill tone="error" title={exactTime(last.finished_at * 1000, locale)}>
                {t.lastFailed}
              </StatusPill>
            )
          ) : undefined
        }
      />
      <div className="settings-body">
        {blocked ? (
          <NeedsSignIn
            mode={mode}
            setup={setup}
            owner={owner}
            deployment={deployment}
            onTurnedOn={onTurnedOn}
          />
        ) : (
          <div className="row row--wrap">
            <Button variant="primary" loading={downloading} onClick={() => void download()}>
              {downloading ? (
                t.preparing
              ) : (
                <>
                  <DownloadIcon className="icon" />
                  {t.download}
                </>
              )}
            </Button>
            {error ? <p className="field__error">{error}</p> : null}
          </div>
        )}
        {data?.password_set ? (
          <p className="t-sm" data-testid="backup-security-note">
            <strong>{t.encryptedStrong}</strong> {t.encryptedText}
          </p>
        ) : (
          <p className="t-sm" data-testid="backup-security-note">
            <strong>{t.plainStrong}</strong> {t.plainText}
          </p>
        )}
        <NotInBackup memories={outside} />
        <Disclosure summary={t.whatsIncludedTitle}>
          <p>{t.whatsIncluded}</p>
          <p>
            <a href={docsUrl("/backup-restore/", locale)} target="_blank" rel="noreferrer">
              {t.howToRestore}
            </a>
          </p>
        </Disclosure>
      </div>
    </Card>
  );
}

type PasswordForm = "set" | "change" | "forgot" | null;

/**
 * SPEC-705: the backup password. Set once (typed twice, with the plain
 * warning that a lost password makes its backups unrecoverable); from then
 * on every backup is encrypted. Change needs the current one and leaves
 * earlier backups on the old one; "I forgot it" makes a new key that
 * protects new backups only. The password goes to palaia once and is never
 * shown again — palaia keeps only a key locked with it.
 */
function BackupPasswordCard({ onChanged }: { onChanged: () => void }) {
  const toast = useToast();
  const t = useMessages(backupsMessages);
  const [status, setStatus] = useState<BackupPasswordStatus | null>(null);
  const [loadError, setLoadError] = useState<string | null>(null);
  const [form, setForm] = useState<PasswordForm>(null);
  const [current, setCurrent] = useState("");
  const [next, setNext] = useState("");
  const [repeat, setRepeat] = useState("");
  const [saving, setSaving] = useState(false);
  const [error, setError] = useState<string | null>(null);

  useEffect(() => {
    let cancelled = false;
    api
      .backupPassword()
      .then((value) => !cancelled && setStatus(value))
      .catch((err: unknown) => !cancelled && setLoadError(describeApiError(err)));
    return () => {
      cancelled = true;
    };
  }, []);

  function open(which: PasswordForm) {
    setForm(which);
    setCurrent("");
    setNext("");
    setRepeat("");
    setError(null);
  }

  const ready =
    next.length >= MIN_BACKUP_PASSWORD && next === repeat && (form !== "change" || current !== "");

  async function save() {
    if (!ready) return;
    setSaving(true);
    setError(null);
    try {
      const result =
        form === "change"
          ? await api.changeBackupPassword(current, next)
          : form === "forgot"
            ? await api.replaceBackupPassword(next)
            : await api.setBackupPassword(next);
      setStatus(result);
      toast.show(
        form === "change"
          ? t.passwordChanged
          : form === "forgot"
            ? t.newPasswordSet
            : t.passwordSetToast,
      );
      open(null);
      onChanged();
    } catch (err) {
      setError(describeApiError(err));
    } finally {
      setSaving(false);
    }
  }

  const fields =
    form === null ? null : (
      <div className="settings-form" data-testid={`backup-password-form-${form}`}>
        {form === "change" ? (
          <LabeledInput
            label={t.currentPassword}
            type="password"
            autoComplete="current-password"
            value={current}
            onChange={(event) => setCurrent(event.target.value)}
          />
        ) : null}
        <RestrictedInput
          label={form === "set" ? t.passwordTitle : t.newPassword}
          type="password"
          autoComplete="new-password"
          hint={t.passwordHint(MIN_BACKUP_PASSWORD)}
          problem={(text) =>
            text.length < MIN_BACKUP_PASSWORD ? t.passwordTooShort(MIN_BACKUP_PASSWORD) : undefined
          }
          value={next}
          onValue={setNext}
        />
        <RestrictedInput
          label={t.typeAgain}
          type="password"
          autoComplete="new-password"
          problem={(text) => (text === next ? undefined : t.passwordMismatch)}
          value={repeat}
          onValue={setRepeat}
        />
        {error ? <p className="field__error">{error}</p> : null}
        <div className="settings-form__actions">
          <Button
            variant="primary"
            onClick={() => void save()}
            disabled={saving || !ready}
            loading={saving}
          >
            {saving
              ? t.saving
              : form === "change"
                ? t.changePassword
                : form === "forgot"
                  ? t.setNewPassword
                  : t.setPassword}
          </Button>
          <Button onClick={() => open(null)} disabled={saving}>
            {t.cancel}
          </Button>
        </div>
      </div>
    );

  return (
    <Card data-testid="backup-password">
      <CardHeader
        title={t.passwordTitle}
        description={t.passwordDescription}
        actions={
          status === null ? undefined : status.set ? (
            <StatusPill tone="ok">{t.passwordSet}</StatusPill>
          ) : (
            <StatusPill tone="neutral">{t.passwordNotSet}</StatusPill>
          )
        }
      />
      <div className="settings-body">
        {loadError ? <p className="field__error">{loadError}</p> : null}
        {status && !status.set ? (
          <>
            <Callout tone="warn" title={t.losePasswordTitle}>
              {t.losePasswordText}
            </Callout>
            <p className="t-sm">{t.onceSet}</p>
            {form === null ? (
              <div className="row row--wrap">
                <Button variant="primary" onClick={() => open("set")}>
                  {t.setPassword}
                </Button>
              </div>
            ) : (
              fields
            )}
          </>
        ) : null}
        {status?.set ? (
          <>
            <p className="t-sm">{t.everyEncrypted}</p>
            {form === null ? (
              <div className="row row--wrap">
                <Button onClick={() => open("change")}>{t.changePassword}</Button>
                <Button variant="plain" onClick={() => open("forgot")}>
                  {t.forgotIt}
                </Button>
              </div>
            ) : null}
            {form === "change" ? (
              <p className="t-sm" data-testid="backup-password-change-note">
                {t.changeNote}
              </p>
            ) : null}
            {form === "forgot" ? (
              <Callout tone="warn" title={t.forgotTitle}>
                {t.forgotText}
              </Callout>
            ) : null}
            {form !== null ? fields : null}
          </>
        ) : null}
      </div>
    </Card>
  );
}

function LastRunLine({ lastRun }: { lastRun: BackupLastRun | null }) {
  const t = useMessages(backupsMessages);
  const locale = useLocale();
  if (!lastRun) {
    return <span className="t-sm t-muted">{t.noRunYet}</span>;
  }
  const who = lastRun.trigger === "schedule" ? t.whoSchedule : t.whoRequest;
  if (lastRun.ok) {
    return (
      <span className="row row--wrap">
        <StatusPill tone="ok">{t.backedUp}</StatusPill>
        <span className="t-sm t-muted" title={exactTime(lastRun.finished_at * 1000)}>
          {formatRelative(lastRun.finished_at, undefined, locale)} ({who})
          {lastRun.bytes_written !== null ? ` · ${formatSize(t, locale, lastRun.bytes_written)}` : ""}
        </span>
      </span>
    );
  }
  return (
    <span className="stack stack--1">
      <span className="row row--wrap">
        <StatusPill tone="error">{t.failed}</StatusPill>
        <span className="t-sm t-muted" title={exactTime(lastRun.finished_at * 1000)}>
          {formatRelative(lastRun.finished_at, undefined, locale)} ({who})
        </span>
      </span>
      {lastRun.reason ? <span className="field__error">{lastRun.reason}</span> : null}
    </span>
  );
}

function TargetRow({
  target,
  pending,
  error,
  onRun,
}: {
  target: BackupTargetInfo;
  pending: boolean;
  error: string | null;
  onRun: () => void;
}) {
  const t = useMessages(backupsMessages);
  const busy = pending || target.running;
  const retention = retentionLine(t, target);
  return (
    <li className="listrow settings-row--top" data-testid={`backup-target-${target.name}`}>
      <span className="listrow__main stack stack--2">
        <span className="listrow__title">{target.name}</span>
        <span className="listrow__desc">
          {kindLabel(t, target.kind)} <code>{target.destination}</code>
          {retention ? ` · ${retention}` : null}
        </span>
        <LastRunLine lastRun={target.last_run} />
        {error ? <span className="field__error">{error}</span> : null}
      </span>
      <span className="listrow__trail">
        <Button
          size="sm"
          onClick={onRun}
          disabled={busy}
          loading={busy}
          aria-label={t.backUpNowAria(target.name)}
        >
          {busy ? t.backingUp : t.backUpNow}
        </Button>
      </span>
    </li>
  );
}

function ScheduleLine({ schedule }: { schedule: BackupSchedule }) {
  const t = useMessages(backupsMessages);
  const locale = useLocale();
  if (schedule.running || schedule.next_run_at === null) {
    return <p className="t-sm t-muted">{t.backingUpNow}</p>;
  }
  return (
    <p className="t-sm t-muted">
      {t.nextRun(
        formatRelative(schedule.next_run_at, undefined, locale),
        schedule.last_pass_at !== null ? formatRelative(schedule.last_pass_at, undefined, locale) : null,
      )}
    </p>
  );
}

function AutomaticBackupsCard({
  data,
  pending,
  runErrors,
  onRun,
}: {
  data: BackupTargetsResponse;
  pending: Record<string, boolean>;
  runErrors: Record<string, string | null>;
  onRun: (name: string) => void;
}) {
  const t = useMessages(backupsMessages);
  const locale = useLocale();
  const { schedule, targets } = data;
  return (
    <Card data-testid="backup-schedule">
      <CardHeader
        title={t.autoTitle}
        description={t.autoDescription}
        actions={
          schedule ? (
            <StatusPill tone="ok">{formatInterval(t, schedule.interval_hours)}</StatusPill>
          ) : (
            <StatusPill tone="neutral">{t.off}</StatusPill>
          )
        }
      />
      {targets.length > 0 ? (
        <ul className="settings-rows">
          {targets.map((target) => (
            <TargetRow
              key={target.name}
              target={target}
              pending={!!pending[target.name]}
              error={runErrors[target.name] ?? null}
              onRun={() => onRun(target.name)}
            />
          ))}
        </ul>
      ) : null}
      <div className="settings-body">
        {targets.length === 0 ? (
          <p className="t-sm t-muted">{t.noFolders}</p>
        ) : schedule ? (
          <ScheduleLine schedule={schedule} />
        ) : (
          <p className="t-sm t-muted">{t.onlyWhenAsked}</p>
        )}
        <Disclosure summary={targets.length === 0 ? t.howToAddFolder : t.changeFolders}>
          <p>{t.configHelp(<code>config.yaml</code>)}</p>
          <pre className="snippet snippet--block">
            <code>
              {"backup:\n  interval_hours: 24\n  targets:\n    - type: local_directory\n      name: server\n      path: /backups\n      keep_last: 7"}
            </code>
          </pre>
          <p>
            {t.thenRestart}{" "}
            <a href={docsUrl("/backup-restore/", locale)} target="_blank" rel="noreferrer">
              {t.moreAboutFolders}
            </a>
          </p>
        </Disclosure>
      </div>
    </Card>
  );
}

function LastPushLine({ lastPush }: { lastPush: VaultPushRecord | null }) {
  const t = useMessages(backupsMessages);
  const locale = useLocale();
  if (!lastPush) {
    return <span className="t-sm t-muted">{t.notCopiedYet}</span>;
  }
  const who = lastPush.trigger === "schedule" ? t.whoSchedule : t.whoRequest;
  if (lastPush.ok) {
    return (
      <span className="row row--wrap">
        <StatusPill tone="ok">{t.copied}</StatusPill>
        <span className="t-sm t-muted" title={exactTime(lastPush.finished_at * 1000)}>
          {formatRelative(lastPush.finished_at, undefined, locale)} ({who})
        </span>
      </span>
    );
  }
  return (
    <span className="stack stack--1">
      <span className="row row--wrap">
        <StatusPill tone="error">{t.failed}</StatusPill>
        <span className="t-sm t-muted">
          {formatRelative(lastPush.finished_at, undefined, locale)} ({who})
        </span>
      </span>
      {lastPush.reason ? <span className="field__error">{lastPush.reason}</span> : null}
    </span>
  );
}

function VaultRemoteForm({
  entry,
  onSaved,
  onCancel,
}: {
  entry: VaultRemoteInfo;
  onSaved: () => void;
  onCancel: () => void;
}) {
  const t = useMessages(backupsMessages);
  const current = entry.remote;
  const [url, setUrl] = useState(current?.url ?? "");
  const [branch, setBranch] = useState(current?.branch ?? "main");
  const [username, setUsername] = useState(
    current && current.username !== GIT_TOKEN_USER ? current.username : "",
  );
  const [token, setToken] = useState("");
  const [saving, setSaving] = useState(false);
  const [error, setError] = useState<string | null>(null);

  async function save() {
    setSaving(true);
    setError(null);
    try {
      await api.saveVaultRemote(entry.vault, {
        url: url.trim(),
        branch: branch.trim() || undefined,
        username: username.trim() || undefined,
        token: token.trim() || undefined,
      });
      onSaved();
    } catch (err) {
      setError(describeApiError(err));
    } finally {
      setSaving(false);
    }
  }

  return (
    <div className="settings-form" data-testid={`vault-remote-form-${entry.vault}`}>
      <LabeledInput
        label={t.repoAddress}
        placeholder="https://github.com/you/notes.git"
        hint={t.repoAddressHint}
        value={url}
        onChange={(event) => setUrl(event.target.value)}
      />
      <LabeledInput
        label={t.branch}
        hint={t.branchHint}
        value={branch}
        onChange={(event) => setBranch(event.target.value)}
      />
      <LabeledInput
        label={t.userName}
        optional
        placeholder={GIT_TOKEN_USER}
        hint={t.userNameHint}
        value={username}
        onChange={(event) => setUsername(event.target.value)}
      />
      <LabeledInput
        label={t.accessToken}
        optional={current?.has_token}
        type="password"
        autoComplete="off"
        placeholder={current?.has_token ? t.tokenStored : ""}
        hint={t.tokenHint(!!current?.has_token)}
        value={token}
        onChange={(event) => setToken(event.target.value)}
      />
      {error ? <p className="field__error">{error}</p> : null}
      <div className="settings-form__actions">
        <Button variant="primary" onClick={() => void save()} disabled={saving || !url.trim()} loading={saving}>
          {saving ? t.saving : t.save}
        </Button>
        <Button onClick={onCancel} disabled={saving}>
          {t.cancel}
        </Button>
      </div>
    </div>
  );
}

/**
 * Issue 438: copy a memory's notes into a Git repository the owner names —
 * for example a private GitHub repository. Only the notes leave palaia (no
 * keys), which is why this may go to a third-party host when a backup may
 * not. Hidden on a hub without a secret store (404): nowhere to keep the
 * token.
 */
function VaultRemotesCard({ scheduled }: { scheduled: boolean }) {
  const toast = useToast();
  const t = useMessages(backupsMessages);
  const [data, setData] = useState<VaultRemotesResponse | null>(null);
  const [hidden, setHidden] = useState(false);
  const [loadError, setLoadError] = useState<string | null>(null);
  const [editing, setEditing] = useState<string | null>(null);
  const [pending, setPending] = useState<Record<string, boolean>>({});
  const [errors, setErrors] = useState<Record<string, string | null>>({});

  const load = useCallback(async () => {
    try {
      setData(await api.listVaultRemotes());
      setLoadError(null);
    } catch (err) {
      if (err instanceof ApiError && err.status === 404) {
        setHidden(true);
        return;
      }
      setLoadError(describeApiError(err));
    }
  }, []);

  useEffect(() => {
    void load();
  }, [load]);

  const somethingPushing = !!data && data.vaults.some((entry) => entry.pushing);
  useEffect(() => {
    if (!somethingPushing) return;
    const timer = window.setTimeout(() => void load(), POLL_INITIAL_MS);
    return () => window.clearTimeout(timer);
  }, [somethingPushing, data, load]);

  async function push(vault: string) {
    setPending((prev) => ({ ...prev, [vault]: true }));
    setErrors((prev) => ({ ...prev, [vault]: null }));
    try {
      await api.pushVault(vault);
      toast.show(t.copiedToGit(vault));
    } catch (err) {
      setErrors((prev) => ({ ...prev, [vault]: describeApiError(err) }));
    } finally {
      setPending((prev) => ({ ...prev, [vault]: false }));
      await load();
    }
  }

  async function decide(vault: string, useFor: "push" | "connector") {
    setPending((prev) => ({ ...prev, [vault]: true }));
    setErrors((prev) => ({ ...prev, [vault]: null }));
    try {
      await api.decideLegacySecret(vault, useFor);
      toast.show(useFor === "push" ? t.copiesAgain(vault) : t.leftForTool);
    } catch (err) {
      setErrors((prev) => ({ ...prev, [vault]: describeApiError(err) }));
    } finally {
      setPending((prev) => ({ ...prev, [vault]: false }));
      await load();
    }
  }

  // Stopping deletes the stored token, so it is confirmed first (issue 1375).
  const [stopping, setStopping] = useState<VaultRemoteInfo | null>(null);

  async function remove(vault: string) {
    setStopping(null);
    setPending((prev) => ({ ...prev, [vault]: true }));
    setErrors((prev) => ({ ...prev, [vault]: null }));
    try {
      await api.removeVaultRemote(vault);
      toast.show(t.noLongerCopied(vault));
    } catch (err) {
      setErrors((prev) => ({ ...prev, [vault]: describeApiError(err) }));
    } finally {
      setPending((prev) => ({ ...prev, [vault]: false }));
      await load();
    }
  }

  if (hidden) return null;

  return (
    <Card data-testid="vault-remotes">
      <CardHeader
        title={t.gitTitle}
        description={t.gitDescription(scheduled)}
      />
      {loadError ? (
        <div className="settings-body">
          <ErrorState title={t.gitLoadFailed} details={loadError} onRetry={() => void load()} />
        </div>
      ) : null}
      {!data && !loadError ? (
        <div className="settings-body">
          <LoadingState label={t.gitLoading} lines={2} />
        </div>
      ) : null}
      {data && data.vaults.length === 0 ? (
        <p className="empty--inline">{t.noMemories}</p>
      ) : null}
      {data && data.vaults.length > 0 ? (
        <ul className="settings-rows">
          {data.vaults.map((entry) => {
            const busy = !!pending[entry.vault] || entry.pushing;
            return (
              <li key={entry.vault} data-testid={`vault-remote-${entry.vault}`}>
                <div className="listrow settings-row--top">
                  <span className="listrow__main stack stack--2">
                    <span className="listrow__title">{entry.vault}</span>
                    {entry.remote ? (
                      <span className="listrow__desc">
                        {t.branchLine(<code>{entry.remote.url}</code>, <code>{entry.remote.branch}</code>)}
                      </span>
                    ) : (
                      <span className="listrow__desc">{t.notCopied}</span>
                    )}
                    {entry.remote && editing !== entry.vault ? (
                      <LastPushLine lastPush={entry.last_push} />
                    ) : null}
                    {entry.legacy_secret ? (
                      <span className="listrow__desc" data-testid={`legacy-secret-${entry.vault}`}>
                        {t.legacyText(<code>{entry.legacy_secret}</code>)}{" "}
                        <Button
                          size="sm"
                          onClick={() => void decide(entry.vault, "push")}
                          disabled={busy}
                        >
                          {t.legacyPush}
                        </Button>{" "}
                        <Button
                          size="sm"
                          onClick={() => void decide(entry.vault, "connector")}
                          disabled={busy}
                        >
                          {t.legacyConnector}
                        </Button>
                      </span>
                    ) : null}
                    {errors[entry.vault] ? (
                      <span className="field__error">{errors[entry.vault]}</span>
                    ) : null}
                  </span>
                  {editing === entry.vault ? null : (
                    <span className="listrow__trail row row--wrap">
                      {entry.remote ? (
                        <>
                          <Button
                            size="sm"
                            onClick={() => void push(entry.vault)}
                            disabled={busy || !entry.registered}
                            loading={busy}
                            aria-label={t.copyNowAria(entry.vault)}
                          >
                            {busy ? t.copying : t.copyNow}
                          </Button>
                          <IconButton
                            title={t.change}
                            onClick={() => setEditing(entry.vault)}
                            disabled={busy}
                          >
                            <EditIcon className="icon" />
                          </IconButton>
                          <Button
                            variant="destructive"
                            size="sm"
                            onClick={() => setStopping(entry)}
                            disabled={busy}
                            aria-label={t.stopCopyingAria(entry.vault)}
                          >
                            {t.stopCopying}
                          </Button>
                        </>
                      ) : entry.registered ? (
                        <Button size="sm" onClick={() => setEditing(entry.vault)}>
                          {t.setUp}
                        </Button>
                      ) : null}
                    </span>
                  )}
                </div>
                {editing === entry.vault ? (
                  <VaultRemoteForm
                    entry={entry}
                    onCancel={() => setEditing(null)}
                    onSaved={() => {
                      setEditing(null);
                      toast.show(t.savedWhere(entry.vault));
                      void load();
                    }}
                  />
                ) : null}
              </li>
            );
          })}
        </ul>
      ) : null}
      <ConfirmDialog
        open={stopping !== null}
        onCancel={() => setStopping(null)}
        onConfirm={() => stopping && void remove(stopping.vault)}
        title={t.stopCopyingTitle(stopping?.vault ?? "")}
        confirmLabel={t.stopCopying}
        destructive
      >
        <p>{t.stopCopyingText}</p>
        {stopping?.remote?.has_token ? <p>{t.stopCopyingToken}</p> : null}
      </ConfirmDialog>
    </Card>
  );
}

export function Backups() {
  const toast = useToast();
  const t = useMessages(backupsMessages);
  const HEADER = (
    <PageHeader
      title={t.title}
      description={t.description}
      back={{ to: "/settings", label: t.settings }}
    />
  );
  const [data, setData] = useState<BackupTargetsResponse | null>(null);
  const [blocked, setBlocked] = useState(false);
  const [loadError, setLoadError] = useState<string | null>(null);
  const [pending, setPending] = useState<Record<string, boolean>>({});
  const [runErrors, setRunErrors] = useState<Record<string, string | null>>({});
  const [mode, setMode] = useState<ModeStatus | null>(null);
  const [setup, setSetup] = useState<SetupStatus | null>(null);
  const [owner, setOwner] = useState<boolean | null>(null);
  const [update, setUpdate] = useState<UpdateCheckResponse | null>(null);
  const [outside, setOutside] = useState<VaultSummary[]>([]);

  // Which memories a backup leaves out. Without an answer the card still
  // says, in "What's included?", that only palaia's data folder is in it.
  useEffect(() => {
    let cancelled = false;
    api
      .listVaults()
      .then((list) => {
        if (!cancelled) setOutside(list.filter((memory) => memory.in_backup === false));
      })
      .catch(() => {});
    return () => {
      cancelled = true;
    };
  }, []);

  const load = useCallback(async () => {
    try {
      setData(await api.listBackupTargets());
      setBlocked(false);
      setLoadError(null);
    } catch (err) {
      if (err instanceof ApiError && err.status === 403) {
        setBlocked(true);
        setLoadError(null);
        return;
      }
      setLoadError(describeApiError(err));
    }
  }, []);

  useEffect(() => {
    let cancelled = false;
    api
      .listBackupTargets()
      .then((next) => {
        if (!cancelled) setData(next);
      })
      .catch((err: unknown) => {
        if (cancelled) return;
        // 403: this dashboard asks nobody to sign in (issue 317) — a state
        // with a fix, not an error.
        if (err instanceof ApiError && err.status === 403) setBlocked(true);
        else setLoadError(describeApiError(err));
      });
    return () => {
      cancelled = true;
    };
  }, []);

  // What the blocked state needs: whether sign-in is already saved, whether
  // palaia can restart itself, whether an owner exists, and which kind of
  // install this is (for the server command). Each is optional.
  useEffect(() => {
    if (!blocked) return;
    let cancelled = false;
    api
      .mode()
      .then((value) => !cancelled && setMode(value))
      .catch(() => {});
    api
      .setupStatus()
      .then((value) => !cancelled && setSetup(value))
      .catch(() => {});
    api
      .ownerAccount()
      .then((value) => !cancelled && setOwner(value.configured))
      .catch(() => {});
    api
      .updateCheck()
      .then((value) => !cancelled && setUpdate(value))
      .catch(() => {});
    return () => {
      cancelled = true;
    };
  }, [blocked]);

  // While a backup is being written — by the schedule, or by a click in
  // another tab — look again every few seconds. Nothing running, nothing polled.
  const somethingRunning =
    !!data && (data.targets.some((target) => target.running) || !!data.schedule?.running);
  useEffect(() => {
    if (!somethingRunning) return;
    const timer = window.setTimeout(() => void load(), POLL_INITIAL_MS);
    return () => window.clearTimeout(timer);
  }, [somethingRunning, data, load]);

  async function run(name: string) {
    setPending((prev) => ({ ...prev, [name]: true }));
    setRunErrors((prev) => ({ ...prev, [name]: null }));
    try {
      const result = await api.runBackupTarget(name);
      toast.show(t.ranBackup(name, result.artifact));
    } catch (err) {
      setRunErrors((prev) => ({ ...prev, [name]: describeApiError(err) }));
    } finally {
      setPending((prev) => ({ ...prev, [name]: false }));
      await load();
    }
  }

  if (loadError && !data) {
    return (
      <div className="stack narrow">
        {HEADER}
        <ErrorState
          title={t.loadFailedTitle}
          details={loadError}
          onRetry={() => {
            setLoadError(null);
            void load();
          }}
        >
          {t.loadFailedText}
        </ErrorState>
      </div>
    );
  }

  if (!data && !blocked) {
    return (
      <div className="stack narrow">
        {HEADER}
        <LoadingState label={t.loading} />
      </div>
    );
  }

  return (
    <div className="stack narrow">
      {HEADER}
      <BackupCard
        data={data}
        blocked={blocked}
        outside={outside}
        mode={mode}
        setup={setup}
        owner={owner}
        deployment={update?.deployment ?? null}
        onTurnedOn={(status) => {
          setMode(status);
          api
            .setupStatus()
            .then(setSetup)
            .catch(() => {});
        }}
      />
      {data ? <BackupPasswordCard onChanged={() => void load()} /> : null}
      {data ? (
        <AutomaticBackupsCard
          data={data}
          pending={pending}
          runErrors={runErrors}
          onRun={(name) => void run(name)}
        />
      ) : null}
      {data ? <VaultRemotesCard scheduled={data.schedule !== null} /> : null}
      {blocked ? (
        <p className="t-sm t-muted">{t.blockedFootnote}</p>
      ) : null}
    </div>
  );
}
