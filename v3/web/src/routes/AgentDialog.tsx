/**
 * The form for a palaia agent (SPEC-704): a new one, blank or from a recipe,
 * or a change to one that exists (issue 1377). What palaia knows is chosen
 * from a list, what the agent needs for its job is asked for, and palaia's own
 * summary is shown before anything is saved.
 *
 * A change sends back whatever the form does not show exactly as it was:
 * events, add-ons, limits, the model, further chats and steps.
 */
import { type ReactNode, useEffect, useEffectEvent, useId, useState } from "react";

import {
  Button,
  Callout,
  ChoicesPending,
  Dialog,
  Field,
  Input,
  LabeledInput,
  LinkButton,
  NameInput,
} from "../components";
import type { AgentDefinition, AgentSpecIn } from "../lib/api/client";
import { api } from "../lib/api/client";
import { describeApiError } from "../lib/errors";
import { useLocale, useMessages } from "../lib/i18n";
import { isPending, useList } from "../lib/useList";
import { type AgentSchedule, fromCron, isIncomplete, NO_SCHEDULE, type ScheduleKind, toCron } from "./agentSchedule";
import { consolidationChoiceMessages } from "./consolidation/ConsolidationChoice.messages";
import { palaiaAgentsMessages } from "./PalaiaAgents.messages";
import { ChatField, Choice, Options } from "./TelegramChatField";
import { byNumber, chatsOf, EVERY, isChat, type Option } from "./telegramChats";
import { telegramRuleMessages } from "./TelegramRule.messages";
import { ScheduleZone } from "./timeZone/HubTimeZone";

type Recipe = "watch" | "digest";

/** What the form starts from: nothing, a recipe, or an agent to change. */
export interface Start {
  recipe?: Recipe;
  agent?: AgentDefinition;
}

interface Draft {
  name: string;
  purpose: string;
  instructions: string;
  memory: string;
  schedule: AgentSchedule;
  bot: string;
  chat: string;
  step: string;
  stepNetwork: boolean;
}

const WATCH_SCRIPT = `import urllib.request

URL = "https://example.com/"  # the page to watch

with urllib.request.urlopen(URL, timeout=30) as response:
    print(response.read().decode("utf-8", "replace")[:20000])
`;

type Texts = ReturnType<typeof useMessages<(typeof palaiaAgentsMessages)["en"]>>;

function draftOf({ recipe, agent }: Start, t: Texts): Draft {
  const step = agent?.steps[0];
  const chat = agent?.reports_to.telegram[0];
  return {
    name: agent?.name ?? (recipe === "watch" ? "page-watch" : recipe === "digest" ? "daily-digest" : ""),
    purpose: agent?.purpose ?? (recipe === "watch" ? t.watchPurpose : recipe === "digest" ? t.digestPurpose : ""),
    instructions:
      agent?.instructions ??
      (recipe === "watch" ? t.watchInstructions : recipe === "digest" ? t.digestInstructions : ""),
    memory: agent?.tools.memory ?? "",
    schedule: agent
      ? fromCron(agent.triggers.schedule)
      : { ...NO_SCHEDULE, kind: recipe === "watch" ? "hourly" : recipe === "digest" ? "daily" : "none" },
    bot: chat?.bot ?? "",
    chat: chat?.chat ?? "",
    step: step?.script ?? (recipe === "watch" ? WATCH_SCRIPT : ""),
    stepNetwork: step?.network ?? recipe === "watch",
  };
}

/** What is saved; `agent` is the one being changed. */
function toSpec(draft: Draft, agent: AgentDefinition | undefined): AgentSpecIn {
  const chats = agent?.reports_to.telegram ?? [];
  const steps = agent?.steps ?? [];
  const telegram =
    chats.length > 1 ? chats : draft.bot ? [{ bot: draft.bot, chat: draft.chat }] : [];
  // An agent may have Telegram only to answer: without a chat to write to
  // before and now, that stays.
  const answersOnly = agent !== undefined && chats.length === 0 && agent.tools.telegram;
  return {
    purpose: draft.purpose.trim(),
    instructions: draft.instructions.trim(),
    tools: {
      ...agent?.tools,
      memory: draft.memory || null,
      telegram: telegram.length > 0 || answersOnly,
    },
    triggers: { ...agent?.triggers, schedule: toCron(draft.schedule) },
    steps:
      steps.length > 1
        ? steps
        : draft.step.trim()
          ? [{ ...(steps[0] ?? { name: "fetch" }), script: draft.step, network: draft.stepNetwork }]
          : [],
    reports_to: { ...agent?.reports_to, telegram },
  };
}

