/**
 * "Set up tidying" (issue 1221): the whole way from "palaia does not tidy
 * up" to a working setup, on one page, for an install whose first-run setup
 * is long finished. Three steps, the same building blocks as that setup:
 *
 * 1. the model: the AI tools on the palaia server with their state, to
 *    install and sign in right here; an API key; or "Don't tidy up";
 * 2. when to tidy up each memory nobody answered for (skipped when there is
 *    none, or when no model was chosen);
 * 3. what happens now, and back to the Overview.
 *
 * `?step=model` (the Overview's "Fix" for a model that stopped working) and
 * `?step=when` open that step directly.
 */
import { useEffect, useState } from "react";
import { useNavigate, useSearchParams } from "react-router-dom";

import { Button, Callout, LinkButton, LoadingState } from "../../components";
import { Stepper, StepperPanel, type StepperStep } from "../../components/Stepper";
import type {
  ConsolidationStatus,
  ModelView,
  SetupStatus,
} from "../../lib/api/client";
import { api } from "../../lib/api/client";
import { describeApiError } from "../../lib/errors";
import { useLocale, useMessages } from "../../lib/i18n";
import { modelName, unansweredWritable } from "../../lib/tidyUp";
import { ConsolidationStep } from "../onboarding/ConsolidationStep";
import { ModelStep } from "../onboarding/ModelStep";
import { tidyUpMessages } from "./TidyUp.messages";

type Step = "model" | "when" | "done";
type Messages = (typeof tidyUpMessages)["byLocale"]["en"];

function runs(model: ModelView): boolean {
  return model.choice !== "none" || model.curator_active;
}

export function TidyUp() {
  const t = useMessages(tidyUpMessages);
  const locale = useLocale();
  const navigate = useNavigate();
  const [params] = useSearchParams();
  const [setup, setSetup] = useState<SetupStatus | null>(null);
  const [model, setModel] = useState<ModelView | null>(null);
  const [writable, setWritable] = useState<string[] | null>(null);
  const [step, setStep] = useState<Step | null>(null);
  const [error, setError] = useState<string | null>(null);
  const [attempt, setAttempt] = useState(0);
  const asked = params.get("step");

  useEffect(() => {
    let cancelled = false;
    Promise.all([api.setupStatus(), api.model(), api.listVaults()])
      .then(([status, current, vaults]) => {
        if (cancelled) return;
        const keys = vaults.filter((v) => v.writable).map((v) => v.key);
        setSetup(status);
        setModel(current);
        setWritable(keys);
        setError(null);
        const open = unansweredWritable(status, keys);
        setStep((now) => {
          if (now) return now;
          if (asked === "model") return "model";
          if (asked === "when" && runs(current) && open.length > 0) return "when";
          return !runs(current) || open.length === 0 ? "model" : "when";
        });
      })
      .catch((err: unknown) => {
        if (!cancelled) setError(describeApiError(err, locale));
      });
    return () => {
      cancelled = true;
    };
  }, [attempt, asked, locale]);

  // Issue 1225: the step's answer is stored once its own request succeeded;
  // a setup status that does not come after it keeps the one known and
  // moves on, rather than report an error for a choice that was saved.
  async function afterModel(saved: ModelView) {
    setModel(saved);
    const status = (await api.setupStatus().catch(() => null)) ?? setup;
    if (status) setSetup(status);
    const asksWhen = status !== null && runs(saved) && unansweredWritable(status, writable).length > 0;
    setStep(asksWhen ? "when" : "done");
  }

  async function afterWhen() {
    const status = await api.setupStatus().catch(() => null);
    if (status) setSetup(status);
    setStep("done");
  }

  const open = setup ? unansweredWritable(setup, writable) : [];
  const order: Step[] = ["model", "when", "done"];
  const index = step ? order.indexOf(step) : 0;
  const steps: StepperStep[] = [
    {
      id: "model",
      label: t.stepModel,
      state: step === "model" ? "current" : model && (runs(model) || setup?.skipped.includes("model")) ? "done" : "todo",
    },
    {
      id: "when",
      label: t.stepWhen,
      state:
        step === "when"
          ? "current"
          : model && !runs(model)
            ? // Without a model it is skipped, but only once the model step
              // is answered; while that step is open it is still to come,
              // neither skipped nor done (issue #1240).
              step === "model"
              ? "todo"
              : "skipped"
            : setup && open.length === 0
              ? "done"
              : "todo",
    },
    { id: "done", label: t.stepDone, state: step === "done" ? "current" : "todo" },
  ];

  return (
    <Stepper
      steps={steps}
      currentIndex={index}
      onSelect={(i) => {
        const target = order[i];
        if (target === "when" && (open.length === 0 || (model && !runs(model)))) return;
        if (target) setStep(target);
      }}
      barEnd={
        step !== "done" ? (
          <Button variant="plain" size="sm" onClick={() => navigate("/")}>
            {t.later}
          </Button>
        ) : null
      }
    >
      {error ? (
        <StepperPanel title={t.title}>
          <Callout tone="error" title={t.loadFailed}>
            <p>{error}</p>
            <Button size="sm" onClick={() => setAttempt((n) => n + 1)}>
              {t.retry}
            </Button>
          </Callout>
        </StepperPanel>
      ) : !setup || !model || !step ? (
        <LoadingState label={t.loading} />
      ) : step === "model" ? (
        <ModelStep status={setup} model={model} onDone={afterModel} />
      ) : step === "when" ? (
        <ConsolidationStep
          status={{ ...setup, consolidation_unanswered: open }}
          onDone={afterWhen}
        />
      ) : (
        <DonePanel model={model} writable={writable ?? []} t={t} />
      )}
    </Stepper>
  );
}

