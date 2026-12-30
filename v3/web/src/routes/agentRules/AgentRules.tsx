/**
 * Agent rules (SPEC-710, issues 521 and 522): rules every AI app follows,
 * kept as data in palaia and handed to each session at its start; the agent
 * texts palaia keeps in the instruction files on every computer; your hooks;
 * and the computers that keep all of it in sync.
 *
 * Reading is open like every dashboard read; every change needs the
 * owner's dashboard sign-in (the hub answers 403 otherwise), so the first
 * refused change turns on the sign-in note at the top, with its fix. The
 * hub mounts these routes only when it has agent rules: a 404 means "off".
 *
 * Not an MCP App (MASTERPLAN §4 rule 8): editing rules is security-sensitive
 * administration, like the credentials.
 */
import { useCallback, useEffect, useMemo, useState } from "react";

import {
  Button,
  Callout,
  Card,
  ErrorState,
  LoadingState,
  PageHeader,
  SignInRequired,
  TabPanel,
  Table,
  Tabs,
} from "../../components";
import type { AgentHook, AgentProject, AgentRuleRow, AgentRulesOverview } from "../../lib/api/client";
import { ApiError, api } from "../../lib/api/client";
import { describeApiError } from "../../lib/errors";
import { useLocale, useMessages } from "../../lib/i18n";
import { useTabParam } from "../../lib/useTabParam";
import { agentRulesMessages } from "./AgentRules.messages";
import { ComputersTab } from "./ComputersTab";
import { AgentRulesContext, type AgentRulesContextValue, useAgentRules, useAppName } from "./context";
import { FilesTab } from "./FilesTab";
import { HookDialog, HooksTab } from "./HooksTab";
import { hooksTabMessages } from "./HooksTab.messages";
import { ProjectDialog, ProjectsTab } from "./ProjectsTab";
import { projectsTabMessages } from "./ProjectsTab.messages";
import { ImportDialog, PreviewCard, RuleDialog, RulesTab, SettingsCard } from "./RulesTab";
import { rulesTabMessages } from "./RulesTab.messages";
import "./agentRules.css";

const VIEWS = ["rules", "projects", "files", "hooks", "computers", "apps"] as const;
type View = (typeof VIEWS)[number];

type OpenDialog =
  | { kind: "rule"; rule: AgentRuleRow | null }
  | { kind: "import" }
  | { kind: "project"; project: AgentProject | null }
  | { kind: "hook"; hook: AgentHook | null };

type Load = "loading" | "ready" | "off" | "error";

/** "How each app gets the rules": one row per app, honest about the apps
 * that read no files; what a session of an app gets; the settings for it. */
function AppsTab() {
  const t = useMessages(agentRulesMessages);
  const { doc } = useAgentRules();
  const appName = useAppName();
  return (
    <div className="stack stack--4">
      <p className="t-muted">{t.appsIntro}</p>
      <Card>
        <Table
          caption={t.appsCaption}
          rows={doc.apps}
          columns={[
            { key: "app", header: t.colApp, render: (app) => appName(app.id) },
            {
              key: "rules",
              header: t.colRules,
              render: (app) =>
                app.channel === "hook"
                  ? t.channelHook
                  : t.channelInstructions(doc.settings.instructions_digest),
            },
            {
              key: "text",
              header: t.colText,
              render: (app) => (app.channel === "hook" ? t.textInFile : t.textNone),
            },
          ]}
        />
      </Card>
      <p className="t-sm t-muted">{t.appsFileNote}</p>
      <PreviewCard />
      <SettingsCard />
    </div>
  );
}

