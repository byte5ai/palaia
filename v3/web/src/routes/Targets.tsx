/**
 * Agent targets (issue 1103): the outside agents and services palaia can hand
 * work to, configured once under a name that automations and Telegram rules
 * then pick. A tab of the Automations screen (`Automations.tsx`).
 *
 * A credential goes to the write-only secret store (`api.storeSecret`) under
 * a name the target keeps; it is never read back or shown. Editing leaves a
 * stored value alone unless a new one is typed.
 */
import { useId, useState } from "react";

import {
  Button,
  Callout,
  ConfirmDialog,
  Dialog,
  EmptyState,
  ErrorState,
  Field,
  IconButton,
  LabeledInput,
  LoadingState,
  SignInRequired,
  StatusPill,
  Switch,
  SwitchRow,
  useToast,
} from "../components";
import type {
  HttpMethod,
  TargetConfig,
  TargetHeader,
  TargetInfo,
  TargetKind,
  TargetSessionMode,
  TargetTestResult,
} from "../lib/api/client";
import { ApiError, api } from "../lib/api/client";
import { describeApiError, describeSaveError } from "../lib/errors";
import { useMessages } from "../lib/i18n";
import { AutomationsIcon, EditIcon, TrashIcon } from "../shell/icons";
import { targetsMessages } from "./Targets.messages";

type T = (typeof targetsMessages)["byLocale"]["en"];

const TARGET_KINDS: TargetKind[] = [
  "claude_routine",
  "claude_managed_agent",
  "chatgpt_workspace_agent",
  "http",
];

const METHODS: HttpMethod[] = ["POST", "PUT", "PATCH", "GET"];
const SESSION_MODES: TargetSessionMode[] = ["per_conversation", "new", "fixed"];

/** What a new target starts with — the hub's own defaults. */
const DEFAULT_BODY = '{"text": "{{text}}", "source": "{{source}}", "id": "{{id}}", "untrusted": true}';
const DEFAULT_CONTENT_TYPE = "application/json";
const DEFAULT_CALLS = 20;

/** Examples in an empty field, not language: the same in every language. */
const ADDRESS_EXAMPLE = "https://example.com/palaia";
const HEADER_NAME_EXAMPLE = "Authorization";
const PREFIX_EXAMPLE = "Bearer ";
const ROUTINE_EXAMPLE = "trig_…";
const AGENT_EXAMPLE = "agent_…";
const ENV_EXAMPLE = "env_…";
const SESSION_EXAMPLE = "sesn_…";
const TRIGGER_EXAMPLE = "agtch_…";

const NAME_RE = /^[a-z0-9][a-z0-9_-]{0,63}$/;

/** The state a list (or one load) is in; the same shape `Automations.tsx` uses. */
export interface TargetsLoad {
  data: TargetInfo[] | null;
  state: "loading" | "ready" | "off" | "error";
  error: string | null;
}

// ------------------------------------------------------------------ form

interface HeaderRow {
  key: number;
  name: string;
  secret: boolean;
  /** A plain header's value. */
  value: string;
  /** A secret header's value, typed now; empty keeps what is stored. */
  secretValue: string;
  prefix: string;
  /** `null`: the name palaia suggests. */
  secretName: string | null;
}

interface Form {
  kind: TargetKind;
  name: string;
  label: string;
  maxCalls: string;
  // web service
  method: HttpMethod;
  url: string;
  urlIsSecret: boolean;
  urlSecretValue: string;
  urlSecretName: string | null;
  headers: HeaderRow[];
  body: string;
  contentType: string;
  privateNetwork: boolean;
  retry: boolean;
  timeout: string;
  // the credential of a routine, a Managed Agent or a workspace agent
  mainValue: string;
  mainName: string | null;
  // routine
  routineId: string;
  // Managed Agent
  agentId: string;
  agentVersion: string;
  environmentId: string;
  session: TargetSessionMode;
  sessionId: string;
  replyTimeout: string;
  // workspace agent
  triggerId: string;
  conversation: TargetSessionMode;
  conversationKey: string;
}

function blankForm(kind: TargetKind): Form {
  return {
    kind,
    name: "",
    label: "",
    maxCalls: String(DEFAULT_CALLS),
    method: "POST",
    url: "",
    urlIsSecret: false,
    urlSecretValue: "",
    urlSecretName: null,
    headers: [],
    body: DEFAULT_BODY,
    contentType: DEFAULT_CONTENT_TYPE,
    privateNetwork: false,
    retry: true,
    timeout: "15",
    mainValue: "",
    mainName: null,
    routineId: "",
    agentId: "",
    agentVersion: "",
    environmentId: "",
    session: "per_conversation",
    sessionId: "",
    replyTimeout: "600",
    triggerId: "",
    conversation: "per_conversation",
    conversationKey: "",
  };
}

