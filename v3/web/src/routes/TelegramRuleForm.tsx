/**
 * The form for one Telegram rule: which chat of which bot goes to whom
 * (issue 1359). Everything palaia knows is chosen from a list: the chats that
 * wrote to the bot, the palaia agents, the open Claude Code sessions, the AI
 * apps. Typing is left for what palaia has not seen yet.
 */
import { useEffect, useEffectEvent, useState } from "react";

import {
  Button,
  ChoicesPending,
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
  TelegramBotStatus,
  TelegramChannelSession,
  TelegramDestination,
  TelegramDestinationKind,
  TelegramMessageType,
  TelegramRouteInput,
  TelegramStatus,
  TelegramUrgency,
} from "../lib/api/client";
import { api } from "../lib/api/client";
import { useMessages } from "../lib/i18n";
import { isPending, type Load, useList } from "../lib/useList";
import { TrashIcon } from "../shell/icons";
import { telegramMessages } from "./Telegram.messages";
import { ChatField, Choice, Options } from "./TelegramChatField";
import { byNumber, chatsOf, EVERY, isChat } from "./telegramChats";
import { telegramRuleMessages } from "./TelegramRule.messages";
import { MessengerRecipient } from "./MessengerRecipient";
import { isGroup, namesSomebody } from "./MessengerRecipient.messages";
import { parseSenders, telegramSendersMessages } from "./TelegramSenders.messages";
import { SessionFields } from "./TelegramSession";
import { DEFAULT_CHANNEL } from "./telegramSessionNames";

/** The choice that opens the fields to type a session; none is called so. */
const OTHER = " other";
/** How many calls a rule makes to an external agent per hour unless told otherwise. */
const DEFAULT_TARGET_CALLS = 20;
/** The rule being written: a fresh one (possibly started from a dropped
 * message), or an existing one addressed by its bot and chat. */
export interface RouteDraft {
  original: { bot: string; chat: string } | null;
  bot: string;
  chat: string;
  destination: TelegramDestination;
  senders: number[];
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

const sessionKey = (profile: string, name: string) => `${profile}/${name}`;

export function TelegramRuleForm({
  draft,
  status,
  agents: loadedAgents,
  grantedProfiles,
  explain,
  onReturn,
  onSaved,
  onCancel,
}: {
  draft: RouteDraft;
  status: TelegramStatus;
  /** The names of the palaia agents. */
  agents: Load<string[]>;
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
  const agents = loadedAgents.data ?? [];
  const [loadedTargets, loadTargets] = useList(() => api.listTargets(), kind === "target");
  const targets = loadedTargets.data ?? [];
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

  const back = useEffectEvent(() => {
    if (kind === "target") loadTargets();
    onReturn();
  });
  useEffect(() => {
    const listener = () => back();
    window.addEventListener("focus", listener);
    return () => window.removeEventListener("focus", listener);
  }, []);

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
  const target = targets.find((info) => info.target.name === targetName) ?? null;
  const group = isGroup(to);
  // An older rule may look for several AI apps by a word of its own.
  const ownGroup = start.message_type === "broadcast" && to === start.to;
  const sentAs = group ? "broadcast" : messageType === "broadcast" && !ownGroup ? "inform" : messageType;
  const chatValid = chat === EVERY || isChat(chat);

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
    (kind !== "messenger" || namesSomebody(to)) &&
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
      <ChatField
        hint={chat === EVERY ? t.everyChatHint : chat.startsWith("@") && chat === draft.original?.chat ? t.byName : undefined}
        every={t.everyChat}
        known={chatsOf(status.recent, bot, t.chatNamed)}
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

      {kind === "agent" && rows.length === 0 && isPending(loadedAgents) ? (
        <ChoicesPending label={t.agentField} load={loadedAgents} onRetry={onReturn} />
      ) : kind === "agent" && rows.length === 0 ? (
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

      {kind === "target" && isPending(loadedTargets) ? (
        <ChoicesPending label={t.target} load={loadedTargets} onRetry={loadTargets} />
      ) : kind === "target" && targets.length === 0 ? (
        <Missing
          label={t.target}
          text={t.noTargets}
          to="/automations?view=targets"
          action={t.createTarget}
        />
      ) : null}
      {kind === "target" && targets.length > 0 ? (
        <Choice
          label={t.target}
          hint={target ? (target.capabilities.can_reply ? t.targetReplies : t.targetNoReply) : undefined}
          value={targetName}
          onValue={setTargetName}
        >
          <option value="">{t.chooseTarget}</option>
          <Options
            options={targets.map((info) => ({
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

      {kind === "messenger" ? <MessengerRecipient label={t.app} value={to} onValue={setTo} /> : null}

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
                  {ownGroup ? <option value="broadcast">{page.typeBroadcast}</option> : null}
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
