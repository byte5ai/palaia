/**
 * SPEC-307 deliverable #4: the "when → only when → then" automations, and
 * deliverable #5's ready-made recipes (shown on the empty list; one click
 * opens the New automation dialog prefilled — nothing runs until saved).
 *
 * Copy follows system.md §3 and principles §0.1: no protocol or
 * implementation word in a label, heading, button, pill or option (see the
 * lint in `Automations.test.tsx`). The event names stay the stored values,
 * never the labels.
 */
import { useEffect, useId, useState } from "react";

import {
  Button,
  ConfirmDialog,
  Dialog,
  Disclosure,
  EmptyState,
  Field,
  LabeledInput,
  ListRow,
  StatusPill,
  Switch,
  useToast,
} from "../components";
import type {
  AutomationAction,
  AutomationInfo,
  ConditionClause,
  DeliveryLogEntry,
} from "../lib/api/client";
import { api } from "../lib/api/client";
import { describeApiError } from "../lib/errors";
import { exactTime, timeAgo } from "../lib/format";
import { useLocale, useMessages } from "../lib/i18n";
import { AutomationsIcon } from "../shell/icons";
import { automationEditorMessages } from "./AutomationEditor.messages";

type EditorTexts = (typeof automationEditorMessages)["byLocale"]["en"];

/** The events a person is likely to pick; the labels are in the catalog. */
const TRIGGER_EVENTS = [
  "memory.entry.created",
  "memory.entry.updated",
  "inbox.captured",
  "curator.capture.needs_review",
  "curator.run.finished",
  "doctor.finding",
  "client.connected",
  "*",
];

/** Examples in an empty field, not language: the same in every language. */
const MEMORY_EXAMPLE = "work";
const VALUE_NAME_EXAMPLE = "last-client";

const ACTION_KINDS: AutomationAction["kind"][] = ["notification", "memory_write", "stash_set"];

const CONDITION_FIELDS = ["event", "origin", "vault"];

const CONDITION_OPS: ConditionClause["op"][] = ["equals", "contains", "prefix"];

/** A label as the middle of a sentence: its first letter in lower case. */
function lowerFirst(text: string): string {
  return text.charAt(0).toLowerCase() + text.slice(1);
}

export interface Recipe {
  id: string;
  title: string;
  description: string;
  trigger_event: string;
  condition: ConditionClause[];
  action: AutomationAction;
}

/** Deliverable #5: ready-made automations for the empty list. */
function recipesFor(t: EditorTexts): Recipe[] {
  return [
    {
      id: "notify-review",
      title: t.recipeReviewTitle,
      description: t.recipeReviewDescription,
      trigger_event: "curator.capture.needs_review",
      condition: [],
      // A plain sentence: the event names its note only by its path, and the
      // person finds the note under Memories › Needs review.
      action: { kind: "notification", title_template: t.recipeReviewNotification },
    },
    {
      id: "notify-doctor",
      title: t.recipeDoctorTitle,
      description: t.recipeDoctorDescription,
      trigger_event: "doctor.finding",
      condition: [],
      action: { kind: "notification", title_template: "{{data.severity}}: {{data.detail}}" },
    },
    {
      id: "remember-capture",
      title: t.recipeCaptureTitle,
      description: t.recipeCaptureDescription,
      trigger_event: "inbox.captured",
      condition: [],
      action: {
        kind: "memory_write",
        vault: "",
        what_it_concerns_template: t.recipeCaptureWhat,
        why_keep_template: t.recipeCaptureWhy,
        content_template: "{{data.title}}",
      },
    },
    {
      id: "stash-last-client",
      title: t.recipeClientTitle,
      description: t.recipeClientDescription,
      trigger_event: "client.connected",
      condition: [],
      action: {
        kind: "stash_set",
        namespace: "automations",
        key_template: "last-client",
        value_template: "{{data.client_name}}",
      },
    },
  ];
}

function defaultActionFor(kind: AutomationAction["kind"]): AutomationAction {
  if (kind === "memory_write") {
    return { kind, vault: "", what_it_concerns_template: "", why_keep_template: "", content_template: "" };
  }
  if (kind === "stash_set") {
    return { kind, namespace: "automations", key_template: "", value_template: "" };
  }
  return { kind, title_template: "", body_template: "" };
}

function Placeholders() {
  const t = useMessages(automationEditorMessages);
  return (
    <Disclosure summary={t.placeholdersSummary}>
      <ul className="automations-placeholders">
        <li>
          <code>{"{{event}}"}</code> — {t.placeholderEvent}
        </li>
        <li>
          <code>{"{{vault}}"}</code> — {t.placeholderVault}
        </li>
        <li>
          <code>{"{{data.title}}"}</code> — {t.placeholderData}
        </li>
      </ul>
    </Disclosure>
  );
}