/** What happens now, in words: which model files new notes, and how each
 * memory is tidied up. */
function DonePanel({ model, writable, t }: { model: ModelView; writable: string[]; t: Messages }) {
  const [memories, setMemories] = useState<ConsolidationStatus[] | null>(null);
  const name = modelName(model);
  const active = runs(model);

  useEffect(() => {
    if (!active) return;
    let cancelled = false;
    Promise.all(writable.map((key) => api.getConsolidation(key).catch(() => null)))
      .then((list) => {
        if (!cancelled) setMemories(list.filter((s): s is ConsolidationStatus => s !== null));
      })
      .catch(() => {
        if (!cancelled) setMemories([]);
      });
    return () => {
      cancelled = true;
    };
  }, [active, writable]);

  const suggests = (memories ?? []).some((m) => m.settings.mode === "suggest");
  // Issue 1225: an API key saved at its monthly limit does not tidy up yet.
  const atLimit = active && model.choice === "api" && Boolean(model.usage?.limit_reached);

  return (
    <StepperPanel
      title={atLimit ? t.doneLimitTitle : active ? t.doneTitle : t.doneOffTitle}
      primary={
        <LinkButton variant="primary" to="/">
          {t.toOverview}
        </LinkButton>
      }
    >
      {active ? (
        <div className="stack stack--3" data-testid="tidy-up-summary">
          {atLimit ? (
            <Callout tone="warn" title={t.limitTitle}>
              {t.limitText}
            </Callout>
          ) : null}
          <p>{name ? t.filesWith(name) : t.filesWithCommand}</p>
          {memories === null ? null : (
            <ul className="stack stack--2">
              {memories.map((m) => (
                <li key={m.vault}>
                  <strong>{m.vault}</strong>: {memoryLine(m, t)}
                </li>
              ))}
            </ul>
          )}
          {suggests ? <p>{t.reviewHint}</p> : null}
          <p className="t-muted">{t.changeLater}</p>
        </div>
      ) : (
        <p data-testid="tidy-up-summary">{t.doneOffText}</p>
      )}
    </StepperPanel>
  );
}

function memoryLine(status: ConsolidationStatus, t: Messages): string {
  const { mode, schedule, after_import } = status.settings;
  if (mode === "off" || mode === "unset") return t.modeOff;
  const how = mode === "auto" ? t.modeAuto : t.modeSuggest;
  const when =
    schedule.kind === "daily"
      ? t.daily(schedule.time)
      : schedule.kind === "weekly"
        ? t.weekly(t.weekdays[schedule.weekday ?? 0] ?? "", schedule.time)
        : after_import
          ? t.afterImport
          : t.onRequest;
  return `${how}, ${when}`;
}
