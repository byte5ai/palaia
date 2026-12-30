/**
 * A list a screen or a form needs, with what became of loading it: a failed
 * load is said and can be tried again, never shown as an empty list (issues
 * 378 and 1362).
 */
import { useCallback, useEffect, useState } from "react";

import { ApiError } from "./api/client";
import { describeApiError } from "./errors";
import { useLocale } from "./i18n";

/** A list that is loading, ready, turned off on this server (404) or
 * failed — with the failure's own words. */
export type Load<T> = {
  data: T | null;
  state: "loading" | "ready" | "off" | "error";
  error: string | null;
};

/** Whether a list a field offers is not there: still loading, or failed.
 * A list turned off on this server is an empty one. */
export function isPending(load: Load<unknown>): boolean {
  return load.data === null && load.state !== "off";
}

/** `active` false holds the first load back until the list is needed. */
export function useList<T>(load: () => Promise<T>, active = true): [Load<T>, () => void] {
  const locale = useLocale();
  const [value, setValue] = useState<Load<T>>({ data: null, state: "loading", error: null });
  const refresh = useCallback(() => {
    load()
      .then((data) => setValue({ data, state: "ready", error: null }))
      .catch((err: unknown) => {
        if (err instanceof ApiError && err.status === 404) {
          setValue({ data: null, state: "off", error: null });
          return;
        }
        setValue((prev) => ({ data: prev.data, state: "error", error: describeApiError(err, locale) }));
      });
    // `load` is a stable module-level call in every use.
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [locale]);
  useEffect(() => {
    if (active) refresh();
  }, [active, refresh]);
  return [value, refresh];
}