function formFrom(info: TargetInfo): Form {
  const config = info.target;
  const form: Form = {
    ...blankForm(config.kind),
    name: config.name,
    label: config.label ?? "",
    maxCalls: String(config.max_calls_per_hour),
  };
  if (config.kind === "http") {
    return {
      ...form,
      method: config.method,
      url: config.url ?? "",
      urlIsSecret: Boolean(config.url_secret),
      urlSecretName: config.url_secret ?? null,
      headers: config.headers.map((header, index) => {
        // The hub answers both fields for every header, the unused one
        // `null` (issue 1160): a plain header is one without a secret name.
        const secret = headerSecret(header);
        return {
          key: index,
          name: header.name,
          secret: secret !== null,
          value: secret === null ? ("value" in header ? (header.value ?? "") : "") : "",
          secretValue: "",
          prefix: secret !== null && "prefix" in header ? (header.prefix ?? "") : "",
          secretName: secret,
        };
      }),
      body: config.body_template,
      contentType: config.content_type,
      privateNetwork: config.private_network,
      retry: config.retry,
      timeout: String(config.timeout_seconds),
    };
  }
  if (config.kind === "claude_routine") {
    return { ...form, routineId: config.routine_id, mainName: config.token_secret };
  }
  if (config.kind === "claude_managed_agent") {
    return {
      ...form,
      mainName: config.api_key_secret,
      agentId: config.agent_id,
      agentVersion: config.agent_version ? String(config.agent_version) : "",
      environmentId: config.environment_id,
      session: config.session,
      sessionId: config.session_id ?? "",
      replyTimeout: String(config.reply_timeout_seconds),
    };
  }
  return {
    ...form,
    triggerId: config.trigger_id,
    mainName: config.token_secret,
    conversation: config.conversation,
    conversationKey: config.conversation_key ?? "",
  };
}

/** Which secrets of the form a target uses, with the label the person sees. */
interface SecretUse {
  name: string;
  value: string;
  what: string;
}

function intOf(text: string): number | null {
  const trimmed = text.trim();
  if (!/^\d+$/.test(trimmed)) return null;
  return Number(trimmed);
}

// ---------------------------------------------------------------- fields

/** A password field for a token, key or secret address, with the name it is
 * stored under. The value is never shown again; empty keeps a stored one. */
function SecretInput({
  t,
  label,
  hint,
  value,
  onValue,
  name,
  onName,
  stored,
}: {
  t: T;
  label: string;
  hint?: string;
  value: string;
  onValue: (value: string) => void;
  name: string;
  onName: (name: string) => void;
  stored: boolean;
}) {
  return (
    <div className="stack stack--2">
      <LabeledInput
        label={label}
        hint={hint}
        type="password"
        autoComplete="new-password"
        placeholder={stored ? t.secretStored : ""}
        value={value}
        onChange={(event) => onValue(event.target.value)}
      />
      <LabeledInput
        label={t.secretName}
        hint={t.secretNameHint}
        className="input--mono"
        autoComplete="off"
        value={name}
        onChange={(event) => onName(event.target.value)}
      />
    </div>
  );
}

function SelectField<V extends string>({
  label,
  hint,
  value,
  options,
  onChange,
}: {
  label: string;
  hint?: string;
  value: V;
  options: { value: V; label: string }[];
  onChange: (value: V) => void;
}) {
  const id = useId();
  return (
    <Field label={label} hint={hint} controlId={id}>
      <select
        id={id}
        className="input"
        value={value}
        onChange={(event) => onChange(event.target.value as V)}
      >
        {options.map((option) => (
          <option key={option.value} value={option.value}>
            {option.label}
          </option>
        ))}
      </select>
    </Field>
  );
}

/** Every secret name a target configuration uses. */
function secretsOf(config: TargetConfig): string[] {
  const held: (string | null | undefined)[] = [];
  if (config.kind === "http") {
    held.push(config.url_secret);
    for (const header of config.headers) held.push(headerSecret(header));
  } else if (config.kind === "claude_managed_agent") {
    held.push(config.api_key_secret);
  } else {
    held.push(config.token_secret);
  }
  return held.filter((name): name is string => Boolean(name));
}

/** A version suffix this dialog adds to a secret name: `-v` and six
 * letters or digits. */
const VERSION_SUFFIX = /-v[0-9a-z]{6}$/;

/** The longest secret name the hub's store takes. */
const SECRET_NAME_MAX = 128;

/** A new name for a new value of the secret `name`: its name without an
 * earlier version suffix, cut where the whole would get too long, plus a
 * fresh one. */
