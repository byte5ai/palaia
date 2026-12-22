/**
 * The components the tabs of Agent rules (SPEC-710) share: the note for a
 * refused write, the app and project pickers, the version history with
 * restore, the agent text editor and the preview pickers. Their state and
 * helpers are in `context.ts`.
 */
import { useEffect, useId, useState, type ReactNode } from "react";

import { Button, Dialog, Field, InlineEmpty, LoadingState, SignInRequired, useToast } from "../../components";
import type { AgentRulesApp, AgentRulesVersion, AgentText } from "../../lib/api/client";
import { api } from "../../lib/api/client";
import { describeApiError } from "../../lib/errors";
import { exactTime, shortDateTime } from "../../lib/format";
import { useLocale, useMessages } from "../../lib/i18n";
import { agentRulesMessages } from "./AgentRules.messages";
import { authorName, type Failure, useAgentRules, useAppName, useFailure } from "./context";

export function FailureNote({ failure }: { failure: Failure | null }) {
  const t = useMessages(agentRulesMessages);
  if (failure === null) return null;
  if (failure.signIn) {
    return (
      <SignInRequired
        testId="agent-rules-need-sign-in-here"
        title={t.needsSignInTitle}
        reason={t.needsSignInReason}
      />
    );
  }
  return (
    <p className="field__error" role="alert">
      {failure.text}
    </p>
  );
}

// -------------------------------------------------------------- pickers

