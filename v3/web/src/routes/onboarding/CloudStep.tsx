/**
 * Cloud access (issues 561, 566, 567): one public HTTPS address for the
 * AI connection only — palaia's cloud entry — while this dashboard stays on
 * the private network. Three states, all read from the hub:
 *
 * 1. Not turned on: the public address (prefilled when the installer set up
 *    Tailscale Funnel) and one button that writes mode, sign-in and address.
 * 2. Turned on, not active: one restart — done here where the hub can
 *    restart itself. Sign-in follows, then the wizard resumes.
 * 3. Active: the hub checks its own public address the way ChatGPT and
 *    Claude do (the self-test) and shows each result, worded here in the
 *    page's language from the hub's result codes (issue 734).
 */
import { useEffect, useRef, useState } from "react";

import { Button } from "../../components/Button";
import { Callout } from "../../components/Callout";
import { Disclosure } from "../../components/Disclosure";
import { AddressInput } from "../../components/RestrictedInput";
import { RestartButton } from "../../components/RestartHub";
import { StatusPill } from "../../components/StatusPill";
import { StepperPanel } from "../../components/Stepper";
import type { SelfTestResult, SetupStatus, TunnelGuidance } from "../../lib/api/client";
import { api } from "../../lib/api/client";
import { describeApiError } from "../../lib/errors";
import { useLocale, useMessages } from "../../lib/i18n";
import { ArrowRightIcon } from "../../shell/icons";
import { cloudStepMessages } from "./CloudStep.messages";
import { RestartByHand } from "./RestartByHand";
import { CommandSnippet } from "../settings/UpdateInstructions";
import { checkLabels, checkText, failureText } from "./selfTestText";

/** palaia's installer line as get-palaia.sh's header documents it, with
 * PALAIA_CLOUD=1 (test_install_skill_drift.py pins it). Run again on a server
 * that is on the tailnet already, it keeps the data and turns on Tailscale
 * Funnel for the cloud entry (127.0.0.1:8422, the AI connection only), then
 * restarts palaia with the new address as its hint — no shell needed on the
 * assistant's side, the provider's web console is enough (issue 649). The
 * plain line would keep a server private that was set up "Keep it private"
 * or with PALAIA_CLOUD=0: the installer remembers that choice. */
const INSTALLER_LINE = "curl -fsSL https://get.palaia.ai | PALAIA_CLOUD=1 sh";

export function CloudStep({
  status,
  refresh,
  onDone,
}: {
  status: SetupStatus;
  refresh: () => Promise<SetupStatus | null>;
  onDone: () => Promise<void>;
}) {
  const turnedOn = status.configured_mode === "cloud" && status.configured_sign_in;
  const active = status.mode === "cloud" && status.sign_in_active;

  async function skip() {
    await api.updateSetup({ skipped: [...status.skipped, "cloud"] });
    await onDone();
  }

  if (active && !status.restart_required) {
    // Cloud mode is on; the step completes once the self-test passes.
    return <CloudCheck status={status} refresh={refresh} onDone={onDone} />;
  }
  if (turnedOn) return <CloudRestart status={status} />;
  return <CloudTurnOn status={status} refresh={refresh} onSkip={skip} />;
}

/** Issue 1395: Docker Desktop, started without the port a tunnel points at.
 * The first command checks that the port is free (issue 1431). */
function PortClosed({ commands }: { commands: string[] }) {
  const t = useMessages(cloudStepMessages);
  return (
    <Callout tone="warn" title={t.portClosedTitle}>
      <div className="stack stack--2">
        <p>{t.portClosedText}</p>
        <ol className="stack stack--2">
          {commands.map((command, index) => (
            <li key={command}>
              <CommandSnippet command={command} label={t.portClosedCopy(index + 1)} />
            </li>
          ))}
        </ol>
        <p>{t.portClosedAdapt}</p>
      </div>
    </Callout>
  );
}

