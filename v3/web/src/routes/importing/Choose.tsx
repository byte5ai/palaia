/**
 * Import, first page: where the notes come from. Tools palaia is connected to
 * and imports already begun come first, then the other tools, then a place to
 * drop an export file, which palaia recognises by itself.
 */
import { useEffect, useState } from "react";
import { Link } from "react-router-dom";

import { Button, Callout, Card, LinkButton } from "../../components";
import type { GatewayUpstream, ImportJob, LiveServer } from "../../lib/api/client";
import { api } from "../../lib/api/client";
import { describeApiError } from "../../lib/errors";
import { useLocale, useMessages } from "../../lib/i18n";
import { disconnect, hostOf, IMPORT_KEY, onlyForImport, useConnection } from "./connection";
import { FileDrop } from "./FileDrop";
import { importMessages } from "./messages";
import { firstTools, GROUPS, type ImportSource, type Tool, toolOf } from "./tools";

interface Connected {
  tool: Tool;
  source: ImportSource;
  server: LiveServer;
  upstream: GatewayUpstream | null;
}

export function Choose({
  tools,
  unfinished,
  maxSize,
  busy,
  onFile,
  onRead,
  onDiscard,
}: {
  tools: Tool[];
  /** Imports begun and not finished, newest first. */
  unfinished: ImportJob[];
  maxSize: string;
  busy: boolean;
  onFile: (file: File) => void;
  onRead: (source: string, server: string) => void;
  onDiscard: (job: ImportJob) => void;
}) {
  const t = useMessages(importMessages);
  const [connected, setConnected] = useState<Connected[]>([]);
  const [all, setAll] = useState(false);

  useEffect(() => {
    let cancelled = false;
    const readable = tools.flatMap((tool) =>
      tool.sources
        .filter((source) => source.live && source.live_kind !== "api")
        .map((source) => ({ tool, source })),
    );
    (async () => {
      try {
        const [upstreams, ...servers] = await Promise.all([
          api.listGatewayUpstreams(),
          ...readable.map(({ source }) => api.liveServers(source.name)),
        ]);
        if (cancelled) return;
        setConnected(
          readable.flatMap(({ tool, source }, index) =>
            (servers[index] ?? [])
              // One that only waits for a sign-in may be anything, unless it
              // was connected here for this tool.
              .filter((s) => !s.sign_in_needed || s.key.startsWith(IMPORT_KEY + source.name))
              .map((server) => ({
                tool,
                source,
                server,
                upstream: upstreams.find((upstream) => upstream.key === server.key) ?? null,
              })),
          ),
        );
      } catch {
        // Nothing to offer: every tool can still be chosen below.
      }
    })();
    return () => {
      cancelled = true;
    };
  }, [tools]);

  const here = new Set(connected.map((entry) => entry.tool.id));
  return (
    <div className="stack stack--6">
      {unfinished.length > 0 || connected.length > 0 ? (
        <div className="stack stack--3">
          {unfinished.map((job) => (
            <Unfinished key={job.id} job={job} tools={tools} busy={busy} onDiscard={onDiscard} />
          ))}
          {connected.map((entry) => (
            <ConnectedTool
              key={entry.server.key}
              entry={entry}
              // One primary action on the page: finishing what was begun.
              primary={unfinished.length === 0 && entry === connected[0]}
              busy={busy}
              onRead={onRead}
              onGone={() => setConnected((list) => list.filter((other) => other !== entry))}
            />
          ))}
        </div>
      ) : null}
      <section className="section">
        <h2 className="section__title">{here.size > 0 ? t.otherTools : t.whichTool}</h2>
        {all ? (
          GROUPS.map((group) => {
            const members = tools.filter((tool) => tool.group === group);
            return members.length > 0 ? (
              <div key={group} className="stack stack--2">
                <h3 className="t-sm t-muted">{t.groups[GROUPS.indexOf(group)]}</h3>
                <div className="import-grid">
                  {members.map((tool) => (
                    <ToolTile key={tool.id} tool={tool} />
                  ))}
                </div>
              </div>
            ) : null;
          })
        ) : (
          <div className="import-grid">
            {firstTools(tools, here).map((tool) => (
              <ToolTile key={tool.id} tool={tool} />
            ))}
            <button type="button" className="import-tile" onClick={() => setAll(true)}>
              <span className="monogram monogram--md" aria-hidden="true">
                …
              </span>
              <span className="t-strong">{t.allTools}</span>
            </button>
          </div>
        )}
      </section>
      <FileDrop title={t.dropTitle} text={t.dropText(maxSize)} disabled={busy} onFile={onFile} />
    </div>
  );
}