function newSecretVersion(name: string): string {
  const random = new Uint32Array(1);
  crypto.getRandomValues(random);
  const suffix = random[0]!.toString(36).padStart(6, "0").slice(-6);
  const ending = `-v${suffix}`;
  return name.replace(VERSION_SUFFIX, "").slice(0, SECRET_NAME_MAX - ending.length) + ending;
}

/** `config` with the secret names in `renamed` replaced. */
function withSecretNames(config: TargetConfig, renamed: Map<string, string>): TargetConfig {
  const to = (name: string): string => renamed.get(name) ?? name;
  if (config.kind === "http") {
    return {
      ...config,
      url_secret: config.url_secret ? to(config.url_secret) : config.url_secret,
      headers: config.headers.map((header): TargetHeader => {
        const secret = headerSecret(header);
        if (secret === null) return header;
        const prefix = "prefix" in header && header.prefix ? { prefix: header.prefix } : {};
        return { name: header.name, secret: to(secret), ...prefix };
      }),
    };
  }
  if (config.kind === "claude_managed_agent") {
    return { ...config, api_key_secret: to(config.api_key_secret) };
  }
  return { ...config, token_secret: to(config.token_secret) };
}

/** After a target was saved: remove each secret it named that a new
 * version replaced, if palaia made it for this target (`target-<name>-…`),
 * so an old key does not stay in the store. Only the hub sees every user of
 * a secret (another target, an external server sharing it, …), so it
 * removes one only when nothing reads it any more. A failure or a refusal
 * only leaves one behind. */
async function forgetReplacedSecrets(
  before: TargetConfig,
  after: TargetConfig,
  renamed: Map<string, string>,
): Promise<void> {
  const kept = new Set(secretsOf(after));
  const own = `target-${before.name}-`;
  for (const name of secretsOf(before)) {
    if (!renamed.has(name) || kept.has(name) || !name.startsWith(own)) continue;
    await api.deleteUnusedSecret(name).catch(() => undefined);
  }
}

/** The secret a header takes its value from, or `null` for a plain one. */
function headerSecret(header: TargetHeader): string | null {
  return "secret" in header && header.secret ? header.secret : null;
}

/** The secret name of every secret header row: the one it holds or was
 * given, or for a new row the first `header-N` name that neither another
 * row nor a stored secret of this target uses (issue 1160). Never from the
 * row's position: removing a header and adding one must not give two
 * headers the same secret. */
function headerSecretNames(
  targetName: string,
  rows: HeaderRow[],
  storedNames: Set<string>,
): Map<number, string> {
  const names = new Map<number, string>();
  const taken = new Set<string>(storedNames);
  for (const row of rows) if (row.secretName) taken.add(row.secretName);
  let next = 1;
  for (const row of rows) {
    if (!row.secret) continue;
    if (row.secretName) {
      names.set(row.key, row.secretName);
      continue;
    }
    let name = secretNameFor(targetName, `header-${next}`);
    while (taken.has(name)) name = secretNameFor(targetName, `header-${++next}`);
    taken.add(name);
    names.set(row.key, name);
  }
  return names;
}

function HeaderEditor({
  t,
  rows,
  targetName,
  storedNames,
  onChange,
}: {
  t: T;
  rows: HeaderRow[];
  targetName: string;
  storedNames: Set<string>;
  onChange: (rows: HeaderRow[]) => void;
}) {
  const nextKey = rows.reduce((max, row) => Math.max(max, row.key + 1), 0);
  const secretNames = headerSecretNames(targetName, rows, storedNames);
  function update(key: number, patch: Partial<HeaderRow>) {
    onChange(rows.map((row) => (row.key === key ? { ...row, ...patch } : row)));
  }
  return (
    <div className="stack stack--3">
      <div className="stack stack--1">
        <span className="field__label">{t.headers}</span>
        <span className="field__hint">{t.headersHint}</span>
      </div>
      {rows.map((row) => {
        const secretName = secretNames.get(row.key) ?? "";
        return (
          <div key={row.key} className="targets-header">
            <div className="automations-condition">
              <input
                className="input"
                aria-label={t.headerName}
                placeholder={HEADER_NAME_EXAMPLE}
                value={row.name}
                onChange={(event) => update(row.key, { name: event.target.value })}
              />
              <select
                className="input"
                aria-label={t.headerKind}
                value={row.secret ? "secret" : "plain"}
                onChange={(event) => update(row.key, { secret: event.target.value === "secret" })}
              >
                <option value="plain">{t.headerPlain}</option>
                <option value="secret">{t.headerSecret}</option>
              </select>
              <IconButton
                title={t.removeHeader}
                className="iconbtn--danger"
                onClick={() => onChange(rows.filter((r) => r.key !== row.key))}
              >
                <TrashIcon className="icon" />
              </IconButton>
            </div>
            {row.secret ? (
              <div className="stack stack--2">
                <LabeledInput
                  label={t.headerPrefix}
                  hint={t.headerPrefixHint}
                  placeholder={PREFIX_EXAMPLE}
                  value={row.prefix}
                  onChange={(event) => update(row.key, { prefix: event.target.value })}
                />
                <SecretInput
                  t={t}
                  label={t.headerSecretValue}
                  value={row.secretValue}
                  onValue={(secretValue) => update(row.key, { secretValue })}
                  name={secretName}
                  onName={(name) => update(row.key, { secretName: name })}
                  stored={storedNames.has(secretName)}
                />
              </div>
            ) : (
              <LabeledInput
                label={t.headerValue}
                value={row.value}
                onChange={(event) => update(row.key, { value: event.target.value })}
              />
            )}
          </div>
        );
      })}
      <div>
        <Button
          variant="plain"
          size="sm"
          onClick={() =>
            onChange([
              ...rows,
              {
                key: nextKey,
                name: "",
                secret: false,
                value: "",
                secretValue: "",
                prefix: "",
                secretName: null,
              },
            ])
          }
        >
          {t.addHeader}
        </Button>
      </div>
    </div>
  );
}

