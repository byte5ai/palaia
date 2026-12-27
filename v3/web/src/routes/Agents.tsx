/**
 * AI apps › Live sessions (SPEC-405): the AI sessions that registered with
 * palaia, and the messages moving between them.
 *
 * MASTERPLAN §5.4 trust rule #7: "the human can read along, join in, or
 * shut a conversation down." This tab is "read along" (always, live, no
 * reload); "Send a message" is "join in"; "End conversation" and "Remove"
 * are "shut down". Destructive controls stay in the dashboard (SPEC-304);
 * the session-monitor MCP App only links back here for them.
 *
 * Live updates ride the hub's event stream (`stream.agentActivityCount`,
 * bumped on every `session.*`/`message.*` event — see ../lib/events.ts);
 * there is no polling interval in this file.
 */
import { useCallback, useEffect, useId, useState } from "react";
import { useOutletContext } from "react-router-dom";

import "./apps.css";

import {
  Button,
  Card,
  CardHeader,
  Chip,
  ConfirmDialog,
  Dialog,
  ErrorState,
  Field,
  IconButton,
  InlineEmpty,
  ListRow,
  LoadingState,
  Skeleton,
  StatusPill,
  useToast,
} from "../components";
import type { StatusTone } from "../components";
import type {
  EnvelopeMetadata,
  MessageType,
  SearchHit,
  SessionRecord,
  Urgency,
  VaultSummary,
} from "../lib/api/client";
import { api } from "../lib/api/client";
import { describeApiError } from "../lib/errors";
import type { EventStreamState } from "../lib/events";
import { exactTime, timeAgo } from "../lib/format";
import { useLocale, useMessages } from "../lib/i18n";
import { AGENT_REFRESH_COALESCE_MS, useDebouncedValue } from "../lib/useDebouncedValue";
import { TrashIcon } from "../shell/icons";
import { agentsMessages } from "./Agents.messages";

const MAX_BODY_BYTES = 4096;

type AgentsText = (typeof agentsMessages.byLocale)["en"];

function typeLabels(t: AgentsText): Record<MessageType, string> {
  return {
    request: t.typeRequest,
    inform: t.typeInform,
    question: t.typeQuestion,
    handoff: t.typeHandoff,
    broadcast: t.typeBroadcast,
  };
}

function urgencyLabels(t: AgentsText): Record<Urgency, string> {
  return { low: t.urgencyLow, normal: t.urgencyNormal, high: t.urgencyHigh };
}

function sessionStatus(t: AgentsText): Record<SessionRecord["status"], { tone: StatusTone; label: string }> {
  return {
    active: { tone: "ok", label: t.statusActive },
    idle: { tone: "neutral", label: t.statusIdle },
    stale: { tone: "warn", label: t.statusStale },
  };
}

function messageState(t: AgentsText): Record<EnvelopeMetadata["state"], { tone: StatusTone; label: string }> {
  return {
    pending: { tone: "info", label: t.stateWaiting },
    delivered: { tone: "neutral", label: t.stateDelivered },
    acked: { tone: "ok", label: t.stateDone },
  };
}

function byteLength(text: string): number {
  return new TextEncoder().encode(text).length;
}

function SessionRow({ session, onRemoved }: { session: SessionRecord; onRemoved: () => void }) {
  const t = useMessages(agentsMessages);
  const locale = useLocale();
  const toast = useToast();
  const [confirming, setConfirming] = useState(false);
  const [busy, setBusy] = useState(false);
  const status = sessionStatus(t)[session.status];
  const seen = session.last_seen_at * 1000;

  async function remove() {
    setBusy(true);
    try {
      await api.deregisterSession(session.handle);
      toast.show(t.removedToast(session.handle));
      onRemoved();
    } catch (err) {
      toast.show(describeApiError(err));
    } finally {
      setBusy(false);
      setConfirming(false);
    }
  }

  return (
    <tr>
      <th scope="row">
        <span className="table__name">
          <span className="t-mono">{session.handle}</span>
          <span className="table__narrow" aria-hidden="true">
            <StatusPill tone={status.tone}>{status.label}</StatusPill>
          </span>
        </span>
      </th>
      <td>{session.scope || <span className="t-muted">{t.noTask}</span>}</td>
      <td className="table__secondary t-muted">
        {session.platform || t.unknownApp}
        {session.model ? ` · ${session.model}` : ""}
      </td>
      <td className="table__secondary t-meta" title={exactTime(seen, locale)}>
        {timeAgo(seen, undefined, locale)}
      </td>
      <td className="table__status">
        <StatusPill tone={status.tone}>{status.label}</StatusPill>
      </td>
      <td className="table__action">
        <IconButton
          title={t.remove}
          className="iconbtn--danger"
          onClick={() => setConfirming(true)}
          disabled={busy}
        >
          <TrashIcon className="icon" />
        </IconButton>
        <ConfirmDialog
          open={confirming}
          onCancel={() => setConfirming(false)}
          onConfirm={() => void remove()}
          title={t.removeTitle(session.handle)}
          confirmLabel={t.removeConfirm}
          destructive
          busy={busy}
        >
          <p>{t.removeText}</p>
        </ConfirmDialog>
      </td>
    </tr>
  );
}

