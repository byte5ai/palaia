/**
 * The form for one Telegram rule: which chat of which bot goes to whom
 * (issue 1359). Everything palaia knows is chosen from a list: the chats that
 * wrote to the bot, the palaia agents, the open Claude Code sessions, the AI
 * apps. Typing is left for what palaia has not seen yet.
 */
import { useEffect, useEffectEvent, useId, useState, type ReactNode } from "react";

import {
  Button,
  Disclosure,
  Field,
  IconButton,
  LabeledInput,
  LinkButton,
  NumberInput,
  RestrictedInput,
  useToast,
  wholeNumber,
} from "../components";
import type {
  SessionRecord,
  TargetInfo,
  TelegramBotStatus,
  TelegramChannelSession,
  TelegramDestination,
  TelegramDestinationKind,
  TelegramMessageType,
  TelegramRecentMessage,
  TelegramRouteInput,
  TelegramStatus,
  TelegramUrgency,
} from "../lib/api/client";
import { api } from "../lib/api/client";
import { useMessages } from "../lib/i18n";
import { TrashIcon } from "../shell/icons";
import { telegramMessages } from "./Telegram.messages";
import { telegramRuleMessages } from "./TelegramRule.messages";
import { parseSenders, telegramSendersMessages } from "./TelegramSenders.messages";
import { SessionFields } from "./TelegramSession";
import { DEFAULT_CHANNEL } from "./telegramSessionNames";

/** The routing wildcard: every chat the bot receives from, or every AI app. */
const EVERY = "*";
/** An example value for the form, not a word. */
const APP_EXAMPLE = "abc123handle";
/** The choice that opens the text field; no chat, app or session is called so. */
const OTHER = " other";
/** How many calls a rule makes to an external agent per hour unless told otherwise. */
const DEFAULT_TARGET_CALLS = 20;
/** Whether the hub looks for several AI apps with this instead of one: it
 * takes that only as a message to a group. */
const isGroup = (to: string) => to === EVERY || /^capability:/i.test(to);
/** What the hub accepts as a chat: a numeric id or a public name. */
const CHAT_RE = /^(-?[1-9]\d*|@[A-Za-z0-9_]{5,32})$/;

/** The rule being written: a fresh one (possibly started from a dropped
 * message), or an existing one addressed by its bot and chat. */
export interface RouteDraft {
  original: { bot: string; chat: string } | null;
  bot: string;
  chat: string;
  destination: TelegramDestination;
  senders: number[];
}

/** An AI app as a person tells it from others; its handle alone is random. */
function appLabel(app: SessionRecord): string {
  const known = [app.agent_kind, app.host, app.scope].filter(Boolean).join(" · ");
  return known ? `${known} (${app.handle})` : app.handle;
}

interface Option {
  value: string;
  label: string;
}

function Options({ options }: { options: Option[] }) {
  return options.map((option) => (
    <option key={option.value} value={option.value}>
      {option.label}
    </option>
  ));
}

function Choice({
  label,
  hint,
  value,
  onValue,
  children,
}: {
  label: string;
  hint?: ReactNode;
  value: string;
  onValue: (value: string) => void;
  children: ReactNode;
}) {
  const id = useId();
  return (
    <Field label={label} hint={hint} controlId={id}>
      <select id={id} className="input" value={value} onChange={(event) => onValue(event.target.value)}>
        {children}
      </select>
    </Field>
  );
}

