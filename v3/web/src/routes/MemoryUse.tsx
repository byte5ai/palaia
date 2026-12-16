/**
 * Do your AI apps actually use their memory? (issue 524)
 *
 * Per app, over the last seven days: how often it looked something up
 * (recall, search, read, build_context, list, recent activity), how often it
 * saved (write, edit, capture), and how many of its sessions saved before
 * looking anything up — the app that writes without reading what is already
 * there. The counts come from `GET /api/auth/tokens/usage` and survive
 * restarts; the card hides itself on a hub that does not count them.
 */
import { useEffect, useState } from "react";

import "./apps.css";

import { Card, CardHeader } from "../components/Card";
import { InlineEmpty } from "../components/EmptyState";
import { StatusPill } from "../components/StatusPill";
import type { ClientUsage } from "../lib/api/client";
import { api } from "../lib/api/client";
import { useMessages } from "../lib/i18n";
import { memoryUseMessages } from "./MemoryUse.messages";

const DAYS = 7;

function UsageRow({ usage }: { usage: ClientUsage }) {
  const t = useMessages(memoryUseMessages);
  const label = usage.name ?? t.unnamedApp;
  const neverLooked = usage.lookups === 0 && usage.saves > 0;
  const habit = neverLooked
    ? t.neverLooked
    : usage.sessions_saved_first > 0
      ? t.savedFirst(usage.sessions_saved_first, usage.sessions)
      : usage.sessions > 0
        ? t.looksFirst
        : undefined;
  return (
    <tr data-testid={`memory-use-${usage.client_id}`}>
      <th scope="row">
        {label}
        {usage.revoked ? <span className="t-meta">{t.revoked}</span> : null}
      </th>
      <td className="t-num">{usage.lookups}</td>
      <td className="t-num">{usage.saves}</td>
      <td className="table__secondary">
        <span className="row row--wrap row--tight">
          {neverLooked ? <StatusPill tone="warn">{t.savesWithoutLooking}</StatusPill> : null}
          <span className="t-muted">{habit ?? "–"}</span>
        </span>
      </td>
    </tr>
  );
}

export function MemoryUseCard() {
  const t = useMessages(memoryUseMessages);
  const [usage, setUsage] = useState<ClientUsage[] | null>(null);
  const [hidden, setHidden] = useState(false);

  useEffect(() => {
    let cancelled = false;
    api
      .tokenUsage(DAYS)
      .then((list) => {
        if (!cancelled) setUsage(list);
      })
      .catch(() => {
        // 404: this hub does not count memory use. Anything else: the rest
        // of the page works without this card.
        if (!cancelled) setHidden(true);
      });
    return () => {
      cancelled = true;
    };
  }, []);

  if (hidden || usage === null) return null;

  return (
    <Card data-testid="memory-use">
      <CardHeader title={t.title} description={t.lastDays(DAYS)} />
      {usage.length === 0 ? (
        <InlineEmpty>{t.empty(DAYS)}</InlineEmpty>
      ) : (
        <div className="table-wrap">
          <table className="table table--flush">
            <caption className="sr-only">{t.title}</caption>
            <thead>
              <tr>
                <th scope="col">{t.colApp}</th>
                <th scope="col">{t.colLooked}</th>
                <th scope="col">{t.colSaved}</th>
                <th scope="col" className="table__secondary">
                  {t.colHabit}
                </th>
              </tr>
            </thead>
            <tbody>
              {usage.map((entry) => (
                <UsageRow key={entry.client_id} usage={entry} />
              ))}
            </tbody>
          </table>
        </div>
      )}
    </Card>
  );
}
