/**
 * The first-run setup (SPEC-110 deliverable #1, reworked for issues 559, 561,
 * 562, 563 and 565 after the 2026-10-23 installation test; design 570).
 *
 * One forward journey, in the order the hub needs it:
 *
 *   How you'll use palaia → Your first memory → Your account →
 *   Cloud access (cloud goal only) → Connect an AI app → Done
 *
 * - Every step's state comes from `/api/setup` (the hub), so a reload, a
 *   restart or another browser resume at the first open step; a ticked step
 *   is one the hub confirms.
 * - The goal comes first, because it decides what the rest means: the usual
 *   shared hub (cloud: ChatGPT and Claude connect over a public HTTPS
 *   address and sign in; the dashboard stays private) or private only.
 * - The memory comes before the account and cloud access, because the
 *   sign-in server grants access to memories and has nothing to grant
 *   without one — the order that sent the 2026-10-23 tester back from step
 *   4 to step 1.
 * - Turning cloud access on needs one restart; the wizard says so before,
 *   restarts the hub itself where it can, and continues here after the
 *   sign-in that follows.
 * - It speaks the browser's language, German or English (issue 704): its
 *   texts are in `Onboarding.messages.tsx` and the step files' catalogs.
 */
import { type MouseEvent, useEffect, useMemo, useState } from "react";
import { useNavigate, useSearchParams } from "react-router-dom";

import { Button } from "../../components/Button";
import { Callout } from "../../components/Callout";
import { Disclosure } from "../../components/Disclosure";
import { Field, Input } from "../../components/Field";
import { RestartButton, RestartCallout } from "../../components/RestartHub";
import { StatusPill } from "../../components/StatusPill";
import { Stepper, StepperPanel, type StepperStep } from "../../components/Stepper";
import type { ModelView, SetupStatus } from "../../lib/api/client";
import { ApiError, api } from "../../lib/api/client";
import { nearbyCode } from "../../lib/clipboard";
import { describeApiError } from "../../lib/errors";
import { browserLocale, useLocale, useMessages } from "../../lib/i18n";
import { LocaleProvider } from "../../lib/LocaleProvider";
import { privateModeChange } from "../../lib/mode";
import { suggestPassword } from "../../lib/password";
import { useSetupStatus } from "../../lib/setup";
import { useCopy } from "../../lib/useCopy";
import { ArrowRightIcon, CopyIcon } from "../../shell/icons";
import { CloudStep } from "./CloudStep";
import { ConnectStep } from "./ConnectStep";
import { ConsolidationStep } from "./ConsolidationStep";
import { consolidationStepMessages } from "./ConsolidationStep.messages";
import { ModelStep } from "./ModelStep";
import { onboardingMessages } from "./Onboarding.messages";
import { RestartByHand } from "./RestartByHand";
import "./onboarding.css";
import {
  consolidationOpen,
  firstOpenStep,
  goalOf,
  type Goal,
  isStepOf,
  type ModelAnswer,
  signInPending,
  type StepId,
  stepViews,
} from "./steps";

const MIN_PASSWORD_LENGTH = 12;
const VAULT_KEY_RE = /^[a-z0-9][a-z0-9-]*$/;

export interface StepProps {
  status: SetupStatus;
  onDone: () => Promise<void>;
}

/** The setup in the browser's language: German or English. */
export function Onboarding() {
  const [locale] = useState(() => browserLocale());
  return (
    <LocaleProvider locale={locale}>
      <Setup />
    </LocaleProvider>
  );
}

