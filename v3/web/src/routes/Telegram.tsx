/**
 * Settings › Telegram (issue 439; copy and layout per issues 570 and 571):
 * the owner's view of the connector.
 * ADR-006 names exactly this: "per bot: connection state, last update
 * received, routing table, recent deliveries — a dashboard panel", and
 * records the MASTERPLAN §4 rule-8 answer that it is a dashboard screen,
 * not an MCP App: this is system administration, and the conversation
 * itself already lives where the user is, in Telegram.
 *
 * Issue 463 made it the place the connector is *set up*, too — MASTERPLAN
 * P7: "no config-file editing as a required path". Bots, the rules that
 * decide where their messages go, and which tool sets may send are
 * all edited here. Every save is written to the hub's config.yaml and
 * applied to the running hub at once; the answer is the new status, so
 * the screen shows what the hub now runs. A bot's token never passes
 * through the Telegram routes: it goes straight to the hub's write-only
 * secret store, under the name the bot carries.
 *
 * Metadata only. The hub keeps no message text (ADR-006: no message
 * store), so there is none here to show — "Recent messages" says which
 * bot, which chat and what happened, never what anyone wrote.
 *
 * Live via the hub's SSE bus (`stream.telegramActivityCount`, bumped on
 * every `telegram.*` event — `telegram.bot.state` included, which is what
 * turns a row red the moment its bot starts failing, and
 * `telegram.config.updated`, which brings a second tab along after an
 * edit; see ../lib/events.ts). No polling interval and no refresh button
 * (system.md §0). The status read never reaches Telegram; "Check
 * connection" is the one thing on this screen that does.
 */
import { useEffect, useId, useState } from "react";
import { useOutletContext } from "react-router-dom";

import type { BadgeVariant, Column } from "../components";
import {
  Badge,
  Button,
  Callout,
  Card,
  CardHeader,
  Chip,
  Disclosure,
  Dot,
  Field,
  IconButton,
  InlineEmpty,
  LabeledInput,
  ListRow,
  LoadingState,
  NameInput,
  NumberInput,
  PageHeader,
  RestrictedInput,
  Segmented,
  StatusPill,
  SwitchRow,
  Table,
  useToast,
  wholeNumber,
} from "../components";
import type {
  GatewayProfile,
  TelegramBotStatus,
  TelegramChannelSession,
  TelegramDestination,
  TelegramDestinationKind,
  TelegramGrant,
  TelegramMessageType,
  TelegramRecentMessage,
  TelegramRoute,
  TelegramRouteInput,
  TargetInfo,
  TelegramStatus,
  TelegramTransport,
  TelegramUrgency,
} from "../lib/api/client";
import { api, ApiError } from "../lib/api/client";
import { describeApiError } from "../lib/errors";
import type { EventStreamState } from "../lib/events";
import { timeAgo } from "../lib/format";
import { type Locale, messagesFor, useLocale, useMessages } from "../lib/i18n";
import {
  AGENT_REFRESH_COALESCE_MS,
  useDebouncedValue,
} from "../lib/useDebouncedValue";
import { EditIcon, TrashIcon } from "../shell/icons";
import { telegramMessages } from "./Telegram.messages";
import "./settings.css";
import { SessionDestinationLabel, SessionFields } from "./TelegramSession";
import { telegramSessionMessages } from "./TelegramSession.messages";
import { DEFAULT_CHANNEL, sessionTarget } from "./telegramSessionNames";
import {
  parseSenders,
  telegramSendersMessages,
} from "./TelegramSenders.messages";

/** The connector's own guide — there is no docs-site page for it yet. */
const SETUP_GUIDE_URL =
  "https://github.com/byte5ai/palaia/blob/main/v3/docs/telegram.md";

/** The routing wildcard: every chat the bot receives from. */
const EVERY = "*";

/** How many calls a rule makes to an agent target per hour unless told otherwise. */
const DEFAULT_TARGET_CALLS = 20;

type T = (typeof telegramMessages)["byLocale"]["en"];

function ago(seconds: number, locale: Locale): string {
  return timeAgo(seconds * 1000, Date.now(), locale);
}

function exactly(seconds: number, locale: Locale): string {
  return new Date(seconds * 1000).toLocaleString(locale);
}

/** A save's failure in one line. A refused edit carries the hub's own
 * sentence (`detail`); a malformed one carries a list of field errors. */
function explain(err: unknown): string {
  if (err instanceof ApiError) {
    const detail = (err.body as { detail?: unknown } | undefined)?.detail;
    if (Array.isArray(detail)) {
      const lines = detail
        .map((item) =>
          typeof item === "object" && item !== null && "msg" in item
            ? String((item as { msg: unknown }).msg).replace(/^Value error, /, "")
            : "",
        )
        .filter(Boolean);
      if (lines.length > 0) return lines.join(" ");
    }
  }
  return describeApiError(err);
}

interface BotState {
  variant: BadgeVariant;
  label: string;
  title: string;
  /** The failure to show under the row, when there is one. */
  error: string | null;
}

/** One badge per bot, from what the hub reports. A live poll failure
 * outranks everything; a failed check counts until a poll succeeds after
 * it. */
function botState(bot: TelegramBotStatus, t: T): BotState {
  if (!bot.enabled) {
    return {
      variant: "warn",
      label: t.stateDisabled,
      title: t.stateDisabledTitle,
      error: null,
    };
  }
  if (!bot.token_stored) {
    return {
      variant: "risk",
      label: t.stateTokenMissing,
      title: t.stateTokenMissingTitle,
      error: null,
    };
  }
  const polling = bot.polling;
  const check = bot.last_check;
  if (polling && polling.consecutive_failures > 0) {
    return {
      variant: "risk",
      label: t.stateFailing,
      title: t.stateFailingTitle(polling.consecutive_failures),
      error: polling.last_error,
    };
  }
  const pollAfterCheck =
    polling?.last_ok_at != null &&
    check != null &&
    polling.last_ok_at > check.checked_at;
  if (check && !check.ok && !pollAfterCheck) {
    return {
      variant: "risk",
      label: t.stateFailing,
      title: t.stateCheckFailedTitle,
      error: check.error,
    };
  }
  if (polling?.last_ok_at != null || check?.ok) {
    return {
      variant: "ok",
      label: t.stateConnected,
      title: t.stateConnectedTitle,
      error: null,
    };
  }
  return {
    variant: "warn",
    label: t.stateNotChecked,
    title: t.stateNotCheckedTitle,
    error: null,
  };
}

