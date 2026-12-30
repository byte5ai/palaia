/**
 * The setup's tidy-up step (SPEC-702 "The user decides"): per memory nobody
 * answered for yet — usually the one just created — whether and when it is
 * tidied up, and which model judges. "Don't tidy up" is an answer; there is
 * no skipping, because palaia changes nothing in a memory before it knows
 * what the person wants. The answer is saved even while no model is chosen.
 */
import { useEffect, useState } from "react";

import { Button } from "../../components/Button";
import { Callout } from "../../components/Callout";
import { StepperPanel } from "../../components/Stepper";
import type {
  ConsolidationAnswer,
  ConsolidationSchedule,
  ConsolidationStatus,
  SetupStatus,
} from "../../lib/api/client";
import { api, ApiError } from "../../lib/api/client";
import { describeApiError } from "../../lib/errors";
import { useLocale, useMessages } from "../../lib/i18n";
import { ArrowRightIcon } from "../../shell/icons";
import { ModeChoice, WhenFields } from "../consolidation/ConsolidationChoice";
import { SetupZone } from "../timeZone/HubTimeZone";
import { browserZone, useHubTime } from "../timeZone/useHubTime";
import { consolidationStepMessages } from "./ConsolidationStep.messages";

interface Draft {
  mode: ConsolidationAnswer | null;
  after_import: boolean;
  schedule: ConsolidationSchedule;
}

/** `declined`: the model step was answered with "No model – don't tidy up".
 * That answer is preselected here instead of asked for again (issue 1399). */
function startDraft(status: ConsolidationStatus, declined: boolean): Draft {
  const { mode, schedule } = status.settings;
  return {
    mode: mode !== "unset" ? mode : declined && !status.model_active ? "off" : null,
    // A memory that is tidied up after an import is the usual wish; the
    // person can untick it right here.
    after_import: true,
    schedule,
  };
}

export function ConsolidationStep({
  status,
  onDone,
}: {
  status: SetupStatus;
  onDone: () => Promise<void>;
}) {
  const t = useMessages(consolidationStepMessages);
  const locale = useLocale();
  const keys = status.consolidation_unanswered ?? [];
  const wanted = keys.join("\n");
  const declined = status.skipped.includes("model");
  const [loaded, setLoaded] = useState<Record<string, ConsolidationStatus>>({});
  const [drafts, setDrafts] = useState<Record<string, Draft>>({});
  const [loadError, setLoadError] = useState<string | null>(null);
  const [attempt, setAttempt] = useState(0);
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<string | null>(null);
  // Setup proposes the browser's time zone and keeps it with the answer
  // (issue 1365). `undefined`: the person did not touch the choice.
  const hubTime = useHubTime();
  const [pickedZone, setPickedZone] = useState<string | null | undefined>(undefined);
  const zone = pickedZone === undefined ? (hubTime.time?.timezone ?? browserZone()) : pickedZone;

  useEffect(() => {
    if (!wanted) return;
    let cancelled = false;
    Promise.all(
      wanted.split("\n").map(async (key) => [key, await api.getConsolidation(key)] as const),
    )
      .then((answers) => {
        if (cancelled) return;
        setLoaded((before) => ({ ...before, ...Object.fromEntries(answers) }));
        setDrafts((before) => {
          const next = { ...before };
          for (const [key, answer] of answers) next[key] ??= startDraft(answer, declined);
          return next;
        });
        setLoadError(null);
      })
      .catch((err: unknown) => {
        if (!cancelled) setLoadError(describeApiError(err, locale));
      });
    return () => {
      cancelled = true;
    };
  }, [wanted, declined, attempt, locale]);

  if (keys.length === 0) {
    return (
      <StepperPanel
        title={t.answeredTitle}
        description={t.answeredText}
        primary={
          <Button variant="primary" size="lg" onClick={() => void onDone()}>
            {t.continue}
            <ArrowRightIcon className="icon--sm" />
          </Button>
        }
      />
    );
  }

  const title = keys.length === 1 ? t.titleOne(keys[0]!) : t.titleMany;
  const ready = keys.every((key) => loaded[key] && drafts[key]);
  const answered = ready && keys.every((key) => drafts[key]!.mode !== null);
  const first = loaded[keys[0]!];

  function patch(key: string, change: Partial<Draft>) {
    setDrafts((before) => ({ ...before, [key]: { ...before[key]!, ...change } }));
  }

  async function save() {
    setBusy(true);
    setError(null);
    try {
      if (hubTime.time && zone !== hubTime.time.timezone) {
        // A zone this hub does not know must not hold up the setup: the
        // schedules then keep the server's zone, and each one says so.
        await api.setHubTimezone(zone).catch((err: unknown) => {
          if (!(err instanceof ApiError && err.status === 400)) throw err;
        });
      }
      for (const key of keys) {
        const draft = drafts[key]!;
        const current = loaded[key]!.settings;
        const mode = draft.mode!;
        await api.putConsolidation(
          key,
          mode === "off"
            ? {
                ...current,
                mode,
                after_import: false,
                schedule: { ...current.schedule, kind: "off", weekday: null },
              }
            : { ...current, mode, after_import: draft.after_import, schedule: draft.schedule },
        );
      }
      await onDone();
    } catch (err) {
      setError(describeApiError(err, locale));
    } finally {
      setBusy(false);
    }
  }

  return (
    <StepperPanel
      title={title}
      description={t.description}
      primary={
        <Button variant="primary" size="lg" loading={busy} disabled={!answered} onClick={() => void save()}>
          {t.save}
          <ArrowRightIcon className="icon--sm" />
        </Button>
      }
    >
      <div className="stack stack--4">
        {loadError ? (
          <Callout
            tone="error"
            title={t.loadFailed}
            role="alert"
            actions={
              <Button
                size="sm"
                onClick={() => {
                  setLoadError(null);
                  setAttempt((n) => n + 1);
                }}
              >
                {t.tryAgain}
              </Button>
            }
          >
            <p>{loadError}</p>
          </Callout>
        ) : null}
        {keys.map((key) => {
          const draft = drafts[key];
          if (!draft) return null;
          return (
            <div key={key} className="stack stack--4">
              {keys.length > 1 ? <h2 className="t-strong">{t.memoryHeading(key)}</h2> : null}
              <ModeChoice
                label={keys.length > 1 ? t.memoryHeading(key) : title}
                value={draft.mode}
                onChange={(mode) => patch(key, { mode })}
              />
              {draft.mode !== null && draft.mode !== "off" ? (
                <WhenFields
                  afterImport={draft.after_import}
                  schedule={draft.schedule}
                  onChange={(when) => patch(key, when)}
                  zone={null}
                />
              ) : null}
            </div>
          );
        })}
        <SetupZone hub={hubTime} value={zone} onChange={setPickedZone} />
        {first ? <p className="t-sm t-muted">{t.modelLine(first.model_label)}</p> : null}
        {first && !first.model_active ? (
          <Callout tone="info" title={t.noModelTitle}>
            <p>{t.noModelText}</p>
          </Callout>
        ) : null}
        {error ? <p className="field__error">{error}</p> : null}
      </div>
    </StepperPanel>
  );
}