/** The name a secret is stored under unless the person picks another. */
function secretNameFor(targetName: string, slot: string): string {
  return `target-${targetName.trim() || "name"}-${slot}`;
}

/** The names a form's two single secrets are stored under. */
function secretNames(form: Form): { mainName: string; addressName: string } {
  const mainSlot = form.kind === "claude_managed_agent" ? "key" : "token";
  return {
    mainName: form.mainName ?? secretNameFor(form.name, mainSlot),
    addressName: form.urlSecretName ?? secretNameFor(form.name, "address"),
  };
}

/** The target the form describes, with the secrets to store first; or the
 * sentence saying what is missing. */
function buildTarget(
  form: Form,
  info: TargetInfo | null,
  t: T,
  storedNames: Set<string>,
): { config: TargetConfig; secrets: SecretUse[] } | string {
  const { mainName, addressName } = secretNames(form);
  const name = form.name.trim();
  if (!name) return t.nameRequired;
  if (!NAME_RE.test(name)) return t.nameInvalid;
  const calls = intOf(form.maxCalls);
  if (calls === null || calls < 1 || calls > 1000) return t.callsInvalid;
  const common = {
    name,
    label: form.label.trim() || null,
    enabled: info?.target.enabled ?? true,
    max_calls_per_hour: calls,
  };
  const secrets: SecretUse[] = [];
  /** A secret the target names; a value is needed unless this very name is stored. */
  function secret(secretName: string, value: string, what: string): string | null {
    const typed = value.trim();
    if (typed) {
      secrets.push({ name: secretName, value: typed, what });
      return null;
    }
    return storedNames.has(secretName) ? null : t.secretRequired(what);
  }
  if (form.kind === "claude_routine") {
    if (!form.routineId.trim()) return t.required(t.routine);
    const missing = secret(mainName, form.mainValue, t.routineToken);
    if (missing) return missing;
    return {
      config: {
        ...common,
        kind: "claude_routine",
        routine_id: form.routineId.trim(),
        token_secret: mainName,
      },
      secrets,
    };
  }
  if (form.kind === "claude_managed_agent") {
    if (!form.agentId.trim()) return t.required(t.agentId);
    if (!form.environmentId.trim()) return t.required(t.environmentId);
    if (form.session === "fixed" && !form.sessionId.trim()) return t.required(t.sessionId);
    const version = form.agentVersion.trim() ? intOf(form.agentVersion) : null;
    if (form.agentVersion.trim() && (version === null || version < 1)) {
      return t.numberInvalid(t.agentVersion);
    }
    const reply = intOf(form.replyTimeout);
    if (reply === null) return t.numberInvalid(t.replyTimeout);
    const missing = secret(mainName, form.mainValue, t.apiKey);
    if (missing) return missing;
    return {
      config: {
        ...common,
        kind: "claude_managed_agent",
        api_key_secret: mainName,
        agent_id: form.agentId.trim(),
        agent_version: version,
        environment_id: form.environmentId.trim(),
        session: form.session,
        session_id: form.session === "fixed" ? form.sessionId.trim() : null,
        reply_timeout_seconds: reply,
      },
      secrets,
    };
  }
  if (form.kind === "chatgpt_workspace_agent") {
    if (!form.triggerId.trim()) return t.required(t.trigger);
    if (form.conversation === "fixed" && !form.conversationKey.trim()) {
      return t.required(t.chatKey);
    }
    const missing = secret(mainName, form.mainValue, t.triggerToken);
    if (missing) return missing;
    return {
      config: {
        ...common,
        kind: "chatgpt_workspace_agent",
        trigger_id: form.triggerId.trim(),
        token_secret: mainName,
        conversation: form.conversation,
        conversation_key: form.conversation === "fixed" ? form.conversationKey.trim() : null,
      },
      secrets,
    };
  }
  // A web service.
  if (form.urlIsSecret) {
    const missing = secret(addressName, form.urlSecretValue, t.addressSecret);
    if (missing) return missing;
  } else if (!form.url.trim()) {
    return t.required(t.address);
  }
  const timeout = intOf(form.timeout);
  if (timeout === null) return t.numberInvalid(t.timeout);
  const headers: TargetHeader[] = [];
  const headerNames = headerSecretNames(form.name, form.headers, storedNames);
  for (const row of form.headers) {
    const headerName = row.name.trim();
    if (!headerName) return t.required(t.headerName);
    if (row.secret) {
      const name = headerNames.get(row.key) ?? "";
      const missing = secret(name, row.secretValue, `${t.headerSecretValue} (${headerName})`);
      if (missing) return missing;
      headers.push({ name: headerName, secret: name, ...(row.prefix ? { prefix: row.prefix } : {}) });
    } else {
      headers.push({ name: headerName, value: row.value });
    }
  }
  return {
    config: {
      ...common,
      kind: "http",
      method: form.method,
      url: form.urlIsSecret ? null : form.url.trim(),
      url_secret: form.urlIsSecret ? addressName : null,
      headers,
      body_template: form.method === "GET" ? "" : form.body,
      content_type: form.contentType.trim() || DEFAULT_CONTENT_TYPE,
      private_network: form.privateNetwork,
      retry: form.retry,
      timeout_seconds: timeout,
    },
    secrets,
  };
}