/** Nothing an agent does works before a model is chosen. `aside` opens the
 * setting in a tab of its own, so a half-filled form stays. */
export function NoModel({ aside = false }: { aside?: boolean }) {
  const t = useMessages(palaiaAgentsMessages);
  return (
    <Callout
      tone="warn"
      title={t.noModelTitle}
      actions={
        <LinkButton size="sm" to="/settings/model" target={aside ? "_blank" : undefined}>
          {t.chooseModel}
        </LinkButton>
      }
    >
      {t.noModelText}
    </Callout>
  );
}

/** A list with nothing in it: where to add what is missing, in a tab of its
 * own so the half-filled form stays. */
function Nothing({ label, text, to, action }: { label: string; text: string; to: string; action: string }) {
  const t = useMessages(palaiaAgentsMessages);
  return (
    <Field label={label} hint={t.newTab}>
      <div className="row row--wrap">
        <span className="t-sm t-muted">{text}</span>
        <LinkButton size="sm" to={to} target="_blank">
          {action}
        </LinkButton>
      </div>
    </Field>
  );
}

function ScheduleFields({
  value,
  onValue,
  own,
  error,
}: {
  value: AgentSchedule;
  onValue: (next: AgentSchedule) => void;
  /** The agent's own time zone, if it has one. */
  own: string | null;
  error?: ReactNode;
}) {
  const t = useMessages(palaiaAgentsMessages);
  const when = useMessages(consolidationChoiceMessages);
  const linesId = useId();
  const timed = value.kind === "daily" || value.kind === "workdays" || value.kind === "weekly";
  return (
    <>
      <div className="row row--wrap">
        <Choice
          label={t.schedule}
          value={value.kind}
          onValue={(kind) =>
            // The own schedule starts from what was chosen before.
            onValue({ ...value, kind: kind as ScheduleKind, lines: value.lines || toCron(value).join("\n") })
          }
        >
          <option value="none">{t.scheduleNone}</option>
          <option value="hourly">{t.scheduleHourly}</option>
          <option value="daily">{t.scheduleDaily}</option>
          <option value="workdays">{t.scheduleWorkdays}</option>
          <option value="weekly">{t.scheduleWeekly}</option>
          <optgroup label={t.advanced}>
            <option value="custom">{t.scheduleCustom}</option>
          </optgroup>
        </Choice>
        {value.kind === "weekly" ? (
          <Choice
            label={when.weekdayLabel}
            value={String(value.weekday)}
            onValue={(weekday) => onValue({ ...value, weekday: Number(weekday) })}
          >
            <Options options={when.weekdays.map((label, index) => ({ value: String(index), label }))} />
          </Choice>
        ) : null}
        {timed ? (
          <Field label={when.timeLabel} error={error}>
            <Input
              type="time"
              required
              value={value.time}
              onChange={(event) => onValue({ ...value, time: event.target.value })}
            />
          </Field>
        ) : null}
      </div>
      {value.kind === "none" ? <p className="field__hint">{t.scheduleNoneHint}</p> : null}
      {value.kind === "custom" ? (
        <Field label={t.scheduleLines} hint={t.scheduleLinesHint} error={error} controlId={linesId}>
          <textarea
            id={linesId}
            className="input t-mono"
            rows={2}
            spellCheck={false}
            value={value.lines}
            onChange={(event) => onValue({ ...value, lines: event.target.value })}
          />
        </Field>
      ) : null}
      {value.kind === "none" ? null : <ScheduleZone own={own} />}
    </>
  );
}

