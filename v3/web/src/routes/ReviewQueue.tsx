/**
 * Memories › Needs review (SPEC-208's dashboard mirror, issue 375).
 *
 * The curator files simple captures on its own and *proposes* anything
 * bigger — a merge, a rename, a retirement (SPEC-206, format spec §8). Each
 * proposal waits here, one card each, until the person approves or rejects
 * it — the same calls the review MCP App makes inside a chat
 * (`GET /api/vaults/{key}/review`, `POST …/review/{permalink}/decision`).
 */
import { useEffect, useState } from "react";

import {
  Button,
  Card,
  CardBody,
  CardHeader,
  Disclosure,
  EmptyState,
  ErrorState,
  LoadingState,
  StatusPill,
  useToast,
} from "../components";
import type { ProposalSummary } from "../lib/api/client";
import { api } from "../lib/api/client";
import { describeApiError } from "../lib/errors";
import { exactTime, shortDate } from "../lib/format";
import { useLocale, useMessages } from "../lib/i18n";
import { ReviewIcon } from "../shell/icons";
import { reviewQueueMessages } from "./ReviewQueue.messages";
import "./memories.css";

interface QueuedProposal {
  vault: string;
  proposal: ProposalSummary;
}

function keyOf(item: QueuedProposal): string {
  return `${item.vault}:${item.proposal.permalink}`;
}

export function ReviewQueue() {
  const t = useMessages(reviewQueueMessages);
  const locale = useLocale();
  const toast = useToast();
  const [items, setItems] = useState<QueuedProposal[] | null>(null);
  const [error, setError] = useState<string | null>(null);
  const [attempt, setAttempt] = useState(0);
  const [busy, setBusy] = useState<string | null>(null);

  useEffect(() => {
    let cancelled = false;
    (async () => {
      try {
        const vaults = await api.listVaults();
        const queues = await Promise.all(
          vaults.map(async (vault) => ({
            vault: vault.key,
            result: await api.listReviewQueue(vault.key),
          })),
        );
        if (cancelled) return;
        setItems(
          queues.flatMap((queue) =>
            queue.result.proposals.map((proposal) => ({
              vault: queue.vault,
              proposal,
            })),
          ),
        );
      } catch (err) {
        if (!cancelled) setError(describeApiError(err));
      }
    })();
    return () => {
      cancelled = true;
    };
  }, [attempt]);

  async function decide(item: QueuedProposal, decision: "approved" | "rejected") {
    setBusy(keyOf(item));
    try {
      await api.decideReview(item.vault, item.proposal.permalink, decision);
      setItems((prev) => prev?.filter((other) => keyOf(other) !== keyOf(item)) ?? prev);
      toast.show(
        decision === "approved" ? t.approved(item.proposal.title) : t.rejected(item.proposal.title),
      );
    } catch (err) {
      toast.show(describeApiError(err));
    } finally {
      setBusy(null);
    }
  }

  if (items === null) {
    if (error) {
      return (
        <ErrorState
          title={t.loadErrorTitle}
          details={error}
          onRetry={() => {
            setError(null);
            setAttempt((n) => n + 1);
          }}
        >
          {t.loadErrorText}
        </ErrorState>
      );
    }
    return <LoadingState label={t.loading} />;
  }

  if (items.length === 0) {
    return (
      <EmptyState mark={<ReviewIcon className="icon icon--xl" />} title={t.emptyTitle}>
        {t.emptyText}
      </EmptyState>
    );
  }

  return (
    <div className="stack stack--4">
      <p className="t-muted">{t.waiting(items.length)}</p>
      {items.map((item) => {
        const id = keyOf(item);
        const created = item.proposal.created;
        return (
          <Card key={id}>
            <CardHeader
              title={item.proposal.title}
              description={
                <span className="review-meta">
                  <span>{item.vault}</span>
                  {created ? (
                    <span title={exactTime(created, locale)}>
                      {t.proposed(shortDate(created, locale) || created)}
                    </span>
                  ) : null}
                </span>
              }
              actions={<StatusPill tone="info">{t.needsReview}</StatusPill>}
            />
            <CardBody className="stack stack--3">
              <Disclosure summary={t.details}>
                <pre className="review-body">{item.proposal.body || t.noDetails}</pre>
              </Disclosure>
              <div className="row row--wrap">
                <Button
                  size="sm"
                  disabled={busy !== null}
                  loading={busy === id}
                  onClick={() => void decide(item, "approved")}
                >
                  {t.approve}
                </Button>
                <Button
                  size="sm"
                  variant="plain"
                  disabled={busy !== null}
                  onClick={() => void decide(item, "rejected")}
                >
                  {t.reject}
                </Button>
              </div>
            </CardBody>
          </Card>
        );
      })}
    </div>
  );
}
