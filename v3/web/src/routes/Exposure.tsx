/**
 * Settings › Access & sign-in (SPEC-205, issues 570 and 571).
 *
 * Three questions, in this order: where palaia can be reached (Private,
 * Cloud, Public — each with what it means for the person choosing it), who
 * has to sign in to this dashboard, and whether AI apps need an access key.
 * The last two used to be one switch labelled "Require sign-in" that in fact
 * controlled AI apps' access keys (`auth_enabled`) while the dashboard's own
 * sign-in (`dashboard.require_sign_in`) had no control at all; they are two
 * rows now, each saying what it changes.
 *
 * Every change is written to config.yaml and applies after a restart; the
 * page says so and offers the restart where palaia can do it itself.
 * Deliberately dashboard-only — no MCP App surface (principles.md §4:
 * access and sign-in change the attack surface).
 */
import { type ReactNode, useEffect, useState } from "react";
import { Link } from "react-router-dom";

import { Button, IconButton } from "../components/Button";
import { Card, CardHeader } from "../components/Card";
import { Callout } from "../components/Callout";
import { ConfirmDialog } from "../components/Dialog";
import { Disclosure } from "../components/Disclosure";
import { ErrorState, LoadingState } from "../components/EmptyState";
import { Segmented, Switch } from "../components/Field";
import { AddressInput } from "../components/RestrictedInput";
import { ListRow } from "../components/ListRow";
import { PageHeader } from "../components/PageHeader";
import { RestartCallout } from "../components/RestartHub";
import { StatusPill, type StatusTone } from "../components/StatusPill";
import { useToast } from "../components/Toast";
import type {
  ChecklistItem,
  ModeChangeRequest,
  ModeStatus,
  SelfTestResult,
  SetupStatus,
  TunnelGuidance,
} from "../lib/api/client";
import { api } from "../lib/api/client";
import { nearbyCode } from "../lib/clipboard";
import { describeApiError } from "../lib/errors";
import {
  isHubMode,
  modeLabel,
  modeOutcome,
  notifyModeChanged,
  privateModeChange,
  type HubMode,
} from "../lib/mode";
import { SEARCH_DEBOUNCE_MS, useDebouncedValue } from "../lib/useDebouncedValue";
import { type Locale, useLocale, useMessages } from "../lib/i18n";
import { copyAndTell } from "../lib/useCopy";
import { exposureMessages } from "./Exposure.messages";
import { cloudStepMessages } from "./onboarding/CloudStep.messages";
import { checkLabels, checkText, failureText } from "./onboarding/selfTestText";
import { CopyIcon } from "../shell/icons";
import "./settings.css";

const MODES: HubMode[] = ["locked", "cloud", "open"];

/** Whether the dashboard asks for sign-in with this configuration: always in
 * Public, otherwise the explicit setting, otherwise what the mode implies
 * (on in Cloud, off in Private) — `admin_session.sign_in_required`. */
function dashboardSignInWanted(status: ModeStatus): boolean {
  if (status.configured_mode === "open") return true;
  if (status.dashboard_require_sign_in !== null) return status.dashboard_require_sign_in;
  return status.configured_mode === "cloud";
}

type ExposureTexts = (typeof exposureMessages)["byLocale"]["en"];

/** The Public-mode checklist's items, in plain words. Unknown items keep the
 * hub's own wording. */
function checklistCopy(
  t: ExposureTexts,
  id: string,
): { title: string; detail: string } | undefined {
  switch (id) {
    case "auth_mandatory":
      return { title: t.itemAuthTitle, detail: t.itemAuthDetail };
    case "rate_limited":
      return { title: t.itemRateTitle, detail: t.itemRateDetail };
    case "tls":
      return { title: t.itemTlsTitle, detail: t.itemTlsDetail };
    case "owner_account":
      return { title: t.itemOwnerTitle, detail: t.itemOwnerDetail };
    default:
      return undefined;
  }
}

