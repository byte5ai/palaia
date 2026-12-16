/** Issue 494: reading `session:<profile>/<name>` destinations and the open
 * Claude Code channels the Telegram status lists. */
import type { TelegramChannelSession } from "../lib/api/client";

const PREFIX = "session:";

/** The channel name the palaia-channel plugin listens under unless
 * PALAIA_CHANNEL says otherwise: a key, not language. */
export const DEFAULT_CHANNEL = "claude-code";

export interface SessionTarget {
  profile: string;
  name: string;
}

/** The tool set and channel name of a `session:<profile>/<name>`
 * destination, else `null`. */
export function sessionTarget(destination: string | null): SessionTarget | null {
  if (!destination?.startsWith(PREFIX)) return null;
  const rest = destination.slice(PREFIX.length);
  const slash = rest.indexOf("/");
  return slash < 0
    ? { profile: "", name: rest }
    : { profile: rest.slice(0, slash), name: rest.slice(slash + 1) };
}

/** The session of `profile` listening on `name` right now, if any. Another
 * tool set's session on the same name never receives this rule's messages. */
export function listeningOn(
  target: SessionTarget,
  sessions: TelegramChannelSession[],
): TelegramChannelSession | undefined {
  return sessions.find(
    (session) =>
      session.name === target.name &&
      session.profile === target.profile &&
      session.listening,
  );
}
