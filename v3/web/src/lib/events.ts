/**
 * Live-state layer: a React hook around the hub's `/api/events`
 * Server-Sent Events stream, carrying the SPEC-201 public event envelope
 * (see `v3/docs/events.md`).
 *
 * "No refresh button anywhere in this system" (system.md §0) — this hook
 * is how a list gets to be event-driven instead of polled. The browser's
 * native `EventSource` retries a dropped connection on its own, but gives up
 * for good when an attempt is answered with an error (a proxy's 502 while
 * palaia restarts); this hook then opens a new one.
 */
import { useEffect, useState } from "react";

import { api } from "./api/client";

export interface HealthEventData {
  status: string;
  components?: Record<string, string>;
  [key: string]: unknown;
}

/** The SSE frame names this hook listens for beyond `health` — SPEC-201's
 * `memory.entry.*` vocabulary, superseding SPEC-109's raw `vault_changed`
 * disk-watcher batches (one real vault event, not a debounced file-count). */
const MEMORY_ENTRY_EVENTS = [
  "memory.entry.created",
  "memory.entry.updated",
  "memory.entry.deleted",
  "memory.entry.moved",
] as const;

export interface MemoryEntryEventData {
  path?: string;
  previous_path?: string;
  checksum?: string;
  previous_checksum?: string;
  external?: boolean;
  kind?: string;
  /** The AI app whose call made the change, when there was one. */
  actor?: string;
  [key: string]: unknown;
}

/** One entry of `recentChanges` — the envelope's identifying fields plus
 * when it arrived, for Home's activity feed (SPEC-110/SPEC-201). */
export interface VaultChangeEntry {
  ts: number;
  event: string;
  vault: string | null;
  permalink: string | null;
  data: MemoryEntryEventData;
}

/** How many `recentChanges` entries `EventStreamState` keeps — a feed, not
 * an unbounded log; older entries fall off the end. */
const RECENT_CHANGES_LIMIT = 20;

/** SPEC-405's directory + messenger events (SPEC-201/402/403's public
 * vocabulary) — the Agents screen's live-update signal. This hook does not
 * decode their payloads (the directory/messenger REST mirrors are the
 * source of truth for that, per SPEC-405 deliverable #1: "no polling
 * loop" means the Agents screen refetches *on* one of these arriving, not
 * that it parses the event itself). */
const AGENT_ACTIVITY_EVENTS = [
  "session.registered",
  "session.updated",
  "session.idle",
  "session.stale",
  "session.deregistered",
  "message.sent",
  "message.received",
  "message.expired",
] as const;

/** Issue 439's Telegram connector events — the Telegram screen's
 * live-update signal, the same "refetch on arrival, do not decode" shape
 * as `AGENT_ACTIVITY_EVENTS` above. `telegram.message.handled` arrives
 * once a message's outcome is recorded — after a delivery however slow —
 * and `telegram.bot.state` turns a bot's row green on its first answer or
 * red the moment its poll starts failing. `telegram.config.updated`
 * (issue 463) follows every saved edit, so a second tab shows it too. */
const TELEGRAM_EVENTS = [
  "telegram.message.received",
  "telegram.message.dropped",
  "telegram.message.handled",
  "telegram.message.sent",
  "telegram.routed",
  "telegram.bot.state",
  "telegram.config.updated",
] as const;

/** Issue 1288: a palaia agent's run ended, so whether it keeps failing may
 * have changed. */
const AGENT_RUN_EVENTS = ["agent.run.finished", "agent.run.failed"] as const;

/** SPEC-705: a credential was used or refused (metadata only). */
const CREDENTIAL_EVENTS = ["credential.used", "credential.refused"] as const;

export type ConnectionState = "connecting" | "open" | "reconnecting" | "closed";

export interface EventStreamState {
  connection: ConnectionState;
  health: HealthEventData | null;
  /** Timestamp (ms) of the last received health snapshot/tick. */
  healthAt: number | null;
  /** Running count of memory.entry.* events seen this session — the
   * acceptance-criterion badge: "vault file touched on disk → explorer
   * badge updates without reload". */
  vaultChangeCount: number;
  lastVaultChange: VaultChangeEntry | null;
  /** The most recent `vaultChangeCount` events, newest first — Home's
   * activity feed (SPEC-110 deliverable #4: "recent activity feed
   * (SSE-live)"). Bounded to `RECENT_CHANGES_LIMIT` entries. */
  recentChanges: VaultChangeEntry[];
  /** Running count of `AGENT_ACTIVITY_EVENTS` seen this session (SPEC-405
   * deliverable #1: "live updates ... no polling loop") — the Agents
   * screen watches this number and refetches the directory/message flows
   * whenever it changes, the same "count as a change signal" shape
   * `vaultChangeCount` already established for the explorer badge. */
  agentActivityCount: number;
  /** Running count of `TELEGRAM_EVENTS` seen this session (issue 439) —
   * the Telegram screen's refetch signal. Optional so a stream literal
   * written before it existed still type-checks; absent reads as 0. */
  telegramActivityCount?: number;
  /** Running count of `CREDENTIAL_EVENTS` (SPEC-705) — the Credentials
   * screen's refetch signal for its journal and daily counts. Optional for
   * the same reason as `telegramActivityCount`. */
  credentialActivityCount?: number;
  /** Running count of `AGENT_RUN_EVENTS` (issue 1288) — the signal to read
   * the palaia agents again. Optional for the same reason. */
  agentRunCount?: number;
}

