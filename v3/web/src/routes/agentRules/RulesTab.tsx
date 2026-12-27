/**
 * Agent rules › Rules (SPEC-710 "Dashboard"): the rules grouped by the four
 * levels of precedence, filtered by app and project; switching a rule on and
 * off, its history, removing it; the editor and the import from pasted text;
 * a preview of the briefing with its length against the limit; the
 * settings (the limit, and the rules in the server instructions).
 */
import { useId, useRef, useState } from "react";

import {
  Button,
  Card,
  CardHeader,
  ConfirmDialog,
  Dialog,
  Disclosure,
  EmptyState,
  Field,
  IconButton,
  InlineEmpty,
  LabeledInput,
  Segmented,
  StatusPill,
  Switch,
  SwitchRow,
  useToast,
  type StatusTone,
} from "../../components";
import type { AgentRuleKind, AgentRuleRow } from "../../lib/api/client";
import { api } from "../../lib/api/client";
import { shortDate } from "../../lib/format";
import { useLocale, useMessages } from "../../lib/i18n";
import { EditIcon, ReviewIcon, TrashIcon } from "../../shell/icons";
import { agentRulesMessages } from "./AgentRules.messages";
import {
  type Failure,
  firstApp,
  levelOf,
  namedApps,
  ruleInput,
  ruleLevel,
  useAgentRules,
  useAppName,
  useFailure,
  usePreview,
  useProjectName,
} from "./context";
import { rulesTabMessages } from "./RulesTab.messages";
import {
  AppChecks,
  FailureNote,
  HistoryDialog,
  PreviewPickers,
  ProjectSelect,
  SelectField,
} from "./shared";

const LEVELS = [1, 2, 3, 4] as const;

/** Project filter: every project, none, or one. */
const ANY = "";
const NO_PROJECT = "-";

function byOrder(a: AgentRuleRow, b: AgentRuleRow): number {
  return a.order - b.order;
}

/** A rule's text cut to one line, for a list of rules it replaces. */
function excerpt(text: string): string {
  const line = text.split("\n")[0] ?? "";
  return line.length > 80 ? `${line.slice(0, 79)}…` : line;
}

// ------------------------------------------------------------------ row

function RuleRow({
  rule,
  onHistory,
  onRemove,
}: {
  rule: AgentRuleRow;
  onHistory: () => void;
  onRemove: () => void;
}) {
  const t = useMessages(rulesTabMessages);
  const shared = useMessages(agentRulesMessages);
  const locale = useLocale();
  const toast = useToast();
  const toFailure = useFailure();
  const { doc, refresh, openRule } = useAgentRules();
  const appName = useAppName();
  const projectName = useProjectName();
  const labelId = useId();
  const [busy, setBusy] = useState(false);

  async function toggle(enabled: boolean) {
    setBusy(true);
    try {
      await api.updateAgentRule(rule.id, { ...ruleInput(rule, doc.rules), enabled });
      await refresh();
    } catch (err) {
      const failure = toFailure(err);
      if (!failure.signIn) toast.show(failure.text);
    } finally {
      setBusy(false);
    }
  }

  const replaced = rule.overrides
    .map((id) => doc.rules.find((r) => r.id === id && !r.removed))
    .filter((r): r is AgentRuleRow => r !== undefined);
  const scope = [
    rule.project ? t.scopeProject(projectName(rule.project)) : null,
    rule.apps.length > 0 ? t.scopeApps(rule.apps.map(appName).join(", ")) : null,
  ].filter(Boolean);

  return (
    <div className="agentrules-row" data-testid={`rule-${rule.id}`}>
      <div className="agentrules-row__head">
        <div className="agentrules-row__main">
          <span className="listrow__title agentrules-text" id={labelId}>
            {rule.text}
          </span>
          {rule.kind === "situational" && rule.when ? (
            <span className="listrow__desc">{t.situational(rule.when, rule.recall)}</span>
          ) : null}
          {scope.length > 0 ? <span className="listrow__desc">{scope.join(" · ")}</span> : null}
          {replaced.length > 0 ? (
            <span className="listrow__desc">
              {t.replaces(replaced.map((r) => `“${excerpt(r.text)}”`).join(", "))}
            </span>
          ) : null}
          {rule.reason ? <span className="listrow__meta">{t.why(rule.reason)}</span> : null}
          {rule.review_by && !rule.review_due ? (
            <span className="listrow__meta">{t.reviewBy(shortDate(rule.review_by, locale))}</span>
          ) : null}
        </div>
        <div className="agentrules-row__actions">
          {rule.review_due ? <StatusPill tone="warn">{t.dueForReview}</StatusPill> : null}
          <span className="t-sm t-muted" aria-hidden="true">
            {rule.enabled ? t.ruleOn : t.ruleOff}
          </span>
          <Switch
            checked={rule.enabled}
            disabled={busy}
            onChange={(on) => void toggle(on)}
            labelledBy={labelId}
          />
        </div>
      </div>
      <div className="agentrules-row__tools">
        <Button size="sm" onClick={onHistory}>
          {shared.history}
        </Button>
        <IconButton title={shared.edit} onClick={() => openRule(rule)}>
          <EditIcon className="icon" />
        </IconButton>
        <IconButton title={t.remove} className="iconbtn--danger" onClick={onRemove}>
          <TrashIcon className="icon" />
        </IconButton>
      </div>
    </div>
  );
}