function receiveTitle(bot: TelegramBotStatus, t: T): string {
  return bot.transport === "webhook" ? t.receiveWebhook : t.receivePolling;
}

/** A route's destination in plain words — the hub's own `describe()` is
 * `messenger:<to>`, `inbox:<vault>`, `event`, `agent:<names>` or
 * `session:<profile>/<name>`. */
function destinationLabel(
  destination: string | null,
  t: T,
  locale: Locale,
): string {
  if (!destination) return t.destNowhere;
  const target = sessionTarget(destination);
  if (target !== null) {
    return messagesFor(telegramSessionMessages, locale).destination(
      target.name,
      target.profile,
    );
  }
  if (destination.startsWith("messenger:")) {
    return t.destMessenger(destination.slice("messenger:".length));
  }
  if (destination.startsWith("inbox:")) {
    return t.destInbox(destination.slice("inbox:".length));
  }
  if (destination.startsWith("target:")) {
    return t.destTarget(destination.slice("target:".length));
  }
  if (destination.startsWith("agent:")) {
    return t.destAgent(destination.slice("agent:".length).split(",").join(", "));
  }
  return t.destEvent;
}

function destinationTitle(
  destination: string | null,
  t: T,
): string | undefined {
  if (destination === "event") return t.destEventTitle;
  return undefined;
}

function chatLabel(chat: string, t: T): string {
  return chat === EVERY ? t.everyChat : chat;
}

/** Remove, in two steps — the second one says what it does. */
function RemoveControl({
  label,
  confirmLabel,
  onConfirm,
}: {
  label: string;
  confirmLabel: string;
  onConfirm: () => Promise<void>;
}) {
  const t = useMessages(telegramMessages);
  const [confirming, setConfirming] = useState(false);
  const [busy, setBusy] = useState(false);
  if (!confirming) {
    return (
      <IconButton title={label} className="iconbtn--danger" onClick={() => setConfirming(true)}>
        <TrashIcon className="icon" />
      </IconButton>
    );
  }
  return (
    <span className="row row--wrap">
      <Button
        variant="plain"
        size="sm"
        onClick={() => setConfirming(false)}
        disabled={busy}
      >
        {t.keepIt}
      </Button>
      <Button
        variant="destructive"
        size="sm"
        disabled={busy}
        onClick={async () => {
          setBusy(true);
          try {
            await onConfirm();
          } finally {
            setBusy(false);
            setConfirming(false);
          }
        }}
      >
        {confirmLabel}
      </Button>
    </span>
  );
}

// ---------------------------------------------------------------- bots

/** Add a bot, or change one. The token, when typed, goes to the secret
 * store under the name the bot carries — after the bot is saved, because
 * a new bot's name is only known once the hub has filed it. */
function BotEditor({
  bot,
  existingKeys,
  onSaved,
  onCancel,
}: {
  bot: TelegramBotStatus | null;
  existingKeys: Set<string>;
  onSaved: (status: TelegramStatus) => void;
  onCancel: () => void;
}) {
  const t = useMessages(telegramMessages);
  const toast = useToast();
  const [key, setKey] = useState(bot?.key ?? "");
  const [label, setLabel] = useState(bot?.configured_label ?? "");
  const [transport, setTransport] = useState<TelegramTransport>(
    bot?.transport ?? "polling",
  );
  const [enabled, setEnabled] = useState(bot?.enabled ?? true);
  const [token, setToken] = useState("");
  const [echo, setEcho] = useState("");
  const [saving, setSaving] = useState(false);
  const [error, setError] = useState<string | null>(null);

  const cleanKey = key;
  const keyTaken = bot === null && existingKeys.has(cleanKey);

  async function save() {
    setSaving(true);
    setError(null);
    try {
      let status =
        bot === null
          ? await api.createTelegramBot({
              key: cleanKey,
              label: label.trim() || null,
              transport,
              enabled,
            })
          : await api.updateTelegramBot(bot.key, {
              label: label.trim() || null,
              transport,
              enabled,
            });
      const saved = status.bots.find((b) => b.key === (bot?.key ?? cleanKey));
      let tokenStored = false;
      let secretStored = false;
      if (saved && token.trim()) {
        await api.storeSecret(saved.token_secret, token.trim());
        tokenStored = true;
      }
      if (saved?.webhook_secret && echo.trim()) {
        await api.storeSecret(saved.webhook_secret, echo.trim());
        secretStored = true;
      }
      if (tokenStored || secretStored) status = await api.telegramStatus();
      toast.show(
        tokenStored && secretStored
          ? t.savedWithBoth
          : tokenStored
            ? t.savedWithToken
            : secretStored
              ? t.savedWithSecret
              : t.savedPlain,
      );
      onSaved(status);
    } catch (err) {
      setError(explain(err));
    } finally {
      setSaving(false);
    }
  }

  return (
    <div className="settings-form">
      {bot === null ? (
        <NameInput
          underscore max={64}
          label={t.botNameLabel}
          placeholder={t.botNamePlaceholder}
          hint={t.botNameHint}
          value={key}
          onValue={setKey}
          error={keyTaken ? t.botNameTaken : undefined}
        />
      ) : null}
      <LabeledInput
        label={t.displayNameLabel}
        optional
        placeholder={cleanKey || bot?.key}
        hint={t.displayNameHint}
        value={label}
        onChange={(event) => setLabel(event.target.value)}
      />
      <Field
        label={t.transportLabel}
        hint={
          transport === "polling"
            ? t.transportPollingHint
            : t.transportWebhookHint
        }
      >
        <Segmented<TelegramTransport>
          ariaLabel={t.transportLabel}
          value={transport}
          onChange={setTransport}
          options={[
            { value: "polling", label: t.transportPollingOption },
            { value: "webhook", label: t.transportWebhookOption },
          ]}
        />
      </Field>
      {bot !== null ? (
        <SwitchRow
          label={t.switchedOn}
          consequence={t.switchedOnConsequence}
          checked={enabled}
          onChange={setEnabled}
        />
      ) : null}
      <LabeledInput
        label={t.tokenLabel}
        type="password"
        autoComplete="off"
        placeholder={bot?.token_stored ? t.tokenStoredPlaceholder : ""}
        hint={t.tokenHint(
          bot ? bot.token_secret : null,
          bot?.token_stored === true,
        )}
        value={token}
        onChange={(event) => setToken(event.target.value)}
      />
      {transport === "webhook" ? (
        <LabeledInput
          label={t.deliverySecretLabel}
          type="password"
          autoComplete="off"
          placeholder={
            bot?.webhook_secret_stored ? t.tokenStoredPlaceholder : ""
          }
          hint={t.deliverySecretHint}
          value={echo}
          onChange={(event) => setEcho(event.target.value)}
        />
      ) : null}
      {error ? <p className="field__error">{error}</p> : null}
      <div className="settings-form__actions">
        <Button
          variant="primary"
          onClick={save}
          disabled={saving || (bot === null && (!cleanKey || keyTaken))}
          loading={saving}
        >
          {saving ? t.saving : bot === null ? t.addBotSubmit : t.save}
        </Button>
        <Button onClick={onCancel} disabled={saving}>
          {t.cancel}
        </Button>
      </div>
    </div>
  );
}