export function SelectField<V extends string>({
  label,
  hint,
  value,
  options,
  onChange,
  disabled,
}: {
  label: string;
  hint?: ReactNode;
  value: V;
  options: { value: V; label: string }[];
  onChange: (value: V) => void;
  disabled?: boolean;
}) {
  const id = useId();
  return (
    <Field label={label} hint={hint} controlId={id}>
      <select
        id={id}
        className="input"
        value={value}
        disabled={disabled}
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

/** A group of checkboxes, one per app. */
export function AppChecks({
  label,
  hint,
  error,
  apps,
  value,
  onChange,
}: {
  label: string;
  hint?: ReactNode;
  error?: ReactNode;
  apps: AgentRulesApp[];
  value: readonly string[];
  onChange: (apps: string[]) => void;
}) {
  const labelId = useId();
  const appName = useAppName();
  return (
    <div className="field">
      <span className="field__label" id={labelId}>
        {label}
      </span>
      <div className="agentrules-checks" role="group" aria-labelledby={labelId}>
        {apps.map((app) => (
          <label key={app.id} className="checkrow">
            <input
              type="checkbox"
              checked={value.includes(app.id)}
              onChange={(event) =>
                onChange(
                  event.target.checked
                    ? apps.map((a) => a.id).filter((id) => id === app.id || value.includes(id))
                    : value.filter((id) => id !== app.id),
                )
              }
            />
            <span className="t-sm">{appName(app.id)}</span>
          </label>
        ))}
      </div>
      {error ? (
        <span className="field__error">{error}</span>
      ) : hint ? (
        <span className="field__hint">{hint}</span>
      ) : null}
    </div>
  );
}

/** "No project (everywhere)" and every project. */
export function ProjectSelect({
  value,
  onChange,
  label,
  hint,
}: {
  value: string;
  onChange: (project: string) => void;
  label?: string;
  hint?: ReactNode;
}) {
  const t = useMessages(agentRulesMessages);
  const { doc } = useAgentRules();
  return (
    <SelectField<string>
      label={label ?? t.project}
      hint={hint}
      value={value}
      onChange={onChange}
      options={[
        { value: "", label: t.noProjectOption },
        ...doc.projects.map((project) => ({ value: project.id, label: project.name })),
      ]}
    />
  );
}

// ------------------------------------------------------------- history

/** The earlier versions of a rule or an agent text, newest first, each with
 * Restore (which saves it as a new version). */
export function HistoryDialog({
  load,
  restore,
  currentVersion,
  snapshotText,
  onClose,
}: {
  load: () => Promise<AgentRulesVersion[]>;
  restore: (version: number) => Promise<unknown>;
  currentVersion: number;
  snapshotText: (version: AgentRulesVersion) => string;
  onClose: () => void;
}) {
  const t = useMessages(agentRulesMessages);
  const locale = useLocale();
  const toast = useToast();
  const toFailure = useFailure();
  const { refresh } = useAgentRules();
  const [versions, setVersions] = useState<AgentRulesVersion[] | null>(null);
  const [loadError, setLoadError] = useState<string | null>(null);
  const [busy, setBusy] = useState<number | null>(null);
  const [failure, setFailure] = useState<Failure | null>(null);

  useEffect(() => {
    let cancelled = false;
    load()
      .then((list) => !cancelled && setVersions(list))
      .catch((err: unknown) => !cancelled && setLoadError(describeApiError(err, locale)));
    return () => {
      cancelled = true;
    };
    // `load` is a fresh closure per render; the dialog loads once per opening.
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, []);

  async function bringBack(version: number) {
    setBusy(version);
    setFailure(null);
    try {
      await restore(version);
      toast.show(t.restored(version));
      await refresh();
      onClose();
    } catch (err) {
      setFailure(toFailure(err));
    } finally {
      setBusy(null);
    }
  }

  return (
    <Dialog
      open
      onClose={onClose}
      size="side"
      title={t.historyTitle}
      description={t.historyIntro}
      footer={<Button onClick={onClose}>{t.close}</Button>}
    >
      <FailureNote failure={failure} />
      {loadError ? (
        <p className="field__error" role="alert">
          {t.historyError} {loadError}
        </p>
      ) : versions === null ? (
        <LoadingState label={t.historyLoading} />
      ) : versions.length === 0 ? (
        <InlineEmpty>{t.historyEmpty}</InlineEmpty>
      ) : (
        <ol className="agentrules-history">
          {versions.map((version) => {
            const text = snapshotText(version);
            return (
              <li key={version.version} className="agentrules-history__item">
                <div className="row row--between row--wrap">
                  <span className="t-strong">
                    {t.versionLine(version.version)} · {t.change(version.change, version.restored_from)}
                  </span>
                  {version.version === currentVersion ? (
                    <span className="t-sm t-muted">{t.current}</span>
                  ) : (
                    <Button
                      size="sm"
                      aria-label={t.restoreLabel(version.version)}
                      loading={busy === version.version}
                      disabled={busy !== null && busy !== version.version}
                      onClick={() => void bringBack(version.version)}
                    >
                      {t.restore}
                    </Button>
                  )}
                </div>
                <span className="t-meta" title={exactTime(version.at, locale)}>
                  {authorName(version.by, t)} · {shortDateTime(version.at, undefined, locale)}
                </span>
                <p className="agentrules-text t-sm">{text || t.snapshotEmpty}</p>
              </li>
            );
          })}
        </ol>
      )}
    </Dialog>
  );
}

// ---------------------------------------------------------- agent text

/** An agent text (global or a project's): edit, save as a new version,
 * see and restore earlier ones. Key it by the text's version so a save or
 * a restore elsewhere starts it fresh. */
export function AgentTextEditor({
  text,
  historyKey,
  label,
  save,
}: {
  text: AgentText;
  /** `global` or `project:<id>`. */
  historyKey: string;
  label: string;
  save: (body: string) => Promise<unknown>;
}) {
  const t = useMessages(agentRulesMessages);
  const locale = useLocale();
  const toast = useToast();
  const toFailure = useFailure();
  const { refresh } = useAgentRules();
  const id = useId();
  const [body, setBody] = useState(text.body);
  const [saving, setSaving] = useState(false);
  const [failure, setFailure] = useState<Failure | null>(null);
  const [history, setHistory] = useState(false);
  const dirty = body !== text.body;

  async function submit() {
    setSaving(true);
    setFailure(null);
    try {
      await save(body);
      toast.show(t.agentTextSaved);
      await refresh();
    } catch (err) {
      setFailure(toFailure(err));
    } finally {
      setSaving(false);
    }
  }

  return (
    <div className="stack stack--3">
      <Field label={label} hint={t.agentTextHint} controlId={id}>
        <textarea
          id={id}
          className="input input--mono agentrules-textarea"
          rows={8}
          value={body}
          // Until the save and the refresh after it are done: the new version
          // starts this editor afresh, so anything typed now would be lost.
          readOnly={saving}
          aria-busy={saving}
          onChange={(event) => {
            if (!saving) setBody(event.target.value);
          }}
        />
      </Field>
      <p className="t-meta">
        {dirty
          ? t.agentTextUnsaved
          : text.version > 0 && text.updated
            ? t.agentTextVersion(text.version, shortDateTime(text.updated.at, undefined, locale))
            : t.agentTextNever}
      </p>
      <FailureNote failure={failure} />
      <div className="row row--wrap">
        <Button onClick={() => void submit()} loading={saving} disabled={!dirty}>
          {saving ? t.saving : t.agentTextSave}
        </Button>
        {text.version > 0 ? <Button onClick={() => setHistory(true)}>{t.history}</Button> : null}
      </div>
      {history ? (
        <HistoryDialog
          load={() => api.agentTextHistory(historyKey)}
          restore={(version) => api.restoreAgentText(historyKey, version)}
          currentVersion={text.version}
          snapshotText={(version) => String(version.snapshot.body ?? "")}
          onClose={() => setHistory(false)}
        />
      ) : null}
    </div>
  );
}

// ------------------------------------------------------------- preview

/** The app and project a preview is for. */
export function PreviewPickers({
  app,
  project,
  onApp,
  onProject,
}: {
  app: string;
  project: string;
  onApp: (app: string) => void;
  onProject: (project: string) => void;
}) {
  const t = useMessages(agentRulesMessages);
  const { doc } = useAgentRules();
  const appName = useAppName();
  return (
    <div className="agentrules-pickers">
      <SelectField<string>
        label={t.previewApp}
        value={app}
        onChange={onApp}
        options={doc.apps.map((a) => ({ value: a.id, label: appName(a.id) }))}
      />
      <ProjectSelect label={t.previewProject} value={project} onChange={onProject} />
    </div>
  );
}