function ToolTile({ tool }: { tool: Tool }) {
  return (
    <Link className="import-tile" to={`/memories/import?tool=${encodeURIComponent(tool.id)}`}>
      <span className="monogram monogram--md" aria-hidden="true">
        {tool.mark}
      </span>
      <span className="t-strong">{tool.name}</span>
    </Link>
  );
}

function ConnectedTool({
  entry: { tool, source, server, upstream },
  primary,
  busy,
  onRead,
  onGone,
}: {
  entry: Connected;
  primary: boolean;
  busy: boolean;
  onRead: (source: string, server: string) => void;
  onGone: () => void;
}) {
  const t = useMessages(importMessages);
  const locale = useLocale();
  const [leaving, setLeaving] = useState(false);
  const [problem, setProblem] = useState<string | null>(null);
  const connection = useConnection({
    source: source.name,
    label: tool.name,
    onReady: (key) => onRead(source.name, key),
  });
  const waiting = busy || leaving || connection.busy;
  const shown = connection.problem ?? problem;

  async function leave() {
    if (!upstream) return;
    setLeaving(true);
    try {
      await disconnect(upstream);
      onGone();
    } catch (err) {
      setProblem(describeApiError(err, locale));
      setLeaving(false);
    }
  }

  return (
    <Card>
      <div className="import-row">
        <span className="monogram monogram--md" aria-hidden="true">
          {tool.mark}
        </span>
        <div className="import-row__main">
          <h2 className="t-strong">{tool.name}</h2>
          <p className="t-sm t-muted">
            <span className={server.sign_in_needed ? "import-warn" : "import-ok"}>
              {server.sign_in_needed ? t.signInNeeded : t.connected}
            </span>
            {" · "}
            {(upstream && hostOf(upstream.target)) || server.name}
          </p>
        </div>
        <div className="import-row__actions">
          {upstream && onlyForImport(upstream) ? (
            <Button variant="plain" disabled={waiting} onClick={() => void leave()}>
              {t.disconnect}
            </Button>
          ) : null}
          <Button
            variant={primary ? "primary" : "secondary"}
            disabled={waiting}
            loading={connection.busy}
            onClick={() => void connection.read(server.key, server.sign_in_needed)}
          >
            {connection.busy ? t.connecting : server.sign_in_needed ? t.signInAndRead : t.readNotes}
          </Button>
        </div>
      </div>
      {shown ? (
        <div className="import-row__note">
          <Callout tone="error" title={t.errorTitle} role="alert">
            {shown}
          </Callout>
        </div>
      ) : null}
      {connection.dialog}
    </Card>
  );
}

function Unfinished({
  job,
  tools,
  busy,
  onDiscard,
}: {
  job: ImportJob;
  tools: Tool[];
  busy: boolean;
  onDiscard: (job: ImportJob) => void;
}) {
  const t = useMessages(importMessages);
  const tool = toolOf(tools, job.detected_source ?? job.source);
  const works = job.state !== "open" && job.state !== "failed";
  return (
    <Card>
      <div className="import-row">
        <span className="monogram monogram--md" aria-hidden="true">
          {tool?.mark ?? "…"}
        </span>
        <div className="import-row__main">
          <h2 className="t-strong">{t.unfinishedTitle(tool?.name ?? (job.upload_name || job.origin))}</h2>
          <p className="t-sm t-muted">
            {works
              ? t.unfinishedWorks
              : job.state === "failed"
                ? t.unfinishedStopped
                : job.preview_counts
                  ? t.unfinishedReady
                  : t.unfinishedOpen}
          </p>
        </div>
        <div className="import-row__actions">
          {works ? null : (
            <Button variant="plain" disabled={busy} onClick={() => onDiscard(job)}>
              {t.discard}
            </Button>
          )}
          <LinkButton variant="primary" to={`/memories/import?job=${encodeURIComponent(job.id)}`}>
            {t.goOn}
          </LinkButton>
        </div>
      </div>
    </Card>
  );
}