// ---------------------------------------------------------------- dialog

/** The Add / Edit dialog; keyed by the caller so each opening starts clean. */
export function TargetDialog({
  info,
  onClose,
  onSaved,
}: {
  /** The target to edit, or `null` for a new one. */
  info: TargetInfo | null;
  onClose: () => void;
  onSaved: (saved: TargetInfo) => void;
}) {
  const t = useMessages(targetsMessages);
  const editing = info !== null;
  const [form, setForm] = useState<Form>(() => (info ? formFrom(info) : blankForm(TARGET_KINDS[0]!)));
  const [saving, setSaving] = useState(false);
  const [error, setError] = useState<string | null>(null);
  // 403: nobody is signed in to this dashboard. Adding or changing a target
  // decides where a stored key goes, so the hub asks for a signed-in owner.
  const [needsSignIn, setNeedsSignIn] = useState(false);

  function set(patch: Partial<Form>) {
    setForm((prev) => ({ ...prev, ...patch }));
  }

  // The secret names the target already holds, and which of them are stored.
  const storedNames = new Set<string>();
  if (info) {
    for (const name of secretsOf(info.target)) {
      if (!info.missing_secrets.includes(name)) storedNames.add(name);
    }
  }

  const { mainName, addressName } = secretNames(form);

  async function save() {
    setError(null);
    const built = buildTarget(form, info, t, storedNames);
    if (typeof built === "string") {
      setError(built);
      return;
    }
    setSaving(true);
    // Versions stored by this save, removed again if the target is refused.
    const fresh: string[] = [];
    try {
      // A typed value never overwrites a secret a target uses now (issue
      // 1158): until the hub accepts the new configuration, the old one
      // (its address, its other secrets) stays active and must keep the old
      // value, and a refused target must leave every secret as it was. So
      // such a value goes in as a new version under a name of its own, and
      // the target's reference switches to it together with the rest of
      // its configuration. The values go first, so the target never exists
      // without its secrets.
      const everyTarget = await api.listTargets();
      const inUse = new Set(everyTarget.flatMap((other) => secretsOf(other.target)));
      const renamed = new Map<string, string>();
      for (const item of built.secrets) {
        const name = inUse.has(item.name) ? newSecretVersion(item.name) : item.name;
        await api.storeSecret(name, item.value);
        if (name !== item.name) {
          fresh.push(name);
          renamed.set(item.name, name);
        }
      }
      const config = withSecretNames(built.config, renamed);
      const saved = info
        ? await api.replaceTarget(info.target.name, config)
        : await api.createTarget(config);
      fresh.length = 0;
      if (info) await forgetReplacedSecrets(info.target, config, renamed);
      onSaved(saved);
    } catch (err) {
      // The hub may have taken the target although its answer never came
      // (a dropped connection): then it names these versions now. So they
      // go only if nothing on the hub reads them.
      for (const name of fresh) await api.deleteUnusedSecret(name).catch(() => undefined);
      if (err instanceof ApiError && err.status === 403) setNeedsSignIn(true);
      else setError(describeSaveError(err));
    } finally {
      setSaving(false);
    }
  }

  return (
    <Dialog
      open
      onClose={onClose}
      size="form"
      title={info ? t.dialogEdit(info.target.name) : t.dialogNew}
      description={t.dialogDescription}
      footer={
        <>
          <Button onClick={onClose} disabled={saving}>
            {t.cancel}
          </Button>
          <Button variant="primary" onClick={() => void save()} loading={saving}>
            {saving ? t.saving : editing ? t.saveEdit : t.saveNew}
          </Button>
        </>
      }
    >
      {editing ? null : (
        <SelectField<TargetKind>
          label={t.kind}
          hint={t.kindHelp(form.kind)}
          value={form.kind}
          options={TARGET_KINDS.map((kind) => ({ value: kind, label: t.kindWord(kind) }))}
          onChange={(kind) => set({ kind })}
        />
      )}
      <LabeledInput
        label={t.name}
        hint={t.nameHint}
        disabled={editing}
        autoComplete="off"
        value={form.name}
        onChange={(event) => set({ name: event.target.value })}
      />
      <LabeledInput
        label={t.label}
        hint={t.labelHint}
        optional
        value={form.label}
        onChange={(event) => set({ label: event.target.value })}
      />

      {form.kind === "claude_routine" ? (
        <>
          <p className="t-sm t-muted">{t.routineNote}</p>
          <LabeledInput
            label={t.routine}
            hint={t.routineHint}
            placeholder={ROUTINE_EXAMPLE}
            value={form.routineId}
            onChange={(event) => set({ routineId: event.target.value })}
          />
          <SecretInput
            t={t}
            label={t.routineToken}
            hint={t.routineTokenHint}
            value={form.mainValue}
            onValue={(mainValue) => set({ mainValue })}
            name={mainName}
            onName={(name) => set({ mainName: name })}
            stored={storedNames.has(mainName)}
          />
        </>
      ) : null}

      {form.kind === "claude_managed_agent" ? (
        <>
          <SecretInput
            t={t}
            label={t.apiKey}
            hint={t.apiKeyHint}
            value={form.mainValue}
            onValue={(mainValue) => set({ mainValue })}
            name={mainName}
            onName={(name) => set({ mainName: name })}
            stored={storedNames.has(mainName)}
          />
          <LabeledInput
            label={t.agentId}
            hint={t.agentIdHint}
            placeholder={AGENT_EXAMPLE}
            value={form.agentId}
            onChange={(event) => set({ agentId: event.target.value })}
          />
          <LabeledInput
            label={t.agentVersion}
            hint={t.agentVersionHint}
            optional
            inputMode="numeric"
            value={form.agentVersion}
            onChange={(event) => set({ agentVersion: event.target.value })}
          />
          <LabeledInput
            label={t.environmentId}
            hint={t.environmentIdHint}
            placeholder={ENV_EXAMPLE}
            value={form.environmentId}
            onChange={(event) => set({ environmentId: event.target.value })}
          />
          <SelectField<TargetSessionMode>
            label={t.sessions}
            value={form.session}
            options={SESSION_MODES.map((mode) => ({ value: mode, label: t.sessionOption(mode) }))}
            onChange={(session) => set({ session })}
          />
          {form.session === "fixed" ? (
            <LabeledInput
              label={t.sessionId}
              hint={t.sessionIdHint}
              placeholder={SESSION_EXAMPLE}
              value={form.sessionId}
              onChange={(event) => set({ sessionId: event.target.value })}
            />
          ) : null}
          <LabeledInput
            label={t.replyTimeout}
            hint={t.replyTimeoutHint}
            inputMode="numeric"
            value={form.replyTimeout}
            onChange={(event) => set({ replyTimeout: event.target.value })}
          />
        </>
      ) : null}

      {form.kind === "chatgpt_workspace_agent" ? (
        <>
          <LabeledInput
            label={t.trigger}
            hint={t.triggerHint}
            placeholder={TRIGGER_EXAMPLE}
            value={form.triggerId}
            onChange={(event) => set({ triggerId: event.target.value })}
          />
          <SecretInput
            t={t}
            label={t.triggerToken}
            hint={t.triggerTokenHint}
            value={form.mainValue}
            onValue={(mainValue) => set({ mainValue })}
            name={mainName}
            onName={(name) => set({ mainName: name })}
            stored={storedNames.has(mainName)}
          />
          <SelectField<TargetSessionMode>
            label={t.chats}
            value={form.conversation}
            options={SESSION_MODES.map((mode) => ({ value: mode, label: t.chatOption(mode) }))}
            onChange={(conversation) => set({ conversation })}
          />
          {form.conversation === "fixed" ? (
            <LabeledInput
              label={t.chatKey}
              hint={t.chatKeyHint}
              value={form.conversationKey}
              onChange={(event) => set({ conversationKey: event.target.value })}
            />
          ) : null}
        </>
      ) : null}

      {form.kind === "http" ? (
        <>
          <SwitchRow
            label={t.addressIsSecret}
            consequence={t.addressIsSecretHint}
            checked={form.urlIsSecret}
            onChange={(urlIsSecret) => set({ urlIsSecret })}
          />
          {form.urlIsSecret ? (
            <SecretInput
              t={t}
              label={t.addressSecret}
              value={form.urlSecretValue}
              onValue={(urlSecretValue) => set({ urlSecretValue })}
              name={addressName}
              onName={(name) => set({ urlSecretName: name })}
              stored={storedNames.has(addressName)}
            />
          ) : (
            <LabeledInput
              label={t.address}
              hint={t.addressHint}
              placeholder={ADDRESS_EXAMPLE}
              value={form.url}
              onChange={(event) => set({ url: event.target.value })}
            />
          )}
          <SelectField<HttpMethod>
            label={t.method}
            value={form.method}
            options={METHODS.map((method) => ({ value: method, label: t.methodOption(method) }))}
            onChange={(method) => set({ method })}
          />
          <HeaderEditor
            t={t}
            rows={form.headers}
            targetName={form.name}
            storedNames={storedNames}
            onChange={(headers) => set({ headers })}
          />
          {form.method === "GET" ? null : (
            <Field label={t.body} hint={t.bodyHint}>
              <textarea
                className="input input--mono"
                rows={4}
                value={form.body}
                onChange={(event) => set({ body: event.target.value })}
              />
            </Field>
          )}
          <LabeledInput
            label={t.contentType}
            hint={t.contentTypeHint}
            value={form.contentType}
            onChange={(event) => set({ contentType: event.target.value })}
          />
          <SwitchRow
            label={t.privateNetwork}
            consequence={t.privateNetworkHint}
            checked={form.privateNetwork}
            onChange={(privateNetwork) => set({ privateNetwork })}
          />
          <LabeledInput
            label={t.timeout}
            hint={t.timeoutHint}
            inputMode="numeric"
            value={form.timeout}
            onChange={(event) => set({ timeout: event.target.value })}
          />
        </>
      ) : null}

      {form.kind === "http" ? (
        <SwitchRow
          label={t.retry}
          consequence={t.retryNote(form.kind)}
          checked={form.retry}
          onChange={(retry) => set({ retry })}
        />
      ) : (
        <p className="t-sm t-muted">{t.retryNote(form.kind)}</p>
      )}

      <LabeledInput
        label={t.maxCalls}
        hint={t.maxCallsHint}
        inputMode="numeric"
        value={form.maxCalls}
        onChange={(event) => set({ maxCalls: event.target.value })}
      />
      {needsSignIn ? (
        <SignInRequired
          testId="targets-need-sign-in"
          title={t.needsSignInTitle}
          reason={t.needsSignInReason}
        />
      ) : null}
      {error ? (
        <p className="field__error" role="alert">
          {error}
        </p>
      ) : null}
    </Dialog>
  );
}

