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
import { useLocale, useMessages } from "../../lib/i18n";
import { argumentsLine, toolLabel } from "./activityFormat";
import { activityMessages } from "./Activity.messages";

type ActivityText = ReturnType<typeof useMessages<(typeof activityMessages.byLocale)["en"]>>;

function outcomeOf(
  outcome: AdminJournalEntry["outcome"],
  t: ActivityText,
): { label: string; tone: StatusTone } {
  if (outcome === "done") return { label: t.outcomeDone, tone: "ok" };
  if (outcome === "preview") return { label: t.outcomePreview, tone: "info" };
  return { label: t.outcomeFailed, tone: "warn" };
}

function who(entry: AdminJournalEntry, t: ActivityText): string {
  const parts = [entry.connection.name];
  if (entry.connection.profile) parts.push(t.toolSet(entry.connection.profile));
  if (entry.connection.via_cloud_entry) parts.push(t.overInternet);
  return parts.join(", ");
}

export function Activity() {
  const t = useMessages(activityMessages);
  const locale = useLocale();
  const header = <PageHeader title={t.title} back={{ to: "/settings", label: t.settings }} />;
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
        {header}
        <ErrorState
          title={t.loadFailedTitle}
          details={error}
          onRetry={() => setAttempt((n) => n + 1)}
        >
          {t.loadFailedText}
        </ErrorState>
      </div>
    );
  }
  if (entries === null) {
    return (
      <div className="stack narrow">
        {header}
        <LoadingState label={t.loading} />
      </div>
    );
  }

  return (
    <div className="stack narrow">
      {header}
      <Card>
        <CardHeader
          title={t.cardTitle}
          description={t.cardDescription}
        />
        {entries.length === 0 ? (
          <EmptyState title={t.emptyTitle}>{t.emptyText}</EmptyState>
        ) : (
          entries.map((entry) => {
            const outcome = outcomeOf(entry.outcome, t);
            const args = argumentsLine(entry.arguments);
            return (
              <ListRow
                key={entry.id}
                title={toolLabel(entry.tool)}
                description={
                  <>
                    {who(entry, t)}
                    {args ? <span className="t-meta"> · {args}</span> : null}
                    {entry.outcome !== "done" && entry.message ? (
                      <span className="t-sm t-muted"> — {entry.message.split("\n")[0]}</span>
                    ) : null}
                  </>
                }
                meta={<span title={exactTime(entry.at)}>{timeAgo(entry.at, undefined, locale)}</span>}
                trailing={<StatusPill tone={outcome.tone}>{outcome.label}</StatusPill>}
              />
            );
          })
        )}
        {next !== null ? (
          <div className="card__foot">
            <Button size="sm" onClick={() => void loadMore()} loading={loadingMore}>
              {t.showOlder}
            </Button>
          </div>
        ) : null}
      </Card>
    </div>
  );
}