function copyText(
  text: string,
  toast: ReturnType<typeof useToast>,
  what: string,
  button: Element,
  t: ExposureTexts,
  locale: Locale,
) {
  void copyAndTell(
    toast,
    text,
    {
      copied: t.copied(what),
      failed: t.copyFailed,
      select: nearbyCode(button),
    },
    locale,
  );
}

function Header() {
  const t = useMessages(exposureMessages);
  return (
    <PageHeader
      title={t.title}
      description={t.description}
      back={{ to: "/settings", label: t.backToSettings }}
    />
  );
}

export function Exposure() {
  const toast = useToast();
  const t = useMessages(exposureMessages);
  const locale = useLocale();
  const [status, setStatus] = useState<ModeStatus | null>(null);
  const [setup, setSetup] = useState<SetupStatus | null>(null);
  const [owner, setOwner] = useState<boolean | null>(null);
  const [loadError, setLoadError] = useState<string | null>(null);
  const [attempt, setAttempt] = useState(0);

  useEffect(() => {
    let cancelled = false;
    api
      .mode()
      .then((body) => {
        if (!cancelled) setStatus(body);
      })
      .catch((err: unknown) => {
        // Issue 378: never sit on a loading state, never guess a mode.
        if (!cancelled) setLoadError(describeApiError(err));
      });
    api
      .setupStatus()
      .then((body) => {
        if (!cancelled) setSetup(body);
      })
      .catch(() => {
        // Restart support is a convenience; without it the page names the command.
      });
    api
      .ownerAccount()
      .then((body) => {
        if (!cancelled) setOwner(body.configured);
      })
      .catch(() => {
        if (!cancelled) setOwner(null);
      });
    return () => {
      cancelled = true;
    };
  }, [attempt]);

  /** Write one change; the hub answers with the new status, or why not. */
  async function change(body: ModeChangeRequest, done: string): Promise<string | null> {
    try {
      const next = await api.changeMode(body);
      setStatus(next);
      if (isHubMode(next.active_mode)) notifyModeChanged(next.active_mode);
      api
        .setupStatus()
        .then(setSetup)
        .catch(() => {});
      toast.show(next.restart_required ? t.restartToApply(done) : done);
      return null;
    } catch (err) {
      return describeApiError(err);
    }
  }

  if (!status) {
    return (
      <div className="stack narrow">
        <Header />
        {loadError ? (
          <ErrorState
            title={t.loadErrorTitle}
            details={loadError}
            onRetry={() => {
              setLoadError(null);
              setAttempt((n) => n + 1);
            }}
          >
            {t.loadErrorBody}
          </ErrorState>
        ) : (
          <LoadingState label={t.loading} />
        )}
      </div>
    );
  }

  const configured = (isHubMode(status.configured_mode) ? status.configured_mode : "locked") as HubMode;
  const dashboardOn = dashboardSignInWanted(status);

  return (
    <div className="stack narrow">
      <Header />

      <Card>
        <div className="settings-summary" data-testid="access-summary">
          <div className="settings-summary__main">
            <p className="settings-summary__title">{modeLabel(configured, locale)}</p>
            <p className="t-sm t-muted">{modeOutcome(configured, locale)}</p>
            <div className="settings-summary__pills">
              <StatusPill tone={dashboardOn ? "ok" : "neutral"}>
                {dashboardOn ? t.dashboardSignInOn : t.dashboardSignInOff}
              </StatusPill>
              <StatusPill tone={status.auth_enabled ? "ok" : "warn"}>
                {status.auth_enabled ? t.pillKeyRequired : t.pillNoKey}
              </StatusPill>
            </div>
          </div>
        </div>
      </Card>

      {status.restart_required ? (
        <RestartCallout supported={setup?.restart_supported ?? false}>
          <p>{t.savedRestart}</p>
        </RestartCallout>
      ) : null}

      <ModeCard status={status} setup={setup} owner={owner} onChange={change} />

      <SignInCard status={status} owner={owner} onChange={change} />
    </div>
  );
}

