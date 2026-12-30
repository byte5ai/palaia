/**
 * The shared controls of the consolidation question (SPEC-702): the three
 * answers as radio cards, and the "when" fields (after an import, a
 * schedule). Used by the setup step, the import screen and Memories ›
 * Consolidation, so the question reads the same everywhere.
 */
import type { ReactNode } from "react";

import { Field, Input } from "../../components/Field";
import type {
  ConsolidationAnswer,
  ConsolidationSchedule,
  ConsolidationSettings,
} from "../../lib/api/client";
import { useMessages } from "../../lib/i18n";
import { ScheduleZone } from "../timeZone/HubTimeZone";
import { consolidationChoiceMessages } from "./ConsolidationChoice.messages";

const ANSWERS: ConsolidationAnswer[] = ["off", "suggest", "auto"];

/** The three answers; `value` is `null` until the person has answered. */
export function ModeChoice({
  value,
  onChange,
  label,
  disabled = false,
}: {
  value: ConsolidationAnswer | null;
  onChange: (next: ConsolidationAnswer) => void;
  /** What the group is called for a screen reader (the question). */
  label: string;
  disabled?: boolean;
}) {
  const t = useMessages(consolidationChoiceMessages);
  const cards: Record<ConsolidationAnswer, { name: string; text: string }> = {
    off: { name: t.modeOffName, text: t.modeOffText },
    suggest: { name: t.modeSuggestName, text: t.modeSuggestText },
    auto: { name: t.modeAutoName, text: t.modeAutoText },
  };
  return (
    <div className="radiocards" role="radiogroup" aria-label={label}>
      {ANSWERS.map((answer) => {
        const on = value === answer;
        return (
          <button
            type="button"
            role="radio"
            key={answer}
            aria-checked={on}
            disabled={disabled}
            className={["radiocard", on ? "radiocard--on" : ""].filter(Boolean).join(" ")}
            onClick={() => onChange(answer)}
          >
            <span className="radiocard__pick" />
            <span className="grow">
              <span className="radiocard__name">{cards[answer].name}</span>
              <span className="radiocard__when">{cards[answer].text}</span>
            </span>
          </button>
        );
      })}
    </div>
  );
}

/** "After every import" and the schedule. */
export function WhenFields({
  afterImport,
  schedule,
  onChange,
  disabled = false,
  zone = <ScheduleZone />,
}: {
  afterImport: boolean;
  schedule: ConsolidationSchedule;
  onChange: (next: Pick<ConsolidationSettings, "after_import" | "schedule">) => void;
  disabled?: boolean;
  /** Whose clock the time means; the setup step asks it itself. */
  zone?: ReactNode;
}) {
  const t = useMessages(consolidationChoiceMessages);
  const set = (patch: Partial<ConsolidationSchedule>) =>
    onChange({ after_import: afterImport, schedule: { ...schedule, ...patch } });
  return (
    <div className="stack stack--4">
      <label className="checkrow">
        <input
          type="checkbox"
          checked={afterImport}
          disabled={disabled}
          onChange={(event) => onChange({ after_import: event.target.checked, schedule })}
        />
        <span>{t.afterImport}</span>
      </label>
      <div className="row row--wrap">
        <Field label={t.scheduleLabel}>
          <select
            className="input input--short"
            value={schedule.kind}
            disabled={disabled}
            onChange={(event) => {
              const kind = event.target.value as ConsolidationSchedule["kind"];
              set({
                kind,
                weekday: kind === "weekly" ? (schedule.weekday ?? 0) : null,
              });
            }}
          >
            <option value="off">{t.scheduleOff}</option>
            <option value="daily">{t.scheduleDaily}</option>
            <option value="weekly">{t.scheduleWeekly}</option>
          </select>
        </Field>
        {schedule.kind === "weekly" ? (
          <Field label={t.weekdayLabel}>
            <select
              className="input input--short"
              value={schedule.weekday ?? 0}
              disabled={disabled}
              onChange={(event) => set({ weekday: Number(event.target.value) })}
            >
              {t.weekdays.map((name, index) => (
                <option key={name} value={index}>
                  {name}
                </option>
              ))}
            </select>
          </Field>
        ) : null}
        {schedule.kind !== "off" ? (
          <Field label={t.timeLabel}>
            <Input
              type="time"
              value={schedule.time}
              disabled={disabled}
              required
              onChange={(event) => set({ time: event.target.value })}
            />
          </Field>
        ) : null}
      </div>
      {schedule.kind !== "off" ? zone : null}
    </div>
  );
}
