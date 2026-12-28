/**
 * `palaia.phone/v1`: what palaia's Phone add-on says about its test and what
 * it takes (issue 1316; the other side is `phone/control.py` and
 * `phone/controller.py` in byte5ai/palaia-phone). JSON in text messages on
 * the add-on's screen WebSocket.
 *
 * A snapshot comes from a container, so nothing in it is trusted: only a
 * message of exactly this version, with known words and numbers in range,
 * is used, and only its known fields are kept.
 */

/** The first message, which asks the add-on for this protocol. */
export const PHONE_PROTOCOL = "palaia.phone/v1";

/** Every state a test can be in. */
export const PHONE_SCENES = [
  "first",
  "checking",
  "out",
  "in",
  "sip",
  "muted_device",
  "failed",
  "sip_failed",
  "login",
  "browser_failed",
  "voice",
  "mute",
  "extra",
  "devices",
  "ready",
  "starting",
  "live",
  "stopping",
  "stopped",
  "done",
  "silent",
  "brief",
  "drop",
  "loss",
  "connection",
] as const;
export type PhoneScene = (typeof PHONE_SCENES)[number];

export const PHONE_ACTIONS = ["check", "firefox", "chromium", "call", "stop", "retry"] as const;
export type PhoneAction = (typeof PHONE_ACTIONS)[number];

/** What one direction of the audio does. */
export const PHONE_ROUTES = [
  "waiting",
  "tone",
  "checked",
  "active",
  "inactive",
  "check",
  "ended",
  "sent",
  "signal",
  "received",
  "drop",
  "loss",
  "brief",
  "silent",
] as const;
export type PhoneRoute = (typeof PHONE_ROUTES)[number];

/** One test call lasts ten seconds; each level covers a hundredth of it. */
export const CALL_MS = 10_000;
export const LEVEL_POINTS = 100;
export const LEVEL_MAX = 127;

export interface PhoneSnapshot {
  /** Counts the changes of `scene`; a command names the one it answers. */
  revision: number;
  scene: PhoneScene;
  /** What the add-on takes now. */
  actions: readonly PhoneAction[];
  /** Whether ChatGPT's browser runs in the add-on. */
  browser: boolean;
  /** To ChatGPT, and back to the phone. */
  routes: readonly [PhoneRoute, PhoneRoute];
  levels: readonly [readonly number[], readonly number[]];
  remainingMs: number;
  /** Audio packets that came back, and how many of them carried sound. */
  packets: number;
  active: number;
}

/** A snapshot is about 1 KB; anything much longer is none. */
const MAX_LENGTH = 8192;

function isCount(value: unknown, max = Number.MAX_SAFE_INTEGER): value is number {
  return typeof value === "number" && Number.isSafeInteger(value) && value >= 0 && value <= max;
}

function isOneOf<T extends string>(words: readonly T[], value: unknown): value is T {
  return typeof value === "string" && (words as readonly string[]).includes(value);
}

function isPairOf<T>(value: unknown, is: (item: unknown) => item is T): value is [T, T] {
  return Array.isArray(value) && value.length === 2 && value.every(is);
}

function isLevels(value: unknown): value is number[] {
  return (
    Array.isArray(value) &&
    value.length === LEVEL_POINTS &&
    value.every((level) => isCount(level, LEVEL_MAX))
  );
}

/** The add-on's state from one text message; `null` when it is not one. */
export function parsePhoneSnapshot(message: string): PhoneSnapshot | null {
  if (message.length > MAX_LENGTH) return null;
  let data: unknown;
  try {
    data = JSON.parse(message);
  } catch {
    return null;
  }
  if (typeof data !== "object" || data === null) return null;
  const { v, revision, scene, actions, browser, routes, levels, remainingMs, packets, active } =
    data as Record<string, unknown>;
  if (
    v !== 1 ||
    !isCount(revision) ||
    !isOneOf(PHONE_SCENES, scene) ||
    !Array.isArray(actions) ||
    actions.length > PHONE_ACTIONS.length ||
    !actions.every((action) => isOneOf(PHONE_ACTIONS, action)) ||
    typeof browser !== "boolean" ||
    !isPairOf(routes, (route) => isOneOf(PHONE_ROUTES, route)) ||
    !isPairOf(levels, isLevels) ||
    !isCount(remainingMs, CALL_MS) ||
    !isCount(packets) ||
    !isCount(active, packets)
  ) {
    return null;
  }
  return { revision, scene, actions, browser, routes, levels, remainingMs, packets, active };
}

/** A command: exactly these two fields, or the add-on closes the connection. */
export function phoneCommand(action: PhoneAction, revision: number): string {
  return JSON.stringify({ action, revision });
}