type ChangeFn = (body: ModeChangeRequest, done: string) => Promise<string | null>;

function ModeCard({
  status,
  setup,
  owner,
  onChange,
}: {
  status: ModeStatus;
  setup: SetupStatus | null;
  owner: boolean | null;
  onChange: ChangeFn;
}) {
  const t = useMessages(exposureMessages);
  const locale = useLocale();
  const configured = (isHubMode(status.configured_mode) ? status.configured_mode : "locked") as HubMode;
  const [draft, setDraft] = useState<HubMode>(configured);
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const [confirmPrivate, setConfirmPrivate] = useState(false);
  // Issue 588: Private alone turns "Require sign-in for this dashboard" off.
  // The switch keeps it as it was, and the sign-in server moves to this
  // dashboard's own address, since the public one answers nothing in Private.
  const keepsSignIn = dashboardSignInWanted(status);
  const origin = window.location.origin;
  const movesSignIn = status.oauth_enabled && status.oauth_issuer !== origin;
  // Issue 1291: an environment variable wins over what this page saves, so
  // the page says so instead of offering a choice that would never apply.
  const fixedBy = status.fixed_by_environment.mode;

  async function apply(body: ModeChangeRequest, done: string) {
    setBusy(true);
    setError(null);
    const problem = await onChange(body, done);
    setBusy(false);
    if (problem) setError(problem);
  }

  return (
    <Card>
      <CardHeader
        title={t.modeCardTitle}
        description={t.modeCardDescription}
      />
      <div className="settings-body">
        {fixedBy ? (
          <Callout tone="info" title={t.modeFixedTitle}>
            {t.modeFixedBody(fixedBy)}
          </Callout>
        ) : null}
        <div className="mode-choice radiocards" role="radiogroup" aria-label={t.accessModeLabel}>
          {MODES.map((mode) => (
            <button
              key={mode}
              type="button"
              role="radio"
              aria-checked={draft === mode}
              disabled={Boolean(fixedBy) && mode !== configured}
              className={["radiocard", draft === mode ? "radiocard--on" : ""].filter(Boolean).join(" ")}
              onClick={() => {
                setDraft(mode);
                setError(null);
              }}
            >
              <span className="radiocard__pick" aria-hidden="true" />
              <span>
                <span className="radiocard__name">{modeLabel(mode, locale)}</span>
                <span className="radiocard__when">
                  {modeOutcome(mode, locale)}
                </span>
                {mode === configured ? (
                  <span className="mode-choice__current">
                    <StatusPill tone="ok">{t.current}</StatusPill>
                  </span>
                ) : null}
              </span>
            </button>
          ))}
        </div>

        {error ? (
          <Callout tone="error" title={t.saveFailed} role="alert">
            {error}
          </Callout>
        ) : null}

        {draft === "locked" && configured !== "locked" ? (
          <div className="row row--wrap">
            <Button variant="primary" loading={busy} onClick={() => setConfirmPrivate(true)}>
              {busy ? t.saving : t.switchToPrivate}
            </Button>
          </div>
        ) : null}

        {draft === "cloud" || draft === "open" ? (
          <PublicAddressSetup
            mode={draft}
            status={status}
            setup={setup}
            busy={busy}
            onApply={(address, tunnel) =>
              void apply(
                {
                  mode: draft,
                  oauth_enabled: true,
                  oauth_issuer: address,
                  public_url: address,
                  ...(tunnel ? { tunnel } : {}),
                },
                draft === "cloud" ? t.cloudSaved : t.publicSaved,
              )
            }
          />
        ) : null}
      </div>
      <ConfirmDialog
        open={confirmPrivate}
        onCancel={() => setConfirmPrivate(false)}
        onConfirm={() => {
          setConfirmPrivate(false);
          void apply(
            privateModeChange({
              keepDashboardSignIn: keepsSignIn,
              signInServerOn: status.oauth_enabled,
              origin,
            }),
            t.privateSaved,
          );
        }}
        title={t.switchPrivateTitle}
        confirmLabel={t.switchToPrivate}
      >
        <p>{t.switchPrivateBody}</p>
        {keepsSignIn ? <p>{owner ? t.keepsOwnerPassword : t.keepsSignIn}</p> : null}
        {movesSignIn ? <p>{t.movesSignIn(status.oauth_issuer, origin)}</p> : null}
      </ConfirmDialog>
    </Card>
  );
}