function BotRow({
  bot,
  editable,
  editing,
  onEdit,
  onChecked,
  onSaved,
}: {
  bot: TelegramBotStatus;
  editable: boolean;
  editing: boolean;
  onEdit: (key: string | null) => void;
  onChecked: (bot: TelegramBotStatus) => void;
  onSaved: (status: TelegramStatus) => void;
}) {
  const t = useMessages(telegramMessages);
  const locale = useLocale();
  const toast = useToast();
  const [checking, setChecking] = useState(false);
  const state = botState(bot, t);
  const check = bot.last_check;

  async function runCheck() {
    setChecking(true);
    try {
      onChecked(await api.checkTelegramBot(bot.key));
    } catch (err) {
      toast.show(describeApiError(err));
    } finally {
      setChecking(false);
    }
  }

  async function remove() {
    try {
      onSaved(await api.deleteTelegramBot(bot.key));
      toast.show(t.botRemoved(bot.label));
    } catch (err) {
      toast.show(explain(err));
    }
  }

  return (
    <>
      <div className="listrow settings-row--top">
        <div className="listrow__main">
          <div className="listrow__title">{bot.label}</div>
          <div className="listrow__meta t-mono" title={receiveTitle(bot, t)}>
            {bot.key}
          </div>
          <div className="listrow__meta">
            {bot.last_update_at != null ? (
              <span title={exactly(bot.last_update_at, locale)}>
                {t.lastReceived(ago(bot.last_update_at, locale))}
              </span>
            ) : (
              t.noneReceived
            )}
          </div>
          {bot.enabled && !bot.token_stored ? (
            <div className="listrow__meta t-muted">
              {editable ? t.editToStoreToken : t.storeTokenOnServer}
            </div>
          ) : null}
          {bot.webhook_secret_stored === false ? (
            <div className="listrow__meta t-muted">{t.cantReceiveYet}</div>
          ) : null}
          {state.error ? (
            <div className="listrow__meta t-muted">{state.error}</div>
          ) : null}
          {check?.ok ? (
            <div
              className="listrow__meta"
              title={exactly(check.checked_at, locale)}
            >
              {t.checkedAt(
                ago(check.checked_at, locale),
                check.username ?? null,
              )}
            </div>
          ) : null}
        </div>
        <div className="listrow__trail row row--wrap">
          <span title={state.title}>
            <Badge variant={state.variant}>{state.label}</Badge>
          </span>
          {bot.enabled ? (
            <Button size="sm" onClick={runCheck} disabled={checking}>
              {checking ? t.checking : t.checkConnection}
            </Button>
          ) : null}
          {editable && !editing ? (
            <IconButton title={t.edit} onClick={() => onEdit(bot.key)}>
              <EditIcon className="icon" />
            </IconButton>
          ) : null}
          {editable ? (
            <RemoveControl
              label={t.remove}
              confirmLabel={t.removeBotConfirm}
              onConfirm={remove}
            />
          ) : null}
        </div>
      </div>
      {editing ? (
        <BotEditor
          bot={bot}
          existingKeys={new Set()}
          onSaved={(status) => {
            onSaved(status);
            onEdit(null);
          }}
          onCancel={() => onEdit(null)}
        />
      ) : null}
    </>
  );
}

// -------------------------------------------------------------- routes

/** The rule being written: a fresh one (possibly started from a dropped
 * message), or an existing one addressed by its bot and chat. */
interface RouteDraft {
  original: { bot: string; chat: string } | null;
  bot: string;
  chat: string;
  destination: TelegramDestination;
  senders: number[];
}

function messageTypeLabels(t: T): Record<TelegramMessageType, string> {
  return {
    inform: t.typeInform,
    request: t.typeRequest,
    question: t.typeQuestion,
    handoff: t.typeHandoff,
    broadcast: t.typeBroadcast,
  };
}

function urgencyLabels(t: T): Record<TelegramUrgency, string> {
  return { low: t.urgencyLow, normal: t.urgencyNormal, high: t.urgencyHigh };
}

