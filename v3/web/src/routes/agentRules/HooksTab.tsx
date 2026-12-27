/**
 * Agent rules › Hooks (SPEC-710 "Hooks"): your hooks, defined once for all
 * computers; on, off, change, delete; and per computer whether each one is
 * approved there. A computer runs a new or changed hook only after a person
 * there approved that exact version (`palaia agents approve`), so the page
 * says so in place.
 */
import { useId, useState } from "react";

import {
  Button,
  Callout,
  ConfirmDialog,
  Dialog,
  EmptyState,
  Field,
  IconButton,
  LabeledInput,
  StatusPill,
  Switch,
  SwitchRow,
  useToast,
} from "../../components";
import type {
  AgentDevice,
  AgentHook,
  AgentHookEvent,
  AgentHookInput,
} from "../../lib/api/client";
import { api } from "../../lib/api/client";
import { useMessages } from "../../lib/i18n";
import { AutomationsIcon, EditIcon, TrashIcon } from "../../shell/icons";
import { CopyLine } from "../settings/Devices";
import { agentRulesMessages } from "./AgentRules.messages";
import {
  type Failure,
  hookStateTone,
  useAgentDevices,
  useAgentRules,
  useAppName,
  useFailure,
} from "./context";
import { hooksTabMessages } from "./HooksTab.messages";
import { AppChecks, FailureNote, SelectField } from "./shared";

/** The command a person runs on a computer to approve palaia's hooks there:
 * a command, not language. */
export const APPROVE_COMMAND = "palaia agents approve";

const EVENTS: AgentHookEvent[] = [
  "session_start",
  "user_prompt",
  "pre_tool_use",
  "post_tool_use",
  "stop",
  "session_end",
];

function hookInput(hook: AgentHook): AgentHookInput {
  return {
    name: hook.name,
    event: hook.event,
    matcher: hook.matcher,
    command: hook.command,
    timeout_s: hook.timeout_s,
    apps: hook.apps,
    enabled: hook.enabled,
  };
}

/** What every computer reported about one hook, per app. */
function HookOnComputers({ hook, devices }: { hook: AgentHook; devices: AgentDevice[] | null }) {
  const t = useMessages(hooksTabMessages);
  const appName = useAppName();
  const reports = (devices ?? []).flatMap((device) =>
    (device.report?.hooks ?? [])
      .filter((entry) => entry.id === hook.id)
      .map((entry) => ({ device, entry })),
  );
  if (devices === null) return null;
  return (
    <div className="stack stack--1">
      <span className="t-sm t-strong">{t.onComputers}</span>
      {reports.length === 0 ? (
        <span className="t-sm t-muted">{t.noReport}</span>
      ) : (
        <ul className="agentrules-states">
          {reports.map(({ device, entry }) => {
            // What the computer said about an earlier version says nothing
            // about the command shown above.
            const reported = entry.pending_version ?? entry.approved_version;
            const older = typeof reported === "number" && reported !== hook.version;
            return (
              <li key={`${device.id}-${entry.app}`} className="row row--wrap row--tight">
                <span className="t-sm">{t.stateWhere(device.name, appName(entry.app))}</span>
                {older ? (
                  <>
                    <StatusPill tone="neutral">{t.notSynced}</StatusPill>
                    <span className="t-meta">
                      {t.newerVersion(hook.version, entry.approved_version ?? null)}
                    </span>
                  </>
                ) : (
                  <>
                    <StatusPill tone={hookStateTone(entry.state)} title={entry.detail || undefined}>
                      {t.hookState(entry.state)}
                    </StatusPill>
                    {entry.state === "waiting" && entry.approved_version ? (
                      <span className="t-meta">{t.olderApproved(entry.approved_version)}</span>
                    ) : null}
                  </>
                )}
              </li>
            );
          })}
        </ul>
      )}
    </div>
  );
}