/** The host part of a valid https address, for the tunnel commands. */
function hostnameOf(address: string, invalid: string | undefined): string {
  if (!address || invalid) return "";
  try {
    return new URL(address).hostname;
  } catch {
    return "";
  }
}

function PublicAddressSetup({
  mode,
  status,
  setup,
  busy,
  onApply,
}: {
  mode: "cloud" | "open";
  status: ModeStatus;
  setup: SetupStatus | null;
  busy: boolean;
  onApply: (address: string, tunnel: "tailscale" | "cloudflared" | "reverse_proxy" | undefined) => void;
}) {
  const t = useMessages(exposureMessages);
  const configuredHere = status.configured_mode === mode;
  const [address, setAddress] = useState(status.public_url ?? setup?.cloud_url_hint ?? "");
  const [kind, setKind] = useState<"tailscale" | "cloudflared" | "reverse_proxy">(
    status.tunnel === "cloudflared" || status.tunnel === "reverse_proxy" ? status.tunnel : "tailscale",
  );
  const [acknowledged, setAcknowledged] = useState(false);

  const trimmed = address.trim().replace(/\/+$/, "");
  const addressError =
    trimmed && !/^https:\/\/[^/\s]+$/.test(trimmed)
      ? t.addressError
      : undefined;
  const ready = Boolean(trimmed) && !addressError && (mode === "cloud" || acknowledged);
  const unchanged =
    configuredHere && trimmed === (status.public_url ?? "").replace(/\/+$/, "") && status.oauth_enabled;

  const hostname = hostnameOf(trimmed, addressError);

  return (
    <div className="stack stack--4" data-testid={`setup-${mode}`}>
      <div className="stack stack--1">
        <p className="t-strong">
          {mode === "cloud" ? t.setUpAddress : t.setUpAddressEverything}
        </p>
        <p className="t-sm t-muted">
          {mode === "cloud" ? t.cloudExplain : t.publicExplain}
        </p>
      </div>

      <AddressInput
        label={t.addressLabel}
        hint={
          setup?.cloud_url_hint && trimmed === setup.cloud_url_hint.replace(/\/+$/, "")
            ? t.addressHintInstall
            : t.addressHint
        }
        problem={() => addressError}
        value={address}
        onValue={setAddress}
        placeholder="https://palaia.your-tailnet.ts.net"
      />

      <Disclosure summary={t.noAddressYet}>
        <TunnelGuide
          mode={mode}
          kind={kind}
          onKind={setKind}
          hostname={hostname}
          cloudPort={setup?.cloud_port ?? 8422}
        />
      </Disclosure>

      {mode === "open" ? (
        <>
          <ChecklistBlock />
          <label className="checkrow">
            <input
              type="checkbox"
              checked={acknowledged}
              onChange={(event) => setAcknowledged(event.target.checked)}
            />
            <span className="t-sm">
              {t.acknowledge}
            </span>
          </label>
        </>
      ) : null}

      <div className="row row--wrap">
        <Button
          variant="primary"
          loading={busy}
          disabled={!ready || unchanged}
          onClick={() => onApply(trimmed, kind)}
        >
          {busy
            ? t.saving
            : unchanged
              ? mode === "cloud"
                ? t.cloudIsSetUp
                : t.publicIsSetUp
              : mode === "cloud"
                ? t.switchToCloud
                : t.switchToPublic}
        </Button>
        <span className="t-sm t-muted">{t.restartsOnce}</span>
      </div>

      {configuredHere && status.public_url ? <SelfTest address={status.public_url} /> : null}
    </div>
  );
}