function Setup() {
  const navigate = useNavigate();
  const [params] = useSearchParams();
  const t = useMessages(onboardingMessages);
  const locale = useLocale();
  const { status, error, refresh } = useSetupStatus(3000);
  // Setup has no shell around it, so it names its own tab; without this the
  // tab keeps the title of the page that redirected here.
  useEffect(() => {
    document.title = t.documentTitle;
  }, [t]);
  // The step on screen. It starts at the step a link asked for
  // (`/onboarding?step=account`, e.g. from Backups — the step list is hidden
  // on phones, so a link is the only way back to a skipped step there), else
  // at the first open one, and moves only when the person moves (Continue,
  // the step list): a status poll that finds a step done must not pull the
  // page away from the result they are reading.
  const [pinned, setPinned] = useState<StepId | "done" | null>(null);
  // SPEC-701: the model choice, read once; `null` on a hub without it
  // (no model step then), `undefined` until it answered.
  const [model, setModel] = useState<ModelView | null | undefined>(undefined);
  useEffect(() => {
    let cancelled = false;
    api
      .model()
      .then((answer) => {
        if (!cancelled) setModel(answer);
      })
      .catch(() => {
        if (!cancelled) setModel(null);
      });
    return () => {
      cancelled = true;
    };
  }, []);

  const views = useMemo(
    () => (status ? stepViews(status, modelAnswer(model)) : []),
    [status, model],
  );
  const open = status ? firstOpenStep(views) : null;
  if (status && model !== undefined && pinned === null) {
    const asked = params.get("step");
    setPinned(isStepOf(views, asked) ? asked : (open ?? "done"));
  }
  // Setup cannot be finished while a memory's tidy-up is unanswered, so the
  // last screen is not shown then (the hub refuses `completed` as well).
  const mustAnswer = status !== null && consolidationOpen(status);
  const pinnedOrOpen: StepId | "done" = pinned ?? open ?? "done";
  const current: StepId | "done" =
    pinnedOrOpen === "done" && mustAnswer ? "consolidation" : pinnedOrOpen;
  /** Why the hub refused to finish the setup (409), in its own words. */
  const [finishRefusal, setFinishRefusal] = useState<string | null>(null);
  const tConsolidation = useMessages(consolidationStepMessages);

  /** Setup is finished once the hub says so: the app shell sends anyone
   * whose setup is not finished back here, so this is saved before leaving
   * for any page of the app. */
  async function finish(to = "/") {
    try {
      await api.updateSetup({ completed: true });
    } catch (err) {
      // 409: a memory's tidy-up is still unanswered. Say what the hub says
      // and go to the step that needs the answer.
      if (err instanceof ApiError && err.status === 409) {
        setFinishRefusal(describeApiError(err, locale));
        const latest = await refresh();
        if (latest && consolidationOpen(latest)) setPinned("consolidation");
        return;
      }
      throw err;
    }
    navigate(to, { replace: true });
  }

  // A saved change waits for a restart, and the step on screen has no
  // restart of its own (cloud access and a private account's sign-in do).
  const restartHere =
    status !== null &&
    status.restart_required &&
    current !== "cloud" &&
    !(current === "account" && signInPending(status));

  async function next(latestModel: ModelView | null | undefined = model) {
    const latest = await refresh();
    if (latest) setPinned(firstOpenStep(stepViews(latest, modelAnswer(latestModel))) ?? "done");
  }

  const index = current === "done" ? views.length : views.findIndex((v) => v.id === current);
  const stepNames: Record<StepId, string> = {
    goal: t.stepGoal,
    memory: t.stepMemory,
    account: t.stepAccount,
    cloud: t.stepCloud,
    connect: t.stepConnect,
    model: t.stepModel,
    consolidation: t.stepConsolidation,
  };
  const steps: StepperStep[] = [
    ...views.map((view, i) => ({
      id: view.id,
      label: stepNames[view.id],
      state:
        i === index
          ? ("current" as const)
          : view.state === "done"
            ? ("done" as const)
            : view.state === "skipped"
              ? ("skipped" as const)
              : view.state === "attention"
                ? ("attention" as const)
                : ("todo" as const),
    })),
    { id: "done", label: t.stepDone, state: current === "done" ? "current" : "todo" },
  ];

  return (
    <Stepper
      steps={steps}
      currentIndex={index}
      onSelect={(i) => setPinned(i < views.length ? views[i]!.id : "done")}
      barEnd={
        status && !mustAnswer ? (
          <Button variant="plain" size="sm" onClick={() => void finish()}>
            {t.leaveSetup}
          </Button>
        ) : null
      }
    >
      {!status || model === undefined ? (
        <StepperPanel title={error ? t.cantReach : t.loading}>
          {error ? (
            <Callout tone="error" title={t.noAnswerTitle}>
              <p>{t.triesAgain(describeApiError(error, locale))}</p>
            </Callout>
          ) : null}
        </StepperPanel>
      ) : (
        <div className="ob__main">
          {status.problems.length > 0 ? (
            <div className="ob__problems">
              {status.problems.map((problem) => (
                <Callout key={problem} tone="warn" title={t.needsALook} role="status">
                  <p>{problem}</p>
                </Callout>
              ))}
            </div>
          ) : null}
          {finishRefusal ? (
            <div className="ob__problems">
              <Callout tone="warn" title={tConsolidation.finishRefused} role="alert">
                <p>{finishRefusal}</p>
              </Callout>
            </div>
          ) : null}
          {restartHere ? (
            <div className="ob__problems">
              <RestartCallout supported={status.restart_supported}>
                {goalOf(status) === "private" && status.mode !== "locked" ? (
                  <p>{t.stillReachable}</p>
                ) : null}
              </RestartCallout>
            </div>
          ) : null}
          {current === "goal" ? <GoalStep status={status} onDone={next} /> : null}
          {current === "memory" ? <MemoryStep status={status} onDone={next} /> : null}
          {current === "account" ? <AccountStep status={status} onDone={next} /> : null}
          {current === "cloud" ? (
            <CloudStep status={status} refresh={refresh} onDone={next} />
          ) : null}
          {current === "connect" ? (
            <ConnectStep
              status={status}
              onDone={next}
              onWantCloud={async () => {
                await api.updateSetup({ goal: "cloud" });
                await refresh();
                setPinned("cloud");
              }}
            />
          ) : null}
          {current === "model" && model ? (
            <ModelStep
              status={status}
              model={model}
              onDone={async (saved) => {
                setModel(saved);
                await next(saved);
              }}
            />
          ) : null}
          {current === "consolidation" ? (
            <ConsolidationStep
              status={status}
              onDone={async () => {
                setFinishRefusal(null);
                await next();
              }}
            />
          ) : null}
          {current === "done" ? <DoneStep status={status} onFinish={finish} /> : null}
        </div>
      )}
    </Stepper>
  );
}