function RouteEditor({
  draft,
  bots,
  vaults,
  messenger,
  sessions,
  sessionRouting,
  grantedProfiles,
  onSaved,
  onCancel,
}: {
  draft: RouteDraft;
  bots: TelegramBotStatus[];
  vaults: string[];
  messenger: boolean;
  sessions: TelegramChannelSession[];
  sessionRouting: boolean;
  /** Tool sets with a send permission: only they can receive (issue 494). */
  grantedProfiles: string[];
  onSaved: (status: TelegramStatus) => void;
  onCancel: () => void;
}) {
  const t = useMessages(telegramMessages);
  const sessionOption = useMessages(telegramSessionMessages).option;
  const toast = useToast();
  const botId = useId();
  const vaultId = useId();
  const typeId = useId();
  const urgencyId = useId();
  const targetId = useId();
  const [bot, setBot] = useState(draft.bot || bots[0]?.key || "");
  const [chat, setChat] = useState(draft.chat);
  const [kind, setKind] = useState<TelegramDestinationKind>(
    draft.destination.kind,
  );
  const [to, setTo] = useState(draft.destination.to ?? "");
  const [messageType, setMessageType] = useState<TelegramMessageType>(
    draft.destination.message_type ?? "inform",
  );
  const [urgency, setUrgency] = useState<TelegramUrgency>(
    draft.destination.urgency ?? "normal",
  );
  const [vault, setVault] = useState(
    draft.destination.vault ?? vaults[0] ?? "",
  );
  const [eventLabel, setEventLabel] = useState(draft.destination.label ?? "");
  const [agentNames, setAgentNames] = useState(
    (draft.destination.agents ?? []).join(", "),
  );
  const [channel, setChannel] = useState(
    draft.destination.session ?? DEFAULT_CHANNEL,
  );
  const [channelProfile, setChannelProfile] = useState(
    draft.destination.profile ?? grantedProfiles[0] ?? "",
  );
  const [targetName, setTargetName] = useState(draft.destination.target ?? "");
  const [targetCalls, setTargetCalls] = useState(
    String(draft.destination.max_calls_per_hour ?? DEFAULT_TARGET_CALLS),
  );
  const [targets, setTargets] = useState<TargetInfo[] | null>(null);
  const sendersText = useMessages(telegramSendersMessages);
  const [senders, setSenders] = useState(draft.senders.join(", "));
  const senderIds = parseSenders(senders);
  const [saving, setSaving] = useState(false);
  const [error, setError] = useState<string | null>(null);

  // The agent targets are fetched when a rule first points at one.
  useEffect(() => {
    if (kind !== "target" || targets !== null) return;
    let cancelled = false;
    api
      .listTargets()
      .then((list) => {
        if (!cancelled) setTargets(list);
      })
      .catch(() => {
        if (!cancelled) setTargets([]);
      });
    return () => {
      cancelled = true;
    };
  }, [kind, targets]);

  // A vault the rule names but the hub does not have (yet) stays choosable,
  // so editing such a rule never silently re-points it.
  const vaultChoices =
    vault && !vaults.includes(vault) ? [...vaults, vault] : vaults;

  function destination(): TelegramDestination {
    if (kind === "messenger") {
      return { kind, to: to.trim(), message_type: messageType, urgency };
    }
    if (kind === "inbox") return { kind, vault };
    if (kind === "agent") {
      return {
        kind,
        agents: agentNames
          .split(",")
          .map((name) => name.trim())
          .filter(Boolean),
      };
    }
    if (kind === "session") {
      return { kind, session: channel.trim(), profile: channelProfile };
    }
    if (kind === "target") {
      return {
        kind,
        target: targetName,
        max_calls_per_hour: Number(targetCalls) || DEFAULT_TARGET_CALLS,
      };
    }
    return { kind, label: eventLabel.trim() || null };
  }

  async function save() {
    setSaving(true);
    setError(null);
    const body: TelegramRouteInput = {
      bot,
      chat: chat.trim() || EVERY,
      destination: destination(),
      // Left out for a rule open to everyone: a replaced rule without it
      // accepts every sender again.
      ...(senderIds?.length ? { senders: senderIds } : {}),
    };
    try {
      const status = draft.original
        ? await api.replaceTelegramRoute(
            draft.original.bot,
            draft.original.chat,
            body,
          )
        : await api.createTelegramRoute(body);
      toast.show(t.ruleSaved);
      onSaved(status);
    } catch (err) {
      setError(explain(err));
    } finally {
      setSaving(false);
    }
  }

  const incomplete =
    !bot ||
    senderIds === null ||
    (kind === "messenger" && !to.trim()) ||
    (kind === "inbox" && !vault) ||
    (kind === "agent" && !agentNames.trim()) ||
    (kind === "session" && (!channel.trim() || !channelProfile)) ||
    (kind === "target" && (!targetName || wholeNumber(targetCalls, 1, 1000) === null));
  const pickedTarget = targets?.find((info) => info.target.name === targetName) ?? null;

  return (
    <div className="settings-form">
        <div className="row row--wrap settings-row--top">
        <Field label={t.botField} controlId={botId}>
            <select
              id={botId}
              className="input"
              value={bot}
              onChange={(event) => setBot(event.target.value)}
            >
              {bots.map((b) => (
                <option key={b.key} value={b.key}>
                  {b.label}
                </option>
              ))}
            </select>
          </Field>
          <LabeledInput
          label={t.chatField}
          hint={t.chatHint}
            value={chat}
            placeholder={EVERY}
            onChange={(event) => setChat(event.target.value)}
          />
        </div>
      <Field label={t.whereGo}>
          <Segmented<TelegramDestinationKind>
          ariaLabel={t.whereGo}
            value={kind}
            onChange={setKind}
            options={[
            { value: "messenger", label: t.kindMessenger },
            { value: "inbox", label: t.kindInbox },
            { value: "event", label: t.kindEvent },
            { value: "agent", label: t.kindAgent },
            { value: "session", label: sessionOption },
            { value: "target", label: t.kindTarget },
            ]}
          />
        </Field>
        {kind === "messenger" ? (
          <>
            <LabeledInput
            label={t.toField}
            hint={messenger ? t.toHintMessenger : t.toHintNoMessenger}
              value={to}
              onChange={(event) => setTo(event.target.value)}
            />
            <div className="row row--wrap">
            <Field label={t.typeField} controlId={typeId}>
                <select
                  id={typeId}
                  className="input"
                  value={messageType}
                  onChange={(event) =>
                    setMessageType(event.target.value as TelegramMessageType)
                  }
                >
                {Object.entries(messageTypeLabels(t)).map(([value, text]) => (
                    <option key={value} value={value}>
                      {text}
                    </option>
                  ))}
                </select>
              </Field>
            <Field label={t.priorityField} controlId={urgencyId}>
                <select
                  id={urgencyId}
                  className="input"
                  value={urgency}
                  onChange={(event) =>
                    setUrgency(event.target.value as TelegramUrgency)
                  }
                >
                {Object.entries(urgencyLabels(t)).map(([value, text]) => (
                    <option key={value} value={value}>
                      {text}
                    </option>
                  ))}
                </select>
              </Field>
            </div>
          </>
        ) : null}
        {kind === "inbox" ? (
        <Field label={t.memoryField} controlId={vaultId} hint={t.memoryHint}>
            {vaultChoices.length === 0 ? (
            <span className="t-sm t-muted">{t.noMemoryYet}</span>
            ) : (
              <select
                id={vaultId}
                className="input"
                value={vault}
                onChange={(event) => setVault(event.target.value)}
              >
                {vaultChoices.map((key) => (
                  <option key={key} value={key}>
                    {key}
                  </option>
                ))}
              </select>
            )}
          </Field>
        ) : null}
        {kind === "session" ? (
          <SessionFields
            name={channel}
            onNameChange={setChannel}
            profile={channelProfile}
            onProfileChange={setChannelProfile}
            profiles={grantedProfiles}
            sessions={sessions}
            available={sessionRouting}
          />
        ) : null}
        {kind === "event" ? (
          <LabeledInput
          label={t.labelField}
            optional
          hint={t.labelHint}
            value={eventLabel}
            onChange={(event) => setEventLabel(event.target.value)}
          />
        ) : null}
        {kind === "target" ? (
          <>
            <Field label={t.targetField} controlId={targetId}>
              {targets !== null && targets.length === 0 ? (
                <span className="t-sm t-muted">{t.noTargetsYet}</span>
              ) : (
                <select
                  id={targetId}
                  className="input"
                  value={targetName}
                  onChange={(event) => setTargetName(event.target.value)}
                >
                  <option value="">{t.chooseTarget}</option>
                  {(targets ?? []).map((info) => (
                    <option key={info.target.name} value={info.target.name}>
                      {info.target.label || info.target.name}
                    </option>
                  ))}
                </select>
              )}
            </Field>
            {pickedTarget ? (
              <p className="t-sm t-muted">
                {pickedTarget.capabilities.can_reply ? t.targetReplies : t.targetNoReply}
              </p>
            ) : null}
            <NumberInput
              min={1} max={1000}
              label={t.targetCallsField}
              hint={t.targetCallsHint}
              value={targetCalls}
              onValue={setTargetCalls}
            />
          </>
        ) : null}
        {kind === "agent" ? (
          <LabeledInput
            label={t.agentsField}
            hint={t.agentsHint}
            value={agentNames}
            onChange={(event) => setAgentNames(event.target.value)}
          />
        ) : null}
        <RestrictedInput
          // Not put right while typing: a name that vanished would leave the
          // rule open to everyone.
          problem={(text) => (parseSenders(text) === null ? sendersText.invalid : undefined)}
          label={sendersText.label}
          optional
          hint={
            kind === "session"
              ? `${sendersText.hint} ${sendersText.sessionHint}`
              : sendersText.hint
          }
          value={senders}
          onValue={setSenders}
        />
        {error ? <p className="field__error">{error}</p> : null}
        <div className="settings-form__actions">
          <Button
            variant="primary"
            onClick={save}
            disabled={saving || incomplete}
            loading={saving}
          >
          {saving ? t.saving : t.saveRule}
          </Button>
          <Button onClick={onCancel} disabled={saving}>
          {t.cancel}
          </Button>
        </div>
    </div>
  );
}