// ------------------------------------------------------------- the list

export function RulesTab({ onImport }: { onImport: () => void }) {
  const t = useMessages(rulesTabMessages);
  const shared = useMessages(agentRulesMessages);
  const toast = useToast();
  const toFailure = useFailure();
  const { doc, refresh } = useAgentRules();
  const appName = useAppName();
  const [appFilter, setAppFilter] = useState(ANY);
  const [projectFilter, setProjectFilter] = useState(ANY);
  const [history, setHistory] = useState<AgentRuleRow | null>(null);
  const [removing, setRemoving] = useState<AgentRuleRow | null>(null);
  const [removeBusy, setRemoveBusy] = useState(false);
  const [removeFailure, setRemoveFailure] = useState<Failure | null>(null);

  const live = doc.rules.filter((rule) => !rule.removed);
  const removed = doc.rules.filter((rule) => rule.removed);
  const filtering = appFilter !== ANY || projectFilter !== ANY;
  const shown = live.filter(
    (rule) =>
      (appFilter === ANY || rule.apps.length === 0 || rule.apps.includes(appFilter)) &&
      (projectFilter === ANY ||
        (projectFilter === NO_PROJECT
          ? rule.project === null
          : rule.project === null || rule.project === projectFilter)),
  );

  async function remove(rule: AgentRuleRow) {
    setRemoveBusy(true);
    setRemoveFailure(null);
    try {
      await api.removeAgentRule(rule.id);
      toast.show(t.removed);
      setRemoving(null);
      await refresh();
    } catch (err) {
      setRemoveFailure(toFailure(err));
    } finally {
      setRemoveBusy(false);
    }
  }

  return (
    <div className="stack stack--4">
      <div className="row row--between row--wrap">
        <p className="t-muted">{t.intro}</p>
        <Button onClick={onImport}>{t.importText}</Button>
      </div>

      {live.length === 0 ? (
        <EmptyState
          mark={<ReviewIcon className="icon icon--xl" />}
          title={t.emptyTitle}
          actions={<Button onClick={onImport}>{t.importText}</Button>}
        >
          {t.emptyBody}
        </EmptyState>
      ) : (
        <>
          <div className="agentrules-pickers">
            <SelectField<string>
              label={t.filterApp}
              value={appFilter}
              onChange={setAppFilter}
              options={[
                { value: ANY, label: t.filterAnyApp },
                ...doc.apps.map((app) => ({ value: app.id, label: appName(app.id) })),
              ]}
            />
            <SelectField<string>
              label={t.filterProject}
              value={projectFilter}
              onChange={setProjectFilter}
              options={[
                { value: ANY, label: t.filterAnyProject },
                { value: NO_PROJECT, label: t.filterNoProject },
                ...doc.projects.map((project) => ({ value: project.id, label: project.name })),
              ]}
            />
          </div>
          {LEVELS.map((level) => {
            const rules = shown.filter((rule) => ruleLevel(rule) === level).sort(byOrder);
            return (
              <section key={level} aria-labelledby={`agentrules-level-${level}`}>
                <Card>
                  <CardHeader
                    titleId={`agentrules-level-${level}`}
                    title={shared.levelTitles[level - 1]}
                    description={shared.levelHints[level - 1]}
                  />
                  {rules.length === 0 ? (
                    <div className="card__body">
                      <InlineEmpty>{filtering ? t.levelFiltered : t.levelEmpty}</InlineEmpty>
                    </div>
                  ) : (
                    rules.map((rule) => (
                      <RuleRow
                        key={rule.id}
                        rule={rule}
                        onHistory={() => setHistory(rule)}
                        onRemove={() => {
                          setRemoveFailure(null);
                          setRemoving(rule);
                        }}
                      />
                    ))
                  )}
                </Card>
              </section>
            );
          })}
        </>
      )}

      {removed.length > 0 ? (
        <Disclosure summary={t.removedTitle(removed.length)}>
          <div className="card">
            {removed.map((rule) => (
              <div key={rule.id} className="agentrules-row">
                <div className="agentrules-row__head">
                  <span className="agentrules-row__main agentrules-text t-muted">{rule.text}</span>
                  <Button size="sm" onClick={() => setHistory(rule)}>
                    {shared.history}
                  </Button>
                </div>
              </div>
            ))}
          </div>
        </Disclosure>
      ) : null}

      <PreviewCard />
      <SettingsCard />

      {history ? (
        <HistoryDialog
          load={() => api.agentRuleHistory(history.id)}
          restore={(version) => api.restoreAgentRule(history.id, version)}
          currentVersion={history.version}
          snapshotText={(version) => String(version.snapshot.text ?? "")}
          onClose={() => setHistory(null)}
        />
      ) : null}
      <ConfirmDialog
        open={removing !== null}
        onCancel={() => setRemoving(null)}
        onConfirm={() => removing && void remove(removing)}
        title={t.removeTitle}
        confirmLabel={t.removeConfirm}
        destructive
        busy={removeBusy}
      >
        <p className="agentrules-text t-strong">{removing?.text}</p>
        <p>{t.removeBody}</p>
        <FailureNote failure={removeFailure} />
      </ConfirmDialog>
    </div>
  );
}

