/**
 * Issue 494: routing a Telegram chat to a Claude Code session. The route
 * editor's channel-name field, and the routes table's label for such a
 * rule — kept apart from `Telegram.tsx` with their own catalog.
 */
import { LabeledInput } from "../components";
import type { TelegramChannelSession } from "../lib/api/client";
import { useMessages } from "../lib/i18n";
import { telegramSessionMessages } from "./TelegramSession.messages";
import { listeningOn } from "./telegramSessionNames";

export function SessionDestinationLabel({
  name,
  sessions,
}: {
  name: string;
  sessions: TelegramChannelSession[];
}) {
  const t = useMessages(telegramSessionMessages);
  const listening = listeningOn(name, sessions) !== undefined;
  return <span title={t.destinationTitle(listening)}>{t.destination(name)}</span>;
}

export function SessionNameField({
  value,
  onChange,
  sessions,
  available,
}: {
  value: string;
  onChange: (value: string) => void;
  sessions: TelegramChannelSession[];
  available: boolean;
}) {
  const t = useMessages(telegramSessionMessages);
  const session = listeningOn(value.trim(), sessions);
  const state = !available
    ? t.unavailable
    : session
      ? t.listening(session.host, session.profile)
      : t.notListening;
  return (
    <LabeledInput
      label={t.nameLabel}
      hint={`${t.nameHint} ${state}`}
      value={value}
      placeholder="claude-code"
      onChange={(event) => onChange(event.target.value)}
    />
  );
}