function MessageRow({ flow, onEnded }: { flow: EnvelopeMetadata; onEnded: () => void }) {
  const t = useMessages(agentsMessages);
  const toast = useToast();
  const [open, setOpen] = useState(false);
  const [body, setBody] = useState<string | null>(null);
  const [loadingBody, setLoadingBody] = useState(false);
  const [ending, setEnding] = useState(false);
  const [confirmEnd, setConfirmEnd] = useState(false);
  const state = messageState(t)[flow.state];
  const bodyId = useId();

  async function toggle() {
    const next = !open;
    setOpen(next);
    if (next && body === null) {
      setLoadingBody(true);
      try {
        const detail = await api.envelopeDetail(flow.id);
        setBody(detail.item.envelope.body);
      } catch {
        setBody(t.bodyLoadFailed);
      } finally {
        setLoadingBody(false);
      }
    }
  }

  async function end() {
    setEnding(true);
    try {
      const result = await api.endConversation(flow.id);
      const n = result.expired.length;
      toast.show(n === 0 ? t.nothingWaiting : t.ended(n));
      onEnded();
    } catch (err) {
      toast.show(describeApiError(err));
    } finally {
      setEnding(false);
      setConfirmEnd(false);
    }
  }

  return (
    <div className="listrow listrow--stack">
      <button
        type="button"
        className="message-toggle"
        onClick={toggle}
        aria-expanded={open}
        aria-controls={bodyId}
      >
        <span className="listrow__main">
          <span className="listrow__title">{flow.subject}</span>
          <span className="listrow__desc">
            {t.flowMeta(flow.from, flow.recipient, typeLabels(t)[flow.type], urgencyLabels(t)[flow.urgency])}
          </span>
        </span>
        <StatusPill tone={state.tone}>{state.label}</StatusPill>
      </button>
      {open ? (
        <div className="stack stack--3" id={bodyId}>
          {loadingBody ? (
            <Skeleton height={40} />
          ) : (
            <p className="t-sm t-muted message-body">{body || t.noBody}</p>
          )}
          {flow.refs.length > 0 ? (
            <p className="t-sm t-muted">{t.linkedNotes(flow.refs.join(", "))}</p>
          ) : null}
          <div className="row">
            <Button size="sm" variant="destructive" onClick={() => setConfirmEnd(true)} disabled={ending}>
              {t.endConversation}
            </Button>
          </div>
        </div>
      ) : null}
      <ConfirmDialog
        open={confirmEnd}
        onCancel={() => setConfirmEnd(false)}
        onConfirm={() => void end()}
        title={t.endTitle}
        confirmLabel={t.endConversation}
        destructive
        busy={ending}
      >
        <p>{t.endText}</p>
      </ConfirmDialog>
    </div>
  );
}

function RefPicker({ refs, onChange }: { refs: string[]; onChange: (refs: string[]) => void }) {
  const t = useMessages(agentsMessages);
  const [vaults, setVaults] = useState<VaultSummary[]>([]);
  const [vaultKey, setVaultKey] = useState("");
  const [query, setQuery] = useState("");
  const [hits, setHits] = useState<SearchHit[]>([]);

  useEffect(() => {
    api
      .listVaults()
      .then((list) => {
        setVaults(list);
        if (list.length > 0) setVaultKey(list[0].key);
      })
      .catch(() => setVaults([]));
  }, []);

  useEffect(() => {
    const handle = setTimeout(() => {
      if (!vaultKey || !query.trim()) {
        setHits([]);
        return;
      }
      api
        .search(vaultKey, query)
        .then(setHits)
        .catch(() => setHits([]));
    }, 250);
    return () => clearTimeout(handle);
  }, [vaultKey, query]);

  function add(permalink: string) {
    const ref = `memory://${permalink}`;
    if (!refs.includes(ref)) onChange([...refs, ref]);
    setQuery("");
    setHits([]);
  }

  if (vaults.length === 0) return null;

  return (
    <div className="stack stack--2">
      <span className="field__label">
        {t.linkNote}
        <span className="field__optional">{t.optional}</span>
      </span>
      <div className="row row--tight">
        {vaults.length > 1 ? (
          <select
            className="input input--short"
            aria-label={t.memoryToSearch}
            value={vaultKey}
            onChange={(event) => setVaultKey(event.target.value)}
          >
            {vaults.map((vault) => (
              <option key={vault.key} value={vault.key}>
                {vault.key}
              </option>
            ))}
          </select>
        ) : null}
        <input
          className="input"
          aria-label={t.searchToLink}
          placeholder={t.searchToLink}
          value={query}
          onChange={(event) => setQuery(event.target.value)}
        />
      </div>
      {hits.length > 0 ? (
        <div className="card card--flat">
          {hits.slice(0, 5).map((hit) => (
            <ListRow key={hit.permalink} onClick={() => add(hit.permalink)} title={hit.title} description={hit.permalink} />
          ))}
        </div>
      ) : null}
      {refs.length > 0 ? (
        <div className="row row--wrap row--tight">
          {refs.map((ref) => (
            <Chip key={ref} mono>
              {ref}
              <button
                type="button"
                className="linklike"
                onClick={() => onChange(refs.filter((r) => r !== ref))}
                aria-label={t.removeRef(ref)}
              >
                ×
              </button>
            </Chip>
          ))}
        </div>
      ) : null}
    </div>
  );
}

