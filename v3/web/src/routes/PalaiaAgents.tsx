/**
 * Agents (SPEC-704): palaia agents on this server — the list with each
 * agent's state, last and next run; its run journal; a run by hand and a
 * dry run; and a new agent from a recipe, shown as palaia's own plain
 * summary before it is created (the same summary `palaia_agent_create`
 * returns to an AI app before `confirm: true`).
 *
 * Changing an agent's instructions or tools afterwards is a conversation
 * with an AI app (`palaia_agent_update`) or a new agent; this screen keeps
 * to what a person does at a glance: look, run, test, switch off, delete.
 */
import { useCallback, useEffect, useId, useState } from "react";
import { useOutletContext } from "react-router-dom";

import {
  Button,
  ConfirmDialog,
  Dialog,
  EmptyState,
  ErrorState,
  Field,
  IconButton,
  LabeledInput,
  ListRow,
  LoadingState,
  NameInput,
  PageHeader,
  StatusPill,
  Switch,
  Table,
  useToast,
} from "../components";
import type {
  AgentRun,
  AgentSpecIn,
  AgentTestResult,
  AgentToolsAvailable,
  AgentView,
} from "../lib/api/client";
import { api, ApiError } from "../lib/api/client";
import { describeApiError } from "../lib/errors";
import type { EventStreamState } from "../lib/events";
import { exactTime, shortDateTime } from "../lib/format";
import { browserLocale, useLocale, useMessages } from "../lib/i18n";
import { LocaleProvider } from "../lib/LocaleProvider";
import { SparkleIcon, TrashIcon } from "../shell/icons";
import { palaiaAgentsMessages } from "./PalaiaAgents.messages";
import "./automations.css";

type Load = { data: AgentView[] | null; state: "loading" | "ready" | "off" | "error"; error: string | null };

/** A new agent's form, as plain fields. */
interface Draft {
  name: string;
  purpose: string;
  instructions: string;
  memory: string;
  schedule: string;
  bot: string;
  chat: string;
  step: string;
  stepNetwork: boolean;
}

const BLANK: Draft = {
  name: "",
  purpose: "",
  instructions: "",
  memory: "",
  schedule: "",
  bot: "",
  chat: "",
  step: "",
  stepNetwork: false,
};

const WATCH_SCRIPT = `import urllib.request

URL = "https://example.com/"  # the page to watch

with urllib.request.urlopen(URL, timeout=30) as response:
    print(response.read().decode("utf-8", "replace")[:20000])
`;

/** The two recipes SPEC-704 names. Their texts are instructions to the
 * agent's model and stay in English, the language of its rules. */
const RECIPES: { id: "watch" | "digest"; draft: Draft }[] = [
  {
    id: "watch",
    draft: {
      ...BLANK,
      name: "page-watch",
      purpose: "Watch a web page and tell me when it changes.",
      instructions:
        "The script step's output is the page's current text. Compare it with the note " +
        "'page state' in your memory. If there is no such note, write it and say nothing. " +
        "If the page changed in substance (not just a date or a counter), update the note " +
        "and send one short message saying what changed. Otherwise do nothing.",
      schedule: "0 * * * *",
      step: WATCH_SCRIPT,
      stepNetwork: true,
    },
  },
  {
    id: "digest",
    draft: {
      ...BLANK,
      name: "daily-digest",
      purpose: "Every morning, a short digest of what my memory gained yesterday.",
      instructions:
        "Look at what was added to or changed in your memory in the last 24 hours " +
        "(recent activity). Write a digest of at most eight lines, most important first, " +
        "and send it as one Telegram message. If nothing changed, send nothing.",
      schedule: "0 7 * * *",
    },
  },
];

function toSpec(draft: Draft): AgentSpecIn {
  const telegram = draft.bot.trim() && draft.chat.trim();
  return {
    purpose: draft.purpose.trim(),
    instructions: draft.instructions.trim(),
    tools: { memory: draft.memory || null, telegram: Boolean(telegram) },
    triggers: { schedule: draft.schedule.trim() ? [draft.schedule.trim()] : [] },
    steps: draft.step.trim()
      ? [{ name: "fetch", script: draft.step, network: draft.stepNetwork }]
      : [],
    reports_to: {
      telegram: telegram ? [{ bot: draft.bot.trim(), chat: draft.chat.trim() }] : [],
    },
  };
}