function TunnelGuide({
  mode,
  kind,
  onKind,
  hostname,
  cloudPort,
}: {
  mode: "cloud" | "open";
  kind: "tailscale" | "cloudflared" | "reverse_proxy";
  onKind: (kind: "tailscale" | "cloudflared" | "reverse_proxy") => void;
  hostname: string;
  cloudPort: number;
}) {
  const toast = useToast();
  const t = useMessages(exposureMessages);
  const locale = useLocale();
  // The guidance is for the mode being set up, which is not the configured
  // one until it is saved: asked for by name, and shown only for the mode
  // and provider it was asked for. Public's commands point at the whole hub;
  // run while switching to Cloud, they would put the dashboard on the
  // internet.
  const [answer, setAnswer] = useState<{ for: string; guidance: TunnelGuidance } | null>(null);
  // Issue 384: one request per pause in typing, the previous one aborted.
  const debouncedHostname = useDebouncedValue(hostname, SEARCH_DEBOUNCE_MS);
  useEffect(() => {
    if (kind === "reverse_proxy") return;
    const controller = new AbortController();
    api
      .tunnelGuidance({ kind, mode, hostname: debouncedHostname || undefined }, controller.signal)
      .then((body) => {
        if (!controller.signal.aborted) setAnswer({ for: `${mode} ${kind}`, guidance: body });
      })
      .catch(() => {
        // No answer: no commands rather than stale or made-up ones.
      });
    return () => controller.abort();
  }, [kind, debouncedHostname, mode]);
  const guidance = answer?.for === `${mode} ${kind}` ? answer.guidance : null;

  return (
    <div className="stack stack--3">
      <Segmented
        ariaLabel={t.howAddressIsMade}
        value={kind}
        onChange={onKind}
        options={[
          { value: "tailscale", label: "Tailscale" },
          { value: "cloudflared", label: "Cloudflare Tunnel" },
          { value: "reverse_proxy", label: t.myOwnProxy },
        ]}
      />
      {kind === "reverse_proxy" ? (
        <p>{t.pointProxy(mode === "cloud" ? String(cloudPort) : "8420")}</p>
      ) : guidance ? (
        <>
          <div className="command-list">
            <span className="command-list__label">{t.runOnServer}</span>
            {guidance.commands.map((command) => (
              <div className="snippet" key={command}>
                <code>{command}</code>
                {command.startsWith("#") ? null : (
                  <IconButton
                    title={t.copy}
                    onClick={(e) =>
                      copyText(command, toast, t.whatCommand, e.currentTarget, t, locale)
                    }
                  >
                    <CopyIcon className="icon" />
                  </IconButton>
                )}
              </div>
            ))}
          </div>
          <p>{guidance.note}</p>
          {guidance.config ? (
            <Disclosure summary={t.showConfiguration}>
              <div className="snippet snippet--block">
                <code>{guidance.config}</code>
              </div>
              <div>
                <IconButton
                  title={t.copyConfiguration}
                  onClick={(e) =>
                    copyText(guidance.config, toast, t.whatConfiguration, e.currentTarget, t, locale)
                  }
                >
                  <CopyIcon className="icon" />
                </IconButton>
              </div>
            </Disclosure>
          ) : null}
        </>
      ) : null}
    </div>
  );
}