function ComposeDialog({
  open,
  onClose,
  sessions,
  onSent,
}: {
  open: boolean;
  onClose: () => void;
  sessions: SessionRecord[];
  onSent: () => void;
}) {
  const t = useMessages(agentsMessages);
  const toast = useToast();
  const typeId = useId();
  const urgencyId = useId();
  const [to, setTo] = useState("");
  const [type, setType] = useState<MessageType>("inform");
  const [subject, setSubject] = useState("");
  const [body, setBody] = useState("");
  const [urgency, setUrgency] = useState<Urgency>("normal");
  const [expectsReply, setExpectsReply] = useState(false);
  const [refs, setRefs] = useState<string[]>([]);
  const [sending, setSending] = useState(false);
  const [error, setError] = useState<string | null>(null);

  const bodyBytes = byteLength(body);
  const overBody = bodyBytes > MAX_BODY_BYTES;

  function reset() {
    setTo("");
    setSubject("");
    setBody("");
    setRefs([]);
    setExpectsReply(false);
    setError(null);
  }

  async function send() {
    setError(null);
    if (!to.trim() || !subject.trim()) {
      setError(t.fillIn);
      return;
    }
    if (overBody) {
      setError(t.overLimitError(bodyBytes, MAX_BODY_BYTES));
      return;
    }
    setSending(true);
    try {
      await api.sendAsOwner({
        type,
        to: to.trim(),
        subject: subject.trim(),
        body,
        urgency,
        expects_reply: expectsReply,
        refs: refs.length > 0 ? refs : undefined,
      });
      toast.show(t.sent);
      reset();
      onClose();
      onSent();
    } catch (err) {
      setError(describeApiError(err));
    } finally {
      setSending(false);
    }
  }

  return (
    <Dialog
      open={open}
      onClose={onClose}
      size="form"
      title={t.composeTitle}
      description={t.composeDescription}
      footer={
        <>
          <Button onClick={onClose} disabled={sending}>
            {t.cancel}
          </Button>
          <Button variant="primary" onClick={send} loading={sending}>
            {sending ? t.sending : t.send}
          </Button>
        </>
      }
    >
      <Field label={t.toLabel} hint={t.toHint}>
        <input
          className="input"
          list="session-handles"
          placeholder={t.toPlaceholder}
          value={to}
          onChange={(event) => setTo(event.target.value)}
        />
        <datalist id="session-handles">
          {sessions.map((session) => (
            <option key={session.handle} value={session.handle} />
          ))}
          <option value="*">{t.everySession}</option>
        </datalist>
      </Field>
      <div className="row row--wrap row--top">
        <Field label={t.typeLabel} controlId={typeId}>
          <select
            id={typeId}
            className="input"
            value={type}
            onChange={(event) => setType(event.target.value as MessageType)}
          >
            {Object.entries(typeLabels(t)).map(([value, label]) => (
              <option key={value} value={value}>
                {label}
              </option>
            ))}
          </select>
        </Field>
        <Field label={t.priorityLabel} controlId={urgencyId}>
          <select
            id={urgencyId}
            className="input"
            value={urgency}
            onChange={(event) => setUrgency(event.target.value as Urgency)}
          >
            {Object.entries(urgencyLabels(t)).map(([value, label]) => (
              <option key={value} value={value}>
                {label}
              </option>
            ))}
          </select>
        </Field>
      </div>
      <Field label={t.subjectLabel}>
        <input
          className="input"
          maxLength={200}
          value={subject}
          onChange={(event) => setSubject(event.target.value)}
        />
      </Field>
      <Field
        label={t.messageLabel}
        hint={overBody ? undefined : t.bytesOf(bodyBytes, MAX_BODY_BYTES)}
        error={overBody ? t.bytesOver(bodyBytes, MAX_BODY_BYTES) : undefined}
      >
        <textarea className="input" rows={4} value={body} onChange={(event) => setBody(event.target.value)} />
      </Field>
      <RefPicker refs={refs} onChange={setRefs} />
      <label className="checkrow">
        <input type="checkbox" checked={expectsReply} onChange={(event) => setExpectsReply(event.target.checked)} />
        <span>{t.needsReply}</span>
      </label>
      {error ? (
        <p className="field__error" role="alert">
          {error}
        </p>
      ) : null}
    </Dialog>
  );
}