function HookRow({
  hook,
  devices,
  onDelete,
}: {
  hook: AgentHook;
  devices: AgentDevice[] | null;
  onDelete: () => void;
}) {
  const t = useMessages(hooksTabMessages);
  const shared = useMessages(agentRulesMessages);
  const toast = useToast();
  const toFailure = useFailure();
  const { refresh, openHook } = useAgentRules();
  const appName = useAppName();
  const labelId = useId();
  const [busy, setBusy] = useState(false);

  async function toggle(enabled: boolean) {
    setBusy(true);
    try {
      await api.updateAgentHook(hook.id, { ...hookInput(hook), enabled });
      await refresh();
    } catch (err) {
      const failure = toFailure(err);
      if (!failure.signIn) toast.show(failure.text);
    } finally {
      setBusy(false);
    }
  }

  return (
    <div className="agentrules-row" data-testid={`hook-${hook.id}`}>
      <div className="agentrules-row__head">
        <div className="agentrules-row__main">
          <span className="listrow__title" id={labelId}>
            {hook.name}
          </span>
          <span className="listrow__desc">
            {t.event(hook.event)} · {hook.apps.map(appName).join(", ")}
          </span>
          <code className="agentrules-path t-sm">{hook.command}</code>
          <span className="listrow__meta">
            {[hook.matcher ? t.matcherLine(hook.matcher) : null, t.timeoutLine(hook.timeout_s)]
              .filter(Boolean)
              .join(" · ")}
          </span>
        </div>
        <div className="agentrules-row__actions">
          <span className="t-sm t-muted" aria-hidden="true">
            {hook.enabled ? t.hookOn : t.hookOff}
          </span>
          <Switch
            checked={hook.enabled}
            disabled={busy}
            onChange={(on) => void toggle(on)}
            labelledBy={labelId}
          />
          <IconButton title={shared.edit} onClick={() => openHook(hook)}>
            <EditIcon className="icon" />
          </IconButton>
          <IconButton title={t.delete} className="iconbtn--danger" onClick={onDelete}>
            <TrashIcon className="icon" />
          </IconButton>
        </div>
      </div>
      <HookOnComputers hook={hook} devices={devices} />
    </div>
  );
}

export function HooksTab() {
  const t = useMessages(hooksTabMessages);
  const toast = useToast();
  const toFailure = useFailure();
  const { doc, refresh, openHook } = useAgentRules();
  const { devices } = useAgentDevices();
  const [deleting, setDeleting] = useState<AgentHook | null>(null);
  const [busy, setBusy] = useState(false);
  const [failure, setFailure] = useState<Failure | null>(null);
  const hooks = doc.hooks.filter((hook) => !hook.removed);

  async function remove(hook: AgentHook) {
    setBusy(true);
    setFailure(null);
    try {
      await api.deleteAgentHook(hook.id);
      toast.show(t.deleted);
      setDeleting(null);
      await refresh();
    } catch (err) {
      setFailure(toFailure(err));
    } finally {
      setBusy(false);
    }
  }

  return (
    <div className="stack stack--4">
      <p className="t-muted">{t.intro}</p>
      <Callout tone="info" title={t.approvalTitle}>
        <div className="stack stack--2">
          <p>{t.approvalBody}</p>
          <CopyLine label={t.approveLabel} line={APPROVE_COMMAND} />
        </div>
      </Callout>
      {hooks.length === 0 ? (
        <EmptyState
          mark={<AutomationsIcon className="icon icon--xl" />}
          title={t.emptyTitle}
          actions={<Button onClick={() => openHook(null)}>{t.addHook}</Button>}
        >
          {t.emptyBody}
        </EmptyState>
      ) : (
        <div className="card">
          {hooks.map((hook) => (
            <HookRow
              key={hook.id}
              hook={hook}
              devices={devices}
              onDelete={() => {
                setFailure(null);
                setDeleting(hook);
              }}
            />
          ))}
        </div>
      )}
      <ConfirmDialog
        open={deleting !== null}
        onCancel={() => setDeleting(null)}
        onConfirm={() => deleting && void remove(deleting)}
        title={t.deleteTitle(deleting?.name ?? "")}
        confirmLabel={t.deleteConfirm}
        destructive
        busy={busy}
      >
        <p>{t.deleteBody}</p>
        <FailureNote failure={failure} />
      </ConfirmDialog>
    </div>
  );
}

/** The moments the chosen apps have, in palaia's order. */
function eventsFor(
  apps: readonly string[],
  catalog: { id: string; hook_events: AgentHookEvent[] }[],
): AgentHookEvent[] {
  const known = new Set(
    catalog.filter((app) => apps.includes(app.id)).flatMap((app) => app.hook_events),
  );
  return EVENTS.filter((event) => known.has(event));
}

