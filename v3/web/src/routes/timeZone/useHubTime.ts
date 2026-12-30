/**
 * The hub's time zone (issue 1365): the one every schedule is read in. Shared
 * by the line under each schedule, the setup step and the row in Settings.
 */
import { useCallback, useEffect, useState } from "react";

import { api, ApiError, type HubTimezone } from "../../lib/api/client";
import { describeApiError } from "../../lib/errors";
import { type Locale, useLocale } from "../../lib/i18n";

export interface HubTime {
  /** `off`: a hub without this setting. */
  state: "loading" | "ready" | "off" | "error";
  time: HubTimezone | null;
  /** The clock there now, kept running. */
  clock: string;
  error: string | null;
  saving: boolean;
  choose: (zone: string | null) => Promise<boolean>;
  reload: () => void;
}

/** The zone this browser says it is in, or `null`. */
export function browserZone(): string | null {
  return new Intl.DateTimeFormat().resolvedOptions().timeZone || null;
}

/** Every zone name a person can choose, with `extra` among them. */
export function zoneNames(...extra: (string | null | undefined)[]): string[] {
  const known = new Set(Intl.supportedValuesOf("timeZone"));
  known.add("UTC");
  for (const name of extra) if (name) known.add(name);
  return [...known].sort();
}

/** The offset an ISO time ends with, in minutes. */
export function offsetOf(iso: string): number {
  const found = /([+-])(\d\d):(\d\d)(?::\d\d)?$/.exec(iso);
  if (!found) return 0;
  return (found[1] === "-" ? -1 : 1) * (Number(found[2]) * 60 + Number(found[3]));
}

/** Whether schedules without a chosen zone run by another clock than the
 * person's: then the screens say so and offer the browser's zone. */
export function runsElsewhere(time: HubTimezone, zone: string | null): boolean {
  if (time.timezone !== null || zone === null || zone === time.zone) return false;
  // UTC has no summer time, so an equal clock today may differ in summer.
  if (time.zone === "UTC") return zone !== "Etc/UTC" && zone !== "GMT";
  return offsetOf(time.now) !== -new Date(time.now).getTimezoneOffset();
}

function clockAt(iso: string, elapsed: number, locale: Locale): string {
  const shifted = Date.parse(iso) + elapsed + offsetOf(iso) * 60_000;
  return new Intl.DateTimeFormat(locale, {
    hour: "2-digit",
    minute: "2-digit",
    timeZone: "UTC",
  }).format(shifted);
}

export function useHubTime(): HubTime {
  const locale = useLocale();
  const [loaded, setLoaded] = useState<{ time: HubTimezone; at: number } | null>(null);
  const [state, setState] = useState<HubTime["state"]>("loading");
  const [error, setError] = useState<string | null>(null);
  const [saving, setSaving] = useState(false);
  const [now, setNow] = useState(() => Date.now());

  const take = useCallback((time: HubTimezone) => {
    const at = Date.now();
    setNow(at);
    setLoaded({ time, at });
    setState("ready");
    setError(null);
  }, []);
  const reload = useCallback(() => {
    api
      .hubTimezone()
      .then(take)
      .catch((err: unknown) => {
        const absent = err instanceof ApiError && err.status === 404;
        setState(absent ? "off" : "error");
        setError(absent ? null : describeApiError(err, locale));
      });
  }, [take, locale]);
  useEffect(reload, [reload]);
  useEffect(() => {
    const timer = window.setInterval(() => setNow(Date.now()), 15_000);
    return () => window.clearInterval(timer);
  }, []);

  const choose = useCallback(
    async (zone: string | null) => {
      setSaving(true);
      try {
        take(await api.setHubTimezone(zone));
        return true;
      } catch (err) {
        setError(describeApiError(err, locale));
        return false;
      } finally {
        setSaving(false);
      }
    },
    [take, locale],
  );

  return {
    state,
    time: loaded?.time ?? null,
    clock: loaded ? clockAt(loaded.time.now, now - loaded.at, locale) : "",
    error,
    saving,
    choose,
    reload,
  };
}
