/**
 * Issue 494: routing a Telegram chat to a Claude Code session. The route
 * editor's tool-set and channel-name fields, and the routes table's label
 * for such a rule — kept apart from `Telegram.tsx` with their own catalog.
 */
import { useId } from "react";
import {
  Field,
  NameInput,
} from "../components";
import type { TelegramChannelSession } from "../lib/api/client";
import { useMessages } from "../lib/i18n";
import { telegramSessionMessages } from "./TelegramSession.messages";
import {
  DEFAULT_CHANNEL,
  listeningOn,
  type SessionTarget,
} from "./telegramSessionNames";

export function SessionDestinationLabel({
  target,
  sessions,
}: {
  target: SessionTarget;
  sessions: TelegramChannelSession[];
}) {
  const t = useMessages(telegramSessionMessages);
  const listening = listeningOn(target, sessions) !== undefined;
  return (
    <span title={t.destinationTitle(listening)}>
      {t.destination(target.name, target.profile)}
    </span>
  );
}

export function SessionFields({
  name,
  onNameChange,
  profile,
  onProfileChange,
  profiles,
  sessions,
  available,
}: {
  name: string;
  onNameChange: (value: string) => void;
  profile: string;
  onProfileChange: (value: string) => void;
  /** Tool sets that may send somewhere: only they can receive. */
  profiles: string[];
  sessions: TelegramChannelSession[];
  available: boolean;
}) {
  const t = useMessages(telegramSessionMessages);
  const profileId = useId();
  const session = listeningOn({ profile, name: name.trim() }, sessions);
  const state = !available
    ? t.unavailable
    : session
      ? t.listening(session.host, session.profile)
      : t.notListening;
  // A tool set the rule names but that has no permission (any more) stays
  // choosable, so editing the rule never silently re-points it.
  const choices = profile && !profiles.includes(profile) ? [...profiles, profile] : profiles;
  return (
    <>
      <Field label={t.profileLabel} controlId={profileId} hint={t.profileHint}>
        {choices.length === 0 ? (
          <span className="t-sm t-muted">{t.noProfiles}</span>
        ) : (
          <select
            id={profileId}
            className="input"
            value={profile}
            onChange={(event) => onProfileChange(event.target.value)}
          >
            {choices.map((key) => (
              <option key={key} value={key}>
                {key}
              </option>
            ))}
          </select>
        )}
      </Field>
      <NameInput
        underscore max={64}
        label={t.nameLabel}
        hint={`${t.nameHint} ${state}`}
        value={name}
        placeholder={DEFAULT_CHANNEL}
        onValue={(next) => onNameChange(next)}
      />
    </>
  );
}