function SelfTest({ address }: { address: string }) {
  const t = useMessages(exposureMessages);
  const words = useMessages(cloudStepMessages);
  const labels = checkLabels(words);
  const [result, setResult] = useState<SelfTestResult | null>(null);
  const [testing, setTesting] = useState(false);
  const [error, setError] = useState<string | null>(null);

  async function run() {
    setTesting(true);
    setResult(null);
    setError(null);
    try {
      setResult(await api.selfTest(address));
    } catch (err) {
      // The check itself could not run — never a made-up "unreachable".
      setError(describeApiError(err));
    } finally {
      setTesting(false);
    }
  }

  return (
    <div className="stack stack--3" data-testid="self-test">
      <div className="row row--wrap">
        <Button onClick={() => void run()} loading={testing}>
          {testing ? t.checking : t.checkFromInternet}
        </Button>
        {result ? (
          <StatusPill tone={result.reachable ? "ok" : "error"}>
            {result.reachable ? t.works : t.doesntWorkYet}
          </StatusPill>
        ) : null}
      </div>
      {error ? <p className="field__error">{error}</p> : null}
      {result ? (
        result.checks.length > 0 ? (
          <ul className="check-list">
            {result.checks.map((check) => (
              <li className="check-list__item" key={check.id}>
                <StatusPill tone={check.passed ? "ok" : "error"}>
                  {check.passed ? t.passed : t.failed}
                </StatusPill>
                <span className="check-list__text">
                  <span className="check-list__title">{labels[check.id] ?? check.id}</span>
                  <span className="check-list__detail">{checkText(check, words)}</span>
                </span>
              </li>
            ))}
          </ul>
        ) : result.reachable ? null : (
          <p className="t-sm t-muted">{failureText(result, words)}</p>
        )
      ) : null}
    </div>
  );
}

function ChecklistBlock() {
  const t = useMessages(exposureMessages);
  const [items, setItems] = useState<ChecklistItem[] | null>(null);
  const [error, setError] = useState<string | null>(null);
  const [attempt, setAttempt] = useState(0);

  useEffect(() => {
    let cancelled = false;
    api
      .exposure()
      .then((body) => {
        if (!cancelled) setItems(body.checklist);
      })
      .catch((err: unknown) => {
        if (!cancelled) setError(describeApiError(err));
      });
    return () => {
      cancelled = true;
    };
  }, [attempt]);

  const shown = (items ?? []).filter((item) => item.id !== "dashboard_exposure_acknowledged");

  return (
    <div className="stack stack--2" data-testid="public-checklist">
      <p className="t-strong">{t.checklistTitle}</p>
      {error && !items ? (
        <ErrorState
          title={t.checksErrorTitle}
          details={error}
          onRetry={() => {
            setError(null);
            setAttempt((n) => n + 1);
          }}
        />
      ) : items === null ? (
        <LoadingState label={t.checking} lines={2} />
      ) : (
        <ul className="check-list">
          {shown.map((item) => {
            const copy = checklistCopy(t, item.id) ?? { title: item.title, detail: item.detail };
            const tone: StatusTone = !item.auto ? "neutral" : item.passed ? "ok" : "error";
            const word = !item.auto ? t.wordCheckYourself : item.passed ? t.wordDone : t.wordNotYet;
            return (
              <li className="check-list__item" key={item.id}>
                <StatusPill tone={tone}>{word}</StatusPill>
                <span className="check-list__text">
                  <span className="check-list__title">{copy.title}</span>
                  <span className="check-list__detail">{copy.detail}</span>
                </span>
              </li>
            );
          })}
        </ul>
      )}
    </div>
  );
}