interface RouteRow extends TelegramRoute {
  id: string;
}

function RoutesTable({
  routes,
  labels,
  sessions,
  editable,
  onEdit,
  onSaved,
}: {
  routes: TelegramRoute[];
  labels: Map<string, string>;
  sessions: TelegramChannelSession[];
  editable: boolean;
  onEdit: (route: TelegramRoute) => void;
  onSaved: (status: TelegramStatus) => void;
}) {
  const t = useMessages(telegramMessages);
  const sendersText = useMessages(telegramSendersMessages);
  const locale = useLocale();
  const toast = useToast();
  const columns: Column<RouteRow>[] = [
    {
      key: "bot",
      header: t.colBot,
      render: (route) => labels.get(route.bot) ?? route.bot,
    },
    {
      key: "chat",
      header: t.colChat,
      render: (route) =>
        route.chat === EVERY ? (
          t.everyChat
        ) : (
          <span className="t-mono">{route.chat}</span>
        ),
    },
    {
      key: "destination",
      header: t.colGoesTo,
      render: (route) => {
        const target = sessionTarget(route.destination);
        const label =
          target !== null ? (
            <SessionDestinationLabel target={target} sessions={sessions} />
          ) : (
            <span title={destinationTitle(route.destination, t)}>
              {destinationLabel(route.destination, t, locale)}
            </span>
          );
        const senders = route.senders ?? [];
        return senders.length ? (
          <span className="row row--wrap">
            {label}
            <span className="t-sm t-muted" title={senders.join(", ")}>
              {sendersText.only(senders.length)}
            </span>
          </span>
        ) : (
          label
        );
      },
    },
  ];
  if (editable) {
    columns.push({
      key: "actions",
      header: "",
      render: (route) => (
        <span className="row row--wrap">
          <IconButton title={t.edit} onClick={() => onEdit(route)}>
            <EditIcon className="icon" />
          </IconButton>
          <RemoveControl
            label={t.remove}
            confirmLabel={t.removeRuleConfirm}
            onConfirm={async () => {
              try {
                onSaved(await api.deleteTelegramRoute(route.bot, route.chat));
                toast.show(t.ruleRemoved);
              } catch (err) {
                toast.show(explain(err));
              }
            }}
          />
        </span>
      ),
    });
  }
  return (
    <Table
      caption={t.tableCaption}
      columns={columns}
      rows={routes.map((route) => ({
        ...route,
        id: `${route.bot}/${route.chat}`,
      }))}
    />
  );
}