function ActionFields({
  action,
  memories,
  onChange,
}: {
  action: AutomationAction;
  memories: string[] | null;
  onChange: (action: AutomationAction) => void;
}) {
  const t = useMessages(automationEditorMessages);
  const memoryId = useId();
  if (action.kind === "memory_write") {
    return (
      <div className="stack stack--4">
        <Field label={t.memory} controlId={memoryId}>
          {memories && memories.length > 0 ? (
            <select
              id={memoryId}
              className="input"
              value={action.vault}
              onChange={(e) => onChange({ ...action, vault: e.target.value })}
            >
              <option value="">{t.chooseMemory}</option>
              {memories.map((key) => (
                <option key={key} value={key}>
                  {key}
                </option>
              ))}
            </select>
          ) : (
            <input
              id={memoryId}
              className="input"
              placeholder={MEMORY_EXAMPLE}
              value={action.vault}
              onChange={(e) => onChange({ ...action, vault: e.target.value })}
            />
          )}
        </Field>
        <LabeledInput
          label={t.whatItConcerns}
          value={action.what_it_concerns_template}
          onChange={(e) => onChange({ ...action, what_it_concerns_template: e.target.value })}
        />
        <LabeledInput
          label={t.whyKeepIt}
          value={action.why_keep_template}
          onChange={(e) => onChange({ ...action, why_keep_template: e.target.value })}
        />
        <LabeledInput
          label={t.whatToSave}
          value={action.content_template}
          onChange={(e) => onChange({ ...action, content_template: e.target.value })}
        />
        <Placeholders />
      </div>
    );
  }
  if (action.kind === "stash_set") {
    return (
      <div className="stack stack--4">
        <LabeledInput
          label={t.valueName}
          placeholder={VALUE_NAME_EXAMPLE}
          value={action.key_template}
          onChange={(e) => onChange({ ...action, key_template: e.target.value })}
        />
        <LabeledInput
          label={t.value}
          value={action.value_template}
          onChange={(e) => onChange({ ...action, value_template: e.target.value })}
        />
        <Disclosure summary={t.advanced}>
          <LabeledInput
            label={t.scratchpadGroup}
            hint={t.scratchpadGroupHint}
            value={action.namespace}
            onChange={(e) => onChange({ ...action, namespace: e.target.value })}
          />
        </Disclosure>
        <Placeholders />
      </div>
    );
  }
  return (
    <div className="stack stack--4">
      <LabeledInput
        label={t.title}
        value={action.title_template}
        onChange={(e) => onChange({ ...action, title_template: e.target.value })}
      />
      <LabeledInput
        label={t.details}
        optional
        value={action.body_template ?? ""}
        onChange={(e) => onChange({ ...action, body_template: e.target.value })}
      />
      <Placeholders />
    </div>
  );
}

function ConditionEditor({
  condition,
  onChange,
}: {
  condition: ConditionClause[];
  onChange: (condition: ConditionClause[]) => void;
}) {
  const t = useMessages(automationEditorMessages);
  function update(index: number, patch: Partial<ConditionClause>) {
    onChange(condition.map((c, i) => (i === index ? { ...c, ...patch } : c)));
  }
  function remove(index: number) {
    onChange(condition.filter((_, i) => i !== index));
  }
  function add() {
    onChange([...condition, { field: "event", op: "equals", value: "" }]);
  }
  return (
    <div className="stack stack--2">
      <span className="field__label">
        {t.onlyWhen}<span className="field__optional">{t.optional}</span>
      </span>
      {condition.length === 0 ? (
        <p className="t-sm t-muted">{t.everyTime}</p>
      ) : null}
      {condition.map((clause, index) => {
        const isDataField = clause.field.startsWith("data.");
        return (
          <div key={index} className="automations-condition">
            <select
              className="input"
              aria-label={t.whichDetail}
              value={isDataField ? "data" : clause.field}
              onChange={(e) =>
                update(index, { field: e.target.value === "data" ? "data." : e.target.value })
              }
            >
              {CONDITION_FIELDS.map((value) => (
                <option key={value} value={value}>
                  {t.conditionField(value)}
                </option>
              ))}
              <option value="data">{t.detailOfEvent}</option>
            </select>
            {isDataField ? (
              <input
                className="input input--mono"
                aria-label={t.nameOfDetail}
                placeholder="data.severity"
                value={clause.field}
                onChange={(e) => update(index, { field: e.target.value })}
              />
            ) : null}
            <select
              className="input"
              aria-label={t.howToCompare}
              value={clause.op}
              onChange={(e) => update(index, { op: e.target.value as ConditionClause["op"] })}
            >
              {CONDITION_OPS.map((value) => (
                <option key={value} value={value}>
                  {t.conditionOp(value)}
                </option>
              ))}
            </select>
            <input
              className="input"
              aria-label={t.valueToCompare}
              value={clause.value}
              onChange={(e) => update(index, { value: e.target.value })}
            />
            <Button variant="plain" size="sm" onClick={() => remove(index)}>
              {t.remove}
            </Button>
          </div>
        );
      })}
      <div>
        <Button variant="plain" size="sm" onClick={add}>
          {t.addCondition}
        </Button>
      </div>
    </div>
  );
}