function CloudTurnOn({
  status,
  refresh,
  onSkip,
}: {
  status: SetupStatus;
  refresh: () => Promise<SetupStatus | null>;
  onSkip: () => Promise<void>;
}) {
  const t = useMessages(cloudStepMessages);
  const locale = useLocale();
  const hint = status.cloud_url_hint;
  const [address, setAddress] = useState(status.public_url ?? hint ?? "");
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const [guidance, setGuidance] = useState<TunnelGuidance | null>(null);

  const trimmed = address.trim().replace(/\/+$/, "");
  const addressError =
    trimmed && !/^https:\/\/[^/\s]+$/.test(trimmed) ? t.addressError : undefined;

  // The commands for "I don't have an address yet"; without them the
  // section still names the port to point a tunnel at.
  useEffect(() => {
    if (hint) return;
    let cancelled = false;
    api
      // For Cloud by name: the hub otherwise answers for the configured
      // mode, which on a hub set to Public is the whole hub.
      .tunnelGuidance({ kind: "tailscale", mode: "cloud" })
      .then((next) => {
        if (!cancelled) setGuidance(next);
      })
      .catch(() => undefined);
    return () => {
      cancelled = true;
    };
  }, [hint]);

  async function turnOn() {
    setBusy(true);
    setError(null);
    try {
      await api.changeMode({
        mode: "cloud",
        oauth_enabled: true,
        oauth_issuer: trimmed,
        public_url: trimmed,
        tunnel: hint && trimmed === hint.replace(/\/+$/, "") ? "tailscale" : undefined,
      });
      await refresh();
    } catch (err) {
      setError(describeApiError(err, locale));
    } finally {
      setBusy(false);
    }
  }

  return (
    <form
      onSubmit={(event) => {
        event.preventDefault();
        if (trimmed && !addressError && !busy) void turnOn();
      }}
    >
      <StepperPanel
        title={t.turnOnTitle}
        description={t.turnOnText}
        back={
          <Button variant="secondary" onClick={() => void onSkip()} disabled={busy}>
            {t.notNow}
          </Button>
        }
        primary={
          <Button
            type="submit"
            variant="primary"
            size="lg"
            loading={busy}
            disabled={!trimmed || Boolean(addressError)}
          >
            {t.turnOn}
            <ArrowRightIcon className="icon--sm" />
          </Button>
        }
      >
        <div className="stack stack--4">
          {status.cloud_port_commands ? (
            <PortClosed commands={status.cloud_port_commands} />
          ) : null}
          <AddressInput
            label={t.publicAddress}
            hint={hint ? t.hintFromInstall : t.hintManual}
            problem={() => addressError}
            value={address}
            onValue={setAddress}
            placeholder={t.addressPlaceholder}
            required
          />
          {!hint ? (
            <Disclosure summary={t.noAddressYet}>
                <div className="stack stack--2">
                  <p>{t.runOnce(<code>.ts.net</code>)}</p>
                  {guidance
                    ? guidance.commands.map((command) => (
                        <div className="snippet snippet--wrap" key={command}>
                          <code>{command}</code>
                        </div>
                      ))
                    : null}
                  <p>{t.noTerminal}</p>
                  <div className="snippet snippet--wrap">
                    <code>{INSTALLER_LINE}</code>
                  </div>
                  <p className="t-sm t-muted">
                    {t.cantOpenLink(<code>login.tailscale.com</code>)}
                  </p>
                  <p className="t-sm t-muted">
                    {t.cloudflare(<code>{`http://127.0.0.1:${status.cloud_port ?? 8422}`}</code>)}
                  </p>
                </div>
            </Disclosure>
          ) : null}
          <p className="t-sm t-muted">{t.restartsOnce}</p>
          {error ? <p className="field__error">{error}</p> : null}
        </div>
      </StepperPanel>
    </form>
  );
}

function CloudRestart({ status }: { status: SetupStatus }) {
  const t = useMessages(cloudStepMessages);
  return (
    <StepperPanel
      title={t.restartTitle}
      description={t.restartText(
        <strong>{status.configured_issuer ?? status.public_url ?? t.yourPublicAddress}</strong>,
      )}
      primary={
        status.restart_supported ? <RestartButton variant="primary" confirm={false} /> : null
      }
    >
      {status.restart_supported ? null : <RestartByHand />}
    </StepperPanel>
  );
}