// -------------------------------------------------------------- grants

/** `*` or a comma-separated list, as the grant stores it. */
function parseList(text: string): string[] {
  return text
    .split(",")
    .map((item) => item.trim())
    .filter(Boolean);
}

function GrantEditor({
  grant,
  bots,
  granted,
  onSaved,
  onCancel,
}: {
  grant: TelegramGrant | null;
  bots: TelegramBotStatus[];
  /** Profiles that already have an entry — offered for a new one no more. */
  granted: string[];
  onSaved: (status: TelegramStatus) => void;
  onCancel: () => void;
}) {
  const t = useMessages(telegramMessages);
  const toast = useToast();
  const profileId = useId();
  const grantedKey = granted.join("\n");
  const [profiles, setProfiles] = useState<GatewayProfile[] | null>(null);
  const [profile, setProfile] = useState(grant?.profile ?? "");
  const [everyBot, setEveryBot] = useState(
    grant ? grant.bots.includes(EVERY) : true,
  );
  const [chosen, setChosen] = useState<Set<string>>(
    new Set(grant?.bots.filter((b) => b !== EVERY) ?? []),
  );
  const [chats, setChats] = useState(grant ? grant.chats.join(", ") : EVERY);
  const [saving, setSaving] = useState(false);
  const [error, setError] = useState<string | null>(null);

  useEffect(() => {
    if (grant) return;
    let cancelled = false;
    api
      .listGatewayProfiles()
      .then((list) => {
        if (cancelled) return;
        const taken = new Set(grantedKey.split("\n"));
        const open = list.filter((p) => !p.managed && !taken.has(p.path));
        setProfiles(open);
        setProfile((current) => current || open[0]?.path || "");
      })
      .catch(() => {
        if (!cancelled) setProfiles([]);
      });
    return () => {
      cancelled = true;
    };
  }, [grant, grantedKey]);

  const selected = profiles?.find((p) => p.path === profile);

  async function save() {
    setSaving(true);
    setError(null);
    try {
      const status = await api.putTelegramGrant(profile, {
        bots: everyBot ? [EVERY] : [...chosen],
        chats: parseList(chats),
      });
      toast.show(t.grantSaved);
      onSaved(status);
    } catch (err) {
      setError(explain(err));
    } finally {
      setSaving(false);
    }
  }

  return (
    <div className="settings-form">
        {grant ? (
        <p className="t-sm">{t.toolSetNamed(grant.profile)}</p>
        ) : (
          <Field
          label={t.toolSetField}
            controlId={profileId}
            hint={
            selected && !selected.telegram ? t.toolSetNoTelegram : t.toolSetHint
            }
          >
            {profiles === null ? (
            <span className="t-sm t-muted">{t.loadingShort}</span>
            ) : profiles.length === 0 ? (
            <span className="t-sm t-muted">{t.everyToolSetCan}</span>
            ) : (
              <select
                id={profileId}
                className="input"
                value={profile}
                onChange={(event) => setProfile(event.target.value)}
              >
                {profiles.map((p) => (
                  <option key={p.path} value={p.path}>
                    {p.label ?? p.path}
                  </option>
                ))}
              </select>
            )}
          </Field>
        )}
        <div className="stack stack--2">
          <SwitchRow
          label={t.throughEveryBot}
          consequence={t.throughEveryBotConsequence}
            checked={everyBot}
            onChange={setEveryBot}
          />
          {everyBot ? null : (
            <div className="stack stack--2">
              {bots.map((b) => (
                <label key={b.key} className="checkrow">
                  <input
                    type="checkbox"
                    checked={chosen.has(b.key)}
                    onChange={(event) =>
                      setChosen((prev) => {
                        const next = new Set(prev);
                        if (event.target.checked) next.add(b.key);
                        else next.delete(b.key);
                        return next;
                      })
                    }
                  />
                  <span className="t-sm">{b.label}</span>
                </label>
              ))}
              {chosen.size === 0 ? (
              <span className="t-sm t-muted">{t.noBotChosen}</span>
              ) : null}
            </div>
          )}
        </div>
        <LabeledInput
        label={t.toTheseChats}
        hint={t.toTheseChatsHint}
          value={chats}
          onChange={(event) => setChats(event.target.value)}
        />
        {error ? <p className="field__error">{error}</p> : null}
        <div className="settings-form__actions">
          <Button
            variant="primary"
            onClick={save}
            disabled={saving || !profile}
            loading={saving}
          >
          {saving ? t.saving : t.save}
          </Button>
          <Button onClick={onCancel} disabled={saving}>
          {t.cancel}
          </Button>
        </div>
    </div>
  );
}

function listLabel(items: string[], every: string, none: string): string {
  if (items.includes(EVERY)) return every;
  if (items.length === 0) return none;
  return items.join(", ");
}

