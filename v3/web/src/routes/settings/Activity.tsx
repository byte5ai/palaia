/**
 * Settings › Activity (SPEC-703): every call an AI app made to manage palaia
 * — which app, which tool, with what (secrets hidden), and how it ended.
 * Read from the admin journal, `GET /api/admin/journal`, newest first.
 */
import { useEffect, useState } from "react";

import {
  Button,
  Card,
  CardHeader,
  EmptyState,
  ErrorState,
  ListRow,
  LoadingState,
  PageHeader,
  StatusPill,
} from "../../components";
import type { StatusTone } from "../../components/StatusPill";
import type { AdminJournalEntry } from "../../lib/api/client";
import { api } from "../../lib/api/client";
import { describeApiError } from "../../lib/errors";
import { exactTime, timeAgo } from "../../lib/format";
import { argumentsLine, toolLabel } from "./activityFormat";

const HEADER = <PageHeader title="Activity" back={{ to: "/settings", label: "Settings" }} />;

const OUTCOME: Record<AdminJournalEntry["outcome"], { label: string; tone: StatusTone }> = {
  done: { label: "Done", tone: "ok" },
  preview: { label: "Asked first", tone: "info" },
  failed: { label: "Not done", tone: "warn" },
};

function who(entry: AdminJournalEntry): string {
  const parts = [entry.connection.name];
  if (entry.connection.profile) parts.push(`tool set ${entry.connection.profile}`);
  if (entry.connection.via_cloud_entry) parts.push("over the internet");
  return parts.join(", ");
}

export function Activity() {
  const [entries, setEntries] = useState<AdminJournalEntry[] | null>(null);
  const [next, setNext] = useState<number | null>(null);
  const [error, setError] = useState<string | null>(null);
  const [loadingMore, setLoadingMore] = useState(false);
  const [attempt, setAttempt] = useState(0);

  useEffect(() => {
    let cancelled = false;
    api
      .adminJournal()
      .then((page) => {
        if (cancelled) return;
        setEntries(page.entries);
        setNext(page.next_before);
        setError(null);
      })
      .catch((err: unknown) => {
        if (!cancelled) setError(describeApiError(err));
      });
    return () => {
      cancelled = true;
    };
  }, [attempt]);

  async function loadMore() {
    if (next === null) return;
    setLoadingMore(true);
    try {
      const page = await api.adminJournal(next);
      setEntries((prev) => [...(prev ?? []), ...page.entries]);
      setNext(page.next_before);
    } catch (err) {
      setError(describeApiError(err));
    } finally {
      setLoadingMore(false);
    }
  }

  if (error && entries === null) {
    return (
      <div className="stack narrow">
        {HEADER}
        <ErrorState
          title="Couldn't load the activity"
          details={error}
          onRetry={() => setAttempt((n) => n + 1)}
        >
          palaia didn&rsquo;t answer. It may be restarting.
        </ErrorState>
      </div>
    );
  }
  if (entries === null) {
    return (
      <div className="stack narrow">
        {HEADER}
        <LoadingState label="Loading the activity…" />
      </div>
    );
  }

  return (
    <div className="stack narrow">
      {HEADER}
      <Card>
        <CardHeader
          title="What AI apps did in palaia"
          description={
            "Apps you allowed to manage palaia (under AI apps) can change settings and start " +
            "actions. Each call is listed here, secrets hidden."
          }
        />
        {entries.length === 0 ? (
          <EmptyState title="Nothing yet">
            No AI app has managed palaia so far.
          </EmptyState>
        ) : (
          entries.map((entry) => {
            const outcome = OUTCOME[entry.outcome];
            const args = argumentsLine(entry.arguments);
            return (
              <ListRow
                key={entry.id}
                title={toolLabel(entry.tool)}
                description={
                  <>
                    {who(entry)}
                    {args ? <span className="t-meta"> · {args}</span> : null}
                    {entry.outcome !== "done" && entry.message ? (
                      <span className="t-sm t-muted"> — {entry.message.split("\n")[0]}</span>
                    ) : null}
                  </>
                }
                meta={<span title={exactTime(entry.at)}>{timeAgo(entry.at)}</span>}
                trailing={<StatusPill tone={outcome.tone}>{outcome.label}</StatusPill>}
              />
            );
          })
        )}
        {next !== null ? (
          <div className="card__foot">
            <Button size="sm" onClick={() => void loadMore()} loading={loadingMore}>
              Show older
            </Button>
          </div>
        ) : null}
      </Card>
    </div>
  );
}