/** The New automation dialog. `prefill` is a recipe, or `null` for a blank
 * one; keyed by the caller so each opening starts clean. */
export function AutomationDialog({
  open,
  prefill,
  onClose,
  onCreated,
}: {
  open: boolean;
  prefill: Recipe | null;
  onClose: () => void;
  onCreated: (automation: AutomationInfo) => void;
}) {
  const t = useMessages(automationEditorMessages);
  const whenId = useId();
  const thenId = useId();
  const [name, setName] = useState(prefill?.title ?? "");
  const [triggerEvent, setTriggerEvent] = useState(prefill?.trigger_event ?? TRIGGER_EVENTS[0]!);
  const [condition, setCondition] = useState<ConditionClause[]>(prefill?.condition ?? []);
  const [action, setAction] = useState<AutomationAction>(
    prefill?.action ?? defaultActionFor("notification"),
  );
  const [memories, setMemories] = useState<string[] | null>(null);
  const [error, setError] = useState<string | null>(null);
  const [saving, setSaving] = useState(false);

  useEffect(() => {
    if (!open) return;
    let cancelled = false;
    api
      .listVaults()
      .then((list) => {
        if (!cancelled) setMemories(list.map((v) => v.key));
      })
      .catch(() => {
        if (!cancelled) setMemories(null);
      });
    return () => {
      cancelled = true;
    };
  }, [open]);

  async function submit() {
    setError(null);
    if (!name.trim()) {
      setError(t.nameRequired);
      return;
    }
    setSaving(true);
    try {
      const created = await api.createAutomation({
        name: name.trim(),
        trigger_event: triggerEvent,
        action,
        condition,
      });
      onCreated(created);
    } catch (err) {
      setError(describeApiError(err));
    } finally {
      setSaving(false);
    }
  }

  return (
    <Dialog
      open={open}
      onClose={onClose}
      size="form"
      title={t.newAutomation}
      description={t.dialogDescription}
      footer={
        <>
          <Button onClick={onClose} disabled={saving}>
            {t.cancel}
          </Button>
          <Button variant="primary" onClick={() => void submit()} loading={saving}>
            {saving ? t.creating : t.createAutomation}
          </Button>
        </>
      }
    >
      <LabeledInput label={t.name} value={name} onChange={(e) => setName(e.target.value)} />
      <Field label={t.when} controlId={whenId}>
        <select
          id={whenId}
          className="input"
          value={triggerEvent}
          onChange={(e) => setTriggerEvent(e.target.value)}
        >
          {TRIGGER_EVENTS.map((value) => (
            <option key={value} value={value}>
              {t.trigger(value)}
            </option>
          ))}
        </select>
      </Field>
      <ConditionEditor condition={condition} onChange={setCondition} />
      <Field label={t.then} controlId={thenId}>
        <select
          id={thenId}
          className="input"
          value={action.kind}
          onChange={(e) => setAction(defaultActionFor(e.target.value as AutomationAction["kind"]))}
        >
          {ACTION_KINDS.map((value) => (
            <option key={value} value={value}>
              {t.actionKind(value)}
            </option>
          ))}
        </select>
      </Field>
      <ActionFields action={action} memories={memories} onChange={setAction} />
      {error ? (
        <p className="field__error" role="alert">
          {error}
        </p>
      ) : null}
    </Dialog>
  );
}

const DELIVERY_TONE: Record<string, "ok" | "error" | "info" | "neutral"> = {
  delivered: "ok",
  dead: "error",
  pending: "info",
};

function DeliveryLog({ automationId }: { automationId: string }) {
  const t = useMessages(automationEditorMessages);
  const locale = useLocale();
  const [entries, setEntries] = useState<DeliveryLogEntry[] | null>(null);
  const [error, setError] = useState<string | null>(null);

  useEffect(() => {
    let cancelled = false;
    api
      .automationDeliveries(automationId)
      .then((list) => {
        if (!cancelled) setEntries(list);
      })
      .catch((err: unknown) => {
        if (!cancelled) setError(describeApiError(err));
      });
    return () => {
      cancelled = true;
    };
  }, [automationId]);

  if (error) return <p className="t-sm t-muted">{t.historyError(error)}</p>;
  if (entries === null) return <p className="t-sm t-muted">{t.historyLoading}</p>;
  if (entries.length === 0) return <p className="t-sm t-muted">{t.notRunYet}</p>;
  return (
    <ul className="automations-log">
      {entries.map((entry) => (
        <li key={entry.id}>
          <span title={exactTime(entry.created_at, locale)}>
            {timeAgo(entry.created_at, undefined, locale)}
            {entry.test ? t.testSuffix : ""}
          </span>
          <StatusPill tone={DELIVERY_TONE[entry.status] ?? "neutral"}>
            {t.deliveryWord(entry.status)}
          </StatusPill>
        </li>
      ))}
    </ul>
  );
}