function GrantRow({
  grant,
  labels,
  editable,
  onEdit,
  onSaved,
}: {
  grant: TelegramGrant;
  labels: Map<string, string>;
  editable: boolean;
  onEdit: () => void;
  onSaved: (status: TelegramStatus) => void;
}) {
  const t = useMessages(telegramMessages);
  const toast = useToast();
  const bots = grant.bots.includes(EVERY)
    ? grant.bots
    : grant.bots.map((b) => labels.get(b) ?? b);
  return (
    <div className="listrow">
      <div className="listrow__main">
        <div className="listrow__title">{grant.profile}</div>
        <div className="listrow__meta">
          {t.throughTo(
            listLabel(bots, t.listEveryBot, t.listNoBot),
            listLabel(grant.chats, t.everyChat, t.listNoChat),
          )}
        </div>
      </div>
      {editable ? (
        <div className="listrow__trail row row--wrap">
          <IconButton title={t.edit} onClick={onEdit}>
            <EditIcon className="icon" />
          </IconButton>
          <RemoveControl
            label={t.remove}
            confirmLabel={t.stopSendingConfirm}
            onConfirm={async () => {
              try {
                onSaved(await api.deleteTelegramGrant(grant.profile));
                toast.show(t.grantRemoved(grant.profile));
              } catch (err) {
                toast.show(explain(err));
              }
            }}
          />
        </div>
      ) : null}
    </div>
  );
}

// ------------------------------------------------------ recent messages

function RecentRow({
  entry,
  labels,
  editable,
  onCreateRule,
}: {
  entry: TelegramRecentMessage;
  labels: Map<string, string>;
  editable: boolean;
  onCreateRule: (bot: string, chat: string) => void;
}) {
  const t = useMessages(telegramMessages);
  const locale = useLocale();
  const chat = entry.chat_username
    ? `@${entry.chat_username}`
    : String(entry.chat_id);
  return (
    <div className="listrow telegram-recent">
      <div>
        <div className="listrow__title">
          {labels.get(entry.bot) ?? entry.bot} ·{" "}
          <span className="t-mono" title={t.chatType(entry.chat_type)}>
            {chat}
          </span>
        </div>
        <div className="listrow__meta">
          <span title={exactly(entry.at, locale)}>{ago(entry.at, locale)}</span>{" "}
          · {t.characters(entry.text_chars)}
        </div>
      </div>
      {entry.delivered ? (
        <p className="t-sm t-muted">
          <Dot variant="ok" />{" "}
          {t.deliveredTo(
            <span title={destinationTitle(entry.destination, t)}>
              {destinationLabel(entry.destination, t, locale)}
            </span>,
          )}
        </p>
      ) : entry.routed ? (
        <p className="t-sm t-muted">
          <Dot variant="risk" /> {t.notDelivered(entry.detail ?? "")}
        </p>
      ) : (
        <div className="stack stack--2">
          <p className="t-sm t-muted">
            <Dot variant="warn" /> {t.noRuleMatched(editable)}
          </p>
          <div className="row row--wrap">
            {(entry.candidates ?? []).map((key) =>
              editable ? (
                <Button
                  key={key}
                  size="sm"
                  title={t.createRuleFor(chatLabel(key, t))}
                  onClick={() => onCreateRule(entry.bot, key)}
                >
                  <Chip mono>{key}</Chip>
                </Button>
              ) : (
                <Chip key={key} mono>
                  {key}
                </Chip>
              ),
            )}
          </div>
        </div>
      )}
    </div>
  );
}

// ---------------------------------------------------------------- screen

