/**
 * Whom a rule's message goes to through palaia's messenger, chosen the same
 * way for a Telegram rule and for an automation (issue 1390). A rule names an
 * AI app or a project, never by itself a single session: a session's handle is
 * random and ends with the session.
 */
import { useCallback, useEffect, useId, useState } from "react";

import { Button, Field, RestrictedInput } from "../components";
import type { SessionRecord } from "../lib/api/client";
import { api } from "../lib/api/client";
import { useMessages } from "../lib/i18n";
import { APP, APP_NAMES, EVERY_APP, isGroup, messengerRecipientMessages, PROJECT } from "./MessengerRecipient.messages";

/** The choices that open a text field; no recipient is called so. */
const OTHER_APP = " app";
const OTHER_PROJECT = " project";
/** What palaia's own agents say they run on; their handles never change. */
const AGENTS = "palaia";
const AGENT_HANDLE = /^agent-/;

export function MessengerRecipient({
  label,
  value,
  onValue,
}: {
  label: string;
  value: string;
  onValue: (value: string) => void;
}) {
  const t = useMessages(messengerRecipientMessages);
  const id = useId();
  const [sessions, setSessions] = useState<SessionRecord[]>([]);
  const [failed, setFailed] = useState(false);
  const [typing, setTyping] = useState<typeof APP | typeof PROJECT | null>(null);

  const load = useCallback(() => {
    api
      .listSessions()
      .then((list) => {
        setSessions(list.sessions);
        setFailed(false);
      })
      .catch(() => setFailed(true));
  }, []);
  useEffect(load, [load]);

  const others = sessions.filter((session) => session.platform !== AGENTS);
  const apps = [
    ...new Set([
      ...Object.keys(APP_NAMES),
      ...others.map((session) => (session.platform || session.agent_kind).toLowerCase()).filter(Boolean),
    ]),
  ].map((name) => ({ value: `${APP}${name}`, label: APP_NAMES[name] ?? name }));
  const projects = [...new Set(others.map((session) => session.scope.trim()).filter(Boolean))].map((name) => ({
    value: `${PROJECT}${name}`,
    label: name,
  }));
  const agents = sessions
    .filter((session) => session.platform === AGENTS)
    .map((session) => ({ value: session.handle, label: session.handle.replace(AGENT_HANDLE, "") }));

  // What a saved rule names although palaia does not see it now stays
  // choosable, so editing the rule never silently points it elsewhere.
  const keep = (prefix: string, known: { value: string; label: string }[]) =>
    typing === null && value.startsWith(prefix) && !known.some((option) => option.value === value)
      ? [{ value, label: value.slice(prefix.length) }, ...known]
      : known;
  const byName = value === "" || value.startsWith(APP) || value.startsWith(PROJECT);
  const single = !byName && !isGroup(value) && !agents.some((agent) => agent.value === value);
  const groups = [
    { label: t.apps, options: keep(APP, apps) },
    { label: t.projects, options: keep(PROJECT, projects) },
    { label: t.agents, options: agents },
    { label: t.single, options: single ? [{ value, label: value }] : [] },
  ].filter((group) => group.options.length > 0);

  return (
    <>
      <Field
        label={label}
        controlId={id}
        hint={single ? t.singleHint : byName && value !== "" ? t.foundLater : undefined}
      >
        <select
          id={id}
          className="input"
          value={typing === APP ? OTHER_APP : typing === PROJECT ? OTHER_PROJECT : value}
          onChange={(event) => {
            const next = event.target.value;
            const typed = next === OTHER_APP ? APP : next === OTHER_PROJECT ? PROJECT : null;
            setTyping(typed);
            onValue(typed ?? next);
          }}
        >
          {value === "" ? <option value="">{t.choose}</option> : null}
          <option value={EVERY_APP}>{t.every}</option>
          {isGroup(value) && value !== EVERY_APP ? <option value={value}>{value}</option> : null}
          {groups.map((group) => (
            <optgroup key={group.label} label={group.label}>
              {group.options.map((option) => (
                <option key={option.value} value={option.value}>
                  {option.label}
                </option>
              ))}
            </optgroup>
          ))}
          <option value={OTHER_APP}>{t.otherApp}</option>
          <option value={OTHER_PROJECT}>{t.otherProject}</option>
        </select>
      </Field>
      {failed ? (
        <div className="row row--wrap" role="alert">
          <span className="t-sm t-muted">{t.loadFailed}</span>
          <Button size="sm" onClick={load}>
            {t.retry}
          </Button>
        </div>
      ) : null}
      {typing ? (
        <RestrictedInput
          label={typing === APP ? t.appField : t.projectField}
          hint={typing === APP ? t.appFieldHint : t.projectFieldHint}
          value={value.slice(typing.length)}
          onValue={(next) => onValue(`${typing}${next}`)}
        />
      ) : null}
    </>
  );
}
