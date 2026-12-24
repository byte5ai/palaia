/**
 * The state and helpers the tabs of Agent rules (SPEC-710) share: the
 * loaded overview and the page's openers (a context), the precedence
 * levels, how a refused write is said (403 → the dashboard sign-in,
 * anything else → the hub's own sentence) and the briefing preview. The
 * components are in `shared.tsx`.
 */
import { createContext, useContext, useEffect, useState } from "react";

import type { StatusTone } from "../../components";
import type {
  AgentDevice,
  AgentFileState,
  AgentHook,
  AgentHookState,
  AgentProject,
  AgentRule,
  AgentRuleInput,
  AgentRuleRow,
  AgentRulesApp,
  AgentRulesOverview,
  AgentRulesPreview,
} from "../../lib/api/client";
import { ApiError, api } from "../../lib/api/client";
import { describeApiError, describeSaveError } from "../../lib/errors";
import { useLocale, useMessages } from "../../lib/i18n";
import { agentRulesMessages } from "./AgentRules.messages";

export type AgentRulesText = (typeof agentRulesMessages)["byLocale"]["en"];

export interface AgentRulesContextValue {
  doc: AgentRulesOverview;
  /** Reads the overview again (after every change). */
  refresh: () => Promise<void>;
  /** A write was refused for want of the owner's sign-in (403). */
  signInNeeded: () => void;
  openRule: (rule: AgentRuleRow | null) => void;
  openProject: (project: AgentProject | null) => void;
  openHook: (hook: AgentHook | null) => void;
}

export const AgentRulesContext = createContext<AgentRulesContextValue | null>(null);

export function useAgentRules(): AgentRulesContextValue {
  const value = useContext(AgentRulesContext);
  if (value === null) throw new Error("useAgentRules outside the Agent rules page");
  return value;
}

/** 1 every app, 2 some apps, 3 a project, 4 a project and some apps. */
export function levelOf(apps: readonly string[], project: string | null): number {
  return 1 + (apps.length > 0 ? 1 : 0) + (project ? 2 : 0);
}

export function ruleLevel(rule: Pick<AgentRule, "apps" | "project">): number {
  return levelOf(rule.apps, rule.project);
}

/** The whole rule as a `PUT` wants it (it replaces every field), with
 * overrides of rules that are gone left out — the hub refuses those. */
export function ruleInput(rule: AgentRule, rules: readonly AgentRule[]): AgentRuleInput {
  const live = new Set(rules.filter((r) => !r.removed).map((r) => r.id));
  return {
    text: rule.text,
    kind: rule.kind,
    when: rule.when,
    recall: rule.recall,
    project: rule.project,
    apps: rule.apps,
    overrides: rule.overrides.filter((id) => live.has(id)),
    reason: rule.reason,
    review_by: rule.review_by,
    enabled: rule.enabled,
  };
}

/** The apps a rule or a hook can name (every app but "Other apps"). */
export function namedApps(doc: AgentRulesOverview): AgentRulesApp[] {
  return doc.apps.filter((app) => app.id !== "generic");
}

/** An app's name the way the dashboard writes it ("Claude Code CLI"). */
export function useAppName(): (id: string) => string {
  const t = useMessages(agentRulesMessages);
  const { doc } = useAgentRules();
  return (id) => t.appName(id, doc.apps.find((app) => app.id === id)?.name ?? id);
}

export function useProjectName(): (id: string) => string {
  const { doc } = useAgentRules();
  return (id) => doc.projects.find((project) => project.id === id)?.name ?? id;
}

/** How a refused write is shown: the sign-in fix, or the hub's sentence. */
export type Failure = { signIn: true } | { signIn: false; text: string };

export function useFailure(): (err: unknown) => Failure {
  const { signInNeeded } = useAgentRules();
  const locale = useLocale();
  return (err) => {
    if (err instanceof ApiError && err.status === 403) {
      signInNeeded();
      return { signIn: true };
    }
    return { signIn: false, text: describeSaveError(err, locale) };
  };
}