export function PalaiaAgents() {
  const [locale] = useState(() => browserLocale());
  return (
    <LocaleProvider locale={locale}>
      <AgentsScreen />
    </LocaleProvider>
  );
}

function AgentsScreen() {
  const t = useMessages(palaiaAgentsMessages);
  const locale = useLocale();
  const toast = useToast();
  const [load, setLoad] = useState<Load>({ data: null, state: "loading", error: null });
  const [creating, setCreating] = useState<Draft | null>(null);
  const [deleting, setDeleting] = useState<string | null>(null);
  const [deleteBusy, setDeleteBusy] = useState(false);
  const [deleteError, setDeleteError] = useState<string | null>(null);
  const [testing, setTesting] = useState<string | null>(null);

  const refresh = useCallback(() => {
    api
      .listAgents()
      .then((data) => setLoad({ data, state: "ready", error: null }))
      .catch((err: unknown) => {
        if (err instanceof ApiError && err.status === 404) {
          setLoad({ data: null, state: "off", error: null });
          return;
        }
        setLoad((prev) => ({ data: prev.data, state: "error", error: describeApiError(err, locale) }));
      });
  }, [locale]);
  // Issue 1288: a run that a schedule started ends while the page is open.
  const runs = useOutletContext<EventStreamState | undefined>()?.agentRunCount ?? 0;
  useEffect(refresh, [refresh, runs]);

  // A running agent changes on its own: look again while one runs.
  const anyRunning = load.data?.some((view) => view.running) ?? false;
  useEffect(() => {
    if (!anyRunning) return;
    const timer = window.setInterval(refresh, 3000);
    return () => window.clearInterval(timer);
  }, [anyRunning, refresh]);

  async function runNow(name: string) {
    try {
      const { state } = await api.runAgent(name);
      toast.show(state === "started" ? t.runStarted(name) : t.runQueued(name));
      refresh();
    } catch (err) {
      toast.show(describeApiError(err, locale));
    }
  }

  async function toggle(name: string, enabled: boolean) {
    try {
      await api.setAgentEnabled(name, enabled);
      toast.show(t.toggled(name, enabled));
      refresh();
    } catch (err) {
      toast.show(describeApiError(err, locale));
    }
  }

  async function confirmDelete() {
    if (!deleting) return;
    setDeleteBusy(true);
    setDeleteError(null);
    try {
      await api.deleteAgent(deleting);
      toast.show(t.deleted(deleting));
      setDeleting(null);
      refresh();
    } catch (err) {
      // An agent in use is refused with who uses it (409): shown here.
      setDeleteError(describeApiError(err, locale));
    } finally {
      setDeleteBusy(false);
    }
  }

  let body;
  if (load.state === "loading" && !load.data) {
    body = <LoadingState label={t.loading} />;
  } else if (load.state === "off") {
    body = <EmptyState title={t.off}>{t.offText}</EmptyState>;
  } else if (load.state === "error" && !load.data) {
    body = (
      <ErrorState title={t.loadFailed} onRetry={refresh}>
        {load.error}
      </ErrorState>
    );
  } else if (load.data && load.data.length === 0) {
    body = (
      <div className="stack">
        <EmptyState mark={<SparkleIcon className="icon icon--xl" />} title={t.emptyTitle}>
          {t.emptyText}
        </EmptyState>
        <div className="card">
          {RECIPES.map((recipe) => (
            <ListRow
              key={recipe.id}
              onClick={() => setCreating({ ...recipe.draft })}
              title={recipe.id === "watch" ? t.recipeWatch : t.recipeDigest}
              chevron
            />
          ))}
        </div>
      </div>
    );
  } else {
    body = (
      <div className="card">
        {(load.data ?? []).map((view) => (
          <AgentRow
            key={view.agent.name}
            view={view}
            onRun={() => void runNow(view.agent.name)}
            onTest={() => setTesting(view.agent.name)}
            onToggle={(enabled) => void toggle(view.agent.name, enabled)}
            onDelete={() => setDeleting(view.agent.name)}
          />
        ))}
      </div>
    );
  }

  return (
    <div className="stack">
      <PageHeader
        title={t.title}
        description={t.description}
        actions={
          load.state === "off" ? undefined : (
            <Button variant="primary" onClick={() => setCreating({ ...BLANK })}>
              {t.newAgent}
            </Button>
          )
        }
      />
      {body}
      {creating && (
        <NewAgentDialog
          initial={creating}
          onClose={() => setCreating(null)}
          onCreated={(name) => {
            setCreating(null);
            toast.show(t.created(name));
            refresh();
          }}
        />
      )}
      {testing && (
        <DryRunDialog
          name={testing}
          onClose={() => {
            setTesting(null);
            refresh();
          }}
        />
      )}
      <ConfirmDialog
        open={deleting !== null}
        onCancel={() => {
          setDeleting(null);
          setDeleteError(null);
        }}
        onConfirm={() => void confirmDelete()}
        title={deleting ? t.deleteTitle(deleting) : ""}
        confirmLabel={t.delete}
        destructive
        busy={deleteBusy}
      >
        <p>{t.deleteText}</p>
        {deleteError ? (
          <p className="field__error" role="alert">
            {deleteError}
          </p>
        ) : null}
      </ConfirmDialog>
    </div>
  );
}