export function AgentDialog({
  start,
  onClose,
  onSaved,
}: {
  start: Start;
  onClose: () => void;
  onSaved: (name: string) => void;
}) {
  const t = useMessages(palaiaAgentsMessages);
  const rule = useMessages(telegramRuleMessages);
  const locale = useLocale();
  const { agent, recipe } = start;
  const [draft, setDraft] = useState<Draft>(() => draftOf(start, t));
  const [tools, loadTools] = useList(() => api.agentToolsAvailable());
  const [telegram, loadTelegram] = useList(() => api.telegramStatus());
  const [model, loadModel] = useList(() => api.model());
  const [summary, setSummary] = useState<string | null>(null);
  const [checked, setChecked] = useState(false);
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const instructionsId = useId();
  const stepId = useId();

  // What was missing may have been added in another tab.
  const back = useEffectEvent(() => {
    loadTools();
    loadTelegram();
    loadModel();
  });
  useEffect(() => {
    const listener = () => back();
    window.addEventListener("focus", listener);
    return () => window.removeEventListener("focus", listener);
  }, []);

  function change(patch: Partial<Draft>) {
    setDraft((prev) => ({ ...prev, ...patch }));
    // Any change makes the summary stale: check again before saving.
    setSummary(null);
  }

  const recent = telegram.data?.recent ?? [];
  // An older agent may go by a public name, which can move to somebody else.
  const chat = byNumber(recent, draft.bot, draft.chat);
  const bots: Option[] = (telegram.data?.bots ?? []).map((bot) => ({ value: bot.key, label: bot.label }));
  if (draft.bot && !bots.some((bot) => bot.value === draft.bot)) bots.push({ value: draft.bot, label: draft.bot });
  const wrote = chatsOf(recent, draft.bot, rule.chatNamed);
  const ruled = (telegram.data?.routes ?? [])
    .filter((route) => route.bot === draft.bot && route.chat !== EVERY && !wrote.some((one) => one.value === route.chat))
    .map((route) => ({ value: route.chat, label: route.chat }));
  const memories = tools.data?.memories ?? [];
  const memoryOptions = draft.memory && !memories.includes(draft.memory) ? [draft.memory, ...memories] : memories;
  const manyChats = (agent?.reports_to.telegram.length ?? 0) > 1;
  const manySteps = (agent?.steps.length ?? 0) > 1;
  const noModel = model.data?.choice === "none" && !agent?.model && agent?.mode !== "script_only";

  // What the agent cannot do its job without, each said at its field.
  const missing = {
    name: draft.name.trim() ? undefined : t.missingText,
    purpose: draft.purpose.trim() ? undefined : t.missingText,
    instructions: draft.instructions.trim() ? undefined : t.missingText,
    memory: recipe && !draft.memory ? t.missingMemory : undefined,
    schedule: isIncomplete(draft.schedule) ? t.missingTime : undefined,
    bot: recipe === "digest" && !draft.bot ? t.missingBot : undefined,
    chat: draft.bot && !manyChats && !isChat(chat) ? t.missingChat : undefined,
  };
  const said: Partial<typeof missing> = checked ? missing : {};
  const spec = () => toSpec({ ...draft, chat }, agent);

  async function attempt(work: () => Promise<void>) {
    setBusy(true);
    setError(null);
    try {
      await work();
    } catch (err) {
      setError(describeApiError(err, locale));
    } finally {
      setBusy(false);
    }
  }

  function check() {
    setChecked(true);
    if (Object.values(missing).some(Boolean)) return;
    void attempt(async () => {
      const seen = await api.previewAgent(draft.name.trim(), spec(), agent !== undefined);
      setSummary(seen.summary);
    });
  }

  const save = () =>
    attempt(async () => {
      const name = draft.name.trim();
      await (agent ? api.updateAgent(name, spec()) : api.createAgent(name, spec()));
      onSaved(name);
    });

  return (
    <Dialog
      open
      onClose={onClose}
      title={agent ? t.changeTitle(agent.name) : t.createTitle}
      description={agent ? t.changeText : t.createText}
      size="form"
      footer={
        <>
          <Button onClick={onClose}>{t.cancel}</Button>
          {summary === null ? (
            <Button variant="primary" onClick={check} loading={busy}>
              {busy ? t.checking : t.check}
            </Button>
          ) : (
            <Button variant="primary" onClick={() => void save()} loading={busy}>
              {agent ? (busy ? t.saving : t.save) : busy ? t.creating : t.create}
            </Button>
          )}
        </>
      }
    >
      <div className="stack">
        {noModel ? <NoModel aside /> : null}
        {agent ? null : (
          <NameInput
            max={32}
            label={t.name}
            hint={t.nameHint}
            error={said.name}
            value={draft.name}
            onValue={(name) => change({ name })}
          />
        )}
        <LabeledInput
          label={t.purpose}
          hint={t.purposeHint}
          error={said.purpose}
          value={draft.purpose}
          onChange={(event) => change({ purpose: event.target.value })}
        />
        <Field
          label={t.instructions}
          hint={t.instructionsHint}
          error={said.instructions}
          controlId={instructionsId}
        >
          <textarea
            id={instructionsId}
            className="input"
            rows={5}
            value={draft.instructions}
            onChange={(event) => change({ instructions: event.target.value })}
          />
        </Field>
        {isPending(tools) ? (
          <ChoicesPending label={t.memory} load={tools} onRetry={loadTools} />
        ) : memoryOptions.length === 0 ? (
          <Nothing label={t.memory} text={rule.noMemory} to="/memories" action={rule.createMemory} />
        ) : (
          <Choice
            label={t.memory}
            hint={recipe === "digest" ? t.memoryHintDigest : t.memoryHintOwn}
            error={said.memory}
            value={draft.memory}
            onValue={(memory) => change({ memory })}
          >
            <option value="">{recipe ? rule.chooseChat : t.noMemory}</option>
            <Options options={memoryOptions.map((key) => ({ value: key, label: key }))} />
          </Choice>
        )}
        <ScheduleFields
          value={draft.schedule}
          onValue={(schedule) => change({ schedule })}
          own={agent?.timezone ?? null}
          error={said.schedule}
        />
        {manyChats ? (
          <Field label={t.telegramBot}>
            <p className="t-sm t-muted">{t.manyChats(agent!.reports_to.telegram.length)}</p>
          </Field>
        ) : isPending(telegram) ? (
          <ChoicesPending label={t.telegramBot} load={telegram} onRetry={loadTelegram} />
        ) : bots.length === 0 ? (
          <Nothing
            label={t.telegramBot}
            text={recipe === "digest" ? t.noBotsNeeded : t.noBots}
            to="/settings/telegram"
            action={t.addBot}
          />
        ) : (
          <>
            <Choice
              label={t.telegramBot}
              hint={t.telegramHintBot}
              error={said.bot}
              value={draft.bot}
              onValue={(bot) => change({ bot, chat: "" })}
            >
              <option value="">{recipe === "digest" ? rule.chooseChat : t.noTelegram}</option>
              <Options options={bots} />
            </Choice>
            {draft.bot ? (
              <ChatField
                key={draft.bot}
                hint={t.chatHint}
                error={said.chat}
                known={[...wrote, ...ruled]}
                value={chat}
                onValue={(next) => change({ chat: next })}
              />
            ) : null}
          </>
        )}
        {manySteps ? (
          <Field label={t.step}>
            <p className="t-sm t-muted">{t.manySteps(agent!.steps.length)}</p>
          </Field>
        ) : (
          <Field label={t.step} hint={t.stepHint} optional controlId={stepId}>
            <textarea
              id={stepId}
              className="input t-mono"
              rows={6}
              value={draft.step}
              onChange={(event) => change({ step: event.target.value })}
            />
          </Field>
        )}
        {draft.step.trim() && !manySteps && (
          <label className="t-sm">
            <input
              type="checkbox"
              checked={draft.stepNetwork}
              onChange={(event) => change({ stepNetwork: event.target.checked })}
            />{" "}
            {t.stepNetwork}
          </label>
        )}
        {error && (
          <p className="field__error" role="alert">
            {error}
          </p>
        )}
        {checked && Object.values(missing).some(Boolean) ? (
          <p className="field__error" role="alert">
            {t.somethingMissing}
          </p>
        ) : null}
        {summary !== null && (
          <div>
            <p className="t-sm">
              <strong>{t.summary}</strong>
            </p>
            <pre className="t-sm agents-summary">{summary}</pre>
          </div>
        )}
      </div>
    </Dialog>
  );
}