/** Choose one that palaia knows, or "Another…" and type it. */
function KnownOrTyped({
  label,
  hint,
  every,
  known,
  knownLabel,
  other,
  typedLabel,
  placeholder,
  convert,
  problem,
  value,
  onValue,
}: {
  label: string;
  hint?: string;
  every: string;
  known: Option[];
  knownLabel?: string;
  other: string;
  typedLabel: string;
  placeholder: string;
  convert?: (raw: string) => string;
  problem?: (value: string) => ReactNode;
  value: string;
  onValue: (value: string) => void;
}) {
  const [typing, setTyping] = useState(false);
  // What a rule names although palaia has not seen it stays choosable, so
  // editing the rule never silently points it elsewhere.
  const all =
    typing || value === "" || value === EVERY || known.some((option) => option.value === value)
      ? known
      : [{ value, label: value }, ...known];
  return (
    <>
      <Choice
        label={label}
        hint={hint}
        value={typing ? OTHER : value}
        onValue={(next) => {
          setTyping(next === OTHER);
          onValue(next === OTHER ? "" : next);
        }}
      >
        <option value={EVERY}>{every}</option>
        {knownLabel && all.length > 0 ? (
          <optgroup label={knownLabel}>
            <Options options={all} />
          </optgroup>
        ) : (
          <Options options={all} />
        )}
        <option value={OTHER}>{other}</option>
      </Choice>
      {typing ? (
        <RestrictedInput
          label={typedLabel}
          placeholder={placeholder}
          convert={convert}
          problem={problem}
          value={value}
          onValue={onValue}
        />
      ) : null}
    </>
  );
}

/** What is missing is created in a tab of its own, so the half-filled rule
 * stays (issue 1368); the lists are read again when the person comes back. */