function modelAnswer(model: ModelView | null | undefined): ModelAnswer | null {
  return model ? { chosen: model.choice !== "none" } : null;
}

function ContinueButton({ onClick, label }: { onClick: () => void; label?: string }) {
  const t = useMessages(onboardingMessages);
  return (
    <Button variant="primary" size="lg" onClick={onClick}>
      {label ?? t.continue}
      <ArrowRightIcon className="icon--sm" />
    </Button>
  );
}

// --------------------------------------------------------------------- goal

function GoalStep({ status, onDone }: StepProps) {
  const t = useMessages(onboardingMessages);
  const locale = useLocale();
  const goals: { goal: Goal; title: string; recommended?: boolean; text: string }[] = [
    { goal: "cloud", title: t.goalCloudTitle, recommended: true, text: t.goalCloudText },
    { goal: "private", title: t.goalPrivateTitle, text: t.goalPrivateText },
  ];
  const [goal, setGoal] = useState<Goal>(goalOf(status));
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<string | null>(null);
  // Private means nothing reaches palaia from the internet: choosing it
  // turns saved cloud (or public) access off too — the change Settings ›
  // Access & sign-in › Switch to Private makes — never silently leaves it on
  // behind a wizard that no longer shows it. With an account, the dashboard
  // keeps asking for its password, as a private setup with an account does
  // (Private alone would stop asking), and the sign-in server moves to this
  // dashboard's address (issue 588).
  const turnsInternetOff = goal === "private" && status.configured_mode !== "locked";

  async function save() {
    setBusy(true);
    setError(null);
    try {
      if (turnsInternetOff) {
        await api.changeMode(
          privateModeChange({
            keepDashboardSignIn: status.owner_configured,
            signInServerOn: status.configured_sign_in,
            origin: window.location.origin,
          }),
        );
      }
      await api.updateSetup({ goal });
      await onDone();
    } catch (err) {
      setError(describeApiError(err, locale));
    } finally {
      setBusy(false);
    }
  }

  return (
    <StepperPanel
      title={t.goalTitle}
      description={t.goalDescription}
      primary={
        <Button variant="primary" size="lg" loading={busy} onClick={() => void save()}>
          {t.continue}
          <ArrowRightIcon className="icon--sm" />
        </Button>
      }
    >
      <div className="radiocards" role="radiogroup" aria-label={t.stepGoal}>
        {goals.map((card) => (
          <button
            type="button"
            role="radio"
            aria-checked={goal === card.goal}
            key={card.goal}
            className={["radiocard", goal === card.goal ? "radiocard--on" : ""]
              .filter(Boolean)
              .join(" ")}
            onClick={() => setGoal(card.goal)}
          >
            <span className="radiocard__pick" />
            <span className="grow">
              <span className="row row--wrap">
                <span className="radiocard__name">{card.title}</span>
                {card.recommended ? <StatusPill tone="info">{t.recommended}</StatusPill> : null}
              </span>
              <span className="radiocard__when">{card.text}</span>
            </span>
          </button>
        ))}
      </div>
      {turnsInternetOff ? (
        <Callout tone="warn" title={t.internetOffTitle}>
          <p>{t.internetOffText}</p>
        </Callout>
      ) : null}
      {error ? <p className="field__error">{error}</p> : null}
    </StepperPanel>
  );
}