// --------------------------------------------------------------- editor

interface RuleForm {
  text: string;
  kind: AgentRuleKind;
  when: string;
  recall: string;
  project: string;
  apps: string[];
  overrides: string[];
  reason: string;
  reviewBy: string;
  enabled: boolean;
}

function formOf(rule: AgentRuleRow | null): RuleForm {
  return {
    text: rule?.text ?? "",
    kind: rule?.kind ?? "always",
    when: rule?.when ?? "",
    recall: rule?.recall ?? "",
    project: rule?.project ?? "",
    apps: rule?.apps ?? [],
    overrides: rule?.overrides ?? [],
    reason: rule?.reason ?? "",
    reviewBy: rule?.review_by ?? "",
    enabled: rule?.enabled ?? true,
  };
}

/** Add or change one rule. */
export function RuleDialog({
  rule,
  onClose,
}: {
  rule: AgentRuleRow | null;
  onClose: () => void;
}) {
  const t = useMessages(rulesTabMessages);
  const shared = useMessages(agentRulesMessages);
  const toast = useToast();
  const toFailure = useFailure();
  const { doc, refresh } = useAgentRules();
  const textId = useId();
  const reasonId = useId();
  const [form, setForm] = useState<RuleForm>(() => formOf(rule));
  const [errors, setErrors] = useState<{ text?: string; when?: string }>({});
  const [failure, setFailure] = useState<Failure | null>(null);
  const [saving, setSaving] = useState(false);

  const set = (patch: Partial<RuleForm>) => setForm((prev) => ({ ...prev, ...patch }));
  const project = form.project || null;
  const level = levelOf(form.apps, project);
  // Only rules of a less specific level, and of no project or this one.
  const candidates = doc.rules
    .filter(
      (other) =>
        !other.removed &&
        other.id !== rule?.id &&
        ruleLevel(other) < level &&
        (other.project === null || other.project === project),
    )
    .sort((a, b) => ruleLevel(a) - ruleLevel(b) || a.order - b.order);
  const eligible = new Set(candidates.map((other) => other.id));

  async function save() {
    const found: { text?: string; when?: string } = {};
    if (!form.text.trim()) found.text = t.textRequired;
    if (form.kind === "situational" && !form.when.trim()) found.when = t.whenRequired;
    setErrors(found);
    setFailure(null);
    if (found.text || found.when) return;
    const situational = form.kind === "situational";
    const body = {
      text: form.text.trim(),
      kind: form.kind,
      when: situational ? form.when.trim() : null,
      recall: situational && form.recall.trim() ? form.recall.trim() : null,
      project,
      apps: form.apps,
      overrides: form.overrides.filter((id) => eligible.has(id)),
      reason: form.reason.trim(),
      review_by: form.reviewBy || null,
      enabled: form.enabled,
    };
    setSaving(true);
    try {
      if (rule) await api.updateAgentRule(rule.id, body);
      else await api.createAgentRule(body);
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
      title={rule ? t.dialogEdit : t.dialogNew}
      description={t.dialogDescription}
      footer={
        <>
          <Button onClick={onClose} disabled={saving}>
            {shared.cancel}
          </Button>
          <Button variant="primary" onClick={() => void save()} loading={saving}>
            {saving ? shared.saving : rule ? t.saveEdit : t.saveNew}
          </Button>
        </>
      }
    >
      <Field label={t.text} hint={t.textHint} error={errors.text} controlId={textId}>
        <textarea
          id={textId}
          className={errors.text ? "input input--error" : "input"}
          rows={3}
          aria-invalid={errors.text ? "true" : undefined}
          value={form.text}
          onChange={(event) => set({ text: event.target.value })}
        />
      </Field>
      <Field label={t.kind} hint={form.kind === "always" ? t.kindAlwaysHint : t.kindSituationalHint}>
        <Segmented<AgentRuleKind>
          ariaLabel={t.kind}
          value={form.kind}
          onChange={(kind) => set({ kind })}
          options={[
            { value: "always", label: t.kindAlways },
            { value: "situational", label: t.kindSituational },
          ]}
        />
      </Field>
      {form.kind === "situational" ? (
        <>
          <LabeledInput
            label={t.when}
            hint={t.whenHint}
            error={errors.when}
            invalid={Boolean(errors.when)}
            value={form.when}
            onChange={(event) => set({ when: event.target.value })}
          />
          <LabeledInput
            label={t.recall}
            hint={t.recallHint}
            optional
            value={form.recall}
            onChange={(event) => set({ recall: event.target.value })}
          />
        </>
      ) : null}
      <ProjectSelect value={form.project} onChange={(value) => set({ project: value })} />
      <AppChecks
        label={shared.apps}
        hint={t.appsHint}
        apps={namedApps(doc)}
        value={form.apps}
        onChange={(apps) => set({ apps })}
      />
      <Field
        label={t.overrides}
        optional
        hint={candidates.length === 0 ? t.overridesNone : t.overridesHint}
      >
        {candidates.length === 0 ? null : (
          <div className="agentrules-checks" role="group" aria-label={t.overrides}>
            {candidates.map((other) => (
              <label key={other.id} className="checkrow">
                <input
                  type="checkbox"
                  checked={form.overrides.includes(other.id)}
                  onChange={(event) =>
                    set({
                      overrides: event.target.checked
                        ? [...form.overrides, other.id]
                        : form.overrides.filter((id) => id !== other.id),
                    })
                  }
                />
                <span className="stack stack--1">
                  <span className="t-sm agentrules-text">{other.text}</span>
                  <span className="t-meta">{shared.levelTitles[ruleLevel(other) - 1]}</span>
                </span>
              </label>
            ))}
          </div>
        )}
      </Field>
      <Field label={t.reason} hint={t.reasonHint} optional controlId={reasonId}>
        <textarea
          id={reasonId}
          className="input"
          rows={2}
          value={form.reason}
          onChange={(event) => set({ reason: event.target.value })}
        />
      </Field>
      <LabeledInput
        label={t.reviewDate}
        hint={t.reviewHint}
        optional
        type="date"
        className="input--short"
        value={form.reviewBy}
        onChange={(event) => set({ reviewBy: event.target.value })}
      />
      <SwitchRow
        label={t.enabled}
        consequence={t.enabledHint}
        checked={form.enabled}
        onChange={(enabled) => set({ enabled })}
      />
      <FailureNote failure={failure} />
    </Dialog>
  );
}

// --------------------------------------------------------------- import

/** What an import is made from: the text, its project and its apps. */
type ImportAsk = { text: string; project: string; apps: string[] };

/** Paste a list, see the rules palaia finds in it, then add them all. */
export function ImportDialog({ onClose }: { onClose: () => void }) {
  const t = useMessages(rulesTabMessages);
  const shared = useMessages(agentRulesMessages);
  const toast = useToast();
  const toFailure = useFailure();
  const { doc, refresh } = useAgentRules();
  const textId = useId();
  const [text, setText] = useState("");
  const [project, setProject] = useState("");
  const [apps, setApps] = useState<string[]>([]);
  // The preview on screen and exactly what it was made from: confirming
  // imports that, never what the fields hold by then.
  const [shown, setShown] = useState<{ ask: ImportAsk; rules: string[] } | null>(null);
  const found = shown?.rules ?? null;
  const [error, setError] = useState<string | null>(null);
  const [failure, setFailure] = useState<Failure | null>(null);
  const [busy, setBusy] = useState(false);
  // Counts the changes, so a preview that arrives after one is dropped.
  const edits = useRef(0);

  // Any change to what would be imported asks for a new preview.
  const change = (apply: () => void) => {
    apply();
    edits.current += 1;
    setShown(null);
  };

  async function run(apply: boolean) {
    setError(null);
    setFailure(null);
    const ask: ImportAsk | null = apply ? (shown?.ask ?? null) : { text, project, apps };
    if (!ask) return;
    if (!ask.text.trim()) {
      setError(t.importRequired);
      return;
    }
    const asked = edits.current;
    setBusy(true);
    try {
      const result = await api.importAgentRules({
        text: ask.text,
        kind: "always",
        project: ask.project || null,
        apps: ask.apps,
        apply,
      });
      if (apply) {
        toast.show(t.importDone(result.rule_ids.length));
        await refresh();
        onClose();
      } else if (asked === edits.current) {
        setShown({ ask, rules: result.rules });
      }
    } catch (err) {
      if (apply || asked === edits.current) setFailure(toFailure(err));
    } finally {
      setBusy(false);
    }
  }

  return (
    <Dialog
      open
      onClose={onClose}
      size="form"
      title={t.importTitle}
      description={t.importDescription}
      footer={
        <>
          <Button onClick={onClose} disabled={busy}>
            {shared.cancel}
          </Button>
          {found === null ? (
            <Button variant="primary" onClick={() => void run(false)} loading={busy}>
              {t.importPreview}
            </Button>
          ) : (
            <Button variant="primary" onClick={() => void run(true)} loading={busy}>
              {t.importApply(found.length)}
            </Button>
          )}
        </>
      }
    >
      <Field label={t.importLabel} error={error} controlId={textId}>
        <textarea
          id={textId}
          className="input input--mono agentrules-textarea"
          rows={8}
          value={text}
          onChange={(event) => change(() => setText(event.target.value))}
        />
      </Field>
      <ProjectSelect value={project} onChange={(value) => change(() => setProject(value))} />
      <AppChecks
        label={shared.apps}
        hint={t.appsHint}
        apps={namedApps(doc)}
        value={apps}
        onChange={(value) => change(() => setApps(value))}
      />
      {found !== null ? (
        <div className="stack stack--2" role="status">
          <p className="t-strong">{t.importFound(found.length)}</p>
          <ol className="agentrules-found">
            {found.map((item, index) => (
              <li key={index} className="agentrules-text t-sm">
                {item}
              </li>
            ))}
          </ol>
        </div>
      ) : null}
      <FailureNote failure={failure} />
    </Dialog>
  );
}

// -------------------------------------------------------------- preview

function meterTone(chars: number, budget: number): StatusTone {
  if (chars > budget) return "error";
  if (chars >= budget * 0.9) return "warn";
  return "ok";
}

function PreviewCard() {
  const t = useMessages(rulesTabMessages);
  const { doc } = useAgentRules();
  const shared = useMessages(agentRulesMessages);
  const [app, setApp] = useState(() => firstApp(doc));
  const [project, setProject] = useState("");
  const preview = usePreview(app, project, doc.revision);
  const data = preview.data;
  const tone = data ? meterTone(data.chars, data.budget) : "neutral";

  return (
    <Card>
      <CardHeader title={t.previewTitle} description={t.previewDescription} />
      <div className="card__body stack stack--3">
        <PreviewPickers app={app} project={project} onApp={setApp} onProject={setProject} />
        {preview.error ? (
          <p className="field__error" role="alert">
            {shared.previewError} {preview.error}
          </p>
        ) : data ? (
          <>
            <p className="row row--wrap" data-testid="agentrules-meter">
              <StatusPill tone={tone}>
                {tone === "error" ? t.meterOver : tone === "warn" ? t.meterNear : t.meterOk}
              </StatusPill>
              <span className="t-sm t-num">{t.meter(data.chars, data.budget)}</span>
            </p>
            {data.left_out.length > 0 ? (
              <p className="t-sm">{t.leftOut(data.left_out.length)}</p>
            ) : null}
            {data.briefing ? (
              <div className="snippet snippet--block agentrules-block">
                <code>{data.briefing}</code>
              </div>
            ) : (
              <InlineEmpty>{t.previewEmpty}</InlineEmpty>
            )}
          </>
        ) : null}
      </div>
    </Card>
  );
}

// ------------------------------------------------------------- settings

function SettingsCard() {
  const t = useMessages(rulesTabMessages);
  const shared = useMessages(agentRulesMessages);
  const toast = useToast();
  const toFailure = useFailure();
  const { doc, refresh } = useAgentRules();
  const appName = useAppName();
  const projectName = useProjectName();
  const { briefing_min: min, briefing_max: max } = doc.limits;
  const [limit, setLimit] = useState(String(doc.settings.briefing_max_chars));
  const [limitError, setLimitError] = useState<string | null>(null);
  const [failure, setFailure] = useState<Failure | null>(null);
  const [busy, setBusy] = useState(false);
  const longest = doc.longest_briefing;

  async function put(body: { briefing_max_chars?: number; instructions_digest?: boolean }) {
    setBusy(true);
    setFailure(null);
    try {
      await api.setAgentRulesSettings(body);
      toast.show(body.briefing_max_chars !== undefined ? t.limitSaved : shared.saved);
      await refresh();
    } catch (err) {
      setFailure(toFailure(err));
    } finally {
      setBusy(false);
    }
  }

  function saveLimit() {
    const value = Number(limit.trim());
    if (!/^\d+$/.test(limit.trim()) || value < min || value > max) {
      setLimitError(t.limitInvalid(min, max));
      return;
    }
    setLimitError(null);
    void put({ briefing_max_chars: value });
  }

  return (
    <Card>
      <CardHeader title={t.settingsTitle} />
      <div className="card__body stack stack--3">
        <div className="agentrules-limit">
          <LabeledInput
            label={t.limitLabel}
            hint={t.limitHint(min, max)}
            error={limitError}
            invalid={Boolean(limitError)}
            type="number"
            inputMode="numeric"
            min={min}
            max={max}
            className="input--short"
            value={limit}
            onChange={(event) => setLimit(event.target.value)}
          />
          <Button
            onClick={saveLimit}
            disabled={busy || limit === String(doc.settings.briefing_max_chars)}
          >
            {t.limitSave}
          </Button>
        </div>
        {longest.chars > 0 ? (
          <p className="t-sm t-muted">
            {t.longest(
              longest.chars,
              appName(longest.app),
              longest.project ? projectName(longest.project) : null,
            )}
          </p>
        ) : null}
        <SwitchRow
          label={t.digest}
          consequence={t.digestHint}
          checked={doc.settings.instructions_digest}
          onChange={(on) => void put({ instructions_digest: on })}
        />
        <FailureNote failure={failure} />
      </div>
    </Card>
  );
}