export function Agents() {
  const t = useMessages(agentsMessages);
  const stream = useOutletContext<EventStreamState>();
  const [sessions, setSessions] = useState<SessionRecord[] | null>(null);
  const [sessionsError, setSessionsError] = useState<string | null>(null);
  const [flows, setFlows] = useState<EnvelopeMetadata[] | null>(null);
  const [flowsError, setFlowsError] = useState<string | null>(null);
  const [composing, setComposing] = useState(false);

  const refresh = useCallback(() => {
    api
      .listSessions()
      .then((result) => {
        setSessions(result.sessions);
        setSessionsError(null);
      })
      .catch((err) => setSessionsError(describeApiError(err)));
    api
      .messageFlows({ limit: 50 })
      .then((result) => {
        setFlows(result.flows);
        setFlowsError(null);
      })
      .catch((err) => setFlowsError(describeApiError(err)));
  }, []);

  // No polling loop (SPEC-405 #1): fetched once on mount, then again only
  // when the event stream reports a session.*/message.* event. Issue 384: a
  // burst of events is one refetch, read once the count holds still.
  const activity = useDebouncedValue(stream.agentActivityCount, AGENT_REFRESH_COALESCE_MS);
  useEffect(() => {
    refresh();
  }, [activity, refresh]);

  const hasSessions = (sessions?.length ?? 0) > 0;

  return (
    <section className="stack">
      <div className="sessions-intro">
        <p>{t.intro}</p>
        <div className="row row--wrap">
          {!hasSessions ? <span className="t-sm t-muted">{t.noSessionToSend}</span> : null}
          <Button onClick={() => setComposing(true)} disabled={!hasSessions}>
            {t.sendMessage}
          </Button>
        </div>
      </div>

      <Card>
        <CardHeader
          title={t.sessionsTitle}
          description={sessions && sessions.length > 0 ? t.sessionsCount(sessions.length) : undefined}
        />
        {sessionsError && sessions === null ? (
          <div className="card__body">
            <ErrorState title={t.sessionsLoadFailed} details={sessionsError} onRetry={refresh} />
          </div>
        ) : sessions === null ? (
          <div className="card__body">
            <LoadingState label={t.sessionsLoading} lines={2} />
          </div>
        ) : sessions.length === 0 ? (
          <InlineEmpty>{t.noSessions}</InlineEmpty>
        ) : (
          <div className="table-wrap">
            <table className="table table--flush">
              <caption className="sr-only">{t.liveSessions}</caption>
              <thead>
                <tr>
                  <th scope="col">{t.colSession}</th>
                  <th scope="col">{t.colWorking}</th>
                  <th scope="col" className="table__secondary">
                    {t.colApp}
                  </th>
                  <th scope="col" className="table__secondary">
                    {t.colLastSeen}
                  </th>
                  <th scope="col" className="table__status">
                    {t.colStatus}
                  </th>
                  <th scope="col">
                    <span className="sr-only">{t.colAction}</span>
                  </th>
                </tr>
              </thead>
              <tbody>
                {sessions.map((session) => (
                  <SessionRow key={session.handle} session={session} onRemoved={refresh} />
                ))}
              </tbody>
            </table>
          </div>
        )}
      </Card>

      <Card>
        <CardHeader title={t.messagesTitle} />
        {flowsError && flows === null ? (
          <div className="card__body">
            <ErrorState title={t.messagesLoadFailed} details={flowsError} onRetry={refresh} />
          </div>
        ) : flows === null ? (
          <div className="card__body">
            <LoadingState label={t.messagesLoading} lines={2} />
          </div>
        ) : flows.length === 0 ? (
          <InlineEmpty>{t.noMessages}</InlineEmpty>
        ) : (
          <div className="list">
            {flows.map((flow) => (
              <MessageRow key={flow.id} flow={flow} onEnded={refresh} />
            ))}
          </div>
        )}
      </Card>

      <ComposeDialog
        open={composing}
        onClose={() => setComposing(false)}
        sessions={sessions ?? []}
        onSent={refresh}
      />
    </section>
  );
}