// ------------------------------------------------------------------- memory

function MemoryStep({ status, onDone }: StepProps) {
  const t = useMessages(onboardingMessages);
  const locale = useLocale();
  const [key, setKey] = useState("work");
  const [purpose, setPurpose] = useState("");
  const [path, setPath] = useState("");
  const [template, setTemplate] = useState(false);
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<string | null>(null);

  if (status.vaults.length > 0) {
    return (
      <StepperPanel
        title={t.memoryReadyTitle}
        description={
          status.vaults.length === 1
            ? t.memoryReadyOne(status.vaults[0]!)
            : t.memoryReadyMany(status.vaults.length)
        }
        primary={<ContinueButton onClick={() => void onDone()} />}
      />
    );
  }

  const keyError = key && !VAULT_KEY_RE.test(key) ? t.keyError : undefined;

  async function create() {
    setBusy(true);
    setError(null);
    try {
      await api.createVault({
        key,
        purpose: purpose.trim() || undefined,
        path: path.trim() || undefined,
        template,
      });
      await onDone();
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
        if (key && !keyError && !busy) void create();
      }}
    >
      <StepperPanel
        title={t.memoryTitle}
        description={t.memoryDescription}
        primary={
          <Button
            type="submit"
            variant="primary"
            size="lg"
            loading={busy}
            disabled={!key || Boolean(keyError)}
          >
            {t.createMemory}
            <ArrowRightIcon className="icon--sm" />
          </Button>
        }
      >
        <div className="stack stack--4">
          <Field label={t.nameLabel} hint={t.nameHint} error={keyError}>
            <Input
              value={key}
              onChange={(e) => setKey(e.target.value.toLowerCase().replace(/\s+/g, "-"))}
              required
              autoComplete="off"
            />
          </Field>
          <Field label={t.purposeLabel} optional hint={t.purposeHint}>
            <Input
              value={purpose}
              onChange={(e) => setPurpose(e.target.value)}
              placeholder={t.purposePlaceholder}
            />
          </Field>
          <Disclosure summary={t.moreOptions}>
            <div className="stack stack--4">
              <Field label={t.folderLabel} optional hint={t.folderHint}>
                <Input value={path} onChange={(e) => setPath(e.target.value)} />
              </Field>
              <label className="checkrow">
                <input
                  type="checkbox"
                  checked={template}
                  onChange={(e) => setTemplate(e.target.checked)}
                />
                <span>
                  {t.exampleNotes} <span className="t-muted">{t.exampleNotesNote}</span>
                </span>
              </label>
            </div>
          </Disclosure>
          <p className="t-sm t-muted">{t.history}</p>
          {error ? <p className="field__error">{error}</p> : null}
        </div>
      </StepperPanel>
    </form>
  );
}

