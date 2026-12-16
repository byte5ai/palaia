/**
 * One wording for the hub's state, used by the sidebar, the app bar and the
 * Overview, so no two places describe the same moment differently.
 */
import type { StatusTone } from "../components/StatusPill";
import type { EventStreamState } from "./events";
import { healthMessages } from "./health.messages";
import { DEFAULT_LOCALE, type Locale, messagesFor } from "./i18n";

export interface HubHealth {
  tone: StatusTone;
  /** Short: "Running", "Can't reach palaia" (in the language it was asked for). */
  label: string;
}

export function hubHealth(
  stream: Pick<EventStreamState, "connection" | "health">,
  locale: Locale = DEFAULT_LOCALE,
): HubHealth {
  const t = messagesFor(healthMessages, locale);
  if (stream.connection === "connecting") return { tone: "neutral", label: t.connecting };
  if (stream.connection !== "open") return { tone: "error", label: t.unreachable };
  const status = stream.health?.status;
  if (status === "ok") return { tone: "ok", label: t.running };
  if (status === "degraded") return { tone: "warn", label: t.needsAttention };
  if (status === "error") return { tone: "error", label: t.notWorking };
  return { tone: "neutral", label: t.connecting };
}
