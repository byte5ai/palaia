/**
 * Agents (SPEC-704): palaia agents on this server — the list with each
 * agent's state, last and next run; its run journal; a run by hand and a
 * dry run; and a new agent from a recipe, shown as palaia's own plain
 * summary before it is created (the same summary `palaia_agent_create`
 * returns to an AI app before `confirm: true`). "Change" opens the same
 * form for an agent that exists (issue 1377, `AgentDialog.tsx`).
 */
import { useCallback, useEffect, useId, useState } from "react";
import { useOutletContext } from "react-router-dom";

import {
  Button,
  ConfirmDialog,
  Dialog,
  EmptyState,
  ErrorState,
  IconButton,
  LabeledInput,
  ListRow,
  LoadingState,
  PageHeader,
  StatusPill,
  Switch,
  Table,
  useToast,
} from "../components";
import type {
  AgentRun,
  AgentTestResult,
  AgentView,
} from "../lib/api/client";
import { api, ApiError } from "../lib/api/client";
import { describeApiError } from "../lib/errors";
import type { EventStreamState } from "../lib/events";
import { exactTime, shortDateTime } from "../lib/format";
import { browserLocale, useLocale, useMessages } from "../lib/i18n";
import { LocaleProvider } from "../lib/LocaleProvider";
import { SparkleIcon, TrashIcon } from "../shell/icons";
import { AgentDialog, NoModel, type Start } from "./AgentDialog";
import { palaiaAgentsMessages } from "./PalaiaAgents.messages";
import "./automations.css";

type Load = { data: AgentView[] | null; state: "loading" | "ready" | "off" | "error"; error: string | null };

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
  const [creating, setCreating] = useState<Start | null>(null);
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
          <ListRow onClick={() => setCreating({ recipe: "watch" })} title={t.recipeWatch} chevron />
          <ListRow onClick={() => setCreating({ recipe: "digest" })} title={t.recipeDigest} chevron />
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
            onChange={() => setCreating({ agent: view.agent })}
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
            <Button variant="primary" onClick={() => setCreating({})}>
              {t.newAgent}
            </Button>
          )
        }
      />
      {body}
      {creating && (
        <AgentDialog
          start={creating}
          onClose={() => setCreating(null)}
          onSaved={(name) => {
            toast.show(creating.agent ? t.changed(name) : t.created(name));
            setCreating(null);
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
  onChange,
  onDelete,
}: {
  view: AgentView;
  onRun: () => void;
  onTest: () => void;
  onToggle: (enabled: boolean) => void;
  onChange: () => void;
  onDelete: () => void;
}) {
  const t = useMessages(palaiaAgentsMessages);
  const labelId = useId();
  const [showRuns, setShowRuns] = useState(false);
  const { agent, last_run: last } = view;
  // Nothing it does works before one is chosen, so "On" would mislead.
  const noModel = agent.mode === "model" && view.model?.choice === "none";
  const status = view.running ? (
    <StatusPill tone="info">{t.running}</StatusPill>
  ) : view.failing ? (
    <StatusPill tone="warn">{t.failing}</StatusPill>
  ) : agent.enabled && noModel ? (
    <StatusPill tone="warn">{t.noModel}</StatusPill>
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
      {noModel && <NoModel />}
      {view.failing && !noModel && <p className="t-sm">{t.failingText}</p>}
      <div className="automations-row__tools">
        <Button size="sm" onClick={onRun}>
          {t.runNow}
        </Button>
        <Button size="sm" onClick={onTest} disabled={view.running}>
          {t.dryRun}
        </Button>
        <Button size="sm" onClick={onChange}>
          {t.change}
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