function AgentRow({
  view,
  onRun,
  onTest,
  onToggle,
  onDelete,
}: {
  view: AgentView;
  onRun: () => void;
  onTest: () => void;
  onToggle: (enabled: boolean) => void;
  onDelete: () => void;
}) {
  const t = useMessages(palaiaAgentsMessages);
  const labelId = useId();
  const [showRuns, setShowRuns] = useState(false);
  const { agent, last_run: last } = view;
  const status = view.running ? (
    <StatusPill tone="info">{t.running}</StatusPill>
  ) : view.failing ? (
    <StatusPill tone="warn">{t.failing}</StatusPill>
  ) : agent.enabled ? (
    <StatusPill tone="ok">{t.on}</StatusPill>
  ) : (
    <StatusPill tone="neutral">{t.off_}</StatusPill>
  );
  return (
    <div className="automations-row">
      <div className="automations-row__head">
        <div className="automations-row__main">
          <span className="listrow__title t-mono" id={labelId}>
            {agent.name}
          </span>
          <span className="listrow__desc">{agent.purpose}</span>
          <span className="listrow__meta">
            {view.next_run ? (
              <span title={exactTime(view.next_run)}>
                {t.nextRun(shortDateTime(view.next_run))}
              </span>
            ) : (
              t.noSchedule
            )}
            {" · "}
            {last ? (
              <span title={exactTime(last.started_at)}>
                {t.lastRun(t.outcome(last.outcome), shortDateTime(last.started_at))}
              </span>
            ) : (
              t.neverRan
            )}
            {view.queued > 0 ? ` · ${t.queued(view.queued)}` : ""}
            {view.spent_this_month_usd > 0
              ? ` · ${t.spent(`$${view.spent_this_month_usd.toFixed(2)}`)}`
              : ""}
          </span>
          {view.telegram_chats.length > 0 && (
            <span className="listrow__meta">
              {t.chats(view.telegram_chats.map((c) => `${c.bot}/${c.chat}`).join(", "))}
            </span>
          )}
          {view.messenger_handle && (
            <span className="listrow__meta">{t.handle(view.messenger_handle)}</span>
          )}
        </div>
        <div className="automations-row__actions">
          {status}
          <Switch checked={agent.enabled} onChange={onToggle} labelledBy={labelId} />
        </div>
      </div>
      {view.failing && <p className="t-sm">{t.failingText}</p>}
      <div className="automations-row__tools">
        <Button size="sm" onClick={onRun}>
          {t.runNow}
        </Button>
        <Button size="sm" onClick={onTest} disabled={view.running}>
          {t.dryRun}
        </Button>
        <Button size="sm" aria-expanded={showRuns} onClick={() => setShowRuns((open) => !open)}>
          {t.runs}
        </Button>
        <IconButton title={t.delete} className="iconbtn--danger" onClick={onDelete}>
          <TrashIcon className="icon" />
        </IconButton>
      </div>
      {/* Loaded only when opened: one request per agent the person looks at. */}
      {showRuns && <RunJournal name={agent.name} lastRunId={last?.id ?? null} />}
    </div>
  );
}