/** Who made a version, in words: the owner, an AI app with admin tools, an import. */
export function authorName(by: string, t: AgentRulesText): string {
  if (by === "owner") return t.authorOwner;
  if (by.startsWith("admin-tool:")) return t.authorAdminTool(by.slice("admin-tool:".length));
  if (by.startsWith("import:")) return t.authorImport(authorName(by.slice("import:".length), t));
  return by;
}

export interface PreviewState {
  data: AgentRulesPreview | null;
  error: string | null;
}

/** The briefing and file blocks for `app` in `project`, read again when the
 * rules change (`revision`). */
export function usePreview(app: string, project: string, revision: number): PreviewState {
  const locale = useLocale();
  const [state, setState] = useState<PreviewState>({ data: null, error: null });
  useEffect(() => {
    let cancelled = false;
    api
      .previewAgentRules(app, project || null)
      .then((data) => !cancelled && setState({ data, error: null }))
      .catch(
        (err: unknown) =>
          !cancelled && setState({ data: null, error: describeApiError(err, locale) }),
      );
    return () => {
      cancelled = true;
    };
  }, [app, project, revision, locale]);
  return state;
}

/** The first app a preview shows: the first one with hooks, else the first. */
export function firstApp(doc: AgentRulesOverview): string {
  return (doc.apps.find((app) => app.channel === "hook") ?? doc.apps[0])?.id ?? "generic";
}

// ------------------------------------------------------------- computers

/** How often the computers are read again while the page is visible. */
export const AGENT_DEVICES_REFRESH_MS = 5000;

export interface DevicesState {
  devices: AgentDevice[] | null;
  /** The last read failed (the list, if any, is the one before). */
  error: string | null;
  /** When the list was last read (milliseconds), for "2 min ago". */
  readAt: number;
  /** Read again now. */
  reload: () => void;
}

/** Every signed-in computer with its last report, read every
 * {@link AGENT_DEVICES_REFRESH_MS} while the page is visible (a hidden tab
 * asks nothing). */
export function useAgentDevices(): DevicesState {
  const locale = useLocale();
  const { signInNeeded } = useAgentRules();
  const [devices, setDevices] = useState<AgentDevice[] | null>(null);
  const [error, setError] = useState<string | null>(null);
  const [readAt, setReadAt] = useState(0);
  const [attempt, setAttempt] = useState(0);

  useEffect(() => {
    let stopped = false;
    let timer: ReturnType<typeof setTimeout> | null = null;
    let running = false;
    const hidden = () => document.visibilityState === "hidden";
    const read = async () => {
      timer = null;
      running = true;
      try {
        const list = await api.agentRuleDevices();
        if (stopped) return;
        setDevices(list);
        setReadAt(Date.now());
        setError(null);
      } catch (err) {
        if (stopped) return;
        if (err instanceof ApiError && err.status === 403) signInNeeded();
        setError(describeApiError(err, locale));
      } finally {
        running = false;
      }
      if (!stopped && !hidden()) timer = setTimeout(() => void read(), AGENT_DEVICES_REFRESH_MS);
    };
    const onVisibility = () => {
      if (hidden()) {
        if (timer !== null) clearTimeout(timer);
        timer = null;
      } else if (timer === null && !running) {
        void read();
      }
    };
    void read();
    document.addEventListener("visibilitychange", onVisibility);
    return () => {
      stopped = true;
      if (timer !== null) clearTimeout(timer);
      document.removeEventListener("visibilitychange", onVisibility);
    };
  }, [attempt, locale, signInNeeded]);

  return { devices, error, readAt, reload: () => setAttempt((n) => n + 1) };
}

export function hookStateTone(state: AgentHookState): StatusTone {
  if (state === "approved") return "ok";
  if (state === "waiting") return "info";
  if (state === "not_supported") return "neutral";
  if (state === "error") return "error";
  return "warn";
}

export function fileStateTone(state: AgentFileState): StatusTone {
  if (state === "in_sync") return "ok";
  if (state === "paused" || state === "declined") return "neutral";
  if (state === "error" || state === "damaged") return "error";
  return "warn";
}
