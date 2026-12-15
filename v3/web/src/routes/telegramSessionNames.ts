/** Issue 494: reading `session:<name>` destinations and the open Claude
 * Code channels the Telegram status lists. */
import type { TelegramChannelSession } from "../lib/api/client";

const PREFIX = "session:";

/** The channel name of a `session:<name>` destination, else `null`. */
export function sessionName(destination: string | null): string | null {
  return destination?.startsWith(PREFIX) ? destination.slice(PREFIX.length) : null;
}

/** The session listening on `name` right now, if any. */
export function listeningOn(
  name: string,
  sessions: TelegramChannelSession[],
): TelegramChannelSession | undefined {
  return sessions.find((session) => session.name === name && session.listening);
}