/** A new public address (Tailscale Funnel, a fresh tunnel) can take a few
 * minutes before it answers. The step keeps checking by itself this often,
 * for this long, before it asks the person to look. */
const RECHECK_EVERY_MS = 10_000;
const RECHECK_FOR_MS = 180_000;

function CloudCheck({
  status,
  refresh,
  onDone,
}: {
  status: SetupStatus;
  refresh: () => Promise<SetupStatus | null>;
  onDone: () => Promise<void>;
}) {
  const t = useMessages(cloudStepMessages);
  const locale = useLocale();
  const labels = checkLabels(t);
  const [result, setResult] = useState<SelfTestResult | null>(null);
  const [error, setError] = useState<string | null>(null);
  // Each check has a number; `attempt` asks for one, `finished` is the
  // last one that answered, so "checking" needs no state of its own.
  const [attempt, setAttempt] = useState(0);
  const [finished, setFinished] = useState(-1);
  const [autoRecheck, setAutoRecheck] = useState(false);
  const since = useRef(0);
  const address = status.public_url ?? status.issuer ?? "";
  const checking = finished !== attempt;

  function check() {
    since.current = 0;
    setAttempt((n) => n + 1);
  }

  // Checked when the step opens and again every few seconds while the
  // address does not answer yet; "Check again" starts a new round.
  useEffect(() => {
    if (!address) return;
    let cancelled = false;
    let timer = 0;
    if (since.current === 0) since.current = Date.now();
    api
      .selfTest(address)
      .then((next) => {
        if (cancelled) return;
        const again = !next.reachable && Date.now() - since.current < RECHECK_FOR_MS;
        setResult(next);
        setError(null);
        setAutoRecheck(again);
        setFinished(attempt);
        void refresh();
        if (again) timer = window.setTimeout(() => setAttempt((n) => n + 1), RECHECK_EVERY_MS);
      })
      .catch((err: unknown) => {
        if (cancelled) return;
        setError(describeApiError(err, locale));
        setAutoRecheck(false);
        setFinished(attempt);
      });
    return () => {
      cancelled = true;
      window.clearTimeout(timer);
    };
  }, [address, refresh, attempt, locale]);

  const works = Boolean(result?.reachable);
  return (
    <StepperPanel
      title={works ? t.worksTitle : t.checkingTitle}
      description={t.checkText(<strong>{address}</strong>)}
      back={
        <Button variant="secondary" onClick={check} loading={checking}>
          {checking ? t.checking : t.checkAgain}
        </Button>
      }
      primary={
        <Button variant="primary" size="lg" onClick={() => void onDone()} disabled={!works}>
          {t.continue}
          <ArrowRightIcon className="icon--sm" />
        </Button>
      }
    >
      <ul className="ob__checks" aria-busy={checking && !result ? "true" : undefined}>
        {(result?.checks ?? []).map((item) => (
          <li key={item.id}>
            <span className="grow">
              <span className="ob__check-name">{labels[item.id] ?? item.id}</span>
              <span className="t-sm t-muted">{checkText(item, t)}</span>
            </span>
            <StatusPill tone={item.passed ? "ok" : "warn"}>
              {item.passed ? t.passed : t.notYet}
            </StatusPill>
          </li>
        ))}
        {checking && !result ? <li className="t-muted">{t.checking}</li> : null}
      </ul>
      {result && !works && autoRecheck ? (
        <Callout tone="info" title={t.notReachableTitle} role="status">
          <p>{t.notReachableText}</p>
        </Callout>
      ) : null}
      {result && !works && !autoRecheck ? (
        <Callout tone="warn" title={t.notWorkingTitle} role="status">
          <p>{failureText(result, t)}</p>
        </Callout>
      ) : null}
      {result && !works && status.cloud_port_commands ? (
        <PortClosed commands={status.cloud_port_commands} />
      ) : null}
      {error ? <p className="field__error">{error}</p> : null}
    </StepperPanel>
  );
}