function SignInCard({
  status,
  owner,
  onChange,
}: {
  status: ModeStatus;
  owner: boolean | null;
  onChange: ChangeFn;
}) {
  const t = useMessages(exposureMessages);
  const [busy, setBusy] = useState<"keys" | "dashboard" | null>(null);
  const [error, setError] = useState<{ row: "keys" | "dashboard"; text: string } | null>(null);
  const [confirmKeysOff, setConfirmKeysOff] = useState(false);

  const isPublic = status.configured_mode === "open";
  const keysFixedBy = status.fixed_by_environment.auth_enabled;
  const dashboardOn = dashboardSignInWanted(status);
  // Turning the dashboard's sign-in on needs an owner account to sign in
  // with; without one the gate would stay open (admin_session.py).
  const needsOwner = !dashboardOn && owner === false;

  async function run(row: "keys" | "dashboard", body: ModeChangeRequest, done: string) {
    setBusy(row);
    setError(null);
    const problem = await onChange(body, done);
    setBusy(null);
    if (problem) setError({ row, text: problem });
  }

  function setDashboard(on: boolean) {
    const body: ModeChangeRequest = { dashboard_require_sign_in: on };
    if (on && !status.oauth_enabled) {
      // The sign-in page is served by palaia's sign-in server; switch it on
      // for this dashboard's own address (the same call setup makes).
      body.oauth_enabled = true;
      body.oauth_issuer = status.oauth_issuer ?? window.location.origin;
    }
    void run(
      "dashboard",
      body,
      on ? t.dashboardTurnedOn : t.dashboardTurnedOff,
    );
  }

  let keysNote: ReactNode = null;
  if (error?.row === "keys") {
    keysNote = <p className="field__error">{error.text}</p>;
  } else if (keysFixedBy) {
    keysNote = (
      <Callout tone="info" title={t.keysFixedTitle}>
        {t.modeFixedBody(keysFixedBy)}
      </Callout>
    );
  }
  let dashboardNote: ReactNode = null;
  if (error?.row === "dashboard") {
    dashboardNote = <p className="field__error">{error.text}</p>;
  } else if (needsOwner) {
    dashboardNote = (
      <Callout
        tone="info"
        title={t.createOwnerFirst}
        actions={
          <Link className="btn btn--sm" to="/onboarding?step=account">
            {t.continueSetup}
          </Link>
        }
      >
        {t.ownerPasswordNote}
      </Callout>
    );
  }

  return (
    <Card>
      <CardHeader title={t.signInTitle} />
      <ListRow
        setting
        labelId="row-dashboard-sign-in"
        title={t.dashboardRowTitle}
        description={
          isPublic
            ? t.dashboardAlwaysOn
            : dashboardOn
              ? t.dashboardOnDescription
              : t.dashboardOffDescription
        }
        trailing={
          <Switch
            checked={dashboardOn}
            onChange={setDashboard}
            disabled={isPublic || needsOwner || busy !== null}
            labelledBy="row-dashboard-sign-in"
          />
        }
      />
      {dashboardNote ? <div className="setting-note">{dashboardNote}</div> : null}
      <ListRow
        setting
        labelId="row-access-keys"
        title={t.keysRowTitle}
        description={
          status.auth_enabled
            ? t.keysOnDescription
            : status.oauth_enabled
              ? t.keysOffOauthDescription
              : t.keysOffDescription
        }
        trailing={
          <Switch
            checked={status.auth_enabled}
            onChange={(on) => {
              if (on) {
                void run("keys", { auth_enabled: true }, t.keysTurnedOn);
              } else {
                setConfirmKeysOff(true);
              }
            }}
            disabled={busy !== null || Boolean(keysFixedBy)}
            labelledBy="row-access-keys"
          />
        }
      />
      {keysNote ? <div className="setting-note">{keysNote}</div> : null}
      <ListRow
        title={t.ownerAccount}
        description={
          owner === null
            ? t.ownerUnknown
            : owner
              ? t.ownerSetUpDescription
              : t.ownerNotSetUp
        }
        trailing={
          owner === false ? (
            <Link className="btn btn--sm" to="/onboarding?step=account">
              {t.setUp}
            </Link>
          ) : owner ? (
            <StatusPill tone="ok">{t.ownerIsSetUp}</StatusPill>
          ) : null
        }
      />
      <ConfirmDialog
        open={confirmKeysOff}
        onCancel={() => setConfirmKeysOff(false)}
        onConfirm={() => {
          setConfirmKeysOff(false);
          void run("keys", { auth_enabled: false }, t.keysTurnedOff);
        }}
        title={t.keysOffTitle}
        confirmLabel={t.keysOffConfirm}
        destructive
      >
        <p>
          {status.oauth_enabled ? t.keysOffBodyOauth : t.keysOffBody}
        </p>
      </ConfirmDialog>
    </Card>
  );
}