// ------------------------------------------------------------------ account

function AccountStep({ status, onDone }: StepProps) {
  const t = useMessages(onboardingMessages);
  const locale = useLocale();
  const goal = goalOf(status);
  const [name, setName] = useState("");
  const [password, setPassword] = useState("");
  const [confirm, setConfirm] = useState("");
  // The password this page suggested, shown while both fields still hold it.
  const [suggested, setSuggested] = useState<string | null>(null);
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const copy = useCopy();

  const pending = signInPending(status);

  if (status.owner_configured && !pending) {
    return (
      <StepperPanel
        title={t.accountReadyTitle}
        description={goal === "cloud" ? t.accountReadyCloud : t.accountReadyPrivate}
        primary={<ContinueButton onClick={() => void onDone()} />}
      />
    );
  }

  if (pending) {
    return (
      <StepperPanel
        title={t.restartSignInTitle}
        description={t.restartSignInText}
        primary={
          status.restart_supported ? <RestartButton variant="primary" confirm={false} /> : null
        }
      >
        {status.restart_supported ? null : <RestartByHand />}
      </StepperPanel>
    );
  }

  const confirmError = confirm && confirm !== password ? t.passwordsDiffer : undefined;
  const valid =
    name.trim().length > 0 && password.length >= MIN_PASSWORD_LENGTH && password === confirm;
  const showSuggestion = suggested !== null && password === suggested && confirm === suggested;

  /** Issue 704: for a browser without its own password generator (the
   * Claude app's built-in one has none) — shown, in both fields, copyable. */
  function suggest() {
    const next = suggestPassword();
    setSuggested(next);
    setPassword(next);
    setConfirm(next);
  }

  async function create() {
    setBusy(true);
    setError(null);
    try {
      await api.createOwnerAccount({ username: name.trim(), password });
      if (goal === "private" && !status.sign_in_active) {
        // A private hub asks for the password only once its sign-in server
        // runs: turn it on for this dashboard (one restart, next screen).
        await api.changeMode({
          oauth_enabled: true,
          oauth_issuer: window.location.origin,
          dashboard_require_sign_in: true,
        });
      }
      await onDone();
    } catch (err) {
      setError(describeApiError(err, locale));
    } finally {
      setBusy(false);
    }
  }

  async function skip() {
    setBusy(true);
    try {
      await api.updateSetup({ skipped: [...status.skipped, "account"] });
      await onDone();
    } finally {
      setBusy(false);
    }
  }

  function copySuggestion(event: MouseEvent<HTMLButtonElement>) {
    if (!suggested) return;
    void copy(suggested, {
      copied: t.passwordCopied,
      failed: t.passwordCopyFailed,
      select: nearbyCode(event.currentTarget),
    });
  }

  // A sign-up form as password managers recognise it (issue 704): a
  // `username` field and two `new-password` fields in one form.
  return (
    <form
      onSubmit={(event) => {
        event.preventDefault();
        if (valid && !busy) void create();
      }}
    >
      <StepperPanel
        title={t.accountTitle}
        description={goal === "cloud" ? t.accountCloud : t.accountPrivate}
        back={
          goal === "private" ? (
            <Button variant="secondary" onClick={() => void skip()} disabled={busy}>
              {t.skip}
            </Button>
          ) : undefined
        }
        primary={
          <Button type="submit" variant="primary" size="lg" loading={busy} disabled={!valid}>
            {t.createAccount}
            <ArrowRightIcon className="icon--sm" />
          </Button>
        }
      >
        <div className="stack stack--4">
          <Field label={t.username}>
            <Input
              name="username"
              value={name}
              onChange={(e) => setName(e.target.value)}
              autoComplete="username"
              autoCapitalize="none"
              spellCheck={false}
              required
            />
          </Field>
          <Field label={t.password} hint={t.passwordHint(MIN_PASSWORD_LENGTH)}>
            <Input
              type="password"
              name="new-password"
              value={password}
              onChange={(e) => setPassword(e.target.value)}
              autoComplete="new-password"
              minLength={MIN_PASSWORD_LENGTH}
              required
            />
          </Field>
          <Field label={t.repeatPassword} error={confirmError}>
            <Input
              type="password"
              name="confirm-password"
              value={confirm}
              onChange={(e) => setConfirm(e.target.value)}
              autoComplete="new-password"
              minLength={MIN_PASSWORD_LENGTH}
              required
            />
          </Field>
          {showSuggestion ? (
            <div className="stack stack--2" role="status">
              <span className="field__label">{t.suggestedLabel}</span>
              <div className="snippet snippet--wrap">
                <code className="ob__password" data-testid="suggested-password">
                  {suggested}
                </code>
                <Button size="sm" onClick={copySuggestion}>
                  <CopyIcon className="icon--sm" />
                  {t.copy}
                </Button>
              </div>
              <p className="t-sm t-muted">{t.suggestedHint}</p>
            </div>
          ) : null}
          <div>
            <Button size="sm" variant="secondary" onClick={suggest}>
              {showSuggestion ? t.suggestAnother : t.suggestPassword}
            </Button>
          </div>
          {goal === "private" ? <p className="t-sm t-muted">{t.signInRestartNote}</p> : null}
          {error ? <p className="field__error">{error}</p> : null}
        </div>
      </StepperPanel>
    </form>
  );
}

