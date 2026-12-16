/**
 * The Overview's activity feed: live memory events, plus — on first load —
 * the notes that changed before the page was opened
 * (`GET /api/vaults/recent-activity`). Each line reads "Claude Code CLI
 * created **Release process** · work · 2 min ago": who did it, what
 * happened, to which note, in which memory, when — never a raw path. A
 * change palaia made itself names nobody: "Created **Release process**".
 */
import type { RecentChange } from "./api/client";
import { activityFeedMessages } from "./activityFeed.messages";
import type { VaultChangeEntry } from "./events";
import { DEFAULT_LOCALE, type Locale, messagesFor } from "./i18n";

type ChangeKind = "created" | "updated" | "deleted" | "moved" | "saved";

const CHANGE_KIND: Record<string, ChangeKind> = {
  "memory.entry.created": "created",
  "memory.entry.updated": "updated",
  "memory.entry.deleted": "deleted",
  "memory.entry.moved": "moved",
};

/** What happened, as the line says it: alone ("Created") and after the
 * author's name ("created"). */
function verbs(kind: ChangeKind, locale: Locale): { verb: string; verbWithActor: string } {
  const t = messagesFor(activityFeedMessages, locale);
  switch (kind) {
    case "created":
      return { verb: t.created, verbWithActor: t.createdBy };
    case "updated":
      return { verb: t.updated, verbWithActor: t.updatedBy };
    case "deleted":
      return { verb: t.deleted, verbWithActor: t.deletedBy };
    case "moved":
      return { verb: t.moved, verbWithActor: t.movedBy };
    case "saved":
      return { verb: t.saved, verbWithActor: t.savedBy };
  }
}

export interface FeedItem {
  key: string;
  /** Who made the change: an AI app's name, "You" for an edit outside
   * palaia, or `null` when palaia did it or nobody can say. */
  actor: string | null;
  /** "Created", "Updated", "Deleted", "Moved", "Saved". */
  verb: string;
  /** The same after the author's name: "created", "updated", … */
  verbWithActor: string;
  /** The note's title, or a readable form of its name. */
  title: string;
  /** The memory it belongs to. */
  vault: string | null;
  /** When it happened, in ms since the epoch; `null` when unknown. */
  at: number | null;
}

/** The name to show for the author a change carries. */
export function actorLabel(
  actor: string | null | undefined,
  locale: Locale = DEFAULT_LOCALE,
): string | null {
  const name = (actor ?? "").trim();
  if (!name || name === "palaia") return null;
  return name === "human" ? messagesFor(activityFeedMessages, locale).you : name;
}

/** "projects/website/release-process" → "Release process". */
export function titleFromPermalink(permalink: string): string {
  const last = permalink.split("/").filter(Boolean).pop() ?? permalink;
  const words = last.replace(/\.md$/i, "").replace(/[-_]+/g, " ").trim();
  return words ? words.charAt(0).toUpperCase() + words.slice(1) : permalink;
}

/** Live events first, then the recently changed notes the page loaded with,
 * minus any a live event already covers; at most `limit` lines. */
export function buildFeed(
  live: VaultChangeEntry[],
  loaded: RecentChange[],
  limit = 20,
  locale: Locale = DEFAULT_LOCALE,
): FeedItem[] {
  const items: FeedItem[] = live.map((entry, index) => ({
    key: `live-${entry.ts}-${index}`,
    actor: actorLabel(entry.data.external ? "human" : entry.data.actor, locale),
    ...verbs(CHANGE_KIND[entry.event] ?? "updated", locale),
    title: titleFromPermalink(
      entry.permalink ?? entry.data.path ?? messagesFor(activityFeedMessages, locale).aNote,
    ),
    vault: entry.vault,
    at: entry.ts,
  }));
  const seen = new Set(live.map((entry) => `${entry.vault}/${entry.permalink}`));
  for (const change of loaded) {
    if (seen.has(`${change.vault}/${change.permalink}`)) continue;
    const at = change.modified ? Date.parse(change.modified) : NaN;
    items.push({
      key: `loaded-${change.vault}-${change.permalink}`,
      actor: actorLabel(change.actor, locale),
      // The listing doesn't say whether a note is new or changed.
      ...verbs("saved", locale),
      title: change.title || titleFromPermalink(change.permalink),
      vault: change.vault,
      at: Number.isNaN(at) ? null : at,
    });
  }
  return items.slice(0, limit);
}