export function Telegram() {
  const t = useMessages(telegramMessages);
  const stream = useOutletContext<EventStreamState>();
  const [status, setStatus] = useState<TelegramStatus | null>(null);
  const [error, setError] = useState<string | null>(null);
  /** `""` = the new-bot form; a key = that bot's; `null` = none open. */
  const [editingBot, setEditingBot] = useState<string | null>(null);
  const [routeDraft, setRouteDraft] = useState<RouteDraft | null>(null);
  /** `""` = the new-grant form; a profile = that grant's. */
  const [editingGrant, setEditingGrant] = useState<string | null>(null);

  function refresh() {
    api
      .telegramStatus()
      .then((next) => {
        setStatus(next);
        setError(null);
      })
      .catch((err) => setError(describeApiError(err)));
  }

  function replaceBot(updated: TelegramBotStatus) {
    setStatus((prev) =>
      prev
        ? {
            ...prev,
            bots: prev.bots.map((bot) =>
              bot.key === updated.key ? updated : bot,
            ),
          }
        : prev,
    );
  }

  // No polling loop: once on mount, then once per burst of telegram.*
  // events — the same coalescing the Agents screen uses (issue 384).
  const activity = useDebouncedValue(
    stream.telegramActivityCount ?? 0,
    AGENT_REFRESH_COALESCE_MS,
  );
  useEffect(() => {
    refresh();
  }, [activity]);

  const bots = status?.bots ?? [];
  const labels = new Map(bots.map((bot) => [bot.key, bot.label]));
  const editable = status?.editable ?? false;

  function startRule(bot: string, chat: string) {
    setRouteDraft({
      original: null,
      bot,
      chat,
      destination: status?.vaults.length
        ? { kind: "inbox", vault: status.vaults[0] }
        : { kind: "event" },
      senders: [],
    });
    // The editor opens above the rules; bring it into view.
    requestAnimationFrame(() =>
      document
        .getElementById("telegram-rules")
        ?.scrollIntoView?.({ behavior: "smooth", block: "start" }),
    );
  }

  const header = (
    <PageHeader
      title="Telegram"
      description={t.pageDescription}
      back={{ to: "/settings", label: t.backToSettings }}
      actions={
        <a className="btn" href={SETUP_GUIDE_URL} target="_blank" rel="noreferrer">
          {t.setupGuide}
        </a>
      }
    />
  );

  const loading = status === null && error === null;

  return (
    <div className="stack narrow">
      {header}

      {error ? (
        <Callout tone="error" title={t.loadErrorTitle} role="alert">
          {error}
        </Callout>
      ) : null}

      {status && status.warnings.length > 0 ? (
        <Callout tone="warn" title={t.warningsTitle}>
          {status.warnings.map((warning) => (
            <p key={warning}>{warning}</p>
          ))}
        </Callout>
      ) : null}

      {status && !editable ? (
        <Callout tone="info" title={t.readOnlyTitle}>
          {t.readOnlyText}
        </Callout>
      ) : null}

      <Card>
        <CardHeader
          title={t.botsTitle}
          actions={
            editable && editingBot !== "" ? (
              <Button size="sm" onClick={() => setEditingBot("")}>
                {t.addABot}
              </Button>
            ) : undefined
          }
        />
        {editingBot === "" ? (
          <BotEditor
            bot={null}
            existingKeys={new Set(bots.map((b) => b.key))}
            onSaved={(next) => {
              setStatus(next);
              setEditingBot(null);
            }}
            onCancel={() => setEditingBot(null)}
          />
        ) : null}
        {loading ? (
          <div className="settings-body">
            <LoadingState label={t.loadingBots} lines={2} />
          </div>
        ) : status === null ? null : bots.length === 0 ? (
          editingBot === "" ? null : (
            <InlineEmpty>
              {t.noBotsYet} {editable ? t.noBotsCreate : t.noBotsConfig}
            </InlineEmpty>
          )
        ) : (
          bots.map((bot) => (
            <BotRow
              key={bot.key}
              bot={bot}
              editable={editable}
              editing={editingBot === bot.key}
              onEdit={setEditingBot}
              onChecked={replaceBot}
              onSaved={setStatus}
            />
          ))
        )}
      </Card>

      <Card id="telegram-rules">
        <CardHeader
          title={t.rulesTitle}
          description={t.rulesDescription}
          actions={
            editable && bots.length > 0 && routeDraft === null ? (
              <Button size="sm" onClick={() => startRule(bots[0].key, EVERY)}>
                {t.addARule}
              </Button>
            ) : undefined
          }
        />
        {routeDraft !== null && status !== null ? (
          <RouteEditor
            key={`${routeDraft.original?.bot ?? ""}/${routeDraft.original?.chat ?? ""}/${routeDraft.bot}/${routeDraft.chat}`}
            draft={routeDraft}
            bots={bots}
            vaults={status.vaults}
            messenger={status.messenger}
            sessions={status.sessions}
            sessionRouting={status.session_routing}
            grantedProfiles={status.grants.map((grant) => grant.profile)}
            onSaved={(next) => {
              setStatus(next);
              setRouteDraft(null);
            }}
            onCancel={() => setRouteDraft(null)}
          />
        ) : null}
        {loading ? (
          <div className="settings-body">
            <LoadingState label={t.loadingRules} lines={2} />
          </div>
        ) : status === null ? null : status.routes.length === 0 ? (
          <ListRow
            title={t.noRules}
            description={editable ? t.noRulesEditable : t.noRulesReadOnly}
            trailing={<StatusPill tone="warn">{t.messagesDropped}</StatusPill>}
          />
        ) : (
          <RoutesTable
            routes={status.routes}
            labels={labels}
            sessions={status.sessions}
            editable={editable}
            onEdit={(route) =>
              setRouteDraft({
                original: { bot: route.bot, chat: route.chat },
                bot: route.bot,
                chat: route.chat,
                destination: route.target,
                senders: route.senders ?? [],
              })
            }
            onSaved={setStatus}
          />
        )}
      </Card>

      <Card>
        <CardHeader
          title={t.whoTitle}
          description={t.whoDescription}
          actions={
            editable && editingGrant === null ? (
              <Button size="sm" onClick={() => setEditingGrant("")}>
                {t.letToolSetSend}
              </Button>
            ) : undefined
          }
        />
        {editingGrant === "" && status !== null ? (
          <GrantEditor
            grant={null}
            bots={bots}
            granted={status.grants.map((g) => g.profile)}
            onSaved={(next) => {
              setStatus(next);
              setEditingGrant(null);
            }}
            onCancel={() => setEditingGrant(null)}
          />
        ) : null}
        {loading ? (
          <div className="settings-body">
            <LoadingState label={t.loadingWho} lines={2} />
          </div>
        ) : status === null ? null : status.grants.length === 0 ? (
          editingGrant === "" ? null : (
            <InlineEmpty>{t.noToolSetSends}</InlineEmpty>
          )
        ) : (
          status.grants.map((grant) =>
            editingGrant === grant.profile ? (
              <GrantEditor
                key={grant.profile}
                grant={grant}
                bots={bots}
                granted={[]}
                onSaved={(next) => {
                  setStatus(next);
                  setEditingGrant(null);
                }}
                onCancel={() => setEditingGrant(null)}
              />
            ) : (
              <GrantRow
                key={grant.profile}
                grant={grant}
                labels={labels}
                editable={editable}
                onEdit={() => setEditingGrant(grant.profile)}
                onSaved={setStatus}
              />
            ),
          )
        )}
      </Card>

      <Card>
        <CardHeader title={t.recentTitle} description={t.recentDescription} />
        {loading ? (
          <div className="settings-body">
            <LoadingState label={t.loadingRecent} lines={2} />
          </div>
        ) : status === null ? null : status.recent.length === 0 ? (
          <InlineEmpty>{t.noRecent}</InlineEmpty>
        ) : (
          status.recent.map((entry, index) => (
            <RecentRow
              key={`${entry.bot}/${entry.chat_id}/${entry.message_id}/${index}`}
              entry={entry}
              labels={labels}
              editable={editable}
              onCreateRule={startRule}
            />
          ))
        )}
        <div className="settings-body">
          <Disclosure summary={t.whatStores}>
            <p>{t.whatStoresText}</p>
          </Disclosure>
        </div>
      </Card>
    </div>
  );
}