function Missing({ label, text, to, action }: { label: string; text: string; to: string; action: string }) {
  const t = useMessages(telegramRuleMessages);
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

/** The chats that wrote to `bot`, newest first. A rule names a chat by its
 * number; the public name is only what a person reads, because it can move to
 * somebody else (issue 1391). */
function chatsOf(recent: TelegramRecentMessage[], bot: string, named: (type: string, chat: string) => string): Option[] {
  const found = new Map<string, string>();
  for (const entry of recent) {
    if (entry.bot !== bot) continue;
    const id = String(entry.chat_id);
    if (!found.has(id)) found.set(id, named(entry.chat_type, entry.chat_username ? `@${entry.chat_username}` : id));
  }
  return [...found].map(([value, label]) => ({ value, label }));
}

/** The number of the chat a rule goes by its public name for, if exactly one
 * chat that wrote to the bot had that name; else `chat` as it is. */
function byNumber(recent: TelegramRecentMessage[], bot: string, chat: string): string {
  if (!chat.startsWith("@")) return chat;
  const name = chat.slice(1).toLowerCase();
  const ids = new Set(
    recent
      .filter((entry) => entry.bot === bot && entry.chat_username?.toLowerCase() === name)
      .map((entry) => String(entry.chat_id)),
  );
  return ids.size === 1 ? [...ids][0]! : chat;
}

const sessionKey = (profile: string, name: string) => `${profile}/${name}`;

export function TelegramRuleForm({
  draft,
  status,
  agents,
  grantedProfiles,
  explain,
  onReturn,
  onSaved,
  onCancel,
}: {
  draft: RouteDraft;
  status: TelegramStatus;
  /** The names of the palaia agents. */
  agents: string[];
  /** Tool sets with a send permission: only their sessions can receive (issue 494). */
  grantedProfiles: string[];
  explain: (error: unknown) => string;
  /** The person came back from another tab, where they may have created what
   * was missing here. */
  onReturn: () => void;
  onSaved: (status: TelegramStatus) => void;
  onCancel: () => void;
}) {
  const t = useMessages(telegramRuleMessages);
  const page = useMessages(telegramMessages);
  const sendersText = useMessages(telegramSendersMessages);
  const toast = useToast();
  const start = draft.destination;
  const [bot, setBot] = useState(draft.bot || status.bots[0]?.key || "");
  const [chat, setChat] = useState(() => byNumber(status.recent, draft.bot, draft.chat));
  const [kind, setKind] = useState<TelegramDestinationKind>(start.kind);
  const [chosenAgents, setChosenAgents] = useState<string[]>(start.agents ?? []);
  const [to, setTo] = useState(start.to ?? EVERY);
  const [messageType, setMessageType] = useState<TelegramMessageType>(
    isGroup(start.to ?? EVERY) ? "inform" : (start.message_type ?? "inform"),
  );
  const [urgency, setUrgency] = useState<TelegramUrgency>(start.urgency ?? "normal");
  const [chosenVault, setVault] = useState(start.vault ?? "");
  const vault = chosenVault || (status.vaults[0] ?? "");
  const [eventLabel, setEventLabel] = useState(start.label ?? "");
  const [targetName, setTargetName] = useState(start.target ?? "");
  const [targetCalls, setTargetCalls] = useState(
    String(start.max_calls_per_hour ?? DEFAULT_TARGET_CALLS),
  );
  const [targets, setTargets] = useState<TargetInfo[] | null>(null);
  const [apps, setApps] = useState<SessionRecord[]>([]);
  const [senders, setSenders] = useState(draft.senders.join(", "));
  const senderIds = parseSenders(senders);
  const [saving, setSaving] = useState(false);
  const [error, setError] = useState<string | null>(null);

  // The open sessions that may answer here. A rule that names another one,
  // or none being open, starts with the fields to type it.
  const open = status.sessions.filter(
    (session) => session.listening && grantedProfiles.includes(session.profile),
  );
  const first: TelegramChannelSession | undefined = open[0];
  const [channel, setChannel] = useState(start.session ?? first?.name ?? DEFAULT_CHANNEL);
  const [profile, setProfile] = useState(start.profile ?? first?.profile ?? grantedProfiles[0] ?? "");
  const [typingSession, setTypingSession] = useState(false);
  const sessionOpen = open.some((s) => s.name === channel && s.profile === profile);
  const typedSession = typingSession || !sessionOpen;

  const [returned, setReturned] = useState(0);
  const back = useEffectEvent(() => {
    setReturned((count) => count + 1);
    onReturn();
  });
  useEffect(() => {
    const listener = () => back();
    window.addEventListener("focus", listener);
    return () => window.removeEventListener("focus", listener);
  }, []);

  useEffect(() => {
    let cancelled = false;
    if (kind === "target") {
      api
        .listTargets()
        .then((list) => !cancelled && setTargets(list))
        .catch(() => !cancelled && setTargets([]));
    }
    if (kind === "messenger") {
      api
        .listSessions()
        .then((list) => !cancelled && setApps(list.sessions))
        // The names can still be typed.
        .catch(() => {});
    }
    return () => {
      cancelled = true;
    };
  }, [kind, returned]);

  const kinds: { value: TelegramDestinationKind; label: string; hint: string }[] = [
    { value: "agent", label: t.agent, hint: t.agentHint },
    { value: "session", label: t.session, hint: t.sessionHint },
    { value: "target", label: t.target, hint: t.targetHint },
    { value: "inbox", label: t.inbox, hint: t.inboxHint },
    { value: "event", label: t.event, hint: t.eventHint },
    {
      value: "messenger",
      label: t.messenger,
      hint: status.messenger ? t.messengerHint : t.noMessenger,
    },
  ];

  // One row at least; names a rule holds although the agent is gone stay.
  const rows = chosenAgents.length > 0 ? chosenAgents : agents.slice(0, 1);
  const free = agents.filter((name) => !rows.includes(name));
  const vaults = vault && !status.vaults.includes(vault) ? [...status.vaults, vault] : status.vaults;
  const target = targets?.find((info) => info.target.name === targetName) ?? null;
  const openApps = apps.filter((app) => app.status !== "stale");
  const group = isGroup(to.trim());
  // One app is never a group; a typed text may be one the hub searches with.
  const oneApp = openApps.some((app) => app.handle === to);
  const sentAs = group ? "broadcast" : oneApp && messageType === "broadcast" ? "inform" : messageType;
  const chatValid = chat === EVERY || CHAT_RE.test(chat);

  function destination(): TelegramDestination {
    switch (kind) {
      case "messenger":
        return { kind, to: to.trim(), message_type: sentAs, urgency };
      case "inbox":
        return { kind, vault };
      case "agent":
        return { kind, agents: rows };
      case "session":
        return { kind, session: channel, profile };
      case "target":
        return { kind, target: targetName, max_calls_per_hour: Number(targetCalls) };
      default:
        return { kind, label: eventLabel.trim() || null };
    }
  }

  const complete =
    bot !== "" &&
    // A rule made before this check keeps the chat it has.
    (chatValid || chat === draft.original?.chat) &&
    senderIds !== null &&
    (kind !== "messenger" || to.trim() !== "") &&
    (kind !== "inbox" || vault !== "") &&
    (kind !== "agent" || rows.length > 0) &&
    (kind !== "session" || (channel !== "" && profile !== "")) &&
    (kind !== "target" || (targetName !== "" && wholeNumber(targetCalls, 1, 1000) !== null));

  async function save() {
    setSaving(true);
    setError(null);
    const body: TelegramRouteInput = {
      bot,
      chat,
      destination: destination(),
      // Left out for a rule open to everyone: a replaced rule without it
      // accepts every sender again.
      ...(senderIds?.length ? { senders: senderIds } : {}),
    };
    try {
      const saved = draft.original
        ? await api.replaceTelegramRoute(draft.original.bot, draft.original.chat, body)
        : await api.createTelegramRoute(body);
      toast.show(page.ruleSaved);
      onSaved(saved);
    } catch (err) {
      setError(explain(err));
    } finally {
      setSaving(false);
    }
  }

  return (
    <div className="settings-form">
      <Choice label={t.bot} value={bot} onValue={setBot}>
        <Options options={status.bots.map((b: TelegramBotStatus) => ({ value: b.key, label: b.label }))} />
      </Choice>
      <KnownOrTyped
        label={t.chat}
        hint={chat === EVERY ? t.everyChatHint : chat.startsWith("@") && chat === draft.original?.chat ? t.byName : undefined}
        every={t.everyChat}
        known={chatsOf(status.recent, bot, t.chatNamed)}
        knownLabel={t.wroteToBot}
        other={t.otherChat}
        typedLabel={t.chatField}
        placeholder="-1001234567890"
        convert={(raw) => raw.replace(/\s+/g, "")}
        problem={(value) => (CHAT_RE.test(value) ? undefined : t.chatInvalid)}
        value={chat}
        onValue={setChat}
      />
      <Choice
        label={t.recipient}
        hint={kinds.find((option) => option.value === kind)?.hint}
        value={kind}
        onValue={(value) => setKind(value as TelegramDestinationKind)}
      >
        <Options options={kinds} />
      </Choice>

      {kind === "agent" && rows.length === 0 ? (
        <Missing label={t.agentField} text={t.noAgents} to="/agents" action={t.createAgent} />
      ) : null}
      {kind === "agent" && rows.length > 0 ? (
        <>
          {rows.map((name, index) => (
            <div key={index} className="row settings-row--end">
              <div className="grow">
                <Choice
                  label={rows.length > 1 ? t.agentNumber(index + 1) : t.agentField}
                  value={name}
                  onValue={(next) => setChosenAgents(rows.map((row) => (row === name ? next : row)))}
                >
                  <Options options={[name, ...free].sort().map((value) => ({ value, label: value }))} />
                </Choice>
              </div>
              {rows.length > 1 ? (
                <IconButton
                  title={t.removeAgent(name)}
                  className="iconbtn--danger"
                  onClick={() => setChosenAgents(rows.filter((row) => row !== name))}
                >
                  <TrashIcon />
                </IconButton>
              ) : null}
            </div>
          ))}
          {rows.length > 1 ? <p className="t-sm t-muted">{t.severalAgents}</p> : null}
          {free.length > 0 ? (
            <div>
              <button
                type="button"
                className="linklike"
                onClick={() => setChosenAgents([...rows, free[0]!])}
              >
                {t.addAgent}
              </button>
            </div>
          ) : null}
        </>
      ) : null}

      {kind === "session" && open.length > 0 ? (
        <Choice
          label={t.sessionField}
          value={typedSession ? OTHER : sessionKey(profile, channel)}
          onValue={(value) => {
            const picked = open.find((s) => sessionKey(s.profile, s.name) === value);
            setTypingSession(!picked);
            if (picked) {
              setChannel(picked.name);
              setProfile(picked.profile);
            }
          }}
        >
          <Options
            options={open.map((s) => ({
              value: sessionKey(s.profile, s.name),
              label: t.sessionNamed(s.name, s.host),
            }))}
          />
          <option value={OTHER}>{t.otherSession}</option>
        </Choice>
      ) : null}
      {kind === "session" && typedSession ? (
        <SessionFields
          name={channel}
          onNameChange={(name) => {
            // Typing the name of an open session must not close the field.
            setTypingSession(true);
            setChannel(name);
          }}
          profile={profile}
          onProfileChange={(next) => {
            setTypingSession(true);
            setProfile(next);
          }}
          profiles={grantedProfiles}
          sessions={status.sessions}
          available={status.session_routing}
        />
      ) : null}

      {kind === "target" && targets?.length === 0 ? (
        <Missing
          label={t.target}
          text={t.noTargets}
          to="/automations?view=targets"
          action={t.createTarget}
        />
      ) : null}
      {kind === "target" && targets?.length !== 0 ? (
        <Choice
          label={t.target}
          hint={target ? (target.capabilities.can_reply ? t.targetReplies : t.targetNoReply) : undefined}
          value={targetName}
          onValue={setTargetName}
        >
          <option value="">{t.chooseTarget}</option>
          <Options
            options={(targets ?? []).map((info) => ({
              value: info.target.name,
              label: info.target.label || info.target.name,
            }))}
          />
        </Choice>
      ) : null}

      {kind === "inbox" && vaults.length === 0 ? (
        <Missing label={t.inbox} text={t.noMemory} to="/memories" action={t.createMemory} />
      ) : null}
      {kind === "inbox" && vaults.length > 0 ? (
        <Choice label={t.inbox} value={vault} onValue={setVault}>
          <Options options={vaults.map((value) => ({ value, label: value }))} />
        </Choice>
      ) : null}

      {kind === "messenger" ? (
        <KnownOrTyped
          label={t.app}
          every={t.everyApp}
          known={openApps.map((app) => ({ value: app.handle, label: appLabel(app) }))}
          other={t.otherApp}
          typedLabel={t.appField}
          placeholder={APP_EXAMPLE}
          value={to}
          onValue={setTo}
        />
      ) : null}

      <Disclosure summary={t.advanced} defaultOpen={draft.senders.length > 0}>
        <div className="stack stack--4">
          <RestrictedInput
            label={sendersText.label}
            optional
            hint={kind === "session" ? `${sendersText.hint} ${sendersText.sessionHint}` : sendersText.hint}
            // Not put right while typing: a name that vanished would leave the
            // rule open to everyone.
            problem={(text) => (parseSenders(text) === null ? sendersText.invalid : undefined)}
            value={senders}
            onValue={setSenders}
          />
          {kind === "event" ? (
            <LabeledInput
              label={t.label}
              optional
              hint={t.labelHint}
              value={eventLabel}
              onChange={(event) => setEventLabel(event.target.value)}
            />
          ) : null}
          {kind === "target" ? (
            <NumberInput
              min={1}
              max={1000}
              label={t.calls}
              hint={t.callsHint}
              value={targetCalls}
              onValue={setTargetCalls}
            />
          ) : null}
          {kind === "messenger" ? (
            <>
              {group ? null : (
                <Choice
                  label={page.typeField}
                  value={sentAs}
                  onValue={(value) => setMessageType(value as TelegramMessageType)}
                >
                  <option value="inform">{page.typeInform}</option>
                  <option value="request">{page.typeRequest}</option>
                  <option value="question">{page.typeQuestion}</option>
                  <option value="handoff">{page.typeHandoff}</option>
                  {oneApp ? null : <option value="broadcast">{page.typeBroadcast}</option>}
                </Choice>
              )}
              <Choice
                label={page.priorityField}
                value={urgency}
                onValue={(value) => setUrgency(value as TelegramUrgency)}
              >
                <option value="low">{page.urgencyLow}</option>
                <option value="normal">{page.urgencyNormal}</option>
                <option value="high">{page.urgencyHigh}</option>
              </Choice>
            </>
          ) : null}
        </div>
      </Disclosure>

      {error ? (
        <p className="field__error" role="alert">
          {error}
        </p>
      ) : null}
      <div className="settings-form__actions">
        <Button variant="primary" onClick={() => void save()} disabled={saving || !complete} loading={saving}>
          {saving ? page.saving : t.save}
        </Button>
        <Button onClick={onCancel} disabled={saving}>
          {page.cancel}
        </Button>
      </div>
    </div>
  );
}