export function AgentRules() {
  const t = useMessages(agentRulesMessages);
  const rulesText = useMessages(rulesTabMessages);
  const projectsText = useMessages(projectsTabMessages);
  const hooksText = useMessages(hooksTabMessages);
  const locale = useLocale();
  const [view, setView] = useTabParam(VIEWS);
  const [doc, setDoc] = useState<AgentRulesOverview | null>(null);
  const [load, setLoad] = useState<Load>("loading");
  const [error, setError] = useState<string | null>(null);
  const [needsSignIn, setNeedsSignIn] = useState(false);
  const [dialog, setDialog] = useState<OpenDialog | null>(null);

  const apply = useCallback((next: AgentRulesOverview) => {
    setDoc(next);
    setLoad("ready");
    setError(null);
  }, []);
  const fail = useCallback(
    (err: unknown) => {
      if (err instanceof ApiError && err.status === 404) {
        setLoad("off");
        return;
      }
      // Issue 378: a failure is said, never shown as empty.
      setLoad("error");
      setError(describeApiError(err, locale));
    },
    [locale],
  );
  const refresh = useCallback(() => api.agentRules().then(apply, fail), [apply, fail]);

  useEffect(() => {
    let cancelled = false;
    api.agentRules().then(
      (next) => !cancelled && apply(next),
      (err: unknown) => !cancelled && fail(err),
    );
    return () => {
      cancelled = true;
    };
  }, [apply, fail]);

  const signInNeeded = useCallback(() => setNeedsSignIn(true), []);
  // Each opening of a dialog mounts it afresh: there is always a render
  // without a dialog between two openings.
  const open = useCallback((next: OpenDialog) => setDialog(next), []);

  const context = useMemo<AgentRulesContextValue | null>(
    () =>
      doc === null
        ? null
        : {
            doc,
            refresh,
            signInNeeded,
            openRule: (rule) => open({ kind: "rule", rule }),
            openProject: (project) => open({ kind: "project", project }),
            openHook: (hook) => open({ kind: "hook", hook }),
          },
    [doc, refresh, signInNeeded, open],
  );

  // The last read failed, so what is on screen may be older than what palaia
  // has (a save just before). Every save sends a whole rule, project or hook
  // and could take a newer one back: nothing can be changed until a read
  // succeeds. The computers save nothing of it.
  const stale = doc !== null && load === "error";
  const locked = stale && view !== "computers";

  const primary =
    context === null ? null : view === "rules" ? (
      <Button variant="primary" disabled={locked} onClick={() => context.openRule(null)}>
        {rulesText.addRule}
      </Button>
    ) : view === "projects" ? (
      <Button variant="primary" disabled={locked} onClick={() => context.openProject(null)}>
        {projectsText.addProject}
      </Button>
    ) : view === "hooks" ? (
      <Button variant="primary" disabled={locked} onClick={() => context.openHook(null)}>
        {hooksText.addHook}
      </Button>
    ) : null;

  let content;
  if (load === "off") {
    content = <Callout tone="neutral" title={t.off} />;
  } else if (context === null) {
    content =
      load === "error" ? (
        <ErrorState title={t.errorTitle} details={error} onRetry={() => void refresh()}>
          {t.errorBody}
        </ErrorState>
      ) : (
        <LoadingState label={t.loading} />
      );
  } else {
    const close = () => setDialog(null);
    content = (
      <AgentRulesContext.Provider value={context}>
        {needsSignIn ? (
          <SignInRequired
            testId="agent-rules-need-sign-in"
            title={t.needsSignInTitle}
            reason={t.needsSignInReason}
          />
        ) : null}
        {stale ? (
          <div role="alert">
            <Callout
              tone="warn"
              title={t.staleTitle}
              actions={
                <Button size="sm" onClick={() => void refresh()}>
                  {t.staleReload}
                </Button>
              }
            >
              <p>{t.staleBody}</p>
              {error ? <p className="t-sm">{error}</p> : null}
            </Callout>
          </div>
        ) : null}
        <Tabs<View>
          label={t.tabsLabel}
          idPrefix="agent-rules"
          value={view}
          onChange={setView}
          items={[
            { id: "rules", label: t.tabRules },
            { id: "projects", label: t.tabProjects },
            { id: "files", label: t.tabFiles },
            { id: "hooks", label: t.tabHooks },
            { id: "computers", label: t.tabComputers },
            { id: "apps", label: t.tabApps },
          ]}
        />
        <TabPanel idPrefix="agent-rules" id={view}>
          <fieldset className="agentrules-lock" disabled={locked}>
            {view === "rules" ? (
              <RulesTab onImport={() => open({ kind: "import" })} />
            ) : view === "projects" ? (
              <ProjectsTab />
            ) : view === "files" ? (
              <FilesTab />
            ) : view === "hooks" ? (
              <HooksTab />
            ) : view === "computers" ? (
              <ComputersTab />
            ) : (
              <AppsTab />
            )}
          </fieldset>
        </TabPanel>
        {dialog?.kind === "rule" ? (
          <RuleDialog rule={dialog.rule} onClose={close} />
        ) : dialog?.kind === "import" ? (
          <ImportDialog onClose={close} />
        ) : dialog?.kind === "project" ? (
          <ProjectDialog project={dialog.project} onClose={close} />
        ) : dialog?.kind === "hook" ? (
          <HookDialog hook={dialog.hook} onClose={close} />
        ) : null}
      </AgentRulesContext.Provider>
    );
  }

  return (
    <div className="stack">
      <PageHeader title={t.title} description={t.description} actions={primary} />
      {content}
    </div>
  );
}