// ------------------------------------------------------------------ list

function TestResult({ t, result }: { t: T; result: TargetTestResult }) {
  // Only a web address is made a link: the hub's `link` comes from another service.
  const link = result.link && /^https?:\/\//i.test(result.link) ? result.link : null;
  return (
    <div className="stack stack--2" role="status">
      <p className="t-sm">
        <StatusPill tone={result.ok ? "ok" : "error"}>
          {result.ok ? t.testOk : t.testFailed}
        </StatusPill>{" "}
        {result.detail}
      </p>
      {link ? (
        <p className="t-sm">
          <a href={link} target="_blank" rel="noreferrer">
            {t.openRun}
          </a>
        </p>
      ) : null}
      {result.reply ? (
        <p className="t-sm">
          {t.theAnswer} <q>{result.reply}</q>
        </p>
      ) : null}
    </div>
  );
}

function TargetRow({
  info,
  onEdit,
  onChanged,
  onDelete,
}: {
  info: TargetInfo;
  onEdit: () => void;
  onChanged: () => void;
  onDelete: () => void;
}) {
  const t = useMessages(targetsMessages);
  const toast = useToast();
  const labelId = useId();
  const config = info.target;
  const [testing, setTesting] = useState(false);
  const [result, setResult] = useState<TargetTestResult | null>(null);

  async function toggle(enabled: boolean) {
    try {
      await api.setTargetEnabled(config.name, enabled);
    } catch (err) {
      toast.show(describeApiError(err));
      return;
    }
    onChanged();
  }

  async function test() {
    setTesting(true);
    setResult(null);
    try {
      setResult(await api.testTarget(config.name));
    } catch (err) {
      setResult({
        ok: false,
        detail: describeApiError(err),
        target: config.name,
        kind: config.kind,
        link: null,
        reply: null,
        retryable: false,
        limited: false,
      });
    } finally {
      setTesting(false);
    }
  }

  return (
    <div className="automations-row">
      <div className="automations-row__head">
        <div className="automations-row__main">
          <span className="listrow__title" id={labelId}>
            {config.label || config.name}
          </span>
          <span className="listrow__desc">
            {config.label ? `${config.name} · ` : ""}
            {t.kindWord(config.kind)} · {t.callsLimit(config.max_calls_per_hour)}
          </span>
        </div>
        <div className="automations-row__actions">
          <span className="t-sm t-muted" aria-hidden="true">
            {config.enabled ? t.on : t.off}
          </span>
          <Switch checked={config.enabled} onChange={(on) => void toggle(on)} labelledBy={labelId} />
        </div>
      </div>
      {info.problem ? (
        <Callout tone="warn" title={t.invalidTitle}>
          {t.invalidBody(info.problem)}
        </Callout>
      ) : null}
      {info.missing_secrets.length > 0 ? (
        <Callout tone="warn" title={t.missingTitle}>
          {t.missingBody(info.missing_secrets.join(", "))}
        </Callout>
      ) : null}
      <div className="automations-row__tools">
        <Button size="sm" onClick={() => void test()} loading={testing}>
          {testing ? t.testing : t.testIt}
        </Button>
        <IconButton title={t.edit} onClick={onEdit}>
          <EditIcon className="icon" />
        </IconButton>
        <IconButton title={t.delete} className="iconbtn--danger" onClick={onDelete}>
          <TrashIcon className="icon" />
        </IconButton>
      </div>
      {result ? <TestResult t={t} result={result} /> : null}
    </div>
  );
}