function RunJournal({ name, lastRunId }: { name: string; lastRunId: number | null }) {
  const t = useMessages(palaiaAgentsMessages);
  const locale = useLocale();
  const [runs, setRuns] = useState<AgentRun[] | null>(null);
  const [error, setError] = useState<string | null>(null);

  useEffect(() => {
    api
      .agentRuns(name)
      .then((data) => {
        setRuns(data);
        setError(null);
      })
      .catch((err: unknown) => setError(describeApiError(err, locale)));
  }, [name, lastRunId, locale]);

  if (error) return <p className="t-sm">{error}</p>;
  if (runs === null) return <LoadingState lines={2} />;
  if (runs.length === 0) return <p className="t-sm t-muted">{t.runsEmpty}</p>;
  return (
    <Table
      caption={`${t.runs}: ${name}`}
      rows={runs}
      columns={[
        {
          key: "started",
          header: t.colStarted,
          render: (run) => <span title={exactTime(run.started_at)}>{shortDateTime(run.started_at)}</span>,
        },
        {
          key: "trigger",
          header: t.colTrigger,
          render: (run) => (run.test ? t.dryRunBadge : t.trigger(run.trigger)),
        },
        { key: "outcome", header: t.colOutcome, render: (run) => t.outcome(run.outcome) },
        {
          key: "duration",
          header: t.colDuration,
          render: (run) => `${Math.round(run.duration_seconds)} s`,
          cellClassName: "t-mono",
        },
        {
          key: "messages",
          header: t.colMessages,
          render: (run) => String(run.messages_sent),
          cellClassName: "t-mono",
        },
        { key: "detail", header: t.colDetail, render: (run) => run.detail },
      ]}
    />
  );
}

function DryRunDialog({ name, onClose }: { name: string; onClose: () => void }) {
  const t = useMessages(palaiaAgentsMessages);
  const locale = useLocale();
  const [message, setMessage] = useState("");
  const [busy, setBusy] = useState(false);
  const [result, setResult] = useState<AgentTestResult | null>(null);
  const [error, setError] = useState<string | null>(null);

  async function start() {
    setBusy(true);
    setError(null);
    try {
      setResult(await api.testAgent(name, message.trim() || undefined));
    } catch (err) {
      setError(describeApiError(err, locale));
    } finally {
      setBusy(false);
    }
  }

  return (
    <Dialog
      open
      onClose={onClose}
      title={t.testTitle(name)}
      description={t.testText}
      size="form"
      footer={
        <>
          <Button onClick={onClose}>{t.close}</Button>
          {!result && (
            <Button variant="primary" onClick={() => void start()} loading={busy}>
              {busy ? t.testRunning : t.testStart}
            </Button>
          )}
        </>
      }
    >
      {!result && (
        <LabeledInput
          label={t.testMessage}
          hint={t.testMessageHint}
          optional
          value={message}
          onChange={(event) => setMessage(event.target.value)}
        />
      )}
      {error && (
        <p className="t-sm" role="alert">
          {error}
        </p>
      )}
      {result && (
        <div className="stack">
          <p>
            {t.testOutcome(t.outcome(result.run.outcome))}
            {result.run.detail ? ` ${result.run.detail}` : ""}
          </p>
          {result.messages.length === 0 ? (
            <p className="t-muted">{t.testNoMessages}</p>
          ) : (
            <>
              <p>{t.testMessages}</p>
              <ul>
                {result.messages.map((sent, index) => (
                  <li key={index}>
                    <span className="t-mono">
                      {sent.bot}/{sent.chat}
                    </span>
                    : {sent.text}
                  </li>
                ))}
              </ul>
            </>
          )}
        </div>
      )}
    </Dialog>
  );
}