/** Add or change one hook. */
export function HookDialog({ hook, onClose }: { hook: AgentHook | null; onClose: () => void }) {
  const t = useMessages(hooksTabMessages);
  const shared = useMessages(agentRulesMessages);
  const toast = useToast();
  const toFailure = useFailure();
  const { doc, refresh } = useAgentRules();
  const appName = useAppName();
  const commandId = useId();
  const hookApps = doc.apps.filter((app) => app.hook_events.length > 0);
  const [name, setName] = useState(hook?.name ?? "");
  const [apps, setApps] = useState<string[]>(hook?.apps ?? hookApps.map((app) => app.id));
  const [event, setEvent] = useState<AgentHookEvent | "">(hook?.event ?? "session_start");
  const [matcher, setMatcher] = useState(hook?.matcher ?? "");
  const [command, setCommand] = useState(hook?.command ?? "");
  const [timeout, setTimeoutText] = useState(String(hook?.timeout_s ?? 30));
  const [enabled, setEnabled] = useState(hook?.enabled ?? true);
  const [errors, setErrors] = useState<Record<string, string>>({});
  const [failure, setFailure] = useState<Failure | null>(null);
  const [saving, setSaving] = useState(false);

  const offered = eventsFor(apps, hookApps);
  // An event the chosen apps no longer have falls back to the first they have.
  const chosen: AgentHookEvent | "" =
    event && offered.includes(event) ? event : (offered[0] ?? "");
  const missing = chosen
    ? apps.filter((id) => !hookApps.find((app) => app.id === id)?.hook_events.includes(chosen))
    : [];

  async function save() {
    const found: Record<string, string> = {};
    const seconds = Number(timeout.trim());
    if (!name.trim()) found.name = t.nameRequired;
    if (apps.length === 0) found.apps = t.appsRequired;
    if (!command.trim()) found.command = t.commandRequired;
    if (!/^\d+$/.test(timeout.trim()) || seconds < 1 || seconds > 600) {
      found.timeout = t.timeoutInvalid;
    }
    setErrors(found);
    setFailure(null);
    if (Object.keys(found).length > 0 || !chosen) return;
    const body: AgentHookInput = {
      name: name.trim(),
      event: chosen,
      matcher: matcher.trim(),
      command: command.trim(),
      timeout_s: seconds,
      apps,
      enabled,
    };
    setSaving(true);
    try {
      if (hook) await api.updateAgentHook(hook.id, body);
      else await api.createAgentHook(body);
      toast.show(shared.saved);
      await refresh();
      onClose();
    } catch (err) {
      setFailure(toFailure(err));
    } finally {
      setSaving(false);
    }
  }

  return (
    <Dialog
      open
      onClose={onClose}
      size="form"
      title={hook ? t.dialogEdit : t.dialogNew}
      description={t.dialogDescription}
      footer={
        <>
          <Button onClick={onClose} disabled={saving}>
            {shared.cancel}
          </Button>
          <Button variant="primary" onClick={() => void save()} loading={saving}>
            {saving ? shared.saving : hook ? t.saveEdit : t.saveNew}
          </Button>
        </>
      }
    >
      <LabeledInput
        label={t.name}
        hint={t.nameHint}
        error={errors.name}
        invalid={Boolean(errors.name)}
        autoComplete="off"
        value={name}
        onChange={(e) => setName(e.target.value)}
      />
      <AppChecks
        label={t.apps}
        hint={t.appsHint}
        error={errors.apps}
        apps={hookApps}
        value={apps}
        onChange={setApps}
      />
      <SelectField<AgentHookEvent | "">
        label={t.eventLabel}
        hint={
          offered.length === 0
            ? t.eventChooseApps
            : missing.length > 0
              ? t.eventMissing(missing.map(appName).join(", "))
              : t.eventHint
        }
        value={chosen}
        disabled={offered.length === 0}
        onChange={setEvent}
        options={offered.map((value) => ({ value, label: t.event(value) }))}
      />
      <LabeledInput
        label={t.matcher}
        hint={t.matcherHint}
        optional
        className="input--mono"
        autoComplete="off"
        spellCheck={false}
        value={matcher}
        onChange={(e) => setMatcher(e.target.value)}
      />
      <Field label={t.command} hint={t.commandHint} error={errors.command} controlId={commandId}>
        <textarea
          id={commandId}
          className={errors.command ? "input input--mono input--error" : "input input--mono"}
          rows={3}
          spellCheck={false}
          aria-invalid={errors.command ? "true" : undefined}
          value={command}
          onChange={(e) => setCommand(e.target.value)}
        />
      </Field>
      <LabeledInput
        label={t.timeout}
        hint={t.timeoutHint}
        error={errors.timeout}
        invalid={Boolean(errors.timeout)}
        type="number"
        inputMode="numeric"
        min={1}
        max={600}
        className="input--short"
        value={timeout}
        onChange={(e) => setTimeoutText(e.target.value)}
      />
      <SwitchRow
        label={t.enabled}
        consequence={t.enabledHint}
        checked={enabled}
        onChange={setEnabled}
      />
      <FailureNote failure={failure} />
    </Dialog>
  );
}