function AutomationRow({ automation, onChanged }: { automation: AutomationInfo; onChanged: () => void }) {
  const toast = useToast();
  const t = useMessages(automationEditorMessages);
  const labelId = useId();
  const [testResult, setTestResult] = useState<DeliveryLogEntry | null>(null);
  const [testing, setTesting] = useState(false);
  const [showLog, setShowLog] = useState(false);
  const [confirmDelete, setConfirmDelete] = useState(false);
  const [deleting, setDeleting] = useState(false);

  // Issue 376: a refusal (a sign-in cookie rotated by another tab, …) is
  // shown, never swallowed.
  async function toggle(enabled: boolean) {
    try {
      await api.setAutomationEnabled(automation.id, enabled);
    } catch (err) {
      toast.show(describeApiError(err));
      return;
    }
    onChanged();
  }

  async function remove() {
    setDeleting(true);
    try {
      await api.deleteAutomation(automation.id);
    } catch (err) {
      toast.show(describeApiError(err));
      setDeleting(false);
      return;
    }
    setConfirmDelete(false);
    onChanged();
  }

  async function testFire() {
    setTesting(true);
    try {
      setTestResult(await api.testFireAutomation(automation.id, {}));
    } catch (err) {
      toast.show(describeApiError(err));
    } finally {
      setTesting(false);
    }
  }

  return (
    <div className="automations-row">
      <div className="automations-row__head">
        <div className="automations-row__main">
          <span className="listrow__title" id={labelId}>
            {automation.name}
          </span>
          <span className="listrow__desc">
            {t.rowSummary(
              lowerFirst(t.trigger(automation.trigger_event)),
              lowerFirst(t.actionKind(automation.action.kind)),
              automation.condition.length > 0,
            )}
          </span>
        </div>
        <div className="automations-row__actions">
          <span className="t-sm t-muted" aria-hidden="true">
            {automation.enabled ? t.on : t.off}
          </span>
          <Switch checked={automation.enabled} onChange={(on) => void toggle(on)} labelledBy={labelId} />
        </div>
      </div>
      <div className="automations-row__tools">
        <Button size="sm" onClick={() => void testFire()} loading={testing}>
          {t.testIt}
        </Button>
        <Button
          size="sm"
          variant="plain"
          onClick={() => setShowLog((v) => !v)}
          aria-expanded={showLog}
        >
          {showLog ? t.hideHistory : t.history}
        </Button>
        <Button size="sm" variant="destructive" onClick={() => setConfirmDelete(true)}>
          {t.delete}
        </Button>
      </div>
      {testResult ? (
        <p className="t-sm" role="status">
          {t.testRun}{" "}
          <StatusPill tone={DELIVERY_TONE[testResult.status] ?? "neutral"}>
            {t.deliveryWord(testResult.status)}
          </StatusPill>
          {testResult.last_error ? ` ${testResult.last_error}` : ""}
        </p>
      ) : null}
      {showLog ? <DeliveryLog automationId={automation.id} /> : null}
      <ConfirmDialog
        open={confirmDelete}
        onCancel={() => setConfirmDelete(false)}
        onConfirm={() => void remove()}
        title={t.deleteTitle(automation.name)}
        confirmLabel={t.deleteConfirm}
        destructive
        busy={deleting}
      >
        <p>{t.deleteBody}</p>
      </ConfirmDialog>
    </div>
  );
}

/** The list of automations; on an empty list, the recipes to start from. */
export function AutomationList({
  automations,
  onChanged,
  onUseRecipe,
}: {
  automations: AutomationInfo[];
  onChanged: () => void;
  onUseRecipe: (recipe: Recipe) => void;
}) {
  const t = useMessages(automationEditorMessages);
  if (automations.length === 0) {
    return (
      <div className="stack">
        <EmptyState mark={<AutomationsIcon className="icon icon--xl" />} title={t.emptyTitle}>
          {t.emptyBody}
        </EmptyState>
        <div className="card">
          {recipesFor(t).map((recipe) => (
            <ListRow
              key={recipe.id}
              onClick={() => onUseRecipe(recipe)}
              title={recipe.title}
              description={recipe.description}
              chevron
            />
          ))}
        </div>
      </div>
    );
  }
  return (
    <div className="card">
      {automations.map((automation) => (
        <AutomationRow key={automation.id} automation={automation} onChanged={onChanged} />
      ))}
    </div>
  );
}