const INITIAL_STATE: EventStreamState = {
  connection: "connecting",
  health: null,
  healthAt: null,
  vaultChangeCount: 0,
  lastVaultChange: null,
  recentChanges: [],
  agentActivityCount: 0,
  telegramActivityCount: 0,
  credentialActivityCount: 0,
  agentRunCount: 0,
};

/** How long to wait before replacing a stream the browser gave up on. */
export const REOPEN_MS = 3_000;
/** `EventSource.CLOSED`, which a test's stand-in need not define. */
const CLOSED = 2;

/** Build an `EventSource` unless a test/story has already provided one via
 * `EventSourceCtor` — this is the seam `stories/` and any future test use
 * to inject a fake stream instead of opening a real connection. */
export function useEventStream(
  EventSourceCtor: typeof EventSource = EventSource,
): EventStreamState {
  const [state, setState] = useState<EventStreamState>(INITIAL_STATE);
  const [attempt, setAttempt] = useState(0);

  useEffect(() => {
    let reopen = 0;
    const source = new EventSourceCtor(api.eventsUrl());

    source.addEventListener("open", () => {
      setState((prev) => ({ ...prev, connection: "open" }));
    });

    // Any failed attempt means palaia can't be reached right now, whether
    // or not a connection ever opened; EventSource or, once that gave up, a
    // new one keeps retrying, and success flips this back to "open". (A page loaded while
    // palaia was down used to say "Connecting…" forever.)
    source.addEventListener("error", () => {
      setState((prev) => ({ ...prev, connection: "reconnecting" }));
      if (source.readyState === CLOSED && !reopen) {
        reopen = window.setTimeout(() => setAttempt((n) => n + 1), REOPEN_MS);
      }
    });

    source.addEventListener("health", (event: MessageEvent<string>) => {
      try {
        const payload = JSON.parse(event.data) as { data: HealthEventData; ts: number };
        setState((prev) => ({
          ...prev,
          connection: "open",
          health: payload.data,
          healthAt: payload.ts * 1000,
        }));
      } catch {
        // A malformed frame is dropped rather than crashing the shell —
        // the next tick will land moments later.
      }
    });

    const onMemoryEntryEvent = (event: MessageEvent<string>) => {
      try {
        const payload = JSON.parse(event.data) as {
          event: string;
          vault?: string | null;
          permalink?: string | null;
          data: MemoryEntryEventData;
          ts?: number;
        };
        const entry: VaultChangeEntry = {
          ts: (payload.ts ?? Date.now() / 1000) * 1000,
          event: payload.event,
          vault: payload.vault ?? null,
          permalink: payload.permalink ?? null,
          data: payload.data,
        };
        setState((prev) => ({
          ...prev,
          connection: "open",
          vaultChangeCount: prev.vaultChangeCount + 1,
          lastVaultChange: entry,
          recentChanges: [entry, ...prev.recentChanges].slice(0, RECENT_CHANGES_LIMIT),
        }));
      } catch {
        // same as above: drop and wait for the next event
      }
    };
    for (const eventName of MEMORY_ENTRY_EVENTS) {
      source.addEventListener(eventName, onMemoryEntryEvent);
    }

    const onAgentActivityEvent = () => {
      setState((prev) => ({
        ...prev,
        connection: "open",
        agentActivityCount: prev.agentActivityCount + 1,
      }));
    };
    for (const eventName of AGENT_ACTIVITY_EVENTS) {
      source.addEventListener(eventName, onAgentActivityEvent);
    }

    const onTelegramEvent = () => {
      setState((prev) => ({
        ...prev,
        connection: "open",
        telegramActivityCount: (prev.telegramActivityCount ?? 0) + 1,
      }));
    };
    for (const eventName of TELEGRAM_EVENTS) {
      source.addEventListener(eventName, onTelegramEvent);
    }

    const onCredentialEvent = () => {
      setState((prev) => ({
        ...prev,
        connection: "open",
        credentialActivityCount: (prev.credentialActivityCount ?? 0) + 1,
      }));
    };
    for (const eventName of CREDENTIAL_EVENTS) {
      source.addEventListener(eventName, onCredentialEvent);
    }

    const onAgentRunEvent = () => {
      setState((prev) => ({
        ...prev,
        connection: "open",
        agentRunCount: (prev.agentRunCount ?? 0) + 1,
      }));
    };
    for (const eventName of AGENT_RUN_EVENTS) {
      source.addEventListener(eventName, onAgentRunEvent);
    }

    return () => {
      window.clearTimeout(reopen);
      source.close();
      setState((prev) => ({
        ...prev,
        connection: reopen ? "reconnecting" : "closed",
      }));
    };
  }, [EventSourceCtor, attempt]);

  return state;
}