function NewAgentDialog({
  initial,
  onClose,
  onCreated,
}: {
  initial: Draft;
  onClose: () => void;
  onCreated: (name: string) => void;
}) {
  const t = useMessages(palaiaAgentsMessages);
  const locale = useLocale();
  const [draft, setDraft] = useState<Draft>(initial);
  const [tools, setTools] = useState<AgentToolsAvailable | null>(null);
  const [summary, setSummary] = useState<string | null>(null);
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const instructionsId = useId();
  const memoryId = useId();
  const stepId = useId();

  useEffect(() => {
    api
      .agentToolsAvailable()
      .then((available) => {
        setTools(available);
        setDraft((prev) =>
          prev.memory || available.memories.length === 0
            ? prev
            : { ...prev, memory: available.memories[0] },
        );
      })
      .catch((err: unknown) => setError(describeApiError(err, locale)));
  }, [locale]);

  function change<K extends keyof Draft>(key: K, value: Draft[K]) {
    setDraft((prev) => ({ ...prev, [key]: value }));
    // Any change makes the summary stale: check again before creating.
    setSummary(null);
  }

  async function check() {
    setBusy(true);
    setError(null);
    try {
      setSummary((await api.previewAgent(draft.name.trim(), toSpec(draft))).summary);
    } catch (err) {
      setError(describeApiError(err, locale));
    } finally {
      setBusy(false);
    }
  }

  async function create() {
    setBusy(true);
    setError(null);
    try {
      await api.createAgent(draft.name.trim(), toSpec(draft));
      onCreated(draft.name.trim());
    } catch (err) {
      setError(describeApiError(err, locale));
    } finally {
      setBusy(false);
    }
  }

  return (
    <Dialog
      open
      onClose={onClose}
      title={t.createTitle}
      description={t.createText}
      size="form"
      footer={
        <>
          <Button onClick={onClose}>{t.cancel}</Button>
          {summary === null ? (
            <Button variant="primary" onClick={() => void check()} loading={busy}>
              {busy ? t.checking : t.check}
            </Button>
          ) : (
            <Button variant="primary" onClick={() => void create()} loading={busy}>
              {busy ? t.creating : t.create}
            </Button>
          )}
        </>
      }
    >
      <div className="stack">
        <NameInput
          max={32}
          label={t.name}
          hint={t.nameHint}
          value={draft.name}
          onValue={(next) => change("name", next)}
        />
        <LabeledInput
          label={t.purpose}
          hint={t.purposeHint}
          value={draft.purpose}
          onChange={(event) => change("purpose", event.target.value)}
        />
        <Field label={t.instructions} hint={t.instructionsHint} controlId={instructionsId}>
          <textarea
            id={instructionsId}
            className="input"
            rows={5}
            value={draft.instructions}
            onChange={(event) => change("instructions", event.target.value)}
          />
        </Field>
        <Field label={t.memory} hint={t.memoryHint} controlId={memoryId}>
          <select
            id={memoryId}
            className="input"
            value={draft.memory}
            onChange={(event) => change("memory", event.target.value)}
          >
            <option value="">{t.noMemory}</option>
            {(tools?.memories ?? []).map((key) => (
              <option key={key} value={key}>
                {key}
              </option>
            ))}
          </select>
        </Field>
        <LabeledInput
          label={t.schedule}
          hint={t.scheduleHint}
          optional
          className="t-mono"
          value={draft.schedule}
          onChange={(event) => change("schedule", event.target.value)}
        />
        <LabeledInput
          label={t.telegramBot}
          optional
          value={draft.bot}
          onChange={(event) => change("bot", event.target.value)}
        />
        <LabeledInput
          label={t.telegramChat}
          hint={t.telegramHint}
          optional
          value={draft.chat}
          onChange={(event) => change("chat", event.target.value)}
        />
        <Field label={t.step} hint={t.stepHint} optional controlId={stepId}>
          <textarea
            id={stepId}
            className="input t-mono"
            rows={6}
            value={draft.step}
            onChange={(event) => change("step", event.target.value)}
          />
        </Field>
        {draft.step.trim() && (
          <label className="t-sm">
            <input
              type="checkbox"
              checked={draft.stepNetwork}
              onChange={(event) => change("stepNetwork", event.target.checked)}
            />{" "}
            {t.stepNetwork}
          </label>
        )}
        {error && (
          <p className="t-sm" role="alert">
            {error}
          </p>
        )}
        {summary !== null && (
          <div>
            <p className="t-sm">
              <strong>{t.summary}</strong>
            </p>
            <pre className="t-sm agents-summary">
              {summary}
            </pre>
          </div>
        )}
      </div>
    </Dialog>
  );
}