// --------------------------------------------------------------------- done

function DoneStep({
  status,
  onFinish,
}: {
  status: SetupStatus;
  onFinish: (to?: string) => Promise<void>;
}) {
  const t = useMessages(onboardingMessages);
  const goal = goalOf(status);
  const rows: { label: string; value: string; ok: boolean }[] = [
    {
      label: t.rowMemory,
      value: status.vaults.length ? status.vaults.join(", ") : t.noneYet,
      ok: status.vaults.length > 0,
    },
    {
      label: t.rowAccount,
      value: status.owner_configured ? t.setUp : t.notSetUp,
      ok: status.owner_configured,
    },
  ];
  if (goal === "cloud") {
    rows.push({
      label: t.rowCloud,
      value: status.cloud_ready && status.cloud_verified ? (status.issuer ?? t.on) : t.off,
      ok: status.cloud_ready && status.cloud_verified,
    });
  }
  rows.push({
    label: t.rowApp,
    value: status.client_connected ? t.connected : t.waitingFirst,
    ok: status.client_connected,
  });
  return (
    <StepperPanel
      title={t.doneTitle}
      primary={<ContinueButton label={t.openPalaia} onClick={() => void onFinish()} />}
      back={
        <Button variant="plain" onClick={() => void onFinish("/apps")}>
          {t.connectAnother}
        </Button>
      }
    >
      <ul className="ob__summary">
        {rows.map((row) => (
          <li key={row.label}>
            <span className="ob__summary-label">{row.label}</span>
            <span className="ob__summary-value">{row.value}</span>
            <StatusPill tone={row.ok ? "ok" : "neutral"}>{row.ok ? t.pillDone : t.pillOpen}</StatusPill>
          </li>
        ))}
      </ul>
      <p className="t-sm t-muted">{t.migrateHint(t.migratePhrase)}</p>
    </StepperPanel>
  );
}
