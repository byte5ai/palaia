/**
 * Choosing a Telegram chat: the ones palaia knows from a list, any other one
 * typed. Shared by the form for a rule (issue 1359) and the one for a palaia
 * agent (issue 1377).
 */
import { type ReactNode, useId, useState } from "react";

import { Field, RestrictedInput } from "../components";
import { useMessages } from "../lib/i18n";
import { EVERY, isChat, type Option } from "./telegramChats";
import { telegramRuleMessages } from "./TelegramRule.messages";

/** The choice that opens the text field; no chat is called so. */
const OTHER = " other";

export function Options({ options }: { options: Option[] }) {
  return options.map((option) => (
    <option key={option.value} value={option.value}>
      {option.label}
    </option>
  ));
}

export function Choice({
  label,
  hint,
  error,
  value,
  onValue,
  children,
}: {
  label: string;
  hint?: ReactNode;
  error?: ReactNode;
  value: string;
  onValue: (value: string) => void;
  children: ReactNode;
}) {
  const id = useId();
  return (
    <Field label={label} hint={hint} error={error} controlId={id}>
      <select id={id} className="input" value={value} onChange={(event) => onValue(event.target.value)}>
        {children}
      </select>
    </Field>
  );
}

/** Choose a chat that palaia knows, or "Another chat…" and type it. */
export function ChatField({
  hint,
  error,
  every,
  known,
  value,
  onValue,
}: {
  hint?: ReactNode;
  error?: ReactNode;
  /** What choosing every chat is called; left out where one chat is needed. */
  every?: string;
  known: Option[];
  value: string;
  onValue: (value: string) => void;
}) {
  const t = useMessages(telegramRuleMessages);
  const [typing, setTyping] = useState(false);
  // What is saved although palaia has not seen it stays choosable, so
  // editing never silently points it elsewhere.
  const all =
    typing || value === "" || value === EVERY || known.some((option) => option.value === value)
      ? known
      : [{ value, label: value }, ...known];
  return (
    <>
      <Choice
        label={t.chat}
        hint={hint}
        error={typing ? undefined : error}
        value={typing ? OTHER : value}
        onValue={(next) => {
          setTyping(next === OTHER);
          onValue(next === OTHER ? "" : next);
        }}
      >
        {every === undefined ? (
          <option value="">{t.chooseChat}</option>
        ) : (
          <option value={EVERY}>{every}</option>
        )}
        {all.length > 0 ? (
          <optgroup label={t.wroteToBot}>
            <Options options={all} />
          </optgroup>
        ) : null}
        <option value={OTHER}>{t.otherChat}</option>
      </Choice>
      {typing ? (
        <RestrictedInput
          label={t.chatField}
          placeholder="-1001234567890"
          // The cursor is in it, so leaving it empty is said as well.
          autoFocus
          needed
          // "*" would mean every chat, which is a choice of its own.
          convert={(raw) => raw.replace(/[\s*]+/g, "")}
          problem={(text) => (isChat(text) ? undefined : t.chatInvalid)}
          error={error}
          value={value}
          onValue={onValue}
        />
      ) : null}
    </>
  );
}
