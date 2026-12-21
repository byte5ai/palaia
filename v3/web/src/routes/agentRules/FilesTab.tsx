/**
 * Agent rules › Agent files (SPEC-710 "Agent files"): the global agent
 * text, which file palaia writes for each app (the `palaia` program's fixed
 * table — the hub never sends a path), and a preview of palaia's block for
 * an app and a project.
 */
import { useState, type ReactNode } from "react";

import { Card, CardHeader, InlineEmpty, Table } from "../../components";
import type { AgentRulesApp } from "../../lib/api/client";
import { api } from "../../lib/api/client";
import { useMessages } from "../../lib/i18n";
import { agentRulesMessages } from "./AgentRules.messages";
import { firstApp, useAgentRules, useAppName, usePreview } from "./context";
import { filesTabMessages } from "./FilesTab.messages";
import { AgentTextEditor, PreviewPickers } from "./shared";

type Text = (typeof filesTabMessages)["byLocale"]["en"];

interface AppFiles {
  user: ReactNode;
  project: ReactNode;
  hooks: ReactNode;
}

function code(text: string): ReactNode {
  return <code className="agentrules-path">{text}</code>;
}

/** The files of the apps that read files, as the `palaia` program writes them. */
function filesOf(app: string, t: Text): AppFiles | null {
  switch (app) {
    case "claude-code-cli":
      return {
        user: (
          <>
            {code(t.claudeUser)} <span className="t-meta">{t.claudeUserNote}</span>
          </>
        ),
        project: code(t.claudeProject),
        hooks: code(t.claudeHooks),
      };
    case "codex":
      return {
        user: (
          <>
            {code(t.codexUser)} <span className="t-meta">{t.codexUserNote}</span>
          </>
        ),
        project: code(t.codexProject),
        hooks: code(t.codexHooks),
      };
    case "gemini-cli":
      return {
        user: code(t.geminiUser),
        project: code(t.geminiProject),
        hooks: code(t.geminiHooks),
      };
    case "antigravity":
      return {
        user: <span className="agentrules-path">{t.antigravityUser}</span>,
        project: <span className="agentrules-path">{t.antigravityProject}</span>,
        hooks: code(t.antigravityHooks),
      };
    default:
      return null;
  }
}

function Block({ label, text, empty }: { label: string; text: string | null; empty: string }) {
  return (
    <div className="stack stack--2">
      <h3 className="t-strong">{label}</h3>
      {text ? (
        <div className="snippet snippet--block agentrules-block">
          <code>{text}</code>
        </div>
      ) : (
        <InlineEmpty>{empty}</InlineEmpty>
      )}
    </div>
  );
}

function BlockPreview() {
  const t = useMessages(filesTabMessages);
  const shared = useMessages(agentRulesMessages);
  const { doc } = useAgentRules();
  const [app, setApp] = useState(() => firstApp(doc));
  const [project, setProject] = useState("");
  const preview = usePreview(app, project, doc.revision);
  const reads = doc.apps.find((a) => a.id === app)?.channel === "hook";
  return (
    <Card>
      <CardHeader title={t.previewTitle} description={t.previewDescription} />
      <div className="card__body stack stack--3">
        <PreviewPickers app={app} project={project} onApp={setApp} onProject={setProject} />
        {!reads ? (
          <InlineEmpty>{t.noFiles}</InlineEmpty>
        ) : preview.error ? (
          <p className="field__error" role="alert">
            {shared.previewError} {preview.error}
          </p>
        ) : preview.data ? (
          <>
            <Block label={t.userBlock} text={preview.data.user_file_block} empty={t.blockEmpty} />
            {project ? (
              <Block
                label={t.projectBlock}
                text={preview.data.project_file_block}
                empty={t.blockEmpty}
              />
            ) : (
              <p className="t-sm t-muted">{t.chooseProject}</p>
            )}
            <p className="t-sm t-muted">{t.rulesNote}</p>
          </>
        ) : null}
      </div>
    </Card>
  );
}

export function FilesTab() {
  const t = useMessages(filesTabMessages);
  const shared = useMessages(agentRulesMessages);
  const { doc } = useAgentRules();
  const appName = useAppName();
  const rows = doc.apps
    .map((app) => ({ app, files: filesOf(app.id, t) }))
    .filter((row): row is { app: AgentRulesApp; files: AppFiles } => row.files !== null)
    .map((row) => ({ id: row.app.id, ...row }));
  const without = doc.apps.filter((app) => filesOf(app.id, t) === null).map((app) => appName(app.id));

  return (
    <div className="stack stack--4">
      <Card>
        <CardHeader title={t.globalTitle} description={t.globalDescription} />
        <div className="card__body">
          <AgentTextEditor
            key={`global-${doc.global_text.version}`}
            text={doc.global_text}
            historyKey="global"
            label={shared.agentTextLabel}
            save={(body) => api.setGlobalAgentText(body)}
          />
        </div>
      </Card>

      <Card>
        <CardHeader title={t.filesTitle} description={t.filesDescription} />
        <Table
          caption={t.filesCaption}
          rows={rows}
          columns={[
            { key: "app", header: t.colApp, render: (row) => appName(row.app.id) },
            { key: "user", header: t.colUser, render: (row) => row.files.user },
            { key: "project", header: t.colProject, render: (row) => row.files.project },
            { key: "hooks", header: t.colHooks, render: (row) => row.files.hooks },
          ]}
        />
        {without.length > 0 ? (
          <div className="card__body">
            <p className="t-sm t-muted">{t.noFileApps(without.join(", "))}</p>
          </div>
        ) : null}
      </Card>

      <BlockPreview />
    </div>
  );
}