/** The list of agent targets, with edit and delete. */
export function TargetList({
  targets,
  onRefresh,
  onEdit,
}: {
  targets: TargetsLoad;
  onRefresh: () => void;
  onEdit: (info: TargetInfo) => void;
}) {
  const t = useMessages(targetsMessages);
  const [deleting, setDeleting] = useState<TargetInfo | null>(null);
  const [busy, setBusy] = useState(false);
  const [deleteError, setDeleteError] = useState<string | null>(null);

  async function remove(info: TargetInfo) {
    setBusy(true);
    setDeleteError(null);
    try {
      await api.deleteTarget(info.target.name);
    } catch (err) {
      // A target in use is refused with who uses it (409): shown here.
      setDeleteError(describeApiError(err));
      setBusy(false);
      return;
    }
    setBusy(false);
    setDeleting(null);
    onRefresh();
  }

  if (targets.state === "off") {
    return <Callout tone="neutral" title={t.featureOff} />;
  }
  if (targets.data === null) {
    return targets.state === "error" ? (
      <ErrorState title={t.errorTitle} details={targets.error} onRetry={onRefresh}>
        {t.errorBody}
      </ErrorState>
    ) : (
      <LoadingState label={t.loading} />
    );
  }
  return (
    <div className="stack stack--4">
      <p className="t-muted">{t.intro}</p>
      {targets.data.length === 0 ? (
        <EmptyState mark={<AutomationsIcon className="icon icon--xl" />} title={t.emptyTitle}>
          {t.emptyBody}
        </EmptyState>
      ) : (
        <div className="card">
          {targets.data.map((info) => (
            <TargetRow
              key={info.target.name}
              info={info}
              onEdit={() => onEdit(info)}
              onChanged={onRefresh}
              onDelete={() => {
                setDeleteError(null);
                setDeleting(info);
              }}
            />
          ))}
        </div>
      )}
      <ConfirmDialog
        open={deleting !== null}
        onCancel={() => setDeleting(null)}
        onConfirm={() => deleting && void remove(deleting)}
        title={t.deleteTitle(deleting?.target.label || deleting?.target.name || "")}
        confirmLabel={t.deleteConfirm}
        destructive
        busy={busy}
      >
        <p>{t.deleteBody}</p>
        {deleteError ? (
          <p className="field__error" role="alert">
            {deleteError}
          </p>
        ) : null}
      </ConfirmDialog>
    </div>
  );
}
